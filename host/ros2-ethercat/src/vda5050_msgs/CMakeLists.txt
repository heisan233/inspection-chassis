cmake_minimum_required(VERSION 3.5)
project(vda5050_msgs)

# 查找依赖包
find_package(ament_cmake REQUIRED)
find_package(rosidl_default_generators REQUIRED)  # 消息生成核心模块
find_package(std_msgs REQUIRED)
find_package(geometry_msgs REQUIRED)

# 定义消息文件
set(msg_files
  "msg/Order.msg"
  "msg/State.msg"
)

# 生成消息
rosidl_generate_interfaces(${PROJECT_NAME}
  ${msg_files}
  DEPENDENCIES std_msgs geometry_msgs  # 依赖的其他消息包
)

ament_export_dependencies(rosidl_default_runtime)
ament_package()

