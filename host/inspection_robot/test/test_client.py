import unittest
from unittest.mock import MagicMock, patch

import zmq

from inspection_robot.config import ZMQ_RECV_TIMEOUT_MS
from inspection_robot.client import VMLocatorClient, VMModelClient, VMReaderClient
from inspection_robot.interface import InspectionResponseData, MeterTarget


class VMModelClientTests(unittest.TestCase):
    @patch("inspection_robot.client.zmq.Context")
    def test_infer_sends_image_base64_as_json_and_returns_inspection_data(
        self,
        context_cls,
    ):
        socket = MagicMock()
        socket.recv_json.return_value = {
            "data": [
                {"position": "1-1", "value": "10.0"},
                {"position": "1-2", "value": 11.5},
            ]
        }
        context = MagicMock()
        context.socket.return_value = socket
        context_cls.return_value = context

        client = VMModelClient("tcp://127.0.0.1:8092")
        result = client.infer("aW1hZ2UtYnl0ZXM=", preset_point="1-1")

        socket.connect.assert_called_once_with("tcp://127.0.0.1:8092")
        socket.setsockopt.assert_called_once_with(zmq.RCVTIMEO, ZMQ_RECV_TIMEOUT_MS)
        socket.send_json.assert_called_once_with(
            {"image": "aW1hZ2UtYnl0ZXM=", "preset_point": "1-1"}
        )
        self.assertEqual(
            result,
            [
                InspectionResponseData(position="1-1", value=10.0),
                InspectionResponseData(position="1-2", value=11.5),
            ],
        )

    @patch("inspection_robot.client.zmq.Context")
    def test_infer_returns_empty_when_response_does_not_match_meter_response(
        self,
        context_cls,
    ):
        socket = MagicMock()
        socket.recv_json.return_value = {"data": [{"position": "1-1"}]}
        context = MagicMock()
        context.socket.return_value = socket
        context_cls.return_value = context

        client = VMModelClient("tcp://127.0.0.1:8092")
        result = client.infer("aW1hZ2UtYnl0ZXM=")

        self.assertEqual(result, [])

    @patch("inspection_robot.client.zmq.Context")
    def test_infer_returns_empty_when_response_times_out(self, context_cls):
        socket = MagicMock()
        socket.recv_json.side_effect = zmq.Again()
        context = MagicMock()
        context.socket.return_value = socket
        context_cls.return_value = context

        client = VMModelClient("tcp://127.0.0.1:8092")
        result = client.infer("aW1hZ2UtYnl0ZXM=")

        self.assertEqual(result, [])

    @patch("inspection_robot.client.zmq.Context")
    def test_infer_resets_request_socket_after_timeout(self, context_cls):
        timed_out_socket = MagicMock()
        timed_out_socket.recv_json.side_effect = zmq.Again()
        recovered_socket = MagicMock()
        recovered_socket.recv_json.return_value = {
            "data": [{"position": "1-1", "value": "10.0"}]
        }
        context = MagicMock()
        context.socket.side_effect = [timed_out_socket, recovered_socket]
        context_cls.return_value = context

        client = VMModelClient("tcp://127.0.0.1:8092")
        first_result = client.infer("timed-out-image")
        second_result = client.infer("next-image")

        self.assertEqual(first_result, [])
        timed_out_socket.close.assert_called_once_with(0)
        recovered_socket.connect.assert_called_once_with("tcp://127.0.0.1:8092")
        recovered_socket.send_json.assert_called_once_with({"image": "next-image"})
        self.assertEqual(
            second_result,
            [InspectionResponseData(position="1-1", value=10.0)],
        )

    @patch("inspection_robot.client.zmq.Context")
    def test_close_releases_socket_and_context(self, context_cls):
        socket = MagicMock()
        context = MagicMock()
        context.socket.return_value = socket
        context_cls.return_value = context

        client = VMModelClient("tcp://127.0.0.1:8092")
        client.close()

        socket.close.assert_called_once_with(0)
        context.term.assert_called_once_with()


class VMLocatorClientTests(unittest.TestCase):
    @patch("inspection_robot.client.zmq.Context")
    def test_locate_returns_meter_targets_from_pixel_bboxes(self, context_cls):
        socket = MagicMock()
        socket.recv_json.return_value = {
            "data": [
                {
                    "bbox": [10, 20, 110, 120],
                }
            ]
        }
        context = MagicMock()
        context.socket.return_value = socket
        context_cls.return_value = context

        client = VMLocatorClient("tcp://127.0.0.1:8092")
        result = client.locate("aW1hZ2UtYnl0ZXM=")

        socket.send_json.assert_called_once_with({"image": "aW1hZ2UtYnl0ZXM="})
        self.assertEqual(
            result,
            [
                MeterTarget(
                    bbox=[10.0, 20.0, 110.0, 120.0],
                )
            ],
        )


class VMReaderClientTests(unittest.TestCase):
    @patch("inspection_robot.client.zmq.Context")
    def test_read_returns_first_meter_reading(self, context_cls):
        socket = MagicMock()
        socket.recv_json.return_value = {
            "data": [{"position": "1-1", "value": "10.0", "bbox": [1, 2, 3, 4]}]
        }
        context = MagicMock()
        context.socket.return_value = socket
        context_cls.return_value = context

        client = VMReaderClient("tcp://127.0.0.1:8093")
        result = client.read("aW1hZ2UtYnl0ZXM=")

        socket.send_json.assert_called_once_with({"image": "aW1hZ2UtYnl0ZXM="})
        self.assertEqual(
            result,
            InspectionResponseData(
                position="1-1",
                value=10.0,
                bbox=[1.0, 2.0, 3.0, 4.0],
            ),
        )

    @patch("inspection_robot.client.zmq.Context")
    def test_read_returns_none_when_response_times_out(self, context_cls):
        socket = MagicMock()
        socket.recv_json.side_effect = zmq.Again()
        context = MagicMock()
        context.socket.return_value = socket
        context_cls.return_value = context

        client = VMReaderClient("tcp://127.0.0.1:8093")
        result = client.read("aW1hZ2UtYnl0ZXM=")

        self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()
