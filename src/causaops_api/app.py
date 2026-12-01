"""FastAPI app: browse saved CausaOps runs and traces, plus the trace viewer page.

Run locally (from the repo root):
    uvicorn --app-dir src causaops_api.app:app --port 8000

CAUSAOPS_RUNS_DIR overrides the runs folder (default: <repo>/runs).
CAUSAOPS_BENCH_DIR overrides the Cloud-OpsBench checkout used for the verifier's answer
taxonomy (default: <repo>/external/Cloud-OpsBench). Without it, case confidence is null.
"""
from __future__ import annotations

import logging
import os
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any, Literal, TypeVar

from fastapi import FastAPI, HTTPException, Query
from fastapi import Path as PathParam
from fastapi.responses import FileResponse
from pydantic import BaseModel

from causaops_api.confidence import ConfidenceScorer
from causaops_api.store import (
    SAFE_ID_PATTERN,
    CorruptFileError,
    NotFoundError,
    RunStore,
)

logger = logging.getLogger(__name__)
T = TypeVar("T")

REPO_ROOT = Path(__file__).resolve().parents[2]
VIEWER_HTML = Path(__file__).resolve().parent / "static" / "index.html"
NOT_WIRED_MESSAGE = (
    "Live investigation is not wired yet: this build only serves saved runs. "
    "Use GET /runs and the viewer at / to browse existing traces."
)

RunId = Annotated[str, PathParam(pattern=SAFE_ID_PATTERN, max_length=128)]
OpaqueId = Annotated[str, PathParam(pattern=SAFE_ID_PATTERN, max_length=128)]


class Health(BaseModel):
    status: str
    runs_dir_exists: bool
    live_agent: bool


class RunSummary(BaseModel):
    run_id: str
    model: str | None
    arm: str | None
    n_cases: int | None
    finished_at: str | None
    has_eval: bool
    has_traces: bool
    metrics: dict[str, float]
    submit_rate: float | None
    valid_action_rate: float | None
    latency_s: dict[str, float] | None


class ConfidenceReason(BaseModel):
    code: str
    text: str


class Confidence(BaseModel):
    """Frozen abstention score: risk 0 = confident, risk >= 1 = not sure (see confidence.py)."""

    label: Literal["confident", "not_sure", "no_answer"]
    risk: int
    forced_submit: bool
    reasons: list[ConfidenceReason]
    flags: dict[str, bool]


class CaseSummary(BaseModel):
    opaque_id: str
    system: str | None
    source: str | None
    category: str | None
    correct: bool | None
    has_trace: bool
    prediction: dict[str, Any] | None
    ground_truth: dict[str, Any] | None
    eval: dict[str, Any] | None
    confidence: Confidence | None = None


class CaseDetail(CaseSummary):
    run_id: str
    case_stats: dict[str, Any] | None
    trace: dict[str, Any] | None


class InvestigateRequest(BaseModel):
    question: str


def default_runs_dir() -> Path:
    return Path(os.environ.get("CAUSAOPS_RUNS_DIR", REPO_ROOT / "runs"))


def default_bench_dir() -> Path:
    return Path(os.environ.get("CAUSAOPS_BENCH_DIR", REPO_ROOT / "external" / "Cloud-OpsBench"))


def create_app(runs_dir: Path | None = None, bench_dir: Path | None = None) -> FastAPI:
    scorer = ConfidenceScorer((bench_dir or default_bench_dir()).resolve())
    store = RunStore((runs_dir or default_runs_dir()).resolve(), scorer)
    app = FastAPI(
        title="CausaOps",
        description="Read-only browser for CausaOps root-cause-analysis runs.",
        version="0.1.0",
    )

    @app.get("/health", response_model=Health)
    def health() -> Health:
        return Health(status="ok", runs_dir_exists=store.runs_dir.is_dir(), live_agent=False)

    @app.get("/runs", response_model=list[RunSummary])
    def list_runs() -> list[dict[str, Any]]:
        return store.list_runs()

    @app.get("/runs/{run_id}/cases", response_model=list[CaseSummary])
    def list_cases(run_id: RunId) -> list[dict[str, Any]]:
        return _guard(lambda: store.list_cases(run_id))

    @app.get("/runs/{run_id}/cases/{opaque_id}", response_model=CaseDetail)
    def get_case(
        run_id: RunId,
        opaque_id: OpaqueId,
        include_prompts: Annotated[bool, Query(description="Include the full per-step prompt")] = False,
    ) -> dict[str, Any]:
        return _guard(lambda: store.get_case(run_id, opaque_id, include_prompts))

    @app.post("/investigate", status_code=501)
    def investigate(_: InvestigateRequest) -> None:
        raise HTTPException(status_code=501, detail=NOT_WIRED_MESSAGE)

    @app.get("/", include_in_schema=False)
    def viewer() -> FileResponse:
        return FileResponse(VIEWER_HTML, media_type="text/html")

    return app


def _guard(fn: Callable[[], T]) -> T:
    """Map store errors to HTTP errors without leaking file paths."""
    try:
        return fn()
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except CorruptFileError as exc:
        logger.error("corrupt run file: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


app = create_app()
