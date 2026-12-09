#!/usr/bin/env python3
"""tests/test_zmath_cr.py — Exhaustive 2^32 Qualification & Independent Verification for include/zmath_cr.h:
1. Compiles candidate (zmath_cr_cand_unit.o, -fno-builtin, no libm) and reference
   (zmath_cr_ref_oracle.o, -fno-builtin, external libm) in separate compilation units.
2. Audits nm -u and objdump -d disassembly to prove candidate/reference separation,
   genuine external libm calls, and retained comparisons in sweep_unary.
3. Executes OpenMP 2^32 verification across all 5 unary functions (21,474,836,480 evals)
   plus 50M atan2f vectors, checking count/ref_calls/bucket/sum/XOR/hash invariants.
4. Builds and runs 4 fault-injected full-2^32 negative controls (NC1 1-ULP error, NC2 skip range,
   NC3 duplicate range, NC4 substitute candidate for reference) and requires 4/4 rejections.
5. Feeds 2,000 sampled + TMD inputs through the compiled C candidate (--eval-hex) and compares
   zmath_cr.h outputs directly against 100-digit mpmath (exact binary input conversion).
6. Verifies 4-way 0-ULP parity (./zcc --target=wasm32, ./zcc -S -O, gcc -O2, clang -O2) + 0-import WASM.
Zero ast.Assert statements (-O -B safe).
"""
import datetime
import hashlib
import json
import random
import re
import struct
import subprocess
from pathlib import Path

from mpmath import mp

REPO_ROOT = Path(__file__).resolve().parent.parent
BUILD_DIR = REPO_ROOT / "build"
ZCC_BIN = str(REPO_ROOT / "zcc")
NODE_BIN = "/home/ZKAEDI/.local/bin/node"
WABT_VALIDATE = "/home/ZKAEDI/.local/wabt/usr/bin/wasm-validate"

