# Inspection Vision（Jetson Docker Compose）

本目录是巡检机器人三阶段 YOLO 视觉检测服务：

1. `m1.pt` 检测仪表区域。
2. `m2.pt` 在仪表区域内检测屏幕。
3. `m3.pt` 在屏幕区域内检测字符。
4. 字符按位置组合为读数，并通过 ZeroMQ 返回结果。

部署目标为 Jetson AGX Orin（JetPack 6.2.1、L4T R36.4.x）。使用 NVIDIA 官方 `nvcr.io/nvidia/pytorch:25.05-py3-igpu` ARM64 镜像，复用内置的 PyTorch、CUDA、cuDNN 和 OpenCV。

以下说明用于机器人上的独立视觉部署。整机部署请使用[仓库根目录的 Compose](../../compose.yaml)，按[部署与回退](../../docs/deployment.md)操作。整机模式仅监听 `127.0.0.1:8092`，结果写入 `${DATA_ROOT}/vision/`。两种部署方式共用容器名和端口，请勿同时启动。

## 目录

```text
services/yolo/
├── config/                 # 模型、类别和推理配置（挂载）
├── resource/               # m1.pt、m2.pt、m3.pt（只读挂载）
├── result/                 # 标注图和 JSON 输出
├── scripts/zmq_client.py   # 单张图片 ZeroMQ 测试客户端
├── src/                    # Python 源码（只读挂载）
├── tests/                  # 单元测试
├── Dockerfile.jetson       # JetPack 6.2.1 ARM64 镜像
├── compose.yaml            # 服务定义、挂载、日志和重启策略
└── requirements-jetson.txt
```

源码、配置、模型和测试图片均不写入镜像。容器内路径如下：

| 宿主机 | 容器 | 权限 |
| --- | --- | --- |
| `./src` | `/app/src` | 只读 |
| `./config` | `/app/config` | 只读 |
| `./resource` | `/app/resource` | 只读 |
| `./scripts` | `/app/scripts` | 只读 |
| `./result` | `/app/result` | 读写 |

## 构建和启动

机器人使用 Ubuntu 22.04 的 `docker.io` 和 NVIDIA 容器运行时。若缺少 Compose 和 Buildx 插件，执行 `sudo apt install docker-compose-v2 docker-buildx`。以下命令在机器人部署目录执行，服务名为 `vision`，容器名为 `inspection-vision`。

```bash
cd /mnt/nvme2t/inspection_chassis/services/yolo
docker compose config -q
docker compose build vision   # 首次部署或修改 Dockerfile、依赖时执行
docker compose up -d vision
docker compose ps
docker compose logs -f vision
```

默认使用清华 PyPI 镜像。如需使用官方 PyPI：

```bash
docker compose build --build-arg PIP_INDEX_URL=https://pypi.org/simple vision
```

## 日常操作

```bash
docker compose restart vision  # 修改源码、模型或推理配置后重新加载
docker compose up -d vision    # 修改 compose.yaml 后应用配置，或启动已有镜像
docker compose down            # 停止并移除容器，保留宿主机 result 目录
```

Docker 服务随系统启动，`restart: unless-stopped` 让运行中的容器在重启后自动恢复。手动停止或移除容器后，需再次执行 `docker compose up -d vision`。退出日志查看不会停止服务。

## 测试

运行单元测试（只在临时容器内挂载测试目录）：

```bash
docker compose run --rm --no-deps -T -v "$PWD/tests:/app/tests:ro" vision \
  python -m unittest discover -s /app/tests -v
```

在机器人上用一张图片请求运行中的服务（将图片路径换为实际路径）：

```bash
docker compose run --rm --no-deps -T -v /path/to/meter.jpg:/tmp/meter.jpg:ro vision \
  python /app/scripts/zmq_client.py /tmp/meter.jpg
```

客户端打印识别结果，服务将标注图和 JSON 保存至 `result/`。

## ZeroMQ 协议

独立部署时服务监听：

```text
tcp://0.0.0.0:8092
```

机器人本机客户端连接：

```text
tcp://127.0.0.1:8092
```

8092 直接对传入图片执行三阶段 YOLO 识别。将图片编码为 Base64 后放入 `image` 字段。需要机器人先拍照时，请调用[控制服务 8091](../../docs/architecture.md#8091-与-8092)。

```json
{
  "action": "inspect",
  "preset_point": "1-1",
  "image": "Base64编码后的图片"
}
```

只传 `image` 时默认执行 `inspect`。可附加 `preset_point` 标记图片，传入 `task_id` 或 `request_id` 可关联任务记录和输出文件。服务拒绝未定义的请求字段。就绪检查使用 `{"action":"hardware_self_test"}`，无需图片。

响应示例：

```json
{
  "code": 0,
  "message": "ok",
  "data": [
    {
      "position": "1-1-1",
      "value": 28.5,
      "bbox": [100, 80, 240, 130]
    }
  ],
  "preset_point": "1-1",
  "elapsed_ms": 52.3
}
```

`data` 保持 `server-master` 中 `MeterResponse` 所使用的 `position/value/bbox` 结构。响应还包含完整的 `result` 检测树，用于核对各阶段的检测结果。

## 当前推理参数

配置文件为 `config/app.yaml`：

```yaml
runtime:
  device: cuda:0
```

仅显式配置运行设备。YOLO 调用固定传入 `iou=0.5`，不显式传入
`imgsz` 和 `half`，保持与机器人原代码相同的 Ultralytics 默认行为。
当前三个权重中保存的尺寸为：`m1.pt=640`、`m2.pt=640`、`m3.pt=160`；
不传 `imgsz` 可分别沿用模型自身参数。不传 `half` 时默认为 `False`
（FP32）。单次请求处理一张图片。
