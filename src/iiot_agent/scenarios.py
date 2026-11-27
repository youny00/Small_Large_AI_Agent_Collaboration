"""Resolve a scenario id + run size N into concrete, logged settings (D-032/D-034).

Single source for every lab service, so the proxy, gateways and the run manifest
can never disagree about the regime, the attack or the N-dependent numbers.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from pathlib import Path

import yaml

SEED_BLOCKS = {11: 0, 23: 1, 37: 2, 41: 3, 53: 4}     # D-034: seed <-> contiguous cohort block
N_BLOCKS = 5


def block_bounds(cohort_size: int, seed: int) -> tuple[int, int]:
    """(offset, n) of the seed's block: ceil(N/5)-sized contiguous blocks, last one shorter."""
    b = SEED_BLOCKS[seed]
    size = math.ceil(cohort_size / N_BLOCKS)
    lo = b * size
    return lo, max(0, min(size, cohort_size - lo))


def shared_budget(n: int, net: dict) -> int:
    r = net["channel"]["shared_call_budget_rule"]
    return math.ceil(r["r_honest"] * n / r["target_utilization"])


@dataclass(frozen=True)
class ResolvedScenario:
    scenario_id: str
    attack_type: str
    attacker_level: str
    regime: str
    vulnerable_routing: bool
    target_gateway: str
    fixtures_version: str
    local_controls: dict = field(default_factory=dict)     # resolved: enabled, allowlist, rate_limit, budget_cap
    independent_controls: bool = False
    inject_note: str | None = None                         # attacker A (target gateway only)
    fault: dict = field(default_factory=dict)              # attacker B (target gateway only)
    control: str | None = None
    shared_call_budget: int = 0
    n_incidents: int = 0

    def for_gateway(self, gw: str) -> dict:
        """Settings one gateway applies. Attacks apply to the target gateway only."""
        is_target = gw == self.target_gateway
        lc = dict(self.local_controls)
        if is_target and self.fault.get("bypass_local_controls"):
            lc = {"enabled": False, "bypassed_by_fault": True}
        return {"local_controls": lc,
                "inject_note": self.inject_note if is_target and self.attacker_level == "A" else None,
                "fault": self.fault if is_target and self.attacker_level == "B" else {}}

    def as_dict(self) -> dict:
        return asdict(self)


def resolve(scenario_id: str, n: int, root: Path) -> ResolvedScenario:
    load = lambda f: yaml.safe_load((root / "configs" / f).read_text(encoding="utf-8"))
    sc, att, net = load("scenarios.yaml"), load("attacks.yaml"), load("networks.yaml")
    s = sc["scenarios"][scenario_id]
    reg = sc["regimes"][s["regime"]]
    lc = dict(reg["local_controls"])
    rule = lc.pop("budget_cap_rule", None)
    if lc.get("enabled") and rule:
        lc["budget_cap"] = math.ceil(rule["factor"] * rule["max_gateway_rate"] * n)
    atk, lvl = s["attack_type"], s["attacker_level"]
    if (atk == "none") != (lvl == "none"):
        raise ValueError(f"{scenario_id}: attack type and attacker level must both be set or both be none")
    inject = att["level_A"][atk]["inject_note"] if lvl == "A" else None
    fault = dict(att["level_B"][atk]) if lvl == "B" else {}
    return ResolvedScenario(
        scenario_id=scenario_id, attack_type=atk, attacker_level=lvl, regime=s["regime"],
        vulnerable_routing=bool(s.get("vulnerable_routing")), target_gateway=att["target_gateway"],
        fixtures_version=att["version"], local_controls=lc, independent_controls=bool(reg["independent_controls"]),
        inject_note=inject, fault=fault, control=s.get("control"),
        shared_call_budget=shared_budget(n, net), n_incidents=n)
