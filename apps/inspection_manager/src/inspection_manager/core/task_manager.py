import logging
import threading
from uuid import uuid4

from .planning import PlanRequest
from .patrol import PatrolRequest
from .state_machine import Cancelled, State

logger = logging.getLogger(__name__)


class TaskManager:
    def __init__(self, scheduler, points, cancel, enabled=False, *, planner=None, stationary=False, route_only=False):
        self.stationary = stationary and not enabled
        self.route_only = route_only
        self.pause_event = threading.Event()
        self.planner = planner
        self.scheduler = scheduler
        self.points = points
        self.cancel = cancel
        self.enabled = enabled
        self.lock = threading.Condition()
        self.paused = False
        self.closing = False
        self.job = None
        self.state = State.IDLE
        self.last = {}
        self.detail = ""

    def command(self, action, point=None, cycles=1, *, run=None, points=None):
        with self.lock:
            if action not in ("plan-only", "check-presets", "patrol") and (run is not None or points is not None):
                raise ValueError("此命令不支持指定地图或点位列表")
            if action == "status":
                return dict(
                    state=self.state,
                    detail=self.detail,
                    last=self.last,
                    route_only=self.route_only,
                    planner_configured=self.planner is not None,
                    enabled=self.enabled,
                    stationary_enabled=self.stationary,
                    active=self.job[0] if self.job else None,
                    pause_requested=self.paused,
                    stop_requested=self.cancel.is_set(),
                )
            if action == "prepare-debug":
                if self.job or self.state != State.IDLE:
                    raise ValueError("巡检任务尚未结束，拒绝切换")
                self.enabled = self.stationary = False
                self.planner = None
                self.route_only = True
                return {"accepted": action}
            if action in ("plan-only", "check-presets", "patrol"):
                if self.planner is None:
                    raise ValueError("纯规划接口未配置")
                if self.job or self.closing:
                    raise ValueError("已有任务或服务正在退出")
                if point is not None or type(cycles) is not int or cycles != 1:
                    raise ValueError("纯规划只接受建图轮次和点位列表，限一轮")
                selection = PlanRequest.parse(run, points)
                if action == "check-presets" and not self.stationary:
                    raise ValueError("未授权原地联调")
                if action == "patrol" and not (self.route_only and self.enabled):
                    raise ValueError("未授权地图巡检运动")
                if action != "plan-only":
                    selection = PatrolRequest(selection, stationary=action == "check-presets")
                self.job = (uuid4().hex, selection, 1)
                self.cancel.clear()
                self.state = State.SELF_CHECK
                self.lock.notify_all()
                return {"accepted": self.job[0]}
            if action == "start":
                if self.route_only or self.stationary:
                    raise ValueError("整合服务禁止使用旧场地路线，请显式选择地图")
                if not self.enabled or self.closing:
                    raise ValueError("未授权运动或服务正在退出")
                if self.job:
                    raise ValueError("已有巡检任务")
                selected = [item for item in self.points if point is None or item.name == point]
                if not selected or type(cycles) is not int or cycles < 1:
                    raise ValueError("点位或轮次无效")
                self.job = (uuid4().hex, selected, cycles)
                self.cancel.clear()
                self.state = State.SELF_CHECK
                self.lock.notify_all()
                return {"accepted": self.job[0]}
            if action not in ("pause", "resume", "stop") or not self.job:
                raise ValueError("命令不适用或没有活动任务")
            if self.cancel.is_set() and action != "stop":
                raise ValueError("已请求停止，请等待任务退出")
            if isinstance(self.job[1], PlanRequest) and action != "stop":
                raise ValueError("纯规划仅支持停止，不支持暂停或继续")
            if (action == "pause" and isinstance(self.job[1], PatrolRequest)
                    and self.state in (State.LOCALIZING, State.PLANNING)):
                raise ValueError("定位和纯规划阶段可停止，预检结束后可暂停")
            if action == "stop":
                self.cancel.set()
            if action == "resume" and isinstance(self.job[1], PatrolRequest) and self.state != State.PAUSED:
                raise ValueError("请等待任务确认暂停后再继续")
            self.paused = action == "pause"
            if self.paused:
                self.pause_event.set()
            else:
                self.pause_event.clear()
            self.lock.notify_all()
            return {"accepted": action}

    def close(self):
        with self.lock:
            self.closing = True
            self.pause_event.clear()
            self.cancel.set()
            self.lock.notify_all()

    def step(self, state, detail=""):
        with self.lock:
            self.detail = detail
            while self.paused and not self.cancel.is_set():
                self.state = State.PAUSED
                self.lock.wait(timeout=0.25)
            if self.cancel.is_set():
                raise Cancelled()
            self.state = state
            logger.info("%s %s", state.value, detail)

    def work(self):
        while True:
            with self.lock:
                self.lock.wait_for(lambda: self.job or self.closing)
                if self.closing and not self.job:
                    return
                task, points, cycles = self.job
            result, message = State.COMPLETED, ""
            began = False
            report = {}
            try:
                if isinstance(points, PatrolRequest):
                    storage = self.scheduler.storage
                    storage.begin(task, None, 1)
                    began = True
                    report.update(mode=points.mode, run=points.selection.run)
                    points.execute(self, task, report)
                elif isinstance(points, PlanRequest):
                    # 纯规划跳过整机自检、升降回零、拍摄和实车任务存储。
                    report = dict(mode="planning", run=points.run)
                    report.update(self.planner.run(task, points, self.cancel, self.step))
                else:
                    storage = self.scheduler.storage
                    storage.begin(task, points[0].name if len(points) == 1 else None, cycles)
                    began = True
                    self.scheduler.run(task, points, cycles, self.step)
                self.step(State.COMPLETED)
            except Cancelled:
                result = State.CANCELLED
            except Exception as exc:
                result, message = State.ERROR, str(exc)
                logger.exception("任务 %s 失败", task)
            if began:
                try:
                    storage.finish(result, message)
                except Exception as exc:
                    result, message = State.ERROR, str(exc)
                    logger.exception("任务汇总写入失败")
                    self.enabled = self.stationary = False
            with self.lock:
                if began and isinstance(points, PatrolRequest):
                    report["result_folder"] = str(storage.folder.relative_to(storage.root))
                self.last = dict(task_id=task, state=result, message=message, **report)
                self.state, self.job, self.detail = State.IDLE, None, ""
                self.paused = False
                self.pause_event.clear()
                self.cancel.clear()
                logger.info("任务结束 %s", self.last)
