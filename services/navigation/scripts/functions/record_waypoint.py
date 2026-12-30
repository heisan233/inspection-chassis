#!/usr/bin/env python3
"""在当前导航地图上连续采集底盘位姿，保存为巡检 routes.yaml。"""

import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import math
import os
from pathlib import Path
import re
import select
import signal
import sys
import tempfile
import termios
import time
import tty

import yaml


MAP_FRAME = "map"
BASE_FRAME = "base_link"
ROUTES_FILE = "routes.yaml"
POSITION_FIELDS = "xyz"
ORIENTATION_FIELDS = "xyzw"
POINT_NAME = re.compile(r"[A-Za-z0-9_-]{1,80}")


def positive_seconds(value):
    seconds = float(value)
    if not math.isfinite(seconds) or seconds <= 0:
        raise argparse.ArgumentTypeError("秒数必须是有限的正数")
    return seconds


def parse_with_ros(parser):
    arguments = sys.argv[1:]
    if "--ros-args" in arguments:
        index = arguments.index("--ros-args")
        return parser.parse_args(arguments[:index]), arguments[index:]
    return parser.parse_args(arguments), []


def yaml_data(path):
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"YAML 应为映射：{path}")
    return data


def map_file(root, name):
    if not isinstance(name, str) or not name:
        raise ValueError("地图文件名不能为空")
    relative = Path(name)
    path = (root / relative).resolve()
    if relative.is_absolute() or ".." in relative.parts or not path.is_relative_to(root):
        raise ValueError(f"地图文件须位于地图目录内：{name}")
    if not path.is_file() or not path.stat().st_size:
        raise ValueError(f"地图文件缺失或为空：{path}")
    return path


def file_digest(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def map_metadata(root, pcd, map_yaml):
    cloud = map_file(root, pcd)
    config = map_file(root, map_yaml)
    image = yaml_data(config).get("image")
    if not isinstance(image, str) or not image:
        raise ValueError(f"地图 YAML 缺少 image：{config}")
    image_path = map_file(root, str(Path(map_yaml).parent / image))
    files = {"pcd": cloud, "yaml": config, "image": image_path}
    return {
        "frame_id": MAP_FRAME,
        **{
            kind: {"file": str(path.relative_to(root)), "sha256": file_digest(path)}
            for kind, path in files.items()
        },
    }


def validate_pose(pose):
    for key, fields in (("position", POSITION_FIELDS), ("orientation", ORIENTATION_FIELDS)):
        values = pose.get(key)
        if not isinstance(values, dict) or set(values) != set(fields):
            raise ValueError(f"{key} 必须包含 {', '.join(fields)}")
        if any(type(value) not in (int, float) or not math.isfinite(value)
               for value in values.values()):
            raise ValueError(f"{key} 含有无效坐标")
    norm = math.hypot(*pose["orientation"].values())
    if not math.isclose(norm, 1.0, abs_tol=0.01):
        raise ValueError("姿态四元数未归一化")


def validate_name(name):
    if not isinstance(name, str) or not POINT_NAME.fullmatch(name):
        raise ValueError("点位名称须由 1 至 80 个英文字母、数字、下划线或连字符组成")


def load_routes(root, expected_map=None, *, path=None):
    if path is None:
        path = root / ROUTES_FILE
    route = yaml_data(path)
    metadata = route.get("map")
    if not isinstance(metadata, dict):
        raise ValueError(f"{path} 缺少地图校验信息")
    if expected_map is None:
        try:
            expected_map = map_metadata(root, metadata["pcd"]["file"], metadata["yaml"]["file"])
        except (KeyError, TypeError) as exc:
            raise ValueError(f"{path} 的地图校验信息格式错误") from exc
    if metadata != expected_map:
        raise ValueError("点位文件与当前 PCD、地图 YAML 或图像不匹配，请核对地图版本")
    points = route.get("navigation_points")
    if not isinstance(points, list):
        raise ValueError(f"{path} 缺少 navigation_points 列表")
    names = set()
    for point in points:
        if not isinstance(point, dict):
            raise ValueError("巡检点应为映射")
        name = point.get("name")
        validate_name(name)
        if name in names:
            raise ValueError(f"点位名称重复：{name}")
        names.add(name)
        validate_pose(point)
        if not isinstance(point.get("presets", []), list):
            raise ValueError(f"点位 {name} 的 presets 应为列表")
    return route


def atomic_write(path, contents):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=path.parent, prefix=f".{path.name}.", encoding="utf-8", mode="w", delete=False
        ) as stream:
            temporary = Path(stream.name)
            stream.write(contents)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


