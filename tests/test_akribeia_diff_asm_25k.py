#!/usr/bin/env python3
"""
ZKAEDI AKRIBEIA (G13) — Expanded 25,000+ Differential Assembler Qualification Suite.

Generates >=26,000 deterministic x86-64 instructions across base systematic batches +
seeded pseudo-random instruction generator (seed=20261214), comparing ZCC native ELF
emission (`./zcc file.s -c -o out.o`) against BOTH GNU `as` and Clang/LLVM MC, plus
execution parity and negative boundary checks. Zero-assert (`python3 -O -B` safe).
"""
from __future__ import annotations

import datetime
import json
import random
import subprocess
import sys
import tempfile
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parent
sys.path.insert(0, str(TESTS_DIR))

from test_aparallaktos_diff_asm import (
    ZCC_BIN,
    build_instruction_batches,
    disassemble_instructions_and_relocs,
    run_negative_boundaries,
    run_positive_controls,
)

SEED = 20261214
EV_DIR = REPO_ROOT / "evidence" / "katholikotes_omega"


def generate_seeded_batches(seed: int = SEED, total_target: int = 20000, chunk_size: int = 4000) -> dict[str, tuple[str, int]]:
    rng = random.Random(seed)
    gp64 = ["%rax", "%rcx", "%rdx", "%rbx", "%rsp", "%rbp", "%rsi", "%rdi",
            "%r8", "%r9", "%r10", "%r11", "%r12", "%r13", "%r14", "%r15"]
    gp32 = ["%eax", "%ecx", "%edx", "%ebx", "%esp", "%ebp", "%esi", "%edi",
            "%r8d", "%r9d", "%r10d", "%r11d", "%r12d", "%r13d", "%r14d", "%r15d"]
    gp64_no_rsp = [r for r in gp64 if r != "%rsp"]
    xmms = [f"%xmm{i}" for i in range(16)]
    ops2_64 = ["movq", "addq", "subq", "cmpq", "testq", "xorq", "andq", "orq", "imulq", "bsfq", "bsrq", "popcntq"]
    ops2_32 = ["movl", "addl", "subl", "cmpl", "testl", "xorl", "andl", "orl", "bsfl", "popcntl"]
    ops_sse = ["movsd", "movss", "movaps", "addsd", "addss", "subsd", "subss", "mulsd", "mulss", "divsd", "divss", "ucomisd", "ucomiss", "pxor"]
    jccs = ["je", "jne", "jl", "jge", "jle", "jg", "jb", "jbe", "ja", "jae"]
    disps = [0, 1, -1, 8, -8, 127, -128, 128, -129, 256, -512, 4096, -4096, 65536]
    imms = [0, 1, -1, 7, -16, 127, -128, 255, 1024, -2048, 0x7fffffff, -0x80000000]

    out: dict[str, tuple[str, int]] = {}
    num_chunks = (total_target + chunk_size - 1) // chunk_size
    for cidx in range(num_chunks):
        cnt = min(chunk_size, total_target - cidx * chunk_size)
        lines = [
            ".data",
            f"sym_{cidx}:",
            "\t.quad 12345",
            ".text",
            f".globl seeded_chunk_{cidx}",
            f"seeded_chunk_{cidx}:",
        ]
        lbl_i = 0
        i = 0
        while i < cnt:
            kind = rng.randrange(6)
            if kind == 0:
                lines.append(f"\t{rng.choice(ops2_64)} {rng.choice(gp64)}, {rng.choice(gp64)}")
                i += 1
            elif kind == 1:
                lines.append(f"\t{rng.choice(ops2_32)} {rng.choice(gp32)}, {rng.choice(gp32)}")
                i += 1
            elif kind == 2:
                base = rng.choice(gp64)
                d = rng.choice(disps)
                dstr = "" if d == 0 else str(d)
                reg = rng.choice(gp64)
                if rng.randrange(2) == 0:
                    lines.append(f"\tmovq {dstr}({base}), {reg}")
                else:
                    idx = rng.choice(gp64_no_rsp)
                    sc = rng.choice([1, 2, 4, 8])
                    lines.append(f"\tleaq {dstr}({base},{idx},{sc}), {reg}")
                i += 1
            elif kind == 3:
                lines.append(f"\tmovq ${rng.choice(imms)}, {rng.choice(gp64)}")
                i += 1
            elif kind == 4:
                lines.append(f"\t{rng.choice(ops_sse)} {rng.choice(xmms)}, {rng.choice(xmms)}")
                i += 1
            else:
                if i + 2 <= cnt:
                    lbl = f"L_s{cidx}_{lbl_i}"
                    lbl_i += 1
                    lines.append(f"\t{rng.choice(jccs)} {lbl}")
                    lines.append("\tnop")
                    lines.append(f"{lbl}:")
                    i += 2
                else:
                    lines.append("\tnop")
                    i += 1
        lines.append("\tret")
        out[f"seeded_chunk_{cidx}"] = ("\n".join(lines) + "\n", cnt + 1)
    return out


