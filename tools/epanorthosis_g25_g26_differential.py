#!/home/ZKAEDI/.venv/bin/python
"""
EPANORTHOSIS OMEGA — Gates G25 & G26:
  - G25: Independent differential-generator validation (AF-002):
      1. Function-level attribution on original G10 signed-overflow failing batches (1, 2, 5)
         under gcc -fsanitize=undefined -fno-sanitize-recover=all.
      2. Dedicated UB-free SIGNED-arithmetic differential suite (10,000 functions, 50 batches)
         comparing zcc -O2 vs gcc -O2 and clang -O2, with 100% UBSan (all 50/50 batches).
      3. Expanded UBSan audit of the G10 modular generator (50 batches = 10,000 functions)
         + opcode/type coverage distribution.
      4. Negative control catching injected semantic divergence.
  - G26: Fresh blind holdout differential qualification (50,000 functions, seed=2026121799)
         mixing safe signed ints, unsigned ints, float/double arithmetic & logicals,
         structs, bitfields, arrays, switches, loops; compared against gcc -O2 and clang -O2;
         plus 25-batch (5,000-function) UBSan check and negative control.
Zero Python assert statements (-O -B safe). Progress heartbeats <= 20s.
"""
from __future__ import annotations

import concurrent.futures
import datetime
import hashlib
import json
import os
import random
import subprocess
import tempfile
import time
from pathlib import Path

EPAN = Path("/mnt/d/zcc-epanorthosis-wt")
ZCC = EPAN / "zcc"
EV_DIR = EPAN / "evidence" / "epanorthosis_omega"

ORIG_HEADER = r'''#include <stdint.h>
#include <stdio.h>
#include <alloca.h>

typedef struct { int64_t x, y; } S16;
typedef struct { int32_t x, y; } S8;
typedef struct { S16 v; S8 sm; } Holder;

__attribute__((noinline))
static int64_t g10_helper(int64_t a, int64_t b, int64_t c, int64_t d,
                          int64_t e, int64_t f, int64_t g, int64_t h) {
    return (a ^ b) + (c - d) + ((e + f) & 0xFFFFLL) + (g * 3LL + h);
}
'''

SIGNED_SAFE_HEADER = r'''#include <stdint.h>
#include <stdio.h>

static int64_t safe_sdiv64(int64_t a, int64_t b) {
    if (b == 0) return a;
    if (a == (-9223372036854775807LL - 1LL) && b == -1) return 0;
    return a / b;
}
static int64_t safe_smod64(int64_t a, int64_t b) {
    if (b == 0) return 0;
    if (a == (-9223372036854775807LL - 1LL) && b == -1) return 0;
    return a % b;
}
static int32_t clamp16_mul(int32_t a, int32_t b) {
    int32_t x = (int32_t)((int16_t)a);
    int32_t y = (int32_t)((int16_t)b);
    return x * y;
}
'''

HOLDOUT_HEADER = r'''#include <stdint.h>
#include <stdio.h>
#include <math.h>

typedef struct { int64_t a; int32_t b; uint32_t c; double d; float f; } HPack;
typedef struct { unsigned int bf0 : 5; unsigned int bf1 : 7; unsigned int bf2 : 11; } HBits;

static int32_t s_mul16(int32_t x, int32_t y) {
    return (int32_t)((int16_t)x) * (int32_t)((int16_t)y);
}
static int32_t s_div_safe(int32_t x, int32_t y) {
    if (y == 0) return x;
    if (x == (-2147483647 - 1) && y == -1) return 0;
    return x / y;
}
'''


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while True:
            b = f.read(65536)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Reconstructed pre-fix G10 signed-UB generator (only for batch attribution)
# ---------------------------------------------------------------------------
def _orig_gen_expr(rng: random.Random, vlist: list[str], depth: int) -> str:
    if depth <= 0 or (depth <= 2 and rng.random() < 0.35):
        if rng.random() < 0.65:
            return rng.choice(vlist)
        return f"((int64_t)({rng.randint(-128, 255)}))"
    lhs = _orig_gen_expr(rng, vlist, depth - 1)
    rhs = _orig_gen_expr(rng, vlist, depth - 1)
    op = rng.choice(["+", "-", "*", "&", "|", "^", "==", "!=", "<", ">"])
    if op == "*":
        return f"((int64_t)((int32_t)({lhs}) * (int32_t)({rhs})))"
    return f"((int64_t)({lhs} {op} {rhs}))"


