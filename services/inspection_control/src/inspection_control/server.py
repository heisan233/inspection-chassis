import logging
from contextlib import closing

import zmq

from common.settings import Settings

from .camera.devices import Camera
from .inspection import Inspection


def serve(socket, processor, shutdown):
    while not shutdown.is_set():
        if not socket.poll(250):
            continue
        try:
            payload = socket.recv_json()
        except ValueError:
            payload = None
        socket.send_json(processor.process(payload))


def main():
    import os
    import signal
    import threading

    settings = Settings()
    settings.logging("control")
    if not os.getenv("CAMERA_PASSWORD"):
        raise SystemExit("未配置 CAMERA_PASSWORD")
    shutdown = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: shutdown.set())
    with (
        zmq.Context() as context,
        context.socket(zmq.REP) as socket,
        closing(Camera(settings.hardware)) as camera,
    ):
        socket.linger = 0
        socket.bind(settings.app["control_endpoint"])
        logging.info("巡检控制服务监听 %s", settings.app["control_endpoint"])
        serve(
            socket,
            Inspection(settings, camera, enabled=os.getenv("ENABLE_MOTION") == "true"),
            shutdown,
        )


if __name__ == "__main__":
    main()
