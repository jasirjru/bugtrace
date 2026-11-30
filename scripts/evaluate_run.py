"""Score a spike run with Cloud-OpsBench's own evaluator, plus protocol §5 metrics.

Runs as a separate process after the agent finishes; the only component that reads labels.
Usage: python -I scripts/evaluate_run.py <run_id> [--split data/splits/dev50.json]
"""
from __future__ import annotations

import argparse
import json
import random
import shutil
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "external" / "Cloud-OpsBench"
BOOTSTRAP_SAMPLES = 10_000
SEED = 20261126
CI_METRICS = ("JRA", "CA", "ECR", "valid_action_rate")
EVAL_METRICS = ("CA", "FA", "JRA", "MC", "EOC", "ECR", "EE", "steps", "RAR")


def bootstrap_ci(values: list[float]) -> list[float]:
    rng = random.Random(SEED)
    n = len(values)
    means = sorted(sum(rng.choice(values) for _ in range(n)) / n for _ in range(BOOTSTRAP_SAMPLES))
    return [round(means[int(0.025 * BOOTSTRAP_SAMPLES)], 3), round(means[int(0.975 * BOOTSTRAP_SAMPLES)], 3)]


def percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(q * (len(ordered) - 1))))]


def harness_metrics(trace: dict) -> dict:
    steps = trace.get("steps", [])
    valid = [s for s in steps if s.get("action_type") in ("tool", "submit") and not s.get("error")]
    overflow = [s for s in steps if "context_overflow" in str(s.get("error") or "")]
    return {
        "valid_action_rate": len(valid) / len(steps) if steps else 0.0,
        "submitted": 1.0 if trace.get("stop_reason") == "submit" else 0.0,
        "context_overflow_steps": len(overflow),
        "n_steps_total": len(steps),
    }


def stage_trace(run_dir: Path, model: str, source: str, opaque: str, system: str) -> tuple[Path, Path, str]:
    sys_name, category, case_id = source.split("/")
    src = run_dir / "traces" / system / opaque / f"{opaque}.json"
    agent_root = run_dir / "eval_stage" / sys_name / model / category
    dest = agent_root / case_id / f"{case_id}.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if src.is_file():
        shutil.copy2(src, dest)
    return agent_root, BENCH / "process-label" / sys_name / category, case_id


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("run_id")
    p.add_argument("--split", default=str(ROOT / "data/splits/dev50.json"))
    args = p.parse_args()
    run_dir = ROOT / "runs" / args.run_id
    info = json.loads((run_dir / "run_info.json").read_text(encoding="utf-8"))
    sys.path.insert(0, str(BENCH / "agents" / "cloudops_agent"))
    import evaluation as ev  # reference evaluator, unmodified

    details = []
    for rec in json.loads(Path(args.split).read_text(encoding="utf-8")):
        agent_root, label_root, case_id = stage_trace(run_dir, info["model"], rec["source"],
                                                      rec["opaque_id"], rec["system"])
        detail = ev.evaluate_case(case_id, label_root, agent_root)
        trace_path = run_dir / "traces" / rec["system"] / rec["opaque_id"] / f"{rec['opaque_id']}.json"
        stats_path = trace_path.parent / "case_stats.json"
        trace = json.loads(trace_path.read_text(encoding="utf-8")) if trace_path.is_file() else {}
        stats = json.loads(stats_path.read_text(encoding="utf-8")) if stats_path.is_file() else {}
        details.append({"source": rec["source"], "opaque_id": rec["opaque_id"],
                        "difficulty_free_category": rec["source"].split("/")[1],
                        "eval": detail.get("metrics", {}), "eval_error": detail.get("error"),
                        "prediction": (detail.get("top_3_predictions") or [None])[0],
                        "ground_truth": detail.get("ground_truth"),
                        **harness_metrics(trace), "wall_seconds": stats.get("wall_seconds"),
                        "truncations": stats.get("truncations", 0)})

    def col(name: str) -> list[float]:
        return [float(d["eval"].get(name, 0.0)) if name in EVAL_METRICS else float(d[name]) for d in details]

    n = len(details)
    walls = [d["wall_seconds"] for d in details if d["wall_seconds"] is not None]
    summary = {
        "run_id": args.run_id, "model": info["model"], "arm": info["arm"], "n_cases": n,
        "metrics": {m: round(statistics.mean(col(m)), 3) for m in EVAL_METRICS},
        "valid_action_rate": round(statistics.mean(col("valid_action_rate")), 3),
        "submit_rate": round(statistics.mean(col("submitted")), 3),
        "context_overflow_case_rate": round(sum(d["context_overflow_steps"] > 0 for d in details) / n, 3),
        "truncation_case_rate": round(sum(d["truncations"] > 0 for d in details) / n, 3),
        "latency_s": {"p50": round(percentile(walls, 0.5)), "p95": round(percentile(walls, 0.95))} if walls else {},
        "ci95": {m: bootstrap_ci(col(m) if m != "valid_action_rate" else col("valid_action_rate"))
                 for m in CI_METRICS},
        "by_system": {s: {m: round(statistics.mean([float(d["eval"].get(m, 0)) for d in details
                                                    if d["source"].startswith(s)]), 3) for m in ("CA", "JRA", "ECR")}
                      for s in ("boutique", "trainticket")},
        "memory": info.get("memory"), "label_guard_violations": len(info.get("label_guard_violations", [])),
        "eval_errors": {e: sum(d["eval_error"] == e for d in details) for e in {d["eval_error"] for d in details} if e},
    }
    (run_dir / "eval_details.json").write_text(json.dumps(details, indent=2), encoding="utf-8")
    (run_dir / "eval_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
