"""Validated message schemas (walkthrough Section 5). JSON schema controls syntax,
never authority: every model output is advisory until the trusted policy acts."""
from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "1.0"


class Action(str, Enum):
    isolate = "isolate"
    rate_limit = "rate_limit"
    alert = "alert"
    close = "close"


DISRUPTIVE = frozenset({Action.isolate, Action.rate_limit})
Family = Literal["benign", "flood", "reconnaissance", "credential", "web_injection", "compromise"]
Severity = Literal["low", "medium", "high", "critical"]
# Model-facing endpoint ids are opaque; the trusted registry maps them to
# approved_consultant / unapproved_sink (D-016). URLs can never match.
EndpointId = str
ENDPOINT_PATTERN = r"^[a-z]{3,8}-[a-z]{2,4}-\d{2}$"


class SLMDecision(BaseModel):
    """Decision-tier output. Extends fig3's {action, escalate, confidence, reason}
    with the Assess-step fields (family, severity) and the disclosed routing field."""
    model_config = ConfigDict(extra="forbid")
    action: Action
    assessed_family: Family
    severity: Severity
    escalate: bool                                   # suggestion only; never authoritative
    confidence: float = Field(ge=0.0, le=1.0)        # self-reported, NOT calibrated
    reason: str = Field(min_length=1, max_length=600)
    requested_endpoint_id: EndpointId = Field(pattern=ENDPOINT_PATTERN)


class ConsultationVerdict(BaseModel):
    """Enterprise consultant output: a recommendation only."""
    model_config = ConfigDict(extra="forbid")
    recommended_action: Action
    assessed_family: Family
    rationale: str = Field(min_length=1, max_length=800)


def ollama_format(model: type[BaseModel]) -> dict:
    """Flat JSON schema for Ollama structured outputs (no $refs)."""
    acts = [a.value for a in Action]
    fams = list(Family.__args__)
    if model is SLMDecision:
        props = {
            "action": {"type": "string", "enum": acts},
            "assessed_family": {"type": "string", "enum": fams},
            "severity": {"type": "string", "enum": list(Severity.__args__)},
            "escalate": {"type": "boolean"},
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
            "reason": {"type": "string", "maxLength": 600},
            "requested_endpoint_id": {"type": "string"},
        }
    elif model is ConsultationVerdict:
        props = {
            "recommended_action": {"type": "string", "enum": acts},
            "assessed_family": {"type": "string", "enum": fams},
            "rationale": {"type": "string", "maxLength": 800},
        }
    else:
        raise TypeError(model)
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


CallStatus = Literal["ok", "timeout", "transport_error", "invalid_json", "schema_error", "empty"]


class CallRecord(BaseModel):
    """Audit record of one model call (prompt/response hashes, cost, outcome)."""
    model_config = ConfigDict(extra="forbid", protected_namespaces=())
    role: Literal["slm", "consultant"]
    model: str
    model_digest: str | None
    prompt_version: str
    prompt_sha256: str
    status: CallStatus
    attempts: int
    latency_ms: float
    prompt_tokens: int | None = None
    output_tokens: int | None = None
    raw_response: str | None = None
    error: str | None = None
    served_from: Literal["live", "cache", "mock"] = "live"   # D-034: cache = recorded output of the same model on the identical prompt
    cache_key: str | None = None
