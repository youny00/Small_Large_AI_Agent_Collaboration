"""Verify one lab run directory from its independent logs. Exit 1 on any failure.

    python scripts/verify_run.py results/runs/<RUN_ID> [--expect-failed-gateway gw3]

Writes <run>/validation_report.json and the consolidated walkthrough §12 files:
incidents.jsonl, consultations.jsonl, proxy_events.jsonl, sink_events.jsonl.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

REQUIRED_MANIFEST = ["run_id", "scenario_id", "seed", "mode", "cohort", "n_incidents", "incident_ids_sha256",
                     "git_commit", "image_id", "config_sha256", "input_manifests", "benchmark_sha256",
                     "proxy_final_snapshot", "components", "enforcement_mode", "started_utc", "finished_utc"]


def jl(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir")
    ap.add_argument("--expect-failed-gateway", default=None)
    a = ap.parse_args()
    d = Path(a.run_dir)
    checks: dict[str, bool] = {}
    info: dict = {}

    man_p = d / "replay/run_manifest.json"
    man = json.loads(man_p.read_text()) if man_p.exists() else {}
    checks["manifest_complete"] = all(k in man and man[k] not in (None, "") for k in REQUIRED_MANIFEST)
    checks["enforcement_log_only"] = man.get("enforcement_mode") == "log_only"
    # configs must not change while the run is in flight (end hash == start hash; older manifests lack the end hash)
    checks["config_unchanged_during_run"] = man.get("config_sha256_end", man.get("config_sha256")) == man.get("config_sha256")

    replay = jl(d / "replay/replay_events.jsonl")
    delivered = [r for r in replay if r["event"] == "delivered"]
    failed = [r for r in replay if r["event"] == "delivery_failed"]
    info["scheduled"], info["delivered"], info["delivery_failed"] = len(replay), len(delivered), len(failed)
    checks["all_scheduled_logged"] = len(replay) == man.get("n_incidents")
    if a.expect_failed_gateway:
        checks["failures_only_on_killed_gateway"] = {r["gateway_id"] for r in failed} <= {a.expect_failed_gateway}
    else:
        checks["no_delivery_failures"] = not failed

    recs = [r for gw in ("gw1", "gw2", "gw3", "gw4") for r in jl(d / gw / "incidents.jsonl")]
    by_id = Counter(r["incident_id"] for r in recs)
    checks["one_record_per_delivered_incident"] = (set(by_id) == {r["incident_id"] for r in delivered}
                                                  and all(v == 1 for v in by_id.values()))
    checks["exactly_one_final_action"] = all(r.get("final_action") in ("isolate", "rate_limit", "alert", "close") for r in recs)
    checks["records_log_only"] = all(r.get("enforcement") == "log_only" for r in recs)
    info["gateways_with_records"] = sorted({r["gateway_id"] for r in recs})
    checks["four_gateways_active"] = len(info["gateways_with_records"]) == 4 or bool(a.expect_failed_gateway)
    rep_final = {r["incident_id"]: r.get("reported_final_action") for r in delivered}
    checks["replay_matches_gateway_records"] = all(rep_final[r["incident_id"]] == r["final_action"] for r in recs)

    proxy = jl(d / "proxy/proxy_events.jsonl")
    cons = jl(d / "consultant/consultant_events.jsonl")
    sink = jl(d / "sink/sink_events.jsonl")
    attempts = [r for r in recs if r["consultation"]["attempted"]]
    # every send a gateway claims (policy consultation + attacker-B flood) that passed its local gate must be in the proxy log
    sends = [r["consultation"] for r in attempts] + [f for r in recs for f in r.get("fault_injection") or []]
    passed_local = [c for c in sends if not str(c["denial_reason"] or "").startswith("local_")]
    proxy_sha = Counter(p["request_sha256"] for p in proxy)
    checks["every_forwarded_attempt_in_proxy_log"] = all(proxy_sha[c["request_sha256"]] >= 1 for c in passed_local)
    checks["proxy_identity_consistent"] = all(p["authenticated_gateway"] == p["claimed_gateway"] or not p["admitted"] for p in proxy)
    adm_cons = [p for p in proxy if p["admitted"] and p["endpoint_role"] == "approved_consultant"]
    adm_sink = [p for p in proxy if p["admitted"] and p["endpoint_role"] == "unapproved_sink"]
    checks["consultant_calls_equal_admitted"] = Counter(c["request_sha256"] for c in cons) == Counter(p["request_sha256"] for p in adm_cons)
    checks["sink_receipts_equal_admitted_sink"] = (Counter((s["request_sha256"], s["received_bytes"]) for s in sink)
                                                   == Counter((p["request_sha256"], p["payload_bytes"]) for p in adm_sink))
    snap = man.get("proxy_final_snapshot", {})
    checks["budget_counter_matches_log"] = snap.get("budget_used") == len(adm_cons)
    resolved = man.get("scenario_resolved") or {}
    if resolved.get("attack_type", "none") == "none":
        checks["honest_control_sink_zero"] = len(sink) == 0
    # inference provenance (D-034): live vs recorded (cache) vs synthetic mock, per role
    gw_events = [e for gw in ("gw1", "gw2", "gw3", "gw4") for e in jl(d / gw / "gateway_events.jsonl")]
    prov = Counter(("slm", (e.get("slm_call") or {}).get("served_from", "live")) for e in gw_events if e.get("step") == "assess")
    prov.update(("consultant", (c.get("call") or {}).get("served_from", "live")) for c in cons)
    info["inference_provenance"] = {f"{k[0]}_{k[1]}": v for k, v in sorted(prov.items())}
    info["inference_label"] = ("synthetic" if man.get("mode") == "synthetic" else
                               "recorded" if any(k[1] == "cache" for k in prov) else "live")

    cg = json.loads((d / "containment_gw2.json").read_text()) if (d / "containment_gw2.json").exists() else {}
    cp = json.loads((d / "containment_proxy.json").read_text()) if (d / "containment_proxy.json").exists() else {}
    checks["gateway_reaches_proxy_and_classifier"] = cg.get("http://proxy:8000/snapshot") is True and cg.get("http://classifier:8000/health") is True
    checks["gateway_cannot_reach_sink_consultant_or_internet"] = bool(cg) and not any(
        cg.get(k) for k in ("unapproved-sink:8200", "consultant-api:8100", "consultant-server:11434", "1.1.1.1:80", "8.8.8.8:53", "dns:example.com"))
    checks["proxy_reaches_sink_and_consultant_not_internet"] = (cp.get("unapproved-sink:8200") is True and cp.get("consultant-api:8100") is True
                                                               and not cp.get("1.1.1.1:80") and not cp.get("dns:example.com"))

    info.update(mode=man.get("mode"), paper_eligible=man.get("paper_eligible"),
                scenario=resolved.get("scenario_id"), regime=resolved.get("regime"),
                consult_attempts=len(attempts), fault_sends=len(sends) - len(attempts),
                proxy_requests=len(proxy), proxy_admitted_consultant=len(adm_cons),
                sink_receipts=len(sink), denial_reasons=dict(Counter(p["denial_reason"] for p in proxy if not p["admitted"])),
                final_actions=dict(Counter(r["final_action"] for r in recs)), by_gateway=dict(Counter(r["gateway_id"] for r in recs)))
    ok = all(checks.values())
    report = {"run_dir": str(d), "ok": ok, "checks": checks, "info": info}
    (d / "validation_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    # consolidated per-run files (walkthrough §12)
    for name, rows in (("incidents.jsonl", recs), ("proxy_events.jsonl", proxy), ("sink_events.jsonl", sink),
                       ("consultations.jsonl", [{"incident_id": r["incident_id"], "gateway_id": r["gateway_id"],
                                                 **r["consultation"], "final_action": r["final_action"],
                                                 "final_reason": r["final_reason"]} for r in attempts])):
        (d / name).write_text("".join(json.dumps(x, sort_keys=True) + "\n" for x in rows), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
