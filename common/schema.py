from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field


class Focus(BaseModel):
    style: Literal["AUTO", "MANUAL", "SEMIAUTOMATIC"]
    limited: int = Field(ge=0, le=65535)


class Color(BaseModel):
    brightness: int = Field(ge=0, le=100)
    contrast: int = Field(ge=0, le=100)
    saturation: int = Field(ge=0, le=100)


class CameraOptions(BaseModel):
    focus: Focus | None = None
    color: Color | None = None


class InspectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["health", "hardware_self_test", "inspect"] = "inspect"
    preset_point: str = Field(default="", max_length=80)
    detect_mode: Literal["", "VISION", "VM"] = "VISION"
    visual_servo: Literal[False] = False
    camera: CameraOptions | None = None
    task_id: str = Field(default="manual", pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    request_id: str = Field(default_factory=lambda: uuid4().hex, pattern=r"^[a-zA-Z0-9_-]{1,80}$")
