#!/usr/bin/env python3
"""
ZKAEDI APARALLAKTOS — Independent Differential Equivalence & Security Suite.

Compares ZCC's native assembler (`./zcc file.s -c -o out.o`) against BOTH
GNU `as` (`/usr/bin/as`) and Clang/LLVM MC (`/usr/bin/clang -x assembler -c`)
across systematically generated x86-64 GP, SIB, RIP-relative, branch, and SSE/XMM
batches, plus native execution equivalence and negative boundary enforcement.

Zero-assert (safe under `python3 -O -B`).
"""
from __future__ import annotations

import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ZCC_BIN = REPO_ROOT / "zcc"


def normalize_insn(line: str) -> str:
    # objdump -d line format: "  1a:\t48 89 c3 \tmov    %rax,%rbx"
    parts = line.split("\t")
    if len(parts) < 3:
        return ""
    text = parts[2].split("#")[0].strip()
    text = re.sub(r"\s+", " ", text)
    # Normalize benign 0x0(%reg) vs (%reg) or -0x0(%reg)
    text = re.sub(r"\b0x0\(", "(", text)
    # Strip trailing address comment or hex imm leading zeroes: 0x00 -> 0x0
    text = re.sub(r"\$0x0+([0-9a-fA-F]+)", lambda m: "$0x" + m.group(1).lower(), text)
    text = re.sub(r"0x0+([0-9a-fA-F]+)\(", lambda m: "0x" + m.group(1).lower() + "(", text)
    text = re.sub(r"-0x0+([0-9a-fA-F]+)\(", lambda m: "-0x" + m.group(1).lower() + "(", text)
    # Strip AT&T size suffixes only on unambiguous canonical objdump form differences if needed
    tokens = text.split(" ", 1)
    op = tokens[0]
    args = tokens[1] if len(tokens) > 1 else ""
    args = args.replace(" ", "")
    # objdump sometimes renders "data16 ..." or "cs ..." or "movabs" vs "mov"
    if op == "movabs":
        op = "mov"
    if op in ("cbtw", "cwtl", "cltq", "cwtd", "cltd", "cqto", "cdq", "cqo"):
        pass
    if op == "bnd":
        pass
    # Strip trailing q/l on movq/addq etc. if identical base? Wait: keep suffix normalization table tight:
    suffix_equiv = {
        "movq": "mov", "movl": "mov", "movw": "mov", "movb": "mov",
        "addq": "add", "addl": "add", "subq": "sub", "subl": "sub",
        "cmpq": "cmp", "cmpl": "cmp", "testq": "test", "testl": "test",
        "xorq": "xor", "xorl": "xor", "andq": "and", "andl": "and",
        "orq": "or", "orl": "or", "incq": "inc", "incl": "inc",
        "decq": "dec", "decl": "dec", "negq": "neg", "negl": "neg",
        "notq": "not", "notl": "not", "pushq": "push", "popq": "pop",
        "leaq": "lea", "callq": "call", "jmpq": "jmp",
        "idivq": "idiv", "idivl": "idiv", "divq": "div", "divl": "div",
        "sarq": "sar", "shlq": "shl", "shrq": "shr",
        "imulq": "imul", "imull": "imul", "popcntq": "popcnt", "popcntl": "popcnt",
        "bsfq": "bsf", "bsfl": "bsf", "bsrq": "bsr", "bsrl": "bsr",
        "retq": "ret", "leaveq": "leave", "nopq": "nop",
        "movabsq": "mov", "movsd": "movsd", "movss": "movss",
    }
    op = suffix_equiv.get(op, op)
    # Normalize jump/call target address prefix when symbolic label matches: "je 1e<lbl>" -> "je <lbl>"
    m_jmp = re.match(r"^(j[a-z]+|jmp|call)\s+[0-9a-fA-F]+<([^+>]+)>$", f"{op} {args}".strip())
    if m_jmp:
        return f"{m_jmp.group(1)} <{m_jmp.group(2)}>"
    # For relocated call instructions, objdump shows PC+5 target before reloc resolves (verified in relocs list)
    if op == "call" and re.match(r"^[0-9a-fA-F]+<[^>]+>$", args):
        return "call <reloc>"
    return f"{op} {args}".strip()


