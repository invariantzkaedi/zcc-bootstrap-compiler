#!/usr/bin/env python3
"""tests/test_akribeia_domains.py — Gate G29 (AKRIBEIA) + NC21.

Builds & executes tests/test_akribeia_domains.c against GNU MPFR 4.2.2
at 256-bit internal precision (with MPFR_RNDD/RNDN/RNDU monotonicity bracketing),
verifies ZERO -lm linkage via ldd, and executes NC21.

Zero ast.Assert statements (-O -B safe).
"""
import argparse
import datetime
import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
C_SRC = REPO_ROOT / "tests/test_akribeia_domains.c"
MPFR_SO = Path("/usr/lib/x86_64-linux-gnu/libmpfr.so.6")


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def build_oracle(bin_path: Path) -> dict:
    if not MPFR_SO.exists():
        raise RuntimeError(f"Missing MPFR shared library at {MPFR_SO}")
    cmd = ["gcc", "-O2", "-ffp-contract=off", str(C_SRC), f"-Wl,--no-as-needed", str(MPFR_SO), "-o", str(bin_path)]
    r = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"Build test_akribeia_domains.c failed:\n{r.stderr}")
    ldd_out = subprocess.check_output(["ldd", str(bin_path)], text=True)
    has_libm = "libm.so" in ldd_out
    has_mpfr = "libmpfr.so.6" in ldd_out
    if has_libm or not has_mpfr:
        raise RuntimeError(f"Forbidden ldd dependency state (libm={has_libm}, libmpfr={has_mpfr}):\n{ldd_out}")
    return {
        "compile_cmd": " ".join(cmd),
        "mpfr_so_path": str(MPFR_SO),
        "mpfr_so_sha256": sha256_file(MPFR_SO),
        "libm_absent_verified": not has_libm,
        "ldd_lines": [ln.strip() for ln in ldd_out.splitlines() if ln.strip()],
    }


def parse_summary(line: str) -> dict:
    out = {}
    for tok in line.split():
        if "=" in tok:
            k, v = tok.split("=", 1)
            if v.isdigit() or (v.startswith("-") and v[1:].isdigit()):
                out[k] = int(v)
            else:
                out[k] = v
    return out


def run_nc21(bin_path: Path) -> tuple[bool, dict]:
    rr = subprocess.run([str(bin_path), "--nc-domain"], capture_output=True, text=True)
    rej = (rr.returncode == 1) and ("rejected=1" in rr.stdout)
    return rej, {
        "control": "NC21_AKRIBEIA_DOMAIN_BOUNDARY_REJECT",
        "rejected": rej,
        "exit_code": rr.returncode,
        "reason_code": "AKRIBEIA_DOMAIN_BOUNDARY_REJECT" if rej else "FAIL_OPEN",
        "detail": rr.stdout.strip(),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Gate G29 AKRIBEIA 256-bit MPFR Domain Qualification")
    ap.add_argument("--nc", type=int, default=0, help="Run NC21 (exits 1 when rejected)")
    args = ap.parse_args()

    with tempfile.TemporaryDirectory(prefix="zcc_akribeia_") as tmp:
        bin_p = Path(tmp) / "test_akribeia_domains.bin"
        build_info = build_oracle(bin_p)

        if args.nc == 21:
            rej, ninfo = run_nc21(bin_p)
            print(json.dumps(ninfo, indent=2))
            return 1 if rej else 0

        rr = subprocess.run([str(bin_p)], capture_output=True, text=True)
        if rr.returncode != 0:
            print("AKRIBEIA_ERR:", rr.stdout, rr.stderr)
            return 1
        line = [ln for ln in rr.stdout.splitlines() if ln.startswith("AKRIBEIA_G29")][0]
        stats = parse_summary(line)
        rej21, nc21_info = run_nc21(bin_p)

    passed = (
        stats.get("mismatches") == 0
        and stats.get("bracket_fail") == 0
        and build_info["libm_absent_verified"]
        and rej21
    )
    total_domain_checks = sum(stats.get(k, 0) for k in ("sqrt", "exp", "log", "sin", "cos", "atan2", "eft"))

    receipt = {
        "gate": "G29_AKRIBEIA",
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "mpfr_precision_bits": stats.get("prec", 256),
        "mpfr_version": stats.get("mpfr", "unknown"),
        "build_info": build_info,
        "domain_counts": {
            "sqrtf": stats.get("sqrt", 0),
            "expf": stats.get("exp", 0),
            "logf": stats.get("log", 0),
            "sinf": stats.get("sin", 0),
            "cosf": stats.get("cos", 0),
            "atan2f": stats.get("atan2", 0),
            "eft_256bit_exact": stats.get("eft", 0),
            "total_checks": total_domain_checks,
        },
        "mismatches": stats.get("mismatches", -1),
        "rndd_rndu_bracket_failures": stats.get("bracket_fail", -1),
        "negative_control": nc21_info,
        "verdict": "PASS" if passed else "FAIL",
    }
    out_p = REPO_ROOT / "ANAMPHISBETETOS_G29_AKRIBEIA_RECEIPT.json"
    out_p.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "verdict": receipt["verdict"],
        "mpfr_version": receipt["mpfr_version"],
        "prec_bits": receipt["mpfr_precision_bits"],
        "libm_absent_verified": build_info["libm_absent_verified"],
        "total_checks": total_domain_checks,
        "mismatches": receipt["mismatches"],
        "bracket_failures": receipt["rndd_rndu_bracket_failures"],
        "nc21_rejected": rej21,
    }, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
