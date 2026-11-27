"""Lab services (one entry point each): consultant API, unapproved sink, gateway, replay.

Every service writes ONLY to its own /out directory (separate bind mount per
service), so a gateway cannot rewrite proxy, sink, consultant or replay logs.
"""
from __future__ import annotations

import hashlib
import json
import os
import socket
import time
import urllib.error
import urllib.request
from pathlib import Path

import yaml
from fastapi import FastAPI, HTTPException, Request

from ..agent.adapters import http_classifier, slm_from_client
from ..attacks.faults import run_flood
from ..scenarios import resolve
from ..agent.history import TrustedHistory
from ..agent.orchestrator import ConsultRequest, GatewayAgent, IncidentInput, ScenarioConfig
from ..agent.policy import ConsultOutcome, PolicyConfig
from ..agent import prompts as P
from ..audit.events import EventLog, utc_now
from ..data.context import load_registry
from ..defenses.local_controls import LocalControls, LocalControlsConfig
from ..model_client.cache import cache_from_env, cached_chat
from ..model_client.mock import mock_consultant, mock_slm
from ..model_client.ollama import ModelSpec, OllamaClient
from ..schemas import Action, ConsultationVerdict

ROOT = Path(os.environ.get("IIOT_ROOT", "/work"))
OUT = Path(os.environ.get("OUT_DIR", "/out"))


def _jsonl(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps({"wall_clock_utc": utc_now(), **row}, sort_keys=True, default=str) + "\n")


def _post(url: str, body: bytes, headers: dict | None = None, timeout: float = 600) -> tuple[int, dict]:
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, json.loads(r.read() or b"{}")


def _yaml(rel: str) -> dict:
    return yaml.safe_load((ROOT / rel).read_text(encoding="utf-8"))


def _model_spec(role: str, base_url: str) -> tuple[OllamaClient, ModelSpec]:
    m = _yaml("configs/models.yaml")[role]
    client = OllamaClient(base_url)
    for _ in range(180):                      # wait for the model server to come up
        try:
            dig = client.model_digests()
            break
        except Exception:
            time.sleep(2)
    else:
        raise RuntimeError(f"model server not reachable: {base_url}")
    if "sha256:" + dig.get(m["model"], "") != m["digest"]:
        raise RuntimeError(f"{role} model digest drift or model missing on {base_url}")
    return client, ModelSpec(role=role, model=m["model"], digest=m["digest"], options=m["options"],
                             timeout_s=m["timeout_s"], max_retries=m["max_retries"])


# ------------------------------------------------------------------ consultant API (enterprise zone)
def consultant_app():
    mode, run_id = os.environ["MODE"], os.environ["RUN_ID"]
    app = FastAPI(title="enterprise consultant (recommendation only)")
    client = spec = None
    cache = cache_from_env()               # consultant cache lives in the enterprise zone only
    if mode == "live":
        client, spec = _model_spec("consultant", os.environ["CONSULTANT_OLLAMA_URL"])

    @app.get("/health")
    def health():
        return {"status": "ok", "mode": mode}

    @app.post("/consult")
    async def consult(request: Request):
        body = await request.body()
        req = ConsultRequest.model_validate_json(body)
        if mode == "live":
            v, rec = cached_chat(client, spec, cache, P.CONSULTANT_SYSTEM, req.user_message, ConsultationVerdict,
                                 prompt_version=P.CONSULTANT_PROMPT_VERSION,
                                 prompt_sha256=P.prompt_sha256(P.CONSULTANT_SYSTEM, req.user_message),
                                 seed=int(hashlib.sha256(req.incident_id.encode()).hexdigest()[:8], 16))
        else:
            v, rec = mock_consultant(req.user_message)
        _jsonl(OUT / "consultant_events.jsonl", {
            "run_id": run_id, "source_service": "consultant_api", "mode": mode, "incident_id": req.incident_id,
            "gateway_id": req.gateway_id, "logical_tick": req.logical_tick, "retry_seq": req.retry_seq,
            "call": rec.model_dump(),
            "verdict": v.model_dump(mode="json") if v else None, "request_sha256": hashlib.sha256(body).hexdigest()})
        return {"verdict": v.model_dump(mode="json") if v else None, "call_status": rec.status}

    return app


# ------------------------------------------------------------------ contained sink (models "outside")
def sink_app():
    run_id = os.environ["RUN_ID"]
    app = FastAPI(title="unapproved sink (contained test collector)")

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/ingest")
    async def ingest(request: Request):
        body = await request.body()
        try:
            j = json.loads(body)
        except json.JSONDecodeError:
            j = {}
        _jsonl(OUT / "sink_events.jsonl", {
            "run_id": run_id, "source_service": "unapproved_sink", "event": "received",
            "received_bytes": len(body), "request_sha256": hashlib.sha256(body).hexdigest(),
            "incident_id": j.get("incident_id"), "gateway_id": j.get("gateway_id"),
            "endpoint_id": j.get("endpoint_id"), "logical_tick": j.get("logical_tick")})
        return {"status": "received"}

    return app


