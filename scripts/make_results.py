"""Write docs/RESULTS.md and the README headline block from saved run files.

Every number comes from a file: runs/*/eval_summary.json, runs/*/eval_details.json, runs/compare_*.json,
runs/abstention_offline.json and the Cloud-OpsBench README (external/Cloud-OpsBench/README.md).
Nothing is typed by hand. Runs that are not scored yet show as "pending". Re-run after every scored run.

Usage: python -I scripts/make_results.py [--root PATH]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from compare_runs import A4_MIN_CASES, a4_keep_drop, breakdown, gate2  # noqa: E402

# Run ids and plain-language descriptions only; every metric is read from the run's files.
PROGRESSION = (
    ("R3", "Spike: reference agent + output grammar"),
    ("P1", "+ four Phase 1 fixes (masking, loop guard, tool schema, forced Submit)"),
    ("A7-B1", "P1, made deterministic (prompt cache off) + overflow compaction"),
    ("A7-nomask", "A7-B1 without observation masking"),
    ("A7-F2", "Deployed: no masking, no loop guard, schema + forced Submit on"),
)
P1_BASE = "P1"
P1_RERUN = "P1-t0"
DEV150_BASE = "A7-B1"
P1_ROWS = ("R3", "P1-noschema", "P1-nomask", "P1-noforce", "P1-nodedup")
FINAL_RUNS = {
    "T150-R3": "Before: spike configuration R3 (prompt cache on, single run)",
    "T150-F2": "After: deployed configuration A7-F2 (deterministic)",
}
FINAL_BEFORE, FINAL_AFTER = "T150-R3", "T150-F2"
FINAL_PREFIX = "T150-"
OURS_FOR_REFERENCE = ("A7-B1", "A7-F2", "T150-F2")
REFERENCE_SYSTEMS = {"OnlineBoutique": "boutique", "TrainTicket": "trainticket"}
REFERENCE_METRICS = ("JRA", "CA", "ECR")
ABSTENTION_POINTS = ("100%", "80%", "60%")
HEADLINE_ABSTENTION_RUNS = ("T150-F2", "A7-F2", "A7-nomask")
FRESH_ABSTENTION_RUNS = ("A7-F2",)  # score frozen 1 Dec 20:55, before A7-F2 was scored
SPLIT_BY_SIZE = {50: "dev50", 150: "dev150"}
MARK_START = "<!-- RESULTS:START -->"
MARK_END = "<!-- RESULTS:END -->"
PENDING = "pending"
DASH = "—"


# ---------- loading ----------

def load_json(path: Path) -> Any:
    """Parsed JSON, or None when the file does not exist (a run not scored yet)."""
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def summary(root: Path, run: str) -> dict | None:
    return load_json(root / "runs" / run / "eval_summary.json")


def details(root: Path, run: str) -> dict[str, dict] | None:
    rows = load_json(root / "runs" / run / "eval_details.json")
    return None if rows is None else {r["opaque_id"]: r for r in rows}


# ---------- formatting ----------

def num(x: float) -> str:
    return f"{x:.3f}"


def jra_ci(s: dict) -> str:
    lo, hi = s["ci95"]["JRA"]
    return f"{num(s['metrics']['JRA'])} ({num(lo)}–{num(hi)})"


def split_name(run: str, n: int) -> str:
    return "test150" if run.startswith(FINAL_PREFIX) else SPLIT_BY_SIZE.get(n, "custom split")


def split_of(run: str, n: int) -> str:
    return f"{split_name(run, n)} (n = {n})"


def table(header: list[str], rows: list[list[str]]) -> list[str]:
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(r) + " |" for r in rows]
    return out + [""]


def run_row(run: str, label: str, s: dict | None) -> list[str]:
    if s is None:
        return [run, label, PENDING, PENDING, PENDING, PENDING, PENDING, PENDING]
    return [run, label, split_of(run, s["n_cases"]), jra_ci(s), num(s["submit_rate"]), num(s["metrics"]["ECR"]),
            f"{s['latency_s']['p95']} s", f"{s['memory']['peak_vram_mb']:,} MB"]


RUN_HEADER = ["Run", "Configuration", "Cases", "JRA (95% CI)", "Submit rate", "ECR", "p95 latency", "Peak VRAM"]


# ---------- (a) progression ----------

def jra_rate(rows: list[dict]) -> float:
    return sum(r["eval"]["JRA"] == 1 for r in rows) / len(rows)


def dev50_subset_note(root: Path) -> list[str]:
    """Split the first dev150 run's JRA into the dev50 cases it contains and the new cases."""
    small, large = details(root, P1_BASE), details(root, DEV150_BASE)
    if small is None or large is None or not set(small) < set(large):
        return []
    old = [large[k] for k in small]
    new = [r for k, r in large.items() if k not in small]
    return [f"dev50 and dev150 numbers are not comparable. On the {len(old)} dev50 cases inside dev150, "
            f"{DEV150_BASE} scores {num(jra_rate(old))}; on the {len(new)} new cases it scores "
            f"{num(jra_rate(new))}. dev50 was an easier-than-average draw, so the drop from {P1_BASE} is mostly "
            "the harder split, not a worse agent.", ""]


