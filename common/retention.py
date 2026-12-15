"""Preview expired inspection files. Removal requires explicit --apply."""

import argparse
import re
import time

from common.settings import Settings

RULES = [
    ("raw", r"images/\d{8}/[\w-]+/[\w-]+_raw\.jpg"),
    ("detected", r"vision/detected/\d{8}/\d+_detected\.jpg"),
    ("results", r"vision/data/\d{8}/\d+_data\.json"),
    ("results", r"results/\d{8}/[a-f0-9]{32}/(?:summary|task|[\w-]+/[a-f0-9]{32}_result)\.json"),
]


def expired(settings):
    root = settings.data.resolve()
    if root == root.parent or (root / "results/active.json").exists():
        raise RuntimeError("不允许使用根目录或在巡检过程中清理")
    days = settings.app["retention_days"]
    if any(type(value) is not int or value < 1 for value in days.values()):
        raise ValueError("保留天数必须为正整数")
    now = time.time()
    for folder in ("images", "vision", "results"):
        base = root / folder
        if base.is_symlink():
            continue
        for path in base.rglob("*"):
            if path.is_symlink() or not path.is_file() or path.resolve() != path:
                continue
            for rule, pattern in RULES:
                if (
                    re.fullmatch(pattern, path.relative_to(root).as_posix())
                    and now - path.stat().st_mtime > days[rule] * 86400
                ):
                    yield path
                    break


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    options = parser.parse_args()
    settings = Settings()
    for path in expired(settings):
        print(path)
        if options.apply:
            path.unlink()


if __name__ == "__main__":
    main()
