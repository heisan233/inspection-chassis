# Navigation 集成说明

这个包用于把现有的 `fast_lio`、`open3d_loc` 和 Nav2 组织成一套可运行的导航框架。

使用 ARM64 容器在 Jetson 实车运行时，完整的建图、地图转换、导航及宿主机 RViz 操作步骤见 [Jetson 实车建图与导航](../../../JETSON_USAGE.md)。本页保留功能包自身的配置、接口与 launch 参数说明。

## 安装运行依赖

当前这套导航链路在运行前，至少需要安装以下 ROS 2 运行时包：

```bash
sudo apt update
sudo apt install -y \
  ros-humble-navigation2 \
  ros-humble-nav2-bringup \
  ros-humble-nav2-map-server \
  ros-humble-nav2-navfn-planner \
  ros-humble-nav2-smac-planner \
  ros-humble-nav2-dwb-controller \
  ros-humble-nav2-rotation-shim-controller \
  ros-humble-nav2-regulated-pure-pursuit-controller \
  ros-humble-nav2-velocity-smoother \
  ros-humble-pointcloud-to-laserscan
```

说明：

- `default/nav2_params.yaml` 使用了 `nav2_navfn_planner/NavfnPlanner`
- `mid360s_robot/nav2_params.yaml` 使用 `nav2_smac_planner/SmacPlannerLattice`、`navigation::FinalPoseController` 和 `nav2_regulated_pure_pursuit_controller::RegulatedPurePursuitController`
- `mid360s_robot/nav2_params_navfn_dwb.yaml` 使用 `nav2_navfn_planner/NavfnPlanner` 和 `dwb_core::DWBLocalPlanner`
- 如果启动时设置 `use_velocity_smoother:=true`，还需要 `ros-humble-nav2-velocity-smoother`
- 如果缺少对应插件包，`planner_server` / `controller_server` / `velocity_smoother` 可能会在启动时直接退出

如果还需要常用调试工具，可以继续安装：

```bash
sudo apt install -y \
  ros-humble-rqt \
  ros-humble-rqt-graph \
  ros-humble-rviz2
```

如果还要使用 `src/pcd2pgm` 这条 3D 点云转 2D 地图链路，建议额外安装：

```bash
sudo apt install -y \
  ros-humble-pcl-ros
```

说明：

- `pcd2pgm` 依赖 `pcl_ros` / `pcl_conversions`
- 用 `pcd2pgm` 生成地图后，保存 `yaml/pgm` 仍然使用 `nav2_map_server` 提供的 `map_saver_cli`
- 上面已经安装的 `ros-humble-nav2-map-server` 就包含 `map_saver_cli`

安装完成后，建议先执行：

```bash
source /opt/ros/humble/setup.zsh
source /home/liyihan/work/nav/ws_nav/install/setup.zsh
```

然后检查关键运行时包是否可见：

```bash
ros2 pkg list | egrep 'pointcloud_to_laserscan|nav2_map_server|nav2_planner|nav2_navfn_planner|nav2_smac_planner|nav2_controller|nav2_dwb_controller|nav2_rotation_shim_controller|nav2_regulated_pure_pursuit_controller|nav2_velocity_smoother|nav2_behaviors|nav2_bt_navigator|nav2_waypoint_follower|nav2_lifecycle_manager'
```

## 机器人配置

机器人相关参数统一放在：

```text
config/robots/<robot_name>/
```

当前默认提供两套配置：

- `default`
- `mid360s_robot`

每个机器人目录下包含：

- `robot_frames.yaml`
  机器人 frame 名称、静态 TF 偏移和基础接口话题。
  静态外参键名为 `base_to_imu`，描述 `base_link → imu_link` 的静态 TF。
- `pointcloud_to_laserscan.yaml`
  将点云切片成 2D 激光时使用的高度和距离参数
- `nav2_params*.yaml`
  Nav2 的控制器、costmap、行为树等参数；`mid360s_robot` 目录下按 planner/controller 组合区分文件名
