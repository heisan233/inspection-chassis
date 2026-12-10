#!/usr/bin/env python3

import argparse
import time


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description='Wait until a TF transform is available.')
    parser.add_argument('--target-frame', default='map')
    parser.add_argument('--source-frame', default='base_link')
    parser.add_argument('--timeout', type=float, default=30.0)
    parser.add_argument('--period', type=float, default=0.1)
    parser.add_argument(
        '--max-age',
        type=float,
        default=2.0,
        help='Maximum allowed transform age in seconds; <=0 disables the freshness check.',
    )
    return parser


def stamp_to_sec(stamp) -> float:
    return float(stamp.sec) + float(stamp.nanosec) * 1e-9


def is_transform_fresh(transform, now_sec: float, max_age_sec: float) -> bool:
    if max_age_sec <= 0.0:
        return True
    return now_sec - stamp_to_sec(transform.header.stamp) <= max_age_sec


def main() -> int:
    args = build_parser().parse_args()

    import rclpy
    from rclpy.time import Time
    import tf2_ros

    rclpy.init()
    node = rclpy.create_node('wait_for_tf')
    buffer = tf2_ros.Buffer()
    listener = tf2_ros.TransformListener(buffer, node)

    deadline = time.monotonic() + args.timeout if args.timeout > 0.0 else None
    last_error = 'not checked yet'
    try:
        while rclpy.ok():
            rclpy.spin_once(node, timeout_sec=args.period)
            try:
                transform = buffer.lookup_transform(args.target_frame, args.source_frame, Time())
                now_sec = stamp_to_sec(node.get_clock().now().to_msg())
                if not is_transform_fresh(transform, now_sec=now_sec, max_age_sec=args.max_age):
                    stamp_sec = stamp_to_sec(transform.header.stamp)
                    last_error = (
                        f'TF is stale: stamp={stamp_sec:.6f}, now={now_sec:.6f}, '
                        f'age={now_sec - stamp_sec:.3f}s, max_age={args.max_age:.3f}s'
                    )
                    if deadline is None or time.monotonic() < deadline:
                        continue
                    node.get_logger().error(
                        f'Timed out waiting for fresh TF {args.target_frame} <- {args.source_frame}: {last_error}'
                    )
                    return 1
                node.get_logger().info(
                    f'TF available: {args.target_frame} <- {args.source_frame}'
                )
                return 0
            except Exception as exc:
                last_error = str(exc)
                if deadline is not None and time.monotonic() >= deadline:
                    node.get_logger().error(
                        f'Timed out waiting for TF {args.target_frame} <- {args.source_frame}: {last_error}'
                    )
                    return 1
    finally:
        node.destroy_node()
        rclpy.shutdown()

    return 1


if __name__ == '__main__':
    raise SystemExit(main())
