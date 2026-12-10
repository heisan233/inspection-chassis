import os
import pathlib
import sys

from launch import LaunchDescription
from launch.conditions import IfCondition, UnlessCondition
from launch.actions import DeclareLaunchArgument, EmitEvent, ExecuteProcess, IncludeLaunchDescription, OpaqueFunction, RegisterEventHandler, SetEnvironmentVariable
from launch.event_handlers import OnProcessExit, OnShutdown
from launch.events import Shutdown
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue
from launch_ros.substitutions import FindPackageShare

_THIS_DIR = pathlib.Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

from logging_utils import build_run_log_dir, prepare_run_log_dir


def _prepare_log_dir(context):
    prepare_run_log_dir(LaunchConfiguration('ros_log_dir').perform(context))
    return []


def _make_nav2_launch(navigation_share, condition=None):
    return IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            PathJoinSubstitution([navigation_share, 'launch', 'nav2_bringup.launch.py'])
        ),
        condition=condition,
        launch_arguments={
            'ros_log_dir': LaunchConfiguration('ros_log_dir'),
            'use_sim_time': LaunchConfiguration('use_sim_time'),
            'autostart': LaunchConfiguration('autostart'),
            'robot_name': LaunchConfiguration('robot_name'),
            'params_file': LaunchConfiguration('params_file'),
            'nav2_map': LaunchConfiguration('nav2_map'),
            'use_velocity_smoother': LaunchConfiguration('use_velocity_smoother'),
            'nav_to_pose_bt': LaunchConfiguration('nav_to_pose_bt'),
        }.items(),
    )


def _launch_nav2_after_tf(event, context, navigation_share):
    del context
    if event.returncode == 0:
        return [_make_nav2_launch(navigation_share)]
    return [
        EmitEvent(
            event=Shutdown(
                reason=f'wait_for_tf.py exited with code {event.returncode}; Nav2 was not started.'
            )
        )
    ]


