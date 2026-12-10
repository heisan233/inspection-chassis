#!/usr/bin/env python3

import sys

import rclpy
from rclpy.node import Node
from geometry_msgs.msg import PoseWithCovarianceStamped


class InitialPosePublisher(Node):

    def __init__(self):
        super().__init__('initial_pose_publisher')

        # 发布的话题
        self.declare_parameter('topic', '/initialpose')

        # ==========================================================
        # 默认起始位置：point6
        # ==========================================================
        self.declare_parameter('x', 6.684)
        self.declare_parameter('y', -2.727)
        self.declare_parameter('z', -1.474)

        self.declare_parameter('qx', -0.032)
        self.declare_parameter('qy', -0.006)
        self.declare_parameter('qz', 0.999)
        self.declare_parameter('qw', -0.009)

        # 重复发布次数
        self.declare_parameter('repeat', 5)

        # 等待订阅者的最大时间
        self.declare_parameter('timeout', 20.0)

        self.topic = self.get_parameter('topic').value

        self.x = float(self.get_parameter('x').value)
        self.y = float(self.get_parameter('y').value)
        self.z = float(self.get_parameter('z').value)

        self.qx = float(self.get_parameter('qx').value)
        self.qy = float(self.get_parameter('qy').value)
        self.qz = float(self.get_parameter('qz').value)
        self.qw = float(self.get_parameter('qw').value)

        self.repeat = int(self.get_parameter('repeat').value)
        self.timeout = float(self.get_parameter('timeout').value)

        self.publisher = self.create_publisher(
            PoseWithCovarianceStamped,
            self.topic,
            10
        )

        self.start_time = self.get_clock().now()
        self.sent_count = 0

        self.timer = self.create_timer(
            0.1,
            self.timer_callback
        )

        self.get_logger().info(
            f'Waiting for subscriber on {self.topic} ...'
        )

        self.get_logger().info(
            'Initial pose = point6: '
            f'x={self.x:.3f}, '
            f'y={self.y:.3f}, '
            f'z={self.z:.3f}'
        )

    def timer_callback(self):

        # ----------------------------------------------------------
        # 等待重定位节点真正订阅 /initialpose
        # 防止程序启动过早导致初始位置消息丢失
        # ----------------------------------------------------------
        if self.count_subscribers(self.topic) == 0:

            elapsed = (
                self.get_clock().now() - self.start_time
            ).nanoseconds / 1e9

            if elapsed > self.timeout:
                self.get_logger().error(
                    f'No subscriber on {self.topic} '
                    f'after {self.timeout:.1f}s'
                )

                rclpy.shutdown()

            return

        msg = PoseWithCovarianceStamped()

        msg.header.stamp = self.get_clock().now().to_msg()
        msg.header.frame_id = 'map'

        # ==========================================================
        # point6 位置
        # ==========================================================
        msg.pose.pose.position.x = self.x
        msg.pose.pose.position.y = self.y
        msg.pose.pose.position.z = self.z

        # ==========================================================
        # point6 姿态
        # ==========================================================
        msg.pose.pose.orientation.x = self.qx
        msg.pose.pose.orientation.y = self.qy
        msg.pose.pose.orientation.z = self.qz
        msg.pose.pose.orientation.w = self.qw

        # ----------------------------------------------------------
        # 初始位置协方差
        # ----------------------------------------------------------
        msg.pose.covariance[0] = 0.25
        msg.pose.covariance[7] = 0.25
        msg.pose.covariance[14] = 0.25

        msg.pose.covariance[21] = 0.0685
        msg.pose.covariance[28] = 0.0685
        msg.pose.covariance[35] = 0.0685

        self.publisher.publish(msg)

        self.sent_count += 1

        self.get_logger().info(
            f'Published point6 initial pose '
            f'[{self.sent_count}/{self.repeat}]'
        )

        # ----------------------------------------------------------
        # 连续发布 5 次以后退出
        # ----------------------------------------------------------
        if self.sent_count >= self.repeat:

            self.get_logger().info(
                'point6 initial pose published successfully.'
            )

            self.timer.cancel()
            rclpy.shutdown()


def main(args=None):

    rclpy.init(args=args)

    node = InitialPosePublisher()

    try:
        rclpy.spin(node)

    except KeyboardInterrupt:
        pass

    finally:

        node.destroy_node()

        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
