import time

import rclpy
from action_msgs.msg import GoalStatus
from nav2_msgs.action import NavigateToPose

from ..clients.voice import notify_voice
from ..core.state_machine import Cancelled
from .homing import MotionNode
from .lift import POS_TOL
from .base_watch import BaseWatch


class PauseGoal(Exception):
    """活动目标取消并确认终止后才进入暂停。"""


def wait(node, future, deadline, cancellable=True):
    while not future.done():
        if cancellable and node.cancel.is_set():
            raise Cancelled()
        if cancellable and node.pause_event.is_set():
            raise PauseGoal()
        if time.monotonic() >= deadline:
            raise TimeoutError("导航响应超时，请确认底盘状态")
        rclpy.spin_once(node, timeout_sec=0.1)
    return future.result()


class RosMotion(MotionNode):
    guard = None
    destination = None

    def ready(self):
        if self.nav_client is None:
            raise RuntimeError("服务未授权底盘动作")
        if not self.nav_client.wait_for_server(timeout_sec=3):
            raise RuntimeError("导航服务未就绪")
        success, message = self.wait_for_lift_chain_ready()
        if not success:
            raise RuntimeError(message)

    def preflight(self, stationary):
        if stationary == self.drive_enabled:
            raise RuntimeError("设备授权与巡检模式不一致")
        self.guard = BaseWatch(self.cancel, stationary)
        self.require_stopped()
        if not stationary and not self.nav_client.wait_for_server(timeout_sec=3):
            raise RuntimeError("导航服务未就绪")
        success, message = self.wait_for_lift_chain_ready()
        if not success:
            raise RuntimeError(message)

    def require_stopped(self):
        self.guard.stopped()

    def end_route(self, report):
        if self.guard:
            watch, self.guard = self.guard, None
            watch.close()
            report["odometry"] = dict(samples=watch.samples, max_displacement_m=watch.max_shift,
                                      max_rotation_rad=watch.max_turn, fault=watch.fault)
            if watch.stationary:
                report["odometry"]["max_command_m_s"], report["odometry"]["max_command_rad_s"] = (
                    watch.command_peaks
                )
            if watch.fault:
                raise RuntimeError(watch.fault)

    def check_arrival(self, point, entry):
        self.destination = point
        self.guard.measure(point, entry, self.xy_limit, self.yaw_limit)
        self.goal_detail = entry

    def check_arrival_pose(self):
        post_lift = {}
        self.goal_detail.setdefault("before_photo", []).append(post_lift)
        self.guard.measure(self.destination, post_lift, self.xy_limit, self.yaw_limit)

    def check_height(self, target):
        if (not self.wait_for_fresh_joint_feedback(stable_count=3)
                or self.current_lift_position is None
                or abs(self.current_lift_position - target) >= POS_TOL):
            raise RuntimeError("升降机高度未确认，禁止行驶或拍摄")
        self.guard.check()
        if self.cancel.is_set():
            raise Cancelled()

    def navigate(self, point, timeout):
        if not self.drive_enabled or self.nav_client is None:
            raise RuntimeError("底盘未授权，拒绝发送导航目标")
        if self.guard:
            if self.guard.stationary:
                raise RuntimeError("原地测试禁止行车")
            self.guard.check()
            if self.pause_event.is_set():
                return False
        goal = NavigateToPose.Goal()
        goal.pose.header.frame_id = "map"
        goal.pose.header.stamp = self.get_clock().now().to_msg()
        for key, value in point.position.model_dump().items():
            setattr(goal.pose.pose.position, key, float(value))
        for key, value in point.orientation.model_dump().items():
            setattr(goal.pose.pose.orientation, key, float(value))
        if self.cancel.is_set():
            raise Cancelled()
        if self.pause_event.is_set():
            return False
        if self.guard:
            self.check_height(self.lift["travel"])
            if self.pause_event.is_set():
                return False
            self.guard.locked = False
            self.guard.still_since = 0.0
        handle = wait(self, self.nav_client.send_goal_async(goal), time.monotonic() + 10, False)
        if handle is None:
            raise RuntimeError("导航目标状态未知，请检查底盘")
        if not handle.accepted:
            return False
        result = handle.get_result_async()
        try:
            outcome = wait(self, result, time.monotonic() + timeout)
        except (Cancelled, TimeoutError, PauseGoal) as exc:
            deadline = time.monotonic() + 10
            wait(self, handle.cancel_goal_async(), deadline, False)
            outcome = wait(self, result, deadline, False)
            if outcome.status not in (
                GoalStatus.STATUS_CANCELED,
                GoalStatus.STATUS_SUCCEEDED,
                GoalStatus.STATUS_ABORTED,
            ):
                raise RuntimeError("未确认导航终止，请检查底盘")
            if isinstance(exc, PauseGoal):
                self.require_stopped()
                return False
            raise
        return outcome.status == GoalStatus.STATUS_SUCCEEDED

    def speak(self, readings):
        notify_voice(self, readings)
