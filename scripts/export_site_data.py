"""Export recorded runs to compact static JSON for the public site (site/data/).

Every number the site shows comes from these files, which come from runs/ (no hand-typed values).
Long tool outputs are clipped for page weight; the full traces stay in the repo's runs/ folder.

Usage: python -I scripts/export_site_data.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from causaops_api.confidence import ConfidenceScorer  # noqa: E402
from causaops_api.store import RunStore  # noqa: E402

RUNS = ROOT / "runs"
OUT = ROOT / "site" / "data"
FINAL, BEFORE = "T150-F2", "T150-R3"
PROGRESSION = ("R3", "P1", "A7-B1", "A7-nomask", "A7-F2", "T150-R3", "T150-F2")
ABLATIONS = ("A7-nomask", "A7-noforce", "A7-nodedup", "A7-noschema", "A7-F2")
OBS_CLIP, THOUGHT_CLIP = 1400, 700
FEATURED = "97e77e3427b4"


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def clip(text: str | None, limit: int) -> tuple[str, int]:
    text = text or ""
    return (text if len(text) <= limit else text[:limit].rstrip() + " …"), len(text)


def slim_step(step: dict) -> dict:
    obs, obs_len = clip(step.get("observation"), OBS_CLIP)
    thought, _ = clip(step.get("thought"), THOUGHT_CLIP)
    return {"i": step.get("step_id"), "kind": step.get("action_type"), "tool": step.get("action_name"),
            "args": step.get("action_input"), "thought": thought, "obs": obs, "obs_len": obs_len,
            "secs": round((step.get("model_latency") or 0) + (step.get("tool_latency") or 0), 2),
            "error": (step.get("error") or "")[:300] or None}


def summary_of(run: str) -> dict | None:
    s = load(RUNS / run / "eval_summary.json")
    if not s:
        return None
    mem = s.get("memory") or {}
    return {"run": run, "n": s["n_cases"], "jra": s["metrics"]["JRA"], "jra_ci": s["ci95"]["JRA"],
            "ca": s["metrics"]["CA"], "fa": s["metrics"]["FA"], "ecr": s["metrics"]["ECR"],
            "submit": s["submit_rate"], "valid": s["valid_action_rate"], "steps": s["metrics"]["steps"],
            "p50_s": (s.get("latency_s") or {}).get("p50"), "p95_s": (s.get("latency_s") or {}).get("p95"),
            "vram_mb": mem.get("peak_vram_mb"), "by_system": s.get("by_system")}


def export_cases(store: RunStore, before: dict[str, bool]) -> list[dict]:
    index = []
    (OUT / "cases").mkdir(parents=True, exist_ok=True)
    for case in store.list_cases(FINAL):
        oid = case["opaque_id"]
        full = store.get_case(FINAL, oid)
        conf = full.get("confidence") or {}
        row = {"id": oid, "system": case["system"], "category": case["category"], "correct": case["correct"],
               "pred": case.get("prediction"), "truth": {k: (case.get("ground_truth") or {}).get(k)
                                                         for k in ("fault_object", "root_cause")},
               "confidence": conf.get("label"), "risk": conf.get("risk"), "before_correct": before.get(oid)}
        trace = full.get("trace") or {}
        index.append({**row, "steps": len(trace.get("steps", []))})
        detail = {**row, "question": trace.get("question"), "stop": trace.get("stop_reason"),
                  "reasons": conf.get("reasons", []), "steps": [slim_step(s) for s in trace.get("steps", [])]}
        (OUT / "cases" / f"{oid}.json").write_text(json.dumps(detail, ensure_ascii=False), encoding="utf-8")
    return index


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    store = RunStore(RUNS.resolve(), ConfidenceScorer(ROOT / "external" / "Cloud-OpsBench"))
    before = {d["opaque_id"]: d["eval"].get("JRA") == 1.0 for d in (load(RUNS / BEFORE / "eval_details.json") or [])}
    index = export_cases(store, before)
    site = {
        "featured": FEATURED,
        "progression": [s for s in (summary_of(r) for r in PROGRESSION) if s],
        "ablations": {r: load(RUNS / f"compare_A7-B1_vs_{r}.json") for r in ABLATIONS},
        "final_paired": load(RUNS / f"compare_{BEFORE}_vs_{FINAL}.json"),
        "abstention": (load(RUNS / "abstention_offline.json") or {}).get(FINAL),
        "abstention_dev": (load(RUNS / "abstention_offline.json") or {}).get("A7-F2"),
        "cases": index,
    }
    (OUT / "site.json").write_text(json.dumps(site, ensure_ascii=False), encoding="utf-8")
    size = sum(p.stat().st_size for p in OUT.rglob("*.json"))
    print(f"exported {len(index)} cases, {size / 1e6:.2f} MB -> {OUT}")


if __name__ == "__main__":
    main()
