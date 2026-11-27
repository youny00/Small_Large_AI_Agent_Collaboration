"""Post 5 dev windows to a running classifier service and print the replies (smoke test).

    python scripts/smoke_classifier_http.py --url http://classifier:8000
"""
import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from iiot_agent.data.agriedge import AGRIEDGE_FEATURES  # noqa: E402

ap = argparse.ArgumentParser(); ap.add_argument("--url", required=True); a = ap.parse_args()
for _ in range(60):
    try:
        print("health:", urllib.request.urlopen(a.url + "/health", timeout=2).read().decode()[:120]); break
    except Exception:
        time.sleep(1)
inp = pd.read_parquet(ROOT / "data/processed/incidents/dev_inputs.parquet").head(5)
bench = pd.read_parquet(ROOT / "data/agriedge_benchmark.parquet", columns=AGRIEDGE_FEATURES)
for iid, rs in zip(inp.incident_id, inp.row_ids):
    body = json.dumps({"incident_id": iid, "packets": bench.loc[[int(r[1:]) for r in rs]].to_dict(orient="records")}).encode()
    req = urllib.request.Request(a.url + "/classify", data=body, headers={"Content-Type": "application/json"})
    r = json.loads(urllib.request.urlopen(req, timeout=30).read())
    print(iid, r["predicted_label"], round(r["confidence"], 4), r["n_packets"], r["model_hash"][:19])
