# 机器人现场调试工具

[项目首页](../README.md) · [整机部署](deployment.md) · [完整目录](project_structure.md)

三个工具使用独立容器，属于 Compose 的 `tools` 配置，默认不随整机启动。海康预置点仍在[相机管理页面](http://192.168.192.19/doc/index.html#/portal/login)登录后设置。相机管理页面、实时预览和机器人状态网页相互独立。

| 服务 | 启动方式 | 用途 |
| --- | --- | --- |
| `robot-dashboard` | `./scripts/mode.sh debug` | 8001 状态及手动控制 |
| `point-collector` | 调试模式下在终端交互运行 | 空格采集地图位姿 |
| `camera-tools` | 调试模式下独立启动 | 8000 预览、抓拍，另提供命令行调焦 |

## 首次准备

在机器人完成[新版整机部署](deployment.md)后使用。确认旧版巡检、旧的控制服务和调试脚本都已停止。新旧程序不能共用同一串口。模式切换依赖此版本的 manager 与 control 镜像及 Compose 挂载，升级时应配套更新。

```bash
cd /mnt/nvme2t/inspection_chassis
docker compose --profile tools config -q
docker compose --profile tools build robot-dashboard point-collector camera-tools
./scripts/mode.sh status
```

在机器人项目根目录执行后续命令。不要将 `tools` 加入常驻的 `COMPOSE_PROFILES`。工具需要本机项目目录可写、`flock` 以及支持 `up --wait` 的 Compose 插件。相机和状态网页通过 `ROBOT_ID` 读取 `config/robots/<ROBOT_ID>/hardware.yaml`，密码只从私有 `.env` 的 `CAMERA_PASSWORD` 读取。状态网页串口使用 `PTZ_DEVICE`，默认映射 `/dev/ttyTHS1` 到容器的 `/dev/ptz`。

## 进入调试

先确认机器人已停稳、无其他导航目标和手动控制端。任务执行中、暂停中或管理服务无法确认空闲时，切换会被拒绝。需要取消巡检时先执行 `./scripts/inspection stop`，等待 `./scripts/inspection status` 返回 `IDLE` 且 `active` 为空，再确认设备停稳。

```bash
./scripts/mode.sh debug
```

该命令禁止接收新任务，依次停止 manager 和 control，释放串口并启动状态网页。vision、voice 和已有导航节点保持原状。仅用采点或相机工具时可改用 `./scripts/mode.sh debug --tools-only`，这不会主动启动状态网页。已启动的网页可通过 `docker compose stop robot-dashboard` 单独关闭。

### 查看状态及手动控制

在机器人浏览器打开[机器人仪表盘](http://127.0.0.1:8001/robot/dashboard)。可查看电池、升降反馈和底盘速度指令。速度指令不代表实测速度。JSON 接口为 `/robot/status` 和 `/battery/status`。只读模式也会轮询电池并占用串口。

- 默认 `ENABLE_MOTION=false`，网页禁止发送控制请求。整机启用运动后该开关也会开放网页控制。操作前确认机器人周围环境、硬件急停、定位和升降反馈正常。
- 底盘点击方向键后持续移动，再点同一方向或停止键结束。升降点击上升或下降后持续调整，直到停止、达到限位或反馈超时。关闭网页或网络断开不会自动停止底盘。指定升降目标会发出位置指令，需等待反馈确认到位。退出网页不会取消已发出的目标。结束调试前确认底盘和升降机构停止。
- 网页未提供账号认证。默认 `TOOLS_BIND=127.0.0.1`，建议保持本机访问。确需通过受控维护网络使用原地址时，可显式设置机器人接口地址（如 `192.168.0.160`）并重新创建相应工具容器。该设置同时影响 8000 和 8001，不要对外网开放。

### 采集点位

确保定位系统持续发布 `map → base_link`，ROS 域与宿主机一致。导航目标应处于空闲状态。

```bash
docker compose run --rm point-collector
```

按空格读取当前坐标和四元数，按 Ctrl+C 退出。无法定位或数据超时会拒绝保存。每次启动读取已有的 `${DATA_ROOT}/tools/points/2.yaml`，仅追加采集记录。历史采点文件不会自动导入。核对坐标、朝向、预置点和升降高度后再更新现场的 `routes.yaml`，不要直接覆盖正式路线。

### 相机预览和焦距

```bash
docker compose up -d --no-build camera-tools
docker compose run --rm camera-tools python3 focus.py
```

在机器人浏览器打开[实时预览](http://127.0.0.1:8000/)。抓拍文件保存在 `${DATA_ROOT}/tools/photos/`。预览使用原相机 RTSP 地址的 554 端口和 `/stream` 路径。调焦使用相机 ISAPI，不依赖预览网页。核对设备支持的范围后，用以下命令指定目标值，替换尖括号及其内容。

```text
docker compose run --rm camera-tools python3 set_focus.py <目标焦距>
```

调焦会改变相机实际设置，退出容器不会自动还原。结束后可执行 `docker compose stop camera-tools`。调试图片和点位草稿不随巡检数据自动清理。

## 恢复巡检

先退出采点和调焦命令，确认设备停稳。调试结束后执行以下命令。

```bash
./scripts/mode.sh inspection
./scripts/mode.sh status
```

脚本停止工具服务，确认工具已释放模式锁，等待 control 健康后再启动 manager。恢复只进入待命，不会发起巡检。若还有一次性容器持锁，退出对应工具后重试。若健康检查失败，先查看 `docker compose logs --tail 100 control manager`，核对串口、相机、vision 状态，再执行恢复命令。

## 模式与异常处理

- `status` 同时显示允许的模式和容器实际状态。调试标记为 `deploy/mode/debug`，由脚本维护，已排除在 Git 之外。重启后工具不会自启，调试标记保留，需显式恢复巡检。不要手动删标记或绕过入口启动程序。
- 同一部署目录内，manager、control 和三个工具通过共享目录锁隔离两种模式。切换脚本只管理本项目容器，无法阻止旧版服务、其他部署目录、外部 ROS 节点或海康网页直接操作设备。
- 如果切换中断，按 `status` 核对服务。确认任务已结束且设备停稳后再恢复。软件停止指令不能代替现场急停。
