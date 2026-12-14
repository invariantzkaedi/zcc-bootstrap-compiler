#!/usr/bin/env python3
"""G81: AArch64 Compilation & QEMU User-Mode Emulated Execution Qualification.
Compiles multi-domain C99 kernels & benchmarks with ./zcc --target=aarch64 -S + aarch64-linux-gnu-gcc -static,
executes under qemu-aarch64, compares stdout & exit code against aarch64-linux-gnu-gcc -O2 -static,
and records execution_mode='EMULATED_QEMU_USER' / physical_arm64_hardware=False honestly.
Zero Python assert statements; explicit timeouts; safe under python3 -O -B.
"""

from __future__ import annotations

import datetime
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ZCC = ROOT / "zcc"
OUT_JSON = ROOT / "evidence" / "arete_omega" / "G81_AARCH64_QEMU.json"

CORPUS = [
    (
        "k01_arith_branch_loop",
        r"""#include <stdio.h>
#include <stdint.h>
static uint64_t step(uint64_t x, int n) {
    uint64_t acc = 0x123456789ULL;
    for (int i = 0; i < n; i++) {
        if ((i & 3) == 0) acc += (x ^ (uint64_t)(i * 17));
        else if ((i & 3) == 1) acc ^= (x >> 2) + (uint64_t)i;
        else acc = acc * 1315423911ULL + (uint64_t)i;
    }
    return acc;
}
int main(void) {
    printf("K01=%llu\n", (unsigned long long)step(0x9e3779b97f4a7c15ULL, 40));
    return 0;
}
""",
    ),
    (
        "k02_arrays_structs_ptrs",
        r"""#include <stdio.h>
typedef struct { int a; long b; short c; unsigned char d; } Rec;
int main(void) {
    Rec arr[8];
    for (int i = 0; i < 8; i++) {
        arr[i].a = i * 7 - 10;
        arr[i].b = (long)i * 100003L;
        arr[i].c = (short)(i * 3 - 5);
        arr[i].d = (unsigned char)(i * 29 + 1);
    }
    long sum = 0;
    for (int i = 0; i < 8; i++) {
        sum += (long)arr[i].a + arr[i].b + (long)arr[i].c + (long)arr[i].d;
    }
    printf("K02=%ld sz=%zu\n", sum, sizeof(Rec));
    return 0;
}
""",
    ),
    (
        "k03_9arg_spill_fnptr",
        r"""#include <stdio.h>
static long spill9(long a, long b, long c, long d, long e, long f, long g, long h, long i) {
    return a + 2*b + 3*c + 4*d + 5*e + 6*f + 7*g + 8*h + 9*i;
}
static long fn_add(long x, long y) { return x + y; }
static long fn_sub(long x, long y) { return x - y; }
int main(void) {
    long (*tbl[2])(long, long) = { fn_add, fn_sub };
    long r = spill9(1, 2, 3, 4, 5, 6, 7, 8, 9);
    long r2 = tbl[0](r, 15) + tbl[1](100, 33);
    printf("K03=%ld:%ld\n", r, r2);
    return 0;
}
""",
    ),
    (
        "k04_sieve_matmul_rec",
        r"""#include <stdio.h>
static int fib(int n) { return (n <= 1) ? n : fib(n - 1) + fib(n - 2); }
int main(void) {
    int flags[100];
    for (int i = 0; i < 100; i++) flags[i] = 1;
    int primes = 0;
    for (int p = 2; p < 100; p++) {
        if (flags[p]) {
            primes++;
            for (int k = p * 2; k < 100; k += p) flags[k] = 0;
        }
    }
    int s = 0;
    for (int i = 0; i < 8; i++) {
        for (int j = 0; j < 8; j++) s += (i + 1) * (j + 2);
    }
    printf("K04=%d:%d:%d\n", primes, fib(18), s);
    return 0;
}
""",
    ),
    (
        "k05_bitops_switch",
        r"""#include <stdio.h>
static unsigned int mix_sw(unsigned int x) {
    unsigned int r = 0;
    for (unsigned int i = 0; i < 20; i++) {
        switch ((x + i) & 3u) {
        case 0: r += (i << 3) ^ x; break;
        case 1: r ^= (x >> 2) + i; break;
        case 2: r += i * 19u;
        default: r ^= 0x5a5au; break;
        }
    }
    return r;
}
int main(void) {
    printf("K05=%u\n", mix_sw(0x13579bdfu));
    return 0;
}
""",
    ),
]


