#!/usr/bin/env python3
"""Replay MID360s data to verify offline mapping, localization and planning."""

import argparse
import json
import math
import os
import re
import runpy
import signal
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import rclpy
import yaml
from action_msgs.msg import GoalStatus
from ament_index_python.packages import get_package_prefix
from lifecycle_msgs.srv import GetState
from nav2_msgs.action import ComputePathToPose
from nav2_msgs.srv import GetCostmap
from nav_msgs.msg import OccupancyGrid, Odometry
from rclpy.action import ActionClient
from rclpy.duration import Duration
from rclpy.qos import DurabilityPolicy, QoSProfile, qos_profile_sensor_data
from rclpy.time import Time
from sensor_msgs.msg import PointCloud2
from std_srvs.srv import Trigger
from tf2_ros import Buffer, TransformException, TransformListener


DEFAULT_OCCUPIED_RADIUS = 1
NAV2 = (
    "map_server", "planner_server", "controller_server",
    "behavior_server", "bt_navigator", "waypoint_follower",
)
ROS = ["ros2", "launch"]


@contextmanager
def running(label, command, output_dir, *, graceful_launch=False):
    with (output_dir / f"{label}.log").open("w") as log:
        print(f"{label}: starting", flush=True)
        process = subprocess.Popen(
            command, stdout=log, stderr=subprocess.STDOUT, start_new_session=True
        )
        try:
            yield process
        finally:
            for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGKILL):
                if process.poll() is not None:
                    break
                # 先让 ros2 launch 按依赖顺序关闭节点，超时后再终止整个进程组。
                if graceful_launch and sig == signal.SIGINT:
                    process.send_signal(sig)
                else:
                    os.killpg(process.pid, sig)
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    pass


def wait_for(node, condition, seconds, description, *keep_running):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return
        for process in keep_running:
            if process.poll() is not None:
                raise RuntimeError(f"{description}: required process exited ({process.returncode})")
        rclpy.spin_once(node, timeout_sec=0.08)
    raise TimeoutError(f"Timed out waiting for {description} ({seconds}s)")


def track_odometry(node):
    observations = {"odometry": 0, "registered_clouds": 0}

    def odometry(message):
        point = message.pose.pose.position
        xyz = (point.x, point.y, point.z)
        if all(math.isfinite(value) for value in xyz):
            observations.setdefault("first_position_m", xyz)
            observations["last_position_m"] = xyz
            observations["odometry"] += 1

    def cloud(_message):
        observations["registered_clouds"] += 1

    node.create_subscription(Odometry, "/odom_lio", odometry, qos_profile_sensor_data)
    node.create_subscription(PointCloud2, "/cloud_registered_odom", cloud,
                             qos_profile_sensor_data, raw=True)
    return observations


def driver_subscriptions_ready(node):
    return all(
        any(endpoint.node_name == "laserMapping"
            or endpoint.node_name == "fastlio_mapping"
            or "mapping" in endpoint.node_name.lower()
            for endpoint in node.get_subscriptions_info_by_topic(topic))
        for topic in ("/livox/lidar", "/livox/imu")
    )


def play_bag(label, bag, rate, output_dir):
    return running(
        label, ["ros2", "bag", "play", str(bag), "--clock", "40", "--rate", str(rate)],
        output_dir,
    )


def bag_playback_timeout(bag, rate):
    metadata = yaml.safe_load((bag / "metadata.yaml").read_text())
    duration_ns = metadata["rosbag2_bagfile_information"]["duration"]["nanoseconds"]
    if not isinstance(duration_ns, int) or duration_ns < 0:
        raise ValueError("bag metadata must give a non-negative duration in nanoseconds")
    return max(60, duration_ns / 1e9) / rate + 35


def call(node, client, request, seconds, description, *keep_running):
    future = client.call_async(request)
    wait_for(node, future.done, seconds, description, *keep_running)
    return future.result()


