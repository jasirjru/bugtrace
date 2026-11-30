"""Print compact transcripts for hand reading (error analysis).

Usage: python -I scripts/show_transcripts.py <run_id> <source> [<source> ...]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
THOUGHT_CHARS = 160
OBS_CHARS = 120


def main() -> None:
    run_id, sources = sys.argv[1], set(sys.argv[2:])
    run = ROOT / "runs" / run_id
    for d in json.loads((run / "eval_details.json").read_text(encoding="utf-8")):
        if d["source"] not in sources:
            continue
        sys_name = d["source"].split("/")[0]
        path = run / "traces" / sys_name / d["opaque_id"] / f'{d["opaque_id"]}.json'
        trace = json.loads(path.read_text(encoding="utf-8"))
        gt = d.get("ground_truth") or {}
        pred = d.get("prediction") or {}
        print(f'\n##### {run_id} {d["source"]}  GT={gt.get("fault_object")}|{gt.get("root_cause")}  '
              f'PRED={pred.get("fault_object")}|{pred.get("root_cause")}  ECR={d["eval"].get("ECR")}')
        for s in trace["steps"]:
            thought = (s.get("thought") or "").replace("\n", " ")[:THOUGHT_CHARS]
            obs = (s.get("observation") or s.get("error") or "").replace("\n", " ")[:OBS_CHARS]
            args = json.dumps(s.get("action_input"))[:80] if s.get("action_input") else ""
            print(f'{s["step_id"]:>2} {s.get("action_name") or s.get("action_type")} {args}\n'
                  f'   T: {thought}\n   O: {obs}')


if __name__ == "__main__":
    main()
