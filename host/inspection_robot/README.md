# inspection_robot

## Nuitka 打包

当前项目建议使用 `Nuitka --standalone` 打包，原因是服务依赖 `zmq`、本地源码包 `inspection_vision`，以及默认 YAML 资源文件，目录产物更容易排障和部署。

### 前置条件

- 使用 Python 3.11 虚拟环境
- 安装运行依赖和 `nuitka`
- Linux 环境需安装 `patchelf`

### 打包命令

推荐的目录发布模式：

```bash
./scripts/build_nuitka.sh
```

单文件发布模式：

```bash
./scripts/build_nuitka_onefile.sh
```

源码保护/编译优化模式：

```bash
./scripts/build_nuitka_protect.sh
```

默认会使用：

- `./.venv/bin/python`
- 入口文件 `scripts/nuitka_entry.py`
- `standalone` 输出目录 `dist/nuitka/inspection-robot-app.dist`
- `onefile` 输出文件 `dist/nuitka-onefile/inspection-robot-app`
- `protect` 输出文件 `dist/nuitka-protect/inspection-robot-app.bin` 和 `dist/nuitka-protect/inspection-robot-app.sh`

### 运行产物

目录版：

```bash
./dist/nuitka/inspection-robot-app.dist/inspection-robot-app
```

单文件版：

```bash
./dist/nuitka-onefile/inspection-robot-app
```

源码保护版：

```bash
./dist/nuitka-protect/inspection-robot-app.sh
```

### 说明

- 构建脚本会把 `src/inspection_robot/resource/app.yaml` 一起打进产物目录
- 本地源码包 `src` 和 `inspection_vision/src` 会通过启动入口显式加入 `sys.path`
- 构建脚本会把 `XDG_CACHE_HOME` 指向仓库内的 `.cache/`，避免当前环境下写入只读的用户缓存目录失败
- 三个构建脚本都支持通过 `APP_NAME=...` 指定产物文件名
- 如果 `Nuitka` 未安装，先执行 `python -m pip install nuitka`
- `onefile` 仍依赖 Linux 上的 `patchelf`，且启动时会先解包，通常比 `standalone` 更慢
- `protect` 模式不会打包 Python 解释器和第三方依赖，更适合源码保护或编译优化，不适合免环境部署
- `protect` 模式构建后会生成 `<APP_NAME>.bin` 与启动包装脚本 `<APP_NAME>.sh`，应优先通过 `.sh` 启动以带上所需环境

### 备注
- 当前巡检机器人云台，最小焦距需设置为3.0m，设为30cm/10cm时，持续增加聚焦仍然会画面模糊
