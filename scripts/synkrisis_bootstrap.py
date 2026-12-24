#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""SYNKRISIS OMEGA — Fail-Closed Cross-Environment Bootstrap Verifier (SY00..SY09).

Enforces strict separation between baseline verification and baseline enrollment:
  * Unknown environment/toolchain -> fail closed with UNQUALIFIED_ENVIRONMENT (exit 3)
  * Stage2/Stage3 mismatch or empty/truncated assembly -> fail closed (exit 6)
  * Malformed JSON/TSV registry or duplicate active profiles -> fail closed (exit 5)
  * Active digest mismatch (MD5, SHA-256, or normalized SHA-256) -> fail closed (exit 4)
  * Legacy BOOTSTRAP_BASELINES.tsv tampering / drift vs active entry -> fail closed (exit 7)
  * Enrollment requires explicit `enroll` subcommand and refuses silently rewriting
    a differing active baseline unless `--allow-update` is passed (exit 8).

Stdlib-only, Python 3.10+ compatible, zero `assert` statements (`python3 -O -B` safe).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import posixpath
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

EXIT_OK = 0
EXIT_UNQUALIFIED = 3
EXIT_DRIFT = 4
EXIT_MALFORMED = 5
EXIT_STAGE_DIVERGENCE = 6
EXIT_LEDGER_MISMATCH = 7
EXIT_ENROLLMENT_REFUSED = 8

SCHEMA_VERSION = "synkrisis.bootstrap_baselines.v1"
NORMALIZER_ID = "normalize_dwarf_file_zcc_c_v1"
MIN_ASM_LINES = 50000

