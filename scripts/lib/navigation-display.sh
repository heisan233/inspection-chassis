#!/usr/bin/env bash
# 使用发起任务的桌面会话；bridge 可能由无 DISPLAY 的 systemd 服务启动。
source "$(dirname -- "${BASH_SOURCE[0]}")/../../services/navigation/scripts/functions/common.sh"
view=$1 task=$2 manager=$3
[[ $task =~ ^[0-9a-f]{32}$ ]] || fail "无效任务号"
if [[ "$view" == logs ]]; then
    log=$4
    tail -n 25 -F -- "$log" &
    tail_pid=$!
    trap 'kill "$tail_pid" 2>/dev/null || true' EXIT
fi
while true; do
    id=$(docker ps -q --filter "label=inspection.plan=$task")
    if [[ -n $id ]]; then
        [[ $(container_label "$id" mode) == navigation ]] || exit 0
        output=$(output_dir "$id")
        if [[ $view == rviz ]]; then
            start_rviz_background navigation "$output" auto
            exit
        fi
        printf '导航日志：%s/logs/navigation-stack.log\n' "$output"
        tail -n 30 -F -- "$output/logs/navigation-stack.log" &
        nav_pid=$!
        trap 'kill "$tail_pid" "$nav_pid" 2>/dev/null || true' EXIT
        break
    fi
    status=$(docker exec "$manager" python3 -B -m inspection_manager.cli status)
    [[ $(python3 -c 'import json,sys; print(json.load(sys.stdin).get("active"))' <<<"$status") == "$task" ]] || break
    sleep 1
done
if [[ $view == logs ]]; then
    printf '按 Ctrl+C 结束查看日志，巡检任务由 manager 独立管理。\n'
    wait "$tail_pid"
fi
