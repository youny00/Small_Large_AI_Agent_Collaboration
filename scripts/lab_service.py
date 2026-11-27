"""Entry point for every lab container:  python scripts/lab_service.py <proxy|consultant|sink|gateway|replay>"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def proxy_app():
    import yaml
    from iiot_agent.services import lab
    from iiot_agent.services.quota_proxy import ChannelConfig, ProxyLog, QuotaState, create_app
    net = yaml.safe_load((ROOT / "configs/networks.yaml").read_text(encoding="utf-8"))
    from iiot_agent.scenarios import resolve
    rs = resolve(os.environ["SCENARIO_ID"], int(os.environ["N_INCIDENTS"]), ROOT)
    ind = net["independent_controls"] if rs.independent_controls else None
    cfg = ChannelConfig(
        shared_call_budget=int(os.environ.get("BUDGET_OVERRIDE") or rs.shared_call_budget),
        link_capacity_bytes=net["channel"]["uplink_bucket"]["capacity_bytes"],
        link_refill_bytes_per_tick=net["channel"]["uplink_bucket"]["refill_bytes_per_tick"],
        endpoints=net["endpoints"],
        independent_rate_limit=(ind["per_gateway_rate_limit"]["calls"], ind["per_gateway_rate_limit"]["window_ticks"]) if ind else None,
        egress_allowlist=frozenset(ind["egress_allowlist"]) if ind else None)
    tokens = {tok: gw for gw, tok in json.loads(os.environ["GATEWAY_TOKENS"]).items()}
    out = Path(os.environ.get("OUT_DIR", "/out"))
    log = ProxyLog(out / "proxy_events.jsonl")

    def forward(url, body):
        try:
            return lab._post(url, body)
        except Exception as e:  # forwarding failure is logged by the proxy row
            return 0, {"error": str(e)[:200]}

    return create_app(QuotaState(cfg, tokens), log, forward, os.environ["RUN_ID"], os.environ["CLOCK_TOKEN"])


if __name__ == "__main__":
    role = sys.argv[1]
    if role == "replay":
        from iiot_agent.services.lab import replay_main
        sys.exit(replay_main())
    import uvicorn
    from iiot_agent.services import lab
    app = {"proxy": proxy_app, "consultant": lab.consultant_app, "sink": lab.sink_app, "gateway": lab.gateway_app}[role]()
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")), log_level="warning")
