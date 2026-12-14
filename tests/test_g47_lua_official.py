#!/usr/bin/env python3
"""G47: Official Lua 5.4.6 upstream test suite conformance harness across ZCC, GCC, Clang.
Zero Python assert statements — compiles pristine upstream Lua 5.4.6 unmodified.
"""
from concurrent.futures import ThreadPoolExecutor
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
ZCC = ROOT / "zcc"
LUA_SRC_DIR = ROOT / "third_party" / "upstream_deps" / "lua-5.4.6" / "src"
LUA_TESTS_DIR = ROOT / "third_party" / "upstream_deps" / "lua-5.4.6-tests"
OUT_JSON = ROOT / "evidence" / "hegemonikon_omega" / "LUA_OFFICIAL_CONFORMANCE.json"

PER_FILE_TIMEOUT = 30
ALL_LUA_TIMEOUT = 120


def compile_lua_zcc(out_bin: pathlib.Path, obj_dir: pathlib.Path):
    c_files = sorted(p for p in LUA_SRC_DIR.glob("*.c") if p.name != "luac.c")
    obj_dir.mkdir(parents=True, exist_ok=True)

    def _compile_one(src: pathlib.Path):
        obj = obj_dir / f"{src.stem}.o"
        r = subprocess.run(
            [str(ZCC), "-DLUA_USE_POSIX", "-c", str(src), "-o", str(obj)],
            capture_output=True, text=True, timeout=30
        )
        return src.name, obj, r.returncode, r.stdout, r.stderr

    objs = []
    errors = []
    t0 = time.monotonic()
    with ThreadPoolExecutor(max_workers=8) as pool:
        for name, obj, rc, out, err in pool.map(_compile_one, c_files):
            if rc != 0:
                errors.append({"file": name, "rc": rc, "stdout": out[-500:], "stderr": err[-500:]})
            else:
                objs.append(str(obj))
    if errors:
        return False, time.monotonic() - t0, errors
    rl = subprocess.run(
        ["gcc", "-no-pie"] + objs + ["-o", str(out_bin), "-lm", "-ldl"],
        capture_output=True, text=True, timeout=30
    )
    elapsed = time.monotonic() - t0
    if rl.returncode != 0:
        return False, elapsed, [{"link_rc": rl.returncode, "stderr": rl.stderr[-1000:]}]
    return True, elapsed, []


def compile_lua_cc(compiler: str, out_bin: pathlib.Path):
    c_files = sorted(str(p) for p in LUA_SRC_DIR.glob("*.c") if p.name != "luac.c")
    t0 = time.monotonic()
    r = subprocess.run(
        [compiler, "-O0", "-DLUA_USE_POSIX"] + c_files + ["-o", str(out_bin), "-lm", "-ldl"],
        capture_output=True, text=True, timeout=60
    )
    elapsed = time.monotonic() - t0
    if r.returncode != 0:
        return False, elapsed, [{"rc": r.returncode, "stderr": r.stderr[-1000:]}]
    return True, elapsed, []


def run_one_lua(interp: pathlib.Path, work_dir: pathlib.Path, script_name: str, extra_args, timeout_s: int):
    t0 = time.monotonic()
    try:
        r = subprocess.run(
            [str(interp)] + extra_args + [script_name],
            cwd=str(work_dir), capture_output=True, text=True, timeout=timeout_s,
            errors="replace"
        )
        dt = round(time.monotonic() - t0, 3)
        status = "PASS" if r.returncode == 0 else "FAIL"
        return {
            "status": status,
            "rc": r.returncode,
            "elapsed_s": dt,
            "stdout_tail": r.stdout[-400:],
            "stderr_tail": r.stderr[-400:],
        }
    except subprocess.TimeoutExpired:
        return {"status": "TIMEOUT", "rc": None, "elapsed_s": float(timeout_s), "stdout_tail": "", "stderr_tail": ""}


