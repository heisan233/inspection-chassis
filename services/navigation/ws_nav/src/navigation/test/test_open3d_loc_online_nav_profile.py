import pathlib
import unittest

try:
    import yaml
except ModuleNotFoundError as exc:
    raise unittest.SkipTest(f'PyYAML is not installed in this environment: {exc}')

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
CONFIG_FILE = REPO_ROOT / 'navigation' / 'config' / 'robots' / 'mid360s_robot' / 'open3d_loc.yaml'


class Open3dLocOnlineNavProfileTest(unittest.TestCase):
    def test_mid360s_online_localization_profile_is_navigation_friendly(self):
        data = yaml.safe_load(CONFIG_FILE.read_text(encoding='utf-8'))
        params = data['global_localization_node']['ros__parameters']

        self.assertTrue(params['enable_online_localization'])
        self.assertLessEqual(params['loc_frequence'], 0.5)
        self.assertLessEqual(params['maxpoints_source'], 30000)
        self.assertLessEqual(params['maxpoints_target'], 120000)
        self.assertGreaterEqual(params['threshold_fitness'], 0.95)
        self.assertGreaterEqual(params['dis_updatemap'], 2.0)
        self.assertLessEqual(params['max_online_translation_jump_m'], 0.3)
        self.assertLessEqual(params['max_online_yaw_jump_deg'], 12.0)


if __name__ == '__main__':
    unittest.main()
