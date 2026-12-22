#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
compose() { docker compose --profile tools "$@"; }
fail() { echo "$*" >&2; exit 1; }
mode=deploy/mode
exec 8<scripts
flock -n 8 || fail '已有模式切换正在进行'
exec 9<"$mode"
switch_to() {
    flock -xn 9 || fail '仍有服务或临时工具运行，请先退出采点、调焦等任务再重试'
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
        compose ps -a
        if [[ $(compose ps --status running -q manager) ]]; then
            ./scripts/inspection status
        fi
        ;;
    debug)
        [[ $# == 1 || ( $# == 2 && $2 == --tools-only ) ]] || fail '用法：mode.sh debug [--tools-only]'
        compose config -q
        if [[ $# == 1 ]]; then
            docker image inspect inspection-dashboard:local >/dev/null || fail '请先构建 robot-dashboard'
            docker image inspect inspection-camera-tools:local >/dev/null || fail '请先构建 camera-tools'
        fi
        if [[ ! -e $mode/debug ]]; then
            # 在任务管理器的同一把锁下检查空闲并禁止新任务。
            ./scripts/inspection prepare-debug || fail '无法确认巡检空闲，未切换模式'
            compose stop manager
            compose stop control
            switch_to debug
        fi
        if [[ $# == 1 ]]; then
            compose up -d --no-build --no-deps --wait --wait-timeout 50 robot-dashboard camera-tools
            echo '机器人状态（默认地址） http://127.0.0.1:8001/robot/dashboard'
            echo '相机预览（默认地址） http://127.0.0.1:8000/'
        fi
        echo '调试模式。退出调试后请执行 ./scripts/mode.sh inspection'
        ;;
    inspection)
        compose config -q
        if [[ -e $mode/debug ]]; then
            compose stop robot-dashboard camera-tools point-collector
            switch_to inspection
        elif [[ $(compose ps --status running -q manager) ]]; then
            echo '已处于巡检模式，请用 status 查看实际状态'
            exit 0
        fi
        compose up -d --no-build --no-deps --wait --wait-timeout 180 control
        compose up -d --no-build --no-deps --wait --wait-timeout 90 manager
        ./scripts/inspection status
        ;;
    *) fail '用法：./scripts/mode.sh status | debug [--tools-only] | inspection' ;;
esac