- `open3d_loc.yaml`
  `open3d_loc` 的默认接口配置

如果要适配新机器人，推荐直接复制 `config/robots/default` 或 `config/robots/mid360s_robot`，再按实际机器人修改。

### 雷达安装高度相关配置

如果后续要根据真实安装高度调整系统行为，优先关注这两个位置：

- `config/robots/<robot_name>/robot_frames.yaml`
  用于描述机器人级静态 TF，例如 `base_to_imu`。如果需要把安装高度重新并入 TF 链，优先改这里。
- `config/robots/<robot_name>/pointcloud_to_laserscan.yaml`
  用于决定哪些高度层会进入 `/scan`，因此会直接影响局部障碍地图和 Nav2 的障碍感知范围。
  在当前运行链里，实际避障效果更直接受这里的 `min_height / max_height` 影响。

需要注意：

- `FAST_LIO/config/*.yaml` 里的 `extrinsic_T / extrinsic_R` 只描述 LiDAR 相对 IMU 的设备内部外参，不用于表达“雷达离地安装高度”。
- 当前导航链路保持 `/odom_lio` 和 Nav2 对外使用 `base_link` 语义；FAST_LIO 内部 body frame 为 `imu_link`，发布对外里程计时会换算到 `base_link`。

## 当前接口说明

### FAST_LIO 对外接口

`FAST_LIO` 当前主要对外发布以下接口：

- `/odom_lio`
  `nav_msgs/msg/Odometry`
  LIO 输出的局部里程计，语义上对应 `odom -> base_link`

- `/cloud_registered_odom`
  `sensor_msgs/msg/PointCloud2`
  在 `odom` 语义下的注册点云，适合用于地图配准和定位输入。`open3d_loc` 默认订阅这条点云。

- `/cloud_registered_imu`
  `sensor_msgs/msg/PointCloud2`
  在 `imu_link` 语义下的注册点云（FAST_LIO 的 body_frame 现为 `imu_link`），适合用于机器人本体坐标下的局部感知、点云切片和避障输入。Nav2 当前使用的 `/scan` 就是从这条点云转换得到。

- `/cloud_map`
  `sensor_msgs/msg/PointCloud2`
  FAST_LIO 发布的地图点云

- `/path_lio`
  `nav_msgs/msg/Path`
  FAST_LIO 输出的路径

- `/map_save`
  `std_srvs/srv/Trigger`
  显式触发保存 FAST_LIO 地图

### open3d_loc 对外接口

`open3d_loc` 当前默认使用和发布的关键接口包括：

- 订阅 `/odom_lio`
  作为输入里程计

- 订阅 `/cloud_registered_odom`
  作为当前点云输入

- 订阅 `/initialpose`
  作为人工初始化位姿输入

- 发布 `/odom2map`
  `nav_msgs/msg/Odometry`
  表示 `map -> odom`

除此之外，`open3d_loc` 还会发布一些调试或中间结果话题，例如：

- `/baselink2map`
- `/motionlink2map`
- `/scan2map`
- `/localization_3d`

其中需要注意：

- 当前 `mid360s_robot` 配置已经把 `motion` 收敛到 `base_link`
- 因此 `/motionlink2map` 更偏兼容性/调试输出，不再是独立主导航链上的关键结果

### Nav2 侧使用的输入

Nav2 当前主要依赖：

- 静态地图 `/map`
- TF 主链路 `map -> odom -> base_link -> imu_link`
- 2D 激光 `/scan`

其中 `/scan` 由 `pointcloud_to_laserscan` 从 `/cloud_registered_imu` 转换得到。
当前 `mid360s_robot` 配置已经统一到 `base_link` 主链，`motion_link` 不再作为主导航关键帧参与运行。

## 启动文件

- `mapping.launch.py`
  启动 Livox 驱动和 FAST_LIO，用于建图；支持在退出时自动保存地图
  默认发布静态 `map -> odom` 以补齐建图/RViz TF 链路。如果同时运行会发布动态 `map -> odom` 的定位节点，需设置 `publish_static_map_to_odom:=false`

