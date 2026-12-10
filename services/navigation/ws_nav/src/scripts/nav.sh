#!/usr/bin/env bash

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)" || exit 1
maps_dir="$(cd -- "$script_dir/../navigation/maps" && pwd)" || exit 1

ros2 launch navigation navigation_stack.launch.py \
    robot_name:=mid360s_robot \
    nav2_params_basename:=nav2_params.yaml \
    fastlio_config_file:=mid360s.yaml \
    livox_launch_file:=msg_MID360s_launch.py \
    "open3d_map:=$maps_dir/Exhibition_1.pcd" \
    "nav2_map:=$maps_dir/Exhibition_1.yaml" \
    nav_to_pose_bt:=wait_first \
    start_livox:=true \
    enable_target_delta_monitor:=true \
    use_velocity_smoother:=false \
    navigation_rviz:=false \
    fastlio_rviz:=false
