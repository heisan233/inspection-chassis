import importlib.util
import math
import pathlib
import tempfile
import types
import unittest

try:
    import tf2_ros
except ModuleNotFoundError as exc:
    raise unittest.SkipTest(f'ROS 2 Python packages are not installed: {exc}')


SCRIPT_FILE = pathlib.Path(__file__).resolve().parents[1] / 'scripts' / 'target_pose_delta_monitor.py'


def load_module():
    spec = importlib.util.spec_from_file_location('target_pose_delta_monitor', SCRIPT_FILE)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def pose_stamped(x, y, yaw, frame_id='map'):
    half_yaw = yaw / 2.0
    return types.SimpleNamespace(
        header=types.SimpleNamespace(frame_id=frame_id),
        pose=types.SimpleNamespace(
            position=types.SimpleNamespace(x=x, y=y),
            orientation=types.SimpleNamespace(
                x=0.0,
                y=0.0,
                z=math.sin(half_yaw),
                w=math.cos(half_yaw),
            ),
        ),
    )


class FakeLogger:
    def __init__(self):
        self.messages = []

    def info(self, message):
        self.messages.append(message)

    def warn(self, message, **_kwargs):
        self.messages.append(message)


class TargetPoseDeltaMonitorTest(unittest.TestCase):
    def test_load_goal_tolerances_uses_current_nav2_goal_checker(self):
        module = load_module()
        with tempfile.TemporaryDirectory() as temp_dir:
            params_file = pathlib.Path(temp_dir) / 'nav2_params.yaml'
            params_file.write_text(
                """
controller_server:
  ros__parameters:
    current_goal_checker: precise_goal_checker
    goal_checker_plugins: [general_goal_checker, precise_goal_checker]
    general_goal_checker:
      plugin: nav2_controller::SimpleGoalChecker
      xy_goal_tolerance: 0.25
      yaw_goal_tolerance: 0.25
    precise_goal_checker:
      plugin: nav2_controller::SimpleGoalChecker
      xy_goal_tolerance: 0.1
      yaw_goal_tolerance: 0.15
""",
                encoding='utf-8',
            )

            xy_tolerance, yaw_tolerance, source = module.load_goal_tolerances(
                str(params_file),
                fallback_xy=0.5,
                fallback_yaw=0.6,
            )

        self.assertEqual(0.1, xy_tolerance)
        self.assertEqual(0.15, yaw_tolerance)
        self.assertEqual('nav2_params:precise_goal_checker', source)

    def test_log_target_delta_uses_tf_pose_and_reports_tolerance(self):
        module = load_module()
        logger = FakeLogger()

        transform = types.SimpleNamespace(
            transform=types.SimpleNamespace(
                translation=types.SimpleNamespace(x=1.0, y=1.0),
                rotation=types.SimpleNamespace(x=0.0, y=0.0, z=0.0, w=1.0),
            )
        )
        tf_buffer = types.SimpleNamespace(
            lookup_transform=lambda *_args, **_kwargs: transform
        )
        monitor = types.SimpleNamespace(
            active_goal=pose_stamped(1.1, 1.2, 0.1),
            robot_frame='base_link',
            tf_timeout=0.2,
            xy_goal_tolerance=0.25,
            yaw_goal_tolerance=0.25,
            tf_buffer=tf_buffer,
            get_logger=lambda: logger,
        )

        module.TargetPoseDeltaMonitor._log_target_delta(monitor)

        self.assertIsNone(monitor.active_goal)
        self.assertTrue(any('xy=0.224/0.250 m' in message for message in logger.messages))
        self.assertTrue(any('yaw=0.100/0.250 rad' in message for message in logger.messages))
        self.assertTrue(any('in_tolerance=True' in message for message in logger.messages))

    def test_nav2_succeeded_status_clears_active_goal(self):
        module = load_module()
        logger = FakeLogger()
        succeeded_status = types.SimpleNamespace(
            status=module.GoalStatus.STATUS_SUCCEEDED,
            goal_info=types.SimpleNamespace(
                goal_id=types.SimpleNamespace(uuid=[1] * 16),
                stamp=types.SimpleNamespace(sec=12, nanosec=0),
            ),
        )
        monitor = types.SimpleNamespace(
            active_goal=pose_stamped(3.0, 4.0, 0.0),
            active_goal_received_ns=10_000_000_000,
            seen_succeeded_goal_ids=set(),
            get_logger=lambda: logger,
        )

        module.TargetPoseDeltaMonitor._on_nav2_status(
            monitor,
            types.SimpleNamespace(status_list=[succeeded_status]),
        )

        self.assertIsNone(monitor.active_goal)
        self.assertIn(tuple([1] * 16), monitor.seen_succeeded_goal_ids)
        self.assertTrue(any('nav2 reported target reached' in message for message in logger.messages))

    def test_stale_nav2_succeeded_status_does_not_clear_new_goal(self):
        module = load_module()
        logger = FakeLogger()
        stale_status = types.SimpleNamespace(
            status=module.GoalStatus.STATUS_SUCCEEDED,
            goal_info=types.SimpleNamespace(
                goal_id=types.SimpleNamespace(uuid=[2] * 16),
                stamp=types.SimpleNamespace(sec=4, nanosec=0),
            ),
        )
        monitor = types.SimpleNamespace(
            active_goal=pose_stamped(3.0, 4.0, 0.0),
            active_goal_received_ns=10_000_000_000,
            seen_succeeded_goal_ids=set(),
            get_logger=lambda: logger,
        )

        module.TargetPoseDeltaMonitor._on_nav2_status(
            monitor,
            types.SimpleNamespace(status_list=[stale_status]),
        )

        self.assertIsNotNone(monitor.active_goal)
        self.assertIn(tuple([2] * 16), monitor.seen_succeeded_goal_ids)
        self.assertFalse(any('nav2 reported target reached' in message for message in logger.messages))

    def test_nav2_succeeded_status_with_small_goal_stamp_skew_clears_active_goal(self):
        module = load_module()
        logger = FakeLogger()
        succeeded_status = types.SimpleNamespace(
            status=module.GoalStatus.STATUS_SUCCEEDED,
            goal_info=types.SimpleNamespace(
                goal_id=types.SimpleNamespace(uuid=[3] * 16),
                stamp=types.SimpleNamespace(sec=9, nanosec=900_000_000),
            ),
        )
        monitor = types.SimpleNamespace(
            active_goal=pose_stamped(3.0, 4.0, 0.0),
            active_goal_received_ns=10_000_000_000,
            seen_succeeded_goal_ids=set(),
            get_logger=lambda: logger,
        )

        module.TargetPoseDeltaMonitor._on_nav2_status(
            monitor,
            types.SimpleNamespace(status_list=[succeeded_status]),
        )

        self.assertIsNone(monitor.active_goal)
        self.assertIn(tuple([3] * 16), monitor.seen_succeeded_goal_ids)
        self.assertTrue(any('nav2 reported target reached' in message for message in logger.messages))


if __name__ == '__main__':
    unittest.main()
