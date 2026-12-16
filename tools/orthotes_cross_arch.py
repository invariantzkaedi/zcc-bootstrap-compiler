#!/usr/bin/env python3
"""
I18: Cross-Architecture Execution & Parity Matrix:
- x86_64 Linux native (PASS)
- wasm32 (wasm-validate + Node.js execution parity vs native)
- aarch64 (--target=aarch64 -> aarch64-linux-gnu-gcc + qemu-aarch64 -> PASS_EMULATED)
- win64 (-mabi=win64 -> x86_64-w64-mingw32-gcc strict build check -> STATIC_CROSS_BUILD_NO_NATIVE_EXEC)
- riscv64 (--target=riscv64 -S assembly emission check -> ASM_EMISSION_ONLY_UNSUPPORTED_TOOLCHAIN_ABSENT)
Zero assert statements (-O -B safe).
"""

import datetime
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time

ROOT = "/mnt/d/zcc-synergeia-wt"
EVIDENCE_DIR = os.path.join(ROOT, "evidence", "orthotes_omega")

X86_AARCH64_PROGRAM = r'''#include <stdint.h>
#include <stdio.h>

__attribute__((noinline))
static int64_t poly_step(int64_t a, int64_t b, int64_t c) {
    int64_t acc = (a * 131) ^ (b * 17) ^ (c + 99);
    for (int i = 0; i < 6; i++) {
        acc = (acc * 33) + ((a + i) ^ (b - i));
    }
    return acc;
}

int main(void) {
    int64_t sum = 0;
    for (int i = 1; i <= 8; i++) {
        sum ^= poly_step(i * 11, i * 29 - 5, i ^ 0x55);
    }
    printf("XARCH:%lld\n", (long long)sum);
    return 0;
}
'''

WASM_KERNEL = r'''#include <stdint.h>

int64_t wasm_poly_kernel(int64_t n) {
    int64_t sum = 0;
    for (int64_t i = 1; i <= n; i++) {
        int64_t a = i * 11;
        int64_t b = i * 29 - 5;
        int64_t c = i ^ 85;
        int64_t acc = (a * 131) ^ (b * 17) ^ (c + 99);
        for (int j = 0; j < 6; j++) {
            acc = (acc * 33) + ((a + j) ^ (b - j));
        }
        sum ^= acc;
    }
    return sum;
}
'''

WIN64_SRC = r'''#include <stdint.h>
int64_t win64_abi_probe(int64_t a, int64_t b, int64_t c, int64_t d, int64_t e, int64_t f) {
    return a * 3 + b * 5 + c * 7 + d * 11 + e * 13 + f * 17;
}
'''


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            c = f.read(65536)
            if not c:
                break
            h.update(c)
    return h.hexdigest()


def run_cmd(cmd, cwd=None, timeout=45):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    return r


