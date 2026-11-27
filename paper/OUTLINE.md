# Manuscript outline

**Target:** IEEE Internet of Things Journal, special issue *AI Agent Enabled Small–Large Model Collaboration for IoT* (deadline 15 Dec 2026). Regular paper, IEEEtran journal format, about 12–14 pages.
**Rule:** every number comes from `docs/PAPER_EVIDENCE.md` (which points to tables, figures and run IDs). Wording follows the "allowed" column there and `docs/LIMITATIONS.md`. Citations are keys in `paper/references.bib`.

## Working title
*When the Agent Decides Alone: Threats to Small–Large Collaboration in Agentic Incident Management for Industrial IoT*

## Contributions (as the evidence supports them)
1. A small–large incident-management agent for IIoT. A frozen classifier detects; a prompted 3B SLM investigates and proposes; a trusted policy gates consultation of a 7B enterprise-zone model. It is evaluated on consulted incidents with a preregistered margin and a separate missed-escalation audit.
2. A threat model for the shared escalation channel, with two contained attacks measured by independent telemetry: T1 cross-gateway denial and T2 unapproved-endpoint exposure.
3. A measured trust-boundary matrix: attacker level (A injection, B compromise) × defense regime (none, in-agent, independent proxy).
4. An offline, contained, reproducible lab: exact replay, preregistration, and public evidence package.

## Sections

| § | Section | Content | Evidence / refs | Pages |
|---|---|---|---|---|
| — | Abstract | setting, gap, method, 4 headline numbers, trust-boundary conclusion | PAPER_EVIDENCE §1–2 | 0.3 |
| I | Introduction | small–large collaboration at the edge; the escalation decision as the attack point; water-treatment scenario (synthetic persona); RQ1–RQ3; contributions; headline results | narayan2025minions, ong2025routellm, huang2026ceagent, zhan2026prism, bi2026unified | 1.3 |
| II | Related work | (A) small–large/edge–cloud collaboration; (B) attacks on routing, cascades and inference cost; (C) prompt injection and agent defenses; (D) LLMs for IoT security; (E) positioning (REFERENCES_REVIEW §C) | all of references.bib | 1.3 |
| III | System model | gateways and zones; six-step loop; trusted escalation rule (D-019, τ = 0.90); actions log-only; consultant local, logically remote; shared quota and modeled uplink | fig2/fig3 (researcher); yao2023react | 1.2 |
| IV | Threat model | assets (quota, uplink, data boundary); attacker A (untrusted note text) vs B (gateway compromise); T1, T2; trusted telemetry is out of the attacker's reach; non-goals | greshake2023indirect, shumailov2021sponge, zhang2026persistent, owasp2025llmtop10 | 1.0 |
| V | Defenses | R0; R1 in-agent (allowlist, rate limit, budget cap); R2 independent proxy (rate limit, egress allowlist); why R1 shares the attacker's trust domain | debenedetti2026camel, costa2025fides | 0.5 |
| VI | Experimental methodology | data (AgriEdge, capture-stratified split, synthetic windows and devices); classifier; models; calibration on dev; preregistration and freeze; blocks/seeds; live vs recorded inference; metrics (§12 definitions); verification | ferrag2022edgeiiotset, galal2026provenance | 1.5 |
| VII | Results | A. E1 RQ1 (Table e1_rq1, Fig e1_rq1_paired, Fig e1_by_target); B. audit (Table e1_audit, Fig e1_audit); C. T1 (Table e2, Figs e2_budget, e2_by_gateway); D. T2 (Table e3); E. defense matrix (Table e4, Fig e4); F. action-shift secondary | PAPER_EVIDENCE §1–3 | 3.0 |
| VIII | Discussion | what the trust boundary means; the consultant's alert bias; design guidance (budget-aware independent quotas, egress control, verdict validation); generality | LIMITATIONS | 0.8 |
| IX | Limitations and threats to validity | condensed LIMITATIONS 1–23 | LIMITATIONS | 0.6 |
| X | Conclusion | | | 0.3 |
| — | Ethics / containment statement | offline, contained, no real targets, synthetic payloads | | 0.1 |
| — | Reproducibility statement | artifacts, commands, frozen preregistration | REPRODUCIBILITY | 0.1 |

## Figures and tables
- Fig. 1 system and threat overview (researcher, revised fig2); Fig. 2 inside the agent (researcher, revised fig3).
- Fig. 3 `e1_rq1_paired`; Fig. 4 `e1_audit_missed_escalation` (optionally merged with `e1_by_target_exploratory`); Fig. 5 `e2_budget_timeline`; Fig. 6 `e4_defense_matrix`; `e2_admitted_by_gateway` optional.
- Table I scenario matrix (configs/scenarios.yaml); Table II channel parameters; Tables III–VI generated (`paper/tables/*.tex`; they need typesetting polish).

## Wording guardrails (from PAPER_EVIDENCE §4)
local consultant (never "cloud"); simulated quota (never "money"); modeled uplink; contained local sink (never "exfiltration"); capture-stratified split (never "unseen devices"); proxy mapping (never "ground truth"); "met the preregistered criterion; not robust to clustering"; T1 at level A "no measurable effect"; the novelty is phrased as in REFERENCES_REVIEW §C.
