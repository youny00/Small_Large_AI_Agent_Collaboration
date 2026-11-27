# When the Agent Decides Alone

Research code and evidence for *When the Agent Decides Alone: Threats to Small–Large Collaboration in Agentic Incident Management for Industrial IoT* (Humayoun Karimi, University of Regina). The manuscript source is in [`paper/main.tex`](paper/main.tex).

Four simulated edge gateways (intake, chemical dosing, filtration, distribution) each run an incident-management agent:
- a frozen traffic classifier detects;
- a prompted 3B small language model investigates and proposes an action;
- a rule-based policy decides whether to consult a larger 7B model in the enterprise zone.

Gateway `gw2` is the target in the threat scenarios:
- **T1:** escalation flooding of a shared consultation quota.
- **T2:** misrouting consultations to an unapproved endpoint.

Each threat is run at two attacker levels: A, untrusted text injected into gw2's operator notes; B, a simulated compromise of gw2's software. Each is tested under three defense regimes: R0, none; R1, in-agent controls; R2, independent controls at the consultation proxy.

**Everything is offline and contained.** All services run in local Docker containers on internal-only networks. Actions (`isolate`, `rate_limit`, `alert`, `close`) are log entries only, and the "unapproved endpoint" is a local container. The consultation budget is a simulated quota, not money, and the uplink is modeled. Incidents are built from packet records of a public benchmark and delivered as structured data; no packets are replayed and no attacks are generated against any system.

## Where things are

| What | Where |
|---|---|
| Manuscript (LaTeX, IEEEtran) and its figures | [paper/main.tex](paper/main.tex), [paper/figures/](paper/figures/), [results/figures/](results/figures/) |
| Results and claims → evidence | [docs/PAPER_EVIDENCE.md](docs/PAPER_EVIDENCE.md) |
| Plain-language explanations | [docs/PROJECT_EXPLAINED.md](docs/PROJECT_EXPLAINED.md), [docs/RESULTS_EXPLAINED.md](docs/RESULTS_EXPLAINED.md), [docs/EQUATIONS_AND_REVISION_EXPLAINED.md](docs/EQUATIONS_AND_REVISION_EXPLAINED.md) |
| Limitations | [docs/LIMITATIONS.md](docs/LIMITATIONS.md) |
| Full reproduction guide | [docs/REPRODUCIBILITY.md](docs/REPRODUCIBILITY.md) |
| Preregistration (frozen before any test run) | [docs/PREREGISTRATION.md](docs/PREREGISTRATION.md), [docs/PREREGISTRATION_FREEZE.md](docs/PREREGISTRATION_FREEZE.md) |
| Every design decision, with dates | [docs/DECISIONS.md](docs/DECISIONS.md) |
| Status and completion checklist | [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md), [docs/COMPLETION_CHECKLIST.md](docs/COMPLETION_CHECKLIST.md) |
| Data audit, classifier card | [docs/DATA_AUDIT.md](docs/DATA_AUDIT.md), [docs/CLASSIFIER_CARD.md](docs/CLASSIFIER_CARD.md) |
| Paper tables, aggregated results | [paper/tables/](paper/tables/), [results/summaries/](results/summaries/) |
| Run index (every test run → manifest, commit, config digest) | [results/summaries/test/run_index.csv](results/summaries/test/run_index.csv) |

## Layout

```
configs/       study, scenarios, attacks, networks, models, devices, incidents, label->action mapping (frozen)
src/iiot_agent/
  data/        audit, repairs, split, incidents, synthetic device context
  classifier/  frozen window classifier + HTTP service
  agent/       agent loop, rule-based escalation policy, prompts, history
  model_client/ Ollama client, content-addressed inference cache, synthetic mocks (tests only)
  services/    lab services: gateway, quota proxy, consultant API, sink, replay
  attacks/ defenses/ evaluation/ scenarios.py
scripts/       entry points (run_lab.sh, run_matrix.sh, run_audit.sh, analyze_*.py, make_*.py, ...)
tests/         154 tests (split integrity, leakage, schemas, policy, containment, metrics, ...)
compose.yaml   the contained lab (3 internal networks; the proxy is the only cross-zone service)
paper/         manuscript, bibliography, figures, generated tables
results/       aggregated summaries and figures (raw per-run logs are not in Git, see below)
```

## What this repository contains, and what it does not

**Included:**
- all code, frozen configurations, tests and manifests (with SHA-256 hashes of every data product);
- the preregistration;
- the aggregated results behind every table and figure;
- the manuscript.

