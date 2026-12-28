#!/usr/bin/env bash
source "$(dirname -- "${BASH_SOURCE[0]}")/common.sh"

usage() {
  printf '用法：bash record_bag.sh [--background] [额外 ROS 话题 ...] | --stop\n默认录制 /livox/lidar 和 /livox/imu，可在前台或后台录包。\n'
}

mode=foreground
case "${1:-}" in
  -h|--help) usage; exit 0 ;;
  --background) mode=background; shift ;;
  --stop) mode=stop; shift ;;
esac

name=$(managed_container mapping)
output=$(output_dir "$name")

stop_recording() {
  local state pid bag status deadline
  # 当前 UTC 时间后缀使用连字符，同时兼容旧检查允许的 T 格式。
  local bag_name_pattern='^bag(-[0-9]{8}[-T][0-9]{6}Z)?$'
  state=$(docker exec "$name" cat "$BAG_STATE" 2>/dev/null || true)
  if docker exec "$name" flock -n -E 75 "$BAG_LOCK" true; then
    if [[ -z "$state" ]]; then
      printf '当前没有录包任务。\n'
      return 0
    fi
  else
    status=$?
    [[ "$status" == 75 ]] || fail '无法确认当前录包状态。'
    [[ -n "$state" ]] || fail '录包由其他方式启动，请在原录包终端正常退出。'
    read -r pid bag <<< "$state"
    [[ "$pid" =~ ^[0-9]+$ && "$bag" =~ $bag_name_pattern ]] ||
      fail '录包状态文件无效。'
    # 只向当前容器中持有录包锁且命令确认为 ros2 bag record 的进程发送 SIGINT。
    docker exec "$name" bash -ec '
      pid=$1
      bag=$2
      command_line=$(tr "\000" " " < "/proc/$pid/cmdline")
      [[ "$command_line" == *"ros2 bag record"* && "$command_line" == *"/results/$bag"* ]]
      kill -INT "$pid"
    ' bash "$pid" "$bag" || fail "无法正常停止录包，请查看 $output/logs/$bag.log"
    deadline=$((SECONDS + NAV_RECORD_STOP_TIMEOUT))
    while (( SECONDS < deadline )); do
      if docker exec "$name" flock -n -E 75 "$BAG_LOCK" true; then
        break
      fi
      sleep 1
    done
    docker exec "$name" flock -n -E 75 "$BAG_LOCK" true ||
      fail '等待录包退出超时，请保留建图容器并检查录包日志。'
  fi
  read -r pid bag <<< "$state"
  [[ "$bag" =~ $bag_name_pattern && -s "$output/$bag/metadata.yaml" ]] ||
    fail '录包未生成有效 metadata.yaml，请检查录包日志。'
  printf '录包已正常保存：%s/%s\n' "$output" "$bag"
}

if [[ "$mode" == stop ]]; then
  [[ $# -eq 0 ]] || fail '--stop 无需其他参数。'
  stop_recording
  exit 0
fi

for topic in "$@"; do
  [[ "$topic" == /* ]] || fail "话题应使用完整 ROS 名称：$topic"
done
if ! docker exec "$name" flock -n -E 75 "$BAG_LOCK" true; then
  fail '当前建图容器已有录包任务或无法确认录包状态。'
fi
bag=bag
if [[ -e "$output/$bag" ]]; then
  bag="bag-$(date -u +%Y%m%d-%H%M%SZ)"
fi
[[ ! -e "$output/$bag" ]] || fail "录包目录已存在：$output/$bag"
mkdir -p "$output/logs/ros-bag"
console_log=
exec_args=(-i)
if [[ "$mode" == background ]]; then
  exec_args=(-d)
  console_log="/results/logs/$bag.log"
elif [[ -t 0 && -t 1 ]]; then
  exec_args+=(-t)
fi

# exec 保留容器内的进程 PID 和文件锁；正常结束时 rosbag2 刷新缓存并保存 metadata。
runner='
  lock=$1; state=$2; bag=$3; log=$4; shift 4
  if [[ -n "$log" ]]; then exec > "$log" 2>&1; fi
  exec 9>"$lock"
  flock -n -E 75 9
  printf "%s %s\n" "$$" "$bag" > "$state"
  exec "$@"
'
printf '录包输出：%s/%s\n' "$output" "$bag"
if [[ "$mode" == foreground ]]; then
  printf '按 Ctrl+C 正常结束录包。\n'
fi
if docker exec "${exec_args[@]}" -e ROS_LOG_DIR=/results/logs/ros-bag "$name" \
  bash -ec "$runner" bash "$BAG_LOCK" "$BAG_STATE" "$bag" "$console_log" \
  "$ENTRYPOINT" ros2 bag record --storage sqlite3 -o "/results/$bag" /livox/lidar /livox/imu "$@"; then
  if [[ "$mode" == foreground ]]; then
    printf '录包已结束：%s/%s\n' "$output" "$bag"
    exit 0
  fi
else
  status=$?
  if [[ "$status" == 75 ]]; then
    fail '当前建图容器已有录包任务。'
  fi
  if [[ "$status" == 130 && -s "$output/$bag/metadata.yaml" ]]; then
    printf '录包已结束：%s/%s\n' "$output" "$bag"
    exit 0
  fi
  exit "$status"
fi

# 后台录包必须等到所需话题已订阅，再交给主脚本开始人工移动。
deadline=$((SECONDS + NAV_RECORD_READY_TIMEOUT))
while (( SECONDS < deadline )); do
  if ! container_running "$name"; then
    fail '录包期间建图容器提前退出。'
  fi
  if [[ -f "$output/logs/$bag.log" ]] &&
    grep -Fq 'All requested topics are subscribed.' "$output/logs/$bag.log"; then
    if docker exec "$name" flock -n -E 75 "$BAG_LOCK" true; then
      break
    else
      status=$?
      [[ "$status" == 75 ]] || fail '无法确认后台录包状态。'
      printf '后台录包已订阅全部话题。\n'
      exit 0
    fi
  fi
  sleep 1
done
if [[ -f "$output/logs/$bag.log" ]]; then
  tail -n 15 "$output/logs/$bag.log" >&2
fi
fail "后台录包未就绪，请检查 $output/logs/$bag.log"
