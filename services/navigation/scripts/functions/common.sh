#!/usr/bin/env bash
# 宿主机操作脚本共用的路径、容器和日志辅助函数。
set -euo pipefail

FUNCTIONS_DIR=$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
SCRIPT_DIR=$(cd -- "$FUNCTIONS_DIR/.." && pwd -P)
NAV_DIR=$(cd -- "$SCRIPT_DIR/.." && pwd -P)
REPO_ROOT=$(cd -- "$NAV_DIR/../.." && pwd -P)
if [[ -n ${NAV_CONFIG:-} ]]; then
  NAV_CONFIG=$(realpath -e -- "$NAV_CONFIG")
  source "$NAV_CONFIG"
fi
source "$FUNCTIONS_DIR/config.env"

# 配置文件中的项目路径以仓库为基准。CLI 的目录参数仍相对于调用者的当前目录。
# Docker 挂载和跨终端调用需要宿主机完整路径。
resolve_config_paths() {
  local key resolved
  for key in "$@"; do
    if [[ -n ${!key} && ${!key} != /* ]]; then
      resolved=$(realpath -m -- "$REPO_ROOT/${!key}")
      printf -v "$key" '%s' "$resolved"
    fi
  done
}
resolve_config_paths NAV_RESULTS_ROOT NAV_OFFLINE_INSTALL NAV_OFFLINE_RESULTS_ROOT NAV_WAYPOINT_RUN \
  NAV_DDS_DIR NAV_DDS_ENV NAV_HOST_ROS_SETUP

ENTRYPOINT=/usr/local/bin/inspection-navigation-entrypoint
BAG_LOCK=/tmp/inspection-navigation-bag.lock
BAG_STATE=/tmp/inspection-navigation-bag.state
LABEL_PREFIX=inspection.navigation

fail() {
  printf '错误：%s\n' "$*" >&2
  exit 1
}

image_id() {
  local image=$1 platform
  platform=$(docker image inspect --format '{{.Os}}/{{.Architecture}}' "$image") ||
    fail "本机没有可用的镜像 $image，或 Docker 无法访问。"
  [[ "$platform" == linux/arm64 ]] || fail "镜像 $image 的实际平台为 $platform，需要 linux/arm64。"
  docker image inspect --format '{{.Id}}' "$image"
}

check_dds() {
  [[ -f "$NAV_DDS_ENV" ]] || fail "DDS 环境文件不存在：$NAV_DDS_ENV"
  [[ -d "$NAV_DDS_DIR" ]] || fail "DDS 配置目录不存在：$NAV_DDS_DIR"
}

load_host_ros() {
  check_dds
  [[ -f "$NAV_HOST_ROS_SETUP" ]] || fail "宿主机 ROS 环境不存在：$NAV_HOST_ROS_SETUP"
  # Humble 的 setup 脚本可能引用尚未设置的环境变量。
  set +u
  source "$NAV_HOST_ROS_SETUP"
  set -a
  source "$NAV_DDS_ENV"
  set +a
  set -u
}

container_exists() {
  docker container inspect "$1" >/dev/null 2>&1
}

container_running() {
  [[ $(docker container inspect --format '{{.State.Running}}' "$1" 2>/dev/null) == true ]]
}

container_name() {
  case "$1" in
    mapping) printf '%s\n' "$NAV_MAPPING_CONTAINER" ;;
    navigation) printf '%s\n' "$NAV_NAVIGATION_CONTAINER" ;;
    *) fail "未知运行类型：$1（应为 mapping 或 navigation）" ;;
  esac
}

container_label() {
  docker container inspect --format "{{index .Config.Labels \"$LABEL_PREFIX.$2\"}}" "$1"
}

managed_container() {
  local mode=$1 name
  name=$(container_name "$mode")
  container_running "$name" || fail "容器 $name 未运行，或 Docker 无法访问。"
  [[ $(container_label "$name" mode) == "$mode" ]] ||
    fail "容器 $name 不是由这些脚本启动的，请按原手动流程管理。"
  local owner
  owner=$(docker container inspect --format '{{with index .Config.Labels "inspection.plan"}}{{.}}{{end}}' "$name") ||
    fail '无法核对导航容器所属任务。'
  [[ -z $owner ]] || fail "容器由 manager 任务 $owner 持有，请先在巡检端停止任务。"
  printf '%s\n' "$name"
}

output_dir() {
  local path
  path=$(container_label "$1" output-dir)
  [[ "$path" == /* && -d "$path" ]] || fail "无法确认容器 $1 的结果目录。"
  printf '%s\n' "$path"
}

lock_live_operations() {
  # 锁与结果目录无关，防止不同输出位置同时启动两套实车节点。
  exec 8>"/tmp/inspection-navigation-${UID}.lock"
  flock -n 8 || fail '已有建图、存图或导航启停操作正在进行。'
}

unlock_live_operations() {
  flock -u 8
  exec 8>&-
}

check_no_live_container() {
  local name
  if command -v systemctl >/dev/null && systemctl is-active --quiet nav-core.service 2>/dev/null; then
    fail '原宿主机 nav-core.service 仍在运行，请先结束该导航服务。'
  fi
  for name in "$NAV_MAPPING_CONTAINER" "$NAV_NAVIGATION_CONTAINER"; do
    if container_exists "$name"; then
      fail "已有容器 $name，请先结束原建图或导航流程。"
    fi
  done
}

new_timestamp_dir() {
  local parent=$1 prefix=$2 path
  mkdir -p -- "$parent"
  path="$parent/$prefix-$(date -u +%Y%m%d-%H%M%SZ)"
  mkdir -- "$path" || fail "结果目录 $path 已存在或无法创建，请检查后重试。"
  (cd -- "$path" && pwd -P)
}

write_info() {
  local file=$1 commit dirty
  shift
  commit=$(git -C "$REPO_ROOT" rev-parse HEAD 2>/dev/null || printf 'unknown')
  dirty=$(git -C "$REPO_ROOT" status --porcelain 2>/dev/null || printf 'unknown')
  python3 - "$file" "$commit" "$dirty" "$@" <<'PY'
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

path = Path(sys.argv[1])
info = {
    "git_commit": sys.argv[2],
    "git_worktree_dirty": bool(sys.argv[3]),
    "recorded_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
}
for item in sys.argv[4:]:
    key, value = item.split("=", 1)
    info[key] = value == "true" if key == "success" else value
temporary = path.with_suffix(path.suffix + ".tmp")
with temporary.open("w", encoding="utf-8") as stream:
    json.dump(info, stream, ensure_ascii=False, indent=2)
    stream.write("\n")
temporary.replace(path)
PY
}

write_live_info() {
  local file=$1 mode=$2 run=$3 image=$4 domain localhost
  shift 4
  domain=$(awk -F= '$1 == "ROS_DOMAIN_ID" { print $2 }' "$NAV_DDS_ENV")
  localhost=$(awk -F= '$1 == "ROS_LOCALHOST_ONLY" { print $2 }' "$NAV_DDS_ENV")
  write_info "$file" "mode=$mode" "run_dir=$run" "image=$NAV_IMAGE" "image_id=$image" \
    "dds_env=$NAV_DDS_ENV" "ros_domain_id=$domain" "ros_localhost_only=$localhost" \
    "cpu_limit=$NAV_CPUS" "memory_limit=$NAV_MEMORY" "$@"
}

# 运行镜像的 entrypoint 初始化 ROS。ROS launch 作为容器主进程运行，
# 标准输出直接写入宿主机挂载日志，Docker 停止时将 SIGINT 传给 launch。
launch_live() {
  local mode=$1 name=$2 run=$3 output=$4 logfile=$5 maps=$6
  shift 6
  local map_mount=() cid_args=()
  if [[ -n ${NAV_PLAN_CIDFILE:-} && "$mode" == navigation ]]; then
    cid_args=(
      --cidfile "$NAV_PLAN_CIDFILE"
      --label "inspection.plan=$NAV_PLAN_TASK"
      --mount "type=bind,source=$(dirname -- "$NAV_PLAN_CIDFILE")/data,target=/plan-output"
      --mount "type=bind,source=$FUNCTIONS_DIR,target=/plan-tools,readonly"
      --mount "type=bind,source=$NAV_DIR/host/plan_runtime.py,target=/probe.py,readonly"
    )
  fi
  if [[ -n "$maps" ]]; then
    map_mount=(--mount "type=bind,source=$maps,target=/maps,readonly")
  fi
  docker run --rm --detach --init --pull never --platform linux/arm64 \
    "${cid_args[@]}" --name "$name" --runtime runc --network host --ipc private \
    --cpus "$NAV_CPUS" --memory "$NAV_MEMORY" \
    --stop-signal SIGINT --stop-timeout "$NAV_STOP_TIMEOUT" \
    --user "$(id -u):$(id -g)" -e HOME=/tmp \
    --env-file "$NAV_DDS_ENV" \
    --label "$LABEL_PREFIX.mode=$mode" \
    --label "$LABEL_PREFIX.run-dir=$run" \
    --label "$LABEL_PREFIX.output-dir=$output" \
    --mount "type=bind,source=$NAV_DDS_DIR,target=/etc/ros/fastdds,readonly" \
    --mount "type=bind,source=$output,target=/results" \
    "${map_mount[@]}" "$NAV_IMAGE" \
    bash -c 'logfile=$1; shift; exec "$@" > "$logfile" 2>&1' bash "$logfile" "$@"
}

show_startup_failure() {
  local log=$1
  printf '请查看日志：%s\n' "$log" >&2
  if [[ -f "$log" ]]; then
    tail -n 20 "$log" >&2
  fi
}

wait_mapping_ready() {
  local name=$1 output=$2 deadline=$((SECONDS + NAV_MAPPING_READY_TIMEOUT))
  printf '等待 FAST-LIO 输出 /odom_lio ...\n'
  while (( SECONDS < deadline )); do
    if ! container_running "$name"; then
      show_startup_failure "$output/logs/mapping-stack.log"
      fail '建图容器提前退出。'
    fi
    if docker exec "$name" timeout 8 "$ENTRYPOINT" ros2 topic echo /odom_lio --once \
      > "$output/logs/mapping-ready.log" 2>&1; then
      printf 'FAST-LIO 里程计已就绪。\n'
      return
    fi
    sleep 1
  done
  show_startup_failure "$output/logs/mapping-stack.log"
  fail '等待建图就绪超时，容器及输出保留供排查。'
}

wait_navigation_ready() {
  local name=$1 output=$2
  local lifecycle_log="$output/logs/navigation-ready.log"
  local confidence_log="$output/logs/localization-ready.log"
  local total_timeout=$NAV_NAVIGATION_READY_TIMEOUT
  local manager_timeout=$NAV_LIFECYCLE_QUERY_TIMEOUT
  local confidence_timeout=$NAV_LOCALIZATION_QUERY_TIMEOUT
  local deadline remaining limit status result seconds

  for seconds in "$total_timeout" "$manager_timeout" "$confidence_timeout"; do
    [[ "$seconds" =~ ^[1-9][0-9]*$ ]] || fail '导航就绪检查的超时参数必须为正整数秒。'
  done
  deadline=$((SECONDS + total_timeout))
  : > "$lifecycle_log"
  : > "$confidence_log"
  printf '等待定位和 Nav2 生命周期节点就绪（最长 %s 秒）...\n' "$total_timeout"

  while (( SECONDS < deadline )); do
    if ! container_running "$name"; then
      show_startup_failure "$output/logs/navigation-stack.log"
      fail '导航容器提前退出。'
    fi

    # lifecycle_manager_navigation 统一管理导航节点。查询它的 is_active
    # 服务可以确认全部受管理节点已激活，避免逐个查询整个 ROS 网域。
    remaining=$((deadline - SECONDS))
    (( remaining > 0 )) || break
    limit=$manager_timeout
    if (( limit > remaining )); then limit=$remaining; fi
    status=0
    result=$(docker exec -e PYTHONUNBUFFERED=1 "$name" timeout "$limit" "$ENTRYPOINT" \
      ros2 service call /lifecycle_manager_navigation/is_active std_srvs/srv/Trigger '{}' 2>&1) || status=$?
    printf '[%s] exit=%s\n%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$status" "$result" >> "$lifecycle_log"

    if (( status == 0 )) && grep -Fq 'Trigger_Response(success=True,' <<< "$result"; then
      remaining=$((deadline - SECONDS))
      (( remaining > 0 )) || break
      limit=$confidence_timeout
      if (( limit > remaining )); then limit=$remaining; fi
      status=0
      result=$(docker exec -e PYTHONUNBUFFERED=1 "$name" timeout "$limit" "$ENTRYPOINT" \
        ros2 topic echo /localization_3d_confidence --once 2>&1) || status=$?
      printf '[%s] exit=%s\n%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$status" "$result" >> "$confidence_log"
      if (( status == 0 )) && grep -q '^data: ' <<< "$result"; then
        printf 'Nav2 生命周期管理器确认全部受管理节点已经激活。\n%s\n' "$result"
        printf 'Nav2 已就绪，可接收导航目标。\n'
        return
      fi
      printf 'Nav2 已激活，等待 ICP 定位信心（查询退出码 %s）。\n' "$status"
    elif (( status == 124 )); then
      printf 'Nav2 就绪查询超时（%s 秒），继续等待。\n' "$limit"
    elif (( status != 0 )); then
      printf 'Nav2 就绪查询未完成（退出码 %s），继续等待。\n' "$status"
    else
      printf 'Nav2 生命周期管理器尚未全部激活，继续等待。\n'
    fi
    if (( SECONDS < deadline )); then sleep 1; fi
  done

  show_startup_failure "$output/logs/navigation-stack.log"
  printf '定位及导航就绪检查日志：%s、%s\n' "$lifecycle_log" "$confidence_log" >&2
  fail '等待 Nav2 就绪超时，容器及输出保留供排查。'
}

# 检查 PCD / YAML 及 YAML 引用的地图图像能从同一个目录挂载进入容器。
validate_maps() {
  python3 - "$1" "$2" "$3" <<'PY'
from pathlib import Path
import sys
import yaml

root = Path(sys.argv[1]).resolve()


def checked_file(name):
    relative = Path(name)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError(f"地图文件必须使用挂载目录内的相对路径：{name}")
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or not path.is_file() or path.stat().st_size == 0:
        raise ValueError(f"地图文件缺失或为空：{path}")
    return path


try:
    checked_file(sys.argv[2])
    yaml_file = checked_file(sys.argv[3])
    data = yaml.safe_load(yaml_file.read_text(encoding="utf-8"))
    image = data["image"]
    if not isinstance(image, str) or Path(image).is_absolute():
        raise ValueError("YAML 的 image 必须是地图目录内的相对路径")
    checked_file(str(yaml_file.parent.relative_to(root) / image))
except (OSError, TypeError, KeyError, ValueError, yaml.YAMLError) as exc:
    print(f"地图检查失败：{exc}", file=sys.stderr)
    sys.exit(1)
PY
}

# 判断本机图形环境。auto 在 SSH 无图形会话时跳过 RViz。
check_rviz_mode() {
  case "$1" in
    auto|off) ;;
    on)
      [[ -n ${DISPLAY:-} || -n ${WAYLAND_DISPLAY:-} ]] ||
        fail '当前终端没有图形会话，请使用本机桌面或 --no-rviz。'
      ;;
    *) fail "RViz 模式无效：$1" ;;
  esac
}

# Linux 进程启动时间用于防止 PID 被重新使用时误结束其他进程。
process_start_time() {
  local pid=$1 stat rest fields
  [[ "$pid" =~ ^[0-9]+$ && -r /proc/$pid/stat ]] || return 1
  IFS= read -r stat < "/proc/$pid/stat" || return 1
  rest=${stat##*) }
  read -r -a fields <<< "$rest"
  [[ ${#fields[@]} -gt 19 && ${fields[0]} != Z ]] || return 1
  printf '%s\n' "${fields[19]}"
}

start_rviz_background() {
  local mode=$1 output=$2 request=$3 pid started current
  local state="$output/.rviz.pid"
  check_rviz_mode "$request"
  if [[ "$request" == off ]]; then
    return 0
  fi
  if [[ -z ${DISPLAY:-} && -z ${WAYLAND_DISPLAY:-} ]]; then
    printf '当前终端无图形会话，跳过 RViz。\n'
    return 0
  fi
  if [[ -f "$state" ]] && read -r pid started < "$state" &&
    current=$(process_start_time "$pid") && [[ "$current" == "$started" ]]; then
    printf '本轮 RViz 已在运行。\n'
    return 0
  fi
  nohup bash "$FUNCTIONS_DIR/start_rviz.sh" "$mode" < /dev/null \
    > "$output/logs/rviz.log" 2>&1 &
  pid=$!
  if ! started=$(process_start_time "$pid"); then
    printf 'RViz 启动失败，请查看 %s/logs/rviz.log\n' "$output" >&2
    return 1
  fi
  printf '%s %s\n' "$pid" "$started" > "$state"
  sleep 1
  if ! current=$(process_start_time "$pid") || [[ "$current" != "$started" ]]; then
    rm -f -- "$state"
    printf 'RViz 提前退出，请查看 %s/logs/rviz.log\n' "$output" >&2
    return 1
  fi
  printf '已启动 %s RViz，日志：%s/logs/rviz.log\n' "$mode" "$output"
}

stop_rviz_for_output() {
  local output=$1 pid started current attempt
  local state="$output/.rviz.pid"
  [[ -f "$state" ]] || return 0
  if read -r pid started < "$state" &&
    current=$(process_start_time "$pid") && [[ "$current" == "$started" ]]; then
    kill -TERM "$pid" 2>/dev/null || true
    for ((attempt=0; attempt<25; attempt++)); do
      if ! current=$(process_start_time "$pid") || [[ "$current" != "$started" ]]; then
        break
      fi
      sleep 0.2
    done
    if current=$(process_start_time "$pid") && [[ "$current" == "$started" ]]; then
      printf 'RViz 尚未退出，可在桌面手动关闭。\n' >&2
      return 1
    fi
  fi
  rm -f -- "$state"
}

ensure_teleop_inactive() {
  local output=$1
  if [[ -e "$output/.teleop.lock" ]] && ! flock -n "$output/.teleop.lock" true; then
    fail '键盘控制仍在运行，请先在控制终端按 Ctrl+C 退出。'
  fi
}

validate_map_parameters() {
  python3 - "$@" <<'PY'
import math
import sys

try:
    resolution, z_min, z_max, padding = map(float, sys.argv[1:5])
    radius = int(sys.argv[5])
    if not all(math.isfinite(value) for value in (resolution, z_min, z_max, padding)):
        raise ValueError
    if resolution <= 0 or z_min >= z_max or padding < 0 or radius < 0:
        raise ValueError
except ValueError:
    sys.exit("地图参数无效：需正分辨率、z-min < z-max、非负 padding 和整数外扩格数。")
PY
}

teleop_speeds() {
  python3 - "$1" "$2" <<'PY'
import math
import sys

try:
    speeds = [float(value) for value in sys.argv[1:]]
    if not all(math.isfinite(value) and value >= 0 for value in speeds):
        raise ValueError
except ValueError:
    sys.exit("键盘线速度和角速度应为非负有限数值。")
print(*speeds)
PY
}
