import unittest
from unittest.mock import MagicMock, patch

import main
from interface import InspectionRequest, InspectionResponse, InspectionResponseData, SnapshotResult


class LaunchZmqTests(unittest.TestCase):
    @patch("main.time.sleep", return_value=None)
    @patch("main.infer_inspection_data")
    @patch("main.send_response")
    @patch("main.recv_request")
    @patch("main.zmq")
    @patch("main.ModelClient")
    @patch("main.HikCamera")
    def test_launch_handles_request_and_replies_with_success_message(
        self,
        hik_camera_cls,
        model_client_cls,
        zmq_mock,
        recv_request_mock,
        send_response_mock,
        infer_inspection_data_mock,
        _sleep_mock,
    ):
        camera = MagicMock()
        camera.get_preset_list.return_value = [{"id": "101", "name": "1-1"}]
        camera.build_preset_name_dict.return_value = {"1-1": "101"}
        hik_camera_cls.return_value = camera
        model_client_cls.return_value = MagicMock()
        camera.get_snapshot.return_value = SnapshotResult(content=b"image-1", content_type="image/jpeg")
        infer_inspection_data_mock.return_value = [
            InspectionResponseData(value=10, position="1-1"),
            InspectionResponseData(value=11, position="1-1-b"),
        ]

        socket = MagicMock()
        zmq_mock.Context.return_value.socket.return_value = socket
        recv_request_mock.side_effect = [
            InspectionRequest(preset_point="1-1"),
            KeyboardInterrupt(),
        ]

        with self.assertRaises(KeyboardInterrupt):
            main.launch()

        socket.bind.assert_called_once()
        camera.goto_preset_with_check.assert_called_once_with(main.HIK_CONFIG.CHANNEL, "101")
        camera.set_focus_value.assert_called_once_with(main.HIK_CONFIG.CHANNEL, 60)
        camera.get_snapshot.assert_called_once_with(main.HIK_CONFIG.CHANNEL, 1)
        infer_inspection_data_mock.assert_called_once()
        send_response_mock.assert_called_once_with(
            socket,
            InspectionResponse(
                code=0,
                data=[
                    InspectionResponseData(value=10, position="1-1"),
                    InspectionResponseData(value=11, position="1-1-b"),
                ],
                message="",
            ),
        )

    @patch("main.send_response")
    @patch("main.recv_request")
    @patch("main.zmq")
    @patch("main.ModelClient")
    @patch("main.HikCamera")
    @patch("main.inspect_point", return_value=[])
    def test_launch_refreshes_preset_name_dict_when_first_lookup_misses(
        self,
        inspect_point_mock,
        hik_camera_cls,
        model_client_cls,
        zmq_mock,
        recv_request_mock,
        send_response_mock,
    ):
        camera = MagicMock()
        camera.get_preset_list.side_effect = [
            [{"id": "101", "name": "1-1"}],
            [{"id": "202", "name": "2-1"}],
        ]
        camera.build_preset_name_dict.side_effect = [
            {"1-1": "101"},
            {"2-1": "202"},
        ]
        hik_camera_cls.return_value = camera
        model_client_cls.return_value = MagicMock()

        socket = MagicMock()
        zmq_mock.Context.return_value.socket.return_value = socket
        recv_request_mock.side_effect = [
            InspectionRequest(preset_point="2-1"),
            KeyboardInterrupt(),
        ]

        with self.assertRaises(KeyboardInterrupt):
            main.launch()

        camera.get_preset_list.assert_called()
        camera.build_preset_name_dict.assert_called()
        inspect_point_mock.assert_called_once_with(model_client_cls.return_value, camera, "202")
        send_response_mock.assert_called_once_with(
            socket,
            InspectionResponse(
                code=0,
                data=[],
                message="",
            ),
        )

    @patch("main.send_response")
    @patch("main.recv_request")
    @patch("main.zmq")
    @patch("main.ModelClient")
    @patch("main.HikCamera")
    def test_launch_replies_not_found_when_preset_still_missing_after_refresh(
        self,
        hik_camera_cls,
        model_client_cls,
        zmq_mock,
        recv_request_mock,
        send_response_mock,
    ):
        camera = MagicMock()
        camera.get_preset_list.side_effect = [
            [{"id": "101", "name": "1-1"}],
            [{"id": "101", "name": "1-1"}],
        ]
        camera.build_preset_name_dict.side_effect = [
            {"1-1": "101"},
            {"1-1": "101"},
        ]
        hik_camera_cls.return_value = camera
        model_client_cls.return_value = MagicMock()

        socket = MagicMock()
        zmq_mock.Context.return_value.socket.return_value = socket
        recv_request_mock.side_effect = [
            InspectionRequest(preset_point="9-9"),
            KeyboardInterrupt(),
        ]

        with self.assertRaises(KeyboardInterrupt):
            main.launch()

        send_response_mock.assert_called_once_with(
            socket,
            InspectionResponse(
                code=1,
                data=[],
                message="无此预置点9-9",
            ),
        )


if __name__ == "__main__":
    unittest.main()