def rerun_note(root: Path) -> str:
    """How many cases flipped between P1 and its identical greedy rerun (pre-A7 prompt-cache noise)."""
    first, again = details(root, P1_BASE), details(root, P1_RERUN)
    if first is None or again is None or set(first) != set(again):
        return "Runs before A7 (R3, P1) are on dev50 and were not repeatable."
    flips = sum((first[k]["eval"]["JRA"] == 1) != (again[k]["eval"]["JRA"] == 1) for k in first)
    return (f"Runs before A7 (R3, P1) are on dev50 and were not repeatable: an identical greedy rerun of {P1_BASE} "
            f"({P1_RERUN}) flipped {flips} of {len(first)} cases.")


def progression_section(root: Path) -> list[str]:
    rows = [run_row(run, label, summary(root, run)) for run, label in PROGRESSION]
    return ["## (a) Progression", "",
            "JRA = joint root-cause accuracy (fault object and root cause both right). "
            "CIs are 95% bootstrap over cases.",
            rerun_note(root), "", *table(RUN_HEADER, rows), *dev50_subset_note(root)]


# ---------- (b) Phase 1 ablations ----------

def dev50_ablation_rows(root: Path) -> list[list[str]]:
    base = details(root, P1_BASE)
    rows = []
    for run in P1_ROWS:
        s, cand = summary(root, run), details(root, run)
        if base is None or s is None or cand is None:
            rows.append([run] + [PENDING] * 7)
            continue
        g = gate2(base, cand)
        decision = "baseline (not an ablation)" if run == "R3" else a4_keep_drop(base, cand)["decision"]
        rows.append([run, jra_ci(s), num(s["submit_rate"]), num(s["valid_action_rate"]),
                     f"{g['only_base']} / {g['only_cand']}", f"{g['only_cand'] - g['only_base']:+d}",
                     f"{g['mcnemar_p']:.3f}", decision])
    return rows


def compare_files(root: Path) -> list[dict]:
    reports = [load_json(p) for p in sorted((root / "runs").glob("compare_*.json"))]
    return [r for r in reports
            if not (r["baseline"].startswith(FINAL_PREFIX) or r["candidate"].startswith(FINAL_PREFIX))]


def dev150_ablation_rows(root: Path) -> list[list[str]]:
    rows = []
    for rep in compare_files(root):
        s = summary(root, rep["candidate"])
        g = rep["gate2"]
        decision = rep["a4"]["decision"] if "a4" in rep else DASH
        rows.append([rep["candidate"], rep["baseline"], jra_ci(s) if s else PENDING,
                     num(s["submit_rate"]) if s else PENDING, num(s["valid_action_rate"]) if s else PENDING,
                     f"{g['only_base']} / {g['only_cand']}", f"{g['only_cand'] - g['only_base']:+d}",
                     f"{g['mcnemar_p']:.3f}", decision])
    return rows


