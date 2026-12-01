"""Tests for the golden-trajectory SFT builder and its held-out leak guard (no model server needed)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from causaops_spike import runner, sft_data  # noqa: E402

BENCH = ROOT / "external" / "Cloud-OpsBench"
SPLITS = ROOT / "data" / "splits"


@pytest.fixture(scope="module")
def ref():
    return runner.import_reference_agent(BENCH)


@pytest.fixture(scope="module")
def held_out():
    return sft_data.load_held_out(SPLITS)


@pytest.fixture(scope="module")
def train_record():
    return json.loads((SPLITS / "train_pool_a7.json").read_text(encoding="utf-8"))[0]


def test_train_pool_is_disjoint_from_dev_and_test(held_out):
    # Arrange
    train = json.loads((SPLITS / "train_pool_a7.json").read_text(encoding="utf-8"))
    # Act
    leaked = [r for r in train if r["source"] in held_out or r["opaque_id"] in held_out]
    # Assert
    assert leaked == []


@pytest.mark.benchmark
def test_builder_refuses_a_held_out_case(ref, held_out):
    # Arrange
    dev_record = json.loads((SPLITS / "dev50.json").read_text(encoding="utf-8"))[0]
    # Act / Assert
    with pytest.raises(sft_data.HeldOutLeakError):
        sft_data.build_case_examples(ref, BENCH, dev_record, held_out, alternatives={})


@pytest.mark.benchmark
def test_one_example_per_golden_step_plus_submit(ref, held_out, train_record):
    # Act
    examples, report = sft_data.build_case_examples(ref, BENCH, train_record, held_out, alternatives={})
    # Assert
    golden_steps = sum(report["golden_steps"])
    assert len(examples) == golden_steps + len(report["golden_steps"])  # each path ends with one Submit


@pytest.mark.benchmark
def test_targets_parse_as_valid_tool_calls_and_submit(ref, held_out, train_record):
    # Arrange
    parser = ref["OutputParser"]()
    examples, _ = sft_data.build_case_examples(ref, BENCH, train_record, held_out, alternatives={})
    # Act
    parsed = [parser.parse(e["messages"][1]["content"]) for e in examples]
    # Assert
    assert all(p.get("type") == "tool" for p in parsed)
    submit = parsed[-1]
    assert submit["action_name"] == "Submit"
    assert parser.validate_submit_payload(submit["action_input"]) is None


@pytest.mark.benchmark
def test_prompts_never_contain_the_ground_truth_label(ref, held_out, train_record):
    # Arrange
    examples, _ = sft_data.build_case_examples(ref, BENCH, train_record, held_out, alternatives={})
    meta = json.loads((BENCH / "benchmark" / train_record["source"] / "metadata.json").read_text(encoding="utf-8"))
    root_cause = meta["result"]["root_cause"]
    # Act: the shared taxonomy list legitimately names every root cause, so check only the
    # case-specific part of the prompt (history and question)
    case_parts = [e["messages"][0]["content"].split("## Previous Steps", 1)[1] for e in examples]
    # Assert
    assert all(root_cause not in part for part in case_parts)


@pytest.mark.benchmark
def test_budget_compacts_long_prompts_like_inference(ref, held_out, train_record):
    # Arrange: char-count stands in for the tokenizer; budget below the longest unbudgeted prompt
    full, _ = sft_data.build_case_examples(ref, BENCH, train_record, held_out, alternatives={})
    longest = max(len(e["messages"][0]["content"]) for e in full)
    budget = longest - 1
    # Act
    compact, _ = sft_data.build_case_examples(ref, BENCH, train_record, held_out, alternatives={},
                                              token_counter=len, budget=budget)
    # Assert: same steps and targets, only the over-budget prompts change, and they now fit
    assert [e["messages"][1] for e in compact] == [e["messages"][1] for e in full]
    assert all(len(e["messages"][0]["content"]) <= budget for e in compact)
    assert sum(a["messages"][0] != b["messages"][0] for a, b in zip(full, compact)) >= 1
