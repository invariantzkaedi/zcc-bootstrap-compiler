#!/usr/bin/env python3
"""tests/test_fp_env_polymorphia.py — Gate G20: POLYMORPHIA 32-Mode FP Environment Tournament.

Evaluates 4 rounding modes x 2 FTZ x 2 DAZ x 2 FMA-contraction = 32 environments on zmath_cr
plus zm_two_sum/zm_two_prod double-double EFT identities against MPFR 4.2.2.
Zero ast.Assert statements (-O -B safe).
"""
import argparse
import datetime
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BUILD_DIR = REPO_ROOT / "build"
SRC_C = REPO_ROOT / "tests" / "test_fp_env_polymorphia.c"


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def build_variant(tag: str, fma_flags: list[str]) -> tuple[Path, list[str]]:
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    cand_o = BUILD_DIR / f"poly_cand_{tag}.o"
    drv_o = BUILD_DIR / f"poly_drv_{tag}.o"
    bin_p = BUILD_DIR / f"poly_env_{tag}.bin"

    c_cmd = [
        "gcc", "-O2", "-std=c99", "-Wall", "-Wextra",
        "-fno-builtin", "-fno-stack-protector",
        "-DPOLYMORPHIA_CANDIDATE",
        "-I", str(REPO_ROOT / "include"),
        "-c", str(SRC_C), "-o", str(cand_o),
    ] + fma_flags
    d_cmd = [
        "gcc", "-O2", "-std=c99", "-Wall", "-Wextra",
        "-I", str(REPO_ROOT / "include"),
        "-c", str(SRC_C), "-o", str(drv_o),
    ] + fma_flags
    # Link WITHOUT -lm to prove candidate zmath_cr relies on zero libm imports
    l_cmd = [
        "gcc", "-O2", str(drv_o), str(cand_o),
        "-Wl,--no-as-needed", "/usr/lib/x86_64-linux-gnu/libmpfr.so.6",
        "-o", str(bin_p),
    ]
    for cmd in (c_cmd, d_cmd, l_cmd):
        r = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"Build failed ({' '.join(cmd)}): {r.stderr}")

    nm_r = subprocess.run(["nm", "-u", str(cand_o)], capture_output=True, text=True, check=True)
    undef_syms = [ln.strip() for ln in nm_r.stdout.splitlines() if ln.strip()]
    if undef_syms:
        raise RuntimeError(f"Candidate object {cand_o} has non-zero undefined symbols: {undef_syms}")
    return bin_p, undef_syms


def evaluate_matrix():
    bin_off, sym_off = build_variant("fma_off", ["-ffp-contract=off"])
    bin_fast, sym_fast = build_variant("fma_fast", ["-mfma", "-ffp-contract=fast"])

    r_off = subprocess.run([str(bin_off), "off"], capture_output=True, text=True, check=True)
    r_fast = subprocess.run([str(bin_fast), "fast"], capture_output=True, text=True, check=True)

    rows = []
    for raw in r_off.stdout.splitlines() + r_fast.stdout.splitlines():
        if raw.strip():
            rows.append(json.loads(raw))
    return rows, sym_off, sym_fast, bin_off, bin_fast


def run_nc_incompatible_rounding(rows: list[dict]) -> tuple[bool, dict]:
    # NC05: Attempt to certify zmath_cr + EFT under strict contract while FE_UPWARD is active
    upward = [
        r for r in rows
        if r["rounding"] == "FE_UPWARD" and r["ftz"] == 0 and r["daz"] == 0 and r["fma"] == "off"
    ]
    if len(upward) != 1:
        return False, {"control": "NC05_INCOMPATIBLE_ROUNDING_MODE", "rejected": False, "reason_code": "MISSING_ROW"}
    row = upward[0]
    rejected = (
        row["classification"] == "UNSUPPORTED_CONTRACT_DETECTED"
        and (row["math_mismatches"] > 0 or row["eft_sum_failures"] > 0 or row["eft_prod_failures"] > 0)
    )
    return rejected, {
        "control": "NC05_INCOMPATIBLE_ROUNDING_MODE",
        "rejected": rejected,
        "reason_code": "ENV_CONTRACT_REJECT" if rejected else "FAIL_OPEN",
        "detail": (
            f"FE_UPWARD triggered math_mismatches={row['math_mismatches']}, "
            f"eft_sum_failures={row['eft_sum_failures']}, eft_prod_failures={row['eft_prod_failures']}"
        ),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Gate G20 POLYMORPHIA 32-Mode FP Environment Tournament")
    ap.add_argument("--nc", type=int, default=0, help="Run negative control (--nc 1 for NC05; exits 1 when rejected)")
    args = ap.parse_args()

    rows, sym_off, sym_fast, bin_off, bin_fast = evaluate_matrix()
    baseline_rows = [
        r for r in rows
        if r["rounding"] == "FE_TONEAREST" and r["ftz"] == 0 and r["daz"] == 0 and r["fma"] == "off"
    ]
    baseline = baseline_rows[0] if baseline_rows else {}

    nc_rejected, nc_info = run_nc_incompatible_rounding(rows)
    if args.nc == 1:
        print(json.dumps(nc_info, indent=2))
        return 1 if nc_rejected else 0

    baseline_pass = (
        len(baseline_rows) == 1
        and baseline.get("classification") == "QUALIFIED_CONTRACT_PASS"
        and baseline.get("math_mismatches", 1) == 0
        and baseline.get("eft_sum_failures", 1) == 0
        and baseline.get("eft_prod_failures", 1) == 0
    )
    matrix_complete = (len(rows) == 32)
    verdict = "PASS" if (matrix_complete and baseline_pass and nc_rejected) else "FAIL"

    summary = {
        "total_configurations": len(rows),
        "qualified_pass_count": sum(1 for r in rows if r["classification"] == "QUALIFIED_CONTRACT_PASS"),
        "unsupported_detected_count": sum(1 for r in rows if r["classification"] == "UNSUPPORTED_CONTRACT_DETECTED"),
        "compatible_unqualified_count": sum(1 for r in rows if r["classification"] == "COMPATIBLE_UNQUALIFIED_OBSERVED"),
        "baseline_math_mismatches": baseline.get("math_mismatches"),
        "baseline_eft_sum_failures": baseline.get("eft_sum_failures"),
        "baseline_eft_prod_failures": baseline.get("eft_prod_failures"),
        "nc05_rejected": nc_rejected,
        "nc05_reason_code": nc_info.get("reason_code"),
    }

    receipt = {
        "gate": "G20",
        "codename": "POLYMORPHIA",
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source_c_sha256": sha256_file(SRC_C),
        "zmath_cr_h_sha256": sha256_file(REPO_ROOT / "include" / "zmath_cr.h"),
        "candidate_undef_symbols_fma_off": sym_off,
        "candidate_undef_symbols_fma_fast": sym_fast,
        "binary_fma_off_sha256": sha256_file(bin_off),
        "binary_fma_fast_sha256": sha256_file(bin_fast),
        "summary": summary,
        "negative_control_nc05": nc_info,
        "matrix_32_configurations": rows,
        "verdict": verdict,
    }
    out_p = REPO_ROOT / "APODIXIS_G20_FP_ENV_RECEIPT.json"
    out_p.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"verdict": verdict, "summary": summary}, indent=2))
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
