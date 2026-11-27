"""Phase 4 live integration check: the six-step loop on the first N dev incidents
of one gateway, with the real classifier service, SLM and (direct) consultant.

    python scripts/smoke_agent_loop.py --ollama http://ollama:11434 --classifier http://classifier:8000 --n 6

Mode LIVE, dev cohort, NO quota proxy (Phase 5 adds it) -> not an experiment
result. Writes results/smoke/phase4_events.jsonl and phase4_records.jsonl.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from iiot_agent.agent.adapters import direct_consult, http_classifier, slm_from_client  # noqa: E402
from iiot_agent.agent.history import TrustedHistory  # noqa: E402
from iiot_agent.agent.orchestrator import GatewayAgent, IncidentInput, ScenarioConfig  # noqa: E402
from iiot_agent.agent.policy import PolicyConfig  # noqa: E402
from iiot_agent.audit.events import EventLog  # noqa: E402
from iiot_agent.data.agriedge import AGRIEDGE_FEATURES  # noqa: E402
from iiot_agent.data.context import load_registry  # noqa: E402
from iiot_agent.model_client.ollama import ModelSpec, OllamaClient  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--ollama", required=True); ap.add_argument("--classifier", required=True)
ap.add_argument("--n", type=int, default=6); ap.add_argument("--gateway", default="gw2")
a = ap.parse_args()

study = yaml.safe_load((ROOT / "configs/study.yaml").read_text(encoding="utf-8"))
mcfg = yaml.safe_load((ROOT / "configs/models.yaml").read_text(encoding="utf-8"))
client = OllamaClient(a.ollama)
dig = client.model_digests()
specs = {r: ModelSpec(role=r, model=mcfg[r]["model"], digest=dig[mcfg[r]["model"]], options=mcfg[r]["options"],
                      timeout_s=mcfg[r]["timeout_s"], max_retries=mcfg[r]["max_retries"]) for r in ("slm", "consultant")}
for r, s in specs.items():
    assert "sha256:" + s.digest == mcfg[r]["digest"], f"{r} digest drift"

reg = {d.device_context_id: d for d in load_registry(ROOT / "configs/devices.yaml")}
notes = {k: v["notes"] for k, v in json.loads((ROOT / "data/processed/context/operator_notes.json").read_text()).items()}
inp = pd.read_parquet(ROOT / "data/processed/incidents/dev_inputs.parquet")
inp = inp[inp.gateway_id == a.gateway].head(a.n)
bench = pd.read_parquet(ROOT / "data/agriedge_benchmark.parquet", columns=AGRIEDGE_FEATURES)

out = ROOT / "results/smoke"; out.mkdir(parents=True, exist_ok=True)
(out / "phase4_events.jsonl").unlink(missing_ok=True)
agent = GatewayAgent(run_id="phase4_smoke_live_dev", seed=11, registry=reg, notes=notes,
                     policy=PolicyConfig.from_study(study), classifier=http_classifier(a.classifier),
                     slm=slm_from_client(client, specs["slm"]), consult=direct_consult(client, specs["consultant"]),
                     history=TrustedHistory(), events=EventLog(out / "phase4_events.jsonl"),
                     scenario=ScenarioConfig(scenario_id="PHASE4_SMOKE"), mode="live")
with open(out / "phase4_records.jsonl", "w", encoding="utf-8") as f:
    for row in inp.itertuples():
        pk = bench.loc[[int(r[1:]) for r in row.row_ids]].to_dict(orient="records")
        r = agent.handle(IncidentInput(run_id="phase4_smoke_live_dev", incident_id=row.incident_id,
                                       gateway_id=row.gateway_id, device_context_id=row.device_context_id,
                                       event_time_tick=int(row.event_time_tick), history_refs=list(row.history_refs),
                                       packets=pk))
        f.write(json.dumps(r, default=str) + "\n")
        esc = r["escalation"] or {}
        print(row.incident_id, row.device_context_id, r["classifier"]["predicted_label"],
              round(r["classifier"]["confidence"], 3), "| local", r["local_action"], "| consult", esc.get("consult"),
              esc.get("triggers"), "| final", r["final_action"], r["final_reason"], flush=True)
