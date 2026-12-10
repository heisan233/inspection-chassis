import importlib.util
import pathlib
import unittest
from unittest import mock

try:
    from launch import LaunchContext
    from launch.actions import DeclareLaunchArgument
    from launch.conditions import IfCondition
    from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
    from launch.substitutions import TextSubstitution
    from launch_ros.actions import Node
except ModuleNotFoundError as exc:
    raise unittest.SkipTest(f'ROS 2 launch Python packages are not installed: {exc}')


LAUNCH_FILE = pathlib.Path(__file__).resolve().parents[1] / 'launch' / 'nav2_bringup.launch.py'


def load_module():
    spec = importlib.util.spec_from_file_location('nav2_bringup_launch', LAUNCH_FILE)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def normalize_key(key):
    if isinstance(key, tuple):
        return ''.join(item.text for item in key if isinstance(item, TextSubstitution))
    return key


def normalize_default(value):
    if isinstance(value, (list, tuple)):
        if value and all(isinstance(item, TextSubstitution) for item in value):
            return ''.join(item.text for item in value)
        if len(value) == 1:
            return value[0]
    return value


def normalize_remappings(remappings):
    return [
        (
            normalize_default(list(source)),
            normalize_default(list(destination)),
        )
        for source, destination in remappings
    ]


