#!/usr/bin/env python3
"""
ZKAEDI DYNAMIS OMEGA — Individual Function-Level Differential Correctness Gate:
  1. All 9 mandatory regressions (tests/orthotes_regressions/*.c + kratos_t1 + dynamis_regressions)
     vs gcc -O2 & clang -O2 UBSan.
  2. 10,000 individual function-level differential C99 comparisons (50 batches x 200 functions)
     across 12 generator families (adding DYNAMIS 2D row indexing + uint32 wrap guards,
     call-free loops w/ outer calls, goto+switch CFG blocks, SIB compound assigns & bottom-test loops),
     with 2,000 Clang UBSan checks + 40 standalone executables.
Zero Python assert statements (-O -B safe). Progress heartbeats <= 20s.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path("/mnt/d/zcc-dynamis-wt")
ZCC = ROOT / "zcc"
OUT_JSON = ROOT / "evidence" / "dynamis_omega" / "DYNAMIS_DIFF_SUITE.json"
BATCHES = 50
FUNCS_PER_BATCH = 200
STANDALONE = 40


class SplitMix64:
    def __init__(self, seed: int) -> None:
        self.state = seed & 0xFFFFFFFFFFFFFFFF

    def next_u64(self) -> int:
        self.state = (self.state + 0x9E3779B97F4A7C15) & 0xFFFFFFFFFFFFFFFF
        z = self.state
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & 0xFFFFFFFFFFFFFFFF
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & 0xFFFFFFFFFFFFFFFF
        return (z ^ (z >> 31)) & 0xFFFFFFFFFFFFFFFF

    def rng(self, lo: int, hi: int) -> int:
        return lo + (self.next_u64() % (hi - lo + 1))


def gen_func(seed: int) -> str:
    r = SplitMix64(seed * 2654435761 + 17)
    kind = seed % 12
    c0 = r.rng(1, 9999)
    c1 = r.rng(1, 9999)
    c2 = r.rng(1, 255)
    sh = r.rng(1, 15)
    n_loop = r.rng(3, 8)

    if kind == 0:
        return (
            f"__attribute__((noinline)) static uint64_t f_{seed}(uint64_t a, uint64_t b) {{\n"
            f"  uint32_t x = (uint32_t)(a ^ {c0}U);\n"
            f"  uint32_t y = (uint32_t)(b + {c1}U);\n"
            f"  uint32_t z = ((x + y) << {sh}) ^ (x >> {sh}) ^ (y * {c2}U);\n"
            f"  return (uint64_t)z + ((uint64_t)x * (uint64_t)(y | 1U));\n"
            f"}}\n"
        )
    if kind == 1:
        return (
            f"__attribute__((noinline)) static uint64_t f_{seed}(uint64_t a, uint64_t b) {{\n"
            f"  int32_t x = (int32_t)(uint32_t)((a & 0xffffU) - {c0 & 0x7fff});\n"
            f"  int32_t y = (int32_t)(uint32_t)((b & 0xffffU) - {c1 & 0x7fff});\n"
            f"  int32_t acc = (x > y) ? (x * 3 - y) : (y * 5 + x);\n"
            f"  if (((x ^ y) & {1 << (sh & 7)}) != 0) acc ^= {c2};\n"
            f"  return (uint64_t)(uint32_t)acc;\n"
            f"}}\n"
        )
    if kind == 2:
        return (
            f"__attribute__((noinline)) static uint64_t f_{seed}(uint64_t a, uint64_t b) {{\n"
            f"  uint32_t arr[{n_loop}];\n"
            f"  uint32_t s = (uint32_t)(a ^ {c0}U);\n"
            f"  for (int i = 0; i < {n_loop}; i++) {{\n"
            f"    s = s * 1664525U + 1013904223U;\n"
            f"    arr[i] = s ^ (uint32_t)(i * {c2});\n"
            f"  }}\n"
            f"  uint64_t sum = b & 0xffULL;\n"
            f"  uint32_t *p = arr;\n"
            f"  for (int i = 0; i < {n_loop}; i++) sum += (uint64_t)p[i] * (uint64_t)(i + 1);\n"
            f"  return sum;\n"
            f"}}\n"
        )
    if kind == 3:
        dv = r.rng(3, 97)
        return (
            f"__attribute__((noinline)) static uint64_t f_{seed}(uint64_t a, uint64_t b) {{\n"
            f"  uint32_t t = (uint32_t)((a + b) % {dv}U);\n"
            f"  uint32_t r = {c0}U;\n"
            f"  switch (t & 7U) {{\n"
            f"    case 0: r += t * 3U;\n"
            f"    case 1: r ^= {c1}U; break;\n"
            f"    case 2: case 3: r += {c2}U; break;\n"
            f"    case 4: r -= (t & 15U); break;\n"
            f"    default: r += (t ^ 0x55U); break;\n"
            f"  }}\n"
            f"  return (uint64_t)r;\n"
            f"}}\n"
        )
    if kind == 4:
        return (
            f"__attribute__((noinline)) static uint64_t f_{seed}(uint64_t a, uint64_t b) {{\n"
            f"  struct {{ uint32_t lo; uint32_t hi; }} st;\n"
            f"  st.lo = (uint32_t)(a + {c0}U);\n"
            f"  st.hi = (uint32_t)(b ^ {c1}U);\n"
            f"  uint32_t k = ({c0}U * 3U) + ({c1}U & 255U);\n"
            f"  for (int i = 0; i < {n_loop}; i++) {{\n"
            f"    st.lo = (st.lo + k) ^ (st.hi >> {(sh % 7) + 1});\n"
            f"    st.hi = st.hi + st.lo + (uint32_t)i;\n"
            f"  }}\n"
            f"  return ((uint64_t)st.hi << 32) | (uint64_t)st.lo;\n"
            f"}}\n"
        )
    if kind == 5:
        return (
            f"__attribute__((noinline)) static uint64_t f_{seed}(uint64_t a, uint64_t b) {{\n"
            f"  uint32_t x = (uint32_t)(a & 0xfffU);\n"
            f"  uint32_t y = (uint32_t)(b & 0xfffU);\n"
            f"  uint32_t se = 0U;\n"
            f"  if ((x & 1U) && ((se += {c2}U), (y & 2U))) se += 7U;\n"
            f"  if ((y & 1U) || ((se += {c0 & 255}U), (x > 100U))) se += 13U;\n"
            f"  int i = 0;\n"
            f"top_{seed}:\n"
            f"  se = (se + x + (uint32_t)i) ^ (se >> 3);\n"
            f"  i++;\n"
            f"  if (i < {n_loop}) goto top_{seed};\n"
            f"  return (uint64_t)se;\n"
            f"}}\n"
        )
    if kind == 6:
        return (
            f"__attribute__((noinline)) static uint64_t f_{seed}(uint64_t a, uint64_t b) {{\n"
            f"  double da = (double)((int)(a & 1023U) + {c2});\n"
            f"  double db = (double)((int)(b & 1023U) + 17);\n"
            f"  double dc = (da * 1.5) + (db * 0.25) - 3.0;\n"
            f"  return (uint64_t)(int64_t)(dc * 4.0);\n"
            f"}}\n"
        )
    if kind == 7:
        return (
            f"__attribute__((noinline)) static uint64_t f_{seed}(uint64_t a, uint64_t b) {{\n"
            f"  volatile uint32_t v = (uint32_t)((a ^ {c0}U) + 1U);\n"
            f"  uint32_t t1 = v;\n"
            f"  v = t1 + (uint32_t)(b & 0xffffU) + {c2}U;\n"
            f"  uint32_t t2 = v;\n"
            f"  return ((uint64_t)t1 << 16) ^ (uint64_t)t2;\n"
            f"}}\n"
        )
    if kind == 8:
        return (
            f"__attribute__((noinline)) static uint64_t f_{seed}(uint64_t a, uint64_t b) {{\n"
            f"  typedef struct {{ uint64_t p; uint64_t q; }} K16_{seed};\n"
            f"  typedef struct {{ K16_{seed} sub; uint32_t tag; }} Box_{seed};\n"
            f"  Box_{seed} bx = {{0}};\n"
            f"  K16_{seed} k1 = {{ a ^ {c0}ULL, b + {c1}ULL }};\n"
            f"  K16_{seed} k2 = {{0}};\n"
            f"  K16_{seed} *ptr = &k2;\n"
            f"  k2 = (a & 1ULL) ? k1 : (K16_{seed}){{ {c2}ULL, {c0}ULL }};\n"
            f"  bx.sub = *ptr;\n"
            f"  Box_{seed} *bp = &bx;\n"
            f"  bp->tag = (uint32_t)(bp->sub.p + {c1}U);\n"
            f"  return bx.sub.p ^ bx.sub.q ^ (uint64_t)bp->tag;\n"
            f"}}\n"
        )
    if kind == 9:
        return (
            f"__attribute__((noinline)) static uint64_t f_{seed}(uint64_t a, uint64_t b) {{\n"
            f"  uint64_t buf[{n_loop}];\n"
            f"  uint64_t *p = buf;\n"
            f"  int sc = {c2 & 15};\n"
            f"  int *ps = &sc;\n"
            f"  for (int i = 0; i < {n_loop}; i++) {{\n"
            f"    buf[i] = (a + (uint64_t)i * {c0}ULL) ^ (b >> (i & 7));\n"
            f"  }}\n"
            f"  uint64_t acc = 0;\n"
            f"  for (int i = 0; i < {n_loop}; i++) {{\n"
            f"    int idx = (i + (int)(a & 1ULL)) % {n_loop};\n"
            f"    p[idx] += (uint64_t)(i + 3);\n"
            f"    p[idx] ^= {c1}ULL;\n"
            f"    uint64_t ev = (p[idx] -= 1ULL);\n"
            f"    sc++;\n"
            f"    acc += ev + (uint64_t)(uint32_t)(++sc + *ps);\n"
            f"  }}\n"
            f"  return acc;\n"
            f"}}\n"
        )
    if kind == 10:
        # DYNAMIS D1 + D3a: 2D pointer row indexing + uint32_t wrap guard + SIB compound assign
        W = n_loop
        return (
            f"__attribute__((noinline)) static uint64_t f_{seed}(uint64_t a, uint64_t b) {{\n"
            f"  uint64_t grid[{W * W}];\n"
            f"  uint64_t *pg = grid;\n"
            f"  for (int i = 0; i < {W * W}; i++) pg[i] = (a + (uint64_t)(i * {c0})) ^ b;\n"
            f"  uint64_t k0 = (b & 7ULL) + 1ULL;\n"
            f"  for (int r = 0; r < {W}; r++) {{\n"
            f"    int neg_adj = -((r & 3) + 1);\n"
            f"    for (int c = 0; c < {W}; c++) {{\n"
            f"      pg[r * {W} + c] += k0 + (uint64_t)(uint32_t)(c * {c2 & 7});\n"
            f"      pg[r * {W} + c] += neg_adj;\n"
            f"    }}\n"
            f"  }}\n"
            f"  uint32_t uinv = 0xFFFFFFFCU;\n"
            f"  uint64_t acc = 0;\n"
            f"  for (uint32_t j = 4U; j < {4 + W}U; j++) acc ^= pg[uinv + j];\n"
            f"  for (int i = 0; i < {W * W}; i++) acc += pg[i];\n"
            f"  return acc;\n"
            f"}}\n"
        )
    # kind == 11: DYNAMIS D2a/D2b/D3b: call-free loop w/ outer calls + goto/switch + break/continue
    return (
        f"__attribute__((noinline)) static uint64_t h_{seed}(uint64_t x, int m, uint32_t tag) {{\n"
        f"  return (x ^ (uint64_t)tag) + (uint64_t)(int64_t)m * 7ULL;\n"
        f"}}\n"
        f"__attribute__((noinline)) static uint64_t f_{seed}(uint64_t a, uint64_t b) {{\n"
        f"  uint64_t span1 = a ^ {c0}ULL, span2 = b + {c1}ULL;\n"
        f"  uint64_t r = h_{seed}(span1, -{c2 & 31}, (uint32_t)(b & 0xffU));\n"
        f"  uint64_t tmp1 = r ^ 3ULL, tmp2 = span1 + 5ULL, tmp3 = span2 + 9ULL;\n"
        f"  int st = 0;\n"
        f"again_{seed}:\n"
        f"  switch (st & 3) {{\n"
        f"    case 0: tmp1 += tmp2 ^ {c2}ULL; break;\n"
        f"    case 1: tmp2 ^= (uint64_t)st * 11ULL; if ((tmp2 & 3ULL) == 1ULL) goto skip_{seed}; break;\n"
        f"    default: tmp3 += tmp1; break;\n"
        f"  }}\n"
        f"  st++;\n"
        f"  if (st < {n_loop}) goto again_{seed};\n"
        f"skip_{seed}:\n"
        f"  for (int k = 0; k < {n_loop}; k++) {{\n"
        f"    if ((k & 1) == 0) continue;\n"
        f"    tmp1 += (uint64_t)k + span1;\n"
        f"    if (k > 5) break;\n"
        f"  }}\n"
        f"  return h_{seed}(tmp1 ^ tmp3, st, (uint32_t)(span2 ^ r));\n"
        f"}}\n"
    )


def gen_batch(bidx: int) -> str:
    start = bidx * FUNCS_PER_BATCH
    out = ["#include <stdio.h>", "#include <stdint.h>", ""]
    for k in range(FUNCS_PER_BATCH):
        out.append(gen_func(start + k))
    out.append("int main(void) {")
    out.append("  uint64_t a = 0x123456789abcdef0ULL, b = 0x0fedcba987654321ULL;")
    for k in range(FUNCS_PER_BATCH):
        s = start + k
        out.append(f"  uint64_t r{k} = f_{s}(a ^ {k}ULL, b + {k * 3}ULL);")
        out.append(f'  printf("F{s}=%016llx\\n", (unsigned long long)r{k});')
        out.append(f"  a ^= (r{k} << 7) ^ 0x9e3779b97f4a7c15ULL; b += (r{k} >> 3) + 1ULL;")
    out.append("  return 0;\n}\n")
    return "\n".join(out)


def run_cmd(cmd: list[str], cwd: Path, timeout: int = 30) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout)


def main() -> int:
    t0 = time.monotonic()
    reg_files = sorted((ROOT / "tests" / "orthotes_regressions").glob("*.c")) + [
        ROOT / "tests" / "kratos_t1_regressions.c",
        ROOT / "tests" / "dynamis_regressions.c",
    ]
    reg_results = []

    with tempfile.TemporaryDirectory(prefix="dynamis_diff_") as td_str:
        td = Path(td_str)
        print(f"[DYNAMIS-DIFF] Running {len(reg_files)} regressions + {BATCHES * FUNCS_PER_BATCH} individual functions...", flush=True)
        for rf in reg_files:
            bz, bg, bc = td / f"{rf.stem}_z", td / f"{rf.stem}_g", td / f"{rf.stem}_c"
            rz = run_cmd([str(ZCC), "-O2", str(rf), "-o", str(bz)], td, 30)
            rg = run_cmd(["gcc", "-O2", str(rf), "-o", str(bg)], td, 30)
            rc = run_cmd(["clang", "-O2", "-fsanitize=undefined", "-fno-sanitize-recover=all", str(rf), "-o", str(bc)], td, 30)
            ez = run_cmd([str(bz)], td, 20) if rz.returncode == 0 else None
            eg = run_cmd([str(bg)], td, 20) if rg.returncode == 0 else None
            ec = run_cmd([str(bc)], td, 20) if rc.returncode == 0 else None
            ok = bool(ez and eg and ec and ez.returncode == 0 and eg.returncode == 0 and ec.returncode == 0 and ez.stdout == eg.stdout == ec.stdout)
            reg_results.append({"file": str(rf.relative_to(ROOT)), "ok": ok, "zcc_rc": rz.returncode})
            if not ok:
                raise RuntimeError(f"Regression mismatch on {rf.name}")

        total_compared = 0
        total_passed = 0
        ubsan_checked_funcs = 0
        failed_functions = []
        batch_summaries = []
        last_beat = t0

        for b in range(BATCHES):
            src = td / f"b_{b}.c"
            src.write_text(gen_batch(b), encoding="utf-8")
            oz, bz, bg, bc = td / f"oz_{b}.o", td / f"bz_{b}", td / f"bg_{b}", td / f"bc_{b}"
            rz = run_cmd([str(ZCC), "-O2", "-c", str(src), "-o", str(oz)], td, 30)
            rlz = run_cmd(["gcc", "-no-pie", str(oz), "-o", str(bz)], td, 20) if rz.returncode == 0 else None
            rg = run_cmd(["gcc", "-O2", str(src), "-o", str(bg)], td, 20)
            chk_ub = (b % 5 == 0)
            rc = run_cmd(["clang", "-O2", "-fsanitize=undefined", "-fno-sanitize-recover=all", str(src), "-o", str(bc)], td, 30) if chk_ub else None
            ez = run_cmd([str(bz)], td, 20) if (rlz and rlz.returncode == 0) else None
            eg = run_cmd([str(bg)], td, 20) if rg.returncode == 0 else None
            ec = run_cmd([str(bc)], td, 20) if (chk_ub and rc and rc.returncode == 0) else None

            if not (ez and eg and ez.returncode == 0 and eg.returncode == 0):
                raise RuntimeError(f"Batch {b} execution failed: z={rz.returncode}/{rz.stderr[:200]} l={rlz.returncode if rlz else -1} e={ez.returncode if ez else -1}")
            if chk_ub and not (ec and ec.returncode == 0):
                raise RuntimeError(f"Batch {b} UBSan failed: {ec.stderr if ec else 'compile fail'}")

            z_lines = ez.stdout.strip().splitlines()
            g_lines = eg.stdout.strip().splitlines()
            if len(z_lines) != FUNCS_PER_BATCH or len(g_lines) != FUNCS_PER_BATCH:
                raise RuntimeError(f"Batch {b} line count mismatch")
            if chk_ub and ec.stdout.strip() != eg.stdout.strip():
                raise RuntimeError(f"Batch {b} UBSan != gcc")

            b_pass = 0
            for k in range(FUNCS_PER_BATCH):
                fid = b * FUNCS_PER_BATCH + k
                prefix = f"F{fid}="
                total_compared += 1
                if z_lines[k].startswith(prefix) and z_lines[k] == g_lines[k]:
                    total_passed += 1
                    b_pass += 1
                else:
                    failed_functions.append({"func_id": fid, "zcc": z_lines[k], "gcc": g_lines[k]})

            if chk_ub:
                ubsan_checked_funcs += FUNCS_PER_BATCH

            batch_summaries.append({
                "batch": b,
                "func_id_range": [b * FUNCS_PER_BATCH, (b + 1) * FUNCS_PER_BATCH - 1],
                "functions_compared": FUNCS_PER_BATCH,
                "functions_passed": b_pass,
                "ubsan_verified": chk_ub,
                "output_vector_sha256": hashlib.sha256(eg.stdout.encode("utf-8")).hexdigest(),
            })

            for p in (src, oz, bz, bg, bc):
                p.unlink(missing_ok=True)
            now = time.monotonic()
            if (b + 1) % 10 == 0 or (now - last_beat) >= 20.0:
                last_beat = now
                print(f"[DYNAMIS-DIFF] batch {b+1}/{BATCHES} funcs={total_passed}/{total_compared} fail={len(failed_functions)} ({now-t0:.1f}s)", flush=True)

        standalone_passed = 0
        for s in range(STANDALONE):
            seed = 800000 + s
            src = td / f"s_{s}.c"
            src.write_text("#include <stdio.h>\n#include <stdint.h>\n" + gen_func(seed) + f'int main(void){{printf("S{s}=%llu\\n",(unsigned long long)f_{seed}(0xdeadbeefULL,0xcafebabeULL));return 0;}}\n')
            oz, bz, bg = td / f"soz_{s}.o", td / f"sbz_{s}", td / f"sbg_{s}"
            rz = run_cmd([str(ZCC), "-O2", "-c", str(src), "-o", str(oz)], td, 20)
            rlz = run_cmd(["gcc", "-no-pie", str(oz), "-o", str(bz)], td, 20) if rz.returncode == 0 else None
            rg = run_cmd(["gcc", "-O2", str(src), "-o", str(bg)], td, 20)
            ez = run_cmd([str(bz)], td, 15) if (rlz and rlz.returncode == 0) else None
            eg = run_cmd([str(bg)], td, 15) if rg.returncode == 0 else None
            if ez and eg and ez.returncode == 0 and eg.returncode == 0 and ez.stdout == eg.stdout:
                standalone_passed += 1
            else:
                failed_functions.append({"standalone": s})
            for p in (src, oz, bz, bg):
                p.unlink(missing_ok=True)

    all_ok = (
        len(failed_functions) == 0
        and total_compared == BATCHES * FUNCS_PER_BATCH
        and total_passed == total_compared
        and standalone_passed == STANDALONE
        and all(r["ok"] for r in reg_results)
    )
    doc = {
        "gate": "DYNAMIS_DIFF_SUITE",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_sha256": hashlib.sha256(ZCC.read_bytes()).hexdigest(),
        "comparison_granularity": "INDIVIDUAL_FUNCTION_OUTPUT_LINE_BY_LINE",
        "generator_families": 12,
        "regressions_total": len(reg_results),
        "regressions_passed": sum(1 for r in reg_results if r["ok"]),
        "regressions": reg_results,
        "individual_functions_compared": total_compared,
        "individual_functions_passed": total_passed,
        "ubsan_verified_functions": ubsan_checked_funcs,
        "standalone_executables_total": STANDALONE,
        "standalone_executables_passed": standalone_passed,
        "divergences": len(failed_functions),
        "failed_functions": failed_functions[:20],
        "batches": batch_summaries,
        "elapsed_s": round(time.monotonic() - t0, 2),
        "verdict": "PASS" if all_ok else "FAIL",
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(doc, indent=2) + "\n")
    print(f"[DYNAMIS-DIFF] verdict={doc['verdict']} reg={doc['regressions_passed']}/{doc['regressions_total']} funcs={total_passed}/{total_compared} standalone={standalone_passed}/{STANDALONE} ({doc['elapsed_s']}s)", flush=True)
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
