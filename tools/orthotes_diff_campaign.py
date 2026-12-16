#!/usr/bin/env python3
"""
ORTHOTES INVARIANT OMEGA Phase D Differential Campaigns:
  - I15: 100,000 functions compiled & executed with zcc -O2 -fverify-opt-state (FATAL=1) vs gcc -O2 (+ clang -O2 spot)
  - I16: 1,000,000 functions compiled & executed (500 x 2,000 batches, 12 workers, disjoint seed) zcc -O2 vs gcc -O2
  - I17: 25,000 isolated fresh-holdout functions (distinct grammar & seed) vs gcc -O2 & clang -O2 + 1,000 pure-Python oracle check
Every worker authenticates SHA-256(zcc) before running.
Automatic bisection + I04 UBSan + I05 minimization + I06 isolation + I07 asm diff on any discrepancy.
Zero assert statements (-O -B safe).
"""

import argparse
import concurrent.futures
import datetime
import hashlib
import json
import os
import random
import subprocess
import sys
import tempfile
import time

ROOT = "/mnt/d/zcc-synergeia-wt"
EVIDENCE_DIR = os.path.join(ROOT, "evidence", "orthotes_omega")
MIN_DIR = os.path.join(EVIDENCE_DIR, "MINIMIZED_REPRODUCERS")

sys.path.insert(0, os.path.join(ROOT, "tools"))
import orthotes_engine as oe


HEADER = r'''#include <stdint.h>
#include <stdio.h>
#include <alloca.h>

typedef struct { int64_t x, y; } S16;
typedef struct { int32_t x, y; } S8;
typedef struct { S16 v; S8 sm; } Holder;

__attribute__((noinline))
static int64_t orth_helper(int64_t a, int64_t b, int64_t c, int64_t d,
                           int64_t e, int64_t f, int64_t g, int64_t h) {
    return (a ^ b) + (c - d) + ((e + f) & 0xFFFF) + (g * 3 + h);
}
'''


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def gen_expr(rng, vars_list, depth):
    if depth <= 0 or (depth <= 2 and rng.random() < 0.35):
        if rng.random() < 0.65:
            return rng.choice(vars_list)
        return str(rng.randint(-128, 255))
    lhs = gen_expr(rng, vars_list, depth - 1)
    rhs = gen_expr(rng, vars_list, depth - 1)
    op = rng.choice(["+", "-", "*", "&", "|", "^", "==", "!=", "<", ">"])
    if op == "*":
        return f"((int64_t)((int32_t)({lhs}) * (int32_t)({rhs})))"
    return f"((int64_t)({lhs}) {op} (int64_t)({rhs}))"


def gen_func(idx, rng):
    lines = [f"__attribute__((noinline)) uint64_t orth_fn_{idx}(int64_t p0, int64_t p1) {{"]
    lines.append("    int64_t a = p0 + 3, b = p1 ^ 7, c = (p0 - p1) | 1, d = (p0 + p1) & 255;")
    lines.append("    volatile int v = (int)(p0 & 63);")
    lines.append("    S16 s1 = {a, b}, s2 = {c, d};")
    lines.append("    S8 sm = {(int32_t)a, (int32_t)b};")
    lines.append("    int64_t *pa = &a;")
    vlist = ["a", "b", "c", "d", "p0", "p1"]
    mode = idx % 6

    lines.append(f"    int64_t k0 = {rng.randint(1, 31)}; int64_t k1 = k0 + {rng.randint(1, 15)}; int64_t k2 = (k1 * 3) ^ k0;")
    lines.append(f"    c += k2 + {gen_expr(rng, vlist, 3)};")

    if mode == 0:
        lines.append("    a = p0 + 11;")
        lines.append("    int64_t snap = *pa;")
        lines.append(f"    *pa = {gen_expr(rng, vlist, 2)};")
        lines.append("    b += a + snap;")
    elif mode == 1:
        lines.append("    Holder h; h.v = s1; h.sm = sm;")
        lines.append("    h.v = h.v;")
        lines.append("    s2 = h.v;")
        lines.append("    a ^= s2.x + s2.y + h.sm.x + h.sm.y;")
    elif mode == 2:
        asz = rng.choice([1, 7, 17, 33, 64])
        lines.append(f"    uint8_t *buf = (uint8_t *)alloca({asz});")
        lines.append(f"    buf[0] = (uint8_t)(a & 255); buf[{asz - 1}] = (uint8_t)(b & 255);")
        lines.append(f"    a += orth_helper(a, b, c, d, p0, p1, buf[0], buf[{asz - 1}]);")
    elif mode == 3:
        lines.append("    switch ((int)((p0 ^ p1) & 7)) {")
        for k in range(rng.randint(4, 8)):
            lines.append(f"        case {k}: c += {gen_expr(rng, vlist, 2)}; break;")
        lines.append("        default: c ^= 0x5a5a; break;")
        lines.append("    }")
    elif mode == 4:
        lines.append("    int step = 0;")
        lines.append("lbl_loop:")
        lines.append("    if (step >= 3) goto lbl_done;")
        lines.append(f"    d += ({gen_expr(rng, vlist, 2)}) & 0xFFFF;")
        lines.append("    step++;")
        lines.append("    goto lbl_loop;")
        lines.append("lbl_done:")
        lines.append("    a ^= d;")
    else:
        lines.append(f"    v = (int)({gen_expr(rng, vlist, 2)});")
        lines.append("    v = v + 5;")
        lines.append("    b += (int64_t)v;")
        lines.append(f"    if ({gen_expr(rng, vlist, 2)}) {{ d += 19; }} else {{ d -= 7; }}")

    lines.append("    return (uint64_t)(a * 131 + b * 17 + c * 7 + d + s1.x + s2.y + v);")
    lines.append("}")
    return "\n".join(lines)


