#!/usr/bin/env python3
"""
ZKAEDI KRATOS OMEGA — Differential Correctness & Mandatory Regression Gate:
  1. All tests/orthotes_regressions/*.c + tests/kratos_t1_regressions.c vs gcc -O2 & clang -O2 UBSan.
  2. 10,000 randomized differential C99 functions (50 batches x 200 functions) across
     10 generator families (8 ARETE/SYNERGEIA families + 2 KRATOS T1 codegen families:
     struct-copy/zero-init/member-chain and compound-mem/regbase-index/incdec/direct-call)
     plus 40 standalone executables.
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import datetime
import json
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path("/mnt/d/zcc-kratos-wt")
ZCC = ROOT / "zcc"
OUT_JSON = ROOT / "evidence" / "kratos_omega" / "KRATOS_DIFF_SUITE.json"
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
    kind = seed % 10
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
        # KRATOS T1-01/T1-02: 8B/16B struct copy + {0} init + member chain displacement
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
    # kind == 9: KRATOS T1-03/04/05: compound mem (+=/-=/&=/|=/^=), stack inc/dec, direct ptr+idx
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


def gen_batch(bidx: int) -> str:
    start = bidx * FUNCS_PER_BATCH
    out = ["#include <stdio.h>", "#include <stdint.h>", ""]
    for k in range(FUNCS_PER_BATCH):
        out.append(gen_func(start + k))
    out.append("int main(void) {")
    out.append("  uint64_t h = 1469598103934665603ULL;")
    out.append("  uint64_t a = 0x123456789abcdef0ULL, b = 0x0fedcba987654321ULL;")
    for k in range(FUNCS_PER_BATCH):
        s = start + k
        out.append(f"  uint64_t r{k} = f_{s}(a ^ {k}ULL, b + {k * 3}ULL);")
        out.append(f"  h = (h ^ r{k}) * 1099511628211ULL;")
        out.append(f"  a ^= (r{k} << 7); b += (r{k} >> 3) + 1ULL;")
    out.append(f'  printf("B{bidx}=%016llx\\n", (unsigned long long)h);')
    out.append("  return 0;\n}\n")
    return "\n".join(out)


def run_cmd(cmd: list[str], cwd: Path, timeout: int = 30) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout)


def main() -> int:
    t0 = time.monotonic()
    reg_files = sorted((ROOT / "tests" / "orthotes_regressions").glob("*.c"))
    reg_files.append(ROOT / "tests" / "kratos_t1_regressions.c")
    reg_results = []
    with tempfile.TemporaryDirectory(prefix="kratos_diff_") as td_str:
        td = Path(td_str)

        print(f"[KRATOS-DIFF] Running {len(reg_files)} regression fixtures vs gcc -O2 & clang -O2 UBSan...", flush=True)
        for rf in reg_files:
            bz = td / f"{rf.stem}_z"
            bg = td / f"{rf.stem}_g"
            bc = td / f"{rf.stem}_c"
            rz = run_cmd([str(ZCC), "-O2", str(rf), "-o", str(bz)], td, 30)
            rg = run_cmd(["gcc", "-O2", str(rf), "-o", str(bg)], td, 30)
            rc = run_cmd(["clang", "-O2", "-fsanitize=undefined", "-fno-sanitize-recover=all", str(rf), "-o", str(bc)], td, 30)
            ez = run_cmd([str(bz)], td, 20) if rz.returncode == 0 else None
            eg = run_cmd([str(bg)], td, 20) if rg.returncode == 0 else None
            ec = run_cmd([str(bc)], td, 20) if rc.returncode == 0 else None
            ok = (ez and eg and ec and ez.returncode == 0 and eg.returncode == 0 and ec.returncode == 0 and ez.stdout == eg.stdout == ec.stdout)
            reg_results.append({"file": str(rf.relative_to(ROOT)), "ok": bool(ok), "zcc_rc": rz.returncode})
            if not ok:
                raise RuntimeError(f"Regression mismatch on {rf.name}: z={ez.stdout if ez else rz.stderr} g={eg.stdout if eg else rg.stderr}")
            print(f"  [REG] {rf.name:36s} PASS", flush=True)

        passed_cases = 0
        failed_cases = []
        last_beat = t0
        for b in range(BATCHES):
            src = td / f"b_{b}.c"
            src.write_text(gen_batch(b), encoding="utf-8")
            oz, bz, bg, bc = td / f"oz_{b}.o", td / f"bz_{b}", td / f"bg_{b}", td / f"bc_{b}"
            rz = run_cmd([str(ZCC), "-O2", "-c", str(src), "-o", str(oz)], td, 30)
            rlz = run_cmd(["gcc", "-no-pie", str(oz), "-o", str(bz)], td, 20) if rz.returncode == 0 else None
            rg = run_cmd(["gcc", "-O2", str(src), "-o", str(bg)], td, 20)
            # Check UBSan on every 5th batch (10 batches = 2,000 functions) to verify oracle safety cleanly
            chk_ub = (b % 5 == 0)
            rc = run_cmd(["clang", "-O2", "-fsanitize=undefined", "-fno-sanitize-recover=all", str(src), "-o", str(bc)], td, 30) if chk_ub else None
            ez = run_cmd([str(bz)], td, 20) if (rlz and rlz.returncode == 0) else None
            eg = run_cmd([str(bg)], td, 20) if rg.returncode == 0 else None
            ec = run_cmd([str(bc)], td, 20) if (chk_ub and rc and rc.returncode == 0) else None
            ok = (ez and eg and ez.returncode == 0 and eg.returncode == 0 and ez.stdout == eg.stdout and
                  (not chk_ub or (ec and ec.returncode == 0 and ec.stdout == eg.stdout)))
            if ok:
                passed_cases += FUNCS_PER_BATCH
            else:
                failed_cases.append({"batch": b, "z": ez.stdout if ez else "ERR", "g": eg.stdout if eg else "ERR"})
            for p in (src, oz, bz, bg, bc):
                p.unlink(missing_ok=True)
            now = time.monotonic()
            if (b + 1) % 10 == 0 or (now - last_beat) >= 20.0:
                last_beat = now
                print(f"[KRATOS-DIFF] batch {b+1}/{BATCHES} cases={passed_cases}/{BATCHES*FUNCS_PER_BATCH} fail={len(failed_cases)} elapsed={now-t0:.1f}s", flush=True)

        standalone_passed = 0
        for s in range(STANDALONE):
            seed = 700000 + s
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
                failed_cases.append({"standalone": s})
            for p in (src, oz, bz, bg):
                p.unlink(missing_ok=True)

    total_funcs = BATCHES * FUNCS_PER_BATCH
    all_ok = (len(failed_cases) == 0 and passed_cases == total_funcs and standalone_passed == STANDALONE)
    doc = {
        "gate": "KRATOS_DIFF_SUITE",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "regressions_total": len(reg_results),
        "regressions_passed": sum(1 for r in reg_results if r["ok"]),
        "differential_functions_total": total_funcs,
        "differential_functions_passed": passed_cases,
        "standalone_executables_total": STANDALONE,
        "standalone_executables_passed": standalone_passed,
        "failed_cases": failed_cases[:20],
        "elapsed_s": round(time.monotonic() - t0, 2),
        "verdict": "PASS" if all_ok else "FAIL",
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(doc, indent=2) + "\n")
    print(f"[KRATOS-DIFF] verdict={doc['verdict']} reg={doc['regressions_passed']}/{doc['regressions_total']} funcs={passed_cases}/{total_funcs} standalone={standalone_passed}/{STANDALONE} ({doc['elapsed_s']}s)", flush=True)
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
