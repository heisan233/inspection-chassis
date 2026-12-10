from launch import LaunchDescription
from launch_ros.actions import Node

def generate_launch_description():
    return LaunchDescription([
        Node(
            package='twist_stamper',
            executable='twist_stamper',
            name='twist_stamper',
            parameters=[
                {'frame_id': 'base_link'}, 
            ],
            output='screen'
        )
    ])