@contextmanager
def exclusive_lock(path, message):
    with path.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError(message) from exc
        yield


def save_points(root, metadata, poses, name=None, replace=False):
    for pose in poses:
        validate_pose(pose)
    path = root / ROUTES_FILE
    with exclusive_lock(root / ".routes.lock", "此地图的点位文件正在写入"):
        current_map = map_metadata(root, metadata["pcd"]["file"], metadata["yaml"]["file"])
        if current_map != metadata:
            raise ValueError("采集期间地图发生变化，请核对定位和地图版本后重新打开采点工具")
        route = load_routes(root, metadata) if path.exists() else {
            "map": metadata, "navigation_points": []
        }
        points = route["navigation_points"]
        by_name = {point["name"]: point for point in points}

        if name is None:
            sequence = (int(key[5:]) for key in by_name if re.fullmatch(r"point[0-9]+", key))
            next_number = max(sequence, default=0) + 1
            names = [f"point{next_number + index}" for index in range(len(poses))]
            for point_name in names:
                validate_name(point_name)
            points.extend({"name": key, **pose, "presets": []} for key, pose in zip(names, poses))
        else:
            validate_name(name)
            names = [name]
            pose, = poses
            if name in by_name:
                if not replace:
                    raise ValueError(f"点位 {name} 已存在，更新位姿请显式指定 --replace")
                by_name[name].update(pose)
            elif replace:
                raise ValueError(f"找不到要更新的点位：{name}")
            else:
                points.append({"name": name, **pose, "presets": []})
        atomic_write(path, yaml.safe_dump(route, allow_unicode=True, sort_keys=False))
    return names


def save_point(root, metadata, pose, name=None, replace=False):
    return save_points(root, metadata, [pose], name, replace)[0]


def yaw(pose):
    x, y, z, w = (pose["orientation"][key] for key in ORIENTATION_FIELDS)
    return math.atan2(2.0 * (w * z + x * y), w*w + x*x - y*y - z*z)


@contextmanager
def ros_node(name, ros_args):
    try:
        import rclpy
        from rclpy.signals import SignalHandlerOptions
        from tf2_ros import Buffer, TransformListener
    except ImportError as exc:
        raise RuntimeError("请先加载 ROS 2 Humble 环境以及 tf2_ros") from exc

    rclpy.init(args=[sys.argv[0], *ros_args], signal_handler_options=SignalHandlerOptions.NO)
    try:
        node = rclpy.create_node(name)
        try:
            buffer = Buffer(node=node)
            listener = TransformListener(buffer, node)
            try:
                yield rclpy, node, buffer
            finally:
                listener.unregister()
        finally:
            node.destroy_node()
    finally:
        rclpy.try_shutdown()


def current_pose(node, buffer, max_age):
    return pose_sample(node, buffer, max_age)[0]


def pose_sample(node, buffer, max_age):
    """时间戳和位姿取自同一帧，便于到点复核剔除重复反馈。"""
    from rclpy.time import Time
    from tf2_ros import TransformException

    try:
        transform = buffer.lookup_transform(MAP_FRAME, BASE_FRAME, Time())
    except TransformException as exc:
        raise ValueError(f"等待 {MAP_FRAME} → {BASE_FRAME} 定位：{exc}") from exc
    stamp = Time.from_msg(transform.header.stamp)
    age = (node.get_clock().now().nanoseconds - stamp.nanoseconds) / 1e9
    if stamp.nanoseconds == 0 or not -1.0 <= age <= max_age:
        raise ValueError(f"定位 TF 时间异常或已过期（{age:.2f} 秒）")
    pose = {
        "position": {key: getattr(transform.transform.translation, key) for key in POSITION_FIELDS},
        "orientation": {key: getattr(transform.transform.rotation, key) for key in ORIENTATION_FIELDS},
    }
    validate_pose(pose)
    return pose, stamp.nanoseconds


def wait_pose(rclpy, node, buffer, max_age, timeout):
    deadline = time.monotonic() + timeout
    while True:
        try:
            return current_pose(node, buffer, max_age)
        except ValueError:
            if time.monotonic() >= deadline:
                raise
        rclpy.spin_once(node, timeout_sec=0.1)


def pose_text(pose):
    position = pose["position"]
    return (f"x={position['x']:.3f} m，y={position['y']:.3f} m，"
            f"yaw={math.degrees(yaw(pose)):.1f}°")


