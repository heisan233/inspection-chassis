import json
import os
import tempfile
import threading
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock, patch

import cv2
import numpy as np
import zmq
from inspection_control.inspection import Inspection
from inspection_control.server import serve
from inspection_manager.cli import send, server
from inspection_manager.clients.inspection import ControlClient
from inspection_manager.config import load_path
from inspection_manager.core.scheduler import Scheduler
from inspection_manager.core.task_manager import TaskManager
from inspection_manager.processing.storage import Storage
from inspection_vision.config import PipelineConfig
from inspection_vision.zmq_server import RequestProcessor

from common.protocols import ServiceError, request
from common.retention import expired
from common.settings import Settings


@contextmanager
def endpoint(processor):
    stop = threading.Event()
    with zmq.Context() as context, context.socket(zmq.REP) as socket:
        port = socket.bind_to_random_port("tcp://127.0.0.1")
        worker = threading.Thread(target=serve, args=(socket, processor, stop))
        worker.start()
        try:
            yield f"tcp://127.0.0.1:{port}"
        finally:
            stop.set()
            worker.join()


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        with patch.dict("os.environ", {"ROBOT_ID": "robot_001", "SITE_ID": "shenzhen"}):
            self.settings = Settings(data=self.root)
        self.storage = Storage(self.settings)
        self.points = load_path(self.settings)
        self.camera = Mock()
        self.camera.presets = {"1-1": "101"}
        self.camera.capture.return_value = cv2.imencode(".jpg", np.zeros((20, 40, 3), np.uint8))[
            1
        ].tobytes()
        self.motion = Mock()
        self.pipeline = Mock()
        self.pipeline.predict.return_value = {"values": {"1-1-1": "55.4"}, "meters": []}
        cfg = PipelineConfig(
            model_paths={},
            class_paths={},
            device="cpu",
            save_raw_image=False,
            save_detected_image=True,
            save_detected_data=True,
            raw_image_dir=self.root / "raw",
            detected_image_dir=self.root / "vision/detected",
            detected_data_dir=self.root / "vision/data",
        )
        self.vision = RequestProcessor(cfg, self.pipeline)
        self.control = Inspection(self.settings, self.camera, enabled=True)

    def test_disabled_blocks_camera_motion(self):
        locked = Inspection(self.settings, self.camera)
        for payload in ({"action": "hardware_self_test"}, {"preset_point": "x"}):
            self.assertEqual(locked.process(payload)["error"], "disabled")
        self.camera.self_test.assert_not_called()
        self.camera.capture.assert_not_called()

    def test_retry_sends_same_image_not_second_camera_command(self):
        self.control.vision = Mock(
            side_effect=[ServiceError("vision_timeout", "timeout"), {"data": []}]
        )
        reply = self.control.process({"preset_point": "x"})
        self.assertEqual(reply["code"], 0)
        self.assertEqual(
            self.control.vision.call_args_list[0], self.control.vision.call_args_list[1]
        )
        self.assertEqual(
            set(self.control.vision.call_args.args[0]),
            {"action", "image", "preset_point", "task_id", "request_id"},
        )
        self.camera.capture.assert_called_once()

    def test_full_route_over_zmq(self):
        with endpoint(self.vision) as vision, endpoint(self.control) as control:
            self.settings.app["vision_endpoint"] = vision
            self.settings.app["control_endpoint"] = control
            self.camera.self_test.return_value = (0, 0, 1)
            notify = Mock()
            runner = Scheduler(
                self.settings, self.motion, ControlClient(self.settings), self.storage, notify
            )
            self.storage.begin("test", None, 1)
            runner.run("test", self.points, 1, Mock())
            self.storage.finish("COMPLETED", "")
            summary = json.loads((self.storage.folder / "summary.json").read_text())
            self.assertEqual(len(summary["records"]), 5)
            self.assertEqual(self.motion.navigate.call_count, 5)
            self.assertEqual(self.pipeline.predict.call_count, 5)
            self.assertEqual(notify.call_count, 5)
            self.camera.self_test.assert_called_once()
            for item in summary["records"]:
                reply = json.loads((self.storage.folder / item["file"]).read_text())["response"]
                self.assertEqual(reply["request_id"], item["request_id"])
                self.assertEqual(reply["data"][0]["value"], 55.4)
                for kind in ("detected", "data"):
                    self.assertTrue((self.root / "vision" / reply["artifacts"][kind]).is_file())

    def test_health_and_inspect_with_rotation_and_empty_readings(self):
        with endpoint(self.vision) as vision:
            self.settings.app["vision_endpoint"] = vision
            reply = self.control.process({"action": "health"})
            self.assertEqual(reply["code"], 0)
            self.assertEqual(reply["presets"], ["1-1"])
            self.assertTrue(reply["camera_enabled"])
            self.camera.self_test.assert_not_called()
            self.camera.capture.assert_not_called()
            self.pipeline.predict.return_value = {"values": {}}
            reply = self.control.process({"action": "inspect", "preset_point": "1-1"})
            self.assertEqual((reply["code"], reply["data"]), (0, []))
            self.assertEqual(self.pipeline.predict.call_args.args[0].shape, (40, 20, 3))

    def test_bad_request_and_device(self):
        for payload in (
            None,
            {},
            {"action": "unknown"},
            {"preset_point": "x", "unknown_field": "unexpected"},
            {"preset_point": "x", "task_id": "../bad"},
        ):
            self.assertEqual(self.control.process(payload)["code"], 1)
        self.camera.capture.assert_not_called()
        self.camera.capture.return_value = b"not an image"
        self.assertEqual(self.control.process({"preset_point": "x"})["error"], "camera")

    def test_upstream_failure_is_not_empty_success(self):
        upstream = Mock()
        upstream.process.return_value = {"code": 1, "data": [], "message": "gpu failed"}
        with endpoint(upstream) as vision:
            self.settings.app["vision_endpoint"] = vision
            self.assertEqual(
                self.control.process({"preset_point": "x"})["error"], "vision_upstream"
            )
            upstream.process.return_value = {"code": 0, "data": [{}]}
            self.assertEqual(
                self.control.process({"preset_point": "x"})["error"], "vision_protocol"
            )
        with self.assertRaises(ServiceError) as caught:
            request(vision, {}, 30)
        self.assertEqual(caught.exception.kind, "timeout")

    def test_restart_never_resumes(self):
        self.assertEqual(list(expired(self.settings)), [])
        self.storage.begin("broken", None, 1)
        with self.assertRaises(RuntimeError):
            list(expired(self.settings))
        Storage(self.settings)
        self.assertEqual(
            json.loads((self.storage.folder / "summary.json").read_text())["state"], "INTERRUPTED"
        )

    def test_debug_requires_idle_and_blocks_new_jobs(self):
        manager = TaskManager(Mock(), self.points, threading.Event(), enabled=True)
        manager.command("start")
        for action in ("start", "pause", "stop"):
            if action != "start":
                manager.command(action)
            with self.assertRaises(ValueError):
                manager.command("prepare-debug")
        self.assertTrue(manager.command("status")["enabled"])

        idle = TaskManager(Mock(), self.points, threading.Event(), enabled=True)
        self.assertEqual(idle.command("prepare-debug"), {"accepted": "prepare-debug"})
        with self.assertRaises(ValueError):
            idle.command("start")
        self.assertIsNone(idle.command("status")["active"])

    def test_cli_exclusive_and_cancel(self):
        self.assertEqual(len(self.points), 5)
        runner = Scheduler(self.settings, self.motion, Mock(), self.storage, Mock())
        manager = TaskManager(runner, self.points, threading.Event())
        path = str(self.root / "manager.sock")
        with server(manager, path) as listener:
            client = threading.Thread(target=listener.serve_forever)
            worker = threading.Thread(target=manager.work)
            client.start()

            def call(action, **args):
                return send(dict(action=action, **args), path)

            try:
                self.assertEqual(call("status")["state"], "IDLE")
                self.assertIn("error", call("start"))
                manager.enabled = True
                self.assertIn("error", call("start", point="missing"))
                self.assertIn("accepted", call("start", point="point2"))
                self.assertIn("error", call("start"))
                call("pause")
                worker.start()
                self.wait_for(lambda: call("status")["state"] == "PAUSED")
                call("stop")
                self.wait_for(lambda: call("status")["last"].get("state") == "CANCELLED")
                self.motion.home.assert_not_called()
            finally:
                manager.close()
                listener.shutdown()
                client.join()
                if worker.ident:
                    worker.join(2)

    def wait_for(self, condition):
        deadline = time.monotonic() + 3
        while not condition():
            if time.monotonic() > deadline:
                self.fail("任务状态超时")
            time.sleep(0.01)

    def test_retention_preserves_unrelated_and_recent(self):
        folder = self.root / "vision/detected/20261201"
        folder.mkdir(parents=True)
        old = folder / "123_detected.jpg"
        recent = folder / "124_detected.jpg"
        other = folder / "photo.jpg"
        for path in (old, recent, other):
            path.touch()
        for path in (old, other):
            os.utime(path, (0, 0))
        self.assertEqual(list(expired(self.settings)), [old])
        self.assertTrue(old.exists())

    def test_failed_navigation_skips_all_pictures(self):
        self.motion.navigate.return_value = False
        runner = Scheduler(self.settings, self.motion, Mock(), self.storage, Mock())
        self.storage.begin("failed", None, 1)
        with self.assertRaises(RuntimeError):
            runner.run("failed", self.points, 1, Mock())
        runner.control.inspect.assert_not_called()

    def test_notifications_do_not_interrupt_or_change_results(self):
        control = Mock()
        control.inspect.return_value = {"code": 0, "data": [{"position": "1-1-1", "value": 55}]}
        runner = Scheduler(
            self.settings, self.motion, control, self.storage, Mock(side_effect=TimeoutError)
        )
        self.storage.begin("offline", None, 1)
        with self.assertLogs("inspection_manager.core.scheduler", level="ERROR"):
            runner.run("offline", [self.points[1]], 1, Mock())
        self.assertEqual(self.motion.speak.call_count, 2)
        self.assertEqual(self.storage.records[0]["readings"][0]["status"], "正常")
        self.assertEqual(self.storage.records[1]["readings"][0]["status"], "异常")
