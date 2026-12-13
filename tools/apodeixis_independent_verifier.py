#!/usr/bin/env python3
"""
ZKAEDI APODEIXIS — Standalone Read-Only Independent Qualification Verifier.

Strictly isolated: imports Python stdlib ONLY (never imports sphragis_provenance,
sign_release_artifacts, bootstrap_provenance, nemesis, or synchronia).
Uses external `openssl` binary (or external `cryptography` if openssl absent on Windows)
for Ed25519 signature verification. Zero `assert` statements (`python -O -B` safe).
"""
from __future__ import annotations

import argparse
import base64
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

EXPECTED_TSV_SHA256 = "01eb459fd12b66fbd12e4879993677ef3453a4b46e6137325143293c1250575d"
DOMAIN_SEPARATOR = "ZKAEDI-SPHRAGIS-MANIFEST-V2"
REQUIRED_EVIDENCE_FILES = [
    "SOURCE_PROVENANCE.json",
    "TRIBUNAL_REMEDIATION_MATRIX.json",
    "BUILD_INTEGRITY_RECEIPT.json",
    "BOOTSTRAP_PROVENANCE.json",
    "DIFFERENTIAL_EQUIVALENCE_REPORT.json",
    "CONCURRENCY_MATRIX.json",
    "NEGATIVE_CONTROL_REPORT.json",
    "ENVIRONMENT_MATRIX.json",
    "HOSTED_CI_RECEIPT.json",
    "TERMINAL_ADJUDICATION.json",
    "SBOM.json",
    "QUALIFICATION_REPORT.md",
    "REPRODUCTION_INSTRUCTIONS.md",
    "qualification_signing_pub.pem",
    "signed_release_manifest/manifest.json",
    "signed_release_manifest/manifest.sig.json",
    "signed_release_manifest/provenance.intoto.json",
]
PERMITTED_VERDICTS = {
    "PASS_QUALIFIED",
    "PASS_LOCAL_EXTERNAL_HOLD",
    "PARTIAL",
    "FAIL",
    "BLOCKED",
    "UNSUPPORTED",
    "NOT_EXECUTED",
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_sha256sums(ev_dir: Path) -> tuple[bool, dict]:
    sums_path = ev_dir / "SHA256SUMS.txt"
    if not sums_path.is_file():
        return False, {"error": "Missing SHA256SUMS.txt"}

    recorded: dict[str, str] = {}
    errors: list[str] = []
    for raw_line in sums_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        m = re.match(r"^([0-9a-fA-F]{64})\s+\*?(.+)$", line)
        if not m:
            errors.append(f"Malformed SHA256SUMS line: {line}")
            continue
        digest, rel = m.group(1).lower(), m.group(2).replace("\\", "/")
        if rel in recorded:
            errors.append(f"Duplicate SHA256SUMS entry: {rel}")
        recorded[rel] = digest

    # Every file in ev_dir except SHA256SUMS.txt & INDEPENDENT_VERIFICATION.json must be hashed
    excluded = {"SHA256SUMS.txt", "INDEPENDENT_VERIFICATION.json"}
    on_disk: set[str] = set()
    for p in sorted(ev_dir.rglob("*")):
        if p.is_symlink():
            errors.append(f"Symlink forbidden in evidence dir: {p}")
            continue
        if p.is_file():
            rel = p.relative_to(ev_dir).as_posix()
            if rel not in excluded:
                on_disk.add(rel)

    missing_from_sums = sorted(on_disk - set(recorded.keys()))
    missing_from_disk = sorted(set(recorded.keys()) - on_disk)
    mismatches = []
    for rel, exp in recorded.items():
        if rel in on_disk:
            got = sha256_file(ev_dir / rel)
            if got != exp:
                mismatches.append({"path": rel, "expected": exp, "actual": got})

    ok = (not errors and not missing_from_sums and not missing_from_disk and not mismatches)
    return ok, {
        "files_hashed": len(recorded),
        "missing_from_sums": missing_from_sums,
        "missing_from_disk": missing_from_disk,
        "mismatches": mismatches,
        "parse_errors": errors,
    }


def scan_for_private_keys(paths: list[Path]) -> list[str]:
    hits = []
    priv_re = re.compile(rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")
    for root in paths:
        if not root.exists():
            continue
        for p in root.rglob("*"):
            if p.is_file() and p.stat().st_size <= 2_000_000:
                try:
                    data = p.read_bytes()
                except OSError:
                    continue
                if priv_re.search(data):
                    hits.append(str(p))
    return hits


def verify_ed25519_manifest(ev_dir: Path) -> tuple[bool, dict]:
    pub_path = ev_dir / "qualification_signing_pub.pem"
    srm = ev_dir / "signed_release_manifest"
    man_path = srm / "manifest.json"
    sig_path = srm / "manifest.sig.json"
    prov_path = srm / "provenance.intoto.json"
    for req in (pub_path, man_path, sig_path, prov_path):
        if not req.is_file():
            return False, {"error": f"Missing signed manifest artifact: {req}"}

    manifest = json.loads(man_path.read_text(encoding="utf-8"))
    sig_env = json.loads(sig_path.read_text(encoding="utf-8"))

    # Independently recompute bundle_hash
    artifacts = manifest.get("artifacts", [])
    expected_bundle_hash = "sha256:" + hashlib.sha256(
        json.dumps(artifacts, sort_keys=True).encode("utf-8")
    ).hexdigest()
    if manifest.get("bundle_hash") != expected_bundle_hash:
        return False, {"error": f"bundle_hash mismatch: {manifest.get('bundle_hash')} vs {expected_bundle_hash}"}

    # Verify manifest sha256 recorded in sig envelope
    actual_man_sha = "sha256:" + sha256_file(man_path)
    if sig_env.get("manifest_sha256") != actual_man_sha:
        return False, {"error": "manifest_sha256 mismatch in manifest.sig.json"}

    # Canonical domain-separated signing payload
    canon = json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    signing_msg = DOMAIN_SEPARATOR.encode("utf-8") + b"\n" + canon
    sig_raw = base64.b64decode(sig_env["signature_b64"])

    ossl = shutil.which("openssl")
    verified_with = None
    sig_ok = False
    err_detail = ""
    if ossl:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            msg_f = td_p / "msg.bin"
            sig_f = td_p / "sig.bin"
            msg_f.write_bytes(signing_msg)
            sig_f.write_bytes(sig_raw)
            r = subprocess.run(
                [ossl, "pkeyutl", "-verify", "-pubin", "-inkey", str(pub_path),
                 "-rawin", "-in", str(msg_f), "-sigfile", str(sig_f)],
                capture_output=True, text=True, timeout=15
            )
            sig_ok = (r.returncode == 0)
            verified_with = f"openssl ({ossl})"
            if not sig_ok:
                err_detail = (r.stderr or r.stdout).strip()
    else:
        try:
            from cryptography.hazmat.primitives import serialization
            pub = serialization.load_pem_public_key(pub_path.read_bytes())
            pub.verify(sig_raw, signing_msg)
            sig_ok = True
            verified_with = "python-cryptography"
        except Exception as e:
            err_detail = f"No openssl binary and cryptography verify failed: {e}"

    return sig_ok, {
        "verified": sig_ok,
        "backend": verified_with,
        "key_id": manifest.get("key_id"),
        "non_production_key": manifest.get("non_production_key"),
        "bundle_hash": expected_bundle_hash,
        "error": err_detail,
    }


def run_cleanroom_repro(repo_root: Path, ref_zcc_sha: str) -> dict:
    cr_dir = Path("/tmp/zcc_apodeixis_cleanroom")
    if cr_dir.exists():
        shutil.rmtree(cr_dir, ignore_errors=True)
    cr_dir.mkdir(parents=True, exist_ok=True)
    ar = subprocess.run(
        ["git", "-C", str(repo_root), "archive", "--format=tar", "HEAD"],
        capture_output=True, timeout=60,
    )
    if ar.returncode != 0:
        shutil.rmtree(cr_dir, ignore_errors=True)
        return {"status": "FAIL", "error": f"git archive failed: {ar.stderr.decode('utf-8', 'replace')}"}
    ex = subprocess.run(["tar", "-xf", "-", "-C", str(cr_dir)], input=ar.stdout, capture_output=True, timeout=60)
    if ex.returncode != 0:
        shutil.rmtree(cr_dir, ignore_errors=True)
        return {"status": "FAIL", "error": f"tar extract failed: {ex.stderr.decode('utf-8', 'replace')}"}
    try:
        r_mk = subprocess.run(["make", "-j8", "codegen-strict", "zcc"], cwd=str(cr_dir), capture_output=True, text=True, timeout=240)
        z_sha = sha256_file(cr_dir / "zcc") if (cr_dir / "zcc").is_file() else None
        ok = (r_mk.returncode == 0 and z_sha is not None)
        return {
            "status": "PASS" if ok else "FAIL",
            "build_rc": r_mk.returncode,
            "cleanroom_zcc_sha256": z_sha,
            "matches_workspace_zcc_sha256": (z_sha == ref_zcc_sha) if ref_zcc_sha else None,
        }
    finally:
        shutil.rmtree(cr_dir, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="APODEIXIS Standalone Independent Verifier")
    ap.add_argument("--repo-root", default=".", help="Worktree/repo root")
    ap.add_argument("--evidence-dir", default="evidence/anamphisbetetos", help="Evidence directory")
    ap.add_argument("--cleanroom-repro", action="store_true", help="Clone HEAD to /tmp and verify cleanroom build")
    ap.add_argument("--skip-sig-check", action="store_true", help="Only if openssl/cryptography unavailable on host")
    ap.add_argument("--write-receipt", default="", help="Optional path to write INDEPENDENT_VERIFICATION.json")
    args = ap.parse_args(argv)

    repo_root = Path(args.repo_root).resolve()
    ev_dir = Path(args.evidence_dir)
    if not ev_dir.is_absolute():
        ev_dir = repo_root / ev_dir
    ev_dir = ev_dir.resolve()

    failures: list[str] = []

    # 1. Check required files exist
    missing_req = [r for r in REQUIRED_EVIDENCE_FILES if not (ev_dir / r).is_file()]
    if missing_req:
        failures.append(f"Missing required evidence files: {missing_req}")

    # 2. Verify SHA256SUMS 100% coverage & digests
    sums_ok, sums_detail = verify_sha256sums(ev_dir)
    if not sums_ok:
        failures.append(f"SHA256SUMS verification failed: {sums_detail}")

    # 3. Scan for private keys
    leaked_keys = scan_for_private_keys([ev_dir, repo_root / "release_artifacts"])
    if leaked_keys:
        failures.append(f"Private key material found inside repo/evidence: {leaked_keys}")

    # 4. Ed25519 signature verification
    if not args.skip_sig_check:
        sig_ok, sig_detail = verify_ed25519_manifest(ev_dir)
        if not sig_ok:
            failures.append(f"Ed25519 signature verification failed: {sig_detail}")
    else:
        sig_ok, sig_detail = False, {"skipped": True}

    # 5. BOOTSTRAP_BASELINES.tsv immutability
    tsv_path = repo_root / "BOOTSTRAP_BASELINES.tsv"
    tsv_sha = sha256_file(tsv_path) if tsv_path.is_file() else ""
    tsv_ok = (tsv_sha == EXPECTED_TSV_SHA256)
    if not tsv_ok:
        failures.append(f"BOOTSTRAP_BASELINES.tsv mutated! actual={tsv_sha} expected={EXPECTED_TSV_SHA256}")

    # 6. Recompute gate outcomes directly from raw receipts
    def load_json(name: str) -> dict:
        p = ev_dir / name
        return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}

    build_r = load_json("BUILD_INTEGRITY_RECEIPT.json")
    boot_r = load_json("BOOTSTRAP_PROVENANCE.json")
    diff_r = load_json("DIFFERENTIAL_EQUIVALENCE_REPORT.json")
    conc_r = load_json("CONCURRENCY_MATRIX.json")
    neg_r = load_json("NEGATIVE_CONTROL_REPORT.json")
    ci_r = load_json("HOSTED_CI_RECEIPT.json")
    term_r = load_json("TERMINAL_ADJUDICATION.json")

    recomputed = {
        "build_integrity": (
            build_r.get("verdict") == "PASS"
            and build_r.get("target_parity", {}).get("missing") == []
            and build_r.get("verification_commands", {}).get("make codegen-strict (post-Phase-III)", {}).get("returncode") == 0
        ),
        "bootstrap_fixed_point": (
            boot_r.get("fixed_point_zcc2s_eq_zcc3s") is True
            and boot_r.get("verdict") in ("UNKNOWN_ENVIRONMENT_UNQUALIFIED", "EXACT_APPROVED_MATCH")
        ),
        "differential_equivalence": (
            diff_r.get("verdict") == "PASS"
            and diff_r.get("failure_count") == 0
            and diff_r.get("execution_equivalence", {}).get("status") == "PASS"
        ),
        "concurrency_matrix": (
            conc_r.get("verdict") == "PASS"
            and all(
                conc_r.get("parallel_clean_builds", {}).get(f"j{k}", {}).get("byte_identical_to_j1") is True
                for k in (1, 2, 4, 8, 16, 32)
            )
        ),
        "negative_controls": (
            neg_r.get("verdict") == "PASS"
            and neg_r.get("total_controls", 0) >= 13
            and neg_r.get("rejected_count") == neg_r.get("total_controls")
        ),
    }

    for k, ok in recomputed.items():
        if not ok:
            failures.append(f"Gate check failed on raw receipt: {k}")

    # Enforce Governing Verdict Policy (NC-12): prevent inflated PASS_QUALIFIED!
    claimed_verdict = term_r.get("overall_verdict", "")
    if claimed_verdict not in PERMITTED_VERDICTS:
        failures.append(f"Invalid overall_verdict: {claimed_verdict!r}")
    hosted_status = ci_r.get("hosted_ci_for_qualified_commit", "NOT_EXECUTED")
    is_non_prod_key = bool(sig_detail.get("non_production_key", True))
    if claimed_verdict == "PASS_QUALIFIED" and (hosted_status != "PASS_QUALIFIED" or is_non_prod_key):
        failures.append(
            f"Inflated overall_verdict='PASS_QUALIFIED' rejected: hosted_ci={hosted_status}, non_production_key={is_non_prod_key}"
        )

    # 7. Cleanroom reproduction (optional flag)
    cr_res = {"status": "NOT_EXECUTED"}
    if args.cleanroom_repro:
        ws_zcc = repo_root / "zcc"
        ws_sha = sha256_file(ws_zcc) if ws_zcc.is_file() else ""
        cr_res = run_cleanroom_repro(repo_root, ws_sha)
        if cr_res.get("status") != "PASS":
            failures.append(f"Cleanroom reproduction failed: {cr_res}")

    verdict = "PASS_LOCAL_EXTERNAL_HOLD" if not failures else "FAIL"
    receipt = {
        "schema": "zkaedi.apodeixis.independent_verification.v1",
        "verified_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "runtime": f"Python {sys.version.split()[0]} on {sys.platform}",
        "sha256sums": sums_detail,
        "leaked_private_keys": leaked_keys,
        "ed25519_verification": sig_detail,
        "historical_tsv_preserved": {"sha256": tsv_sha, "unchanged": tsv_ok},
        "recomputed_gates": recomputed,
        "claimed_overall_verdict": claimed_verdict,
        "hosted_ci_for_qualified_commit": hosted_status,
        "cleanroom_reproduction": cr_res,
        "failures": failures,
        "verdict": verdict,
    }

    if args.write_receipt:
        wp = Path(args.write_receipt)
        if not wp.is_absolute():
            wp = repo_root / wp
        wp.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")

    print(f"APODEIXIS_VERDICT={verdict} failures={len(failures)} hashed={sums_detail.get('files_hashed', 0)}")
    for fl in failures:
        print("  FAIL:", fl)
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
