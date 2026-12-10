#!/usr/bin/env bash

app_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)" || exit 1
cd -- "$app_dir" || exit 1
source .venv/bin/activate || exit 1

exec .venv/bin/inspection-robot-app "$@"
