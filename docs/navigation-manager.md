# 地图巡检与原地验收

本页从 Jetson 的整合仓库根目录执行。先确认控制权空闲，建图、键盘控制、单独启动的导航及 RViz 目标发送端均已退出。命令只用现有镜像。整合仓库的模式切换脚本会自动加载地图巡检配置。

## 一、选图和拍摄配置

所有命令请从个人整合仓库根目录运行。如果当前整机使用另一个部署目录，请先在部署终端将 `INSPECTION_PROJECT_ROOT` 指向当前 Compose 项目的绝对路径，保留现场的机器人配置、工作模式、DDS 与数据目录。代码挂载源仍取本整合仓库。切换前执行 `docker compose -f "$INSPECTION_PROJECT_ROOT/compose.yaml" ps`，确认项目与在用容器一致。

```bash
export NAV_RESULTS_ROOT="$PWD/services/navigation/ws_nav/result"
RUN=jetson-test-20261224-034158Z
MAPS="$NAV_RESULTS_ROOT/$RUN/mapping/maps"
ls -lh "$MAPS"/{moving.pcd,moving.pgm,moving.yaml,routes.yaml}
bash scripts/navigation-manager.sh config
```

`RUN` 是建图轮次目录名。点位按地图旁 `routes.yaml` 的 `navigation_points` 顺序选取，或用 `--points point2 point4` 指定顺序。不要传入路径、重复点、旧场地的路线或来自其他轮次的同名文件。服务核对地图摘要、路线摘要、点名及位姿，预检结束后再次核对版本。保留整份采点文件的地图元数据、位置及四元数，在对应点的 `presets` 中维护拍摄工序。示例仅展示点位中的一个字段。

```yaml
presets:
  - name: sz1-1
    lift_height: 0.005
  - name: sz1-2
    lift_height: -0.895
```

现场测试路线的 point1、point3 只到点，point2 使用两个预置点，point4 使用 sz3-1（-0.765 m）。这是本机关节坐标，需根据设备核对升降原点、行驶高度和行程。名称必须与相机中保存的名称完全一致。预置点可附加 `camera`，格式由 `common/schema.py` 定义。旋转与识别阈值仍按现场配置中的名称匹配。路线选择与旧场地的 `config/sites/<SITE_ID>/routes.yaml` 相互独立。

## 二、启动宿主机接口

宿主机需能执行 Docker，使用 Python 3.10+ 和 PyYAML。复用导航脚本的镜像选择、DDS 配置和现场互斥锁。若数据位置有变，请在启动接口及安装覆盖配置时使用同一组环境变量。默认套接字为当前用户的 `~/.local/state/inspection-plan/plan.sock`。只读挂载整个专用目录，服务重启后 manager 可连接新套接字。manager 无需挂载 Docker 控制接口。

手动使用时，在独立终端保持运行。

```bash
bash scripts/navigation-manager.sh bridge
```

需要在用户登录后自动恢复时，可改用以下用户服务。应从持久的整合工作目录运行，使用有 Docker 权限的同一个用户。自定义路径通过该单元的 `Environment=` 配置。配置与维护期间先确认没有活动任务。

```bash
mkdir -p "$HOME/.config/systemd/user"
ln -s "$PWD/deploy/inspection-navigation@.service" "$HOME/.config/systemd/user/"
UNIT=$(systemd-escape --path --template=inspection-navigation@.service "$PWD")
systemctl --user daemon-reload
systemctl --user enable --now "$UNIT"
systemctl --user status "$UNIT"
journalctl --user -u "$UNIT" -n 40
```

如需在登录前启动，需另行配置用户驻留和数据盘挂载顺序。移动仓库前先在原目录执行 `systemctl --user disable --now "$UNIT"`。接口退出后不会自动续跑任务。正常重启会清理专属端点；如果进程异常退出留下导航容器，核对任务号、完整容器 ID 和 `inspection.plan` 标签后人工确认。禁止按名称接管或删除其他任务的容器。

## 三、核对部署

`config` 只校验配置，`install` 会替换运行中的服务，限正式切换维护窗口。复用已有的 vision 和镜像。现场已有 control 服务时，同步更新 control 和 manager 的挂载及权限。默认 planning 关闭两端动作权限，缺少 control 时仅安装纯规划 manager。使用 `--no-build --pull never`。部署前检查磁盘余量、私有环境文件、当前工作模式、图像保存目录、急停与服务状态。

```bash
bash scripts/navigation-manager.sh status
bash scripts/navigation-manager.sh config
# 仅在维护窗口替换当前 manager 和已运行的 control 时执行
bash scripts/navigation-manager.sh install
bash scripts/navigation-manager.sh status
```

`status` 可只读查看现有 manager。其余任务指令只发给带 `inspection.map-manager=true` 标签的整合实例。默认 `planning` 应显示 `route_only=true`、`planner_configured=true`、`enabled=false`、`stationary_enabled=false`。 切换或更新后核对以上字段。只在自己的部署目录安装，配置、硬件和输出根目录应指向本次部署，防止两个 manager 同时接管设备或写入同一份 active.json。

### 日常切换调试与巡检

从整合仓库运行下列命令。若部署目录与代码目录分开，所有终端和 bridge 用户服务须使用相同的 `INSPECTION_PROJECT_ROOT`、`NAV_RESULTS_ROOT` 和 `NAV_LINK_DIR`。升级后在空闲时重启一次 bridge，使它使用新的模式锁。调试期间可让 bridge 待命，它会拒绝新建实车导航会话。