def main() -> int:
    if not ZCC.is_file():
        raise RuntimeError(f"Missing compiler: {ZCC}")
    aarch64_gcc = shutil.which("aarch64-linux-gnu-gcc")
    qemu = shutil.which("qemu-aarch64") or shutil.which("qemu-aarch64-static")
    if not aarch64_gcc or not qemu:
        raise RuntimeError(f"Missing ARM64 toolchain/emulator: gcc={aarch64_gcc} qemu={qemu}")

    results = []
    all_ok = True
    with tempfile.TemporaryDirectory(prefix="zcc_arete_g81_") as td_str:
        td = Path(td_str)
        for name, code in CORPUS:
            c_path = td / f"{name}.c"
            c_path.write_text(code, encoding="utf-8")
            z_asm = td / f"{name}_z.s"
            z_bin = td / f"{name}_z"
            g_bin = td / f"{name}_g"

            rz_s = subprocess.run([str(ZCC), "--target=aarch64", "-S", str(c_path), "-o", str(z_asm)], cwd=str(td), capture_output=True, text=True, timeout=30)
            rz_l = subprocess.run([aarch64_gcc, "-static", str(z_asm), "-o", str(z_bin), "-lm"], cwd=str(td), capture_output=True, text=True, timeout=30) if rz_s.returncode == 0 else None
            rg_c = subprocess.run([aarch64_gcc, "-O2", "-static", str(c_path), "-o", str(g_bin), "-lm"], cwd=str(td), capture_output=True, text=True, timeout=30)

            ez = subprocess.run([qemu, str(z_bin)], capture_output=True, text=True, timeout=20) if (rz_l and rz_l.returncode == 0) else None
            eg = subprocess.run([qemu, str(g_bin)], capture_output=True, text=True, timeout=20) if rg_c.returncode == 0 else None

            ok = bool(ez and eg and ez.returncode == eg.returncode == 0 and ez.stdout == eg.stdout)
            if not ok:
                all_ok = False
            results.append({
                "name": name,
                "zcc_asm_rc": rz_s.returncode,
                "link_rc": rz_l.returncode if rz_l else -1,
                "zcc_qemu_rc": ez.returncode if ez else -1,
                "gcc_qemu_rc": eg.returncode if eg else -1,
                "zcc_stdout": ez.stdout.strip() if ez else (rz_s.stderr[-200:] if rz_s.returncode != 0 else (rz_l.stderr[-200:] if rz_l else "")),
                "gcc_stdout": eg.stdout.strip() if eg else "",
                "status": "PASS" if ok else "FAIL",
            })
            print(f"[G81] {name}: {'PASS' if ok else 'FAIL'} ({results[-1]['zcc_stdout']})", flush=True)

        # Negative control: invalid C syntax rejected by --target=aarch64
        neg_c = td / "neg_invalid.c"
        neg_c.write_text("int main( { return ; }\n", encoding="utf-8")
        neg_s = td / "neg_invalid.s"
        neg_o = td / "neg_invalid.o"
        r_neg_s = subprocess.run([str(ZCC), "--target=aarch64", "-S", str(neg_c), "-o", str(neg_s)], cwd=str(td), capture_output=True, text=True, timeout=20)
        r_neg_o = subprocess.run([str(ZCC), "--target=aarch64", "-c", str(neg_c), "-o", str(neg_o)], cwd=str(td), capture_output=True, text=True, timeout=20)
        neg_ok = (r_neg_s.returncode != 0 and r_neg_o.returncode != 0 and not neg_o.exists())
        if not neg_ok:
            all_ok = False

    ver_gcc = subprocess.run([aarch64_gcc, "--version"], capture_output=True, text=True, timeout=10).stdout.splitlines()[0]
    ver_qemu = subprocess.run([qemu, "--version"], capture_output=True, text=True, timeout=10).stdout.splitlines()[0]

    report = {
        "schema": "zkaedi.arete.g81_aarch64_qemu.v1",
        "gate": "G81",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "execution_mode": "EMULATED_QEMU_USER",
        "physical_arm64_hardware": False,
        "toolchains": {"aarch64_gcc": ver_gcc, "qemu": ver_qemu},
        "cases_passed": sum(1 for r in results if r["status"] == "PASS"),
        "cases_total": len(results),
        "cases": results,
        "negative_control_invalid_c_rejected": neg_ok,
        "note": "Executed under QEMU user-mode emulation (qemu-aarch64), NOT physical ARM64 silicon.",
        "verdict": "PASS" if all_ok else "FAIL",
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"[G81] G81_COMPLETE verdict={report['verdict']} ({report['cases_passed']}/{report['cases_total']})", flush=True)
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
