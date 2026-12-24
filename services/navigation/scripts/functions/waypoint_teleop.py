#!/usr/bin/env python3
"""将采点控制终端转接到键盘节点，并在采点结束时走正常停机路径。"""

import errno
import fcntl
import os
from pathlib import Path
import pty
import select
import signal
import subprocess
import sys
import termios
import time
import tty


def session_active(lease):
    try:
        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    fcntl.flock(lease, fcntl.LOCK_UN)
    return False


def relay(child, master, lease):
    stop_requested = False

    def stop(_sig, _frame):
        nonlocal stop_requested
        stop_requested = True

    terminal = sys.stdin.fileno()
    saved = termios.tcgetattr(terminal)
    handlers = {}
    deadline = None
    sent = False
    try:
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            handlers[sig] = signal.signal(sig, stop)
        tty.setraw(terminal)
        while child.poll() is None:
            if stop_requested or not session_active(lease):
                if deadline is None:
                    deadline = time.monotonic() + 5
                if time.monotonic() >= deadline:
                    raise RuntimeError("键盘节点未确认正常退出，请现场确认底盘停稳。")
                # teleop 在等待按键时使用 raw 模式，此时 Ctrl+C 是一个按键，
                # 会触发它的正常退出逻辑和零速度发布。
                if not sent and not termios.tcgetattr(master)[3] & termios.ISIG:
                    os.write(master, b"\x03")
                    sent = True
            watched = [master, terminal] if deadline is None else [master]
            ready, _, _ = select.select(watched, [], [], 0.05)
            if terminal in ready:
                data = os.read(terminal, 128)
                if not data or b"\x03" in data:
                    stop_requested = True
                else:
                    os.write(master, data)
            if master in ready:
                try:
                    data = os.read(master, 4096)
                except OSError as exc:
                    if exc.errno != errno.EIO:
                        raise
                    # 从节点关闭 PTY 到 ros2 run 返回之间可能还有少量收尾。
                    time.sleep(0.05)
                    continue
                if data:
                    try:
                        sys.stdout.buffer.write(data)
                        sys.stdout.buffer.flush()
                    except OSError:
                        stop_requested = True
        return child.returncode
    finally:
        try:
            termios.tcsetattr(terminal, termios.TCSANOW, saved)
        except termios.error:
            pass  # 窗口已经关闭
        for sig, previous in handlers.items():
            signal.signal(sig, previous)


def run(lease, command):
    if not session_active(lease):
        raise RuntimeError("本轮采点已结束。")
    master, slave = pty.openpty()
    try:
        try:
            child = subprocess.Popen(
                command, stdin=slave, stdout=slave, stderr=slave, start_new_session=True,
            )
        finally:
            os.close(slave)
        try:
            return relay(child, master, lease)
        finally:
            if child.poll() is None:
                # 仅在正常退出失败时回收本轮私有进程组。
                try:
                    os.killpg(child.pid, signal.SIGTERM)
                    child.wait(timeout=1)
                except ProcessLookupError:
                    pass
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid, signal.SIGKILL)
                    child.wait()
    finally:
        os.close(master)


def main():
    directory, *command = sys.argv[1:]
    session = Path(directory)
    code = 1
    try:
        with (session / "lease").open("r") as lease:
            code = run(lease, command)
    except (OSError, RuntimeError, termios.error) as exc:
        print(f"键盘控制结束：{exc}", file=sys.stderr)
    finally:
        if session.is_dir():
            (session / "status").write_text("stopped\n" if code == 0 else "failed\n")
    return code


if __name__ == "__main__":
    sys.exit(main())
