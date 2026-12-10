import importlib.util
import pathlib
import tempfile
import unittest
from unittest import mock

try:
    from launch import LaunchContext
    from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription, RegisterEventHandler, SetEnvironmentVariable
    from launch.substitutions import TextSubstitution
    from launch_ros.actions import Node
except ModuleNotFoundError as exc:
    raise unittest.SkipTest(f'ROS 2 launch Python packages are not installed: {exc}')


NAVIGATION_STACK_LAUNCH = pathlib.Path(__file__).resolve().parents[1] / 'launch' / 'navigation_stack.launch.py'
LOCALIZATION_LAUNCH = pathlib.Path(__file__).resolve().parents[1] / 'launch' / 'localization_nav.launch.py'
FASTLIO_LAUNCH = pathlib.Path(__file__).resolve().parents[2] / 'FAST_LIO' / 'launch' / 'mapping.launch.py'
MID360S_ROBOT_FRAMES = (
    pathlib.Path(__file__).resolve().parents[1] / 'config' / 'robots' / 'mid360s_robot' / 'robot_frames.yaml'
)


def load_module(module_name: str, launch_file: pathlib.Path):
    spec = importlib.util.spec_from_file_location(module_name, launch_file)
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


class LaunchLoggingConfigTest(unittest.TestCase):
    def test_navigation_stack_declares_and_sets_ros_log_dir(self):
        module = load_module('navigation_stack_launch_logging', NAVIGATION_STACK_LAUNCH)
        description = module.generate_launch_description()

        declared_arguments = {}
        environment_actions = []
        rviz_nodes = []

        for entity in description.entities:
            if isinstance(entity, DeclareLaunchArgument):
                declared_arguments[entity.name] = normalize(entity.default_value)
            if isinstance(entity, SetEnvironmentVariable):
                environment_actions.append(entity)
            if isinstance(entity, Node) and entity.node_package == 'rviz2':
                rviz_nodes.append(entity)

        self.assertIn('ros_log_dir', declared_arguments)
        self.assertIn('.ros/ws_nav_logs', str(declared_arguments['ros_log_dir']))
        self.assertIn('navigation', str(declared_arguments['ros_log_dir']))

        ros_log_dir_action = next(action for action in environment_actions if normalize(action.name) == 'ROS_LOG_DIR')
        self.assertEqual('ros_log_dir', normalize(ros_log_dir_action.value[0].variable_name))

        self.assertEqual(1, len(rviz_nodes))
        self.assertEqual('full', normalize(rviz_nodes[0]._ExecuteLocal__output))
        self.assertTrue(any(isinstance(entity, RegisterEventHandler) for entity in description.entities))

    def test_localization_launch_passes_ros_log_dir_and_uses_full_output(self):
        module = load_module('localization_nav_launch_logging', LOCALIZATION_LAUNCH)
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
            context.launch_configurations['fastlio_rviz'] = 'false'
            context.launch_configurations['ros_log_dir'] = '/tmp/ws_nav_logs'

            with mock.patch.object(
                module,
                'FindPackageShare',
                side_effect=lambda package: TextSubstitution(text=f'/tmp/{package}'),
            ):
                entities = module._make_nodes(context)

        fast_lio_include = next(entity for entity in entities if isinstance(entity, IncludeLaunchDescription))
        launch_arguments = dict(fast_lio_include.launch_arguments)
        self.assertEqual('ros_log_dir', normalize(launch_arguments['ros_log_dir'].variable_name))

        open3d_node = next(
            entity for entity in entities if isinstance(entity, Node) and entity.node_package == 'open3d_loc'
        )
        self.assertEqual('full', normalize(open3d_node._ExecuteLocal__output))

    def test_fastlio_launch_declares_ros_log_dir_and_uses_full_output(self):
        module = load_module('fastlio_mapping_launch_logging', FASTLIO_LAUNCH)
        with mock.patch.object(module, 'get_package_share_directory', return_value=str(FASTLIO_LAUNCH.parents[1])):
            description = module.generate_launch_description()

        declared_arguments = {}
        environment_actions = []
        nodes = []

        for entity in description.entities:
            if isinstance(entity, DeclareLaunchArgument):
                declared_arguments[entity.name] = normalize(entity.default_value)
            if isinstance(entity, SetEnvironmentVariable):
                environment_actions.append(entity)
            if isinstance(entity, Node):
                nodes.append(entity)

        self.assertIn('ros_log_dir', declared_arguments)
        self.assertIn('.ros/ws_nav_logs', str(declared_arguments['ros_log_dir']))

        ros_log_dir_action = next(action for action in environment_actions if normalize(action.name) == 'ROS_LOG_DIR')
        self.assertEqual('ros_log_dir', normalize(ros_log_dir_action.value[0].variable_name))

        fastlio_node = next(node for node in nodes if node.node_package == 'fast_lio')
        self.assertEqual('full', normalize(fastlio_node._ExecuteLocal__output))


if __name__ == '__main__':
    unittest.main()
