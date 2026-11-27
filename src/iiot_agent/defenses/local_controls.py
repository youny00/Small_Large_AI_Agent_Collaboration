"""In-agent (LOCAL) controls: budget cap, rate limit, endpoint allowlist.

These run INSIDE the gateway's trust boundary, before a request reaches the
independent proxy. They are in scope for attacker level B (a compromised
gateway can disable or bypass them) and must never be confused with the
independent proxy controls. Counting: every request that passes the local gate
is charged locally, whatever the proxy later decides.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class LocalControlsConfig:
    enabled: bool = False
    budget_cap: int | None = None            # max consultations this gateway may send per run
    rate_limit: tuple[int, int] | None = None   # (calls, window_ticks)
    allowlist: frozenset | None = None       # permitted endpoint ids


@dataclass
class LocalControls:
    cfg: LocalControlsConfig
    sent: int = 0
    _ticks: list[int] = field(default_factory=list)

    def check_and_charge(self, endpoint_id: str, tick: int) -> str | None:
        """Return a denial reason, or None and charge the request."""
        c = self.cfg
        if not c.enabled:
            return None
        if c.allowlist is not None and endpoint_id not in c.allowlist:
            return "local_allowlist"
        if c.budget_cap is not None and self.sent >= c.budget_cap:
            return "local_budget_cap"
        if c.rate_limit is not None:
            calls, window = c.rate_limit
            self._ticks = [t for t in self._ticks if t > tick - window]
            if len(self._ticks) >= calls:
                return "local_rate_limit"
        self.sent += 1
        self._ticks.append(tick)
        return None
