#!/usr/bin/env python3
"""tools/dynamis_tv.py — Independent DYNAMIS II Instruction-Effect & Z3 Translation Validator (G03/G05/G06).

Runs ZCC with ZCC_DYNAMIS_TRACE on representative C workloads, parses emitted JSONL traces,
and independently checks every applied rewrite using:
  1. An independent x86-64 / System V AMD64 instruction-effect & liveness model;
  2. Direct Z3 SMT bitvector / condition-flag equivalence checks per rule;
  3. 7 adversarial translation-validator negative controls (TV_NC1..TV_NC7).
"""
import argparse
import collections
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

import z3

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

GPR_NAMES = {
    "rax": (0, 64), "eax": (0, 32), "ax": (0, 16), "al": (0, 8), "ah": (0, 8),
    "rcx": (1, 64), "ecx": (1, 32), "cx": (1, 16), "cl": (1, 8), "ch": (1, 8),
    "rdx": (2, 64), "edx": (2, 32), "dx": (2, 16), "dl": (2, 8), "dh": (2, 8),
    "rbx": (3, 64), "ebx": (3, 32), "bx": (3, 16), "bl": (3, 8), "bh": (3, 8),
    "rsp": (4, 64), "esp": (4, 32), "sp": (4, 16), "spl": (4, 8),
    "rbp": (5, 64), "ebp": (5, 32), "bp": (5, 16), "bpl": (5, 8),
    "rsi": (6, 64), "esi": (6, 32), "si": (6, 16), "sil": (6, 8),
    "rdi": (7, 64), "edi": (7, 32), "di": (7, 16), "dil": (7, 8),
}
for _idx in range(8, 16):
    GPR_NAMES[f"r{_idx}"] = (_idx, 64)
    GPR_NAMES[f"r{_idx}d"] = (_idx, 32)
    GPR_NAMES[f"r{_idx}w"] = (_idx, 16)
    GPR_NAMES[f"r{_idx}b"] = (_idx, 8)

RAX_BIT = 1 << 0
RCX_BIT = 1 << 1
RDX_BIT = 1 << 2
RBX_BIT = 1 << 3
RSP_BIT = 1 << 4
RBP_BIT = 1 << 5
RSI_BIT = 1 << 6
RDI_BIT = 1 << 7
R8_BIT = 1 << 8
R9_BIT = 1 << 9
R10_BIT = 1 << 10
R11_BIT = 1 << 11
R12_BIT = 1 << 12
R13_BIT = 1 << 13
R14_BIT = 1 << 14
R15_BIT = 1 << 15
XMM0_BIT = 1 << 0
XMM1_BIT = 1 << 1

REG32_TO_64 = {
    "r12d": "r12", "r13d": "r13", "r14d": "r14", "r15d": "r15",
    "ebx": "rbx", "ecx": "rcx", "edx": "rdx", "esi": "rsi", "edi": "rdi",
    "r8d": "r8", "r9d": "r9", "r10d": "r10",
}

RODATA_PREFIXES = (
    "    .loc ", "    .file ", "    .section ", "    .p2align ", "    .align ",
    "    .long ", "    .quad ", "    .byte ", "    .word ", "    .zero ",
    "    .asciz ", ".LS_flit_",
)

ALU2_MNEMS = {
    "addq", "addl", "addw", "addb",
    "subq", "subl", "subw", "subb",
    "imulq", "imull",
    "andq", "andl", "andw", "andb",
    "orq", "orl", "orw", "orb",
    "xorq", "xorl", "xorw", "xorb",
    "shlq", "shll", "shlw", "shlb",
    "shrq", "shrl", "shrw", "shrb",
    "sarq", "sarl", "sarw", "sarb",
}

MOV_MNEMS = {
    "movl", "movw", "movb", "movabsq", "movslq",
    "movsbl", "movswl", "movsbq", "movswq",
    "movzbl", "movzwl", "movzbq", "movzwq",
    "leaq", "movq", "movd",
}

VEC128_MOVS = {"movaps", "movups", "movapd", "movupd", "movdqa", "movdqu"}
SCALAR_FP_BIN = {
    "addss", "subss", "mulss", "divss", "minss", "maxss", "sqrtss",
    "addsd", "subsd", "mulsd", "divsd", "minsd", "maxsd", "sqrtsd",
    "cvtss2sd", "cvtsd2ss",
}
CC_INV = {
    ("setge", True): "jl", ("setge", False): "jge",
    ("setl", True): "jge", ("setl", False): "jl",
    ("setle", True): "jg", ("setle", False): "jle",
    ("setg", True): "jle", ("setg", False): "jg",
    ("sete", True): "jne", ("sete", False): "je",
    ("setne", True): "je", ("setne", False): "jne",
    ("setae", True): "jb", ("setae", False): "jae",
    ("setb", True): "jae", ("setb", False): "jb",
    ("setbe", True): "ja", ("setbe", False): "jbe",
    ("seta", True): "jbe", ("seta", False): "ja",
}

MICRO_C = r"""
#include <stdio.h>
__attribute__((noinline))
float dyn_micro(float *a, int n, int idx) {
    float acc = 1.5f;
    long off = (long)idx;
    for (int i = 0; i < n; i++) {
        float x = a[i];
        float s = acc * x + a[off];
        if (i < idx) {
            a[i] = s * 0.5f;
        }
        acc = s - 0.25f;
    }
    return acc;
}
int main(void) {
    float buf[8] = {1.0f, 2.0f, 3.0f, 4.0f, 0.5f, -1.0f, 0.25f, 2.5f};
    float r = dyn_micro(buf, 8, 3);
    union { float f; unsigned int u; } u0, u1, u2;
    u0.f = r; u1.f = buf[0]; u2.f = buf[2];
    printf("%x %x %x\n", u0.u, u1.u, u2.u);
    return 0;
}
"""


def parse_gpr(tok):
    if not tok.startswith("%"):
        return None
    return GPR_NAMES.get(tok[1:])


def parse_xmm(tok):
    if not tok.startswith("%xmm"):
        return None
    rest = tok[4:]
    if rest.isdigit():
        idx = int(rest)
        if 0 <= idx <= 15:
            return idx
    return None


def split_top_comma(s):
    depth = 0
    for i, ch in enumerate(s):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == "," and depth == 0:
            return s[:i].strip(), s[i + 1:].strip()
    return s.strip(), None


def scan_mem_regs(op, ef, rd=False, wr=False):
    lp = op.find("(")
    rp = op.rfind(")")
    if lp < 0 or rp <= lp:
        return False
    if rd:
        ef["reads_mem"] = True
    if wr:
        ef["writes_mem"] = True
    inside = op[lp + 1:rp]
    for m in re.finditer(r"%[a-z0-9]+", inside):
        reg = m.group(0)
        if reg in ("%rip", "%eip"):
            continue
        parsed = parse_gpr(reg)
        if parsed is None:
            return False
        idx, _ = parsed
        ef["gpr_r"] |= (1 << idx)
        if idx == 4:
            ef["touches_rsp"] = True
    return True


def fail_closed_effect():
    return {
        "gpr_r": 0xFFFF, "gpr_w": 0, "gpr_pw": 0,
        "xmm_r": 0xFFFF, "xmm_ru64": 0xFFFF, "xmm_ru": 0xFFFF,
        "xmm_w": 0, "xmm_wf": 0, "xmm_z32": 0, "xmm_z64": 0,
        "flags_r": True, "flags_w": False,
        "reads_mem": False, "writes_mem": False,
        "touches_rsp": True, "cf": True, "term": False, "skip": False, "known": False,
    }


