import argparse
import json
import os
import socket
import socketserver
from pathlib import Path

ADDRESS = "/run/inspection/control.sock"


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(2)
        try:
            line = self.rfile.readline(4096)
            if not line:
                return
            body = json.loads(line)
            reply = self.server.manager.command(**body)
        except (ValueError, TypeError, TimeoutError) as exc:
            reply = {"error": str(exc)}
        self.wfile.write(json.dumps(reply, ensure_ascii=False).encode() + b"\n")


def server(manager, path=ADDRESS):
    address = Path(path)
    address.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if address.is_socket():
        address.unlink()
    listener = socketserver.UnixStreamServer(str(address), Handler)
    os.chmod(address, 0o600)
    listener.manager = manager
    return listener


def send(payload, path=ADDRESS):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(4)
        client.connect(str(path))
        client.sendall(json.dumps(payload).encode() + b"\n")
        with client.makefile("rb") as response:
            return json.loads(response.readline())


def main():
    parser = argparse.ArgumentParser()
    actions = parser.add_subparsers(dest="action", required=True)
    start = actions.add_parser("start")
    start.add_argument("--point")
    start.add_argument("--cycles", type=int, default=1)
    plan = actions.add_parser("plan-only", help="仅检查定位和路径，不执行巡检")
    static = actions.add_parser("check-presets", help="原地联调升降、云台、抓图及识别，禁止行车")
    patrol = actions.add_parser("patrol", help="选图规划后逐点巡检，需要单独授权实车运动")
    for mode in (plan, static, patrol):
        mode.add_argument("--run", required=True, help="建图结果目录名，不含父目录")
        mode.add_argument("--points", nargs="+", help="按指定点名处理，省略则按采集顺序")
    for name in ("stop", "status", "pause", "resume", "prepare-debug"):
        actions.add_parser(name)
    try:
        reply = send(vars(parser.parse_args()))
    except OSError as exc:
        raise SystemExit(f"任务管理程序不可用: {exc}") from exc
    print(json.dumps(reply, ensure_ascii=False, indent=2))
    return int("error" in reply)


if __name__ == "__main__":
    raise SystemExit(main())
