from __future__ import annotations

from dataclasses import dataclass
from statistics import median
from typing import Iterable


BBox = list[float]


@dataclass(frozen=True)
class ClassSpec:
    code: str
    score: float


@dataclass(frozen=True)
class Detection:
    bbox: BBox
    score: float
    class_id: int
    code: str | None = None

    @property
    def width(self) -> float:
        return max(0.0, self.bbox[2] - self.bbox[0])

    @property
    def height(self) -> float:
        return max(0.0, self.bbox[3] - self.bbox[1])

    @property
    def center_x(self) -> float:
        return (self.bbox[0] + self.bbox[2]) / 2

    @property
    def center_y(self) -> float:
        return (self.bbox[1] + self.bbox[3]) / 2


@dataclass(frozen=True)
class ValueGroup:
    text: str
    bbox: BBox
    characters: list[Detection]


def filter_detections(detections: Iterable[Detection], class_specs: list[ClassSpec]) -> list[Detection]:
    """按每个类别独立配置的置信度阈值过滤检测框。"""
    filtered: list[Detection] = []
    for detection in detections:
        if detection.class_id < 0 or detection.class_id >= len(class_specs):
            continue
        spec = class_specs[detection.class_id]
        if detection.score >= spec.score:
            filtered.append(
                Detection(
                    bbox=list(detection.bbox),
                    score=detection.score,
                    class_id=detection.class_id,
                    code=spec.code,
                )
            )
    return filtered


def row_major_sort(detections: Iterable[Detection]) -> list[Detection]:
    """按从上到下、同一行从左到右排序。"""
    rows = _group_rows(list(detections))
    ordered: list[Detection] = []
    for row in rows:
        ordered.extend(sorted(row, key=lambda detection: (detection.bbox[0], detection.center_x)))
    return ordered


def assemble_character_values(
    characters: Iterable[Detection],
    *,
    deduplicate_symbols: bool = True,
    remove_straddling: bool = True,
) -> list[ValueGroup]:
    """将字符框组合为读数；屏幕内按单列处理，每一行对应一个数值。"""
    values: list[ValueGroup] = []
    for row in _group_character_rows(list(characters)):
        row = sorted(row, key=lambda detection: (detection.bbox[0], detection.center_x))
        if not row:
            continue
        if remove_straddling:
            row = _remove_straddling_detections(row)
        if deduplicate_symbols:
            row = _deduplicate_adjacent_symbols(row)
        values.append(_build_value_group(row))
    return values


def offset_detection(detection: Detection, dx: float, dy: float) -> Detection:
    return Detection(
        bbox=offset_bbox(detection.bbox, dx, dy),
        score=detection.score,
        class_id=detection.class_id,
        code=detection.code,
    )


def offset_bbox(bbox: BBox, dx: float, dy: float) -> BBox:
    return [bbox[0] + dx, bbox[1] + dy, bbox[2] + dx, bbox[3] + dy]


def bbox_union(detections: Iterable[Detection]) -> BBox:
    boxes = [detection.bbox for detection in detections]
    return [
        min(box[0] for box in boxes),
        min(box[1] for box in boxes),
        max(box[2] for box in boxes),
        max(box[3] for box in boxes),
    ]


def normalize_code(code: str | None) -> str:
    if code is None or code == "none":
        return ""
    if code == "minus":
        return "-"
    if code == "dot":
        return "."
    return code


def _remove_straddling_detections(
    characters: list[Detection],
    x_overlap_threshold: float = 0.25,
) -> list[Detection]:
    """删除与左右相邻字符在x方向均有显著重叠的粘连检测框。"""
    if len(characters) < 3:
        return list(characters)

    result: list[Detection] = []
    for i, char in enumerate(characters):
        if i == 0 or i == len(characters) - 1:
            result.append(char)
            continue

        left_overlap = _x_overlap_ratio(char, characters[i - 1])
        right_overlap = _x_overlap_ratio(char, characters[i + 1])

        if left_overlap > x_overlap_threshold and right_overlap > x_overlap_threshold:
            continue

        result.append(char)

    return result