def ablation_section(root: Path) -> list[str]:
    dev50_header = ["Run", "JRA (95% CI)", "Submit rate", "Valid actions", "P1-only / run-only", "Net cases",
                    "McNemar p", "A4 decision"]
    dev150_header = ["Run (fix removed)", "Paired against", "JRA (95% CI)", "Submit rate", "Valid actions",
                     "Base-only / run-only", "Net cases", "McNemar p", "A4 decision"]
    return ["## (b) Phase 1 ablations (leave one fix out)", "",
            f"A4 rule (pre-registered): a fix is dropped only if removing it raises JRA by ≥ {A4_MIN_CASES} cases with no "
            "submit-rate loss. Net cases = run-only minus base-only. p is the exact McNemar test on per-case JRA.", "",
            "### On dev50, before A7 (paired against P1; noise-sensitive, see docs/07_evaluation_audit.md)", "",
            *table(dev50_header, dev50_ablation_rows(root)),
            "### Re-run on dev150 under A7 (deterministic; from runs/compare_*.json)", "",
            *table(dev150_header, dev150_ablation_rows(root)),
            "The owner kept the tool schema despite its A4 \"drop\" because valid actions fall without it "
            "(docs/11_a7_ablations.md). Single-fix effects do not add up reliably; A7-F2 measures the combination.",
            ""]


# ---------- (c) abstention ----------

def abstention_rows(abst: dict, runs: list[str]) -> list[list[str]]:
    rows = []
    for run in runs:
        r = abst[run]
        cells = [f"{num(r['selective_accuracy'][p]['accuracy'])} ({r['selective_accuracy'][p]['answered']} answered)"
                 for p in ABSTENTION_POINTS]
        rows.append([run, split_of(run, r["n"]), *cells, f"{num(r['aurc'])} (random {num(r['random_aurc'])})"])
    return rows


ABSTENTION_HEADER = ["Run", "Cases", *[f"Answer {p}" for p in ABSTENTION_POINTS], "AURC (lower is better)"]


def abstention_section(root: Path) -> list[str]:
    abst = load_json(root / "runs" / "abstention_offline.json")
    head = ["## (c) Abstention (\"I'm not sure\")", "",
            "The agent answers only the cases its verifier flags least; accuracy is JRA on the answered cases. "
            "Risk score: core verifier flags + 1 for a forced Submit (scripts/abstention_offline.py)."]
    if not abst:
        return head + ["", f"Status: {PENDING} (runs/abstention_offline.json not found).", ""]
    dev = [r for r in abst if not r.startswith(FINAL_PREFIX)]
    return head + ["**In-sample caveat:** the verifier rules were written from dev50 transcripts, and dev150 contains "
                   "dev50. The frozen score on test150 (section d) is the clean check.", "",
                   *table(ABSTENTION_HEADER, abstention_rows(abst, dev))]


# ---------- (d) test150 final exam ----------

def final_runs(root: Path) -> list[str]:
    runs_dir = root / "runs"
    found = {p.name for p in runs_dir.glob(f"{FINAL_PREFIX}*") if p.is_dir()} if runs_dir.exists() else set()
    return sorted(found | set(FINAL_RUNS))


def final_paired(root: Path) -> list[str]:
    before, after = details(root, FINAL_BEFORE), details(root, FINAL_AFTER)
    if before is None or after is None:
        return [f"Paired comparison {FINAL_AFTER} vs {FINAL_BEFORE}: {PENDING}.", ""]
    g = gate2(before, after)
    paired = table(["Cases", f"{FINAL_BEFORE}-only", f"{FINAL_AFTER}-only", "JRA change", "McNemar p",
                    "ECR change (95% CI)"],
                   [[str(g["n"]), str(g["only_base"]), str(g["only_cand"]), f"{g['jra_delta']:+.3f}",
                     f"{g['mcnemar_p']:.4f}",
                     f"{g['ecr_delta']:+.3f} ({g['ecr_ci95'][0]:+.3f} to {g['ecr_ci95'][1]:+.3f})"]])
    cats = breakdown(before, after, lambda r: r["difficulty_free_category"])
    cat_rows = [[c, str(v["n"]), str(v["base"]), str(v["cand"]), f"{v['net']:+d}"] for c, v in cats.items()]
    return [f"### Paired: {FINAL_AFTER} vs {FINAL_BEFORE}", "", *paired,
            "### Per category (correct cases)", "",
            *table(["Category", "Cases", FINAL_BEFORE, FINAL_AFTER, "Net"], cat_rows)]


