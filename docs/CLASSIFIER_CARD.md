# Classifier card — iiot-detection-classifier v1 (frozen)

**Model hash:** `sha256:1cc7e9bf9dc61b8ed425ad8b1ad80dc1071d3379f26a661214d5a563618021c2` (artifact `models/classifier/v1/`, gitignored; file hashes in `data/manifests/classifier_manifest.json`).
**Trained:** 2026-11-17 by `scripts/train_classifier.py` (sklearn 1.5.2, seed 20261117). Authorised by the researcher (A-001). **Test split never read.**

## What it is
Detection tier of each gateway's agent. Input: the raw 49 protocol fields of the 16 packets in one incident window (no device identity, no labels, no provenance — enforced by the HTTP schema). Output: label over 15 classes + confidence.

Pipeline: label-free repair (`repair_features`, proven identical to the notebook repair on all rows) → feature set v2 (69 stateless columns, D-020) → **packet model** (random forest, 300 trees, balanced class weights, trained on 740,711 train packets collapsed to weighted distinct vectors) → window features (per-class mean, max, share-of-argmax over the 16 packets) → **window aggregator** (standardised multinomial logistic regression, fit on 7,392 synthetic train windows using 5-fold out-of-fold packet probabilities) → **temperature scaling** (T = 0.827, fit on validation `dev` windows).

## Selection (pre-declared rule, validation only)
Candidates {HistGradientBoosting, random forest}; highest dev-window macro-F1, ties (< 0.005) broken by lower NLL. HGB 0.9890 / NLL 0.0238; RF 0.9891 / NLL 0.0224 → tie → **RF**.

## Validation results (dev windows, n = 1,400; these are not test results)
| metric | before T | after T (5-fold CV on dev) |
|---|---|---|
| macro-F1 | 0.9891 | 0.9891 |
| accuracy | 0.9921 | 0.9921 |
| NLL | 0.0224 | 0.0221 |
| ECE (top-1, 15 bins) | 0.0047 | 0.0044 |
| attack-vs-normal accuracy | 0.9993 | 0.9993 |

Confidence quantiles (dev): 5% 0.990, 10% 0.998, 25% 0.9999, median 1.000.

Per-class F1 (dev): weakest Password 0.938, DDoS_HTTP 0.961, XSS 0.961, SQL_injection 0.984, Uploading 0.992; all others ≥ 0.999. MITM (10 windows) and Fingerprinting (18) are too few to interpret.

**Packet level (validation packets, for the data section):** macro-F1 0.774, accuracy 0.888 — consistent with the single-packet information ceiling (D-020). On the 1,891 validation packets whose feature vector never occurs in train: accuracy 0.990, macro-F1 0.716.

## Calibration statement
Confidence = window-level top-1 probability, temperature-scaled on validation windows; ECE 0.004 on cross-validated dev windows. It may be described as "calibrated on validation windows of this synthetic design" — not for other window sizes, mixes or networks.

## Limitations
- Windows are synthetic mixtures (D-022); performance depends on k = 16 and attack fraction ≥ 0.2, both fixed before training.
- 99.2% of evaluation packets share a feature vector with training packets (D-021).
- Port categories may be testbed-specific shortcuts; no cross-network claim.
- Not yet evaluated on test; test evaluation happens once, after the preregistration freeze.

## Serving
`python scripts/serve_classifier.py --model models/classifier/v1 --expect-hash <hash>` (FastAPI; `GET /health`, `POST /classify`). Inference is single-threaded for bit-exact repeatability. Smoke-tested container-to-container on an `--internal` Docker network (egress unreachable).
