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

OUTPUT_DIR="${OUTPUT_DIR:-${REPO_ROOT}/dist/nuitka-protect}"
ENTRY_SCRIPT="${REPO_ROOT}/scripts/nuitka_entry.py"
CACHE_ROOT="${CACHE_ROOT:-${REPO_ROOT}/.cache}"
APP_NAME="${APP_NAME:-inspection-robot-app}"
PYTHON_VERSION_MM="$("${PYTHON_BIN}" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
PYTHONHOME_DEFAULT="$("${PYTHON_BIN}" -c 'import sys; print(sys.base_prefix)')"
SITE_PACKAGES_DEFAULT="$("${PYTHON_BIN}" -c 'import site; print(next(path for path in site.getsitepackages() if path.endswith("site-packages")))')"
STDLIB_DEFAULT="${PYTHONHOME_DEFAULT}/lib/python${PYTHON_VERSION_MM}"
LIB_DYNLOAD_DEFAULT="${STDLIB_DEFAULT}/lib-dynload"

mkdir -p "${OUTPUT_DIR}"
mkdir -p "${CACHE_ROOT}"

export PYTHONPATH="${REPO_ROOT}/src:${REPO_ROOT}/inspection_vision/src${PYTHONPATH:+:${PYTHONPATH}}"
export XDG_CACHE_HOME="${CACHE_ROOT}"

"${PYTHON_BIN}" -m nuitka \
  --remove-output \
  --output-dir="${OUTPUT_DIR}" \
  --output-filename="${APP_NAME}" \
  --include-package=inspection_robot \
  --include-package=inspection_vision \
  "${ENTRY_SCRIPT}"

WRAPPER_PATH="${OUTPUT_DIR}/${APP_NAME}.sh"
cat > "${WRAPPER_PATH}" <<EOF
#!/bin/sh
SCRIPT=\$(readlink -f "\$0")
SCRIPT_PATH=\$(dirname "\$SCRIPT")

PYTHONHOME="\${PYTHONHOME_OVERRIDE:-${PYTHONHOME_DEFAULT}}"
SITE_PACKAGES="\${SITE_PACKAGES_OVERRIDE:-${SITE_PACKAGES_DEFAULT}}"
STDLIB="\${STDLIB_OVERRIDE:-${STDLIB_DEFAULT}}"
LIB_DYNLOAD="\${LIB_DYNLOAD_OVERRIDE:-${LIB_DYNLOAD_DEFAULT}}"
PYTHONPATH_ENTRIES="\${STDLIB}:\${LIB_DYNLOAD}:\${SITE_PACKAGES}"

if [ -n "\${EXTRA_PYTHONPATH:-}" ]; then
  PYTHONPATH_ENTRIES="\${PYTHONPATH_ENTRIES}:\${EXTRA_PYTHONPATH}"
fi

export PYTHONHOME
export NUITKA_PYTHONPATH="\${PYTHONPATH_ENTRIES}"
export PYTHONPATH="\${PYTHONPATH_ENTRIES}"

exec "\${SCRIPT_PATH}/${APP_NAME}" "\$@"
EOF

chmod +x "${WRAPPER_PATH}"
