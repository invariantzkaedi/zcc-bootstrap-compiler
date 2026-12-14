#!/usr/bin/env python3
"""
Release artifact manifest generator (legacy v1 checksum mode & SPHRAGIS v2 Ed25519 mode).

Default no-argument invocation preserves AION v1 checksum-only behavior for existing callers.
When invoked with `--sign-key`, delegates to `sphragis_provenance.generate_authenticated_bundle`
to emit SLSA v1.0 provenance (`provenance.intoto.json`), version-2 `manifest.json`, and
detached Ed25519 `manifest.sig.json`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

from sphragis_provenance import generate_authenticated_bundle


def generate_manifest():
    bundle_dir = Path("release_artifacts")
    if not bundle_dir.exists():
        os.makedirs(bundle_dir, exist_ok=True)

    artifacts = []

    # Hash everything in release_artifacts except manifest.json
    for p in bundle_dir.glob("*"):
        if p.name == "manifest.json":
            continue
        if p.is_file():
            with open(p, "rb") as f:
                file_hash = f"sha256:{hashlib.sha256(f.read()).hexdigest()}"
            artifacts.append(
                {
                    "path": f"release_artifacts/{p.name}",
                    "sha256": file_hash,
                }
            )

    # Sort for deterministic bundle hashing
    artifacts.sort(key=lambda x: x["path"])

    manifest = {
        "version": 1,
        "bundle_hash": "pending",
        "excluded_from_bundle_hash": [
            "release_artifacts/manifest.json",
        ],
        "artifacts": artifacts,
    }

    # Generate the bundle hash
    manifest_bytes = json.dumps(manifest["artifacts"], sort_keys=True).encode("utf-8")
    manifest["bundle_hash"] = f"sha256:{hashlib.sha256(manifest_bytes).hexdigest()}"

    with open(bundle_dir / "manifest.json", "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    print(f"[MANIFEST] Generated sealed hash manifest (legacy v1 unauthenticated). Bundle hash: {manifest['bundle_hash']}")


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Generate release_artifacts manifest (v1 checksum or SPHRAGIS v2 Ed25519)")
    p.add_argument("--bundle-dir", default="release_artifacts", help="Path to release_artifacts directory")
    p.add_argument("--sign-key", default=None, help="External Ed25519 PKCS#8 private PEM key outside repo and bundle")
    p.add_argument("--repository", default="invariantzkaedi/zcc-bootstrap-compiler")
    p.add_argument("--commit", default=None, help="40-char lowercase Git commit SHA")
    p.add_argument("--git-ref", default=None, help="Explicit Git ref or DETACHED_HEAD (required with --sign-key)")
    p.add_argument("--workload-profile", default=None, help="Explicit workload profile (required with --sign-key)")
    p.add_argument("--workload-contract", default=None, help="Explicit workload contract ID (required with --sign-key)")
    p.add_argument("--evidence-classification", default=None, help="Explicit evidence classification (required with --sign-key)")
    p.add_argument("--policy-hash", default=None)
    p.add_argument("--max-runtime-seconds", type=float, default=10.0)
    p.add_argument("--zcc-sha256", default=None)
    p.add_argument("--zcc-path", default="/app/zcc")
    p.add_argument("--gcc-sha256", default="")
    p.add_argument("--gcc-version", default="")
    p.add_argument("--gcc-path", default="/usr/bin/gcc")
    p.add_argument("--expected-observations", default="baseline,gen1,gen2,gen3")
    p.add_argument("--expected-workflows", default="sandbox_execution,sandbox_attestation,manifest_signing")
    p.add_argument("--builder-id", default="https://zkaedi.org/builders/sphragis-local-signer/v1")
    p.add_argument("--execution-mode", default="local_cleanroom")
    p.add_argument("--crypto-backend", default="auto", choices=("auto", "cryptography", "openssl"))
    p.add_argument("--non-production", action="store_true", help="Mark signature as issued by non-production key")
    p.add_argument("--production-key", action="store_true", help="Mark signature as issued by production key")
    p.add_argument("--signed-at-utc", default=None)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if not args.sign_key:
        if args.bundle_dir != "release_artifacts":
            raise SystemExit("--bundle-dir override requires --sign-key in v2 mode")
        generate_manifest()
        return 0

    for req_name, req_val in (
        ("--commit", args.commit),
        ("--git-ref", args.git_ref),
        ("--workload-profile", args.workload_profile),
        ("--workload-contract", args.workload_contract),
        ("--evidence-classification", args.evidence_classification),
        ("--policy-hash", args.policy_hash),
        ("--zcc-sha256", args.zcc_sha256),
    ):
        if not req_val or not str(req_val).strip():
            raise SystemExit(f"{req_name} is required when --sign-key is specified")

    non_prod = True
    if args.production_key and not args.non_production:
        non_prod = False

    res = generate_authenticated_bundle(
        bundle_dir=Path(args.bundle_dir),
        private_key_path=Path(args.sign_key),
        repository=args.repository,
        source_commit=args.commit,
        workload_contract_id=args.workload_contract,
        zcc_sha256=args.zcc_sha256,
        policy_hash=args.policy_hash,
        git_ref=args.git_ref,
        workload_profile=args.workload_profile,
        evidence_classification=args.evidence_classification,
        max_runtime_seconds=args.max_runtime_seconds,
        zcc_path=args.zcc_path,
        gcc_sha256=args.gcc_sha256,
        gcc_version=args.gcc_version,
        gcc_path=args.gcc_path,
        expected_observations=[x.strip() for x in args.expected_observations.split(",") if x.strip()],
        expected_workflows=[x.strip() for x in args.expected_workflows.split(",") if x.strip()],
        builder_id=args.builder_id,
        execution_mode=args.execution_mode,
        non_production_key=non_prod,
        crypto_backend=args.crypto_backend,
        signed_at_utc=args.signed_at_utc,
    )
    print(
        f"[SPHRAGIS] Generated authenticated v2 manifest. Bundle hash: {res['bundle_hash']} "
        f"key_id={res['key_id']} backend={res['crypto_backend']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
