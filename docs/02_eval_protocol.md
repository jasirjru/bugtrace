# Pre-registered evaluation protocol — CausaOps de-risking spike

**Written:** 26 Nov 2026, **before any model was run**. The git/file timestamp of this document is the evidence.
**Changes after the first model run** go in the "Amendments" section at the bottom, with a date and reason. Thresholds in §6 are not amended.

## 1. Question

Can a 4B-class local model, on this machine (RTX 4060 Laptop, 8 GB VRAM, 15.2 GB RAM), drive Cloud-OpsBench's own reference ReAct agent well enough to build CausaOps around an agent?

## 2. Data

- **Benchmark:** Cloud-OpsBench, commit `ec1d4f38b952a4dcb057af094290b4d35128c100` (3 Nov 2026), MIT licence.
- **Dev subset:** `data/splits/dev50.json`. 50 cases, seed `20261126`, stratified by system × category, with at least 2 per stratum. 60% easy, 28% medium and 12% hard. The full benchmark is 52% easy, so dev scores will be biased upward against published tables.
- **Frozen for later:** `data/splits/test150.json` (not touched in the spike) and `data/splits/train_pool.json` (456 cases).
- **Excluded:** all 98 code-defect cases, because:
  - Cloud-OpsBench issue #16 shows the tool list and YAML-snapshot availability reveal the code-defect label.
  - They need code tools and long source files.

  This is a known limitation, deferred to after the spike.

## 3. Harness (the only deviations from the reference agent)

1. **Tool variant is label-independent.** Online Boutique always uses `GetResources` V1, and TrainTicket always uses V2 (the system decides, not the fault category).
2. **Agent sees a public case view only:** `tool_cache.json`, `raw_data/logs.json` and `code/`, under an opaque ID. The query and namespace come from a public manifest. See §7.
3. **Observations are truncated** at 12,000 characters, with a marker. Reason: single tool outputs reach more than 100K tokens (audit p90 of per-case maximum: 129K tokens). The truncation rate is recorded.
4. **Context:** `llama-server -c 16384`. The audit shows golden-path observations total 2.3K tokens (median) and 7.9K (p90). A step whose prompt exceeds the context counts as invalid, recorded as `context_overflow`.
5. **Reference defaults kept:** `max_iterations = 20`, temperature 0, `max_tokens` 1024, thinking off (`chat_template_kwargs.enable_thinking = false` where the template supports it).
6. **Two decoding arms:**
   - **U (unconstrained):** plain chat completion.
   - **C (constrained):** a GBNF grammar forcing `Thought: <text>\nAction: <one of the case's tool names | Submit>\nAction Input: <JSON object>`.

## 4. Runs (in priority order; stop early if the gate is already decided)

| ID | Model (GGUF) | Arm | Purpose |
|---|---|---|---|
| R1 | Qwen3.5-4B Q4_K_M (ggml-org) | C | Lead candidate |
| R2 | Qwen3.5-4B Q4_K_M | U | Value of constraint |
| R3 | Gemma 4 E4B-it Q4_0 (ggml-org) | C | Challenger |
| R4 | Nemotron 3 Nano 4B Q4_K_M (nvidia) | C | Challenger |
| R5 | Qwen3-8B Q4_K_M (Qwen) | U | Reproduction anchor vs the published table |

One seed per run, because temperature is 0. If a run is clearly non-deterministic, rerun R1 once and report the difference.

## 5. Metrics

- **From the benchmark's own evaluator, unmodified:** CA, FA, JRA, MC, EOC, ECR, EE, Steps, RAR.
- **Added by us:**
  - *valid-action rate:* steps parsed as a valid tool call or a valid Submit, divided by all steps.
  - *submit rate:* cases ending with a valid Submit.
  - *context-overflow rate.*
  - *truncation rate.*
  - *latency per case:* p50 and p95.
  - *peak VRAM:* nvidia-smi at 1 s intervals.
  - *peak RAM:* the llama-server process and system-wide.
- **Uncertainty:** 95% bootstrap CIs over cases (10,000 resamples) for JRA, CA, ECR and valid-action rate. Paired comparisons (R1 vs R2, R1 vs R3/R4) use McNemar's test on per-case JRA.
- **Floor baseline:** majority prediction per system from the train pool. **Dev JRA = 0.04.**
- **Published reference (not run by us), all categories:**

  | Model | Online Boutique JRA | TrainTicket JRA |
  |---|---|---|
  | Qwen3-8B | 0.19 | 0.22 |
  | Qwen3-14B | 0.41 | 0.24 |
  | Qwen3.5-27B | 0.70 | 0.58 |

## 6. Gate thresholds (fixed)

"Best model" means the best constrained run among R1, R3 and R4, chosen by JRA.

- **PROCEED (agent-centred design)** if the best model meets all of:
  - valid-action rate ≥ 0.75
  - submit rate ≥ 0.70
  - JRA ≥ 0.15, with the lower 95% CI bound above the 0.04 floor
  - peak VRAM ≤ 7.5 GB at 16K context
  - p95 latency ≤ 10 min per case
