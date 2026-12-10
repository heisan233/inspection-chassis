import pathlib
import unittest


REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
OPEN3D_FASTLIO_RVIZ = REPO_ROOT / 'open3d_loc' / 'rviz_cfg' / 'fastlio.rviz'


class RvizTopicsTest(unittest.TestCase):
    def test_open3d_fastlio_rviz_uses_current_imu_cloud_topic(self):
        source = OPEN3D_FASTLIO_RVIZ.read_text(encoding='utf-8')

        self.assertIn('Name: CloudRegisteredImu', source)
        self.assertIn('Value: /cloud_registered_imu', source)
        self.assertNotIn('/cloud_registered_body_1', source)
        self.assertNotIn('/cloud_registered_base', source)


if __name__ == '__main__':
    unittest.main()
