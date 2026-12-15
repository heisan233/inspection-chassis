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

    def inspect(self, task, point, preset, detail, step):
        self.storage.check_space()
        step(State.LIFTING, detail)
        self.motion.move(preset.lift_height)
        step(State.INSPECTING, detail)
        request_id = uuid4().hex
        try:
            reply = self.control.inspect(task, request_id, preset)
        except ServiceError as exc:
            self.storage.save(
                point, preset.name, request_id, dict(code=1, error=exc.kind, message=str(exc)), []
            )
            raise
        checked = filter_and_check_data(preset.name, reply["data"], self.thresholds)
        self.storage.save(point, preset.name, request_id, reply, checked)
        step(State.PROCESSING, detail)
        logger.info("task=%s request=%s %s 读数=%s", task, request_id, detail, reply["data"])
        if checked:
            step(State.NOTIFYING, detail)
            for send in (lambda items: self.notify(preset.name, items), self.motion.speak):
                try:
                    send(checked)
                except Exception:
                    logger.exception("通知失败，继续巡检")
