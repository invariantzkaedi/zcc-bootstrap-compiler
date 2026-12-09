#!/usr/bin/env python3
"""tests/test_aletheia_mpfr.py — ALETHEIA Independent MPFR 4.2.2 Binary32 RNDN & 4-Way Parity Runner (G07-G10)."""
import argparse
import datetime
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import tempfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD_DIR = os.path.join(REPO_ROOT, "build")
MPFR_SO = "/usr/lib/x86_64-linux-gnu/libmpfr.so.6"
NODE_BIN = "/home/ZKAEDI/.local/bin/node"

TMD_FIXED_CASES = [
    {"fn": "logf", "x": "0x3c413d3a", "mpfr_rndn": "0xc08e158f", "old_double_rnd": "0xc08e1590"},
    {"fn": "logf", "x": "0x41178feb", "mpfr_rndn": "0x400fe5e7", "old_double_rnd": "0x400fe5e8"},
    {"fn": "logf", "x": "0x4c5d65a5", "mpfr_rndn": "0x418f034b", "old_double_rnd": "0x418f034a"},
    {"fn": "logf", "x": "0x65d890d3", "mpfr_rndn": "0x4254d1f9", "old_double_rnd": "0x4254d1f8"},
    {"fn": "logf", "x": "0x6f31a8ec", "mpfr_rndn": "0x42845a89", "old_double_rnd": "0x42845a88"},
    {"fn": "sinf", "x": "0x46199998", "mpfr_rndn": "0xbeb1fa5d", "old_double_rnd": "0xbeb1fa5e"},
    {"fn": "sinf", "x": "0xc6199998", "mpfr_rndn": "0x3eb1fa5d", "old_double_rnd": "0x3eb1fa5e"},
    {"fn": "cosf", "x": "0x5f18b878", "mpfr_rndn": "0x3f7f14bb", "old_double_rnd": "0x3f7f14bc"},
    {"fn": "cosf", "x": "0xdf18b878", "mpfr_rndn": "0x3f7f14bb", "old_double_rnd": "0x3f7f14bc"},
    {"fn": "cosf", "x": "0x6115cb11", "mpfr_rndn": "0x3f78142f", "old_double_rnd": "0x3f78142e"},
    {"fn": "cosf", "x": "0xe115cb11", "mpfr_rndn": "0x3f78142f", "old_double_rnd": "0x3f78142e"},
]

PARITY_VECTORS_C = r"""
#include "zmath_cr.h"
#ifndef WASM_ONLY
#include <stdio.h>
#endif

static const zm_u32 U_INPUTS[] = {
    0x00000000u, 0x80000000u, 0x00000001u, 0x80000001u, 0x007fffffu,
    0x00800000u, 0x3f800000u, 0xbf800000u, 0x3f3504f3u, 0x40490fdbu,
    0x3c413d3au, 0x41178febu, 0x4c5d65a5u, 0x65d890d3u, 0x6f31a8ecu,
    0x46199998u, 0xc6199998u, 0x5f18b878u, 0xdf18b878u, 0x6115cb11u,
    0xe115cb11u, 0xc2ce8ec9u, 0xc2cff1b5u, 0x42b17218u, 0x7149f2cau,
    0x7f7fffffu, 0xff7fffffu, 0x7f800000u, 0xff800000u, 0x7fc00000u
};
static const int N_U = (int)(sizeof(U_INPUTS) / sizeof(U_INPUTS[0]));

zm_u32 parity_eval_unary(int fn, int idx) {
    float x = zm_u2f(U_INPUTS[idx]);
    float r = 0.0f;
    if (fn == 0) r = zm_sqrtf(x);
    else if (fn == 1) r = zm_expf(x);
    else if (fn == 2) r = zm_logf(x);
    else if (fn == 3) r = zm_sinf(x);
    else r = zm_cosf(x);
    return zm_f2u(r);
}

zm_u32 parity_eval_atan2(int i, int j) {
    return zm_f2u(zm_atan2f(zm_u2f(U_INPUTS[i]), zm_u2f(U_INPUTS[j])));
}

int parity_count(void) { return N_U; }

#ifndef WASM_ONLY
int main(void) {
    int n = parity_count();
    for (int fn = 0; fn < 5; fn++) {
        for (int i = 0; i < n; i++) {
            printf("U %d %d %08x\n", fn, i, (unsigned)parity_eval_unary(fn, i));
        }
    }
    for (int i = 0; i < n; i++) {
        for (int j = 0; j < n; j++) {
            printf("A %d %d %08x\n", i, j, (unsigned)parity_eval_atan2(i, j));
        }
    }
    return 0;
}
#endif
"""