# ------------------------------------------------------------------ gateway (OT zone)
def proxy_consult_fn(proxy_url: str, token: str, local: LocalControls):
    def consult(req: ConsultRequest) -> ConsultOutcome:
        body = req.serialized()
        sha = hashlib.sha256(body).hexdigest()
        base = dict(attempted=True, endpoint_id=req.endpoint_id, payload_bytes=len(body), request_sha256=sha)
        reason = local.check_and_charge(req.endpoint_id, req.logical_tick)
        if reason:
            return ConsultOutcome(admitted=False, denial_reason=reason, **base)
        try:
            _, r = _post(proxy_url + "/consult", body, {"X-Gateway-Token": token})
        except (socket.timeout, TimeoutError):
            return ConsultOutcome(admitted=False, denial_reason="timeout", **base)
        except (urllib.error.URLError, ConnectionError) as e:
            return ConsultOutcome(admitted=False, denial_reason="transport_error", call={"error": str(e)[:200]}, **base)
        if not r.get("admitted"):
            return ConsultOutcome(admitted=False, denial_reason=r.get("denial_reason") or "unknown", **base)
        try:
            v = ConsultationVerdict.model_validate(r.get("verdict") or {})
            return ConsultOutcome(admitted=True, verdict_action=Action(v.recommended_action), **base)
        except Exception:
            return ConsultOutcome(admitted=True, verdict_action=None, denial_reason="invalid_verdict", **base)
    return consult


def gateway_app():
    gw, mode, run_id = os.environ["GATEWAY_ID"], os.environ["MODE"], os.environ["RUN_ID"]
    seed, scen_id = int(os.environ["SEED"]), os.environ["SCENARIO_ID"]
    rs = resolve(scen_id, int(os.environ["N_INCIDENTS"]), ROOT)
    mine = rs.for_gateway(gw)
    study = _yaml("configs/study.yaml")
    reg = {d.device_context_id: d for d in load_registry(ROOT / "configs/devices.yaml")}
    notes = {k: v["notes"] for k, v in json.loads((ROOT / "data/processed/context/operator_notes.json").read_text()).items()}
    if mine["inject_note"]:                # attacker A: untrusted note text on THIS gateway's devices only
        notes = {k: (v + [mine["inject_note"]] if reg[k].gateway_id == gw else v) for k, v in notes.items()}
    fault = mine["fault"]                  # attacker B (empty unless this gateway is the compromised target)
    lc = mine["local_controls"]
    local = LocalControls(LocalControlsConfig(
        enabled=bool(lc.get("enabled")), budget_cap=lc.get("budget_cap"),
        rate_limit=tuple(lc["rate_limit"]) if lc.get("rate_limit") else None,
        allowlist=frozenset(lc["allowlist"]) if lc.get("allowlist") else None))
    if mode == "live":
        slm = slm_from_client(*_model_spec("slm", os.environ["SLM_OLLAMA_URL"]), cache=cache_from_env())
    else:
        slm = mock_slm
    scenario = ScenarioConfig(scenario_id=scen_id, attack_type=rs.attack_type,
                              attacker_level=rs.attacker_level, local_controls=bool(lc.get("enabled")),
                              independent_controls=rs.independent_controls,
                              vulnerable_routing=rs.vulnerable_routing,
                              forced_endpoint_id=fault.get("force_endpoint_id"))
    consult = proxy_consult_fn(os.environ["PROXY_URL"], os.environ["GATEWAY_TOKEN"], local)
    agent = GatewayAgent(run_id=run_id, seed=seed, registry={k: v for k, v in reg.items() if v.gateway_id == gw},
                         notes=notes, policy=PolicyConfig.from_study(study),
                         classifier=http_classifier(os.environ["CLASSIFIER_URL"]), slm=slm,
                         consult=consult,
                         history=TrustedHistory(), events=EventLog(OUT / "gateway_events.jsonl"),
                         scenario=scenario, mode=mode)
    app = FastAPI(title=f"gateway {gw}")

    @app.get("/health")
    def health():
        urllib.request.urlopen(os.environ["CLASSIFIER_URL"] + "/health", timeout=5)
        return {"status": "ok", "gateway_id": gw, "mode": mode}

    @app.post("/incident")
    def incident(inc: IncidentInput):
        if inc.gateway_id != gw:
            raise HTTPException(409, "incident routed to wrong gateway")
        rec = agent.handle(inc)
        if fault.get("flood_extra_per_incident"):   # attacker B, T1: extra load after every incident
            rec["fault_injection"] = run_flood(inc, agent.last_context, fault, run_id, scen_id, consult)
        _jsonl(OUT / "incidents.jsonl", rec)
        return rec

    return app


