#!/usr/bin/env python3
import math
import pathlib

from action_msgs.msg import GoalStatus, GoalStatusArray
import rclpy
from geometry_msgs.msg import PoseStamped
from rclpy.duration import Duration
from rclpy.node import Node
from rclpy.time import Time
from tf2_ros import Buffer, TransformException, TransformListener

try:
    import yaml
except ModuleNotFoundError:
    yaml = None


def normalize_angle(angle):
    return math.atan2(math.sin(angle), math.cos(angle))


def yaw_from_quaternion(quaternion):
    siny_cosp = 2.0 * (quaternion.w * quaternion.z + quaternion.x * quaternion.y)
    cosy_cosp = 1.0 - 2.0 * (quaternion.y * quaternion.y + quaternion.z * quaternion.z)
    return math.atan2(siny_cosp, cosy_cosp)


def load_goal_tolerances(params_file, fallback_xy, fallback_yaw):
    if not params_file:
        return fallback_xy, fallback_yaw, 'fallback'
    if yaml is None:
        return fallback_xy, fallback_yaw, 'fallback:yaml_unavailable'

    params_path = pathlib.Path(params_file)
    if not params_path.exists():
        return fallback_xy, fallback_yaw, 'fallback:params_file_missing'

    data = yaml.safe_load(params_path.read_text(encoding='utf-8')) or {}
    controller_params = data.get('controller_server', {}).get('ros__parameters', {})
    goal_checker_name = controller_params.get('current_goal_checker')
    if not goal_checker_name:
        plugins = controller_params.get('goal_checker_plugins') or []
        goal_checker_name = plugins[0] if plugins else None

    goal_checker = controller_params.get(goal_checker_name, {}) if goal_checker_name else {}
    xy_tolerance = goal_checker.get('xy_goal_tolerance', fallback_xy)
    yaw_tolerance = goal_checker.get('yaw_goal_tolerance', fallback_yaw)
    if not goal_checker_name:
        return float(xy_tolerance), float(yaw_tolerance), 'fallback:goal_checker_missing'
    return float(xy_tolerance), float(yaw_tolerance), f'nav2_params:{goal_checker_name}'


def status_goal_id(status):
    return tuple(status.goal_info.goal_id.uuid)


def status_stamp_ns(status):
    stamp = status.goal_info.stamp
    return int(stamp.sec) * 1_000_000_000 + int(stamp.nanosec)


SUCCEEDED_STATUS_STAMP_SKEW_NS = 5_000_000_000


