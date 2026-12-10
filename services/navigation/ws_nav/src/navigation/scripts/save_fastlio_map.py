#!/usr/bin/env python3

import argparse
import sys

import rclpy
from rclpy.node import Node
from std_srvs.srv import Trigger


class MapSaveClient(Node):
    def __init__(self, service_name: str) -> None:
        super().__init__('save_fastlio_map_client')
        self._client = self.create_client(Trigger, service_name)

    def call(self, timeout_sec: float) -> int:
        self.get_logger().info(f'Waiting for service: {self._client.srv_name}')
        if not self._client.wait_for_service(timeout_sec=timeout_sec):
            self.get_logger().error('Timed out waiting for map save service')
            return 1

        future = self._client.call_async(Trigger.Request())
        rclpy.spin_until_future_complete(self, future, timeout_sec=timeout_sec)
        if not future.done():
            self.get_logger().error('Timed out waiting for map save response')
            return 1

        result = future.result()
        if result is None:
            self.get_logger().error('Map save service returned no result')
            return 1
        if result.success:
            self.get_logger().info(result.message or 'Map saved successfully')
            return 0

        self.get_logger().error(result.message or 'Map save failed')
        return 1


def parse_args(argv):
    parser = argparse.ArgumentParser(description='Call FAST_LIO map save service explicitly.')
    parser.add_argument('--service', default='/map_save', help='Service name to call')
    parser.add_argument('--timeout', type=float, default=10.0, help='Seconds to wait for service and response')
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv if argv is not None else sys.argv[1:])
    rclpy.init()
    node = MapSaveClient(args.service)
    try:
      return node.call(args.timeout)
    finally:
      node.destroy_node()
      rclpy.shutdown()


if __name__ == '__main__':
    sys.exit(main())
