"""Run a Phase 1 configuration (build plan §1) over a manifest of public cases.

Usage:
  python scripts/run_phase1.py --run-id P1 --model gemma-4-e4b [--no-mask] [--no-dedup]
                               [--no-force] [--no-schema] [--port 8080] [--limit N]
The label guard is installed before any agent code is imported. Resumable.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from causaops_spike.isolation import install_label_guard  # noqa: E402

BENCH = ROOT / "external" / "Cloud-OpsBench"


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--run-id", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--port", type=int, default=8080)
    p.add_argument("--manifest", default=str(ROOT / "data/public_cases/manifest_dev50.json"))
    p.add_argument("--public-root", default=str(ROOT / "data/public_cases"))
    p.add_argument("--limit", type=int, default=0)
    for flag in ("mask", "dedup", "force", "schema"):
        p.add_argument(f"--no-{flag}", action="store_true")
    p.add_argument("--temperature", type=float, default=0.0, help="0 = greedy (gate runs)")
    p.add_argument("--seed", type=int, default=None)
    return p.parse_args()


def main() -> None:
    args = parse_args()
    violations: list[str] = []
    install_label_guard(BENCH, violations)

    from causaops_spike import phase1, runner  # imported after the guard

    opts = phase1.Phase1Options(mask=not args.no_mask, dedup=not args.no_dedup,
                                force_submit=not args.no_force, schema=not args.no_schema,
                                temperature=args.temperature, seed=args.seed)
    ref = runner.import_reference_agent(BENCH)
    entries = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    if args.limit:
        entries = entries[: args.limit]
    run_dir = ROOT / "runs" / args.run_id
    base_url = f"http://127.0.0.1:{args.port}/v1"
    monitor = runner.MemoryMonitor().start()
    stats = []
    for i, entry in enumerate(entries, 1):
        trace_dir = run_dir / "traces" / entry["system"] / entry["opaque_id"]
        done = trace_dir / "case_stats.json"
        if done.is_file():
            stats.append(json.loads(done.read_text(encoding="utf-8")))
            continue
        case_dir = Path(args.public_root) / entry["system"] / entry["opaque_id"]
        result = phase1.run_case_phase1(ref, case_dir, entry, base_url, args.model, trace_dir, opts)
        runner.write_json(done, result)
        stats.append(result)
        print(f"[{i}/{len(entries)}] {entry['opaque_id']} {result['stop_reason']} steps={result['steps']} "
              f"dup={result['duplicates']} forced={result['forced_steps']} {result['wall_seconds']:.0f}s",
              flush=True)
    runner.write_json(run_dir / "run_info.json", {
        "run_id": args.run_id, "model": args.model, "arm": "P1", "options": opts.__dict__,
        "n_cases": len(stats), "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "label_guard_violations": violations, "memory": monitor.stop(),
        "totals": {k: sum(s.get(k, 0) for s in stats)
                   for k in ("duplicates", "forced_steps", "truncations")}})
    print(f"done: {len(stats)} cases, guard violations={len(violations)}")


if __name__ == "__main__":
    main()
