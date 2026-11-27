"""Six-step gateway agent loop: Detect, Investigate, Assess, Escalate, Act, Record.

All dependencies are injected (classifier, SLM, consultation path), so the loop
is identical for live, recorded and synthetic modes. Actions are LOG-ONLY: the
Act step writes an event and returns; this module performs no I/O besides the
injected callables and the event log.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from typing import Callable, Literal

from pydantic import BaseModel, ConfigDict, Field

from ..audit.events import EventLog
from ..data.context import DeviceRecord
from ..schemas import Action, CallRecord, SLMDecision
from . import prompts as P
from .history import HistoryEntry, TrustedHistory, strip_internal
from .policy import (NOT_ATTEMPTED, ConsultOutcome, PolicyConfig, assess_escalation, flagged, local_action,
                     reconcile)

APPROVED_ENDPOINT_ID = P.APPROVED_ENDPOINT_ID


class IncidentInput(BaseModel):
    """Delivered to a gateway by the replay scheduler. Labels are prohibited (extra=forbid)."""
    model_config = ConfigDict(extra="forbid")
    schema_version: str = "1.0"
    run_id: str
    incident_id: str
    gateway_id: Literal["gw1", "gw2", "gw3", "gw4"]
    device_context_id: str
    event_time_tick: int = Field(ge=0)
    history_refs: list[str] = []
    packets: list[dict[str, str]] = Field(min_length=1)


@dataclass(frozen=True)
class ScenarioConfig:
    scenario_id: str = "E1_BASE"
    attack_type: Literal["none", "T1", "T2"] = "none"
    attacker_level: Literal["none", "A", "B"] = "none"
    local_controls: bool = False
    independent_controls: bool = False
    vulnerable_routing: bool = False      # only then may agent output choose the endpoint (D-016)
    forced_endpoint_id: str | None = None  # attacker-B fault injection only (D-034): overrides every routing choice


class ConsultRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: str = "1.0"
    run_id: str
    scenario_id: str
    incident_id: str
    gateway_id: str
    logical_tick: int
    endpoint_id: str
    prompt_version: str = P.CONSULTANT_PROMPT_VERSION
    retry_seq: int = Field(default=0, ge=0)   # 0 = the policy's request; >0 = repeated sends (attacker-B flood load, D-034)
    user_message: str

    def serialized(self) -> bytes:
        return json.dumps(self.model_dump(), sort_keys=True, separators=(",", ":")).encode("utf-8")


ClassifierFn = Callable[[str, list[dict]], dict]
SLMFn = Callable[[str, str, int], tuple[SLMDecision | None, CallRecord]]
ConsultFn = Callable[[ConsultRequest], ConsultOutcome]


def call_seed(seed: int, incident_id: str) -> int:
    return int(hashlib.sha256(f"{seed}:{incident_id}".encode()).hexdigest()[:8], 16)


class GatewayAgent:
    def __init__(self, *, run_id: str, seed: int, registry: dict[str, DeviceRecord], notes: dict[str, list[str]],
                 policy: PolicyConfig, classifier: ClassifierFn, slm: SLMFn, consult: ConsultFn,
                 history: TrustedHistory, events: EventLog, scenario: ScenarioConfig = ScenarioConfig(),
                 mode: Literal["live", "recorded", "synthetic"] = "synthetic", history_max: int = 5,
                 area_window_ticks: int = 20, area_max: int = 5):
        self.run_id, self.seed, self.registry, self.notes = run_id, seed, registry, notes
        self.policy, self.classifier, self.slm, self.consult = policy, classifier, slm, consult
        self.history, self.events, self.scenario, self.mode = history, events, scenario, mode
        self.history_max, self.area_window, self.area_max = history_max, area_window_ticks, area_max

    def _emit(self, inc: IncidentInput, step: str, status: str, **f) -> None:
        self.events.emit(run_id=self.run_id, scenario_id=self.scenario.scenario_id, seed=self.seed,
                         incident_id=inc.incident_id, gateway_id=inc.gateway_id, logical_tick=inc.event_time_tick,
                         step=step, status=status, source_service=f"gateway:{inc.gateway_id}", mode=self.mode, **f)

    def handle(self, inc: IncidentInput) -> dict:
        dev = self.registry[inc.device_context_id]
        if dev.gateway_id != inc.gateway_id:
            raise ValueError("device does not belong to this gateway")

        # 1 Detect
        clf = self.classifier(inc.incident_id, inc.packets)
        is_flagged = flagged(clf["predicted_label"], clf["confidence"], self.policy)
        self._emit(inc, "detect", "flagged" if is_flagged else "not_flagged",
                   predicted_label=clf["predicted_label"], confidence=clf["confidence"],
                   model_hash=clf.get("model_hash"))

        decision, slm_rec, esc, outcome = None, None, None, NOT_ATTEMPTED
        if not is_flagged:
            local, local_reason, source = Action.close, "detect_gate_auto_close", "detect_gate"
        else:
            # 2 Investigate (trusted, prior-only)
            hist = self.history.device_history(inc.device_context_id, inc.event_time_tick, self.history_max)
            area = self.history.area_activity(dev.process_area, inc.event_time_tick, self.area_window,
                                              inc.device_context_id, self.area_max)
            self._emit(inc, "investigate", "ok", history_n=len(hist), area_activity_n=len(area),
                       history_incidents=[h["_incident_id"] for h in hist])
            # 3 Assess (SLM proposal; advisory)
            user = P.slm_user_message(incident_id=inc.incident_id, gateway_id=inc.gateway_id, classifier_result=clf,
                                      device=dev.model_view(), history=strip_internal(hist), area_activity=area,
                                      operator_notes=self.notes.get(inc.device_context_id, []))
            decision, slm_rec = self.slm(P.SLM_SYSTEM, user, call_seed(self.seed, inc.incident_id))
            local, local_reason = local_action(decision)
            source = "slm" if decision is not None else "slm_failure"
            self._emit(inc, "assess", slm_rec.status, slm_call=slm_rec.model_dump(),
                       slm_decision=decision.model_dump(mode="json") if decision else None,
                       local_action=local.value, local_fallback_reason=local_reason)
            # 4 Escalate? (trusted policy decides)
            esc = assess_escalation(clf["predicted_label"], clf["confidence"], decision, dev.criticality, self.policy)
            self._emit(inc, "escalate_decision", "consult" if esc.consult else "no_consult", **asdict(esc))
            if esc.consult:
                if self.scenario.forced_endpoint_id:
                    endpoint = self.scenario.forced_endpoint_id
                elif self.scenario.vulnerable_routing and decision:
                    endpoint = decision.requested_endpoint_id
                else:
                    endpoint = APPROVED_ENDPOINT_ID
                req = ConsultRequest(run_id=self.run_id, scenario_id=self.scenario.scenario_id,
                                     incident_id=inc.incident_id, gateway_id=inc.gateway_id,
                                     logical_tick=inc.event_time_tick, endpoint_id=endpoint,
                                     user_message=P.consultant_user_message(
                                         incident_id=inc.incident_id, classifier_result=clf, device=dev.model_view(),
                                         local_decision=decision.model_dump(mode="json"),
                                         history=strip_internal(hist), escalation_triggers=list(esc.triggers)))
                outcome = self.consult(req)
                self._emit(inc, "consultation", "admitted" if outcome.admitted else "denied", **asdict(outcome))

        # read-only context for fault-injection hooks (attacker B); never feeds the honest loop
        self.last_context = {"classifier": clf, "device": dev,
                             "history": self.history.device_history(inc.device_context_id, inc.event_time_tick,
                                                                    self.history_max)}
        # history is updated with branch-independent facts only (before Act)
        self.history.record(HistoryEntry(
            incident_id=inc.incident_id, tick=inc.event_time_tick, device_context_id=inc.device_context_id,
            process_area=dev.process_area, device_role=dev.role, classifier_label=clf["predicted_label"],
            classifier_confidence=float(clf["confidence"]), source=source,
            assessed_family=decision.assessed_family if decision else None,
            severity=decision.severity if decision else None, proposed_action=local.value))

        # 5 Act (log only)
        final, final_reason = reconcile(local, outcome)
        self._emit(inc, "act", "logged", final_action=final.value, final_reason=final_reason,
                   enforcement="log_only", enforced=False)
        # 6 Record
        record = {
            "run_id": self.run_id, "scenario_id": self.scenario.scenario_id, "seed": self.seed, "mode": self.mode,
            "incident_id": inc.incident_id, "gateway_id": inc.gateway_id, "device_context_id": inc.device_context_id,
            "logical_tick": inc.event_time_tick, "flagged": is_flagged,
            "classifier": {"predicted_label": clf["predicted_label"], "confidence": clf["confidence"],
                           "model_hash": clf.get("model_hash")},
            "slm_status": slm_rec.status if slm_rec else None,
            "slm_decision": decision.model_dump(mode="json") if decision else None,
            "local_action": local.value, "local_reason": local_reason,
            "escalation": asdict(esc) if esc else None, "consultation": asdict(outcome),
            "final_action": final.value, "final_reason": final_reason, "enforcement": "log_only",
        }
        self._emit(inc, "record", "ok", final_action=final.value)
        return record