def mapping(node, evidence, bag, output_dir, rate, playback_timeout, occupied_radius):
    map_prefix = output_dir / "maps" / "stationary"
    map_prefix.parent.mkdir(exist_ok=True)
    pcd = map_prefix.with_suffix(".pcd")
    observations = track_odometry(node)
    evidence["mapping_messages"] = observations
    saver = node.create_client(Trigger, "/map_save")
    with running("mapping", ROS + [
        "fast_lio", "mapping.launch.py", "config_file:=mid360s.yaml",
        "rviz:=false", "use_sim_time:=true",
        f"ros_log_dir:={output_dir / 'ros-mapping'}", f"map_file_path:={pcd}",
    ], output_dir) as launch:
        wait_for(
            node, lambda: saver.service_is_ready() and driver_subscriptions_ready(node),
            45, "FAST-LIO with both sensor subscriptions", launch,
        )
        with play_bag("mapping-playback", bag, rate, output_dir) as player:
            wait_for(node, lambda: player.poll() is not None, playback_timeout,
                     "the complete mapping playback", launch)
            if player.returncode:
                raise RuntimeError(f"Mapping playback exited with {player.returncode}")
        if min(observations["odometry"], observations["registered_clouds"]) < 10:
            raise RuntimeError(f"Insufficient FAST-LIO output: {observations}")
        evidence["mapping_displacement_m"] = math.dist(
            observations["first_position_m"], observations["last_position_m"]
        )
        result = call(node, saver, Trigger.Request(), 35, "FAST-LIO map save", launch)
        evidence["map_save_response"] = result.message
        if not result.success or not pcd.is_file() or pcd.stat().st_size == 0:
            raise RuntimeError(f"Could not save point cloud: {result.message}")
        print(f"FAST-LIO output: {observations}, PCD: {pcd.stat().st_size} bytes", flush=True)

    converter_path = (
        Path(get_package_prefix("navigation")) / "lib/navigation/pointcloud_to_nav2_map.py"
    )
    converter = runpy.run_path(str(converter_path))
    xyz = converter["load_point_cloud_xyz"](pcd)
    evidence["pcd_points"] = len(xyz)
    evidence["pcd_size_bytes"] = pcd.stat().st_size
    evidence["pcd_z_percentiles_m"] = np.percentile(xyz[:, 2], [5, 25, 50, 75, 95]).tolist()
    lower, upper = -1.2, -0.08
    image, metadata = converter["build_occupancy_image"](
        xyz, resolution=0.05, z_min=lower, z_max=upper, padding=1.0,
        occupied_radius=occupied_radius,
    )
    converter["write_nav2_map"](map_prefix, image, metadata)
    evidence["nav2_map"] = {
        "height_px": int(image.shape[0]), "width_px": int(image.shape[1]),
        "resolution_m_per_px": 0.05, "z_slice_m": [lower, upper],
        "occupied_radius_px": occupied_radius,
        "occupied_pixels": int(np.count_nonzero(image == 0)),
    }
    if not evidence["nav2_map"]["occupied_pixels"]:
        raise RuntimeError("Map projection contains no occupied pixels")
    print(f"Map output: {evidence['nav2_map']}", flush=True)


def localization_status(buffer):
    try:
        transform = buffer.lookup_transform("map", "base_link", Time())
    except TransformException:
        return None
    value = transform.transform.translation
    if not all(math.isfinite(component) for component in (value.x, value.y, value.z)):
        return None
    stamp = transform.header.stamp
    if stamp.sec == 0 and stamp.nanosec == 0:
        return None
    return [value.x, value.y, value.z]


def nav2_status(node, launch, localization, player, evidence):
    occupancy = {}

    def map_message(message):
        occupancy.update(
            width_px=message.info.width,
            height_px=message.info.height,
            resolution_m_per_px=message.info.resolution,
            occupied_cells=message.data.count(100),
            frame=message.header.frame_id,
        )

    node.create_subscription(
        OccupancyGrid, "/map", map_message,
        QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL),
    )
    clients = {name: node.create_client(GetState, f"/{name}/get_state") for name in NAV2}
    states = evidence.setdefault("nav2_lifecycle", {})
    evidence["nav2_received_map"] = occupancy
    pending = {}
    next_request = {name: 0.0 for name in NAV2}
    deadline = time.monotonic() + 110
    while time.monotonic() < deadline:
        for process in (launch, localization):
            if process.poll() is not None:
                raise RuntimeError(f"Nav2 startup dependency exited ({process.returncode})")
        if player.poll() not in (None, 0):
            raise RuntimeError(f"Localization playback exited ({player.returncode})")
        for name, client in clients.items():
            future = pending.get(name)
            if future is not None and future.done():
                states[name] = future.result().current_state.label
                del pending[name]
                next_request[name] = time.monotonic() + 0.5
            if (name not in pending and time.monotonic() >= next_request[name]
                    and client.service_is_ready()):
                pending[name] = client.call_async(GetState.Request())
        if len(states) == len(NAV2) and set(states.values()) == {"active"}:
            if occupancy.get("occupied_cells", 0):
                return
        rclpy.spin_once(node, timeout_sec=0.15)
    raise TimeoutError(f"Nav2 state after 110s: {states}; occupancy: {occupancy}")


