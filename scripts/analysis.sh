#!/usr/bin/env sh
# Like scripts/dev.sh, but in the analysis image (dev image + matplotlib). No network at run time.
# Usage: sh scripts/analysis.sh python scripts/make_figures.py
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
case "$(uname -s)" in MINGW*|MSYS*|CYGWIN*) ROOT_HOST="$(cygpath -w "$ROOT")"; export MSYS_NO_PATHCONV=1;; *) ROOT_HOST="$ROOT";; esac
docker image inspect iiot-analysis:0.1 >/dev/null 2>&1 || docker build -t iiot-analysis:0.1 -f "$ROOT/docker/analysis.Dockerfile" "$ROOT/docker"
exec docker run --rm --network none -e MPLCONFIGDIR=/tmp/mpl -v "$ROOT_HOST:/work" iiot-analysis:0.1 "$@"
