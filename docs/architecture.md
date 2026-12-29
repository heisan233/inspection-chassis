# 整机程序和接口

## 容器化服务清单

根目录的 [compose.yaml](../compose.yaml) 默认启动巡检主程序、巡检控制、YOLO 视觉和语音播报 **4 个服务**。导航容器按需启用。2026 年 12 月 21 日核对实车，4 个常驻容器均已由 `inspection-chassis` 项目启动。下表记录部署情况，当前状态以机器人上的 `./scripts/mode.sh status` 为准。

| 模块 | Compose 服务名 | 默认容器名 | 主要功能 | 实车部署进度 |
| --- | --- | --- | --- | --- |
| 巡检主程序 | `manager` | `inspection-manager` | 调度巡检、导航和升降，处理读数并发送企业微信通知 | 已接入整机 Compose |
| 巡检控制服务 | `control` | `inspection-control` | 通过 8091 接收请求，控制相机和云台，抓图并调用视觉服务 | 已接入整机 Compose |
| YOLO 视觉服务 | `vision` | `inspection-vision` | 通过 8092 接收图片，使用 GPU 识别仪表并返回读数 | 已接入整机 Compose |
| 语音播报服务 | `voice` | `inspection-voice` | 订阅 ROS 2 的 `/voice_text`，合成并播放语音 | 已接入整机 Compose |
| 导航服务 | `navigation` | `inspection-navigation-nav` | 定位、路径规划和自主导航 | 可选 ARM64 服务，需手动选图并启用 |

