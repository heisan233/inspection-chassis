#!/usr/bin/env python3
"""宿主机按任务号启动、监测和回收导航容器，仅提供规划与资源管理接口。"""

import argparse
import json
import logging
import os
from pathlib import Path
import re
import signal
import threading
import time

from inspection_manager.cli import server
from inspection_manager.core.planning import (
    PlanRequest, checked_route, check_ready, check_summary,
)
from services.navigation.scripts.functions.record_waypoint import atomic_write
from .docker_session import DockerSession, inspection_mode_root


class Job:
    def __init__(self, task, fields, root, create_session):
        self.task = task
        self.root = root
        self.selection = PlanRequest.parse(fields["run"], None)
        self.metadata = fields["map"]
        self.digest = fields["routes_sha256"]
        self.create_session = create_session
        self.release = threading.Event()
        self.lock = threading.Lock()
        self.snapshot = {"state": "starting"}
        self.names = None
        self.retained = threading.Event()
        self.last_contact = time.monotonic()
        self.worker = threading.Thread(target=self.work, name=f"plan-{task[:8]}")

    def update(self, state, **fields):
        with self.lock:
            self.snapshot = dict(state=state, **fields)

    def inspect(self, action, fields):
        with self.lock:
            self.last_contact = time.monotonic()
            if action == "release":
                self.release.set()
            elif self.release.is_set() and action != "status":
                raise ValueError("任务正在释放")
            elif action == "retain":
                if self.snapshot["state"] != "ready":
                    raise ValueError("请等待定位就绪后再申请使用导航实例")
                self.retained.set()
                self.snapshot = dict(state="retained", output=self.snapshot["output"])
            elif action == "plan-only":
                if self.snapshot["state"] != "ready" or fields["routes_sha256"] != self.digest:
                    raise ValueError("任务未就绪或点位版本不一致")
                if not fields["points"]:
                    raise ValueError("纯规划需要明确指定经过核对的点位")
                self.names = PlanRequest.parse(self.selection.run, fields["points"]).points
                self.snapshot = dict(state="planning")
            elif action != "status":
                raise ValueError("重复启动任务")
            return self.snapshot.copy()

    def verify(self, selection):
        metadata, digest, names = checked_route(self.root, selection)
        if metadata != self.metadata or digest != self.digest:
            raise ValueError("宿主机所选地图或点位版本不匹配")
        return names

    def wait_file(self, session, path):
        next_check = time.monotonic()
        while not self.release.is_set():
            if time.monotonic() - self.last_contact > 15:
                raise TimeoutError("manager 已断开，释放任务")
            failure = path.parent / "failure.json"
            if failure.exists():
                raise RuntimeError(json.loads(failure.read_text())["error"])
            if path.exists():
                return json.loads(path.read_text())
            if time.monotonic() >= next_check:
                try:
                    session.running()
                except RuntimeError:
                    # 容器可能在上次文件检查与 docker ps 之间已完成写入并退出。
                    if failure.exists() or path.exists():
                        continue
                    raise
                next_check = time.monotonic() + 2
            self.release.wait(0.1)
        return None

    def work(self):
        session = None
        error = None
        try:
            self.verify(self.selection)
            if self.release.is_set():
                return
            run = self.root / self.selection.run
            parent = run / "navigation"
            if parent.resolve() != parent:
                raise ValueError("导航输出目录不能使用符号链接")
            output = parent / f"plan-{time.strftime('%Y%m%d-%H%M%SZ', time.gmtime())}-{self.task}"
            data = output / "data"
            data.mkdir(mode=0o700, parents=True)
            session = self.create_session(self.task, run, output)
            session.open()
            ready = self.wait_file(session, data / "ready.json")
            if ready is None:
                return
            self.verify(self.selection)
            ready.update(map=self.metadata, routes_sha256=self.digest)
            check_ready(ready, self.metadata, self.digest)
            self.update("ready", output=output.name, **ready)
            while not self.release.wait(0.05):
                if self.names or self.retained.is_set():
                    break
                if time.monotonic() - self.last_contact > 15:
                    raise TimeoutError("manager 未选择点位")
            if self.release.is_set():
                return
            if self.retained.is_set():
                # 实车由 manager 逐个发送目标。通知探针退出，不调用路径规划脚本。
                atomic_write(data / "selection.json", json.dumps({"action": "retain"}))
            else:
                chosen = PlanRequest(self.selection.run, self.names)
                names = self.verify(chosen)
                atomic_write(data / "selection.json", json.dumps(names))
                summary = self.wait_file(session, data / "planned.json")
                if summary is None:
                    return
                check_summary(summary, self.metadata, names)
                self.verify(chosen)
                self.update("succeeded", summary=summary, output=output.name)
            while not self.release.wait(0.25):
                if time.monotonic() - self.last_contact > 15:
                    raise TimeoutError("manager 心跳超时")
                if self.retained.is_set():
                    session.container_alive()
                    self.release.wait(1)
        except (ValueError, FileNotFoundError) as exc:
            logging.warning("预检 %s 被拒绝：%s", self.task, exc)
            error = str(exc)
        except Exception as exc:
            logging.exception("预检 %s 失败", self.task)
            error = str(exc)
        finally:
            try:
                if session:
                    session.close()
            except Exception as exc:
                logging.exception("预检 %s 清理失败", self.task)
                self.update("failed", error=f"未确认释放：{exc}", cleanup_failed=True)
            else:
                if error:
                    self.update("failed", error=error)
                else:
                    self.update("released")


