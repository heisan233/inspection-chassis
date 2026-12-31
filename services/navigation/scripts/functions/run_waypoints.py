#!/usr/bin/env python3
"""按点位文件的顺序规划或逐点执行 Nav2 导航。"""

import argparse
from contextlib import nullcontext
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import signal
import sys
import time

import yaml

from record_waypoint import (
    MAP_FRAME,
    ORIENTATION_FIELDS,
    POSITION_FIELDS,
    ROUTES_FILE,
    atomic_write,
    current_pose,
    exclusive_lock,
    load_routes,
    map_metadata,
    parse_with_ros,
    positive_seconds,
    ros_node,
    yaw,
)


def utc_now():
    return datetime.now(timezone.utc)


class RouteCancelled(RuntimeError):
    pass


class WaypointNavigator:
    def __init__(self, rclpy, node, buffer, args):
        try:
            from action_msgs.msg import GoalStatus, GoalStatusArray
            from nav2_msgs.action import ComputePathToPose, NavigateToPose
            from rclpy.action import ActionClient
            from rclpy.qos import DurabilityPolicy, QoSProfile
            from std_srvs.srv import Trigger
        except ImportError as exc:
            raise RuntimeError("请使用装有 nav2_msgs 的 ROS 2 Humble 环境") from exc

        self.rclpy = rclpy
        self.node = node
        self.buffer = buffer
        self.args = args
        self.goal_status = GoalStatus
        self.action_type = NavigateToPose if args.execute else ComputePathToPose
        self.action_name = "/navigate_to_pose" if args.execute else "/compute_path_to_pose"
        self.action = ActionClient(node, self.action_type, self.action_name)
        self.lifecycle_type = Trigger
        self.lifecycle = node.create_client(Trigger, "/lifecycle_manager_navigation/is_active")
        self.cancel_requested = False
        self.active_goal = False
        self.status_subscription = None
        if args.execute:
            self.status_subscription = node.create_subscription(
                GoalStatusArray, f"{self.action_name}/_action/status", self.update_status,
                QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL),
            )

    def update_status(self, message):
        active = {
            self.goal_status.STATUS_ACCEPTED,
            self.goal_status.STATUS_EXECUTING,
            self.goal_status.STATUS_CANCELING,
        }
        self.active_goal = any(goal.status in active for goal in message.status_list)

    def request_cancel(self, _signum, _frame):
        self.cancel_requested = True

    def check_cancelled(self):
        if self.cancel_requested:
            raise RouteCancelled("操作员已请求取消")

    def wait(self, condition, deadline, description, cancellable=True):
        while not condition():
            if cancellable:
                self.check_cancelled()
            if time.monotonic() >= deadline:
                raise TimeoutError(f"等待超时：{description}")
            self.rclpy.spin_once(self.node, timeout_sec=0.1)

    def wait_result(self, future, deadline, description, cancellable=True):
        self.wait(future.done, deadline, description, cancellable)
        return future.result()

    def pose(self, deadline):
        while True:
            self.check_cancelled()
            try:
                return current_pose(self.node, self.buffer, self.args.tf_max_age)
            except ValueError:
                if time.monotonic() >= deadline:
                    raise
            self.rclpy.spin_once(self.node, timeout_sec=0.1)

    def ready(self):
        deadline = time.monotonic() + self.args.ready_timeout
        self.wait(self.action.server_is_ready, deadline, self.action_name)
        self.wait(self.lifecycle.service_is_ready, deadline, "Nav2 生命周期管理器")
        response = self.wait_result(
            self.lifecycle.call_async(self.lifecycle_type.Request()), deadline, "Nav2 就绪状态"
        )
        if response is None or not response.success:
            raise RuntimeError("Nav2 尚未激活，请等待导航启动完成")
        pose = self.pose(deadline)
        if self.active_goal:
            raise RuntimeError("已有 Nav2 导航目标在执行，请先结束该任务")
        return pose

    def fill_pose(self, message, pose):
        message.header.frame_id = MAP_FRAME
        message.header.stamp = self.node.get_clock().now().to_msg()
        for key in POSITION_FIELDS:
            setattr(message.pose.position, key, float(pose["position"][key]))
        orientation = pose["orientation"]
        norm = math.hypot(*orientation.values())
        for key in ORIENTATION_FIELDS:
            setattr(message.pose.orientation, key, float(orientation[key]) / norm)

    def action_result(self, goal, timeout):
        self.check_cancelled()
        try:
            handle = self.wait_result(
                self.action.send_goal_async(goal), time.monotonic() + self.args.ready_timeout,
                "Action 接收目标", cancellable=False,
            )
        except TimeoutError as exc:
            raise RuntimeError("未收到目标接收状态，请现场核对 Nav2 和底盘状态") from exc
        if handle is None or not handle.accepted:
            raise RuntimeError("Nav2 拒绝了目标")
        result = handle.get_result_async()
        try:
            self.check_cancelled()
            return self.wait_result(result, time.monotonic() + timeout, "Action 最终结果")
        except (RouteCancelled, TimeoutError):
            terminal = {
                self.goal_status.STATUS_CANCELED,
                self.goal_status.STATUS_SUCCEEDED,
                self.goal_status.STATUS_ABORTED,
            }
            if not result.done():
                deadline = time.monotonic() + 10
                try:
                    self.wait_result(handle.cancel_goal_async(), deadline, "取消请求",
                                     cancellable=False)
                    outcome = self.wait_result(result, deadline, "取消后的最终状态",
                                               cancellable=False)
                    if outcome.status not in terminal:
                        raise RuntimeError(f"Action 状态为 {outcome.status}")
                except (AttributeError, RuntimeError, TimeoutError) as exc:
                    raise RuntimeError("未确认目标终止，请现场核对 Nav2 和底盘状态") from exc
            raise

    def run_point(self, point, start, entry):
        goal = self.action_type.Goal()
        if self.args.execute:
            self.fill_pose(goal.pose, point)
        else:
            self.fill_pose(goal.start, start)
            self.fill_pose(goal.goal, point)
            goal.use_start = True
            goal.planner_id = "GridBased"

        result = self.action_result(goal, self.args.timeout)
        entry["action_status"] = result.status
        if result.status != self.goal_status.STATUS_SUCCEEDED:
            raise RuntimeError(f"Nav2 返回状态 {result.status}")

        if not self.args.execute:
            path = result.result.path.poses
            if not path:
                raise RuntimeError("规划结果没有路径位姿")
            positions = [item.pose.position for item in path]
            entry["path_poses"] = len(positions)
            entry["length_m"] = sum(
                math.hypot(b.x - a.x, b.y - a.y) for a, b in zip(positions, positions[1:])
            )
            return point

        actual = self.pose(time.monotonic() + self.args.ready_timeout)
        entry["actual_pose"] = actual
        entry["xy_error_m"] = math.hypot(*(
            actual["position"][axis] - point["position"][axis] for axis in "xy"
        ))
        delta_yaw = yaw(actual) - yaw(point)
        entry["yaw_error_rad"] = abs(math.atan2(math.sin(delta_yaw), math.cos(delta_yaw)))
        return actual


