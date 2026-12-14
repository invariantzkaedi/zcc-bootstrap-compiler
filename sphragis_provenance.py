#!/usr/bin/env python3
"""
ZKAEDI SPHRAGIS OMEGA II (AKRIBEIA) — Authenticated Manifest & SLSA v1.0 Provenance Producer.

Zero custom cryptographic primitives: uses PyCA cryptography Ed25519 or OpenSSL CLI
(`pkeyutl -sign/-verify -rawin`). Private keys MUST reside outside repositories,
container images, and artifact bundles, with strict custody protections (`AK-07`).
"""
from __future__ import annotations

import base64
import datetime
import hashlib
import json
import math
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path, PurePosixPath
from typing import Any

DOMAIN_SEPARATOR = "ZKAEDI-SPHRAGIS-MANIFEST-V2"
MANIFEST_SCHEMA_V2 = "zkaedi.sphragis.manifest.v2"
SIGNATURE_SCHEMA_V2 = "zkaedi.sphragis.signature.v2"
TRUST_ROOTS_SCHEMA_V1 = "zkaedi.sphragis.trust-roots.v1"
IN_TOTO_STATEMENT_V1 = "https://in-toto.io/Statement/v1"
SLSA_PROVENANCE_V1 = "https://slsa.dev/provenance/v1"
ZCC_BUILD_TYPE_V1 = "https://zkaedi.org/zcc/sandbox-pilot/v1"

MAX_CONTROL_JSON_BYTES = 1_048_576
MAX_ARTIFACT_FILE_BYTES = 64 * 1024 * 1024
MAX_BUNDLE_FILES = 256

