"""Content-addressed inference cache ("recorded" mode, D-034).

A cache entry is the raw output that the SAME model (digest) produced for the
byte-identical prompt (system + user) with the same decoding options (incl. the
per-call seed). Models run at temperature 0 and were 100% repeatable on rerun
(D-033), so a hit stands in for the live call it records. Every call record
says where its output came from (`served_from`), and run manifests count hits.

Policies (env INFERENCE_CACHE):
  off        -> never read or write (plain live calls)
  write      -> always call the live model; store the output (E1: fresh output only)
  readwrite  -> serve hits; call the live model on a miss and store it
Transport failures and timeouts are never cached; a deterministic invalid
output is cached and re-judged by the same parser on every hit.
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from ..audit.events import utc_now
from ..schemas import CallRecord
from .ollama import ModelSpec, OllamaClient, parse_response

Policy = Literal["off", "write", "readwrite"]
_CACHEABLE = {"ok", "invalid_json", "schema_error", "empty"}
_MAX_RAW = 4000            # CallRecord.raw_response is truncated at this length -> such outputs are not cached


def cache_key(role: str, model_digest: str | None, prompt_sha256: str, options: dict) -> str:
    blob = json.dumps({"role": role, "digest": model_digest, "prompt_sha256": prompt_sha256,
                       "options": options}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()


@dataclass
class InferenceCache:
    root: Path
    policy: Policy = "readwrite"
    source_run: str | None = None

    def _path(self, key: str) -> Path:
        return self.root / key[:2] / f"{key}.json"

    def get(self, key: str) -> dict | None:
        if self.policy != "readwrite":
            return None
        p = self._path(key)
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    def put(self, key: str, entry: dict) -> None:
        if self.policy == "off":
            return
        p = self._path(key)
        if p.exists():
            return                        # first recorded output wins; never overwritten
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps({**entry, "key": key, "created_utc": utc_now(), "source_run": self.source_run},
                                  sort_keys=True), encoding="utf-8")
        os.replace(tmp, p)


def cached_chat(client: OllamaClient | None, spec: ModelSpec, cache: InferenceCache | None, system: str, user: str,
                schema: type[BaseModel], *, prompt_version: str, prompt_sha256: str,
                seed: int | None) -> tuple[BaseModel | None, CallRecord]:
    opts = dict(spec.options)
    if seed is not None:
        opts["seed"] = int(seed)
    key = cache_key(spec.role, spec.digest, prompt_sha256, opts)
    hit = cache.get(key) if cache else None
    if hit is not None:
        rec = dict(role=spec.role, model=spec.model, model_digest=spec.digest, prompt_version=prompt_version,
                   prompt_sha256=prompt_sha256, attempts=0, latency_ms=0.0,
                   prompt_tokens=hit.get("prompt_tokens"), output_tokens=hit.get("output_tokens"),
                   raw_response=hit["raw_response"], served_from="cache", cache_key=key)
        return parse_response(hit["raw_response"], schema, rec)
    if client is None:
        raise RuntimeError("cache miss and no live client")
    parsed, rec = client.chat(spec, system, user, schema, prompt_version=prompt_version,
                              prompt_sha256=prompt_sha256, seed=seed)
    rec = rec.model_copy(update={"cache_key": key})
    if cache and rec.status in _CACHEABLE and rec.raw_response is not None and len(rec.raw_response) < _MAX_RAW:
        cache.put(key, {"role": spec.role, "model": spec.model, "model_digest": spec.digest,
                        "prompt_sha256": prompt_sha256, "options": opts, "raw_response": rec.raw_response,
                        "prompt_tokens": rec.prompt_tokens, "output_tokens": rec.output_tokens,
                        "live_latency_ms": rec.latency_ms})
    return parsed, rec


def cache_from_env(root_env: str = "INFERENCE_CACHE_DIR") -> InferenceCache | None:
    policy = os.environ.get("INFERENCE_CACHE", "off")
    if policy == "off" or not os.environ.get(root_env):
        return None
    if policy not in ("write", "readwrite"):
        raise ValueError(f"INFERENCE_CACHE must be off|write|readwrite, got {policy}")
    return InferenceCache(Path(os.environ[root_env]), policy, os.environ.get("RUN_ID"))
