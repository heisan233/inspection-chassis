import os
import unittest
from unittest.mock import Mock, patch

from common.protocols import ServiceError
from common.schema import CameraOptions
from common.settings import Settings
from inspection_control.camera.devices import Camera

PRESETS = b"""<PTZPresetList xmlns='http://www.hikvision.com/ver20/XMLSchema'>
<PTZPreset><id>101</id><presetName>sz1-1</presetName></PTZPreset></PTZPresetList>"""


class CameraTest(unittest.TestCase):
    def setUp(self):
        with (
            patch.dict(os.environ, {"CAMERA_PASSWORD": "fixture", "ROBOT_ID": "robot_001"}),
            patch("inspection_control.camera.devices.serial.Serial"),
            patch("inspection_control.camera.devices.requests.Session"),
        ):
            self.camera = Camera(Settings().hardware)
        self.addCleanup(self.camera.close)
        self.camera.session.request.return_value.content = PRESETS

    def test_health_reads_presets_without_command(self):
        self.camera.check()
        self.assertEqual(self.camera.presets, {"sz1-1": "101"})
        self.assertEqual(self.camera.session.request.call_args.args[0], "GET")
        self.camera.port.write.assert_not_called()

    def test_unknown_preset_never_moves(self):
        with self.assertRaises(ServiceError):
            self.camera.capture("missing", None)
        self.assertEqual(self.camera.session.request.call_count, 1)
        self.assertEqual(self.camera.session.request.call_args.args[0], "GET")

    @patch("inspection_control.camera.devices.time.sleep")
    def test_capture_rotates_to_named_preset_and_retries_empty_snapshot(self, sleep):
        self.camera.check()
        options = CameraOptions(
            focus={"style": "AUTO", "limited": 300},
            color={"brightness": 50, "contrast": 50, "saturation": 30},
        )
        request = self.camera.session.request
        request.side_effect = [
            Mock(content=body)
            for body in (
                b"",
                b"",
                b"",
                b"<PTZStatus><isMoving>false</isMoving></PTZStatus>",
                b"",
                b"",
                b"photo",
            )
        ]
        self.assertEqual(self.camera.capture("sz1-1", options), b"photo")
        paths = [call.args[1] for call in request.call_args_list]
        self.assertTrue(paths[3].endswith("/101/goto"))
        self.assertEqual(sum(path.endswith("/101/picture") for path in paths), 2)

    @patch("inspection_control.camera.devices.time.sleep")
    def test_ptz_requires_valid_reply(self, sleep):
        self.camera.port.read.return_value = bytes(7)
        with self.assertRaises(ServiceError):
            self.camera.self_test()
        self.camera.port.read.side_effect = [
            bytes([255, 1, 0, code, 0, 100, code + 101]) for code in (0x59, 0x5B, 0x5D)
        ]
        self.assertEqual(self.camera.self_test(), [1, 1, 1])

    @patch("inspection_control.camera.devices.time.sleep")
    def test_slow_start_retries_query_not_reset(self, sleep):
        self.camera.port.read.side_effect = [b"", b""] + [
            bytes([255, 1, 0, cmd, 0, 100, cmd + 101]) for cmd in (0x59, 0x5B, 0x5D)
        ]
        self.assertEqual(self.camera.self_test(), [1, 1, 1])
        self.assertEqual([item.args[0][3] for item in self.camera.port.write.call_args_list],
                         [0x0F, 0x51, 0x51, 0x51, 0x53, 0x55])

    @patch("inspection_control.camera.devices.time.sleep")
    def test_timeouts_remain_faults(self, sleep):
        self.camera.port.read.return_value = b""
        with patch("inspection_control.camera.devices.time.monotonic", side_effect=[0, 40]):
            with self.assertRaisesRegex(ServiceError, "0x51"):
                self.camera.self_test()

    @patch("inspection_control.camera.devices.time.sleep")
    def test_wrong_command_does_not_pass_as_an_angle(self, sleep):
        def frame(cmd):
            return bytes([255, 1, 0, cmd, 0, 100, cmd+101])

        self.camera.port.read.side_effect = [frame(0x59), frame(0x59), frame(0x5B), frame(0x5D)]
        self.assertEqual(self.camera.self_test(), [1, 1, 1])
        self.assertEqual([item.args[0][3] for item in self.camera.port.write.call_args_list],
                         [0x0F, 0x51, 0x53, 0x53, 0x55])

    @patch("inspection_control.camera.devices.time.sleep")
    def test_bad_checksum_never_succeeds(self, sleep):
        self.camera.port.read.return_value = bytes([255, 1, 0, 0x59, 0, 100, 0])
        with self.assertRaisesRegex(ServiceError, "0x51"):
            self.camera.self_test()
