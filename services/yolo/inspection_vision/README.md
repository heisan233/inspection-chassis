# YOLO 仪表读数流水线

三阶段 YOLO 仪表读数识别流程：

1. 模型 1 检测原图中的仪表框。
2. 模型 2 在仪表框 crop 内检测屏幕区域。
3. 模型 3 在屏幕 crop 内检测字符。
4. 后处理按字符位置组合出仪表数值，并输出防错前后结果。

项目使用 `src` 包布局，图像读取、裁剪、绘制和保存均使用 OpenCV/numpy。

## 目录结构

```text
inspection_vision/
  config/
    app.yaml              # 应用配置
    classes_1.json        # 模型1类别与阈值
    classes_2.json        # 模型2类别与阈值
    classes_3.json        # 模型3类别与阈值
  resource/
    m1.pt                 # 仪表框检测模型
    m2.pt                 # 屏幕检测模型
    m3.pt                 # 字符检测模型
  src/inspection_vision/
    cli.py
    config.py
    pipeline.py
    postprocess.py
    utils.py
  tests/
  pyproject.toml
  uv.lock
```

## 环境准备

推荐使用 `uv`：

```bash
uv sync
```

如果直接使用当前虚拟环境，可确认 OpenCV 和 Ultralytics 已安装：

```bash
.venv/bin/python -c "import cv2, ultralytics; print(cv2.__version__, ultralytics.__version__)"
```

## 配置说明

默认配置文件为 [config/app.yaml](config/app.yaml)：

```yaml
models:
  frame: ../resource/m1.pt
  screen: ../resource/m2.pt
  chars: ../resource/m3.pt
classes:
  frame: classes_1.json
  screen: classes_2.json
  chars: classes_3.json
output:
  save_raw_image: true
  save_detected_image: true
  save_detected_data: true
  raw_image_dir: ../result/raw
  detected_image_dir: ../result/detected
  detected_data_dir: ../result/data
```

路径规则：

- 所有相对路径都相对 `app.yaml` 所在目录解析。
- `models.frame/screen/chars` 分别对应三阶段 YOLO `.pt` 模型。
- `classes.frame/screen/chars` 分别对应三个类别配置文件。
- `output.save_raw_image`、`output.save_detected_image` 和 `output.save_detected_data` 分别控制原始图像、标注图像和检测结果文件的保存。
- `output.raw_image_dir`、`output.detected_image_dir` 和 `output.detected_data_dir` 对应三个输出目录。

`classes_*.json` 的数组下标对应 YOLO `class_id`：

```json
[
  {
    "code": "digit_frame",
    "score": 0.6
  }
]
```

其中：

- `code` 是业务类别名。
- `score` 是该类别的置信度过滤阈值。

## 运行

```bash
PYTHONPATH=src .venv/bin/python -m inspection_vision.cli path/to/image.jpg --config config/app.yaml
```

如果测试图片在 `resource/test.jpg`：

```bash
PYTHONPATH=src .venv/bin/python -m inspection_vision.cli resource/test.jpg --config config/app.yaml
```

终端会输出 JSON。启用 `output.save_detected_image` 时，标注图保存在 `output.detected_image_dir`。

## 输出结构

输出包含三类核心字段：

```json
{
  "values": {
    "1-1-1": "-1.2"
  },
  "raw_values": {
    "1-1-1": "--1..2"
  },
  "meters": [
    {
      "index": 1,
      "bbox": [10, 10, 100, 100],
      "score": 0.91,
      "code": "digit_frame",
      "screens": [
        {
          "index": 1,
          "bbox": [20, 20, 90, 60],
          "score": 0.88,
          "code": "digit_screen",
          "values": [
            {
              "index": 1,
              "key": "1-1-1",
              "text": "--1..2",
              "bbox": [25, 25, 80, 45],
              "characters": []
            }
          ]
        }
      ]
    }
  ]
}
```

字段含义：

- `values`：防错后的最终读数，用于业务消费和图片绘制。
- `raw_values`：防错前的顶层读数，方便与最终值对比。
- `meters`：完整检测树，包含仪表、屏幕、原始组合值和字符明细。
- `key` 格式为 `仪表序号-屏幕序号-数值序号`，例如 `1-1-1`。

排序规则：

- 仪表、屏幕、数值均按“从上到下、从左到右”排序。
- 当前业务假设屏幕内数值为单列：单行或多行；每一行组合为一个数值。

## 后处理规则

字符模型类别约定：

- `minus` 表示负号，输出为 `-`。
- `dot` 表示小数点，输出为 `.`。
- `0` 到 `9` 直接作为数字。

组合逻辑：

- 先按字符位置自动分行。
- 小数点可能位于数字右下角，因此会归属到最近的数字行。
- 同一行按 x 坐标排序后组合为一个完整数值。
- 防错模式下，相邻多个 `minus` 或相邻多个 `dot` 只保留置信度最高的一个。
- `meters[].screens[].values` 保留防错前文本；顶层 `values` 是防错后的文本。

## 标注图

标注图使用 OpenCV 绘制，颜色为 BGR 顺序：

- 仪表框：红色 `(0, 0, 255)`
- 屏幕框：绿色 `(0, 128, 0)`
- 位置 key：橙色 `(0, 128, 255)`
- 数值 value：蓝色 `(255, 0, 0)`

绘制时显示顶层 `values` 中的防错后读数。

## 开发与测试

运行全部测试：

```bash
.venv/bin/python -m unittest discover -v
```

语法编译检查：

```bash
.venv/bin/python -m compileall src tests
```

CLI 帮助：

```bash
PYTHONPATH=src .venv/bin/python -m inspection_vision.cli --help
```

## 代码入口

- `inspection_vision.cli`：命令行入口。
- `inspection_vision.config`：加载 `app.yaml` 和 `classes_*.json`。
- `inspection_vision.pipeline`：三阶段模型串联、crop、坐标映射、JSON 输出。
- `inspection_vision.postprocess`：检测过滤、排序、字符组合、防错逻辑。
- `inspection_vision.utils`：OpenCV 标注绘制和图片保存。

