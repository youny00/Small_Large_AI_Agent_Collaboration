#!/usr/bin/env sh
# Run several scenarios on one seed's cohort block (D-034), one lab run each.
# Usage: sh scripts/run_matrix.sh <RUN_PREFIX> <synthetic|live> <COHORT> <SEED> [N_CAP] -- <SCENARIO_ID>...
#   run ids: <RUN_PREFIX>_<SCENARIO_ID>_s<SEED>; N_CAP (optional) truncates the block for smoke tests.
#   Env INFERENCE_CACHE (off|write|readwrite) is passed through to run_lab.sh.
# Stops at the first run whose verification fails.
set -eu
PREFIX=$1; MODE=$2; COHORT=$3; SEED=$4; shift 4
NCAP=""; if [ "${1:-}" != "--" ]; then NCAP=$1; shift; fi
[ "${1:-}" = "--" ] && shift
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
read OFFSET N <<EOF2
$(sh scripts/dev.sh python -c "
import json,sys; sys.path.insert(0,'src')
from iiot_agent.scenarios import block_bounds
n=json.load(open('data/manifests/incidents_manifest.json'))['cohorts']['$COHORT']['built']
o,k=block_bounds(n,$SEED); print(o, min(k,int('${NCAP:-0}') or k))" | tr -d '\r')
EOF2
echo "block: cohort=$COHORT seed=$SEED offset=$OFFSET n=$N"
for S in "$@"; do
  sh scripts/run_lab.sh "${PREFIX}_${S}_s${SEED}" "$MODE" "$S" "$COHORT" "$N" "$OFFSET" "$SEED" >/dev/null 2>&1 \
    && echo "OK   ${PREFIX}_${S}_s${SEED}" || { echo "FAIL ${PREFIX}_${S}_s${SEED}"; exit 1; }
done
