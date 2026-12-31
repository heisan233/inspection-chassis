import fcntl
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from inspection_manager.core.planning import PlanRequest, checked_route
from test_manager_planning import make_map

from services.navigation.host import docker_session
from services.navigation.host.plan_server import PlanHost
from services.navigation.scripts.functions.record_waypoint import atomic_write


class PlanHostTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        errors = patch("services.navigation.host.plan_server.logging.exception")
        errors.start()
        self.addCleanup(errors.stop)
        self.root = Path(tmp.name)
        self.run = "rog-offline"
        self.maps = self.root / self.run / "mapping" / "maps"
        self.maps.mkdir(parents=True)
        make_map(self.maps)
        self.request = PlanRequest.parse(self.run, None)
        self.meta, self.digest, self.names = checked_route(self.root, self.request)
        self.task = "a" * 32
        self.start = dict(mode="planning", run=self.run, map=self.meta, routes_sha256=self.digest)
        self.session = Mock()
        self.host = PlanHost(self.root, self.open_session)
        self.addCleanup(self.host.close)

    def open_session(self, task, run, output):
        self.output = output
        self.data = output / "data"
        return self.session

    def command(self, action, **data):
        return self.host.command(action, self.task, **data)

    def wait(self, state):
        until = time.monotonic() + 3
        while time.monotonic() < until:
            reply = self.command("status")
            if reply.get("state") == state:
                return reply
            time.sleep(0.01)
        self.fail(reply)

    def ready(self):
        atomic_write(self.data / "ready.json", json.dumps(
            dict(nav2_active=True, tf_fresh=True, confidence=0.97)
        ))

    def test_release_status_until_cleanup_finished(self):
        closing = threading.Event()
        done = threading.Event()

        def slow_close():
            closing.set()
            done.wait(3)

        self.session.open.side_effect = self.ready
        self.session.close.side_effect = slow_close
        self.command("start", **self.start)
        self.wait("ready")
        try:
            self.assertEqual(self.command("release")["state"], "releasing")
            self.assertTrue(closing.wait(1))
            self.assertEqual(self.command("status")["state"], "releasing")
            self.assertIn("error", self.host.command("start", "b"*32, **self.start))
        finally:
            done.set()
        self.wait("released")
        self.assertEqual(self.command("release")["state"], "released")
        self.session.close.assert_called_once()

    def test_live_session_stays_owned_until_release(self):
        self.assertIn("error", self.command("retain"))
        self.host.allow_retain = True
        self.session.open.side_effect = self.ready
        self.command("start", **self.start)
        self.wait("ready")
        self.assertIn("error", self.command("retain"))
        names = self.names[:2]
        self.command("plan-only", points=names, routes_sha256=self.digest)
        atomic_write(self.data / "planned.json", json.dumps(dict(
            mode="planning", state="succeeded", selection=names, cycles=1, completed_cycles=1,
            map=self.meta, points=[
                dict(name=x, state="succeeded", action_status=4, path_poses=2, length_m=0.5)
                for x in names
            ],
        )))
        self.wait("succeeded")
        self.assertEqual(self.command("retain")["state"], "retained")
        self.assertIn("error", self.command("retain"))
        self.assertIn("error", self.host.command("start", "b"*32, **self.start))
        self.session.close.assert_not_called()
        self.session.container_alive.side_effect = RuntimeError("导航实例已退出")
        self.wait("failed")
        self.session.close.assert_called_once()

    def test_deployment_probe_never_takes_ownership(self):
        self.host.allow_retain = True
        self.assertEqual(self.command("probe"), dict(
            task_id=self.task, state="idle", allow_retain=True,
            mode_root=str(docker_session.inspection_mode_root()), results_root=str(self.root)))
        self.assertFalse(self.session.mock_calls)
        self.command("start", **self.start)
        contact = self.host.job.last_contact
        self.assertEqual(self.command("probe")["state"], "busy")
        self.assertEqual(self.host.job.last_contact, contact)
        self.assertFalse(self.host.job.release.is_set())

    def test_wrong_map_fails_before_docker(self):
        self.start["map"] = {}
        self.command("start", **self.start)
        self.wait("failed")
        self.session.open.assert_not_called()
        self.assertEqual(self.command("release")["state"], "released")

    def test_only_supported_requests(self):
        for changes in (dict(mode="navigation"), dict(run="../outside"), dict(command="exec")):
            self.assertIn("error", self.command("start", **(self.start | changes)))
        self.assertIn("error", self.command("execute"))
        self.assertIn("error", self.command("plan-only", points=["p"], routes_sha256=self.digest))
        self.assertFalse(self.session.mock_calls)

    def test_route_changed_while_waiting(self):
        self.session.open.side_effect = self.ready
        self.command("start", **self.start)
        self.wait("ready")
        route = self.maps / "routes.yaml"
        route.write_text(route.read_text() + "\n# newer\n")
        self.command("plan-only", points=self.names, routes_sha256=self.digest)
        self.wait("failed")
        self.session.close.assert_called_once()
        self.assertFalse((self.data / "selection.json").exists())

    def test_foreign_release_and_cancel(self):
        self.session.open.side_effect = self.ready
        self.command("start", **self.start)
        self.wait("ready")
        self.host.command("release", "b" * 32)
        self.assertEqual(self.command("status")["state"], "ready")
        self.command("release")
        self.wait("released")
        self.session.close.assert_called_once()

    def test_orphan_lease_releases(self):
        self.command("start", **self.start)
        self.host.job.last_contact = time.monotonic() - 20
        self.host.job.worker.join(2)
        self.assertFalse(self.host.job.worker.is_alive())
        self.session.close.assert_called_once()
        self.assertEqual(self.host.job.snapshot["state"], "failed")

    def test_unconfirmed_release_blocks_next_start(self):
        self.session.open.side_effect = self.ready
        self.session.close.side_effect = RuntimeError("无法确认退出")
        self.command("start", **self.start)
        self.wait("ready")
        self.command("release")
        self.host.job.worker.join(2)
        self.assertTrue(self.command("status")["cleanup_failed"])
        self.assertIn("error", self.host.command("start", "b" * 32, **self.start))

    def test_live_bridge_respects_mode_across_switches(self):
        mode = self.root / "mode"
        mode.mkdir()
        marker = mode / "debug"
        marker.touch()
        with patch.dict(os.environ, INSPECTION_MODE_ROOT=str(mode)), patch.object(docker_session, "command") as cmd:
            session = docker_session.DockerSession(self.task, self.root, self.root, "image", None)
            try:
                with self.assertRaisesRegex(RuntimeError, "调试模式"):
                    session.open()
                cmd.assert_not_called()
            finally:
                session.close()

            fd = os.open(mode, os.O_RDONLY | os.O_DIRECTORY)
            self.addCleanup(os.close, fd)
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            marker.unlink()
            try:
                with self.assertRaisesRegex(RuntimeError, "切换工作模式"):
                    session.open()
                cmd.assert_not_called()
            finally:
                session.close()
            fcntl.flock(fd, fcntl.LOCK_UN)
            try:
                session._lock_inspection_mode()
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            finally:
                session.close()
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def test_label_and_cid_both_required(self):
        session = docker_session.DockerSession(self.task, self.root, self.root, "image", self.root)
        session.cidfile.write_text("c" * 64)
        with patch.object(docker_session, "command", side_effect=["c" * 64, ""]) as cmd:
            with self.assertRaises(RuntimeError):
                session.close()
            self.assertTrue(all(call.args[0][1] == "ps" for call in cmd.call_args_list))

    def test_missing_cid_is_not_an_instruction_to_stop_by_name(self):
        session = docker_session.DockerSession(self.task, self.root, self.root, "image", self.root)
        with patch.object(docker_session, "command") as cmd:
            session.close()
            cmd.assert_not_called()

    def test_only_bound_recording_and_arm64_are_used(self):
        session = docker_session.DockerSession(self.task, self.root, self.root, "image", self.root)
        with patch.object(docker_session, "command") as run:
            session.replay()
        args = run.call_args.args[0]
        self.assertEqual(args[args.index("--network") + 1], "none")
        self.assertEqual(args[args.index("--platform") + 1], "linux/arm64")
        self.assertNotIn("--privileged", args)
        self.assertFalse(any("docker.sock" in value or "/dev/" in value for value in args))
        for mount in args:
            if "target=/maps," in mount or "target=/recording," in mount:
                self.assertTrue(mount.endswith(",readonly"))


if __name__ == "__main__":
    unittest.main()
