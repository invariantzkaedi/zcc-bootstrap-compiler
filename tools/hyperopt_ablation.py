#!/usr/bin/env python3
"""
ZKAEDI HYPEROPT-O2 OMEGA — 5-Toggle Individual Ablation & Hot-Loop Instruction Profiler.
Compares HYPEROPT -O2 (all 5 enabled) against disabling each individual toggle:
  -fno-sib-fold, -fno-r10-pushpop, -fno-setcc-fuse, -fno-ext-elim, -fno-loop-inc
across zlib 1.3.1, QuickJS (quickjs.c + qjs), and the 6 CPU benchmarks (10 interleaved trials, 3 warmups),
plus exact instruction-count / .text byte measurements vs ORTHOTES baseline and GCC -O2.
Zero Python assert statements (-O -B safe). Explicit timeouts + <=30s progress heartbeats.
"""
from __future__ import annotations

import datetime
import json
import os
import random
import statistics
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path("/mnt/d/zcc-hyperopt-wt")
ZCC_HYPER = ROOT / "zcc"
ZCC_ORTH = Path("/mnt/d/zcc-orthotes-wt/zcc")
OUT_PATH = ROOT / "evidence" / "hyperopt_omega" / "HYPEROPT_ABLATION.json"

TOGGLES = [
    ("sib_fold", "-fno-sib-fold"),
    ("r10_pushpop", "-fno-r10-pushpop"),
    ("setcc_fuse", "-fno-setcc-fuse"),
    ("ext_elim", "-fno-ext-elim"),
    ("loop_inc", "-fno-loop-inc"),
]

CPU_BENCH = [
    ("matmul", "bench_matmul.c"),
    ("sieve", "bench_sieve.c"),
    ("crypto_hash", "bench_crypto_hash.c"),
    ("sort", "bench_sort.c"),
    ("struct_walk", "bench_struct_walk.c"),
    ("calls_fib", "bench_calls_fib.c"),
]

ZLIB_SRCS = [
    "adler32.c", "compress.c", "crc32.c", "deflate.c", "gzclose.c",
    "gzlib.c", "gzread.c", "gzwrite.c", "inflate.c", "infback.c",
    "inftrees.c", "inffast.c", "trees.c", "uncompr.c", "zutil.c",
]

