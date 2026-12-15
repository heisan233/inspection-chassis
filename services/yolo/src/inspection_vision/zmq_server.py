from __future__ import annotations

import argparse
import logging
import time
from typing import Any

from .config import PipelineConfig, load_pipeline_config
from .pipeline import MeterReadingPipeline
from .protocol import decode_base64_image, result_to_response_data
from .utils import save_results


LOGGER = logging.getLogger("inspection_vision.zmq_server")
REQUEST_FIELDS = frozenset({"action", "image", "preset_point", "task_id", "request_id"})


class RequestProcessor:
    def __init__(self, config: PipelineConfig, pipeline: MeterReadingPipeline):
        self.config = config
        self.pipeline = pipeline

    def process(self, request: Any) -> dict[str, Any]:
        if not isinstance(request, dict):
            return _error_response("request must be a JSON object")

        for field in request:
            if field not in REQUEST_FIELDS:
                return _error_response(f"unsupported request field: {field}")

        action = request.get("action", "inspect")
        if action == "hardware_self_test":
            return {
                "code": 0,
                "message": "vision service ready",
                "data": [],
                "device": self.config.device,
            }
        if action != "inspect":
            return _error_response(f"unsupported action: {action}")

        started = time.perf_counter()
        try:
            image = decode_base64_image(request.get("image"))
            result = self.pipeline.predict(image)
            artifacts = save_results(self.config, image, result)
        except ValueError as exc:
            return _error_response(str(exc))
        except Exception as exc:
            LOGGER.exception("image inference failed")
            return _error_response(str(exc))

        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        metadata = {key: request[key] for key in ("task_id", "request_id") if key in request}
        if metadata:
            metadata["artifacts"] = artifacts
            LOGGER.info(
                "task=%r request=%r elapsed_ms=%s",
                request.get("task_id"), request.get("request_id"), elapsed_ms,
            )
        return {
            **metadata,
            "code": 0,
            "message": "ok",
            "data": result_to_response_data(result),
            "preset_point": request.get("preset_point", ""),
            "elapsed_ms": elapsed_ms,
            "result": result,
        }


def _error_response(message: str) -> dict[str, Any]:
    return {"code": 1, "message": message, "data": []}


def _verify_cuda(config: PipelineConfig) -> None:
    if not config.device.lower().startswith("cuda"):
        return

    import torch

    if not torch.cuda.is_available():
        raise RuntimeError(
            "config requests CUDA, but torch.cuda.is_available() is false; "
            "check the host NVIDIA driver and Docker GPU access"
        )
    LOGGER.info(
        "CUDA ready: torch=%s, runtime=%s, gpu=%s",
        torch.__version__,
        torch.version.cuda,
        torch.cuda.get_device_name(0),
    )


def serve(config_path: str, bind_address: str) -> None:
    import zmq

    config = load_pipeline_config(config_path)
    _verify_cuda(config)
    pipeline = MeterReadingPipeline.from_config(config)
    processor = RequestProcessor(config, pipeline)

    context = zmq.Context()
    socket = context.socket(zmq.REP)
    socket.setsockopt(zmq.LINGER, 0)
    socket.bind(bind_address)
    LOGGER.info(
        "vision service listening on %s (device=%s, imgsz=Ultralytics default, half=Ultralytics default)",
        bind_address,
        config.device,
    )

    try:
        while True:
            try:
                request = socket.recv_json()
                socket.send_json(processor.process(request))
            except ValueError as exc:
                socket.send_json(_error_response(f"invalid JSON request: {exc}"))
    except KeyboardInterrupt:
        LOGGER.info("vision service stopped")
    finally:
        socket.close()
        context.term()


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the inspection vision ZMQ service")
    parser.add_argument("--config", default="config/app.yaml")
    parser.add_argument("--bind", default="tcp://0.0.0.0:8092")
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    serve(args.config, args.bind)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
