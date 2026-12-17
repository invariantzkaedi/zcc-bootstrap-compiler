#!/usr/bin/env python3
"""
ZKAEDI DYNAMIS OMEGA — Controlled 16-Workload (11 Main + 5 Concealed Holdouts)
Benchmark Championship, Leave-One-Out Ablation & Exact ELF Section Accounting:
  - Configs: autopistia_O2, kratos_O2, dynamis_O2,
    8 leave-one-out ablations (-fno-licm-row-hoist, -fno-loop-caller-ra,
    -fno-regalloc-goto-intervals, -fno-sib-compound-mem, -fno-param-reg-direct,
    -fno-cltq-dead-elim, -fno-loop-bottom-test, -fno-loop-align),
    plus gcc_O0, gcc_O2, clang_O2.
  - Preserves ALL raw samples_ms & trial_orders + readelf -S -W ELF sections in
    D:/zcc-dynamis-capsule/evidence/ (outside Git) and compact <1 MiB summary in
    evidence/dynamis_omega/DYNAMIS_BENCH_SUMMARY.json (in Git).
Zero Python assert statements (-O -B safe). Progress heartbeats <= 20s.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import math
import random
import re
import shutil
import statistics
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path("/mnt/d/zcc-dynamis-wt")
ZCC_DYN = ROOT / "zcc"
ZCC_KRATOS = Path("/mnt/d/zcc-kratos-wt/zcc")
ZCC_AUTO = Path("/mnt/d/zcc-autopistia-wt/zcc")
UP_ROOT = Path("/mnt/d/zcc-autopistia-wt/third_party/upstream_deps")

OUT_SUMMARY = ROOT / "evidence" / "dynamis_omega" / "DYNAMIS_BENCH_SUMMARY.json"
CAP_EV = Path("/mnt/d/zcc-dynamis-capsule/evidence")
OUT_RAW = CAP_EV / "D04_FRESH_RAW_BENCHMARKS.json"
OUT_ELF = CAP_EV / "D05_ELF_SECTION_SIZES.json"

BENCHMARKS = [
    ("matmul", "bench_matmul.c"),
    ("sieve", "bench_sieve.c"),
    ("crypto_hash", "bench_crypto_hash.c"),
    ("sort", "bench_sort.c"),
    ("struct_walk", "bench_struct_walk.c"),
    ("calls_fib", "bench_calls_fib.c"),
]

HOLDOUTS = [
    ("holdout_stencil2d", "holdout_stencil2d.c"),
    ("holdout_arx_cipher", "holdout_arx_cipher.c"),
    ("holdout_mergesort", "holdout_mergesort.c"),
    ("holdout_spmv_csr", "holdout_spmv_csr.c"),
    ("holdout_vm_dispatch", "holdout_vm_dispatch.c"),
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
        "{\"engine\":\"ZKAEDI_DYNAMIS\",\"ver\":100,\"pi\":3.14159265,"
        "\"flags\":[true,false,null,1,2,3],\"gates\":[{\"id\":\"D01\"},{\"id\":\"D12\"}]}";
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

SEC_RE = re.compile(r"^\s*\[\s*\d+\]\s+(\S+)\s+\S+\s+[0-9a-fA-F]+\s+[0-9a-fA-F]+\s+([0-9a-fA-F]+)\s+")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(65536)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def parse_elf_sections(path: Path) -> dict:
    p = subprocess.run(["readelf", "-S", "-W", str(path)], capture_output=True, text=True, timeout=15)
    if p.returncode != 0:
        raise RuntimeError(f"readelf failed on {path}: {p.stderr}")
    text_b = rodata_b = data_b = bss_b = 0
    for ln in p.stdout.splitlines():
        m = SEC_RE.match(ln)
        if not m:
            continue
        name = m.group(1)
        sz = int(m.group(2), 16)
        if name == ".text" or name.startswith(".text."):
            text_b += sz
        elif name == ".rodata" or name.startswith(".rodata."):
            rodata_b += sz
        elif name == ".data" or name.startswith(".data."):
            data_b += sz
        elif name == ".bss" or name.startswith(".bss."):
            bss_b += sz
    ps = subprocess.run(["size", str(path)], capture_output=True, text=True, timeout=15)
    berk_text = 0
    if ps.returncode == 0 and len(ps.stdout.strip().splitlines()) >= 2:
        parts = ps.stdout.strip().splitlines()[1].split()
        berk_text = int(parts[0]) if parts else 0
    return {
        "text_bytes": text_b,
        "rodata_bytes": rodata_b,
        "data_bytes": data_b,
        "bss_bytes": bss_b,
        "berkeley_size_text_bytes": berk_text,
        "file_bytes": path.stat().st_size,
    }


def sum_obj_sections(objs: list[Path], exe: Path) -> dict:
    agg = {"obj_text_bytes": 0, "obj_rodata_bytes": 0, "obj_data_bytes": 0, "obj_bss_bytes": 0, "obj_berkeley_text_bytes": 0}
    for o in objs:
        s = parse_elf_sections(o)
        agg["obj_text_bytes"] += s["text_bytes"]
        agg["obj_rodata_bytes"] += s["rodata_bytes"]
        agg["obj_data_bytes"] += s["data_bytes"]
        agg["obj_bss_bytes"] += s["bss_bytes"]
        agg["obj_berkeley_text_bytes"] += s["berkeley_size_text_bytes"]
    es = parse_elf_sections(exe)
    agg["exe_text_bytes"] = es["text_bytes"]
    agg["exe_rodata_bytes"] = es["rodata_bytes"]
    agg["exe_data_bytes"] = es["data_bytes"]
    agg["exe_bss_bytes"] = es["bss_bytes"]
    agg["exe_total_bytes"] = es["file_bytes"]
    return agg


def compute_stats(samples_ms: list[float]) -> dict:
    s = sorted(samples_ms)
    n = len(s)
    med = statistics.median(samples_ms)
    mad = statistics.median([abs(x - med) for x in samples_ms])
    p95_idx = min(n - 1, int(math.ceil(0.95 * (n - 1))))
    return {
        "n": n,
        "min_ms": round(s[0], 4),
        "median_ms": round(med, 4),
        "p95_ms": round(s[p95_idx], 4),
        "mad_ms": round(mad, 4),
        "mean_ms": round(statistics.mean(samples_ms), 4),
        "max_ms": round(s[-1], 4),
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


def apply_holm_to_ablation(workloads: dict) -> None:
    for wkey, wdata in workloads.items():
        cfgs = wdata["configs"]
        dsha = cfgs["dynamis_O2"]["binary_sha256"]
        p_items = []
        for cname, cdata in cfgs.items():
            if not cname.startswith("no_"):
                continue
            cmp = cdata["vs_dynamis_O2"]
            if cdata["binary_sha256"] == dsha:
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
            cmp = cfgs[cname]["vs_dynamis_O2"]
            cmp["holm_adjusted_p"] = round(adj, 5)
            cmp["holm_significant"] = (adj < 0.05)


def run_interleaved(suite_name: str, targets: list[tuple[str, list[str], Path, str | None]],
                    warmups: int = 3, trials: int = 20, seed: int = 20261217) -> dict:
    ref_out = None
    samples = {cname: [] for cname, _, _, _ in targets}
    trial_orders = []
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
        trial_orders.append([cname for cname, _, _, _ in order])
        for cname, cmd, cwd, sin in order:
            t0 = time.perf_counter()
            p = subprocess.run(cmd, cwd=str(cwd), input=sin, capture_output=True, text=True, timeout=60)
            dt = (time.perf_counter() - t0) * 1000.0
            if p.returncode != 0 or p.stdout.strip() != ref_out:
                raise RuntimeError(f"Measured mismatch in {suite_name}/{cname} trial {t}")
            samples[cname].append(round(dt, 4))
        now = time.monotonic()
        if (now - last_beat) >= 20.0 or (t + 1) == trials:
            last_beat = now
            print(f"  [{suite_name}] trial {t+1}/{trials}", flush=True)

    return {
        "checksum": ref_out,
        "samples": samples,
        "trial_orders": trial_orders,
        "stats": {cname: compute_stats(samples[cname]) for cname, _, _, _ in targets},
    }


def main() -> int:
    t_start = time.monotonic()
    trials = 20
    warmups = 3
    seed = 20261218

    configs = [
        ("autopistia_O2", str(ZCC_AUTO), ["-O2"], True),
        ("kratos_O2", str(ZCC_KRATOS), ["-O2"], True),
        ("dynamis_O2", str(ZCC_DYN), ["-O2"], True),
        ("no_licm_row_hoist", str(ZCC_DYN), ["-O2", "-fno-licm-row-hoist"], True),
        ("no_loop_caller_ra", str(ZCC_DYN), ["-O2", "-fno-loop-caller-ra"], True),
        ("no_regalloc_goto_intervals", str(ZCC_DYN), ["-O2", "-fno-regalloc-goto-intervals"], True),
        ("no_sib_compound_mem", str(ZCC_DYN), ["-O2", "-fno-sib-compound-mem"], True),
        ("no_param_reg_direct", str(ZCC_DYN), ["-O2", "-fno-param-reg-direct"], True),
        ("no_cltq_dead_elim", str(ZCC_DYN), ["-O2", "-fno-cltq-dead-elim"], True),
        ("no_loop_bottom_test", str(ZCC_DYN), ["-O2", "-fno-loop-bottom-test"], True),
        ("no_loop_align", str(ZCC_DYN), ["-O2", "-fno-loop-align"], True),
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
    hold_dir = ROOT / "tests" / "dynamis_holdouts"

    workloads_raw = {}
    workloads_sum = {}
    elf_workloads = {}

    def record(wkey: str, group: str, meta_raw: dict, elf_m: dict, res: dict) -> None:
        ref_k = res["samples"]["kratos_O2"]
        ref_d = res["samples"]["dynamis_O2"]
        med_g2 = res["stats"]["gcc_O2"]["median_ms"]
        med_k = res["stats"]["kratos_O2"]["median_ms"]
        med_d = res["stats"]["dynamis_O2"]["median_ms"]
        meta_sum = {}
        for i, cname in enumerate(meta_raw):
            meta_raw[cname]["runtime"] = res["stats"][cname]
            meta_raw[cname]["samples_ms"] = res["samples"][cname]
            meta_raw[cname]["ratio_vs_gcc_O2"] = round(res["stats"][cname]["median_ms"] / med_g2, 4) if med_g2 > 0 else 0.0
            meta_raw[cname]["vs_kratos_O2"] = paired_bootstrap_ci(res["samples"][cname], ref_k, seed=1000 + i)
            meta_raw[cname]["vs_dynamis_O2"] = paired_bootstrap_ci(res["samples"][cname], ref_d, seed=2000 + i)
            ms = dict(meta_raw[cname])
            ms.pop("samples_ms", None)
            meta_sum[cname] = ms
        delta_pct = round((med_d - med_k) / med_k * 100.0, 2) if med_k > 0 else 0.0
        txt_k = elf_m["kratos_O2"]["obj_text_bytes"]
        txt_d = elf_m["dynamis_O2"]["obj_text_bytes"]
        txt_pct = round((txt_d - txt_k) / txt_k * 100.0, 2) if txt_k > 0 else 0.0
        print(
            f"[DYN {wkey:19s}] kratos={med_k:7.3f}ms dynamis={med_d:7.3f}ms ({delta_pct:+6.2f}%) "
            f"gccO2={med_g2:7.3f}ms ratio={med_d/med_g2:.2f}x .text={txt_k}->{txt_d} ({txt_pct:+.2f}%) chk={res['checksum']}",
            flush=True,
        )
        workloads_raw[wkey] = {"group": group, "checksum": res["checksum"], "trial_orders": res["trial_orders"], "configs": meta_raw}
        workloads_sum[wkey] = {"group": group, "checksum": res["checksum"], "configs": meta_sum}
        elf_workloads[wkey] = elf_m

    with tempfile.TemporaryDirectory(prefix="dynamis_bench_") as td_str:
        tmp = Path(td_str)

        # 1. Main 6 CPU + 5 Concealed Holdouts
        for group, b_list in [("main_cpu", BENCHMARKS), ("concealed_holdout", HOLDOUTS)]:
            src_root = bench_dir if group == "main_cpu" else hold_dir
            for bi, (bname, bfile) in enumerate(b_list):
                src = src_root / bfile
                meta, elf_m, targets = {}, {}, []
                for cname, cc, flags, is_z in configs:
                    cdir = tmp / bname / cname
                    cdir.mkdir(parents=True, exist_ok=True)
                    obj, exe = cdir / "b.o", cdir / "b.out"
                    t0 = time.perf_counter()
                    subprocess.run([cc, *flags, "-c", str(src), "-o", str(obj)], cwd=str(cdir), check=True, capture_output=True, timeout=60)
                    cs = time.perf_counter() - t0
                    lnk = ["gcc", "-no-pie", str(obj), "-lm", "-o", str(exe)] if is_z else [cc, str(obj), "-lm", "-o", str(exe)]
                    subprocess.run(lnk, cwd=str(cdir), check=True, capture_output=True, timeout=30)
                    sec = sum_obj_sections([obj], exe)
                    elf_m[cname] = sec
                    meta[cname] = {"compile_s": round(cs, 4), "obj_text_bytes": sec["obj_text_bytes"], "binary_sha256": sha256_file(obj)}
                    targets.append((cname, [str(exe)], cdir, None))
                wkey = f"cpu_{bname}" if group == "main_cpu" else bname
                res = run_interleaved(wkey, targets, warmups=warmups, trials=trials, seed=seed + bi * 131 + (5000 if group != "main_cpu" else 0))
                record(wkey, group, meta, elf_m, res)

        # 2. SQLite 3.45.0
        print("[DYN] Building SQLite 3.45.0...", flush=True)
        sql_meta, sql_elf, sql_targets = {}, {}, []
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
            sec = sum_obj_sections([sq_o, sh_o], sbin)
            sql_elf[cname] = sec
            sql_meta[cname] = {"compile_s": round(cs, 4), "obj_text_bytes": sec["obj_text_bytes"], "binary_sha256": sha256_file(sq_o)}
            sql_targets.append((cname, [str(sbin), ":memory:"], sdir, SQL_BENCH_SCRIPT))
        sql_res = run_interleaved("sqlite", sql_targets, warmups=warmups, trials=trials, seed=seed + 7001)
        record("sqlite_3_45_0", "main_upstream", sql_meta, sql_elf, sql_res)

        # 3. Lua 5.4.6
        print("[DYN] Building Lua 5.4.6...", flush=True)
        lua_srcs = sorted(p for p in up_lua.glob("*.c") if p.name != "luac.c")
        lua_script_p = tmp / "lua_bench.lua"
        lua_script_p.write_text(LUA_BENCH_SCRIPT, encoding="utf-8")
        lua_meta, lua_elf, lua_targets = {}, {}, []
        for cname, cc, flags, is_z in configs:
            ldir = tmp / "lua" / cname
            ldir.mkdir(parents=True, exist_ok=True)
            objs, h_combo = [], hashlib.sha256()
            t0 = time.perf_counter()
            for cf in lua_srcs:
                ob = ldir / f"{cf.stem}.o"
                subprocess.run([cc, *flags, "-DLUA_USE_POSIX", f"-I{up_lua}", "-c", str(cf), "-o", str(ob)], cwd=str(ldir), check=True, capture_output=True, timeout=60)
                h_combo.update(ob.read_bytes())
                objs.append(ob)
            cs = time.perf_counter() - t0
            lbin = ldir / "lua"
            lnk = ["gcc", "-no-pie", *[str(o) for o in objs], "-o", str(lbin), "-lm", "-ldl"] if is_z else [cc, *[str(o) for o in objs], "-o", str(lbin), "-lm", "-ldl"]
            subprocess.run(lnk, cwd=str(ldir), check=True, capture_output=True, timeout=60)
            sec = sum_obj_sections(objs, lbin)
            lua_elf[cname] = sec
            lua_meta[cname] = {"compile_s": round(cs, 4), "obj_text_bytes": sec["obj_text_bytes"], "binary_sha256": h_combo.hexdigest()}
            lua_targets.append((cname, [str(lbin), str(lua_script_p)], ldir, None))
        lua_res = run_interleaved("lua", lua_targets, warmups=warmups, trials=trials, seed=seed + 8001)
        record("lua_5_4_6", "main_upstream", lua_meta, lua_elf, lua_res)

        # 4. QuickJS 2024-01-13
        print("[DYN] Building QuickJS 2024-01-13...", flush=True)
        qjs_defs = ["-D_GNU_SOURCE", '-DCONFIG_VERSION="2024-01-13"', "-DCONFIG_BIGNUM", '-DCONFIG_PREFIX="/usr/local"']
        qjs_script_p = tmp / "qjs_bench.js"
        qjs_script_p.write_text(QJS_BENCH_SCRIPT, encoding="utf-8")
        qjs_meta, qjs_elf, qjs_targets = {}, {}, []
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
            all_qobjs = lib_objs + app_objs
            sec = sum_obj_sections(all_qobjs, qbin)
            h_combo = hashlib.sha256()
            for o in all_qobjs:
                h_combo.update(o.read_bytes())
            qjs_elf[cname] = sec
            qjs_meta[cname] = {"compile_s": round(cs, 4), "obj_text_bytes": sec["obj_text_bytes"], "binary_sha256": h_combo.hexdigest()}
            qjs_targets.append((cname, [str(qbin), str(qjs_script_p)], qobj, None))
            print(f"  built qjs/{cname} (pure.text={sec['obj_text_bytes']}B exe={sec['exe_total_bytes']}B {cs:.1f}s)", flush=True)
        qjs_res = run_interleaved("quickjs", qjs_targets, warmups=warmups, trials=trials, seed=seed + 9001)
        record("quickjs_2024_01_13", "main_upstream", qjs_meta, qjs_elf, qjs_res)

        # 5. zlib 1.3.1
        print("[DYN] Building zlib 1.3.1...", flush=True)
        z_src_c = tmp / "zlib_bench.c"
        z_src_c.write_text(ZLIB_BENCH_C, encoding="utf-8")
        zlib_meta, zlib_elf, zlib_targets = {}, {}, []
        for cname, cc, flags, is_z in configs:
            zdir = tmp / "zlib" / cname
            zdir.mkdir(parents=True, exist_ok=True)
            objs, h_combo = [], hashlib.sha256()
            t0 = time.perf_counter()
            for sf in ZLIB_LIB_SRCS:
                ob = zdir / f"{sf}.o"
                subprocess.run([cc, *flags, "-DHAVE_UNISTD_H", f"-I{up_zlib}", "-c", str(up_zlib / sf), "-o", str(ob)], cwd=str(zdir), check=True, capture_output=True, timeout=60)
                objs.append(ob)
                h_combo.update(ob.read_bytes())
            od = zdir / "drv.o"
            subprocess.run([cc, *flags, "-DHAVE_UNISTD_H", f"-I{up_zlib}", "-c", str(z_src_c), "-o", str(od)], cwd=str(zdir), check=True, capture_output=True, timeout=60)
            objs.append(od)
            h_combo.update(od.read_bytes())
            cs = time.perf_counter() - t0
            zbin = zdir / "zbench"
            lnk = ["gcc", "-no-pie", *[str(o) for o in objs], "-o", str(zbin)] if is_z else [cc, *[str(o) for o in objs], "-o", str(zbin)]
            subprocess.run(lnk, cwd=str(zdir), check=True, capture_output=True, timeout=60)
            sec = sum_obj_sections(objs, zbin)
            zlib_elf[cname] = sec
            zlib_meta[cname] = {"compile_s": round(cs, 4), "obj_text_bytes": sec["obj_text_bytes"], "binary_sha256": h_combo.hexdigest()}
            zlib_targets.append((cname, [str(zbin)], zdir, None))
        zlib_res = run_interleaved("zlib", zlib_targets, warmups=warmups, trials=trials, seed=seed + 10001)
        record("zlib_1_3_1", "main_upstream", zlib_meta, zlib_elf, zlib_res)

        # 6. cJSON 1.7.18
        print("[DYN] Building cJSON 1.7.18...", flush=True)
        cj_src_c = tmp / "cjson_bench.c"
        cj_src_c.write_text(CJSON_BENCH_C, encoding="utf-8")
        cjson_meta, cjson_elf, cjson_targets = {}, {}, []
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
            sec = sum_obj_sections([o1, o2], cbin)
            cjson_elf[cname] = sec
            cjson_meta[cname] = {"compile_s": round(cs, 4), "obj_text_bytes": sec["obj_text_bytes"], "binary_sha256": hashlib.sha256(o1.read_bytes() + o2.read_bytes()).hexdigest()}
            cjson_targets.append((cname, [str(cbin)], cdir, None))
        cjson_res = run_interleaved("cjson", cjson_targets, warmups=warmups, trials=trials, seed=seed + 11001)
        record("cjson_1_7_18", "main_upstream", cjson_meta, cjson_elf, cjson_res)

    apply_holm_to_ablation(workloads_raw)
    apply_holm_to_ablation(workloads_sum)

    main_keys = [k for k, v in workloads_sum.items() if v["group"] != "concealed_holdout"]
    hold_keys = [k for k, v in workloads_sum.items() if v["group"] == "concealed_holdout"]
    all_keys = list(workloads_sum.keys())

    def calc_agg(keys: list[str]) -> dict:
        out = {}
        for cname, _, _, _ in configs:
            tot_med = sum(workloads_sum[k]["configs"][cname]["runtime"]["median_ms"] for k in keys)
            tot_txt = sum(elf_workloads[k][cname]["obj_text_bytes"] for k in keys)
            gmean_gcc = math.exp(sum(math.log(max(1e-6, workloads_sum[k]["configs"][cname]["ratio_vs_gcc_O2"])) for k in keys) / len(keys))
            out[cname] = {
                "total_median_ms": round(tot_med, 3),
                "total_pure_obj_text_bytes": tot_txt,
                "geomean_vs_gcc_O2": round(gmean_gcc, 4),
            }
        return out

    agg_main11 = calc_agg(main_keys)
    agg_hold5 = calc_agg(hold_keys)
    agg_all16 = calc_agg(all_keys)

    elf_agg = {}
    for cname, _, _, _ in configs:
        elf_agg[cname] = {
            "main11_obj_text_bytes": sum(elf_workloads[k][cname]["obj_text_bytes"] for k in main_keys),
            "main11_obj_rodata_bytes": sum(elf_workloads[k][cname]["obj_rodata_bytes"] for k in main_keys),
            "main11_obj_data_bytes": sum(elf_workloads[k][cname]["obj_data_bytes"] for k in main_keys),
            "main11_exe_total_bytes": sum(elf_workloads[k][cname]["exe_total_bytes"] for k in main_keys),
            "all16_obj_text_bytes": sum(elf_workloads[k][cname]["obj_text_bytes"] for k in all_keys),
        }

    CAP_EV.mkdir(parents=True, exist_ok=True)
    OUT_SUMMARY.parent.mkdir(parents=True, exist_ok=True)

    raw_doc = {
        "gate": "D04_FRESH_RAW_BENCHMARKS",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_autopistia_sha256": sha256_file(ZCC_AUTO),
        "zcc_kratos_sha256": sha256_file(ZCC_KRATOS),
        "zcc_dynamis_sha256": sha256_file(ZCC_DYN),
        "trials_per_workload": trials,
        "warmups": warmups,
        "aggregates_main11": agg_main11,
        "aggregates_holdout5": agg_hold5,
        "aggregates_all16": agg_all16,
        "workloads": workloads_raw,
        "elapsed_s": round(time.monotonic() - t_start, 2),
        "verdict": "PASS",
    }
    OUT_RAW.write_text(json.dumps(raw_doc, indent=2) + "\n")

    elf_doc = {
        "gate": "D05_ELF_SECTION_SIZES",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "measurement_method": "readelf -S -W (pure ELF .text/.rodata/.data/.bss separated from Berkeley size & exe bytes)",
        "aggregates": elf_agg,
        "workloads": elf_workloads,
        "verdict": "PASS",
    }
    OUT_ELF.write_text(json.dumps(elf_doc, indent=2) + "\n")

    sum_doc = {
        "gate": "DYNAMIS_BENCH_SUMMARY",
        "generated_utc": raw_doc["generated_utc"],
        "zcc_kratos_sha256": raw_doc["zcc_kratos_sha256"],
        "zcc_dynamis_sha256": raw_doc["zcc_dynamis_sha256"],
        "raw_samples_capsule_sha256": sha256_file(OUT_RAW),
        "elf_sections_capsule_sha256": sha256_file(OUT_ELF),
        "trials_per_workload": trials,
        "aggregates_main11": agg_main11,
        "aggregates_holdout5": agg_hold5,
        "aggregates_all16": agg_all16,
        "elf_aggregates": elf_agg,
        "workloads": workloads_sum,
        "elapsed_s": raw_doc["elapsed_s"],
        "verdict": "PASS",
    }
    OUT_SUMMARY.write_text(json.dumps(sum_doc, indent=2) + "\n")

    print("\n=== DYNAMIS MAIN-11 AGGREGATE ===", flush=True)
    for cname, a in agg_main11.items():
        print(f"  {cname:28s}: total={a['total_median_ms']:8.3f}ms  .text={a['total_pure_obj_text_bytes']:8d}B  gmean={a['geomean_vs_gcc_O2']:.4f}x", flush=True)
    print("\n=== DYNAMIS CONCEALED-5 HOLDOUT AGGREGATE ===", flush=True)
    for cname, a in agg_hold5.items():
        print(f"  {cname:28s}: total={a['total_median_ms']:8.3f}ms  .text={a['total_pure_obj_text_bytes']:8d}B  gmean={a['geomean_vs_gcc_O2']:.4f}x", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
