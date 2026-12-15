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
    name: str
    lift_height: float
    camera: CameraOptions | None = None


class Point(BaseModel):
    name: str
    position: Coordinate
    orientation: Orientation
    presets: list[Preset] = Field(default_factory=list)


class Route(BaseModel):
    navigation_points: list[Point] = Field(min_length=1)


def load_path(settings):
    points = Route.model_validate(read_yaml(settings.site_dir / "routes.yaml")).navigation_points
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
        for preset in point.presets:
            identifier(preset.name)
            if not lift["top"] <= preset.lift_height <= lift["home"]:
                raise ValueError(f"预置点 {preset.name} 超出行程")
    return points
