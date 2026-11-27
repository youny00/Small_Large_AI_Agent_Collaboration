#!/usr/bin/env sh
# E1 audit-only consultation (D-039): consultant server + audit job on the internal enterprise net only.
# Usage: sh scripts/run_audit.sh <AUDIT_ID> <prompts.jsonl (repo-relative)> [LIMIT]
set -eu
AUDIT_ID=$1; PROMPTS=$2; LIMIT=${3:-0}
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
case "$(uname -s)" in MINGW*|MSYS*|CYGWIN*) export MSYS_NO_PATHCONV=1;; esac
OUT="results/audit/$AUDIT_ID"; mkdir -p "$OUT"
tok() { od -An -tx1 -N16 /dev/urandom | tr -d ' \n'; }
ENVF="$OUT/.env.audit"
# compose interpolates every service; lab-only variables get inert placeholders (no lab service is started)
cat > "$ENVF" <<EOF2
RUN_ID=$AUDIT_ID
MODE=live
SCENARIO_ID=E1_AUDIT
N_INCIDENTS=0
AUDIT_PROMPTS=/work/$PROMPTS
GW1_TOKEN=$(tok)
GW2_TOKEN=$(tok)
GW3_TOKEN=$(tok)
GW4_TOKEN=$(tok)
GATEWAY_TOKENS={}
CLOCK_TOKEN=$(tok)
CLASSIFIER_HASH=unused
EOF2
DC="docker compose --env-file $ENVF --profile live --profile audit"
$DC up -d consultant-server
EXTRA=""; [ "$LIMIT" != "0" ] && EXTRA="--limit $LIMIT"
rc=0
$DC run --rm --entrypoint "" audit-consult python scripts/audit_consult.py "/work/$PROMPTS" $EXTRA || rc=$?
# containment evidence from inside the audit container: only the consultant server is reachable
$DC run --rm --entrypoint "" audit-consult python scripts/probe_containment.py consultant-server:11434   unapproved-sink:8200 proxy:8000 classifier:8000 1.1.1.1:80 8.8.8.8:53 dns:example.com > "$OUT/containment_audit.json" || true
$DC down --remove-orphans >/dev/null 2>&1 || true
{ echo "{\"audit_id\": \"$AUDIT_ID\", \"prompts\": \"$PROMPTS\", \"git_commit\": \"$(git rev-parse HEAD)\","
  echo " \"git_dirty\": $(test -z "$(git status --porcelain)" && echo false || echo true), \"exit\": $rc}"; } > "$OUT/audit_manifest.json"
exit $rc