def offline_path(node, buffer, nav, launch, evidence):
    planner = ActionClient(node, ComputePathToPose, "/compute_path_to_pose")
    costmap = node.create_client(GetCostmap, "/global_costmap/get_costmap")
    wait_for(node, lambda: planner.server_is_ready() and costmap.service_is_ready(),
             20, "the planner and global costmap", nav, launch)
    current = localization_status(buffer)
    if current is None:
        raise RuntimeError("Path test requires a current base pose")
    grid = call(node, costmap, GetCostmap.Request(), 12,
                "the inflated global costmap", nav, launch).map
    meta = grid.metadata
    tests = evidence.setdefault("path_tests", [])
    candidates = []
    for distance in (0.8, 1.3):
        for angle in np.arange(8) * math.pi / 4:
            x = float(current[0] + distance * math.cos(angle))
            y = float(current[1] + distance * math.sin(angle))
            gx = math.floor((x - meta.origin.position.x) / meta.resolution)
            gy = math.floor((y - meta.origin.position.y) / meta.resolution)
            if 0 <= gx < meta.size_x and 0 <= gy < meta.size_y:
                cost = int(grid.data[gy * meta.size_x + gx])
                if cost < 200:
                    candidates.append((cost, distance, x, y))

    for cost, _distance, x, y in sorted(candidates)[:4]:
        query = ComputePathToPose.Goal()
        query.goal.header.frame_id = "map"
        query.goal.pose.position.x = x
        query.goal.pose.position.y = y
        query.goal.pose.orientation.w = 1.0
        query.planner_id = "GridBased"
        response = planner.send_goal_async(query)
        wait_for(node, response.done, 12, "planner request acceptance", nav, launch)
        handle = response.result()
        if not handle.accepted:
            tests.append({"query_xy_m": [x, y], "accepted": False})
            continue
        future = handle.get_result_async()
        wait_for(node, future.done, 20, "a planning-only result", nav, launch)
        result = future.result()
        poses = [pose.pose.position for pose in result.result.path.poses]
        length = sum(math.hypot(b.x - a.x, b.y - a.y) for a, b in zip(poses, poses[1:]))
        tests.append({"query_xy_m": [x, y], "cell_cost": cost, "status": result.status,
                      "path_poses": len(poses), "length_m": length})
        if result.status == GoalStatus.STATUS_SUCCEEDED and length > 0:
            evidence["planning_only_success"] = True
            print(f"Planning-only path: {tests[-1]}", flush=True)
            return
    evidence["planning_only_success"] = False
    print(f"No planning-only path: {tests}", flush=True)