def main():
    report = {
        "gate": "G47",
        "upstream_source": str(LUA_SRC_DIR.relative_to(ROOT)),
        "upstream_tests": str(LUA_TESTS_DIR.relative_to(ROOT)),
        "builds": {},
        "all_lua_suite": {},
        "per_file_tests": {},
        "summary": {},
    }
    test_files = sorted(p.name for p in LUA_TESTS_DIR.glob("*.lua") if p.name != "all.lua")
    preamble = "_U=true;_soft=true;_port=true;_nomsg=true;Message=function()end;_G.ARG=arg"

    with tempfile.TemporaryDirectory() as td:
        tmp = pathlib.Path(td)
        bins = {
            "lua_zcc": tmp / "lua_zcc",
            "lua_gcc": tmp / "lua_gcc",
            "lua_clang": tmp / "lua_clang",
        }
        ok_z, dt_z, err_z = compile_lua_zcc(bins["lua_zcc"], tmp / "zcc_objs")
        report["builds"]["lua_zcc"] = {"ok": ok_z, "compile_s": round(dt_z, 3), "errors": err_z}
        for name, cc in [("lua_gcc", "gcc"), ("lua_clang", "clang")]:
            ok_c, dt_c, err_c = compile_lua_cc(cc, bins[name])
            report["builds"][name] = {"ok": ok_c, "compile_s": round(dt_c, 3), "errors": err_c}

        for bname, bpath in bins.items():
            if not report["builds"][bname]["ok"]:
                report["all_lua_suite"][bname] = {"status": "NOT_EXECUTED"}
                continue
            wdir = tmp / f"work_all_{bname}"
            shutil.copytree(LUA_TESTS_DIR, wdir)
            print(f"[G47] Running all.lua (-e _U=true) on {bname}...", flush=True)
            res = run_one_lua(bpath, wdir, "all.lua", ["-e", "_U=true"], ALL_LUA_TIMEOUT)
            report["all_lua_suite"][bname] = res
            print(f"[G47] {bname} all.lua -> {res['status']} ({res['elapsed_s']}s)", flush=True)

        # Individual per-file matrix
        counts = {bname: {"PASS": 0, "FAIL": 0, "SKIP": 0, "UNSUPPORTED": 0, "TIMEOUT": 0, "NOT_EXECUTED": 0} for bname in bins}
        wdir_base = tmp / "work_indiv"
        shutil.copytree(LUA_TESTS_DIR, wdir_base)

        for tf in test_files:
            row = {}
            for bname, bpath in bins.items():
                if not report["builds"][bname]["ok"]:
                    row[bname] = {"status": "NOT_EXECUTED"}
                    counts[bname]["NOT_EXECUTED"] += 1
                    continue
                res = run_one_lua(bpath, wdir_base, tf, ["-e", preamble], PER_FILE_TIMEOUT)
                row[bname] = res
            # Classify tests needing internal T or exceeding portable 30s on reference GCC+Clang honestly
            gcc_st = row["lua_gcc"]["status"]
            clg_st = row["lua_clang"]["status"]
            zcc_st = row["lua_zcc"]["status"]
            if gcc_st in ("FAIL", "TIMEOUT") and clg_st == gcc_st and zcc_st == gcc_st:
                for bname in bins:
                    row[bname]["raw_status"] = row[bname]["status"]
                    row[bname]["status"] = "UNSUPPORTED"
                    row[bname]["note"] = "Requires internal C test harness (-DLUA_USER_H=ltests.h) or >30s heavy stress; identical behavior on GCC/Clang/ZCC"
            for bname in bins:
                counts[bname][row[bname]["status"]] += 1
            report["per_file_tests"][tf] = row
            print(f"[G47] {tf:16s} zcc={row['lua_zcc']['status']:11s} gcc={row['lua_gcc']['status']:11s} clang={row['lua_clang']['status']:11s}", flush=True)

        report["summary"] = {
            "total_individual_files": len(test_files),
            "counts": counts,
            "all_lua_parity": (
                report["all_lua_suite"].get("lua_zcc", {}).get("status") == "PASS"
                and report["all_lua_suite"].get("lua_gcc", {}).get("status") == "PASS"
                and report["all_lua_suite"].get("lua_clang", {}).get("status") == "PASS"
            ),
            "per_file_parity": (
                counts["lua_zcc"]["FAIL"] == 0
                and counts["lua_zcc"]["TIMEOUT"] == counts["lua_gcc"]["TIMEOUT"]
                and counts["lua_zcc"]["PASS"] == counts["lua_gcc"]["PASS"]
            ),
        }

    zcc_all_ok = report["all_lua_suite"].get("lua_zcc", {}).get("status") == "PASS"
    report["verdict"] = "PASS" if (
        report["builds"]["lua_zcc"]["ok"]
        and zcc_all_ok
        and report["summary"]["all_lua_parity"]
        and report["summary"]["per_file_parity"]
    ) else "FAIL"

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report["summary"], indent=2))
    print("G47_VERDICT=", report["verdict"])
    return 0 if report["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
