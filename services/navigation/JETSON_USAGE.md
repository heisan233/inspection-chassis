# Jetson 实车建图与导航

本说明适用于深圳巡检底盘的 Jetson AGX Orin（ARM64）与 ROS 2 Humble。建图和导航分别使用同一个运行镜像创建容器，雷达、FAST-LIO、Open3D 定位和 Nav2 在容器内运行，底盘驱动与 RViz 在宿主机运行。命令可在底盘桌面终端或通过 SSH 执行，RViz 在底盘桌面启动。

## 运行环境与通信配置

已验证镜像为 `inspection-navigation-arm64:jetson-70c3835`。镜像构建与导入方式见 [ARM64 导航构建说明](README.md)。

当前底盘的 EtherCAT 和电机驱动在开机时启动。`ethercat-init.service` 会拉起 `ethercat.service`，`ros2-tc-motor.service` 加载 DDS 环境文件。旧的 `nav-core.service` 已停用开机自启动，新建图与导航容器均手动启动。可以在宿主机检查：

```bash
systemctl is-active ethercat.service ethercat-init.service ros2-tc-motor.service
systemctl is-enabled nav-core.service
systemctl is-active nav-core.service
docker image ls inspection-navigation-arm64
```

预期前三个硬件服务为 `active`，旧导航服务为 `disabled`、`inactive`。启动建图或导航前，确认当前只运行一套雷达和 FAST-LIO，且底盘控制由当前操作者负责。

建图容器、导航容器、宿主机驱动及 RViz 统一使用 `/etc/ros/fastdds/ros2_fastdds.env`：

```bash
ROS_DOMAIN_ID=30
ROS_LOCALHOST_ONLY=0
RMW_IMPLEMENTATION=rmw_fastrtps_cpp
FASTRTPS_DEFAULT_PROFILES_FILE=/etc/ros/fastdds/fastdds_udp_only.xml
SKIP_DEFAULT_XML=1
```

对应参考文件位于 [deploy/fastdds](../../deploy/fastdds)。启动脚本读取宿主机已部署的配置。Docker 的 `--network host` 共享宿主机网络，`--ipc private` 保留独立的 IPC 空间。Fast DDS 配置只使用 UDPv4 传输，容器通过同一 ROS 网域直接与宿主机通信。Nav2 发布的 `/cmd_vel` 为 `geometry_msgs/msg/Twist`，由宿主机的底盘控制链路接收。不同底盘独立运行时应分配不同的 Domain ID。

以下宿主机命令显式加载环境，便于在不同终端复现。

## 便捷操作入口

宿主机日常操作使用 [scripts/start_mapping.sh](scripts/start_mapping.sh) 和 [scripts/start_navigation.sh](scripts/start_navigation.sh)。巡检使用 [采点](scripts/start_waypoint_recording.sh) 和 [多点导航](scripts/start_waypoint_navigation.sh) 入口。独立功能脚本集中在 [scripts/functions/](scripts/functions/)，由便捷入口调用，也可以用于单独排查问题。脚本使用已验证的 ARM64 镜像、原导航配置和宿主机 DDS。每个新的宿主机终端从仓库根目录执行以下命令，后续示例均以导航目录为基准。

```bash
cd services/navigation
```

从 `services/navigation` 执行时，实车和离线结果默认写入 `ws_nav/result/`。建图轮次和离线回放分别以 `jetson-test-`、`rog-offline-` 开头。
若结果目录另有安排，先在每个终端导出同一变量。例如，临时使用迁移前的目录可执行 `export NAV_RESULTS_ROOT=../results`。配置中的相对目录以仓库根目录为基准，命令行路径相对于当前目录。
下方手工 Docker 示例用 `realpath` 将相对路径转成挂载所需的宿主机完整路径。

### 建图

```bash
bash scripts/start_mapping.sh
```

默认流程：

