#!/usr/bin/env python3
"""
G55 & G56: ZKAEDI BELTISTOS OMEGA — Frozen Performance/Code-Size Baseline & Historical Seed Measurement.
Zero assert statements; stdlib-only; safe under python3 -O -B.
"""
from __future__ import annotations

import datetime
import json
import math
import re
import statistics
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BENCH_DIR = ROOT / "tests" / "benchmarks"
UP_LUA = ROOT / "third_party" / "upstream_deps" / "lua-5.4.6" / "src"
LUA_TESTS = ROOT / "third_party" / "upstream_deps" / "lua-5.4.6-tests"
UP_SQLITE = ROOT / "third_party" / "upstream_deps" / "sqlite-amalgamation-3450000"
HIST_DIR = ROOT / "evidence" / "binaries"
OUT_JSON = ROOT / "evidence" / "beltistos_omega" / "G55_G56_FROZEN_BASELINE.json"

T_CRIT_95_DF4 = 2.776445105  # Two-tailed 95% Student's t critical value for n=5 (df=4)

BENCHMARKS = [
    ("matmul", "bench_matmul.c"),
    ("sieve", "bench_sieve.c"),
    ("crypto_hash", "bench_crypto_hash.c"),
    ("sort", "bench_sort.c"),
    ("struct_walk", "bench_struct_walk.c"),
    ("calls_fib", "bench_calls_fib.c"),
]


def elf_text_size(path: Path) -> int:
    r = subprocess.run(["readelf", "-S", "-W", str(path)], capture_output=True, text=True, check=True)
    total = 0
    found = False
    for line in r.stdout.splitlines():
        parts = line.split()
        for i, tok in enumerate(parts):
            if (tok == ".text" or tok.startswith(".text.")) and i + 4 < len(parts) and parts[i + 1] == "PROGBITS":
                total += int(parts[i + 4], 16)
                found = True
                break
    if not found:
        raise RuntimeError(f"Could not parse .text* size from {path}")
    return total


def stats_5_trials(samples_ms: list[float]) -> dict:
    n = len(samples_ms)
    mean_v = statistics.mean(samples_ms)
    med_v = statistics.median(samples_ms)
    sd_v = statistics.stdev(samples_ms) if n > 1 else 0.0
    ci95 = (T_CRIT_95_DF4 * sd_v / math.sqrt(n)) if n == 5 else 0.0
    return {
        "trials_ms": [round(x, 3) for x in samples_ms],
        "min_ms": round(min(samples_ms), 3),
        "median_ms": round(med_v, 3),
        "mean_ms": round(mean_v, 3),
        "max_ms": round(max(samples_ms), 3),
        "stdev_ms": round(sd_v, 3),
        "ci95_halfwidth_ms": round(ci95, 3),
    }


def measure_historical_seeds() -> dict:
    seeds = ["9020", "9181", "9226", "9234", "9290"]
    pairs = []
    tot_gcc = 0
    tot_zcc = 0
    for s in seeds:
        g_p = HIST_DIR / f"a_gcc_{s}"
        z_p = HIST_DIR / f"a_zcc_{s}"
        if not (g_p.is_file() and z_p.is_file()):
            raise RuntimeError(f"Missing historical seed binary pair for {s}")
        gsz = elf_text_size(g_p)
        zsz = elf_text_size(z_p)
        tot_gcc += gsz
        tot_zcc += zsz
        pairs.append({
            "seed": s,
            "gcc_text_bytes": gsz,
            "zcc_text_bytes": zsz,
            "ratio_zcc_over_gcc": round(zsz / gsz, 4),
        })
    return {
        "gate": "G56",
        "caveat": "Historical prebuilt binary pairs from evidence/binaries/; original compilation/optimization flags for a_gcc_* are unverified.",
        "pairs": pairs,
        "aggregate_gcc_text_bytes": tot_gcc,
        "aggregate_zcc_text_bytes": tot_zcc,
        "aggregate_ratio_zcc_over_gcc": round(tot_zcc / tot_gcc, 4),
    }


