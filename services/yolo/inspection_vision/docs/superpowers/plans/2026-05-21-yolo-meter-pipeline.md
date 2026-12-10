# YOLO 仪表读数流水线实现计划

> 这是原实现计划。供参考的执行方式为 `superpowers:subagent-driven-development` 或 `superpowers:executing-plans`。使用复选框跟踪逐项任务。

**目标**是实现可测试的 Python 流水线，串联三个 Ultralytics YOLO 模型并按顺序组装仪表读值。

**架构**将模型调用与纯后处理分开。原计划使用标准库 `unittest` 运行测试。

**技术栈**包括 Python 3.12、Ultralytics YOLO、Pillow 和标准库 `unittest`。

## 任务 1 核心后处理

- 新建 `src/inspection_vision/postprocess.py` 和 `tests/test_postprocess.py`。
- [ ] 编写测试，覆盖类别阈值过滤、按行排序和多行多组字符的组装。
- [ ] 运行 `./.venv/bin/python -m unittest tests.test_postprocess -v`，确认测试能捕获尚未实现的行为。
- [ ] 在 `postprocess.py` 中实现数据类与纯函数。
- [ ] 重跑测试并确认通过。

## 任务 2 读取配置

- 新建 `src/inspection_vision/config.py` 和 `tests/test_config.py`，更新 `config/app.yaml`。
- [ ] 编写测试，覆盖 JSON 类别文件和 YAML 格式的配置。
- [ ] 运行 `./.venv/bin/python -m unittest tests.test_config -v`，确认测试能捕获尚未实现的行为。
- [ ] 实现所需的 YAML 子集解析，类别文件继续使用 JSON。
- [ ] 重跑测试并确认通过。

## 任务 3 流水线和命令行

- 新建 `src/inspection_vision/pipeline.py`、`src/inspection_vision/cli.py` 和 `tests/test_pipeline.py`。
- [ ] 用替身模型测试仪表框和屏幕的遍历以及读值键的排序。
- [ ] 运行 `./.venv/bin/python -m unittest tests.test_pipeline -v`，确认测试能捕获尚未实现的行为。
- [ ] 实现 Ultralytics 适配、裁剪、坐标偏移、嵌套输出以及命令行 JSON 输出。
- [ ] 用 `./.venv/bin/python -m unittest discover -v` 重跑所有测试。
