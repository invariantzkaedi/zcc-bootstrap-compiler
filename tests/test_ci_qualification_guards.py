#!/usr/bin/env python3
"""
Negative & Positive Control Suite for `tools/ci_qualification_guards.py`.

Zero `assert` statements so `python -O -B` executes every check unconditionally.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from ci_qualification_guards import (  # noqa: E402
    SCHEMA_VERSION,
    classify_win64_probe,
    main as guards_main,
    validate_capability_receipt,
)


def _check(cond: bool, msg: str) -> None:
    if not cond:
        raise RuntimeError(f"GUARD TEST FAILED: {msg}")


def _sample_opt_parity() -> dict:
    return {
        "schemaVersion": SCHEMA_VERSION,
        "casesTotal": 31,
        "casesExecuted": 31,
        "goldenMatched": 30,
        "goldenKnownDrift": 1,
        "casesFailed": 0,
        "verifierPassed": 24,
        "verifierExpectedRejects": 7,
        "optParitySha256": "c" * 64,
        "passed": True,
    }


def _sample_llp64() -> dict:
    return {
        "schemaVersion": SCHEMA_VERSION,
        "sizeofUint256": 32,
        "sizeofIrImm": 8,
        "outputSha256": "d" * 64,
        "passed": True,
    }


def _sample_linux_receipt() -> dict:
    h = "a" * 64
    return {
        "schemaVersion": SCHEMA_VERSION,
        "os": "linux-x86_64",
        "commit": "49f5c1467f2578af0a14d3f90417e17134ebc908",
        "timestampUtc": "2026-12-13T17:00:00Z",
        "runnerInventory": {
            "os": "Linux",
            "arch": "x86_64",
            "runnerName": "ubuntu-24.04",
            "toolchain": "gcc 13.3 + clang",
        },
        "stepOutcomes": {
            "strict_build": "success",
            "self_host": "success",
            "differential_oracle": "success",
            "argon4": "success",
            "wasm32_differential": "success",
            "opt_parity": "success",
            "llp64_numerical": "success",
        },
        "selfHosting": {
            "zcc2_s_sha256": h,
            "zcc3_s_sha256": h,
            "zcc2_bin_sha256": h,
            "zcc3_bin_sha256": h,
        },
        "wasm32_differential": {
            "functionsCovered": 12,
            "vectorsEvaluated": 80,
            "mismatches": 0,
            "passed": True,
        },
        "optParity": _sample_opt_parity(),
        "llp64Numerical": _sample_llp64(),
        "overallVerdict": "PASS",
    }


def _sample_macos_receipt() -> dict:
    return {
        "schemaVersion": SCHEMA_VERSION,
        "os": "macos-arm64",
        "commit": "49f5c1467f2578af0a14d3f90417e17134ebc908",
        "timestampUtc": "2026-12-13T17:00:00Z",
        "runnerInventory": {
            "os": "Darwin",
            "arch": "arm64",
            "runnerName": "macos-15",
            "toolchain": "Apple clang + node 22",
        },
        "stepOutcomes": {
            "zcc_opt": "success",
            "zcc_verify": "success",
            "zcc": "success",
            "wasm32_differential": "success",
            "opt_parity": "success",
            "llp64_numerical": "success",
        },
        "wasm32_differential": {
            "functionsCovered": 12,
            "vectorsEvaluated": 80,
            "mismatches": 0,
            "passed": True,
        },
        "optParity": _sample_opt_parity(),
        "llp64Numerical": _sample_llp64(),
        "overallVerdict": "PASS",
    }


def _sample_windows_receipt() -> dict:
    return {
        "schemaVersion": SCHEMA_VERSION,
        "os": "windows-x86_64",
        "commit": "49f5c1467f2578af0a14d3f90417e17134ebc908",
        "timestampUtc": "2026-12-13T17:00:00Z",
        "runnerInventory": {
            "os": "Windows",
            "arch": "x86_64",
            "runnerName": "windows-2022-msys2-ucrt64",
            "toolchain": "gcc 15.2 + python 3",
        },
        "stepOutcomes": {
            "zcc_opt": "success",
            "zcc_verify": "success",
            "python_qualification": "success",
            "tripwire_guard": "success",
            "opt_parity": "success",
            "llp64_numerical": "success",
        },
        "zcc_monolithic_probe": {
            "classification": "BLOCKED_POSIX_DEPENDENCY",
            "allowPass": True,
            "tripwireViolated": False,
            "posixErrorCount": 2,
            "additionalWin64ErrorCount": 0,
        },
        "optParity": _sample_opt_parity(),
        "llp64Numerical": _sample_llp64(),
        "overallVerdict": "QUALIFIED_PARTIAL_SUPPORT",
    }


def _sample_windows_full_pass_receipt() -> dict:
    return {
        "schemaVersion": SCHEMA_VERSION,
        "os": "windows-x86_64",
        "commit": "092ae4b03c0131a0d46ef285fb069fd568c62df5",
        "timestampUtc": "2026-12-14T01:30:00Z",
        "runnerInventory": {
            "os": "Windows",
            "arch": "AMD64",
            "runnerName": "windows-2025-msys2-ucrt64",
            "toolchain": "gcc 16.2.0",
        },
        "stepOutcomes": {
            "guard_tests": "success",
            "tripwire_guard": "success",
            "zcc_opt": "success",
            "zcc_verify": "success",
            "python_qualification": "success",
            "wasm32_differential": "success",
            "opt_parity": "success",
            "llp64_numerical": "success",
            "win32_compat": "success",
            "win64_abi_pe": "success",
        },
        "zcc_monolithic_probe": {
            "classification": "PASS_STRICT_WARNINGS_1",
            "allowPass": True,
            "tripwireViolated": False,
            "posixErrorCount": 0,
            "additionalWin64ErrorCount": 0,
        },
        "wasm32_differential": {
            "functionsCovered": 12,
            "vectorsEvaluated": 96,
            "mismatches": 0,
            "passed": True,
        },
        "optParity": _sample_opt_parity(),
        "llp64Numerical": _sample_llp64(),
        "win32Compat": {
            "testsPassed": 6,
            "testsFailed": 0,
            "passed": True,
        },
        "win64AbiPe": {
            "vectorsEvaluated": 24,
            "mismatches": 0,
            "directPeHeaderValid": True,
            "passed": True,
        },
        "overallVerdict": "PASS",
    }


def run_all() -> None:
    # NC-01: Prose/comments mentioning mmap or sys/mman.h + genuine Win64 regression MUST NOT mask regression as POSIX block
    log_prose_plus_regression = (
        "/* Note: on Linux we would use mmap and sys/mman.h here */\n"
        "src/ir.c:42:10: warning: comment mentions fork() [-Wcomment]\n"
        "src/codegen.c:108:5: error: conflicting types for 'emit_insn'\n"
    )
    res1 = classify_win64_probe(log_prose_plus_regression, rc=2, tripwire_ok=True)
    _check(res1["classification"] == "UNEXPECTED_REGRESSION", f"NC-01 expected UNEXPECTED_REGRESSION, got {res1}")
    _check(res1["allowPass"] is False, "NC-01 must disallow pass")
    _check(res1["posixErrorCount"] == 0, f"NC-01 expected 0 posixErrorCount, got {res1['posixErrorCount']}")
    _check(res1["additionalWin64ErrorCount"] == 1, "NC-01 expected 1 non-POSIX error line")

    # NC-02: Integrity tripwire takes strict precedence even when POSIX error lines are present and rc==0
    log_tripwire_and_posix = (
        "src/evm/jit.c:4:10: fatal error: sys/mman.h: No such file or directory\n"
        "ERROR: zcc.c does not match amalgamated units!\n"
    )
    res2 = classify_win64_probe(log_tripwire_and_posix, rc=2, tripwire_ok=True)
    _check(res2["classification"] == "TRIPWIRE_MISMATCH", f"NC-02 expected TRIPWIRE_MISMATCH, got {res2}")
    _check(res2["allowPass"] is False, "NC-02 tripwire mismatch must fail")

    res2b = classify_win64_probe("clean log", rc=0, tripwire_ok=False)
    _check(res2b["classification"] == "TRIPWIRE_MISMATCH", "NC-02b explicit tripwire_ok=False must fail even on rc=0")
    _check(res2b["allowPass"] is False, "NC-02b allowPass must be False")

    # NC-03: Empty diagnostic log with non-zero exit -> UNKNOWN_MISSING_EVIDENCE (fail)
    res3 = classify_win64_probe("   \n\t", rc=2, tripwire_ok=True)
    _check(res3["classification"] == "UNKNOWN_MISSING_EVIDENCE", f"NC-03 got {res3}")
    _check(res3["allowPass"] is False, "NC-03 must fail")

    # NC-04: Genuine POSIX errors + unapproved non-POSIX error -> MUST fail as UNEXPECTED_REGRESSION (AK-01 closure)
    log_posix_plus_unapproved = (
        "src/evm/jit.c:4:10: fatal error: sys/mman.h: No such file or directory\n"
        "src/evm/ipc_bridge.c:26:5: error: implicit declaration of function 'mkfifo'\n"
        "src/ir_ssa.c:90:12: error: cast from pointer to integer [-Werror=int-to-pointer-cast]\n"
    )
    res4_fail = classify_win64_probe(log_posix_plus_unapproved, rc=2, tripwire_ok=True)
    _check(res4_fail["classification"] == "UNEXPECTED_REGRESSION", f"NC-04 got {res4_fail}")
    _check(res4_fail["allowPass"] is False, "NC-04 unapproved non-POSIX errors must disallow pass even with POSIX errors")
    _check(res4_fail["posixErrorCount"] == 2, f"NC-04 expected 2 POSIX errors, got {res4_fail['posixErrorCount']}")
    _check(res4_fail["additionalWin64ErrorCount"] == 1, "NC-04 must surface additional Win64 error")

    # PC-04: Pure POSIX blocker only (0 unapproved Win64 errors) -> BLOCKED_POSIX_DEPENDENCY
    log_pure_posix = (
        "src/evm/jit.c:4:10: fatal error: sys/mman.h: No such file or directory\n"
        "src/evm/ipc_bridge.c:26:5: error: implicit declaration of function 'mkfifo'\n"
    )
    res4 = classify_win64_probe(log_pure_posix, rc=2, tripwire_ok=True)
    _check(res4["classification"] == "BLOCKED_POSIX_DEPENDENCY", f"PC-04 got {res4}")
    _check(res4["allowPass"] is True, "PC-04 pure POSIX blocker allows qualified partial pass")

    # PC-05: Clean Win64 monolithic build
    res5 = classify_win64_probe("gcc -O2 zcc.c -o zcc.exe\nBuild succeeded.\n", rc=0, tripwire_ok=True)
    _check(res5["classification"] == "PASS_STRICT_WARNINGS_1", f"PC-05 got {res5}")
    _check(res5["allowPass"] is True, "PC-05 must allow pass")

    # NC-06 / PC-06 / PC-07 / NC-07: Receipt schema validation negative & positive controls
    for os_name, builder in (
        ("linux-x86_64", _sample_linux_receipt),
        ("macos-arm64", _sample_macos_receipt),
        ("windows-x86_64", _sample_windows_receipt),
        ("windows-x86_64", _sample_windows_full_pass_receipt),
    ):
        ok, errs = validate_capability_receipt(builder(), os_name)
        _check(ok and len(errs) == 0, f"PC-06/07 valid {os_name} receipt rejected: {errs}")

    bad_win_full = _sample_windows_full_pass_receipt()
    bad_win_full["wasm32_differential"]["mismatches"] = 1
    ok_wf, _ = validate_capability_receipt(bad_win_full, "windows-x86_64")
    _check(not ok_wf, "NC-07 windows PASS_STRICT_WARNINGS_1 with WASM mismatch must fail")

    bad_linux = _sample_linux_receipt()
    bad_linux["selfHosting"]["zcc3_bin_sha256"] = "b" * 64
    ok_l, _ = validate_capability_receipt(bad_linux, "linux-x86_64")
    _check(not ok_l, "NC-06a mismatched zcc2/zcc3 sha256 must fail receipt validation")

    bad_macos = _sample_macos_receipt()
    bad_macos["wasm32_differential"]["vectorsEvaluated"] = 2
    ok_m, _ = validate_capability_receipt(bad_macos, "macos-arm64")
    _check(not ok_m, "NC-06b under-tested macOS WASM32 (< 60 vectors) must fail receipt validation")

    bad_win = _sample_windows_receipt()
    bad_win["zcc_monolithic_probe"]["classification"] = "TRIPWIRE_MISMATCH"
    bad_win["zcc_monolithic_probe"]["allowPass"] = False
    ok_w, _ = validate_capability_receipt(bad_win, "windows-x86_64")
    _check(not ok_w, "NC-06c windows TRIPWIRE_MISMATCH receipt must fail receipt validation")

    # CLI end-to-end check on temp directory
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        rfile = td / "win.json"
        rfile.write_text(json.dumps(_sample_windows_receipt()), encoding="utf-8")
        cli_ok = guards_main(["validate-receipt", "--receipt", str(rfile), "--os", "windows-x86_64"])
        _check(cli_ok == 0, f"CLI validate-receipt positive control exited {cli_ok}")

        rfile_bad = td / "macos_bad.json"
        rfile_bad.write_text(json.dumps(bad_macos), encoding="utf-8")
        cli_bad = guards_main(["validate-receipt", "--receipt", str(rfile_bad), "--os", "macos-arm64"])
        _check(cli_bad != 0, "CLI validate-receipt negative control must exit non-zero")

    print("PASS: 11/11 CI qualification guard positive and negative controls verified (-O -B safe)")


if __name__ == "__main__":
    run_all()