def generate_launch_description():
    navigation_share = FindPackageShare('navigation')
    livox_share = FindPackageShare('livox_ros_driver2')
    ros_log_root = os.path.join(os.path.expanduser('~'), '.ros', 'ws_nav_logs')
    default_ros_log_dir = build_run_log_dir(ros_log_root, 'navigation')

    livox_launch = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            PathJoinSubstitution([livox_share, 'launch_ROS2', LaunchConfiguration('livox_launch_file')])
        ),
        condition=IfCondition(LaunchConfiguration('start_livox')),
    )

    localization_launch = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            PathJoinSubstitution([navigation_share, 'launch', 'localization_nav.launch.py'])
        ),
        launch_arguments={
            'use_sim_time': LaunchConfiguration('use_sim_time'),
            'robot_name': LaunchConfiguration('robot_name'),
            'fastlio_config_file': LaunchConfiguration('fastlio_config_file'),
            'fastlio_rviz': LaunchConfiguration('fastlio_rviz'),
            'ros_log_dir': LaunchConfiguration('ros_log_dir'),
            'open3d_map': LaunchConfiguration('open3d_map'),
            'open3d_config': LaunchConfiguration('open3d_config'),
            'open3d_robot_config': LaunchConfiguration('open3d_robot_config'),
            'robot_profile': LaunchConfiguration('robot_profile'),
        }.items(),
    )

    initial_pose_node = Node(
        package='navigation',
        executable='publish_initial_pose.py',
        name='initial_pose_publisher',
        output='full',
    )

    sensors_launch = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            PathJoinSubstitution([navigation_share, 'launch', 'sensors.launch.py'])
        ),
        condition=IfCondition(LaunchConfiguration('start_pointcloud_to_laserscan')),
        launch_arguments={
            'ros_log_dir': LaunchConfiguration('ros_log_dir'),
            'robot_name': LaunchConfiguration('robot_name'),
            'pointcloud_to_laserscan_config': LaunchConfiguration('pointcloud_to_laserscan_config'),
        }.items(),
    )

    wait_for_nav2_tf = LaunchConfiguration('wait_for_nav2_tf')
    wait_for_tf_process = ExecuteProcess(
        cmd=[
            'ros2', 'run', 'navigation', 'wait_for_tf.py',
            '--target-frame', 'map',
            '--source-frame', 'base_link',
            '--timeout', LaunchConfiguration('nav2_tf_wait_timeout'),
            '--max-age', LaunchConfiguration('nav2_tf_max_age'),
        ],
        output='full',
        condition=IfCondition(wait_for_nav2_tf),
    )
    nav2_launch = _make_nav2_launch(navigation_share, condition=UnlessCondition(wait_for_nav2_tf))

    wait_for_lidar = LaunchConfiguration('wait_for_lidar')
    wait_for_lidar_process = ExecuteProcess(
        cmd=[
            'ros2', 'run', 'navigation', 'wait_for_lidar.py',
            '--topic', LaunchConfiguration('lidar_topic'),
            '--timeout', LaunchConfiguration('lidar_wait_timeout'),
        ],
        output='full',
        condition=IfCondition(wait_for_lidar),
    )
    shutdown_on_lidar_fail = RegisterEventHandler(
        OnProcessExit(
            target_action=wait_for_lidar_process,
            on_exit=lambda event, context: (
                [EmitEvent(event=Shutdown(
                    reason=f'wait_for_lidar.py exited with code {event.returncode}; shutting down.'
                ))]
                if event.returncode != 0
                else []
            ),
        ),
        condition=IfCondition(wait_for_lidar),
    )

    wait_for_icp_init = LaunchConfiguration('wait_for_icp_init')
    wait_for_icp_init_process = ExecuteProcess(
        cmd=[
            'ros2', 'run', 'navigation', 'wait_for_icp_init.py',
            '--topic', LaunchConfiguration('icp_init_topic'),
            '--timeout', LaunchConfiguration('icp_init_timeout'),
        ],
        output='full',
        condition=IfCondition(wait_for_icp_init),
    )
    shutdown_on_icp_fail = RegisterEventHandler(
        OnProcessExit(
            target_action=wait_for_icp_init_process,
            on_exit=lambda event, context: (
                [EmitEvent(event=Shutdown(
                    reason=f'wait_for_icp_init.py exited with code {event.returncode}; shutting down.'
                ))]
                if event.returncode != 0
                else []
            ),
        ),
        condition=IfCondition(wait_for_icp_init),
    )

    launch_nav2_after_tf = RegisterEventHandler(
        OnProcessExit(
            target_action=wait_for_tf_process,
            on_exit=lambda event, context: _launch_nav2_after_tf(event, context, navigation_share),
        ),
        condition=IfCondition(wait_for_nav2_tf),
    )

    rviz_node = Node(
        package='rviz2',
        executable='rviz2',
        name='navigation_rviz',
        arguments=['-d', LaunchConfiguration('rviz_cfg')],
        condition=IfCondition(LaunchConfiguration('navigation_rviz')),
        output='full',
    )

    target_delta_monitor_node = Node(
        package='navigation',
        executable='target_pose_delta_monitor.py',
        name='target_pose_delta_monitor',
        condition=IfCondition(LaunchConfiguration('enable_target_delta_monitor')),
        output='full',
        parameters=[{
            'use_sim_time': LaunchConfiguration('use_sim_time'),
            'log_period': ParameterValue(LaunchConfiguration('target_delta_log_period'), value_type=float),
            'xy_goal_tolerance': ParameterValue(LaunchConfiguration('target_delta_xy_tolerance'), value_type=float),
            'yaw_goal_tolerance': ParameterValue(LaunchConfiguration('target_delta_yaw_tolerance'), value_type=float),
            'nav2_params_file': ParameterValue(LaunchConfiguration('params_file'), value_type=str),
        }],
    )

    collect_logs_on_shutdown = RegisterEventHandler(
        OnShutdown(
            on_shutdown=[
                ExecuteProcess(
                    cmd=['ros2', 'run', 'navigation', 'collect_ros_logs.py', '--log-dir', LaunchConfiguration('ros_log_dir')],
                    output='full',
                    shell=False,
                )
            ]
        )
    )

    return LaunchDescription([
        DeclareLaunchArgument('ros_log_dir', default_value=default_ros_log_dir),
        DeclareLaunchArgument('use_sim_time', default_value='false'),
        DeclareLaunchArgument('autostart', default_value='true'),
        DeclareLaunchArgument('robot_name', default_value='mid360s_robot'),
        DeclareLaunchArgument('fastlio_config_file', default_value='mid360s.yaml'),
        DeclareLaunchArgument('start_livox', default_value='true'),
        DeclareLaunchArgument('start_pointcloud_to_laserscan', default_value='false'),
        DeclareLaunchArgument('livox_launch_file', default_value='msg_MID360s_launch.py'),
        DeclareLaunchArgument('open3d_map', default_value=''),
        DeclareLaunchArgument('navigation_rviz', default_value='false'),
        DeclareLaunchArgument('fastlio_rviz', default_value='false'),
        DeclareLaunchArgument(
            'rviz_cfg',
            default_value=PathJoinSubstitution([navigation_share, 'rviz', 'navigation.rviz']),
        ),
        DeclareLaunchArgument(
            'robot_profile',
            default_value=PathJoinSubstitution([navigation_share, 'config', 'robots', LaunchConfiguration('robot_name'), 'robot_frames.yaml']),
        ),
        DeclareLaunchArgument(
            'open3d_config',
            default_value=PathJoinSubstitution([FindPackageShare('open3d_loc'), 'config', 'loc_param_robot.yaml']),
        ),
        DeclareLaunchArgument(
            'open3d_robot_config',
            default_value=PathJoinSubstitution([navigation_share, 'config', 'robots', LaunchConfiguration('robot_name'), 'open3d_loc.yaml']),
        ),
        DeclareLaunchArgument(
            'pointcloud_to_laserscan_config',
            default_value=PathJoinSubstitution([navigation_share, 'config', 'robots', LaunchConfiguration('robot_name'), 'pointcloud_to_laserscan.yaml']),
        ),
        DeclareLaunchArgument('nav2_params_basename', default_value='nav2_params.yaml'),
        DeclareLaunchArgument('use_velocity_smoother', default_value='false'),
        DeclareLaunchArgument('nav_to_pose_bt', default_value='configured'),
        DeclareLaunchArgument('wait_for_nav2_tf', default_value='true'),
        DeclareLaunchArgument('nav2_tf_wait_timeout', default_value='30.0'),
        DeclareLaunchArgument('nav2_tf_max_age', default_value='2.0'),
        DeclareLaunchArgument('wait_for_lidar', default_value='true'),
        DeclareLaunchArgument('lidar_topic', default_value='/livox/lidar'),
        DeclareLaunchArgument('lidar_wait_timeout', default_value='10.0'),
        DeclareLaunchArgument('wait_for_icp_init', default_value='true'),
        DeclareLaunchArgument('icp_init_topic', default_value='/odom2map'),
        DeclareLaunchArgument('icp_init_timeout', default_value='100.0'),
        DeclareLaunchArgument('enable_target_delta_monitor', default_value='false'),
        DeclareLaunchArgument('target_delta_log_period', default_value='1.0'),
        DeclareLaunchArgument('target_delta_xy_tolerance', default_value='0.25'),
        DeclareLaunchArgument('target_delta_yaw_tolerance', default_value='0.25'),
        DeclareLaunchArgument(
            'params_file',
            default_value=PathJoinSubstitution([
                navigation_share,
                'config',
                'robots',
                LaunchConfiguration('robot_name'),
                LaunchConfiguration('nav2_params_basename'),
            ]),
        ),
        DeclareLaunchArgument(
            'nav2_map',
            default_value=PathJoinSubstitution([navigation_share, 'maps', 'placeholder_map.yaml']),
        ),
        OpaqueFunction(function=_prepare_log_dir),
        SetEnvironmentVariable('ROS_LOG_DIR', LaunchConfiguration('ros_log_dir')),
        livox_launch,
        wait_for_lidar_process,
        shutdown_on_lidar_fail,
        localization_launch,
        initial_pose_node,
        wait_for_icp_init_process,
        shutdown_on_icp_fail,
        sensors_launch,
        wait_for_tf_process,
        launch_nav2_after_tf,
        nav2_launch,
        rviz_node,
        target_delta_monitor_node,
        collect_logs_on_shutdown,
    ])
