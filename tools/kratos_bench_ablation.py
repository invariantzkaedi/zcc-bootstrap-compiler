#!/usr/bin/env python3
"""
ZKAEDI KRATOS OMEGA — Upstream Parity, Controlled 11-Workload Championship & Leave-One-Out Ablation:
  - Compares: autopistia_O2 (frozen), kratos_O2 (full), 6 leave-one-out ablations
    (-fno-struct-store-fast, -fno-member-disp-fold, -fno-regbase-index,
     -fno-compound-mem-fast, -fno-stack-incdec, -fno-call-arg-direct),
    plus gcc_O0, gcc_O2, clang_O2.
  - Verifies 100% checksum/output parity across all 11 workloads (6 CPU + SQLite, Lua, QuickJS, zlib, cJSON).
  - Runs 3 warmups + 20 Fisher-Yates randomized paired trials per workload.
  - Computes paired bootstrap 95% CIs vs autopistia_O2 and vs kratos_O2 + Holm-Bonferroni adjusted p/significance
    across unique binary SHAs.
Zero Python assert statements (-O -B safe). Progress heartbeats <= 25s.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import math
import os
import random
import shutil
import statistics
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path("/mnt/d/zcc-kratos-wt")
UP_ROOT = Path("/mnt/d/zcc-autopistia-wt/third_party/upstream_deps")
ZCC_NEW = ROOT / "zcc"
ZCC_OLD = Path("/mnt/d/zcc-autopistia-wt/zcc")
OUT_JSON = ROOT / "evidence" / "kratos_omega" / "KRATOS_BENCH_ABLATION.json"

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

QJS_LIB_SRCS = ["quickjs.c", "libregexp.c", "libunicode.c", "cutils.c", "quickjs-libc.c", "libbf.c"]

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
    for (size_t i = 0; i < N; i++) {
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
        "{\"engine\":\"ZKAEDI_KRATOS\",\"ver\":99,\"pi\":3.14159265,"
        "\"flags\":[true,false,null,1,2,3],\"gates\":[{\"id\":\"K01\"},{\"id\":\"K12\"}]}";
    uint64_t acc = 14695981039346656037ULL;
    for (int it = 0; it < 2000; it++) {
        cJSON *root = cJSON_Parse(payload);
        if (!root) return 2;
        cJSON *ver = cJSON_GetObjectItemCaseSensitive(root, "ver");
        if (!ver) return 3;
        char *printed = cJSON_PrintUnformatted(root);
        if (!printed) return 4;
        for (const char *p = printed; *p; p++) {
            acc ^= (unsigned char)*p;
            acc *= 1099511628211ULL;
        }
        acc ^= (uint64_t)ver->valueint;
        cJSON_free(printed);
        cJSON_Delete(root);
    }
    printf("CJSON_BENCH=%016llx\n", (unsigned long long)acc);
    return 0;
}
'''

LUA_BENCH_SCRIPT = r'''
local function fib(n)
    if n < 2 then return n end
    return fib(n - 1) + fib(n - 2)
end
local t = {}
for i = 1, 200 do
    t[i] = ((i * 2654435761 + 17) % 1000003)
end
table.sort(t)
local acc = fib(20)
for i = 1, #t do
    acc = (acc * 33 + t[i]) % 4294967296
end
print(string.format("LUA_BENCH=%08x", acc))
'''

QJS_BENCH_SCRIPT = r'''
function sieve(n) {
    const a = new Uint8Array(n);
    let cnt = 0;
    for (let i = 2; i < n; i++) {
        if (!a[i]) {
            cnt++;
            for (let j = i + i; j < n; j += i) a[j] = 1;
        }
    }
    return cnt;
}
let acc = 0;
for (let r = 0; r < 6; r++) {
    acc = (acc * 131 + sieve(4000)) % 1000000007;
}
print("QJS_BENCH=" + acc);
'''

SQL_BENCH_SCRIPT = (
    "CREATE TABLE t(id INTEGER PRIMARY KEY, k INTEGER, v TEXT);\n"
    "BEGIN;\n"
    + "".join(f"INSERT INTO t VALUES({i}, {(i * 73) % 97}, 'v{i}');\n" for i in range(1, 301))
    + "COMMIT;\n"
    + "SELECT k, COUNT(*), SUM(id) FROM t GROUP BY k HAVING COUNT(*) > 2 ORDER BY k LIMIT 5;\n"
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(65536)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def elf_text_size(obj_path: Path) -> int:
    p = subprocess.run(["size", str(obj_path)], capture_output=True, text=True, timeout=15)
    if p.returncode != 0:
        return 0
    lines = p.stdout.strip().splitlines()
    if len(lines) < 2:
        return 0
    parts = lines[1].split()
    return int(parts[0]) if parts else 0


def compute_stats(samples_ms: list[float]) -> dict:
    s = sorted(samples_ms)
    n = len(s)
    med = statistics.median(samples_ms)
    mad = statistics.median([abs(x - med) for x in samples_ms])
    p95_idx = min(n - 1, int(math.ceil(0.95 * (n - 1))))
    return {
        "n": n,
        "min_ms": round(s[0], 3),
        "median_ms": round(med, 3),
        "p95_ms": round(s[p95_idx], 3),
        "mad_ms": round(mad, 3),
        "mean_ms": round(statistics.mean(samples_ms), 3),
        "max_ms": round(s[-1], 3),
    }


def paired_bootstrap_ci(vals: list[float], ref_vals: list[float], n_boot: int = 2000, seed: int = 7777) -> dict:
    diffs = [v - r for v, r in zip(vals, ref_vals)]
    obs_med_diff = statistics.median(diffs)
    ref_med = statistics.median(ref_vals)
    val_med = statistics.median(vals)
    rng = random.Random(seed)
    n = len(diffs)
    boot_diffs = []
    for _ in range(n_boot):
        sample = [diffs[rng.randrange(n)] for _ in range(n)]
        boot_diffs.append(statistics.median(sample))
    boot_diffs.sort()
    lo = boot_diffs[int(0.025 * n_boot)]
    hi = boot_diffs[int(0.975 * n_boot)]
    pct = ((val_med - ref_med) / ref_med * 100.0) if ref_med > 0 else 0.0
    # Approximate two-sided paired sign/bootstrap p-value for Holm adjustment
    neg_cnt = sum(1 for x in boot_diffs if x < 0.0)
    pos_cnt = sum(1 for x in boot_diffs if x > 0.0)
    zero_cnt = n_boot - neg_cnt - pos_cnt
    tail = min(neg_cnt, pos_cnt) + 0.5 * zero_cnt
    p_est = min(1.0, max(1.0 / (n_boot + 1), 2.0 * tail / n_boot))
    raw_sig = "FASTER_SIG" if hi < 0.0 else ("SLOWER_SIG" if lo > 0.0 else "INCONCLUSIVE")
    return {
        "paired_median_diff_ms": round(obs_med_diff, 4),
        "ci95_low_ms": round(lo, 4),
        "ci95_high_ms": round(hi, 4),
        "pct_vs_ref": round(pct, 3),
        "raw_significance": raw_sig,
        "p_boot": round(p_est, 5),
    }


def apply_holm_to_ablation(workloads: dict, base_key: str) -> None:
    """Apply Holm-Bonferroni correction across unique-SHA ablations per workload."""
    for wkey, wdata in workloads.items():
        cfgs = wdata["configs"]
        # Deduplicate ablation SHAs against kratos_O2
        ksha = cfgs["kratos_O2"]["binary_sha256"]
        p_items = []
        for cname, cdata in cfgs.items():
            if not cname.startswith("no_"):
                continue
            cmp = cdata["vs_kratos_O2"]
            if cdata["binary_sha256"] == ksha:
                cmp["identical_binary"] = True
                cmp["holm_adjusted_p"] = 1.0
                cmp["holm_significant"] = False
            else:
                cmp["identical_binary"] = False
                p_items.append((cname, cmp["p_boot"]))
        p_items.sort(key=lambda x: x[1])
        m = len(p_items)
        prev_adj = 0.0
        for rank, (cname, pv) in enumerate(p_items):
            adj = min(1.0, max(prev_adj, pv * (m - rank)))
            prev_adj = adj
            cmp = cfgs[cname]["vs_kratos_O2"]
            cmp["holm_adjusted_p"] = round(adj, 5)
            cmp["holm_significant"] = (adj < 0.05)


def run_interleaved(suite_name: str, targets: list[tuple[str, list[str], Path, str | None]],
                    warmups: int = 3, trials: int = 20, seed: int = 20261217) -> dict:
    ref_out = None
    samples = {cname: [] for cname, _, _, _ in targets}
    for w in range(warmups):
        for cname, cmd, cwd, sin in targets:
            p = subprocess.run(cmd, cwd=str(cwd), input=sin, capture_output=True, text=True, timeout=60)
            if p.returncode != 0:
                raise RuntimeError(f"Execution failed in {suite_name}/{cname} warmup {w}: rc={p.returncode}\n{p.stderr}")
            out = p.stdout.strip()
            if ref_out is None:
                ref_out = out
            elif out != ref_out:
                raise RuntimeError(f"Checksum mismatch in {suite_name}/{cname}: {out!r} != {ref_out!r}")

    rng = random.Random(seed)
    order = list(targets)
    last_beat = time.monotonic()
    for t in range(trials):
        rng.shuffle(order)
        for cname, cmd, cwd, sin in order:
            t0 = time.perf_counter()
            p = subprocess.run(cmd, cwd=str(cwd), input=sin, capture_output=True, text=True, timeout=60)
            dt = (time.perf_counter() - t0) * 1000.0
            if p.returncode != 0 or p.stdout.strip() != ref_out:
                raise RuntimeError(f"Measured mismatch in {suite_name}/{cname} trial {t}")
            samples[cname].append(dt)
        now = time.monotonic()
        if (now - last_beat) >= 20.0 or (t + 1) == trials:
            last_beat = now
            print(f"  [{suite_name}] trial {t+1}/{trials}", flush=True)

    return {
        "checksum": ref_out,
        "samples": samples,
        "stats": {cname: compute_stats(samples[cname]) for cname, _, _, _ in targets},
    }


def main() -> int:
    t_start = time.monotonic()
    trials = 20
    warmups = 3
    seed = 20261217

    configs = [
        ("autopistia_O2", str(ZCC_OLD), ["-O2"], True),
        ("kratos_O2", str(ZCC_NEW), ["-O2"], True),
        ("no_struct_store_fast", str(ZCC_NEW), ["-O2", "-fno-struct-store-fast"], True),
        ("no_member_disp_fold", str(ZCC_NEW), ["-O2", "-fno-member-disp-fold"], True),
        ("no_regbase_index", str(ZCC_NEW), ["-O2", "-fno-regbase-index"], True),
        ("no_compound_mem_fast", str(ZCC_NEW), ["-O2", "-fno-compound-mem-fast"], True),
        ("no_stack_incdec", str(ZCC_NEW), ["-O2", "-fno-stack-incdec"], True),
        ("no_call_arg_direct", str(ZCC_NEW), ["-O2", "-fno-call-arg-direct"], True),
        ("gcc_O0", "gcc", ["-O0", "-fno-asynchronous-unwind-tables"], False),
        ("gcc_O2", "gcc", ["-O2", "-fno-asynchronous-unwind-tables"], False),
        ("clang_O2", "clang", ["-O2", "-fno-asynchronous-unwind-tables"], False),
    ]

    up_lua = UP_ROOT / "lua-5.4.6" / "src"
    up_sql = UP_ROOT / "sqlite-amalgamation-3450000"
    up_qjs = UP_ROOT / "quickjs-2024-01-13"
    up_zlib = UP_ROOT / "zlib-1.3.1"
    up_cjson = UP_ROOT / "cJSON-1.7.18"
    bench_dir = ROOT / "tests" / "benchmarks"

    workloads = {}

    def record(wkey: str, meta: dict, res: dict) -> None:
        ref_old = res["samples"]["autopistia_O2"]
        ref_new = res["samples"]["kratos_O2"]
        ref_g2 = res["samples"]["gcc_O2"]
        med_g2 = res["stats"]["gcc_O2"]["median_ms"]
        med_old = res["stats"]["autopistia_O2"]["median_ms"]
        med_new = res["stats"]["kratos_O2"]["median_ms"]
        for i, cname in enumerate(meta):
            meta[cname]["runtime"] = res["stats"][cname]
            meta[cname]["ratio_vs_gcc_O2"] = round(res["stats"][cname]["median_ms"] / med_g2, 4) if med_g2 > 0 else 0.0
            meta[cname]["vs_autopistia_O2"] = paired_bootstrap_ci(res["samples"][cname], ref_old, seed=1000 + i)
            meta[cname]["vs_kratos_O2"] = paired_bootstrap_ci(res["samples"][cname], ref_new, seed=2000 + i)
        delta_pct = round((med_new - med_old) / med_old * 100.0, 2) if med_old > 0 else 0.0
        txt_old = meta["autopistia_O2"]["obj_text_bytes"]
        txt_new = meta["kratos_O2"]["obj_text_bytes"]
        txt_pct = round((txt_new - txt_old) / txt_old * 100.0, 2) if txt_old > 0 else 0.0
        print(
            f"[SUMMARY {wkey:19s}] old={med_old:7.3f}ms new={med_new:7.3f}ms ({delta_pct:+6.2f}%) "
            f"gccO2={med_g2:7.3f}ms ratio={med_new/med_g2:.2f}x text={txt_old}->{txt_new} ({txt_pct:+.2f}%) "
            f"chk={res['checksum']}",
            flush=True,
        )
        workloads[wkey] = {"checksum": res["checksum"], "configs": meta}

    with tempfile.TemporaryDirectory(prefix="kratos_bench_") as td_str:
        tmp = Path(td_str)

        # 1. Six CPU microbenchmarks
        for bi, (bname, bfile) in enumerate(BENCHMARKS):
            src = bench_dir / bfile
            meta = {}
            targets = []
            for cname, cc, flags, is_z in configs:
                cdir = tmp / "cpu" / bname / cname
                cdir.mkdir(parents=True, exist_ok=True)
                obj, exe = cdir / "b.o", cdir / "b.out"
                t0 = time.perf_counter()
                subprocess.run([cc, *flags, "-c", str(src), "-o", str(obj)], cwd=str(cdir), check=True, capture_output=True, timeout=60)
                cs = time.perf_counter() - t0
                lnk = ["gcc", "-no-pie", str(obj), "-lm", "-o", str(exe)] if is_z else [cc, str(obj), "-lm", "-o", str(exe)]
                subprocess.run(lnk, cwd=str(cdir), check=True, capture_output=True, timeout=30)
                meta[cname] = {"compile_s": round(cs, 4), "obj_text_bytes": elf_text_size(obj), "binary_sha256": sha256_file(obj)}
                targets.append((cname, [str(exe)], cdir, None))
            res = run_interleaved(f"cpu:{bname}", targets, warmups=warmups, trials=trials, seed=seed + bi * 101)
            record(f"cpu_{bname}", meta, res)

        # 2. SQLite 3.45.0
        print("[KRATOS-BENCH] Building SQLite 3.45.0...", flush=True)
        sql_meta, sql_targets = {}, []
        for cname, cc, flags, is_z in configs:
            sdir = tmp / "sqlite" / cname
            sdir.mkdir(parents=True, exist_ok=True)
            sq_o, sh_o, sbin = sdir / "sqlite3.o", sdir / "shell.o", sdir / "sqlite3"
            defs = ["-DSQLITE_THREADSAFE=1", f"-I{up_sql}"]
            t0 = time.perf_counter()
            subprocess.run([cc, *flags, *defs, "-c", str(up_sql / "sqlite3.c"), "-o", str(sq_o)], cwd=str(sdir), check=True, capture_output=True, timeout=180)
            subprocess.run([cc, *flags, *defs, "-c", str(up_sql / "shell.c"), "-o", str(sh_o)], cwd=str(sdir), check=True, capture_output=True, timeout=120)
            cs = time.perf_counter() - t0
            lnk = ["gcc", "-no-pie", str(sq_o), str(sh_o), "-o", str(sbin), "-lpthread", "-ldl", "-lm"] if is_z else [cc, str(sq_o), str(sh_o), "-o", str(sbin), "-lpthread", "-ldl", "-lm"]
            subprocess.run(lnk, cwd=str(sdir), check=True, capture_output=True, timeout=60)
            sql_meta[cname] = {"compile_s": round(cs, 4), "obj_text_bytes": elf_text_size(sq_o) + elf_text_size(sh_o), "binary_sha256": sha256_file(sq_o)}
            sql_targets.append((cname, [str(sbin), ":memory:"], sdir, SQL_BENCH_SCRIPT))
        sql_res = run_interleaved("sqlite", sql_targets, warmups=warmups, trials=trials, seed=seed + 7001)
        record("sqlite_3_45_0", sql_meta, sql_res)

        # 3. Lua 5.4.6
        print("[KRATOS-BENCH] Building Lua 5.4.6...", flush=True)
        lua_srcs = sorted(p for p in up_lua.glob("*.c") if p.name != "luac.c")
        lua_script_p = tmp / "lua_bench.lua"
        lua_script_p.write_text(LUA_BENCH_SCRIPT, encoding="utf-8")
        lua_meta, lua_targets = {}, []
        for cname, cc, flags, is_z in configs:
            ldir = tmp / "lua" / cname
            ldir.mkdir(parents=True, exist_ok=True)
            objs, tot_text, h_combo = [], 0, hashlib.sha256()
            t0 = time.perf_counter()
            for cf in lua_srcs:
                ob = ldir / f"{cf.stem}.o"
                subprocess.run([cc, *flags, "-DLUA_USE_POSIX", f"-I{up_lua}", "-c", str(cf), "-o", str(ob)], cwd=str(ldir), check=True, capture_output=True, timeout=60)
                tot_text += elf_text_size(ob)
                h_combo.update(ob.read_bytes())
                objs.append(str(ob))
            cs = time.perf_counter() - t0
            lbin = ldir / "lua"
            lnk = ["gcc", "-no-pie", *objs, "-o", str(lbin), "-lm", "-ldl"] if is_z else [cc, *objs, "-o", str(lbin), "-lm", "-ldl"]
            subprocess.run(lnk, cwd=str(ldir), check=True, capture_output=True, timeout=60)
            lua_meta[cname] = {"compile_s": round(cs, 4), "obj_text_bytes": tot_text, "binary_sha256": h_combo.hexdigest()}
            lua_targets.append((cname, [str(lbin), str(lua_script_p)], ldir, None))
        lua_res = run_interleaved("lua", lua_targets, warmups=warmups, trials=trials, seed=seed + 8001)
        record("lua_5_4_6", lua_meta, lua_res)

        # 4. QuickJS 2024-01-13
        print("[KRATOS-BENCH] Building QuickJS 2024-01-13...", flush=True)
        qjs_defs = ["-D_GNU_SOURCE", '-DCONFIG_VERSION="2024-01-13"', "-DCONFIG_BIGNUM", '-DCONFIG_PREFIX="/usr/local"']
        qjs_script_p = tmp / "qjs_bench.js"
        qjs_script_p.write_text(QJS_BENCH_SCRIPT, encoding="utf-8")
        qjs_meta, qjs_targets = {}, []
        for cname, cc, flags, is_z in configs:
            qdir = tmp / "qjs" / cname
            qobj, qsrc = qdir / "obj", qdir / "src"
            shutil.copytree(up_qjs, qsrc)
            qobj.mkdir(parents=True, exist_ok=True)
            lnk = ["gcc", "-no-pie", "-rdynamic"] if is_z else [cc, "-rdynamic"]
            cc_tag = "gcc" if is_z else cc
            t0 = time.perf_counter()

            def _cq(cp: Path, extra=None):
                ob = qobj / f"{cp.stem}.o"
                subprocess.run([cc, *flags, *qjs_defs, *(extra or []), f"-I{qsrc}", "-c", str(cp), "-o", str(ob)], cwd=str(qobj), check=True, capture_output=True, timeout=180)
                return ob

            lib_objs = [_cq(qsrc / fn) for fn in QJS_LIB_SRCS]
            qjsc_o = _cq(qsrc / "qjsc.c", [f'-DCONFIG_CC="{cc_tag}"'])
            qjsc_bin = qobj / "qjsc"
            subprocess.run([*lnk, str(qjsc_o), *(str(o) for o in lib_objs), "-o", str(qjsc_bin), "-lm", "-ldl", "-lpthread"], cwd=str(qobj), check=True, capture_output=True, timeout=60)
            subprocess.run([str(qjsc_bin), "-c", "-o", str(qobj / "repl.c"), "-m", str(qsrc / "repl.js")], cwd=str(qsrc), check=True, capture_output=True, timeout=60)
            subprocess.run([str(qjsc_bin), "-fbignum", "-c", "-o", str(qobj / "qjscalc.c"), str(qsrc / "qjscalc.js")], cwd=str(qsrc), check=True, capture_output=True, timeout=60)
            app_objs = [_cq(qsrc / "qjs.c"), _cq(qobj / "repl.c"), _cq(qobj / "qjscalc.c")]
            cs = time.perf_counter() - t0
            qbin = qobj / "qjs"
            subprocess.run([*lnk, *(str(o) for o in app_objs), *(str(o) for o in lib_objs), "-o", str(qbin), "-lm", "-ldl", "-lpthread"], cwd=str(qobj), check=True, capture_output=True, timeout=60)
            tot_text = sum(elf_text_size(o) for o in (lib_objs + app_objs))
            h_combo = hashlib.sha256()
            for o in (lib_objs + app_objs):
                h_combo.update(o.read_bytes())
            qjs_meta[cname] = {"compile_s": round(cs, 4), "obj_text_bytes": tot_text, "binary_sha256": h_combo.hexdigest()}
            qjs_targets.append((cname, [str(qbin), str(qjs_script_p)], qobj, None))
            print(f"  built qjs/{cname} ({tot_text} B .text, {cs:.1f}s)", flush=True)
        qjs_res = run_interleaved("quickjs", qjs_targets, warmups=warmups, trials=trials, seed=seed + 9001)
        record("quickjs_2024_01_13", qjs_meta, qjs_res)

        # 5. zlib 1.3.1
        print("[KRATOS-BENCH] Building zlib 1.3.1...", flush=True)
        z_src_c = tmp / "zlib_bench.c"
        z_src_c.write_text(ZLIB_BENCH_C, encoding="utf-8")
        zlib_meta, zlib_targets = {}, []
        for cname, cc, flags, is_z in configs:
            zdir = tmp / "zlib" / cname
            zdir.mkdir(parents=True, exist_ok=True)
            objs, tot_text, h_combo = [], 0, hashlib.sha256()
            t0 = time.perf_counter()
            for sf in ZLIB_LIB_SRCS:
                ob = zdir / f"{sf}.o"
                subprocess.run([cc, *flags, "-DHAVE_UNISTD_H", f"-I{up_zlib}", "-c", str(up_zlib / sf), "-o", str(ob)], cwd=str(zdir), check=True, capture_output=True, timeout=60)
                objs.append(str(ob))
                tot_text += elf_text_size(ob)
                h_combo.update(ob.read_bytes())
            od = zdir / "drv.o"
            subprocess.run([cc, *flags, "-DHAVE_UNISTD_H", f"-I{up_zlib}", "-c", str(z_src_c), "-o", str(od)], cwd=str(zdir), check=True, capture_output=True, timeout=60)
            objs.append(str(od))
            tot_text += elf_text_size(od)
            h_combo.update(od.read_bytes())
            cs = time.perf_counter() - t0
            zbin = zdir / "zbench"
            lnk = ["gcc", "-no-pie", *objs, "-o", str(zbin)] if is_z else [cc, *objs, "-o", str(zbin)]
            subprocess.run(lnk, cwd=str(zdir), check=True, capture_output=True, timeout=60)
            zlib_meta[cname] = {"compile_s": round(cs, 4), "obj_text_bytes": tot_text, "binary_sha256": h_combo.hexdigest()}
            zlib_targets.append((cname, [str(zbin)], zdir, None))
        zlib_res = run_interleaved("zlib", zlib_targets, warmups=warmups, trials=trials, seed=seed + 10001)
        record("zlib_1_3_1", zlib_meta, zlib_res)

        # 6. cJSON 1.7.18
        print("[KRATOS-BENCH] Building cJSON 1.7.18...", flush=True)
        cj_src_c = tmp / "cjson_bench.c"
        cj_src_c.write_text(CJSON_BENCH_C, encoding="utf-8")
        cjson_meta, cjson_targets = {}, []
        for cname, cc, flags, is_z in configs:
            cdir = tmp / "cjson" / cname
            cdir.mkdir(parents=True, exist_ok=True)
            o1, o2 = cdir / "cJSON.o", cdir / "drv.o"
            t0 = time.perf_counter()
            subprocess.run([cc, *flags, f"-I{up_cjson}", "-c", str(up_cjson / "cJSON.c"), "-o", str(o1)], cwd=str(cdir), check=True, capture_output=True, timeout=60)
            subprocess.run([cc, *flags, f"-I{up_cjson}", "-c", str(cj_src_c), "-o", str(o2)], cwd=str(cdir), check=True, capture_output=True, timeout=60)
            cs = time.perf_counter() - t0
            cbin = cdir / "cjbench"
            lnk = ["gcc", "-no-pie", str(o1), str(o2), "-lm", "-o", str(cbin)] if is_z else [cc, str(o1), str(o2), "-lm", "-o", str(cbin)]
            subprocess.run(lnk, cwd=str(cdir), check=True, capture_output=True, timeout=60)
            cjson_meta[cname] = {"compile_s": round(cs, 4), "obj_text_bytes": elf_text_size(o1) + elf_text_size(o2), "binary_sha256": hashlib.sha256(o1.read_bytes() + o2.read_bytes()).hexdigest()}
            cjson_targets.append((cname, [str(cbin)], cdir, None))
        cjson_res = run_interleaved("cjson", cjson_targets, warmups=warmups, trials=trials, seed=seed + 11001)
        record("cjson_1_7_18", cjson_meta, cjson_res)

    apply_holm_to_ablation(workloads, "kratos_O2")

    # Aggregate metrics across all 11 workloads
    agg = {}
    for cname, _, _, _ in configs:
        tot_med = sum(w["configs"][cname]["runtime"]["median_ms"] for w in workloads.values())
        tot_txt = sum(w["configs"][cname]["obj_text_bytes"] for w in workloads.values())
        gmean_gcc = math.exp(sum(math.log(max(1e-6, w["configs"][cname]["ratio_vs_gcc_O2"])) for w in workloads.values()) / len(workloads))
        agg[cname] = {
            "total_median_ms": round(tot_med, 3),
            "total_text_bytes": tot_txt,
            "geomean_vs_gcc_O2": round(gmean_gcc, 4),
        }

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    doc = {
        "gate": "KRATOS_BENCH_ABLATION",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_autopistia_sha256": sha256_file(ZCC_OLD),
        "zcc_kratos_sha256": sha256_file(ZCC_NEW),
        "trials_per_workload": trials,
        "warmups": warmups,
        "aggregates": agg,
        "workloads": workloads,
        "elapsed_s": round(time.monotonic() - t_start, 2),
    }
    OUT_JSON.write_text(json.dumps(doc, indent=2) + "\n")
    print(f"\n=== AGGREGATE (11 workloads, {trials} interleaved trials) ===", flush=True)
    for cname, a in agg.items():
        print(f"  {cname:22s}: total={a['total_median_ms']:8.3f}ms  text={a['total_text_bytes']:8d}B  gmean_vs_gccO2={a['geomean_vs_gcc_O2']:.4f}x", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
