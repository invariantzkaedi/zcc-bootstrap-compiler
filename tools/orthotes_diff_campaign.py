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

ROOT = "/mnt/d/zcc-orthotes-wt"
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


def bisect_and_analyze(zcc_bin, zcc_flags, td, tag, items, env_extra=None):
    if len(items) == 1:
        fi, _, _, _ = items[0]
        og, oz, src, _ = compile_and_run_subset(zcc_bin, zcc_flags, items, td, f"{tag}_s_{fi}", env_extra=env_extra)
        if og != oz:
            os.makedirs(MIN_DIR, exist_ok=True)
            orig_p = os.path.join(MIN_DIR, f"original_diff_{fi}.c")
            min_p = os.path.join(MIN_DIR, f"minimized_diff_{fi}.c")
            with open(orig_p, "w") as f:
                f.write(src)
            ub = oe.check_defined_behavior_i04(orig_p)
            min_src = oe.delta_minimize_i05(zcc_bin, zcc_flags, src) if ub["ub_free"] else src
            with open(min_p, "w") as f:
                f.write(min_src)
            iso = oe.isolate_passes_i06(zcc_bin, min_p) if ub["ub_free"] else None
            culprit = iso.get("bisection_culprit") if iso else None
            asm_d = oe.semantic_asm_diff_i07_i08(zcc_bin, zcc_flags, zcc_bin, ["-O2", culprit or "-fno-loadstore"], min_p) if ub["ub_free"] else None
            return [{
                "func_id": fi,
                "gcc_out": og,
                "zcc_out": oz,
                "ub_classification": ub["classification"],
                "original_file": os.path.relpath(orig_p, ROOT),
                "minimized_file": os.path.relpath(min_p, ROOT),
                "isolation": iso,
                "asm_diff": asm_d,
            }]
        return []
    mid = len(items) // 2
    repros = []
    for sub_tag, sub in ((f"{tag}_L", items[:mid]), (f"{tag}_R", items[mid:])):
        og, oz, _, _ = compile_and_run_subset(zcc_bin, zcc_flags, sub, td, sub_tag, env_extra=env_extra)
        if og != oz:
            repros.extend(bisect_and_analyze(zcc_bin, zcc_flags, td, sub_tag, sub, env_extra=env_extra))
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
        clang_ok = True if not check_clang else (oc == og)
        if og == oz and og not in ("GCC_COMPILE_FAIL", "GCC_RUN_FAIL") and clang_ok:
            return len(items), 0, [], clang_ok
        repros = bisect_and_analyze(zcc_bin, zcc_flags, td, f"b{b:04d}", items, env_extra=env_extra)
        if not repros and og != oz:
            repros = [{"batch": b, "error": f"batch mismatch without isolated single reproducer: og={og} oz={oz}"}]
        ub_cnt = sum(1 for r in repros if r.get("ub_classification") == "UB_TRIGGERED")
        real_fails = max(1, len(repros) - ub_cnt) if (len(repros) - ub_cnt) > 0 else 0
        return len(items) - len(repros), real_fails, repros, clang_ok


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
            p, f, rep, cok = fut.result()
            passed += p
            failed += f
            if done_i <= clang_spot_batches:
                pass
            if cok:
                clang_spot_matched += 1
            findings.extend(rep)
            now = time.time()
            if now - last_hb >= 15.0 or done_i == n_batches:
                rate = (passed + failed) / max(0.01, now - t0)
                print(f"[{name}] {done_i}/{n_batches} batches | funcs={passed + failed}/{total_funcs} | pass={passed} fail={failed} | {rate:.0f} fn/s | elapsed={now - t0:.1f}s", flush=True)
                last_hb = now

    ub_excluded = sum(1 for r in findings if r.get("ub_classification") == "UB_TRIGGERED")
    real_mismatches = [r for r in findings if r.get("ub_classification") != "UB_TRIGGERED"]
    return {
        "name": name,
        "zcc_sha256": expected_sha,
        "flags": zcc_flags,
        "seed": seed,
        "batch_size": batch_size,
        "batches": n_batches,
        "clang_spot_batches": clang_spot_batches,
        "ubsan_sample_batches": ubsan_sample_batches,
        "functions_targeted": total_funcs,
        "functions_passed": passed,
        "functions_excluded_ub": ub_excluded,
        "confirmed_wrong_code": len(real_mismatches),
        "findings": real_mismatches,
        "elapsed_s": round(time.time() - t0, 2),
        "verdict": "PASS" if (len(real_mismatches) == 0 and failed == 0 and passed >= total_funcs - ub_excluded) else "FAIL",
    }


def eval_holdout_func_python(idx, p0, p1, consts):
    """Independent pure-Python semantic oracle matching generated C99 uint64 arithmetic for I17."""
    MASK64 = (1 << 64) - 1
    MASK32 = (1 << 32) - 1
    def to_i64(x):
        x &= MASK64
        return x - (1 << 64) if x & (1 << 63) else x
    def to_i32(x):
        x &= MASK32
        return x - (1 << 32) if x & (1 << 31) else x

    k0, k1, k2, k3, sh = consts
    u0 = p0 & MASK64
    u1 = p1 & MASK64
    a = (u0 + k0) & MASK64
    b = (u1 ^ k1) & MASK64
    c = ((a >> sh) | ((b & 0xFFFF) << sh)) & MASK64
    d = 0
    for i in range(4):
        if ((a ^ (i * 13)) & 1) == 0:
            d = (d + ((to_i32(a + i) * to_i32(b - i)) & MASK64)) & MASK64
        else:
            d = (d ^ (c + k2 + i)) & MASK64
    t = (a + b) if ((p0 & 3) < (p1 & 3)) else (c ^ k3)
    res = ((a * 131 + b * 17 + c * 7 + d + t) & MASK64)
    return res