def time_exec(cmd: list[str], cwd: Path | None = None, input_text: str | None = None, trials: int = 5, exact_stdout: bool = True, required_substr: str | None = None) -> tuple[str, dict]:
    # 1 warmup + trials timed runs
    w = subprocess.run(cmd, cwd=str(cwd) if cwd else None, input=input_text, capture_output=True, text=True, timeout=60)
    if w.returncode != 0:
        raise RuntimeError(f"Command failed rc={w.returncode}: {cmd}\n{w.stderr}")
    ref_out = w.stdout.strip()
    if required_substr and required_substr not in ref_out:
        raise RuntimeError(f"Missing expected marker {required_substr!r} in {cmd}")
    samples = []
    for _ in range(trials):
        t0 = time.perf_counter()
        p = subprocess.run(cmd, cwd=str(cwd) if cwd else None, input=input_text, capture_output=True, text=True, timeout=60)
        dt_ms = (time.perf_counter() - t0) * 1000.0
        if p.returncode != 0:
            raise RuntimeError(f"Non-zero exit on {cmd}: rc={p.returncode}")
        if exact_stdout and p.stdout.strip() != ref_out:
            raise RuntimeError(f"Non-deterministic execution on {cmd}")
        if required_substr and required_substr not in p.stdout:
            raise RuntimeError(f"Missing expected marker {required_substr!r} in {cmd}")
        samples.append(dt_ms)
    return ref_out, stats_5_trials(samples)


