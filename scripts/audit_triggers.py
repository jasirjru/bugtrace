"""Amendment A6 audit: how often did masking and the duplicate-call guard actually fire?

Reads raw per-step traces (not eval summaries) for P1, P1-nomask and P1-nodedup on dev50.
Run: python -I scripts/audit_triggers.py
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "runs"
MASK_MARK = "older output hidden"
DUP_MARK = "Duplicate call"
CONTEXT_SIZE = 16384
FORCE_FRACTION = 0.85
OUT = RUNS / "audit_triggers.json"


def load_traces(run_id: str) -> dict[str, list[dict]]:
    traces = {}
    for path in (RUNS / run_id / "traces").glob("*/*/*.json"):
        if path.name == "case_stats.json":
            continue
        traces[path.stem] = json.loads(path.read_text(encoding="utf-8"))["steps"]
    return traces


def load_jra(run_id: str) -> dict[str, float]:
    details = json.loads((RUNS / run_id / "eval_details.json").read_text(encoding="utf-8"))
    return {d["opaque_id"]: d["eval"]["JRA"] for d in details}


def tokens(step: dict) -> int:
    try:
        return int(step.get("input_tokens") or 0)
    except ValueError:
        return 0


def call_key(step: dict) -> str:
    return f"{step.get('action_name')}:{step.get('action_input')}"


def repeated_calls(steps: list[dict]) -> int:
    seen, repeats = set(), 0
    for s in steps:
        if s.get("action_type") != "tool":
            continue
        key = call_key(s)
        repeats += key in seen
        seen.add(key)
    return repeats


def first_divergence(a: list[dict], b: list[dict]) -> int | None:
    for i, (x, y) in enumerate(zip(a, b), 1):
        if call_key(x) != call_key(y):
            return i
    return None if len(a) == len(b) else min(len(a), len(b)) + 1


def mask_report(p1: dict, nomask: dict, jra_p1: dict, jra_nm: dict) -> dict:
    cases = []
    for cid, steps in p1.items():
        masked_steps = sum(MASK_MARK in (s.get("prompt") or "") for s in steps)
        nm = nomask.get(cid, [])
        cases.append({"case": cid, "masked_steps": masked_steps, "steps": len(steps),
                      "peak_tokens_p1": max(map(tokens, steps), default=0),
                      "peak_tokens_nomask": max(map(tokens, nm), default=0),
                      "nomask_over_force_budget": any(tokens(s) > FORCE_FRACTION * CONTEXT_SIZE for s in nm),
                      "diverged_at_step": first_divergence(steps, nm),
                      "jra_p1": jra_p1.get(cid), "jra_nomask": jra_nm.get(cid)})
    fired = [c for c in cases if c["masked_steps"]]
    return {"cases_where_masking_fired": len(fired), "masked_steps_total": sum(c["masked_steps"] for c in cases),
            "nomask_cases_over_force_budget": sum(c["nomask_over_force_budget"] for c in cases),
            "outcome_changed": [c for c in cases if c["jra_p1"] != c["jra_nomask"]],
            "cases": cases}


def dedup_report(p1: dict, nodedup: dict, jra_p1: dict, jra_nd: dict) -> dict:
    cases = []
    for cid, steps in p1.items():
        dup_obs = sum(DUP_MARK in (s.get("observation") or "") for s in steps)
        nd = nodedup.get(cid, [])
        cases.append({"case": cid, "guard_fired": dup_obs, "repeats_without_guard": repeated_calls(nd),
                      "steps_p1": len(steps), "steps_nodedup": len(nd),
                      "diverged_at_step": first_divergence(steps, nd),
                      "jra_p1": jra_p1.get(cid), "jra_nodedup": jra_nd.get(cid)})
    fired = [c for c in cases if c["guard_fired"]]
    return {"cases_where_guard_fired": len(fired), "guard_fired_total": sum(c["guard_fired"] for c in cases),
            "fired_cases_correct_p1": sum(c["jra_p1"] == 1 for c in fired),
            "identical_trajectories": sum(c["diverged_at_step"] is None for c in cases),
            "cases": cases}


def main() -> None:
    p1, nomask, nodedup = load_traces("P1"), load_traces("P1-nomask"), load_traces("P1-nodedup")
    jra = {r: load_jra(r) for r in ("P1", "P1-nomask", "P1-nodedup")}
    report = {"mask": mask_report(p1, nomask, jra["P1"], jra["P1-nomask"]),
              "dedup": dedup_report(p1, nodedup, jra["P1"], jra["P1-nodedup"])}
    OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    m, d = report["mask"], report["dedup"]
    print(f"MASK: fired in {m['cases_where_masking_fired']}/50 cases, {m['masked_steps_total']} masked prompts; "
          f"without masking {m['nomask_cases_over_force_budget']} cases crossed the 85% budget; "
          f"outcome changed in {len(m['outcome_changed'])} cases")
    for c in m["outcome_changed"]:
        print(f"  {c['case']} P1={c['jra_p1']} nomask={c['jra_nomask']} masked_steps={c['masked_steps']} "
              f"peak tokens {c['peak_tokens_p1']}->{c['peak_tokens_nomask']} diverged@{c['diverged_at_step']}")
    print(f"DEDUP: fired in {d['cases_where_guard_fired']}/50 cases ({d['guard_fired_total']} times), "
          f"{d['fired_cases_correct_p1']} of those correct in P1; identical trajectories {d['identical_trajectories']}/50")
    for c in d["cases"]:
        if c["guard_fired"] or c["repeats_without_guard"]:
            print(f"  {c['case']} fired={c['guard_fired']} repeats_without_guard={c['repeats_without_guard']} "
                  f"steps {c['steps_p1']}/{c['steps_nodedup']} diverged@{c['diverged_at_step']} "
                  f"JRA {c['jra_p1']}/{c['jra_nodedup']}")


if __name__ == "__main__":
    main()
