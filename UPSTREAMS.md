# 深圳巡检底盘源代码快照

这份目录以深圳实车 `192.168.0.160` 的工作树为来源。`services/navigation/Dockerfile` 收录 ROG 的 ROS 2 Humble 基础 Dockerfile。导航及 YOLO 的正式容器构建配置待开发。

| 本机模块 | 实车来源 | 原仓库和基准提交 |
| --- | --- | --- |
| `host/mo` | `/home/hkc/mo` | 顶层工作树没有查到 Git 仓库。 |
| `services/navigation/ws_nav/src` | `/mnt/nvme2t/liyihan/work/nav/ws_nav/src` | [robot_nav_ros2](https://git.uue.me/one/robot_nav_ros2)，`11842d2`。 |
| `host/inspection_robot` | `/mnt/nvme2t/liyihan/work/inspection_robot` | [inspection_robot](https://git.uue.me/one/inspection_robot)，`f992f0b`。 |
| `services/yolo/inspection_vision` | YOLO 子模块 | [inspection_vision](https://git.uue.me/one/inspection_vision)，`cf6070bc72cf3eebbd3ec9713f9c86d3f4f308f2`。 |
| `host/ros2-ethercat/src` | `/home/hkc/wangpeng/ros2-ethercat/src` | 远端参考 [HKC-Robot](https://gitee.com/MrLisixi/hkc-robot)，工作树尚无提交。内嵌 [EtherCAT 驱动](https://github.com/ICube-Robotics/ethercat_driver_ros2) 为 `52be2c2`，内嵌 [VDA5050](https://github.com/vda5050/vda5050) 为 `7bbe550`。 |

## 本机目录安排

`services/navigation` 和 `services/yolo` 各自维护源代码与构建配置。`services/navigation/Dockerfile` 是现有 Humble 基础镜像的构建文件；YOLO 的 Dockerfile 由该模块的开发者建立。相机、巡检和底盘程序集中在 `host/`。

`host/inspection_robot/inspection_vision` 是指向 `services/yolo/inspection_vision` 的相对符号链接，供目前仍直接读取 YOLO 软件包的巡检和相机网页使用。权重与模型配置的正式位置在 `services/yolo/inspection_vision`。

`deploy/systemd/` 和 `host/mo/navigation-app.desktop` 保留旧车上的部署配置做比对。从本机新目录执行巡检 shell 入口时，它会从 `services/navigation/ws_nav` 寻找导航构建产物，可用 `NAV_WS_DIR` 指定其他工作区。

## 实车启动入口

- 桌面快捷方式执行 `host/mo/start_navigation_app_9_19.sh`。它会调用 `motion_homing923.py`，预设从 `shenzhen_exhibition.yaml` 读取五个点位，并启动语音节点。既有 RViz 快捷方式指向 `services/navigation/ws_nav/src/navigation/rviz/navigation.rviz`。
- `nav-core.service` 执行 `services/navigation/ws_nav/src/scripts/nav.sh`，使用 `mid360s_robot`、`mid360s.yaml` 和 `Exhibition_1`。快照保留实车的现场修改，也包含正在使用的未跟踪脚本 `services/navigation/ws_nav/src/navigation/scripts/publish_initial_pose.py`。
- `inspection-robot.service` 执行 `host/inspection_robot/launch.sh`。桌面巡检程序以 ZeroMQ 请求识别并指定 `VISION` 模式。YOLO 子模块的源代码已展开为普通目录，原始版本见上表。
- `ros2-tc-motor.service` 从实车的 `host/ros2-ethercat` 工作区启动。底盘与导航在实车使用 Fast DDS、DDS 域 `30` 和 UDPv4 配置。

## 部署配置

`deploy/systemd` 和 `deploy/host` 包含与此项目有关的个别 `.example` 文件。它们保留实车的启动顺序、配置和路径供比对。部署前依目标机调整账号、工作区、网卡及设备配置。Ubuntu 和 Docker 的软件包单元由主机安装。实车的 EtherCAT 基本单元 `/lib/systemd/system/ethercat.service` 与 `/usr/local/sbin/ethercatctl` 查不到软件包归属，实际安装来源和版本待核对。

将 `host/inspection_robot/config/app.yaml.example` 复制成同目录的 `app.yaml`，填入实际相机凭证。需要微信通知时，启动前以 `WECHAT_WEBHOOK_URL` 环境变量提供网址。Jetson 以 ARM64 重新编译导航工作区，ROG 的基础 Dockerfile 可用于验证 ROS 2 构建流程。

## 实车资产校验值

以下为拉取时核对的 SHA-256。

```text
786f972f3ef291a4195ab32d8f7ffdf273f745bcc86baf37f218bac385e3ae21  services/navigation/ws_nav/src/navigation/maps/Exhibition_1.yaml
ec7701713997e818dac779565e36087997e9c1c4290280f9578596b07190a5bc  services/navigation/ws_nav/src/navigation/maps/Exhibition_1.pgm
9251339d78935b5bd9f62934b77dc4f8b9c0de7f5ce1ffe5949505846cf65ea9  services/navigation/ws_nav/src/navigation/maps/Exhibition_1.pcd
d3c7d9bb930208e9d858a7719c34410f2a1bf51e2e1184f6d93d15d7f9f052b2  services/yolo/inspection_vision/resource/m1.pt
5b3cb3193e5ef3a0bce961a296586e0ab38aff29c2e41bd06a3e169791d6245a  services/yolo/inspection_vision/resource/m2.pt
4e23497d4ba3c3c56c2c37b062e2bdceb1005fc89287a6efd20288219b0b3fde  services/yolo/inspection_vision/resource/m3.pt
2b719cb7523de421bfab47f12cc1101d8d5e724a26e457a8f3b4a9ac48eb197b  host/mo/shenzhen_exhibition.yaml
```
