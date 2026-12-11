# Inspection Vision（PC Docker）

本目录是巡检机器人三阶段 YOLO 视觉检测服务的 PC 开发版本：

1. `m1.pt` 检测仪表区域。
2. `m2.pt` 在仪表区域内检测屏幕。
3. `m3.pt` 在屏幕区域内检测字符。
4. 字符按位置组合为读数，并通过 ZeroMQ 返回结果。

当前镜像面向 `linux/amd64` PC 和 NVIDIA GPU。Jetson 机器人是 `linux/arm64`，后续应使用独立的 Jetson Dockerfile 重新构建，不能直接复制本镜像运行。

同一份服务代码也提供 Jetson AGX Orin 部署文件。机器人当前为 JetPack 6.2.1、L4T R36.4.x，使用 NVIDIA 官方 `nvcr.io/nvidia/pytorch:25.05-py3-igpu` ARM64 镜像。该镜像已包含 Jetson 对应的 PyTorch、CUDA 和 cuDNN，`requirements-jetson.txt` 不再安装 PC 版 PyTorch wheel。

## 目录

```text
vision-master/
├── config/                 # 模型、类别和推理配置（挂载）
├── resource/               # m1.pt、m2.pt、m3.pt（只读挂载）
├── result/                 # 标注图和 JSON 输出
├── scripts/zmq_client.py   # 单张图片 ZeroMQ 测试客户端
├── src/                    # Python 源码（只读挂载）
├── tests/                  # 单元测试
├── Dockerfile.pc           # PC amd64 镜像
├── Dockerfile.jetson       # JetPack 6.2.1 ARM64 镜像
├── compose.pc.yaml
├── compose.jetson.yaml
├── launch.jetson.sh        # 无 Compose 环境的 Jetson 启停脚本
└── requirements-pc.txt

../test_images/             # 测试图片（只读挂载）
```

源码、配置、模型和测试图片均不写入镜像。容器内路径如下：

| 宿主机 | 容器 | 权限 |
| --- | --- | --- |
| `vision-master/src` | `/app/src` | 只读 |
| `vision-master/config` | `/app/config` | 只读 |
| `vision-master/resource` | `/app/resource` | 只读 |
| `test_images` | `/app/test_images` | 只读 |
| `vision-master/result` | `/app/result` | 读写 |

## 构建和启动

前置条件：Docker、Docker Compose、NVIDIA 驱动和 NVIDIA Container Toolkit 已正常安装。

```bash
cd /home/lxp/VSCode/HKC_robot/vision-master
docker compose -f compose.pc.yaml build
docker compose -f compose.pc.yaml up -d
docker compose -f compose.pc.yaml logs -f vision
```

默认使用清华 PyPI 镜像加速依赖下载。如需使用官方 PyPI：

```bash
docker compose -f compose.pc.yaml build \
  --build-arg PIP_INDEX_URL=https://pypi.org/simple
```

停止服务：

```bash
docker compose -f compose.pc.yaml down
```

修改 `src/`、`config/` 或替换 `resource/` 中的模型后不需要重建镜像，只需重启容器：

```bash
docker compose -f compose.pc.yaml restart vision
```

只有修改 `requirements-pc.txt` 或 `Dockerfile.pc` 时才需要重新构建镜像。

## 测试图片

将图片放入：

```text
/home/lxp/VSCode/HKC_robot/test_images/
```

例如图片名为 `meter.jpg`，发送 ZeroMQ 请求：

```bash
cd /home/lxp/VSCode/HKC_robot/vision-master
docker compose -f compose.pc.yaml exec -T vision \
  python /app/scripts/zmq_client.py /app/test_images/meter.jpg
```

也可以绕过 ZeroMQ，直接测试检测流水线：

```bash
docker compose -f compose.pc.yaml run --rm --no-deps vision \
  python -m inspection_vision.cli /app/test_images/meter.jpg \
  --config /app/config/app.yaml
```

检测生成的标注图和 JSON 位于 `vision-master/result/`。

## ZeroMQ 协议

服务监听：

```text
tcp://0.0.0.0:8092
```

PC 宿主机客户端连接：

```text
tcp://127.0.0.1:8092
```

图片以 Base64 放在原 JSON 协议的 `image` 字段中，并兼容原有的 `action`、`preset_point` 和 `detect_mode`：

```json
{
  "action": "inspect",
  "preset_point": "1-1",
  "detect_mode": "VISION",
  "image": "Base64编码后的图片"
}
```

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

`data` 保持 `server-master` 中 `MeterResponse` 所使用的 `position/value/bbox` 结构。响应还包含完整的 `result` 检测树，供 PC 调试使用。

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

## Jetson AGX Orin 部署

机器人部署目录：

```text
/mnt/nvme2t/inspection_chassis/services/yolo
```

机器人未安装 Docker Compose 插件时，直接使用启动脚本：

```bash
cd /mnt/nvme2t/inspection_chassis/services/yolo
./launch.jetson.sh rebuild
./launch.jetson.sh status
./launch.jetson.sh logs
```

后续只修改源码、配置或模型时无需重建镜像：

```bash
./launch.jetson.sh restart
```

运行容器内单元测试：

```bash
./launch.jetson.sh test
```

如果以后安装了 Docker Compose 插件，也可使用：

```bash
docker compose -f compose.jetson.yaml build
docker compose -f compose.jetson.yaml up -d
```

## 测试

宿主机已安装 numpy/OpenCV 时可运行：

```bash
cd /home/lxp/VSCode/HKC_robot/vision-master
PYTHONPATH=src python3 -m unittest discover -v
```