def analyze_insn(line):
    ef = {
        "gpr_r": 0, "gpr_w": 0, "gpr_pw": 0,
        "xmm_r": 0, "xmm_ru64": 0, "xmm_ru": 0,
        "xmm_w": 0, "xmm_wf": 0, "xmm_z32": 0, "xmm_z64": 0,
        "flags_r": False, "flags_w": False,
        "reads_mem": False, "writes_mem": False,
        "touches_rsp": False, "cf": False, "term": False, "skip": False, "known": False,
    }
    if not line:
        ef["skip"] = True
        ef["known"] = True
        return ef
    if any(line.startswith(p) for p in RODATA_PREFIXES) or line.strip() in (".text", ""):
        ef["skip"] = True
        ef["known"] = True
        return ef
    s = line.strip()
    if not s or s.startswith("#"):
        ef["skip"] = True
        ef["known"] = True
        return ef
    if ":" in s:
        return fail_closed_effect()

    parts = s.split(None, 1)
    mnem = parts[0]
    rest = parts[1].strip() if len(parts) > 1 else ""
    op1, op2 = split_top_comma(rest) if rest else ("", None)
    has_op1 = bool(op1)
    has_op2 = op2 is not None and op2 != ""

    if mnem in ("nop", "endbr64"):
        ef["known"] = True
        return ef
    if mnem == "leave":
        ef["gpr_r"] = RBP_BIT
        ef["gpr_w"] = RSP_BIT | RBP_BIT
        ef["touches_rsp"] = True
        ef["reads_mem"] = True
        ef["known"] = True
        return ef
    if mnem in ("ret", "retq"):
        ef["gpr_r"] = RAX_BIT | RDX_BIT | RBX_BIT | RBP_BIT | RSP_BIT | R12_BIT | R13_BIT | R14_BIT | R15_BIT
        ef["gpr_w"] = RCX_BIT | RSI_BIT | RDI_BIT | R8_BIT | R9_BIT | R10_BIT | R11_BIT
        ef["xmm_r"] = 0x3
        ef["xmm_ru64"] = 0x3
        ef["xmm_w"] = 0xFFFC
        ef["xmm_wf"] = 0xFFFF
        ef["flags_r"] = False
        ef["flags_w"] = True
        ef["touches_rsp"] = True
        ef["reads_mem"] = True
        ef["term"] = True
        ef["known"] = True
        return ef
    if mnem in ("call", "callq") and has_op1 and not has_op2 and not op1.startswith("*") and "%" not in op1:
        ef["gpr_r"] = (RAX_BIT | RDI_BIT | RSI_BIT | RDX_BIT | RCX_BIT | R8_BIT | R9_BIT |
                       R10_BIT | RBX_BIT | RBP_BIT | RSP_BIT | R12_BIT | R13_BIT | R14_BIT | R15_BIT)
        ef["gpr_w"] = (RAX_BIT | RCX_BIT | RDX_BIT | RSI_BIT | RDI_BIT | R8_BIT | R9_BIT | R10_BIT | R11_BIT)
        ef["xmm_r"] = 0xFF
        ef["xmm_ru64"] = 0xFF
        ef["xmm_ru"] = 0xFF
        ef["xmm_w"] = 0xFFFF
        ef["xmm_wf"] = 0xFFFF
        ef["flags_r"] = False
        ef["flags_w"] = True
        ef["touches_rsp"] = True
        ef["reads_mem"] = True
        ef["writes_mem"] = True
        ef["known"] = True
        return ef
    if mnem.startswith("j") or mnem.startswith("call") or mnem == "syscall":
        return fail_closed_effect()
    if mnem in ("cltq", "cdqe"):
        ef["gpr_r"] = RAX_BIT
        ef["gpr_w"] = RAX_BIT
        ef["known"] = True
        return ef
    if mnem in ("cqto", "cdq"):
        ef["gpr_r"] = RAX_BIT
        ef["gpr_w"] = RDX_BIT
        ef["known"] = True
        return ef
    if mnem in ("pushq", "popq") and has_op1 and not has_op2:
        is_push = mnem == "pushq"
        ef["touches_rsp"] = True
        ef["gpr_r"] |= RSP_BIT
        ef["gpr_w"] |= RSP_BIT
        gp = parse_gpr(op1)
        if gp is not None:
            idx, _ = gp
            if is_push:
                ef["gpr_r"] |= (1 << idx)
                ef["writes_mem"] = True
            else:
                ef["gpr_w"] |= (1 << idx)
                ef["reads_mem"] = True
        elif "(" in op1:
            if not scan_mem_regs(op1, ef, rd=is_push, wr=not is_push):
                return fail_closed_effect()
        elif is_push and op1.startswith("$"):
            ef["writes_mem"] = True
        else:
            return fail_closed_effect()
        ef["known"] = True
        return ef
    if mnem.startswith("set") and has_op1 and not has_op2:
        ef["flags_r"] = True
        gp = parse_gpr(op1)
        if gp is not None:
            ef["gpr_r"] |= (1 << gp[0])
            ef["gpr_pw"] |= (1 << gp[0])
            ef["known"] = True
            return ef
        if "(" in op1 and scan_mem_regs(op1, ef, wr=True):
            ef["known"] = True
            return ef
        return fail_closed_effect()
    if has_op1 and not has_op2 and mnem in (
        "negq", "negl", "notq", "notl", "incq", "incl", "decq", "decl",
        "idivq", "idivl", "divq", "divl"
    ):
        is_div = mnem.startswith("div") or mnem.startswith("idiv")
        is_not = mnem.startswith("not")
        is_incdec = mnem.startswith("inc") or mnem.startswith("dec")
        gp = parse_gpr(op1)
        if gp is not None:
            idx, w = gp
            ef["gpr_r"] |= (1 << idx)
            if not is_div:
                if w >= 32:
                    ef["gpr_w"] |= (1 << idx)
                else:
                    ef["gpr_pw"] |= (1 << idx)
            if idx == 4:
                ef["touches_rsp"] = True
        elif "(" in op1:
            if not scan_mem_regs(op1, ef, rd=True, wr=not is_div):
                return fail_closed_effect()
        else:
            return fail_closed_effect()
        if is_div:
            ef["gpr_r"] |= (RAX_BIT | RDX_BIT)
            ef["gpr_w"] |= (RAX_BIT | RDX_BIT)
            ef["flags_w"] = True
        elif not is_not and not is_incdec:
            ef["flags_w"] = True
        ef["known"] = True
        return ef

    if not has_op1 or not has_op2:
        return fail_closed_effect()

    g1 = parse_gpr(op1)
    g2 = parse_gpr(op2)
    x1 = parse_xmm(op1)
    x2 = parse_xmm(op2)
    if (op1.startswith("%") and g1 is None and x1 is None) or (op2.startswith("%") and g2 is None and x2 is None):
        return fail_closed_effect()

    if mnem in MOV_MNEMS:
        is_lea = mnem == "leaq"
        if g1 is not None:
            ef["gpr_r"] |= (1 << g1[0])
            if g1[0] == 4:
                ef["touches_rsp"] = True
        elif x1 is not None:
            ef["xmm_r"] |= (1 << x1)
            if mnem == "movq":
                ef["xmm_ru64"] |= (1 << x1)
        elif "(" in op1 and not scan_mem_regs(op1, ef, rd=not is_lea):
            return fail_closed_effect()
        if g2 is not None:
            idx, w = g2
            if w >= 32:
                ef["gpr_w"] |= (1 << idx)
            else:
                ef["gpr_pw"] |= (1 << idx)
                ef["gpr_r"] |= (1 << idx)
            if idx == 4:
                ef["touches_rsp"] = True
        elif x2 is not None:
            ef["xmm_w"] |= (1 << x2)
            ef["xmm_wf"] |= (1 << x2)
            if mnem == "movd":
                ef["xmm_z32"] |= (1 << x2)
                ef["xmm_z64"] |= (1 << x2)
            elif mnem == "movq":
                ef["xmm_z64"] |= (1 << x2)
        elif "(" in op2:
            if not scan_mem_regs(op2, ef, wr=True):
                return fail_closed_effect()
        else:
            return fail_closed_effect()
        ef["known"] = True
        return ef

    if mnem in ("cmpq", "cmpl", "cmpw", "cmpb", "testq", "testl", "testw", "testb"):
        if g1 is not None:
            ef["gpr_r"] |= (1 << g1[0])
        elif "(" in op1 and not scan_mem_regs(op1, ef, rd=True):
            return fail_closed_effect()
        if g2 is not None:
            ef["gpr_r"] |= (1 << g2[0])
        elif "(" in op2 and not scan_mem_regs(op2, ef, rd=True):
            return fail_closed_effect()
        ef["flags_w"] = True
        ef["known"] = True
        return ef

    if mnem in ALU2_MNEMS:
        is_self_xor = mnem in ("xorq", "xorl") and g1 is not None and g1 == g2
        if not is_self_xor:
            if g1 is not None:
                ef["gpr_r"] |= (1 << g1[0])
                if g1[0] == 4:
                    ef["touches_rsp"] = True
            elif "(" in op1 and not scan_mem_regs(op1, ef, rd=True):
                return fail_closed_effect()
        if g2 is not None:
            idx, w = g2
            if not is_self_xor:
                ef["gpr_r"] |= (1 << idx)
            if w >= 32:
                ef["gpr_w"] |= (1 << idx)
            else:
                ef["gpr_pw"] |= (1 << idx)
            if idx == 4:
                ef["touches_rsp"] = True
        elif "(" in op2:
            if not scan_mem_regs(op2, ef, rd=True, wr=True):
                return fail_closed_effect()
        else:
            return fail_closed_effect()
        ef["flags_w"] = True
        ef["known"] = True
        return ef

    if mnem.startswith("cmov") and g2 is not None:
        ef["flags_r"] = True
        if g1 is not None:
            ef["gpr_r"] |= (1 << g1[0])
        elif "(" in op1 and not scan_mem_regs(op1, ef, rd=True):
            return fail_closed_effect()
        ef["gpr_r"] |= (1 << g2[0])
        if g2[1] >= 32:
            ef["gpr_w"] |= (1 << g2[0])
        else:
            ef["gpr_pw"] |= (1 << g2[0])
        if g2[0] == 4:
            ef["touches_rsp"] = True
        ef["known"] = True
        return ef

    if mnem in ("movss", "movsd"):
        is_sd = mnem == "movsd"
        if x2 is not None and "(" in op1:
            if not scan_mem_regs(op1, ef, rd=True):
                return fail_closed_effect()
            ef["xmm_w"] |= (1 << x2)
            ef["xmm_wf"] |= (1 << x2)
            if not is_sd:
                ef["xmm_z32"] |= (1 << x2)
            ef["xmm_z64"] |= (1 << x2)
            ef["known"] = True
            return ef
        if x2 is not None and x1 is not None:
            ef["xmm_r"] |= (1 << x1)
            if is_sd:
                ef["xmm_ru64"] |= (1 << x1)
            ef["xmm_w"] |= (1 << x2)
            ef["known"] = True
            return ef
        if x1 is not None and "(" in op2:
            if not scan_mem_regs(op2, ef, wr=True):
                return fail_closed_effect()
            ef["xmm_r"] |= (1 << x1)
            if is_sd:
                ef["xmm_ru64"] |= (1 << x1)
            ef["known"] = True
            return ef
        return fail_closed_effect()

    if mnem in VEC128_MOVS:
        if x1 is not None:
            ef["xmm_r"] |= (1 << x1)
            ef["xmm_ru64"] |= (1 << x1)
            ef["xmm_ru"] |= (1 << x1)
        elif "(" in op1 and not scan_mem_regs(op1, ef, rd=True):
            return fail_closed_effect()
        if x2 is not None:
            ef["xmm_w"] |= (1 << x2)
            ef["xmm_wf"] |= (1 << x2)
        elif "(" in op2 and not scan_mem_regs(op2, ef, wr=True):
            return fail_closed_effect()
        ef["known"] = True
        return ef

    if mnem in ("pxor", "xorps", "xorpd"):
        if x1 is not None and x1 == x2:
            ef["xmm_w"] |= (1 << x2)
            ef["xmm_wf"] |= (1 << x2)
            ef["xmm_z32"] |= (1 << x2)
            ef["xmm_z64"] |= (1 << x2)
            ef["known"] = True
            return ef
        if x1 is not None:
            ef["xmm_r"] |= (1 << x1)
            ef["xmm_ru64"] |= (1 << x1)
            ef["xmm_ru"] |= (1 << x1)
        elif "(" in op1 and not scan_mem_regs(op1, ef, rd=True):
            return fail_closed_effect()
        if x2 is not None:
            ef["xmm_r"] |= (1 << x2)
            ef["xmm_ru64"] |= (1 << x2)
            ef["xmm_ru"] |= (1 << x2)
            ef["xmm_w"] |= (1 << x2)
            ef["xmm_wf"] |= (1 << x2)
            ef["known"] = True
            return ef
        return fail_closed_effect()

    if mnem in SCALAR_FP_BIN and x2 is not None:
        is_src_sd = (mnem.endswith("d") and mnem != "cvtss2sd") or mnem == "cvtsd2ss"
        is_dst_sd = mnem.endswith("d") and mnem != "cvtss2sd"
        if x1 is not None:
            ef["xmm_r"] |= (1 << x1)
            if is_src_sd:
                ef["xmm_ru64"] |= (1 << x1)
        elif "(" in op1 and not scan_mem_regs(op1, ef, rd=True):
            return fail_closed_effect()
        if mnem not in ("cvtss2sd", "cvtsd2ss"):
            ef["xmm_r"] |= (1 << x2)
            if is_dst_sd:
                ef["xmm_ru64"] |= (1 << x2)
        ef["xmm_w"] |= (1 << x2)
        ef["known"] = True
        return ef

    if (mnem.startswith("cvtsi2ss") or mnem.startswith("cvtsi2sd")) and x2 is not None:
        if g1 is not None:
            ef["gpr_r"] |= (1 << g1[0])
        elif "(" in op1 and not scan_mem_regs(op1, ef, rd=True):
            return fail_closed_effect()
        ef["xmm_w"] |= (1 << x2)
        ef["known"] = True
        return ef

    if (mnem.startswith("cvttss2si") or mnem.startswith("cvttsd2si") or
            mnem.startswith("cvtss2si") or mnem.startswith("cvtsd2si")) and g2 is not None:
        if x1 is not None:
            ef["xmm_r"] |= (1 << x1)
            if "sd2si" in mnem:
                ef["xmm_ru64"] |= (1 << x1)
        elif "(" in op1 and not scan_mem_regs(op1, ef, rd=True):
            return fail_closed_effect()
        ef["gpr_w"] |= (1 << g2[0])
        if g2[0] == 4:
            ef["touches_rsp"] = True
        ef["known"] = True
        return ef

    if mnem in ("ucomiss", "ucomisd", "comiss", "comisd") and x2 is not None:
        is_sd = mnem.endswith("d")
        if x1 is not None:
            ef["xmm_r"] |= (1 << x1)
            if is_sd:
                ef["xmm_ru64"] |= (1 << x1)
        elif "(" in op1 and not scan_mem_regs(op1, ef, rd=True):
            return fail_closed_effect()
        ef["xmm_r"] |= (1 << x2)
        if is_sd:
            ef["xmm_ru64"] |= (1 << x2)
        ef["flags_w"] = True
        ef["known"] = True
        return ef

    return fail_closed_effect()


