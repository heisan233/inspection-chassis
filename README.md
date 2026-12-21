# 深圳巡检底盘

项目面向 Jetson AGX Orin、JetPack 6.2.1 和 ROS 2 Humble。根目录 [compose.yaml](compose.yaml) 统一管理整机服务。开机后由桌面或终端手动发起巡检，默认 `ENABLE_MOTION=false`。

[完整目录](docs/project_structure.md) · [容器化服务清单](docs/architecture.md#容器化服务清单) · [程序与接口](docs/architecture.md) · [部署与回退](docs/deployment.md)

## [Tools 现场调试工具](docs/tools.md)

[首次构建](docs/deployment.md#调试工具部署与验收) → [进入调试](docs/tools.md#进入调试) → 按需使用下列工具 → [恢复巡检](docs/tools.md#恢复巡检)

| 工具 | 用途 |
| --- | --- |
| [机器人状态网页](docs/tools.md#状态网页) | 查看电池与升降状态，手动控制底盘和升降（8001） |
| [导航点位采集](docs/tools.md#采集点位) | 在终端按空格采集位置和朝向 |
| [相机调试](docs/tools.md#相机调试) | 实时预览与拍照（8000）、查询和设置焦距 |

## 目录概览

```text
inspection-chassis/
├── apps/inspection_manager/      # 巡检主程序，调度导航、升降、拍摄与结果处理
├── services/
│   ├── inspection_control/       # 相机、云台和识别请求转发（8091）
│   ├── yolo/                     # 三阶段仪表读数（8092）
│   ├── voice/                    # ROS 2 语音播报
│   └── navigation/               # 导航工作区，由导航负责人维护
├── tools/                        # 独立调试工具，默认不启动
│   ├── robot_dashboard/          # 状态及手动控制（8001）
│   ├── point_collector/          # 终端采集导航位姿
│   └── camera/                   # 实时画面（8000）及焦距工具
├── host/                         # 宿主机驱动及旧版程序
├── common/                       # 通信协议、配置读取和数据清理
├── config/
│   ├── defaults/                 # 整机默认参数
│   ├── robots/                   # 每台机器的硬件参数
│   └── sites/                    # 现场路线、相机预置点和报警阈值
├── deploy/                       # 服务编排补充配置、桌面入口和宿主机配置示例
├── scripts/                      # 任务操作、状态检查和测试入口
├── tests/integration/            # 相机控制和巡检流程集成测试
├── docs/                         # 完整目录、接口和部署说明
├── compose.yaml                  # 整机服务编排入口
├── .env.example                  # 每台机器人独立配置的环境变量模板
└── README.md                     # 项目概览
```

## 开发与交接

- 导航从 `feat/navigation` 开发。YOLO 从 `feat/yolo` 开发。两人各自提交和测试，完成后通过拉取请求合并到 `main`。
- 负责 YOLO 的同事和 Codex 先阅读 [YOLO 容器开发交接](YOLO_HANDOFF.md)。
- 实车来源、现用启动入口、兼容路径及资产校验值见 [实车源码快照](UPSTREAMS.md)。

## 模块文档

- [导航工作区](services/navigation/ws_nav/src/navigation/README.md)
- [YOLO 独立部署说明](services/yolo/README.md)（不能与整机 Compose 同时管理同一个容器）
- [旧版巡检操作入口](host/mo/README.md)
- [旧版相机与识别服务](host/inspection_robot/README.md)
- [EtherCAT 驱动](host/ros2-ethercat/src/ethercat_driver_ros2/README.md)
- [VDA 5050 简体中文参考](host/ros2-ethercat/src/vda5050/VDA5050_ZH_CN.md)
