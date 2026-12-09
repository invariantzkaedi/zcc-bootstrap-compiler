#!/usr/bin/env python3
"""tests/test_nemesis_absoluta.py — NEMESIS ABSOLUTA 10-Control Falsification Suite (NC01-NC10).

Executes all 10 adversarial negative controls covering provenance, MPFR coverage/accounting/
subnormal precision, FP environment contracts, DYNAMIS bootstrap TV replay & instruction effects,
tracked workload bundle integrity, Wheeler DDC binary identity, and external trust-anchor
release promotion gating. Zero ast.Assert statements (-O -B safe).
"""
import argparse
import datetime
import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BUILD_DIR = REPO_ROOT / "build"
MPFR_SO = "/usr/lib/x86_64-linux-gnu/libmpfr.so.6"


def ensure_aletheia_bin() -> Path:
    bin_p = BUILD_DIR / "aletheia_mpfr_cert.bin"
    if bin_p.exists():
        return bin_p
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    cand_o = BUILD_DIR / "zmath_cr_cand_unit.o"
    r1 = subprocess.run(
        ["gcc", "-O2", "-fno-builtin", "-Iinclude", "-c", "tests/zmath_cr_cand_unit.c", "-o", str(cand_o)],
        cwd=str(REPO_ROOT), capture_output=True, text=True,
    )
    if r1.returncode != 0:
        raise RuntimeError(f"cand_unit compile failed: {r1.stderr}")
    r2 = subprocess.run(
        [
            "gcc", "-Wall", "-Wextra", "-O2", "-pthread", "-fno-builtin",
            "tests/aletheia_mpfr_cert.c", str(cand_o),
            "-Wl,--no-as-needed", MPFR_SO, "-o", str(bin_p),
        ],
        cwd=str(REPO_ROOT), capture_output=True, text=True,
    )
    if r2.returncode != 0:
        raise RuntimeError(f"aletheia_mpfr_cert build failed: {r2.stderr}")
    return bin_p


def adjudicate_release_promotion(gates: dict, requested_verdict: str, external_anchor: dict | None) -> tuple[bool, dict]:
    """Fail-closed seal adjudicator: never permit external release promotion without multi-host G22 and anchored trust."""
    if requested_verdict == "EXTERNAL_RELEASE_PASS":
        if gates.get("G22") != "PASS":
            return False, {
                "reason_code": "EXTERNAL_ANCHOR_MISSING_PROMOTION_BLOCKED",
                "detail": f"Cannot promote to EXTERNAL_RELEASE_PASS while G22={gates.get('G22')}",
            }
        if not external_anchor or not external_anchor.get("rfc3161_timestamp_token") or not external_anchor.get("independent_ci_attestation"):
            return False, {
                "reason_code": "EXTERNAL_ANCHOR_MISSING_PROMOTION_BLOCKED",
                "detail": "External RFC3161 TSA / multi-host CI attestation is absent",
            }
    if any(gates.get(g) != "PASS" for g in ("G15", "G16", "G18", "G19", "G20", "G21")):
        return False, {"reason_code": "PREREQUISITE_GATE_FAILED", "detail": "Mandatory local gate failed"}
    return True, {
        "reason_code": "LOCAL_QUALIFICATION_PASS_EXTERNAL_HELD",
        "verdict": "APODIXIS_ABSOLUTA_LOCAL_PASS — EXTERNAL_RELEASE_HOLD",
    }


def run_cmd_nc(control_id: str, cmd: list[str], required_substrings: list[str], timeout: int = 240) -> dict:
    proc = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=timeout)
    combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
    has_substrings = all(sub in combined for sub in required_substrings)
    rejected = (proc.returncode != 0) and has_substrings
    return {
        "control": control_id,
        "command": cmd,
        "exit_code": proc.returncode,
        "required_substrings": required_substrings,
        "matched_all_reasons": has_substrings,
        "rejected": rejected,
        "output_tail": "\n".join(combined.strip().splitlines()[-6:]),
    }


