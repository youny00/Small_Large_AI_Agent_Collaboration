#!/usr/bin/env sh
# Run a command inside the pinned dev container with the repo mounted at /work.
# Usage: sh scripts/dev.sh pytest -q
#        sh scripts/dev.sh python scripts/audit_data.py --config configs/study.yaml
# --network none: no network access at all during tests/audits.
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
case "$(uname -s)" in MINGW*|MSYS*|CYGWIN*) ROOT_HOST="$(cygpath -w "$ROOT")"; export MSYS_NO_PATHCONV=1;; *) ROOT_HOST="$ROOT";; esac
docker image inspect iiot-dev:0.2 >/dev/null 2>&1 || docker build -t iiot-dev:0.2 -f "$ROOT/docker/dev.Dockerfile" "$ROOT"
exec docker run --rm --network none -v "$ROOT_HOST:/work" iiot-dev:0.2 "$@"