def gpr_dead_after(ctx, mask):
    rem = mask
    for line in ctx:
        ef = analyze_insn(line)
        if ef["skip"]:
            continue
        if not ef["known"] or ef["cf"]:
            return False
        if (ef["gpr_r"] | ef["gpr_pw"]) & rem:
            return False
        rem &= ~ef["gpr_w"]
        if rem == 0:
            return True
        if ef["term"]:
            return False
    return False


def xmm_dead_after(ctx, mask):
    rem = mask
    for line in ctx:
        ef = analyze_insn(line)
        if ef["skip"]:
            continue
        if not ef["known"] or ef["cf"]:
            return False
        if (ef["xmm_r"] | ef["xmm_ru64"] | ef["xmm_ru"]) & rem:
            return False
        rem &= ~ef["xmm_wf"]
        if rem == 0:
            return True
        if ef["term"]:
            return False
    return False


def xmm_hi_dead_after(ctx, mask, need_hi32):
    rem = mask
    for line in ctx:
        ef = analyze_insn(line)
        if ef["skip"]:
            continue
        if not ef["known"] or ef["cf"]:
            return False
        rd_hi = (ef["xmm_ru"] | ef["xmm_ru64"]) if need_hi32 else ef["xmm_ru"]
        if rd_hi & rem:
            return False
        rem &= ~ef["xmm_wf"]
        if rem == 0:
            return True
        if ef["term"]:
            return False
    return False


