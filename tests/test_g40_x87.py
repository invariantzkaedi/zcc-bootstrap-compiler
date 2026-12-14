#!/usr/bin/env python3
"""
G40 Differential x87 Machine-Code, Stack-Behavior & Execution Suite.

Compares ZCC's native ELF assembler bytes for x87 memory instructions
(fldl, fstpl, fldt, fstpt, flds, fstps, fildl, fistpl, fildq, fistpq)
across base+disp, (%rsp), (%r12..%r15), indexed SIB, and RIP-relative
addressing against GNU as and Clang MC, verifies live x87 FPU stack
roundtrips assembled via ./zcc -c, and verifies double <-> long double
numerical execution equivalence across ZCC, GCC, and Clang.
"""
from __future__ import annotations

import datetime
import json
import subprocess
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ZCC = REPO_ROOT / "zcc"
REPORT = REPO_ROOT / "evidence" / "teleiotes_omega" / "X87_DIFFERENTIAL_REPORT.json"

ASM_CASES = [
    ("fldl_rsp", "fldl (%rsp)"),
    ("fstpl_rsp", "fstpl (%rsp)"),
    ("fldt_rax", "fldt (%rax)"),
    ("fstpt_rax", "fstpt (%rax)"),
    ("fldl_disp8_rbp", "fldl -16(%rbp)"),
    ("fstpl_disp32_rbx", "fstpl 256(%rbx)"),
    ("fldt_r12", "fldt 8(%r12)"),
    ("fstpt_r13", "fstpt (%r13)"),
    ("flds_sib", "flds 4(%rax,%rcx,4)"),
    ("fstps_r14_sib", "fstps (%r14,%r15,8)"),
    ("fildl_rsp", "fildl (%rsp)"),
    ("fistpl_rcx", "fistpl (%rcx)"),
    ("fildq_rsi", "fildq (%rsi)"),
    ("fistpq_rdi", "fistpq -8(%rdi)"),
    ("fldl_rip", "fldl x87_val(%rip)"),
    ("fstpl_rip", "fstpl x87_val(%rip)"),
]

X87_STACK_ASM = r"""
.data
x87_tbuf:
    .zero 16
.text
.globl x87_stack_roundtrip_test
x87_stack_roundtrip_test:
    pushq %rbp
    movq %rsp, %rbp
    subq $32, %rsp
    movsd %xmm0, (%rsp)
    fldl (%rsp)
    leaq x87_tbuf(%rip), %rax
    fstpt (%rax)
    fldt (%rax)
    fstpl (%rsp)
    movsd (%rsp), %xmm0
    movq %rbp, %rsp
    popq %rbp
    ret
"""

X87_STACK_HARNESS_C = r"""
#include <stdio.h>
extern double x87_stack_roundtrip_test(double x);
int main(void) {
    double a = x87_stack_roundtrip_test(3.141592653589793);
    double b = x87_stack_roundtrip_test(-12345.6789);
    printf("STACK_RT=%.12f|%.6f\n", a, b);
    return 0;
}
"""

C_EXEC_SRC = r"""
#include <stdio.h>
double ld_store_load_arith(double x, double y) {
    long double lx = (long double)x * 2.5L;
    long double ly = (long double)y;
    long double arr[2];
    arr[0] = lx;
    arr[1] = ly;
    return (double)(arr[0] + arr[1]);
}
int main(void) {
    long double a = (long double)3.25 * 2.5L + 1.125L;
    double b = (double)a;
    long double c = (long double)b + 0.0625L;
    double d = ld_store_load_arith(3.25, 1.125);
    double e = (double)c;
    printf("X87_D=%.6f|%.6f|%.6f\n", b, d, e);
    return 0;
}
"""


def read_text_bytes(elf_path: Path) -> bytes:
    with tempfile.NamedTemporaryFile(suffix=".bin") as tf:
        subprocess.run(
            ["objcopy", "-O", "binary", "--only-section=.text", str(elf_path), tf.name],
            check=True,
            capture_output=True,
        )
        return Path(tf.name).read_bytes()


