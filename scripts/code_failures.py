"""First-pass failure coding of spike transcripts (checked by hand afterwards).

Each case gets every code that applies; counts are per case.
Usage: python -I scripts/code_failures.py R1 [R3 ...]
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTEXT_LIMIT = 16384
CONTEXT_NEAR_FULL = CONTEXT_LIMIT - 600
LOOP_REPEATS = 3


def signature(step: dict) -> str:
    return f'{step.get("action_name")}:{json.dumps(step.get("action_input"), sort_keys=True)}'


def code_case(trace: dict, detail: dict) -> list[str]:
    steps = trace.get("steps", [])
    codes = []
    sigs = Counter(signature(s) for s in steps if s.get("action_type") == "tool")
    if any(n >= LOOP_REPEATS for n in sigs.values()):
        codes.append("loop_repeated_identical_call")
    if any("Tool execution failed" in str(s.get("error") or "") for s in steps):
        codes.append("tool_args_invalid")
    if any("Unknown tool" in str(s.get("error") or "") for s in steps):
        codes.append("unknown_tool")
    # A7: a step that failed because the prompt overflowed the context is not a format failure
    if any(s.get("action_type") == "invalid" and "context_overflow" not in str(s.get("error") or "")
           for s in steps):
        codes.append("format_unparseable")
    if any(s.get("action_type") == "submit" and s.get("error") for s in steps):
        codes.append("submit_schema_error")
    if any((s.get("input_tokens") or 0) >= CONTEXT_NEAR_FULL for s in steps) or any(
            "context_overflow" in str(s.get("error") or "") for s in steps):
        codes.append("context_exhausted")
    if trace.get("stop_reason") != "submit":
        codes.append("never_submitted")
    else:
        ev = detail.get("eval", {})
        if ev.get("JRA"):
            codes.append("correct")
        elif ev.get("CA") and not ev.get("FA"):
            codes.append("right_component_wrong_fault")
        elif ev.get("FA") and not ev.get("CA"):
            codes.append("right_fault_wrong_component")
        else:
            codes.append("wrong_component_and_fault")
        if ev.get("JRA") and not ev.get("ECR"):
            codes.append("correct_without_evidence_closure")
    return codes


def main() -> None:
    out = {}
    for run_id in sys.argv[1:]:
        run = ROOT / "runs" / run_id
        details = json.loads((run / "eval_details.json").read_text(encoding="utf-8"))
        per_case, totals = {}, Counter()
        for d in details:
            sys_name = d["source"].split("/")[0]
            trace_path = run / "traces" / sys_name / d["opaque_id"] / f'{d["opaque_id"]}.json'
            trace = json.loads(trace_path.read_text(encoding="utf-8")) if trace_path.is_file() else {}
            codes = code_case(trace, d)
            per_case[d["source"]] = codes
            totals.update(codes)
        out[run_id] = {"n": len(details), "counts": dict(totals.most_common()), "per_case": per_case}
        (run / "failure_codes.json").write_text(json.dumps(out[run_id], indent=2), encoding="utf-8")
        print(run_id, json.dumps(out[run_id]["counts"]))


if __name__ == "__main__":
    main()
