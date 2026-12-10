#!/usr/bin/env python3

import argparse
import dataclasses
import time


@dataclasses.dataclass(frozen=True)
class StampRow:
    source: str
    stamp_sec: float
    now_sec: float

    @property
    def age_ms(self) -> float:
        return (self.now_sec - self.stamp_sec) * 1000.0


def format_ms(value: float | None) -> str:
    if value is None:
        return 'n/a'
    return f'{value:+.3f}'


def render_snapshot(rows: list[StampRow], reference_name: str) -> str:
    reference_stamp = next((row.stamp_sec for row in rows if row.source == reference_name), None)
    lines = [
        f'{"source":<24} {"stamp":>16} {"now-stamp(ms)":>16} {("stamp-" + reference_name + "(ms)"):>24}',
    ]
    for row in rows:
        rel_ms = None if reference_stamp is None else (row.stamp_sec - reference_stamp) * 1000.0
        lines.append(
            f'{row.source:<24} {row.stamp_sec:>16.9f} {format_ms(row.age_ms):>16} {format_ms(rel_ms):>24}'
        )
    return '\n'.join(lines)


def drain_ready_callbacks(rclpy, node, max_callbacks: int) -> None:
    for _ in range(max_callbacks):
        if not rclpy.ok():
            break
        rclpy.spin_once(node, timeout_sec=0.0)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            'Sample ROS header stamps and latest TF stamp to diagnose whether Livox, FAST_LIO, '
            'LaserScan, TF, and host now() share the same time base.'
        )
    )
    parser.add_argument('--lidar-topic', default='/livox/lidar')
    parser.add_argument('--lidar-msg-type', default='livox_custom', choices=('livox_custom', 'pointcloud2'))
    parser.add_argument('--imu-topic', default='/livox/imu')
    parser.add_argument('--odom-topic', default='/odom_lio')
    parser.add_argument('--scan-topic', default='/scan')
    parser.add_argument('--tf-parent', default='odom')
    parser.add_argument('--tf-child', default='base_link')
    parser.add_argument('--period', type=float, default=1.0, help='Print interval in seconds.')
    parser.add_argument('--duration', type=float, default=30.0, help='Total sampling duration in seconds; <=0 runs forever.')
    parser.add_argument(
        '--max-ready-callbacks',
        type=int,
        default=500,
        help='Maximum queued callbacks to drain between printed snapshots.',
    )
    return parser


class TimeSyncProbe:
    def __init__(self, args):
        import rclpy
        from nav_msgs.msg import Odometry
        from rclpy.time import Time
        from sensor_msgs.msg import Imu, LaserScan, PointCloud2
        import tf2_ros

        if args.lidar_msg_type == 'livox_custom':
            from livox_ros_driver2.msg import CustomMsg
            lidar_msg_type = CustomMsg
        else:
            lidar_msg_type = PointCloud2

        self.rclpy = rclpy
        self.args = args
        self.zero_time = Time()
        self.node = rclpy.create_node('time_sync_probe')
        self.tf_buffer = tf2_ros.Buffer()
        self.tf_listener = tf2_ros.TransformListener(self.tf_buffer, self.node)
        self.latest: dict[str, float] = {}

        self.node.create_subscription(lidar_msg_type, args.lidar_topic, self._callback(args.lidar_topic), 10)
        self.node.create_subscription(Imu, args.imu_topic, self._callback(args.imu_topic), 50)
        self.node.create_subscription(Odometry, args.odom_topic, self._callback(args.odom_topic), 20)
        self.node.create_subscription(LaserScan, args.scan_topic, self._callback(args.scan_topic), 20)

    def _callback(self, name: str):
        def store_stamp(msg):
            self.latest[name] = self._stamp_to_sec(msg.header.stamp)

        return store_stamp

    @staticmethod
    def _stamp_to_sec(stamp) -> float:
        return float(stamp.sec) + float(stamp.nanosec) * 1e-9

    def _now_sec(self) -> float:
        now = self.node.get_clock().now().to_msg()
        return self._stamp_to_sec(now)

    def _rows(self) -> list[StampRow]:
        now_sec = self._now_sec()
        rows = [
            StampRow(name, self.latest[name], now_sec)
            for name in (self.args.lidar_topic, self.args.imu_topic, self.args.odom_topic, self.args.scan_topic)
            if name in self.latest
        ]
        try:
            transform = self.tf_buffer.lookup_transform(
                self.args.tf_parent,
                self.args.tf_child,
                self.zero_time,
            )
            rows.append(
                StampRow(
                    f'tf {self.args.tf_parent}->{self.args.tf_child}',
                    self._stamp_to_sec(transform.header.stamp),
                    now_sec,
                )
            )
        except Exception as exc:
            self.node.get_logger().warn(f'TF lookup failed: {exc}')
        return rows

    def spin(self) -> int:
        start = time.monotonic()
        next_print = start
        while self.rclpy.ok():
            self.rclpy.spin_once(self.node, timeout_sec=0.05)
            drain_ready_callbacks(self.rclpy, self.node, self.args.max_ready_callbacks)
            now_monotonic = time.monotonic()
            if now_monotonic >= next_print:
                print(render_snapshot(self._rows(), reference_name=self.args.lidar_topic), flush=True)
                print('', flush=True)
                next_print = now_monotonic + self.args.period
            if self.args.duration > 0 and now_monotonic - start >= self.args.duration:
                break
        self.node.destroy_node()
        return 0


def main() -> int:
    args = build_parser().parse_args()
    try:
        import rclpy
    except ModuleNotFoundError as exc:
        raise SystemExit(f'ROS 2 Python packages are not available: {exc}')

    rclpy.init()
    try:
        return TimeSyncProbe(args).spin()
    finally:
        rclpy.shutdown()


if __name__ == '__main__':
    raise SystemExit(main())
