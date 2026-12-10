#!/usr/bin/env python3
"""
ZKAEDI SPHRAGIS OMEGA I — Standalone Independent Artifact & Provenance Verifier.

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

ED25519_SPKI_DER_PREFIX = bytes.fromhex("302a300506032b6570032100")
PRIVATE_KEY_HEADER_RE = re.compile(rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")
PUBLIC_KEY_FIELD_NAMES = {"public_key", "public_key_pem", "trusted_keys", "trust_roots"}
FORBIDDEN_KEY_EXTENSIONS = {".pem", ".pub", ".key", ".p8"}


def _canonical_json_bytes(obj: Any) -> bytes:
    return json.dumps(
        obj,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def _parse_utc_iso(ts: Any, label: str) -> datetime.datetime:
    if not isinstance(ts, str) or not ts.endswith("Z"):
        raise ValueError(f"{label} must be an ISO-8601 UTC string ending with 'Z': {ts!r}")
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


def _find_openssl_bin() -> str | None:
    env_bin = os.environ.get("SPHRAGIS_OPENSSL_BIN")
    if env_bin and Path(env_bin).is_file():
        return env_bin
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


def _resolve_safe_bundle_path(raw_path: str, bundle_dir: Path) -> Path | None:
    if not isinstance(raw_path, str) or not raw_path or "\\" in raw_path or raw_path.startswith("/"):
        return None
    posix = PurePosixPath(raw_path)
    parts = posix.parts
    if not parts or ".." in parts or "." in parts:
        return None
    if parts[0] == bundle_dir.name:
        parts = parts[1:]
    if not parts:
        return None
    candidate = bundle_dir.joinpath(*parts)
    if candidate.is_symlink():
        return None
    resolved = candidate.resolve()
    try:
        resolved.relative_to(bundle_dir)
    except ValueError:
        return None
    if resolved == bundle_dir:
        return None
    return resolved


def _check_raw_timings_from_report(report: dict[str, Any], max_runtime_seconds: float) -> tuple[bool, list[str]]:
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

    if report.get("status") == "ok" and not timings:
        dur = report.get("duration_ms")
        if "within_10s_policy_budget" in report:
            errors.append(
                "F02_CLAIMED_BUDGET_WITHOUT_RAW_PER_EXEC_TIMINGS: "
                "within_10s_policy_budget cannot be verified without raw per-execution timings"
            )
        elif isinstance(dur, bool) or not isinstance(dur, (int, float)) or not math.isfinite(dur) or dur <= 0:
            errors.append("F02_MISSING_RAW_TIMINGS_AND_INVALID_DURATION_MS")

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

    return (len(errors) == 0), errors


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
    crypto_backend: str = "auto",
) -> dict[str, Any]:
    errors: list[str] = []
    checks: dict[str, str] = {}
    verdict: dict[str, Any] = {
        "schema": "zkaedi.sphragis.verification_verdict.v1",
        "bundle_dir": str(bundle_dir),
        "content_integrity": "FAIL",
        "cryptographic_authentication": "FAIL",
        "build_provenance": "FAIL",
        "overall_verdict": "FAIL",
        "manifest_version": None,
        "bundle_hash": None,
        "trust_root_key_id": None,
        "crypto_backend": None,
        "crypto_version": None,
        "trusted_time_limitation": (
            "Offline verification treats signed_at_utc inside manifest/signature as signer-asserted "
            "(no RFC 3161 TSA or Rekor log integration active in SPHRAGIS OMEGA I)."
        ),
        "checks": checks,
        "errors": errors,
    }

    if not bundle_dir.exists() or bundle_dir.is_symlink() or not bundle_dir.is_dir():
        errors.append(f"BUNDLE_DIR_INVALID: {bundle_dir}")
        return verdict
    resolved_bundle = bundle_dir.resolve()

    manifest_path = resolved_bundle / "manifest.json"
    if not manifest_path.exists() or manifest_path.is_symlink() or not manifest_path.is_file():
        errors.append("MISSING_OR_SYMLINK_MANIFEST")
        return verdict

    try:
        manifest_bytes = manifest_path.read_bytes()
        manifest = json.loads(manifest_bytes.decode("utf-8"))
    except Exception as exc:
        errors.append(f"INVALID_MANIFEST_JSON: {exc}")
        return verdict

    if not isinstance(manifest, dict):
        errors.append("MANIFEST_ROOT_NOT_OBJECT")
        return verdict

    # Forbid self-supplied keys inside manifest.json
    for fk in PUBLIC_KEY_FIELD_NAMES:
        if fk in manifest:
            errors.append(f"SELF_EMBEDDED_KEY_FORBIDDEN_IN_MANIFEST: {fk}")

    version = manifest.get("version", 1)
    verdict["manifest_version"] = version
    if version not in (1, 2):
        errors.append(f"UNSUPPORTED_MANIFEST_VERSION: {version!r}")
        return verdict

    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, list) or len(artifacts) == 0:
        errors.append("MANIFEST_ARTIFACTS_EMPTY_OR_INVALID")
        return verdict

    expected_bundle_hash = manifest.get("bundle_hash")
    actual_bundle_hash = "sha256:" + hashlib.sha256(
        json.dumps(artifacts, sort_keys=True).encode("utf-8")
    ).hexdigest()
    verdict["bundle_hash"] = actual_bundle_hash
    if expected_bundle_hash != actual_bundle_hash:
        errors.append(
            f"BUNDLE_HASH_MISMATCH: expected {expected_bundle_hash!r}, got {actual_bundle_hash!r}"
        )

    integrity_errors_start = len(errors)
    verified_paths: set[Path] = set()
    artifact_digests: dict[str, str] = {}

    for idx, item in enumerate(artifacts):
        if not isinstance(item, dict):
            errors.append(f"ARTIFACT_ENTRY_NOT_OBJECT: idx={idx}")
            continue
        raw_path = item.get("path")
        exp_digest = item.get("sha256")
        if not isinstance(raw_path, str) or not isinstance(exp_digest, str):
            errors.append(f"ARTIFACT_MISSING_PATH_OR_SHA256: idx={idx}")
            continue
        resolved = _resolve_safe_bundle_path(raw_path, resolved_bundle)
        if resolved is None:
            errors.append(f"UNSAFE_ARTIFACT_PATH: {raw_path!r}")
            continue
        if resolved in verified_paths:
            errors.append(f"DUPLICATE_ARTIFACT_PATH: {raw_path!r}")
            continue
        if not resolved.exists() or not resolved.is_file():
            errors.append(f"MISSING_ARTIFACT_FILE: {raw_path!r}")
            continue
        try:
            norm_exp = _normalize_sha256_hex(exp_digest, raw_path)
        except ValueError as exc:
            errors.append(f"INVALID_ARTIFACT_DIGEST: {exc}")
            continue
        actual_hex = hashlib.sha256(resolved.read_bytes()).hexdigest()
        if actual_hex != norm_exp:
            errors.append(
                f"ARTIFACT_CHECKSUM_MISMATCH: {raw_path} expected {norm_exp} got {actual_hex}"
            )
            continue
        verified_paths.add(resolved)
        artifact_digests[raw_path] = actual_hex

    excluded_names = {"manifest.json"}
    if version == 2:
        excluded_names.add("manifest.sig.json")

    for entry in sorted(resolved_bundle.rglob("*")):
        if entry.is_symlink():
            errors.append(f"SYMLINK_FORBIDDEN_IN_BUNDLE: {entry.name}")
            continue
        if entry.is_file():
            raw_bytes = entry.read_bytes()
            if PRIVATE_KEY_HEADER_RE.search(raw_bytes):
                errors.append(f"PRIVATE_KEY_MATERIAL_FORBIDDEN_IN_BUNDLE: {entry.name}")
            if version == 2 and entry.suffix.lower() in FORBIDDEN_KEY_EXTENSIONS:
                errors.append(f"KEY_FILE_FORBIDDEN_IN_BUNDLE: {entry.name}")
            if entry.name not in excluded_names and entry.resolve() not in verified_paths:
                errors.append(f"UNLISTED_ARTIFACT_IN_BUNDLE: {entry.name}")

    content_ok = len(errors) == integrity_errors_start
    verdict["content_integrity"] = "PASS" if content_ok else "FAIL"
    checks["content_integrity"] = verdict["content_integrity"]

    # G07: Legacy AION v1 compatibility path
    if version == 1:
        if not allow_legacy_unauthenticated:
            errors.append(
                "REJECTED_LEGACY_UNAUTHENTICATED: version 1 manifest lacks Ed25519 signature and provenance"
            )
            verdict["cryptographic_authentication"] = "FAIL"
            verdict["build_provenance"] = "FAIL"
            verdict["overall_verdict"] = "REJECTED_LEGACY_UNAUTHENTICATED"
            checks["cryptographic_authentication"] = "REJECTED_LEGACY_V1"
            checks["build_provenance"] = "REJECTED_LEGACY_V1"
            return verdict

        verdict["cryptographic_authentication"] = "UNAUTHENTICATED_LEGACY"
        verdict["build_provenance"] = "UNAUTHENTICATED_LEGACY"
        checks["cryptographic_authentication"] = "UNAUTHENTICATED_LEGACY"
        checks["build_provenance"] = "UNAUTHENTICATED_LEGACY"
        if content_ok:
            verdict["overall_verdict"] = "CONTENT_INTEGRITY_ONLY_LEGACY_UNAUTHENTICATED"
        else:
            verdict["overall_verdict"] = "FAIL"
        return verdict

    # Version 2 strict verification
    auth_errors_start = len(errors)
    if manifest.get("schema") != MANIFEST_SCHEMA_V2:
        errors.append(f"INVALID_MANIFEST_V2_SCHEMA: {manifest.get('schema')!r}")
    if manifest.get("signing_algorithm") != "Ed25519":
        errors.append(f"UNSUPPORTED_MANIFEST_SIGNING_ALGORITHM: {manifest.get('signing_algorithm')!r}")

    sig_path = resolved_bundle / "manifest.sig.json"
    if not sig_path.exists() or sig_path.is_symlink() or not sig_path.is_file():
        errors.append("MISSING_OR_SYMLINK_MANIFEST_SIG")
        sig_obj: dict[str, Any] = {}
    else:
        try:
            sig_obj = json.loads(sig_path.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"INVALID_MANIFEST_SIG_JSON: {exc}")
            sig_obj = {}

    if not isinstance(sig_obj, dict):
        errors.append("MANIFEST_SIG_NOT_OBJECT")
        sig_obj = {}

    for fk in PUBLIC_KEY_FIELD_NAMES:
        if fk in sig_obj:
            errors.append(f"SELF_EMBEDDED_KEY_FORBIDDEN_IN_SIG: {fk}")

    if trust_roots_path is None:
        errors.append("MISSING_EXTERNAL_TRUST_ROOTS")
        trust_roots: dict[str, Any] = {}
    elif not trust_roots_path.exists() or trust_roots_path.is_symlink() or not trust_roots_path.is_file():
        errors.append(f"INVALID_TRUST_ROOTS_PATH: {trust_roots_path}")
        trust_roots = {}
    elif _is_within(trust_roots_path, resolved_bundle) or _is_within(trust_roots_path, resolved_bundle.parent if resolved_bundle.name == "release_artifacts" else resolved_bundle):
        errors.append(f"TRUST_ROOTS_MUST_BE_OUTSIDE_BUNDLE: {trust_roots_path}")
        trust_roots = {}
    else:
        try:
            trust_roots = json.loads(trust_roots_path.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"INVALID_TRUST_ROOTS_JSON: {exc}")
            trust_roots = {}

    if trust_roots:
        if not isinstance(trust_roots, dict) or trust_roots.get("schema") != TRUST_ROOTS_SCHEMA_V1:
            errors.append("INVALID_TRUST_ROOTS_SCHEMA")

    trusted_keys_list = trust_roots.get("trusted_keys") if isinstance(trust_roots, dict) else None
    key_map: dict[str, dict[str, Any]] = {}
    if isinstance(trusted_keys_list, list) and trusted_keys_list:
        for kidx, entry in enumerate(trusted_keys_list):
            if not isinstance(entry, dict):
                errors.append(f"TRUST_ROOT_ENTRY_NOT_OBJECT: idx={kidx}")
                continue
            ekid = entry.get("key_id")
            epub = entry.get("public_key_pem")
            if not isinstance(ekid, str) or not isinstance(epub, str):
                errors.append(f"TRUST_ROOT_ENTRY_MISSING_FIELDS: idx={kidx}")
                continue
            if ekid in key_map:
                errors.append(f"AMBIGUOUS_DUPLICATE_TRUST_ROOT_KEY_ID: {ekid}")
                continue
            try:
                recomputed_kid = _derive_key_id_from_public_pem(epub)
            except Exception as exc:
                errors.append(f"INVALID_TRUST_ROOT_PUBLIC_KEY: {ekid}: {exc}")
                continue
            if recomputed_kid != ekid:
                errors.append(f"TRUST_ROOT_KEY_ID_MISMATCH: declared={ekid}, actual={recomputed_kid}")
                continue
            key_map[ekid] = entry
    elif trust_roots_path is not None and not errors:
        errors.append("EMPTY_OR_INVALID_TRUST_ROOTS_LIST")

    if sig_obj:
        if sig_obj.get("schema") != SIGNATURE_SCHEMA_V2:
            errors.append(f"INVALID_SIG_SCHEMA: {sig_obj.get('schema')!r}")
        if sig_obj.get("algorithm") != "Ed25519":
            errors.append(f"UNSUPPORTED_SIG_ALGORITHM: {sig_obj.get('algorithm')!r}")
        if sig_obj.get("domain_separator") != DOMAIN_SEPARATOR:
            errors.append(f"INVALID_DOMAIN_SEPARATOR: {sig_obj.get('domain_separator')!r}")

    sig_kid = sig_obj.get("key_id") if sig_obj else None
    man_kid = manifest.get("key_id")
    if not isinstance(sig_kid, str) or sig_kid != man_kid:
        errors.append(f"KEY_ID_MISMATCH_MANIFEST_VS_SIG: manifest={man_kid!r}, sig={sig_kid!r}")
        sig_kid = None

    verdict["trust_root_key_id"] = sig_kid
    matched_key = key_map.get(sig_kid) if sig_kid else None
    if sig_kid and matched_key is None:
        errors.append(f"UNTRUSTED_KEY_ID: {sig_kid}")

    if matched_key is not None:
        status = matched_key.get("status")
        if status == "revoked":
            errors.append(f"KEY_REVOKED: {sig_kid} ({matched_key.get('revocation_reason', 'no reason')})")
        elif status not in ("active", "rotated"):
            errors.append(f"INVALID_KEY_STATUS: {status!r}")

        is_non_prod = bool(sig_obj.get("non_production_key")) or bool(matched_key.get("non_production_allowed"))
        if is_non_prod and not allow_non_production_keys:
            errors.append("NON_PRODUCTION_KEY_REJECTED_WITHOUT_FLAG")

        allowed_repos = matched_key.get("allowed_repositories")
        if not isinstance(allowed_repos, list) or not allowed_repos:
            errors.append("TRUST_ROOT_MISSING_ALLOWED_REPOSITORIES")
        elif expected_repo and expected_repo not in allowed_repos:
            errors.append(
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
            signed_ts = sig_obj.get("signed_at_utc")
            if signed_ts != manifest.get("signed_at_utc"):
                errors.append("SIGNED_AT_MISMATCH_MANIFEST_VS_SIG")
            signed_dt = _parse_utc_iso(signed_ts, "signed_at_utc")

            if signed_dt < nb_dt or signed_dt > na_dt:
                errors.append(
                    f"SIGNATURE_OUTSIDE_KEY_VALIDITY_WINDOW: signed_at={signed_ts}, window=[{matched_key.get('not_before_utc')}, {matched_key.get('not_after_utc')}]"
                )
            if signed_dt > ref_dt + datetime.timedelta(seconds=300):
                errors.append(f"SIGNATURE_FUTURE_DATED: signed_at={signed_ts}")
            if status == "active" and (ref_dt < nb_dt or ref_dt > na_dt):
                errors.append(
                    f"ACTIVE_KEY_EXPIRED_OR_NOT_YET_VALID_AT_REF_TIME: ref={ref_dt.isoformat()}, not_after={matched_key.get('not_after_utc')}"
                )
        except ValueError as exc:
            errors.append(f"INVALID_LIFECYCLE_TIMESTAMP: {exc}")

    if sig_obj:
        actual_man_sha = f"sha256:{hashlib.sha256(manifest_bytes).hexdigest()}"
        canonical_manifest = _canonical_json_bytes(manifest)
        actual_canon_sha = f"sha256:{hashlib.sha256(canonical_manifest).hexdigest()}"
        if sig_obj.get("manifest_sha256") != actual_man_sha:
            errors.append(
                f"MANIFEST_SHA256_MISMATCH_IN_SIG: expected {sig_obj.get('manifest_sha256')!r}, got {actual_man_sha!r}"
            )
        if sig_obj.get("manifest_canonical_sha256") != actual_canon_sha:
            errors.append(
                f"MANIFEST_CANONICAL_SHA256_MISMATCH: expected {sig_obj.get('manifest_canonical_sha256')!r}, got {actual_canon_sha!r}"
            )

        sig_b64 = sig_obj.get("signature_b64")
        raw_sig = b""
        if not isinstance(sig_b64, str) or not sig_b64:
            errors.append("MISSING_SIGNATURE_B64")
        else:
            try:
                raw_sig = base64.b64decode(sig_b64, validate=True)
            except Exception as exc:
                errors.append(f"INVALID_SIGNATURE_BASE64: {exc}")

        if matched_key is not None and raw_sig:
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
                if not sig_ok:
                    errors.append("ED25519_SIGNATURE_INVALID")
            except Exception as exc:
                errors.append(f"CRYPTO_VERIFICATION_ERROR: {exc}")

    auth_ok = len(errors) == auth_errors_start
    verdict["cryptographic_authentication"] = "PASS" if auth_ok else "FAIL"
    checks["cryptographic_authentication"] = verdict["cryptographic_authentication"]

    # G03 + F02/F03/F04 Build Provenance Verification
    prov_errors_start = len(errors)
    for req_label, req_val in (
        ("expected_repo", expected_repo),
        ("expected_commit", expected_commit),
        ("expected_workload_contract", expected_workload_contract),
        ("expected_zcc_sha256", expected_zcc_sha256),
    ):
        if not req_val:
            errors.append(f"MISSING_REQUIRED_VERIFIER_CONTEXT: {req_label}")

    prov_rel = manifest.get("provenance_path")
    prov_file = _resolve_safe_bundle_path(prov_rel, resolved_bundle) if isinstance(prov_rel, str) else None
    if prov_file is None or not prov_file.is_file():
        errors.append(f"MISSING_OR_INVALID_PROVENANCE_PATH: {prov_rel!r}")
        prov_obj: dict[str, Any] = {}
    else:
        if prov_rel not in artifact_digests:
            errors.append(f"PROVENANCE_NOT_IN_MANIFEST_ARTIFACTS: {prov_rel!r}")
        actual_prov_sha = f"sha256:{hashlib.sha256(prov_file.read_bytes()).hexdigest()}"
        if manifest.get("provenance_sha256") != actual_prov_sha:
            errors.append(
                f"PROVENANCE_SHA256_MISMATCH: expected {manifest.get('provenance_sha256')!r}, got {actual_prov_sha!r}"
            )
        try:
            prov_obj = json.loads(prov_file.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"INVALID_PROVENANCE_JSON: {exc}")
            prov_obj = {}

    if prov_obj:
        if prov_obj.get("_type") != IN_TOTO_STATEMENT_V1:
            errors.append(f"INVALID_PROVENANCE_TYPE: {prov_obj.get('_type')!r}")
        if prov_obj.get("predicateType") != SLSA_PROVENANCE_V1:
            errors.append(f"INVALID_PROVENANCE_PREDICATE_TYPE: {prov_obj.get('predicateType')!r}")

        # Verify 1-to-1 subject digest binding for all non-provenance artifacts
        expected_subjects = {p: d for p, d in artifact_digests.items() if p != prov_rel}
        subjects = prov_obj.get("subject")
        seen_subjects: dict[str, str] = {}
        if not isinstance(subjects, list) or not subjects:
            errors.append("PROVENANCE_MISSING_SUBJECTS")
        else:
            for sidx, sub in enumerate(subjects):
                if not isinstance(sub, dict):
                    errors.append(f"PROVENANCE_SUBJECT_NOT_OBJECT: idx={sidx}")
                    continue
                sname = sub.get("name")
                sdig = sub.get("digest", {}).get("sha256") if isinstance(sub.get("digest"), dict) else None
                if not isinstance(sname, str) or not isinstance(sdig, str):
                    errors.append(f"PROVENANCE_SUBJECT_INVALID: idx={sidx}")
                    continue
                if sname in seen_subjects:
                    errors.append(f"PROVENANCE_DUPLICATE_SUBJECT: {sname}")
                    continue
                seen_subjects[sname] = sdig.lower()
            for exp_name, exp_hex in expected_subjects.items():
                if exp_name not in seen_subjects:
                    errors.append(f"PROVENANCE_MISSING_SUBJECT_FOR_ARTIFACT: {exp_name}")
                elif seen_subjects[exp_name] != exp_hex:
                    errors.append(
                        f"PROVENANCE_SUBJECT_DIGEST_MISMATCH: {exp_name} expected {exp_hex}, got {seen_subjects[exp_name]}"
                    )
            extra_subs = set(seen_subjects) - set(expected_subjects)
            if extra_subs:
                errors.append(f"PROVENANCE_UNMANIFESTED_SUBJECTS: {sorted(extra_subs)}")

        pred = prov_obj.get("predicate") if isinstance(prov_obj.get("predicate"), dict) else {}
        bdef = pred.get("buildDefinition") if isinstance(pred.get("buildDefinition"), dict) else {}
        ext_p = bdef.get("externalParameters") if isinstance(bdef.get("externalParameters"), dict) else {}
        res_deps = bdef.get("resolvedDependencies") if isinstance(bdef.get("resolvedDependencies"), list) else []

        if expected_repo and ext_p.get("repository") != expected_repo:
            errors.append(
                f"PROVENANCE_REPOSITORY_MISMATCH: expected {expected_repo!r}, got {ext_p.get('repository')!r}"
            )
        if expected_commit and ext_p.get("source_commit") != expected_commit:
            errors.append(
                f"PROVENANCE_COMMIT_MISMATCH: expected {expected_commit!r}, got {ext_p.get('source_commit')!r}"
            )
        if expected_workload_contract and ext_p.get("workload_contract_id") != expected_workload_contract:
            errors.append(
                f"PROVENANCE_WORKLOAD_CONTRACT_MISMATCH: expected {expected_workload_contract!r}, got {ext_p.get('workload_contract_id')!r}"
            )

        if expected_policy_hash:
            try:
                exp_pol_norm = "sha256:" + _normalize_sha256_hex(expected_policy_hash, "expected_policy_hash")
                if ext_p.get("policy_hash") != exp_pol_norm:
                    errors.append(
                        f"PROVENANCE_POLICY_HASH_MISMATCH: expected {exp_pol_norm!r}, got {ext_p.get('policy_hash')!r}"
                    )
            except ValueError as exc:
                errors.append(str(exc))

        # F03: Verify executing ZCC compiler identity separately from reference GCC identity
        zcc_deps = [d for d in res_deps if isinstance(d, dict) and d.get("role") == "executing_compiler"]
        gcc_deps = [d for d in res_deps if isinstance(d, dict) and d.get("role") == "reference_compiler"]
        if len(zcc_deps) != 1 or zcc_deps[0].get("name") != "zcc":
            errors.append("F03_PROVENANCE_MISSING_EXECUTING_ZCC_DEPENDENCY")
        else:
            actual_zcc_hex = zcc_deps[0].get("digest", {}).get("sha256")
            if expected_zcc_sha256:
                try:
                    exp_zcc_hex = _normalize_sha256_hex(expected_zcc_sha256, "expected_zcc_sha256")
                    if actual_zcc_hex != exp_zcc_hex:
                        errors.append(
                            f"F03_ZCC_DIGEST_MISMATCH: expected {exp_zcc_hex!r}, got {actual_zcc_hex!r}"
                        )
                except ValueError as exc:
                    errors.append(str(exc))
            if gcc_deps:
                gcc_hex = gcc_deps[0].get("digest", {}).get("sha256")
                if gcc_hex and gcc_hex == actual_zcc_hex:
                    errors.append("F03_EXECUTING_ZCC_CONFUSED_WITH_REFERENCE_GCC")

        # F04: Complete expected observations & workflows set validation (never count-only)
        prov_obs = ext_p.get("expected_observations")
        if not isinstance(prov_obs, list) or len(set(prov_obs)) != len(prov_obs):
            errors.append("F04_INVALID_OR_DUPLICATE_PROVENANCE_OBSERVATIONS")
        elif expected_observations is not None:
            if set(prov_obs) != set(expected_observations) or len(expected_observations) != len(set(expected_observations)):
                errors.append(
                    f"F04_EXPECTED_OBSERVATIONS_MISMATCH: expected {sorted(expected_observations)}, got {sorted(prov_obs)}"
                )

        prov_wfs = ext_p.get("expected_workflows")
        if not isinstance(prov_wfs, list) or len(set(prov_wfs)) != len(prov_wfs):
            errors.append("F04_INVALID_OR_DUPLICATE_PROVENANCE_WORKFLOWS")
        elif expected_workflows is not None:
            if set(prov_wfs) != set(expected_workflows) or len(expected_workflows) != len(set(expected_workflows)):
                errors.append(
                    f"F04_EXPECTED_WORKFLOWS_MISMATCH: expected {sorted(expected_workflows)}, got {sorted(prov_wfs)}"
                )

    # F02 & artifact-level cross checks if chimera_run_report.json / sandbox_attestation.json are present
    chimera_path = resolved_bundle / "chimera_run_report.json"
    if chimera_path.is_file():
        try:
            creport = json.loads(chimera_path.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"INVALID_CHIMERA_RUN_REPORT_JSON: {exc}")
            creport = {}
        if isinstance(creport, dict) and creport:
            if expected_workload_contract and creport.get("workload_contract_id") != expected_workload_contract:
                errors.append(
                    f"CHIMERA_WORKLOAD_CONTRACT_MISMATCH: expected {expected_workload_contract!r}, got {creport.get('workload_contract_id')!r}"
                )
            if expected_policy_hash:
                exp_pol_norm = "sha256:" + _normalize_sha256_hex(expected_policy_hash, "expected_policy_hash")
                if creport.get("policy_hash") != exp_pol_norm:
                    errors.append(
                        f"CHIMERA_POLICY_HASH_MISMATCH: expected {exp_pol_norm!r}, got {creport.get('policy_hash')!r}"
                    )
            timing_ok, timing_errs = _check_raw_timings_from_report(creport, max_runtime_seconds)
            if not timing_ok:
                errors.extend(timing_errs)

            if expected_observations is not None:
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
                if rep_obs is not None:
                    if (
                        not isinstance(rep_obs, list)
                        or len(set(rep_obs)) != len(rep_obs)
                        or set(rep_obs) != set(expected_observations)
                    ):
                        errors.append(
                            f"F04_CHIMERA_OBSERVATION_SET_MISMATCH: expected {sorted(expected_observations)}, got {rep_obs!r}"
                        )
                else:
                    exp_gens = max(len(expected_observations) - 1, 0)
                    if creport.get("generations_completed") != exp_gens:
                        errors.append(
                            f"F04_CHIMERA_GENERATIONS_COMPLETED_MISMATCH: expected {exp_gens}, got {creport.get('generations_completed')!r}"
                        )

    att_path = resolved_bundle / "sandbox_attestation.json"
    if att_path.is_file():
        try:
            att = json.loads(att_path.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"INVALID_SANDBOX_ATTESTATION_JSON: {exc}")
            att = {}
        if isinstance(att, dict) and att:
            if att.get("status") != "ok":
                errors.append(f"SANDBOX_ATTESTATION_NOT_OK: {att.get('status')!r}")
            if att.get("network_reachable") is not False:
                errors.append("SANDBOX_NETWORK_REACHABLE_MUST_BE_FALSE")
            if att.get("secrets_detected") is not False:
                errors.append("SANDBOX_SECRETS_DETECTED_MUST_BE_FALSE")
            if expected_zcc_sha256:
                att_gcc = att.get("compiler_provenance", {}).get("compiler_sha256")
                if isinstance(att_gcc, str) and att_gcc.startswith("sha256:"):
                    try:
                        if _normalize_sha256_hex(att_gcc, "att_gcc") == _normalize_sha256_hex(
                            expected_zcc_sha256, "expected_zcc_sha256"
                        ):
                            errors.append("F03_ATTESTATION_GCC_CONFUSED_WITH_EXECUTING_ZCC")
                    except ValueError:
                        pass
            if expected_policy_hash:
                exp_pol_norm = "sha256:" + _normalize_sha256_hex(expected_policy_hash, "expected_policy_hash")
                if att.get("policy_hash") != exp_pol_norm:
                    errors.append(
                        f"ATTESTATION_POLICY_HASH_MISMATCH: expected {exp_pol_norm!r}, got {att.get('policy_hash')!r}"
                    )

    prov_ok = len(errors) == prov_errors_start
    verdict["build_provenance"] = "PASS" if prov_ok else "FAIL"
    checks["build_provenance"] = verdict["build_provenance"]

    if content_ok and auth_ok and prov_ok:
        verdict["overall_verdict"] = "AUTHENTICATED_PROVENANCE_PASS"
    else:
        verdict["overall_verdict"] = "FAIL"
    return verdict


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="ZKAEDI SPHRAGIS Standalone Independent Release & Provenance Verifier"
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
    p.add_argument("--crypto-backend", default="auto", choices=("auto", "cryptography", "openssl"))
    p.add_argument("--json-out", default=None)
    return p


def main(argv: list[str] | None = None) -> int:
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

    verdict = verify_bundle(
        bundle_dir=Path(args.bundle_dir),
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
        crypto_backend=args.crypto_backend,
    )

    out_txt = json.dumps(verdict, indent=2, sort_keys=True) + "\n"
    if args.json_out:
        Path(args.json_out).write_text(out_txt, encoding="utf-8")
    print(out_txt, end="")

    if verdict["overall_verdict"] in (
        "AUTHENTICATED_PROVENANCE_PASS",
        "CONTENT_INTEGRITY_ONLY_LEGACY_UNAUTHENTICATED",
    ):
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
