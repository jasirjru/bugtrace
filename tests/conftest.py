"""Shared pytest setup: skip tests whose local data is missing (e.g. on a clean clone in CI).

Markers:
    benchmark     needs the Cloud-OpsBench checkout in external/Cloud-OpsBench (gitignored)
    public_cases  needs data/public_cases, built by scripts/build_public_cases.py (gitignored)
"""
from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REQUIRED_PATHS = {
    "benchmark": ROOT / "external" / "Cloud-OpsBench",
    "public_cases": ROOT / "data" / "public_cases",
}


def pytest_configure(config: pytest.Config) -> None:
    for marker, path in REQUIRED_PATHS.items():
        rel = path.relative_to(ROOT).as_posix()
        config.addinivalue_line("markers", f"{marker}: needs {rel}; skipped when it is missing")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    for marker, path in REQUIRED_PATHS.items():
        if path.is_dir():
            continue
        skip = pytest.mark.skip(reason=f"{path.relative_to(ROOT).as_posix()} not present")
        for item in items:
            if item.get_closest_marker(marker):
                item.add_marker(skip)
