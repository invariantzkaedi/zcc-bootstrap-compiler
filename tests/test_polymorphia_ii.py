#!/usr/bin/env python3
"""tests/test_polymorphia_ii.py — Gate G30 (POLYMORPHIA II) + NC17..NC20.

Verifies enforceable FP contracts (build-time -ffp-contract=off / fast-math rejection,
runtime MXCSR FE_TONEAREST/FTZ=0/DAZ=0, bounded Veltkamp-Dekker EFTs, and
3-way bit-identical execution at a production call site across ZCC, GCC, and Clang).

Zero ast.Assert statements (-O -B safe).
"""
import argparse
import datetime
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ZMATH_CR_H = REPO_ROOT / "include/zmath_cr.h"
ZMATH_CR_CONTRACT_H = REPO_ROOT / "include/zmath_cr_contract.h"
PROD_SITE_C = REPO_ROOT / "tests/workloads/apodixis_v1/zmath_contract_prod_site.c"
FROZEN_ZMATH_SHA256 = "2891d0d305eb64c4e0e6e2170999d9713815ca4ed3ada5fb3632569b7963e20e"


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def compile_and_run_prod_lanes(work_dir: Path) -> dict:
    zcc_bin = REPO_ROOT / "zcc"
    if not zcc_bin.exists():
        raise RuntimeError("Missing ./zcc binary")

    prod_s = work_dir / "prod_zcc.s"
    prod_zcc = work_dir / "prod_zcc"
    prod_gcc = work_dir / "prod_gcc"
    prod_clang = work_dir / "prod_clang"

    r_zs = subprocess.run([str(zcc_bin), "-S", str(PROD_SITE_C), "-o", str(prod_s)], capture_output=True, text=True)
    if r_zs.returncode != 0:
        raise RuntimeError(f"zcc -S failed: {r_zs.stderr}")
    r_za = subprocess.run(["gcc", str(prod_s), "-o", str(prod_zcc)], capture_output=True, text=True)
    if r_za.returncode != 0:
        raise RuntimeError(f"gcc assemble zcc .s failed: {r_za.stderr}")

    r_g = subprocess.run(["gcc", "-O2", "-ffp-contract=off", str(PROD_SITE_C), "-o", str(prod_gcc)], capture_output=True, text=True)
    if r_g.returncode != 0:
        raise RuntimeError(f"gcc compile failed: {r_g.stderr}")

    r_c = subprocess.run(["clang", "-O2", "-ffp-contract=off", str(PROD_SITE_C), "-o", str(prod_clang)], capture_output=True, text=True)
    if r_c.returncode != 0:
        raise RuntimeError(f"clang compile failed: {r_c.stderr}")

    outputs = {}
    for name, bin_p in (("zcc", prod_zcc), ("gcc", prod_gcc), ("clang", prod_clang)):
        rr = subprocess.run([str(bin_p)], capture_output=True, text=True)
        if rr.returncode != 0 or "ZMATH_CONTRACT_PROD_PASS" not in rr.stdout:
            raise RuntimeError(f"{name} prod run failed rc={rr.returncode}: {rr.stdout}\n{rr.stderr}")
        outputs[name] = {
            "stdout_sha256": hashlib.sha256(rr.stdout.encode("utf-8")).hexdigest(),
            "last_line": rr.stdout.strip().splitlines()[-1],
            "bin_path": str(bin_p),
            "vec_count": sum(1 for l in rr.stdout.splitlines() if l.startswith("VEC[")),
        }

    three_way_equal = (
        outputs["zcc"]["stdout_sha256"] == outputs["gcc"]["stdout_sha256"]
        and outputs["zcc"]["stdout_sha256"] == outputs["clang"]["stdout_sha256"]
    )
    return {
        "outputs": outputs,
        "three_way_bit_identical": three_way_equal,
        "zcc_bin": prod_zcc,
        "gcc_bin": prod_gcc,
        "clang_bin": prod_clang,
    }


