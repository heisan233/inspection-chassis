import importlib.util
import pathlib
import types
import unittest

try:
    from launch.actions import DeclareLaunchArgument
    from launch.actions import ExecuteProcess
    from launch.actions import IncludeLaunchDescription
    from launch.actions import RegisterEventHandler
    from launch.actions import EmitEvent
    from launch.conditions import IfCondition
    from launch.conditions import UnlessCondition
    from launch.event_handlers import OnProcessExit
    from launch.substitutions import TextSubstitution
    from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
    from launch_ros.actions import Node
except ModuleNotFoundError as exc:
    raise unittest.SkipTest(f'ROS 2 launch Python packages are not installed: {exc}')


LAUNCH_FILE = pathlib.Path(__file__).resolve().parents[1] / 'launch' / 'navigation_stack.launch.py'
RVIZ_FILE = pathlib.Path(__file__).resolve().parents[1] / 'rviz' / 'navigation.rviz'


def load_module():
    spec = importlib.util.spec_from_file_location('navigation_stack_launch', LAUNCH_FILE)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def normalize_default(value):
    if isinstance(value, TextSubstitution):
        return value.text
    if isinstance(value, list):
        if value and all(isinstance(item, TextSubstitution) for item in value):
            return ''.join(item.text for item in value)
        if len(value) == 1:
            return value[0]
    return value


def flatten_cmd(cmd):
    flattened = []
    for part in cmd:
        if isinstance(part, list):
            flattened.extend(flatten_cmd(part))
        else:
            flattened.append(normalize_default(part))
    return flattened


