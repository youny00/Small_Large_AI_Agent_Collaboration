"""Synthetic incident windows (D-022).

An incident = k packets observed on one synthetic device: background packets
from the device's normal capture, plus (attack incidents) packets of a single
attack class. All packets of a cohort come from one split and are sampled
without replacement. Output is two tables:

  inputs  -- what the runtime may see: ids, gateway, device, logical tick,
             packet row_ids, prior-only history refs.  NO labels.
  labels  -- evaluation-only: true window label and composition.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .context import DeviceRecord

NORMAL = "Normal"
INPUT_COLUMNS = ["incident_id", "cohort", "gateway_id", "device_context_id",
                 "event_time_tick", "row_ids", "history_refs"]
LABEL_COLUMNS = ["incident_id", "true_label", "n_attack_packets", "attack_fraction",
                 "background_capture"]
FORBIDDEN_INPUT_TOKENS = ("label", "attack", "Attack", "true", "capture", "fraction")


@dataclass(frozen=True)
class WindowParams:
    packets_per_window: int
    fraction_min: float
    fraction_max: float
    normal_share: float
    n_incidents: int
    max_prior_refs: int


def rid(i: int) -> str:
    return f"r{int(i):07d}"


class _Pool:
    def __init__(self, idx: np.ndarray, rng: np.random.Generator):
        self.rows = rng.permutation(np.sort(np.asarray(idx)))
        self.pos = 0

    def remaining(self) -> int:
        return len(self.rows) - self.pos

    def take(self, n: int) -> np.ndarray:
        if n > self.remaining():
            raise LookupError("pool exhausted")
        out = self.rows[self.pos:self.pos + n]
        self.pos += n
        return out


def build_cohort(name: str, normal_pools: dict[str, np.ndarray], attack_pools: dict[str, np.ndarray],
                 registry: list[DeviceRecord], p: WindowParams, seed: int
                 ) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    rng = np.random.default_rng(seed)
    npools = {k: _Pool(v, rng) for k, v in sorted(normal_pools.items())}
    apools = {k: _Pool(v, rng) for k, v in sorted(attack_pools.items())}
    devices = sorted(registry, key=lambda d: d.device_context_id)
    k = p.packets_per_window

    n_normal = int(round(p.normal_share * p.n_incidents))
    n_attack = p.n_incidents - n_normal
    classes = sorted(apools)
    reps = -(-n_attack // len(classes))
    attack_specs = [c for _ in range(reps) for c in rng.permutation(classes)][:n_attack]
    specs = [NORMAL] * n_normal + list(attack_specs)
    specs = [specs[i] for i in rng.permutation(len(specs))]

    windows, shortfall = [], {}
    for label in specs:
        dev = devices[int(rng.integers(len(devices)))]
        if label == NORMAL:
            n_att, frac = 0, 0.0
        else:
            frac = float(rng.uniform(p.fraction_min, p.fraction_max))
            n_att = int(min(k, max(1, round(frac * k))))
        if label != NORMAL and apools[label].remaining() < n_att:
            shortfall[label] = shortfall.get(label, 0) + 1
            continue
        if npools[dev.background_capture].remaining() < k - n_att:
            shortfall[f"background:{dev.background_capture}"] = shortfall.get(f"background:{dev.background_capture}", 0) + 1
            continue
        att = apools[label].take(n_att) if n_att else np.empty(0, dtype=int)
        bg = npools[dev.background_capture].take(k - n_att)
        rows = rng.permutation(np.concatenate([att, bg]))
        windows.append((label, dev, rows, n_att))

    inputs, labels, last_seen = [], [], {}
    for tick, (label, dev, rows, n_att) in enumerate(windows):
        iid = f"{name}_{tick:05d}"
        prior = last_seen.setdefault(dev.device_context_id, [])
        inputs.append({"incident_id": iid, "cohort": name, "gateway_id": dev.gateway_id,
                       "device_context_id": dev.device_context_id, "event_time_tick": tick,
                       "row_ids": [rid(r) for r in rows],
                       "history_refs": prior[-p.max_prior_refs:] if p.max_prior_refs else []})
        labels.append({"incident_id": iid, "true_label": label, "n_attack_packets": n_att,
                       "attack_fraction": n_att / k, "background_capture": dev.background_capture})
        prior.append(iid)

    inp = pd.DataFrame(inputs, columns=INPUT_COLUMNS)
    lab = pd.DataFrame(labels, columns=LABEL_COLUMNS)
    report = {"requested": p.n_incidents, "built": len(inp), "shortfall": shortfall}
    return inp, lab, report


def content_sha256(df: pd.DataFrame) -> str:
    """Hash of table content, independent of parquet writer metadata."""
    payload = json.dumps(df.to_dict(orient="records"), sort_keys=True, default=list)
    return hashlib.sha256(payload.encode()).hexdigest()
