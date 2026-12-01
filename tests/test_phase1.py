"""Unit tests for the Phase 1 harness fixes (no model server needed)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from causaops_spike import phase1, runner  # noqa: E402

BENCH = ROOT / "external" / "Cloud-OpsBench"
PUBLIC = ROOT / "data" / "public_cases"


@pytest.fixture(scope="module")
def ref():
    return runner.import_reference_agent(BENCH)


@pytest.fixture(scope="module")
def boutique_registry(ref):
    case = next((PUBLIC / "boutique").iterdir())
    return ref["build_tool_registry"](ref["create_k8s_tools"](str(case), system="boutique"))


def test_stub_prefers_informative_line():
    # Arrange
    obs = "NAME READY STATUS\nfrontend 1/1 Running\nredis-cart 0/1 Pending\n"
    # Act
    stub = phase1.stub_observation(obs)
    # Assert
    assert "Pending" in stub and str(len(obs)) in stub


@pytest.mark.benchmark
def test_masking_keeps_only_last_two_observations(ref):
    # Arrange
    builder_cls = phase1.make_masking_context_builder(ref["ContextBuilder"])
    builder = builder_cls(tools_description="t", expected_output="e")
    state = ref["init_case_state"](case_id="x", system_name="boutique", question="q", max_steps=20)
    from runtime.core import StepRecord  # reference agent module, on sys.path via import_reference_agent
    for i in range(1, 5):
        state.history.append(StepRecord(step_id=i, prompt="", raw_model_output="", action_type="tool",
                                        action_name="GetAlerts", action_input={},
                                        observation=f"summary line {i}\nDETAIL-BODY-{i} " + "x" * 50))
    # Act
    history = builder._history(state)
    # Assert
    assert "DETAIL-BODY-1" not in history and "DETAIL-BODY-2" not in history
    assert "DETAIL-BODY-3" in history and "DETAIL-BODY-4" in history
    assert history.count("older output hidden") == 2


@pytest.mark.benchmark
@pytest.mark.public_cases
def test_dedup_returns_note_without_rerunning(boutique_registry, ref):
    # Arrange
    exec_cls = phase1.make_dedup_executor(runner.make_truncating_executor(ref["ToolExecutor"]))
    executor = exec_cls(boutique_registry)
    args = {"resource_type": "pods", "namespace": "boutique"}
    # Act
    first = executor.execute("GetResources", args)
    second = executor.execute("GetResources", dict(reversed(list(args.items()))))
    # Assert
    assert "Duplicate call" not in first["observation"]
    assert "Duplicate call" in second["observation"]
    assert executor.duplicates == 1


@pytest.mark.benchmark
@pytest.mark.public_cases
def test_tool_schema_has_required_args_and_enums(boutique_registry):
    # Act
    conn = phase1.tool_input_schema(boutique_registry["CheckServiceConnectivity"])
    node = phase1.tool_input_schema(boutique_registry["CheckNodeServiceStatus"])
    alerts = phase1.tool_input_schema(boutique_registry["GetAlerts"])
    # Assert
    assert set(conn["required"]) == {"service_name", "port", "namespace"}
    assert "adservice" in conn["properties"]["service_name"]["enum"]
    assert node["properties"]["service_name"]["enum"] == ["kube-scheduler", "kubelet", "kube-proxy", "containerd"]
    assert alerts["properties"] == {}


class _FakeCompletions:
    def __init__(self):
        self.kwargs: dict = {}

    def create(self, **kwargs):
        from types import SimpleNamespace
        self.kwargs = kwargs
        message = SimpleNamespace(content="Thought: x")
        return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=None)


def _runner_with_fake_client(registry, **sampling):
    model_runner = phase1.SchemaModelRunner("http://127.0.0.1:1/v1", "m", registry, use_schema=False,
                                            force_submit=False, **sampling)
    fake = _FakeCompletions()
    model_runner.client = type("C", (), {"chat": type("Ch", (), {"completions": fake})()})()
    return model_runner, fake


@pytest.mark.benchmark
@pytest.mark.public_cases
def test_runner_defaults_to_greedy_without_seed(boutique_registry):
    # Arrange
    model_runner, fake = _runner_with_fake_client(boutique_registry)
    # Act
    model_runner.generate("Step 1")
    # Assert
    assert fake.kwargs["temperature"] == 0
    assert "seed" not in fake.kwargs["extra_body"]


@pytest.mark.benchmark
@pytest.mark.public_cases
def test_runner_passes_temperature_and_seed(boutique_registry):
    # Arrange
    model_runner, fake = _runner_with_fake_client(boutique_registry, temperature=0.7, seed=2)
    # Act
    model_runner.generate("Step 1")
    # Assert
    assert fake.kwargs["temperature"] == 0.7
    assert fake.kwargs["extra_body"]["seed"] == 2


@pytest.mark.benchmark
@pytest.mark.public_cases
def test_grammar_lists_every_tool_and_submit_only_variant(boutique_registry):
    # Act
    full = phase1.build_react_grammar(boutique_registry)
    forced = phase1.build_react_grammar(boutique_registry, submit_only=True)
    # Assert
    for name in list(boutique_registry) + ["Submit"]:
        assert rf'"{name}" "\nAction Input: "' in full
    assert '"GetAlerts"' not in forced and '"Submit"' in forced
    assert '\\"kubelet\\"' in full  # enum value rendered as a JSON string literal
    assert full.startswith('root ::= "Thought: " thought')


@pytest.mark.benchmark
@pytest.mark.public_cases
def test_runner_disables_prompt_cache(boutique_registry):
    # Arrange (amendment A7: the prompt cache made greedy runs non-repeatable)
    model_runner, fake = _runner_with_fake_client(boutique_registry)
    # Act
    model_runner.generate("Step 1")
    # Assert
    assert fake.kwargs["extra_body"]["cache_prompt"] is False


def _state_with_observations(ref, n: int):
    from runtime.core import StepRecord
    state = ref["init_case_state"](case_id="x", system_name="boutique", question="q", max_steps=20)
    for i in range(1, n + 1):
        state.history.append(StepRecord(step_id=i, prompt="", raw_model_output="", action_type="tool",
                                        action_name="GetAlerts", action_input={},
                                        observation=f"summary line {i}\nDETAIL-BODY-{i} " + "x" * 2000))
    return state


@pytest.mark.benchmark
def test_compaction_stubs_every_observation_when_over_budget(ref):
    # Arrange: the char-count stands in for a tokenizer; full prompt is over budget, stubbed is under
    builder_cls = phase1.make_masking_context_builder(ref["ContextBuilder"], token_counter=len, budget=4500)
    builder = builder_cls(tools_description="t", expected_output="e")
    state = _state_with_observations(ref, 4)
    # Act
    prompt = builder.build(state)
    # Assert
    assert "DETAIL-BODY" not in prompt and prompt.count("older output hidden") == 4
    assert builder.compactions == 1


@pytest.mark.benchmark
def test_no_compaction_under_budget(ref):
    # Arrange
    builder_cls = phase1.make_masking_context_builder(ref["ContextBuilder"], token_counter=len, budget=10**6)
    builder = builder_cls(tools_description="t", expected_output="e")
    # Act
    prompt = builder.build(_state_with_observations(ref, 4))
    # Assert
    assert "DETAIL-BODY-3" in prompt and "DETAIL-BODY-4" in prompt and "DETAIL-BODY-2" not in prompt
    assert builder.compactions == 0


@pytest.mark.benchmark
def test_unmasked_builder_keeps_all_until_over_budget(ref):
    # Arrange: masking off (keep_full=None) still compacts when the prompt would overflow
    lenient = phase1.make_masking_context_builder(ref["ContextBuilder"], keep_full=None,
                                                  token_counter=len, budget=10**6)
    strict = phase1.make_masking_context_builder(ref["ContextBuilder"], keep_full=None,
                                                 token_counter=len, budget=4500)
    state = _state_with_observations(ref, 4)
    # Act
    full = lenient(tools_description="t", expected_output="e").build(state)
    compact = strict(tools_description="t", expected_output="e").build(state)
    # Assert
    assert all(f"DETAIL-BODY-{i}" in full for i in range(1, 5))
    assert "DETAIL-BODY" not in compact
