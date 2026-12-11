import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from inspection_vision.pipeline import MeterReadingPipeline, UltralyticsModel
from inspection_vision.postprocess import ClassSpec, Detection


class FakeModel:
    def __init__(self, detections):
        self.detections = detections
        self.calls = []

    def predict(self, image):
        self.calls.append((image.shape[1], image.shape[0]))
        return list(self.detections[len(self.calls) - 1])


class PipelineTests(unittest.TestCase):
    def test_ultralytics_call_keeps_model_image_size_and_precision_defaults(self):
        class FakeYOLO:
            def __init__(self, model_path):
                self.model_path = model_path
                self.predict_kwargs = None

            def predict(self, image, **kwargs):
                self.predict_kwargs = kwargs
                return []

        with patch.dict(
            "sys.modules", {"ultralytics": SimpleNamespace(YOLO=FakeYOLO)}
        ):
            model = UltralyticsModel("chars.pt", "cuda:0")
            model.predict(np.zeros((20, 20, 3), dtype=np.uint8))

        self.assertEqual(
            model.model.predict_kwargs,
            {"verbose": False, "device": "cuda:0", "iou": 0.5},
        )

    def test_runs_all_meters_and_screens_and_outputs_ordered_keys(self):
        frame_model = FakeModel(
            [
                [
                    Detection([50, 50, 150, 150], 0.9, 0),
                    Detection([10, 10, 110, 110], 0.9, 0),
                ]
            ]
        )
        screen_model = FakeModel(
            [
                [Detection([5, 5, 45, 45], 0.9, 0), Detection([55, 5, 95, 45], 0.9, 0)],
                [Detection([5, 5, 45, 45], 0.9, 0)],
            ]
        )
        char_model = FakeModel(
            [
                [Detection([1, 1, 9, 9], 0.9, 3, "1")],
                [Detection([1, 1, 9, 9], 0.9, 4, "2")],
                [Detection([1, 1, 9, 9], 0.9, 5, "3")],
            ]
        )
        pipeline = MeterReadingPipeline(
            frame_model,
            screen_model,
            char_model,
            frame_classes=[ClassSpec("digit_frame", 0.6)],
            screen_classes=[ClassSpec("digit_screen", 0.6)],
            char_classes=[
                ClassSpec("minus", 0.3),
                ClassSpec("dot", 0.3),
                ClassSpec("0", 0.3),
                ClassSpec("1", 0.3),
                ClassSpec("2", 0.3),
                ClassSpec("3", 0.3),
            ],
        )

        result = pipeline.predict(np.full((200, 200, 3), 255, dtype=np.uint8))

        self.assertEqual(result["values"], {"1-1-1": "1", "1-2-1": "2", "2-1-1": "3"})
        self.assertEqual(frame_model.calls, [(200, 200)])
        self.assertEqual(screen_model.calls, [(100, 100), (100, 100)])
        self.assertEqual(char_model.calls, [(40, 40), (40, 40), (40, 40)])

    def test_keeps_nested_meter_values_before_symbol_deduplication(self):
        frame_model = FakeModel([[Detection([0, 0, 100, 100], 0.9, 0)]])
        screen_model = FakeModel([[Detection([0, 0, 100, 100], 0.9, 0)]])
        char_model = FakeModel(
            [
                [
                    Detection([10, 10, 18, 30], 0.9, 0),
                    Detection([19, 10, 27, 30], 0.8, 0),
                    Detection([40, 10, 52, 30], 0.9, 3),
                    Detection([54, 36, 58, 40], 0.9, 1),
                    Detection([59, 36, 63, 40], 0.7, 1),
                    Detection([66, 10, 78, 30], 0.9, 4),
                ]
            ]
        )
        pipeline = MeterReadingPipeline(
            frame_model,
            screen_model,
            char_model,
            frame_classes=[ClassSpec("digit_frame", 0.6)],
            screen_classes=[ClassSpec("digit_screen", 0.6)],
            char_classes=[
                ClassSpec("minus", 0.3),
                ClassSpec("dot", 0.3),
                ClassSpec("0", 0.3),
                ClassSpec("1", 0.3),
                ClassSpec("2", 0.3),
            ],
        )

        result = pipeline.predict(np.full((100, 100, 3), 255, dtype=np.uint8))

        self.assertEqual(result["values"], {"1-1-1": "-1.2"})
        self.assertEqual(result["raw_values"], {"1-1-1": "--1..2"})
        nested_value = result["meters"][0]["screens"][0]["values"][0]
        self.assertEqual(nested_value["text"], "--1..2")
        self.assertEqual([char["code"] for char in nested_value["characters"]], ["minus", "minus", "1", "dot", "dot", "2"])


if __name__ == "__main__":
    unittest.main()
