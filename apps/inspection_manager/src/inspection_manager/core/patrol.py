"""选择地图、预检和逐点执行共用任务号。原地联调只执行拍摄工序。"""

from dataclasses import dataclass

from ..config import validate_points
from .planning import PlanRequest, read_route
from .state_machine import State


@dataclass(frozen=True)
class PatrolRequest:
    selection: PlanRequest
    stationary: bool

    @property
    def mode(self):
        return "stationary" if self.stationary else "patrol"

    def execute(self, manager, task, report):
        scheduler = manager.scheduler
        planner = manager.planner
        metadata, digest, names, route = read_route(planner.root, self.selection)
        points = validate_points(scheduler.settings, route)
        indexed = {item.name: item for item in points}
        chosen = [indexed[name] for name in names]
        report["preset_count"] = sum(len(point.presets) for point in chosen)
        if self.stationary and not report["preset_count"]:
            raise ValueError("所选点位均未配置拍摄预置点")
        report.update(points=names, routes_sha256=digest, map=metadata)
        storage = scheduler.storage
        storage.metadata = report
        storage.check_space()
        storage.checkpoint()
        with planner.session(
            task, self.selection, manager.cancel, manager.step,
            retain=True, expected=(metadata, digest, names),
        ) as plan:
            report.update(plan)
            storage.checkpoint()
            manager.step(State.SELF_CHECK, "检查底盘静止和硬件状态")
            try:
                scheduler.run_route(task, chosen, manager.step, stationary=self.stationary)
            finally:
                scheduler.motion.end_route(report)
