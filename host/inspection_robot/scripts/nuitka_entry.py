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

from inspection_robot.app import launch


if __name__ == "__main__":
    launch()