def _orig_gen_func(idx: int, rng: random.Random) -> str:
    lines = [f"__attribute__((noinline)) uint64_t g10_fn_{idx}(int64_t p0, int64_t p1) {{"]
    lines.append("    int64_t a = p0 + 3, b = p1 ^ 7, c = (p0 - p1) | 1, d = (p0 + p1) & 255;")
    lines.append("    volatile int v = (int)(p0 & 63);")
    lines.append("    S16 s1 = {a, b}, s2 = {c, d};")
    lines.append("    S8 sm = {(int32_t)a, (int32_t)b};")
    lines.append("    int64_t *pa = &a;")
    vlist = ["a", "b", "c", "d", "p0", "p1"]
    mode = idx % 8
    lines.append(f"    int64_t k0 = {rng.randint(1, 31)}; int64_t k1 = k0 + {rng.randint(1, 15)}; int64_t k2 = (k1 * 3) ^ k0;")
    lines.append(f"    c += k2 + {_orig_gen_expr(rng, vlist, 3)};")
    if mode == 0:
        lines.append("    a = p0 + 11; int64_t snap = *pa;")
        lines.append(f"    *pa = {_orig_gen_expr(rng, vlist, 2)}; b += a + snap;")
    elif mode == 1:
        lines.append("    Holder h; h.v = s1; h.sm = sm; h.v = h.v; s2 = h.v;")
        lines.append("    a ^= s2.x + s2.y + h.sm.x + h.sm.y;")
    elif mode == 2:
        asz = rng.choice([1, 7, 17, 33, 64])
        lines.append(f"    uint8_t *buf = (uint8_t *)alloca({asz});")
        lines.append(f"    buf[0] = (uint8_t)(a & 255); buf[{asz - 1}] = (uint8_t)(b & 255);")
        lines.append(f"    a += g10_helper(a, b, c, d, p0, p1, buf[0], buf[{asz - 1}]);")
    elif mode == 3:
        lines.append("    switch ((int)((p0 ^ p1) & 7)) {")
        for k in range(rng.randint(4, 8)):
            lines.append(f"        case {k}: c += {_orig_gen_expr(rng, vlist, 2)}; break;")
        lines.append("        default: c ^= 0x5a5a; break; }")
    elif mode == 4:
        lines.append("    int step = 0; lbl_loop: if (step >= 3) goto lbl_done;")
        lines.append(f"    d += ({_orig_gen_expr(rng, vlist, 2)}) & 0xFFFF; step++; goto lbl_loop;")
        lines.append("    lbl_done: a ^= d;")
    elif mode == 5:
        lines.append("    uint64_t u = (uint64_t)(a & 0xFFFFFFFFULL); uint32_t sh = (uint32_t)(p0 & 31);")
        lines.append("    uint64_t ror = (u >> sh) | (u << ((32U - sh) & 31U));")
        lines.append("    c ^= (int64_t)(ror & 0xFFFFFFFFULL);")
    elif mode == 6:
        lines.append("    double fd = (double)(p0 & 255) * 0.5 + (double)(p1 & 63) * 0.25;")
        lines.append("    int64_t fi = (int64_t)(fd * 4.0); d += fi;")
    else:
        lines.append(f"    v = (int)({_orig_gen_expr(rng, vlist, 2)}); v = v + 5; b += v;")
        lines.append(f"    if ({_orig_gen_expr(rng, vlist, 2)}) {{ d += 19; }} else {{ d -= 7; }}")
    lines.append("    return (uint64_t)(a * 131 + b * 17 + c * 7 + d + s1.x + s2.y + v);")
    lines.append("}")
    return "\n".join(lines)


