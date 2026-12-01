"""Read-only access to saved runs under a runs directory.

Layout (written by the runner):
    <runs_dir>/<run_id>/eval_summary.json      headline metrics (optional)
    <runs_dir>/<run_id>/run_info.json          model, arm, finished_at (optional)
    <runs_dir>/<run_id>/eval_details.json      per-case scores (optional)
    <runs_dir>/<run_id>/traces/<system>/<opaque_id>/<opaque_id>.json
    <runs_dir>/<run_id>/traces/<system>/<opaque_id>/case_stats.json

Every name that comes from a URL or from disk is checked against SAFE_ID and
every resolved path is checked to stay inside runs_dir.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from causaops_api.confidence import ConfidenceScorer

logger = logging.getLogger(__name__)

SAFE_ID_PATTERN = r"^[A-Za-z0-9_-]+$"
SAFE_ID = re.compile(SAFE_ID_PATTERN)
CORRECT_JRA = 1.0  # a case counts as correct when its joint root-cause accuracy is 1
RUN_MARKERS = ("eval_summary.json", "run_info.json", "eval_details.json", "traces")


class NotFoundError(Exception):
    """The run or case does not exist."""


class CorruptFileError(Exception):
    """A run file exists but cannot be parsed."""


@dataclass(frozen=True)
class RunStore:
    runs_dir: Path
    scorer: ConfidenceScorer | None = field(default=None, compare=False)

    # ---- runs -------------------------------------------------------------

    def list_runs(self) -> list[dict[str, Any]]:
        if not self.runs_dir.is_dir():
            return []
        runs = [
            self._run_summary(entry)
            for entry in sorted(self.runs_dir.iterdir(), key=lambda p: p.name)
            if entry.is_dir() and SAFE_ID.match(entry.name) and _looks_like_run(entry)
        ]
        return runs

    def _run_summary(self, run_dir: Path) -> dict[str, Any]:
        summary = self._read_optional(run_dir / "eval_summary.json") or {}
        info = self._read_optional(run_dir / "run_info.json") or {}
        return {
            "run_id": run_dir.name,
            "model": summary.get("model") or info.get("model"),
            "arm": summary.get("arm") or info.get("arm"),
            "n_cases": summary.get("n_cases", info.get("n_cases")),
            "finished_at": info.get("finished_at"),
            "has_eval": bool(summary),
            "has_traces": (run_dir / "traces").is_dir(),
            "metrics": summary.get("metrics", {}),
            "submit_rate": summary.get("submit_rate"),
            "valid_action_rate": summary.get("valid_action_rate"),
            "latency_s": summary.get("latency_s"),
        }

    # ---- cases ------------------------------------------------------------

    def list_cases(self, run_id: str) -> list[dict[str, Any]]:
        run_dir = self._run_dir(run_id)
        traces = self._trace_index(run_dir)
        details = self._read_optional(run_dir / "eval_details.json")
        if not isinstance(details, list):
            cases = [self._case_from_trace(oid, system) for oid, system in sorted(traces.items())]
        else:
            cases = [self._case_from_detail(d, traces) for d in details if _valid_detail(d)]
        return [{**case, "confidence": self._confidence(run_dir, case["opaque_id"], traces)} for case in cases]

    def get_case(self, run_id: str, opaque_id: str, include_prompts: bool = False) -> dict[str, Any]:
        _require_safe(opaque_id)
        run_dir = self._run_dir(run_id)
        traces = self._trace_index(run_dir)
        details = self._read_optional(run_dir / "eval_details.json")
        detail = _find_detail(details, opaque_id)
        if detail is None and opaque_id not in traces:
            raise NotFoundError(f"case {opaque_id} not found in run {run_id}")

        summary = (
            self._case_from_detail(detail, traces)
            if detail is not None
            else self._case_from_trace(opaque_id, traces[opaque_id])
        )
        trace, stats = None, None
        if opaque_id in traces:
            case_dir = self._inside(run_dir / "traces" / traces[opaque_id] / opaque_id)
            trace = _clean_trace(_read_json(case_dir / f"{opaque_id}.json"), include_prompts)
            stats = self._read_optional(case_dir / "case_stats.json")
        confidence = self._confidence(run_dir, opaque_id, traces)
        return {"run_id": run_id, **summary, "confidence": confidence, "case_stats": stats, "trace": trace}

    # ---- helpers ----------------------------------------------------------

    def _case_from_detail(self, detail: dict[str, Any], traces: dict[str, str]) -> dict[str, Any]:
        oid = detail["opaque_id"]
        source = detail.get("source")
        system = traces.get(oid) or (source.split("/", 1)[0] if isinstance(source, str) else None)
        evals = detail.get("eval") if isinstance(detail.get("eval"), dict) else None
        jra = evals.get("JRA") if evals else None
        return {
            "opaque_id": oid,
            "system": system,
            "source": source,
            "category": detail.get("difficulty_free_category"),
            "correct": None if jra is None else jra >= CORRECT_JRA,
            "has_trace": oid in traces,
            "prediction": detail.get("prediction"),
            "ground_truth": detail.get("ground_truth"),
            "eval": evals,
        }

    @staticmethod
    def _case_from_trace(opaque_id: str, system: str) -> dict[str, Any]:
        return {
            "opaque_id": opaque_id,
            "system": system,
            "source": None,
            "category": None,
            "correct": None,
            "has_trace": True,
            "prediction": None,
            "ground_truth": None,
            "eval": None,
        }

    def _confidence(self, run_dir: Path, opaque_id: str, traces: dict[str, str]) -> dict[str, Any] | None:
        """Verifier-based confidence for a case with a saved trace; None when unavailable."""
        system = traces.get(opaque_id)
        if self.scorer is None or system is None:
            return None
        case_dir = self._inside(run_dir / "traces" / system / opaque_id)
        return self.scorer.score(system, case_dir, opaque_id)

    def _run_dir(self, run_id: str) -> Path:
        _require_safe(run_id)
        run_dir = self._inside(self.runs_dir / run_id)
        if not run_dir.is_dir():
            raise NotFoundError(f"run {run_id} not found")
        return run_dir

    def _trace_index(self, run_dir: Path) -> dict[str, str]:
        """Map opaque_id -> system for every saved trace in the run."""
        traces_dir = run_dir / "traces"
        if not traces_dir.is_dir():
            return {}
        index: dict[str, str] = {}
        for system_dir in traces_dir.iterdir():
            if not (system_dir.is_dir() and SAFE_ID.match(system_dir.name)):
                continue
            for case_dir in system_dir.iterdir():
                name = case_dir.name
                if SAFE_ID.match(name) and (case_dir / f"{name}.json").is_file():
                    index[name] = system_dir.name
        return index

    def _inside(self, path: Path) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self.runs_dir.resolve()):
            raise NotFoundError("path escapes the runs directory")
        return resolved

    def _read_optional(self, path: Path) -> Any:
        if not path.is_file():
            return None
        try:
            return _read_json(path)
        except CorruptFileError:
            logger.warning("skipping unreadable file %s", path)
            return None


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise CorruptFileError(f"{path.name} is not valid JSON") from exc


def _looks_like_run(run_dir: Path) -> bool:
    """A run has a summary, run info or saved traces; skips folders like runs/logs."""
    return any((run_dir / marker).exists() for marker in RUN_MARKERS)


def _require_safe(name: str) -> None:
    if not SAFE_ID.match(name):
        raise NotFoundError("invalid id")


def _valid_detail(detail: Any) -> bool:
    return (
        isinstance(detail, dict)
        and isinstance(detail.get("opaque_id"), str)
        and SAFE_ID.match(detail["opaque_id"]) is not None
    )


def _find_detail(details: Any, opaque_id: str) -> dict[str, Any] | None:
    if not isinstance(details, list):
        return None
    for detail in details:
        if _valid_detail(detail) and detail["opaque_id"] == opaque_id:
            return detail
    return None


def _clean_trace(raw: Any, include_prompts: bool) -> dict[str, Any]:
    """Drop the per-step prompt (most of the file size) and parse final_answer."""
    if not isinstance(raw, dict):
        raise CorruptFileError("trace file is not a JSON object")
    steps = raw.get("steps")
    if not isinstance(steps, list):
        steps = []
    clean_steps = [
        {k: v for k, v in step.items() if include_prompts or k != "prompt"}
        for step in steps
        if isinstance(step, dict)
    ]
    return {
        **{k: v for k, v in raw.items() if k not in ("steps", "case_path")},
        "final_answer": _parse_maybe_json(raw.get("final_answer")),
        "steps": clean_steps,
    }


def _parse_maybe_json(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return value
