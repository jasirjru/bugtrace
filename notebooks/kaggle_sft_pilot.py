# %% [markdown]
# # CausaOps SFT pilot: Gemma 4 E4B QLoRA on golden trajectories (Kaggle, 1x T4). NOT RUN YET.
#
# Inputs (one PRIVATE Kaggle dataset named `causaops-sft`):
#   - `train_pool_golden_8192.jsonl`: 3,939 examples from train_pool_a7 only
#   - `heldout_ids.json`: dev50/dev150/test150 ids; the notebook stops if any of them appears in the data
# Output: `/kaggle/working/causaops-lora/` (PEFT adapter) and `causaops-lora.gguf` (llama.cpp LoRA).
# The adapter is applied to the SAME base GGUF as the A7 baseline (`llama-server --lora`), so the
# base weights, quantisation, harness and grammar are byte-identical to A7-B1; only the adapter differs.
#
# Run order: Settings -> Accelerator "GPU T4 x2" (only one GPU is used), Internet on.
#   1. Run all with SMOKE = True (about 30-45 min). Check: loss finite, s/step, peak memory.
#   2. Set SMOKE = False and run all again (full epoch; time = 3,939 / 16 steps x s/step).
# Why Unsloth and not plain transformers: per Unsloth's Gemma 4 guide, upstream transformers gave garbage
# logits for E2B/E4B with use_cache=False (forced by gradient checkpointing), and Unsloth patches this.

# %%
# !pip install -q unsloth
# !pip freeze | grep -i -E "unsloth|transformers|trl|peft|torch|bitsandbytes" > /kaggle/working/versions.txt

# %%
import json
import math
import random

SMOKE = True
MODEL = "unsloth/gemma-4-E4B-it"  # Unsloth mirror of google/gemma-4-E4B-it
import glob
import os

_found = glob.glob("/kaggle/input/**/train_pool_golden_8192.jsonl", recursive=True)
assert _found, "dataset causaops-sft is not attached: Add Input -> Your Datasets -> causaops-sft"
DATA_DIR = os.path.dirname(_found[0])  # Kaggle's mount path has changed over time; locate it instead
print("data:", DATA_DIR)
OUT = "/kaggle/working/causaops-lora"
MAX_LEN = 8192          # builder guarantees prompt + target <= 7,899 tokens
SEED = 20261201
VAL_FRACTION = 0.10     # held out BY CASE (never by example), for eval loss only
INFERENCE_TEMPLATE = "<|turn>user\n{prompt}<turn|>\n<|turn>model\n"  # llama-server /apply-template, 1 Dec 2026

# %%
rows = [json.loads(line) for line in open(f"{DATA_DIR}/train_pool_golden_8192.jsonl", encoding="utf-8")]
held_out = set(json.load(open(f"{DATA_DIR}/heldout_ids.json", encoding="utf-8")))
leaked = {r["meta"]["opaque_id"] for r in rows} & held_out
assert not leaked, f"held-out cases in training data: {sorted(leaked)[:5]}"

cases = sorted({r["meta"]["opaque_id"] for r in rows})
random.Random(SEED).shuffle(cases)
val_cases = set(cases[: math.ceil(len(cases) * VAL_FRACTION)])
train_rows = [r for r in rows if r["meta"]["opaque_id"] not in val_cases]
val_rows = [r for r in rows if r["meta"]["opaque_id"] in val_cases]
print(f"{len(rows)} examples, {len(cases)} cases -> train {len(train_rows)}, val {len(val_rows)} ({len(val_cases)} cases)")

# %%
from unsloth import FastModel
from unsloth.chat_templates import get_chat_template, train_on_responses_only

model, tokenizer = FastModel.from_pretrained(model_name=MODEL, dtype=None, max_seq_length=MAX_LEN,
                                             load_in_4bit=True, full_finetuning=False)
tokenizer = get_chat_template(tokenizer, chat_template="gemma-4")  # non-thinking template (small models)

