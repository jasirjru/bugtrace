# Kaggle SFT pilot: step-by-step guide (for the project owner)

Goal: teach Gemma 4 E4B the expert investigation habits on Kaggle's free GPU, then bring back a small
"adapter" file (~100 MB) that your laptop applies on top of the unchanged model for testing.
Nothing here costs money. The data is MIT-licensed (Cloud-OpsBench), but keep the Kaggle dataset **private**.

## Part 1: one-time setup (you, ~20 min)

1. Go to kaggle.com and create an account (or sign in).
2. **Settings → Phone verification.** Kaggle only gives GPUs to phone-verified accounts.
3. Make the upload folder on your laptop. Copy these two files into one new folder, e.g. `C:\Users\<you>\Desktop\causaops-sft\`:
   - `C:\Studio\AI-ML\causaops\data\sft\train_pool_golden_8192.jsonl` (87 MB)
   - `C:\Studio\AI-ML\causaops\data\sft\heldout_ids.json`
4. **Datasets → New Dataset.** Name it exactly `causaops-sft`, drag in both files, and set visibility to **Private**. Create it.

## Part 2: test run (~30–45 min, mostly waiting)

1. **Code → New Notebook.**
2. Right panel → **Session options**: Accelerator **GPU T4 x2**, Internet **On**.
3. Right panel → **Add Input** → Your Datasets → `causaops-sft`.
4. Paste the contents of `notebooks/kaggle_sft_pilot.py` into the notebook. Each `# %%` line starts a new cell. In the first code cell and the last one, remove the `# ` in front of the `!pip` / `!git` / `!python` lines.
5. Keep `SMOKE = True`. Click **Run All**.
6. When it finishes, copy the last printed lines (first/last loss, s/step, peak GPU GB) and any red error, and paste them to Claude.

**How to read the result:**

| You see | Meaning | Next |
|---|---|---|
| Losses are numbers, mostly going down | Training works | Part 3 |
| `non-finite loss` assertion | fp16 overflow on the T4 | Stop; Claude switches the plan |
| Assertion on `rendered ==` | Training format ≠ testing format | Stop; Claude fixes the template |
| `held-out cases in training data` | Data leak, must never happen | Stop; report |
| Out of memory | 8K examples too long for the T4 | Claude lowers the length budget |

## Part 3: full training run (time = test-run s/step × about 220 steps)

1. Set `SMOKE = False`. Uncomment the three llama.cpp lines in the last cell.
2. **Save Version → Save & Run All (Commit).** This runs in the background, so you can close the browser. The limit is 12 h per session and about 30 GPU hours per week.
3. When it is done, open the version → **Output**, and download `causaops-lora.gguf` and `log_history.json`.
4. Put them in `C:\Studio\AI-ML\causaops\models\sft\` and tell Claude.

## Part 4: testing on your laptop (Claude runs this, ~85 min)

`bash scripts/run_sft_eval.sh SFT1 models/sft/causaops-lora.gguf`

It refuses to start if another model server is running, checks that the adapter is really active,
runs the same 150-problem practice test as the 0.37 baseline, and prints the Gate 2 verdict
(needs +12 problems, i.e. +0.08, with p < 0.10) plus per-category and seen/unseen tables.

## Proposed to fix in advance (amendment A8; needs your approval before the full run)

These are fixed in advance so the result can't be tuned afterwards.

- One epoch, learning rate 1e-4, LoRA r = 16. 10% of training *cases* are held out to watch over-fitting. No hyperparameter search on dev150.
- The trained model is judged only by `scripts/compare_runs.py` against A7-B1.
- test150 (the final exam) is not touched until the very end.
