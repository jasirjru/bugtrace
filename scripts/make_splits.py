"""Freeze seeded, stratified splits for the de-risking spike.

Reads data/audit.json (from audit_cloudopsbench.py) and writes data/splits/*.json.
Code-defect cases are excluded (see docs/02_eval_protocol.md, Cloud-OpsBench issue #16).
Usage: python -I scripts/make_splits.py <audit_json> <out_dir>
"""
from __future__ import annotations

import hashlib
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

SEED = 20261126
DEV_SIZE = 50
TEST_SIZE = 150
MIN_PER_STRATUM = 2
EXCLUDED_CATEGORIES = {"codedefect"}


def opaque_id(case: dict) -> str:
    key = f'{case["system"]}/{case["category"]}/{case["case_id"]}'
    return hashlib.sha256(f"{SEED}:{key}".encode()).hexdigest()[:12]


def allocate(strata_sizes: dict[str, int], total: int) -> dict[str, int]:
    """Proportional allocation with a floor, largest-remainder rounding."""
    population = sum(strata_sizes.values())
    raw = {k: total * n / population for k, n in strata_sizes.items()}
    alloc = {k: max(MIN_PER_STRATUM, int(v)) for k, v in raw.items()}
    remainders = sorted(strata_sizes, key=lambda k: raw[k] - int(raw[k]), reverse=True)
    i = 0
    while sum(alloc.values()) < total:
        alloc[remainders[i % len(remainders)]] += 1
        i += 1
    while sum(alloc.values()) > total:
        largest = max(alloc, key=lambda k: alloc[k])
        alloc[largest] -= 1
    return alloc


def stratified_take(pool: list[dict], size: int, rng: random.Random) -> list[dict]:
    strata = defaultdict(list)
    for case in pool:
        strata[f'{case["system"]}/{case["category"]}'].append(case)
    alloc = allocate({k: len(v) for k, v in strata.items()}, size)
    chosen = []
    for key in sorted(strata):
        members = sorted(strata[key], key=lambda c: int(c["case_id"]))
        chosen.extend(rng.sample(members, alloc[key]))
    return chosen


def public_record(case: dict) -> dict:
    return {
        "opaque_id": opaque_id(case),
        "system": case["system"],
        "source": f'{case["system"]}/{case["category"]}/{case["case_id"]}',
    }


def majority_baseline(train: list[dict], dev: list[dict]) -> dict:
    """Predict each system's most common (fault_object, root_cause) from the train pool."""
    top = {}
    for system in {c["system"] for c in train}:
        pairs = Counter((c["fault_object"], c["root_cause"]) for c in train if c["system"] == system)
        top[system] = pairs.most_common(1)[0][0]
    hits = [(c["fault_object"], c["root_cause"]) == top[c["system"]] for c in dev]
    return {"prediction_by_system": {k: list(v) for k, v in top.items()},
            "dev_JRA": sum(hits) / len(hits)}


def main() -> None:
    audit, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    cases = json.loads(audit.read_text(encoding="utf-8"))["cases"]
    eligible = [c for c in cases if c["category"] not in EXCLUDED_CATEGORIES]
    rng = random.Random(SEED)
    dev = stratified_take(eligible, DEV_SIZE, rng)
    dev_keys = {opaque_id(c) for c in dev}
    rest = [c for c in eligible if opaque_id(c) not in dev_keys]
    test = stratified_take(rest, TEST_SIZE, rng)
    test_keys = {opaque_id(c) for c in test}
    train = [c for c in rest if opaque_id(c) not in test_keys]

    out_dir.mkdir(parents=True, exist_ok=True)
    for name, split in (("dev50", dev), ("test150", test), ("train_pool", train)):
        (out_dir / f"{name}.json").write_text(
            json.dumps([public_record(c) for c in split], indent=2), encoding="utf-8")
    summary = {
        "seed": SEED,
        "eligible": len(eligible),
        "sizes": {"dev50": len(dev), "test150": len(test), "train_pool": len(train)},
        "dev_strata": dict(Counter(f'{c["system"]}/{c["category"]}' for c in dev)),
        "dev_difficulty": dict(Counter(c["difficulty"] for c in dev)),
        "majority_baseline": majority_baseline(train, dev),
    }
    (out_dir / "split_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
