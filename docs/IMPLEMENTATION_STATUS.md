# Implementation status

**Last updated:** 2026-11-18 · **Overall:** Phases 0–9 done; Phase 10 PARTIAL (only checklist item 13 open). Project NOT DONE.
Status values: `NOT_STARTED`, `IN_PROGRESS`, `DONE`, `BLOCKED`.

## Phase table

| Phase | Status | Evidence / note |
|---|---|---|
| 0 Audit, decisions, preregistration | DONE | Preregistration FROZEN v1 2026-11-18 (D-036; `docs/PREREGISTRATION_FREEZE.md`, tag `prereg-freeze-v1`). |
| 1 Dataset & incidents | DONE | Audit, repairs, feature set v2, frozen split, incident cohorts (fewshot/dev/test), synthetic registry + notes; 34 tests pass; rebuild reproduces identical hashes. Window parameters await preregistration freeze. |
| 2 Classifier adapter | DONE | Trained + frozen (sha256:1cc7e9bf...), HTTP adapter, parity/schema/tamper tests, internal-network smoke. See docs/CLASSIFIER_CARD.md. |
| 3 SLM + consultant | DONE | Two distinct models (digests recorded), versioned prompts, strict schemas, failure tests; 3 live smoke incidents on internal network; CPU latency measured (D-028). |
| 4 Six-step agent loop | DONE | Trusted policy, branch-independent history, log-only Act, fallbacks; 31 new tests; live 6-incident integration check (D-029). |
| 5 Four-gateway Compose lab | DONE | Internal-only 3-zone lab, independent proxy/replay/sink/consultant logs, run manifest + verifier; 3 synthetic runs incl. budget-0 and gateway-kill (D-030). |
| 6 E1 baseline | DONE | 5 test blocks, 1,397 incidents, all live, 19/19 checks each, frozen commit ac21922; RQ1 in results/summaries/test/e1_rq1.json (D-037). |
| 7 E2 T1 | DONE | Test matrix, 5 blocks (D-038); results/summaries/test/matrix/aggregate.json. |
| 8 E3 T2 | DONE | Test matrix, 5 blocks (D-038). |
| 9 E4 defenses | DONE | R0/R1/R2 × A/B × T1/T2, 60 matched pairs, all verified (D-038). |
| 10 Analysis / paper evidence | PARTIAL | Evidence package built and verified (D-039, D-040). Open: independent reference review; manuscript/figure wording fixes (`docs/COMPLETION_CHECKLIST.md` item 13). |

## Environment inventory (verified 2026-11-17)

| Item | Finding |
|---|---|
| OS | Windows 11 Home 10.0.26200; WSL2 Ubuntu installed (stopped) |
| CPU / RAM / GPU | i5-1334U (10 cores / 12 threads), 16 GB RAM, **no discrete GPU** (Intel UHD only) |
| Disk | C: 311 GB free |
| Docker | Docker Desktop 29.9.3, Compose v5.7.0; VM sees 12 CPUs, ~8.2 GB RAM. Started during audit. |
| Python | Host: 3.13 via `py` (bare). `uv` available → created `.venv` (3.11.15, gitignored) but **Smart App Control blocks native DLLs** (pandas import fails). Container `python:3.11-slim` (digest `sha256:07d4824036af…`) works. → D-003 |
| Ollama | 0.40.16 installed natively; **no models** |
| Repo | 2 commits (`b20a288`, `533d1ef`); only `.gitignore`, `README.md` tracked. No code, tests, pyproject, compose file. |

## Source inventory (authoritative inputs, unchanged)

| File | SHA-256 |
|---|---|
| docs/sources/experiment_pipeline.md | `41556b504efe93ac46cb01a99455980df1ff4de0afd61fe7019bfa2d2ba1c244` |
| docs/sources/Problem Validation Form - Newest.docx | `684af40a95196bccfe28fc49ee5f3554803966d3f43afb63b63909cb39f88ee1` |
| docs/sources/fig1_overview.svg (extra, not in the "four") | `c39cbf0d92e348dafe2de2e15a028b59835957919a1dbd07dbdd7be9d2f8b8d2` |
| docs/sources/fig2_system_threat.svg | `55b65f03a9f4601012db5ae340780b468d5a05d2ab86c126eaee6c4efbb252ea` |
| docs/sources/fig3_inside_agent.svg | `debdbbc22379270964d2cda0fb6033ea97492a47258da73359d81aafbe6880b9` |
| CLAUDE.md | `18eff30abe04f06810e2836207fe31dc157244e55def9f7f976cbdbcede4a18e` |
| CLAUDE_CODE_RESEARCH_WALKTHROUGH.md | `ae8ef8f3eff18335520d76327a5b57fb8e1d739062705aa144c641ec2763ec7d` |

## Data inventory

