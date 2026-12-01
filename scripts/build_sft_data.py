"""Build the golden-trajectory SFT set for train_pool_a7 (never dev50/dev150/test150) and report overlap.

Writes data/sft/train_pool_golden.jsonl and data/sft/build_report.json.
With --max-tokens N (needs llama-server on :8080 for its tokenizer), over-budget prompts are compacted
as at inference so prompt + target fit N tokens; output gets an _<N> suffix.
The overlap section counts test150 cases whose exact (fault_object, root_cause) pair also occurs
in train_pool: not a leak of the case itself, but a near-duplicate that can inflate test scores.
Run: python -I scripts/build_sft_data.py
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from causaops_spike import phase1, runner, sft_data  # noqa: E402

BENCH = ROOT / "external" / "Cloud-OpsBench"
SPLITS = ROOT / "data" / "splits"
OUT_DIR = ROOT / "data" / "sft"
TOKENIZE_URL = "http://127.0.0.1:8080/tokenize"
TARGET_RESERVE = 512  # tokens left for the assistant target (a Submit is the longest, ~300)


def count_tokens(text: str) -> int:
    request = urllib.request.Request(TOKENIZE_URL, data=json.dumps({"content": text}).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=60) as resp:
        return len(json.loads(resp.read().decode("utf-8"))["tokens"])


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
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-tokens", type=int, default=None)
    parser.add_argument("--no-mask", action="store_true",
                        help="render histories without observation masking (A4 keep/drop dropped masking)")
    args = parser.parse_args()
    max_tokens = args.max_tokens
    keep_full = None if args.no_mask else phase1.KEEP_FULL_OBSERVATIONS
    counter = count_tokens if max_tokens else None
    budget = max_tokens - TARGET_RESERVE if max_tokens else None
    suffix = (f"_{max_tokens}" if max_tokens else "") + ("_nomask" if args.no_mask else "")
    ref = runner.import_reference_agent(BENCH)
    held_out = sft_data.load_held_out(SPLITS)
    train = load("train_pool_a7")  # amendment A7: dev150 cases removed
    alternatives = sft_data.taxonomy_alternatives(BENCH, train)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    n_examples, failed, prompt_chars, paths, lengths = 0, 0, [], 0, []
    with (OUT_DIR / f"train_pool_golden{suffix}.jsonl").open("w", encoding="utf-8") as fh:
        for rec in train:
            examples, report = sft_data.build_case_examples(ref, BENCH, rec, held_out, alternatives,
                                                              counter, budget, keep_full)
            for ex in examples:
                fh.write(json.dumps(ex, ensure_ascii=False) + "\n")
                prompt_chars.append(len(ex["messages"][0]["content"]) + len(ex["messages"][1]["content"]))
                if counter:
                    lengths.append(counter(ex["messages"][0]["content"]) + counter(ex["messages"][1]["content"]))
            n_examples += len(examples)
            failed += report["failed_calls"]
            paths += len(report["golden_steps"])
    prompt_chars.sort()
    summary = {"train_cases": len(train), "trajectories": paths, "examples": n_examples,
               "failed_tool_calls": failed,
               "chars_p50_p95_max": [prompt_chars[len(prompt_chars) // 2],
                                     prompt_chars[int(len(prompt_chars) * 0.95)], prompt_chars[-1]],
               "max_tokens": max_tokens,
               "tokens_p50_p95_max": ([sorted(lengths)[len(lengths) // 2], sorted(lengths)[int(len(lengths) * 0.95)],
                                       max(lengths)] if lengths else None),
               "over_max_tokens": sum(n > max_tokens for n in lengths) if lengths else None,
               "overlap_test150": overlap_report(train, load("test150")),
               "overlap_dev150": overlap_report(train, load("dev150"))}
    (OUT_DIR / f"build_report{suffix}.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    shown = {k: v for k, v in summary.items() if not k.startswith("overlap")}
    print(json.dumps(shown, indent=2), file=sys.stderr)
    for split in ("overlap_test150", "overlap_dev150"):
        o = summary[split]
        print(f"{split}: {o['pair_seen_in_train']}/{o['test_cases']} share an exact (object, root cause) pair "
              f"with a training case; {o['pair_unseen']} unseen", file=sys.stderr)


if __name__ == "__main__":
    main()