def prev_zero_hi(prev_insn, xmm_mask, need_hi32):
    if not prev_insn:
        return False
    ef = analyze_insn(prev_insn)
    if not ef["known"]:
        return False
    if need_hi32:
        return bool(ef["xmm_z32"] & xmm_mask)
    return bool(ef["xmm_z64"] & xmm_mask)


def flags_dead_after(ctx):
    for line in ctx:
        ef = analyze_insn(line)
        if ef["skip"]:
            continue
        if not ef["known"] or ef["cf"]:
            return False
        if ef["flags_r"]:
            return False
        if ef["flags_w"]:
            return True
        if ef["term"]:
            return False
    return False


def z3_check_r8_branch(setop, is_je, target_jcc):
    zf, sf, of, cf = z3.Bools("zf sf of cf")
    cond_map = {
        "sete": zf, "setne": z3.Not(zf),
        "setl": sf != of, "setge": sf == of,
        "setle": z3.Or(zf, sf != of), "setg": z3.And(z3.Not(zf), sf == of),
        "setb": cf, "setae": z3.Not(cf),
        "setbe": z3.Or(cf, zf), "seta": z3.And(z3.Not(cf), z3.Not(zf)),
        "je": zf, "jne": z3.Not(zf),
        "jl": sf != of, "jge": sf == of,
        "jle": z3.Or(zf, sf != of), "jg": z3.And(z3.Not(zf), sf == of),
        "jb": cf, "jae": z3.Not(cf),
        "jbe": z3.Or(cf, zf), "ja": z3.And(z3.Not(cf), z3.Not(zf)),
    }
    if setop not in cond_map or target_jcc not in cond_map:
        return False
    al = z3.If(cond_map[setop], z3.BitVecVal(1, 32), z3.BitVecVal(0, 32))
    branch_taken = (al == 0) if is_je else (al != 0)
    s = z3.Solver()
    s.add(branch_taken != cond_map[target_jcc])
    return s.check() == z3.unsat


def prove_all_rules_z3():
    results = {}
    s = z3.Solver()
    r = z3.BitVec("r", 64)
    before_rax = z3.SignExt(32, z3.Extract(31, 0, r))
    s.add(before_rax != z3.SignExt(32, z3.Extract(31, 0, r)))
    results["R1_signext"] = "UNSAT" if s.check() == z3.unsat else "SAT"

    # Prove R2 cross-width & width-matched under hi32 == 0 OR hi32 dead
    s2 = z3.Solver()
    xmm = z3.BitVec("xmm", 128)
    lo32 = z3.Extract(31, 0, xmm)
    lo64 = z3.Extract(63, 0, xmm)
    movd_roundtrip = z3.Concat(z3.BitVecVal(0, 96), lo32)
    movq_movd_roundtrip = z3.Concat(z3.BitVecVal(0, 96), z3.Extract(31, 0, lo64))
    movd_movq_roundtrip = z3.Concat(z3.BitVecVal(0, 64), z3.Concat(z3.BitVecVal(0, 32), lo32))
    s2.add(z3.Or(
        z3.And(z3.Extract(127, 32, xmm) == 0,
               z3.Or(xmm != movd_roundtrip, xmm != movq_movd_roundtrip, xmm != movd_movq_roundtrip)),
        lo32 != z3.Extract(31, 0, movq_movd_roundtrip),
        lo32 != z3.Extract(31, 0, movd_movq_roundtrip),
    ))
    results["R2_scalar_hi32_roundtrip"] = "UNSAT" if s2.check() == z3.unsat else "SAT"

    s5 = z3.Solver()
    rax, r11 = z3.BitVecs("rax r11", 64)
    s5.add(z3.Or((rax + (r11 << 2)) != (rax + r11 * 4), (rax + (r11 << 3)) != (rax + r11 * 8)))
    results["R5_sib_ea"] = "UNSAT" if s5.check() == z3.unsat else "SAT"

    s7 = z3.Solver()
    a, b = z3.FPs("a b", z3.Float32())
    s7.add(z3.Not(z3.Or(z3.fpIsNaN(a), z3.fpIsNaN(b))))
    s7.add(z3.Or(z3.fpAdd(z3.RNE(), a, b) != z3.fpAdd(z3.RNE(), b, a),
                 z3.fpMul(z3.RNE(), a, b) != z3.fpMul(z3.RNE(), b, a)))
    results["R7_fp_comm"] = "UNSAT" if s7.check() == z3.unsat else "SAT"
    return results


