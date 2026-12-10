from launch import LaunchDescription
from launch.substitutions import Command, FindExecutable, PathJoinSubstitution, LaunchConfiguration
from launch.actions import DeclareLaunchArgument, RegisterEventHandler, TimerAction, ExecuteProcess
from launch.conditions import IfCondition
from launch.event_handlers import OnProcessExit
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare
import os
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.actions import IncludeLaunchDescription, OpaqueFunction
from launch_ros.parameter_descriptions import ParameterValue
from launch.substitutions import PathJoinSubstitution
from ament_index_python.packages import get_package_share_directory
def generate_launch_description():
    """生成机器人控制启动描述（彻底解决二次启动失败）"""

    # 声明参数（完全保留原有）
    declared_arguments = []
    declared_arguments.append(
        DeclareLaunchArgument(
            'description_file',
            default_value='motor_drive.config.xacro',
            description='URDF/XACRO description file with the axis.',
        )
    )

    description_file = LaunchConfiguration('description_file')
    # 生成URDF内容（完全保留原有）
    robot_description_content = Command(
        [
            PathJoinSubstitution([FindExecutable(name="xacro")]),
            " ",
            PathJoinSubstitution(
                [
                    FindPackageShare("tc_motor_pkg"),
                    "description/config",
                    description_file,
                ]
            ),
        ]
    )
    robot_description = {"robot_description": ParameterValue(robot_description_content, value_type=str)}
    # 控制器配置文件路径（完全保留原有）
    robot_controllers = PathJoinSubstitution(
        [
            FindPackageShare("tc_motor_pkg"),
            "config",
            "controllers.yaml",
        ]
    )  

    # ------------------- 关键修复1：优化资源清理（添加sudo免密提示+简化命令）-------------------
    clean_processes = ExecuteProcess(
    cmd=[
        "bash", "-c",
        "echo '开始清理EtherCAT资源...'; "
        # 所有命令用完整路径，与sudoers配置完全一致
        "sudo /usr/bin/pkill -9 -f ros2_control_node 2>/dev/null; "
        "sudo /usr/bin/pkill -9 -f controller_manager 2>/dev/null; "
        "sudo /usr/bin/pkill -9 -f ethercat 2>/dev/null; "
        "sudo /etc/init.d/ethercat restart 2>/dev/null; "
        # 明确指定ethercat完整路径，测试资源是否清理成功
        "sudo /usr/local/bin/ethercat master; "
        "sleep 1; "
        "echo 'EtherCAT 资源清理完成！'; "
    ],
    output="screen",
    name="clean_ethercat_processes",
    shell=True,
    emulate_tty=True
    )
    

    # 控制器管理器节点（保留原有）
    control_node = Node(
        package="controller_manager",
        executable="ros2_control_node",
        parameters=[robot_description, robot_controllers],
        output="both",
        remappings=[
            ('tf', '/tf_raw'),
            ('tf_static', '/tf_static_raw'),
        ]
    )
    
    
    
    robot_state_pub_node = Node(
        package="robot_state_publisher",
        executable="robot_state_publisher",
        output="both",
        parameters=[robot_description],
    )
    # ------------------- 关键修复2：简化控制器启动逻辑（不依赖事件链，延迟必启动）-------------------
    # 关节状态广播器（必需）- 延迟5秒启动（确保control_node已就绪）
    joint_state_broadcaster_spawner = TimerAction(
        period=5.0,
        actions=[
            Node(
                package="controller_manager",
                executable="spawner",
                arguments=["joint_state_broadcaster", "-c", "/controller_manager"],
                output="screen"
            )
        ]
    )

     # 设置零位，位置模式必须
    init_zero_position = ExecuteProcess(
        cmd=[
          'bash', '-c',
          'sleep 15 && '  # 等待控制器启动
          'echo "设置初始零位..." && '
          'ros2 topic pub -1 /position_controller/commands std_msgs/msg/Float64MultiArray "data: [0.0]"'
        ],
                output='screen',
                 name='init_zero_position'
    )
    # 差速底盘控制器（核心控制）- 延迟8秒启动（确保关节广播器已加载）
    diffbot_base_controller_spawner = TimerAction(
        period=10.0,
        actions=[
            Node(
                package="controller_manager",
                executable="spawner",
                arguments=[
                    "diffbot_base_controller",
                    "-c", "/controller_manager",
                    "--switch-timeout", "20.0",
                ],
                output="screen"
            )
        ]
    )

    # 速度控制器（按需启用）
    # velocity_controller_spawner = Node(
    #     package="controller_manager",
    #     executable="spawner",
    #     arguments=["velocity_controller", "-c", "/controller_manager"],
    # )
   # 位置控制器（按需启用）  
    position_controller_spawner = Node(
        package="controller_manager",
        executable="spawner",
        arguments=["position_controller", "-c", "/controller_manager"],
    )
    # 站点控制节点
    station_control_node = Node(
        package='tc_motor_pkg',
        executable='station_control_node',
        name='station_control_node',
        output='screen',
        parameters=[
            # 可以在这里添加参数配置
        ]
    )
    
    # 键盘输入节点
    keyboard_input_node = Node(
        package='tc_motor_pkg',
        executable='keyboard_input_node',
        name='keyboard_input_node',
        output='screen',
        prefix='gnome-terminal --',  # 在新终端窗口中运行
    )
