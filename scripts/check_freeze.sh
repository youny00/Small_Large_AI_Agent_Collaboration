#!/bin/sh
# Verify the preregistration freeze (D-036): every file listed in docs/PREREGISTRATION_FREEZE.md
# still has its recorded SHA-256 at HEAD. Hashes are over committed (git blob) bytes, so CRLF
# checkout does not matter. Exit 0 = unchanged; 1 = drift (requires a dated amendment).
#   sh scripts/check_freeze.sh [REV]
REV=${1:-HEAD}
cd "$(dirname "$0")/.." || exit 1
n=0; bad=0
for row in $(grep -E '^\| [^ ]+ \| [0-9a-f]{64} \|' docs/PREREGISTRATION_FREEZE.md | awk '{print $2"="$4}'); do
  f=${row%%=*}; h=${row#*=}; n=$((n+1))
  now=$(git show "$REV:$f" | sha256sum | cut -d' ' -f1)
  [ "$now" = "$h" ] || { echo "DRIFT $f: frozen ${h%${h#????????????}} now ${now%${now#????????????}}"; bad=$((bad+1)); }
done
[ "$n" -gt 0 ] || { echo "no freeze rows found"; exit 1; }
echo "$((n-bad))/$n frozen files unchanged at $REV"
[ "$bad" -eq 0 ]
