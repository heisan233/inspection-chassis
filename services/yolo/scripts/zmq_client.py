from __future__ import annotations

import argparse
import base64
import json
from pathlib import Path

import zmq


def main() -> int:
    parser = argparse.ArgumentParser(description="Send one image to the vision service")
    parser.add_argument("image", type=Path)
    parser.add_argument("--address", default="tcp://127.0.0.1:8092")
    parser.add_argument("--preset-point", default="jetson-test")
    parser.add_argument("--timeout-ms", type=int, default=60000)
    args = parser.parse_args()

    if not args.image.is_file():
        raise FileNotFoundError(args.image)

    request = {
        "action": "inspect",
        "preset_point": args.preset_point,
        "detect_mode": "VISION",
        "image": base64.b64encode(args.image.read_bytes()).decode("ascii"),
    }

    context = zmq.Context()
    socket = context.socket(zmq.REQ)
    socket.setsockopt(zmq.LINGER, 0)
    socket.setsockopt(zmq.RCVTIMEO, args.timeout_ms)
    socket.connect(args.address)
    try:
        socket.send_json(request)
        response = socket.recv_json()
    except zmq.Again as exc:
        raise TimeoutError(f"vision service timed out after {args.timeout_ms} ms") from exc
    finally:
        socket.close()
        context.term()

    print(json.dumps(response, ensure_ascii=False, indent=2))
    return 0 if response.get("code") == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

