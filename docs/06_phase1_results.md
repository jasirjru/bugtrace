# Phase 1 results — reliable harness (dev50, Gemma 4 E4B + grammar)

Run 27 Nov 2026 under protocol amendments A4 and A5 (`02_eval_protocol.md`). Baseline R3.

## Gate 1: PASSED

Submit rate 0.96 (needs ≥ 0.90), JRA 0.50 (needs ≥ 0.40).

## Ablation table (leave one out)

| Run | JRA (95% CI) | Submit | CA | ECR | Valid actions | Paired vs P1 (P1-only / ablation-only, McNemar p) |
|---|---|---|---|---|---|---|
| R3 (baseline) | 0.40 (0.26–0.54) | 0.80 | 0.58 | 0.38 | 0.89 | 7 / 2, p = 0.18 |
| **P1 (all on)** | **0.50 (0.36–0.64)** | **0.96** | 0.66 | 0.32 | 0.977 | — |
| P1-noschema | 0.42 (0.28–0.56) | 1.00 | 0.58 | 0.34 | 0.959 | 6 / 2, p = 0.29 |
| P1-nomask | 0.52 (0.38–0.66) | 0.96 | 0.72 | 0.30 | 0.971 | 1 / 2, p = 1.00 |
| P1-noforce | 0.46 (0.32–0.60) | 0.88 | 0.66 | 0.32 | 0.983 | 3 / 1, p = 0.62 |
| P1-nodedup | 0.50 (0.36–0.64) | 0.96 | 0.70 | 0.36 | 0.977 | 0 / 0, p = 1.00 |

## Keep/drop (rule from A4: drop only if removing a fix raises JRA by ≥ 2 cases with no submit-rate loss)

| Fix | JRA change when removed | Verdict |
|---|---|---|
| Schema grammar (1.4) | −4 cases; 20 `unknown_tool` failures | Keep |
| Forced Submit (1.2) | −2 cases; submit falls to 0.88, below Gate 1 | Keep |
| Observation masking (1.1) | +1 case | Keep (below the 2-case threshold) |
| Duplicate-call guard (1.3) | 0, identical on all 50 cases | Keep (rule default) |

> **Audit note (27 Nov, A6):** a greedy rerun of P1 with identical settings (P1-t0) differs on 7 of 50 cases. Measured against P1-t0, removing masking gains +2 cases, so the A4 rule would have dropped it. These keep/drop verdicts are therefore noise-sensitive. Treat them as "kept by default, effect not reliably measured" until amendment A7 re-runs them deterministically. See `docs/07_evaluation_audit.md`.

## What the table does and does not show

- No single ablation difference is significant at n = 50. The direction is consistent for schema and forced Submit.
- Masking and the duplicate-call guard show **no measurable benefit** on dev50. They stay only because the rule defaults to keeping reliability fixes. Report them honestly as "no effect detected" in the S2 ablation table, not as contributors.
- ECR is flat or lower with all fixes on (0.32 vs R3's 0.38). Forced Submit ends some investigations early. This is the Phase 2 evidence-verifier target.
- The TrainTicket gain (JRA 0.29 → 0.59) is not carried by masking: removing it leaves TrainTicket JRA at 0.588. Removing forced Submit (0.471) or the schema (0.529) lowers it. The per-output truncation budget has no toggle, so its share is untested.

## Deviation

P1-nodedup lost power at case 34 and was resumed per case with the same server flags (`runs/logs/deviations.log`). Its memory peaks cover cases 35–50 only.
