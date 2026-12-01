"""Scripted stand-ins for llama-server, used by tests/test_security.py (no GPU, no server).

The fake replaces only the OpenAI client and the /tokenize call inside phase1.SchemaModelRunner,
so the deployed harness code (grammar choice, forced Submit, executor, context builder) runs as is.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Callable

from causaops_spike import phase1

# Deployed config A7-F2: no masking, no duplicate guard, per-tool grammar on, forced Submit on.
DEPLOYED = phase1.Phase1Options(mask=False, dedup=False, force_submit=True, schema=True)
UNUSED_URL = "http://127.0.0.1:9/v1"  # never contacted: the client is replaced before any call
ACTION_RE = re.compile(r'"(\w+)" "\\nAction Input: "')

Policy = Callable[[int, str, "str | None"], str]


@dataclass(frozen=True)
class ModelCall:
    prompt: str
    grammar: str | None


class ScriptedClient:
    """Mimics `client.chat.completions.create`; records every request."""

    def __init__(self, policy: Policy):
        self.policy = policy
        self.calls: list[ModelCall] = []
        self.chat = SimpleNamespace(completions=self)

    def create(self, **kwargs) -> SimpleNamespace:
        prompt = kwargs["messages"][0]["content"]
        grammar = kwargs["extra_body"].get("grammar")
        self.calls.append(ModelCall(prompt, grammar))
        text = self.policy(len(self.calls), prompt, grammar)
        message = SimpleNamespace(content=text)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=None)


def grammar_actions(grammar: str | None) -> set[str]:
    """Action names the GBNF root rule allows (empty when no grammar was sent)."""
    return set(ACTION_RE.findall(grammar or ""))


def submit_payload(fault_object: str = "app/frontend") -> dict:
    return {"key_evidence_summary": "scripted", "top_3_predictions": [
        {"rank": i, "fault_object": fault_object, "root_cause": "scripted cause"} for i in (1, 2, 3)]}


def submit_text(payload: dict) -> str:
    return "Thought: done\nAction: Submit\nAction Input: " + json.dumps(payload)


def script_policy(script: list[str]) -> Policy:
    """Return script[i] on call i; repeat the last entry once the script runs out."""
    def policy(call_no: int, _prompt: str, _grammar: str | None) -> str:
        return script[min(call_no, len(script)) - 1]
    return policy


def run_scripted_case(ref: dict, case_dir: Path, entry: dict, policy: Policy, trace_dir: Path,
                      opts: phase1.Phase1Options = DEPLOYED, token_counter: Callable[[str], int] | None = None,
                      max_steps: int = 20) -> tuple[dict, ScriptedClient]:
    """Run phase1.run_case_phase1 with a scripted model. Returns (case stats, client)."""
    clients: list[ScriptedClient] = []
    count = token_counter or (lambda prompt: len(prompt) // 4)

    class ScriptedRunner(phase1.SchemaModelRunner):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.client = ScriptedClient(policy)
            clients.append(self.client)

        def _prompt_tokens(self, prompt: str) -> int:
            return count(prompt)

    original = phase1.SchemaModelRunner
    phase1.SchemaModelRunner = ScriptedRunner
    try:
        stats = phase1.run_case_phase1(ref, case_dir, entry, UNUSED_URL, "scripted", trace_dir, opts,
                                       max_steps=max_steps)
    finally:
        phase1.SchemaModelRunner = original
    return stats, clients[0]


def load_trace(trace_dir: Path, entry: dict) -> dict:
    return json.loads((trace_dir / f"{entry['opaque_id']}.json").read_text(encoding="utf-8"))
