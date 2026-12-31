"""manager 在同一个导航会话中按采点顺序或指定顺序完成巡检。"""

from dataclasses import dataclass

from ..config import validate_points
from .planning import PlanRequest, read_route
from .state_machine import State


@dataclass(frozen=True)
class PatrolRequest:
    selection: PlanRequest
    cycles: int = 1

    def execute(self, manager, task, report):
        scheduler = manager.scheduler
        planner = manager.planner
        metadata, digest, names, route = read_route(planner.root, self.selection)
        points = validate_points(scheduler.settings, route)
        indexed = {item.name: item for item in points}
        chosen = [indexed[name] for name in names]
        report["preset_count"] = sum(len(point.presets) for point in chosen)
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
                scheduler.run_route(task, chosen, manager.step, cycles=self.cycles)
            finally:
                scheduler.motion.end_route(report)
