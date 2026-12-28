#!/usr/bin/env bash
source "$(dirname -- "${BASH_SOURCE[0]}")/waypoint_common.sh"

(( $# >= 5 )) || fail '请从 record_waypoint.py 指定建图结果目录启动采点。'
run=$1 pcd=$2 map_yaml=$3 tf_max_age=$4 wait_timeout=$5
shift 5

load_host_ros
# 采点使用自己的导航容器。避免与整机部署的导航实例重复接入雷达。
if container_running inspection-navigation; then
  fail '整机巡检的 inspection-navigation 正在运行，请先协调导航使用。'
fi
rviz_args=()
case "${WAYPOINT_RVIZ_MODE:-auto}" in
  on) rviz_args=(--rviz) ;;
  off) rviz_args=(--no-rviz) ;;
esac
bash "$SCRIPT_DIR/start_navigation.sh" "$run" --pcd "$pcd" --yaml "$map_yaml" "${rviz_args[@]}"

name=$(managed_container navigation)
output=$(output_dir "$name")
session=$(mktemp -d "$output/.waypoint-control.XXXXXX")
exec 7>"$session/lease"
flock -x 7
control=(bash "$FUNCTIONS_DIR/teleop.sh" --navigation "$output" --waypoint-session "$session")
terminal=

finish_control() {
  local status=$? attempt
  trap - EXIT
  exec 7>&-
  for ((attempt=0; attempt<80; attempt++)); do
    if [[ -z "$terminal" ]] || ! kill -0 "$terminal" 2>/dev/null; then
      if [[ ! -e "$output/.teleop.lock" ]] || flock -n "$output/.teleop.lock" true; then
        break
      fi
    fi
    sleep 0.1
  done
  if ((attempt == 80)) || [[ -f "$session/status" && $(<"$session/status") == failed ]]; then
    printf '键盘控制未确认正常退出，请在现场确认底盘停稳。\n' >&2
    status=1
  elif [[ -f "$session/status" ]]; then
    printf '本轮键盘控制已退出。\n'
  fi
  rm -f -- "$session/lease" "$session/status"
  rmdir -- "$session"
  if (( status == 0 )); then
    stop_waypoint_navigation "$output"
  else
    printf '采点未正常结束，保留导航容器供检查。确认停稳后执行 bash scripts/start_navigation.sh --stop。\n' >&2
  fi
  exit "$status"
}
trap finish_control EXIT
# 当前终端的 Ctrl+C 由采点程序保存本轮点位，随后由此进程收尾控制端。
trap ':' INT

show_control_command() {
  printf '请在另一个底盘终端执行键盘控制：\n'
  printf ' %q' "${control[@]}"
  printf '\n'
}

window=()
if [[ -n ${DISPLAY:-} ]] && command -v xterm >/dev/null; then
  window=(xterm +hold -T '巡检点位采集 · 底盘键盘控制' -e)
elif [[ -n ${DISPLAY:-}${WAYLAND_DISPLAY:-} ]] && command -v gnome-terminal >/dev/null; then
  window=(gnome-terminal --wait --window --title='巡检点位采集 · 底盘键盘控制' --)
fi
if (( ${#window[@]} )); then
  setsid "${window[@]}" "${control[@]}" 7>&- \
    </dev/null >"$output/logs/waypoint-teleop-terminal.log" 2>&1 &
  terminal=$!
  sleep 0.5
  if ! kill -0 "$terminal" 2>/dev/null; then
    printf '控制窗口已退出，日志：%s/logs/waypoint-teleop-terminal.log\n' "$output" >&2
    terminal=
    show_control_command
  else
    printf '已打开底盘键盘控制窗口。\n'
  fi
else
  show_control_command
fi

printf '采集完成并停稳后，在此终端按 Ctrl+C 保存点位并退出键盘控制。控制退出后自动关闭本轮采点容器。\n'
python3 "$FUNCTIONS_DIR/record_waypoint.py" --map-dir "$run/mapping/maps" \
  --pcd "$pcd" --yaml "$map_yaml" --tf-max-age "$tf_max_age" --wait-timeout "$wait_timeout" "$@" 7>&-
