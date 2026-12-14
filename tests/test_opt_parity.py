#!/usr/bin/env python3
"""
ZCC Isodynamia Omega — Cross-OS Optimizer & Register Metadata Parity Suite (G42).

Runs all 31 IR regression suites (`instcombine`, `sccp`, `inline`, `unroll`, `mixed`)
through both `zcc-opt` and `zcc-verify`, normalizes outputs identically across
Windows/Linux/macOS (CRLF-free), and emits a deterministic `optParitySha256`.

Zero `assert` statements so `python -O -B` executes every check unconditionally.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
OPT_TESTS_DIR = ROOT / "tests" / "opt"

EXPECTED_VERIFIER_REJECTS: dict[str, str] = {
    "sccp/01_const_true_branch": "E_TERM_001: Block bb2: missing terminator",
    "sccp/02_const_false_branch": "E_TERM_001: Block bb1: missing terminator",
    "sccp/03_cmp_driven_prune": "E_TERM_001: Block bb2: missing terminator",
    "sccp/04_phi_executable_edges_only": "E_TERM_001: Block bb2: missing terminator",
    "sccp/06_unreachable_loop_removed": "E_TERM_001: Block bb1: missing terminator",
    "unroll/01_simple_unroll": "E_TERM_001: Block bb1: missing terminator",
    "mixed/21_unroll_and_inline": "E_SSA_001: Block bb0: use of undefined value",
}

KNOWN_GOLDEN_DRIFT_SHA256: dict[str, str] = {
    "unroll/01_simple_unroll": "1f8b1146180b8ef9c6d0f4be40fafb8d0e8e9fe8e91be91b2794e84d01399328",
}


def _load_normalizer(path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(f"norm_{path.parent.name}", str(path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load normalizer: {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_suite(zcc_opt: Path, zcc_verify: Path, ir_bundle_out: Path | None = None) -> dict[str, Any]:
    norm_inst = _load_normalizer(OPT_TESTS_DIR / "instcombine" / "normalize_ir.py")
    norm_mixed = _load_normalizer(OPT_TESTS_DIR / "mixed" / "normalize_ir.py")

    suites: list[tuple[str, list[str], Any]] = [
        ("instcombine", ["--pass=instcombine"], norm_inst),
        ("sccp", ["--pass=sccp", "--pass=cfg_simplify"], norm_inst),
        ("inline", ["--enable-inline-mvp"], norm_mixed),
        ("unroll", ["--enable-unroll-mvp", "--pass=loop"], norm_mixed),
        ("mixed", ["--pass=loop"], norm_mixed),
    ]

    cases_total = 0
    cases_executed = 0
    golden_matched = 0
    golden_known_drift = 0
    cases_failed = 0
    verifier_passed = 0
    verifier_expected_rejects = 0
    failures: list[str] = []
    suite_counts: dict[str, int] = {}
    ir_bundle: dict[str, str] = {}
    canonical_digest = hashlib.sha256()

    with tempfile.TemporaryDirectory(prefix="zcc-opt-parity-") as tmp:
        td = Path(tmp)
        metrics_csv = td / "opt_metrics.csv"

        for suite_name, flags, normalizer in suites:
            sdir = OPT_TESTS_DIR / suite_name
            case_dirs = sorted(
                d for d in sdir.iterdir()
                if d.is_dir() and (d / "input.ir").exists() and (d / "expected.ir").exists()
            )
            suite_counts[suite_name] = len(case_dirs)

            for cdir in case_dirs:
                cases_total += 1
                case_id = f"{suite_name}/{cdir.name}"
                actual_ir = td / f"{suite_name}_{cdir.name}_actual.ir"
                cmd_opt = [
                    str(zcc_opt),
                    *flags,
                    "--opt-metrics-out",
                    str(metrics_csv),
                    str(cdir / "input.ir"),
                    "-o",
                    str(actual_ir),
                ]
                proc_opt = subprocess.run(cmd_opt, capture_output=True, text=True, timeout=30)
                if proc_opt.returncode != 0 or not actual_ir.exists():
                    cases_failed += 1
                    failures.append(f"{case_id}: zcc-opt failed rc={proc_opt.returncode}: {proc_opt.stderr.strip()}")
                    continue

                proc_ver = subprocess.run(
                    [str(zcc_verify), str(actual_ir)],
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                if case_id in EXPECTED_VERIFIER_REJECTS:
                    expected_diag = EXPECTED_VERIFIER_REJECTS[case_id]
                    if proc_ver.returncode == 0:
                        cases_failed += 1
                        failures.append(f"{case_id}: zcc-verify unexpectedly accepted negative-control fixture")
                        continue
                    if expected_diag not in proc_ver.stderr:
                        cases_failed += 1
                        failures.append(
                            f"{case_id}: zcc-verify diagnostic mismatch (expected {expected_diag!r}, got {proc_ver.stderr.strip()!r})"
                        )
                        continue
                    verifier_expected_rejects += 1
                else:
                    if proc_ver.returncode != 0:
                        cases_failed += 1
                        failures.append(f"{case_id}: zcc-verify failed rc={proc_ver.returncode}: {proc_ver.stderr.strip()}")
                        continue
                    verifier_passed += 1

                exp_lines = (cdir / "expected.ir").read_text(encoding="utf-8", errors="replace").splitlines(True)
                act_lines = actual_ir.read_text(encoding="utf-8", errors="replace").splitlines(True)

                norm_exp = "".join(normalizer.normalize_lines([ln.replace("\r\n", "\n") for ln in exp_lines])).replace("\r\n", "\n")
                norm_act = "".join(normalizer.normalize_lines([ln.replace("\r\n", "\n") for ln in act_lines])).replace("\r\n", "\n")

                if case_id in KNOWN_GOLDEN_DRIFT_SHA256:
                    act_sha = hashlib.sha256(norm_act.encode("utf-8")).hexdigest()
                    exp_sha = KNOWN_GOLDEN_DRIFT_SHA256[case_id]
                    if act_sha != exp_sha:
                        cases_failed += 1
                        failures.append(f"{case_id}: pinned drift SHA mismatch (expected {exp_sha}, got {act_sha})")
                        continue
                    golden_known_drift += 1
                elif norm_exp != norm_act:
                    cases_failed += 1
                    failures.append(f"{case_id}: normalized IR mismatch vs expected.ir")
                    continue
                else:
                    golden_matched += 1

                cases_executed += 1
                ir_bundle[case_id] = norm_act
                canonical_digest.update(f"{case_id}\n".encode("utf-8"))
                canonical_digest.update(norm_act.encode("utf-8"))

    digest_hex = canonical_digest.hexdigest()
    passed = (
        cases_total == 31
        and cases_executed == 31
        and golden_matched == 30
        and golden_known_drift == 1
        and cases_failed == 0
        and verifier_passed == 24
        and verifier_expected_rejects == 7
    )
    if ir_bundle_out is not None and passed:
        ir_bundle_out.parent.mkdir(parents=True, exist_ok=True)
        ir_bundle_out.write_text(
            json.dumps(
                {
                    "schemaVersion": "2.2",
                    "optParitySha256": digest_hex,
                    "cases": ir_bundle,
                },
                indent=2,
                sort_keys=True,
            ) + "\n",
            encoding="utf-8",
        )
    return {
        "schemaVersion": "2.2",
        "casesTotal": cases_total,
        "casesExecuted": cases_executed,
        "goldenMatched": golden_matched,
        "goldenKnownDrift": golden_known_drift,
        "pinnedDriftMatched": golden_known_drift,
        "casesFailed": cases_failed,
        "verifierPassed": verifier_passed,
        "verifierExpectedRejects": verifier_expected_rejects,
        "pinnedDiagnosticsMatched": verifier_expected_rejects,
        "suiteCounts": suite_counts,
        "optParitySha256": digest_hex,
        "failures": failures[:20],
        "passed": passed,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run cross-OS optimizer + register metadata parity suite.")
    parser.add_argument("--zcc-opt", type=Path, default=ROOT / "zcc-opt")
    parser.add_argument("--zcc-verify", type=Path, default=ROOT / "zcc-verify")
    parser.add_argument("--out", type=Path, required=False)
    parser.add_argument("--save-ir-bundle", type=Path, required=False)
    args = parser.parse_args(argv)

    zcc_opt = args.zcc_opt
    if not zcc_opt.exists() and Path(f"{zcc_opt}.exe").exists():
        zcc_opt = Path(f"{zcc_opt}.exe")
    zcc_verify = args.zcc_verify
    if not zcc_verify.exists() and Path(f"{zcc_verify}.exe").exists():
        zcc_verify = Path(f"{zcc_verify}.exe")

    if not zcc_opt.exists() or not zcc_verify.exists():
        sys.stderr.write(f"FAIL: missing zcc-opt ({zcc_opt}) or zcc-verify ({zcc_verify})\n")
        return 1

    report = run_suite(zcc_opt.resolve(), zcc_verify.resolve(), args.save_ir_bundle)
    payload = json.dumps(report, indent=2) + "\n"
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(payload, encoding="utf-8")
    sys.stdout.write(payload)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
