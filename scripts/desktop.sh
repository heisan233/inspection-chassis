#!/usr/bin/env bash
set -u
cd -- "$(dirname -- "$0")/.."
./scripts/inspection "$@"
read -rp '按回车关闭窗口'
