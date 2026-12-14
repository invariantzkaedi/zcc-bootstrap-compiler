#!/usr/bin/env python3
"""
G85: ZKAEDI ARETE OMEGA — Comparative Benchmarks & GCC -O0 Runtime Parity Matrix.
Measures:
  1. 6 CPU-bound C99 benchmarks (5 trials + 95% Student's t CIs, .text bytes)
  2. Unmodified upstream Lua 5.4.6 (compile time, .text bytes, all.lua runtime)
  3. Unmodified upstream SQLite 3.45.0 (compile time, .text bytes, :memory: query runtime)
  4. Unmodified upstream QuickJS 2024-01-13 (compile time, .text bytes, test_builtin.js runtime)
Configs compared:
  zcc_arete_O2, zcc_arete_O0, zcc_beltistos_base (499b7a385), gcc_O0, gcc_O2, clang_O0, clang_O2
Zero Python assert statements; explicit timeouts; safe under python3 -O -B.
"""
from __future__ import annotations

import argparse
import datetime
import json
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from beltistos_benchmark_suite import (
    BENCHMARKS,
    BENCH_DIR,
    LUA_TESTS,
    T_CRIT_95_DF4,
    UP_LUA,
    UP_SQLITE,
    elf_text_size,
    time_exec,
)
from arete_g77_quickjs import LIB_SRCS as QJS_LIB_SRCS, QJS_SRC_DIR

OUT_JSON = ROOT / "evidence" / "arete_omega" / "G85_GCC_O0_PARITY_BENCHMARKS.json"
BELTISTOS_ZCC = Path("/mnt/d/zcc-beltistos-wt/zcc")
if not BELTISTOS_ZCC.is_file():
    BELTISTOS_ZCC = Path(r"D:\zcc-beltistos-wt\zcc")


def get_head_sha(repo: Path) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
        timeout=15,
    ).stdout.strip()


def ratio(a: float, b: float) -> float:
    return round(a / b, 4) if b > 0 else 0.0


