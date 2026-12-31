"""核对所选地图、预规划路段，并在巡检期间维持导航实例。"""

import math
from contextlib import contextmanager
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from services.navigation.scripts.functions.record_waypoint import (
    ROUTES_FILE,
    file_digest,
    load_routes,
    map_file,
    map_metadata,
    validate_name,
)

from .state_machine import Cancelled, State


@dataclass(frozen=True)
class PlanRequest:
    run: str
    points: tuple[str, ...]

    @classmethod
    def parse(cls, run, points):
        if not isinstance(run, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}", run):
            raise ValueError("请指定建图轮次目录名，不能包含路径")
        if points is None:
            return cls(run, ())
        if not isinstance(points, list) or not points:
            raise ValueError("点位列表无效")
        for name in points:
            validate_name(name)
            if name.startswith("-"):
                raise ValueError("点位名不能以连字符开头")
        if len(points) != len(set(points)):
            raise ValueError("不能重复指定点位")
        return cls(run, tuple(points))


def checked_route(root, request):
    metadata, digest, selected, _ = read_route(root, request)
    return metadata, digest, selected


def read_route(root, request):
    # 点位与地图必须来自同一轮建图，不能回退到旧场地配置。
    root = root.resolve(strict=True)
    maps = (root / request.run / "mapping" / "maps").resolve(strict=True)
    if maps != root / request.run / "mapping" / "maps" or not maps.is_dir():
        raise ValueError("地图目录超出结果根目录")
    route_file = map_file(maps, ROUTES_FILE)
    digest = file_digest(route_file)
    metadata = map_metadata(maps, "moving.pcd", "moving.yaml")
    route = load_routes(maps, metadata, path=route_file)
    if file_digest(route_file) != digest:
        raise ValueError("采点文件在校验期间发生变化")
    names = [p["name"] for p in route["navigation_points"]]
    if not names or any(p not in names for p in request.points):
        raise ValueError("所选地图无点位或找不到指定点位")
    selected = list(request.points) or names
    if any(name.startswith("-") for name in selected):
        raise ValueError("点位名不能以连字符开头")
    return metadata, digest, selected, route


def check_ready(ready, metadata, digest):
    if ready.get("map") != metadata or ready.get("routes_sha256") != digest:
        raise RuntimeError("导航服务加载的地图或点位与所选版本不符")
    confidence = ready.get("confidence")
    if ready.get("nav2_active") is not True or ready.get("tf_fresh") is not True:
        raise RuntimeError("Nav2 尚未激活或 TF 已过期")
    if type(confidence) not in (float, int) or not 0.80 <= confidence <= 1.0:
        raise RuntimeError("定位信心无效或低于 0.80")
    return confidence


def check_summary(summary, metadata, names):
    """核对 run_waypoints.py 单轮纯规划的 summary.json。"""
    if (
        not isinstance(summary, dict)
        or summary.get("mode") != "planning"
        or summary.get("state") != "succeeded"
        or summary.get("map") != metadata
        or summary.get("selection") != names
        or summary.get("cycles") != 1
        or summary.get("completed_cycles") != 1
    ):
        raise RuntimeError("纯规划结果与所选地图或路线不符")
    segments = summary.get("points")
    if not isinstance(segments, list) or len(segments) != len(names):
        raise RuntimeError("规划结果缺少路段")
    lengths = []
    for name, segment in zip(names, segments):
        if (
            not isinstance(segment, dict)
            or segment.get("name") != name
            or segment.get("state") != "succeeded"
            or segment.get("action_status") != 4
        ):
            raise RuntimeError(f"{name} 规划失败或点位顺序不符")
        length = segment.get("length_m")
        poses = segment.get("path_poses")
        if (
            type(poses) is not int or poses < 1
            or type(length) not in (int, float) or not math.isfinite(length) or length < 0
        ):
            raise RuntimeError(f"{name} 路径无效")
        lengths.append(length)
    return lengths