- `localization_nav.launch.py`
  启动 `FAST_LIO`、`open3d_loc` 以及必要的静态 TF

- `sensors.launch.py`
  启动 `pointcloud_to_laserscan`，为 Nav2 提供 `/scan`

- `nav2_bringup.launch.py`
  启动 `map_server`、`planner_server`、`controller_server`、`bt_navigator`、`behavior_server`、`waypoint_follower` 和 `lifecycle_manager`

- `navigation_stack.launch.py`
  启动完整导航链路

## 关键启动参数

- `robot_name`
  选择机器人配置目录，例如 `mid360s_robot`

- `fastlio_config_file`
  `FAST_LIO/config/` 下的配置文件名，例如 `mid360s.yaml`

- `start_livox`
  是否在导航启动时一并拉起 Livox 驱动。默认 `true`

- `navigation_rviz`
  是否在导航启动时额外拉起导航主界面的 `rviz2`。默认 `false`

- `fastlio_rviz`
  是否为 `FAST_LIO` 额外拉起它自己的 `rviz2`。默认 `false`

- `rviz_cfg`
  `rviz2` 使用的配置文件路径。默认使用 `navigation/rviz/navigation.rviz`

- `livox_launch_file`
  `livox_ros_driver2/launch_ROS2/` 下的 launch 文件名，例如 `msg_MID360_launch.py`

- `open3d_map`
  提供给 `open3d_loc` 的全局点云地图。支持两种传法：
  - 绝对路径
  - 仅传文件名，此时会优先在 `navigation/maps/<robot_name>/` 下查找，再回退到 `navigation/maps/`

  `ply` 更推荐，`pcd` 原理上也可以使用。
  导航定位启动时这是必填项；如果缺失或路径不存在，launch 会直接报错并退出。

- `nav2_map`
  提供给 Nav2 的 `map.yaml`。同样支持：
  - 绝对路径
  - 仅传文件名，自动在 `navigation/maps/<robot_name>/` 和 `navigation/maps/` 下查找

- `enable_target_delta_monitor`
  是否启动目标位姿偏差监控节点。默认 `false`。开启后会在收到 `/goal_pose` 后，按周期打印机器人到目标点的 `xy/yaw` 剩余偏差和配置容差；当 Nav2 `/navigate_to_pose` action 报告成功后，节点会停止打印该目标的偏差。

- `target_delta_log_period`
  目标位姿偏差日志周期，单位秒。默认 `1.0`。

- `target_delta_xy_tolerance` / `target_delta_yaw_tolerance`
  日志中用于对比的目标容差回退值，默认都是 `0.25`。监控节点会优先读取当前 `params_file` 中 `controller_server.ros__parameters.current_goal_checker` 对应的 `xy_goal_tolerance` / `yaw_goal_tolerance`；只有读取失败时才使用这两个 launch 参数。

## 日志整理

顶层启动入口在运行时会把 ROS 日志写到：

```text
~/.ros/ws_nav_logs/<timestamp>-<run-name>/
```

并维护一个固定入口：

```text
~/.ros/ws_nav_logs/latest
```

正常退出时，launch 会自动调用 `collect_ros_logs.py`，在本次运行目录里生成：

- `combined.log`
  聚合后的运行日志，每一行带本地时间、epoch 时间、logger 名和来源文件位置
- `alerts.log`
  只保留 `WARN/ERROR/FATAL`

如果需要手动整理日志，可以直接运行：

```bash
ros2 run navigation collect_ros_logs.py
```

默认行为：

- 不传参数时，处理 `~/.ros/ws_nav_logs/latest`
- 传 `--base-dir` 时，处理 `<base-dir>/latest`
- 传 `--log-dir` 时，直接处理指定运行目录

示例：

```bash
ros2 run navigation collect_ros_logs.py

ros2 run navigation collect_ros_logs.py \
  --base-dir ~/.ros/ws_nav_logs

ros2 run navigation collect_ros_logs.py \
  --log-dir ~/.ros/ws_nav_logs/2026-04-22-15-30-12-navigation
```