ED25519_SPKI_DER_PREFIX = bytes.fromhex("302a300506032b6570032100")
PRIVATE_KEY_HEADER_RE = re.compile(rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")
SHA256_PREFIXED_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
COMMIT_HEX_RE = re.compile(r"^[0-9a-f]{40}$")
ISO_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z$")


def canonical_json_bytes(obj: Any) -> bytes:
    return json.dumps(
        obj,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def _no_dup_pairs_hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in pairs:
        if k in out:
            raise ValueError(f"Duplicate JSON object key rejected: {k!r}")
        out[k] = v
    return out


def _reject_json_constant(val: str) -> Any:
    raise ValueError(f"Non-standard JSON numeric constant rejected: {val!r}")


def strict_json_loads(raw_bytes: bytes, label: str = "json", max_bytes: int = MAX_CONTROL_JSON_BYTES) -> Any:
    if len(raw_bytes) > max_bytes:
        raise ValueError(f"{label} exceeds maximum allowed size ({len(raw_bytes)} > {max_bytes} bytes)")
    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{label} is not valid UTF-8: {exc}") from exc
    return json.loads(
        text,
        object_pairs_hook=_no_dup_pairs_hook,
        parse_constant=_reject_json_constant,
    )


def utc_now_iso() -> str:
    return (
        datetime.datetime.now(datetime.timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def normalize_sha256_prefixed(digest: str, label: str = "digest") -> str:
    if not isinstance(digest, str):
        raise ValueError(f"{label} must be a string")
    raw = digest.strip().lower()
    if raw.startswith("sha256:"):
        raw = raw[7:]
    if len(raw) != 64 or any(c not in "0123456789abcdef" for c in raw):
        raise ValueError(f"Invalid SHA-256 {label}: {digest!r}")
    return f"sha256:{raw}"


def _has_symlink_component(path: Path) -> bool:
    cur = path.absolute()
    parts_to_check = [cur, *cur.parents]
    for node in parts_to_check:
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


def resolve_crypto_backend(requested: str = "auto") -> tuple[str, str]:
    req = (requested or "auto").strip().lower()
    if req not in ("auto", "cryptography", "openssl"):
        raise ValueError(f"Unsupported crypto backend: {requested!r}")

    if req in ("auto", "cryptography"):
        try:
            import cryptography
            from cryptography.hazmat.primitives.asymmetric import ed25519  # noqa: F401

            return ("cryptography", f"cryptography/{cryptography.__version__}")
        except ImportError:
            if req == "cryptography":
                raise RuntimeError("Requested cryptography backend is not installed")

    ossl = _find_openssl_bin()
    if ossl:
        p = subprocess.run([ossl, "version"], capture_output=True, text=True, timeout=10)
        if p.returncode == 0 and p.stdout.strip():
            return ("openssl", p.stdout.strip())
    raise RuntimeError("No supported Ed25519 cryptographic backend (cryptography or openssl) found")


def _extract_pem_der(pem_bytes: bytes, expected_label: str) -> bytes:
    try:
        text = pem_bytes.decode("ascii")
    except UnicodeDecodeError as exc:
        raise ValueError(f"PEM ({expected_label}) must be ASCII") from exc
    begin = f"-----BEGIN {expected_label}-----"
    end = f"-----END {expected_label}-----"
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if begin not in lines or end not in lines:
        raise ValueError(f"Missing PEM markers for {expected_label}")
    i0 = lines.index(begin)
    i1 = lines.index(end)
    if i1 <= i0 + 1:
        raise ValueError(f"Empty PEM payload for {expected_label}")
    b64 = "".join(lines[i0 + 1 : i1])
    return base64.b64decode(b64, validate=True)


def derive_key_id_from_public_pem(pub_pem_bytes: bytes) -> str:
    spki_der = _extract_pem_der(pub_pem_bytes, "PUBLIC KEY")
    if len(spki_der) != 44 or not spki_der.startswith(ED25519_SPKI_DER_PREFIX):
        raise ValueError("Public key is not a valid Ed25519 SPKI DER key")
    return f"ed25519:sha256:{hashlib.sha256(spki_der).hexdigest()}"


def _write_secure_temp_private_key(directory: Path, priv_pem_bytes: bytes) -> Path:
    priv_p = directory / "ephem_key.pem"
    fd = os.open(str(priv_p), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(fd, priv_pem_bytes)
    finally:
        os.close(fd)
    if os.name == "posix":
        os.chmod(priv_p, 0o600)
    return priv_p


def _wipe_and_unlink(path: Path) -> None:
    try:
        if path.exists() and path.is_file() and not path.is_symlink():
            sz = path.stat().st_size
            with open(path, "r+b") as f:
                f.write(b"\x00" * sz)
                f.flush()
            path.unlink()
    except OSError:
        pass


def derive_public_pem_from_private_pem(
    priv_pem_bytes: bytes,
    backend: str = "auto",
) -> tuple[bytes, str, str]:
    chosen, ver = resolve_crypto_backend(backend)
    if chosen == "cryptography":
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        priv = serialization.load_pem_private_key(priv_pem_bytes, password=None)
        if not isinstance(priv, Ed25519PrivateKey):
            raise ValueError("Private key is not an Ed25519 private key")
        pub_pem = priv.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        return pub_pem, chosen, ver

    ossl = _find_openssl_bin()
    if not ossl:
        raise RuntimeError("OpenSSL binary unavailable")
    with tempfile.TemporaryDirectory() as td:
        priv_p = _write_secure_temp_private_key(Path(td), priv_pem_bytes)
        try:
            p = subprocess.run(
                [ossl, "pkey", "-in", str(priv_p), "-pubout"],
                capture_output=True,
                timeout=15,
            )
        finally:
            _wipe_and_unlink(priv_p)
        if p.returncode != 0:
            raise ValueError(
                f"OpenSSL failed reading private key: {p.stderr.decode('utf-8', errors='replace')}"
            )
        pub_pem = p.stdout
        derive_key_id_from_public_pem(pub_pem)
        return pub_pem, chosen, ver


def sign_ed25519_raw(
    message: bytes,
    priv_pem_bytes: bytes,
    backend: str = "auto",
) -> tuple[bytes, str, str]:
    chosen, ver = resolve_crypto_backend(backend)
    if chosen == "cryptography":
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        priv = serialization.load_pem_private_key(priv_pem_bytes, password=None)
        if not isinstance(priv, Ed25519PrivateKey):
            raise ValueError("Signing key must be Ed25519")
        return priv.sign(message), chosen, ver

    ossl = _find_openssl_bin()
    if not ossl:
        raise RuntimeError("OpenSSL binary unavailable")
    with tempfile.TemporaryDirectory() as td:
        priv_p = _write_secure_temp_private_key(Path(td), priv_pem_bytes)
        msg_p = Path(td) / "msg.bin"
        sig_p = Path(td) / "sig.bin"
        msg_p.write_bytes(message)
        try:
            p = subprocess.run(
                [
                    ossl,
                    "pkeyutl",
                    "-sign",
                    "-rawin",
                    "-inkey",
                    str(priv_p),
                    "-in",
                    str(msg_p),
                    "-out",
                    str(sig_p),
                ],
                capture_output=True,
                timeout=15,
            )
        finally:
            _wipe_and_unlink(priv_p)
        if p.returncode != 0:
            raise RuntimeError(
                f"OpenSSL pkeyutl -sign failed: {p.stderr.decode('utf-8', errors='replace')}"
            )
        sig = sig_p.read_bytes()
        if len(sig) != 64:
            raise RuntimeError(f"Expected 64-byte Ed25519 signature, got {len(sig)} bytes")
        return sig, chosen, ver


def verify_ed25519_raw(
    message: bytes,
    signature: bytes,
    pub_pem_bytes: bytes,
    backend: str = "auto",
) -> tuple[bool, str, str]:
    if len(signature) != 64:
        chosen, ver = resolve_crypto_backend(backend)
        return False, chosen, ver
    chosen, ver = resolve_crypto_backend(backend)
    if chosen == "cryptography":
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

        pub = serialization.load_pem_public_key(pub_pem_bytes)
        if not isinstance(pub, Ed25519PublicKey):
            raise ValueError("Trust root key must be Ed25519")
        try:
            pub.verify(signature, message)
            return True, chosen, ver
        except InvalidSignature:
            return False, chosen, ver

    ossl = _find_openssl_bin()
    if not ossl:
        raise RuntimeError("OpenSSL binary unavailable")
    with tempfile.TemporaryDirectory() as td:
        pub_p = Path(td) / "pub.pem"
        msg_p = Path(td) / "msg.bin"
        sig_p = Path(td) / "sig.bin"
        pub_p.write_bytes(pub_pem_bytes)
        msg_p.write_bytes(message)
        sig_p.write_bytes(signature)
        p = subprocess.run(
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
        return (p.returncode == 0), chosen, ver


def _is_within(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def assert_private_key_outside_forbidden_dirs(key_path: Path, bundle_dir: Path) -> None:
    if _has_symlink_component(key_path) or not key_path.exists() or not key_path.is_file():
        raise FileNotFoundError(f"Signing key missing or contains symlink path component: {key_path}")
    if os.name == "posix":
        mode = stat.S_IMODE(key_path.stat().st_mode)
        if mode & 0o077:
            raise PermissionError(
                f"Private key permissions too permissive ({oct(mode)}); require go-rwx (0600): {key_path}"
            )
    resolved_key = key_path.resolve()
    resolved_bundle = bundle_dir.resolve()
    if _is_within(resolved_key, resolved_bundle) or _is_within(resolved_key, resolved_bundle.parent):
        raise ValueError(f"Refusing signing key inside bundle workspace: {resolved_key}")
    cur = resolved_key.parent
    for ancestor in (cur, *cur.parents):
        if (ancestor / ".git").exists():
            raise ValueError(f"Refusing signing key inside Git repository: {resolved_key}")
    repo_root = Path(__file__).resolve().parent
    if _is_within(resolved_key, repo_root):
        raise ValueError(f"Refusing signing key inside repository root: {resolved_key}")


def scan_bundle_for_secret_keys(bundle_dir: Path) -> None:
    count = 0
    for entry in sorted(bundle_dir.rglob("*")):
        if entry.is_symlink():
            raise ValueError(f"Symlink forbidden inside bundle: {entry}")
        if entry.is_file():
            count += 1
            if count > MAX_BUNDLE_FILES:
                raise ValueError(f"Bundle file count exceeds MAX_BUNDLE_FILES={MAX_BUNDLE_FILES}")
            if entry.stat().st_size > MAX_ARTIFACT_FILE_BYTES:
                raise ValueError(f"Artifact exceeds MAX_ARTIFACT_FILE_BYTES: {entry}")
            raw = entry.read_bytes()
            if PRIVATE_KEY_HEADER_RE.search(raw):
                raise ValueError(f"Private key PEM material forbidden inside bundle: {entry}")


def _validate_safe_bundle_file(entry: Path, bundle_dir: Path) -> str:
    if entry.is_symlink():
        raise ValueError(f"Symlink forbidden inside bundle: {entry}")
    rel = entry.resolve().relative_to(bundle_dir.resolve())
    posix = PurePosixPath(*rel.parts).as_posix()
    if ".." in rel.parts or "\\" in posix:
        raise ValueError(f"Unsafe bundle path: {posix!r}")
    return f"release_artifacts/{posix}"


def build_slsa_provenance(
    subjects: list[dict[str, Any]],
    repository: str,
    source_commit: str,
    git_ref: str,
    workload_profile: str,
    workload_contract_id: str,
    evidence_classification: str,
    policy_hash: str,
    max_runtime_seconds: float,
    zcc_sha256: str,
    zcc_path: str,
    gcc_sha256: str,
    gcc_version: str,
    gcc_path: str,
    expected_observations: list[str],
    expected_workflows: list[str],
    builder_id: str,
    execution_mode: str,
    crypto_backend: str,
    crypto_version: str,
    started_on: str,
    finished_on: str,
    observed_evidence_files: list[str] | None = None,
    invocation_id: str | None = None,
    authentication_layer: str = "Ed25519-detached-manifest-v2",
) -> dict[str, Any]:
    if not isinstance(repository, str) or not repository or "/" not in repository:
        raise ValueError(f"Invalid repository identity: {repository!r}")
    if not isinstance(source_commit, str) or not COMMIT_HEX_RE.match(source_commit):
        raise ValueError(f"source_commit must be 40-char lowercase hex git SHA: {source_commit!r}")
    if not isinstance(git_ref, str) or not git_ref.strip():
        raise ValueError("git_ref is required (pass explicit ref or 'DETACHED_HEAD')")
    if not isinstance(workload_profile, str) or not workload_profile.strip():
        raise ValueError("workload_profile is required")
    if not isinstance(workload_contract_id, str) or not workload_contract_id.strip():
        raise ValueError("workload_contract_id is required")
    if not isinstance(evidence_classification, str) or not evidence_classification.strip():
        raise ValueError("evidence_classification is required")
    git_ref_state = "DETACHED_HEAD" if git_ref == "DETACHED_HEAD" else "BRANCH_OR_TAG"
    if (
        isinstance(max_runtime_seconds, bool)
        or not isinstance(max_runtime_seconds, (int, float))
        or not math.isfinite(max_runtime_seconds)
        or max_runtime_seconds <= 0
    ):
        raise ValueError(f"max_runtime_seconds must be positive finite number: {max_runtime_seconds!r}")

    norm_zcc = normalize_sha256_prefixed(zcc_sha256, "zcc_sha256")
    norm_policy = normalize_sha256_prefixed(policy_hash, "policy_hash")
    norm_gcc = normalize_sha256_prefixed(gcc_sha256, "gcc_sha256") if gcc_sha256 else ""
    if norm_gcc and norm_gcc == norm_zcc:
        raise ValueError(
            "Executing ZCC digest matches reference GCC digest (F03 separation invariant violated)"
        )

    if len(set(expected_observations)) != len(expected_observations):
        raise ValueError("Duplicate entries in expected_observations")
    if len(set(expected_workflows)) != len(expected_workflows):
        raise ValueError("Duplicate entries in expected_workflows")

    inv_id = invocation_id or f"sphragis-{uuid.uuid4()}"

    resolved_deps = [
        {
            "role": "executing_compiler",
            "name": "zcc",
            "uri": f"file://{zcc_path}",
            "digest": {"sha256": norm_zcc[7:]},
            "annotations": {"binary_identity": "executing_container_or_host_zcc"},
        },
        {
            "role": "runtime_policy",
            "name": "fortify_policy.json",
            "uri": "repo://fortify_policy.json",
            "digest": {"sha256": norm_policy[7:]},
            "annotations": {"max_runtime_seconds": float(max_runtime_seconds)},
        },
    ]
    if norm_gcc:
        resolved_deps.append(
            {
                "role": "reference_compiler",
                "name": "gcc",
                "uri": f"file://{gcc_path or 'gcc'}",
                "digest": {"sha256": norm_gcc[7:]},
                "annotations": {"version": gcc_version or "unknown"},
            }
        )

    return {
        "_type": IN_TOTO_STATEMENT_V1,
        "subject": sorted(subjects, key=lambda x: x["name"]),
        "predicateType": SLSA_PROVENANCE_V1,
        "predicate": {
            "buildDefinition": {
                "buildType": ZCC_BUILD_TYPE_V1,
                "externalParameters": {
                    "repository": repository,
                    "source_commit": source_commit,
                    "git_ref": git_ref,
                    "git_ref_state": git_ref_state,
                    "workload_profile": workload_profile,
                    "workload_contract_id": workload_contract_id,
                    "evidence_classification": evidence_classification,
                    "policy_hash": norm_policy,
                    "max_runtime_seconds": float(max_runtime_seconds),
                    "expected_observations": list(expected_observations),
                    "expected_workflows": list(expected_workflows),
                },
                "internalParameters": {
                    "authentication_layer": authentication_layer,
                    "domain_separator": DOMAIN_SEPARATOR,
                    "observed_evidence_files": sorted(observed_evidence_files or []),
                },
                "resolvedDependencies": resolved_deps,
            },
            "runDetails": {
                "builder": {
                    "id": builder_id,
                    "environment": {
                        "os": os.name,
                        "platform": platform.platform(),
                        "python_version": sys.version.split()[0],
                        "crypto_backend": crypto_backend,
                        "crypto_version": crypto_version,
                        "execution_mode": execution_mode,
                    },
                },
                "metadata": {
                    "invocationId": inv_id,
                    "startedOn": started_on,
                    "finishedOn": finished_on,
                },
            },
        },
    }


def _emit_provenance_and_manifest(
    *,
    bundle_dir: Path,
    repository: str,
    source_commit: str,
    workload_contract_id: str,
    zcc_sha256: str,
    policy_hash: str,
    git_ref: str,
    workload_profile: str,
    evidence_classification: str,
    max_runtime_seconds: float,
    zcc_path: str,
    gcc_sha256: str,
    gcc_version: str,
    gcc_path: str,
    expected_observations: list[str] | None,
    expected_workflows: list[str] | None,
    builder_id: str,
    execution_mode: str,
    crypto_backend: str,
    crypto_version: str,
    ts: str,
    signing_algorithm: str,
    key_id: str,
    key_class: str,
    non_production_key: bool,
    excluded_from_bundle_hash: list[str],
    authentication_layer: str,
) -> tuple[dict[str, Any], bytes, str, str, list[dict[str, str]]]:
    payload_files = []
    for entry in sorted(bundle_dir.rglob("*")):
        if entry.is_symlink():
            raise ValueError(f"Symlink forbidden inside bundle: {entry}")
        if entry.is_file() and entry.name not in (
            "manifest.json",
            "manifest.sig.json",
            "provenance.intoto.json",
        ):
            payload_files.append(entry)

    if not payload_files:
        raise ValueError("Cannot sign empty release_artifacts directory")

    subjects = []
    observed_files = []
    for entry in payload_files:
        rel_path = _validate_safe_bundle_file(entry, bundle_dir)
        hex_digest = hashlib.sha256(entry.read_bytes()).hexdigest()
        subjects.append({"name": rel_path, "digest": {"sha256": hex_digest}})
        observed_files.append(rel_path)

    provenance_obj = build_slsa_provenance(
        subjects=subjects,
        repository=repository,
        source_commit=source_commit,
        git_ref=git_ref,
        workload_profile=workload_profile,
        workload_contract_id=workload_contract_id,
        evidence_classification=evidence_classification,
        policy_hash=policy_hash,
        max_runtime_seconds=max_runtime_seconds,
        zcc_sha256=zcc_sha256,
        zcc_path=zcc_path,
        gcc_sha256=gcc_sha256,
        gcc_version=gcc_version,
        gcc_path=gcc_path,
        expected_observations=expected_observations or ["baseline", "gen1", "gen2", "gen3"],
        expected_workflows=expected_workflows or ["sandbox_execution", "sandbox_attestation", "manifest_signing"],
        builder_id=builder_id,
        execution_mode=execution_mode,
        crypto_backend=crypto_backend,
        crypto_version=crypto_version,
        started_on=ts,
        finished_on=ts,
        observed_evidence_files=observed_files,
        authentication_layer=authentication_layer,
    )
    prov_bytes = json.dumps(provenance_obj, indent=2, sort_keys=True).encode("utf-8") + b"\n"
    prov_path = bundle_dir / "provenance.intoto.json"
    prov_path.write_bytes(prov_bytes)
    prov_sha256 = f"sha256:{hashlib.sha256(prov_bytes).hexdigest()}"

    artifacts = []
    for entry in sorted(bundle_dir.rglob("*")):
        if entry.is_symlink():
            raise ValueError(f"Symlink forbidden inside bundle: {entry}")
        if entry.is_file() and entry.name not in ("manifest.json", "manifest.sig.json"):
            rel_path = _validate_safe_bundle_file(entry, bundle_dir)
            artifacts.append(
                {
                    "path": rel_path,
                    "sha256": f"sha256:{hashlib.sha256(entry.read_bytes()).hexdigest()}",
                }
            )
    artifacts.sort(key=lambda x: x["path"])

    bundle_hash = "sha256:" + hashlib.sha256(
        json.dumps(artifacts, sort_keys=True).encode("utf-8")
    ).hexdigest()

    manifest = {
        "version": 2,
        "schema": MANIFEST_SCHEMA_V2,
        "bundle_hash": bundle_hash,
        "signing_algorithm": signing_algorithm,
        "key_id": key_id,
        "key_class": key_class,
        "non_production_key": non_production_key,
        "signed_at_utc": ts,
        "provenance_path": "release_artifacts/provenance.intoto.json",
        "provenance_sha256": prov_sha256,
        "excluded_from_bundle_hash": excluded_from_bundle_hash,
        "artifacts": artifacts,
    }
    manifest_bytes = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    (bundle_dir / "manifest.json").write_bytes(manifest_bytes)
    return manifest, manifest_bytes, bundle_hash, prov_sha256, artifacts


def generate_authenticated_bundle(
    bundle_dir: Path,
    private_key_path: Path,
    repository: str,
    source_commit: str,
    workload_contract_id: str,
    zcc_sha256: str,
    policy_hash: str,
    git_ref: str | None = None,
    workload_profile: str | None = None,
    evidence_classification: str | None = None,
    max_runtime_seconds: float = 10.0,
    zcc_path: str = "/app/zcc",
    gcc_sha256: str = "",
    gcc_version: str = "",
    gcc_path: str = "/usr/bin/gcc",
    expected_observations: list[str] | None = None,
    expected_workflows: list[str] | None = None,
    builder_id: str = "https://zkaedi.org/builders/sphragis-local-signer/v1",
    execution_mode: str = "local_cleanroom",
    non_production_key: bool = True,
    crypto_backend: str = "auto",
    signed_at_utc: str | None = None,
) -> dict[str, Any]:
    if type(non_production_key) is not bool:
        raise ValueError(f"non_production_key must be strict bool: {non_production_key!r}")
    if not isinstance(git_ref, str) or not git_ref.strip():
        raise ValueError("git_ref is required (pass explicit ref or 'DETACHED_HEAD')")
    if not isinstance(workload_profile, str) or not workload_profile.strip():
        raise ValueError("workload_profile is required")
    if not isinstance(evidence_classification, str) or not evidence_classification.strip():
        raise ValueError("evidence_classification is required")
    if _has_symlink_component(bundle_dir) or not bundle_dir.exists() or not bundle_dir.is_dir():
        raise FileNotFoundError(f"Invalid bundle_dir (missing or symlink): {bundle_dir}")
    bundle_dir = bundle_dir.resolve()

    assert_private_key_outside_forbidden_dirs(private_key_path, bundle_dir)
    scan_bundle_for_secret_keys(bundle_dir)

    priv_pem = private_key_path.read_bytes()
    pub_pem, chosen_backend, backend_ver = derive_public_pem_from_private_pem(
        priv_pem, backend=crypto_backend
    )
    key_id = derive_key_id_from_public_pem(pub_pem)
    ts = signed_at_utc or utc_now_iso()
    if not ISO_UTC_RE.match(ts):
        raise ValueError(f"signed_at_utc must be UTC ISO-8601 ending with Z: {ts!r}")

    key_class = "non_production" if non_production_key else "production"
    manifest, manifest_bytes, bundle_hash, prov_sha256, artifacts = _emit_provenance_and_manifest(
        bundle_dir=bundle_dir,
        repository=repository,
        source_commit=source_commit,
        workload_contract_id=workload_contract_id,
        zcc_sha256=zcc_sha256,
        policy_hash=policy_hash,
        git_ref=git_ref,
        workload_profile=workload_profile,
        evidence_classification=evidence_classification,
        max_runtime_seconds=max_runtime_seconds,
        zcc_path=zcc_path,
        gcc_sha256=gcc_sha256,
        gcc_version=gcc_version,
        gcc_path=gcc_path,
        expected_observations=expected_observations,
        expected_workflows=expected_workflows,
        builder_id=builder_id,
        execution_mode=execution_mode,
        crypto_backend=chosen_backend,
        crypto_version=backend_ver,
        ts=ts,
        signing_algorithm="Ed25519",
        key_id=key_id,
        key_class=key_class,
        non_production_key=non_production_key,
        excluded_from_bundle_hash=[
            "release_artifacts/manifest.json",
            "release_artifacts/manifest.sig.json",
        ],
        authentication_layer="Ed25519-detached-manifest-v2",
    )

    canonical_manifest = canonical_json_bytes(manifest)
    signing_message = DOMAIN_SEPARATOR.encode("utf-8") + b"\n" + canonical_manifest
    sig_bytes, chosen_backend, backend_ver = sign_ed25519_raw(
        signing_message, priv_pem, backend=crypto_backend
    )

    sig_envelope = {
        "schema": SIGNATURE_SCHEMA_V2,
        "algorithm": "Ed25519",
        "domain_separator": DOMAIN_SEPARATOR,
        "key_id": key_id,
        "key_class": key_class,
        "non_production_key": non_production_key,
        "signed_at_utc": ts,
        "manifest_sha256": f"sha256:{hashlib.sha256(manifest_bytes).hexdigest()}",
        "manifest_canonical_sha256": f"sha256:{hashlib.sha256(canonical_manifest).hexdigest()}",
        "signature_b64": base64.b64encode(sig_bytes).decode("ascii"),
        "informational": {
            "manifest_path": "release_artifacts/manifest.json",
            "crypto_backend": chosen_backend,
            "crypto_version": backend_ver,
        },
    }
    sig_bytes_out = (json.dumps(sig_envelope, indent=2, sort_keys=True) + "\n").encode("utf-8")
    (bundle_dir / "manifest.sig.json").write_bytes(sig_bytes_out)

    return {
        "bundle_hash": bundle_hash,
        "key_id": key_id,
        "key_class": key_class,
        "provenance_sha256": prov_sha256,
        "manifest_sha256": sig_envelope["manifest_sha256"],
        "crypto_backend": chosen_backend,
        "crypto_version": backend_ver,
        "artifact_count": len(artifacts),
    }


def generate_hosted_oidc_only_bundle(
    bundle_dir: Path,
    repository: str,
    source_commit: str,
    workload_contract_id: str,
    zcc_sha256: str,
    policy_hash: str,
    git_ref: str = "refs/heads/main",
    workload_profile: str = "ci_smoke",
    evidence_classification: str = "ci_smoke_hosted_oidc_qualification",
    max_runtime_seconds: float = 10.0,
    zcc_path: str = "/app/zcc",
    gcc_sha256: str = "",
    gcc_version: str = "",
    gcc_path: str = "/usr/bin/gcc",
    expected_observations: list[str] | None = None,
    expected_workflows: list[str] | None = None,
    builder_id: str = "https://github.com/actions/runner/github-hosted",
    execution_mode: str = "github_hosted_runner",
    signed_at_utc: str | None = None,
) -> dict[str, Any]:
    """Build v2 provenance + manifest for HOSTED_OIDC_ONLY mode (no permanent Ed25519 key)."""
    if _has_symlink_component(bundle_dir) or not bundle_dir.exists() or not bundle_dir.is_dir():
        raise FileNotFoundError(f"Invalid bundle_dir (missing or symlink): {bundle_dir}")
    bundle_dir = bundle_dir.resolve()
    scan_bundle_for_secret_keys(bundle_dir)

    ts = signed_at_utc or utc_now_iso()
    if not ISO_UTC_RE.match(ts):
        raise ValueError(f"signed_at_utc must be UTC ISO-8601 ending with Z: {ts!r}")

    sig_path = bundle_dir / "manifest.sig.json"
    if sig_path.exists():
        sig_path.unlink()

    _, manifest_bytes, bundle_hash, prov_sha256, artifacts = _emit_provenance_and_manifest(
        bundle_dir=bundle_dir,
        repository=repository,
        source_commit=source_commit,
        workload_contract_id=workload_contract_id,
        zcc_sha256=zcc_sha256,
        policy_hash=policy_hash,
        git_ref=git_ref,
        workload_profile=workload_profile,
        evidence_classification=evidence_classification,
        max_runtime_seconds=max_runtime_seconds,
        zcc_path=zcc_path,
        gcc_sha256=gcc_sha256,
        gcc_version=gcc_version,
        gcc_path=gcc_path,
        expected_observations=expected_observations,
        expected_workflows=expected_workflows,
        builder_id=builder_id,
        execution_mode=execution_mode,
        crypto_backend="hosted_oidc",
        crypto_version="sigstore-oidc-v1",
        ts=ts,
        signing_algorithm="HOSTED_OIDC_ONLY",
        key_id="oidc:sigstore",
        key_class="hosted_oidc",
        non_production_key=False,
        excluded_from_bundle_hash=["release_artifacts/manifest.json"],
        authentication_layer="GitHub-OIDC-SLSA-v1-only",
    )

    return {
        "bundle_hash": bundle_hash,
        "key_id": "oidc:sigstore",
        "key_class": "hosted_oidc",
        "provenance_sha256": prov_sha256,
        "manifest_sha256": f"sha256:{hashlib.sha256(manifest_bytes).hexdigest()}",
        "crypto_backend": "hosted_oidc",
        "crypto_version": "sigstore-oidc-v1",
        "artifact_count": len(artifacts),
    }
