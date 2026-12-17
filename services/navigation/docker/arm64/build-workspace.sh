#!/usr/bin/env bash
set -euo pipefail

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
workspace=$(cd -- "$script_dir/../../ws_nav" && pwd)
output_dir="$workspace/build/arm64"
image=inspection-navigation-arm64:dev

platform=$(docker image inspect "$image" --format '{{.Os}}/{{.Architecture}}')
if [[ "$platform" != linux/arm64 ]]; then
  printf '镜像 %s 的平台为 %s，需要 linux/arm64。\n' "$image" "$platform" >&2
  exit 1
fi

mkdir -p "$output_dir/log"
exec 9>"$output_dir/.build.lock"
if ! flock -n 9; then
  printf '已有编译任务正在使用 %s。\n' "$output_dir" >&2
  exit 1
fi
log_dir=$(mktemp -d "$output_dir/log/run-$(date +%Y%m%d-%H%M%S).XXXXXX")
printf '安装目录：%s/install\n本轮日志：%s\n' "$output_dir" "$log_dir"

docker run --rm -i --pull never --platform linux/arm64 --network none \
  --user "$(id -u):$(id -g)" --env HOME=/tmp \
  --mount "type=bind,source=$workspace/src,target=/ros2_ws/src,readonly" \
  --mount "type=bind,source=$script_dir,target=/nav-build,readonly" \
  --mount "type=bind,source=$output_dir,target=/artifacts" \
  "$image" bash -s -- "/artifacts/log/${log_dir##*/}" 2>&1 <<'CONTAINER' | tee "$log_dir/console.log"
set -eo pipefail
source /opt/ros/humble/setup.bash
test "$(dpkg --print-architecture)" = arm64
test "$ROS_DISTRO" = humble

log_dir=$1
export MAKEFLAGS=-j2 CMAKE_BUILD_PARALLEL_LEVEL=2
export ROS_LOG_DIR="$log_dir/ros"

colcon --log-base "$log_dir/colcon" build \
  --executor sequential --continue-on-error \
  --base-paths /ros2_ws/src \
  --build-base /artifacts/build --install-base /artifacts/install \
  --packages-select livox_ros_driver2 fast_lio open3d_loc navigation pcd2pgm \
  --event-handlers console_direct+ \
  --cmake-args -DBUILD_TESTING=OFF -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_PROJECT_INCLUDE=/nav-build/resolve-libraries.cmake

source /artifacts/install/setup.bash
for artifact in \
  livox_ros_driver2/lib/livox_ros_driver2/livox_ros_driver2_node \
  fast_lio/lib/fast_lio/fastlio_mapping \
  open3d_loc/lib/open3d_loc/global_localization_node \
  navigation/lib/libfinal_pose_controller.so \
  pcd2pgm/lib/pcd2pgm/pcd2pgm_node; do
  LC_ALL=C readelf -h "/artifacts/install/$artifact" |
    awk '/Machine:/ { arm64 = ($2 == "AArch64") } END { exit !arm64 }'
  linked=$(LC_ALL=C ldd "/artifacts/install/$artifact")
  if grep -F 'not found' <<<"$linked"; then
    printf '%s 缺少动态库。\n' "$artifact" >&2
    exit 1
  fi
  printf '%s AArch64，动态库检查通过。\n' "$artifact"
done

ros2 launch navigation navigation_stack.launch.py --show-args > "$log_dir/navigation-launch-args.txt"
grep -Fq "'start_livox':" "$log_dir/navigation-launch-args.txt"
printf '%s\n' '导航启动参数检查通过。'
CONTAINER