def build_batch_items(start_idx, count, batch_seed):
    rng = random.Random(batch_seed)
    items = []
    for i in range(count):
        fi = start_idx + i
        fsrc = gen_func(fi, rng)
        p0 = rng.randint(-1000, 1000)
        p1 = rng.randint(-1000, 1000)
        items.append((fi, fsrc, p0, p1))
    return items


def compile_and_run_subset(zcc_bin, zcc_flags, items, td, tag, check_clang=False, env_extra=None, ubsan=False):
    driver = ["int main(void) {", "    uint64_t acc = 0x9e3779b97f4a7c15ULL;"]
    for fi, _, p0, p1 in items:
        driver.append(f"    {{ uint64_t r = orth_fn_{fi}({p0}LL, {p1}LL); acc = (acc * 1315423911ULL) ^ r; }}")
    driver.append('    printf("%016llx\\n", (unsigned long long)acc);')
    driver.append("    return 0;")
    driver.append("}")
    src = HEADER + "\n" + "\n".join(f for _, f, _, _ in items) + "\n" + "\n".join(driver) + "\n"
    c_file = os.path.join(td, f"{tag}.c")
    with open(c_file, "w") as f:
        f.write(src)

    bin_g = os.path.join(td, f"{tag}_g")
    obj_z = os.path.join(td, f"{tag}_z.o")
    bin_z = os.path.join(td, f"{tag}_z")

    gcc_flags = ["-O2", "-w"]
    if ubsan:
        gcc_flags = ["-O0", "-fsanitize=undefined", "-fno-sanitize-recover=all", "-w"]
    rg_c = subprocess.run(["gcc", *gcc_flags, "-o", bin_g, c_file], cwd=td, capture_output=True, text=True, timeout=90)
    if rg_c.returncode != 0:
        return "GCC_COMPILE_FAIL", rg_c.stderr, src, None

    env = dict(os.environ)
    if env_extra:
        env.update(env_extra)
    rz_c = subprocess.run([zcc_bin, *zcc_flags, "-c", "-o", obj_z, c_file], cwd=td, env=env, capture_output=True, text=True, timeout=90)
    if rz_c.returncode != 0:
        return "ZCC_COMPILE_FAIL", rz_c.stderr, src, None
    rl_z = subprocess.run(["gcc", "-no-pie", "-o", bin_z, obj_z], cwd=td, capture_output=True, text=True, timeout=60)
    if rl_z.returncode != 0:
        return "ZCC_LINK_FAIL", rl_z.stderr, src, None

    run_env = dict(os.environ)
    if ubsan:
        run_env["UBSAN_OPTIONS"] = "halt_on_error=1:abort_on_error=1"
    og_r = subprocess.run([bin_g], cwd=td, env=run_env, capture_output=True, text=True, timeout=30)
    if og_r.returncode != 0:
        return "GCC_RUN_FAIL", og_r.stderr, src, None
    oz_r = subprocess.run([bin_z], cwd=td, capture_output=True, text=True, timeout=30)
    if oz_r.returncode != 0:
        return og_r.stdout.strip(), f"ZCC_RUN_FAIL(rc={oz_r.returncode})", src, None

    oc = None
    if check_clang:
        bin_c = os.path.join(td, f"{tag}_c")
        rc_c = subprocess.run(["clang", "-O2", "-w", "-o", bin_c, c_file], cwd=td, capture_output=True, text=True, timeout=90)
        if rc_c.returncode != 0:
            return og_r.stdout.strip(), oz_r.stdout.strip(), src, "CLANG_COMPILE_FAIL"
        oc_r = subprocess.run([bin_c], cwd=td, capture_output=True, text=True, timeout=30)
        oc = oc_r.stdout.strip()

    return og_r.stdout.strip(), oz_r.stdout.strip(), src, oc