## 导航启动示例

```bash
source /opt/ros/humble/setup.bash
source install/setup.bash

ros2 launch navigation navigation_stack.launch.py \
  robot_name:=mid360s_robot \
  start_livox:=true \
  fastlio_config_file:=mid360s.yaml \
  livox_launch_file:=msg_MID360s_launch.py \
  navigation_rviz:=true \
  fastlio_rviz:=false \
  open3d_map:=/abs/path/to/global_map.ply \
  nav2_map:=/abs/path/to/nav2_map.yaml
```

如果地图文件放在：

```text
navigation/maps/mid360s_robot/
```

也可以直接只传文件名：

```bash
ros2 launch navigation navigation_stack.launch.py \
  robot_name:=mid360s_robot \
  start_livox:=true \
  fastlio_config_file:=mid360s.yaml \
  livox_launch_file:=msg_MID360s_launch.py \
  open3d_map:=global_map.pcd \
  nav2_map:=nav2_map.yaml
```

如果需要使用 Navfn + DWB 配置，把 `nav2_params_basename` 改为
`nav2_params_navfn_dwb.yaml`。

### NavigateToPose 行为树切换

可以通过 `nav_to_pose_bt` 显式切换 `NavigateToPose` 行为树：

- `configured`：默认值，不在 launch 中覆盖 `default_nav_to_pose_bt_xml`，完全使用参数 YAML 内的配置
- `wait_first`：遇到动态障碍物导致 `FollowPath` 失败时，先等待 5 秒，再清理局部代价地图并重新规划
- `default`：使用 Nav2 自带的 `navigate_to_pose_w_replanning_and_recovery.xml`

例如保留 RPP 控制器，但使用等待优先行为树：

```bash
ros2 launch navigation navigation_stack.launch.py \
  robot_name:=mid360s_robot \
  nav_to_pose_bt:=wait_first
```

### FinalPoseController 末端精修

`mid360s_robot/nav2_params.yaml` 中的 `FollowPath` 使用 `navigation::FinalPoseController`。
该控制器在距离目标较远时委托给 RPP；进入 `final_window` 后按
`xy_goal_tolerance` / `yaw_goal_tolerance` 做差速轮末端精修：

- `xy_delta` 未进容差时，保持低速 `linear.x` 补位置，并用小幅 `angular.z` 修正朝向目标点；接近目标时通过 `xy_yaw_blend_window` / `k_yaw_during_xy` 混入部分 `yaw_delta`，减少补 xy 时把最终朝向带偏
- 目标点在车体后方且仍未进 xy 容差时，可通过 `allow_final_reversing` 只在末端小范围倒车补位；RPP 路径跟踪仍由 `allow_reversing` 控制
- `xy_delta` 已进容差但 `yaw_delta` 未进容差时，原地补目标朝向
- 两者都进容差后输出零速度

运行时可确认实际加载的控制器和末端参数：

```bash
ros2 param get /controller_server FollowPath.plugin
ros2 param get /controller_server FollowPath.primary_controller
ros2 param get /controller_server FollowPath.final_window
ros2 param get /controller_server FollowPath.xy_goal_tolerance
ros2 param get /controller_server FollowPath.yaw_goal_tolerance
ros2 param get /controller_server FollowPath.xy_yaw_blend_window
ros2 param get /controller_server FollowPath.k_yaw_during_xy
ros2 param get /controller_server FollowPath.allow_final_reversing
ros2 param get /controller_server FollowPath.allow_reversing
ros2 param get /controller_server progress_checker.required_movement_radius
ros2 param get /controller_server progress_checker.movement_time_allowance
```

## 建图启动示例

```bash
source /opt/ros/humble/setup.bash
source install/setup.bash

ros2 launch navigation mapping.launch.py \
  fastlio_config_file:=mid360s.yaml \
  livox_launch_file:=msg_MID360s_launch.py \
  auto_save_map:=false
```