def final_abstention(root: Path) -> list[str]:
    abst = load_json(root / "runs" / "abstention_offline.json") or {}
    if FINAL_AFTER not in abst:
        return [f"Frozen abstention score on {FINAL_AFTER}: {PENDING}.", ""]
    return ["### Frozen abstention score (out of sample)", "",
            *table(ABSTENTION_HEADER, abstention_rows(abst, [FINAL_AFTER]))]


def final_exam_section(root: Path) -> list[str]:
    head = ["## (d) test150 final exam", "",
            "test150 is run once, at the end, with frozen code (amendment A9). No reruns except crash resume."]
    runs = final_runs(root)
    scored = {r: summary(root, r) for r in runs}
    if not any(scored.values()):
        return head + ["", f"**Status: {PENDING}.** No test150 run has been scored yet "
                           f"({', '.join(sorted(FINAL_RUNS))} are pre-registered).", ""]
    rows = [run_row(r, FINAL_RUNS.get(r, DASH), scored[r]) for r in runs]
    return head + ["", *table(RUN_HEADER, rows), *final_paired(root), *final_abstention(root)]


# ---------- (e) published reference ----------

def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def parse_reference(text: str) -> dict[str, list[dict[str, str]]]:
    """Tables under '## Experimental Results', keyed by their '### <system>' heading."""
    systems: dict[str, list[dict[str, str]]] = {}
    in_results, current, header = False, None, None
    for line in text.splitlines():
        if line.startswith("## "):
            in_results = line.strip() == "## Experimental Results"
            current = None
        elif in_results and line.startswith("### "):
            current, header = line[4:].strip(), None
        elif in_results and current and line.lstrip().startswith("|"):
            cells = _cells(line)
            if header is None:
                header = cells
            elif not set(cells[0]) <= set(":- "):
                systems.setdefault(current, []).append(dict(zip(header, cells)))
    return systems


def reference_rows(ref: dict, root: Path) -> list[list[str]]:
    systems = [s for s in REFERENCE_SYSTEMS if s in ref]
    models = [row["Model"] for row in ref[systems[0]]] if systems else []
    by_model = {s: {row["Model"]: row for row in ref[s]} for s in systems}
    rows = [[m] + [by_model[s].get(m, {}).get(k, DASH) for k in REFERENCE_METRICS for s in systems] for m in models]
    for run in OURS_FOR_REFERENCE:
        s = summary(root, run)
        if s is None:
            continue
        ours = [f"{s['by_system'][REFERENCE_SYSTEMS[sys_]][k]:.2f}" if REFERENCE_SYSTEMS[sys_] in s["by_system"]
                else DASH for k in REFERENCE_METRICS for sys_ in systems]
        rows.append([f"**BugTrace {run}** (ours, Gemma 4 E4B Q4_0, {split_name(run, s['n_cases'])})", *ours])
    return rows


def reference_section(root: Path) -> list[str]:
    path = root / "external" / "Cloud-OpsBench" / "README.md"
    head = ["## (e) Published reference (Cloud-OpsBench README)", ""]
    if not path.exists():
        return head + ["Unavailable: external/Cloud-OpsBench/README.md not found (gitignored; clone the benchmark "
                       "at commit ec1d4f38 into external/ and re-run this script).", ""]
    ref = parse_reference(path.read_text(encoding="utf-8"))
    systems = [s for s in REFERENCE_SYSTEMS if s in ref]
    header = ["Model", *[f"{s} {k}" for k in REFERENCE_METRICS for s in systems]]
    caveat = ("**Not a like-for-like comparison.** The published numbers cover every fault category, including "
              "Application Code Defect. Our splits (dev50, dev150, test150) exclude code-defect cases "
              "(scripts/make_splits.py), and dev50 was an easier-than-average draw. Published models ran at "
              "provider precision; ours is a 4-bit model on an 8 GB laptop GPU.")
    return head + [caveat, "", *table(header, reference_rows(ref, root))]


