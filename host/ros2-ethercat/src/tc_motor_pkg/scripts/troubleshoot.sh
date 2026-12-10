#!/bin/bash

echo "=== 升降控制节点故障排除 ==="
echo ""

# 设置颜色
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# 函数：检查并打印状态
check_status() {
    if [ $? -eq 0 ]; then
        echo -e "${GREEN}?${NC} $1"
    else
        echo -e "${RED}?${NC} $1"
    fi
}

echo "1. 检查ROS2环境..."
which ros2 > /dev/null 2>&1
check_status "ROS2已安装"

echo "2. 检查工作空间..."
[ -f ~/wangpeng/ros2-ethercat/install/setup.bash ] && source ~/wangpeng/ros2-ethercat/install/setup.bash
check_status "工作空间已设置"

echo "3. 检查Python包..."
python3 -c "import rclpy" > /dev/null 2>&1
check_status "rclpy可导入"

echo "4. 检查消息类型..."
python3 -c "from std_msgs.msg import Float64MultiArray" > /dev/null 2>&1
check_status "Float64MultiArray可导入"

echo "5. 检查节点是否存在..."
[ -f ~/wangpeng/ros2-ethercat/install/tc_motor_pkg/lib/tc_motor_pkg/lift_control_node ] && check_status "节点文件存在" || echo -e "${RED}? 节点文件不存在${NC}"

echo "6. 检查节点权限..."
[ -x ~/wangpeng/ros2-ethercat/install/tc_motor_pkg/lib/tc_motor_pkg/lift_control_node ] && check_status "节点可执行" || echo -e "${RED}? 节点不可执行${NC}"

echo "7. 尝试运行节点 (5秒超时)..."
timeout 5 ros2 run tc_motor_pkg lift_control_node > /tmp/node_output.txt 2>&1
NODE_EXIT_CODE=$?

if [ $NODE_EXIT_CODE -eq 124 ]; then
    echo -e "${YELLOW}? 节点运行超时，可能正常${NC}"
elif [ $NODE_EXIT_CODE -eq 0 ]; then
    echo -e "${GREEN}? 节点运行成功${NC}"
else
    echo -e "${RED}? 节点运行失败，退出码: $NODE_EXIT_CODE${NC}"
    echo "=== 错误输出 ==="
    cat /tmp/node_output.txt
    echo "================"
fi

echo ""
echo "故障排除完成。"