def select_points(route, names):
    points = route["navigation_points"]
    if names is not None:
        by_name = {point["name"]: point for point in points}
        missing = [name for name in names if name not in by_name]
        if missing:
            raise ValueError(f"找不到以下点位：{', '.join(missing)}")
        points = [by_name[name] for name in names]
    if not points:
        raise ValueError("路线没有巡检点，请先采集点位")
    return points


def result_parent(root, metadata, args):
    parent = root.parent / "routes"
    if args.nav_run is not None:
        nav_run = args.nav_run.resolve()
        info = json.loads((nav_run / "run-info.json").read_text(encoding="utf-8"))
        expected = {
            "mode": "navigation",
            "pcd": metadata["pcd"]["file"],
            "nav2_map": metadata["yaml"]["file"],
            "pcd_sha256": metadata["pcd"]["sha256"],
            "yaml_sha256": metadata["yaml"]["sha256"],
        }
        # 新记录以 run-info.json 所在目录为基准，兼容旧版绝对路径。
        source = info.get("map_source") if isinstance(info, dict) else None
        if (
            not isinstance(source, str) or not source
            or (nav_run / source).resolve() != root
            or any(info.get(key) != value for key, value in expected.items())
        ):
            raise ValueError("--nav-run 的导航记录与点位地图不匹配")
        parent = nav_run / "routes"
    return args.output_dir or parent