# Train/inference format check: the prompt part must equal what llama-server sends, byte for byte.
probe = [{"role": "user", "content": "PROMPT"}]
rendered = tokenizer.apply_chat_template(probe, tokenize=False, add_generation_prompt=True).removeprefix("<bos>")
assert rendered == INFERENCE_TEMPLATE.format(prompt="PROMPT"), repr(rendered)

# %%
model = FastModel.get_peft_model(model, finetune_vision_layers=False, finetune_language_layers=True,
                                 finetune_attention_modules=True, finetune_mlp_modules=True,
                                 r=16, lora_alpha=16, lora_dropout=0, bias="none", random_state=SEED)

# %%
from datasets import Dataset


def to_text(batch: dict) -> dict:
    texts = [tokenizer.apply_chat_template(m, tokenize=False, add_generation_prompt=False).removeprefix("<bos>")
             for m in batch["messages"]]
    return {"text": texts}


train_ds = Dataset.from_list([{"messages": r["messages"]} for r in train_rows]).shuffle(seed=SEED).map(to_text, batched=True)
val_ds = Dataset.from_list([{"messages": r["messages"]} for r in val_rows]).map(to_text, batched=True)
if SMOKE:
    val_ds = val_ds.select(range(min(40, len(val_ds))))

# %%
import torch
from trl import SFTConfig, SFTTrainer

trainer = SFTTrainer(
    model=model, tokenizer=tokenizer, train_dataset=train_ds, eval_dataset=val_ds,
    args=SFTConfig(
        dataset_text_field="text", max_seq_length=MAX_LEN, packing=False,
        per_device_train_batch_size=1, gradient_accumulation_steps=16,
        warmup_steps=2 if SMOKE else 10, max_steps=6 if SMOKE else -1, num_train_epochs=1,
        learning_rate=1e-4, lr_scheduler_type="cosine", optim="adamw_8bit", weight_decay=0.001,
        logging_steps=1 if SMOKE else 5, eval_strategy="steps", eval_steps=3 if SMOKE else 50,
        save_steps=50, save_total_limit=2, seed=SEED, output_dir="/kaggle/working/ckpt", report_to="none"))
trainer = train_on_responses_only(trainer, instruction_part="<|turn>user\n", response_part="<|turn>model\n")

# %%
stats = trainer.train()  # after a session cut-off: trainer.train(resume_from_checkpoint=True)
losses = [h["loss"] for h in trainer.state.log_history if "loss" in h]
assert losses and all(math.isfinite(x) for x in losses), "non-finite loss: fp16 overflow? stop and report"
print("first/last loss:", losses[0], losses[-1], "| s/step:", round(stats.metrics["train_runtime"] / max(1, stats.global_step), 1))
print("peak GPU GB:", round(torch.cuda.max_memory_allocated() / 2**30, 2))
json.dump(trainer.state.log_history, open("/kaggle/working/log_history.json", "w"))

# %%
model.save_pretrained(OUT)
tokenizer.save_pretrained(OUT)

# %% [markdown]
# ## Adapter -> llama.cpp LoRA GGUF (full run only)
# Uses llama.cpp's own converter, so the result loads with `llama-server --lora causaops-lora.gguf`
# on top of the unchanged baseline GGUF. If Gemma 4 is not supported by the converter at this llama.cpp
# version, fall back to `model.save_pretrained_gguf(..., quantization_method="q4_0")` and also export the
# untrained base the same way, so the comparison still differs only by the training.

# %%
# !git clone --depth 1 https://github.com/ggml-org/llama.cpp /kaggle/working/llama.cpp
# !pip install -q -r /kaggle/working/llama.cpp/requirements/requirements-convert_lora_to_gguf.txt
# !python /kaggle/working/llama.cpp/convert_lora_to_gguf.py /kaggle/working/causaops-lora \
#     --base-model-id google/gemma-4-E4B-it --outtype f16 --outfile /kaggle/working/causaops-lora.gguf