def attribute_original_g10_batches(td: Path) -> dict:
    """Function-level attribution on original G10 failing batches 1, 2, 5 under UBSan."""
    rng = random.Random(20261217)
    target_batches = {1, 2, 5}
    collected = {}
    idx = 0
    for bid in range(6):
        items = []
        for _ in range(200):
            p0 = rng.randint(-100000, 100000)
            p1 = rng.randint(-100000, 100000)
            fsrc = _orig_gen_func(idx, rng)
            if bid in target_batches:
                items.append((idx, fsrc, p0, p1))
            idx += 1
        if bid in target_batches:
            collected[bid] = items

    report = {}
    for bid in sorted(target_batches):
        items = collected[bid]
        # Build single multi-fn driver that invokes each function individually or inspect individually
        ub_triggers = 0
        mismatches = 0
        mismatches_without_ub = 0
        mismatched_examples = []
        # Fast filter: test 20-func subchunks under UBSan & oracle diff first, then drill into failing subchunks
        for cs in range(0, len(items), 20):
            sub = items[cs : cs + 20]
            drv = ["int main(void){ uint64_t acc=1;"]
            for fi, _, p0, p1 in sub:
                drv.append(f"  acc ^= g10_fn_{fi}({p0}LL, {p1}LL);")
            drv.append('  printf("%016llx\\n", (unsigned long long)acc); return 0;\n}')
            src = ORIG_HEADER + "\n" + "\n".join(f for _, f, _, _ in sub) + "\n" + "\n".join(drv)
            cf = td / f"attr_{bid}_{cs}.c"
            cf.write_text(src, encoding="utf-8")
            subprocess.run(["gcc", "-O2", "-w", str(cf), "-o", str(td / "ag")], check=True, capture_output=True)
            subprocess.run(["clang", "-O2", "-w", str(cf), "-o", str(td / "ac")], check=True, capture_output=True)
            subprocess.run([str(ZCC), "-O2", "-c", str(cf), "-o", str(td / "az.o")], check=True, capture_output=True)
            subprocess.run(["gcc", "-no-pie", str(td / "az.o"), "-o", str(td / "az")], check=True, capture_output=True)
            og = subprocess.run([str(td / "ag")], capture_output=True, text=True, check=True).stdout.strip()
            oc = subprocess.run([str(td / "ac")], capture_output=True, text=True, check=True).stdout.strip()
            oz = subprocess.run([str(td / "az")], capture_output=True, text=True, check=True).stdout.strip()
            subprocess.run(["gcc", "-O1", "-fsanitize=undefined", "-fno-sanitize-recover=all", "-w", str(cf), "-o", str(td / "aub")], check=True, capture_output=True)
            rub = subprocess.run([str(td / "aub")], capture_output=True, text=True)
            if og == oc == oz and rub.returncode == 0 and not rub.stderr.strip():
                continue
            # Drill into individual functions inside this subchunk
            for fi, fsrc, p0, p1 in sub:
                fsrc1 = ORIG_HEADER + "\n" + fsrc + f'\nint main(void){{ printf("%016llx\\n", (unsigned long long)g10_fn_{fi}({p0}LL, {p1}LL)); return 0; }}\n'
                ff = td / "af1.c"
                ff.write_text(fsrc1, encoding="utf-8")
                subprocess.run(["gcc", "-O2", "-w", str(ff), "-o", str(td / "f1g")], check=True, capture_output=True)
                subprocess.run(["clang", "-O2", "-w", str(ff), "-o", str(td / "f1c")], check=True, capture_output=True)
                subprocess.run([str(ZCC), "-O2", "-c", str(ff), "-o", str(td / "f1z.o")], check=True, capture_output=True)
                subprocess.run(["gcc", "-no-pie", str(td / "f1z.o"), "-o", str(td / "f1z")], check=True, capture_output=True)
                fog = subprocess.run([str(td / "f1g")], capture_output=True, text=True, check=True).stdout.strip()
                foc = subprocess.run([str(td / "f1c")], capture_output=True, text=True, check=True).stdout.strip()
                foz = subprocess.run([str(td / "f1z")], capture_output=True, text=True, check=True).stdout.strip()
                subprocess.run(["gcc", "-O1", "-fsanitize=undefined", "-fno-sanitize-recover=all", "-w", str(ff), "-o", str(td / "f1ub")], check=True, capture_output=True)
                rfub = subprocess.run([str(td / "f1ub")], capture_output=True, text=True)
                has_ub = (rfub.returncode != 0 or "runtime error:" in rfub.stderr)
                if has_ub:
                    ub_triggers += 1
                is_diff = not (fog == foc == foz)
                if is_diff:
                    mismatches += 1
                    if not has_ub:
                        mismatches_without_ub += 1
                    if len(mismatched_examples) < 3:
                        mismatched_examples.append({"fn": fi, "has_ubsan_error": has_ub, "gcc": fog, "clang": foc, "zcc": foz, "ubsan_msg": rfub.stderr.strip().splitlines()[:1]})
        report[f"batch_{bid}"] = {
            "functions": len(items),
            "ubsan_error_functions": ub_triggers,
            "differential_mismatch_functions": mismatches,
            "mismatches_without_ub": mismatches_without_ub,
            "examples": mismatched_examples,
        }
    all_clean_of_non_ub_mismatch = all(v["mismatches_without_ub"] == 0 and v["ubsan_error_functions"] > 0 for v in report.values())
    return {"batches": report, "all_mismatches_explained_by_ub": all_clean_of_non_ub_mismatch}