如果该建图启动文件需要和 `open3d_loc` 等定位节点同时运行，关闭静态 `map -> odom`，避免同一条 TF 边出现两个发布者：

```bash
ros2 launch navigation mapping.launch.py \
  fastlio_config_file:=mid360s.yaml \
  livox_launch_file:=msg_MID360s_launch.py \
  auto_save_map:=false \
  publish_static_map_to_odom:=false
```

建图结束后，推荐显式调用保存：

```bash
ros2 run navigation save_fastlio_map.py
```

这比依赖退出时自动调用 `/map_save` 更稳定。

默认情况下，`FAST_LIO` 地图会保存到启动 `mapping.launch.py` 时所在当前目录下的：

```text
./fastlio_map.pcd
```

## 3D 地图转 2D 地图

当前仓库支持的完整流程是：

- 用 `FAST_LIO` 保存 3D 点云地图 `fastlio_map.pcd`
- 将 3D 点云转换成 Nav2 使用的 2D `yaml/pgm`
- 在导航时加载生成后的 2D 地图

1. 先执行建图并保存 3D 地图：

```bash
ros2 launch navigation mapping.launch.py \
  fastlio_config_file:=mid360s.yaml \
  livox_launch_file:=msg_MID360s_launch.py \
  auto_save_map:=false

ros2 run navigation save_fastlio_map.py
```

2. 将 3D 点云转换成 2D Nav2 地图。当前仓库提供两种方式：

- 方式 A：`navigation/scripts/pointcloud_to_nav2_map.py`
  轻量、直接输出 `yaml/pgm`，支持 `pcd/ply`

- 方式 B：`pcd2pgm`
  基于 ROS 2 + PCL，可做滤波并在 RViz 中预览，输入为 `pcd`，再通过 `map_saver_cli` 保存

### 方式 A：使用仓库内脚本直接生成

```bash
ros2 run navigation pointcloud_to_nav2_map.py -- \
  --input ./fastlio_map.pcd \
  --output ./nav2_map \
  --resolution 0.05 \
  --z-min 0.0 \
  --z-max 1.2 \
  --padding 1.0 \
  --occupied-radius 1
```

这条命令会生成：

- `./nav2_map.yaml`
- `./nav2_map.pgm`

常用参数含义：

- `--resolution`
  2D 栅格分辨率，单位米/像素
- `--z-min` / `--z-max`
  参与投影的高度范围，通常用于保留地面附近或激光切片高度附近的点
- `--padding`
  在点云外侧补出的空白边界，单位米
- `--occupied-radius`
  对占据栅格做膨胀，单位像素

推荐起始参数：

```bash
ros2 run navigation pointcloud_to_nav2_map.py -- \
  --input ./fastlio_map.pcd \
  --output ./nav2_map \
  --resolution 0.05 \
  --z-min 0.0 \
  --z-max 1.2 \
  --padding 1.0 \
  --occupied-radius 1
```

调参建议：

- 室内常规建图
  `--resolution 0.05 --z-min 0.05 --z-max 1.2 --occupied-radius 1`
- 障碍物较多，希望地图更保守
  `--resolution 0.05 --z-min 0.05 --z-max 1.8 --occupied-radius 2`
- 大场景快速出图
  `--resolution 0.1 --z-min 0.05 --z-max 1.5 --occupied-radius 1`

现象与调整方向：

- 地面噪点太多
  增大 `--z-min`
- 障碍物缺失
  增大 `--z-max`
- 墙体断裂、边界过细
  减小 `--resolution` 或增大 `--occupied-radius`
- 地图障碍过厚
  减小 `--occupied-radius`
- 地图边缘过紧
  增大 `--padding`

### 方式 B：使用 `pcd2pgm` 节点生成并预览

`src/pcd2pgm` 是一个独立 ROS 2 包，适合下面这些场景：

- 原始点云噪点较多，希望先滤波再出图
- 需要在 RViz 中预览点云和栅格地图效果
- 希望通过参数文件反复调节高度阈值、离群点滤波和地图分辨率

