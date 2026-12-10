import importlib.util
import pathlib
import unittest


SCRIPT = pathlib.Path(__file__).resolve().parents[1] / 'scripts' / 'diagnose_time_sync.py'


def load_module():
    spec = importlib.util.spec_from_file_location('diagnose_time_sync', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class DiagnoseTimeSyncTest(unittest.TestCase):
    def test_renders_topic_and_tf_offsets_against_now_and_lidar_reference(self):
        module = load_module()
        rows = [
            module.StampRow('/livox/lidar', 100.000, 100.050),
            module.StampRow('/livox/imu', 100.003, 100.050),
            module.StampRow('/odom_lio', 100.098, 100.150),
            module.StampRow('/scan', 100.098, 100.151),
            module.StampRow('tf odom->base_link', 100.098, 100.152),
        ]

        rendered = module.render_snapshot(rows, reference_name='/livox/lidar')

        self.assertIn('source', rendered)
        self.assertIn('stamp', rendered)
        self.assertIn('now-stamp(ms)', rendered)
        self.assertIn('stamp-/livox/lidar(ms)', rendered)
        self.assertIn('/livox/lidar', rendered)
        self.assertIn('/livox/imu', rendered)
        self.assertIn('/odom_lio', rendered)
        self.assertIn('/scan', rendered)
        self.assertIn('tf odom->base_link', rendered)
        self.assertIn('+3.000', rendered)
        self.assertIn('+98.000', rendered)

    def test_declares_expected_default_topics_and_tf_frames(self):
        module = load_module()

        parser = module.build_parser()
        args = parser.parse_args([])

        self.assertEqual('/livox/lidar', args.lidar_topic)
        self.assertEqual('/livox/imu', args.imu_topic)
        self.assertEqual('/odom_lio', args.odom_topic)
        self.assertEqual('/scan', args.scan_topic)
        self.assertEqual('odom', args.tf_parent)
        self.assertEqual('base_link', args.tf_child)

    def test_drains_multiple_ready_callbacks_without_waiting(self):
        module = load_module()

        class FakeRclpy:
            def __init__(self):
                self.calls = []

            def ok(self):
                return True

            def spin_once(self, node, timeout_sec):
                self.calls.append((node, timeout_sec))

        fake_rclpy = FakeRclpy()
        fake_node = object()

        module.drain_ready_callbacks(fake_rclpy, fake_node, max_callbacks=3)

        self.assertEqual(
            [(fake_node, 0.0), (fake_node, 0.0), (fake_node, 0.0)],
            fake_rclpy.calls,
        )


if __name__ == '__main__':
    unittest.main()
