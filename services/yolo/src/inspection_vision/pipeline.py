from __future__ import annotations

from pathlib import Path
from typing import Protocol

import numpy as np

from .config import PipelineConfig, load_classes
from .postprocess import (
    ClassSpec,
    Detection,
    ValueGroup,
    assemble_character_values,
    filter_detections,
    offset_bbox,
    offset_detection,
    row_major_sort,
)


ImageArray = np.ndarray


class ModelRunner(Protocol):
    def predict(self, image: ImageArray) -> list[Detection]: ...


class UltralyticsModel:
    def __init__(self, model_path: str | Path, device: str):
        from ultralytics import YOLO

        self.model = YOLO(str(model_path))
        self.device = device

    def predict(self, image: ImageArray) -> list[Detection]:
        results = self.model.predict(
            image,
            verbose=False,
            device=self.device,
            iou=0.5,
        )
        if not results:
            return []

        boxes = results[0].boxes
        detections: list[Detection] = []
        for index in range(len(boxes)):
            bbox = boxes.xyxy[index].tolist()
            score = float(boxes.conf[index].item())
            class_id = int(boxes.cls[index].item())
            detections.append(Detection(bbox=bbox, score=score, class_id=class_id))
        return detections


class MeterReadingPipeline:
    def __init__(
        self,
        frame_model: ModelRunner,
        screen_model: ModelRunner,
        char_model: ModelRunner,
        *,
        frame_classes: list[ClassSpec],
        screen_classes: list[ClassSpec],
        char_classes: list[ClassSpec],
    ):
        self.frame_model = frame_model
        self.screen_model = screen_model
        self.char_model = char_model
        self.frame_classes = frame_classes
        self.screen_classes = screen_classes
        self.char_classes = char_classes

    @classmethod
    def from_config(cls, config: PipelineConfig) -> "MeterReadingPipeline":
        return cls(
            UltralyticsModel(config.model_paths["frame"], config.device),
            UltralyticsModel(config.model_paths["screen"], config.device),
            UltralyticsModel(config.model_paths["chars"], config.device),
            frame_classes=load_classes(config.class_paths["frame"]),
            screen_classes=load_classes(config.class_paths["screen"]),
            char_classes=load_classes(config.class_paths["chars"]),
        )

    def predict(self, image: ImageArray) -> dict:
        """执行仪表框、屏幕、字符三阶段检测，并组装最终读数。"""
        meters = row_major_sort(
            filter_detections(self.frame_model.predict(image), self.frame_classes)
        )
        output_meters: list[dict] = []
        flat_values: dict[str, str] = {}
        raw_values: dict[str, str] = {}

        for meter_index, meter in enumerate(meters, start=1):
            meter_crop = _crop(image, meter.bbox)
            # 模型2只在当前仪表框内检测屏幕，减少背景干扰。
            screens = row_major_sort(
                filter_detections(
                    self.screen_model.predict(meter_crop), self.screen_classes
                )
            )
            output_screens: list[dict] = []

            for screen_index, local_screen in enumerate(screens, start=1):
                screen_origin_x = meter.bbox[0] + local_screen.bbox[0]
                screen_origin_y = meter.bbox[1] + local_screen.bbox[1]
                screen = offset_detection(local_screen, meter.bbox[0], meter.bbox[1])
                screen_crop = _crop(meter_crop, local_screen.bbox)
                characters = filter_detections(
                    self.char_model.predict(screen_crop), self.char_classes
                )
                # values 是业务最终值，包含符号去重等防错；meter_values 保留原始组合，便于排查误检。
                values = assemble_character_values(characters)
                meter_values = assemble_character_values(
                    characters, deduplicate_symbols=False, remove_straddling=False
                )

                for value_index, value in enumerate(values, start=1):
                    key = f"{meter_index}-{screen_index}-{value_index}"
                    flat_values[key] = value.text
                for value_index, value in enumerate(meter_values, start=1):
                    key = f"{meter_index}-{screen_index}-{value_index}"
                    raw_values[key] = value.text
                output_values = [
                    _serialize_value_group(
                        value,
                        key=f"{meter_index}-{screen_index}-{value_index}",
                        index=value_index,
                        offset_x=screen_origin_x,
                        offset_y=screen_origin_y,
                    )
                    for value_index, value in enumerate(meter_values, start=1)
                ]

                output_screens.append(
                    {
                        "index": screen_index,
                        "bbox": _json_bbox(screen.bbox),
                        "score": screen.score,
                        "code": screen.code,
                        "values": output_values,
                    }
                )

            output_meters.append(
                {
                    "index": meter_index,
                    "bbox": _json_bbox(meter.bbox),
                    "score": meter.score,
                    "code": meter.code,
                    "screens": output_screens,
                }
            )

        return {
            "values": flat_values,
            "raw_values": raw_values,
            "meters": output_meters,
        }


def _crop(image: ImageArray, bbox: list[float]) -> ImageArray:
    height, width = image.shape[:2]
    x1, y1, x2, y2 = (int(round(value)) for value in bbox)
    x1 = max(0, min(width, x1))
    x2 = max(0, min(width, x2))
    y1 = max(0, min(height, y1))
    y2 = max(0, min(height, y2))
    return image[y1:y2, x1:x2].copy()


def _serialize_detection(detection: Detection) -> dict:
    return {
        "bbox": _json_bbox(detection.bbox),
        "score": detection.score,
        "class_id": detection.class_id,
        "code": detection.code,
    }


def _serialize_value_group(
    value: ValueGroup,
    *,
    key: str,
    index: int,
    offset_x: float,
    offset_y: float,
) -> dict:
    return {
        "index": index,
        "key": key,
        "text": value.text,
        "bbox": _json_bbox(offset_bbox(value.bbox, offset_x, offset_y)),
        "characters": [
            _serialize_detection(offset_detection(char, offset_x, offset_y))
            for char in value.characters
        ],
    }


def _json_bbox(bbox: list[float]) -> list[int | float]:
    result: list[int | float] = []
    for value in bbox:
        rounded = round(value)
        result.append(int(rounded) if abs(value - rounded) < 1e-6 else value)
    return result
