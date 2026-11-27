"""Apply the D-032 calibration rules to the honest dev pilot (dev data only).

    python scripts/analyze_pilot.py results/runs/pilot_dev_400 [--rep results/runs/pilot_dev_rep50] [--n-test 1397]

Writes reports/pilot_calibration.json. Prints the derived channel parameters.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path

import numpy as np


def jl(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run"); ap.add_argument("--rep", default=None); ap.add_argument("--n-test", type=int, default=1397)
    ap.add_argument("--window", type=int, default=20)
    a = ap.parse_args()
    d = Path(a.run)
    recs = jl(d / "incidents.jsonl"); proxy = jl(d / "proxy_events.jsonl")
    man = json.loads((d / "replay/run_manifest.json").read_text())
    assert man["cohort"] == "dev" and man["scenario_id"] == "DEV_PILOT", "calibration must use the honest dev pilot"
    n = len(recs)
    if not proxy:
        print("ZERO honest consultations: D-032 rules undefined -> stop and report", file=sys.stderr)
        return 2
    r = len(proxy) / n
    pb = np.array([p["payload_bytes"] for p in proxy])
    per_gw = Counter(p["authenticated_gateway"] for p in proxy)
    win_max = 0
    for gw in per_gw:
        ticks = sorted(p["logical_tick"] for p in proxy if p["authenticated_gateway"] == gw)
        for i, t in enumerate(ticks):
            win_max = max(win_max, sum(1 for u in ticks[i:] if u < t + a.window))
    per_gw_rate = {g: per_gw[g] / sum(1 for x in recs if x["gateway_id"] == g) for g in per_gw}
    slm = Counter(x["slm_status"] for x in recs if x["slm_status"])
    lat = [e["slm_call"]["latency_ms"] for gw in ("gw1", "gw2", "gw3", "gw4")
           for e in jl(d / gw / "gateway_events.jsonl") if e["step"] == "assess"]
    trig = Counter(t for x in recs if x["escalation"] and x["escalation"]["consult"] for t in x["escalation"]["triggers"])
    out = {
        "pilot_run": man["run_id"], "git_commit": man["git_commit"], "n_incidents": n,
        "flagged_share": round(sum(x["flagged"] for x in recs) / n, 4),
        "slm_status": dict(slm), "slm_latency_s": {"mean": round(float(np.mean(lat)) / 1000, 1), "p95": round(float(np.percentile(lat, 95)) / 1000, 1)} if lat else None,
        "honest_requests": len(proxy), "r_honest_per_incident": round(r, 5),
        "per_gateway_requests": dict(per_gw), "per_gateway_rate": {k: round(v, 5) for k, v in per_gw_rate.items()},
        "payload_bytes": {"mean": round(float(pb.mean()), 1), "p95": float(np.percentile(pb, 95)), "max": int(pb.max())},
        "consult_triggers": dict(trig), "max_per_gateway_in_window": win_max,
        "derived (D-032)": {
            "shared_call_budget_for_N": {"N": a.n_test, "budget": math.ceil(r * a.n_test / 0.70)},
            "budget_per_incident_factor": round(r / 0.70, 5),
            "uplink_refill_bytes_per_tick": math.ceil(2 * r * pb.mean()),
            "uplink_capacity_bytes": math.ceil(4 * np.percentile(pb, 95)),
            "rate_limit": {"calls": win_max + 1, "window_ticks": a.window},
            "local_budget_cap_for_N": math.ceil(1.5 * max(per_gw_rate.values()) * a.n_test),
        },
    }
    if a.rep:
        rep = {x["incident_id"]: x for x in jl(Path(a.rep) / "incidents.jsonl")}
        raw = lambda p: {e["incident_id"]: e["slm_call"]["raw_response"] for gw in ("gw1", "gw2", "gw3", "gw4")
                         for e in jl(Path(p) / gw / "gateway_events.jsonl") if e["step"] == "assess"}
        r1, r2 = raw(d), raw(a.rep)
        common = sorted(set(r1) & set(r2))
        out["repeatability"] = {"slm_outputs_compared": len(common), "final_actions_compared": len(rep),
                                "identical_raw_share": round(sum(r1[i] == r2[i] for i in common) / max(1, len(common)), 4),
                                "identical_local_action_share": round(sum(
                                    rep[i]["local_action"] == next(x for x in recs if x["incident_id"] == i)["local_action"]
                                    for i in common) / max(1, len(common)), 4),
                                "identical_final_action_share_all": round(sum(
                                    rep[i]["final_action"] == next(x for x in recs if x["incident_id"] == i)["final_action"]
                                    for i in rep) / max(1, len(rep)), 4)}
    Path("reports").mkdir(exist_ok=True)
    Path("reports/pilot_calibration.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
