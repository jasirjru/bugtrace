"""Tests for the paired before/after comparison (A4 keep/drop rule and A7 Gate 2)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import compare_runs  # noqa: E402


def _rows(jra: list[int], ecr: list[float] | None = None, submitted: list[int] | None = None,
          cats: list[str] | None = None) -> dict[str, dict]:
    n = len(jra)
    ecr = ecr or [0.0] * n
    submitted = submitted or [1] * n
    cats = cats or ["runtime"] * n
    return {f"c{i}": {"opaque_id": f"c{i}", "difficulty_free_category": cats[i], "submitted": float(submitted[i]),
                      "eval": {"JRA": float(jra[i]), "ECR": ecr[i]}} for i in range(n)}


def test_a4_drops_fix_when_removal_gains_two_cases_without_submit_loss():
    # Arrange
    base = _rows([0, 0, 1, 1])
    removed = _rows([1, 1, 1, 1])
    # Act
    verdict = compare_runs.a4_keep_drop(base, removed)
    # Assert
    assert verdict["net_cases"] == 2 and verdict["decision"] == "drop"


def test_a4_keeps_fix_when_removal_loses_submits():
    # Arrange: +2 cases, but one fewer case submitted
    base = _rows([0, 0, 1, 1])
    removed = _rows([1, 1, 1, 1], submitted=[1, 1, 1, 0])
    # Act
    verdict = compare_runs.a4_keep_drop(base, removed)
    # Assert
    assert verdict["decision"] == "keep" and verdict["submit_delta"] < 0


def test_gate2_needs_twelve_cases_and_significance():
    # Arrange: 150 cases, candidate fixes 12 more and breaks none
    base = _rows([0] * 150)
    cand = _rows([1] * 12 + [0] * 138)
    # Act
    result = compare_runs.gate2(base, cand)
    # Assert
    assert result["jra_delta"] == 0.08 and result["mcnemar_p"] < 0.10 and result["pass"]


def test_gate2_fails_on_small_gain():
    # Arrange
    base = _rows([0] * 150)
    cand = _rows([1] * 8 + [0] * 142)
    # Act
    result = compare_runs.gate2(base, cand)
    # Assert
    assert not result["pass_jra"]


def test_paired_bootstrap_is_reproducible_and_brackets_the_mean():
    # Arrange
    diffs = [0.0, 0.1, 0.2, 0.3, -0.1] * 20
    # Act
    a = compare_runs.paired_bootstrap_ci(diffs)
    b = compare_runs.paired_bootstrap_ci(diffs)
    # Assert
    assert a == b and a[0] <= sum(diffs) / len(diffs) <= a[1]


def test_breakdown_reports_per_group_net_cases():
    # Arrange
    base = _rows([0, 0, 1], cats=["admission", "admission", "startup"])
    cand = _rows([1, 0, 0], cats=["admission", "admission", "startup"])
    # Act
    table = compare_runs.breakdown(base, cand, lambda r: r["difficulty_free_category"])
    # Assert
    assert table["admission"] == {"n": 2, "base": 0, "cand": 1, "net": 1}
    assert table["startup"]["net"] == -1
