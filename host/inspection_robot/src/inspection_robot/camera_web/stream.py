import threading
import time
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

from inspection_robot.app_logger import logger
from inspection_robot.config import HIK_CONFIG, PelcoDConfig, VISION_PIPELINE_CONFIG_PATH
from inspection_robot.hik_camera import HikCamera
from inspection_robot.pelco_d import PelcoDController
from inspection_vision.utils import draw_meter_readings


class CameraStreamManager:
    """单例：后台线程抓图 + 可选检测叠加，所有 MJPEG 消费者共享同一帧。"""

    def __init__(self):
        self._camera: Optional[HikCamera] = None
        self._ptz: Optional[PelcoDController] = None
        self._pipeline = None

        self._lock = threading.Lock()
        self._detect_mode = False
        self._pipeline_load_failed = False
        self._pipeline_loading = False
        self._raw_jpeg: Optional[bytes] = None
        self._annotated_jpeg: Optional[bytes] = None
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._save_dir: Path = Path.home() / "camera_captures"

        self._self_test_lock = threading.Lock()
        self._self_test_running = False
        self._self_test_message = ""

    @property
    def detect_mode(self) -> bool:
        return self._detect_mode

    @property
    def save_dir(self) -> Path:
        return self._save_dir

    def set_save_dir(self, path: str | Path) -> None:
        self._save_dir = Path(path)
        self._save_dir.mkdir(parents=True, exist_ok=True)

    def set_mode(self, mode: str) -> None:
        """切换 raw / annotated 模式。"""
        new_mode = mode == "annotated"
        if new_mode and not self._detect_mode and self._pipeline is None and not self._pipeline_load_failed:
            threading.Thread(target=self._ensure_pipeline, daemon=True).start()
        self._detect_mode = new_mode
        logger.info(f"相机预览模式切换为: {mode}")

    @property
    def self_test_running(self) -> bool:
        with self._self_test_lock:
            return self._self_test_running

    @property
    def self_test_message(self) -> str:
        with self._self_test_lock:
            return self._self_test_message

    def start(self) -> None:
        if self._running:
            return
        self._camera = HikCamera(HIK_CONFIG.IP, HIK_CONFIG.USER, HIK_CONFIG.PASSWORD)
        self._ptz = self._init_ptz()
        self._running = True
        self._thread = threading.Thread(target=self._capture_loop, daemon=True)
        self._thread.start()
        logger.info("CameraStreamManager 已启动")

    def stop(self) -> None:
        self._running = False
        if self._thread:
            self._thread.join(timeout=3)
        if self._camera:
            self._camera.close()
        if self._ptz:
            self._ptz.close()
        logger.info("CameraStreamManager 已停止")

    def get_latest_frame(self) -> Optional[bytes]:
        """返回当前显示帧（raw_jpeg 或 annotated_jpeg）。"""
        with self._lock:
            if self._detect_mode and self._annotated_jpeg is not None:
                return self._annotated_jpeg
            return self._raw_jpeg

    def save_current_frame(self) -> Optional[Path]:
        """保存当前帧到磁盘。raw 模式存原图，annotated 模式存检测图。"""
        with self._lock:
            if self._detect_mode:
                data = self._annotated_jpeg
                suffix = "_detected"
            else:
                data = self._raw_jpeg
                suffix = "_raw"

        if data is None:
            logger.warning("没有可用帧可保存")
            return None

        self._save_dir.mkdir(parents=True, exist_ok=True)
        filename = self._save_dir / f"{time.strftime('%Y%m%d_%H%M%S')}{suffix}.jpg"
        filename.write_bytes(data)
        logger.info(f"图片已保存: {filename}")
        return filename

    def get_ptz_status(self) -> Optional[dict]:
        if self._camera is None:
            return None
        return self._camera.get_ptz_status()

    def trigger_self_test(self, wait_time: int = 90) -> bool:
        with self._self_test_lock:
            if self._self_test_running:
                logger.warning("自检已在运行中")
                return False
            if self._ptz is None:
                logger.warning("PTZ 串口未初始化，无法执行自检")
                return False
            self._self_test_running = True
            self._self_test_message = ""

        def _run():
            try:
                result = self._ptz.trigger_hardware_self_test(wait_time)
                x, y, z = result
                msg = f"自检完成: X={x:.2f}° Y={y:.2f}° Z={z:.2f}X"
                logger.info(msg)
                with self._self_test_lock:
                    self._self_test_message = msg
            except Exception as e:
                msg = f"自检失败: {e}"
                logger.error(msg)
                with self._self_test_lock:
                    self._self_test_message = msg
            finally:
                with self._self_test_lock:
                    self._self_test_running = False

        threading.Thread(target=_run, daemon=True).start()
        return True

    @staticmethod
    def _init_ptz():
        try:
            ptz = PelcoDController(
                port=PelcoDConfig.PORT,
                baudrate=PelcoDConfig.BAUDRATE,
                address=PelcoDConfig.ADDRESS,
            )
            logger.info("Pelco-D 控制器已初始化")
            return ptz
        except Exception:
            logger.warning("Pelco-D 串口初始化失败，自检功能不可用")
            return None

    def _ensure_pipeline(self) -> None:
        if self._pipeline is not None:
            return
        if self._pipeline_loading:
            return  # 另一个线程正在加载，避免重复加载
        self._pipeline_loading = True
        try:
            from inspection_vision.config import load_pipeline_config
            from inspection_vision.pipeline import MeterReadingPipeline

            config = load_pipeline_config(VISION_PIPELINE_CONFIG_PATH)
            self._pipeline = MeterReadingPipeline.from_config(config)
            logger.info("检测 pipeline 已加载")
            self._pipeline_load_failed = False
        except Exception:
            logger.exception("检测 pipeline 加载失败，推理开关将无效，请检查模型文件和配置")
            self._pipeline_load_failed = True
        finally:
            self._pipeline_loading = False

    def _capture_loop(self) -> None:
        while self._running:
            try:
                snapshot = self._camera.get_snapshot()
                if snapshot is None:
                    time.sleep(0.2)
                    continue

                raw_jpeg = snapshot.content

                with self._lock:
                    self._raw_jpeg = raw_jpeg

                if self._detect_mode and self._pipeline is not None:
                    annotated = self._annotate(raw_jpeg)
                    with self._lock:
                        self._annotated_jpeg = annotated
                elif self._detect_mode and self._pipeline is None:
                    if not self._pipeline_load_failed:
                        # pipeline 尚未加载完成（后台线程仍在加载），尝试在此加载
                        self._ensure_pipeline()
                    # 如果加载失败，_ensure_pipeline 内部会记录错误日志

                interval = 0.2 if self._detect_mode else 0.1
                time.sleep(interval)

            except Exception:
                logger.exception("抓图循环异常")
                time.sleep(0.5)

    def _annotate(self, jpeg_bytes: bytes) -> Optional[bytes]:
        try:
            nparr = np.frombuffer(jpeg_bytes, np.uint8)
            image = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
            if image is None:
                return None
            result = self._pipeline.predict(image)
            meter_count = len(result.get("meters", []))
            if meter_count == 0:
                logger.debug("推理完成，未检测到仪表（画面中可能没有目标仪表）")
            annotated = draw_meter_readings(image, result)
            success, encoded = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, 85])
            if success:
                return encoded.tobytes()
        except Exception:
            logger.exception("检测叠加失败")
        return None


# 全局单例
manager = CameraStreamManager()


def generate_mjpeg():
    """MJPEG 流生成器。"""
    boundary = "frame"
    while True:
        frame = manager.get_latest_frame()
        if frame is not None:
            yield (
                b"--" + boundary.encode() + b"\r\n"
                b"Content-Type: image/jpeg\r\n\r\n"
                + frame
                + b"\r\n"
            )
        time.sleep(0.05)
