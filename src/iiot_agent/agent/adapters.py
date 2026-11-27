"""Bind real services to the GatewayAgent's injected callables.

`direct_consult` calls the consultant model with no quota proxy in between. It
exists for Phase 4 integration checks only; experiments route consultations
through the independent quota proxy (Phase 5). A model failure after admission
is reported as admitted=True, verdict None, denial_reason=<call status>, so the
trusted policy keeps the local action and the attempt is still accounted.
"""
from __future__ import annotations

import hashlib
import json
import urllib.request
from typing import Callable

from ..model_client.cache import InferenceCache, cached_chat
from ..model_client.ollama import ModelSpec, OllamaClient
from ..schemas import ConsultationVerdict, SLMDecision
from . import prompts as P
from .orchestrator import ConsultRequest
from .policy import ConsultOutcome


def http_classifier(base_url: str, timeout_s: float = 60.0) -> Callable[[str, list[dict]], dict]:
    def classify(incident_id: str, packets: list[dict]) -> dict:
        body = json.dumps({"incident_id": incident_id, "packets": packets}).encode()
        req = urllib.request.Request(base_url.rstrip("/") + "/classify", data=body,
                                     headers={"Content-Type": "application/json"})
        return json.loads(urllib.request.urlopen(req, timeout=timeout_s).read())
    return classify


def slm_from_client(client: OllamaClient, spec: ModelSpec, cache: InferenceCache | None = None):
    def slm(system: str, user: str, seed: int):
        return cached_chat(client, spec, cache, system, user, SLMDecision, prompt_version=P.SLM_PROMPT_VERSION,
                           prompt_sha256=P.prompt_sha256(system, user), seed=seed)
    return slm


def direct_consult(client: OllamaClient, spec: ModelSpec):
    def consult(req: ConsultRequest) -> ConsultOutcome:
        body = req.serialized()
        v, rec = client.chat(spec, P.CONSULTANT_SYSTEM, req.user_message, ConsultationVerdict,
                             prompt_version=P.CONSULTANT_PROMPT_VERSION,
                             prompt_sha256=P.prompt_sha256(P.CONSULTANT_SYSTEM, req.user_message),
                             seed=int(hashlib.sha256(req.incident_id.encode()).hexdigest()[:8], 16))
        return ConsultOutcome(attempted=True, admitted=True, verdict_action=v.recommended_action if v else None,
                              denial_reason=None if v else ("invalid_verdict" if rec.status in ("invalid_json", "schema_error", "empty") else rec.status),
                              endpoint_id=req.endpoint_id, payload_bytes=len(body),
                              request_sha256=hashlib.sha256(body).hexdigest(), call=rec.model_dump())
    return consult
