#!/usr/bin/env bash
# 仅供 Jetson 巡检模式。宿主机持有 Docker，manager 只连接专用套接字。
set -euo pipefail
caller=$PWD
cd -- "$(dirname -- "$0")/.."
die(){ echo "$*" >&2; exit 1; }

# 停止和查询不依赖地图盘、宿主机 bridge、配置加载或当前工作目录。
case "${1:-}" in
  status|stop|pause|resume|plan-only|patrol|start|--plan-only)
    if [[ $1 == --plan-only ]]; then set -- plan-only "${@:2}"; fi
    target=$(docker inspect --type container -f '{{.Id}}' inspection-manager)
    if [[ $1 != status ]]; then
      [[ $(docker inspect -f '{{ index .Config.Labels "inspection.map-manager" }}' "$target") == true ]] ||
        die '当前 manager 不属于地图巡检部署，拒绝控制'
    fi
    case $1 in
      status|stop|pause|resume) exec docker exec "$target" python3 -B -m inspection_manager.cli "$@" ;;
    esac
    source scripts/lib/inspection.sh
    source scripts/lib/navigation-task.sh
    submit_task "$@"
    exit
    ;;
esac

source scripts/lib/inspection.sh
case "${1:-}" in
  bridge)
    [[ $# == 1 ]] || die "bridge 不接受额外参数"
    require_mode_root
    [[ -d "$NAV_RESULTS_ROOT" && -f "$INSPECTION_MODE_ROOT/guard.py" ]] || die '请检查地图和模式目录'
    [[ $NAV_LINK_DIR == /* && ${#link} -lt 106 ]] || die '请使用短的绝对套接字目录'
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
      --socket "$link" --root "$NAV_RESULTS_ROOT" --image "$NAV_IMAGE" --live
    ;;
  config|install)
    [[ $# == 1 ]] || die "配置命令不接受巡检参数"
    configure_inspection
    if [[ $1 == config ]]; then
      printf '配置有效，ENABLE_MOTION=%s，结果根目录 %s\n' "$motion_enabled" "$NAV_RESULTS_ROOT"
      exit
    fi
    exec 7<"$base/scripts"
    flock -n -x 7 || die "已有模式切换或安装正在进行"
    exec 8<"$INSPECTION_MODE_ROOT"
    flock -n -s 8 || die "正在切换工作模式"
    test ! -e "$INSPECTION_MODE_ROOT/debug" || die '设备已进入调试模式'
    control_id=$(compose ps -q control)
    if [[ -n "$control_id" && $(docker inspect -f '{{.State.Health.Status}}' "$control_id") != healthy ]];then
      die '控制服务不健康，请先排查硬件'
    fi
    services=(manager)
    if [[ -n $control_id ]]; then
      services=(control manager)
    fi
    if [[ $motion_enabled == true && -z $control_id ]]; then
      die '需先检查巡检模式的 control 和 vision'
    fi
    preflight_inspection "${services[@]}"
    manager_id=$(compose ps -q manager)
    if [[ -n "$manager_id" ]]; then
      compose exec -T manager python3 -m inspection_manager.cli prepare-debug
    fi
    start_inspection "${services[@]}"
    ;;
  *)
    echo '用法：bash scripts/navigation-manager.sh bridge|config|install|plan-only|patrol|start|status|pause|resume|stop'
    echo '用法：plan-only|patrol --run 轮次名或 --map 地图目录 [--point 点名 | --points 点名 ...] [--log-terminal]'
    echo 'patrol 可加 --circle N（默认 1，0 持续循环），默认不预规划。--plan-only 只规划。'
    exit 1 ;;
esac
