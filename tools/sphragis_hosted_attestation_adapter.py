#!/usr/bin/env python3
"""
ZKAEDI SPHRAGIS OMEGA IV (EPIPHANEIA) — Hosted GitHub/Sigstore Attestation Adapter.

Wraps `gh attestation verify --format json` across EVERY manifested artifact in a release
bundle (`M-05`), validating Sigstore/OIDC signer identity, repository, source commit SHA,
and SLSA provenance predicate type (`M-02`, `MT-02`), and emitting a structured
`hosted_attestation_receipt.json` strictly outside the bundle for independent verification.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

HOSTED_RECEIPT_SCHEMA_V1 = "zkaedi.sphragis.hosted_attestation_receipt.v1"
DEFAULT_OIDC_ISSUER = "https://token.actions.githubusercontent.com"
SLSA_PREDICATE_V1 = "https://slsa.dev/provenance/v1"


def _utc_now_iso() -> str:
    return (
        datetime.datetime.now(datetime.timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _normalize_sha256_hex(raw: str) -> str:
    s = raw.strip().lower()
    if s.startswith("sha256:"):
        s = s[7:]
    if len(s) != 64 or any(c not in "0123456789abcdef" for c in s):
        raise ValueError(f"Invalid sha256 hex: {raw!r}")
    return s


def parse_gh_attestation_verify_json(
    raw_json_bytes: bytes | str,
    expected_repo: str,
    expected_commit: str,
    expected_signer_workflow: str,
    subject_path: str,
    subject_sha256_hex: str,
    expected_oidc_issuer: str = DEFAULT_OIDC_ISSUER,
    expected_predicate_type: str = SLSA_PREDICATE_V1,
) -> dict[str, Any]:
    text = raw_json_bytes.decode("utf-8") if isinstance(raw_json_bytes, (bytes, bytearray)) else raw_json_bytes
    records = json.loads(text)
    if not isinstance(records, list) or not records:
        raise ValueError("gh attestation verify JSON output must be a non-empty list")

    norm_sub_hex = _normalize_sha256_hex(subject_sha256_hex)
    exp_cert_prefix = f"https://github.com/{expected_signer_workflow}"

    for rec in records:
        if not isinstance(rec, dict):
            continue
        ver_res = rec.get("verificationResult") if isinstance(rec.get("verificationResult"), dict) else {}
        sig = ver_res.get("signature") if isinstance(ver_res.get("signature"), dict) else {}
        cert = sig.get("certificate") if isinstance(sig.get("certificate"), dict) else {}
        stmt = ver_res.get("statement") if isinstance(ver_res.get("statement"), dict) else {}

        issuer = cert.get("issuer")
        san = cert.get("subjectAlternativeName") or ""
        src_repo_uri = cert.get("sourceRepositoryURI") or ""
        src_digest = (cert.get("sourceRepositoryDigest") or "").lower()
        workflow_ref = cert.get("buildSignerURI") or san
        pred_type = stmt.get("predicateType")

        subjects = stmt.get("subject") if isinstance(stmt.get("subject"), list) else []
        digest_matched = any(
            isinstance(s, dict)
            and isinstance(s.get("digest"), dict)
            and (s["digest"].get("sha256") or "").lower() == norm_sub_hex
            for s in subjects
        )

        exp_repo_uri = f"https://github.com/{expected_repo}".rstrip("/")
        if (
            issuer == expected_oidc_issuer
            and src_repo_uri.rstrip("/") == exp_repo_uri
            and src_digest == expected_commit.lower()
            and (workflow_ref == exp_cert_prefix or workflow_ref.startswith(exp_cert_prefix + "@"))
            and pred_type == expected_predicate_type
            and digest_matched
        ):
            return {
                "path": subject_path,
                "sha256": f"sha256:{norm_sub_hex}",
                "attestation_verified": True,
                "certificate_subject": san,
                "workflow_ref": workflow_ref,
                "source_digest": src_digest,
                "oidc_issuer": issuer,
                "predicate_type": pred_type,
            }

    raise ValueError(
        f"No matching verified Sigstore record for subject={subject_path!r} sha256={norm_sub_hex!r} "
        f"repo={expected_repo!r} commit={expected_commit!r} workflow={expected_signer_workflow!r}"
    )


def verify_bundle_hosted_attestations(
    bundle_dir: Path,
    expected_repo: str,
    expected_commit: str,
    expected_signer_workflow: str,
    out_receipt_path: Path,
    bundle_flag_path: Path | None = None,
    gh_bin: str = "gh",
    expected_oidc_issuer: str = DEFAULT_OIDC_ISSUER,
) -> tuple[dict[str, Any], int]:
    resolved_bundle = bundle_dir.resolve()
    manifest = json.loads((resolved_bundle / "manifest.json").read_text(encoding="utf-8"))
    artifacts = manifest.get("artifacts") or []
    if not artifacts:
        raise ValueError("manifest.json contains zero artifacts")

    verified_subjects: list[dict[str, Any]] = []
    errors: list[str] = []
    worst_rc = 0

    subjects_to_verify: list[tuple[str, Path]] = []
    for item in artifacts:
        rel = item["path"]
        parts = Path(rel).parts
        if parts and parts[0] == resolved_bundle.name:
            rel_file = resolved_bundle.joinpath(*parts[1:])
        else:
            rel_file = resolved_bundle / rel
        subjects_to_verify.append((rel, rel_file))
    subjects_to_verify.append((f"{resolved_bundle.name}/manifest.json", resolved_bundle / "manifest.json"))

    for rel, rel_file in subjects_to_verify:
        actual_hex = hashlib.sha256(rel_file.read_bytes()).hexdigest()

        cmd = [
            gh_bin,
            "attestation",
            "verify",
            str(rel_file),
            "--repo",
            expected_repo,
            "--signer-workflow",
            expected_signer_workflow,
            "--predicate-type",
            SLSA_PREDICATE_V1,
            "--format",
            "json",
        ]
        if bundle_flag_path is not None:
            cmd.extend(["--bundle", str(bundle_flag_path)])

        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if proc.returncode != 0:
            worst_rc = proc.returncode or 1
            errors.append(f"GH_ATTEST_FAIL {rel}: rc={proc.returncode} {proc.stderr.strip()}")
            verified_subjects.append(
                {
                    "path": rel,
                    "sha256": f"sha256:{actual_hex}",
                    "attestation_verified": False,
                }
            )
            continue

        try:
            rec = parse_gh_attestation_verify_json(
                proc.stdout,
                expected_repo=expected_repo,
                expected_commit=expected_commit,
                expected_signer_workflow=expected_signer_workflow,
                subject_path=rel,
                subject_sha256_hex=actual_hex,
                expected_oidc_issuer=expected_oidc_issuer,
            )
            verified_subjects.append(rec)
        except Exception as exc:
            worst_rc = 1
            errors.append(f"GH_ATTEST_PARSE_FAIL {rel}: {exc}")
            verified_subjects.append(
                {
                    "path": rel,
                    "sha256": f"sha256:{actual_hex}",
                    "attestation_verified": False,
                }
            )

    all_ok = (
        len(verified_subjects) == len(subjects_to_verify)
        and all(s.get("attestation_verified") is True for s in verified_subjects)
        and worst_rc == 0
    )
    receipt = {
        "schema": HOSTED_RECEIPT_SCHEMA_V1,
        "verifier_tool": "gh attestation verify",
        "verified_at_utc": _utc_now_iso(),
        "repository": expected_repo,
        "source_commit": expected_commit.lower(),
        "signer_workflow": expected_signer_workflow,
        "oidc_issuer": expected_oidc_issuer,
        "predicate_type": SLSA_PREDICATE_V1,
        "includes_manifest_subject": True,
        "gh_exit_code": worst_rc,
        "all_subjects_verified": all_ok,
        "verified_subjects": verified_subjects,
        "errors": errors,
    }
    out_receipt_path.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return receipt, (0 if all_ok else 1)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Verify GitHub Sigstore attestations across complete release bundle")
    p.add_argument("--bundle-dir", required=True)
    p.add_argument("--repo", required=True)
    p.add_argument("--commit", required=True)
    p.add_argument("--signer-workflow", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--bundle", default=None, help="Optional offline Sigstore bundle path")
    p.add_argument("--gh-bin", default="gh")
    args = p.parse_args(argv)

    _, rc = verify_bundle_hosted_attestations(
        bundle_dir=Path(args.bundle_dir),
        expected_repo=args.repo,
        expected_commit=args.commit,
        expected_signer_workflow=args.signer_workflow,
        out_receipt_path=Path(args.out),
        bundle_flag_path=Path(args.bundle) if args.bundle else None,
        gh_bin=args.gh_bin,
    )
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
