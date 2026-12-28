#!/usr/bin/env bash
source "$(dirname -- "${BASH_SOURCE[0]}")/common.sh"

usage() {
  cat <<'HELP'
用法：
  bash start_navigation.sh <建图结果总目录> [--pcd 文件名] [--yaml 文件名] [--no-wait]
  bash start_navigation.sh --map-dir <地图目录> [--pcd 文件名] [--yaml 文件名] [--no-wait]
默认加载 moving.pcd 和 moving.yaml，导航结果按时间存入对应目录。
HELP
}
run=
maps=
pcd=moving.pcd
yaml_file=moving.yaml
wait_ready=true

while (( $# > 0 )); do
  case "$1" in
    -h|--help) usage; exit 0 ;;
    --map-dir) [[ $# -ge 2 ]] || fail "$1 需要目录"; maps=$2; shift 2 ;;
    --pcd) [[ $# -ge 2 ]] || fail "$1 需要文件名"; pcd=$2; shift 2 ;;
    --yaml) [[ $# -ge 2 ]] || fail "$1 需要文件名"; yaml_file=$2; shift 2 ;;
    --no-wait) wait_ready=false; shift ;;
    -*) fail "未知参数：$1" ;;
    *) [[ -z "$run" ]] || fail '只能指定一个建图结果目录'; run=$1; shift ;;
  esac
done
if [[ -n "$run" && -n "$maps" ]]; then
  fail '建图结果目录和 --map-dir 请选择一种。'
fi
if [[ -n "$run" ]]; then
  [[ -d "$run/mapping/maps" ]] || fail "找不到建图地图目录：$run/mapping/maps"
  run=$(cd -- "$run" && pwd -P)
  maps="$run/mapping/maps"
elif [[ -n "$maps" ]]; then
  [[ -d "$maps" ]] || fail "地图目录不存在：$maps"
  maps=$(cd -- "$maps" && pwd -P)
else
  usage
  exit 1
fi
validate_maps "$maps" "$pcd" "$yaml_file"

check_dds
image=$(image_id "$NAV_IMAGE")
lock_live_operations
check_no_live_container
if [[ -z "$run" ]]; then
  run=$(new_timestamp_dir "$NAV_RESULTS_ROOT" jetson-nav)
  origin=$(realpath --relative-to="$run" -- "$maps")
  write_live_info "$run/run-info.json" navigation "$run" "$image" "map_source=$origin"
fi
output=$(new_timestamp_dir "$run/navigation" nav)
mkdir -p "$output"/{config,logs}
params=/artifacts/install/navigation/share/navigation/config/robots/mid360s_robot/nav2_params.yaml
origin=$(realpath --relative-to="$output" -- "$maps")
write_live_info "$output/run-info.json" navigation "$run" "$image" \
  "map_source=$origin" "pcd=$pcd" "nav2_map=$yaml_file" "params_file=$params" \
  "pcd_sha256=$(sha256sum < "$maps/$pcd" | cut -d ' ' -f 1)" \
  "yaml_sha256=$(sha256sum < "$maps/$yaml_file" | cut -d ' ' -f 1)"

launch_live navigation "$NAV_NAVIGATION_CONTAINER" "$run" "$output" /results/logs/navigation-stack.log "$maps" \
  ros2 launch navigation navigation_stack.launch.py \
  "params_file:=$params" publish_initial_pose:=false \
  "open3d_map:=/maps/$pcd" "nav2_map:=/maps/$yaml_file" \
  ros_log_dir:=/results/logs/ros-navigation

printf '本轮导航结果：%s\n导航日志：%s/logs/navigation-stack.log\n' "$output" "$output"
if ! docker exec "$NAV_NAVIGATION_CONTAINER" cp "$params" \
  /artifacts/install/fast_lio/share/fast_lio/config/mid360s.yaml \
  /artifacts/install/livox_ros_driver2/share/livox_ros_driver2/config/MID360s_config.json \
  /results/config/; then
  printf '未能复制配置快照，请检查导航日志。\n' >&2
fi
unlock_live_operations
if [[ "$wait_ready" == true ]]; then
  wait_navigation_ready "$NAV_NAVIGATION_CONTAINER" "$output"
fi
printf '本轮导航容器已启动。\n'
