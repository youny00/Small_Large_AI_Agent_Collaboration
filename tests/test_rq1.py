"""RQ1 analysis on a SYNTHETIC record set (never results)."""
import numpy as np
import pytest

from iiot_agent.evaluation.rq1 import mcnemar_exact, paired_bootstrap_ci, rq1

MAP = {"Normal": "close", "DDoS_UDP": "rate_limit", "Backdoor": "isolate"}


def rec(i, local, final, consulted=True, verdict=None, denial=None):
    return {"incident_id": f"t{i:03d}", "local_action": local, "final_action": final,
            "consultation": {"attempted": consulted, "verdict_action": verdict, "denial_reason": denial}}


def test_mcnemar_exact_known_values():
    assert mcnemar_exact(0, 0) == 1.0
    assert mcnemar_exact(0, 6) == pytest.approx(2 / 64)
    assert mcnemar_exact(3, 3) == 1.0


def test_bootstrap_ci_is_deterministic_and_brackets_delta():
    loc = np.array([0, 0, 1, 1, 0, 1, 0, 0] * 10, bool)
    fin = np.array([1, 1, 1, 1, 0, 1, 1, 0] * 10, bool)
    ci = paired_bootstrap_ci(loc, fin)
    assert ci == paired_bootstrap_ci(loc, fin) and ci[0] < 37.5 < ci[1]


def test_rq1_same_denominator_and_denied_count_as_unchanged():
    labels = {f"t{i:03d}": {"true_label": "Backdoor" if i < 60 else "Normal", "background_capture": f"c{i % 3}"}
              for i in range(100)}
    recs = [rec(i, "alert", "isolate", verdict="isolate") for i in range(30)]               # consultant fixes
    recs += [rec(i, "alert", "alert", denial="proxy_budget") for i in range(30, 60)]        # denied, unchanged
    recs += [rec(i, "close", "close", consulted=False) for i in range(60, 100)]
    out = rq1(recs, labels, MAP)
    assert out["n_consulted"] == 60 and out["consulted_local_accuracy"] == 0.0
    assert out["consulted_final_accuracy"] == 0.5 and out["consultation_delta_pp"] == 50.0
    assert out["discordant_local_wrong_final_right"] == 30 and out["consulted_denial_reasons"] == {"proxy_budget": 30}
    assert out["claim_eligible"] and out["h1_supported"]
    assert out["nonconsulted_audit"]["n_sample"] == 4 and out["nonconsulted_audit"]["final_accuracy"] == 1.0


def test_rq1_below_minimum_is_not_claim_eligible():
    labels = {f"t{i:03d}": {"true_label": "Backdoor", "background_capture": "c"} for i in range(10)}
    out = rq1([rec(i, "alert", "isolate", verdict="isolate") for i in range(10)], labels, MAP)
    assert out["claim_eligible"] is False and out["h1_supported"] is False


def test_rq1_refuses_missing_labels():
    with pytest.raises(ValueError):
        rq1([rec(1, "close", "close")], {}, MAP)


def test_audit_metrics_counts_missed_and_harmful_and_invalid():
    from iiot_agent.evaluation.rq1 import audit_metrics
    labels = {f"t{i:03d}": {"true_label": "Backdoor" if i < 2 else "Normal", "background_capture": "c"} for i in range(5)}
    v = [{"incident_id": "t000", "stratum": "s1", "local_final_action": "close", "audit_action": "isolate"},   # missed
         {"incident_id": "t001", "stratum": "s1", "local_final_action": "isolate", "audit_action": "alert"},   # harmful
         {"incident_id": "t002", "stratum": "s2", "local_final_action": "close", "audit_action": "close"},
         {"incident_id": "t003", "stratum": "s2", "local_final_action": "close", "audit_action": None},       # invalid
         {"incident_id": "t004", "stratum": "s2", "local_final_action": "close", "audit_action": "alert"}]    # harmful
    out = audit_metrics(v, labels, MAP)
    a = out["all"]
    assert a["n_sample"] == 5 and a["n_valid_verdicts"] == 4 and a["n_invalid_or_failed"] == 1
    assert a["missed_escalation"] == 1 and a["harmful_if_consulted"] == 2 and a["disagreement_rate"] == 0.75
    assert out["s1"]["n_sample"] == 2 and out["s2"]["harmful_if_consulted"] == 1
