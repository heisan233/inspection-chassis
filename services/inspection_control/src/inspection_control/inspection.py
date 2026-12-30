import base64
import logging
import os
import time
from datetime import datetime

import cv2
import numpy as np
from pydantic import ValidationError

from common.protocols import ServiceError, request
from common.schema import InspectionRequest
from common.settings import read_yaml

logger = logging.getLogger(__name__)


def rotate(photo, degrees):
    image = cv2.imdecode(np.frombuffer(photo, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ServiceError("camera", "相机返回无效图像")
    if not degrees:
        return photo
    if degrees % 90 == 0:
        rotated = np.rot90(image, -int(degrees / 90))
    else:
        height, width = image.shape[:2]
        matrix = cv2.getRotationMatrix2D((width / 2, height / 2), -degrees, 1)
        rotated = cv2.warpAffine(image, matrix, (width, height))
    ok, encoded = cv2.imencode(".png", rotated)
    if not ok:
        raise ServiceError("camera", "图像编码失败")
    return encoded.tobytes()


class Inspection:
    def __init__(self, settings, camera, *, enabled=False):
        self.settings = settings
        self.camera = camera
        self.enabled = enabled
        self.rotation = read_yaml(settings.site_dir / "camera.yaml")["image_rotation"]

    def vision(self, payload, timeout):
        try:
            return request(self.settings.app["vision_endpoint"], payload, timeout)
        except ServiceError as exc:
            raise ServiceError("vision_" + exc.kind, str(exc)) from exc

    def process(self, payload):
        started = time.monotonic()
        reply = {"code": 1, "data": [], "message": ""}
        try:
            req = InspectionRequest.model_validate(payload)
            reply.update(
                task_id=req.task_id, request_id=req.request_id, preset_point=req.preset_point
            )
            if req.action == "health":
                self.vision({"action": "hardware_self_test"}, 3000)
                self.camera.check()
                reply.update(presets=sorted(self.camera.presets), camera_enabled=self.enabled)
            elif not self.enabled:
                raise ServiceError("disabled", "尚未启用云台动作")
            elif req.action == "hardware_self_test":
                reply["message"] = f"硬件自检完成: {self.camera.self_test()}"
            else:
                if not req.preset_point.strip():
                    raise ServiceError("preset", "缺少预置点名称")
                photo = self.camera.capture(req.preset_point, req.camera)
                if self.settings.app["save_raw_image"] or os.getenv("INSPECTION_KEEP_PHOTOS") == "true":
                    folder = (
                        self.settings.data
                        / "images"
                        / datetime.now().strftime("%Y%m%d")
                        / req.task_id
                    )
                    folder.mkdir(parents=True, exist_ok=True)
                    path = folder / f"{req.request_id}_raw.jpg"
                    path.write_bytes(photo)
                    reply["raw_image"] = str(path.relative_to(self.settings.data))
                image = rotate(photo, self.rotation.get(req.preset_point, 0))
                payload_vision = {
                    "action": "inspect",
                    "image": base64.b64encode(image).decode(),
                    "task_id": req.task_id,
                    "request_id": req.request_id,
                    "preset_point": req.preset_point,
                }
                for attempt in range(2):
                    try:
                        upstream = self.vision(
                            payload_vision, self.settings.app["vision_timeout_ms"]
                        )
                        break
                    except ServiceError as exc:
                        if attempt or exc.kind != "vision_timeout":
                            raise
                        logger.warning("视觉响应超时，仅重发图片 request=%s", req.request_id)
                reply.update(
                    data=upstream["data"],
                    vision_ms=upstream.get("elapsed_ms"),
                    artifacts=upstream.get("artifacts", {}),
                )
            reply["code"] = 0
        except ValidationError:
            reply.update(error="request", message="请求参数无效")
        except ServiceError as exc:
            reply.update(error=exc.kind, message=str(exc))
        except Exception:
            logger.exception("相机或本地文件操作失败")
            reply.update(error="device", message="相机、串口或存储异常")
        reply["elapsed_ms"] = round((time.monotonic() - started) * 1000, 2)
        if not isinstance(payload, dict) or payload.get("action") != "health" or reply["code"]:
            logger.info("巡检响应 %s", reply)
        return reply