def run_nc(nc_id: int, prod_zcc: Path | None = None, prod_gcc: Path | None = None) -> tuple[bool, dict]:
    with tempfile.TemporaryDirectory(prefix=f"zcc_q_nc{nc_id}_") as tmp:
        td = Path(tmp)
        if nc_id == 20:
            r1 = subprocess.run(["gcc", "-O2", "-ffast-math", str(PROD_SITE_C), "-o", str(td / "b1")], capture_output=True, text=True)
            r2 = subprocess.run(["gcc", "-O2", "-mfma", "-ffp-contract=fast", str(PROD_SITE_C), "-o", str(td / "b2")], capture_output=True, text=True)
            rej = (r1.returncode != 0 and "POLYMORPHIA-II VIOLATION" in r1.stderr) and (r2.returncode != 0 and "POLYMORPHIA-II VIOLATION" in r2.stderr)
            return rej, {
                "control": "NC20_ZMATH_CONTRACT_FMA_FAST_FORBIDDEN",
                "rejected": rej,
                "reason_code": "ZMATH_CONTRACT_FMA_FAST_FORBIDDEN" if rej else "FAIL_OPEN",
                "ffast_math_rc": r1.returncode,
                "fma_fast_rc": r2.returncode,
            }

        if prod_zcc is None or prod_gcc is None:
            lanes = compile_and_run_prod_lanes(td)
            prod_zcc = lanes["zcc_bin"]
            prod_gcc = lanes["gcc_bin"]

        if nc_id == 17:
            flags = ("--nc-rnd",)
            name = "NC17_ZM_FP_BAD_ROUNDING"
            code = "ZM_FP_BAD_ROUNDING"
        elif nc_id == 18:
            flags = ("--nc-ftz", "--nc-daz")
            name = "NC18_ZM_FP_BAD_FTZ"
            code = "ZM_FP_BAD_FTZ"
        elif nc_id == 19:
            flags = ("--nc-underflow", "--nc-overflow")
            name = "NC19_ZM_EFT_ERR_UNDERFLOW_DOMAIN"
            code = "ZM_EFT_ERR_UNDERFLOW_DOMAIN"
        else:
            return False, {"control": f"NC{nc_id}", "rejected": False, "reason_code": "UNKNOWN_NC"}

        details = []
        ok = True
        for bname, bpath in (("zcc", prod_zcc), ("gcc", prod_gcc)):
            for fl in flags:
                rr = subprocess.run([str(bpath), fl], capture_output=True, text=True)
                one_ok = (rr.returncode == 1) and ("rejected=1" in rr.stdout)
                ok = ok and one_ok
                details.append({"lane": bname, "flag": fl, "rc": rr.returncode, "out": rr.stdout.strip()})
        return ok, {"control": name, "rejected": ok, "reason_code": code if ok else "FAIL_OPEN", "checks": details}


def main() -> int:
    ap = argparse.ArgumentParser(description="Gate G30 POLYMORPHIA II Qualification")
    ap.add_argument("--nc", type=int, default=0, help="Run NC17..NC20 (exits 1 when rejected)")
    args = ap.parse_args()

    if args.nc in (17, 18, 19, 20):
        rej, info = run_nc(args.nc)
        print(json.dumps(info, indent=2))
        return 1 if rej else 0

    zmath_sha = sha256_file(ZMATH_CR_H)
    contract_sha = sha256_file(ZMATH_CR_CONTRACT_H)
    frozen_preserved = (zmath_sha == FROZEN_ZMATH_SHA256)

    with tempfile.TemporaryDirectory(prefix="zcc_polymorphia_ii_") as tmp:
        td = Path(tmp)
        lanes = compile_and_run_prod_lanes(td)
        ncs = []
        for n in (17, 18, 19, 20):
            rej, info = run_nc(n, lanes["zcc_bin"], lanes["gcc_bin"])
            ncs.append(info)

    all_nc_ok = all(x["rejected"] for x in ncs)
    passed = frozen_preserved and lanes["three_way_bit_identical"] and all_nc_ok

    receipt = {
        "gate": "G30_POLYMORPHIA_II",
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "frozen_zmath_cr_h_sha256": zmath_sha,
        "frozen_zmath_cr_h_preserved": frozen_preserved,
        "zmath_cr_contract_h_sha256": contract_sha,
        "production_call_site": "tests/workloads/apodixis_v1/zmath_contract_prod_site.c",
        "three_way_bit_identical": lanes["three_way_bit_identical"],
        "lanes": {k: {ik: iv for ik, iv in v.items() if ik != "bin_path"} for k, v in lanes["outputs"].items()},
        "zcc_compilation_note": "ZCC builds zmath_contract_prod_site.c via zcc -S + gcc assemble because ZCC single-TU built-in elf_emit rejects stmxcsr; gcc & clang build natively with -O2 -ffp-contract=off.",
        "historical_certificates_applicability": {
            "preserved_under_contract": [
                "ALETHEIA ABSOLUTA G16 (21,474,836,480 unary RNDN evaluations)",
                "ANTITHESIS G17 (17,179,869,184 CORE-MATH unary + 11M atan2f)",
            ],
            "condition": "Historical certificates remain valid strictly when FE_TONEAREST, FTZ=0, DAZ=0, no __FAST_MATH__, and no FMA contraction are enforced via zmath_cr_contract.h.",
        },
        "negative_controls": ncs,
        "verdict": "PASS" if passed else "FAIL",
    }
    out_p = REPO_ROOT / "ANAMPHISBETETOS_G30_POLYMORPHIA_II_RECEIPT.json"
    out_p.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "verdict": receipt["verdict"],
        "frozen_zmath_cr_h_preserved": frozen_preserved,
        "three_way_bit_identical": lanes["three_way_bit_identical"],
        "prod_digest": lanes["outputs"]["zcc"]["stdout_sha256"],
        "negative_controls_rejected": f"{sum(1 for x in ncs if x['rejected'])}/{len(ncs)}",
    }, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
