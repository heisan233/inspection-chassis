"""模型客户端封装。"""

import zmq

from inspection_robot.app_logger import logger
from inspection_robot.config import ZMQ_RECV_TIMEOUT_MS
from inspection_robot.interface import (
    InspectionResponseData,
    MeterResponse,
    MeterTarget,
    MeterTargetResponse,
)


class _VMJsonClient:
    """通过 ZMQ JSON 协议调用 VM 模型服务。"""

    def __init__(self, address: str):
        self.address = address
        self.context = zmq.Context()
        self.socket = self._create_socket()

    def _create_socket(self):
        self.socket = self.context.socket(zmq.REQ)
        self.socket.setsockopt(zmq.RCVTIMEO, ZMQ_RECV_TIMEOUT_MS)
        self.socket.connect(self.address)
        return self.socket

    def _reset_socket(self):
        self.socket.close(0)
        self.socket = self._create_socket()

    def _request(self, image_base64: str, **payload):
        self.socket.send_json({"image": image_base64, **payload})
        try:
            return self.socket.recv_json()
        except zmq.Again:
            logger.warning("ZMQ 请求超时，已重置 socket")
            self._reset_socket()
            return None

    def close(self):
        self.socket.close(0)
        self.context.term()


class VMModelClient(_VMJsonClient):
    """通过 ZMQ JSON 协议调用 VM 模型服务。"""

    def infer(
        self,
        image_base64: str,
        *,
        preset_point: str | None = None,
    ) -> list[InspectionResponseData]:
        payload = {}
        if preset_point is not None:
            payload["preset_point"] = preset_point

        response = self._request(image_base64, **payload)
        try:
            meter_response = MeterResponse.model_validate(response)
        except Exception:
            logger.warning(f"响应内容解析失败：{response}")
            return []

        return [
            InspectionResponseData(position=item.position, value=item.value)
            for item in meter_response.data
        ]


class VMLocatorClient(_VMJsonClient):
    """定位模型客户端，只返回表头像素 bbox，不负责读数。"""

    def locate(self, image_base64: str) -> list[MeterTarget]:
        response = self._request(image_base64)
        try:
            target_response = MeterTargetResponse.model_validate(response)
        except Exception:
            logger.warning(f"响应内容解析失败：{response}")
            return []

        return [
            MeterTarget(
                bbox=item.bbox,
            )
            for item in target_response.data
        ]


class VMReaderClient(_VMJsonClient):
    """读数模型客户端，默认读取当前居中表头的第一个结果。"""

    def read(self, image_base64: str) -> InspectionResponseData | None:
        response = self._request(image_base64)
        try:
            meter_response = MeterResponse.model_validate(response)
        except Exception:
            logger.warning(f"响应内容解析失败：{response}")
            return None

        if not meter_response.data:
            return None

        item = meter_response.data[0]
        return InspectionResponseData(
            position=item.position,
            value=item.value,
            bbox=item.bbox,
        )