1. 在 `ws_nav/result` 下创建 UTC 时间命名的结果目录，启动建图容器、雷达和 FAST-LIO。
2. 等待 `/odom_lio` 数据就绪。本机有图形会话时自动启动建图 RViz，SSH 无图形会话时自动跳过。录包默认关闭。
3. 在当前终端自动启动键盘控制（初始线速度 0.10 m/s、角速度 0.20 rad/s）。确认现场安全后由操作员手动按键控制底盘。
4. 按 `Ctrl+C` 退出键盘控制并停稳。脚本自动停止本轮录包（若已启用）、保存 PCD 并转换 PGM/YAML，最后正常结束建图容器及该轮 RViz。
5. 输出本轮结果总目录，后续导航可直接选择该目录。

如需录包并指定结果父目录：

```bash
bash scripts/start_mapping.sh --record --output-dir ws_nav/result
```

也可以调整地图转档和控制参数：

```bash
bash scripts/start_mapping.sh --record --resolution 0.05 \
  --z-min -1.2 --z-max -0.08 --padding 1.0 --occupied-radius 0 \
  --speed 0.10 --turn 0.20
```

常用选项：

| 选项 | 功能 |
| --- | --- |
| `--record` / `--no-record` | 是否录包 |
| `--output-dir <目录>` | 结果父目录，每轮自动建立时间子目录 |
| `--rviz` / `--no-rviz` | 显式开启或关闭 RViz |
| `--auto-save` / `--no-auto-save` | 键盘退出后是否自动存图和结束容器 |
| `--resolution`、`--z-min`、`--z-max`、`--padding`、`--occupied-radius` | 二维地图转换参数 |
| `--speed`、`--turn` | 键盘初始线速度和角速度 |
| `--no-teleop` | 仅启动建图，手动执行存图及结束（适用于原地建图） |

选择 `--no-auto-save` 时，键盘退出后停止录包，保留建图容器供手动操作。选择 `--no-teleop` 时，建图程序及可选 RViz、录包保持运行。在确认底盘停稳后，可通过同一个主入口进行单独操作：

```bash
# 手动存图（必要时可以传入转档参数）
bash scripts/start_mapping.sh --save
# 仅重新转换已有 PCD
bash scripts/start_mapping.sh --save --convert-only --occupied-radius 0
# 本地桌面重新打开当前建图的 RViz
bash scripts/start_mapping.sh --rviz-only
# 正常终止录包、建图容器及该轮 RViz
bash scripts/start_mapping.sh --stop
```

如果自动存图或转换失败，建图容器及中间结果会保留，检查日志后可使用 `--save` 或 `--save --convert-only` 重试。手动停止前先退出键盘控制。

### 导航

使用建图结束时打印的实际结果目录：

```bash
bash scripts/start_navigation.sh ws_nav/result/jetson-test-YYYYMMDD-HHMMSSZ
```

导航入口启动后台导航容器，检查成套地图，通过 `/lifecycle_manager_navigation/is_active` 确认全部受管理的 Nav2 节点已激活，再读取 ICP 定位信心。总等待时间默认 180 秒，单次生命周期服务和定位信心查询分别最多等待 30 秒和 15 秒，可在 `scripts/functions/config.env` 调整；每次查询结果及退出码分别写入 `navigation-ready.log` 和 `localization-ready.log`。底盘本地桌面自动启动导航 RViz，SSH 无图形会话时自动跳过。操作员从 RViz 或 ROS 2 Action 发布导航目标。

也可以选择已有地图目录和具体文件名：

```bash
bash scripts/start_navigation.sh --map-dir ws_nav/result/jetson-test-YYYYMMDD-HHMMSSZ/mapping/maps \
  --pcd moving.pcd --yaml moving.yaml
```

地图目录会只读挂载到容器。保留 YAML 到配套图像的相对路径。导航使用原有 `mid360s_robot/nav2_params.yaml` 和默认行为树。若不需要 RViz，可加 `--no-rviz`，`--rviz` 则显式启动图形界面。还可通过 `--no-wait` 选择自行检查导航就绪状态。

```bash
# 本地桌面重新打开正在运行的导航对应的 RViz
bash scripts/start_navigation.sh --rviz-only
# 结束导航和本轮 RViz
bash scripts/start_navigation.sh --stop
```

