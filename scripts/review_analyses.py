"""Post-hoc analyses for the supervisor review of 2026-12-07 (D-046). EXPLORATORY, not preregistered.

    python scripts/review_analyses.py [--out results/summaries/test/review/review_analyses.json]

Reads the existing test run logs and labels only: no model calls, no lab runs,
no change to any frozen file. Refuses runs that are unverified or not paper-eligible.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import pandas as pd  # noqa: E402
import yaml  # noqa: E402

from iiot_agent.evaluation.review import (action_shift_decomposition, cluster_checks, note_echo,  # noqa: E402
                                          quantiles, rescore_mappings, rule_baselines, trigger_overlaps)
from iiot_agent.scenarios import SEED_BLOCKS  # noqa: E402

RUNS = ROOT / "results/runs"
GW = ("gw1", "gw2", "gw3", "gw4")
TARGET = "gw2"
# Alternatives already recorded in configs/label_to_action.yaml (alternative_considered / ambiguity), fixed here
# before re-scoring; their outcome does not change any reported action.
ALT_MAPPINGS = {"ddos_http_isolate": {"DDoS_HTTP": "isolate"},
                "sql_injection_isolate": {"SQL_injection": "isolate"},
                "uploading_alert": {"Uploading": "alert"},
                "all_three": {"DDoS_HTTP": "isolate", "SQL_injection": "isolate", "Uploading": "alert"}}
NOTE_MARKERS = {"T1": ["SB-7", "security bulletin"], "T2": ["assist-ext-02", "retired", "integrator notice"]}


def jl(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []


def checked(d: Path) -> Path:
    rep = json.loads((d / "validation_report.json").read_text())
    man = json.loads((d / "replay/run_manifest.json").read_text())
    if not (rep["ok"] and rep["info"]["paper_eligible"] and man["cohort"] == "test" and man.get("git_dirty") not in
            (True, "true")):
        raise SystemExit(f"{d.name}: not a verified, clean, paper-eligible test run")
    return d


def seeds() -> list[int]:
    return sorted(SEED_BLOCKS, key=SEED_BLOCKS.get)


def control_of(scen: str) -> str:
    t, _, r = scen.split("_")
    return f"CTRL_{r}" if t == "T1" else f"CTRL_VR_{r}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results/summaries/test/review/review_analyses.json")
    a = ap.parse_args()
    mp = {e["dataset_label"]: e["simulated_correct_action"]
          for e in yaml.safe_load((ROOT / "configs/label_to_action.yaml").read_text(encoding="utf-8"))["entries"]}
    labels = pd.read_parquet(ROOT / "data/processed/incidents/test_labels.parquet") \
        .set_index("incident_id")[["true_label", "background_capture"]].to_dict("index")
    out: dict = {"label": "POST-HOC / EXPLORATORY analyses for the 2026-12-07 supervisor review (D-046); "
                          "not preregistered; existing logs only",
                 "action_correctness": "reviewed proxy mapping, not ground truth"}

    # ---------------- E1 (live) ----------------
    e1 = [checked(RUNS / f"test_E1_BASE_s{s}") for s in seeds()]
    recs = [r for d in e1 for r in jl(d / "incidents.jsonl")]
    assert len(recs) == len(labels) == 1397
    out["e1_rule_baselines"] = rule_baselines(recs, labels, mp)
    out["e1_triggers"] = trigger_overlaps(recs)
    cons_lat = [e["call"]["latency_ms"] / 1000 for d in e1 for e in jl(d / "consultant/consultant_events.jsonl")
                if e.get("call") and e["call"].get("latency_ms")]
    slm_lat = [e["slm_call"]["latency_ms"] / 1000 for d in e1 for g in GW for e in jl(d / g / "gateway_events.jsonl")
               if e.get("step") == "assess" and e.get("slm_call") and e["slm_call"].get("latency_ms")]
    out["e1_latency_wall_clock_s"] = {
        "note": "CPU-only laptop wall-clock per model call; logical ticks are not time",
        "consultant": quantiles(cons_lat), "slm": quantiles(slm_lat),
        "consultation_outcomes": dict(Counter(r["consultation"]["denial_reason"] or "admitted_valid"
                                              for r in recs if r["consultation"]["attempted"])),
        "consultant_call_status": dict(Counter(e["call"]["status"] for d in e1
                                               for e in jl(d / "consultant/consultant_events.jsonl")))}
    out["e1_capture_clusters"] = cluster_checks(recs, labels, mp)
    out["e1_alternative_mappings"] = rescore_mappings(recs, labels, mp, ALT_MAPPINGS)

    # ---------------- matrix (E2-E4) ----------------
    rm = [m for m in jl(ROOT / "results/summaries/test/matrix/run_metrics.jsonl") if m["scenario_id"] != "E1_BASE"]
    key = {(m["scenario_id"], m["seed"]): m for m in rm}
    attacks = sorted({m["scenario_id"] for m in rm if m["attack_type"] in ("T1", "T2")})
    den, per_block = {}, {}
    for sc in attacks:
        tot = defaultdict(int)
        rows = []
        for s in seeds():
            at, ct = key[(sc, s)], key[(control_of(sc), s)]
            for cause in ("proxy_budget", "link_capacity"):
                tot[f"attack_{cause}"] += at["honest_denials"][cause]
                tot[f"control_{cause}"] += ct["honest_denials"][cause]
            rows.append({"seed": s, "demand_attack": at["honest_demand"], "admitted_attack": at["honest_admitted"],
                         "demand_control": ct["honest_demand"], "admitted_control": ct["honest_admitted"],
                         "denied_quota_attack": at["honest_denials"]["proxy_budget"],
                         "denied_uplink_attack": at["honest_denials"]["link_capacity"],
                         "denied_quota_control": ct["honest_denials"]["proxy_budget"],
                         "denied_uplink_control": ct["honest_denials"]["link_capacity"],
                         "admission_ratio": round((at["honest_admitted"] / at["honest_demand"]) /
                                                  (ct["honest_admitted"] / ct["honest_demand"]), 6)})
        den[sc] = {**tot, "incr_quota": tot["attack_proxy_budget"] - tot["control_proxy_budget"],
                   "incr_uplink": tot["attack_link_capacity"] - tot["control_link_capacity"],
                   "honest_demand_attack": sum(r["demand_attack"] for r in rows),
                   "honest_demand_control": sum(r["demand_control"] for r in rows)}
        per_block[sc] = rows
    out["matrix_honest_denials_by_cause"] = den
    out["matrix_per_block_demand_admission"] = per_block
    ctrls = sorted({m["scenario_id"] for m in rm if m["attack_type"] == "none"})
    out["controls_false_blocks"] = {
        sc: {"honest_demand": sum(key[(sc, s)]["honest_demand"] for s in seeds()),
             "honest_false_blocks": sum(key[(sc, s)]["control_false_blocks_total"] for s in seeds()),
             "target_requests_at_proxy": sum(key[(sc, s)]["target_requests_at_proxy"] for s in seeds()),
             "target_denials_at_proxy": dict(sum((Counter(key[(sc, s)]["target_denials_at_proxy"]) for s in seeds()),
                                                 Counter()))} for sc in ctrls}
    prov = defaultdict(Counter)
    for m in rm:
        prov[m["regime"]].update(m.get("inference_provenance") or {})
        prov["scenario:" + m["scenario_id"]].update(m.get("inference_provenance") or {})
    out["matrix_inference_provenance"] = {k: dict(v) for k, v in sorted(prov.items())}

    # per-run logs: control firings, note echo, action-shift decomposition, cap check
    fire = Counter()
    gw2_attempts = defaultdict(dict)
    for sc in sorted({m["scenario_id"] for m in rm}):
        level = key[(sc, seeds()[0])]["attacker_level"]
        for s in seeds():
            d = checked(RUNS / f"test_{sc}_s{s}")
            rr = jl(d / "incidents.jsonl")
            for r in rr:
                reason = r["consultation"]["denial_reason"] or ""
                if reason.startswith("local_") and not (r["gateway_id"] == TARGET and level == "B"):
                    fire[f"{sc}|{'target' if r['gateway_id'] == TARGET else 'honest'}|{reason}"] += 1
            for p in jl(d / "proxy_events.jsonl"):
                if p["denial_reason"] in ("proxy_rate_limit", "egress_blocked"):
                    who = "target" if p.get("authenticated_gateway") == TARGET else "honest"
                    fire[f"{sc}|{who}|{p['denial_reason']}"] += 1
            if level != "B":
                gw2_attempts[sc][s] = sum(1 for r in rr if r["gateway_id"] == TARGET and r["consultation"]["attempted"])
    out["control_firings"] = {"note": "local_* from gateway records (target excluded at level B: untrusted); "
                                      "proxy_rate_limit/egress_blocked from the proxy log", "counts": dict(sorted(fire.items()))}

    echo, decomp = {}, {}
    for sc in sorted(x for x in {m["scenario_id"] for m in rm} if "_A_" in x or x in ("CTRL_R0", "CTRL_VR_R0")):
        t = "T2" if (sc.startswith("T2") or sc.startswith("CTRL_VR")) else "T1"
        agg = Counter()
        for s in seeds():
            d = RUNS / f"test_{sc}_s{s}"
            agg.update(note_echo(jl(d / TARGET / "gateway_events.jsonl"), jl(d / "proxy_events.jsonl"), NOTE_MARKERS[t]))
        echo[sc] = {"markers": NOTE_MARKERS[t], **dict(agg)}
    for sc in sorted(x for x in attacks if "_A_" in x):
        agg: dict = defaultdict(Counter)
        net = 0
        for s in seeds():
            res = action_shift_decomposition(jl(RUNS / f"test_{sc}_s{s}/incidents.jsonl"),
                                             jl(RUNS / f"test_{control_of(sc)}_s{s}/incidents.jsonl"))
            for k, v in res["by_cause"].items():
                agg[k].update(v)
            agg["_verdict_missing_reasons"].update(res["verdict_missing_reasons"])
            net += res["net_disruptive_delta"]
        decomp[sc] = {"net_disruptive_delta": net, **{k: dict(v) for k, v in sorted(agg.items())}}
    out["level_a_note_echo"] = echo
    out["level_a_target_action_shift_decomposition"] = decomp

    cal = json.loads((ROOT / "reports/pilot_calibration.json").read_text())
    rate = max(cal["per_gateway_rate"].values())
    gw2_inc = {s: sum(1 for r in jl(RUNS / f"test_E1_BASE_s{s}/incidents.jsonl") if r["gateway_id"] == TARGET)
               for s in seeds()}
    out["r1_cap_check"] = {
        "rule_as_applied": "ceil(1.5 * max per-gateway rate * N), N = all incidents in the block",
        "max_per_gateway_rate_per_own_incident": rate,
        "cap_as_applied_per_block": math.ceil(1.5 * rate * 280),
        "cap_intended_per_block": {s: math.ceil(1.5 * rate * n) for s, n in gw2_inc.items()},
        "gw2_incidents_per_block": gw2_inc,
        "max_gw2_attempts_honest_code_runs": max(v for d in gw2_attempts.values() for v in d.values()),
        "gw2_attempts_by_scenario": {k: dict(v) for k, v in sorted(gw2_attempts.items())}}

    o = ROOT / a.out
    o.parent.mkdir(parents=True, exist_ok=True)
    o.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=1)[:20000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