HEX32_RE = re.compile(r"^[0-9a-f]{32}$")
HEX40_RE = re.compile(r"^[0-9a-f]{40}$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
GCC_VER_RE = re.compile(r"\bgcc\b.*?\b(\d+)\.(\d+)(?:\.(\d+))?")
VALID_TSV_POLICIES = ("match_toolchain_latest", "frozen_ledger_integrity_only")
TSV_COMMENT_RE = re.compile(r"^[\t ]*$")

# Strict single-line DWARF directive matcher for `<dir>/zcc.c`.
DWARF_FILE_ZCC_RE = re.compile(
    rb'^(?P<indent>[ \t]*)\.file[ \t]+(?P<idx>\d+)[ \t]+"(?P<dir>/[^"\r\n]+)/zcc\.c"(?P<eol>\r?\n?)$',
    re.M,
)


class VerificationError(Exception):
    """Structured fail-closed verification failure with deterministic exit code."""

    def __init__(self, code: int, classification: str, message: str):
        super().__init__(message)
        self.code = code
        self.classification = classification
        self.message = message


def _no_duplicate_keys_hook(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
    obj: Dict[str, Any] = {}
    for k, v in pairs:
        if k in obj:
            raise VerificationError(EXIT_MALFORMED, "MALFORMED_REGISTRY", f"Duplicate JSON key: {k!r}")
        obj[k] = v
    return obj


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def md5_bytes(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def resolve_environment_fingerprint(uname_srm: str, cc_version: str) -> Tuple[str, Dict[str, str]]:
    """Map exact (uname -srm, cc --version) to canonical environment profile ID.

    Fails closed with EXIT_UNQUALIFIED for any unrecognized OS, architecture,
    kernel class, or compiler version.
    """
    uname_clean = (uname_srm or "").strip()
    cc_clean = (cc_version or "").strip()
    parts = uname_clean.split()
    if len(parts) < 3:
        raise VerificationError(
            EXIT_UNQUALIFIED,
            "UNQUALIFIED_ENVIRONMENT",
            f"Malformed uname fingerprint: {uname_clean!r}",
        )
    os_name, kernel_rel, arch = parts[0], parts[1], parts[-1]
    if os_name != "Linux" or arch != "x86_64":
        raise VerificationError(
            EXIT_UNQUALIFIED,
            "UNQUALIFIED_ENVIRONMENT",
            f"Unsupported OS/arch: os={os_name!r} arch={arch!r}",
        )

    m = GCC_VER_RE.search(cc_clean)
    if not m:
        raise VerificationError(
            EXIT_UNQUALIFIED,
            "UNQUALIFIED_ENVIRONMENT",
            f"Unsupported compiler toolchain (GCC required): {cc_clean!r}",
        )
    major, minor, patch = m.group(1), m.group(2), (m.group(3) or "")
    compiler_triple = f"{major}.{minor}.{patch}" if patch else f"{major}.{minor}"

    k_low = kernel_rel.lower()
    if "microsoft" in k_low or "wsl" in k_low:
        env_kind = "wsl2"
    elif "azure" in k_low:
        env_kind = "azure"
    elif "aws" in k_low:
        env_kind = "aws"
    else:
        raise VerificationError(
            EXIT_UNQUALIFIED,
            "UNQUALIFIED_ENVIRONMENT",
            f"Unknown Linux kernel environment (not qualified wsl2/azure/aws): {kernel_rel!r}",
        )

    env_id = f"{env_kind}_{arch}_gcc{major}_{minor}"
    meta = {
        "env_id": env_id,
        "env_kind": env_kind,
        "os_name": os_name,
        "kernel_release": kernel_rel,
        "arch": arch,
        "compiler_family": "gcc",
        "compiler_major_minor": f"{major}.{minor}",
        "compiler_patch": patch,
        "compiler_version_triple": compiler_triple,
        "compiler_version": cc_clean,
        "uname_srm": uname_clean,
    }
    return env_id, meta


def normalize_bootstrap_asm(raw_bytes: bytes, checkout_root: Optional[str] = None) -> Tuple[bytes, int]:
    """Narrowly normalize only `<checkout_root>/zcc.c` inside `.file <idx> "..."`.

    Rejects NUL bytes, unexpected replacement counts (!= 1), or a `.file` path
    that does not match `checkout_root` when supplied.
    """
    if not raw_bytes or b"\x00" in raw_bytes:
        raise VerificationError(
            EXIT_STAGE_DIVERGENCE,
            "INVALID_ASSEMBLY",
            "Assembly artifact is empty or contains NUL bytes.",
        )

    expected_dir: Optional[bytes] = None
    if checkout_root:
        norm_root = posixpath.normpath(checkout_root.replace("\\", "/")).rstrip("/").encode("utf-8")
        expected_dir = norm_root

    replacements = 0
    matched_dirs: List[bytes] = []

    def _repl(m: re.Match[bytes]) -> bytes:
        nonlocal replacements
        matched_dirs.append(m.group("dir"))
        if expected_dir is not None and m.group("dir") != expected_dir:
            raise VerificationError(
                EXIT_STAGE_DIVERGENCE,
                "UNEXPECTED_FILE_DIRECTIVE",
                f"DWARF .file directory {m.group('dir').decode('utf-8', 'replace')!r} "
                f"does not match checkout_root {checkout_root!r}",
            )
        replacements += 1
        return m.group("indent") + b".file " + m.group("idx") + b' "<REPO_ROOT>/zcc.c"' + m.group("eol")

    normalized = DWARF_FILE_ZCC_RE.sub(_repl, raw_bytes)
    if replacements != 1:
        raise VerificationError(
            EXIT_STAGE_DIVERGENCE,
            "NORMALIZATION_INVARIANT_FAILED",
            f"Expected exactly 1 `.file <n> \"/.../zcc.c\"` directive, found {replacements}.",
        )
    return normalized, replacements


def load_and_validate_registry(registry_path: Path) -> Dict[str, Any]:
    if not registry_path.is_file():
        raise VerificationError(
            EXIT_MALFORMED,
            "MALFORMED_REGISTRY",
            f"Missing active baseline registry: {registry_path}",
        )
    try:
        raw_text = registry_path.read_text(encoding="utf-8")
        data = json.loads(raw_text, object_pairs_hook=_no_duplicate_keys_hook)
    except VerificationError:
        raise
    except Exception as exc:
        raise VerificationError(
            EXIT_MALFORMED,
            "MALFORMED_REGISTRY",
            f"Invalid JSON in baseline registry {registry_path}: {exc}",
        ) from exc

    if not isinstance(data, dict):
        raise VerificationError(EXIT_MALFORMED, "MALFORMED_REGISTRY", "Registry root must be a JSON object.")
    if data.get("schema_version") != SCHEMA_VERSION:
        raise VerificationError(
            EXIT_MALFORMED,
            "MALFORMED_REGISTRY",
            f"Unexpected schema_version: {data.get('schema_version')!r}",
        )

    norm_cfg = data.get("normalization")
    if not isinstance(norm_cfg, dict) or norm_cfg.get("id") != NORMALIZER_ID:
        raise VerificationError(EXIT_MALFORMED, "MALFORMED_REGISTRY", "Invalid normalization metadata.")
    if norm_cfg.get("expected_replacements") != 1:
        raise VerificationError(EXIT_MALFORMED, "MALFORMED_REGISTRY", "normalization.expected_replacements must be 1.")

    policy = data.get("policy")
    if not isinstance(policy, dict):
        raise VerificationError(EXIT_MALFORMED, "MALFORMED_REGISTRY", "Missing policy block.")
    for flag in (
        "fail_closed_unknown_env",
        "pin_single_active_baseline",
        "require_sha256",
        "require_normalized_sha256",
        "require_md5_legacy_parity",
        "separate_enrollment_from_verification",
    ):
        if policy.get(flag) is not True:
            raise VerificationError(EXIT_MALFORMED, "MALFORMED_REGISTRY", f"Policy invariant {flag} must be true.")

    envs = data.get("environments")
    if not isinstance(envs, dict) or not envs:
        raise VerificationError(EXIT_MALFORMED, "MALFORMED_REGISTRY", "environments must be a non-empty object.")

    required_fields = (
        "env_kind",
        "arch",
        "compiler_family",
        "compiler_major_minor",
        "raw_md5",
        "raw_sha256",
        "normalized_sha256",
        "elisions",
    )
    for eid, entry in envs.items():
        if not isinstance(entry, dict):
            raise VerificationError(EXIT_MALFORMED, "MALFORMED_REGISTRY", f"Entry {eid!r} must be an object.")
        for rf in required_fields:
            if rf not in entry:
                raise VerificationError(EXIT_MALFORMED, "MALFORMED_REGISTRY", f"Entry {eid!r} missing {rf!r}.")
        if not HEX32_RE.match(str(entry["raw_md5"])):
            raise VerificationError(EXIT_MALFORMED, "MALFORMED_REGISTRY", f"Entry {eid!r} invalid raw_md5.")
        if not HEX64_RE.match(str(entry["raw_sha256"])):
            raise VerificationError(EXIT_MALFORMED, "MALFORMED_REGISTRY", f"Entry {eid!r} invalid raw_sha256.")
        if not HEX64_RE.match(str(entry["normalized_sha256"])):
            raise VerificationError(EXIT_MALFORMED, "MALFORMED_REGISTRY", f"Entry {eid!r} invalid normalized_sha256.")
        if not isinstance(entry["elisions"], int) or entry["elisions"] < 0:
            raise VerificationError(EXIT_MALFORMED, "MALFORMED_REGISTRY", f"Entry {eid!r} invalid elisions.")
        tsv_policy = entry.get("legacy_tsv_policy", "match_toolchain_latest")
        if tsv_policy not in VALID_TSV_POLICIES:
            raise VerificationError(
                EXIT_MALFORMED,
                "MALFORMED_REGISTRY",
                f"Entry {eid!r} invalid legacy_tsv_policy: {tsv_policy!r}",
            )
        if tsv_policy == "frozen_ledger_integrity_only":
            legacy_cfg = data.get("legacy_tsv")
            frozen_sha = str(legacy_cfg.get("frozen_sha256", "")) if isinstance(legacy_cfg, dict) else ""
            if not HEX64_RE.match(frozen_sha):
                raise VerificationError(
                    EXIT_MALFORMED,
                    "MALFORMED_REGISTRY",
                    f"Entry {eid!r} uses frozen_ledger_integrity_only without valid legacy_tsv.frozen_sha256.",
                )
        if "compiler_patch" in entry and not re.match(r"^\d*$", str(entry["compiler_patch"])):
            raise VerificationError(
                EXIT_MALFORMED,
                "MALFORMED_REGISTRY",
                f"Entry {eid!r} invalid compiler_patch: {entry['compiler_patch']!r}",
            )

    return data


def validate_legacy_tsv(
    registry: Dict[str, Any],
    tsv_path: Path,
    env_kind: str,
    expected_md5: str,
    check_frozen_hash: bool,
    toolchain_major_minor: Optional[str] = None,
    legacy_tsv_policy: str = "match_toolchain_latest",
) -> Dict[str, Any]:
    if legacy_tsv_policy not in VALID_TSV_POLICIES:
        raise VerificationError(
            EXIT_MALFORMED,
            "MALFORMED_REGISTRY",
            f"Unsupported legacy_tsv_policy: {legacy_tsv_policy!r}",
        )
    if not tsv_path.is_file():
        raise VerificationError(EXIT_MALFORMED, "MALFORMED_REGISTRY", f"Missing legacy ledger: {tsv_path}")

    tsv_bytes = tsv_path.read_bytes()
    tsv_sha256 = sha256_bytes(tsv_bytes)
    legacy_cfg = registry.get("legacy_tsv")
    enforce_frozen = check_frozen_hash or (legacy_tsv_policy == "frozen_ledger_integrity_only")
    if isinstance(legacy_cfg, dict) and enforce_frozen:
        frozen_sha = str(legacy_cfg.get("frozen_sha256", ""))
        if frozen_sha and tsv_sha256 != frozen_sha:
            raise VerificationError(
                EXIT_LEDGER_MISMATCH,
                "UNAUTHORIZED_BASELINE_CHANGE",
                f"{tsv_path.name} SHA-256 {tsv_sha256} != pinned frozen hash {frozen_sha}",
            )

    try:
        lines = tsv_bytes.decode("utf-8").splitlines()
    except UnicodeDecodeError as exc:
        raise VerificationError(EXIT_MALFORMED, "MALFORMED_REGISTRY", f"Invalid UTF-8 in {tsv_path}: {exc}") from exc

    if not lines or not lines[0].startswith("date\tcommit\tmd5_zcc2s\t"):
        raise VerificationError(EXIT_MALFORMED, "MALFORMED_REGISTRY", f"Malformed header in {tsv_path}")

    latest_matching_row: Optional[Tuple[int, str, str, str]] = None
    for idx, line in enumerate(lines[1:], start=2):
        if TSV_COMMENT_RE.match(line):
            continue
        parts = line.split("\t")
        if len(parts) < 6:
            raise VerificationError(
                EXIT_MALFORMED,
                "MALFORMED_REGISTRY",
                f"Malformed TSV row at line {idx} (expected >= 6 tab columns, got {len(parts)})",
            )
        if parts[0] == "REWRITE":
            continue
        row_hash = parts[2].strip()
        row_toolchain = parts[4].strip()
        row_uname = parts[5].strip().lower()
        if not HEX32_RE.match(row_hash):
            raise VerificationError(
                EXIT_MALFORMED,
                "MALFORMED_REGISTRY",
                f"Invalid MD5 digest at {tsv_path}:{idx}: {row_hash!r}",
            )
        env_match = (
            (env_kind == "azure" and "azure" in row_uname)
            or (env_kind == "aws" and "aws" in row_uname)
            or (env_kind == "wsl2" and ("wsl" in row_uname or "microsoft" in row_uname))
        )
        if not env_match:
            continue
        if toolchain_major_minor is not None:
            tm = GCC_VER_RE.search(row_toolchain)
            row_mm = f"{tm.group(1)}.{tm.group(2)}" if tm else ""
            if row_mm != toolchain_major_minor:
                continue
        latest_matching_row = (idx, row_hash, parts[5].strip(), row_toolchain)

    if legacy_tsv_policy == "frozen_ledger_integrity_only":
        return {
            "tsv_sha256": tsv_sha256,
            "policy": legacy_tsv_policy,
            "historical_row_line": latest_matching_row[0] if latest_matching_row else None,
            "historical_row_md5": latest_matching_row[1] if latest_matching_row else None,
            "historical_row_uname": latest_matching_row[2] if latest_matching_row else None,
            "historical_row_toolchain": latest_matching_row[3] if latest_matching_row else None,
        }

    if latest_matching_row is None:
        raise VerificationError(
            EXIT_UNQUALIFIED,
            "UNQUALIFIED_ENVIRONMENT",
            f"No legacy TSV baseline row for env_kind={env_kind!r} toolchain={toolchain_major_minor!r} in {tsv_path}",
        )

    if latest_matching_row[1] != expected_md5:
        raise VerificationError(
            EXIT_LEDGER_MISMATCH,
            "LEDGER_MISMATCH",
            f"Latest {env_kind} ({toolchain_major_minor or 'any'}) row in {tsv_path} "
            f"(L{latest_matching_row[0]}={latest_matching_row[1]}) "
            f"disagrees with active pinned MD5 {expected_md5}",
        )

    return {
        "tsv_sha256": tsv_sha256,
        "policy": legacy_tsv_policy,
        "latest_row_line": latest_matching_row[0],
        "latest_row_md5": latest_matching_row[1],
        "latest_row_uname": latest_matching_row[2],
        "latest_row_toolchain": latest_matching_row[3],
    }


def measure_stage_artifacts(
    stage2_path: Path,
    stage3_path: Path,
    checkout_root: Optional[str],
    min_lines: int = MIN_ASM_LINES,
) -> Dict[str, Any]:
    if not stage2_path.is_file() or not stage3_path.is_file():
        raise VerificationError(
            EXIT_STAGE_DIVERGENCE,
            "MISSING_ARTIFACT",
            f"Missing assembly output: stage2={stage2_path.is_file()} stage3={stage3_path.is_file()}",
        )

    b2 = stage2_path.read_bytes()
    b3 = stage3_path.read_bytes()
    if len(b2) == 0 or len(b3) == 0:
        raise VerificationError(EXIT_STAGE_DIVERGENCE, "EMPTY_ASSEMBLY", "Stage assembly output is 0 bytes.")
    if b2 != b3:
        raise VerificationError(
            EXIT_STAGE_DIVERGENCE,
            "STAGE2_STAGE3_DIVERGENCE",
            f"Stage2 ({sha256_bytes(b2)}) != Stage3 ({sha256_bytes(b3)}) — fixed-point failed.",
        )

    line_count = b2.count(b"\n")
    if line_count < min_lines:
        raise VerificationError(
            EXIT_STAGE_DIVERGENCE,
            "TRUNCATED_ASSEMBLY",
            f"Assembly line count {line_count} < minimum {min_lines}.",
        )

    norm_b2, repl_count = normalize_bootstrap_asm(b2, checkout_root=checkout_root)
    return {
        "bytes": len(b2),
        "lines": line_count,
        "raw_md5": md5_bytes(b2),
        "raw_sha256": sha256_bytes(b2),
        "normalized_sha256": sha256_bytes(norm_b2),
        "normalization_rule": NORMALIZER_ID,
        "normalized_replacements": repl_count,
        "stage2_equals_stage3": True,
        "_normalized_bytes": norm_b2,
    }


def write_normalized_asm(path: Optional[str], norm_bytes: Optional[bytes]) -> None:
    if not path or norm_bytes is None:
        return
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".{out.name}.tmp.{os.getpid()}")
    tmp.write_bytes(norm_bytes)
    os.replace(tmp, out)


def write_receipt(path: Optional[str], payload: Dict[str, Any]) -> None:
    if not path:
        return
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".{out.name}.tmp.{os.getpid()}")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    os.replace(tmp, out)


def cmd_verify(args: argparse.Namespace) -> int:
    registry_path = Path(args.registry)
    tsv_path = Path(args.legacy_tsv)
    norm_out_path = getattr(args, "normalized_out", None)
    provenance_info: Dict[str, Any] = {
        "commit": args.commit,
        "commit_full": getattr(args, "commit_full", "") or "",
        "tree_sha": getattr(args, "tree_sha", "") or "",
        "parents": [p for p in str(getattr(args, "parents", "") or "").split() if p],
        "github_sha": getattr(args, "github_sha", "") or "",
        "pr_head_sha": getattr(args, "pr_head_sha", "") or "",
        "pr_base_sha": getattr(args, "pr_base_sha", "") or "",
        "event_name": getattr(args, "event_name", "") or "",
        "run_id": getattr(args, "run_id", "") or "",
        "run_attempt": getattr(args, "run_attempt", "") or "",
    }
    receipt: Dict[str, Any] = {
        "schema_version": "synkrisis.verification_receipt.v1",
        "mode": "verify",
        "commit": args.commit,
        "provenance": provenance_info,
        "checkout_root": args.checkout_root,
        "registry_path": str(registry_path),
        "legacy_tsv_path": str(tsv_path),
        "status": "FAIL",
        "classification": "INTERNAL_ERROR",
    }
    tc_path = getattr(args, "toolchain_capsule", None)
    if tc_path and Path(tc_path).is_file():
        try:
            receipt["toolchain_capsule"] = json.loads(
                Path(tc_path).read_text(encoding="utf-8"),
                object_pairs_hook=_no_duplicate_keys_hook,
            )
        except VerificationError:
            raise
        except Exception as exc:
            receipt["toolchain_capsule_error"] = str(exc)

    try:
        gh_sha = provenance_info["github_sha"].lower()
        cm_full = provenance_info["commit_full"].lower()
        if gh_sha and cm_full and HEX40_RE.match(gh_sha) and HEX40_RE.match(cm_full) and gh_sha != cm_full:
            raise VerificationError(
                EXIT_MALFORMED,
                "PROVENANCE_MISMATCH",
                f"Checked-out HEAD {cm_full} != GITHUB_SHA {gh_sha}",
            )

        registry = load_and_validate_registry(registry_path)
        env_id, env_meta = resolve_environment_fingerprint(args.uname, args.cc_version)
        receipt["environment"] = env_meta

        meas = measure_stage_artifacts(
            Path(args.stage2_s),
            Path(args.stage3_s),
            checkout_root=args.checkout_root,
            min_lines=args.min_lines,
        )
        norm_bytes = meas.pop("_normalized_bytes", None)
        write_normalized_asm(norm_out_path, norm_bytes)
        if args.stage2_bin and args.stage3_bin:
            p2b, p3b = Path(args.stage2_bin), Path(args.stage3_bin)
            if not p2b.is_file() or not p3b.is_file():
                raise VerificationError(EXIT_STAGE_DIVERGENCE, "MISSING_BINARY", "Stage2/3 binary missing.")
            bb2, bb3 = p2b.read_bytes(), p3b.read_bytes()
            if bb2 != bb3:
                raise VerificationError(EXIT_STAGE_DIVERGENCE, "STAGE2_STAGE3_BIN_DIVERGENCE", "Stage2 != Stage3 binary.")
            meas["stage2_bin_sha256"] = sha256_bytes(bb2)
        receipt["measured"] = meas

        envs = registry["environments"]
        if env_id not in envs:
            raise VerificationError(
                EXIT_UNQUALIFIED,
                "UNQUALIFIED_ENVIRONMENT",
                f"No active pinned baseline registered for environment {env_id!r}",
            )
        expected = envs[env_id]
        for id_key in ("env_kind", "arch", "compiler_family", "compiler_major_minor"):
            if expected.get(id_key) != env_meta.get(id_key):
                raise VerificationError(
                    EXIT_UNQUALIFIED,
                    "UNQUALIFIED_ENVIRONMENT",
                    f"Environment identity mismatch for {env_id!r} on {id_key}: "
                    f"measured={env_meta.get(id_key)!r} != expected={expected.get(id_key)!r}",
                )
        if expected.get("compiler_patch") is not None and str(expected.get("compiler_patch")) != env_meta.get("compiler_patch"):
            raise VerificationError(
                EXIT_UNQUALIFIED,
                "UNQUALIFIED_ENVIRONMENT",
                f"Compiler patch mismatch for {env_id!r}: "
                f"measured={env_meta.get('compiler_patch')!r} != expected={expected.get('compiler_patch')!r}",
            )

        receipt["expected"] = {
            "raw_md5": expected["raw_md5"],
            "raw_sha256": expected["raw_sha256"],
            "normalized_sha256": expected["normalized_sha256"],
            "elisions": expected["elisions"],
        }

        if not args.skip_tsv_check:
            tsv_info = validate_legacy_tsv(
                registry,
                tsv_path,
                env_meta["env_kind"],
                expected["raw_md5"],
                check_frozen_hash=not args.allow_custom_tsv_hash,
                toolchain_major_minor=env_meta["compiler_major_minor"],
                legacy_tsv_policy=expected.get("legacy_tsv_policy", "match_toolchain_latest"),
            )
            receipt["legacy_tsv"] = tsv_info

        mismatches: List[str] = []
        if meas["raw_md5"] != expected["raw_md5"]:
            mismatches.append(f"raw_md5 {meas['raw_md5']} != {expected['raw_md5']}")
        if meas["raw_sha256"] != expected["raw_sha256"]:
            mismatches.append(f"raw_sha256 {meas['raw_sha256']} != {expected['raw_sha256']}")
        if meas["normalized_sha256"] != expected["normalized_sha256"]:
            mismatches.append(f"normalized_sha256 {meas['normalized_sha256']} != {expected['normalized_sha256']}")

        if mismatches:
            raise VerificationError(
                EXIT_DRIFT,
                "DRIFT_DETECTED",
                "Active pinned baseline mismatch: " + "; ".join(mismatches),
            )

        receipt["status"] = "PASS"
        receipt["classification"] = "VERIFIED_ACTIVE_BASELINE"
        write_receipt(args.receipt_out, receipt)
        print(f"ENV_PROFILE: {env_id}")
        print(f"BOOTSTRAP HASH: {meas['raw_md5']}  commit={args.commit}  elisions={args.elisions}  check_only=1")
        print(f"BOOTSTRAP SHA256: {meas['raw_sha256']}")
        print(f"BOOTSTRAP NORM_SHA256: {meas['normalized_sha256']}")
        print(f"TOOLCHAIN: {env_meta['compiler_version']} | {env_meta['uname_srm']}")
        if provenance_info["commit_full"] or provenance_info["tree_sha"]:
            print(
                f"PROVENANCE: commit={provenance_info['commit_full'] or args.commit} "
                f"tree={provenance_info['tree_sha']} pr_head={provenance_info['pr_head_sha']} "
                f"pr_base={provenance_info['pr_base_sha']}"
            )
        print("BOOTSTRAP_HASH_EXIT=0 (verified active pinned MD5 + SHA256 + normalized SHA256)")
        return EXIT_OK

    except VerificationError as err:
        if "measured" not in receipt and err.code == EXIT_UNQUALIFIED:
            try:
                diag_meas = measure_stage_artifacts(
                    Path(args.stage2_s),
                    Path(args.stage3_s),
                    checkout_root=args.checkout_root,
                    min_lines=args.min_lines,
                )
                norm_bytes = diag_meas.pop("_normalized_bytes", None)
                write_normalized_asm(norm_out_path, norm_bytes)
                if args.stage2_bin and args.stage3_bin:
                    p2b, p3b = Path(args.stage2_bin), Path(args.stage3_bin)
                    if p2b.is_file() and p3b.is_file():
                        bb2, bb3 = p2b.read_bytes(), p3b.read_bytes()
                        if bb2 == bb3:
                            diag_meas["stage2_bin_sha256"] = sha256_bytes(bb2)
                receipt["measured"] = diag_meas
            except VerificationError:
                pass
        receipt["status"] = "FAIL"
        receipt["classification"] = err.classification
        receipt["error"] = err.message
        write_receipt(args.receipt_out, receipt)
        meas_out = receipt.get("measured")
        if isinstance(meas_out, dict):
            env_out = receipt.get("environment")
            if isinstance(env_out, dict):
                print(f"MEASURED_ENV_PROFILE: {env_out.get('env_id', '')}")
                print(f"MEASURED_TOOLCHAIN: {env_out.get('compiler_version', '')} | {env_out.get('uname_srm', '')}")
            print(f"MEASURED_MD5: {meas_out['raw_md5']}")
            print(f"MEASURED_SHA256: {meas_out['raw_sha256']}")
            print(f"MEASURED_NORM_SHA256: {meas_out['normalized_sha256']}")
            print(
                f"MEASURED_BYTES: {meas_out['bytes']}  MEASURED_LINES: {meas_out['lines']}  "
                f"MEASURED_REPLACEMENTS: {meas_out['normalized_replacements']}"
            )
            if meas_out.get("stage2_bin_sha256"):
                print(f"MEASURED_STAGE2_BIN_SHA256: {meas_out['stage2_bin_sha256']}")
        print(f"{err.classification}: {err.message}", file=sys.stderr)
        print(f"{err.classification}: {err.message}")
        print(f"BOOTSTRAP_HASH_EXIT={err.code}")
        return err.code


def cmd_enroll(args: argparse.Namespace) -> int:
    registry_path = Path(args.registry)
    try:
        registry = load_and_validate_registry(registry_path)
        env_id, env_meta = resolve_environment_fingerprint(args.uname, args.cc_version)
        meas = measure_stage_artifacts(
            Path(args.stage2_s),
            Path(args.stage3_s),
            checkout_root=args.checkout_root,
            min_lines=args.min_lines,
        )
        meas.pop("_normalized_bytes", None)
        envs = registry["environments"]
        if env_id in envs:
            cur = envs[env_id]
            same = (
                cur["raw_md5"] == meas["raw_md5"]
                and cur["raw_sha256"] == meas["raw_sha256"]
                and cur["normalized_sha256"] == meas["normalized_sha256"]
            )
            if same:
                print(f"ALREADY_ENROLLED: {env_id} matches existing active digests.")
                return EXIT_OK
            if not args.allow_update:
                raise VerificationError(
                    EXIT_ENROLLMENT_REFUSED,
                    "ENROLLMENT_REFUSED",
                    f"Active baseline already locked for {env_id}; pass --allow-update explicitly to update.",
                )

        envs[env_id] = {
            "env_kind": env_meta["env_kind"],
            "arch": env_meta["arch"],
            "compiler_family": env_meta["compiler_family"],
            "compiler_major_minor": env_meta["compiler_major_minor"],
            "compiler_patch": env_meta["compiler_patch"],
            "compiler_version": env_meta["compiler_version"],
            "legacy_tsv_policy": getattr(args, "legacy_tsv_policy", "match_toolchain_latest"),
            "uname_sample": env_meta["uname_srm"],
            "checkout_root": args.checkout_root or "",
            "raw_md5": meas["raw_md5"],
            "raw_sha256": meas["raw_sha256"],
            "normalized_sha256": meas["normalized_sha256"],
            "elisions": int(args.elisions) if str(args.elisions).isdigit() else 0,
            "enrolled_commit": args.commit,
            "enrolled_at": args.timestamp,
            "provenance": args.comment or "explicit --enroll invocation",
        }
        tmp = registry_path.with_name(f".{registry_path.name}.tmp.{os.getpid()}")
        tmp.write_text(json.dumps(registry, indent=2, sort_keys=False) + "\n", encoding="utf-8")
        os.replace(tmp, registry_path)
        print(f"ENROLLED: {env_id} md5={meas['raw_md5']} sha256={meas['raw_sha256']} norm={meas['normalized_sha256']}")
        return EXIT_OK
    except VerificationError as err:
        print(f"{err.classification}: {err.message}", file=sys.stderr)
        return err.code


def cmd_compare(args: argparse.Namespace) -> int:
    try:
        r1 = json.loads(Path(args.receipt_a).read_text(encoding="utf-8"), object_pairs_hook=_no_duplicate_keys_hook)
        r2 = json.loads(Path(args.receipt_b).read_text(encoding="utf-8"), object_pairs_hook=_no_duplicate_keys_hook)
    except Exception as exc:
        print(f"MALFORMED_RECEIPT: {exc}", file=sys.stderr)
        return EXIT_MALFORMED

    for label, rec in (("receipt_a", r1), ("receipt_b", r2)):
        if rec.get("status") != "PASS":
            print(f"UNQUALIFIED_RECEIPT: {label} status={rec.get('status')!r}", file=sys.stderr)
            return EXIT_UNQUALIFIED

    m1, m2 = r1.get("measured", {}), r2.get("measured", {})
    n1, n2 = m1.get("normalized_sha256"), m2.get("normalized_sha256")
    if not HEX64_RE.match(str(n1 or "")) or not HEX64_RE.match(str(n2 or "")):
        print("MALFORMED_RECEIPT: missing normalized_sha256", file=sys.stderr)
        return EXIT_MALFORMED
    if n1 != n2:
        print(f"NORMALIZED_DIVERGENCE: {n1} != {n2}", file=sys.stderr)
        return EXIT_DRIFT

    asm_a = getattr(args, "asm_a", None)
    asm_b = getattr(args, "asm_b", None)
    if asm_a and asm_b:
        pa, pb = Path(asm_a), Path(asm_b)
        if not pa.is_file() or not pb.is_file():
            print("MALFORMED_RECEIPT: missing --asm-a or --asm-b file", file=sys.stderr)
            return EXIT_MALFORMED
        ba, bb = pa.read_bytes(), pb.read_bytes()
        if ba != bb or sha256_bytes(ba) != n1:
            print("NORMALIZED_ASM_BYTE_MISMATCH", file=sys.stderr)
            return EXIT_DRIFT

    print(
        f"CROSS_ENV_NORMALIZED_MATCH: normalized_sha256={n1} "
        f"raw_a={m1.get('raw_sha256')} raw_b={m2.get('raw_sha256')}"
    )
    return EXIT_OK


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description="SYNKRISIS OMEGA Bootstrap Verifier")
    sub = p.add_subparsers(dest="cmd", required=True)

    for subname in ("verify", "enroll"):
        sp = sub.add_parser(subname)
        sp.add_argument("--stage2-s", required=True)
        sp.add_argument("--stage3-s", required=True)
        sp.add_argument("--stage2-bin")
        sp.add_argument("--stage3-bin")
        sp.add_argument("--registry", required=True)
        sp.add_argument("--legacy-tsv", required=True)
        sp.add_argument("--uname", required=True)
        sp.add_argument("--cc-version", required=True)
        sp.add_argument("--checkout-root")
        sp.add_argument("--commit", default="HEAD")
        sp.add_argument("--elisions", default="0")
        sp.add_argument("--min-lines", type=int, default=MIN_ASM_LINES)
        if subname == "verify":
            sp.add_argument("--receipt-out")
            sp.add_argument("--normalized-out")
            sp.add_argument("--toolchain-capsule")
            sp.add_argument("--commit-full", default="")
            sp.add_argument("--tree-sha", default="")
            sp.add_argument("--parents", default="")
            sp.add_argument("--github-sha", default="")
            sp.add_argument("--pr-head-sha", default="")
            sp.add_argument("--pr-base-sha", default="")
            sp.add_argument("--event-name", default="")
            sp.add_argument("--run-id", default="")
            sp.add_argument("--run-attempt", default="")
            sp.add_argument("--skip-tsv-check", action="store_true")
            sp.add_argument("--allow-custom-tsv-hash", action="store_true")
        else:
            sp.add_argument("--timestamp", required=True)
            sp.add_argument("--comment", default="")
            sp.add_argument("--allow-update", action="store_true")
            sp.add_argument(
                "--legacy-tsv-policy",
                default="match_toolchain_latest",
                choices=VALID_TSV_POLICIES,
            )

    cp = sub.add_parser("compare")
    cp.add_argument("receipt_a")
    cp.add_argument("receipt_b")
    cp.add_argument("--asm-a")
    cp.add_argument("--asm-b")

    args = p.parse_args(argv)
    if args.cmd == "verify":
        return cmd_verify(args)
    if args.cmd == "enroll":
        return cmd_enroll(args)
    return cmd_compare(args)


if __name__ == "__main__":
    sys.exit(main())
