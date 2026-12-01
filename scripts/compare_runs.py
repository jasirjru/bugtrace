"""Paired comparison of two scored runs on the same cases (pre-registered rules only).

- A4 keep/drop (Phase 1 fixes; A7 re-applies it on dev150): a fix is dropped only if removing it raises
  JRA by >= 2 cases with no submit-rate loss.
- A7 Gate 2 (new components, e.g. SFT or a verifier): pass if JRA gain >= +0.08 with exact McNemar
  p < 0.10, or ECR gain >= +0.08 with a 95% paired-bootstrap CI excluding 0.
Also reports per-category and seen/unseen-pair breakdowns (diagnostic, not gated).

Usage: python -I scripts/compare_runs.py BASELINE CANDIDATE [--fix-removed]
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from collections import defaultdict
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from noise_floor import mcnemar_p  # noqa: E402

A4_MIN_CASES = 2
GATE2_MIN_DELTA = 0.08
GATE2_MAX_P = 0.10
BOOTSTRAP_RESAMPLES = 10_000
BOOTSTRAP_SEED = 20261201


def load(run: str) -> dict[str, dict]:
    rows = json.loads((ROOT / "runs" / run / "eval_details.json").read_text(encoding="utf-8"))
    return {d["opaque_id"]: d for d in rows}


def _hit(row: dict) -> int:
    return int(row["eval"]["JRA"] == 1)


def _paired(base: dict, cand: dict) -> list[str]:
    if set(base) != set(cand):
        raise ValueError("runs cover different cases; a paired comparison is impossible")
    return sorted(base)


def paired_bootstrap_ci(diffs: list[float]) -> list[float]:
    rng = random.Random(BOOTSTRAP_SEED)
    n = len(diffs)
    means = sorted(sum(diffs[rng.randrange(n)] for _ in range(n)) / n for _ in range(BOOTSTRAP_RESAMPLES))
    return [round(means[int(0.025 * BOOTSTRAP_RESAMPLES)], 4), round(means[int(0.975 * BOOTSTRAP_RESAMPLES) - 1], 4)]


def a4_keep_drop(base: dict, removed: dict) -> dict:
    ids = _paired(base, removed)
    net = sum(_hit(removed[k]) - _hit(base[k]) for k in ids)
    submit_delta = sum(removed[k]["submitted"] - base[k]["submitted"] for k in ids)
    drop = net >= A4_MIN_CASES and submit_delta >= 0
    return {"net_cases": net, "submit_delta": int(submit_delta), "decision": "drop" if drop else "keep"}


def gate2(base: dict, cand: dict) -> dict:
    ids = _paired(base, cand)
    only_base = sum(_hit(base[k]) and not _hit(cand[k]) for k in ids)
    only_cand = sum(_hit(cand[k]) and not _hit(base[k]) for k in ids)
    n = len(ids)
    jra_delta = round((only_cand - only_base) / n, 4)
    p = round(mcnemar_p(only_base, only_cand), 4)
    ecr_diffs = [cand[k]["eval"]["ECR"] - base[k]["eval"]["ECR"] for k in ids]
    ecr_delta = round(sum(ecr_diffs) / n, 4)
    ecr_ci = paired_bootstrap_ci(ecr_diffs)
    pass_jra = jra_delta >= GATE2_MIN_DELTA and p < GATE2_MAX_P
    pass_ecr = ecr_delta >= GATE2_MIN_DELTA and ecr_ci[0] > 0
    return {"n": n, "only_base": only_base, "only_cand": only_cand, "jra_delta": jra_delta, "mcnemar_p": p,
            "ecr_delta": ecr_delta, "ecr_ci95": ecr_ci, "pass_jra": pass_jra, "pass_ecr": pass_ecr,
            "pass": pass_jra or pass_ecr}


def breakdown(base: dict, cand: dict, key: Callable[[dict], str]) -> dict[str, dict]:
    table: dict[str, dict] = defaultdict(lambda: {"n": 0, "base": 0, "cand": 0, "net": 0})
    for k in _paired(base, cand):
        row = table[key(base[k])]
        row["n"] += 1
        row["base"] += _hit(base[k])
        row["cand"] += _hit(cand[k])
        row["net"] = row["cand"] - row["base"]
    return dict(sorted(table.items()))


def unseen_ids() -> set[str]:
    report = json.loads((ROOT / "data" / "sft" / "build_report.json").read_text(encoding="utf-8"))
    return set(report["overlap_dev150"]["unseen_opaque_ids"])


def compare(baseline: str, candidate: str, fix_removed: bool) -> dict:
    base, cand = load(baseline), load(candidate)
    unseen = unseen_ids()
    report = {"baseline": baseline, "candidate": candidate, "gate2": gate2(base, cand),
              "by_category": breakdown(base, cand, lambda r: r["difficulty_free_category"]),
              "by_pair_seen": breakdown(base, cand, lambda r: "unseen" if r["opaque_id"] in unseen else "seen")}
    if fix_removed:
        report["a4"] = a4_keep_drop(base, cand)
    return report


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("baseline")
    parser.add_argument("candidate")
    parser.add_argument("--fix-removed", action="store_true", help="candidate is an ablation: apply A4")
    args = parser.parse_args()
    report = compare(args.baseline, args.candidate, args.fix_removed)
    out = ROOT / "runs" / f"compare_{args.baseline}_vs_{args.candidate}.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
