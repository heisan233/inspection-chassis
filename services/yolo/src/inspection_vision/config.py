from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .postprocess import ClassSpec


@dataclass(frozen=True)
class PipelineConfig:
    model_paths: dict[str, Path]
    class_paths: dict[str, Path]
    device: str
    save_raw_image: bool
    save_detected_image: bool
    save_detected_data: bool
    raw_image_dir: Path
    detected_image_dir: Path
    detected_data_dir: Path


def load_classes(path: str | Path) -> list[ClassSpec]:
    """加载类别配置，数组下标即 YOLO class_id。"""
    class_path = Path(path)
    data = json.loads(class_path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError(f"{class_path} must contain a JSON array")

    specs: list[ClassSpec] = []
    for index, item in enumerate(data):
        if not isinstance(item, dict) or "code" not in item or "score" not in item:
            raise ValueError(f"{class_path} item {index} must contain code and score")
        specs.append(ClassSpec(code=str(item["code"]), score=float(item["score"])))
    return specs


def load_pipeline_config(path: str | Path) -> PipelineConfig:
    config_path = Path(path)
    raw = _parse_two_level_yaml(config_path.read_text(encoding="utf-8"))
    root = config_path.parent

    model_paths = _resolve_paths(root, raw.get("models", {}))
    class_paths = _resolve_paths(root, raw.get("classes", {}))
    output = raw.get("output", {})
    runtime = raw.get("runtime", {})
    for section_name, section in [("models", model_paths), ("classes", class_paths)]:
        missing = {"frame", "screen", "chars"} - set(section)
        if missing:
            raise ValueError(f"{config_path} missing {section_name}: {', '.join(sorted(missing))}")

    return PipelineConfig(
        model_paths=model_paths,
        class_paths=class_paths,
        device=str(runtime.get("device", "cuda:0")),
        save_raw_image=_parse_bool(output.get("save_raw_image", "false")),
        save_detected_image=_parse_bool(output.get("save_detected_image", "false")),
        save_detected_data=_parse_bool(output.get("save_detected_data", "false")),
        raw_image_dir=_resolve_path(root, output.get("raw_image_dir", "../result/raw")),
        detected_image_dir=_resolve_path(root, output.get("detected_image_dir", "../result/detected")),
        detected_data_dir=_resolve_path(root, output.get("detected_data_dir", "../result/data")),
    )


def _resolve_paths(root: Path, values: dict[str, str]) -> dict[str, Path]:
    resolved: dict[str, Path] = {}
    for key, value in values.items():
        resolved[key] = _resolve_path(root, value)
    return resolved


def _resolve_path(root: Path, value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else root / path


def _parse_bool(value: str) -> bool:
    normalized = str(value).strip().lower()
    if normalized in {"true", "1", "yes", "y", "on"}:
        return True
    if normalized in {"false", "0", "no", "n", "off"}:
        return False
    raise ValueError(f"Invalid boolean value: {value}")


def _parse_two_level_yaml(text: str) -> dict[str, dict[str, str]]:
    """解析项目当前使用的两层 YAML 子集，避免为简单配置额外引入依赖。"""
    result: dict[str, dict[str, str]] = {}
    current_section: str | None = None
    for line_number, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if not line.startswith(" ") and stripped.endswith(":"):
            current_section = stripped[:-1]
            result[current_section] = {}
            continue
        if current_section is None or ":" not in stripped:
            raise ValueError(f"Unsupported config syntax on line {line_number}")
        key, value = stripped.split(":", 1)
        result[current_section][key.strip()] = value.strip().strip("'\"")
    return result
