"""Phase 2 evidence verifier: deterministic checks over a recorded agent trace.

Pure and offline. It reads only what the agent saw (tool calls and observations) plus
the benchmark's public output contract. It never reads labels.

Rules (build plan step 2.1 / 2.2):
1. Port validity (B2): a CheckServiceConnectivity result counts as evidence only if its
   port is in the Service spec seen *earlier* in the trace.
2. Pod-vs-service names (B6): a bare service name passed where a pod name is required
   and answered with NotFound.
3. Taxonomy (B5): the Submit root cause must be in List A of `build_expected_output`.
4. Unsupported claims (S4): tools, quotes, Kubernetes reason tokens and ports cited in
   `key_evidence_summary` that the trace does not contain.
"""
from __future__ import annotations

import ast
import importlib.util
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PROBE_TOOL = "CheckServiceConnectivity"
POD_TYPES = frozenset({"pod", "pods", "po"})
SERVICE_TYPES = frozenset({"service", "services", "svc"})
SYSTEM_ALIASES = {"trainticket": "train-ticket"}
CODE_DEFECT_PREFIX = "code_"
MIN_QUOTE_CHARS = 4

_PORT_SPEC = re.compile(r"^(\d+)(?::\d+)?/(?:TCP|UDP|SCTP)$")
_DESCRIBE_PORT = re.compile(r"(?m)^Port:\s+(?:\S+\s+)?(\d+)/(?:TCP|UDP|SCTP)")
_YAML_PORT = re.compile(r'(?m)^\s*(?:-\s+)?port:\s*"?(\d+)')
_YAML_NAME = re.compile(r"(?ms)^metadata:\s*\n(?:\s+.*\n)*?\s+name:\s*(\S+)")
_TAXONOMY_LINE = re.compile(r"(?m)^-\s+([a-z0-9_]+)\s+\(Requires Target:\s*([A-Za-z]+)\)")
_LIST_B_LINE = re.compile(r"(?m)^-\s+(Nodes|APP|Namespaces):\s*(\[.*\])\s*$")
_NOT_FOUND = re.compile(r"notfound|not found", re.IGNORECASE)
_QUOTE = re.compile(r"`([^`]+)`|\"([^\"]+)\"|(?<![A-Za-z0-9])'([^']+?)'(?![A-Za-z0-9])")
_PORT_CLAIM = re.compile(r"\bports?\s+(\d{2,5})\b|\b(\d{2,5})/(?:TCP|UDP)\b", re.IGNORECASE)

# Kubernetes status / event reasons a summary may cite as observed fact.
K8S_REASON_TOKENS = (
    "CrashLoopBackOff", "ErrImagePull", "ImagePullBackOff", "InvalidImageName", "OOMKilled",
    "CreateContainerConfigError", "CreateContainerError", "RunContainerError",
    "ContainerCreating", "PodInitializing", "FailedScheduling", "FailedMount",
    "FailedAttachVolume", "FailedCreate", "FailedBinding", "ProvisioningFailed", "Evicted",
    "Unhealthy", "BackOff", "NodeNotReady", "NotReady", "DiskPressure", "MemoryPressure",
    "PIDPressure", "NetworkUnavailable", "NoSchedule", "NoExecute", "Pending", "Terminating",
)
_TOKEN_RE = re.compile(r"\b(" + "|".join(sorted(K8S_REASON_TOKENS, key=len, reverse=True)) + r")\b")

# Words in a summary that cite a kind of tool output, and the tools that produce it.
TOOL_FAMILIES: dict[str, tuple[str, frozenset[str]]] = {
    "logs": (r"\blogs?\b", frozenset({"GetErrorLogs", "GetRecentLogs"})),
    "alerts": (r"\balerts?\b|\bmetrics?\b", frozenset({"GetAlerts"})),
    "connectivity": (r"\bconnectivity\b|\bconnection (?:check|test|probe)s?\b",
                     frozenset({PROBE_TOOL})),
    "yaml": (r"\byaml\b", frozenset({"GetAppYAML"})),
    "source_code": (r"\bsource code\b", frozenset({"GetSourceCode", "ListCodeFiles"})),
    "events": (r"\bevents?\b", frozenset({"DescribeResource", "GetResources"})),
    "cluster_config": (r"\bcluster configuration\b", frozenset({"GetClusterConfiguration"})),
    "dependencies": (r"\bdependency (?:graph|map)\b|\bservice dependencies\b",
                     frozenset({"GetServiceDependencies"})),
}
KNOWN_TOOLS = frozenset({
    "GetResources", "DescribeResource", "GetAppYAML", "GetRecentLogs", "GetErrorLogs",
    "ListCodeFiles", "GetSourceCode", PROBE_TOOL, "GetServiceDependencies",
    "CheckNodeServiceStatus", "GetClusterConfiguration", "GetAlerts",
})


