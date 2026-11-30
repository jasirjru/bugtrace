"""A7 validity check: are the two baseline runs on dev150 identical, and what is the unseen-pair JRA?

A7 rule: the baseline is valid as a single greedy run only if A7-B1 and A7-B2 have 0 discordant
cases on per-case JRA; otherwise every configuration needs k = 3 runs.
Also compares full trajectories (action sequence and raw model text) per case.
Run: python -I scripts/a7_check.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from noise_floor import pair  # noqa: E402

RUNS = ("A7-B1", "A7-B2")
OUT = ROOT / "runs" / "a7_check.json"
METRICS = ("JRA", "CA", "FA", "ECR")


def details(run: str) -> dict[str, dict]:
    rows = json.loads((ROOT / "runs" / run / "eval_details.json").read_text(encoding="utf-8"))
    return {d["opaque_id"]: d for d in rows}


def trajectory(run: str, d: dict) -> list[tuple]:
    sys_name = d["source"].split("/")[0]
    path = ROOT / "runs" / run / "traces" / sys_name / d["opaque_id"] / f'{d["opaque_id"]}.json'
    steps = json.loads(path.read_text(encoding="utf-8")).get("steps", [])
    return [(s.get("action_name"), json.dumps(s.get("action_input"), sort_keys=True),
             s.get("raw_model_output")) for s in steps]


def mean(rows: dict[str, dict], metric: str, ids=None) -> float:
    keys = list(rows) if ids is None else [k for k in rows if k in ids]
    return round(sum(rows[k]["eval"][metric] for k in keys) / len(keys), 3)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    a, b = (details(r) for r in RUNS)
    assert set(a) == set(b), "runs cover different cases"
    jra = {r: {k: int(v["eval"]["JRA"] == 1) for k, v in rows.items()} for r, rows in zip(RUNS, (a, b))}
    same_traj = [k for k in a if trajectory(RUNS[0], a[k]) == trajectory(RUNS[1], b[k])]
    same_pred = [k for k in a if a[k]["prediction"] == b[k]["prediction"]]
    build = json.loads((ROOT / "data" / "sft" / "build_report.json").read_text(encoding="utf-8"))
    unseen = set(build["overlap_dev150"]["unseen_opaque_ids"])
    report = {
        "n": len(a),
        "jra_pair": pair(jra[RUNS[0]], jra[RUNS[1]]),
        "identical_trajectories": len(same_traj),
        "identical_predictions": len(same_pred),
        "metrics": {r: {m: mean(rows, m) for m in METRICS} for r, rows in zip(RUNS, (a, b))},
        "unseen_pair": {"n": len(unseen & set(a)),
                        **{r: mean(rows, "JRA", unseen) for r, rows in zip(RUNS, (a, b))}},
        "seen_pair": {"n": len(set(a) - unseen),
                      **{r: mean(rows, "JRA", set(a) - unseen) for r, rows in zip(RUNS, (a, b))}},
    }
    report["a7_single_run_valid"] = report["jra_pair"]["discordant"] == 0
    OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
