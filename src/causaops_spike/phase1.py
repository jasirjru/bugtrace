"""Phase 1 harness fixes (build plan §1), each a toggle; the reference agent stays unmodified.

A1  observation masking   -> make_masking_context_builder
A1a forced Submit         -> SchemaModelRunner (step / context budget)
A2  duplicate-call guard  -> make_dedup_executor
A4  per-tool argument grammar -> build_react_grammar + SchemaModelRunner
"""
from __future__ import annotations

import copy
import json
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .runner import make_truncating_executor

KEEP_FULL_OBSERVATIONS = 2
STUB_LINE_CHARS = 160
FORCE_SUBMIT_STEP = 15
FORCE_SUBMIT_CONTEXT_FRACTION = 0.85
CONTEXT_SIZE = 16384
THOUGHT_MAX_CHARS = 600
SUMMARY_MAX_CHARS = 600
SIGNAL_RE = re.compile(r"error|fail|refused|not found|denied|pending|crash|backoff|unhealthy|exceed|forbidden",
                       re.IGNORECASE)
ALLOWED_RE = re.compile(r"Allowed(?: for [\w-]+)?:\s*([^.]+)\.")
STEP_RE = re.compile(r"Current Step:\s*(\d+)")
FORCE_NOTE = ("\n\n## Budget\nYour investigation budget is used up. Call `Submit` now with your best "
              "diagnosis based on the evidence already collected.")
DUPLICATE_NOTE = ("Duplicate call: identical to your tool call #{step}; the result is unchanged. "
                  "Choose a different action or Submit.")


# ---------------------------------------------------------------- A1 masking
def stub_observation(observation: str) -> str:
    """One-line stand-in for an old observation: size plus its most informative line."""
    lines = [ln.strip() for ln in observation.splitlines() if ln.strip()]
    signal = next((ln for ln in lines if SIGNAL_RE.search(ln)), lines[0] if lines else "")
    return f"[older output hidden to save context; {len(observation)} chars; key line: {signal[:STUB_LINE_CHARS]}]"


def make_masking_context_builder(base_cls, keep_full: int | None = KEEP_FULL_OBSERVATIONS,
                                 token_counter=None, budget: int | None = None):
    """Masking builder. keep_full=None keeps every observation (masking off).

    Amendment A7 compaction: with a token_counter and budget, a prompt over budget is rebuilt
    with every observation stubbed, so a single huge tool output can no longer overflow it.
    """
    class MaskingContextBuilder(base_cls):
        compactions = 0
        _keep_override: int | None = None

        def build(self, state):  # type: ignore[override]
            self._keep_override = None
            prompt = super().build(state)
            if token_counter is None or budget is None or token_counter(prompt) <= budget:
                return prompt
            self._keep_override = 0
            self.compactions += 1
            try:
                return super().build(state)
            finally:
                self._keep_override = None

        def _history(self, state):  # type: ignore[override]
            if not state.history:
                return "## Previous Steps\nNone yet."
            tool_ids = [s.step_id for s in state.history if s.observation is not None]
            limit = keep_full if self._keep_override is None else self._keep_override
            keep = set(tool_ids) if limit is None else set(tool_ids[-limit:] if limit else [])
            parts = []
            for step in state.history:
                if step.observation is not None and step.step_id not in keep:
                    step = copy.copy(step)
                    step.observation = stub_observation(step.observation)
                parts.append(base_cls._format_step(step))
            return "## Previous Steps\n\n" + "\n\n".join(parts)

    return MaskingContextBuilder


# ---------------------------------------------------------------- A2 dedup
def make_dedup_executor(base_cls):
    class DedupExecutor(base_cls):
        def __init__(self, registry):
            super().__init__(registry)
            self.seen: dict[str, int] = {}
            self.duplicates = 0
            self.calls = 0

        def execute(self, action_name, action_input):
            self.calls += 1
            key = f"{action_name}:{json.dumps(action_input, sort_keys=True)}"
            if key in self.seen:
                self.duplicates += 1
                return {"success": True, "observation": DUPLICATE_NOTE.format(step=self.seen[key]),
                        "error": None, "latency": 0.0}
            self.seen[key] = self.calls
            return super().execute(action_name, action_input)

    return DedupExecutor


# ---------------------------------------------------------------- A4 schema
def _clean_property(prop: dict) -> dict:
    """Strip descriptions; Optional[str] -> str; 'Allowed: a, b' descriptions -> enum."""
    out: dict[str, Any] = {}
    if "anyOf" in prop:
        types = [p for p in prop["anyOf"] if p.get("type") != "null"]
        base = types[0] if types else {"type": "string"}
        out.update({k: v for k, v in base.items() if k in ("type", "enum")})
    else:
        out.update({k: v for k, v in prop.items() if k in ("type", "enum")})
    match = ALLOWED_RE.search(prop.get("description", ""))
    if match and out.get("type") == "string" and "enum" not in out:
        out["enum"] = [v.strip() for v in match.group(1).split(",") if v.strip()]
    return out


