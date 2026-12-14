#!/usr/bin/env python3
"""G79: 100,000 Differential C99 Programs / Cases (ZCC -O2 vs GCC -O2).
Deterministic PRNG across seeds 0..99999 batched into 500 TUs x 200 functions = 100,000 cases,
plus 100 full standalone executables. Zero Python assert statements; explicit timeouts;
progress heartbeats <=30s; preserves failures in tests/regressions/arete_g79_failures/.
"""

from __future__ import annotations

import datetime
import json
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ZCC = ROOT / "zcc"
FAIL_DIR = ROOT / "tests" / "regressions" / "arete_g79_failures"
OUT_JSON = ROOT / "evidence" / "arete_omega" / "G79_100K_DIFFERENTIAL.json"

TOTAL_BATCHES = 500
FUNCS_PER_BATCH = 200  # 500 * 200 = 100,000 differential C99 functions!
STANDALONE_EXES = 100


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


def gen_function_c(seed: int) -> str:
    r = SplitMix64(seed * 2654435761 + 17)
    kind = seed % 8
    c0 = r.rng(1, 9999)
    c1 = r.rng(1, 9999)
    c2 = r.rng(1, 255)
    sh = r.rng(1, 15)
    n_loop = r.rng(3, 9)

    if kind == 0:
        # Unsigned 32-bit/64-bit arithmetic + shifts
        return (
            f"__attribute__((noinline)) static uint64_t f_{seed}(uint64_t a, uint64_t b) {{\n"
            f"  uint32_t x = (uint32_t)(a ^ {c0}U);\n"
            f"  uint32_t y = (uint32_t)(b + {c1}U);\n"
            f"  uint32_t z = ((x + y) << {sh}) ^ (x >> {sh}) ^ (y * {c2}U);\n"
            f"  return (uint64_t)z + ((uint64_t)x * (uint64_t)(y | 1U));\n"
            f"}}\n"
        )
    if kind == 1:
        # Signed int32 conditionals + nested branch + bitwise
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
        # Loop + array + pointer stride + CSE candidate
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
        # Switch fallthrough + modulo guarded nonzero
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
        # Struct by value + nested field updates + invariant expression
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
        # Short-circuit side effects + goto loop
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
        # Double IEEE-754 integer-bounded ops
        return (
            f"__attribute__((noinline)) static uint64_t f_{seed}(uint64_t a, uint64_t b) {{\n"
            f"  double da = (double)((int)(a & 1023U) + {c2});\n"
            f"  double db = (double)((int)(b & 1023U) + 17);\n"
            f"  double dc = (da * 1.5) + (db * 0.25) - 3.0;\n"
            f"  return (uint64_t)(int64_t)(dc * 4.0);\n"
            f"}}\n"
        )
    # kind == 7: volatile cell + constant folding barriers
    return (
        f"__attribute__((noinline)) static uint64_t f_{seed}(uint64_t a, uint64_t b) {{\n"
        f"  volatile uint32_t v = (uint32_t)((a ^ {c0}U) + 1U);\n"
        f"  uint32_t t1 = v;\n"
        f"  v = t1 + (uint32_t)(b & 0xffffU) + {c2}U;\n"
        f"  uint32_t t2 = v;\n"
        f"  return ((uint64_t)t1 << 16) ^ (uint64_t)t2;\n"
        f"}}\n"
    )


def gen_batch_c(batch_idx: int) -> str:
    start_seed = batch_idx * FUNCS_PER_BATCH
    lines = [
        "#include <stdio.h>",
        "#include <stdint.h>",
        "",
    ]
    for k in range(FUNCS_PER_BATCH):
        lines.append(gen_function_c(start_seed + k))
    lines.append("int main(void) {")
    lines.append("  uint64_t h = 1469598103934665603ULL;")
    lines.append("  uint64_t a = 0x123456789abcdef0ULL, b = 0x0fedcba987654321ULL;")
    for k in range(FUNCS_PER_BATCH):
        s = start_seed + k
        lines.append(f"  uint64_t r{k} = f_{s}(a ^ {k}ULL, b + {k * 3}ULL);")
        lines.append(f"  h = (h ^ r{k}) * 1099511628211ULL;")
        lines.append(f"  a ^= (r{k} << 7); b += (r{k} >> 3) + 1ULL;")
    lines.append('  printf("B%d=%016llx\\n", ' + str(batch_idx) + ', (unsigned long long)h);')
    lines.append("  return 0;")
    lines.append("}\n")
    return "\n".join(lines)


def run_cmd(cmd: list[str], cwd: Path, timeout: int = 30) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout)


