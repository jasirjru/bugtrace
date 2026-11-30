"""Build the golden-trajectory SFT set for train_pool_a7 (never dev50/dev150/test150) and report overlap.

Writes data/sft/train_pool_golden.jsonl and data/sft/build_report.json.
The overlap section counts test150 cases whose exact (fault_object, root_cause) pair also occurs
in train_pool: not a leak of the case itself, but a near-duplicate that can inflate test scores.
Run: python -I scripts/build_sft_data.py
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from causaops_spike import runner, sft_data  # noqa: E402

BENCH = ROOT / "external" / "Cloud-OpsBench"
SPLITS = ROOT / "data" / "splits"
OUT_DIR = ROOT / "data" / "sft"


def load(name: str) -> list[dict]:
    return json.loads((SPLITS / f"{name}.json").read_text(encoding="utf-8"))


def label_pair(rec: dict) -> tuple[str, str]:
    result = json.loads((BENCH / "benchmark" / rec["source"] / "metadata.json").read_text(encoding="utf-8"))["result"]
    return result["fault_object"], result["root_cause"]


def overlap_report(train: list[dict], test: list[dict]) -> dict:
    train_pairs = Counter(label_pair(r) for r in train)
    seen = [r for r in test if label_pair(r) in train_pairs]
    unseen = [r["opaque_id"] for r in test if label_pair(r) not in train_pairs]
    return {"test_cases": len(test), "pair_seen_in_train": len(seen), "pair_unseen": len(unseen),
            "unseen_opaque_ids": unseen}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ref = runner.import_reference_agent(BENCH)
    held_out = sft_data.load_held_out(SPLITS)
    train = load("train_pool_a7")  # amendment A7: dev150 cases removed
    alternatives = sft_data.taxonomy_alternatives(BENCH, train)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    n_examples, failed, prompt_chars, paths = 0, 0, [], 0
    with (OUT_DIR / "train_pool_golden.jsonl").open("w", encoding="utf-8") as fh:
        for rec in train:
            examples, report = sft_data.build_case_examples(ref, BENCH, rec, held_out, alternatives)
            for ex in examples:
                fh.write(json.dumps(ex, ensure_ascii=False) + "\n")
                prompt_chars.append(len(ex["messages"][0]["content"]) + len(ex["messages"][1]["content"]))
            n_examples += len(examples)
            failed += report["failed_calls"]
            paths += len(report["golden_steps"])
    prompt_chars.sort()
    summary = {"train_cases": len(train), "trajectories": paths, "examples": n_examples,
               "failed_tool_calls": failed,
               "chars_p50_p95_max": [prompt_chars[len(prompt_chars) // 2],
                                     prompt_chars[int(len(prompt_chars) * 0.95)], prompt_chars[-1]],
               "overlap_test150": overlap_report(train, load("test150")),
               "overlap_dev150": overlap_report(train, load("dev150"))}
    (OUT_DIR / "build_report.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    shown = {k: v for k, v in summary.items() if not k.startswith("overlap")}
    print(json.dumps(shown, indent=2), file=sys.stderr)
    for split in ("overlap_test150", "overlap_dev150"):
        o = summary[split]
        print(f"{split}: {o['pair_seen_in_train']}/{o['test_cases']} share an exact (object, root cause) pair "
              f"with a training case; {o['pair_unseen']} unseen", file=sys.stderr)


if __name__ == "__main__":
    main()
