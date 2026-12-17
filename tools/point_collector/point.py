"""按空格记录 map 下的 base_link 位姿，独立保存采点草稿。"""
import fcntl
import math
import select
import sys
import termios
import tty
from pathlib import Path

import rclpy
import yaml
from rclpy.node import Node
from tf2_ros import Buffer, TransformException, TransformListener

OUTPUT = Path("/points/2.yaml")


class PointSubscriber(Node):
    def __init__(self):
        super().__init__("point_subscriber")
        self.buffer = Buffer()
        self.listener = TransformListener(self.buffer, self)
        self.points = []
        if OUTPUT.exists():
            self.points = yaml.safe_load(OUTPUT.read_text())["navigation_points"]
            if not isinstance(self.points, list):
                raise ValueError("采集文件格式错误，停止采集")

    def save_point(self):
        try:
            pose = self.buffer.lookup_transform("map", "base_link", rclpy.time.Time())
        except TransformException as exc:
            print(f"定位尚未就绪，未保存：{exc}")
            return
        age = (self.get_clock().now() - rclpy.time.Time.from_msg(pose.header.stamp)).nanoseconds
        if not -1_000_000_000 <= age <= 2_000_000_000:
            print("定位时间异常或数据已过期，未保存")
            return
        xyz, quat = pose.transform.translation, pose.transform.rotation
        if not all(math.isfinite(v) for v in (xyz.x, xyz.y, xyz.z, quat.x, quat.y, quat.z, quat.w)):
            print("定位坐标无效，未保存")
            return
        names = {item["name"] for item in self.points}
        number = len(names) + 1
        while f"point{number}" in names:
            number += 1
        point = dict(name=f"point{number}", position=dict(x=xyz.x, y=xyz.y, z=xyz.z),
                     orientation=dict(x=quat.x, y=quat.y, z=quat.z, w=quat.w))
        tmp = OUTPUT.with_suffix(".tmp")
        tmp.write_text(yaml.safe_dump({"navigation_points": [*self.points, point]}, sort_keys=False))
        tmp.replace(OUTPUT)
        self.points.append(point)
        print("已保存", point)

    def run(self):
        original = termios.tcgetattr(sys.stdin)
        print(f"已有 {len(self.points)} 个点。空格采集，Ctrl+C 退出。")
        try:
            tty.setcbreak(sys.stdin.fileno())
            while rclpy.ok():
                rclpy.spin_once(self, timeout_sec=0.05)
                if select.select([sys.stdin], [], [], 0)[0]:
                    key = sys.stdin.read(1)
                    if not key:
                        break
                    if key == " ":
                        self.save_point()
        finally:
            termios.tcsetattr(sys.stdin, termios.TCSADRAIN, original)


if __name__ == "__main__":
    if not sys.stdin.isatty():
        raise SystemExit("请通过 docker compose run --rm point-collector 交互运行")
    with open(OUTPUT.with_suffix(".lock"), "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        rclpy.init()
        node = PointSubscriber()
        try:
            node.run()
        except KeyboardInterrupt:
            pass
        finally:
            node.destroy_node()
            rclpy.try_shutdown()
