"""深圳展馆巡检程序。
完整的导航、升降机自检与异常恢复、视觉识别、
企业微信推送和语音播报流程，日志仅记录关键节点及异常。
"""

from __future__ import annotations

import argparse
import subprocess
import time
from datetime import datetime
from pathlib import Path

import rclpy
import yaml
import zmq
from action_msgs.msg import GoalStatus
from nav2_msgs.action import NavigateToPose
from pydantic import BaseModel, Field
from rclpy.action import ActionClient
from rclpy.node import Node
from sensor_msgs.msg import JointState
from std_msgs.msg import Float64MultiArray

from wechat_client import notify_wechat
from voice_client import init_voice_publisher, notify_voice


# ===================== 升降机自检参数 =====================
JOINT_NAME = "joint_1"

MIN_POS = 0.005
MAX_POS = -0.995

POS_TOL = 0.001

# 等待 ROS2 反馈/连接
WAIT_POS_TIMEOUT = 10.0
WAIT_CONTROLLER_TIMEOUT = 10.0
FEEDBACK_FRESH_TIMEOUT =2
STABLE_FEEDBACK_COUNT = 5

# 控制链路唤醒
WAKEUP_DURATION = 1.5
WAKEUP_SETTLE_TIME = 1.0

# 运动判断
MOVE_EPSILON = 0.0001
FIRST_MOVE_TIMEOUT = 6.0
MOTION_STALL_TIMEOUT = 2.5

# 单次完整自检总超时
TOTAL_TIMEOUT = 30.0

MAX_HOMING_RETRY = 3
RETRY_WAIT_TIME = 2.0

MOTOR_SERVICE_NAME = "ros2-tc-motor.service"
SERVICE_START_TIMEOUT = 15.0
SERVICE_RECONNECT_WAIT = 2.0

# 普通升降机控制
NORMAL_LIFT_TIMEOUT = 15.0
NORMAL_CONTROLLER_WAIT_TIMEOUT = 8.0
NORMAL_FEEDBACK_FRESH_TIMEOUT = 1.5
NORMAL_FEEDBACK_RECOVERY_TIMEOUT = 3.0

# 直连视觉服务：8091 为识别端口，8094 为查询端口。
DEFAULT_ZMQ_ADDRESS = "tcp://127.0.0.1:8091"
QUERY_ADDRESS = "tcp://127.0.0.1:8094"

# 导航配置
DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent / "shenzhen_exhibition.yaml"

latest_results = {}

# 日志目录
LOG_DIR = Path(__file__).resolve().parent / "run_logs"
LOG_DIR.mkdir(exist_ok=True)


# ===================== 日志工具 =====================
def write_total_log(content: str):
    today_str = datetime.now().strftime("%Y-%m-%d")
    log_file = LOG_DIR / f"run_record_{today_str}.txt"
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{timestamp}]\n{content}\n\n"

    with open(log_file, "a", encoding="utf-8") as file:
        file.write(line)


def run_system_command(command: list[str], timeout: float = 10.0):
    return subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def get_motor_service_state() -> tuple[bool, str]:
    """
    查询 systemd 服务是否处于 active 状态。
    返回：(是否active, 原始状态字符串)
    """
    try:
        result = run_system_command(
            ["systemctl", "is-active", MOTOR_SERVICE_NAME],
            timeout=5.0,
        )
        state = (result.stdout or result.stderr).strip()
        return result.returncode == 0 and state == "active", state
    except Exception as exc:
        return False, f"查询异常: {exc}"


