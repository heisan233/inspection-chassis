# 部署检查和回退

本文适用于巡检机器人 Jetson AGX Orin（ARM64、JetPack 6.2.1、Ubuntu 22.04、ROS 2 Humble）。机器人上的项目根目录为 `/mnt/nvme2t/inspection_chassis`。各项配置的位置见[完整目录与文件说明](project_structure.md)。

## 配置新机器人

1. 用 .env.example 在仓库根目录创建私有 .env，限制读取权限。每台机器设置 ROBOT_ID、SITE_ID、ROS_DOMAIN_ID、PTZ_DEVICE、DATA_ROOT（绝对路径）、CAMERA_PASSWORD 和可选 WECHAT_WEBHOOK_URL。不要提交 .env，不要对外分享包含密钥的 Compose 完整渲染输出。
2. 新设备从 config/robots/robot_001 复制一份独立目录，目录名与 ROBOT_ID 对应；核对 IP、通道、串口参数、关节名、行程。保留旧程序两个不同的取值：回零 home=0.005，导航前 travel=-0.005。未确认机械定义前禁止启用运动。
3. 新现场在 config/sites 下维护 routes.yaml、camera.yaml、thresholds.yaml。路线中的名称要与相机预置点逐一匹配，地图与定位参数由导航方确认。不同机器共用同一现场配置时不必复制源码。ROS_DOMAIN_ID 必须与宿主机驱动、导航一致，不同机器避免使用相同域。
4. 导航默认由已有外部 ROS 2 节点提供。只有同事交付已构建且自带入口的镜像后，才设置 NAV_IMAGE 和 COMPOSE_PROFILES=navigation；如需挂载地图、雷达设备等，与导航负责人在 deploy/navigation.compose.yaml 核对。不要并行启动两套导航。
5. 在目标 Jetson 检查 Docker 自启、Compose 插件、NVIDIA 运行时、ROS 2 Humble、Fast DDS、串口与 /dev/snd。在目标 Jetson 上构建 ARM64 镜像。检查音频输出和网络；若暂不使用语音，可只启动 vision、control、manager。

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

按[现场调试说明](tools.md)单独构建三个工具镜像。首次上线不要自动启用调试配置。升级需要同时更新 manager 和 control 镜像、编排文件及 `deploy/mode/`。先确认旧版系统服务已停用，避免争用串口。

验收时保持运动禁用，核对调试模式下 manager 和 control 已停止、状态页只读、采点草稿及抓拍目录独立、工具退出后能恢复巡检待命。随后在受控实车验收阶段核对运行中和暂停中的任务均拒绝切换。回退前先退出临时工具，停止调试网页，确认释放串口。

## 操作

在项目根目录运行：

```bash
./scripts/inspection status
./scripts/inspection start --point point2
./scripts/inspection pause
./scripts/inspection resume
./scripts/inspection stop
```

以上为独立命令示例。默认 start 只跑一圈，不沿用旧脚本的无限循环；可指定 --cycles 2。start 返回 accepted 和编号只表示已接收，最终结果查看 status、summary.json 和 `docker compose logs -f manager control vision`。

## 回退

若部署未通过，先取消任务并由现场人员确认设备已停止。保存日志与数据，停止新 Compose 项目，恢复旧服务配置、镜像标签、开机策略和桌面入口，确认 8091、8092 由旧部署各自独占，重新做只读检查。不要删除历史结果或运行 Docker 全局清理命令。
