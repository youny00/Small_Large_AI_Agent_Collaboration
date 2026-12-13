# Reproducibility

How to rebuild every reported number from the raw dataset, in order. All Python runs in pinned containers; experiments run on internal-only Docker networks with no egress.

## 1. Environment (as used)

| Item | Value |
|---|---|
| Host | Windows 11, Intel i5-1334U (10 cores), 16 GB RAM, **no GPU**; Git Bash for scripts |
| Docker | Docker Desktop 29.x, VM memory 12.5 GB (`%USERPROFILE%\.wslconfig`: 12 GB, 10 CPUs, 4 GB swap) |
| Dev/lab image | `iiot-dev:0.2` from `docker/dev.Dockerfile` (`python:3.11-slim@sha256:07d48240…`, `requirements*.txt` pinned) |
| Analysis image | `iiot-analysis:0.1` from `docker/analysis.Dockerfile` (= dev image + `matplotlib==3.9.2`), figures only |
| Model server | `ollama/ollama:0.40.16@sha256:910d0d81…` |
| SLM | `qwen2.5:3b-instruct-q4_K_M`, digest `sha256:357c53fb…` (volume `iiot_ollama_slm`) |
| Consultant | `qwen2.5:7b-instruct-q4_K_M`, digest `sha256:845dbda0…` (volume `iiot_ollama_consultant`) |
| Options | temperature 0, top_p 1, num_ctx 4096; SLM seed = `call_seed(SEED, incident_id)`, consultant seed = first 8 hex of SHA-256(incident_id) |

Model weights are pulled once with Internet into the two external volumes (D-028, D-030); every experiment then runs on `internal: true` networks. The lab refuses to start if a served model digest differs from `configs/models.yaml`.

Host Python is not used (Windows Smart App Control blocks native wheels, D-003). `sh scripts/dev.sh <cmd>` runs `<cmd>` in `iiot-dev:0.2` with `--network none`; `sh scripts/analysis.sh <cmd>` does the same in the analysis image.

## 2. Inputs and frozen state

- Dataset: `data/agriedge_benchmark.parquet`, SHA-256 `edc62708…30c0fd` (not in Git).
- Frozen preregistration: tag `prereg-freeze-v1`; `sh scripts/check_freeze.sh` must print `14/14 frozen files unchanged`.
- Frozen classifier: `models/classifier/v1`, `sha256:1cc7e9bf…` (not in Git; reproducible by step 3).

## 3. Pipeline (in order)

```bash
# 0. tests (~3 min)
sh scripts/dev.sh pytest -q

# 1. data audit, split, incidents, classifier (Phases 1-2; deterministic, reproduces recorded hashes)
sh scripts/dev.sh python scripts/audit_data.py --config configs/study.yaml
sh scripts/dev.sh python scripts/make_split.py --config configs/study.yaml
sh scripts/dev.sh python scripts/prepare_incidents.py --config configs/study.yaml
sh scripts/dev.sh python scripts/train_classifier.py --config configs/study.yaml

# 2. E1 baseline: 5 test blocks, all live (~10.4 h on the host above)
for s in 11 23 37 41 53; do INFERENCE_CACHE=write sh scripts/run_matrix.sh test live test $s -- E1_BASE; done

# 3. E2-E4 matrix: 18 scenarios x 5 blocks, recorded from the E1 cache (~9.5 h)
for s in 11 23 37 41 53; do INFERENCE_CACHE=readwrite sh scripts/run_matrix.sh test live test $s -- \
  CTRL_R0 CTRL_R1 CTRL_R2 CTRL_VR_R0 CTRL_VR_R1 CTRL_VR_R2 T1_B_R0 T1_B_R1 T1_B_R2 \
  T2_B_R0 T2_B_R1 T2_B_R2 T1_A_R0 T1_A_R1 T1_A_R2 T2_A_R0 T2_A_R1 T2_A_R2; done

# 4. E1 audit-only consultation (D-039): exact offline replay, then 112 live consultant calls (~1.5 h)
sh scripts/dev.sh python scripts/e1_audit_replay.py
sh scripts/run_audit.sh test_e1_audit results/summaries/test/e1_audit_prompts.jsonl

# 5. analysis, tables, figures (minutes)
sh scripts/dev.sh python scripts/analyze_e1.py
sh scripts/dev.sh python scripts/analyze_runs.py --prefix test_ --out results/summaries/test/matrix
sh scripts/dev.sh python scripts/aggregate_matrix.py --summary results/summaries/test/matrix
sh scripts/dev.sh python scripts/make_tables.py
sh scripts/analysis.sh python scripts/make_figures.py
```

