# ARM64 导航构建与实车验证

在 x86_64 ROG 上，通过 QEMU 运行 Ubuntu 22.04 和 ROS 2 Humble 的 ARM64 容器。编译镜像包含 Livox-SDK2 v1.3.1、Jammy 的 Open3D 0.14.1 开发包、PCL 和 Nav2。

Jetson 实车已通过离线录包回归、实时建图、ICP 定位和 Nav2 自主导航验证。建图、导航和宿主机统一使用 ROS 网域 30 和 Fast DDS UDP 配置。底盘本地 RViz 操作、SSH 操作、结果目录及实车验收记录见 [Jetson 实车建图与导航](JETSON_USAGE.md)。

## 宿主机目录与 Docker 挂载

在仓库根目录执行 `cd services/navigation`。四个实车入口按脚本位置找到工作区。
实车建图和 ROG 离线输出默认共用 `ws_nav/result/`。建图按轮次保存，采点、选图和导航使用相同的目录结构：

```text
ws_nav/result/
├── jetson-test-时间/
│   ├── mapping/maps/      # moving.pcd、moving.pgm、moving.yaml、采点后的 routes.yaml
│   └── navigation/        # 多次导航、规划和任务日志
└── rog-offline-时间/       # 离线回放输出，输入录包用 --bag 单独指定
```

从 `services/navigation` 查看地图及点位，仅读取文件：

```bash
find ws_nav/result -type f -name moving.yaml
find ws_nav/result -type f -name routes.yaml
```

`ws_nav/result/` 已由本模块的 `.gitignore` 排除。Git 拉取只更新程序和文档。首次建图或回放会创建目录。
迁移数据时，先确认目标端没有同名轮次，再用 SCP 或 rsync 复制完整的 `jetson-test-时间` 目录，并比对文件数量及 SHA-256。
保留旧数据，直到选图、点位和纯规划验收完成。临时沿用仓库旁的旧数据时，在各终端执行 `export NAV_RESULTS_ROOT=../results`，恢复默认用 `unset NAV_RESULTS_ROOT`。
`NAV_OFFLINE_RESULTS_ROOT` 默认沿用 `NAV_RESULTS_ROOT`，可单独覆盖。

配置中的相对目录以仓库根目录为基准。`NAV_CONFIG` 文件名及命令行路径以启动终端的当前目录为基准。
`--routes` 的相对文件名以选中地图的 `mapping/maps` 为基准。不同启动入口应使用同一份数据配置。
移动仓库后请在新位置重新构建本机工作区，已生成的 colcon 和 CMake 缓存可能记住旧位置。已有运行镜像使用镜像内安装产物。
Docker 挂载源在运行时解析为宿主机完整路径。容器内的 `/maps`、`/results` 和 `/artifacts/install` 保持固定。
新导航记录的 `map_source` 相对各自的 `run-info.json`，`route_file` 相对该轮 `summary.json`。整轮搬迁时一并保留地图及点位文件。旧记录中的绝对路径仍按原位置校验，旧地图迁移后请重新启动导航生成新一轮记录。

## 用现有镜像编译

本机已有 `inspection-navigation-arm64:dev` 时，从仓库根目录运行以下命令。镜像和 QEMU 工具均使用本地缓存。

```bash
if [ ! -r /proc/sys/fs/binfmt_misc/qemu-aarch64 ]; then
  docker run --privileged --rm --network none --pull never --platform linux/amd64 \
    docker.m.daocloud.io/tonistiigi/binfmt@sha256:400a4873b838d1b89194d982c45e5fb3cda4593fbfd7e08a02e76b03b21166f0 \
    --install arm64
fi

docker run --rm --network none --pull never --platform linux/arm64 \
  inspection-navigation-arm64:dev dpkg --print-architecture

bash services/navigation/docker/arm64/build-workspace.sh
```

架构检查应输出 `arm64`。编译脚本以只读方式挂载源代码，并关闭容器网络。它编译 `livox_ros_driver2`、`fast_lio`、`open3d_loc`、`navigation` 和 `pcd2pgm`，随后检查 ELF 架构、动态库和 `ros2 launch … --show-args`。此轮关闭单元测试构建，启动检查只读取参数，无需连接雷达或底盘。

