#!/usr/bin/env bash
source "$(dirname -- "${BASH_SOURCE[0]}")/common.sh"

usage() {
  cat <<'HELP'
用法：bash run_offline.sh --bag <ROS 2 录包目录>
       [--mapping-rate 速率] [--localization-rate 速率]
       [--occupied-radius 格数] [--nav2-map <其他配套 YAML>] [--output-dir 结果根目录]
使用 ROG ARM64 容器进行离线建图、ICP 定位和纯路径规划。
HELP
}
bag=
mapping_rate=$NAV_OFFLINE_MAPPING_RATE
localization_rate=$NAV_OFFLINE_LOCALIZATION_RATE
occupied_radius=$NAV_OFFLINE_OCCUPIED_RADIUS
nav2_map=

while (( $# > 0 )); do
  case "$1" in
    -h|--help) usage; exit 0 ;;
    --bag|--mapping-rate|--localization-rate|--occupied-radius|--nav2-map|--output-dir)
      [[ $# -ge 2 ]] || fail "$1 需要参数值"
      case "$1" in
        --bag) bag=$2 ;;
        --mapping-rate) mapping_rate=$2 ;;
        --localization-rate) localization_rate=$2 ;;
        --occupied-radius) occupied_radius=$2 ;;
        --nav2-map) nav2_map=$2 ;;
        --output-dir) NAV_OFFLINE_RESULTS_ROOT=$2 ;;
      esac
      shift 2 ;;
    *) fail "未知参数：$1" ;;
  esac
done
[[ -n "$bag" ]] || { usage; exit 1; }
[[ -f "$bag/metadata.yaml" ]] || fail "录包目录中缺少 metadata.yaml：$bag"
bag=$(cd -- "$bag" && pwd)
[[ -f "$NAV_OFFLINE_INSTALL/setup.bash" ]] ||
  fail "缺少 ARM64 安装产物：$NAV_OFFLINE_INSTALL，请先按 README 编译工作区。"
install_dir=$(cd -- "$NAV_OFFLINE_INSTALL" && pwd)
tools_dir="$NAV_DIR/docker/arm64"
[[ -f "$tools_dir/offline_test.py" ]] || fail '缺少 offline_test.py。'

map_mount=()
container_map=
if [[ -n "$nav2_map" ]]; then
  [[ -f "$nav2_map" ]] || fail "地图 YAML 不存在：$nav2_map"
  nav2_map=$(realpath -- "$nav2_map")
  map_mount=(--mount "type=bind,source=$(dirname -- "$nav2_map"),target=/reference-map,readonly")
  container_map="/reference-map/$(basename -- "$nav2_map")"
fi
python3 - "$mapping_rate" "$localization_rate" "$occupied_radius" <<'PY'
import math
import sys

try:
    rates = list(map(float, sys.argv[1:3]))
    radius = int(sys.argv[3])
    if not all(math.isfinite(rate) and rate > 0 for rate in rates) or radius < 0:
        raise ValueError
except ValueError:
    sys.exit("回放速率必须大于 0，occupied-radius 必须为非负整数。")
PY

image=$(image_id "$NAV_OFFLINE_IMAGE")
arch=$(docker run --rm --network none --pull never --platform linux/arm64 \
  "$NAV_OFFLINE_IMAGE" dpkg --print-architecture) ||
  fail '无法执行 ARM64 镜像，请按 README 检查 ROG 的 QEMU/binfmt 注册。'
[[ "$arch" == arm64 ]] || fail "容器架构应为 arm64，实际为 $arch。"

run=$(new_timestamp_dir "$NAV_OFFLINE_RESULTS_ROOT" rog-offline)
mkdir -p "$run/fastlio-runtime/Log"
write_info "$run/run-info.json" 'mode=offline' "image=$NAV_OFFLINE_IMAGE" "image_id=$image" \
  "bag=$bag" "install=$install_dir" "mapping_rate=$mapping_rate" \
  "localization_rate=$localization_rate" "occupied_radius=$occupied_radius" \
  "nav2_map=$nav2_map" 'ros_domain_id=79' 'ros_localhost_only=1'
printf '离线结果目录：%s\n' "$run"

docker run --rm --init --pull never --platform linux/arm64 --network none \
  --user "$(id -u):$(id -g)" -e HOME=/tmp \
  -e ROS_DOMAIN_ID=79 -e ROS_LOCALHOST_ONLY=1 -e RMW_IMPLEMENTATION=rmw_fastrtps_cpp \
  -e PYTHONDONTWRITEBYTECODE=1 -e OMP_NUM_THREADS=2 -e OPENBLAS_NUM_THREADS=1 \
  --mount "type=bind,source=$install_dir,target=/artifacts/install,readonly" \
  --mount "type=bind,source=$tools_dir,target=/nav-tools,readonly" \
  --mount "type=bind,source=$bag,target=/recording,readonly" \
  --mount "type=bind,source=$run,target=/results" \
  --mount "type=bind,source=$run/fastlio-runtime,target=/ros2_ws/src/FAST_LIO" \
  "${map_mount[@]}" "$NAV_OFFLINE_IMAGE" bash -ec '
    source /opt/ros/humble/setup.bash
    source /artifacts/install/setup.bash
    python3 /nav-tools/offline_test.py mapping --bag /recording --output-dir /results \
      --rate "$1" --occupied-radius "$3"
    args=(localization --bag /recording --output-dir /results --rate "$2")
    if [[ -n "$4" ]]; then
      args+=(--nav2-map "$4")
    fi
    exec python3 /nav-tools/offline_test.py "${args[@]}"
  ' bash "$mapping_rate" "$localization_rate" "$occupied_radius" "$container_map" \
  2>&1 | tee "$run/console.log"

printf '离线建图、定位和规划已完成：%s\n' "$run"
