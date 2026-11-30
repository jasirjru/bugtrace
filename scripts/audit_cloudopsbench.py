"""Raw-data audit of a Cloud-OpsBench checkout.

Reads the case files directly (not the paper) and writes a JSON summary.
Usage: python -I scripts/audit_cloudopsbench.py <bench_root> <out_json>
"""
from __future__ import annotations

import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

CHARS_PER_TOKEN = 3.5  # rough estimate for English/YAML/log text


def pct(values: list[float], q: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    idx = min(len(ordered) - 1, int(round(q * (len(ordered) - 1))))
    return ordered[idx]


def describe(values: list[float]) -> dict:
    if not values:
        return {}
    return {
        "n": len(values),
        "min": min(values),
        "median": statistics.median(values),
        "p90": pct(values, 0.9),
        "max": max(values),
    }


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def audit_case(case_dir: Path, bench: Path) -> dict:
    system, category, case_id = case_dir.parts[-3:]
    meta = load_json(case_dir / "metadata.json")
    cache = load_json(case_dir / "tool_cache.json")
    obs_sizes = [len(v) for k, v in cache.items() if k != "collection_timestamp" and isinstance(v, str)]
    gold_lens, gold_tokens = [], []
    for path in sorted((bench / "golden-trajectory" / system / category / case_id).glob("path*.json")):
        gold = load_json(path)
        gold_lens.append(gold["statistics"]["valid_tool_call_count"])
        gold_tokens.append(sum(len(s.get("output") or "") for s in gold["diagnostic_trace"]) / CHARS_PER_TOKEN)
    result = meta["result"]
    return {
        "system": system,
        "category": category,
        "case_id": case_id,
        "query": meta.get("query"),
        "difficulty": meta.get("difficulty"),
        "root_cause": result["root_cause"],
        "fault_object": result["fault_object"],
        "object_kind": result["fault_object"].split("/")[0],
        "has_metrics": (case_dir / "raw_data" / "metrics.csv").is_file(),
        "has_code_dir": (case_dir / "code").is_dir() and any((case_dir / "code").iterdir()),
        "cache_entries": len(obs_sizes),
        "obs_chars_median": statistics.median(obs_sizes) if obs_sizes else 0,
        "obs_chars_max": max(obs_sizes) if obs_sizes else 0,
        "gold_steps": gold_lens,
        "gold_obs_tokens": gold_tokens,
    }


def summarise(cases: list[dict]) -> dict:
    by_sys_cat = Counter((c["system"], c["category"]) for c in cases)
    rc_counts = Counter(c["root_cause"] for c in cases)
    metrics_by = defaultdict(lambda: [0, 0])
    for c in cases:
        key = f'{c["system"]}/{c["category"]}'
        metrics_by[key][0] += c["has_metrics"]
        metrics_by[key][1] += 1
    gold_steps = [s for c in cases for s in c["gold_steps"]]
    gold_tokens = [t for c in cases for t in c["gold_obs_tokens"]]
    gold_by_cat = {
        cat: describe([s for c in cases if c["category"] == cat for s in c["gold_steps"]])
        for cat in sorted({c["category"] for c in cases})
    }
    query_by_cat = defaultdict(Counter)
    for c in cases:
        query_by_cat[c["category"]][c["query"]] += 1
    return {
        "n_cases": len(cases),
        "cases_by_system_category": {f"{s}/{k}": n for (s, k), n in sorted(by_sys_cat.items())},
        "n_root_cause_types": len(rc_counts),
        "root_cause_counts": dict(rc_counts.most_common()),
        "root_cause_count_stats": describe(list(rc_counts.values())),
        "object_kind_counts": dict(Counter(c["object_kind"] for c in cases)),
        "n_distinct_fault_objects": len({c["fault_object"] for c in cases}),
        "difficulty_counts": dict(Counter(c["difficulty"] for c in cases)),
        "metrics_csv_coverage": {k: f"{v[0]}/{v[1]}" for k, v in sorted(metrics_by.items())},
        "metrics_csv_total_pct": round(100 * sum(c["has_metrics"] for c in cases) / len(cases), 1),
        "golden_steps_overall": describe(gold_steps),
        "golden_steps_by_category": gold_by_cat,
        "golden_path_obs_tokens": describe(gold_tokens),
        "tool_cache_entries_per_case": describe([c["cache_entries"] for c in cases]),
        "single_observation_tokens_max": describe([c["obs_chars_max"] / CHARS_PER_TOKEN for c in cases]),
        "query_by_category": {k: dict(v) for k, v in query_by_cat.items()},
    }


def main() -> None:
    bench, out = Path(sys.argv[1]), Path(sys.argv[2])
    case_dirs = sorted(p.parent for p in (bench / "benchmark").glob("*/*/*/metadata.json"))
    cases = [audit_case(d, bench) for d in case_dirs]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"summary": summarise(cases), "cases": cases}, indent=2), encoding="utf-8")
    print(json.dumps(summarise(cases), indent=2))


if __name__ == "__main__":
    main()
