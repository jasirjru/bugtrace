"""Unit tests for the Phase 2 evidence verifier (pure, offline; no model server)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import verifier_offline  # noqa: E402
from causaops_spike import verifier  # noqa: E402

BENCH = ROOT / "external" / "Cloud-OpsBench"

SVC_TABLE = (
    "NAME                    TYPE        CLUSTER-IP      EXTERNAL-IP   PORT(S)        AGE\n"
    "adservice               ClusterIP   10.68.232.54    <none>        9555/TCP       95s\n"
    "frontend-external       NodePort    10.68.209.118   <none>        80:30080/TCP   94s\n"
    "multi                   ClusterIP   10.68.1.1       <none>        80/TCP,443/TCP 94s\n"
)
DESCRIBE_SVC = (
    "Name:                     redis-cart\nNamespace:                boutique\n"
    "Port:                     tcp-redis  6379/TCP\nTargetPort:               6379/TCP\n"
)
APP_YAML = (
    "apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: cartservice\nspec:\n"
    "  template:\n    spec:\n      containers:\n      - name: server\n        ports:\n"
    "        - containerPort: 7071\n---\napiVersion: v1\nkind: Service\nmetadata:\n"
    "  name: cartservice\nspec:\n  ports:\n  - name: grpc\n    port: 7070\n    targetPort: 7071\n"
)
PODS_TABLE = (
    "NAME                                     READY   STATUS             RESTARTS   AGE\n"
    "adservice-84dbdf99d-ctsnz                1/1     Running            0          33s\n"
    "redis-cart-7cfcd8578b-pbb9c              0/1     ErrImagePull       0          33s\n"
)


def step(i: int, action: str, args: dict | None = None, obs: str = "", action_type: str = "tool") -> dict:
    return {"step_id": i, "action_type": action_type, "action_name": action,
            "action_input": args or {}, "observation": obs, "error": None}


def submit(summary: str, root_cause: str = "pod_cpu_overload", obj: str = "app/adservice") -> str:
    preds = [{"rank": r, "fault_object": obj, "root_cause": root_cause} for r in (1, 2, 3)]
    return json.dumps({"key_evidence_summary": summary, "top_3_predictions": preds})


def trace(steps: list[dict], final_answer: str | None = None) -> dict:
    return {"case_id": "x", "system_name": "boutique", "steps": steps, "final_answer": final_answer}


# ------------------------------------------------------------------ rule 1: port validity
def test_service_ports_parsed_from_get_resources_table():
    # Act
    ports = verifier.service_ports_from_step("GetResources", {"resource_type": "services"}, SVC_TABLE)
    # Assert: NodePort mapping keeps the service port, not the node port
    assert ports == {"adservice": {9555}, "frontend-external": {80}, "multi": {80, 443}}


def test_service_ports_parsed_from_describe_service():
    ports = verifier.service_ports_from_step(
        "DescribeResource", {"resource_type": "service", "name": "redis-cart"}, DESCRIBE_SVC)
    assert ports == {"redis-cart": {6379}}


def test_service_ports_parsed_from_app_yaml_ignores_container_ports():
    ports = verifier.service_ports_from_step("GetAppYAML", {"app_name": "cartservice"}, APP_YAML)
    assert ports == {"cartservice": {7070}}


def test_pod_listing_yields_no_service_ports():
    ports = verifier.service_ports_from_step("GetResources", {"resource_type": "pods"}, PODS_TABLE)
    assert ports == {}


def test_probe_on_port_outside_spec_is_invalid():
    # Arrange: spec says 9555, model probes 8080 and gets the harness's default failure
    t = trace([
        step(1, "GetResources", {"resource_type": "services"}, SVC_TABLE),
        step(2, "CheckServiceConnectivity", {"service_name": "adservice", "port": 8080}, "Connection failed"),
    ])
    # Act
    probes = verifier.check_probe_ports(t)
    # Assert
    assert len(probes) == 1
    assert probes[0].status == "invalid_port" and not probes[0].succeeded
    assert not probes[0].counts_as_evidence


def test_probe_on_spec_port_counts_as_evidence():
    t = trace([
        step(1, "GetResources", {"resource_type": "services"}, SVC_TABLE),
        step(2, "CheckServiceConnectivity", {"service_name": "adservice", "port": "9555"},
             "adservice (172.20.1.225:9555) open\nConnection Succeeded"),
    ])
    probe = verifier.check_probe_ports(t)[0]
    assert probe.status == "valid" and probe.succeeded and probe.counts_as_evidence


def test_probe_before_any_spec_is_unverified():
    # Arrange: spec only appears after the probe, so it cannot validate it
    t = trace([
        step(1, "CheckServiceConnectivity", {"service_name": "adservice", "port": 9555}, "Connection failed"),
        step(2, "GetResources", {"resource_type": "services"}, SVC_TABLE),
    ])
    probe = verifier.check_probe_ports(t)[0]
    assert probe.status == "unverified" and not probe.counts_as_evidence


# ------------------------------------------------------------------ rule 2: pod vs service name
def test_service_name_passed_as_pod_is_flagged_and_resolved():
    # Arrange
    t = trace([
        step(1, "GetResources", {"resource_type": "pods"}, PODS_TABLE),
        step(2, "DescribeResource", {"resource_type": "pod", "name": "redis-cart"},
             'Error from server (NotFound): pod "redis-cart" not found in namespace "boutique" '),
    ])
    # Act
    hits = verifier.find_name_confusions(t, app_names={"redis-cart", "adservice"})
    # Assert
    assert [(h.step_id, h.given_name, h.resolved_pod) for h in hits] == [
        (2, "redis-cart", "redis-cart-7cfcd8578b-pbb9c")]


def test_get_resources_pods_with_service_name_is_flagged():
    t = trace([step(1, "GetResources", {"resource_type": "pods", "name": "ts-order-service"},
                    'Error from server (NotFound): pods "ts-order-service" not found')])
    hits = verifier.find_name_confusions(t, app_names={"ts-order-service"})
    assert len(hits) == 1 and hits[0].resolved_pod is None


def test_hallucinated_pod_hash_is_not_a_name_confusion():
    # A made-up pod hash is a different failure; rule 2 targets bare service names only.
    t = trace([step(1, "DescribeResource", {"resource_type": "pod", "name": "adservice-8cbf5b9d4-2c8wr"},
                    'Error from server (NotFound): pod "adservice-8cbf5b9d4-2c8wr" not found')])
    assert verifier.find_name_confusions(t, app_names={"adservice"}) == []


def test_service_name_on_service_resource_is_fine():
    t = trace([step(1, "DescribeResource", {"resource_type": "service", "name": "redis-cart"}, DESCRIBE_SVC)])
    assert verifier.find_name_confusions(t, app_names={"redis-cart"}) == []


# ------------------------------------------------------------------ rule 3: taxonomy
EXPECTED_SNIPPET = """
**[List A: Valid Root Causes]**
- node_network_packet_loss (Requires Target: NODE): node packet loss
- namespace_memory_quota_exceeded (Requires Target: NAMESPACE): quota
- pod_cpu_overload (Requires Target: APP): excessive Pod CPU load
- code_artificial_delay (Requires Target: APP): delay

