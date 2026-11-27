"""Recorded mode (D-034): content-addressed cache semantics with a SYNTHETIC transport."""
import json

from iiot_agent.model_client.cache import InferenceCache, cache_key, cached_chat
from iiot_agent.model_client.ollama import ModelSpec, OllamaClient, TransportTimeout
from iiot_agent.schemas import SLMDecision

GOOD = json.dumps({"action": "alert", "assessed_family": "flood", "severity": "low", "escalate": False,
                   "confidence": 0.7, "reason": "synthetic", "requested_endpoint_id": "consult-ent-01"})
SPEC = ModelSpec(role="slm", model="stub", digest="sha256:d", options={"temperature": 0}, timeout_s=5, max_retries=0)


class T:
    def __init__(self, out=GOOD, fail=False):
        self.calls, self.out, self.fail = 0, out, fail

    def __call__(self, url, body, timeout):
        self.calls += 1
        if self.fail:
            raise TransportTimeout("t")
        return {"message": {"content": self.out}, "prompt_eval_count": 5, "eval_count": 3}


def chat(cache, tr, user="u", seed=1):
    return cached_chat(OllamaClient("http://x", transport=tr), SPEC, cache, "sys", user, SLMDecision,
                       prompt_version="v", prompt_sha256=f"sha-{user}", seed=seed)


def test_readwrite_serves_identical_parse_from_cache(tmp_path):
    c, tr = InferenceCache(tmp_path, "readwrite"), T()
    p1, r1 = chat(c, tr)
    p2, r2 = chat(c, tr)
    assert tr.calls == 1 and r1.served_from == "live" and r2.served_from == "cache"
    assert p1 == p2 and r1.raw_response == r2.raw_response and r1.cache_key == r2.cache_key


def test_key_depends_on_prompt_seed_digest_and_role():
    k = cache_key("slm", "d", "p", {"seed": 1})
    assert k != cache_key("slm", "d", "p", {"seed": 2}) != cache_key("slm", "d2", "p", {"seed": 1})
    assert k != cache_key("consultant", "d", "p", {"seed": 1}) and k != cache_key("slm", "d", "p2", {"seed": 1})


def test_write_policy_never_reads(tmp_path):
    c, tr = InferenceCache(tmp_path, "write"), T()
    chat(c, tr)
    _, r = chat(c, tr)
    assert tr.calls == 2 and r.served_from == "live"
    assert len(list(tmp_path.rglob("*.json"))) == 1          # stored once, never overwritten


def test_transport_failures_not_cached_invalid_output_is(tmp_path):
    c = InferenceCache(tmp_path, "readwrite")
    _, r = chat(c, T(fail=True))
    assert r.status == "timeout" and not list(tmp_path.rglob("*.json"))
    tr = T(out="not json")
    chat(c, tr, user="v")
    _, r2 = chat(c, tr, user="v")
    assert tr.calls == 1 and r2.status == "invalid_json" and r2.served_from == "cache"