导航容器在后台持续运行，关闭 RViz 后仍可接收 ROS 2 Action 请求。结束导航前确认任务已取消或完成、底盘停稳，再执行 `--stop`。

### 配置与结果管理

默认配置位于 `scripts/functions/config.env`，包括镜像、结果根目录、CPU/内存、地图库转换参数、键盘速度、自动录包与保存选项。ROS DDS 仍直接读取 `/etc/ros/fastdds/ros2_fastdds.env`。支持同名环境变量或 `NAV_CONFIG` 指定的 Bash 配置文件覆盖默认设置，命令行显式选项可覆盖对应的默认值。

建图及导航结果使用同一个总目录，每次导航独立保存至时间子目录，无需在多个终端间传递 Bash 的 `RUN` 变量。

```text
jetson-test-YYYYMMDD-HHMMSSZ/
├── run-info.json
├── mapping/
│   ├── maps/
│   │   ├── moving.pcd
│   │   ├── moving.pgm
│   │   ├── moving.yaml
│   │   └── archive/       # 再次保存地图时出现
│   ├── bag/               # 可选录包
│   ├── config/
│   ├── map-summary.json
│   ├── stop-summary.json
│   └── logs/
└── navigation/
    ├── nav-YYYYMMDD-HHMMSSZ/
    │   ├── run-info.json
    │   ├── config/
    │   ├── stop-summary.json
    │   └── logs/
    └── nav-YYYYMMDD-HHMMSSZ/ # 再次导航时创建
```

建图使用原有 `navigation mapping.launch.py`，同时启动 Livox 和 FAST-LIO，关闭容器内 RViz 及静态 map -> odom 发布。合并日志为 `mapping/logs/mapping-stack.log`，录包及 RViz 日志也存放在对应的 logs 目录。存图时先在 `mapping/maps/.pending/` 写入中间结果，三份地图均可用后发布到 `mapping/maps/`；原有地图在再次保存时会归档。

便捷入口只管理由新脚本带有自身标记启动的容器。首次切换前，按原手动流程结束此前已启动的同名建图和导航容器。同一时刻保持一套雷达及导航进程。以下保留原手动操作步骤，便于诊断及学习。

## 一、建图

使用 1 个建图容器和 5 个终端。通过 SSH 操作时可跳过终端 4 的 RViz，其他步骤相同。

| 终端 | 运行位置 | 功能 |
| --- | --- | --- |
| 1 | 宿主机创建容器，进入容器 | 启动 Livox 雷达驱动 |
| 2 | 容器 | 启动 FAST-LIO |
| 3 | 容器 | 可选录包、保存 PCD、转换二维地图 |
| 4 | 宿主机桌面 | RViz 查看点云与轨迹 |
| 5 | 宿主机 | 键盘控制底盘 |

### 终端 1：创建容器并启动雷达

在宿主机执行。`RUN` 按 UTC 时间生成，每轮结果独立存储。记下输出路径，导航时继续使用。

```bash
NAV="$PWD"
RESULTS=$(realpath -m -- "ws_nav/result")
RUN="$RESULTS/jetson-test-$(date -u +%Y%m%d-%H%M%SZ)"

mkdir -p "$RUN/mapping"/{maps,logs,config}
echo "$RUN"

docker run --rm --init -it --pull never --platform linux/arm64 \
  --name inspection-navigation-mapping \
  --runtime runc --network host --ipc private \
  --cpus 3 --memory 5g \
  --user "$(id -u):$(id -g)" -e HOME=/tmp \
  --env-file /etc/ros/fastdds/ros2_fastdds.env \
  --mount "type=bind,source=/etc/ros/fastdds,target=/etc/ros/fastdds,readonly" \
  --mount "type=bind,source=$RUN/mapping,target=/results" \
  inspection-navigation-arm64:jetson-70c3835 bash
```

进入容器后启动雷达：

```bash
ros2 launch livox_ros_driver2 msg_MID360s_launch.py \
  2>&1 | tee /results/logs/livox-driver.log
```