def bisect_and_analyze(zcc_bin, zcc_flags, td, tag, items, env_extra=None, check_clang=False):
    if len(items) == 1:
        fi, _, _, _ = items[0]
        og, oz, src, oc = compile_and_run_subset(zcc_bin, zcc_flags, items, td, f"{tag}_s_{fi}", check_clang=check_clang, env_extra=env_extra)
        clang_mismatch = bool(check_clang and (oc != og or oc != oz or oc == "CLANG_COMPILE_FAIL"))
        if og != oz or clang_mismatch:
            os.makedirs(MIN_DIR, exist_ok=True)
            orig_p = os.path.join(MIN_DIR, f"original_diff_{fi}.c")
            min_p = os.path.join(MIN_DIR, f"minimized_diff_{fi}.c")
            with open(orig_p, "w") as f:
                f.write(src)
            ub = oe.check_defined_behavior_i04(orig_p)
            is_ub = (ub["classification"] == "SANITIZER_CONFIRMED_UB")
            if is_ub:
                cls = "SANITIZER_CONFIRMED_UB"
            elif clang_mismatch:
                cls = "ORACLE_DISAGREEMENT"
            elif ub["ub_free"]:
                cls = "CONFIRMED_WRONG_CODE"
            else:
                cls = ub["classification"]
            min_src = oe.delta_minimize_i05(zcc_bin, zcc_flags, src) if (not is_ub and og != oz) else src
            with open(min_p, "w") as f:
                f.write(min_src)
            iso = oe.isolate_passes_i06(zcc_bin, min_p) if (not is_ub and og != oz) else None
            culprit = iso.get("bisection_culprit") if iso else None
            asm_d = oe.semantic_asm_diff_i07_i08(zcc_bin, zcc_flags, zcc_bin, ["-O2", culprit or "-fno-loadstore"], min_p) if (not is_ub and og != oz) else None
            return [{
                "func_id": fi,
                "classification": cls,
                "gcc_out": og,
                "zcc_out": oz,
                "clang_out": oc,
                "ub_classification": ub["classification"],
                "sanitizer_diagnostic": ub.get("diagnostic", ""),
                "original_file": os.path.relpath(orig_p, ROOT),
                "minimized_file": os.path.relpath(min_p, ROOT),
                "isolation": iso,
                "asm_diff": asm_d,
            }]
        return []
    mid = len(items) // 2
    repros = []
    for sub_tag, sub in ((f"{tag}_L", items[:mid]), (f"{tag}_R", items[mid:])):
        og, oz, _, oc = compile_and_run_subset(zcc_bin, zcc_flags, sub, td, sub_tag, check_clang=check_clang, env_extra=env_extra)
        sub_clang_bad = bool(check_clang and (oc != og or oc != oz or oc == "CLANG_COMPILE_FAIL"))
        if og != oz or sub_clang_bad:
            repros.extend(bisect_and_analyze(zcc_bin, zcc_flags, td, sub_tag, sub, env_extra=env_extra, check_clang=check_clang))
    return repros


def worker_run_batch(args_tuple):
    (b, total_b, count, zcc_bin, expected_sha, zcc_flags, base_seed, check_clang, env_extra, use_ubsan) = args_tuple
    actual_sha = sha256_file(zcc_bin)
    if actual_sha != expected_sha:
        raise RuntimeError(f"Compiler authentication failed in worker batch {b}: {actual_sha} != {expected_sha}")

    start_idx = b * count
    items = build_batch_items(start_idx, count, (base_seed * 1000003) ^ (b + 17))
    with tempfile.TemporaryDirectory(prefix=f"orth_b{b}_") as td:
        og, oz, _, oc = compile_and_run_subset(
            zcc_bin, zcc_flags, items, td, f"b{b:04d}",
            check_clang=check_clang, env_extra=env_extra, ubsan=use_ubsan,
        )
        clang_ok = True if not check_clang else (oc == og and oc == oz and oc != "CLANG_COMPILE_FAIL")
        if og == oz and og not in ("GCC_COMPILE_FAIL", "GCC_RUN_FAIL") and clang_ok:
            return len(items), 0, [], clang_ok, check_clang
        repros = bisect_and_analyze(zcc_bin, zcc_flags, td, f"b{b:04d}", items, env_extra=env_extra, check_clang=check_clang)
        if not repros and (og != oz or not clang_ok):
            repros = [{
                "batch": b,
                "classification": "ORACLE_DISAGREEMENT" if not clang_ok else "UNEXPLAINED_DISCREPANCY",
                "gcc_out": og,
                "zcc_out": oz,
                "clang_out": oc,
                "error": f"batch discrepancy without isolated single reproducer: og={og} oz={oz} oc={oc}",
            }]
        ub_cnt = sum(1 for r in repros if r.get("ub_classification") == "SANITIZER_CONFIRMED_UB")
        real_fails = len(repros) - ub_cnt
        return len(items) - len(repros), real_fails, repros, clang_ok, check_clang