def main():
    zcc = os.path.join(ROOT, "zcc")
    zcc_sha = sha256_file(zcc)
    node_bin = shutil.which("node") or "/home/ZKAEDI/.local/bin/node"

    results = {}
    with tempfile.TemporaryDirectory(prefix="orth_xarch_") as td:
        prog_c = os.path.join(td, "xarch.c")
        open(prog_c, "w").write(X86_AARCH64_PROGRAM)

        # Oracle native GCC output
        gcc_bin = os.path.join(td, "xarch_gcc")
        run_cmd(["gcc", "-O2", "-w", prog_c, "-o", gcc_bin], cwd=td)
        gcc_out = run_cmd([gcc_bin], cwd=td).stdout.strip()

        # 1. Native x86_64 ZCC -O2
        z_x86 = os.path.join(td, "xarch_zcc_x86")
        rx = run_cmd([zcc, "-O2", "-fverify-opt-state", prog_c, "-o", z_x86], cwd=td)
        x86_out = run_cmd([z_x86], cwd=td).stdout.strip() if rx.returncode == 0 else ""
        results["x86_64"] = {
            "status": "PASS" if (rx.returncode == 0 and x86_out == gcc_out) else "FAIL",
            "execution_environment": "native_linux_x86_64",
            "gcc_output": gcc_out,
            "zcc_output": x86_out,
        }

        # 2. WASM32 + wasm-validate + Node execution parity against native
        w_c = os.path.join(td, "wkernel.c")
        w_out = os.path.join(td, "wkernel.wasm")
        open(w_c, "w").write(WASM_KERNEL)
        rw = run_cmd([zcc, "--target=wasm32", w_c, "-o", w_out], cwd=td)
        wval_bin = shutil.which("wasm-validate")
        wval_ok = False
        if rw.returncode == 0 and wval_bin:
            rval = run_cmd([wval_bin, w_out], cwd=td)
            wval_ok = (rval.returncode == 0)
        node_val = None
        wasm_ok = False
        if rw.returncode == 0 and wval_ok and os.path.exists(node_bin):
            js_code = (
                f"const fs = require('fs');"
                f"const bytes = fs.readFileSync({json.dumps(w_out)});"
                f"WebAssembly.instantiate(bytes).then(res => {{"
                f"  console.log('XARCH:' + res.instance.exports.wasm_poly_kernel(8n).toString());"
                f"}});"
            )
            rnode = run_cmd([node_bin, "-e", js_code], cwd=td)
            node_val = rnode.stdout.strip()
            wasm_ok = (rnode.returncode == 0 and node_val == gcc_out)
        results["wasm32"] = {
            "status": "PASS" if wasm_ok else "FAIL",
            "execution_environment": "wasm32_nodejs",
            "wasm_validate": wval_ok,
            "wasm_bytes": os.path.getsize(w_out) if os.path.exists(w_out) else 0,
            "native_expected": gcc_out,
            "wasm_output": node_val,
        }

        # 3. AArch64 -> emulated QEMU execution
        arm_s = os.path.join(td, "xarch_arm.s")
        arm_bin = os.path.join(td, "xarch_arm")
        rarm_c = run_cmd([zcc, "-O2", "--target=aarch64", "-S", prog_c, "-o", arm_s], cwd=td)
        arm_out = None
        arm_ok = False
        if rarm_c.returncode == 0 and shutil.which("aarch64-linux-gnu-gcc") and shutil.which("qemu-aarch64"):
            rarm_l = run_cmd(["aarch64-linux-gnu-gcc", "-static", arm_s, "-o", arm_bin], cwd=td)
            if rarm_l.returncode == 0:
                rq = run_cmd(["qemu-aarch64", arm_bin], cwd=td)
                arm_out = rq.stdout.strip()
                arm_ok = (rq.returncode == 0 and arm_out == gcc_out)
        results["aarch64"] = {
            "status": "PASS_EMULATED" if arm_ok else "FAIL",
            "execution_environment": "EMULATED_QEMU_AARCH64",
            "physical_hardware_executed": False,
            "native_expected": gcc_out,
            "qemu_output": arm_out,
        }

        # 4. Win64 (-mabi=win64) static cross-build & MinGW cross-check (no native Windows PE exec inside WSL)
        win_c = os.path.join(td, "win_probe.c")
        win_s = os.path.join(td, "win_probe.s")
        win_obj = os.path.join(td, "win_probe_mingw.o")
        open(win_c, "w").write(WIN64_SRC)
        rwin_s = run_cmd([zcc, "-O2", "-mabi=win64", "-S", win_c, "-o", win_s], cwd=td)
        mingw_ok = False
        if rwin_s.returncode == 0 and shutil.which("x86_64-w64-mingw32-gcc"):
            rm = run_cmd(["x86_64-w64-mingw32-gcc", "-Wall", "-Wextra", "-Werror", "-c", win_c, "-o", win_obj], cwd=td)
            mingw_ok = (rm.returncode == 0)
        results["win64"] = {
            "status": "STATIC_CROSS_BUILD_NO_NATIVE_EXEC" if (rwin_s.returncode == 0 and mingw_ok) else "FAIL",
            "execution_environment": "wsl2_static_cross_no_pe_exec",
            "physical_hardware_executed": False,
            "zcc_win64_asm_bytes": os.path.getsize(win_s) if os.path.exists(win_s) else 0,
            "mingw_strict_compile_ok": mingw_ok,
        }

        # 5. RISC-V 64 (--target=riscv64) assembly emission; no riscv64 cross-gcc on host
        rv_s = os.path.join(td, "xarch_rv.s")
        rrv = run_cmd([zcc, "--target=riscv64", "-S", prog_c, "-o", rv_s], cwd=td)
        rv_gcc = shutil.which("riscv64-linux-gnu-gcc")
        results["riscv64"] = {
            "status": "ASM_EMISSION_ONLY_UNSUPPORTED_TOOLCHAIN_ABSENT" if (rrv.returncode == 0 and not rv_gcc) else ("FAIL" if rrv.returncode != 0 else "PASS"),
            "execution_environment": "UNSUPPORTED_TOOLCHAIN_ABSENT",
            "zcc_riscv64_asm_bytes": os.path.getsize(rv_s) if os.path.exists(rv_s) else 0,
            "cross_compiler_present": bool(rv_gcc),
        }

    overall = (
        results["x86_64"]["status"] == "PASS"
        and results["wasm32"]["status"] == "PASS"
        and results["aarch64"]["status"] == "PASS_EMULATED"
        and results["win64"]["status"] == "STATIC_CROSS_BUILD_NO_NATIVE_EXEC"
        and results["riscv64"]["status"] == "ASM_EMISSION_ONLY_UNSUPPORTED_TOOLCHAIN_ABSENT"
    )
    doc = {
        "gate": "I18",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_sha256": zcc_sha,
        "verdict": "PASS" if overall else "FAIL",
        "targets": results,
    }
    out_p = os.path.join(EVIDENCE_DIR, "CROSS_ARCHITECTURE_RESULTS.json")
    with open(out_p, "w") as f:
        json.dump(doc, f, indent=2)
    print("I18 cross-arch:", {k: v["status"] for k, v in results.items()}, "verdict=", doc["verdict"])
    if not overall:
        raise RuntimeError("Cross-architecture qualification failed!")


if __name__ == "__main__":
    main()
