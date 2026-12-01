# Proposed amendment A8: SFT pilot (DRAFT, not adopted, needs the project owner's approval)

Written 1 Dec 2026, before any training run. Once approved, it is appended verbatim to `docs/02_eval_protocol.md` and the file is re-hashed.

- **Data:** `data/sft/train_pool_golden_8192.jsonl`, built by `scripts/build_sft_data.py --max-tokens 8192` from train_pool_a7 golden trajectories (3,939 examples, 356 cases). Thoughts and Submit text are templated; no model-generated text. The builder refuses dev50/dev150/test150 cases, and the notebook re-checks against `heldout_ids.json`.
- **Training (fixed, no search on dev150):** Unsloth QLoRA on `unsloth/gemma-4-E4B-it`, r = 16, alpha = 16, LR 1e-4 cosine, effective batch 16, 1 epoch, seed 20261201, loss on assistant turns only. 10% of train *cases* are held out for eval loss. The run is aborted, not tuned, if eval loss rises for two consecutive evals.
- **Format identity:** the training chat template must render the prompt exactly as llama-server does (`<|turn>user\n{prompt}<turn|>\n<|turn>model\n`). The notebook asserts this before training.
- **Evaluation:** the adapter is converted to a llama.cpp LoRA GGUF and loaded with `--lora` on the unchanged A7 base GGUF (Q4_0), with the same server flags, harness, grammar and dev150 manifest as A7-B1 (`scripts/run_sft_eval.sh`). One deterministic run, valid under A7.
- **Gate 2 (unchanged from A7):** pass if JRA ≥ +0.08 with exact McNemar p < 0.10, or ECR ≥ +0.08 with a 95% paired-bootstrap CI excluding 0 (`scripts/compare_runs.py`).
- **Reported alongside, not gated:**
  1. Per-category net cases.
  2. Seen- vs unseen-pair gain, as a difference against A7-B1's own seen/unseen split (0.268 / 0.468), never raw.
  3. Submit rate, ECR, mean steps.
- **Budget for this phase:** at most 2 training configurations scored on dev150; the second only if the first fails for a recorded technical reason (overflow, format, NaN). The chosen model is scored once on test150 at the end of the project.
- **Fallback export:** if llama.cpp cannot convert the Gemma 4 adapter, export a merged Q4_0 GGUF of the trained model *and* of the untrained base through the same pipeline. Gate 2 then compares those two, not A7-B1.
