"""A6 audit: seeded, stratified sample of P1 cases with a compact raw-trace dump for hand checking.
Run: python -I scripts/sample_for_handcheck.py P1 15 > runs/P1/handcheck_dump.txt
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEED = 20261127
OBS_CHARS, THOUGHT_CHARS = 170, 130


def primary_label(codes: list[str]) -> str:
    for key in ("never_submitted", "loop_repeated_identical_call", "correct", "right_component_wrong_fault",
                "right_fault_wrong_component", "wrong_component_and_fault"):
        if key in codes:
            return key
    return codes[0] if codes else "none"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # traces contain non-cp1252 characters; -I ignores PYTHONIOENCODING
    run_id, k = sys.argv[1], int(sys.argv[2])
    run = ROOT / "runs" / run_id
    details = {d["source"]: d for d in json.loads((run / "eval_details.json").read_text(encoding="utf-8"))}
    codes = json.loads((run / "failure_codes.json").read_text(encoding="utf-8"))["per_case"]
    strata: dict[str, list[str]] = {}
    for src, c in sorted(codes.items()):
        strata.setdefault(primary_label(c), []).append(src)
    rng = random.Random(SEED)
    picked: list[str] = []
    while len(picked) < k and any(strata.values()):  # round-robin over strata
        for label in sorted(strata):
            if strata[label] and len(picked) < k:
                picked.append(strata[label].pop(rng.randrange(len(strata[label]))))
    for src in picked:
        d = details[src]
        trace_path = run / "traces" / src.split("/")[0] / d["opaque_id"] / f'{d["opaque_id"]}.json'
        trace = json.loads(trace_path.read_text(encoding="utf-8"))
        ev = d["eval"]
        print(f"\n######## {src} ({d['opaque_id']})  labels={codes[src]}")
        print(f"GT  : {d['ground_truth']}")
        print(f"PRED: {d['prediction']}")
        print(f"eval: CA={ev['CA']} FA={ev['FA']} JRA={ev['JRA']} ECR={ev['ECR']} MC={ev['MC']} stop={trace['stop_reason']}")
        for s in trace["steps"]:
            obs = (s.get("observation") or s.get("error") or "").replace("\n", " | ")
            print(f" {s['step_id']:>2} {s['action_type']:7s} {s['action_name']} {json.dumps(s['action_input'])[:110]}")
            print(f"    T: {(s.get('thought') or '')[:THOUGHT_CHARS]}")
            if s["action_type"] != "submit":
                print(f"    O: {obs[:OBS_CHARS]}")
            else:
                print(f"    SUBMIT: {json.dumps(s.get('final_answer'))[:400]}")


if __name__ == "__main__":
    main()
