#!/usr/bin/env bash
source "$(dirname -- "${BASH_SOURCE[0]}")/functions/waypoint_common.sh"

while (( $# )); do
  case "$1" in
    -h|--help)
      cat <<'HELP'
用法：bash scripts/start_waypoint_recording.sh [建图结果总目录] [--pcd 文件名] [--yaml 文件名]
                                      [--rviz | --no-rviz]
默认使用 NAV_WAYPOINT_RUN，留空则按编号选图。空格暂存，停车后 Ctrl+C 保存并关闭本轮导航。
HELP
      exit 0 ;;
    --pcd|--yaml) parse_waypoint_option "$@"; shift 2 ;;
    *) parse_waypoint_option "$@"; shift ;;
  esac
done
[[ -t 0 ]] || fail '采点需要交互终端，请使用底盘桌面或 ssh -t。'
choose_waypoint_map recording
export WAYPOINT_RVIZ_MODE="$rviz_mode"
exec python3 "$FUNCTIONS_DIR/record_waypoint.py" "$run" --pcd "$pcd" --yaml "$map_yaml"
