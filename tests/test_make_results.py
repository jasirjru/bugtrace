"""Tests for scripts/make_results.py: every number in RESULTS.md and the README block comes from run files."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import make_results  # noqa: E402

REFERENCE_README = """# Bench

## Experimental Results

### OnlineBoutique

| Model | CA | FA | JRA | ECR |
| :--- | ---: | ---: | ---: | ---: |
| Big-Model | 0.81 | 0.70 | 0.66 | 0.31 |

### TrainTicket

| Model | CA | FA | JRA | ECR |
| :--- | ---: | ---: | ---: | ---: |
| Big-Model | 0.61 | 0.50 | 0.44 | 0.12 |

### Metrics

Text only.

## Other

| Model | JRA |
| :--- | ---: |
| Not-A-Result | 0.99 |
"""


def _write(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data) if not isinstance(data, str) else data, encoding="utf-8")


def _summary(run: str, jra: float, n: int, submit: float = 1.0) -> dict:
    return {"run_id": run, "n_cases": n, "metrics": {"JRA": jra, "ECR": 0.25}, "submit_rate": submit,
            "valid_action_rate": 0.95, "latency_s": {"p50": 10, "p95": 42}, "ci95": {"JRA": [jra - 0.1, jra + 0.1]},
            "memory": {"peak_vram_mb": 3700},
            "by_system": {"boutique": {"CA": 0.5, "JRA": 0.375, "ECR": 0.2},
                          "trainticket": {"CA": 0.4, "JRA": 0.25, "ECR": 0.1}}}


def _details(hits: list[int], prefix: str = "c", cats: list[str] | None = None) -> list[dict]:
    cats = cats or ["runtime"] * len(hits)
    return [{"opaque_id": f"{prefix}{i}", "difficulty_free_category": cats[i], "submitted": 1.0,
             "eval": {"JRA": float(h), "ECR": 0.0}} for i, h in enumerate(hits)]


def _run(root: Path, run: str, hits: list[int], prefix: str = "c", submit: float = 1.0,
         cats: list[str] | None = None) -> None:
    jra = sum(hits) / len(hits)
    _write(root / "runs" / run / "eval_summary.json", _summary(run, jra, len(hits), submit))
    _write(root / "runs" / run / "eval_details.json", _details(hits, prefix, cats))


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A tiny project: dev runs scored, A7-F2 and test150 not yet scored."""
    for run, hits in {"R3": [1, 0, 0, 0], "P1": [1, 1, 0, 0], "P1-nomask": [1, 1, 1, 0],
                      "P1-noschema": [1, 0, 0, 0], "P1-noforce": [1, 1, 0, 0], "P1-nodedup": [1, 1, 0, 0]}.items():
        _run(tmp_path, run, hits)
    _run(tmp_path, "A7-B1", [1, 0, 0, 0, 1, 0])          # contains the 4 "dev50" cases c0..c3
    _run(tmp_path, "A7-nomask", [1, 1, 0, 0, 1, 0])
    (tmp_path / "runs" / "A7-F2" / "traces").mkdir(parents=True)  # running, not scored
    _write(tmp_path / "runs" / "compare_A7-B1_vs_A7-nomask.json",
           {"baseline": "A7-B1", "candidate": "A7-nomask",
            "gate2": {"n": 6, "only_base": 0, "only_cand": 1, "jra_delta": 0.1667, "mcnemar_p": 1.0},
            "a4": {"net_cases": 1, "submit_delta": 0, "decision": "keep"}})
    _write(tmp_path / "runs" / "abstention_offline.json",
           {"A7-nomask": {"n": 6, "overall_accuracy": 0.333, "aurc": 0.21, "random_aurc": 0.667,
                          "selective_accuracy": {"100%": {"answered": 6, "accuracy": 0.333},
                                                 "80%": {"answered": 5, "accuracy": 0.4},
                                                 "60%": {"answered": 4, "accuracy": 0.5}}}})
    _write(tmp_path / "external" / "Cloud-OpsBench" / "README.md", REFERENCE_README)
    _write(tmp_path / "README.md", "# Title\n\n<!-- RESULTS:START -->\nold\n<!-- RESULTS:END -->\n\n## API\nkept\n")
    (tmp_path / "docs").mkdir()
    return tmp_path


def test_progression_pulls_numbers_from_summaries_and_marks_unscored_run_pending(project: Path):
    # Act
    text = "\n".join(make_results.progression_section(project))
    # Assert
    assert ("| A7-nomask | A7-B1 without observation masking | custom split (n = 6) | 0.500 (0.400–0.600) "
            "| 1.000 | 0.250 | 42 s | 3,700 MB |") in text
    assert "| A7-F2 | Deployed: no masking, no loop guard, schema + forced Submit on | pending |" in text


def test_progression_counts_rerun_flips_from_files(project: Path):
    # Arrange: P1 is [1, 1, 0, 0]; the rerun flips cases c1 and c2
    _run(project, "P1-t0", [1, 0, 1, 0])
    # Act
    note = make_results.rerun_note(project)
    # Assert
    assert note.endswith("an identical greedy rerun of P1 (P1-t0) flipped 2 of 4 cases.")


