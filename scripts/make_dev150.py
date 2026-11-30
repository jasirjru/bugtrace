"""Amendment A7: grow dev50 to dev150 with 100 cases from train_pool; the rest becomes train_pool_a7.

Uses the same stratified allocation as make_splits.py (system/category), seed 20261201.
dev50.json, test150.json and train_pool.json are left unchanged (dev50 is hash-locked).
Run: python -I scripts/make_dev150.py
"""
from __future__ import annotations

import json
import random
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import make_splits  # noqa: E402  (reuse allocate / stratified_take / opaque_id)

SEED = 20261201
EXTRA_DEV = 100
SPLITS = ROOT / "data" / "splits"


def main() -> None:
    cases = json.loads((ROOT / "data" / "audit.json").read_text(encoding="utf-8"))["cases"]
    by_id = {make_splits.opaque_id(c): c for c in cases}
    train_ids = [r["opaque_id"] for r in json.loads((SPLITS / "train_pool.json").read_text(encoding="utf-8"))]
    pool = [by_id[i] for i in train_ids]
    extra = make_splits.stratified_take(pool, EXTRA_DEV, random.Random(SEED))
    extra_ids = {make_splits.opaque_id(c) for c in extra}
    dev50 = json.loads((SPLITS / "dev50.json").read_text(encoding="utf-8"))
    dev150 = dev50 + [make_splits.public_record(c) for c in extra]
    train_a7 = [make_splits.public_record(c) for c in pool if make_splits.opaque_id(c) not in extra_ids]
    test_ids = {r["opaque_id"] for r in json.loads((SPLITS / "test150.json").read_text(encoding="utf-8"))}
    dev_ids = {r["opaque_id"] for r in dev150}
    assert len(dev_ids) == 150 and not dev_ids & test_ids
    assert not {r["opaque_id"] for r in train_a7} & (dev_ids | test_ids)
    (SPLITS / "dev150.json").write_text(json.dumps(dev150, indent=2), encoding="utf-8")
    (SPLITS / "train_pool_a7.json").write_text(json.dumps(train_a7, indent=2), encoding="utf-8")
    strata = Counter(f'{c["system"]}/{c["category"]}' for c in extra)
    print(json.dumps({"seed": SEED, "dev150": len(dev150), "train_pool_a7": len(train_a7),
                      "added_strata": dict(sorted(strata.items()))}, indent=2))


if __name__ == "__main__":
    main()
