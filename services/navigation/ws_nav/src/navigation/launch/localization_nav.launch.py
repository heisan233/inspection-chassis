from launch import LaunchDescription
import os
import sys

from launch.actions import DeclareLaunchArgument, EmitEvent, ExecuteProcess, IncludeLaunchDescription, OpaqueFunction, RegisterEventHandler, SetEnvironmentVariable
from launch.event_handlers import OnProcessExit, OnShutdown
from launch.events import Shutdown
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare
import pathlib
import yaml

_THIS_DIR = pathlib.Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

from logging_utils import build_run_log_dir, prepare_run_log_dir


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
    robot_profile = LaunchConfiguration('robot_profile').perform(context)
    use_sim_time = LaunchConfiguration('use_sim_time')
    fastlio_config_file = LaunchConfiguration('fastlio_config_file')
    open3d_map = LaunchConfiguration('open3d_map').perform(context)
    open3d_config = LaunchConfiguration('open3d_config')
    open3d_robot_config = LaunchConfiguration('open3d_robot_config')
    robot_name = LaunchConfiguration('robot_name').perform(context)

    fast_lio_share = FindPackageShare('fast_lio')
    navigation_share = FindPackageShare('navigation').perform(context)
    with open(robot_profile, 'r', encoding='utf-8') as fp:
        profile = yaml.safe_load(fp) or {}

    params = profile.get('/**', {}).get('ros__parameters', {})
    frames = params.get('frames', {})
    tf_params = params.get('tf', {})
    base_to_imu_tf = tf_params.get('base_to_imu', {})
    imu_xyz = [str(v) for v in base_to_imu_tf.get('xyz', [0.0, 0.0, 0.0])]
    imu_rpy = [str(v) for v in base_to_imu_tf.get('rpy', [0.0, 0.0, 0.0])]
    imu_frame = frames.get('imu', 'imu_link')
    base_frame = frames.get('base', 'base_link')

    frame_names = {
        'map': frames.get('map', 'map'),
        'odom': frames.get('odom', 'odom'),
        'base': base_frame,
        'imu': imu_frame,
    }
    reverse_map = {}
    duplicates = []
    for key, value in frame_names.items():
        if value in reverse_map:
            duplicates.append(f'{reverse_map[value]}={key}={value}')
        else:
            reverse_map[value] = key
    if duplicates:
        raise RuntimeError(f"Duplicate frame names in robot profile: {', '.join(duplicates)}")

    resolved_open3d_map = _resolve_map_input(open3d_map, navigation_share, robot_name) if open3d_map else ''
    if not resolved_open3d_map:
        raise RuntimeError('open3d_map is required for localization_nav.launch.py')

    if not pathlib.Path(resolved_open3d_map).exists():
        raise RuntimeError(f'open3d_map does not exist: {resolved_open3d_map}')

    fast_lio_launch = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            PathJoinSubstitution([fast_lio_share, 'launch', 'mapping.launch.py'])
        ),
        launch_arguments={
            'use_sim_time': use_sim_time,
            'config_file': fastlio_config_file,
            'rviz': LaunchConfiguration('fastlio_rviz'),
            'ros_log_dir': LaunchConfiguration('ros_log_dir'),
        }.items(),
    )

    open3d_loc_node = Node(
        package='open3d_loc',
        executable='global_localization_node',
        name='global_localization_node',
        output='full',
        respawn=True,
        parameters=[
            open3d_config,
            open3d_robot_config,
            {
                'path_map': resolved_open3d_map,
                'use_sim_time': use_sim_time,
            }
        ],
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

    fastlio_shutdown = RegisterEventHandler(
        OnProcessExit(
            on_exit=lambda event, context: [
                EmitEvent(event=Shutdown(
                    reason=f'fastlio_mapping exited (code {event.returncode}); shutting down entire launch.'
                ))
            ] if not context.is_shutdown and 'fastlio_mapping' in getattr(event, 'process_name', '')
            else []
        ),
    )

    return [fast_lio_launch, base_to_imu, open3d_loc_node, fastlio_shutdown]


def _prepare_log_dir(context):
    prepare_run_log_dir(LaunchConfiguration('ros_log_dir').perform(context))
    return []


def generate_launch_description():
    open3d_loc_share = FindPackageShare('open3d_loc')
    navigation_share = FindPackageShare('navigation')
    ros_log_root = os.path.join(os.path.expanduser('~'), '.ros', 'ws_nav_logs')
    default_ros_log_dir = build_run_log_dir(ros_log_root, 'localization')
    ros_log_dir = LaunchConfiguration('ros_log_dir')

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
        DeclareLaunchArgument('robot_name', default_value='default'),
        DeclareLaunchArgument('fastlio_config_file', default_value='mid360s.yaml'),
        DeclareLaunchArgument('fastlio_rviz', default_value='false'),
        DeclareLaunchArgument(
            'open3d_map',
            default_value='',
            description='Absolute path to the global point-cloud map used by open3d_loc; ply is recommended and pcd may also work.',
        ),
        DeclareLaunchArgument(
            'robot_profile',
            default_value=PathJoinSubstitution([navigation_share, 'config', 'robots', LaunchConfiguration('robot_name'), 'robot_frames.yaml']),
        ),
        DeclareLaunchArgument(
            'open3d_robot_config',
            default_value=PathJoinSubstitution([navigation_share, 'config', 'robots', LaunchConfiguration('robot_name'), 'open3d_loc.yaml']),
        ),
        DeclareLaunchArgument(
            'open3d_config',
            default_value=PathJoinSubstitution([open3d_loc_share, 'config', 'loc_param_robot.yaml']),
        ),
        OpaqueFunction(function=_prepare_log_dir),
        SetEnvironmentVariable('ROS_LOG_DIR', ros_log_dir),
        OpaqueFunction(function=_make_nodes),
        collect_logs_on_shutdown,
    ])
