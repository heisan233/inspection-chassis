# 深圳巡检底盘

本仓库记录实车源代码、配置和资产，供 ROS 2 导航与 YOLO 分开开发。目标平台是 Jetson AGX Orin。导航和 YOLO 各自构建镜像并验收，两个模块就绪后再接入巡检流程。

| 目录 | 职责 |
| --- | --- |
| `services/navigation` | ROS 2 Humble 导航、定位、雷达、地图和基础 Dockerfile |
| `services/yolo` | 三阶段 YOLO 仪表读数、模型权重、配置和测试 |
| `host` | 巡检流程、相机与云台服务、底盘和升降驱动 |
| `deploy` | Fast DDS、systemd 和宿主机设置参考 |

## 开发与交接

- 导航从 `feat/navigation` 开发。YOLO 从 `feat/yolo` 开发。两人各自提交和测试，完成后通过拉取请求合并到 `main`。
- 负责 YOLO 的同事和 Codex 先阅读 [YOLO 容器开发交接](YOLO_HANDOFF.md)。
- 实车来源、现用启动入口、兼容路径及资产校验值见 [实车源码快照](UPSTREAMS.md)。

## 模块文档

- [导航工作区](services/navigation/ws_nav/src/navigation/README.md)
- [ARM64 导航构建](services/navigation/README.md)
- [Jetson 实车建图与导航](services/navigation/JETSON_USAGE.md)
- [YOLO 读数流水线](services/yolo/inspection_vision/README.md)
- [巡检操作入口](host/mo/README.md)
- [相机与识别服务](host/inspection_robot/README.md)
- [EtherCAT 驱动](host/ros2-ethercat/src/ethercat_driver_ros2/README.md)
- [VDA 5050 简体中文参考](host/ros2-ethercat/src/vda5050/VDA5050_ZH_CN.md)
