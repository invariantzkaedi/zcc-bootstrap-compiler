#!/usr/bin/env python3
"""
ZKAEDI SPHRAGIS OMEGA III (MARTYRIA) — Standalone Independent Artifact & Provenance Verifier.

Strictly isolated from producer and collector modules: imports Python stdlib (plus optional
external `cryptography` library or `openssl` binary) ONLY. Never imports `sign_release_artifacts`,
`sphragis_provenance`, or `sphragis_evidence_collector`.
"""
from __future__ import annotations

import argparse
import base64
import datetime
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any

DOMAIN_SEPARATOR = "ZKAEDI-SPHRAGIS-MANIFEST-V2"
MANIFEST_SCHEMA_V2 = "zkaedi.sphragis.manifest.v2"
SIGNATURE_SCHEMA_V2 = "zkaedi.sphragis.signature.v2"
TRUST_ROOTS_SCHEMA_V1 = "zkaedi.sphragis.trust-roots.v1"
ACCEPTANCE_POLICY_SCHEMA_V1 = "zkaedi.sphragis.acceptance-policy.v1"
EXECUTION_RECEIPT_SCHEMA_V1 = "zkaedi.sphragis.execution_receipt.v1"
HOSTED_RECEIPT_SCHEMA_V1 = "zkaedi.sphragis.hosted_attestation_receipt.v1"
COLLECTOR_BOUNDARY = "host_independent_of_monitored_workload"
DEFAULT_OIDC_ISSUER = "https://token.actions.githubusercontent.com"
IN_TOTO_STATEMENT_V1 = "https://in-toto.io/Statement/v1"
SLSA_PROVENANCE_V1 = "https://slsa.dev/provenance/v1"

MAX_CONTROL_JSON_BYTES = 1_048_576
MAX_ARTIFACT_FILE_BYTES = 64 * 1024 * 1024
MAX_TOTAL_BUNDLE_BYTES = 128 * 1024 * 1024
MAX_BUNDLE_FILES = 256
MAX_DIR_DEPTH = 8

