import os
import signal
import threading

import rclpy
from rclpy.signals import SignalHandlerOptions

from common.settings import Settings

from .cli import server
from .clients.inspection import ControlClient
from .config import load_path
from .core.scheduler import Scheduler
from .core.task_manager import TaskManager
from .motion.navigation import RosMotion
from .notification.wechat import format_recognize_result, has_valid_data, send_to_wechat
from .processing.storage import Storage


def main():
    settings = Settings()
    settings.logging("manager")
    points = load_path(settings)
    cancel = threading.Event()
    rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
    motion = RosMotion(settings.hardware["lift"], cancel)

    def notify(preset, readings):
        if has_valid_data(readings):
            send_to_wechat(format_recognize_result(f"{settings.robot} {preset}", readings))

    scheduler = Scheduler(settings, motion, ControlClient(settings), Storage(settings), notify)
    manager = TaskManager(scheduler, points, cancel, os.getenv("ENABLE_MOTION") == "true")
    try:
        with server(manager) as listener:
            for sig in (signal.SIGINT, signal.SIGTERM):
                signal.signal(sig, lambda *_: manager.close())
            thread = threading.Thread(target=listener.serve_forever, daemon=True)
            thread.start()
            try:
                manager.work()
            finally:
                listener.shutdown()
                thread.join()
    finally:
        motion.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
