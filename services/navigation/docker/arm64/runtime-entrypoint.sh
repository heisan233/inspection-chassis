#!/usr/bin/env bash
set -e

source /opt/ros/humble/setup.bash
source /artifacts/install/setup.bash
exec "$@"
