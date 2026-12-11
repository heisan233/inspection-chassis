#!/usr/bin/env bash
set -euo pipefail

project_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
image_name="${INSPECTION_VISION_IMAGE:-inspection-vision:jetson-jp621}"
container_name="${INSPECTION_VISION_CONTAINER:-inspection-vision}"

build_image() {
  docker build \
    --network host \
    --file "${project_dir}/Dockerfile.jetson" \
    --tag "${image_name}" \
    "${project_dir}"
}

start_container() {
  mkdir -p "${project_dir}/result"
  if docker container inspect "${container_name}" >/dev/null 2>&1; then
    docker rm --force "${container_name}" >/dev/null
  fi
  docker run --detach \
    --name "${container_name}" \
    --restart unless-stopped \
    --runtime nvidia \
    --network host \
    --shm-size 1g \
    --env PYTHONPATH=/app/src \
    --env PYTHONUNBUFFERED=1 \
    --env YOLO_CONFIG_DIR=/tmp/Ultralytics \
    --volume "${project_dir}/src:/app/src:ro" \
    --volume "${project_dir}/config:/app/config:ro" \
    --volume "${project_dir}/resource:/app/resource:ro" \
    --volume "${project_dir}/scripts:/app/scripts:ro" \
    --volume "${project_dir}/result:/app/result" \
    "${image_name}"
}

case "${1:-up}" in
  build)
    build_image
    ;;
  up)
    start_container
    ;;
  rebuild)
    build_image
    start_container
    ;;
  down)
    docker rm --force "${container_name}" 2>/dev/null || true
    ;;
  restart)
    docker restart "${container_name}"
    ;;
  logs)
    docker logs --follow "${container_name}"
    ;;
  status)
    docker ps --filter "name=^/${container_name}$" \
      --format 'table {{.Names}}\t{{.Image}}\t{{.Status}}\t{{.Ports}}'
    ;;
  test)
    docker run --rm \
      --runtime nvidia \
      --network host \
      --shm-size 1g \
      --env PYTHONPATH=/app/src \
      --env PYTHONDONTWRITEBYTECODE=1 \
      --volume "${project_dir}/src:/app/src:ro" \
      --volume "${project_dir}/config:/app/config:ro" \
      --volume "${project_dir}/resource:/app/resource:ro" \
      --volume "${project_dir}/tests:/app/tests:ro" \
      "${image_name}" \
      python -m unittest discover -s /app/tests -v
    ;;
  *)
    echo "Usage: $0 {build|up|rebuild|down|restart|logs|status|test}" >&2
    exit 2
    ;;
esac
