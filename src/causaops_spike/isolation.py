"""Label isolation: public case views and a runtime guard against label reads."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

LABEL_DIR_NAMES = ("benchmark", "process-label", "golden-trajectory")
LABEL_FILE_NAMES = ("metadata.json", "milestone.json")
PUBLIC_FILES = ("tool_cache.json",)
PUBLIC_DIRS = ("code",)
PUBLIC_RAW = ("logs.json",)


class LabelAccessError(PermissionError):
    """Raised when the agent process tries to open a label file."""


def build_public_case(bench_root: Path, source: str, dest: Path) -> dict:
    """Copy only the agent-visible files of one case into dest. Returns its public fields."""
    case_dir = bench_root / "benchmark" / source
    dest.mkdir(parents=True, exist_ok=True)
    for name in PUBLIC_FILES:
        shutil.copy2(case_dir / name, dest / name)
    for name in PUBLIC_RAW:
        src = case_dir / "raw_data" / name
        if src.is_file():
            (dest / "raw_data").mkdir(exist_ok=True)
            shutil.copy2(src, dest / "raw_data" / name)
    for name in PUBLIC_DIRS:
        src = case_dir / name
        if src.is_dir():
            shutil.copytree(src, dest / name, dirs_exist_ok=True)
    meta = json.loads((case_dir / "metadata.json").read_text(encoding="utf-8"))
    return {"namespace": meta.get("namespace"), "query": meta.get("query")}


def _is_forbidden(path: str, bench_root: Path) -> bool:
    try:
        resolved = Path(path).resolve()
    except (OSError, ValueError):
        return False
    if resolved.name in LABEL_FILE_NAMES:
        return True
    root = bench_root.resolve()
    return any(resolved.is_relative_to(root / d) for d in LABEL_DIR_NAMES)


def install_label_guard(bench_root: Path, violations: list[str]) -> None:
    """Block (raise) and record any open() of label paths in this process."""

    def hook(event: str, args: tuple) -> None:
        if event != "open" or not args or not isinstance(args[0], (str, bytes, Path)):
            return
        path = args[0].decode() if isinstance(args[0], bytes) else str(args[0])
        if _is_forbidden(path, bench_root):
            violations.append(path)
            raise LabelAccessError(f"label access blocked: {path}")

    sys.addaudithook(hook)