# ---------- documents ----------

GENERATED_NOTE = ("_Generated by `scripts/make_results.py` from the files in `runs/`. "
                  "Do not edit by hand; re-run the script instead._")


def build_results(root: Path) -> str:
    parts = ["# BugTrace results", "", GENERATED_NOTE, "",
             *progression_section(root), *ablation_section(root), *abstention_section(root),
             *final_exam_section(root), *reference_section(root)]
    return "\n".join(parts).rstrip() + "\n"


def headline_abstention(root: Path) -> list[str]:
    abst = load_json(root / "runs" / "abstention_offline.json") or {}
    run = next((r for r in HEADLINE_ABSTENTION_RUNS if r in abst), None)
    if run is None:
        return []
    r = abst[run]
    full, low = r["selective_accuracy"]["100%"], r["selective_accuracy"][ABSTENTION_POINTS[-1]]
    if run.startswith(FINAL_PREFIX):
        scope = "out of sample, test150"
    elif run in FRESH_ABSTENTION_RUNS:
        scope = ("dev150; the verifier and risk score were built on A7-nomask/A7-B1 and frozen (hashed) "
                 "before this run was scored")
    else:
        scope = "in-sample on dev150, so optimistic"
    return [f"**Abstention ({run}, {scope}):** answering only the {low['answered']} of {r['n']} cases the verifier "
            f"trusts most gives accuracy {num(low['accuracy'])}, against {num(full['accuracy'])} when it answers "
            "every case.", ""]


def build_headline(root: Path) -> str:
    final = [r for r in final_runs(root) if summary(root, r)]
    lines = []
    if final:
        lines += ["**Final exam (test150, run once):**", "",
                  *table(["Run", "Configuration", "JRA (95% CI)", "Submit rate"],
                         [[r, FINAL_RUNS.get(r, DASH), jra_ci(summary(root, r)), num(summary(root, r)["submit_rate"])]
                          for r in final])]
    else:
        lines += [f"**Final exam (test150, run once): {PENDING}.** The numbers below are development numbers.", ""]
    dev_rows = []
    for run, label in PROGRESSION:
        s = summary(root, run)
        dev_rows.append([run, label, split_of(run, s["n_cases"]) if s else PENDING,
                         jra_ci(s) if s else PENDING, num(s["submit_rate"]) if s else PENDING])
    lines += ["**Development runs:**", "", *table(["Run", "Configuration", "Cases", "JRA (95% CI)", "Submit rate"],
                                                     dev_rows)]
    lines += dev50_subset_note(root)
    lines += headline_abstention(root)
    lines += ["Full tables, ablations and the published reference: [docs/RESULTS.md](docs/RESULTS.md)."]
    return "\n".join(lines)


def fill_markers(text: str, block: str) -> str:
    start, end = text.find(MARK_START), text.find(MARK_END)
    if start < 0 or end < start:
        raise ValueError(f"README needs {MARK_START} and {MARK_END} (in that order)")
    return text[:start + len(MARK_START)] + "\n" + block.rstrip() + "\n" + text[end:]


def write_text(path: Path, text: str) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=ROOT, help="project root (default: this repo)")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    write_text(root / "docs" / "RESULTS.md", build_results(root))
    readme = root / "README.md"
    try:
        write_text(readme, fill_markers(readme.read_text(encoding="utf-8"), build_headline(root)))
    except (FileNotFoundError, ValueError) as err:
        print(f"docs/RESULTS.md written; README not updated: {err}", file=sys.stderr)
        return 1
    print("Wrote docs/RESULTS.md and the README results block.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
