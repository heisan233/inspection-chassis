# YOLO 容器开发交接

本仓库维护深圳巡检底盘。张甑宜负责 ROS 2 导航，同事负责三阶段 YOLO 仪表读数。YOLO 可以用图片输入独立开发和验证。两部分各自通过测试后，再共同确定与巡检流程的接口和部署方式。

## 工作目录

从仓库根目录打开 Codex。YOLO 的工作范围是根目录下的 [services/yolo](services/yolo/)。

| 位置 | 用途 |
| --- | --- |
| services/yolo/src/inspection_vision | 推理入口、模型流水线、后处理和绘图 |
| services/yolo/config | 三个模型的路径、类别和阈值 |
| services/yolo/resource | 三份实车模型权重 |
| services/yolo/tests | 配置、模型流水线、后处理和工具测试 |
| services/yolo/Dockerfile.jetson | Jetson 视觉镜像构建入口 |

三个模型依次定位仪表框、屏幕和字符，权重分别为 `m1.pt`、`m2.pt`、`m3.pt`。模型相对路径以 `services/yolo/config/app.yaml` 所在目录为基准。`host/inspection_robot/inspection_vision` 仅兼容旧版程序。新控制服务通过 ZMQ 8092 调用视觉服务，见[整机接口](docs/architecture.md)。

## 分支与合并

项目基线进入 `main` 后，两人从同一个 `origin/main` 建立各自的功能分支。YOLO 使用 `feat/yolo`，导航使用 `feat/navigation`。

```bash
git fetch origin
git switch -c feat/yolo origin/main
```

以上命令供 YOLO 负责人首次创建分支。分支已经存在时切换到现有分支。导航负责人在自己的工作区创建并使用 `feat/navigation`。把日常开发提交到各自分支。各自功能完成并验证后，分别向 `main` 发起拉取请求，审查后合并。需要调整 `host/` 或 `deploy/` 里的共同配置时，两人先核对变更。

## 本阶段验收

在巡检机器人 Jetson AGX Orin（JetPack 6.2.1、ARM64）上验收。以下命令使用整机 Compose，要求已按[部署说明](docs/deployment.md)构建镜像并启动视觉服务。将图片路径换成机器人上已有的仪表图片。

```bash
cd /mnt/nvme2t/inspection_chassis
docker compose run --rm --no-deps -T -v "$PWD/services/yolo/tests:/app/tests:ro" vision \
  python -m unittest discover -s /app/tests -v
docker compose run --rm --no-deps -T -v /path/to/meter.jpg:/tmp/meter.jpg:ro vision \
  python /app/scripts/zmq_client.py /tmp/meter.jpg
```

客户端直接向视觉服务发送图片，不触发相机或云台动作。核对响应中的 `code`、`data`、`result` 和 `elapsed_ms`，并检查 `${DATA_ROOT}/vision/` 中的标注图和识别记录。用固定样例比对预期读数，记录镜像、模型版本和 GPU 推理耗时。

- [YOLO 使用说明](services/yolo/README.md)
- [实车来源与资产校验值](UPSTREAMS.md)