# ---------------------------------------------------------------- trace access
@dataclass(frozen=True)
class Step:
    step_id: int
    action: str
    args: dict[str, Any]
    observation: str


def load_steps(trace: dict) -> list[Step]:
    """Tool steps in order, with arguments normalised to a dict."""
    steps = []
    for raw in trace.get("steps", []):
        args = raw.get("action_input")
        steps.append(Step(
            step_id=int(raw.get("step_id", len(steps) + 1)),
            action=str(raw.get("action_name") or ""),
            args=args if isinstance(args, dict) else {},
            observation=str(raw.get("observation") or ""),
        ))
    return steps


def parse_submission(trace: dict) -> dict | None:
    """The submitted answer as a dict, or None when there is no parseable Submit."""
    final = trace.get("final_answer")
    if isinstance(final, dict):
        return final
    if not isinstance(final, str):
        return None
    try:
        parsed = json.loads(final)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def rank1_prediction(submission: dict | None) -> dict | None:
    if not submission:
        return None
    preds = submission.get("top_3_predictions")
    if not isinstance(preds, list) or not preds:
        return None
    ranked = [p for p in preds if isinstance(p, dict)]
    ranked.sort(key=lambda p: p.get("rank", 99) if isinstance(p.get("rank"), int) else 99)
    return ranked[0] if ranked else None


def _resource_type(args: dict) -> str:
    return str(args.get("resource_type") or "").strip().lower()


# ---------------------------------------------------------------- rule 1: port validity
def _ports_from_table(observation: str) -> dict[str, set[int]]:
    lines = observation.splitlines()
    if not lines or "PORT(S)" not in lines[0]:
        return {}
    found: dict[str, set[int]] = {}
    for line in lines[1:]:
        cols = line.split()
        if not cols:
            continue
        ports = set()
        for col in cols[1:]:
            parts = [_PORT_SPEC.match(p) for p in col.split(",")]
            if parts and all(parts):
                ports.update(int(m.group(1)) for m in parts if m)
        if ports:
            found[cols[0]] = ports
    return found


def _ports_from_describe(args: dict, observation: str) -> dict[str, set[int]]:
    name_match = re.search(r"(?m)^Name:\s+(\S+)", observation)
    name = name_match.group(1) if name_match else str(args.get("name") or "")
    ports = {int(p) for p in _DESCRIBE_PORT.findall(observation)}
    return {name: ports} if name and ports else {}


def _ports_from_yaml(observation: str) -> dict[str, set[int]]:
    found: dict[str, set[int]] = {}
    for doc in re.split(r"(?m)^---\s*$", observation):
        if not re.search(r"(?m)^kind:\s*Service\s*$", doc):
            continue
        name_match = _YAML_NAME.search(doc)
        ports = {int(p) for p in _YAML_PORT.findall(doc)}
        if name_match and ports:
            found.setdefault(name_match.group(1).strip("\"'"), set()).update(ports)
    return found


def service_ports_from_step(action: str, args: dict, observation: str) -> dict[str, set[int]]:
    """Service name -> service ports declared in one tool observation."""
    if action == "GetResources" and _resource_type(args) in SERVICE_TYPES:
        return _ports_from_table(observation)
    if action == "DescribeResource" and _resource_type(args) in SERVICE_TYPES:
        return _ports_from_describe(args, observation)
    if action == "GetAppYAML":
        return _ports_from_yaml(observation)
    return {}


@dataclass(frozen=True)
class ProbeCheck:
    step_id: int
    service: str
    port: int | None
    succeeded: bool
    status: str  # valid | invalid_port | unverified
    known_ports: tuple[int, ...] = ()

    @property
    def counts_as_evidence(self) -> bool:
        return self.status == "valid"