class PlanHost:
    # 仅允许下列操作，禁止传入命令、镜像、容器名及宿主机路径。
    fields = {
        "start": {"mode", "run", "map", "routes_sha256"},
        "status": set(),
        "probe": set(),
        "retain": set(),
        "plan-only": {"points", "routes_sha256"},
        "release": set(),
    }

    def __init__(self, root, create_session, *, allow_retain=False):
        self.allow_retain = allow_retain
        self.root = Path(root).resolve(strict=True)
        self.create_session = create_session
        self.job = None

    def command(self, action, task_id, **fields):
        if not isinstance(task_id, str) or not re.fullmatch("[0-9a-f]{32}", task_id):
            raise ValueError("无效任务号")
        try:
            if not isinstance(action, str) or set(fields) != self.fields.get(action):
                raise ValueError("操作或参数无效")
            if action == "retain" and not self.allow_retain:
                raise ValueError("预检服务未开放巡检占用")
            job = self.job
            if action == "probe":
                busy = bool(job and (job.worker.is_alive() or job.snapshot.get("cleanup_failed")))
                return dict(task_id=task_id, state="busy" if busy else "idle",
                            allow_retain=self.allow_retain, mode_root=str(inspection_mode_root()),
                            results_root=str(self.root))
            if action == "start":
                if fields["mode"] != "planning":
                    raise ValueError("启动接口只负责定位，纯规划需另行请求")
                if job and (job.worker.is_alive() or job.snapshot.get("cleanup_failed")):
                    raise ValueError("已有任务或上轮资源尚未释放")
                self.job = Job(task_id, fields, self.root, self.create_session)
                self.job.worker.start()
                return dict(task_id=task_id, state="starting")
            if not job or task_id != job.task:
                if action == "release":
                    return dict(task_id=task_id, state="released")
                raise ValueError("找不到对应任务")
            reply = job.inspect(action, fields)
            if job.release.is_set() and action in ("status", "release"):
                if job.worker.is_alive():
                    return dict(task_id=task_id, state="releasing")
                if not reply.get("cleanup_failed"):
                    return dict(task_id=task_id, state="released")
            return dict(task_id=task_id, **reply)
        except (TypeError, ValueError) as exc:
            return dict(task_id=task_id, error=str(exc))

    def close(self):
        if self.job:
            self.job.release.set()
            self.job.worker.join()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--socket", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--image", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--bag", type=Path, help="ROG 离线录包目录")
    mode.add_argument("--live", action="store_true", help="使用实车传感器执行路径预检")
    args = parser.parse_args()
    if args.bag:
        args.bag = args.bag.resolve(strict=True)
        if not (args.bag / "metadata.yaml").is_file():
            parser.error("录包缺少 metadata.yaml")
    elif os.uname().machine != "aarch64":
        parser.error("实车模式仅支持 ARM64 宿主机")
    if len(os.fsencode(args.socket)) >= 108:
        parser.error("Unix 套接字路径过长，请使用短的专用目录")
    if not args.socket.is_absolute() or args.socket.exists():
        parser.error("请使用独立、未占用的绝对套接字路径")
    if args.socket.parent.exists() and args.socket.parent.stat().st_mode & 0o022:
        parser.error("请在专用且不可被其他用户写入的目录内创建套接字")
    os.umask(0o077)
    host = PlanHost(args.root, lambda *job: DockerSession(*job, args.image, args.bag),
                    allow_retain=args.live)
    closing = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: closing.set())
    with server(host, args.socket) as endpoint:
        endpoint.timeout = 0.3
        try:
            while not closing.is_set():
                endpoint.handle_request()
        finally:
            host.close()
            args.socket.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
