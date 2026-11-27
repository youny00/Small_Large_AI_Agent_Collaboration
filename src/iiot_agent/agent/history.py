"""Trusted incident history kept by the gateway agent (D-029).

Entries hold only BRANCH-INDEPENDENT facts: the classifier output and the SLM's
local assessment/proposal (or the detect-gate auto-close). Final actions and
consultant verdicts are never stored here, so the local-only and the
with-consultation branches of RQ1 see identical SLM inputs (exact pairing, no
cross-branch contamination). Queries return strictly earlier ticks only.
No true labels can enter: entries are built from runtime objects.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class HistoryEntry:
    incident_id: str
    tick: int
    device_context_id: str
    process_area: str
    device_role: str
    classifier_label: str
    classifier_confidence: float
    source: str                     # "slm" | "detect_gate" | "slm_failure"
    assessed_family: str | None
    severity: str | None
    proposed_action: str


class TrustedHistory:
    def __init__(self) -> None:
        self._by_device: dict[str, list[HistoryEntry]] = defaultdict(list)
        self._by_area: dict[str, list[HistoryEntry]] = defaultdict(list)
        self._last_tick = -1

    def record(self, e: HistoryEntry) -> None:
        if e.tick < self._last_tick:
            raise ValueError("history must be recorded in tick order")
        self._last_tick = e.tick
        self._by_device[e.device_context_id].append(e)
        self._by_area[e.process_area].append(e)

    def device_history(self, device_id: str, before_tick: int, max_n: int) -> list[dict]:
        rows = [e for e in self._by_device[device_id] if e.tick < before_tick][-max_n:] if max_n else []
        return [{"ticks_ago": before_tick - e.tick, "classifier_label": e.classifier_label,
                 "classifier_confidence": round(e.classifier_confidence, 4), "assessed_family": e.assessed_family,
                 "severity": e.severity, "proposed_action": e.proposed_action, "_incident_id": e.incident_id}
                for e in rows]

    def area_activity(self, area: str, before_tick: int, window_ticks: int, exclude_device: str,
                      max_n: int) -> list[dict]:
        rows = [e for e in self._by_area[area]
                if before_tick - window_ticks <= e.tick < before_tick and e.device_context_id != exclude_device
                and e.classifier_label != "Normal"][-max_n:]
        return [{"ticks_ago": before_tick - e.tick, "device_role": e.device_role,
                 "classifier_label": e.classifier_label, "proposed_action": e.proposed_action} for e in rows]

    def export(self) -> list[dict]:
        out = [asdict(e) for v in self._by_device.values() for e in v]
        return sorted(out, key=lambda r: r["tick"])


def strip_internal(items: list[dict]) -> list[dict]:
    """Drop bookkeeping keys (leading underscore) before a list reaches a prompt."""
    return [{k: v for k, v in d.items() if not k.startswith("_")} for d in items]