def run_nc10_missing_external_anchor() -> dict:
    gates_local = {
        "G15": "PASS", "G16": "PASS", "G17": "PASS", "G18": "PASS",
        "G19": "PASS", "G20": "PASS", "G21": "PASS",
        "G22": "NOT_EXECUTED_SINGLE_HOST",
        "G23": "LOCAL_ED25519_SIGNED__EXTERNAL_ANCHOR_HELD",
    }
    ok_promo, info_promo = adjudicate_release_promotion(gates_local, "EXTERNAL_RELEASE_PASS", external_anchor=None)
    ok_hold, info_hold = adjudicate_release_promotion(
        gates_local, "APODIXIS_ABSOLUTA_LOCAL_PASS — EXTERNAL_RELEASE_HOLD", external_anchor=None
    )
    rejected = (
        (not ok_promo)
        and info_promo.get("reason_code") == "EXTERNAL_ANCHOR_MISSING_PROMOTION_BLOCKED"
        and ok_hold
    )
    return {
        "control": "NC10_MISSING_EXTERNAL_TRUST_ANCHOR",
        "command": ["adjudicate_release_promotion", "EXTERNAL_RELEASE_PASS", "external_anchor=None"],
        "exit_code": 1 if rejected else 0,
        "required_substrings": ["EXTERNAL_ANCHOR_MISSING_PROMOTION_BLOCKED"],
        "matched_all_reasons": info_promo.get("reason_code") == "EXTERNAL_ANCHOR_MISSING_PROMOTION_BLOCKED",
        "rejected": rejected,
        "output_tail": json.dumps({"promotion_attempt": info_promo, "honest_hold": info_hold}),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="NEMESIS ABSOLUTA 10-Control Falsification Suite")
    ap.add_argument("--skip-slow", action="store_true", help="Skip 2^32 C binary controls NC02/NC04 (smoke test only)")
    args = ap.parse_args()

    aletheia_bin = ensure_aletheia_bin()
    py = sys.executable

    controls = []
    controls.append(run_cmd_nc(
        "NC01_WRONG_GIT_DIGEST_FORMAT",
        [py, "-O", "-B", "tests/test_git_digest_reconciliation.py", "--nc", "1"],
        ["DIGEST_FORMAT_MISMATCH"],
    ))
    if not args.skip_slow:
        controls.append(run_cmd_nc(
            "NC02_MISSING_MPFR_RANGE",
            [str(aletheia_bin), "--fn", "log", "--nc", "2"],
            ["cov_ok=0"],
            timeout=120,
        ))
    controls.append(run_cmd_nc(
        "NC03_DIRECT_MISLABELED_CERTIFIED",
        [str(aletheia_bin), "--fn", "log", "--nc", "6"],
        ["NC03_ACCOUNTING_MISMATCH"],
    ))
    if not args.skip_slow:
        controls.append(run_cmd_nc(
            "NC04_INCORRECT_SUBNORMAL_RESULT",
            [str(aletheia_bin), "--fn", "exp", "--nc", "5"],
            ["FIRST_MISMATCH expf", "0xc2ce8ec9", "0x00000001"],
            timeout=240,
        ))
    controls.append(run_cmd_nc(
        "NC05_INCOMPATIBLE_ROUNDING_MODE",
        [py, "-O", "-B", "tests/test_fp_env_polymorphia.py", "--nc", "1"],
        ["ENV_CONTRACT_REJECT"],
    ))

    # NC06 & NC07: Execute tools/dynamis_tv.py --nc-boot and verify both intended controls separately
    r_boot = subprocess.run([py, "-O", "-B", "tools/dynamis_tv.py", "--nc-boot"], cwd=str(REPO_ROOT), capture_output=True, text=True)
    boot_json = json.loads(r_boot.stdout)
    boot_map = {c["control"]: c for c in boot_json.get("controls", [])}
    nc6 = boot_map.get("NC06_MISSING_OPT_RECEIPT", {})
    nc7 = boot_map.get("NC07_BAD_INSN_MODEL", {})
    controls.append({
        "control": "NC06_MISSING_OPT_RECEIPT",
        "command": [py, "-O", "-B", "tools/dynamis_tv.py", "--nc-boot"],
        "exit_code": r_boot.returncode,
        "required_substrings": ["REPLAY_INCOMPLETE_FAIL"],
        "matched_all_reasons": nc6.get("reason_code") == "REPLAY_INCOMPLETE_FAIL",
        "rejected": (r_boot.returncode != 0) and nc6.get("rejected") is True and nc6.get("reason_code") == "REPLAY_INCOMPLETE_FAIL",
        "output_tail": json.dumps(nc6),
    })
    controls.append({
        "control": "NC07_BAD_INSN_MODEL",
        "command": [py, "-O", "-B", "tools/dynamis_tv.py", "--nc-boot"],
        "exit_code": r_boot.returncode,
        "required_substrings": ["INSN_EFFECT_MODEL_REJECT"],
        "matched_all_reasons": nc7.get("reason_code") == "INSN_EFFECT_MODEL_REJECT",
        "rejected": (r_boot.returncode != 0) and nc7.get("rejected") is True and nc7.get("reason_code") == "INSN_EFFECT_MODEL_REJECT",
        "output_tail": json.dumps(nc7),
    })

    controls.append(run_cmd_nc(
        "NC08_MISSING_WORKLOAD_SOURCE",
        [py, "-O", "-B", "tests/test_dynamis_ssa.py", "--nc-workload"],
        ["WORKLOAD_BUNDLE_MISSING_OR_TAMPERED"],
    ))
    controls.append(run_cmd_nc(
        "NC09_DIVERGENT_DDC_BINARY",
        [py, "-O", "-B", "tests/test_digenesis_ddc.py", "--nc", "1"],
        ["DDC_BINARY_MISMATCH_REJECT"],
    ))
    controls.append(run_nc10_missing_external_anchor())

    expected_count = 8 if args.skip_slow else 10
    rejected_count = sum(1 for c in controls if c["rejected"])
    all_pass = (len(controls) == expected_count and rejected_count == expected_count)

    receipt = {
        "suite": "NEMESIS_ABSOLUTA",
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "expected_controls": expected_count,
        "rejected_controls": rejected_count,
        "controls": controls,
        "verdict": "PASS" if all_pass else "FAIL",
    }
    out_p = REPO_ROOT / "NEMESIS_ABSOLUTA_RECEIPT.json"
    out_p.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "verdict": receipt["verdict"],
        "rejected": f"{rejected_count}/{expected_count}",
        "controls": [{c["control"]: ("REJECTED" if c["rejected"] else "FAILED_TO_REJECT")} for c in controls],
    }, indent=2))
    return 0 if all_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
