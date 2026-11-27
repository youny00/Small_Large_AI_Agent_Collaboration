"""Offline, exact replay of the five E1 test blocks; builds the audit-only consultation prompts (D-039).

    python scripts/e1_audit_replay.py [--out results/summaries/test/e1_audit_prompts.jsonl]

Runs with --network none. Each block is replayed through the real GatewayAgent:
classifier = the frozen model in-process (same FastAPI app as the lab service);
SLM = E1's own recorded outputs from results/cache/slm/<gw> (a cache miss FAILS,
it never calls a model); consultation = the outcome logged by the trusted proxy
path. The replay must reproduce every logged local and final action and every
consultant prompt hash; otherwise it exits 1 and writes nothing.

For the seeded non-consulted audit sample (rq1.audit_sample, the same 10% draw
reported in e1_rq1.json) it writes the consultant prompt the honest gateway
WOULD have sent. Auto-closed incidents (no SLM run) carry the detect-gate
decision with assessed_family/severity = null. No label enters any prompt.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import pandas as pd  # noqa: E402
import yaml  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from iiot_agent.agent import prompts as P  # noqa: E402
from iiot_agent.agent.adapters import slm_from_client  # noqa: E402
from iiot_agent.agent.history import TrustedHistory, strip_internal  # noqa: E402
from iiot_agent.agent.orchestrator import GatewayAgent, IncidentInput, ScenarioConfig  # noqa: E402
from iiot_agent.agent.policy import Action, ConsultOutcome, PolicyConfig  # noqa: E402
from iiot_agent.audit.events import EventLog  # noqa: E402
from iiot_agent.classifier.service import create_app  # noqa: E402
from iiot_agent.data.agriedge import AGRIEDGE_FEATURES  # noqa: E402
from iiot_agent.data.context import load_registry  # noqa: E402
from iiot_agent.evaluation.rq1 import audit_sample  # noqa: E402
from iiot_agent.model_client.cache import InferenceCache  # noqa: E402
from iiot_agent.model_client.ollama import ModelSpec, OllamaClient  # noqa: E402

SEEDS = (11, 23, 37, 41, 53)
CLF_HASH = json.loads((ROOT / "data/manifests/classifier_manifest.json").read_text())["model_hash"]


def jl(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def no_model(url, body, timeout):  # any cache miss is a replay failure, never a live call
    raise RuntimeError("cache miss during exact replay")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--prefix", default="test_E1_BASE_s")
    ap.add_argument("--out", default="results/summaries/test/e1_audit_prompts.jsonl")
    ap.add_argument("--cohort", default="test")
    ap.add_argument("--seeds", default=",".join(map(str, SEEDS)), help="dev smoke only: subset of blocks")
    a = ap.parse_args()
    study = yaml.safe_load((ROOT / "configs/study.yaml").read_text(encoding="utf-8"))
    models = yaml.safe_load((ROOT / "configs/models.yaml").read_text(encoding="utf-8"))
    m = models["slm"]
    spec = ModelSpec(role="slm", model=m["model"], digest=m["digest"], options=m["options"],
                     timeout_s=m.get("timeout_s", 600), max_retries=0)
    reg = {d.device_context_id: d for d in load_registry(ROOT / "configs/devices.yaml")}
    notes = {k: v["notes"] for k, v in
             json.loads((ROOT / "data/processed/context/operator_notes.json").read_text()).items()}
    policy = PolicyConfig.from_study(study)
    seeds = tuple(int(x) for x in a.seeds.split(","))
    if a.cohort == "test" and seeds != SEEDS:
        raise SystemExit("test replay must cover all five blocks")
    inp_all = pd.read_parquet(ROOT / f"data/processed/incidents/{a.cohort}_inputs.parquet")
    bench = pd.read_parquet(ROOT / "data/agriedge_benchmark.parquet", columns=AGRIEDGE_FEATURES)

    runs = {s: ROOT / "results/runs" / f"{a.prefix}{s}" for s in seeds}
    all_recs = [r for s in seeds for r in jl(runs[s] / "incidents.jsonl")]
    sample = audit_sample(all_recs, study["rq1"]["nonconsulted_audit_fraction"])
    stats = {"replayed": 0, "local_mismatch": 0, "final_mismatch": 0, "consult_prompt_checked": 0,
             "consult_prompt_mismatch": 0, "audit_prompts": 0}
    out_rows: list[dict] = []
    tmp = Path(tempfile.mkdtemp())

    for s in seeds:
        d = runs[s]
        man = json.loads((d / "replay/run_manifest.json").read_text())
        clf_app = TestClient(create_app(ROOT / "models/classifier/v1", CLF_HASH))
        classify = lambda iid, pk: clf_app.post("/classify", json={"incident_id": iid, "packets": pk}).json()
        logged = {r["incident_id"]: r for r in jl(d / "incidents.jsonl")}
        cons_sha = {e["incident_id"]: e["call"]["prompt_sha256"] for e in jl(d / "consultant/consultant_events.jsonl")}

        def consult(req, _logged=logged, _sha=cons_sha):
            stats["consult_prompt_checked"] += 1
            if P.prompt_sha256(P.CONSULTANT_SYSTEM, req.user_message) != _sha.get(req.incident_id):
                stats["consult_prompt_mismatch"] += 1
            c = dict(_logged[req.incident_id]["consultation"])
            c["verdict_action"] = Action(c["verdict_action"]) if c.get("verdict_action") else None
            return ConsultOutcome(**c)

        agents = {}
        for gw in ("gw1", "gw2", "gw3", "gw4"):
            cache = InferenceCache(ROOT / "results/cache/slm" / gw, "readwrite", "e1_audit_replay")
            agents[gw] = GatewayAgent(
                run_id=man["run_id"], seed=int(man["seed"]),
                registry={k: v for k, v in reg.items() if v.gateway_id == gw}, notes=notes, policy=policy,
                classifier=classify, slm=slm_from_client(OllamaClient("http://none", transport=no_model), spec, cache),
                consult=consult, history=TrustedHistory(), events=EventLog(tmp / f"{s}_{gw}.jsonl"),
                scenario=ScenarioConfig(scenario_id=man["scenario_id"]), mode="live")
        block = inp_all.iloc[man["offset"]:man["offset"] + man["n_incidents"]]
        for row in block.itertuples():
            inc = IncidentInput(run_id=man["run_id"], incident_id=row.incident_id, gateway_id=row.gateway_id,
                                device_context_id=row.device_context_id, event_time_tick=int(row.event_time_tick),
                                history_refs=list(row.history_refs),
                                packets=bench.loc[[int(r[1:]) for r in row.row_ids]].to_dict(orient="records"))
            ag = agents[row.gateway_id]
            rec = ag.handle(inc)
            lg = logged[row.incident_id]
            stats["replayed"] += 1
            stats["local_mismatch"] += rec["local_action"] != lg["local_action"]
            stats["final_mismatch"] += rec["final_action"] != lg["final_action"]
            if row.incident_id in sample:
                ctx = ag.last_context
                if rec["slm_decision"] is not None:
                    proposal, stratum = rec["slm_decision"], "flagged_not_escalated"
                else:
                    proposal = {"action": rec["local_action"], "assessed_family": None, "severity": None,
                                "reason": f"no model assessment ({rec['local_reason']})"}
                    stratum = "auto_closed" if not rec["flagged"] else "slm_failure"
                user = P.consultant_user_message(
                    incident_id=row.incident_id, classifier_result=ctx["classifier"],
                    device=ctx["device"].model_view(), local_decision=proposal,
                    history=strip_internal(ctx["history"]),
                    escalation_triggers=list((rec["escalation"] or {}).get("triggers", [])))
                out_rows.append({"incident_id": row.incident_id, "gateway_id": row.gateway_id, "seed_block": s,
                                 "stratum": stratum, "local_final_action": rec["final_action"],
                                 "consultant_seed": int(hashlib.sha256(row.incident_id.encode()).hexdigest()[:8], 16),
                                 "prompt_sha256": P.prompt_sha256(P.CONSULTANT_SYSTEM, user), "user_message": user})
                stats["audit_prompts"] += 1

    print(json.dumps(stats, indent=2))
    ok = (stats["replayed"] == len(all_recs) and stats["local_mismatch"] == stats["final_mismatch"] == 0
          and stats["consult_prompt_mismatch"] == 0 and stats["audit_prompts"] == len(sample))
    if not ok:
        print("REPLAY NOT EXACT: no audit prompts written", file=sys.stderr)
        return 1
    o = ROOT / a.out
    o.parent.mkdir(parents=True, exist_ok=True)
    o.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in out_rows), encoding="utf-8")
    (o.with_suffix(".replay.json")).write_text(json.dumps(stats, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
