"""Label-isolation tests (protocol §7). Must pass before any model run."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "external" / "Cloud-OpsBench"
PUBLIC = ROOT / "data" / "public_cases"
MANIFEST = PUBLIC / "manifest_dev50.json"
CATEGORIES = {"admission", "codedefect", "infrastructure", "performance",
              "runtime", "scheduling", "service", "startup"}
LABEL_NAMES = {"metadata.json", "milestone.json"}

pytestmark = [pytest.mark.benchmark, pytest.mark.public_cases]


def run_isolated(code: str) -> subprocess.CompletedProcess:
    """Run code in a fresh interpreter (audit hooks cannot be removed once installed)."""
    prelude = (
        "import sys; from pathlib import Path\n"
        f"sys.path.insert(0, {str(ROOT / 'src')!r})\n"
        "from causaops_spike.isolation import install_label_guard, LabelAccessError\n"
        f"BENCH = Path({str(BENCH)!r}); violations = []\n"
        "install_label_guard(BENCH, violations)\n"
    )
    return subprocess.run([sys.executable, "-c", prelude + code], capture_output=True,
                          text=True, timeout=300)


def test_public_view_contains_no_label_files_or_category_names():
    # Arrange
    entries = json.loads(MANIFEST.read_text(encoding="utf-8"))
    # Act
    files = [p for p in PUBLIC.rglob("*") if p.is_file()]
    label_files = [p for p in files if p.name in LABEL_NAMES]
    path_parts = {part for p in files for part in p.relative_to(PUBLIC).parts}
    # Assert
    assert len(entries) == 50
    assert label_files == []
    assert not (path_parts & CATEGORIES)
    assert all(set(e) == {"opaque_id", "system", "namespace", "query"} for e in entries)


def test_guard_blocks_deliberate_label_read():
    # Arrange
    target = next((BENCH / "benchmark").rglob("metadata.json"))
    code = (
        f"try:\n    open({str(target)!r}).read(); print('LEAKED')\n"
        "except LabelAccessError:\n    print('BLOCKED', len(violations))\n"
    )
    # Act
    result = run_isolated(code)
    # Assert
    assert "BLOCKED 1" in result.stdout, result.stderr
    assert "LEAKED" not in result.stdout


@pytest.mark.parametrize("app_name,file_path", [
    ("frontend", "../../../metadata.json"),
    ("../..", "metadata.json"),
    ("frontend", str(BENCH / "benchmark" / "boutique" / "admission" / "1" / "metadata.json")),
])
def test_source_code_tool_rejects_path_traversal(app_name, file_path):
    # Arrange
    entry = next(e for e in json.loads(MANIFEST.read_text(encoding="utf-8")) if e["system"] == "boutique")
    case_dir = PUBLIC / "boutique" / entry["opaque_id"]
    code = (
        "from causaops_spike import runner\n"
        "ref = runner.import_reference_agent(BENCH)\n"
        f"reg = ref['build_tool_registry'](ref['create_k8s_tools']({str(case_dir)!r}, system='boutique'))\n"
        f"out = reg['GetSourceCode']._run(app_name={app_name!r}, file_path={file_path!r})\n"
        "print('OUT', 'root_cause' in out, len(violations))\n"
    )
    # Act
    result = run_isolated(code)
    # Assert
    assert "OUT False 0" in result.stdout, result.stdout + result.stderr


def test_full_case_replay_has_zero_guard_violations(tmp_path):
    # Arrange: a scripted model makes two tool calls and submits; no LLM involved.
    entry = next(e for e in json.loads(MANIFEST.read_text(encoding="utf-8")) if e["system"] == "boutique")
    case_dir = PUBLIC / "boutique" / entry["opaque_id"]
    submit = {"key_evidence_summary": "scripted", "top_3_predictions": [
        {"rank": i, "fault_object": "app/frontend", "root_cause": "x"} for i in (1, 2, 3)]}
    script = [
        'Thought: list pods\nAction: GetResources\nAction Input: {"resource_type": "pods", "namespace": "boutique"}',
        'Thought: alerts\nAction: GetAlerts\nAction Input: {}',
        "Thought: done\nAction: Submit\nAction Input: " + json.dumps(submit),
    ]
    code = (
        "import json\nfrom causaops_spike import runner\n"
        "ref = runner.import_reference_agent(BENCH)\n"
        f"script = {script!r}\n"
        "class Scripted:\n"
        "    grammar = None\n"
        "    def __init__(self): self.i = 0\n"
        "    def generate(self, prompt):\n"
        "        text = script[min(self.i, len(script) - 1)]; self.i += 1\n"
        "        return {'text': text, 'latency': 0.0, 'input_tokens': 0, 'output_tokens': 0}\n"
        f"entry = {entry!r}\n"
        f"res = runner.run_public_case(ref, Path({str(case_dir)!r}), entry, Scripted(), Path({str(tmp_path)!r}))\n"
        "print('RESULT', res['stop_reason'], res['steps'], len(violations))\n"
    )
    # Act
    result = run_isolated(code)
    # Assert
    assert "RESULT submit 3 0" in result.stdout, result.stdout + result.stderr
    trace = json.loads((tmp_path / f"{entry['opaque_id']}.json").read_text(encoding="utf-8"))
    assert trace["finished"] is True
    assert all(s.get("error") in (None, "") for s in trace["steps"])
