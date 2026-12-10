import unittest
from unittest.mock import MagicMock, patch

import main
from interface import InspectionResponseData, SnapshotResult


class TimingTests(unittest.TestCase):
    @patch("main.time.sleep", return_value=None)
    @patch("main.time.perf_counter")
    @patch("main.logger")
    @patch("main.infer_inspection_data")
    def test_inspect_point_logs_total_duration(
        self,
        infer_inspection_data_mock,
        logger_mock,
        perf_counter_mock,
        _sleep_mock,
    ):
        camera = MagicMock()
        camera.get_snapshot.return_value = SnapshotResult(
            content=b"image-bytes",
            content_type="image/jpeg",
        )
        infer_inspection_data_mock.return_value = [
            InspectionResponseData(value=10, position="1-1"),
        ]
        perf_counter_mock.side_effect = [10.0, 12.5]
        model = MagicMock()

        result = main.inspect_point(model, camera, "101")

        self.assertEqual(result, [InspectionResponseData(value=10, position="1-1")])
        logger_mock.info.assert_any_call("点位101开始检测")
        logger_mock.info.assert_any_call("点位101检测完成，耗时 2.50s")

    @patch("main.parse_model_response")
    @patch("main.time.perf_counter")
    @patch("main.logger")
    def test_infer_inspection_data_converts_model_response_and_logs_inference_duration(
        self,
        logger_mock,
        perf_counter_mock,
        parse_model_response_mock,
    ):
        model = MagicMock()
        model.infer.return_value = '{"data":[{"position":"1-1","value":10.0}]}'
        perf_counter_mock.side_effect = [20.0, 20.3]
        parse_model_response_mock.return_value = MagicMock(
            data=[MagicMock(position="1-1", value=10.0)]
        )

        result = main.infer_inspection_data(model, "image-b64")

        self.assertEqual(
            result,
            [InspectionResponseData(value=10.0, position="1-1")],
        )
        logger_mock.info.assert_any_call("推理完成，耗时 0.30s")


if __name__ == "__main__":
    unittest.main()
