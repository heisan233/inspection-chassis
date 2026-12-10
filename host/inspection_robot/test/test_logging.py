import unittest
from unittest.mock import MagicMock, patch

import main


class LaunchLoggingTests(unittest.TestCase):
    @patch("main.time.sleep", return_value=None)
    @patch("main.time.perf_counter")
    @patch("main.send_response")
    @patch("main.recv_request")
    @patch("main.zmq")
    @patch("main.ModelClient")
    @patch("main.logger")
    @patch("main.HikCamera")
    def test_launch_uses_logger_for_inspection_messages(
        self,
        hik_camera_cls,
        logger_mock,
        model_client_cls,
        zmq_mock,
        recv_request_mock,
        _send_response_mock,
        perf_counter_mock,
        _sleep_mock,
    ):
        camera = MagicMock()
        camera.get_preset_list.return_value = [{"id": "101", "name": "1-1"}]
        camera.build_preset_name_dict.return_value = {"1-1": "101"}
        hik_camera_cls.return_value = camera
        model_client_cls.return_value = MagicMock()
        camera.get_snapshot.return_value = None
        socket = MagicMock()
        zmq_mock.Context.return_value.socket.return_value = socket
        recv_request_mock.side_effect = [
            MagicMock(preset_point="1-1"),
            KeyboardInterrupt(),
        ]
        perf_counter_mock.side_effect = [10.0, 10.0]

        with self.assertRaises(KeyboardInterrupt):
            main.launch()

        logger_mock.info.assert_any_call("点位101开始检测")
        logger_mock.info.assert_any_call("点位101检测完成，耗时 0.00s")


if __name__ == "__main__":
    unittest.main()
