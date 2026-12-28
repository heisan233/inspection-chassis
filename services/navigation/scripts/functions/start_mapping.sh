#!/usr/bin/env bash
source "$(dirname -- "${BASH_SOURCE[0]}")/common.sh"

wait_ready=true
while (( $# > 0 )); do
  case "$1" in
    --no-wait) wait_ready=false; shift ;;
    --output-dir) [[ $# -ge 2 ]] || fail "$1 需要目录"; NAV_RESULTS_ROOT=$2; shift 2 ;;
    -h|--help)
      printf '用法：bash start_mapping.sh [--output-dir 结果根目录] [--no-wait]\n启动建图容器、雷达及 FAST-LIO，并创建本轮结果目录。\n'
      exit 0 ;;
    *) fail "未知参数：$1" ;;
  esac
done

check_dds
image=$(image_id "$NAV_IMAGE")
lock_live_operations
check_no_live_container
run=$(new_timestamp_dir "$NAV_RESULTS_ROOT" jetson-test)
output="$run/mapping"
mkdir -p "$output"/{maps/.pending,logs,config}
write_live_info "$run/run-info.json" mapping "$run" "$image" \
  'fastlio_config=mid360s.yaml' 'livox_launch=msg_MID360s_launch.py'

launch_live mapping "$NAV_MAPPING_CONTAINER" "$run" "$output" /results/logs/mapping-stack.log '' \
  ros2 launch navigation mapping.launch.py \
  fastlio_config_file:=mid360s.yaml livox_launch_file:=msg_MID360s_launch.py \
  use_sim_time:=false rviz:=false publish_static_map_to_odom:=false auto_save_map:=false \
  map_file_path:=/results/maps/.pending/moving.pcd ros_log_dir:=/results/logs/ros-mapping

printf '本轮结果目录：%s\n建图日志：%s/logs/mapping-stack.log\n' "$run" "$output"
# 留存此轮实际镜像中的车载配置。
if ! docker exec "$NAV_MAPPING_CONTAINER" cp \
  /artifacts/install/fast_lio/share/fast_lio/config/mid360s.yaml \
  /artifacts/install/livox_ros_driver2/share/livox_ros_driver2/config/MID360s_config.json \
  /results/config/; then
  printf '未能复制配置快照，请检查建图日志。\n' >&2
fi
unlock_live_operations
if [[ "$wait_ready" == true ]]; then
  wait_mapping_ready "$NAV_MAPPING_CONTAINER" "$output"
fi
printf '本轮建图容器已启动。\n'
