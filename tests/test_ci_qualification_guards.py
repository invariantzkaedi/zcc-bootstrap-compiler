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
    _fnv1a_u64_hex,
    classify_win64_probe,
    main as guards_main,
    reconcile_cross_os,
    validate_capability_receipt,
    verify_numerical_oracle,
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
        "pinnedDriftMatched": 1,
        "casesFailed": 0,
        "verifierPassed": 24,
        "verifierExpectedRejects": 7,
        "pinnedDiagnosticsMatched": 7,
        "optParitySha256": "c" * 64,
        "passed": True,
    }


def _sample_llp64() -> dict:
    return {
        "schemaVersion": SCHEMA_VERSION,
        "sizeofUint256": 32,
        "sizeofIrImm": 8,
        "immHex": "0x123456789abcdef0",
        "fnv1aH1": _fnv1a_u64_hex("ZKAEDI_ISODYNAMIA_OMEGA_2026"),
        "fnv1aH2": _fnv1a_u64_hex("uint256_limb_64bit_llp64_parity"),
        "signFlags": [1, 1, 0, 1],
        "vectors": {
            "carry1": "0000000000000000_0000000000000000_0000000000000001_0000000000000000",
            "carryAll": "8000000000000000_0000000000000000_0000000000000000_0000000000000000",
            "neg1": "ffffffffffffffff_ffffffffffffffff_ffffffffffffffff_ffffffffffffffff",
            "mul": "0000000000000003_0000000b3579be0c_9f353dfe2f195402_236d88fe5618cf00",
            "negVal": "ffffffffffffffff_eeddccbbaa998877_66554433221100ff_fefdfcfbfaf9f8f8",
            "sdivVal": "ffffffffffffffff_eeddccbbaa998877_66554433221100ff_fefdfcfbfaf9f8f8",
        },
        "outputSha256": "d" * 64,
        "passed": True,
    }


def _sample_g45(native: bool) -> dict:
    return {
        "schemaVersion": SCHEMA_VERSION,
        "functionsCovered": 20,
        "vectorsPerFunction": 500,
        "casesEvaluated": 10000,
        "mismatches": 0,
        "resultsSha256": "e" * 64,
        "wasmBytes": 3000,
        "wasmSha256": "f" * 64,
        "nativeZccMode": "sysv" if native else "none",
        "nativeZccCasesEvaluated": 10000 if native else 0,
        "nativeZccMismatches": 0,
        "nativeZccResultsSha256": ("e" * 64) if native else None,
        "passed": True,
    }


def _sample_g46(include_sqlite: bool) -> dict:
    return {
        "schemaVersion": SCHEMA_VERSION,
        "mode": "linux" if include_sqlite else "windows",
        "miniz310": {
            "exactMatch": True,
            "outputSha256": "9" * 64,
        },
        "sqlite345": {
            "upstreamVersion": "3.45.0",
            "upstreamZipSha256": "bde30d13ebdf84926ddd5e8b6df145be03a577a48fd075a087a5dd815bcdf740",
            "exactMatch": True,
            "outputSha256": "8" * 64,
        } if include_sqlite else None,
        "passed": True,
    }


