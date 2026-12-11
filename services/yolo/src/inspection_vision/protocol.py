from __future__ import annotations

import base64
import binascii
from typing import Any

import cv2
import numpy as np


def decode_base64_image(encoded: str) -> np.ndarray:
    """Decode the JSON protocol's Base64 image into an OpenCV BGR array."""
    if not isinstance(encoded, str) or not encoded.strip():
        raise ValueError("request.image must be a non-empty Base64 string")

    value = encoded.strip()
    if value.startswith("data:"):
        _, separator, value = value.partition(",")
        if not separator:
            raise ValueError("invalid image data URL")

    try:
        image_bytes = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("request.image is not valid Base64") from exc

    image = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("request.image does not contain a readable image")
    return image


def result_to_response_data(result: dict[str, Any]) -> list[dict[str, Any]]:
    """Convert the pipeline tree to the server-master MeterResponse item shape."""
    bboxes = _value_bboxes(result)
    data: list[dict[str, Any]] = []
    for position, text in result.get("values", {}).items():
        data.append(
            {
                "position": str(position),
                "value": text_to_float(text),
                "bbox": bboxes.get(str(position)),
            }
        )
    return data


def text_to_float(value: Any) -> float | None:
    if not isinstance(value, str) or not value.strip():
        return None
    cleaned = value.strip().rstrip(".")
    if not cleaned or cleaned in {"-", "."}:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _value_bboxes(result: dict[str, Any]) -> dict[str, list[float]]:
    bboxes: dict[str, list[float]] = {}
    for meter in result.get("meters", []):
        for screen in meter.get("screens", []):
            for value in screen.get("values", []):
                key = value.get("key")
                bbox = value.get("bbox")
                if key is not None and isinstance(bbox, list) and len(bbox) == 4:
                    bboxes[str(key)] = bbox
    return bboxes

