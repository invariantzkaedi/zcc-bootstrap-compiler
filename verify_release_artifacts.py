#!/usr/bin/env python3
"""
Local release artifact manifest integrity checker (v1 legacy & v2 integrity pre-check).

Enforces bounded strict JSON parsing (rejects duplicate keys and NaN/Infinity), explicit
integer manifest version, and complete symlink/path traversal checks (`AK-06`, `AK-07`)
while preserving AION v1 checksum-only compatibility (`tests/test_sandbox_integrity.py`).
"""
import hashlib
import json
import sys
from pathlib import Path, PurePosixPath

MAX_MANIFEST_BYTES = 1_048_576
MAX_ARTIFACT_FILE_BYTES = 64 * 1024 * 1024


def _no_dup_pairs(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError(f"duplicate JSON key: {k!r}")
        out[k] = v
    return out


def _reject_const(val):
    raise ValueError(f"non-finite JSON constant: {val!r}")


def _strict_loads(raw_bytes: bytes):
    if len(raw_bytes) > MAX_MANIFEST_BYTES:
        raise ValueError(f"manifest exceeds {MAX_MANIFEST_BYTES} bytes")
    return json.loads(
        raw_bytes.decode("utf-8"),
        object_pairs_hook=_no_dup_pairs,
        parse_constant=_reject_const,
    )


def _resolve_manifest_artifact_path(raw_path: str, bundle_dir: Path) -> Path | None:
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
    cur = bundle_dir
    for part in parts:
        cur = cur / part
        if cur.is_symlink():
            return None
    resolved = cur.resolve()
    try:
        resolved.relative_to(bundle_dir)
    except ValueError:
        return None
    if resolved == bundle_dir:
        return None
    return resolved


def verify_manifest():
    bundle_dir_raw = Path("release_artifacts")
    if not bundle_dir_raw.exists() or bundle_dir_raw.is_symlink() or not bundle_dir_raw.is_dir():
        print("FAIL: Missing or invalid release_artifacts directory.")
        return 1
    bundle_dir = bundle_dir_raw.resolve()

    manifest_path = bundle_dir / "manifest.json"
    if not manifest_path.exists() or manifest_path.is_symlink() or not manifest_path.is_file():
        print("FAIL: Missing release_artifacts/manifest.json.")
        return 1

    try:
        manifest = _strict_loads(manifest_path.read_bytes())
    except Exception as e:
        print(f"FAIL: Could not parse manifest.json: {e}")
        return 1

    if not isinstance(manifest, dict):
        print("FAIL: manifest.json root must be an object.")
        return 1

    if "version" not in manifest:
        print("FAIL: manifest.json missing explicit integer 'version'.")
        return 1
    version = manifest["version"]
    if type(version) is not int or version not in (1, 2):
        print(f"FAIL: Unsupported manifest version: {version!r}")
        return 1

    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, list) or len(artifacts) == 0:
        print("FAIL: manifest.json contains zero artifacts.")
        return 1

    expected_bundle_hash = manifest.get("bundle_hash")
    actual_bundle_hash = "sha256:" + hashlib.sha256(
        json.dumps(artifacts, sort_keys=True).encode("utf-8")
    ).hexdigest()
    if expected_bundle_hash != actual_bundle_hash:
        print(
            f"FAIL: bundle_hash mismatch (expected {expected_bundle_hash}, got {actual_bundle_hash})"
        )
        return 1

    errors = 0
    verified_paths: set[Path] = set()
    for idx, item in enumerate(artifacts):
        if not isinstance(item, dict):
            print(f"FAIL: artifacts[{idx}] must be an object.")
            errors += 1
            continue
        name = item.get("path")
        expected_digest = item.get("sha256")
        if not isinstance(name, str) or not name or not isinstance(expected_digest, str) or not expected_digest:
            print(f"FAIL: artifacts[{idx}] missing path or sha256.")
            errors += 1
            continue
        resolved = _resolve_manifest_artifact_path(name, bundle_dir)
        if resolved is None:
            print(f"FAIL: Unsafe or invalid artifact path {name!r}")
            errors += 1
            continue
        if resolved in verified_paths:
            print(f"FAIL: Duplicate artifact path {name!r}")
            errors += 1
            continue
        if not resolved.exists() or not resolved.is_file():
            print(f"FAIL: Missing artifact {resolved}")
            errors += 1
            continue
        if resolved.stat().st_size > MAX_ARTIFACT_FILE_BYTES:
            print(f"FAIL: Artifact size limit exceeded: {resolved}")
            errors += 1
            continue
        actual_digest = "sha256:" + hashlib.sha256(resolved.read_bytes()).hexdigest()
        if actual_digest != expected_digest:
            print(f"FAIL: Checksum mismatch for {resolved} (expected {expected_digest}, got {actual_digest})")
            errors += 1
            continue
        verified_paths.add(resolved)

    excluded_names = {"manifest.json"}
    if version == 2:
        excluded_names.add("manifest.sig.json")
        if not (bundle_dir / "manifest.sig.json").is_file() or (bundle_dir / "manifest.sig.json").is_symlink():
            print("FAIL: Missing or invalid release_artifacts/manifest.sig.json for version 2 manifest.")
            errors += 1
        if not (bundle_dir / "provenance.intoto.json").is_file() or (bundle_dir / "provenance.intoto.json").is_symlink():
            print("FAIL: Missing or invalid release_artifacts/provenance.intoto.json for version 2 manifest.")
            errors += 1

    for entry in sorted(bundle_dir.rglob("*")):
        if entry.is_symlink():
            print(f"FAIL: Symlink forbidden in artifact bundle: {entry}")
            errors += 1
            continue
        if entry.is_file() and entry.name not in excluded_names:
            if entry.resolve() not in verified_paths:
                print(f"FAIL: Unlisted artifact not covered by manifest: {entry}")
                errors += 1

    if errors > 0:
        print(f"VERIFICATION FAILED: {errors} artifact errors found.")
        return 1

    if version == 1:
        print("[LEGACY_V1] ALL RELEASE ARTIFACT CHECKSUMS VERIFIED (UNAUTHENTICATED_CHECKSUM_ONLY)!")
    else:
        print(
            "[SPHRAGIS_V2_INTEGRITY_ONLY] ALL RELEASE ARTIFACT CHECKSUMS VERIFIED. "
            "Run tools/sphragis_independent_verify.py with external --trust-roots for Ed25519 & provenance authentication."
        )
    return 0


if __name__ == "__main__":
    sys.exit(verify_manifest())
