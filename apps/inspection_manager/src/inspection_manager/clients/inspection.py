from common.protocols import request


class ControlClient:
    def __init__(self, settings):
        self.endpoint = settings.app["control_endpoint"]
        self.timeout = settings.app["control_timeout_ms"]

    def ready(self):
        request(self.endpoint, {"action": "health"}, 10000)

    def self_test(self, task):
        request(self.endpoint, {"action": "hardware_self_test", "task_id": task}, self.timeout)

    def inspect(self, task, request_id, preset):
        return request(
            self.endpoint,
            dict(
                action="inspect",
                task_id=task,
                request_id=request_id,
                preset_point=preset.name,
                camera=preset.camera.model_dump() if preset.camera else None,
                detect_mode="VISION",
            ),
            self.timeout,
        )