```bash
./scripts/mode.sh status
# 空闲、设备停稳后进入调试。只切模式时改用 debug --tools-only
./scripts/mode.sh debug
# 结束手动控制并退出所有临时工具后，在普通终端恢复纯规划待命
./scripts/mode.sh inspection
./scripts/mode.sh status
```

恢复前先检查本机镜像、bridge 空闲状态、模式目录、地图根目录和独立导航占用。恢复时依次重建 control 和 manager，保留 vision 和语音服务。脚本只用本机已有镜像，按任务启动导航容器。调试模式下重启后可以先运行 bridge，再执行上述恢复命令。

默认使用 `planning`。执行前核对终端中的 `NAV_INTEGRATION_MODE` 和 `ENABLE_MOTION`，恢复时不会从上次停止的容器读取授权。若已有 manager 正在运行，`inspection` 只核对版本和权限。出现旧版或权限不符时，先确认任务结束，再按上面的维护流程执行 `install`。直接用基础 Compose 重建 manager 或 control 会丢失整合挂载。

- `NAV_INTEGRATION_MODE=stationary` 另需现场同意并显式传入 `ENABLE_MOTION=true` 才允许部署带升降和云台动作的 control。此时 manager 的 `enabled=false`、`stationary_enabled=true`，不创建底盘导航客户端。
- `NAV_INTEGRATION_MODE=patrol` 和独立的 `ENABLE_MOTION=true` 同时生效才开放行车巡检。部署到该模式后必须核对底盘操控权、现场路线、制动、急停和人员防护，再单独授权运行。任务结束后在维护窗口恢复默认纯规划权限。

## 四、依次验收

先运行纯规划。该命令只使用雷达、定位、Nav2 路径计算，跳过升降、相机、识别和推送。收到 accepted 代表任务已入队；使用 status 核对该任务号的最终结果。

```bash
bash scripts/navigation-manager.sh plan-only --run "$RUN" --points point1 point2 point3 point4
bash scripts/navigation-manager.sh status
```

等待 `active` 为空，并核对 `last.task_id`、`last.state=COMPLETED`、`last.confidence` 和 `last.lengths_m`。任务已释放本轮容器。每次执行均重新定位并规划。若定位低于 0.80、TF 过期、任一路段不可达或地图版本变化，终止本轮任务。确认控制权前勿手动发送 Nav2 目标或键盘指令。

原地验收仅在已单独授权的 stationary 部署中执行。此命令会执行全程升降自检、云台复位、分高度拍摄与识别。先确认上方、四周和云台转动空间、现场急停人员及底盘静止。所有点位沿用同一个物理位置，记录标记为 stationary_test，不代表到达四个目标。若规划失败、无拍摄配置、控制服务未启用或缺预置点，终止后续操作。

```bash
bash scripts/navigation-manager.sh check-presets --run "$RUN"
bash scripts/navigation-manager.sh status
```

实车验收限另行授权的 patrol 模式。任务名为 `patrol`，接收与纯规划相同的轮次和点位参数，执行一次。manager 完成预规划后保留本次定位与 Nav2，核对行驶高度，逐点发送目标。到点停稳后和升降完成后各复核三帧不同时间的位姿，连续满足平面误差 ≤0.08 m、偏航误差 ≤0.15 rad 才继续。目标失败、姿态超限、相机异常或关键反馈丢失均中断后续点。末点恢复行驶高度。

## 五、暂停、停止与结果

```bash
bash scripts/navigation-manager.sh status
bash scripts/navigation-manager.sh pause
# 等状态变为 PAUSED 并确认设备安全
bash scripts/navigation-manager.sh resume
# 需要结束当前任务时执行
bash scripts/navigation-manager.sh stop
```

定位和纯规划阶段仅支持停止。行驶中暂停会请求取消本任务的目标，待确认终止且停稳后才允许继续，再次处理当前点。升降、串口等待或拍照调用可能需要等当前操作结束。stop 是软件取消，存在硬件响应时间，紧急情况使用实体急停。故障后先核对升降高度、底盘状态和控制权。

- 规划记录在 `$NAV_RESULTS_ROOT/$RUN/navigation/plan-时间-任务号/`，其中 `data/ready.json`、`data/selection.json` 和 `data/planned.json` 对应定位、点位顺序和路径。查看 `host.log`、`runtime.log` 及本轮 `nav-*/logs/` 排查启动或规划问题。
- 拍摄任务在宿主机 `data/results/YYYYMMDD/<任务号>/`。按顺序查看 `task.json`、`progress.json`、`summary.json`，以及每个预置点下的请求结果。覆盖配置启用原图存档，`raw_image` 和 `artifacts` 记录图片及视觉输出位置。原图位于 `data/images/YYYYMMDD/<任务号>/`。自定义数据根目录时需核对 control 与 vision 的图像目录是否相同。
- 原地测试抑制播报和消息通知。无表计或读数为空时记录“未识别”，保留图片并继续。接口超时和设备错误单独记录。任务完成只表明流程完成，须检查每个预置点的实际读数。异常重启时已写入的进度保留，任务标为 INTERRUPTED，需人工复核后重新选图。
