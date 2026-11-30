#!/usr/bin/env bash
# Amendment A7 baseline: P1 configuration + A7 fixes, run twice on dev150 (A7-B1, A7-B2). Resumable.
set -u
ROOT=/c/Studio/AI-ML/causaops
PY="$ROOT/.venv/Scripts/python.exe"
SERVER="$ROOT/tools/llama.cpp/llama-server.exe"
LOG="$ROOT/runs/logs"
MANIFEST="$ROOT/data/public_cases/manifest_dev150.json"
SPLIT="$ROOT/data/splits/dev150.json"
health() { curl -s -m 3 -o /dev/null -w "%{http_code}" http://127.0.0.1:8080/health; }
if [ "$(health)" != "200" ]; then
  "$SERVER" -m "$ROOT/models/gemma-4-E4B-it-Q4_0.gguf" -c 16384 -ngl 99 -np 1 --reasoning off \
    --host 127.0.0.1 --port 8080 > "$LOG/server_gemma_a7.log" 2>&1 &
  curl -s --retry 90 --retry-delay 2 --retry-all-errors --retry-connrefused -o /dev/null http://127.0.0.1:8080/health
fi
run() {
  local id=$1
  [ -f "$ROOT/runs/$id/eval_summary.json" ] && return
  echo "=== $id $(date -Iseconds)"
  "$PY" "$ROOT/scripts/run_phase1.py" --run-id "$id" --model gemma-4-e4b --manifest "$MANIFEST" < /dev/null >> "$LOG/$id.log" 2>&1
  "$PY" -I "$ROOT/scripts/evaluate_run.py" "$id" --split "$SPLIT" > "$LOG/${id}_eval.log" 2>&1
  "$PY" -I "$ROOT/scripts/code_failures.py" "$id" >> "$LOG/${id}_eval.log" 2>&1
  grep -E '"JRA"|submit_rate' "$ROOT/runs/$id/eval_summary.json" | head -2
}
run A7-B1
run A7-B2
echo "A7 BASELINE DONE $(date -Iseconds)"
