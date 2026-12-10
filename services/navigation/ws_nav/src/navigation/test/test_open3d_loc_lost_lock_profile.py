import pathlib
import unittest

try:
    import yaml
except ModuleNotFoundError as exc:
    raise unittest.SkipTest(f'PyYAML is not installed in this environment: {exc}')

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
CONFIG_FILE = REPO_ROOT / 'navigation' / 'config' / 'robots' / 'mid360s_robot' / 'open3d_loc.yaml'
SOURCE_FILE = REPO_ROOT / 'open3d_loc' / 'src' / 'global_localization.cpp'


class Open3dLocLostLockProfileTest(unittest.TestCase):
    def test_mid360s_configures_lost_lock_guard(self):
        data = yaml.safe_load(CONFIG_FILE.read_text(encoding='utf-8'))
        params = data['global_localization_node']['ros__parameters']

        self.assertIn('max_consecutive_low_fitness', params)
        self.assertGreaterEqual(params['max_consecutive_low_fitness'], 3)
        self.assertIn('lost_lock_fitness_threshold', params)
        self.assertLess(params['lost_lock_fitness_threshold'], params['threshold_fitness'])

    def test_source_contains_lost_lock_guard(self):
        source = SOURCE_FILE.read_text(encoding='utf-8')
        self.assertIn('consecutive_low_fitness_count_', source)
        self.assertIn('lost_lock_fitness_threshold_', source)
        self.assertIn('Localization lost lock after', source)
        self.assertIn('if (localization_lost_lock_snapshot)', source)
        self.assertIn('Manual initial pose received, clearing lost-lock protection state', source)


if __name__ == '__main__':
    unittest.main()