### 终端 2：启动 FAST-LIO

```bash
docker exec -it inspection-navigation-mapping bash
```

在容器内执行：

```bash
source /opt/ros/humble/setup.bash
source /artifacts/install/setup.bash

ros2 launch fast_lio mapping.launch.py \
  config_file:=mid360s.yaml \
  use_sim_time:=false \
  rviz:=false \
  ros_log_dir:=/results/logs/ros-mapping \
  map_file_path:=/results/maps/moving.pcd \
  2>&1 | tee /results/logs/fast-lio.log
```

### 终端 3：可选录包及后续保存地图

```bash
docker exec -it inspection-navigation-mapping bash
```

在容器内执行：

```bash
source /opt/ros/humble/setup.bash
source /artifacts/install/setup.bash

ros2 bag record --storage sqlite3 -o /results/bag \
  /livox/lidar /livox/imu
```

需要录包时，在移动前启动。若只需保存地图，可以跳过录包指令，保留终端用于存图。每轮使用新的 `RUN`，避免录包目录重名。

### 终端 4：启动建图 RViz

在 Jetson 桌面终端执行：

```bash
NAV="$PWD"

source /opt/ros/humble/setup.bash
set -a
source /etc/ros/fastdds/ros2_fastdds.env
set +a

rviz2 -d "$NAV/ws_nav/src/FAST_LIO/rviz/fastlio.rviz"
```

`Fixed Frame` 为 `odom`，`Registered Odom Cloud` 对应 `/cloud_registered_odom`，`Local Map Cloud` 对应 `/cloud_map`。这两个点云显示项已采用 `AxisColor`、Z 轴、`Use Fixed Frame=true` 和自动计算数值范围，按高度显示不同颜色。可通过左侧 Displays 面板调整，`File` → `Save Config` 保存设置。

### 终端 5：手动控制底盘建图

在宿主机终端执行。确认现场通行空间、急停可用且其他控制源空闲后，再进行移动。

```bash
source /opt/ros/humble/setup.bash
set -a
source /etc/ros/fastdds/ros2_fastdds.env
set +a

ros2 run teleop_twist_keyboard teleop_twist_keyboard \
  --ros-args -p speed:=0.10 -p turn:=0.20
```

初始线速度为 0.10 m/s，角速度为 0.20 rad/s。用键盘控制底盘走过需要建图的区域，结束后停止底盘并退出键盘控制。

### 保存和转换地图

底盘停稳后，在终端 3 按 `Ctrl+C` 结束录包，再调用存图服务。此时保持终端 1 的雷达和终端 2 的 FAST-LIO 正常运行。

```bash
ros2 service call /map_save std_srvs/srv/Trigger '{}'
```

确认 `success=True` 后，将本轮 PCD 转换为 Nav2 使用的二维地图：

```bash
ros2 run navigation pointcloud_to_nav2_map.py \
  --input /results/maps/moving.pcd \
  --output /results/maps/moving \
  --resolution 0.05 \
  --z-min -1.2 \
  --z-max -0.08 \
  --padding 1.0 \
  --occupied-radius 0

ls -lh /results/maps/
```

`--resolution` 是每格的实际尺寸（米），`--z-min` 与 `--z-max` 是用于投影的高度区间，`--occupied-radius` 是转换时障碍点额外扩张的像素数。本轮使用 `0`，由 Nav2 代价地图配置处理障碍物膨胀。投影高度区间应根据实际设备坐标和场地障碍物确认。检查 `moving.pcd`、`moving.pgm`、`moving.yaml` 均已生成，并在使用导航前核对地图的可通行区域。

结束建图顺序：终端 5 停车并退出键盘控制，终端 3 保存和转换地图后退出容器终端，终端 4 关闭 RViz，终端 2 停止 FAST-LIO 并退出容器终端，终端 1 停止雷达后 `exit`。容器采用 `--rm`，宿主机挂载目录中的输出会继续保留。

## 二、导航

建图结束后，使用 1 个导航容器。桌面操作需要 3 个终端，另有一个可选速度监测终端。

