import pathlib
import unittest

try:
    import yaml
except ModuleNotFoundError as exc:
    raise unittest.SkipTest(f'PyYAML is not installed in this environment: {exc}')

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
CONFIG_FILES = [
    REPO_ROOT / 'navigation' / 'config' / 'robots' / 'default' / 'open3d_loc.yaml',
]
MID360S_CONFIG = REPO_ROOT / 'navigation' / 'config' / 'robots' / 'mid360s_robot' / 'open3d_loc.yaml'


class Open3dLocParamsTest(unittest.TestCase):
    def test_online_localization_is_disabled_by_default(self):
        for config_file in CONFIG_FILES:
            data = yaml.safe_load(config_file.read_text(encoding='utf-8'))
            params = data['global_localization_node']['ros__parameters']
            self.assertIn('enable_online_localization', params, str(config_file))
            self.assertFalse(params['enable_online_localization'], str(config_file))

    def test_initialization_attempt_limit_is_configured(self):
        for config_file in CONFIG_FILES:
            data = yaml.safe_load(config_file.read_text(encoding='utf-8'))
            params = data['global_localization_node']['ros__parameters']
            self.assertIn('max_initialization_attempts', params, str(config_file))
            self.assertGreater(params['max_initialization_attempts'], 0, str(config_file))

    def test_mid360s_profile_uses_base_link_for_base_and_motion(self):
        data = yaml.safe_load(MID360S_CONFIG.read_text(encoding='utf-8'))
        frames = data['global_localization_node']['ros__parameters']['frames']
        self.assertEqual('base_link', frames['base'])
        self.assertEqual('base_link', frames['motion'])

    def test_mid360s_profile_publishes_map_to_odom_tf_fast_enough_for_nav2(self):
        data = yaml.safe_load(MID360S_CONFIG.read_text(encoding='utf-8'))
        params = data['global_localization_node']['ros__parameters']

        self.assertGreaterEqual(params['map_to_odom_tf_publish_frequency'], 20.0)
        self.assertNotIn('map_to_odom_tf_time_offset', params)

    def test_default_profile_uses_base_link_for_base_and_motion(self):
        data = yaml.safe_load(CONFIG_FILES[0].read_text(encoding='utf-8'))
        frames = data['global_localization_node']['ros__parameters']['frames']
        self.assertEqual('base_link', frames['base'])
        self.assertEqual('base_link', frames['motion'])


if __name__ == '__main__':
    unittest.main()
