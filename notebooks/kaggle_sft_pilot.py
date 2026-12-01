"""SFT pilot for CausaOps on a free Kaggle T4 (16 GB): QLoRA on golden trajectories. NOT RUN YET.

Input: data/sft/train_pool_golden_8192.jsonl, uploaded as a PRIVATE Kaggle dataset (train_pool_a7 only;
the builder refuses dev50/dev150/test150 cases). Output: a LoRA adapter in /kaggle/working/adapter.

Order of work on Kaggle (Settings: GPU T4, Internet on):
  1. pip install -q "trl>=0.20" peft bitsandbytes accelerate datasets
  2. SMOKE = True  -> 20 steps; check the loss is finite and falling, and note s/step and peak memory
  3. SMOKE = False -> 1 epoch (~3,900 examples); about 6-10 h at 8K tokens [Guessing until the smoke run]

Known risks, to check in the smoke run before spending GPU hours:
  - MODEL_ID is unverified. Gemma 4 E4B may load only as an image-text model class; if
    AutoModelForCausalLM fails, use the class the model card names.
  - A T4 has no bf16. Gemma activations can overflow in fp16 (NaN loss). If they do, switch to
    Unsloth's Gemma build, which patches this, or keep compute in fp32 (slower).
  - Fair comparison: evaluate the merged model as GGUF Q4_0 (the baseline's quantisation) through the
    unchanged harness on dev150, and score it with the A7 Gate 2 rule against A7-B1.
"""
from __future__ import annotations

import json

import torch
from datasets import Dataset
from peft import LoraConfig
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
from trl import SFTConfig, SFTTrainer

MODEL_ID = "google/gemma-4-E4B-it"  # verify on the Hub before running
DATA = "/kaggle/input/causaops-sft/train_pool_golden_8192.jsonl"
OUT = "/kaggle/working/adapter"
SMOKE = True
MAX_LENGTH = 8192  # matches the builder's --max-tokens; nothing should be truncated
SEED = 20261201


def load_examples(path: str) -> Dataset:
    """Prompt-completion format, so the loss covers only the assistant target."""
    rows = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            ex = json.loads(line)
            user, assistant = ex["messages"]
            rows.append({"prompt": [user], "completion": [assistant], "opaque_id": ex["meta"]["opaque_id"]})
    return Dataset.from_list(rows).shuffle(seed=SEED)


def main() -> None:
    data = load_examples(DATA)
    tokenizer = AutoTokenizer.from_pretrained(MODEL_ID)
    model = AutoModelForCausalLM.from_pretrained(
        MODEL_ID, device_map="auto",
        quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                               bnb_4bit_compute_dtype=torch.float16,
                                               bnb_4bit_use_double_quant=True))
    config = SFTConfig(
        output_dir=OUT, seed=SEED, max_length=MAX_LENGTH, packing=False,
        completion_only_loss=True, per_device_train_batch_size=1, gradient_accumulation_steps=16,
        learning_rate=1e-4, lr_scheduler_type="cosine", warmup_ratio=0.03, num_train_epochs=1,
        max_steps=20 if SMOKE else -1, fp16=True, gradient_checkpointing=True,
        logging_steps=1 if SMOKE else 10, save_steps=50, save_total_limit=2, report_to="none")
    lora = LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05, task_type="CAUSAL_LM",
                      target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"])
    trainer = SFTTrainer(model=model, args=config, train_dataset=data.remove_columns("opaque_id"),
                         processing_class=tokenizer, peft_config=lora)
    trainer.train()
    trainer.save_model(OUT)
    print("peak GPU memory (GB):", round(torch.cuda.max_memory_allocated() / 2**30, 2))


if __name__ == "__main__":
    main()