def restart_motor_service(node: Node) -> bool:
    log = node.get_logger()
    command = ["sudo", "systemctl", "restart", MOTOR_SERVICE_NAME]

    command_text = " ".join(command)
    log.warn(f"准备重启电机服务：{command_text}")
    write_total_log(f"准备重启电机服务：{command_text}")

    try:
        result = run_system_command(command, timeout=15.0)

        if result.returncode != 0:
            message = (
                f"{MOTOR_SERVICE_NAME} 重启命令执行失败："
                f"{result.stderr.strip() or result.stdout.strip()}"
            )
            log.error(message)
            write_total_log(message)
            return False

    except subprocess.TimeoutExpired:
        message = f"重启 {MOTOR_SERVICE_NAME} 超时"
        log.error(message)
        write_total_log(message)
        return False
    except Exception as exc:
        message = f"执行电机服务重启异常：{exc}"
        log.error(message)
        write_total_log(message)
        return False

    start_time = time.monotonic()
    while time.monotonic() - start_time < SERVICE_START_TIMEOUT:
        active, state = get_motor_service_state()

        if active:
            log.info(f"✅ {MOTOR_SERVICE_NAME} 已恢复")
            write_total_log(f"✅ {MOTOR_SERVICE_NAME} 已恢复")
            time.sleep(SERVICE_RECONNECT_WAIT)
            return True

        time.sleep(0.5)

    message = (
        f"{MOTOR_SERVICE_NAME} 在 {SERVICE_START_TIMEOUT:.1f}s 内"
        f"未进入 active 状态，最后状态：{state}"
    )
    log.error(message)
    write_total_log(message)
    return False


# ===================== 识别结果缓存 =====================
def set_latest_result(preset_name: str, data: list):
    latest_results[preset_name] = data


# ===================== 数据模型 =====================
class Position(BaseModel):
    x: float
    y: float
    z: float


class Orientation(BaseModel):
    x: float
    y: float
    z: float
    w: float


class FocusConfig(BaseModel):
    style: str
    limited: int


class ColorConfig(BaseModel):
    brightness: int
    contrast: int
    saturation: int


class CameraConfig(BaseModel):
    focus: FocusConfig
    color: ColorConfig | None = None


class MotionPreset(BaseModel):
    name: str
    lift_height: float
    camera: CameraConfig | None = None


class NavigationPoint(BaseModel):
    name: str
    position: Position
    orientation: Orientation
    presets: list[MotionPreset] = Field(default_factory=list)


class MotionConfig(BaseModel):
    navigation_points: list[NavigationPoint] = Field(default_factory=list)


class InspectionResponseData(BaseModel):
    position: str | None = None
    value: float | None = None


class InspectionResponse(BaseModel):
    code: int = 0
    data: list[InspectionResponseData] = Field(default_factory=list)
    message: str = ""


def load_motion_config(
    config_path: str | Path = DEFAULT_CONFIG_PATH,
) -> MotionConfig:
    path = Path(config_path)
    yaml_text = path.read_text(encoding="utf-8")
    config_data = yaml.safe_load(yaml_text) or {}
    return MotionConfig.model_validate(config_data)


