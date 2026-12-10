import unittest
from unittest.mock import MagicMock, patch

from config import HIK_CONFIG
from hik_camera import HikCamera
from interface import SnapshotResult


class HikCameraSnapshotTests(unittest.TestCase):
    def test_build_preset_name_dict_keeps_first_name_and_discards_later_duplicates(self):
        camera = HikCamera("127.0.0.1", "user", "pwd")
        presets = [
            {"id": "101", "name": "A"},
            {"id": "102", "name": "B"},
            {"id": "103", "name": "A"},
            {"id": "104", "name": ""},
            {"id": None, "name": "C"},
        ]

        result = camera.build_preset_name_dict(presets)

        self.assertEqual(result, {"A": "101", "B": "102"})

    def test_get_snapshot_uses_main_stream_by_default(self):
        camera = HikCamera("127.0.0.1", "user", "pwd")
        response = MagicMock(
            status_code=200,
            content=b"jpeg-bytes",
            headers={"Content-Type": "image/jpeg"},
        )
        camera.session.get = MagicMock(return_value=response)

        snapshot = camera.get_snapshot(channel=1)

        self.assertEqual(
            snapshot,
            SnapshotResult(content=b"jpeg-bytes", content_type="image/jpeg"),
        )
        camera.session.get.assert_called_once_with(
            f"{HIK_CONFIG.BASE_URL}/Streaming/channels/101/picture",
            timeout=5,
        )

    def test_get_snapshot_supports_custom_stream_type(self):
        camera = HikCamera("127.0.0.1", "user", "pwd")
        response = MagicMock(
            status_code=200,
            content=b"jpeg-bytes",
            headers={"Content-Type": "image/jpeg"},
        )
        camera.session.get = MagicMock(return_value=response)

        snapshot = camera.get_snapshot(channel=1, stream_type=2)

        self.assertEqual(
            snapshot,
            SnapshotResult(content=b"jpeg-bytes", content_type="image/jpeg"),
        )
        camera.session.get.assert_called_once_with(
            f"{HIK_CONFIG.BASE_URL}/Streaming/channels/102/picture",
            timeout=5,
        )

    def test_get_snapshot_returns_none_when_request_fails(self):
        camera = HikCamera("127.0.0.1", "user", "pwd")
        response = MagicMock(status_code=500, content=b"")
        camera.session.get = MagicMock(return_value=response)

        snapshot = camera.get_snapshot(channel=1)

        self.assertIsNone(snapshot)

    def test_set_focus_configuration_uses_defaults(self):
        camera = HikCamera("127.0.0.1", "user", "pwd")
        response = MagicMock(status_code=200)
        camera.session.put = MagicMock(return_value=response)

        result = camera.set_focus_configuration()

        self.assertTrue(result)
        camera.session.put.assert_called_once_with(
            f"{HIK_CONFIG.BASE_URL}/Image/channels/1/focusConfiguration",
            data=(
                '<?xml version="1.0" encoding="UTF-8"?>'
                "<FocusConfiguration>"
                "<focusStyle>SEMIAUTOMATIC</focusStyle>"
                "<focusLimited>300</focusLimited>"
                "</FocusConfiguration>"
            ).encode("utf-8"),
            headers={"Content-Type": "application/xml"},
            timeout=5,
        )

    def test_set_focus_configuration_supports_custom_values(self):
        camera = HikCamera("127.0.0.1", "user", "pwd")
        response = MagicMock(status_code=200)
        camera.session.put = MagicMock(return_value=response)

        result = camera.set_focus_configuration(
            channel=2,
            focus_style="AUTO",
            focus_limited=180,
        )

        self.assertTrue(result)
        camera.session.put.assert_called_once_with(
            f"{HIK_CONFIG.BASE_URL}/Image/channels/2/focusConfiguration",
            data=(
                '<?xml version="1.0" encoding="UTF-8"?>'
                "<FocusConfiguration>"
                "<focusStyle>AUTO</focusStyle>"
                "<focusLimited>180</focusLimited>"
                "</FocusConfiguration>"
            ).encode("utf-8"),
            headers={"Content-Type": "application/xml"},
            timeout=5,
        )

    def test_set_focus_configuration_rejects_invalid_focus_style(self):
        camera = HikCamera("127.0.0.1", "user", "pwd")
        camera.session.put = MagicMock()

        result = camera.set_focus_configuration(focus_style="INVALID")

        self.assertFalse(result)
        camera.session.put.assert_not_called()

    def test_set_focus_configuration_rejects_non_integer_focus_limited(self):
        camera = HikCamera("127.0.0.1", "user", "pwd")
        camera.session.put = MagicMock()

        result = camera.set_focus_configuration(focus_limited="abc")

        self.assertFalse(result)
        camera.session.put.assert_not_called()

    def test_set_focus_configuration_returns_false_when_request_fails(self):
        camera = HikCamera("127.0.0.1", "user", "pwd")
        response = MagicMock(status_code=500, text="error")
        camera.session.put = MagicMock(return_value=response)

        result = camera.set_focus_configuration()

        self.assertFalse(result)

    def test_is_isapi_available_returns_true_when_device_info_is_accessible(self):
        camera = HikCamera("127.0.0.1", "user", "pwd")
        response = MagicMock(status_code=200)
        camera.session.get = MagicMock(return_value=response)

        result = camera.is_isapi_available(timeout=3)

        self.assertTrue(result)
        camera.session.get.assert_called_once_with(
            f"{HIK_CONFIG.BASE_URL}/System/deviceInfo",
            timeout=3,
        )

    def test_is_isapi_available_returns_false_when_request_raises_exception(self):
        camera = HikCamera("127.0.0.1", "user", "pwd")
        camera.session.get = MagicMock(side_effect=Exception("network error"))

        result = camera.is_isapi_available(timeout=3)

        self.assertFalse(result)

    @patch("hik_camera.time.sleep")
    def test_wait_until_isapi_available_returns_true_after_retries(self, mock_sleep):
        camera = HikCamera("127.0.0.1", "user", "pwd")
        camera.is_isapi_available = MagicMock(side_effect=[False, False, True])

        with patch("hik_camera.time.monotonic", side_effect=[0.0, 0.1, 0.2]):
            result = camera.wait_until_isapi_available(timeout=2, interval=0.5)

        self.assertTrue(result)
        self.assertEqual(camera.is_isapi_available.call_count, 3)
        self.assertEqual(mock_sleep.call_count, 2)

    @patch("hik_camera.time.sleep")
    def test_wait_until_isapi_available_returns_false_after_timeout(self, mock_sleep):
        camera = HikCamera("127.0.0.1", "user", "pwd")
        camera.is_isapi_available = MagicMock(return_value=False)

        with patch("hik_camera.time.monotonic", side_effect=[0.0, 0.4, 0.8, 1.2]):
            result = camera.wait_until_isapi_available(timeout=1, interval=0.2)

        self.assertFalse(result)
        self.assertEqual(camera.is_isapi_available.call_count, 3)
        self.assertEqual(mock_sleep.call_count, 2)

    def test_api_test_returns_status_code_and_xml_response(self):
        camera = HikCamera("127.0.0.1", "user", "pwd")
        response = MagicMock(status_code=200, text="<ResponseStatus>OK</ResponseStatus>")
        camera.session.get = MagicMock(return_value=response)

        result = camera.api_test("/ISAPI/System/deviceInfo")

        self.assertEqual(
            result,
            {
                "status_code": 200,
                "xml": "<ResponseStatus>OK</ResponseStatus>",
            },
        )
        camera.session.get.assert_called_once_with("/ISAPI/System/deviceInfo", timeout=5)

    def test_api_test_keeps_non_200_status_code_and_xml_response(self):
        camera = HikCamera("127.0.0.1", "user", "pwd")
        response = MagicMock(status_code=404, text="<ResponseStatus>Not Found</ResponseStatus>")
        camera.session.get = MagicMock(return_value=response)

        result = camera.api_test("/ISAPI/invalid")

        self.assertEqual(
            result,
            {
                "status_code": 404,
                "xml": "<ResponseStatus>Not Found</ResponseStatus>",
            },
        )

    def test_api_test_returns_none_when_request_raises_exception(self):
        camera = HikCamera("127.0.0.1", "user", "pwd")
        camera.session.get = MagicMock(side_effect=Exception("network error"))

        result = camera.api_test("/ISAPI/System/deviceInfo")

        self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()