def run_stage(name, total_funcs, batch_size, workers, zcc_bin, expected_sha, zcc_flags, seed,
              clang_spot_batches=0, env_extra=None, ubsan_sample_batches=2):
    n_batches = (total_funcs + batch_size - 1) // batch_size
    tasks = []
    for b in range(n_batches):
        cnt = min(batch_size, total_funcs - b * batch_size)
        do_clang = (b < clang_spot_batches)
        do_ub = (b < ubsan_sample_batches)
        tasks.append((b, n_batches, cnt, zcc_bin, expected_sha, zcc_flags, seed, do_clang, env_extra, do_ub))

    passed = 0
    failed = 0
    clang_spot_checked = 0
    clang_spot_matched = 0
    findings = []
    t0 = time.time()
    last_hb = t0

    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(worker_run_batch, t) for t in tasks]
        for done_i, fut in enumerate(concurrent.futures.as_completed(futs), 1):
            p, f, rep, cok, was_clang = fut.result()
            passed += p
            failed += f
            if was_clang:
                clang_spot_checked += 1
                if cok:
                    clang_spot_matched += 1
            findings.extend(rep)
            now = time.time()
            if now - last_hb >= 15.0 or done_i == n_batches:
                rate = (passed + failed) / max(0.01, now - t0)
                print(f"[{name}] {done_i}/{n_batches} batches | funcs={passed + failed}/{total_funcs} | pass={passed} fail={failed} | {rate:.0f} fn/s | elapsed={now - t0:.1f}s", flush=True)
                last_hb = now

    ub_exclusions = [
        {
            "func_id": r.get("func_id"),
            "classification": r.get("ub_classification"),
            "sanitizer_diagnostic": r.get("sanitizer_diagnostic", ""),
            "original_file": r.get("original_file", ""),
        }
        for r in findings if r.get("ub_classification") == "SANITIZER_CONFIRMED_UB"
    ]
    ub_excluded = len(ub_exclusions)
    real_mismatches = [r for r in findings if r.get("ub_classification") != "SANITIZER_CONFIRMED_UB"]
    oracle_disagreements = sum(1 for r in real_mismatches if r.get("classification") == "ORACLE_DISAGREEMENT")
    unexplained_exclusions = sum(
        1 for r in ub_exclusions if not r.get("sanitizer_diagnostic")
    )
    ok = (
        len(real_mismatches) == 0
        and oracle_disagreements == 0
        and unexplained_exclusions == 0
        and failed == 0
        and clang_spot_checked == clang_spot_matched
        and passed >= total_funcs - ub_excluded
    )
    return {
        "name": name,
        "zcc_sha256": expected_sha,
        "flags": zcc_flags,
        "seed": seed,
        "batch_size": batch_size,
        "batches": n_batches,
        "clang_spot_batches": clang_spot_batches,
        "clang_spot_checked": clang_spot_checked,
        "clang_spot_matched": clang_spot_matched,
        "oracle_disagreements": oracle_disagreements,
        "ubsan_sample_batches": ubsan_sample_batches,
        "functions_targeted": total_funcs,
        "functions_passed": passed,
        "functions_excluded_ub": ub_excluded,
        "unexplained_exclusions": unexplained_exclusions,
        "ub_exclusions": ub_exclusions,
        "confirmed_wrong_code": len(real_mismatches) - oracle_disagreements,
        "findings": real_mismatches,
        "elapsed_s": round(time.time() - t0, 2),
        "verdict": "PASS" if ok else "FAIL",
    }


HOLDOUT_FAMILIES = [
    "F0_nested_loops_branch",
    "F1_array_sib_indexing",
    "F2_pointer_aliasing_volatile",
    "F3_width_sign_zero_ext",
    "F4_deep_expr_r10_pressure",
    "F5_switch_and_setcc_chains",
    "F6_struct_bitfield_abi",
    "F7_loop_inc_stride_shifts",
]

HOLDOUT_HELPER_HDR = r'''#include <stdint.h>
#include <stdio.h>
typedef struct { uint64_t a; uint32_t b; int16_t c; uint8_t d; } HoldRec;
__attribute__((noinline))
static uint64_t hold_abi_callee(uint64_t r0, uint64_t r1, uint32_t r2, int32_t r3, uint64_t r4, uint64_t r5, uint64_t s6, int16_t s7) {
    return (r0 * 3ULL + (r1 ^ (uint64_t)r2) + (uint64_t)(int64_t)r3 + (r4 >> 2) + (r5 & 0xFFFFULL) + s6 * 7ULL + (uint64_t)(int64_t)s7);
}
'''