| 位置 | 内容 |
| --- | --- |
| `ws_nav/build/arm64/build/` | CMake 中间产物，用于增量构建 |
| `ws_nav/build/arm64/install/` | 五个套件的安装产物 |
| `ws_nav/build/arm64/log/run-*/` | 每次构建的终端输出、Colcon 日志和导航启动参数 |

以上路径相对于 `services/navigation`，由 Git 忽略。继续在容器中使用安装产物时，将 `ws_nav/build/arm64` 挂载到 `/artifacts`，并加载 `/artifacts/install/setup.bash`，与编译时路径保持一致。

[ARM64 CMake 设置](docker/arm64/resolve-libraries.cmake) 通过 `CMAKE_PROJECT_INCLUDE` 仅应用于此编译脚本。CMake 偶尔在模拟环境中漏掉已安装的库时，设置会检查对应的完整路径。`open3d_loc` 显式包含 FGR 头文件，以便使用 Jammy 的 Open3D 0.14.1。

## 用录包验证建图、定位和规划

可使用宿主机脚本自动创建时间命名的离线结果目录，并复用下述已有 ARM64 安装产物、依赖镜像和测试工具。示例在仓库根目录执行，录包路径替换为实际路径。

```bash
bash services/navigation/scripts/start_mapping.sh --offline --bag "./recordings/example/bag"
```

支持 `--mapping-rate`、`--localization-rate`、`--occupied-radius` 、`--nav2-map` 和 `--output-dir` 参数。默认分别以 0.35 倍和 0.30 倍回放，地图额外外扩格数为 0。输出包括地图、JSON 摘要、`run-info.json` 及 `console.log`，使用独立的网络和 DDS 环境。ROG 上若 ARM64 镜像无法执行，先按本页的 QEMU 检查步骤处理。

下面是用于理解参数和诊断问题的手动回归命令。

编译完成后，从仓库根目录运行下面的命令。把 `BAG_DIR` 换成含有 `metadata.yaml` 的 ROS 2 录包目录。示例使用关闭网络的 ARM64 容器，将录包和安装产物只读挂载，输出写入新建的宿主机目录。

```bash
NAV="$(pwd)/services/navigation"
BAG_DIR=$(realpath -e -- "./recordings/example/bag") || exit 1
RESULTS_DIR="$NAV/ws_nav/result"

mkdir -p "$RESULTS_DIR" &&
RUN_DIR=$(mktemp -d "$RESULTS_DIR/regression-XXXXXX") &&
mkdir -p "$RUN_DIR/fastlio-runtime/Log" &&
printf '回归输出目录 %s\n' "$RUN_DIR" &&
docker run --rm --init --pull never --platform linux/arm64 --network none \
  --user "$(id -u):$(id -g)" -e HOME=/tmp \
  -e ROS_DOMAIN_ID=79 -e ROS_LOCALHOST_ONLY=1 -e RMW_IMPLEMENTATION=rmw_fastrtps_cpp \
  -e PYTHONDONTWRITEBYTECODE=1 -e OMP_NUM_THREADS=2 -e OPENBLAS_NUM_THREADS=1 \
  --mount "type=bind,source=$NAV/ws_nav/build/arm64/install,target=/artifacts/install,readonly" \
  --mount "type=bind,source=$NAV/docker/arm64,target=/nav-tools,readonly" \
  --mount "type=bind,source=$BAG_DIR,target=/recording,readonly" \
  --mount "type=bind,source=$RUN_DIR,target=/results" \
  --mount "type=bind,source=$RUN_DIR/fastlio-runtime,target=/ros2_ws/src/FAST_LIO" \
  inspection-navigation-arm64:dev bash -ec '
    source /opt/ros/humble/setup.bash
    source /artifacts/install/setup.bash
    python3 /nav-tools/offline_test.py mapping --bag /recording --output-dir /results \
      --rate 0.35 --occupied-radius 0
    python3 /nav-tools/offline_test.py localization --bag /recording --output-dir /results \
      --rate 0.30
  '
```