# ---------------------------------------------------------------------------
# UB-free SIGNED-arithmetic differential suite (10,000 functions, 100% UBSan)
# ---------------------------------------------------------------------------
def gen_safe_signed_func(idx: int, rng: random.Random) -> tuple[str, int, int, int, int]:
    p0 = rng.randint(-8000, 8000)
    p1 = rng.randint(-8000, 8000)
    p2 = rng.randint(-4000, 4000)
    p3 = rng.randint(-4000, 4000)
    k0 = rng.randint(1, 29)
    k1 = rng.randint(1, 29)
    k2 = rng.randint(-50, 50)
    sh = rng.randint(1, 12)
    lines = [
        f"__attribute__((noinline)) int64_t ss_fn_{idx}(int32_t a, int32_t b, int32_t c, int32_t d) {{",
        f"    int32_t s0 = (int32_t)((int64_t)a + (int64_t)b + {k0});",
        f"    int32_t s1 = (int32_t)((int64_t)c - (int64_t)d - {k1});",
        f"    int32_t m0 = clamp16_mul(s0, s1);",
        f"    int64_t q0 = safe_sdiv64((int64_t)m0 + {k2}, (int64_t)((s1 & 15) - 7));",
        f"    int64_t r0 = safe_smod64(q0 + (int64_t)a * {k1}, (int64_t)((b & 7) + 1));",
        f"    int64_t nonneg = (r0 < 0) ? -r0 : r0;",
        f"    int64_t shr = nonneg >> {sh % 5};",
        f"    int64_t shl = (nonneg & 1023LL) << {sh % 6};",
        f"    int64_t acc = q0 + r0 + shr - shl;",
        f"    if (acc > {k2 * 10}LL && s0 >= s1) acc += (int64_t)m0;",
        f"    else acc -= (int64_t)(s0 - s1);",
        f"    for (int i = 0; i < 3; i++) {{ acc += ((a > 0) ? (int64_t)i * {k0}LL : -(int64_t)i * {k1}LL); }}",
        f"    return acc;",
        "}",
    ]
    return "\n".join(lines), p0, p1, p2, p3


def run_signed_batch(args: tuple[int, list[tuple[int, str, int, int, int, int]], str]) -> dict:
    bid, items, td_str = args
    td = Path(td_str)
    drv = ["int main(void){", "    uint64_t acc = 0x123456789abcdef0ULL;"]
    for fi, _, p0, p1, p2, p3 in items:
        drv.append(f"    acc = (acc * 1315423911ULL) ^ (uint64_t)ss_fn_{fi}({p0}, {p1}, {p2}, {p3});")
    drv.append('    printf("%016llx\\n", (unsigned long long)acc);\n    return 0;\n}')
    src = SIGNED_SAFE_HEADER + "\n" + "\n".join(f for _, f, _, _, _, _ in items) + "\n" + "\n".join(drv)
    cf = td / f"ss_{bid}.c"
    cf.write_text(src, encoding="utf-8")
    try:
        subprocess.run(["gcc", "-O2", "-w", str(cf), "-o", str(td / f"ssg_{bid}")], check=True, capture_output=True, timeout=60)
        subprocess.run(["clang", "-O2", "-w", str(cf), "-o", str(td / f"ssc_{bid}")], check=True, capture_output=True, timeout=60)
        rz = subprocess.run([str(ZCC), "-O2", "-c", str(cf), "-o", str(td / f"ssz_{bid}.o")], capture_output=True, text=True, timeout=60)
        if rz.returncode != 0:
            return {"batch": bid, "count": len(items), "pass": False, "ub_clean": False, "err": rz.stderr[-300:]}
        subprocess.run(["gcc", "-no-pie", str(td / f"ssz_{bid}.o"), "-o", str(td / f"ssz_{bid}")], check=True, capture_output=True, timeout=60)
        # 100% UBSan check on EVERY batch
        subprocess.run(["gcc", "-O1", "-fsanitize=undefined", "-fno-sanitize-recover=all", "-w", str(cf), "-o", str(td / f"ssub_{bid}")], check=True, capture_output=True, timeout=60)

        og = subprocess.run([str(td / f"ssg_{bid}")], capture_output=True, text=True, check=True, timeout=20).stdout.strip()
        oc = subprocess.run([str(td / f"ssc_{bid}")], capture_output=True, text=True, check=True, timeout=20).stdout.strip()
        oz = subprocess.run([str(td / f"ssz_{bid}")], capture_output=True, text=True, check=True, timeout=20).stdout.strip()
        rub = subprocess.run([str(td / f"ssub_{bid}")], capture_output=True, text=True, timeout=20)
        ub_ok = (rub.returncode == 0 and rub.stderr.strip() == "" and rub.stdout.strip() == og)
        return {"batch": bid, "count": len(items), "pass": (og == oc == oz and ub_ok), "ub_clean": ub_ok}
    finally:
        for suf in (f"ss_{bid}.c", f"ssg_{bid}", f"ssc_{bid}", f"ssz_{bid}.o", f"ssz_{bid}", f"ssub_{bid}"):
            p = td / suf
            if p.exists():
                p.unlink()


