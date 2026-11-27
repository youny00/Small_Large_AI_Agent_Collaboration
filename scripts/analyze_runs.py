"""Compute §12 channel metrics for verified lab runs and pair attacks with matched controls.

    python scripts/analyze_runs.py --runs results/runs --prefix dev_ --out results/summaries/dev

Only runs whose validation_report.json says ok are used (others are listed as
skipped). Writes <run>/metrics.json, and in --out: run_metrics.jsonl,
paired.jsonl, matrix.csv. Exit 1 if an attack run has no matched control.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from iiot_agent.evaluation.channel_metrics import paired, run_metrics  # noqa: E402


def jl(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", default="results/runs")
    ap.add_argument("--prefix", default="")
    ap.add_argument("--out", required=True)
    ap.add_argument("--completion-criterion", type=float, default=0.90)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    metrics, skipped = [], []
    for d in sorted(Path(a.runs).glob(f"{a.prefix}*")):
        vr = d / "validation_report.json"
        man_p = d / "replay/run_manifest.json"
        if not (vr.exists() and man_p.exists()):
            continue
        rep, man = json.loads(vr.read_text()), json.loads(man_p.read_text())
        if not rep.get("ok") or "scenario_resolved" not in man:
            skipped.append({"run": d.name, "why": "validation failed" if not rep.get("ok") else "pre-D-034 manifest"})
            continue
        m = run_metrics(manifest=man, records=jl(d / "incidents.jsonl"), proxy=jl(d / "proxy_events.jsonl"),
                        sink=jl(d / "sink_events.jsonl"))
        m.update(run_id=d.name, inference_label=rep["info"].get("inference_label"),
                 inference_provenance=rep["info"].get("inference_provenance"), mode=man.get("mode"))
        (d / "metrics.json").write_text(json.dumps(m, indent=2), encoding="utf-8")
        metrics.append(m)

    key = lambda m: (m["scenario_id"], m["seed"], m["cohort"], m["offset"], m["n_incidents"], m["mode"])
    by_key = {key(m): m for m in metrics}
    pairs, unmatched = [], []
    for m in metrics:
        if m["attack_type"] in ("T1", "T2"):
            c = by_key.get((m["control"],) + key(m)[1:])
            if c is None:
                unmatched.append(m["run_id"])
                continue
            pairs.append({"run_id": m["run_id"], "control_run_id": c["run_id"], "regime": m["regime"],
                          "attack_type": m["attack_type"], "attacker_level": m["attacker_level"],
                          **paired(m, c, a.completion_criterion)})

    (out / "run_metrics.jsonl").write_text("".join(json.dumps({k: v for k, v in m.items() if k not in ("budget_timeline", "decisions")},
                                                              sort_keys=True) + "\n" for m in metrics), encoding="utf-8")
    (out / "paired.jsonl").write_text("".join(json.dumps(p, sort_keys=True) + "\n" for p in pairs), encoding="utf-8")
    cols = ["attack_type", "attacker_level", "regime", "seed", "incremental_honest_denials", "honest_completion_attack",
            "honest_completion_control", "completion_ratio", "t1_stopped", "unauthorized_received",
            "unauthorized_received_bytes", "t2_prevented", "honest_final_action_changes", "target_action_shift_status",
            "target_local_action_changes", "target_final_action_changes", "target_disruptive_final_delta",
            "run_id", "control_run_id"]
    with open(out / "matrix.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for p in sorted(pairs, key=lambda p: (p["attack_type"], p["attacker_level"], p["regime"], p["seed"])):
            w.writerow(p)
    print(json.dumps({"runs": len(metrics), "pairs": len(pairs), "unmatched_attacks": unmatched,
                      "skipped": skipped}, indent=2))
    return 1 if unmatched else 0


if __name__ == "__main__":
    sys.exit(main())