ZLIB_DRV_C = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "zlib.h"
int main(void) {
    const size_t N = 512 * 1024;
    unsigned char *src = (unsigned char *)malloc(N);
    uLongf cb = compressBound((uLong)N);
    unsigned char *cmp = (unsigned char *)malloc(cb);
    unsigned char *unc = (unsigned char *)malloc(N);
    if (!src || !cmp || !unc) return 2;
    for (size_t i = 0; i < N; i++)
        src[i] = (unsigned char)(((i & 127) < 96) ? ('A' + ((i * 5 + (i >> 7)) % 52)) : ((i * 2654435761U) >> 24));
    uLongf clen = cb, ulen = (uLongf)N;
    if (compress2(cmp, &clen, src, (uLong)N, 6) != Z_OK) return 3;
    if (uncompress(unc, &ulen, cmp, clen) != Z_OK || ulen != (uLongf)N) return 4;
    if (memcmp(src, unc, N) != 0) return 5;
    printf("ZLIB=%08lx:%lu\n", (unsigned long)crc32(0L, src, (uInt)N), (unsigned long)clen);
    free(src); free(cmp); free(unc);
    return 0;
}
'''

QJS_SRCS = ["quickjs.c", "libregexp.c", "libunicode.c", "cutils.c", "libbf.c"]
QJS_DEFS = ["-D_GNU_SOURCE", '-DCONFIG_VERSION="2024-01-13"', "-DCONFIG_BIGNUM", '-DCONFIG_PREFIX="/usr/local"']

QJS_DRV_C = r'''
#include <stdio.h>
#include <string.h>
#include "quickjs.h"
int main(void) {
    JSRuntime *rt = JS_NewRuntime();
    JSContext *ctx = JS_NewContext(rt);
    const char *src =
        "function fib(n){return n<2?n:fib(n-1)+fib(n-2);}"
        "function sieve(n){var a=new Int32Array(n+1),c=0;for(var i=2;i<=n;i++){if(!a[i]){c++;for(var j=i*i;j<=n;j+=i)a[j]=1;}}return c;}"
        "var r=fib(28)+sieve(4000); r;";
    int sum = 0;
    for (int i = 0; i < 6; i++) {
        JSValue v = JS_Eval(ctx, src, strlen(src), "<ab>", JS_EVAL_TYPE_GLOBAL);
        int32_t x = 0;
        if (JS_ToInt32(ctx, &x, v) != 0) return 2;
        JS_FreeValue(ctx, v);
        sum += x;
    }
    printf("QJS=%d\n", sum);
    JS_FreeContext(ctx);
    JS_FreeRuntime(rt);
    return 0;
}
'''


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


def count_asm_insns(asm_path: Path) -> dict:
    total = pushq = popq = cltq = leaq = sib = 0
    with open(asm_path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith(".") or s.startswith("#") or s.endswith(":"):
                continue
            total += 1
            if s.startswith("pushq "):
                pushq += 1
            elif s.startswith("popq "):
                popq += 1
            elif s == "cltq":
                cltq += 1
            elif s.startswith("leaq "):
                leaq += 1
            elif (",1)" in s or ",2)" in s or ",4)" in s or ",8)" in s) and not s.startswith("leaq "):
                sib += 1
    return {"total": total, "pushq": pushq, "popq": popq, "cltq": cltq, "leaq": leaq, "sib": sib}


def interleaved_run(targets: list[tuple[str, list[str]]], warmups: int = 3, trials: int = 10, seed: int = 20261216) -> dict:
    ref_out = None
    samples: dict[str, list[float]] = {name: [] for name, _ in targets}
    for name, cmd in targets:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if p.returncode != 0:
            raise RuntimeError(f"{name} failed rc={p.returncode}: {p.stderr}")
        out = p.stdout.strip()
        if ref_out is None:
            ref_out = out
        elif out != ref_out:
            raise RuntimeError(f"Output mismatch {name}: {out!r} != {ref_out!r}")
    for _ in range(max(0, warmups - 1)):
        for _, cmd in targets:
            subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    rng = random.Random(seed)
    order = list(targets)
    last_beat = time.time()
    for t in range(trials):
        rng.shuffle(order)
        for name, cmd in order:
            t0 = time.perf_counter()
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            dt = (time.perf_counter() - t0) * 1000.0
            if p.returncode != 0 or p.stdout.strip() != ref_out:
                raise RuntimeError(f"Trial {t} mismatch/fail on {name}")
            samples[name].append(dt)
        if time.time() - last_beat >= 25.0:
            print(f"[ablation] heartbeat trial {t+1}/{trials}", flush=True)
            last_beat = time.time()
    out_stats = {}
    for name, vals in samples.items():
        s = sorted(vals)
        out_stats[name] = {
            "median_ms": round(statistics.median(vals), 4),
            "p95_ms": round(s[min(len(s) - 1, int(0.95 * (len(s) - 1)))], 4),
        }
    return {"checksum": ref_out, "stats": out_stats}


def main() -> int:
    variants: list[tuple[str, Path, list[str]]] = [
        ("orthotes_O2", ZCC_ORTH, ["-O2"]),
        ("hyperopt_O2", ZCC_HYPER, ["-O2"]),
    ]
    for tname, flag in TOGGLES:
        variants.append((f"no_{tname}", ZCC_HYPER, ["-O2", flag]))

    up_zlib = ROOT / "third_party" / "upstream_deps" / "zlib-1.3.1"
    up_qjs = ROOT / "third_party" / "upstream_deps" / "quickjs-2024-01-13"
    bench_dir = ROOT / "tests" / "benchmarks"

    report = {
        "schema": "zkaedi.hyperopt.ablation.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "variants": [v[0] for v in variants],
        "asm_profile": {},
        "workloads": {},
    }

    with tempfile.TemporaryDirectory(prefix="hyper_abl_") as td:
        tmp = Path(td)

        # 1. Assembly instruction count profile on deflate.c & quickjs.c
        print("[ablation] Profiling assembly instruction counts (deflate.c, quickjs.c)...", flush=True)
        for cname, cc, flags in variants:
            prof = {}
            for tag, src, inc in [
                ("zlib_deflate", up_zlib / "deflate.c", [f"-I{up_zlib}"]),
                ("quickjs", up_qjs / "quickjs.c", [*QJS_DEFS, f"-I{up_qjs}"]),
            ]:
                sfile = tmp / f"{cname}_{tag}.s"
                subprocess.run([str(cc), *flags, "-S", *inc, str(src), "-o", str(sfile)], cwd=str(tmp), check=True, capture_output=True, timeout=120)
                prof[tag] = count_asm_insns(sfile)
            report["asm_profile"][cname] = prof
        # Also include GCC -O2 instruction count reference
        gcc_prof = {}
        for tag, src, inc in [
            ("zlib_deflate", up_zlib / "deflate.c", [f"-I{up_zlib}"]),
            ("quickjs", up_qjs / "quickjs.c", [*QJS_DEFS, f"-I{up_qjs}"]),
        ]:
            sfile = tmp / f"gcc_{tag}.s"
            subprocess.run(["gcc", "-O2", "-fno-asynchronous-unwind-tables", "-S", *inc, str(src), "-o", str(sfile)], cwd=str(tmp), check=True, capture_output=True, timeout=120)
            gcc_prof[tag] = count_asm_insns(sfile)
        report["asm_profile"]["gcc_O2"] = gcc_prof

        # 2. Build & run zlib across variants
        print("[ablation] Building & running zlib across 7 variants...", flush=True)
        z_drv = tmp / "zlib_drv.c"
        z_drv.write_text(ZLIB_DRV_C, encoding="utf-8")
        z_targets = []
        z_sizes = {}
        for cname, cc, flags in variants:
            zdir = tmp / "zlib" / cname
            zdir.mkdir(parents=True, exist_ok=True)
            objs = []
            text_b = 0
            for sf in ZLIB_SRCS:
                o = zdir / f"{sf}.o"
                subprocess.run([str(cc), *flags, f"-I{up_zlib}", "-c", str(up_zlib / sf), "-o", str(o)], cwd=str(tmp), check=True, capture_output=True, timeout=60)
                objs.append(str(o))
                text_b += elf_text_size(o)
            odrv = zdir / "drv.o"
            subprocess.run([str(cc), *flags, f"-I{up_zlib}", "-c", str(z_drv), "-o", str(odrv)], cwd=str(tmp), check=True, capture_output=True, timeout=60)
            objs.append(str(odrv))
            text_b += elf_text_size(odrv)
            zbin = zdir / "zbench"
            subprocess.run(["gcc", "-no-pie", *objs, "-o", str(zbin)], cwd=str(tmp), check=True, capture_output=True, timeout=60)
            z_sizes[cname] = text_b
            z_targets.append((cname, [str(zbin)]))
        z_res = interleaved_run(z_targets, warmups=3, trials=10, seed=20261217)
        report["workloads"]["zlib"] = {
            "checksum": z_res["checksum"],
            "variants": {c: {"text_bytes": z_sizes[c], **z_res["stats"][c]} for c in z_sizes},
        }

        # 3. Build & run QuickJS across variants
        print("[ablation] Building & running QuickJS across 7 variants...", flush=True)
        q_drv = tmp / "qjs_drv.c"
        q_drv.write_text(QJS_DRV_C, encoding="utf-8")
        q_targets = []
        q_sizes = {}
        for cname, cc, flags in variants:
            qdir = tmp / "qjs" / cname
            qdir.mkdir(parents=True, exist_ok=True)
            objs = []
            text_b = 0
            for sf in QJS_SRCS:
                o = qdir / f"{sf}.o"
                subprocess.run([str(cc), *flags, *QJS_DEFS, f"-I{up_qjs}", "-c", str(up_qjs / sf), "-o", str(o)], cwd=str(tmp), check=True, capture_output=True, timeout=120)
                objs.append(str(o))
                text_b += elf_text_size(o)
            odrv = qdir / "drv.o"
            subprocess.run([str(cc), *flags, *QJS_DEFS, f"-I{up_qjs}", "-c", str(q_drv), "-o", str(odrv)], cwd=str(tmp), check=True, capture_output=True, timeout=60)
            objs.append(str(odrv))
            text_b += elf_text_size(odrv)
            qbin = qdir / "qbench"
            subprocess.run(["gcc", "-no-pie", *objs, "-lm", "-lpthread", "-ldl", "-o", str(qbin)], cwd=str(tmp), check=True, capture_output=True, timeout=60)
            q_sizes[cname] = text_b
            q_targets.append((cname, [str(qbin)]))
        q_res = interleaved_run(q_targets, warmups=3, trials=10, seed=20261218)
        report["workloads"]["quickjs"] = {
            "checksum": q_res["checksum"],
            "variants": {c: {"text_bytes": q_sizes[c], **q_res["stats"][c]} for c in q_sizes},
        }

        # 4. 6 CPU microbenchmarks aggregate across variants
        print("[ablation] Building & running 6 CPU benchmarks across 7 variants...", flush=True)
        cpu_agg: dict[str, dict] = {c[0]: {"median_sum_ms": 0.0, "text_bytes_sum": 0} for c in variants}
        cpu_detail = {}
        for bname, bfile in CPU_BENCH:
            src = bench_dir / bfile
            btargets = []
            bsizes = {}
            for cname, cc, flags in variants:
                bdir = tmp / "cpu" / bname / cname
                bdir.mkdir(parents=True, exist_ok=True)
                obj = bdir / "b.o"
                exe = bdir / "b.out"
                subprocess.run([str(cc), *flags, "-c", str(src), "-o", str(obj)], cwd=str(tmp), check=True, capture_output=True, timeout=60)
                subprocess.run(["gcc", "-no-pie", str(obj), "-lm", "-o", str(exe)], cwd=str(tmp), check=True, capture_output=True, timeout=60)
                bsizes[cname] = elf_text_size(obj)
                btargets.append((cname, [str(exe)]))
            bres = interleaved_run(btargets, warmups=3, trials=10, seed=20261219)
            cpu_detail[bname] = {c: {"text_bytes": bsizes[c], **bres["stats"][c]} for c in bsizes}
            for c in bsizes:
                cpu_agg[c]["median_sum_ms"] = round(cpu_agg[c]["median_sum_ms"] + bres["stats"][c]["median_ms"], 4)
                cpu_agg[c]["text_bytes_sum"] += bsizes[c]
        report["workloads"]["cpu_aggregate"] = cpu_agg
        report["workloads"]["cpu_detail"] = cpu_detail

    # Delta vs hyperopt_O2 (how much each disabled toggle regresses insns/bytes/runtime)
    deltas = {}
    base_h = "hyperopt_O2"
    for tname, flag in TOGGLES:
        key = f"no_{tname}"
        deltas[flag] = {
            "deflate_insn_delta_when_disabled": report["asm_profile"][key]["zlib_deflate"]["total"] - report["asm_profile"][base_h]["zlib_deflate"]["total"],
            "quickjs_insn_delta_when_disabled": report["asm_profile"][key]["quickjs"]["total"] - report["asm_profile"][base_h]["quickjs"]["total"],
            "zlib_text_delta_bytes": report["workloads"]["zlib"]["variants"][key]["text_bytes"] - report["workloads"]["zlib"]["variants"][base_h]["text_bytes"],
            "quickjs_text_delta_bytes": report["workloads"]["quickjs"]["variants"][key]["text_bytes"] - report["workloads"]["quickjs"]["variants"][base_h]["text_bytes"],
            "zlib_ms_delta_when_disabled": round(report["workloads"]["zlib"]["variants"][key]["median_ms"] - report["workloads"]["zlib"]["variants"][base_h]["median_ms"], 3),
            "quickjs_ms_delta_when_disabled": round(report["workloads"]["quickjs"]["variants"][key]["median_ms"] - report["workloads"]["quickjs"]["variants"][base_h]["median_ms"], 3),
            "cpu_sum_ms_delta_when_disabled": round(report["workloads"]["cpu_aggregate"][key]["median_sum_ms"] - report["workloads"]["cpu_aggregate"][base_h]["median_sum_ms"], 3),
        }
    report["toggle_deltas"] = deltas

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("[ablation] COMPLETE ->", OUT_PATH, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