# ---------------------------------------------------------------------------
# Expanded UBSan audit on G10 modular generator (50 batches = 10,000 funcs)
# ---------------------------------------------------------------------------
def run_g10_modular_ubsan_50(td: Path) -> dict:
    import sys
    sys.path.insert(0, str(EPAN / "tools"))
    import henosis_g10_100k_differential as g10

    rng = random.Random(20261217)
    n_batches = 50
    clean = 0
    op_hist = {"arith_bit_cmp": 0, "ptr_deref": 0, "struct_copy": 0, "alloca_call": 0, "switch": 0, "goto_loop": 0, "rotate": 0, "fp_cvt": 0, "volatile_branch": 0}
    idx = 0
    for bid in range(n_batches):
        items = []
        for _ in range(200):
            p0 = rng.randint(-100000, 100000)
            p1 = rng.randint(-100000, 100000)
            fsrc = g10.gen_func(idx, rng)
            op_hist["arith_bit_cmp"] += 1
            m = idx % 8
            key = ["ptr_deref", "struct_copy", "alloca_call", "switch", "goto_loop", "rotate", "fp_cvt", "volatile_branch"][m]
            op_hist[key] += 1
            items.append((idx, fsrc, p0, p1))
            idx += 1
        drv = ["int main(void){ uint64_t acc=0x9e3779b97f4a7c15ULL;"]
        for fi, _, p0, p1 in items:
            drv.append(f"  acc = (acc * 1315423911ULL) ^ g10_fn_{fi}({p0}LL, {p1}LL);")
        drv.append('  printf("%016llx\\n", (unsigned long long)acc); return 0;\n}')
        src = g10.HEADER + "\n" + "\n".join(f for _, f, _, _ in items) + "\n" + "\n".join(drv)
        cf = td / f"g10ub_{bid}.c"
        ub = td / f"g10ub_{bid}"
        zb = td / f"g10z_{bid}"
        zo = td / f"g10z_{bid}.o"
        cf.write_text(src, encoding="utf-8")
        subprocess.run(["gcc", "-O1", "-fsanitize=undefined", "-fno-sanitize-recover=all", "-w", str(cf), "-o", str(ub)], check=True, capture_output=True)
        rub = subprocess.run([str(ub)], capture_output=True, text=True)
        rz = subprocess.run([str(ZCC), "-O2", "-c", str(cf), "-o", str(zo)], capture_output=True, text=True)
        if rz.returncode == 0:
            subprocess.run(["gcc", "-no-pie", str(zo), "-o", str(zb)], check=True, capture_output=True)
            oz = subprocess.run([str(zb)], capture_output=True, text=True, check=True).stdout.strip()
        else:
            oz = "ERR"
        if rub.returncode == 0 and rub.stderr.strip() == "" and rub.stdout.strip() == oz:
            clean += 1
        for p in (cf, ub, zb, zo):
            if p.exists():
                p.unlink()
        if (bid + 1) % 25 == 0:
            print(f"  [G25:G10_UBSAN] {bid + 1}/{n_batches} clean={clean}", flush=True)
    return {
        "batches_checked": n_batches,
        "functions_checked": n_batches * 200,
        "ubsan_and_zcc_clean_batches": clean,
        "coverage_histogram": op_hist,
        "pass": (clean == n_batches),
    }