**[List B: Valid Resource Names]**
- Nodes: ['master', 'worker-01']
- APP: ['frontend', 'adservice']
- Namespaces: ['boutique']
"""


def test_parse_taxonomy_reads_root_causes_and_targets():
    tax = verifier.parse_taxonomy(EXPECTED_SNIPPET)
    assert tax.root_causes == {
        "node_network_packet_loss": "node", "namespace_memory_quota_exceeded": "namespace",
        "pod_cpu_overload": "app", "code_artificial_delay": "app"}
    assert tax.apps == frozenset({"frontend", "adservice"})


@pytest.mark.parametrize(("root_cause", "obj", "excluded", "expected"), [
    ("pod_cpu_overload", "app/adservice", frozenset(), "ok"),
    ("pod_memory_spike", "app/adservice", frozenset(), "out_of_taxonomy"),
    ("pod_cpu_overload", "node/worker-01", frozenset(), "target_mismatch"),
    ("code_artificial_delay", "app/adservice", frozenset({"code_artificial_delay"}), "excluded_from_split"),
])
def test_check_taxonomy_statuses(root_cause, obj, excluded, expected):
    tax = verifier.parse_taxonomy(EXPECTED_SNIPPET)
    result = verifier.check_taxonomy({"root_cause": root_cause, "fault_object": obj}, tax, excluded)
    assert result.status == expected


def test_missing_submission_is_reported_as_no_submit():
    tax = verifier.parse_taxonomy(EXPECTED_SNIPPET)
    assert verifier.check_taxonomy(None, tax).status == "no_submit"


@pytest.mark.skipif(not BENCH.is_dir(), reason="benchmark checkout not present")
def test_load_taxonomy_from_reference_contracts():
    tax = verifier.load_taxonomy(BENCH, "boutique")
    assert tax.root_causes["deployment_zero_replicas"] == "app"
    assert "redis-cart" in tax.apps
    assert any(rc.startswith("code_") for rc in tax.root_causes)


# ------------------------------------------------------------------ rule 4: unsupported claims
def test_quoted_text_present_in_observation_is_supported():
    t = trace([step(1, "DescribeResource", {"resource_type": "pod", "name": "p"},
                    "Warning  FailedScheduling  0/4 nodes are available: Insufficient cpu.")],
              submit("Events show 'Insufficient cpu' on all nodes."))
    assert verifier.find_unsupported_claims(t) == []


def test_quoted_text_absent_from_trace_is_unsupported():
    t = trace([step(1, "GetResources", {"resource_type": "pods"}, PODS_TABLE)],
              submit("Logs show 'connection refused to redis' repeatedly."))
    claims = verifier.find_unsupported_claims(t)
    kinds = {c.kind for c in claims}
    assert "quote" in kinds
    assert "tool" in kinds  # 'logs' cited but no log tool was called


def test_cited_tool_family_that_was_called_is_supported():
    t = trace([step(1, "GetErrorLogs", {"service_name": "frontend"}, "dial tcp: no such host")],
              submit("Frontend error logs show 'no such host'."))
    assert verifier.find_unsupported_claims(t) == []


def test_k8s_reason_token_not_seen_is_unsupported():
    t = trace([step(1, "GetResources", {"resource_type": "pods"}, PODS_TABLE)],
              submit("The redis-cart pod is in CrashLoopBackOff."))
    claims = verifier.find_unsupported_claims(t)
    assert [(c.kind, c.text) for c in claims] == [("token", "CrashLoopBackOff")]


def test_k8s_reason_token_seen_is_supported():
    t = trace([step(1, "GetResources", {"resource_type": "pods"}, PODS_TABLE)],
              submit("The redis-cart pod is in ErrImagePull state."))
    assert verifier.find_unsupported_claims(t) == []


def test_port_claim_not_in_any_observation_or_argument_is_unsupported():
    t = trace([step(1, "GetResources", {"resource_type": "services"}, SVC_TABLE)],
              submit("adservice listens on port 9555 but clients use port 7777."))
    assert [(c.kind, c.text) for c in verifier.find_unsupported_claims(t)] == [("port", "7777")]


def test_unparseable_final_answer_yields_no_claims():
    t = trace([step(1, "GetAlerts", {}, "none")], "not json")
    assert verifier.find_unsupported_claims(t) == []


# ------------------------------------------------------------------ end to end
def test_verify_trace_reports_all_rules():
    # Arrange
    tax = verifier.parse_taxonomy(EXPECTED_SNIPPET)
    t = trace([
        step(1, "GetResources", {"resource_type": "services"}, SVC_TABLE),
        step(2, "CheckServiceConnectivity", {"service_name": "adservice", "port": 8080}, "Connection failed"),
        step(3, "DescribeResource", {"resource_type": "pod", "name": "adservice"},
             'Error from server (NotFound): pod "adservice" not found'),
        step(4, "Submit", {}, "", action_type="submit"),
    ], submit("Connectivity check to adservice failed.", root_cause="pod_memory_spike"))
    # Act
    report = verifier.verify_trace(t, tax)
    # Assert
    assert report.flags["port_invalid_failed_probe"]
    assert report.flags["probe_on_rank1_object"]
    assert report.flags["name_confusion"]
    assert report.flags["out_of_taxonomy"]
    assert not report.flags["unsupported_claim"]
    assert report.as_dict()["taxonomy"]["status"] == "out_of_taxonomy"


# ------------------------------------------------------------------ offline scoring (scripts/)


def _row(correct: bool, category: str, flags: dict[str, bool], object_right: bool = False) -> dict:
    all_flags = {f: False for f in verifier_offline.FLAGS} | flags
    return {"correct": correct, "category": category, "object_right": object_right,
            "fault_type_right": False, "report": {"flags": all_flags}}


def test_rule_table_scores_flag_as_wrong_answer_filter():
    # Arrange: 4 cases, 3 wrong; the flag hits 2 wrong cases and 1 right one
    rows = [
        _row(False, "service", {"name_confusion": True}, object_right=True),
        _row(False, "service", {"name_confusion": True}),
        _row(True, "runtime", {"name_confusion": True}),
        _row(False, "runtime", {}),
    ]
    # Act
    table = verifier_offline.rule_table(rows)
    # Assert
    nc = table["name_confusion"]
    assert (nc["flagged"], nc["wrong"], nc["right"]) == (3, 2, 1)
    assert nc["precision_wrong"] == 0.667 and nc["recall_wrong"] == 0.667
    assert nc["category_expected_wrong"] == 2.5  # 2 x service (1.0) + 1 x runtime (0.5)
    assert nc["wrong_with_object_right"] == 1
    assert nc["by_category"] == {"runtime": {"right": 1}, "service": {"wrong": 2}}


def test_union_reports_error_on_answered_cases_after_abstaining():
    rows = [
        _row(False, "service", {"out_of_split": True}),
        _row(False, "service", {"target_mismatch": True}),
        _row(False, "runtime", {}),
        _row(True, "runtime", {}),
    ]
    union = verifier_offline.rule_table(rows)["_union_core"]
    assert union["flagged"] == 2 and union["abstain_coverage"] == 0.5
    assert union["abstain_error_on_answered"] == 0.5
