import base64
from contextlib import contextmanager
import signal
from pathlib import Path
from dataclasses import asdict
from inspection_robot.interface import InspectionRequest


def recv_request(socket):
    payload = socket.recv_json()
    return InspectionRequest(**payload)


def send_response(socket, response):
    socket.send_json(asdict(response))


def image_bytes_to_base64(image_bytes):
    return base64.b64encode(image_bytes).decode("utf-8")


def raise_interrupt_on_signal(_signum, _frame):
    raise KeyboardInterrupt()


@contextmanager
def termination_signals_as_keyboard_interrupt():
    handled_signals = (signal.SIGINT, signal.SIGTERM)
    original_handlers = {
        handled_signal: signal.getsignal(handled_signal)
        for handled_signal in handled_signals
    }

    for handled_signal in handled_signals:
        signal.signal(handled_signal, raise_interrupt_on_signal)

    try:
        yield
    finally:
        for handled_signal, original_handler in original_handlers.items():
            signal.signal(handled_signal, original_handler)


def _suffix_from_content_type(content_type):
    if not content_type:
        return None

    normalized = content_type.split(";")[0].strip().lower()
    content_type_map = {
        "image/jpeg": ".jpg",
        "image/jpg": ".jpg",
        "image/png": ".png",
        "image/gif": ".gif",
        "image/bmp": ".bmp",
        "image/webp": ".webp",
    }
    return content_type_map.get(normalized)


def _suffix_from_file_signature(data):
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"GIF87a") or data.startswith(b"GIF89a"):
        return ".gif"
    if data.startswith(b"BM"):
        return ".bmp"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return ".webp"
    return None


def save_bytes_to_path(data, target_path, content_type=None):
    path = Path(target_path)
    if not path.suffix:
        suffix = (
            _suffix_from_content_type(content_type)
            or _suffix_from_file_signature(data)
            or ".jpg"
        )
        path = path.with_suffix(suffix)

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path