| 终端 | 运行位置 | 功能 |
| --- | --- | --- |
| 1 | 宿主机创建容器，进入容器 | 启动完整导航链路 |
| 2 | 容器 | 检查定位、TF、Nav2 状态，或通过 SSH 发送目标 |
| 3 | 宿主机桌面 | RViz 查看地图并发布目标 |
| 4（可选） | 宿主机 | 监听 `/cmd_vel` |

### 终端 1：创建导航容器

选择建图时保存的同一个 `RUN`，将下方示例中的时间替换为实际目录。若继续使用建图阶段终端 1 的宿主机 Bash，可直接保留之前的 `RUN` 变量。

```bash
NAV="$PWD"
RESULTS=$(realpath -m -- "ws_nav/result")
RUN="$RESULTS/jetson-test-YYYYMMDD-HHMMSSZ"

ls -lh "$RUN/mapping/maps/"
mkdir -p "$RUN/navigation"/{config,logs}

docker run --rm --init -it --pull never --platform linux/arm64 \
  --name inspection-navigation-nav \
  --runtime runc --network host --ipc private \
  --cpus 3 --memory 5g \
  --user "$(id -u):$(id -g)" -e HOME=/tmp \
  --env-file /etc/ros/fastdds/ros2_fastdds.env \
  --mount "type=bind,source=/etc/ros/fastdds,target=/etc/ros/fastdds,readonly" \
  --mount "type=bind,source=$RUN/mapping/maps,target=/maps,readonly" \
  --mount "type=bind,source=$RUN/navigation,target=/results" \
  inspection-navigation-arm64:jetson-70c3835 bash
```

在容器内启动完整导航链路。使用原 `mid360s_robot/nav2_params.yaml` 及其默认行为树配置，关闭旧场地固定初始位姿发布，使用当前 PCD 进行 Open3D ICP 定位并加载配套的二维地图。

```bash
ros2 launch navigation navigation_stack.launch.py \
  params_file:=/artifacts/install/navigation/share/navigation/config/robots/mid360s_robot/nav2_params.yaml \
  publish_initial_pose:=false \
  open3d_map:=/maps/moving.pcd \
  nav2_map:=/maps/moving.yaml \
  ros_log_dir:=/results/logs/ros-navigation \
  2>&1 | tee /results/logs/navigation-stack.log
```

`navigation_stack.launch.py` 会启动 Livox 驱动、FAST-LIO、Open3D 定位和 Nav2。等待定位及 TF 就绪后再启动 Nav2。启动过程可在终端 1 观察。

### 终端 2：确认定位和 Nav2 状态

```bash
docker exec -it inspection-navigation-nav bash
```

在容器内执行：

```bash
source /opt/ros/humble/setup.bash
source /artifacts/install/setup.bash

ros2 topic echo /localization_3d_confidence --once
ros2 lifecycle get --no-daemon --spin-time 5
ros2 run tf2_ros tf2_echo map base_link
```

确认 ICP 初始化成功、各导航生命周期节点处于 `active`，以及 `map` 到 `base_link` 的 TF 持续更新并与实际位置、朝向一致。完成 TF 检查后按 `Ctrl+C`。

原导航配置的 RPP 巡航目标线速度为 0.18 m/s，距离目标 0.5 m 内的末端精修线速度上限为 0.05 m/s，末端角速度上限为 0.15 rad/s。行为恢复时还可能执行旋转或倒车，测试时需保留对应空间。

### 终端 3：启动导航 RViz 并发布目标

在 Jetson 桌面终端执行：

```bash
NAV="$PWD"

source /opt/ros/humble/setup.bash
set -a
source /etc/ros/fastdds/ros2_fastdds.env
set +a

rviz2 -d "$NAV/ws_nav/src/navigation/rviz/navigation.rviz"
```

`Fixed Frame` 为 `map`。确认二维地图、点云、底盘位姿及代价地图显示正常。工具栏的 `+` 可添加 `nav2_rviz_plugins/GoalTool`，使用 `Nav2 Goal` 在地图内选择可通行目标点，拖动设置目标朝向。首次可选择底盘前方约 1 m 的短距离目标。确认现场安全、键盘控制已退出后再松开鼠标发送目标。`Navigation 2` 面板可查看任务状态及取消由其发起的任务。

