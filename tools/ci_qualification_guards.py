#!/usr/bin/env python3
"""
ZCC Akribeia Omega — Fail-Closed CI Qualification Guards (AK-01, AK-02, AK-03).

Zero `assert` statements so `python -O -B` never elides checks.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "2.3"

WIN_SYSTEM_DLLS = frozenset({
    "kernel32.dll",
    "ucrtbase.dll",
    "msvcrt.dll",
    "ws2_32.dll",
    "advapi32.dll",
    "user32.dll",
    "gdi32.dll",
    "ntdll.dll",
    "bcrypt.dll",
    "crypt32.dll",
    "shell32.dll",
    "ole32.dll",
})

TRIPWIRE_PATTERNS = (
    re.compile(r"ERROR:\s*zcc\.c does not match", re.IGNORECASE),
    re.compile(r"amalgamation drift", re.IGNORECASE),
    re.compile(r"sha256.*mismatch", re.IGNORECASE),
)

COMPILER_ERROR_LINE_RE = re.compile(
    r"(?::\d+(?::\d+)?:\s*(?:fatal\s+)?error:|undefined reference to\s+|collect2:\s*error:|ld(?:\.exe)?:\s*.*error:)",
    re.IGNORECASE,
)

POSIX_BLOCKER_PATTERNS = (
    re.compile(r"sys/mman\.h"),
    re.compile(r"sys/socket\.h"),
    re.compile(r"arpa/inet\.h"),
    re.compile(r"sys/wait\.h"),
    re.compile(r"dlfcn\.h"),
    re.compile(r"\bmkfifo\b"),
    re.compile(r"\bshm_open\b"),
    re.compile(r"\bmmap\b"),
    re.compile(r"\bsetenv\b"),
    re.compile(r"\bunsetenv\b"),
    re.compile(r"\bfork\b"),
    re.compile(r"\bpipe\b"),
)

ALLOWED_WIN64_PASS_CLASSIFICATIONS = (
    "PASS_STRICT_WARNINGS_1",
    "BLOCKED_POSIX_DEPENDENCY",
)

HEX64_RE = re.compile(r"^[0-9a-f]{64}$")


def classify_win64_probe(
    log_text: str,
    rc: int | None,
    tripwire_ok: bool | None = None,
    approved_additional_errors: int = 0,
) -> dict[str, Any]:
    """
    Classify the Windows monolithic `make zcc STRICT_WARNINGS=1` probe log fail-closed.

    Strict precedence:
      1. TRIPWIRE_MISMATCH (if tripwire_ok is False or tripwire signature in log) -> FAIL
      2. UNKNOWN_MISSING_EVIDENCE (if rc is None or (rc != 0 and empty log)) -> FAIL
      3. PASS_STRICT_WARNINGS_1 (if rc == 0 and 0 genuine compiler/linker error lines) -> PASS
      4. Extract ONLY genuine compiler/linker error lines (ignoring comments/prose/warnings):
         - partition into `posixErrorLines` vs `additionalWin64ErrorLines`
         - if >= 1 POSIX error line and `len(additional_win64_error_lines) <= approved_additional_errors`
           -> BLOCKED_POSIX_DEPENDENCY (qualified partial support)
         - if >= 1 POSIX error line and `len(additional_win64_error_lines) > approved_additional_errors`
           -> UNEXPECTED_REGRESSION -> FAIL (unapproved non-POSIX errors must not hide behind POSIX blocks!)
         - if 0 POSIX error lines and >= 1 compiler/linker error lines -> UNEXPECTED_REGRESSION -> FAIL
         - if rc != 0 and 0 genuine compiler/linker error lines -> UNKNOWN_MISSING_EVIDENCE -> FAIL
    """
    text = log_text or ""
    lines = text.splitlines()

    tripwire_lines = [
        line.strip()
        for line in lines
        if any(pat.search(line) for pat in TRIPWIRE_PATTERNS)
    ]
    tripwire_violated = (tripwire_ok is False) or (len(tripwire_lines) > 0)

    error_lines = [
        line.strip()
        for line in lines
        if COMPILER_ERROR_LINE_RE.search(line)
    ]

    posix_error_lines: list[str] = []
    additional_win64_error_lines: list[str] = []
    for line in error_lines:
        if any(pat.search(line) for pat in POSIX_BLOCKER_PATTERNS):
            posix_error_lines.append(line)
        else:
            additional_win64_error_lines.append(line)

    base: dict[str, Any] = {
        "schemaVersion": SCHEMA_VERSION,
        "exitCode": rc,
        "tripwireViolated": tripwire_violated,
        "tripwireLines": tripwire_lines[:20],
        "fatalErrorCount": len(error_lines),
        "posixErrorCount": len(posix_error_lines),
        "additionalWin64ErrorCount": len(additional_win64_error_lines),
        "posixErrorLines": posix_error_lines[:50],
        "additionalWin64ErrorLines": additional_win64_error_lines[:50],
    }

    if tripwire_violated:
        base["classification"] = "TRIPWIRE_MISMATCH"
        base["allowPass"] = False
        base["reason"] = "Amalgamation integrity tripwire failed (strict precedence over POSIX classification)."
        return base

    if rc is None:
        base["classification"] = "UNKNOWN_MISSING_EVIDENCE"
        base["allowPass"] = False
        base["reason"] = "Missing Windows monolithic probe exit code."
        return base

    if rc == 0 and len(error_lines) == 0:
        base["classification"] = "PASS_STRICT_WARNINGS_1"
        base["allowPass"] = True
        base["reason"] = "Monolithic Win64 ZCC probe compiled with zero errors under STRICT_WARNINGS=1."
        return base

    if not text.strip():
        base["classification"] = "UNKNOWN_MISSING_EVIDENCE"
        base["allowPass"] = False
        base["reason"] = f"Probe exited with code {rc} and empty diagnostic log."
        return base

    if len(posix_error_lines) > 0:
        if len(additional_win64_error_lines) > approved_additional_errors:
            base["classification"] = "UNEXPECTED_REGRESSION"
            base["allowPass"] = False
            base["reason"] = (
                f"Detected {len(additional_win64_error_lines)} unapproved non-POSIX Win64/LLP64 error(s) "
                f"(allowed={approved_additional_errors}) alongside {len(posix_error_lines)} POSIX error(s)."
            )
            return base
        base["classification"] = "BLOCKED_POSIX_DEPENDENCY"
        base["allowPass"] = True
        if len(additional_win64_error_lines) > 0:
            base["reason"] = (
                f"Blocked by {len(posix_error_lines)} genuine POSIX compiler/linker error(s); "
                f"{len(additional_win64_error_lines)} baseline-approved Win64/LLP64 error(s) also surfaced."
            )
        else:
            base["reason"] = f"Blocked by {len(posix_error_lines)} genuine POSIX compiler/linker error(s)."
        return base

    if len(additional_win64_error_lines) > 0:
        base["classification"] = "UNEXPECTED_REGRESSION"
        base["allowPass"] = False
        base["reason"] = (
            f"Probe failed with {len(additional_win64_error_lines)} non-POSIX compiler/linker error(s) "
            "and 0 POSIX blocker errors."
        )
        return base

    base["classification"] = "UNKNOWN_MISSING_EVIDENCE"
    base["allowPass"] = False
    base["reason"] = (
        f"Probe failed with exit code {rc}, but zero compiler/linker error lines matched."
    )
    return base


def _is_hex64(value: Any) -> bool:
    return isinstance(value, str) and bool(HEX64_RE.match(value))


def _require_non_empty_str(obj: dict[str, Any], key: str, prefix: str, errors: list[str]) -> None:
    val = obj.get(key)
    if not isinstance(val, str) or not val.strip():
        errors.append(f"{prefix}.{key} must be a non-empty string")


def _validate_wasm32_diff(diff: Any, prefix: str, errors: list[str]) -> None:
    if not isinstance(diff, dict):
        errors.append(f"{prefix} must be an object")
        return
    vectors = diff.get("vectorsEvaluated")
    mismatches = diff.get("mismatches")
    passed = diff.get("passed")
    functions = diff.get("functionsCovered")
    if not isinstance(vectors, int) or vectors < 60:
        errors.append(f"{prefix}.vectorsEvaluated must be an integer >= 60 (got {vectors!r})")
    if not isinstance(mismatches, int) or mismatches != 0:
        errors.append(f"{prefix}.mismatches must be 0 (got {mismatches!r})")
    if passed is not True:
        errors.append(f"{prefix}.passed must be true (got {passed!r})")
    if not isinstance(functions, int) or functions < 10:
        errors.append(f"{prefix}.functionsCovered must be an integer >= 10 (got {functions!r})")


def _validate_opt_parity(opt: Any, prefix: str, errors: list[str]) -> None:
    if not isinstance(opt, dict):
        errors.append(f"{prefix} must be an object")
        return
    if opt.get("casesTotal") != 31:
        errors.append(f"{prefix}.casesTotal must be 31 (got {opt.get('casesTotal')!r})")
    if opt.get("casesExecuted") != 31:
        errors.append(f"{prefix}.casesExecuted must be 31 (got {opt.get('casesExecuted')!r})")
    if opt.get("goldenMatched") != 30:
        errors.append(f"{prefix}.goldenMatched must be 30 (got {opt.get('goldenMatched')!r})")
    if opt.get("goldenKnownDrift") != 1:
        errors.append(f"{prefix}.goldenKnownDrift must be 1 (got {opt.get('goldenKnownDrift')!r})")
    if opt.get("pinnedDriftMatched") != 1:
        errors.append(f"{prefix}.pinnedDriftMatched must be 1 (got {opt.get('pinnedDriftMatched')!r})")
    if opt.get("casesFailed") != 0:
        errors.append(f"{prefix}.casesFailed must be 0 (got {opt.get('casesFailed')!r})")
    if opt.get("verifierPassed") != 24:
        errors.append(f"{prefix}.verifierPassed must be 24 (got {opt.get('verifierPassed')!r})")
    if opt.get("verifierExpectedRejects") != 7:
        errors.append(f"{prefix}.verifierExpectedRejects must be 7 (got {opt.get('verifierExpectedRejects')!r})")
    if opt.get("pinnedDiagnosticsMatched") != 7:
        errors.append(
            f"{prefix}.pinnedDiagnosticsMatched must be 7 (got {opt.get('pinnedDiagnosticsMatched')!r})"
        )
    if not _is_hex64(opt.get("optParitySha256")):
        errors.append(f"{prefix}.optParitySha256 must be a 64-char sha256 hex digest")
    if opt.get("passed") is not True:
        errors.append(f"{prefix}.passed must be true (got {opt.get('passed')!r})")


def _fnv1a_u64_hex(text: str) -> str:
    h = 14695981039346656037
    prime = 1099511628211
    mask = 0xFFFFFFFFFFFFFFFF
    for byte in text.encode("ascii"):
        h = ((h ^ byte) * prime) & mask
    return f"0x{h:016x}"


def _fmt_u256_limbs(val: int) -> str:
    v = val & ((1 << 256) - 1)
    mask64 = 0xFFFFFFFFFFFFFFFF
    limbs = [(v >> (64 * i)) & mask64 for i in (3, 2, 1, 0)]
    return "_".join(f"{limb:016x}" for limb in limbs)


def verify_numerical_oracle(num: Any, prefix: str = "llp64Numerical") -> tuple[bool, list[str]]:
    errors: list[str] = []
    if not isinstance(num, dict):
        return False, [f"{prefix} must be an object"]

    mask256 = (1 << 256) - 1
    if num.get("immHex") != "0x123456789abcdef0":
        errors.append(f"{prefix}.immHex mismatch (got {num.get('immHex')!r})")
    if num.get("signFlags") != [1, 1, 0, 1]:
        errors.append(f"{prefix}.signFlags mismatch (got {num.get('signFlags')!r})")

    exp_h1 = _fnv1a_u64_hex("ZKAEDI_ISODYNAMIA_OMEGA_2026")
    exp_h2 = _fnv1a_u64_hex("uint256_limb_64bit_llp64_parity")
    if num.get("fnv1aH1") != exp_h1:
        errors.append(f"{prefix}.fnv1aH1 expected {exp_h1}, got {num.get('fnv1aH1')!r}")
    if num.get("fnv1aH2") != exp_h2:
        errors.append(f"{prefix}.fnv1aH2 expected {exp_h2}, got {num.get('fnv1aH2')!r}")

    vecs = num.get("vectors")
    if not isinstance(vecs, dict):
        errors.append(f"{prefix}.vectors must be an object")
        return len(errors) == 0, errors

    a1 = 0xFFFFFFFFFFFFFFFF
    b1 = 1
    a2 = (0x7FFFFFFFFFFFFFFF << 192) | (mask256 >> 64)
    m1 = (0x0000000100000002 << 64) | 0x123456789ABCDEF0
    m2 = (0x0000000300000004 << 64) | 0xFEDCBA9876543210
    val_pos = (0x1122334455667788 << 128) | (0x99AABBCCDDEEFF00 << 64) | 0x0102030405060708
    neg_val = (-val_pos) & mask256

    expected_vecs = {
        "carry1": _fmt_u256_limbs((a1 + b1) & mask256),
        "carryAll": _fmt_u256_limbs((a2 + b1) & mask256),
        "neg1": _fmt_u256_limbs((0 - b1) & mask256),
        "mul": _fmt_u256_limbs((m1 * m2) & mask256),
        "negVal": _fmt_u256_limbs(neg_val),
        "sdivVal": _fmt_u256_limbs(neg_val),
    }
    for key, exp_val in expected_vecs.items():
        got_val = vecs.get(key)
        if got_val != exp_val:
            errors.append(f"{prefix}.vectors.{key} oracle mismatch (expected {exp_val}, got {got_val!r})")

    return len(errors) == 0, errors


def _validate_llp64_numerical(num: Any, prefix: str, errors: list[str]) -> None:
    if not isinstance(num, dict):
        errors.append(f"{prefix} must be an object")
        return
    if num.get("sizeofUint256") != 32:
        errors.append(f"{prefix}.sizeofUint256 must be 32 (got {num.get('sizeofUint256')!r})")
    if num.get("sizeofIrImm") != 8:
        errors.append(f"{prefix}.sizeofIrImm must be 8 (got {num.get('sizeofIrImm')!r})")
    if not _is_hex64(num.get("outputSha256")):
        errors.append(f"{prefix}.outputSha256 must be a 64-char sha256 hex digest")
    if num.get("passed") is not True:
        errors.append(f"{prefix}.passed must be true (got {num.get('passed')!r})")
    _, oracle_errs = verify_numerical_oracle(num, prefix)
    errors.extend(oracle_errs)


def _validate_win32_compat(wc: Any, prefix: str, errors: list[str]) -> None:
    if not isinstance(wc, dict):
        errors.append(f"{prefix} must be an object")
        return
    tp = wc.get("testsPassed")
    if not isinstance(tp, int) or tp < 9:
        errors.append(f"{prefix}.testsPassed must be >= 9 (got {tp!r})")
    if wc.get("testsFailed") != 0:
        errors.append(f"{prefix}.testsFailed must be 0 (got {wc.get('testsFailed')!r})")
    subs = wc.get("subsystems")
    if not isinstance(subs, dict):
        errors.append(f"{prefix}.subsystems must be an object")
    else:
        for req_sub in (
            "setenv_unsetenv",
            "shm_open_mmap",
            "anon_mmap",
            "mmap_prot_cow",
            "fmemopen_writeback",
            "open_memstream",
            "multithread_stress",
            "multiprocess_shm",
            "real_func_reg_info",
        ):
            if subs.get(req_sub) is not True:
                errors.append(f"{prefix}.subsystems.{req_sub} must be true (got {subs.get(req_sub)!r})")
    if wc.get("passed") is not True:
        errors.append(f"{prefix}.passed must be true (got {wc.get('passed')!r})")


def _validate_win64_abi_pe(ab: Any, prefix: str, errors: list[str]) -> None:
    if not isinstance(ab, dict):
        errors.append(f"{prefix} must be an object")
        return
    ve = ab.get("vectorsEvaluated")
    if not isinstance(ve, int) or ve < 40:
        errors.append(f"{prefix}.vectorsEvaluated must be >= 40 (got {ve!r})")
    if ab.get("mismatches") != 0:
        errors.append(f"{prefix}.mismatches must be 0 (got {ab.get('mismatches')!r})")
    for bkey in ("fpAbiPassed", "structAbiPassed", "calleeSavedPassed", "directPeHeaderValid", "directPeExecuted"):
        if ab.get(bkey) is not True:
            errors.append(f"{prefix}.{bkey} must be true (got {ab.get(bkey)!r})")
    if ab.get("directPeExitCodes") != [42, 73]:
        errors.append(f"{prefix}.directPeExitCodes must be [42, 73] (got {ab.get('directPeExitCodes')!r})")
    if ab.get("passed") is not True:
        errors.append(f"{prefix}.passed must be true (got {ab.get('passed')!r})")


def _validate_g45_10k(g45: Any, prefix: str, errors: list[str], require_native: bool) -> None:
    if not isinstance(g45, dict):
        errors.append(f"{prefix} must be an object")
        return
    if g45.get("functionsCovered") != 20:
        errors.append(f"{prefix}.functionsCovered must be 20 (got {g45.get('functionsCovered')!r})")
    if g45.get("casesEvaluated") != 10000:
        errors.append(f"{prefix}.casesEvaluated must be 10000 (got {g45.get('casesEvaluated')!r})")
    if g45.get("mismatches") != 0:
        errors.append(f"{prefix}.mismatches must be 0 (got {g45.get('mismatches')!r})")
    if not _is_hex64(g45.get("wasmSha256")):
        errors.append(f"{prefix}.wasmSha256 must be a 64-char sha256 hex digest")
    if not _is_hex64(g45.get("resultsSha256")):
        errors.append(f"{prefix}.resultsSha256 must be a 64-char sha256 hex digest")
    if require_native:
        if g45.get("nativeZccCasesEvaluated") != 10000:
            errors.append(
                f"{prefix}.nativeZccCasesEvaluated must be 10000 (got {g45.get('nativeZccCasesEvaluated')!r})"
            )
        if g45.get("nativeZccMismatches") != 0:
            errors.append(
                f"{prefix}.nativeZccMismatches must be 0 (got {g45.get('nativeZccMismatches')!r})"
            )
        if g45.get("nativeZccResultsSha256") != g45.get("resultsSha256"):
            errors.append(f"{prefix}.nativeZccResultsSha256 must match resultsSha256")
    if g45.get("passed") is not True:
        errors.append(f"{prefix}.passed must be true (got {g45.get('passed')!r})")


def _validate_g46_workloads(g46: Any, prefix: str, errors: list[str], require_sqlite: bool) -> None:
    if not isinstance(g46, dict):
        errors.append(f"{prefix} must be an object")
        return
    mz = g46.get("miniz310")
    if not isinstance(mz, dict) or mz.get("exactMatch") is not True or not _is_hex64(mz.get("outputSha256")):
        errors.append(f"{prefix}.miniz310 must have exactMatch=true and valid outputSha256")
    if require_sqlite:
        sq = g46.get("sqlite345")
        if (
            not isinstance(sq, dict)
            or sq.get("exactMatch") is not True
            or sq.get("upstreamZipSha256") != "bde30d13ebdf84926ddd5e8b6df145be03a577a48fd075a087a5dd815bcdf740"
            or not _is_hex64(sq.get("outputSha256"))
        ):
            errors.append(f"{prefix}.sqlite345 must pass exact upstream 3.45.0 SHA-256 and GCC parity")
    if g46.get("passed") is not True:
        errors.append(f"{prefix}.passed must be true (got {g46.get('passed')!r})")


def _validate_g49_standalone(g49: Any, prefix: str, errors: list[str]) -> None:
    if not isinstance(g49, dict):
        errors.append(f"{prefix} must be an object")
        return
    ns = g49.get("nonSystemDeps")
    if not isinstance(ns, list) or len(ns) != 0:
        errors.append(f"{prefix}.nonSystemDeps must be empty (got {ns!r})")
    if g49.get("standaloneClean") is not True:
        errors.append(f"{prefix}.standaloneClean must be true (got {g49.get('standaloneClean')!r})")
    if g49.get("passed") is not True:
        errors.append(f"{prefix}.passed must be true (got {g49.get('passed')!r})")


HENOSIS_WORKLOAD_KEYS = ("lua546", "sqlite345", "quickjs2024", "micropython124", "doom110")


def _validate_henosis_wasi(hw: Any, prefix: str, errors: list[str]) -> None:
    if not isinstance(hw, dict):
        errors.append(f"{prefix} must be an object")
        return
    if hw.get("mode") != "wasi":
        errors.append(f"{prefix}.mode must be 'wasi' (got {hw.get('mode')!r})")
    if hw.get("verdict") != "PASS":
        errors.append(f"{prefix}.verdict must be 'PASS' (got {hw.get('verdict')!r})")
    sh = hw.get("wasiSelfhost")
    if not isinstance(sh, dict):
        errors.append(f"{prefix}.wasiSelfhost must be an object")
    else:
        for hk in ("zccWasmSha256", "zcc2WasmSha256", "zcc3WasmSha256"):
            if not _is_hex64(sh.get(hk)):
                errors.append(f"{prefix}.wasiSelfhost.{hk} must be a 64-char sha256 hex digest")
        if sh.get("zcc2WasmSha256") != sh.get("zcc3WasmSha256"):
            errors.append(f"{prefix}.wasiSelfhost Stage 2 vs Stage 3 sha256 mismatch")
        if sh.get("stage2EqStage3") is not True or sh.get("verdict") != "PASS":
            errors.append(f"{prefix}.wasiSelfhost must report stage2EqStage3=true and verdict='PASS'")
    wl = hw.get("workloads")
    if not isinstance(wl, dict):
        errors.append(f"{prefix}.workloads must be an object")
    else:
        for k in HENOSIS_WORKLOAD_KEYS:
            item = wl.get(k)
            if not isinstance(item, dict):
                errors.append(f"{prefix}.workloads.{k} missing")
                continue
            if item.get("v8Valid") is not True or item.get("zeroEnvImports") is not True:
                errors.append(f"{prefix}.workloads.{k} must have v8Valid=true and zeroEnvImports=true")
            if not _is_hex64(item.get("wasmSha256")):
                errors.append(f"{prefix}.workloads.{k}.wasmSha256 must be a valid sha256 digest")
            if item.get("verdict") != "PASS":
                errors.append(f"{prefix}.workloads.{k}.verdict must be 'PASS' (got {item.get('verdict')!r})")


def _validate_henosis_win64(hw: Any, prefix: str, errors: list[str]) -> None:
    if not isinstance(hw, dict):
        errors.append(f"{prefix} must be an object")
        return
    if hw.get("mode") != "win64":
        errors.append(f"{prefix}.mode must be 'win64' (got {hw.get('mode')!r})")
    if hw.get("verdict") != "PASS":
        errors.append(f"{prefix}.verdict must be 'PASS' (got {hw.get('verdict')!r})")
    sh = hw.get("win64Selfhost")
    if not isinstance(sh, dict):
        errors.append(f"{prefix}.win64Selfhost must be an object")
    else:
        for hk in ("stage1Sha256", "stage2Sha256", "stage3Sha256"):
            if not _is_hex64(sh.get(hk)):
                errors.append(f"{prefix}.win64Selfhost.{hk} must be a 64-char sha256 hex digest")
        if sh.get("stage2Sha256") != sh.get("stage3Sha256"):
            errors.append(f"{prefix}.win64Selfhost Stage 2 vs Stage 3 sha256 mismatch")
        if sh.get("stage2EqStage3") is not True or sh.get("fcBNoDifferences") is not True or sh.get("verdict") != "PASS":
            errors.append(f"{prefix}.win64Selfhost must pass stage2EqStage3, fcBNoDifferences, and verdict='PASS'")
    wl = hw.get("workloads")
    if not isinstance(wl, dict):
        errors.append(f"{prefix}.workloads must be an object")
    else:
        for k in HENOSIS_WORKLOAD_KEYS:
            item = wl.get(k)
            if not isinstance(item, dict):
                errors.append(f"{prefix}.workloads.{k} missing")
                continue
            if not _is_hex64(item.get("hostSeedSha256")) or not _is_hex64(item.get("stage3Sha256")):
                errors.append(f"{prefix}.workloads.{k} must have valid hostSeedSha256 and stage3Sha256")
            if item.get("hostSeedSha256") != item.get("stage3Sha256") or item.get("hostEqStage3") is not True:
                errors.append(f"{prefix}.workloads.{k} host vs stage3 PE32+ mismatch")
            if item.get("verdict") != "PASS":
                errors.append(f"{prefix}.workloads.{k}.verdict must be 'PASS' (got {item.get('verdict')!r})")


def _validate_linux_arm64(rec: Any, expected_commit: str, errors: list[str]) -> None:
    if not isinstance(rec, dict):
        errors.append("linux-arm64 receipt must be a JSON object")
        return
    if rec.get("os") != "linux-arm64":
        errors.append(f"linux-arm64 os mismatch (got {rec.get('os')!r})")
    if rec.get("execution_mode") != "NATIVE_LINUX_ARM64":
        errors.append(f"linux-arm64 execution_mode mismatch (got {rec.get('execution_mode')!r})")
    if str(rec.get("machine", "")).lower() not in ("aarch64", "arm64"):
        errors.append(f"linux-arm64 must run on aarch64/arm64 hardware (got {rec.get('machine')!r})")
    if expected_commit and rec.get("commit") and rec.get("commit") != expected_commit:
        errors.append(f"linux-arm64 commit mismatch ({rec.get('commit')} != {expected_commit})")
    cases = rec.get("cases")
    if not isinstance(cases, list) or len(cases) < 5:
        errors.append(f"linux-arm64 must include >= 5 native parity cases (got {len(cases) if isinstance(cases, list) else type(cases).__name__})")
    else:
        for idx, c in enumerate(cases):
            if not isinstance(c, dict) or c.get("parity_match") is not True or not _is_hex64(c.get("arm64_asm_sha256")):
                errors.append(f"linux-arm64 case[{idx}] failed parity_match or asm sha256 check")
    failures = rec.get("failures")
    if not isinstance(failures, list) or len(failures) != 0:
        errors.append(f"linux-arm64 failures must be empty (got {failures!r})")
    if rec.get("verdict") != "PASS":
        errors.append(f"linux-arm64 verdict must be 'PASS' (got {rec.get('verdict')!r})")


def audit_standalone_deps(binary: Path, target_os: str) -> dict[str, Any]:
    if not binary.exists():
        return {
            "schemaVersion": SCHEMA_VERSION,
            "os": target_os,
            "binary": str(binary),
            "dependencies": [],
            "nonSystemDeps": ["missing_binary"],
            "standaloneClean": False,
            "passed": False,
        }
    deps: list[str] = []
    non_sys: list[str] = []

    if target_os == "windows-x86_64":
        out = subprocess.check_output(["objdump", "-p", str(binary)], text=True, stderr=subprocess.STDOUT, timeout=30)
        for line in out.splitlines():
            m = re.match(r"^\s*DLL Name:\s*(\S+)", line, re.IGNORECASE)
            if m:
                dll = m.group(1)
                deps.append(dll)
                low = dll.lower()
                if low not in WIN_SYSTEM_DLLS and not low.startswith("api-ms-win-"):
                    non_sys.append(dll)
    elif target_os == "linux-x86_64":
        out = subprocess.check_output(["ldd", str(binary)], text=True, stderr=subprocess.STDOUT, timeout=30)
        for line in out.splitlines():
            s = line.strip()
            if s:
                deps.append(s)
                if "not found" in s.lower():
                    non_sys.append(s)
    elif target_os == "macos-arm64":
        out = subprocess.check_output(["otool", "-L", str(binary)], text=True, stderr=subprocess.STDOUT, timeout=30)
        for line in out.splitlines()[1:]:
            s = line.strip().split(" ", 1)[0]
            if s:
                deps.append(s)
                if not s.startswith("/usr/lib/") and not s.startswith("/System/Library/"):
                    non_sys.append(s)
    else:
        non_sys.append(f"unsupported_os:{target_os}")

    clean = len(deps) > 0 and len(non_sys) == 0
    return {
        "schemaVersion": SCHEMA_VERSION,
        "os": target_os,
        "binary": binary.name,
        "dependencies": sorted(set(deps)),
        "nonSystemDeps": sorted(set(non_sys)),
        "standaloneClean": clean,
        "passed": clean,
    }


def validate_capability_receipt(receipt: Any, expected_os: str) -> tuple[bool, list[str]]:
    """
    Strictly validate an OS capability receipt after CI execution.
    Returns `(ok, errors)` where `ok` is True iff zero schema or capability errors occur.
    """
    errors: list[str] = []
    if not isinstance(receipt, dict):
        return False, ["receipt must be a JSON object"]

    if receipt.get("schemaVersion") != SCHEMA_VERSION:
        errors.append(f"schemaVersion must equal {SCHEMA_VERSION!r} (got {receipt.get('schemaVersion')!r})")

    if receipt.get("os") != expected_os:
        errors.append(f"os must equal {expected_os!r} (got {receipt.get('os')!r})")

    _require_non_empty_str(receipt, "commit", "receipt", errors)
    _require_non_empty_str(receipt, "timestampUtc", "receipt", errors)

    inv = receipt.get("runnerInventory")
    if not isinstance(inv, dict):
        errors.append("runnerInventory must be an object")
    else:
        for req_key in ("os", "arch", "runnerName", "toolchain"):
            _require_non_empty_str(inv, req_key, "runnerInventory", errors)

    steps = receipt.get("stepOutcomes")
    if not isinstance(steps, dict) or len(steps) == 0:
        errors.append("stepOutcomes must be a non-empty object")
        steps = {}

    if expected_os == "linux-x86_64":
        required_steps = (
            "strict_build",
            "self_host",
            "differential_oracle",
            "argon4",
            "wasm32_differential",
            "g45_differential_10k",
            "g46_workloads",
            "g49_standalone",
            "opt_parity",
            "llp64_numerical",
        )
        for s in required_steps:
            if steps.get(s) != "success":
                errors.append(f"linux stepOutcomes.{s} must be 'success' (got {steps.get(s)!r})")

        sh = receipt.get("selfHosting")
        if not isinstance(sh, dict):
            errors.append("linux selfHosting must be an object")
        else:
            for hkey in ("zcc2_s_sha256", "zcc3_s_sha256", "zcc2_bin_sha256", "zcc3_bin_sha256"):
                if not _is_hex64(sh.get(hkey)):
                    errors.append(f"selfHosting.{hkey} must be a 64-char lowercase sha256 hex digest")
            if sh.get("zcc2_s_sha256") != sh.get("zcc3_s_sha256"):
                errors.append("selfHosting assembly sha256 mismatch between zcc2.s and zcc3.s")
            if sh.get("zcc2_bin_sha256") != sh.get("zcc3_bin_sha256"):
                errors.append("selfHosting binary sha256 mismatch between zcc2 and zcc3")

        _validate_wasm32_diff(receipt.get("wasm32_differential"), "linux.wasm32_differential", errors)
        _validate_g45_10k(receipt.get("g45Differential10k"), "linux.g45Differential10k", errors, require_native=True)
        _validate_g46_workloads(receipt.get("g46Workloads"), "linux.g46Workloads", errors, require_sqlite=True)
        _validate_g49_standalone(receipt.get("g49StandaloneAudit"), "linux.g49StandaloneAudit", errors)
        _validate_opt_parity(receipt.get("optParity"), "linux.optParity", errors)
        _validate_llp64_numerical(receipt.get("llp64Numerical"), "linux.llp64Numerical", errors)

        if "henosisWasi" in receipt or steps.get("henosis_wasi") is not None:
            for hs in ("henosis_compiler_gates", "henosis_wasi"):
                if steps.get(hs) != "success":
                    errors.append(f"linux stepOutcomes.{hs} must be 'success' (got {steps.get(hs)!r})")
            _validate_henosis_wasi(receipt.get("henosisWasi"), "linux.henosisWasi", errors)

        if receipt.get("overallVerdict") != "PASS":
            errors.append(f"linux overallVerdict must be 'PASS' (got {receipt.get('overallVerdict')!r})")

    elif expected_os == "macos-arm64":
        required_steps = (
            "zcc_opt",
            "zcc_verify",
            "zcc",
            "wasm32_differential",
            "g45_differential_10k",
            "g49_standalone",
            "opt_parity",
            "llp64_numerical",
        )
        for s in required_steps:
            if steps.get(s) != "success":
                errors.append(f"macos stepOutcomes.{s} must be 'success' (got {steps.get(s)!r})")
        _validate_wasm32_diff(receipt.get("wasm32_differential"), "macos.wasm32_differential", errors)
        _validate_g45_10k(receipt.get("g45Differential10k"), "macos.g45Differential10k", errors, require_native=False)
        _validate_g49_standalone(receipt.get("g49StandaloneAudit"), "macos.g49StandaloneAudit", errors)
        _validate_opt_parity(receipt.get("optParity"), "macos.optParity", errors)
        _validate_llp64_numerical(receipt.get("llp64Numerical"), "macos.llp64Numerical", errors)
        if receipt.get("overallVerdict") != "PASS":
            errors.append(f"macos overallVerdict must be 'PASS' (got {receipt.get('overallVerdict')!r})")

    elif expected_os == "windows-x86_64":
        required_steps = (
            "zcc_opt",
            "zcc_verify",
            "python_qualification",
            "tripwire_guard",
            "opt_parity",
            "llp64_numerical",
        )
        for s in required_steps:
            if steps.get(s) != "success":
                errors.append(f"windows stepOutcomes.{s} must be 'success' (got {steps.get(s)!r})")

        _validate_opt_parity(receipt.get("optParity"), "windows.optParity", errors)
        _validate_llp64_numerical(receipt.get("llp64Numerical"), "windows.llp64Numerical", errors)

        probe = receipt.get("zcc_monolithic_probe")
        cls = None
        if not isinstance(probe, dict):
            errors.append("windows zcc_monolithic_probe must be an object")
        else:
            cls = probe.get("classification")
            if cls not in ALLOWED_WIN64_PASS_CLASSIFICATIONS:
                errors.append(
                    f"windows zcc_monolithic_probe.classification {cls!r} is not an allowed pass state"
                )
            if probe.get("allowPass") is not True:
                errors.append("windows zcc_monolithic_probe.allowPass must be true")
            if probe.get("tripwireViolated") is not False:
                errors.append("windows zcc_monolithic_probe.tripwireViolated must be false")

        if cls == "PASS_STRICT_WARNINGS_1":
            for ws in (
                "wasm32_differential",
                "g45_differential_10k",
                "g46_workloads",
                "g49_standalone",
                "win32_compat",
                "win64_abi_pe",
            ):
                if steps.get(ws) != "success":
                    errors.append(
                        f"windows stepOutcomes.{ws} must be 'success' when monolithic zcc passes (got {steps.get(ws)!r})"
                    )
            _validate_wasm32_diff(receipt.get("wasm32_differential"), "windows.wasm32_differential", errors)
            _validate_g45_10k(receipt.get("g45Differential10k"), "windows.g45Differential10k", errors, require_native=True)
            _validate_g46_workloads(receipt.get("g46Workloads"), "windows.g46Workloads", errors, require_sqlite=False)
            _validate_g49_standalone(receipt.get("g49StandaloneAudit"), "windows.g49StandaloneAudit", errors)
            _validate_win32_compat(receipt.get("win32Compat"), "windows.win32Compat", errors)
            _validate_win64_abi_pe(receipt.get("win64AbiPe"), "windows.win64AbiPe", errors)
            if "henosisWin64" in receipt or steps.get("henosis_win64") is not None:
                if steps.get("henosis_win64") != "success":
                    errors.append(f"windows stepOutcomes.henosis_win64 must be 'success' (got {steps.get('henosis_win64')!r})")
                _validate_henosis_win64(receipt.get("henosisWin64"), "windows.henosisWin64", errors)
            if receipt.get("overallVerdict") != "PASS":
                errors.append(
                    f"windows overallVerdict must be 'PASS' when zcc_monolithic_probe passed (got {receipt.get('overallVerdict')!r})"
                )
        elif receipt.get("overallVerdict") not in ("PASS", "QUALIFIED_PARTIAL_SUPPORT"):
            errors.append(
                f"windows overallVerdict must be 'PASS' or 'QUALIFIED_PARTIAL_SUPPORT' (got {receipt.get('overallVerdict')!r})"
            )
    else:
        errors.append(f"unsupported expected_os {expected_os!r}")

    return len(errors) == 0, errors


def reconcile_cross_os(
    linux_dir: Path,
    macos_dir: Path,
    windows_dir: Path,
    linux_arm64_dir: Path | None = None,
) -> tuple[bool, dict[str, Any]]:
    errors: list[str] = []
    specs = (
        ("linux-x86_64", linux_dir, "linux_capability.json", "linux_suite.wasm", "linux_g45_10k.wasm", "linux_opt_ir_bundle.json"),
        ("macos-arm64", macos_dir, "macos_capability.json", "macos_suite.wasm", "macos_g45_10k.wasm", "macos_opt_ir_bundle.json"),
        ("windows-x86_64", windows_dir, "windows_capability.json", "windows_suite.wasm", "windows_g45_10k.wasm", "windows_opt_ir_bundle.json"),
    )
    receipts: dict[str, dict[str, Any]] = {}
    wasm_bytes: dict[str, bytes] = {}
    wasm_shas: dict[str, str] = {}
    g45_wasm_bytes: dict[str, bytes] = {}
    g45_wasm_shas: dict[str, str] = {}
    g45_result_shas: dict[str, str] = {}
    ir_bundles: dict[str, dict[str, str]] = {}
    opt_shas: dict[str, str] = {}
    llp_shas: dict[str, str] = {}
    commits: dict[str, str] = {}

    for os_name, bdir, r_name, w_name, g45_w_name, ir_name in specs:
        rpath = bdir / r_name
        wpath = bdir / w_name
        g45_wpath = bdir / g45_w_name
        irpath = bdir / ir_name
        if not rpath.exists():
            errors.append(f"{os_name}: missing receipt {rpath}")
            continue
        rec = json.loads(rpath.read_text(encoding="utf-8"))
        ok_rec, rec_errs = validate_capability_receipt(rec, os_name)
        if not ok_rec:
            errors.extend(f"{os_name}: {e}" for e in rec_errs)
        receipts[os_name] = rec
        commits[os_name] = str(rec.get("commit", ""))
        opt_shas[os_name] = str((rec.get("optParity") or {}).get("optParitySha256", ""))
        llp_shas[os_name] = str((rec.get("llp64Numerical") or {}).get("outputSha256", ""))
        g45_result_shas[os_name] = str((rec.get("g45Differential10k") or {}).get("resultsSha256", ""))

        if not wpath.exists():
            errors.append(f"{os_name}: missing wasm binary {wpath}")
        else:
            wb = wpath.read_bytes()
            wasm_bytes[os_name] = wb
            wasm_shas[os_name] = hashlib.sha256(wb).hexdigest()

        if not g45_wpath.exists():
            errors.append(f"{os_name}: missing G45 10k wasm binary {g45_wpath}")
        else:
            gb = g45_wpath.read_bytes()
            g45_wasm_bytes[os_name] = gb
            g45_wasm_shas[os_name] = hashlib.sha256(gb).hexdigest()

        if not irpath.exists():
            errors.append(f"{os_name}: missing opt IR bundle {irpath}")
        else:
            ir_obj = json.loads(irpath.read_text(encoding="utf-8"))
            cases = ir_obj.get("cases")
            if not isinstance(cases, dict) or len(cases) != 31:
                errors.append(f"{os_name}: {ir_name} must contain 31 IR cases")
            else:
                ir_bundles[os_name] = cases
                if ir_obj.get("optParitySha256") != opt_shas.get(os_name):
                    errors.append(f"{os_name}: {ir_name} optParitySha256 disagrees with receipt")

    if len(commits) == 3 and len(set(commits.values())) != 1:
        errors.append(f"commit mismatch across runners: {commits}")

    wasm_identical = False
    if len(wasm_bytes) == 3:
        vals = list(wasm_bytes.values())
        wasm_identical = (vals[0] == vals[1] == vals[2])
        if not wasm_identical:
            errors.append(f"raw .wasm bytes differ across OSes: {wasm_shas}")

    g45_wasm_identical = False
    if len(g45_wasm_bytes) == 3:
        gvals = list(g45_wasm_bytes.values())
        g45_wasm_identical = (gvals[0] == gvals[1] == gvals[2])
        if not g45_wasm_identical:
            errors.append(f"raw G45 10k .wasm bytes differ across OSes: {g45_wasm_shas}")

    g45_results_identical = False
    if len(g45_result_shas) == 3:
        g45_results_identical = len(set(g45_result_shas.values())) == 1
        if not g45_results_identical:
            errors.append(f"G45 10k resultsSha256 mismatch across OSes: {g45_result_shas}")

    miniz_lin = (((receipts.get("linux-x86_64") or {}).get("g46Workloads") or {}).get("miniz310") or {}).get("outputSha256")
    miniz_win = (((receipts.get("windows-x86_64") or {}).get("g46Workloads") or {}).get("miniz310") or {}).get("outputSha256")
    miniz_identical = bool(miniz_lin and miniz_win and miniz_lin == miniz_win)
    if not miniz_identical:
        errors.append(f"G46 miniz310 outputSha256 mismatch between Linux ({miniz_lin}) and Windows ({miniz_win})")

    opt_identical = False
    if len(opt_shas) == 3 and len(ir_bundles) == 3:
        opt_sha_eq = len(set(opt_shas.values())) == 1
        keys_ref = sorted(ir_bundles["linux-x86_64"].keys())
        bundle_diff = []
        for k in keys_ref:
            l_txt = ir_bundles["linux-x86_64"].get(k)
            m_txt = ir_bundles["macos-arm64"].get(k)
            w_txt = ir_bundles["windows-x86_64"].get(k)
            if not (l_txt == m_txt == w_txt):
                bundle_diff.append(k)
        if not opt_sha_eq:
            errors.append(f"optParitySha256 mismatch across OSes: {opt_shas}")
        if bundle_diff:
            errors.append(f"normalized IR bundle diverges on cases: {bundle_diff}")
        opt_identical = opt_sha_eq and (len(bundle_diff) == 0)

    llp_identical = False
    if len(llp_shas) == 3:
        llp_identical = len(set(llp_shas.values())) == 1
        if not llp_identical:
            errors.append(f"llp64Numerical.outputSha256 mismatch across OSes: {llp_shas}")

    runners_checked = sorted(receipts.keys())
    linux_arm64_verified: bool | None = None
    henosis_wasi_verified: bool | None = None
    henosis_win64_verified: bool | None = None

    if linux_arm64_dir is not None:
        arm_rec_path = linux_arm64_dir / "linux_arm64_capability.json"
        if not arm_rec_path.exists():
            errors.append(f"linux-arm64: missing receipt {arm_rec_path}")
            linux_arm64_verified = False
        else:
            arm_rec = json.loads(arm_rec_path.read_text(encoding="utf-8"))
            arm_errs: list[str] = []
            _validate_linux_arm64(arm_rec, next(iter(commits.values()), ""), arm_errs)
            errors.extend(arm_errs)
            linux_arm64_verified = len(arm_errs) == 0
            if linux_arm64_verified:
                runners_checked = sorted(runners_checked + ["linux-arm64"])

        hwasi_path = linux_dir / "henosis_wasi_receipt.json"
        if not hwasi_path.exists():
            errors.append(f"linux-x86_64: missing HENOSIS WASI receipt {hwasi_path}")
            henosis_wasi_verified = False
        else:
            hwasi_errs: list[str] = []
            _validate_henosis_wasi(json.loads(hwasi_path.read_text(encoding="utf-8")), "linux.henosisWasiFile", hwasi_errs)
            errors.extend(hwasi_errs)
            henosis_wasi_verified = len(hwasi_errs) == 0

        hwin_path = windows_dir / "henosis_win64_receipt.json"
        if not hwin_path.exists():
            errors.append(f"windows-x86_64: missing HENOSIS Win64 receipt {hwin_path}")
            henosis_win64_verified = False
        else:
            hwin_errs: list[str] = []
            _validate_henosis_win64(json.loads(hwin_path.read_text(encoding="utf-8")), "windows.henosisWin64File", hwin_errs)
            errors.extend(hwin_errs)
            henosis_win64_verified = len(hwin_errs) == 0

    report = {
        "schemaVersion": SCHEMA_VERSION,
        "commit": next(iter(commits.values()), ""),
        "runnersChecked": runners_checked,
        "wasmBytesIdentical": wasm_identical,
        "wasmBytes": len(next(iter(wasm_bytes.values()), b"")),
        "wasmSha256": next(iter(wasm_shas.values()), ""),
        "g45WasmBytesIdentical": g45_wasm_identical,
        "g45WasmBytes": len(next(iter(g45_wasm_bytes.values()), b"")),
        "g45WasmSha256": next(iter(g45_wasm_shas.values()), ""),
        "g45ResultsIdentical": g45_results_identical,
        "g45ResultsSha256": next(iter(g45_result_shas.values()), ""),
        "g46MinizIdentical": miniz_identical,
        "g46MinizOutputSha256": miniz_lin or "",
        "optParityIdentical": opt_identical,
        "optCasesCompared": 31 if opt_identical else 0,
        "optParitySha256": next(iter(opt_shas.values()), ""),
        "llp64NumericalIdentical": llp_identical,
        "llp64OutputSha256": next(iter(llp_shas.values()), ""),
        "linuxArm64Verified": linux_arm64_verified,
        "henosisWasiVerified": henosis_wasi_verified,
        "henosisWin64Verified": henosis_win64_verified,
        "errors": errors,
        "overallVerdict": "PASS" if len(errors) == 0 else "FAIL",
    }
    return len(errors) == 0, report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fail-closed CI qualification guards for ZCC.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_cls = sub.add_parser("classify-win64-probe", help="Classify win64 monolithic probe log.")
    p_cls.add_argument("--log", type=Path, required=True)
    p_cls.add_argument("--rc", type=int, required=True)
    p_cls.add_argument("--tripwire-ok", choices=("true", "false"), default="true")
    p_cls.add_argument("--approved-additional-errors", type=int, default=0)
    p_cls.add_argument("--out", type=Path, required=False)

    p_val = sub.add_parser("validate-receipt", help="Strictly validate capability receipt JSON.")
    p_val.add_argument("--receipt", type=Path, required=True)
    p_val.add_argument("--os", dest="expected_os", required=True)

    p_rec = sub.add_parser("reconcile-cross-os", help="Reconcile raw .wasm, IR bundles, and receipts across all 3/4 OSes.")
    p_rec.add_argument("--linux-dir", type=Path, required=True)
    p_rec.add_argument("--macos-dir", type=Path, required=True)
    p_rec.add_argument("--windows-dir", type=Path, required=True)
    p_rec.add_argument("--linux-arm64-dir", type=Path, required=False, default=None)
    p_rec.add_argument("--out", type=Path, required=False)

    p_dep = sub.add_parser("audit-standalone-deps", help="Audit shared library/DLL dependencies for standalone binary distribution (G49).")
    p_dep.add_argument("--binary", type=Path, required=True)
    p_dep.add_argument("--os", dest="target_os", required=True)
    p_dep.add_argument("--out", type=Path, required=False)

    args = parser.parse_args(argv)

    if args.cmd == "classify-win64-probe":
        tripwire_ok = args.tripwire_ok == "true"
        if not args.log.exists():
            result = classify_win64_probe(
                "",
                None,
                tripwire_ok=tripwire_ok,
                approved_additional_errors=args.approved_additional_errors,
            )
            result["reason"] = f"Missing probe log file: {args.log}"
        else:
            log_text = args.log.read_text(encoding="utf-8", errors="replace")
            result = classify_win64_probe(
                log_text,
                args.rc,
                tripwire_ok=tripwire_ok,
                approved_additional_errors=args.approved_additional_errors,
            )

        payload = json.dumps(result, indent=2) + "\n"
        if args.out is not None:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(payload, encoding="utf-8")
        sys.stdout.write(payload)
        return 0 if result["allowPass"] else 1

    if args.cmd == "validate-receipt":
        if not args.receipt.exists():
            sys.stderr.write(f"FAIL: missing receipt file: {args.receipt}\n")
            return 1
        try:
            data = json.loads(args.receipt.read_text(encoding="utf-8"))
        except Exception as exc:
            sys.stderr.write(f"FAIL: invalid JSON in {args.receipt}: {exc}\n")
            return 1
        ok, errors = validate_capability_receipt(data, args.expected_os)
        if not ok:
            sys.stderr.write(f"FAIL: receipt validation failed for {args.expected_os}:\n")
            for err in errors:
                sys.stderr.write(f"  - {err}\n")
            return 1
        sys.stdout.write(f"PASS: receipt {args.receipt} verified for {args.expected_os}\n")
        return 0

    if args.cmd == "reconcile-cross-os":
        ok, report = reconcile_cross_os(args.linux_dir, args.macos_dir, args.windows_dir, args.linux_arm64_dir)
        payload = json.dumps(report, indent=2) + "\n"
        if args.out is not None:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(payload, encoding="utf-8")
        sys.stdout.write(payload)
        return 0 if ok else 1

    if args.cmd == "audit-standalone-deps":
        report = audit_standalone_deps(args.binary, args.target_os)
        payload = json.dumps(report, indent=2) + "\n"
        if args.out is not None:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(payload, encoding="utf-8")
        sys.stdout.write(payload)
        return 0 if report["passed"] else 1

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
