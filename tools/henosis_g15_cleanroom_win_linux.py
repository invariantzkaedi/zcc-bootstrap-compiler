#!/home/ZKAEDI/.venv/bin/python
"""
HENOSIS OMEGA — Gate G15: Cleanroom Linux & Native Windows 11 Reproduction
  1. Linux cleanroom: git archive HEAD -> /tmp/henosis_g15_linux, rebuild
     make STRICT_WARNINGS=1 CC=gcc zcc, verify byte-identical SHA-256 == WT/zcc,
     Stage 2 == Stage 3 (.s and .o), run C99 probe, compile & run Rust verifier.
  2. Win64 cross-build & native Windows 11 lane:
     - Cross-build zcc_henosis_win64.exe via x86_64-w64-mingw32-gcc from clean export
       (reporting exact error honestly if cross-build fails, or copying to capsule/binaries).
     - Native Windows 11 execution via D:/hyperion_phase8_env/py312/python.exe -O -B:
       * Compile henosis_rust_verifier.exe with native Windows rustc.exe -D warnings
       * Run henosis_rust_verifier.exe natively on Windows against G01..G13 receipts
       * Emit a native Win64 PE32+ .exe via WT/zcc -mabi=ms (and test zcc_henosis_win64.exe
         if cross-built) and execute natively on Windows 11.
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

WT = Path("/mnt/d/zcc-henosis-wt")
EV_DIR = WT / "evidence" / "henosis_omega"
CAP_DIR = Path("/mnt/d/zcc-henosis-capsule")
CAP_BIN = CAP_DIR / "binaries"
RUST_SRC = WT / "tools" / "henosis_rust_verifier" / "src" / "main.rs"
WIN_PY312 = "/mnt/d/hyperion_phase8_env/py312/python.exe"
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
    EV_DIR.mkdir(parents=True, exist_ok=True)
    CAP_BIN.mkdir(parents=True, exist_ok=True)

    wt_zcc_sha = sha256_file(WT / "zcc")
    CAP_BIN.joinpath("zcc_henosis_linux").unlink(missing_ok=True)
    shutil.copy2(WT / "zcc", CAP_BIN / "zcc_henosis_linux")

    # ── 1. Linux Cleanroom ──────────────────────────────────────────────────
    print("[G15:LINUX] Exporting clean HEAD -> /tmp/henosis_g15_linux...", flush=True)
    lin_dir = Path("/tmp/henosis_g15_linux")
    lin_res = {}
    try:
        export_clean_head(lin_dir)
        mk = subprocess.run(["make", "-j4", "STRICT_WARNINGS=1", "CC=gcc", "zcc"], cwd=str(lin_dir), capture_output=True, text=True, timeout=300)
        warns = [ln for ln in (mk.stdout + "\n" + mk.stderr).splitlines() if "warning:" in ln.lower()]
        rebuilt = lin_dir / "zcc"
        rebuilt_sha = sha256_file(rebuilt) if rebuilt.is_file() else ""
        sha_match = (rebuilt_sha == wt_zcc_sha)

        # Stage 2 == Stage 3 (.s and .o)
        subprocess.run(["make", "zcc.c"], cwd=str(lin_dir), check=True, capture_output=True, timeout=120)
        subprocess.run(["./zcc", "-O2", "zcc.c", "-o", "zcc2"], cwd=str(lin_dir), check=True, capture_output=True, timeout=240)
        subprocess.run(["./zcc", "-O2", "-S", "zcc.c", "-o", "zcc2.s"], cwd=str(lin_dir), check=True, capture_output=True, timeout=240)
        subprocess.run(["./zcc2", "-O2", "-S", "zcc.c", "-o", "zcc3.s"], cwd=str(lin_dir), check=True, capture_output=True, timeout=240)
        subprocess.run(["./zcc", "-O2", "-c", "zcc.c", "-o", "zcc2.o"], cwd=str(lin_dir), check=True, capture_output=True, timeout=240)
        subprocess.run(["./zcc2", "-O2", "-c", "zcc.c", "-o", "zcc3.o"], cwd=str(lin_dir), check=True, capture_output=True, timeout=240)
        s_match = (sha256_file(lin_dir / "zcc2.s") == sha256_file(lin_dir / "zcc3.s"))
        o_match = (sha256_file(lin_dir / "zcc2.o") == sha256_file(lin_dir / "zcc3.o"))

        probe_c = lin_dir / "g15_probe.c"
        probe_c.write_text('#include <stdio.h>\nint main(void){ int s=0; for(int i=1;i<=10;i++) s+=i; printf("G15_LIN=%d\\n", s); return 0; }\n')
        subprocess.run(["./zcc", "-O2", str(probe_c), "-o", "g15_probe"], cwd=str(lin_dir), check=True, capture_output=True, timeout=60)
        p_out = subprocess.run(["./g15_probe"], cwd=str(lin_dir), capture_output=True, text=True, check=True, timeout=20).stdout.strip()

        r_bin = lin_dir / "henosis_rust_verifier"
        r_rc = subprocess.run(["/home/ZKAEDI/.cargo/bin/rustc", "-O", "-D", "warnings", str(lin_dir / "tools" / "henosis_rust_verifier" / "src" / "main.rs"), "-o", str(r_bin)], capture_output=True, text=True, timeout=120)
        r_ev = subprocess.run([str(r_bin), "--evidence-dir", str(EV_DIR), "--g13-raw", str(CAP_DIR / "evidence" / "G13_RAW_SAMPLES.json")], capture_output=True, text=True, timeout=60) if r_rc.returncode == 0 else None

        lin_ok = (
            mk.returncode == 0
            and len(warns) == 0
            and sha_match
            and s_match
            and o_match
            and p_out == "G15_LIN=55"
            and r_rc.returncode == 0
            and r_ev is not None
            and r_ev.returncode == 0
            and ("HENOSIS_RUST_VERIFY PASS" in r_ev.stdout)
        )
        lin_res = {
            "build_rc": mk.returncode,
            "warnings": len(warns),
            "rebuilt_sha256": rebuilt_sha,
            "matches_wt_zcc": sha_match,
            "stage2_eq_stage3_s": s_match,
            "stage2_eq_stage3_o": o_match,
            "probe_stdout": p_out,
            "rust_verifier_rc": r_ev.returncode if r_ev else -1,
            "rust_verifier_out": r_ev.stdout.strip() if r_ev else r_rc.stderr[-300:],
            "pass": lin_ok,
        }
    finally:
        shutil.rmtree(lin_dir, ignore_errors=True)
    print(f"  [G15:LINUX] pass={lin_res['pass']} sha_match={lin_res.get('matches_wt_zcc')} s={lin_res.get('stage2_eq_stage3_s')} o={lin_res.get('stage2_eq_stage3_o')}", flush=True)

    # ── 2. MinGW Cross-Build + Native Windows 11 Lane ───────────────────────
    print("[G15:MINGW] Attempting clean x86_64-w64-mingw32-gcc cross-build...", flush=True)
    mw_dir = Path("/tmp/henosis_g15_mingw")
    mw_ok = False
    mw_sha = None
    mw_err = ""
    try:
        export_clean_head(mw_dir)
        rmw = subprocess.run(["make", "-j4", "CC=x86_64-w64-mingw32-gcc", "UNAME_S=MINGW64", "NO_STRIP=1", "zcc"], cwd=str(mw_dir), capture_output=True, text=True, timeout=300)
        if rmw.returncode == 0 and (mw_dir / "zcc").is_file():
            dst_exe = CAP_BIN / "zcc_henosis_win64.exe"
            shutil.copy2(mw_dir / "zcc", dst_exe)
            mw_ok = True
            mw_sha = sha256_file(dst_exe)
        else:
            mw_err = rmw.stderr[-800:]
    finally:
        shutil.rmtree(mw_dir, ignore_errors=True)
    print(f"  [G15:MINGW] cross_build_ok={mw_ok} sha={mw_sha}", flush=True)

    print("[G15:WIN11] Executing native Windows 11 cleanroom probe...", flush=True)
    win_tmp = WT / ".zcc_tmp" / "g15_win_clean"
    shutil.rmtree(win_tmp, ignore_errors=True)
    win_tmp.mkdir(parents=True, exist_ok=True)
    try:
        # Emit a standalone Win64 PE32+ .exe from WT/zcc -mabi=ms for native Win11 execution
        pe_src = win_tmp / "pe_probe.c"
        pe_src.write_text('#include <stdio.h>\nint main(void){ int s=0; for(int i=1;i<=10;i++) s+=i; printf("G15_WIN_PE=%d\\n", s); return 0; }\n', encoding="utf-8")
        subprocess.run([str(WT / "zcc"), "-mabi=ms", "-O2", str(pe_src), "-o", str(win_tmp / "pe_probe.exe")], check=True, capture_output=True, timeout=60)

        win_probe_py = win_tmp / "win_probe.py"
        win_out_json = win_tmp / "win_probe_out.json"
        win_probe_py.write_text(r'''
import json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

wt = Path(r"D:\zcc-henosis-wt")
cap = Path(r"D:\zcc-henosis-capsule")
work = Path(r"D:\zcc-henosis-wt\.zcc_tmp\g15_win_clean")
out = {}

# 1. Native Windows rustc.exe -D warnings compile & execute henosis_rust_verifier.exe
cargo_bin = os.path.expandvars(r"%USERPROFILE%\.cargo\bin")
if cargo_bin not in os.environ.get("PATH", ""):
    os.environ["PATH"] = cargo_bin + os.pathsep + os.environ.get("PATH", "")
rv_exe = work / "henosis_rust_verifier.exe"
rc_cmd = ["rustc.exe", "-O", "-D", "warnings", str(wt / "tools" / "henosis_rust_verifier" / "src" / "main.rs"), "-o", str(rv_exe)]
rc_p = subprocess.run(rc_cmd, capture_output=True, text=True, timeout=120)
out["rustc_compile_rc"] = rc_p.returncode
out["rustc_stderr"] = rc_p.stderr[-500:]
if rc_p.returncode == 0 and rv_exe.is_file():
    re_p = subprocess.run(
        [str(rv_exe), "--evidence-dir", str(wt / "evidence" / "henosis_omega"), "--g13-raw", str(cap / "evidence" / "G13_RAW_SAMPLES.json")],
        capture_output=True, text=True, timeout=60
    )
    out["rust_verifier_win_rc"] = re_p.returncode
    out["rust_verifier_win_out"] = re_p.stdout.strip()
    out["rust_verifier_win_err"] = re_p.stderr.strip()
else:
    out["rust_verifier_win_rc"] = -1

# 2. Execute ZCC-emitted Win64 PE32+ executable natively on Windows 11
pe_p = subprocess.run([str(work / "pe_probe.exe")], capture_output=True, text=True, timeout=20)
out["pe_probe_rc"] = pe_p.returncode
out["pe_probe_stdout"] = pe_p.stdout.strip()

# 3. Execute cross-built zcc_henosis_win64.exe if present (record host App Control block honestly if WinError 4551)
xw = cap / "binaries" / "zcc_henosis_win64.exe"
if xw.is_file():
    c_in = work / "win_c_test.c"
    c_in.write_text('#include <stdio.h>\nint main(void){ puts("G15_WIN64_ZCC_OK"); return 0; }\n', encoding="utf-8")
    exe_out = work / "win_c_test.exe"
    try:
        rz = subprocess.run([str(xw), "-mabi=ms", str(c_in), "-o", str(exe_out)], cwd=str(work), capture_output=True, text=True, timeout=60)
        out["win64_zcc_compile_rc"] = rz.returncode
        if rz.returncode == 0 and exe_out.is_file():
            re2 = subprocess.run([str(exe_out)], capture_output=True, text=True, timeout=20)
            out["win64_zcc_exec_rc"] = re2.returncode
            out["win64_zcc_exec_stdout"] = re2.stdout.strip()
        else:
            out["win64_zcc_compile_err"] = (rz.stdout + "\n" + rz.stderr)[-400:]
    except OSError as exc:
        out["win64_zcc_compile_rc"] = None
        out["win64_zcc_host_policy_blocked"] = True
        out["win64_zcc_os_error"] = f"{type(exc).__name__}: {exc}"

out["pass"] = (
    out.get("rustc_compile_rc") == 0
    and out.get("rust_verifier_win_rc") == 0
    and ("HENOSIS_RUST_VERIFY PASS" in out.get("rust_verifier_win_out", ""))
    and out.get("pe_probe_rc") == 0
    and out.get("pe_probe_stdout") == "G15_WIN_PE=55"
)
Path(sys.argv[1]).write_text(json.dumps(out, indent=2), encoding="utf-8")
''', encoding="utf-8")

        r_win = subprocess.run(
            [CMD_EXE, "/c", WIN_PY312_WIN, "-O", "-B", r"D:\zcc-henosis-wt\.zcc_tmp\g15_win_clean\win_probe.py", r"D:\zcc-henosis-wt\.zcc_tmp\g15_win_clean\win_probe_out.json"],
            capture_output=True, text=True, timeout=180,
        )
        if not win_out_json.is_file():
            raise RuntimeError(f"Windows 11 probe did not write output json: rc={r_win.returncode}\n{r_win.stdout}\n{r_win.stderr}")
        win_res = json.loads(win_out_json.read_text(encoding="utf-8"))
        win_res["mingw_cross_build"] = {"ok": mw_ok, "sha256": mw_sha, "stderr": mw_err}
    finally:
        shutil.rmtree(win_tmp, ignore_errors=True)

    print(f"  [G15:WIN11] pass={win_res.get('pass')} rust_win_rc={win_res.get('rust_verifier_win_rc')} pe={win_res.get('pe_probe_stdout')}", flush=True)

    all_ok = bool(lin_res.get("pass") and win_res.get("pass"))
    doc = {
        "gate": "G15_CLEANROOM_WIN_LINUX",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_sha256": wt_zcc_sha,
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
    (EV_DIR / "G15_CLEANROOM_WIN_LINUX.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(f"[{'PASS' if all_ok else 'FAIL'}] G15 complete in {doc['elapsed_s']}s", flush=True)
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
