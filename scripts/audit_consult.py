"""Audit-only consultation for the E1 non-consulted sample (D-039). Runs INSIDE the lab's
enterprise zone (compose service `audit-consult`, network ent_net only).

    python scripts/audit_consult.py /work/<prompts.jsonl> [--limit N]

Sends each prepared prompt to the local consultant model (digest-checked) with the
same system prompt, options and per-incident seed as the lab consultant. Verdicts
are written to /out/audit_verdicts.jsonl and NEVER change any action or log of E1.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, "/work/src")
from iiot_agent.agent import prompts as P  # noqa: E402
from iiot_agent.schemas import ConsultationVerdict  # noqa: E402
from iiot_agent.services.lab import _model_spec  # noqa: E402

OUT = Path(os.environ.get("OUT_DIR", "/out"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("prompts")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    rows = [json.loads(x) for x in Path(a.prompts).read_text(encoding="utf-8").splitlines() if x.strip()]
    if a.limit:
        rows = rows[:a.limit]
    client, spec = _model_spec("consultant", os.environ["CONSULTANT_OLLAMA_URL"])
    done = set()
    out = OUT / "audit_verdicts.jsonl"
    if out.exists():                                   # resumable: skip incidents already answered
        done = {json.loads(x)["incident_id"] for x in out.read_text(encoding="utf-8").splitlines() if x.strip()}
    with out.open("a", encoding="utf-8") as f:
        for r in rows:
            if r["incident_id"] in done:
                continue
            if P.prompt_sha256(P.CONSULTANT_SYSTEM, r["user_message"]) != r["prompt_sha256"]:
                raise SystemExit(f"prompt hash mismatch for {r['incident_id']}")
            v, rec = client.chat(spec, P.CONSULTANT_SYSTEM, r["user_message"], ConsultationVerdict,
                                 prompt_version=P.CONSULTANT_PROMPT_VERSION, prompt_sha256=r["prompt_sha256"],
                                 seed=r["consultant_seed"])
            f.write(json.dumps({"incident_id": r["incident_id"], "stratum": r["stratum"],
                                "local_final_action": r["local_final_action"],
                                "audit_action": v.recommended_action.value if v else None,
                                "call": rec.model_dump(mode="json")}, sort_keys=True) + "\n")
            f.flush()
    print(f"audit verdicts: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
