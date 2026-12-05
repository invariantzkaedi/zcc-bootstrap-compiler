#!/usr/bin/env python3
"""ALETHEIA Assertion Dependency Audit: proves 0 ast.Assert statements across all AETHER v5 Python verification & SDK files."""

from __future__ import annotations

import argparse
import ast
import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASE_DIR = ROOT / "releases" / "aether-v5.0-athanasia"

TARGET_PATHS = [
    "releases/aether-v5.0-athanasia/ATHANASIA_INDEPENDENT_VERIFIER.py",
    "tools/aether_v5_autogenesis.py",
    "tools/aether_v5_apodeixis_oracle.py",
    "tools/aether_v5_anagnorisis.py",
    "tools/aether_v5_seal_and_zip.py",
    "tools/aether_v5_polyglotta_wasmtime.py",
    "tools/aether_v5_live_edge_qualify.py",
    "tools/aether_v5_aletheia_audit.py",
    "tools/aether_verify_receipt.py",
    "sdk/aether_v5_client.py",
    "tests/test_aether_v5_athanasia.py",
]


def run_audit() -> dict:
    findings = []
    file_counts = {}
    for rel in TARGET_PATHS:
        fp = ROOT / rel
        if not fp.exists():
            findings.append({"file": rel, "error": "missing_file"})
            continue
        src = fp.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=rel)
        asserts = [node.lineno for node in ast.walk(tree) if isinstance(node, ast.Assert)]
        file_counts[rel] = len(asserts)
        if asserts:
            findings.append({"file": rel, "assert_lines": asserts})

    report = {
        "version": "5.0.0",
        "audit": "ALETHEIA_AST_ASSERTION_AUDIT",
        "audited_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "files_scanned": len(file_counts),
        "total_assert_nodes": sum(file_counts.values()),
        "file_assert_counts": file_counts,
        "findings": findings,
        "evidence_class": "OBSERVED",
        "VERDICT": "PASS" if (not findings and sum(file_counts.values()) == 0) else "FAIL",
    }
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", type=Path, default=RELEASE_DIR / "ALETHEIA_ASSERTION_AUDIT.json")
    args = ap.parse_args()
    rep = run_audit()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(rep, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(rep, indent=2), flush=True)
    return 0 if rep["VERDICT"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
