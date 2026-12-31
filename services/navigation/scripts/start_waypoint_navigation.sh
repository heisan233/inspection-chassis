#!/usr/bin/env bash
source "$(dirname -- "${BASH_SOURCE[0]}")/functions/waypoint_common.sh"

usage() {
  cat <<'HELP'
用法：bash scripts/start_waypoint_navigation.sh [建图结果总目录] [选项]
  --map 目录             同位置参数，指定建图结果目录或其 mapping/maps
  --point 名称           只导航至该点，与 --points 二选一
  --circle N / --cycles N  实车总轮数（默认 1，0 持续至取消或失败）
  --routes 文件          默认读取地图目录的 routes.yaml，可指定相对地图目录的文件名或绝对路径
  --points 名称 ...      按指定顺序巡检，省略则使用点位文件顺序
  --plan / --no-plan     发车前是否逐段预规划（默认关闭）
  --plan-only            只规划，不发送导航目标
  --rviz / --no-rviz     是否启用 RViz（默认按图形环境选择）
  --pcd 文件 --yaml 文件 指定配套地图文件名（默认 moving.pcd、moving.yaml）
  --stop                 停止当前自管导航容器和 RViz
未指定地图时读取 NAV_WAYPOINT_RUN，配置留空则与采点使用相同的地图编号，缺少点位文件的地图会标注为不可选。
每次启动都重新建立导航容器。实车导航需现场确认一次，任务结束保留导航及 RViz。
HELP
}

if [[ ${1:-} == --stop ]]; then
  [[ $# -eq 1 ]] || fail '--stop 无需其他参数。'
  exec bash "$SCRIPT_DIR/start_navigation.sh" --stop
fi

cycles=$NAV_WAYPOINT_CYCLES
plan=$NAV_WAYPOINT_PLAN
plan_only=false
points=()
routes=routes.yaml
while (( $# )); do
  case "$1" in
    -h|--help) usage; exit 0 ;;
    --circle|--cycles)
      [[ $# -ge 2 && -z ${explicit_cycles:-} ]] || fail '请指定一次总轮数。'
      cycles=$2; explicit_cycles=true; shift 2 ;;
    --routes)
      [[ $# -ge 2 && -n "$2" && "$2" != -* ]] || fail '--routes 需要点位文件。'
      routes=$2; shift 2 ;;
    --map)
      [[ $# -ge 2 && -n "$2" && "$2" != -* && -z ${explicit_run:-} ]] || fail '请指定唯一的地图目录。'
      run=${2%/}; run=${run%/mapping/maps}; explicit_run=true; shift 2 ;;
    --point)
      [[ $# -ge 2 && -n "$2" && "$2" != -* && ${#points[@]} == 0 ]] || fail '--point 需要唯一点名。'
      points=("$2"); shift 2 ;;
    --points)
      (( ${#points[@]} == 0 )) || fail '只能指定一组点名。'
      shift
      [[ $# -gt 0 && "$1" != -* ]] || fail '--points 需要至少一个点名。'
      while (( $# )) && [[ "$1" != -* ]]; do points+=("$1"); shift; done ;;
    --plan) plan=true; shift ;;
    --no-plan) plan=false; shift ;;
    --plan-only) plan_only=true; shift ;;
    --pcd|--yaml) parse_waypoint_option "$@"; shift 2 ;;
    *) parse_waypoint_option "$@"; shift ;;
  esac
done
[[ "$cycles" =~ ^(0|[1-9][0-9]*)$ ]] || fail '轮数须为非负整数，0 表示持续运行。'
[[ "$plan" == true || "$plan" == false ]] || fail 'NAV_WAYPOINT_PLAN 应为 true 或 false。'
if [[ "$plan_only" == true ]]; then plan=true; fi

choose_waypoint_map navigation "$routes"
printf '本轮点位文件：%s\n' "$route_file"
runner=(python3 "$FUNCTIONS_DIR/run_waypoints.py" --map-dir "$maps" --cycles "$cycles"
        --routes "$route_file" --pcd "$pcd" --yaml "$map_yaml")
if (( ${#points[@]} )); then runner+=(--points "${points[@]}"); fi
# 先核对地图、点位及可选顺序；无效路线不能触发当前实例重启。
route_digest=$(sha256sum < "$route_file")
"${runner[@]}" --list
load_host_ros
if container_exists "$NAV_NAVIGATION_CONTAINER"; then
  old=$(managed_container navigation)
  previous=$(output_dir "$old")
  ensure_teleop_inactive "$previous"
  flock -n "/tmp/inspection-navigation-route-${UID}.lock" true || fail '当前已有导航任务或键盘控制。'
  python3 "$FUNCTIONS_DIR/check_navigation_idle.py"
  printf '正在关闭上一轮导航并重新启动 ...\n'
  stop_waypoint_navigation "$previous"
fi

bash "$SCRIPT_DIR/start_navigation.sh" "$run" --pcd "$pcd" --yaml "$map_yaml" \
  "${rviz_options[@]}"
output=$(output_dir "$(managed_container navigation)")
runner+=(--nav-run "$output")
printf '本轮结束后保留导航和 RViz。需要关闭时执行 bash scripts/start_waypoint_navigation.sh --stop\n'
if [[ "$plan" == true ]]; then
  [[ $(sha256sum < "$route_file") == "$route_digest" ]] || fail '点位发生变化，请重新核对路线。'
  "${runner[@]}" --plan-only
  if [[ "$plan_only" == true ]]; then exit 0; fi
else
  printf '本轮已跳过预规划，Nav2 仍会为各个实车目标规划路径。\n'
fi

printf '地图：%s\n' "$maps"
if [[ "$cycles" == 0 ]]; then
  printf '将持续按上述顺序循环行驶，直至 Ctrl+C 取消或导航失败。\n'
else
  printf '将按上述顺序行驶 %s 轮。\n' "$cycles"
fi
if ! read -r -p '确认现场安全、底盘控制权空闲后，输入 START 发车，其他输入退出：' answer ||
    [[ "$answer" != START ]]; then
  printf '已取消发车。\n'
  exit 0
fi
[[ "$(output_dir "$(managed_container navigation)")" == "$output" ]] || fail '导航实例有变，请重新启动。'
[[ $(sha256sum < "$route_file") == "$route_digest" ]] || fail '点位发生变化，请重新核对路线。'
python3 "$FUNCTIONS_DIR/check_navigation_idle.py"
exec "${runner[@]}" --execute
