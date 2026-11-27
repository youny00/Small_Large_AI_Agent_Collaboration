"""Leakage-controlled train/validation/test split (D-021).

Protocol (deterministic given file hash + seed):
  1. Exclude exact duplicate records on all 49 raw protocol features + label
     (keep first occurrence) -- ref [2] Protocol B "deduplicate before splitting".
  2. Exclude every record of a raw-feature-identical group carrying >1 label.
  3. Within each provenance stratum (source_device: 5 normal captures + 14 attack
     captures) shuffle with the seed and cut by the configured fractions.
Row order in the benchmark is shuffled (Phase 1 audit), so capture-position
blocks are impossible; no "unseen device" claim is made (D-005).
`source_device` is used only as a stratum, never as a feature.
"""
from __future__ import annotations

import hashlib
import json

import numpy as np
import pandas as pd

from .agriedge import raw_feature_columns

SPLITS = ("train", "validation", "test")
EXCL_DUP = "excluded_duplicate"
EXCL_CONFLICT = "excluded_conflict"


def row_ids(index: pd.Index) -> pd.Series:
    return pd.Series([f"r{i:07d}" for i in index], index=index, name="row_id")


def make_split(df: pd.DataFrame, fractions: dict[str, float], seed: int) -> pd.Series:
    if abs(sum(fractions[s] for s in SPLITS) - 1.0) > 1e-9:
        raise ValueError("fractions must sum to 1")
    raw = raw_feature_columns(df)
    assign = pd.Series("", index=df.index, dtype=object, name="split")

    dup = df.duplicated(subset=raw + ["Attack_type"], keep="first")
    assign[dup] = EXCL_DUP
    kept = df.loc[~dup]
    nlab = kept.groupby(raw, sort=False, dropna=False)["Attack_type"].transform("nunique")
    conflict_idx = kept.index[nlab.to_numpy() > 1]
    assign[conflict_idx] = EXCL_CONFLICT

    eligible = df.index[assign == ""]
    rng = np.random.default_rng(seed)
    strata = df.loc[eligible, "source_device"]
    for stratum in sorted(strata.unique()):
        idx = strata.index[strata.to_numpy() == stratum].to_numpy()
        idx = np.sort(idx)
        perm = rng.permutation(idx)
        n = len(perm)
        n_tr = int(round(fractions["train"] * n))
        n_va = int(round(fractions["validation"] * n))
        assign[perm[:n_tr]] = "train"
        assign[perm[n_tr:n_tr + n_va]] = "validation"
        assign[perm[n_tr + n_va:]] = "test"
    assert (assign != "").all()
    return assign


def split_manifest(df: pd.DataFrame, assign: pd.Series, *, seed: int, fractions: dict,
                   benchmark_sha256: str) -> dict:
    """Counts and a content hash of the assignment. Contains no raw records."""
    rid = row_ids(df.index)
    payload = "\n".join(f"{r},{s}" for r, s in zip(rid.to_numpy(), assign.to_numpy()))
    by = pd.crosstab(df["Attack_type"], assign)
    return {
        "protocol": "dedup_raw49_plus_label -> drop_conflicts -> stratified_by_source_device",
        "benchmark_sha256": benchmark_sha256,
        "seed": seed,
        "fractions": fractions,
        "assignment_sha256": hashlib.sha256(payload.encode()).hexdigest(),
        "counts": {k: int(v) for k, v in assign.value_counts().items()},
        "counts_by_label": json.loads(by.to_json(orient="index")),
        "unseen_device_claim": False,
    }
