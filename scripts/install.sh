#!/usr/bin/env bash
set -eu
cd -- "$(dirname -- "$0")/.."
desktop="$(xdg-user-dir DESKTOP)"
test -n "$desktop" && test "$desktop" != "$HOME" && test -d "$desktop"
for action in start stop status; do
    target="$desktop/inspection-$action.desktop"
    if [[ -e "$target" ]]; then
        echo "已存在，跳过：$target"
        continue
    fi
    sed "s|@ROOT@|$PWD|g" "deploy/desktop/$action.desktop" > "$target"
    chmod +x "$target"
done
