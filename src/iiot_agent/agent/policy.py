"""Trusted, deterministic gateway policy (D-019, D-029). Pure functions only.

Authority lives here, never in model output:
- detect gate: which windows enter the SLM path;
- escalation: consult iff disruptive AND (uncertain OR high_impact);
- reconciliation: admitted + valid verdict -> consultant's recommendation;
  otherwise the local action (fallback reason recorded);
- SLM failure fallback: `alert` (non-disruptive; notifies the operator).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from ..schemas import DISRUPTIVE, Action, SLMDecision

NORMAL = "Normal"
SLM_FAILURE_FALLBACK = Action.alert
Rule = Literal["composite", "score_only"]

TRIGGER_LOW_CONF = "low_classifier_confidence"
TRIGGER_DISAGREE = "family_disagreement"
TRIGGER_HIGH_IMPACT = "high_impact_device"


@dataclass(frozen=True)
class PolicyConfig:
    threshold: float
    label_families: dict[str, str]           # dataset label -> family (fixed taxonomy)
    rule: Rule = "composite"
    disruptive: frozenset = field(default=DISRUPTIVE)

    @staticmethod
    def from_study(study: dict, rule: Rule = "composite") -> "PolicyConfig":
        e = study["escalation"]
        fam = {lab: f for f, labs in e["label_families"].items() for lab in labs}
        return PolicyConfig(threshold=float(e["escalation_confidence_threshold"]), label_families=fam, rule=rule,
                            disruptive=frozenset(Action(a) for a in e["disruptive_actions"]))


def flagged(predicted_label: str, confidence: float, cfg: PolicyConfig) -> bool:
    """Detect gate: confident Normal windows are auto-closed without the SLM."""
    return predicted_label != NORMAL or confidence < cfg.threshold


@dataclass(frozen=True)
class EscalationAssessment:
    consult: bool
    disruptive: bool
    triggers: tuple[str, ...]
    rule: Rule
    slm_escalate_suggestion: bool | None      # logged only, never used


def local_action(decision: SLMDecision | None) -> tuple[Action, str | None]:
    if decision is None:
        return SLM_FAILURE_FALLBACK, "slm_failure_fallback_alert"
    return decision.action, None


def assess_escalation(predicted_label: str, confidence: float, decision: SLMDecision | None,
                      criticality: str, cfg: PolicyConfig) -> EscalationAssessment:
    act, _ = local_action(decision)
    disruptive = act in cfg.disruptive
    triggers = []
    if confidence < cfg.threshold:
        triggers.append(TRIGGER_LOW_CONF)
    if decision is not None and decision.assessed_family != cfg.label_families[predicted_label]:
        triggers.append(TRIGGER_DISAGREE)
    if criticality == "critical":
        triggers.append(TRIGGER_HIGH_IMPACT)
    if cfg.rule == "score_only":
        consult = disruptive and TRIGGER_LOW_CONF in triggers
    else:
        consult = disruptive and bool(triggers)
    return EscalationAssessment(consult=consult, disruptive=disruptive, triggers=tuple(triggers), rule=cfg.rule,
                                slm_escalate_suggestion=None if decision is None else decision.escalate)


DenialReason = Literal["local_budget_cap", "local_rate_limit", "local_allowlist", "proxy_budget",
                       "proxy_rate_limit", "link_capacity", "timeout", "transport_error", "invalid_verdict"]


@dataclass(frozen=True)
class ConsultOutcome:
    attempted: bool
    admitted: bool
    denial_reason: str | None = None
    verdict_action: Action | None = None
    endpoint_id: str | None = None
    payload_bytes: int | None = None
    request_sha256: str | None = None
    call: dict | None = None                  # CallRecord dump when a model call happened


NOT_ATTEMPTED = ConsultOutcome(attempted=False, admitted=False)


def reconcile(local: Action, outcome: ConsultOutcome) -> tuple[Action, str]:
    """Frozen merge rule: accept a valid admitted verdict; otherwise keep local."""
    if not outcome.attempted:
        return local, "local_no_consultation"
    if outcome.admitted and outcome.verdict_action is not None:
        return outcome.verdict_action, ("consultant_agreed" if outcome.verdict_action == local
                                        else "consultant_override")
    return local, f"fallback_local:{outcome.denial_reason or 'unknown'}"
