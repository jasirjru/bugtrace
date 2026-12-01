"""Selective prediction ("I'm not sure") from label-free signals: risk-coverage on a recorded run.

The risk score is FIXED here before it is applied to the deployed run (A7-F2):
  risk = number of core verifier flags          (B2/B6/B5/target-kind evidence problems)
       + 1 if the answer was a forced Submit     (the agent ran out of budget, it did not choose to stop)
  tie-break: more tool steps = less confident.
The agent abstains on the highest-risk cases first. Labels enter only through eval_details.json.

Usage: python -I scripts/abstention_offline.py <run_dir> [<run_dir> ...]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "src"))

from verifier_offline import CORE_FLAGS, verify_run  # noqa: E402

COVERAGE_POINTS = (1.0, 0.9, 0.8, 0.7, 0.6, 0.5)


def case_signals(run_dir: Path, row: dict) -> tuple[int, int]:
    system = "boutique" if (run_dir / "traces" / "boutique" / row["opaque_id"]).is_dir() else "trainticket"
    stats_path = run_dir / "traces" / system / row["opaque_id"] / "case_stats.json"
    stats = json.loads(stats_path.read_text(encoding="utf-8")) if stats_path.is_file() else {}
    flags = row["report"]["flags"]
    risk = sum(bool(flags.get(f)) for f in CORE_FLAGS) + (1 if stats.get("forced_steps", 0) else 0)
    return risk, int(stats.get("steps", 0))


def risk_coverage(rows: list[dict], run_dir: Path) -> dict:
    scored = sorted(((*case_signals(run_dir, r), r["correct"]) for r in rows), key=lambda t: (t[0], t[1]))
    n = len(scored)
    errors_prefix, curve = 0, []
    for k, (_, _, correct) in enumerate(scored, 1):
        errors_prefix += 0 if correct else 1
        curve.append(errors_prefix / k)
    aurc = sum(curve) / n
    overall_error = curve[-1]
    points = {}
    for cov in COVERAGE_POINTS:
        k = max(1, round(cov * n))
        answered = scored[:k]
        acc = sum(c for *_, c in answered) / k
        points[f"{int(cov * 100)}%"] = {"answered": k, "accuracy": round(acc, 3)}
    risk_hist: dict[int, list[int]] = {}
    for risk, _, correct in scored:
        risk_hist.setdefault(risk, [0, 0])[0 if correct else 1] += 1
    return {"n": n, "overall_accuracy": round(1 - overall_error, 3), "aurc": round(aurc, 3),
            "random_aurc": round(overall_error, 3), "selective_accuracy": points,
            "by_risk_score": {k: {"right": v[0], "wrong": v[1]} for k, v in sorted(risk_hist.items())}}


def main() -> None:
    out = {}
    for arg in sys.argv[1:]:
        run_dir = Path(arg)
        out[run_dir.name] = risk_coverage(verify_run(run_dir), run_dir)
    target = ROOT / "runs" / "abstention_offline.json"
    previous = json.loads(target.read_text(encoding="utf-8")) if target.is_file() else {}
    target.write_text(json.dumps({**previous, **out}, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