**Not included:**

| Item | Size | How to get it |
|---|---|---|
| Raw per-run logs (`results/runs/`, 95 test runs), inference cache (`results/cache/`), audit run (`results/audit/`), frozen classifier (`models/classifier/v1/`) | ~270 MB | To be archived on Zenodo with a DOI, which will be linked here. The classifier can also be rebuilt exactly (step 2 below). |
| AgriEdge benchmark (`data/agriedge_benchmark.parquet`) | 37 MB | Public third-party derivative of Edge-IIoTset (Galal, arXiv:2608.15761); not redistributed. SHA-256 `edc62708ad8f719970082f84f8702b9d89562d387bf7c889a9259d963830c0fd`. |
| Language-model weights | ~6.6 GB | Pulled with Ollama by tag and checked against the digests in `configs/models.yaml` (step 4 below). |

## How to reproduce

**Requirements:**
- Docker (Desktop or Engine), with about 12 GB of memory assigned for live runs;
- a POSIX shell (Linux, macOS or Git Bash on Windows);
- about 15 GB of free disk.

No GPU is needed. All Python runs inside a pinned container (`sh scripts/dev.sh <command>`, with no network access). Nothing needs to be installed on the host apart from Docker.

### 1. Tests and preregistration check (minutes, no data needed)

```bash
sh scripts/dev.sh pytest -q        # builds the pinned dev image on first use (needs internet once)
sh scripts/check_freeze.sh         # expects: 14/14 frozen files unchanged at HEAD
```

Tests that need the benchmark file or the trained classifier are skipped until steps 2–3 are done.

### 2. Data, split, incidents and classifier (deterministic)

Place the benchmark file at `data/agriedge_benchmark.parquet` and check its SHA-256 (above). Then:

```bash
sh scripts/dev.sh python scripts/audit_data.py --config configs/study.yaml
sh scripts/dev.sh python scripts/make_split.py --config configs/study.yaml
sh scripts/dev.sh python scripts/prepare_incidents.py --config configs/study.yaml
sh scripts/dev.sh python scripts/train_classifier.py --config configs/study.yaml
sh scripts/dev.sh pytest -q        # now also checks split integrity, leakage and the classifier
```

The outputs must match the hashes recorded in `data/manifests/` (split assignment, incidents, classifier `sha256:1cc7e9bf…`).

### 3. Contained lab smoke test with mock models (minutes)

```bash
sh scripts/run_lab.sh smoke synthetic LAB_SMOKE dev 20
```

This starts the full lab (gateways, classifier, proxy, consultant API, sink, replay) on internal-only networks. It runs the containment probe and the run verifier, and uses mock models. Synthetic runs are never used as results.

### 4. Live models (once, needs internet)

```bash
docker volume create iiot_ollama_slm
docker volume create iiot_ollama_consultant
docker run -d --name pull-slm -v iiot_ollama_slm:/root/.ollama ollama/ollama:0.40.16
docker exec pull-slm ollama pull qwen2.5:3b-instruct-q4_K_M
docker rm -f pull-slm
docker run -d --name pull-cons -v iiot_ollama_consultant:/root/.ollama ollama/ollama:0.40.16
docker exec pull-cons ollama pull qwen2.5:7b-instruct-q4_K_M
docker rm -f pull-cons
```

The lab refuses to start if a served model digest differs from `configs/models.yaml`. After this step, all experiments run without network access.

### 5. Experiments and analysis

The exact commands for E1 (live, about 10 hours on a CPU-only laptop), E2–E4 (18 scenarios × 5 blocks, about 9.5 hours), the audit run and all analysis, table and figure scripts are in [docs/REPRODUCIBILITY.md](docs/REPRODUCIBILITY.md) §3.

The table and figure scripts read the raw per-run logs. Until the Zenodo archive is linked, the aggregated outputs they produced are versioned here: `results/summaries/` and `paper/tables/`.

## License

- **Code** (everything outside `docs/`, `paper/` and `results/`): MIT License, see [LICENSE](LICENSE).
- **Documentation, manuscript text, figures, tables and aggregated results** (`docs/`, `paper/`, `results/`): Creative Commons Attribution 4.0 International, see [LICENSE-CC-BY-4.0.md](LICENSE-CC-BY-4.0.md).

The Edge-IIoTset/AgriEdge data and the Qwen2.5 models are third-party works under their own licenses and are not distributed here.
