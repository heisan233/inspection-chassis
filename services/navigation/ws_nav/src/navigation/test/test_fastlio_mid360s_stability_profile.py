import pathlib
import unittest

try:
    import yaml
except ModuleNotFoundError as exc:
    raise unittest.SkipTest(f'PyYAML is not installed in this environment: {exc}')

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
CONFIG_FILE = REPO_ROOT / 'FAST_LIO' / 'config' / 'mid360s.yaml'


class FastLioMid360sStabilityProfileTest(unittest.TestCase):
    def test_mid360s_uses_more_conservative_filtering(self):
        data = yaml.safe_load(CONFIG_FILE.read_text(encoding='utf-8'))
        params = data['/**']['ros__parameters']

        self.assertGreaterEqual(params['point_filter_num'], 5)
        self.assertGreaterEqual(params['filter_size_surf'], 0.2)
        self.assertGreaterEqual(params['filter_size_map'], 0.2)
        self.assertGreaterEqual(params['preprocess']['blind'], 1.0)


if __name__ == '__main__':
    unittest.main()