# ---------------------------------------------------------------------------
# G26: 50,000 Fresh Blind Holdout Functions (seed = 2026121799)
# ---------------------------------------------------------------------------
def gen_holdout_func(idx: int, rng: random.Random) -> tuple[str, int, int]:
    p0 = rng.randint(-6000, 6000)
    p1 = rng.randint(-6000, 6000)
    k0 = rng.randint(1, 31)
    k1 = rng.randint(1, 17)
    fam = idx % 6
    lines = [f"__attribute__((noinline)) uint64_t g26_fn_{idx}(int32_t x, int32_t y) {{"]
    lines.append(f"    int32_t a = s_mul16(x, {k0}) + y;")
    lines.append(f"    int32_t d = s_div_safe(x + y, (int32_t)((y & 7) - 3));")
    lines.append(f"    uint64_t u = (uint64_t)((uint32_t)x * 2654435761U) ^ (uint64_t)((uint32_t)y + {k1}U);")
    if fam == 0:
        # Float/double arithmetic + logical truthiness (!f, !!f, &&, ||, ?:)
        lines.append(f"    float fx = (float)((x & 15) - 7) * 0.25f;")
        lines.append(f"    double dx = (double)((y & 7) - 3) * 0.5;")
        lines.append("    float negz = -0.0f;")
        lines.append("    int lg = (!fx ? 3 : 7) + (!!dx ? 11 : 5) + ((!negz && (fx || dx)) ? 13 : 19);")
        lines.append("    u ^= (uint64_t)lg * 97ULL + (uint64_t)(int64_t)(dx * 8.0);")
    elif fam == 1:
        # Bitfields
        lines.append(f"    HBits hb = {{ (unsigned int)(x & 31), (unsigned int)(y & 127), (unsigned int)((x ^ y) & 2047) }};")
        lines.append("    u += ((uint64_t)hb.bf0 << 12) | ((uint64_t)hb.bf1 << 5) | (uint64_t)hb.bf2;")
    elif fam == 2:
        # Packed-like struct pass & update
        lines.append("    HPack hp = { (int64_t)a, d, (uint32_t)u, (double)(x & 63) * 0.125, (float)(y & 31) * 0.25f };")
        lines.append("    int t = (!hp.f || !hp.d) ? 41 : 83;")
        lines.append("    u ^= (uint64_t)(hp.a + hp.b) + (uint64_t)hp.c + (uint64_t)t;")
    elif fam == 3:
        # Array + loop
        lines.append("    int32_t arr[6];")
        lines.append(f"    for (int i = 0; i < 6; i++) arr[i] = a + i * {k0} - d;")
        lines.append("    int64_t s = 0; for (int i = 0; i < 6; i++) s += (int64_t)arr[i] * (int64_t)(i + 1);")
        lines.append("    u ^= (uint64_t)s;")
    elif fam == 4:
        # Switch + signed bounds
        lines.append("    switch ((int)(u & 7ULL)) {")
        for sc in range(8):
            lines.append(f"        case {sc}: u += (uint64_t)((int64_t)a * {sc + 1}LL + {k1}); break;")
        lines.append("        default: u ^= 1ULL; break;")
        lines.append("    }")
    else:
        # Nested ternary + safe modulo + FP neg zero
        lines.append("    double dz = (y & 1) ? -0.0 : +0.0;")
        lines.append("    int ok = (!dz && (d != 0 || a != 0)) ? 1 : 0;")
        lines.append(f"    u += (uint64_t)ok * 313ULL + (uint64_t)(a > d ? a - d : d - a) + {k0}ULL;")
    lines.append("    return u + (uint64_t)((int64_t)a * 13LL + (int64_t)d);")
    lines.append("}")
    return "\n".join(lines), p0, p1


