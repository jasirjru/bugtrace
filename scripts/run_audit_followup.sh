#!/usr/bin/env bash
# A6 audit follow-up, run after the noise-floor runs: prompt-cache test on Gemma, then the
# Qwen3-8B live check (P1 harness, 10 R5C-overflow cases). Stops the server at the end.
set -u
ROOT=/c/Studio/AI-ML/causaops
PY="$ROOT/.venv/Scripts/python.exe"
SERVER="$ROOT/tools/llama.cpp/llama-server.exe"
LOG="$ROOT/runs/logs"
wait_health() {
  curl -s --retry 90 --retry-delay 2 --retry-all-errors --retry-connrefused -o /dev/null \
    -w "%{http_code}" http://127.0.0.1:8080/health
}
stop_server() { taskkill //F //IM llama-server.exe > /dev/null 2>&1; sleep 3; }

echo "=== prompt cache test $(date -Iseconds)"
"$PY" -I "$ROOT/scripts/test_prompt_cache.py"

echo "=== Qwen3-8B live check $(date -Iseconds)"
stop_server
"$SERVER" -m "$ROOT/models/Qwen3-8B-Q4_K_M.gguf" -c 16384 -ngl 99 -np 1 --reasoning off \
  --host 127.0.0.1 --port 8080 -ctk q8_0 -ctv q8_0 > "$LOG/server_qwen3_8b_audit.log" 2>&1 &
[ "$(wait_health)" = "200" ] || { echo "Qwen3-8B server failed to start"; exit 1; }
"$PY" "$ROOT/scripts/run_phase1.py" --run-id Q8-P1-ovf10 --model qwen3-8b \
  --manifest "$ROOT/data/public_cases/manifest_r5c_overflow10.json" < /dev/null >> "$LOG/Q8-P1-ovf10.log" 2>&1
"$PY" -I "$ROOT/scripts/evaluate_run.py" Q8-P1-ovf10 --split "$ROOT/data/splits/r5c_overflow10.json" \
  > "$LOG/Q8-P1-ovf10_eval.log" 2>&1
"$PY" -I "$ROOT/scripts/code_failures.py" Q8-P1-ovf10 >> "$LOG/Q8-P1-ovf10_eval.log" 2>&1
grep -E '"JRA"|submit_rate|context_overflow_case_rate' "$ROOT/runs/Q8-P1-ovf10/eval_summary.json" | head -3
stop_server
echo "FOLLOWUP DONE $(date -Iseconds)"
