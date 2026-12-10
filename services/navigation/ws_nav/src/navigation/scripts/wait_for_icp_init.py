#!/usr/bin/env python3
"""
Wait for ICP localization initialization to succeed by detecting pose changes
on the odom2map topic.

ICP 成功：/odom2map 位姿随 ICP 结果持续更新
ICP 失败（含全局定位回退失败）：/odom2map 位姿冻结在 initialpose
"""

import argparse
import time


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description='Detect ICP init failure by checking whether /odom2map pose is being updated.'
    )
    parser.add_argument('--topic', default='/odom2map',
                        help='Odometry topic for map->odom transform')
    parser.add_argument('--timeout', type=float, default=100.0,
                        help='Max wait time in seconds '
                             '(ICP 30 attempts + global fallback 3 attempts + margin)')
    parser.add_argument('--period', type=float, default=0.2,
                        help='Spin period in seconds')
    return parser


def poses_differ(p1, p2, eps=1e-9):
    pos1, quat1 = p1
    pos2, quat2 = p2
    for i in range(3):
        if abs(pos1[i] - pos2[i]) > eps:
            return True
    for i in range(4):
        if abs(quat1[i] - quat2[i]) > eps:
            return True
    return False


def main() -> int:
    args = build_parser().parse_args()

    import rclpy
    from nav_msgs.msg import Odometry

    rclpy.init()
    node = rclpy.create_node('wait_for_icp_init')

    first_pose = None
    got_first = False
    pose_changed = False

    def callback(msg: Odometry):
        nonlocal first_pose, got_first, pose_changed
        p = msg.pose.pose.position
        q = msg.pose.pose.orientation
        current = ([p.x, p.y, p.z], [q.x, q.y, q.z, q.w])

        if not got_first:
            first_pose = current
            got_first = True
            node.get_logger().info(
                f'First odom2map pose: pos=({p.x:.4f}, {p.y:.4f}, {p.z:.4f})'
            )
            return

        if not pose_changed and poses_differ(first_pose, current):
            pose_changed = True
            node.get_logger().info(
                f'ICP localization is active — pose updated to '
                f'pos=({p.x:.4f}, {p.y:.4f}, {p.z:.4f})'
            )

    sub = node.create_subscription(Odometry, args.topic, callback, 10)

    # 等待首条 /odom2map 的超时（FAST_LIO + open3d_loc 启动耗时）
    first_msg_deadline = time.monotonic() + 30.0
    result = 1
    deadline = None  # 收到首条消息后才开始倒计时
    try:
        while rclpy.ok():
            rclpy.spin_once(node, timeout_sec=args.period)

            if not got_first:
                if time.monotonic() >= first_msg_deadline:
                    node.get_logger().error(
                        f'Timed out waiting for first "{args.topic}" message after 30s'
                    )
                    break
                continue

            # 收到首条消息后启动真正的 ICP 初始化超时倒计时
            if deadline is None:
                deadline = time.monotonic() + args.timeout
                node.get_logger().info(
                    f'Waiting up to {args.timeout}s for ICP init to update the pose...'
                )

            if pose_changed:
                result = 0
                break

            if time.monotonic() >= deadline:
                node.get_logger().error(
                    f'Pose on "{args.topic}" has not changed for {args.timeout}s — '
                    f'ICP init likely failed (including global localization fallback)'
                )
                break
    finally:
        node.destroy_node()
        rclpy.shutdown()

    return result


if __name__ == '__main__':
    raise SystemExit(main())
