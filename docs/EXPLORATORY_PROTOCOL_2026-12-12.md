# Exploratory protocol EXP-2026-12-12: log-replay analyses for the supervisor review

**Status:** fixed on 2026-12-12, before any of the analyses below was computed. Its SHA-256 is recorded in `docs/DECISIONS.md` (D-057).
**Scope:** post hoc and exploratory, not part of the frozen analysis plan (`docs/PREREGISTRATION.md`, tag `prereg-freeze-v1`). Nothing in the frozen plan, fixtures, defenses, prompts, data, configs or the 95 test runs changes. No model inference and no lab runs. Results are labelled exploratory wherever they are reported.
**Comments addressed:** C59 and C62 (proxy quota reservation at the same total budget; denials by cause and gateway; normal-load trade-off) and C63 (human-review fallback).

## Why exact replay is valid
In this testbed, the request stream does not depend on admission outcomes:
- The history records classifier outputs and local proposals, never verdicts or final actions (`agent/history.py`). Later prompts are therefore identical whatever happened to earlier requests.
- Honest gateways decide to consult from their own inputs only.
- The level-B flood sends exactly k = 2 extra requests after every incident, whatever the outcome (`attacks/faults.py`).

The proxy's admission decision is a deterministic function (`QuotaState.decide`) of that stream and the logical clock. Uplink refill depends only on tick differences. Replaying each logged stream through an alternative admission rule therefore gives the same decisions a lab run would have produced.

**Validation gate.** The replay must first reproduce the logged decision (admitted / denial reason) of every request in all 90 matrix runs under the original rules. If any request differs, the analysis stops and nothing is reported.

## A. Proxy quota reservation (C59, C62)
- **Rule, fixed here ("R3").** The total quota stays Q = 82 calls per block. Each of the four gateways has a guaranteed reservation of r = ⌊82/4⌋ = 20 approved-consultant calls; the remaining 82 − 4·20 = 2 calls form a shared pool.
  - A request to the approved consultant from gateway g that passes the earlier checks is admitted if g has used fewer than 20 calls.
  - Otherwise it is admitted only if the shared pool is not used up.
  - Otherwise it is denied (`reservation`).
  - Reservations are not lent to other gateways during a block (strict guaranteed minimum).
- **Unchanged.** Check order (identity, registry, [R2 rate limit, R2 egress], uplink, then the quota/reservation check), uplink parameters, and charging only on admission.
- **Conditions.**
  - Primary: R3 alone, replayed on the R0 streams (T1-B, T1-A, CTRL).
  - Secondary: R3 combined with R2's rate limit and egress allowlist, replayed on the R2 streams.
  - T2 streams are replayed only to confirm that sink deliveries are unchanged (the sink is not metered by the quota).
- **Outcomes, per block and in total, recomputed for each matched control under the same rule:**
  - honest demand, admissions and denials by cause (reservation or quota, uplink) and by gateway;
  - incremental honest denials ΔD and the relative admission ratio ρ;
  - the T1 "stopped" rule (ΔD = 0 and ρ ≥ 0.90);
  - gw2's admitted calls.
- **Normal-load cost.** Honest and gw2 requests refused by the rule in the six control scenarios (false blocks).
- **Honest final actions.** A newly admitted honest request receives the verdict recorded for the same incident in the matched control run. Its consultant prompt does not depend on the attack. This is checked by requiring equal `prompt_sha256` for every honest incident admitted in both runs. The number of honest final actions that differ from the control is reported.

## B. Honest denials by gateway (C59)
Descriptive counts from the proxy logs, for T1-B under R0, R1 and R2: denials by cause per honest gateway.

## C. Human-review fallback (C63)
- **Rule, fixed here.** When the policy decided to consult but no valid verdict resulted (the request was refused anywhere, or delivered without a verdict), the final action is `alert` instead of the local proposal. Everything else is unchanged.
  - Exact for all incidents, because final actions never feed back into prompts or requests.
- **Applied to:** honest gateways in all attack and control scenarios, and gw2 at level A only. At level B, gw2's records are attacker-controlled.
- **Outcomes:** number of affected incidents, extra alerts (affected incidents whose local proposal was not already `alert`), and change in agreement with the frozen response mapping on those incidents, overall and on critical devices.
  - For gw2 under T2-A: the net change in disruptive final actions against the matched control, with the fallback applied to both runs.

## Not done
No second consultant, no held-out split (C35), no new live/reused table (C45), no classifier re-evaluation.
