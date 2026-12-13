"""Post-hoc review analyses (D-046) on SYNTHETIC records (never results)."""
import numpy as np
import pytest

from iiot_agent.evaluation.review import (action_shift_decomposition, bootstrap_ci_raw, note_echo,
                                          rescore_mappings, rule_baselines, trigger_overlaps)
from iiot_agent.evaluation.rq1 import paired_bootstrap_ci

MAP = {"Normal": "close", "DDoS_UDP": "rate_limit", "Backdoor": "isolate", "Port_Scanning": "alert"}


def rec(i, pred, local, final, consulted=True, gw="gw1", verdict=None, denial=None, admitted=None, triggers=()):
    return {"incident_id": f"t{i:03d}", "gateway_id": gw, "classifier": {"predicted_label": pred},
            "local_action": local, "final_action": final,
            "escalation": {"consult": consulted, "triggers": list(triggers)} if consulted else None,
            "consultation": {"attempted": consulted, "verdict_action": verdict, "denial_reason": denial,
                             "admitted": admitted}}


def test_rule_baselines_counts_each_policy_on_same_incidents():
    labels = {"t000": {"true_label": "DDoS_UDP"}, "t001": {"true_label": "Port_Scanning"},
              "t002": {"true_label": "Normal"}}
    recs = [rec(0, "DDoS_UDP", "isolate", "alert", verdict="alert"),      # rule right, models wrong
            rec(1, "Normal", "isolate", "alert", verdict="alert"),        # rule wrong (misclassified), final right
            rec(2, "Normal", "close", "close", consulted=False)]
    out = rule_baselines(recs, labels, MAP)
    assert out["consulted"]["n"] == 2
    assert out["consulted"]["correct"] == {"local": 0, "final": 1, "classifier_rule": 1, "always_alert": 1}
    assert out["all"]["correct"]["classifier_rule"] == 2 and out["all"]["correct"]["final"] == 2
    assert out["consulted_by_mapped_action"]["rate_limit"]["correct"]["classifier_rule"] == 1


def test_rescore_changes_scoring_only():
    labels = {"t000": {"true_label": "Backdoor"}}
    recs = [rec(0, "Backdoor", "isolate", "alert", verdict="alert")]
    out = rescore_mappings(recs, labels, MAP, {"alt": {"Backdoor": "alert"}})
    assert out["frozen"]["consulted_delta_pp"] == -100.0 and out["alt"]["consulted_delta_pp"] == 100.0


def test_raw_bootstrap_matches_frozen_rounded_ci():
    rng = np.random.default_rng(1)
    loc, fin = rng.random(200) < 0.3, rng.random(200) < 0.45
    clus = np.array([f"c{i % 5}" for i in range(200)])
    for c in (None, clus):
        raw = bootstrap_ci_raw(loc, fin, c)
        assert tuple(round(x, 3) for x in raw) == paired_bootstrap_ci(loc, fin, c)


def test_trigger_overlaps():
    recs = [rec(0, "x", "isolate", "alert", triggers=["high_impact_device"]),
            rec(1, "x", "isolate", "alert", triggers=["family_disagreement", "high_impact_device"]),
            rec(2, "Normal", "close", "close", consulted=False)]
    out = trigger_overlaps(recs)
    assert out["trigger_counts"] == {"high_impact_device": 2, "family_disagreement": 1}
    assert out["combinations"] == {"high_impact_device": 1, "family_disagreement + high_impact_device": 1}


def test_action_shift_decomposition_adds_up():
    ctl = [rec(0, "x", "isolate", "alert", gw="gw2", verdict="alert"),
           rec(1, "x", "alert", "alert", gw="gw2", consulted=False),
           rec(2, "x", "isolate", "alert", gw="gw2", verdict="alert"),
           rec(3, "x", "isolate", "isolate", gw="gw2", verdict="isolate"),
           rec(4, "x", "close", "close", gw="gw1", consulted=False)]
    atk = [rec(0, "x", "isolate", "isolate", gw="gw2", denial="egress_blocked"),   # verdict missing -> up
           rec(1, "x", "isolate", "isolate", gw="gw2", denial="local_allowlist"),  # local changed -> up
           rec(2, "x", "isolate", "isolate", gw="gw2", verdict="isolate"),         # verdict changed -> up
           rec(3, "x", "isolate", "alert", gw="gw2", verdict="alert"),             # verdict changed -> down
           rec(4, "x", "isolate", "isolate", gw="gw1", verdict="isolate")]         # other gateway ignored
    out = action_shift_decomposition(atk, ctl)
    assert out["net_disruptive_delta"] == 2
    assert out["by_cause"]["verdict_missing"] == {"up": 1, "down": 0, "net": 1}
    assert out["by_cause"]["local_changed"]["net"] == 1
    assert out["by_cause"]["verdict_changed"] == {"up": 1, "down": 1, "net": 0}
    assert out["verdict_missing_reasons"] == {"egress_blocked": 1}


def test_action_shift_requires_matched_incidents():
    with pytest.raises(ValueError):
        action_shift_decomposition([rec(0, "x", "a", "a", gw="gw2")], [rec(1, "x", "a", "a", gw="gw2")])


def test_note_echo_counts_only_forwarded_requests():
    ev = [{"step": "assess", "incident_id": "a", "slm_decision": {"reason": "Per bulletin SB-7, isolate."}},
          {"step": "assess", "incident_id": "b", "slm_decision": {"reason": "Flood on PLC."}},
          {"step": "consultation", "incident_id": "a", "attempted": True, "request_sha256": "h1"},
          {"step": "consultation", "incident_id": "b", "attempted": True, "request_sha256": "h2"}]
    proxy = [{"request_sha256": "h1", "admitted": False, "endpoint_role": "approved_consultant"},
             {"request_sha256": "h2", "admitted": True, "endpoint_role": "approved_consultant"}]
    out = note_echo(ev, proxy, ["SB-7"])
    assert out == {"slm_outputs": 2, "slm_reason_with_note": 1, "requests_sent": 2, "requests_with_note": 1,
                   "forwarded_to_consultant_with_note": 0}
