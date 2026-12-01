#!/usr/bin/env bash
# Evaluate an SFT LoRA adapter on dev150 under the A7 configuration, then compare with A7-B1 (Gate 2).
# Usage: bash scripts/run_sft_eval.sh RUN_ID path/to/causaops-lora.gguf
# The base GGUF, server flags, harness and grammar are those of A7-B1; only --lora is added.
set -euo pipefail
ROOT=/c/Studio/AI-ML/causaops
PY="$ROOT/.venv/Scripts/python.exe"
SERVER="$ROOT/tools/llama.cpp/llama-server.exe"
LOG="$ROOT/runs/logs"
ID=${1:?run id}
LORA=${2:?adapter gguf}
[ -f "$LORA" ] || { echo "adapter not found: $LORA" >&2; exit 1; }
if curl -s -m 3 -o /dev/null http://127.0.0.1:8080/health; then
  echo "a server is already on :8080; stop it first so the base model is not evaluated by mistake" >&2
  exit 1
fi
"$SERVER" -m "$ROOT/models/gemma-4-E4B-it-Q4_0.gguf" --lora "$LORA" -c 16384 -ngl 99 -np 1 --reasoning off \
  --host 127.0.0.1 --port 8080 > "$LOG/server_$ID.log" 2>&1 &
curl -s --retry 90 --retry-delay 2 --retry-all-errors --retry-connrefused -o /dev/null http://127.0.0.1:8080/health
# Guard: the adapter must be loaded and active, or the run would silently score the untrained model
curl -s http://127.0.0.1:8080/lora-adapters | "$PY" -I -c "
import json, sys
adapters = json.load(sys.stdin)
assert adapters and all(a.get('scale', 0) > 0 for a in adapters), f'LoRA not active: {adapters}'
print('LoRA active:', adapters)"
"$PY" "$ROOT/scripts/run_phase1.py" --run-id "$ID" --model gemma-4-e4b-sft \
  --manifest "$ROOT/data/public_cases/manifest_dev150.json" < /dev/null >> "$LOG/$ID.log" 2>&1
"$PY" -I "$ROOT/scripts/evaluate_run.py" "$ID" --split "$ROOT/data/splits/dev150.json" > "$LOG/${ID}_eval.log" 2>&1
"$PY" -I "$ROOT/scripts/code_failures.py" "$ID" >> "$LOG/${ID}_eval.log" 2>&1
"$PY" -I "$ROOT/scripts/compare_runs.py" A7-B1 "$ID"
