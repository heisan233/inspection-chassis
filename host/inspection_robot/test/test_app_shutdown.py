import unittest
import signal
from unittest.mock import MagicMock, patch

from inspection_robot.app import launch
from inspection_robot.utils import (
    raise_interrupt_on_signal,
    termination_signals_as_keyboard_interrupt,
)


class LaunchShutdownTests(unittest.TestCase):
    @patch("inspection_robot.utils.signal.signal")
    @patch("inspection_robot.utils.signal.getsignal")
    def test_termination_signal_handlers_are_installed_and_restored(
        self,
        getsignal_mock,
        signal_mock,
    ):
        original_sigint_handler = object()
        original_sigterm_handler = object()
        getsignal_mock.side_effect = [
            original_sigint_handler,
            original_sigterm_handler,
        ]

        with termination_signals_as_keyboard_interrupt():
            pass

        self.assertEqual(getsignal_mock.call_args_list[0].args, (signal.SIGINT,))
        self.assertEqual(getsignal_mock.call_args_list[1].args, (signal.SIGTERM,))
        self.assertEqual(signal_mock.call_args_list[0].args, (signal.SIGINT, raise_interrupt_on_signal))
        self.assertEqual(signal_mock.call_args_list[1].args, (signal.SIGTERM, raise_interrupt_on_signal))
        self.assertEqual(signal_mock.call_args_list[2].args, (signal.SIGINT, original_sigint_handler))
        self.assertEqual(signal_mock.call_args_list[3].args, (signal.SIGTERM, original_sigterm_handler))

    def test_sigterm_handler_raises_keyboard_interrupt(self):
        with self.assertRaises(KeyboardInterrupt):
            raise_interrupt_on_signal(signal.SIGTERM, None)

    @patch("inspection_robot.app.logger")
    @patch("inspection_robot.app.recv_request")
    @patch("inspection_robot.app.zmq.Context")
    @patch("inspection_robot.app.VMModelClient")
    @patch("inspection_robot.app.HikCamera")
    @patch("inspection_robot.app.PelcoDController")
    def test_launch_closes_zmq_resources_on_keyboard_interrupt(
        self,
        pelco_controller_cls,
        hik_camera_cls,
        vm_model_client_cls,
        context_cls,
        recv_request_mock,
        logger_mock,
    ):
        camera = MagicMock()
        camera.get_preset_list.return_value = []
        camera.build_preset_name_dict.return_value = {}
        hik_camera_cls.return_value = camera
        controller = MagicMock()
        pelco_controller_cls.return_value = controller

        context = MagicMock()
        socket = MagicMock()
        context.socket.return_value = socket
        context_cls.return_value = context
        recv_request_mock.side_effect = KeyboardInterrupt()

        result = launch()

        self.assertIsNone(result)
        socket.close.assert_called_once_with(0)
        context.term.assert_called_once_with()
        vm_model_client_cls.return_value.close.assert_called_once_with()
        controller.close.assert_called_once_with()
        logger_mock.info.assert_any_call("收到中断信号，准备退出服务")
        logger_mock.complete.assert_called_once_with()

    @patch("inspection_robot.app.logger")
    @patch("inspection_robot.app.zmq.Context")
    @patch("inspection_robot.app.VMModelClient")
    @patch("inspection_robot.app.HikCamera")
    def test_launch_handles_keyboard_interrupt_during_startup(
        self,
        hik_camera_cls,
        vm_model_client_cls,
        context_cls,
        logger_mock,
    ):
        camera = MagicMock()
        camera.wait_until_isapi_available.side_effect = KeyboardInterrupt()
        hik_camera_cls.return_value = camera

        result = launch()

        self.assertIsNone(result)
        vm_model_client_cls.assert_not_called()
        context_cls.assert_not_called()
        camera.close.assert_called_once_with()
        logger_mock.info.assert_any_call("收到中断信号，准备退出服务")
        logger_mock.complete.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
