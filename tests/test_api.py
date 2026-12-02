"""Tests for the read-only CausaOps API and trace viewer (no model, no GPU).

Uses the tiny fixture under tests/fixtures/runs, never the real runs/ folder.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fastapi.testclient import TestClient  # noqa: E402

from causaops_api.app import create_app  # noqa: E402

FIXTURE_RUNS = ROOT / "tests" / "fixtures" / "runs"
FIXTURE_BENCH = ROOT / "tests" / "fixtures" / "bench"


@pytest.fixture(autouse=True)
def _fixture_benchmark(monkeypatch):
    """Same answer taxonomy with or without a local benchmark checkout."""
    monkeypatch.setenv("CAUSAOPS_BENCH_DIR", str(FIXTURE_BENCH))


@pytest.fixture()
def client() -> TestClient:
    return TestClient(create_app(runs_dir=FIXTURE_RUNS))


def test_health_reports_ok_and_runs_dir_present(client):
    resp = client.get("/health")

    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
    assert resp.json()["runs_dir_exists"] is True


def test_health_flags_missing_runs_dir(tmp_path):
    client = TestClient(create_app(runs_dir=tmp_path / "nope"))

    resp = client.get("/health")

    assert resp.status_code == 200
    assert resp.json()["runs_dir_exists"] is False


def test_list_runs_returns_headline_metrics(client):
    resp = client.get("/runs")

    assert resp.status_code == 200
    runs = {r["run_id"]: r for r in resp.json()}
    assert set(runs) == {"demo-run", "summary-only"}
    demo = runs["demo-run"]
    assert demo["has_eval"] is True
    assert demo["model"] == "gemma-4-e4b"
    assert demo["metrics"]["JRA"] == pytest.approx(0.333)
    assert demo["submit_rate"] == 1.0
    assert demo["finished_at"] == "2026-12-01T03:33:10"


def test_list_runs_handles_run_without_eval_summary(client):
    runs = {r["run_id"]: r for r in client.get("/runs").json()}

    only = runs["summary-only"]
    assert only["has_eval"] is False
    assert only["metrics"] == {}
    assert only["model"] == "qwen3-8b"


def test_list_runs_ignores_loose_files_bad_names_and_non_run_dirs(tmp_path):
    (tmp_path / "loose.json").write_text("{}", encoding="utf-8")
    (tmp_path / "bad.name").mkdir()
    (tmp_path / "bad.name" / "run_info.json").write_text("{}", encoding="utf-8")
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs" / "R1.log").write_text("log", encoding="utf-8")
    (tmp_path / "ok-run" / "traces").mkdir(parents=True)
    client = TestClient(create_app(runs_dir=tmp_path))

    ids = [r["run_id"] for r in client.get("/runs").json()]

    assert ids == ["ok-run"]


def test_list_cases_marks_correct_and_wrong(client):
    resp = client.get("/runs/demo-run/cases")

    assert resp.status_code == 200
    cases = {c["opaque_id"]: c for c in resp.json()}
    assert cases["aaaa11112222"]["correct"] is True
    assert cases["aaaa11112222"]["system"] == "boutique"
    assert cases["aaaa11112222"]["has_trace"] is True
    assert cases["bbbb33334444"]["correct"] is False
    assert cases["bbbb33334444"]["system"] == "trainticket"
    assert cases["cccc55556666"]["has_trace"] is False


def test_list_cases_for_unknown_run_is_404(client):
    resp = client.get("/runs/no-such-run/cases")

    assert resp.status_code == 404


def test_list_cases_falls_back_to_traces_when_no_eval(tmp_path):
    case_dir = tmp_path / "raw" / "traces" / "boutique" / "dddd77778888"
    case_dir.mkdir(parents=True)
    (case_dir / "dddd77778888.json").write_text('{"steps": []}', encoding="utf-8")
    client = TestClient(create_app(runs_dir=tmp_path))

    cases = client.get("/runs/raw/cases").json()

    assert cases[0].pop("confidence")["label"] == "no_answer"
    assert cases == [
        {
            "opaque_id": "dddd77778888",
            "system": "boutique",
            "source": None,
            "category": None,
            "correct": None,
            "has_trace": True,
            "prediction": None,
            "ground_truth": None,
            "eval": None,
        }
    ]


def test_get_case_returns_trace_without_prompts_by_default(client):
    resp = client.get("/runs/demo-run/cases/aaaa11112222")

    assert resp.status_code == 200
    body = resp.json()
    assert body["system"] == "boutique"
    assert body["correct"] is True
    assert body["case_stats"]["steps"] == 2
    trace = body["trace"]
    assert trace["stop_reason"] == "submit"
    assert [s["action_name"] for s in trace["steps"]] == ["GetResources", "Submit"]
    assert all("prompt" not in s for s in trace["steps"])
    assert trace["final_answer"]["top_3_predictions"][0]["root_cause"] == "image_registry_dns_failure"


def test_get_case_can_include_prompts(client):
    resp = client.get("/runs/demo-run/cases/aaaa11112222", params={"include_prompts": True})

    assert resp.status_code == 200
    assert resp.json()["trace"]["steps"][0]["prompt"].startswith("SYSTEM PROMPT")


def test_get_case_keeps_unparseable_final_answer_as_text(client):
    body = client.get("/runs/demo-run/cases/bbbb33334444").json()

    assert body["trace"]["final_answer"] == "not json at all"


def test_get_case_with_eval_but_no_trace_returns_null_trace(client):
    resp = client.get("/runs/demo-run/cases/cccc55556666")

    assert resp.status_code == 200
    assert resp.json()["trace"] is None
    assert resp.json()["correct"] is False


def test_get_unknown_case_is_404(client):
    resp = client.get("/runs/demo-run/cases/ffff00000000")

    assert resp.status_code == 404


def test_corrupt_trace_returns_clear_500(tmp_path):
    case_dir = tmp_path / "broken" / "traces" / "boutique" / "eeee99990000"
    case_dir.mkdir(parents=True)
    (case_dir / "eeee99990000.json").write_text("{not json", encoding="utf-8")
    client = TestClient(create_app(runs_dir=tmp_path), raise_server_exceptions=False)

    resp = client.get("/runs/broken/cases/eeee99990000")

    assert resp.status_code == 500
    assert "not valid JSON" in resp.json()["detail"]


@pytest.mark.parametrize(
    "url",
    [
        "/runs/bad.id/cases",
        "/runs/demo-run/cases/bad.id",
        "/runs/demo%20run/cases",
    ],
)
def test_invalid_ids_are_rejected(client, url):
    resp = client.get(url)

    assert resp.status_code == 422


@pytest.mark.parametrize(
    "url",
    [
        "/runs/..%2F..%2Fsrc/cases",
        "/runs/%2E%2E/cases",
        "/runs/demo-run/cases/..%2F..%2Feval_summary",
        "/runs/demo-run/cases/aaaa%2F..%2F..",
    ],
)
def test_traversal_attempts_never_return_data(client, url):
    resp = client.get(url)

    assert resp.status_code in (404, 422)


def test_investigate_is_not_implemented_yet(client):
    resp = client.post("/investigate", json={"question": "why is it down?"})

    assert resp.status_code == 501
    assert "not wired" in resp.json()["detail"]


def test_viewer_page_is_served(client):
    resp = client.get("/")

    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/html")
    assert "BugTrace" in resp.text
    assert 'name="viewport"' in resp.text
