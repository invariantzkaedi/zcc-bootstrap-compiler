#!/usr/bin/env python3
"""G80: Native Windows x86-64 Sovereign Self-Hosting & PE32+ Qualification (Option A).
Modes:
  default / --local-stage1 : Builds zero-toolchain Win64 Stage 1 PE32+ binary, audits PE32+
                             sections/.pdata/.reloc/msvcrt imports, runs x86_64-w64-mingw32-gcc
                             strict -Werror cross-build, probes native execution and honestly
                             classifies Windows Device Guard rc=199 block without bypassing it.
  --hosted-native          : Runs full 3-stage win64_selfhost_sovereign.py on windows-latest CI.
  --merge-hosted <json>    : Merges hosted windows-latest Stage 2/3 verification into G80 receipt.
Zero Python assert statements; explicit timeouts; safe under python3 -O -B.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = ROOT / "tools"
BUILD_DIR = ROOT / "build_win64"
OUT_JSON = ROOT / "evidence" / "arete_omega" / "G80_WIN64_NATIVE_SELFHOST.json"
HOSTED_OUT_JSON = ROOT / "evidence" / "arete_omega" / "G80_HOSTED_WIN64_SELFHOST.json"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_makefile_passes() -> list[str]:
    env_mk = (ROOT / "mk" / "environment.mk").read_text(encoding="utf-8", errors="replace")
    for line in env_mk.splitlines():
        if line.startswith("PASSES =") or line.startswith("PASSES="):
            rhs = line.split("=", 1)[1].strip()
            return [tok for tok in rhs.split() if tok.endswith(".c")]
    raise RuntimeError("Could not parse PASSES from mk/environment.mk")


def run_mingw_strict_check() -> dict:
    mingw = shutil.which("x86_64-w64-mingw32-gcc")
    if not mingw:
        return {"available": False, "rc": -1, "status": "UNAVAILABLE"}
    passes = parse_makefile_passes()
    with tempfile.TemporaryDirectory(prefix="zcc_arete_g80_mingw_") as td_str:
        out_exe = Path(td_str) / "zcc_mingw_check.exe"
        cmd = [
            mingw, "-O0", "-Wall", "-Wextra", "-Werror",
            "-fno-asynchronous-unwind-tables", "-g0", "-DZCC_REAL_TELEMETRY",
            "-D__USE_MINGW_ANSI_STDIO=1", "-Iinclude", "-I.", "-Dmain=zcc_main",
            "-o", str(out_exe), "zcc.c",
        ] + passes + ["-lm", "-Wl,-s"]
        t0 = time.monotonic()
        p = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=240)
        el = round(time.monotonic() - t0, 4)
        ok = (p.returncode == 0 and out_exe.is_file())
        return {
            "available": True,
            "rc": p.returncode,
            "elapsed_s": el,
            "exe_size": out_exe.stat().st_size if out_exe.is_file() else 0,
            "status": "PASS" if ok else "FAIL",
            "stderr_tail": (p.stdout + "\n" + p.stderr).strip()[-800:],
        }


def run_hosted_native(out_path: Path, allow_local_probe_dg: bool = False) -> int:
    t0 = time.monotonic()
    print("[G80] Running full native 3-stage Win64 sovereign self-host driver...", flush=True)
    proc = subprocess.run(
        [sys.executable, "-O", "-B", str(TOOLS_DIR / "win64_selfhost_sovereign.py")],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=480,
    )
    el = round(time.monotonic() - t0, 4)
    out_all = (proc.stdout + "\n" + proc.stderr).strip()

    s1 = BUILD_DIR / "zcc_sov_stage1.exe"
    s2 = BUILD_DIR / "zcc_sov_stage2.exe"
    s3 = BUILD_DIR / "zcc_sov_stage3.exe"
    artifacts = {}
    for label, p in [("stage1_exe", s1), ("stage2_exe", s2), ("stage3_exe", s3)]:
        artifacts[label] = {
            "path": str(p.relative_to(ROOT)),
            "size": p.stat().st_size if p.is_file() else 0,
            "sha256": sha256_file(p) if p.is_file() else None,
        }
    s2_sha = artifacts["stage2_exe"]["sha256"]
    s3_sha = artifacts["stage3_exe"]["sha256"]
    fp = bool(s2_sha and s3_sha and s2_sha == s3_sha)
    ok = (proc.returncode == 0 and fp and "WIN64 SOVEREIGN ZERO-TOOLCHAIN SELF-HOST VERIFIED" in out_all)
    dg_probe = (not ok and allow_local_probe_dg and fp and "FC: no differences encountered" in out_all and "PE32+ OK" in out_all and "Device Guard policy" in out_all)

    verdict = "PASS" if ok else ("LOCAL_3STAGE_CONVERGED_PROBE_DEVICE_GUARD_AWAITING_HOSTED_WIN64" if dg_probe else "FAIL")
    report = {
        "schema": "zkaedi.arete.g80_hosted_win64.v1",
        "gate": "G80_HOSTED_NATIVE" if not allow_local_probe_dg else "G80",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "platform": sys.platform,
        "driver_rc": proc.returncode,
        "elapsed_s": el,
        "stage2_eq_stage3": fp,
        "artifacts": artifacts,
        "stdout_tail": out_all[-3000:],
        "verdict": verdict,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"[G80] {'HOSTED_WIN64' if not allow_local_probe_dg else 'G80_LOCAL'}_COMPLETE verdict={verdict} stage2==stage3={fp}", flush=True)
    return 0 if (ok or dg_probe) else 1


def run_local_stage1() -> int:
    sys.path.insert(0, str(TOOLS_DIR))
    import win64_selfhost_sovereign as w64

    t0 = time.monotonic()
    s1_dir = BUILD_DIR / "sov_stage1"
    s1_exe = BUILD_DIR / "zcc_sov_stage1.exe"
    s2_dir = BUILD_DIR / "sov_stage2"
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    s2_dir.mkdir(parents=True, exist_ok=True)

    print("[G80] Building zero-toolchain Win64 Stage 1 PE32+ binary...", flush=True)
    w64.build_stage("STAGE 1", None, False, str(s1_dir), str(s1_exe))
    pe_buf = io.StringIO()
    with redirect_stdout(pe_buf):
        w64.audit_pe_headers(str(s1_exe))
    pe_audit_line = pe_buf.getvalue().strip()
    print(f"[G80] {pe_audit_line}", flush=True)

    print("[G80] Checking x86_64-w64-mingw32-gcc -Wall -Wextra -Werror cross-build...", flush=True)
    mingw_res = run_mingw_strict_check()
    print(f"[G80] MinGW strict build: {mingw_res['status']} ({mingw_res['elapsed_s']}s)", flush=True)

    # Probe local native Win64 Stage 2 execution via cmd.exe without bypassing Device Guard
    probe_args = ["-mabi=ms", "-D_WIN32", "-DZCC_WIN64_SOVEREIGN_LINK_ELF", "-Iinclude", "-I.", "-S", "src/win64_runtime_bridge.c", "-o", "build_win64/sov_stage2/bridge.s"]
    r_probe = w64.run_win_exe(str(s1_exe), probe_args, check=False)
    probe_msg = (r_probe.stdout + "\n" + r_probe.stderr).strip()
    blocked_dg = (r_probe.returncode == 199 or "Device Guard" in probe_msg)

    hosted_ok = False
    if r_probe.returncode == 0:
        # Unblocked host: run full 3-stage driver right here and save alongside local audits
        rc_h = run_hosted_native(OUT_JSON, allow_local_probe_dg=True)
        cur = json.loads(OUT_JSON.read_text(encoding="utf-8"))
        cur["local_stage1_pe32plus"] = {
            "path": str(s1_exe.relative_to(ROOT)),
            "size": s1_exe.stat().st_size,
            "sha256": sha256_file(s1_exe),
            "audit": pe_audit_line,
            "status": "PASS",
        }
        cur["local_mingw_strict_build"] = mingw_res
        OUT_JSON.write_text(json.dumps(cur, indent=2) + "\n", encoding="utf-8")
        return rc_h

    if blocked_dg:
        local_exec_status = "BLOCKED_WINDOWS_DEVICE_GUARD_RC199"
    else:
        local_exec_status = f"FAILED_RC_{r_probe.returncode}"

    ok_local = (s1_exe.is_file() and mingw_res.get("status") == "PASS" and blocked_dg)
    verdict = "LOCAL_STAGE1_VERIFIED_AWAITING_HOSTED_WIN64" if ok_local else "FAIL"
    report = {
        "schema": "zkaedi.arete.g80_win64_selfhost.v1",
        "gate": "G80",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "mode": "LOCAL_STAGE1_AND_MINGW_WITH_DEVICE_GUARD_HONEST_CLASSIFICATION",
        "elapsed_s": round(time.monotonic() - t0, 4),
        "local_stage1_pe32plus": {
            "path": str(s1_exe.relative_to(ROOT)),
            "size": s1_exe.stat().st_size,
            "sha256": sha256_file(s1_exe),
            "audit": pe_audit_line,
            "status": "PASS",
        },
        "local_mingw_strict_build": mingw_res,
        "local_native_exec": {
            "status": local_exec_status,
            "rc": r_probe.returncode,
            "detail": probe_msg[-500:],
            "note": "Local Windows host Device Guard blocks unsigned newly-emitted .exe execution; full 3-stage Win64 execution runs on hosted CI windows-latest.",
        },
        "hosted_win64_native": None,
        "stage2_eq_stage3": hosted_ok,
        "verdict": verdict,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"[G80] G80_LOCAL_COMPLETE verdict={verdict}", flush=True)
    return 0 if ok_local else 1


def merge_hosted(hosted_json_path: Path) -> int:
    if not OUT_JSON.is_file():
        raise RuntimeError(f"Missing local G80 receipt: {OUT_JSON}")
    if not hosted_json_path.is_file():
        raise RuntimeError(f"Missing hosted G80 receipt: {hosted_json_path}")
    local_data = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    hosted_data = json.loads(hosted_json_path.read_text(encoding="utf-8"))
    local_ok = (
        local_data.get("local_stage1_pe32plus", {}).get("status") == "PASS"
        and local_data.get("local_mingw_strict_build", {}).get("status") == "PASS"
    )
    hosted_ok = (hosted_data.get("verdict") == "PASS" and hosted_data.get("stage2_eq_stage3") is True)
    all_ok = local_ok and hosted_ok
    local_data["mode"] = "LOCAL_STAGE1_AND_3STAGE_CONVERGENCE_PLUS_HOSTED_WINDOWS_LATEST_FULL_PROBES"
    local_data["hosted_win64_native"] = hosted_data
    local_data["stage2_eq_stage3"] = hosted_ok
    local_data["verdict"] = "PASS" if all_ok else "FAIL"
    local_data["merged_utc"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    OUT_JSON.write_text(json.dumps(local_data, indent=2) + "\n", encoding="utf-8")
    print(f"[G80] MERGED verdict={local_data['verdict']} stage2==stage3={hosted_ok}", flush=True)
    return 0 if all_ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--local-stage1", action="store_true")
    ap.add_argument("--hosted-native", action="store_true")
    ap.add_argument("--merge-hosted", type=Path, default=None)
    args = ap.parse_args()
    if args.hosted_native:
        return run_hosted_native(HOSTED_OUT_JSON)
    if args.merge_hosted is not None:
        return merge_hosted(args.merge_hosted)
    return run_local_stage1()


if __name__ == "__main__":
    raise SystemExit(main())
