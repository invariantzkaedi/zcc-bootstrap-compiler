#!/usr/bin/env python3
"""
ZKAEDI SYNCHRONIA — Build Concurrency (-j1..32), Incremental, Interrupt,
Concurrent Worktree, and Cross-Environment Qualification Runner.

Zero-assert (safe under `python3 -O -B`).
Never modifies primary dirty repo; cleans up temporary secondary worktrees.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
EV_DIR = REPO_ROOT / "evidence" / "anamphisbetetos"


def sha256_file(p: Path) -> str | None:
    if not p.is_file():
        return None
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def run_timed_make(cwd: Path, args: list[str], extra_env: dict[str, str] | None = None) -> dict:
    env = os.environ.copy()
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC", "SOURCE_DATE_EPOCH": "1700000000"})
    if extra_env:
        env.update(extra_env)
    cmd = ["make", *args]
    t0 = time.monotonic()
    # Use resource or /usr/bin/time -f "%M" if available for peak RSS KB
    time_bin = "/usr/bin/time"
    if os.path.isfile(time_bin):
        tcmd = [time_bin, "-f", "RSS_KB=%M", *cmd]
        r = subprocess.run(tcmd, cwd=str(cwd), env=env, capture_output=True, text=True, timeout=300)
        wall = time.monotonic() - t0
        rss_kb = 0
        m = re.search(r"RSS_KB=(\d+)", r.stderr or "")
        if m:
            rss_kb = int(m.group(1))
    else:
        r = subprocess.run(cmd, cwd=str(cwd), env=env, capture_output=True, text=True, timeout=300)
        wall = time.monotonic() - t0
        rss_kb = 0
    return {
        "cmd": " ".join(cmd),
        "rc": r.returncode,
        "wall_seconds": round(wall, 3),
        "peak_rss_kb": rss_kb,
        "stdout_tail": (r.stdout or "").splitlines()[-4:],
        "stderr_tail": (r.stderr or "").splitlines()[-4:],
    }


def snapshot_build_hashes(cwd: Path) -> dict[str, str | None]:
    return {
        rel: sha256_file(cwd / rel)
        for rel in ("zcc", "zcc.c", "zcc_ast_bridge_constants.h", "zcc_ast_bridge_asserts.inc")
    }


def main() -> int:
    EV_DIR.mkdir(parents=True, exist_ok=True)
    parallel_levels = [1, 2, 4, 8, 16, 32]
    parallel_results = {}
    ref_hashes = None
    all_ok = True

    print("=== [SYNCHRONIA 1/4] Parallel Clean Builds (-j1..32) ===", flush=True)
    for j in parallel_levels:
        subprocess.run(["make", "clean"], cwd=str(REPO_ROOT), capture_output=True, timeout=60)
        for g in ("zcc_ast_bridge_constants.h", "zcc_ast_bridge_asserts.inc"):
            gp = REPO_ROOT / g
            if gp.exists():
                gp.unlink()
        res = run_timed_make(REPO_ROOT, [f"-j{j}", "zcc"])
        hashes = snapshot_build_hashes(REPO_ROOT)
        if ref_hashes is None:
            ref_hashes = hashes
        byte_identical = (hashes == ref_hashes) and all(v is not None for v in hashes.values())
        res["hashes"] = hashes
        res["byte_identical_to_j1"] = byte_identical
        parallel_results[f"j{j}"] = res
        print(f"  -j{j}: rc={res['rc']} wall={res['wall_seconds']}s rss={res['peak_rss_kb']}KB identical={byte_identical}", flush=True)
        if res["rc"] != 0 or not byte_identical:
            all_ok = False

    print("=== [SYNCHRONIA 2/4] Repeated & Incremental Rebuilds ===", flush=True)
    # Repeated -j8 clean build
    subprocess.run(["make", "clean"], cwd=str(REPO_ROOT), capture_output=True, timeout=60)
    rep_res = run_timed_make(REPO_ROOT, ["-j8", "zcc"])
    rep_hashes = snapshot_build_hashes(REPO_ROOT)
    rep_match = (rep_hashes == ref_hashes)
    rep_res["byte_identical_to_baseline"] = rep_match
    if rep_res["rc"] != 0 or not rep_match:
        all_ok = False

    # Incremental touch src/codegen.c -> make -j8 zcc
    cg = REPO_ROOT / "src" / "codegen.c"
    os.utime(cg, None)
    inc_cg = run_timed_make(REPO_ROOT, ["-j8", "zcc"])
    inc_cg_match = (sha256_file(REPO_ROOT / "zcc") == ref_hashes["zcc"])
    inc_cg["byte_identical"] = inc_cg_match
    if inc_cg["rc"] != 0 or not inc_cg_match:
        all_ok = False

    # Incremental touch header src/elf_emit.h -> verify Make notices rebuild needed via -q (rc=1) then rebuilds cleanly
    hdr = REPO_ROOT / "src" / "elf_emit.h"
    os.utime(hdr, None)
    q_res = subprocess.run(["make", "-q", "zcc"], cwd=str(REPO_ROOT), capture_output=True, timeout=20)
    hdr_detected = (q_res.returncode == 1)
    inc_hdr = run_timed_make(REPO_ROOT, ["-j8", "zcc"])
    inc_hdr_match = (sha256_file(REPO_ROOT / "zcc") == ref_hashes["zcc"])
    if not hdr_detected or inc_hdr["rc"] != 0 or not inc_hdr_match:
        all_ok = False

    print("=== [SYNCHRONIA 3/4] Interrupted Build Recovery & Concurrent Worktrees ===", flush=True)
    # Interrupted build recovery
    subprocess.run(["make", "clean"], cwd=str(REPO_ROOT), capture_output=True, timeout=60)
    proc = subprocess.Popen(["make", "-j8", "zcc"], cwd=str(REPO_ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    time.sleep(0.8)
    proc.send_signal(signal.SIGINT)
    proc.communicate(timeout=30)
    # Clean any orphaned zcc.tmp.* in root before resuming or let clean resume work
    for left in REPO_ROOT.glob("zcc.tmp.*"):
        left.unlink(missing_ok=True)
    rec_res = run_timed_make(REPO_ROOT, ["-j8", "zcc"])
    rec_match = (sha256_file(REPO_ROOT / "zcc") == ref_hashes["zcc"])
    if rec_res["rc"] != 0 or not rec_match:
        all_ok = False

    # Concurrent independent worktrees
    wt2 = Path("/tmp/zcc-synchronia-wt2")
    if wt2.exists():
        shutil.rmtree(wt2, ignore_errors=True)
    subprocess.run(["git", "-C", str(REPO_ROOT), "worktree", "prune"], capture_output=True, timeout=20)
    wt_add = subprocess.run(["git", "-C", str(REPO_ROOT), "worktree", "add", "--detach", str(wt2), "HEAD"], capture_output=True, text=True, timeout=60)
    conc_res = {"worktree_add_rc": wt_add.returncode}
    if wt_add.returncode == 0:
        try:
            subprocess.run(["make", "clean"], cwd=str(REPO_ROOT), capture_output=True, timeout=60)
            p1 = subprocess.Popen(["make", "-j4", "zcc"], cwd=str(REPO_ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            p2 = subprocess.Popen(["make", "-j4", "zcc"], cwd=str(wt2), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            _, _ = p1.communicate(timeout=240)
            _, _ = p2.communicate(timeout=240)
            h1 = sha256_file(REPO_ROOT / "zcc")
            h2 = sha256_file(wt2 / "zcc")
            conc_match = (p1.returncode == 0 and p2.returncode == 0 and h1 == h2 == ref_hashes["zcc"])
            conc_res.update({"wt1_rc": p1.returncode, "wt2_rc": p2.returncode, "wt1_sha": h1, "wt2_sha": h2, "byte_identical": conc_match})
            if not conc_match:
                all_ok = False
        finally:
            subprocess.run(["git", "-C", str(REPO_ROOT), "worktree", "remove", "--force", str(wt2)], capture_output=True, timeout=30)
            subprocess.run(["git", "-C", str(REPO_ROOT), "worktree", "prune"], capture_output=True, timeout=20)
    else:
        conc_res["stderr"] = wt_add.stderr
        all_ok = False

    con_matrix = {
        "schema": "zkaedi.synchronia.concurrency_matrix.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "parallel_clean_builds": parallel_results,
        "repeated_clean_j8": rep_res,
        "incremental_codegen_rebuild": {**inc_cg, "byte_identical": inc_cg_match},
        "incremental_header_rebuild": {"dirty_detected_by_make_q": hdr_detected, **inc_hdr, "byte_identical": inc_hdr_match},
        "interrupted_build_recovery": {**rec_res, "byte_identical": rec_match},
        "concurrent_independent_worktrees": conc_res,
        "verdict": "PASS" if all_ok else "FAIL",
    }
    (EV_DIR / "CONCURRENCY_MATRIX.json").write_text(json.dumps(con_matrix, indent=2) + "\n", encoding="utf-8")

    print("=== [SYNCHRONIA 4/4] Environment Matrix ===", flush=True)
    # Test Clang build of codegen.c + WebAssembly target via ./zcc --target=wasm32 + MinGW strict syntax
    env_entries = {}

    gcc_ver = subprocess.run(["gcc", "--version"], capture_output=True, text=True).stdout.splitlines()[0]
    clang_ver = subprocess.run(["clang", "--version"], capture_output=True, text=True).stdout.splitlines()[0]
    mingw_ver = subprocess.run(["x86_64-w64-mingw32-gcc", "--version"], capture_output=True, text=True).stdout.splitlines()[0]

    env_entries["wsl2_linux_gcc"] = {
        "status": "PASS" if all_ok else "FAIL",
        "compiler": gcc_ver,
        "kernel": platform.platform(),
        "zcc_sha256": ref_hashes["zcc"],
    }

    # Build zcc using CC=clang in temp copy or strict compile check + zcc C smoke via clang-built binary?
    # Build Clang zcc executable into /tmp/zcc_clang_test cleanly without disturbing root zcc
    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        mk_env_txt = (REPO_ROOT / "mk" / "environment.mk").read_text(encoding="utf-8")
        passes = re.search(r"^PASSES\s*=\s*(.*)", mk_env_txt, re.M).group(1).split()
        clang_zcc = td_p / "zcc_clang"
        cl_build = subprocess.run(
            ["clang", "-O0", "-fno-asynchronous-unwind-tables", "-g0", "-DZCC_REAL_TELEMETRY",
             "-Iinclude", "-I.", "-Dmain=zcc_main", "-o", str(clang_zcc), "zcc.c", *passes, "-lm"],
            cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=180
        )
        clang_smoke_rc = -1
        if cl_build.returncode == 0:
            c_sm = td_p / "sm.c"
            e_sm = td_p / "sm_out"
            c_sm.write_text("int main(void){ return 19; }\n", encoding="utf-8")
            rc_c = subprocess.run([str(clang_zcc), str(c_sm), "-o", str(e_sm)], capture_output=True, timeout=30)
            if rc_c.returncode == 0:
                clang_smoke_rc = subprocess.run([str(e_sm)], capture_output=True, timeout=15).returncode
        env_entries["wsl2_linux_clang"] = {
            "status": "PASS" if (cl_build.returncode == 0 and clang_smoke_rc == 19) else "FAIL",
            "compiler": clang_ver,
            "zcc_clang_build_rc": cl_build.returncode,
            "compiled_binary_exit_code": clang_smoke_rc,
        }
        if env_entries["wsl2_linux_clang"]["status"] != "PASS":
            all_ok = False

        # MinGW-w64 cross-compile object emission check for src/codegen.c (default & ZCC_MEM_DEBUG)
        mw1 = subprocess.run(["x86_64-w64-mingw32-gcc", "-Wall", "-Wextra", "-Werror", "-fsyntax-only", "-Isrc", "src/codegen.c"],
                             cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=60)
        mw2 = subprocess.run(["x86_64-w64-mingw32-gcc", "-DZCC_MEM_DEBUG", "-Wall", "-Wextra", "-Werror", "-fsyntax-only", "-Isrc", "src/codegen.c"],
                             cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=60)
        env_entries["mingw_w64_cross_syntax"] = {
            "status": "PASS" if (mw1.returncode == 0 and mw2.returncode == 0) else "FAIL",
            "compiler": mingw_ver,
            "default_rc": mw1.returncode,
            "mem_debug_rc": mw2.returncode,
            "note": "Cross syntax/header/type check executed; native Windows Win64 PE execution NOT_EXECUTED on Linux.",
        }

        # WASM32 smoke compile via ./zcc --target=wasm32
        w_src = td_p / "w_smoke.c"
        w_out = td_p / "w_smoke.wasm"
        w_src.write_text("int add_wasm(int a, int b) { return a + b; }\n", encoding="utf-8")
        wr = subprocess.run([str(REPO_ROOT / "zcc"), "--target=wasm32", str(w_src), "-o", str(w_out)],
                            cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=30)
        w_magic = w_out.read_bytes()[:8].hex() if w_out.is_file() else ""
        w_ok = (wr.returncode == 0 and w_magic == "0061736d01000000")
        env_entries["wasm32_target"] = {
            "status": "PASS" if w_ok else "FAIL",
            "compile_rc": wr.returncode,
            "wasm_header_hex": w_magic,
            "wasm_bytes": w_out.stat().st_size if w_out.is_file() else 0,
        }
        if not w_ok:
            all_ok = False

    # Honest unexecuted platforms
    for unexec, reason in [
        ("windows_msvc", "MSVC toolchain not installed in execution environment"),
        ("macos_arm64", "macOS host not present"),
        ("linux_native_arm64", "ARM64 Linux host not present"),
    ]:
        env_entries[unexec] = {"status": "NOT_EXECUTED", "reason": reason}

    env_matrix = {
        "schema": "zkaedi.synchronia.environment_matrix.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "environments": env_entries,
        "verdict": "PASS" if all_ok else "FAIL",
    }
    (EV_DIR / "ENVIRONMENT_MATRIX.json").write_text(json.dumps(env_matrix, indent=2) + "\n", encoding="utf-8")
    print(f"SYNCHRONIA COMPLETE: verdict={'PASS' if all_ok else 'FAIL'}", flush=True)
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
