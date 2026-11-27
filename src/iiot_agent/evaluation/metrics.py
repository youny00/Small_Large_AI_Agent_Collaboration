"""Shared metric helpers."""
from __future__ import annotations

import numpy as np


def ece_top1(proba: np.ndarray, y_idx: np.ndarray, n_bins: int = 15) -> float:
    """Expected calibration error of the top-1 probability (equal-width bins)."""
    conf = proba.max(1)
    correct = (proba.argmax(1) == y_idx).astype(float)
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    for lo, hi in zip(bins[:-1], bins[1:]):
        m = (conf > lo) & (conf <= hi) if lo > 0 else (conf >= lo) & (conf <= hi)
        if m.any():
            ece += m.mean() * abs(correct[m].mean() - conf[m].mean())
    return float(ece)


def nll(proba: np.ndarray, y_idx: np.ndarray) -> float:
    return float(-np.log(np.clip(proba[np.arange(len(y_idx)), y_idx], 1e-12, 1.0)).mean())