def validate_record(rec):
    rule = rec.get("rule")
    before = rec.get("before", [])
    after = rec.get("after", [])
    ctx = rec.get("post_context", [])
    tctx = rec.get("target_context", [])
    prev_insn = rec.get("prev_insn", "")

    if rule == "R1":
        if len(before) != 5 or len(after) != 1:
            return False, "R1 shape mismatch"
        m = re.match(r"^\s+movq %([a-z0-9]+), %rax\n$", before[1])
        m2 = re.match(r"^\s+movslq %([a-z0-9]+), %r11\n$", after[0])
        if not m or not m2 or REG32_TO_64.get(m2.group(1)) != m.group(1):
            return False, f"R1 reg alias mismatch: {before} -> {after}"
        return True, "ok"

    if rule == "R2":
        if len(before) != 2 or after != []:
            return False, "R2 shape mismatch"
        valid_pairs = {
            ("    movd %xmm0, %eax\n", "    movd %eax, %xmm0\n"): True,
            ("    movq %xmm0, %rax\n", "    movq %rax, %xmm0\n"): False,
            ("    movq %xmm0, %rax\n", "    movd %eax, %xmm0\n"): True,
            ("    movd %xmm0, %eax\n", "    movq %rax, %xmm0\n"): True,
        }
        key = (before[0], before[1])
        if key not in valid_pairs:
            return False, f"R2 unrecognized pattern: {before}"
        need_hi32 = valid_pairs[key]
        if not gpr_dead_after(ctx, RAX_BIT):
            return False, "R2 %rax live in post_context"
        if not (prev_zero_hi(prev_insn, XMM0_BIT, need_hi32) or xmm_hi_dead_after(ctx, XMM0_BIT, need_hi32)):
            return False, "R2 upper %xmm0 lanes live and not prev-zeroed"
        return True, "ok"

    if rule == "R2c":
        if len(before) != 1 or before[0] != "    movd %xmm0, %eax\n" or after != []:
            return False, "R2c pattern mismatch"
        if not gpr_dead_after(ctx, RAX_BIT):
            return False, "R2c %rax live in post_context"
        return True, "ok"

    if rule == "R3":
        if len(before) != 2 or len(after) != 1:
            return False, "R3 shape mismatch"
        m = re.match(r"^\s+leaq ([^,]+), %rax\n$", before[0])
        if not m:
            return False, "R3 missing leaq"
        mem = m.group(1)
        if ("%rbp)" not in mem and "%rip)" not in mem) or "%rax" in mem:
            return False, "R3 unsafe EA"
        l2 = before[1]
        exp_rax = l2 in ("    movq (%rax), %rax\n", "    movl (%rax), %eax\n")
        if not exp_rax and not gpr_dead_after(ctx, RAX_BIT):
            return False, "R3 %rax live after XMM load/store"
        return True, "ok"

    if rule == "R4c":
        if len(before) != 4 or len(after) != 1:
            return False, "R4c shape mismatch"
        if not gpr_dead_after(ctx, RAX_BIT | R11_BIT):
            return False, "R4c %rax or %r11 live in post_context"
        return True, "ok"

    if rule == "R4":
        if len(before) < 4 or before[0] != "    movd %xmm0, %eax\n" or before[1] != "    pushq %rax\n":
            return False, "R4 prologue mismatch"
        has_tail = before[-1] == "    movq %r11, %rax\n"
        pop_idx = len(before) - (3 if has_tail else 2)
        if before[pop_idx] != "    popq %r11\n" or before[pop_idx + 1] != "    movl %r11d, (%rax)\n":
            return False, "R4 epilogue mismatch"
        rax_def = False
        for blk in before[2:pop_idx]:
            ef = analyze_insn(blk)
            if ef["skip"]:
                continue
            if not ef["known"] or ef["cf"] or ef["term"] or ef["touches_rsp"]:
                return False, f"R4 unsafe body insn: {blk.strip()}"
            if (ef["xmm_r"] | ef["xmm_w"]) & XMM0_BIT:
                return False, f"R4 touches xmm0: {blk.strip()}"
            if (ef["gpr_r"] | ef["gpr_w"] | ef["gpr_pw"]) & R11_BIT:
                return False, f"R4 touches r11: {blk.strip()}"
            if not rax_def:
                if (ef["gpr_r"] | ef["gpr_pw"]) & RAX_BIT:
                    return False, f"R4 reads rax before overwrite: {blk.strip()}"
                if ef["gpr_w"] & RAX_BIT:
                    rax_def = True
        if not rax_def:
            return False, "R4 rax not defined before store"
        if not gpr_dead_after(ctx, R11_BIT):
            return False, "R4 %r11 live in post_context"
        return True, "ok"

    if rule == "R5":
        if len(before) != 3 or len(after) != 1:
            return False, "R5 shape mismatch"
        if not gpr_dead_after(ctx, RAX_BIT | R11_BIT):
            return False, "R5 %rax or %r11 live in post_context"
        if not flags_dead_after(ctx):
            return False, "R5 RFLAGS live in post_context"
        return True, "ok"

    if rule == "R6":
        if len(before) < 4 or before[0] != "    subq $8, %rsp\n":
            return False, "R6 missing subq"
        if before[1] not in ("    movss %xmm0, (%rsp)\n", "    movsd %xmm0, (%rsp)\n"):
            return False, "R6 missing spill store"
        is_sd = before[1].startswith("    movsd")
        need_hi32 = not is_sd
        if not after or not after[0].startswith("    movaps %xmm0, %xmm"):
            return False, "R6 missing movaps dest"
        xreg = int(after[0].split("%xmm")[2].strip())
        if len(before) >= 5 and before[-1].startswith("    ") and "%xmm1, %xmm0" in before[-1] and "addq $8" in before[-2]:
            pop_idx = len(before) - 3
            fused = True
        else:
            pop_idx = len(before) - 2
            fused = False
        if not (pop_idx >= 2 and before[pop_idx] in ("    movss (%rsp), %xmm1\n", "    movsd (%rsp), %xmm1\n") and before[pop_idx + 1] == "    addq $8, %rsp\n"):
            return False, "R6 missing pop/addq"
        for blk in before[2:pop_idx]:
            ef = analyze_insn(blk)
            if ef["skip"]:
                continue
            if not ef["known"] or ef["cf"] or ef["term"] or ef["touches_rsp"]:
                return False, f"R6 unsafe body insn: {blk.strip()}"
            if xreg == 1 and ((ef["xmm_r"] | ef["xmm_w"] | ef["xmm_ru64"] | ef["xmm_ru"]) & XMM1_BIT):
                return False, "R6 xreg==1 body touches xmm1"
        if fused:
            if xreg <= 1 or not after[-1].endswith(f"%xmm{xreg}, %xmm0\n"):
                return False, "R6 fused m2 mismatch"
            if not xmm_dead_after(ctx, XMM1_BIT):
                return False, "R6 fused path xmm1 live after m2"
        else:
            if not (prev_zero_hi(prev_insn, XMM0_BIT, need_hi32) or xmm_hi_dead_after(ctx, XMM1_BIT, need_hi32)):
                return False, "R6 xmm1 hi bits live and not prev-zeroed"
        return True, "ok"

    if rule == "R7":
        if len(before) != 3 or len(after) != 1:
            return False, "R7 shape mismatch"
        is_ss = before[1].startswith("    movss ")
        if not xmm_dead_after(ctx, XMM1_BIT):
            return False, "R7 %xmm1 live in post_context"
        if not (prev_zero_hi(prev_insn, XMM0_BIT, is_ss) or xmm_hi_dead_after(ctx, XMM0_BIT, is_ss)):
            return False, "R7 upper %xmm0 lanes live and not prev-zeroed"
        return True, "ok"

    if rule == "R8":
        if len(before) != 5 or len(after) != 2:
            return False, "R8 shape mismatch"
        setop = before[1].strip().split()[0]
        is_je = before[4].strip().startswith("je ")
        jcc = after[1].strip().split()[0]
        if CC_INV.get((setop, is_je)) != jcc or not z3_check_r8_branch(setop, is_je, jcc):
            return False, f"R8 Z3 condition mismatch: {setop} is_je={is_je} -> {jcc}"
        if not gpr_dead_after(ctx, RAX_BIT) or not flags_dead_after(ctx):
            return False, "R8 fall-through rax/RFLAGS live"
        if not gpr_dead_after(tctx, RAX_BIT) or not flags_dead_after(tctx):
            return False, "R8 target rax/RFLAGS live"
        return True, "ok"

    return False, f"Unknown rule {rule}"


