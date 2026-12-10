import os

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, SetEnvironmentVariable
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    config_file = LaunchConfiguration('pointcloud_to_laserscan_config')
    default_ros_log_dir = os.path.join(os.path.expanduser('~'), '.ros', 'ws_nav_logs')

    return LaunchDescription([
        DeclareLaunchArgument('ros_log_dir', default_value=default_ros_log_dir),
        DeclareLaunchArgument(
            'pointcloud_to_laserscan_config',
            default_value=PathJoinSubstitution(
                [FindPackageShare('navigation'), 'config', 'robots', LaunchConfiguration('robot_name'), 'pointcloud_to_laserscan.yaml']
            ),
        ),
        DeclareLaunchArgument('robot_name', default_value='default'),
        SetEnvironmentVariable('ROS_LOG_DIR', LaunchConfiguration('ros_log_dir')),
        Node(
            package='pointcloud_to_laserscan',
            executable='pointcloud_to_laserscan_node',
            name='pointcloud_to_laserscan',
            output='full',
            parameters=[config_file],
            remappings=[
                ('cloud_in', '/cloud_registered_imu'),
                ('scan', '/scan'),
            ],
        ),
    ])
