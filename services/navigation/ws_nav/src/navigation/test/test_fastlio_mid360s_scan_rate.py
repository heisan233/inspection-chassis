import pathlib
import re
import unittest

try:
    import yaml
except ModuleNotFoundError as exc:
    raise unittest.SkipTest(f'PyYAML is not installed in this environment: {exc}')

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
FASTLIO_CONFIG = REPO_ROOT / 'FAST_LIO' / 'config' / 'mid360s.yaml'
LIVOX_LAUNCH = REPO_ROOT / 'livox_ros_driver2' / 'launch_ROS2' / 'msg_MID360s_launch.py'


class FastLioMid360sScanRateTest(unittest.TestCase):
    def test_fastlio_scan_rate_matches_mid360s_driver_publish_freq(self):
        config = yaml.safe_load(FASTLIO_CONFIG.read_text(encoding='utf-8'))
        scan_rate = config['/**']['ros__parameters']['preprocess']['scan_rate']

        launch_text = LIVOX_LAUNCH.read_text(encoding='utf-8')
        match = re.search(r'publish_freq\s*=\s*([0-9.]+)', launch_text)
        self.assertIsNotNone(match)
        publish_freq = float(match.group(1))

        self.assertEqual(scan_rate, int(publish_freq))


if __name__ == '__main__':
    unittest.main()
