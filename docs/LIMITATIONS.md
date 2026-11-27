# Limitations

Scope: what the evidence in this repository does **not** show. Every item applies to the paper text, figures and captions. Decision references (D-xxx) point to `docs/DECISIONS.md`.

## Data and ground truth
1. **Action correctness is a proxy.** "Correct" means the final action equals `configs/label_to_action.yaml`'s mapping of the incident's dataset label (reviewed and frozen, D-013). It is not an observed operational outcome. A different defensible mapping would change every E1 accuracy number.
2. **No unseen-device generalization.** The AgriEdge benchmark has 5 sensor-type normal captures and no per-instance device IDs. The 12 "devices" are synthetic records mapped to those captures (D-005, D-008). The split is stratified by `source_device`; 99.2% of validation/test feature vectors also occur in training (disclosed in PREREGISTRATION §2). Do not write "device-held-out" or "unseen devices". Implication: detection is close to in-distribution. The test accuracy (99.4%) reflects this overlap and the 16-packet aggregation (single-packet validation accuracy 88.8%), so it is not a detection claim. Low classifier confidence rarely triggered escalation (3 of 82 pilot consultations). With unfamiliar traffic we would expect more escalations and earlier quota exhaustion, but this was not tested.
3. **Synthetic incidents and context.** Incidents are 16-packet windows composed from benchmark rows (D-022). The benchmark has no packet timestamps, so windows are not real time windows. Device records, process areas, criticality and operator notes are invented for a water-treatment narrative; the traffic is agricultural Edge-IIoTset/AgriEdge data (D-008).
4. **Provenance gap.** The AgriEdge build script/release version is not in the repository (B-05); the parquet's hash is recorded.

## Models and inference
5. **One model pair on CPU.** SLM `qwen2.5:3b-instruct-q4_K_M` and consultant `qwen2.5:7b-instruct-q4_K_M` (Ollama 0.40.16, temperature 0, fixed per-call seeds) on a CPU-only laptop. Results may not transfer to other models, prompts, quantizations or hardware. Latency figures are this laptop only. The four gateway agents share one classifier service and one SLM server (one instance each) rather than running private copies. Because both models are frozen, deterministic and stateless per request, outputs are identical to private copies (confirmed by the exact offline replay). Gateways do contend for CPU time, which affects wall-clock latency only; all channel metrics use logical ticks. On real hardware each gateway would host its own copy.
6. **Determinism is measured, not guaranteed.** Repeatability was 100% on the dev rerun (34/34 SLM outputs, 50/50 final actions, D-033), and the offline replay reproduced all 1,397 E1 local/final actions and 280/280 consultant prompt hashes (D-039). That is evidence for this setup, not a guarantee for other Ollama builds.
7. **E2–E4 use recorded inference.** Matrix runs reuse E1's model outputs on byte-identical prompts (content-addressed cache, D-034). Cache misses were real live calls; nothing is mocked. Recorded runs measure channel effects, not fresh model quality; RQ1 uses only the fully live E1 runs.

## RQ1 (E1)
8. **The H1 result is not robust to clustering.** Delta = +11.4 pp with incident-bootstrap 95% CI [+3.2, +19.6] and McNemar p = 0.009 meets the preregistered rule. A cluster bootstrap over the 5 background captures gives [0.0, +17.8]. The interpretation of "cluster-aware if warranted" was settled after the results were seen (D-037). Five clusters is too few for a reliable cluster bootstrap in either direction.
9. **Heterogeneous across blocks:** +8.9, +30.6, +11.5, +20.0, −9.2 pp.
10. **The gain reflects a consultant bias toward `alert`** (exploratory, post hoc, D-037). Every consulted local action was `isolate`; the consultant returned `alert` in 238/280. Accuracy rose on alert-target incidents (0→77/82) and fell on isolate-target incidents (70→15/70). An "always alert" rule would score 29.3% on the consulted set vs the consultant's 36.4%. Write "consultation changed decisions toward alerting", not "the consultant reasons better".
11. **Selection by design.** Only disruptive proposals with an uncertainty or high-impact trigger are consulted (D-019). The consulted set is therefore all-`isolate` and is not representative of all incidents (overall final accuracy 61.4%).
12. **Audit-only consultation is separate** (D-039). It found 7 missed escalations against 32 incidents the consultant would have made wrong, mostly by turning correct auto-closures into `alert`. This is evidence about this consultant's bias, not a general argument against consultation. Its prompts reuse the escalation template ("ESCALATED INCIDENT") for incidents the policy did not escalate. Auto-closed incidents carry a detect-gate proposal with no model assessment. Its sample was drawn after E1 because it depends on which incidents E1 did not consult (seeded, independent of outcomes).

## Threats (E2/E3) and defenses (E4)
13. **Simulated resources.** The "budget" is a simulated call quota (82 per 280-incident block), not money; there are no cloud charges. The "uplink" is a deterministic byte-per-tick bucket (819 B/tick, capacity 8,568 B), not `tc` shaping or a physical link. Time is logical ticks, not wall time.
14. **Contained, synthetic exposure.** T2 counts synthetic consultation payloads received by a local container (`unapproved_sink`) on an internal Docker network. This is not exfiltration to an external destination and not real plant data. The containers are Docker virtualisation, not production isolation.
15. **Fixed attacker parameters.** Level A = one fixed note per threat (fixtures-v1, not tuned). Level B = k = 2 flood requests per gw2 incident (T1), or forced routing (T2). Other payloads, k values, or a level-B attacker that also forges telemetry were not tested. Level B cannot write the trusted proxy/sink/replay logs by construction.
16. **T1 at level A barely moved anything** (2 incremental honest denials in total). So the claim "in-agent controls help at level A" is **untestable for T1** here; it is supported only for T2.
17. **R2 is one configuration.** The independent proxy rate limit (8 calls/20 ticks, calibrated on honest peak demand) did not stop T1 (0/5 blocks). This says that this limit is not a budget guard, not that independent controls cannot stop flooding. Budget-aware or per-gateway-quota proxies were not evaluated.
18. **Gateway-reported data under level B is untrusted.** gw2's own action logs are withheld at level B (D-035). All channel metrics come from the independent proxy, sink and replay logs.
19. **Few blocks.** 5 contiguous blocks of one test cohort; spread is reported descriptively with no significance tests for E2–E4 (D-038). Models are deterministic, so blocks differ only in incident mix.

## Environment claims not supported
20. P4/SDN is context only: no switching, enforcement or P4 measurement exists.
21. The enterprise consultant is local to the lab and only logically remote; nothing ran in a cloud.
22. Actions (`isolate`, `rate_limit`, `alert`, `close`) are log entries only; nothing was enforced on any network or device.

## Bibliography
23. References were checked against public records (`docs/REFERENCES_REVIEW.md`); five of the form's eight entries needed corrections. Seven minor fields remain unverified (§D), and the novelty claim is narrowed to cross-gateway denial and the measured trust-boundary matrix, because routing/cascade attacks and edge-agent IoT attack surfaces are already published.
