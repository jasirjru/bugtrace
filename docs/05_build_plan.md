# BugTrace — build plan to S-tier (7 weeks, gated)

**Written:** 27 Nov 2026. It builds on the measured spike results (`docs/03_design.md`) and the failure taxonomy (`docs/04_error_analysis.md`).
**Rule of the plan:** every phase ends at a gate. If a gate fails, apply its stated redirect; the next phase doesn't start. That's what separates this from the projects that were planned to death.

---

## 0. What "S-tier" means here (exit criteria, measured on held-out data)

A portfolio project is S-tier when a skeptical senior engineer can verify every claim in 15 minutes. Concretely:

| # | Criterion | Target | Status today |
|---|---|---|---|
| S1 | Final system beats the base Gemma agent on **test150**, which is never used for tuning | Paired McNemar p < 0.05 on JRA; [Guessing] JRA ≥ 0.50 | base 0.40 on dev50 |
| S2 | Every component's contribution shown | Ablation table, one row per component, with 95% CIs | 1 ablation (grammar) |
| S3 | Reliability | Submit rate ≥ 0.95; ECR ≥ 0.45 against the 0.72 golden ceiling | 0.80 / 0.38 |
| S4 | Honest uncertainty | Unsupported-claim rate measured; abstention risk–coverage curve | not built |
| S5 | Runs where promised | 8 GB laptop, p95 ≤ 60 s per case, one-command reproduction, CI green | 46 s p95; no CI yet |
| S6 | Generalises | Model trained only on Online Boutique cases tested on TrainTicket; code-defect category included | not tested |
| S7 | External validation | Upstream contribution to Cloud-OpsBench, one practitioner review, public write-up | none |

Targets marked [Guessing] are aims, not predictions. The gates below decide what's realistic.

---

## Principles (non-negotiable)

1. **test150 is touched once, in week 6.** All iteration happens on dev50. Fine-tuning uses only train_pool.
2. **One change, one ablation row.** No bundled changes.
3. **Pre-register each phase's gate** as a protocol amendment *before* running it.
4. **Deterministic code before learned components.** Fix what plain code can fix first (A1–A4). Use ML only where rules fail (B1/B3).
5. **Map every failure to the literature.** Riddell et al. 2026 ("Stalled, Biased, and Confused") already name anchoring, stalling and failure to update beliefs. Use their names, so the analysis reads as research, not anecdote.

---

## Phase 1 — Reliable harness (week 1)

**Why:** context overflow cost Gemma 3 correct answers that already had complete evidence, and the earlier models looped badly. Nothing else is measurable until the agent reliably finishes.

| Step | Build | Grounding |
|---|---|---|
| 1.1 | **Observation masking:** keep the last 2 tool outputs in full; replace older ones with a one-line stub (tool, arguments, size, first error line) | Lindenbauer et al. 2025: masking matches LLM summarisation at about half the cost |
| 1.2 | **Forced Submit** when the prompt passes 85% of context or at step 15. The agent is told "submit your best answer now" | A1a cases |
| 1.3 | **Duplicate-call guard:** a repeated identical call returns "already done, result: …" and doesn't count as progress | A2; the "stalling" category in Riddell et al. |
| 1.4 | **Per-tool JSON-schema grammar** (required arguments, enum values such as `CheckNodeServiceStatus.service_name`) | A4 |
| 1.5 | Tests: unit tests per guard; isolation tests stay green; GOLD replay unchanged | — |

**Gate 1:** Gemma submit rate ≥ 0.90 on dev50, and JRA not below 0.40.
**Redirect if it fails:** the context problem isn't the observations. Measure where the tokens go before going further.

## Phase 2 — Evidence verifier + triage prior (week 2)

| Step | Build | Targets |
|---|---|---|
| 2.1 | **Verifier rules:** a connectivity probe counts only if its port is in the Service spec; pod-vs-service name resolver; Submit restricted to the taxonomy | B2, B6, B5 |
| 2.2 | **Evidence ledger:** every claim in the Submit summary must cite a step ID whose output contains it. Count unsupported claims | S4 |
| 2.3 | **Rules triage**, K8sGPT-style analysers on the first `GetResources` and events: Pending → scheduling; CreateContainerConfigError → startup; "no pods for selector" with all others Running → admission/quota | B1, B3 (admission 0/4) |
| 2.4 | **Learned triage:** predict fault category (7 classes) from Kubernetes-state features on train_pool. Rules vs logistic regression vs LightGBM, grouped CV | the ML component |
| 2.5 | Inject the top-2 categories as a hint ("check X first"), never as the answer | — |

**Gate 2:** each of verifier and triage improves JRA by ≥ +0.04 *or* ECR by ≥ +0.05 on dev50 (paired). Anything that doesn't gets dropped and reported as a negative result.

## Phase 3 — Learn from the benchmark's golden trajectories (weeks 3–4)

