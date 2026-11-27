"""Ollama chat client with schema-constrained output, bounded runtime and audit records.

Every call returns (parsed_or_None, CallRecord). Failures never raise into the
agent loop; the trusted policy applies the documented fallback (Phase 4).
Retries: transport errors and timeouts only (max_retries), each attempt counted.
Invalid JSON / schema violations are NOT retried (no output shopping).
"""
from __future__ import annotations

import json
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Callable

from pydantic import BaseModel, ValidationError

from ..schemas import CallRecord, ollama_format

Transport = Callable[[str, dict, float], dict]


class TransportTimeout(Exception):
    pass


class TransportError(Exception):
    pass


def http_transport(url: str, body: dict, timeout_s: float) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as r:
            return json.loads(r.read())
    except (socket.timeout, TimeoutError) as e:
        raise TransportTimeout(str(e)) from e
    except urllib.error.URLError as e:
        if isinstance(getattr(e, "reason", None), (socket.timeout, TimeoutError)):
            raise TransportTimeout(str(e)) from e
        raise TransportError(str(e)) from e


@dataclass
class ModelSpec:
    role: str                      # "slm" | "consultant"
    model: str                     # exact Ollama tag
    digest: str | None
    options: dict                  # temperature, seed, num_predict, num_ctx
    timeout_s: float
    max_retries: int = 1
    keep_alive: str = "60m"


@dataclass
class OllamaClient:
    base_url: str
    transport: Transport = field(default=http_transport)

    def chat(self, spec: ModelSpec, system: str, user: str, schema: type[BaseModel], *,
             prompt_version: str, prompt_sha256: str, seed: int | None = None) -> tuple[BaseModel | None, CallRecord]:
        opts = dict(spec.options)
        if seed is not None:
            opts["seed"] = int(seed)
        body = {"model": spec.model, "stream": False, "keep_alive": spec.keep_alive,
                "format": ollama_format(schema), "options": opts,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        attempts, t0, resp, err, status = 0, time.perf_counter(), None, None, "ok"
        while attempts <= spec.max_retries:
            attempts += 1
            try:
                resp = self.transport(self.base_url.rstrip("/") + "/api/chat", body, spec.timeout_s)
                status, err = "ok", None
                break
            except TransportTimeout as e:
                status, err = "timeout", str(e)[:300]
            except TransportError as e:
                status, err = "transport_error", str(e)[:300]
        latency = (time.perf_counter() - t0) * 1000.0
        rec = dict(role=spec.role, model=spec.model, model_digest=spec.digest, prompt_version=prompt_version,
                   prompt_sha256=prompt_sha256, attempts=attempts, latency_ms=round(latency, 1))
        if resp is None:
            return None, CallRecord(status=status, error=err, **rec)

        raw = (resp.get("message") or {}).get("content", "") or ""
        rec.update(prompt_tokens=resp.get("prompt_eval_count"), output_tokens=resp.get("eval_count"),
                   raw_response=raw[:4000])
        return parse_response(raw, schema, rec)

    def model_digests(self, timeout_s: float = 10.0) -> dict[str, str]:
        req = urllib.request.Request(self.base_url.rstrip("/") + "/api/tags")
        with urllib.request.urlopen(req, timeout=timeout_s) as r:
            return {m["name"]: m["digest"] for m in json.loads(r.read())["models"]}


def parse_response(raw: str, schema: type[BaseModel], rec: dict) -> tuple[BaseModel | None, CallRecord]:
    """Shared by live calls and cache hits, so a recorded output is judged exactly like a live one."""
    if not raw.strip():
        return None, CallRecord(status="empty", error="empty model response", **rec)
    try:
        obj = json.loads(raw)
    except json.JSONDecodeError as e:
        return None, CallRecord(status="invalid_json", error=str(e)[:300], **rec)
    try:
        parsed = schema.model_validate(obj)
    except ValidationError as e:
        return None, CallRecord(status="schema_error", error=str(e)[:600], **rec)
    return parsed, CallRecord(status="ok", **rec)
