import base64
import unittest
from pathlib import Path

import cv2
import numpy as np

from inspection_vision.config import PipelineConfig
from inspection_vision.zmq_server import RequestProcessor


class FakePipeline:
    def predict(self, image):
        return {"values": {"1-1-1": "28.5"}, "raw_values": {}, "meters": []}


class ZmqServerTests(unittest.TestCase):
    def setUp(self):
        self.config = PipelineConfig(
            model_paths={},
            class_paths={},
            device="cpu",
            save_raw_image=False,
            save_detected_image=False,
            save_detected_data=False,
            raw_image_dir=Path("unused"),
            detected_image_dir=Path("unused"),
            detected_data_dir=Path("unused"),
        )
        self.processor = RequestProcessor(self.config, FakePipeline())

    @staticmethod
    def encoded_image():
        ok, encoded = cv2.imencode(".png", np.zeros((4, 4, 3), dtype=np.uint8))
        if not ok:
            raise AssertionError("test image encoding failed")
        return base64.b64encode(encoded).decode("ascii")

    def test_inspect_returns_readings_for_preset(self):
        response = self.processor.process(
            {
                "action": "inspect",
                "preset_point": "1-1",
                "image": self.encoded_image(),
            }
        )

        self.assertEqual(response["code"], 0)
        self.assertEqual(response["message"], "ok")
        self.assertEqual(response["preset_point"], "1-1")
        self.assertEqual(response["data"][0]["position"], "1-1-1")
        self.assertEqual(response["data"][0]["value"], 28.5)

    def test_image_only_request_runs_yolo(self):
        response = self.processor.process({"image": self.encoded_image()})
        self.assertEqual(response["code"], 0)
        self.assertEqual(response["data"][0]["value"], 28.5)

    def test_rejects_unknown_fields_before_image_decoding(self):
        response = self.processor.process({"image": "invalid", "unknown_field": "unexpected"})
        self.assertEqual(response["code"], 1)
        self.assertIn("unknown_field", response["message"])

    def test_rejects_missing_image(self):
        response = self.processor.process({"preset_point": "1-1"})

        self.assertEqual(response["code"], 1)
        self.assertEqual(response["data"], [])

    def test_hardware_self_test_does_not_require_image(self):
        response = self.processor.process({"action": "hardware_self_test"})

        self.assertEqual(response["code"], 0)
        self.assertEqual(response["device"], "cpu")


if __name__ == "__main__":
    unittest.main()
