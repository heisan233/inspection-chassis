"""相机预览与参数调整 Web 工具。

启动: python scripts/camera_web.py
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SOURCE_ROOTS = (
    REPO_ROOT / "src",
    REPO_ROOT / "inspection_vision" / "src",
)

for source_root in reversed(SOURCE_ROOTS):
    source_root_str = str(source_root)
    if source_root_str not in sys.path:
        sys.path.insert(0, source_root_str)

import uvicorn
from inspection_robot.camera_web.app import create_app

app = create_app()

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8080)
