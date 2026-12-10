#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

DEFAULT_PYTHON="${REPO_ROOT}/.venv/bin/python"
if [[ -x "${DEFAULT_PYTHON}" ]]; then
  PYTHON_BIN="${PYTHON_BIN:-${DEFAULT_PYTHON}}"
else
  PYTHON_BIN="${PYTHON_BIN:-python3}"
fi

OUTPUT_DIR="${OUTPUT_DIR:-${REPO_ROOT}/dist/nuitka-onefile}"
ENTRY_SCRIPT="${REPO_ROOT}/scripts/nuitka_entry.py"
APP_NAME="${APP_NAME:-inspection-robot-app}"
RESOURCE_FILE="${REPO_ROOT}/src/inspection_robot/resource/app.yaml"
CACHE_ROOT="${CACHE_ROOT:-${REPO_ROOT}/.cache}"

mkdir -p "${OUTPUT_DIR}"
mkdir -p "${CACHE_ROOT}"

export PYTHONPATH="${REPO_ROOT}/src:${REPO_ROOT}/inspection_vision/src${PYTHONPATH:+:${PYTHONPATH}}"
export XDG_CACHE_HOME="${CACHE_ROOT}"

exec "${PYTHON_BIN}" -m nuitka \
  --onefile \
  --remove-output \
  --output-dir="${OUTPUT_DIR}" \
  --output-filename="${APP_NAME}" \
  --include-package=inspection_robot \
  --include-package=inspection_vision \
  --include-data-files="${RESOURCE_FILE}=inspection_robot/resource/app.yaml" \
  "${ENTRY_SCRIPT}"
