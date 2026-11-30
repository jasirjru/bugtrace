"""Tests for failure coding (amendment A7: context overflow is not a format failure)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import code_failures  # noqa: E402

OVERFLOW = "ModelRunner error: context_overflow: Error code: 400 - request (17464 tokens) exceeds the available context size"


def _trace(*steps: dict) -> dict:
    return {"stop_reason": "max_steps", "steps": list(steps)}


def test_context_overflow_is_not_labelled_unparseable():
    # Arrange
    trace = _trace({"action_type": "invalid", "error": OVERFLOW, "input_tokens": None})
    # Act
    codes = code_failures.code_case(trace, {})
    # Assert
    assert "context_exhausted" in codes and "format_unparseable" not in codes


def test_real_parse_failure_is_still_unparseable():
    # Arrange
    trace = _trace({"action_type": "invalid", "error": "Action Input is not a valid object", "input_tokens": 900})
    # Act
    codes = code_failures.code_case(trace, {})
    # Assert
    assert "format_unparseable" in codes and "context_exhausted" not in codes