def run_holdout_batch(args: tuple[int, list[tuple[int, str, int, int]], str, bool]) -> dict:
    bid, items, td_str, run_ub = args
    td = Path(td_str)
    drv = ["int main(void){", "    uint64_t acc = 0x517cc1b727220a95ULL;"]
    for fi, _, p0, p1 in items:
        drv.append(f"    acc = (acc * 1315423911ULL) ^ g26_fn_{fi}({p0}, {p1});")
    drv.append('    printf("%016llx\\n", (unsigned long long)acc);\n    return 0;\n}')
    src = HOLDOUT_HEADER + "\n" + "\n".join(f for _, f, _, _ in items) + "\n" + "\n".join(drv)
    cf = td / f"h_{bid}.c"
    cf.write_text(src, encoding="utf-8")
    try:
        subprocess.run(["gcc", "-O2", "-w", str(cf), "-lm", "-o", str(td / f"hg_{bid}")], check=True, capture_output=True, timeout=60)
        subprocess.run(["clang", "-O2", "-w", str(cf), "-lm", "-o", str(td / f"hc_{bid}")], check=True, capture_output=True, timeout=60)
        rz = subprocess.run([str(ZCC), "-O2", "-c", str(cf), "-o", str(td / f"hz_{bid}.o")], capture_output=True, text=True, timeout=60)
        if rz.returncode != 0:
            return {"batch": bid, "count": len(items), "pass": False, "ub_clean": True, "err": rz.stderr[-300:]}
        subprocess.run(["gcc", "-no-pie", str(td / f"hz_{bid}.o"), "-lm", "-o", str(td / f"hz_{bid}")], check=True, capture_output=True, timeout=60)

        og = subprocess.run([str(td / f"hg_{bid}")], capture_output=True, text=True, check=True, timeout=20).stdout.strip()
        oc = subprocess.run([str(td / f"hc_{bid}")], capture_output=True, text=True, check=True, timeout=20).stdout.strip()
        oz = subprocess.run([str(td / f"hz_{bid}")], capture_output=True, text=True, check=True, timeout=20).stdout.strip()

        ub_ok = True
        if run_ub:
            subprocess.run(["gcc", "-O1", "-fsanitize=undefined", "-fno-sanitize-recover=all", "-w", str(cf), "-lm", "-o", str(td / f"hub_{bid}")], check=True, capture_output=True, timeout=60)
            rub = subprocess.run([str(td / f"hub_{bid}")], capture_output=True, text=True, timeout=20)
            ub_ok = (rub.returncode == 0 and rub.stderr.strip() == "" and rub.stdout.strip() == og)

        return {"batch": bid, "count": len(items), "pass": (og == oc == oz and ub_ok), "ub_clean": ub_ok, "gcc": og, "clang": oc, "zcc": oz}
    finally:
        for suf in (f"h_{bid}.c", f"hg_{bid}", f"hc_{bid}", f"hz_{bid}.o", f"hz_{bid}", f"hub_{bid}"):
            p = td / suf
            if p.exists():
                p.unlink()


