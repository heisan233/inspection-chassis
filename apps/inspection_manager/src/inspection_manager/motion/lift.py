import math
import time

import rclpy
from nav2_msgs.action import NavigateToPose
from rclpy.action import ActionClient
from rclpy.node import Node
from sensor_msgs.msg import JointState
from std_msgs.msg import Float64MultiArray

from ..clients.voice import init_voice_publisher
from ..core.state_machine import Cancelled

POS_TOL = 0.001

# 等待 ROS2 反馈/连接
WAIT_POS_TIMEOUT = 10.0
WAIT_CONTROLLER_TIMEOUT = 10.0
FEEDBACK_FRESH_TIMEOUT = 2
STABLE_FEEDBACK_COUNT = 5

WAKEUP_DURATION = 1.5
WAKEUP_SETTLE_TIME = 1.0
# 普通升降机控制
NORMAL_LIFT_TIMEOUT = 15.0
NORMAL_CONTROLLER_WAIT_TIMEOUT = 8.0
NORMAL_FEEDBACK_FRESH_TIMEOUT = 1.5
NORMAL_FEEDBACK_RECOVERY_TIMEOUT = 3.0


class LiftNode(Node):
    def __init__(self, lift, cancel, *, drive=True):
        super().__init__("motion_homing_node")

        self.lift = lift
        self.cancel = cancel
        self.nav_client = ActionClient(
            self,
            NavigateToPose,
            "/navigate_to_pose",
        ) if drive else None

        self.lift_publisher = self.create_publisher(
            Float64MultiArray,
            "/position_controller/commands",
            10,
        )

        if drive:
            init_voice_publisher(self)

        self.current_lift_position: float | None = None
        self.joint_state_received = False
        self.last_joint_state_time: float | None = None
        self.joint_state_message_count = 0

        self.create_subscription(
            JointState,
            "/joint_states",
            self.joint_state_callback,
            1,
        )

    def joint_state_callback(self, msg: JointState):
        if self.lift["joint"] not in msg.name:
            return

        index = msg.name.index(self.lift["joint"])

        if index >= len(msg.position):
            self.get_logger().error(
                f"/joint_states 中找到 {self.lift['joint']}，但 position 数组长度不足"
            )
            return

        if not math.isfinite(msg.position[index]):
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
            self.spin(0.1)

            new_count = self.joint_state_message_count - start_count

            if (
                new_count >= stable_count
                and self.current_lift_position is not None
                and self.is_feedback_fresh()
            ):
                return True

        message = f"等待升降机 /joint_states 新鲜反馈超时 {timeout:.1f}s"
        log.error(message)

        return False

    def wait_for_lift_controller(
        self,
        timeout: float = WAIT_CONTROLLER_TIMEOUT,
    ) -> bool:
        log = self.get_logger()
        start_time = time.monotonic()

        while time.monotonic() - start_time < timeout:
            self.spin(0.1)

            subscriber_count = self.lift_publisher.get_subscription_count()

            if subscriber_count > 0:
                return True

        message = f"等待升降机控制器连接超时 {timeout:.1f}s"
        log.error(message)

        return False

    def wait_for_lift_chain_ready(self) -> tuple[bool, str]:
        log = self.get_logger()

        log.info("===== 开始检查升降机ROS2控制链路 =====")

        self.reset_lift_feedback_state()

        if not self.wait_for_fresh_joint_feedback():
            return False, "未收到连续新鲜的 /joint_states 反馈"

        if not self.wait_for_lift_controller():
            return False, ("/position_controller/commands 没有订阅者")

        self.spin(0.1)

        if not self.is_feedback_fresh():
            return False, "控制器连接后，关节反馈已不新鲜"

        ready_message = "✅ 升降机ROS2控制链路就绪"

        log.info(ready_message)

        return True, ready_message

    def send_target_position(self, target: float):
        command = Float64MultiArray()
        command.data = [float(target)]
        self.lift_publisher.publish(command)

    def hold_current_position(self):
        if self.current_lift_position is None:
            self.get_logger().warn("当前位置未知，无法发送当前位置保持命令")
            return

        self.send_target_position(self.current_lift_position)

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
            self.spin(0.05)

            subscriber_count = self.lift_publisher.get_subscription_count()
            feedback_age = self.get_feedback_age()

            if subscriber_count <= 0:
                message = "唤醒过程中命令订阅者消失"
                log.error(message)

                return False, message

            if not self.is_feedback_fresh():
                message = f"唤醒过程中关节反馈失效 | 反馈年龄={feedback_age}"
                log.error(message)

                return False, message

            time.sleep(0.05)

        settle_start = time.monotonic()

        while time.monotonic() - settle_start < WAKEUP_SETTLE_TIME:
            self.send_target_position(hold_position)
            self.spin(0.05)

            if self.lift_publisher.get_subscription_count() <= 0:
                return False, "稳定等待期间命令订阅者消失"

            if not self.is_feedback_fresh():
                return False, "稳定等待期间关节反馈失效"

            time.sleep(0.05)

        message = "✅ 升降机控制链路唤醒完成"

        log.info(message)

        return True, message

    def spin(self, seconds):
        rclpy.spin_once(self, timeout_sec=seconds)
        if getattr(self, "guard", None):
            self.guard.check()
        if self.cancel.is_set():
            raise Cancelled()

    def move(self, target):
        if not self.lift["top"] <= target <= self.lift["home"]:
            raise ValueError("目标高度超出范围")
        try:
            self._move(target)
        except Exception:
            if self.is_feedback_fresh():
                self.hold_current_position()
            raise

    def _move(self, target_height):
        if not self.wait_for_lift_controller(timeout=NORMAL_CONTROLLER_WAIT_TIMEOUT):
            raise RuntimeError("升降控制器未连接")
        if not self.wait_for_fresh_joint_feedback(stable_count=3):
            raise RuntimeError("升降机无新鲜反馈")
        started = time.monotonic()
        while time.monotonic() - started < NORMAL_LIFT_TIMEOUT:
            self.spin(0.05)
            if not self.lift_publisher.get_subscription_count():
                raise RuntimeError("升降控制器断开")
            if not self.is_feedback_fresh(NORMAL_FEEDBACK_FRESH_TIMEOUT):
                if not self.wait_for_fresh_joint_feedback(NORMAL_FEEDBACK_RECOVERY_TIMEOUT, 1):
                    raise RuntimeError("升降反馈中断")
                continue
            self.send_target_position(target_height)
            if abs(self.current_lift_position - target_height) < POS_TOL:
                return
            time.sleep(0.05)
        raise TimeoutError("升降到位超时")
