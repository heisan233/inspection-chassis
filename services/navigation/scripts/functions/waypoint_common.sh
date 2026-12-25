#!/usr/bin/env bash
source "$(dirname -- "${BASH_SOURCE[0]}")/common.sh"

run=$NAV_WAYPOINT_RUN
pcd=moving.pcd
map_yaml=moving.yaml
rviz_mode=$NAV_RVIZ_MODE

# 两个入口共用建图结果目录和显示参数。
parse_waypoint_option() {
  case "$1" in
    --rviz) rviz_mode=on ;;
    --no-rviz) rviz_mode=off ;;
    --pcd|--yaml)
      [[ $# -ge 2 && -n "$2" ]] || fail "$1 需要文件名"
      if [[ $1 == --pcd ]]; then pcd=$2; else map_yaml=$2; fi ;;
    -*) fail "未知参数：$1" ;;
    *) [[ -z "$explicit_run" ]] || fail '只能指定一个建图结果目录。'
       run=$1
       explicit_run=true ;;
  esac
}
explicit_run=

# 相对点位文件名以所选地图目录为基准，绝对路径允许复用单独保存的路线。
waypoint_route_path() {
  if [[ "$2" == /* ]]; then
    printf '%s\n' "$2"
  else
    printf '%s/%s\n' "$1" "$2"
  fi
}

choose_waypoint_map() {
  local mode=$1 index answer path label
  local route_name=${2:-routes.yaml}
  local candidates=()
  check_rviz_mode "$rviz_mode"
  rviz_options=()
  case "$rviz_mode" in
    on) rviz_options=(--rviz) ;;
    off) rviz_options=(--no-rviz) ;;
  esac
  if [[ -z "$run" ]]; then
    for path in "$NAV_RESULTS_ROOT"/*/mapping/maps; do
      [[ -d "$path" ]] || continue
      if validate_maps "$path" "$pcd" "$map_yaml" 2>/dev/null; then
        candidates+=("${path%/mapping/maps}")
      fi
    done
    (( ${#candidates[@]} )) || fail "未找到可用地图，请检查 $NAV_RESULTS_ROOT。"
    printf '请选择建图结果目录：\n'
    # 地图是否已采点只影响可用性，不能改变两个入口的编号。
    local available=()
    for index in "${!candidates[@]}"; do
      label=
      path=$(waypoint_route_path "${candidates[index]}/mapping/maps" "$route_name")
      if [[ "$mode" == navigation && ( ! -f "$path" || ! -s "$path" || ! -r "$path" ) ]]; then
        label="（点位文件缺失、为空或不可读，无法导航）"
      else
        available[index]=true
      fi
      printf '  %d) %s%s\n' "$((index + 1))" "${candidates[index]}" "$label"
    done
    (( ${#available[@]} )) || fail "没有可导航的地图，请先采点或用 --routes 指定点位文件。"
    while true; do
      read -r -p '请输入地图编号：' answer || fail '未选择地图。'
      if [[ ! "$answer" =~ ^[1-9][0-9]{0,7}$ ]] || (( answer > ${#candidates[@]} )); then
        printf '地图编号无效，请重新选择。\n' >&2
      elif [[ -z ${available[answer - 1]:-} ]]; then
        printf '该地图没有可用的点位文件，请重新选择。\n' >&2
      else
        run=${candidates[answer - 1]}
        break
      fi
    done
  fi
  [[ -d "$run/mapping/maps" ]] || fail "找不到地图目录：$run/mapping/maps"
  run=$(cd -- "$run" && pwd -P)
  maps="$run/mapping/maps"
  validate_maps "$maps" "$pcd" "$map_yaml"
  if [[ "$mode" == navigation ]]; then
    route_file=$(waypoint_route_path "$maps" "$route_name")
    [[ -f "$route_file" && -s "$route_file" && -r "$route_file" ]] ||
      fail "点位文件缺失、为空或不可读：$route_file"
  fi
  printf '本轮地图：%s\n' "$maps"
  if container_running inspection-navigation; then
    fail '整机巡检导航正在运行，请先协调使用。'
  fi
}

# 只结束本工具管理的、仍与预期结果目录对应的实例。
stop_waypoint_navigation() {
  local expected=$1 current
  current=$(managed_container navigation)
  [[ "$(output_dir "$current")" == "$expected" ]] || fail '导航实例已切换，停止操作中止。'
  bash "$SCRIPT_DIR/start_navigation.sh" --stop
}
