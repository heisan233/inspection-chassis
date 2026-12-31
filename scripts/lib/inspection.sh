# 巡检部署与模式切换共用一份 Compose 配置。调用方先进入整合仓库根目录。
HERE=$PWD

NAV_DIR="$HERE/services/navigation"
source "$NAV_DIR/scripts/functions/config.env"
: "${NAV_RESULTS_ROOT:?缺少导航结果根目录}"
if [[ $NAV_RESULTS_ROOT != /* ]];then NAV_RESULTS_ROOT="$HERE/$NAV_RESULTS_ROOT";fi
NAV_RESULTS_ROOT=$(realpath -m "$NAV_RESULTS_ROOT")
export NAV_RESULTS_ROOT
base=$(realpath -e "${INSPECTION_PROJECT_ROOT:-$HERE}")
export NAV_LINK_DIR="${NAV_LINK_DIR:-$HOME/.local/state/inspection-plan}"
export INSPECTION_INTEGRATION_ROOT="$HERE"
export INSPECTION_CONFIG_ROOT="${INSPECTION_CONFIG_ROOT:-$base/config}"
export INSPECTION_MODE_ROOT="${INSPECTION_MODE_ROOT:-$base/deploy/mode}"
export INSPECTION_DDS_ROOT="${INSPECTION_DDS_ROOT:-$base/deploy/fastdds}"
export INSPECTION_RESULT_ROOT="${INSPECTION_RESULT_ROOT:-$base/data}"

die() { echo "$*" >&2; exit 1; }
require_mode_root() {
    [[ "$INSPECTION_MODE_ROOT" -ef "$base/deploy/mode" ]] || die '巡检服务和调试工具必须共用同一个模式目录'
}

compose() { docker compose -f "$base/compose.yaml" -f "$HERE/deploy/manager.navigation.yaml" "$@"; }
link="$NAV_LINK_DIR/plan.sock"

# 调试和停止时允许地图盘离线，启动巡检时再检查。
configure_inspection() {
    [[ $NAV_LINK_DIR == /* && ${#link} -lt 106 ]] || die '请使用短的绝对套接字目录'
    [[ -d "$NAV_RESULTS_ROOT" ]] || die '导航结果根目录无效'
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
    require_mode_root
    test -f "$INSPECTION_MODE_ROOT/guard.py"
    test -r "$INSPECTION_CONFIG_ROOT/defaults/app.yaml"
    test -r "$INSPECTION_DDS_ROOT/fastdds_udp_only.xml"
    compose config -q
}

require_bridge() {
    [[ -S $link && -O $NAV_LINK_DIR && ! -L $NAV_LINK_DIR && $(stat -c %a "$NAV_LINK_DIR") == 700 ]] ||
      die '请先启动宿主机 bridge'
    PYTHONPATH="$HERE:$HERE/apps/inspection_manager/src" python3 -B - "$link" "$INSPECTION_MODE_ROOT" "$NAV_RESULTS_ROOT" <<'CHECK'
import os
import sys
from uuid import uuid4

from inspection_manager.cli import send

task = uuid4().hex
status = send(dict(action="probe", task_id=task), path=sys.argv[1])
if status.get("task_id") != task or status.get("state") != "idle":
    raise SystemExit("宿主机 bridge 忙碌、版本不匹配或未通过检查")
if status.get("allow_retain") is not True:
    raise SystemExit("宿主机未配置地图巡检会话")
for key, directory in zip(("mode_root", "results_root"), sys.argv[2:]):
    if not status.get(key) or not os.path.samefile(status[key], directory):
        raise SystemExit("bridge 模式目录或地图目录不匹配，请核对启动环境并重启 bridge")
CHECK
}

require_local_images() {
    local images image
    images=$(compose --profile tools config --images "$@")
    [[ -n $images ]] || die '无法确定本次启动所需镜像'
    while IFS= read -r image; do
      docker image inspect "$image" >/dev/null || die "缺少本机镜像 $image"
    done <<<"$images"
}

preflight_inspection() {
    require_bridge
    local active
    active=$(docker ps -q --filter "name=^/$NAV_NAVIGATION_CONTAINER$" --filter "name=^/$NAV_MAPPING_CONTAINER$")
    [[ -z $active ]] ||
      die '请先结束当前建图或导航任务'
    if [[ $deploy_mode != planning ]]; then
      local vision_id
      vision_id=$(compose ps -q vision)
      [[ -n $vision_id && $(docker inspect -f '{{.State.Health.Status}}' "$vision_id") == healthy ]] ||
        die '视觉服务未就绪'
    fi
    require_local_images "$@"
}

verify_control() {
    compose exec -T control python -B - "$NAV_CONTROL_ENABLED" <<'CONTROL'
import sys
from common.protocols import request
health = request("tcp://127.0.0.1:8091", {"action": "health"}, 10000)
if health.get("camera_enabled") != (sys.argv[1] == "true"):
    raise SystemExit("control 运行权限与所选模式不一致")
CONTROL
}

verify_manager() {
    compose exec -T manager python3 -B - "$NAV_MANAGER_MOTION" "$NAV_MANAGER_STATIC" <<'VERIFY'
import sys
from inspection_manager.cli import send
status = send(dict(action="status"))
if not (status.get("route_only") and status.get("planner_configured") and
        status.get("enabled") == (sys.argv[1] == "true") and
        status.get("stationary_enabled") == (sys.argv[2] == "true")):
    raise SystemExit("manager 运行权限与所选模式不一致")
VERIFY
}

start_inspection() {
    local args=(up -d --no-deps --pull never --no-build --force-recreate --wait)
    if [[ $1 == control ]]; then
        compose "${args[@]}" --wait-timeout 180 control
        verify_control
    fi
    compose "${args[@]}" --wait-timeout 90 manager
    verify_manager
}
