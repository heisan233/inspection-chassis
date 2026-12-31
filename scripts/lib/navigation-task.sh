# 命令行路径在 Jetson 宿主机解析，只把核对过的轮次名传入 manager。
select_run() {
    local path=$1
    if [[ $path != */* ]]; then
        path="$NAV_RESULTS_ROOT/$path"
    elif [[ $path != /* ]]; then
        path="$caller/$path"
    fi
    path=$(realpath -e -- "$path") || die "找不到地图：$1"
    if [[ $path == */mapping/maps ]]; then path=${path%/mapping/maps}; fi
    [[ ${path%/*} == "$NAV_RESULTS_ROOT" && -d "$path/mapping/maps" ]] ||
        die "请选择 $NAV_RESULTS_ROOT 下的一轮地图或其 mapping/maps 目录"
    [[ -z $run || $run == "${path##*/}" ]] || die '--run 和 --map 指向不同地图'
    run=${path##*/}
}

submit_task() {
    local action=$1 run= reply task log_terminal=false cycle_set=false
    local args=()
    shift
    while (( $# )); do
        case $1 in
          --map|--run)
            [[ $# -ge 2 && -n $2 && $2 != -* ]] || die "$1 缺少目录"
            select_run "$2"; shift 2 ;;
          --circle|--cycles)
            [[ $# -ge 2 && $2 =~ ^(0|[1-9][0-9]*)$ && $cycle_set == false ]] ||
                die '请指定一次非负整数圈数。'
            args+=("--cycles" "$2"); cycle_set=true; shift 2 ;;
          --log-terminal|--log) log_terminal=true; shift ;;
          --plan-only) action=plan-only; shift ;;
          *) args+=("$1"); shift ;;
        esac
    done
    [[ -n $run ]] || die '请用 --run 或 --map 选择地图'
    reply=$(docker exec "$target" python3 -B -m inspection_manager.cli "$action" --run "$run" "${args[@]}") ||
        { printf '%s\n' "$reply" >&2; return 1; }
    printf '%s\n' "$reply"
    task=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["accepted"])' <<<"$reply")
    [[ $task =~ ^[0-9a-f]{32}$ ]] || die '任务号无效，请查询 status'
    local viewer="$HERE/scripts/lib/navigation-display.sh"
    # SSH 无图形转发时，尝试复用同一用户已登录的本机桌面。
    if [[ -z ${DISPLAY:-} && -z ${WAYLAND_DISPLAY:-} && -n ${XDG_RUNTIME_DIR:-} ]]; then
        local key value
        while IFS='=' read -r key value; do
            case $key in
              DISPLAY|WAYLAND_DISPLAY|XAUTHORITY) export "$key=$value" ;;
            esac
        done < <(systemctl --user show-environment 2>/dev/null || true)
    fi
    local manager_log="$INSPECTION_RESULT_ROOT/logs/manager/app.log"
    printf 'manager 日志：%s\n导航日志：%s/%s/navigation/\n' "$manager_log" "$NAV_RESULTS_ROOT" "$run"
    if [[ -n ${DISPLAY:-} || -n ${WAYLAND_DISPLAY:-} ]]; then
        nohup bash "$viewer" rviz "$task" "$target" </dev/null >/dev/null 2>&1 &
        if [[ $log_terminal == true ]] && command -v x-terminal-emulator >/dev/null; then
            nohup x-terminal-emulator -e bash "$viewer" logs "$task" "$target" "$manager_log" </dev/null &
            return 0
        fi
    else
        printf '当前终端没有图形会话，跳过 RViz。\n'
    fi
    if [[ $log_terminal == true ]]; then
        bash "$viewer" logs "$task" "$target" "$manager_log"
    fi
}
