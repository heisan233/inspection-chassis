import logging
import os
import re
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

import yaml


def read_yaml(path):
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"配置不是映射: {path}")
    return data


def identifier(name):
    if not isinstance(name, str) or not re.fullmatch(r"[\w-]{1,80}", name):
        raise ValueError(f"无效的目录标识: {name!r}")
    return name


class Settings:
    def __init__(self, root=None, data=None):
        root = Path(
            root or os.environ.get("CONFIG_ROOT", Path(__file__).resolve().parents[1] / "config")
        )
        self.data = Path(data or os.environ.get("DATA_ROOT", "/data"))
        self.robot = identifier(os.getenv("ROBOT_ID", "robot_001"))
        self.site = identifier(os.getenv("SITE_ID", "shenzhen"))
        self.site_dir = root / "sites" / self.site
        self.hardware = read_yaml(root / "robots" / self.robot / "hardware.yaml")
        self.app = read_yaml(root / "defaults/app.yaml")
        for name in ("control_endpoint", "vision_endpoint"):
            self.app[name] = os.getenv(name.upper(), self.app[name])
        for name in ("control_timeout_ms", "vision_timeout_ms", "navigation_timeout_s"):
            if not isinstance(self.app[name], int) or self.app[name] <= 0:
                raise ValueError(f"无效超时: {name}")

    def logging(self, service):
        folder = self.data / "logs" / service
        folder.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(name)s %(message)s",
            handlers=[
                logging.StreamHandler(),
                TimedRotatingFileHandler(
                    folder / "app.log",
                    when="midnight",
                    backupCount=self.app["retention_days"]["logs"],
                    encoding="utf-8",
                ),
            ],
        )
