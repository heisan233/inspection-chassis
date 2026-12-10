import importlib.util
import pathlib
import tempfile
import unittest
from unittest import mock

try:
    from launch import LaunchContext
    from launch.actions import IncludeLaunchDescription
    from launch.substitutions import LaunchConfiguration, TextSubstitution
    from launch_ros.actions import Node
except ModuleNotFoundError as exc:
    raise unittest.SkipTest(f'ROS 2 launch Python packages are not installed: {exc}')


LAUNCH_FILE = pathlib.Path(__file__).resolve().parents[1] / 'launch' / 'mapping.launch.py'
MID360S_ROBOT_FRAMES = (
    pathlib.Path(__file__).resolve().parents[1] / 'config' / 'robots' / 'mid360s_robot' / 'robot_frames.yaml'
)


def load_module():
    spec = importlib.util.spec_from_file_location('mapping_launch', LAUNCH_FILE)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def normalize(value):
    if isinstance(value, tuple):
        return ''.join(part.text for part in value if isinstance(part, TextSubstitution))
    if isinstance(value, list):
        return ''.join(part.text for part in value if isinstance(part, TextSubstitution))
    return value


class MappingLaunchTest(unittest.TestCase):
    def test_mapping_launch_publishes_robot_static_transforms(self):
        module = load_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            robot_profile = pathlib.Path(tmpdir) / 'robot_frames.yaml'
            robot_profile.write_text(
                """\
/**:
  ros__parameters:
    frames:
      base: base_link
      motion: motion_link
      imu: imu_link

    tf:
      base_to_imu:
        xyz: [1.0, 2.0, 3.0]
        rpy: [0.1, 0.2, 0.3]
      base_to_motion:
        xyz: [4.0, 5.0, 6.0]
        rpy: [0.4, 0.5, 0.6]
""",
                encoding='utf-8',
            )

            context = LaunchContext()
            context.launch_configurations['robot_profile'] = str(robot_profile)
            context.launch_configurations['robot_name'] = 'mid360s_robot'
            context.launch_configurations['use_sim_time'] = 'false'
            context.launch_configurations['fastlio_config_file'] = 'mid360s.yaml'
            context.launch_configurations['livox_launch_file'] = 'msg_MID360s_launch.py'
            context.launch_configurations['auto_save_map'] = 'false'
            context.launch_configurations['rviz'] = 'false'
            context.launch_configurations['map_file_path'] = './fastlio_map.pcd'
            context.launch_configurations['ros_log_dir'] = '/tmp/ws_nav_logs'
            context.launch_configurations['publish_static_map_to_odom'] = 'true'

            with mock.patch.object(
                module,
                'FindPackageShare',
                side_effect=lambda package: TextSubstitution(text=f'/tmp/{package}'),
            ):
                entities = module._make_nodes(context)

        include_entities = [entity for entity in entities if isinstance(entity, IncludeLaunchDescription)]
        self.assertEqual(2, len(include_entities))
        static_nodes = [entity for entity in entities if isinstance(entity, Node) and entity.node_package == 'tf2_ros']
        self.assertEqual(2, len(static_nodes))

        base_to_imu = next(node for node in static_nodes if node._Node__node_name == 'base_link_to_imu_link')

        self.assertEqual(
            [
                '--x', '1.0',
                '--y', '2.0',
                '--z', '3.0',
                '--roll', '0.1',
                '--pitch', '0.2',
                '--yaw', '0.3',
                '--frame-id', 'base_link',
                '--child-frame-id', 'imu_link',
            ],
            base_to_imu._Node__arguments,
        )

    def test_mapping_launch_passes_ros_log_dir_to_fastlio(self):
        module = load_module()
        context = LaunchContext()
        context.launch_configurations['robot_profile'] = str(MID360S_ROBOT_FRAMES)
        context.launch_configurations['robot_name'] = 'mid360s_robot'
        context.launch_configurations['use_sim_time'] = 'false'
        context.launch_configurations['fastlio_config_file'] = 'mid360s.yaml'
        context.launch_configurations['livox_launch_file'] = 'msg_MID360s_launch.py'
        context.launch_configurations['auto_save_map'] = 'false'
        context.launch_configurations['rviz'] = 'false'
        context.launch_configurations['map_file_path'] = './fastlio_map.pcd'
        context.launch_configurations['ros_log_dir'] = '/tmp/ws_nav_logs'
        context.launch_configurations['publish_static_map_to_odom'] = 'true'

        with mock.patch.object(
            module,
            'FindPackageShare',
            side_effect=lambda package: TextSubstitution(text=f'/tmp/{package}'),
        ):
            entities = module._make_nodes(context)

        fast_lio_include = next(
            entity for entity in entities
            if isinstance(entity, IncludeLaunchDescription)
            and 'fast_lio' in str(entity.launch_description_source.location)
        )
        launch_arguments = dict(fast_lio_include.launch_arguments)

        self.assertIsInstance(launch_arguments['ros_log_dir'], LaunchConfiguration)
        self.assertEqual('ros_log_dir', normalize(launch_arguments['ros_log_dir'].variable_name))

    def test_mapping_launch_seeds_odom_frame_for_rviz_startup(self):
        module = load_module()
        context = LaunchContext()
        context.launch_configurations['robot_profile'] = str(MID360S_ROBOT_FRAMES)
        context.launch_configurations['robot_name'] = 'mid360s_robot'
        context.launch_configurations['use_sim_time'] = 'false'
        context.launch_configurations['fastlio_config_file'] = 'mid360s.yaml'
        context.launch_configurations['livox_launch_file'] = 'msg_MID360s_launch.py'
        context.launch_configurations['auto_save_map'] = 'false'
        context.launch_configurations['rviz'] = 'false'
        context.launch_configurations['map_file_path'] = './fastlio_map.pcd'
        context.launch_configurations['ros_log_dir'] = '/tmp/ws_nav_logs'
        context.launch_configurations['publish_static_map_to_odom'] = 'true'

        with mock.patch.object(
            module,
            'FindPackageShare',
            side_effect=lambda package: TextSubstitution(text=f'/tmp/{package}'),
        ):
            entities = module._make_nodes(context)

        static_nodes = [entity for entity in entities if isinstance(entity, Node) and entity.node_package == 'tf2_ros']
        map_to_odom = next(node for node in static_nodes if node._Node__node_name == 'map_to_odom')

        self.assertEqual(
            [
                '--x', '0.0',
                '--y', '0.0',
                '--z', '0.0',
                '--roll', '0.0',
                '--pitch', '0.0',
                '--yaw', '0.0',
                '--frame-id', 'map',
                '--child-frame-id', 'odom',
            ],
            map_to_odom._Node__arguments,
        )

    def test_mapping_launch_can_disable_static_map_to_odom_when_localization_publishes_it(self):
        module = load_module()
        context = LaunchContext()
        context.launch_configurations['robot_profile'] = str(MID360S_ROBOT_FRAMES)
        context.launch_configurations['robot_name'] = 'mid360s_robot'
        context.launch_configurations['use_sim_time'] = 'false'
        context.launch_configurations['fastlio_config_file'] = 'mid360s.yaml'
        context.launch_configurations['livox_launch_file'] = 'msg_MID360s_launch.py'
        context.launch_configurations['auto_save_map'] = 'false'
        context.launch_configurations['rviz'] = 'false'
        context.launch_configurations['map_file_path'] = './fastlio_map.pcd'
        context.launch_configurations['ros_log_dir'] = '/tmp/ws_nav_logs'
        context.launch_configurations['publish_static_map_to_odom'] = 'false'

        with mock.patch.object(
            module,
            'FindPackageShare',
            side_effect=lambda package: TextSubstitution(text=f'/tmp/{package}'),
        ):
            entities = module._make_nodes(context)

        static_nodes = [entity for entity in entities if isinstance(entity, Node) and entity.node_package == 'tf2_ros']

        self.assertFalse(any(node._Node__node_name == 'map_to_odom' for node in static_nodes))


if __name__ == '__main__':
    unittest.main()