# ===================== ROS2运动节点 =====================
class MotionNode(Node):
    def __init__(self):
        super().__init__("motion_homing_node")

        self.nav_client = ActionClient(
            self,
            NavigateToPose,
            "/navigate_to_pose",
        )

        self.lift_publisher = self.create_publisher(
            Float64MultiArray,
            "/position_controller/commands",
            10,
        )

        # 提前创建语音播报 Publisher。
        # voice_client 只负责格式化并发布 /voice_text，
        # 实际 TTS/音频播放由独立订阅节点完成。
        init_voice_publisher(self)

        self.current_lift_position: float | None = None
        self.joint_state_received = False
        self.last_joint_state_time: float | None = None
        self.joint_state_message_count = 0

        self.create_subscription(
            JointState,
            "/joint_states",
            self.joint_state_callback,
            10,
        )

        self.wait_for_navigation_service()

    # -------------------------- 导航服务 --------------------------
    def wait_for_navigation_service(self):
        self.get_logger().info("等待导航服务可用...")

        while not self.nav_client.wait_for_server(timeout_sec=1.0):
            pass

        self.get_logger().info("✅ 导航服务已就绪")

    # -------------------------- 关节状态 --------------------------
    def joint_state_callback(self, msg: JointState):
        if JOINT_NAME not in msg.name:
            return

        index = msg.name.index(JOINT_NAME)

        if index >= len(msg.position):
            self.get_logger().error(
                f"/joint_states 中找到 {JOINT_NAME}，"
                "但 position 数组长度不足"
            )
            return

        self.current_lift_position = float(msg.position[index])
        self.joint_state_received = True
        self.last_joint_state_time = time.monotonic()
        self.joint_state_message_count += 1

    def reset_lift_feedback_state(self):
        """
        清除旧的位置缓存。
        重启服务后或每次新自检前调用。
        """
        self.current_lift_position = None
        self.joint_state_received = False
        self.last_joint_state_time = None
        self.joint_state_message_count = 0

    def get_feedback_age(self) -> float | None:
        if self.last_joint_state_time is None:
            return None

        return time.monotonic() - self.last_joint_state_time

    def is_feedback_fresh(
        self,
        timeout: float = FEEDBACK_FRESH_TIMEOUT,
    ) -> bool:
        age = self.get_feedback_age()
        return age is not None and age <= timeout

    def wait_for_fresh_joint_feedback(
        self,
        timeout: float = WAIT_POS_TIMEOUT,
        stable_count: int = STABLE_FEEDBACK_COUNT,
    ) -> bool:
        """
        等待连续多条新的 joint_states，避免把旧缓存当成控制器正常。
        """
        log = self.get_logger()
        start_time = time.monotonic()
        start_count = self.joint_state_message_count

        while time.monotonic() - start_time < timeout:
            rclpy.spin_once(self, timeout_sec=0.1)

            new_count = self.joint_state_message_count - start_count

            if (
                new_count >= stable_count
                and self.current_lift_position is not None
                and self.is_feedback_fresh()
            ):
                return True

        message = f"等待升降机 /joint_states 新鲜反馈超时 {timeout:.1f}s"
        log.error(message)
        write_total_log(message)
        return False

    # -------------------------- 控制器连接 --------------------------
    def wait_for_lift_controller(
        self,
        timeout: float = WAIT_CONTROLLER_TIMEOUT,
    ) -> bool:
        log = self.get_logger()
        start_time = time.monotonic()

        while time.monotonic() - start_time < timeout:
            rclpy.spin_once(self, timeout_sec=0.1)

            subscriber_count = (
                self.lift_publisher.get_subscription_count()
            )

            if subscriber_count > 0:
                return True

        message = f"等待升降机控制器连接超时 {timeout:.1f}s"
        log.error(message)
        write_total_log(message)
        return False

    def wait_for_lift_chain_ready(self) -> tuple[bool, str]:
        log = self.get_logger()

        log.info("===== 开始检查升降机ROS2控制链路 =====")
        write_total_log("===== 开始检查升降机ROS2控制链路 =====")

        self.reset_lift_feedback_state()

        if not self.wait_for_fresh_joint_feedback():
            return False, "未收到连续新鲜的 /joint_states 反馈"

        if not self.wait_for_lift_controller():
            return False, (
                "/position_controller/commands 没有订阅者"
            )

        rclpy.spin_once(self, timeout_sec=0.1)

        if not self.is_feedback_fresh():
            return False, "控制器连接后，关节反馈已不新鲜"

        ready_message = "✅ 升降机ROS2控制链路就绪"

        log.info(ready_message)
        write_total_log(ready_message)
        return True, ready_message

    # -------------------------- 命令发送 --------------------------
    def send_target_position(self, target: float):
        command = Float64MultiArray()
        command.data = [float(target)]
        self.lift_publisher.publish(command)

    def hold_current_position(self):
        if self.current_lift_position is None:
            self.get_logger().warn(
                "当前位置未知，无法发送当前位置保持命令"
            )
            return

        self.send_target_position(self.current_lift_position)

    # -------------------------- 唤醒控制链路 --------------------------
    def wakeup_lift_control_chain(self) -> tuple[bool, str]:
        log = self.get_logger()

        if self.current_lift_position is None:
            return False, "唤醒前当前位置为空"

        if self.lift_publisher.get_subscription_count() <= 0:
            return False, "唤醒前命令订阅者数量为0"

        hold_position = self.current_lift_position
        start_time = time.monotonic()

        log.info("开始升降机控制链路唤醒")

        while time.monotonic() - start_time < WAKEUP_DURATION:
            self.send_target_position(hold_position)
            rclpy.spin_once(self, timeout_sec=0.05)

            subscriber_count = (
                self.lift_publisher.get_subscription_count()
            )
            feedback_age = self.get_feedback_age()

            if subscriber_count <= 0:
                message = "唤醒过程中命令订阅者消失"
                log.error(message)
                write_total_log(message)
                return False, message

            if not self.is_feedback_fresh():
                message = (
                    "唤醒过程中关节反馈失效 | "
                    f"反馈年龄={feedback_age}"
                )
                log.error(message)
                write_total_log(message)
                return False, message

            time.sleep(0.05)

        settle_start = time.monotonic()

        while time.monotonic() - settle_start < WAKEUP_SETTLE_TIME:
            self.send_target_position(hold_position)
            rclpy.spin_once(self, timeout_sec=0.05)

            if self.lift_publisher.get_subscription_count() <= 0:
                return False, "稳定等待期间命令订阅者消失"

            if not self.is_feedback_fresh():
                return False, "稳定等待期间关节反馈失效"

            time.sleep(0.05)

        message = "✅ 升降机控制链路唤醒完成"

        log.info(message)
        write_total_log(message)
        return True, message

    # -------------------------- 单阶段运动 --------------------------
    def move_lift_for_homing(
        self,
        target: float,
        stage_name: str,
        total_start_time: float,
    ) -> tuple[bool, str]:
        log = self.get_logger()

        if self.current_lift_position is None:
            return False, f"{stage_name}开始前当前位置为空"

        initial_position = self.current_lift_position
        last_moving_position = initial_position
        command_start_time = time.monotonic()
        last_motion_time = command_start_time
        motion_started = False

        log.info(f"开始{stage_name}")
        write_total_log(f"开始{stage_name}")

        while True:
            now = time.monotonic()
            total_elapsed = now - total_start_time
            stage_elapsed = now - command_start_time

            if total_elapsed > TOTAL_TIMEOUT:
                self.hold_current_position()

                message = (
                    f"{stage_name}失败："
                    f"自检总超时 {TOTAL_TIMEOUT:.1f}s"
                )
                log.error(message)
                write_total_log(message)
                return False, message

            subscriber_count = (
                self.lift_publisher.get_subscription_count()
            )

            if subscriber_count <= 0:
                self.hold_current_position()

                message = (
                    f"{stage_name}失败："
                    "commands订阅者数量变为0"
                )
                log.error(message)
                write_total_log(message)
                return False, message

            if not self.is_feedback_fresh():
                feedback_age = self.get_feedback_age()
                self.hold_current_position()

                message = (
                    f"{stage_name}失败：关节反馈不新鲜 | "
                    f"反馈年龄={feedback_age}"
                )
                log.error(message)
                write_total_log(message)
                return False, message

            self.send_target_position(target)
            rclpy.spin_once(self, timeout_sec=0.05)

            current_position = self.current_lift_position

            if current_position is None:
                self.hold_current_position()
                return False, f"{stage_name}过程中当前位置变为None"

            position_error = abs(current_position - target)
            total_displacement = abs(
                current_position - initial_position
            )
            incremental_displacement = abs(
                current_position - last_moving_position
            )

            if position_error < POS_TOL:
                self.send_target_position(target)

                message = (
                    f"✅ {stage_name}到位成功 | "
                    f"耗时={stage_elapsed:.2f}s"
                )
                log.info(message)
                write_total_log(message)
                return True, message

            if (
                not motion_started
                and total_displacement >= MOVE_EPSILON
            ):
                motion_started = True
                last_motion_time = now
                last_moving_position = current_position

            elif motion_started:
                if incremental_displacement >= MOVE_EPSILON:
                    last_motion_time = now
                    last_moving_position = current_position

                elif now - last_motion_time > MOTION_STALL_TIMEOUT:
                    self.hold_current_position()

                    message = (
                        f"{stage_name}失败：运动途中连续 "
                        f"{MOTION_STALL_TIMEOUT:.1f}s "
                        "无有效位置变化 | "
                        f"当前位置={current_position:.4f}, "
                        f"目标={target:.4f}"
                    )
                    log.error(message)
                    write_total_log(message)
                    return False, message

            if (
                not motion_started
                and stage_elapsed > FIRST_MOVE_TIMEOUT
            ):
                self.hold_current_position()

                message = (
                    f"{stage_name}失败：发送目标后 "
                    f"{FIRST_MOVE_TIMEOUT:.1f}s 内未检测到运动 | "
                    f"初始={initial_position:.4f}, "
                    f"当前={current_position:.4f}, "
                    f"目标={target:.4f}, "
                    f"commands订阅者={subscriber_count}, "
                    f"反馈年龄={self.get_feedback_age():.3f}s"
                )
                log.error(message)
                write_total_log(message)
                return False, message

            time.sleep(0.05)

    # -------------------------- 单次完整自检 --------------------------
    def _single_homing_process(self) -> tuple[bool, str]:
        log = self.get_logger()
        total_start_time = time.monotonic()

        log.info("单次升降机自检流程开始")
        write_total_log("===== 单次升降机自检流程开始 =====")

        # 1. 检查完整控制链路
        ready, ready_info = self.wait_for_lift_chain_ready()
        if not ready:
            return False, ready_info

        # 2. 唤醒控制链路
        wakeup_ok, wakeup_info = self.wakeup_lift_control_chain()
        if not wakeup_ok:
            self.hold_current_position()
            return False, wakeup_info

        # 3. 上升到最高点
        success, info = self.move_lift_for_homing(
            MAX_POS,
            "自检阶段1：上升到最高点",
            total_start_time,
        )
        if not success:
            return False, info

        hold_start = time.monotonic()
        while time.monotonic() - hold_start < 0.5:
            self.send_target_position(MAX_POS)
            rclpy.spin_once(self, timeout_sec=0.05)
            time.sleep(0.05)

        # 4. 下降到最低点
        success, info = self.move_lift_for_homing(
            MIN_POS,
            "自检阶段2：下降到最低点",
            total_start_time,
        )
        if not success:
            return False, info

        finish_message = "✅ 升降机完整自检成功"
        log.info(finish_message)
        write_total_log(finish_message)
        return True, finish_message

    # -------------------------- 带重试自检 --------------------------
    def lift_full_homing_with_retry(self) -> bool:
        log = self.get_logger()
        last_error = "未知原因"

        for attempt in range(1, MAX_HOMING_RETRY + 1):
            log.info(
                f"开始第 {attempt}/{MAX_HOMING_RETRY} 次升降机自检"
            )
            write_total_log(
                f"开始第 {attempt}/{MAX_HOMING_RETRY} 次升降机自检"
            )

            if attempt == 3:
                log.warn(
                    "前两次自检均失败，"
                    f"第3次自检前重启 {MOTOR_SERVICE_NAME}"
                )
                write_total_log(
                    "前两次自检均失败，第3次前重启电机服务"
                )

                restart_ok = restart_motor_service(self)

                self.reset_lift_feedback_state()

                if not restart_ok:
                    log.error(
                        "电机服务重启未确认成功，"
                        "仍继续尝试第3次链路检查和自检"
                    )
                    write_total_log(
                        "电机服务重启未确认成功，"
                        "仍继续第3次自检"
                    )

            success, info = self._single_homing_process()

            if success:
                log.info(
                    f"✅ 第 {attempt} 次升降机自检成功"
                )
                write_total_log(
                    f"✅ 第 {attempt} 次升降机自检成功"
                )
                return True

            last_error = info

            log.error(
                f"❌ 第 {attempt} 次升降机自检失败 | "
                f"原因：{info}"
            )
            write_total_log(
                f"第 {attempt} 次升降机自检失败：{info}"
            )

            self.hold_current_position()

            if attempt < MAX_HOMING_RETRY:
                log.warn(
                    f"{RETRY_WAIT_TIME:.1f}s 后进行下一次自检"
                )

                wait_start = time.monotonic()

                while (
                    time.monotonic() - wait_start
                    < RETRY_WAIT_TIME
                ):
                    rclpy.spin_once(self, timeout_sec=0.1)
                    time.sleep(0.1)

        final_message = (
            f"升降机自检连续 {MAX_HOMING_RETRY} 次失败，"
            f"程序终止 | 最后原因：{last_error}"
        )
        log.error(final_message)
        write_total_log(final_message)
        return False