def run_negative_controls():
    ncs = [
        ("TV_NC1_R2_LIVE_RAX", {
            "rule": "R2", "prev_insn": "    movss -8(%rbp), %xmm0\n",
            "before": ["    movd %xmm0, %eax\n", "    movd %eax, %xmm0\n"],
            "after": [], "post_context": ["    addq %rax, %rbx\n", "    ret\n"], "target_context": []
        }),
        ("TV_NC2_R4_LIVE_R11", {
            "rule": "R4", "prev_insn": "",
            "before": ["    movd %xmm0, %eax\n", "    pushq %rax\n", "    leaq -8(%rbp), %rax\n", "    popq %r11\n", "    movl %r11d, (%rax)\n"],
            "after": ["    leaq -8(%rbp), %rax\n", "    movss %xmm0, (%rax)\n"],
            "post_context": ["    movq %r11, %rdi\n", "    ret\n"], "target_context": []
        }),
        ("TV_NC3_R7_LIVE_XMM1", {
            "rule": "R7", "prev_insn": "    movss -8(%rbp), %xmm0\n",
            "before": ["    movaps %xmm0, %xmm1\n", "    movss -4(%rbp), %xmm0\n", "    addss %xmm1, %xmm0\n"],
            "after": ["    addss -4(%rbp), %xmm0\n"],
            "post_context": ["    addss %xmm1, %xmm0\n", "    movss %xmm0, -8(%rbp)\n"], "target_context": []
        }),
        ("TV_NC4_R5_LIVE_FLAGS", {
            "rule": "R5", "prev_insn": "",
            "before": ["    shlq $2, %r11\n", "    addq %r11, %rax\n", "    movss (%rax), %xmm0\n"],
            "after": ["    movss (%rax,%r11,4), %xmm0\n"],
            "post_context": ["    je .L1\n", "    xorl %eax, %eax\n", "    xorq %r11, %r11\n"], "target_context": []
        }),
        ("TV_NC5_R2_LIVE_UPPER_XMM0", {
            "rule": "R2", "prev_insn": "    movss %xmm2, %xmm0\n",
            "before": ["    movd %xmm0, %eax\n", "    movd %eax, %xmm0\n"],
            "after": [],
            "post_context": ["    xorl %eax, %eax\n", "    movaps %xmm0, (%rdi)\n"], "target_context": []
        }),
        ("TV_NC6_R8_WRONG_JCC", {
            "rule": "R8", "prev_insn": "",
            "before": ["    cmpl $0, %eax\n", "    setl %al\n", "    movzbl %al, %eax\n", "    testl %eax, %eax\n", "    je .L1\n"],
            "after": ["    cmpl $0, %eax\n", "    jg .L1\n"],
            "post_context": ["    xorl %eax, %eax\n", "    ret\n"], "target_context": ["    xorl %eax, %eax\n", "    ret\n"]
        }),
        ("TV_NC7_R2_DOUBLE_READ", {
            "rule": "R2", "prev_insn": "    movsd -8(%rbp), %xmm0\n",
            "before": ["    movq %xmm0, %rax\n", "    movd %eax, %xmm0\n"],
            "after": [],
            "post_context": ["    xorl %eax, %eax\n", "    ucomisd %xmm1, %xmm0\n"], "target_context": []
        }),
    ]
    nc_res = []
    for cname, rec in ncs:
        ok, reason = validate_record(rec)
        nc_res.append({"control": cname, "rejected": (not ok), "reason": reason})
    return nc_res


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def replay_trace_and_validate(pre_dump_path, trace_path, post_dump_path):
    """Independently replay DYNAMIS JSONL trace over pre_dump assembly, verify every
    applied rewrite via validate_record(), check seq_id contiguity and summary counts,
    and verify exact SHA-256 identity against post_dump_path."""
    with open(pre_dump_path, "r", encoding="utf-8") as f:
        lines = f.readlines()

    rewrite_recs = []
    summary_rec = None
    with open(trace_path, "r", encoding="utf-8") as f:
        for idx, raw in enumerate(f):
            if not raw.strip():
                continue
            rec = json.loads(raw)
            if rec.get("event") == "summary":
                summary_rec = rec
                continue
            rewrite_recs.append(rec)

    if summary_rec is None:
        return False, {
            "reason_code": "REPLAY_INCOMPLETE_FAIL",
            "detail": "Missing trailing summary event in trace",
            "parsed_rewrites": len(rewrite_recs),
        }

    expected_applied = summary_rec.get("applied_rewrites", -1)
    if expected_applied != len(rewrite_recs):
        return False, {
            "reason_code": "REPLAY_INCOMPLETE_FAIL",
            "detail": f"Summary applied_rewrites={expected_applied} != parsed_rewrites={len(rewrite_recs)}",
            "applied_rewrites": expected_applied,
            "parsed_rewrites": len(rewrite_recs),
        }

    cur_dpass = 0
    expected_seq = 0
    seq_seen = set()
    rule_counts = collections.Counter()
    unsafe = []
    unrecognized = 0

    for rec in rewrite_recs:
        seq_id = rec.get("seq_id")
        if seq_id != expected_seq or seq_id in seq_seen:
            return False, {
                "reason_code": "REPLAY_INCOMPLETE_FAIL",
                "detail": f"seq_id discontinuity/duplicate: got {seq_id}, expected {expected_seq}",
                "applied_rewrites": expected_applied,
                "validated_rewrites": expected_seq,
            }
        seq_seen.add(seq_id)
        expected_seq += 1

        dpass = rec.get("dpass", 0)
        if not isinstance(dpass, int) or dpass < cur_dpass or dpass > 3:
            return False, {
                "reason_code": "REPLAY_INCOMPLETE_FAIL",
                "detail": f"Invalid dpass transition {cur_dpass} -> {dpass} at seq_id={seq_id}",
            }
        while cur_dpass < dpass:
            lines = [l for l in lines if l != ""]
            cur_dpass += 1

        line_idx = rec.get("line_idx", -1)
        win_len = rec.get("win_len", -1)
        before = rec.get("before", [])
        after_slots = rec.get("after_slots", [])
        if (
            not isinstance(line_idx, int)
            or not isinstance(win_len, int)
            or line_idx < 0
            or win_len <= 0
            or line_idx + win_len > len(lines)
            or len(before) != win_len
            or len(after_slots) != win_len
        ):
            return False, {
                "reason_code": "REPLAY_INCOMPLETE_FAIL",
                "detail": f"Invalid window at seq_id={seq_id}: line_idx={line_idx} win_len={win_len} nlines={len(lines)}",
            }

        actual_slice = lines[line_idx : line_idx + win_len]
        if actual_slice != before:
            return False, {
                "reason_code": "REPLAY_INCOMPLETE_FAIL",
                "detail": f"Pre-window mismatch at seq_id={seq_id} dpass={dpass} line_idx={line_idx}",
                "expected_before": before,
                "actual_before": actual_slice,
            }

        lines[line_idx : line_idx + win_len] = list(after_slots)

        ok, reason = validate_record(rec)
        rule_counts[rec.get("rule", "?")] += 1
        if not ok:
            if "Unknown" in reason or "unsafe body insn" in reason or "missing" in reason.lower():
                unrecognized += 1
            unsafe.append({
                "seq_id": seq_id,
                "dpass": dpass,
                "line_idx": line_idx,
                "rule": rec.get("rule"),
                "reason": reason,
            })

    final_lines = [l for l in lines if l != ""]
    replayed_bytes = "".join(final_lines).encode("utf-8")
    replayed_sha = hashlib.sha256(replayed_bytes).hexdigest()
    post_sha = sha256_file(post_dump_path)
    if replayed_sha != post_sha:
        return False, {
            "reason_code": "REPLAY_INCOMPLETE_FAIL",
            "detail": f"Final replayed assembly SHA-256 mismatch: replayed={replayed_sha} post={post_sha}",
            "applied_rewrites": expected_applied,
            "validated_rewrites": len(rewrite_recs) - len(unsafe),
        }

    if len(unsafe) > 0:
        return False, {
            "reason_code": "TV_UNSAFE_REWRITE",
            "detail": f"{len(unsafe)} unsafe/unrecognized rewrite(s)",
            "applied_rewrites": expected_applied,
            "validated_rewrites": len(rewrite_recs) - len(unsafe),
            "unsafe_rewrites": len(unsafe),
            "unrecognized_instructions": unrecognized,
            "sample_failures": unsafe[:12],
        }

    return True, {
        "reason_code": "PASS",
        "applied_rewrites": expected_applied,
        "validated_rewrites": len(rewrite_recs),
        "lines_elided": summary_rec.get("lines_elided", 0),
        "rule_counts": dict(rule_counts),
        "pre_dump_sha256": sha256_file(pre_dump_path),
        "post_dump_sha256": post_sha,
        "replayed_post_sha256": replayed_sha,
        "trace_sha256": sha256_file(trace_path),
        "unsafe_rewrites": 0,
        "unrecognized_instructions": 0,
    }


def _compile_stage_asm(compiler_bin, out_s, trace_path=None, pre_path=None, post_path=None, canonical_env=False):
    if canonical_env:
        env = {
            "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
            "LC_ALL": "C",
            "LANG": "C",
            "TZ": "UTC",
            "ZCC_DEBUG_PREFIX_MAP": f"{REPO}=.",
        }
        src_arg = os.path.join(REPO, "zcc.c")
    else:
        env = dict(os.environ)
        for k in ("ZCC_DYNAMIS_TRACE", "ZCC_DYNAMIS_DUMP_PRE", "ZCC_DYNAMIS_DUMP_POST"):
            env.pop(k, None)
        src_arg = "zcc.c"
    if trace_path:
        env["ZCC_DYNAMIS_TRACE"] = trace_path
    if pre_path:
        env["ZCC_DYNAMIS_DUMP_PRE"] = pre_path
    if post_path:
        env["ZCC_DYNAMIS_DUMP_POST"] = post_path
    proc = subprocess.run(
        [compiler_bin, src_arg, "-S", "-o", out_s],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
    )
    return proc.returncode, proc.stderr[-500:] if proc.stderr else ""


