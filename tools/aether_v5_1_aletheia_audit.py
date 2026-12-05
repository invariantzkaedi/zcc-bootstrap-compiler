#!/usr/bin/env python3
"""ZKAEDI AETHER v5.1.0 — ALETHEIA AST Zero-Assert Audit across all v5.1 Python files."""
from __future__ import annotations

import argparse
import ast
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

FILES = [
    "tools/aether_v5_1_kleidokrator.py",
    "tools/aether_v5_1_autogenesis_offline.py",
    "tools/aether_v5_1_live_edge_qualify.py",
    "tools/aether_v5_1_metron_bench.py",
    "tools/aether_v5_1_aletheia_audit.py",
    "tools/aether_v5_1_seal_and_zip.py",
    "tools/aether_v5_1_verify_release.py",
    "sdk/aether_v5_1_client.py",
    "releases/aether-v5.1-athanasia/ATHANASIA_II_INDEPENDENT_VERIFIER.py",
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", type=Path, default=None)
    args = ap.parse_args()

    counts = {}
    findings = []
    for rel in FILES:
        p = ROOT / rel
        if not p.exists():
            findings.append({"file": rel, "error": "missing"})
            continue
        tree = ast.parse(p.read_text(encoding="utf-8"), filename=rel)
        asserts = [node.lineno for node in ast.walk(tree) if isinstance(node, ast.Assert)]
        counts[rel] = len(asserts)
        if asserts:
            findings.append({"file": rel, "assert_lines": asserts})

    verdict = "PASS" if (not findings and all(v == 0 for v in counts.values())) else "FAIL"
    report = {
        "version": "5.1.0",
        "audit": "ALETHEIA_V5_1_AST_ASSERTION_AUDIT",
        "audited_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "files_scanned": len(counts),
        "total_assert_nodes": sum(counts.values()),
        "file_assert_counts": counts,
        "findings": findings,
        "VERDICT": verdict,
    }
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
