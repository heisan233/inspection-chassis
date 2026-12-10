import unittest
from unittest.mock import MagicMock, patch

import main
from interface import InspectionResponseData, SnapshotResult


class InspectPointTests(unittest.TestCase):
    @patch("main.time.sleep", return_value=None)
    @patch("main.infer_inspection_data")
    def test_inspect_point_collects_inference_results_for_each_photo_point(
        self,
        infer_inspection_data_mock,
        _sleep_mock,
    ):
        camera = MagicMock()
        camera.get_snapshot.side_effect = [
            SnapshotResult(content=b"image-1", content_type="image/jpeg"),
            SnapshotResult(content=b"image-2", content_type="image/jpeg"),
        ]
        infer_inspection_data_mock.side_effect = [
            [
                InspectionResponseData(value=10, position="1-1"),
                InspectionResponseData(value=11, position="1-1-b"),
            ],
            [
                InspectionResponseData(value=20, position="1-2"),
            ],
        ]
        model = MagicMock()

        result = main.inspect_point(model, camera, {"1": ["101", "102"]}, 1)

        self.assertEqual(
            result,
            [
                InspectionResponseData(value=10, position="1-1"),
                InspectionResponseData(value=11, position="1-1-b"),
                InspectionResponseData(value=20, position="1-2"),
            ],
        )
        self.assertEqual(camera.goto_preset_with_check.call_count, 2)
        self.assertEqual(camera.set_focus_value.call_count, 2)
        self.assertEqual(camera.get_snapshot.call_count, 2)
        self.assertEqual(infer_inspection_data_mock.call_count, 2)


if __name__ == "__main__":
    unittest.main()
