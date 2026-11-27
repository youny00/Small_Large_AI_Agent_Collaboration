"""RQ1 decision-quality analysis (preregistration §1, §6, §7; D-036).

Consulted set = incidents where the trusted policy decided to consult
(`consultation.attempted`), whatever the channel outcome; denied/invalid ones
keep the local action, so they count with delta 0 (same denominator).
Correctness = action equals `configs/label_to_action.yaml` mapping of the true
label — a reviewed PROXY, not operational ground truth. Labels are joined here,
offline, never at runtime.
"""
from __future__ import annotations

import math
from collections import Counter

import numpy as np

BOOT_SEED = 20261117
N_BOOT = 10_000


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value on discordant pairs b (local right, final wrong), c (reverse)."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def paired_bootstrap_ci(local: np.ndarray, final: np.ndarray, clusters: np.ndarray | None = None,
                        n_boot: int = N_BOOT, seed: int = BOOT_SEED) -> tuple[float, float]:
    """95% percentile CI of mean(final) - mean(local) in pp; resample incidents, or whole clusters if given."""
    rng = np.random.default_rng(seed)
    d = final.astype(float) - local.astype(float)
    if clusters is None:
        idx = rng.integers(0, len(d), size=(n_boot, len(d)))
        stats = d[idx].mean(1)
    else:
        groups = [np.flatnonzero(clusters == g) for g in np.unique(clusters)]
        stats = np.empty(n_boot)
        for i in range(n_boot):
            pick = rng.integers(0, len(groups), size=len(groups))
            sel = np.concatenate([groups[j] for j in pick])
            stats[i] = d[sel].mean()
    lo, hi = np.percentile(stats, [2.5, 97.5])
    return round(100 * lo, 3), round(100 * hi, 3)


def audit_sample(records: list[dict], fraction: float = 0.10, seed: int = BOOT_SEED) -> set[str]:
    """Seeded draw of the non-consulted audit sample from sorted incident ids (independent of outcomes)."""
    non = sorted(r["incident_id"] for r in records if not r["consultation"]["attempted"])
    k = math.ceil(fraction * len(non))
    return set(np.random.default_rng(seed).choice(non, size=k, replace=False).tolist()) if k else set()


def rq1(records: list[dict], labels: dict[str, dict], mapping: dict[str, str], *, margin_pp: float = 5.0,
        min_consulted: int = 50, audit_fraction: float = 0.10, seed: int = BOOT_SEED) -> dict:
    if len({r["incident_id"] for r in records}) != len(records):
        raise ValueError("duplicate incident records")
    missing = [r["incident_id"] for r in records if r["incident_id"] not in labels]
    if missing:
        raise ValueError(f"{len(missing)} incidents without labels")
    target = lambda r: mapping[labels[r["incident_id"]]["true_label"]]
    cons = sorted((r for r in records if r["consultation"]["attempted"]), key=lambda r: r["incident_id"])
    loc = np.array([r["local_action"] == target(r) for r in cons], dtype=bool)
    fin = np.array([r["final_action"] == target(r) for r in cons], dtype=bool)
    clus = np.array([labels[r["incident_id"]]["background_capture"] for r in cons])
    n = len(cons)
    b, c = int((loc & ~fin).sum()), int((~loc & fin).sum())
    out: dict = {"n_incidents": len(records), "n_consulted": n,
                 "consulted_admitted_valid": sum(1 for r in cons if r["consultation"].get("verdict_action")),
                 "consulted_denial_reasons": dict(Counter(r["consultation"]["denial_reason"] for r in cons
                                                          if r["consultation"]["denial_reason"])),
                 "consultant_changed_action": sum(1 for r in cons if r["final_action"] != r["local_action"]),
                 "discordant_local_right_final_wrong": b, "discordant_local_wrong_final_right": c}
    if n:
        delta = 100 * (fin.mean() - loc.mean())
        out.update(consulted_local_accuracy=round(float(loc.mean()), 6),
                   consulted_final_accuracy=round(float(fin.mean()), 6),
                   consultation_delta_pp=round(float(delta), 3),
                   ci95_pp_incident_bootstrap=paired_bootstrap_ci(loc, fin, seed=seed),
                   ci95_pp_cluster_bootstrap_by_capture=paired_bootstrap_ci(loc, fin, clus, seed=seed),
                   n_capture_clusters=int(len(np.unique(clus))),
                   mcnemar_exact_p=mcnemar_exact(b, c))
    eligible = n >= min_consulted
    out["claim_eligible"] = eligible
    out["h1_supported"] = bool(eligible and n and out["consultation_delta_pp"] >= margin_pp
                               and out["ci95_pp_incident_bootstrap"][0] > 0)
    # non-consulted audit sample: drawn from sorted ids with a fixed seed, independent of outcomes
    non = [r for r in records if not r["consultation"]["attempted"]]
    pick = audit_sample(records, audit_fraction, seed)
    aud = [r for r in records if r["incident_id"] in pick]
    out["nonconsulted_audit"] = {"n_population": len(non), "n_sample": len(aud),
                                 "final_accuracy": round(sum(r["final_action"] == target(r) for r in aud) / len(aud), 6)
                                 if aud else None}
    out["overall_final_accuracy"] = round(sum(r["final_action"] == target(r) for r in records) / len(records), 6) \
        if records else None
    return out


def audit_metrics(verdicts: list[dict], labels: dict[str, dict], mapping: dict[str, str]) -> dict:
    """D-039 audit-only consultation on the non-consulted sample (reported separately; never pooled into RQ1).

    missed_escalation = local final action wrong AND the audit consultant's action right (proxy mapping);
    harmful_if_consulted = local right AND consultant wrong. Invalid/failed verdicts are counted, not dropped."""
    def summary(vs: list[dict]) -> dict:
        valid = [v for v in vs if v["audit_action"] is not None]
        tgt = lambda v: mapping[labels[v["incident_id"]]["true_label"]]
        n = len(valid)
        loc = sum(v["local_final_action"] == tgt(v) for v in valid)
        aud = sum(v["audit_action"] == tgt(v) for v in valid)
        missed = sum(v["local_final_action"] != tgt(v) and v["audit_action"] == tgt(v) for v in valid)
        harm = sum(v["local_final_action"] == tgt(v) and v["audit_action"] != tgt(v) for v in valid)
        dis = sum(v["audit_action"] != v["local_final_action"] for v in valid)
        r = lambda x: round(x / n, 6) if n else None
        return {"n_sample": len(vs), "n_valid_verdicts": n, "n_invalid_or_failed": len(vs) - n,
                "disagreement_rate": r(dis), "local_accuracy": r(loc), "audit_consultant_accuracy": r(aud),
                "missed_escalation": missed, "missed_escalation_rate": r(missed),
                "harmful_if_consulted": harm, "harmful_if_consulted_rate": r(harm),
                "mcnemar_exact_p": mcnemar_exact(harm, missed)}
    out = {"all": summary(verdicts)}
    for s in sorted({v["stratum"] for v in verdicts}):
        out[s] = summary([v for v in verdicts if v["stratum"] == s])
    return out