UNARY_FUNCS = ("zm_sqrtf", "zm_expf", "zm_logf", "zm_sinf", "zm_cosf")
EXPECTED_SUM_U = (4294967296 * 4294967295) // 2
EXPECTED_SUM_U2_MOD64 = ((4294967295 * 4294967296 * (2 * 4294967296 - 1)) // 6) & 0xFFFFFFFFFFFFFFFF


def run_cmd(cmd, timeout=300, stdin_text=None):
    return subprocess.run(
        cmd,
        cwd=str(REPO_ROOT),
        input=stdin_text,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def u2f(u: int) -> float:
    return struct.unpack("<f", struct.pack("<I", u & 0xFFFFFFFF))[0]


def f2u(f: float) -> int:
    return struct.unpack("<I", struct.pack("<f", float(f)))[0]


def scan_wasm_imports_zero(wasm_path: Path) -> bool:
    raw = wasm_path.read_bytes()
    if len(raw) < 8 or raw[:4] != b"\x00asm":
        return False
    pos = 8
    while pos < len(raw):
        sid = raw[pos]
        pos += 1
        slen = 0
        sh = 0
        while True:
            b = raw[pos]
            pos += 1
            slen |= (b & 0x7F) << sh
            if (b & 0x80) == 0:
                break
            sh += 7
        if sid == 2:
            return False
        pos += slen
    return True


def audit_object_separation(cand_obj: Path, ref_obj: Path) -> dict:
    r_cand_nm = run_cmd(["nm", "-u", str(cand_obj)])
    r_ref_nm = run_cmd(["nm", "-u", str(ref_obj)])
    if r_cand_nm.returncode != 0 or r_ref_nm.returncode != 0:
        raise RuntimeError(f"nm -u failed: {r_cand_nm.stderr} {r_ref_nm.stderr}")

    cand_undef = [ln.split()[-1] for ln in r_cand_nm.stdout.splitlines() if ln.strip()]
    ref_undef = [ln.split()[-1] for ln in r_ref_nm.stdout.splitlines() if ln.strip()]
    forbidden_libm = {"sqrt", "sqrtf", "exp", "expf", "log", "logf", "sin", "sinf", "cos", "cosf", "atan2", "atan2f"}
    cand_libm_hits = sorted([s for s in cand_undef if s.split("@")[0] in forbidden_libm])
    if cand_libm_hits:
        raise RuntimeError(f"Candidate TU unexpectedly imports libm symbols: {cand_libm_hits}")

    required_ref_libm = {"sqrt", "exp", "log", "sin", "cos", "atan2"}
    ref_base_syms = {s.split("@")[0] for s in ref_undef}
    missing_ref_libm = sorted(required_ref_libm - ref_base_syms)
    if missing_ref_libm:
        raise RuntimeError(f"Reference TU missing genuine libm calls: {missing_ref_libm}")

    r_cand_dis = run_cmd(["objdump", "-d", str(cand_obj)])
    r_ref_dis = run_cmd(["objdump", "-d", str(ref_obj)])
    if r_cand_dis.returncode != 0 or r_ref_dis.returncode != 0:
        raise RuntimeError("objdump -d failed on object units")

    cand_insns = [ln for ln in r_cand_dis.stdout.splitlines() if re.match(r"^\s+[0-9a-f]+:", ln)]
    ref_insns = [ln for ln in r_ref_dis.stdout.splitlines() if re.match(r"^\s+[0-9a-f]+:", ln)]
    if not cand_insns or not ref_insns or cand_insns == ref_insns:
        raise RuntimeError("Candidate and reference object disassemblies are missing or identical!")

    # Extract representative snippet for zmath_cand_sinf and zmath_ref_sinf
    def extract_fn_head(dis_txt: str, sym: str, limit: int = 16) -> list[str]:
        lines = dis_txt.splitlines()
        out = []
        capturing = False
        for ln in lines:
            if f"<{sym}>:" in ln:
                capturing = True
                out.append(ln.strip())
                continue
            if capturing:
                if not ln.strip():
                    break
                out.append(ln.strip())
                if len(out) >= limit:
                    break
        return out

    return {
        "cand_obj_undef_symbols": cand_undef,
        "cand_libm_imports": cand_libm_hits,
        "ref_obj_undef_symbols": sorted(ref_base_syms),
        "cand_obj_insn_count": len(cand_insns),
        "ref_obj_insn_count": len(ref_insns),
        "cand_sinf_head": extract_fn_head(r_cand_dis.stdout, "zmath_cand_sinf"),
        "ref_sinf_head": extract_fn_head(r_ref_dis.stdout, "zmath_ref_sinf"),
    }


def audit_binary_calls(bin_path: Path, expected_fns: list[str]) -> tuple[bool, list[str]]:
    r_dis = run_cmd(["objdump", "-d", str(bin_path)])
    if r_dis.returncode != 0:
        return False, [f"objdump failed on {bin_path}"]
    text = r_dis.stdout
    reasons = []

    # Locate sweep_unary body (including its OpenMP outlined region if present)
    blocks = []
    cur_name = None
    cur_lines = []
    for ln in text.splitlines():
        m = re.match(r"^[0-9a-f]+\s+<([^>]+)>:\s*$", ln)
        if m:
            if cur_name and cur_name.startswith("sweep_unary"):
                blocks.append((cur_name, "\n".join(cur_lines)))
            cur_name = m.group(1)
            cur_lines = [ln]
        elif cur_name is not None:
            cur_lines.append(ln)
    if cur_name and cur_name.startswith("sweep_unary"):
        blocks.append((cur_name, "\n".join(cur_lines)))

    sweep_asm = "\n".join(b for _, b in blocks)
    if not sweep_asm:
        return False, ["sweep_unary disassembly block not found"]

    for short_fn in expected_fns:
        cand_sym = f"zmath_cand_{short_fn}"
        ref_sym = f"zmath_ref_{short_fn}"
        if f"<{cand_sym}" not in sweep_asm:
            reasons.append(f"missing_cand_call:{cand_sym}")
        if f"<{ref_sym}" not in sweep_asm:
            reasons.append(f"missing_ref_call:{ref_sym}")

    has_cmp_branch = bool(re.search(r"\b(cmp|test)\b", sweep_asm)) and bool(
        re.search(r"\b(je|jne|ja|jb|jae|jbe|jl|jg|jle|jge)\b", sweep_asm)
    )
    if not has_cmp_branch:
        reasons.append("missing_comparison_branches_in_sweep_unary")

    return (len(reasons) == 0), reasons


def validate_unary_row(row: dict, bin_path: Path | None = None, check_fn: str | None = None) -> tuple[bool, list[str]]:
    errs = []
    if row.get("executed_count") != 4294967296:
        errs.append(f"executed_count={row.get('executed_count')}!=4294967296")
    if row.get("ref_calls") != 4294967296:
        errs.append(f"ref_calls={row.get('ref_calls')}!=4294967296")
    if row.get("ulp_0") != 4294967296:
        errs.append(f"ulp_0={row.get('ulp_0')}!=4294967296")
    if row.get("ulp_1", 0) != 0 or row.get("ulp_gt1", 0) != 0 or row.get("max_ulp", 0) != 0:
        errs.append(f"nonzero_ulp:ulp_1={row.get('ulp_1')},ulp_gt1={row.get('ulp_gt1')},max_ulp={row.get('max_ulp')}")
    if row.get("sign_mis", 0) != 0:
        errs.append(f"sign_mis={row.get('sign_mis')}")
    if row.get("sum_u") != EXPECTED_SUM_U:
        errs.append(f"sum_u_mismatch:{row.get('sum_u')}!={EXPECTED_SUM_U}")
    if row.get("sum_u2_mod64") != EXPECTED_SUM_U2_MOD64:
        errs.append(f"sum_u2_mismatch:{row.get('sum_u2_mod64')}!={EXPECTED_SUM_U2_MOD64}")
    if row.get("xor_u") != 0:
        errs.append(f"xor_u_nonzero:{row.get('xor_u')}")
    if row.get("buckets_valid") != 65536 or row.get("buckets_bad") != 0 or row.get("min_bucket") != 65536 or row.get("max_bucket") != 65536:
        errs.append(
            f"bucket_coverage_fail:valid={row.get('buckets_valid')},bad={row.get('buckets_bad')},"
            f"min={row.get('min_bucket')},max={row.get('max_bucket')}"
        )
    if row.get("cand_hash") != row.get("ref_hash"):
        errs.append(f"hash_mismatch:{row.get('cand_hash')}!={row.get('ref_hash')}")
    if bin_path is not None and check_fn is not None:
        ok_dis, dis_errs = audit_binary_calls(bin_path, [check_fn])
        if not ok_dis:
            errs.extend(dis_errs)
    return (len(errs) == 0), errs


def run_negative_controls(c_exh: Path, cand_obj: Path, ref_obj: Path) -> list[dict]:
    controls = [
        ("NC1_1ULP_ERROR", "-DNC_ERR_1ULP", "nonzero_ulp"),
        ("NC2_SKIP_RANGE", "-DNC_SKIP_RANGE", "executed_count="),
        ("NC3_DUP_RANGE", "-DNC_DUP_RANGE", "bucket_coverage_fail"),
        ("NC4_SUB_CAND_FOR_REF", "-DNC_SUB_CAND_FOR_REF", "missing_ref_call:zmath_ref_sqrtf"),
    ]
    results = []
    for nc_name, flag, expected_substr in controls:
        nc_bin = BUILD_DIR / f"verify_zmath_{nc_name.lower()}.bin"
        rc = run_cmd(["gcc", "-O3", "-fopenmp", flag, str(c_exh), str(cand_obj), str(ref_obj), "-lm", "-o", str(nc_bin)])
        if rc.returncode != 0:
            raise RuntimeError(f"Negative control compile failed ({nc_name}): {rc.stderr}")
        rr = run_cmd([str(nc_bin), "--fn", "zm_sqrtf"], timeout=120)
        if rr.returncode != 0:
            raise RuntimeError(f"Negative control execution crashed ({nc_name}): {rr.stderr}")
        row = json.loads(rr.stdout.strip().splitlines()[-1])
        ok, errs = validate_unary_row(row, bin_path=nc_bin, check_fn="sqrtf")
        if ok:
            raise RuntimeError(f"NEGATIVE CONTROL BYPASSED ({nc_name})! Harness returned PASS erroneously.")
        if not any(expected_substr in e for e in errs):
            raise RuntimeError(f"Negative control {nc_name} rejected for unexpected reasons {errs} (expected '{expected_substr}')")
        results.append({
            "control": nc_name,
            "flag": flag,
            "detected": True,
            "rejection_reasons": errs,
            "executed_count": row["executed_count"],
            "ref_calls": row["ref_calls"],
            "buckets_bad": row["buckets_bad"],
            "max_ulp": row["max_ulp"],
        })
    return results


def main() -> int:
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    cand_c = REPO_ROOT / "tests" / "zmath_cr_cand_unit.c"
    ref_c = REPO_ROOT / "tests" / "zmath_cr_ref_oracle.c"
    c_exh = REPO_ROOT / "tests" / "verify_zmath_cr_2p32.c"

    cand_obj = BUILD_DIR / "zmath_cr_cand_unit.o"
    ref_obj = BUILD_DIR / "zmath_cr_ref_oracle.o"
    bin_exh = BUILD_DIR / "verify_zmath_cr_2p32.bin"

    for cmd in [
        ["gcc", "-O3", "-fno-builtin", "-c", str(cand_c), "-o", str(cand_obj)],
        ["gcc", "-O2", "-fno-builtin", "-c", str(ref_c), "-o", str(ref_obj)],
        ["gcc", "-O3", "-fopenmp", str(c_exh), str(cand_obj), str(ref_obj), "-lm", "-o", str(bin_exh)],
    ]:
        rc = run_cmd(cmd)
        if rc.returncode != 0:
            raise RuntimeError(f"Build failed ({' '.join(cmd)}): {rc.stderr}")

    sep_audit = audit_object_separation(cand_obj, ref_obj)
    dis_ok, dis_errs = audit_binary_calls(bin_exh, ["sqrtf", "expf", "logf", "sinf", "cosf"])
    if not dis_ok:
        raise RuntimeError(f"Binary call/comparison disassembly audit failed: {dis_errs}")

    rr = run_cmd([str(bin_exh)], timeout=300)
    if rr.returncode != 0:
        raise RuntimeError(f"Exhaustive run failed: {rr.stderr}")

    exh_rows = [json.loads(ln) for ln in rr.stdout.splitlines() if ln.strip().startswith("{")]
    by_fn = {r["fn"]: r for r in exh_rows}
    for fn in UNARY_FUNCS:
        ok, errs = validate_unary_row(by_fn[fn])
        if not ok:
            raise RuntimeError(f"Unary exhaustive predicate failed for {fn}: {errs} | row={by_fn[fn]}")

    r_atan = by_fn["zm_atan2f_50m"]
    if r_atan.get("vectors") != 50000000 or r_atan.get("ref_calls") != 50000000 or r_atan.get("ulp_0") != 50000000 or r_atan.get("max_ulp") != 0:
        raise RuntimeError(f"atan2_50m predicate failed: {r_atan}")

    nc_results = run_negative_controls(c_exh, cand_obj, ref_obj)

    # Direct 100-digit mpmath verification on actual compiled C candidate outputs (NOT Python math.*)
    mp.dps = 100
    rng = random.Random(20261208)
    tmd_us = [0x3c413d3a, 0x42dbe98a, 0xc21cfc45, 0x4342c75d, 0x3f800001, 0x40490fdb, 0x7f7fffff]
    sample_us = list(tmd_us)
    while len(sample_us) < 2000:
        u = rng.getrandbits(32)
        if (u & 0x7F800000) != 0x7F800000:
            sample_us.append(u)

    stdin_hex = "\n".join(f"{u:08x}" for u in sample_us) + "\n"
    r_eval = run_cmd([str(bin_exh), "--eval-hex"], stdin_text=stdin_hex, timeout=60)
    if r_eval.returncode != 0:
        raise RuntimeError(f"--eval-hex failed: {r_eval.stderr}")
    eval_lines = [ln.strip().split() for ln in r_eval.stdout.splitlines() if ln.strip()]
    if len(eval_lines) != len(sample_us):
        raise RuntimeError(f"--eval-hex count mismatch: got {len(eval_lines)}, expected {len(sample_us)}")

    mp_checks = 0
    mp_mismatches = 0
    for row_toks in eval_lines:
        u = int(row_toks[0], 16)
        u_sqrt, u_exp, u_log, u_sin, u_cos = [int(h, 16) for h in row_toks[1:6]]
        x = u2f(u)
        mx = mp.mpf(x)
        # sin/cos (preserve IEEE-754 signed zero for sin(-0.0))
        exp_sin_u = u if (u & 0x7FFFFFFF) == 0 else f2u(float(mp.sin(mx)))
        exp_cos_u = f2u(float(mp.cos(mx)))
        mp_checks += 2
        if u_sin != exp_sin_u:
            mp_mismatches += 1
        if u_cos != exp_cos_u:
            mp_mismatches += 1
        if -103.0 <= x <= 88.0:
            mp_checks += 1
            if u_exp != f2u(float(mp.exp(mx))):
                mp_mismatches += 1
        if x > 0.0:
            mp_checks += 2
            if u_sqrt != f2u(float(mp.sqrt(mx))):
                mp_mismatches += 1
            if u_log != f2u(float(mp.log(mx))):
                mp_mismatches += 1

    if mp_mismatches != 0:
        raise RuntimeError(f"Direct C candidate vs 100-digit mpmath mismatches: {mp_mismatches}")

    # 4-way execution parity (WASM32, ZCC native, GCC, Clang)
    wrap_c = BUILD_DIR / "zmath_cr_4way.c"
    wrap_c.write_text("""#include "../include/zmath_cr.h"
#ifdef ZM_WASM
#define ZM_EXP __attribute__((visibility("default")))
#else
#define ZM_EXP
#endif

static zm_u32 g_out[64];
ZM_EXP zm_u32 *zm_cr_buf(void) { return g_out; }

ZM_EXP int zm_cr_run(void) {
    static const zm_u32 test_u[10] = {
        0x00000000u, 0x80000000u, 0x3f800000u, 0x3c413d3au, 0x42dbe98au,
        0xc21cfc45u, 0x4342c75du, 0x7f7fffffu, 0x00000001u, 0x7f800000u
    };
    int i, idx = 0;
    for (i = 0; i < 10; i++) {
        float x = zm_u2f(test_u[i]);
        g_out[idx++] = zm_f2u(zm_sqrtf(x));
        g_out[idx++] = zm_f2u(zm_expf(x));
        g_out[idx++] = zm_f2u(zm_logf(x));
        g_out[idx++] = zm_f2u(zm_sinf(x));
        g_out[idx++] = zm_f2u(zm_cosf(x));
    }
    g_out[idx++] = zm_f2u(zm_atan2f(zm_u2f(0x404a9211u), zm_u2f(0x36be508eu)));
    g_out[idx++] = zm_f2u(zm_atan2f(zm_u2f(0xa63c13ccu), zm_u2f(0x4d47492du)));
    return idx;
}

#ifndef ZM_WASM
#include <stdio.h>
int main(void) {
    int i, n = zm_cr_run();
    for (i = 0; i < n; i++) printf("%08x\\n", g_out[i]);
    return 0;
}
#endif
""", encoding="utf-8")

    wasm_p = BUILD_DIR / "zmath_cr.wasm"
    zcc_s = BUILD_DIR / "zmath_cr_zcc.s"
    zcc_b = BUILD_DIR / "zmath_cr_zcc.bin"
    gcc_b = BUILD_DIR / "zmath_cr_gcc.bin"
    clg_b = BUILD_DIR / "zmath_cr_clang.bin"

    for r in [
        run_cmd([ZCC_BIN, "--target=wasm32", "-DZM_WASM=1", str(wrap_c), "-o", str(wasm_p)]),
        run_cmd([ZCC_BIN, "-S", "-O", str(wrap_c), "-o", str(zcc_s)]),
        run_cmd(["gcc", "-O2", "-no-pie", str(zcc_s), "-o", str(zcc_b)]),
        run_cmd(["gcc", "-O2", str(wrap_c), "-o", str(gcc_b)]),
        run_cmd(["clang", "-O2", str(wrap_c), "-o", str(clg_b)]),
    ]:
        if r.returncode != 0:
            raise RuntimeError(f"4-way build failed: {r.stderr}\n{r.stdout}")

    if not scan_wasm_imports_zero(wasm_p):
        raise RuntimeError("zmath_cr.wasm has non-zero imports!")
    rv = run_cmd([WABT_VALIDATE, str(wasm_p)])
    if rv.returncode != 0:
        raise RuntimeError(f"wasm-validate failed: {rv.stderr}")

    node_js = (
        f"const fs=require('fs');"
        f"WebAssembly.instantiate(fs.readFileSync({json.dumps(str(wasm_p))}),{{}}).then(({{instance}})=>{{"
        f"const ex=instance.exports;const n=ex.zm_cr_run();"
        f"const v=new Uint32Array(ex.memory.buffer,ex.zm_cr_buf(),n);"
        f"for(let i=0;i<n;i++) console.log(v[i].toString(16).padStart(8,'0'));"
        f"}});"
    )
    o_w = run_cmd([NODE_BIN, "-e", node_js]).stdout.strip().splitlines()
    o_z = run_cmd([str(zcc_b)]).stdout.strip().splitlines()
    o_g = run_cmd([str(gcc_b)]).stdout.strip().splitlines()
    o_c = run_cmd([str(clg_b)]).stdout.strip().splitlines()
    four_way_exact = (o_w == o_g) and (o_z == o_g) and (o_c == o_g) and (len(o_g) == 52)
    if not four_way_exact:
        raise RuntimeError("4-way 0-ULP parity failed!")

    receipt = {
        "artifact": "include/zmath_cr.h",
        "header_sha256": sha256_file(REPO_ROOT / "include" / "zmath_cr.h"),
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "reference_qualification_scope": {
            "exhaustive_2p32_reference": "(float)glibc_double_libm((double)x) — exhaustive 0-ULP agreement over all 2^32 binary32 bit patterns per unary function; NOT a universal arbitrary-precision MPFR correct-rounding proof",
            "direct_mpmath_100digit_checks": mp_checks,
            "direct_mpmath_sample_inputs": len(sample_us),
            "remaining_independent_reference_qualification": [
                "Exhaustive 2^32 comparison directly against MPFR/CORE-MATH exact correctly-rounded binary32 tables (without binary64 intermediate rounding)",
                "Full 2^64 bivariate domain & worst-case TMD qualification for zm_atan2f"
            ],
        },
        "assembly_independence_audit": {
            "separate_compilation_units": True,
            "sweep_unary_calls_and_cmp_verified": dis_ok,
            **sep_audit,
        },
        "exhaustive_2p32_unary": {fn: by_fn[fn] for fn in UNARY_FUNCS},
        "total_unary_evals": sum(by_fn[fn]["executed_count"] for fn in UNARY_FUNCS),
        "total_unary_ref_calls": sum(by_fn[fn]["ref_calls"] for fn in UNARY_FUNCS),
        "total_unary_non0_ulp": sum(by_fn[fn]["ulp_1"] + by_fn[fn]["ulp_gt1"] for fn in UNARY_FUNCS),
        "atan2_50m": r_atan,
        "negative_controls": nc_results,
        "four_way_0ulp_parity": four_way_exact,
        "wasm32_bytes": wasm_p.stat().st_size,
        "wasm32_sha256": sha256_file(wasm_p),
        "wasm32_imports": 0,
        "wasm32_validate": "PASS",
        "mpmath_100digit_direct_checks": mp_checks,
        "mpmath_100digit_sample_mismatches": mp_mismatches,
        "verdict": "PASS",
    }
    out_p = REPO_ROOT / "ZMATH_CR_2P32_RECEIPT.json"
    out_p.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "verdict": receipt["verdict"],
        "total_unary_evals": receipt["total_unary_evals"],
        "total_unary_ref_calls": receipt["total_unary_ref_calls"],
        "total_unary_non0_ulp": receipt["total_unary_non0_ulp"],
        "negative_controls_detected": f"{sum(1 for r in nc_results if r['detected'])}/{len(nc_results)}",
        "atan2_50m_ulp_1": r_atan["ulp_1"],
        "atan2_50m_max_ulp": r_atan["max_ulp"],
        "four_way_0ulp_parity": four_way_exact,
        "wasm32_bytes": receipt["wasm32_bytes"],
        "mpmath_100digit_direct_checks": mp_checks,
        "mpmath_100digit_sample_mismatches": mp_mismatches,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
