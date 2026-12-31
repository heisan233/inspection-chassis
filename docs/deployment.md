# 部署检查和回退

本文适用于巡检机器人 Jetson AGX Orin（ARM64、JetPack 6.2.1、Ubuntu 22.04、ROS 2 Humble）。机器人上的项目根目录为 `/mnt/nvme2t/inspection_chassis`。各项配置的位置见[完整目录与文件说明](project_structure.md)。

整合版请按[地图巡检部署](navigation-manager.md)启动 bridge，使用整合仓库的 `./scripts/mode.sh` 切换模式。下文原部署的基础 Compose 启动命令会覆盖 manager 和 control 的整合设置，原场地的授权和任务示例仅供旧部署参考。

## 配置新机器人

1. 用 .env.example 在仓库根目录创建私有 .env，限制读取权限。每台机器设置 ROBOT_ID、SITE_ID、ROS_DOMAIN_ID、PTZ_DEVICE、DATA_ROOT（绝对路径）、CAMERA_PASSWORD 和可选 WECHAT_WEBHOOK_URL。不要提交 .env，不要对外分享包含密钥的 Compose 完整渲染输出。
2. 新设备从 config/robots/robot_001 复制一份独立目录，目录名与 ROBOT_ID 对应；核对 IP、通道、串口参数、关节名、行程。保留旧程序两个不同的取值：回零 home=0.005，导航前 travel=-0.005。未确认机械定义前禁止启用运动。
3. 新现场在 config/sites 下维护 routes.yaml、camera.yaml、thresholds.yaml。路线中的名称要与相机预置点逐一匹配，地图与定位参数由导航方确认。不同机器共用同一现场配置时不必复制源码。ROS_DOMAIN_ID 必须与宿主机驱动、导航一致，不同机器避免使用相同域。
4. 现场已有导航时保持 `navigation` 配置关闭。需要使用原 ARM64 镜像时，按[导航容器](#导航容器)选择地图，仅启动该服务。
5. 在目标 Jetson 检查 Docker 自启、Compose 插件、NVIDIA 运行时、ROS 2 Humble、Fast DDS、串口与 /dev/snd。在目标 Jetson 上构建 ARM64 镜像。检查音频输出和网络；若暂不使用语音，可只启动 vision、control、manager。

## 导航容器

整机部署时导航服务默认关闭。Jetson 沿用本机已有的 `inspection-navigation-arm64:jetson-70c3835`，无须重新构建。已有私有 `.env` 若仍指定 `NAV_IMAGE=inspection-navigation:local`，部署前核对并更新该值。不要将 `navigation` 加入常驻的 `COMPOSE_PROFILES`。

从仓库根目录选择一个建图结果总目录。将示例目录名替换为实际轮次。根目录 Compose 以仓库为相对路径基准，只有导航服务会挂载地图。下面的命令检查地图及容器占用情况，创建本轮输出目录并验证配置，**不会启动容器**。

```bash
(
  source services/navigation/scripts/functions/common.sh
  export NAV_RUN_DIR=./services/navigation/ws_nav/result/jetson-test-YYYYMMDD-HHMMSSZ
  validate_maps "$NAV_RUN_DIR/mapping/maps" moving.pcd moving.yaml
  check_no_live_container
  export NAV_USER="$(id -u):$(id -g)"
  NAV_OUTPUT_DIR="$(new_timestamp_dir "$NAV_RUN_DIR/navigation" nav)"
  export NAV_OUTPUT_DIR
  docker compose --profile navigation config -q
  printf '本轮输出目录：%s\n' "$NAV_OUTPUT_DIR"
)
```

- `NAV_RUN_DIR/mapping/maps/` 只读挂到 `/maps`，需要 `moving.pcd`、`moving.yaml` 及其引用的 `moving.pgm`。每次创建新的 `NAV_OUTPUT_DIR` 挂到 `/results`，ROS 日志位于 `logs/ros-navigation/`。两处目录必须已存在。标准输出可用 `docker compose --profile navigation logs navigation` 查看。检查配置不会验证物理雷达或定位状态。
- 正式启动前确认底盘停稳、无巡检任务、外部导航和独立建图/导航容器均已退出，核对当前网域与现场控制权。仅在维护窗口内，在上面子 Shell 的配置检查命令之后加入 `docker compose --profile navigation up -d --no-deps --no-build --pull never navigation`。不指定服务名可能同时启动其他服务。确认无任务且底盘停稳后，在相同项目目录执行 `docker compose --profile navigation stop navigation` 和 `docker compose --profile navigation rm -f navigation`，保留宿主机输出。独立脚本和 Compose 共用默认导航容器名，须用各自的方式停止并移除容器。
- 默认 manager 保留原场地的路线入口。启用[地图巡检覆盖配置](navigation-manager.md)后，manager 读取本轮地图旁的 routes.yaml，并通过宿主机服务按任务启停导航。两种入口分别部署。地图巡检模式下只允许显式选图，保持独立导航和 Compose 导航服务空闲。

## USB 扬声器

根目录 `.env` 中的 `AUDIO_DEVICE=` 留空时由播放器自动选择输出设备。接入 USB 扬声器后，在机器人上用临时容器列出当前可用的设备。此命令不播放声音。

```bash
cd /mnt/nvme2t/inspection_chassis
docker compose run --rm --no-deps --entrypoint mpv voice --audio-device=help
```

找到扬声器对应的 `alsa/plughw:` 条目，将引号内的完整设备名填入 `.env`。例如 `AUDIO_DEVICE=alsa/plughw:CARD=USB,DEV=0`，其中 `USB` 和 `0` 以实际输出为准。使用支持该配置的镜像后，修改设备或重新插拔声卡时，在无播报任务时仅重建语音容器，无需重建镜像。

```bash
docker compose up -d --no-build --no-deps --force-recreate voice
docker compose logs --tail 20 voice
```

启动日志显示配置的设备名。清空 `AUDIO_DEVICE` 后再次执行上述命令即可恢复自动选择。

## 分阶段切换（仅在批准的实车维护窗口执行）

- 新版统一使用 YOLO。切换前，请从所有调用 8091 或 8092 的客户端请求中删除 `detect_mode` 字段，保留空值也会导致请求被拒绝。新版主程序、控制服务与视觉服务应配套切换。旧版桌面巡检程序仅与旧版控制服务配套回退。请求示例见[整机接口](architecture.md#8091-与-8092)。
- 确认无巡检任务，记录当前 Git 版本、旧启动项、镜像、配置、数据路径及其备份。不要直接覆盖在线挂载的代码；先在独立目录准备候选版本。确认旧程序可恢复。
- 在候选目录执行 `docker compose --profile navigation config -q` 和 `docker compose build manager control vision voice`。每次更新均保留可回退的旧镜像标签。不要在活动旧容器仍依赖同名标签时覆盖唯一可回退版本。
- 正式切换前关闭旧桌面任务、旧 systemd 巡检服务和独立视觉 Compose 项目，防止争用 8091、8092、串口和容器名。检查旧服务的自动启动策略。宿主机底层驱动保持原有管理方式。历史数据不随新目录自动迁移。
- 保持 ENABLE_MOTION=false，从根目录执行 `docker compose up -d --no-build`。检查 `./scripts/check.sh`、`docker compose logs --tail 100`。此时健康检查不执行物理自检。manager 的健康检查表示本地指令通道可用；导航和反馈链路在接收任务后再检查。
- 如需桌面入口，由机器人桌面用户执行 `./scripts/install.sh`，只新增启动、停止、状态三个快捷方式。确保该用户有权限运行 Docker Compose。服务安装后依赖 Docker 的 unless-stopped 恢复；手动 down 后需重新 up。
- 在现场人员确认运动区域、机械参数、定位、导航、硬件急停及驱动状态后才将 ENABLE_MOTION 改为 true，执行 `docker compose up -d --no-build manager control` 使环境生效。变更配置文件后也应在无任务时重新启动相关服务。
- 验收单点、整圈、暂停/继续、取消、断连、重启不自动移动、日志和读数文件。实车通过之前保留旧程序、软链接及独立部署配置。

## 调试工具部署与验收

整机部署完成后，在机器人上构建三个独立工具镜像。构建不会启动工具。日常使用直接查看[现场调试工具](tools.md)。

```bash
cd /mnt/nvme2t/inspection_chassis
docker compose --profile tools config -q
docker compose --profile tools build robot-dashboard point-collector camera-tools
./scripts/mode.sh status
```

- **模式切换**需要 `flock`、支持 `up --wait` 的 Compose 插件和可写的 `deploy/mode/`。升级时同步更新 manager、control、编排文件和模式脚本。不要把 `tools` 加入常驻的 `COMPOSE_PROFILES`。
- **设备配置**取自 `config/robots/<ROBOT_ID>/hardware.yaml`。状态网页和控制服务共用 `PTZ_DEVICE`，默认将 `/dev/ttyTHS1` 映射到 `/dev/ptz`。相机工具从私有 `.env` 读取 `CAMERA_PASSWORD`，预览使用 RTSP 554 端口和 `/stream` 路径，调焦使用 ISAPI。
- **网页访问**默认绑定 `TOOLS_BIND=127.0.0.1`。8000 和 8001 均无独立账号认证，请保持本机访问。如确需在受控维护网络开放，修改绑定地址后重新创建对应工具容器。状态接口为 `/robot/status` 和 `/battery/status`。
- **验收**先保持 `ENABLE_MOTION=false`，核对进入调试后 manager 和 control 停止、状态页只读、采点及抓拍独立保存，再[恢复巡检](tools.md#恢复巡检)。现场启用运动后，状态网页也会开放手动控制。确认运行中及暂停中的任务均拒绝切换。
- **数据保留**由现场人员管理。历史采点文件不会自动导入，调试照片和采点草稿不参与巡检数据的自动清理。

## 模式切换排查

先执行 `./scripts/mode.sh status`，同时查看允许的模式和实际容器状态。切换中断时，先确认任务已结束且设备停稳。软件停止命令不能替代现场急停。

| 现象 | 处理 |
| --- | --- |
| 无法进入调试 | 核对 manager 是否运行。任务仍在执行或暂停时，等待结束或主动取消，确认 `IDLE` 且 `active` 为空。 |
| 提示仍有工具持锁 | 退出所有采点和调焦终端，再执行 `./scripts/mode.sh inspection`。不要手动删除 `deploy/mode/debug`。 |
| 状态页启动失败 | 检查 8001 端口、串口映射和旧版服务占用，查看 `docker compose --profile tools logs --tail 100 robot-dashboard`。 |
| 切回巡检时提示 bridge 不可用或目录不匹配 | 核对项目目录、地图盘和套接字路径。在无活动任务时用同一组环境变量重启 bridge，然后重试。 |
| 提示已在运行的 manager 版本或权限不符 | 检查任务状态，在维护窗口按[整合部署流程](navigation-manager.md#三核对部署)更新挂载与权限。 |
| 恢复时健康检查失败 | 查看 `docker compose logs --tail 100 control manager vision`，核对串口、相机网络与视觉服务。排除故障后重试并检查实际状态。 |

## 操作

部署完成后，在项目根目录执行 `./scripts/mode.sh status` 确认模式、容器和任务状态。巡检服务启动后保持待命。请按[巡检任务操作指南](inspection.md)完成启动前检查，再选择单点、单圈或多圈任务。运行中可[暂停、继续或停止](inspection.md#暂停继续和停止)，结束后[核对任务结果](inspection.md#确认任务结果)。

## 回退

若部署未通过，先取消任务并由现场人员确认设备已停止。保存日志与数据，停止新 Compose 项目，恢复旧服务配置、镜像标签、开机策略和桌面入口，确认 8091、8092 由旧部署各自独占，重新做只读检查。不要删除历史结果或运行 Docker 全局清理命令。
