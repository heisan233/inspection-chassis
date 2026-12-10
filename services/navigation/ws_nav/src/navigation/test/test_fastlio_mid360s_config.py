import pathlib
import unittest

try:
    import yaml
except ModuleNotFoundError as exc:
    raise unittest.SkipTest(f'PyYAML is not installed in this environment: {exc}')

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
MID360S_CONFIG = REPO_ROOT / 'FAST_LIO' / 'config' / 'mid360s.yaml'


class FastLioMid360sConfigTest(unittest.TestCase):
    def test_mid360s_disables_pcd_save_by_default(self):
        data = yaml.safe_load(MID360S_CONFIG.read_text(encoding='utf-8'))
        params = data['/**']['ros__parameters']
        self.assertFalse(params['pcd_save']['pcd_save_en'])

    def test_mid360s_uses_imu_link_internally_and_base_link_externally(self):
        data = yaml.safe_load(MID360S_CONFIG.read_text(encoding='utf-8'))
        params = data['/**']['ros__parameters']

        self.assertEqual('odom', params['frames']['odom_frame'])
        self.assertEqual('imu_link', params['frames']['body_frame'])
        self.assertEqual('base_link', params['frames']['base_frame'])
        self.assertEqual([0.0, 0.0, -1.67862], params['frames']['body_to_base']['xyz'])

    def test_mid360s_uses_indoor_mapping_tuning(self):
        data = yaml.safe_load(MID360S_CONFIG.read_text(encoding='utf-8'))
        params = data['/**']['ros__parameters']

        self.assertEqual(4, params['point_filter_num'])
        self.assertEqual(0.15, params['filter_size_surf'])
        self.assertEqual(0.15, params['filter_size_map'])
        self.assertEqual(300.0, params['cube_side_length'])
        self.assertEqual(60.0, params['mapping']['det_range'])


if __name__ == '__main__':
    unittest.main()
