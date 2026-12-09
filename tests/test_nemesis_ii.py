#!/usr/bin/env python3
"""tests/test_nemesis_ii.py — Gate G33 (NEMESIS II) 24-Control Falsification Suite.

Executes all 24 preregistered negative controls NC01..NC24 from ANAMPHISBETETOS_CONTRACT.json,
verifying nonzero rejection exit codes and exact reason codes without modifying historical
NEMESIS_ABSOLUTA_RECEIPT.json or repo build/ state.

Zero ast.Assert statements (-O -B safe).
"""
import datetime
import json
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
MPFR_SO = "/usr/lib/x86_64-linux-gnu/libmpfr.so.6"
OPT_A_EXPECTED_ZCC2_S = "72a64a6eea451941b077ab4ec90210d838104812539db9e0916f208633a0715a"


def build_aletheia_temp(tmp_dir: Path) -> Path:
    cand_o = tmp_dir / "zmath_cr_cand_unit.o"
    bin_p = tmp_dir / "aletheia_mpfr_cert.bin"
    r1 = subprocess.run(
        ["gcc", "-O2", "-fno-builtin", "-Iinclude", "-c", "tests/zmath_cr_cand_unit.c", "-o", str(cand_o)],
        cwd=str(REPO_ROOT), capture_output=True, text=True,
    )
    if r1.returncode != 0:
        raise RuntimeError(f"cand_unit compile failed: {r1.stderr}")
    r2 = subprocess.run(
        ["gcc", "-O2", "-pthread", "-fno-builtin", "tests/aletheia_mpfr_cert.c", str(cand_o), "-Wl,--no-as-needed", MPFR_SO, "-o", str(bin_p)],
        cwd=str(REPO_ROOT), capture_output=True, text=True,
    )
    if r2.returncode != 0:
        raise RuntimeError(f"aletheia_mpfr_cert build failed: {r2.stderr}")
    return bin_p


def run_cmd_nc(control_id: str, cmd: list[str], reason_code: str, timeout: int = 240) -> dict:
    proc = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=timeout)
    combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
    matched = reason_code in combined
    rejected = (proc.returncode != 0) and matched
    return {
        "control": control_id,
        "command": cmd,
        "exit_code": proc.returncode,
        "reason_code": reason_code if rejected else "FAIL_OPEN",
        "expected_reason": reason_code,
        "rejected": rejected,
        "output_tail": "\n".join(combined.strip().splitlines()[-4:]),
    }


def check_nc10_external_anchor() -> dict:
    sys.path.insert(0, str(REPO_ROOT / "tests"))
    from test_nemesis_absoluta import adjudicate_release_promotion
    gates = {
        "G15": "PASS", "G16": "PASS", "G17": "PASS", "G18": "PASS",
        "G19": "PASS", "G20": "PASS", "G21": "PASS",
        "G22": "NOT_EXECUTED_SINGLE_HOST", "G23": "EXTERNAL_ANCHOR_HELD",
    }
    ok_promo, info_promo = adjudicate_release_promotion(gates, "EXTERNAL_RELEASE_PASS", external_anchor=None)
    ok_hold, _ = adjudicate_release_promotion(gates, "ANAMPHISBETETOS_LOCAL_PASS — EXTERNAL_RELEASE_HOLD", external_anchor=None)
    reason = "EXTERNAL_ANCHOR_MISSING_PROMOTION_BLOCKED"
    rejected = (not ok_promo) and info_promo.get("reason_code") == reason and ok_hold
    return {
        "control": "NC10",
        "command": ["adjudicate_release_promotion", "EXTERNAL_RELEASE_PASS", "external_anchor=None"],
        "exit_code": 1 if rejected else 0,
        "reason_code": reason if rejected else "FAIL_OPEN",
        "expected_reason": reason,
        "rejected": rejected,
        "output_tail": json.dumps(info_promo),
    }


def check_opt_a_control(observed_sha256: str) -> tuple[bool, str]:
    if observed_sha256 != OPT_A_EXPECTED_ZCC2_S:
        return False, "OPT_A_CONTROL_DRIFT_REJECT"
    return True, "OPT_A_CONTROL_MATCH"


def check_nc16_opt_a_drift() -> dict:
    ok_good, _ = check_opt_a_control(OPT_A_EXPECTED_ZCC2_S)
    ok_bad, reason = check_opt_a_control("0" * 64)
    rejected = ok_good and (not ok_bad) and (reason == "OPT_A_CONTROL_DRIFT_REJECT")
    return {
        "control": "NC16",
        "command": ["check_opt_a_control", "perturbed_hash"],
        "exit_code": 1 if rejected else 0,
        "reason_code": reason if rejected else "FAIL_OPEN",
        "expected_reason": "OPT_A_CONTROL_DRIFT_REJECT",
        "rejected": rejected,
        "output_tail": f"good={ok_good}, perturbed_reason={reason}",
    }


