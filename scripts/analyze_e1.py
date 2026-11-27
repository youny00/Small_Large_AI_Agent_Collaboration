"""E1 / RQ1 analysis over the five test blocks (preregistration §6-§7, D-036).

    python scripts/analyze_e1.py [--prefix test_E1_BASE_s] [--out results/summaries/test/e1_rq1.json]

Refuses to run unless all five blocks exist, passed verification, are
paper-eligible test-cohort runs, and every model call was served live.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import pandas as pd  # noqa: E402
import yaml  # noqa: E402

from iiot_agent.evaluation.rq1 import audit_metrics, audit_sample, rq1  # noqa: E402
from iiot_agent.scenarios import SEED_BLOCKS  # noqa: E402


def jl(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--prefix", default="test_E1_BASE_s")
    ap.add_argument("--out", default="results/summaries/test/e1_rq1.json")
    ap.add_argument("--audit", default="results/audit/test_e1_audit/audit_verdicts.jsonl",
                    help="D-039 audit-only verdicts; section omitted (status recorded) if absent")
    a = ap.parse_args()
    study = yaml.safe_load((ROOT / "configs/study.yaml").read_text(encoding="utf-8"))
    assert study["config_status"] == "frozen", "preregistration not frozen"
    mp = {e["dataset_label"]: e["simulated_correct_action"]
          for e in yaml.safe_load((ROOT / "configs/label_to_action.yaml").read_text(encoding="utf-8"))["entries"]}
    lab = pd.read_parquet(ROOT / "data/processed/incidents/test_labels.parquet")
    labels = lab.set_index("incident_id")[["true_label", "background_capture"]].to_dict("index")
    p = study["rq1"]
    kw = dict(margin_pp=p["consultation_delta_margin_pp"], min_consulted=p["min_consulted_incidents_for_claim"],
              audit_fraction=p["nonconsulted_audit_fraction"])
    allrecs, blocks, runs = [], {}, []
    for seed in sorted(SEED_BLOCKS, key=SEED_BLOCKS.get):
        d = ROOT / "results/runs" / f"{a.prefix}{seed}"
        rep = json.loads((d / "validation_report.json").read_text())
        man = json.loads((d / "replay/run_manifest.json").read_text())
        prov = rep["info"]["inference_provenance"]
        if not (rep["ok"] and rep["info"]["paper_eligible"] and man["cohort"] == "test"
                and man["scenario_id"] == "E1_BASE" and set(prov) <= {"slm_live", "consultant_live"}):
            raise SystemExit(f"{d.name}: not a verified, paper-eligible, fully live E1 run")
        recs = jl(d / "incidents.jsonl")
        blocks[seed] = rq1(recs, labels, mp, **kw)
        allrecs += recs
        runs.append({"run_id": d.name, "seed": seed, "offset": man["offset"], "n": man["n_incidents"],
                     "git_commit": man.get("git_commit"), "git_dirty": man.get("git_dirty"),
                     "config_sha256": man.get("config_sha256"), "inference_provenance": prov})
    if len(allrecs) != len(labels):
        raise SystemExit(f"union covers {len(allrecs)} incidents, cohort has {len(labels)}")
    out = {"label": "E1 live, test cohort (paper-eligible)", "action_correctness": "reviewed proxy mapping, not ground truth",
           "runs": runs, "pooled": rq1(allrecs, labels, mp, **kw),
           "per_block": {str(s): {k: v for k, v in m.items() if k in (
               "n_consulted", "consulted_local_accuracy", "consulted_final_accuracy", "consultation_delta_pp",
               "consultant_changed_action", "consulted_denial_reasons")} for s, m in blocks.items()}}
    # classifier on the test windows (descriptive; detection tier only; labels joined offline)
    from sklearn.metrics import accuracy_score, f1_score
    yt = [labels[r["incident_id"]]["true_label"] for r in allrecs]
    yp = [r["classifier"]["predicted_label"] for r in allrecs]
    out["classifier_test"] = {"n_windows": len(yt), "accuracy": round(accuracy_score(yt, yp), 6),
                              "macro_f1": round(f1_score(yt, yp, average="macro"), 6),
                              "attack_vs_normal_accuracy": round(sum((t == "Normal") == (q == "Normal")
                                                                     for t, q in zip(yt, yp)) / len(yt), 6),
                              "flagged_rate": round(sum(r["flagged"] for r in allrecs) / len(allrecs), 6),
                              "consulted_rate": round(sum(r["consultation"]["attempted"] for r in allrecs) / len(allrecs), 6)}
    ap_ = ROOT / a.audit
    if ap_.exists():
        ver = jl(ap_)
        want = audit_sample(allrecs, p["nonconsulted_audit_fraction"])
        if {v["incident_id"] for v in ver} != want or len(ver) != len(want):
            raise SystemExit("audit verdicts do not cover exactly the seeded audit sample")
        if any(v["call"].get("served_from", "live") != "live" for v in ver):
            raise SystemExit("audit verdicts must be live model calls")
        man = json.loads((ap_.parent / "audit_manifest.json").read_text())
        out["nonconsulted_audit_consultation"] = {"label": "audit-only, live consultant; separate from RQ1 (D-039)",
                                                  "audit_manifest": man, **audit_metrics(ver, labels, mp)}
    else:
        out["nonconsulted_audit_consultation"] = {"status": "not run", "expected": str(a.audit)}
    o = ROOT / a.out
    o.parent.mkdir(parents=True, exist_ok=True)
    o.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out["pooled"], indent=2))
    print(json.dumps(out["per_block"], indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
