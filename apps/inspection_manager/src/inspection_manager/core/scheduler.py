import logging
from uuid import uuid4

from common.protocols import ServiceError
from common.settings import read_yaml

from ..processing.threshold import filter_and_check_data
from .state_machine import State

logger = logging.getLogger(__name__)


class Scheduler:
    def __init__(self, settings, motion, control, storage, notify):
        self.settings = settings
        self.motion = motion
        self.control = control
        self.storage = storage
        self.notify = notify
        self.thresholds = read_yaml(settings.site_dir / "thresholds.yaml")

    def run(self, task, points, cycles, step):
        step(State.SELF_CHECK)
        self.storage.check_space()
        self.control.ready()
        self.motion.ready()
        step(State.SELF_CHECK)
        self.motion.home()
        step(State.SELF_CHECK)
        self.control.self_test(task)
        for cycle in range(1, cycles + 1):
            arrived = False
            for point in points:
                detail = f"第{cycle}圈 {point.name}"
                step(State.LIFTING, detail)
                self.motion.move(self.settings.hardware["lift"]["travel"])
                step(State.NAVIGATING, detail)
                if not self.motion.navigate(point, self.settings.app["navigation_timeout_s"]):
                    self.storage.records.append(
                        dict(point=point.name, cycle=cycle, error="navigation")
                    )
                    if len(points) == 1 or not self.settings.app["skip_failed_navigation"]:
                        raise RuntimeError(f"{point.name} 导航失败")
                    logger.warning("导航失败，跳过 %s", detail)
                    continue
                arrived = True
                for preset in point.presets:
                    self.inspect(task, point.name, preset, detail + " " + preset.name, step)
            if not arrived:
                raise RuntimeError("本轮所有导航点均不可达")

    def run_route(self, task, points, step, *, stationary):
        """原地仅复用采集顺序，绝不将模拟到点写成实车到达。"""
        motion = self.motion
        travel = self.settings.hardware["lift"]["travel"]
        health = self.control.ready()
        required = {preset.name for point in points for preset in point.presets}
        if required:
            if health.get("camera_enabled") is not True or not isinstance(health.get("presets"), list):
                raise RuntimeError("控制服务未授权拍摄或未返回预置点清单")
            missing = required.difference(health["presets"])
            if missing:
                raise ValueError(f"相机缺少预置点：{', '.join(sorted(missing))}")
        motion.preflight(stationary)
        step(State.SELF_CHECK, "检查原地状态与升降反馈")
        motion.require_stopped()
        motion.home()
        step(State.SELF_CHECK, "检查云台与相机")
        motion.require_stopped()
        self.control.self_test(task)
        for point in points:
            name = point.name
            step(State.LIFTING, f"{name} 行驶高度")
            motion.require_stopped()
            motion.move(travel)
            step(State.SELF_CHECK, f"{name} 核对停稳状态")
            motion.require_stopped()
            if stationary:
                self.storage.record(dict(point=name, arrival="stationary_test"))
            else:
                step(State.NAVIGATING, name)
                self.visit(point, step)
            for preset in point.presets:
                self.inspect(task, name, preset, f"{name} {preset.name}", step,
                             stationary=stationary)
        step(State.LIFTING, "巡检结束，恢复行驶高度")
        motion.require_stopped()
        motion.move(travel)

    def visit(self, point, step):
        # 到点后等待里程计停稳，并独立检查连续的地图位姿。
        entry = dict(point=point.name, arrival="pending", goal=point.model_dump(exclude={"presets"}))
        try:
            while True:
                step(State.NAVIGATING, point.name)
                self.motion.require_stopped()
                if self.motion.navigate(point, self.settings.app["navigation_timeout_s"]):
                    break
                if not self.motion.pause_event.is_set():
                    raise RuntimeError(f"{point.name} 导航未成功，取消后续点位")
            self.motion.require_stopped()
            self.motion.check_arrival(point, entry)
            entry["arrival"] = "verified"
        except Exception as exc:
            entry.update(arrival="interrupted", error=str(exc) or type(exc).__name__)
            raise
        finally:
            self.storage.record(entry)

    def inspect(self, task, point, preset, detail, step, *, stationary=None):
        self.storage.check_space()
        step(State.LIFTING, detail)
        if stationary is not None:
            self.motion.require_stopped()
        self.motion.move(preset.lift_height)
        step(State.INSPECTING, detail)
        if stationary is not None:
            self.motion.require_stopped()
            if not stationary:
                self.motion.check_arrival_pose()
            self.motion.check_height(preset.lift_height)
        request_id = uuid4().hex
        try:
            reply = self.control.inspect(task, request_id, preset)
        except ServiceError as exc:
            failure = dict(code=1, error=exc.kind, message=str(exc))
            if exc.raw_image:
                failure["raw_image"] = exc.raw_image
            self.storage.save(point, preset.name, request_id, failure, [])
            raise
        checked = filter_and_check_data(preset.name, reply["data"], self.thresholds)
        self.storage.save(point, preset.name, request_id, reply, checked)
        step(State.PROCESSING, detail)
        logger.info("task=%s request=%s %s 读数=%s", task, request_id, detail, reply["data"])
        if stationary is not None:
            values = [x.get("value") for x in reply["data"]]
            identified = any(v is not None for v in values)
            self.storage.records[-1]["recognition"] = "已返回读数" if identified else "未识别"
            if not identified:
                self.storage.records[-1]["reason"] = "未检测到仪表" if not values else "未读到有效数值"
            self.storage.records[-1]["notification_suppressed"] = stationary or not identified
            self.storage.records[-1]["height_m"] = preset.lift_height
            self.storage.checkpoint()
            self.motion.require_stopped()
        if checked and not stationary and (stationary is None or identified):
            step(State.NOTIFYING, detail)
            for send in (lambda items: self.notify(preset.name, items), self.motion.speak):
                try:
                    send(checked)
                except Exception:
                    logger.exception("通知失败，继续巡检")
