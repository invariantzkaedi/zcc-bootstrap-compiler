#!/usr/bin/env python3
"""
ZKAEDI HYPERTACHYS OMEGA — Controlled Interleaved & Randomized Benchmark Runner.
Measures compile time, .text bytes, peak RSS (KiB), correctness consensus,
and 30-trial interleaved randomized execution (with 3 warmups) across
-O0/-O1/-O2/-Os for ZCC, GCC, and Clang (plus optional --baseline-zcc).
Computes median, P95, MAD, mean, stdev, 95% Student's-t CI, and linear drift slope.
Captures CPU telemetry (model, MHz before/after, loadavg, thermal availability).
Zero Python assert statements; explicit timeouts; 30s progress heartbeats.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import math
import os
import platform
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

T_CRIT_95_MAP = {
    5: 2.776445105,
    10: 2.262157163,
    20: 2.093024054,
    29: 2.045229642,  # df = 29 (n = 30)
}

BENCHMARKS = [
    ("matmul", "bench_matmul.c"),
    ("sieve", "bench_sieve.c"),
    ("crypto_hash", "bench_crypto_hash.c"),
    ("sort", "bench_sort.c"),
    ("struct_walk", "bench_struct_walk.c"),
    ("calls_fib", "bench_calls_fib.c"),
]

ZLIB_LIB_SRCS = [
    "adler32.c", "compress.c", "crc32.c", "deflate.c", "gzclose.c",
    "gzlib.c", "gzread.c", "gzwrite.c", "inflate.c", "infback.c",
    "inftrees.c", "inffast.c", "trees.c", "uncompr.c", "zutil.c",
]

QJS_LIB_SRCS = [
    "quickjs.c", "libregexp.c", "libunicode.c", "cutils.c", "quickjs-libc.c", "libbf.c"
]

ZLIB_BENCH_C = r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "zlib.h"

int main(void) {
    const size_t N = 512 * 1024;
    unsigned char *src = (unsigned char *)malloc(N);
    uLongf cbound = compressBound((uLong)N);
    unsigned char *cmp_buf = (unsigned char *)malloc(cbound);
    unsigned char *unc_buf = (unsigned char *)malloc(N);
    if (!src || !cmp_buf || !unc_buf) return 2;
    size_t i;
    for (i = 0; i < N; i++) {
        src[i] = (unsigned char)(((i & 127) < 96) ? ('A' + ((i * 5 + (i >> 7)) % 52)) : ((i * 2654435761U) >> 24));
    }
    uLong crc = crc32(0L, src, (uInt)N);
    uLong adl = adler32(0L, src, (uInt)N);
    uLongf clen = cbound;
    if (compress2(cmp_buf, &clen, src, (uLong)N, 6) != Z_OK) return 3;
    uLongf ulen = (uLongf)N;
    if (uncompress(unc_buf, &ulen, cmp_buf, clen) != Z_OK || ulen != (uLongf)N) return 4;
    if (memcmp(src, unc_buf, N) != 0) return 5;
    printf("ZLIB_OK=%08lx:%08lx:%lu\n", crc, adl, (unsigned long)clen);
    free(src); free(cmp_buf); free(unc_buf);
    return 0;
}
'''

CJSON_BENCH_C = r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "cJSON.h"

int main(void) {
    static const char *payload =
        "{\"engine\":\"ZKAEDI_HYPERTACHYS\",\"ver\":99,\"pi\":3.14159265,"
        "\"flags\":[true,false,null,1,2,3],\"gates\":[{\"id\":\"H01\"},{\"id\":\"H12\"}]}";
    uint64_t acc = 0;
    int i;
    for (i = 0; i < 2000; i++) {
        cJSON *root = cJSON_Parse(payload);
        if (!root) return 2;
        cJSON *v = cJSON_GetObjectItemCaseSensitive(root, "ver");
        acc = (acc * 131ULL) ^ (uint64_t)(v ? v->valueint : 0) ^ (uint64_t)i;
        char *s = cJSON_PrintUnformatted(root);
        if (!s) return 3;
        acc ^= (unsigned char)s[0];
        cJSON_free(s);
        cJSON_Delete(root);
    }
    printf("CJSON_BENCH=%016llx\n", (unsigned long long)acc);
    return 0;
}
'''

LUA_BENCH_SCRIPT = r'''
local function fib_iter(n)
  local a, b = 0, 1
  for i = 1, n do
    a, b = b, (a + b) % 1000000007
  end
  return a
end
local acc = 0
for k = 1, 80000 do
  local r = (k * 2654435761) & 0x7fffffff
  acc = (acc ~ r ~ fib_iter((k % 25) + 5)) & 0xffffffff
end
print(string.format("LUA_BENCH=%08x", acc))
'''

QJS_BENCH_SCRIPT = r'''
function step_vm(n) {
  var a = 0, b = 1;
  for (var i = 0; i < n; i++) {
    var t = (a + b) & 0x3fffffff;
    a = b;
    b = t;
  }
  return a;
}
var acc = 0;
for (var k = 0; k < 250; k++) {
  var s = step_vm(20);
  for (var i = 1; i <= 3000; i++) {
    s = (s + (i * 2654435761)) & 0x7fffffff;
  }
  acc = (acc ^ s) >>> 0;
}
print("QJS_BENCH=" + acc);
'''

SQL_BENCH_SCRIPT = (
    "CREATE TABLE t(id INTEGER PRIMARY KEY, k INT, v INT);\n"
    "WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM r WHERE n<100000) "
    "INSERT INTO t SELECT n, (n * 1103515245) & 1023, (n * 2654435761) & 65535 FROM r;\n"
    "CREATE INDEX idx_k ON t(k);\n"
    "SELECT COUNT(*), SUM(v), AVG(v) FROM t WHERE (v & 7) = 3 OR k BETWEEN 10 AND 25;\n"
)


def t_crit_95(n: int) -> float:
    df = n - 1
    if df in T_CRIT_95_MAP:
        return T_CRIT_95_MAP[df]
    return 1.96 + 2.4 / max(df, 1)


def percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    idx = (p / 100.0) * (len(sorted_vals) - 1)
    lo = int(math.floor(idx))
    hi = int(math.ceil(idx))
    if lo == hi:
        return sorted_vals[lo]
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (idx - lo)


def linear_slope(vals: list[float]) -> float:
    n = len(vals)
    if n < 2:
        return 0.0
    mx = (n - 1) / 2.0
    my = statistics.mean(vals)
    num = sum((i - mx) * (v - my) for i, v in enumerate(vals))
    den = sum((i - mx) ** 2 for i in range(n))
    return (num / den) if den > 0 else 0.0


def compute_stats(samples_ms: list[float]) -> dict:
    n = len(samples_ms)
    s_sorted = sorted(samples_ms)
    med = statistics.median(samples_ms)
    mad = statistics.median([abs(x - med) for x in samples_ms])
    mean_v = statistics.mean(samples_ms)
    sd = statistics.stdev(samples_ms) if n > 1 else 0.0
    ci95 = (t_crit_95(n) * sd / math.sqrt(n)) if n > 1 else 0.0
    return {
        "n": n,
        "min_ms": round(s_sorted[0], 3),
        "median_ms": round(med, 3),
        "p95_ms": round(percentile(s_sorted, 95.0), 3),
        "mad_ms": round(mad, 3),
        "mean_ms": round(mean_v, 3),
        "max_ms": round(s_sorted[-1], 3),
        "stdev_ms": round(sd, 3),
        "ci95_halfwidth_ms": round(ci95, 3),
        "drift_slope_ms_per_trial": round(linear_slope(samples_ms), 4),
    }


def read_cpu_telemetry() -> dict:
    model = ""
    mhzs = []
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        for ln in cpuinfo.read_text(errors="replace").splitlines():
            if ln.startswith("model name") and not model:
                model = ln.split(":", 1)[1].strip()
            elif ln.startswith("cpu MHz"):
                try:
                    mhzs.append(float(ln.split(":", 1)[1].strip()))
                except ValueError:
                    pass
    loadavg = Path("/proc/loadavg").read_text().strip() if Path("/proc/loadavg").is_file() else ""
    thermal = []
    troot = Path("/sys/class/thermal")
    if troot.exists():
        for tz in sorted(troot.glob("thermal_zone*/temp")):
            try:
                thermal.append(f"{tz.parent.name}:{int(tz.read_text().strip())/1000.0:.1f}C")
            except Exception:
                pass
    return {
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "machine": platform.machine(),
        "kernel": platform.release(),
        "cpu_model": model,
        "logical_cpus": os.cpu_count(),
        "cpu_mhz_mean": round(statistics.mean(mhzs), 1) if mhzs else None,
        "loadavg": loadavg,
        "thermal_sensors": thermal if thermal else "unavailable_in_wsl2",
    }


def elf_text_size(path: Path) -> int:
    r = subprocess.run(["readelf", "-S", "-W", str(path)], capture_output=True, text=True, check=True, timeout=15)
    total = 0
    found = False
    for line in r.stdout.splitlines():
        parts = line.split()
        for i, tok in enumerate(parts):
            if (tok == ".text" or tok.startswith(".text.")) and i + 4 < len(parts) and parts[i + 1] == "PROGBITS":
                total += int(parts[i + 4], 16)
                found = True
                break
    return total if found else 0


def measure_one_exec_with_rss(cmd: list[str], cwd: Path | None, stdin_text: str | None, timeout_s: int = 60) -> tuple[str, float, int]:
    # Try /usr/bin/time -f "%M" if available; fallback to resource.getrusage (approximate)
    time_bin = "/usr/bin/time" if Path("/usr/bin/time").is_file() else None
    t0 = time.perf_counter()
    if time_bin:
        with tempfile.NamedTemporaryFile("r+", delete=True, prefix="rss_") as rf:
            full_cmd = [time_bin, "-o", rf.name, "-f", "%M"] + cmd
            p = subprocess.run(full_cmd, cwd=str(cwd) if cwd else None, input=stdin_text, capture_output=True, text=True, timeout=timeout_s)
            dt_ms = (time.perf_counter() - t0) * 1000.0
            if p.returncode != 0:
                raise RuntimeError(f"Execution failed rc={p.returncode}: {cmd}\n{p.stderr}")
            try:
                rss = int(Path(rf.name).read_text().strip().splitlines()[-1])
            except Exception:
                rss = 0
            return p.stdout.strip(), dt_ms, rss
    p = subprocess.run(cmd, cwd=str(cwd) if cwd else None, input=stdin_text, capture_output=True, text=True, timeout=timeout_s)
    dt_ms = (time.perf_counter() - t0) * 1000.0
    if p.returncode != 0:
        raise RuntimeError(f"Execution failed rc={p.returncode}: {cmd}\n{p.stderr}")
    return p.stdout.strip(), dt_ms, 0


def run_interleaved(
    suite_name: str,
    targets: list[tuple[str, list[str], Path | None, str | None]],
    warmups: int,
    trials: int,
    seed: int,
) -> dict:
    # Verify checksum consensus & measure peak RSS on warmup 0
    ref_out = None
    rss_map: dict[str, int] = {}
    samples: dict[str, list[float]] = {name: [] for name, _, _, _ in targets}
    rng = random.Random(seed)

    for cname, cmd, cwd, sin in targets:
        out, _, rss = measure_one_exec_with_rss(cmd, cwd, sin)
        if ref_out is None:
            ref_out = out
        elif out != ref_out:
            raise RuntimeError(f"Consensus mismatch in {suite_name}/{cname}: {out!r} != {ref_out!r}")
        rss_map[cname] = rss

    for _ in range(max(0, warmups - 1)):
        for cname, cmd, cwd, sin in targets:
            t0 = time.perf_counter()
            p = subprocess.run(cmd, cwd=str(cwd) if cwd else None, input=sin, capture_output=True, text=True, timeout=60)
            if p.returncode != 0 or p.stdout.strip() != ref_out:
                raise RuntimeError(f"Warmup failure {suite_name}/{cname}")

    last_beat = time.monotonic()
    for t in range(trials):
        order = list(targets)
        rng.shuffle(order)
        for cname, cmd, cwd, sin in order:
            t0 = time.perf_counter()
            p = subprocess.run(cmd, cwd=str(cwd) if cwd else None, input=sin, capture_output=True, text=True, timeout=60)
            dt_ms = (time.perf_counter() - t0) * 1000.0
            if p.returncode != 0:
                raise RuntimeError(f"Trial {t} failed {suite_name}/{cname}: rc={p.returncode}")
            if p.stdout.strip() != ref_out:
                raise RuntimeError(f"Trial {t} mismatch {suite_name}/{cname}")
            samples[cname].append(dt_ms)
        now = time.monotonic()
        if now - last_beat >= 30.0 or t == trials - 1:
            print(f"  [{suite_name}] trial {t+1}/{trials} complete", flush=True)
            last_beat = now

    return {
        "checksum": ref_out,
        "rss_kib": rss_map,
        "stats": {cname: compute_stats(samples[cname]) for cname, _, _, _ in targets},
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, required=True, help="Target repo root with zcc + third_party")
    ap.add_argument("--baseline-zcc", type=Path, default=None, help="Optional frozen baseline zcc to co-benchmark")
    ap.add_argument("--trials", type=int, default=30)
    ap.add_argument("--warmups", type=int, default=3)
    ap.add_argument("--seed", type=int, default=20261215)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    root = args.root.resolve()
    zcc_cur = root / "zcc"
    if not zcc_cur.is_file():
        raise RuntimeError(f"Missing {zcc_cur}")

    configs: list[tuple[str, str, str]] = []
    for opt in ("-O0", "-O1", "-O2", "-Os"):
        tag = opt.lstrip("-")
        configs.append((f"zcc_{tag}", str(zcc_cur), opt))
        if args.baseline_zcc is not None:
            configs.append((f"base_{tag}", str(args.baseline_zcc.resolve()), opt))
        configs.append((f"gcc_{tag}", "gcc", opt))
        configs.append((f"clang_{tag}", "clang", opt))

    bench_dir = root / "tests" / "benchmarks"
    up_lua = root / "third_party" / "upstream_deps" / "lua-5.4.6" / "src"
    up_sql = root / "third_party" / "upstream_deps" / "sqlite-amalgamation-3450000"
    up_qjs = root / "third_party" / "upstream_deps" / "quickjs-2024-01-13"
    up_zlib = root / "third_party" / "upstream_deps" / "zlib-1.3.1"
    up_cjson = root / "third_party" / "upstream_deps" / "cJSON-1.7.18"

    tel_before = read_cpu_telemetry()
    print(f"[bench] Starting interleaved suite trials={args.trials} warmups={args.warmups} configs={len(configs)} root={root}", flush=True)

    cpu_suite = {}
    workloads = {}

    with tempfile.TemporaryDirectory(prefix="hyper_bench_") as td:
        tmp = Path(td)

        # 1. Six CPU Benchmarks
        print("[bench] Building & running 6 CPU benchmarks...", flush=True)
        for bi, (bname, bfile) in enumerate(BENCHMARKS):
            src = bench_dir / bfile
            meta = {}
            targets = []
            for cname, cc, opt in configs:
                is_z = (cname.startswith("zcc_") or cname.startswith("base_"))
                cdir = tmp / "cpu" / bname / cname
                cdir.mkdir(parents=True, exist_ok=True)
                obj = cdir / "b.o"
                exe = cdir / "b.out"
                t0 = time.perf_counter()
                if is_z:
                    subprocess.run([cc, opt, "-c", str(src), "-o", str(obj)], check=True, capture_output=True, timeout=60)
                    subprocess.run(["gcc", "-no-pie", str(obj), "-lm", "-o", str(exe)], check=True, capture_output=True, timeout=60)
                else:
                    subprocess.run([cc, opt, "-fno-asynchronous-unwind-tables", "-c", str(src), "-o", str(obj)], check=True, capture_output=True, timeout=60)
                    subprocess.run([cc, str(obj), "-lm", "-o", str(exe)], check=True, capture_output=True, timeout=60)
                comp_s = time.perf_counter() - t0
                meta[cname] = {"compile_s": round(comp_s, 4), "obj_text_bytes": elf_text_size(obj)}
                targets.append((cname, [str(exe)], cdir, None))
            res = run_interleaved(f"cpu:{bname}", targets, args.warmups, args.trials, args.seed + bi * 1009)
            for cname in meta:
                meta[cname]["peak_rss_kib"] = res["rss_kib"][cname]
                meta[cname]["runtime"] = res["stats"][cname]
            cpu_suite[bname] = {"checksum": res["checksum"], "configs": meta}
            print(f"[cpu:{bname}] zcc_O2={meta['zcc_O2']['runtime']['median_ms']:.2f}ms gcc_O0={meta['gcc_O0']['runtime']['median_ms']:.2f}ms gcc_O2={meta['gcc_O2']['runtime']['median_ms']:.2f}ms", flush=True)

        # 2. SQLite 3.45.0
        print("[bench] Building & running SQLite 3.45.0...", flush=True)
        sql_meta = {}
        sql_targets = []
        for cname, cc, opt in configs:
            is_z = (cname.startswith("zcc_") or cname.startswith("base_"))
            sdir = tmp / "sqlite" / cname
            sdir.mkdir(parents=True, exist_ok=True)
            sq_o = sdir / "sqlite3.o"
            sh_o = sdir / "shell.o"
            sbin = sdir / "sqlite3"
            defs = ["-DSQLITE_THREADSAFE=1", f"-I{up_sql}"] + ([] if is_z else ["-fno-asynchronous-unwind-tables"])
            t0 = time.perf_counter()
            subprocess.run([cc, opt, *defs, "-c", str(up_sql / "sqlite3.c"), "-o", str(sq_o)], cwd=str(sdir), check=True, capture_output=True, timeout=120)
            subprocess.run([cc, opt, *defs, "-c", str(up_sql / "shell.c"), "-o", str(sh_o)], cwd=str(sdir), check=True, capture_output=True, timeout=120)
            comp_s = time.perf_counter() - t0
            lnk = ["gcc", "-no-pie", str(sq_o), str(sh_o), "-o", str(sbin), "-lpthread", "-ldl", "-lm"] if is_z else [cc, str(sq_o), str(sh_o), "-o", str(sbin), "-lpthread", "-ldl", "-lm"]
            subprocess.run(lnk, cwd=str(sdir), check=True, capture_output=True, timeout=60)
            sql_meta[cname] = {"compile_s": round(comp_s, 4), "obj_text_bytes": elf_text_size(sq_o) + elf_text_size(sh_o)}
            sql_targets.append((cname, [str(sbin), ":memory:"], sdir, SQL_BENCH_SCRIPT))
        sql_res = run_interleaved("sqlite", sql_targets, args.warmups, args.trials, args.seed + 7001)
        for cname in sql_meta:
            sql_meta[cname]["peak_rss_kib"] = sql_res["rss_kib"][cname]
            sql_meta[cname]["runtime"] = sql_res["stats"][cname]
        workloads["sqlite_3_45_0"] = {"checksum": sql_res["checksum"], "configs": sql_meta}
        print(f"[sqlite] zcc_O2={sql_meta['zcc_O2']['runtime']['median_ms']:.2f}ms gcc_O0={sql_meta['gcc_O0']['runtime']['median_ms']:.2f}ms gcc_O2={sql_meta['gcc_O2']['runtime']['median_ms']:.2f}ms", flush=True)

        # 3. Lua 5.4.6
        print("[bench] Building & running Lua 5.4.6...", flush=True)
        lua_srcs = sorted(p for p in up_lua.glob("*.c") if p.name != "luac.c")
        lua_script_p = tmp / "lua_bench.lua"
        lua_script_p.write_text(LUA_BENCH_SCRIPT, encoding="utf-8")
        lua_meta = {}
        lua_targets = []
        for cname, cc, opt in configs:
            is_z = (cname.startswith("zcc_") or cname.startswith("base_"))
            ldir = tmp / "lua" / cname
            ldir.mkdir(parents=True, exist_ok=True)
            objs = []
            tot_text = 0
            t0 = time.perf_counter()
            for cf in lua_srcs:
                ob = ldir / f"{cf.stem}.o"
                x = [] if is_z else ["-fno-asynchronous-unwind-tables"]
                subprocess.run([cc, opt, *x, "-DLUA_USE_POSIX", f"-I{up_lua}", "-c", str(cf), "-o", str(ob)], cwd=str(ldir), check=True, capture_output=True, timeout=60)
                tot_text += elf_text_size(ob)
                objs.append(str(ob))
            comp_s = time.perf_counter() - t0
            lbin = ldir / "lua"
            lnk = ["gcc", "-no-pie", *objs, "-o", str(lbin), "-lm", "-ldl"] if is_z else [cc, *objs, "-o", str(lbin), "-lm", "-ldl"]
            subprocess.run(lnk, cwd=str(ldir), check=True, capture_output=True, timeout=60)
            lua_meta[cname] = {"compile_s": round(comp_s, 4), "obj_text_bytes": tot_text}
            lua_targets.append((cname, [str(lbin), str(lua_script_p)], ldir, None))
        lua_res = run_interleaved("lua", lua_targets, args.warmups, args.trials, args.seed + 8001)
        for cname in lua_meta:
            lua_meta[cname]["peak_rss_kib"] = lua_res["rss_kib"][cname]
            lua_meta[cname]["runtime"] = lua_res["stats"][cname]
        workloads["lua_5_4_6"] = {"checksum": lua_res["checksum"], "configs": lua_meta}
        print(f"[lua] zcc_O2={lua_meta['zcc_O2']['runtime']['median_ms']:.2f}ms gcc_O0={lua_meta['gcc_O0']['runtime']['median_ms']:.2f}ms gcc_O2={lua_meta['gcc_O2']['runtime']['median_ms']:.2f}ms", flush=True)

        # 4. QuickJS 2024-01-13
        print("[bench] Building & running QuickJS 2024-01-13...", flush=True)
        qjs_defs = ["-D_GNU_SOURCE", '-DCONFIG_VERSION="2024-01-13"', "-DCONFIG_BIGNUM", '-DCONFIG_PREFIX="/usr/local"']
        qjs_script_p = tmp / "qjs_bench.js"
        qjs_script_p.write_text(QJS_BENCH_SCRIPT, encoding="utf-8")
        qjs_meta = {}
        qjs_targets = []
        for cname, cc, opt in configs:
            is_z = (cname.startswith("zcc_") or cname.startswith("base_"))
            qdir = tmp / "qjs" / cname
            qobj = qdir / "obj"
            qsrc = qdir / "src"
            shutil.copytree(up_qjs, qsrc)
            qobj.mkdir(parents=True, exist_ok=True)
            x = [] if is_z else ["-fno-asynchronous-unwind-tables"]
            lnk = ["gcc", "-no-pie", "-rdynamic"] if is_z else [cc, "-rdynamic"]
            cc_tag = "gcc" if is_z else cc
            t0 = time.perf_counter()

            def _cq(cp: Path, extra=None):
                ob = qobj / f"{cp.stem}.o"
                subprocess.run([cc, opt, *x, *qjs_defs, *(extra or []), f"-I{qsrc}", "-c", str(cp), "-o", str(ob)], cwd=str(qobj), check=True, capture_output=True, timeout=120)
                return ob

            with ThreadPoolExecutor(max_workers=4) as pool:
                lib_objs = list(pool.map(lambda fn: _cq(qsrc / fn), QJS_LIB_SRCS))
            qjsc_o = _cq(qsrc / "qjsc.c", [f'-DCONFIG_CC="{cc_tag}"'])
            qjsc_bin = qobj / "qjsc"
            subprocess.run([*lnk, str(qjsc_o), *(str(o) for o in lib_objs), "-o", str(qjsc_bin), "-lm", "-ldl", "-lpthread"], cwd=str(qobj), check=True, capture_output=True, timeout=60)
            subprocess.run([str(qjsc_bin), "-c", "-o", str(qobj / "repl.c"), "-m", str(qsrc / "repl.js")], cwd=str(qsrc), check=True, capture_output=True, timeout=60)
            subprocess.run([str(qjsc_bin), "-fbignum", "-c", "-o", str(qobj / "qjscalc.c"), str(qsrc / "qjscalc.js")], cwd=str(qsrc), check=True, capture_output=True, timeout=60)
            app_objs = [_cq(qsrc / "qjs.c"), _cq(qobj / "repl.c"), _cq(qobj / "qjscalc.c")]
            qbin = qobj / "qjs"
            subprocess.run([*lnk, *(str(o) for o in app_objs), *(str(o) for o in lib_objs), "-o", str(qbin), "-lm", "-ldl", "-lpthread"], cwd=str(qobj), check=True, capture_output=True, timeout=60)
            comp_s = time.perf_counter() - t0
            tot_text = sum(elf_text_size(o) for o in (lib_objs + app_objs))
            qjs_meta[cname] = {"compile_s": round(comp_s, 4), "obj_text_bytes": tot_text}
            qjs_targets.append((cname, [str(qbin), str(qjs_script_p)], qobj, None))
        qjs_res = run_interleaved("quickjs", qjs_targets, args.warmups, args.trials, args.seed + 9001)
        for cname in qjs_meta:
            qjs_meta[cname]["peak_rss_kib"] = qjs_res["rss_kib"][cname]
            qjs_meta[cname]["runtime"] = qjs_res["stats"][cname]
        workloads["quickjs_2024_01_13"] = {"checksum": qjs_res["checksum"], "configs": qjs_meta}
        print(f"[quickjs] zcc_O2={qjs_meta['zcc_O2']['runtime']['median_ms']:.2f}ms gcc_O0={qjs_meta['gcc_O0']['runtime']['median_ms']:.2f}ms gcc_O2={qjs_meta['gcc_O2']['runtime']['median_ms']:.2f}ms", flush=True)

        # 5. zlib 1.3.1
        print("[bench] Building & running zlib 1.3.1...", flush=True)
        z_src_c = tmp / "zlib_bench.c"
        z_src_c.write_text(ZLIB_BENCH_C, encoding="utf-8")
        zlib_meta = {}
        zlib_targets = []
        for cname, cc, opt in configs:
            is_z = (cname.startswith("zcc_") or cname.startswith("base_"))
            zdir = tmp / "zlib" / cname
            zdir.mkdir(parents=True, exist_ok=True)
            x = [] if is_z else ["-fno-asynchronous-unwind-tables"]
            objs = []
            tot_text = 0
            t0 = time.perf_counter()
            for src_n in ZLIB_LIB_SRCS:
                ob = zdir / f"{src_n[:-2]}.o"
                subprocess.run([cc, opt, *x, "-DHAVE_UNISTD_H", f"-I{up_zlib}", "-c", str(up_zlib / src_n), "-o", str(ob)], check=True, capture_output=True, timeout=60)
                tot_text += elf_text_size(ob)
                objs.append(str(ob))
            drv_o = zdir / "drv.o"
            subprocess.run([cc, opt, *x, "-DHAVE_UNISTD_H", f"-I{up_zlib}", "-c", str(z_src_c), "-o", str(drv_o)], check=True, capture_output=True, timeout=60)
            tot_text += elf_text_size(drv_o)
            comp_s = time.perf_counter() - t0
            zbin = zdir / "zbench"
            lnk = ["gcc", "-no-pie", str(drv_o), *objs, "-o", str(zbin)] if is_z else [cc, str(drv_o), *objs, "-o", str(zbin)]
            subprocess.run(lnk, check=True, capture_output=True, timeout=60)
            zlib_meta[cname] = {"compile_s": round(comp_s, 4), "obj_text_bytes": tot_text}
            zlib_targets.append((cname, [str(zbin)], zdir, None))
        zlib_res = run_interleaved("zlib", zlib_targets, args.warmups, args.trials, args.seed + 10001)
        for cname in zlib_meta:
            zlib_meta[cname]["peak_rss_kib"] = zlib_res["rss_kib"][cname]
            zlib_meta[cname]["runtime"] = zlib_res["stats"][cname]
        workloads["zlib_1_3_1"] = {"checksum": zlib_res["checksum"], "configs": zlib_meta}
        print(f"[zlib] zcc_O2={zlib_meta['zcc_O2']['runtime']['median_ms']:.2f}ms gcc_O0={zlib_meta['gcc_O0']['runtime']['median_ms']:.2f}ms gcc_O2={zlib_meta['gcc_O2']['runtime']['median_ms']:.2f}ms", flush=True)

        # 6. cJSON 1.7.18
        print("[bench] Building & running cJSON 1.7.18...", flush=True)
        cj_src_c = tmp / "cjson_bench.c"
        cj_src_c.write_text(CJSON_BENCH_C, encoding="utf-8")
        cjson_meta = {}
        cjson_targets = []
        for cname, cc, opt in configs:
            is_z = (cname.startswith("zcc_") or cname.startswith("base_"))
            cdir = tmp / "cjson" / cname
            cdir.mkdir(parents=True, exist_ok=True)
            x = [] if is_z else ["-fno-asynchronous-unwind-tables"]
            o1 = cdir / "cJSON.o"
            o2 = cdir / "drv.o"
            t0 = time.perf_counter()
            subprocess.run([cc, opt, *x, f"-I{up_cjson}", "-c", str(up_cjson / "cJSON.c"), "-o", str(o1)], check=True, capture_output=True, timeout=60)
            subprocess.run([cc, opt, *x, f"-I{up_cjson}", "-c", str(cj_src_c), "-o", str(o2)], check=True, capture_output=True, timeout=60)
            comp_s = time.perf_counter() - t0
            cbin = cdir / "cjbench"
            lnk = ["gcc", "-no-pie", str(o1), str(o2), "-lm", "-o", str(cbin)] if is_z else [cc, str(o1), str(o2), "-lm", "-o", str(cbin)]
            subprocess.run(lnk, check=True, capture_output=True, timeout=60)
            cjson_meta[cname] = {"compile_s": round(comp_s, 4), "obj_text_bytes": elf_text_size(o1) + elf_text_size(o2)}
            cjson_targets.append((cname, [str(cbin)], cdir, None))
        cjson_res = run_interleaved("cjson", cjson_targets, args.warmups, args.trials, args.seed + 11001)
        for cname in cjson_meta:
            cjson_meta[cname]["peak_rss_kib"] = cjson_res["rss_kib"][cname]
            cjson_meta[cname]["runtime"] = cjson_res["stats"][cname]
        workloads["cjson_1_7_18"] = {"checksum": cjson_res["checksum"], "configs": cjson_meta}
        print(f"[cjson] zcc_O2={cjson_meta['zcc_O2']['runtime']['median_ms']:.2f}ms gcc_O0={cjson_meta['gcc_O0']['runtime']['median_ms']:.2f}ms gcc_O2={cjson_meta['gcc_O2']['runtime']['median_ms']:.2f}ms", flush=True)

    tel_after = read_cpu_telemetry()

    # Aggregate summary
    cpu_agg = {}
    for cname, _, _ in configs:
        cpu_agg[cname] = {
            "median_sum_ms": round(sum(cpu_suite[b]["configs"][cname]["runtime"]["median_ms"] for b, _ in BENCHMARKS), 3),
            "text_bytes_sum": sum(cpu_suite[b]["configs"][cname]["obj_text_bytes"] for b, _ in BENCHMARKS),
        }

    def ratio(a: float, b: float) -> float:
        return round(a / b, 4) if b > 0 else 0.0

    summary = {
        "cpu_agg_zcc_O2_over_gcc_O0": ratio(cpu_agg["zcc_O2"]["median_sum_ms"], cpu_agg["gcc_O0"]["median_sum_ms"]),
        "sqlite_zcc_O2_over_gcc_O0": ratio(workloads["sqlite_3_45_0"]["configs"]["zcc_O2"]["runtime"]["median_ms"], workloads["sqlite_3_45_0"]["configs"]["gcc_O0"]["runtime"]["median_ms"]),
        "lua_zcc_O2_over_gcc_O0": ratio(workloads["lua_5_4_6"]["configs"]["zcc_O2"]["runtime"]["median_ms"], workloads["lua_5_4_6"]["configs"]["gcc_O0"]["runtime"]["median_ms"]),
        "quickjs_zcc_O2_over_gcc_O0": ratio(workloads["quickjs_2024_01_13"]["configs"]["zcc_O2"]["runtime"]["median_ms"], workloads["quickjs_2024_01_13"]["configs"]["gcc_O0"]["runtime"]["median_ms"]),
        "zlib_zcc_O2_over_gcc_O0": ratio(workloads["zlib_1_3_1"]["configs"]["zcc_O2"]["runtime"]["median_ms"], workloads["zlib_1_3_1"]["configs"]["gcc_O0"]["runtime"]["median_ms"]),
        "cjson_zcc_O2_over_gcc_O0": ratio(workloads["cjson_1_7_18"]["configs"]["zcc_O2"]["runtime"]["median_ms"], workloads["cjson_1_7_18"]["configs"]["gcc_O0"]["runtime"]["median_ms"]),
    }
    if args.baseline_zcc is not None:
        summary["cpu_agg_zcc_O2_over_base_O2"] = ratio(cpu_agg["zcc_O2"]["median_sum_ms"], cpu_agg["base_O2"]["median_sum_ms"])
        summary["sqlite_zcc_O2_over_base_O2"] = ratio(workloads["sqlite_3_45_0"]["configs"]["zcc_O2"]["runtime"]["median_ms"], workloads["sqlite_3_45_0"]["configs"]["base_O2"]["runtime"]["median_ms"])
        summary["lua_zcc_O2_over_base_O2"] = ratio(workloads["lua_5_4_6"]["configs"]["zcc_O2"]["runtime"]["median_ms"], workloads["lua_5_4_6"]["configs"]["base_O2"]["runtime"]["median_ms"])
        summary["quickjs_zcc_O2_over_base_O2"] = ratio(workloads["quickjs_2024_01_13"]["configs"]["zcc_O2"]["runtime"]["median_ms"], workloads["quickjs_2024_01_13"]["configs"]["base_O2"]["runtime"]["median_ms"])

    report = {
        "schema": "zkaedi.hypertachys.interleaved_bench.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "protocol": {
            "order": "interleaved_fisher_yates_per_trial",
            "warmups": args.warmups,
            "trials": args.trials,
            "seed": args.seed,
            "opt_levels": ["-O0", "-O1", "-O2", "-Os"],
        },
        "telemetry": {"before": tel_before, "after": tel_after},
        "cpu_aggregate": cpu_agg,
        "cpu_benchmarks": cpu_suite,
        "workloads": workloads,
        "summary_ratios": summary,
        "verdict": "PASS",
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("[bench] SUMMARY:", json.dumps(summary), flush=True)
    print(f"[bench] Wrote {args.out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