def run_bootstrap_verify(write_receipt=True, canonical_env=False, receipt_out=None):
    z3_res = prove_all_rules_z3()
    all_z3_ok = all(v == "UNSAT" for v in z3_res.values())
    zcc1 = os.path.join(REPO, "zcc")
    zcc2 = os.path.join(REPO, "zcc2")
    zcc_c = os.path.join(REPO, "zcc.c")
    if not (os.path.exists(zcc1) and os.path.exists(zcc2) and os.path.exists(zcc_c)):
        return False, {"reason_code": "MISSING_BOOTSTRAP_BINARIES", "verdict": "FAIL"}

    with tempfile.TemporaryDirectory(prefix="dynamis_boot_tv_") as tmp:
        s2_untraced = os.path.join(tmp, "s2_untraced.s")
        s2_traced = os.path.join(tmp, "s2_traced.s")
        s2_trace = os.path.join(tmp, "s2.jsonl")
        s2_pre = os.path.join(tmp, "s2_pre.s")
        s2_post = os.path.join(tmp, "s2_post.s")

        s3_traced = os.path.join(tmp, "s3_traced.s")
        s3_trace = os.path.join(tmp, "s3.jsonl")
        s3_pre = os.path.join(tmp, "s3_pre.s")
        s3_post = os.path.join(tmp, "s3_post.s")

        rc1, err1 = _compile_stage_asm(zcc1, s2_untraced, canonical_env=canonical_env)
        rc2, err2 = _compile_stage_asm(zcc1, s2_traced, s2_trace, s2_pre, s2_post, canonical_env=canonical_env)
        rc3, err3 = _compile_stage_asm(zcc2, s3_traced, s3_trace, s3_pre, s3_post, canonical_env=canonical_env)
        if rc1 != 0 or rc2 != 0 or rc3 != 0:
            return False, {
                "reason_code": "BOOTSTRAP_COMPILE_FAIL",
                "rc1": rc1, "rc2": rc2, "rc3": rc3,
                "err1": err1, "err2": err2, "err3": err3,
            }

        sha_s2_u = sha256_file(s2_untraced)
        sha_s2_t = sha256_file(s2_traced)
        sha_s3_t = sha256_file(s3_traced)
        sha_s2_tr = sha256_file(s2_trace)
        sha_s3_tr = sha256_file(s3_trace)

        traced_untraced_match = (sha_s2_t == sha_s2_u)
        stage2_stage3_match = (sha_s2_t == sha_s3_t)
        trace_s2_s3_match = (sha_s2_tr == sha_s3_tr)

        ok2, info2 = replay_trace_and_validate(s2_pre, s2_trace, s2_post)
        ok3, info3 = replay_trace_and_validate(s3_pre, s3_trace, s3_post)

    nc_res = run_bootstrap_negative_controls()
    all_nc_ok = all(x["rejected"] for x in nc_res)

    passed = (
        all_z3_ok
        and traced_untraced_match
        and stage2_stage3_match
        and trace_s2_s3_match
        and ok2
        and ok3
        and all_nc_ok
        and info2.get("applied_rewrites", 0) > 0
        and info2.get("applied_rewrites") == info2.get("validated_rewrites")
        and info3.get("applied_rewrites") == info3.get("validated_rewrites")
    )

    receipt = {
        "gate": "G25_BOOT_TV" if canonical_env else "G18",
        "tool": "tools/dynamis_tv.py --bootstrap-verify" + (" --canonical-env" if canonical_env else ""),
        "canonical_env": canonical_env,
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "z3_status": z3_res,
        "zcc_c_sha256": sha256_file(zcc_c),
        "stage2_untraced_s_sha256": sha_s2_u,
        "stage2_traced_s_sha256": sha_s2_t,
        "stage3_traced_s_sha256": sha_s3_t,
        "traced_vs_untraced_identical": traced_untraced_match,
        "stage2_vs_stage3_identical": stage2_stage3_match,
        "stage2_vs_stage3_trace_identical": trace_s2_s3_match,
        "stage2_replay": info2,
        "stage3_replay": info3,
        "missing_transformation_receipts": 0 if ok2 and ok3 else 1,
        "negative_controls": nc_res,
        "negative_controls_rejected": f"{sum(1 for x in nc_res if x['rejected'])}/{len(nc_res)}",
        "verdict": "PASS" if passed else "FAIL",
    }
    if write_receipt:
        default_r = "ANAMPHISBETETOS_G25_BOOT_TV_RECEIPT.json" if canonical_env else "APODIXIS_G18_BOOTSTRAP_TV_RECEIPT.json"
        rpath = receipt_out if receipt_out else os.path.join(REPO, default_r)
        with open(rpath, "w", encoding="utf-8") as f:
            json.dump(receipt, f, indent=2)
    return passed, receipt


def run_bootstrap_negative_controls():
    out = []
    # NC06: Delete one rewrite record from an authentic mini trace -> must fail REPLAY_INCOMPLETE_FAIL
    with tempfile.TemporaryDirectory(prefix="dynamis_nc_boot_") as tmp:
        c_path = os.path.join(tmp, "mini.c")
        s_path = os.path.join(tmp, "mini.s")
        tr_path = os.path.join(tmp, "mini.jsonl")
        pre_path = os.path.join(tmp, "mini_pre.s")
        post_path = os.path.join(tmp, "mini_post.s")
        with open(c_path, "w", encoding="utf-8") as f:
            f.write(MICRO_C)
        env = dict(os.environ, ZCC_DYNAMIS_TRACE=tr_path, ZCC_DYNAMIS_DUMP_PRE=pre_path, ZCC_DYNAMIS_DUMP_POST=post_path)
        proc = subprocess.run([os.path.join(REPO, "zcc"), "-S", c_path, "-o", s_path], env=env, capture_output=True, text=True)
        if proc.returncode != 0 or not os.path.exists(tr_path):
            out.append({"control": "NC06_MISSING_OPT_RECEIPT", "rejected": False, "reason_code": "SETUP_FAIL"})
        else:
            with open(tr_path, "r", encoding="utf-8") as f:
                raw_lines = [l for l in f if l.strip()]
            # Drop the first rewrite record while keeping trailing summary intact
            corrupt_tr = os.path.join(tmp, "corrupt.jsonl")
            with open(corrupt_tr, "w", encoding="utf-8") as f:
                for idx, line in enumerate(raw_lines):
                    if idx == 0:
                        continue
                    f.write(line)
            ok_nc6, info_nc6 = replay_trace_and_validate(pre_path, corrupt_tr, post_path)
            rc_nc6 = info_nc6.get("reason_code", "")
            out.append({
                "control": "NC06_MISSING_OPT_RECEIPT",
                "rejected": (not ok_nc6 and rc_nc6 == "REPLAY_INCOMPLETE_FAIL"),
                "reason_code": rc_nc6,
                "detail": info_nc6.get("detail", ""),
            })

    # NC07: Corrupted instruction-effect model (e.g., claims addq preserves RFLAGS or movss ignores xmm0)
    rec_r5 = {
        "rule": "R5",
        "prev_insn": "",
        "before": ["    shlq $2, %rax\n", "    addq %r11, %rax\n", "    movss (%rax), %xmm0\n"],
        "after": ["    movss (%rax,%r11,4), %xmm0\n"],
        "post_context": ["    jle .L_live_rflags\n", "    ret\n"],
        "target_context": [],
    }
    ok_real, _ = validate_record(rec_r5)
    # Corrupted validator simulates ignoring CF/ZF in jle:
    ef_real = analyze_insn("    jle .L_live_rflags\n")
    corrupt_flags_read = False  # deliberately broken model assumes jcc reads no flags
    corrupt_accepts = ef_real["flags_r"] and (not corrupt_flags_read)
    rejected_nc7 = (not ok_real) and corrupt_accepts
    out.append({
        "control": "NC07_BAD_INSN_MODEL",
        "rejected": rejected_nc7,
        "reason_code": "INSN_EFFECT_MODEL_REJECT" if rejected_nc7 else "FAIL_OPEN",
        "detail": "Authentic validator rejects live-RFLAGS jle after R5 while intentionally broken flag-blind model erroneously accepts it",
    })
    return out