def execute_route(navigator, points, summary, summary_path, cycles=1):
    def save_summary():
        atomic_write(summary_path, json.dumps(summary, ensure_ascii=False, indent=2) + "\n")

    summary.update(cycles=cycles, completed_cycles=0)
    save_summary()
    try:
        start = navigator.ready()
        cycle = 0
        while cycles == 0 or cycle < cycles:
            navigator.check_cancelled()
            cycle += 1
            summary.update(cycle=cycle, points=[], cycle_started_at_utc=utc_now().isoformat(timespec="seconds"))
            print(f"开始第 {cycle} 轮（共 {cycles or '无限'} 轮）", flush=True)
            for point in points:
                navigator.check_cancelled()
                name = point["name"]
                entry = {
                    "name": name,
                    "start_pose": {key: start[key] for key in ("position", "orientation")},
                    "goal_pose": {key: point[key] for key in ("position", "orientation")},
                    "state": "running",
                }
                summary["points"].append(entry)
                save_summary()
                started = time.monotonic()
                print(f"处理点位 {name} ...", flush=True)
                try:
                    start = navigator.run_point(point, start, entry)
                    entry["state"] = "succeeded"
                    print(f"点位 {name} 成功", flush=True)
                except (ValueError, RuntimeError, TimeoutError) as exc:
                    entry["state"] = "cancelled" if isinstance(exc, RouteCancelled) else "failed"
                    entry["error"] = str(exc)
                    raise
                finally:
                    entry["elapsed_s"] = round(time.monotonic() - started, 3)
            summary["completed_cycles"] = cycle
            if cycles != 1:
                # 每轮独立落盘，持续巡检时内存及每次写入量只与单轮点数相关。
                snapshot = dict(summary, state="succeeded",
                                finished_at_utc=utc_now().isoformat(timespec="seconds"))
                atomic_write(summary_path.with_name(f"cycle-{cycle:06d}.json"),
                             json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n")
            print(f"第 {cycle} 轮已完成。", flush=True)
        summary["state"] = "succeeded"
        return 0
    except RouteCancelled as exc:
        summary.update(state="cancelled", error=str(exc))
        print(f"路线已取消：{exc}", file=sys.stderr)
        return 130
    except (ValueError, RuntimeError, TimeoutError) as exc:
        summary.update(state="failed", error=str(exc))
        print(f"路线失败：{exc}", file=sys.stderr)
        return 1
    finally:
        summary["finished_at_utc"] = utc_now().isoformat(timespec="seconds")
        save_summary()


def run(root, route, points, args, ros_args):
    metadata = route["map"]
    parent = result_parent(root, metadata, args)
    lock = (
        exclusive_lock(Path(f"/tmp/inspection-navigation-route-{os.getuid()}.lock"),
                       "已有多点导航或采点键盘控制程序运行")
        if args.execute else nullcontext()
    )
    with lock, ros_node("inspection_waypoint_runner", ros_args) as (rclpy, node, buffer):
        navigator = WaypointNavigator(rclpy, node, buffer, args)
        start_time = utc_now()
        output = parent / f"route-{start_time:%Y%m%d-%H%M%SZ}"
        if output.exists():
            output = parent / f"route-{start_time:%Y%m%d-%H%M%S%fZ}"
        output.mkdir(parents=True)
        summary_path = output / "summary.json"
        summary = {
            "mode": "navigation" if args.execute else "planning",
            "state": "running",
            "started_at_utc": start_time.isoformat(timespec="seconds"),
            "route_file": os.path.relpath(args.routes, output),
            "selection": [point["name"] for point in points],
            "map": metadata,
            "points": [],
        }
        print(f"本轮路线结果：{summary_path}", flush=True)
        previous = {}
        try:
            for sig in (signal.SIGINT, signal.SIGTERM):
                previous[sig] = signal.signal(sig, navigator.request_cancel)
            if not args.execute and args.cycles != 1 and points[-1]["name"] != points[0]["name"]:
                # 循环时只需在预检中额外核对一次末点到首点的连接段。
                points = [*points, points[0]]
                summary["check_return_leg"] = True
            return execute_route(navigator, points, summary, summary_path,
                                 args.cycles if args.execute else 1)
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--map-dir", required=True, type=Path, help="配套地图文件所在目录")
    parser.add_argument("--routes", type=Path, default=Path(ROUTES_FILE), help="点位文件，默认使用地图目录下的 routes.yaml")
    parser.add_argument("--pcd", help="与 --yaml 一起指定要核对的点云文件")
    parser.add_argument("--yaml", help="与 --pcd 一起指定要核对的二维地图配置")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--list", action="store_true", help="只校验并列出保存的点位")
    mode.add_argument("--plan-only", action="store_true", help="仅逐段计算路径（默认）")
    mode.add_argument("--execute", action="store_true", help="执行实车导航，发出目标前请确认底盘及操控权限")
    parser.add_argument("--cycles", "--circle", type=int, default=1, help="实车总轮数，0 持续执行；多轮预检包含末点到首点")
    targets = parser.add_mutually_exclusive_group()
    targets.add_argument("--point", dest="points", nargs=1, help="单独执行一个点")
    targets.add_argument("--points", nargs="+", help="按指定名称和顺序执行，省略时使用文件顺序")
    parser.add_argument("--nav-run", type=Path, help="导航启动结果目录，核对地图并将结果归入该轮 routes/")
    parser.add_argument("--output-dir", type=Path, help="路线结果的父目录，默认使用导航结果或地图父目录下的 routes/")
    parser.add_argument("--ready-timeout", type=positive_seconds, default=20.0, help="ROS 就绪和目标接收等待秒数（默认 20）")
    parser.add_argument("--timeout", type=positive_seconds, help="每段 Action 超时秒数（规划默认 30，导航默认 300）")
    parser.add_argument("--tf-max-age", type=positive_seconds, default=2.0, help="TF 最大时龄，单位秒（默认 2）")
    args, ros_args = parse_with_ros(parser)
    if args.cycles < 0:
        parser.error("--cycles 应为非负整数")
    args.timeout = args.timeout or (300.0 if args.execute else 30.0)
    try:
        root = args.map_dir.resolve()
        args.routes = (root / args.routes).resolve()
        if bool(args.pcd) != bool(args.yaml):
            parser.error("--pcd 与 --yaml 须一起使用")
        expected_map = map_metadata(root, args.pcd, args.yaml) if args.pcd else None
        route = load_routes(root, expected_map, path=args.routes)
        points = select_points(route, args.points)
        if args.list:
            for point in points:
                pos = point["position"]
                presets = len(point.get("presets", []))
                print(f"{point['name']}: x={pos['x']:.3f} m，y={pos['y']:.3f} m，"
                      f"yaw={math.degrees(yaw(point)):.1f}°，预置点 {presets} 个")
            return 0
        return run(root, route, points, args, ros_args)
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError, RuntimeError, yaml.YAMLError) as exc:
        print(f"路线失败：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
