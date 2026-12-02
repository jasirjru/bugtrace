# Lessons: what failed and why

Short write-ups of the things that went wrong while building BugTrace, what caused them, and what changed as a result. Each one points to the doc or file with the evidence. Results tables live in [`docs/RESULTS.md`](docs/RESULTS.md).

Tags: **[Certain]** means measured, with a file to check. **[Likely]** means a strong inference that was not tested directly.

## 1. Nemotron looped instead of answering

- **What happened.** In the spike, Nemotron 3 Nano 4B (run R4, with the output grammar) scored JRA 0.00 and never submitted an answer. Its repeated-action rate was 0.83: most of its steps repeated a call it had already made. [Certain] (`docs/03_design.md`, `runs/gate_report.json`)
- **Why.** We ran every model at temperature 0 with reasoning off, to keep the comparison fair. NVIDIA recommends temperature 0.6 with reasoning on for this model. Under our settings it got stuck in loops. [Likely]
- **What changed.** Nemotron was dropped *under these settings only* (ADR-002). We never tested it at NVIDIA's settings, so "Nemotron can't do this" is not a claim we can make.
- **Lesson.** A zero score can mean "wrong settings for this model" as easily as "bad model". Say which.

## 2. The R5 "fence" bug: a zero that was not the model's fault

- **What happened.** Qwen3-8B without a grammar (R5) scored JRA 0.00 with a valid-action rate of 0.00. That failed our harness sanity check, which expected 0.05–0.35 based on the published Qwen3-8B score. [Certain] (`docs/02_eval_protocol.md`, amendment A3)
- **Why.** With thinking off, Qwen3-8B wrapped every output in a ```` ```text ```` code fence, copying the examples in the reference prompt. The benchmark's own output parser rejects the closing fence as trailing text. At temperature 0 the model did the same thing on all 20 steps of every case. It was a model × prompt × parser interaction, not a scoring bug. [Certain]
- **What changed.** We re-ran the check with the grammar (R5C), which cannot produce fences. It scored 0.14, inside the expected range, so the harness was confirmed. Grammar-constrained output became the default.
- **Lesson.** The pre-registered sanity check against a published number caught this. Read raw model outputs before blaming the model or the scorer.

## 3. A 69-minute stall from one shell call

- **What happened.** The R5C run sat blocked for 69 minutes. [Certain] (`docs/RESUME.md`)
- **Why.** A Bash background job called `powershell`. PowerShell waited on input that a background job can never give it. [Likely]
- **What changed.** The rule "don't call `powershell` from Bash in background jobs" went into `docs/RESUME.md`, and the run scripts now feed the runner `< /dev/null` (`scripts/run_a7_final.sh`).
- **Lesson.** Long unattended runs need every child process detached from the terminal. Check on long runs early instead of assuming they're progressing.

## 4. Greedy runs were not repeatable, until the prompt cache was turned off

- **What happened.** Running P1 twice with identical settings and temperature 0 gave different answers on 7 of 50 cases. That noise was as large as the effects our ablations were reporting. [Certain] (`docs/07_evaluation_audit.md`, amendment A6)
- **Why.** llama-server's prompt cache. Every case shares a ~5K-token system prompt, so how much of the cache gets reused depends on the previous case, and that changes how the computation is batched. llama.cpp does not promise bit-identical results across batch sizes, so near-tied tokens can flip. In a small test, the same prompt gave 2 different outputs in 5 requests with the cache on, and 1 output with it off. [Likely; small sample, but it matches the mechanism]
- **What changed.** Amendment A7 sends `cache_prompt: false` on every request. Two A7 baseline runs (A7-B1, A7-B2) were then identical on all 150 cases: every action, argument and raw output. One run per configuration is now enough. [Certain] (`docs/08_a7_baseline.md`, `runs/a7_check.json`)
- **Lesson.** "Temperature 0" does not mean "deterministic". Run the baseline twice before trusting any comparison.

## 5. dev50 was optimistic: 0.50 became 0.37

- **What happened.** Phase 1 reported JRA 0.50 on dev50. On the larger dev150 set, with deterministic runs, the same configuration scored 0.373. [Certain] (`docs/06_phase1_results.md`, `docs/08_a7_baseline.md`)
- **Why.** Mostly the split. On the 50 dev50 cases inside dev150, the deterministic agent scored 0.42; on the 100 new cases, 0.35. dev50 was an easier-than-average draw, plus some prompt-cache luck. [Likely] A power simulation also showed dev50 could not detect the +0.04 effect our original gate asked for (3–5% power). [Certain] (`runs/power_sim.json`)
- **What changed.** Amendment A7 moved development to dev150 and raised the gate to an effect it can detect: +0.08 JRA (12 cases) with McNemar p < 0.10. The number to quote became 0.37, not 0.50.
- **Lesson.** 50 cases is too few to tell small improvements from luck. Size the evaluation set for the effect you need to see, before you look at results.

## 6. Masking, a "reliability fix", was hurting accuracy

- **What happened.** Observation masking (keeping only the last 2 tool outputs in full) was one of the four Phase 1 fixes. On dev50 it looked neutral. Re-tested deterministically on dev150, removing it gained 8 net cases (JRA 0.373 → 0.427, p = 0.115) with no loss in submit rate. [Certain] (`docs/11_a7_ablations.md`)
- **Why.** Once A7 added overflow compaction, the context was already protected. Masking then only hid evidence the model still needed. Before A7, overflow risk dominated, so masking's cost didn't show. [Likely]
- **What changed.** Masking was dropped under the pre-registered A4 rule. The fine-tuning data, which had been rendered with masking, was rebuilt without it to match.
- **Lesson.** A fix that helped under one setup can hurt once another fix lands. Re-test old fixes after changing the harness, and measure combinations, not just single removals.
- **Related rule gap.** The same rule said to drop the tool schema too (+4 cases, p = 0.42, noise-sized), but without it valid actions fell from 1.000 to 0.953. The rule only checked accuracy and submit rate. The owner kept the schema for reliability and recorded the override.

## 7. The free Kaggle GPU never arrived

- **What happened.** The fine-tuning smoke test on Kaggle's free T4 GPUs stayed queued from 16:18 on 1 Dec with no GPU ever assigned. A test interactive session showed queue position 979. [Certain] (`docs/RESUME.md`)
- **Why.** Shared free GPU capacity, not the account or the notebook. [Likely]
- **What changed.** Fine-tuning moved to v2 (`docs/13_fast_release_plan.md`). v1 ships the measured agent, the verifier as an "I'm not sure" signal, and the one-time test150 exam.
- **Lesson.** Don't put a free, shared resource you don't control on the critical path of a deadline.

## Smaller ones

- **JSON output suppressed the agent's own Submit.** The first tool-schema version forced JSON output; in smoke tests every case ran to the step limit instead of finishing on its own. The same schema compiled into a grammar that keeps the text format fixed it. (Amendment A5)
- **Forced Submit could not fire when it was most needed.** It appended its note to a prompt that was already overflowing the context, so the forced answer never got through. Found in the A6 audit, fixed by overflow compaction in A7. (`docs/07_evaluation_audit.md`)
- **A power cut mid-run.** P1-nodedup lost power at case 34 of 50 and was resumed per case with the same settings, logged in `runs/logs/deviations.log`. Runs need to be resumable.