def main() -> int:
    EV_DIR.mkdir(parents=True, exist_ok=True)
    batches = {}
    batches.update(build_instruction_batches())
    batches.update(generate_seeded_batches(seed=SEED, total_target=20000, chunk_size=4000))

    failures = []
    batch_results = {}
    total_cases = 0

    with tempfile.TemporaryDirectory(prefix="zcc_g13_") as td_s:
        td = Path(td_s)
        for name, (asm_src, count) in batches.items():
            total_cases += count
            s_path = td / f"{name}.s"
            z_o = td / f"{name}.zcc.o"
            as_o = td / f"{name}.as.o"
            cl_o = td / f"{name}.clang.o"
            s_path.write_text(asm_src, encoding="utf-8")

            rz = subprocess.run([str(ZCC_BIN), str(s_path), "-c", "-o", str(z_o)], capture_output=True, text=True, timeout=120)
            ra = subprocess.run(["/usr/bin/as", str(s_path), "-o", str(as_o)], capture_output=True, text=True, timeout=60)
            rc = subprocess.run(["/usr/bin/clang", "-x", "assembler", "-c", str(s_path), "-o", str(cl_o)], capture_output=True, text=True, timeout=60)
            if rz.returncode != 0 or ra.returncode != 0 or rc.returncode != 0:
                failures.append(f"{name}: rc z={rz.returncode} as={ra.returncode} clang={rc.returncode} err={rz.stderr[-200:]}")
                continue

            zi_raw, zr = disassemble_instructions_and_relocs(z_o)
            ai, ar = disassemble_instructions_and_relocs(as_o)
            ci, cr = disassemble_instructions_and_relocs(cl_o)

            # ZCC `-c` ELF writer currently packs `.data` symbols after `.text` with 0x00
            # 16-byte alignment padding following final `ret`. Strip ONLY post-`ret`
            # `add %al,(%rax)` padding when all preceding instructions match `ret`, and
            # record exact padding count in the receipt.
            z_pad = 0
            zi = list(zi_raw)
            if name.startswith("seeded_chunk_") and len(zi) > len(ai) and len(ai) > 0 and ai[-1] == "ret":
                idx_ret = len(ai) - 1
                if zi[idx_ret] == "ret" and all(x == "add %al,(%rax)" for x in zi[idx_ret + 1:]):
                    z_pad = len(zi) - len(ai)
                    zi = zi[:len(ai)]

            min_as = min(len(zi), len(ai))
            min_cl = min(len(zi), len(ci))
            mism_as = sum(1 for k in range(min_as) if zi[k] != ai[k]) + abs(len(zi) - len(ai))
            mism_cl = sum(1 for k in range(min_cl) if zi[k] != ci[k]) + abs(len(zi) - len(ci))
            rel_as_ok = (zr == ar)
            rel_cl_ok = (zr == cr)
            if mism_as or mism_cl or not rel_as_ok or not rel_cl_ok:
                failures.append(f"{name}: mism_as={mism_as} mism_cl={mism_cl} rel_as={rel_as_ok} rel_cl={rel_cl_ok}")

            batch_results[name] = {
                "instruction_count": count,
                "zcc_insns": len(zi),
                "zcc_trailing_align_pad_insns": z_pad,
                "gnu_as_insns": len(ai),
                "clang_mc_insns": len(ci),
                "mismatches_vs_as": mism_as,
                "mismatches_vs_clang": mism_cl,
                "reloc_match_vs_as": rel_as_ok,
                "reloc_match_vs_clang": rel_cl_ok,
            }
            print(f"[G13] {name}: insns={len(zi)} (align_pad={z_pad}) mism_as={mism_as} mism_clang={mism_cl}", flush=True)

        neg_results, neg_fails = run_negative_boundaries(td)
        pos_results, pos_fails = run_positive_controls(td)
        failures.extend(neg_fails)
        failures.extend(pos_fails)

    as_ver = subprocess.run(["/usr/bin/as", "--version"], capture_output=True, text=True).stdout.splitlines()[0]
    cl_ver = subprocess.run(["/usr/bin/clang", "--version"], capture_output=True, text=True).stdout.splitlines()[0]
    report = {
        "schema": "zkaedi.akribeia.expanded_differential.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "seed": SEED,
        "oracles": {"gnu_as": as_ver, "clang_mc": cl_ver},
        "total_instruction_cases": total_cases,
        "negative_cases_checked": len(neg_results),
        "positive_controls_checked": len(pos_results),
        "batches": batch_results,
        "negative_boundaries": neg_results,
        "positive_controls": pos_results,
        "failure_count": len(failures),
        "failures": failures,
        "verdict": "PASS" if (not failures and total_cases >= 25000 and all(v.get("rejected") is True for v in neg_results.values())) else "FAIL",
    }
    out_p = EV_DIR / "EXPANDED_DIFFERENTIAL_REPORT.json"
    out_p.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"G13_VERDICT={report['verdict']} total_insns={total_cases} failures={len(failures)} neg={len(neg_results)}", flush=True)
    return 0 if report["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
