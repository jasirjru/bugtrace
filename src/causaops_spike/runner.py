"""Run Cloud-OpsBench's reference ReAct agent on public case views via llama-server.

Only the deviations pre-registered in docs/02_eval_protocol.md §3 are applied.
"""
from __future__ import annotations

import json
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

OBS_CHAR_LIMIT = 12_000
TRUNCATION_MARKER = "\n...[truncated by harness: observation exceeded {limit} chars, original {n}]"
TOOL_SYSTEM = {"boutique": "boutique", "trainticket": "train-ticket"}
MEMORY_POLL_SECONDS = 1.0


def import_reference_agent(bench_root: Path):
    """Put the reference agent on sys.path and return its modules."""
    agent_dir = bench_root / "agents" / "cloudops_agent"
    if str(agent_dir) not in sys.path:
        sys.path.insert(0, str(agent_dir))
    from harness.context import ContextBuilder
    from harness.harness import CloudOpsHarness
    from runtime.contracts import build_expected_output
    from runtime.core import OutputParser, ToolExecutor, TraceLogger, init_case_state
    from tools.cloudops import build_tool_registry, create_k8s_tools, render_tools_description

    return {
        "ContextBuilder": ContextBuilder, "CloudOpsHarness": CloudOpsHarness,
        "build_expected_output": build_expected_output, "OutputParser": OutputParser,
        "ToolExecutor": ToolExecutor, "TraceLogger": TraceLogger,
        "init_case_state": init_case_state, "build_tool_registry": build_tool_registry,
        "create_k8s_tools": create_k8s_tools,
        "render_tools_description": render_tools_description,
    }


# ---------------------------------------------------------------- grammar
_JSON_GBNF = r'''
obj ::= "{" ws ( string ":" ws value ( "," ws string ":" ws value )* )? "}"
value ::= obj | array | string | number | ("true" | "false" | "null") ws
array ::= "[" ws ( value ( "," ws value )* )? "]" ws
string ::= "\"" ( [^"\\\x7F\x00-\x1F] | "\\" ( ["\\/bfnrt] | "u" [0-9a-fA-F]{4} ) )* "\"" ws
number ::= "-"? ( [0-9] | [1-9] [0-9]{0,15} ) ( "." [0-9]+ )? ( [eE] [-+]? [0-9]{1,15} )? ws
ws ::= | " " | "\n" [ \t]{0,20}
'''


def build_react_grammar(tool_names: list[str]) -> str:
    """GBNF forcing one Thought/Action/Action Input block with a known action name."""
    names = sorted(set(tool_names) | {"Submit"})
    action = " | ".join(f'"{n}"' for n in names)
    return (
        'root ::= "Thought: " thought "\\nAction: " action "\\nAction Input: " obj\n'
        'thought ::= [^\\n]{1,800}\n'
        f"action ::= {action}\n" + _JSON_GBNF
    )


# ---------------------------------------------------------------- model
class LocalModelRunner:
    """OpenAI-compatible client for llama-server, with an optional grammar."""

    def __init__(self, base_url: str, model: str, grammar: Optional[str],
                 max_tokens: int = 1024, timeout: float = 900.0):
        from openai import OpenAI

        self.client = OpenAI(base_url=base_url, api_key="local", timeout=timeout)
        self.model = model
        self.grammar = grammar
        self.max_tokens = max_tokens

    def generate(self, prompt: str) -> dict[str, Any]:
        extra: dict[str, Any] = {"chat_template_kwargs": {"enable_thinking": False}}
        if self.grammar:
            extra["grammar"] = self.grammar
        start = time.perf_counter()
        try:
            resp = self.client.chat.completions.create(
                model=self.model, messages=[{"role": "user", "content": prompt}],
                temperature=0, max_tokens=self.max_tokens, extra_body=extra)
        except Exception as exc:  # surfaced to the harness as an invalid step
            message = str(exc)
            tag = "context_overflow" if "context" in message.lower() else "server_error"
            raise RuntimeError(f"{tag}: {message[:300]}") from exc
        usage = resp.usage
        text = (resp.choices[0].message.content or "").strip()
        return {"text": text, "latency": time.perf_counter() - start,
                "input_tokens": getattr(usage, "prompt_tokens", None),
                "output_tokens": getattr(usage, "completion_tokens", None),
                "raw_response": None}


