#!/usr/bin/env bash
# Pre-registered Phase 1 runs (amendments A4, A5). Assumes the Gemma server is up on :8080.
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
  grep -E '"JRA"|valid_action_rate|submit_rate' "$ROOT/runs/$id/eval_summary.json" | head -3
}
run P1
run P1-noschema --no-schema
run P1-nomask --no-mask
run P1-noforce --no-force
run P1-nodedup --no-dedup
echo "PHASE1 DONE $(date -Iseconds)"
