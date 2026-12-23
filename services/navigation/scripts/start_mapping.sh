#!/usr/bin/env bash
source "$(dirname -- "${BASH_SOURCE[0]}")/functions/common.sh"

usage() {
  cat <<'HELP'
用法：bash scripts/start_mapping.sh [选项]
  --record / --no-record       是否录包（默认不录制）
  --output-dir <目录>          指定结果根目录，在其中按 UTC 时间创建本轮目录
  --rviz / --no-rviz           启用或关闭 RViz（默认按图形会话自动选择）
  --auto-save / --no-auto-save 退出键盘控制后自动存图、转档和停止（默认开启）
  --resolution <米>           地图分辨率
  --z-min <米> --z-max <米>     PCD 高度投影区间
  --padding <米>               地图边缘留白
  --occupied-radius <格>       障碍物额外外扩
  --speed <m/s> --turn <rad/s>  键盘控制初始速度
  --no-teleop                  仅启动建图，按需手动存图和结束
  --save [存图参数]            将当前建图的 PCD 保存并转换为 2D 地图
  --stop                      正常结束录包、建图容器及该轮 RViz
  --rviz-only                 打开正在运行的建图对应的 RViz
  --offline --bag <目录>      从 ROG 运行离线建图、定位及规划
HELP
}

case "${1:-}" in
  --offline) shift; exec bash "$FUNCTIONS_DIR/run_offline.sh" "$@" ;;
  --save)
    shift
    name=$(managed_container mapping)
    output=$(output_dir "$name")
    ensure_teleop_inactive "$output"
    exec bash "$FUNCTIONS_DIR/save_map.sh" "$@" ;;
  --stop)
    [[ $# -eq 1 ]] || fail '--stop 无需其他参数。'
    name=$(managed_container mapping)
    output=$(output_dir "$name")
    ensure_teleop_inactive "$output"
    if ! bash "$FUNCTIONS_DIR/record_bag.sh" --stop; then
      printf '录包状态存在异常，保留已有录包文件，并在确认录包锁释放后停止。\n' >&2
    fi
    bash "$FUNCTIONS_DIR/stop.sh" mapping
    stop_rviz_for_output "$output"
    exit 0 ;;
  --rviz-only)
    [[ $# -eq 1 ]] || fail '--rviz-only 无需其他参数。'
    name=$(managed_container mapping)
    output=$(output_dir "$name")
    start_rviz_background mapping "$output" on
    exit 0 ;;
esac

record=$NAV_RECORD_BAG
auto_save=$NAV_AUTO_SAVE
rviz_mode=$NAV_RVIZ_MODE
teleop=true
results_root=$NAV_RESULTS_ROOT
resolution=$NAV_MAP_RESOLUTION
z_min=$NAV_MAP_Z_MIN
z_max=$NAV_MAP_Z_MAX
padding=$NAV_MAP_PADDING
radius=$NAV_MAP_OCCUPIED_RADIUS
speed=$NAV_TELEOP_SPEED
turn=$NAV_TELEOP_TURN

while (( $# > 0 )); do
  case "$1" in
    -h|--help) usage; exit 0 ;;
    --record) record=true; shift ;;
    --no-record) record=false; shift ;;
    --rviz) rviz_mode=on; shift ;;
    --no-rviz) rviz_mode=off; shift ;;
    --auto-save) auto_save=true; shift ;;
    --no-auto-save) auto_save=false; shift ;;
    --no-teleop) teleop=false; shift ;;
    --output-dir|--resolution|--z-min|--z-max|--padding|--occupied-radius|--speed|--turn)
      [[ $# -ge 2 ]] || fail "$1 需要参数值。"
      case "$1" in
        --output-dir) results_root=$2 ;;
        --resolution) resolution=$2 ;;
        --z-min) z_min=$2 ;;
        --z-max) z_max=$2 ;;
        --padding) padding=$2 ;;
        --occupied-radius) radius=$2 ;;
        --speed) speed=$2 ;;
        --turn) turn=$2 ;;
      esac
      shift 2 ;;
    *) fail "未知参数：$1" ;;
  esac
done
[[ "$record" == true || "$record" == false ]] || fail 'NAV_RECORD_BAG 应为 true 或 false。'
[[ "$auto_save" == true || "$auto_save" == false ]] || fail 'NAV_AUTO_SAVE 应为 true 或 false。'
[[ -n "$results_root" ]] || fail '输出目录不能为空。'
check_rviz_mode "$rviz_mode"
validate_map_parameters "$resolution" "$z_min" "$z_max" "$padding" "$radius"
teleop_speeds "$speed" "$turn" >/dev/null
if [[ "$teleop" == true && ! -t 0 ]]; then
  fail '默认建图需要交互终端进行键盘控制，请使用 SSH 交互终端或 --no-teleop。'
fi

bash "$FUNCTIONS_DIR/start_mapping.sh" --output-dir "$results_root"
name=$(managed_container mapping)
output=$(output_dir "$name")
if [[ "$record" == true ]]; then
  if ! bash "$FUNCTIONS_DIR/record_bag.sh" --background; then
    bash "$FUNCTIONS_DIR/record_bag.sh" --stop || true
    fail '录包未能就绪，建图容器和诊断日志已保留。'
  fi
fi
if ! start_rviz_background mapping "$output" "$rviz_mode"; then
  if [[ "$rviz_mode" == on ]]; then
    if [[ "$record" == true ]]; then
      bash "$FUNCTIONS_DIR/record_bag.sh" --stop || true
    fi
    fail '指定启动的 RViz 未能运行，建图容器和日志已保留。'
  fi
  printf '可继续通过键盘和日志建图，稍后使用 --rviz-only 重试。\n' >&2
fi

if [[ "$teleop" == false ]]; then
  printf '建图已启动，手动操作模式：使用 --save 保存，再使用 --stop 结束。\n'
  exit 0
fi

# 键盘控制在主终端前台运行。用户 Ctrl+C 退出后继续进行本轮收尾。
trap ':' INT
control_status=0
bash "$FUNCTIONS_DIR/teleop.sh" --speed "$speed" --turn "$turn" || control_status=$?
trap - INT

# 先让 rosbag2 正常结束、保存 metadata，再存图或结束容器。
if [[ "$record" == true ]]; then
  bash "$FUNCTIONS_DIR/record_bag.sh" --stop
fi
if [[ "$control_status" != 0 && "$control_status" != 130 ]]; then
  fail '键盘控制异常退出，已保留建图容器及结果，请通过 --save 或 --stop 继续处理。'
fi

if [[ "$auto_save" == true ]]; then
  printf '键盘控制已退出，开始自动保存地图并转换为二维地图。\n'
  bash "$FUNCTIONS_DIR/save_map.sh" --resolution "$resolution" --z-min "$z_min" \
    --z-max "$z_max" --padding "$padding" --occupied-radius "$radius"
  bash "$FUNCTIONS_DIR/stop.sh" mapping
  stop_rviz_for_output "$output"
  printf '本轮建图已完成：%s\n' "$(dirname -- "$output")"
else
  printf '已结束键盘控制，建图容器正常保留。使用 --save 保存、--stop 结束。\n'
fi
