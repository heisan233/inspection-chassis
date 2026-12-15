import time

import rclpy
from action_msgs.msg import GoalStatus
from nav2_msgs.action import NavigateToPose

from ..clients.voice import notify_voice
from ..core.state_machine import Cancelled
from .homing import MotionNode


def wait(node, future, deadline, cancellable=True):
    while not future.done():
        if cancellable and node.cancel.is_set():
            raise Cancelled()
        if time.monotonic() >= deadline:
            raise TimeoutError("导航响应超时，请确认底盘状态")
        rclpy.spin_once(node, timeout_sec=0.1)
    return future.result()


class RosMotion(MotionNode):
    def ready(self):
        if not self.nav_client.wait_for_server(timeout_sec=3):
            raise RuntimeError("导航服务未就绪")
        success, message = self.wait_for_lift_chain_ready()
        if not success:
            raise RuntimeError(message)

    def navigate(self, point, timeout):
        goal = NavigateToPose.Goal()
        goal.pose.header.frame_id = "map"
        goal.pose.header.stamp = self.get_clock().now().to_msg()
        for key, value in point.position.model_dump().items():
            setattr(goal.pose.pose.position, key, float(value))
        for key, value in point.orientation.model_dump().items():
            setattr(goal.pose.pose.orientation, key, float(value))
        if self.cancel.is_set():
            raise Cancelled()
        handle = wait(self, self.nav_client.send_goal_async(goal), time.monotonic() + 10, False)
        if handle is None:
            raise RuntimeError("导航目标状态未知，请检查底盘")
        if not handle.accepted:
            return False
        result = handle.get_result_async()
        try:
            outcome = wait(self, result, time.monotonic() + timeout)
        except (Cancelled, TimeoutError):
            deadline = time.monotonic() + 10
            wait(self, handle.cancel_goal_async(), deadline, False)
            outcome = wait(self, result, deadline, False)
            if outcome.status not in (
                GoalStatus.STATUS_CANCELED,
                GoalStatus.STATUS_SUCCEEDED,
                GoalStatus.STATUS_ABORTED,
            ):
                raise RuntimeError("未确认导航终止，请检查底盘")
            raise
        return outcome.status == GoalStatus.STATUS_SUCCEEDED

    def speak(self, readings):
        notify_voice(self, readings)
