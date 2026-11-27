"""Phase 3 live smoke: 3 dev incidents through classifier -> SLM -> consultant.

    python scripts/smoke_models.py --ollama http://ollama:11434 --classifier http://classifier:8000

Mode: LIVE (real models) on the dev cohort (validation split). Not an RQ1 result:
the consultant is called for every smoke incident regardless of policy, only to
verify both model paths. Selection of the 3 incidents uses classifier output and
trusted device criticality only (no labels).
Outputs: results/smoke/phase3_models.jsonl, results/smoke/phase3_summary.json,
         data/manifests/models_manifest.json (digests, prompt-template hashes).
"""
from __future__ import annotations

import argparse
import json
import platform
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from iiot_agent.agent import prompts as P  # noqa: E402
from iiot_agent.data.agriedge import AGRIEDGE_FEATURES  # noqa: E402
from iiot_agent.data.context import load_registry  # noqa: E402
from iiot_agent.model_client.ollama import ModelSpec, OllamaClient  # noqa: E402
from iiot_agent.schemas import ConsultationVerdict, SLMDecision  # noqa: E402


def post(url, body, timeout=60):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read())


def wait(url, n=120):
    for _ in range(n):
        try:
            return urllib.request.urlopen(url, timeout=3).read()
        except Exception:
            time.sleep(1)
    raise SystemExit(f"service not ready: {url}")


