import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from inspection_robot.app import inspect_point, launch
from inspection_robot.interface import (
    CameraConfig,
    DetectMode,
    InspectionRequest,
    InspectionResponse,
    InspectionResponseData,
)
from inspection_robot.utils import recv_request


class LaunchDetectModeTests(unittest.TestCase):
    @patch("inspection_robot.app.PelcoDController")
    @patch("inspection_robot.app.send_response")
    @patch("inspection_robot.app.recv_request")
    @patch("inspection_robot.app.zmq.Context")
    @patch("inspection_robot.app.VMModelClient")
    @patch("inspection_robot.app.HikCamera")
    def test_launch_reuses_ptz_for_hardware_self_test_actions(
        self,
        hik_camera_cls,
        vm_model_client_cls,
        context_cls,
        recv_request_mock,
        send_response_mock,
        pelco_controller_cls,
    ):
        camera = MagicMock()
        camera.get_preset_list.return_value = [{"id": "101", "name": "1-1"}]
        camera.build_preset_name_dict.return_value = {"1-1": "101"}
        hik_camera_cls.return_value = camera

        controller = MagicMock()
        controller.trigger_hardware_self_test.return_value = (1.0, 2.0, 3.0)
        pelco_controller_cls.return_value = controller

        context = MagicMock()
        socket = MagicMock()
        context.socket.return_value = socket
        context_cls.return_value = context

        recv_request_mock.side_effect = [
            InspectionRequest(action="hardware_self_test"),
            InspectionRequest(action="hardware_self_test"),
            KeyboardInterrupt(),
        ]

        launch()

        pelco_controller_cls.assert_called_once()
        self.assertEqual(controller.trigger_hardware_self_test.call_count, 2)
        controller.close.assert_called_once_with()
        vm_model_client_cls.assert_called_once()
        self.assertEqual(
            send_response_mock.call_args_list,
            [
                unittest.mock.call(
                    socket,
                    InspectionResponse(
                        code=0,
                        data=[],
                        message="硬件自检完成: X=1.0, Y=2.0, Z=3.0",
                    ),
                ),
                unittest.mock.call(
                    socket,
                    InspectionResponse(
                        code=0,
                        data=[],
                        message="硬件自检完成: X=1.0, Y=2.0, Z=3.0",
                    ),
                ),
            ],
        )

    @patch("inspection_robot.app.send_response")
    @patch("inspection_robot.app.recv_request")
    @patch("inspection_robot.app.zmq.Context")
    @patch("inspection_robot.app.VMModelClient")
    @patch("inspection_robot.app.HikCamera")
    @patch("inspection_robot.app.PelcoDController")
    @patch("inspection_robot.app.inspect_point", return_value=[])
    def test_launch_passes_empty_detect_mode_to_inspection(
        self,
        inspect_point_mock,
        _pelco_controller_cls,
        hik_camera_cls,
        vm_model_client_cls,
        context_cls,
        recv_request_mock,
        send_response_mock,
    ):
        camera = MagicMock()
        camera.get_preset_list.return_value = [{"id": "101", "name": "1-1"}]
        camera.build_preset_name_dict.return_value = {"1-1": "101"}
        hik_camera_cls.return_value = camera

        context = MagicMock()
        socket = MagicMock()
        context.socket.return_value = socket
        context_cls.return_value = context

        recv_request_mock.side_effect = [
            InspectionRequest(preset_point="1-1", detect_mode=""),
            KeyboardInterrupt(),
        ]

        launch()

        inspect_point_mock.assert_called_once_with(
            vm_model_client_cls.return_value,
            None,
            camera,
            _pelco_controller_cls.return_value,
            "101",
            "",
            None,
            visual_servo=False,
            locator_model=None,
            reader_model=None,
            request_preset_point="1-1",
        )
        send_response_mock.assert_called_once_with(
            socket,
            InspectionResponse(
                code=0,
                data=[],
                message="",
            ),
        )

    @patch("inspection_robot.app.send_response")
    @patch("inspection_robot.app.recv_request")
    @patch("inspection_robot.app.zmq.Context")
    @patch("inspection_robot.app.VMModelClient")
    @patch("inspection_robot.app.VisionPipelineAdapter")
    @patch("inspection_robot.app.HikCamera")
    @patch("inspection_robot.app.PelcoDController")
    @patch("inspection_robot.app.inspect_point", return_value=[])
    def test_launch_passes_vision_pipeline_to_inspection(
        self,
        inspect_point_mock,
        _pelco_controller_cls,
        hik_camera_cls,
        vision_pipeline_cls,
        vm_model_client_cls,
        context_cls,
        recv_request_mock,
        send_response_mock,
    ):
        camera = MagicMock()
        camera.get_preset_list.return_value = [{"id": "101", "name": "1-1"}]
        camera.build_preset_name_dict.return_value = {"1-1": "101"}
        hik_camera_cls.return_value = camera

        context = MagicMock()
        socket = MagicMock()
        context.socket.return_value = socket
        context_cls.return_value = context

        recv_request_mock.side_effect = [
            InspectionRequest(preset_point="1-1", detect_mode=DetectMode.VISION.value),
            KeyboardInterrupt(),
        ]

        launch()

        vision_pipeline_cls.assert_called_once()
        inspect_point_mock.assert_called_once_with(
            vm_model_client_cls.return_value,
            vision_pipeline_cls.return_value,
            camera,
            _pelco_controller_cls.return_value,
            "101",
            DetectMode.VISION.value,
            None,
            visual_servo=False,
            locator_model=None,
            reader_model=None,
            request_preset_point="1-1",
        )
        send_response_mock.assert_called_once_with(
            socket,
            InspectionResponse(
                code=0,
                data=[],
                message="",
            ),
        )

    @patch("inspection_robot.app.send_response")
    @patch("inspection_robot.app.recv_request")
    @patch("inspection_robot.app.zmq.Context")
    @patch("inspection_robot.app.VMModelClient")
    @patch("inspection_robot.app.HikCamera")
    @patch("inspection_robot.app.PelcoDController")
    @patch("inspection_robot.app.inspect_point", return_value=[])
    def test_launch_passes_camera_config_to_inspection(
        self,
        inspect_point_mock,
        _pelco_controller_cls,
        hik_camera_cls,
        vm_model_client_cls,
        context_cls,
        recv_request_mock,
        send_response_mock,
    ):
        camera = MagicMock()
        camera.get_preset_list.return_value = [{"id": "101", "name": "1-1"}]
        camera.build_preset_name_dict.return_value = {"1-1": "101"}
        hik_camera_cls.return_value = camera

        context = MagicMock()
        socket = MagicMock()
        context.socket.return_value = socket
        context_cls.return_value = context

        request = InspectionRequest(
            preset_point="1-1",
            camera={
                "focus": {
                    "style": "AUTO",
                    "limited": 300,
                },
            },
        )
        recv_request_mock.side_effect = [request, KeyboardInterrupt()]

        launch()

        inspect_point_mock.assert_called_once_with(
            vm_model_client_cls.return_value,
            None,
            camera,
            _pelco_controller_cls.return_value,
            "101",
            "",
            request.camera,
            visual_servo=False,
            locator_model=None,
            reader_model=None,
            request_preset_point="1-1",
        )
        send_response_mock.assert_called_once_with(
            socket,
            InspectionResponse(
                code=0,
                data=[],
                message="",
            ),
        )

    @patch("inspection_robot.app.send_response")
    @patch("inspection_robot.app.recv_request")
    @patch("inspection_robot.app.zmq.Context")
    @patch("inspection_robot.app.VMReaderClient")
    @patch("inspection_robot.app.VMLocatorClient")
    @patch("inspection_robot.app.VMModelClient")
    @patch("inspection_robot.app.HikCamera")
    @patch("inspection_robot.app.PelcoDController")
    @patch("inspection_robot.app.inspect_point", return_value=[])
    def test_launch_passes_visual_servo_flag_to_inspection(
        self,
        inspect_point_mock,
        pelco_controller_cls,
        hik_camera_cls,
        vm_model_client_cls,
        vm_locator_client_cls,
        vm_reader_client_cls,
        context_cls,
        recv_request_mock,
        send_response_mock,
    ):
        camera = MagicMock()
        camera.get_preset_list.return_value = [{"id": "101", "name": "1-1"}]
        camera.build_preset_name_dict.return_value = {"1-1": "101"}
        hik_camera_cls.return_value = camera

        context = MagicMock()
        socket = MagicMock()
        context.socket.return_value = socket
        context_cls.return_value = context

        recv_request_mock.side_effect = [
            InspectionRequest(preset_point="1-1", visual_servo=True),
            KeyboardInterrupt(),
        ]

        launch()

        inspect_point_mock.assert_called_once_with(
            vm_model_client_cls.return_value,
            None,
            camera,
            pelco_controller_cls.return_value,
            "101",
            "",
            None,
            visual_servo=True,
            locator_model=vm_locator_client_cls.return_value,
            reader_model=vm_reader_client_cls.return_value,
            request_preset_point="1-1",
        )
        send_response_mock.assert_called_once_with(
            socket,
            InspectionResponse(
                code=0,
                data=[],
                message="",
            ),
        )

    @patch("inspection_robot.app.time.sleep", return_value=None)
    @patch("inspection_robot.app.infer_by_vm")
    def test_inspect_point_returns_empty_when_detect_mode_is_empty(
        self,
        infer_by_vm_mock,
        _sleep_mock,
    ):
        camera = MagicMock()
        camera.get_snapshot.return_value = MagicMock(content=b"image-bytes")

        result = inspect_point(MagicMock(), None, camera, MagicMock(), "101", "")

        self.assertEqual(result, [])
        infer_by_vm_mock.assert_not_called()

    @patch("inspection_robot.app.inspect_point_with_visual_servo")
    def test_inspect_point_uses_visual_servo_path_when_enabled(
        self,
        inspect_point_with_visual_servo_mock,
    ):
        inspect_point_with_visual_servo_mock.return_value = [
            InspectionResponseData(position="1-1", value=10.0)
        ]
        vm_model = MagicMock()
        locator_model = MagicMock()
        reader_model = MagicMock()
        camera = MagicMock()
        ptz = MagicMock()

        result = inspect_point(
            vm_model,
            None,
            camera,
            ptz,
            "101",
            DetectMode.VM.value,
            visual_servo=True,
            locator_model=locator_model,
            reader_model=reader_model,
        )

        self.assertEqual(
            result,
            [InspectionResponseData(position="1-1", value=10.0)],
        )
        inspect_point_with_visual_servo_mock.assert_called_once_with(
            locator_model,
            camera,
            ptz,
            "101",
            reader_model=reader_model,
        )
        camera.get_snapshot.assert_not_called()

    @patch("inspection_robot.app.time.sleep", return_value=None)
    def test_inspect_point_keeps_default_focus_value_without_camera_focus(self, _sleep_mock):
        camera = MagicMock()
        camera.get_snapshot.return_value = MagicMock(content=b"image-bytes")

        inspect_point(MagicMock(), None, camera, MagicMock(), "101", "")

        camera.set_focus_configuration.assert_not_called()
        camera.set_focus_value.assert_called_once_with(1, 60)

    @patch("inspection_robot.app.time.sleep", return_value=None)
    def test_inspect_point_applies_request_camera_focus_configuration(
        self,
        _sleep_mock,
    ):
        camera = MagicMock()
        camera.get_snapshot.return_value = MagicMock(content=b"image-bytes")
        camera_config = CameraConfig(focus={"style": "AUTO", "limited": 300})

        inspect_point(MagicMock(), None, camera, MagicMock(), "101", "", camera_config)

        camera.set_focus_configuration.assert_called_once_with(
            1,
            mode="AUTO",
            limited=300,
        )
        camera.set_focus_value.assert_called_once_with(1, 60)

    @patch("inspection_robot.app.time.sleep", return_value=None)
    @patch("inspection_robot.app.infer_by_vision", return_value=[])
    def test_inspect_point_runs_vision_inference_with_image_bytes(
        self,
        infer_by_vision_mock,
        _sleep_mock,
    ):
        vision_pipeline = MagicMock()
        camera = MagicMock()
        camera.get_snapshot.return_value = MagicMock(content=b"image-bytes")

        result = inspect_point(
            vm_model=MagicMock(),
            vision_pipeline=vision_pipeline,
            cam=camera,
            ptz=MagicMock(),
            preset_point="101",
            detect_mode=DetectMode.VISION.value,
        )

        self.assertEqual(result, [])
        infer_by_vision_mock.assert_called_once_with(
            vision_pipeline,
            b"image-bytes",
            rotation_degrees=None,
        )

    @patch("inspection_robot.app.time.sleep", return_value=None)
    @patch("inspection_robot.app.infer_by_vm", return_value=[])
    def test_inspect_point_runs_vm_inference_when_detect_mode_is_vm(
        self,
        infer_by_vm_mock,
        _sleep_mock,
    ):
        vm_model = MagicMock()
        camera = MagicMock()
        camera.get_snapshot.return_value = MagicMock(content=b"image-bytes")

        result = inspect_point(
            vm_model=vm_model,
            vision_pipeline=None,
            cam=camera,
            ptz=MagicMock(),
            preset_point="101",
            detect_mode=DetectMode.VM.value,
            request_preset_point="1-1",
        )

        self.assertEqual(result, [])
        infer_by_vm_mock.assert_called_once_with(
            vm_model,
            "aW1hZ2UtYnl0ZXM=",
            preset_point="1-1",
        )

    @patch("inspection_robot.app.SAVE_DETECTION_IMAGE", True)
    @patch("inspection_robot.app.DETECTION_IMAGE_DIR", "/tmp/detection-images")
    @patch("inspection_robot.app.time.strftime", return_value="20260430120000")
    @patch("inspection_robot.app.time.sleep", return_value=None)
    @patch("inspection_robot.app.save_bytes_to_path")
    def test_inspect_point_saves_snapshot_when_enabled(
        self,
        save_bytes_to_path_mock,
        _sleep_mock,
        _strftime_mock,
    ):
        camera = MagicMock()
        camera.get_snapshot.return_value = MagicMock(
            content=b"image-bytes",
            content_type="image/jpeg",
        )

        inspect_point(MagicMock(), None, camera, MagicMock(), "101", "")

        save_bytes_to_path_mock.assert_called_once_with(
            b"image-bytes",
            Path("/tmp/detection-images") / "101_20260430120000",
            "image/jpeg",
        )

    @patch("inspection_robot.app.SAVE_DETECTION_IMAGE", False)
    @patch("inspection_robot.app.time.sleep", return_value=None)
    @patch("inspection_robot.app.save_bytes_to_path")
    def test_inspect_point_does_not_save_snapshot_when_disabled(
        self,
        save_bytes_to_path_mock,
        _sleep_mock,
    ):
        camera = MagicMock()
        camera.get_snapshot.return_value = MagicMock(content=b"image-bytes")

        inspect_point(MagicMock(), None, camera, MagicMock(), "101", "")

        save_bytes_to_path_mock.assert_not_called()

    def test_inspect_point_raises_for_invalid_detect_mode(self):
        with self.assertRaisesRegex(ValueError, "无效检测模式INVALID"):
            inspect_point(MagicMock(), MagicMock(), MagicMock(), MagicMock(), "101", "INVALID")

    def test_recv_request_parses_visual_servo_flag(self):
        socket = MagicMock()
        socket.recv_json.return_value = {
            "preset_point": "1-1",
            "visual_servo": True,
        }

        request = recv_request(socket)

        self.assertTrue(request.visual_servo)

    def test_recv_request_parses_nested_camera_focus(self):
        socket = MagicMock()
        socket.recv_json.return_value = {
            "preset_point": "1-1",
            "camera": {
                "focus": {
                    "style": "SEMIAUTOMATIC",
                    "limited": 300,
                },
            },
        }

        request = recv_request(socket)

        self.assertEqual(request.camera.focus.style, "SEMIAUTOMATIC")
        self.assertEqual(request.camera.focus.limited, 300)


if __name__ == "__main__":
    unittest.main()
