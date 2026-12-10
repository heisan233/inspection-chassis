from dataclasses import dataclass, field
from pydantic import BaseModel, Field
from enum import Enum


class DetectMode(str, Enum):
    NONE = ""
    VM = "VM"
    VISION = "VISION"


class RequestAction(str, Enum):
    INSPECT = "inspect"
    HARDWARE_SELF_TEST = "hardware_self_test"


@dataclass(frozen=True)
class CameraFocusConfig:
    style: str
    limited: int


@dataclass(frozen=True)
class CameraColorConfig:
    brightness: int
    contrast: int
    saturation: int


@dataclass(frozen=True)
class CameraConfig:
    focus: CameraFocusConfig | None = None
    color: CameraColorConfig | None = None

    def __post_init__(self):
        if isinstance(self.focus, dict):
            object.__setattr__(self, "focus", CameraFocusConfig(**self.focus))
        if isinstance(self.color, dict):
            object.__setattr__(self, "color", CameraColorConfig(**self.color))


@dataclass(frozen=True)
class InspectionRequest:
    action: str = RequestAction.INSPECT.value
    # inspection_point: str
    preset_point: str = ""
    detect_mode: str = DetectMode.NONE.value
    camera: CameraConfig | None = None
    visual_servo: bool = False

    def __post_init__(self):
        if isinstance(self.camera, dict):
            object.__setattr__(self, "camera", CameraConfig(**self.camera))


@dataclass(frozen=True)
class SnapshotResult:
    content: bytes
    content_type: str | None = None


@dataclass(frozen=True)
class InspectionResponseData:
    position: str | None = None
    value: float | None = None
    bbox: list[float] | None = None


@dataclass(frozen=True)
class MeterTarget:
    bbox: list[float] | None = None


@dataclass(frozen=True)
class InspectionResponse:
    code: int
    data: list[InspectionResponseData] = field(default_factory=list)
    message: str = ""


class MeterItem(BaseModel):
    """单个仪表检测数据"""

    position: str = Field(description="物理位置标签")
    value: float | None = Field(description="表头显示的数值")
    bbox: list[float] | None = Field(default=None, description="表头边界框")
    # scope: list[float] = Field(description="量程范围 [最小值, 最大值]", min_length=2, max_length=2, default=[])


class MeterResponse(BaseModel):
    """仪表检测响应数据"""

    data: list[MeterItem] = Field(description="检测到的仪表列表")


class MeterTargetItem(BaseModel):
    """单个仪表定位结果，bbox 为像素坐标 [x1, y1, x2, y2]。"""

    bbox: list[float] = Field(description="表头边界框", min_length=4, max_length=4)


class MeterTargetResponse(BaseModel):
    """仪表定位响应数据"""

    data: list[MeterTargetItem] = Field(description="检测到的仪表定位列表")