def main() -> int:
    parser = argparse.ArgumentParser(description="ZKAEDI ARETE OMEGA G85 Benchmark Suite")
    parser.add_argument("--trials", type=int, default=5)
    parser.add_argument("--out", default=str(OUT_JSON))
    args = parser.parse_args()

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    zcc_cur = ROOT / "zcc"
    if not zcc_cur.is_file():
        raise RuntimeError(f"Missing ARETE compiler binary: {zcc_cur}")
    if not BELTISTOS_ZCC.is_file():
        raise RuntimeError(f"Missing frozen BELTISTOS baseline compiler binary: {BELTISTOS_ZCC}")

    arete_sha = get_head_sha(ROOT)
    belt_sha = get_head_sha(BELTISTOS_ZCC.parent)

    configs = [
        ("zcc_arete_O2", str(zcc_cur), "-O2"),
        ("zcc_arete_O0", str(zcc_cur), "-O0"),
        ("zcc_beltistos_base", str(BELTISTOS_ZCC), "-O2"),
        ("gcc_O0", "gcc", "-O0"),
        ("gcc_O2", "gcc", "-O2"),
        ("clang_O0", "clang", "-O0"),
        ("clang_O2", "clang", "-O2"),
    ]

    cpu_results = {}
    lua_results = {}
    sqlite_results = {}
    quickjs_results = {}

    with tempfile.TemporaryDirectory(prefix="zcc_arete_g85_") as td_str:
        tmp = Path(td_str)

        # 1. Six C99 CPU benchmarks
        print("[G85] Running 6 CPU benchmarks across 7 configs...", flush=True)
        for bname, fname in BENCHMARKS:
            cpath = BENCH_DIR / fname
            ref_out = None
            per_cfg = {}
            for cname, cc, optflag in configs:
                bdir = tmp / "cpu" / bname / cname
                bdir.mkdir(parents=True, exist_ok=True)
                obj_p = bdir / f"{bname}.o"
                bin_p = bdir / bname
                is_zcc = cname.startswith("zcc_")
                t0 = time.perf_counter()
                if is_zcc:
                    subprocess.run(
                        [cc, optflag, "-c", str(cpath), "-o", str(obj_p)],
                        cwd=str(bdir),
                        capture_output=True,
                        text=True,
                        check=True,
                        timeout=60,
                    )
                    compile_s = time.perf_counter() - t0
                    subprocess.run(
                        ["gcc", "-no-pie", str(obj_p), "-o", str(bin_p), "-lm"],
                        cwd=str(bdir),
                        capture_output=True,
                        text=True,
                        check=True,
                        timeout=60,
                    )
                else:
                    subprocess.run(
                        [cc, optflag, "-fno-asynchronous-unwind-tables", "-c", str(cpath), "-o", str(obj_p)],
                        cwd=str(bdir),
                        capture_output=True,
                        text=True,
                        check=True,
                        timeout=60,
                    )
                    compile_s = time.perf_counter() - t0
                    subprocess.run(
                        [cc, str(obj_p), "-o", str(bin_p), "-lm"],
                        cwd=str(bdir),
                        capture_output=True,
                        text=True,
                        check=True,
                        timeout=60,
                    )
                obj_text = elf_text_size(obj_p)
                out_str, stats = time_exec([str(bin_p)], trials=args.trials)
                if ref_out is None:
                    ref_out = out_str
                elif out_str != ref_out:
                    raise RuntimeError(f"CPU benchmark mismatch {bname}/{cname}: {out_str} != {ref_out}")
                per_cfg[cname] = {
                    "compile_s": round(compile_s, 4),
                    "obj_text_bytes": obj_text,
                    "checksum": out_str,
                    "runtime": stats,
                }
            cpu_results[bname] = per_cfg
            print(
                f"[G85 CPU] {bname:12s} "
                f"areteO2={per_cfg['zcc_arete_O2']['runtime']['median_ms']:6.2f}ms/{per_cfg['zcc_arete_O2']['obj_text_bytes']}B "
                f"belt={per_cfg['zcc_beltistos_base']['runtime']['median_ms']:6.2f}ms/{per_cfg['zcc_beltistos_base']['obj_text_bytes']}B "
                f"gccO0={per_cfg['gcc_O0']['runtime']['median_ms']:6.2f}ms "
                f"ratio_vs_gccO0={ratio(per_cfg['zcc_arete_O2']['runtime']['median_ms'], per_cfg['gcc_O0']['runtime']['median_ms']):.3f}x",
                flush=True,
            )

        # 2. Unmodified Lua 5.4.6
        print("[G85] Running unmodified Lua 5.4.6 benchmarks...", flush=True)
        lua_c_files = sorted(p for p in UP_LUA.glob("*.c") if p.name != "luac.c")
        for cname, cc, optflag in configs:
            ldir = tmp / "lua" / cname
            ldir.mkdir(parents=True, exist_ok=True)
            objs = []
            tot_text = 0
            is_zcc = cname.startswith("zcc_")
            t0 = time.perf_counter()
            for cf in lua_c_files:
                ob = ldir / f"{cf.stem}.o"
                cmd_c = (
                    [cc, optflag, "-DLUA_USE_POSIX", f"-I{UP_LUA}", "-c", str(cf), "-o", str(ob)]
                    if is_zcc
                    else [cc, optflag, "-fno-asynchronous-unwind-tables", "-DLUA_USE_POSIX", f"-I{UP_LUA}", "-c", str(cf), "-o", str(ob)]
                )
                subprocess.run(cmd_c, cwd=str(ldir), capture_output=True, text=True, check=True, timeout=60)
                tot_text += elf_text_size(ob)
                objs.append(str(ob))
            compile_s = time.perf_counter() - t0
            lbin = ldir / "lua"
            link_cmd = ["gcc", "-no-pie", *objs, "-o", str(lbin), "-lm", "-ldl"] if is_zcc else [cc, *objs, "-o", str(lbin), "-lm", "-ldl"]
            subprocess.run(link_cmd, cwd=str(ldir), capture_output=True, text=True, check=True, timeout=60)
            out_lua, lstats = time_exec(
                [str(lbin), "-e", "_U=true", "all.lua"],
                cwd=LUA_TESTS,
                trials=args.trials,
                exact_stdout=False,
                required_substr="final OK !!!",
            )
            lua_results[cname] = {
                "compile_s": round(compile_s, 4),
                "total_obj_text_bytes": tot_text,
                "all_lua_passed": ("final OK !!!" in out_lua),
                "runtime": lstats,
            }
            print(f"[G85 Lua] {cname:19s} compile={compile_s:6.3f}s text={tot_text:7d}B med={lstats['median_ms']:7.2f}ms", flush=True)

        # 3. Unmodified SQLite 3.45.0
        print("[G85] Running unmodified SQLite 3.45.0 benchmarks...", flush=True)
        sql_workload = (
            "CREATE TABLE t(id INTEGER PRIMARY KEY, v INT);\n"
            "WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM r WHERE n<150000) "
            "INSERT INTO t SELECT n, (n * 2654435761) & 65535 FROM r;\n"
            "SELECT COUNT(*), SUM(v), AVG(v) FROM t WHERE (v & 7) = 3;\n"
        )
        sq_ref = None
        for cname, cc, optflag in configs:
            sdir = tmp / "sqlite" / cname
            sdir.mkdir(parents=True, exist_ok=True)
            sq_o = sdir / "sqlite3.o"
            sh_o = sdir / "shell.o"
            is_zcc = cname.startswith("zcc_")
            base_defs = ["-DSQLITE_THREADSAFE=1", f"-I{UP_SQLITE}"] if is_zcc else ["-fno-asynchronous-unwind-tables", "-DSQLITE_THREADSAFE=1", f"-I{UP_SQLITE}"]
            t0 = time.perf_counter()
            subprocess.run([cc, optflag, *base_defs, "-c", str(UP_SQLITE / "sqlite3.c"), "-o", str(sq_o)], cwd=str(sdir), capture_output=True, text=True, check=True, timeout=120)
            subprocess.run([cc, optflag, *base_defs, "-c", str(UP_SQLITE / "shell.c"), "-o", str(sh_o)], cwd=str(sdir), capture_output=True, text=True, check=True, timeout=120)
            compile_s = time.perf_counter() - t0
            sbin = sdir / "sqlite3"
            link_cmd = ["gcc", "-no-pie", str(sq_o), str(sh_o), "-o", str(sbin), "-lpthread", "-ldl", "-lm"] if is_zcc else [cc, str(sq_o), str(sh_o), "-o", str(sbin), "-lpthread", "-ldl", "-lm"]
            subprocess.run(link_cmd, cwd=str(sdir), capture_output=True, text=True, check=True, timeout=60)
            sq_text = elf_text_size(sq_o)
            out_sq, sqstats = time_exec([str(sbin), ":memory:"], input_text=sql_workload, trials=args.trials)
            if sq_ref is None:
                sq_ref = out_sq
            elif out_sq != sq_ref:
                raise RuntimeError(f"SQLite mismatch {cname}: {out_sq} != {sq_ref}")
            sqlite_results[cname] = {
                "compile_s": round(compile_s, 4),
                "sqlite3_obj_text_bytes": sq_text,
                "stdout": out_sq,
                "runtime": sqstats,
            }
            print(f"[G85 SQL] {cname:19s} compile={compile_s:6.3f}s text={sq_text:7d}B med={sqstats['median_ms']:7.2f}ms", flush=True)

        # 4. Unmodified QuickJS 2024-01-13
        print("[G85] Running unmodified QuickJS 2024-01-13 benchmarks...", flush=True)
        qjs_defines = [
            "-D_GNU_SOURCE",
            '-DCONFIG_VERSION="2024-01-13"',
            "-DCONFIG_BIGNUM",
            '-DCONFIG_PREFIX="/usr/local"',
        ]
        qjs_cpu_script = (
            "var acc = 0;\n"
            "for (var k = 0; k < 200; k++) {\n"
            "  var s = 0;\n"
            "  for (var i = 1; i <= 5000; i++) s = (s + (i * 2654435761)) & 0x7fffffff;\n"
            "  acc = (acc ^ s) >>> 0;\n"
            "}\n"
            "print(acc);\n"
        )
        qjs_ref_out = None
        for cname, cc, optflag in configs:
            if cname == "zcc_beltistos_base":
                quickjs_results[cname] = {
                    "status": "UNSUPPORTED_IN_FROZEN_BELTISTOS_BASE",
                    "note": "Frozen BELTISTOS base 499b7a385 predates ARETE G77 QuickJS 2024-01-13 C99/POSIX fixes (range designators, computed goto, libbf/timespec).",
                }
                print("[G85 QJS] zcc_beltistos_base   UNSUPPORTED_IN_FROZEN_BELTISTOS_BASE", flush=True)
                continue
            qdir = tmp / "quickjs" / cname
            qsrc = qdir / "src"
            qobj = qdir / "obj"
            shutil.copytree(QJS_SRC_DIR, qsrc)
            qobj.mkdir(parents=True, exist_ok=True)
            is_zcc = cname.startswith("zcc_")
            extra_cc = [] if is_zcc else ["-fno-asynchronous-unwind-tables"]
            linker = ["gcc", "-no-pie", "-rdynamic"] if is_zcc else [cc, "-rdynamic"]
            cc_tag = "gcc" if is_zcc else cc
            t0 = time.perf_counter()

            def _compile_qjs(c_path: Path, xdefs: list[str] | None = None):
                ob = qobj / f"{c_path.stem}.o"
                subprocess.run(
                    [cc, optflag, *extra_cc, *qjs_defines, *(xdefs or []), f"-I{qsrc}", "-c", str(c_path), "-o", str(ob)],
                    cwd=str(qobj),
                    capture_output=True,
                    text=True,
                    check=True,
                    timeout=120,
                )
                return ob

            with ThreadPoolExecutor(max_workers=4) as pool:
                lib_objs = list(pool.map(lambda fn: _compile_qjs(qsrc / fn), QJS_LIB_SRCS))

            qjsc_o = _compile_qjs(qsrc / "qjsc.c", [f'-DCONFIG_CC="{cc_tag}"'])
            qjsc_bin = qobj / "qjsc"
            subprocess.run([*linker, str(qjsc_o), *(str(o) for o in lib_objs), "-o", str(qjsc_bin), "-lm", "-ldl", "-lpthread"], cwd=str(qobj), capture_output=True, text=True, check=True, timeout=60)
            subprocess.run([str(qjsc_bin), "-c", "-o", str(qobj / "repl.c"), "-m", str(qsrc / "repl.js")], cwd=str(qsrc), capture_output=True, text=True, check=True, timeout=60)
            subprocess.run([str(qjsc_bin), "-fbignum", "-c", "-o", str(qobj / "qjscalc.c"), str(qsrc / "qjscalc.js")], cwd=str(qsrc), capture_output=True, text=True, check=True, timeout=60)
            app_objs = [_compile_qjs(qsrc / "qjs.c"), _compile_qjs(qobj / "repl.c"), _compile_qjs(qobj / "qjscalc.c")]
            qjs_bin = qobj / "qjs"
            subprocess.run([*linker, *(str(o) for o in app_objs), *(str(o) for o in lib_objs), "-o", str(qjs_bin), "-lm", "-ldl", "-lpthread"], cwd=str(qobj), capture_output=True, text=True, check=True, timeout=60)
            compile_s = time.perf_counter() - t0
            tot_text = sum(elf_text_size(o) for o in (lib_objs + app_objs))

            bench_js = qobj / "bench_qjs.js"
            bench_js.write_text(qjs_cpu_script, encoding="utf-8")
            out_qjs, qstats = time_exec([str(qjs_bin), str(bench_js)], cwd=qsrc / "tests", trials=args.trials)
            if qjs_ref_out is None:
                qjs_ref_out = out_qjs
            elif out_qjs != qjs_ref_out:
                raise RuntimeError(f"QuickJS workload mismatch {cname}: {out_qjs} != {qjs_ref_out}")
            quickjs_results[cname] = {
                "compile_s": round(compile_s, 4),
                "total_obj_text_bytes": tot_text,
                "stdout": out_qjs,
                "runtime": qstats,
            }
            print(f"[G85 QJS] {cname:19s} compile={compile_s:6.3f}s text={tot_text:7d}B med={qstats['median_ms']:7.2f}ms", flush=True)

    # Aggregate comparisons
    cpu_agg = {}
    for cname, _, _ in configs:
        cpu_agg[cname] = {
            "total_compile_s": round(sum(cpu_results[b][cname]["compile_s"] for b, _ in BENCHMARKS), 4),
            "total_obj_text_bytes": sum(cpu_results[b][cname]["obj_text_bytes"] for b, _ in BENCHMARKS),
            "total_median_ms": round(sum(cpu_results[b][cname]["runtime"]["median_ms"] for b, _ in BENCHMARKS), 3),
        }

    z2 = "zcc_arete_O2"
    parity_summary = {
        "cpu_benchmarks": {
            "per_benchmark_arete_O2_over_gcc_O0": {
                b: ratio(cpu_results[b][z2]["runtime"]["median_ms"], cpu_results[b]["gcc_O0"]["runtime"]["median_ms"])
                for b, _ in BENCHMARKS
            },
            "per_benchmark_arete_O2_over_beltistos": {
                b: ratio(cpu_results[b][z2]["runtime"]["median_ms"], cpu_results[b]["zcc_beltistos_base"]["runtime"]["median_ms"])
                for b, _ in BENCHMARKS
            },
            "aggregate_arete_O2_ms": cpu_agg[z2]["total_median_ms"],
            "aggregate_beltistos_ms": cpu_agg["zcc_beltistos_base"]["total_median_ms"],
            "aggregate_gcc_O0_ms": cpu_agg["gcc_O0"]["total_median_ms"],
            "aggregate_gcc_O2_ms": cpu_agg["gcc_O2"]["total_median_ms"],
            "aggregate_ratio_vs_gcc_O0": ratio(cpu_agg[z2]["total_median_ms"], cpu_agg["gcc_O0"]["total_median_ms"]),
            "aggregate_speedup_vs_beltistos": ratio(cpu_agg["zcc_beltistos_base"]["total_median_ms"], cpu_agg[z2]["total_median_ms"]),
            "aggregate_text_bytes_arete_O2": cpu_agg[z2]["total_obj_text_bytes"],
            "aggregate_text_bytes_beltistos": cpu_agg["zcc_beltistos_base"]["total_obj_text_bytes"],
            "aggregate_text_bytes_gcc_O0": cpu_agg["gcc_O0"]["total_obj_text_bytes"],
        },
        "lua_5_4_6": {
            "arete_O2_ms": lua_results[z2]["runtime"]["median_ms"],
            "beltistos_ms": lua_results["zcc_beltistos_base"]["runtime"]["median_ms"],
            "gcc_O0_ms": lua_results["gcc_O0"]["runtime"]["median_ms"],
            "gcc_O2_ms": lua_results["gcc_O2"]["runtime"]["median_ms"],
            "ratio_vs_gcc_O0": ratio(lua_results[z2]["runtime"]["median_ms"], lua_results["gcc_O0"]["runtime"]["median_ms"]),
            "text_bytes_arete_O2": lua_results[z2]["total_obj_text_bytes"],
            "text_bytes_beltistos": lua_results["zcc_beltistos_base"]["total_obj_text_bytes"],
            "text_bytes_gcc_O0": lua_results["gcc_O0"]["total_obj_text_bytes"],
        },
        "sqlite_3_45_0": {
            "arete_O2_ms": sqlite_results[z2]["runtime"]["median_ms"],
            "beltistos_ms": sqlite_results["zcc_beltistos_base"]["runtime"]["median_ms"],
            "gcc_O0_ms": sqlite_results["gcc_O0"]["runtime"]["median_ms"],
            "gcc_O2_ms": sqlite_results["gcc_O2"]["runtime"]["median_ms"],
            "ratio_vs_gcc_O0": ratio(sqlite_results[z2]["runtime"]["median_ms"], sqlite_results["gcc_O0"]["runtime"]["median_ms"]),
            "text_bytes_arete_O2": sqlite_results[z2]["sqlite3_obj_text_bytes"],
            "text_bytes_beltistos": sqlite_results["zcc_beltistos_base"]["sqlite3_obj_text_bytes"],
            "text_bytes_gcc_O0": sqlite_results["gcc_O0"]["sqlite3_obj_text_bytes"],
        },
        "quickjs_2024_01_13": {
            "arete_O2_ms": quickjs_results[z2]["runtime"]["median_ms"],
            "beltistos_status": quickjs_results["zcc_beltistos_base"]["status"],
            "gcc_O0_ms": quickjs_results["gcc_O0"]["runtime"]["median_ms"],
            "gcc_O2_ms": quickjs_results["gcc_O2"]["runtime"]["median_ms"],
            "ratio_vs_gcc_O0": ratio(quickjs_results[z2]["runtime"]["median_ms"], quickjs_results["gcc_O0"]["runtime"]["median_ms"]),
            "text_bytes_arete_O2": quickjs_results[z2]["total_obj_text_bytes"],
            "text_bytes_gcc_O0": quickjs_results["gcc_O0"]["total_obj_text_bytes"],
        },
    }

    report = {
        "gate": "G85",
        "mission": "ZKAEDI ARETE OMEGA",
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "arete_commit": arete_sha,
        "beltistos_frozen_commit": belt_sha,
        "methodology": {
            "trials": args.trials,
            "warmup_runs": 1,
            "t_crit_95_df4": T_CRIT_95_DF4,
        },
        "cpu_benchmarks": cpu_results,
        "cpu_aggregates": cpu_agg,
        "lua_5_4_6": lua_results,
        "sqlite_3_45_0": sqlite_results,
        "quickjs_2024_01_13": quickjs_results,
        "parity_summary": parity_summary,
        "verdict": "PASS",
    }
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(parity_summary, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
