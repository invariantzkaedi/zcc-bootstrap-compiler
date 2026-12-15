#!/usr/bin/env python3
"""
H08 — 100,000 Randomized Differential Test Suite (zcc -O2 vs gcc -O2).
Uses parallel compilation (-c + gcc -no-pie) and binary-search bisection.
Zero assert statements (-O -B safe). Preserves minimized reproducers on failure.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import random
import subprocess
import tempfile
import time
from pathlib import Path


def gen_expr(rng: random.Random, vars_list: list[str], depth: int) -> str:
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


def gen_func(idx: int, rng: random.Random) -> str:
    lines: list[str] = [f"__attribute__((noinline)) uint64_t h08_fn_{idx}(int64_t p0, int64_t p1) {{"]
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
        lines.append(f"    a += h08_helper(a, b, c, d, p0, p1, buf[0], buf[{asz - 1}]);")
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


HEADER = r'''#include <stdint.h>
#include <stdio.h>
#include <alloca.h>

typedef struct { int64_t x, y; } S16;
typedef struct { int32_t x, y; } S8;
typedef struct { S16 v; S8 sm; } Holder;

__attribute__((noinline))
static int64_t h08_helper(int64_t a, int64_t b, int64_t c, int64_t d,
                          int64_t e, int64_t f, int64_t g, int64_t h) {
    return (a ^ b) + (c - d) + ((e + f) & 0xFFFF) + (g * 3 + h);
}
'''


def compile_and_run_subset(zcc: Path, td: Path, tag: str, items: list[tuple[int, str, int, int]]) -> tuple[str, str, str]:
    driver = ["int main(void) {", "    uint64_t acc = 0x9e3779b97f4a7c15ULL;"]
    for fi, _, p0, p1 in items:
        driver.append(f"    {{ uint64_t r = h08_fn_{fi}({p0}LL, {p1}LL); acc = (acc * 1315423911ULL) ^ r; }}")
    driver.append('    printf("%016llx\\n", (unsigned long long)acc);')
    driver.append("    return 0;")
    driver.append("}")
    src = HEADER + "\n" + "\n".join(f for _, f, _, _ in items) + "\n" + "\n".join(driver) + "\n"
    c_file = td / f"{tag}.c"
    c_file.write_text(src, encoding="utf-8")
    bin_gcc = td / f"{tag}_g"
    obj_zcc = td / f"{tag}_z.o"
    bin_zcc = td / f"{tag}_z"
    subprocess.run(["gcc", "-O2", "-w", "-o", str(bin_gcc), str(c_file)], check=True, timeout=60)
    rz = subprocess.run([str(zcc), "-O2", "-c", "-o", str(obj_zcc), str(c_file)], capture_output=True, text=True, timeout=60)
    if rz.returncode != 0:
        return "COMPILE_FAIL", rz.stderr, src
    subprocess.run(["gcc", "-no-pie", "-o", str(bin_zcc), str(obj_zcc)], check=True, timeout=60)
    og = subprocess.run([str(bin_gcc)], capture_output=True, text=True, check=True, timeout=20).stdout.strip()
    oz = subprocess.run([str(bin_zcc)], capture_output=True, text=True, check=True, timeout=20).stdout.strip()
    return og, oz, src


def bisect_items(zcc: Path, td: Path, repro_dir: Path, tag: str, items: list[tuple[int, str, int, int]]) -> list[str]:
    if len(items) == 1:
        fi, fsrc, p0, p1 = items[0]
        og, oz, full_src = compile_and_run_subset(zcc, td, f"{tag}_single_{fi}", items)
        if og != oz:
            rp = repro_dir / f"mismatch_{fi}.c"
            rp.write_text(full_src + f"\n/* expected={og} got={oz} args=({p0},{p1}) */\n", encoding="utf-8")
            print(f"[H08] ISOLATED REPRODUCER: {rp} (gcc={og} vs zcc={oz})", flush=True)
            return [str(rp)]
        return []
    mid = len(items) // 2
    out: list[str] = []
    for sub_tag, sub in ((f"{tag}_L", items[:mid]), (f"{tag}_R", items[mid:])):
        og, oz, _ = compile_and_run_subset(zcc, td, sub_tag, sub)
        if og != oz:
            out.extend(bisect_items(zcc, td, repro_dir, sub_tag, sub))
    return out


def run_batch(zcc: Path, td: Path, repro_dir: Path, b: int, items: list[tuple[int, str, int, int]]) -> tuple[int, int, list[str]]:
    og, oz, src = compile_and_run_subset(zcc, td, f"b{b:03d}", items)
    if og == "COMPILE_FAIL":
        rp = repro_dir / f"compile_fail_b{b:03d}.c"
        rp.write_text(src + f"\n/* {oz[:400]} */\n", encoding="utf-8")
        return 0, len(items), [str(rp)]
    if og == oz:
        return len(items), 0, []
    print(f"[H08] MISMATCH in batch {b} (gcc={og} vs zcc={oz}), binary bisecting...", flush=True)
    repros = bisect_items(zcc, td, repro_dir, f"b{b:03d}", items)
    fail_cnt = max(1, len(repros))
    return len(items) - fail_cnt, fail_cnt, repros


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="/mnt/d/zcc-hypertachys-wt")
    ap.add_argument("--count", type=int, default=100000)
    ap.add_argument("--batch-size", type=int, default=500)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--seed", type=int, default=20261215)
    ap.add_argument("--out", default="evidence/hypertachys_omega/H08_100K_DIFFERENTIAL.json")
    args = ap.parse_args()

    root = Path(args.root).resolve()
    zcc = root / "zcc"
    if not zcc.exists():
        raise FileNotFoundError(f"missing compiler: {zcc}")

    rng = random.Random(args.seed)
    n_batches = (args.count + args.batch_size - 1) // args.batch_size
    repro_dir = root / "evidence" / "hypertachys_omega" / "reproducers"
    repro_dir.mkdir(parents=True, exist_ok=True)

    # Pre-generate deterministically in single thread so order matches --seed identically
    batches: list[tuple[int, list[tuple[int, str, int, int]]]] = []
    for b in range(n_batches):
        cur_n = min(args.batch_size, args.count - b * args.batch_size)
        start_idx = b * args.batch_size
        items: list[tuple[int, str, int, int]] = []
        for i in range(cur_n):
            fi = start_idx + i
            fsrc = gen_func(fi, rng)
            items.append((fi, fsrc, 0, 0))
        # Assign exact driver args after generation (matches prior stream pattern per batch)
        items2: list[tuple[int, str, int, int]] = []
        for fi, fsrc, _, _ in items:
            p0 = rng.randint(-1000, 1000)
            p1 = rng.randint(-1000, 1000)
            items2.append((fi, fsrc, p0, p1))
        batches.append((b, items2))

    passed = 0
    failed = 0
    reproducers: list[str] = []
    t0 = time.time()
    last_hb = t0

    with tempfile.TemporaryDirectory(prefix="zcc_h08_") as td:
        td_path = Path(td)
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            futs = [pool.submit(run_batch, zcc, td_path, repro_dir, b, items) for b, items in batches]
            for idx_done, fut in enumerate(concurrent.futures.as_completed(futs), 1):
                p, f, rs = fut.result()
                passed += p
                failed += f
                reproducers.extend(rs)
                now = time.time()
                if now - last_hb >= 10.0 or idx_done == n_batches:
                    print(f"[H08] {passed + failed}/{args.count} checked ({idx_done}/{n_batches} batches) | passed={passed} failed={failed} | elapsed={now - t0:.1f}s", flush=True)
                    last_hb = now

    verdict = "PASS" if (failed == 0 and passed == args.count) else "FAIL"
    out_obj = {
        "gate": "H08",
        "programs_targeted": args.count,
        "programs_evaluated": passed + failed,
        "passed": passed,
        "failed": failed,
        "seed": args.seed,
        "batch_size": args.batch_size,
        "elapsed_s": round(time.time() - t0, 3),
        "reproducers": reproducers,
        "verdict": verdict,
    }
    out_path = (root / args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out_obj, indent=2) + "\n", encoding="utf-8")
    print(f"H08_DONE verdict={verdict} passed={passed}/{args.count}", flush=True)
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
