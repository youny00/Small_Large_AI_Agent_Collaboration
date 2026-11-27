# Reference review (2026-11-21)

Checked against public records only: arXiv abstract pages, the arXiv API and its HTML full text, Crossref, Semantic Scholar, and publisher or proceedings listings found by search. Only titles and IDs were queried. IEEE Xplore, Springer, ACM DL and dblp blocked automated reads, so some fields came from Crossref or search snippets; those cases are marked. The verified entries are in `paper/references.bib`; any field not fully confirmed carries an `UNVERIFIED` note there.

## A. Corrections to the Problem Validation Form's references

| Ref | Form says | Verified record | Fix |
|---|---|---|---|
| [1] Edge-IIoTset | IEEE Access 10, **pp. 40231–40248** | pp. **40281–40306**, DOI 10.1109/ACCESS.2022.3165809 | correct the pages |
| [2] Galal | arXiv:2608.15761, Aug. 2026 | matches (single author, v1 16 Aug 2026) | none |
| [3] CE-Agent | J. Cloud Computing, 2026, DOI s13677-026-00984-5 | matches; **vol. 15, no. 1, art. 154**, online 25 Sep 2026; authors match | add volume/article number. The form's claim that such frameworks put "privacy classification, redaction, **endpoint selection** … inside the edge agent" is broader than CE-Agent: its offloading threshold and the 620 → 1,120 token figures are verified. Support the privacy/routing part with PRISM, or narrow the sentence |
| [4] Tejero-Fernández & Sánchez-Macián | "below 0.07 **macro-F1**"; "**Sep.** 2025" | full text: "zero-shot and few-shot strategies yield very limited results, with all models achieving **F1-scores** below 0.07"; the F1 variant is **never specified**; only v1 exists, dated **3 Jul 2025** | write "F1 below 0.07 (zero/few-shot)" and "Jul. 2025". Fairness: the same paper reports fine-tuned LLMs at about 0.72–0.75 F1, so say "un-tuned" explicitly |
| [5] Sponge examples | EuroS&P 2021 | matches; pp. **212–231**, DOI 10.1109/EuroSP51992.2021.00024 | add pages/DOI |
| [6] Denial-of-wallet | "cost amplification reaching **14,293 times**" | abstract: maximum per-session cumulative **input reaches 14,293× the session's first-call input** (243 executions); raw history raises mean effective session cost by 21.2–35.9%. arXiv lists 15 authors | **misquoted**: rewrite as "cumulative input grew to 14,293× the first call's input", and cite as "J. Zhang et al." |
| [7] Greshake et al. | authors "Greshake, **Endres, Abdelnabi, Holz, Mishra**, Fritz" | Crossref/arXiv order: **Greshake, Abdelnabi, Mishra, Endres, Holz, Fritz**; AISec 2023, pp. **79–90**, DOI 10.1145/3605764.3623985 | fix the author order; add pages/DOI |
| [8] Ikbarieh et al. | "S. Ikbarieh, **K. Aryal**, and M. Gupta" | **Seif Ikbarieh, Maanak Gupta, Elmahedi Mahalal** (arXiv:2510.26941) | fix the authors. The form's claim that the pipeline "call[s] the large model on every detection … no invocation policy" is **not yet verified**; check the paper body before keeping it |

## B. Candidate references: verdicts

Verdict key: **Use** = cite; **Optional** = cite only if space allows; **Drop** = not relevant to this paper's claims.

