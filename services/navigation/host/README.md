## ROG 离线纯规划联调

从仓库根目录运行。宿主机需要 Docker、ARM64 模拟环境、Python 3.10 及以上和 PyYAML。复用本地 ARM64 运行镜像，录包只读挂载，容器使用独立网络空间与回放时钟。

准备一个工作目录及配套点位。原地包可用同一录包生成的地图和离线测试点。实车采集的路线必须与该轮地图的文件摘要一致，不能靠改文件名将不同场地的路线混用。

```text
<结果根目录>/<建图轮次>/mapping/maps/
    moving.pcd
    moving.yaml
    moving.pgm
    routes.yaml
```

在两个 ROG 终端分别进入同一整合仓库根目录，先执行以下公共设置。把录包目录和轮次换成本机实际值。同一用户运行两端，本机只需要 Python 及现成导航镜像。

```bash
export PYTHONPATH="$PWD:$PWD/apps/inspection_manager/src"
export PYTHONDONTWRITEBYTECODE=1
ROOT="$PWD/services/navigation/ws_nav/result"
SOCKET="${XDG_RUNTIME_DIR:?}/inspection-plan/plan.sock"
```

**终端 1** 启动宿主机服务，指定录包与本地执行镜像。只允许任务控制接口，镜像、录包及挂载源由宿主机指定。

```bash
BAG=/替换为录包目录
python3 -m services.navigation.host.plan_server \
  --socket "$SOCKET" --root "$ROOT" \
  --image inspection-navigation-arm64:jetson-70c3835 --bag "$BAG"
```

**终端 2** 运行 manager 的独立任务队列和控制接口。联调入口关闭运动权限，不加载整机运动节点。规划使用现有的 `run_waypoints.py --plan-only`，按采点顺序从当前位置逐段计算。可追加 `--points point1 point2` 指定点名及次序。

```bash
RUN=替换为建图轮次目录名
python3 -m services.navigation.host.rog_check \
  --socket "$SOCKET" --root "$ROOT" --run "$RUN"
```

查看终端 2 的 `state` 和 `output`。只有路线完成、结果核对成功并且本轮容器确认退出后，manager 才返回 `COMPLETED`。完成后可在终端 1 按 Ctrl+C 关闭服务。在终端 2 按 Ctrl+C 会请求取消并等待清理。

结果位于 `<结果根目录>/<建图轮次>/navigation/plan-<UTC时间>-<任务号>/`。

- `manager-result.json` 保存联调成功时的任务号、点名、规划长度和定位信心。
- `data/localization-summary.json` 和 `data/ready.json` 记录 ICP、Nav2 生命周期、地图、TF 以及定位位姿。
- `data/routes/route-*/summary.json` 记录各段起点、终点、状态、路径位姿数量和规划长度。
- `host.log`、`data/runtime.log`、`data/localization.log` 和 `data/nav2.log` 供分阶段排查。任务取消或提前退出时可能仅有部分日志。

## 资源边界

- 服务按任务号串行处理。取消、异常、终止信号或约 15 秒没有收到 manager 查询时，服务会请求释放本任务资源。清理会同时核对完整容器 ID 与任务标签。无法确认释放时拒绝下一次启动。
- `--bag` 和 `--live` 必须明确选择其一。ROG 只运行 `--bag`。ARM64 机器的 `--live` 入口会使用现场雷达和宿主机网络，沿用导航启动脚本的互斥检查，尚待单独授权验证。
- 本轮使用宿主机 Python 的 manager 任务队列。接入常驻 manager 容器时，需要只读挂载建图结果和专用套接字目录并设置 `NAV_PLAN_RESULTS_ROOT` 和 `NAV_PLAN_SOCKET`。套接字按用户限制访问，需核对两端 UID。Docker 控制权由宿主机持有。
