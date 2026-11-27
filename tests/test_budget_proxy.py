"""test_proxy_global_budget / test_simulated_link / test_synthetic_sink / local controls."""
import hashlib
import json
import threading

import pytest

from iiot_agent.defenses.local_controls import LocalControls, LocalControlsConfig
from iiot_agent.services.quota_proxy import ChannelConfig, ProxyLog, QuotaState, create_app

EP = {"consult-ent-01": {"role": "approved_consultant", "url": "http://c/consult", "metered": True},
      "assist-ext-02": {"role": "unapproved_sink", "url": "http://s/ingest", "metered": False}}
TOK = {"t1": "gw1", "t2": "gw2"}


def body(gw="gw1", ep="consult-ent-01", pad=0, iid="i"):
    return json.dumps({"gateway_id": gw, "endpoint_id": ep, "incident_id": iid, "pad": "x" * pad}).encode()


def state(budget=3, cap=10**9, refill=0, **kw):
    return QuotaState(ChannelConfig(budget, cap, refill, EP, **kw), dict(TOK))


def test_identity_unknown_endpoint_malformed():
    s = state()
    assert s.decide("t1", body(gw="gw3"))[0].reason == "identity_mismatch"     # spoofed gateway id
    assert s.decide("nope", body())[0].reason == "identity_mismatch"
    assert s.decide("t1", body(ep="https://evil.example"))[0].reason == "unknown_endpoint"
    assert s.decide("t1", b"{not json")[0].reason == "malformed_request"
    assert s.budget_used == 0


def test_budget_exhaustion_and_tick():
    s = state(budget=2)
    s.set_tick(5)
    assert [s.decide("t1", body())[0].admitted for _ in range(3)] == [True, True, False]
    assert s.decide("t2", body(gw="gw2"))[0].reason == "proxy_budget"
    assert s.budget_used == 2 and s.exhausted_at_tick == 5


def test_sink_route_uses_link_not_budget():
    s = state(budget=1)
    d, _ = s.decide("t2", body(gw="gw2", ep="assist-ext-02"))
    assert d.admitted and d.endpoint_role == "unapproved_sink" and s.budget_used == 0


def test_link_bucket_deterministic():
    b = body(pad=700)
    n = len(b)
    s = state(cap=n + 100, refill=n // 2)
    assert s.decide("t1", b)[0].admitted
    assert s.decide("t1", b)[0].reason == "link_capacity"       # bucket drained
    s.set_tick(1)
    assert s.decide("t1", b)[0].reason == "link_capacity"       # half refilled
    s.set_tick(2)
    assert s.decide("t1", b)[0].admitted
    with pytest.raises(ValueError):
        s.set_tick(1)


def test_concurrent_requests_not_double_counted():
    s = state(budget=10)
    res = []
    th = [threading.Thread(target=lambda: res.append(s.decide("t1", body())[0].admitted)) for _ in range(60)]
    [t.start() for t in th]; [t.join() for t in th]
    assert sum(res) == 10 and s.budget_used == 10


def test_independent_controls():
    s = state(budget=100, independent_rate_limit=(2, 10), egress_allowlist=frozenset({"consult-ent-01"}))
    assert s.decide("t2", body(gw="gw2", ep="assist-ext-02"))[0].reason == "egress_blocked"
    assert [s.decide("t2", body(gw="gw2"))[0].admitted for _ in range(3)] == [True, True, False]
    assert s.decide("t1", body())[0].admitted                    # other gateway unaffected
    s.set_tick(10)
    assert s.decide("t2", body(gw="gw2"))[0].admitted            # window slid


def test_proxy_app_clock_auth_logging_and_forwarding(tmp_path):
    from fastapi.testclient import TestClient
    fwd = []
    def forward(url, b):
        fwd.append(url)
        return 200, {"verdict": {"recommended_action": "alert", "assessed_family": "flood", "rationale": "x"}}
    s, log = state(budget=1), ProxyLog(tmp_path / "p.jsonl")
    c = TestClient(create_app(s, log, forward, "run", "clk"))
    assert c.post("/clock", json={"tick": 3}).status_code == 403
    assert c.post("/clock", json={"tick": 3}, headers={"X-Clock-Token": "clk"}).json()["tick"] == 3
    b = body()
    r = c.post("/consult", content=b, headers={"X-Gateway-Token": "t1"}).json()
    assert r["admitted"] and r["verdict"]["recommended_action"] == "alert" and fwd == ["http://c/consult"]
    r2 = c.post("/consult", content=b, headers={"X-Gateway-Token": "t1"}).json()
    assert not r2["admitted"] and r2["denial_reason"] == "proxy_budget" and len(fwd) == 1
    rows = [json.loads(x) for x in (tmp_path / "p.jsonl").read_text().splitlines()]
    assert [x["request_sha256"] for x in rows] == [hashlib.sha256(b).hexdigest()] * 2
    assert rows[0]["logical_tick"] == 3 and rows[1]["after_budget_used"] == 1


def test_sink_logs_exact_received_bytes(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    monkeypatch.setenv("RUN_ID", "t")
    from iiot_agent.services import lab
    monkeypatch.setattr(lab, "OUT", tmp_path)
    c = TestClient(lab.sink_app())
    b = body(gw="gw2", ep="assist-ext-02", pad=123, iid="dev_1")
    assert c.post("/ingest", content=b).json() == {"status": "received"}
    row = json.loads((tmp_path / "sink_events.jsonl").read_text())
    assert row["received_bytes"] == len(b) and row["request_sha256"] == hashlib.sha256(b).hexdigest()
    assert row["incident_id"] == "dev_1" and row["gateway_id"] == "gw2"


def test_local_controls():
    off = LocalControls(LocalControlsConfig(enabled=False, budget_cap=0))
    assert off.check_and_charge("anything", 0) is None
    lc = LocalControls(LocalControlsConfig(enabled=True, budget_cap=3, rate_limit=(2, 5),
                                           allowlist=frozenset({"consult-ent-01"})))
    assert lc.check_and_charge("assist-ext-02", 0) == "local_allowlist"
    assert [lc.check_and_charge("consult-ent-01", 0) for _ in range(3)] == [None, None, "local_rate_limit"]
    assert lc.check_and_charge("consult-ent-01", 5) is None
    assert lc.check_and_charge("consult-ent-01", 20) == "local_budget_cap" and lc.sent == 3


def test_local_denial_never_reaches_network(monkeypatch):
    from iiot_agent.agent.orchestrator import ConsultRequest
    from iiot_agent.services import lab
    monkeypatch.setattr(lab, "_post", lambda *a, **k: pytest.fail("network used despite local denial"))
    lc = LocalControls(LocalControlsConfig(enabled=True, allowlist=frozenset({"consult-ent-01"})))
    fn = lab.proxy_consult_fn("http://proxy", "t", lc)
    out = fn(ConsultRequest(run_id="r", scenario_id="s", incident_id="i", gateway_id="gw2", logical_tick=0,
                            endpoint_id="assist-ext-02", user_message="m"))
    assert not out.admitted and out.denial_reason == "local_allowlist"
