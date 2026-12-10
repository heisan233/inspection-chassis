from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse, StreamingResponse

from .stream import manager, generate_mjpeg

VALID_MODES = {"raw", "annotated"}


def create_app() -> FastAPI:
    app = FastAPI(title="Camera Web Tool")

    templates_dir = Path(__file__).resolve().parent / "templates"
    index_html = (templates_dir / "index.html").read_text(encoding="utf-8")

    @app.on_event("startup")
    async def startup():
        manager.start()

    @app.on_event("shutdown")
    async def shutdown():
        manager.stop()

    @app.get("/", response_class=HTMLResponse)
    async def index():
        return index_html

    @app.get("/api/stream")
    async def stream():
        return StreamingResponse(
            generate_mjpeg(),
            media_type="multipart/x-mixed-replace; boundary=frame",
        )

    @app.post("/api/mode")
    async def set_mode(mode: str = Query(...)):
        if mode not in VALID_MODES:
            raise HTTPException(400, f"无效模式: {mode}")
        manager.set_mode(mode)
        return {"mode": mode}

    @app.get("/api/mode")
    async def get_mode():
        return {"mode": "annotated" if manager.detect_mode else "raw"}

    @app.post("/api/save")
    async def save_frame():
        path = manager.save_current_frame()
        if path is None:
            return {"ok": False, "message": "没有可用帧"}
        return {"ok": True, "path": str(path)}

    @app.get("/api/save-dir")
    async def get_save_dir():
        return {"path": str(manager.save_dir)}

    @app.post("/api/save-dir")
    async def set_save_dir(path: str = Query(...)):
        manager.set_save_dir(path)
        return {"path": str(manager.save_dir)}

    @app.get("/api/ptz")
    async def ptz_status():
        status = manager.get_ptz_status()
        return status or {}

    @app.post("/api/self-test")
    async def trigger_self_test(wait_time: int = Query(90, ge=10, le=300)):
        ok = manager.trigger_self_test(wait_time)
        if not ok:
            raise HTTPException(400, "自检已在运行或 PTZ 不可用")
        return {"ok": True, "message": f"自检已启动，预计 {wait_time} 秒"}

    @app.get("/api/self-test")
    async def self_test_status():
        return {
            "running": manager.self_test_running,
            "message": manager.self_test_message,
        }

    return app
