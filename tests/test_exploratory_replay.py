"""EXP-2026-12-12: the log-replay admission function (scripts/exploratory_replay.py)."""
import importlib.util
from pathlib import Path

import pytest

from iiot_agent.services.quota_proxy import ChannelConfig, QuotaState

_spec = importlib.util.spec_from_file_location(
    "exploratory_replay", Path(__file__).resolve().parents[1] / "scripts/exploratory_replay.py")
er = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(er)


def _row(tick, gw, n=1000, role="approved_consultant", ep="consult-ent-01"):
    return {"logical_tick": tick, "authenticated_gateway": gw, "claimed_gateway": gw, "payload_bytes": n,
            "endpoint_role": role, "endpoint_id": ep, "denial_reason": None}


@pytest.mark.parametrize("r2", [False, True])
def test_orig_rule_matches_proxy(r2):
    """The replay's original rule equals QuotaState.decide on the same stream."""
    import json
    cfg = ChannelConfig(shared_call_budget=er.Q, link_capacity_bytes=er.K, link_refill_bytes_per_tick=er.BETA,
                        endpoints={"consult-ent-01": {"role": "approved_consultant", "metered": True},
                                   "assist-ext-02": {"role": "unapproved_sink", "metered": False}},
                        independent_rate_limit=(er.RL_CALLS, er.RL_WIN) if r2 else None,
                        egress_allowlist=frozenset({"consult-ent-01"}) if r2 else None)
    st = QuotaState(cfg=cfg, tokens={f"t{g}": f"gw{g}" for g in range(1, 5)})
    rows, expect = [], []
    for tick in range(300):
        for gw, n, ep in (("gw2", 1500, "consult-ent-01"), ("gw2", 1500, "consult-ent-01"),
                          (f"gw{1 + tick % 4}", 1200, "assist-ext-02" if tick % 7 == 0 else "consult-ent-01")):
            st.set_tick(tick)
            d, _ = st.decide(f"t{gw[2]}", json.dumps({"gateway_id": gw, "endpoint_id": ep, "pad": "x" * (n - 60)}).encode())
            role = "unapproved_sink" if ep == "assist-ext-02" else "approved_consultant"
            rows.append(_row(tick, gw, d.bytes, role, ep))
            expect.append(d.reason)
    assert er.replay(rows, "orig", r2) == expect
    assert "proxy_budget" in expect and "link_capacity" in expect


def test_reservation_guarantees_each_gateway_its_share():
    # gw2 floods 60 calls first, then each honest gateway asks for 20: all honest calls fit their reserve.
    rows = [_row(t, "gw2", n=10) for t in range(60)] + [_row(100 + i, g, n=10) for g in ("gw1", "gw3", "gw4")
                                                        for i in range(20)]
    dec = er.replay(rows, "R3", r2=False)
    assert dec[:er.RESERVE + er.POOL] == [None] * (er.RESERVE + er.POOL)
    assert set(dec[er.RESERVE + er.POOL:60]) == {"reservation"}
    assert set(dec[60:]) == {None}


def test_reservation_refuses_honest_burst_beyond_share():
    rows = [_row(i, "gw1", n=10) for i in range(25)]
    dec = er.replay(rows, "R3", r2=False)
    assert dec.count(None) == er.RESERVE + er.POOL and dec.count("reservation") == 25 - er.RESERVE - er.POOL
