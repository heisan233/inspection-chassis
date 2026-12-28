#!/usr/bin/env bash
source "$(dirname -- "${BASH_SOURCE[0]}")/functions/common.sh"

usage() {
  cat <<'HELP'
用法：
  bash scripts/start_navigation.sh <建图结果总目录> [--pcd 文件名] [--yaml 文件名]
  bash scripts/start_navigation.sh --map-dir <地图目录> [--pcd 文件名] [--yaml 文件名]
  可选：--rviz / --no-rviz、--no-wait
  bash scripts/start_navigation.sh --rviz-only
  bash scripts/start_navigation.sh --stop
默认按图形会话自动开启 RViz，导航容器在后台运行。由用户发布导航目标。
HELP
}

case "${1:-}" in
  -h|--help|'') usage; exit 0 ;;
  --stop)
    [[ $# -eq 1 ]] || fail '--stop 无需其他参数。'
    name=$(managed_container navigation)
    output=$(output_dir "$name")
    bash "$FUNCTIONS_DIR/stop.sh" navigation
    stop_rviz_for_output "$output"
    exit 0 ;;
  --rviz-only)
    [[ $# -eq 1 ]] || fail '--rviz-only 无需其他参数。'
    name=$(managed_container navigation)
    output=$(output_dir "$name")
    start_rviz_background navigation "$output" on
    exit 0 ;;
esac

rviz_mode=$NAV_RVIZ_MODE
args=()
while (( $# > 0 )); do
  case "$1" in
    -h|--help) usage; exit 0 ;;
    --rviz) rviz_mode=on; shift ;;
    --no-rviz) rviz_mode=off; shift ;;
    *) args+=("$1"); shift ;;
  esac
done
check_rviz_mode "$rviz_mode"
bash "$FUNCTIONS_DIR/start_navigation.sh" "${args[@]}"
name=$(managed_container navigation)
output=$(output_dir "$name")
if ! start_rviz_background navigation "$output" "$rviz_mode"; then
  if [[ "$rviz_mode" == on ]]; then
    fail '指定启动的 RViz 未能运行，导航容器和日志已保留。'
  fi
  printf '可通过 ROS 2 Action 发布目标，稍后使用 --rviz-only 重试。\n' >&2
fi
printf '导航在后台运行，结束时执行：bash scripts/start_navigation.sh --stop\n'
