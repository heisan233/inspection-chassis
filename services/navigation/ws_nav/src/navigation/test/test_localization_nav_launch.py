import importlib.util
import pathlib
import tempfile
import unittest
from unittest import mock

try:
    from launch import LaunchContext
    from launch.actions import IncludeLaunchDescription
    from launch.substitutions import LaunchConfiguration
    from launch.substitutions import TextSubstitution
    from launch_ros.actions import Node
except ModuleNotFoundError as exc:
    raise unittest.SkipTest(f'ROS 2 launch Python packages are not installed: {exc}')


LAUNCH_FILE = pathlib.Path(__file__).resolve().parents[1] / 'launch' / 'localization_nav.launch.py'
MID360S_ROBOT_FRAMES = (
    pathlib.Path(__file__).resolve().parents[1] / 'config' / 'robots' / 'mid360s_robot' / 'robot_frames.yaml'
)


def load_module():
    spec = importlib.util.spec_from_file_location('localization_nav_launch', LAUNCH_FILE)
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


class LocalizationNavLaunchTest(unittest.TestCase):
    def test_static_transforms_use_base_to_imu_config_directly(self):
        module = load_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            map_path = pathlib.Path(tmpdir) / 'map.pcd'
            map_path.write_text('pcd', encoding='utf-8')

            robot_profile = pathlib.Path(tmpdir) / 'robot_frames.yaml'
            robot_profile.write_text(
                """\
/**:
  ros__parameters:
    frames:
      map: map
      odom: odom
      base: base_link
      motion: motion_link
      imu: imu_link

    tf:
      base_to_imu:
        xyz: [1.0, 2.0, 3.0]
        rpy: [0.1, 0.2, 0.3]
      base_to_motion:
        xyz: [0.0, 0.0, 0.0]
        rpy: [0.0, 0.0, 0.0]
""",
                encoding='utf-8',
            )

            context = LaunchContext()
            context.launch_configurations['robot_profile'] = str(robot_profile)
            context.launch_configurations['use_sim_time'] = 'false'
            context.launch_configurations['fastlio_config_file'] = 'mid360s.yaml'
            context.launch_configurations['open3d_map'] = str(map_path)
            context.launch_configurations['open3d_config'] = '/tmp/open3d_config.yaml'
            context.launch_configurations['open3d_robot_config'] = '/tmp/open3d_robot_config.yaml'
            context.launch_configurations['robot_name'] = 'mid360s_robot'
            context.launch_configurations['fastlio_rviz'] = 'false'

            with mock.patch.object(
                module,
                'FindPackageShare',
                side_effect=lambda package: TextSubstitution(text=f'/tmp/{package}'),
            ):
                entities = module._make_nodes(context)

        static_nodes = [entity for entity in entities if isinstance(entity, Node) and entity.node_package == 'tf2_ros']
        base_to_imu = next(node for node in static_nodes if node._Node__node_name == 'base_link_to_imu_link')
        self.assertEqual(1, len(static_nodes))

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

    def test_fastlio_launch_uses_dedicated_rviz_argument(self):
        module = load_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            map_path = pathlib.Path(tmpdir) / 'map.pcd'
            map_path.write_text('pcd', encoding='utf-8')

            context = LaunchContext()
            context.launch_configurations['robot_profile'] = str(MID360S_ROBOT_FRAMES)
            context.launch_configurations['use_sim_time'] = 'false'
            context.launch_configurations['fastlio_config_file'] = 'mid360s.yaml'
            context.launch_configurations['open3d_map'] = str(map_path)
            context.launch_configurations['open3d_config'] = '/tmp/open3d_config.yaml'
            context.launch_configurations['open3d_robot_config'] = '/tmp/open3d_robot_config.yaml'
            context.launch_configurations['robot_name'] = 'mid360s_robot'
            context.launch_configurations['fastlio_rviz'] = 'true'

            with mock.patch.object(
                module,
                'FindPackageShare',
                side_effect=lambda package: TextSubstitution(text=f'/tmp/{package}'),
            ):
                entities = module._make_nodes(context)

        fast_lio_include = next(entity for entity in entities if isinstance(entity, IncludeLaunchDescription))
        launch_arguments = dict(fast_lio_include.launch_arguments)

        self.assertIsInstance(launch_arguments['rviz'], LaunchConfiguration)
        self.assertEqual('fastlio_rviz', normalize(launch_arguments['rviz'].variable_name))

    def test_requires_open3d_map_at_launch_time(self):
        module = load_module()
        context = LaunchContext()
        context.launch_configurations['robot_profile'] = str(MID360S_ROBOT_FRAMES)
        context.launch_configurations['use_sim_time'] = 'false'
        context.launch_configurations['fastlio_config_file'] = 'mid360s.yaml'
        context.launch_configurations['open3d_map'] = ''
        context.launch_configurations['open3d_config'] = '/tmp/open3d_config.yaml'
        context.launch_configurations['open3d_robot_config'] = '/tmp/open3d_robot_config.yaml'
        context.launch_configurations['robot_name'] = 'mid360s_robot'
        context.launch_configurations['fastlio_rviz'] = 'false'

        with mock.patch.object(
            module,
            'FindPackageShare',
            side_effect=lambda package: TextSubstitution(text=f'/tmp/{package}'),
        ):
            with self.assertRaisesRegex(RuntimeError, 'open3d_map'):
                module._make_nodes(context)

    def test_rejects_duplicate_frame_names(self):
        module = load_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            map_path = pathlib.Path(tmpdir) / 'map.pcd'
            map_path.write_text('pcd', encoding='utf-8')

            robot_profile = pathlib.Path(tmpdir) / 'robot_frames.yaml'
            robot_profile.write_text(
                """\
/**:
  ros__parameters:
    frames:
      map: map
      odom: odom
      base: base_link
      motion: base_link
      imu: imu_link

    tf:
      base_to_imu:
        xyz: [0.0, 0.0, 0.0]
        rpy: [0.0, 0.0, 0.0]
      base_to_motion:
        xyz: [0.0, 0.0, 0.0]
        rpy: [0.0, 0.0, 0.0]
""",
                encoding='utf-8',
            )

            context = LaunchContext()
            context.launch_configurations['robot_profile'] = str(robot_profile)
            context.launch_configurations['use_sim_time'] = 'false'
            context.launch_configurations['fastlio_config_file'] = 'mid360s.yaml'
            context.launch_configurations['open3d_map'] = str(map_path)
            context.launch_configurations['open3d_config'] = '/tmp/open3d_config.yaml'
            context.launch_configurations['open3d_robot_config'] = '/tmp/open3d_robot_config.yaml'
            context.launch_configurations['robot_name'] = 'mid360s_robot'
            context.launch_configurations['fastlio_rviz'] = 'false'

            with mock.patch.object(
                module,
                'FindPackageShare',
                side_effect=lambda package: TextSubstitution(text=f'/tmp/{package}'),
            ):
                with self.assertRaisesRegex(RuntimeError, 'Duplicate frame names'):
                    module._make_nodes(context)


if __name__ == '__main__':
    unittest.main()
