#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
source scripts/lib/inspection.sh
compose --profile navigation config -q
compose ps
./scripts/inspection status
compose exec -T control python -c "from common.protocols import request; print(request('tcp://127.0.0.1:8091', {'action':'health'}, 10000))"
