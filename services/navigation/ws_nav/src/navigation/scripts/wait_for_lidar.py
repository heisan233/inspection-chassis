#!/usr/bin/env python3

import argparse
import subprocess
import time


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description='Wait until a ROS2 topic receives a message.')
    parser.add_argument('--topic', default='/livox/lidar')
    parser.add_argument('--timeout', type=float, default=10.0)
    return parser


def main() -> int:
    args = build_parser().parse_args()

    print(f'Waiting for message on topic "{args.topic}" (timeout={args.timeout}s)...')

    deadline = time.monotonic() + args.timeout
    while (remaining := deadline - time.monotonic()) > 0:
        try:
            result = subprocess.run(
                [
                    'ros2', 'topic', 'echo', '--no-arr', '--once', args.topic,
                ],
                capture_output=True,
                text=True,
                timeout=remaining,
            )
        except subprocess.TimeoutExpired:
            break
        if result.returncode == 0 and result.stdout.strip():
            print(f'Received message on topic "{args.topic}".')
            return 0
        # The topic type may be unknown until the publisher is discovered.
        time.sleep(min(0.2, max(0.0, deadline - time.monotonic())))

    print(f'Timed out waiting for message on topic "{args.topic}" after {args.timeout}s.')
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