def eval_holdout_func_python(fam, idx, p0, p1, consts):
    """Independent pure-Python semantic oracle covering all 8 structurally distinct holdout families."""
    M64 = 0xFFFFFFFFFFFFFFFF
    M32 = 0xFFFFFFFF
    M16 = 0xFFFF
    M8 = 0xFF
    def u64(x): return x & M64
    def u32(x): return x & M32
    def s64(x):
        x &= M64
        return x - (1 << 64) if (x & (1 << 63)) else x
    def s32(x):
        x &= M32
        return x - (1 << 32) if (x & (1 << 31)) else x
    def s16(x):
        x &= M16
        return x - (1 << 16) if (x & (1 << 15)) else x
    def s8(x):
        x &= M8
        return x - (1 << 8) if (x & (1 << 7)) else x

    k0, k1, k2, k3, sh = consts
    ua = u64(p0 + k0)
    ub = u64(p1 ^ k1)

    if fam == 0:
        acc = u64(ua ^ ub)
        for i in range(4):
            for j in range(3):
                if ((acc + i + j) & 3) == 0:
                    acc = u64(acc + u64(ua & M16) + i * k2)
                else:
                    acc = u64(acc ^ u64((ub >> sh) + j * k3))
        return u64(acc + k0 * 17)
    if fam == 1:
        arr = [0] * 8
        for i in range(8):
            arr[i] = u32((ua + i * k0 + (ub & 31)) & M32)
        total = 0
        for i in range(4):
            j = (i * 2 + (k1 & 1)) & 7
            val = arr[j]
            arr[j] = u32(val + k2)
            total = u64(total + val * (i + 1) + arr[(j + 3) & 7])
        return u64(total ^ ua ^ ub)
    if fam == 2:
        x = u64(ua)
        y = u64(ub)
        v = u32((x ^ y) & M32)
        if ((p0 ^ p1) & 1) == 0:
            x = u64(x + v + k0)
        else:
            y = u64(y + v + k1)
        x = u64(x ^ u64(v + k2))
        y = u64(y + u64(x & M16) + k3)
        return u64(x * 13 + y * 29 + v)
    if fam == 3:
        b8 = (ua ^ k0) & M8
        sb8 = s8(b8)
        w16 = (ub + k1) & M16
        sw16 = s16(w16)
        d32 = u32((u64(b8) * 131 + u64(w16) + k2) & M32)
        sd32 = s32(d32)
        return u64(u64(sb8) + u64(b8) * 3 + u64(sw16) * 5 + u64(w16) + u64(sd32) + u64(d32) + k3)
    if fam == 4:
        e0 = u64(ua + k0)
        e1 = u64(ub ^ k1)
        e2 = u64((e0 & M32) + (e1 >> sh) + k2)
        e3 = u64((e0 ^ e1) + (e2 * k3))
        comb = u64(u64(e0 + e1) - u64(e2 ^ e3) + u64((e0 & 0xFF) * (e1 & 0xFF) + (e2 ^ k0) * (k1 + 3)))
        return u64(comb ^ u64(s32(e0) * s32(e1) + s32(e2)))
    if fam == 5:
        sel = ((ua ^ ub) + k0) & 7
        c = ua
        if sel == 0: c = u64(c + k1)
        elif sel == 1: c = u64(c ^ k2)
        elif sel == 2: c = u64(c - k3)
        elif sel == 3: c = u64(c + (ub & M16))
        elif sel == 4: c = u64(c ^ (k1 * 7))
        elif sel == 5: c = u64(c + (k2 << sh))
        else: c = u64(c + 99)
        f1 = 1 if (u32(c) < u32(ub)) else 0
        f2 = 1 if (s32(ua) <= s32(ub)) else 0
        f3 = 1 if (u32(c) == (k3 & 7)) else 0
        res = c
        if f1: res = u64(res + 101)
        if not f2: res = u64(res ^ 0x333)
        if f3: res = u64(res + k0)
        return u64(res)
    if fam == 6:
        rec_a = ua
        rec_b = u32((ub + k0) & M32)
        rec_c = s16((p0 - k1) & M16)
        rec_d = (k2 ^ (p1 & M8)) & M8
        called = u64(
            u64(rec_a * 3)
            + u64(ub ^ u64(rec_b))
            + u64(s32(ub + k3))
            + u64(rec_a >> 2)
            + u64(ub & M16)
            + u64(rec_c) * 7
            + u64(s16(rec_d))
        )
        return u64(called ^ u64(rec_b + k3))
    # fam == 7
    acc = ua
    idx_var = s32(k0 & 15)
    for step in range(4):
        idx_var = s32(idx_var + 3 - (k1 & 1))
        shv = (step + sh) & 7
        acc = u64(acc + u64(s32(idx_var) * 19) + u64((ub >> shv) ^ k2))
    return u64(acc + u64(s32(idx_var)) + k3)


