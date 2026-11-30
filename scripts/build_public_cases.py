"""Build agent-visible case views for a split.

Usage: python -I scripts/build_public_cases.py <bench_root> <split_json> <out_root>
Writes <out_root>/<system>/<opaque_id>/ and <out_root>/manifest_<split>.json.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from causaops_spike.isolation import build_public_case  # noqa: E402


def main() -> None:
    bench, split_path, out_root = (Path(a) for a in sys.argv[1:4])
    records = json.loads(split_path.read_text(encoding="utf-8"))
    manifest = []
    for rec in records:
        dest = out_root / rec["system"] / rec["opaque_id"]
        public = build_public_case(bench, rec["source"], dest)
        manifest.append({"opaque_id": rec["opaque_id"], "system": rec["system"], **public})
    out = out_root / f"manifest_{split_path.stem}.json"
    out.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"built {len(manifest)} public cases -> {out}")


if __name__ == "__main__":
    main()
