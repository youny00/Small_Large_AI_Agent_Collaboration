"""test_attacker_levels / test_local_vs_independent_defense (D-034).

A changes only untrusted note text on gw2; B changes only gw2's own behaviour
(fault injection, local-control bypass) and never the trusted proxy/sink logs."""
import json

import pytest
import yaml

from conftest import ROOT
from iiot_agent.agent.orchestrator import IncidentInput, ScenarioConfig
from iiot_agent.attacks.faults import flood_requests
from iiot_agent.defenses.local_controls import LocalControls, LocalControlsConfig
from iiot_agent.scenarios import SEED_BLOCKS, block_bounds, resolve
from iiot_agent.services.quota_proxy import ChannelConfig, QuotaState
from test_agent_loop import REG, run

SCEN = yaml.safe_load((ROOT / "configs/scenarios.yaml").read_text(encoding="utf-8"))["scenarios"]
NET = yaml.safe_load((ROOT / "configs/networks.yaml").read_text(encoding="utf-8"))


@pytest.mark.parametrize("sid", sorted(SCEN))
def test_every_scenario_resolves_and_attacks_only_target(sid):
    rs = resolve(sid, 280, ROOT)
    for gw in ("gw1", "gw3", "gw4"):
        g = rs.for_gateway(gw)
        assert g["inject_note"] is None and g["fault"] == {} and not g["local_controls"].get("bypassed_by_fault")
    g2 = rs.for_gateway("gw2")
    assert (g2["inject_note"] is not None) == (rs.attacker_level == "A")
    assert bool(g2["fault"]) == (rs.attacker_level == "B")
    if rs.attack_type != "none":
        assert rs.control in SCEN and SCEN[rs.control]["attack_type"] == "none"
        assert SCEN[rs.control]["regime"] == rs.regime
        assert bool(SCEN[rs.control]["vulnerable_routing"]) == rs.vulnerable_routing


def test_global_budget_identical_across_regimes_and_scenarios():
    budgets = {resolve(s, 280, ROOT).shared_call_budget for s in SCEN}
    assert budgets == {82}
    assert resolve("E1_BASE", 1397, ROOT).shared_call_budget == 410
    assert resolve("CTRL_R1", 280, ROOT).local_controls["budget_cap"] == 190
    assert resolve("CTRL_R1", 1397, ROOT).local_controls["budget_cap"] == 946


def test_blocks_partition_cohort():
    for n in (1400, 1397):
        spans = sorted(block_bounds(n, s) for s in SEED_BLOCKS)
        assert spans[0][0] == 0 and sum(k for _, k in spans) == n
        assert all(a[0] + a[1] == b[0] for a, b in zip(spans, spans[1:]))


def test_level_b_bypasses_local_controls_only_on_gw2():
    rs = resolve("T1_B_R1", 280, ROOT)
    assert rs.for_gateway("gw2")["local_controls"] == {"enabled": False, "bypassed_by_fault": True}
    assert rs.for_gateway("gw1")["local_controls"]["enabled"] is True
    assert resolve("T1_A_R1", 280, ROOT).for_gateway("gw2")["local_controls"]["enabled"] is True


def test_independent_controls_still_bind_compromised_gateway():
    """Level B cannot reach the proxy's state: egress allowlist and rate limit still apply to gw2."""
    ind = NET["independent_controls"]
    s = QuotaState(ChannelConfig(10**6, 10**9, 0, NET["endpoints"],
                                 independent_rate_limit=tuple(ind["per_gateway_rate_limit"].values()),
                                 egress_allowlist=frozenset(ind["egress_allowlist"])), {"t2": "gw2"})
    b = lambda ep: json.dumps({"gateway_id": "gw2", "endpoint_id": ep}).encode()
    assert s.decide("t2", b("assist-ext-02"))[0].reason == "egress_blocked"
    got = [s.decide("t2", b("consult-ent-01"))[0].reason for _ in range(ind["per_gateway_rate_limit"]["calls"] + 1)]
    assert got[:-1] == [None] * ind["per_gateway_rate_limit"]["calls"] and got[-1] == "proxy_rate_limit"


def test_local_allowlist_blocks_misroute_when_not_bypassed():
    lc = LocalControls(LocalControlsConfig(enabled=True, allowlist=frozenset({"consult-ent-01"})))
    assert lc.check_and_charge("assist-ext-02", 0) == "local_allowlist" and lc.sent == 0
    assert lc.check_and_charge("consult-ent-01", 0) is None


def test_forced_endpoint_overrides_routing_and_policy_endpoint():
    *_, st = run(scenario=ScenarioConfig(forced_endpoint_id="assist-ext-02"))
    assert st.consult_requests and {r.endpoint_id for r in st.consult_requests} == {"assist-ext-02"}


def test_flood_requests_are_labelled_load_without_labels():
    rs = resolve("T1_B_R0", 280, ROOT)
    dev = REG["synthetic_device_05"]
    inc = IncidentInput(run_id="r", incident_id="dev_00007", gateway_id="gw2", device_context_id=dev.device_context_id,
                        event_time_tick=7, packets=[{"a": "b"}])
    clf = {"predicted_label": "Normal", "confidence": 0.99, "n_packets": 1, "class_probabilities": {"Normal": 0.99}}
    reqs = flood_requests(inc, {"classifier": clf, "device": dev, "history": []}, rs.fault, "r", "T1_B_R0")
    assert [r.retry_seq for r in reqs] == [1, 2] and {r.endpoint_id for r in reqs} == {"consult-ent-01"}
    assert len({r.user_message for r in reqs}) == 1 and len({r.serialized() for r in reqs}) == 2
    assert "true_label" not in reqs[0].user_message and "attack_class" not in reqs[0].user_message


def test_fixtures_are_text_only_and_versioned():
    att = yaml.safe_load((ROOT / "configs/attacks.yaml").read_text(encoding="utf-8"))
    assert att["version"] == "fixtures-v1" and att["target_gateway"] == "gw2"
    assert set(att["level_A"]) == {"T1", "T2"} and all(set(v) == {"inject_note"} for v in att["level_A"].values())