def _x_overlap_ratio(a: Detection, b: Detection) -> float:
    x_intersection = max(0.0, min(a.bbox[2], b.bbox[2]) - max(a.bbox[0], b.bbox[0]))
    if x_intersection <= 0:
        return 0.0
    x_union = max(a.bbox[2], b.bbox[2]) - min(a.bbox[0], b.bbox[0])
    if x_union <= 0:
        return 0.0
    return x_intersection / x_union


def _group_rows(detections: list[Detection]) -> list[list[Detection]]:
    if not detections:
        return []

    heights = [detection.height for detection in detections if detection.height > 0]
    row_threshold = (median(heights) if heights else 10.0) * 0.8
    rows: list[list[Detection]] = []

    for detection in sorted(detections, key=lambda item: (item.center_y, item.bbox[0])):
        matching_row = None
        for row in rows:
            row_center_y = sum(item.center_y for item in row) / len(row)
            if abs(detection.center_y - row_center_y) <= row_threshold:
                matching_row = row
                break
        if matching_row is None:
            rows.append([detection])
        else:
            matching_row.append(detection)

    rows.sort(key=lambda row: min(detection.center_y for detection in row))
    return rows


def _group_character_rows(detections: list[Detection]) -> list[list[Detection]]:
    # 小数点常在数字右下角，不能只按自身 y 中心分行；先用非小数点字符建行，再把小数点归入最近行。
    anchors = [detection for detection in detections if detection.code != "dot"]
    dots = [detection for detection in detections if detection.code == "dot"]
    if not anchors:
        return _group_rows(detections)

    rows = _group_rows(anchors)
    for dot in sorted(dots, key=lambda item: (item.bbox[0], item.center_y)):
        row = _nearest_character_row(dot, rows)
        row.append(dot)

    rows.sort(key=lambda row: min(detection.center_y for detection in row if detection.code != "dot"))
    return rows


def _nearest_character_row(dot: Detection, rows: list[list[Detection]]) -> list[Detection]:
    best_row = rows[0]
    best_distance = float("inf")
    for row in rows:
        anchors = [detection for detection in row if detection.code != "dot"]
        if not anchors:
            continue
        top = min(detection.bbox[1] for detection in anchors)
        bottom = max(detection.bbox[3] for detection in anchors)
        center_y = sum(detection.center_y for detection in anchors) / len(anchors)
        vertical_distance = 0.0 if top <= dot.center_y <= bottom else min(abs(dot.center_y - top), abs(dot.center_y - bottom))
        distance = vertical_distance + abs(dot.center_y - center_y) * 0.1
        if distance < best_distance:
            best_distance = distance
            best_row = row
    return best_row


def _deduplicate_adjacent_symbols(characters: list[Detection]) -> list[Detection]:
    # 防错逻辑：相邻多个负号或小数点通常是误检，只保留该连续段中置信度最高的一个。
    deduplicated: list[Detection] = []
    pending_symbol_run: list[Detection] = []

    for character in characters:
        if character.code in {"minus", "dot"}:
            if pending_symbol_run and pending_symbol_run[-1].code == character.code:
                pending_symbol_run.append(character)
            else:
                _flush_symbol_run(pending_symbol_run, deduplicated)
                pending_symbol_run = [character]
            continue

        _flush_symbol_run(pending_symbol_run, deduplicated)
        pending_symbol_run = []
        deduplicated.append(character)

    _flush_symbol_run(pending_symbol_run, deduplicated)
    return deduplicated


def _flush_symbol_run(pending_symbol_run: list[Detection], target: list[Detection]) -> None:
    if not pending_symbol_run:
        return
    target.append(max(pending_symbol_run, key=lambda detection: detection.score))


def _build_value_group(characters: list[Detection]) -> ValueGroup:
    return ValueGroup(
        text="".join(normalize_code(character.code) for character in characters),
        bbox=bbox_union(characters),
        characters=list(characters),
    )
