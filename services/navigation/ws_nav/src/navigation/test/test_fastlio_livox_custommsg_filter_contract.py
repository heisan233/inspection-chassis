import pathlib
import unittest


REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
PREPROCESS_CPP = REPO_ROOT / 'FAST_LIO' / 'src' / 'preprocess.cpp'


class FastLioLivoxCustomMsgFilterContractTest(unittest.TestCase):
    def test_custommsg_path_filters_invalid_tags_and_zero_points(self):
        source = PREPROCESS_CPP.read_text(encoding='utf-8')
        self.assertIn('IsValidLivoxCustomPoint', source)
        self.assertIn('(point.tag & 0xC0) != 0x00', source)
        self.assertIn('point.x * point.x + point.y * point.y + point.z * point.z > (blind * blind)', source)


if __name__ == '__main__':
    unittest.main()
