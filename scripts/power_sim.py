"""Monte Carlo power analysis for paired binary outcomes (JRA per case), amendment A6.

Model: each case is discordant between two configurations with probability d (the
discordance rate measured between real runs). A discordant case favours the new
configuration with probability 0.5 + delta / (2 d), so the expected net gain is delta.

Reports, per (n, d, delta):
  power     P(exact two-sided McNemar p < 0.05)
  pass      P(net gain >= threshold cases), the Gate 2 point rule as written
Run: python -I scripts/power_sim.py [--reps 4000]
"""
from __future__ import annotations

import argparse
import json
import random
from functools import lru_cache
from math import ceil, comb
from pathlib import Path

ALPHA = 0.05
GATE2_JRA_GAIN = 0.04
SIZES = (50, 100, 150, 200, 300, 456, 656, 900, 1200)
DISCORDANCE = (0.06, 0.12, 0.18)
EFFECTS = (0.0, 0.04, 0.10)
OUT = Path(__file__).resolve().parents[1] / "runs" / "power_sim.json"


@lru_cache(maxsize=None)
def mcnemar_p(b: int, c: int) -> float:
    """Exact two-sided McNemar p-value: binomial test of min(b, c) on b + c trials at 0.5."""
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def simulate_cell(n: int, d: float, delta: float, reps: int, rng: random.Random) -> dict:
    if delta > d:
        return {"power": None, "pass": None}
    favour = 0.5 + delta / (2 * d)
    threshold = ceil(GATE2_JRA_GAIN * n - 1e-9)
    significant = passed = 0
    for _ in range(reps):
        discordant = sum(rng.random() < d for _ in range(n))
        c = sum(rng.random() < favour for _ in range(discordant))
        b = discordant - c
        significant += mcnemar_p(b, c) < ALPHA
        passed += (c - b) >= threshold
    return {"power": significant / reps, "pass": passed / reps}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--reps", type=int, default=4000)
    p.add_argument("--seed", type=int, default=0)
    args = p.parse_args()
    rng = random.Random(args.seed)
    rows = [{"n": n, "d": d, "delta": delta, **simulate_cell(n, d, delta, args.reps, rng)}
            for d in DISCORDANCE for delta in EFFECTS for n in SIZES]
    OUT.write_text(json.dumps({"reps": args.reps, "seed": args.seed, "rows": rows}, indent=2),
                   encoding="utf-8")
    for d in DISCORDANCE:
        print(f"\ndiscordance d = {d}")
        print("  n     " + "  ".join(f"delta={x:<4} power/pass" for x in EFFECTS))
        for n in SIZES:
            cells = [r for r in rows if r["n"] == n and r["d"] == d]
            text = "  ".join("       n/a        " if r["power"] is None
                             else f"     {r['power']:.2f} / {r['pass']:.2f}  " for r in cells)
            print(f"  {n:<5} {text}")


if __name__ == "__main__":
    main()