def gen_holdout_func_c(fam, idx, p0, p1, consts):
    k0, k1, k2, k3, sh = consts
    if fam == 0:
        return f'''__attribute__((noinline)) uint64_t hold_fn_{idx}(int64_t p0, int64_t p1) {{
    uint64_t ua = (uint64_t)p0 + {k0}ULL, ub = (uint64_t)p1 ^ {k1}ULL, acc = ua ^ ub;
    for (int i = 0; i < 4; i++) {{
        for (int j = 0; j < 3; j++) {{
            if (((acc + (uint64_t)i + (uint64_t)j) & 3ULL) == 0ULL) {{
                acc += (ua & 0xFFFFULL) + (uint64_t)(i * {k2});
            }} else {{
                acc ^= ((ub >> {sh}) + (uint64_t)(j * {k3}));
            }}
        }}
    }}
    return acc + {k0 * 17}ULL;
}}'''
    if fam == 1:
        return f'''__attribute__((noinline)) uint64_t hold_fn_{idx}(int64_t p0, int64_t p1) {{
    uint64_t ua = (uint64_t)p0 + {k0}ULL, ub = (uint64_t)p1 ^ {k1}ULL;
    uint32_t arr[8];
    for (int i = 0; i < 8; i++) arr[i] = (uint32_t)(ua + (uint64_t)i * {k0}ULL + (ub & 31ULL));
    uint64_t total = 0;
    for (int i = 0; i < 4; i++) {{
        int j = (i * 2 + ({k1} & 1)) & 7;
        uint32_t val = arr[j];
        arr[j] = val + {k2}U;
        total += (uint64_t)val * (uint64_t)(i + 1) + (uint64_t)arr[(j + 3) & 7];
    }}
    return (total ^ ua ^ ub);
}}'''
    if fam == 2:
        return f'''__attribute__((noinline)) uint64_t hold_fn_{idx}(int64_t p0, int64_t p1) {{
    uint64_t x = (uint64_t)p0 + {k0}ULL, y = (uint64_t)p1 ^ {k1}ULL;
    uint64_t *px = &x, *py = &y;
    volatile uint32_t v = (uint32_t)((x ^ y) & 0xFFFFFFFFULL);
    if (((p0 ^ p1) & 1) == 0) *px += (uint64_t)v + {k0}ULL;
    else *py += (uint64_t)v + {k1}ULL;
    *px ^= (uint64_t)v + {k2}ULL;
    *py += (*px & 0xFFFFULL) + {k3}ULL;
    return (x * 13ULL + y * 29ULL + (uint64_t)v);
}}'''
    if fam == 3:
        return f'''__attribute__((noinline)) uint64_t hold_fn_{idx}(int64_t p0, int64_t p1) {{
    uint64_t ua = (uint64_t)p0 + {k0}ULL, ub = (uint64_t)p1 ^ {k1}ULL;
    uint8_t b8 = (uint8_t)((ua ^ {k0}ULL) & 0xFFULL);
    int8_t sb8 = (int8_t)b8;
    uint16_t w16 = (uint16_t)((ub + {k1}ULL) & 0xFFFFULL);
    int16_t sw16 = (int16_t)w16;
    uint32_t d32 = (uint32_t)((uint64_t)b8 * 131ULL + (uint64_t)w16 + {k2}ULL);
    int32_t sd32 = (int32_t)d32;
    return (uint64_t)(int64_t)sb8 + (uint64_t)b8 * 3ULL + (uint64_t)(int64_t)sw16 * 5ULL + (uint64_t)w16 + (uint64_t)(int64_t)sd32 + (uint64_t)d32 + {k3}ULL;
}}'''
    if fam == 4:
        return f'''__attribute__((noinline)) uint64_t hold_fn_{idx}(int64_t p0, int64_t p1) {{
    uint64_t ua = (uint64_t)p0 + {k0}ULL, ub = (uint64_t)p1 ^ {k1}ULL;
    uint64_t e0 = ua + {k0}ULL, e1 = ub ^ {k1}ULL;
    uint64_t e2 = (e0 & 0xFFFFFFFFULL) + (e1 >> {sh}) + {k2}ULL;
    uint64_t e3 = (e0 ^ e1) + (e2 * {k3}ULL);
    uint64_t comb = (e0 + e1) - (e2 ^ e3) + ((e0 & 0xFFULL) * (e1 & 0xFFULL) + (e2 ^ {k0}ULL) * {k1 + 3}ULL);
    return comb ^ (uint64_t)((int64_t)(int32_t)e0 * (int64_t)(int32_t)e1 + (int64_t)(int32_t)e2);
}}'''
    if fam == 5:
        return f'''__attribute__((noinline)) uint64_t hold_fn_{idx}(int64_t p0, int64_t p1) {{
    uint64_t ua = (uint64_t)p0 + {k0}ULL, ub = (uint64_t)p1 ^ {k1}ULL;
    uint64_t c = ua;
    switch ((int)(((ua ^ ub) + {k0}ULL) & 7ULL)) {{
        case 0: c += {k1}ULL; break;
        case 1: c ^= {k2}ULL; break;
        case 2: c -= {k3}ULL; break;
        case 3: c += (ub & 0xFFFFULL); break;
        case 4: c ^= {k1 * 7}ULL; break;
        case 5: c += ({k2}ULL << {sh}); break;
        default: c += 99ULL; break;
    }}
    int f1 = ((uint32_t)c < (uint32_t)ub);
    int f2 = ((int32_t)ua <= (int32_t)ub);
    int f3 = ((uint32_t)c == ({k3}U & 7U));
    uint64_t res = c;
    if (f1) res += 101ULL;
    if (!f2) res ^= 0x333ULL;
    if (f3) res += {k0}ULL;
    return res;
}}'''
    if fam == 6:
        return f'''__attribute__((noinline)) uint64_t hold_fn_{idx}(int64_t p0, int64_t p1) {{
    uint64_t ua = (uint64_t)p0 + {k0}ULL, ub = (uint64_t)p1 ^ {k1}ULL;
    HoldRec rec = {{ ua, (uint32_t)(ub + {k0}ULL), (int16_t)((p0 - {k1}) & 0xFFFF), (uint8_t)(({k2} ^ (p1 & 255)) & 255) }};
    uint64_t called = hold_abi_callee(rec.a, ub, rec.b, (int32_t)(ub + {k3}ULL), rec.a, ub, (uint64_t)(int64_t)rec.c, (int16_t)rec.d);
    return called ^ (uint64_t)(rec.b + {k3}U);
}}'''
    return f'''__attribute__((noinline)) uint64_t hold_fn_{idx}(int64_t p0, int64_t p1) {{
    uint64_t ua = (uint64_t)p0 + {k0}ULL, ub = (uint64_t)p1 ^ {k1}ULL, acc = ua;
    int32_t iv = (int32_t)({k0} & 15);
    for (int step = 0; step < 4; step++) {{
        iv += (3 - ({k1} & 1));
        int shv = (step + {sh}) & 7;
        acc += (uint64_t)((int64_t)iv * 19LL) + ((ub >> shv) ^ {k2}ULL);
    }}
    return acc + (uint64_t)(int64_t)iv + {k3}ULL;
}}'''