# ===================== 全局节点 =====================
_motion_node: MotionNode | None = None


def _get_motion_node() -> MotionNode:
    global _motion_node

    if _motion_node is None:
        if not rclpy.ok():
            rclpy.init()

        _motion_node = MotionNode()

    return _motion_node


# ===================== 导航 =====================
def navigate_to(
    position: Position,
    orientation: Orientation,
) -> bool:
    node = _get_motion_node()

    node.get_logger().info("开始执行导航")

    # 原程序使用 -0.005。
    # 请确认它与开机自检最低点 MIN_POS=0.005 的机械定义是否一致。
    min_lift_height = -0.005

    control_lift(
        min_lift_height,
        point_name="RESET",
        preset_name="RESET",
    )

    goal_msg = NavigateToPose.Goal()
    goal_msg.pose.header.frame_id = "map"
    goal_msg.pose.header.stamp = (
        node.get_clock().now().to_msg()
    )

    goal_msg.pose.pose.position.x = position.x
    goal_msg.pose.pose.position.y = position.y
    goal_msg.pose.pose.position.z = position.z

    goal_msg.pose.pose.orientation.x = orientation.x
    goal_msg.pose.pose.orientation.y = orientation.y
    goal_msg.pose.pose.orientation.z = orientation.z
    goal_msg.pose.pose.orientation.w = orientation.w

    future = node.nav_client.send_goal_async(goal_msg)
    rclpy.spin_until_future_complete(node, future)

    goal_handle = future.result()

    if goal_handle is None:
        node.get_logger().error(
            "导航目标发送失败：未获得goal_handle"
        )
        return False

    if not goal_handle.accepted:
        node.get_logger().error("导航目标被拒绝")
        return False

    result_future = goal_handle.get_result_async()
    rclpy.spin_until_future_complete(node, result_future)
    result = result_future.result()

    if result is None:
        node.get_logger().error(
            "导航结果为空"
        )
        return False

    if result.status == GoalStatus.STATUS_SUCCEEDED:
        node.get_logger().info(
            "✅ 导航成功到达目标点！"
        )
        return True

    node.get_logger().error(
        f"❌ 导航失败，状态码: {result.status}"
    )
    return False


