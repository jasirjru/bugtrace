# Phase 1 keep/drop on dev150 under A7 (1 Dec 2026)

Rule (amendment A4, pre-registered): a fix is dropped only if removing it **raises** JRA by ≥ 2 cases with no submit-rate loss. All runs below are deterministic (A7), one run each, n = 150, paired against A7-B1.

| Run (fix removed) | JRA (95% CI) | Paired vs A7-B1 (only base / only cand, p) | Submit | ECR | Decision |
|---|---|---|---|---|---|
| A7-B1 (all fixes) | 0.373 (0.29–0.45) | — | 1.00 | 0.347 | baseline |
| **A7-nomask** | **0.427 (0.35–0.51)** | **6 / 14, net +8, p = 0.115** | **1.00** | 0.313 | **Drop masking** |
| A7-noforce | 0.367 (0.29–0.45) | 1 / 0, net −1, p = 1.0 | 0.973 | 0.340 | Keep forced Submit |
| A7-nomaskforce | 0.427 (0.35–0.51) | 6 / 14, net +8, p = 0.115 | 0.98 | 0.307 | (informative) |
| A7-nodedup | 0.387 (0.31–0.47) | 2 / 4, net +2, p = 0.69 | 1.00 | 0.333 | Drop loop guard (meets the rule at its threshold; see note) |
| A7-noschema | 0.400 (0.32–0.48) | 5 / 9, net +4, p = 0.42 | 1.00 (valid actions **0.953**) | 0.313 | Drop by the letter of A4; see the rule gap below |

## Why masking is dropped

- Removing masking alone gains 8 net cases with **no submit loss and 0 context overflows**. That meets the A4 drop rule. [Certain]
- The gain is spread across categories: scheduling +2, runtime +2, infrastructure +2, admission +1, performance +1. It's slightly larger on seen pairs (+5) than unseen (+3).
- Mechanism [Likely]: since A7, overflow compaction already protects the context. Masking then only hides evidence the model still needs. On dev50, before A7, masking looked neutral because overflow risk dominated.
- Cost: ECR −0.033 (CI −0.087 to +0.013, includes 0). Evidence closure is not significantly lower.
- The p-value (0.115) does not meet Gate 2's p < 0.10. That doesn't matter for A4: the drop rule is about not keeping a fix that measurably hurts, not about proving a gain.

## Loop guard: dropped, but only just

- Removing the duplicate-call guard gives net +2 cases (4 vs 2) with no submit loss. That is exactly the A4 threshold, so the rule says drop. [Certain]
- The effect is noise-sized (p = 0.69). The honest reading is that the guard does nothing measurable under A7, not that it hurts. Repeated-call rate is actually lower without it (RAR 0.075 vs 0.099). The likely reason [Likely] is that Gemma 4 E4B rarely loops, so the guard's note adds a step without changing what the model does.
- **Untested combination:** each ablation removed one fix from A7-B1. The configurations the rules now imply have never been run together. Before it becomes the SFT comparison baseline, run it once on dev150 (**A7-final**, about 75 min, deterministic).

## Consequence for SFT (amendment A8, draft)

- The SFT set `train_pool_golden_8192.jsonl` was rendered **with** masking: histories keep the last 2 outputs and stub the rest. The inference configuration after this decision renders full histories (compaction only when over budget).
- A matching set is built with `scripts/build_sft_data.py --max-tokens 8192 --no-mask`, giving `data/sft/train_pool_golden_8192_nomask.jsonl`.
- **Owner decision needed:** A8 should train on the no-mask set and compare against **A7-nomask** (0.427), the new deployed configuration, rather than A7-B1. The running Kaggle smoke test uses the masked set. That's fine for its purpose (speed, memory, format, finite loss), but the full run should use the no-mask set.

## Schema: a gap in the A4 rule (added 1 Dec, 20:15, after all five runs)

- Removing the per-tool schema gives net +4 cases (9 vs 5, p = 0.42) with no submit loss, so A4 says **drop**. [Certain]
- But A4 checks only JRA and submit rate. Without the schema, valid actions fall from 1.000 to 0.953. That's about 1 invalid step in every 20; before, there were none. Forced-Submit steps rise from 31 to 51, and mean steps from 8.6 to 9.2. [Certain]
- A4's own rationale says the fixes "target reliability", which is exactly what drops here. The letter of the rule and its intent disagree. **This is the owner's call; it is not decided here.**
- Gains are noise-sized: scheduling +3, runtime +1, startup +1, service −1; seen pairs +3, unseen +1.

## Combined configurations (running from 20:15, about 85 min each, `scripts/run_a7_final.sh`)

| Config | Masking | Loop guard | Schema | Forced Submit | Basis |
|---|---|---|---|---|---|
| **A7-F2** | off | off | **on** | on | A4 plus reliability intent |
| **A7-F1** | off | off | **off** | on | A4 by the letter |

Whichever the owner chooses becomes the deployed configuration and the Gate 2 baseline for SFT (A8). It is reported as measured even if it scores below A7-nomask, and it is not chosen by its score. Single-fix gains don't add up reliably, because each change alters every later step of a trajectory.

## Owner decision (1 Dec 2026, 20:50 IST): keep the schema

- The project owner chose to **keep the per-tool argument schema** for reliability (valid actions 1.000 vs 0.953 without it), overriding the letter of A4, whose +4 net gain was noise-sized (p = 0.42).
- **Deployed configuration:** no masking, no loop guard, schema on, forced Submit on. That is **A7-F2**.
- A7-F2's dev150 result, reported as measured, becomes the Gate 2 baseline for Phase 2 and for SFT (A8). A7-F1 (schema off) still completes, for the record only.