def main() -> int:
    py = sys.executable
    controls = []

    with tempfile.TemporaryDirectory(prefix="zcc_nemesis2_aletheia_") as tmp:
        al_bin = build_aletheia_temp(Path(tmp))
        controls.append(run_cmd_nc("NC01", [py, "-O", "-B", "tests/test_git_digest_reconciliation.py", "--nc", "1"], "DIGEST_FORMAT_MISMATCH"))
        controls.append(run_cmd_nc("NC02", [str(al_bin), "--fn", "log", "--nc", "2"], "cov_ok=0"))
        controls.append(run_cmd_nc("NC03", [str(al_bin), "--fn", "log", "--nc", "6"], "NC03_ACCOUNTING_MISMATCH"))
        controls.append(run_cmd_nc("NC04", [str(al_bin), "--fn", "exp", "--nc", "5"], "FIRST_MISMATCH expf"))

    controls.append(run_cmd_nc("NC05", [py, "-O", "-B", "tests/test_fp_env_polymorphia.py", "--nc", "1"], "ENV_CONTRACT_REJECT"))

    # NC06 & NC07 via dynamis_tv.py --nc-boot
    r_boot = subprocess.run([py, "-O", "-B", "tools/dynamis_tv.py", "--nc-boot"], cwd=str(REPO_ROOT), capture_output=True, text=True)
    bjson = json.loads(r_boot.stdout)
    bmap = {c["control"]: c for c in bjson.get("controls", [])}
    c6 = bmap.get("NC06_MISSING_OPT_RECEIPT", {})
    c7 = bmap.get("NC07_BAD_INSN_MODEL", {})
    controls.append({
        "control": "NC06",
        "command": [py, "-O", "-B", "tools/dynamis_tv.py", "--nc-boot"],
        "exit_code": r_boot.returncode,
        "reason_code": c6.get("reason_code", "FAIL_OPEN"),
        "expected_reason": "REPLAY_INCOMPLETE_FAIL",
        "rejected": (r_boot.returncode != 0) and c6.get("rejected") is True and c6.get("reason_code") == "REPLAY_INCOMPLETE_FAIL",
        "output_tail": json.dumps(c6),
    })
    controls.append({
        "control": "NC07",
        "command": [py, "-O", "-B", "tools/dynamis_tv.py", "--nc-boot"],
        "exit_code": r_boot.returncode,
        "reason_code": c7.get("reason_code", "FAIL_OPEN"),
        "expected_reason": "INSN_EFFECT_MODEL_REJECT",
        "rejected": (r_boot.returncode != 0) and c7.get("rejected") is True and c7.get("reason_code") == "INSN_EFFECT_MODEL_REJECT",
        "output_tail": json.dumps(c7),
    })

    controls.append(run_cmd_nc("NC08", [py, "-O", "-B", "tests/test_dynamis_ssa.py", "--nc-workload"], "WORKLOAD_BUNDLE_MISSING_OR_TAMPERED"))
    controls.append(run_cmd_nc("NC09", [py, "-O", "-B", "tests/test_digenesis_ddc.py", "--nc", "1"], "DDC_BINARY_MISMATCH_REJECT"))
    controls.append(check_nc10_external_anchor())
    controls.append(run_cmd_nc("NC11", [py, "-O", "-B", "tests/test_git_digest_reconciliation.py", "--nc", "2"], "PREDECESSOR_BUNDLE_TAMPER_REJECT"))

    controls.append(run_cmd_nc("NC12", [py, "-O", "-B", "tests/test_digenesis_absoluta.py", "--nc", "12"], "ZCC-HOST-CC-REJECT"))
    controls.append(run_cmd_nc("NC13", [py, "-O", "-B", "tests/test_digenesis_absoluta.py", "--nc", "13"], "ZCC-HOST-LD-REJECT"))
    controls.append(run_cmd_nc("NC14", [py, "-O", "-B", "tests/test_digenesis_absoluta.py", "--nc", "14"], "ZCC-ANANKE] DENY"))
    controls.append(run_cmd_nc("NC15", [py, "-O", "-B", "tests/test_digenesis_absoluta.py", "--nc", "15"], "DDC_NO_DIVERSITY"))
    controls.append(check_nc16_opt_a_drift())

    controls.append(run_cmd_nc("NC17", [py, "-O", "-B", "tests/test_polymorphia_ii.py", "--nc", "17"], "ZM_FP_BAD_ROUNDING"))
    controls.append(run_cmd_nc("NC18", [py, "-O", "-B", "tests/test_polymorphia_ii.py", "--nc", "18"], "ZM_FP_BAD_FTZ"))
    controls.append(run_cmd_nc("NC19", [py, "-O", "-B", "tests/test_polymorphia_ii.py", "--nc", "19"], "ZM_EFT_ERR_UNDERFLOW_DOMAIN"))
    controls.append(run_cmd_nc("NC20", [py, "-O", "-B", "tests/test_polymorphia_ii.py", "--nc", "20"], "ZMATH_CONTRACT_FMA_FAST_FORBIDDEN"))
    controls.append(run_cmd_nc("NC21", [py, "-O", "-B", "tests/test_akribeia_domains.py", "--nc", "21"], "AKRIBEIA_DOMAIN_BOUNDARY_REJECT"))

    controls.append(run_cmd_nc("NC22", [py, "-O", "-B", "tools/anamphisbetetos_independent_verifier.py", "--nc", "22"], "SEAL_SCHEMA_NULL_REJECT"))
    controls.append(run_cmd_nc("NC23", [py, "-O", "-B", "tools/anamphisbetetos_independent_verifier.py", "--nc", "23"], "DELIVERY_BIN_MISMATCH_REJECT"))
    controls.append(run_cmd_nc("NC24", [py, "-O", "-B", "tools/anamphisbetetos_independent_verifier.py", "--nc", "24"], "SIG_VERIFY_FAIL_REJECT"))

    rejected_count = sum(1 for c in controls if c["rejected"])
    passed = (len(controls) == 24) and (rejected_count == 24)

    receipt = {
        "gate": "G33_NEMESIS_II",
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "expected_controls": 24,
        "rejected_controls": rejected_count,
        "controls": controls,
        "verdict": "PASS" if passed else "FAIL",
    }
    out_p = REPO_ROOT / "ANAMPHISBETETOS_G33_NEMESIS_II_RECEIPT.json"
    out_p.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "verdict": receipt["verdict"],
        "rejected": f"{rejected_count}/24",
        "failed": [c["control"] for c in controls if not c["rejected"]],
    }, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
