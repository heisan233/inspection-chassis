import importlib.util
import pathlib
import unittest
from unittest import mock

from launch.substitutions import TextSubstitution
from launch_ros.actions import Node


LAUNCH_FILE = pathlib.Path(__file__).resolve().parents[1] / 'launch' / 'pcd2pgm_launch.py'


def load_module():
    spec = importlib.util.spec_from_file_location('pcd2pgm_launch', LAUNCH_FILE)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def normalize(value):
    if isinstance(value, list):
        if len(value) == 1 and isinstance(value[0], list):
            return normalize(value[0])
        return ''.join(item.text for item in value if isinstance(item, TextSubstitution))
    return value


class Pcd2PgmLaunchTest(unittest.TestCase):
    def test_launch_contains_static_tf_for_map_frame(self):
        module = load_module()
        with mock.patch.object(module, 'get_package_share_directory', return_value=str(LAUNCH_FILE.parents[1])):
            description = module.generate_launch_description()

        static_tf_nodes = []
        for entity in description.entities:
            if isinstance(entity, Node) and entity.node_package == 'tf2_ros':
                static_tf_nodes.append(entity)

        self.assertEqual(1, len(static_tf_nodes))
        self.assertEqual('static_transform_publisher', static_tf_nodes[0].node_executable)
        normalized_args = [normalize(arg) for arg in static_tf_nodes[0].cmd]
        for expected in (
            '--x', '--y', '--z', '--roll', '--pitch', '--yaw', '--frame-id', '--child-frame-id', 'map', 'pcd_map'
        ):
            self.assertIn(expected, normalized_args)


if __name__ == '__main__':
    unittest.main()
