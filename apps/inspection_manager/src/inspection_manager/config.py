from pydantic import BaseModel, ConfigDict, Field

from common.settings import identifier, read_yaml
from common.schema import CameraOptions


class Coordinate(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    x: float
    y: float
    z: float


class Orientation(Coordinate):
    w: float


class Preset(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    name: str
    lift_height: float = Field(strict=True)
    camera: CameraOptions | None = None


class Point(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    position: Coordinate
    orientation: Orientation
    presets: list[Preset] = Field(default_factory=list)


class Route(BaseModel):
    navigation_points: list[Point] = Field(min_length=1)


def load_path(settings):
    return validate_points(settings, read_yaml(settings.site_dir / "routes.yaml"))


def validate_points(settings, route):
    points = Route.model_validate(route).navigation_points
    lift = settings.hardware["lift"]
    if (
        not -0.995 <= lift["top"] < lift["home"] <= 0.005
        or not lift["top"] <= lift["travel"] <= lift["home"]
    ):
        raise ValueError("升降机行程配置无效")
    if len({point.name for point in points}) != len(points):
        raise ValueError("导航点重名")
    for point in points:
        identifier(point.name)
        if not 0.99 <= sum(x*x for x in point.orientation.model_dump().values()) ** 0.5 <= 1.01:
            raise ValueError(f"导航点 {point.name} 方向无效")
        if len({preset.name for preset in point.presets}) != len(point.presets):
            raise ValueError(f"点位 {point.name} 的预置点重名")
        for preset in point.presets:
            identifier(preset.name)
            if any(key in preset.name for key in ("/", "\\")) or preset.name in (".", ".."):
                raise ValueError("预置点名称不能是路径")
            if not lift["top"] <= preset.lift_height <= lift["home"]:
                raise ValueError(f"预置点 {preset.name} 超出行程")
    return points
