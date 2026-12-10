# YOLO 容器开发交接

本仓库维护深圳巡检底盘。张甑宜负责 ROS 2 导航，同事负责三阶段 YOLO 仪表读数。YOLO 可以用图片输入独立开发和验证。两部分各自通过测试后，再共同确定与巡检流程的接口和部署方式。

## 工作目录

从仓库根目录打开 Codex。YOLO 的工作范围是根目录下的 [services/yolo](services/yolo/)。

| 位置 | 用途 |
| --- | --- |
| services/yolo/inspection_vision/src/inspection_vision | 推理入口、模型流水线、后处理和绘图 |
| services/yolo/inspection_vision/config | 三个模型的路径、类别和阈值 |
| services/yolo/inspection_vision/resource | 三份实车模型权重 |
| services/yolo/inspection_vision/tests | 配置、模型流水线、后处理和工具测试 |
| services/yolo/Dockerfile | YOLO 分支要新增的镜像构建入口 |

三个模型依次定位仪表框、屏幕和字符，权重分别为 `m1.pt`、`m2.pt`、`m3.pt`。模型相对路径以 `inspection_vision/config/app.yaml` 所在目录为基准。巡检宿主机程序的 `host/inspection_robot/inspection_vision` 指向同一份源代码，兼容现有导入路径。阶段内直接在 `services/yolo` 下编辑源代码。导航在 `services/navigation` 单独维护。

## 分支与合并

项目基线进入 `main` 后，两人从同一个 `origin/main` 建立各自的功能分支。YOLO 使用 `feat/yolo`，导航使用 `feat/navigation`。

```bash
git fetch origin
git switch -c feat/yolo origin/main
```

以上命令供 YOLO 负责人首次创建分支。分支已经存在时切换到现有分支。导航负责人在自己的工作区创建并使用 `feat/navigation`。把日常开发提交到各自分支。各自功能完成并验证后，分别向 `main` 发起拉取请求，审查后合并。需要调整 `host/` 或 `deploy/` 里的共同配置时，两人先核对变更。

## 本阶段验收

1. 在 YOLO 分支完善独立 Dockerfile 和运行说明。在已有 Python 环境中，可以先按下面的入口跑测试和单张图片。
2. 用一批固定的仪表图片核对三阶段输出。保留验收用的样例和预期读值，记录镜像与模型版本。
3. 实车目标是 Jetson AGX Orin，CPU 平台为 `linux/arm64`，现场是 JetPack 6.2.1。选择兼容的 GPU 推理环境，并在 Jetson 上确认 GPU 推理、读值和耗时。桌面机可先用 CPU 验证流程。

在仓库根目录运行下列命令。把最后一行的图片路径替换为可用的样例。

```bash
cd services/yolo/inspection_vision
python -m pip install -e .
python -m unittest discover -s tests
python -m inspection_vision.cli /path/to/meter.jpg --config config/app.yaml
```

命令行输出 JSON。`values` 是整理后的读值，`raw_values` 是原始识别结果，`meters` 包含检测结构。镜像、测试和命令行输出通过后，再与导航负责人讨论巡检接口。

- [YOLO 使用说明](services/yolo/inspection_vision/README.md)
- [实车来源与资产校验值](UPSTREAMS.md)
