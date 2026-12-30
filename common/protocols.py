import math

import zmq


class ServiceError(RuntimeError):
    def __init__(self, kind, message, *, raw_image=None):
        self.raw_image = raw_image
        self.kind = kind
        super().__init__(message)


def request(address, payload, timeout_ms):
    with zmq.Context.instance().socket(zmq.REQ) as socket:
        socket.linger = 0
        socket.sndtimeo = timeout_ms
        socket.rcvtimeo = timeout_ms
        socket.connect(address)
        try:
            socket.send_json(payload)
            reply = socket.recv_json()
        except zmq.Again as exc:
            raise ServiceError("timeout", f"{address} 请求超时") from exc
        except ValueError as exc:
            raise ServiceError("protocol", "无效的 JSON 响应") from exc
    if not isinstance(reply, dict) or type(reply.get("code")) is not int:
        raise ServiceError("protocol", "响应缺少 code")
    for field in ("task_id", "request_id", "preset_point"):
        if field in payload and field in reply and reply[field] != payload[field]:
            raise ServiceError("protocol", f"{field} 不匹配")
    if reply["code"] != 0:
        raise ServiceError(reply.get("error", "upstream"), reply.get("message", "服务调用失败"),
                           raw_image=reply.get("raw_image"))
    if payload.get("action") == "inspect":
        validate_readings(reply.get("data"))
    return reply


def validate_readings(items):
    if not isinstance(items, list):
        raise ServiceError("protocol", "识别结果不是列表")
    for item in items:
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("position"), str)
            or "value" not in item
        ):
            raise ServiceError("protocol", "识别结果缺少 position 或 value")
        value = item["value"]
        if value is not None and (type(value) not in (int, float) or not math.isfinite(value)):
            raise ServiceError("protocol", "读数不是有限数值")
