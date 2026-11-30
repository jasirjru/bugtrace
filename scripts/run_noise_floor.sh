#!/usr/bin/env bash
# Amendment A6 noise-floor diagnostics. Assumes the Gemma server is up on :8080. Resumable.
set -u
ROOT=/c/Studio/AI-ML/causaops
PY="$ROOT/.venv/Scripts/python.exe"
LOG="$ROOT/runs/logs"
run() {  # $1 run id, rest = flags
  local id=$1; shift
  [ -f "$ROOT/runs/$id/eval_summary.json" ] && return
  echo "=== $id $* $(date -Iseconds)"
  "$PY" "$ROOT/scripts/run_phase1.py" --run-id "$id" --model gemma-4-e4b "$@" < /dev/null >> "$LOG/$id.log" 2>&1
  "$PY" -I "$ROOT/scripts/evaluate_run.py" "$id" > "$LOG/${id}_eval.log" 2>&1
  "$PY" -I "$ROOT/scripts/code_failures.py" "$id" >> "$LOG/${id}_eval.log" 2>&1
  grep -E '"JRA"|submit_rate' "$ROOT/runs/$id/eval_summary.json" | head -2
}
run P1-t0
run P1-s1 --temperature 0.7 --seed 1
run P1-s2 --temperature 0.7 --seed 2
run P1-s3 --temperature 0.7 --seed 3
echo "NOISE DONE $(date -Iseconds)"
