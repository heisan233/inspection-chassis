# 巡检任务操作指南

使用地图旁的 routes.yaml 时，按[地图巡检与原地验收](navigation-manager.md)选图、预规划并查看结果。以下旧场地的 start 命令仅适用于原部署。

[返回首页](../README.md) · [部署与配置](deployment.md) · [现场调试工具](tools.md) · [任务执行流程](architecture.md#任务生命周期)

以下命令在巡检机器人终端或登录机器人的 SSH 终端执行。**切回巡检模式后，机器人处于待命状态。只有发起任务才开始巡检。** 正常结束或取消任务后，四个核心服务继续运行。

> **现场出现危险时，按现场流程使用硬件急停。** 软件暂停和停止均需等待程序处理，不能保证底盘、升降机构或云台立即停止。

## 启动前检查

先进入项目目录，查看当前模式、容器和任务状态。

```bash
cd /mnt/nvme2t/inspection_chassis
./scripts/mode.sh status
```

- **调试模式**下先结束手动控制并退出采点、调焦等工具。确认设备停稳且没有其他导航目标后，执行 `./scripts/mode.sh inspection`。该命令停止调试工具，依次恢复 `control` 和 `manager`，保留视觉、语音和导航的现有状态。
- **巡检模式**下直接检查 `manager`、`control`、`vision`、`voice` 是否运行。若已有任务，先[查看进度](#查看进度)，不要重复启动。

在巡检模式下执行只读检查。

```bash
./scripts/check.sh
```

1. 确认 `state` 为 `IDLE`、`active` 为 `null`，且控制和视觉服务健康检查通过。
2. 确认 `enabled` 为 `true`。若为 `false`，管理程序会拒绝启动。运动授权由 `.env` 中的 `ENABLE_MOTION` 控制，默认值为 `false`。仅修改文件不会更新运行中的容器，授权和生效步骤见[部署说明](deployment.md#分阶段切换仅在批准的实车维护窗口执行)。
3. 确认现场路线和定位正确、外部 Nav2 的 `/navigate_to_pose` 可用、升降控制器和关节反馈正常。确保没有其他手动控制或导航任务，检查行驶区域、升降全行程和云台周围空间，并确认硬件急停可用。容器健康检查不验证全部运动条件。

## 启动任务

**以下命令只选一条。即使只跑单点，机器人也会执行实车自检。** 程序先检查磁盘空间、相机预置点、视觉、导航和升降反馈。检查通过后，升降机构先上升到最高点再下降回零，随后云台执行自检。多圈任务仅在开始时自检一次。

| 要执行的任务 | 命令 |
| --- | --- |
| 按完整路线巡检一圈 | `./scripts/inspection start` |
| 按完整路线连续巡检三圈 | `./scripts/inspection start --cycles 3` |
| 只巡检 point2 一次 | `./scripts/inspection start --point point2` |
| 连续三次导航至 point2 并执行该点的拍摄流程 | `./scripts/inspection start --point point2 --cycles 3` |

收到 `{"accepted":"<任务编号>"}` 表示任务已接收。记下编号，用于核对进度和结果。管理程序一次只运行一个任务，关闭终端或断开 SSH 后任务仍会继续。

### 循环巡检怎么走

`--cycles` 指定**总圈数**，默认值为 1，仅接受正整数。当前没有无限循环、定时启动或圈间等待参数。`0` 和 `-1` 都会被拒绝。

以[深圳现场路线](../config/sites/shenzhen/routes.yaml)为例，完整一圈依次经过五个导航点。全部成功时执行五次预置点拍摄。

| 顺序 | 导航点 | 到达后执行的拍摄预置点 |
| --- | --- | --- |
| 1 | point1 | 仅导航 |
| 2 | point2 | sz1-1、sz1-2 |
| 3 | point4 | sz2-1、sz2-2 |
| 4 | point5 | sz3-1 |
| 5 | point6 | 仅导航 |

每次导航前，升降机构先移到行驶高度。到达拍摄点后，依次调整升降高度、拍摄、识别仪表并保存结果，按配置处理报警。若还有下一圈，机器人从 point6 接着前往 point1。最后一圈结束后任务返回空闲，程序不会额外下发返航或回充目标。

## 查看进度

```bash
./scripts/inspection status
```

每执行一次返回一次状态。先核对 `active` 是否为本次任务编号，再看 `state` 和 `detail`。例如 `state` 为 `INSPECTING` 且 `detail` 为 `第2圈 point2 sz1-1`，表示正在第二圈的 point2 执行第一个预置点的拍摄识别。

| 状态 | 含义 |
| --- | --- |
| `SELF_CHECK` | 任务启动检查与硬件自检 |
| `LIFTING` / `NAVIGATING` | 调整升降高度或导航前往目标点 |
| `INSPECTING` / `PROCESSING` / `NOTIFYING` | 拍摄识别、处理读数或发送通知 |
| `PAUSED` | 流程已暂停，等待继续或取消 |
| `IDLE` | 当前无任务，最近一次结果见 `last` |

需要连续查看运行日志时执行 `docker compose logs -f --tail 100 manager control vision voice`。按 **Ctrl+C** 仅退出日志查看。

## 暂停、继续和停止

| 目的 | 命令 | 如何确认 |
| --- | --- | --- |
| 暂时中断，保留当前任务和剩余圈数 | `./scripts/inspection pause` | `pause_requested: true` 表示已请求。等到 `state` 为 `PAUSED` 才表示流程已暂停 |
| 从暂停处继续 | `./scripts/inspection resume` | 确认现场允许继续，再执行命令。检查同一任务是否已离开 `PAUSED` |
| 取消当前任务及所有剩余圈数 | `./scripts/inspection stop` | 运行中或暂停时均可执行。再次查询状态，按下节确认任务结局和设备状态 |

例如，机器人正在从 point1 前往 point2，此时执行 `pause`，它可能继续驶到 point2，等到下一步调整升降高度前才暂停。如果正在拍照，当前拍摄、识别和保存也可能先完成。继续时从等待的步骤往下执行，无需重新发起任务。

执行 `stop` 后，程序在等待导航结果时会尝试取消导航目标，升降过程中会根据反馈尝试保持当前位置。已发出的相机或识别请求可能要等到返回或超时。`accepted` 或 `stop_requested: true` 只说明已收到请求。已取消的任务不能用 `resume` 恢复，重新启动会生成新编号并重新自检。

## 确认任务结果

执行 `./scripts/inspection status`，确认 `state` 为 `IDLE`、`active` 为 `null`，再核对 `last.task_id` 与启动时的编号一致。**还要现场确认底盘和机构已经停稳。**

| `last.state` | 如何处理 |
| --- | --- |
| `COMPLETED` | 流程已完成。检查汇总中的 `records` 是否有导航失败或缺少的预置点 |
| `CANCELLED` | 任务已取消，剩余圈数不再执行 |
| `ERROR` | 查看 `last.message` 和日志。若提示导航未就绪、超时或未确认终止，先核实底盘、定位和导航状态，排除故障后再启动 |

默认配置允许多点任务跳过返回失败的导航点，因此即使任务完成，也应核对漏检。单点导航失败或一整圈没有到达任何点时，任务会报错。

结果保存在机器人 `.env` 指定的 `DATA_ROOT` 下，默认根目录为 `/mnt/nvme2t/inspection_chassis/data`。同一任务的多圈记录共用一个 `results/YYYYMMDD/<任务编号>/` 目录。

- `task.json` 记录启动时间、所选点位和总圈数。
- `summary.json` 记录最终状态、错误信息和各次执行记录。管理程序重启后若 `last` 为空，可查此文件。上次异常中断的未完成任务会标记为 `INTERRUPTED`，不会自动续跑。
- `<预置点>/<请求编号>_result.json` 保存单次识别结果。按 `response.artifacts` 在 `${DATA_ROOT}/vision/` 下查找对应图像和识别数据。

如果当天巡检已结束，可保持服务待命。需要调试时，确认无活动任务、无其他导航目标且设备停稳，再按[进入调试](tools.md#进入调试)操作。

## 桌面快捷方式

若已按[部署说明](deployment.md)安装本项目的桌面入口，**启动巡检**执行默认一圈，**巡检状态**查询当前状态，**停止巡检**请求取消任务。启动前同样要完成现场检查。单点、多圈、暂停和继续使用本文的终端命令。
