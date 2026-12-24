#!/usr/bin/env bash
source "$(dirname -- "${BASH_SOURCE[0]}")/common.sh"

speed=$NAV_TELEOP_SPEED
turn=$NAV_TELEOP_TURN
nav_run=
waypoint_session=
while (( $# > 0 )); do
  case "$1" in
    -h|--help)
      printf '用法：bash teleop.sh [--navigation 导航结果目录] [--speed 米/秒] [--turn 弧度/秒]\n默认用于建图，采点时指定当前导航结果目录。\n'
      exit 0 ;;
    --navigation) [[ $# -ge 2 && -n "$2" ]] || fail "$1 需要导航结果目录"; nav_run=$2; shift 2 ;;
    --waypoint-session) [[ $# -ge 2 && -n "$2" ]] || fail "$1 需要采点会话目录"; waypoint_session=$2; shift 2 ;;
    --speed) [[ $# -ge 2 ]] || fail "$1 需要速度"; speed=$2; shift 2 ;;
    --turn) [[ $# -ge 2 ]] || fail "$1 需要速度"; turn=$2; shift 2 ;;
    *) fail "未知参数：$1" ;;
  esac
done
speeds=$(teleop_speeds "$speed" "$turn")
read -r speed turn <<< "$speeds"
[[ -t 0 ]] || fail '键盘控制需要交互终端，请从底盘桌面或 ssh -t 启动。'
[[ -z "$waypoint_session" || -n "$nav_run" ]] || fail '--waypoint-session 需要 --navigation。'
lock_live_operations
if [[ -n "$nav_run" ]]; then
  name=$(managed_container navigation)
  output=$(output_dir "$name")
  [[ "$nav_run" == "$output" ]] || fail '导航结果目录与当前采点容器不符。'
  if [[ -n "$waypoint_session" ]]; then
    [[ "$(dirname -- "$waypoint_session")" == "$output" &&
       "$(basename -- "$waypoint_session")" == .waypoint-control.* &&
       -f "$waypoint_session/lease" ]] || fail '采点会话已经结束或不属于当前导航。'
  fi
  # 与 run_waypoints.py 的实车导航模式共享控制锁。
  exec 10>"/tmp/inspection-navigation-route-${UID}.lock"
  flock -n 10 || fail '已有多点导航或采点键盘控制程序运行。'
else
  name=$(managed_container mapping)
  output=$(output_dir "$name")
  if container_exists "$NAV_NAVIGATION_CONTAINER"; then
    fail '当前存在导航容器，请先结束导航任务再进行建图键盘控制。'
  fi
fi
exec 9>"$output/.teleop.lock"
flock -n 9 || fail '本轮已有键盘控制程序运行。'
unlock_live_operations
load_host_ros

if [[ -n "$nav_run" ]]; then
  python3 "$FUNCTIONS_DIR/check_navigation_idle.py"
fi
printf '确认现场安全后，通过键盘手动控制底盘，Ctrl+C 退出。\n'
command=(ros2 run teleop_twist_keyboard teleop_twist_keyboard
  --ros-args -p "speed:=$speed" -p "turn:=$turn")
if [[ -n "$waypoint_session" ]]; then
  exec python3 "$FUNCTIONS_DIR/waypoint_teleop.py" "$waypoint_session" "${command[@]}"
fi
exec "${command[@]}"