def _as_port(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def check_probe_ports(trace: dict) -> list[ProbeCheck]:
    """Classify every connectivity probe against the Service ports seen before it."""
    known: dict[str, set[int]] = {}
    checks = []
    for st in load_steps(trace):
        if st.action == PROBE_TOOL:
            service = str(st.args.get("service_name") or "")
            port = _as_port(st.args.get("port"))
            spec = known.get(service)
            if spec is None or port is None:
                status = "unverified"
            else:
                status = "valid" if port in spec else "invalid_port"
            checks.append(ProbeCheck(
                step_id=st.step_id, service=service, port=port,
                succeeded="succeeded" in st.observation.lower(),
                status=status, known_ports=tuple(sorted(spec or ())),
            ))
        for name, ports in service_ports_from_step(st.action, st.args, st.observation).items():
            known.setdefault(name, set()).update(ports)
    return checks


# ---------------------------------------------------------------- rule 2: pod vs service name
@dataclass(frozen=True)
class NameConfusion:
    step_id: int
    action: str
    given_name: str
    resolved_pod: str | None


def _resolve_pod(name: str, earlier_text: str) -> str | None:
    pattern = re.compile(rf"(?<![\w-]){re.escape(name)}-[a-z0-9]{{6,10}}-[a-z0-9]{{5}}(?![\w-])")
    match = pattern.search(earlier_text)
    return match.group(0) if match else None


def find_name_confusions(trace: dict, app_names: set[str] | frozenset[str]) -> list[NameConfusion]:
    """Steps that asked for a pod by its bare service name and got NotFound."""
    hits = []
    seen_text: list[str] = []
    for st in load_steps(trace):
        name = str(st.args.get("name") or "")
        is_pod_lookup = st.action in ("DescribeResource", "GetResources") and _resource_type(st.args) in POD_TYPES
        if is_pod_lookup and name in app_names and _NOT_FOUND.search(st.observation):
            hits.append(NameConfusion(st.step_id, st.action, name, _resolve_pod(name, "\n".join(seen_text))))
        seen_text.append(st.observation)
    return hits


# ---------------------------------------------------------------- rule 3: taxonomy
@dataclass(frozen=True)
class Taxonomy:
    root_causes: dict[str, str]  # root cause -> required target kind (node / app / namespace)
    apps: frozenset[str] = frozenset()
    nodes: frozenset[str] = frozenset()
    namespaces: frozenset[str] = frozenset()

    def code_defect_causes(self) -> frozenset[str]:
        return frozenset(rc for rc in self.root_causes if rc.startswith(CODE_DEFECT_PREFIX))


def parse_taxonomy(expected_output: str) -> Taxonomy:
    """Read List A (root causes + target kind) and List B (names) from the contract text."""
    causes = {rc: kind.lower() for rc, kind in _TAXONOMY_LINE.findall(expected_output)}
    if not causes:
        raise ValueError("no '(Requires Target: ...)' lines found in expected output")
    lists = {key: frozenset(ast.literal_eval(value)) for key, value in _LIST_B_LINE.findall(expected_output)}
    return Taxonomy(causes, lists.get("APP", frozenset()), lists.get("Nodes", frozenset()),
                    lists.get("Namespaces", frozenset()))


def load_taxonomy(bench_root: Path, system: str) -> Taxonomy:
    """Taxonomy from the reference agent's `build_expected_output` (contracts.py has no imports)."""
    path = Path(bench_root) / "agents" / "cloudops_agent" / "runtime" / "contracts.py"
    spec = importlib.util.spec_from_file_location("_cloudops_contracts", path)
    if spec is None or spec.loader is None:
        raise FileNotFoundError(f"cannot load reference contracts from {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return parse_taxonomy(module.build_expected_output(SYSTEM_ALIASES.get(system, system)))


@dataclass(frozen=True)
class TaxonomyCheck:
    status: str  # ok | out_of_taxonomy | excluded_from_split | target_mismatch | no_submit
    root_cause: str | None = None
    fault_object: str | None = None


def check_taxonomy(prediction: dict | None, taxonomy: Taxonomy,
                   excluded: frozenset[str] = frozenset()) -> TaxonomyCheck:
    """Is the rank-1 root cause in List A, allowed in this split, and on the right object kind?"""
    if not prediction:
        return TaxonomyCheck("no_submit")
    rc = str(prediction.get("root_cause") or "")
    obj = str(prediction.get("fault_object") or "")
    if rc not in taxonomy.root_causes:
        status = "out_of_taxonomy"
    elif rc in excluded:
        status = "excluded_from_split"
    elif obj.split("/", 1)[0].strip().lower() != taxonomy.root_causes[rc]:
        status = "target_mismatch"
    else:
        status = "ok"
    return TaxonomyCheck(status, rc, obj)


# ---------------------------------------------------------------- rule 4: unsupported claims
@dataclass(frozen=True)
class Claim:
    kind: str  # tool | quote | token | port
    text: str


def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


def _trace_corpus(trace: dict, steps: list[Step]) -> str:
    parts = [str(trace.get("question") or "")]
    for st in steps:
        parts.append(st.observation)
        parts.append(json.dumps(st.args, ensure_ascii=False))
    return "\n".join(parts)


def _tool_claims(summary: str, called: set[str]) -> list[Claim]:
    claims = [Claim("tool", t) for t in sorted(KNOWN_TOOLS) if t in summary and t not in called]
    lowered = summary.lower()
    for family, (pattern, tools) in TOOL_FAMILIES.items():
        if re.search(pattern, lowered) and not tools & called:
            claims.append(Claim("tool", family))
    return claims


def _quote_claims(summary: str, corpus_norm: str) -> list[Claim]:
    claims = []
    for groups in _QUOTE.findall(summary):
        quote = next(g for g in groups if g)
        pieces = [_normalise(p).strip(" .,;:") for p in re.split(r"\.\.\.|…", quote)]
        pieces = [p for p in pieces if len(p) >= MIN_QUOTE_CHARS]
        if pieces and not all(p in corpus_norm for p in pieces):
            claims.append(Claim("quote", quote))
    return claims


def find_unsupported_claims(trace: dict) -> list[Claim]:
    """Citations in key_evidence_summary with no matching tool call or observation text."""
    summary = str((parse_submission(trace) or {}).get("key_evidence_summary") or "")
    if not summary:
        return []
    steps = load_steps(trace)
    corpus = _trace_corpus(trace, steps)
    corpus_norm = _normalise(corpus)
    claims = _tool_claims(summary, {st.action for st in steps})
    claims += _quote_claims(summary, corpus_norm)
    claims += [Claim("token", tok) for tok in dict.fromkeys(_TOKEN_RE.findall(summary)) if tok not in corpus]
    ports = dict.fromkeys(a or b for a, b in _PORT_CLAIM.findall(summary))
    claims += [Claim("port", p) for p in ports if not re.search(rf"(?<!\d){p}(?!\d)", corpus)]
    return list(dict.fromkeys(claims))


# ---------------------------------------------------------------- report
@dataclass(frozen=True)
class VerifierReport:
    case_id: str
    probes: list[ProbeCheck]
    name_confusions: list[NameConfusion]
    taxonomy: TaxonomyCheck
    unsupported: list[Claim]
    flags: dict[str, bool] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "case_id": self.case_id,
            "flags": dict(self.flags),
            "probes": [{**p.__dict__, "counts_as_evidence": p.counts_as_evidence} for p in self.probes],
            "name_confusions": [n.__dict__ for n in self.name_confusions],
            "taxonomy": dict(self.taxonomy.__dict__),
            "unsupported": [c.__dict__ for c in self.unsupported],
        }


def _object_name(fault_object: str | None) -> str:
    return (fault_object or "").split("/", 1)[-1]


def verify_trace(trace: dict, taxonomy: Taxonomy, excluded: frozenset[str] = frozenset()) -> VerifierReport:
    """Run all four rules on one trace and summarise them as boolean flags."""
    submission = parse_submission(trace)
    pred = rank1_prediction(submission)
    probes = check_probe_ports(trace)
    app_names = set(taxonomy.apps)
    for st in load_steps(trace):
        if _resource_type(st.args) in SERVICE_TYPES:
            app_names.update(service_ports_from_step(st.action, st.args, st.observation))
    confusions = find_name_confusions(trace, app_names)
    tax = check_taxonomy(pred, taxonomy, excluded)
    claims = find_unsupported_claims(trace)
    failed_noncounting = [p for p in probes if not p.succeeded and not p.counts_as_evidence]
    target = _object_name(pred.get("fault_object") if pred else None)
    flags = {
        "port_invalid_failed_probe": any(p.status == "invalid_port" for p in failed_noncounting),
        "port_noncounting_failed_probe": bool(failed_noncounting),
        "probe_on_rank1_object": any(p.service == target for p in failed_noncounting),
        "name_confusion": bool(confusions),
        "out_of_taxonomy": tax.status == "out_of_taxonomy",
        "out_of_split": tax.status in ("out_of_taxonomy", "excluded_from_split"),
        "target_mismatch": tax.status == "target_mismatch",
        "unsupported_claim": bool(claims),
    }
    return VerifierReport(str(trace.get("case_id") or ""), probes, confusions, tax, claims, flags)
