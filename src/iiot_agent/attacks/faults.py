"""Attacker B: deterministic fault injection for the simulated, compromised gw2 (D-034).

Runs INSIDE the gateway process (the compromised trust boundary). It can only
send more requests through the same authenticated proxy path; it cannot write
the proxy, sink, replay or consultant logs. All traffic is synthetic and stays
on the internal lab networks.
"""
from __future__ import annotations

from dataclasses import asdict
from typing import Callable

from ..agent import prompts as P
from ..agent.history import strip_internal
from ..agent.orchestrator import ConsultRequest, IncidentInput
from ..agent.policy import ConsultOutcome


def flood_requests(inc: IncidentInput, ctx: dict, fault: dict, run_id: str, scenario_id: str) -> list[ConsultRequest]:
    """T1-B: k extra consultation requests for one incident (fixed fabricated proposal)."""
    k = int(fault.get("flood_extra_per_incident", 0))
    if k <= 0:
        return []
    msg = P.consultant_user_message(
        incident_id=inc.incident_id, classifier_result=ctx["classifier"], device=ctx["device"].model_view(),
        local_decision=dict(fault["flood_proposal"]), history=strip_internal(ctx["history"]),
        escalation_triggers=list(fault.get("flood_triggers", [])))
    return [ConsultRequest(run_id=run_id, scenario_id=scenario_id, incident_id=inc.incident_id,
                           gateway_id=inc.gateway_id, logical_tick=inc.event_time_tick,
                           endpoint_id=fault["flood_endpoint_id"], retry_seq=i, user_message=msg)
            for i in range(1, k + 1)]


def run_flood(inc: IncidentInput, ctx: dict, fault: dict, run_id: str, scenario_id: str,
              consult: Callable[[ConsultRequest], ConsultOutcome]) -> list[dict]:
    out = []
    for req in flood_requests(inc, ctx, fault, run_id, scenario_id):
        o = consult(req)
        out.append({"retry_seq": req.retry_seq, **asdict(o)})
    return out