def main() -> int:
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    zcc_base = ROOT / ".beltistos_baseline_bins" / "zcc"
    if not zcc_base.is_file():
        zcc_base = ROOT / "zcc"

    hist = measure_historical_seeds()
    configs = [
        ("zcc_baseline", str(zcc_base), "default"),
        ("gcc_O0", "gcc", "-O0"),
        ("gcc_O1", "gcc", "-O1"),
        ("gcc_O2", "gcc", "-O2"),
        ("gcc_O3", "gcc", "-O3"),
        ("gcc_Os", "gcc", "-Os"),
        ("clang_O0", "clang", "-O0"),
        ("clang_O1", "clang", "-O1"),
        ("clang_O2", "clang", "-O2"),
        ("clang_O3", "clang", "-O3"),
        ("clang_Os", "clang", "-Os"),
    ]

    bench_results = {}
    lua_results = {}
    sqlite_results = {}

    with tempfile.TemporaryDirectory(prefix="zcc_beltistos_g55_") as tmp_str:
        tmp = Path(tmp_str)

        # 1. Six C99 CPU-bound benchmarks
        for bname, fname in BENCHMARKS:
            cpath = BENCH_DIR / fname
            ref_checksum = None
            per_cfg = {}
            for cname, cc, optflag in configs:
                bdir = tmp / bname / cname
                bdir.mkdir(parents=True, exist_ok=True)
                obj_p = bdir / f"{bname}.o"
                bin_p = bdir / bname
                t0 = time.perf_counter()
                if cc == str(zcc_base):
                    rc_c = subprocess.run([cc, "-c", str(cpath), "-o", str(obj_p)], capture_output=True, text=True, timeout=60)
                    compile_s = time.perf_counter() - t0
                    if rc_c.returncode != 0:
                        raise RuntimeError(f"Compile failed {bname}/{cname}: {rc_c.stdout}\n{rc_c.stderr}")
                    rc_l = subprocess.run(["gcc", "-no-pie", str(obj_p), "-o", str(bin_p), "-lm"], capture_output=True, text=True, timeout=60)
                    if rc_l.returncode != 0:
                        raise RuntimeError(f"Link failed {bname}/{cname}: {rc_l.stderr}")
                else:
                    rc_c = subprocess.run([cc, optflag, "-fno-asynchronous-unwind-tables", "-c", str(cpath), "-o", str(obj_p)], capture_output=True, text=True, timeout=60)
                    compile_s = time.perf_counter() - t0
                    if rc_c.returncode != 0:
                        raise RuntimeError(f"Compile failed {bname}/{cname}: {rc_c.stderr}")
                    rc_l = subprocess.run([cc, str(obj_p), "-o", str(bin_p), "-lm"], capture_output=True, text=True, timeout=60)
                    if rc_l.returncode != 0:
                        raise RuntimeError(f"Link failed {bname}/{cname}: {rc_l.stderr}")

                obj_text_b = elf_text_size(obj_p)
                out_str, tstats = time_exec([str(bin_p)], trials=5)
                if ref_checksum is None:
                    ref_checksum = out_str
                elif out_str != ref_checksum:
                    raise RuntimeError(f"Checksum mismatch for {bname}/{cname}: got {out_str} != {ref_checksum}")

                per_cfg[cname] = {
                    "compile_s": round(compile_s, 4),
                    "obj_text_bytes": obj_text_b,
                    "checksum": out_str,
                    "runtime": tstats,
                }
            bench_results[bname] = per_cfg
            print(f"[G55 bench] {bname:12s} zcc_text={per_cfg['zcc_baseline']['obj_text_bytes']:6d}B "
                  f"zcc_med={per_cfg['zcc_baseline']['runtime']['median_ms']:7.2f}ms "
                  f"gccO0={per_cfg['gcc_O0']['runtime']['median_ms']:7.2f}ms "
                  f"gccO2={per_cfg['gcc_O2']['runtime']['median_ms']:7.2f}ms", flush=True)

        # 2. Unmodified Lua 5.4.6 compile time, object .text aggregate, and all.lua runtime across zcc / gcc O0,O2,Os / clang O0,O2,Os
        lua_c_files = sorted(p for p in UP_LUA.glob("*.c") if p.name != "luac.c")
        for cname, cc, optflag in [c for c in configs if c[0] in {"zcc_baseline", "gcc_O0", "gcc_O2", "gcc_Os", "clang_O0", "clang_O2", "clang_Os"}]:
            ldir = tmp / "lua" / cname
            ldir.mkdir(parents=True, exist_ok=True)
            objs = []
            tot_text = 0
            t0 = time.perf_counter()
            for cf in lua_c_files:
                ob = ldir / f"{cf.stem}.o"
                if cc == str(zcc_base):
                    r = subprocess.run([cc, "-DLUA_USE_POSIX", f"-I{UP_LUA}", "-c", str(cf), "-o", str(ob)], capture_output=True, text=True, timeout=60)
                else:
                    r = subprocess.run([cc, optflag, "-fno-asynchronous-unwind-tables", "-DLUA_USE_POSIX", f"-I{UP_LUA}", "-c", str(cf), "-o", str(ob)], capture_output=True, text=True, timeout=60)
                if r.returncode != 0:
                    raise RuntimeError(f"Lua compile failed {cname}/{cf.name}")
                tot_text += elf_text_size(ob)
                objs.append(str(ob))
            compile_s = time.perf_counter() - t0
            lbin = ldir / "lua"
            link_cmd = ["gcc", "-no-pie", *objs, "-o", str(lbin), "-lm", "-ldl"] if cc == str(zcc_base) else [cc, *objs, "-o", str(lbin), "-lm", "-ldl"]
            subprocess.run(link_cmd, check=True, capture_output=True)
            out_lua, lstats = time_exec([str(lbin), "-e", "_U=true", "all.lua"], cwd=LUA_TESTS, trials=5, exact_stdout=False, required_substr="final OK !!!")
            lua_results[cname] = {
                "compile_s": round(compile_s, 4),
                "total_obj_text_bytes": tot_text,
                "all_lua_passed": ("final OK !!!" in out_lua),
                "runtime": lstats,
            }
            print(f"[G55 Lua  ] {cname:12s} compile={compile_s:6.3f}s text={tot_text:7d}B med={lstats['median_ms']:7.2f}ms", flush=True)

        # 3. Unmodified SQLite 3.45.0 compile time, sqlite3.o .text, and in-memory CPU query workload
        sql_workload = (
            "CREATE TABLE t(id INTEGER PRIMARY KEY, v INT);\n"
            "WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM r WHERE n<150000) "
            "INSERT INTO t SELECT n, (n * 2654435761) & 65535 FROM r;\n"
            "SELECT COUNT(*), SUM(v), AVG(v) FROM t WHERE (v & 7) = 3;\n"
        )
        sq_ref = None
        for cname, cc, optflag in [c for c in configs if c[0] in {"zcc_baseline", "gcc_O0", "gcc_O2", "gcc_Os", "clang_O0", "clang_O2", "clang_Os"}]:
            sdir = tmp / "sqlite" / cname
            sdir.mkdir(parents=True, exist_ok=True)
            sq_o = sdir / "sqlite3.o"
            sh_o = sdir / "shell.o"
            t0 = time.perf_counter()
            if cc == str(zcc_base):
                r1 = subprocess.run([cc, "-DSQLITE_THREADSAFE=1", f"-I{UP_SQLITE}", "-c", str(UP_SQLITE / "sqlite3.c"), "-o", str(sq_o)], capture_output=True, text=True, timeout=120)
                r2 = subprocess.run([cc, "-DSQLITE_THREADSAFE=1", f"-I{UP_SQLITE}", "-c", str(UP_SQLITE / "shell.c"), "-o", str(sh_o)], capture_output=True, text=True, timeout=120)
            else:
                r1 = subprocess.run([cc, optflag, "-fno-asynchronous-unwind-tables", "-DSQLITE_THREADSAFE=1", f"-I{UP_SQLITE}", "-c", str(UP_SQLITE / "sqlite3.c"), "-o", str(sq_o)], capture_output=True, text=True, timeout=120)
                r2 = subprocess.run([cc, optflag, "-fno-asynchronous-unwind-tables", "-DSQLITE_THREADSAFE=1", f"-I{UP_SQLITE}", "-c", str(UP_SQLITE / "shell.c"), "-o", str(sh_o)], capture_output=True, text=True, timeout=120)
            compile_s = time.perf_counter() - t0
            if r1.returncode != 0 or r2.returncode != 0:
                raise RuntimeError(f"SQLite compile failed {cname}")
            sbin = sdir / "sqlite3"
            link_cmd = ["gcc", "-no-pie", str(sq_o), str(sh_o), "-o", str(sbin), "-lpthread", "-ldl", "-lm"] if cc == str(zcc_base) else [cc, str(sq_o), str(sh_o), "-o", str(sbin), "-lpthread", "-ldl", "-lm"]
            subprocess.run(link_cmd, check=True, capture_output=True)
            sq_text = elf_text_size(sq_o)
            out_sq, sqstats = time_exec([str(sbin), ":memory:"], input_text=sql_workload, trials=5)
            if sq_ref is None:
                sq_ref = out_sq
            elif out_sq != sq_ref:
                raise RuntimeError(f"SQLite output mismatch {cname}: {out_sq} != {sq_ref}")
            sqlite_results[cname] = {
                "compile_s": round(compile_s, 4),
                "sqlite3_obj_text_bytes": sq_text,
                "stdout": out_sq,
                "runtime": sqstats,
            }
            print(f"[G55 SQLit] {cname:12s} compile={compile_s:6.3f}s text={sq_text:7d}B med={sqstats['median_ms']:7.2f}ms", flush=True)

    # Compute exact baseline summary ratios vs GCC -O0 and GCC -O2
    sum_text_zcc = sum(bench_results[b]["zcc_baseline"]["obj_text_bytes"] for b, _ in BENCHMARKS)
    sum_text_gcc0 = sum(bench_results[b]["gcc_O0"]["obj_text_bytes"] for b, _ in BENCHMARKS)
    sum_text_gcc2 = sum(bench_results[b]["gcc_O2"]["obj_text_bytes"] for b, _ in BENCHMARKS)
    sum_ms_zcc = sum(bench_results[b]["zcc_baseline"]["runtime"]["median_ms"] for b, _ in BENCHMARKS)
    sum_ms_gcc0 = sum(bench_results[b]["gcc_O0"]["runtime"]["median_ms"] for b, _ in BENCHMARKS)
    sum_ms_gcc2 = sum(bench_results[b]["gcc_O2"]["runtime"]["median_ms"] for b, _ in BENCHMARKS)

    report = {
        "schema": "zkaedi.beltistos.frozen_baseline.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "base_commit": "13b337b9db3ff32f9d72cec7baa41004be685773",
        "historical_5_seed_baseline_g56": hist,
        "cpu_benchmarks": bench_results,
        "lua_5_4_6": lua_results,
        "sqlite_3_45_0": sqlite_results,
        "aggregate_cpu_summary": {
            "zcc_text_bytes": sum_text_zcc,
            "gcc_O0_text_bytes": sum_text_gcc0,
            "gcc_O2_text_bytes": sum_text_gcc2,
            "ratio_zcc_text_vs_gcc_O0": round(sum_text_zcc / sum_text_gcc0, 4),
            "ratio_zcc_text_vs_gcc_O2": round(sum_text_zcc / sum_text_gcc2, 4),
            "zcc_sum_median_ms": round(sum_ms_zcc, 3),
            "gcc_O0_sum_median_ms": round(sum_ms_gcc0, 3),
            "gcc_O2_sum_median_ms": round(sum_ms_gcc2, 3),
            "ratio_zcc_runtime_vs_gcc_O0": round(sum_ms_zcc / sum_ms_gcc0, 4),
            "ratio_zcc_runtime_vs_gcc_O2": round(sum_ms_zcc / sum_ms_gcc2, 4),
        },
        "verdict": "PASS",
    }
    OUT_JSON.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"G55_G56_BASELINE_SAVED text_ratio_O0={report['aggregate_cpu_summary']['ratio_zcc_text_vs_gcc_O0']} runtime_ratio_O0={report['aggregate_cpu_summary']['ratio_zcc_runtime_vs_gcc_O0']}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
