#!/usr/bin/env python3

import argparse
import datetime as dt
import pathlib
import re
import sys


ALERT_PATTERN = re.compile(r'(\[(?:WARN|ERROR|FATAL)\])|(^|[\s:])(?:warning|error|fatal):', re.IGNORECASE)
ROS_LINE_PATTERN = re.compile(
    r'^\[(?P<level>[A-Z]+)\]\s+\[(?P<stamp>[0-9.]+)\]\s+\[(?P<logger>[^\]]+)\]:\s*(?P<message>.*)$'
)


def iter_log_files(log_dir: pathlib.Path):
    for path in sorted(log_dir.rglob('*.log')):
        if path.name in {'combined.log', 'alerts.log'}:
            continue
        yield path


def parse_lines(log_dir: pathlib.Path):
    events = []
    alerts_by_file: dict[pathlib.Path, list[str]] = {}

    for path in iter_log_files(log_dir):
        rel = path.relative_to(log_dir)
        try:
            lines = path.read_text(encoding='utf-8', errors='replace').splitlines()
        except OSError as exc:
            alerts_by_file.setdefault(rel, []).append(f'<<failed to read: {exc}>>')
            continue

        for index, line in enumerate(lines, start=1):
            match = ROS_LINE_PATTERN.match(line)
            if match:
                stamp = float(match.group('stamp'))
                local_time = dt.datetime.fromtimestamp(stamp).astimezone().strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]
                rendered = (
                    f'[{local_time}] [{match.group("stamp")}] [{match.group("logger")}] '
                    f'[{match.group("level")}] {match.group("message")} '
                    f'({rel}:{index})'
                )
                events.append((stamp, rendered))
            else:
                events.append((float('inf'), f'[unparsed] {line} ({rel}:{index})'))

            if ALERT_PATTERN.search(line):
                alerts_by_file.setdefault(rel, []).append(line)

    return events, alerts_by_file


def write_combined(log_dir: pathlib.Path, events) -> pathlib.Path:
    output = log_dir / 'combined.log'
    lines = [f'# Combined ROS log for {log_dir}']
    for _, event in sorted(events, key=lambda item: item[0]):
        lines.append(event)
    output.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return output


def write_alerts(log_dir: pathlib.Path, alerts_by_file) -> pathlib.Path:
    output = log_dir / 'alerts.log'
    lines = [f'# ROS alert summary for {log_dir}']
    if not alerts_by_file:
        lines.append('No WARN/ERROR/FATAL lines found.')
    else:
        for rel, entries in alerts_by_file.items():
            lines.append('')
            lines.append(f'## {rel}')
            lines.extend(entries)
    output.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return output


def resolve_log_dir(log_dir_arg: str | None, base_dir_arg: str | None) -> pathlib.Path:
    if log_dir_arg:
        return pathlib.Path(log_dir_arg).expanduser().resolve()

    base_dir = pathlib.Path(base_dir_arg).expanduser().resolve() if base_dir_arg else pathlib.Path('~/.ros/ws_nav_logs').expanduser().resolve()
    return (base_dir / 'latest').resolve()


def main() -> int:
    parser = argparse.ArgumentParser(description='Generate combined and alert-focused ROS logs for a run directory.')
    parser.add_argument('--log-dir', help='Per-run ROS log directory; defaults to <base-dir>/latest')
    parser.add_argument('--base-dir', help='Root ROS log directory; defaults to ~/.ros/ws_nav_logs')
    args = parser.parse_args()

    log_dir = resolve_log_dir(args.log_dir, args.base_dir)
    if not log_dir.exists() or not log_dir.is_dir():
        print(f'log directory does not exist: {log_dir}', file=sys.stderr)
        return 1

    events, alerts_by_file = parse_lines(log_dir)
    write_combined(log_dir, events)
    write_alerts(log_dir, alerts_by_file)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
