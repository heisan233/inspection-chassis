#!/usr/bin/env bash
set -eu
cd -- "$(dirname -- "$0")/.."
docker compose --profile navigation config -q
docker compose ps
./scripts/inspection status
docker compose exec -T control python -c "from common.protocols import request; print(request('tcp://127.0.0.1:8091', {'action':'health'}, 10000))"