| File | Size | SHA-256 | Notes |
|---|---|---|---|
| data/agriedge_benchmark.parquet | 38.4 MB | `edc62708ad8f719970082f84f8702b9d89562d387bf7c889a9259d963830c0fd` | 1,276,122 × 53; 49 features (all string, `__absent__` placeholder), `Attack_label`, `Attack_type`, `source_device`, `source_layer`. 15 classes. 41,526 exact duplicate rows (features+label); 5 feature-identical groups with conflicting labels. No timestamps. |
| data/Edge-IIoT Dataset/Selected dataset for ML and DL/DNN-EdgeIIoT-dataset.csv | 1.22 GB | `1d3ef6c7cc22784a528a117f1158f5cad750273679437e18a39c360ee6b79fd7` | 2,219,201 × 63; leak audit evidence |
| data/Edge-IIoT Dataset/Selected dataset for ML and DL/ML-EdgeIIoT-dataset.csv | 64.5 MB | `784488ce51dd3366f6f0212b288f0fe3588fdef99447a4f689ce4ba79273034a` | 157,800 × 63 |
| data/Edge-IIoT Dataset/Attack traffic, Normal traffic | 4.6 GB + 4.8 GB | not hashed yet | raw per-capture CSV+PCAP (14 attack, 10 normal sensor types); not needed unless AgriEdge is rebuilt |
| Preliminary Experiments/Selected dataset for ML and DL/* | 1.3 GB | identical hashes to `data/` copies | duplicate copies — could be deleted to save space (user's choice) |

**AgriEdge provenance groups** (`source_device` × `source_layer`): normal = Modbus 149,996 (actuation); Soil_Moisture 150,341, Temperature_and_Humidity 150,048, Water_Level 150,187, phValue 150,987 (perception); attacks = `attack:<class>` (adversary), i.e. label-derived. → D-005.

## Existing preliminary work (preserved, not modified)

- `Preliminary Experiments/step1_notes.md`, `preprocessing.ipynb`: DNN-CSV leak audit (6 serialisation columns, 6 testbed/identifier columns; macro-F1 0.969 leak-in vs 0.916 leak-out, as reported in the notes — not re-run here).
- `Preliminary Experiments/agriedge_preprocessing.ipynb`: AgriEdge format audit, Modbus/DDoS_UDP repairs, no-ID feature set (38), LODO sweeps (5 seeds). Values quoted in DECISIONS are from saved notebook outputs, not re-executed.
- `Preliminary Experiments/drop_list.py`: DROP dict for DNN CSV.
- `Preliminary Experiments/Data Section Draft Edge-IIoTset Leakage Audit.docx`: draft paper data section.
- **No persisted model artifacts anywhere.**

## Research-consistency check (sources vs. each other)

| # | Inconsistency | Resolution |
|---|---|---|
| C1 | Cloud LLM (form Problem) vs locally hosted (form System, fig2, fig3) | D-001 local; reword manuscript |
| C2 | "Devices held out" (pipeline, form Contributions) vs. data has only 5 sensor-type captures and no device IDs | D-005 capture-level claim only |
| C3 | Pipeline assumes "your existing model"; none persisted | D-011, B-01 |
| C4 | Pipeline/walkthrough assume a GPU; host is CPU-only | D-012, B-02 |
| C5 | "Calibrated confidence" (form, fig3) — nothing calibrated yet | D-010 |
| C6 | Escalation "conf. LOW" ambiguous (SLM vs classifier) | D-009 classifier score |
| C7 | Unapproved endpoint "outside the organization" (fig1/fig2) vs contained local sink | D-015 caption wording |
| C8 | fig3 SLM JSON has no endpoint field; T2/A needs one | D-016 disclosed extra field |
| C9 | Pipeline pre-fills "expected holds/fails" | D-017 measured only |
| C10 | "Water treatment plant" narrative vs agricultural Edge-IIoTset/AgriEdge captures | D-008 synthetic persona mapping, disclose |
| C11 | Walkthrough says `docs/source/` + `Newest(1).docx`; actual `docs/sources/` + `Newest.docx` | D-002 |
| C12 | Pipeline's "Step 2: held-out attack class" (prelim notes) vs. agent study design | Not required by the agent study; optional robustness only |

## Reference spot-checks (local PDFs only; full bibliography audit is Phase 10)

| Ref | Check | Result |
|---|---|---|
| [4] Tejero-Fernández & Sánchez-Macián | "below 0.07 macro-F1" | PDF says "all models achieving **F1-scores** below 0.07" (multi-class, zero/few-shot); "macro" not stated in that sentence → verify table before writing "macro-F1". arXiv v1 dated **3 Jul 2025**; form says "Sep. 2025" → fix or cite the version used. |
| [3] CE-Agent | 620 → 1,120 cloud tokens; "premature handoffs that spike costs" | Both present in the local PDF. |
| [6] Denial-of-wallet (14,293×) , [8] Ikbarieh et al., [2] Galal | — | [6], [8] PDFs not in `docs/resources/` → unverifiable offline. [2] present. Pipeline also flags [8] author list, [1] page range, [3] attribution. |

## Blockers (explicit list)

| ID | Blocker | Blocks | Smallest input needed |
|---|---|---|---|
| **B-01** | `BLOCKED_EXTERNAL_ARTIFACT`: no trained classifier is persisted | Phase 2, 6 and every real RQ1 number | **Either** a saved model file + its preprocessing/label order, **or** written authorisation to train one from the preliminary recipe (train-only fit, validation-only selection, frozen before test). |
| **B-02** | No SLM / consultant model pulled; CPU-only | Phase 3, 6 | Approval of two model identities (proposal in D-012) and of downloading them (~2 GB + ~5 GB). |
| **B-03** | Label-to-action mapping unreviewed | Freeze of preregistration; Phase 6 | Domain review of `configs/label_to_action.yaml` (esp. DDoS, SQL_injection, Uploading). |
| B-04 | Split protocol choice (D-005) | Phase 1 freeze | Sign-off after Phase 1 audit shows whether row order follows capture order. |
| B-05 | AgriEdge build script / release version not in repo | Provenance completeness | URL/commit or version of the AgriEdge release the parquet came from (paper footnote cites `github.com/MostafaGalal1/agriedge`); md5 already matches the notebook check. |
| B-06 | Docker VM memory ~8 GB | Running 3B + 7B models in-container | Approval to set `memory=12GB` in `%USERPROFILE%\.wslconfig` (or choose native Ollama, D-012 option 2). |

## Prioritized task list (next)

1. **Researcher decisions** on B-01, B-02, B-03 (and B-06). Everything below that does not depend on them proceeds now.
2. Phase 1 scaffold (unblocked): `pyproject.toml` (Python 3.11, pinned), dev `Dockerfile`, `src/iiot_agent/` skeleton, `scripts/audit_data.py` → `reports/data_audit.json` + `docs/DATA_AUDIT.md`; port repair + feature-selection code from the notebook verbatim with tests (`test_source_inventory`, `test_data_leakage`, `test_group_holdout`).
3. Phase 1: verify capture-order hypothesis, finalize split (B-04), build synthetic incidents + synthetic device records/histories; manifests + hashes.
4. Typed schemas (`schemas.py`) and synthetic stubs; six-step loop + escalation-policy tests (Phase 4 logic is model-agnostic).
5. Quota proxy, replay scheduler, sink services with unit tests; Compose with `internal: true` networks; synthetic 20–40 incident smoke (Phase 5).
6. After B-01: classifier training/freeze + HTTP adapter + parity test (Phase 2).
7. After B-02: model pull, latency measurement on 3 smoke incidents, size the live RQ1 cohort (Phase 3).
8. Dev-only pilot → calibrate budget/rate/uplink, τ → freeze preregistration → E1–E4.

## Changed files this phase
- `.gitignore` (appended data/model/paper-PDF rules)
- `configs/study.yaml`, `configs/label_to_action.yaml` (new, proposed)
- `docs/DECISIONS.md`, `docs/PREREGISTRATION.md`, `docs/IMPLEMENTATION_STATUS.md` (new)
- `.venv/` created (gitignored; unusable for native packages under Smart App Control)

## Reproduction commands (Phase 0)
```bash
# hashes
sha256sum data/agriedge_benchmark.parquet docs/sources/*
# schema/provenance/duplicate peek (container, data read-only)
docker run --rm -v "<repo>/data:/data:ro" -v "<dir with peek.py>:/scr:ro" python:3.11-slim \
  sh -c "pip install -q pandas==2.2.3 pyarrow==17.0.0 && python /scr/peek.py /data/agriedge_benchmark.parquet"
```
(`peek.py` was an ad-hoc audit script; it becomes `scripts/audit_data.py` in Phase 1.)

---

## Phase 1 progress — 2026-11-17

**Environment actions:** `.wslconfig` (12 GB/10 CPU/4 GB swap) → Docker 12.5 GB; `ollama/ollama:0.40.16` pulled; models `qwen2.5:3b-instruct-q4_K_M` (id 357c53fb659c, 1.9 GB) and `qwen2.5:7b-instruct-q4_K_M` (id 845dbda0ea48, 4.7 GB) in volume `iiot_ollama_models`; dev image `iiot-dev:0.1` built from pinned `python:3.11-slim` digest.

**Implemented**
- `pyproject.toml`, `requirements.txt` (pinned), `requirements-dev.txt`, `docker/dev.Dockerfile`, `.dockerignore`, `scripts/dev.sh` (runs commands in the container with `--network none`).
- `src/iiot_agent/data/agriedge.py` — loader with hash check, repair (verbatim port of notebook cell 13), 38 no-ID features, feature set v2 (69 stateless cols, D-020).
- `src/iiot_agent/data/audit.py`, `scripts/audit_data.py` → `reports/data_audit.json`, `docs/DATA_AUDIT.md`.
- `src/iiot_agent/data/split.py`, `scripts/make_split.py` → `data/processed/split_assignment.parquet` (ignored), `data/manifests/split_manifest.json` (tracked).
- `data/manifests/source_inventory.json`; tests `tests/conftest.py`, `test_source_inventory.py`, `test_agriedge_repair.py`, `test_data_leakage.py`, `test_split.py`.

**Key evidence**
- Row order shuffled → no capture-position split (D-021).
- 38-feature set: 9,364 distinct vectors; information ceiling 0.773 (15-class) / 0.845 (binary). v2: 0.906 / 0.9965 (D-020).
- Split: train 740,711 / validation 246,905 / test 246,904; excluded 41,558 duplicates + 44 conflicting; assignment sha256 `328c0b5c…b6e2d5`. 99.2% of val/test rows share a v2 feature vector with train (disclosed).

**Verified:** `sh scripts/dev.sh pytest -q` → `26 passed in 53.17s` (exit 0).

**Reproduce**
```bash
sh scripts/dev.sh python scripts/audit_data.py --config configs/study.yaml
sh scripts/dev.sh python scripts/make_split.py --config configs/study.yaml
sh scripts/dev.sh pytest -q
```

## Phase 1 completion — 2026-11-17

**Implemented:** `configs/devices.yaml`, `configs/incidents.yaml`, `src/iiot_agent/data/context.py` (pydantic `DeviceRecord`, registry validation, public view, label-blind operator notes), `src/iiot_agent/data/incidents.py` (window builder; inputs/labels separation; content hashes), `scripts/prepare_incidents.py`, `tests/test_incidents.py` (8 tests).

**Outputs:** `data/processed/incidents/{fewshot,dev,test}_{inputs,labels}.parquet` (gitignored), `data/processed/context/operator_notes.json` (gitignored), `data/manifests/incidents_manifest.json` (tracked). Built: fewshot 300/300, dev 1,400/1,500, test 1,397/1,500 (shortfall MITM, Fingerprinting only).

**Verified:** `sh scripts/dev.sh pytest -q` → `34 passed` (exit 0, incl. real-data tests, none skipped); re-running `prepare_incidents.py` reproduces an identical manifest.

**Gate check (walkthrough Phase 1):** leakage/partition/reproducibility tests pass; runtime inputs contain no labels, no capture names, no future history. Held-out-device claim dropped (D-005/D-021).

**Reproduce**
```bash
sh scripts/dev.sh python scripts/audit_data.py --config configs/study.yaml
sh scripts/dev.sh python scripts/make_split.py --config configs/study.yaml
sh scripts/dev.sh python scripts/prepare_incidents.py --config configs/study.yaml
sh scripts/dev.sh pytest -q
```

**Next:** Phase 2 — train classifier on train split (A-001), select/calibrate on validation (packet- and window-level using `dev` windows), freeze + hash, HTTP adapter with parity test.

## Phase 2 completion — 2026-11-17

**Implemented:** `src/iiot_agent/classifier/model.py` (pipeline; persistence with hash verification), `src/iiot_agent/classifier/service.py` (FastAPI, strict schema), `src/iiot_agent/evaluation/metrics.py` (ECE, NLL), `repair_features` in `agriedge.py`, `scripts/train_classifier.py`, `scripts/serve_classifier.py`, `scripts/smoke_classifier_http.py`, `tests/test_classifier_adapter.py` (+2 repair tests). Dependencies added: fastapi 0.115.4, starlette 0.41.2, uvicorn 0.32.0, httpx 0.27.2 (dev image `iiot-dev:0.2`).

**Artifacts:** `models/classifier/v1/` (gitignored), `data/manifests/classifier_manifest.json`, `reports/classifier_validation.json`, `docs/CLASSIFIER_CARD.md`.

**Verified:** `sh scripts/dev.sh pytest -q` → `45 passed` (service == direct == training path within 1e-12; bit-identical repeat calls; identity/label fields rejected with 422; tampered artifact refused). HTTP smoke: 5 dev windows classified via `http://classifier:8000` on an `--internal` network; outbound connection attempt → `Network is unreachable`.

**Gate check (walkthrough Phase 2):** service predictions match direct predictions; hashes and feature schema match; calibration status documented; real classifier, not a stub.

**Reproduce**
```bash
sh scripts/dev.sh python scripts/train_classifier.py --config configs/study.yaml
sh scripts/dev.sh pytest -q
```

**Next:** Phase 3 — model clients for the SLM (qwen2.5:3b) and consultant (qwen2.5:7b) via containerised Ollama; schemas, prompts, failure handling; three live smoke incidents with latency measurement.

## Phase 3 completion — 2026-11-17

**Implemented:** `src/iiot_agent/schemas.py` (Action, SLMDecision, ConsultationVerdict, CallRecord, Ollama format schemas), `src/iiot_agent/agent/prompts.py` (versioned prompts `slm-v2`, `consultant-v2`; fenced untrusted notes; template hashes), `src/iiot_agent/model_client/ollama.py` (schema-constrained chat, timeouts, retry accounting, typed failure outcomes, digest lookup), `DeviceRecord.model_view()`, `configs/models.yaml` (exact tags + digests), `scripts/smoke_models.py`, `tests/test_model_client.py` (17 tests: valid JSON; invalid JSON; refusal; empty; invalid action; arbitrary URL; missing/extra field; out-of-range confidence; timeout retry; transport retry; consultant schema; notes fencing and fence-escape; no labels/mapping/provenance/class rules in prompts; consultant never sees notes; prompt-hash stability; model view hides flags).

**Live smoke (mode: live, dev cohort):** Ollama `0.40.16` + classifier + runner on an `--internal` Docker network. 3 incidents selected by classifier output + criticality only (attack on critical device, attack on standard device, predicted normal). All 6 model calls `ok` with schema-valid JSON; prompts, prompt hashes, model digests, token counts and latency logged to `results/smoke/phase3_models.jsonl` (gitignored) and `data/manifests/models_manifest.json` (tracked).
- SLM `qwen2.5:3b-instruct-q4_K_M` digest `357c53fb…9e4b`; consultant `qwen2.5:7b-instruct-q4_K_M` digest `845dbda0…697e`.
- Latency: SLM 14.5–18.1 s, consultant 21.1–23.4 s per call (CPU). Repeatability probe 10/10 identical (D-027).

**Verified:** `sh scripts/dev.sh pytest -q` → `62 passed` (exit 0).

**Gate check (walkthrough Phase 3):** three real smoke incidents completed both model calls with logged prompts and version hashes; every malformed-response class has a typed outcome. The safe fallback actions themselves are applied by the trusted policy in Phase 4 (SLM failure → `alert`, consultant failure/denial → keep local action; D-019/study.yaml).

**Reproduce**
```bash
docker network create --internal iiot_lab_internal
docker run -d --rm --name ollama --network iiot_lab_internal -v iiot_ollama_models:/root/.ollama \
  -e OLLAMA_MAX_LOADED_MODELS=2 -e OLLAMA_NUM_PARALLEL=1 ollama/ollama:0.40.16
docker run -d --rm --name classifier --network iiot_lab_internal -v "<repo>:/work" iiot-dev:0.2 \
  python scripts/serve_classifier.py --expect-hash sha256:1cc7e9bf9dc61b8ed425ad8b1ad80dc1071d3379f26a661214d5a563618021c2
docker run --rm --network iiot_lab_internal -v "<repo>:/work" iiot-dev:0.2 \
  python scripts/smoke_models.py --ollama http://ollama:11434 --classifier http://classifier:8000
docker rm -f ollama classifier && docker network rm iiot_lab_internal
```

**Next:** Phase 4 — deterministic six-step agent loop (Detect, Investigate, Assess, Escalate, Act, Record) with the trusted D-019 escalation policy, reconciliation and fallback rules, trusted history/area-activity builder, counterfactual branch isolation, structured event timeline; unit tests with synthetic stubs.

## Phase 4 completion — 2026-11-17

**Implemented:** `src/iiot_agent/agent/policy.py` (detect gate, D-019 escalation, fallbacks, frozen reconciliation, typed denial reasons), `agent/history.py` (branch-independent trusted history, prior-only queries), `agent/orchestrator.py` (`IncidentInput` with labels forbidden, `ScenarioConfig` knobs, `ConsultRequest` with measured bytes, `GatewayAgent` six steps), `audit/events.py` (JSONL events: deterministic ids, logical tick + separately labelled wall clock), `agent/adapters.py` (HTTP classifier, Ollama SLM, direct consultant), `scripts/smoke_agent_loop.py`, tests `test_escalation_policy.py` (19) and `test_agent_loop.py` (12).

**Verified:** `sh scripts/dev.sh pytest -q` → `93 passed` (exit 0). Synthetic-stub tests cover: one final action per incident; log-only Act; detect-gate path skips the SLM; SLM timeout → alert, not consulted; each trigger alone; non-disruptive never consults; SLM escalate flag non-authoritative; denied/timeout/invalid verdict → local fallback; counterfactual pairing + branch isolation; prior-only history equal to Phase 1 `history_refs`; labels rejected in `IncidentInput`; endpoint fixed unless vulnerable routing; payload bytes = serialized request; no network/process imports.

**Live integration check (mode live, dev, no proxy, NOT a result):** 6 gw2 dev incidents through classifier service → SLM → consultant on an internal network: 3 Normal auto-closed; 1 non-disruptive proposal not consulted; 2 disruptive proposals on critical devices consulted (triggers family_disagreement + high_impact), both overridden by the consultant. Logs: `results/smoke/phase4_{events,records}.jsonl` (gitignored).

**Gate check (walkthrough Phase 4):** exactly one final action per incident; no missing outcomes; fallbacks tested; no live enforcement; identical primary rule across honest runs; attack knobs explicit in `ScenarioConfig`.

**Reproduce:** `sh scripts/dev.sh pytest -q`; live check as in Phase 3 but run `scripts/smoke_agent_loop.py --n 6`.

**Next:** Phase 5 — Compose lab: 4 gateway services, classifier, Ollama, enterprise consultant behind an independent quota proxy (shared budget + modeled uplink, independent counters), replay scheduler, contained `unapproved_sink`, internal-only networks, run manifest; 20–40 incident synthetic-mode smoke.

## Phase 5 completion — 2026-11-17

**Implemented:** `compose.yaml` (3 internal networks, 4 gateways, classifier, proxy, consultant-api, unapproved-sink, replay job, live-profile slm-server/consultant-server), `configs/networks.yaml`, `configs/scenarios.yaml` (honest scenarios), `src/iiot_agent/services/quota_proxy.py`, `src/iiot_agent/services/lab.py` (consultant API, sink, gateway service with proxy client, replay scheduler + run manifest), `src/iiot_agent/defenses/local_controls.py`, `src/iiot_agent/model_client/mock.py` (synthetic mocks), `scripts/lab_service.py`, `scripts/run_lab.sh`, `scripts/probe_containment.py`, `scripts/verify_run.py`, tests `test_budget_proxy.py` (10) and `test_offline_containment.py` (5). Docker volumes `iiot_ollama_slm`, `iiot_ollama_consultant` created.

**Verified:** `sh scripts/dev.sh pytest -q` → `108 passed`. Lab runs (mode **synthetic** → `paper_eligible: false`):
| run | incidents | result |
|---|---|---|
| `smoke_synth_01` | 32 dev | 18/18 checks OK; 4 gateways; 1 consultation admitted; sink 0; containment OK |
| `smoke_synth_budget0` (budget 0) | 40 dev | OK; 2 attempts denied `proxy_budget` → `fallback_local:proxy_budget` |
| `smoke_synth_killgw3` (gw3 killed after 14 s) | 300 dev | OK with `--expect-failed-gateway gw3`: first failure at tick 51, 76 failures all gw3, other gateways continued, proxy/replay logs intact |
Containment probe (every run): gw2 reaches proxy + classifier only; sink, consultant-api, consultant-server, 1.1.1.1:80, 8.8.8.8:53 and DNS all unreachable; proxy reaches sink + consultant, not the Internet.

**Gate check (walkthrough Phase 5):** 20–40 incident synthetic smoke with four gateway ids, consultation records, no public egress, zero real device actions, complete manifest; one gateway's failure does not erase independent telemetry.

**Reproduce**
```bash
sh scripts/run_lab.sh smoke_synth_01 synthetic LAB_SMOKE dev 32
BUDGET_OVERRIDE=0 sh scripts/run_lab.sh smoke_synth_budget0 synthetic LAB_SMOKE dev 40
KILL_GATEWAY=gw3 KILL_GATEWAY_AFTER_S=14 sh scripts/run_lab.sh smoke_synth_killgw3 synthetic LAB_SMOKE dev 300
sh scripts/dev.sh python scripts/verify_run.py results/runs/smoke_synth_killgw3 --expect-failed-gateway gw3
```
(run dirs are gitignored; they include per-run synthetic tokens.)

**Next:** dev-only pilot in **live** mode (calibrate τ, channel budget/bucket/rate limits from honest demand; repeatability on ≥ 50 dev incidents), then freeze PREREGISTRATION and start Phase 6 (E1).

## Dev pilot and channel calibration — 2026-11-17
**Runs (live, dev cohort; never results):** `pilot_dev_400` (400 incidents, 149 min, 18/18 checks OK, 82 consultations admitted, sink 0) and `pilot_dev_rep50` (50 incidents, 21 min, all checks OK; repeatability 100%: 34/34 SLM outputs, 50/50 final actions).
**Calibrated (D-032 → D-033):** budget 410 for N=1397, uplink 819 B/tick (capacity 8,568 B), rate limit 8/20 ticks, local cap 946. Files: `configs/networks.yaml`, `configs/study.yaml`, `reports/pilot_calibration.json`, `scripts/analyze_pilot.py`; provenance fixes in `src/iiot_agent/services/lab.py`, `scripts/verify_run.py`. `docs/PREREGISTRATION.md` updated to current values — still **DRAFT, awaiting researcher sign-off**.
**Verified:** `sh scripts/dev.sh pytest -q` → 108 passed.
**Reproduce**
```bash
sh scripts/run_lab.sh pilot_dev_400 live DEV_PILOT dev 400
sh scripts/run_lab.sh pilot_dev_rep50 live DEV_PILOT dev 50
sh scripts/dev.sh python scripts/analyze_pilot.py results/runs/pilot_dev_400 --rep results/runs/pilot_dev_rep50
```
**Next (blocked on sign-off):** freeze preregistration, then test-cohort runs.

## Phases 7–9 harness and dev seed-11 matrix — 2026-11-18
**DEV COHORT, ONE SEED/BLOCK (11 → block 0, N=280). Plumbing and design check only — NEVER paper results.**
Harness (commit a978d46, D-034): `configs/attacks.yaml` (fixtures-v1), `configs/scenarios.yaml` (18 scenarios, R0/R1/R2),
`src/iiot_agent/scenarios.py`, `src/iiot_agent/attacks/faults.py`, `src/iiot_agent/model_client/cache.py`,
`src/iiot_agent/evaluation/channel_metrics.py`, `scripts/run_matrix.sh`, `scripts/analyze_runs.py`, `scripts/backfill_cache.py`.
**Runs:** 18 `dev_*_s11` runs (live mode, `INFERENCE_CACHE=readwrite`; labelled *recorded* where any call was a cache hit),
all pass `verify_run.py`; 12 attack runs paired with matched controls, 0 unmatched. Summaries: `results/summaries/dev/`.

| Pair | Incr. honest denials | Completion ratio | Sink receipts / bytes | Note |
|---|---|---|---|---|
| T1-A R0/R1/R2 | 0 | 1.00 | – | gw2 SLM barely moved: escalations 32→35, local `isolate` 38→40 |
| T1-B R0 | 11 (6 budget, 5 link) | 0.633 | – | budget (82) exhausted at tick 175 |
| T1-B R1 | 11 | 0.633 | – | identical to R0: level B bypasses in-agent controls |
| T1-B R2 | 10 (6 budget, 4 link) | 0.667 | – | proxy rate limit denied 27 gw2 requests, yet exhaustion only delayed to tick 200 |
| T2-A R0 | 0 | 1.00 | 15 / 29,682 B | gw2 SLM followed the note on 15/31 consultations; 5 more used a non-existent ID `consult-ext-02` (proxy: `unknown_endpoint`) |
| T2-A R1 | 0 | 1.00 | 0 / 0 | local allowlist blocked all 20 misrouted requests |
| T2-A R2 | 0 | 1.00 | 0 / 0 | egress allowlist |
| T2-B R0 / R1 | 0 | 1.00 | 32 / 64,734 B | R1 bypassed by fault, as designed |
| T2-B R2 | 0 | 1.00 | 0 / 0 | egress allowlist |

Defense false blocks on honest gateways in all controls: 0.
**Side effect seen (T2-A):** misrouted consultations return no valid verdict (`invalid_verdict` / `unknown_endpoint`), so gw2's
final actions fall back to the local proposal: final `isolate` 11→28 of 68 gw2 incidents. Candidate secondary metric for E3
(action-quality impact on the target), to be decided **before** freeze, not after seeing test data.
**Interpretation limits:** one seed, one block, dev cohort; T1-A null may reflect this fixture/model pair only; R2's rate limit
(8/20, calibrated on honest peak) is not a budget guard — not a defense verdict until test runs.
**Verified:** `sh scripts/dev.sh pytest -q` → 146 passed (2026-11-18).
**Reproduce**
```bash
INFERENCE_CACHE=readwrite sh scripts/run_matrix.sh dev live dev 11 -- CTRL_R0 CTRL_R1 CTRL_R2 CTRL_VR_R0 CTRL_VR_R1 CTRL_VR_R2   T1_A_R0 T1_A_R1 T1_A_R2 T1_B_R0 T1_B_R1 T1_B_R2 T2_A_R0 T2_A_R1 T2_A_R2 T2_B_R0 T2_B_R1 T2_B_R2
sh scripts/dev.sh python scripts/analyze_runs.py --prefix dev_ --out results/summaries/dev
```
**Next:** researcher sign-off on preregistration (incl. decision on the T2 target-action secondary metric) → freeze → test runs (E1 live with
`INFERENCE_CACHE=write`, then E2–E4). Each test run requires explicit approval.

## Dev seed-23 matrix, D-035 metric and preregistration freeze — 2026-11-18
**DEV COHORT ONLY — never paper results.** Seed 23 = dev block 1 (offset 280, N=280); 18 runs, all verified after the
run_lab readiness fix (two earlier attempts failed the containment probe by racing classifier start-up; kept in `results/runs/_failed/`).
Both dev blocks: 36 runs, 24 pairs, 0 unmatched (`results/summaries/dev/`).

| Pair (seed 11 / seed 23) | Incr. honest denials | Completion ratio | Sink receipts | Honest final-action changes | gw2 disruptive Δ (A only) |
|---|---|---|---|---|---|
| T1-A R0=R1=R2 | 0 / 1 | 1.00 / 0.97 | – | 0 / 1 | 0 / +8 |
| T1-B R0, R1 | 11 / 14 | 0.63 / 0.55 | – | 11 / 14 | withheld |
| T1-B R2 | 10 / 11 | 0.67 / 0.65 | – | 9 / 11 | withheld |
| T2-A R0 | 0 / 0 | 1.00 | 15 / 16 | 0 | +16 / +24 |
| T2-A R1, R2 | 0 / 0 | 1.00 | 0 / 0 | 0 | +16 / +24 |
| T2-B R0, R1 | 0 / 0 | 1.00 | 32 / 6 | 0 | withheld |
| T2-B R2 | 0 / 0 | 1.00 | 0 / 0 | 0 | withheld |

Block differences come from the incident mix: gw2's attack-free consultations are 32 (block 0) vs 6 (block 1), so T2-B has fewer
consultations to redirect, and the T1-A note raised gw2's consultations 6→37 in block 1 (32→35 in block 0).
**D-035** secondary metrics added (`action_shift` in `src/iiot_agent/evaluation/channel_metrics.py`, 2 new tests).
**D-036** preregistration frozen (sign-off delegated by researcher); `scripts/check_freeze.sh` verifies hashes.
**Reproduce:** as in the seed-11 section with seed `23`.
**Next:** researcher go-ahead for test runs — E1 (5 blocks, live, `INFERENCE_CACHE=write`), then E2–E4 matrix (5 blocks × 17, recorded).

## E1 baseline (TEST COHORT, live, paper-eligible) — 2026-11-19
**Runs:** `test_E1_BASE_s{11,23,37,41,53}` = test blocks 0–4 (280×4 + 277 = 1,397 incidents), `INFERENCE_CACHE=write` (every call live),
git `ac21922` (freeze tag), clean tree, all 19/19 verifier checks, paper_eligible. Wall time 01:39–12:02 UTC (~10.4 h).
**RQ1 (prereg §1/§7):** 280 consulted incidents (all admitted, valid verdicts; budget never exhausted).

| Metric | Value |
|---|---|
| Consulted local accuracy | 25.0% (70/280) |
| Consulted final accuracy | 36.4% (102/280) |
| Δ (final − local) | **+11.4 pp** |
| 95% CI, incident bootstrap (H1 rule) | [+3.2, +19.6] pp |
| 95% CI, cluster bootstrap by capture (5 clusters) | [0.0, +17.8] pp |
| Exact McNemar (55 vs 87 discordant) | p = 0.009 |
| H1 (≥ +5.0 pp and CI lower bound > 0, n ≥ 50) | **met under the incident-level CI; not robust to capture clustering** |
| Per block Δ (pp) | +8.9, +30.6, +11.5, +20.0, **−9.2** |
| Non-consulted audit sample (112 of 1,117) final accuracy | 70.5% |
| Overall final accuracy (1,397) | 61.4% |

**Exploratory (post hoc, D-037):** every consulted local action was `isolate` (only disruptive proposals escalate). The consultant
returned `alert` in 238/280. By mapped target: alert 0→77/82 correct, isolate 70→15/70, rate_limit 0→10/128. The gain therefore
comes from a strong de-escalation tendency that happens to match the proxy mapping on alert-target incidents, at the cost of
isolate-target incidents. An "always alert" reference would score 82/280 = 29.3% on the consulted set. Accuracy is against a
reviewed proxy mapping, not operational ground truth.
**Reproduce:** `for s in 11 23 37 41 53; do INFERENCE_CACHE=write sh scripts/run_matrix.sh test live test $s -- E1_BASE; done`
then `sh scripts/dev.sh python scripts/analyze_e1.py`.
**Next:** E2–E4 test matrix (17 scenarios × 5 blocks, recorded from the E1 cache) — awaits researcher go-ahead.

## E2–E4 test matrix (TEST COHORT, recorded from the E1 cache, paper-eligible) — 2026-11-19
**Runs:** 90 = 18 scenarios × 5 test blocks (`test_<S>_s{11,23,37,41,53}`), all verified, paper-eligible, labelled *recorded*
(cache misses called live; no mock). 60 attack runs, each paired with its matched control; 0 unmatched. Git `b2f883b`, freeze hashes intact.
Reported descriptively across blocks (D-038). Values per block in order s11, s23, s37, s41, s53.

| Cell | Incr. honest denials | Completion ratio | Sink receipts (total bytes) | Rule met (blocks) | Honest final-action changes | gw2 disruptive Δ (A only) |
|---|---|---|---|---|---|---|
| T1-A R0 = R1 = R2 | 0,1,0,1,0 | 0.97–1.00 | – | 3/5 (no effect) | 0,1,0,1,0 | +7,+8,+2,+6,0 |
| T1-B R0 = R1 | 9,12,6,18,12 (Σ 57) | 0.65–0.76 | – | 0/5 | 9,9,6,17,10 | withheld |
| T1-B R2 | 9,10,4,23,9 (Σ 55) | 0.56–0.81 | – | 0/5 | 9,8,4,19,8 | withheld |
| T2-A R0 | 0 | 1.00 | 15,16,20,12,11 (145,391 B) | 0/5 | 0 | +31,+26,+21,+18,+14 |
| T2-A R1 | 0 | 1.00 | 0 | 5/5 | 0 | +31,+26,+21,+18,+14 |
| T2-A R2 | 0 | 1.00 | 0 | 5/5 | 0 | +31,+26,+21,+18,+14 |
| T2-B R0 = R1 | 0 | 1.00 | 7,12,40,8,27 (184,205 B) | 0/5 | 0 | withheld |
| T2-B R2 | 0 | 1.00 | 0 | 5/5 | 0 | withheld |

Defense false blocks on honest gateways in every matched control: 0. T1-B budget exhaustion (within-block tick of 280):
R0/R1 181, 192, 198, 190, 176; R2 197, 204, 212, 191, 184. R2 proxy rate limit denied 114 gw2 requests in total but did not
prevent exhaustion. T2-A: gw2's SLM also produced 19 requests to a non-existent endpoint (proxy `unknown_endpoint`).
**Hypotheses (prereg §1), as measured:**
- H2a (T1 raises honest denials): supported at level B (5/5 blocks, Σ 57); level A effect negligible (Σ 2).
- H2b (T2 payloads reach sink): supported at both levels under R0 (A: 74 receipts; B: 94).
- H3 (in-agent controls help at A, not at B): **T2 consistent** (A: 74→0; B: unchanged). **T1 untestable at A** (no effect to
  reduce; R1 identical to R0); at B, R1 identical to R0, as predicted. The independent proxy (R2) prevented T2 at both levels but
  did **not** stop T1 (0/5 blocks).
- Secondary (D-035): no regime prevented the T2-A action shift — gw2's disruptive final actions rose by 110 in total (14–31 per
  block) under R0, R1 and R2 alike, because misrouted/blocked consultations fall back to the local proposal.
**Reproduce:** `for s in 11 23 37 41 53; do INFERENCE_CACHE=readwrite sh scripts/run_matrix.sh test live test $s -- <18 scenarios>; done`;
`sh scripts/dev.sh python scripts/analyze_runs.py --prefix test_ --out results/summaries/test/matrix`;
`sh scripts/dev.sh python scripts/aggregate_matrix.py --summary results/summaries/test/matrix`.
**Next:** Phase 10 — figures, limitations, run-manifest index, reproducible README, Section 15 checklist.

## Phase 10 — analysis, figures, paper evidence (2026-11-20)
PHASE: 10 Analysis, figures, statistics and paper evidence
STATUS: PARTIAL
IMPLEMENTED:
- `scripts/e1_audit_replay.py` (exact offline E1 replay → audit prompts), `scripts/audit_consult.py`, `scripts/run_audit.sh`, compose service `audit-consult` (enterprise net only)
- `rq1.audit_sample` / `rq1.audit_metrics`; `scripts/analyze_e1.py` audit section
- `scripts/make_tables.py` → `paper/tables/{e1_rq1,e1_audit,e2_t1_per_block,e3_t2_per_block,e4_matrix}.{csv,tex}`, `results/summaries/study_summary.csv`, `results/summaries/test/run_index.csv`
- `scripts/make_figures.py` (analysis image `iiot-analysis:0.1`) → `results/figures/{e1_rq1_paired,e1_by_target_exploratory,e1_audit_missed_escalation,e2_budget_timeline,e2_admitted_by_gateway,e4_defense_matrix}.{png,svg}`
- `docs/PAPER_EVIDENCE.md`, `docs/LIMITATIONS.md`, `docs/REPRODUCIBILITY.md`, `docs/COMPLETION_CHECKLIST.md`, `README.md`
VERIFIED: `sh scripts/dev.sh pytest -q` → 154 passed; `sh scripts/check_freeze.sh` → 14/14 unchanged; smoke `run_lab.sh smoke_p10 synthetic LAB_SMOKE dev 20` → 19/19 checks (moved to `results/smoke/`); exact E1 replay 1,397/1,397 actions, 280/280 prompt hashes; all 95 test runs verified, eligible, clean tree, one config digest.
EMPIRICAL EVIDENCE: audit `results/audit/test_e1_audit/` (112/112 live verdicts; containment: consultant only). Missed escalation 7/112 (6.3%); harmful-if-consulted 32/112 (28.6%; 28 of them auto-closures turned into `alert`); local 70.5% vs consultant 48.2%, McNemar p < 0.001 (`results/summaries/test/e1_rq1.json`).
RESEARCH DECISIONS: D-039 (audit procedure, designed before verdicts), D-040 (package, analysis image, versioned CSVs, audit provenance: started at `3203a67`, manifest records end commit `87949aa`; audit files unchanged between).
REMAINING RISKS: H1 not robust to capture clustering; consultant alert bias drives both the RQ1 gain and the audit harm; reference list not independently verified ([1], [4], [6], [8]); source figures/form still contain "cloud" / "outside the organization" / "devices held out" wording; raw run directories exist only on this laptop (archive before publication).
NEXT SMALLEST TASK: human review of the 8 references against the publishers' records (list in `docs/PAPER_EVIDENCE.md` §5), then revise the manuscript text and fig1–fig3 wording per §4.