- **PIVOT ("fixed workflow + LLM writes the report")** if valid-action rate ≥ 0.50 but any PROCEED condition fails.
- **STOP (agent idea not viable on this hardware)** if valid-action rate < 0.50 for every model, or no 4B model fits in 7.5 GB at 16K context.
- **Harness sanity check (R5):** our Qwen3-8B dev JRA should fall within ±0.15 of its published value. Weight the published value by the dev split's system mix: 32 Online Boutique and 18 TrainTicket cases give ≈ 0.20. If R5 falls outside 0.05–0.35, suspect the harness before trusting any other number.

## 7. Label isolation (must pass before any model run)

- The public case view contains no `metadata.json`, `process-label/` or `golden-trajectory/`, and its path contains no category name.
- **Runtime guard:** the agent process installs a Python audit hook (`sys.addaudithook` on `open`). It raises on any path under the benchmark's `benchmark/`, `process-label/` or `golden-trajectory/` folders, or any file named `metadata.json`.
- **pytest checks:**
  1. The public view has no label files.
  2. The guard blocks a deliberate label read.
  3. A path-traversal argument to `GetSourceCode` is rejected.
  4. A full replayed case runs with zero guard violations.
- **The evaluator runs as a separate process after the agent finishes.** It is the only component that reads labels.

## 8. What this spike cannot show

- Results on the hidden test split.
- Code-defect performance.
- Any comparison with frontier models beyond the published tables.
- Variance across seeds at temperature > 0.
- Practitioner judgement of report usefulness.

## Amendments

- **A1 (26 Nov 2026, before any model run): definition clarification, thresholds unchanged.**
  - A step counts as a *valid action* only if its `action_type` is `tool` or `submit` and its `error` field is empty. A tool call that fails execution (unknown tool, bad arguments) or a Submit that fails schema validation is invalid.
  - Thinking is also disabled server-side with `--reasoning off` (llama.cpp b12777 flag).
  - Server: `-c 16384 -ngl 99 -np 1`, flash attention left on `auto`.
