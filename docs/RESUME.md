# Resume here — CausaOps

**Spike finished 27 Nov 2026, 13:50 IST. Gate verdict: PROCEED (confirmed).**

## Read in this order

1. `docs/03_design.md` — one-page design: results, 7 ADRs, risks, kill criteria, 10-day plan
2. `docs/04_error_analysis.md` — failure taxonomy (A1–A4 harness, B1–B6 reasoning)
3. `docs/02_eval_protocol.md` — pre-registered protocol plus amendments A1–A3
4. `runs/gate_report.json` — machine-applied gate

## Headline numbers (dev50)

- Chosen agent model: **Gemma 4 E4B + grammar.** JRA 0.40 (0.26–0.54), submits 80%, ECR 0.38 (golden ceiling 0.72), p95 46 s, 3.6 GB VRAM.
- Qwen3.5-4B: 0.36. Qwen3-8B harness check: 0.14 (published 0.19/0.22). Nemotron 4B: 0 under temperature 0 with reasoning off.

## Full build plan

`docs/05_build_plan.md`: 7 weeks, 6 gated phases, S-tier exit criteria S1–S7.

## Phase 1 done (27 Nov 2026, 16:56 IST): Gate 1 PASSED

P1 (all four fixes): JRA 0.50 (0.36–0.64), submits 96%, ECR 0.32. All four fixes kept under the A4 rule; masking and the duplicate-call guard showed no measurable effect. Full table: `docs/06_phase1_results.md`.

## Evaluation audit (27 Nov, A6): read `docs/07_evaluation_audit.md` first

dev50 can't detect Gate 2's +0.04. Greedy runs aren't repeatable (prompt cache). Forced Submit has a bug. The Qwen3-8B gap is explained by the 16K context.

## A7 adopted and baseline done (1 Dec 2026, 04:55 IST): read `docs/08_a7_baseline.md`

- Runs are now fully deterministic: A7-B1 and A7-B2 are identical in all 150 dev150 cases, so one run per configuration is enough.
- **The real baseline is JRA 0.37 on dev150** (0.29–0.45), not 0.50. Submits 100%, 0 overflows.
- Admission (13 cases) and performance (17) score 0. They are the main lever for Gate 2 (+0.08, i.e. 12 cases).
- Work is on git branch `a7-deterministic-eval` (local only, not pushed).

## Next step

1. Phase 1 keep/drop on dev150: 5 ablation runs (`scripts/run_a7_ablations.sh`, resumable, about 2 h each), started 1 Dec 06:53
2. SFT pilot on Kaggle: `notebooks/kaggle_sft_pilot.py` (drafted, not run; smoke test first). Data: `data/sft/train_pool_golden_8192.jsonl` (`scripts/build_sft_data.py --max-tokens 8192`), with all 3,939 examples ≤ 7,899 tokens. Over-budget prompts are compacted as at inference, but at a 7,680-token budget instead of 13,926, so training sees more stubbed histories than inference does. Why it should help: `docs/09_zero_score_categories.md`
3. Phase 2 evidence verifier under the A7 Gate 2

## Commands

- Isolation tests: `.venv/Scripts/python.exe -m pytest tests -q`
- Run a configuration: start `tools/llama.cpp/llama-server.exe` with the flags in `scripts/run_all.sh`, then `scripts/run_spike.py --run-id <id> --model <label> --arm C`
- Score: `python -I scripts/evaluate_run.py <id>`
- Gate: `python -I scripts/gate.py`
- **Don't call `powershell` from Bash in background jobs.** It blocked R5C for 69 minutes.

## Environment

- Models in `models/`, llama.cpp b12777 in `tools/llama.cpp/`, benchmark in `external/Cloud-OpsBench` at `ec1d4f38`, venv `.venv` (Python 3.12).
- Laptop limits: RAM peaks at about 15.1 / 15.2 GB during runs, so close other apps.

## 1 Dec 2026, evening (16:15–17:55 IST, owner asleep)

- **Masking dropped** under the A4 rule: A7-nomask JRA 0.427 vs A7-B1 0.373 (net +8, p = 0.115), submits 1.00, 0 overflows. Details: `docs/11_a7_ablations.md`. A7-nodedup and A7-noschema still running.
- **No-mask SFT set built** to match the new inference configuration: `data/sft/train_pool_golden_8192_nomask.jsonl` (3,939 examples, same targets, max 7,900 tokens). Zipped at `Desktop\causaops-sft\causaops-sft-nomask.zip` (2.13 MB). **Not uploaded**; needs the owner's OK.
- **Kaggle:** private dataset `jasirjru/causaops-sft` (masked set) and private notebook `causaops-sft-smoke` exist. The smoke version (v2, GPU T4 x2) has been **queued since 16:18, with no GPU used**. A test interactive session showed queue **position 979**, so it's a capacity problem, not the account. That session was stopped, and v2 is left in the queue.
- **Pending owner decisions:** (1) approve A8; (2) switch A8 to the no-mask set and the A7-nomask baseline (0.427); (3) upload the no-mask zip.
- **20:50 owner decision: keep the schema.** Deployed config = **A7-F2** (no mask, no loop guard, schema + forced Submit on). Its dev150 score is the new Gate 2 baseline. Two side sessions share this folder: `phase-2-evidence-verifie` (offline verifier, `src/causaops_spike/verifier.py`) and `phase-6-product-shell-ap` (`src/causaops_api/`).

## v1 final exam done (2 Dec 2026, 00:40 IST): read `docs/RESULTS.md`

- **test150, run once (A9):** deployed config T150-F2 **JRA 0.473 (0.393–0.553)**, submit 1.00, valid actions 1.00, ECR 0.287. "Before" (spike config R3): 0.407 (0.327–0.487), submit 0.847, valid 0.914, ECR 0.213.
- **Paired:** 19 vs 9 cases, net +10, exact McNemar **p = 0.087**; ECR +0.073 (95% CI 0.013–0.14). TrainTicket JRA 0.298 → 0.426.
- **Abstention, out of sample, with the score frozen before the exam:** 0.711 accuracy at 60% coverage and 0.787 at 50%. Risk ≥ 1 cases: 2 right, 44 wrong.
- **Still weak:** admission 0/13 (v2 target), infrastructure −3 vs R3.
- **Next for release:** owner records a demo video; owner OK to create the GitHub repo and push; v2 = Kaggle SFT plus the admission fix.