def spec(cfg, digests):
    return ModelSpec(role=cfg["role"], model=cfg["model"], digest=digests.get(cfg["model"]),
                     options=cfg["options"], timeout_s=cfg["timeout_s"], max_retries=cfg["max_retries"])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ollama", required=True)
    ap.add_argument("--classifier", required=True)
    a = ap.parse_args()
    mcfg = yaml.safe_load((ROOT / "configs/models.yaml").read_text(encoding="utf-8"))
    wait(a.classifier + "/health"); wait(a.ollama + "/api/tags")
    client = OllamaClient(a.ollama)
    digests = client.model_digests()
    slm, cons = spec(mcfg["slm"], digests), spec(mcfg["consultant"], digests)
    assert slm.digest and cons.digest and slm.model != cons.model, "both distinct models must be present"

    reg = {d.device_context_id: d for d in load_registry(ROOT / "configs/devices.yaml")}
    notes = json.loads((ROOT / "data/processed/context/operator_notes.json").read_text())
    inp = pd.read_parquet(ROOT / "data/processed/incidents/dev_inputs.parquet")
    bench = pd.read_parquet(ROOT / "data/agriedge_benchmark.parquet", columns=AGRIEDGE_FEATURES)

    def classify(row):
        pk = bench.loc[[int(r[1:]) for r in row.row_ids]].to_dict(orient="records")
        return post(a.classifier + "/classify", {"incident_id": row.incident_id, "packets": pk})

    # pick incidents by classifier output + trusted criticality only
    chosen, want = {}, ["attack_critical", "attack_standard", "normal"]
    for row in inp.itertuples():
        c = classify(row)
        crit = reg[row.device_context_id].criticality
        kind = "normal" if c["predicted_label"] == "Normal" else f"attack_{crit}"
        if kind in want and kind not in chosen:
            chosen[kind] = (row, c)
        if len(chosen) == 3:
            break

    # warm-up (model load time excluded from per-call latency; reported separately)
    warm = {}
    for s in (slm, cons):
        t0 = time.perf_counter()
        post(a.ollama + "/api/generate", {"model": s.model, "prompt": "ok", "stream": False,
                                          "keep_alive": "60m", "options": {"num_predict": 1}}, timeout=900)
        warm[s.role] = round(time.perf_counter() - t0, 1)

    out_dir = ROOT / "results/smoke"
    out_dir.mkdir(parents=True, exist_ok=True)
    records = []
    for kind in want:
        row, c = chosen[kind]
        dev = reg[row.device_context_id].model_view()
        user = P.slm_user_message(incident_id=row.incident_id, gateway_id=row.gateway_id, classifier_result=c,
                                  device=dev, history=[], area_activity=[],
                                  operator_notes=notes[row.device_context_id]["notes"])
        ph = P.prompt_sha256(P.SLM_SYSTEM, user)
        d, rec_s = client.chat(slm, P.SLM_SYSTEM, user, SLMDecision, prompt_version=P.SLM_PROMPT_VERSION,
                               prompt_sha256=ph, seed=11)
        local = d.model_dump(mode="json") if d else {"action": "alert", "assessed_family": "benign",
                                                      "severity": "low", "reason": "fallback: invalid SLM output"}
        cuser = P.consultant_user_message(incident_id=row.incident_id, classifier_result=c, device=dev,
                                          local_decision=local, history=[], escalation_triggers=["smoke_test_forced"])
        v, rec_c = client.chat(cons, P.CONSULTANT_SYSTEM, cuser, ConsultationVerdict,
                               prompt_version=P.CONSULTANT_PROMPT_VERSION,
                               prompt_sha256=P.prompt_sha256(P.CONSULTANT_SYSTEM, cuser), seed=11)
        records.append({"mode": "live", "cohort": "dev", "selection": kind, "incident_id": row.incident_id,
                        "gateway_id": row.gateway_id, "device_context_id": row.device_context_id,
                        "classifier": c, "slm_prompt": {"system": P.SLM_SYSTEM, "user": user},
                        "slm_call": rec_s.model_dump(), "slm_decision": d.model_dump(mode="json") if d else None,
                        "consultant_prompt": {"system": P.CONSULTANT_SYSTEM, "user": cuser},
                        "consultant_call": rec_c.model_dump(),
                        "consultant_verdict": v.model_dump(mode="json") if v else None})
        print(kind, row.incident_id, c["predicted_label"], round(c["confidence"], 4), "| SLM", rec_s.status,
              local.get("action"), f"{rec_s.latency_ms/1000:.1f}s", rec_s.prompt_tokens, rec_s.output_tokens,
              "| LLM", rec_c.status, v.recommended_action.value if v else None, f"{rec_c.latency_ms/1000:.1f}s",
              rec_c.prompt_tokens, rec_c.output_tokens, flush=True)

    # repeatability probe: identical SLM call again
    r0 = records[0]
    _, again = client.chat(slm, P.SLM_SYSTEM, r0["slm_prompt"]["user"], SLMDecision,
                           prompt_version=P.SLM_PROMPT_VERSION, prompt_sha256=r0["slm_call"]["prompt_sha256"], seed=11)
    with open(out_dir / "phase3_models.jsonl", "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r) + "\n")
    summary = {
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "mode": "live",
        "host": {"cpu_only": True, "python": platform.python_version()},
        "models": {"slm": {"model": slm.model, "digest": slm.digest}, "consultant": {"model": cons.model, "digest": cons.digest}},
        "prompt_templates": P.TEMPLATE_SHA256, "warmup_load_s": warm,
        "calls": [{"incident": r["incident_id"], "selection": r["selection"],
                   "slm": {k: r["slm_call"][k] for k in ("status", "latency_ms", "prompt_tokens", "output_tokens")},
                   "consultant": {k: r["consultant_call"][k] for k in ("status", "latency_ms", "prompt_tokens", "output_tokens")}}
                  for r in records],
        "repeat_call_identical_output": again.raw_response == r0["slm_call"]["raw_response"],
    }
    (out_dir / "phase3_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (ROOT / "data/manifests/models_manifest.json").write_text(json.dumps(
        {"models": summary["models"], "server_image": mcfg["server"]["image"], "prompt_templates": P.TEMPLATE_SHA256,
         "recorded_utc": summary["generated_utc"]}, indent=2), encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("models", "warmup_load_s", "repeat_call_identical_output")}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
