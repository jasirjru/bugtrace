# CausaOps — one-page design (post-spike)

**Date:** 27 Nov 2026 · **Status:** gate verdict **PROCEED, confirmed.** The harness sanity check R5C (Qwen3-8B + grammar) scored JRA 0.14 (95% CI 0.06–0.24), inside the pre-registered 0.05–0.35 range and consistent with the published 0.19/0.22 · **Evidence:** `runs/gate_report.json`, `docs/04_error_analysis.md`

## 1. Goal

Show, with numbers, how far a **4B local model on an 8 GB laptop GPU** can get at Kubernetes incident root-cause analysis on Cloud-OpsBench. Then show which cheap, deterministic components close the gap:
- harness discipline,
- evidence verification,
- a Kubernetes-state triage prior.

This is the portfolio story: measured, reproducible, and honest about limits.

## 2. Non-goals (v1)

- Beating frontier models.
- Live clusters, OpenTelemetry demos, remediation or sandboxes.
- Code-defect faults, while issue #16 stands.
- RCAEval and metric-based ML (only 22.5% of cases have metrics).
- GNNs, Next.js, multi-user auth.

## 3. Spike results it rests on (dev50, n = 50, 95% CIs)

| Run | Model | JRA | Submitted | ECR | RAR | p95 | VRAM |
|---|---|---|---|---|---|---|---|
| R1 | Qwen3.5-4B + grammar | 0.36 (0.24–0.50) | 0.60 | 0.16 | 0.26 | 69 s | 3.9 GB |
| R2 | Qwen3.5-4B, free | 0.36 (0.24–0.50) | 0.54 | 0.16 | 0.20 | 217 s | 3.9 GB |
| **R3** | **Gemma 4 E4B + grammar** | **0.40 (0.26–0.54)** | **0.80** | **0.38** | **0.015** | **46 s** | **3.6 GB** |
| R4 | Nemotron 3 Nano 4B + grammar | 0.00 | 0.00 | 0.00 | 0.83 | 41 s | 3.3 GB |
| R5 | Qwen3-8B, free | 0.00 | 0.00 | 0.00 | — | 40 s | 6.2 GB |
| R5C | Qwen3-8B + grammar (harness check) | 0.14 (0.06–0.24) | 0.32 | 0.26 | 0.30 | 65 s | 6.2 GB |
| GOLD | golden path replay | 1.00 | 1.00 | **0.72** (ceiling) | 0.01 | — | — |

- Floor baseline (majority answer): JRA 0.04.
- Published, all categories (not comparable 1:1, because dev50 is easier): Qwen3-8B 0.19/0.22, Qwen3-14B 0.41/0.24, Qwen3.5-27B 0.70/0.58.

## 4. Decisions (ADRs)

- **ADR-001 Benchmark.** Cloud-OpsBench at commit `ec1d4f38`. Frozen splits: dev50, test150 (touched once, at the end of week 2) and train_pool456. Code-defect excluded.
- **ADR-002 Agent model.** Gemma 4 E4B Q4_0 via llama.cpp b12777 at 16K context, temperature 0, reasoning off. Qwen3.5-4B stays as challenger. Nemotron is dropped *under these settings*: NVIDIA recommends temperature 0.6 with reasoning on, which was not tested.
- **ADR-003 Grammar-constrained ReAct output, always on.**
  - R1 vs R2: same JRA (McNemar p = 1.0).
  - Unparseable cases fall from 36 to 12.
  - p95 latency drops from 217 s to 69 s.
- **ADR-004 Harness fixes before any ML.** These target failure types A1–A4:
  - observation budget plus history compaction;
  - forced Submit when context passes 80% or at step N;
  - duplicate-call guard;
  - per-tool JSON-schema grammar for required arguments.

  Each is a separate toggle and ablation.
- **ADR-005 Evidence verifier v1.**
  - A connectivity result counts as evidence only if its port matches the Service spec (B2).
  - Submit `root_cause` is restricted to the published taxonomy (B5).
  - The verifier reports unsupported claims rather than silently fixing them.
- **ADR-006 ML component = triage prior from Kubernetes state, not metrics** (B1/B3, admission 0/4).
  - Features: first `GetResources` output, events and alerts.
  - Order: rules baseline, then logistic regression, then LightGBM, trained on train_pool.
  - Kept only if it beats the rules on dev and improves agent JRA or ECR in ablation.
- **ADR-007 Evaluation.**
  - Reference evaluator, unmodified.
  - Label-isolation tests (6/6) and GOLD replay run in CI.
  - Report ECR against the 0.72 golden ceiling.

## 5. Risks

1. **n = 50 is small** (CI width about ±0.14). Effects under ~0.10 JRA won't show; rely on paired McNemar and the one-time test150 run.
2. **Overfitting dev50 by iterating on it.** test150 is reserved and run once.
3. **dev50 is easier than the full benchmark** (60% easy). Never compare it with published numbers without that caveat.
4. **Laptop RAM** reached 15.1 / 15.2 GB during runs. Keep other apps closed during evaluations.
5. **Gemma on Windows:** llama.cpp #30436, a flash-attention crash reported on Gemma 4 12B. Fallback is `-fa off`.

## 6. Kill and redirect criteria for the next two weeks

- **Confirmation: met.** R5C JRA 0.14 is in range. R5 (no grammar) scored 0 because of a fence/parser interaction (amendment A3), not a scoring bug. The GOLD replay scores JRA 1.00.
- **Week 1 (harness fixes A1–A4 plus verifier v1 on R3):** continue if the submit rate reaches ≥ 0.90 and JRA is at least 0.40. If JRA *drops*, revert the offending toggle.
- **Week 2 (triage prior):** if it doesn't beat the rules baseline on dev, ship the rules as the prior and say so. If no component improves JRA or ECR on test150, the project becomes "a reproducible small-model RCA harness with an honest negative result". That's still publishable as a portfolio piece.

## 7. Plan — next two weeks only

| Days | Work | Done when |
|---|---|---|
| 1–2 | A1 context budget and compaction; forced Submit | R3 rerun: context-exhausted cases go from 9 to ≤ 2; table updated |
| 3 | A2 duplicate-call guard; A4 per-tool schema grammar | Ablation rows added; unit tests for each guard |
| 4–5 | Verifier v1 (port rule, taxonomy-restricted Submit, unsupported-claim count) | B2 and B5 counts measured before and after on dev50 |
| 6–7 | Triage features from Kubernetes state; rules baseline | Category-prediction accuracy on train_pool cross-validation |
| 8–9 | LR / LightGBM prior; agent ablation with and without the prior | Paired McNemar on dev50 |
| 10 | One-time test150 run of the best configuration; README results table | Numbers frozen; LESSONS.md drafted |

**Practitioner review before week 2:** ask an SRE or K8s engineer, or the Cloud-OpsBench maintainers, to check:
- (a) whether the B1–B6 taxonomy matches how real on-call engineers fail;
- (b) whether the port-validity and namespace-object rules are sound;
- (c) whether excluding code-defect cases is acceptable for a portfolio claim.