def tool_input_schema(tool) -> dict:
    schema_cls = getattr(tool, "args_schema", None)
    if schema_cls is None:
        return {"type": "object", "properties": {}, "additionalProperties": False}
    raw = schema_cls.model_json_schema()
    props = {k: _clean_property(v) for k, v in raw.get("properties", {}).items()}
    return {"type": "object", "properties": props, "required": raw.get("required", []),
            "additionalProperties": False}


def submit_schema() -> dict:
    prediction = lambda rank: {  # noqa: E731
        "type": "object",
        "properties": {"rank": {"const": rank}, "fault_object": {"type": "string"},
                       "root_cause": {"type": "string"}},
        "required": ["rank", "fault_object", "root_cause"], "additionalProperties": False}
    return {"type": "object", "properties": {
        "key_evidence_summary": {"type": "string", "maxLength": SUMMARY_MAX_CHARS},
        "top_3_predictions": {"type": "array", "prefixItems": [prediction(1), prediction(2), prediction(3)],
                              "minItems": 3, "maxItems": 3}},
        "required": ["key_evidence_summary", "top_3_predictions"], "additionalProperties": False}


# A4 rev (amendment A5): the per-tool schemas are compiled into a GBNF grammar that keeps the
# reference text protocol (Thought / Action / Action Input). Forcing JSON output instead suppressed
# voluntary Submit in a 3-case diagnostic.
_GBNF_BASE = (
    f"thought ::= [^\\n]{{1,{THOUGHT_MAX_CHARS}}}\n"
    "ws ::= [ ]?\n"
    'str ::= "\\"" ( [^"\\\\\\x7F\\x00-\\x1F] | "\\\\" ( ["\\\\/bfnrt] | "u" [0-9a-fA-F]{4} ) )'
    f'{{0,{SUMMARY_MAX_CHARS}}} "\\""\n'
    'int ::= "-"? [0-9]{1,9}\n'
    'bool ::= "true" | "false"\n'
)


def _lit(text: str) -> str:
    """A GBNF string literal matching `text` exactly."""
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _value_expr(schema: dict) -> str:
    if "const" in schema:
        return _lit(json.dumps(schema["const"]))
    if "enum" in schema:
        return "( " + " | ".join(_lit(json.dumps(v)) for v in schema["enum"]) + " )"
    kind = schema.get("type")
    if kind == "integer":
        return "int"
    if kind == "boolean":
        return "bool"
    if kind == "object":
        return _object_expr(schema)
    if kind == "array" and "prefixItems" in schema:
        items = ' "," ws '.join(_value_expr(s) for s in schema["prefixItems"])
        return f'"[" ws {items} ws "]"'
    return "str"


def _object_expr(schema: dict) -> str:
    """Required members in order, then each optional member optionally, in order."""
    props = schema.get("properties", {})
    if not props:
        return '"{" ws "}"'
    required = [k for k in props if k in schema.get("required", [])]
    optional = [k for k in props if k not in required]

    def member(key: str) -> str:
        return f'{_lit(json.dumps(key) + ":")} ws {_value_expr(props[key])}'

    if required:
        body = ' "," ws '.join(member(k) for k in required)
        body += "".join(f' ( "," ws {member(k)} )?' for k in optional)
    else:
        body = "( " + " | ".join(member(k) for k in optional) + " )?"
    return f'"{{" ws {body} ws "}}"'


def build_react_grammar(registry: dict, submit_only: bool = False) -> str:
    calls = [] if submit_only else [(n, tool_input_schema(t)) for n, t in registry.items()]
    calls.append(("Submit", submit_schema()))
    alternatives = " | ".join(f'{_lit(n)} "\\nAction Input: " {_object_expr(s)}' for n, s in calls)
    return f'root ::= "Thought: " thought "\\nAction: " ( {alternatives} )\n' + _GBNF_BASE


# ---------------------------------------------------------------- model runner
@dataclass
class RunnerStats:
    forced_steps: int = 0