- **A2 (26 Nov 2026, after a 2-case R1 pipeline check, before any scoring):** R5 (Qwen3-8B) uses an 8-bit KV cache (`-ctk q8_0 -ctv q8_0`) so that 5.0 GB of weights plus 16K context fit in 8 GB. This applies to R5 only. If Gemma 4 crashes with flash attention (llama.cpp issue #30436), R3 is retried with `-fa off`, and the retry is logged. Observed in the pipeline check, not acted on: when the prompt reaches ~16.3K tokens, generations are cut short and fail to parse. They are counted as invalid, per the protocol.
- **A3 (27 Nov 2026, after R5 was scored; the §6 thresholds are unchanged):** R5 failed the sanity check (JRA 0.00, valid-action rate 0.00).
  - **Cause:** with thinking off, Qwen3-8B wraps every output in a ```` ```text ```` fence, copying the reference prompt's examples. The reference `OutputParser` rejects the closing fence as trailing text. At temperature 0 this repeats for all 20 steps.
  - **Why R1, R3 and R4 are unaffected:** this is a model × template × parser interaction, not a scoring bug. Grammar runs cannot produce fences.
  - **Two follow-up checks:**
    1. **GOLD**, model-free: golden path1 trajectories plus a ground-truth Submit, scored through the full pipeline. Expected JRA = 1.0. Result: JRA 1.00, ECR 0.72, so a single golden path closes all milestone groups in only 72% of dev cases.
    2. **R5C**: Qwen3-8B with the grammar (arm C), using the same 0.05–0.35 expected range. Justification: R1 vs R2 shows the grammar does not change JRA (McNemar p = 1.0).
  - **Gate rule:** the gate verdict counts as confirmed only if R5C falls in range. If it does not, the verdict is reported as *unconfirmed*.
- **A4 (27 Nov 2026, Phase 1 pre-registration, written before any Phase 1 run):**
  - **Fixes**, each a toggle: observation masking (last 2 outputs kept in full), forced Submit (step ≥ 15 or prompt > 85% of context; Submit-only schema), duplicate-call guard, and per-tool JSON-schema decoding (required arguments, enums parsed from the tool descriptions). Code: `src/causaops_spike/phase1.py`.
  - **Runs on dev50 with Gemma 4 E4B:** **P1** (all fixes on) plus leave-one-out ablations **P1-nomask**, **P1-nodedup**, **P1-noforce** and **P1-noschema** (uses no grammar at all, not the R3 GBNF). Baseline: R3.
  - **Gate 1:** P1 submit rate ≥ 0.90 **and** P1 JRA ≥ 0.40.
  - **Keep/drop rule per fix:** a fix is dropped only if removing it *raises* JRA by ≥ 2 cases with no submit-rate loss. Otherwise it stays, because these fixes target reliability.
  - **Redirect if Gate 1 fails:** measure the token budget per section of the prompt before any Phase 2 work.
- **A5 (27 Nov 2026, after diagnostic smoke runs, before any Phase 1 gate run):** A4's per-tool schema was first implemented as JSON-output decoding. In 3-case diagnostic smokes (runs/P1smoke*), JSON output suppressed voluntary Submit: every case was forced at step 15, while the text format submitted at steps 10–10. That held with masking on or off, so the cause is the output format.
  - **Revision:** the same per-tool argument schemas (required arguments, enums) are compiled into a GBNF grammar that keeps the reference text protocol (`build_react_grammar`).
  - **Re-smoke:** voluntary submits at steps 10 and 13.
  - The gate, runs and keep/drop rule in A4 are unchanged. The smoke runs are diagnostics only and excluded from all results.
- **A6 (27 Nov 2026, evaluation audit, written before any audit run; changes no gate, run or result):** diagnostic runs to measure whether dev50 can resolve the effect sizes the gates use.
  - **Noise floor runs (Gemma 4 E4B, P1 configuration, dev50):** **P1-t0**, a greedy repeat of P1 (temperature 0) to measure pure run-to-run nondeterminism; **P1-s1, P1-s2, P1-s3**, temperature 0.7 with seeds 1, 2, 3 (llama-server `seed`) to measure how fragile each case's outcome is to a small perturbation of the trajectory. Code: `Phase1Options.temperature` / `.seed`.
  - **Reported:** per-run JRA and submit rate; pairwise discordant cases; per-case outcome stability (correct in 0, 1, 2 or 3 of the seeded runs).
  - **Use:** these runs are diagnostics. They are excluded from every gate and results table, and inform only the proposed Gate 2 revision, which will be written as a separate amendment (A7) before any Phase 2 run.
- **A7 (1 Dec 2026, approved by the project owner, written before any A7 run; supersedes Gate 2 in `05_build_plan.md`):** evaluation fixes from the A6 audit (`docs/07_evaluation_audit.md`).
  - **Determinism:** every request sends `cache_prompt: false`. A6 showed that the llama-server prompt cache makes greedy runs non-repeatable (7 of 50 cases flipped between identical runs).
  - **Overflow compaction (bug fix):** when a prompt would exceed 85% of the context, every observation in the history is replaced by its one-line stub before sending. Forced Submit still applies at step 15, or if the compacted prompt still exceeds 85%. A6 found that forced Submit previously appended its note to an already-overflowing prompt, so it could never succeed.
  - **Failure labels:** a step that failed with a context overflow is no longer also labelled `format_unparseable` (`scripts/code_failures.py`).
  - **dev150:** dev50 plus 100 cases drawn from train_pool, stratified by system/category with the same allocation as `make_splits.py`, seed 20261201. The training pool shrinks to 356 cases (`train_pool_a7`). test150 is unchanged and stays untouched until the final run. dev150 is held out from every training pipeline.
  - **Baseline and validity check:** the P1 configuration plus the fixes above, run twice on dev150 (**A7-B1**, **A7-B2**). The baseline is valid only if the two runs give identical per-case JRA (0 discordant cases). If they differ, the cache is not the only source of noise, and every gate comparison uses k = 3 runs per configuration.
  - **Gate 2 (replaces "+0.04 JRA or +0.05 ECR on dev50"):** a component passes if its paired JRA gain over the valid baseline on dev150 is ≥ +0.08 (12 cases) with exact McNemar p < 0.10, or its ECR gain is ≥ +0.08 with a 95% paired-bootstrap CI that excludes 0. Otherwise it is reported as "no detectable effect" and stays off.
  - **Secondary metric:** JRA on the cases whose exact (fault_object, root_cause) pair does not occur in the training pool. A6 found 85 of 150 test cases share such a pair with a training case, so this metric shows how much of any gain is generalisation rather than recall.
  - **Phase 1 fixes:** A4's keep/drop rule is re-applied on deterministic dev150 runs, including one "masking and forced Submit both off" run. Until then, Phase 1 verdicts read "kept by default; effect not reliably measured".
- **A9 (1 Dec 2026, 21:15 IST, v1 final exam, written before any test150 run):** the owner chose a fast v1 release; fine-tuning moves to v2 (`docs/13_fast_release_plan.md`). test150 (`data/splits/test150.json`, built 26 Nov, never run) is used **once** for v1:
  - **T150-F2**, the deployed configuration chosen by the owner: no masking, no loop guard, per-tool grammar, forced Submit, A7 server settings with deterministic decoding. Run: `scripts/run_phase1.py --no-mask --no-dedup --manifest data/public_cases/manifest_test150.json`.
  - **T150-R3**, the "before" reference: the spike configuration R3 (reference agent + GBNF only, `scripts/run_spike.py --arm C`), same model and server. Its runner does not disable the prompt cache, so this run is a single, not byte-deterministic, reference. That's disclosed.
  - **Reported:** all evaluator metrics with 95% bootstrap CIs, paired exact McNemar (T150-F2 vs T150-R3), per category, and the frozen abstention score (`scripts/abstention_offline.py`, hashed 20:55) on T150-F2.
  - **No reruns**, except resuming after a crash. No changes to code, models, prompts or thresholds after these runs start. v2 may report test150 once more, disclosed as a second look.
  - A7-F1 (schema off, record only) is cancelled before it starts, to free the GPU. A7-F2 completes normally.