def collect_points(rclpy, node, buffer, max_age, stopping):
    fd = sys.stdin.fileno()
    original = termios.tcgetattr(fd)
    poses = []
    print("每到一个巡检点，停车后按空格暂存位姿。按 Ctrl+C 保存本轮点位并退出。", flush=True)
    try:
        tty.setcbreak(fd)
        while not stopping() and rclpy.ok():
            rclpy.spin_once(node, timeout_sec=0.08)
            if stopping() or not select.select([fd], [], [], 0)[0]:
                continue
            key = os.read(fd, 1)
            if key == b"\x03":
                return poses
            if key in (b"", b"\x04"):
                raise RuntimeError("采集终端已关闭，本轮点位未保存。请用 Ctrl+C 正常保存")
            if key == b" ":
                try:
                    pose = current_pose(node, buffer, max_age)
                except ValueError as exc:
                    print(f"未采集：{exc}", file=sys.stderr, flush=True)
                    continue
                poses.append(pose)
                print(f"已暂存本轮第 {len(poses)} 个点：{pose_text(pose)}", flush=True)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, original)
    return poses


def record(root, metadata, args, ros_args):
    with ros_node("inspection_waypoint_recorder", ros_args) as (rclpy, node, buffer):
        pose = wait_pose(rclpy, node, buffer, args.tf_max_age, args.wait_timeout)
        if args.name is not None:
            name = save_point(root, metadata, pose, args.name, args.replace)
            print(f"已保存 {name}：{pose_text(pose)}", flush=True)
            return

        interrupted = False

        def finish(_signum, _frame):
            nonlocal interrupted
            interrupted = True

        previous = signal.signal(signal.SIGINT, finish)
        try:
            poses = collect_points(rclpy, node, buffer, args.tf_max_age, lambda: interrupted)
            if poses:
                names = save_points(root, metadata, poses)
                print(f"\n已保存 {len(names)} 个点位（{', '.join(names)}）：{root / ROUTES_FILE}")
            else:
                print("\n本轮未采集点位。")
        finally:
            signal.signal(signal.SIGINT, previous)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", nargs="?", type=Path, help="建图结果总目录，自动启动导航和键盘控制")
    parser.add_argument("--map-dir", type=Path, help="连接已运行的导航，指定地图文件所在目录")
    parser.add_argument("--pcd", default="moving.pcd", help="PCD 文件名（默认 moving.pcd）")
    parser.add_argument("--yaml", default="moving.yaml", help="地图 YAML 文件名（默认 moving.yaml）")
    parser.add_argument("--name", help="保存一个指定名称的点位，省略时按空格连续采点")
    parser.add_argument("--replace", action="store_true", help="更新 --name 点位的位姿并保留已有预置点")
    parser.add_argument("--tf-max-age", type=positive_seconds, default=2.0, help="TF 最大时龄，单位秒（默认 2）")
    parser.add_argument("--wait-timeout", type=positive_seconds, default=10.0, help="等待 TF 就绪的秒数（默认 10）")
    args, ros_args = parse_with_ros(parser)
    if (args.run is None) == (args.map_dir is None):
        parser.error("请指定建图结果总目录或 --map-dir，两者选其一")
    if args.run is not None and args.name is not None:
        parser.error("--name 单点模式请使用 --map-dir")
    if args.replace and args.name is None:
        parser.error("--replace 需要 --name")
    if args.name is None and not sys.stdin.isatty():
        parser.error("连续采点需要交互终端，请使用本地终端或 SSH -t，也可通过 --name 单点采集")

    try:
        root = (args.run / "mapping" / "maps" if args.run is not None else args.map_dir).resolve()
        if args.name is not None:
            validate_name(args.name)
        metadata = map_metadata(root, args.pcd, args.yaml)
        route_path = root / ROUTES_FILE
        points = load_routes(root, metadata)["navigation_points"] if route_path.exists() else []
        if args.run is not None:
            helper = Path(__file__).resolve().parent / "record_waypoint_session.sh"
            os.execvp("bash", [
                "bash", str(helper), str(args.run.resolve()), args.pcd, args.yaml,
                str(args.tf_max_age), str(args.wait_timeout), *ros_args,
            ])
        print(f"点位文件：{route_path}，已有 {len(points)} 个点。", flush=True)
        record(root, metadata, args, ros_args)
    except KeyboardInterrupt:
        print("\n已结束采集，已保存的点位保留。")
    except (OSError, ValueError, RuntimeError, yaml.YAMLError) as exc:
        print(f"采点失败：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
