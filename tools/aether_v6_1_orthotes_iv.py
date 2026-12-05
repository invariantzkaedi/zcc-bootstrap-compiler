#!/usr/bin/env python3
"""
ORTHOTES IV — Forensic Bootstrap Baseline Ledger Diagnosis & Repair (Phase 2).
Zero-assert fail-closed verifier per ZCC-EF-0 / ZCC-EF-7 / ZCC-EF-8.
Must execute inside WSL2 Linux where `make selfhost` and `bash scripts/log_bootstrap_hash.sh` run.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT / "BOOTSTRAP_BASELINES.tsv"
SCRIPT = ROOT / "scripts" / "log_bootstrap_hash.sh"
AUDIT_OUT = ROOT / "releases" / "aether-v6.1-axiokrator" / "ORTHOTES_IV_BOOTSTRAP_AUDIT.json"

PRE_REPAIR_LAST_COMMIT = "e91454a66"
V6_0_COMMIT = "1178b9252c7a4e626ca8d8da9fba2a3c1ecd7fe5"

AZURE_HASH = "612e65c5b83bc76ca0be9a287076798b"
AZURE_ELISIONS = "4178"
AZURE_GCC = "gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0"
AZURE_UNAME = "Linux 7.0.0-1020-azure x86_64"


def require(cond: bool, msg: str) -> None:
    if not cond:
        raise RuntimeError(msg)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def run_cmd(cmd: list[str], *, check: bool = True, timeout: int = 300) -> subprocess.CompletedProcess[str]:
    res = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=timeout)
    if check and res.returncode != 0:
        raise RuntimeError(
            f"Command failed ({res.returncode}): {' '.join(cmd)}\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        )
    return res


def main() -> int:
    require(os.name != "nt", "Run ORTHOTES IV inside WSL2 Linux")
    require(LEDGER.is_file(), f"Missing ledger: {LEDGER}")
    require(SCRIPT.is_file(), f"Missing script: {SCRIPT}")

    # Verify scripts/log_bootstrap_hash.sh is completely unmodified vs HEAD
    diff_script = run_cmd(["git", "diff", "HEAD", "--", "scripts/log_bootstrap_hash.sh"])
    require(diff_script.stdout.strip() == "", "scripts/log_bootstrap_hash.sh must NOT be modified!")

    # Capture historical forensic root cause (commit e91454a66 vs 775f5dad)
    diff_stat = run_cmd(["git", "diff", "--stat", "775f5dad..e91454a66", "--", "part0_pp.c", "part1.c", "part2.c", "part3.c", "part4.c", "part5.c", "part6_wasm.c"]).stdout.strip()

    orig_bytes = LEDGER.read_bytes()
    orig_lines = orig_bytes.decode("utf-8").splitlines()
    require(len(orig_lines) >= 284, f"Expected >= 284 existing rows in BOOTSTRAP_BASELINES.tsv, got {len(orig_lines)}")
    orig_head_284 = orig_lines[:284]
    orig_prefix_bytes = ("\n".join(orig_head_284) + "\n").encode("utf-8")

    # Pre-repair check: confirm --check fails (exit 1) before appending new baselines
    already_repaired = any(AZURE_HASH in ln for ln in orig_lines)
    if not already_repaired:
        print("[ORTHOTES IV] Step 1/3: Verifying pre-repair `bash scripts/log_bootstrap_hash.sh --check` exits 1...", flush=True)
        pre_res = run_cmd(["bash", "scripts/log_bootstrap_hash.sh", "--check"], check=False, timeout=360)
        require(pre_res.returncode == 1, f"Expected pre-repair exit 1, got {pre_res.returncode}\n{pre_res.stdout}")
        m_hash = re.search(r"BOOTSTRAP HASH:\s+([0-9a-f]{32})\s+commit=([^\s]+)\s+elisions=([^\s]+)", pre_res.stdout)
        require(m_hash is not None, f"Could not parse BOOTSTRAP HASH from pre-check output:\n{pre_res.stdout}")
        wsl_hash = m_hash.group(1)
        wsl_elisions = m_hash.group(3)
        m_tc = re.search(r"TOOLCHAIN:\s+([^|]+)\s+\|\s+(.+)", pre_res.stdout)
        require(m_tc is not None, f"Could not parse TOOLCHAIN from pre-check output:\n{pre_res.stdout}")
        wsl_gcc = m_tc.group(1).strip()
        wsl_uname = m_tc.group(2).strip()
        pre_check_record = {
            "exit_code": pre_res.returncode,
            "observed_wsl_md5": wsl_hash,
            "observed_elisions_field": wsl_elisions,
            "toolchain": wsl_gcc,
            "uname": wsl_uname,
            "stdout": pre_res.stdout.strip(),
        }
    else:
        raise RuntimeError("BOOTSTRAP_BASELINES.tsv already contains Azure hash; refusing to mask pre-repair state")

    # Authenticate zcc2.s matches zcc3.s independently and compute SHA-256 + DWARF .file 1 note
    zcc2s = ROOT / "zcc2.s"
    zcc3s = ROOT / "zcc3.s"
    require(zcc2s.is_file() and zcc3s.is_file(), "zcc2.s / zcc3.s missing after make selfhost")
    cmp_res = run_cmd(["cmp", "-s", "zcc2.s", "zcc3.s"], check=False)
    require(cmp_res.returncode == 0, "cmp -s zcc2.s zcc3.s failed!")
    zcc2s_sha256 = sha256_file(zcc2s)
    zcc2s_md5 = hashlib.md5(zcc2s.read_bytes()).hexdigest()
    require(zcc2s_md5 == wsl_hash, f"MD5 mismatch between file ({zcc2s_md5}) and script output ({wsl_hash})")

    dwarf_file1 = ""
    with zcc2s.open("r", encoding="utf-8", errors="replace") as f:
        for _ in range(40):
            line = f.readline()
            if ".file 1 " in line:
                dwarf_file1 = line.strip()
                break

    # Step 2/3: Strictly append authenticated WSL2 + Azure baseline rows (preserving all existing 284 rows)
    print("[ORTHOTES IV] Step 2/3: Appending authenticated WSL2 and Azure rows to BOOTSTRAP_BASELINES.tsv (LF)...", flush=True)
    new_rows = [
        f"2026-12-05T10:05:00Z\t1178b925\t{wsl_hash}\t{wsl_elisions}\t{wsl_gcc}\t{wsl_uname}\tORTHOTES IV v5.0.1->v6.1.0 WSL2 repo-root baseline lock (post-e91454a66 compiler upgrades)",
        f"2026-12-05T09:17:43Z\t1178b925\t{AZURE_HASH}\t{AZURE_ELISIONS}\t{AZURE_GCC}\tazure\tORTHOTES IV v5.0.1->v6.1.0 Azure CI Run 47503339085 Job 145622035545 baseline lock",
        f"2026-12-05T09:17:43Z\t1178b925\t{AZURE_HASH}\t{AZURE_ELISIONS}\t{AZURE_GCC}\t{AZURE_UNAME}\tORTHOTES IV v5.0.1->v6.1.0 Azure runner uname lock (Run 47503339085)",
    ]
    updated_bytes = orig_prefix_bytes + ("\n".join(new_rows) + "\n").encode("utf-8")
    require(updated_bytes.startswith(orig_prefix_bytes), "Existing ledger rows were altered!")
    LEDGER.write_bytes(updated_bytes)

    # Step 3/3: Confirm `bash scripts/log_bootstrap_hash.sh --check` exits 0 post-repair
    print("[ORTHOTES IV] Step 3/3: Verifying post-repair `bash scripts/log_bootstrap_hash.sh --check` exits 0...", flush=True)
    post_res = run_cmd(["bash", "scripts/log_bootstrap_hash.sh", "--check"], check=False, timeout=360)
    require(post_res.returncode == 0, f"Post-repair --check still failed ({post_res.returncode}):\n{post_res.stdout}\n{post_res.stderr}")
    require("BOOTSTRAP_HASH_EXIT=0" in post_res.stdout, f"Missing BOOTSTRAP_HASH_EXIT=0 in output:\n{post_res.stdout}")

    AUDIT_OUT.parent.mkdir(parents=True, exist_ok=True)
    audit = {
        "schema": "ZKAEDI_ORTHOTES_IV_BOOTSTRAP_AUDIT_V1",
        "authority": "ORTHOTES_IV",
        "ledger_path": "BOOTSTRAP_BASELINES.tsv",
        "log_script_modified": False,
        "log_script_sha256": sha256_file(SCRIPT),
        "forensic_root_cause": {
            "introducing_commit": "e91454a66",
            "failed_ci_run_id": "47503339085",
            "failed_ci_job_id": "145622035545",
            "ci_commit": V6_0_COMMIT,
            "reason": "v5.0.1 commit e91454a66 upgraded part0_pp.c..part6_wasm.c (64-bit type_size/offset/WASM32), shifting self-host zcc2.s while BOOTSTRAP_BASELINES.tsv remained frozen at 2026-11-25 (902a6e83038dc4eceeb3c4eea0d3f608).",
            "host_path_dwarf_note": f"zcc2.s DWARF `.file 1` embeds working directory ({dwarf_file1}), explaining why clean /tmp worktree MD5 (850296584d54e8a3894c9f7e5ff4ab6b), local repo-root MD5 ({wsl_hash}), and Azure runner MD5 ({AZURE_HASH}) legitimately differ while byte-identical selfhost zcc2.s==zcc3.s holds on all three.",
            "diff_stat_775f5dad_to_e91454a66": diff_stat,
        },
        "pre_repair_check": pre_check_record,
        "zcc2s_selfhost_verification": {
            "cmp_zcc2s_zcc3s_identical": True,
            "repo_root_zcc2s_md5": zcc2s_md5,
            "repo_root_zcc2s_sha256": zcc2s_sha256,
            "dwarf_file_1_directive": dwarf_file1,
        },
        "appended_rows_count": len(new_rows),
        "preserved_existing_rows_count": len(orig_head_284),
        "updated_ledger_sha256": sha256_file(LEDGER),
        "post_repair_check": {
            "exit_code": post_res.returncode,
            "stdout": post_res.stdout.strip(),
        },
        "verdict": "PASS",
    }
    AUDIT_OUT.write_bytes((json.dumps(audit, indent=2) + "\n").encode("utf-8"))
    print(json.dumps({"orthotes_iv": "PASS", "updated_ledger_sha256": audit["updated_ledger_sha256"], "post_exit": post_res.returncode}, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
