"""Data audit for the AgriEdge benchmark (walkthrough Section 3, step 1-3).

Pure functions returning JSON-serialisable dicts; no fitting, no labels leave
this module except as aggregate counts.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .agriedge import ABSENT, LABEL_COLS, PROVENANCE_COLS, numeric_cols


def _int_dict(s: pd.Series) -> dict[str, int]:
    return {str(k): int(v) for k, v in s.items()}


def basic_profile(df: pd.DataFrame) -> dict:
    return {
        "n_rows": int(len(df)),
        "n_cols": int(df.shape[1]),
        "columns": list(df.columns),
        "dtypes": _int_dict(df.dtypes.astype(str).value_counts()),
        "label_distribution": _int_dict(df["Attack_type"].value_counts()),
        "binary_label_distribution": _int_dict(df["Attack_label"].value_counts()),
        "provenance": {
            f"{d}|{l}": int(n)
            for (d, l), n in df.groupby(PROVENANCE_COLS).size().items()
        },
        "attack_source_device_equals_label": bool(
            (df.loc[df.Attack_label == 1, "source_device"]
             == "attack:" + df.loc[df.Attack_label == 1, "Attack_type"]).all()
        ),
        "has_timestamp_column": any("time" in c and c != "udp.time_delta" for c in df.columns),
    }


def missingness(df: pd.DataFrame, cols: list[str]) -> dict[str, dict[str, float]]:
    """Share of ABSENT placeholder per column, overall and by binary label."""
    out = {}
    absent = df[cols] == ABSENT
    by = absent.groupby(df["Attack_label"]).mean()
    for c in cols:
        out[c] = {"overall": round(float(absent[c].mean()), 6),
                  "normal": round(float(by.loc[0, c]), 6) if 0 in by.index else None,
                  "attack": round(float(by.loc[1, c]), 6) if 1 in by.index else None}
    return out


def duplicate_profile(df: pd.DataFrame, cols: list[str]) -> dict:
    """Exact duplicates on (cols + label) and feature-identical label conflicts."""
    dup_rows = int(df.duplicated(subset=cols + ["Attack_type"]).sum())
    nlab = df.groupby(cols, dropna=False, sort=False)["Attack_type"].transform("nunique")
    conflict_mask = nlab > 1
    conflict_groups = int(df.loc[conflict_mask].groupby(cols, dropna=False, sort=False).ngroups) \
        if conflict_mask.any() else 0
    return {
        "n_features_used": len(cols),
        "exact_duplicate_rows_features_plus_label": dup_rows,
        "rows_after_dedup": int(len(df) - dup_rows),
        "conflicting_label_groups": conflict_groups,
        "rows_in_conflicting_groups": int(conflict_mask.sum()),
        "conflicting_rows_by_label": _int_dict(df.loc[conflict_mask, "Attack_type"].value_counts()),
    }


def order_evidence(df: pd.DataFrame) -> dict:
    """Does row order follow capture order?

    (a) number of contiguous runs of source_device (== number of captures if each
        capture is stored as one block);
    (b) per capture, Spearman correlation between row position and monotone-ish
        capture counters (udp.stream, mbtcp.trans_id, tcp.seq) where present.
    High positive correlation is evidence (not proof) of preserved temporal order.
    """
    dev = df["source_device"].to_numpy()
    runs = int(1 + np.count_nonzero(dev[1:] != dev[:-1])) if len(dev) else 0
    counters = ["udp.stream", "mbtcp.trans_id", "tcp.seq"]
    per_capture = {}
    for name, g in df.groupby("source_device", sort=True):
        res = {"n_rows": int(len(g))}
        pos = pd.Series(np.arange(len(g)), index=g.index, dtype=float)
        num = numeric_cols(g, [c for c in counters if c in g.columns])
        for c in num.columns:
            present = g[c] != ABSENT
            if present.sum() >= 100:
                rho = pos[present].corr(num.loc[present, c], method="spearman")
                res[f"spearman_pos_vs_{c}"] = None if pd.isna(rho) else round(float(rho), 4)
                res[f"n_present_{c}"] = int(present.sum())
        per_capture[str(name)] = res
    return {"n_captures": int(df["source_device"].nunique()),
            "contiguous_source_device_runs": runs,
            "per_capture": per_capture}


def separation_rates(df: pd.DataFrame, cols: list[str]) -> dict[str, float]:
    """Share of rows whose exact value occurs in only one binary class (notebook cell 10)."""
    n = len(df)
    out = {}
    for c in cols:
        g = df.groupby(c, sort=False)["Attack_label"].agg(["min", "max", "size"])
        out[c] = round(float(g.loc[g["min"] == g["max"], "size"].sum() / n), 6)
    return out


__all__ = ["basic_profile", "missingness", "duplicate_profile", "order_evidence",
           "separation_rates", "LABEL_COLS"]