`--occupied-radius` 的默认值是 `1`。示例传入 `0`，让 2D 投影保留原始占用格，由 Nav2 按自身配置计算代价地图。定位使用该轮的 `maps/stationary.pcd`，规划默认读取配套的 `maps/stationary.yaml`。如果要选择另一份已挂载的 2D 地图，在 `localization` 命令加入 `--nav2-map` 和对应的 YAML 路径。

结果在 `RUN_DIR`。用 `mapping-summary.json` 核对建图和 `occupied_radius_px`，用 `localization-summary.json` 核对 Open3D 配准、Nav2 节点和 `planning_only_success`。规划未返回有效路径时，脚本写入失败摘要并以非零状态退出。

## 打包 Jetson ARM64 运行镜像

完成 ARM64 编译后，在仓库根目录执行以下命令。构建复用本地依赖镜像和五个套件的安装产物，并将当前导航启动文件和雷达等待脚本打包到套件目录。容器入口会加载 Humble 和导航工作区的环境。

```bash
NAV="$(pwd)/services/navigation"
IMAGE=inspection-navigation-arm64:jetson

docker buildx build --platform linux/arm64 --load --network none --provenance=false \
  --build-context "navigation_install=$NAV/ws_nav/build/arm64/install" \
  --build-context "navigation_launch=$NAV/ws_nav/src/navigation/launch" \
  --build-context "navigation_runtime_scripts=$NAV/ws_nav/src/navigation/scripts" \
  --file "$NAV/docker/arm64/Dockerfile.runtime" \
  --tag "$IMAGE" "$NAV/docker/arm64"
```

默认命令启动 `navigation_stack.launch.py`。将同一场地的 `site.pcd`、`site.yaml` 和 YAML 引用的地图图像挂载至 `/maps`，保留 YAML 内的相对路径。启动参数 `publish_initial_pose:=false` 关闭旧展厅固定初始位姿的发布。实际接入底盘时，雷达网卡地址和 ROS DDS 环境使用该底盘的配置。实车手动运行时，建图和导航使用相同的宿主机 DDS 环境文件与 UDP 配置，参见 [实车运行步骤](JETSON_USAGE.md#运行环境与通信配置)。

```bash
docker image save "$IMAGE" | gzip -1 > inspection-navigation-arm64.tar.gz
# 在 Jetson 上导入归档
docker image load -i inspection-navigation-arm64.tar.gz
```

在 ROG 上可使用镜像内的 `/opt/inspection-navigation/offline_test.py` 进行回归测试。沿用上一节的录包、结果目录、用户和 ROS 环境设置，挂载 `/recording` 和 `/results`，脚本路径改为镜像内的路径。安装产物和测试脚本已封装在镜像内。

## 重建依赖镜像

已经有 `ros2-humble-test-arm64:dev` 时可直接下载 SDK 源码并构建依赖镜像。缺少基础镜像时，先用仓库中的 [Humble Dockerfile](Dockerfile) 构建。在仓库根目录执行下列命令。

```bash
docker buildx build --platform linux/arm64 --load \
  -t ros2-humble-test-arm64:dev - < services/navigation/Dockerfile
```

下载 SDK，使用其所在目录作为镜像构建上下文。[依赖 Dockerfile](docker/arm64/Dockerfile) 校验源码归档的 SHA-256，编译并安装 ARM64 共享库。

```bash
sdk_dir=$(mktemp -d)
curl --fail --location --retry 1 --retry-all-errors --connect-timeout 10 --max-time 60 \
  -o "$sdk_dir/Livox-SDK2-1.3.1.tar.gz" \
  https://codeload.github.com/Livox-SDK/Livox-SDK2/tar.gz/refs/tags/v1.3.1 &&
docker buildx build --platform linux/arm64 --load \
  --file services/navigation/docker/arm64/Dockerfile \
  --tag inspection-navigation-arm64:dev "$sdk_dir"
```
