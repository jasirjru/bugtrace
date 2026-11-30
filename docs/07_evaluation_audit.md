# Evaluation audit (A6) — can dev50 resolve the effects our gates ask for?

27 Nov 2026. Pre-registered as amendment A6 in `02_eval_protocol.md` before any audit run. No gate, run or result was changed. Every number below comes from raw traces or a saved script. Tags: [Certain] measured, [Likely] strong inference, [Guessing].

## Verdict

**No: dev50 cannot resolve Gate 2's +0.04 JRA threshold.** Even greedy runs are not repeatable, and the harness has one real bug, a forced Submit that can't fire. Fix the bug and the gate before any Phase 2 work.

| Question | Answer | Confidence |
|---|---|---|
| Can dev50 detect +0.04? | No: 3–5% power; a no-effect component passes the rule 19–31% of the time | Certain (simulation) |
| Are greedy runs repeatable? | No: an identical rerun flips 7 / 50 cases. Cause: llama-server prompt cache | Certain / Likely |
| Were the Phase 1 keep/drop verdicts sound? | No: masking's verdict flips depending on which greedy repeat is the baseline | Certain |
| Do masking and the duplicate guard work? | Both fire. Masking overlaps forced Submit; the guard fires on lost cases, and the model ignores it | Certain |
| Are the failure labels right? | Outcomes 15 / 15; process labels 13 / 15 (overflow mislabelled as format) | Certain, one labeller |
| Harness bug? | Yes: forced Submit can't shrink a prompt already over context. Both P1 non-submits | Certain |
| Why does Qwen3-8B score 0.14, not 0.19–0.22? | 16K context overflow; prompts and tool outputs are byte-identical to the reference | Likely |

**Not covered by this audit:** a second human labeller (kappa), reproduction by someone else, and out-of-distribution incidents. Each needs someone or something outside this session.

## 1. Power: Gate 2 as written is close to a coin toss

Script `scripts/power_sim.py` (4,000 reps per cell, seed 0) → `runs/power_sim.json`. *d* is the share of cases that two configurations score differently. Measured *d* on dev50: 0.06–0.18.

| dev50 (n = 50) | d = 0.06 | d = 0.12 | d = 0.18 |
|---|---|---|---|
| A component with **no effect** passes the "+0.04 JRA" rule | 19% | 26% | 31% |
| A component with a **real +0.04** passes it | 60% | 58% | 58% |
| McNemar power to detect a real +0.04 | 3% | 4% | 5% |