def main() -> int:
    asm_results = []
    asm_failures = []
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        for name, insn in ASM_CASES:
            s_p = tdp / f"{name}.s"
            s_p.write_text(
                f".data\nx87_val:\n\t.quad 0x400921fb54442d18\n.text\n.globl fn\nfn:\n\t{insn}\n\tret\n",
                encoding="utf-8",
            )
            zo, ao, co = tdp / f"{name}_z.o", tdp / f"{name}_as.o", tdp / f"{name}_cl.o"
            rz = subprocess.run([str(ZCC), str(s_p), "-c", "-o", str(zo)], capture_output=True, text=True, check=False)
            ra = subprocess.run(["as", str(s_p), "-o", str(ao)], capture_output=True, text=True, check=False)
            rc_c = subprocess.run(["clang", "-c", str(s_p), "-o", str(co)], capture_output=True, text=True, check=False)
            if rz.returncode != 0 or ra.returncode != 0 or rc_c.returncode != 0:
                asm_failures.append({"name": name, "z_rc": rz.returncode, "as_rc": ra.returncode, "cl_rc": rc_c.returncode, "err": rz.stderr})
                asm_results.append({"name": name, "insn": insn, "match": False})
                continue
            bz = read_text_bytes(zo)
            ba = read_text_bytes(ao)
            bc = read_text_bytes(co)
            ok = (bz == ba == bc)
            if not ok:
                asm_failures.append({"name": name, "z": bz.hex(), "as": ba.hex(), "cl": bc.hex()})
            asm_results.append({"name": name, "insn": insn, "bytes_hex": bz.hex(), "match_as_and_clang": ok})

        # Stack-behavior execution equivalence (ZCC -c vs GNU as + Clang MC)
        st_s = tdp / "x87_stack.s"
        st_c = tdp / "x87_main.c"
        st_s.write_text(X87_STACK_ASM, encoding="utf-8")
        st_c.write_text(X87_STACK_HARNESS_C, encoding="utf-8")
        st_zo, st_ao = tdp / "st_z.o", tdp / "st_as.o"
        subprocess.run([str(ZCC), str(st_s), "-c", "-o", str(st_zo)], check=True, capture_output=True)
        subprocess.run(["as", str(st_s), "-o", str(st_ao)], check=True, capture_output=True)
        subprocess.run(["gcc", "-no-pie", str(st_c), str(st_zo), "-o", str(tdp / "st_z_exe")], check=True)
        subprocess.run(["gcc", "-no-pie", str(st_c), str(st_ao), "-o", str(tdp / "st_a_exe")], check=True)
        so_z = subprocess.run([str(tdp / "st_z_exe")], capture_output=True, text=True, check=True)
        so_a = subprocess.run([str(tdp / "st_a_exe")], capture_output=True, text=True, check=True)
        stack_ok = (so_z.stdout == so_a.stdout and "STACK_RT=3.141592653590|-12345.678900" in so_z.stdout)

        # C double <-> long double arithmetic equivalence via ./zcc -c vs GCC & Clang
        c_p = tdp / "x87_rt.c"
        c_p.write_text(C_EXEC_SRC, encoding="utf-8")
        obj_z = tdp / "x87_rt_z.o"
        exe_z, exe_g, exe_c = tdp / "rt_z", tdp / "rt_g", tdp / "rt_c"
        subprocess.run([str(ZCC), "-c", str(c_p), "-o", str(obj_z)], check=True, capture_output=True)
        subprocess.run(["gcc", "-no-pie", str(obj_z), "-o", str(exe_z)], check=True)
        subprocess.run(["gcc", "-O0", str(c_p), "-o", str(exe_g)], check=True)
        subprocess.run(["clang", "-O0", str(c_p), "-o", str(exe_c)], check=True)
        oz = subprocess.run([str(exe_z)], capture_output=True, text=True, check=True)
        og = subprocess.run([str(exe_g)], capture_output=True, text=True, check=True)
        oc = subprocess.run([str(exe_c)], capture_output=True, text=True, check=True)
        c_ok = (oz.stdout == og.stdout == oc.stdout and oz.stdout.strip() == "X87_D=9.250000|9.250000|9.312500")

    REPORT.parent.mkdir(parents=True, exist_ok=True)
    ok_all = (not asm_failures and stack_ok and c_ok)
    rep = {
        "schema": "zkaedi.teleiotes.x87_differential.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "assembler_cases_total": len(asm_results),
        "assembler_mismatches": len(asm_failures),
        "assembler_cases": asm_results,
        "assembler_failures": asm_failures,
        "x87_stack_roundtrip_test": {
            "passed": stack_ok,
            "zcc_obj_stdout": so_z.stdout.strip(),
            "gnu_as_stdout": so_a.stdout.strip(),
        },
        "c_execution_3way_consensus": {
            "passed": c_ok,
            "zcc_obj_stdout": oz.stdout.strip(),
            "gcc_stdout": og.stdout.strip(),
            "clang_stdout": oc.stdout.strip(),
            "known_scope_note": "ZCC lowers TY_LONGDOUBLE storage via fldl/fstpt/fldt/fstpl (double-precision backed); SysV ABI by-value long double parameter passing and variadic printf(%Lf) stack passing remain out of scope.",
        },
        "verdict": "PASS" if ok_all else "FAIL",
    }
    REPORT.write_text(json.dumps(rep, indent=2) + "\n", encoding="utf-8")
    print(f"G40_X87_VERDICT={rep['verdict']} asm={len(asm_results)-len(asm_failures)}/{len(asm_results)} stack={stack_ok} c={c_ok} out={oz.stdout.strip()}")
    return 0 if ok_all else 1


if __name__ == "__main__":
    raise SystemExit(main())
