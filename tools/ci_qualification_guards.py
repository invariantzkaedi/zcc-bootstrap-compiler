#!/usr/bin/env python3
"""
ZCC Akribeia Omega — Fail-Closed CI Qualification Guards (AK-01, AK-02, AK-03).

Zero `assert` statements so `python -O -B` never elides checks.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "2.1"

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
    if opt.get("casesFailed") != 0:
        errors.append(f"{prefix}.casesFailed must be 0 (got {opt.get('casesFailed')!r})")
    if opt.get("verifierPassed") != 24:
        errors.append(f"{prefix}.verifierPassed must be 24 (got {opt.get('verifierPassed')!r})")
    if opt.get("verifierExpectedRejects") != 7:
        errors.append(f"{prefix}.verifierExpectedRejects must be 7 (got {opt.get('verifierExpectedRejects')!r})")
    if not _is_hex64(opt.get("optParitySha256")):
        errors.append(f"{prefix}.optParitySha256 must be a 64-char sha256 hex digest")
    if opt.get("passed") is not True:
        errors.append(f"{prefix}.passed must be true (got {opt.get('passed')!r})")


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


def _validate_win32_compat(wc: Any, prefix: str, errors: list[str]) -> None:
    if not isinstance(wc, dict):
        errors.append(f"{prefix} must be an object")
        return
    tp = wc.get("testsPassed")
    if not isinstance(tp, int) or tp < 6:
        errors.append(f"{prefix}.testsPassed must be >= 6 (got {tp!r})")
    if wc.get("testsFailed") != 0:
        errors.append(f"{prefix}.testsFailed must be 0 (got {wc.get('testsFailed')!r})")
    if wc.get("passed") is not True:
        errors.append(f"{prefix}.passed must be true (got {wc.get('passed')!r})")


def _validate_win64_abi_pe(ab: Any, prefix: str, errors: list[str]) -> None:
    if not isinstance(ab, dict):
        errors.append(f"{prefix} must be an object")
        return
    ve = ab.get("vectorsEvaluated")
    if not isinstance(ve, int) or ve < 20:
        errors.append(f"{prefix}.vectorsEvaluated must be >= 20 (got {ve!r})")
    if ab.get("mismatches") != 0:
        errors.append(f"{prefix}.mismatches must be 0 (got {ab.get('mismatches')!r})")
    if ab.get("directPeHeaderValid") is not True:
        errors.append(f"{prefix}.directPeHeaderValid must be true (got {ab.get('directPeHeaderValid')!r})")
    if ab.get("passed") is not True:
        errors.append(f"{prefix}.passed must be true (got {ab.get('passed')!r})")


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
        _validate_opt_parity(receipt.get("optParity"), "linux.optParity", errors)
        _validate_llp64_numerical(receipt.get("llp64Numerical"), "linux.llp64Numerical", errors)

        if receipt.get("overallVerdict") != "PASS":
            errors.append(f"linux overallVerdict must be 'PASS' (got {receipt.get('overallVerdict')!r})")

    elif expected_os == "macos-arm64":
        required_steps = ("zcc_opt", "zcc_verify", "zcc", "wasm32_differential", "opt_parity", "llp64_numerical")
        for s in required_steps:
            if steps.get(s) != "success":
                errors.append(f"macos stepOutcomes.{s} must be 'success' (got {steps.get(s)!r})")
        _validate_wasm32_diff(receipt.get("wasm32_differential"), "macos.wasm32_differential", errors)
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
            for ws in ("wasm32_differential", "win32_compat", "win64_abi_pe"):
                if steps.get(ws) != "success":
                    errors.append(
                        f"windows stepOutcomes.{ws} must be 'success' when monolithic zcc passes (got {steps.get(ws)!r})"
                    )
            _validate_wasm32_diff(receipt.get("wasm32_differential"), "windows.wasm32_differential", errors)
            _validate_win32_compat(receipt.get("win32Compat"), "windows.win32Compat", errors)
            _validate_win64_abi_pe(receipt.get("win64AbiPe"), "windows.win64AbiPe", errors)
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

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
