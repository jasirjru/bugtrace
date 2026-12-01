"""Convert a '# %%' percent-format script into a Jupyter notebook.

Usage: python scripts/py_to_ipynb.py <script.py> <out.ipynb> [--enable-setup]
--enable-setup uncomments '# !' shell lines in the first code cell only (package install).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def split_cells(text: str) -> list[tuple[str, list[str]]]:
    cells: list[tuple[str, list[str]]] = []
    for line in text.splitlines():
        if line.startswith("# %%"):
            cells.append(("markdown" if "[markdown]" in line else "code", []))
        elif cells:
            cells[-1][1].append(line)
    return cells


def to_source(kind: str, lines: list[str], enable_shell: bool) -> list[str]:
    while lines and not lines[-1].strip():
        lines = lines[:-1]
    if kind == "markdown":
        lines = [ln[2:] if ln.startswith("# ") else ln.lstrip("#") for ln in lines]
    elif enable_shell:
        lines = [ln[2:] if ln.startswith("# !") else ln for ln in lines]
    return [ln + "\n" for ln in lines[:-1]] + lines[-1:]


def main() -> None:
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    enable_setup = "--enable-setup" in sys.argv
    cells, first_code_done = [], False
    for kind, lines in split_cells(src.read_text(encoding="utf-8")):
        enable = enable_setup and kind == "code" and not first_code_done
        first_code_done = first_code_done or kind == "code"
        cell = {"cell_type": kind, "metadata": {}, "source": to_source(kind, lines, enable)}
        if kind == "code":
            cell.update({"execution_count": None, "outputs": []})
        cells.append(cell)
    nb = {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python",
                                                      "name": "python3"},
                                       "language_info": {"name": "python"}},
          "nbformat": 4, "nbformat_minor": 5}
    out.write_text(json.dumps(nb, indent=1), encoding="utf-8")
    print(f"{len(cells)} cells -> {out}")


if __name__ == "__main__":
    main()
