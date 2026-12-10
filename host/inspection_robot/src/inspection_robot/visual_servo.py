"""视觉伺服闭环控制。"""

from __future__ import annotations

from dataclasses import dataclass
import struct
import time

from inspection_robot.app_logger import logger
from inspection_robot.config import HIK_CONFIG
from inspection_robot.interface import MeterTarget, SnapshotResult
from inspection_robot.utils import image_bytes_to_base64


@dataclass(frozen=True)
class VisualServoConfig:
    image_width: int = 1920
    image_height: int = 1080
    center_tolerance_ratio: float = 0.04
    target_area_min: float = 0.20
    target_area_max: float = 0.35
    max_iterations: int = 8
    pan_step_degrees: float = 0.5
    tilt_step_degrees: float = 0.4
    zoom_step: float = 0.5
    min_zoom: float = 1.0
    max_zoom: float = 20.0
    settle_seconds: float = 0.8


def image_size_from_bytes(image_bytes: bytes) -> tuple[int, int] | None:
    """读取 PNG/JPEG 图片尺寸；未知格式返回 None。"""
    if image_bytes.startswith(b"\x89PNG\r\n\x1a\n") and len(image_bytes) >= 24:
        width, height = struct.unpack(">II", image_bytes[16:24])
        return width, height

    if not image_bytes.startswith(b"\xff\xd8"):
        return None

    offset = 2
    while offset + 9 < len(image_bytes):
        if image_bytes[offset] != 0xFF:
            offset += 1
            continue

        marker = image_bytes[offset + 1]
        offset += 2
        if marker in {0xD8, 0xD9}:
            continue

        segment_length = int.from_bytes(image_bytes[offset : offset + 2], "big")
        if segment_length < 2:
            return None

        if marker in {
            0xC0,
            0xC1,
            0xC2,
            0xC3,
            0xC5,
            0xC6,
            0xC7,
            0xC9,
            0xCA,
            0xCB,
            0xCD,
            0xCE,
            0xCF,
        }:
            height = int.from_bytes(image_bytes[offset + 3 : offset + 5], "big")
            width = int.from_bytes(image_bytes[offset + 5 : offset + 7], "big")
            return width, height

        offset += segment_length

    return None


def sort_targets(targets: list[MeterTarget]) -> list[MeterTarget]:
    """按画面中从上到下、从左到右的顺序巡检。"""
    return sorted(targets, key=lambda target: (target.bbox[1], target.bbox[0]))


def choose_center_target(targets: list[MeterTarget], width: int, height: int):
    if not targets:
        return None

    image_cx = width / 2
    image_cy = height / 2
    return min(
        targets,
        key=lambda target: (
            ((target.bbox[0] + target.bbox[2]) / 2 - image_cx) ** 2
            + ((target.bbox[1] + target.bbox[3]) / 2 - image_cy) ** 2
        ),
    )


def target_is_framed(
    target: MeterTarget,
    width: int,
    height: int,
    config: VisualServoConfig,
) -> bool:
    x1, y1, x2, y2 = target.bbox
    box_cx = (x1 + x2) / 2
    box_cy = (y1 + y2) / 2
    area_ratio = ((x2 - x1) * (y2 - y1)) / (width * height)
    tolerance_x = width * config.center_tolerance_ratio
    tolerance_y = height * config.center_tolerance_ratio

    return (
        abs(box_cx - width / 2) <= tolerance_x
        and abs(box_cy - height / 2) <= tolerance_y
        and config.target_area_min <= area_ratio <= config.target_area_max
    )


def adjust_ptz_for_target(
    ptz,
    target: MeterTarget,
    width: int,
    height: int,
    config: VisualServoConfig,
) -> bool:
    current_x, current_y, current_zoom = ptz.query_position()
    if current_x is None or current_y is None or current_zoom is None:
        logger.warning("无法回读云台位置，跳过本轮视觉伺服调整")
        return False

    x1, y1, x2, y2 = target.bbox
    box_cx = (x1 + x2) / 2
    box_cy = (y1 + y2) / 2
    area_ratio = ((x2 - x1) * (y2 - y1)) / (width * height)

    pan_delta = config.pan_step_degrees * ((box_cx - width / 2) / (width / 2))
    tilt_delta = config.tilt_step_degrees * ((box_cy - height / 2) / (height / 2))
    zoom_delta = 0.0
    if area_ratio < config.target_area_min:
        zoom_delta = config.zoom_step
    elif area_ratio > config.target_area_max:
        zoom_delta = -config.zoom_step

    next_zoom = min(max(current_zoom + zoom_delta, config.min_zoom), config.max_zoom)
    ptz.set_position(current_x + pan_delta, current_y + tilt_delta, next_zoom)
    return True


def center_target(cam, ptz, locator, target: MeterTarget, config=None) -> SnapshotResult | None:
    """将目标表头闭环调整到画面中心并返回最终快照。"""
    config = config or VisualServoConfig()
    last_snapshot = None
    current_target = target

    for _ in range(config.max_iterations):
        snapshot = cam.get_snapshot(HIK_CONFIG.CHANNEL, 1)
        if snapshot is None:
            return last_snapshot

        last_snapshot = snapshot
        width, height = image_size_from_bytes(snapshot.content) or (
            config.image_width,
            config.image_height,
        )

        image_b64 = image_bytes_to_base64(snapshot.content)
        targets = locator.locate(image_b64)
        current_target = choose_center_target(targets, width, height) or current_target
        if current_target is None:
            return last_snapshot

        if target_is_framed(current_target, width, height, config):
            return last_snapshot

        if not adjust_ptz_for_target(ptz, current_target, width, height, config):
            return last_snapshot

        time.sleep(config.settle_seconds)

    return last_snapshot
