#!/usr/bin/env bash
source "$(dirname -- "${BASH_SOURCE[0]}")/common.sh"

usage() {
  cat <<'HELP'
用法：bash save_map.sh [--resolution 米] [--z-min 米] [--z-max 米]
                        [--padding 米] [--occupied-radius 格数] [--convert-only]
默认调用 FAST-LIO 存图，再转换 2D 地图。--convert-only 使用已保存的 PCD 重新转换。
HELP
}
resolution=$NAV_MAP_RESOLUTION
z_min=$NAV_MAP_Z_MIN
z_max=$NAV_MAP_Z_MAX
padding=$NAV_MAP_PADDING
occupied_radius=$NAV_MAP_OCCUPIED_RADIUS
convert_only=false

while (( $# > 0 )); do
  case "$1" in
    -h|--help) usage; exit 0 ;;
    --convert-only) convert_only=true; shift ;;
    --resolution|--z-min|--z-max|--padding|--occupied-radius)
      [[ $# -ge 2 ]] || fail "$1 需要参数值"
      case "$1" in
        --resolution) resolution=$2 ;;
        --z-min) z_min=$2 ;;
        --z-max) z_max=$2 ;;
        --padding) padding=$2 ;;
        --occupied-radius) occupied_radius=$2 ;;
      esac
      shift 2 ;;
    *) fail "未知参数：$1" ;;
  esac
done
validate_map_parameters "$resolution" "$z_min" "$z_max" "$padding" "$occupied_radius"

lock_live_operations
name=$(managed_container mapping)
output=$(output_dir "$name")
maps="$output/maps"
pending="$maps/.pending"
mkdir -p "$pending" "$output/logs"
stamp=$(date -u +%Y%m%d-%H%M%SZ)
save_log="$output/logs/map-save-$stamp.log"

archive_map_set() {
  local directory=$1 prefix=$2 action=$3 backup
  local files=() filename
  for filename in moving.pcd moving.pgm moving.yaml; do
    if [[ -f "$directory/$filename" ]]; then
      files+=("$directory/$filename")
    fi
  done
  if (( ${#files[@]} > 0 )); then
    backup=$(new_timestamp_dir "$maps/archive" "$prefix")
    "$action" -- "${files[@]}" "$backup/"
    printf '旧地图文件已归档：%s\n' "$backup"
  fi
}

if [[ "$convert_only" == true ]]; then
  if [[ ! -s "$pending/moving.pcd" ]]; then
    [[ -s "$maps/moving.pcd" ]] || fail '没有已保存的 PCD 可用于重新转换。'
    cp -- "$maps/moving.pcd" "$pending/moving.pcd"
  fi
else
  # FAST-LIO 先写入暂存目录，转换成功后再发布到 maps，保留原有有效地图。
  archive_map_set "$pending" pending mv
  docker exec "$name" "$ENTRYPOINT" ros2 run navigation save_fastlio_map.py \
    --timeout "$NAV_MAP_SAVE_TIMEOUT" 2>&1 | tee "$save_log"
fi
[[ -s "$pending/moving.pcd" ]] || fail "存图未生成有效 PCD，请查看 $save_log"
# 转换失败时暂存 PCD 保留，可用 --convert-only 重试。
rm -f -- "$pending/moving.pgm" "$pending/moving.yaml"
docker exec "$name" "$ENTRYPOINT" ros2 run navigation pointcloud_to_nav2_map.py \
  --input /results/maps/.pending/moving.pcd \
  --output /results/maps/.pending/moving \
  --resolution "$resolution" --z-min "$z_min" --z-max "$z_max" \
  --padding "$padding" --occupied-radius "$occupied_radius" \
  2>&1 | tee -a "$save_log"
validate_maps "$pending" moving.pcd moving.yaml
[[ -s "$pending/moving.pgm" ]] || fail '转换未生成 PGM。'

# 新地图验证通过后归档原成套文件，再发布新的三份地图文件。
archive_map_set "$maps" map cp
mv -- "$pending/moving.pcd" "$pending/moving.pgm" "$pending/moving.yaml" "$maps/"
write_info "$output/map-summary.json" 'success=true' \
  "resolution=$resolution" "z_min=$z_min" "z_max=$z_max" "padding=$padding" \
  "occupied_radius=$occupied_radius" "pcd=$maps/moving.pcd" "yaml=$maps/moving.yaml" \
  "pcd_sha256=$(sha256sum < "$maps/moving.pcd" | cut -d ' ' -f 1)" \
  "pgm_sha256=$(sha256sum < "$maps/moving.pgm" | cut -d ' ' -f 1)" \
  "yaml_sha256=$(sha256sum < "$maps/moving.yaml" | cut -d ' ' -f 1)"
printf '地图已保存：%s\n' "$maps"
ls -lh "$maps"/moving.{pcd,pgm,yaml}
printf '可执行 stop.sh mapping 结束建图。\n'
