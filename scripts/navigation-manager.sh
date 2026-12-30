#!/usr/bin/env bash
# 仅供 Jetson 巡检模式。宿主机持有 Docker，manager 只连接专用套接字。
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
HERE=$PWD
die(){ echo "$*" >&2; exit 1; }

# 停止和查询不依赖地图盘、宿主机 bridge、配置加载或当前工作目录。
case "${1:-}" in
  status|stop|pause|resume|plan-only|check-presets|patrol)
    target=$(docker inspect --type container -f '{{.Id}}' inspection-manager)
    if [[ $1 != status ]]; then
      [[ $(docker inspect -f '{{ index .Config.Labels "inspection.map-manager" }}' "$target") == true ]] ||
        die '当前 manager 不属于地图巡检部署，拒绝控制'
    fi
    exec docker exec "$target" python3 -B -m inspection_manager.cli "$@"
    ;;
esac

NAV_DIR="$HERE/services/navigation"
source "$NAV_DIR/scripts/functions/config.env"
: "${NAV_RESULTS_ROOT:?缺少导航结果根目录}"
if [[ $NAV_RESULTS_ROOT != /* ]];then NAV_RESULTS_ROOT="$HERE/$NAV_RESULTS_ROOT";fi
NAV_RESULTS_ROOT=$(realpath -e "$NAV_RESULTS_ROOT")
export NAV_RESULTS_ROOT
base=$(realpath -e "${INSPECTION_PROJECT_ROOT:-$HERE}")
export NAV_LINK_DIR="${NAV_LINK_DIR:-$HOME/.local/state/inspection-plan}"
export INSPECTION_INTEGRATION_ROOT="$HERE"
export INSPECTION_CONFIG_ROOT="${INSPECTION_CONFIG_ROOT:-$base/config}"
export INSPECTION_MODE_ROOT="${INSPECTION_MODE_ROOT:-$base/deploy/mode}"
export INSPECTION_DDS_ROOT="${INSPECTION_DDS_ROOT:-$base/deploy/fastdds}"
export INSPECTION_RESULT_ROOT="${INSPECTION_RESULT_ROOT:-$base/data}"

compose() { docker compose -f "$base/compose.yaml" -f "$HERE/deploy/manager.navigation.yaml" "$@"; }
link="$NAV_LINK_DIR/plan.sock"
[[ $NAV_LINK_DIR == /* && ${#link} -lt 106 ]] || die '请使用短的绝对套接字目录'
[[ -d "$NAV_RESULTS_ROOT" ]] || die '导航结果根目录无效'
case "${1:-}" in
  bridge)
    [[ $# == 1 ]] || die "bridge 不接受额外参数"
    [[ ! -e "$INSPECTION_MODE_ROOT/debug" ]] || die "请先切回巡检模式"
    umask 077
    mkdir -p -m 700 -- "$NAV_LINK_DIR"
    [[ -O $NAV_LINK_DIR && ! -L $NAV_LINK_DIR && $(stat -c %a "$NAV_LINK_DIR") == 700 ]] ||
      die '套接字目录必须为当前用户所有且权限为 700'
    exec 9<"$NAV_LINK_DIR"
    flock -n 9 || die "已有导航服务"
    if [[ -S $link ]]; then
      python3 -B - "$link" <<'SOCKET'
import os, socket, sys
path = sys.argv[1]
with socket.socket(socket.AF_UNIX) as client:
    client.settimeout(1)
    try:
        client.connect(path)
    except ConnectionRefusedError:
        if os.stat(path).st_uid != os.getuid():
            raise
        os.unlink(path)
    else:
        raise SystemExit("有其他导航服务使用这个端点")
SOCKET
    fi
    export PYTHONPATH="$HERE:$HERE/apps/inspection_manager/src"
    export PYTHONDONTWRITEBYTECODE=1
    exec python3 -B -m services.navigation.host.plan_server \
      --socket "$link" --root "$NAV_RESULTS_ROOT" --image "$NAV_IMAGE" --live --allow-retain
    ;;
  config|install)
    [[ $# == 1 ]] || die "配置命令不接受巡检参数"
    deploy_mode="${NAV_INTEGRATION_MODE:-planning}"
    export NAV_MANAGER_MOTION=false NAV_MANAGER_STATIC=false NAV_CONTROL_ENABLED=false
    case "$deploy_mode" in
      planning) ;;
      stationary) export NAV_MANAGER_STATIC=true ;;
      patrol) export NAV_MANAGER_MOTION=true ;;
      *) die '模式仅支持 planning、stationary、patrol' ;;
    esac
    if [[ $deploy_mode != planning ]]; then
      [[ ${ENABLE_MOTION:-false} == true ]] || die '请核对所选模式并显式授权设备动作'
      export NAV_CONTROL_ENABLED=true
    fi
    test -f "$base/compose.yaml"
    test -f "$INSPECTION_MODE_ROOT/guard.py"
    test -r "$INSPECTION_CONFIG_ROOT/defaults/app.yaml"
    test -r "$INSPECTION_DDS_ROOT/fastdds_udp_only.xml"
    [[ ! -e "$INSPECTION_MODE_ROOT/debug" || $1 == config ]] || die '请先退出调试模式'
    compose config -q
    if [[ $1 == config ]]; then
      printf '配置有效，部署模式 %s，结果根目录 %s\n' "$deploy_mode" "$NAV_RESULTS_ROOT"
      exit
    fi
    [[ -S $link && -O $NAV_LINK_DIR && ! -L $NAV_LINK_DIR && $(stat -c %a "$NAV_LINK_DIR") == 700 ]] ||
      die '请先启动宿主机 bridge'
    PYTHONPATH="$HERE:$HERE/apps/inspection_manager/src" python3 -B - "$link" <<'CHECK'
import sys
from uuid import uuid4

from inspection_manager.cli import send

task = uuid4().hex
status = send(dict(action="probe", task_id=task), path=sys.argv[1])
if status.get("task_id") != task or status.get("state") != "idle":
    raise SystemExit("宿主机 bridge 忙碌、版本不匹配或未通过检查")
if status.get("allow_retain") is not True:
    raise SystemExit("宿主机未配置地图巡检会话")
CHECK
    exec 7<"$base/scripts"
    flock -n -x 7 || die "已有模式切换或安装正在进行"
    exec 8<"$INSPECTION_MODE_ROOT"
    flock -n -s 8 || die "正在切换工作模式"
    test ! -e "$INSPECTION_MODE_ROOT/debug" || die '设备已进入调试模式'
    [[ -z $(docker ps -q --filter "name=^/$NAV_NAVIGATION_CONTAINER$" --filter "name=^/$NAV_MAPPING_CONTAINER$") ]] ||
      die '请先结束当前建图或导航任务'
    control_id=$(compose ps -q control)
    if [[ -n "$control_id" && $(docker inspect -f '{{.State.Health.Status}}' "$control_id") != healthy ]];then
      die '控制服务不健康，请先排查硬件'
    fi
    # 退回纯规划时同步撤销 control 的设备权限，避免残留上次的硬件授权。
    services=(manager)
    if [[ -n $control_id ]]; then
      services=(control manager)
    fi
    if [[ $deploy_mode != planning ]]; then
      [[ -n $control_id ]] || die '需先检查巡检模式的 control 和 vision'
      vision_id=$(compose ps -q vision)
      [[ -n $vision_id && $(docker inspect -f '{{.State.Health.Status}}' "$vision_id") == healthy ]] ||
        die '视觉服务未就绪'
    fi
    manager_id=$(compose ps -q manager)
    images=$(compose config --images "${services[@]}")
    while IFS= read -r image; do
      docker image inspect "$image" >/dev/null || die "缺少本机镜像 $image"
    done <<<"$images"
    if [[ -n "$manager_id" ]]; then
      compose exec -T manager python3 -m inspection_manager.cli prepare-debug
    fi
    compose up -d --no-deps --pull never --no-build --force-recreate --wait --wait-timeout 180 "${services[@]}"
    if [[ -n $control_id ]]; then
      compose exec -T control python -B - "$NAV_CONTROL_ENABLED" <<'CONTROL'
import sys
from common.protocols import request
health = request("tcp://127.0.0.1:8091", {"action": "health"}, 10000)
if health.get("camera_enabled") != (sys.argv[1] == "true"):
    raise SystemExit("control 运行权限与所选模式不一致")
CONTROL
    fi
    compose exec -T manager python3 -B - "$NAV_MANAGER_MOTION" "$NAV_MANAGER_STATIC" <<'VERIFY'
import sys
from inspection_manager.cli import send
status = send(dict(action="status"))
if not (status.get("route_only") and status.get("planner_configured") and
        status.get("enabled") == (sys.argv[1] == "true") and
        status.get("stationary_enabled") == (sys.argv[2] == "true")):
    raise SystemExit("manager 运行权限与所选模式不一致")
VERIFY
    ;;
  *)
    echo '用法：bash scripts/navigation-manager.sh bridge|config|install|plan-only|check-presets|patrol|status|pause|resume|stop'
    exit 1 ;;
esac
