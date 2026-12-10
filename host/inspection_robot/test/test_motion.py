import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import motion
import zmq
from inspection_robot.config import ZMQ_RECV_TIMEOUT_MS


class MotionTests(unittest.TestCase):
    def test_load_motion_config_parses_yaml_to_pydantic(self):
        yaml_content = """
navigation_points:
  - name: point1
    position:
      x: 1.0
      y: 2.0
      z: 3.0
    orientation:
      x: 0.1
      y: 0.2
      z: 0.3
      w: 0.4
    presets:
      - name: 1-1
        lift_height: -0.5
"""
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "app.yaml"
            config_path.write_text(yaml_content, encoding="utf-8")

            config = motion.load_motion_config(config_path)

        self.assertEqual(len(config.navigation_points), 1)
        self.assertEqual(config.navigation_points[0].name, "point1")
        self.assertEqual(config.navigation_points[0].presets[0].name, "1-1")
        self.assertEqual(config.navigation_points[0].presets[0].lift_height, -0.5)

    @patch("motion.control_lift")
    @patch("motion.navigate_to")
    def test_run_motion_loop_requests_each_preset(self, navigate_to_mock, control_lift_mock):
        config = motion.MotionConfig.model_validate(
            {
                "navigation_points": [
                    {
                        "name": "point1",
                        "position": {"x": 1.0, "y": 2.0, "z": 3.0},
                        "orientation": {"x": 0.1, "y": 0.2, "z": 0.3, "w": 0.4},
                        "presets": [
                            {"name": "1-1", "lift_height": -0.5},
                            {"name": "1-2", "lift_height": -0.6},
                        ],
                    }
                ]
            }
        )
        socket = MagicMock()
        socket.recv_json.side_effect = [
            {"code": 0, "data": [{"position": "left_top", "value": 10.0}], "message": ""},
            {"code": 0, "data": [{"position": "right_top", "value": 11.0}], "message": ""},
        ]

        responses = motion.run_motion_loop(config, socket)

        navigate_to_mock.assert_called_once()
        self.assertEqual(control_lift_mock.call_count, 2)
        self.assertEqual(socket.send_json.call_count, 2)
        socket.send_json.assert_any_call({"preset_point": "1-1"})
        socket.send_json.assert_any_call({"preset_point": "1-2"})
        self.assertEqual(responses[0][0], "point1")
        self.assertEqual(responses[0][1], "1-1")
        self.assertEqual(responses[0][2].data[0].position, "left_top")

    def test_request_inspection_returns_empty_response_when_response_times_out(self):
        socket = MagicMock()
        socket.recv_json.side_effect = zmq.Again()

        response = motion.request_inspection(socket, "1-1")

        socket.send_json.assert_called_once_with({"preset_point": "1-1"})
        self.assertEqual(response.code, 1)
        self.assertEqual(response.data, [])
        self.assertEqual(response.message, "request timeout")

    @patch("motion.zmq.Context")
    def test_create_req_socket_sets_10_second_receive_timeout(self, context_cls):
        socket = MagicMock()
        context = MagicMock()
        context.socket.return_value = socket
        context_cls.return_value = context

        motion.create_req_socket("tcp://127.0.0.1:8091")

        socket.setsockopt.assert_called_once_with(zmq.RCVTIMEO, ZMQ_RECV_TIMEOUT_MS)


if __name__ == "__main__":
    unittest.main()
