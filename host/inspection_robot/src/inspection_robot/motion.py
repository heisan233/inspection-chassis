"""运动控制编排入口。

该模块负责读取导航点 YAML 配置，并按照配置驱动整套巡检流程：
1. 遍历每个导航点，先执行导航。
2. 进入该导航点下的预置点列表，逐个执行升降控制。
3. 通过 ZMQ REQ/REP 向检测服务发送预置点名称，请求检测结果。
4. 收集并返回每个导航点、预置点对应的检测响应。
"""

from __future__ import annotations

from pathlib import Path

import yaml
import zmq
from pydantic import BaseModel, Field

from inspection_robot.config import ZMQ_RECV_TIMEOUT_MS

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent / "resource" / "app.yaml"
DEFAULT_ZMQ_ADDRESS = "tcp://127.0.0.1:8091"


class Position(BaseModel):
    x: float
    y: float
    z: float


class Orientation(BaseModel):
    x: float
    y: float
    z: float
    w: float


class MotionPreset(BaseModel):
    name: str
    lift_height: float


class NavigationPoint(BaseModel):
    name: str
    position: Position
    orientation: Orientation
    presets: list[MotionPreset] = Field(default_factory=list)


class MotionConfig(BaseModel):
    navigation_points: list[NavigationPoint] = Field(default_factory=list)


class InspectionResponseData(BaseModel):
    position: str | None = None
    value: float | None = None


class InspectionResponse(BaseModel):
    code: int
    data: list[InspectionResponseData] = Field(default_factory=list)
    message: str = ""


def load_motion_config(config_path: str | Path = DEFAULT_CONFIG_PATH) -> MotionConfig:
    path = Path(config_path)
    yaml_text = path.read_text(encoding="utf-8")
    config_data = yaml.safe_load(yaml_text) or {}
    return MotionConfig.model_validate(config_data)


def navigate_to(position: Position, orientation: Orientation) -> None:
    """导航到目标点位，需完善具体逻辑。"""
    pass


def control_lift(lift_height: float) -> None:
    """控制升降高度，需完善具体逻辑。"""
    pass


def _normalize_req_address(address: str) -> str:
    if address.startswith("tcp://*:"):
        return address.replace("tcp://*:", "tcp://127.0.0.1:", 1)
    return address


def request_inspection(socket: zmq.Socket, preset_name: str) -> InspectionResponse:
    socket.send_json({"preset_point": preset_name})
    try:
        response_data = socket.recv_json()
    except zmq.Again:
        logger.warning(f"巡检请求超时: {preset_name}")
        return InspectionResponse(code=1, data=[], message="request timeout")
    return InspectionResponse.model_validate(response_data)


def run_motion_loop(
    config: MotionConfig,
    socket: zmq.Socket,
) -> list[tuple[str, str, InspectionResponse]]:
    responses: list[tuple[str, str, InspectionResponse]] = []

    for point in config.navigation_points:
        navigate_to(point.position, point.orientation)
        for preset in point.presets:
            control_lift(preset.lift_height)
            response = request_inspection(socket, preset.name)
            responses.append((point.name, preset.name, response))

    return responses


def create_req_socket(
    zmq_address: str = DEFAULT_ZMQ_ADDRESS,
) -> tuple[zmq.Context, zmq.Socket]:
    context = zmq.Context()
    socket = context.socket(zmq.REQ)
    socket.setsockopt(zmq.RCVTIMEO, ZMQ_RECV_TIMEOUT_MS)
    socket.connect(_normalize_req_address(zmq_address))
    return context, socket


def launch(
    config_path: str | Path = DEFAULT_CONFIG_PATH,
    zmq_address: str = DEFAULT_ZMQ_ADDRESS,
):
    config = load_motion_config(config_path)
    context, socket = create_req_socket(zmq_address)
    try:
        return run_motion_loop(config, socket)
    finally:
        socket.close()
        context.term()


if __name__ == "__main__":
    launch()