class Nav2BringupLaunchTest(unittest.TestCase):
    def test_default_params_file_stays_under_robot_profile_directory(self):
        module = load_module()
        description = module.generate_launch_description()

        declared_arguments = {
            entity.name: normalize_default(entity.default_value)
            for entity in description.entities
            if isinstance(entity, DeclareLaunchArgument)
        }

        self.assertIn('nav2_params_basename', declared_arguments)
        self.assertEqual('nav2_params.yaml', declared_arguments['nav2_params_basename'])
        self.assertIn('use_velocity_smoother', declared_arguments)
        self.assertEqual('false', declared_arguments['use_velocity_smoother'])
        self.assertIn('nav_to_pose_bt', declared_arguments)
        self.assertEqual('configured', declared_arguments['nav_to_pose_bt'])
        self.assertIn('params_file', declared_arguments)
        self.assertIsInstance(declared_arguments['params_file'], PathJoinSubstitution)

        substitutions = declared_arguments['params_file'].__dict__['_PathJoinSubstitution__substitutions']
        self.assertIsInstance(normalize_default(substitutions[-2]), LaunchConfiguration)
        self.assertEqual('robot_name', normalize_default(normalize_default(substitutions[-2]).variable_name))
        self.assertIsInstance(normalize_default(substitutions[-1]), LaunchConfiguration)
        self.assertEqual('nav2_params_basename', normalize_default(normalize_default(substitutions[-1]).variable_name))

    def test_node_parameters_are_flattened(self):
        module = load_module()
        context = LaunchContext()
        context.launch_configurations['use_sim_time'] = 'false'
        context.launch_configurations['autostart'] = 'true'
        context.launch_configurations['params_file'] = '/tmp/nav2_params.yaml'
        context.launch_configurations['nav2_map'] = 'placeholder_map.yaml'
        context.launch_configurations['robot_name'] = 'default'

        find_package_share = mock.Mock()
        find_package_share.perform.return_value = str(LAUNCH_FILE.parents[1])

        with mock.patch.object(module, 'FindPackageShare', return_value=find_package_share):
            nodes = module._make_nodes(context)
        managed_nodes = [node for node in nodes if isinstance(node, Node) and node.node_package != 'nav2_lifecycle_manager']

        self.assertGreaterEqual(len(managed_nodes), 6)
        for node in managed_nodes:
            self.assertTrue(node._Node__parameters)
            self.assertNotIsInstance(node._Node__parameters[0], list)

        map_server = next(node for node in managed_nodes if node.node_executable == 'map_server')
        self.assertEqual(3, len(map_server._Node__parameters))
        self.assertNotIsInstance(map_server._Node__parameters[0], list)
        self.assertIsInstance(map_server._Node__parameters[1], dict)
        self.assertIsInstance(map_server._Node__parameters[2], dict)
        self.assertIn(
            'yaml_filename',
            [normalize_key(key) for key in map_server._Node__parameters[2].keys()],
        )

    def test_bt_navigator_resolves_custom_behavior_tree_from_package_share(self):
        module = load_module()
        context = LaunchContext()
        context.launch_configurations['use_sim_time'] = 'false'
        context.launch_configurations['autostart'] = 'true'
        context.launch_configurations['params_file'] = '/tmp/nav2_params.yaml'
        context.launch_configurations['nav2_map'] = 'placeholder_map.yaml'
        context.launch_configurations['robot_name'] = 'default'
        context.launch_configurations['nav_to_pose_bt'] = 'wait_first'

        find_package_share = mock.Mock()
        find_package_share.perform.return_value = str(LAUNCH_FILE.parents[1])

        with mock.patch.object(module, 'FindPackageShare', return_value=find_package_share):
            nodes = module._make_nodes(context)

        bt_navigator = next(node for node in nodes if isinstance(node, Node) and node.node_executable == 'bt_navigator')
        behavior_tree_param = bt_navigator._Node__parameters[-1]
        normalized_behavior_tree_param = {
            normalize_key(key): value
            for key, value in behavior_tree_param.items()
        }

        self.assertIn('default_nav_to_pose_bt_xml', normalized_behavior_tree_param)
        bt_path = normalize_default(normalized_behavior_tree_param['default_nav_to_pose_bt_xml'])
        self.assertIsInstance(bt_path, PathJoinSubstitution)
        substitutions = bt_path.__dict__['_PathJoinSubstitution__substitutions']
        self.assertEqual('config', normalize_default(substitutions[-3]))
        self.assertEqual('behavior_trees', normalize_default(substitutions[-2]))
        self.assertEqual('navigate_to_pose_wait_first.xml', normalize_default(substitutions[-1]))

    def test_bt_navigator_can_use_nav2_default_behavior_tree(self):
        module = load_module()
        context = LaunchContext()
        context.launch_configurations['use_sim_time'] = 'false'
        context.launch_configurations['autostart'] = 'true'
        context.launch_configurations['params_file'] = '/tmp/nav2_params.yaml'
        context.launch_configurations['nav2_map'] = 'placeholder_map.yaml'
        context.launch_configurations['robot_name'] = 'default'
        context.launch_configurations['nav_to_pose_bt'] = 'default'

        def find_package_share_factory(package_name):
            package_share = mock.Mock()
            package_share.package_name = package_name
            package_share.perform.side_effect = lambda context: {
                'navigation': str(LAUNCH_FILE.parents[1]),
                'nav2_bt_navigator': '/opt/ros/humble/share/nav2_bt_navigator',
            }[package_name]
            return package_share

        with mock.patch.object(module, 'FindPackageShare', side_effect=find_package_share_factory):
            nodes = module._make_nodes(context)

        bt_navigator = next(node for node in nodes if isinstance(node, Node) and node.node_executable == 'bt_navigator')
        behavior_tree_param = bt_navigator._Node__parameters[-1]
        normalized_behavior_tree_param = {
            normalize_key(key): value
            for key, value in behavior_tree_param.items()
        }
        bt_path = normalize_default(normalized_behavior_tree_param['default_nav_to_pose_bt_xml'])

        self.assertIsInstance(bt_path, PathJoinSubstitution)
        substitutions = bt_path.__dict__['_PathJoinSubstitution__substitutions']
        self.assertEqual('behavior_trees', normalize_default(substitutions[-2]))
        self.assertEqual('navigate_to_pose_w_replanning_and_recovery.xml', normalize_default(substitutions[-1]))

    def test_bt_navigator_can_use_yaml_configured_behavior_tree(self):
        module = load_module()
        context = LaunchContext()
        context.launch_configurations['use_sim_time'] = 'false'
        context.launch_configurations['autostart'] = 'true'
        context.launch_configurations['params_file'] = '/tmp/nav2_params.yaml'
        context.launch_configurations['nav2_map'] = 'placeholder_map.yaml'
        context.launch_configurations['robot_name'] = 'mid360s_robot'
        context.launch_configurations['nav_to_pose_bt'] = 'configured'

        find_package_share = mock.Mock()
        find_package_share.perform.return_value = str(LAUNCH_FILE.parents[1])

        with mock.patch.object(module, 'FindPackageShare', return_value=find_package_share):
            nodes = module._make_nodes(context)

        bt_navigator = next(node for node in nodes if isinstance(node, Node) and node.node_executable == 'bt_navigator')

        self.assertEqual(2, len(bt_navigator._Node__parameters))

    def test_velocity_smoother_is_optional_lifecycle_node(self):
        module = load_module()
        context = LaunchContext()
        context.launch_configurations['use_sim_time'] = 'false'
        context.launch_configurations['autostart'] = 'true'
        context.launch_configurations['use_velocity_smoother'] = 'true'
        context.launch_configurations['params_file'] = '/tmp/nav2_params.yaml'
        context.launch_configurations['nav2_map'] = 'placeholder_map.yaml'
        context.launch_configurations['robot_name'] = 'default'

        find_package_share = mock.Mock()
        find_package_share.perform.return_value = str(LAUNCH_FILE.parents[1])

        with mock.patch.object(module, 'FindPackageShare', return_value=find_package_share):
            nodes = module._make_nodes(context)

        controller = next(node for node in nodes if isinstance(node, Node) and node.node_executable == 'controller_server')
        smoother = next(node for node in nodes if isinstance(node, Node) and node.node_executable == 'velocity_smoother')
        lifecycle = next(node for node in nodes if isinstance(node, Node) and node.node_executable == 'lifecycle_manager')

        self.assertEqual('nav2_velocity_smoother', smoother.node_package)
        self.assertEqual('velocity_smoother', smoother._Node__node_name)
        self.assertIsInstance(smoother.condition, IfCondition)
        predicate = smoother.condition._IfCondition__predicate_expression
        self.assertEqual('use_velocity_smoother', normalize_default(predicate[0].variable_name))
        controller_remappings = normalize_remappings(controller._Node__remappings)
        smoother_remappings = normalize_remappings(smoother._Node__remappings)
        self.assertIn(('/cmd_vel', '/cmd_vel_nav'), controller_remappings)
        self.assertIn(('/cmd_vel', '/cmd_vel_nav'), smoother_remappings)
        self.assertIn(('/cmd_vel_smoothed', '/cmd_vel'), smoother_remappings)
        lifecycle_params = {
            normalize_key(key): normalize_default(value)
            for key, value in lifecycle._Node__parameters[0].items()
        }
        lifecycle_nodes = [
            normalize_default(list(item)).splitlines()[0]
            for item in lifecycle_params['node_names']
        ]
        self.assertIn('velocity_smoother', lifecycle_nodes)


if __name__ == '__main__':
    unittest.main()