def test_progression_splits_dev150_baseline_into_dev50_and_new_cases(project: Path):
    # Act
    note = " ".join(make_results.dev50_subset_note(project))
    # Assert: A7-B1 hits c0 of c0..c3 (0.250) and c4 of c4..c5 (0.500)
    assert "On the 4 dev50 cases inside dev150, A7-B1 scores 0.250; on the 2 new cases it scores 0.500" in note


def test_dev50_ablations_are_paired_against_p1_with_a4_decision(project: Path):
    # Act
    rows = {r[0]: r for r in make_results.dev50_ablation_rows(project)}
    # Assert: removing masking gains 1 case (below the 2-case rule), removing schema loses 1
    assert rows["P1-nomask"][4:] == ["0 / 1", "+1", "1.000", "keep"]
    assert rows["P1-noschema"][4:] == ["1 / 0", "-1", "1.000", "keep"]
    assert rows["R3"][-1] == "baseline (not an ablation)"


def test_dev150_ablations_come_from_compare_files(project: Path):
    # Act
    rows = make_results.dev150_ablation_rows(project)
    # Assert
    assert rows == [["A7-nomask", "A7-B1", "0.500 (0.400–0.600)", "1.000", "0.950", "0 / 1", "+1", "1.000", "keep"]]


def test_abstention_table_reports_selective_accuracy_at_100_80_60(project: Path):
    # Act
    text = "\n".join(make_results.abstention_section(project))
    # Assert
    assert ("| A7-nomask | custom split (n = 6) | 0.333 (6 answered) | 0.400 (5 answered) "
            "| 0.500 (4 answered) | 0.210 (random 0.667) |") in text
    assert "In-sample caveat" in text


def test_final_exam_is_pending_without_scored_test150_runs(project: Path):
    # Act
    text = "\n".join(make_results.final_exam_section(project))
    # Assert
    assert "**Status: pending.**" in text


def test_final_exam_fills_paired_comparison_when_both_runs_are_scored(project: Path):
    # Arrange
    _run(project, "T150-R3", [1, 0, 0, 0], prefix="t", cats=["runtime", "runtime", "startup", "startup"])
    _run(project, "T150-F2", [1, 1, 1, 0], prefix="t", cats=["runtime", "runtime", "startup", "startup"])
    # Act
    text = "\n".join(make_results.final_exam_section(project))
    # Assert
    assert "| T150-F2 | After: deployed configuration A7-F2 (deterministic) | test150 (n = 4) | 0.750" in text
    assert "| 4 | 0 | 2 | +0.500 | 0.5000 |" in text
    assert "| startup | 2 | 0 | 1 | +1 |" in text
    assert "Frozen abstention score on T150-F2: pending." in text


def test_reference_parser_reads_only_experimental_results_tables():
    # Act
    ref = make_results.parse_reference(REFERENCE_README)
    # Assert
    assert set(ref) == {"OnlineBoutique", "TrainTicket"}
    assert ref["TrainTicket"] == [{"Model": "Big-Model", "CA": "0.61", "FA": "0.50", "JRA": "0.44", "ECR": "0.12"}]


def test_reference_section_adds_our_scored_runs_per_system(project: Path):
    # Act
    text = "\n".join(make_results.reference_section(project))
    # Assert
    assert "| Big-Model | 0.66 | 0.44 | 0.81 | 0.61 | 0.31 | 0.12 |" in text
    assert ("| **BugTrace A7-B1** (ours, Gemma 4 E4B Q4_0, custom split) "
            "| 0.38 | 0.25 | 0.50 | 0.40 | 0.20 | 0.10 |") in text
    assert "exclude code-defect cases" in text


def test_reference_section_explains_missing_benchmark_checkout(tmp_path: Path):
    # Act
    text = "\n".join(make_results.reference_section(tmp_path))
    # Assert
    assert "Unavailable" in text


def test_fill_markers_replaces_only_the_block_and_is_idempotent():
    # Arrange
    text = "a\n<!-- RESULTS:START -->\nold\n<!-- RESULTS:END -->\nb\n"
    # Act
    once = make_results.fill_markers(text, "new")
    twice = make_results.fill_markers(once, "new")
    # Assert
    assert once == "a\n<!-- RESULTS:START -->\nnew\n<!-- RESULTS:END -->\nb\n" and twice == once


def test_fill_markers_refuses_text_without_markers():
    # Act / Assert
    with pytest.raises(ValueError):
        make_results.fill_markers("no markers here", "new")


def test_main_writes_results_and_keeps_the_rest_of_the_readme(project: Path):
    # Act
    code = make_results.main(["--root", str(project)])
    # Assert
    results = (project / "docs" / "RESULTS.md").read_text(encoding="utf-8")
    readme = (project / "README.md").read_text(encoding="utf-8")
    assert code == 0
    assert results.startswith("# BugTrace results") and "## (e) Published reference" in results
    assert "old" not in readme and "## API\nkept" in readme
    assert "**Final exam (test150, run once): pending.**" in readme
    assert "answering only the 4 of 6 cases" in readme


def test_main_reports_missing_readme_markers(project: Path):
    # Arrange
    (project / "README.md").write_text("# No markers\n", encoding="utf-8")
    # Act
    code = make_results.main(["--root", str(project)])
    # Assert
    assert code == 1 and (project / "docs" / "RESULTS.md").exists()