- **Cases needed for 80% power at +0.04:** about 300 (d = 0.06), about 650 (d = 0.12), about 1,000 (d = 0.18). The whole benchmark has about 656. [Certain, within the simulation's assumptions]
- **S1 (test150, +0.10):** power 0.96 at d = 0.12 and 0.80 at d = 0.18. **S1 is adequately sized; Gate 2 is not.**

## 2. Noise floor

Script `scripts/noise_floor.py` → `runs/noise_floor.json`. Every run uses the P1 configuration; only the run-to-run randomness differs.

| Run | JRA | Submit |
|---|---|---|
| P1 (gate run) | 0.50 | 0.96 |
| P1-t0 (greedy, identical settings) | 0.48 | 0.96 |
| P1-s1 / s2 / s3 (temperature 0.7, seeds 1 / 2 / 3) | 0.48 / 0.38 / 0.40 | 0.98 / 1.00 / 0.94 |

- **Same configuration, greedy, run twice: 7 of 50 cases flip** (net −1). The pure noise discordance is about 0.14, the same size as the effects the Phase 1 ablations reported. [Certain]
- **Under small perturbations, a third of dev50 is a coin toss.** Over the 3 seeded runs, 12 cases are always correct, 22 never, and **16 flip**. [Certain]
- **The Phase 1 keep/drop decision depends on which greedy repeat is the baseline.** Against P1, removing masking gains +1 case, so masking is kept. Against P1-t0, an identical run, it gains **+2 cases with no submit-rate loss: A4's rule would have dropped masking.** [Certain]
- Sampled runs (temperature 0.7) average JRA 0.42, against 0.49 greedy. Greedy stays the right setting for gate runs.

**Cause of the greedy nondeterminism: llama-server's prompt cache.** Script `scripts/test_prompt_cache.py` → `runs/audit_prompt_cache.json`. One step-1 prompt was sent 5 times, each after a different preceding prompt. **With `cache_prompt` on: 2 distinct outputs in 5 requests. With it off: 1 output in 5 requests.** [Likely; small sample, but it matches the mechanism]

Identical step-1 prompts across the Phase 1 runs, measured from existing traces [Certain]:

| Run pair (all four use the grammar) | Step-1 text differs | Step-1 action differs |
|---|---|---|
| P1 vs P1-nomask | 20 / 50 | 6 / 50 |
| P1 vs P1-noforce | 15 / 50 | 3 / 50 |
| P1 vs P1-nodedup | 8 / 50 | 0 / 50 |
| P1-nomask vs P1-noforce | 10 / 50 | 3 / 50 |

Step 1 is untouched by masking, forced Submit and the duplicate guard, so these differences are pure run-to-run noise. **Some of every Phase 1 ablation "effect" is this noise.**

Mechanism: every case shares a ~5K-token system prompt, so how much of the cache gets reused, and with it how the computation is batched, depends on the previous case. llama.cpp does not guarantee bit-identical logits across batch sizes, so near-tied greedy tokens can flip.

## 3. Why masking and the duplicate guard showed no effect

Script `scripts/audit_triggers.py` → `runs/audit_triggers.json`.

- **Masking fired in 45 of 50 cases (252 masked prompts).** It is active, not dead code. Without it, 8 cases crossed the 85% budget, where forced Submit takes over. **[Likely] Masking and forced Submit cover the same failure, so removing either alone shows little.** A leave-one-out design can't see two redundant fixes. That needs a "both off" run.
- Of the 3 cases where masking changed the outcome, 2 diverged at step 1. That is noise (section 2), not masking.
- **The duplicate guard fired in 12 cases (29 times). 9 of those 12 were wrong anyway.** It fires on cases that are already lost.
- In `trainticket/performance/26` the guard fired 3 times in a row and the model repeated the same call anyway. **The model ignores the "Duplicate call" note.**

## 4. Hand check: failure labels against raw traces (15 cases, seeded and stratified)

Script `scripts/sample_for_handcheck.py` → `runs/P1/handcheck_dump.txt`.

| Check | Result |
|---|---|
| Outcome labels (correct / component / fault) | **15 / 15 agree.** No scoring unfairness found |
| Process labels | **2 / 15 wrong.** Every context overflow is also tagged `format_unparseable`. P1 has no real format failures |
| Patterns the coarse taxonomy hides | 3 of 3 sampled admission cases found the *symptom* ("0 pods") and missed the *cause* (a namespace quota). 2 cases probed a service on a port it doesn't expose (8080 instead of 3550 / 9555) and chased the false "Connection failed" (B2) |

**Harness bug found:** in both P1 never-submitted cases (`trainticket/service/2`, `service/12`), one large observation pushed the prompt straight past 16,384 tokens (to 17,464 and 16,573). Forced Submit triggers correctly, but it *appends* a note to a prompt that is already too long. Every following request fails: 10 and 13 dead steps. **Forced Submit must shrink the prompt (stub every observation) before it sends.** [Likely] This takes P1's submit rate from 0.96 toward 1.00.

## 5. Harness vs reference agent, and the Qwen3-8B gap (0.14 vs published 0.19 / 0.22)

**Static diff.** Our runner imports the reference `ContextBuilder`, `CloudOpsHarness`, `OutputParser` and `ToolExecutor` unchanged. The remaining differences:

| Difference | Ours | Reference | Did it bite in R5C? |
|---|---|---|---|
| `max_tokens` | 1024 | 4096 | **No.** 0 of 807 outputs reached 1024 (max 291) |
| Observation truncation | 12,000 chars | none | 13 observations |
| `fault_category` | None | real | Only switches `GetResources` V1/V2 for code-defect cases; dev50 has none |
| Context | 16K | provider default [Guessing: ≥ 32K] | **Yes: 18 of 50 cases overflowed (167 dead steps)** |
| Weights / KV cache | Q4_K_M, 8-bit KV | provider precision | Unknown |
| Thinking | off | reference config leaves it on unless set | Unknown; tested in section 5b |

**Case parity (10 seeded cases, no model):** script `scripts/audit_case_parity.py` → `runs/audit_case_parity.json`. **The step-1 prompt is byte-identical in 10 of 10 cases, and all 76 replayed tool calls return identical observations** from the original benchmark folders and from our label-stripped copies. Our case builder changes nothing the agent sees. [Certain]

**Where R5C's score comes from:**

| R5C cases | n | Correct | Submitted |
|---|---|---|---|
| Hit a context overflow | 18 | 0 | 0 |
| Did not | 32 | 7 (JRA 0.22) | 16 |

[Likely] **The gap is context size, not the harness.** On the cases that fit in 16K, Qwen3-8B matches the published 0.19–0.22. Caveat: the overflow cases skew toward TrainTicket, which is harder, so part of this is selection.

The design doc's line "consistent with the published numbers" was right about the number, but for the wrong reason. The harness check passed because its range (0.05–0.35) was wide, while 36% of cases couldn't run to completion.

### 5b. Live check

**Design change, recorded before running.** A thinking-on run was planned, but it would take about 2 hours: up to 4,096 reasoning tokens per step on this GPU. It also can't test the main hypothesis, because thinking isn't kept in the history and so doesn't change prompt size. Replaced with: **Qwen3-8B (same server flags as R5C) through the P1 harness, greedy, on 10 cases drawn with seed 20261127 from the 18 that overflowed in R5C.** Prediction if context is the cause: no overflows, and a correct rate near the non-overflow cases' 0.22. Prediction if it isn't: still about 0 correct.

**Result** (run `Q8-P1-ovf10`, scored by the unmodified reference evaluator):

| Same 10 cases | Correct | Submitted | Context overflow | CA |
|---|---|---|---|---|
| R5C (reference harness + grammar) | 0 / 10 | 0 / 10 | 10 / 10 | — |
| Q8-P1-ovf10 (P1 harness) | **3 / 10** (95% CI 0.0–0.6) | **10 / 10** | **0 / 10** | 0.70 |

[Likely] **The Qwen3-8B gap is the 16K context.** Once prompts fit, these cases score 0.30, in line with the 0.22 on the cases that never overflowed and with the published 0.19–0.22. Caveats: n = 10, and the P1 harness changes four things at once (masking, forced Submit, duplicate guard, schema), not only prompt size. 7 of 10 still show identical-call loops, so Qwen3-8B loops far more than Gemma.

**Conclusion for the design doc:** the harness check is now confirmed for the right reason, not just by a wide range. Our harness reproduces the published Qwen3-8B number once context overflow is handled.

## 6. Proposed amendment A7

**Proposed, not adopted.** It changes the protocol, so it needs your approval before it is appended to `02_eval_protocol.md` and hashed. Write and hash it before any Phase 2 run.

Power at the measured noise discordance (d = 0.14, McNemar, 3,000 reps):

| Real gain | n = 50 | n = 150 | n = 200 |
|---|---|---|---|
| +0.06 | 0.09 | 0.43 | 0.58 |
| +0.08 | 0.19 | 0.71 | 0.85 |
| +0.10 | 0.32 | 0.92 | 0.97 |

1. **Make greedy runs deterministic.** Send `cache_prompt: false` on every request. Before each gate, run the baseline twice: the gate is valid only if the two runs differ on 0 cases. Cost: the ~5K shared prefix is reprocessed every step (to be measured).
2. **Fix the forced-Submit bug before re-baselining.** When forcing, stub *all* observations so the prompt fits. Unit test: a 17K-token history must produce a prompt under the context limit. Also fix `code_failures.py` so a context overflow isn't also labelled `format_unparseable`.
3. **Enlarge the dev set to dev150:** dev50 plus 100 cases drawn from train_pool with the existing grouped split (seeded). train_pool shrinks from 456 to 356, which costs Phase 3 about 22% of its SFT data. test150 is not touched.
4. **Re-baseline P1 on dev150** with fixes 1–2. That becomes the reference for Phase 2.
5. **Gate 2, revised to what can be detected:** a component passes only if its paired JRA gain on dev150 is **≥ +0.08 (12 cases) with McNemar p < 0.10**, *or* ECR gains ≥ +0.08 with a 95% paired-bootstrap CI that excludes 0. Otherwise it is reported as **"no detectable effect"** and stays off. This replaces "+0.04 JRA or +0.05 ECR on dev50".
6. **Test redundant fixes together:** add one "masking and forced Submit both off" run, because a leave-one-out design can't see two fixes that cover the same failure.
7. **Keep/drop rule for Phase 1 fixes:** re-apply A4's rule only on deterministic dev150 runs (fixes 1–4). Until then, the Phase 1 verdicts stand as "kept by default; effect not measured reliably".

**What would prove this proposal wrong:** if two deterministic dev150 baseline runs still differ, then the cache isn't the only noise source, and gates would need k ≥ 3 runs per configuration.