| Paper (verified venue) | Verdict | Where / why |
|---|---|---|
| Minions — ICML 2025, PMLR 267:45682–45719 | **Use** | Background: on-device ↔ cloud LM collaboration motivated by cost (5.7× cheaper at 97.9% of frontier quality). Assumes honest participants |
| RouteLLM — ICLR 2025 | **Use** | Background: routing between strong/weak LLMs for cost; the escalation decision as an optimisation target |
| CE-Agent — J. Cloud Comput. 15:154, 2026 | **Use** | Already [3]; the offloading-threshold → cost curve |
| PRISM — AAAI 2026 (accepted, per arXiv) | **Use** | Edge-side privacy-aware routing decides what goes to the cloud. Supports the claim that privacy and routing decisions are placed in the edge component |
| Large–small collaboration survey (Bi et al.) — J. AI for Automation 1(2), 2026 | **Use** | Positions the collaboration pattern; includes agent-driven orchestration |
| SWARM-LLM — arXiv 2606.14711 | Optional | Edge SLMs decide local vs. cloud using uncertainty signals, close to the escalation rule. arXiv date inconsistency unresolved |
| CLSLog — FSE Companion '25, pp. 686–690 | Optional | Large/small model collaboration for log anomaly detection (security domain). Abstract not retrieved; verify content before citing |
| **Rerouting LLM Routers** (Shafran et al.) — COLM 2025 | **Use (essential)** | Query-independent "confounder gadgets" force routers to the strong model. Directly attacks the escalation decision (cost); the closest prior to T1 level A |
| **When Efficiency Backfires** (Sun et al.) — arXiv 2605.17288 | **Use (essential)** | Adversarial suffixes against LLM cascades degrade both cost and accuracy; claims to be first to show cascade manipulation |
| **Forced Deferral** (Liu et al.) — arXiv 2606.15308 | **Use** | Adversarial image trigger forces deferral to the strong model in multimodal cascades |
| Sponge examples — EuroS&P 2021 | **Use** | Already [5] |
| Denial-of-wallet (Zhang et al.) — arXiv 2609.28585 | **Use** | Already [6], with the corrected wording |
| Greshake et al. — AISec 2023 | **Use** | Already [7]; attacker level A (indirect injection via data the agent reads) |
| AgentDojo — NeurIPS 2024 D&B | **Use** | Standard injection benchmark; contrast: we measure a channel effect across gateways, not task hijacking |
| CaMeL ("Defeating Prompt Injections by Design") — IEEE SaTML 2026, pp. 587–618 | **Use** | Defense outside the model: policies enforced at tool calls. Supports the paper's trust-boundary argument that enforcement must sit outside the possibly-compromised component |
| Fides (Securing AI Agents with IFC) — arXiv 2505.23643 | Optional | Deterministic information-flow policy enforcement; same argument as CaMeL |
| ReAct — ICLR 2023 | **Use (one line)** | The reason–act agent pattern behind the six-step loop |
| **Systems-Level Attack Surface of Edge Agent Deployments on IoT** (Zhan et al.) — EuroMLSys 2026 | **Use (essential)** | Closest prior work: five systems-level attack surfaces for agent-controlled IoT. It reports that data sovereignty "quietly erode[s] when fallback mechanisms trigger", close to T2. Must be cited and differentiated (see §C) |
| OWASP Top 10 for LLM Apps 2025 (LLM06 Excessive Agency, LLM10 Unbounded Consumption) | Optional | Industry framing for T1 (unbounded consumption) and agent autonomy. Verify on genai.owasp.org; the 2026 edition renumbers both |
| Edge-IIoTset — IEEE Access 10:40281–40306 | **Use** | Already [1] |
| Galal (AgriEdge) — arXiv 2608.15761 | **Use** | Already [2] |
| Tejero-Fernández & Sánchez-Macián — arXiv 2507.02390 | **Use** | Already [4], with the corrected wording |
| Ikbarieh et al. — arXiv 2510.26941 | **Use, after verifying the claim** | Already [8] |
| Efficient & Accurate Inference via Large/Small Model Collaboration (Jin et al.) — IEEE SCECS 2025, pp. 109–113 | Drop | Short conference paper; abstract unavailable; nothing it supports that Minions/RouteLLM/survey don't |
| Lightweight Generative LLM IoT Networking Framework (Dai et al.) — ACM CoNEXT EdgeCloudAI Workshop 2025, pp. 5–10 | Optional | IoT edge–cloud LLM framework; abstract unavailable. Cite only for "edge–cloud LLM pattern in IoT" if needed |
| DeepEdge — DRL task offloading (arXiv 2110.01863; IEEE TNSE per a secondary source only) | Drop | Not about LLMs or security; venue details unverified |

## C. Effect on the novelty wording

The form claims: "no prior small–large collaboration system for IoT carries a threat model for its own escalation channel". With the papers above:
- The escalation/routing decision **has** been attacked: Rerouting LLM Routers, When Efficiency Backfires, Forced Deferral. Those works target a single deployment's cost or quality through crafted inputs.
- Edge agent deployments on IoT **have** a systems-level attack-surface analysis (Zhan et al.), including a fallback-triggered data-boundary crossing.

What remains defensible from this project's evidence (keep "to our knowledge"):
1. **Cross-gateway** denial: one compromised gateway's escalations deny consultations to *other, honest* gateways on a shared, budgeted channel. This is measured with independent telemetry (57 incremental honest denials, 5/5 blocks).
2. The **trust-boundary** result for in-agent controls: they stopped injection-driven misrouting (level A) but not compromise (level B), and an independent egress allowlist stopped both. A measured A/B × regime matrix rather than an assumed outcome.
3. The **industrial incident-response** setting with a selective, policy-gated consultation (not "LLM on every detection").
4. The secondary finding that blocking misrouted consultations does not prevent the decision degradation they cause.

The pipeline's open item 3 is now resolved: cite Rerouting LLM Routers, When Efficiency Backfires and Zhan et al. in Related Work, and phrase the gap as items 1–4.

## D. Still unverified (needs a human or later retry)

- [8] Ikbarieh et al.: RESOLVED 2026-11-26 by the researcher reading the paper. The LLM call follows the classifier for a single detected flow; invocation frequency is not specified; the evaluation used hand-built, one-per-class prompts. "Every detection" is therefore NOT claimed; the paper states only what is specified. Now cited as IEEE GCAIoT 2025, doi 10.1109/GCAIoT68269.2025.11275542.
- Rerouting LLM Routers: RESOLVED 2026-11-26 (researcher): COLM 2025, OpenReview U6C7odo5SX.
- PRISM: RESOLVED 2026-11-26 (researcher): AAAI-26 vol. 40 no. 33, pp. 28150-28158, doi 10.1609/aaai.v40i33.40041.
- CLSLog and Dai et al.: content (no abstract retrieved).
- SWARM-LLM: the arXiv date inconsistency.
- OWASP Top 10 entries: RESOLVED 2026-11-26 (researcher removed the unverified note).
- Denial-of-wallet: the full 15-author list (cite "et al.").
- FairServe (Khan et al., arXiv:2411.15997): VERIFIED 2026-11-26 on arXiv (title, 15 authors, v1 24 Nov 2024, no venue). Added for the shared-capacity paragraph.
