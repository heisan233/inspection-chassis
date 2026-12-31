"""ROG 本地回归，使用临时地图和模拟宿主机，不依赖 ROS、Docker 或任何设备。"""

import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import yaml

from inspection_manager import cli
from inspection_manager.cli import send, server
from inspection_manager.core.planning import NavigationPlanner, PlanRequest, check_summary
from inspection_manager.core.state_machine import State
from inspection_manager.core.task_manager import TaskManager
from services.navigation.scripts.functions import record_waypoint
from services.navigation.scripts.functions.record_waypoint import map_metadata


def make_map(maps):
    (maps / "moving.pcd").write_bytes(b"fixture")
    (maps / "moving.pgm").write_bytes(b"P5\n1 1\n255\n\xff")
    (maps / "moving.yaml").write_text("image: moving.pgm\n")
    cloud = map_metadata(maps, "moving.pcd", "moving.yaml")
    points = [
        dict(name=f"point{i}", position=dict(x=i, y=0, z=0),
             orientation = dict(x=0, y=0, z=0, w=1), presets=[])
        for i in range(1, 5)
    ]
    route = maps / "routes.yaml"
    route.write_text(yaml.safe_dump(dict(map=cloud, navigation_points=points)))
    return route


class FakeHost:
    def __init__(self):
        self.calls = []
        self.ready = dict(nav2_active=True, tf_fresh=True, confidence=0.96)
        self.started = threading.Event()
        self.waiting = False
        self.fail_at = None

    def command(self, action, task_id, **data):
        self.calls.append(action)
        if action == self.fail_at:
            return dict(task_id=task_id, error="模拟故障 " + action)
        if action == "start":
            assert data["mode"] == "planning"
            self.start = data
            self.started.set()
            return dict(task_id=task_id, state="starting")
        if action == "status":
            if self.waiting:
                return dict(task_id=task_id, state="starting")
            return dict(task_id=task_id, state="ready", **(self.start | self.ready))
        if action == "plan-only":
            assert set(data) == {"routes_sha256", "points"}
            assert data["routes_sha256"] == self.start["routes_sha256"]
            names = data["points"]
            segments = [
                dict(name=name, state="succeeded", action_status=4, path_poses=16, length_m=1.25)
                for name in names
            ]
            return dict(
                task_id = task_id, state="succeeded",
                summary = dict(mode="planning", state="succeeded", selection=names,
                             cycles=1, completed_cycles=1,
                             map = self.start["map"], points=segments),
            )
        if action == "release":
            return dict(task_id=task_id, state="released")
        raise AssertionError(f"不允许的接口 {action}")

    def request(self, data):
        return self.command(**data)


class PlanningTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.run = "jetson-test-20261224-034158Z"
        self.maps = self.root / self.run / "mapping" / "maps"
        self.maps.mkdir(parents=True)
        self.route = make_map(self.maps)
        self.host = FakeHost()
        self.planner = NavigationPlanner(self.root, self.host.request)
        self.cancel = threading.Event()
        self.step = Mock()
        self.selection = PlanRequest.parse(self.run, None)

    def plan(self):
        return self.planner.run("probe", self.selection, self.cancel, self.step)

    def test_correct_map_through_manager_and_mock_host_sockets(self):
        scheduler = Mock()
        previous = [SimpleNamespace(name="old")]
        host_pipe = self.root / "host.sock"
        manager_pipe = self.root / "manager.sock"
        self.planner.request = lambda payload: send(payload, path=host_pipe)
        manager = TaskManager(scheduler, previous, self.cancel, planner=self.planner)
        with server(self.host, host_pipe) as host, server(manager, manager_pipe) as local:
            threads = [threading.Thread(target=fn) for fn in
                       (host.serve_forever, local.serve_forever, manager.work)]
            for t in threads:
                t.start()
            try:
                def call(action, **kw):
                    return send(dict(action=action, **kw), manager_pipe)

                self.assertIn("error", call("start"))
                reply = call("plan-only", run=self.run)
                self.assertIn("accepted", reply)
                until = time.monotonic() + 4
                while call("status")["active"] and time.monotonic() < until:
                    time.sleep(0.01)
                last = call("status")["last"]
                self.assertEqual(last["task_id"], reply["accepted"])
                self.assertEqual(last["state"], "COMPLETED")
                self.assertEqual(last["points"], ["point1", "point2", "point3", "point4"])
                self.assertEqual(last["lengths_m"], [1.25] * 4)
                self.assertEqual(self.host.calls, ["start", "status", "plan-only", "release"])
                self.assertFalse(call("status")["enabled"])
                self.assertIn("error", call("start"))
                self.assertEqual(scheduler.mock_calls, [])
            finally:
                manager.close()
                local.shutdown()
                host.shutdown()
                for t in threads:
                    t.join(3)
                    self.assertFalse(t.is_alive())

    def test_unconfigured_and_motion_authorization(self):
        manager = TaskManager(Mock(), [], self.cancel)
        with self.assertRaises(ValueError):
            manager.command("plan-only", run=self.run)
        with self.assertRaises(ValueError):
            manager.command("start")

    def test_debug_blocks_new_plans(self):
        manager = TaskManager(Mock(), [], self.cancel, enabled=True, planner=self.planner)
        manager.command("prepare-debug")
        with self.assertRaises(ValueError):
            manager.command("plan-only", run=self.run)
        self.assertFalse(self.host.calls)

    def test_exclusive_and_cancel(self):
        runner = Mock()
        self.host.waiting = True
        manager = TaskManager(runner, [SimpleNamespace(name="old")], self.cancel,
                              enabled = True, planner=self.planner)
        manager.command("plan-only", run=self.run)
        worker = threading.Thread(target=manager.work)
        worker.start()
        try:
            self.assertTrue(self.host.started.wait(2))
            self.assertEqual(manager.command("status")["state"], State.LOCALIZING)
            for action in ("start", "prepare-debug", "pause", "resume", "plan-only"):
                with self.assertRaises(ValueError):
                    manager.command(action, **({"run": self.run} if action == "plan-only" else {}))
            manager.command("stop")
            deadline = time.monotonic() + 2
            while manager.command("status")["active"] and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertIsNone(manager.command("status")["active"])
        finally:
            manager.close()
            worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertEqual(manager.last["state"], State.CANCELLED)
        self.assertNotIn("plan-only", self.host.calls)
        self.assertEqual(self.host.calls[-1], "release")
        self.assertEqual(runner.mock_calls, [])

    def test_legacy_start_still_uses_scheduler_and_storage(self):
        runner = Mock()
        old = SimpleNamespace(name="old")
        manager = TaskManager(runner, [old], self.cancel, enabled=True, planner=self.planner)
        task = manager.command("start", point="old", cycles=2)["accepted"]
        worker = threading.Thread(target=manager.work)
        worker.start()
        try:
            until = time.monotonic() + 2
            while manager.command("status")["active"] and time.monotonic() < until:
                time.sleep(0.01)
            self.assertEqual(manager.last["state"], State.COMPLETED)
            runner.run.assert_called_once_with(task, [old], 2, manager.step)
            runner.storage.begin.assert_called_once_with(task, "old", 2)
            runner.storage.finish.assert_called_once_with(State.COMPLETED, "")
            self.assertFalse(self.host.calls)
        finally:
            manager.close()
            worker.join(2)

    def test_missing_map(self):
        req = PlanRequest.parse("missing", None)
        with self.assertRaises(FileNotFoundError):
            self.planner.run("probe", req, self.cancel, self.step)
        self.assertFalse(self.host.calls)

    def test_mismatched_map(self):
        for name in ("moving.pcd", "moving.pgm", "moving.yaml"):
            with self.subTest(name=name):
                p = self.maps / name
                before = p.read_bytes()
                p.write_bytes(before + b"\n")
                with self.assertRaises(ValueError):
                    self.plan()
                p.write_bytes(before)
        self.assertFalse(self.host.calls)

    def test_no_legacy_fallback_and_no_duplicate_or_traversal(self):
        for run, points in (("../bad", None), ("/tmp/x", None), (self.run, ["p", "p"]),
                           (self.run, ["--execute"]), (self.run, []), (self.run, ["a/b"])):
            with self.assertRaises(ValueError):
                PlanRequest.parse(run, points)
        with self.assertRaises(ValueError):
            self.planner.run("task", PlanRequest.parse(self.run, ["old"]), self.cancel, self.step)
        self.route.write_text("navigation_points: []\n")
        with self.assertRaises(ValueError):
            self.plan()
        self.assertFalse(self.host.calls)

    def test_runner_summary_contract(self):
        """实际执行路线循环并读取落盘结果，模拟 Nav2 给出的路径。"""
        with patch.dict(sys.modules, {"record_waypoint": record_waypoint}):
            from services.navigation.scripts.functions import run_waypoints as routes

        route = yaml.safe_load(self.route.read_text())
        names = ["point4", "point1"]
        points = routes.select_points(route, names)
        navigator = Mock()
        navigator.ready.return_value = points[0]

        def plan_segment(point, start, entry):
            entry.update(action_status=4, path_poses=3, length_m=0.75)
            return point

        navigator.run_point.side_effect = plan_segment
        summary = dict(mode="planning", selection=names, map=route["map"])
        output = self.root / "summary.json"
        with patch("builtins.print"):
            self.assertEqual(routes.execute_route(navigator, points, summary, output), 0)
        self.assertEqual(
            check_summary(json.loads(output.read_text()), route["map"], names), [0.75, 0.75]
        )

    def test_stale_task_response(self):
        def delayed(payload):
            reply = self.host.request(payload)
            if payload["action"] == "start":
                reply["task_id"] = "previous-task"
            return reply

        self.planner.request = delayed
        with self.assertRaisesRegex(RuntimeError, "任务不匹配"):
            self.plan()
        self.assertEqual(self.host.calls, ["start", "release"])

    def test_pending_plan_and_timeout(self):
        def pending(payload):
            if payload["action"] == "plan-only":
                return dict(task_id=payload["task_id"], state="planning")
            return self.host.request(payload)

        self.planner.request = pending
        self.planner.plan_timeout = 0.01
        with self.assertRaisesRegex(TimeoutError, "succeeded"):
            self.plan()
        self.assertEqual(self.host.calls[-1], "release")

    def test_map_patrol_cli_aliases(self):
        for flag in ("--circle", "--cycles"):
            self.assertEqual(cli.parse_request([
                "patrol", "--run", self.run, "--point", "point1", flag, "0"]),
                dict(action="patrol", run=self.run, point="point1", cycles=0))
        self.assertEqual(cli.parse_request(["patrol", "--run", self.run])["cycles"], 1)
        with patch("sys.stderr"):
            for invalid in (["--point", "point1", "--points", "point2"], ["--cir", "0"]):
                with self.assertRaises(SystemExit):
                    cli.parse_request(["patrol", "--run", self.run, *invalid])

    def test_map_manager_preserves_colleague_single_point_entry(self):
        manager = TaskManager(Mock(), [], self.cancel, enabled=True,
                              planner=self.planner, route_only=True)
        for fields in (dict(cycles=-1), dict(cycles=True), dict(point="p", points=["q"])):
            with self.assertRaises(ValueError):
                manager.command("patrol", run=self.run, **fields)
        manager.command("start", run=self.run, point="point2", cycles=0)
        self.assertEqual(manager.job[1].selection.points, ("point2",))
        self.assertEqual(manager.job[1].cycles, 0)
        manager.close()

    def test_cli_plan_request(self):
        args = ["inspection", "plan-only", "--run", self.run, "--points", "point3", "point1"]
        with (
            patch.object(sys, "argv", args),
            patch.object(cli, "send", return_value={"accepted": "test"}) as client,
            patch("builtins.print"),
        ):
            self.assertEqual(cli.main(), 0)
        client.assert_called_once_with(dict(
            action="plan-only", run=self.run, points=["point3", "point1"]
        ))

    def test_selected_order(self):
        pick = PlanRequest.parse(self.run, ["point4", "point1"])
        report = self.planner.run("test", pick, self.cancel, self.step)
        self.assertEqual(report["points"], ["point4", "point1"])

    def test_bad_registration_and_map_rejected(self):
        for problem in (dict(map={}), dict(routes_sha256="stale"), dict(confidence=.79),
                        dict(confidence=float("nan")), dict(tf_fresh=False), dict(nav2_active=False)):
            with self.subTest(problem=problem):
                self.host.calls.clear()
                self.host.ready = problem
                with self.assertRaises(RuntimeError):
                    self.plan()
                self.assertEqual(self.host.calls, ["start", "status", "release"])

    def test_timeout_or_lost_ack_releases_own_task(self):
        self.planner.ready_timeout = 0.01
        self.host.waiting = True
        with self.assertRaises(TimeoutError):
            self.plan()
        self.assertEqual(self.host.calls, ["start", "release"])
        self.host.calls.clear()
        self.host.fail_at = "start"
        with self.assertRaisesRegex(RuntimeError, "start"):
            self.plan()
        self.assertEqual(self.host.calls, ["start", "release"])

    def test_abort_planning_and_failed_shutdown(self):
        for action in ("plan-only", "release"):
            self.host.calls.clear()
            self.host.fail_at = action
            with self.assertRaisesRegex(RuntimeError, action):
                self.plan()
            self.assertEqual(self.host.calls[-1], "release")

    def test_reject_motion_report_mixed_point_or_incomplete_paths(self):
        def alter(payload):
            r = self.host.request(payload)
            if payload["action"] == "plan-only":
                mutate(r["summary"])
            return r

        self.planner.request = alter
        for mutate in (lambda r: r.update(mode="navigation"), lambda r: r["points"].pop(),
                       lambda r: r["points"][0].update(name="point2"),
                       lambda r: r["points"][0].update(path_poses=0),
                       lambda r: r["points"][0].update(length_m=float('nan'))):
            with self.assertRaises(RuntimeError):
                self.plan()
            self.assertEqual(self.host.calls[-1], "release")

if __name__ == "__main__":
    unittest.main()
