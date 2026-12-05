#!/usr/bin/env python3
"""ZKAEDI AETHER v5.1.0 ("ATHANASIA II") — Standalone External Consumer Release Verifier CLI.

Verifies an archive ZIP, its detached 2-of-3 hybrid signature (.hybrid_sig.json),
an out-of-band EXTERNAL_ROOT_ANCHOR.json (+ optional pinned canonical anchor SHA-256),
and optionally GitHub SLSA Build Provenance via `gh attestation verify`.
ZERO Python assert statements.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERIFIER = ROOT / "releases" / "aether-v5.1-athanasia" / "ATHANASIA_II_INDEPENDENT_VERIFIER.py"


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify AETHER v5.1.0 ATHANASIA II release ZIP + Hybrid Signature + Optional SLSA Attestation")
    ap.add_argument("--zip", type=Path, required=True)
    ap.add_argument("--hybrid-sig", type=Path, required=True)
    ap.add_argument("--trust-anchor", type=Path, required=True)
    ap.add_argument("--expected-anchor-sha256", default="")
    ap.add_argument("--expected-zip-sha256", default="")
    ap.add_argument("--verify-gh-attestation", action="store_true")
    ap.add_argument("--repo", default="invariantzkaedi/zcc-bootstrap-compiler")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    zip_p = args.zip.resolve()
    actual_sha = hashlib.sha256(zip_p.read_bytes()).hexdigest()
    if args.expected_zip_sha256 and actual_sha != args.expected_zip_sha256.lower():
        print(json.dumps({"VERDICT": "FAIL", "error": f"ZIP SHA-256 mismatch: {actual_sha} != {args.expected_zip_sha256}"}, indent=2))
        return 1

    cmd = [
        sys.executable, "-O", "-B", "-W", "error::ResourceWarning",
        str(VERIFIER),
        "--zip", str(zip_p),
        "--hybrid-sig", str(args.hybrid_sig.resolve()),
        "--trust-anchor", str(args.trust_anchor.resolve()),
    ]
    if args.expected_anchor_sha256:
        cmd.extend(["--expected-anchor-sha256", args.expected_anchor_sha256])
    if args.self_test:
        cmd.append("--self-test")

    rc = subprocess.call(cmd)
    if rc != 0:
        return rc

    if args.verify_gh_attestation:
        gh_bin = shutil.which("gh") or r"C:\Program Files\GitHub CLI\gh.exe"
        if not Path(gh_bin).exists() and shutil.which("gh") is None:
            print(json.dumps({"VERDICT": "FAIL", "error": "gh CLI not found for SLSA attestation verification"}, indent=2))
            return 1
        att = subprocess.run([gh_bin, "attestation", "verify", str(zip_p), "--repo", args.repo, "--format", "json"], capture_output=True, text=True)
        if att.returncode != 0:
            print(json.dumps({"VERDICT": "FAIL", "error": f"gh attestation verify failed: {att.stderr}"}, indent=2))
            return 1
        print(json.dumps({"gh_attestation_verified": True, "archive_sha256": actual_sha, "repo": args.repo}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
