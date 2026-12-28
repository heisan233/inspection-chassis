"""在接管键盘或重启自管导航前确认任务状态。"""

import time

from action_msgs.msg import GoalStatus, GoalStatusArray
import rclpy
from rclpy.qos import DurabilityPolicy, QoSProfile

topic = "/navigate_to_pose/_action/status"
active_states = {
    GoalStatus.STATUS_ACCEPTED,
    GoalStatus.STATUS_EXECUTING,
    GoalStatus.STATUS_CANCELING,
}
active = False

def receive(message):
    global active
    active = any(goal.status in active_states for goal in message.status_list)

rclpy.init()
node = rclpy.create_node("inspection_waypoint_idle_check")
try:
    node.create_subscription(
        GoalStatusArray, topic, receive,
        QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL),
    )
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        rclpy.spin_once(node, timeout_sec=0.1)
    if node.count_publishers(topic) != 1:
        raise SystemExit("无法确认当前 ROS 网域中只有一个 Nav2 导航服务，操作已中止。")
    if active:
        raise SystemExit("Nav2 正在执行目标，请先结束当前任务。")
finally:
    node.destroy_node()
    rclpy.try_shutdown()
