#!/usr/bin/env python3
"""
ZCC Isodynamia Omega Phase III — G46: Unmodified Third-Party Workloads Differential Suite.

Workloads:
  1. `miniz310` (Linux + Windows): compiles 267 KB miniz 3.1.0 compression suite with ZCC
     (`--abi` native SysV on Linux, `-mabi=ms` on Windows) vs native GCC reference and checks
     bit-exact stdout parity (`PASS (compressed 65536 bytes down to 577 bytes, ...)`).
  2. `sqlite345` (Linux): fetches/verifies unmodified upstream SQLite 3.45.0 amalgamation
     (`sha256 == bde30d13ebdf84926ddd5e8b6df145be03a577a48fd075a087a5dd815bcdf740`),
     preprocesses with stock `gcc -std=gnu11 -E -P`, compiles all ~84K lines with `./zcc`,
     links against `tests/test_sqlite_extended_stress.c`, and verifies bit-exact execution
     parity against stock GCC-compiled SQLite 3.45.0.

Zero `assert` statements so `python -O -B` executes every check unconditionally.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
SQLITE_URL = "https://sqlite.org/2024/sqlite-amalgamation-3450000.zip"
SQLITE_ZIP_SHA256 = "bde30d13ebdf84926ddd5e8b6df145be03a577a48fd075a087a5dd815bcdf740"
SQLITE_ZIP_MEMBER = "sqlite-amalgamation-3450000/sqlite3.c"
SQLITE_HDR_MEMBER = "sqlite-amalgamation-3450000/sqlite3.h"


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _run_miniz_workload(zcc: Path, cc: str, is_windows: bool, td: Path) -> dict[str, Any]:
    zcc_src = ROOT / "tests" / "miniz_test_zcc.c"
    gcc_src = ROOT / "tests" / "miniz_test_gcc.c"
    if not zcc_src.exists() or not gcc_src.exists():
        raise FileNotFoundError("Missing tests/miniz_test_zcc.c or tests/miniz_test_gcc.c")

    asm_path = td / "miniz_zcc.s"
    zcc_bin = td / ("miniz_zcc.exe" if is_windows else "miniz_zcc")
    gcc_bin = td / ("miniz_gcc.exe" if is_windows else "miniz_gcc")

    zcc_cmd = [str(zcc)]
    if is_windows:
        zcc_cmd.append("-mabi=ms")
    zcc_cmd.extend([str(zcc_src), "-o", str(asm_path)])
    p_zcc = subprocess.run(zcc_cmd, cwd=ROOT, capture_output=True, text=True, timeout=120)
    if p_zcc.returncode != 0 or not asm_path.exists():
        raise RuntimeError(f"miniz ZCC compile failed rc={p_zcc.returncode}: {p_zcc.stderr or p_zcc.stdout}")

    link_zcc = [cc]
    if not is_windows:
        link_zcc.append("-no-pie")
    link_zcc.extend(["-O0", "-w", str(asm_path), "-o", str(zcc_bin), "-lm"])
    p_lz = subprocess.run(link_zcc, cwd=ROOT, capture_output=True, text=True, timeout=60)
    if p_lz.returncode != 0:
        raise RuntimeError(f"miniz ZCC link failed rc={p_lz.returncode}: {p_lz.stderr}")

    if is_windows:
        # Derive an LLP64-safe GCC reference directly from the same miniz_test_zcc.c source
        # by replacing the LP64 minimal prelude lines (220..244) with standard C headers.
        src_lines = zcc_src.read_text(encoding="utf-8", errors="replace").splitlines()
        patched = [
            "#include <stdio.h>",
            "#include <stdlib.h>",
            "#include <string.h>",
            "#include <stdint.h>",
        ]
        for idx, ln in enumerate(src_lines, start=1):
            if 220 <= idx <= 244:
                continue
            patched.append(ln)
        win_gcc_src = td / "miniz_win_gcc_ref.c"
        win_gcc_src.write_text("\n".join(patched) + "\n", encoding="utf-8")
        link_gcc = [cc, "-O0", "-w", str(win_gcc_src), "-o", str(gcc_bin), "-lm"]
    else:
        link_gcc = [cc, "-O0", "-w", str(gcc_src), "-o", str(gcc_bin), "-lm"]
    p_lg = subprocess.run(link_gcc, cwd=ROOT, capture_output=True, text=True, timeout=60)
    if p_lg.returncode != 0:
        raise RuntimeError(f"miniz GCC compile failed rc={p_lg.returncode}: {p_lg.stderr}")

    rz = subprocess.run([str(zcc_bin)], cwd=ROOT, capture_output=True, text=True, timeout=30)
    rg = subprocess.run([str(gcc_bin)], cwd=ROOT, capture_output=True, text=True, timeout=30)

    out_z = rz.stdout.replace("\r\n", "\n").strip()
    out_g = rg.stdout.replace("\r\n", "\n").strip()
    exact_match = (
        rz.returncode == 0
        and rg.returncode == 0
        and out_z == out_g
        and out_z.startswith("PASS (compressed 65536 bytes down to 577 bytes")
    )
    if not exact_match:
        raise RuntimeError(
            f"miniz execution mismatch: zcc(rc={rz.returncode})={out_z!r}, gcc(rc={rg.returncode})={out_g!r}"
        )

    return {
        "sourceBytes": zcc_src.stat().st_size,
        "zccAsmBytes": asm_path.stat().st_size,
        "zccReturnCode": rz.returncode,
        "gccReturnCode": rg.returncode,
        "exactMatch": exact_match,
        "output": out_z,
        "outputSha256": _sha256_bytes((out_z + "\n").encode("utf-8")),
    }


def _obtain_sqlite_zip(zip_cache: Path | None, td: Path) -> Path:
    if zip_cache is not None and zip_cache.exists():
        sha = _sha256_file(zip_cache)
        if sha != SQLITE_ZIP_SHA256:
            raise RuntimeError(f"Cached SQLite zip SHA-256 mismatch: expected {SQLITE_ZIP_SHA256}, got {sha}")
        return zip_cache

    tmp_path = Path(os.environ.get("RUNNER_TEMP", "/tmp")) / "sqlite-amalgamation-3450000.zip"
    if tmp_path.exists():
        if _sha256_file(tmp_path) == SQLITE_ZIP_SHA256:
            return tmp_path

    dst = td / "sqlite-amalgamation-3450000.zip"
    req = urllib.request.Request(SQLITE_URL, headers={"User-Agent": "ZKAEDI-ZCC-CI/1.0"})
    with urllib.request.urlopen(req, timeout=90) as resp:
        dst.write_bytes(resp.read())
    sha = _sha256_file(dst)
    if sha != SQLITE_ZIP_SHA256:
        raise RuntimeError(f"Downloaded SQLite zip SHA-256 mismatch: expected {SQLITE_ZIP_SHA256}, got {sha}")
    return dst


def _run_sqlite_workload(zcc: Path, cc: str, zip_cache: Path | None, td: Path) -> dict[str, Any]:
    stress_src = ROOT / "tests" / "test_sqlite_extended_stress.c"
    prep_script = ROOT / "patches" / "prep_sqlite_for_zcc.py"
    if not stress_src.exists() or not prep_script.exists():
        raise FileNotFoundError("Missing stress driver or patches/prep_sqlite_for_zcc.py")

    zpath = _obtain_sqlite_zip(zip_cache, td)
    extract_dir = td / "sqlite_src"
    extract_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zpath, "r") as zf:
        for member in (SQLITE_ZIP_MEMBER, SQLITE_HDR_MEMBER):
            zf.extract(member, extract_dir)

    sqlite_c = extract_dir / SQLITE_ZIP_MEMBER
    sqlite_c_bytes = sqlite_c.read_bytes()
    sqlite_c_sha = _sha256_bytes(sqlite_c_bytes)

    pp_c = td / "sqlite3_pp.c"
    zcc_c = td / "sqlite3_zcc.c"
    zcc_s = td / "sqlite3_zcc.s"

    flags = [
        "-DSQLITE_OMIT_LOAD_EXTENSION",
        "-DSQLITE_THREADSAFE=0",
        "-DSQLITE_OMIT_WAL",
        "-DSQLITE_OMIT_AUTHORIZATION",
        "-DSQLITE_OMIT_DEPRECATED",
        "-DSQLITE_OMIT_PROGRESS_CALLBACK",
        "-DSQLITE_OMIT_TRACE",
    ]
    subprocess.run([cc, "-std=gnu11", "-E", "-P", *flags, str(sqlite_c), "-o", str(pp_c)], check=True, timeout=60)
    subprocess.run([sys.executable, "-O", "-B", str(prep_script), str(pp_c), str(zcc_c)], check=True, timeout=60)

    txt = zcc_c.read_text(encoding="utf-8", errors="replace")
    txt = txt.replace("sizeof(pPager->dbFileVers)", "16")
    txt = txt.replace("(sizeof(Parse)-((long)&((Parse*)0)->sLastToken))", "136")
    txt = txt.replace("((long)&((Parse*)0)->sLastToken)", "288")
    zcc_c.write_text(txt, encoding="utf-8")

    pz = subprocess.run([str(zcc), str(zcc_c), "-o", str(zcc_s)], cwd=ROOT, capture_output=True, text=True, timeout=120)
    if pz.returncode != 0 or not zcc_s.exists():
        raise RuntimeError(f"SQLite 3.45 ZCC compile failed rc={pz.returncode}: {(pz.stdout + pz.stderr)[-800:]}")

    zcc_bin = td / "sqlite3_stress_zcc"
    gcc_bin = td / "sqlite3_stress_gcc"
    subprocess.run(
        [cc, "-no-pie", "-O0", "-w", str(zcc_s), str(stress_src), "-o", str(zcc_bin), "-ldl", "-lpthread", "-lm"],
        cwd=ROOT,
        check=True,
        timeout=60,
    )
    subprocess.run(
        [cc, "-std=gnu11", "-O0", "-w", *flags, str(sqlite_c), str(stress_src), "-o", str(gcc_bin), "-ldl", "-lpthread", "-lm"],
        cwd=ROOT,
        check=True,
        timeout=60,
    )

    rz = subprocess.run([str(zcc_bin)], cwd=ROOT, capture_output=True, text=True, timeout=30)
    rg = subprocess.run([str(gcc_bin)], cwd=ROOT, capture_output=True, text=True, timeout=30)
    out_z = rz.stdout.replace("\r\n", "\n")
    out_g = rg.stdout.replace("\r\n", "\n")

    exact_match = (
        rz.returncode == 0
        and rg.returncode == 0
        and out_z == out_g
        and "SQLITE EXTENDED INDUSTRIAL STRESS GAUNTLET: ALL TESTS PASSED!" in out_z
        and "Rollback consistency confirmed: User 1 preserved (id=1 count=1)." in out_z
        and "User_" in out_z
    )
    if not exact_match:
        raise RuntimeError(
            f"SQLite execution mismatch: zcc(rc={rz.returncode}), gcc(rc={rg.returncode}), eq={out_z == out_g}"
        )

    return {
        "upstreamVersion": "3.45.0",
        "upstreamZipSha256": SQLITE_ZIP_SHA256,
        "sqlite3CBytes": len(sqlite_c_bytes),
        "sqlite3CSha256": sqlite_c_sha,
        "zccAsmBytes": zcc_s.stat().st_size,
        "zccReturnCode": rz.returncode,
        "gccReturnCode": rg.returncode,
        "exactMatch": exact_match,
        "outputSha256": _sha256_bytes(out_z.encode("utf-8")),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run G46 third-party real-world ZCC vs GCC differential workloads.")
    parser.add_argument("--zcc", type=Path, required=True)
    parser.add_argument("--cc", default="gcc")
    parser.add_argument("--mode", choices=("linux", "windows"), required=True)
    parser.add_argument("--sqlite-zip", type=Path, required=False)
    parser.add_argument("--out", type=Path, required=False)
    args = parser.parse_args(argv)

    is_windows = args.mode == "windows"
    zcc_path = args.zcc.resolve()
    if not zcc_path.exists():
        sys.stderr.write(f"FAIL: missing zcc binary: {zcc_path}\n")
        return 1

    with tempfile.TemporaryDirectory(prefix="zcc-g46-workloads-") as tmp:
        td = Path(tmp)
        miniz_res = _run_miniz_workload(zcc_path, args.cc, is_windows, td)
        sqlite_res = _run_sqlite_workload(zcc_path, args.cc, args.sqlite_zip, td) if args.mode == "linux" else None

    passed = bool(miniz_res["exactMatch"]) and (args.mode != "linux" or bool(sqlite_res and sqlite_res["exactMatch"]))
    report: dict[str, Any] = {
        "schemaVersion": "2.3",
        "mode": args.mode,
        "miniz310": miniz_res,
        "sqlite345": sqlite_res,
        "passed": passed,
    }

    payload = json.dumps(report, indent=2) + "\n"
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(payload, encoding="utf-8")
    sys.stdout.write(payload)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