# ===================== 普通升降控制 =====================
def control_lift(
    target_height: float,
    point_name: str,
    preset_name: str,
):
    node = _get_motion_node()

    node.get_logger().info(
        f"开始升降 | 点位={point_name}, 预置点={preset_name}"
    )

    if not node.wait_for_lift_controller(
        timeout=NORMAL_CONTROLLER_WAIT_TIMEOUT
    ):
        raise RuntimeError(
            "position_controller未连接"
        )

    if not node.is_feedback_fresh(
        timeout=NORMAL_FEEDBACK_FRESH_TIMEOUT
    ):
        node.get_logger().warn(
            "普通升降控制前反馈不新鲜，"
            "重新等待新鲜反馈"
        )

        if not node.wait_for_fresh_joint_feedback(
            timeout=WAIT_POS_TIMEOUT,
            stable_count=3,
        ):
            raise RuntimeError(
                "未收到新鲜升降轴反馈"
            )

    message = Float64MultiArray()
    message.data = [float(target_height)]

    start_time = time.monotonic()

    while True:
        if (
            time.monotonic() - start_time
            > NORMAL_LIFT_TIMEOUT
        ):
            current = node.current_lift_position
            node.hold_current_position()

            node.get_logger().error(
                "❌ 升降轴到位超时 | "
                f"当前位置={current}, "
                f"目标={target_height:.4f}"
            )
            raise RuntimeError(
                f"升降轴到位超时，当前={current}"
            )

        if (
            node.lift_publisher.get_subscription_count()
            <= 0
        ):
            node.hold_current_position()
            raise RuntimeError(
                "升降控制过程中position_controller连接丢失"
            )

        # 先处理已经到达执行器队列的 joint_states，避免因检查顺序
        # 把尚未处理的反馈误判为中断。
        rclpy.spin_once(node, timeout_sec=0.05)

        if not node.is_feedback_fresh(
            timeout=NORMAL_FEEDBACK_FRESH_TIMEOUT
        ):
            feedback_age = node.get_feedback_age()
            node.hold_current_position()

            age_text = (
                "未知"
                if feedback_age is None
                else f"{feedback_age:.2f}s"
            )

            node.get_logger().warn(
                "升降控制过程中/joint_states反馈短暂中断，"
                f"等待恢复 | 反馈间隔={age_text}"
            )

            if not node.wait_for_fresh_joint_feedback(
                timeout=NORMAL_FEEDBACK_RECOVERY_TIMEOUT,
                stable_count=1,
            ):
                raise RuntimeError(
                    "升降控制过程中/joint_states反馈中断，"
                    f"{NORMAL_FEEDBACK_RECOVERY_TIMEOUT:.1f}s内未恢复"
                )

            node.get_logger().info(
                "升降机/joint_states反馈已恢复，继续执行升降"
            )
            continue

        node.lift_publisher.publish(message)

        current = node.current_lift_position

        if current is None:
            raise RuntimeError(
                "升降控制过程中当前位置为空"
            )

        error = abs(current - target_height)

        if error < POS_TOL:
            lift_text = (
                f"✅ 升降到位 | 点位={point_name}, "
                f"预置点={preset_name}"
            )
            node.get_logger().info(lift_text)
            write_total_log(lift_text)
            break

        time.sleep(0.05)


