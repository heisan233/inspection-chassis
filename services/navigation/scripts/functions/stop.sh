#!/usr/bin/env bash
source "$(dirname -- "${BASH_SOURCE[0]}")/common.sh"

case "${1:-}" in
  -h|--help|'') printf '用法：bash stop.sh mapping|navigation\n'; exit 0 ;;
  mapping|navigation) mode=$1 ;;
  *) fail "未知运行类型：$1" ;;
esac
[[ $# -eq 1 ]] || fail '只需要 mapping 或 navigation 一个参数。'
lock_live_operations
name=$(managed_container "$mode")
output=$(output_dir "$name")
if [[ "$mode" == mapping ]]; then
  ensure_teleop_inactive "$output"
  if ! docker exec "$name" flock -n -E 75 "$BAG_LOCK" true; then
    fail '录包仍在运行或无法确认录包状态，请先在录包终端 Ctrl+C 正常停止录包。'
  fi
  if [[ ! -s "$output/maps/moving.pcd" ]]; then
    printf '提示：本轮尚未发布成套地图，请在需要时先执行 save_map.sh。\n'
  fi
else
  # 停止导航时尝试取消当前 Action。启动失败等情况下服务可能尚未就绪，
  # 使用有限等待时间，避免无法结束容器；停止前应在现场确认底盘停稳。
  printf '请求取消当前导航任务 ...\n'
  if ! docker exec "$name" timeout 12 "$ENTRYPOINT" ros2 service call \
    /navigate_to_pose/_action/cancel_goal action_msgs/srv/CancelGoal '{}' \
    > "$output/logs/navigation-cancel.log" 2>&1; then
    printf '取消服务未响应，请确认底盘已停稳。详情：%s/logs/navigation-cancel.log\n' "$output" >&2
  fi
fi
docker stop -t "$NAV_STOP_TIMEOUT" "$name"
# --rm 的删除动作可能晚于 docker stop 返回，等待名称可再次使用。
for ((attempt=0; attempt<50; attempt++)); do
  if ! container_exists "$name"; then
    break
  fi
  sleep 0.2
done
if container_exists "$name"; then
  fail "容器 $name 已收到停止请求，Docker 尚未完成清理，请稍后重试。"
fi
if [[ "$mode" == navigation ]]; then
  log="$output/logs/navigation-stack.log"
  succeeded=$(grep -cF 'Goal succeeded' "$log" 2>/dev/null || true)
  write_info "$output/stop-summary.json" 'success=true' "mode=$mode" \
    "container=$name" "goal_succeeded_log_count=${succeeded:-0}" "navigation_log=$log"
else
  write_info "$output/stop-summary.json" 'success=true' "mode=$mode" "container=$name"
fi
printf '已停止 %s，结果保留在 %s\n' "$name" "$output"