ED25519_SPKI_DER_PREFIX = bytes.fromhex("302a300506032b6570032100")
PRIVATE_KEY_HEADER_RE = re.compile(rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")
PUBLIC_KEY_FIELD_NAMES = {"public_key", "public_key_pem", "trusted_keys", "trust_roots"}
FORBIDDEN_KEY_EXTENSIONS = {".pem", ".pub", ".key", ".p8"}
ISO_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z$")
COMMIT_HEX_RE = re.compile(r"^[0-9a-f]{40}$")
ZCC_SHA_LINE_RE = re.compile(r"^([0-9a-fA-F]{64})\s+(\S+)$")

MANIFEST_V2_REQUIRED_KEYS = {
    "version",
    "schema",
    "bundle_hash",
    "signing_algorithm",
    "key_id",
    "key_class",
    "non_production_key",
    "signed_at_utc",
    "provenance_path",
    "provenance_sha256",
    "excluded_from_bundle_hash",
    "artifacts",
}
MANIFEST_V2_AUTHENTIKOS_LEGACY_KEYS = {
    "version",
    "schema",
    "bundle_hash",
    "signing_algorithm",
    "key_id",
    "signed_at_utc",
    "provenance_path",
    "provenance_sha256",
    "excluded_from_bundle_hash",
    "artifacts",
}
SIGNATURE_V2_REQUIRED_KEYS = {
    "schema",
    "algorithm",
    "domain_separator",
    "key_id",
    "key_class",
    "non_production_key",
    "signed_at_utc",
    "manifest_sha256",
    "manifest_canonical_sha256",
    "signature_b64",
    "informational",
}
SIGNATURE_V2_AUTHENTIKOS_LEGACY_KEYS = {
    "schema",
    "algorithm",
    "domain_separator",
    "key_id",
    "non_production_key",
    "signed_at_utc",
    "manifest_path",
    "manifest_sha256",
    "manifest_canonical_sha256",
    "signature_b64",
    "crypto_backend",
    "crypto_version",
}
TRUST_ROOTS_ALLOWED_KEYS = {"schema", "trusted_keys"}
TRUST_ROOT_ENTRY_ALLOWED_KEYS = {
    "key_id",
    "public_key_pem",
    "status",
    "not_before_utc",
    "not_after_utc",
    "allowed_repositories",
    "non_production_allowed",
    "key_class",
    "revoked_at_utc",
    "revocation_reason",
}
ACCEPTANCE_POLICY_ALLOWED_KEYS = {
    "schema",
    "mode",
    "repository",
    "source_commit",
    "workload_contract_id",
    "policy_hash",
    "max_runtime_seconds",
    "executing_zcc_sha256",
    "expected_observations",
    "expected_workflows",
    "require_independent_collector",
    "require_hosted_attestation",
    "expected_workflow_ref",
    "expected_oidc_issuer",
}
ACCEPTANCE_POLICY_BASE_REQUIRED = {
    "schema",
    "mode",
    "repository",
    "source_commit",
    "workload_contract_id",
    "require_hosted_attestation",
}
PROVENANCE_ALLOWED_KEYS = {"_type", "subject", "predicateType", "predicate"}

MANDATORY_GATE_NAMES = (
    "manifest_schema_and_version",
    "bundle_hash",
    "artifact_inventory",
    "symlink_and_custody_hygiene",
    "trust_roots_external_boundary",
    "trust_roots_schema",
    "signature_envelope",
    "key_lifecycle_and_authorization",
    "ed25519_signature",
    "provenance_statement",
    "provenance_subjects",
    "provenance_bindings",
    "compiler_identity_f03",
    "observed_operational_evidence_f02_f04",
)


def _canonical_json_bytes(obj: Any) -> bytes:
    return json.dumps(
        obj,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def _no_dup_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in pairs:
        if k in out:
            raise ValueError(f"Duplicate JSON key rejected: {k!r}")
        out[k] = v
    return out


def _reject_const(val: str) -> Any:
    raise ValueError(f"Non-standard JSON constant rejected: {val!r}")


def _strict_json_loads(raw_bytes: bytes, label: str, max_bytes: int = MAX_CONTROL_JSON_BYTES) -> Any:
    if len(raw_bytes) > max_bytes:
        raise ValueError(f"{label} exceeds size limit ({len(raw_bytes)} > {max_bytes} bytes)")
    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{label} invalid UTF-8: {exc}") from exc
    return json.loads(
        text,
        object_pairs_hook=_no_dup_pairs,
        parse_constant=_reject_const,
    )


def _parse_utc_iso(ts: Any, label: str) -> datetime.datetime:
    if not isinstance(ts, str) or not ISO_UTC_RE.match(ts):
        raise ValueError(f"{label} must match strict ISO-8601 UTC format '...Z': {ts!r}")
    dt = datetime.datetime.fromisoformat(ts[:-1] + "+00:00")
    if dt.tzinfo is None:
        raise ValueError(f"{label} missing timezone info: {ts!r}")
    return dt


def _normalize_sha256_hex(raw: Any, label: str) -> str:
    if not isinstance(raw, str):
        raise ValueError(f"{label} must be a string")
    s = raw.strip().lower()
    if s.startswith("sha256:"):
        s = s[7:]
    if len(s) != 64 or any(c not in "0123456789abcdef" for c in s):
        raise ValueError(f"Invalid SHA-256 hex for {label}: {raw!r}")
    return s


def _has_symlink_component(path: Path) -> bool:
    cur = path.absolute()
    for node in (cur, *cur.parents):
        try:
            if node.is_symlink():
                return True
        except OSError:
            return True
    return False


def _find_openssl_bin() -> str | None:
    env_bin = os.environ.get("SPHRAGIS_OPENSSL_BIN")
    if env_bin:
        p = Path(env_bin)
        if not p.is_absolute() or _has_symlink_component(p) or not p.is_file():
            raise ValueError(f"Unsafe SPHRAGIS_OPENSSL_BIN override: {env_bin!r}")
        return str(p)
    found = shutil.which("openssl")
    if found:
        return found
    if os.name == "nt":
        for cand in (
            r"C:\Program Files\Git\usr\bin\openssl.exe",
            r"C:\Program Files\OpenSSL-Win64\bin\openssl.exe",
        ):
            if Path(cand).is_file():
                return cand
    return None


def _resolve_crypto_backend(requested: str) -> tuple[str, str]:
    req = (requested or "auto").strip().lower()
    if req not in ("auto", "cryptography", "openssl"):
        raise ValueError(f"Unsupported --crypto-backend: {requested!r}")
    if req in ("auto", "cryptography"):
        try:
            import cryptography
            from cryptography.hazmat.primitives.asymmetric import ed25519  # noqa: F401

            return ("cryptography", f"cryptography/{cryptography.__version__}")
        except ImportError:
            if req == "cryptography":
                raise RuntimeError("Requested cryptography backend is unavailable")
    ossl = _find_openssl_bin()
    if ossl:
        p = subprocess.run([ossl, "version"], capture_output=True, text=True, timeout=10)
        if p.returncode == 0 and p.stdout.strip():
            return ("openssl", p.stdout.strip())
    raise RuntimeError("No Ed25519 verification backend (cryptography or openssl) available")


def _derive_key_id_from_public_pem(pub_pem_str: str) -> str:
    if not isinstance(pub_pem_str, str):
        raise ValueError("public_key_pem must be a PEM string")
    lines = [ln.strip() for ln in pub_pem_str.splitlines() if ln.strip()]
    begin = "-----BEGIN PUBLIC KEY-----"
    end = "-----END PUBLIC KEY-----"
    if begin not in lines or end not in lines:
        raise ValueError("public_key_pem missing PUBLIC KEY PEM markers")
    i0 = lines.index(begin)
    i1 = lines.index(end)
    if i1 <= i0 + 1:
        raise ValueError("public_key_pem has empty body")
    der = base64.b64decode("".join(lines[i0 + 1 : i1]), validate=True)
    if len(der) != 44 or not der.startswith(ED25519_SPKI_DER_PREFIX):
        raise ValueError("public_key_pem is not an Ed25519 SPKI key")
    return f"ed25519:sha256:{hashlib.sha256(der).hexdigest()}"


def _verify_ed25519_signature(
    message: bytes,
    signature_bytes: bytes,
    pub_pem_bytes: bytes,
    requested_backend: str,
) -> tuple[bool, str, str]:
    backend, version = _resolve_crypto_backend(requested_backend)
    if len(signature_bytes) != 64:
        return False, backend, version

    if backend == "cryptography":
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

        pub = serialization.load_pem_public_key(pub_pem_bytes)
        if not isinstance(pub, Ed25519PublicKey):
            raise ValueError("Trusted key is not an Ed25519 public key")
        try:
            pub.verify(signature_bytes, message)
            return True, backend, version
        except InvalidSignature:
            return False, backend, version

    ossl = _find_openssl_bin()
    if not ossl:
        raise RuntimeError("OpenSSL binary unavailable")
    with tempfile.TemporaryDirectory() as td:
        pub_p = Path(td) / "pub.pem"
        msg_p = Path(td) / "msg.bin"
        sig_p = Path(td) / "sig.bin"
        pub_p.write_bytes(pub_pem_bytes)
        msg_p.write_bytes(message)
        sig_p.write_bytes(signature_bytes)
        proc = subprocess.run(
            [
                ossl,
                "pkeyutl",
                "-verify",
                "-rawin",
                "-pubin",
                "-inkey",
                str(pub_p),
                "-sigfile",
                str(sig_p),
                "-in",
                str(msg_p),
            ],
            capture_output=True,
            timeout=15,
        )
        return (proc.returncode == 0), backend, version


def _is_within(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def _normalize_manifest_relpath(raw_path: Any, bundle_name: str) -> str | None:
    if not isinstance(raw_path, str) or not raw_path or "\\" in raw_path or raw_path.startswith("/"):
        return None
    posix = PurePosixPath(raw_path)
    parts = posix.parts
    if not parts or ".." in parts or "." in parts:
        return None
    if parts[0] == bundle_name:
        parts = parts[1:]
    if not parts:
        return None
    return f"{bundle_name}/{PurePosixPath(*parts).as_posix()}"


def _snapshot_bundle_immutable(
    bundle_dir: Path,
    max_files: int = MAX_BUNDLE_FILES,
    max_file_bytes: int = MAX_ARTIFACT_FILE_BYTES,
    max_total_bytes: int = MAX_TOTAL_BUNDLE_BYTES,
    max_dir_depth: int = MAX_DIR_DEPTH,
) -> tuple[dict[str, bytes] | None, dict[str, Any], list[str]]:
    """Capture a bounded single-pass immutable in-memory snapshot (`AK-07`, `G03`)."""
    errs: list[str] = []
    stats = {"file_count": 0, "total_bytes": 0, "max_observed_depth": 0}
    if _has_symlink_component(bundle_dir) or not bundle_dir.exists() or not bundle_dir.is_dir():
        return None, stats, [f"BUNDLE_DIR_INVALID_OR_SYMLINK: {bundle_dir}"]

    snapshot: dict[str, bytes] = {}
    root = bundle_dir.resolve()
    stack: list[tuple[Path, int]] = [(root, 0)]
    file_count = 0
    total_bytes = 0

    while stack:
        cur, depth = stack.pop()
        stats["max_observed_depth"] = max(stats["max_observed_depth"], depth)
        if depth > max_dir_depth:
            errs.append(f"BUNDLE_DIR_DEPTH_EXCEEDED: depth={depth} > max_dir_depth={max_dir_depth}")
            return snapshot, stats, errs
        try:
            entries = sorted(cur.iterdir(), key=lambda p: p.name)
        except OSError as exc:
            errs.append(f"BUNDLE_DIR_READ_ERROR: {exc}")
            continue
        for entry in entries:
            if entry.is_symlink():
                errs.append(f"SYMLINK_FORBIDDEN_IN_BUNDLE: {entry.relative_to(root).as_posix()}")
                continue
            if entry.is_dir():
                if depth + 1 > max_dir_depth:
                    errs.append(f"BUNDLE_DIR_DEPTH_EXCEEDED: {entry.relative_to(root).as_posix()} > {max_dir_depth}")
                    return snapshot, stats, errs
                stack.append((entry, depth + 1))
                continue
            if not entry.is_file():
                errs.append(f"NON_REGULAR_FILE_FORBIDDEN_IN_BUNDLE: {entry.relative_to(root).as_posix()}")
                continue
            file_count += 1
            if file_count > max_files:
                errs.append(f"BUNDLE_FILE_COUNT_EXCEEDED: > {max_files}")
                return snapshot, stats, errs
            rel_posix = entry.relative_to(root).as_posix()
            key = f"{bundle_dir.name}/{rel_posix}"
            try:
                sz = entry.stat().st_size
                if sz > max_file_bytes:
                    errs.append(f"ARTIFACT_FILE_TOO_LARGE: {key} ({sz} > {max_file_bytes})")
                    continue
                if total_bytes + sz > max_total_bytes:
                    errs.append(
                        f"BUNDLE_TOTAL_BYTES_EXCEEDED: {total_bytes + sz} > max_total_bundle_bytes={max_total_bytes}"
                    )
                    return snapshot, stats, errs
                raw = entry.read_bytes()
                total_bytes += len(raw)
                snapshot[key] = raw
            except OSError as exc:
                errs.append(f"ARTIFACT_READ_ERROR: {key}: {exc}")

    stats["file_count"] = file_count
    stats["total_bytes"] = total_bytes
    return snapshot, stats, errs


def _check_raw_timings_from_report(
    report: dict[str, Any], max_runtime_seconds: float
) -> tuple[bool, list[float], list[str]]:
    errors: list[str] = []
    timings: list[tuple[str, float]] = []

    bt = report.get("baseline_timing")
    if isinstance(bt, dict) and "wall_time_s" in bt:
        val = bt.get("wall_time_s")
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
            errors.append(f"F02_INVALID_TIMING: baseline_timing.wall_time_s={val!r}")
        else:
            timings.append(("baseline", float(val)))

    gens = report.get("generations")
    if isinstance(gens, list):
        for idx, g in enumerate(gens):
            if not isinstance(g, dict):
                errors.append(f"F02_INVALID_GENERATION_ENTRY: index={idx}")
                continue
            if "wall_time_s" in g:
                val = g.get("wall_time_s")
                if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
                    errors.append(f"F02_INVALID_TIMING: generations[{idx}].wall_time_s={val!r}")
                else:
                    timings.append((str(g.get("name", f"gen_{idx}")), float(val)))

    obs_list = report.get("observations")
    if isinstance(obs_list, list):
        for idx, ob in enumerate(obs_list):
            if isinstance(ob, dict) and "wall_time_s" in ob:
                val = ob.get("wall_time_s")
                if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
                    errors.append(f"F02_INVALID_TIMING: observations[{idx}].wall_time_s={val!r}")
                else:
                    timings.append((str(ob.get("id", f"obs_{idx}")), float(val)))

    ts_list = report.get("timings_s")
    if isinstance(ts_list, list):
        for idx, val in enumerate(ts_list):
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
                errors.append(f"F02_INVALID_TIMING: timings_s[{idx}]={val!r}")
            else:
                timings.append((f"timings_s[{idx}]", float(val)))

    if not timings:
        errors.append("F02_MISSING_RAW_PER_EXECUTION_TIMINGS: operational qualification requires finite per-exec timings")

    exceeded = []
    for label, sec in timings:
        if sec <= 0.0:
            errors.append(f"F02_NON_POSITIVE_TIMING: {label}={sec}")
        if sec > max_runtime_seconds:
            exceeded.append(f"{label}={sec:.4f}s>{max_runtime_seconds:.4f}s")
            errors.append(f"F02_TIMING_BUDGET_EXCEEDED: {label}={sec:.4f}s > {max_runtime_seconds:.4f}s")

    claimed_budget_ok = report.get("within_10s_policy_budget")
    if claimed_budget_ok is True and exceeded:
        errors.append(
            "F02_BOOLEAN_CONTRADICTION: report claims within_10s_policy_budget=true despite raw exceedance"
        )

    return (len(errors) == 0), [t for _, t in timings], errors


def _load_and_validate_acceptance_policy(
    policy_path: Path, bundle_dir: Path
) -> tuple[dict[str, Any] | None, list[str]]:
    errs: list[str] = []
    bundle_parent = bundle_dir.parent if bundle_dir.name == "release_artifacts" else bundle_dir
    if _has_symlink_component(policy_path) or not policy_path.exists() or not policy_path.is_file():
        return None, [f"INVALID_OR_SYMLINK_ACCEPTANCE_POLICY: {policy_path}"]
    if _is_within(policy_path, bundle_dir) or _is_within(policy_path, bundle_parent):
        return None, [f"ACCEPTANCE_POLICY_MUST_BE_OUTSIDE_BUNDLE: {policy_path}"]
    try:
        pol = _strict_json_loads(policy_path.read_bytes(), "acceptance_policy.json", MAX_CONTROL_JSON_BYTES)
    except Exception as exc:
        return None, [f"INVALID_ACCEPTANCE_POLICY_JSON: {exc}"]
    if not isinstance(pol, dict):
        return None, ["ACCEPTANCE_POLICY_ROOT_NOT_OBJECT"]
    extra = set(pol.keys()) - ACCEPTANCE_POLICY_ALLOWED_KEYS
    missing = ACCEPTANCE_POLICY_BASE_REQUIRED - set(pol.keys())
    if extra:
        errs.append(f"ACCEPTANCE_POLICY_UNEXPECTED_FIELDS: {sorted(extra)}")
    if missing:
        errs.append(f"ACCEPTANCE_POLICY_MISSING_FIELDS: {sorted(missing)}")
    if pol.get("schema") != ACCEPTANCE_POLICY_SCHEMA_V1:
        errs.append(f"INVALID_ACCEPTANCE_POLICY_SCHEMA: {pol.get('schema')!r}")
    pmode = pol.get("mode")
    if pmode not in ("generic", "operational", "hosted_operational"):
        errs.append(f"INVALID_ACCEPTANCE_POLICY_MODE: {pmode!r}")
    if type(pol.get("require_hosted_attestation")) is not bool:
        errs.append("ACCEPTANCE_POLICY_REQUIRE_HOSTED_MUST_BE_BOOL")
    if pmode in ("operational", "hosted_operational"):
        op_req = {
            "policy_hash",
            "max_runtime_seconds",
            "executing_zcc_sha256",
            "expected_observations",
            "expected_workflows",
            "require_independent_collector",
        }
        missing_op = op_req - set(pol.keys())
        if missing_op:
            errs.append(f"OPERATIONAL_ACCEPTANCE_POLICY_MISSING_EXPECTATIONS: {sorted(missing_op)}")
        if "require_independent_collector" in pol and type(pol.get("require_independent_collector")) is not bool:
            errs.append("ACCEPTANCE_POLICY_REQUIRE_COLLECTOR_MUST_BE_BOOL")
    if pmode == "hosted_operational" or pol.get("require_hosted_attestation") is True:
        ewf = pol.get("expected_workflow_ref")
        if not isinstance(ewf, str) or not ewf.strip():
            errs.append("EP03_HOSTED_POLICY_MISSING_EXPECTED_WORKFLOW_REF")
    return pol, errs


def _verify_single_hosted_subject_via_gh(
    *,
    gh_bin: str,
    subject_file: Path,
    subject_rel: str,
    expected_hex: str,
    expected_repo: str,
    expected_commit: str,
    expected_workflow_ref: str,
    expected_oidc_issuer: str,
    sigstore_bundle_path: Path | None,
) -> tuple[dict[str, Any] | None, str | None]:
    if _has_symlink_component(subject_file) or not subject_file.is_file():
        return None, f"EP01_LIVE_SUBJECT_MISSING_OR_SYMLINK: {subject_rel}"
    disk_hex = hashlib.sha256(subject_file.read_bytes()).hexdigest()
    if disk_hex != expected_hex:
        return None, f"EP01_LIVE_SUBJECT_TOCTOU_MISMATCH: {subject_rel}"

    cmd = [
        gh_bin,
        "attestation",
        "verify",
        str(subject_file),
        "--repo",
        expected_repo,
        "--signer-workflow",
        expected_workflow_ref,
        "--predicate-type",
        SLSA_PROVENANCE_V1,
        "--format",
        "json",
    ]
    if sigstore_bundle_path is not None:
        cmd.extend(["--bundle", str(sigstore_bundle_path)])

    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        return None, f"EP01_GH_ATTEST_VERIFY_FAILED {subject_rel}: rc={proc.returncode} {proc.stderr.strip()}"
    try:
        records = json.loads(proc.stdout)
    except Exception as exc:
        return None, f"EP01_GH_ATTEST_INVALID_JSON {subject_rel}: {exc}"
    if not isinstance(records, list) or not records:
        return None, f"EP01_GH_ATTEST_EMPTY_RECORDS: {subject_rel}"

    exp_cert_prefix = f"https://github.com/{expected_workflow_ref}"
    exp_repo_uri = f"https://github.com/{expected_repo}".rstrip("/")
    for rec in records:
        if not isinstance(rec, dict):
            continue
        ver_res = rec.get("verificationResult") if isinstance(rec.get("verificationResult"), dict) else {}
        sig = ver_res.get("signature") if isinstance(ver_res.get("signature"), dict) else {}
        cert = sig.get("certificate") if isinstance(sig.get("certificate"), dict) else {}
        stmt = ver_res.get("statement") if isinstance(ver_res.get("statement"), dict) else {}
        issuer = cert.get("issuer")
        san = cert.get("subjectAlternativeName") or ""
        src_repo_uri = (cert.get("sourceRepositoryURI") or "").rstrip("/")
        src_digest = (cert.get("sourceRepositoryDigest") or "").lower()
        workflow_ref = cert.get("buildSignerURI") or san
        pred_type = stmt.get("predicateType")
        subjects = stmt.get("subject") if isinstance(stmt.get("subject"), list) else []
        digest_matched = any(
            isinstance(s, dict)
            and isinstance(s.get("digest"), dict)
            and (s["digest"].get("sha256") or "").lower() == expected_hex
            for s in subjects
        )
        if (
            issuer == expected_oidc_issuer
            and src_repo_uri == exp_repo_uri
            and src_digest == expected_commit.lower()
            and (workflow_ref == exp_cert_prefix or workflow_ref.startswith(exp_cert_prefix + "@"))
            and pred_type == SLSA_PROVENANCE_V1
            and digest_matched
        ):
            return {
                "path": subject_rel,
                "sha256": f"sha256:{expected_hex}",
                "workflow_ref": workflow_ref,
                "oidc_issuer": issuer,
            }, None

    return None, f"EP01_NO_MATCHING_LIVE_SIGSTORE_RECORD: {subject_rel}"


def verify_bundle(
    bundle_dir: Path,
    trust_roots_path: Path | None = None,
    expected_repo: str | None = None,
    expected_commit: str | None = None,
    expected_workload_contract: str | None = None,
    expected_zcc_sha256: str | None = None,
    expected_policy_hash: str | None = None,
    max_runtime_seconds: float = 10.0,
    expected_observations: list[str] | None = None,
    expected_workflows: list[str] | None = None,
    reference_time_utc: str | None = None,
    allow_non_production_keys: bool = False,
    allow_legacy_unauthenticated: bool = False,
    allow_authentikos_v2_legacy: bool = False,
    acceptance_policy_path: Path | None = None,
    hosted_attestation_receipt_path: Path | None = None,
    allow_hosted_oidc_only: bool = False,
    verify_hosted_attestations_live: bool = False,
    sigstore_bundle_path: Path | None = None,
    gh_bin: str = "gh",
    allow_synthetic_hosted_receipt_fixture: bool = False,
    provenance_mode: str = "operational",
    max_total_bundle_bytes: int = MAX_TOTAL_BUNDLE_BYTES,
    max_dir_depth: int = MAX_DIR_DEPTH,
    crypto_backend: str = "auto",
) -> dict[str, Any]:
    integrity_errors: list[str] = []
    auth_errors: list[str] = []
    provenance_errors: list[str] = []
    hosted_errors: list[str] = []
    global_errors: list[str] = []
    mandatory_gates: dict[str, str] = {g: "NOT_EXECUTED" for g in MANDATORY_GATE_NAMES}
    informational_metadata: dict[str, Any] = {}
    require_independent_collector = False
    require_hosted_attestation = False
    expected_workflow_ref: str | None = None
    expected_oidc_issuer: str = DEFAULT_OIDC_ISSUER
    manifest_compatibility = "SPHRAGIS_V2_STRICT"
    verifier_self_sha256 = "sha256:" + hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    acceptance_policy_sha256: str | None = None
    trust_roots_sha256: str | None = None
    hosted_receipt_sha256: str | None = None
    sigstore_bundle_sha256: str | None = None

    # Reconcile optional external acceptance policy BEFORE building caller context
    effective_mode = provenance_mode
    if acceptance_policy_path is not None:
        pol, pol_errs = _load_and_validate_acceptance_policy(acceptance_policy_path, bundle_dir)
        global_errors.extend(pol_errs)
        if acceptance_policy_path.exists() and acceptance_policy_path.is_file() and not acceptance_policy_path.is_symlink():
            acceptance_policy_sha256 = "sha256:" + hashlib.sha256(acceptance_policy_path.read_bytes()).hexdigest()
        if isinstance(pol, dict):
            pmode_raw = pol.get("mode")
            if pol.get("require_hosted_attestation") is True or pmode_raw == "hosted_operational":
                require_hosted_attestation = True
        if pol is not None and not pol_errs:
            pmode = pol["mode"]
            if pmode == "generic":
                if provenance_mode != "generic":
                    effective_mode = "generic"
            elif pmode in ("operational", "hosted_operational"):
                if provenance_mode == "generic":
                    global_errors.append("ACCEPTANCE_POLICY_CLI_CONFLICT: CLI provenance_mode=generic conflicts with policy")
                effective_mode = "operational"
            require_hosted_attestation = bool(pol.get("require_hosted_attestation")) or (pmode == "hosted_operational")
            require_independent_collector = bool(pol.get("require_independent_collector", False))
            expected_workflow_ref = pol.get("expected_workflow_ref")
            if isinstance(pol.get("expected_oidc_issuer"), str) and pol.get("expected_oidc_issuer"):
                expected_oidc_issuer = pol["expected_oidc_issuer"]

            for cli_val, pol_key in (
                (expected_repo, "repository"),
                (expected_commit, "source_commit"),
                (expected_workload_contract, "workload_contract_id"),
                (expected_zcc_sha256, "executing_zcc_sha256"),
                (expected_policy_hash, "policy_hash"),
            ):
                pval = pol.get(pol_key)
                if cli_val is not None and pval is not None and cli_val != pval:
                    global_errors.append(f"ACCEPTANCE_POLICY_CLI_CONFLICT: {pol_key} CLI={cli_val!r} != policy={pval!r}")
            expected_repo = expected_repo or pol.get("repository")
            expected_commit = expected_commit or pol.get("source_commit")
            expected_workload_contract = expected_workload_contract or pol.get("workload_contract_id")
            expected_zcc_sha256 = expected_zcc_sha256 or pol.get("executing_zcc_sha256")
            expected_policy_hash = expected_policy_hash or pol.get("policy_hash")
            if "max_runtime_seconds" in pol:
                max_runtime_seconds = pol["max_runtime_seconds"]
            if expected_observations is None and "expected_observations" in pol:
                expected_observations = list(pol["expected_observations"])
            elif expected_observations is not None and "expected_observations" in pol and set(expected_observations) != set(pol["expected_observations"]):
                global_errors.append("ACCEPTANCE_POLICY_CLI_CONFLICT: expected_observations disagrees with policy")
            if expected_workflows is None and "expected_workflows" in pol:
                expected_workflows = list(pol["expected_workflows"])
            elif expected_workflows is not None and "expected_workflows" in pol and set(expected_workflows) != set(pol["expected_workflows"]):
                global_errors.append("ACCEPTANCE_POLICY_CLI_CONFLICT: expected_workflows disagrees with policy")

    if allow_hosted_oidc_only:
        if acceptance_policy_path is None:
            global_errors.append("EP03_HOSTED_OIDC_ONLY_REQUIRES_EXTERNAL_ACCEPTANCE_POLICY")
        elif not require_hosted_attestation:
            global_errors.append("EP03_HOSTED_OIDC_ONLY_REQUIRES_HOSTED_ATTESTATION_POLICY")
    if verify_hosted_attestations_live and hosted_attestation_receipt_path is not None:
        global_errors.append("EP01_AMBIGUOUS_HOSTED_VERIFICATION_INPUTS")

    evidence_reconciliation: dict[str, Any] = {
        "provenance_mode": effective_mode,
        "operational_qualification_claimed": effective_mode == "operational",
        "acceptance_policy_used": str(acceptance_policy_path) if acceptance_policy_path else None,
        "require_independent_collector": require_independent_collector,
        "require_hosted_attestation": require_hosted_attestation,
        "caller_expected_context": {
            "expected_repo": expected_repo,
            "expected_commit": expected_commit,
            "expected_workload_contract": expected_workload_contract,
            "expected_zcc_sha256": expected_zcc_sha256,
            "expected_policy_hash": expected_policy_hash,
            "expected_observations": expected_observations,
            "expected_workflows": expected_workflows,
            "max_runtime_seconds": max_runtime_seconds,
        },
        "signed_provenance_assertions": {},
        "workload_self_reported_metrics": {},
        "independently_observed_execution_facts": {},
        "observed_execution_evidence": {},
    }

    verdict: dict[str, Any] = {
        "schema": "zkaedi.sphragis.verification_verdict.v4",
        "bundle_dir": str(bundle_dir),
        "content_integrity": "FAIL",
        "cryptographic_authentication": "FAIL",
        "local_ed25519_authentication": "FAIL",
        "build_provenance": "FAIL",
        "document_authentication": "FAIL",
        "provenance_consistency": "FAIL",
        "operational_evidence": "FAIL" if effective_mode == "operational" else "NOT_EVALUATED_GENERIC_MODE",
        "hosted_attestation": "NOT_EXECUTED_LOCAL_ONLY",
        "hosted_verification_source": "none",
        "hosted_cryptographic_verification": "NOT_EXECUTED",
        "execution_origin": "unspecified",
        "qualification_verdict": "REJECTED",
        "overall_verdict": "FAIL",
        "manifest_version": None,
        "manifest_compatibility": manifest_compatibility,
        "key_class": None,
        "bundle_hash": None,
        "trust_root_key_id": None,
        "crypto_backend": None,
        "crypto_version": None,
        "verifier_self_sha256": verifier_self_sha256,
        "acceptance_policy_sha256": acceptance_policy_sha256,
        "trust_roots_sha256": trust_roots_sha256,
        "hosted_attestation_receipt_sha256": hosted_receipt_sha256,
        "sigstore_bundle_sha256": sigstore_bundle_sha256,
        "resource_usage": {},
        "trusted_time_limitation": (
            "Offline verification treats signed_at_utc inside manifest/signature as signer-asserted "
            "(no RFC 3161 TSA or Rekor log integration active without hosted Sigstore/Rekor verification)."
        ),
        "mandatory_gates": mandatory_gates,
        "informational_metadata": informational_metadata,
        "evidence_reconciliation": evidence_reconciliation,
        "errors": [],
    }

    def _finalize() -> dict[str, Any]:
        combined: list[str] = []
        seen_e: set[str] = set()
        for e in (*global_errors, *integrity_errors, *auth_errors, *provenance_errors, *hosted_errors):
            if e not in seen_e:
                seen_e.add(e)
                combined.append(e)
        verdict["errors"] = combined
        verdict["manifest_compatibility"] = manifest_compatibility
        verdict["trust_roots_sha256"] = trust_roots_sha256
        verdict["hosted_attestation_receipt_sha256"] = hosted_receipt_sha256
        verdict["sigstore_bundle_sha256"] = sigstore_bundle_sha256

        v_num = verdict["manifest_version"]
        if v_num == 1 and allow_legacy_unauthenticated:
            verdict["document_authentication"] = "UNAUTHENTICATED_LEGACY"
            verdict["provenance_consistency"] = "UNAUTHENTICATED_LEGACY"
            verdict["operational_evidence"] = "UNAUTHENTICATED_LEGACY"
            verdict["hosted_attestation"] = "UNAUTHENTICATED_LEGACY"
            verdict["local_ed25519_authentication"] = "UNAUTHENTICATED_LEGACY"
            if verdict["content_integrity"] == "PASS" and len(combined) == 0:
                verdict["overall_verdict"] = "CONTENT_INTEGRITY_ONLY_LEGACY_UNAUTHENTICATED"
                verdict["qualification_verdict"] = "LEGACY_UNAUTHENTICATED_CONTENT_ONLY"
            else:
                verdict["overall_verdict"] = "FAIL"
                verdict["qualification_verdict"] = "REJECTED"
            return verdict
        if v_num == 1:
            verdict["document_authentication"] = "FAIL"
            verdict["provenance_consistency"] = "FAIL"
            verdict["operational_evidence"] = "FAIL"
            verdict["overall_verdict"] = "REJECTED_LEGACY_UNAUTHENTICATED"
            verdict["qualification_verdict"] = "REJECTED"
            return verdict

        doc_auth_ok = verdict["content_integrity"] == "PASS" and verdict["cryptographic_authentication"] == "PASS"
        verdict["document_authentication"] = "PASS" if doc_auth_ok else "FAIL"

        prov_cons_ok = (
            mandatory_gates["provenance_statement"] == "PASS"
            and mandatory_gates["provenance_subjects"] == "PASS"
            and mandatory_gates["provenance_bindings"] == "PASS"
            and mandatory_gates["compiler_identity_f03"] == "PASS"
        )
        verdict["provenance_consistency"] = "PASS" if prov_cons_ok else "FAIL"

        if effective_mode == "generic":
            verdict["operational_evidence"] = "NOT_EVALUATED_GENERIC_MODE"
        else:
            op_ok = (
                mandatory_gates["observed_operational_evidence_f02_f04"] == "PASS"
                and verdict["build_provenance"] == "PASS"
            )
            verdict["operational_evidence"] = "PASS" if op_ok else "FAIL"

        if verify_hosted_attestations_live:
            verdict["hosted_verification_source"] = "direct_gh_sigstore_verify"
            if len(hosted_errors) == 0:
                verdict["hosted_attestation"] = "PASS"
                verdict["hosted_cryptographic_verification"] = "PASS"
            else:
                verdict["hosted_attestation"] = "FAIL_REQUIRED_BY_POLICY" if require_hosted_attestation else "FAIL"
                verdict["hosted_cryptographic_verification"] = "FAIL"
        elif hosted_attestation_receipt_path is not None:
            verdict["hosted_verification_source"] = "synthetic_unauthenticated_receipt_fixture"
            if len(hosted_errors) == 0 and allow_synthetic_hosted_receipt_fixture:
                verdict["hosted_attestation"] = "SYNTHETIC_FIXTURE_ONLY_NOT_CRYPTOGRAPHICALLY_VERIFIED"
                verdict["hosted_cryptographic_verification"] = "NOT_EXECUTED_SYNTHETIC_FIXTURE"
            else:
                verdict["hosted_attestation"] = "FAIL_REQUIRED_BY_POLICY" if require_hosted_attestation else "FAIL"
                verdict["hosted_cryptographic_verification"] = (
                    "FAIL_UNAUTHENTICATED_RECEIPT" if not allow_synthetic_hosted_receipt_fixture else "FAIL"
                )
        else:
            verdict["hosted_verification_source"] = "none"
            verdict["hosted_cryptographic_verification"] = "NOT_EXECUTED"
            if require_hosted_attestation:
                if "HOSTED_ATTESTATION_REQUIRED_BUT_UNVERIFIED" not in combined:
                    combined.append("HOSTED_ATTESTATION_REQUIRED_BUT_UNVERIFIED")
                verdict["hosted_attestation"] = "FAIL_REQUIRED_BY_POLICY"
            else:
                verdict["hosted_attestation"] = "NOT_EXECUTED_LOCAL_ONLY"

        allowed_prov_gate = {"PASS"} if effective_mode == "operational" else {"PASS", "NOT_APPLICABLE_GENERIC_MODE"}
        all_gates_ok = all(
            (val in allowed_prov_gate if g == "observed_operational_evidence_f02_f04" else val in ("PASS", "PASS_HOSTED_OIDC_ONLY"))
            for g, val in mandatory_gates.items()
        )
        hosted_satisfied = (
            (not require_hosted_attestation)
            or (verdict["hosted_attestation"] == "PASS")
            or (
                allow_synthetic_hosted_receipt_fixture
                and verdict["hosted_attestation"] == "SYNTHETIC_FIXTURE_ONLY_NOT_CRYPTOGRAPHICALLY_VERIFIED"
            )
        )
        if (
            verdict["content_integrity"] == "PASS"
            and verdict["cryptographic_authentication"] == "PASS"
            and verdict["build_provenance"] == "PASS"
            and hosted_satisfied
            and len(combined) == 0
            and all_gates_ok
        ):
            if verdict["hosted_attestation"] == "PASS":
                verdict["overall_verdict"] = "AUTHENTICATED_PROVENANCE_PASS"
                verdict["qualification_verdict"] = "HOSTED_OPERATIONAL_AUTHENTICATED"
            elif verdict["hosted_attestation"] == "SYNTHETIC_FIXTURE_ONLY_NOT_CRYPTOGRAPHICALLY_VERIFIED":
                verdict["overall_verdict"] = "SYNTHETIC_FIXTURE_PASS_NOT_HOSTED_AUTHENTICATED"
                verdict["qualification_verdict"] = "SYNTHETIC_HOSTED_FIXTURE_ACCEPTED_NOT_AUTHENTICATED"
            elif manifest_compatibility == "AUTHENTIKOS_V2_LEGACY_UNSIGNED_KEY_CLASS":
                verdict["overall_verdict"] = "AUTHENTICATED_PROVENANCE_PASS"
                verdict["qualification_verdict"] = "AUTHENTIKOS_V2_LEGACY_AUTHENTICATED"
            elif effective_mode == "generic":
                verdict["overall_verdict"] = "AUTHENTICATED_PROVENANCE_PASS"
                verdict["qualification_verdict"] = "GENERIC_DOCUMENT_AUTHENTICATED"
            else:
                verdict["overall_verdict"] = "AUTHENTICATED_PROVENANCE_PASS"
                verdict["qualification_verdict"] = "LOCAL_OPERATIONAL_AUTHENTICATED"
        else:
            verdict["overall_verdict"] = "FAIL"
            verdict["qualification_verdict"] = "REJECTED"
        return verdict

    if effective_mode not in ("operational", "generic"):
        global_errors.append(f"INVALID_PROVENANCE_MODE: {effective_mode!r}")
        return _finalize()

    if (
        isinstance(max_runtime_seconds, bool)
        or not isinstance(max_runtime_seconds, (int, float))
        or not math.isfinite(max_runtime_seconds)
        or max_runtime_seconds <= 0.0
    ):
        global_errors.append(f"INVALID_MAX_RUNTIME_SECONDS: {max_runtime_seconds!r}")
        return _finalize()

    # G03 / AK-07: Single-pass bounded immutable snapshot
    snapshot, res_stats, snap_errs = _snapshot_bundle_immutable(
        bundle_dir,
        max_files=MAX_BUNDLE_FILES,
        max_file_bytes=MAX_ARTIFACT_FILE_BYTES,
        max_total_bytes=max_total_bundle_bytes,
        max_dir_depth=max_dir_depth,
    )
    verdict["resource_usage"] = res_stats
    if snapshot is None or snap_errs:
        integrity_errors.extend(snap_errs)
        mandatory_gates["symlink_and_custody_hygiene"] = "FAIL"
        return _finalize()

    bname = bundle_dir.name
    man_key = f"{bname}/manifest.json"
    if man_key not in snapshot:
        integrity_errors.append("MISSING_MANIFEST_JSON")
        mandatory_gates["manifest_schema_and_version"] = "FAIL"
        return _finalize()

    manifest_bytes = snapshot[man_key]
    try:
        manifest = _strict_json_loads(manifest_bytes, "manifest.json", MAX_CONTROL_JSON_BYTES)
    except Exception as exc:
        integrity_errors.append(f"INVALID_MANIFEST_JSON: {exc}")
        mandatory_gates["manifest_schema_and_version"] = "FAIL"
        return _finalize()

    if not isinstance(manifest, dict):
        integrity_errors.append("MANIFEST_ROOT_NOT_OBJECT")
        mandatory_gates["manifest_schema_and_version"] = "FAIL"
        return _finalize()

    if "version" not in manifest:
        integrity_errors.append("MANIFEST_MISSING_EXPLICIT_VERSION")
        mandatory_gates["manifest_schema_and_version"] = "FAIL"
        return _finalize()

    version = manifest["version"]
    verdict["manifest_version"] = version if type(version) is int else None
    if type(version) is not int or version not in (1, 2):
        integrity_errors.append(f"UNSUPPORTED_MANIFEST_VERSION: {version!r}")
        mandatory_gates["manifest_schema_and_version"] = "FAIL"
        return _finalize()

    for fk in PUBLIC_KEY_FIELD_NAMES:
        if fk in manifest:
            auth_errors.append(f"SELF_EMBEDDED_KEY_FORBIDDEN_IN_MANIFEST: {fk}")

    is_authentikos_legacy = False
    is_hosted_oidc_only_manifest = False
    if version == 2:
        man_keys = set(manifest.keys())
        if man_keys == MANIFEST_V2_REQUIRED_KEYS:
            manifest_compatibility = "SPHRAGIS_V2_STRICT"
        elif allow_authentikos_v2_legacy and man_keys == MANIFEST_V2_AUTHENTIKOS_LEGACY_KEYS:
            is_authentikos_legacy = True
            manifest_compatibility = "AUTHENTIKOS_V2_LEGACY_UNSIGNED_KEY_CLASS"
        else:
            missing_man = MANIFEST_V2_REQUIRED_KEYS - man_keys
            extra_man = man_keys - MANIFEST_V2_REQUIRED_KEYS
            if missing_man:
                integrity_errors.append(f"MANIFEST_V2_MISSING_FIELDS: {sorted(missing_man)}")
            if extra_man:
                integrity_errors.append(f"MANIFEST_V2_UNEXPECTED_FIELDS: {sorted(extra_man)}")
        if manifest.get("schema") != MANIFEST_SCHEMA_V2:
            integrity_errors.append(f"INVALID_MANIFEST_V2_SCHEMA: {manifest.get('schema')!r}")
        sig_alg = manifest.get("signing_algorithm")
        if (
            sig_alg == "HOSTED_OIDC_ONLY"
            and allow_hosted_oidc_only
            and acceptance_policy_path is not None
            and require_hosted_attestation
            and trust_roots_path is None
        ):
            is_hosted_oidc_only_manifest = True
            manifest_compatibility = "SPHRAGIS_V2_HOSTED_OIDC_ONLY"
            expected_excl = ["release_artifacts/manifest.json"]
        elif sig_alg == "Ed25519":
            expected_excl = ["release_artifacts/manifest.json", "release_artifacts/manifest.sig.json"]
        else:
            integrity_errors.append(f"UNSUPPORTED_MANIFEST_SIGNING_ALGORITHM: {sig_alg!r}")
            expected_excl = ["release_artifacts/manifest.json", "release_artifacts/manifest.sig.json"]
        if manifest.get("excluded_from_bundle_hash") != expected_excl:
            integrity_errors.append(
                f"INVALID_EXCLUDED_FROM_BUNDLE_HASH: expected {expected_excl!r}, got {manifest.get('excluded_from_bundle_hash')!r}"
            )
    else:
        manifest_compatibility = "AION_V1_LEGACY_CHECKSUM_ONLY"
        if manifest.get("excluded_from_bundle_hash") != ["release_artifacts/manifest.json"]:
            integrity_errors.append("INVALID_LEGACY_V1_EXCLUDED_FROM_BUNDLE_HASH")

    mandatory_gates["manifest_schema_and_version"] = "PASS" if not integrity_errors else "FAIL"

    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, list) or len(artifacts) == 0:
        integrity_errors.append("MANIFEST_ARTIFACTS_EMPTY_OR_INVALID")
        mandatory_gates["bundle_hash"] = "FAIL"
        mandatory_gates["artifact_inventory"] = "FAIL"
        return _finalize()

    expected_bundle_hash = manifest.get("bundle_hash")
    actual_bundle_hash = "sha256:" + hashlib.sha256(
        json.dumps(artifacts, sort_keys=True).encode("utf-8")
    ).hexdigest()
    verdict["bundle_hash"] = actual_bundle_hash
    if expected_bundle_hash != actual_bundle_hash:
        integrity_errors.append(
            f"BUNDLE_HASH_MISMATCH: expected {expected_bundle_hash!r}, got {actual_bundle_hash!r}"
        )
        mandatory_gates["bundle_hash"] = "FAIL"
    else:
        mandatory_gates["bundle_hash"] = "PASS"

    inv_err_before = len(integrity_errors)
    verified_keys: set[str] = set()
    artifact_digests: dict[str, str] = {}

    for idx, item in enumerate(artifacts):
        if not isinstance(item, dict) or set(item.keys()) != {"path", "sha256"}:
            integrity_errors.append(f"ARTIFACT_ENTRY_SCHEMA_INVALID: idx={idx}")
            continue
        raw_path = item["path"]
        exp_digest = item["sha256"]
        norm_rel = _normalize_manifest_relpath(raw_path, bname)
        if norm_rel is None:
            integrity_errors.append(f"UNSAFE_ARTIFACT_PATH: {raw_path!r}")
            continue
        if norm_rel in verified_keys:
            integrity_errors.append(f"DUPLICATE_ARTIFACT_PATH: {raw_path!r}")
            continue
        if norm_rel not in snapshot:
            integrity_errors.append(f"MISSING_ARTIFACT_FILE: {raw_path!r}")
            continue
        try:
            norm_exp = _normalize_sha256_hex(exp_digest, raw_path)
        except ValueError as exc:
            integrity_errors.append(f"INVALID_ARTIFACT_DIGEST: {exc}")
            continue
        actual_hex = hashlib.sha256(snapshot[norm_rel]).hexdigest()
        if actual_hex != norm_exp:
            integrity_errors.append(
                f"ARTIFACT_CHECKSUM_MISMATCH: {raw_path} expected {norm_exp} got {actual_hex}"
            )
            continue
        verified_keys.add(norm_rel)
        artifact_digests[raw_path] = actual_hex

    excluded_keys = {man_key}
    if version == 2 and not is_hosted_oidc_only_manifest:
        excluded_keys.add(f"{bname}/manifest.sig.json")

    custody_ok = True
    for snap_key, raw_bytes in sorted(snapshot.items()):
        ext = PurePosixPath(snap_key).suffix.lower()
        if PRIVATE_KEY_HEADER_RE.search(raw_bytes):
            integrity_errors.append(f"PRIVATE_KEY_MATERIAL_FORBIDDEN_IN_BUNDLE: {snap_key}")
            custody_ok = False
        if version == 2 and ext in FORBIDDEN_KEY_EXTENSIONS:
            integrity_errors.append(f"KEY_FILE_FORBIDDEN_IN_BUNDLE: {snap_key}")
            custody_ok = False
        if snap_key not in excluded_keys and snap_key not in verified_keys:
            integrity_errors.append(f"UNLISTED_ARTIFACT_IN_BUNDLE: {snap_key}")

    mandatory_gates["symlink_and_custody_hygiene"] = "PASS" if custody_ok else "FAIL"
    mandatory_gates["artifact_inventory"] = (
        "PASS" if (len(integrity_errors) == inv_err_before and len(verified_keys) > 0) else "FAIL"
    )
    verdict["content_integrity"] = (
        "PASS"
        if (
            len(integrity_errors) == 0
            and mandatory_gates["manifest_schema_and_version"] == "PASS"
            and mandatory_gates["bundle_hash"] == "PASS"
            and mandatory_gates["artifact_inventory"] == "PASS"
            and mandatory_gates["symlink_and_custody_hygiene"] == "PASS"
        )
        else "FAIL"
    )

    if version == 1:
        if not allow_legacy_unauthenticated:
            auth_errors.append(
                "REJECTED_LEGACY_UNAUTHENTICATED: version 1 manifest lacks Ed25519 signature and provenance"
            )
            return _finalize()
        verdict["cryptographic_authentication"] = "UNAUTHENTICATED_LEGACY"
        verdict["build_provenance"] = "UNAUTHENTICATED_LEGACY"
        for g in MANDATORY_GATE_NAMES[4:]:
            mandatory_gates[g] = "UNAUTHENTICATED_LEGACY"
        return _finalize()

    # Version 2 Signature & Trust Verification (or Hosted OIDC-only mode)
    sig_key = f"{bname}/manifest.sig.json"
    if is_hosted_oidc_only_manifest:
        if sig_key in snapshot:
            auth_errors.append("HOSTED_OIDC_ONLY_MODE_FORBIDS_UNDOCUMENTED_MANIFEST_SIG")
        if manifest.get("key_id") != "oidc:sigstore" or manifest.get("key_class") != "hosted_oidc" or manifest.get("non_production_key") is not False:
            auth_errors.append("HOSTED_OIDC_ONLY_MANIFEST_KEY_METADATA_INVALID")
        verdict["key_class"] = "hosted_oidc"
        verdict["trust_root_key_id"] = "oidc:sigstore"
        verdict["local_ed25519_authentication"] = "NOT_CONFIGURED_HOSTED_OIDC_ONLY"
        for g in (
            "trust_roots_external_boundary",
            "trust_roots_schema",
            "signature_envelope",
            "key_lifecycle_and_authorization",
            "ed25519_signature",
        ):
            mandatory_gates[g] = "PASS_HOSTED_OIDC_ONLY"
        verdict["cryptographic_authentication"] = "PASS" if len(auth_errors) == 0 else "FAIL"
    else:
        sig_obj: dict[str, Any] = {}
        if sig_key not in snapshot:
            auth_errors.append("MISSING_MANIFEST_SIG_JSON")
        else:
            try:
                loaded_sig = _strict_json_loads(snapshot[sig_key], "manifest.sig.json", MAX_CONTROL_JSON_BYTES)
                if not isinstance(loaded_sig, dict):
                    auth_errors.append("MANIFEST_SIG_NOT_OBJECT")
                else:
                    sig_obj = loaded_sig
            except Exception as exc:
                auth_errors.append(f"INVALID_MANIFEST_SIG_JSON: {exc}")

        for fk in PUBLIC_KEY_FIELD_NAMES:
            if fk in sig_obj:
                auth_errors.append(f"SELF_EMBEDDED_KEY_FORBIDDEN_IN_SIG: {fk}")

        if sig_obj:
            skeys = set(sig_obj.keys())
            if not is_authentikos_legacy:
                missing_sig = SIGNATURE_V2_REQUIRED_KEYS - skeys
                extra_sig = skeys - SIGNATURE_V2_REQUIRED_KEYS
                if missing_sig:
                    auth_errors.append(f"MANIFEST_SIG_MISSING_FIELDS: {sorted(missing_sig)}")
                if extra_sig:
                    auth_errors.append(f"MANIFEST_SIG_UNEXPECTED_FIELDS: {sorted(extra_sig)}")
                info_block = sig_obj.get("informational")
                if not isinstance(info_block, dict):
                    auth_errors.append("SIG_INFORMATIONAL_BLOCK_MUST_BE_OBJECT")
                else:
                    informational_metadata.update(info_block)
            else:
                if skeys != SIGNATURE_V2_AUTHENTIKOS_LEGACY_KEYS:
                    auth_errors.append("AUTHENTIKOS_LEGACY_SIG_SCHEMA_MISMATCH")
                informational_metadata.update(
                    {
                        "manifest_path": sig_obj.get("manifest_path"),
                        "crypto_backend": sig_obj.get("crypto_backend"),
                        "crypto_version": sig_obj.get("crypto_version"),
                        "legacy_unsigned_non_production_key": sig_obj.get("non_production_key"),
                    }
                )
            if sig_obj.get("schema") != SIGNATURE_SCHEMA_V2:
                auth_errors.append(f"INVALID_SIG_SCHEMA: {sig_obj.get('schema')!r}")
            if sig_obj.get("algorithm") != "Ed25519":
                auth_errors.append(f"UNSUPPORTED_SIG_ALGORITHM: {sig_obj.get('algorithm')!r}")
            if sig_obj.get("domain_separator") != DOMAIN_SEPARATOR:
                auth_errors.append(f"INVALID_DOMAIN_SEPARATOR: {sig_obj.get('domain_separator')!r}")

        man_non_prod: bool | None = None
        man_key_class: str | None = None
        if not is_authentikos_legacy:
            man_non_prod = manifest.get("non_production_key")
            man_key_class = manifest.get("key_class")
            if type(man_non_prod) is not bool:
                auth_errors.append(f"AUTHENTICATED_NON_PRODUCTION_KEY_MUST_BE_BOOL: {man_non_prod!r}")
            expected_kc = "non_production" if man_non_prod is True else "production"
            if man_key_class != expected_kc:
                auth_errors.append(
                    f"AUTHENTICATED_KEY_CLASS_INCONSISTENT: key_class={man_key_class!r} vs non_production_key={man_non_prod!r}"
                )
            else:
                verdict["key_class"] = man_key_class
            if sig_obj and (sig_obj.get("non_production_key") is not man_non_prod or sig_obj.get("key_class") != man_key_class):
                auth_errors.append("SIG_ENVELOPE_KEY_CLASS_MISMATCH_VS_AUTHENTICATED_MANIFEST")
        else:
            verdict["key_class"] = "unauthenticated_legacy_v2"

        trust_roots: dict[str, Any] = {}
        bundle_parent = bundle_dir.parent if bundle_dir.name == "release_artifacts" else bundle_dir
        if trust_roots_path is None:
            auth_errors.append("MISSING_EXTERNAL_TRUST_ROOTS")
            mandatory_gates["trust_roots_external_boundary"] = "FAIL"
        elif _has_symlink_component(trust_roots_path) or not trust_roots_path.exists() or not trust_roots_path.is_file():
            auth_errors.append(f"INVALID_OR_SYMLINK_TRUST_ROOTS_PATH: {trust_roots_path}")
            mandatory_gates["trust_roots_external_boundary"] = "FAIL"
        elif _is_within(trust_roots_path, bundle_dir) or _is_within(trust_roots_path, bundle_parent):
            auth_errors.append(f"TRUST_ROOTS_MUST_BE_OUTSIDE_BUNDLE: {trust_roots_path}")
            mandatory_gates["trust_roots_external_boundary"] = "FAIL"
        else:
            mandatory_gates["trust_roots_external_boundary"] = "PASS"
            try:
                tr_raw = trust_roots_path.read_bytes()
                trust_roots_sha256 = "sha256:" + hashlib.sha256(tr_raw).hexdigest()
                tr_loaded = _strict_json_loads(tr_raw, "trust_roots.json", MAX_CONTROL_JSON_BYTES)
                if not isinstance(tr_loaded, dict):
                    auth_errors.append("TRUST_ROOTS_ROOT_NOT_OBJECT")
                else:
                    trust_roots = tr_loaded
            except Exception as exc:
                auth_errors.append(f"INVALID_TRUST_ROOTS_JSON: {exc}")

        key_map: dict[str, dict[str, Any]] = {}
        tr_schema_err_before = len(auth_errors)
        if trust_roots:
            if set(trust_roots.keys()) != TRUST_ROOTS_ALLOWED_KEYS or trust_roots.get("schema") != TRUST_ROOTS_SCHEMA_V1:
                auth_errors.append("INVALID_TRUST_ROOTS_SCHEMA_OR_FIELDS")
            tkeys = trust_roots.get("trusted_keys")
            if not isinstance(tkeys, list) or not tkeys:
                auth_errors.append("EMPTY_OR_INVALID_TRUST_ROOTS_LIST")
            else:
                for kidx, entry in enumerate(tkeys):
                    if not isinstance(entry, dict):
                        auth_errors.append(f"TRUST_ROOT_ENTRY_NOT_OBJECT: idx={kidx}")
                        continue
                    extra_tr = set(entry.keys()) - TRUST_ROOT_ENTRY_ALLOWED_KEYS
                    if extra_tr:
                        auth_errors.append(f"TRUST_ROOT_ENTRY_UNEXPECTED_FIELDS: idx={kidx}: {sorted(extra_tr)}")
                    ekid = entry.get("key_id")
                    epub = entry.get("public_key_pem")
                    if not isinstance(ekid, str) or not isinstance(epub, str):
                        auth_errors.append(f"TRUST_ROOT_ENTRY_MISSING_FIELDS: idx={kidx}")
                        continue
                    if ekid in key_map:
                        auth_errors.append(f"AMBIGUOUS_DUPLICATE_TRUST_ROOT_KEY_ID: {ekid}")
                        continue
                    try:
                        recomputed_kid = _derive_key_id_from_public_pem(epub)
                    except Exception as exc:
                        auth_errors.append(f"INVALID_TRUST_ROOT_PUBLIC_KEY: {ekid}: {exc}")
                        continue
                    if recomputed_kid != ekid:
                        auth_errors.append(f"TRUST_ROOT_KEY_ID_MISMATCH: declared={ekid}, actual={recomputed_kid}")
                        continue
                    key_map[ekid] = entry

        mandatory_gates["trust_roots_schema"] = (
            "PASS"
            if (mandatory_gates["trust_roots_external_boundary"] == "PASS" and len(auth_errors) == tr_schema_err_before and key_map)
            else "FAIL"
        )

        sig_env_before = len(auth_errors)
        man_kid = manifest.get("key_id")
        sig_kid = sig_obj.get("key_id") if sig_obj else None
        if not isinstance(man_kid, str) or not isinstance(sig_kid, str) or sig_kid != man_kid:
            auth_errors.append(f"KEY_ID_MISMATCH_MANIFEST_VS_SIG: manifest={man_kid!r}, sig={sig_kid!r}")
            sig_kid = None
        verdict["trust_root_key_id"] = sig_kid

        canonical_manifest = _canonical_json_bytes(manifest)
        raw_sig = b""
        if sig_obj:
            actual_man_sha = f"sha256:{hashlib.sha256(manifest_bytes).hexdigest()}"
            actual_canon_sha = f"sha256:{hashlib.sha256(canonical_manifest).hexdigest()}"
            if sig_obj.get("manifest_sha256") != actual_man_sha:
                auth_errors.append(
                    f"MANIFEST_SHA256_MISMATCH_IN_SIG: expected {sig_obj.get('manifest_sha256')!r}, got {actual_man_sha!r}"
                )
            if sig_obj.get("manifest_canonical_sha256") != actual_canon_sha:
                auth_errors.append(
                    f"MANIFEST_CANONICAL_SHA256_MISMATCH: expected {sig_obj.get('manifest_canonical_sha256')!r}, got {actual_canon_sha!r}"
                )
            sig_b64 = sig_obj.get("signature_b64")
            if not isinstance(sig_b64, str) or not sig_b64:
                auth_errors.append("MISSING_SIGNATURE_B64")
            else:
                try:
                    raw_sig = base64.b64decode(sig_b64, validate=True)
                except Exception as exc:
                    auth_errors.append(f"INVALID_SIGNATURE_BASE64: {exc}")

        mandatory_gates["signature_envelope"] = (
            "PASS" if (sig_obj and len(auth_errors) == sig_env_before and len(raw_sig) == 64) else "FAIL"
        )

        kc_before = len(auth_errors)
        matched_key = key_map.get(sig_kid) if sig_kid else None
        if sig_kid and matched_key is None:
            auth_errors.append(f"UNTRUSTED_KEY_ID: {sig_kid}")

        if matched_key is not None:
            status = matched_key.get("status")
            if status == "revoked":
                try:
                    _parse_utc_iso(matched_key.get("revoked_at_utc"), "revoked_at_utc")
                except ValueError as exc:
                    auth_errors.append(f"INVALID_REVOKED_TIMESTAMP: {exc}")
                auth_errors.append(f"KEY_REVOKED: {sig_kid} ({matched_key.get('revocation_reason', 'no reason')})")
            elif status not in ("active", "rotated"):
                auth_errors.append(f"INVALID_KEY_STATUS: {status!r}")

            tr_non_prod_raw = matched_key.get("non_production_allowed")
            if type(tr_non_prod_raw) is not bool:
                auth_errors.append(f"TRUST_ROOT_NON_PRODUCTION_ALLOWED_MUST_BE_BOOL: {tr_non_prod_raw!r}")
            tr_key_class = matched_key.get("key_class")
            if tr_key_class is not None and tr_key_class not in ("production", "non_production"):
                auth_errors.append(f"TRUST_ROOT_INVALID_KEY_CLASS: {tr_key_class!r}")
            if tr_key_class == "production" and tr_non_prod_raw is True:
                auth_errors.append("TRUST_ROOT_KEY_CLASS_CONFLICT: key_class='production' with non_production_allowed=true")
            if tr_key_class == "non_production" and tr_non_prod_raw is False:
                auth_errors.append("TRUST_ROOT_KEY_CLASS_CONFLICT: key_class='non_production' with non_production_allowed=false")
            if acceptance_policy_path is not None and tr_key_class is None:
                auth_errors.append("TRUST_ROOT_MISSING_EXPLICIT_KEY_CLASS")

            if not is_authentikos_legacy:
                if tr_non_prod_raw is False and man_non_prod is True:
                    auth_errors.append("KEY_CLASS_MISMATCH_VS_TRUST_ROOT: production trust root rejects non_production_key=true")
                if tr_key_class is not None and tr_key_class != man_key_class:
                    auth_errors.append(f"KEY_CLASS_MISMATCH_VS_TRUST_ROOT: root={tr_key_class!r}, manifest={man_key_class!r}")
                if (man_non_prod is True or tr_non_prod_raw is True) and not allow_non_production_keys:
                    auth_errors.append("NON_PRODUCTION_KEY_REJECTED_WITHOUT_FLAG")
            else:
                sig_np = bool(sig_obj.get("non_production_key")) if sig_obj else False
                if (sig_np or tr_non_prod_raw is True) and not allow_non_production_keys:
                    auth_errors.append("NON_PRODUCTION_KEY_REJECTED_WITHOUT_FLAG")

            allowed_repos = matched_key.get("allowed_repositories")
            if not isinstance(allowed_repos, list) or not allowed_repos or not all(isinstance(r, str) and r for r in allowed_repos):
                auth_errors.append("TRUST_ROOT_MISSING_ALLOWED_REPOSITORIES")
            elif expected_repo and expected_repo not in allowed_repos:
                auth_errors.append(
                    f"REPOSITORY_NOT_AUTHORIZED_FOR_KEY: {expected_repo!r} not in {allowed_repos!r}"
                )

            try:
                ref_dt = (
                    _parse_utc_iso(reference_time_utc, "reference_time_utc")
                    if reference_time_utc
                    else datetime.datetime.now(datetime.timezone.utc)
                )
                nb_dt = _parse_utc_iso(matched_key.get("not_before_utc"), "not_before_utc")
                na_dt = _parse_utc_iso(matched_key.get("not_after_utc"), "not_after_utc")
                if nb_dt >= na_dt:
                    auth_errors.append("INVALID_TRUST_ROOT_WINDOW: not_before_utc >= not_after_utc")
                signed_ts = manifest.get("signed_at_utc")
                if sig_obj and sig_obj.get("signed_at_utc") != signed_ts:
                    auth_errors.append("SIGNED_AT_MISMATCH_MANIFEST_VS_SIG")
                signed_dt = _parse_utc_iso(signed_ts, "signed_at_utc")
                if signed_dt < nb_dt or signed_dt > na_dt:
                    auth_errors.append(f"SIGNATURE_OUTSIDE_KEY_VALIDITY_WINDOW: signed_at={signed_ts}")
                if signed_dt > ref_dt + datetime.timedelta(seconds=300):
                    auth_errors.append(f"SIGNATURE_FUTURE_DATED: signed_at={signed_ts}")
                if status == "active" and (ref_dt < nb_dt or ref_dt > na_dt):
                    auth_errors.append(f"ACTIVE_KEY_EXPIRED_OR_NOT_YET_VALID_AT_REF_TIME: ref={ref_dt.isoformat()}")
            except ValueError as exc:
                auth_errors.append(f"INVALID_LIFECYCLE_TIMESTAMP: {exc}")

        mandatory_gates["key_lifecycle_and_authorization"] = (
            "PASS" if (matched_key is not None and len(auth_errors) == kc_before) else "FAIL"
        )

        if matched_key is not None and len(raw_sig) == 64:
            signing_msg = DOMAIN_SEPARATOR.encode("utf-8") + b"\n" + canonical_manifest
            try:
                sig_ok, chosen_backend, backend_ver = _verify_ed25519_signature(
                    signing_msg,
                    raw_sig,
                    matched_key["public_key_pem"].encode("ascii"),
                    crypto_backend,
                )
                verdict["crypto_backend"] = chosen_backend
                verdict["crypto_version"] = backend_ver
                if sig_ok:
                    mandatory_gates["ed25519_signature"] = "PASS"
                else:
                    auth_errors.append("ED25519_SIGNATURE_INVALID")
                    mandatory_gates["ed25519_signature"] = "FAIL"
            except Exception as exc:
                auth_errors.append(f"CRYPTO_VERIFICATION_ERROR: {exc}")
                mandatory_gates["ed25519_signature"] = "FAIL"
        else:
            mandatory_gates["ed25519_signature"] = "FAIL"

        verdict["local_ed25519_authentication"] = (
            "PASS"
            if (
                len(auth_errors) == 0
                and mandatory_gates["trust_roots_external_boundary"] == "PASS"
                and mandatory_gates["trust_roots_schema"] == "PASS"
                and mandatory_gates["signature_envelope"] == "PASS"
                and mandatory_gates["key_lifecycle_and_authorization"] == "PASS"
                and mandatory_gates["ed25519_signature"] == "PASS"
            )
            else "FAIL"
        )
        verdict["cryptographic_authentication"] = verdict["local_ed25519_authentication"]

    # Provenance & Operational Evidence Reconciliation
    for req_label, req_val in (
        ("expected_repo", expected_repo),
        ("expected_commit", expected_commit),
        ("expected_workload_contract", expected_workload_contract),
        ("expected_zcc_sha256", expected_zcc_sha256),
    ):
        if not req_val:
            provenance_errors.append(f"MISSING_REQUIRED_VERIFIER_CONTEXT: {req_label}")
    if expected_commit and not COMMIT_HEX_RE.match(expected_commit):
        provenance_errors.append(f"INVALID_EXPECTED_COMMIT_FORMAT: {expected_commit!r}")

    prov_rel = manifest.get("provenance_path")
    prov_norm_key = _normalize_manifest_relpath(prov_rel, bname) if isinstance(prov_rel, str) else None
    prov_obj: dict[str, Any] = {}
    prov_stmt_before = len(provenance_errors)

    if prov_norm_key is None or prov_norm_key not in snapshot:
        provenance_errors.append(f"MISSING_OR_INVALID_PROVENANCE_PATH: {prov_rel!r}")
    else:
        if prov_rel not in artifact_digests:
            provenance_errors.append(f"PROVENANCE_NOT_IN_MANIFEST_ARTIFACTS: {prov_rel!r}")
        actual_prov_sha = f"sha256:{hashlib.sha256(snapshot[prov_norm_key]).hexdigest()}"
        if manifest.get("provenance_sha256") != actual_prov_sha:
            provenance_errors.append(
                f"PROVENANCE_SHA256_MISMATCH: expected {manifest.get('provenance_sha256')!r}, got {actual_prov_sha!r}"
            )
        try:
            loaded_prov = _strict_json_loads(snapshot[prov_norm_key], "provenance.intoto.json", MAX_CONTROL_JSON_BYTES)
            if not isinstance(loaded_prov, dict):
                provenance_errors.append("PROVENANCE_ROOT_NOT_OBJECT")
            else:
                prov_obj = loaded_prov
        except Exception as exc:
            provenance_errors.append(f"INVALID_PROVENANCE_JSON: {exc}")

    if prov_obj:
        extra_prov = set(prov_obj.keys()) - PROVENANCE_ALLOWED_KEYS
        if extra_prov:
            provenance_errors.append(f"PROVENANCE_UNEXPECTED_KEYS: {sorted(extra_prov)}")
        if prov_obj.get("_type") != IN_TOTO_STATEMENT_V1:
            provenance_errors.append(f"INVALID_PROVENANCE_TYPE: {prov_obj.get('_type')!r}")
        if prov_obj.get("predicateType") != SLSA_PROVENANCE_V1:
            provenance_errors.append(f"INVALID_PROVENANCE_PREDICATE_TYPE: {prov_obj.get('predicateType')!r}")

    mandatory_gates["provenance_statement"] = (
        "PASS" if (prov_obj and len(provenance_errors) == prov_stmt_before) else "FAIL"
    )

    subj_before = len(provenance_errors)
    if prov_obj:
        expected_subjects = {p: d for p, d in artifact_digests.items() if p != prov_rel}
        subjects = prov_obj.get("subject")
        seen_subjects: dict[str, str] = {}
        if not isinstance(subjects, list) or not subjects:
            provenance_errors.append("PROVENANCE_MISSING_SUBJECTS")
        else:
            for sidx, sub in enumerate(subjects):
                if not isinstance(sub, dict):
                    provenance_errors.append(f"PROVENANCE_SUBJECT_NOT_OBJECT: idx={sidx}")
                    continue
                sname = sub.get("name")
                sdig = sub.get("digest", {}).get("sha256") if isinstance(sub.get("digest"), dict) else None
                if not isinstance(sname, str) or not isinstance(sdig, str):
                    provenance_errors.append(f"PROVENANCE_SUBJECT_INVALID: idx={sidx}")
                    continue
                if sname in seen_subjects:
                    provenance_errors.append(f"PROVENANCE_DUPLICATE_SUBJECT: {sname}")
                    continue
                seen_subjects[sname] = sdig.lower()
            for exp_name, exp_hex in expected_subjects.items():
                if exp_name not in seen_subjects:
                    provenance_errors.append(f"PROVENANCE_MISSING_SUBJECT_FOR_ARTIFACT: {exp_name}")
                elif seen_subjects[exp_name] != exp_hex:
                    provenance_errors.append(
                        f"PROVENANCE_SUBJECT_DIGEST_MISMATCH: {exp_name} expected {exp_hex}, got {seen_subjects[exp_name]}"
                    )
            extra_subs = set(seen_subjects) - set(expected_subjects)
            if extra_subs:
                provenance_errors.append(f"PROVENANCE_UNMANIFESTED_SUBJECTS: {sorted(extra_subs)}")
    mandatory_gates["provenance_subjects"] = (
        "PASS" if (prov_obj and len(provenance_errors) == subj_before) else "FAIL"
    )

    bind_before = len(provenance_errors)
    prov_zcc_hex: str | None = None
    prov_gcc_hex: str | None = None
    prov_obs: list[str] | None = None
    prov_wfs: list[str] | None = None

    if prov_obj:
        pred = prov_obj.get("predicate") if isinstance(prov_obj.get("predicate"), dict) else {}
        bdef = pred.get("buildDefinition") if isinstance(pred.get("buildDefinition"), dict) else {}
        ext_p = bdef.get("externalParameters") if isinstance(bdef.get("externalParameters"), dict) else {}
        res_deps = bdef.get("resolvedDependencies") if isinstance(bdef.get("resolvedDependencies"), list) else []

        assertions = {
            "repository": ext_p.get("repository"),
            "source_commit": ext_p.get("source_commit"),
            "workload_contract_id": ext_p.get("workload_contract_id"),
            "policy_hash": ext_p.get("policy_hash"),
            "expected_observations": ext_p.get("expected_observations"),
            "expected_workflows": ext_p.get("expected_workflows"),
        }
        evidence_reconciliation["signed_provenance_assertions"] = assertions
        evidence_reconciliation["authenticated_assertions"] = assertions

        if expected_repo and ext_p.get("repository") != expected_repo:
            provenance_errors.append(
                f"PROVENANCE_REPOSITORY_MISMATCH: expected {expected_repo!r}, got {ext_p.get('repository')!r}"
            )
        if expected_commit and ext_p.get("source_commit") != expected_commit:
            provenance_errors.append(
                f"PROVENANCE_COMMIT_MISMATCH: expected {expected_commit!r}, got {ext_p.get('source_commit')!r}"
            )
        if expected_workload_contract and ext_p.get("workload_contract_id") != expected_workload_contract:
            provenance_errors.append(
                f"PROVENANCE_WORKLOAD_CONTRACT_MISMATCH: expected {expected_workload_contract!r}, got {ext_p.get('workload_contract_id')!r}"
            )

        prov_policy_hash = ext_p.get("policy_hash") if isinstance(ext_p.get("policy_hash"), str) else None
        if expected_policy_hash:
            try:
                exp_pol_norm = "sha256:" + _normalize_sha256_hex(expected_policy_hash, "expected_policy_hash")
                if prov_policy_hash != exp_pol_norm:
                    provenance_errors.append(
                        f"PROVENANCE_POLICY_HASH_MISMATCH: expected {exp_pol_norm!r}, got {prov_policy_hash!r}"
                    )
            except ValueError as exc:
                provenance_errors.append(str(exc))

        raw_obs = ext_p.get("expected_observations")
        if not isinstance(raw_obs, list) or not raw_obs or len(set(raw_obs)) != len(raw_obs):
            provenance_errors.append("F04_INVALID_OR_DUPLICATE_PROVENANCE_OBSERVATIONS")
        else:
            prov_obs = list(raw_obs)
            if expected_observations is not None:
                if len(expected_observations) != len(set(expected_observations)) or set(prov_obs) != set(expected_observations):
                    provenance_errors.append(
                        f"F04_EXPECTED_OBSERVATIONS_MISMATCH: expected {sorted(expected_observations)}, got {sorted(prov_obs)}"
                    )

        raw_wfs = ext_p.get("expected_workflows")
        if not isinstance(raw_wfs, list) or not raw_wfs or len(set(raw_wfs)) != len(raw_wfs):
            provenance_errors.append("F04_INVALID_OR_DUPLICATE_PROVENANCE_WORKFLOWS")
        else:
            prov_wfs = list(raw_wfs)
            if expected_workflows is not None:
                if len(expected_workflows) != len(set(expected_workflows)) or set(prov_wfs) != set(expected_workflows):
                    provenance_errors.append(
                        f"F04_EXPECTED_WORKFLOWS_MISMATCH: expected {sorted(expected_workflows)}, got {sorted(prov_wfs)}"
                    )

        mandatory_gates["provenance_bindings"] = (
            "PASS" if len(provenance_errors) == bind_before else "FAIL"
        )

        comp_before = len(provenance_errors)
        zcc_deps = [d for d in res_deps if isinstance(d, dict) and d.get("role") == "executing_compiler"]
        gcc_deps = [d for d in res_deps if isinstance(d, dict) and d.get("role") == "reference_compiler"]
        if len(zcc_deps) != 1 or zcc_deps[0].get("name") != "zcc":
            provenance_errors.append("F03_PROVENANCE_MISSING_EXECUTING_ZCC_DEPENDENCY")
        else:
            raw_zcc_dig = zcc_deps[0].get("digest", {}).get("sha256")
            try:
                prov_zcc_hex = _normalize_sha256_hex(raw_zcc_dig, "provenance.executing_compiler.sha256")
            except ValueError as exc:
                provenance_errors.append(f"F03_INVALID_PROVENANCE_ZCC_DIGEST: {exc}")
            if expected_zcc_sha256 and prov_zcc_hex:
                try:
                    exp_zcc_hex = _normalize_sha256_hex(expected_zcc_sha256, "expected_zcc_sha256")
                    if prov_zcc_hex != exp_zcc_hex:
                        provenance_errors.append(
                            f"F03_ZCC_DIGEST_MISMATCH: expected {exp_zcc_hex!r}, got {prov_zcc_hex!r}"
                        )
                except ValueError as exc:
                    provenance_errors.append(str(exc))
            if gcc_deps:
                try:
                    prov_gcc_hex = _normalize_sha256_hex(
                        gcc_deps[0].get("digest", {}).get("sha256"),
                        "provenance.reference_compiler.sha256",
                    )
                    if prov_zcc_hex and prov_gcc_hex == prov_zcc_hex:
                        provenance_errors.append("F03_EXECUTING_ZCC_CONFUSED_WITH_REFERENCE_GCC")
                except ValueError as exc:
                    provenance_errors.append(f"F03_INVALID_REFERENCE_GCC_DIGEST: {exc}")
        assertions["executing_zcc_sha256"] = prov_zcc_hex
        assertions["reference_gcc_sha256"] = prov_gcc_hex
        mandatory_gates["compiler_identity_f03"] = (
            "PASS" if len(provenance_errors) == comp_before else "FAIL"
        )
    else:
        mandatory_gates["provenance_bindings"] = "FAIL"
        mandatory_gates["compiler_identity_f03"] = "FAIL"

    if effective_mode == "generic":
        mandatory_gates["observed_operational_evidence_f02_f04"] = "NOT_APPLICABLE_GENERIC_MODE"
    else:
        obs_ev_before = len(provenance_errors)
        observed_summary: dict[str, Any] = {}
        self_reported_summary: dict[str, Any] = {}
        independent_facts_summary: dict[str, Any] = {}

        # 1. chimera_run_report.json
        ch_key = f"{bname}/chimera_run_report.json"
        if ch_key not in snapshot or ch_key not in verified_keys:
            provenance_errors.append("AK04_MISSING_OBSERVED_CHIMERA_RUN_REPORT")
        else:
            try:
                creport = _strict_json_loads(snapshot[ch_key], "chimera_run_report.json", MAX_CONTROL_JSON_BYTES)
                if not isinstance(creport, dict):
                    provenance_errors.append("INVALID_CHIMERA_RUN_REPORT_NOT_OBJECT")
                    creport = {}
            except Exception as exc:
                provenance_errors.append(f"INVALID_CHIMERA_RUN_REPORT_JSON: {exc}")
                creport = {}
            if creport:
                if creport.get("status") != "ok":
                    provenance_errors.append(f"AK04_CHIMERA_RUN_STATUS_NOT_OK: {creport.get('status')!r}")
                if creport.get("sandbox_mode") is not True:
                    provenance_errors.append("AK04_CHIMERA_SANDBOX_MODE_NOT_TRUE")
                if "baseline_checksum" in creport and type(creport["baseline_checksum"]) is not int:
                    provenance_errors.append(f"MT03_INVALID_BASELINE_CHECKSUM: {creport['baseline_checksum']!r}")
                if "generations_requested" in creport and "generations_completed" in creport:
                    if creport["generations_completed"] != creport["generations_requested"]:
                        provenance_errors.append(
                            f"MT03_GENERATIONS_INCOMPLETE: completed={creport['generations_completed']!r} != requested={creport['generations_requested']!r}"
                        )
                if expected_workload_contract and creport.get("workload_contract_id") != expected_workload_contract:
                    provenance_errors.append(
                        f"CHIMERA_WORKLOAD_CONTRACT_MISMATCH: expected {expected_workload_contract!r}, got {creport.get('workload_contract_id')!r}"
                    )
                if expected_policy_hash:
                    exp_pol_norm = "sha256:" + _normalize_sha256_hex(expected_policy_hash, "expected_policy_hash")
                    if creport.get("policy_hash") != exp_pol_norm:
                        provenance_errors.append(
                            f"CHIMERA_POLICY_HASH_MISMATCH: expected {exp_pol_norm!r}, got {creport.get('policy_hash')!r}"
                        )
                timing_ok, raw_timings, timing_errs = _check_raw_timings_from_report(creport, max_runtime_seconds)
                if not timing_ok:
                    provenance_errors.extend(timing_errs)

                rep_obs = creport.get("observation_ids")
                if rep_obs is None and isinstance(creport.get("observations"), list):
                    rep_obs = [
                        ob.get("id")
                        for ob in creport["observations"]
                        if isinstance(ob, dict) and isinstance(ob.get("id"), str)
                    ]
                if rep_obs is None and isinstance(creport.get("generations"), list):
                    rep_obs = ["baseline"] + [
                        f"gen{g.get('generation', i + 1)}"
                        for i, g in enumerate(creport["generations"])
                    ]
                target_obs = expected_observations if expected_observations is not None else prov_obs
                if not isinstance(rep_obs, list) or not rep_obs or len(set(rep_obs)) != len(rep_obs):
                    provenance_errors.append(f"AK04_MISSING_OR_DUPLICATE_OBSERVED_OBSERVATIONS: {rep_obs!r}")
                elif target_obs is not None and set(rep_obs) != set(target_obs):
                    provenance_errors.append(
                        f"F04_CHIMERA_OBSERVATION_SET_MISMATCH: expected {sorted(target_obs)}, got {sorted(rep_obs)}"
                    )
                ch_info = {
                    "status": creport.get("status"),
                    "observation_ids": rep_obs,
                    "raw_timings_s": raw_timings,
                }
                observed_summary["chimera_run_report"] = ch_info
                self_reported_summary["chimera_run_report"] = ch_info

        # 2. sandbox_attestation.json
        att_key = f"{bname}/sandbox_attestation.json"
        if att_key not in snapshot or att_key not in verified_keys:
            provenance_errors.append("AK04_MISSING_OBSERVED_SANDBOX_ATTESTATION")
        else:
            try:
                att = _strict_json_loads(snapshot[att_key], "sandbox_attestation.json", MAX_CONTROL_JSON_BYTES)
                if not isinstance(att, dict):
                    provenance_errors.append("INVALID_SANDBOX_ATTESTATION_NOT_OBJECT")
                    att = {}
            except Exception as exc:
                provenance_errors.append(f"INVALID_SANDBOX_ATTESTATION_JSON: {exc}")
                att = {}
            if att:
                if att.get("status") != "ok":
                    provenance_errors.append(f"SANDBOX_ATTESTATION_NOT_OK: {att.get('status')!r}")
                if att.get("sandbox_mode") is not True:
                    provenance_errors.append("SANDBOX_ATTESTATION_SANDBOX_MODE_NOT_TRUE")
                if att.get("network_probe_performed") is not True:
                    provenance_errors.append("SANDBOX_ATTESTATION_NETWORK_PROBE_MISSING")
                if att.get("network_reachable") is not False:
                    provenance_errors.append("SANDBOX_NETWORK_REACHABLE_MUST_BE_FALSE")
                if att.get("secrets_detected") is not False:
                    provenance_errors.append("SANDBOX_SECRETS_DETECTED_MUST_BE_FALSE")
                if att.get("local_network_override_used") is not False:
                    provenance_errors.append("SANDBOX_LOCAL_NETWORK_OVERRIDE_FORBIDDEN")
                if expected_policy_hash:
                    exp_pol_norm = "sha256:" + _normalize_sha256_hex(expected_policy_hash, "expected_policy_hash")
                    if att.get("policy_hash") != exp_pol_norm:
                        provenance_errors.append(
                            f"ATTESTATION_POLICY_HASH_MISMATCH: expected {exp_pol_norm!r}, got {att.get('policy_hash')!r}"
                        )
                att_gcc_raw = att.get("compiler_provenance", {}).get("compiler_sha256")
                try:
                    att_gcc_hex = _normalize_sha256_hex(att_gcc_raw, "sandbox_attestation.compiler_sha256")
                except ValueError as exc:
                    provenance_errors.append(f"AK05_MISSING_OR_INVALID_ATTESTATION_GCC_SHA256: {exc}")
                    att_gcc_hex = None
                if att_gcc_hex and prov_gcc_hex and att_gcc_hex != prov_gcc_hex:
                    provenance_errors.append(
                        f"AK05_ATTESTATION_GCC_MISMATCH_VS_PROVENANCE: att={att_gcc_hex}, prov={prov_gcc_hex}"
                    )
                if att_gcc_hex and prov_zcc_hex and att_gcc_hex == prov_zcc_hex:
                    provenance_errors.append("F03_ATTESTATION_GCC_CONFUSED_WITH_EXECUTING_ZCC")
                att_info = {
                    "status": att.get("status"),
                    "reference_gcc_sha256": att_gcc_hex,
                }
                observed_summary["sandbox_attestation"] = att_info
                independent_facts_summary["sandbox_attestation"] = att_info

        # 3. zcc_container.sha256
        zcc_key = f"{bname}/zcc_container.sha256"
        if zcc_key not in snapshot or zcc_key not in verified_keys:
            provenance_errors.append("AK05_MISSING_OBSERVED_ZCC_CONTAINER_SHA256")
        else:
            try:
                zcc_line = snapshot[zcc_key].decode("utf-8").strip()
            except UnicodeDecodeError as exc:
                provenance_errors.append(f"AK05_ZCC_CONTAINER_FILE_INVALID_UTF8: {exc}")
                zcc_line = ""
            m_zcc = ZCC_SHA_LINE_RE.match(zcc_line) if zcc_line else None
            if not m_zcc:
                provenance_errors.append(f"AK05_MALFORMED_ZCC_CONTAINER_SHA256: {zcc_line!r}")
            else:
                obs_zcc_hex = m_zcc.group(1).lower()
                obs_zcc_path = m_zcc.group(2)
                if prov_zcc_hex and obs_zcc_hex != prov_zcc_hex:
                    provenance_errors.append(
                        f"AK05_ZCC_OBSERVED_MISMATCH_VS_PROVENANCE: observed={obs_zcc_hex}, prov={prov_zcc_hex}"
                    )
                if expected_zcc_sha256:
                    try:
                        exp_zcc_hex = _normalize_sha256_hex(expected_zcc_sha256, "expected_zcc_sha256")
                        if obs_zcc_hex != exp_zcc_hex:
                            provenance_errors.append(
                                f"AK05_ZCC_OBSERVED_MISMATCH_VS_EXPECTED: observed={obs_zcc_hex}, expected={exp_zcc_hex}"
                            )
                    except ValueError as exc:
                        provenance_errors.append(str(exc))
                zcc_info = {"path": obs_zcc_path, "sha256": obs_zcc_hex}
                observed_summary["zcc_container"] = zcc_info
                independent_facts_summary["zcc_container"] = zcc_info

        # 4. workflow_execution_receipt.json (supports minimal v0 & MARTYRIA v1 collector receipt)
        wf_key = f"{bname}/workflow_execution_receipt.json"
        if wf_key not in snapshot or wf_key not in verified_keys:
            provenance_errors.append("AK04_MISSING_WORKFLOW_EXECUTION_RECEIPT")
        else:
            try:
                wf_doc = _strict_json_loads(snapshot[wf_key], "workflow_execution_receipt.json", MAX_CONTROL_JSON_BYTES)
                if not isinstance(wf_doc, dict):
                    provenance_errors.append("AK04_WORKFLOW_RECEIPT_NOT_OBJECT")
                    wf_doc = {}
            except Exception as exc:
                provenance_errors.append(f"AK04_INVALID_WORKFLOW_RECEIPT_JSON: {exc}")
                wf_doc = {}
            if wf_doc:
                wf_schema = wf_doc.get("schema")
                is_v1_collector = wf_schema == EXECUTION_RECEIPT_SCHEMA_V1
                if require_independent_collector and not is_v1_collector:
                    provenance_errors.append(
                        f"MARTYRIA_INDEPENDENT_COLLECTOR_REQUIRED: expected schema={EXECUTION_RECEIPT_SCHEMA_V1!r}, got {wf_schema!r}"
                    )
                if is_v1_collector:
                    if wf_doc.get("collector_boundary") != COLLECTOR_BOUNDARY:
                        provenance_errors.append(
                            f"MARTYRIA_INVALID_COLLECTOR_BOUNDARY: {wf_doc.get('collector_boundary')!r}"
                        )
                    if expected_policy_hash:
                        exp_pol_norm = "sha256:" + _normalize_sha256_hex(expected_policy_hash, "expected_policy_hash")
                        if wf_doc.get("policy_hash") != exp_pol_norm:
                            provenance_errors.append(
                                f"COLLECTOR_POLICY_HASH_MISMATCH: expected {exp_pol_norm!r}, got {wf_doc.get('policy_hash')!r}"
                            )
                    obs_arts = wf_doc.get("observed_artifacts")
                    if not isinstance(obs_arts, list) or not obs_arts:
                        provenance_errors.append("MARTYRIA_COLLECTOR_MISSING_OBSERVED_ARTIFACTS")
                    else:
                        col_map: dict[str, str] = {}
                        for aidx, oa in enumerate(obs_arts):
                            if not isinstance(oa, dict) or not isinstance(oa.get("path"), str) or not isinstance(oa.get("sha256"), str):
                                provenance_errors.append(f"MARTYRIA_COLLECTOR_ARTIFACT_INVALID: idx={aidx}")
                                continue
                            norm_oa = _normalize_manifest_relpath(oa["path"], bname)
                            if norm_oa is None or norm_oa not in snapshot:
                                provenance_errors.append(f"MARTYRIA_COLLECTOR_ARTIFACT_MISSING_IN_BUNDLE: {oa['path']!r}")
                                continue
                            try:
                                oa_hex = _normalize_sha256_hex(oa["sha256"], oa["path"])
                            except ValueError as exc:
                                provenance_errors.append(str(exc))
                                continue
                            snap_hex = hashlib.sha256(snapshot[norm_oa]).hexdigest()
                            if oa_hex != snap_hex or oa.get("bytes") != len(snapshot[norm_oa]):
                                provenance_errors.append(
                                    f"MARTYRIA_COLLECTOR_ARTIFACT_MISMATCH: {oa['path']}"
                                )
                                continue
                            col_map[oa["path"]] = oa_hex
                        expected_payloads = {
                            p
                            for p in artifact_digests
                            if p not in (prov_rel, f"{bname}/workflow_execution_receipt.json", "release_artifacts/workflow_execution_receipt.json")
                        }
                        missing_col = expected_payloads - set(col_map)
                        if missing_col:
                            provenance_errors.append(f"MARTYRIA_COLLECTOR_MISSING_OBSERVED_PAYLOADS: {sorted(missing_col)}")

                exec_wfs = wf_doc.get("executed_workflows")
                if not isinstance(exec_wfs, list) or not exec_wfs:
                    provenance_errors.append("AK04_WORKFLOW_RECEIPT_EMPTY_OR_INVALID")
                else:
                    obs_wf_ids: list[str] = []
                    for widx, item in enumerate(exec_wfs):
                        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item.get("id"):
                            provenance_errors.append(f"AK04_WORKFLOW_ENTRY_INVALID: idx={widx}")
                            continue
                        if item.get("status") != "ok":
                            provenance_errors.append(
                                f"AK04_EXECUTED_WORKFLOW_NOT_OK: id={item['id']!r}, status={item.get('status')!r}"
                            )
                        if is_v1_collector:
                            if item.get("exit_code") != 0:
                                provenance_errors.append(
                                    f"MARTYRIA_COLLECTOR_STEP_NONZERO_EXIT: id={item['id']!r}, exit_code={item.get('exit_code')!r}"
                                )
                            wt = item.get("observed_wall_time_s")
                            if isinstance(wt, bool) or not isinstance(wt, (int, float)) or not math.isfinite(wt) or wt <= 0.0:
                                provenance_errors.append(f"MARTYRIA_COLLECTOR_INVALID_WALL_TIME: id={item['id']!r}, val={wt!r}")
                        obs_wf_ids.append(item["id"])
                    if len(set(obs_wf_ids)) != len(obs_wf_ids):
                        provenance_errors.append(f"AK04_DUPLICATE_EXECUTED_WORKFLOWS: {obs_wf_ids!r}")
                    target_wfs = expected_workflows if expected_workflows is not None else prov_wfs
                    if target_wfs is not None and set(obs_wf_ids) != set(target_wfs):
                        provenance_errors.append(
                            f"F04_EXECUTED_WORKFLOW_SET_MISMATCH: expected {sorted(target_wfs)}, got {sorted(obs_wf_ids)}"
                        )
                    observed_summary["executed_workflows"] = obs_wf_ids
                    if is_v1_collector:
                        ec = wf_doc.get("execution_context") if isinstance(wf_doc.get("execution_context"), dict) else {}
                        obs_origin = ec.get("execution_origin", "local_fixture")
                        verdict["execution_origin"] = obs_origin
                        if require_hosted_attestation and obs_origin != "github_hosted_runner":
                            provenance_errors.append(
                                f"MT05_LOCAL_FIXTURE_CANNOT_SATISFY_HOSTED_POLICY: execution_origin={obs_origin!r}"
                            )
                        independent_facts_summary["collector_receipt"] = {
                            "schema": wf_schema,
                            "collector_boundary": wf_doc.get("collector_boundary"),
                            "execution_origin": obs_origin,
                            "executed_workflows": obs_wf_ids,
                        }

        evidence_reconciliation["observed_execution_evidence"] = observed_summary
        evidence_reconciliation["workload_self_reported_metrics"] = self_reported_summary
        evidence_reconciliation["independently_observed_execution_facts"] = independent_facts_summary
        mandatory_gates["observed_operational_evidence_f02_f04"] = (
            "PASS" if len(provenance_errors) == obs_ev_before else "FAIL"
        )
        if any("F03_" in e or "AK05_" in e for e in provenance_errors[obs_ev_before:]):
            mandatory_gates["compiler_identity_f03"] = "FAIL"

    verdict["build_provenance"] = (
        "PASS"
        if (
            len(provenance_errors) == 0
            and mandatory_gates["provenance_statement"] == "PASS"
            and mandatory_gates["provenance_subjects"] == "PASS"
            and mandatory_gates["provenance_bindings"] == "PASS"
            and mandatory_gates["compiler_identity_f03"] == "PASS"
            and mandatory_gates["observed_operational_evidence_f02_f04"] in ("PASS", "NOT_APPLICABLE_GENERIC_MODE")
        )
        else "FAIL"
    )

    # External Hosted Sigstore / GitHub Attestation Verification (`M-02`, `M-05`, `MT-02`, `MT-05`, `EP-01`..`EP-05`)
    bundle_parent_h = bundle_dir.parent if bundle_dir.name == "release_artifacts" else bundle_dir
    resolved_sigstore_bundle: Path | None = None
    if sigstore_bundle_path is not None:
        if _has_symlink_component(sigstore_bundle_path) or not sigstore_bundle_path.exists() or not sigstore_bundle_path.is_file():
            hosted_errors.append(f"EP01_INVALID_OR_SYMLINK_SIGSTORE_BUNDLE: {sigstore_bundle_path}")
        elif _is_within(sigstore_bundle_path, bundle_dir) or _is_within(sigstore_bundle_path, bundle_parent_h):
            hosted_errors.append(f"EP01_SIGSTORE_BUNDLE_MUST_BE_OUTSIDE_BUNDLE: {sigstore_bundle_path}")
        else:
            resolved_sigstore_bundle = sigstore_bundle_path
            sigstore_bundle_sha256 = "sha256:" + hashlib.sha256(sigstore_bundle_path.read_bytes()).hexdigest()

    if verify_hosted_attestations_live:
        if not expected_repo or not expected_commit or not expected_workflow_ref:
            hosted_errors.append("EP01_LIVE_HOSTED_VERIFY_MISSING_CONTEXT")
        elif man_key not in snapshot:
            hosted_errors.append("EP02_HOSTED_ATTESTATION_MISSING_MANIFEST_SUBJECT")
        else:
            resolved_bdir = bundle_dir.resolve()
            live_subjects: list[tuple[str, Path, str]] = []
            for man_p, man_hex in sorted(artifact_digests.items()):
                parts = Path(man_p).parts
                fpath = resolved_bdir.joinpath(*parts[1:]) if (parts and parts[0] == bname) else (resolved_bdir / man_p)
                live_subjects.append((man_p, fpath, man_hex))
            man_hex_actual = hashlib.sha256(snapshot[man_key]).hexdigest()
            live_subjects.append((f"{bname}/manifest.json", resolved_bdir / "manifest.json", man_hex_actual))
            for sub_rel, sub_path, sub_hex in live_subjects:
                _, live_err = _verify_single_hosted_subject_via_gh(
                    gh_bin=gh_bin,
                    subject_file=sub_path,
                    subject_rel=sub_rel,
                    expected_hex=sub_hex,
                    expected_repo=expected_repo,
                    expected_commit=expected_commit,
                    expected_workflow_ref=expected_workflow_ref,
                    expected_oidc_issuer=expected_oidc_issuer,
                    sigstore_bundle_path=resolved_sigstore_bundle,
                )
                if live_err:
                    hosted_errors.append(live_err)
    elif hosted_attestation_receipt_path is not None:
        if not allow_synthetic_hosted_receipt_fixture:
            hosted_errors.append("EP01_UNAUTHENTICATED_HOSTED_RECEIPT_REJECTED")
        if _has_symlink_component(hosted_attestation_receipt_path) or not hosted_attestation_receipt_path.exists() or not hosted_attestation_receipt_path.is_file():
            hosted_errors.append(f"INVALID_OR_SYMLINK_HOSTED_RECEIPT_PATH: {hosted_attestation_receipt_path}")
        elif _is_within(hosted_attestation_receipt_path, bundle_dir) or _is_within(hosted_attestation_receipt_path, bundle_parent_h):
            hosted_errors.append(f"HOSTED_RECEIPT_MUST_BE_OUTSIDE_BUNDLE: {hosted_attestation_receipt_path}")
        else:
            try:
                hr_raw = hosted_attestation_receipt_path.read_bytes()
                hosted_receipt_sha256 = "sha256:" + hashlib.sha256(hr_raw).hexdigest()
                hr = _strict_json_loads(hr_raw, "hosted_attestation_receipt.json", MAX_CONTROL_JSON_BYTES)
                if not isinstance(hr, dict):
                    hosted_errors.append("HOSTED_RECEIPT_ROOT_NOT_OBJECT")
                    hr = {}
            except Exception as exc:
                hosted_errors.append(f"INVALID_HOSTED_RECEIPT_JSON: {exc}")
                hr = {}
            if hr:
                if hr.get("schema") != HOSTED_RECEIPT_SCHEMA_V1:
                    hosted_errors.append(f"INVALID_HOSTED_RECEIPT_SCHEMA: {hr.get('schema')!r}")
                if hr.get("gh_exit_code") != 0 or hr.get("all_subjects_verified") is not True:
                    hosted_errors.append("HOSTED_RECEIPT_NOT_ALL_SUBJECTS_VERIFIED")
                if expected_repo and hr.get("repository") != expected_repo:
                    hosted_errors.append(f"HOSTED_RECEIPT_REPO_MISMATCH: {hr.get('repository')!r} != {expected_repo!r}")
                if expected_commit and (hr.get("source_commit") or "").lower() != expected_commit.lower():
                    hosted_errors.append(f"HOSTED_RECEIPT_COMMIT_MISMATCH: {hr.get('source_commit')!r} != {expected_commit!r}")
                if hr.get("predicate_type") != SLSA_PROVENANCE_V1:
                    hosted_errors.append(f"HOSTED_RECEIPT_INVALID_PREDICATE: {hr.get('predicate_type')!r}")
                if hr.get("oidc_issuer") != expected_oidc_issuer:
                    hosted_errors.append(f"HOSTED_RECEIPT_OIDC_ISSUER_MISMATCH: {hr.get('oidc_issuer')!r} != {expected_oidc_issuer!r}")
                if expected_workflow_ref and hr.get("signer_workflow") != expected_workflow_ref:
                    hosted_errors.append(
                        f"HOSTED_RECEIPT_SIGNER_WORKFLOW_MISMATCH: {hr.get('signer_workflow')!r} != {expected_workflow_ref!r}"
                    )
                vsubs = hr.get("verified_subjects")
                if not isinstance(vsubs, list) or not vsubs:
                    hosted_errors.append("HOSTED_RECEIPT_EMPTY_SUBJECTS")
                else:
                    hr_map: dict[str, str] = {}
                    for sidx, item in enumerate(vsubs):
                        if not isinstance(item, dict) or item.get("attestation_verified") is not True:
                            hosted_errors.append(f"HOSTED_SUBJECT_UNVERIFIED: idx={sidx}")
                            continue
                        sp = item.get("path")
                        sd = item.get("sha256")
                        if not isinstance(sp, str) or not isinstance(sd, str):
                            hosted_errors.append(f"HOSTED_SUBJECT_INVALID: idx={sidx}")
                            continue
                        try:
                            hr_map[sp] = _normalize_sha256_hex(sd, sp)
                        except ValueError as exc:
                            hosted_errors.append(str(exc))
                    for man_p, man_hex in artifact_digests.items():
                        if man_p not in hr_map:
                            hosted_errors.append(f"M05_HOSTED_ATTESTATION_MISSING_SUBJECT: {man_p}")
                        elif hr_map[man_p] != man_hex:
                            hosted_errors.append(f"M05_HOSTED_SUBJECT_DIGEST_MISMATCH: {man_p}")
                    man_sub_key = f"{bname}/manifest.json"
                    man_hex_actual = hashlib.sha256(snapshot[man_key]).hexdigest() if man_key in snapshot else ""
                    if man_sub_key not in hr_map:
                        hosted_errors.append(f"EP02_HOSTED_ATTESTATION_MISSING_MANIFEST_SUBJECT: {man_sub_key}")
                    elif hr_map[man_sub_key] != man_hex_actual:
                        hosted_errors.append(f"EP02_HOSTED_MANIFEST_DIGEST_MISMATCH: {man_sub_key}")
    return _finalize()


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="ZKAEDI SPHRAGIS Standalone Independent Release & Provenance Verifier (EPIPHANEIA)"
    )
    p.add_argument("--bundle-dir", required=True, help="Path to release_artifacts directory")
    p.add_argument("--trust-roots", default=None, help="External trust_roots.json path (outside bundle)")
    p.add_argument("--acceptance-policy", default=None, help="External acceptance_policy.json path (outside bundle)")
    p.add_argument("--hosted-attestation-receipt", default=None, help="External synthetic hosted_attestation_receipt.json path (requires --allow-synthetic-hosted-receipt-fixture)")
    p.add_argument("--allow-hosted-oidc-only", action="store_true", help="Allow OIDC-only hosted attestation mode without permanent Ed25519 keys (requires external hosted acceptance policy)")
    p.add_argument("--verify-hosted-attestations-live", action="store_true", help="Directly execute `gh attestation verify` against every manifested artifact and manifest.json")
    p.add_argument("--sigstore-bundle", default=None, help="Optional offline Sigstore bundle path for `--verify-hosted-attestations-live`")
    p.add_argument("--gh-bin", default="gh", help="Path to GitHub CLI binary for hosted attestation verification")
    p.add_argument("--allow-synthetic-hosted-receipt-fixture", action="store_true", help="Explicitly allow synthetic unauthenticated hosted receipt fixtures (never produces HOSTED_OPERATIONAL_AUTHENTICATED)")
    p.add_argument("--expected-repo", default=None)
    p.add_argument("--expected-commit", default=None)
    p.add_argument("--expected-workload-contract", default=None)
    p.add_argument("--expected-zcc-sha256", default=None)
    p.add_argument("--expected-policy-hash", default=None)
    p.add_argument("--max-runtime-seconds", type=float, default=10.0)
    p.add_argument("--expected-observations", default=None)
    p.add_argument("--expected-workflows", default=None)
    p.add_argument("--reference-time-utc", default=None)
    p.add_argument("--allow-non-production-keys", action="store_true")
    p.add_argument("--allow-legacy-unauthenticated", action="store_true")
    p.add_argument("--allow-authentikos-v2-legacy", action="store_true")
    p.add_argument("--provenance-mode", default="operational", choices=("operational", "generic"))
    p.add_argument("--max-total-bundle-bytes", type=int, default=MAX_TOTAL_BUNDLE_BYTES)
    p.add_argument("--max-dir-depth", type=int, default=MAX_DIR_DEPTH)
    p.add_argument("--crypto-backend", default="auto", choices=("auto", "cryptography", "openssl"))
    p.add_argument("--json-out", default=None)
    return p


def main(argv: list[str] | None = None) -> int:
    try:
        args = _build_parser().parse_args(argv)
        exp_obs = (
            [x.strip() for x in args.expected_observations.split(",") if x.strip()]
            if args.expected_observations is not None
            else None
        )
        exp_wfs = (
            [x.strip() for x in args.expected_workflows.split(",") if x.strip()]
            if args.expected_workflows is not None
            else None
        )

        bundle_path = Path(args.bundle_dir)
        json_out_path = Path(args.json_out) if args.json_out else None
        if json_out_path is not None:
            resolved_bundle = bundle_path.resolve()
            bundle_parent = resolved_bundle.parent if resolved_bundle.name == "release_artifacts" else resolved_bundle
            if _is_within(json_out_path, resolved_bundle) or _is_within(json_out_path, bundle_parent):
                verdict = {
                    "schema": "zkaedi.sphragis.verification_verdict.v4",
                    "bundle_dir": str(bundle_path),
                    "content_integrity": "FAIL",
                    "cryptographic_authentication": "FAIL",
                    "build_provenance": "FAIL",
                    "qualification_verdict": "REJECTED",
                    "overall_verdict": "FAIL",
                    "errors": [f"AK07_JSON_OUT_MUST_BE_OUTSIDE_BUNDLE: {json_out_path}"],
                }
                print(json.dumps(verdict, indent=2, sort_keys=True))
                return 1

        verdict = verify_bundle(
            bundle_dir=bundle_path,
            trust_roots_path=Path(args.trust_roots) if args.trust_roots else None,
            expected_repo=args.expected_repo,
            expected_commit=args.expected_commit,
            expected_workload_contract=args.expected_workload_contract,
            expected_zcc_sha256=args.expected_zcc_sha256,
            expected_policy_hash=args.expected_policy_hash,
            max_runtime_seconds=args.max_runtime_seconds,
            expected_observations=exp_obs,
            expected_workflows=exp_wfs,
            reference_time_utc=args.reference_time_utc,
            allow_non_production_keys=args.allow_non_production_keys,
            allow_legacy_unauthenticated=args.allow_legacy_unauthenticated,
            allow_authentikos_v2_legacy=args.allow_authentikos_v2_legacy,
            acceptance_policy_path=Path(args.acceptance_policy) if args.acceptance_policy else None,
            hosted_attestation_receipt_path=Path(args.hosted_attestation_receipt) if args.hosted_attestation_receipt else None,
            allow_hosted_oidc_only=args.allow_hosted_oidc_only,
            verify_hosted_attestations_live=args.verify_hosted_attestations_live,
            sigstore_bundle_path=Path(args.sigstore_bundle) if args.sigstore_bundle else None,
            gh_bin=args.gh_bin,
            allow_synthetic_hosted_receipt_fixture=args.allow_synthetic_hosted_receipt_fixture,
            provenance_mode=args.provenance_mode,
            max_total_bundle_bytes=args.max_total_bundle_bytes,
            max_dir_depth=args.max_dir_depth,
            crypto_backend=args.crypto_backend,
        )
        out_txt = json.dumps(verdict, indent=2, sort_keys=True) + "\n"
        if json_out_path is not None:
            json_out_path.write_text(out_txt, encoding="utf-8")
        print(out_txt, end="")
        if verdict["overall_verdict"] in (
            "AUTHENTICATED_PROVENANCE_PASS",
            "CONTENT_INTEGRITY_ONLY_LEGACY_UNAUTHENTICATED",
            "SYNTHETIC_FIXTURE_PASS_NOT_HOSTED_AUTHENTICATED",
        ):
            return 0
        return 1
    except Exception as exc:
        err_verdict = {
            "schema": "zkaedi.sphragis.verification_verdict.v4",
            "content_integrity": "FAIL",
            "cryptographic_authentication": "FAIL",
            "build_provenance": "FAIL",
            "qualification_verdict": "REJECTED",
            "overall_verdict": "FAIL",
            "errors": [f"VERIFIER_EXCEPTION_FAIL_CLOSED: {exc}"],
        }
        print(json.dumps(err_verdict, indent=2, sort_keys=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