# ===================== ZMQ识别 =====================
def format_inspection_for_wechat(
    preset_name: str,
    response_data: list,
) -> str:
    lines = [f"仪表识别结果 - {preset_name}"]
    lines.append("-" * 30)

    if not response_data:
        return "暂无识别结果"

    for item in response_data:
        position = item.get("position", "未知")
        value = item.get("value", "")

        if value:
            lines.append(
                f"位置 {position}: {value}"
            )
        else:
            lines.append(
                f"位置 {position}: 未知数"
            )

    return "\n".join(lines)


def request_inspection(
    socket: zmq.Socket,
    preset_name: str,
    camera_config: CameraConfig | None = None,
) -> InspectionResponse:
    request_data = {
        "action": "inspect",
        "preset_point": preset_name,
        "detect_mode": "VISION",
    }

    if camera_config:
        request_data["camera"] = (
            camera_config.model_dump()
        )

    node = _get_motion_node()
    node.get_logger().info(f"开始视觉识别 | 预置点={preset_name}")

    socket.send_json(request_data)
    response_data = socket.recv_json()

    if "data" in response_data:
        set_latest_result(
            preset_name,
            response_data["data"],
        )
        _, checked_data = notify_wechat(
            preset_name,
            response_data["data"],
        )

        if checked_data:
            notify_voice(
                node,
                checked_data,
            )

    response = InspectionResponse.model_validate(
        response_data
    )
    node.get_logger().info(f"✅ 视觉识别完成 | 预置点={preset_name}")
    return response


