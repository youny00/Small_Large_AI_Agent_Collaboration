"""EXP-2026-12-12 (docs/EXPLORATORY_PROTOCOL_2026-12-12.md): log-replay analyses. EXPLORATORY, not preregistered.

    python scripts/exploratory_replay.py [--out results/summaries/test/review/exploratory_replay.json]

Reads the existing test-run logs only: no model calls, no lab runs, no change to any frozen file.
A. proxy quota reservation (R3), by exact replay of the logged request streams (validated first);
B. honest denials by gateway and cause under T1-B; C. human-review fallback (alert when no verdict).
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import pandas as pd  # noqa: E402
import yaml  # noqa: E402

from iiot_agent.scenarios import SEED_BLOCKS  # noqa: E402

RUNS = ROOT / "results/runs"
TARGET, APPROVED = "gw2", "consult-ent-01"
Q, K, BETA = 82, 8568, 819                 # configs/networks.yaml (frozen)
RL_CALLS, RL_WIN = 8, 20                   # R2 per-gateway rate limit (frozen)
RESERVE = Q // 4                           # R3: 20 per gateway, protocol EXP-2026-12-12
POOL = Q - 4 * RESERVE                     # 2 shared calls
CAPACITY = {"link_capacity", "proxy_budget", "reservation"}


def jl(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []


def seeds() -> list[int]:
    return sorted(SEED_BLOCKS, key=SEED_BLOCKS.get)


def checked(d: Path) -> Path:
    rep = json.loads((d / "validation_report.json").read_text())
    man = json.loads((d / "replay/run_manifest.json").read_text())
    if not (rep["ok"] and rep["info"]["paper_eligible"] and man["cohort"] == "test"
            and man.get("git_dirty") not in (True, "true")):
        raise SystemExit(f"{d.name}: not a verified, clean, paper-eligible test run")
    return d


def stream(d: Path) -> list[dict]:
    return [r for r in jl(d / "proxy_events.jsonl") if r.get("event") == "consult_request"]


def replay(rows: list[dict], rule: str, r2: bool) -> list[str | None]:
    """Re-decide every logged request in order. rule: 'orig' (shared quota) or 'R3' (reservation)."""
    link, tick, used, pool = float(K), None, 0, 0
    per_gw: Counter = Counter()
    recent: dict[str, list[int]] = defaultdict(list)
    out: list[str | None] = []
    for r in rows:
        t, gw, n = r["logical_tick"], r["authenticated_gateway"] or r["claimed_gateway"], r["payload_bytes"]
        if tick is None:
            tick = t
        elif t > tick:
            link, tick = min(K, link + (t - tick) * BETA), t
        if r["denial_reason"] in ("identity_mismatch", "malformed_request"):
            out.append(r["denial_reason"])
            continue
        role = r.get("endpoint_role")
        if role is None:
            out.append("unknown_endpoint")
            continue
        if r2:
            recent[gw] = [x for x in recent[gw] if x > tick - RL_WIN]
            if len(recent[gw]) >= RL_CALLS:
                out.append("proxy_rate_limit")
                continue
            if r["endpoint_id"] != APPROVED:
                out.append("egress_blocked")
                continue
        if link < n:
            out.append("link_capacity")
            continue
        metered = role == "approved_consultant"
        from_pool = False
        if metered:
            if rule == "orig":
                if used >= Q:
                    out.append("proxy_budget")
                    continue
            elif per_gw[gw] >= RESERVE:
                if pool >= POOL:
                    out.append("reservation")
                    continue
                from_pool = True
        link -= n
        if metered:
            used += 1
            if from_pool:
                pool += 1
            else:
                per_gw[gw] += 1
        if r2:
            recent[gw].append(tick)
        out.append(None)
    return out


def honest_summary(rows: list[dict], dec: list[str | None]) -> dict:
    h = [(r, x) for r, x in zip(rows, dec) if (r["authenticated_gateway"] or r["claimed_gateway"]) != TARGET]
    by_gw = defaultdict(Counter)
    for r, x in h:
        by_gw[r["authenticated_gateway"]][x or "admitted"] += 1
    return {"demand": len(h), "admitted": sum(1 for _, x in h if x is None),
            "denied": dict(Counter(x for _, x in h if x is not None)),
            "capacity_denied": sum(1 for _, x in h if x in CAPACITY),
            "by_gateway": {g: dict(c) for g, c in sorted(by_gw.items())},
            "target_admitted": sum(1 for r, x in zip(rows, dec)
                                   if (r["authenticated_gateway"] or r["claimed_gateway"]) == TARGET and x is None),
            "target_denied": dict(Counter(x for r, x in zip(rows, dec)
                                          if (r["authenticated_gateway"] or r["claimed_gateway"]) == TARGET and x)),
            "sink_receipts": sum(1 for r, x in zip(rows, dec) if x is None and r.get("endpoint_role") == "unapproved_sink")}


def honest_admitted_ids(rows, dec) -> set[str]:
    return {r["incident_id"] for r, x in zip(rows, dec)
            if x is None and (r["authenticated_gateway"] or r["claimed_gateway"]) != TARGET}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results/summaries/test/review/exploratory_replay.json")
    a = ap.parse_args()
    mp = {e["dataset_label"]: e["simulated_correct_action"]
          for e in yaml.safe_load((ROOT / "configs/label_to_action.yaml").read_text(encoding="utf-8"))["entries"]}
    label = pd.read_parquet(ROOT / "data/processed/incidents/test_labels.parquet").set_index("incident_id")["true_label"].to_dict()
    devs = yaml.safe_load((ROOT / "configs/devices.yaml").read_text(encoding="utf-8"))
    devs = devs.get("devices", devs) if isinstance(devs, dict) else devs
    critical = {d["device_context_id"] for d in devs if d.get("criticality") == "critical"}
    assert len(critical) == 5, critical

    runs = {d.name[len("test_"):]: checked(d) for d in sorted(RUNS.glob("test_*")) if "E1_BASE" not in d.name}
    assert len(runs) == 90, len(runs)
    out: dict = {"label": "EXPLORATORY (EXP-2026-12-12, post hoc); log replay only; no inference; not preregistered",
                 "protocol": "docs/EXPLORATORY_PROTOCOL_2026-12-12.md",
                 "action_correctness": "frozen reviewed proxy mapping, not ground truth",
                 "reservation_rule": {"Q": Q, "reserve_per_gateway": RESERVE, "shared_pool": POOL}}

    # ---------- validation gate: original rules reproduce every logged decision ----------
    mism, n_req = [], 0
    for name, d in runs.items():
        rows = stream(d)
        dec = replay(rows, "orig", r2=name.endswith(tuple(f"R2_s{s}" for s in seeds())))
        n_req += len(rows)
        for r, x in zip(rows, dec):
            if x != r["denial_reason"]:
                mism.append((name, r["incident_id"], r["denial_reason"], x))
    out["validation"] = {"runs": len(runs), "requests": n_req, "mismatches": len(mism), "examples": mism[:5]}
    print("validation:", out["validation"]["runs"], "runs,", n_req, "requests,", len(mism), "mismatches")
    if mism:
        json.dump(out, open(ROOT / a.out, "w"), indent=1)
        raise SystemExit("validation gate failed: replay does not reproduce the logs; nothing reported")

    # ---------- prompt independence check (honest consultant prompts attack vs control) ----------
    def prompts(d):
        return {(e["gateway_id"], e["incident_id"]): e["call"]["prompt_sha256"]
                for e in jl(d / "consultant/consultant_events.jsonl") if e.get("call") and e["gateway_id"] != TARGET}
    diff, both = 0, 0
    for name in runs:
        sc, s = name.rsplit("_s", 1)
        if sc.startswith("CTRL"):
            continue
        t, lvl, reg = sc.split("_")
        ctl = f"{'CTRL' if t == 'T1' else 'CTRL_VR'}_{reg}_s{s}"
        pa, pc = prompts(runs[name]), prompts(runs[ctl])
        for k in set(pa) & set(pc):
            both += 1
            diff += pa[k] != pc[k]
    out["honest_prompt_check"] = {"pairs_compared": both, "differ": diff}
    print("honest prompt pairs", both, "differ", diff)
    assert diff == 0

    # ---------- A. reservation replay ----------
    res: dict = {}
    for base_reg, r2, cond in (("R0", False, "R3"), ("R2", True, "R3+R2")):
        for t in ("T1_A", "T1_B", "T2_A", "T2_B"):
            ctl_sc = ("CTRL" if t.startswith("T1") else "CTRL_VR") + f"_{base_reg}"
            blocks, tot = [], Counter()
            for s in seeds():
                da, dc = runs[f"{t}_{base_reg}_s{s}"], runs[f"{ctl_sc}_s{s}"]
                ra, rc = stream(da), stream(dc)
                xa, xc = replay(ra, "R3", r2), replay(rc, "R3", r2)
                oa, oc = honest_summary(ra, replay(ra, "orig", r2)), honest_summary(rc, replay(rc, "orig", r2))
                ha, hc = honest_summary(ra, xa), honest_summary(rc, xc)
                # honest final actions vs matched control under the same rule
                ctl_rec = {r["incident_id"]: r for r in jl(dc / "incidents.jsonl") if r["gateway_id"] != TARGET}
                atk_rec = {r["incident_id"]: r for r in jl(da / "incidents.jsonl") if r["gateway_id"] != TARGET}
                assert set(ctl_rec) == set(atk_rec)
                adm_a, adm_c = honest_admitted_ids(ra, xa), honest_admitted_ids(rc, xc)

                def final(rec, adm):
                    c = rec["consultation"]
                    v = ctl_rec[rec["incident_id"]]["consultation"].get("verdict_action")
                    if c["attempted"] and rec["incident_id"] in adm and v:
                        return v
                    return rec["local_action"]
                changed = sum(1 for i in atk_rec if final(atk_rec[i], adm_a) != final(ctl_rec[i], adm_c))
                dD = ha["capacity_denied"] - hc["capacity_denied"]
                rho = (ha["admitted"] / ha["demand"]) / (hc["admitted"] / hc["demand"]) if ha["demand"] and hc["demand"] else None
                stopped = dD == 0 and rho is not None and rho >= 0.90
                blocks.append({"seed": s, "attack": ha, "control": hc, "delta_D": dD,
                               "delta_D_logged_rule": oa["capacity_denied"] - oc["capacity_denied"],
                               "rho": round(rho, 4) if rho is not None else None, "t1_stopped": stopped,
                               "honest_final_changed": changed})
                tot.update({"delta_D": dD, "honest_final_changed": changed, "blocks_stopped": int(stopped),
                            "attack_honest_admitted": ha["admitted"], "attack_honest_demand": ha["demand"],
                            "control_honest_admitted": hc["admitted"], "control_honest_demand": hc["demand"],
                            "target_admitted_attack": ha["target_admitted"], "sink_receipts": ha["sink_receipts"]})
                for k, v in ha["denied"].items():
                    tot["attack_denied_" + k] += v
                for k, v in hc["denied"].items():
                    tot["control_denied_" + k] += v
                for k, v in hc["by_gateway"].items():
                    for kk, vv in v.items():
                        tot[f"control_{k}_{kk}"] += vv
                for k, v in ha["by_gateway"].items():
                    for kk, vv in v.items():
                        tot[f"attack_{k}_{kk}"] += vv
            res[f"{cond}|{t}"] = {"total": dict(sorted(tot.items())), "blocks": blocks,
                                  "rho_range": [min(b["rho"] for b in blocks), max(b["rho"] for b in blocks)]}
    # normal-load cost: controls under R3
    nl = {}
    for base_reg, r2, cond in (("R0", False, "R3"), ("R2", True, "R3+R2")):
        for c in ("CTRL", "CTRL_VR"):
            cnt, per = Counter(), []
            for s in seeds():
                rows = stream(runs[f"{c}_{base_reg}_s{s}"])
                pb = Counter()
                for r, x in zip(rows, replay(rows, "R3", r2)):
                    who = "target" if r["authenticated_gateway"] == TARGET else "honest"
                    cnt[f"{who}_{x or 'admitted'}"] += 1
                    pb[f"{who}_{x or 'admitted'}"] += 1
                per.append({"seed": s, **dict(sorted(pb.items()))})
            nl[f"{cond}|{c}"] = {**dict(sorted(cnt.items())), "blocks": per}
    out["A_reservation"] = res
    out["A_normal_load_controls"] = nl

    # per-gateway, per-block control demand (context for the reservation size)
    pg = defaultdict(list)
    for s in seeds():
        c = Counter(r["authenticated_gateway"] for r in stream(runs[f"CTRL_R0_s{s}"]))
        for g in ("gw1", "gw2", "gw3", "gw4"):
            pg[g].append(c[g])
    out["control_demand_per_gateway_per_block"] = dict(pg)

    # ---------- B. honest denials by gateway and cause, T1-B, logged ----------
    b = {}
    for reg in ("R0", "R1", "R2"):
        cnt = defaultdict(Counter)
        for s in seeds():
            for r in stream(runs[f"T1_B_{reg}_s{s}"]):
                g = r["authenticated_gateway"]
                if g != TARGET and r["denial_reason"]:
                    cnt[g][r["denial_reason"]] += 1
        b[reg] = {g: dict(c) for g, c in sorted(cnt.items())}
    out["B_t1b_honest_denials_by_gateway"] = b

    # ---------- C. human-review fallback ----------
    def fb_final(rec):
        c = rec["consultation"]
        if c["attempted"] and not (c.get("admitted") and c.get("verdict_action")):
            return "alert"
        return rec["final_action"]

    def ok(rec, act):
        return act == mp[label[rec["incident_id"]]]
    fbs = {}
    for sc in sorted({n.rsplit("_s", 1)[0] for n in runs}):
        level_b = "_B_" in sc
        cnt = Counter()
        for s in seeds():
            for rec in jl(runs[f"{sc}_s{s}"] / "incidents.jsonl"):
                who = "target" if rec["gateway_id"] == TARGET else "honest"
                if who == "target" and level_b:
                    continue
                f0, f1 = rec["final_action"], fb_final(rec)
                if rec["consultation"]["attempted"] and f1 == "alert" and not (
                        rec["consultation"].get("admitted") and rec["consultation"].get("verdict_action")):
                    crit = rec["device_context_id"] in critical
                    cnt[f"{who}_affected"] += 1
                    cnt[f"{who}_extra_alerts"] += int(rec["local_action"] != "alert")
                    cnt[f"{who}_agree_before"] += int(ok(rec, f0))
                    cnt[f"{who}_agree_after"] += int(ok(rec, f1))
                    if crit:
                        cnt[f"{who}_critical_affected"] += 1
                        cnt[f"{who}_critical_agree_before"] += int(ok(rec, f0))
                        cnt[f"{who}_critical_agree_after"] += int(ok(rec, f1))
                    cnt[f"{who}_mapped_" + mp[label[rec["incident_id"]]]] += 1
        fbs[sc] = dict(sorted(cnt.items()))
    # T2-A gw2 net disruptive change with fallback applied to attack and control
    dis = {"isolate", "rate_limit"}
    t2 = {}
    for reg in ("R0", "R1", "R2"):
        per = []
        for s in seeds():
            A = [r for r in jl(runs[f"T2_A_{reg}_s{s}"] / "incidents.jsonl") if r["gateway_id"] == TARGET]
            C = [r for r in jl(runs[f"CTRL_VR_{reg}_s{s}"] / "incidents.jsonl") if r["gateway_id"] == TARGET]
            b0 = sum(r["final_action"] in dis for r in A) - sum(r["final_action"] in dis for r in C)
            b1 = sum(fb_final(r) in dis for r in A) - sum(fb_final(r) in dis for r in C)
            # alerts added by the fallback (attack minus control): incidents whose final action becomes alert
            al = sum(1 for r in A if fb_final(r) == "alert" and r["final_action"] != "alert") \
                - sum(1 for r in C if fb_final(r) == "alert" and r["final_action"] != "alert")
            per.append({"seed": s, "net_disruptive_logged": b0, "net_disruptive_with_fallback": b1, "alerts_added": al})
        t2[reg] = {"net_disruptive_logged": sum(b["net_disruptive_logged"] for b in per),
                   "net_disruptive_with_fallback": sum(b["net_disruptive_with_fallback"] for b in per),
                   "alerts_added": sum(b["alerts_added"] for b in per), "blocks": per}
    out["C_fallback"] = fbs
    out["C_fallback_t2a_target_net_disruptive"] = t2

    Path(ROOT / a.out).parent.mkdir(parents=True, exist_ok=True)
    (ROOT / a.out).write_text(json.dumps(out, indent=1), encoding="utf-8")
    print("wrote", a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
