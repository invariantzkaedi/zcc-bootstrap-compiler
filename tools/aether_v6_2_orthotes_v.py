#!/usr/bin/env python3
"""
ORTHOTES V — Portable Raw + DWARF-Normalized Bootstrap Fingerprints.
Preserves scripts/log_bootstrap_hash.sh and existing BOOTSTRAP_BASELINES.tsv rows untouched.
Zero Python assert statements per ZCC-EF-0.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "releases" / "aether-v6.2-akephalos" / "ORTHOTES_V_BOOTSTRAP_AUDIT.json"
EXPECTED_LEDGER_SHA256 = "ce504fd6ae53e5e198505ba3a855ec1eeb7014c828ea14c1b318a7decaa8fd38"


def require(cond: bool, msg: str) -> None:
    if not cond:
        raise RuntimeError(msg)


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def normalize_dwarf_asm(asm_bytes: bytes) -> tuple[bytes, str]:
    txt = asm_bytes.decode("utf-8", errors="replace")
    m = re.search(r'^\s*\.file\s+1\s+"([^"]+)"', txt, re.M)
    orig_dir = m.group(1) if m else ""
    norm_txt = re.sub(
        r'^(\s*\.file\s+\d+\s+)"([^"]+?)/([^"/]+)"',
        r'\1"<REPO_ROOT>/\3"',
        txt,
        flags=re.M,
    )
    return norm_txt.encode("utf-8"), orig_dir


def main() -> int:
    ap = argparse.ArgumentParser(description="ORTHOTES V Portable Bootstrap Fingerprint Audit")
    ap.add_argument("--output", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()

    require(os.name != "nt", "Run ORTHOTES V inside POSIX Linux / WSL2")
    ledger = ROOT / "BOOTSTRAP_BASELINES.tsv"
    script = ROOT / "scripts" / "log_bootstrap_hash.sh"
    require(ledger.is_file() and script.is_file(), "Missing ledger or log_bootstrap_hash.sh")
    require(sha256_bytes(ledger.read_bytes().replace(b"\r\n", b"\n")) == EXPECTED_LEDGER_SHA256, "BOOTSTRAP_BASELINES.tsv mismatch")

    res = subprocess.run(
        ["bash", "scripts/log_bootstrap_hash.sh", "--check"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=360,
    )
    require(res.returncode == 0, f"log_bootstrap_hash.sh --check failed ({res.returncode}):\n{res.stdout}\n{res.stderr}")
    require("BOOTSTRAP_HASH_EXIT=0" in res.stdout, "Missing BOOTSTRAP_HASH_EXIT=0")

    zcc2s = ROOT / "zcc2.s"
    zcc3s = ROOT / "zcc3.s"
    require(zcc2s.is_file() and zcc3s.is_file(), "Missing zcc2.s / zcc3.s")
    cmp_res = subprocess.run(["cmp", "-s", "zcc2.s", "zcc3.s"], cwd=str(ROOT))
    require(cmp_res.returncode == 0, "zcc2.s != zcc3.s")

    raw_bytes = zcc2s.read_bytes()
    raw_md5 = hashlib.md5(raw_bytes).hexdigest()
    raw_sha256 = sha256_bytes(raw_bytes)
    norm_bytes, dwarf_dir = normalize_dwarf_asm(raw_bytes)
    norm_sha256 = sha256_bytes(norm_bytes)
    norm_md5 = hashlib.md5(norm_bytes).hexdigest()

    report = {
        "schema": "ZKAEDI_ORTHOTES_V_BOOTSTRAP_AUDIT_V1",
        "version": "6.2.0",
        "authority": "ORTHOTES_V",
        "log_bootstrap_hash_check_exit": res.returncode,
        "bootstrap_baselines_tsv_sha256": EXPECTED_LEDGER_SHA256,
        "cmp_zcc2s_zcc3s_identical": True,
        "raw_zcc2s": {"md5": raw_md5, "sha256": raw_sha256, "dwarf_file_1": dwarf_dir},
        "normalized_zcc2s": {"md5": norm_md5, "sha256": norm_sha256, "rule": "Replace .file <dir>/<file> with <REPO_ROOT>/<file>"},
        "stdout": res.stdout.strip(),
        "verdict": "PASS",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes((json.dumps(report, indent=2) + "\n").encode("utf-8"))
    print(json.dumps({"orthotes_v": "PASS", "raw_md5": raw_md5, "normalized_sha256": norm_sha256}, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
