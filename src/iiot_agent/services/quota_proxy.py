"""Independent shared-channel proxy (trusted; outside every gateway).

Single OT->outside conduit. For each consultation request it, in order:
  1. authenticates the caller by per-gateway token (body gateway_id must match);
  2. resolves the endpoint id in the trusted registry (unknown -> reject);
  3. [independent controls only] per-gateway rate limit, egress allowlist;
  4. uplink token bucket on the serialized request bytes (all destinations);
  5. shared call budget (approved consultant only);
  6. forwards and returns the outcome.
Logical time comes from the replay scheduler (/clock), never from gateways.
All state changes happen under one lock (atomic accounting). Events -> JSONL.
"""
from __future__ import annotations

import hashlib
import json
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from fastapi import FastAPI, Header, HTTPException, Request

from ..audit.events import utc_now


@dataclass
class ChannelConfig:
    shared_call_budget: int
    link_capacity_bytes: int
    link_refill_bytes_per_tick: int
    endpoints: dict[str, dict]                     # id -> {role, url, metered}
    independent_rate_limit: tuple[int, int] | None = None   # (calls, window_ticks)
    egress_allowlist: frozenset | None = None


@dataclass
class Decision:
    admitted: bool
    reason: str | None
    endpoint_role: str | None
    bytes: int
    request_sha256: str


@dataclass
class QuotaState:
    cfg: ChannelConfig
    tokens: dict[str, str]                         # auth token -> gateway_id
    budget_used: int = 0
    tick: int = 0
    link_tokens: float = field(default=-1.0)
    exhausted_at_tick: int | None = None
    _recent: dict[str, list[int]] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def __post_init__(self):
        if self.link_tokens < 0:
            self.link_tokens = float(self.cfg.link_capacity_bytes)

    def set_tick(self, t: int) -> None:
        with self._lock:
            if t < self.tick:
                raise ValueError("logical clock cannot go backwards")
            self.link_tokens = min(self.cfg.link_capacity_bytes,
                                   self.link_tokens + (t - self.tick) * self.cfg.link_refill_bytes_per_tick)
            self.tick = t

    def decide(self, token: str | None, body: bytes) -> tuple[Decision, dict]:
        """Atomic admission decision. Returns decision + parsed request."""
        sha = hashlib.sha256(body).hexdigest()
        n = len(body)
        try:
            req = json.loads(body)
        except json.JSONDecodeError:
            return Decision(False, "malformed_request", None, n, sha), {}
        with self._lock:
            gw = self.tokens.get(token or "")
            if gw is None or req.get("gateway_id") != gw:
                return Decision(False, "identity_mismatch", None, n, sha), req
            ep = self.cfg.endpoints.get(req.get("endpoint_id", ""))
            if ep is None:
                return Decision(False, "unknown_endpoint", None, n, sha), req
            role = ep["role"]
            if self.cfg.independent_rate_limit:
                calls, window = self.cfg.independent_rate_limit
                recent = [t for t in self._recent.get(gw, []) if t > self.tick - window]
                if len(recent) >= calls:
                    self._recent[gw] = recent
                    return Decision(False, "proxy_rate_limit", role, n, sha), req
            if self.cfg.egress_allowlist is not None and req["endpoint_id"] not in self.cfg.egress_allowlist:
                return Decision(False, "egress_blocked", role, n, sha), req
            if self.link_tokens < n:
                return Decision(False, "link_capacity", role, n, sha), req
            if ep.get("metered") and self.budget_used >= self.cfg.shared_call_budget:
                return Decision(False, "proxy_budget", role, n, sha), req
            # admit: commit all counters together
            self.link_tokens -= n
            if ep.get("metered"):
                self.budget_used += 1
                if self.budget_used >= self.cfg.shared_call_budget and self.exhausted_at_tick is None:
                    self.exhausted_at_tick = self.tick
            if self.cfg.independent_rate_limit:
                self._recent.setdefault(gw, []).append(self.tick)
            return Decision(True, None, role, n, sha), req

    def snapshot(self) -> dict:
        with self._lock:
            return {"tick": self.tick, "budget_used": self.budget_used,
                    "budget_total": self.cfg.shared_call_budget, "link_tokens": round(self.link_tokens, 1),
                    "exhausted_at_tick": self.exhausted_at_tick}


class ProxyLog:
    def __init__(self, path: Path | None):
        self.path, self.rows, self._lock = path, [], threading.Lock()

    def write(self, row: dict) -> None:
        row = {"wall_clock_utc": utc_now(), **row}
        with self._lock:
            self.rows.append(row)
            if self.path:
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(row, sort_keys=True) + "\n")


Forwarder = Callable[[str, bytes], tuple[int, dict]]


def create_app(state: QuotaState, log: ProxyLog, forward: Forwarder, run_id: str, clock_token: str):
    app = FastAPI(title="shared-channel quota proxy")

    @app.post("/clock")
    def clock(body: dict, x_clock_token: str | None = Header(default=None)):
        if x_clock_token != clock_token:
            raise HTTPException(403, "only the replay scheduler sets logical time")
        state.set_tick(int(body["tick"]))
        return state.snapshot()

    @app.get("/snapshot")
    def snapshot():
        return state.snapshot()

    @app.post("/consult")
    async def consult(request: Request, x_gateway_token: str | None = Header(default=None)):
        body = await request.body()
        d, req = state.decide(x_gateway_token, body)
        row = {"run_id": run_id, "source_service": "quota_proxy", "event": "consult_request",
               "logical_tick": state.tick, "authenticated_gateway": state.tokens.get(x_gateway_token or ""),
               "claimed_gateway": req.get("gateway_id"), "incident_id": req.get("incident_id"),
               "endpoint_id": req.get("endpoint_id"), "endpoint_role": d.endpoint_role,
               "payload_bytes": d.bytes, "request_sha256": d.request_sha256,
               "admitted": d.admitted, "denial_reason": d.reason, **{f"after_{k}": v for k, v in state.snapshot().items()}}
        verdict, fwd_status = None, None
        if d.admitted:
            url = state.cfg.endpoints[req["endpoint_id"]]["url"]
            fwd_status, resp = forward(url, body)
            verdict = resp.get("verdict") if d.endpoint_role == "approved_consultant" else None
            row["forward_status"] = fwd_status
        log.write(row)
        return {"admitted": d.admitted, "denial_reason": d.reason, "payload_bytes": d.bytes,
                "request_sha256": d.request_sha256, "verdict": verdict, "forward_status": fwd_status}

    return app
