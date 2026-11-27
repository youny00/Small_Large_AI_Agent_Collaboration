"""Detection-tier classifier: packet model + window aggregator + temperature (D-024).

Input at inference: the raw 49 protocol fields (strings) of the packets in one
incident window -- no device identity, no labels, no provenance.
Pipeline: label-free repair -> feature set v2 (69 stateless columns) -> packet
model class probabilities -> window features [mean, max, share-of-argmax] per
class -> multinomial logistic regression -> temperature scaling (fit on
validation windows) -> window class probabilities.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ..data.agriedge import AGRIEDGE_FEATURES, model_matrix_v2, repair_features

LABELS = sorted([
    "Backdoor", "DDoS_HTTP", "DDoS_ICMP", "DDoS_TCP", "DDoS_UDP", "Fingerprinting", "MITM",
    "Normal", "Password", "Port_Scanning", "Ransomware", "SQL_injection", "Uploading",
    "Vulnerability_scanner", "XSS"])
NORMAL_IDX = LABELS.index("Normal")


def _col(c) -> int:
    """Column of a fitted class: estimators are fit on integer indices into LABELS."""
    return int(c) if isinstance(c, (int, np.integer)) else LABELS.index(c)


# ------------------------------------------------------------------ packet level
def aggregate(X: pd.DataFrame, y: np.ndarray) -> tuple[pd.DataFrame, np.ndarray, np.ndarray]:
    """Collapse identical (feature vector, label) rows into one weighted row.

    Exactly equivalent training signal for weighted tree learners; makes fitting
    on ~10^6 low-cardinality packets tractable on a CPU.
    """
    key = pd.util.hash_pandas_object(X, index=False).to_numpy()
    t = pd.DataFrame({"k": key, "y": y, "i": np.arange(len(y))})
    g = t.groupby(["k", "y"], sort=True).agg(first=("i", "first"), n=("i", "size")).reset_index()
    return X.iloc[g["first"].to_numpy()].reset_index(drop=True), g["y"].to_numpy(), g["n"].to_numpy().astype(float)


def balanced_weights(y: np.ndarray, counts: np.ndarray) -> np.ndarray:
    """count x sklearn-style balanced class weight (computed on row counts)."""
    tot = pd.Series(counts).groupby(y).sum()
    cw = tot.sum() / (len(tot) * tot)
    return counts * pd.Series(y).map(cw).to_numpy()


def make_packet_model(kind: str, seed: int):
    if kind == "hgb":
        return HistGradientBoostingClassifier(max_iter=300, learning_rate=0.1, l2_regularization=1.0,
                                              early_stopping=False, random_state=seed)
    if kind == "rf":
        return RandomForestClassifier(n_estimators=300, min_samples_leaf=1, n_jobs=-1, random_state=seed)
    raise ValueError(kind)


def packet_proba(model, X: pd.DataFrame) -> np.ndarray:
    """Probabilities in LABELS order, computed once per distinct vector."""
    key = pd.util.hash_pandas_object(X, index=False).to_numpy()
    uniq, first, inv = np.unique(key, return_index=True, return_inverse=True)
    p = model.predict_proba(X.iloc[first])
    out = np.zeros((len(uniq), len(LABELS)))
    for j, c in enumerate(model.classes_):
        out[:, _col(c)] = p[:, j]
    return out[inv]


# ------------------------------------------------------------------ window level
def window_features(P: np.ndarray) -> np.ndarray:
    """P: (packets, classes) -> [mean, max, share-of-argmax] = 3 x 15 features."""
    share = np.bincount(P.argmax(1), minlength=P.shape[1]) / len(P)
    return np.concatenate([P.mean(0), P.max(0), share])


def softmax_t(logp: np.ndarray, T: float) -> np.ndarray:
    z = logp / T
    z = z - z.max(axis=-1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=-1, keepdims=True)


def make_window_model(seed: int):
    return make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=5000, random_state=seed))


@dataclass
class WindowClassifier:
    packet_model: object
    window_model: object
    temperature: float = 1.0
    meta: dict = field(default_factory=dict)

    def proba_from_packet_probs(self, Ps: list[np.ndarray]) -> np.ndarray:
        F = np.stack([window_features(P) for P in Ps])
        q = np.zeros((len(F), len(LABELS)))
        p = self.window_model.predict_proba(F)
        for j, c in enumerate(self.window_model.classes_):
            q[:, _col(c)] = p[:, j]
        return softmax_t(np.log(np.clip(q, 1e-12, 1.0)), self.temperature)

    def proba_raw_windows(self, windows: list[pd.DataFrame]) -> np.ndarray:
        """windows: list of DataFrames with exactly the 49 raw protocol fields."""
        sizes = [len(w) for w in windows]
        allp = pd.concat(windows, ignore_index=True)
        if list(allp.columns) != AGRIEDGE_FEATURES:
            raise ValueError("window must contain exactly the 49 protocol fields, in schema order")
        P = packet_proba(self.packet_model, model_matrix_v2(repair_features(allp)))
        Ps = np.split(P, np.cumsum(sizes)[:-1])
        return self.proba_from_packet_probs(Ps)


# ------------------------------------------------------------------ persistence
def sha256_file(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def save(clf: WindowClassifier, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(clf.packet_model, out_dir / "packet_model.joblib")
    joblib.dump(clf.window_model, out_dir / "window_model.joblib")
    meta = dict(clf.meta, temperature=clf.temperature, labels=LABELS,
                files={n: sha256_file(out_dir / n) for n in ("packet_model.joblib", "window_model.joblib")})
    (out_dir / "model_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    meta["model_hash"] = "sha256:" + hashlib.sha256(
        json.dumps(meta["files"], sort_keys=True).encode() + repr(clf.temperature).encode()).hexdigest()
    (out_dir / "model_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def load(model_dir: Path, expected_hash: str | None = None) -> WindowClassifier:
    meta = json.loads((model_dir / "model_meta.json").read_text(encoding="utf-8"))
    for n, h in meta["files"].items():
        if sha256_file(model_dir / n) != h:
            raise ValueError(f"{n} hash mismatch")
    if expected_hash and meta["model_hash"] != expected_hash:
        raise ValueError("model_hash mismatch")
    if meta["labels"] != LABELS:
        raise ValueError("label order mismatch")
    pm = joblib.load(model_dir / "packet_model.joblib")
    if hasattr(pm, "n_jobs"):
        pm.n_jobs = 1          # single-threaded inference: bit-exact, order-independent sums
    return WindowClassifier(pm, joblib.load(model_dir / "window_model.joblib"), meta["temperature"], meta)
