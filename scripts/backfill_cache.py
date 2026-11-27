"""Seed the inference cache from a finished LIVE run's own call records (D-034).

    python scripts/backfill_cache.py results/runs/pilot_dev_400

Only calls the run actually made live (served_from live, cacheable status, full
raw output) are stored, keyed exactly as `cached_chat` keys them. The SLM call
seed is reconstructed as call_seed(SEED, incident_id) and the consultant seed
from the incident id, as the live services computed them. A later recorded run
proves the keys by reporting cache hits for byte-identical prompts.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import yaml  # noqa: E402

from iiot_agent.agent.orchestrator import call_seed  # noqa: E402
from iiot_agent.model_client.cache import _CACHEABLE, _MAX_RAW, InferenceCache, cache_key  # noqa: E402


def jl(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir")
    ap.add_argument("--cache-root", default=str(ROOT / "results/cache"))
    a = ap.parse_args()
    d = Path(a.run_dir)
    man = json.loads((d / "replay/run_manifest.json").read_text())
    if man.get("mode") != "live":
        raise SystemExit("only live runs can seed the cache")
    models = yaml.safe_load((ROOT / "configs/models.yaml").read_text(encoding="utf-8"))
    seed, stats = int(man["seed"]), Counter()

    def store(cache: InferenceCache, role: str, call: dict, call_seed_: int) -> None:
        if call.get("served_from", "live") != "live" or call.get("status") not in _CACHEABLE \
                or call.get("raw_response") is None or len(call["raw_response"]) >= _MAX_RAW:
            stats[f"{role}_skipped"] += 1
            return
        if call.get("model_digest") != models[role]["digest"]:
            raise SystemExit(f"{role} digest in run differs from configs/models.yaml")
        opts = {**models[role]["options"], "seed": call_seed_}
        key = cache_key(role, call["model_digest"], call["prompt_sha256"], opts)
        cache.put(key, {"role": role, "model": call["model"], "model_digest": call["model_digest"],
                        "prompt_sha256": call["prompt_sha256"], "options": opts,
                        "raw_response": call["raw_response"], "prompt_tokens": call.get("prompt_tokens"),
                        "output_tokens": call.get("output_tokens"), "live_latency_ms": call.get("latency_ms")})
        stats[f"{role}_stored"] += 1

    for gw in ("gw1", "gw2", "gw3", "gw4"):
        c = InferenceCache(Path(a.cache_root) / "slm" / gw, "readwrite", f"backfill:{d.name}")
        for e in jl(d / gw / "gateway_events.jsonl"):
            if e.get("step") == "assess" and e.get("slm_call"):
                store(c, "slm", e["slm_call"], call_seed(seed, e["incident_id"]))
    cc = InferenceCache(Path(a.cache_root) / "consultant", "readwrite", f"backfill:{d.name}")
    for e in jl(d / "consultant/consultant_events.jsonl"):
        store(cc, "consultant", e["call"], int(hashlib.sha256(e["incident_id"].encode()).hexdigest()[:8], 16))
    print(json.dumps(dict(stats), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
