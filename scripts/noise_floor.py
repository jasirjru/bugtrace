"""A6 audit: noise-floor summary from repeated P1 runs (greedy repeat + seeded samples).
Run: python -I scripts/noise_floor.py
"""
from __future__ import annotations

import itertools
import json
from collections import Counter
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GREEDY = ("P1", "P1-t0")
SAMPLED = ("P1-s1", "P1-s2", "P1-s3")
ABLATIONS = ("P1-noschema", "P1-nomask", "P1-noforce", "P1-nodedup")
OUT = ROOT / "runs" / "noise_floor.json"


def jra(run: str) -> dict[str, int]:
    details = json.loads((ROOT / "runs" / run / "eval_details.json").read_text(encoding="utf-8"))
    return {d["opaque_id"]: int(d["eval"]["JRA"] == 1) for d in details}


def mcnemar_p(b: int, c: int) -> float:
    n = b + c
    return 1.0 if n == 0 else min(1.0, 2 * sum(comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n)


def pair(a: dict, b: dict) -> dict:
    only_a = sum(a[k] and not b[k] for k in a)
    only_b = sum(b[k] and not a[k] for k in a)
    return {"only_first": only_a, "only_second": only_b, "discordant": only_a + only_b,
            "net": only_b - only_a, "p": round(mcnemar_p(only_a, only_b), 3)}


def main() -> None:
    runs = {r: jra(r) for r in GREEDY + SAMPLED + ABLATIONS}
    report = {"jra": {r: sum(v.values()) / len(v) for r, v in runs.items()},
              "pairs": {f"{a} vs {b}": pair(runs[a], runs[b])
                        for a, b in itertools.combinations(GREEDY + SAMPLED, 2)}}
    stability = Counter(sum(runs[r][k] for r in SAMPLED) for k in runs["P1"])
    report["sampled_stability"] = {f"correct in {i}/3": stability.get(i, 0) for i in range(4)}
    report["ablations_vs_P1"] = {r: pair(runs["P1"], runs[r]) for r in ABLATIONS}
    report["ablations_vs_P1-t0"] = {r: pair(runs["P1-t0"], runs[r]) for r in ABLATIONS}
    OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("JRA:", {r: round(v, 2) for r, v in report["jra"].items()})
    print("\nrepeat pairs (same configuration):")
    for k, v in report["pairs"].items():
        print(f"  {k:18s} discordant {v['discordant']:2d}  net {v['net']:+d}  p={v['p']}")
    print("\nper-case stability over 3 seeded runs:", report["sampled_stability"])
    print("\nablations: net change vs P1 / vs greedy repeat P1-t0")
    for r in ABLATIONS:
        a, b = report["ablations_vs_P1"][r], report["ablations_vs_P1-t0"][r]
        print(f"  {r:12s} vs P1: net {a['net']:+d} (disc {a['discordant']})   vs P1-t0: net {b['net']:+d} (disc {b['discordant']})")


if __name__ == "__main__":
    main()
