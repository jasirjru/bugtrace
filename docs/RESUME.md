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

## Next step: decide on amendment A7 (proposed in the audit, section 6), then

1. `cache_prompt: false` and the forced-Submit fix (with tests), plus the overflow-label fix in `code_failures.py`
2. Build dev150 and re-baseline P1 twice; the two runs must match exactly
3. Only then Phase 2, the evidence verifier (2.1–2.2), under the revised Gate 2

## Commands

- Isolation tests: `.venv/Scripts/python.exe -m pytest tests -q`
- Run a configuration: start `tools/llama.cpp/llama-server.exe` with the flags in `scripts/run_all.sh`, then `scripts/run_spike.py --run-id <id> --model <label> --arm C`
- Score: `python -I scripts/evaluate_run.py <id>`
- Gate: `python -I scripts/gate.py`
- **Don't call `powershell` from Bash in background jobs.** It blocked R5C for 69 minutes.

## Environment

- Models in `models/`, llama.cpp b12777 in `tools/llama.cpp/`, benchmark in `external/Cloud-OpsBench` at `ec1d4f38`, venv `.venv` (Python 3.12).
- Laptop limits: RAM peaks at about 15.1 / 15.2 GB during runs, so close other apps.
