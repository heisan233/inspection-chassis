import importlib.util
import pathlib
import types
import unittest


SCRIPT = pathlib.Path(__file__).resolve().parents[1] / 'scripts' / 'wait_for_tf.py'


def load_module():
    spec = importlib.util.spec_from_file_location('wait_for_tf', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class WaitForTfTest(unittest.TestCase):
    def test_default_max_age_matches_nav2_transform_tolerance_scale(self):
        module = load_module()

        args = module.build_parser().parse_args([])

        self.assertEqual(2.0, args.max_age)

    def test_transform_is_stale_when_stamp_is_older_than_max_age(self):
        module = load_module()
        transform = types.SimpleNamespace(
            header=types.SimpleNamespace(
                stamp=types.SimpleNamespace(sec=100, nanosec=500_000_000)
            )
        )

        self.assertFalse(module.is_transform_fresh(transform, now_sec=103.0, max_age_sec=2.0))
        self.assertTrue(module.is_transform_fresh(transform, now_sec=102.0, max_age_sec=2.0))
        self.assertTrue(module.is_transform_fresh(transform, now_sec=130.0, max_age_sec=0.0))


if __name__ == '__main__':
    unittest.main()