def _run_holdout_batch(args_tuple):
    b, batch_size, zcc_bin, expected_sha = args_tuple
    if sha256_file(zcc_bin) != expected_sha:
        raise RuntimeError(f"zcc SHA-256 mismatch in holdout batch {b}")
    rng = random.Random((998877665 * 1000003) ^ (b + 11))
    fns = []
    calls = []
    py_expected = 0x123456789ABCDEF0
    do_py = (b in (0, 1, 2, 3))  # 4 x 500 = 2,000 functions cross-checked across all 8 families
    py_checked = 0
    fam_counts = {name: 0 for name in HOLDOUT_FAMILIES}
    for j in range(batch_size):
        idx = b * batch_size + j
        fam = idx % len(HOLDOUT_FAMILIES)
        fam_counts[HOLDOUT_FAMILIES[fam]] += 1
        k0 = rng.randint(1, 500)
        k1 = rng.randint(1, 500)
        k2 = rng.randint(1, 500)
        k3 = rng.randint(1, 500)
        sh = rng.randint(1, 15)
        p0 = rng.randint(-50000, 50000)
        p1 = rng.randint(-50000, 50000)
        if do_py:
            r_py = eval_holdout_func_python(fam, idx, p0, p1, (k0, k1, k2, k3, sh))
            py_expected = ((py_expected * 1315423911) ^ r_py) & ((1 << 64) - 1)
            py_checked += 1
        fns.append(gen_holdout_func_c(fam, idx, p0, p1, (k0, k1, k2, k3, sh)))
        calls.append(f"    acc = (acc * 1315423911ULL) ^ hold_fn_{idx}({p0}LL, {p1}LL);")

    src = HOLDOUT_HELPER_HDR + "\n" + "\n".join(fns) + "\nint main(void) {\n    uint64_t acc = 0x123456789ABCDEF0ULL;\n" + "\n".join(calls) + '\n    printf("%016llx\\n", (unsigned long long)acc);\n    return 0;\n}\n'
    with tempfile.TemporaryDirectory(prefix=f"orth_h_{b}_") as td:
        cf = os.path.join(td, f"h_{b}.c")
        open(cf, "w").write(src)
        bg = os.path.join(td, "hg")
        bc = os.path.join(td, "hc")
        oz = os.path.join(td, "hz.o")
        bz = os.path.join(td, "hz")
        subprocess.run(["gcc", "-O2", "-w", cf, "-o", bg], check=True, timeout=60)
        subprocess.run(["clang", "-O2", "-w", cf, "-o", bc], check=True, timeout=60)
        env_f = dict(os.environ, ZCC_VERIFY_OPT_STATE_FATAL="1")
        subprocess.run([zcc_bin, "-O2", "-fverify-opt-state", "-c", cf, "-o", oz], env=env_f, check=True, timeout=60)
        subprocess.run(["gcc", "-no-pie", oz, "-o", bz], check=True, timeout=45)

        og = subprocess.run([bg], capture_output=True, text=True, check=True, timeout=15).stdout.strip()
        oc = subprocess.run([bc], capture_output=True, text=True, check=True, timeout=15).stdout.strip()
        oz_out = subprocess.run([bz], capture_output=True, text=True, check=True, timeout=15).stdout.strip()
        py_hex = f"{py_expected:016x}" if do_py else None
        ok = (og == oc == oz_out) and (not do_py or oz_out == py_hex)
        return batch_size if ok else 0, py_checked, (0 if (not do_py or oz_out == py_hex) else 1), (0 if og == oc else 1), fam_counts, (None if ok else {"batch": b, "gcc": og, "clang": oc, "zcc": oz_out, "py": py_hex})


