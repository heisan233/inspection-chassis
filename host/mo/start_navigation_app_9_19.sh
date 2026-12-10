#!/usr/bin/env bash

APP_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)" || exit 1
PROJECT_DIR="$(cd -- "$APP_DIR/../.." && pwd)" || exit 1
NAV_WS_DIR="${NAV_WS_DIR:-$PROJECT_DIR/services/navigation/ws_nav}"

# 终端文字颜色
GREEN='\033[1;32m'
YELLOW='\033[1;33m'
RED='\033[1;31m'
NC='\033[0m'

# 防止程序重复启动
LOCK_FILE="/tmp/navigation_control.lock"
exec 200>"$LOCK_FILE"

if ! flock -n 200; then
printf "${YELLOW}导航控制程序已经在运行，请勿重复启动。${NC}\n"
exit 0
fi

# 子进程 PID
RVIZ_PID=""
ZMQ_PID=""
MOTION_PID=""
TTS_PID=""

# 循环计数，从0开始
LOOP_COUNT=0

# 加载 ROS 2 环境
source /opt/ros/humble/setup.bash
source "$NAV_WS_DIR/install/setup.bash"

# 加载 DDS 环境变量
set -a
source /etc/ros/fastdds/ros2_fastdds.env
set +a

# Python程序所在目录
cd "$APP_DIR" || {
printf "${RED}无法进入目录：%s${NC}\n" "$APP_DIR"
exit 1
}

# 关闭桌面终端或按 Ctrl+C 时执行
cleanup() {

# 防止重复执行 cleanup
trap - EXIT INT TERM

echo
printf "${YELLOW}正在关闭所有程序……${NC}\n"

if [[ -n "$MOTION_PID" ]]; then
kill "$MOTION_PID" 2>/dev/null || true
fi

if [[ -n "$TTS_PID" ]]; then
kill "$TTS_PID" 2>/dev/null || true
fi

if [[ -n "$ZMQ_PID" ]]; then
kill "$ZMQ_PID" 2>/dev/null || true
fi

if [[ -n "$RVIZ_PID" ]]; then
kill "$RVIZ_PID" 2>/dev/null || true
fi

wait 2>/dev/null || true

printf "${GREEN}所有程序已经关闭。${NC}\n"
exit 0
}

trap cleanup EXIT INT TERM

printf "${GREEN}========================================${NC}\n"
printf "${GREEN}       导航控制程序开始启动${NC}\n"
printf "${GREEN}========================================${NC}\n"
echo



# 等待ICP重定位完成
echo "ICP重定位中，请等待s……"
sleep 1
echo "ICP重定位完成，开始正常执行。"


# 1. RViz只启动一次，后台持续运行
echo "正在启动 RViz2……"

rviz2 -d "$NAV_WS_DIR/src/navigation/rviz/navigation.rviz" &
RVIZ_PID=$!

printf "${GREEN}RViz2 已启动，PID：%s${NC}\n" "$RVIZ_PID"

sleep 1

# # 2. ZMQ转发程序只启动一次，后台持续运行
# echo "正在启动 ZMQ Proxy Monitor……"
# python zmq_proxy_monitor.py &
# ZMQ_PID=$!
# printf "${GREEN}ZMQ Proxy Monitor 已启动，PID：%s${NC}\n" "$ZMQ_PID"
# sleep 1

# 3. TTS语音节点只启动一次，后台持续运行
echo "正在启动 TTS Node……"

python voice_tts_node.py &
TTS_PID=$!

printf "${GREEN}TTS Node 已启动，PID：%s${NC}\n" "$TTS_PID"

sleep 1



# 4. motion_homing923.py循环执行
while true
do
LOOP_COUNT=$((LOOP_COUNT + 1))

echo
printf "${GREEN}========================================${NC}\n"
printf "${GREEN}开始执行第 %d 次回零导航${NC}\n" "$LOOP_COUNT"
printf "${GREEN}========================================${NC}\n"

python motion_homing923.py --cycle "$LOOP_COUNT" &
MOTION_PID=$!

printf "${GREEN}motion_homing921.py PID：%s${NC}\n" "$MOTION_PID"

# 等待本次程序自动完成
wait "$MOTION_PID"
EXIT_CODE=$?

# 当前这次已经结束，清空 PID
MOTION_PID=""

echo

if [[ "$EXIT_CODE" -eq 0 ]]; then
printf "${GREEN}第 %d 次回零导航执行完成。${NC}\n" "$LOOP_COUNT"
else
printf "${RED}第 %d 次程序异常退出，退出码：%d${NC}\n" \
"$LOOP_COUNT" "$EXIT_CODE"
break
fi

printf "${GREEN}当前累计完成循环次数：%d${NC}\n" "$LOOP_COUNT"
printf "${GREEN}1秒后开始第 %d 次循环……${NC}\n" \
"$((LOOP_COUNT + 1))"

sleep 1

done