# ---------------------------------------------------------------- tools
def make_truncating_executor(base_cls):
    class TruncatingExecutor(base_cls):
        def __init__(self, registry):
            super().__init__(registry)
            self.truncations = 0

        def execute(self, action_name, action_input):
            result = super().execute(action_name, action_input)
            obs = result.get("observation")
            if isinstance(obs, str) and len(obs) > OBS_CHAR_LIMIT:
                self.truncations += 1
                result["observation"] = obs[:OBS_CHAR_LIMIT] + TRUNCATION_MARKER.format(
                    limit=OBS_CHAR_LIMIT, n=len(obs))
            return result

    return TruncatingExecutor


# ---------------------------------------------------------------- memory
@dataclass
class MemoryMonitor:
    """Polls device VRAM and llama-server / system RAM; keeps peaks."""
    process_name: str = "llama-server"
    peak_vram_mb: float = 0.0
    peak_server_rss_mb: float = 0.0
    peak_system_used_mb: float = 0.0
    _stop: threading.Event = field(default_factory=threading.Event)

    def start(self) -> "MemoryMonitor":
        threading.Thread(target=self._loop, daemon=True).start()
        return self

    def stop(self) -> dict[str, float]:
        self._stop.set()
        return {"peak_vram_mb": round(self.peak_vram_mb), "peak_server_rss_mb":
                round(self.peak_server_rss_mb), "peak_system_used_mb": round(self.peak_system_used_mb)}

    def _loop(self) -> None:
        import psutil
        import pynvml

        pynvml.nvmlInit()
        handle = pynvml.nvmlDeviceGetHandleByIndex(0)
        while not self._stop.is_set():
            self.peak_vram_mb = max(self.peak_vram_mb, pynvml.nvmlDeviceGetMemoryInfo(handle).used / 2**20)
            vm = psutil.virtual_memory()
            self.peak_system_used_mb = max(self.peak_system_used_mb, (vm.total - vm.available) / 2**20)
            for proc in psutil.process_iter(["name", "memory_info"]):
                if (proc.info["name"] or "").lower().startswith(self.process_name):
                    self.peak_server_rss_mb = max(self.peak_server_rss_mb, proc.info["memory_info"].rss / 2**20)
            time.sleep(MEMORY_POLL_SECONDS)


# ---------------------------------------------------------------- case
def run_public_case(ref: dict, case_dir: Path, entry: dict, model_runner, trace_dir: Path,
                    grammar_factory=None, max_steps: int = 20) -> dict:
    """Run one case. Returns harness-side stats; the trace is written by the reference logger."""
    system = entry["system"]
    tool_system = TOOL_SYSTEM[system]
    # fault_category=None => GetResources variant depends on system only (label-independent).
    registry = ref["build_tool_registry"](ref["create_k8s_tools"](str(case_dir), system=tool_system,
                                                                   fault_category=None))
    if grammar_factory is not None:
        model_runner.grammar = grammar_factory(list(registry))
    context = ref["ContextBuilder"](tools_description=ref["render_tools_description"](registry),
                                    expected_output=ref["build_expected_output"](tool_system))
    namespace = entry["namespace"]
    state = ref["init_case_state"](
        case_id=entry["opaque_id"], system_name=system,
        question=(f"The Kubernetes environment in namespace `{namespace}` is experiencing a fault. "
                  f"A high-level symptom has been reported: '{entry['query']}'. "
                  "Diagnose the root cause of this incident."),
        case_path=str(case_dir), max_steps=max_steps,
        metadata={"namespace": namespace, "query": entry["query"]})
    executor = make_truncating_executor(ref["ToolExecutor"])(registry)
    start = time.perf_counter()
    final = ref["CloudOpsHarness"](
        context_builder=context, model_runner=model_runner, output_parser=ref["OutputParser"](),
        tool_executor=executor, trace_logger=ref["TraceLogger"](trace_dir)).run_case(state)
    return {"opaque_id": entry["opaque_id"], "system": system, "wall_seconds": time.perf_counter() - start,
            "finished": final.finished, "stop_reason": final.stop_reason, "steps": final.current_step,
            "truncations": executor.truncations}


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
