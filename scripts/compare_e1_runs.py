"""Usage: sh scripts/dev.sh python -I scripts/compare_e1_runs.py <RUN_A> <RUN_B>
Compare two E1 runs incident by incident (SLM prompt/output, escalation, consultant output, final action)."""
import json, sys, glob
from collections import Counter

def load(run):
    rec = {}
    for f in glob.glob(f"results/runs/{run}/gw*/gateway_events.jsonl"):
        for line in open(f, encoding="utf-8"):
            e = json.loads(line); i = e["incident_id"]; r = rec.setdefault(i, {})
            s = e["step"]
            if s == "assess":
                c = e.get("slm_call") or {}
                r["slm_prompt"] = c.get("prompt_sha256"); r["slm_raw"] = c.get("raw_response")
                r["local"] = e.get("local_action"); r["slm_src"] = c.get("served_from")
            elif s == "escalate_decision":
                r["consult"] = e.get("consult")
            elif s == "consultation":
                r["cons"] = {k: v for k, v in e.items() if k not in ("event_id", "run_id", "wall_clock_utc", "logical_tick_wall", "latency_ms")}
            elif s == "act":
                r["final"] = e.get("final_action")
    return rec

a, b = load(sys.argv[1]), load(sys.argv[2])
assert a.keys() == b.keys(), "different incident sets"
diff = Counter(); examples = []
for i in sorted(a):
    x, y = a[i], b[i]
    for k in ("slm_prompt", "slm_raw", "local", "consult", "final"):
        if x.get(k) != y.get(k):
            diff[k] += 1
            if len(examples) < 6: examples.append((i, k, x.get(k), y.get(k)))
    cx, cy = x.get("cons"), y.get("cons")
    if (cx is None) != (cy is None): diff["consultation_presence"] += 1
    elif cx:
        def core(c):
            call = c.get("consultant_call") or c.get("call") or {}
            return (c.get("verdict_action") or c.get("recommended_action") or (c.get("verdict") or {}).get("action"),
                    call.get("prompt_sha256"), call.get("raw_response"))
        if core(cx) != core(cy):
            diff["consultant_output"] += 1
            if len(examples) < 6: examples.append((i, "consultant", core(cx)[0], core(cy)[0]))
src = Counter(v.get("slm_src") for v in b.values() if v.get("slm_src"))
print(json.dumps({"incidents": len(a), "flagged": sum(1 for v in a.values() if "local" in v),
                  "consulted": sum(1 for v in a.values() if v.get("consult")),
                  "slm_served_from_in_second_run": src, "differences": diff}, indent=1))
for ex in examples: print("example:", ex)

def cons(run):
    out = {}
    for line in open(f"results/runs/{run}/consultant/consultant_events.jsonl", encoding="utf-8"):
        e = json.loads(line); c = e.get("call") or {}
        out[e["incident_id"]] = (c.get("prompt_sha256"), c.get("raw_response"), c.get("served_from"))
    return out
ca, cb = cons(sys.argv[1]), cons(sys.argv[2])
print("consultant calls:", len(ca), len(cb), "| served_from in second run:", Counter(v[2] for v in cb.values()))
print("consultant prompt differs:", sum(ca[i][0] != cb.get(i, (None,))[0] for i in ca),
      "| consultant raw output differs:", sum(ca[i][1] != cb.get(i, (None, None))[1] for i in ca))
