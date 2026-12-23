#!/usr/bin/env bash
source "$(dirname -- "${BASH_SOURCE[0]}")/common.sh"

case "${1:-}" in
  -h|--help|'') printf '用法：bash start_rviz.sh mapping|navigation\n'; exit 0 ;;
  mapping) rviz_config="$NAV_DIR/ws_nav/src/FAST_LIO/rviz/fastlio.rviz" ;;
  navigation) rviz_config="$NAV_DIR/ws_nav/src/navigation/rviz/navigation.rviz" ;;
  *) fail "未知运行类型：$1" ;;
esac
[[ $# -eq 1 ]] || fail '只需要 mapping 或 navigation 一个参数。'
[[ -n ${DISPLAY:-} || -n ${WAYLAND_DISPLAY:-} ]] ||
  fail '当前终端没有图形显示，请在底盘桌面终端启动 RViz。'
[[ -f "$rviz_config" ]] || fail "RViz 配置不存在：$rviz_config"
load_host_ros
printf '加载 RViz 配置：%s\n' "$rviz_config"
exec rviz2 -d "$rviz_config"
