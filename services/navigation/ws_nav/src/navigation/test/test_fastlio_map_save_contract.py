import pathlib
import re
import unittest


REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
LASER_MAPPING = REPO_ROOT / 'FAST_LIO' / 'src' / 'laserMapping.cpp'


class FastLioMapSaveContractTest(unittest.TestCase):
    def test_map_save_service_is_not_gated_by_pcd_save_en(self):
        source = LASER_MAPPING.read_text(encoding='utf-8')
        self.assertIn('void map_save_callback', source)
        self.assertNotIn('Map save disabled.', source)
        self.assertIn('if (pcl_wait_pub->empty())', source)
        self.assertIn('Map buffer is empty.', source)
        self.assertIn('save_to_pcd();', source)

        callback_region = source[source.index('void map_save_callback'):source.index('private:')]
        self.assertNotIn('if (pcd_save_en)', callback_region)


if __name__ == '__main__':
    unittest.main()
