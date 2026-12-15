#!/usr/bin/env bash
set -eu
cd -- "$(dirname -- "$0")/.."
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$PWD:$PWD/apps/inspection_manager/src:$PWD/services/inspection_control/src:$PWD/services/yolo/src${PYTHONPATH:+:$PYTHONPATH}"
python3 -m unittest discover -s tests/integration -v
cd services/yolo
python3 -m unittest discover -s tests -v
