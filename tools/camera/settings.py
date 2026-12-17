import os
from pathlib import Path

import yaml

camera = yaml.safe_load(Path("/hardware.yaml").read_text())["camera"]
password = os.environ.get("CAMERA_PASSWORD")
if not password:
    raise SystemExit("请在机器人 .env 配置 CAMERA_PASSWORD")
