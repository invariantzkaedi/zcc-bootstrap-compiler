#!/usr/bin/env python3
"""
ZKAEDI SYNERGEIA OMEGA — Phase II Complete Factorial Tournament (S04-S09 + Bonus 4 & 6):
  - 32 ZCC -O2 configurations (mask = 0..31 across sib_fold, r10_pushpop, setcc_fuse, ext_elim, loop_inc)
  - 7 Controls: orthotes_O2 (/mnt/d/zcc-orthotes-wt/zcc -O2), gcc_{O0,O2,Os}, clang_{O0,O2,Os}
  - All 11 Workloads: 6 CPU microbenchmarks + SQLite 3.45.0, Lua 5.4.6, QuickJS 2024-01-13, zlib 1.3.1, cJSON 1.7.18
  - 3 warmups + 30 Fisher-Yates randomized paired trials per workload:
      32 x 11 x 30 = 10,560 candidate measured executions (+ 1,056 warmups = 11,616 candidate runs, plus controls)
  - Deduplicates byte-identical compiled candidate binaries for attribution while preserving full scheduled executions
  - Computes 31 nonempty Walsh-Hadamard factorial effects (runtime & .text), paired bootstrap 95% CIs (2,000 resamples),
    Pareto frontiers (runtime, size, compile-cost), drift/interference telemetry, and inst-down/runtime-up detectors.
  - Emits:
      evidence/synergeia_omega/S04_S09_FACTORIAL_TOURNAMENT.json
      evidence/synergeia_omega/S06_RAW_TRIALS.json
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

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
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path("/mnt/d/zcc-synergeia-wt")
ZCC_CUR = ROOT / "zcc"
ZCC_ORTH = Path("/mnt/d/zcc-orthotes-wt/zcc")
EV_DIR = ROOT / "evidence" / "synergeia_omega"

TOGGLE_NAMES = ["sib_fold", "r10_pushpop", "setcc_fuse", "ext_elim", "loop_inc"]
POS_FLAGS = ["-fsib-fold", "-fr10-pushpop", "-fsetcc-fuse", "-fext-elim", "-floop-inc"]
NEG_FLAGS = ["-fno-sib-fold", "-fno-r10-pushpop", "-fno-setcc-fuse", "-fno-ext-elim", "-fno-loop-inc"]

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
        "{\"engine\":\"ZKAEDI_HYPERTACHYS\",\"ver\":99,\"pi\":3.14159265,"
        "\"flags\":[true,false,null,1,2,3],\"gates\":[{\"id\":\"H01\"},{\"id\":\"H12\"}]}";
    uint64_t acc = 0;
    for (int i = 0; i < 2000; i++) {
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


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for ch in iter(lambda: f.read(65536), b""):
            h.update(ch)
    return h.hexdigest()


def elf_text_size(path: Path) -> int:
    r = subprocess.run(["readelf", "-S", "-W", str(path)], capture_output=True, text=True, check=True, timeout=15)
    total = 0
    for line in r.stdout.splitlines():
        parts = line.split()
        for i, tok in enumerate(parts):
            if (tok == ".text" or tok.startswith(".text.")) and i + 4 < len(parts) and parts[i + 1] == "PROGBITS":
                total += int(parts[i + 4], 16)
                break
    return total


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
    return {
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "cpu_model": model,
        "logical_cpus": os.cpu_count(),
        "cpu_mhz_mean": round(statistics.mean(mhzs), 1) if mhzs else None,
        "loadavg": loadavg,
    }


def mask_name(mask: int) -> str:
    return f"m{mask:02d}"


def mask_flags(mask: int) -> list[str]:
    return [POS_FLAGS[i] if ((mask >> i) & 1) else NEG_FLAGS[i] for i in range(5)]


def mask_dict(mask: int) -> dict[str, bool]:
    return {TOGGLE_NAMES[i]: bool((mask >> i) & 1) for i in range(5)}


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
    s = sorted(samples_ms)
    n = len(s)
    med = statistics.median(samples_ms)
    mad = statistics.median([abs(x - med) for x in samples_ms])
    mean_v = statistics.mean(samples_ms)
    sd = statistics.stdev(samples_ms) if n > 1 else 0.0
    p95_idx = min(n - 1, int(math.ceil(0.95 * (n - 1))))
    return {
        "n": n,
        "min_ms": round(s[0], 3),
        "median_ms": round(med, 3),
        "p95_ms": round(s[p95_idx], 3),
        "mad_ms": round(mad, 3),
        "mean_ms": round(mean_v, 3),
        "max_ms": round(s[-1], 3),
        "stdev_ms": round(sd, 3),
        "drift_slope_ms_per_trial": round(linear_slope(samples_ms), 4),
    }


def paired_bootstrap_ci(vals: list[float], ref_vals: list[float], n_boot: int = 2000, seed: int = 7777) -> dict:
    """Paired bootstrap 95% CI on median difference (vals - ref_vals) and percent delta across paired randomized trials."""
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
    sig = "FASTER_SIG" if hi < 0.0 else ("SLOWER_SIG" if lo > 0.0 else "INCONCLUSIVE")
    return {
        "paired_median_diff_ms": round(obs_med_diff, 4),
        "ci95_low_ms": round(lo, 4),
        "ci95_high_ms": round(hi, 4),
        "pct_vs_ref": round(pct, 3),
        "significance": sig,
    }


def measure_one_exec_rss(cmd: list[str], cwd: Path | None, stdin_text: str | None) -> tuple[str, float, int]:
    t0 = time.perf_counter()
    if Path("/usr/bin/time").is_file():
        with tempfile.NamedTemporaryFile("r+", delete=True, prefix="syn_rss_") as rf:
            full = ["/usr/bin/time", "-o", rf.name, "-f", "%M"] + cmd
            p = subprocess.run(full, cwd=str(cwd) if cwd else None, input=stdin_text, capture_output=True, text=True, timeout=90)
            dt = (time.perf_counter() - t0) * 1000.0
            if p.returncode != 0:
                raise RuntimeError(f"Execution failed rc={p.returncode}: {cmd}\n{p.stderr}")
            try:
                rss = int(Path(rf.name).read_text().strip().splitlines()[-1])
            except Exception:
                rss = 0
            return p.stdout.strip(), dt, rss
    p = subprocess.run(cmd, cwd=str(cwd) if cwd else None, input=stdin_text, capture_output=True, text=True, timeout=90)
    dt = (time.perf_counter() - t0) * 1000.0
    if p.returncode != 0:
        raise RuntimeError(f"Execution failed rc={p.returncode}: {cmd}\n{p.stderr}")
    return p.stdout.strip(), dt, 0


def run_interleaved_full(
    suite_name: str,
    targets: list[tuple[str, list[str], Path | None, str | None]],
    warmups: int = 3,
    trials: int = 30,
    seed: int = 20261216,
) -> dict:
    ref_out = None
    rss_map: dict[str, int] = {}
    samples: dict[str, list[float]] = {name: [] for name, _, _, _ in targets}
    trial_orders: list[list[str]] = []

    # Warmup 0: consensus + peak RSS
    for cname, cmd, cwd, sin in targets:
        out, _, rss = measure_one_exec_rss(cmd, cwd, sin)
        if ref_out is None:
            ref_out = out
        elif out != ref_out:
            raise RuntimeError(f"Consensus mismatch in {suite_name}/{cname}: {out!r} != {ref_out!r}")
        rss_map[cname] = rss

    for _ in range(max(0, warmups - 1)):
        for cname, cmd, cwd, sin in targets:
            p = subprocess.run(cmd, cwd=str(cwd) if cwd else None, input=sin, capture_output=True, text=True, timeout=90)
            if p.returncode != 0 or p.stdout.strip() != ref_out:
                raise RuntimeError(f"Warmup mismatch in {suite_name}/{cname}")

    rng = random.Random(seed)
    order = list(targets)
    last_beat = time.time()
    for t in range(trials):
        rng.shuffle(order)
        trial_orders.append([nm for nm, _, _, _ in order])
        for cname, cmd, cwd, sin in order:
            t0 = time.perf_counter()
            p = subprocess.run(cmd, cwd=str(cwd) if cwd else None, input=sin, capture_output=True, text=True, timeout=90)
            dt = (time.perf_counter() - t0) * 1000.0
            if p.returncode != 0 or p.stdout.strip() != ref_out:
                raise RuntimeError(f"Measured mismatch in {suite_name}/{cname} trial {t}")
            samples[cname].append(dt)
        now = time.time()
        if now - last_beat >= 25.0 or (t + 1) == trials:
            print(f"  [{suite_name}] trial {t + 1}/{trials} (configs={len(targets)})", flush=True)
            last_beat = now

    return {
        "checksum": ref_out,
        "rss_kib": rss_map,
        "samples": samples,
        "trial_orders": trial_orders,
        "stats": {cname: compute_stats(samples[cname]) for cname, _, _, _ in targets},
    }


def walsh_factorial_effects(values_by_mask: list[float]) -> list[dict]:
    """Compute all 31 nonempty main and k-way factorial effects from 32 configs (0..31)."""
    effects = []
    for eff_mask in range(1, 32):
        # Effect = mean(val where popcount(cfg & eff_mask) has odd 1s? Wait: standard -1/+1 Yates contrast)
        # In -1 (off) / +1 (on) encoding:
        # Factor contrast for subset S: mean over all 32 configs of (prod_{i in S} s_i(cfg)) * y(cfg) * 2
        # For main effect (|S|=1): mean(on) - mean(off).
        # For 2-way (|S|=2): (T(1,1) - T(1,0) - T(0,1) + T(0,0)) / 2 or interaction I(A,B) = T(A,B) - T(A) - T(B) + T(0).
        pos = []
        neg = []
        for cfg in range(32):
            bits_on = bin(cfg & eff_mask).count("1")
            if (len([b for b in range(5) if (eff_mask >> b) & 1]) - bits_on) % 2 == 0:
                pos.append(values_by_mask[cfg])
            else:
                neg.append(values_by_mask[cfg])
        contrast = statistics.mean(pos) - statistics.mean(neg)
        involved = [TOGGLE_NAMES[i] for i in range(5) if (eff_mask >> i) & 1]
        effects.append({
            "effect_mask": eff_mask,
            "order": len(involved),
            "terms": involved,
            "contrast": round(contrast, 4),
        })
    return effects


def additive_pairwise_interactions(values_by_mask: list[float]) -> list[dict]:
    """Exact additive interaction I(A,B) = T(A,B) - T(A) - T(B) + T(0) for all 10 pairs."""
    pairs = []
    t0 = values_by_mask[0]
    for i in range(5):
        for j in range(i + 1, 5):
            ta = values_by_mask[1 << i]
            tb = values_by_mask[1 << j]
            tab = values_by_mask[(1 << i) | (1 << j)]
            iab = tab - ta - tb + t0
            pairs.append({
                "pair": f"{TOGGLE_NAMES[i]}+{TOGGLE_NAMES[j]}",
                "t_0": round(t0, 4),
                "t_a": round(ta, 4),
                "t_b": round(tb, 4),
                "t_ab": round(tab, 4),
                "I_ab": round(iab, 4),
            })
    return pairs


def pareto_frontier(points: list[dict], keys: list[str]) -> list[str]:
    """Return config ids not dominated on minimization of all keys."""
    front = []
    for p in points:
        dominated = False
        for q in points:
            if q["config"] == p["config"]:
                continue
            if all(q[k] <= p[k] for k in keys) and any(q[k] < p[k] for k in keys):
                dominated = True
                break
        if not dominated:
            front.append(p["config"])
    return front


def main() -> int:
    EV_DIR.mkdir(parents=True, exist_ok=True)
    trials = 30
    warmups = 3
    seed = 20261216

    # All 32 factorial configs + 7 controls = 39 configs per workload
    all_configs: list[tuple[str, str, list[str], int | None]] = []
    for m in range(32):
        all_configs.append((mask_name(m), str(ZCC_CUR), ["-O2", *mask_flags(m)], m))
    all_configs.append(("orthotes_O2", str(ZCC_ORTH), ["-O2"], None))
    for cc_name, cc_bin in (("gcc", "gcc"), ("clang", "clang")):
        for opt in ("-O0", "-O2", "-Os"):
            all_configs.append((f"{cc_name}_{opt.lstrip('-')}", cc_bin, [opt, "-fno-asynchronous-unwind-tables"], None))

    up_lua = ROOT / "third_party" / "upstream_deps" / "lua-5.4.6" / "src"
    up_sql = ROOT / "third_party" / "upstream_deps" / "sqlite-amalgamation-3450000"
    up_qjs = ROOT / "third_party" / "upstream_deps" / "quickjs-2024-01-13"
    up_zlib = ROOT / "third_party" / "upstream_deps" / "zlib-1.3.1"
    up_cjson = ROOT / "third_party" / "upstream_deps" / "cJSON-1.7.18"
    bench_dir = ROOT / "tests" / "benchmarks"

    tel_before = read_cpu_telemetry()
    print(f"[SYNERGEIA] Starting 32x11x30 tournament (+7 controls = {len(all_configs)} configs/workload)...", flush=True)

    raw_records: dict[str, dict] = {}
    summary_workloads: dict[str, dict] = {}
    dedup_stats: dict[str, dict] = {}

    ckpt_dir = EV_DIR / "_ckpt"
    ckpt_dir.mkdir(parents=True, exist_ok=True)

    def try_load_ckpt(wkey: str) -> bool:
        cp = ckpt_dir / f"{wkey}.json"
        if not cp.is_file():
            return False
        data = json.loads(cp.read_text(encoding="utf-8"))
        summary_workloads[wkey] = data["summary"]
        raw_records[wkey] = data["raw"]
        dedup_stats[wkey] = data["dedup"]
        print(f"[SYNERGEIA] Resumed checkpoint for {wkey}.", flush=True)
        return True

    def record_workload(wkey: str, meta: dict, res: dict):
        # Compute deduplication classes across 32 candidates
        sha_groups: dict[str, list[str]] = {}
        for cname, info in meta.items():
            if info.get("mask") is not None:
                sha_groups.setdefault(info["binary_sha256"], []).append(cname)
        dedup_stats[wkey] = {
            "total_candidates": 32,
            "unique_binary_sha256": len(sha_groups),
            "classes": sha_groups,
        }
        # Paired bootstrap CIs vs m00 and m31
        ref0 = res["samples"]["m00"]
        ref31 = res["samples"]["m31"]
        for cname in meta:
            meta[cname]["peak_rss_kib"] = res["rss_kib"][cname]
            meta[cname]["runtime"] = res["stats"][cname]
            if meta[cname].get("mask") is not None or cname == "orthotes_O2":
                dseed = sum((idx + 1) * ord(ch) for idx, ch in enumerate(cname))
                meta[cname]["vs_m00"] = paired_bootstrap_ci(res["samples"][cname], ref0, seed=1001 + (dseed % 10000))
                meta[cname]["vs_m31"] = paired_bootstrap_ci(res["samples"][cname], ref31, seed=2001 + (dseed % 10000))
        summary_workloads[wkey] = {"checksum": res["checksum"], "dedup": dedup_stats[wkey], "configs": meta}
        raw_records[wkey] = {
            "checksum": res["checksum"],
            "trial_orders": res["trial_orders"],
            "samples_ms": res["samples"],
        }
        (ckpt_dir / f"{wkey}.json").write_text(
            json.dumps({"summary": summary_workloads[wkey], "raw": raw_records[wkey], "dedup": dedup_stats[wkey]}),
            encoding="utf-8",
        )

    with tempfile.TemporaryDirectory(prefix="syn_tourn_") as td:
        tmp = Path(td)

        # 1. Six CPU benchmarks
        for bi, (bname, bfile) in enumerate(BENCHMARKS):
            if try_load_ckpt(f"cpu_{bname}"):
                continue
            src = bench_dir / bfile
            meta = {}
            targets = []
            for cname, cc, flags, m in all_configs:
                is_z = (m is not None or cname == "orthotes_O2")
                cdir = tmp / "cpu" / bname / cname
                cdir.mkdir(parents=True, exist_ok=True)
                obj = cdir / "b.o"
                exe = cdir / "b.out"
                t0 = time.perf_counter()
                subprocess.run([cc, *flags, "-c", str(src), "-o", str(obj)], cwd=str(cdir), check=True, capture_output=True, timeout=60)
                comp_s = time.perf_counter() - t0
                lnk = ["gcc", "-no-pie", str(obj), "-lm", "-o", str(exe)] if is_z else [cc, str(obj), "-lm", "-o", str(exe)]
                subprocess.run(lnk, cwd=str(cdir), check=True, capture_output=True, timeout=60)
                meta[cname] = {
                    "mask": m,
                    "compile_s": round(comp_s, 4),
                    "obj_text_bytes": elf_text_size(obj),
                    "binary_sha256": sha256_file(obj),
                }
                targets.append((cname, [str(exe)], cdir, None))
            res = run_interleaved_full(f"cpu:{bname}", targets, warmups=warmups, trials=trials, seed=seed + bi * 1009)
            record_workload(f"cpu_{bname}", meta, res)

        # 2. SQLite 3.45.0
        if not try_load_ckpt("sqlite_3_45_0"):
            print("[SYNERGEIA] Building SQLite 3.45.0 across 39 configs...", flush=True)
            sql_meta = {}
            sql_targets = []
            for cname, cc, flags, m in all_configs:
                is_z = (m is not None or cname == "orthotes_O2")
                sdir = tmp / "sqlite" / cname
                sdir.mkdir(parents=True, exist_ok=True)
                sq_o, sh_o, sbin = sdir / "sqlite3.o", sdir / "shell.o", sdir / "sqlite3"
                defs = ["-DSQLITE_THREADSAFE=1", f"-I{up_sql}"]
                t0 = time.perf_counter()
                subprocess.run([cc, *flags, *defs, "-c", str(up_sql / "sqlite3.c"), "-o", str(sq_o)], cwd=str(sdir), check=True, capture_output=True, timeout=180)
                subprocess.run([cc, *flags, *defs, "-c", str(up_sql / "shell.c"), "-o", str(sh_o)], cwd=str(sdir), check=True, capture_output=True, timeout=120)
                comp_s = time.perf_counter() - t0
                lnk = ["gcc", "-no-pie", str(sq_o), str(sh_o), "-o", str(sbin), "-lpthread", "-ldl", "-lm"] if is_z else [cc, str(sq_o), str(sh_o), "-o", str(sbin), "-lpthread", "-ldl", "-lm"]
                subprocess.run(lnk, cwd=str(sdir), check=True, capture_output=True, timeout=60)
                sql_meta[cname] = {
                    "mask": m,
                    "compile_s": round(comp_s, 4),
                    "obj_text_bytes": elf_text_size(sq_o) + elf_text_size(sh_o),
                    "binary_sha256": sha256_file(sq_o),
                }
                sql_targets.append((cname, [str(sbin), ":memory:"], sdir, SQL_BENCH_SCRIPT))
            sql_res = run_interleaved_full("sqlite", sql_targets, warmups=warmups, trials=trials, seed=seed + 7001)
            record_workload("sqlite_3_45_0", sql_meta, sql_res)

        # 3. Lua 5.4.6
        if not try_load_ckpt("lua_5_4_6"):
            print("[SYNERGEIA] Building Lua 5.4.6 across 39 configs...", flush=True)
            lua_srcs = sorted(p for p in up_lua.glob("*.c") if p.name != "luac.c")
            lua_script_p = tmp / "lua_bench.lua"
            lua_script_p.write_text(LUA_BENCH_SCRIPT, encoding="utf-8")
            lua_meta = {}
            lua_targets = []
            for cname, cc, flags, m in all_configs:
                is_z = (m is not None or cname == "orthotes_O2")
                ldir = tmp / "lua" / cname
                ldir.mkdir(parents=True, exist_ok=True)
                objs = []
                tot_text = 0
                h_combo = hashlib.sha256()
                t0 = time.perf_counter()
                for cf in lua_srcs:
                    ob = ldir / f"{cf.stem}.o"
                    subprocess.run([cc, *flags, "-DLUA_USE_POSIX", f"-I{up_lua}", "-c", str(cf), "-o", str(ob)], cwd=str(ldir), check=True, capture_output=True, timeout=60)
                    tot_text += elf_text_size(ob)
                    h_combo.update(ob.read_bytes())
                    objs.append(str(ob))
                comp_s = time.perf_counter() - t0
                lbin = ldir / "lua"
                lnk = ["gcc", "-no-pie", *objs, "-o", str(lbin), "-lm", "-ldl"] if is_z else [cc, *objs, "-o", str(lbin), "-lm", "-ldl"]
                subprocess.run(lnk, cwd=str(ldir), check=True, capture_output=True, timeout=60)
                lua_meta[cname] = {"mask": m, "compile_s": round(comp_s, 4), "obj_text_bytes": tot_text, "binary_sha256": h_combo.hexdigest()}
                lua_targets.append((cname, [str(lbin), str(lua_script_p)], ldir, None))
            lua_res = run_interleaved_full("lua", lua_targets, warmups=warmups, trials=trials, seed=seed + 8001)
            record_workload("lua_5_4_6", lua_meta, lua_res)

        # 4. QuickJS 2024-01-13
        if not try_load_ckpt("quickjs_2024_01_13"):
            print("[SYNERGEIA] Building QuickJS 2024-01-13 across 39 configs...", flush=True)
            qjs_defs = ["-D_GNU_SOURCE", '-DCONFIG_VERSION="2024-01-13"', "-DCONFIG_BIGNUM", '-DCONFIG_PREFIX="/usr/local"']
            qjs_script_p = tmp / "qjs_bench.js"
            qjs_script_p.write_text(QJS_BENCH_SCRIPT, encoding="utf-8")
            qjs_meta = {}
            qjs_targets = []
            for cname, cc, flags, m in all_configs:
                is_z = (m is not None or cname == "orthotes_O2")
                qdir = tmp / "qjs" / cname
                qobj = qdir / "obj"
                qsrc = qdir / "src"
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
                comp_s = time.perf_counter() - t0
                qbin = qobj / "qjs"
                subprocess.run([*lnk, *(str(o) for o in app_objs), *(str(o) for o in lib_objs), "-o", str(qbin), "-lm", "-ldl", "-lpthread"], cwd=str(qobj), check=True, capture_output=True, timeout=60)
                tot_text = sum(elf_text_size(o) for o in (lib_objs + app_objs))
                h_combo = hashlib.sha256()
                for o in (lib_objs + app_objs):
                    h_combo.update(o.read_bytes())
                qjs_meta[cname] = {"mask": m, "compile_s": round(comp_s, 4), "obj_text_bytes": tot_text, "binary_sha256": h_combo.hexdigest()}
                qjs_targets.append((cname, [str(qbin), str(qjs_script_p)], qobj, None))
            qjs_res = run_interleaved_full("quickjs", qjs_targets, warmups=warmups, trials=trials, seed=seed + 9001)
            record_workload("quickjs_2024_01_13", qjs_meta, qjs_res)

        # 5. zlib 1.3.1
        if not try_load_ckpt("zlib_1_3_1"):
            print("[SYNERGEIA] Building zlib 1.3.1 across 39 configs...", flush=True)
            z_src_c = tmp / "zlib_bench.c"
            z_src_c.write_text(ZLIB_BENCH_C, encoding="utf-8")
            zlib_meta = {}
            zlib_targets = []
            for cname, cc, flags, m in all_configs:
                is_z = (m is not None or cname == "orthotes_O2")
                zdir = tmp / "zlib" / cname
                zdir.mkdir(parents=True, exist_ok=True)
                t0 = time.perf_counter()
                objs = []
                tot_text = 0
                h_combo = hashlib.sha256()
                for sf in ZLIB_LIB_SRCS:
                    o = zdir / f"{sf}.o"
                    subprocess.run([cc, *flags, "-DHAVE_UNISTD_H", f"-I{up_zlib}", "-c", str(up_zlib / sf), "-o", str(o)], cwd=str(zdir), check=True, capture_output=True, timeout=60)
                    objs.append(str(o))
                    tot_text += elf_text_size(o)
                    h_combo.update(o.read_bytes())
                od = zdir / "drv.o"
                subprocess.run([cc, *flags, "-DHAVE_UNISTD_H", f"-I{up_zlib}", "-c", str(z_src_c), "-o", str(od)], cwd=str(zdir), check=True, capture_output=True, timeout=60)
                objs.append(str(od))
                tot_text += elf_text_size(od)
                h_combo.update(od.read_bytes())
                comp_s = time.perf_counter() - t0
                zbin = zdir / "zbench"
                lnk = ["gcc", "-no-pie", *objs, "-o", str(zbin)] if is_z else [cc, *objs, "-o", str(zbin)]
                subprocess.run(lnk, cwd=str(zdir), check=True, capture_output=True, timeout=60)
                zlib_meta[cname] = {"mask": m, "compile_s": round(comp_s, 4), "obj_text_bytes": tot_text, "binary_sha256": h_combo.hexdigest()}
                zlib_targets.append((cname, [str(zbin)], zdir, None))
            zlib_res = run_interleaved_full("zlib", zlib_targets, warmups=warmups, trials=trials, seed=seed + 10001)
            record_workload("zlib_1_3_1", zlib_meta, zlib_res)

        # 6. cJSON 1.7.18
        if not try_load_ckpt("cjson_1_7_18"):
            print("[SYNERGEIA] Building cJSON 1.7.18 across 39 configs...", flush=True)
            cj_src_c = tmp / "cjson_bench.c"
            cj_src_c.write_text(CJSON_BENCH_C, encoding="utf-8")
            cjson_meta = {}
            cjson_targets = []
            for cname, cc, flags, m in all_configs:
                is_z = (m is not None or cname == "orthotes_O2")
                cdir = tmp / "cjson" / cname
                cdir.mkdir(parents=True, exist_ok=True)
                o1, o2 = cdir / "cJSON.o", cdir / "drv.o"
                t0 = time.perf_counter()
                subprocess.run([cc, *flags, f"-I{up_cjson}", "-c", str(up_cjson / "cJSON.c"), "-o", str(o1)], cwd=str(cdir), check=True, capture_output=True, timeout=60)
                subprocess.run([cc, *flags, f"-I{up_cjson}", "-c", str(cj_src_c), "-o", str(o2)], cwd=str(cdir), check=True, capture_output=True, timeout=60)
                comp_s = time.perf_counter() - t0
                cbin = cdir / "cjbench"
                lnk = ["gcc", "-no-pie", str(o1), str(o2), "-lm", "-o", str(cbin)] if is_z else [cc, str(o1), str(o2), "-lm", "-o", str(cbin)]
                subprocess.run(lnk, cwd=str(cdir), check=True, capture_output=True, timeout=60)
                cjson_meta[cname] = {
                    "mask": m,
                    "compile_s": round(comp_s, 4),
                    "obj_text_bytes": elf_text_size(o1) + elf_text_size(o2),
                    "binary_sha256": hashlib.sha256(o1.read_bytes() + o2.read_bytes()).hexdigest(),
                }
                cjson_targets.append((cname, [str(cbin)], cdir, None))
            cjson_res = run_interleaved_full("cjson", cjson_targets, warmups=warmups, trials=trials, seed=seed + 11001)
            record_workload("cjson_1_7_18", cjson_meta, cjson_res)

    tel_after = read_cpu_telemetry()

    # Aggregates across all 11 workloads + 31 Walsh-Hadamard effects + Pareto + Bonus 4 detector
    all_wkeys = list(summary_workloads.keys())
    cpu_wkeys = [f"cpu_{b}" for b, _ in BENCHMARKS]
    app_wkeys = ["sqlite_3_45_0", "lua_5_4_6", "quickjs_2024_01_13", "zlib_1_3_1", "cjson_1_7_18"]

    agg_rows = []
    agg_map = {}
    for cname, _, _, m in all_configs:
        cpu_ms = [sum(raw_records[w]["samples_ms"][cname][t] for w in cpu_wkeys) for t in range(trials)]
        app_ms = [sum(raw_records[w]["samples_ms"][cname][t] for w in app_wkeys) for t in range(trials)]
        tot_ms = [cpu_ms[t] + app_ms[t] for t in range(trials)]
        tot_text = sum(summary_workloads[w]["configs"][cname]["obj_text_bytes"] for w in all_wkeys)
        cpu_text = sum(summary_workloads[w]["configs"][cname]["obj_text_bytes"] for w in cpu_wkeys)
        tot_comp = sum(summary_workloads[w]["configs"][cname]["compile_s"] for w in all_wkeys)
        # Normalized geomean relative to m00 medians
        gm_ratio = math.exp(sum(
            math.log(max(1e-6, summary_workloads[w]["configs"][cname]["runtime"]["median_ms"] / summary_workloads[w]["configs"]["m00"]["runtime"]["median_ms"]))
            for w in all_wkeys
        ) / len(all_wkeys))
        row = {
            "config": cname,
            "mask": m,
            "toggles": mask_dict(m) if m is not None else None,
            "cpu_median_sum_ms": round(statistics.median(cpu_ms), 3),
            "app_median_sum_ms": round(statistics.median(app_ms), 3),
            "all11_median_sum_ms": round(statistics.median(tot_ms), 3),
            "geomean_vs_m00": round(gm_ratio, 5),
            "cpu_text_bytes": cpu_text,
            "all11_text_bytes": tot_text,
            "total_compile_s": round(tot_comp, 3),
            "_tot_ms_samples": tot_ms,
            "_cpu_ms_samples": cpu_ms,
        }
        agg_map[cname] = row
        agg_rows.append(row)

    ref0_tot = agg_map["m00"]["_tot_ms_samples"]
    ref31_tot = agg_map["m31"]["_tot_ms_samples"]
    ref0_cpu = agg_map["m00"]["_cpu_ms_samples"]
    ref31_cpu = agg_map["m31"]["_cpu_ms_samples"]
    for row in agg_rows:
        if row["mask"] is not None or row["config"] == "orthotes_O2":
            row["all11_vs_m00"] = paired_bootstrap_ci(row["_tot_ms_samples"], ref0_tot, seed=3001 + (row["mask"] or 99))
            row["all11_vs_m31"] = paired_bootstrap_ci(row["_tot_ms_samples"], ref31_tot, seed=4001 + (row["mask"] or 99))
            row["cpu_vs_m00"] = paired_bootstrap_ci(row["_cpu_ms_samples"], ref0_cpu, seed=5001 + (row["mask"] or 99))
            row["cpu_vs_m31"] = paired_bootstrap_ci(row["_cpu_ms_samples"], ref31_cpu, seed=6001 + (row["mask"] or 99))
        del row["_tot_ms_samples"]
        del row["_cpu_ms_samples"]

    cand_rows = [r for r in agg_rows if r["mask"] is not None]
    cand_by_mask = sorted(cand_rows, key=lambda r: r["mask"])
    factorial_effects = {
        "all11_runtime_ms": walsh_factorial_effects([r["all11_median_sum_ms"] for r in cand_by_mask]),
        "cpu_runtime_ms": walsh_factorial_effects([r["cpu_median_sum_ms"] for r in cand_by_mask]),
        "quickjs_runtime_ms": walsh_factorial_effects([summary_workloads["quickjs_2024_01_13"]["configs"][mask_name(m)]["runtime"]["median_ms"] for m in range(32)]),
        "zlib_runtime_ms": walsh_factorial_effects([summary_workloads["zlib_1_3_1"]["configs"][mask_name(m)]["runtime"]["median_ms"] for m in range(32)]),
        "all11_text_bytes": walsh_factorial_effects([float(r["all11_text_bytes"]) for r in cand_by_mask]),
        "pairwise_additive_all11_ms": additive_pairwise_interactions([r["all11_median_sum_ms"] for r in cand_by_mask]),
        "pairwise_additive_quickjs_ms": additive_pairwise_interactions([summary_workloads["quickjs_2024_01_13"]["configs"][mask_name(m)]["runtime"]["median_ms"] for m in range(32)]),
        "pairwise_additive_zlib_ms": additive_pairwise_interactions([summary_workloads["zlib_1_3_1"]["configs"][mask_name(m)]["runtime"]["median_ms"] for m in range(32)]),
    }

    pareto_rt_size = pareto_frontier(cand_rows, ["all11_median_sum_ms", "all11_text_bytes"])
    pareto_rt_size_comp = pareto_frontier(cand_rows, ["all11_median_sum_ms", "all11_text_bytes", "total_compile_s"])
    pareto_geomean_size = pareto_frontier(cand_rows, ["geomean_vs_m00", "all11_text_bytes"])

    # Bonus Challenge 4: transformations/configs where .text bytes < m00 while runtime > m00 (per workload & aggregate)
    smaller_but_slower = []
    m00_row = agg_map["m00"]
    for r in cand_by_mask:
        if r["all11_text_bytes"] < m00_row["all11_text_bytes"] and r["all11_median_sum_ms"] > m00_row["all11_median_sum_ms"]:
            smaller_but_slower.append({
                "scope": "all11_aggregate",
                "config": r["config"],
                "text_delta_bytes": r["all11_text_bytes"] - m00_row["all11_text_bytes"],
                "runtime_delta_ms": round(r["all11_median_sum_ms"] - m00_row["all11_median_sum_ms"], 3),
                "significance": r["all11_vs_m00"]["significance"],
            })
    for w in all_wkeys:
        w0 = summary_workloads[w]["configs"]["m00"]
        for m in range(1, 32):
            cm = mask_name(m)
            wi = summary_workloads[w]["configs"][cm]
            if wi["obj_text_bytes"] < w0["obj_text_bytes"] and wi["vs_m00"]["significance"] == "SLOWER_SIG":
                smaller_but_slower.append({
                    "scope": w,
                    "config": cm,
                    "text_delta_bytes": wi["obj_text_bytes"] - w0["obj_text_bytes"],
                    "runtime_delta_ms": wi["vs_m00"]["paired_median_diff_ms"],
                    "significance": "SLOWER_SIG",
                })

    raw_doc = {
        "schema": "zkaedi.synergeia.raw_trials.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "candidate_configs": 32,
        "workloads_count": len(all_wkeys),
        "warmups_per_candidate": warmups,
        "measured_trials_per_candidate": trials,
        "candidate_measured_executions": 32 * len(all_wkeys) * trials,
        "candidate_warmup_executions": 32 * len(all_wkeys) * warmups,
        "total_candidate_executions": 32 * len(all_wkeys) * (warmups + trials),
        "workloads": raw_records,
    }
    raw_path = EV_DIR / "S06_RAW_TRIALS.json"
    raw_path.write_text(json.dumps(raw_doc, indent=2) + "\n", encoding="utf-8")

    tourn_doc = {
        "schema": "zkaedi.synergeia.factorial_tournament.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "design": {
            "factorial_configurations": 32,
            "control_configurations": 7,
            "workloads": len(all_wkeys),
            "warmups": warmups,
            "measured_trials": trials,
            "candidate_measured_executions": 32 * len(all_wkeys) * trials,
            "candidate_warmup_executions": 32 * len(all_wkeys) * warmups,
            "total_candidate_executions": 32 * len(all_wkeys) * (warmups + trials),
        },
        "telemetry": {"before": tel_before, "after": tel_after},
        "aggregate_table": agg_rows,
        "factorial_effects_31": factorial_effects,
        "pareto_frontiers": {
            "runtime_vs_size": pareto_rt_size,
            "runtime_vs_size_vs_compile": pareto_rt_size_comp,
            "geomean_vs_size": pareto_geomean_size,
        },
        "bonus4_smaller_code_slower_runtime": smaller_but_slower,
        "workloads": summary_workloads,
        "verdict": "PASS",
    }
    tourn_path = EV_DIR / "S04_S09_FACTORIAL_TOURNAMENT.json"
    tourn_path.write_text(json.dumps(tourn_doc, indent=2) + "\n", encoding="utf-8")
    shutil.rmtree(ckpt_dir, ignore_errors=True)

    best_rt = min(cand_rows, key=lambda r: r["all11_median_sum_ms"])
    best_gm = min(cand_rows, key=lambda r: r["geomean_vs_m00"])
    best_sz = min(cand_rows, key=lambda r: r["all11_text_bytes"])
    print(f"[SYNERGEIA] COMPLETE! best_rt={best_rt['config']} ({best_rt['all11_median_sum_ms']}ms), best_gm={best_gm['config']} ({best_gm['geomean_vs_m00']}x), best_sz={best_sz['config']} ({best_sz['all11_text_bytes']}B)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