#    )

    # imu_node = Node(
    #     package="yesense_std_ros2",
    #     executable="yesense_node_publisher"
    # )

    # 话题转发节点（保留原有）
    cmd_vel_remap_node = Node(
        package="topic_tools",
        executable="relay",
        name="cmd_vel_relay_node",
        arguments=[
            "/cmd_vel_stamped",
            "/diffbot_base_controller/cmd_vel"
        ],
        output="screen"
    )

#    odom_remap_node = Node(
#        package="topic_tools",
#        executable="relay",
#        name="odom_relay_node",
#        arguments=[
#            "/diffbot_base_controller/odom",
#            "/odom"
#        ],
#        output="screen"
#    )

    # # 键盘控制节点（按需启用）
    # workspace_dir = os.path.expanduser('~/ros2-ethercat')
    # src_dir = os.path.join(workspace_dir, 'src', 'tc_motor_pkg')
    # keyboard_script_path = os.path.join(src_dir, 'src', 'diff_drive_keyboard_control.py')
    # keyboard_control_terminal = ExecuteProcess(
    #     cmd=[
    #         'gnome-terminal',
    #         '--',
    #         'bash',
    #         '-c',
    #         f'cd {src_dir} && python3 {keyboard_script_path}; exec bash'
    #     ],
    #     output='screen',
    #     name='keyboard_control_terminal'
    # )

    controller_log_node = Node(
        package="controller_log",
        executable="controller_logger",
        name="controller_log_node",
        output="screen"
    )
  
    twist_stamper_launch = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            os.path.join(
                get_package_share_directory('twist_stamper'),
                'launch',
                'twist_stamper.launch.py'
            )
        )
    )  

    # ros2_rs485_node = Node(
    #     package="ros2_rs485",
    #     executable="rs485_interface_node",
    #     name="ros2_rs485_node",
    #     output="screen"
    # )

    # ------------------- 最终节点列表（按启动顺序排列）-------------------
    nodes = [
        #clean_processes,
        control_node,  # 直接启动control_node，不依赖clean_processes的事件
        robot_state_pub_node,
        station_control_node,  # 添加站点控制节点
     #   keyboard_control_node,  
        joint_state_broadcaster_spawner,  # 延迟5秒启动关节广播器
        diffbot_base_controller_spawner,  # 延迟8秒启动差速控制器
        init_zero_position,
        TimerAction(
            period=15.0,  # 15s delay
            actions=[position_controller_spawner,
                     ],
                   ),
        cmd_vel_remap_node,
       #velocity_controller_spawner,
#         position_controller_spawner,
        # imu_node,
        controller_log_node,
        # keyboard_input_node,  # 添加键盘输入节点
        # ros2_rs485_node
        twist_stamper_launch
    ]

    return LaunchDescription(declared_arguments + nodes)
