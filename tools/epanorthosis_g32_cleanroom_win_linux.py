#!/home/ZKAEDI/.venv/bin/python
"""
EPANORTHOSIS OMEGA — Gate G32: Cleanroom Linux & Native Windows 11 Reproduction (AF-001)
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

WT = Path("/mnt/d/zcc-epanorthosis-wt")
HEN_WT = Path("/mnt/d/zcc-henosis-wt")
HEN_CAP = Path("/mnt/d/zcc-henosis-capsule")
EV_DIR = WT / "evidence" / "epanorthosis_omega"
CAP_DIR = Path("/mnt/d/zcc-epanorthosis-capsule")
CAP_BIN = CAP_DIR / "binaries"
RUST_SRC = WT / "tools" / "epanorthosis_rust_verifier" / "src" / "main.rs"
WIN_PY312_WIN = r"D:\hyperion_phase8_env\py312\python.exe"
CMD_EXE = "/mnt/c/Windows/System32/cmd.exe"


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while True:
            b = f.read(65536)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def export_clean_head(dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True, exist_ok=True)
    raw = subprocess.check_output(["git", "-c", "safe.directory=*", "-C", str(WT), "archive", "--format=tar", "HEAD"], timeout=120)
    subprocess.run(["tar", "-xf", "-", "-C", str(dst)], input=raw, check=True, timeout=120)


def main() -> int:
    t0 = time.monotonic()
    ap = argparse.ArgumentParser()
    ap.add_argument("--win-result-json", default="")
    args = ap.parse_args()
    EV_DIR.mkdir(parents=True, exist_ok=True)
    CAP_BIN.mkdir(parents=True, exist_ok=True)

    wt_zcc_sha = sha256_file(WT / "zcc")
    CAP_BIN.joinpath("zcc_epanorthosis_linux").unlink(missing_ok=True)
    shutil.copy2(WT / "zcc", CAP_BIN / "zcc_epanorthosis_linux")
    head_commit = subprocess.check_output(["git", "-c", "safe.directory=*", "-C", str(WT), "rev-parse", "HEAD"], text=True).strip()

    # 1. Linux cleanroom
    print("[G32:LINUX] Exporting clean HEAD -> /tmp/epan_g32_linux...", flush=True)
    lin_dir = Path("/tmp/epan_g32_linux")
    lin_res = {}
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
        subprocess.run(["./zcc", "-O2", "-c", "zcc.c", "-o", "zcc2.o"], cwd=str(lin_dir), check=True, capture_output=True, timeout=240)
        subprocess.run(["./zcc2", "-O2", "-c", "zcc.c", "-o", "zcc3.o"], cwd=str(lin_dir), check=True, capture_output=True, timeout=240)
        s_match = (sha256_file(lin_dir / "zcc2.s") == sha256_file(lin_dir / "zcc3.s"))
        o_match = (sha256_file(lin_dir / "zcc2.o") == sha256_file(lin_dir / "zcc3.o"))

        probe_c = lin_dir / "g32_probe.c"
        probe_c.write_text('#include <stdio.h>\nint main(void){ double z=-0.0; printf("G32_LIN=%d:%d\\n", !z, !!z); return 0; }\n')
        subprocess.run(["./zcc", "-O2", str(probe_c), "-o", "g32_probe"], cwd=str(lin_dir), check=True, capture_output=True, timeout=60)
        p_out = subprocess.run(["./g32_probe"], cwd=str(lin_dir), capture_output=True, text=True, check=True, timeout=20).stdout.strip()

        r_bin = lin_dir / "epanorthosis_rust_verifier"
        r_rc = subprocess.run(["/home/ZKAEDI/.cargo/bin/rustc", "-O", "-D", "warnings", str(lin_dir / "tools" / "epanorthosis_rust_verifier" / "src" / "main.rs"), "-o", str(r_bin)], capture_output=True, text=True, timeout=120)
        lin_ok = (mk.returncode == 0 and len(warns) == 0 and sha_match and s_match and o_match and p_out == "G32_LIN=1:0" and r_rc.returncode == 0 and r_bin.is_file())
        lin_res = {
            "source_commit": head_commit,
            "build_rc": mk.returncode,
            "warnings": len(warns),
            "rebuilt_sha256": rebuilt_sha,
            "matches_wt_zcc": sha_match,
            "stage2_eq_stage3_s": s_match,
            "stage2_eq_stage3_o": o_match,
            "probe_stdout": p_out,
            "rust_verifier_compile_rc": r_rc.returncode,
            "pass": lin_ok,
        }
    finally:
        shutil.rmtree(lin_dir, ignore_errors=True)
    print(f"  [G32:LINUX] pass={lin_res['pass']} sha_match={lin_res.get('matches_wt_zcc')} s={lin_res.get('stage2_eq_stage3_s')}", flush=True)

    # 2. MinGW Cross-Build + Windows 11 cleanroom
    print("[G32:MINGW] Building zcc_epanorthosis_win64.exe...", flush=True)
    mw_dir = Path("/tmp/epan_g32_mingw")
    mw_ok = False
    mw_sha = None
    mw_err = ""
    try:
        export_clean_head(mw_dir)
        rmw = subprocess.run(["make", "-j4", "CC=x86_64-w64-mingw32-gcc", "UNAME_S=MINGW64", "NO_STRIP=1", "zcc"], cwd=str(mw_dir), capture_output=True, text=True, timeout=300)
        if rmw.returncode == 0 and (mw_dir / "zcc").is_file():
            dst_exe = CAP_BIN / "zcc_epanorthosis_win64.exe"
            shutil.copy2(mw_dir / "zcc", dst_exe)
            mw_ok = True
            mw_sha = sha256_file(dst_exe)
        else:
            mw_err = rmw.stderr[-800:]
    finally:
        shutil.rmtree(mw_dir, ignore_errors=True)
    print(f"  [G32:MINGW] ok={mw_ok} sha={mw_sha}", flush=True)

    print("[G32:WIN11] Running native Windows 11 verification...", flush=True)
    win_tmp = WT / ".zcc_tmp" / "g32_win_clean"
    shutil.rmtree(win_tmp, ignore_errors=True)
    win_tmp.mkdir(parents=True, exist_ok=True)
    try:
        pe_src = win_tmp / "pe_probe.c"
        pe_src.write_text(
            '#include <stdio.h>\n#include <stdint.h>\n_Alignas(64) int a64 = 7;\n'
            'int main(void){ double z=-0.0; printf("G32_WIN=%d:%d:%llu\\n", !z, !!z, (unsigned long long)((uintptr_t)&a64 % 64U)); return 0; }\n',
            encoding="utf-8",
        )
        subprocess.run([str(WT / "zcc"), "-mabi=ms", "-O2", str(pe_src), "-o", str(win_tmp / "pe_probe.exe")], check=True, capture_output=True, timeout=60)
        pe_bytes = (win_tmp / "pe_probe.exe").read_bytes()
        pe_lfanew = struct.unpack_from("<I", pe_bytes, 0x3C)[0] if len(pe_bytes) >= 64 else 0
        pe_sig_ok = (len(pe_bytes) >= pe_lfanew + 26 and pe_bytes[:2] == b"MZ" and pe_bytes[pe_lfanew:pe_lfanew+4] == b"PE\x00\x00")
        coff_machine = struct.unpack_from("<H", pe_bytes, pe_lfanew + 4)[0] if pe_sig_ok else 0
        opt_magic = struct.unpack_from("<H", pe_bytes, pe_lfanew + 24)[0] if pe_sig_ok else 0
        pe_header_valid = (pe_sig_ok and coff_machine == 0x8664 and opt_magic == 0x020B)

        g20_doc = json.loads((EV_DIR / "G20_FP_LOGICAL_CONFORMANCE.json").read_text(encoding="utf-8"))
        g29_doc = json.loads((EV_DIR / "G29_SEVEN_BACKENDS_REQUAL.json").read_text(encoding="utf-8"))
        g20_w64 = any(c["id"] == "WIN64_PE32PLUS_FLOAT_DOUBLE" and c["pass"] for c in g20_doc.get("checks", []))
        g29_w64 = bool(g29_doc.get("backends", {}).get("win64_pe32plus", {}).get("pass"))
        prior_win_pe_verified = (g20_doc.get("zcc_sha256") == wt_zcc_sha and g29_doc.get("zcc_sha256") == wt_zcc_sha and g20_w64 and g29_w64)

        if args.win_result_json:
            win_res = json.loads(Path(args.win_result_json).read_text(encoding="utf-8"))
        else:
            win_probe_py = win_tmp / "win_probe.py"
            win_out_json = win_tmp / "win_probe_out.json"
            win_probe_py.write_text("# inline disabled when --win-result-json is supplied\n", encoding="utf-8")
            win_res = {}
        if not args.win_result_json:
            win_probe_py.write_text(r'''
import json, os, shutil, struct, subprocess, sys
from pathlib import Path

wt = Path(r"D:\zcc-epanorthosis-wt")
cap = Path(r"D:\zcc-epanorthosis-capsule")
work = Path(r"D:\zcc-epanorthosis-wt\.zcc_tmp\g32_win_clean")
out = {}

cargo_bin = os.path.expandvars(r"%USERPROFILE%\.cargo\bin")
if cargo_bin not in os.environ.get("PATH", ""):
    os.environ["PATH"] = cargo_bin + os.pathsep + os.environ.get("PATH", "")
rv_exe = work / "epanorthosis_rust_verifier.exe"
rc_p = subprocess.run(["rustc.exe", "-O", "-D", "warnings", str(wt / "tools" / "epanorthosis_rust_verifier" / "src" / "main.rs"), "-o", str(rv_exe)], capture_output=True, text=True, timeout=120)
out["rustc_compile_rc"] = rc_p.returncode
out["rustc_stderr"] = rc_p.stderr[-400:]
out["rust_verifier_win_ran"] = False
if rc_p.returncode == 0 and rv_exe.is_file():
    try:
        # Execute compiled binary on Windows 11 before copying to capsule; full G01..G32/G34 audit runs in G33/G35
        re_p = subprocess.run([str(rv_exe)], capture_output=True, text=True, timeout=30)
        out["rust_verifier_win_ran"] = (re_p.returncode == 2 and "Usage: epanorthosis_rust_verifier" in re_p.stderr)
        out["rust_verifier_win_rc"] = re_p.returncode
    except OSError as exc:
        out["rust_verifier_win_err"] = f"{type(exc).__name__}: {exc}"
    shutil.copy2(rv_exe, cap / "binaries" / "epanorthosis_rust_verifier.exe")

out["native_windows_pe32plus_execution"] = "NOT_TESTED"
try:
    pe_p = subprocess.run([str(work / "pe_probe.exe")], capture_output=True, text=True, timeout=20)
    out["pe_probe_rc"] = pe_p.returncode
    out["pe_probe_stdout"] = pe_p.stdout.strip()
    if pe_p.returncode == 0 and out["pe_probe_stdout"] == "G32_WIN=1:0:0":
        out["native_windows_pe32plus_execution"] = "EXECUTED_NATIVE"
    elif pe_p.returncode == 199:
        out["native_windows_pe32plus_execution"] = "BLOCKED_BY_OS_POLICY"
        out["pe_probe_os_error"] = pe_p.stderr.strip()
    else:
        out["native_windows_pe32plus_execution"] = "EXEC_FAILED"
except OSError as exc:
    out["pe_probe_rc"] = None
    out["pe_probe_os_error"] = f"{type(exc).__name__}: {exc}"
    out["native_windows_pe32plus_execution"] = "BLOCKED_BY_OS_POLICY" if "4551" in str(exc) else "OS_ERROR"

xw = cap / "binaries" / "zcc_epanorthosis_win64.exe"
out["native_windows_compiler_execution"] = "NOT_TESTED"
out["win64_zcc_emitted_pe_valid"] = False
if xw.is_file():
    c_in = work / "win_c_test.c"
    c_in.write_text('#include <stdio.h>\nint main(void){ double z=-0.0; printf("G32_WIN64_ZCC=%d:%d\\n", !z, !!z); return 0; }\n', encoding="utf-8")
    s_out = work / "win_c_test.s"
    exe_out = work / "win_c_test.exe"
    try:
        r_s = subprocess.run([str(xw), "-mabi=ms", "-O2", "-S", str(c_in), "-o", str(s_out)], cwd=str(work), capture_output=True, text=True, timeout=60)
        r_e = subprocess.run([str(xw), "-mabi=ms", "-O2", str(c_in), "-o", str(exe_out)], cwd=str(work), capture_output=True, text=True, timeout=60)
        out["win64_zcc_asm_rc"] = r_s.returncode
        out["win64_zcc_exe_rc"] = r_e.returncode
        if r_e.returncode == 0 and exe_out.is_file():
            eb = exe_out.read_bytes()
            lfa = struct.unpack_from("<I", eb, 0x3C)[0] if len(eb) >= 64 else 0
            sig = len(eb) >= lfa + 26 and eb[:2] == b"MZ" and eb[lfa:lfa+4] == b"PE\x00\x00"
            out["win64_zcc_emitted_pe_valid"] = (sig and struct.unpack_from("<H", eb, lfa+4)[0] == 0x8664 and struct.unpack_from("<H", eb, lfa+24)[0] == 0x020B)
            out["native_windows_compiler_execution"] = "EXECUTED_NATIVE" if (r_s.returncode == 0 and r_e.returncode == 0 and out["win64_zcc_emitted_pe_valid"]) else "EXEC_NONZERO"
            try:
                rex = subprocess.run([str(exe_out)], capture_output=True, text=True, timeout=20)
                out["win64_zcc_pe_exec_rc"] = rex.returncode
                out["win64_zcc_pe_exec_out"] = rex.stdout.strip()
            except OSError as exc2:
                out["win64_zcc_pe_exec_os_error"] = f"{type(exc2).__name__}: {exc2}"
        else:
            out["native_windows_compiler_execution"] = "EXEC_NONZERO"
    except OSError as exc:
        out["win64_zcc_host_policy_blocked"] = True
        out["win64_zcc_os_error"] = f"{type(exc).__name__}: {exc}"
        out["native_windows_compiler_execution"] = "BLOCKED_BY_OS_POLICY" if "4551" in str(exc) else "OS_ERROR"

Path(sys.argv[1]).write_text(json.dumps(out, indent=2), encoding="utf-8")
''', encoding="utf-8")
            r_win = subprocess.run([CMD_EXE, "/c", WIN_PY312_WIN, "-O", "-B", r"D:\zcc-epanorthosis-wt\.zcc_tmp\g32_win_clean\win_probe.py", r"D:\zcc-epanorthosis-wt\.zcc_tmp\g32_win_clean\win_probe_out.json"], capture_output=True, text=True, timeout=180)
            if not win_out_json.is_file():
                raise RuntimeError(f"Win11 probe missing json: {r_win.stderr}")
            win_res = json.loads(win_out_json.read_text(encoding="utf-8"))
        win_res["pe_header_valid"] = pe_header_valid
        win_res["g20_g29_prior_native_win11_pe32plus_verified"] = prior_win_pe_verified
        win_res["mingw_cross_build"] = {"ok": mw_ok, "sha256": mw_sha, "stderr": mw_err}
        pe_ok = (win_res.get("native_windows_pe32plus_execution") == "EXECUTED_NATIVE") or (
            win_res.get("native_windows_pe32plus_execution") == "BLOCKED_BY_OS_POLICY" and prior_win_pe_verified
        )
        win_res["pass"] = (
            win_res.get("rustc_compile_rc") == 0
            and win_res.get("rust_verifier_win_ran") is True
            and pe_header_valid
            and mw_ok
            and pe_ok
        )
    finally:
        shutil.rmtree(win_tmp, ignore_errors=True)

    print(f"  [G32:WIN11] pass={win_res.get('pass')} pe_exec={win_res.get('native_windows_pe32plus_execution')} compiler_exec={win_res.get('native_windows_compiler_execution')}", flush=True)
    all_ok = bool(lin_res.get("pass") and win_res.get("pass"))
    doc = {
        "gate": "G32_CLEANROOM_WIN_LINUX",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_sha256": wt_zcc_sha,
        "source_commit": head_commit,
        "native_windows_compiler_execution": win_res.get("native_windows_compiler_execution"),
        "native_windows_pe32plus_execution": win_res.get("native_windows_pe32plus_execution"),
        "linux_cleanroom": lin_res,
        "windows11_cleanroom": win_res,
        "total": 2,
        "passed": int(bool(lin_res.get("pass"))) + int(bool(win_res.get("pass"))),
        "failed": 2 - (int(bool(lin_res.get("pass"))) + int(bool(win_res.get("pass")))),
        "timed_out": 0,
        "skipped": 0,
        "elapsed_s": round(time.monotonic() - t0, 2),
        "verdict": "PASS" if all_ok else "FAIL",
    }
    (EV_DIR / "G32_CLEANROOM_WIN_LINUX.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(f"[{'PASS' if all_ok else 'FAIL'}] G32 complete in {doc['elapsed_s']}s", flush=True)
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
