#!/home/ZKAEDI/.venv/bin/python
"""
HENOSIS OMEGA — Gate G06:
Build clean with strict GCC (-Wall -Wextra -Werror) and strict Clang (-Wall -Wextra -Werror),
saving /tmp/henosis_zcc_gcc and /tmp/henosis_zcc_clang for G07 Wheeler DDC,
and restoring the canonical GCC-built integration binary at /mnt/d/zcc-henosis-wt/zcc.
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import datetime
import hashlib
import json
import shutil
import subprocess
import time
from pathlib import Path

WT = Path("/mnt/d/zcc-henosis-wt")
EV_DIR = WT / "evidence" / "henosis_omega"


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while True:
            b = f.read(65536)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def run_build(cc: str, out_copy: Path) -> dict:
    t0 = time.monotonic()
    print(f"[G06:{cc}] Cleaning and building with STRICT_WARNINGS=1 CC={cc}...", flush=True)
    subprocess.run(["make", "clean"], cwd=str(WT), capture_output=True, text=True, check=True, timeout=60)
    cc_ver = subprocess.check_output([cc, "--version"], text=True, timeout=15).splitlines()[0].strip()

    targets = ["zcc", "zcc-opt", "zcc-verify", "codegen-strict"]
    r = subprocess.run(
        ["make", "-j4", "STRICT_WARNINGS=1", f"CC={cc}", *targets],
        cwd=str(WT), capture_output=True, text=True, timeout=600,
    )
    combined = (r.stdout or "") + "\n" + (r.stderr or "")
    warn_lines = [ln for ln in combined.splitlines() if "warning:" in ln.lower()]
    err_lines = [ln for ln in combined.splitlines() if "error:" in ln.lower()]

    if r.returncode == 0 and (WT / "zcc").is_file():
        shutil.copy2(WT / "zcc", out_copy)

    return {
        "cc": cc,
        "cc_version": cc_ver,
        "targets": targets,
        "returncode": r.returncode,
        "warning_count": len(warn_lines),
        "error_count": len(err_lines),
        "warnings_sample": warn_lines[:20],
        "errors_sample": err_lines[:20],
        "stderr_tail": (r.stderr or "")[-1500:],
        "zcc_sha256": sha256_file(WT / "zcc") if r.returncode == 0 and (WT / "zcc").is_file() else None,
        "zcc_bytes": (WT / "zcc").stat().st_size if r.returncode == 0 and (WT / "zcc").is_file() else None,
        "zcc_opt_sha256": sha256_file(WT / "zcc-opt") if r.returncode == 0 and (WT / "zcc-opt").is_file() else None,
        "zcc_verify_sha256": sha256_file(WT / "zcc-verify") if r.returncode == 0 and (WT / "zcc-verify").is_file() else None,
        "saved_copy": str(out_copy) if out_copy.is_file() else None,
        "elapsed_s": round(time.monotonic() - t0, 2),
        "pass": (r.returncode == 0 and len(warn_lines) == 0 and len(err_lines) == 0),
    }


def main() -> int:
    EV_DIR.mkdir(parents=True, exist_ok=True)
    gcc_res = run_build("gcc", Path("/tmp/henosis_zcc_gcc"))
    clang_res = run_build("clang", Path("/tmp/henosis_zcc_clang"))

    # Restore canonical GCC-built binary in worktree
    print("[G06] Restoring canonical GCC-built zcc/zcc-opt/zcc-verify in worktree...", flush=True)
    subprocess.run(["make", "clean"], cwd=str(WT), capture_output=True, text=True, check=True, timeout=60)
    subprocess.run(
        ["make", "-j4", "STRICT_WARNINGS=1", "CC=gcc", "zcc", "zcc-opt", "zcc-verify"],
        cwd=str(WT), capture_output=True, text=True, check=True, timeout=600,
    )
    subprocess.run(["make", "zcc.c"], cwd=str(WT), capture_output=True, text=True, check=True, timeout=120)

    lanes = [gcc_res, clang_res]
    passed = sum(1 for x in lanes if x["pass"])
    failed = len(lanes) - passed
    doc = {
        "gate": "G06_STRICT_DIAGNOSTICS_BUILD",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "lanes": {"gcc": gcc_res, "clang": clang_res},
        "canonical_zcc_sha256": sha256_file(WT / "zcc"),
        "total": 2,
        "passed": passed,
        "failed": failed,
        "timed_out": 0,
        "skipped": 0,
        "verdict": "PASS" if failed == 0 else "FAIL",
    }
    (EV_DIR / "G06_STRICT_DIAGNOSTICS_BUILD.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(f"[G06] GCC pass={gcc_res['pass']} warns={gcc_res['warning_count']} | Clang pass={clang_res['pass']} warns={clang_res['warning_count']}", flush=True)
    if failed != 0:
        if not clang_res["pass"]:
            print("CLANG ERRORS SAMPLE:", "\n".join(clang_res["errors_sample"]), flush=True)
            print("CLANG STDERR TAIL:", clang_res["stderr_tail"], flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