def main() -> int:
    if not ZCC.is_file():
        raise RuntimeError(f"Missing compiler: {ZCC}")

    t0 = time.monotonic()
    last_log = t0
    passed_cases = 0
    failed_batches = []
    standalone_passed = 0
    FAIL_DIR.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="zcc_arete_g79_") as td_str:
        td = Path(td_str)

        # Part A: 500 batches x 200 deterministic functions = 100,000 differential C cases
        for b_idx in range(TOTAL_BATCHES):
            src = td / f"batch_{b_idx}.c"
            src.write_text(gen_batch_c(b_idx), encoding="utf-8")

            obj_z = td / f"z_{b_idx}.o"
            bin_z = td / f"z_{b_idx}"
            bin_g = td / f"g_{b_idx}"

            rz = run_cmd([str(ZCC), "-O2", "-c", str(src), "-o", str(obj_z)], cwd=td, timeout=30)
            rlz = run_cmd(["gcc", "-no-pie", str(obj_z), "-o", str(bin_z)], cwd=td, timeout=20) if rz.returncode == 0 else None
            rg = run_cmd(["gcc", "-O2", str(src), "-o", str(bin_g)], cwd=td, timeout=20)

            ez = run_cmd([str(bin_z)], cwd=td, timeout=20) if (rlz and rlz.returncode == 0) else None
            eg = run_cmd([str(bin_g)], cwd=td, timeout=20) if rg.returncode == 0 else None

            ok = (
                ez is not None and eg is not None
                and ez.returncode == 0 and eg.returncode == 0
                and ez.stdout == eg.stdout
            )
            if ok:
                passed_cases += FUNCS_PER_BATCH
            else:
                fail_copy = FAIL_DIR / f"fail_batch_{b_idx}.c"
                fail_copy.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
                failed_batches.append({
                    "batch": b_idx,
                    "preserved_repro": str(fail_copy.relative_to(ROOT)),
                    "z_out": ez.stdout.strip() if ez else "COMPILE_FAIL",
                    "g_out": eg.stdout.strip() if eg else "GCC_FAIL",
                })

            # Keep /tmp clean during 500-iteration sweep
            for p in (src, obj_z, bin_z, bin_g):
                p.unlink(missing_ok=True)

            now = time.monotonic()
            if (b_idx + 1) % 50 == 0 or (now - last_log) >= 25.0:
                last_log = now
                print(
                    f"[G79] batch {b_idx + 1}/{TOTAL_BATCHES} cases={passed_cases}/{TOTAL_BATCHES * FUNCS_PER_BATCH} "
                    f"failures={len(failed_batches)} elapsed={now - t0:.1f}s",
                    flush=True,
                )

        # Part B: 100 standalone full-program C99 executables
        for s_idx in range(STANDALONE_EXES):
            seed = 900000 + s_idx
            src = td / f"standalone_{s_idx}.c"
            src.write_text(
                "#include <stdio.h>\n#include <stdint.h>\n"
                + gen_function_c(seed)
                + f"int main(void){{printf(\"S%d=%llu\\n\",{s_idx},(unsigned long long)f_{seed}(0xdeadbeefULL,0xcafebabeULL));return 0;}}\n",
                encoding="utf-8",
            )
            obj_z = td / f"sz_{s_idx}.o"
            bin_z = td / f"sz_{s_idx}"
            bin_g = td / f"sg_{s_idx}"
            rz = run_cmd([str(ZCC), "-O2", "-c", str(src), "-o", str(obj_z)], cwd=td, timeout=20)
            rlz = run_cmd(["gcc", "-no-pie", str(obj_z), "-o", str(bin_z)], cwd=td, timeout=20) if rz.returncode == 0 else None
            rg = run_cmd(["gcc", "-O2", str(src), "-o", str(bin_g)], cwd=td, timeout=20)
            ez = run_cmd([str(bin_z)], cwd=td, timeout=20) if (rlz and rlz.returncode == 0) else None
            eg = run_cmd([str(bin_g)], cwd=td, timeout=20) if rg.returncode == 0 else None
            if ez and eg and ez.returncode == 0 and eg.returncode == 0 and ez.stdout == eg.stdout:
                standalone_passed += 1
            else:
                fail_copy = FAIL_DIR / f"fail_standalone_{s_idx}.c"
                fail_copy.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
                failed_batches.append({"standalone": s_idx, "preserved_repro": str(fail_copy.relative_to(ROOT))})
            for p in (src, obj_z, bin_z, bin_g):
                p.unlink(missing_ok=True)

    elapsed_s = round(time.monotonic() - t0, 3)
    total_cases = TOTAL_BATCHES * FUNCS_PER_BATCH
    all_ok = (passed_cases == total_cases and standalone_passed == STANDALONE_EXES and len(failed_batches) == 0)
    report = {
        "schema": "zkaedi.arete.g79_100k_differential.v1",
        "gate": "G79",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "differential_functions_total": total_cases,
        "differential_functions_passed": passed_cases,
        "standalone_executables_total": STANDALONE_EXES,
        "standalone_executables_passed": standalone_passed,
        "batches": TOTAL_BATCHES,
        "functions_per_batch": FUNCS_PER_BATCH,
        "failed_cases": failed_batches[:20],
        "elapsed_s": elapsed_s,
        "verdict": "PASS" if all_ok else "FAIL",
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"[G79] G79_COMPLETE verdict={report['verdict']} cases={passed_cases}/{total_cases} standalone={standalone_passed}/{STANDALONE_EXES} elapsed={elapsed_s}s", flush=True)
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
