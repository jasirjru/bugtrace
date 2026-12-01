"""Per-case confidence: the Phase 2 evidence verifier plus the frozen abstention risk score.

The risk score is defined (and hashed) in scripts/abstention_offline.py:
    risk = number of CORE_FLAGS raised by the verifier + 1 if the Submit was forced
    risk 0 -> "confident", risk >= 1 -> "not sure"
This module repeats that formula so the API does not depend on scripts/.
tests/test_api_confidence.py checks it against abstention_offline.case_signals.

The verifier needs the benchmark's answer taxonomy, loaded from the Cloud-OpsBench
checkout exactly as scripts/verifier_offline.py does. Without the checkout (CI, the
Docker image) every case reports confidence = null.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

verifier: Any
try:  # the Docker image ships only causaops_api; the verifier is then unavailable
    from causaops_spike import verifier
except ImportError:  # pragma: no cover - exercised only in the slim image
    verifier = None

logger = logging.getLogger(__name__)

# Same tuple as scripts/verifier_offline.py CORE_FLAGS (checked by the parity test).
CORE_FLAGS = ("probe_on_rank1_object", "name_confusion", "out_of_split", "target_mismatch")
FORCED_REASON = "forced_submit"
CONFIDENT, NOT_SURE, NO_ANSWER = "confident", "not_sure", "no_answer"
MAX_CACHED_CASES = 20_000
TARGET_NOUNS = {"app": "an app", "node": "a node", "namespace": "a namespace"}


def risk_score(flags: dict[str, bool], stats: dict[str, Any]) -> int:
    """The frozen A7-F2 score: core verifier flags + 1 for a forced Submit."""
    return sum(bool(flags.get(f)) for f in CORE_FLAGS) + (1 if stats.get("forced_steps", 0) else 0)


def label_for(risk: int, answered: bool) -> str:
    if not answered:
        return NO_ANSWER
    return CONFIDENT if risk == 0 else NOT_SURE


# ---------------------------------------------------------------- plain-English reasons
def _ports(ports: list[int]) -> str:
    return ", ".join(str(p) for p in ports) if ports else "none seen"


def _probe_reason(report: dict) -> str:
    target = (report["taxonomy"].get("fault_object") or "").split("/", 1)[-1]
    bad = [p for p in report["probes"]
           if p["service"] == target and not p["succeeded"] and not p["counts_as_evidence"]]
    probe = next((p for p in bad if p["status"] == "invalid_port"), bad[0] if bad else None)
    if probe is None:
        return "Blamed a service whose only evidence was a connection probe that doesn't count."
    if probe["status"] == "invalid_port":
        return (f"Probed port {probe['port']} on {probe['service']}, a port the Service doesn't expose "
                f"(it exposes {_ports(probe['known_ports'])}), then blamed {probe['service']}.")
    return (f"Blamed {probe['service']} after a failed connection probe on port {probe['port']}, "
            "without first checking which ports the Service exposes.")


def _name_reason(report: dict) -> str:
    hit = report["name_confusions"][0]
    text = f"Looked up a pod by its service name '{hit['given_name']}' and got NotFound"
    return text + (f" (the real pod is {hit['resolved_pod']})." if hit["resolved_pod"] else ".")


def _split_reason(report: dict) -> str:
    rc = report["taxonomy"].get("root_cause")
    if report["taxonomy"]["status"] == "out_of_taxonomy":
        return f"Answered with root cause '{rc}', which is not on the benchmark's list of root causes."
    return f"Answered with root cause '{rc}', a code-defect cause, which this benchmark split leaves out."


def _target_reason(report: dict, taxonomy: Any) -> str:
    tax = report["taxonomy"]
    kind = taxonomy.root_causes.get(tax.get("root_cause"), "")
    target = TARGET_NOUNS.get(kind, "a different kind of object")
    return (f"Root cause '{tax.get('root_cause')}' applies to {target}, "
            f"but the answer blames '{tax.get('fault_object')}'.")


def explain(report: dict, taxonomy: Any, forced: bool) -> list[dict[str, str]]:
    """One plain-English sentence per point that counts towards the risk score."""
    flags = report["flags"]
    reasons = []
    if flags.get("probe_on_rank1_object"):
        reasons.append({"code": "probe_on_rank1_object", "text": _probe_reason(report)})
    if flags.get("name_confusion"):
        reasons.append({"code": "name_confusion", "text": _name_reason(report)})
    if flags.get("out_of_split"):
        reasons.append({"code": "out_of_split", "text": _split_reason(report)})
    if flags.get("target_mismatch"):
        reasons.append({"code": "target_mismatch", "text": _target_reason(report, taxonomy)})
    if forced:
        reasons.append({"code": FORCED_REASON,
                        "text": "Ran out of steps: the answer was forced, the agent did not choose to stop."})
    return reasons


# ---------------------------------------------------------------- scorer
@dataclass
class ConfidenceScorer:
    """Verifies saved traces on demand. Taxonomies and results are cached in memory."""

    bench_root: Path
    _taxonomies: dict[str, Any] = field(default_factory=dict, init=False, repr=False)
    _cache: dict[tuple, dict[str, Any] | None] = field(default_factory=dict, init=False, repr=False)

    @property
    def available(self) -> bool:
        return verifier is not None and self.bench_root.is_dir()

    def taxonomy(self, system: str) -> Any:
        if system not in self._taxonomies:
            try:
                self._taxonomies[system] = verifier.load_taxonomy(self.bench_root, system)
            except (OSError, ValueError, AttributeError, SyntaxError) as exc:
                logger.warning("no answer taxonomy for %s: %s", system, exc)
                self._taxonomies[system] = None
        return self._taxonomies[system]

    def score(self, system: str, case_dir: Path, opaque_id: str) -> dict[str, Any] | None:
        """Confidence for one saved case, or None when it cannot be computed."""
        if not self.available:
            return None
        trace_path, stats_path = case_dir / f"{opaque_id}.json", case_dir / "case_stats.json"
        key = (str(trace_path), _stamp(trace_path), _stamp(stats_path))
        if key not in self._cache:
            if len(self._cache) >= MAX_CACHED_CASES:
                self._cache.clear()
            self._cache[key] = self._compute(system, trace_path, stats_path)
        return self._cache[key]

    def _compute(self, system: str, trace_path: Path, stats_path: Path) -> dict[str, Any] | None:
        taxonomy = self.taxonomy(system)
        trace = _load_dict(trace_path)
        if taxonomy is None or trace is None:
            return None
        stats = _load_dict(stats_path) or {}
        report = verifier.verify_trace(trace, taxonomy, taxonomy.code_defect_causes()).as_dict()
        forced = bool(stats.get("forced_steps", 0))
        risk = risk_score(report["flags"], stats)
        answered = report["taxonomy"]["status"] != "no_submit"
        return {
            "label": label_for(risk, answered),
            "risk": risk,
            "forced_submit": forced,
            "reasons": explain(report, taxonomy, forced),
            "flags": report["flags"],
        }


def _stamp(path: Path) -> tuple[int, int] | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return st.st_mtime_ns, st.st_size


def _load_dict(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None
