import os
from dataclasses import dataclass
from pathlib import Path

import yaml


def _default_config_path() -> Path:
    return Path(__file__).resolve().parent.parent.parent / "config" / "app.yaml"


def load_app_config(config_path: str | Path | None = None) -> Path:
    """加载 / 重新加载应用配置。

    优先级: 参数 > 环境变量 INSPECTION_ROBOT_CONFIG > 默认路径
    """
    path = Path(
        config_path
        or os.environ.get("INSPECTION_ROBOT_CONFIG")
        or _default_config_path()
    )

    with open(path, encoding="utf-8") as f:
        cfg: dict = yaml.safe_load(f)

    # ── ZMQ ──
    zmq_cfg = cfg.get("zmq", {})
    global ZMQ_BIND_ADDRESS, VM_MODEL_ZMQ_ADDRESS, VM_LOCATOR_ZMQ_ADDRESS
    global VM_READER_ZMQ_ADDRESS, ZMQ_RECV_TIMEOUT_MS
    ZMQ_BIND_ADDRESS = zmq_cfg.get("bind_address", "tcp://*:8091")
    VM_MODEL_ZMQ_ADDRESS = zmq_cfg.get("vm_model_address", "tcp://127.0.0.1:8092")
    VM_LOCATOR_ZMQ_ADDRESS = zmq_cfg.get("vm_locator_address", "tcp://127.0.0.1:8092")
    VM_READER_ZMQ_ADDRESS = zmq_cfg.get("vm_reader_address", "tcp://127.0.0.1:8093")
    ZMQ_RECV_TIMEOUT_MS = zmq_cfg.get("recv_timeout_ms", 10000)

    # ── Detection ──
    detection = cfg.get("detection", {})
    global SAVE_DETECTION_IMAGE, DETECTION_IMAGE_DIR, IMAGE_ROTATION
    SAVE_DETECTION_IMAGE = detection.get("save_image", False)
    DETECTION_IMAGE_DIR = detection.get(
        "image_dir", "/mnt/nvme2t/liyihan/data/cam/images"
    )
    IMAGE_ROTATION = detection.get("image_rotation", {})

    # ── Vision Pipeline ──
    global VISION_PIPELINE_CONFIG_PATH
    vision = cfg.get("vision_pipeline", {})
    VISION_PIPELINE_CONFIG_PATH = vision.get(
        "config_path", "inspection_vision/config/app.yaml"
    )

    # ── HikCamera ──
    hik = cfg.get("hik_camera", {})
    global HIK_CONFIG
    HIK_CONFIG = HikConfig(
        IP=hik.get("ip", "192.168.192.19"),
        USER=hik.get("user", "admin"),
        PASSWORD=hik.get("password", ""),
        CHANNEL=hik.get("channel", 1),
    )

    # ── PelcoD ──
    pelco = cfg.get("pelco_d", {})
    PelcoDConfig.PORT = pelco.get("port", "/dev/ttyTHS1")
    PelcoDConfig.BAUDRATE = pelco.get("baudrate", 9600)
    PelcoDConfig.ADDRESS = pelco.get("address", 1)

    return path


@dataclass(frozen=True)
class HikConfig:
    IP: str
    USER: str
    PASSWORD: str
    CHANNEL: int

    @property
    def BASE_URL(self):
        return f"http://{self.IP}/ISAPI"


class PelcoDConfig:
    PORT: str
    BAUDRATE: int
    ADDRESS: int


# 模块导入时自动加载默认配置
load_app_config()
