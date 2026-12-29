"""离线 manager 入口。使用实际任务队列和两个独立的 Unix 套接字。"""

import argparse
from functools import partial
import json
from pathlib import Path
import threading
import time

from inspection_manager.cli import send, server
from inspection_manager.core.planning import NavigationPlanner
from inspection_manager.core.task_manager import TaskManager


def run_check(args):
    planner = NavigationPlanner(args.root, partial(send, path=args.socket), ready_timeout=260)
    manager = TaskManager(None, [], threading.Event(), enabled=False, planner=planner)
    control = args.socket.with_name("rog-manager.sock")
    if control.exists() or control == args.socket:
        raise ValueError("本轮 manager 通讯地址已占用")
    with server(manager, control) as endpoint:
        listener = threading.Thread(target=endpoint.serve_forever)
        worker = threading.Thread(target=manager.work)
        listener.start()
        worker.start()
        try:
            reply = send(dict(action="plan-only", run=args.run, points=args.points), control)
            print(reply, flush=True)
            if "accepted" not in reply:
                raise RuntimeError(reply)
            previous = None
            while True:
                info = send(dict(action="status"), control)
                if info["state"] != previous:
                    print(info["state"], info["detail"], flush=True)
                    previous = info["state"]
                if info["active"] is None:
                    break
                time.sleep(0.3)
            report = info["last"]
            print(json.dumps(report, indent=2, ensure_ascii=False), flush=True)
            if report["task_id"] != reply["accepted"] or report["state"] != "COMPLETED":
                raise RuntimeError("本轮纯规划未完成")
            output = args.root / args.run / "navigation" / report["output"]
            if output.resolve().parent != (args.root / args.run / "navigation").resolve():
                raise RuntimeError("本轮输出目录无效")
            if not output.name.endswith("-" + reply["accepted"]):
                raise RuntimeError("结果目录与任务号不一致")
            (output / "manager-result.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n"
            )
        finally:
            manager.close()
            worker.join()
            endpoint.shutdown()
            listener.join()
            control.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--socket", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--run", required=True)
    parser.add_argument("--points", nargs="+")
    run_check(parser.parse_args())
