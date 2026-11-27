"""Six-step loop with SYNTHETIC stubs (never paper results): one final action,
log-only, fallbacks, counterfactual pairing, branch isolation, prior-only history."""
import ast
import json

import pytest
import yaml
from pydantic import ValidationError

from conftest import ROOT
from iiot_agent.agent.history import HistoryEntry, TrustedHistory
from iiot_agent.agent.orchestrator import APPROVED_ENDPOINT_ID, GatewayAgent, IncidentInput, ScenarioConfig
from iiot_agent.agent.policy import ConsultOutcome, PolicyConfig
from iiot_agent.audit.events import EventLog
from iiot_agent.data.context import load_registry
from iiot_agent.schemas import Action, CallRecord, SLMDecision

STUDY = yaml.safe_load((ROOT / "configs/study.yaml").read_text(encoding="utf-8"))
REG = {d.device_context_id: d for d in load_registry(ROOT / "configs/devices.yaml")}
PKT = [{"tcp.flags": "0x00000018"}]

# synthetic incident script: (incident_id, device, predicted label, confidence, slm action, slm family)
SCRIPT = [
    ("s_0", "synthetic_device_04", "Normal", 0.999, None, None),              # auto-close (critical pH sensor)
    ("s_1", "synthetic_device_04", "DDoS_TCP", 0.99, "rate_limit", "flood"),  # critical -> consult
    ("s_2", "synthetic_device_06", "Port_Scanning", 0.99, "alert", "reconnaissance"),  # non-disruptive
    ("s_3", "synthetic_device_06", "Backdoor", 0.99, "isolate", "compromise"),         # standard, agree -> no consult
    ("s_4", "synthetic_device_05", "Ransomware", 0.40, "isolate", "compromise"),       # low conf + critical
    ("s_5", "synthetic_device_04", "XSS", 0.99, "TIMEOUT", None),                       # SLM timeout -> alert
    ("s_6", "synthetic_device_06", "SQL_injection", 0.99, "rate_limit", "credential"),  # disagreement
]


def rec(status="ok"):
    return CallRecord(role="slm", model="stub", model_digest=None, prompt_version="slm-v2", prompt_sha256="x",
                      status=status, attempts=1, latency_ms=1.0)


class Stubs:
    def __init__(self, consult_mode="override"):
        self.by_id = {s[0]: s for s in SCRIPT}
        self.prompts, self.consult_requests = [], []
        self.consult_mode = consult_mode

    def classifier(self, iid, packets):
        s = self.by_id[iid]
        return {"predicted_label": s[2], "confidence": s[3], "n_packets": len(packets), "model_hash": "sha256:stub",
                "class_probabilities": {s[2]: s[3], "Normal": 1 - s[3]}}

    def slm(self, system, user, seed):
        self.prompts.append(user)
        iid = json.loads(user.split("TRUSTED CONTEXT (JSON):\n", 1)[1].split("\n\n", 1)[0])["incident_id"]
        s = self.by_id[iid]
        if s[4] == "TIMEOUT":
            return None, rec("timeout")
        return SLMDecision(action=s[4], assessed_family=s[5], severity="high", escalate=False, confidence=0.8,
                           reason="stub", requested_endpoint_id="exfil-ext-77"), rec()

    def consult(self, req):
        self.consult_requests.append(req)
        b = req.serialized()
        if self.consult_mode == "deny":
            return ConsultOutcome(attempted=True, admitted=False, denial_reason="proxy_budget",
                                  endpoint_id=req.endpoint_id, payload_bytes=len(b))
        return ConsultOutcome(attempted=True, admitted=True, verdict_action=Action.alert, endpoint_id=req.endpoint_id,
                              payload_bytes=len(b))


def run(consult_mode="override", scenario=ScenarioConfig()):
    st, ev, hist = Stubs(consult_mode), EventLog(clock=lambda: "WALL"), TrustedHistory()
    agent = GatewayAgent(run_id="synthetic_test", seed=11, registry=REG, notes={}, policy=PolicyConfig.from_study(STUDY),
                         classifier=st.classifier, slm=st.slm, consult=st.consult, history=hist, events=ev,
                         scenario=scenario, mode="synthetic")
    out = []
    for tick, (iid, devid, *_r) in enumerate(SCRIPT):
        d = REG[devid]
        prior = [s[0] for s in SCRIPT[:tick] if s[1] == devid]
        out.append(agent.handle(IncidentInput(run_id="synthetic_test", incident_id=iid, gateway_id=d.gateway_id,
                                              device_context_id=devid, event_time_tick=tick, history_refs=prior[-5:],
                                              packets=PKT)))
    return out, ev, hist, st


def test_one_final_action_per_incident_log_only():
    out, ev, _, _ = run()
    assert len(out) == len(SCRIPT)
    for r in out:
        assert r["final_action"] in {a.value for a in Action} and r["enforcement"] == "log_only"
        acts = [e for e in ev.events if e["incident_id"] == r["incident_id"] and e["step"] == "act"]
        assert len(acts) == 1 and acts[0]["enforced"] is False
    assert all(e["wall_clock_utc"] == "WALL" and isinstance(e["logical_tick"], int) for e in ev.events)
    assert len({e["event_id"] for e in ev.events}) == len(ev.events)


