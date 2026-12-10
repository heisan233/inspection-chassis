import datetime as _datetime
import os
import pathlib


def build_run_log_dir(base_dir: str, run_name: str, now: _datetime.datetime | None = None) -> str:
    now = now or _datetime.datetime.now()
    stamp = now.strftime('%Y-%m-%d-%H-%M-%S')
    return str(pathlib.Path(base_dir).expanduser() / f'{stamp}-{run_name}')


def prepare_run_log_dir(log_dir: str) -> None:
    run_dir = pathlib.Path(log_dir).expanduser()
    run_dir.mkdir(parents=True, exist_ok=True)

    latest_link = run_dir.parent / 'latest'
    tmp_link = run_dir.parent / '.latest.tmp'
    if tmp_link.exists() or tmp_link.is_symlink():
        tmp_link.unlink()
    tmp_link.symlink_to(run_dir.name)
    os.replace(tmp_link, latest_link)