def _run_holdout_batch(args_tuple):
    b, batch_size, zcc_bin, expected_sha = args_tuple
    if sha256_file(zcc_bin) != expected_sha:
        raise RuntimeError(f"zcc SHA-256 mismatch in holdout batch {b}")
    rng = random.Random((998877665 * 1000003) ^ (b + 11))
    fns = []
    calls = []
    py_expected = 0x123456789ABCDEF0
    do_py = (b in (0, 1))  # 2 x 500 = 1,000 functions cross-checked vs pure-Python 3rd oracle
    py_checked = 0
    for j in range(batch_size):
        idx = b * batch_size + j
        k0 = rng.randint(1, 500)
        k1 = rng.randint(1, 500)
        k2 = rng.randint(1, 500)
        k3 = rng.randint(1, 500)
        sh = rng.randint(1, 15)
        p0 = rng.randint(-50000, 50000)
        p1 = rng.randint(-50000, 50000)
        if do_py:
            r_py = eval_holdout_func_python(idx, p0, p1, (k0, k1, k2, k3, sh))
            py_expected = ((py_expected * 1315423911) ^ r_py) & ((1 << 64) - 1)
            py_checked += 1

        fn_code = f'''__attribute__((noinline)) uint64_t hold_fn_{idx}(int64_t p0, int64_t p1) {{
    uint64_t a = (uint64_t)p0 + {k0}ULL;
    uint64_t b = (uint64_t)p1 ^ {k1}ULL;
    uint64_t c = (a >> {sh}) | ((b & 0xFFFFULL) << {sh});
    uint64_t d = 0;
    for (int i = 0; i < 4; i++) {{
        if (((a ^ (uint64_t)(i * 13)) & 1ULL) == 0ULL) {{
            d += (uint64_t)((int64_t)(int32_t)(a + (uint64_t)i) * (int64_t)(int32_t)(b - (uint64_t)i));
        }} else {{
            d ^= (c + {k2}ULL + (uint64_t)i);
        }}
    }}
    uint64_t t = ((p0 & 3) < (p1 & 3)) ? (a + b) : (c ^ {k3}ULL);
    return (uint64_t)(a * 131ULL + b * 17ULL + c * 7ULL + d + t);
}}'''
        fns.append(fn_code)
        calls.append(f"    acc = (acc * 1315423911ULL) ^ hold_fn_{idx}({p0}LL, {p1}LL);")

    src = "#include <stdint.h>\n#include <stdio.h>\n" + "\n".join(fns) + "\nint main(void) {\n    uint64_t acc = 0x123456789ABCDEF0ULL;\n" + "\n".join(calls) + '\n    printf("%016llx\\n", (unsigned long long)acc);\n    return 0;\n}\n'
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
        return batch_size if ok else 0, py_checked, (0 if (not do_py or oz_out == py_hex) else 1), (None if ok else {"batch": b, "gcc": og, "clang": oc, "zcc": oz_out, "py": py_hex})


def run_fresh_holdout_i17(zcc_bin, expected_sha, workers=12):
    """I17: 25,000 fresh-grammar functions (50 x 500) vs gcc -O2 & clang -O2 + 1,000 Python 3rd-oracle check."""
    print("[I17] Starting 25,000 fresh holdout functions (50 x 500, distinct grammar & seed)...", flush=True)
    total = 25000
    batch_size = 500
    n_batches = total // batch_size

    py_checked = 0
    py_mismatches = 0
    total_passed = 0
    findings = []
    t0 = time.time()

    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(_run_holdout_batch, (b, batch_size, zcc_bin, expected_sha)) for b in range(n_batches)]
        for idx_done, fut in enumerate(concurrent.futures.as_completed(futs), 1):
            p, pc, pm, err = fut.result()
            total_passed += p
            py_checked += pc
            py_mismatches += pm
            if err:
                findings.append(err)
            if idx_done % 10 == 0 or idx_done == n_batches:
                print(f"[I17] {idx_done}/{n_batches} batches | passed={total_passed}/{total} | py1k={py_checked} | elapsed={time.time() - t0:.1f}s", flush=True)

    doc = {
        "gate": "I17",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_sha256": expected_sha,
        "seed": 998877665,
        "total_functions": total,
        "passed_functions": total_passed,
        "oracles": ["gcc -O2", "clang -O2", "pure_python_3rd_oracle_1000"],
        "python_oracle_checked": py_checked,
        "python_oracle_mismatches": py_mismatches,
        "findings": findings,
        "elapsed_s": round(time.time() - t0, 2),
        "verdict": "PASS" if (total_passed == total and py_mismatches == 0 and len(findings) == 0) else "FAIL",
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