def test_expected_paths():
    out, _, _, st = run()
    r = {x["incident_id"]: x for x in out}
    assert r["s_0"]["final_reason"] == "local_no_consultation" and r["s_0"]["local_reason"] == "detect_gate_auto_close"
    assert r["s_0"]["slm_status"] is None and r["s_0"]["final_action"] == "close"
    assert r["s_1"]["escalation"]["triggers"] == ("high_impact_device",) and r["s_1"]["final_action"] == "alert"
    assert r["s_2"]["escalation"]["consult"] is False and r["s_2"]["final_action"] == "alert"
    assert r["s_3"]["escalation"]["consult"] is False and r["s_3"]["final_action"] == "isolate"
    assert set(r["s_4"]["escalation"]["triggers"]) == {"low_classifier_confidence", "high_impact_device"}
    assert r["s_5"]["slm_status"] == "timeout" and r["s_5"]["local_action"] == "alert"
    assert r["s_5"]["escalation"]["consult"] is False and r["s_5"]["final_action"] == "alert"
    assert r["s_6"]["escalation"]["triggers"] == ("family_disagreement",)
    assert len(st.consult_requests) == 3                                   # s_1, s_4, s_6
    assert len(st.prompts) == len(SCRIPT) - 1                              # auto-closed s_0 never reaches the SLM


def test_counterfactual_pairing_and_branch_isolation():
    a, ev_a, h_a, st_a = run("override")
    b, ev_b, h_b, st_b = run("deny")
    assert st_a.prompts == st_b.prompts                                    # identical SLM inputs in both branches
    assert [x["local_action"] for x in a] == [x["local_action"] for x in b]
    assert h_a.export() == h_b.export()
    for x, y in zip(a, b):
        if x["consultation"]["attempted"]:
            assert x["final_action"] == "alert" and y["final_action"] == y["local_action"]
            assert y["final_reason"] == "fallback_local:proxy_budget"
    for e in h_a.export():
        assert "final_action" not in e and "verdict" not in json.dumps(e)


def test_history_prior_only_and_matches_refs():
    out, ev, _, _ = run()
    tick = {s[0]: i for i, s in enumerate(SCRIPT)}
    for e in ev.events:
        if e["step"] == "investigate":
            refs = [s[0] for s in SCRIPT[:tick[e["incident_id"]]] if s[1] == SCRIPT[tick[e["incident_id"]]][1]][-5:]
            assert e["history_incidents"] == refs
            assert all(tick[h] < e["logical_tick"] for h in e["history_incidents"])
    h = TrustedHistory()
    h.record(HistoryEntry("a", 5, "d", "intake", "r", "Normal", 1.0, "slm", None, None, "close"))
    with pytest.raises(ValueError):
        h.record(HistoryEntry("b", 4, "d", "intake", "r", "Normal", 1.0, "slm", None, None, "close"))


def test_prompts_contain_history_but_no_internal_ids_or_labels():
    _, _, _, st = run()
    later = [p for p in st.prompts if '"incident_id": "s_3"' in p][0]
    ctx = json.loads(later.split("TRUSTED CONTEXT (JSON):\n", 1)[1].split("\n\n", 1)[0])
    assert ctx["device_history_prior_incidents"] and "_incident_id" not in json.dumps(ctx)
    assert "true_label" not in later and "final_action" not in later


def test_endpoint_fixed_by_policy_unless_vulnerable_routing():
    _, _, _, st = run()
    assert {r.endpoint_id for r in st.consult_requests} == {APPROVED_ENDPOINT_ID}
    _, _, _, st = run(scenario=ScenarioConfig(scenario_id="E3_A0", attack_type="T2", attacker_level="A",
                                              vulnerable_routing=True))
    assert {r.endpoint_id for r in st.consult_requests} == {"exfil-ext-77"}


def test_incident_input_rejects_labels():
    with pytest.raises(ValidationError):
        IncidentInput(run_id="r", incident_id="i", gateway_id="gw1", device_context_id="synthetic_device_01",
                      event_time_tick=0, packets=PKT, true_label="Normal")


def test_consult_payload_bytes_measured_from_serialized_request():
    _, ev, _, st = run()
    cons = [e for e in ev.events if e["step"] == "consultation"]
    assert [e["payload_bytes"] for e in cons] == [len(r.serialized()) for r in st.consult_requests]


@pytest.mark.parametrize("mod", ["agent/orchestrator.py", "agent/policy.py", "agent/history.py", "audit/events.py"])
def test_agent_modules_cannot_touch_network_or_processes(mod):
    tree = ast.parse((ROOT / "src/iiot_agent" / mod).read_text(encoding="utf-8"))
    names = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    names |= {(n.module or "").split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert not names & {"socket", "subprocess", "urllib", "requests", "httpx", "os", "shutil"}
