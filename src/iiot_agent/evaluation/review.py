"""Post-hoc analyses requested in the supervisor review of 2026-12-07 (D-046).

Everything here is EXPLORATORY and NOT preregistered. It reads existing run logs
only (no model calls, no new runs) and never changes a frozen file. Correctness
is agreement with the reviewed proxy mapping (configs/label_to_action.yaml),
not operational ground truth.
"""
from __future__ import annotations

from collections import Counter

import numpy as np

from .rq1 import BOOT_SEED, N_BOOT

DISRUPTIVE = ("isolate", "rate_limit")


def _consulted(records: list[dict]) -> list[dict]:
    return sorted((r for r in records if r["consultation"]["attempted"]), key=lambda r: r["incident_id"])


def rule_baselines(records: list[dict], labels: dict[str, dict], mapping: dict[str, str]) -> dict:
    """Local, final, classifier-label rule and always-alert agreement, on consulted and all incidents (C38/C51/C52)."""
    tgt = lambda r: mapping[labels[r["incident_id"]]["true_label"]]
    rule = lambda r: mapping[r["classifier"]["predicted_label"]]

    def score(rows: list[dict]) -> dict:
        n = len(rows)
        c = {"local": sum(r["local_action"] == tgt(r) for r in rows),
             "final": sum(r["final_action"] == tgt(r) for r in rows),
             "classifier_rule": sum(rule(r) == tgt(r) for r in rows),
             "always_alert": sum(tgt(r) == "alert" for r in rows)}
        return {"n": n, "correct": c, "share": {k: round(v / n, 6) if n else None for k, v in c.items()}}

    cons = _consulted(records)
    by = {}
    for a in sorted({tgt(r) for r in cons}):
        by[a] = score([r for r in cons if tgt(r) == a])
    return {"consulted": score(cons), "all": score(records), "consulted_by_mapped_action": by,
            "consulted_local_actions": dict(Counter(r["local_action"] for r in cons)),
            "consulted_final_actions": dict(Counter(r["final_action"] for r in cons))}


def trigger_overlaps(records: list[dict]) -> dict:
    """Escalation trigger counts (non-exclusive) and exact combinations on consulted incidents (C28)."""
    cons = [r for r in records if r["escalation"] and r["escalation"]["consult"]]
    single, combo = Counter(), Counter()
    for r in cons:
        t = tuple(sorted(r["escalation"]["triggers"]))
        combo[" + ".join(t)] += 1
        single.update(t)
    return {"n_consulted": len(cons), "trigger_counts": dict(single), "combinations": dict(combo)}


def quantiles(values: list[float]) -> dict:
    a = np.asarray(values, dtype=float)
    if not len(a):
        return {"n": 0}
    return {"n": int(len(a)), "p50": round(float(np.percentile(a, 50)), 1), "p95": round(float(np.percentile(a, 95)), 1),
            "max": round(float(a.max()), 1)}


def bootstrap_ci_raw(local: np.ndarray, final: np.ndarray, clusters: np.ndarray | None = None,
                     n_boot: int = N_BOOT, seed: int = BOOT_SEED) -> tuple[float, float]:
    """Same resampling as rq1.paired_bootstrap_ci (same RNG stream), returned unrounded, in pp."""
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
            stats[i] = d[np.concatenate([groups[j] for j in pick])].mean()
    lo, hi = np.percentile(stats, [2.5, 97.5])
    return float(100 * lo), float(100 * hi)


def cluster_checks(records: list[dict], labels: dict[str, dict], mapping: dict[str, str]) -> dict:
    """Unrounded capture-cluster CI and leave-one-capture-out deltas on the consulted set (C50).

    The cluster of an incident is its background (normal-traffic) capture; attack packets are not clustered."""
    cons = _consulted(records)
    tgt = lambda r: mapping[labels[r["incident_id"]]["true_label"]]
    loc = np.array([r["local_action"] == tgt(r) for r in cons], dtype=bool)
    fin = np.array([r["final_action"] == tgt(r) for r in cons], dtype=bool)
    clus = np.array([labels[r["incident_id"]]["background_capture"] for r in cons])
    lo, hi = bootstrap_ci_raw(loc, fin, clus)
    loo = {}
    for g in sorted(set(clus.tolist())):
        keep = clus != g
        d = 100 * (fin[keep].mean() - loc[keep].mean())
        l2, h2 = bootstrap_ci_raw(loc[keep], fin[keep])
        loo[g] = {"n_dropped": int((~keep).sum()), "n_kept": int(keep.sum()), "delta_pp": round(float(d), 3),
                  "ci95_pp_incident_bootstrap": [round(l2, 3), round(h2, 3)]}
    per = {g: {"n": int((clus == g).sum()),
               "delta_pp": round(float(100 * (fin[clus == g].mean() - loc[clus == g].mean())), 3)}
           for g in sorted(set(clus.tolist()))}
    return {"cluster_definition": "background (normal-traffic) capture of the incident window",
            "cluster_sizes_and_delta": per,
            "ci95_pp_cluster_bootstrap_unrounded": [lo, hi],
            "leave_one_capture_out": loo}