def run_fresh_holdout_i17(zcc_bin, expected_sha, workers=12):
    """I17: 25,000 8-family holdout functions (50 x 500) vs gcc -O2 & clang -O2 + 2,000 Python 3rd-oracle check."""
    print("[I17] Starting 25,000 fresh 8-family holdout functions (50 x 500, distinct grammar & seed)...", flush=True)
    total = 25000
    batch_size = 500
    n_batches = total // batch_size

    py_checked = 0
    py_mismatches = 0
    oracle_disagreements = 0
    total_passed = 0
    family_totals = {name: 0 for name in HOLDOUT_FAMILIES}
    findings = []
    t0 = time.time()

    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(_run_holdout_batch, (b, batch_size, zcc_bin, expected_sha)) for b in range(n_batches)]
        for idx_done, fut in enumerate(concurrent.futures.as_completed(futs), 1):
            p, pc, pm, odis, fcnt, err = fut.result()
            total_passed += p
            py_checked += pc
            py_mismatches += pm
            oracle_disagreements += odis
            for k, v in fcnt.items():
                family_totals[k] += v
            if err:
                findings.append(err)
            if idx_done % 10 == 0 or idx_done == n_batches:
                print(f"[I17] {idx_done}/{n_batches} batches | passed={total_passed}/{total} | py2k={py_checked} | elapsed={time.time() - t0:.1f}s", flush=True)

    doc = {
        "gate": "I17",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_sha256": expected_sha,
        "seed": 998877665,
        "generator_families": HOLDOUT_FAMILIES,
        "family_function_counts": family_totals,
        "total_functions": total,
        "passed_functions": total_passed,
        "oracles": ["gcc -O2", "clang -O2", "pure_python_3rd_oracle_2000"],
        "python_oracle_checked": py_checked,
        "python_oracle_mismatches": py_mismatches,
        "oracle_disagreements": oracle_disagreements,
        "findings": findings,
        "elapsed_s": round(time.time() - t0, 2),
        "verdict": "PASS" if (total_passed == total and py_mismatches == 0 and oracle_disagreements == 0 and len(findings) == 0) else "FAIL",
    }
    out_p = os.path.join(EVIDENCE_DIR, "FRESH_HOLDOUT_RESULTS.json")
    with open(out_p, "w") as f:
        json.dump(doc, f, indent=2)
    print(f"I17 verdict={doc['verdict']} ({total_passed}/{total}, py1k_mismatch={py_mismatches})", flush=True)
    return doc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--skip-i15", action="store_true")
    ap.add_argument("--skip-i16", action="store_true")
    ap.add_argument("--skip-i17", action="store_true")
    args = ap.parse_args()

    zcc_bin = os.path.join(ROOT, "zcc")
    expected_sha = sha256_file(zcc_bin)
    print(f"[DIFF] Authenticated compiler zcc={expected_sha}", flush=True)

    trace_path = os.path.join(EVIDENCE_DIR, "OPTIMIZER_STATE_TRANSITIONS.jsonl")

    i15_res = None
    if not args.skip_i15:
        print("[I15] Running 100,000 functions with -O2 -fverify-opt-state (200 x 500, FATAL=1)...", flush=True)
        i15_res = run_stage(
            "I15_100K_SHADOW_VERIFIED", 100000, 500, args.workers, zcc_bin, expected_sha,
            ["-O2", "-fverify-opt-state"], seed=20261216, clang_spot_batches=5,
            env_extra={"ZCC_VERIFY_OPT_STATE_FATAL": "1"}, ubsan_sample_batches=2,
        )

    i16_res = None
    if not args.skip_i16:
        print("[I16] Running 1,000,000 extended differential functions (2000 x 500)...", flush=True)
        i16_res = run_stage(
            "I16_1M_DIFFERENTIAL", 1000000, 500, args.workers, zcc_bin, expected_sha,
            ["-O2"], seed=88881216, clang_spot_batches=5, env_extra=None, ubsan_sample_batches=2,
        )

    if i15_res or i16_res:
        diff_doc = {
            "gate": "I15_I16",
            "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "zcc_sha256": expected_sha,
            "i15_100k_shadow_verified": i15_res,
            "i16_1m_extended_differential": i16_res,
            "verdict": "PASS" if ((not i15_res or i15_res["verdict"] == "PASS") and (not i16_res or i16_res["verdict"] == "PASS")) else "FAIL",
        }
        with open(os.path.join(EVIDENCE_DIR, "DIFFERENTIAL_RESULTS.json"), "w") as f:
            json.dump(diff_doc, f, indent=2)
        if diff_doc["verdict"] != "PASS":
            raise RuntimeError("I15/I16 differential campaign failed!")

    if not args.skip_i17:
        hdoc = run_fresh_holdout_i17(zcc_bin, expected_sha, workers=args.workers)
        if hdoc["verdict"] != "PASS":
            raise RuntimeError("I17 fresh holdout campaign failed!")


if __name__ == "__main__":
    main()
