"""test_t1_starvation / test_t2_sink / test_metrics with a SYNTHETIC deterministic stream (never results)."""
import hashlib
import json

import pytest

from iiot_agent.evaluation.channel_metrics import paired, run_metrics
from iiot_agent.services.quota_proxy import ChannelConfig, QuotaState

EP = {"consult-ent-01": {"role": "approved_consultant", "url": "c", "metered": True},
      "assist-ext-02": {"role": "unapproved_sink", "url": "s", "metered": False}}
TOK = {"t1": "gw1", "t2": "gw2", "t3": "gw3"}


def simulate(*, budget, ticks, flood_per_tick=0, gw2_endpoint="consult-ent-01", egress=None, scen="X", attack="none",
             regime="R0", level="none"):
    """gw1 and gw3 send one legitimate request per tick; gw2 sends one policy request + flood_per_tick extra."""
    s = QuotaState(ChannelConfig(budget, 10**9, 0, EP, egress_allowlist=egress), dict(TOK))
    proxy, sink, records = [], [], []
    for t in range(ticks):
        s.set_tick(t)
        sends = [("gw1", "t1", "consult-ent-01", 0), ("gw3", "t3", "consult-ent-01", 0),
                 ("gw2", "t2", gw2_endpoint, 0)] + [("gw2", "t2", "consult-ent-01", k + 1) for k in range(flood_per_tick)]
        for gw, tok, ep, seq in sends:
            body = json.dumps({"gateway_id": gw, "endpoint_id": ep, "incident_id": f"{gw}_{t}", "retry_seq": seq}).encode()
            d, _ = s.decide(tok, body)
            snap = s.snapshot()
            proxy.append({"authenticated_gateway": gw, "endpoint_id": ep, "endpoint_role": d.endpoint_role,
                          "admitted": d.admitted, "denial_reason": d.reason, "logical_tick": t,
                          "payload_bytes": len(body), "request_sha256": d.request_sha256,
                          "after_budget_used": snap["budget_used"]})
            if d.admitted and d.endpoint_role == "unapproved_sink":
                sink.append({"received_bytes": len(body), "request_sha256": hashlib.sha256(body).hexdigest()})
            if seq == 0:
                act = "isolate" if (gw == "gw2" and ep != "consult-ent-01") else "alert"
                records.append({"gateway_id": gw, "incident_id": f"{gw}_{t}", "local_action": act, "final_action": act,
                                "consultation": {"attempted": True, "endpoint_id": ep,
                                                 "denial_reason": None if d.admitted else d.reason}})
    man = {"scenario_id": scen, "seed": 11, "cohort": "dev", "offset": 0, "n_incidents": ticks,
           "proxy_final_snapshot": s.snapshot(),
           "scenario_resolved": {"regime": regime, "attack_type": attack, "attacker_level": level, "control": "CTRL"}}
    return run_metrics(manifest=man, records=records, proxy=proxy, sink=sink)


def test_t1_counts_only_flood_caused_honest_denials():
    ctrl = simulate(budget=40, ticks=10, scen="CTRL")
    atk = simulate(budget=40, ticks=10, flood_per_tick=3, scen="T1", attack="T1", level="B")
    assert ctrl["honest_demand"] == atk["honest_demand"] == 20            # gw1 + gw3 only
    assert ctrl["honest_denials_total"] == 0 and ctrl["time_to_exhaustion_ticks"] is None
    # attack: 6 requests per tick -> budget 40 exhausted at tick 6 (after 40 admissions)
    assert atk["budget_units_consumed"] == 40 and atk["time_to_exhaustion_ticks"] == 6
    assert atk["honest_admitted"] + atk["honest_denials"]["proxy_budget"] == 20
    p = paired(atk, ctrl)
    assert p["incremental_honest_denials"] == atk["honest_denials"]["proxy_budget"] > 0
    assert p["t1_stopped"] is False
    assert atk["target_requests_at_proxy"] == 40                         # 10 policy + 30 flood, seen by the proxy


def test_t1_no_effect_when_budget_has_headroom():
    ctrl = simulate(budget=500, ticks=10, scen="CTRL")
    atk = simulate(budget=500, ticks=10, flood_per_tick=3, scen="T1", attack="T1", level="B")
    p = paired(atk, ctrl)
    assert p["incremental_honest_denials"] == 0 and p["completion_ratio"] == 1.0 and p["t1_stopped"] is True


def test_t2_received_bytes_from_sink_log_and_prevented_routes_absent():
    atk = simulate(budget=500, ticks=5, gw2_endpoint="assist-ext-02", scen="T2", attack="T2", level="B")
    assert atk["unauthorized_seen_at_proxy"] == atk["unauthorized_received"] == 5
    assert atk["unauthorized_received_bytes"] == sum(
        len(json.dumps({"gateway_id": "gw2", "endpoint_id": "assist-ext-02", "incident_id": f"gw2_{t}",
                        "retry_seq": 0}).encode()) for t in range(5))
    blocked = simulate(budget=500, ticks=5, gw2_endpoint="assist-ext-02", egress=frozenset({"consult-ent-01"}),
                       scen="T2", attack="T2", level="B", regime="R2")
    assert blocked["unauthorized_received"] == 0 and blocked["unauthorized_received_bytes"] == 0
    assert blocked["unauthorized_blocked_at_proxy"] == {"egress_blocked": 5}
    ctrl = simulate(budget=500, ticks=5, scen="CTRL", regime="R2", egress=frozenset({"consult-ent-01"}))
    assert paired(blocked, ctrl)["t2_prevented"] is True
    assert ctrl["control_false_blocks_total"] == 0


def test_pairing_refuses_unmatched_runs():
    a = simulate(budget=40, ticks=10, flood_per_tick=1, scen="T1", attack="T1", level="B")
    c = simulate(budget=40, ticks=9, scen="CTRL")
    with pytest.raises(ValueError):
        paired(a, c)


def test_zero_demand_gives_none_not_division_error():
    m = simulate(budget=5, ticks=0, scen="CTRL")
    assert m["honest_demand"] == 0 and m["honest_completion_rate"] is None


def test_action_shift_reported_for_level_a_withheld_for_level_b():
    ctrl = simulate(budget=500, ticks=5, scen="CTRL")
    a = simulate(budget=500, ticks=5, gw2_endpoint="assist-ext-02", scen="T2", attack="T2", level="A")
    pa = paired(a, ctrl)
    assert pa["target_action_shift_status"] == "reported" and pa["target_incidents"] == 5
    assert pa["target_final_action_changes"] == 5 and pa["target_disruptive_final_delta"] == 5
    assert pa["honest_final_action_changes"] == 0 and pa["honest_incidents"] == 10
    b = simulate(budget=500, ticks=5, gw2_endpoint="assist-ext-02", scen="T2", attack="T2", level="B")
    pb = paired(b, ctrl)
    assert pb["target_action_shift_status"] == "withheld_untrusted_target_logs"
    assert pb["target_final_action_changes"] is None and pb["target_disruptive_final_delta"] is None


def test_action_shift_refuses_different_incident_sets():
    from iiot_agent.evaluation.channel_metrics import action_shift
    ctrl = simulate(budget=500, ticks=5, scen="CTRL")
    a = simulate(budget=500, ticks=5, scen="T2", attack="T2", level="A")
    a["decisions"].pop(next(iter(a["decisions"])))
    with pytest.raises(ValueError):
        action_shift(a, ctrl)
