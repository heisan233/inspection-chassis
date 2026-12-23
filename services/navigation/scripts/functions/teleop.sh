#!/usr/bin/env bash
source "$(dirname -- "${BASH_SOURCE[0]}")/common.sh"

speed=$NAV_TELEOP_SPEED
turn=$NAV_TELEOP_TURN
while (( $# > 0 )); do
  case "$1" in
    -h|--help)
      printf '用法：bash teleop.sh [--speed 米/秒] [--turn 弧度/秒]\n从宿主机启动键盘控制。\n'
      exit 0 ;;
    --speed) [[ $# -ge 2 ]] || fail "$1 需要速度"; speed=$2; shift 2 ;;
    --turn) [[ $# -ge 2 ]] || fail "$1 需要速度"; turn=$2; shift 2 ;;
    *) fail "未知参数：$1" ;;
  esac
done
speeds=$(teleop_speeds "$speed" "$turn")
read -r speed turn <<< "$speeds"
[[ -t 0 ]] || fail '键盘控制需要交互终端，请从底盘桌面或 ssh -t 启动。'
name=$(managed_container mapping)
output=$(output_dir "$name")
if container_exists "$NAV_NAVIGATION_CONTAINER"; then
  fail '当前存在导航容器，请先结束导航任务再进行建图键盘控制。'
fi
exec 9>"$output/.teleop.lock"
flock -n 9 || fail '本轮已有键盘控制程序运行。'
load_host_ros
printf '确认现场安全后，通过键盘手动控制底盘，Ctrl+C 退出。\n'
exec ros2 run teleop_twist_keyboard teleop_twist_keyboard \
  --ros-args -p "speed:=$speed" -p "turn:=$turn"
