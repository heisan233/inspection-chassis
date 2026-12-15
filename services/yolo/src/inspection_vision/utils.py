from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import cv2
import numpy as np

if TYPE_CHECKING:
    from .config import PipelineConfig


BBox = list[int | float]


def draw_meter_readings(
    image: np.ndarray,
    result: dict[str, Any],
    *,
    meter_color: tuple[int, int, int] = (0, 0, 255),
    screen_color: tuple[int, int, int] = (0, 128, 0),
    key_color: tuple[int, int, int] = (0, 128, 255),
    text_color: tuple[int, int, int] = (255, 0, 0),
    line_width: int = 2,
) -> np.ndarray:
    """返回绘制后的图片副本；颜色参数遵循 OpenCV 的 BGR 顺序。"""
    annotated = image.copy()
    font_scale = _font_scale(annotated)
    text_thickness = max(1, line_width)

    for meter in result.get("meters", []):
        meter_bbox = _normalize_bbox(meter.get("bbox"))
        if meter_bbox is not None:
            cv2.rectangle(
                annotated,
                (meter_bbox[0], meter_bbox[1]),
                (meter_bbox[2], meter_bbox[3]),
                meter_color,
                line_width,
                lineType=cv2.LINE_AA,
            )

        for screen in meter.get("screens", []):
            screen_bbox = _normalize_bbox(screen.get("bbox"))
            if screen_bbox is None:
                continue
            cv2.rectangle(
                annotated,
                (screen_bbox[0], screen_bbox[1]),
                (screen_bbox[2], screen_bbox[3]),
                screen_color,
                line_width,
                lineType=cv2.LINE_AA,
            )

            label_items = _screen_label_items(screen, result)
            if label_items:
                _draw_label_above(annotated, screen_bbox, label_items, font_scale, text_thickness, key_color, text_color)

    return annotated


def save_meter_reading_overlay(
    image: np.ndarray,
    result: dict[str, Any],
    output_path: str | Path,
    **kwargs: Any,
) -> np.ndarray:
    annotated = draw_meter_readings(image, result, **kwargs)
    if not cv2.imwrite(str(output_path), annotated):
        raise OSError(f"标注图片保存失败: {output_path}")
    return annotated


def save_results(
    config: PipelineConfig,
    image: np.ndarray,
    result: dict[str, Any],
    image_ext: str = ".jpg"
) -> dict[str, str]:
    artifacts = {}
    now = datetime.now()
    date_dir = now.strftime("%Y%m%d")
    filename = now.strftime("%Y%m%d%H%M%S%f")

    if config.save_raw_image:
        raw_dir = config.raw_image_dir / date_dir
        raw_dir.mkdir(parents=True, exist_ok=True)
        raw_path = raw_dir / f"{filename}_raw{image_ext}"
        if not cv2.imwrite(str(raw_path), image):
            raise OSError(f"原图保存失败: {raw_path}")
        artifacts["raw"] = str(raw_path.relative_to(config.raw_image_dir.parent))

    if config.save_detected_image:
        detected_dir = config.detected_image_dir / date_dir
        detected_dir.mkdir(parents=True, exist_ok=True)
        detected_path = detected_dir / f"{filename}_detected{image_ext}"
        save_meter_reading_overlay(image, result, detected_path)
        artifacts["detected"] = str(detected_path.relative_to(config.detected_image_dir.parent))

    if config.save_detected_data:
        data_dir = config.detected_data_dir / date_dir
        data_dir.mkdir(parents=True, exist_ok=True)
        data_path = data_dir / f"{filename}_data.json"
        data_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        artifacts["data"] = str(data_path.relative_to(config.detected_data_dir.parent))
    return artifacts


def _screen_label_items(screen: dict[str, Any], result: dict[str, Any]) -> list[tuple[str, str]]:
    # 绘制时优先使用顶层 values 中的防错后结果；嵌套 values 只作为兜底和调试明细。
    items = []
    final_values = result.get("values", {})
    for value in screen.get("values", []):
        key = str(value.get("key", ""))
        text = str(final_values.get(key, value.get("text", "")))
        if not text:
            if _is_all_none(value):
                items.append((key, "---"))
            continue
        items.append((key, text))
    return items


def _is_all_none(value: dict[str, Any]) -> bool:
    characters = value.get("characters", [])
    return bool(characters) and all(c.get("code") == "none" for c in characters)


def _draw_label_above(
    image: np.ndarray,
    bbox: tuple[int, int, int, int],
    label_items: list[tuple[str, str]],
    font_scale: float,
    text_thickness: int,
    key_color: tuple[int, int, int],
    text_color: tuple[int, int, int],
) -> None:
    x1, y1, _, _ = bbox
    label_size, baseline = cv2.getTextSize(_label_text(label_items), cv2.FONT_HERSHEY_SIMPLEX, font_scale, text_thickness)
    label_y = max(label_size[1] + baseline, y1 - 4)
    x = x1
    for index, (key, value) in enumerate(label_items):
        if index > 0:
            x = _draw_text(image, x, label_y, " | ", font_scale, text_thickness, text_color)
        # if key:
        #     x = _draw_text(image, x, label_y, f"{key}: ", font_scale, text_thickness, key_color)
        x = _draw_text(image, x, label_y, value, font_scale, text_thickness, text_color)


def _draw_text(
    image: np.ndarray,
    x: int,
    y: int,
    text: str,
    font_scale: float,
    text_thickness: int,
    color: tuple[int, int, int],
) -> int:
    cv2.putText(
        image,
        text,
        (x, y),
        cv2.FONT_HERSHEY_SIMPLEX,
        font_scale,
        color,
        text_thickness,
        lineType=cv2.LINE_AA,
    )
    size, _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, font_scale, text_thickness)
    return x + size[0]


def _label_text(label_items: list[tuple[str, str]]) -> str:
    parts = []
    for key, value in label_items:
        parts.append(f"{key}: {value}" if key else value)
    return " | ".join(parts)


def _font_scale(image: np.ndarray) -> float:
    height, width = image.shape[:2]
    return max(0.45, min(height, width) / 900)


def _normalize_bbox(value: Any) -> tuple[int, int, int, int] | None:
    if not isinstance(value, list | tuple) or len(value) != 4:
        return None
    x1, y1, x2, y2 = (int(round(float(item))) for item in value)
    return x1, y1, x2, y2
