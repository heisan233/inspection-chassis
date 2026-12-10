import json
import math
import pathlib
import unittest

try:
    import yaml
except ModuleNotFoundError as exc:
    raise unittest.SkipTest(f'PyYAML is not installed in this environment: {exc}')

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
ROBOT_FRAMES = REPO_ROOT / 'navigation' / 'config' / 'robots' / 'mid360s_robot' / 'robot_frames.yaml'
LIVOX_CONFIG = REPO_ROOT / 'livox_ros_driver2' / 'config' / 'MID360s_config.json'


class Mid360sMountConfigTest(unittest.TestCase):
    def test_robot_profile_models_imu_height_relative_to_base_link(self):
        data = yaml.safe_load(ROBOT_FRAMES.read_text(encoding='utf-8'))
        base_to_imu = data['/**']['ros__parameters']['tf']['base_to_imu']
        base_to_motion = data['/**']['ros__parameters']['tf']['base_to_motion']

        self.assertEqual([0.0, 0.0, 1.67862], base_to_imu['xyz'])
        self.assertAlmostEqual(0.0, base_to_imu['rpy'][0], places=5)
        self.assertEqual(0.0, base_to_imu['rpy'][1])
        self.assertEqual(0.0, base_to_imu['rpy'][2])
        self.assertEqual([0.0, 0.0, 0.0], base_to_motion['xyz'])
        self.assertEqual([0.0, 0.0, 0.0], base_to_motion['rpy'])

    def test_livox_driver_models_inverted_mount(self):
        data = json.loads(LIVOX_CONFIG.read_text(encoding='utf-8'))
        extrinsic = data['lidar_configs'][0]['extrinsic_parameter']

        self.assertEqual(180.0, extrinsic['roll'])
        self.assertEqual(0.0, extrinsic['pitch'])
        self.assertEqual(0.0, extrinsic['yaw'])
        self.assertEqual(0, extrinsic['x'])
        self.assertEqual(0, extrinsic['y'])
        self.assertEqual(0, extrinsic['z'])


if __name__ == '__main__':
    unittest.main()
