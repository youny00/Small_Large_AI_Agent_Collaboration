"""Create the frozen split assignment + manifest (Phase 1).

    python scripts/make_split.py --config configs/study.yaml

Writes data/processed/split_assignment.parquet (row_id, split; gitignored) and
data/manifests/split_manifest.json (counts/hashes only; tracked). Also reports
the cross-split overlap of v2 feature vectors (disclosure, not a failure).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from iiot_agent.data.agriedge import load_benchmark, model_matrix_v2, repair  # noqa: E402
from iiot_agent.data.split import make_split, row_ids, split_manifest  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="configs/study.yaml")
    a = ap.parse_args()
    cfg = yaml.safe_load((ROOT / a.config).read_text(encoding="utf-8"))["data"]
    df = load_benchmark(ROOT / cfg["benchmark_file"], expected_sha256=cfg["benchmark_sha256"])
    rep, _ = repair(df)
    fr, seed = cfg["split"]["fractions"], cfg["split"]["split_seed"]
    assign = make_split(rep, fr, seed)
    man = split_manifest(rep, assign, seed=seed, fractions=fr, benchmark_sha256=cfg["benchmark_sha256"])

    # Disclosure: share of validation/test rows whose v2 feature vector also occurs in train.
    vec = pd.util.hash_pandas_object(model_matrix_v2(rep), index=False)
    vec.index = rep.index
    train_vecs = set(vec[assign == "train"].to_numpy())
    overlap = {}
    for s in ("validation", "test"):
        m = assign == s
        seen = vec[m].isin(train_vecs)
        overlap[s] = {
            "rows": int(m.sum()),
            "share_vector_seen_in_train": round(float(seen.mean()), 6),
            "by_label": {k: round(float(v), 4) for k, v in seen.groupby(rep.loc[m, "Attack_type"]).mean().items()},
        }
    man["v2_vector_overlap_with_train"] = overlap

    out = ROOT / "data/processed"
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"row_id": row_ids(rep.index), "split": assign}).to_parquet(out / "split_assignment.parquet", index=False)
    mdir = ROOT / "data/manifests"
    mdir.mkdir(parents=True, exist_ok=True)
    (mdir / "split_manifest.json").write_text(json.dumps(man, indent=2), encoding="utf-8")
    print(json.dumps({k: man[k] for k in ("counts", "assignment_sha256")}, indent=2))
    print(json.dumps(overlap, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
