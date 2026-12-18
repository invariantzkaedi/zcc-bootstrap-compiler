#!/home/ZKAEDI/.venv/bin/python
"""
EPANORTHOSIS - SPHRAGIS OMEGA - Gate G40 (F-05):
  Cleanroom Linux & Exact Windows 11 Binary Identity Binding:
  - Exports clean git HEAD into /tmp/sphragis_g40_linux -> strict zero-warning GCC build
    matching WT/zcc SHA-256 + Stage 2 == Stage 3 + x86_64/AArch64 probes + rustc build
  - MinGW cross-builds zcc_sphragis_win64.exe -> D:\\zcc-sphragis-capsule\\binaries\\
  - Emits two PE32+ probes (g40_cross_fp_align.exe, g40_cross_hello.exe) and verifies headers
  - Consumes --win-result-json from native Windows 11 Python 3.12 execution binding EVERY
    artifact's exact SHA-256 to its exact observed outcome (EXECUTED_NATIVE vs BLOCKED_BY_OS_POLICY)
    without substitution or OS-policy bypass.

Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import shutil
import struct
import subprocess
import time
from pathlib import Path

WT = Path("/mnt/d/zcc-sphragis-wt")
EV_DIR = WT / "evidence" / "sphragis_omega"
CAP_DIR = Path("/mnt/d/zcc-sphragis-capsule")
CAP_BIN = CAP_DIR / "binaries"
PROBE_DIR = CAP_BIN / "g40_probes"
ASSIGNED_AT_SPHRAGIS = "2026-12-18T02:20:00Z"


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while True:
            b = f.read(65536)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def check_pe32plus_header(p: Path) -> dict:
    if not p.is_file():
        return {"exists": False, "pe32plus_valid": False}
    b = p.read_bytes()
    lfa = struct.unpack_from("<I", b, 0x3C)[0] if len(b) >= 64 else 0
    sig = len(b) >= lfa + 26 and b[:2] == b"MZ" and b[lfa : lfa + 4] == b"PE\x00\x00"
    mach = struct.unpack_from("<H", b, lfa + 4)[0] if sig else 0
    magic = struct.unpack_from("<H", b, lfa + 24)[0] if sig else 0
    return {
        "exists": True,
        "bytes": len(b),
        "sha256": sha256_file(p),
        "pe_machine_hex": hex(mach),
        "pe_magic_hex": hex(magic),
        "pe32plus_valid": bool(sig and mach == 0x8664 and magic == 0x020B),
    }


def export_clean_head(dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True, exist_ok=True)
    raw = subprocess.check_output(["git", "-c", "safe.directory=*", "-C", str(WT), "archive", "--format=tar", "HEAD"], timeout=120)
    subprocess.run(["tar", "-xf", "-", "-C", str(dst)], input=raw, check=True, timeout=120)


def main() -> int:
    t0 = time.monotonic()
    ap = argparse.ArgumentParser()
    ap.add_argument("--prepare-only", action="store_true", help="Run Linux cleanroom, MinGW build & stage probes before Win11 probe")
    ap.add_argument("--win-result-json", default="", help="Path to native Win11 probe JSON")
    args = ap.parse_args()

    EV_DIR.mkdir(parents=True, exist_ok=True)
    CAP_BIN.mkdir(parents=True, exist_ok=True)
    PROBE_DIR.mkdir(parents=True, exist_ok=True)

    wt_zcc_sha = sha256_file(WT / "zcc")
    CAP_BIN.joinpath("zcc_sphragis_linux").unlink(missing_ok=True)
    shutil.copy2(WT / "zcc", CAP_BIN / "zcc_sphragis_linux")
    head_commit = subprocess.check_output(["git", "-c", "safe.directory=*", "-C", str(WT), "rev-parse", "HEAD"], text=True).strip()

    # 1. Linux cleanroom
    print("[G40:LINUX] Exporting clean HEAD -> /tmp/sphragis_g40_linux...", flush=True)
    lin_dir = Path("/tmp/sphragis_g40_linux")
    try:
        export_clean_head(lin_dir)
        mk = subprocess.run(["make", "-j4", "STRICT_WARNINGS=1", "CC=gcc", "zcc"], cwd=str(lin_dir), capture_output=True, text=True, timeout=300)
        warns = [ln for ln in (mk.stdout + "\n" + mk.stderr).splitlines() if ": warning:" in ln]
        rebuilt_sha = sha256_file(lin_dir / "zcc") if (lin_dir / "zcc").is_file() else ""
        sha_match = (rebuilt_sha == wt_zcc_sha)

        subprocess.run(["make", "zcc.c"], cwd=str(lin_dir), check=True, capture_output=True, timeout=120)
        subprocess.run(["./zcc", "-O2", "zcc.c", "-o", "zcc2"], cwd=str(lin_dir), check=True, capture_output=True, timeout=240)
        subprocess.run(["./zcc", "-O2", "-S", "zcc.c", "-o", "zcc2.s"], cwd=str(lin_dir), check=True, capture_output=True, timeout=240)
        subprocess.run(["./zcc2", "-O2", "-S", "zcc.c", "-o", "zcc3.s"], cwd=str(lin_dir), check=True, capture_output=True, timeout=240)
        s_match = (sha256_file(lin_dir / "zcc2.s") == sha256_file(lin_dir / "zcc3.s"))

        probe_c = lin_dir / "g40_probe.c"
        probe_c.write_text('#include <stdio.h>\nint main(void){ double z=-0.0; printf("G40_LIN=%d:%d\\n", !z, !!z); return 0; }\n', encoding="utf-8")
        subprocess.run(["./zcc", "-O2", str(probe_c), "-o", "g40_probe"], cwd=str(lin_dir), check=True, capture_output=True, timeout=60)
        px = subprocess.run(["./g40_probe"], cwd=str(lin_dir), capture_output=True, text=True, check=True, timeout=20).stdout.strip()

        subprocess.run(["./zcc", "--target=aarch64", "-S", str(probe_c), "-o", "g40_a64.s"], cwd=str(lin_dir), check=True, capture_output=True, timeout=60)
        subprocess.run(["aarch64-linux-gnu-gcc", "-static", "g40_a64.s", "-o", "g40_a64"], cwd=str(lin_dir), check=True, capture_output=True, timeout=60)
        pa = subprocess.run(["qemu-aarch64", "./g40_a64"], cwd=str(lin_dir), capture_output=True, text=True, check=True, timeout=20).stdout.strip()

        r_bin = lin_dir / "sphragis_rust_verifier"
        r_rc = subprocess.run(["/home/ZKAEDI/.cargo/bin/rustc", "-O", "-D", "warnings", str(lin_dir / "tools" / "sphragis_rust_verifier" / "src" / "main.rs"), "-o", str(r_bin)], capture_output=True, text=True, timeout=120)
        lin_ok = (mk.returncode == 0 and len(warns) == 0 and sha_match and s_match and px == "G40_LIN=1:0" and pa == "G40_LIN=1:0" and r_rc.returncode == 0 and r_bin.is_file())
        lin_res = {
            "source_commit": head_commit,
            "build_rc": mk.returncode,
            "warnings": len(warns),
            "rebuilt_sha256": rebuilt_sha,
            "matches_wt_zcc": sha_match,
            "stage2_eq_stage3_s": s_match,
            "x86_probe_stdout": px,
            "aarch64_qemu_stdout": pa,
            "rust_verifier_compile_rc": r_rc.returncode,
            "linux_rust_verifier_sha256": sha256_file(r_bin) if r_bin.is_file() else "",
            "pass": lin_ok,
        }
    finally:
        shutil.rmtree(lin_dir, ignore_errors=True)
    print(f"  [G40:LINUX] pass={lin_res['pass']} sha_match={lin_res['matches_wt_zcc']}", flush=True)

    # 2. MinGW Cross-Build + Cross PE32+ probes
    print("[G40:MINGW] Cross-building zcc_sphragis_win64.exe & PE32+ probes...", flush=True)
    mw_dir = Path("/tmp/sphragis_g40_mingw")
    mw_ok = False
    mw_sha = ""
    mw_err = ""
    try:
        export_clean_head(mw_dir)
        rmw = subprocess.run(["make", "-j4", "CC=x86_64-w64-mingw32-gcc", "UNAME_S=MINGW64", "NO_STRIP=1", "zcc"], cwd=str(mw_dir), capture_output=True, text=True, timeout=300)
        if rmw.returncode == 0 and (mw_dir / "zcc").is_file():
            dst_exe = CAP_BIN / "zcc_sphragis_win64.exe"
            shutil.copy2(mw_dir / "zcc", dst_exe)
            mw_ok = True
            mw_sha = sha256_file(dst_exe)
        else:
            mw_err = rmw.stderr[-800:]
    finally:
        shutil.rmtree(mw_dir, ignore_errors=True)

    p1_c = PROBE_DIR / "g40_cross_fp_align.c"
    p1_c.write_text('#include <stdio.h>\n#include <stdint.h>\n_Alignas(64) int a64 = 7;\nint main(void){ double z=-0.0; printf("G40_WIN_FP=%d:%d:%llu\\n", !z, !!z, (unsigned long long)((uintptr_t)&a64 % 64U)); return 0; }\n', encoding="utf-8")
    p1_e = PROBE_DIR / "g40_cross_fp_align.exe"
    subprocess.run([str(WT / "zcc"), "-mabi=ms", "-O2", str(p1_c), "-o", str(p1_e)], check=True, capture_output=True, timeout=60)
    p1_hdr = check_pe32plus_header(p1_e)

    p2_c = PROBE_DIR / "g40_cross_hello.c"
    p2_c.write_text('#include <stdio.h>\nint main(void){ printf("G40_WIN_HELLO=42\\n"); return 0; }\n', encoding="utf-8")
    p2_e = PROBE_DIR / "g40_cross_hello.exe"
    subprocess.run([str(WT / "zcc"), "-mabi=ms", "-O2", str(p2_c), "-o", str(p2_e)], check=True, capture_output=True, timeout=60)
    p2_hdr = check_pe32plus_header(p2_e)

    if args.prepare_only:
        prep = {
            "source_commit": head_commit,
            "wt_zcc_sha256": wt_zcc_sha,
            "zcc_sphragis_win64_sha256": mw_sha,
            "linux_cleanroom": lin_res,
            "cross_probes": {"g40_cross_fp_align": p1_hdr, "g40_cross_hello": p2_hdr},
        }
        (CAP_BIN / "g40_prepare_state.json").write_text(json.dumps(prep, indent=2), encoding="utf-8")
        print(f"[G40:PREPARE] Ready win64={mw_sha[:16]}...", flush=True)
        return 0 if (lin_res["pass"] and mw_ok and p1_hdr["pe32plus_valid"] and p2_hdr["pe32plus_valid"]) else 1

    if not args.win_result_json:
        raise RuntimeError("Pass --prepare-only or --win-result-json")

    win_res = json.loads(Path(args.win_result_json).read_text(encoding="utf-8"))
    # Reconcile Win11 artifact SHA-256 bindings against staged binaries on disk
    rust_win_p = CAP_BIN / "sphragis_rust_verifier.exe"
    rust_win_sha = sha256_file(rust_win_p) if rust_win_p.is_file() else ""
    rust_win_bound = (
        win_res.get("rustc_compile_rc") == 0
        and win_res.get("rust_verifier_win_ran") is True
        and win_res.get("rust_verifier_win_sha256") == rust_win_sha
    )
    compiler_win_bound = (
        win_res.get("zcc_sphragis_win64_sha256") == mw_sha
        and win_res.get("native_windows_compiler_execution") in ("EXECUTED_NATIVE", "BLOCKED_BY_OS_POLICY")
    )
    artifacts = win_res.get("pe32plus_artifacts", [])
    artifacts_valid = (len(artifacts) >= 3) and all(
        len(a.get("sha256", "")) == 64
        and a.get("pe32plus_valid") is True
        and a.get("outcome") in ("EXECUTED_NATIVE", "BLOCKED_BY_OS_POLICY")
        for a in artifacts
    )
    # Cross-check cross-emitted SHA-256s match disk exact bytes
    sha_map = {a["name"]: a["sha256"] for a in artifacts}
    cross_shas_match = (
        sha_map.get("g40_cross_fp_align.exe") == p1_hdr["sha256"]
        and sha_map.get("g40_cross_hello.exe") == p2_hdr["sha256"]
    )

    checks = [
        {"id": "LINUX_CLEANROOM_STRICT_SELFHOST_AND_AARCH64", "pass": bool(lin_res["pass"])},
        {"id": "MINGW_WIN64_CROSS_BUILD_AND_PE32PLUS_HEADERS", "pass": bool(mw_ok and p1_hdr["pe32plus_valid"] and p2_hdr["pe32plus_valid"])},
        {"id": "NATIVE_WIN11_RUST_VERIFIER_SHA_AND_EXEC_BOUND", "sha256": rust_win_sha, "pass": rust_win_bound},
        {"id": "NATIVE_WIN11_COMPILER_SHA_AND_OUTCOME_BOUND", "sha256": mw_sha, "outcome": win_res.get("native_windows_compiler_execution"), "pass": compiler_win_bound},
        {"id": "ALL_PE32PLUS_ARTIFACTS_EXACT_SHA_OUTCOME_BOUND", "count": len(artifacts), "cross_shas_match": cross_shas_match, "pass": bool(artifacts_valid and cross_shas_match)},
    ]
    passed = sum(1 for c in checks if c["pass"])
    doc = {
        "gate": "G40_WINDOWS_IDENTITIES",
        "governing_rule_version": "ZCC-EF-7 v1.0.0",
        "evidence_tier": "E2",
        "evidence_tier_assigned_at": ASSIGNED_AT_SPHRAGIS,
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_sha256": wt_zcc_sha,
        "source_commit": head_commit,
        "no_prior_run_substitution": True,
        "os_policy_preserved_no_bypass": True,
        "linux_cleanroom": lin_res,
        "zcc_sphragis_win64_sha256": mw_sha,
        "sphragis_rust_verifier_win64_sha256": rust_win_sha,
        "native_windows_compiler_execution": win_res.get("native_windows_compiler_execution"),
        "windows11_cleanroom": win_res,
        "checks": checks,
        "total": len(checks),
        "passed": passed,
        "failed": len(checks) - passed,
        "timed_out": 0,
        "skipped": 0,
        "elapsed_s": round(time.monotonic() - t0, 2),
        "verdict": "PASS" if passed == len(checks) else "FAIL",
    }
    (EV_DIR / "G40_WINDOWS_IDENTITIES.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(f"[{doc['verdict']}] G40 complete ({passed}/{len(checks)}) in {doc['elapsed_s']}s", flush=True)
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
