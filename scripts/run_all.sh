#!/usr/bin/env bash
# Runs the pre-registered spike configurations R1..R5 sequentially, then scores each.
# Assumes R1's server (Qwen3.5-4B) may already be running on :8080.
set -u
ROOT=/c/Studio/AI-ML/causaops
PY="$ROOT/.venv/Scripts/python.exe"
SERVER="$ROOT/tools/llama.cpp/llama-server.exe"
LOG="$ROOT/runs/logs"
mkdir -p "$LOG"

wait_health() {
  curl -s --retry 90 --retry-delay 2 --retry-all-errors --retry-connrefused -o /dev/null \
    -w "%{http_code}" http://127.0.0.1:8080/health
}

stop_server() { taskkill //F //IM llama-server.exe > /dev/null 2>&1; }

start_server() {  # $1 gguf, $2 log name, rest = extra flags
  local gguf=$1 name=$2; shift 2
  stop_server
  "$SERVER" -m "$ROOT/models/$gguf" -c 16384 -ngl 99 -np 1 --reasoning off \
    --host 127.0.0.1 --port 8080 "$@" > "$LOG/server_$name.log" 2>&1 &
  [ "$(wait_health)" = "200" ]
}

done_run() { [ -f "$ROOT/runs/$1/eval_summary.json" ]; }

run_and_score() {  # $1 run id, $2 model label, $3 arm. Resumes: finished cases are skipped.
  echo "=== $1 $2 $3 $(date -Iseconds)"
  "$PY" "$ROOT/scripts/run_spike.py" --run-id "$1" --model "$2" --arm "$3" >> "$LOG/$1.log" 2>&1
  "$PY" -I "$ROOT/scripts/evaluate_run.py" "$1" > "$LOG/$1_eval.log" 2>&1
  grep -E '"JRA"|valid_action_rate|submit_rate' "$ROOT/runs/$1/eval_summary.json" | head -4
}

# All model files were downloaded on 26 Nov 2026 (see docs/RESUME.md).

# R1, R2: Qwen3.5-4B
if ! done_run R1 || ! done_run R2; then
  start_server Qwen3.5-4B-Q4_K_M.gguf qwen35_4b
  done_run R1 || run_and_score R1 qwen3.5-4b C
  done_run R2 || run_and_score R2 qwen3.5-4b U
fi

# R3: Gemma 4 E4B (retry with flash attention off if it fails to start)
if done_run R3; then :
elif start_server gemma-4-E4B-it-Q4_0.gguf gemma4_e4b; then
  run_and_score R3 gemma-4-e4b C
else
  echo "R3: server failed with fa=auto, retrying with -fa off" | tee -a "$LOG/deviations.log"
  start_server gemma-4-E4B-it-Q4_0.gguf gemma4_e4b_faoff -fa off && run_and_score R3 gemma-4-e4b C
fi

# R4: Nemotron 3 Nano 4B
done_run R4 || { start_server NVIDIA-Nemotron3-Nano-4B-Q4_K_M.gguf nemotron_4b && run_and_score R4 nemotron-3-nano-4b C; }

# R5: Qwen3-8B reproduction anchor (8-bit KV cache, amendment A2)
done_run R5 || { start_server Qwen3-8B-Q4_K_M.gguf qwen3_8b -ctk q8_0 -ctv q8_0 && run_and_score R5 qwen3-8b U; }

"$PY" -I "$ROOT/scripts/gate.py" > "$LOG/gate.log" 2>&1

stop_server
echo "ALL DONE $(date -Iseconds)"
