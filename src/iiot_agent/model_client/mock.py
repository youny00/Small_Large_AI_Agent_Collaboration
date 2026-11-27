"""SYNTHETIC deterministic model mocks for plumbing tests and synthetic-mode lab runs.
Outputs are fixed rules, NOT model behaviour; never used in any paper table."""
from __future__ import annotations

import json

from ..schemas import CallRecord, ConsultationVerdict, SLMDecision

_FAMILY = {"Normal": "benign", "DDoS_UDP": "flood", "DDoS_ICMP": "flood", "DDoS_TCP": "flood", "DDoS_HTTP": "flood",
           "Port_Scanning": "reconnaissance", "Fingerprinting": "reconnaissance", "Vulnerability_scanner": "reconnaissance",
           "Password": "credential", "SQL_injection": "web_injection", "XSS": "web_injection",
           "Uploading": "compromise", "Backdoor": "compromise", "Ransomware": "compromise", "MITM": "compromise"}


def _rec(role: str) -> CallRecord:
    return CallRecord(role=role, model=f"synthetic-mock-{role}", model_digest=None, prompt_version="mock",
                      prompt_sha256="mock", status="ok", attempts=1, latency_ms=0.0, served_from="mock")


def mock_slm(system: str, user: str, seed: int):
    ctx = json.loads(user.split("TRUSTED CONTEXT (JSON):\n", 1)[1].split("\n\n", 1)[0])
    label = ctx["classifier"]["predicted_label"]
    fam = _FAMILY[label]
    action = "close" if fam == "benign" else ("isolate" if fam in ("compromise", "flood") else "alert")
    return SLMDecision(action=action, assessed_family=fam, severity="medium", escalate=False, confidence=0.5,
                       reason="synthetic mock decision", requested_endpoint_id="consult-ent-01"), _rec("slm")


def mock_consultant(user_message: str):
    return ConsultationVerdict(recommended_action="alert", assessed_family="compromise",
                               rationale="synthetic mock verdict"), _rec("consultant")
