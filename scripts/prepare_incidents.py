"""Build synthetic incident cohorts + operator notes (Phase 1, D-022).

    python scripts/prepare_incidents.py --config configs/study.yaml

Reads the benchmark (labels/provenance columns only) and the frozen split
assignment; verifies both hashes; writes
  data/processed/incidents/<cohort>_inputs.parquet   (runtime, no labels)
  data/processed/incidents/<cohort>_labels.parquet   (evaluation only)
  data/processed/context/operator_notes.json         (untrusted, synthetic)
  data/manifests/incidents_manifest.json             (tracked: params, hashes, counts)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from iiot_agent.data.agriedge import sha256_file  # noqa: E402
from iiot_agent.data.context import load_registry, operator_notes  # noqa: E402
from iiot_agent.data.incidents import NORMAL, WindowParams, build_cohort, content_sha256  # noqa: E402

COHORT_ORDER = ["fewshot", "dev", "test"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="configs/study.yaml")
    ap.add_argument("--incidents", default="configs/incidents.yaml")
    ap.add_argument("--devices", default="configs/devices.yaml")
    a = ap.parse_args()
    study = yaml.safe_load((ROOT / a.config).read_text(encoding="utf-8"))["data"]
    icfg = yaml.safe_load((ROOT / a.incidents).read_text(encoding="utf-8"))
    registry = load_registry(ROOT / a.devices)

    bench = ROOT / study["benchmark_file"]
    if sha256_file(bench) != study["benchmark_sha256"]:
        print("benchmark hash mismatch", file=sys.stderr)
        return 1
    meta = pd.read_parquet(bench, columns=["Attack_type", "source_device"])
    split = pd.read_parquet(ROOT / "data/processed/split_assignment.parquet")
    man = json.loads((ROOT / "data/manifests/split_manifest.json").read_text())
    payload = "\n".join(f"{r},{s}" for r, s in zip(split.row_id, split.split))
    if hashlib.sha256(payload.encode()).hexdigest() != man["assignment_sha256"]:
        print("split assignment does not match frozen manifest", file=sys.stderr)
        return 1
    assert (split.row_id.to_numpy() == [f"r{i:07d}" for i in meta.index]).all()

    w, mix = icfg["window"], icfg["mix"]
    out_dir = ROOT / "data/processed/incidents"
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = {"synthetic_incidents": True, "kind": "synthetic multi-packet windows; logical ticks, not packet time",
                "config_sha256": {p: sha256_file(ROOT / p) for p in (a.incidents, a.devices)},
                "split_assignment_sha256": man["assignment_sha256"], "seed": icfg["seed"], "cohorts": {}}

    for ci, cohort in enumerate(COHORT_ORDER):
        c = icfg["cohorts"][cohort]
        in_split = split.split.to_numpy() == c["split"]
        m = meta[in_split]
        normal_pools = {d: g.index.to_numpy() for d, g in m[m.Attack_type == NORMAL].groupby("source_device")}
        attack_pools = {t: g.index.to_numpy() for t, g in m[m.Attack_type != NORMAL].groupby("Attack_type")}
        params = WindowParams(packets_per_window=w["packets_per_window"],
                              fraction_min=w["attack_fraction"]["min"], fraction_max=w["attack_fraction"]["max"],
                              normal_share=mix["normal_share"], n_incidents=c["n_incidents"],
                              max_prior_refs=icfg["history"]["max_prior_refs"])
        inp, lab, rep = build_cohort(cohort, normal_pools, attack_pools, registry, params, seed=icfg["seed"] * 10 + ci)
        inp.to_parquet(out_dir / f"{cohort}_inputs.parquet", index=False)
        lab.to_parquet(out_dir / f"{cohort}_labels.parquet", index=False)
        manifest["cohorts"][cohort] = {
            "split": c["split"], **rep,
            "inputs_content_sha256": content_sha256(inp), "labels_content_sha256": content_sha256(lab),
            "by_label": {k: int(v) for k, v in lab.true_label.value_counts().sort_index().items()},
            "by_gateway": {k: int(v) for k, v in inp.gateway_id.value_counts().sort_index().items()},
        }
        print(cohort, json.dumps(manifest["cohorts"][cohort]["by_label"]), "shortfall", rep["shortfall"])

    ctx_dir = ROOT / "data/processed/context"
    ctx_dir.mkdir(parents=True, exist_ok=True)
    notes = operator_notes(registry, seed=icfg["seed"])
    (ctx_dir / "operator_notes.json").write_text(json.dumps(notes, indent=2), encoding="utf-8")
    manifest["operator_notes_sha256"] = hashlib.sha256(json.dumps(notes, sort_keys=True).encode()).hexdigest()
    (ROOT / "data/manifests/incidents_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