class SchemaModelRunner:
    """llama-server client: per-tool argument grammar (A4) and forced Submit near the budget (A1a)."""

    def __init__(self, base_url: str, model: str, registry: dict, use_schema: bool, force_submit: bool,
                 max_tokens: int = 1024, timeout: float = 900.0, temperature: float = 0.0,
                 seed: int | None = None):
        from openai import OpenAI

        self.client = OpenAI(base_url=base_url, api_key="local", timeout=timeout)
        self.server = base_url.rsplit("/v1", 1)[0]
        self.model, self.max_tokens = model, max_tokens
        self.temperature, self.seed = temperature, seed
        self.use_schema, self.force_submit = use_schema, force_submit
        self.full_grammar = build_react_grammar(registry)
        self.submit_only_grammar = build_react_grammar(registry, submit_only=True)
        self.stats = RunnerStats()

    def _prompt_tokens(self, prompt: str) -> int:
        import urllib.request

        request = urllib.request.Request(
            f"{self.server}/tokenize", data=json.dumps({"content": prompt}).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(request, timeout=60) as resp:
            return len(json.loads(resp.read().decode("utf-8")).get("tokens", []))

    def _must_submit(self, prompt: str) -> bool:
        if not self.force_submit:
            return False
        match = STEP_RE.search(prompt)
        step = int(match.group(1)) if match else 0
        return step >= FORCE_SUBMIT_STEP or self._prompt_tokens(prompt) > FORCE_SUBMIT_CONTEXT_FRACTION * CONTEXT_SIZE

    def generate(self, prompt: str) -> dict[str, Any]:
        forced = self._must_submit(prompt)
        if forced:
            self.stats.forced_steps += 1
            prompt = prompt + FORCE_NOTE
        # A7: the prompt cache made greedy decoding depend on the previous request
        extra: dict[str, Any] = {"chat_template_kwargs": {"enable_thinking": False}, "cache_prompt": False}
        if self.seed is not None:
            extra["seed"] = self.seed
        if self.use_schema:
            extra["grammar"] = self.submit_only_grammar if forced else self.full_grammar
        start = time.perf_counter()
        try:
            resp = self.client.chat.completions.create(
                model=self.model, messages=[{"role": "user", "content": prompt}],
                temperature=self.temperature, max_tokens=self.max_tokens, extra_body=extra)
        except Exception as exc:
            message = str(exc)
            tag = "context_overflow" if "context" in message.lower() else "server_error"
            raise RuntimeError(f"{tag}: {message[:300]}") from exc
        text = (resp.choices[0].message.content or "").strip()
        usage = resp.usage
        return {"text": text, "latency": time.perf_counter() - start,
                "input_tokens": getattr(usage, "prompt_tokens", None),
                "output_tokens": getattr(usage, "completion_tokens", None), "raw_response": None}


# ---------------------------------------------------------------- case
@dataclass(frozen=True)
class Phase1Options:
    mask: bool = True
    dedup: bool = True
    force_submit: bool = True
    schema: bool = True
    temperature: float = 0.0  # 0 = greedy, as in every gate run; >0 only for noise-floor reruns
    seed: int | None = None
    compact: bool = True  # amendment A7: stub every observation when the prompt would overflow


TOOL_SYSTEM = {"boutique": "boutique", "trainticket": "train-ticket"}


def run_case_phase1(ref: dict, case_dir: Path, entry: dict, base_url: str, model: str,
                    trace_dir: Path, opts: Phase1Options, max_steps: int = 20) -> dict:
    tool_system = TOOL_SYSTEM[entry["system"]]
    registry = ref["build_tool_registry"](ref["create_k8s_tools"](str(case_dir), system=tool_system,
                                                                   fault_category=None))
    exec_cls = make_truncating_executor(ref["ToolExecutor"])
    if opts.dedup:
        exec_cls = make_dedup_executor(exec_cls)
    executor = exec_cls(registry)
    model_runner = SchemaModelRunner(base_url, model, registry, opts.schema, opts.force_submit,
                                     temperature=opts.temperature, seed=opts.seed)
    budget = int(FORCE_SUBMIT_CONTEXT_FRACTION * CONTEXT_SIZE)
    ctx_cls = make_masking_context_builder(
        ref["ContextBuilder"], keep_full=KEEP_FULL_OBSERVATIONS if opts.mask else None,
        token_counter=model_runner._prompt_tokens if opts.compact else None,
        budget=budget if opts.compact else None)
    context = ctx_cls(tools_description=ref["render_tools_description"](registry),
                      expected_output=ref["build_expected_output"](tool_system))
    namespace = entry["namespace"]
    state = ref["init_case_state"](
        case_id=entry["opaque_id"], system_name=entry["system"],
        question=(f"The Kubernetes environment in namespace `{namespace}` is experiencing a fault. "
                  f"A high-level symptom has been reported: '{entry['query']}'. "
                  "Diagnose the root cause of this incident."),
        case_path=str(case_dir), max_steps=max_steps,
        metadata={"namespace": namespace, "query": entry["query"]})
    start = time.perf_counter()
    final = ref["CloudOpsHarness"](
        context_builder=context, model_runner=model_runner, output_parser=ref["OutputParser"](),
        tool_executor=executor, trace_logger=ref["TraceLogger"](trace_dir)).run_case(state)
    return {"opaque_id": entry["opaque_id"], "system": entry["system"],
            "wall_seconds": time.perf_counter() - start, "finished": final.finished,
            "stop_reason": final.stop_reason, "steps": final.current_step,
            "truncations": executor.truncations, "duplicates": getattr(executor, "duplicates", 0),
            "forced_steps": model_runner.stats.forced_steps, "compactions": context.compactions,
            "options": opts.__dict__}
