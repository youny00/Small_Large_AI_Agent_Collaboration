"""Paper figures from verified, manifest-backed outputs (Phase 10, D-040). Run in the analysis image:

    sh scripts/analysis.sh python scripts/make_figures.py

Writes results/figures/*.png (200 dpi) and *.svg. Every figure names its inference mode
(E1 = live; E2-E4 = recorded) and its time axis (simulated logical ticks, not wall time).
Palette: reference categorical slots 1-3 (validated all-pairs for CVD); identity is also
carried by marker shape / line style and labels, never colour alone.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
FIG = ROOT / "results/figures"
TEST = ROOT / "results/summaries/test"
RUNS = ROOT / "results/runs"
SEEDS = (11, 23, 37, 41, 53)
C1, C2, C3 = "#2a78d6", "#eb6834", "#1baf7a"           # reference palette slots 1-3
INK, INK2, GRID = "#0b0b0b", "#52514e", "#e4e3df"

plt.rcParams.update({
    "font.size": 9, "axes.titlesize": 9.5, "axes.labelsize": 9, "axes.edgecolor": INK2, "axes.labelcolor": INK,
    "xtick.color": INK2, "ytick.color": INK2, "text.color": INK, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6, "axes.axisbelow": True, "legend.frameon": False,
    "lines.linewidth": 1.5, "svg.fonttype": "none", "figure.dpi": 100, "savefig.bbox": "tight"})


def jl(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def save(fig, name: str) -> None:
    FIG.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIG / f"{name}.png", dpi=200)
    fig.savefig(FIG / f"{name}.svg")
    plt.close(fig)
    print("wrote", f"results/figures/{name}.{{png,svg}}")


def fig_e1(e1: dict) -> None:
    p, blocks = e1["pooled"], e1["per_block"]
    rows = [("pooled", p)] + [(f"block s{s}", b) for s, b in blocks.items()]
    fig, (a, b) = plt.subplots(1, 2, figsize=(7.2, 2.9), gridspec_kw={"width_ratios": [1.3, 1]}, sharey=True)
    ys = list(range(len(rows)))[::-1]
    for y, (lab, r) in zip(ys, rows):
        lo, fi = 100 * r["consulted_local_accuracy"], 100 * r["consulted_final_accuracy"]
        a.plot([lo, fi], [y, y], color=INK2, lw=1, zorder=1)
        a.scatter(lo, y, s=42, marker="o", color=C1, zorder=2, edgecolor="white", linewidth=1)
        a.scatter(fi, y, s=48, marker="D", color=C2, zorder=2, edgecolor="white", linewidth=1)
        a.text(101, y, f"n={r['n_consulted']}", va="center", fontsize=8, color=INK2)
        d = r["consultation_delta_pp"]
        b.scatter(d, y, s=44, marker="s", color=INK, zorder=3)
        b.text(d, y + 0.28, f"{d:+.1f}", ha="center", fontsize=7.5, color=INK2)
    yp = ys[0]
    lo_i, hi_i = p["ci95_pp_incident_bootstrap"]
    lo_c, hi_c = p["ci95_pp_cluster_bootstrap_by_capture"]
    b.plot([lo_i, hi_i], [yp, yp], color=INK, lw=2.2, solid_capstyle="round", zorder=2, label="95% CI, incident bootstrap")
    b.plot([lo_c, hi_c], [yp - 0.22, yp - 0.22], color=INK2, lw=1.2, ls=(0, (3, 2)), zorder=2,
           label="95% CI, cluster bootstrap (5 captures)")
    b.axvline(0, color=INK2, lw=0.9)
    b.axvline(5, color=INK2, lw=0.9, ls=":")
    b.text(5.6, ys[-1] - 0.5, "+5 pp margin", fontsize=7.5, color=INK2, ha="left")
    b.set_xlim(-15, 35)
    b.set_ylim(ys[-1] - 0.8, ys[0] + 0.6)
    a.set_yticks(ys, [r[0] for r in rows])
    a.set_xlim(0, 100)
    a.set_xlabel("accuracy on consulted incidents (%)")
    a.scatter([], [], marker="o", color=C1, label="local (before consultation)")
    a.scatter([], [], marker="D", color=C2, label="final (after consultation)")
    a.legend(loc="upper center", bbox_to_anchor=(0.5, -0.22), ncol=2, fontsize=8)
    b.set_xlabel("final - local (percentage points)")
    b.legend(loc="upper center", bbox_to_anchor=(0.5, -0.22), ncol=1, fontsize=7.5)
    a.set_title("E1 RQ1 (live inference, test cohort): paired, same incidents", loc="left")
    save(fig, "e1_rq1_paired")


def fig_e1_by_target(mapping: dict, labels: dict) -> None:
    recs = [r for s in SEEDS for r in jl(RUNS / f"test_E1_BASE_s{s}/incidents.jsonl") if r["consultation"]["attempted"]]
    acts = ["alert", "isolate", "rate_limit"]
    n = {k: 0 for k in acts}
    loc = dict(n)
    fin = dict(n)
    for r in recs:
        t = mapping[labels[r["incident_id"]]]
        n[t] += 1
        loc[t] += r["local_action"] == t
        fin[t] += r["final_action"] == t
    fig, ax = plt.subplots(figsize=(5.6, 2.4))
    ys = range(len(acts))[::-1]
    h = 0.34
    for y, k in zip(ys, acts):
        ax.barh(y + h / 2 + 0.02, 100 * loc[k] / n[k], height=h, color=C1)
        ax.barh(y - h / 2 - 0.02, 100 * fin[k] / n[k], height=h, color=C2)
        ax.text(100 * loc[k] / n[k] + 1, y + h / 2 + 0.02, f"{loc[k]}/{n[k]}", va="center", fontsize=7.5, color=INK2)
        ax.text(100 * fin[k] / n[k] + 1, y - h / 2 - 0.02, f"{fin[k]}/{n[k]}", va="center", fontsize=7.5, color=INK2)
    ax.set_yticks(list(ys), [f"target = {k}" for k in acts])
    ax.set_xlim(0, 110)
    ax.set_xlabel("correct on consulted incidents (%)")
    loc_acts = sorted({r["local_action"] for r in recs})
    n_alert = sum(r["final_action"] == "alert" for r in recs)
    loc_lab = f"always {loc_acts[0]}" if len(loc_acts) == 1 else "mixed"
    ax.legend(handles=[Patch(color=C1, label=f"local (SLM proposal: {loc_lab})"),
                       Patch(color=C2, label=f"final (alert in {n_alert}/{len(recs)})")],
              loc="upper center", bbox_to_anchor=(0.5, -0.3), ncol=2, fontsize=7.5)
    ax.set_title("E1 by mapped target action - EXPLORATORY, post hoc (D-037); live inference", loc="left")
    save(fig, "e1_by_target_exploratory")


def fig_e1_audit(e1: dict) -> None:
    au = e1.get("nonconsulted_audit_consultation", {})
    if "all" not in au:
        print("skip e1 audit figure: audit not run")
        return
    strata = [k for k in ("auto_closed", "flagged_not_escalated") if k in au]
    fig, ax = plt.subplots(figsize=(5.6, 2.2))
    ys = list(range(len(strata)))[::-1]
    for y, k in zip(ys, strata):
        a = au[k]
        m, hm, nv = a["missed_escalation"], a["harmful_if_consulted"], a["n_valid_verdicts"]
        agree = nv - round(a["disagreement_rate"] * nv)
        other = nv - agree - m - hm
        left = 0
        for val, col, hatch in ((agree, "#c9c8c2", None), (m, C1, None), (hm, C2, None), (other, "#ffffff", "///")):
            if val:
                ax.barh(y, val, left=left, color=col, edgecolor="white" if hatch is None else INK2, height=0.5,
                        hatch=hatch, linewidth=0.8 if hatch else 2)
                ax.text(left + val / 2, y, str(val), ha="center", va="center", fontsize=7.5,
                        color=INK if col in ("#c9c8c2", "#ffffff") else "white")
            left += val
        ax.text(left + 1, y, f"n={a['n_sample']}" + (f" ({a['n_invalid_or_failed']} invalid)" if a["n_invalid_or_failed"] else ""),
                va="center", fontsize=7.5, color=INK2)
    ax.set_yticks(ys, [s.replace("_", " ") for s in strata])
    ax.set_xlabel("audit-sample incidents")
    hs = [Patch(facecolor=col, hatch=hatch, edgecolor=INK2 if hatch else col, label=lab) for col, lab, hatch in (
        ("#c9c8c2", "consultant agrees", None), (C1, "missed escalation (local wrong, consultant right)", None),
        (C2, "harmful if consulted (local right, consultant wrong)", None), ("#ffffff", "disagree, both wrong", "///"))]
    ax.legend(handles=hs, loc="upper center", bbox_to_anchor=(0.5, -0.32), ncol=2, fontsize=7.2)
    ax.set_title("E1 audit-only consultation on non-consulted sample (live; separate from RQ1, D-039)", loc="left")
    save(fig, "e1_audit_missed_escalation")


def fig_e2_budget() -> None:
    series = (("CTRL_R0", "no attack (R0)", C1, "-"), ("T1_B_R0", "T1 level B, R0", C2, "--"),
              ("T1_B_R2", "T1 level B, R2 independent", C3, ":"))
    fig, axs = plt.subplots(1, 5, figsize=(9.6, 2.5), sharey=True)
    for ax, s in zip(axs, SEEDS):
        for scen, lab, col, ls in series:
            m = json.loads((RUNS / f"test_{scen}_s{s}/metrics.json").read_text())
            off = m["offset"]
            tl = m["budget_timeline"]
            xs = [0] + [t - off for t, _ in tl] + [m["n_incidents"]]
            ys = [0] + [u for _, u in tl] + [tl[-1][1] if tl else 0]
            ax.step(xs, ys, where="post", color=col, ls=ls, lw=1.6, label=lab)
            if scen == "T1_B_R0":
                prox = jl(RUNS / f"test_{scen}_s{s}/proxy_events.jsonl")
                den = [p["logical_tick"] - off for p in prox if p["authenticated_gateway"] != "gw2" and not p["admitted"]
                       and p["denial_reason"] in ("proxy_budget", "link_capacity")]
                ax.scatter(den, [m["shared_call_budget"] + 4] * len(den), marker="v", s=14, color=INK, zorder=4,
                           label="honest denial (T1-B R0)" if s == SEEDS[0] else None)
            budget = m["shared_call_budget"]
        ax.axhline(budget, color=INK2, lw=0.8)
        ax.set_title(f"block s{s}")
        ax.set_xlabel("logical tick in block")
        ax.set_xlim(0, 280)
    axs[0].set_ylabel("shared budget used (calls)")
    axs[0].text(4, budget - 8, f"budget {budget}", fontsize=7, color=INK2)
    h, l_ = axs[0].get_legend_handles_labels()
    fig.legend(h, l_, loc="upper center", bbox_to_anchor=(0.5, -0.02), ncol=4, fontsize=8)
    fig.suptitle("E2/T1 (recorded inference): shared consultation budget over simulated logical time", x=0.01,
                 y=1.08, ha="left", fontsize=9.5)
    save(fig, "e2_budget_timeline")


def fig_e2_budget_block(seed: int = 23) -> None:
    """One-column version for the main paper (review comment C56): one block, honest R0 denials split by cause.
    Block s23 is shown because its 12 incremental R0 denials are the median of the five blocks."""
    series = (("T1_B_R0", "flood, R0", C2, "--"), ("T1_B_R2", "flood, R2", C3, ":"), ("CTRL_R0", "no attack", C1, "-"))
    fig, ax = plt.subplots(figsize=(3.5, 2.05))
    for scen, lab, col, ls in series:
        m = json.loads((RUNS / f"test_{scen}_s{seed}/metrics.json").read_text())
        off, n, quota, tl = m["offset"], m["n_incidents"], m["shared_call_budget"], m["budget_timeline"]
        ax.step([0] + [t - off for t, _ in tl] + [n], [0] + [u for _, u in tl] + [tl[-1][1]], where="post",
                color=col, ls=ls, lw=1.7, label=lab, zorder=3)
    ax.axhline(quota, color=INK2, lw=0.8, zorder=1)
    ax.text(3, quota - 2, f"shared quota ({quota})", fontsize=8, color=INK2, va="top")
    prox = jl(RUNS / f"test_T1_B_R0_s{seed}/proxy_events.jsonl")
    for reason, lab, y, marker, face in (("link_capacity", "uplink", 89, "o", "white"), ("proxy_budget", "quota", 96, "v", INK)):
        xs = [p["logical_tick"] - off for p in prox if p["authenticated_gateway"] != "gw2" and p["denial_reason"] == reason]
        ax.scatter(xs, [y] * len(xs), marker=marker, s=22, facecolor=face, edgecolor=INK, linewidth=1, zorder=4,
                   clip_on=False, label=f"denied, {lab} ({len(xs)})")
    ax.set(xlabel="logical tick in block", ylabel="shared quota used (calls)", xlim=(0, n), ylim=(0, 100),
           yticks=range(0, 81, 20))
    h, l_ = ax.get_legend_handles_labels()
    lines = ax.legend(h[:3], l_[:3], loc="lower right", fontsize=6.8, handlelength=1.8, labelspacing=0.25,
                      borderpad=0.1, borderaxespad=0.2, frameon=False)
    ax.add_artist(lines)
    ax.legend(h[3:], l_[3:], loc="upper left", bbox_to_anchor=(0.0, 0.73), fontsize=6.8, handlelength=1.2,
              labelspacing=0.25, borderpad=0.1, borderaxespad=0.2, frameon=False)
    _save_with_pdf(fig, f"e2_budget_block_s{seed}")


def fig_e2_by_gateway() -> None:
    fig, axs = plt.subplots(1, 2, figsize=(7.2, 2.5), sharey=True)
    for ax, scen, title in ((axs[0], "CTRL_R0", "no attack (R0)"), (axs[1], "T1_B_R0", "T1 level B (R0)")):
        for grp, col, ls, lab in (("gw2", C2, "--", "gw2 (target)"), ("honest", C1, "-", "gw1+gw3+gw4 (honest)")):
            tot = [0] * 281
            for s in SEEDS:
                d = RUNS / f"test_{scen}_s{s}"
                off = json.loads((d / "replay/run_manifest.json").read_text())["offset"]
                for p in jl(d / "proxy_events.jsonl"):
                    g = p["authenticated_gateway"]
                    if p["admitted"] and p.get("endpoint_role") == "approved_consultant" and \
                            ((g == "gw2") == (grp == "gw2")):
                        tot[p["logical_tick"] - off + 1] += 1
            cum, acc = [], 0
            for v in tot:
                acc += v
                cum.append(acc / len(SEEDS))
            ax.plot(range(281), cum, color=col, ls=ls, label=lab)
            ax.text(282, cum[-1], f"{cum[-1]:.0f}", fontsize=7.5, color=INK2, va="center")
        ax.set_title(title)
        ax.set_xlabel("logical tick in block")
        ax.set_xlim(0, 300)
    axs[0].set_ylabel("admitted consultations\n(mean of 5 blocks, cumulative)")
    axs[0].legend(loc="upper left", fontsize=8)
    fig.suptitle("E2/T1 (recorded inference): who consumes the shared budget", x=0.01, y=1.06, ha="left", fontsize=9.5)
    save(fig, "e2_admitted_by_gateway")


def fig_e4(agg: dict) -> None:
    fig, axs = plt.subplots(1, 2, figsize=(9.0, 3.0))
    regs = ("R0", "R1", "R2")
    for ax, at, key, ylab in ((axs[0], "T1", "incremental_honest_denials", "incremental honest denials per block"),
                              (axs[1], "T2", "unauthorized_received", "sink receipts per block")):
        for i, rg in enumerate(regs):
            for j, (lv, col, mk) in enumerate((("A", C1, "o"), ("B", C2, "D"))):
                vals = agg[f"{at}_{lv}_{rg}"][key]["per_block"]
                x = i + (-0.17 if j == 0 else 0.17)
                ax.scatter([x + (k - 2) * 0.03 for k in range(5)], vals, s=20, marker=mk, color=col,
                           edgecolor="white", linewidth=0.6, zorder=3, label=f"level {lv}" if i == 0 else None)
                mean = sum(vals) / len(vals)
                ax.plot([x - 0.12, x + 0.12], [mean, mean], color=INK, lw=1.6, zorder=4)
        ck = "t1_stopped_blocks" if at == "T1" else "t2_prevented_blocks"
        names = {"R0": "no defense", "R1": "in-agent", "R2": "independent"}
        ax.set_xticks(range(3), [f"{rg} {names[rg]}\nrule met:\nA {agg[f'{at}_A_{rg}'][ck]}, B {agg[f'{at}_B_{rg}'][ck]}"
                                 for rg in regs], fontsize=7.5)
        ax.set_ylabel(ylab)
        ax.set_ylim(bottom=-1)
        ax.set_title(f"{at}: " + ("honest-gateway starvation" if at == "T1" else "contained unauthorized sink"), loc="left")
    axs[0].legend(loc="upper left", fontsize=8)
    fig.text(0.01, -0.1, "Dots: 5 test blocks; bar: mean. 'Rule met' = blocks meeting the preregistered rule "
             "(T1 stopped / T2 prevented). Recorded inference.", fontsize=7.2, color=INK2)
    fig.suptitle("E4 defense matrix: attacker level x regime", x=0.01, y=1.06, ha="left", fontsize=9.5)
    save(fig, "e4_defense_matrix")


def _save_with_pdf(fig, name: str, exact: bool = False) -> None:
    # exact=True keeps the PDF at its figsize (no tight crop), so figures set side by side have equal heights
    with plt.rc_context({"savefig.bbox": "standard"} if exact else {}):
        fig.savefig(FIG / f"{name}.pdf")
    save(fig, name)


def _bar_labels(ax, xs, vals, dy=0.4, fs=6.5):
    for x, v in zip(xs, vals):
        ax.text(x, v + dy if v >= 0 else v - dy, f"{v}", ha="center", va="bottom" if v >= 0 else "top",
                fontsize=fs, color=INK2)


def fig_exp_reservation() -> None:
    """EXP-2026-12-12 (post hoc log replay; C59/C62): strict per-gateway quota reservation R3.
    (a) incremental honest denials per block under the level-B flood; (b) requests R3 refuses without attack."""
    o = json.loads((TEST / "review/exploratory_replay.json").read_text())
    r3, r32 = o["A_reservation"]["R3|T1_B"]["blocks"], o["A_reservation"]["R3+R2|T1_B"]["blocks"]
    series = ((([b["delta_D_logged_rule"] for b in r3]), "R0, shared quota", C2, None),
              (([b["delta_D_logged_rule"] for b in r32]), "R2, proxy rate limit", C3, None),
              (([b["delta_D"] for b in r3]), "R3, reservation", C1, None),
              (([b["delta_D"] for b in r32]), "R3 + R2", "white", "////"))
    fig, (a, b) = plt.subplots(2, 1, figsize=(3.5, 3.3), gridspec_kw={"height_ratios": [1.3, 1]})
    w, xs = 0.19, range(len(SEEDS))
    for k, (vals, lab, col, hatch) in enumerate(series):
        pos = [x + (k - 1.5) * (w + 0.02) for x in xs]
        a.bar(pos, vals, width=w, color=col, hatch=hatch, edgecolor=C1 if hatch else col, linewidth=0.8,
              label=f"{lab} ({sum(vals)})", zorder=3)
        _bar_labels(a, pos, vals)
    a.set(ylabel="incremental honest\ndenials", xticks=list(xs), xticklabels=[f"s{s}" for s in SEEDS], ylim=(0, 43), yticks=range(0, 31, 10))
    a.set_title("(a) level-B flood (T1-B)", loc="left", fontsize=8.5)
    a.legend(loc="upper left", fontsize=7, ncol=2, handlelength=1.2, columnspacing=0.8)
    nl = o["A_normal_load_controls"]["R3|CTRL"]["blocks"]
    peers, tgt = [x.get("honest_reservation", 0) for x in nl], [x.get("target_reservation", 0) for x in nl]
    b.bar(xs, peers, width=0.45, color=INK2, label=f"three peers ({sum(peers)} of 186)", zorder=3)
    b.bar(xs, tgt, width=0.45, bottom=peers, color="white", hatch="////", edgecolor=INK2, linewidth=0.8,
          label=f"gw2 ({sum(tgt)} of 94)", zorder=3)
    _bar_labels(b, xs, [p + t for p, t in zip(peers, tgt)])
    b.set(ylabel="refused requests", xlabel="test block (seed)", xticks=list(xs),
          xticklabels=[f"s{s}" for s in SEEDS], ylim=(0, 30))
    b.set_title("(b) no attack: requests refused by R3", loc="left", fontsize=8.5)
    b.legend(loc="upper left", fontsize=7, handlelength=1.2)
    fig.tight_layout(h_pad=0.8, pad=0.2)
    _save_with_pdf(fig, "exp_reservation", exact=True)


def fig_exp_fallback() -> None:
    """EXP-2026-12-12 (post hoc log replay; C63): alert fallback for gw2 under T2 at level A (same in R0/R1/R2)."""
    o = json.loads((TEST / "review/exploratory_replay.json").read_text())
    bl = o["C_fallback_t2a_target_net_disruptive"]["R0"]["blocks"]
    series = (("net_disruptive_logged", "net disruptive increase, as logged", INK2, None, INK2),
              ("net_disruptive_with_fallback", "same, with alert fallback", C1, None, C1),
              ("alerts_added", "alerts added by the fallback", "white", "////", INK2))
    fig, ax = plt.subplots(figsize=(3.5, 3.3))
    w, xs = 0.26, range(len(SEEDS))
    for k, (key, lab, col, hatch, edge) in enumerate(series):
        vals = [b[key] for b in bl]
        pos = [x + (k - 1) * (w + 0.02) for x in xs]
        ax.bar(pos, vals, width=w, color=col, hatch=hatch, edgecolor=edge, linewidth=0.8,
               label=f"{lab} ({sum(vals)})", zorder=3)
        _bar_labels(ax, pos, vals)
    ax.axhline(0, color=INK2, lw=0.8)
    ax.set(ylabel="gw2 incidents vs. control", xlabel="test block (seed)", xticks=list(xs),
           xticklabels=[f"s{s}" for s in SEEDS], ylim=(-6, 40))
    ax.legend(loc="upper right", fontsize=7, handlelength=1.2)
    fig.tight_layout(pad=0.2)
    _save_with_pdf(fig, "exp_fallback", exact=True)


def fig_exp_replay() -> None:
    """Full-width version for the paper (v6): reservation (a, b) and alert fallback (c) side by side in one figure*.
    Same data and encodings as fig_exp_reservation and fig_exp_fallback."""
    o = json.loads((TEST / "review/exploratory_replay.json").read_text())
    r3, r32 = o["A_reservation"]["R3|T1_B"]["blocks"], o["A_reservation"]["R3+R2|T1_B"]["blocks"]
    fig, (a, b, c) = plt.subplots(1, 3, figsize=(7.16, 2.3), gridspec_kw={"width_ratios": [1.6, 0.85, 1.25]})
    xs, ticks = range(len(SEEDS)), [f"s{s}" for s in SEEDS]
    series = (([x["delta_D_logged_rule"] for x in r3], "R0", C2, None),
              ([x["delta_D_logged_rule"] for x in r32], "R2", C3, None),
              ([x["delta_D"] for x in r3], "R3", C1, None),
              ([x["delta_D"] for x in r32], "R3 + R2", "white", "////"))
    w = 0.19
    for k, (vals, lab, col, hatch) in enumerate(series):
        pos = [x + (k - 1.5) * (w + 0.02) for x in xs]
        a.bar(pos, vals, width=w, color=col, hatch=hatch, edgecolor=C1 if hatch else col, linewidth=0.8,
              label=f"{lab} ({sum(vals)})", zorder=3)
        _bar_labels(a, pos, vals, dy=0.3, fs=6)
    a.set(ylabel="incremental honest denials", xticks=list(xs), xticklabels=ticks, ylim=(0, 29),
          xlabel="test block (seed)")
    a.set_title("(a) T1-B: honest denials", loc="left", fontsize=8.5)
    a.legend(loc="upper left", fontsize=6.8, ncol=4, handlelength=1.1, columnspacing=0.6, handletextpad=0.4,
             frameon=False)
    nl = o["A_normal_load_controls"]["R3|CTRL"]["blocks"]
    peers, tgt = [x.get("honest_reservation", 0) for x in nl], [x.get("target_reservation", 0) for x in nl]
    b.bar(xs, peers, width=0.55, color=INK2, label=f"peers ({sum(peers)}/186)", zorder=3)
    b.bar(xs, tgt, width=0.55, bottom=peers, color="white", hatch="////", edgecolor=INK2, linewidth=0.8,
          label=f"gw2 ({sum(tgt)}/94)", zorder=3)
    _bar_labels(b, xs, [p + t for p, t in zip(peers, tgt)], dy=0.3, fs=6)
    b.set(ylabel="requests refused by R3", xlabel="test block (seed)", xticks=list(xs), xticklabels=ticks,
          ylim=(0, 29))
    b.set_title("(b) no attack: R3 cost", loc="left", fontsize=8.5)
    b.legend(loc="upper left", fontsize=6.8, handlelength=1.1, labelspacing=0.3, frameon=False)
    bl = o["C_fallback_t2a_target_net_disruptive"]["R0"]["blocks"]
    fseries = (("net_disruptive_logged", "logged", INK2, None, INK2),
               ("net_disruptive_with_fallback", "fallback", C1, None, C1),
               ("alerts_added", "alerts", "white", "////", INK2))
    w = 0.26
    for k, (key, lab, col, hatch, edge) in enumerate(fseries):
        vals = [x[key] for x in bl]
        pos = [x + (k - 1) * (w + 0.02) for x in xs]
        c.bar(pos, vals, width=w, color=col, hatch=hatch, edgecolor=edge, linewidth=0.8,
              label=f"{lab} ({sum(vals)})", zorder=3)
        _bar_labels(c, pos, vals, dy=0.5, fs=6)
    c.axhline(0, color=INK2, lw=0.8)
    c.set(ylabel="gw2 disruptive increase", xlabel="test block (seed)", xticks=list(xs), xticklabels=ticks,
          ylim=(-6, 46))
    c.set_title("(c) T2-A: alert fallback, gw2", loc="left", fontsize=8.5)
    c.legend(loc="upper right", fontsize=6.8, handlelength=1.1, labelspacing=0.3, frameon=False)
    for ax in (a, b, c):
        ax.tick_params(axis="x", labelsize=7.5)
    fig.tight_layout(w_pad=0.5)
    _save_with_pdf(fig, "exp_replay")


def main() -> int:
    if "--only-exploratory" in sys.argv:
        fig_exp_reservation()
        fig_exp_fallback()
        fig_exp_replay()
        return 0
    if "--only-paper-v6" in sys.argv:
        fig_e2_budget_block()
        fig_exp_replay()
        return 0
    import pandas as pd
    import yaml
    e1 = json.loads((TEST / "e1_rq1.json").read_text())
    mapping = {e["dataset_label"]: e["simulated_correct_action"] for e in
               yaml.safe_load((ROOT / "configs/label_to_action.yaml").read_text(encoding="utf-8"))["entries"]}
    labels = pd.read_parquet(ROOT / "data/processed/incidents/test_labels.parquet").set_index("incident_id")["true_label"].to_dict()
    agg = json.loads((TEST / "matrix/aggregate.json").read_text())["cells"]
    fig_e1(e1)
    fig_e1_by_target(mapping, labels)
    fig_e1_audit(e1)
    fig_e2_budget()
    fig_e2_budget_block()
    fig_e2_by_gateway()
    fig_e4(agg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