# ===================== 巡检流程 =====================
def run_motion_loop(
    config: MotionConfig,
    socket: zmq.Socket,
    perform_hardware_self_test: bool = True,
) -> list[tuple[str, str, InspectionResponse]]:
    responses: list[
        tuple[str, str, InspectionResponse]
    ] = []

    node = _get_motion_node()
    if perform_hardware_self_test:
        node.get_logger().info("开始视觉硬件自检")
        socket.send_json(
            {"action": "hardware_self_test"}
        )

        socket.recv_json()
        node.get_logger().info("✅ 视觉硬件自检完成")

    for point in config.navigation_points:
        node.get_logger().info(f"开始巡检导航点：{point.name}")

        navigation_ok = navigate_to(
            point.position,
            point.orientation,
        )

        if not navigation_ok:
            node.get_logger().error(
                f"导航点 {point.name} 导航失败，"
                "跳过该点位升降和识别流程"
            )
            write_total_log(
                f"导航点 {point.name} 导航失败，"
                "跳过该点位巡检"
            )
            continue

        for preset in point.presets:
            control_lift(
                preset.lift_height,
                point.name,
                preset.name,
            )

            response = request_inspection(
                socket,
                preset.name,
                preset.camera,
            )

            responses.append(
                (
                    point.name,
                    preset.name,
                    response,
                )
            )

    return responses


