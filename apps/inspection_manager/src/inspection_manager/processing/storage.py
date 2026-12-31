import json
import shutil
from datetime import datetime


def write_json(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8"
    )
    tmp.replace(path)


class Storage:
    def __init__(self, settings):
        self.settings = settings
        self.root = settings.data / "results"
        self.root.mkdir(parents=True, exist_ok=True)
        self.marker = self.root / "active.json"
        if self.marker.exists():
            previous = json.loads(self.marker.read_text())
            folder = (self.root / previous["folder"]).resolve()
            if not folder.is_relative_to(self.root.resolve()):
                raise ValueError("上次任务记录路径无效")
            if not (folder / "summary.json").exists():
                summary = dict(state="INTERRUPTED", task_id=folder.name)
                progress = folder / "progress.json"
                if progress.is_file():
                    snapshot = json.loads(progress.read_text())
                    if snapshot.get("task_id") != folder.name:
                        raise ValueError("上次巡检进度与任务号不匹配")
                    summary.update(route=snapshot["route"], records=snapshot["records"])
                write_json(folder / "summary.json", summary)
            self.marker.unlink()

    def begin(self, task, point, cycles):
        self.folder = self.root / datetime.now().strftime("%Y%m%d") / task
        self.folder.mkdir(parents=True)
        self.records = []
        self.metadata = {}
        write_json(
            self.folder / "task.json",
            dict(
                task_id=task,
                point=point,
                cycles=cycles,
                robot=self.settings.robot,
                site=self.settings.site,
                started=datetime.now().isoformat(),
            ),
        )
        write_json(self.marker, {"folder": str(self.folder.relative_to(self.root))})

    def check_space(self):
        if shutil.disk_usage(self.root).free < self.settings.app["min_free_mb"] * 1024**2:
            raise RuntimeError("数据盘剩余空间不足")

    def save(self, point, preset, request_id, reply, checked):
        folder = self.folder / preset
        folder.mkdir(exist_ok=True)
        path = folder / f"{request_id}_result.json"
        write_json(path, dict(response=reply, readings=checked))
        self.records.append(
            dict(
                point=point,
                preset=preset,
                request_id=request_id,
                file=str(path.relative_to(self.folder)),
                count=len(reply.get("data", [])),
                error=reply.get("error"),
                artifacts=reply.get("artifacts", {}),
                raw_image=reply.get("raw_image"),
                readings=checked,
            )
        )

    def record(self, entry):
        self.records.append(entry)
        self.checkpoint()

    def archive_cycle(self, cycle):
        # 长时间循环只在内存中保留当前圈，已完成圈次独立保存。
        write_json(self.folder / f"cycle-{cycle:06d}.json", dict(
            task_id=self.folder.name, cycle=cycle, records=self.records,
        ))
        self.records.clear()

    def checkpoint(self):
        write_json(self.folder / "progress.json", dict(
            task_id=self.folder.name, route=self.metadata, records=self.records,
        ))

    def finish(self, state, detail):
        write_json(
            self.folder / "summary.json",
            dict(
                task_id=self.folder.name,
                state=state,
                message=detail,
                finished=datetime.now().isoformat(),
                records=self.records,
                route=self.metadata,
            ),
        )
        self.marker.unlink()