def disassemble_instructions_and_relocs(obj_path: Path) -> tuple[list[str], list[tuple[str, str]]]:
    r = subprocess.run(["objdump", "-dr", str(obj_path)], capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        raise RuntimeError(f"objdump failed for {obj_path}: {r.stderr}")
    insns = []
    relocs = []
    in_text = False
    for line in r.stdout.splitlines():
        if "Disassembly of section .text:" in line:
            in_text = True
            continue
        if in_text and line.startswith("Disassembly of section "):
            break
        if not in_text:
            continue
        m_rel = re.match(r"^\s*[0-9a-fA-F]+:\s+(R_X86_64_\S+)\s+(\S+)", line)
        if m_rel:
            rtype = m_rel.group(1)
            if rtype == "R_X86_64_PLT32":
                rtype = "R_X86_64_PC32"
            relocs.append((rtype, m_rel.group(2)))
            continue
        if re.match(r"^\s*[0-9a-fA-F]+:\t", line):
            norm = normalize_insn(line)
            if norm:
                insns.append(norm)
    return insns, relocs


def build_instruction_batches() -> dict[str, tuple[str, int]]:
    gp64 = ["%rax", "%rcx", "%rdx", "%rbx", "%rsp", "%rbp", "%rsi", "%rdi",
            "%r8", "%r9", "%r10", "%r11", "%r12", "%r13", "%r14", "%r15"]
    gp32 = ["%eax", "%ecx", "%edx", "%ebx", "%esp", "%ebp", "%esi", "%edi",
            "%r8d", "%r9d", "%r10d", "%r11d", "%r12d", "%r13d", "%r14d", "%r15d"]
    gp16 = ["%ax", "%cx", "%dx", "%bx", "%sp", "%bp", "%si", "%di",
            "%r8w", "%r9w", "%r10w", "%r11w", "%r12w", "%r13w", "%r14w", "%r15w"]
    gp8 = ["%al", "%cl", "%dl", "%bl", "%spl", "%bpl", "%sil", "%dil",
           "%r8b", "%r9b", "%r10b", "%r11b", "%r12b", "%r13b", "%r14b", "%r15b"]
    xmms = [f"%xmm{i}" for i in range(16)]
    disps = [0, 8, -8, 127, -128, 128, -129, 4096, -4096, 1048576]

    batches: dict[str, tuple[str, int]] = {}

    # Batch 1: 0-op + 1-op + setcc + shifts + div/neg/not/inc/dec across all 16 regs
    lines1 = [".text", ".globl batch_0_1_op", "batch_0_1_op:"]
    c1 = 0
    for op0 in ["ret", "leave", "cqto", "cltd", "hlt", "nop", "cltq", "vzeroupper", "syscall", "rep movsb", "rep stosb"]:
        lines1.append(f"\t{op0}")
        c1 += 1
    for r in gp64:
        for op1 in ["pushq", "popq", "incq", "decq", "negq", "notq", "bswapq", "idivq", "divq"]:
            lines1.append(f"\t{op1} {r}")
            c1 += 1
        for sh in ["sarq", "shlq", "shrq"]:
            lines1.append(f"\t{sh} %cl, {r}")
            lines1.append(f"\t{sh} $3, {r}")
            c1 += 2
    for r in gp32:
        for op1 in ["incl", "decl", "negl", "notl", "idivl", "divl"]:
            lines1.append(f"\t{op1} {r}")
            c1 += 1
    for r in gp8:
        for sc in ["sete", "setne", "setl", "setge", "setle", "setg", "setb", "setbe", "seta", "setae"]:
            lines1.append(f"\t{sc} {r}")
            c1 += 1
    batches["zero_one_op"] = ("\n".join(lines1) + "\n", c1)

    # Batch 2: 2-op GP register-to-register matrix (16x16 across movq/addq/subq/cmpq/testq/xorq/andq/orq/movl/addl)
    lines2 = [".text", ".globl batch_gp_reg_reg", "batch_gp_reg_reg:"]
    c2 = 0
    for s in gp64:
        for d in gp64:
            for op in ["movq", "addq", "subq", "cmpq", "testq", "xorq", "andq", "orq", "imulq", "bsfq", "bsrq", "popcntq"]:
                lines2.append(f"\t{op} {s}, {d}")
                c2 += 1
    for s in gp32[:8]:
        for d in gp32[:8]:
            for op in ["movl", "addl", "subl", "cmpl", "testl", "bsfl", "popcntl"]:
                lines2.append(f"\t{op} {s}, {d}")
                c2 += 1
    batches["gp_reg_reg"] = ("\n".join(lines2) + "\n", c2)

    # Batch 3: Memory addressing modes, boundary displacements, %rsp/%rbp/%r12/%r13 SIB/disp edges, extensions, imm
    lines3 = [".text", ".globl batch_mem_sib_imm", "batch_mem_sib_imm:"]
    c3 = 0
    mem_bases = ["%rax", "%rsp", "%rbp", "%r12", "%r13", "%r15"]
    for b in mem_bases:
        for d in disps:
            dstr = "" if d == 0 else str(d)
            for tgt in ["%rax", "%rcx", "%r8", "%r14"]:
                lines3.append(f"\tmovq {dstr}({b}), {tgt}")
                lines3.append(f"\tmovq {tgt}, {dstr}({b})")
                lines3.append(f"\tleaq {dstr}({b}), {tgt}")
                lines3.append(f"\tmovl {dstr}({b}), %edx")
                lines3.append(f"\tmovsbq {dstr}({b}), {tgt}")
                lines3.append(f"\tmovslq {dstr}({b}), {tgt}")
                lines3.append(f"\tmovzbq {dstr}({b}), {tgt}")
                c3 += 7
    # SIB base+idx*scale (exclude %rsp as index!)
    for idx in ["%rax", "%rcx", "%rsi", "%r9", "%r12"]:
        for sc in [1, 2, 4, 8]:
            for d in [0, 16, -32, 1024]:
                dstr = "" if d == 0 else str(d)
                lines3.append(f"\tcmpq {dstr}(%rbp,{idx},{sc}), %rax")
                lines3.append(f"\tleaq {dstr}(%r12,{idx},{sc}), %r10")
                c3 += 2
    for imm in [0, 1, -1, 127, -128, 2147483647, -2147483648]:
        lines3.append(f"\tmovq ${imm}, %rax")
        lines3.append(f"\tmovq ${imm}, 16(%rsp)")
        c3 += 2
    lines3.append("\tmovabsq $0x123456789abcdef0, %r11")
    c3 += 1
    batches["mem_sib_imm"] = ("\n".join(lines3) + "\n", c3)

    # Batch 4: SSE / XMM register-register, memory, and RIP-relative + GP-to-XMM transfers
    lines4 = [".data", ".globl g_f64, g_f32", "g_f64:", "\t.quad 42", "g_f32:", "\t.long 7",
              ".text", ".globl batch_sse", "batch_sse:"]
    c4 = 0
    for x1 in xmms[:6]:
        for x2 in xmms[10:16]:
            for op in ["movsd", "movss", "movaps", "addsd", "addss", "subsd", "subss",
                       "mulsd", "mulss", "divsd", "divss", "ucomisd", "ucomiss", "pxor", "pcmpeqd"]:
                lines4.append(f"\t{op} {x1}, {x2}")
                c4 += 1
    for x in ["%xmm0", "%xmm5", "%xmm8", "%xmm15"]:
        for r in ["%rax", "%rcx", "%r9", "%r14"]:
            lines4.append(f"\tmovq {r}, {x}")
            lines4.append(f"\tmovq {x}, {r}")
            lines4.append(f"\tcvtsi2sd {r}, {x}")
            lines4.append(f"\tcvttsd2si {x}, {r}")
            c4 += 4
        for d in [0, 8, -128, 512]:
            dstr = "" if d == 0 else str(d)
            lines4.append(f"\tmovsd {dstr}(%rsp), {x}")
            lines4.append(f"\tmovsd {x}, {dstr}(%r13)")
            lines4.append(f"\tmovq {dstr}(%rbp), {x}")
            lines4.append(f"\tmovq {x}, {dstr}(%rax)")
            c4 += 4
        lines4.append(f"\tmovq g_f64(%rip), {x}")
        lines4.append(f"\tmovq {x}, g_f64(%rip)")
        lines4.append(f"\tmovsd g_f64(%rip), {x}")
        lines4.append(f"\tmovsd {x}, g_f64(%rip)")
        lines4.append(f"\tmovss g_f32(%rip), {x}")
        lines4.append(f"\tmovaps g_f64(%rip), {x}")
        c4 += 6
    batches["sse_xmm"] = ("\n".join(lines4) + "\n", c4)

    # Batch 5: Control flow, local labels, external calls, RIP relocs
    lines5 = [".data", ".globl ext_val", "ext_val:", "\t.quad 99",
              ".text", ".globl batch_ctrl", "batch_ctrl:"]
    c5 = 0
    lines5.append("\tmovq ext_val(%rip), %rax")
    lines5.append("\tleaq ext_val(%rip), %rcx")
    lines5.append("\tmovq %rax, ext_val(%rip)")
    lines5.append("\tmovl ext_val(%rip), %edx")
    c5 += 4
    for jcc in ["je", "jne", "jl", "jge", "jle", "jg", "jb", "jbe", "ja", "jae", "js", "jns", "jmp"]:
        lines5.append(f"\t{jcc} lbl_fwd_{c5}")
        lines5.append("\tnop")
        lines5.append(f"lbl_fwd_{c5}:")
        c5 += 2
    lines5.append("\tcall helper_ext")
    lines5.append("\tcall *%r11")
    lines5.append("\tret")
    c5 += 3
    batches["ctrl_rip_relocs"] = ("\n".join(lines5) + "\n", c5)

    return batches


def run_differential_batches(td: Path) -> tuple[dict, list[str]]:
    batches = build_instruction_batches()
    batch_results = {}
    failures = []
    total_cases = 0

    for name, (asm_src, count) in batches.items():
        total_cases += count
        s_path = td / f"{name}.s"
        z_o = td / f"{name}.zcc.o"
        as_o = td / f"{name}.as.o"
        cl_o = td / f"{name}.clang.o"
        s_path.write_text(asm_src, encoding="utf-8")

        rz = subprocess.run([str(ZCC_BIN), str(s_path), "-c", "-o", str(z_o)], capture_output=True, text=True, timeout=60)
        ra = subprocess.run(["/usr/bin/as", str(s_path), "-o", str(as_o)], capture_output=True, text=True, timeout=60)
        rc = subprocess.run(["clang", "-x", "assembler", "-c", str(s_path), "-o", str(cl_o)], capture_output=True, text=True, timeout=60)

        rec = {
            "instruction_count": count,
            "zcc_rc": rz.returncode,
            "gnu_as_rc": ra.returncode,
            "clang_mc_rc": rc.returncode,
            "mismatches_vs_as": 0,
            "mismatches_vs_clang": 0,
            "reloc_match_vs_as": False,
            "reloc_match_vs_clang": False,
        }
        if rz.returncode != 0 or ra.returncode != 0 or rc.returncode != 0:
            failures.append(f"Batch {name} assemble failed: zcc={rz.returncode} as={ra.returncode} clang={rc.returncode}: {rz.stderr}")
            batch_results[name] = rec
            continue

        zi, zr = disassemble_instructions_and_relocs(z_o)
        ai, ar = disassemble_instructions_and_relocs(as_o)
        ci, cr = disassemble_instructions_and_relocs(cl_o)

        rec["zcc_insns"] = len(zi)
        rec["gnu_as_insns"] = len(ai)
        rec["clang_mc_insns"] = len(ci)
        rec["reloc_match_vs_as"] = (zr == ar)
        rec["reloc_match_vs_clang"] = (zr == cr)

        if len(zi) != len(ai):
            rec["mismatches_vs_as"] = abs(len(zi) - len(ai)) + 1
            failures.append(f"Batch {name} insn count vs as: zcc={len(zi)} as={len(ai)}")
        else:
            for idx, (z_line, a_line) in enumerate(zip(zi, ai)):
                if z_line != a_line:
                    rec["mismatches_vs_as"] += 1
                    if rec["mismatches_vs_as"] <= 5:
                        failures.append(f"Batch {name}@{idx} vs as: zcc='{z_line}' as='{a_line}'")

        if len(zi) != len(ci):
            rec["mismatches_vs_clang"] = abs(len(zi) - len(ci)) + 1
            failures.append(f"Batch {name} insn count vs clang: zcc={len(zi)} clang={len(ci)}")
        else:
            for idx, (z_line, c_line) in enumerate(zip(zi, ci)):
                if z_line != c_line:
                    rec["mismatches_vs_clang"] += 1
                    if rec["mismatches_vs_clang"] <= 5:
                        failures.append(f"Batch {name}@{idx} vs clang: zcc='{z_line}' clang='{c_line}'")

        if not rec["reloc_match_vs_as"] or not rec["reloc_match_vs_clang"]:
            failures.append(f"Batch {name} reloc mismatch: zcc={zr} as={ar} clang={cr}")

        batch_results[name] = rec

    return {"total_instruction_cases": total_cases, "batches": batch_results}, failures


def run_execution_equivalence(td: Path) -> tuple[dict, list[str]]:
    c_src = """#include <stdio.h>
static long long g_arr[4] = {10, 20, 30, 40};
static double calc_sse(double a, double b) {
    double s = a * b + (double)g_arr[2];
    return (s > 10.0) ? (s - 2.5) : (s + 2.5);
}
static long long sib_sum(long long n) {
    long long acc = 0;
    for (long long i = 0; i < n; i++) {
        acc += g_arr[i & 3] + i * 3 - 1;
    }
    return acc;
}
int main(void) {
    double d = calc_sse(3.5, 4.0);
    long long s = sib_sum(12);
    long long out = s + (long long)(d * 2.0);
    printf("OUT=%lld\\n", out);
    return (int)(out & 0x7f);
}
"""
    c_path = td / "exec_eq.c"
    c_path.write_text(c_src, encoding="utf-8")
    z_exe = td / "exec_zcc"
    g_exe = td / "exec_gcc"
    cl_exe = td / "exec_clang"

    rz = subprocess.run([str(ZCC_BIN), str(c_path), "-o", str(z_exe)], capture_output=True, text=True, timeout=60)
    rg = subprocess.run(["gcc", "-O0", str(c_path), "-o", str(g_exe)], capture_output=True, text=True, timeout=60)
    rc = subprocess.run(["clang", "-O0", str(c_path), "-o", str(cl_exe)], capture_output=True, text=True, timeout=60)

    failures = []
    if rz.returncode != 0 or rg.returncode != 0 or rc.returncode != 0:
        failures.append(f"exec_eq compile failed: zcc={rz.returncode} gcc={rg.returncode} clang={rc.returncode}")
        return {"status": "FAIL"}, failures

    ez = subprocess.run([str(z_exe)], capture_output=True, text=True, timeout=15)
    eg = subprocess.run([str(g_exe)], capture_output=True, text=True, timeout=15)
    ec = subprocess.run([str(cl_exe)], capture_output=True, text=True, timeout=15)

    ok = (ez.returncode == eg.returncode == ec.returncode and ez.stdout == eg.stdout == ec.stdout)
    if not ok:
        failures.append(f"exec_eq divergence: zcc=({ez.returncode},{ez.stdout!r}) gcc=({eg.returncode},{eg.stdout!r}) clang=({ec.returncode},{ec.stdout!r})")
    return {
        "status": "PASS" if ok else "FAIL",
        "zcc_rc": ez.returncode, "gcc_rc": eg.returncode, "clang_rc": ec.returncode,
        "stdout": ez.stdout.strip(),
    }, failures


def run_negative_boundaries(td: Path) -> tuple[dict, list[str]]:
    neg_asm = {
        "TR13_oversized_file_line": ".text\n\t# " + ("x" * 70000) + "\n\tret\n",
        "TR13_oversized_code_line": ".text\n\tmovq $" + ("1" * 66000) + ", %rax\n",
        "TR14_disp32_pos_overflow_gp": ".text\n\tmovq 5000000000(%rax), %rbx\n",
        "TR14_disp32_neg_overflow_gp": ".text\n\tleaq -5000000000(%rbp), %rax\n",
        "TR14_disp32_overflow_sib": ".text\n\tcmpq 5000000000(%rax,%rcx,4), %rbx\n",
        "TR14_disp32_overflow_sse": ".text\n\tmovsd 5000000000(%rsp), %xmm0\n",
        "TR14_disp32_overflow_cvtsi": ".text\n\tcvtsi2sd 5000000000(%rax), %xmm0\n",
        "TR16_zero_op_trailing_ret": ".text\n\tret %rax\n",
        "TR16_zero_op_trailing_nop": ".text\n\tnop 1\n",
        "TR16_zero_op_trailing_syscall": ".text\n\tsyscall %rdi\n",
        "oversized_mnemonic": ".text\n\t" + ("a" * 70) + " %rax, %rbx\n",
        "oversized_rip_symbol": ".text\n\tmovq " + ("s" * 200) + "(%rip), %rax\n",
        "leaq_non_memory": ".text\n\tleaq %rax, %rbx\n",
        "rip_base_reg": ".text\n\tmovq 8(%rip), %rax\n",
    }
    results = {}
    failures = []
    for name, asm in neg_asm.items():
        sp = td / f"neg_{name}.s"
        op = td / f"neg_{name}.o"
        sp.write_text(asm, encoding="utf-8")
        r = subprocess.run([str(ZCC_BIN), str(sp), "-c", "-o", str(op)], capture_output=True, text=True, timeout=30)
        rejected = (r.returncode != 0)
        results[name] = {"rejected": rejected, "rc": r.returncode}
        if not rejected:
            failures.append(f"Negative boundary {name} unexpectedly returned 0!")

    # TR-18 CLI delay-load limit rejections
    c_min = td / "min.c"
    c_min.write_text("int main(void) { return 0; }\n", encoding="utf-8")
    # 1. Empty delay-load
    r_empty = subprocess.run([str(ZCC_BIN), "--delay-load=", str(c_min), "-c", "-o", str(td / "d0.o")], capture_output=True, text=True, timeout=20)
    results["TR18_delay_load_empty"] = {"rejected": r_empty.returncode != 0, "rc": r_empty.returncode}
    if r_empty.returncode == 0:
        failures.append("TR18_delay_load_empty unexpectedly passed!")

    # 2. >16 DLLs
    args_17 = [f"--delay-load=d{i}.dll:fn" for i in range(17)]
    r_17 = subprocess.run([str(ZCC_BIN), *args_17, str(c_min), "-c", "-o", str(td / "d17.o")], capture_output=True, text=True, timeout=20)
    results["TR18_delay_load_17_dlls"] = {"rejected": r_17.returncode != 0, "rc": r_17.returncode}
    if r_17.returncode == 0:
        failures.append("TR18_delay_load_17_dlls unexpectedly passed!")

    # 3. >32 functions
    funcs_33 = ",".join(f"f{i}" for i in range(33))
    r_33 = subprocess.run([str(ZCC_BIN), f"--delay-load=a.dll:{funcs_33}", str(c_min), "-c", "-o", str(td / "d33.o")], capture_output=True, text=True, timeout=20)
    results["TR18_delay_load_33_funcs"] = {"rejected": r_33.returncode != 0, "rc": r_33.returncode}
    if r_33.returncode == 0:
        failures.append("TR18_delay_load_33_funcs unexpectedly passed!")

    return results, failures


def run_positive_controls(td: Path) -> tuple[dict, list[str]]:
    """Positive controls that MUST assemble and match instruction semantics."""
    results = {}
    failures = []
    # Input-path tab parity check (movq\t%rax, %rbx vs movq %rax, %rbx)
    s_sp = td / "tab_sp.s"
    s_tb = td / "tab_tb.s"
    o_sp = td / "tab_sp.o"
    o_tb = td / "tab_tb.o"
    s_sp.write_text(".text\n.globl f\nf:\n\tmovq %rax, %rbx\n\tret\n", encoding="utf-8")
    s_tb.write_text(".text\n.globl f\nf:\n\tmovq\t%rax, %rbx\n\tret\n", encoding="utf-8")
    subprocess.run([str(ZCC_BIN), str(s_sp), "-c", "-o", str(o_sp)], check=True, timeout=20)
    subprocess.run([str(ZCC_BIN), str(s_tb), "-c", "-o", str(o_tb)], check=True, timeout=20)
    i_sp, _ = disassemble_instructions_and_relocs(o_sp)
    i_tb, _ = disassemble_instructions_and_relocs(o_tb)
    results["tab_vs_space_parity"] = {"expected_accept": True, "accepted": True, "match": i_sp == i_tb}
    if i_sp != i_tb:
        failures.append("tab_vs_space_parity mismatch")
    return results, failures


def main() -> int:
    with tempfile.TemporaryDirectory() as td_str:
        td = Path(td_str)
        diff_res, diff_fail = run_differential_batches(td)
        exec_res, exec_fail = run_execution_equivalence(td)
        neg_res, neg_fail = run_negative_boundaries(td)
        pos_res, pos_fail = run_positive_controls(td)

    all_failures = diff_fail + exec_fail + neg_fail + pos_fail
    report = {
        "schema": "zkaedi.aparallaktos.differential_equivalence.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "oracles": {
            "gnu_as": subprocess.run(["/usr/bin/as", "--version"], capture_output=True, text=True).stdout.splitlines()[0],
            "clang_mc": subprocess.run(["clang", "--version"], capture_output=True, text=True).stdout.splitlines()[0],
        },
        "instruction_equivalence": diff_res,
        "execution_equivalence": exec_res,
        "negative_boundaries_and_parity": neg_res,
        "failure_count": len(all_failures),
        "failures": all_failures[:25],
        "verdict": "PASS" if len(all_failures) == 0 else "FAIL",
    }

    out_path = REPO_ROOT / "evidence" / "anamphisbetetos" / "DIFFERENTIAL_EQUIVALENCE_REPORT.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(
        f"APARALLAKTOS DIFF: total_insns={diff_res['total_instruction_cases']} "
        f"exec={exec_res['status']} neg_cases={len(neg_res)} failures={len(all_failures)}"
    )
    if all_failures:
        for f in all_failures[:15]:
            print("FAIL:", f)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
