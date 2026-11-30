"""Model-free harness check: replay golden trajectories through the scoring path.

Builds traces in the same layout run_spike.py writes (opaque IDs), with a Submit of the
ground-truth answer, so evaluate_run.py exercises staging + the reference evaluator.
Expected: JRA = 1.0 and ECR near 1.0. Reads labels on purpose; never used by the agent.
Usage: python -I scripts/golden_replay.py
"""
from __future__ import annotations

import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "external" / "Cloud-OpsBench"
RUN = ROOT / "runs" / "GOLD"
ARGS_RE = re.compile(r"arguments=(\{.*\})\s*$", re.S)
KEY_RE = re.compile(r"([{,]\s*)([A-Za-z_][A-Za-z0-9_]*)\s*:")


def parse_arguments(calling: str) -> dict:
    match = ARGS_RE.search(calling)
    if not match:
        return {}
    literal = KEY_RE.sub(lambda m: f"{m.group(1)}'{m.group(2)}':", match.group(1))
    args = ast.literal_eval(literal)
    return {k: v for k, v in args.items() if v is not None}


def build_trace(rec: dict) -> dict:
    source = rec["source"]
    gold = json.loads((BENCH / "golden-trajectory" / source / "path1.json").read_text(encoding="utf-8"))
    truth = json.loads((BENCH / "benchmark" / source / "metadata.json").read_text(encoding="utf-8"))["result"]
    steps = []
    for i, s in enumerate(gold["diagnostic_trace"], 1):
        steps.append({"step_id": i, "action_type": "tool", "action_name": s["tool_name"],
                      "action_input": parse_arguments(s["calling"]), "observation": s.get("output"),
                      "error": None, "final_answer": None})
    answer = {"key_evidence_summary": "golden replay", "top_3_predictions": [
        {"rank": r, "fault_object": truth["fault_object"], "root_cause": truth["root_cause"]} for r in (1, 2, 3)]}
    steps.append({"step_id": len(steps) + 1, "action_type": "submit", "action_name": "Submit",
                  "action_input": answer, "observation": '{"submitted": true}', "error": None,
                  "final_answer": json.dumps(answer)})
    return {"case_id": rec["opaque_id"], "finished": True, "stop_reason": "submit",
            "final_answer": json.dumps(answer), "steps": steps}


def main() -> None:
    records = json.loads((ROOT / "data/splits/dev50.json").read_text(encoding="utf-8"))
    for rec in records:
        trace_dir = RUN / "traces" / rec["system"] / rec["opaque_id"]
        trace_dir.mkdir(parents=True, exist_ok=True)
        (trace_dir / f'{rec["opaque_id"]}.json').write_text(json.dumps(build_trace(rec)), encoding="utf-8")
        (trace_dir / "case_stats.json").write_text(json.dumps({"wall_seconds": 0, "truncations": 0}), encoding="utf-8")
    (RUN / "run_info.json").write_text(json.dumps({"run_id": "GOLD", "model": "golden", "arm": "replay",
                                                   "memory": {}, "label_guard_violations": []}), encoding="utf-8")
    print(f"wrote {len(records)} golden traces -> {RUN}")


if __name__ == "__main__":
    main()
