import os
import signal
import threading

import rclpy
from rclpy.signals import SignalHandlerOptions

from common.settings import Settings

from .cli import send, server
from .clients.inspection import ControlClient
from .config import load_path
from .core.planning import NavigationPlanner
from .core.scheduler import Scheduler
from .core.task_manager import TaskManager
from .motion.navigation import RosMotion
from .notification.wechat import format_recognize_result, has_valid_data, send_to_wechat
from .processing.storage import Storage


def main():
    settings = Settings()
    settings.logging("manager")
    integrated = os.getenv("NAV_ROUTE_ONLY") == "true"
    points = [] if integrated else load_path(settings)
    # 仅在显式配置宿主机导航接口时开放纯规划，保留原有巡检授权。
    endpoint = os.getenv("NAV_PLAN_SOCKET")
    planner = None
    if endpoint:
        planner = NavigationPlanner(
            os.environ["NAV_PLAN_RESULTS_ROOT"], lambda payload: send(payload, path=endpoint)
        )
    cancel = threading.Event()
    rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
    enabled = os.getenv("ENABLE_MOTION") == "true"
    stationary = os.getenv("ENABLE_STATIONARY_TEST") == "true"
    if stationary and (enabled or not integrated):
        raise ValueError("原地联调须使用地图模式并关闭底盘授权")
    motion = RosMotion(settings.hardware["lift"], cancel, drive=enabled)

    def notify(preset, readings):
        if has_valid_data(readings):
            send_to_wechat(format_recognize_result(f"{settings.robot} {preset}", readings))

    scheduler = Scheduler(settings, motion, ControlClient(settings), Storage(settings), notify)
    manager = TaskManager(
        scheduler, points, cancel, enabled, planner=planner, stationary=stationary, route_only=integrated
    )
    motion.pause_event = manager.pause_event
    motion.drive_enabled = enabled
    motion.xy_limit = float(os.getenv("ARRIVAL_XY_M", "0.08"))
    motion.yaw_limit = float(os.getenv("ARRIVAL_YAW_RAD", "0.15"))
    if not (0 < motion.xy_limit <= 0.08 and 0 < motion.yaw_limit <= 0.15):
        raise ValueError("到点复核参数超出已验证的范围")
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