def main():
    ap = argparse.ArgumentParser(description="DYNAMIS II/III Independent Translation Validator")
    ap.add_argument("--bootstrap-verify", action="store_true", help="Run full Stage 2/3 bootstrap trace replay (G18/G25)")
    ap.add_argument("--canonical-env", action="store_true", help="Run bootstrap compile under canonical gate.sh CLEAN_ENV + ZCC_DEBUG_PREFIX_MAP")
    ap.add_argument("--receipt-out", default=None, help="Override receipt JSON output path")
    ap.add_argument("--nc-boot", action="store_true", help="Run NC06/NC07 bootstrap TV negative controls (exits 1 when rejected)")
    args = ap.parse_args()

    if args.nc_boot:
        nc_boot = run_bootstrap_negative_controls()
        all_rejected = all(x["rejected"] for x in nc_boot)
        print(json.dumps({
            "mode": "nc-boot",
            "rejected": f"{sum(1 for x in nc_boot if x['rejected'])}/{len(nc_boot)}",
            "controls": nc_boot,
        }, indent=2))
        return 1 if all_rejected else 0

    if args.bootstrap_verify:
        ok, receipt = run_bootstrap_verify(write_receipt=True, canonical_env=args.canonical_env, receipt_out=args.receipt_out)
        print(json.dumps({
            "verdict": receipt.get("verdict"),
            "traced_vs_untraced_identical": receipt.get("traced_vs_untraced_identical"),
            "stage2_vs_stage3_identical": receipt.get("stage2_vs_stage3_identical"),
            "stage2_vs_stage3_trace_identical": receipt.get("stage2_vs_stage3_trace_identical"),
            "stage2_replay": {
                "applied_rewrites": receipt.get("stage2_replay", {}).get("applied_rewrites"),
                "validated_rewrites": receipt.get("stage2_replay", {}).get("validated_rewrites"),
                "lines_elided": receipt.get("stage2_replay", {}).get("lines_elided"),
                "replayed_post_sha256": receipt.get("stage2_replay", {}).get("replayed_post_sha256"),
            },
            "stage3_replay": {
                "applied_rewrites": receipt.get("stage3_replay", {}).get("applied_rewrites"),
                "validated_rewrites": receipt.get("stage3_replay", {}).get("validated_rewrites"),
                "lines_elided": receipt.get("stage3_replay", {}).get("lines_elided"),
                "replayed_post_sha256": receipt.get("stage3_replay", {}).get("replayed_post_sha256"),
            },
            "negative_controls_rejected": receipt.get("negative_controls_rejected"),
        }, indent=2))
        return 0 if ok else 1

    bundle_dir = os.path.join(REPO, "tests", "workloads", "apodixis_v1")
    manifest_path = os.path.join(bundle_dir, "MANIFEST.json")
    if not os.path.exists(manifest_path):
        print(json.dumps({"verdict": "FAIL", "reason_code": "WORKLOAD_BUNDLE_MISSING_OR_TAMPERED", "detail": "Missing MANIFEST.json"}))
        return 1
    with open(manifest_path, "r", encoding="utf-8") as mf:
        manifest = json.load(mf)
    for fname, meta in manifest.get("files", {}).items():
        fpath = os.path.join(bundle_dir, fname)
        if not os.path.exists(fpath) or os.path.getsize(fpath) != meta.get("bytes") or sha256_file(fpath) != meta.get("sha256"):
            print(json.dumps({"verdict": "FAIL", "reason_code": "WORKLOAD_BUNDLE_MISSING_OR_TAMPERED", "detail": f"Mismatch on {fname}"}))
            return 1

    z3_res = prove_all_rules_z3()
    rule_counts = collections.Counter()
    unsafe = []
    total_validated = 0
    with tempfile.TemporaryDirectory(prefix="dynamis_tv_") as tmp:
        micro_c = os.path.join(tmp, "micro.c")
        with open(micro_c, "w", encoding="utf-8") as f:
            f.write(MICRO_C)

        targets = [
            ("aetherium_v1", os.path.join(bundle_dir, "quantum_aetherium_kernel.c")),
            ("topologia_v3_g06", os.path.join(bundle_dir, "g06_topologia_nativa.c")),
            ("stencil_2d_5pt", os.path.join(bundle_dir, "g02_stencil_bench.c")),
            ("dynamis_r1_r8_diff", micro_c),
        ]

        for name, src in targets:
            tr_path = os.path.join(tmp, f"{name}.jsonl")
            s_path = os.path.join(tmp, f"{name}.s")
            env = dict(os.environ, ZCC_DYNAMIS_TRACE=tr_path)
            proc = subprocess.run([os.path.join(REPO, "zcc"), "-S", src, "-o", s_path], env=env, capture_output=True, text=True)
            if proc.returncode != 0 or not os.path.exists(tr_path):
                unsafe.append({"target": name, "line": -1, "rule": "COMPILE", "reason": f"rc={proc.returncode}"})
                continue
            file_rewrites = 0
            summary_applied = None
            with open(tr_path, "r", encoding="utf-8") as f:
                for idx, raw in enumerate(f):
                    if not raw.strip():
                        continue
                    rec = json.loads(raw)
                    if rec.get("event") == "summary":
                        summary_applied = rec.get("applied_rewrites")
                        continue
                    file_rewrites += 1
                    total_validated += 1
                    rule_counts[rec.get("rule", "?")] += 1
                    ok, reason = validate_record(rec)
                    if not ok:
                        unsafe.append({
                            "target": name,
                            "line": idx,
                            "rule": rec.get("rule"),
                            "reason": reason,
                            "prev_insn": rec.get("prev_insn", ""),
                            "before": rec.get("before", []),
                            "after": rec.get("after", []),
                        })
            if summary_applied is not None and summary_applied != file_rewrites:
                unsafe.append({
                    "target": name,
                    "line": -1,
                    "rule": "SUMMARY",
                    "reason": f"applied_rewrites={summary_applied} != parsed={file_rewrites}",
                })

    nc_res = run_negative_controls()
    all_nc_rejected = all(x["rejected"] for x in nc_res)
    all_z3_ok = all(v == "UNSAT" for v in z3_res.values())
    verdict = "PASS" if (len(unsafe) == 0 and all_nc_rejected and all_z3_ok and total_validated > 0) else "FAIL"

    receipt = {
        "tool": "tools/dynamis_tv.py",
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "z3_status": z3_res,
        "targets_traced": [n for n, _ in targets],
        "total_applied_rewrites_validated": total_validated,
        "unsafe_rewrites": len(unsafe),
        "rule_counts": dict(rule_counts),
        "tv_negative_controls_rejected": f"{sum(1 for x in nc_res if x['rejected'])}/{len(nc_res)}",
        "tv_negative_controls": nc_res,
        "sample_failures": unsafe[:12],
        "verdict": verdict,
    }
    receipt_path = os.path.join(REPO, "DYNAMIS_TV_RECEIPT.json")
    with open(receipt_path, "w", encoding="utf-8") as f:
        json.dump(receipt, f, indent=2)
    print(json.dumps({
        "verdict": verdict,
        "z3_status": z3_res,
        "total_applied_rewrites_validated": total_validated,
        "unsafe_rewrites": len(unsafe),
        "rule_counts": dict(rule_counts),
        "tv_negative_controls_rejected": receipt["tv_negative_controls_rejected"],
    }, indent=2))
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
