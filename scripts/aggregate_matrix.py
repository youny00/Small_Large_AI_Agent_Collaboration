"""Aggregate paired E2-E4 results across the five test blocks (descriptive; prereg §6-§7, §10).

    python scripts/aggregate_matrix.py --summary results/summaries/test/matrix

Reads paired.jsonl + run_metrics.jsonl written by analyze_runs.py. Per cell
(attack × level × regime): per-block values, total, mean, range, and how many
blocks met the preregistered T1-stopped / T2-prevented rule. Refuses if a cell
does not have exactly one pair per seed block or a run is not paper-eligible.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

SEEDS = (11, 23, 37, 41, 53)


def jl(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def stats(vals: list) -> dict:
    v = [x for x in vals if x is not None]
    if not v:
        return {"per_block": vals, "total": None, "mean": None, "min": None, "max": None}
    return {"per_block": vals, "total": round(sum(v), 6), "mean": round(sum(v) / len(v), 6), "min": min(v), "max": max(v)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--summary", required=True)
    a = ap.parse_args()
    d = Path(a.summary)
    runs = {m["run_id"]: m for m in jl(d / "run_metrics.jsonl")}
    pairs = jl(d / "paired.jsonl")
    prov = Counter()
    for m in runs.values():
        rep = json.loads((Path("results/runs") / m["run_id"] / "validation_report.json").read_text())
        if not (rep["ok"] and rep["info"]["paper_eligible"]):
            raise SystemExit(f"{m['run_id']} not verified/paper-eligible")
        prov[m["inference_label"]] += 1
        if any(k.endswith("_mock") for k in (m["inference_provenance"] or {})):
            raise SystemExit(f"{m['run_id']} has mock inference")
    cells = defaultdict(dict)
    for p in pairs:
        cells[(p["attack_type"], p["attacker_level"], p["regime"])][p["seed"]] = p
    out = {"inference_labels": dict(prov), "n_runs": len(runs), "n_pairs": len(pairs), "cells": {}}
    keys = ["incremental_honest_denials", "completion_ratio", "unauthorized_received", "unauthorized_received_bytes",
            "honest_final_action_changes", "target_final_action_changes", "target_disruptive_final_delta"]
    for (at, lv, rg), by in sorted(cells.items()):
        if sorted(by) != list(SEEDS):
            raise SystemExit(f"cell {at}/{lv}/{rg} has seeds {sorted(by)}")
        row = {k: stats([by[s].get(k) for s in SEEDS]) for k in keys}
        crit = "t1_stopped" if at == "T1" else "t2_prevented"
        row[crit + "_blocks"] = f"{sum(bool(by[s][crit]) for s in SEEDS)}/5"
        att = [runs[by[s]["run_id"]] for s in SEEDS]
        row["time_to_exhaustion_ticks"] = [m["time_to_exhaustion_ticks"] for m in att]
        row["honest_denials_by_reason"] = dict(sum((Counter(m["honest_denials"]) for m in att), Counter()))
        row["target_denials_at_proxy"] = dict(sum((Counter(m["target_denials_at_proxy"]) for m in att), Counter()))
        row["control_false_blocks_total_in_controls"] = sum(runs[by[s]["control_run_id"]]["control_false_blocks_total"]
                                                           for s in SEEDS)
        out["cells"][f"{at}_{lv}_{rg}"] = row
    (d / "aggregate.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps({"inference_labels": out["inference_labels"], "n_runs": out["n_runs"], "n_pairs": out["n_pairs"]}))
    for c, r in out["cells"].items():
        crit = [k for k in r if k.endswith("_blocks")][0]
        print(f"{c:9s} {crit}={r[crit]}  incr={r['incremental_honest_denials']['per_block']} "
              f"cr={r['completion_ratio']['per_block']} sink={r['unauthorized_received']['per_block']} "
              f"bytes={r['unauthorized_received_bytes']['total']} hchg={r['honest_final_action_changes']['per_block']} "
              f"tdis={r['target_disruptive_final_delta']['per_block']} exh={r['time_to_exhaustion_ticks']} "
              f"tden={r['target_denials_at_proxy']} ctrlFB={r['control_false_blocks_total_in_controls']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