主程序通过 ROS 2 Action 使用已就绪的 Nav2。可用[独立导航脚本](../services/navigation/JETSON_USAGE.md)或[Compose 导航配置](deployment.md#导航容器)提供此服务。两种方式共用默认容器名，同一时刻只选一种。地图仅挂载到导航服务，主程序仍从现场配置读取巡检路线。

### manager 纯规划接口（ROG ARM64 录包联调阶段）

`./scripts/inspection plan-only --run <建图目录名> [--points point1 point2]` 提交一轮路线预检。省略点名时，按该地图的 `routes.yaml` 顺序规划。通过 `status` 查看当前任务和最后一次结果，使用 `stop` 请求取消。预检与巡检互斥。原有 `start` 仍按现场配置执行整机自检和巡检。

当前部署默认关闭预检。联调时需提供 `NAV_PLAN_SOCKET` 指向宿主机导航服务的专用 Unix 套接字，`NAV_PLAN_RESULTS_ROOT` 指向容器内只读的建图结果根目录。manager 在所选轮次的 `mapping/maps/` 下校验 `moving.pcd`、`moving.yaml`、配套图像及 `routes.yaml`。无需向 manager 授予 Docker 控制权。

[宿主机服务与 ROG 验证指令](../services/navigation/host/README.md)使用 Unix 套接字通信。每次请求和应答携带同一个 `task_id`，每行一条 JSON，长操作先确认再查询。宿主机仅可操作本任务创建的导航实例。

1. `start` 接收建图轮次、地图文件摘要和点位文件摘要，返回 `starting` 或 `ready`。宿主机须独立校验文件，按纯规划模式启动导航。
2. `status` 返回任务状态。进入 `ready` 时，manager 核对地图、点位版本、Nav2 激活状态、TF 时效和定位信心（预检下限 0.80）。
3. `plan-only` 接收顺序点名与点位文件摘要。服务只请求计算路径，返回 `planning` 或 `succeeded`，成功时附本次单轮纯规划的 `summary.json` 内容。manager 验证每段结果并在 `status.last` 中返回点名、路径长度和定位信心。
4. `release` 按任务号取消未完成的预检并释放资源。重复请求应返回 `released`。失败、超时及取消也走此流程，不得停止手动启动的导航或其他服务。

## 按需调试容器

三个工具属于 `tools` 配置。通过[现场调试工具指南](tools.md#进入调试)中的命令进入调试后，manager 和 control 停止运行，vision、voice 与已有导航服务保持原状。

| Compose 服务 | 容器名称（常规启动） | 接口和职责 |
| --- | --- | --- |
| [`robot-dashboard`](tools.md#状态网页) | `inspection-dashboard` | 8001 状态网页、手动控制、串口电池轮询 |
| [`point-collector`](tools.md#采集点位) | `inspection-point-collector` | 终端读取 ROS 2 TF，独立保存位姿 |
| [`camera-tools`](tools.md#相机调试) | `inspection-camera-tools` | 8000 预览和抓拍，命令行调焦 |

主程序在任务锁内处理 `prepare-debug`。只有空闲且无任务才能禁止新的启动请求。服务启动时由 `deploy/mode/guard.py` 核对模式，进程持有共享锁。切换标记前，脚本必须拿到同一目录的独占锁。工具容器不自动重启。

调试标记 `deploy/mode/debug` 在重启后保留。模式锁只协调同一部署目录内的容器，无法限制外部 ROS 2 节点、旧版程序或海康管理页面。页面只读时仍会轮询电池并占用串口。

## 谁管理谁

根目录 Compose 是整机唯一入口。宿主机保留 EtherCAT、内核、设备权限、底盘与升降控制器。旧 `host/mo` 和 `host/inspection_robot` 仅用于对照与回退，不加入新服务的 Python 路径。主程序不持有 Docker socket，不操作宿主机 systemd。整机巡检不依赖数据库或 Web 管理端。

| 调用方 | 目标 | 接口 |
| --- | --- | --- |
| 桌面、终端 | manager | 容器内 Unix socket `/run/inspection/control.sock`，权限 0600 |
| manager | Nav2 | ROS 2 Action `/navigate_to_pose`，map 坐标系 |
| manager | 升降驱动 | 发布 `/position_controller/commands`，订阅 `/joint_states` |
| manager | control | ZeroMQ REQ/REP JSON，127.0.0.1:8091 |
| control | 海康相机、云台 | HTTP ISAPI、映射至 /dev/ptz 的 Pelco-D 串口 |
| control | vision | ZeroMQ REQ/REP JSON，127.0.0.1:8092 |
| manager | voice | ROS 2 /voice_text → Edge TTS → mpv |
| manager | 企业微信 | 可选 HTTPS Webhook，未配置则不发送 |

整机采用 host 网络，视觉监听地址由 `deploy/vision.override.yaml` 覆盖为回环地址。单独运行 `services/yolo/compose.yaml` 时仍保留原有监听配置。没有启用 8093/8094。

## 任务生命周期

1. 管理进程加载路线与阈值，进入 IDLE。IDLE 只表示当前没有任务，不表示设备全部可用。不会在开机、健康检查或进程重启后自动回零或继续上次运动。
2. 手动启动后分配 task_id，同一时间只接收一个任务。检查磁盘、相机预置点、视觉、自检所需的 Nav2 服务、升降控制器和新鲜关节反馈。通过后执行升降回零和云台自检。单点任务也执行自检；多圈只在任务开始自检一次。
3. 每个导航点先降到 travel，导航成功后按预置点调整升降高度。无预置点表示只导航。全程模式可跳过导航失败点；单点失败、全圈失败、导航超时或升降异常都终止任务，不主动重启电机。
4. 每次拍摄生成 request_id。控制服务设置相机、切预置点、等待稳定、聚焦、抓图，按现场配置旋转。图片只在 control → vision 之间传输。视觉超时可重发一次相同图片，不重放云台指令。若第一次请求已完成，重发可能产生第二份视觉文件。
5. 主程序按仪表位置匹配阈值，写入单次结果，发布语音并按需推送微信。未读出、读数越界、通信错误是不同结果。通知失败不终止任务。仅企业微信及 Edge TTS 需要外部网络；启用前确认现场允许对外发送相应数据。
6. 完成、取消或错误均写 summary.json。状态恢复 IDLE，最近一次结局见 status.last。异常中断的任务下次启动标记 INTERRUPTED，不重放。

暂停在步骤边界生效，继续后从该位置往下执行。停止是任务取消请求，导航中会尝试取消目标，升降时按反馈处理；已经发出的相机指令、硬件自检及同步请求可能需要等待返回或超时。**软件停止按钮不能替代现场急停。**

## 8091 与 8092

`{"action":"health"}` 是 8091 的只读检查，调用 8092 的 `hardware_self_test` 查询就绪状态，同时读取相机预置点、检查串口打开状态。8091 的 `hardware_self_test` 是会引起云台动作的硬件自检，不能当作健康探针。

所有仪表识别请求统一由 YOLO 视觉服务处理。根据图片来源选择入口。

| 使用场景 | 入口 | 请求示例 |
| --- | --- | --- |
| 需要机器人拍照并读数 | 控制服务 8091 | `{"action":"inspect","preset_point":"sz1-1"}` |
| 已有图片，直接读数 | YOLO 服务 8092 | `{"action":"inspect","image":"<图片的 Base64 编码>"}` |

8091 可附加 `camera`、`task_id` 和 `request_id`。启用运动后，控制服务按预置点拍照，按现场配置旋转图片，再将图片、预置点和任务及请求编号发往 8092。主程序只需调用 8091 一次。

直接调用 8092 时，`image` 必填，可附加 `preset_point`、`task_id` 和 `request_id`。传入预置点仅用于标记图片，不会触发相机或云台动作。两个接口都拒绝未定义的顶层字段。

成功返回 code=0、data 列表、message。data 中每项含 position、value 和可选 bbox。空列表表示推理完成但没有读数。非零 code 表示失败；8091 另有 error 分类。控制端保留总耗时 elapsed_ms、视觉耗时 vision_ms 及 artifacts。视觉端返回完整检测树，控制端仅转发业务所需字段。算法、权重和模型路径不变。

## 数据归属

- `data/results/YYYYMMDD/<task_id>/`：task.json、summary.json、每个预置点下的 request_id_result.json。
- `data/vision/{detected,data}/YYYYMMDD/`：YOLO 标注图及完整识别 JSON。单次结果的 response.artifacts 路径以 data/vision 为基准，无需按时间猜测对应关系。
- `data/images/YYYYMMDD/<task_id>/`：可选原图，默认关闭。
- `data/logs/{manager,control}/`：应用日志按日轮转；其他容器及控制台输出由 Docker 限制为 3 × 100 MB。

结果和图片不上传 Git。默认不自动删除历史结果。保留天数见 config/defaults/app.yaml。空闲时运行 `docker compose exec -T manager python3 -m common.retention` 只列出到期文件；确认备份并确保无人启动任务后，加 `--apply` 才执行删除。