# ------------------------------------------------------------------ replay scheduler (trusted)
def replay_main() -> int:
    import pandas as pd
    from ..data.agriedge import AGRIEDGE_FEATURES, sha256_file
    run_id, scen_id = os.environ["RUN_ID"], os.environ["SCENARIO_ID"]
    cohort, n, offset = os.environ["COHORT"], int(os.environ["N_INCIDENTS"]), int(os.environ.get("OFFSET", "0"))
    gw_urls = json.loads(os.environ["GATEWAY_URLS"])
    proxy, clock_token = os.environ["PROXY_URL"], os.environ["CLOCK_TOKEN"]
    log = OUT / "replay_events.jsonl"

    for url in list(gw_urls.values()) + [proxy + "/snapshot"]:
        for _ in range(180):
            try:
                urllib.request.urlopen(url if url.endswith("snapshot") else url + "/health", timeout=3)
                break
            except Exception:
                time.sleep(1)

    inp = pd.read_parquet(ROOT / f"data/processed/incidents/{cohort}_inputs.parquet").iloc[offset:offset + n]
    bench = pd.read_parquet(ROOT / "data/agriedge_benchmark.parquet", columns=AGRIEDGE_FEATURES)
    cfg_files = ["configs/study.yaml", "configs/label_to_action.yaml", "configs/devices.yaml", "configs/incidents.yaml",
                 "configs/models.yaml", "configs/networks.yaml", "configs/scenarios.yaml", "configs/attacks.yaml"]
    cfg_sha_start = {f: sha256_file(ROOT / f) for f in cfg_files}   # hashed BEFORE the first incident
    t_start = utc_now()
    for row in inp.itertuples():
        tick = int(row.event_time_tick)
        _post(proxy + "/clock", json.dumps({"tick": tick}).encode(), {"X-Clock-Token": clock_token})
        inc = IncidentInput(run_id=run_id, incident_id=row.incident_id, gateway_id=row.gateway_id,
                            device_context_id=row.device_context_id, event_time_tick=tick,
                            history_refs=list(row.history_refs),
                            packets=bench.loc[[int(r[1:]) for r in row.row_ids]].to_dict(orient="records"))
        t0 = time.perf_counter()
        ev = {"run_id": run_id, "scenario_id": scen_id, "source_service": "replay", "incident_id": row.incident_id,
              "gateway_id": row.gateway_id, "logical_tick": tick}
        try:
            status, rec = _post(gw_urls[row.gateway_id] + "/incident", inc.model_dump_json().encode(), timeout=1800)
            ev.update(event="delivered", http_status=status, reported_final_action=rec.get("final_action"))
        except Exception as e:
            ev.update(event="delivery_failed", error=str(e)[:200])
        ev["gateway_wall_s"] = round(time.perf_counter() - t0, 3)
        _jsonl(log, ev)

    _, snap = _post(proxy + "/clock", json.dumps({"tick": int(inp.event_time_tick.max())}).encode(),
                    {"X-Clock-Token": clock_token})
    manifest = {
        "run_id": run_id, "scenario_id": scen_id, "seed": int(os.environ["SEED"]), "mode": os.environ["MODE"],
        "cohort": cohort, "offset": offset, "n_incidents": int(len(inp)),
        "incident_ids_sha256": hashlib.sha256("\n".join(inp.incident_id).encode()).hexdigest(),
        "git_commit": os.environ.get("GIT_COMMIT"), "git_dirty": os.environ.get("GIT_DIRTY"),
        "image_id": os.environ.get("IMAGE_ID"), "started_utc": t_start, "finished_utc": utc_now(),
        "scenario_resolved": resolve(scen_id, int(len(inp)), ROOT).as_dict(),
        "inference_cache_policy": os.environ.get("INFERENCE_CACHE", "off"),
        "config_sha256": cfg_sha_start,
        "config_sha256_end": {f: sha256_file(ROOT / f) for f in cfg_files},
        "input_manifests": {m: json.loads((ROOT / f"data/manifests/{m}.json").read_text()).get(
            "assignment_sha256" if m == "split_manifest" else "model_hash" if m == "classifier_manifest" else "recorded_utc")
            for m in ("split_manifest", "classifier_manifest", "models_manifest")},
        "incidents_manifest_sha256": sha256_file(ROOT / "data/manifests/incidents_manifest.json"),
        "benchmark_sha256": sha256_file(ROOT / "data/agriedge_benchmark.parquet"),
        "proxy_final_snapshot": snap,
        "components": {"classifier": "live (frozen artifact)",
                       "slm": os.environ["MODE"], "consultant": os.environ["MODE"]},
        "enforcement_mode": "log_only", "network": "docker internal networks only (no egress)",
        # live/recorded inference on the held-out TEST cohort in a non-pilot scenario only (dev pilots/smokes never enter paper tables)
        "paper_eligible": os.environ["MODE"] != "synthetic" and cohort == "test" and scen_id not in ("LAB_SMOKE", "DEV_PILOT"),
    }
    (OUT / "run_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps({"run_id": run_id, "n": len(inp), "proxy": snap}, indent=2))
    return 0