**Why:** this is the "deep ML" piece. The Cloud-OpsBench authors report that 14B models fine-tuned on their procedural demonstrations *rival proprietary models* ([arXiv 2603.00468](https://arxiv.org/abs/2603.00468)). Showing that a 4B model gains from the same idea is a clear, defensible contribution.

| Step | Build | Detail |
|---|---|---|
| 3.1 | **Training data:** golden trajectories for the 456 train_pool cases (2 paths each, about 900 trajectories), rendered in the exact prompt format our harness uses, one example per step. Thoughts are templated from the next action | Never dev50 or test150 cases |
| 3.2 | **Hardware (decided 27 Nov: everything stays on this laptop, no cloud).** Per Unsloth's docs, neither 4B model trains in 8 GB: Gemma 4 E4B QLoRA needs ~10 GB, and Qwen3.5-4B LoRA needs ~10 GB (QLoRA is "not recommended" for Qwen3.5). **So the model we fine-tune is a ~2B one:** Qwen3.5-2B (bf16 LoRA ~5 GB, comfortable) or Gemma 4 E2B (~8 GB, tight) | Cap the training sequence length at about 4K tokens; Phase 1's observation masking makes that possible |
| 3.3 | **Step 3.0, run first (about 40 min):** run the Phase 1–2 harness with base Qwen3.5-2B and base Gemma 4 E2B on dev50. Fine-tune whichever 2B model is stronger. **The story becomes "fine-tuned 2B vs base 4B"**: if a trained 2B model beats the untrained 4B agent, that's a stronger result than tuning the 4B | Gate for 3.0: the 2B base submits ≥ 0.6 of cases. If neither does, fine-tuning has too little to build on, so skip to Phase 4 and report it |
| 3.4 | **Rejection-sampling fine-tuning (stretch):** run the agent on train_pool, keep only trajectories the evaluator scores correct with ECR = 1, retrain | A verifiable reward without GRPO's memory cost |
| 3.5 | **Generalisation split:** a second model trained on Online Boutique train cases only, tested on TrainTicket dev cases | S6 |

**Gate 3:** the fine-tuned model beats the base model with the Phase 1–2 harness on dev50, McNemar p < 0.10, with no drop in submit rate.
**Redirect if it fails:** report it as a negative result with an analysis of why (data size, format). The project stays A-tier on Phases 1, 2, 4 and 5.

## Phase 4 — Robustness, abstention, safety (week 5)

| Step | Build |
|---|---|
| 4.1 | **Degradation suite** on dev50 at fixed stress levels: drop 50% / 100% of logs; truncate outputs; inject a decoy error into an unrelated service; disable one tool. Plot accuracy and ECR per level |
| 4.2 | **Abstention:** a confidence score from ledger coverage, verifier flags and triage agreement. Report a risk–coverage curve (AURC) and the false-confident rate |
| 4.3 | **Security tests:** prompt injection in `logs.json`, oversized outputs, path traversal, secret redaction, runaway loops (pytest, CI) |
| 4.4 | **Code-defect category:** fix the issue #16 leak by exposing the same tools to every case, then add the 98 code-defect cases to the evaluation |

**Gate 4:** at 80% coverage, the error rate on answered cases is below the error rate at 100% coverage. That is, abstention actually filters wrong answers. All security tests pass.

## Phase 5 — Final evaluation, run once (week 6)

1. Freeze code, models and thresholds. Tag the commit.
2. Run **test150** plus the code-defect cases for: base Gemma, + harness, + verifier, + triage, + SFT, full system. Also Qwen3.5-4B full system as the second model.
3. Generalisation table (Boutique-trained model → TrainTicket).
4. **Optional frontier reference** (only if you supply API keys, labelled separately): GPT and Claude through the identical harness on test150.
5. Write `RESULTS.md`: tables with CIs, McNemar p-values, the failure taxonomy mapped to Riddell et al., and the ECR-against-golden-ceiling framing.

## Phase 6 — Product and portfolio (week 7)

| Deliverable | Why it matters for hiring |
|---|---|
| FastAPI `POST /investigate` + Docker Compose (llama.cpp server + API) | "It runs", not "it's a notebook" |
| One-page trace viewer: steps, evidence ledger, verifier flags, final report | Demo-able in 2 minutes |
| README: one-sentence thesis, results table first, one-command reproduction | The 15-minute senior-engineer check (S7) |
| `LESSONS.md`: what failed and why (Nemotron, R5 fence bug, 69-minute stall) | Signals honesty and maturity |
| 3-minute demo video plus a blog post | Reach |
| **Upstream:** issue or PR to Cloud-OpsBench (a uniform-tools fix for #16, or results for the community list); one practitioner review | External validation, the rarest signal in portfolios |

---

## Risks and mitigations

| Risk | Likelihood | Mitigation |
|---|---|---|
| Overfitting dev50 through repeated iteration | High | test150 once; report dev vs test gap honestly |
| 2B models too weak as agents, or Unsloth setup is painful on native Windows | Medium | Step 3.0 tests the 2B base first. If native Windows fails, use WSL2. Phase 3 can fail without sinking the project |
| n = 50 too small to show +0.05 effects | High | Paired tests; pool phases; final claims rest on test150 (n = 150) |
| Scope creep (UI, live cluster, RCAEval) | High, given past projects | Non-goals in `03_design.md`; anything new needs a gate |
| Laptop RAM at 15.1 / 15.2 GB | Medium | Close apps during runs; one server at a time |

## Weekly rhythm

- **Monday:** pre-register the phase gate as a protocol amendment.
- **Tuesday–Thursday:** build, with unit tests.
- **Friday:** dev50 ablation run → update the results table → gate decision written in `docs/`.

## Sources

- Riddell et al., "Stalled, Biased, and Confused" (FORGE '26): https://arxiv.org/abs/2601.22208
- Lindenbauer et al., observation masking vs summarisation: https://arxiv.org/html/2508.21433v1
- ACON context compression: https://arxiv.org/html/2510.00615v3
- Cloud-OpsBench paper (SFT on procedural demonstrations): https://arxiv.org/abs/2603.00468
- Unsloth Gemma 4 fine-tuning guide (VRAM): https://unsloth.ai/docs/models/gemma-4/train
- Unsloth Qwen3.5 fine-tuning guide (VRAM, QLoRA caveat): https://unsloth.ai/docs/de/modelle/qwen3.5/fine-tune
- AOI, GRPO-tuned 14B observer for AIOpsLab: https://arxiv.org/html/2603.03378
