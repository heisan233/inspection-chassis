"""只使用模拟反馈与动作句柄。无需 rclpy.init，不连接设备。"""

from threading import Event
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

from action_msgs.msg import GoalStatus
from nav_msgs.msg import Odometry
from rclpy.time import Time

from inspection_manager.core.state_machine import Cancelled
from inspection_manager.motion import navigation
from inspection_manager.motion.base_watch import BaseWatch
from inspection_manager.motion.navigation import RosMotion


def target():
    return NS(position=NS(model_dump=lambda: dict(x=0, y=0, z=0)),
              orientation=NS(model_dump=lambda: dict(x=0, y=0, z=0, w=1)))


class FeedbackTest(unittest.TestCase):
    def setUp(self):
        self.watch = BaseWatch.__new__(BaseWatch)
        self.watch.cancel = Mock()
        self.watch.cancel.is_set.return_value = False
        self.watch.worker = Mock()
        self.watch.fault = ""
        self.watch.locked = True
        self.watch.motion_active = set()
        self.watch.origin = None
        self.watch.still_since = 0.
        self.watch.samples = 0
        self.watch.max_shift = self.watch.max_turn = 0
        self.watch.node = Mock()
        self.watch.node.get_clock().now.return_value = Time(seconds=10)
        self.watch.buffer = Mock()

    def test_active_goal_is_a_fault_during_camera_steps(self):
        self.watch.action_status(NS(status_list=[NS(status=2)]), "follow_path")
        self.assertIn("follow_path", self.watch.motion_active)
        self.watch.cancel.set.assert_called()

    def test_motion_check_uses_velocity_not_distance_to_target(self):
        msg = Odometry()
        msg.pose.pose.orientation.w = 1.
        self.watch.odometry(msg)
        msg.pose.pose.position.x = .5
        self.watch.odometry(msg)
        self.assertFalse(self.watch.fault)
        msg.twist.twist.linear.x = .1
        self.watch.odometry(msg)
        self.assertTrue(self.watch.fault)


class GoalTests(unittest.TestCase):
    def setUp(self):
        self.node = Mock()
        self.node.drive_enabled = True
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
                if isinstance(exception, TimeoutError):
                    self.assertFalse(RosMotion.navigate(self.node, target(), 30))
                else:
                    with self.assertRaises(Cancelled):
                        RosMotion.navigate(self.node, target(), 30)
        self.assertEqual(self.handle.cancel_goal_async.call_count, 2)

    def test_rejected_or_aborted_goal_is_a_point_failure(self):
        with patch.object(navigation, "wait", return_value=NS(accepted=False)):
            self.assertFalse(RosMotion.navigate(self.node, target(), 30))
        with patch.object(navigation, "wait", side_effect=[
            self.handle, NS(status=GoalStatus.STATUS_ABORTED),
        ]):
            self.assertFalse(RosMotion.navigate(self.node, target(), 30))

    def test_unconfirmed_cancel_blocks_resume(self):
        with patch.object(navigation, "wait", side_effect=[
            self.handle, navigation.PauseGoal(), None, NS(status=GoalStatus.STATUS_EXECUTING),
        ]):
            with self.assertRaisesRegex(RuntimeError, "未确认导航终止"):
                RosMotion.navigate(self.node, target(), 30)
        self.node.require_stopped.assert_not_called()


if __name__ == "__main__":
    unittest.main()
