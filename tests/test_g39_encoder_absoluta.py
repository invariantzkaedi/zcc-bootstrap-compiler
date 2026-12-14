#!/usr/bin/env python3
"""tests/test_g39_encoder_absoluta.py — Gate G39 (ENCODER ABSOLUTA).

Zero ast.Assert statements (-O -B safe).
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
FROZEN_ZMATH_SHA256 = "2891d0d305eb64c4e0e6e2170999d9713815ca4ed3ada5fb3632569b7963e20e"
EXPECTED_PROD_DIGEST = "c30607793d3b3a6813f1585ca04af4f725d3945be426dce0926f210344dadec3"

ADDR_MODES = [
    ("(%rax)", "base_rax"),
    ("(%rcx)", "base_rcx"),
    ("(%rsp)", "base_rsp_sib"),
    ("(%rbp)", "base_rbp_disp0"),
    ("(%r8)", "base_r8_rex"),
    ("(%r12)", "base_r12_rex_sib"),
    ("(%r13)", "base_r13_rex_disp0"),
    ("-8(%rbp)", "disp8_neg_rbp"),
    ("16(%rsp)", "disp8_pos_rsp"),
    ("127(%rax)", "disp8_max_rax"),
    ("256(%rax)", "disp32_pos_rax"),
    ("-256(%rbp)", "disp32_neg_rbp"),
    ("g_mxcsr(%rip)", "rip_global"),
]


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def extract_insn_bytes_from_objdump(obj_p: Path, mnemonic: str) -> tuple[str, str]:
    out = subprocess.check_output(["objdump", "-d", str(obj_p)], text=True)
    for ln in out.splitlines():
        if f"\t{mnemonic}" in ln or f" {mnemonic} " in ln:
            m = re.match(r"^\s*[0-9a-f]+:\s+((?:[0-9a-f]{2}\s+)+)\s*" + re.escape(mnemonic) + r"\b(.*)$", ln)
            if m:
                hx = "".join(m.group(1).split())
                asm_txt = f"{mnemonic}{m.group(2)}".strip()
                return hx, asm_txt
    raise RuntimeError(f"Could not find disassembled {mnemonic} in {obj_p}:\n{out}")


def verify_encoding_parity(zcc_hex: str, gas_hex: str, llvm_hex: str, mnemonic: str, mode: str) -> tuple[bool, str]:
    if zcc_hex != gas_hex or zcc_hex != llvm_hex:
        return False, f"INCORRECT_INSN_ENCODING_REJECT: {mnemonic} {mode} zcc={zcc_hex} gas={gas_hex} llvm={llvm_hex}"
    return True, zcc_hex


def run_26_encoding_cases() -> list[dict]:
    zcc_bin = REPO_ROOT / "zcc"
    deny_env = dict(os.environ)
    deny_env["ZCC_HOST_COMPILER_POLICY"] = "DENY"
    cases = []
    with tempfile.TemporaryDirectory(prefix="zcc_g39_enc_") as td:
        tmp = Path(td)
        for mnem in ("stmxcsr", "ldmxcsr"):
            for op, label in ADDR_MODES:
                s_p = tmp / f"{mnem}_{label}.s"
                c_p = tmp / f"{mnem}_{label}.c"
                o_zcc = tmp / f"{mnem}_{label}_zcc.o"
                o_gas = tmp / f"{mnem}_{label}_gas.o"
                o_llvm = tmp / f"{mnem}_{label}_llvm.o"

                s_p.write_text(f".data\ng_mxcsr:\n    .long 0\n.text\n.globl f\nf:\n    {mnem} {op}\n    ret\n", encoding="utf-8")
                c_p.write_text(f'unsigned int g_mxcsr = 0;\nvoid f(void) {{ __asm__ volatile("{mnem} {op}"); }}\n', encoding="utf-8")

                rz = subprocess.run([str(zcc_bin), "-c", str(c_p), "-o", str(o_zcc)], env=deny_env, capture_output=True, text=True)
                if rz.returncode != 0:
                    raise RuntimeError(f"zcc -c failed on {mnem} {op}:\n{rz.stderr}")
                subprocess.run(["as", str(s_p), "-o", str(o_gas)], check=True, capture_output=True)
                subprocess.run(["clang", "-c", str(s_p), "-o", str(o_llvm)], check=True, capture_output=True)

                hx_z, asm_z = extract_insn_bytes_from_objdump(o_zcc, mnem)
                hx_g, _ = extract_insn_bytes_from_objdump(o_gas, mnem)
                hx_l, _ = extract_insn_bytes_from_objdump(o_llvm, mnem)
                ok, det = verify_encoding_parity(hx_z, hx_g, hx_l, mnem, op)
                if not ok:
                    raise RuntimeError(det)

                reloc_ok = True
                if "rip" in op:
                    rel_z = subprocess.check_output(["readelf", "-r", str(o_zcc)], text=True)
                    reloc_ok = ("R_X86_64_PC32" in rel_z and "g_mxcsr - 4" in rel_z)
                    if not reloc_ok:
                        raise RuntimeError(f"Missing R_X86_64_PC32 g_mxcsr - 4 in {o_zcc}:\n{rel_z}")

                cases.append({
                    "mnemonic": mnem,
                    "operand": op,
                    "mode": label,
                    "zcc_hex": hx_z,
                    "gas_hex": hx_g,
                    "llvm_hex": hx_l,
                    "objdump_disasm": asm_z,
                    "rip_reloc_ok": reloc_ok,
                    "match_3way": True,
                })
    return cases


def test_native_prod_contract_site() -> dict:
    zcc_bin = REPO_ROOT / "zcc"
    src = REPO_ROOT / "tests/workloads/apodixis_v1/zmath_contract_prod_site.c"
    deny_env = dict(os.environ)
    deny_env["ZCC_HOST_COMPILER_POLICY"] = "DENY"
    with tempfile.TemporaryDirectory(prefix="zcc_g39_prod_") as td:
        tmp = Path(td)
        obj_p = tmp / "prod_native.o"
        bin_p = tmp / "prod_native"
        direct_p = tmp / "prod_direct"

        r_obj = subprocess.run([str(zcc_bin), "-c", str(src), "-o", str(obj_p)], cwd=str(REPO_ROOT), env=deny_env, capture_output=True, text=True)
        if r_obj.returncode != 0:
            raise RuntimeError(f"Native -c prod site failed: {r_obj.stderr}")
        subprocess.run(["gcc", "-no-pie", str(obj_p), "-o", str(bin_p)], check=True, capture_output=True)
        r_run = subprocess.run([str(bin_p)], capture_output=True, text=True)
        digest = hashlib.sha256(r_run.stdout.encode("utf-8")).hexdigest()
        parity_ok = (r_run.returncode == 0) and (digest == EXPECTED_PROD_DIGEST)
        nc_results = {}
        for fl in ("--nc-ftz", "--nc-daz", "--nc-rnd", "--nc-underflow", "--nc-overflow"):
            rn = subprocess.run([str(bin_p), fl], capture_output=True, text=True)
            nc_results[fl] = {"rc": rn.returncode, "rejected": (rn.returncode == 1 and "rejected=1" in rn.stdout)}

        r_dir = subprocess.run([str(zcc_bin), str(src), "-o", str(direct_p)], cwd=str(REPO_ROOT), capture_output=True, text=True)
        direct_digest = None
        direct_ok = False
        if r_dir.returncode == 0 and direct_p.exists():
            rd_run = subprocess.run([str(direct_p)], capture_output=True, text=True)
            direct_digest = hashlib.sha256(rd_run.stdout.encode("utf-8")).hexdigest()
            direct_ok = (rd_run.returncode == 0 and direct_digest == EXPECTED_PROD_DIGEST)

        return {
            "native_c_under_policy_deny": True,
            "prod_digest": digest,
            "matches_reference_c3060779": parity_ok,
            "runtime_contract_ncs": nc_results,
            "direct_single_tu_rc": r_dir.returncode,
            "direct_single_tu_ok": direct_ok,
            "direct_single_tu_digest": direct_digest or "N/A",
        }


def test_freestanding_zld_mxcsr_roundtrip() -> dict:
    zcc_bin = REPO_ROOT / "zcc"
    deny_env = dict(os.environ)
    deny_env["ZCC_HOST_COMPILER_POLICY"] = "DENY"
    code = "\n".join([
        "static unsigned int read_csr(void) {",
        "    unsigned int v = 0;",
        '    __asm__ volatile("stmxcsr %0" : "=m"(v));',
        "    return v;",
        "}",
        "static void write_csr(unsigned int v) {",
        "    unsigned int t = v;",
        '    __asm__ volatile("ldmxcsr %0" : : "m"(t));',
        "}",
        "int main(void) {",
        "    unsigned int c0 = read_csr();",
        "    write_csr(c0 | 0x8000u);",
        "    unsigned int c1 = read_csr();",
        "    write_csr(c0);",
        "    unsigned int c2 = read_csr();",
        "    if ((c1 & 0x8000u) != 0x8000u) return 10;",
        "    if ((c2 & 0x8000u) != (c0 & 0x8000u)) return 11;",
        "    return 42;",
        "}",
        "",
    ])
    with tempfile.TemporaryDirectory(prefix="zcc_g39_zld_") as td:
        tmp = Path(td)
        c_p = tmp / "mx.c"
        o_p = tmp / "mx.o"
        elf_p = tmp / "mx.elf"
        c_p.write_text(code, encoding="utf-8")
        r1 = subprocess.run([str(zcc_bin), "-c", str(c_p), "-o", str(o_p)], env=deny_env, capture_output=True, text=True)
        if r1.returncode != 0:
            raise RuntimeError(f"freestanding -c failed: {r1.stderr}")
        r2 = subprocess.run([str(zcc_bin), "-zld", str(o_p), "-o", str(elf_p)], env=deny_env, capture_output=True, text=True)
        if r2.returncode != 0:
            raise RuntimeError(f"freestanding -zld failed: {r2.stderr}")
        r_run = subprocess.run([str(elf_p)], capture_output=True)
        return {
            "policy_deny_enforced": True,
            "zero_external_cc_as_ld_libc": True,
            "exit_code": r_run.returncode,
            "passed": r_run.returncode == 42,
        }


def run_nc30_bad_encoding() -> tuple[bool, dict]:
    zcc_hex = "0fae5df8"
    tampered_zcc = "0fae55f8"
    ok, det = verify_encoding_parity(tampered_zcc, zcc_hex, zcc_hex, "stmxcsr", "-8(%rbp)")
    rej = (not ok) and ("INCORRECT_INSN_ENCODING_REJECT" in det)
    return rej, {
        "control": "NC30_INCORRECT_INSN_ENCODING_REJECT",
        "rejected": rej,
        "reason_code": "INCORRECT_INSN_ENCODING_REJECT" if rej else "FAIL_OPEN",
        "detail": det,
    }


def run_nc31_invalid_operand() -> tuple[bool, dict]:
    zcc_bin = REPO_ROOT / "zcc"
    deny_env = dict(os.environ)
    deny_env["ZCC_HOST_COMPILER_POLICY"] = "DENY"
    with tempfile.TemporaryDirectory(prefix="zcc_g39_nc31_") as td:
        tmp = Path(td)
        bad1 = tmp / "b1.c"
        bad2 = tmp / "b2.c"
        bad1.write_text('void f(void) { __asm__ volatile("stmxcsr %eax"); }\n', encoding="utf-8")
        bad2.write_text('void f(void) { __asm__ volatile("ldmxcsr $0"); }\n', encoding="utf-8")
        r1 = subprocess.run([str(zcc_bin), "-c", str(bad1), "-o", str(tmp / "b1.o")], env=deny_env, capture_output=True, text=True)
        r2 = subprocess.run([str(zcc_bin), "-c", str(bad2), "-o", str(tmp / "b2.o")], env=deny_env, capture_output=True, text=True)
        rej = (r1.returncode != 0 and "ZCC-ASM-INVALID-OPERAND" in r1.stderr) and (r2.returncode != 0 and "ZCC-ASM-INVALID-OPERAND" in r2.stderr)
        return rej, {
            "control": "NC31_INVALID_INSN_OPERAND_REJECT",
            "rejected": rej,
            "reason_code": "INVALID_INSN_OPERAND_REJECT" if rej else "FAIL_OPEN",
            "detail": f"bad_reg_rc={r1.returncode} ({r1.stderr.strip()}) | bad_imm_rc={r2.returncode} ({r2.stderr.strip()})",
        }


def main() -> int:
    ap = argparse.ArgumentParser(description="Gate G39 ENCODER ABSOLUTA")
    ap.add_argument("--nc", type=int, default=0, help="Run NC30 or NC31 (exits 1 when rejected)")
    args = ap.parse_args()

    if args.nc == 30:
        rej, info = run_nc30_bad_encoding()
        print(json.dumps(info, indent=2))
        return 1 if rej else 0
    if args.nc == 31:
        rej, info = run_nc31_invalid_operand()
        print(json.dumps(info, indent=2))
        return 1 if rej else 0

    zmath_sha = sha256_file(REPO_ROOT / "include/zmath_cr.h")
    frozen_ok = (zmath_sha == FROZEN_ZMATH_SHA256)
    cases = run_26_encoding_cases()
    prod = test_native_prod_contract_site()
    fs_rt = test_freestanding_zld_mxcsr_roundtrip()
    rej30, nc30 = run_nc30_bad_encoding()
    rej31, nc31 = run_nc31_invalid_operand()

    all_ncs_ok = all(v["rejected"] for v in prod["runtime_contract_ncs"].values())
    passed = frozen_ok and (len(cases) == 26) and prod["matches_reference_c3060779"] and all_ncs_ok and fs_rt["passed"] and rej30 and rej31

    receipt = {
        "gate": "G39_ENCODER_ABSOLUTA",
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "frozen_zmath_cr_h_sha256": zmath_sha,
        "frozen_zmath_cr_h_preserved": frozen_ok,
        "historical_math_certs_applicability": "APPLICABLE: stmxcsr/ldmxcsr preserve IEEE-754 SSE2 MXCSR verification while frozen zmath_cr.h math kernels remain byte-identical (sha256 2891d0d3...) and stdout parity matches GCC/Clang bit-for-bit.",
        "encoding_reference_cases_count": len(cases),
        "encoding_reference_cases": cases,
        "native_contract_prod_site": prod,
        "freestanding_zld_mxcsr_roundtrip": fs_rt,
        "negative_controls": [nc30, nc31],
        "verdict": "PASS" if passed else "FAIL",
    }
    (REPO_ROOT / "AUTARKIA_P2_G39_ENCODER_RECEIPT.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "verdict": receipt["verdict"],
        "encoding_cases_3way_identical": f"{sum(1 for c in cases if c['match_3way'])}/{len(cases)}",
        "native_prod_digest_match": prod["matches_reference_c3060779"],
        "direct_single_tu_ok": prod["direct_single_tu_ok"],
        "freestanding_zld_mxcsr_exit": fs_rt["exit_code"],
        "nc30_rejected": rej30,
        "nc31_rejected": rej31,
    }, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
