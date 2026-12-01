"""Per-case confidence in the API: verifier flags + the frozen abstention risk score.

Uses tests/fixtures/runs and a stand-in taxonomy under tests/fixtures/bench, so it
needs no benchmark checkout. The parity tests pin the API's copy of the risk score to
scripts/abstention_offline.py, whose definition is frozen.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fastapi.testclient import TestClient  # noqa: E402

from causaops_api import confidence  # noqa: E402
from causaops_api.app import create_app  # noqa: E402

FIXTURE_RUNS = ROOT / "tests" / "fixtures" / "runs"
FIXTURE_BENCH = ROOT / "tests" / "fixtures" / "bench"
SVC_TABLE = (
    "NAME          TYPE        CLUSTER-IP      EXTERNAL-IP   PORT(S)    AGE\n"
    "cartservice   ClusterIP   10.68.1.10      <none>        7070/TCP   1m\n"
)


def _load_abstention():
    spec = importlib.util.spec_from_file_location("abstention_offline", ROOT / "scripts" / "abstention_offline.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _submit(root_cause: str, obj: str) -> str:
    preds = [{"rank": r, "fault_object": obj, "root_cause": root_cause} for r in (1, 2, 3)]
    return json.dumps({"key_evidence_summary": "see probes", "top_3_predictions": preds})


def _write_case(run_dir: Path, opaque_id: str, steps: list[dict], final_answer: str, forced_steps: int) -> None:
    case_dir = run_dir / "traces" / "boutique" / opaque_id
    case_dir.mkdir(parents=True)
    trace = {"case_id": opaque_id, "steps": steps, "final_answer": final_answer, "stop_reason": "submit"}
    (case_dir / f"{opaque_id}.json").write_text(json.dumps(trace), encoding="utf-8")
    stats = {"opaque_id": opaque_id, "steps": len(steps), "forced_steps": forced_steps}
    (case_dir / "case_stats.json").write_text(json.dumps(stats), encoding="utf-8")


def _step(i: int, action: str, args: dict, obs: str) -> dict:
    return {"step_id": i, "action_name": action, "action_input": args, "observation": obs}


@pytest.fixture()
def risky_runs(tmp_path: Path) -> Path:
    """One run with a not-sure case (bad port probe on the blamed service + forced Submit)."""
    run_dir = tmp_path / "risky"
    _write_case(run_dir, "risk000000002", [
        _step(1, "GetResources", {"resource_type": "services"}, SVC_TABLE),
        _step(2, "CheckServiceConnectivity", {"service_name": "cartservice", "port": 8080}, "Connection failed"),
    ], _submit("network_delay", "app/cartservice"), forced_steps=1)
    _write_case(run_dir, "wrongkind0001", [], _submit("network_delay", "node/worker-01"), forced_steps=0)
    return tmp_path


def _client(runs_dir: Path, bench: Path = FIXTURE_BENCH) -> TestClient:
    return TestClient(create_app(runs_dir=runs_dir, bench_dir=bench))


def test_case_detail_reports_confident_for_clean_trace():
    body = _client(FIXTURE_RUNS).get("/runs/demo-run/cases/aaaa11112222").json()

    conf = body["confidence"]
    assert conf["label"] == "confident"
    assert conf["risk"] == 0
    assert conf["reasons"] == []
    assert conf["forced_submit"] is False
    assert set(confidence.CORE_FLAGS) <= set(conf["flags"])


def test_case_without_parseable_submit_is_no_answer():
    body = _client(FIXTURE_RUNS).get("/runs/demo-run/cases/bbbb33334444").json()

    assert body["confidence"]["label"] == "no_answer"


def test_case_without_saved_trace_has_null_confidence():
    body = _client(FIXTURE_RUNS).get("/runs/demo-run/cases/cccc55556666").json()

    assert body["confidence"] is None


def test_case_list_carries_confidence_per_case():
    cases = {c["opaque_id"]: c for c in _client(FIXTURE_RUNS).get("/runs/demo-run/cases").json()}

    assert cases["aaaa11112222"]["confidence"]["label"] == "confident"
    assert cases["bbbb33334444"]["confidence"]["label"] == "no_answer"
    assert cases["cccc55556666"]["confidence"] is None


def test_bad_port_probe_and_forced_submit_make_case_not_sure(risky_runs):
    conf = _client(risky_runs).get("/runs/risky/cases/risk000000002").json()["confidence"]

    assert conf["label"] == "not_sure"
    assert conf["risk"] == 2
    assert [r["code"] for r in conf["reasons"]] == ["probe_on_rank1_object", "forced_submit"]
    assert "port 8080 on cartservice" in conf["reasons"][0]["text"]
    assert "doesn't expose (it exposes 7070)" in conf["reasons"][0]["text"]


def test_wrong_object_kind_is_explained_in_plain_english(risky_runs):
    conf = _client(risky_runs).get("/runs/risky/cases/wrongkind0001").json()["confidence"]

    assert conf["label"] == "not_sure"
    assert conf["reasons"] == [{
        "code": "target_mismatch",
        "text": "Root cause 'network_delay' applies to an app, but the answer blames 'node/worker-01'.",
    }]


def test_missing_benchmark_gives_null_confidence(tmp_path):
    body = _client(FIXTURE_RUNS, bench=tmp_path / "no-bench").get("/runs/demo-run/cases/aaaa11112222").json()

    assert body["confidence"] is None
    assert body["trace"] is not None


def test_results_refresh_when_trace_changes(risky_runs):
    client = _client(risky_runs)
    assert client.get("/runs/risky/cases/wrongkind0001").json()["confidence"]["risk"] == 1
    path = risky_runs / "risky" / "traces" / "boutique" / "wrongkind0001" / "wrongkind0001.json"
    trace = json.loads(path.read_text(encoding="utf-8"))
    trace["final_answer"] = _submit("network_delay", "app/cartservice") + " "

    path.write_text(json.dumps(trace), encoding="utf-8")

    assert client.get("/runs/risky/cases/wrongkind0001").json()["confidence"]["risk"] == 0


# ------------------------------------------------------------------ parity with the frozen score
def test_core_flags_match_offline_verifier_script():
    abstention = _load_abstention()

    assert confidence.CORE_FLAGS == abstention.CORE_FLAGS


def test_api_risk_equals_frozen_abstention_score(risky_runs):
    abstention = _load_abstention()
    run_dir = risky_runs / "risky"
    cases = _client(risky_runs).get("/runs/risky/cases").json()

    for case in cases:
        row = {"opaque_id": case["opaque_id"], "report": {"flags": case["confidence"]["flags"]}}
        frozen_risk, _ = abstention.case_signals(run_dir, row)
        assert case["confidence"]["risk"] == frozen_risk


@pytest.mark.parametrize("forced_steps", [0, 1, 3])
@pytest.mark.parametrize("raised", [(), ("name_confusion",), ("out_of_split", "target_mismatch"),
                                    ("unsupported_claim",), confidence.CORE_FLAGS])
def test_risk_formula_matches_abstention_for_flag_combinations(tmp_path, raised, forced_steps):
    abstention = _load_abstention()
    case_dir = tmp_path / "traces" / "boutique" / "c1"
    case_dir.mkdir(parents=True)
    stats = {"forced_steps": forced_steps, "steps": 5}
    (case_dir / "case_stats.json").write_text(json.dumps(stats), encoding="utf-8")
    flags = {f: f in raised for f in (*confidence.CORE_FLAGS, "unsupported_claim")}

    frozen_risk, _ = abstention.case_signals(tmp_path, {"opaque_id": "c1", "report": {"flags": flags}})

    assert confidence.risk_score(flags, stats) == frozen_risk


def test_viewer_has_confidence_badges_and_not_sure_filter():
    html = _client(FIXTURE_RUNS).get("/").text

    assert 'id="unsureOnly"' in html
    assert "Show only not-sure cases" in html
    assert "Not sure" in html and "Confident" in html
