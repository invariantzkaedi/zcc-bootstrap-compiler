#!/usr/bin/env python3
"""
ZKAEDI SPHRAGIS OMEGA II (AKRIBEIA) — Standalone Independent Artifact & Provenance Verifier.

Strictly isolated from producer modules: imports Python stdlib (plus optional external
`cryptography` library or `openssl` binary) ONLY. Never imports `sign_release_artifacts`
or `sphragis_provenance`.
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
IN_TOTO_STATEMENT_V1 = "https://in-toto.io/Statement/v1"
SLSA_PROVENANCE_V1 = "https://slsa.dev/provenance/v1"

MAX_CONTROL_JSON_BYTES = 1_048_576
MAX_ARTIFACT_FILE_BYTES = 64 * 1024 * 1024
MAX_BUNDLE_FILES = 256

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


def _snapshot_bundle_immutable(bundle_dir: Path) -> tuple[dict[str, bytes] | None, list[str]]:
    """Capture an immutable bounded single-pass in-memory snapshot of bundle_dir (`AK-07`)."""
    errs: list[str] = []
    if _has_symlink_component(bundle_dir) or not bundle_dir.exists() or not bundle_dir.is_dir():
        return None, [f"BUNDLE_DIR_INVALID_OR_SYMLINK: {bundle_dir}"]

    snapshot: dict[str, bytes] = {}
    root = bundle_dir.resolve()
    stack = [root]
    file_count = 0

    while stack:
        cur = stack.pop()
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
                stack.append(entry)
                continue
            if not entry.is_file():
                errs.append(f"NON_REGULAR_FILE_FORBIDDEN_IN_BUNDLE: {entry.relative_to(root).as_posix()}")
                continue
            file_count += 1
            if file_count > MAX_BUNDLE_FILES:
                errs.append(f"BUNDLE_FILE_COUNT_EXCEEDED: > {MAX_BUNDLE_FILES}")
                return snapshot, errs
            rel_posix = entry.relative_to(root).as_posix()
            key = f"{bundle_dir.name}/{rel_posix}"
            try:
                sz = entry.stat().st_size
                if sz > MAX_ARTIFACT_FILE_BYTES:
                    errs.append(f"ARTIFACT_FILE_TOO_LARGE: {key} ({sz} > {MAX_ARTIFACT_FILE_BYTES})")
                    continue
                snapshot[key] = entry.read_bytes()
            except OSError as exc:
                errs.append(f"ARTIFACT_READ_ERROR: {key}: {exc}")

    return snapshot, errs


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
    provenance_mode: str = "operational",
    crypto_backend: str = "auto",
) -> dict[str, Any]:
    integrity_errors: list[str] = []
    auth_errors: list[str] = []
    provenance_errors: list[str] = []
    global_errors: list[str] = []
    mandatory_gates: dict[str, str] = {g: "NOT_EXECUTED" for g in MANDATORY_GATE_NAMES}
    informational_metadata: dict[str, Any] = {}
    evidence_reconciliation: dict[str, Any] = {
        "provenance_mode": provenance_mode,
        "operational_qualification_claimed": provenance_mode == "operational",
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
        "observed_execution_evidence": {},
    }

    verdict: dict[str, Any] = {
        "schema": "zkaedi.sphragis.verification_verdict.v2",
        "bundle_dir": str(bundle_dir),
        "content_integrity": "FAIL",
        "cryptographic_authentication": "FAIL",
        "build_provenance": "FAIL",
        "overall_verdict": "FAIL",
        "manifest_version": None,
        "key_class": None,
        "bundle_hash": None,
        "trust_root_key_id": None,
        "crypto_backend": None,
        "crypto_version": None,
        "trusted_time_limitation": (
            "Offline verification treats signed_at_utc inside manifest/signature as signer-asserted "
            "(no RFC 3161 TSA or Rekor log integration active in SPHRAGIS OMEGA II)."
        ),
        "mandatory_gates": mandatory_gates,
        "informational_metadata": informational_metadata,
        "evidence_reconciliation": evidence_reconciliation,
        "errors": [],
    }

    def _finalize() -> dict[str, Any]:
        combined: list[str] = []
        seen_e: set[str] = set()
        for e in (*global_errors, *integrity_errors, *auth_errors, *provenance_errors):
            if e not in seen_e:
                seen_e.add(e)
                combined.append(e)
        verdict["errors"] = combined
        # AK-01 invariant: never return PASS if any error exists or any mandatory gate is non-PASS
        v_num = verdict["manifest_version"]
        if v_num == 1 and allow_legacy_unauthenticated:
            if verdict["content_integrity"] == "PASS" and len(combined) == 0:
                verdict["overall_verdict"] = "CONTENT_INTEGRITY_ONLY_LEGACY_UNAUTHENTICATED"
            else:
                verdict["overall_verdict"] = "FAIL"
        elif v_num == 1:
            verdict["overall_verdict"] = "REJECTED_LEGACY_UNAUTHENTICATED"
        else:
            allowed_prov_gate = {"PASS"} if provenance_mode == "operational" else {"PASS", "NOT_APPLICABLE_GENERIC_MODE"}
            all_gates_ok = all(
                (val in allowed_prov_gate if g == "observed_operational_evidence_f02_f04" else val == "PASS")
                for g, val in mandatory_gates.items()
            )
            if (
                verdict["content_integrity"] == "PASS"
                and verdict["cryptographic_authentication"] == "PASS"
                and verdict["build_provenance"] == "PASS"
                and len(combined) == 0
                and all_gates_ok
            ):
                verdict["overall_verdict"] = "AUTHENTICATED_PROVENANCE_PASS"
            else:
                verdict["overall_verdict"] = "FAIL"
        return verdict

    if provenance_mode not in ("operational", "generic"):
        global_errors.append(f"INVALID_PROVENANCE_MODE: {provenance_mode!r}")
        return _finalize()

    if (
        isinstance(max_runtime_seconds, bool)
        or not isinstance(max_runtime_seconds, (int, float))
        or not math.isfinite(max_runtime_seconds)
        or max_runtime_seconds <= 0.0
    ):
        global_errors.append(f"INVALID_MAX_RUNTIME_SECONDS: {max_runtime_seconds!r}")
        return _finalize()

    # AK-07: Take single-pass immutable snapshot (checks symlinks & size bounds)
    snapshot, snap_errs = _snapshot_bundle_immutable(bundle_dir)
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

    # Self-embedded keys forbidden (AK-01: routed directly to auth_errors + hygiene gate)
    for fk in PUBLIC_KEY_FIELD_NAMES:
        if fk in manifest:
            auth_errors.append(f"SELF_EMBEDDED_KEY_FORBIDDEN_IN_MANIFEST: {fk}")

    if version == 2:
        extra_man = set(manifest.keys()) - MANIFEST_V2_REQUIRED_KEYS
        missing_man = MANIFEST_V2_REQUIRED_KEYS - set(manifest.keys())
        if missing_man:
            integrity_errors.append(f"MANIFEST_V2_MISSING_FIELDS: {sorted(missing_man)}")
        if extra_man:
            integrity_errors.append(f"MANIFEST_V2_UNEXPECTED_FIELDS: {sorted(extra_man)}")
        if manifest.get("schema") != MANIFEST_SCHEMA_V2:
            integrity_errors.append(f"INVALID_MANIFEST_V2_SCHEMA: {manifest.get('schema')!r}")
        if manifest.get("signing_algorithm") != "Ed25519":
            integrity_errors.append(f"UNSUPPORTED_MANIFEST_SIGNING_ALGORITHM: {manifest.get('signing_algorithm')!r}")
        expected_excl = ["release_artifacts/manifest.json", "release_artifacts/manifest.sig.json"]
        if manifest.get("excluded_from_bundle_hash") != expected_excl:
            integrity_errors.append(
                f"INVALID_EXCLUDED_FROM_BUNDLE_HASH: expected {expected_excl!r}, got {manifest.get('excluded_from_bundle_hash')!r}"
            )
    else:
        if manifest.get("excluded_from_bundle_hash") != ["release_artifacts/manifest.json"]:
            integrity_errors.append("INVALID_LEGACY_V1_EXCLUDED_FROM_BUNDLE_HASH")

    mandatory_gates["manifest_schema_and_version"] = "PASS" if not integrity_errors else "FAIL"

    # Bundle hash check (explicit gate + integrity_errors)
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

    # Artifact inventory & digest check strictly from immutable snapshot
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
    if version == 2:
        excluded_keys.add(f"{bname}/manifest.sig.json")

    custody_ok = True
    for snap_key, raw_bytes in sorted(snapshot.items()):
        fname = PurePosixPath(snap_key).name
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

    # G08: Legacy AION v1 handling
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

    # Version 2 Cryptographic Authentication (`G01`, `G02`, `AK-03`, `AK-06`, `AK-07`)
    sig_key = f"{bname}/manifest.sig.json"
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
        missing_sig = SIGNATURE_V2_REQUIRED_KEYS - set(sig_obj.keys())
        extra_sig = set(sig_obj.keys()) - SIGNATURE_V2_REQUIRED_KEYS
        if missing_sig:
            auth_errors.append(f"MANIFEST_SIG_MISSING_FIELDS: {sorted(missing_sig)}")
        if extra_sig:
            auth_errors.append(f"MANIFEST_SIG_UNEXPECTED_FIELDS: {sorted(extra_sig)}")
        if sig_obj.get("schema") != SIGNATURE_SCHEMA_V2:
            auth_errors.append(f"INVALID_SIG_SCHEMA: {sig_obj.get('schema')!r}")
        if sig_obj.get("algorithm") != "Ed25519":
            auth_errors.append(f"UNSUPPORTED_SIG_ALGORITHM: {sig_obj.get('algorithm')!r}")
        if sig_obj.get("domain_separator") != DOMAIN_SEPARATOR:
            auth_errors.append(f"INVALID_DOMAIN_SEPARATOR: {sig_obj.get('domain_separator')!r}")

        info_block = sig_obj.get("informational")
        if not isinstance(info_block, dict):
            auth_errors.append("SIG_INFORMATIONAL_BLOCK_MUST_BE_OBJECT")
        else:
            informational_metadata.update(info_block)

    # Authenticated metadata semantics (AK-03) inside signed manifest.json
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

    if sig_obj:
        if sig_obj.get("non_production_key") is not man_non_prod or sig_obj.get("key_class") != man_key_class:
            auth_errors.append("SIG_ENVELOPE_KEY_CLASS_MISMATCH_VS_AUTHENTICATED_MANIFEST")

    # External trust roots boundary (`trust_roots_external_boundary`)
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
            tr_loaded = _strict_json_loads(tr_raw, "trust_roots.json", MAX_CONTROL_JSON_BYTES)
            if not isinstance(tr_loaded, dict):
                auth_errors.append("TRUST_ROOTS_ROOT_NOT_OBJECT")
            else:
                trust_roots = tr_loaded
        except Exception as exc:
            auth_errors.append(f"INVALID_TRUST_ROOTS_JSON: {exc}")

    # Trust roots schema validation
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

    # Signature envelope digest checks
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

    # Key lifecycle and trust policy authorization (`AK-03`, `G06`)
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
        if tr_non_prod_raw is False and man_non_prod is True:
            auth_errors.append("KEY_CLASS_MISMATCH_VS_TRUST_ROOT: production trust root rejects non_production_key=true")
        if tr_key_class is not None and tr_key_class != man_key_class:
            auth_errors.append(f"KEY_CLASS_MISMATCH_VS_TRUST_ROOT: root={tr_key_class!r}, manifest={man_key_class!r}")

        if (man_non_prod is True or tr_non_prod_raw is True) and not allow_non_production_keys:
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
                auth_errors.append(
                    f"SIGNATURE_OUTSIDE_KEY_VALIDITY_WINDOW: signed_at={signed_ts}"
                )
            if signed_dt > ref_dt + datetime.timedelta(seconds=300):
                auth_errors.append(f"SIGNATURE_FUTURE_DATED: signed_at={signed_ts}")
            if status == "active" and (ref_dt < nb_dt or ref_dt > na_dt):
                auth_errors.append(
                    f"ACTIVE_KEY_EXPIRED_OR_NOT_YET_VALID_AT_REF_TIME: ref={ref_dt.isoformat()}"
                )
        except ValueError as exc:
            auth_errors.append(f"INVALID_LIFECYCLE_TIMESTAMP: {exc}")

    mandatory_gates["key_lifecycle_and_authorization"] = (
        "PASS" if (matched_key is not None and len(auth_errors) == kc_before) else "FAIL"
    )

    # Cryptographic Ed25519 signature verification gate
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

    verdict["cryptographic_authentication"] = (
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

    # G03 + AK-04 + AK-05 + AK-06 Build Provenance & Operational Evidence Reconciliation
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

    # Provenance subjects gate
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

    # Extract provenance sections & check caller/provenance bindings
    bind_before = len(provenance_errors)
    prov_zcc_hex: str | None = None
    prov_gcc_hex: str | None = None
    prov_obs: list[str] | None = None
    prov_wfs: list[str] | None = None
    prov_policy_hash: str | None = None

    if prov_obj:
        pred = prov_obj.get("predicate") if isinstance(prov_obj.get("predicate"), dict) else {}
        bdef = pred.get("buildDefinition") if isinstance(pred.get("buildDefinition"), dict) else {}
        ext_p = bdef.get("externalParameters") if isinstance(bdef.get("externalParameters"), dict) else {}
        res_deps = bdef.get("resolvedDependencies") if isinstance(bdef.get("resolvedDependencies"), list) else []

        evidence_reconciliation["signed_provenance_assertions"] = {
            "repository": ext_p.get("repository"),
            "source_commit": ext_p.get("source_commit"),
            "workload_contract_id": ext_p.get("workload_contract_id"),
            "policy_hash": ext_p.get("policy_hash"),
            "expected_observations": ext_p.get("expected_observations"),
            "expected_workflows": ext_p.get("expected_workflows"),
        }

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

        # F03 Compiler identity gate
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
        evidence_reconciliation["signed_provenance_assertions"]["executing_zcc_sha256"] = prov_zcc_hex
        evidence_reconciliation["signed_provenance_assertions"]["reference_gcc_sha256"] = prov_gcc_hex
        mandatory_gates["compiler_identity_f03"] = (
            "PASS" if len(provenance_errors) == comp_before else "FAIL"
        )
    else:
        mandatory_gates["provenance_bindings"] = "FAIL"
        mandatory_gates["compiler_identity_f03"] = "FAIL"

    # AK-04 & AK-05 Observed operational execution evidence reconciliation
    if provenance_mode == "generic":
        mandatory_gates["observed_operational_evidence_f02_f04"] = "NOT_APPLICABLE_GENERIC_MODE"
    else:
        obs_ev_before = len(provenance_errors)
        observed_summary: dict[str, Any] = {}

        # 1. chimera_run_report.json (REQUIRED in operational mode)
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
                observed_summary["chimera_run_report"] = {
                    "status": creport.get("status"),
                    "observation_ids": rep_obs,
                    "raw_timings_s": raw_timings,
                }

        # 2. sandbox_attestation.json (REQUIRED in operational mode)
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
                observed_summary["sandbox_attestation"] = {
                    "status": att.get("status"),
                    "reference_gcc_sha256": att_gcc_hex,
                }

        # 3. zcc_container.sha256 (REQUIRED in operational mode -> AK-05)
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
                observed_summary["zcc_container"] = {
                    "path": obs_zcc_path,
                    "sha256": obs_zcc_hex,
                }

        # 4. workflow_execution_receipt.json (REQUIRED in operational mode -> AK-04 + F04)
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
                        obs_wf_ids.append(item["id"])
                    if len(set(obs_wf_ids)) != len(obs_wf_ids):
                        provenance_errors.append(f"AK04_DUPLICATE_EXECUTED_WORKFLOWS: {obs_wf_ids!r}")
                    target_wfs = expected_workflows if expected_workflows is not None else prov_wfs
                    if target_wfs is not None and set(obs_wf_ids) != set(target_wfs):
                        provenance_errors.append(
                            f"F04_EXECUTED_WORKFLOW_SET_MISMATCH: expected {sorted(target_wfs)}, got {sorted(obs_wf_ids)}"
                        )
                    observed_summary["executed_workflows"] = obs_wf_ids

        evidence_reconciliation["observed_execution_evidence"] = observed_summary
        mandatory_gates["observed_operational_evidence_f02_f04"] = (
            "PASS" if len(provenance_errors) == obs_ev_before else "FAIL"
        )
        # Re-bind F03 gate if operational observed ZCC/GCC cross-check failed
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
    return _finalize()


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="ZKAEDI SPHRAGIS Standalone Independent Release & Provenance Verifier (AKRIBEIA)"
    )
    p.add_argument("--bundle-dir", required=True, help="Path to release_artifacts directory")
    p.add_argument("--trust-roots", default=None, help="External trust_roots.json path (outside bundle)")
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
    p.add_argument("--provenance-mode", default="operational", choices=("operational", "generic"))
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
                    "schema": "zkaedi.sphragis.verification_verdict.v2",
                    "bundle_dir": str(bundle_path),
                    "content_integrity": "FAIL",
                    "cryptographic_authentication": "FAIL",
                    "build_provenance": "FAIL",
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
            provenance_mode=args.provenance_mode,
            crypto_backend=args.crypto_backend,
        )
        out_txt = json.dumps(verdict, indent=2, sort_keys=True) + "\n"
        if json_out_path is not None:
            json_out_path.write_text(out_txt, encoding="utf-8")
        print(out_txt, end="")
        if verdict["overall_verdict"] in (
            "AUTHENTICATED_PROVENANCE_PASS",
            "CONTENT_INTEGRITY_ONLY_LEGACY_UNAUTHENTICATED",
        ):
            return 0
        return 1
    except Exception as exc:
        err_verdict = {
            "schema": "zkaedi.sphragis.verification_verdict.v2",
            "content_integrity": "FAIL",
            "cryptographic_authentication": "FAIL",
            "build_provenance": "FAIL",
            "overall_verdict": "FAIL",
            "errors": [f"VERIFIER_EXCEPTION_FAIL_CLOSED: {exc}"],
        }
        print(json.dumps(err_verdict, indent=2, sort_keys=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
