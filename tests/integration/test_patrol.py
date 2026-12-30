import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import threading
import unittest
from uuid import uuid4
from unittest.mock import Mock, patch

import yaml
from test_manager_planning import FakeHost, make_map

from common.protocols import ServiceError
from inspection_manager.core.planning import NavigationPlanner, PlanRequest
from inspection_manager.core.patrol import PatrolRequest
from inspection_manager.core.scheduler import Scheduler
from inspection_manager.core.state_machine import State, Cancelled
from inspection_manager.core.task_manager import TaskManager
from inspection_manager.processing.storage import Storage


class PresetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.run = "jetson-test-20261224-034158Z"
        self.maps = self.root / self.run / "mapping" / "maps"
        self.maps.mkdir(parents=True)
        self.path = make_map(self.maps)
        self.route = yaml.safe_load(self.path.read_text())
        for idx, name, height in [(1, "sz1-1", .005), (1, "sz1-2", -.895), (3, "sz3-1", -.765)]:
            self.route["navigation_points"][idx]["presets"].append(
                {"name": name, "lift_height": height})
        self.save()
        self.settings = SimpleNamespace(
            site_dir=self.root, hardware=dict(lift=dict(home=.005, top=-.995, travel=-.005)),
            app=dict(min_free_mb=0, navigation_timeout_s=15), data=self.root, robot="mock", site="test")
        (self.root / "thresholds.yaml").write_text("presets: {}")
        self.storage = Storage(self.settings)
        self.motion = Mock()
        self.control = Mock()
        self.control.ready.return_value = dict(camera_enabled=True, presets=[
            preset["name"] for point in self.route["navigation_points"] for preset in point["presets"]
        ])
        self.control.inspect.return_value = dict(code=0, data=[], artifacts=dict(detected="image.png"))
        self.notify = Mock()
        self.scheduler = Scheduler(self.settings, self.motion, self.control, self.storage, self.notify)
        self.cancel = threading.Event()
        self.host = FakeHost()
        self.retained = False

        def command(payload):
            if payload["action"] == "retain":
                self.retained = True
                self.host.calls.append("retain")
                return dict(state="retained", task_id=payload["task_id"])
            if payload["action"] == "status" and self.retained:
                return dict(state="retained", task_id=payload["task_id"])
            return self.host.request(payload)
        self.planner = NavigationPlanner(self.root, command)
        self.manager = TaskManager(self.scheduler, [], self.cancel, planner=self.planner,
                                   stationary=True, route_only=True)

    def save(self):
        self.path.write_text(yaml.safe_dump(self.route))

    def execute(self, stationary=True, points=None):
        job = PatrolRequest(PlanRequest.parse(self.run, points), stationary)
        self.storage.begin(uuid4().hex, None, 1)
        report = {}
        job.execute(self.manager, self.storage.folder.name, report)
        self.storage.finish(State.COMPLETED, "")
        return json.loads((self.storage.folder / "summary.json").read_text())

    def test_permissions_and_map_are_required(self):
        for op in ("start", "patrol"):
            with self.assertRaises(ValueError):
                self.manager.command(op, **({"run":self.run} if op == "patrol" else {}))
        with self.assertRaises(ValueError):
            self.manager.command("check-presets")
        with self.assertRaises(ValueError):
            TaskManager(self.scheduler, [], self.cancel, enabled=True, planner=self.planner,
                        stationary=True).command("check-presets", run=self.run)
        self.assertFalse(self.host.calls or self.motion.mock_calls)

    def test_static_end_to_end_and_empty_vision(self):
        self.assertTrue(self.manager.command("check-presets", run=self.run)["accepted"])
        worker = threading.Thread(target=self.manager.work)
        worker.start()
        try:
            with self.manager.lock:
                self.assertTrue(self.manager.lock.wait_for(lambda: not self.manager.job, 5))
        finally:
            self.manager.close()
            worker.join(3)
        self.assertEqual(self.manager.last["state"], State.COMPLETED, self.manager.last)
        self.assertEqual(self.host.calls, ["start","status","plan-only","retain","release"])
        self.motion.navigate.assert_not_called()
        self.motion.speak.assert_not_called()
        self.notify.assert_not_called()
        self.assertEqual([call.args[2].name for call in self.control.inspect.call_args_list],
                         ["sz1-1", "sz1-2", "sz3-1"])
        self.assertEqual(self.motion.move.call_args_list[-1].args[0], -.005)
        self.assertEqual(self.manager.last["preset_count"], 3)
        images = [p for p in self.storage.records if "preset" in p]
        self.assertTrue(all(p["recognition"] == "未识别" and p["artifacts"] for p in images))
        self.assertEqual(len(images), 3)
        self.assertEqual(len([p for p in self.storage.records if p.get("arrival") == "stationary_test"]), 4)

    def test_map_patrol_uses_selected_order_and_one_session(self):
        report = self.execute(False, ["point4", "point1", "point2"])
        self.assertEqual([call.args[0].name for call in self.motion.navigate.call_args_list],
                         ["point4","point1","point2"])
        self.assertEqual(self.motion.check_arrival.call_count, 3)
        self.assertEqual(report["route"]["points"], ["point4","point1","point2"])
        self.assertEqual(self.host.calls.count("start"), 1)
        self.assertEqual(self.host.calls[-1], "release")

    def test_hardware_out_of_range_before_planning(self):
        self.route["navigation_points"][1]["presets"][0]["lift_height"] = -1.2
        self.save()
        with self.assertRaises(ValueError):
            self.execute()
        self.assertFalse(self.host.calls or self.motion.mock_calls)

    def test_retention_denied_never_touches_hardware(self):
        self.planner.request = self.host.request
        with self.assertRaises(AssertionError):
            self.execute()
        self.assertFalse(self.motion.mock_calls)
        self.assertEqual(self.host.calls[-1], "release")

    def test_missing_ptz_presets_prevent_any_hardware_actions(self):
        self.control.ready.return_value["presets"] = []
        with self.assertRaisesRegex(ValueError, "相机缺少预置点"):
            self.execute(False)
        self.motion.home.assert_not_called()
        self.motion.navigate.assert_not_called()
        self.control.self_test.assert_not_called()
        self.assertEqual(self.host.calls[-1], "release")

    def test_no_camera_authorization_stops_before_homing(self):
        self.control.ready.return_value = dict(code=0)
        with self.assertRaisesRegex(RuntimeError, "未授权拍摄"):
            self.execute()
        self.motion.preflight.assert_not_called()

    def test_lift_drift_before_photo(self):
        self.motion.check_height.side_effect = RuntimeError("高度未确认")
        with self.assertRaisesRegex(RuntimeError, "高度未确认"):
            self.execute()
        self.control.inspect.assert_not_called()
        self.assertEqual(self.host.calls[-1], "release")

    def test_arrival_error_stops_before_camera(self):
        self.motion.check_arrival.side_effect = RuntimeError("偏差超限")
        with self.assertRaisesRegex(RuntimeError, "偏差"):
            self.execute(False, ["point2", "point4"])
        self.control.inspect.assert_not_called()
        self.assertEqual(self.motion.navigate.call_count, 1)
        self.assertEqual(self.host.calls[-1], "release")

    def test_camera_timeout_is_not_an_empty_reading(self):
        self.control.inspect.side_effect = ServiceError("vision_timeout", "超时", raw_image="images/capture.jpg")
        with self.assertRaises(ServiceError):
            self.execute()
        self.assertEqual(self.storage.records[-1]["error"], "vision_timeout")
        self.assertEqual(self.storage.records[-1]["raw_image"], "images/capture.jpg")
        self.assertEqual(self.control.inspect.call_count, 1)
        self.assertEqual(self.host.calls[-1], "release")

    def test_pause_then_resume_retries_current_point(self):
        self.motion.navigate.side_effect = [False,True]
        self.motion.pause_event.is_set.return_value = True
        self.execute(False, ["point2"])
        self.assertEqual(self.motion.navigate.call_count, 2)
        self.assertEqual(self.control.inspect.call_count, 2)

    def test_power_loss_preserves_checkpoint_without_resuming(self):
        self.storage.begin(uuid4().hex, None, 1)
        self.storage.metadata = dict(mode="stationary", run=self.run)
        self.storage.record(dict(point="point2", preset="test", recognition="未识别"))
        Storage(self.settings)
        saved = json.loads((self.storage.folder / "summary.json").read_text())
        self.assertEqual(saved["state"], "INTERRUPTED")
        self.assertEqual(saved["records"], self.storage.records)
        self.assertEqual(saved["route"], self.storage.metadata)
        self.assertFalse(self.storage.marker.exists())

    def test_no_pause_while_localizing_or_planning(self):
        self.manager.command("check-presets", run=self.run)
        for state in (State.LOCALIZING, State.PLANNING):
            self.manager.step(state)
            with self.assertRaisesRegex(ValueError, "预检结束"):
                self.manager.command("pause")
        self.manager.command("stop")
        self.assertTrue(self.cancel.is_set())

    def test_stop_does_not_advance(self):
        self.motion.navigate.side_effect = Cancelled()
        with self.assertRaises(Cancelled):
            self.execute(False)
        self.assertEqual(self.motion.navigate.call_count, 1)
        self.assertEqual(self.host.calls[-1], "release")

    def test_host_lost_on_camera_step_cancels(self):
        seen = threading.Event()
        def active(payload):
            if payload["action"] == "status":
                seen.set()
                raise ConnectionError("失联")
            return self.host.request(payload)
        self.planner.request = active
        with self.assertRaisesRegex(RuntimeError, "失联"):
            with self.planner.heartbeat("t", self.cancel):
                self.assertTrue(seen.wait(3))
                self.assertTrue(self.cancel.wait(1))

    def test_failed_plan_never_starts_inspection(self):
        self.host.fail_at = "plan-only"
        with self.assertRaisesRegex(RuntimeError,"plan-only"):
            self.execute()
        self.assertFalse(self.control.mock_calls or self.motion.mock_calls)
        self.assertEqual(self.host.calls[-1], "release")

    def test_camera_and_pose_typos_rejected(self):
        item = self.route["navigation_points"][1]
        for wrong in ({"orientation": dict(x=0, y=0, z=0, w=0)},
                      {"presets": [dict(name="cam", lift_height=-.05, wrong="bad")]},
                      {"presets": [dict(name="cam", lift_height=-.05)] * 2}):
            with self.subTest(wrong=wrong):
                old = item.copy()
                item.update(wrong)
                self.save()
                with self.assertRaises(ValueError):
                    self.execute()
                item.update(old)
        self.assertFalse(self.motion.mock_calls or self.host.calls)

    def test_nonempty_data_does_not_trigger_test_alerts(self):
        self.control.inspect.return_value = dict(code=0, data=[dict(position="1", value=55.4)])
        with patch("inspection_manager.core.scheduler.filter_and_check_data",
                   return_value=[dict(position="1", value=55.4)]):
            self.execute()
        self.notify.assert_not_called()
        self.motion.speak.assert_not_called()
        self.motion.navigate.assert_not_called()

    def test_change_during_session_blocks_all_action(self):
        original = self.planner.request

        def change(payload):
            reply = original(payload)
            if payload["action"] == "plan-only":
                self.path.write_text(self.path.read_text() + "\n# updated\n")
            return reply
        self.planner.request = change
        with self.assertRaisesRegex(RuntimeError, "更改"):
            self.execute(False)
        self.assertFalse(self.motion.mock_calls)
        self.assertEqual(self.host.calls[-1], "release")