class NavigationStackLaunchTest(unittest.TestCase):
    def test_navigation_rviz_config_exists_with_core_topics(self):
        self.assertTrue(RVIZ_FILE.exists())
        config_text = RVIZ_FILE.read_text(encoding='utf-8')

        for expected in (
            'Fixed Frame: map',
            'Value: /map',
            'Value: /scan',
            'Value: /global_costmap/costmap',
            'Value: /local_costmap/costmap',
            'Value: /plan',
            'Value: /local_plan',
            'Value: /initialpose',
            'Value: /goal_pose',
        ):
            self.assertIn(expected, config_text)
        self.assertIn('Class: rviz_default_plugins/LaserScan', config_text)
        self.assertIn('Reliability Policy: Best Effort', config_text)

    def test_exposes_rviz_arguments_and_node(self):
        module = load_module()
        description = module.generate_launch_description()

        declared_arguments = {}
        rviz_nodes = []
        include_launches = []

        for entity in description.entities:
            if isinstance(entity, DeclareLaunchArgument):
                declared_arguments[entity.name] = normalize_default(entity.default_value)
            if isinstance(entity, Node) and entity.node_package == 'rviz2':
                rviz_nodes.append(entity)
            if isinstance(entity, IncludeLaunchDescription):
                include_launches.append(entity)

        self.assertIn('navigation_rviz', declared_arguments)
        self.assertEqual('false', declared_arguments['navigation_rviz'])
        self.assertIn('rviz_cfg', declared_arguments)
        self.assertIsInstance(declared_arguments['rviz_cfg'], PathJoinSubstitution)
        self.assertIn('fastlio_rviz', declared_arguments)
        self.assertEqual('false', declared_arguments['fastlio_rviz'])
        self.assertIn('start_pointcloud_to_laserscan', declared_arguments)
        self.assertEqual('false', declared_arguments['start_pointcloud_to_laserscan'])
        self.assertIn('start_livox', declared_arguments)
        self.assertEqual('true', declared_arguments['start_livox'])
        self.assertIn('livox_launch_file', declared_arguments)
        self.assertEqual('msg_MID360s_launch.py', declared_arguments['livox_launch_file'])
        self.assertIn('nav2_params_basename', declared_arguments)
        self.assertEqual('nav2_params.yaml', declared_arguments['nav2_params_basename'])
        self.assertIn('use_velocity_smoother', declared_arguments)
        self.assertEqual('false', declared_arguments['use_velocity_smoother'])
        self.assertIn('nav_to_pose_bt', declared_arguments)
        self.assertEqual('configured', declared_arguments['nav_to_pose_bt'])
        self.assertIn('enable_target_delta_monitor', declared_arguments)
        self.assertEqual('false', declared_arguments['enable_target_delta_monitor'])
        self.assertIn('wait_for_nav2_tf', declared_arguments)
        self.assertEqual('true', declared_arguments['wait_for_nav2_tf'])
        self.assertIn('nav2_tf_max_age', declared_arguments)
        self.assertEqual('2.0', declared_arguments['nav2_tf_max_age'])
        self.assertIn('target_delta_log_period', declared_arguments)
        self.assertEqual('1.0', declared_arguments['target_delta_log_period'])
        self.assertIn('params_file', declared_arguments)
        self.assertIsInstance(declared_arguments['params_file'], PathJoinSubstitution)
        params_substitutions = declared_arguments['params_file'].__dict__['_PathJoinSubstitution__substitutions']
        self.assertIsInstance(normalize_default(params_substitutions[-2]), LaunchConfiguration)
        self.assertEqual('robot_name', normalize_default(normalize_default(params_substitutions[-2]).variable_name))
        self.assertIsInstance(normalize_default(params_substitutions[-1]), LaunchConfiguration)
        self.assertEqual('nav2_params_basename', normalize_default(normalize_default(params_substitutions[-1]).variable_name))

        self.assertEqual(1, len(rviz_nodes))
        self.assertEqual('rviz2', rviz_nodes[0].node_executable)
        self.assertIsInstance(rviz_nodes[0].condition, IfCondition)
        predicate = rviz_nodes[0].condition._IfCondition__predicate_expression
        self.assertEqual(1, len(predicate))
        self.assertIsInstance(predicate[0], LaunchConfiguration)
        self.assertEqual('navigation_rviz', normalize_default(predicate[0].variable_name))

        nav2_include = next(
            include for include in include_launches
            if "nav2_bringup.launch.py" in str(include.launch_description_source.location)
        )
        nav2_arguments = {
            name: value
            for name, value in nav2_include.launch_arguments
        }
        self.assertIn('use_velocity_smoother', nav2_arguments)
        self.assertIsInstance(nav2_arguments['use_velocity_smoother'], LaunchConfiguration)
        self.assertEqual(
            'use_velocity_smoother',
            normalize_default(nav2_arguments['use_velocity_smoother'].variable_name),
        )
        self.assertIn('nav_to_pose_bt', nav2_arguments)
        self.assertIsInstance(nav2_arguments['nav_to_pose_bt'], LaunchConfiguration)
        self.assertEqual(
            'nav_to_pose_bt',
            normalize_default(nav2_arguments['nav_to_pose_bt'].variable_name),
        )

        livox_include = next(
            include for include in include_launches
            if "livox_ros_driver2" in str(include.launch_description_source.location)
        )
        self.assertIsInstance(livox_include.condition, IfCondition)
        livox_predicate = livox_include.condition._IfCondition__predicate_expression
        self.assertEqual(1, len(livox_predicate))
        self.assertIsInstance(livox_predicate[0], LaunchConfiguration)
        self.assertEqual('start_livox', normalize_default(livox_predicate[0].variable_name))

        sensors_include = next(
            include for include in include_launches
            if "sensors.launch.py" in str(include.launch_description_source.location)
        )
        self.assertIsInstance(sensors_include.condition, IfCondition)
        sensors_predicate = sensors_include.condition._IfCondition__predicate_expression
        self.assertEqual(1, len(sensors_predicate))
        self.assertIsInstance(sensors_predicate[0], LaunchConfiguration)
        self.assertEqual('start_pointcloud_to_laserscan', normalize_default(sensors_predicate[0].variable_name))

        target_delta_nodes = [
            node for node in description.entities
            if isinstance(node, Node) and node.node_executable == 'target_pose_delta_monitor.py'
        ]
        self.assertEqual(1, len(target_delta_nodes))
        target_delta_node = target_delta_nodes[0]
        self.assertEqual('navigation', target_delta_node.node_package)
        self.assertEqual('target_pose_delta_monitor', target_delta_node._Node__node_name)
        self.assertIsInstance(target_delta_node.condition, IfCondition)
        target_delta_predicate = target_delta_node.condition._IfCondition__predicate_expression
        self.assertEqual(1, len(target_delta_predicate))
        self.assertIsInstance(target_delta_predicate[0], LaunchConfiguration)
        self.assertEqual('enable_target_delta_monitor', normalize_default(target_delta_predicate[0].variable_name))

    def test_nav2_launch_waits_for_map_to_base_tf_by_default(self):
        module = load_module()
        description = module.generate_launch_description()

        wait_process = next(
            entity for entity in description.entities
            if isinstance(entity, ExecuteProcess)
            and any('wait_for_tf.py' in str(part) for part in flatten_cmd(entity.cmd))
        )
        wait_condition = wait_process.condition._IfCondition__predicate_expression
        self.assertIsInstance(wait_condition[0], LaunchConfiguration)
        self.assertEqual('wait_for_nav2_tf', normalize_default(wait_condition[0].variable_name))
        wait_cmd = flatten_cmd(wait_process.cmd)
        self.assertIn('--target-frame', wait_cmd)
        self.assertIn('--source-frame', wait_cmd)
        self.assertIn('--max-age', wait_cmd)

        gated_handlers = [
            entity for entity in description.entities
            if isinstance(entity, RegisterEventHandler)
            and isinstance(entity.event_handler, OnProcessExit)
            and entity.event_handler.__dict__['_OnActionEventBase__action_matcher'] is wait_process
        ]
        self.assertEqual(1, len(gated_handlers))

        nav2_includes = [
            include for include in description.entities
            if isinstance(include, IncludeLaunchDescription)
            and "nav2_bringup.launch.py" in str(include.launch_description_source.location)
        ]
        self.assertEqual(1, len(nav2_includes))
        self.assertIsInstance(nav2_includes[0].condition, UnlessCondition)

    def test_nav2_launch_is_not_started_when_tf_wait_times_out(self):
        module = load_module()

        timeout_actions = module._launch_nav2_after_tf(
            types.SimpleNamespace(returncode=1),
            context=None,
            navigation_share='/tmp/navigation',
        )
        success_actions = module._launch_nav2_after_tf(
            types.SimpleNamespace(returncode=0),
            context=None,
            navigation_share='/tmp/navigation',
        )

        self.assertEqual(1, len(timeout_actions))
        self.assertIsInstance(timeout_actions[0], EmitEvent)
        self.assertEqual(1, len(success_actions))
        self.assertIsInstance(success_actions[0], IncludeLaunchDescription)


if __name__ == '__main__':
    unittest.main()
