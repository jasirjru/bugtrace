"""A6 audit: does the agent see the same thing through our public case copies as through the
original benchmark folders the reference agent reads?

For a seeded sample of dev50 cases, rebuilds the step-1 prompt both ways (reference run.py
logic with the real fault_category vs our runner with fault_category=None), then replays every
tool call from that case's P1 trace against both tool registries and compares observations.
No model is called. Run: python -I scripts/audit_case_parity.py [k]
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from causaops_spike import runner  # noqa: E402

BENCH = ROOT / "external" / "Cloud-OpsBench"
PUBLIC = ROOT / "data" / "public_cases"
SEED = 20261127
TOOL_SYSTEM = {"boutique": "boutique", "trainticket": "train-ticket"}
OUT = ROOT / "runs" / "audit_case_parity.json"


def step1_prompt(ref: dict, case_dir: Path, system: str, category: str | None, namespace: str,
                 query: str) -> tuple[str, dict]:
    registry = ref["build_tool_registry"](ref["create_k8s_tools"](str(case_dir), system=TOOL_SYSTEM[system],
                                                                   fault_category=category))
    context = ref["ContextBuilder"](tools_description=ref["render_tools_description"](registry),
                                    expected_output=ref["build_expected_output"](TOOL_SYSTEM[system]))
    state = ref["init_case_state"](
        case_id="x", system_name=system,
        question=(f"The Kubernetes environment in namespace `{namespace}` is experiencing a fault. "
                  f"A high-level symptom has been reported: '{query}'. Diagnose the root cause of this incident."),
        case_path=str(case_dir), max_steps=20, metadata={"namespace": namespace, "query": query})
    return context.build(state), registry


def compare_case(ref: dict, detail: dict, entry: dict) -> dict:
    system, category, number = detail["source"].split("/")
    original = BENCH / "benchmark" / system / category / number
    public = PUBLIC / system / detail["opaque_id"]
    p_ref, reg_ref = step1_prompt(ref, original, system, category, entry["namespace"], entry["query"])
    p_ours, reg_ours = step1_prompt(ref, public, system, None, entry["namespace"], entry["query"])
    trace = json.loads((ROOT / "runs" / "P1" / "traces" / system / detail["opaque_id"]
                        / f"{detail['opaque_id']}.json").read_text(encoding="utf-8"))
    calls = [(s["action_name"], s["action_input"]) for s in trace["steps"] if s["action_type"] == "tool"]
    mismatches = []
    for name, args in calls:
        obs = []
        for registry in (reg_ref, reg_ours):
            out = ref["ToolExecutor"](registry).execute(name, dict(args))
            obs.append(str(out.get("observation")) + str(out.get("error") or ""))
        if obs[0] != obs[1]:
            mismatches.append({"tool": name, "args": args, "ref_len": len(obs[0]), "ours_len": len(obs[1]),
                               "ref_head": obs[0][:160], "ours_head": obs[1][:160]})
    return {"case": detail["source"], "opaque_id": detail["opaque_id"], "prompt_identical": p_ref == p_ours,
            "prompt_len": [len(p_ref), len(p_ours)], "tool_calls": len(calls), "observation_mismatches": mismatches}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    k = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    ref = runner.import_reference_agent(BENCH)
    details = json.loads((ROOT / "runs" / "P1" / "eval_details.json").read_text(encoding="utf-8"))
    manifest = {e["opaque_id"]: e for e in json.loads((PUBLIC / "manifest_dev50.json").read_text(encoding="utf-8"))}
    sample = random.Random(SEED).sample(details, k)
    results = [compare_case(ref, d, manifest[d["opaque_id"]]) for d in sample]
    OUT.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    for r in results:
        print(f"{r['case']:28s} prompt identical={r['prompt_identical']} {r['prompt_len']} "
              f"tool calls={r['tool_calls']} observation mismatches={len(r['observation_mismatches'])}")
        for m in r["observation_mismatches"][:2]:
            print(f"    {m['tool']} {m['args']} ref={m['ref_len']}c ours={m['ours_len']}c")
            print(f"      ref : {m['ref_head']!r}\n      ours: {m['ours_head']!r}")


if __name__ == "__main__":
    main()