其主要能力包括：

- Pass Through 滤波
- Radius Outlier 滤波
- 发布 OccupancyGrid 到 ROS 话题
- 配套 RViz 配置用于预览

使用步骤：

1. 修改 `pcd2pgm` 参数文件：

```text
src/pcd2pgm/config/pcd2pgm.yaml
```

至少需要确认这些参数：

- `pcd_file`
  输入的 `pcd` 文件路径，例如 `./fastlio_map.pcd` 的绝对路径
- `flag_pass_through`
  是否启用 Pass Through 高度滤波
- `map_resolution`
  2D 地图分辨率
- `thre_z_min` / `thre_z_max`
  高度过滤范围
- `thre_radius`
  Radius Outlier 滤波半径
- `thres_point_count`
  Radius Outlier 最小邻域点数

推荐起始参数：

```yaml
pcd2pgm:
  ros__parameters:
    pcd_file: /abs/path/to/fastlio_map.pcd
    odom_to_lidar_odom: [0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
    flag_pass_through: true
    map_resolution: 0.05
    map_topic_name: map
    thre_radius: 0.1
    thre_z_min: 0.1
    thre_z_max: 1.5
    thres_point_count: 10
```

调参建议：

- 室内常规建图
  `flag_pass_through: true`, `map_resolution: 0.05`, `thre_z_min: 0.1`, `thre_z_max: 1.2`, `thre_radius: 0.1`, `thres_point_count: 10`
- 障碍物较多，希望滤掉更多离群点
  保持 `map_resolution: 0.05`，适当增大 `thres_point_count` 到 `12~20`
- 大场景快速出图
  增大 `map_resolution` 到 `0.1`

现象与调整方向：

- 地面噪点太多
  打开 `flag_pass_through`，并增大 `thre_z_min`
- 高处障碍或墙体缺失
  增大 `thre_z_max`
- 孤立噪点较多
  增大 `thre_radius` 或 `thres_point_count`
- 有效障碍物被误删
  减小 `thres_point_count`，或适当减小 `thre_radius`
- 地图太粗、细节不够
  减小 `map_resolution`

2. 启动节点并在 RViz 中预览：

```bash
ros2 launch pcd2pgm pcd2pgm_launch.py
```

3. 确认 RViz 中地图效果正常后，保存为 Nav2 地图：

```bash
ros2 run nav2_map_server map_saver_cli \
  -f ./nav2_map \
  --free 0.25 \
  --occ 0.65 \
  --fmt pgm
```

这会生成：

- `./nav2_map.yaml`
- `./nav2_map.pgm`

其中：

- `--free`
  空闲栅格阈值
- `--occ`
  占据栅格阈值
- `--fmt`
  输出图片格式。这里显式指定为 `pgm`，避免使用默认值时的提示信息

两种方式如何选择：

- 只想快速把 `pcd/ply` 转成 Nav2 地图
  优先用 `ros2 run navigation pointcloud_to_nav2_map.py`
- 点云噪声较大，或者需要边调参数边看效果
  优先用 `pcd2pgm`

3. 将生成后的 2D 地图放到以下任一位置：

- `navigation/maps/`
- `navigation/maps/<robot_name>/`

4. 启动导航时通过 `nav2_map` 传入生成后的 `yaml`：

```bash
ros2 launch navigation navigation_stack.launch.py \
  robot_name:=mid360s_robot \
  fastlio_config_file:=mid360s.yaml \
  open3d_map:=/abs/path/to/fastlio_map.pcd \
  nav2_map:=/abs/path/to/nav2_map.yaml
```

如果 2D 地图已经放在 `navigation/maps/<robot_name>/` 下，也可以只传文件名：

```bash
ros2 launch navigation navigation_stack.launch.py \
  robot_name:=mid360s_robot \
  fastlio_config_file:=mid360s.yaml \
  open3d_map:=fastlio_map.pcd \
  nav2_map:=nav2_map.yaml
```
