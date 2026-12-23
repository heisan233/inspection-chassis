#!/usr/bin/env python3
"""导出导航速度指令和定位置信度，供宿主机转发程序读取。"""

import argparse
import json
import os
import time
from pathlib import Path

import rclpy
from geometry_msgs.msg import Twist
from std_msgs.msg import Float32


def main():
    parser = argparse.ArgumentParser(description="Export Nav2 velocity and localization confidence")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("/results/bridge-command.json"),
        help="Shared JSON file read by the host relay",
    )
    args = parser.parse_args()

    target = args.output
    if not target.parent.is_dir():
        parser.error(f"Output directory does not exist: {target.parent}")

    temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    rclpy.init(args=[])
    node = rclpy.create_node("navigation_velocity_exporter")

    confidence = None
    confidence_timestamp = None

    def confidence_callback(msg):
        nonlocal confidence, confidence_timestamp
        confidence = msg.data
        confidence_timestamp = time.monotonic()

    def velocity_callback(msg):
        command = {
            "timestamp": time.monotonic(),
            "linear_x": msg.linear.x,
            "angular_z": msg.angular.z,
            "confidence": confidence,
            "confidence_timestamp": confidence_timestamp,
        }
        # 原子替换避免宿主机读取到尚未写完的 JSON。
        temporary.write_text(json.dumps(command), encoding="utf-8")
        temporary.replace(target)
        print(command, flush=True)

    node.create_subscription(Twist, "/cmd_vel", velocity_callback, 10)
    node.create_subscription(Float32, "/localization_3d_confidence", confidence_callback, 10)

    print(f"Waiting for velocity and localization data; output={target}", flush=True)
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        temporary.unlink(missing_ok=True)
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
