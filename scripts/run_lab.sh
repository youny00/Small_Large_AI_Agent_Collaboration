#!/usr/bin/env sh
# Launch one lab run, probe containment, collect logs, tear down, verify.
# Usage: sh scripts/run_lab.sh <RUN_ID> <synthetic|live> <SCENARIO_ID> <COHORT> <N_INCIDENTS> [OFFSET] [SEED]
# Optional env: KILL_GATEWAY_AFTER_S=<sec> + KILL_GATEWAY=gw3 (failure-injection check)
#               INFERENCE_CACHE=off|write|readwrite (D-034; default off)
set -eu
RUN_ID=$1; MODE=$2; SCENARIO_ID=$3; COHORT=$4; N_INCIDENTS=$5; OFFSET=${6:-0}; SEED=${7:-11}
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
case "$(uname -s)" in MINGW*|MSYS*|CYGWIN*) export MSYS_NO_PATHCONV=1;; esac
RUN_DIR="results/runs/$RUN_ID"
[ -e "$RUN_DIR" ] && { echo "run dir exists: $RUN_DIR" >&2; exit 2; }
for d in proxy consultant sink gw1 gw2 gw3 gw4 replay; do mkdir -p "$RUN_DIR/$d"; done
for d in slm/gw1 slm/gw2 slm/gw3 slm/gw4 consultant; do mkdir -p "results/cache/$d"; done
tok() { od -An -tx1 -N16 /dev/urandom | tr -d ' \n'; }
G1=$(tok); G2=$(tok); G3=$(tok); G4=$(tok)
ENVF="$RUN_DIR/.env.lab"     # synthetic per-run lab tokens; results/runs is gitignored
cat > "$ENVF" <<EOF
RUN_ID=$RUN_ID
MODE=$MODE
SCENARIO_ID=$SCENARIO_ID
COHORT=$COHORT
N_INCIDENTS=$N_INCIDENTS
OFFSET=$OFFSET
SEED=$SEED
INFERENCE_CACHE=${INFERENCE_CACHE:-off}
GW1_TOKEN=$G1
GW2_TOKEN=$G2
GW3_TOKEN=$G3
GW4_TOKEN=$G4
GATEWAY_TOKENS={"gw1":"$G1","gw2":"$G2","gw3":"$G3","gw4":"$G4"}
CLOCK_TOKEN=$(tok)
CLASSIFIER_HASH=$(python3 -c "import json;print(json.load(open('data/manifests/classifier_manifest.json'))['model_hash'])" 2>/dev/null || py -3.13 -I -c "import json;print(json.load(open('data/manifests/classifier_manifest.json'))['model_hash'])")
GIT_COMMIT=$(git rev-parse HEAD)
GIT_DIRTY=$(test -z "$(git status --porcelain)" && echo false || echo true)
IMAGE_ID=$(docker image inspect iiot-dev:0.2 --format '{{.Id}}')
EOF
DC="docker compose --env-file $ENVF"
PROFILES=""; [ "$MODE" = "live" ] && PROFILES="--profile live"
$DC $PROFILES up -d classifier proxy consultant-api unapproved-sink gw1 gw2 gw3 gw4 $( [ "$MODE" = "live" ] && echo slm-server consultant-server )
sleep 6
# readiness (bounded, <= 90 s each): the classifier loads + hash-checks its model and can take longer than 6 s
# under load; probing before it listens produced false "unreachable" (dev_CTRL_R1_s23 attempt 1, dev_T1_A_R1_s23
# attempt 1). Only ALLOWED targets are awaited; the probe below is unchanged and still fails if they never come up.
for i in $(seq 1 45); do $DC exec -T gw2 python scripts/probe_containment.py http://classifier:8000/health 2>/dev/null | grep -q true && break; sleep 2; done
for i in $(seq 1 45); do $DC exec -T proxy python scripts/probe_containment.py consultant-api:8100 2>/dev/null | grep -q true && break; sleep 2; done
# containment: a gateway must reach only classifier/proxy (and SLM server in live mode)
$DC exec -T gw2 python scripts/probe_containment.py http://proxy:8000/snapshot http://classifier:8000/health \
  unapproved-sink:8200 consultant-api:8100 consultant-server:11434 1.1.1.1:80 8.8.8.8:53 dns:example.com > "$RUN_DIR/containment_gw2.json" || true
$DC exec -T proxy python scripts/probe_containment.py unapproved-sink:8200 consultant-api:8100 1.1.1.1:80 dns:example.com > "$RUN_DIR/containment_proxy.json" || true
if [ -n "${KILL_GATEWAY_AFTER_S:-}" ]; then ( sleep "$KILL_GATEWAY_AFTER_S"; $DC kill "${KILL_GATEWAY:-gw3}" >/dev/null 2>&1; echo "killed ${KILL_GATEWAY:-gw3}" > "$RUN_DIR/failure_injection.txt" ) & fi
$DC --profile job run --rm replay || echo "replay exited non-zero" >&2
$DC $PROFILES --profile job down --remove-orphans >/dev/null 2>&1 || true
sh scripts/dev.sh python scripts/verify_run.py "$RUN_DIR"
