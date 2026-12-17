"""Hold a shared lock across exec so a running service cannot change modes."""
import fcntl
import os
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
fcntl.flock(fd, fcntl.LOCK_SH)
mode = "debug" if (root / "debug").exists() else "inspection"
if sys.argv[1] != mode:
    raise SystemExit(f"当前模式为 {mode}，请先运行 scripts/mode.sh 切换模式")
os.set_inheritable(fd, True)
os.execvp(sys.argv[2], sys.argv[2:])
