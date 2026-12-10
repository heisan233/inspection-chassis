import launch
import launch_ros
from ament_index_python.packages import get_package_share_directory
import os

import launch_ros.parameter_descriptions
def generate_launch_description():

    urdf_package_path = get_package_share_directory('tc_motor_pkg') # 获取默认路径
    default_urdf_path = os.path.join(urdf_package_path, 'urdf','robot.urdf') # urdf文件路径

    default_xacro_path = os.path.join(urdf_package_path, 'urdf','robot.xacro')

    default_rviz_config_path = os.path.join(urdf_package_path, 'config', 'config.rviz') # rviz文件路径
    # 声明一个urdf目录参数
    action_declare_arg_mode_path = launch.actions.DeclareLaunchArgument(
        name='robot_description', # 参数名
        default_value=str(default_urdf_path),# 参数默认值
        description='加载的模型文件路径'# 参数描述
    )
    # 通过cat命令将urdf文件路径径加载模型

    substitutions_command_result = launch.substitutions.Command([
        'cat ', # 命令后面加空格
        launch.substitutions.LaunchConfiguration('robot_description')
    ])
    
    # 创建参数对象
    action_description_value = launch_ros.parameter_descriptions.ParameterValue(
        substitutions_command_result,# 参数值
        value_type=str # 参数类型
    )
    # 创建robot状态发布节点
    action_robot_state_publisher = launch_ros.actions.Node(
        package='robot_state_publisher', # 包名
        executable='robot_state_publisher', # 节点名
        name='robot_state_publisher', # 节点名
        output='screen', # 输出方式
        parameters=[
            {"use_sim_time": True},
            {"robot_description": action_description_value}
        ]
    )
    # 创建关节状态发布节点
    action_joint_state_publisher = launch_ros.actions.Node(
        package='joint_state_publisher',
        executable='joint_state_publisher'
    )
    # 创建rviz节点
    action_rviz_node = launch_ros.actions.Node(
        package='rviz2',
        executable='rviz2',
        arguments=[
            "-d",
            default_rviz_config_path            
        ]
    )

    # 创建节点列表
    nodes = [
        action_declare_arg_mode_path,
        action_robot_state_publisher,
        action_joint_state_publisher,
        action_rviz_node,
    ]

    return launch.LaunchDescription( nodes)