原 RViz 配置中的 `2D Goal Pose` 也可通过 `/goal_pose` 发布导航目标。导航日志出现 `Goal succeeded` 表示目标完成。路径显示使用 `/plan` 和 `/local_plan`。

### SSH 操作：通过命令行发送目标（可选）

无图形界面时，在终端 2 使用 Nav2 Action。以下变量仅为坐标格式示例，执行前根据当前 `map` 坐标、底盘朝向和现场可通行区域设置实际目标。

```bash
GOAL_X=0.53
GOAL_Y=0.0
GOAL_QZ=0.0
GOAL_QW=1.0
POSE="{header: {frame_id: map}, pose: {position: {x: $GOAL_X, y: $GOAL_Y}, orientation: {z: $GOAL_QZ, w: $GOAL_QW}}}"

ros2 action send_goal /compute_path_to_pose \
  nav2_msgs/action/ComputePathToPose \
  "{goal: $POSE, planner_id: GridBased, use_start: false}"
```

上述请求只计算路径。确认 `SUCCEEDED` 且路径有效、现场安全后，再发起正式导航：

```bash
ros2 action send_goal /navigate_to_pose \
  nav2_msgs/action/NavigateToPose \
  "{pose: $POSE}" --feedback
```

### 终端 4：监听速度指令（可选）

在宿主机执行：

```bash
source /opt/ros/humble/setup.bash
set -a
source /etc/ros/fastdds/ros2_fastdds.env
set +a

ros2 topic echo /cmd_vel
```

导航结束后确认底盘停稳，再关闭 RViz、状态与速度监测终端，最后在终端 1 按 `Ctrl+C` 停止导航程序，`exit` 退出容器。如果尚有导航任务，应先取消任务并确认底盘停止。紧急情况下使用现场实体急停。

## 三、结果目录

脚本默认将车端结果存放在 `ws_nav/result/jetson-test-YYYYMMDD-HHMMSSZ/`：

```text
jetson-test-YYYYMMDD-HHMMSSZ/
├── mapping/
│   ├── maps/
│   │   ├── moving.pcd
│   │   ├── moving.pgm
│   │   └── moving.yaml
│   ├── bag/                 # 可选的 ROS 2 录包
│   ├── config/
│   └── logs/
│       ├── livox-driver.log
│       ├── fast-lio.log
│       └── ros-mapping/
└── navigation/
    ├── config/
    └── logs/
        ├── navigation-stack.log
        └── ros-navigation/
```

地图和日志存放在宿主机，每轮结果由同一目录管理。导航将 `mapping/maps` 只读挂载到 `/maps`，避免覆盖建图成果。切换场地时选择对应的 PCD 和配套 PGM/YAML。录包、场地地图与运行日志保留在设备的数据目录，Git 管理源代码、配置与文档。

## 四、实车验收记录

以下只记录当时的轮次目录名，历史数据仍在原结果根目录，切换代码不会搬移数据。

2026-12-23（UTC 目录时间），使用 Git `70c3835` 对应的 `inspection-navigation-arm64:jetson-70c3835`，通过 Jetson 本地终端及 RViz 完成同一网域的建图、ICP 定位、Nav2 导航验证。结果目录：

```text
jetson-test-20261223-024519Z/
```

- 三份地图文件已保存，PCD 约 8.5 MiB，PGM 约 591 KiB。
- Open3D ICP 两次初始化后成功，最终 fitness 为 0.997。
- `navigation-stack.log` 中记录 Nav2 各受管理节点激活，并有三次 `Goal succeeded`。
- 底盘本地 RViz 能够接收点云与 TF、查看地图并发布导航目标。建图 RViz 已保存 Z 轴高度着色配置。
- 此前通过 SSH 的同网域直接导航也已由操作者验证通过。SSH 与本地终端采用相同的 DDS 设置。
