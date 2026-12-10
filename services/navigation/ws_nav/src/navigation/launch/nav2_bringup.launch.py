import os

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction, SetEnvironmentVariable
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare
import pathlib


def _resolve_map_input(raw_value: str, navigation_share: str, robot_name: str) -> str:
    candidate = pathlib.Path(raw_value)
    if candidate.is_absolute() or len(candidate.parts) > 1:
        return str(candidate)

    robot_map = pathlib.Path(navigation_share) / 'maps' / robot_name / raw_value
    if robot_map.exists():
        return str(robot_map)

    shared_map = pathlib.Path(navigation_share) / 'maps' / raw_value
    return str(shared_map)


def _make_nodes(context):
    use_sim_time = LaunchConfiguration('use_sim_time')
    autostart = LaunchConfiguration('autostart')
    use_velocity_smoother = LaunchConfiguration('use_velocity_smoother')
    params_file = LaunchConfiguration('params_file')
    params_file_value = params_file.perform(context)
    nav_to_pose_bt_value = context.launch_configurations.get('nav_to_pose_bt', 'configured')
    map_yaml = LaunchConfiguration('nav2_map').perform(context)
    robot_name = LaunchConfiguration('robot_name').perform(context)
    navigation_share = FindPackageShare('navigation').perform(context)
    velocity_smoother_value = context.launch_configurations.get('use_velocity_smoother', 'false')
    velocity_smoother_enabled = str(velocity_smoother_value).lower() in ('true', '1', 'yes', 'on')

    resolved_map_yaml = _resolve_map_input(map_yaml, navigation_share, robot_name)

    lifecycle_nodes = [
        'map_server',
        'planner_server',
        'controller_server',
        'behavior_server',
        'bt_navigator',
        'waypoint_follower',
    ]
    if velocity_smoother_enabled:
        lifecycle_nodes.append('velocity_smoother')

    configured_params = [params_file, {'use_sim_time': use_sim_time}]
    bt_navigator_params = list(configured_params)
    nav_to_pose_bt_mode = str(nav_to_pose_bt_value).strip().lower()
    if nav_to_pose_bt_mode == 'wait_first':
        nav_to_pose_bt_xml = PathJoinSubstitution([
            navigation_share,
            'config',
            'behavior_trees',
            'navigate_to_pose_wait_first.xml',
        ])
    elif nav_to_pose_bt_mode == 'default':
        nav2_bt_navigator_share = FindPackageShare('nav2_bt_navigator').perform(context)
        nav_to_pose_bt_xml = PathJoinSubstitution([
            nav2_bt_navigator_share,
            'behavior_trees',
            'navigate_to_pose_w_replanning_and_recovery.xml',
        ])
    elif nav_to_pose_bt_mode == 'configured':
        nav_to_pose_bt_xml = None
    else:
        raise ValueError("nav_to_pose_bt must be one of: wait_first, default, configured")

    if nav_to_pose_bt_xml is not None:
        bt_navigator_params.append({
            'default_nav_to_pose_bt_xml': nav_to_pose_bt_xml,
        })
    controller_remappings = [('/cmd_vel', '/cmd_vel_nav')] if velocity_smoother_enabled else []

    return [
        Node(
            package='nav2_map_server',
            executable='map_server',
            name='map_server',
            output='full',
            parameters=configured_params + [{'yaml_filename': resolved_map_yaml}],
        ),
        Node(
            package='nav2_planner',
            executable='planner_server',
            name='planner_server',
            output='full',
            parameters=configured_params,
        ),
        Node(
            package='nav2_controller',
            executable='controller_server',
            name='controller_server',
            output='full',
            parameters=configured_params,
            remappings=controller_remappings,
        ),
        Node(
            package='nav2_behaviors',
            executable='behavior_server',
            name='behavior_server',
            output='full',
            parameters=configured_params,
        ),
        Node(
            package='nav2_bt_navigator',
            executable='bt_navigator',
            name='bt_navigator',
            output='full',
            parameters=bt_navigator_params,
        ),
        Node(
            package='nav2_waypoint_follower',
            executable='waypoint_follower',
            name='waypoint_follower',
            output='full',
            parameters=configured_params,
        ),
        Node(
            package='nav2_velocity_smoother',
            executable='velocity_smoother',
            name='velocity_smoother',
            output='full',
            parameters=configured_params,
            remappings=[
                ('/cmd_vel', '/cmd_vel_nav'),
                ('/cmd_vel_smoothed', '/cmd_vel'),
            ],
            condition=IfCondition(use_velocity_smoother),
        ),
        Node(
            package='nav2_lifecycle_manager',
            executable='lifecycle_manager',
            name='lifecycle_manager_navigation',
            output='full',
            parameters=[{
                'use_sim_time': use_sim_time,
                'autostart': autostart,
                'node_names': lifecycle_nodes,
            }],
        ),
    ]


def generate_launch_description():
    default_ros_log_dir = os.path.join(os.path.expanduser('~'), '.ros', 'ws_nav_logs')
    return LaunchDescription([
        DeclareLaunchArgument('ros_log_dir', default_value=default_ros_log_dir),
        DeclareLaunchArgument('use_sim_time', default_value='false'),
        DeclareLaunchArgument('autostart', default_value='true'),
        DeclareLaunchArgument('use_velocity_smoother', default_value='false'),
        DeclareLaunchArgument('nav_to_pose_bt', default_value='configured'),
        DeclareLaunchArgument('nav2_params_basename', default_value='nav2_params.yaml'),
        DeclareLaunchArgument(
            'params_file',
            default_value=PathJoinSubstitution([
                FindPackageShare('navigation'),
                'config',
                'robots',
                LaunchConfiguration('robot_name'),
                LaunchConfiguration('nav2_params_basename'),
            ]),
        ),
        DeclareLaunchArgument('robot_name', default_value='default'),
        DeclareLaunchArgument(
            'nav2_map',
            default_value='placeholder_map.yaml',
        ),
        SetEnvironmentVariable('ROS_LOG_DIR', LaunchConfiguration('ros_log_dir')),
        OpaqueFunction(function=_make_nodes),
    ])
