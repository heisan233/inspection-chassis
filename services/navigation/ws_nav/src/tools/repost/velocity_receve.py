#!/usr/bin/env python3
import argparse
import json
import math
import os
import time
from pathlib import Path

import rclpy
from geometry_msgs.msg import Twist

COMMAND_TIMEOUT = 0.5
HEARTBEAT_TIMEOUT = 0.5
TICK = 0.05
MAX_DURATION = 30.0
PREVIEW_TOPIC = "/inspection_navigation/guarded_preview"
LIVE_TOPIC = "/cmd_vel"


def read_json(path):
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def atomic_json(path, data):
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(data))
    temporary.replace(path)


def heartbeat_fresh(path, topic):
    data = read_json(path)
    now = time.monotonic()
    try:
        return data["topic"] == topic and 0 <= now - float(data["timestamp"]) <= HEARTBEAT_TIMEOUT
    except (TypeError, KeyError, ValueError, OverflowError):
        return False


def check_arm(data, topic, now):
    try:
        start = float(data["started_at"])
        deadline = float(data["deadline"])
        if data["topic"] == topic and start <= now <= deadline and 0 < deadline - start <= MAX_DURATION:
            return start
    except (TypeError, KeyError, ValueError, OverflowError):
        pass
    return None


def read_velocity(path, armed_at):
    data = read_json(path)
    now = time.monotonic()
    try:
        stamp = float(data["timestamp"])
        confidence_age = now - float(data["confidence_timestamp"])
        confidence = float(data["confidence"])
        vx = float(data["linear_x"])
        wz = float(data["angular_z"])
    except (TypeError, KeyError, ValueError, OverflowError):
        return None, "command missing or malformed"

    if stamp < armed_at or not 0 <= now - stamp <= COMMAND_TIMEOUT:
        return None, "velocity command expired"
    if not 0 <= confidence_age <= COMMAND_TIMEOUT or not 0.80 <= confidence <= 1.0:
        return None, "localization invalid or expired"
    if not math.isfinite(vx) or not math.isfinite(wz):
        return None, "nonfinite velocity"
    if vx < -0.001:
        return None, "reverse motion rejected during forward test"
    return (max(0.0, min(0.05, vx)), max(-0.15, min(0.15, wz))), None


def request_stop(state, reason):
    try:
        with (state / "stop").open("x") as stream:
            stream.write(reason + "\n")
        print("STOP:", reason, flush=True)
    except FileExistsError:
        pass


def arm_session(state, topic, duration):
    if not 0 < duration <= MAX_DURATION:
        raise SystemExit("Duration must be within 0–30 seconds.")
    if (state / "armed.json").exists() or (state / "stop").exists():
        raise SystemExit("Use a new state directory for each test.")
    for name in ("relay", "watchdog"):
        if not heartbeat_fresh(state / f"{name}.json", topic):
            raise SystemExit(f"{name} is not ready.")
    now = time.monotonic()
    atomic_json(state / "armed.json", {
        "started_at": now, "deadline": now + duration, "topic": topic
    })
    print("ARMED:", topic, "duration:", duration, flush=True)


def run_process(mode, state, topic, command_file):
    if (state / "armed.json").exists() or (state / "stop").exists():
        raise SystemExit("Use a new state directory and start both processes before arming.")

    rclpy.init(args=[])
    node = rclpy.create_node(f"inspection_guarded_{mode}")
    publisher = node.create_publisher(Twist, topic, 1)
    peer = "watchdog" if mode == "relay" else "relay"
    heartbeat = state / f"{mode}.json"
    arm_file = state / "armed.json"
    stop_file = state / "stop"
    seen_arm = False
    motion_started = False

    def publish(vx=0.0, wz=0.0):
        command = Twist()
        command.linear.x = vx
        command.angular.z = wz
        publisher.publish(command)

    def tick():
        nonlocal seen_arm, motion_started
        if arm_file.exists():
            seen_arm = True
        armed_at = check_arm(read_json(arm_file), topic, time.monotonic()) if seen_arm else None

        if topic == LIVE_TOPIC and publisher.get_subscription_count() == 0:
            if seen_arm:
                request_stop(state, "base command subscriber unavailable")
            return

        if seen_arm:
            if armed_at is None:
                request_stop(state, "arm expired, invalid or removed")
            elif not heartbeat_fresh(state / f"{peer}.json", topic):
                request_stop(state, f"{peer} heartbeat expired")

            if mode == "relay":
                values, reason = read_velocity(command_file, armed_at) if armed_at is not None else (None, "arm invalid")
                if reason and motion_started:
                    request_stop(state, reason)
                if stop_file.exists() or values is None:
                    publish()
                else:
                    if abs(values[0]) > 1e-6 or abs(values[1]) > 1e-6:
                        motion_started = True
                    publish(*values)
            elif stop_file.exists():
                publish()

        atomic_json(heartbeat, {"timestamp": time.monotonic(), "topic": topic})

    timer = node.create_timer(TICK, tick)
    print(f"{mode} READY; topic={topic}; waiting for explicit arm", flush=True)
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        if seen_arm or arm_file.exists():
            request_stop(state, f"{mode} stopped")
            if rclpy.ok():
                for _ in range(10):
                    publish()
                    time.sleep(TICK)
        timer.cancel()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


def main():
    parser = argparse.ArgumentParser(description="Guarded host velocity relay and independent watchdog")
    parser.add_argument("mode", choices=["relay", "watchdog", "arm", "stop"])
    parser.add_argument("--state-dir", required=True, type=Path)
    parser.add_argument("--command-file", type=Path)
    parser.add_argument("--duration", type=float, default=25.0)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    topic = LIVE_TOPIC if args.live else PREVIEW_TOPIC

    if args.live and os.environ.get("ROS_DOMAIN_ID") != "30":
        raise SystemExit("Live relay requires ROS_DOMAIN_ID=30.")
    if args.mode == "relay" and args.command_file is None:
        parser.error("relay requires --command-file")

    args.state_dir.mkdir(parents=True, exist_ok=True)
    if args.mode == "arm":
        arm_session(args.state_dir, topic, args.duration)
    elif args.mode == "stop":
        request_stop(args.state_dir, "operator stop")
    else:
        run_process(args.mode, args.state_dir, topic, args.command_file)


if __name__ == "__main__":
    main()
