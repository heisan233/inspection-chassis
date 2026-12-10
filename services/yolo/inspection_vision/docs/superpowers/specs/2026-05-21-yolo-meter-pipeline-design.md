# YOLO 仪表读数流水线设计

## 目标

用 Python 串联三个 Ultralytics YOLO `.pt` 模型，依次检测仪表框、仪表框内的屏幕和屏幕中的字符，再按顺序返回仪表读值。

## 架构

各级检测使用父级图像的坐标完成裁剪。输出前把子级检测框映射回原图坐标。使用 `classes_*.json` 按类别过滤模型输出。数组下标是 YOLO 类别 ID，每项包含 `code` 和 `score`。

输出按行排序。先按纵坐标分行，再按横坐标排列每行的检测框。读值键采用 `仪表-屏幕-读值` 格式，例如 `1-1-1`。

## 组件

- `src/inspection_vision/config.py` 读取模型路径和类别信息。
- `src/inspection_vision/postprocess.py` 过滤检测结果、排列检测框并组合字符。
- `src/inspection_vision/pipeline.py` 用模型 1 检测并裁剪仪表框，用模型 2 检测并裁剪屏幕，再用模型 3 识别字符和组装读值。
- `src/inspection_vision/cli.py` 读取输入图片并输出 JSON。

## 输出

顶层 JSON 包括扁平的 `values` 字典和嵌套的 `meters` 详情。所有嵌套检测框都使用原图坐标。