def localization(node, evidence, bag, output_dir, rate, playback_timeout, nav2_map,
                 *, pcd=None, on_ready=None):
    buffer = Buffer(cache_time=Duration(seconds=30), node=node)
    listener = TransformListener(buffer, node)
    evidence["nav2_map_yaml"] = str(nav2_map)
    evidence["localization_messages"] = track_odometry(node)
    localization_log = output_dir / "localization.log"
    pcd = pcd or output_dir / "maps" / "stationary.pcd"
    with running("localization", ROS + [
        "navigation", "localization_nav.launch.py", "robot_name:=mid360s_robot",
        "fastlio_config_file:=mid360s.yaml", "fastlio_rviz:=false", "use_sim_time:=true",
        f"open3d_map:={pcd}", f"ros_log_dir:={output_dir / 'ros-localization'}",
    ], output_dir, graceful_launch=on_ready is not None) as launch:
        wait_for(node, lambda: driver_subscriptions_ready(node)
                 and bool(node.get_publishers_info_by_topic("/odom2map")),
                 70, "localization process and sensor subscriptions", launch)
        with play_bag("localization-playback", bag, rate, output_dir) as player:
            def aligned():
                if not localization_log.exists():
                    return False
                status = re.findall(r"ICP initialization succeeded[^\n]+", localization_log.read_text())
                pose = localization_status(buffer)
                if status:
                    evidence["open3d_registration"] = status[-1].strip()
                if pose is not None:
                    evidence["map_to_base_link_m"] = pose
                return bool(status) and pose is not None

            wait_for(node, aligned, 110, "Open3D ICP and live map-to-base TF", launch, player)
            print(evidence["open3d_registration"], flush=True)
            with running("nav2", ROS + [
                "navigation", "nav2_bringup.launch.py", "robot_name:=mid360s_robot",
                "nav_to_pose_bt:=wait_first", "use_sim_time:=true",
                f"nav2_map:={nav2_map}", f"ros_log_dir:={output_dir / 'ros-nav2'}",
            ], output_dir, graceful_launch=on_ready is not None) as nav:
                nav2_status(node, nav, launch, player, evidence)
                print(f"Nav2: {evidence['nav2_lifecycle']}", flush=True)
                if on_ready is not None:
                    # 联调由 manager 指定路线。请求结束后由宿主机释放容器。
                    listener.unregister()
                    return on_ready()
                offline_path(node, buffer, nav, launch, evidence)
                wait_for(node, lambda: player.poll() is not None, playback_timeout,
                         "the complete localization playback", nav, launch)
                if player.returncode:
                    raise RuntimeError(f"Localization playback exited with {player.returncode}")
    listener.unregister()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("step", choices=("mapping", "localization"))
    parser.add_argument("--rate", type=float, required=True)
    parser.add_argument("--bag", type=Path, default=Path("/field/bag"),
                        help="ROS bag directory (default: %(default)s)")
    parser.add_argument("--output-dir", type=Path, default=Path("/field"),
                        help="Directory for the maps, summaries and logs (default: %(default)s)")
    parser.add_argument(
        "--occupied-radius", type=int,
        help=f"Extra obstacle expansion in 2D map cells for mapping "
             f"(default: {DEFAULT_OCCUPIED_RADIUS}; 0 disables extra expansion)",
    )
    parser.add_argument(
        "--nav2-map", type=Path,
        help="2D map YAML for localization and planning (default: maps/stationary.yaml in the output directory)",
    )
    args = parser.parse_args()
    if not math.isfinite(args.rate) or args.rate <= 0:
        parser.error("--rate must be a positive finite number")
    if args.occupied_radius is not None:
        if args.step != "mapping":
            parser.error("--occupied-radius is only available with mapping")
        if args.occupied_radius < 0:
            parser.error("--occupied-radius must be a non-negative integer")
    output_dir = args.output_dir.resolve()
    nav2_map = (args.nav2_map or output_dir / "maps" / "stationary.yaml").resolve()
    if args.step == "mapping" and args.nav2_map is not None:
        parser.error("--nav2-map is only available with localization")
    if args.step == "localization":
        pcd = output_dir / "maps" / "stationary.pcd"
        if not pcd.is_file():
            parser.error(f"Open3D point-cloud map does not exist: {pcd}")
        if not nav2_map.is_file():
            parser.error(f"Nav2 map YAML does not exist: {nav2_map}")
    bag = args.bag.resolve()
    try:
        playback_timeout = bag_playback_timeout(bag, args.rate)
    except (OSError, yaml.YAMLError, KeyError, TypeError, ValueError) as exc:
        parser.error(f"Cannot read bag metadata in {bag}: {exc}")
    output_dir.mkdir(parents=True, exist_ok=True)
    evidence = {"bag": str(bag), "playback_rate": args.rate, "success": False}
    rclpy.init()
    node = rclpy.create_node(f"stationary_{args.step}_probe")
    try:
        if args.step == "mapping":
            occupied_radius = (
                DEFAULT_OCCUPIED_RADIUS if args.occupied_radius is None else args.occupied_radius
            )
            mapping(node, evidence, bag, output_dir, args.rate, playback_timeout, occupied_radius)
        else:
            localization(node, evidence, bag, output_dir, args.rate, playback_timeout, nav2_map)
            if not evidence["planning_only_success"]:
                evidence["error"] = "Nav2 did not return a path; see nav2.log"
                return 1
        evidence["success"] = True
        return 0
    except Exception as exc:
        evidence["error"] = str(exc)
        raise
    finally:
        (output_dir / f"{args.step}-summary.json").write_text(json.dumps(evidence, indent=2) + "\n")
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
