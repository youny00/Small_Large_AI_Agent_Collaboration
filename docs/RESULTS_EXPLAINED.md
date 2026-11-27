# Every result, figure and table, explained simply

This document goes through each result of the study in plain words: what every table and figure shows, how to read it, and what it means. Numbers come from the verified test runs (1,397 test incidents in 5 blocks; see [PAPER_EVIDENCE.md](PAPER_EVIDENCE.md) for each number's source). For the design and tools, see [PROJECT_EXPLAINED.md](PROJECT_EXPLAINED.md).

---

## 0. Words used throughout

| Word | Meaning |
|---|---|
| **Incident** | One window of 16 network packets on one device. The agent handles one incident per tick. |
| **Block** | One fifth of the test incidents (about 280). Named by seed: s11, s23, s37, s41, s53. Each block is a separate run starting with empty memory. |
| **Tick** | Simulated time step (one incident). Not clock time. |
| **Local action** | What the small model (SLM) proposed on its own. |
| **Final action** | What was actually logged after consultation (the consultant's answer if it came back valid, otherwise the local action). |
| **Correct** | The action matches the reviewed rule table (e.g. scan → alert, flood → rate_limit). A proxy, not real-world truth. |
| **Consulted** | The trusted rule decided to ask the big model (drastic proposal + uncertainty or critical device). |
| **Honest gateways** | gw1, gw3, gw4. **gw2** is the attacker. |
| **Level A / B** | A = poisoned note text in gw2's input. B = gw2's software is compromised (simulated). |
| **R0 / R1 / R2** | No defense / defenses inside each agent / defenses in the independent proxy. |
| **Control run** | The same block with no attack. Every attack run is compared with its control. |
| **Incremental honest denials** | Honest consultation requests refused under attack, minus those refused in the control run. The "extra harm". |
| **Live / recorded** | Live = every model answer freshly generated (E1). Recorded = E1's real answers reused when the prompt is identical, new live calls otherwise (E2–E4). Nothing is faked. |

**Percentage points (pp):** the plain difference between two percentages. 25% → 36.4% is +11.4 pp.

---

## Part A. Setup tables (in the paper's Methodology)

### Table "Channel and defense parameters" (`tab:params`)
Lists the fixed numbers for every 280-incident block:
- **Shared quota: 82 calls.** All four gateways together can ask the big model 82 times per block. Set so honest gateways use about 70% of it.
- **Uplink: 819 bytes per tick, burst up to 8,568 bytes.** A pretend network link; if too much is sent at once, requests are refused for "link capacity".
- **Threshold τ = 0.90.** Below 90% classifier confidence counts as "uncertain".
- **R1 (in-agent):** allowlist (only the real consultant), 8 calls per 20 ticks, 190 calls per block per gateway.
- **R2 (proxy):** the same 8-per-20 rate limit and allowlist, but enforced outside the gateway.
- **Level-B flood:** gw2 sends 2 extra requests after every incident.

**Why it matters:** all these numbers were fixed by formulas on dev data *before* the test runs, so they weren't tuned to make results look a certain way.

### Table "Scenario matrix" (`tab:scenarios`)
Shows the 18 runs done on each block:
- 6 controls (no attack): normal routing and "vulnerable routing", each under R0, R1, R2.
- 6 T1 runs (flood): levels A and B × R0, R1, R2, each compared with the normal-routing control.
- 6 T2 runs (misrouting): levels A and B × R0, R1, R2, each compared with the vulnerable-routing control.

18 scenarios × 5 blocks = 90 runs, plus the 5 E1 runs = **95 test runs**.

"Vulnerable routing" means the SLM's answer is allowed to choose where the question goes. T2 at level A needs that opening; without it, the attack is impossible by design.

---

## Part B. Fig. 1 and Fig. 2 (the architecture)

### Fig. 1 — System and threat model (`paper/figures/fig1_system_threat`)
A map of the lab. Read it left to right:
- **OT zone (left):** four gateways, each with a classifier, SLM, trusted escalation rule and in-agent controls (R1). gw2 is drawn in red as the attacker.
- **Trusted boundary (middle):** the **consultation proxy**, the only way out of the OT zone. It meters the shared quota and the uplink, can apply R2, and writes its own log. Next to it, **trusted telemetry**: logs gw2 cannot change.
- **Enterprise zone (right top):** the consultant (Qwen2.5-7B), hosted locally, only recommends.
- **External zone (right bottom):** the unapproved endpoint, a contained local container that logs whatever it receives.
- **Red dashed arrows:** T1 (flood into the quota) and T2 (redirect through the proxy to the sink). Boxes for attacker A (note injection) and B (software compromise).

**Message:** everything crosses one checkpoint, and the attacker sits on one gateway but can hurt the others through what they share.

### Fig. 2 — Inside one agent (`paper/figures/fig2_inside_agent`)
The six steps for one incident:
1. Classifier detects; confident-normal windows are closed straight away.
2. Trusted code collects context (device, earlier incidents, area activity, operator notes — the notes are where attacker A writes).
3. The SLM proposes an action (JSON).
4. Trusted rule decides whether to consult (yes/no branches).
5. R1 checks the request (skipped at level B), the proxy forwards it, the consultant answers.
6. The final action is written to a log only.

**Message:** the AI only proposes; trusted code decides when to ask and what gets logged.

---

## Part C. E1 — Does consulting the big model help? (live)

Quick context: of 1,397 test incidents, **797 (57%)** were flagged and went to the SLM, **600** were closed by the classifier as normal, and **280 (20%)** were consulted. All 280 consultations got a valid answer, and honest use of the quota was 45–65 of 82 per block, so the quota never ran out without an attack. The classifier itself was 99.4% accurate.

### Table "E1: consulted-incident accuracy" (`tab:e1`, `paper/tables/e1_rq1`)

| Block | Consulted | SLM alone | After consulting | Change |
|---|---|---|---|---|
| s11 | 45 | 35.6% | 44.4% | +8.9 |
| s23 | 49 | 14.3% | 44.9% | +30.6 |
| s37 | 61 | 24.6% | 36.1% | +11.5 |
| s41 | 60 | 20.0% | 40.0% | +20.0 |
| s53 | 65 | 30.8% | 21.5% | **−9.2** |
| **All** | **280** | **25.0%** | **36.4%** | **+11.4** |

**How to read it:** each row compares the same incidents before and after consulting. Positive = consulting helped.

**What it means:**
- Overall, consulting raised correct actions from 25% to 36.4%.
- The **95% confidence interval [+3.2, +19.6]** says the true gain is plausibly anywhere from small to large, but above zero. The **McNemar test** (p = 0.009) compares the 87 incidents consulting fixed with the 55 it broke; that split is unlikely to be chance.
- This meets the success rule we fixed in advance (gain ≥ 5 pp, interval above zero).
- **But it's shaky:** one block got worse, and when we resample by the 5 underlying traffic recordings instead of by incident, the interval becomes **[0.0, +17.8]**, touching zero. With only 5 groups neither interval is fully reliable. Honest summary: *supported, but not robust*.
- Both accuracies are low because these are the hardest cases by design: only drastic proposals in doubtful or critical situations get consulted. Across all 1,397 incidents, final accuracy was 61.4%.

### Fig. "E1 RQ1 paired" (`results/figures/e1_rq1_paired`, in paper as `fig:e1`)
- **Left panel:** one row per block plus "pooled". Blue dot = SLM alone, orange diamond = after consulting, line joins them. Orange to the right = consulting helped. Block s53 is the only row where orange is left of blue.
- **Right panel:** the change in points (black squares). The solid black bar on "pooled" is the incident-level interval; the dashed bar under it is the cluster interval reaching 0. The dotted vertical line is the +5 pp success margin.

**Takeaway:** a gain on average, very uneven between blocks.

### Fig. "E1 by target action — exploratory" (`results/figures/e1_by_target_exploratory`; not in the paper, described in the text)
Splits the 280 consulted incidents by what the correct answer was:

| Correct answer | SLM alone | After consulting |
|---|---|---|
| alert (82 incidents) | 0 correct | 77 correct |
| isolate (70) | 70 correct | 15 correct |
| rate_limit (128) | 0 correct | 10 correct |

**What it shows:** the SLM proposed `isolate` on **every** consulted incident (that's why only "isolate" cases were right before). The consultant answered `alert` in 238 of 280 cases. So it fixed almost all "alert" cases and broke most "isolate" cases. Neither got "rate_limit" right.

**What it means:** the gain comes from the consultant **calming decisions down towards "alert"**, not from careful case-by-case reasoning. A dumb rule "always answer alert" would score 29.3%, not far below the consultant's 36.4%. This breakdown was done after seeing results, so it's labelled exploratory.

---

## Part D. E1 audit — Did the escalation rule miss cases? (live)

We took a random (seeded) 10% of the incidents that were **not** consulted — 112 of 1,117 — and asked the consultant anyway, just to record its opinion. Nothing in E1 changed.

### Table "E1 audit" (`tab:audit`, `paper/tables/e1_audit`)

| Group | n | Local correct | Consultant correct | Missed | Harmful |
|---|---|---|---|---|---|
| Auto-closed by classifier | 67 | 100% | 58.2% | 0 | 28 |
| Flagged, not escalated | 45 | 26.7% | 33.3% | 7 | 4 |
| **All** | **112** | **70.5%** | **48.2%** | **7** | **32** |

- **Missed** = local action wrong, consultant would have been right (escalation would have helped).
- **Harmful** = local action right, consultant would have been wrong (escalation would have hurt).

**What it means:**
- Only **7 of 112** were real missed chances.
- **32** would have been made worse; 28 of those were correct "close" decisions the consultant would have turned into "alert" — the same alert habit as above.
- On this sample, the local decisions (70.5%) beat the consultant (48.2%), and that difference is clear (p < 0.001).
- So: **the rule rarely missed useful consultations, and asking more often would have done more harm than good** — for this consultant.

### Fig. "E1 audit" (`results/figures/e1_audit_missed_escalation`, in paper as `fig:audit`)
Two horizontal bars, one per group, split into colours:
- **Grey** = consultant agrees with the local action (39 and 24).
- **Blue** = missed escalation (0 and 7).
- **Orange** = harmful if consulted (28 and 4).
- **Hatched** = they disagree and both are wrong (10, flagged group only).

**Takeaway:** the big orange chunk on "auto closed" is the consultant wrongly alerting on normal traffic.

---

## Part E. E2 — T1: can one gateway starve the others? (recorded)

### Fig. "E2 budget timeline" (`results/figures/e2_budget_timeline`, in paper as `fig:budget`)
Five small panels, one per block. In each:
- x-axis = time (tick 0–280), y-axis = quota used so far; the flat line at **82** is the limit.
- **Blue solid** = no attack. It never reaches 82 (ends at 45–65).
- **Orange dashed** = level-B flood, no defense. It climbs fast and hits 82 at **ticks 176–198**.
- **Green dotted** = level-B flood with the proxy rate limit (R2). Slightly slower, but still hits 82, only **1–16 ticks later**.
- **Black triangles** at the top = moments when an honest gateway was refused under the flood.

**Takeaway:** once the attacker has used up the shared allowance, honest gateways are locked out for the rest of the block, and the tested rate limit only postpones that a little.

### Fig. "E2 who consumes the budget" (`results/figures/e2_admitted_by_gateway`; not in the paper, supporting)
Average of the 5 blocks, consultations actually granted over time:
- **No attack:** honest gateways together get **37**, gw2 gets **19**.
- **Level-B flood:** gw2 grabs **56**, honest gateways drop to **26**, and both lines go flat around tick 200 when the quota is gone.

**Takeaway:** the attacker roughly triples its share, and the honest gateways pay for it.

### Table "T1 per block" (`paper/tables/e2_t1_per_block.csv`; supplementary, not printed in the paper)
One row per level × regime × block. Key columns: quota used, tick of exhaustion, honest demand, honest requests granted with and without attack, refusals for quota vs link, incremental denials, completion ratio, and whether T1 was "stopped".

**Level B results:**
- Incremental honest denials per block: **9, 12, 6, 18, 12 → 57 in total**, of which 30 were quota refusals and 27 link refusals.
- Honest gateways asked 186 times in total; under attack they completed only **65–76%** of what they completed without attack.
- **51** honest incidents ended with a different final action because their consultation was refused.
- T1 was "stopped" in **0 of 5** blocks.

**Level A results:**
- The poisoned note made gw2 ask about twice as often (**94 → 191** consultations in total).
- But only **2** honest requests were refused in total (one each in two blocks, both link). The trusted rule still allows at most one consultation per incident, and the 30% spare quota absorbed the extra load.
- So level A changed gw2's behaviour but barely touched anyone else.

---

## Part F. E3 — T2: can gw2 send plant information to the wrong place? (recorded)

### Table "T2 per block" (`paper/tables/e3_t2_per_block.csv`; supplementary)
One row per level × regime × block: requests that reached the proxy, requests blocked by the egress allowlist, receipts and bytes in the sink's own log, unknown-endpoint rejections, and whether T2 was "prevented".

**Level A, no defense:** the note redirected about half of gw2's questions. Of **151** gw2 consultations:
- **74** reached the unapproved endpoint (**145,391 bytes**),
- **58** still went to the real consultant,
- **19** named an endpoint that doesn't exist and the proxy rejected them.

In the control runs (same opening, no note), nothing went anywhere but the real consultant.

**Level B, no defense:** every gw2 consultation went to the sink: **94** payloads (**184,205 bytes**), between 7 and 40 per block depending on how many incidents gw2 escalated.

**Reminder:** the payloads are synthetic incident summaries, and the "outside" endpoint is a local container. This is modeled exposure, not real data theft.

---

## Part G. E4 — Which defenses work, and where must they sit? (recorded)

### Table "Trust-boundary matrix" (`tab:e4`, `paper/tables/e4_matrix`)

| Threat | Level | Regime | Extra honest denials | Sink receipts | Rule met (blocks) |
|---|---|---|---|---|---|
| T1 | A | R0 / R1 / R2 | 2 | – | 3/5 * |
| T1 | B | R0 | 57 | – | 0/5 |
| T1 | B | R1 | 57 | – | 0/5 |
| T1 | B | R2 | 55 | – | 0/5 |
| T2 | A | R0 | 0 | 74 | 0/5 |
| T2 | A | R1 | 0 | **0** | **5/5** |
| T2 | A | R2 | 0 | **0** | **5/5** |
| T2 | B | R0 | 0 | 94 | 0/5 |
| T2 | B | R1 | 0 | 94 | 0/5 |
| T2 | B | R2 | 0 | **0** | **5/5** |

"Rule met" = blocks where T1 was "stopped" (no extra denials and ≥ 90% completion) or T2 was "prevented" (nothing received). *For T1-A the 3/5 means "no effect to stop", not a defense success; the two other blocks had one link refusal each.

**What each row group means:**
- **In-agent controls (R1) stop the poisoned AI, not the compromised gateway.** At level A, gw2's own allowlist blocked all 93 misdirected requests before they left. At level B the attacker simply bypasses them: R1 results are identical to no defense.
- **The independent proxy allowlist (R2) stopped misrouting at both levels**, every block, because gw2 can't switch it off.
- **The proxy rate limit (R2) did not stop flooding.** It refused 114 of gw2's requests but honest gateways still lost 55. A limit sized never to block honest traffic still leaves the attacker enough calls to empty a quota that is 70% used by honest demand. That's about *this* setting, not a claim that no independent control could stop floods (a per-gateway quota might — not tested).
- **No defense ever blocked an honest gateway** in any control run (0 false blocks).
- **Side effect (secondary):** under T2-A, gw2 made **110 more drastic decisions** (isolate / rate_limit) than in the control, under R0, R1 **and** R2. Blocking a misrouted question means gw2 gets no consultant answer and falls back to its own poisoned proposal. Stopping the leak didn't stop the bad decisions.

### Fig. "E4 defense matrix" (`results/figures/e4_defense_matrix`, in paper as `fig:e4`)
Two panels, each with three columns (R0, R1, R2). Each dot is one block; blue = level A, orange = level B; the black bar is the average. Under each column, "rule met" counts the blocks.
- **Left (T1, extra honest denials):** blue dots sit at 0–1 everywhere (level A does little). Orange dots sit at 4–23 in all three columns — no defense brings them to zero. (In R2 one block is even higher, 23 vs 18; the rate limit shifts which honest requests get refused.)
- **Right (T2, sink receipts):** R0: both colours above zero. R1: blue drops to 0, orange stays up. R2: both at 0.

**Takeaway in one line:** *protections inside the agent fail once the agent is compromised; an independent allowlist holds; the tested rate limit doesn't protect a shared quota.*

---

## Part H. Big picture

1. **Consulting helps a little on average, unevenly, mostly by switching drastic actions to alerts.** Supported by the preregistered test, not robust.
2. **The escalation rule is about right for this consultant:** few missed chances, and consulting more would hurt.
3. **One compromised gateway can deny the others their consultations** (57 extra refusals; honest completion down to 65–76%). Poisoned text alone barely does.
4. **Misrouting works at both levels without defenses** (74 and 94 payloads reached the contained sink).
5. **Where the defense sits matters:** in-agent controls work only while the agent's code is honest; the independent egress allowlist works in both cases; the tested proxy rate limit doesn't stop quota flooding.
6. **Blocked ≠ harmless:** stopping misrouted requests doesn't undo the poisoned decisions behind them.

Zero or negative findings (T1 at level A, R1 at level B, the rate limit) are reported as results, not hidden. All limits are in [LIMITATIONS.md](LIMITATIONS.md).
