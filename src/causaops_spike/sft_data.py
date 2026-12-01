"""Turn Cloud-OpsBench golden trajectories into SFT examples in the exact P1 harness format.

One example per step: the user message is the prompt our P1 harness would send at that step
(reference ContextBuilder + observation masking), the assistant message is the next action.
Observations are re-executed through the same tool registry and truncating executor the agent
uses, so training and inference see identical text. Held-out (dev/test) cases are refused.

Golden trajectories contain tool calls and outputs only (no model-written text). Thoughts and
the final Submit are templated here from the next action and the case's ground-truth label.
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from . import phase1
from .runner import make_truncating_executor

HELD_OUT_SPLITS = ("dev50", "dev150", "test150")  # dev150 added by amendment A7
TOOL_SYSTEM = {"boutique": "boutique", "trainticket": "train-ticket"}
TOOL_PURPOSE = {
    "GetResources": "list the {resource_type} resources in {namespace} and check their status",
    "DescribeResource": "describe {resource_type} {name} to read its events and configuration",
    "GetAppYAML": "read the deployment manifest of {app_name}",
    "GetRecentLogs": "read the recent logs of {service_name}",
    "GetErrorLogs": "read the error logs of {service_name}",
    "GetAlerts": "check the active alerts",
    "CheckServiceConnectivity": "test connectivity to {service_name} on port {port}",
    "CheckNodeServiceStatus": "check the {service_name} service on node {node_name}",
    "GetServiceDependencies": "see which services {service_name} calls and is called by",
    "GetClusterConfiguration": "check node status, labels and capacity",
    "ListCodeFiles": "list the source files of {app_name}",
    "GetSourceCode": "read {file_path} in {app_name}",
}


class HeldOutLeakError(ValueError):
    """Raised when a dev/test case would enter a training set."""


class _Blank(dict):
    def __missing__(self, key: str) -> str:
        return "the target"


def load_held_out(splits_dir: Path) -> set[str]:
    """Every source path and opaque id in the held-out splits."""
    ids: set[str] = set()
    for name in HELD_OUT_SPLITS:
        for rec in json.loads((splits_dir / f"{name}.json").read_text(encoding="utf-8")):
            ids.update((rec["source"], rec["opaque_id"]))
    return ids


def clean_arguments(arguments: dict) -> dict:
    """Drop unset optional arguments so targets look like what the agent itself writes."""
    return {k: v for k, v in arguments.items() if v is not None and v is not False}


def thought_for(tool: str, arguments: dict, first: bool) -> str:
    purpose = TOOL_PURPOSE.get(tool, "call " + tool).format_map(_Blank(arguments))
    lead = "To locate the fault behind the reported symptom, I will first" if first else \
        "Based on the evidence so far, next I will"
    return f"{lead} {purpose}."[: phase1.THOUGHT_MAX_CHARS]


def render_target(thought: str, action: str, arguments: dict) -> str:
    return f"Thought: {thought}\nAction: {action}\nAction Input: {json.dumps(arguments, ensure_ascii=False)}"


def submit_payload(label: dict, observations: list[str], alternatives: dict) -> dict:
    key_lines = [phase1.stub_observation(o) for o in observations[-2:] if o]
    summary = (f"{label['fault_object']} shows {label['root_cause']}. Evidence: " + " ".join(key_lines))
    others = [rc for rc in alternatives.get(label["fault_taxonomy"], []) if rc != label["root_cause"]]
    others = (others + [label["root_cause"]] * 2)[:2]
    preds = [{"rank": 1, "fault_object": label["fault_object"], "root_cause": label["root_cause"]}]
    preds += [{"rank": i + 2, "fault_object": label["fault_object"], "root_cause": rc} for i, rc in enumerate(others)]
    return {"key_evidence_summary": summary[: phase1.SUMMARY_MAX_CHARS], "top_3_predictions": preds}


def taxonomy_alternatives(bench: Path, records: list[dict]) -> dict[str, list[str]]:
    """Root causes per taxonomy in the training records, most frequent first (for ranks 2-3)."""
    counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for rec in records:
        label = _label(bench, rec)
        counts[label["fault_taxonomy"]][label["root_cause"]] += 1
    return {tax: sorted(rcs, key=lambda rc: -rcs[rc]) for tax, rcs in counts.items()}


def _label(bench: Path, rec: dict) -> dict:
    meta = json.loads((bench / "benchmark" / rec["source"] / "metadata.json").read_text(encoding="utf-8"))
    return meta["result"]


def _parse_calling(bench: Path, calling: str, fallback: str):
    agent_dir = str(bench / "agents" / "cloudops_agent")
    import sys
    if agent_dir not in sys.path:
        sys.path.insert(0, agent_dir)
    from evaluation_utils.matcher import parse_golden_calling  # reference parser, unmodified
    return parse_golden_calling(calling, fallback_tool_name=fallback)


def build_path_examples(ref: dict, bench: Path, rec: dict, golden: dict, label: dict,
                        alternatives: dict, token_counter=None,
                        budget: int | None = None,
                        keep_full: int | None = phase1.KEEP_FULL_OBSERVATIONS) -> tuple[list[dict], dict]:
    """One example per golden step plus a final Submit. keep_full=None renders without masking.

    With token_counter and budget, an over-budget prompt has every observation stubbed: the same
    compaction the harness applies at inference (amendment A7), at a training-length budget.
    """
    case_dir = bench / "benchmark" / rec["source"]
    meta = json.loads((case_dir / "metadata.json").read_text(encoding="utf-8"))
    tool_system = TOOL_SYSTEM[rec["system"]]
    registry = ref["build_tool_registry"](ref["create_k8s_tools"](str(case_dir), system=tool_system,
                                                                   fault_category=None))
    builder = phase1.make_masking_context_builder(ref["ContextBuilder"], keep_full=keep_full,
                                                  token_counter=token_counter, budget=budget)(
        tools_description=ref["render_tools_description"](registry),
        expected_output=ref["build_expected_output"](tool_system))
    executor = make_truncating_executor(ref["ToolExecutor"])(registry)
    state = ref["init_case_state"](
        case_id=rec["opaque_id"], system_name=rec["system"],
        question=(f"The Kubernetes environment in namespace `{meta['namespace']}` is experiencing a fault. "
                  f"A high-level symptom has been reported: '{meta['query']}'. Diagnose the root cause of this incident."),
        case_path=str(case_dir), max_steps=20, metadata={"namespace": meta["namespace"], "query": meta["query"]})
    from runtime.core import StepRecord  # reference module, on sys.path via import_reference_agent

    examples, observations, failed = [], [], 0
    for i, step in enumerate(golden["diagnostic_trace"]):
        call = _parse_calling(bench, step["calling"], step["tool_name"])
        args = clean_arguments(call.arguments)
        prompt = builder.build(state)
        target = render_target(thought_for(call.tool_name, args, first=i == 0), call.tool_name, args)
        result = executor.execute(call.tool_name, args)
        failed += bool(result.get("error"))
        obs = result.get("observation") or result.get("error") or ""
        examples.append({"messages": [{"role": "user", "content": prompt}, {"role": "assistant", "content": target}]})
        state.history.append(StepRecord(step_id=state.current_step + 1, prompt="", raw_model_output=target,
                                        action_type="tool", action_name=call.tool_name, action_input=args,
                                        observation=obs, error=result.get("error")))
        state.current_step += 1
        observations.append(obs)
    final = render_target(f"The evidence identifies {label['fault_object']} with root cause "
                          f"{label['root_cause']}, so I will submit.", "Submit",
                          submit_payload(label, observations, alternatives))
    examples.append({"messages": [{"role": "user", "content": builder.build(state)},
                                  {"role": "assistant", "content": final}]})
    return examples, {"steps": len(golden["diagnostic_trace"]), "failed_calls": failed}


def build_case_examples(ref: dict, bench: Path, rec: dict, held_out: set[str],
                        alternatives: dict, token_counter=None,
                        budget: int | None = None,
                        keep_full: int | None = phase1.KEEP_FULL_OBSERVATIONS) -> tuple[list[dict], dict[str, Any]]:
    if rec["source"] in held_out or rec["opaque_id"] in held_out:
        raise HeldOutLeakError(f"refusing held-out case {rec['opaque_id']}")
    label = _label(bench, rec)
    examples, report = [], {"golden_steps": [], "failed_calls": 0}
    for path in sorted((bench / "golden-trajectory" / rec["source"]).glob("path*.json")):
        golden = json.loads(path.read_text(encoding="utf-8"))
        path_examples, stats = build_path_examples(ref, bench, rec, golden, label, alternatives,
                                                   token_counter, budget, keep_full)
        for ex in path_examples:
            ex["meta"] = {"opaque_id": rec["opaque_id"], "system": rec["system"], "path": path.stem}
        examples += path_examples
        report["golden_steps"].append(stats["steps"])
        report["failed_calls"] += stats["failed_calls"]
    return examples, report
