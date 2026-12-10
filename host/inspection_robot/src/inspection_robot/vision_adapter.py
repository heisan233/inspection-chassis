"""inspection_vision 子模块适配层。

将 MeterReadingPipeline 的输出转换为项目通用的 InspectionResponseData / MeterTarget。
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from inspection_vision.config import load_pipeline_config
from inspection_vision.pipeline import MeterReadingPipeline
from inspection_vision.utils import save_results

from inspection_robot.app_logger import logger
from inspection_robot.interface import InspectionResponseData, MeterTarget


class VisionPipelineAdapter:
    """封装 inspection_vision 三阶段 YOLO 流水线，提供与本项目一致的调用接口。"""

    def __init__(self, config_path: str | Path):
        self._config = load_pipeline_config(config_path)
        self._pipeline = MeterReadingPipeline.from_config(self._config)

    def infer(
        self, image_bytes: bytes, *, rotation_degrees: float | None = None
    ) -> list[InspectionResponseData]:
        """对单张图片执行仪表检测+读数，返回 InspectionResponseData 列表。"""
        image = _bytes_to_image(image_bytes)
        if image is None:
            return []
        if rotation_degrees:
            image = _rotate_image(image, rotation_degrees)

        try:
            result = self._pipeline.predict(image)
            save_results(self._config, image, result)

        except Exception:
            logger.exception("inspection_vision 推理失败")
            return []

        return self._convert_to_inspection_data(result)

    def locate(self, image_bytes: bytes) -> list[MeterTarget]:
        """检测图片中所有仪表框位置，用于视觉伺服定位。"""
        image = _bytes_to_image(image_bytes)
        if image is None:
            return []

        try:
            result = self._pipeline.predict(image)
        except Exception:
            logger.exception("inspection_vision 定位失败")
            return []

        targets: list[MeterTarget] = []
        for meter in result.get("meters", []):
            bbox = meter.get("bbox")
            if bbox and len(bbox) == 4:
                targets.append(MeterTarget(bbox=list(bbox)))
        return targets

    @staticmethod
    def _convert_to_inspection_data(result: dict) -> list[InspectionResponseData]:
        data: list[InspectionResponseData] = []
        for key, text in result.get("values", {}).items():
            value = _text_to_float(text)
            data.append(
                InspectionResponseData(
                    position=key,
                    value=value,
                )
            )
        return data


def _text_to_float(text: str) -> float | None:
    """将仪表文本转换为浮点数，兼容 '2.' '-62.' 等尾部带点的格式。"""
    if not text or not isinstance(text, str):
        return None
    cleaned = text.strip().rstrip(".")
    if not cleaned or cleaned in {"-", "."}:
        return None
    try:
        return float(cleaned)
    except (ValueError, TypeError):
        logger.warning(f"仪表数值转换失败：{text}")
        return None


def _rotate_image(image: np.ndarray, degrees: float) -> np.ndarray:
    if degrees % 90 == 0:
        times = int(degrees / 90) % 4
        if times == 0:
            return image
        if times == 1:
            return cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE)
        if times == 2:
            return cv2.rotate(image, cv2.ROTATE_180)
        return cv2.rotate(image, cv2.ROTATE_90_COUNTERCLOCKWISE)
    h, w = image.shape[:2]
    matrix = cv2.getRotationMatrix2D((w / 2, h / 2), -degrees, 1.0)
    return cv2.warpAffine(image, matrix, (w, h), flags=cv2.INTER_LINEAR)


def _bytes_to_image(image_bytes: bytes) -> np.ndarray | None:
    nparr = np.frombuffer(image_bytes, np.uint8)
    return cv2.imdecode(nparr, cv2.IMREAD_COLOR)
