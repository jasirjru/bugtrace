"""Apply the pre-registered gate (protocol §6) to scored runs; paired McNemar tests.

Usage: python -I scripts/gate.py
"""
from __future__ import annotations

import json
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "runs"
CONSTRAINED_CANDIDATES = ("R1", "R3", "R4")
FLOOR_JRA = 0.04
PROCEED = {"valid_action_rate": 0.75, "submit_rate": 0.70, "JRA": 0.15,
           "peak_vram_mb": 7.5 * 1024, "p95_latency_s": 600}
PIVOT_MIN_VALID = 0.50
R5_EXPECTED_RANGE = (0.05, 0.35)
PAIRS = (("R1", "R2"), ("R1", "R3"), ("R1", "R4"), ("R3", "R4"))


def load(run_id: str) -> tuple[dict, list[dict]] | None:
    summary = RUNS / run_id / "eval_summary.json"
    if not summary.is_file():
        return None
    details = json.loads((RUNS / run_id / "eval_details.json").read_text(encoding="utf-8"))
    return json.loads(summary.read_text(encoding="utf-8")), details


def mcnemar_exact(a: list[float], b: list[float]) -> dict:
    """Two-sided exact McNemar test on paired binary outcomes."""
    only_a = sum(1 for x, y in zip(a, b) if x and not y)
    only_b = sum(1 for x, y in zip(a, b) if y and not x)
    n = only_a + only_b
    if n == 0:
        return {"only_a": 0, "only_b": 0, "p": 1.0}
    k = min(only_a, only_b)
    p = min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n)
    return {"only_a": only_a, "only_b": only_b, "p": round(p, 4)}


def checks(summary: dict) -> dict[str, bool]:
    mem = summary.get("memory") or {}
    return {
        "valid_action_rate": summary["valid_action_rate"] >= PROCEED["valid_action_rate"],
        "submit_rate": summary["submit_rate"] >= PROCEED["submit_rate"],
        "JRA": summary["metrics"]["JRA"] >= PROCEED["JRA"],
        "JRA_ci_above_floor": summary["ci95"]["JRA"][0] > FLOOR_JRA,
        "peak_vram": mem.get("peak_vram_mb", 1e9) <= PROCEED["peak_vram_mb"],
        "p95_latency": summary.get("latency_s", {}).get("p95", 1e9) <= PROCEED["p95_latency_s"],
    }


def main() -> None:
    loaded = {r: load(r) for r in ("R1", "R2", "R3", "R4", "R5")}
    available = {r: v for r, v in loaded.items() if v}
    candidates = [r for r in CONSTRAINED_CANDIDATES if r in available]
    report: dict = {"runs": {r: {"JRA": s["metrics"]["JRA"], "ci95_JRA": s["ci95"]["JRA"],
                                  "valid_action_rate": s["valid_action_rate"], "submit_rate": s["submit_rate"],
                                  "ECR": s["metrics"]["ECR"], "RAR": s["metrics"]["RAR"],
                                  "memory": s.get("memory"), "latency_s": s.get("latency_s")}
                             for r, (s, _) in available.items()}}
    pairs = {}
    for a, b in PAIRS:
        if a in available and b in available:
            ja = [d["eval"].get("JRA", 0.0) for d in available[a][1]]
            jb = [d["eval"].get("JRA", 0.0) for d in available[b][1]]
            pairs[f"{a}_vs_{b}"] = mcnemar_exact(ja, jb)
    report["mcnemar_JRA"] = pairs
    if candidates:
        best = max(candidates, key=lambda r: available[r][0]["metrics"]["JRA"])
        result = checks(available[best][0])
        any_valid = any(available[r][0]["valid_action_rate"] >= PIVOT_MIN_VALID for r in candidates)
        if all(result.values()):
            verdict = "PROCEED"
        elif any_valid:
            verdict = "PIVOT"
        else:
            verdict = "STOP"
        report.update({"best_constrained": best, "checks": result, "verdict": verdict,
                       "candidates_scored": candidates})
    for anchor in ("R5", "R5C"):  # R5C added by amendment A3
        result_anchor = available.get(anchor) or load(anchor)
        if result_anchor:
            jra = result_anchor[0]["metrics"]["JRA"]
            report[f"harness_sanity_{anchor}"] = {
                "JRA": jra, "ci95": result_anchor[0]["ci95"]["JRA"], "expected_range": R5_EXPECTED_RANGE,
                "ok": R5_EXPECTED_RANGE[0] <= jra <= R5_EXPECTED_RANGE[1]}
    if "verdict" in report:
        confirmed = report.get("harness_sanity_R5C", {}).get("ok") or report.get("harness_sanity_R5", {}).get("ok")
        report["verdict_status"] = "confirmed" if confirmed else "unconfirmed (harness sanity check not passed)"
    (RUNS / "gate_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
