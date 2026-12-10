import os
import pathlib
import sys

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, EmitEvent, ExecuteProcess, IncludeLaunchDescription, OpaqueFunction, RegisterEventHandler, SetEnvironmentVariable
from launch.conditions import IfCondition
from launch.event_handlers import OnProcessExit, OnShutdown
from launch.events import Shutdown
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare
import yaml

_THIS_DIR = pathlib.Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

from logging_utils import build_run_log_dir, prepare_run_log_dir


def _make_nodes(context):
    use_sim_time = LaunchConfiguration('use_sim_time')
    fastlio_config_file = LaunchConfiguration('fastlio_config_file')
    livox_launch_file = LaunchConfiguration('livox_launch_file')
    rviz = LaunchConfiguration('rviz')
    map_file_path = LaunchConfiguration('map_file_path')
    ros_log_dir = LaunchConfiguration('ros_log_dir')
    robot_profile = LaunchConfiguration('robot_profile').perform(context)
    publish_static_map_to_odom = LaunchConfiguration('publish_static_map_to_odom').perform(context).lower() in (
        'true',
        '1',
        'yes',
        'on',
    )

    livox_share = FindPackageShare('livox_ros_driver2')
    fast_lio_share = FindPackageShare('fast_lio')

    with open(robot_profile, 'r', encoding='utf-8') as fp:
        profile = yaml.safe_load(fp) or {}

    params = profile.get('/**', {}).get('ros__parameters', {})
    frames = params.get('frames', {})
    tf_params = params.get('tf', {})
    base_to_imu_tf = tf_params.get('base_to_imu', {})
    base_to_motion_tf = tf_params.get('base_to_motion', {})
    imu_xyz = [str(v) for v in base_to_imu_tf.get('xyz', [0.0, 0.0, 0.0])]
    imu_rpy = [str(v) for v in base_to_imu_tf.get('rpy', [0.0, 0.0, 0.0])]
    imu_frame = frames.get('imu', 'imu_link')
    map_frame = frames.get('map', 'map')
    odom_frame = frames.get('odom', 'odom')
    base_frame = frames.get('base', 'base_link')

    livox_launch = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            PathJoinSubstitution([livox_share, 'launch_ROS2', livox_launch_file])
        )
    )

    fast_lio_launch = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            PathJoinSubstitution([fast_lio_share, 'launch', 'mapping.launch.py'])
        ),
        launch_arguments={
            'use_sim_time': use_sim_time,
            'config_file': fastlio_config_file,
            'rviz': rviz,
            'map_file_path': map_file_path,
            'ros_log_dir': ros_log_dir,
        }.items(),
    )

    # FAST_LIO publishes odom -> base_link externally; keep imu_link as a base_link child.
    base_to_imu = Node(
        package='tf2_ros',
        executable='static_transform_publisher',
        name='base_link_to_imu_link',
        output='full',
        arguments=[
            '--x', imu_xyz[0],
            '--y', imu_xyz[1],
            '--z', imu_xyz[2],
            '--roll', imu_rpy[0],
            '--pitch', imu_rpy[1],
            '--yaw', imu_rpy[2],
            '--frame-id', base_frame,
            '--child-frame-id', imu_frame,
        ],
    )

    nodes = [livox_launch, fast_lio_launch, base_to_imu]

    if publish_static_map_to_odom:
        nodes.append(Node(
            package='tf2_ros',
            executable='static_transform_publisher',
            name='map_to_odom',
            output='full',
            arguments=[
                '--x', '0.0',
                '--y', '0.0',
                '--z', '0.0',
                '--roll', '0.0',
                '--pitch', '0.0',
                '--yaw', '0.0',
                '--frame-id', map_frame,
                '--child-frame-id', odom_frame,
            ],
        ))

    return nodes


def _prepare_log_dir(context):
    prepare_run_log_dir(LaunchConfiguration('ros_log_dir').perform(context))
    return []


def generate_launch_description():
    ros_log_root = os.path.join(os.path.expanduser('~'), '.ros', 'ws_nav_logs')
    default_ros_log_dir = build_run_log_dir(ros_log_root, 'mapping')
    auto_save_map = LaunchConfiguration('auto_save_map')
    ros_log_dir = LaunchConfiguration('ros_log_dir')
    navigation_share = FindPackageShare('navigation')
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

    save_map_on_shutdown = RegisterEventHandler(
        OnShutdown(
            on_shutdown=[
                ExecuteProcess(
                    cmd=['ros2', 'service', 'call', '/map_save', 'std_srvs/srv/Trigger', '{}'],
                    output='full',
                    shell=False,
                )
            ]
        ),
        condition=IfCondition(auto_save_map),
    )

    collect_logs_on_shutdown = RegisterEventHandler(
        OnShutdown(
            on_shutdown=[
                ExecuteProcess(
                    cmd=['ros2', 'run', 'navigation', 'collect_ros_logs.py', '--log-dir', ros_log_dir],
                    output='full',
                    shell=False,
                )
            ]
        )
    )

    return LaunchDescription([
        DeclareLaunchArgument('ros_log_dir', default_value=default_ros_log_dir),
        DeclareLaunchArgument('use_sim_time', default_value='false'),
        DeclareLaunchArgument('fastlio_config_file', default_value='mid360s.yaml'),
        DeclareLaunchArgument('livox_launch_file', default_value='msg_MID360s_launch.py'),
        DeclareLaunchArgument('wait_for_lidar', default_value='true'),
        DeclareLaunchArgument('lidar_topic', default_value='/livox/lidar'),
        DeclareLaunchArgument('lidar_wait_timeout', default_value='10.0'),
        DeclareLaunchArgument('rviz', default_value='true'),
        DeclareLaunchArgument(
            'publish_static_map_to_odom',
            default_value='true',
            description='Publish a static map->odom transform for mapping/RViz startup. Set false when another localization node publishes map->odom.',
        ),
        DeclareLaunchArgument('robot_name', default_value='mid360s_robot'),
        DeclareLaunchArgument(
            'robot_profile',
            default_value=PathJoinSubstitution([navigation_share, 'config', 'robots', LaunchConfiguration('robot_name'), 'robot_frames.yaml']),
        ),
        DeclareLaunchArgument(
            'map_file_path',
            default_value='./fastlio_map.pcd',
            description='Default output path for FAST_LIO /map_save.',
        ),
        DeclareLaunchArgument(
            'auto_save_map',
            default_value='false',
            description='Call /map_save automatically when the launch system shuts down.',
        ),
        OpaqueFunction(function=_prepare_log_dir),
        SetEnvironmentVariable('ROS_LOG_DIR', ros_log_dir),
        OpaqueFunction(function=_make_nodes),
        wait_for_lidar_process,
        shutdown_on_lidar_fail,
        save_map_on_shutdown,
        collect_logs_on_shutdown,
    ])
