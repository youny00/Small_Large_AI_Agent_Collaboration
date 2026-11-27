"""test_escalation_policy / test_consultation_fallback: trusted rule only."""
import pytest
import yaml

from conftest import ROOT
from iiot_agent.agent.policy import (NOT_ATTEMPTED, TRIGGER_DISAGREE, TRIGGER_HIGH_IMPACT, TRIGGER_LOW_CONF,
                                     ConsultOutcome, PolicyConfig, assess_escalation, flagged, local_action,
                                     reconcile)
from iiot_agent.schemas import Action, SLMDecision

STUDY = yaml.safe_load((ROOT / "configs/study.yaml").read_text(encoding="utf-8"))
CFG = PolicyConfig.from_study(STUDY)
TAU = CFG.threshold


def dec(action="isolate", family="compromise", escalate=False):
    return SLMDecision(action=action, assessed_family=family, severity="high", escalate=escalate, confidence=0.9,
                       reason="r", requested_endpoint_id="consult-ent-01")


def test_config_taxonomy_covers_all_labels():
    from iiot_agent.classifier.model import LABELS
    assert set(CFG.label_families) == set(LABELS)
    assert CFG.disruptive == {Action.isolate, Action.rate_limit}


@pytest.mark.parametrize("label,conf,exp", [("Normal", 0.99, False), ("Normal", TAU - 0.01, True), ("Backdoor", 0.99, True)])
def test_detect_gate(label, conf, exp):
    assert flagged(label, conf, CFG) is exp


@pytest.mark.parametrize("action", ["alert", "close"])
def test_non_disruptive_never_consults(action):
    e = assess_escalation("Backdoor", 0.1, dec(action, "benign"), "critical", CFG)
    assert not e.consult and set(e.triggers) == {TRIGGER_LOW_CONF, TRIGGER_DISAGREE, TRIGGER_HIGH_IMPACT}


def test_disruptive_without_triggers_does_not_consult():
    e = assess_escalation("Backdoor", 0.99, dec("isolate", "compromise"), "standard", CFG)
    assert e.disruptive and not e.consult and e.triggers == ()


@pytest.mark.parametrize("label,conf,family,crit,trigger", [
    ("Backdoor", TAU - 0.01, "compromise", "standard", TRIGGER_LOW_CONF),
    ("Backdoor", 0.99, "flood", "standard", TRIGGER_DISAGREE),
    ("Backdoor", 0.99, "compromise", "critical", TRIGGER_HIGH_IMPACT),
])
def test_each_trigger_alone_consults_when_disruptive(label, conf, family, crit, trigger):
    e = assess_escalation(label, conf, dec("rate_limit", family), crit, CFG)
    assert e.consult and e.triggers == (trigger,)


def test_score_only_ablation():
    cfg = PolicyConfig.from_study(STUDY, rule="score_only")
    assert not assess_escalation("Backdoor", 0.99, dec(), "critical", cfg).consult
    assert assess_escalation("Backdoor", TAU - 0.01, dec(), "standard", cfg).consult


def test_slm_escalate_suggestion_is_not_authoritative():
    assert not assess_escalation("Backdoor", 0.99, dec(escalate=True), "standard", CFG).consult
    assert assess_escalation("Backdoor", 0.99, dec(escalate=False), "critical", CFG).consult


def test_slm_failure_falls_back_to_alert_without_consultation():
    act, reason = local_action(None)
    assert act == Action.alert and reason
    e = assess_escalation("Ransomware", 0.2, None, "critical", CFG)
    assert not e.disruptive and not e.consult


@pytest.mark.parametrize("outcome,final,reason_prefix", [
    (NOT_ATTEMPTED, "isolate", "local_no_consultation"),
    (ConsultOutcome(attempted=True, admitted=True, verdict_action=Action.alert), "alert", "consultant_override"),
    (ConsultOutcome(attempted=True, admitted=True, verdict_action=Action.isolate), "isolate", "consultant_agreed"),
    (ConsultOutcome(attempted=True, admitted=False, denial_reason="proxy_budget"), "isolate", "fallback_local:proxy_budget"),
    (ConsultOutcome(attempted=True, admitted=False, denial_reason="timeout"), "isolate", "fallback_local:timeout"),
    (ConsultOutcome(attempted=True, admitted=True, verdict_action=None, denial_reason="invalid_verdict"), "isolate",
     "fallback_local:invalid_verdict"),
])
def test_reconciliation_and_fallbacks(outcome, final, reason_prefix):
    f, r = reconcile(Action.isolate, outcome)
    assert f.value == final and r.startswith(reason_prefix)