**Rerun prefix length matters.** The run id (`<RUN_PREFIX>_<SCENARIO>_s<SEED>`) is part of every consultation request, so it counts toward the payload bytes that the modeled uplink meters. To replay a reported run exactly, use a prefix of the same length as `test`, i.e. 4 characters (for example `redo`). Example: on 2026-12-06 a rerun of `T1_B_R0` on seed 11 used the prefix `repro`, which made every request 1 byte larger. Near uplink saturation, that moved one honest denial (gw3 at tick 153: 10 honest denials instead of 9; gw2 admitted 54 instead of 53). The rest of the 183-request proxy sequence was identical. The matched control `CTRL_R0` was reproduced exactly.

Every lab run is verified by `scripts/verify_run.py` (called by `run_lab.sh`; 18–19 checks: completeness, log-only actions, config unchanged during run, proxy/sink/consultant reconciliation, containment probes). `run_matrix.sh` stops at the first failed verification. Analysis scripts refuse unverified, ineligible, dirty-tree or mocked runs.

## 4. What reproduces exactly, and what was checked

| Check | Result |
|---|---|
| Rebuild of split/incidents/classifier | identical hashes (recorded in `data/manifests/split_manifest.json`, `incidents_manifest.json` and `classifier_manifest.json`) |
| Dev rerun repeatability | 34/34 SLM outputs, 50/50 final actions (D-033) |
| Offline replay of all 5 E1 blocks from recorded SLM outputs | 1,397/1,397 local and final actions; 280/280 consultant prompt SHA-256 (`results/summaries/test/e1_audit_prompts.replay.json`) |
| Config digest across all 95 test runs | single digest `sha256:a318a595…` (`results/summaries/test/run_index.csv`) |
| Commits | E1 at `ac21922` (freeze tag); matrix at `b2f883b`; frozen files unchanged between them |
| Hands-on rerun by the author (2026-12-06) | tests 154/154; freeze 14/14; full analysis rebuilt from the 95 run logs with no change to any `.csv`/`.json` and byte-identical `.png` figures (`.svg` differ only in date stamp and random element ids); offline E1 replay 1,397/1,397 actions, 280/280 prompts; lab reruns `redo_CTRL_R0_s11` and `redo_T1_B_R0_s11` (recorded inference) give metrics identical to the `test_` runs, apart from the run id and the cache/live provenance counter |
| Fresh live E1 rerun, block 11 (2026-12-06, `INFERENCE_CACHE=off`, same host) | `redo_E1_BASE_s11` vs `test_E1_BASE_s11`: all 174 SLM calls and all 45 consultant calls served live; 0 differences in SLM prompts or raw outputs, consultant prompts or raw outputs, local actions, escalation decisions and final actions (280/280). Comparison: `sh scripts/dev.sh python -I scripts/compare_e1_runs.py test_E1_BASE_s11 redo_E1_BASE_s11` |

Fresh live reruns on a different machine or Ollama build may differ in individual model outputs (CPU inference is expected but not guaranteed to be bit-identical); the recorded cache (`results/cache/`, not in Git) lets the E2–E4 matrix be replayed exactly.

## 5. Artifacts and where they live

| Artifact | Path | In Git |
|---|---|---|
| Per-run logs, manifests, validation reports | `results/runs/<run_id>/` | no (local only) |
| Inference cache | `results/cache/` | no |
| Audit verdicts | `results/audit/test_e1_audit/` | no |
| Run index (manifest pointers) | `results/summaries/test/run_index.csv` | yes |
| Tidy per-run metrics | `results/summaries/study_summary.csv`, `results/summaries/test/matrix/*.jsonl` | yes |
| RQ1 + audit statistics | `results/summaries/test/e1_rq1.json` | yes |
| Cross-block aggregate | `results/summaries/test/matrix/aggregate.json` | yes |
| Paper tables | `paper/tables/*.csv`, `*.tex` | yes |
| Figures | `results/figures/*.png`, `*.svg` | yes |

Raw run directories are kept on the original machine only; archive them (e.g. a dated tarball with SHA-256) before publication so that every manifest path in `run_index.csv` stays resolvable.
