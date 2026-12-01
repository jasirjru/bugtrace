"""Replay the Phase 2 verifier over recorded traces and score each rule as a wrong-answer filter.

Read-only on the run directory. Labels come only from the evaluator's output
(`eval_details.json`, written by scripts/evaluate_run.py); the verifier never sees them.

Usage: python -I scripts/verifier_offline.py <run_dir> [<run_dir> ...] [--out DIR]
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from causaops_spike import verifier  # noqa: E402

BENCH = ROOT / "external" / "Cloud-OpsBench"
DEFAULT_OUT = ROOT / "runs" / "verifier_offline"
FLAGS = ("port_invalid_failed_probe", "port_noncounting_failed_probe", "probe_on_rank1_object",
         "name_confusion", "out_of_taxonomy", "out_of_split", "target_mismatch", "unsupported_claim")
# The four flags that each target one hand-coded failure mode (B2, B6, B5, contract target kind).
CORE_FLAGS = ("probe_on_rank1_object", "name_confusion", "out_of_split", "target_mismatch")


def load_trace(run_dir: Path, system: str, opaque: str) -> dict | None:
    path = run_dir / "traces" / system / opaque / f"{opaque}.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def verify_run(run_dir: Path) -> list[dict]:
    """One row per case: verifier flags (label-free) joined to the evaluator's verdict."""
    details = json.loads((run_dir / "eval_details.json").read_text(encoding="utf-8"))
    taxonomies: dict[str, verifier.Taxonomy] = {}
    rows = []
    for case in details:
        system = case["source"].split("/")[0]
        tax = taxonomies.setdefault(system, verifier.load_taxonomy(BENCH, system))
        trace = load_trace(run_dir, system, case["opaque_id"])
        report = verifier.verify_trace(trace or {}, tax, tax.code_defect_causes())
        rows.append({
            "opaque_id": case["opaque_id"],
            "category": case["difficulty_free_category"],
            "submitted": bool(case.get("submitted")),
            "correct": case["eval"]["JRA"] == 1.0,
            "object_right": case["eval"].get("CA") == 1.0,
            "fault_type_right": case["eval"].get("FA") == 1.0,
            "report": report.as_dict(),
        })
    return rows


def _score(hit: list[dict], n_wrong: int, cat_wrong_rate: dict[str, float]) -> dict:
    wrong = [r for r in hit if not r["correct"]]
    per_cat: dict[str, Counter] = defaultdict(Counter)
    for r in hit:
        per_cat[r["category"]]["right" if r["correct"] else "wrong"] += 1
    return {
        "flagged": len(hit), "wrong": len(wrong), "right": len(hit) - len(wrong),
        "precision_wrong": round(len(wrong) / len(hit), 3) if hit else None,
        "recall_wrong": round(len(wrong) / n_wrong, 3) if n_wrong else None,
        # Wrong cases expected among the flagged ones from their categories' base rates alone.
        "category_expected_wrong": round(sum(cat_wrong_rate[r["category"]] for r in hit), 1),
        # Headroom: flagged-wrong cases that already had the object, or the fault type, right.
        "wrong_with_object_right": sum(r["object_right"] for r in wrong),
        "wrong_with_fault_type_right": sum(r["fault_type_right"] for r in wrong),
        "by_category": {c: dict(v) for c, v in sorted(per_cat.items())},
    }


def rule_table(rows: list[dict]) -> dict:
    """Per flag: flagged cases, wrong/right among them, precision as a wrong-answer filter."""
    n_wrong = sum(not r["correct"] for r in rows)
    cats = Counter(r["category"] for r in rows)
    cat_wrong = Counter(r["category"] for r in rows if not r["correct"])
    cat_wrong_rate = {c: cat_wrong[c] / n for c, n in cats.items()}
    table = {"_base": {"cases": len(rows), "wrong": n_wrong,
                       "wrong_rate": round(n_wrong / len(rows), 3) if rows else None}}
    for flag in FLAGS:
        table[flag] = _score([r for r in rows if r["report"]["flags"][flag]], n_wrong, cat_wrong_rate)
    union = [r for r in rows if any(r["report"]["flags"][f] for f in CORE_FLAGS)]
    table["_union_core"] = _score(union, n_wrong, cat_wrong_rate)
    kept = len(rows) - len(union)
    kept_wrong = n_wrong - table["_union_core"]["wrong"]
    table["_union_core"]["abstain_coverage"] = round(kept / len(rows), 3) if rows else None
    table["_union_core"]["abstain_error_on_answered"] = round(kept_wrong / kept, 3) if kept else None
    return table


def claim_breakdown(rows: list[dict]) -> dict:
    kinds = Counter()
    texts = Counter()
    for r in rows:
        for c in r["report"]["unsupported"]:
            kinds[c["kind"]] += 1
            texts[f'{c["kind"]}:{c["text"]}'] += 1
    return {"by_kind": dict(kinds), "top": texts.most_common(25)}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("run_dirs", nargs="+", type=Path)
    p.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for run_dir in args.run_dirs:
        rows = verify_run(run_dir)
        result = {"run": run_dir.name, "rules": rule_table(rows), "claims": claim_breakdown(rows),
                  "cases": rows}
        out = args.out / f"{run_dir.name}.json"
        out.write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"{run_dir.name}: wrote {out}")
        print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk != "by_category"}
                          for k, v in result["rules"].items()}, indent=1))


if __name__ == "__main__":
    main()
