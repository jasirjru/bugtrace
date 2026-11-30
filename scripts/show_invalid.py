"""Print the first non-context invalid step's raw output for each case in a run.

Usage: python scripts/show_invalid.py <run_id> [max_cases]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW_CHARS = 260


def main() -> None:
    run_id = sys.argv[1]
    limit = int(sys.argv[2]) if len(sys.argv) > 2 else 7
    shown = 0
    for path in sorted((ROOT / "runs" / run_id / "traces").glob("*/*/*.json")):
        if path.name == "case_stats.json" or shown >= limit:
            continue
        trace = json.loads(path.read_text(encoding="utf-8"))
        invalid = [s for s in trace["steps"]
                   if s["action_type"] == "invalid" and "context" not in (s.get("error") or "")]
        if not invalid:
            continue
        step = invalid[0]
        shown += 1
        print(f'== {path.parent.name} step {step["step_id"]} | {(step.get("error") or "")[:70]}')
        print(repr(step["raw_model_output"][:RAW_CHARS]))


if __name__ == "__main__":
    main()
