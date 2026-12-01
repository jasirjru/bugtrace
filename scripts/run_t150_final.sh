#!/usr/bin/env bash
# v1 final exam (amendment A9): score A7-F2, then test150 once with the deployed config and the R3 reference.
# Resumable: runs with an eval_summary.json are skipped; cases with case_stats.json are skipped inside a run.
set -u
ROOT=/c/Studio/AI-ML/causaops
PY="$ROOT/.venv/Scripts/python.exe"
LOG="$ROOT/runs/logs"
SERVER="$ROOT/tools/llama.cpp/llama-server.exe"
T150="$ROOT/data/public_cases/manifest_test150.json"
SPLIT_T="$ROOT/data/splits/test150.json"
SPLIT_D="$ROOT/data/splits/dev150.json"

health() { curl -s -m 3 -o /dev/null -w "%{http_code}" http://127.0.0.1:8080/health; }
ensure_server() {
  if [ "$(health)" != "200" ]; then
    "$SERVER" -m "$ROOT/models/gemma-4-E4B-it-Q4_0.gguf" -c 16384 -ngl 99 -np 1 --reasoning off \
      --host 127.0.0.1 --port 8080 > "$LOG/server_gemma_t150.log" 2>&1 &
    curl -s --retry 90 --retry-delay 2 --retry-all-errors --retry-connrefused -o /dev/null http://127.0.0.1:8080/health
  fi
}

# 1. Wait for the A7-F2 agent process to finish, then score it on dev150.
while ps -ef | grep -v grep | grep -q "run-id A7-F2"; do sleep 30; done
if [ ! -f "$ROOT/runs/A7-F2/eval_summary.json" ]; then
  "$PY" -I "$ROOT/scripts/evaluate_run.py" A7-F2 --split "$SPLIT_D" > "$LOG/A7-F2_eval.log" 2>&1
  "$PY" -I "$ROOT/scripts/code_failures.py" A7-F2 >> "$LOG/A7-F2_eval.log" 2>&1
fi
echo "=== A7-F2 scored $(date -Iseconds)"

# 2. Final exam runs (A9).
ensure_server
if [ ! -f "$ROOT/runs/T150-F2/eval_summary.json" ]; then
  echo "=== T150-F2 $(date -Iseconds)"
  "$PY" "$ROOT/scripts/run_phase1.py" --run-id T150-F2 --model gemma-4-e4b --manifest "$T150" \
    --no-mask --no-dedup < /dev/null >> "$LOG/T150-F2.log" 2>&1
  "$PY" -I "$ROOT/scripts/evaluate_run.py" T150-F2 --split "$SPLIT_T" > "$LOG/T150-F2_eval.log" 2>&1
  "$PY" -I "$ROOT/scripts/code_failures.py" T150-F2 >> "$LOG/T150-F2_eval.log" 2>&1
fi
if [ ! -f "$ROOT/runs/T150-R3/eval_summary.json" ]; then
  echo "=== T150-R3 $(date -Iseconds)"
  "$PY" "$ROOT/scripts/run_spike.py" --run-id T150-R3 --model gemma-4-e4b --arm C --manifest "$T150" \
    < /dev/null >> "$LOG/T150-R3.log" 2>&1
  "$PY" -I "$ROOT/scripts/evaluate_run.py" T150-R3 --split "$SPLIT_T" > "$LOG/T150-R3_eval.log" 2>&1
  "$PY" -I "$ROOT/scripts/code_failures.py" T150-R3 >> "$LOG/T150-R3_eval.log" 2>&1
fi
echo "T150 FINAL DONE $(date -Iseconds)"