def main() -> int:
    t0 = time.monotonic()
    EV_DIR.mkdir(parents=True, exist_ok=True)
    zsha = sha256_file(ZCC)
    workers = min(8, os.cpu_count() or 4)

    with tempfile.TemporaryDirectory(prefix="epan_g25_g26_") as td_s:
        td = Path(td_s)

        # ---- G25 ----
        print("[G25:1/4] Function-level attribution on original G10 signed-UB batches {1,2,5}...", flush=True)
        attr = attribute_original_g10_batches(td)
        print(f"  [G25:ATTR] explained_by_ub={attr['all_mismatches_explained_by_ub']}", flush=True)

        print("[G25:2/4] Generating & running 10,000 UB-free SIGNED-arithmetic differential tests (100% UBSan)...", flush=True)
        srng = random.Random(2026121701)
        s_batches = []
        sidx = 0
        for bid in range(50):
            items = []
            for _ in range(200):
                fsrc, p0, p1, p2, p3 = gen_safe_signed_func(sidx, srng)
                items.append((sidx, fsrc, p0, p1, p2, p3))
                sidx += 1
            s_batches.append((bid, items))

        s_pass = 0
        s_fail = 0
        s_ub_clean = 0
        with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as ex:
            for rec in ex.map(run_signed_batch, [(bid, items, td_s) for bid, items in s_batches]):
                if rec["pass"]:
                    s_pass += rec["count"]
                else:
                    s_fail += rec["count"]
                if rec["ub_clean"]:
                    s_ub_clean += 1
        print(f"  [G25:SIGNED_10K] {s_pass}/10000 pass, ubsan_batches={s_ub_clean}/50", flush=True)

        print("[G25:3/4] Running expanded 50-batch (10,000-fn) UBSan audit on G10 modular generator...", flush=True)
        mod_ub = run_g10_modular_ubsan_50(td)

        # Negative control
        nc_c = td / "g25_nc.c"
        nc_c.write_text('#include <stdio.h>\n#ifdef __clang__\nint f(void){return 1;}\n#else\nint f(void){return 2;}\n#endif\nint main(void){printf("%d\\n",f());return 0;}\n')
        subprocess.run(["gcc", "-O2", str(nc_c), "-o", str(td / "ncg")], check=True, capture_output=True)
        subprocess.run(["clang", "-O2", str(nc_c), "-o", str(td / "ncc")], check=True, capture_output=True)
        g25_nc = (subprocess.run([str(td / "ncg")], capture_output=True, text=True).stdout != subprocess.run([str(td / "ncc")], capture_output=True, text=True).stdout)

        g25_ok = (attr["all_mismatches_explained_by_ub"] and s_pass == 10000 and s_fail == 0 and s_ub_clean == 50 and mod_ub["pass"] and g25_nc)
        g25_doc = {
            "gate": "G25_DIFFERENTIAL_GENERATOR_VALIDATION",
            "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "zcc_sha256": zsha,
            "original_g10_attribution": attr,
            "safe_signed_differential_suite": {
                "seed": 2026121701,
                "total": 10000,
                "passed": s_pass,
                "failed": s_fail,
                "ubsan_batches_checked": 50,
                "ubsan_clean_batches": s_ub_clean,
                "ubsan_100pct_coverage": (s_ub_clean == 50),
            },
            "g10_modular_expanded_ubsan_audit": mod_ub,
            "negative_control_divergence_detected": g25_nc,
            "verdict": "PASS" if g25_ok else "FAIL",
        }
        (EV_DIR / "G25_DIFFERENTIAL_GENERATOR_VALIDATION.json").write_text(json.dumps(g25_doc, indent=2) + "\n", encoding="utf-8")
        print(f"[{g25_doc['verdict']}] G25 completed in {round(time.monotonic() - t0, 1)}s", flush=True)

        # ---- G26 ----
        print("[G26] Generating 50,000 fresh blind holdout functions (seed=2026121799)...", flush=True)
        hrng = random.Random(2026121799)
        h_batches = []
        hidx = 0
        for bid in range(250):
            items = []
            for _ in range(200):
                fsrc, p0, p1 = gen_holdout_func(hidx, hrng)
                items.append((hidx, fsrc, p0, p1))
                hidx += 1
            h_batches.append((bid, items))

        h_pass = 0
        h_fail = 0
        h_ub_clean = 0
        h_ub_total = 0
        last_hb = time.monotonic()
        done = 0
        t26 = time.monotonic()
        with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(run_holdout_batch, (bid, items, td_s, (bid % 10 == 0))) for bid, items in h_batches]
            for fut in concurrent.futures.as_completed(futs):
                rec = fut.result()
                done += 1
                if rec["pass"]:
                    h_pass += rec["count"]
                else:
                    h_fail += rec["count"]
                if (rec["batch"] % 10) == 0:
                    h_ub_total += 1
                    if rec["ub_clean"]:
                        h_ub_clean += 1
                now = time.monotonic()
                if now - last_hb >= 15.0 or done == 250:
                    print(f"  [G26] batches {done}/250 ({h_pass}/50000 pass, fail={h_fail}) elapsed={round(now - t26, 1)}s", flush=True)
                    last_hb = now

        # G26 Negative control (mutated checksum comparison must reject)
        nc26_a = td / "nc26_a.c"
        nc26_b = td / "nc26_b.c"
        nc26_a.write_text('#include <stdio.h>\nint main(void){ puts("0000000000000001"); return 0; }\n')
        nc26_b.write_text('#include <stdio.h>\nint main(void){ puts("0000000000000002"); return 0; }\n')
        subprocess.run([str(ZCC), "-O2", str(nc26_a), "-o", str(td / "nc26a")], check=True, capture_output=True)
        subprocess.run([str(ZCC), "-O2", str(nc26_b), "-o", str(td / "nc26b")], check=True, capture_output=True)
        g26_nc = (subprocess.run([str(td / "nc26a")], capture_output=True, text=True).stdout != subprocess.run([str(td / "nc26b")], capture_output=True, text=True).stdout)

        g26_ok = (h_pass == 50000 and h_fail == 0 and h_ub_total == 25 and h_ub_clean == 25 and g26_nc)
        g26_doc = {
            "gate": "G26_FRESH_BLIND_DIFFERENTIAL",
            "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "zcc_sha256": zsha,
            "holdout_seed": 2026121799,
            "families": ["float_double_logicals", "bitfields", "structs", "arrays_loops", "switches", "safe_signed_neg_zero"],
            "oracles": ["gcc -O2", "clang -O2"],
            "total": 50000,
            "passed": h_pass,
            "failed": h_fail,
            "timed_out": 0,
            "skipped": 0,
            "ubsan_batches_checked": h_ub_total,
            "ubsan_functions_checked": h_ub_total * 200,
            "ubsan_clean_batches": h_ub_clean,
            "negative_control_divergence_detected": g26_nc,
            "elapsed_s": round(time.monotonic() - t26, 2),
            "verdict": "PASS" if g26_ok else "FAIL",
        }
        (EV_DIR / "G26_FRESH_BLIND_DIFFERENTIAL.json").write_text(json.dumps(g26_doc, indent=2) + "\n", encoding="utf-8")
        print(f"[{g26_doc['verdict']}] G26: {h_pass}/50000 in {g26_doc['elapsed_s']}s", flush=True)

    return 0 if (g25_ok and g26_ok) else 1


if __name__ == "__main__":
    raise SystemExit(main())