class NavigationPlanner:
    """宿主机接口按 task_id 独占本轮实例。每次请求只返回确认或快照。"""

    def __init__(self, root, request, ready_timeout=180, plan_timeout=30):
        self.root = Path(root)
        self.request = request
        self.ready_timeout = ready_timeout
        self.plan_timeout = plan_timeout

    def _call(self, task, action, **fields):
        reply = self.request(dict(action=action, task_id=task, **fields))
        if not isinstance(reply, dict) or reply.get("task_id") != task:
            raise RuntimeError("导航服务应答与当前任务不匹配")
        if reply.get("error") or reply.get("state") == "failed":
            raise RuntimeError(reply.get("error") or "导航服务失败")
        return reply

    def _wait(self, task, cancel, action, pending, target, seconds, **fields):
        deadline = time.monotonic() + seconds
        while True:
            if cancel.is_set():
                raise Cancelled()
            if time.monotonic() >= deadline:
                raise TimeoutError(f"等待导航服务 {target} 超时")
            reply = self._call(task, action, **fields)
            if cancel.is_set():
                raise Cancelled()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"等待导航服务 {target} 超时")
            if reply.get("state") == target:
                return reply
            if reply.get("state") != pending:
                raise RuntimeError(f"导航服务状态异常：{reply.get('state')}")
            cancel.wait(min(0.2, remaining))
            action, fields = "status", {}

    @contextmanager
    def session(self, task, selection, cancel, step, *, retain=False, expected=None):
        step(State.SELF_CHECK, f"核对地图与点位 {selection.run}")
        metadata, digest, names = checked_route(self.root, selection)
        if expected is not None and expected != (metadata, digest, names):
            raise RuntimeError("巡检点位已改变，请重新选择")
        step(State.LOCALIZING, f"等待定位与 Nav2 {selection.run}")
        try:
            ready = self._wait(
                task, cancel, "start", "starting", "ready", self.ready_timeout,
                mode="planning", run=selection.run, map=metadata, routes_sha256=digest,
            )
            confidence = check_ready(ready, metadata, digest)
            report = dict(run=selection.run, points=names, confidence=confidence)
            if not retain:
                step(State.PLANNING, f"纯规划 {selection.run}，共 {len(names)} 个点")
                result = self._wait(
                    task, cancel, "plan-only", "planning", "succeeded",
                    len(names) * self.plan_timeout, points=names, routes_sha256=digest,
                )
                report["lengths_m"] = check_summary(result.get("summary"), metadata, names)
                if result.get("output"):
                    report["output"] = result["output"]
                yield report
                return
            # 同一容器继续为巡检提供定位和 Nav2，宿主机仍无权直接发送目标。
            if checked_route(self.root, selection) != (metadata, digest, names):
                raise RuntimeError("启动期间地图或预置点已更改")
            if cancel.is_set():
                raise Cancelled()
            reply = self._call(task, "retain")
            if reply.get("state") != "retained":
                raise RuntimeError("无法保留已就绪的导航实例")
            if reply.get("output"):
                report["output"] = reply["output"]
            with self.heartbeat(task, cancel):
                yield report
        finally:
            # 即使启动回执丢失也按任务号释放，宿主机只允许清理本任务创建的实例。
            self._wait(task, threading.Event(), "release", "releasing", "released", 45)

    @contextmanager
    def heartbeat(self, task, cancel):
        finished = threading.Event()
        errors = []

        def monitor():
            while not finished.wait(1):
                try:
                    if self._call(task, "status").get("state") != "retained":
                        raise RuntimeError("导航实例已释放")
                except Exception as exc:
                    errors.append(exc)
                    cancel.set()
                    return

        worker = threading.Thread(target=monitor, name="navigation-lease")
        worker.start()
        try:
            yield
        finally:
            finished.set()
            worker.join()
            if errors:
                raise RuntimeError(f"导航服务失联，已中止任务：{errors[0]}") from errors[0]

    def run(self, task, selection, cancel, step):
        with self.session(task, selection, cancel, step) as report:
            return report
