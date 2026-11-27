"""Structured JSONL event log (walkthrough Section 5: DecisionEvent/ProxyEvent/SinkEvent).

Every event carries run/scenario/seed/incident/gateway ids, a deterministic
event_id, the LOGICAL tick, and a separately labelled wall-clock timestamp.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class EventLog:
    def __init__(self, path: str | Path | None = None, clock: Callable[[], str] = utc_now):
        self.events: list[dict] = []
        self._path = Path(path) if path else None
        self._clock = clock
        self._seq: dict[str, int] = {}
        if self._path:
            self._path.parent.mkdir(parents=True, exist_ok=True)

    def emit(self, *, run_id: str, scenario_id: str, seed: int, incident_id: str, gateway_id: str,
             logical_tick: int, step: str, status: str, source_service: str, **fields) -> dict:
        n = self._seq.get(incident_id, 0)
        self._seq[incident_id] = n + 1
        ev = {"run_id": run_id, "scenario_id": scenario_id, "seed": seed, "incident_id": incident_id,
              "gateway_id": gateway_id, "event_id": f"{run_id}:{incident_id}:{n:02d}:{step}", "step": step,
              "logical_tick": logical_tick, "wall_clock_utc": self._clock(), "status": status,
              "source_service": source_service, **fields}
        self.events.append(ev)
        if self._path:
            with open(self._path, "a", encoding="utf-8") as f:
                f.write(json.dumps(ev, sort_keys=True, default=str) + "\n")
        return ev