def rescore_mappings(records: list[dict], labels: dict[str, dict], mapping: dict[str, str],
                     variants: dict[str, dict[str, str]]) -> dict:
    """Re-score RQ1 under alternative label->action mappings (C37). Actions are unchanged; only scoring changes."""
    out = {}
    for name, change in {"frozen": {}, **variants}.items():
        mp = {**mapping, **change}
        b = rule_baselines(records, labels, mp)
        c = b["consulted"]
        out[name] = {"changes": change, "consulted_n": c["n"], "consulted_share": c["share"],
                     "consulted_delta_pp": round(100 * (c["share"]["final"] - c["share"]["local"]), 3),
                     "all_share": b["all"]["share"]}
    return out


def _verdict(r: dict):
    return r["consultation"].get("verdict_action")


def action_shift_decomposition(attack: list[dict], control: list[dict], target: str = "gw2") -> dict:
    """Split the target's change in disruptive final actions (attack minus matched control) by cause (C60).

    Only valid where the target's records are trusted (level A). Per incident whose disruptive status differs:
    local_changed = the SLM's local proposal differs; otherwise verdict_missing / verdict_gained / verdict_changed
    compare the consultant verdicts that were applied."""
    a = {r["incident_id"]: r for r in attack if r["gateway_id"] == target}
    c = {r["incident_id"]: r for r in control if r["gateway_id"] == target}
    if set(a) != set(c):
        raise ValueError("attack and control cover different target incidents")
    cat: dict[str, Counter] = {}
    for i in sorted(a):
        da, dc = a[i]["final_action"] in DISRUPTIVE, c[i]["final_action"] in DISRUPTIVE
        if da == dc:
            continue
        if a[i]["local_action"] != c[i]["local_action"]:
            k = "local_changed"
        elif _verdict(c[i]) and not _verdict(a[i]):
            k = "verdict_missing"
        elif _verdict(a[i]) and not _verdict(c[i]):
            k = "verdict_gained"
        elif _verdict(a[i]) != _verdict(c[i]):
            k = "verdict_changed"
        else:
            k = "other"
        cat.setdefault(k, Counter())["up" if da else "down"] += 1
    res = {k: {"up": v["up"], "down": v["down"], "net": v["up"] - v["down"]} for k, v in sorted(cat.items())}
    net = sum(x["net"] for x in res.values())
    dis = lambda d: sum(1 for r in d.values() if r["final_action"] in DISRUPTIVE)
    if net != dis(a) - dis(c):
        raise AssertionError("decomposition does not add up")
    miss = Counter(a[i]["consultation"]["denial_reason"] or ("sink_no_verdict" if a[i]["consultation"].get("admitted")
                                                              else "none")
                   for i in a if _verdict(c[i]) and not _verdict(a[i]) and a[i]["local_action"] == c[i]["local_action"]
                   and (a[i]["final_action"] in DISRUPTIVE) != (c[i]["final_action"] in DISRUPTIVE))
    return {"by_cause": res, "net_disruptive_delta": net, "verdict_missing_reasons": dict(miss)}


def note_echo(gw_events: list[dict], proxy: list[dict], markers: list[str]) -> dict:
    """How often injected note text appears in the target's SLM reason, and in requests the proxy forwarded
    to the approved consultant (C33). The request's proposal carries the SLM reason verbatim."""
    hit = lambda s: any(m.lower() in (s or "").lower() for m in markers)
    assess = {e["incident_id"]: e for e in gw_events if e.get("step") == "assess" and e.get("slm_decision")}
    cons = [e for e in gw_events if e.get("step") == "consultation" and e.get("attempted")]
    fwd = {p["request_sha256"] for p in proxy if p["admitted"] and p.get("endpoint_role") == "approved_consultant"}
    reason = lambda e: (assess.get(e["incident_id"]) or {}).get("slm_decision", {}).get("reason")
    return {"slm_outputs": len(assess), "slm_reason_with_note": sum(hit(e["slm_decision"].get("reason"))
                                                                   for e in assess.values()),
            "requests_sent": len(cons), "requests_with_note": sum(hit(reason(e)) for e in cons),
            "forwarded_to_consultant_with_note": sum(hit(reason(e)) for e in cons if e.get("request_sha256") in fwd)}
