import pathlib
import unittest


REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
SENSORS_LAUNCH = REPO_ROOT / 'navigation' / 'launch' / 'sensors.launch.py'


class SensorsLaunchContractTest(unittest.TestCase):
    def test_pointcloud_to_laserscan_consumes_imu_frame_cloud_topic(self):
        source = SENSORS_LAUNCH.read_text(encoding='utf-8')

        self.assertIn("('cloud_in', '/cloud_registered_imu')", source)
        self.assertNotIn('/cloud_registered_base', source)


if __name__ == '__main__':
    unittest.main()
