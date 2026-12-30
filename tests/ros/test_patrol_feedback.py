"""只使用模拟反馈与动作句柄。无需 rclpy.init，不连接设备。"""

import math
from threading import Event
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

from action_msgs.msg import GoalStatus
from geometry_msgs.msg import TransformStamped, Twist
from nav_msgs.msg import Odometry
from rclpy.time import Time

from inspection_manager.config import Point
from inspection_manager.core.state_machine import Cancelled
from inspection_manager.motion import base_watch, navigation
from inspection_manager.motion.base_watch import BaseWatch
from inspection_manager.motion.navigation import RosMotion


def target(angle=0):
    return Point(name="test", position=dict(x=0, y=0, z=0),
                 orientation=dict(x=0, y=0, z=math.sin(angle/2), w=math.cos(angle/2)))


class FeedbackTest(unittest.TestCase):
    def setUp(self):
        self.watch = BaseWatch.__new__(BaseWatch)
        self.watch.cancel = Mock()
        self.watch.cancel.is_set.return_value = False
        self.watch.worker = Mock()
        self.watch.fault = ""
        self.watch.stationary = self.watch.locked = True
        self.watch.command_peaks = [0, 0]
        self.watch.motion_active = set()
        self.watch.origin = None
        self.watch.still_since = 0.
        self.watch.samples = 0
        self.watch.max_shift = self.watch.max_turn = 0
        self.watch.node = Mock()
        self.watch.node.get_clock().now.return_value = Time(seconds=10)
        self.watch.buffer = Mock()

    def test_stationary_velocity_and_goal_are_faults(self):
        msg = Twist()
        msg.angular.z = float("nan")
        self.watch.velocity(msg)
        self.watch.cancel.set.assert_called()
        self.watch.action_status(NS(status_list=[NS(status=2)]), "follow_path")
        self.assertIn("follow_path", self.watch.motion_active)

    def test_odom_drift_is_a_fault_even_with_zero_twist(self):
        msg = Odometry()
        msg.pose.pose.orientation.w = 1.
        self.watch.odometry(msg)
        self.assertFalse(self.watch.fault)
        msg.pose.pose.position.x = .01
        self.watch.odometry(msg)
        self.assertTrue(self.watch.fault)

    def test_pose_requires_three_distinct_consecutive_samples(self):
        def feedback(stamp, x):
            msg = TransformStamped()
            msg.header.stamp = Time(seconds=9, nanoseconds=stamp).to_msg()
            msg.transform.translation.x = x
            msg.transform.rotation.w = 1.
            return msg

        self.watch.buffer.lookup_transform.side_effect = [
            feedback(1, .01), feedback(1, .01), feedback(2, .3),
            feedback(3, 0.), feedback(4, 0.), feedback(5, 0.)]
        detail = {}
        self.watch.measure(target(), detail, .08, .15)
        self.assertEqual(len(detail["samples"]), 5)
        self.assertEqual(detail["samples"][-1]["stamp_ns"], 9000000005)
        self.assertEqual(self.watch.buffer.lookup_transform.call_count, 6)

    def test_old_transform_and_wraparound(self):
        with patch.object(base_watch, "pose_sample", side_effect=[
                (target().model_dump(), 6), (target().model_dump(), 4)]):
            with self.assertRaisesRegex(RuntimeError, "时间倒退"):
                self.watch.measure(target(), {}, .08, .15)
        _, delta = base_watch.pose_error(target(math.pi-.02), target(-math.pi+.02).model_dump())
        self.assertAlmostEqual(delta, .04)


class GoalTests(unittest.TestCase):
    def setUp(self):
        self.node = Mock()
        self.node.drive_enabled = True
        self.node.guard.stationary = False
        self.node.cancel = Event()
        self.node.pause_event = Event()
        self.node.get_clock().now.return_value = Time(seconds=1)
        self.node.lift = {"travel": 0.0}
        self.node.current_lift_position = 0.
        self.node.check_height.side_effect = lambda height: RosMotion.check_height(self.node, height)
        self.handle = Mock(accepted=True)
        self.node.nav_client.send_goal_async.return_value.result.return_value = self.handle

    def test_disabled_or_wrong_lift_height_never_sends(self):
        for attr, value in (("drive_enabled", False), ("current_lift_position", -.5)):
            with patch.object(self.node, attr, value), self.assertRaises(RuntimeError):
                RosMotion.navigate(self.node, target(), 30)
        self.node.nav_client.send_goal_async.assert_not_called()

    def test_pause_waits_for_terminal_state_and_stop(self):
        with patch.object(navigation, "wait", side_effect=[
            self.handle, navigation.PauseGoal(), None, NS(status=GoalStatus.STATUS_CANCELED),
        ]):
            self.assertFalse(RosMotion.navigate(self.node, target(), 30))
        self.handle.cancel_goal_async.assert_called_once()
        self.node.require_stopped.assert_called_once()

    def test_stop_and_timeout_cancel_the_specific_goal(self):
        for exception in (Cancelled(), TimeoutError()):
            with patch.object(navigation, "wait", side_effect=[
                self.handle, exception, None, NS(status=GoalStatus.STATUS_CANCELED),
            ]):
                with self.assertRaises(type(exception)):
                    RosMotion.navigate(self.node, target(), 30)
        self.assertEqual(self.handle.cancel_goal_async.call_count, 2)

    def test_unconfirmed_cancel_blocks_resume(self):
        with patch.object(navigation, "wait", side_effect=[
            self.handle, navigation.PauseGoal(), None, NS(status=GoalStatus.STATUS_EXECUTING),
        ]):
            with self.assertRaisesRegex(RuntimeError, "未确认导航终止"):
                RosMotion.navigate(self.node, target(), 30)
        self.node.require_stopped.assert_not_called()


if __name__ == "__main__":
    unittest.main()
