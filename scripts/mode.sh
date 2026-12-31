#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
source scripts/lib/inspection.sh
mode="$INSPECTION_MODE_ROOT"
require_mode_root
exec 8<"$base/scripts"
flock -n 8 || die '已有模式切换或安装正在进行'
exec 9<"$mode"
tools() { compose --profile tools "$@"; }
manager_cli() { compose exec -T manager python3 -B -m inspection_manager.cli "$@"; }

switch_to() {
    flock -xn 9 || die '仍有服务或临时工具运行，请先退出采点、调焦等任务再重试'
    if [[ $1 == debug ]]; then
        touch "$mode/debug"
    else
        rm -f -- "$mode/debug"
    fi
    flock -u 9
}

case "${1:-}" in
    status)
        if [[ -e $mode/debug ]]; then echo '允许模式：调试'; else echo '允许模式：巡检'; fi
        tools ps -a
        if [[ $(compose ps --status running -q manager) ]]; then
            manager_cli status
        fi
        ;;
    debug)
        [[ $# == 1 || ( $# == 2 && $2 == --tools-only ) ]] || die '用法：mode.sh debug [--tools-only]'
        tools config -q
        if [[ $# == 1 ]]; then
            require_local_images robot-dashboard camera-tools
        fi
        if [[ ! -e $mode/debug ]]; then
            # 在任务管理器的同一把锁下检查空闲并禁止新任务。
            manager_cli prepare-debug || die '无法确认巡检空闲，未切换模式'
            compose stop manager
            compose stop control
            switch_to debug
        fi
        if [[ $# == 1 ]]; then
            tools up -d --pull never --no-build --no-deps --wait --wait-timeout 50 robot-dashboard camera-tools
            echo '机器人状态（默认地址） http://127.0.0.1:8001/robot/dashboard'
            echo '相机预览（默认地址） http://127.0.0.1:8000/'
        fi
        echo '调试模式。退出调试后请执行 ./scripts/mode.sh inspection'
        ;;
    inspection)
        [[ $# == 1 ]] || die '用法：mode.sh inspection'
        configure_inspection
        manager_id=$(compose ps --status running -q manager)
        if [[ ! -e $mode/debug && -n $manager_id ]]; then
            # 不打断已有任务，也不能把旧版服务或残留的动作权限误报为切换成功。
            [[ $(docker inspect -f '{{ index .Config.Labels "inspection.map-manager" }}' "$manager_id") == true ]] ||
                die '当前是旧版 manager，请在维护窗口按整合部署说明执行 install'
            verify_manager
            verify_control
            manager_cli status
            exit 0
        fi
        preflight_inspection control manager
        if [[ -e $mode/debug ]]; then
            tools stop robot-dashboard camera-tools point-collector
            switch_to inspection
        fi
        flock -sn 9 || die '正在切换工作模式'
        start_inspection control manager
        manager_cli status
        ;;
    *) die '用法：./scripts/mode.sh status | debug [--tools-only] | inspection' ;;
esac
