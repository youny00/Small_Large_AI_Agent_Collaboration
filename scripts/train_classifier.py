"""Train, select, calibrate and freeze the detection-tier classifier (Phase 2, A-001/D-024).

    python scripts/train_classifier.py --config configs/study.yaml

Data use (enforced): packet model and window aggregator are FIT on the train
split only (aggregator on synthetic train windows with 5-fold out-of-fold packet
probabilities). Model SELECTION and TEMPERATURE calibration use validation only
(the `dev` incident cohort). The test split and test cohort are never read.

Pre-declared selection rule: among packet models {hgb, rf}, pick the highest
macro-F1 on dev windows; ties (|diff| < 0.005) broken by lower dev NLL.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn
import yaml
from scipy.optimize import minimize_scalar
from sklearn.metrics import accuracy_score, classification_report, f1_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from iiot_agent.classifier.model import (  # noqa: E402
    LABELS, NORMAL_IDX, WindowClassifier, aggregate, balanced_weights, make_packet_model,
    make_window_model, packet_proba, save, softmax_t, window_features,
)
from iiot_agent.data.agriedge import AGRIEDGE_FEATURES, model_matrix_v2, repair_features, sha256_file  # noqa: E402
from iiot_agent.data.context import load_registry  # noqa: E402
from iiot_agent.data.incidents import NORMAL, WindowParams, build_cohort  # noqa: E402
from iiot_agent.evaluation.metrics import ece_top1, nll  # noqa: E402

SEED = 20261117
N_FOLDS = 5
N_FIT_WINDOWS = 8000
CANDIDATES = ["hgb", "rf"]


def rows_of(ids) -> np.ndarray:
    return np.array([int(r[1:]) for r in ids])


def window_metrics(q: np.ndarray, y: np.ndarray) -> dict:
    pred = q.argmax(1)
    return {"n_windows": int(len(y)),
            "macro_f1": round(float(f1_score(y, pred, average="macro", labels=range(len(LABELS)))), 4),
            "accuracy": round(float(accuracy_score(y, pred)), 4),
            "nll": round(nll(q, y), 4), "ece_top1": round(ece_top1(q, y), 4),
            "binary_detection_accuracy": round(float(((pred == NORMAL_IDX) == (y == NORMAL_IDX)).mean()), 4)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="configs/study.yaml")
    ap.add_argument("--out", default="models/classifier/v1")
    a = ap.parse_args()
    study = yaml.safe_load((ROOT / a.config).read_text(encoding="utf-8"))["data"]
    icfg = yaml.safe_load((ROOT / "configs/incidents.yaml").read_text(encoding="utf-8"))

    bench = ROOT / study["benchmark_file"]
    assert sha256_file(bench) == study["benchmark_sha256"], "benchmark hash mismatch"
    df = pd.read_parquet(bench)
    split = pd.read_parquet(ROOT / "data/processed/split_assignment.parquet").split.to_numpy()
    man = json.loads((ROOT / "data/manifests/split_manifest.json").read_text())

    used = np.isin(split, ["train", "validation"])            # test rows never featurised
    X = model_matrix_v2(repair_features(df.loc[used, AGRIEDGE_FEATURES]))
    y_all = df["Attack_type"].map({c: i for i, c in enumerate(LABELS)}).to_numpy()
    tr_idx = df.index[split == "train"].to_numpy()
    va_idx = df.index[split == "validation"].to_numpy()
    X_tr, y_tr = X.loc[tr_idx], y_all[tr_idx]
    print(f"train packets {len(tr_idx):,}; validation packets {len(va_idx):,}", flush=True)

    # synthetic training windows from the TRAIN split (same generator as cohorts)
    registry = load_registry(ROOT / "configs/devices.yaml")
    meta_tr = df.loc[tr_idx, ["Attack_type", "source_device"]]
    npools = {d: g.index.to_numpy() for d, g in meta_tr[meta_tr.Attack_type == NORMAL].groupby("source_device")}
    apools = {t: g.index.to_numpy() for t, g in meta_tr[meta_tr.Attack_type != NORMAL].groupby("Attack_type")}
    w = icfg["window"]
    wp = WindowParams(w["packets_per_window"], w["attack_fraction"]["min"], w["attack_fraction"]["max"],
                      icfg["mix"]["normal_share"], N_FIT_WINDOWS, 0)
    fit_inp, fit_lab, fit_rep = build_cohort("winfit", npools, apools, registry, wp, seed=SEED + 7)
    fit_y = fit_lab.true_label.map({c: i for i, c in enumerate(LABELS)}).to_numpy()
    print("fit windows", fit_rep, flush=True)

    # dev windows (validation) for selection/calibration
    dev_inp = pd.read_parquet(ROOT / "data/processed/incidents/dev_inputs.parquet")
    dev_lab = pd.read_parquet(ROOT / "data/processed/incidents/dev_labels.parquet")
    assert (dev_inp.incident_id == dev_lab.incident_id).all()
    dev_rows = [rows_of(r) for r in dev_inp.row_ids]
    assert all(np.isin(r, va_idx).all() for r in dev_rows)
    dev_y = dev_lab.true_label.map({c: i for i, c in enumerate(LABELS)}).to_numpy()

    folds = np.random.default_rng(SEED).integers(0, N_FOLDS, len(tr_idx))
    pos = pd.Series(np.arange(len(tr_idx)), index=tr_idx)
    results, fitted = {}, {}
    for kind in CANDIDATES:
        oof = np.zeros((len(tr_idx), len(LABELS)))
        for f in range(N_FOLDS):
            Xa, ya, na = aggregate(X_tr[folds != f], y_tr[folds != f])
            m = make_packet_model(kind, SEED).fit(Xa, ya, sample_weight=balanced_weights(ya, na))
            oof[folds == f] = packet_proba(m, X_tr[folds == f])
        F_fit = np.stack([window_features(oof[pos.loc[rows_of(r)].to_numpy()]) for r in fit_inp.row_ids])
        wm = make_window_model(SEED).fit(F_fit, fit_y)
        Xa, ya, na = aggregate(X_tr, y_tr)
        pm = make_packet_model(kind, SEED).fit(Xa, ya, sample_weight=balanced_weights(ya, na))
        clf = WindowClassifier(pm, wm, 1.0)
        P_dev = [packet_proba(pm, X.loc[r]) for r in dev_rows]
        q = clf.proba_from_packet_probs(P_dev)
        results[kind] = window_metrics(q, dev_y)
        fitted[kind] = (clf, P_dev)
        print(kind, results[kind], flush=True)

    best = max(CANDIDATES, key=lambda k: (results[k]["macro_f1"], -results[k]["nll"]))
    other = [k for k in CANDIDATES if k != best][0]
    if abs(results[best]["macro_f1"] - results[other]["macro_f1"]) < 0.005:
        best = min(CANDIDATES, key=lambda k: results[k]["nll"])
    clf, P_dev = fitted[best]

    # temperature scaling on dev windows; honest estimate via 5-fold CV on dev
    q1 = clf.proba_from_packet_probs(P_dev)
    logq = np.log(np.clip(q1, 1e-12, 1))

    def fit_T(idx):
        r = minimize_scalar(lambda lt: nll(softmax_t(logq[idx], np.exp(lt)), dev_y[idx]),
                            bounds=(np.log(0.05), np.log(20)), method="bounded")
        return float(np.exp(r.x))

    cv = np.random.default_rng(SEED + 1).integers(0, 5, len(dev_y))
    q_cv = np.zeros_like(q1)
    for f in range(5):
        q_cv[cv == f] = softmax_t(logq[cv == f], fit_T(np.where(cv != f)[0]))
    T = fit_T(np.arange(len(dev_y)))
    clf.temperature = T
    q_final = clf.proba_from_packet_probs(P_dev)

    # packet-level validation metrics (data-section evidence), incl. novel vectors
    Pv = packet_proba(clf.packet_model, X.loc[va_idx])
    yv = y_all[va_idx]
    tr_keys = set(pd.util.hash_pandas_object(X_tr, index=False).to_numpy())
    novel = ~np.isin(pd.util.hash_pandas_object(X.loc[va_idx], index=False).to_numpy(), list(tr_keys))
    pkt = {"macro_f1": round(float(f1_score(yv, Pv.argmax(1), average="macro")), 4),
           "accuracy": round(float(accuracy_score(yv, Pv.argmax(1))), 4),
           "novel_vector_rows": int(novel.sum()),
           "novel_vector_macro_f1": round(float(f1_score(yv[novel], Pv[novel].argmax(1), average="macro")), 4) if novel.any() else None,
           "novel_vector_accuracy": round(float(accuracy_score(yv[novel], Pv[novel].argmax(1))), 4) if novel.any() else None}

    conf = q_final.max(1)
    report = {
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "python": platform.python_version(), "sklearn": sklearn.__version__,
        "data_use": "fit=train (packets + synthetic train windows, 5-fold OOF); selection+temperature=validation dev windows; test never read",
        "split_assignment_sha256": man["assignment_sha256"], "benchmark_sha256": study["benchmark_sha256"],
        "candidates_dev_windows_T1": results, "selected": best, "selection_rule": __doc__.split("Pre-declared selection rule:")[1].strip(),
        "temperature": T,
        "dev_windows_before_T": window_metrics(q1, dev_y),
        "dev_windows_after_T_5fold_cv": window_metrics(q_cv, dev_y),
        "dev_windows_after_T_in_sample": window_metrics(q_final, dev_y),
        "dev_confidence_quantiles": {str(k): round(float(np.quantile(conf, k)), 4) for k in (0.05, 0.1, 0.25, 0.5, 0.75)},
        "dev_per_class": classification_report(dev_y, q_final.argmax(1), labels=range(len(LABELS)),
                                               target_names=LABELS, output_dict=True, zero_division=0),
        "packet_level_validation": pkt,
        "fit_windows": fit_rep,
    }
    clf.meta = {"name": "iiot-detection-classifier", "version": "v1", "packet_model": best,
                "feature_set": "v2 (69 stateless columns; D-020)", "window_packets": w["packets_per_window"],
                "confidence_kind": "window_top1_probability_temperature_scaled_on_validation_windows",
                "trained_utc": report["generated_utc"], "sklearn": sklearn.__version__, "seed": SEED,
                "test_split_used": False}
    meta = save(clf, ROOT / a.out)
    report["model_hash"] = meta["model_hash"]
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "reports/classifier_validation.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (ROOT / "data/manifests/classifier_manifest.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("selected", "temperature", "dev_windows_before_T",
                                             "dev_windows_after_T_5fold_cv", "dev_confidence_quantiles",
                                             "packet_level_validation", "model_hash")}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