NODE_RUNNER_JS = r"""
const fs = require('fs');
const buf = fs.readFileSync(process.argv[2]);
const mod = new WebAssembly.Module(buf);
const imports = WebAssembly.Module.imports(mod);
if (imports.length !== 0) {
  console.error('FORBIDDEN_WASM_IMPORTS:', imports);
  process.exit(2);
}
const inst = new WebAssembly.Instance(mod, {});
const ex = inst.exports;
const n = ex.parity_count();
for (let fn = 0; fn < 5; fn++) {
  for (let i = 0; i < n; i++) {
    const v = ex.parity_eval_unary(fn, i) >>> 0;
    console.log(`U ${fn} ${i} ${v.toString(16).padStart(8, '0')}`);
  }
}
for (let i = 0; i < n; i++) {
  for (let j = 0; j < n; j++) {
    const v = ex.parity_eval_atan2(i, j) >>> 0;
    console.log(`A ${i} ${j} ${v.toString(16).padStart(8, '0')}`);
  }
}
"""


def run(cmd, **kw):
    return subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True, **kw)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(65536)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def run_g10_four_way_parity():
    with tempfile.TemporaryDirectory(prefix="zmath_g10_") as tmp:
        c_native = os.path.join(tmp, "parity_native.c")
        c_wasm = os.path.join(tmp, "parity_wasm.c")
        with open(c_native, "w", encoding="utf-8") as f:
            f.write(PARITY_VECTORS_C)
        with open(c_wasm, "w", encoding="utf-8") as f:
            f.write("#define WASM_ONLY 1\n" + PARITY_VECTORS_C)

        b_gcc = os.path.join(tmp, "p_gcc")
        b_clang = os.path.join(tmp, "p_clang")
        b_zcc = os.path.join(tmp, "p_zcc")
        w_zcc = os.path.join(tmp, "p_zcc.wasm")
        js_p = os.path.join(tmp, "run_wasm.js")
        with open(js_p, "w", encoding="utf-8") as f:
            f.write(NODE_RUNNER_JS)

        for label, cmd in [
            ("gcc", ["gcc", "-O2", "-ffp-contract=off", f"-I{os.path.join(REPO_ROOT, 'include')}", c_native, "-o", b_gcc]),
            ("clang", ["clang", "-O2", "-ffp-contract=off", f"-I{os.path.join(REPO_ROOT, 'include')}", c_native, "-o", b_clang]),
            ("zcc", [os.path.join(REPO_ROOT, "zcc"), "-O", f"-I{os.path.join(REPO_ROOT, 'include')}", c_native, "-o", b_zcc]),
            ("zcc_wasm32", [os.path.join(REPO_ROOT, "zcc"), "--target=wasm32", f"-I{os.path.join(REPO_ROOT, 'include')}", c_wasm, "-o", w_zcc]),
        ]:
            r = run(cmd)
            if r.returncode != 0:
                raise RuntimeError(f"G10 build {label} failed: {r.stderr}\n{r.stdout}")

        wasm_bytes = os.path.getsize(w_zcc)
        outs = {}
        for label, cmd in [
            ("gcc", [b_gcc]),
            ("clang", [b_clang]),
            ("zcc", [b_zcc]),
            ("zcc_wasm32", [NODE_BIN, js_p, w_zcc]),
        ]:
            r = run(cmd)
            if r.returncode != 0:
                raise RuntimeError(f"G10 exec {label} failed: {r.stderr}\n{r.stdout}")
            outs[label] = r.stdout.strip().splitlines()

        ref_lines = outs["gcc"]
        if len(ref_lines) < 900:
            raise RuntimeError(f"Unexpected G10 vector count: {len(ref_lines)}")
        for lane in ("clang", "zcc", "zcc_wasm32"):
            if outs[lane] != ref_lines:
                for idx, (a, b) in enumerate(zip(ref_lines, outs[lane])):
                    if a != b:
                        raise RuntimeError(f"G10 4-way mismatch on {lane} at line {idx}: gcc={a} {lane}={b}")
                raise RuntimeError(f"G10 4-way length mismatch on {lane}")

        # Verify all 11 TMD cases match expected exact MPFR hex bits in 4-way output
        tmd_u_map = {
            "0x3c413d3a": (2, 10, "c08e158f"),
            "0x41178feb": (2, 11, "400fe5e7"),
            "0x4c5d65a5": (2, 12, "418f034b"),
            "0x65d890d3": (2, 13, "4254d1f9"),
            "0x6f31a8ec": (2, 14, "42845a89"),
            "0x46199998": (3, 15, "beb1fa5d"),
            "0xc6199998": (3, 16, "3eb1fa5d"),
            "0x5f18b878": (4, 17, "3f7f14bb"),
            "0xdf18b878": (4, 18, "3f7f14bb"),
            "0x6115cb11": (4, 19, "3f78142f"),
            "0xe115cb11": (4, 20, "3f78142f"),
        }
        line_set = set(ref_lines)
        for xhex, (fn, idx, exp_hex) in tmd_u_map.items():
            tag = f"U {fn} {idx} {exp_hex}"
            if tag not in line_set:
                raise RuntimeError(f"TMD vector {xhex} did not produce exact MPFR bits {tag}")

        return {
            "lanes": ["zcc_native", "zcc_wasm32_zero_import", "gcc_O2_nofma", "clang_O2_nofma"],
            "vectors_checked_per_lane": len(ref_lines),
            "wasm_bytes": wasm_bytes,
            "wasm_imports": 0,
            "all_11_tmd_verified_4way": True,
            "parity_0ulp_exact": True,
        }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true", help="Run G07 + G09 + G10 + NC4 without 2^32 sweeps or overwriting receipt")
    ap.add_argument("--direct-all", action="store_true", help="Run G16 direct MPFR (--direct) across all 5 unary functions -> ALETHEIA_ABSOLUTA_G16_RECEIPT.json")
    args = ap.parse_args()

    os.makedirs(BUILD_DIR, exist_ok=True)
    r_obj = run(["gcc", "-O2", "-fno-builtin", "-Iinclude", "-c", "tests/zmath_cr_cand_unit.c", "-o", "build/zmath_cr_cand_unit.o"])
    if r_obj.returncode != 0:
        raise RuntimeError(f"cand_unit compile failed: {r_obj.stderr}")
    r_bin = run([
        "gcc", "-Wall", "-Wextra", "-O2", "-pthread", "-fno-builtin",
        "tests/aletheia_mpfr_cert.c", "build/zmath_cr_cand_unit.o",
        "-Wl,--no-as-needed", MPFR_SO, "-o", "build/aletheia_mpfr_cert.bin"
    ])
    if r_bin.returncode != 0:
        raise RuntimeError(f"aletheia_mpfr_cert compile failed: {r_bin.stderr}")

    r_nm = run(["nm", "-u", "build/aletheia_mpfr_cert.bin"])
    if r_nm.returncode != 0:
        raise RuntimeError("nm -u failed")
    forbidden_syms = [ln.strip() for ln in r_nm.stdout.splitlines()
                      if any(m in ln for m in (" sin", " cos", " exp", " log", " sqrt", " atan2"))]
    if forbidden_syms:
        raise RuntimeError(f"Forbidden libm symbol imports detected: {forbidden_syms}")

    r_st = run(["./build/aletheia_mpfr_cert.bin", "--self-test"])
    if r_st.returncode != 0:
        raise RuntimeError(f"--self-test failed:\n{r_st.stdout}\n{r_st.stderr}")

    r_atan2 = run(["./build/aletheia_mpfr_cert.bin", "--atan2"])
    if r_atan2.returncode != 0:
        raise RuntimeError(f"--atan2 failed:\n{r_atan2.stdout}\n{r_atan2.stderr}")

    g10 = run_g10_four_way_parity()

    if args.quick:
        r_nc4 = run(["./build/aletheia_mpfr_cert.bin", "--fn", "log", "--nc", "4"])
        r_nc6 = run(["./build/aletheia_mpfr_cert.bin", "--fn", "log", "--nc", "6"])
        if r_nc4.returncode == 0 or r_nc6.returncode == 0:
            raise RuntimeError("NC4 or NC6 survived unexpectedly!")
        print(json.dumps({
            "mode": "quick",
            "verdict": "PASS",
            "self_test": "PASS",
            "atan2": r_atan2.stdout.strip().splitlines()[-1],
            "nc4_rejected": True,
            "nc6_rejected": True,
            "g10_4way": g10,
        }, indent=2))
        return 0

    fn_cmd = ["./build/aletheia_mpfr_cert.bin", "--fn", "all"]
    if args.direct_all:
        fn_cmd.append("--direct")
    r_all = run(fn_cmd)
    if r_all.returncode != 0:
        raise RuntimeError(f"{fn_cmd} failed:\n{r_all.stdout}\n{r_all.stderr}")

    unary_summary = {}
    pat = re.compile(
        r"^FN=(\S+)\s+count=(\d+)\s+cov_ok=(\d+)\s+tls_ok=(\d+)\s+acct_ok=(\d+)\s+"
        r"direct=(\d+)\s+cert_special=(\d+)\s+cert_domain=(\d+)\s+emp_filter=(\d+)\s+"
        r"mismatches=(\d+)\s+time=([0-9.]+)s"
    )
    for ln in r_all.stdout.splitlines():
        m = pat.match(ln)
        if m:
            fn, cnt, cov, tls, acct, dc, spc, dmc, fc, mm, dt = m.groups()
            cnt_i, cov_i, tls_i, acct_i = int(cnt), int(cov), int(tls), int(acct)
            dc_i, spc_i, dmc_i, fc_i, mm_i = int(dc), int(spc), int(dmc), int(fc), int(mm)
            if cnt_i != 4294967296 or cov_i != 1 or tls_i != 1 or acct_i != 1 or mm_i != 0:
                raise RuntimeError(f"Unary gate invariant failed: {ln}")
            if (dc_i + spc_i + dmc_i + fc_i) != cnt_i:
                raise RuntimeError(f"Coverage partition sum != 2^32: {ln}")
            if args.direct_all and fc_i != 0:
                raise RuntimeError(f"G16 requires emp_filter == 0, got {fc_i} on {fn}")
            unary_summary[fn] = {
                "count": cnt_i,
                "cov_ok": True,
                "tls_ok": True,
                "acct_ok": True,
                "direct_evals": dc_i,
                "certified_special_evals": spc_i,
                "certified_domain_evals": dmc_i,
                "empirical_filter_evals": fc_i,
                "mismatches": mm_i,
                "elapsed_s": float(dt),
            }
    if len(unary_summary) != 5:
        raise RuntimeError(f"Expected 5 unary functions, got {list(unary_summary.keys())}: stdout={r_all.stdout}")

    nc_specs = [
        ("NC1_1ULP_PERTURB", ["--fn", "log", "--nc", "1"]),
        ("NC2_SKIP_RANGE", ["--fn", "log", "--nc", "2"]),
        ("NC3_DUP_RANGE", ["--fn", "log", "--nc", "3"]),
        ("NC4_ORACLE_SUB", ["--fn", "log", "--nc", "4"]),
        ("NC5_SUBNORMAL_TMD", ["--fn", "exp", "--nc", "5"]),
        ("NC6_MISLABELED_DIRECT", ["--fn", "log", "--nc", "6"]),
    ]
    nc_results = []
    for cname, nc_args in nc_specs:
        r_nc = run(["./build/aletheia_mpfr_cert.bin"] + nc_args)
        if r_nc.returncode == 0:
            raise RuntimeError(f"Negative control {cname} returned 0 (failed to detect fault)!")
        nc_results.append({
            "control": cname,
            "rejected": True,
            "exit_code": r_nc.returncode,
            "detail": (r_nc.stderr or r_nc.stdout).strip().splitlines()[-1],
        })

    real_mpfr = os.path.realpath(MPFR_SO)
    receipt = {
        "gate": "G16" if args.direct_all else "G08",
        "component": "include/zmath_cr.h",
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "mpfr_oracle": {
            "library_symlink": MPFR_SO,
            "library_realpath": real_mpfr,
            "library_sha256": sha256_file(real_mpfr),
            "version": "4.2.2",
            "precision_bits": 24,
            "emin": -148,
            "emax": 128,
            "rounding": "MPFR_RNDN",
            "subnormal_emulation": "mpfr_subnormalize",
            "tls_verified_per_worker": True,
        },
        "zmath_cr_sha256": sha256_file(os.path.join(REPO_ROOT, "include/zmath_cr.h")),
        "forbidden_libm_imports": forbidden_syms,
        "g07_self_test": r_st.stdout.strip().splitlines(),
        "unary_2p32_certification": unary_summary,
        "total_unary_evaluations": sum(v["count"] for v in unary_summary.values()),
        "total_direct_evals": sum(v["direct_evals"] for v in unary_summary.values()),
        "total_certified_special_evals": sum(v["certified_special_evals"] for v in unary_summary.values()),
        "total_certified_domain_evals": sum(v["certified_domain_evals"] for v in unary_summary.values()),
        "total_empirical_filter_evals": sum(v["empirical_filter_evals"] for v in unary_summary.values()),
        "total_unary_mismatches": sum(v["mismatches"] for v in unary_summary.values()),
        "g09_atan2_certification": r_atan2.stdout.strip().splitlines()[-1],
        "g10_four_way_parity": g10,
        "negative_controls": nc_results,
        "tmd_double_rounding_cases_resolved": TMD_FIXED_CASES,
        "scope_and_contract": {
            "rounding_mode": "IEEE-754 binary32 round-to-nearest, ties-to-even (MPFR_RNDN) only",
            "nan_payloads": "Generated NaNs return canonical qNaN 0x7fc00000; signed-zero sign bits preserved",
            "atan2_domain": "256 IEEE edge pairs + 1,000,000 structured + 10,000,000 random pairs directly vs mpfr_atan2 (2^64 cartesian domain non-exhaustive)",
        },
        "verdict": "PASS",
    }
    out_name = "ALETHEIA_ABSOLUTA_G16_RECEIPT.json" if args.direct_all else "ALETHEIA_MPFR_2P32_RECEIPT.json"
    receipt_p = os.path.join(REPO_ROOT, out_name)
    with open(receipt_p, "w", encoding="utf-8") as f:
        json.dump(receipt, f, indent=2)
        f.write("\n")

    print(json.dumps({
        "gate": receipt["gate"],
        "verdict": "PASS",
        "total_unary_evaluations": receipt["total_unary_evaluations"],
        "total_direct_evals": receipt["total_direct_evals"],
        "total_certified_special_evals": receipt["total_certified_special_evals"],
        "total_certified_domain_evals": receipt["total_certified_domain_evals"],
        "total_empirical_filter_evals": receipt["total_empirical_filter_evals"],
        "total_unary_mismatches": receipt["total_unary_mismatches"],
        "atan2": receipt["g09_atan2_certification"],
        "negative_controls_rejected": f"{len(nc_results)}/{len(nc_specs)}",
        "g10_four_way_exact": g10["parity_0ulp_exact"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