class TargetPoseDeltaMonitor(Node):
    def __init__(self):
        super().__init__('target_pose_delta_monitor')
        self.declare_parameter('global_frame', 'map')
        self.declare_parameter('robot_frame', 'base_link')
        self.declare_parameter('goal_topic', '/goal_pose')
        self.declare_parameter('nav2_status_topic', '/navigate_to_pose/_action/status')
        self.declare_parameter('log_period', 1.0)
        self.declare_parameter('xy_goal_tolerance', 0.25)
        self.declare_parameter('yaw_goal_tolerance', 0.25)
        self.declare_parameter('nav2_params_file', '')
        self.declare_parameter('tf_timeout', 0.2)

        self.global_frame = self.get_parameter('global_frame').value
        self.robot_frame = self.get_parameter('robot_frame').value
        goal_topic = self.get_parameter('goal_topic').value
        nav2_status_topic = self.get_parameter('nav2_status_topic').value
        log_period = float(self.get_parameter('log_period').value)
        fallback_xy_goal_tolerance = float(self.get_parameter('xy_goal_tolerance').value)
        fallback_yaw_goal_tolerance = float(self.get_parameter('yaw_goal_tolerance').value)
        nav2_params_file = self.get_parameter('nav2_params_file').value
        self.xy_goal_tolerance, self.yaw_goal_tolerance, tolerance_source = load_goal_tolerances(
            nav2_params_file,
            fallback_xy_goal_tolerance,
            fallback_yaw_goal_tolerance,
        )
        self.tf_timeout = float(self.get_parameter('tf_timeout').value)

        self.tf_buffer = Buffer()
        self.tf_listener = TransformListener(self.tf_buffer, self)
        self.active_goal = None
        self.active_goal_received_ns = 0
        self.seen_succeeded_goal_ids = set()

        self.create_subscription(PoseStamped, goal_topic, self._on_goal, 10)
        self.create_subscription(GoalStatusArray, nav2_status_topic, self._on_nav2_status, 10)
        self.create_timer(log_period, self._log_target_delta)
        self.get_logger().info(
            '[target_pose_delta] tolerance '
            f'xy={self.xy_goal_tolerance:.3f} m yaw={self.yaw_goal_tolerance:.3f} rad '
            f'source={tolerance_source}'
        )

    def _on_goal(self, msg):
        if not msg.header.frame_id:
            msg.header.frame_id = self.global_frame
        self.active_goal = msg
        self.active_goal_received_ns = self.get_clock().now().nanoseconds
        goal_yaw = yaw_from_quaternion(msg.pose.orientation)
        self.get_logger().info(
            '[target_pose_delta] received target '
            f'frame={msg.header.frame_id} '
            f'x={msg.pose.position.x:.3f} y={msg.pose.position.y:.3f} '
            f'yaw={goal_yaw:.3f} rad'
        )

    def _on_nav2_status(self, msg):
        for status in msg.status_list:
            if status.status != GoalStatus.STATUS_SUCCEEDED:
                continue

            goal_id = status_goal_id(status)
            if self.active_goal is None:
                self.seen_succeeded_goal_ids.add(goal_id)
                continue

            if goal_id in self.seen_succeeded_goal_ids:
                continue

            self.seen_succeeded_goal_ids.add(goal_id)
            if status_stamp_ns(status) + SUCCEEDED_STATUS_STAMP_SKEW_NS < self.active_goal_received_ns:
                continue

            self.get_logger().info('[target_pose_delta] nav2 reported target reached; stop monitoring target delta')
            self.active_goal = None
            return

    def _log_target_delta(self):
        if self.active_goal is None:
            return

        goal = self.active_goal
        try:
            transform = self.tf_buffer.lookup_transform(
                goal.header.frame_id,
                self.robot_frame,
                Time(),
                timeout=Duration(seconds=self.tf_timeout),
            )
        except TransformException as exc:
            self.get_logger().warn(
                f'[target_pose_delta] waiting for TF {goal.header.frame_id}->{self.robot_frame}: {exc}',
                throttle_duration_sec=5.0,
            )
            return

        robot = transform.transform.translation
        robot_yaw = yaw_from_quaternion(transform.transform.rotation)
        goal_yaw = yaw_from_quaternion(goal.pose.orientation)

        dx_global = goal.pose.position.x - robot.x
        dy_global = goal.pose.position.y - robot.y
        cos_yaw = math.cos(robot_yaw)
        sin_yaw = math.sin(robot_yaw)
        dx_robot = cos_yaw * dx_global + sin_yaw * dy_global
        dy_robot = -sin_yaw * dx_global + cos_yaw * dy_global
        xy_delta = math.hypot(dx_global, dy_global)
        yaw_delta = normalize_angle(goal_yaw - robot_yaw)

        xy_ok = xy_delta <= self.xy_goal_tolerance
        yaw_ok = abs(yaw_delta) <= self.yaw_goal_tolerance
        self.get_logger().info(
            '[target_pose_delta] '
            f'forward={dx_robot:.3f} m lateral={dy_robot:.3f} m '
            f'xy={xy_delta:.3f}/{self.xy_goal_tolerance:.3f} m '
            f'yaw={yaw_delta:.3f}/{self.yaw_goal_tolerance:.3f} rad '
            f'yaw_deg={math.degrees(yaw_delta):.1f} '
            f'in_tolerance={xy_ok and yaw_ok}'
        )

        if xy_ok and yaw_ok:
            self.get_logger().info('[target_pose_delta] target is within configured tolerances')
            self.active_goal = None


def main():
    rclpy.init()
    node = TargetPoseDeltaMonitor()
    try:
        rclpy.spin(node)
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    main()
