# A7 baseline on dev150 (1 Dec 2026)

Runs: `runs/A7-B1` (02:11–03:33 IST) and `runs/A7-B2` (03:33–04:55 IST). Configuration: P1 + A7 fixes (`cache_prompt: false`, overflow compaction), Gemma 4 E4B, greedy, 16K context. Check script: `scripts/a7_check.py` → `runs/a7_check.json`.

## Verdict: the baseline is valid as a single run

| Check (A7 rule) | Result |
|---|---|
| Per-case JRA discordant between A7-B1 and A7-B2 | **0 of 150** |
| Identical predictions | 150 / 150 |
| Identical trajectories (every action, argument and raw model output) | 150 / 150 |

The run is now byte-deterministic. A6's 7-of-50 flips came from the prompt cache. Gate comparisons can use one run per configuration; k = 3 is not needed.

## Headline numbers (dev150, n = 150)

| Metric | Value |
|---|---|
| JRA | **0.373** (95% CI 0.293–0.453) |
| CA / FA | 0.600 / 0.427 |
| ECR | 0.347 |
| Submit rate / valid actions | 1.00 / 1.00 |
| Context-overflow steps | 0 (A6 R5C had 18 of 50 cases overflow) |
| Compactions | 9, in 6 cases |
| Forced-Submit steps | 31 |
| Mean steps, p50/p95 latency | 8.6, 27 s / 61 s |
| Peak VRAM | 3.7 GB |

## The old 0.50 was optimistic

- On the same 50 dev50 cases, A7 scores 0.42, against P1 0.50 and P1-t0 0.48. Paired: net −4 vs P1 (p = 0.34) and −3 vs P1-t0 (p = 0.38), so the change is not significant. [Certain]
- The 100 new cases score 0.35. dev50 was an easier-than-average draw, plus some cache luck. [Likely]
- The number to quote from now on is **0.37 on dev150**, not 0.50 on dev50.

## Where the model fails (per category)

| Category | n | JRA |
|---|---|---|
| startup | 21 | 0.81 |
| scheduling | 37 | 0.51 |
| runtime | 32 | 0.44 |
| infrastructure | 9 | 0.44 |
| service | 21 | 0.10 |
| admission | 13 | **0.00** |
| performance | 17 | **0.00** |

30 cases (20% of dev150) in admission and performance are never solved. Each one fixed is worth +0.0067 JRA, so the 12 needed to pass Gate 2 (+0.08) most likely come from these categories plus service. [Likely]

Failure codes (A7-B1): 56 correct, 52 wrong component and fault, 34 right component but wrong fault, 8 right fault but wrong component, 31 cases with a repeated identical call (3+), 27 correct without evidence closure.

## Secondary metric: unseen-pair JRA

| Subset (pair vs train_pool_a7) | n | JRA |
|---|---|---|
| Pair unseen in training | 79 | 0.468 |
| Pair seen in training | 71 | 0.268 |

- Before any training, the seen subset is the harder one. The cause is category mix, not memorisation [Certain from the breakdown]: admission (10 of 13 cases seen) and service (12 of 21) sit in the seen subset and score 0, while runtime (31 of 32 unseen) and startup (12 of 21 unseen, all solved) sit in the unseen subset.
- After SFT, report the seen/unseen gain **relative to this baseline** (difference in differences) and per category. A raw "seen beats unseen" comparison would be misleading.
- The A7 text cites 85 of 150 test cases sharing a pair. That figure used the old 456-case train_pool. With train_pool_a7 (356 cases), it is 71 for test150 and 71 for dev150 (`data/sft/build_report.json`).

## What this unblocks

1. **Phase 1 keep/drop on dev150** (A7 requires it): 5 runs at about 80 min each, namely no-schema, no-mask, no-force, no-dedup, and mask+force both off. Each is judged by the Gate 2 rule against A7-B1.
2. **SFT pilot** on Kaggle T4 with `data/sft/train_pool_golden.jsonl` (3,939 examples). First shorten or drop the 21% of examples over 8K tokens.
3. **Phase 2 verifier**, judged by the same Gate 2 rule.
4. Still open: ask the Cloud-OpsBench authors how the golden trajectories were produced, before relying on them for training.
