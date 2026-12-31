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


def parse_request(argv=None):
    parser = argparse.ArgumentParser(allow_abbrev=False)
    actions = parser.add_subparsers(dest="action", required=True)
    start = actions.add_parser("start", allow_abbrev=False)
    start.add_argument("--point")
    start.add_argument("--cycles", "--circle", type=int, default=1)
    start.add_argument("--run")
    plan = actions.add_parser("plan-only", allow_abbrev=False, help="仅计算路径，不执行巡检")
    patrol = actions.add_parser("patrol", allow_abbrev=False, help="定位后逐点巡检")
    for task in (plan, patrol):
        task.add_argument("--run", required=True, help="建图结果目录名")
        selection = task.add_mutually_exclusive_group()
        selection.add_argument("--point", help="只处理一个点")
        selection.add_argument("--points", nargs="+", help="按指定顺序执行，默认按采点顺序")
    patrol.add_argument("--circle", "--cycles", dest="cycles", type=int, default=1,
                        help="实车总圈数，默认 1，0 持续到停止")
    for name in ("stop", "status", "pause", "resume", "prepare-debug"):
        actions.add_parser(name)
    return {key: value for key, value in vars(parser.parse_args(argv)).items() if value is not None}


def main():
    try:
        reply = send(parse_request())
    except OSError as exc:
        raise SystemExit(f"任务管理程序不可用: {exc}") from exc
    print(json.dumps(reply, ensure_ascii=False, indent=2))
    return int("error" in reply)


if __name__ == "__main__":
    raise SystemExit(main())
