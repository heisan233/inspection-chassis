# 巡检机器人项目目录

[返回项目首页](../README.md) · [程序与接口](architecture.md) · [部署与回退](deployment.md) · [现场调试工具](tools.md)

这里按模块展开仓库中的目录和文件。每棵树首行是相对仓库根目录的路径。机器人部署根目录为 `/mnt/nvme2t/inspection_chassis`。

清单包含源码、配置模板、模型、地图、第三方文件和兼容链接。私有配置、Git 元数据、编辑器设置、缓存和构建产物不列入源码树。运行时生成的文件单列在末尾。

## 快速定位

| 要查的内容 | 对应目录 |
| --- | --- |
| [仓库根目录](#仓库根目录) | `./` |
| [巡检主程序](#巡检主程序) | `apps/` |
| [相机与云台控制](#相机与云台控制) | `services/inspection_control/` |
| [视觉识别](#视觉识别) | `services/yolo/` |
| [语音播报](#语音播报) | `services/voice/` |
| [公共组件](#公共组件) | `common/` |
| [整机配置](#整机配置) | `config/` |
| [部署配置](#部署配置) | `deploy/` |
| [现场调试工具](#现场调试工具) | `tools/` |
| [操作脚本](#操作脚本) | `scripts/` |
| [整机集成测试](#整机集成测试) | `tests/` |
| [文档](#文档) | `docs/` |
| [导航工作区](#导航工作区) | `services/navigation/` |
| [宿主机驱动](#宿主机驱动) | `host/ros2-ethercat/` |
| [旧版巡检入口](#旧版巡检入口) | `host/mo/` |
| [旧版相机服务](#旧版相机服务) | `host/inspection_robot/` |
| [运行数据](#运行数据) | `DATA_ROOT` 指定的目录 |

整机调用顺序为桌面或终端 → 巡检主程序 → 控制服务（8091）→ 视觉服务（8092）。读数按原路返回，主程序判断是否越界并保存任务结果。导航、升降和语音通过 ROS 2 对接。

## 仓库根目录

根目录的 [compose.yaml](../compose.yaml) 统一引入主程序、控制、视觉、语音、可选导航及按需调试工具。每台机器按 [.env.example](../.env.example) 建立私有 `.env`。

```text
inspection-chassis/
├── apps/                # 巡检应用
├── common/              # 跨服务公共组件
├── config/              # 配置文件
├── deploy/              # 部署配置
├── docs/                # 项目文档
├── host/                # 宿主机驱动、旧版主程序和旧版相机服务
├── scripts/             # 操作脚本
├── services/            # 控制、视觉、语音和导航
├── tests/               # 测试用例
├── tools/               # 按需启动的现场调试工具
├── .dockerignore        # Docker 构建上下文过滤规则
├── .env.example         # 机器人环境变量模板
├── .gitignore           # Git 忽略规则
├── README.md            # 项目概览和文档入口
├── UPSTREAMS.md         # 实车源码来源、旧入口和资产校验值
├── YOLO_HANDOFF.md      # 视觉服务交接和 Jetson 验收方法
└── compose.yaml         # 整机 Compose 入口
```

## 巡检主程序

从 [main.py](../apps/inspection_manager/src/inspection_manager/main.py) 看启动过程，从 [scheduler.py](../apps/inspection_manager/src/inspection_manager/core/scheduler.py) 看一次巡检的执行顺序。

```text
apps/
└── inspection_manager/                    # 巡检任务管理
    ├── src/                               # 源码
    │   └── inspection_manager/            # 巡检任务管理
    │       ├── clients/                   # 外部服务调用
    │       │   ├── __init__.py            # Python 包入口
    │       │   ├── inspection.py          # 向 8091 请求自检或拍摄识别
    │       │   └── voice.py               # 发布 /voice_text 语音消息
    │       ├── core/                      # 任务调度与状态管理
    │       │   ├── __init__.py            # Python 包入口
    │       │   ├── scheduler.py           # 安排自检、导航、升降、拍摄及结果处理
    │       │   ├── state_machine.py       # 任务状态定义和取消异常
    │       │   └── task_manager.py        # 管理任务互斥、暂停、继续和取消
    │       ├── motion/                    # 导航和升降控制
    │       │   ├── __init__.py            # Python 包入口
    │       │   ├── homing.py              # 升降回零与自检
    │       │   ├── lift.py                # 升降指令及关节反馈
    │       │   └── navigation.py          # 调用 Nav2 并跟踪导航结果
    │       ├── notification/              # 消息通知
    │       │   ├── __init__.py            # Python 包入口
    │       │   └── wechat.py              # 发送企业微信通知
    │       ├── processing/                # 读数处理与任务记录
    │       │   ├── __init__.py            # Python 包入口
    │       │   ├── storage.py             # 写入任务和读数文件，处理异常中断
    │       │   └── threshold.py           # 根据阈值判断读数状态
    │       ├── __init__.py                # Python 包入口
    │       ├── cli.py                     # 巡检指令客户端
    │       ├── config.py                  # 加载并校验巡检点位和现场参数
    │       └── main.py                    # 主进程入口与本地指令监听
    ├── Dockerfile                         # 容器镜像构建配置
    ├── compose.yaml                       # 服务编排、环境变量与挂载
    └── requirements.txt                   # Python 依赖
```

## 相机与云台控制

`control` 在 `127.0.0.1:8091` 接收主程序请求。它负责与相机、云台交互，把抓取的图片发给 `vision`。

```text
services/inspection_control/
├── src/                               # 源码
│   └── inspection_control/            # 相机和云台控制
│       ├── camera/                    # 设备接口
│       │   ├── __init__.py            # Python 包入口
│       │   └── devices.py             # 海康相机接口和 Pelco-D 云台串口
│       ├── __init__.py                # Python 包入口
│       ├── inspection.py              # 自检、抓图、旋转并向 8092 请求识别
│       └── server.py                  # 监听 8091 并分发控制请求
├── Dockerfile                         # 容器镜像构建配置
├── compose.yaml                       # 服务编排、环境变量与挂载
└── requirements.txt                   # Python 依赖
```

## 视觉识别

`vision` 在整机模式下仅监听 `127.0.0.1:8092`。独立部署另见 [YOLO 说明](../services/yolo/README.md)，两种方式不能同时启动。

```text
services/yolo/
├── config/                        # 配置文件
│   ├── app.yaml                   # 权重路径、类别表、GPU 及结果保存选项
│   ├── classes_1.json             # 仪表区域类别表
│   ├── classes_2.json             # 屏幕类别表
│   └── classes_3.json             # 字符类别表
├── resource/                      # 三阶段模型权重
│   ├── m1.pt                      # 第一阶段权重，定位仪表
│   ├── m2.pt                      # 第二阶段权重，定位屏幕
│   └── m3.pt                      # 第三阶段权重，识别字符
├── scripts/                       # 视觉请求工具
│   └── zmq_client.py              # 通过 8092 发送单张图片并打印结果
├── src/                           # 源码
│   └── inspection_vision/         # 视觉推理代码
│       ├── __init__.py            # Python 包入口
│       ├── cli.py                 # 单图推理命令行
│       ├── config.py              # 加载模型与运行参数
│       ├── pipeline.py            # 串联三阶段模型
│       ├── postprocess.py         # 整理检测框与字符读数
│       ├── protocol.py            # 视觉请求与响应格式
│       ├── utils.py               # 图像绘制和结果保存
│       └── zmq_server.py          # 监听 8092 并处理图片识别与自检
├── tests/                         # 测试用例
│   ├── __init__.py                # Python 包入口
│   ├── test_config.py             # 配置解析测试
│   ├── test_pipeline.py           # 三阶段推理流程测试
│   ├── test_postprocess.py        # 读数后处理测试
│   ├── test_protocol.py           # 视觉协议测试
│   ├── test_utils.py              # 工具函数测试
│   └── test_zmq_server.py         # 视觉服务请求与响应测试
├── .dockerignore                  # Docker 构建上下文过滤规则
├── .gitignore                     # Git 忽略规则
├── Dockerfile.jetson              # Jetson ARM64 视觉镜像与 Ultralytics 安装
├── README.md                      # 模块使用说明
├── compose.yaml                   # 服务编排、环境变量与挂载
└── requirements-jetson.txt        # NVIDIA 基础镜像以外的 Python 依赖
```

## 语音播报

`voice` 订阅 ROS 2 的 `/voice_text`，调用 Edge TTS 合成语音并通过 mpv 播放。

```text
services/voice/
├── src/                           # 源码
│   └── voice_tts_node.py          # 接收语音文本，合成并播放
├── Dockerfile                     # 容器镜像构建配置
├── compose.yaml                   # 服务编排、环境变量与挂载
└── requirements.txt               # Python 依赖
```

## 公共组件

主程序和控制服务共用请求校验、配置读取及日志工具。

```text
common/
├── __init__.py         # Python 包入口
├── protocols.py        # ZeroMQ 请求、超时与响应校验
├── retention.py        # 列出或清理过期数据
├── schema.py           # 控制请求和相机参数的数据结构
└── settings.py         # 读取整机配置并设置日志轮转
```

## 整机配置

先看 `defaults/app.yaml`。`ROBOT_ID` 选择 `robots/` 下的硬件配置，`SITE_ID` 选择 `sites/` 下的现场配置。更换机器人或现场时分别调整。

```text
config/
├── defaults/                      # 整机默认设置
│   └── app.yaml                   # 服务地址、超时、存储和保留策略
├── robots/                        # 按机器人编号区分硬件
│   └── robot_001/                 # 机器人配置示例
│       └── hardware.yaml          # 硬件地址、串口和升降参数
└── sites/                         # 按现场区分路线与识别设置
    └── shenzhen/                  # 深圳现场
        ├── camera.yaml            # 预置点拍摄参数和图像旋转
        ├── routes.yaml            # 导航点顺序、坐标与拍摄任务
        └── thresholds.yaml        # 各仪表位置的读数阈值
```

## 部署配置

整机 Compose 加载两份 YAML。`desktop/` 提供任务操作入口，`systemd/` 和 `host/` 中的示例用于核对宿主机原有设置。

```text
deploy/
├── desktop/                              # 机器人桌面快捷方式模板
│   ├── start.desktop                     # 启动巡检任务
│   ├── status.desktop                    # 查看巡检状态
│   └── stop.desktop                      # 请求停止巡检任务
├── fastdds/                              # ROS 2 通信配置
│   ├── fastdds_udp_only.xml              # Fast DDS 的 UDP 传输配置
│   └── ros2_fastdds.env.example          # ROS 2 中间件环境变量模板
├── host/                                 # 宿主机设备配置示例
│   ├── 99-ethercat.rules.example         # EtherCAT 设备权限规则示例
│   ├── 99-gpio.rules.example             # GPIO 权限规则示例
│   └── ethercat.conf.example             # EtherCAT 主站配置示例
├── mode/                                 # 模式互斥目录
│   └── guard.py                          # 入口校验及进程共享锁
├── systemd/                              # 实车原有系统服务参考
│   ├── ethercat.service.d/               # EtherCAT 服务覆盖配置
│   │   └── override.conf.example         # systemd 覆盖项示例
│   ├── ethercat-init.service.example     # EtherCAT 初始化服务
│   ├── inspection-robot.service.example  # 旧版相机控制服务
│   ├── nav-core.service.example          # 导航启动服务
│   └── ros2-tc-motor.service.example     # 底盘电机服务
├── navigation.compose.yaml               # 可选导航容器，需启用 navigation 配置
└── vision.override.yaml                  # 整机视觉监听地址、结果挂载和健康检查
```

## 操作脚本

整机服务启动后，用 `./scripts/inspection status` 查看任务状态。`check.sh` 还会检查容器及控制服务。

```text
scripts/
├── check.sh            # 检查编排、容器、任务和控制服务健康状态
├── desktop.sh          # 桌面快捷方式的调用入口
├── inspection          # 巡检启动、暂停、继续、停止和状态命令
├── install.sh          # 安装桌面快捷方式
├── mode.sh             # 切换巡检与调试模式，查看状态
└── test.sh             # 运行整机集成测试和视觉单元测试
```

## 现场调试工具

[进入调试](tools.md#进入调试)后可独立使用[状态网页](tools.md#状态网页)、[点位采集](tools.md#采集点位)和[相机调试](tools.md#相机调试)。结束后请[恢复巡检](tools.md#恢复巡检)。

```text
tools/
├── camera/                      # 独立相机调试
│   ├── Dockerfile               # 相机镜像
│   ├── camera.py                # 视频预览、拍照和下载
│   ├── compose.yaml             # 预览与调焦配置
│   ├── focus.py                 # 查询变焦和焦距
│   ├── requirements.txt         # 视觉与网页依赖
│   ├── set_focus.py             # 设置焦距并回读
│   └── settings.py              # 读取机器人相机配置及密码
├── point_collector/             # 终端采点
│   ├── Dockerfile               # ROS 2 TF 镜像
│   ├── compose.yaml             # 交互终端和采集目录
│   ├── point.py                 # 空格采集地图位姿
│   └── requirements.txt         # 采点依赖
└── robot_dashboard/             # 机器人状态和手动控制
    ├── Dockerfile               # ROS 2 控制网页镜像
    ├── compose.yaml             # 串口映射和状态检查
    ├── requirements.txt         # 网页与串口依赖
    └── robot_control.py         # 状态页面、BMS 轮询及控制接口
```

## 整机集成测试

`scripts/test.sh` 汇集这里的测试和视觉模块的单元测试。实车验收与回退见[部署说明](deployment.md)。

```text
tests/
└── integration/              # 巡检流程集成测试
    ├── test_camera.py        # 健康检查、相机预置点、抓图和云台应答
    └── test_chassis.py       # 任务调度、通信重试、异常恢复与文件保留
```

## 文档

[巡检任务操作指南](inspection.md) · [现场调试工具](tools.md) · [服务接口与任务流程](architecture.md) · [机器人部署与回退](deployment.md)

```text
docs/
├── architecture.md         # 服务调用、端口、任务流程和数据归属
├── deployment.md           # 机器人配置、部署、验收与回退
├── inspection.md           # 巡检前检查、单圈与多圈、暂停与停止、结果核对
├── project_structure.md    # 本文，完整目录与文件说明
└── tools.md                # 现场工具与模式切换
```

## 导航工作区

由导航负责人维护。整机默认连接已有 ROS 2 导航节点。可选容器由 [导航配置](../deploy/navigation.compose.yaml) 管理，启用方法见[部署说明](deployment.md#导航容器)。当前实车地图及巡检点位保存在 `ws_nav/result/<建图轮次>/mapping/maps/`，随设备单独迁移，源码目录内的地图仅供参考。

```text
services/navigation/
├── docker/arm64/                                               # ARM64 依赖、运行镜像和离线回放
├── scripts/                                                    # 建图、导航、采点及多点导航入口和分功能脚本
├── README.md                                                   # 构建和目录说明
├── JETSON_USAGE.md                                             # 底盘使用说明
├── ws_nav/                                                     # 导航工作区
│   ├── result/                                                 # 本机地图、点位、录包和日志，Git 忽略
│   └── src/                                                    # 源码
│       ├── FAST_LIO/                                           # 激光雷达与惯导融合建图
│       │   ├── Log/                                            # 建图日志目录
│       │   │   └── .gitkeep                                    # 保留目录
│       │   ├── PCD/                                            # 点云文件目录
│       │   │   └── .gitkeep                                    # 保留目录
│       │   ├── config/                                         # 配置文件
│       │   │   ├── avia.yaml                                   # avia 雷达建图配置
│       │   │   ├── horizon.yaml                                # horizon 雷达建图配置
│       │   │   ├── mid360.yaml                                 # mid360 雷达建图配置
│       │   │   ├── mid360s.yaml                                # mid360s 雷达建图配置
│       │   │   ├── ouster64.yaml                               # ouster64 雷达建图配置
│       │   │   └── velodyne.yaml                               # velodyne 雷达建图配置
│       │   ├── include/                                        # 头文件
│       │   │   ├── IKFoM_toolkit/                              # 流形上的迭代卡尔曼滤波工具
│       │   │   │   ├── esekfom/                                # 误差状态滤波
│       │   │   │   │   ├── esekfom.hpp                         # 迭代滤波器实现
│       │   │   │   │   └── util.hpp                            # 滤波辅助函数
│       │   │   │   └── mtk/                                    # 流形数学工具
│       │   │   │       ├── src/                                # 源码
│       │   │   │       │   ├── SubManifold.hpp                 # 子流形
│       │   │   │       │   ├── mtkmath.hpp                     # 流形数学运算
│       │   │   │       │   └── vectview.hpp                    # 向量视图
│       │   │   │       ├── types/                              # 数学类型
│       │   │   │       │   ├── S2.hpp                          # 球面类型
│       │   │   │       │   ├── SOn.hpp                         # 旋转群类型
│       │   │   │       │   ├── vect.hpp                        # 向量类型
│       │   │   │       │   └── wrapped_cv_mat.hpp              # OpenCV 矩阵封装
│       │   │   │       ├── build_manifold.hpp                  # 组合流形构造
│       │   │   │       └── startIdx.hpp                        # 状态维度索引
│       │   │   ├── fast_lio/                                   # 建图公共接口
│       │   │   │   └── frame_conventions.hpp                   # 坐标系转换约定
│       │   │   ├── ikd-Tree/                                   # 增量式 k-d 树
│       │   │   │   ├── README.md                               # 模块使用说明
│       │   │   │   ├── ikd_Tree.cpp                            # 增量式 k-d 树实现
│       │   │   │   └── ikd_Tree.h                              # 增量式 k-d 树接口
│       │   │   ├── Exp_mat.h                                   # 矩阵指数计算
│       │   │   ├── common_lib.h                                # 公共数据类型与函数
│       │   │   ├── so3_math.h                                  # 三维旋转运算
│       │   │   └── use-ikfom.hpp                               # 状态估计模型
│       │   ├── launch/                                         # ROS 启动文件
│       │   │   ├── gdb_debug_example.launch                    # 调试启动示例
│       │   │   └── mapping.launch.py                           # 建图启动入口
│       │   ├── msg/                                            # ROS 消息定义
│       │   │   └── Pose6D.msg                                  # 六自由度位姿
│       │   ├── rviz/                                           # RViz 可视化配置
│       │   │   └── fastlio.rviz                                # FAST-LIO 可视化
│       │   ├── rviz_cfg/                                       # RViz 可视化配置
│       │   │   ├── .gitignore                                  # Git 忽略规则
│       │   │   └── loam_livox.rviz                             # Livox 点云可视化
│       │   ├── src/                                            # 源码
│       │   │   ├── IMU_Processing.hpp                          # 惯性数据处理
│       │   │   ├── laserMapping.cpp                            # 激光建图主程序
│       │   │   ├── preprocess.cpp                              # 点云预处理实现
│       │   │   └── preprocess.h                                # 点云预处理接口
│       │   ├── test/                                           # 测试用例
│       │   │   └── frame_conventions_test.cpp                  # 坐标系约定测试
│       │   ├── .gitignore                                      # Git 忽略规则
│       │   ├── CMakeLists.txt                                  # CMake 构建规则
│       │   ├── LICENSE                                         # 开源许可
│       │   ├── README.md                                       # 模块使用说明
│       │   └── package.xml                                     # ROS 包信息和依赖
│       ├── livox_ros_driver2/                                  # Livox 雷达驱动
│       │   ├── 3rdparty/                                       # 第三方依赖源码
│       │   │   └── rapidjson/                                  # JSON 解析和序列化库
│       │   │       ├── error/                                  # 错误信息
│       │   │       │   ├── en.h                                # 英文错误信息
│       │   │       │   └── error.h                             # 错误信息接口
│       │   │       ├── internal/                               # 内部辅助实现
│       │   │       │   ├── biginteger.h                        # 大整数运算
│       │   │       │   ├── clzll.h                             # 统计前导零
│       │   │       │   ├── diyfp.h                             # 浮点运算辅助
│       │   │       │   ├── dtoa.h                              # 浮点数转字符串
│       │   │       │   ├── ieee754.h                           # 浮点数表示
│       │   │       │   ├── itoa.h                              # 整数转字符串
│       │   │       │   ├── meta.h                              # 模板元编程工具
│       │   │       │   ├── pow10.h                             # 十的幂运算
│       │   │       │   ├── regex.h                             # 正则表达式
│       │   │       │   ├── stack.h                             # 栈结构
│       │   │       │   ├── strfunc.h                           # 字符串工具
│       │   │       │   ├── strtod.h                            # 字符串转浮点数
│       │   │       │   └── swap.h                              # 交换操作
│       │   │       ├── msinttypes/                             # 整数类型兼容头文件
│       │   │       │   ├── inttypes.h                          # 整数格式定义
│       │   │       │   └── stdint.h                            # 固定宽度整数定义
│       │   │       ├── allocators.h                            # 内存分配器
│       │   │       ├── cursorstreamwrapper.h                   # 输入位置追踪
│       │   │       ├── document.h                              # JSON 文档对象
│       │   │       ├── encodedstream.h                         # 编码流
│       │   │       ├── encodings.h                             # 字符编码
│       │   │       ├── filereadstream.h                        # 文件读取流
│       │   │       ├── filewritestream.h                       # 文件写入流
│       │   │       ├── fwd.h                                   # 类型前置声明
│       │   │       ├── istreamwrapper.h                        # C++ 输入流封装
│       │   │       ├── license.txt                             # 开源许可
│       │   │       ├── memorybuffer.h                          # 内存缓冲
│       │   │       ├── memorystream.h                          # 内存流
│       │   │       ├── ostreamwrapper.h                        # C++ 输出流封装
│       │   │       ├── pointer.h                               # JSON 指针
│       │   │       ├── prettywriter.h                          # 带缩进的 JSON 输出
│       │   │       ├── rapidjson.h                             # JSON 解析和序列化库接口
│       │   │       ├── reader.h                                # JSON 流式解析
│       │   │       ├── schema.h                                # JSON 结构校验
│       │   │       ├── stream.h                                # 流接口
│       │   │       ├── stringbuffer.h                          # 字符串缓冲区
│       │   │       └── writer.h                                # JSON 序列化
│       │   ├── cmake/                                          # 构建辅助模块
│       │   │   └── version.cmake                               # 版本信息处理
│       │   ├── config/                                         # 配置文件
│       │   │   ├── HAP_config.json                             # 雷达连接与输出配置
│       │   │   ├── MID360_config.json                          # 雷达连接与输出配置
│       │   │   ├── MID360s_config.json                         # 雷达连接与输出配置
│       │   │   ├── display_point_cloud_ROS1.rviz               # 雷达点云显示配置
│       │   │   ├── display_point_cloud_ROS2.rviz               # 雷达点云显示配置
│       │   │   └── mixed_HAP_MID360_config.json                # 雷达连接与输出配置
│       │   ├── launch_ROS1/                                    # ROS 1 启动文件
│       │   │   ├── msg_HAP.launch                              # 启动雷达消息发布
│       │   │   ├── msg_MID360.launch                           # 启动雷达消息发布
│       │   │   ├── msg_MID360s.launch                          # 启动雷达消息发布
│       │   │   ├── msg_mixed.launch                            # 启动雷达消息发布
│       │   │   ├── rviz_HAP.launch                             # 启动雷达与 RViz 显示
│       │   │   ├── rviz_MID360.launch                          # 启动雷达与 RViz 显示
│       │   │   ├── rviz_MID360s.launch                         # 启动雷达与 RViz 显示
│       │   │   └── rviz_mixed.launch                           # 启动雷达与 RViz 显示
│       │   ├── launch_ROS2/                                    # ROS 2 启动文件
│       │   │   ├── msg_HAP_launch.py                           # 启动雷达消息发布
│       │   │   ├── msg_MID360_launch.py                        # 启动雷达消息发布
│       │   │   ├── msg_MID360s_launch.py                       # 启动雷达消息发布
│       │   │   ├── rviz_HAP_launch.py                          # 启动雷达与 RViz 显示
│       │   │   ├── rviz_MID360_launch.py                       # 启动雷达与 RViz 显示
│       │   │   ├── rviz_MID360s_launch.py                      # 启动雷达与 RViz 显示
│       │   │   └── rviz_mixed.py                               # 启动雷达与 RViz 显示
│       │   ├── msg/                                            # ROS 消息定义
│       │   │   ├── CustomMsg.msg                               # Livox 自定义点云消息
│       │   │   └── CustomPoint.msg                             # 单个激光点
│       │   ├── src/                                            # 源码
│       │   │   ├── call_back/                                  # 数据回调
│       │   │   │   ├── lidar_common_callback.cpp               # 雷达通用回调实现
│       │   │   │   ├── lidar_common_callback.h                 # 雷达通用回调接口
│       │   │   │   ├── livox_lidar_callback.cpp                # Livox 设备回调实现
│       │   │   │   └── livox_lidar_callback.h                  # Livox 设备回调接口
│       │   │   ├── comm/                                       # 数据队列和通信
│       │   │   │   ├── cache_index.cpp                         # 缓存索引实现
│       │   │   │   ├── cache_index.h                           # 缓存索引接口
│       │   │   │   ├── comm.cpp                                # 数据队列和通信实现
│       │   │   │   ├── comm.h                                  # 数据队列和通信接口
│       │   │   │   ├── ldq.cpp                                 # 雷达数据队列实现
│       │   │   │   ├── ldq.h                                   # 雷达数据队列接口
│       │   │   │   ├── lidar_imu_data_queue.cpp                # 雷达和惯导数据队列实现
│       │   │   │   ├── lidar_imu_data_queue.h                  # 雷达和惯导数据队列接口
│       │   │   │   ├── pub_handler.cpp                         # 消息发布实现
│       │   │   │   ├── pub_handler.h                           # 消息发布接口
│       │   │   │   ├── semaphore.cpp                           # 信号量实现
│       │   │   │   └── semaphore.h                             # 信号量接口
│       │   │   ├── include/                                    # 头文件
│       │   │   │   ├── livox_ros_driver2.h                     # Livox 雷达驱动接口
│       │   │   │   ├── ros1_headers.h                          # ROS 1 头文件汇总
│       │   │   │   ├── ros2_headers.h                          # ROS 2 头文件汇总
│       │   │   │   └── ros_headers.h                           # ROS 版本适配
│       │   │   ├── parse_cfg_file/                             # 雷达参数解析
│       │   │   │   ├── parse_cfg_file.cpp                      # 雷达参数解析实现
│       │   │   │   ├── parse_cfg_file.h                        # 雷达参数解析接口
│       │   │   │   ├── parse_livox_lidar_cfg.cpp               # Livox 雷达配置解析实现
│       │   │   │   └── parse_livox_lidar_cfg.h                 # Livox 雷达配置解析接口
│       │   │   ├── driver_node.cpp                             # 驱动节点实现
│       │   │   ├── driver_node.h                               # 驱动节点接口
│       │   │   ├── lddc.cpp                                    # 雷达数据分发实现
│       │   │   ├── lddc.h                                      # 雷达数据分发接口
│       │   │   ├── lds.cpp                                     # 雷达数据源实现
│       │   │   ├── lds.h                                       # 雷达数据源接口
│       │   │   ├── lds_lidar.cpp                               # 在线雷达数据源实现
│       │   │   ├── lds_lidar.h                                 # 在线雷达数据源接口
│       │   │   ├── lds_lvx.cpp                                 # LVX 文件数据源实现
│       │   │   ├── lds_lvx.h                                   # LVX 文件数据源接口
│       │   │   └── livox_ros_driver2.cpp                       # Livox 雷达驱动实现
│       │   ├── .gitignore                                      # Git 忽略规则
│       │   ├── CHANGELOG.md                                    # 版本变更记录
│       │   ├── CMakeLists.txt                                  # CMake 构建规则
│       │   ├── LICENSE.txt                                     # 开源许可
│       │   ├── README.md                                       # 模块使用说明
│       │   ├── package-lock.json                               # npm 依赖锁定
│       │   ├── package.json                                    # npm 项目元数据
│       │   └── package.xml                                     # ROS 包信息和依赖
│       ├── navigation/                                         # 导航与定位
│       │   ├── config/                                         # 配置文件
│       │   │   ├── behavior_trees/                             # 导航行为树
│       │   │   │   └── navigate_to_pose_wait_first.xml         # 先等待再导航的行为树
│       │   │   └── robots/                                     # 按机器人编号区分硬件
│       │   │       ├── default/                                # 通用导航参数
│       │   │       │   ├── nav2_params.yaml                    # Nav2 参数
│       │   │       │   ├── open3d_loc.yaml                     # 点云定位参数
│       │   │       │   ├── pointcloud_to_laserscan.yaml        # 点云转激光扫描参数
│       │   │       │   └── robot_frames.yaml                   # 机器人坐标系与外参
│       │   │       └── mid360s_robot/                          # MID360S 机器人导航配置
│       │   │           ├── nav2_params.yaml                    # Nav2 参数
│       │   │           ├── nav2_params_navfn_dwb.yaml          # NavFn 规划器与 DWB 控制器参数
│       │   │           ├── open3d_loc.yaml                     # 点云定位参数
│       │   │           ├── pointcloud_to_laserscan.yaml        # 点云转激光扫描参数
│       │   │           └── robot_frames.yaml                   # 机器人坐标系与外参
│       │   ├── include/                                        # 头文件
│       │   │   └── navigation/                                 # 导航与定位
│       │   │       └── final_pose_controller.hpp               # 终点位姿控制器接口
│       │   ├── launch/                                         # ROS 启动文件
│       │   │   ├── localization_nav.launch.py                  # 定位与导航联合启动
│       │   │   ├── logging_utils.py                            # 启动日志工具
│       │   │   ├── mapping.launch.py                           # 建图启动入口
│       │   │   ├── nav2_bringup.launch.py                      # Nav2 节点启动
│       │   │   ├── navigation_stack.launch.py                  # 导航栈启动
│       │   │   └── sensors.launch.py                           # 传感器启动
│       │   ├── maps/                                           # 现场地图和占位地图
│       │   │   ├── Exhibition_1.pcd                            # 展厅三维点云
│       │   │   ├── Exhibition_1.pgm                            # 展厅二维栅格
│       │   │   ├── Exhibition_1.yaml                           # 展厅栅格地图参数
│       │   │   ├── placeholder_map.pgm                         # 占位栅格图
│       │   │   └── placeholder_map.yaml                        # 占位地图参数
│       │   ├── rviz/                                           # RViz 可视化配置
│       │   │   ├── .gitkeep                                    # 保留目录
│       │   │   └── navigation.rviz                             # 导航显示配置
│       │   ├── scripts/                                        # 定位、地图与诊断工具
│       │   │   ├── collect_ros_logs.py                         # 收集 ROS 日志
│       │   │   ├── diagnose_time_sync.py                       # 诊断时钟同步
│       │   │   ├── pointcloud_to_nav2_map.py                   # 点云转 Nav2 地图
│       │   │   ├── publish_initial_pose.py                     # 发布初始位姿
│       │   │   ├── save_fastlio_map.py                         # 保存 FAST-LIO 地图
│       │   │   ├── target_pose_delta_monitor.py                # 监测目标位姿偏差
│       │   │   ├── wait_for_icp_init.py                        # 等待 ICP 配准初始化
│       │   │   ├── wait_for_lidar.py                           # 等待雷达数据
│       │   │   └── wait_for_tf.py                              # 等待坐标变换就绪
│       │   ├── src/                                            # 源码
│       │   │   └── final_pose_controller.cpp                   # 终点位姿控制器实现
│       │   ├── test/                                           # 测试用例
│       │   │   ├── test_collect_ros_logs.py                    # 日志收集测试
│       │   │   ├── test_diagnose_time_sync.py                  # 时钟诊断测试
│       │   │   ├── test_fastlio_code_contract.py               # FAST-LIO 接口约定检查
│       │   │   ├── test_fastlio_livox_custommsg_filter_contract.py  # Livox 消息过滤检查
│       │   │   ├── test_fastlio_map_save_contract.py           # 地图保存接口检查
│       │   │   ├── test_fastlio_mid360s_config.py              # MID360S 建图配置检查
│       │   │   ├── test_fastlio_mid360s_scan_rate.py           # 雷达扫描频率检查
│       │   │   ├── test_fastlio_mid360s_stability_profile.py   # 建图稳定性参数检查
│       │   │   ├── test_final_pose_controller_contract.py      # 终点控制器接口检查
│       │   │   ├── test_launch_logging_config.py               # 启动日志配置检查
│       │   │   ├── test_livox_driver_mount_contract.py         # Livox 安装参数检查
│       │   │   ├── test_localization_nav_launch.py             # 定位导航启动测试
│       │   │   ├── test_mapping_launch.py                      # 建图启动测试
│       │   │   ├── test_mid360s_mount_config.py                # MID360S 安装配置检查
│       │   │   ├── test_nav2_bringup_launch.py                 # Nav2 启动测试
│       │   │   ├── test_nav2_params_types.py                   # Nav2 参数类型检查
│       │   │   ├── test_navigation_package_dependencies.py     # 导航包依赖检查
│       │   │   ├── test_navigation_stack_launch.py             # 导航栈启动测试
│       │   │   ├── test_open3d_loc_init_contract.py            # 定位初始化检查
│       │   │   ├── test_open3d_loc_lost_lock_profile.py        # 定位丢失处理参数检查
│       │   │   ├── test_open3d_loc_motion_frame_contract.py    # 运动坐标系检查
│       │   │   ├── test_open3d_loc_online_nav_profile.py       # 在线导航定位参数检查
│       │   │   ├── test_open3d_loc_params.py                   # 定位参数检查
│       │   │   ├── test_pointcloud_to_laserscan_profile.py     # 点云转激光扫描参数检查
│       │   │   ├── test_pointcloud_to_nav2_map.py              # 地图转换测试
│       │   │   ├── test_rviz_topics.py                         # RViz 主题检查
│       │   │   ├── test_sensors_launch_contract.py             # 传感器启动检查
│       │   │   ├── test_target_pose_delta_monitor.py           # 目标位姿偏差监测测试
│       │   │   └── test_wait_for_tf.py                         # 坐标变换等待测试
│       │   ├── CMakeLists.txt                                  # CMake 构建规则
│       │   ├── README.md                                       # 模块使用说明
│       │   ├── final_pose_controller_plugin.xml                # 终点位姿控制器插件注册
│       │   └── package.xml                                     # ROS 包信息和依赖
│       ├── open3d_loc/                                         # Open3D 点云定位
│       │   ├── config/                                         # 配置文件
│       │   │   └── loc_param_robot.yaml                        # 机器人定位参数
│       │   ├── include/                                        # 头文件
│       │   │   ├── open3d_conversions/                         # 点云格式转换
│       │   │   │   ├── DpgtConversions.h                       # DPGT 数据类型转换
│       │   │   │   ├── RosConversions.h                        # ROS 消息转换
│       │   │   │   └── open3d_conversions.h                    # 点云格式转换接口
│       │   │   ├── open3d_loc/                                 # Open3D 点云定位
│       │   │   │   ├── interface_defaults.hpp                  # 默认接口参数
│       │   │   │   └── update_guard.hpp                        # 定位更新条件检查
│       │   │   └── open3d_registration/                        # 点云配准
│       │   │       └── open3d_registration.h                   # 点云配准接口
│       │   ├── rviz_cfg/                                       # RViz 可视化配置
│       │   │   ├── .gitignore                                  # Git 忽略规则
│       │   │   └── fastlio.rviz                                # FAST-LIO 可视化
│       │   ├── src/                                            # 源码
│       │   │   ├── open3d_conversions/                         # 点云格式转换
│       │   │   │   └── open3d_conversions.cpp                  # 点云格式转换实现
│       │   │   ├── open3d_registration/                        # 点云配准
│       │   │   │   └── open3d_registration.cpp                 # 点云配准实现
│       │   │   └── global_localization.cpp                     # 全局定位节点
│       │   ├── test/                                           # 测试用例
│       │   │   ├── interface_defaults_test.cpp                 # 默认接口测试
│       │   │   ├── open3d_registration_copy_test.cpp           # 配准数据复制测试
│       │   │   └── update_guard_test.cpp                       # 定位更新条件测试
│       │   ├── CMakeLists.txt                                  # CMake 构建规则
│       │   └── package.xml                                     # ROS 包信息和依赖
│       ├── pcd2pgm/                                            # 点云转二维栅格图
│       │   ├── .docs/                                          # 地图转换示意图
│       │   │   ├── pcd.png                                     # 输入点云示例
│       │   │   └── pgm.png                                     # 输出栅格图示例
│       │   ├── .github/                                        # 仓库自动化配置
│       │   │   ├── workflows/                                  # 自动化工作流
│       │   │   │   └── build_and_test.yml                      # 构建与测试工作流
│       │   │   ├── dependabot.yml                              # 依赖更新规则
│       │   │   └── mergify.yml                                 # 合并自动化规则
│       │   ├── config/                                         # 配置文件
│       │   │   └── pcd2pgm.yaml                                # 地图转换参数
│       │   ├── include/                                        # 头文件
│       │   │   └── pcd2pgm/                                    # 点云转二维栅格图
│       │   │       └── pcd2pgm.hpp                             # 点云转二维栅格图接口
│       │   ├── launch/                                         # ROS 启动文件
│       │   │   └── pcd2pgm_launch.py                           # 地图转换启动入口
│       │   ├── rviz/                                           # RViz 可视化配置
│       │   │   └── pcd2pgm.rviz                                # 地图转换可视化
│       │   ├── src/                                            # 源码
│       │   │   └── pcd2pgm.cpp                                 # 点云转二维栅格图实现
│       │   ├── test/                                           # 测试用例
│       │   │   └── test_pcd2pgm_launch.py                      # 点云转栅格启动测试
│       │   ├── .clang-format                                   # C++ 格式规则
│       │   ├── .clang-tidy                                     # C++ 静态检查配置
│       │   ├── .gitignore                                      # Git 忽略规则
│       │   ├── .pre-commit-config.yaml                         # 提交前检查配置
│       │   ├── CMakeLists.txt                                  # CMake 构建规则
│       │   ├── CONTRIBUTING.md                                 # 贡献指南
│       │   ├── LICENSE                                         # 开源许可
│       │   ├── README.md                                       # 模块使用说明
│       │   └── package.xml                                     # ROS 包信息和依赖
│       ├── scripts/                                            # 建图与导航脚本
│       │   ├── 2d_mapping.sh                                   # 二维建图入口
│       │   ├── 3d_mapping.sh                                   # 三维建图入口
│       │   ├── nav-core.service                                # 导航 systemd 单元
│       │   ├── nav.sh                                          # 导航启动脚本
│       │   ├── save_2d_map.sh                                  # 保存二维地图
│       │   └── save_3d_map.sh                                  # 保存三维地图
│       ├── tools/                                              # 导航辅助工具
│       │   └── __init__.py                                     # Python 包入口
│       └── .gitignore                                          # Git 忽略规则
└── Dockerfile                                                  # ROS 2 Humble 基础镜像
```

## 宿主机驱动

底盘与升降驱动保留在宿主机。这里同时收录串口、惯导、协议资料和驱动项目自带的示例与测试。目录中列出的包不一定随整机服务启动。

```text
host/ros2-ethercat/
└── src/                                                      # 源码
    ├── controller_log/                                       # 控制器日志节点
    │   ├── controller_log/                                   # 控制器日志节点
    │   │   ├── __init__.py                                   # Python 包入口
    │   │   └── log_node.py                                   # 记录控制器消息
    │   ├── resource/                                         # ROS 包索引标记
    │   │   └── controller_log                                # ROS 包索引标记
    │   ├── test/                                             # 测试用例
    │   │   ├── test_copyright.py                             # 版权声明检查
    │   │   ├── test_flake8.py                                # Python 代码风格检查
    │   │   └── test_pep257.py                                # Python 文档字符串检查
    │   ├── package.xml                                       # ROS 包信息和依赖
    │   ├── setup.cfg                                         # Python 安装路径设置
    │   └── setup.py                                          # Python 包安装和入口声明
    ├── ethercat_driver_ros2/                                 # ROS 2 EtherCAT 驱动与配套文档
    │   ├── .docker/                                          # 驱动项目的镜像配置
    │   │   ├── Dockerfile                                    # 容器镜像构建配置
    │   │   └── README.md                                     # 模块使用说明
    │   ├── .github/                                          # 仓库自动化配置
    │   │   ├── workflows/                                    # 自动化工作流
    │   │   │   ├── ci-format.yml                             # 代码格式检查
    │   │   │   ├── ci.yml                                    # 持续集成
    │   │   │   └── documentation.yml                         # 文档构建
    │   │   └── dependabot.yml                                # 依赖更新规则
    │   ├── ethercat_driver/                                  # EtherCAT 硬件驱动
    │   │   ├── include/                                      # 头文件
    │   │   │   └── ethercat_driver/                          # EtherCAT 硬件驱动
    │   │   │       ├── ethercat_driver.hpp                   # EtherCAT 硬件驱动接口
    │   │   │       └── visibility_control.h                  # 共享库符号可见性
    │   │   ├── src/                                          # 源码
    │   │   │   └── ethercat_driver.cpp                       # EtherCAT 硬件驱动实现
    │   │   ├── CMakeLists.txt                                # CMake 构建规则
    │   │   ├── ethercat_driver_plugin.xml                    # 驱动插件注册
    │   │   └── package.xml                                   # ROS 包信息和依赖
    │   ├── ethercat_driver_ros2/                             # 驱动元包及 API 文档
    │   │   ├── doxygen/                                      # API 文档生成
    │   │   │   └── Doxyfile                                  # Doxygen 配置
    │   │   ├── sphinx/                                       # 驱动文档源文件
    │   │   │   ├── _static/                                  # 文档静态资源
    │   │   │   │   └── css/                                  # 样式表
    │   │   │   │       └── custom.css                        # 文档样式
    │   │   │   ├── developer_guide/                          # 驱动开发说明
    │   │   │   │   ├── cia402_drive.rst                      # CiA 402 驱动说明
    │   │   │   │   ├── coe.rst                               # EtherCAT 上的 CANopen 通信
    │   │   │   │   └── new_plugin.rst                        # 新增插件说明
    │   │   │   ├── images/                                   # 文档图片
    │   │   │   │   └── logo-icube.png                        # ICube 标志
    │   │   │   ├── quickstart/                               # 快速入门
    │   │   │   │   ├── configuration.rst                     # 基本配置说明
    │   │   │   │   ├── installation.rst                      # 安装步骤
    │   │   │   │   └── usage.rst                             # 使用说明
    │   │   │   ├── user_guide/                               # 驱动使用指南
    │   │   │   │   ├── config_cia402_drive.rst               # CiA 402 驱动配置
    │   │   │   │   ├── config_generic_slave.rst              # 通用从站配置
    │   │   │   │   ├── config_use_case_motor_with_gear_box.rst  # 减速电机配置示例
    │   │   │   │   ├── epos4_config_with_gear_box.yaml       # EPOS4 减速电机参数示例
    │   │   │   │   └── sdo_async_com.rst                     # SDO 异步通信说明
    │   │   │   ├── Makefile                                  # 构建规则
    │   │   │   ├── conf.py                                   # Sphinx 构建配置
    │   │   │   ├── index.rst                                 # 驱动文档首页
    │   │   │   └── make.bat                                  # 文档构建批处理
    │   │   ├── CMakeLists.txt                                # CMake 构建规则
    │   │   ├── package.xml                                   # ROS 包信息和依赖
    │   │   └── requirements.txt                              # Python 依赖
    │   ├── ethercat_generic_plugins/                         # 通用从站和驱动插件
    │   │   ├── ethercat_generic_cia402_drive/                # CiA 402 通用驱动插件
    │   │   │   ├── include/                                  # 头文件
    │   │   │   │   └── ethercat_generic_plugins/             # 通用从站和驱动插件
    │   │   │   │       ├── cia402_common_defs.hpp            # CiA 402 公共定义
    │   │   │   │       └── generic_ec_cia402_drive.hpp       # CiA 402 通用驱动接口
    │   │   │   ├── src/                                      # 源码
    │   │   │   │   └── generic_ec_cia402_drive.cpp           # CiA 402 通用驱动实现
    │   │   │   ├── test/                                     # 测试用例
    │   │   │   │   ├── test_generic_ec_cia402_drive.cpp      # CiA 402 驱动测试实现
    │   │   │   │   ├── test_generic_ec_cia402_drive.hpp      # CiA 402 驱动测试接口
    │   │   │   │   └── test_load_ec_modules.cpp              # 从站模块加载测试
    │   │   │   ├── CMakeLists.txt                            # CMake 构建规则
    │   │   │   ├── ethercat_plugins.xml                      # 从站插件注册
    │   │   │   └── package.xml                               # ROS 包信息和依赖
    │   │   └── ethercat_generic_slave/                       # 通用从站插件
    │   │       ├── include/                                  # 头文件
    │   │       │   └── ethercat_generic_plugins/             # 通用从站和驱动插件
    │   │       │       └── generic_ec_slave.hpp              # 通用从站接口
    │   │       ├── src/                                      # 源码
    │   │       │   └── generic_ec_slave.cpp                  # 通用从站实现
    │   │       ├── test/                                     # 测试用例
    │   │       │   ├── test_generic_ec_slave.cpp             # 通用从站测试实现
    │   │       │   ├── test_generic_ec_slave.hpp             # 通用从站测试接口
    │   │       │   └── test_load_ec_modules.cpp              # 从站模块加载测试
    │   │       ├── CMakeLists.txt                            # CMake 构建规则
    │   │       ├── ethercat_plugins.xml                      # 从站插件注册
    │   │       └── package.xml                               # ROS 包信息和依赖
    │   ├── ethercat_interface/                               # 主站和从站通信接口
    │   │   ├── include/                                      # 头文件
    │   │   │   └── ethercat_interface/                       # 主站和从站通信接口
    │   │   │       ├── ec_master.hpp                         # EtherCAT 主站接口
    │   │   │       ├── ec_pdo_channel_manager.hpp            # 过程数据通道管理
    │   │   │       ├── ec_sdo_manager.hpp                    # SDO 服务数据管理
    │   │   │       ├── ec_slave.hpp                          # 从站接口
    │   │   │       └── ec_sync_manager.hpp                   # 同步管理
    │   │   ├── src/                                          # 源码
    │   │   │   └── ec_master.cpp                             # EtherCAT 主站实现
    │   │   ├── test/                                         # 测试用例
    │   │   │   └── test_ec_pdo_channel_manager.cpp           # 过程数据通道测试
    │   │   ├── CMakeLists.txt                                # CMake 构建规则
    │   │   └── package.xml                                   # ROS 包信息和依赖
    │   ├── ethercat_manager/                                 # EtherCAT 通信管理
    │   │   ├── include/                                      # 头文件
    │   │   │   └── ethercat_manager/                         # EtherCAT 通信管理
    │   │   │       ├── data_convertion_tools.hpp             # 数据类型转换
    │   │   │       ├── ec_master_async.hpp                   # 异步主站接口
    │   │   │       └── ec_master_async_io.hpp                # 异步主站读写
    │   │   ├── src/                                          # 源码
    │   │   │   └── ethercat_sdo_srv_server.cpp               # SDO 请求服务端
    │   │   ├── CMakeLists.txt                                # CMake 构建规则
    │   │   └── package.xml                                   # ROS 包信息和依赖
    │   ├── ethercat_msgs/                                    # EtherCAT 服务定义
    │   │   ├── srv/                                          # ROS 服务接口
    │   │   │   ├── GetSdo.srv                                # 读取 SDO
    │   │   │   └── SetSdo.srv                                # 写入 SDO
    │   │   ├── CMakeLists.txt                                # CMake 构建规则
    │   │   └── package.xml                                   # ROS 包信息和依赖
    │   ├── .gitignore                                        # Git 忽略规则
    │   ├── .pre-commit-config.yaml                           # 提交前检查配置
    │   ├── CONTRIBUTING.md                                   # 贡献指南
    │   ├── INSTALL.md                                        # 安装说明
    │   ├── LICENSE                                           # 开源许可
    │   └── README.md                                         # 模块使用说明
    ├── ros2_rs485/                                           # RS-485 通信节点
    │   ├── resource/                                         # ROS 包索引标记
    │   │   └── ros2_rs485                                    # ROS 包索引标记
    │   ├── ros2_rs485/                                       # RS-485 通信节点
    │   │   ├── __init__.py                                   # Python 包入口
    │   │   └── rs485_interface_node.py                       # RS-485 串口接口
    │   ├── test/                                             # 测试用例
    │   │   ├── test_copyright.py                             # 版权声明检查
    │   │   ├── test_flake8.py                                # Python 代码风格检查
    │   │   └── test_pep257.py                                # Python 文档字符串检查
    │   ├── package.xml                                       # ROS 包信息和依赖
    │   ├── setup.cfg                                         # Python 安装路径设置
    │   └── setup.py                                          # Python 包安装和入口声明
    ├── serial-ros2/                                          # ROS 2 串口库
    │   ├── images/                                           # 文档图片
    │   │   └── install_Serial_ubuntu.png                     # Ubuntu 安装示意
    │   ├── include/                                          # 头文件
    │   │   └── serial/                                       # 串口库
    │   │       ├── impl/                                     # 平台适配
    │   │       │   ├── unix.h                                # Unix 串口接口
    │   │       │   └── win.h                                 # Windows 串口接口
    │   │       ├── serial.h                                  # 串口库接口
    │   │       └── v8stdint.h                                # 整数类型兼容定义
    │   ├── src/                                              # 源码
    │   │   ├── impl/                                         # 平台适配
    │   │   │   ├── list_ports/                               # 串口枚举
    │   │   │   │   ├── list_ports_linux.cc                   # Linux 串口枚举
    │   │   │   │   ├── list_ports_osx.cc                     # macOS 串口枚举
    │   │   │   │   └── list_ports_win.cc                     # Windows 串口枚举
    │   │   │   ├── unix.cc                                   # Unix 串口实现
    │   │   │   └── win.cc                                    # Windows 串口实现
    │   │   └── serial.cc                                     # 串口库实现
    │   ├── CMakeLists.txt                                    # CMake 构建规则
    │   ├── Makefile                                          # 构建规则
    │   ├── README.md                                         # 模块使用说明
    │   ├── README.pdf                                        # 串口库使用说明
    │   └── package.xml                                       # ROS 包信息和依赖
    ├── tc_motor_pkg/                                         # 电机与底盘控制
    │   ├── config/                                           # 配置文件
    │   │   ├── KINCO.yaml                                    # 电机驱动参数
    │   │   ├── config.rviz                                   # 机器人模型显示配置
    │   │   ├── controllers.yaml                              # ROS 2 控制器参数
    │   │   ├── kinco_FD125_left.yaml                         # 左侧 FD125 驱动参数
    │   │   ├── kinco_FD125_right.yaml                        # 右侧 FD125 驱动参数
    │   │   ├── kinco_MD.yaml                                 # 电机驱动参数
    │   │   ├── tc200e.yaml                                   # 电机驱动参数
    │   │   └── tc300e.yaml                                   # 电机驱动参数
    │   ├── description/                                      # 电机与控制接口描述
    │   │   ├── config/                                       # 配置文件
    │   │   │   └── motor_drive.config.xacro                  # 电机驱动参数宏
    │   │   └── ros2_control/                                 # ROS 2 硬件接口描述
    │   │       └── motor_driver.control.xacro                # 电机控制接口宏
    │   ├── launch/                                           # ROS 启动文件
    │   │   ├── display_robot.launch.py                       # 机器人模型显示入口
    │   │   └── tc_drive.launch.py                            # 电机驱动启动入口
    │   ├── motors/                                           # 电机参数
    │   │   └── tc20e_80.yaml                                 # 电机驱动参数
    │   ├── resource/                                         # ROS 包索引标记
    │   │   └── tc_motor_pkg                                  # ROS 包索引标记
    │   ├── scripts/                                          # 驱动诊断工具
    │   │   └── troubleshoot.sh                               # 故障诊断脚本
    │   ├── src/                                              # 源码
    │   │   ├── controller_logger.py                          # 控制器日志工具
    │   │   ├── diff_drive_keyboard_control.py                # 差速底盘键盘控制
    │   │   └── start_micro_ros.py                            # micro-ROS 启动工具
    │   ├── tc_motor_pkg/                                     # 电机与底盘控制
    │   │   ├── __init__.py                                   # Python 包入口
    │   │   ├── keyboard_input_node.py                        # 键盘输入节点
    │   │   └── station_control_node.py                       # 站点控制节点
    │   ├── test/                                             # 测试用例
    │   │   ├── gpio.py                                       # GPIO 测试
    │   │   ├── pisition_control copy.py                      # 位置控制测试副本
    │   │   ├── pisition_control.py                           # 位置控制测试
    │   │   ├── python3 diagnose_control.py                   # 控制诊断脚本
    │   │   └── velocities_control_node.py                    # 速度控制测试
    │   ├── urdf/                                             # 机器人结构描述
    │   │   ├── robot.gv                                      # 机器人关节拓扑图源文件
    │   │   ├── robot.pdf                                     # 机器人关节拓扑图
    │   │   ├── robot.urdf                                    # 机器人连杆和关节定义
    │   │   └── robot.xacro                                   # 机器人模型宏
    │   ├── package.xml                                       # ROS 包信息和依赖
    │   ├── setup.cfg                                         # Python 安装路径设置
    │   └── setup.py                                          # Python 包安装和入口声明
    ├── twist_stamper/                                        # 速度消息与时间戳转换
    │   ├── launch/                                           # ROS 启动文件
    │   │   └── twist_stamper.launch.py                       # 速度转换节点启动
    │   ├── resource/                                         # ROS 包索引标记
    │   │   └── twist_stamper                                 # ROS 包索引标记
    │   ├── test/                                             # 测试用例
    │   │   ├── test_copyright.py                             # 版权声明检查
    │   │   ├── test_flake8.py                                # Python 代码风格检查
    │   │   └── test_pep257.py                                # Python 文档字符串检查
    │   ├── twist_stamper/                                    # 速度消息与时间戳转换
    │   │   ├── __init__.py                                   # Python 包入口
    │   │   ├── twist_stamper.py                              # 为速度消息添加时间戳
    │   │   └── twist_unstamper.py                            # 将带时间戳的消息转换为普通速度消息
    │   ├── .gitignore                                        # Git 忽略规则
    │   ├── CHANGELOG.rst                                     # 版本变更记录
    │   ├── CONTRIBUTING.md                                   # 贡献指南
    │   ├── LICENSE                                           # 开源许可
    │   ├── README.md                                         # 模块使用说明
    │   ├── package.xml                                       # ROS 包信息和依赖
    │   ├── setup.cfg                                         # Python 安装路径设置
    │   └── setup.py                                          # Python 包安装和入口声明
    ├── vda5050/                                              # VDA 5050 协议参考资料
    │   ├── assets/                                           # 协议图示和图源
    │   │   ├── VDA.png                                       # VDA 标志
    │   │   ├── action_state_transition.png                   # 动作状态转换图
    │   │   ├── concept_DTS.png                               # 调度系统概念图
    │   │   ├── coordinate_system_vehicle_map.png             # 车辆与地图坐标系
    │   │   ├── coordinate_system_vehicle_orientation.png     # 车辆朝向示意
    │   │   ├── csagv.png                                     # 控制系统与车辆示意
    │   │   ├── driving_route_horizon.png                     # 行驶路线与前瞻段
    │   │   ├── edges_with_corridors.png                      # 路段与通行走廊
    │   │   ├── graph_representation_transmission.png         # 路径图传输示意
    │   │   ├── handling_multiple_actions.png                 # 多动作处理流程
    │   │   ├── handling_multiple_actions_UML.md              # 多动作处理图源
    │   │   ├── information_flow_VDA5050.png                  # 协议信息流
    │   │   ├── information_flow_VDA5050_UML.md               # 信息流图源
    │   │   ├── logo.png                                      # 协议标志
    │   │   ├── map_distribution_process.png                  # 地图分发流程
    │   │   ├── map_distribution_process_UML.md               # 地图分发图源
    │   │   ├── order_information_state_topic.png             # 订单和状态主题
    │   │   ├── process_cancel_order.png                      # 订单取消流程
    │   │   ├── process_cancel_order_UML.md                   # 订单取消图源
    │   │   ├── process_order_update.png                      # 订单更新流程
    │   │   ├── process_order_update_UML.md                   # 订单更新图源
    │   │   ├── states_during_order_handling.png              # 订单处理状态
    │   │   ├── update_order_extension.png                    # 订单扩展示意
    │   │   └── vdma.png                                      # VDMA 标志
    │   ├── json_schemas/                                     # 消息字段约束
    │   │   ├── connection.schema                             # 连接状态
    │   │   ├── factsheet.schema                              # 设备参数
    │   │   ├── instantActions.schema                         # 即时动作
    │   │   ├── order.schema                                  # 订单
    │   │   ├── state.schema                                  # 运行状态
    │   │   └── visualization.schema                          # 可视化数据
    │   ├── .gitignore                                        # Git 忽略规则
    │   ├── LICENSE.txt                                       # 开源许可
    │   ├── README.md                                         # 模块使用说明
    │   ├── VDA5050_EN.md                                     # 英文协议
    │   └── VDA5050_ZH_CN.md                                  # 简体中文协议
    ├── vda5050_bridge/                                       # ROS 2 与 MQTT 桥接
    │   ├── resource/                                         # ROS 包索引标记
    │   │   └── vda5050_bridge                                # ROS 包索引标记
    │   ├── test/                                             # 测试用例
    │   │   ├── ros2_to_mqtt.py                               # ROS 2 至 MQTT 转发测试
    │   │   ├── subscriber_test.py                            # 订阅端测试
    │   │   ├── test_copyright.py                             # 版权声明检查
    │   │   ├── test_flake8.py                                # Python 代码风格检查
    │   │   └── test_pep257.py                                # Python 文档字符串检查
    │   ├── vda5050_bridge/                                   # ROS 2 与 MQTT 桥接
    │   │   ├── __init__.py                                   # Python 包入口
    │   │   ├── mqtt_bridge.py                                # MQTT 桥接节点
    │   │   └── mqtt_bridge（复件）.py                        # 桥接节点历史副本
    │   ├── package.xml                                       # ROS 包信息和依赖
    │   ├── setup.cfg                                         # Python 安装路径设置
    │   └── setup.py                                          # Python 包安装和入口声明
    ├── vda5050_msgs/                                         # VDA 5050 消息
    │   ├── msg/                                              # ROS 消息定义
    │   │   ├── Order.msg                                     # 订单消息
    │   │   └── State.msg                                     # 状态消息
    │   ├── CMakeLists.txt                                    # CMake 构建规则
    │   └── package.xml                                       # ROS 包信息和依赖
    ├── yesense_interface/                                    # Yesense 传感器消息
    │   ├── msg/                                              # ROS 消息定义
    │   │   ├── AttitudeAllData.msg                           # 完整姿态数据
    │   │   ├── AttitudeMinAhrs.msg                           # 航姿参考数据
    │   │   ├── AttitudeMinVru.msg                            # 垂直参考数据
    │   │   ├── EulerAngle.msg                                # 欧拉角
    │   │   ├── EulerOnly.msg                                 # 欧拉角独立消息
    │   │   ├── GnssPos.msg                                   # 卫星定位信息
    │   │   ├── ImuData.msg                                   # 惯性测量数据
    │   │   ├── ImuDataTenAxis.msg                            # 十轴传感器数据
    │   │   ├── NavAll.msg                                    # 完整导航数据
    │   │   ├── NavMin.msg                                    # 精简导航数据
    │   │   ├── NavMinUtc.msg                                 # 含 UTC 的精简导航数据
    │   │   ├── NavStatus.msg                                 # 导航状态
    │   │   ├── PosOnly.msg                                   # 位置消息
    │   │   ├── Pressure.msg                                  # 气压
    │   │   ├── Quat.msg                                      # 四元数
    │   │   ├── RobotLord.msg                                 # 机器人惯导数据
    │   │   ├── SampleTimestamp.msg                           # 采样时间戳
    │   │   ├── SensorTemp.msg                                # 传感器温度
    │   │   ├── ThreeAxis.msg                                 # 三轴数据
    │   │   ├── Tid.msg                                       # 数据标识
    │   │   ├── Utc.msg                                       # UTC 时间
    │   │   └── Vel.msg                                       # 速度
    │   ├── CMakeLists.txt                                    # CMake 构建规则
    │   └── package.xml                                       # ROS 包信息和依赖
    └── yesense_std_ros2/                                     # Yesense 惯导驱动
        ├── config/                                           # 配置文件
        │   └── yesense_config.yaml                           # 惯导设备参数
        ├── launch/                                           # ROS 启动文件
        │   └── yesense_node.launch.py                        # 惯导节点启动
        ├── src/                                              # 源码
        │   ├── serial/                                       # 串口库
        │   │   └── include/                                  # 头文件
        │   │       └── serial/                               # 串口库
        │   │           ├── impl/                             # 平台适配
        │   │           │   ├── unix.h                        # Unix 串口接口
        │   │           │   └── win.h                         # Windows 串口接口
        │   │           ├── serial.h                          # 串口库接口
        │   │           └── v8stdint.h                        # 整数类型兼容定义
        │   ├── yesense_decoder.cpp                           # 惯导数据解码实现
        │   ├── yesense_decoder.h                             # 惯导数据解码接口
        │   ├── yesense_decoder_comm.h                        # 解码公共定义
        │   ├── yesense_node.cpp                              # 惯导驱动节点
        │   ├── yesense_node_subscriber_example.cpp           # 惯导订阅示例
        │   ├── yesense_std_out_decoder.cpp                   # 标准输出数据解码实现
        │   └── yesense_std_out_decoder.h                     # 标准输出数据解码接口
        ├── CMakeLists.txt                                    # CMake 构建规则
        └── package.xml                                       # ROS 包信息和依赖
```

## 旧版巡检入口

旧桌面入口调用 `motion_homing923.py`。对照新版流程时，分别查看 `apps/inspection_manager/` 下的 `core/`、`motion/`、`clients/` 和 `processing/`。

```text
host/mo/
├── .env.example                   # 机器人环境变量模板
├── README.md                      # 模块使用说明
├── motion_homing923.py            # 旧版巡检流程、导航、升降和拍摄调度
├── nav_icon.png                   # 旧版桌面图标
├── navigation-app.desktop         # 旧版桌面快捷方式
├── shenzhen_exhibition.yaml       # 旧版深圳展厅点位
├── start_navigation_app_9_19.sh   # 旧版巡检启动脚本
├── voice_client.py                # 旧版语音请求
├── voice_tts_node.py              # 接收语音文本，合成并播放
├── wechat_client.py               # 旧版企业微信推送
└── wechat_push2.yaml              # 旧版消息推送配置
```

## 旧版相机服务

保留旧程序供对照和回退。`inspection_vision` 是相对符号链接，只列一次。新版相机控制和视觉识别由两个独立服务承担。

```text
host/inspection_robot/
├── config/                               # 配置文件
│   └── app.yaml.example                  # 旧版相机与服务参数模板
├── scripts/                              # 网页和打包脚本
│   ├── build_nuitka.sh                   # Nuitka 构建脚本
│   ├── build_nuitka_onefile.sh           # Nuitka 单文件打包
│   ├── build_nuitka_protect.sh           # Nuitka 保护版打包
│   ├── camera_web.py                     # 旧版相机网页启动脚本
│   └── nuitka_entry.py                   # 打包程序入口
├── src/                                  # 源码
│   └── inspection_robot/                 # 旧版相机与识别服务
│       ├── camera_web/                   # 相机调试网页
│       │   ├── templates/                # 网页模板
│       │   │   └── index.html            # 相机操作页面
│       │   ├── __init__.py               # Python 包入口
│       │   ├── app.py                    # 相机网页应用
│       │   └── stream.py                 # 相机视频流
│       ├── __init__.py                   # Python 包入口
│       ├── app.py                        # 旧版服务主逻辑
│       ├── app_logger.py                 # 旧版日志配置
│       ├── client.py                     # 旧版请求客户端
│       ├── config.py                     # 旧版相机和服务配置
│       ├── hik_camera.py                 # 海康相机接口
│       ├── interface.py                  # 旧版服务接口
│       ├── motion.py                     # 旧版导航、升降及预置点检测编排
│       ├── pelco_d.py                    # Pelco-D 协议处理
│       ├── utils.py                      # 旧版公共工具
│       ├── vision_adapter.py             # 旧版程序调用视觉模块的适配层
│       └── visual_servo.py               # 旧版视觉伺服
├── test/                                 # 测试用例
│   ├── test_app_detect_mode.py           # 检测模式选择测试
│   ├── test_app_logger.py                # 应用日志测试
│   ├── test_app_shutdown.py              # 服务退出测试
│   ├── test_client.py                    # 客户端测试
│   ├── test_hik_camera.py                # 海康相机接口测试
│   ├── test_inspect_point.py             # 单点巡检测试
│   ├── test_launch_zmq.py                # ZeroMQ 启动测试
│   ├── test_logging.py                   # 日志输出测试
│   ├── test_motion.py                    # 云台动作逻辑测试
│   ├── test_pelco_d.py                   # 云台协议测试
│   ├── test_timing.py                    # 计时逻辑测试
│   └── test_utils.py                     # 工具函数测试
├── .gitignore                            # Git 忽略规则
├── .python-version                       # Python 版本声明
├── README.md                             # 模块使用说明
├── inspection_vision                     # → ../../services/yolo（兼容旧程序的符号链接）
├── launch.sh                             # 旧版服务启动入口
├── package-lock.json                     # npm 依赖锁定
├── package.json                          # npm 项目元数据
├── pyproject.toml                        # Python 项目和依赖声明
├── requirements.txt                      # Python 依赖
└── uv.lock                               # uv 依赖锁定
```

## 运行数据

整机部署时，`.env` 中的 `DATA_ROOT` 指定宿主机数据目录，模板值为 `/mnt/nvme2t/inspection_chassis/data`。以下按默认配置展示，带尖括号的内容会替换为实际编号或时间。日期格式为 `YYYYMMDD`。

```text
data/
├── results/
│   ├── active.json                              # 当前任务标记，正常结束后移除
│   └── YYYYMMDD/<task_id>/
│       ├── task.json                            # 任务参数、机器人和现场
│       ├── summary.json                         # 最终状态与每次拍摄的记录
│       └── <preset>/<request_id>_result.json    # 单次响应和阈值判断
├── vision/
│   ├── detected/YYYYMMDD/<时间戳>_detected.jpg  # 标注图
│   ├── data/YYYYMMDD/<时间戳>_data.json         # 三阶段检测结果
│   └── raw/YYYYMMDD/                            # 视觉输入图，默认关闭
├── images/YYYYMMDD/<task_id>/<request_id>_raw.jpg  # 相机原图，默认关闭
├── tools/
│   ├── points/2.yaml                            # 导航点位草稿
│   └── photos/                                  # 调试抓拍
└── logs/
    ├── manager/app.log                          # 主程序日志
    └── control/app.log                          # 控制服务日志
```

查某次读数时，先打开任务的 `summary.json`，根据 `records[].file` 找到单次结果，再按 `response.artifacts` 中的相对路径到 `vision/` 查找标注图和识别文件。独立部署 YOLO 时，视觉输出位于 `services/yolo/result/`。

新增、移动或删除仓库文件时，请同步更新相应目录树。如果一级目录或服务职责有变化，也请更新[首页概览](../README.md)。