def navigate_to_point(
    config: MotionConfig,
    socket: zmq.Socket,
    point_name: str,
) -> list[tuple[str, str, InspectionResponse]]:
    responses: list[
        tuple[str, str, InspectionResponse]
    ] = []

    target_point = None

    for point in config.navigation_points:
        if point.name == point_name:
            target_point = point
            break

    if not target_point:
        _get_motion_node().get_logger().error(
            f"未找到名称为 {point_name} 的导航点"
        )
        return responses

    _get_motion_node().get_logger().info(
        f"开始巡检导航点：{target_point.name}"
    )
    navigation_ok = navigate_to(
        target_point.position,
        target_point.orientation,
    )

    node = _get_motion_node()

    if not navigation_ok:
        node.get_logger().error(
            f"导航点 {target_point.name} 导航失败，"
            "取消该点位升降和识别"
        )
        return responses

    for preset in target_point.presets:
        control_lift(
            preset.lift_height,
            target_point.name,
            preset.name,
        )

        response = request_inspection(
            socket,
            preset.name,
            preset.camera,
        )

        responses.append(
            (
                target_point.name,
                preset.name,
                response,
            )
        )

    return responses


def create_req_socket(
    zmq_address: str = DEFAULT_ZMQ_ADDRESS,
) -> tuple[zmq.Context, zmq.Socket]:
    context = zmq.Context()
    socket = context.socket(zmq.REQ)
    socket.connect(zmq_address)
    return context, socket


def launch(
    config_path: str | Path = DEFAULT_CONFIG_PATH,
    zmq_address: str = DEFAULT_ZMQ_ADDRESS,
    point_name: str | None = None,
    cycle: int = 1,
):
    global _motion_node

    config = load_motion_config(config_path)
    context, socket = create_req_socket(zmq_address)
    node = _get_motion_node()

    try:
        if cycle < 1:
            raise ValueError("巡检轮次 cycle 必须大于或等于1")

        perform_self_test = cycle == 1

        node.get_logger().info(
            f"视觉服务直连 | 识别={zmq_address}, "
            f"查询={QUERY_ADDRESS}"
        )
        node.get_logger().info(f"开始第 {cycle} 圈巡检")

        if not perform_self_test:
            message = (
                f"第 {cycle} 圈巡检，"
                "跳过升降机和视觉硬件自检"
            )
            node.get_logger().info(message)
            write_total_log(message)
        else:
            node.get_logger().info(
                "===== 首圈巡检，执行升降机开机自检 ====="
            )
            write_total_log(
                "===== 首圈巡检，执行升降机开机自检 ====="
            )

            homing_ok = (
                node.lift_full_homing_with_retry()
            )

            if not homing_ok:
                raise RuntimeError(
                    "升降机自检多次失败，程序终止！"
                )

            node.get_logger().info(
                "升降机自检全部完成，"
                "即将进入巡检业务流程"
            )
            write_total_log(
                "升降机自检全部完成，"
                "进入巡检业务流程"
            )

        if point_name:
            return navigate_to_point(
                config,
                socket,
                point_name,
            )

        responses = run_motion_loop(
            config,
            socket,
            perform_hardware_self_test=perform_self_test,
        )

        return responses

    except KeyboardInterrupt:
        node.get_logger().warn(
            "检测到Ctrl+C中断程序，"
            "发送当前位置保持命令"
        )

        node.hold_current_position()

        write_total_log(
            "程序被Ctrl+C强制中断，"
            "升降机保持当前高度"
        )

    except Exception as exc:
        node.get_logger().error(
            f"程序运行异常：{exc}"
        )
        write_total_log(
            f"程序运行异常：{exc}"
        )

        node.hold_current_position()
        raise

    finally:
        socket.close()
        context.term()

        if _motion_node is not None:
            _motion_node.destroy_node()
            _motion_node = None

        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="深圳展馆机器人巡检程序"
    )

    parser.add_argument(
        "--config",
        type=str,
        default=str(DEFAULT_CONFIG_PATH),
        help="导航配置YAML路径",
    )

    parser.add_argument(
        "--zmq",
        type=str,
        default=DEFAULT_ZMQ_ADDRESS,
        help="视觉识别服务ZMQ直连地址（默认8091端口）",
    )

    parser.add_argument(
        "--point",
        type=str,
        default=None,
        help="指定单一导航点巡检，不填则遍历全部点位",
    )

    parser.add_argument(
        "--cycle",
        type=int,
        default=1,
        help="当前巡检轮次，第1圈执行启动自检",
    )

    args = parser.parse_args()

    launch(
        config_path=args.config,
        zmq_address=args.zmq,
        point_name=args.point,
        cycle=args.cycle,
    )


