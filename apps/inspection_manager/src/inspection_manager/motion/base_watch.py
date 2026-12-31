"""用独立的只读 ROS 节点监测底盘，阻塞拍摄时仍接收反馈。"""

import math
import threading
import time

import rclpy
from action_msgs.msg import GoalStatusArray
from nav_msgs.msg import Odometry
from rclpy.executors import SingleThreadedExecutor
from rclpy.qos import qos_profile_sensor_data
from std_msgs.msg import Float32
from tf2_ros import Buffer, TransformListener

from services.navigation.scripts.functions.record_waypoint import current_pose

from ..core.state_machine import Cancelled


class BaseWatch:
    def __init__(self, cancel):
        self.cancel = cancel
        self.node = rclpy.create_node("inspection_base_watch", start_parameter_services=False)
        self.executor = SingleThreadedExecutor()
        self.executor.add_node(self.node)
        self.halt = threading.Event()
        self.armed = False
        self.fault = ""
        self.locked = True
        self.latest_odom = self.latest_fit = self.still_since = 0.0
        self.samples = 0
        self.origin = None
        self.max_shift = self.max_turn = 0.0
        self.motion_active = set()
        self.buffer = Buffer(node=self.node)
        self.listener = TransformListener(self.buffer, self.node)
        sub = self.node.create_subscription
        sub(Odometry, "/diffbot_base_controller/odom", self.odometry, qos_profile_sensor_data)
        sub(Float32, "/localization_3d_confidence", self.confidence, qos_profile_sensor_data)
        for action in ("navigate_to_pose", "navigate_through_poses", "follow_path", "follow_waypoints"):
            sub(GoalStatusArray, f"/{action}/_action/status",
                lambda msg, name=action: self.action_status(msg, name), qos_profile_sensor_data)
        self.worker = threading.Thread(target=self.monitor, name="base-feedback")
        self.worker.start()

    def fail(self, reason):
        if not self.fault:
            self.fault = reason
        self.cancel.set()

    def action_status(self, msg, name):
        if any(item.status in (1, 2, 3) for item in msg.status_list):
            self.motion_active.add(name)
            if self.locked:
                self.fail(f"静止工序发现活动目标 {name}")
        else:
            self.motion_active.discard(name)

    def odometry(self, msg):
        v, p = msg.twist.twist, msg.pose.pose
        speed = math.hypot(v.linear.x, v.linear.y)
        turn = abs(v.angular.z)
        x, y = p.position.x, p.position.y
        heading = 2 * math.atan2(p.orientation.z, p.orientation.w)
        if not all(math.isfinite(n) for n in (speed, turn, x, y, heading)):
            self.fail("里程计数据无效")
            return
        now = time.monotonic()
        self.samples += 1
        self.latest_odom = now
        if self.origin is None:
            self.origin = x, y, heading
        shift = math.hypot(x - self.origin[0], y - self.origin[1])
        angle = abs(math.remainder(heading - self.origin[2], 2 * math.pi))
        self.max_shift = max(self.max_shift, shift)
        self.max_turn = max(self.max_turn, angle)
        if speed > 0.002 or turn > 0.002:
            self.still_since = 0.0
            if self.locked:
                self.fail("静止工序检测到底盘运动")
        elif not self.still_since:
            self.still_since = now

    def confidence(self, msg):
        if 0.80 <= msg.data <= 1.0:
            self.latest_fit = time.monotonic()
        elif self.armed:
            self.fail("定位信心低于 0.80 或数据无效")

    def monitor(self):
        try:
            while not self.halt.is_set():
                self.executor.spin_once(timeout_sec=0.08)
                if self.armed:
                    now = time.monotonic()
                    if now - self.latest_odom > 1.0:
                        self.fail("底盘里程计中断")
                    if now - self.latest_fit > 5:
                        self.fail("定位信心已过期")
                    current_pose(self.node, self.buffer, 2.0)
        except Exception as exc:
            self.fail(f"底盘状态监测失败：{exc}")

    def check(self):
        if not self.worker.is_alive() and not self.fault:
            raise RuntimeError("底盘监测已退出")
        if self.fault:
            raise RuntimeError(self.fault)

    def stopped(self):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            self.check()
            if self.cancel.is_set():
                raise Cancelled()
            now = time.monotonic()
            if (self.still_since and now - self.still_since >= 0.6
                    and now - self.latest_odom < 0.3 and not self.motion_active
                    and now - self.latest_fit < 5):
                try:
                    current_pose(self.node, self.buffer, 2.0)
                except ValueError:
                    time.sleep(0.1)
                    continue
                self.locked = self.armed = True
                self.check()
                return
            self.cancel.wait(0.05)
        raise RuntimeError("未确认底盘停稳、定位或控制权空闲")

    def close(self):
        self.halt.set()
        self.worker.join()
        self.executor.shutdown()
        self.listener.unregister()
        self.node.destroy_node()
