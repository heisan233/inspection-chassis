#!/usr/bin/env python3
"""在导航容器内检查定位、等待本任务的点名，只运行单轮路径计算。"""

import json
from pathlib import Path
import subprocess
import sys
import time

import rclpy
from std_msgs.msg import Float32
from std_srvs.srv import Trigger

from record_waypoint import atomic_write, current_pose, ros_node


OUTPUT = Path("/results") if sys.argv[1:] == ["--replay"] else Path("/plan-output")
MAPS = Path("/maps")
REPLAY = Path("/recording")


def serve(node, buffer, simulated):
    # 用实际的定位消息和新鲜 TF 判定就绪，不依据容器是否存活。
    fitness = None
    stamp = 0.0

    def receive(msg):
        nonlocal fitness, stamp
        fitness, stamp = msg.data, time.monotonic()

    node.create_subscription(Float32, "/localization_3d_confidence", receive, 1)
    client = node.create_client(Trigger, "/lifecycle_manager_navigation/is_active")
    pending = None
    request = OUTPUT / "selection.json"
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        rclpy.spin_once(node, timeout_sec=0.1)
        if fitness is None or time.monotonic() - stamp > 5 or not 0.80 <= fitness <= 1.0:
            continue
        try:
            pose = current_pose(node, buffer, 2.0)
        except ValueError:
            continue
        if pending is None and client.service_is_ready():
            pending = client.call_async(Trigger.Request())
        if pending is None or not pending.done():
            continue
        if not pending.result().success:
            pending = None
            continue
        data = dict(nav2_active=True, tf_fresh=True, confidence=fitness, pose=pose)
        atomic_write(OUTPUT / "ready.json", json.dumps(data))
        print(f"定位及 Nav2 已就绪：{data}", flush=True)
        break
    else:
        raise TimeoutError("没有收到有效定位、TF 或 Nav2 激活确认")

    deadline = time.monotonic() + 15
    while not request.exists():
        if time.monotonic() > deadline:
            raise TimeoutError("未收到点位选择")
        rclpy.spin_once(node, timeout_sec=0.1)
    names = json.loads(request.read_text())
    if names == {"action": "retain"} and not simulated:
        return None
    if not isinstance(names, list) or not names or any(
        not isinstance(name, str) or not name or name.startswith("-") for name in names
    ):
        raise ValueError("无效点名")
    command = [
        sys.executable, "/plan-tools/run_waypoints.py", "--plan-only",
        "--map-dir", str(MAPS), "--output-dir", str(OUTPUT / "routes"), "--points", *names,
    ]
    if simulated:
        command += ["--ros-args", "-p", "use_sim_time:=true"]
    subprocess.run(command, check=True)
    summaries = list((OUTPUT / "routes").glob("route-*/summary.json"))
    if len(summaries) != 1:
        raise ValueError("本轮必须产生唯一的路线报告")
    return summaries[0].read_text()


def main():
    simulated = len(sys.argv) == 2 and sys.argv[1] == "--replay"
    args = ["--ros-args", "-p", "use_sim_time:=true"] if simulated else []
    with ros_node("inspection_plan_probe", args) as (_, node, buffer):
        if not simulated:
            return serve(node, buffer, False)
        from offline_test import localization

        evidence = {}

        def after_ready():
            atomic_write(OUTPUT / "localization-summary.json", json.dumps(evidence, indent=2))
            return serve(node, buffer, True)

        try:
            return localization(
                node, evidence, REPLAY, OUTPUT, 0.5, 180, MAPS / "moving.yaml",
                pcd=MAPS / "moving.pcd", on_ready=after_ready,
            )
        finally:
            atomic_write(OUTPUT / "localization-summary.json", json.dumps(evidence, indent=2))


if __name__ == "__main__":
    try:
        # 报告就绪后宿主机会立即回收容器，必须先让 ROS 完成退出。
        summary = main()
        if summary is not None:
            atomic_write(OUTPUT / "planned.json", summary)
    except Exception as error:
        atomic_write(OUTPUT / "failure.json", json.dumps({"error": str(error)}))
        raise