def _sample_g49(os_name: str) -> dict:
    return {
        "schemaVersion": SCHEMA_VERSION,
        "os": os_name,
        "binary": "zcc.exe" if os_name == "windows-x86_64" else "zcc",
        "dependencies": ["KERNEL32.dll", "msvcrt.dll"] if os_name == "windows-x86_64" else ["libc.so.6"],
        "nonSystemDeps": [],
        "standaloneClean": True,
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
            "g45_differential_10k": "success",
            "g46_workloads": "success",
            "g49_standalone": "success",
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
        "g45Differential10k": _sample_g45(True),
        "g46Workloads": _sample_g46(True),
        "g49StandaloneAudit": _sample_g49("linux-x86_64"),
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
            "g45_differential_10k": "success",
            "g49_standalone": "success",
            "opt_parity": "success",
            "llp64_numerical": "success",
        },
        "wasm32_differential": {
            "functionsCovered": 12,
            "vectorsEvaluated": 80,
            "mismatches": 0,
            "passed": True,
        },
        "g45Differential10k": _sample_g45(False),
        "g49StandaloneAudit": _sample_g49("macos-arm64"),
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
            "g45_differential_10k": "success",
            "g46_workloads": "success",
            "g49_standalone": "success",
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
        "g45Differential10k": _sample_g45(True),
        "g46Workloads": _sample_g46(False),
        "g49StandaloneAudit": _sample_g49("windows-x86_64"),
        "optParity": _sample_opt_parity(),
        "llp64Numerical": _sample_llp64(),
        "win32Compat": {
            "testsPassed": 9,
            "testsFailed": 0,
            "subsystems": {
                "setenv_unsetenv": True,
                "shm_open_mmap": True,
                "anon_mmap": True,
                "mmap_prot_cow": True,
                "fmemopen_writeback": True,
                "open_memstream": True,
                "multithread_stress": True,
                "multiprocess_shm": True,
                "real_func_reg_info": True,
            },
            "passed": True,
        },
        "win64AbiPe": {
            "vectorsEvaluated": 42,
            "mismatches": 0,
            "fpAbiPassed": True,
            "structAbiPassed": True,
            "calleeSavedPassed": True,
            "directPeHeaderValid": True,
            "directPeExecuted": True,
            "directPeExitCodes": [42, 73],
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

    # NC-08 / PC-08: Phase II G55 numerical oracle, G57 direct PE exec, G58 cross-OS reconcile
    bad_num = _sample_llp64()
    bad_num["fnv1aH1"] = "0x99d163c2160cb6dc"  # old nonstandard offset basis (ISO-07)
    ok_num, _ = verify_numerical_oracle(bad_num)
    _check(not ok_num, "NC-08a nonstandard FNV-1a hash must fail G55 oracle")

    bad_mul = _sample_llp64()
    bad_mul["vectors"]["mul"] = "0000000000000003_0000000b3579be0c_9f353dfe2f195402_236d88fe5618cf01"
    ok_mul, _ = verify_numerical_oracle(bad_mul)
    _check(not ok_mul, "NC-08b 1-bit corrupted 256-bit mul vector must fail G55 oracle")

    bad_pe = _sample_windows_full_pass_receipt()
    bad_pe["win64AbiPe"]["directPeExecuted"] = False
    ok_pe, _ = validate_capability_receipt(bad_pe, "windows-x86_64")
    _check(not ok_pe, "NC-08c win64AbiPe without direct PE execution must fail G57")

    # CLI end-to-end check + cross-OS reconciliation positive & negative controls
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

        ldir, mdir, wdir = td / "lin", td / "mac", td / "win_dir"
        ldir.mkdir(); mdir.mkdir(); wdir.mkdir()
        (ldir / "linux_capability.json").write_text(json.dumps(_sample_linux_receipt()), encoding="utf-8")
        (mdir / "macos_capability.json").write_text(json.dumps(_sample_macos_receipt()), encoding="utf-8")
        wfull = _sample_windows_full_pass_receipt()
        wfull["commit"] = _sample_linux_receipt()["commit"]
        (wdir / "windows_capability.json").write_text(json.dumps(wfull), encoding="utf-8")
        fake_wasm = b"\x00asm\x01\x00\x00\x00test"
        fake_ir = {"schemaVersion": SCHEMA_VERSION, "optParitySha256": "c" * 64, "cases": {f"k{i}": f"v{i}" for i in range(31)}}
        for d, prefix in ((ldir, "linux"), (mdir, "macos"), (wdir, "windows")):
            (d / f"{prefix}_suite.wasm").write_bytes(fake_wasm)
            (d / f"{prefix}_g45_10k.wasm").write_bytes(fake_wasm + b"g45")
            (d / f"{prefix}_opt_ir_bundle.json").write_text(json.dumps(fake_ir), encoding="utf-8")

        ok_rec, rec_rep = reconcile_cross_os(ldir, mdir, wdir)
        _check(ok_rec and rec_rep["overallVerdict"] == "PASS", f"PC-08 cross-OS reconcile failed: {rec_rep}")

        # Negative control: 1-byte WASM drift on Windows
        (wdir / "windows_suite.wasm").write_bytes(b"\x00asm\x01\x00\x00\x01test")
        ok_rec_bad, _ = reconcile_cross_os(ldir, mdir, wdir)
        _check(not ok_rec_bad, "NC-08d 1-byte WASM drift must fail cross-OS reconciliation")

        # Negative control: G45 < 10000 cases + G49 non-system DLL
        bad_g45 = _sample_linux_receipt()
        bad_g45["g45Differential10k"]["casesEvaluated"] = 9999
        ok_g45, _ = validate_capability_receipt(bad_g45, "linux-x86_64")
        _check(not ok_g45, "NC-09a G45 under-coverage must fail")

        bad_g49 = _sample_windows_full_pass_receipt()
        bad_g49["g49StandaloneAudit"]["nonSystemDeps"] = ["libgcc_s_seh-1.dll"]
        ok_g49, _ = validate_capability_receipt(bad_g49, "windows-x86_64")
        _check(not ok_g49, "NC-09b non-system Windows DLL dependency must fail G49")

        # PC-10 / NC-10: HENOSIS WASI, Win64 sovereign + 5 workloads, and physical ARM64 reconciliation
        (wdir / "windows_suite.wasm").write_bytes(fake_wasm)
        wl_keys = ("lua546", "sqlite345", "quickjs2024", "micropython124", "doom110")
        hwasi = {
            "schemaVersion": "1.0",
            "mode": "wasi",
            "wasiSelfhost": {
                "zccWasmSha256": "1" * 64,
                "zcc2WasmSha256": "1" * 64,
                "zcc3WasmSha256": "1" * 64,
                "stage2EqStage3": True,
                "verdict": "PASS",
            },
            "workloads": {
                k: {"wasmSha256": "2" * 64, "v8Valid": True, "zeroEnvImports": True, "verdict": "PASS"}
                for k in wl_keys
            },
            "verdict": "PASS",
        }
        hwin64 = {
            "schemaVersion": "1.0",
            "mode": "win64",
            "win64Selfhost": {
                "stage1Sha256": "3" * 64,
                "stage2Sha256": "3" * 64,
                "stage3Sha256": "3" * 64,
                "stage2EqStage3": True,
                "fcBNoDifferences": True,
                "verdict": "PASS",
            },
            "workloads": {
                k: {"hostSeedSha256": "4" * 64, "stage3Sha256": "4" * 64, "hostEqStage3": True, "verdict": "PASS"}
                for k in wl_keys
            },
            "verdict": "PASS",
        }
        arm_dir = td / "arm64_dir"
        arm_dir.mkdir()
        arm_rec = {
            "os": "linux-arm64",
            "commit": _sample_linux_receipt()["commit"],
            "machine": "aarch64",
            "execution_mode": "NATIVE_LINUX_ARM64",
            "cases": [{"name": f"t{i}", "arm64_asm_sha256": "5" * 64, "parity_match": True} for i in range(5)],
            "failures": [],
            "verdict": "PASS",
        }
        (arm_dir / "linux_arm64_capability.json").write_text(json.dumps(arm_rec), encoding="utf-8")
        (ldir / "henosis_wasi_receipt.json").write_text(json.dumps(hwasi), encoding="utf-8")
        (wdir / "henosis_win64_receipt.json").write_text(json.dumps(hwin64), encoding="utf-8")

        lin_hen = _sample_linux_receipt()
        lin_hen["stepOutcomes"]["henosis_compiler_gates"] = "success"
        lin_hen["stepOutcomes"]["henosis_wasi"] = "success"
        lin_hen["henosisWasi"] = hwasi
        ok_lh, errs_lh = validate_capability_receipt(lin_hen, "linux-x86_64")
        _check(ok_lh and not errs_lh, f"PC-10a linux HENOSIS receipt failed: {errs_lh}")

        win_hen = _sample_windows_full_pass_receipt()
        win_hen["commit"] = lin_hen["commit"]
        win_hen["stepOutcomes"]["henosis_win64"] = "success"
        win_hen["henosisWin64"] = hwin64
        ok_wh, errs_wh = validate_capability_receipt(win_hen, "windows-x86_64")
        _check(ok_wh and not errs_wh, f"PC-10b windows HENOSIS receipt failed: {errs_wh}")

        ok_4os, rep_4os = reconcile_cross_os(ldir, mdir, wdir, arm_dir)
        _check(
            ok_4os and rep_4os["linuxArm64Verified"] and rep_4os["henosisWasiVerified"] and rep_4os["henosisWin64Verified"],
            f"PC-10c 4-OS HENOSIS reconcile failed: {rep_4os}",
        )

        # Negative controls: Win64 stage mismatch + ARM64 failure
        bad_win_hen = json.loads(json.dumps(win_hen))
        bad_win_hen["henosisWin64"]["workloads"]["doom110"]["hostEqStage3"] = False
        ok_bad_wh, _ = validate_capability_receipt(bad_win_hen, "windows-x86_64")
        _check(not ok_bad_wh, "NC-10a Win64 hostEqStage3=False must fail receipt validation")

        bad_arm = json.loads(json.dumps(arm_rec))
        bad_arm["machine"] = "x86_64"
        (arm_dir / "linux_arm64_capability.json").write_text(json.dumps(bad_arm), encoding="utf-8")
        ok_bad_arm, _ = reconcile_cross_os(ldir, mdir, wdir, arm_dir)
        _check(not ok_bad_arm, "NC-10b ARM64 receipt claiming x86_64 must fail 4-OS reconciliation")

    print("PASS: 22/22 CI qualification guard positive and negative controls verified (-O -B safe)")


if __name__ == "__main__":
    run_all()
