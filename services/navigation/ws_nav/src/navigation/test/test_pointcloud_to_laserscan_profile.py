import pathlib
import unittest

try:
    import yaml
except ModuleNotFoundError as exc:
    raise unittest.SkipTest(f'PyYAML is not installed in this environment: {exc}')

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
MID360S_CONFIG = REPO_ROOT / 'navigation' / 'config' / 'robots' / 'mid360s_robot' / 'pointcloud_to_laserscan.yaml'


class PointcloudToLaserScanProfileTest(unittest.TestCase):
    def test_mid360s_profile_uses_base_link_height_slice_for_indoor_navigation(self):
        data = yaml.safe_load(MID360S_CONFIG.read_text(encoding='utf-8'))
        params = data['pointcloud_to_laserscan']['ros__parameters']

        self.assertEqual('base_link', params['target_frame'])
        self.assertEqual(0.2, params['min_height'])
        self.assertEqual(1.8, params['max_height'])


if __name__ == '__main__':
    unittest.main()
