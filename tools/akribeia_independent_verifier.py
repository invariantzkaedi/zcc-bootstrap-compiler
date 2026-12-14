#!/usr/bin/env python3
"""
ZKAEDI AKRIBEIA x AKATAMACHETOS OMEGA — Standalone Independent Qualification Verifier.

Strictly stdlib-only: never imports repo adjudication modules, zero `assert` statements
(`python3 -O -B` safe). Verifies 100% SHA256SUMS coverage, zero leaked private keys,
Ed25519 signature via external OpenSSL, historical TSV preservation, raw-receipt gate
recomputation, cross-receipt commit/consistency invariants, fail-closed external hold
enforcement, and optional `git archive HEAD` cleanroom reproduction.
"""
from __future__ import annotations

import argparse
import base64
import datetime
import hashlib
import json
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
    "PREDECESSOR_CLOSURE_RECEIPT.json",
    "BRANCH_RECONCILIATION_INVENTORY.json",
    "COMPILER_WARNING_LEDGER.json",
    "MAKE_SEMANTIC_PARITY.json",
    "REPRODUCIBILITY_LEDGER.json",
    "DDC_VERIFICATION_RECEIPT.json",
    "NATIVE_WINDOWS_EXECUTION_RECEIPT.json",
    "ARM64_EXECUTION_RECEIPT.json",
    "WASM_RUNTIME_CONFORMANCE_RECEIPT.json",
    "PARALLEL_BUILD_BENCHMARK_REPORT.json",
    "EXPANDED_DIFFERENTIAL_REPORT.json",
    "UPSTREAM_CONFORMANCE_REPORT.json",
    "NEGATIVE_CONTROL_REPORT.json",
    "BOOTSTRAP_PROVENANCE.json",
    "HOSTED_CI_RECEIPT.json",
    "GATE_MATRIX.json",
    "TERMINAL_ADJUDICATION.json",
    "SBOM.json",
    "QUALIFICATION_REPORT.md",
    "REPRODUCTION_INSTRUCTIONS.md",
    "qualification_signing_pub.pem",
    "signed_release_manifest/manifest.json",
    "signed_release_manifest/manifest.sig.json",
    "signed_release_manifest/provenance.intoto.json",
]

PERMITTED_TERMINAL_VERDICTS = {
    "PASS_LOCAL_EXTERNAL_HOLD",
    "HOLD_RESOURCE_BUDGET",
    "HOLD_UNSUPPORTED_PLATFORM",
    "HOLD_REPRODUCIBILITY",
    "HOLD_CORRECTNESS",
    "HOLD_INDEPENDENT_VERIFICATION",
    "HOLD_EXTERNAL_AUTHORIZATION",
    "FAIL_QUALIFICATION",
    "PASS_QUALIFIED",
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

    excluded = {"SHA256SUMS.txt", "INDEPENDENT_VERIFICATION.json", "FINAL_ATTESTATION.json"}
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

    artifacts = manifest.get("artifacts", [])
    expected_bundle_hash = "sha256:" + hashlib.sha256(
        json.dumps(artifacts, sort_keys=True).encode("utf-8")
    ).hexdigest()
    if manifest.get("bundle_hash") != expected_bundle_hash:
        return False, {"error": "bundle_hash mismatch"}

    actual_man_sha = "sha256:" + sha256_file(man_path)
    if sig_env.get("manifest_sha256") != actual_man_sha:
        return False, {"error": "manifest_sha256 mismatch"}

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
        err_detail = "openssl binary not found on PATH"

    return sig_ok, {
        "verified": sig_ok,
        "backend": verified_with,
        "key_id": manifest.get("key_id"),
        "non_production_key": manifest.get("non_production_key"),
        "bundle_hash": expected_bundle_hash,
        "error": err_detail,
    }


def run_cleanroom_repro(repo_root: Path, ref_zcc_sha: str) -> dict:
    cr_dir = Path("/tmp/zcc_akribeia_cleanroom")
    if cr_dir.exists():
        shutil.rmtree(cr_dir, ignore_errors=True)
    cr_dir.mkdir(parents=True, exist_ok=True)
    ar = subprocess.run(["git", "-C", str(repo_root), "archive", "--format=tar", "HEAD"], capture_output=True, timeout=60)
    if ar.returncode != 0:
        shutil.rmtree(cr_dir, ignore_errors=True)
        return {"status": "FAIL", "error": f"git archive failed: {ar.stderr.decode('utf-8', 'replace')}"}
    ex = subprocess.run(["tar", "-xf", "-", "-C", str(cr_dir)], input=ar.stdout, capture_output=True, timeout=60)
    if ex.returncode != 0:
        shutil.rmtree(cr_dir, ignore_errors=True)
        return {"status": "FAIL", "error": f"tar extract failed: {ex.stderr.decode('utf-8', 'replace')}"}
    try:
        r_mk = subprocess.run(["make", "-j8", "codegen-strict", "zcc", "STRICT_WARNINGS=1"], cwd=str(cr_dir), capture_output=True, text=True, timeout=240)
        z_sha = sha256_file(cr_dir / "zcc") if (cr_dir / "zcc").is_file() else None
        ok = (r_mk.returncode == 0 and z_sha is not None and (not ref_zcc_sha or z_sha == ref_zcc_sha))
        return {
            "status": "PASS" if ok else "FAIL",
            "build_rc": r_mk.returncode,
            "cleanroom_zcc_sha256": z_sha,
            "matches_workspace_zcc_sha256": (z_sha == ref_zcc_sha) if ref_zcc_sha else None,
        }
    finally:
        shutil.rmtree(cr_dir, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="AKRIBEIA Standalone Independent Verifier")
    ap.add_argument("--repo-root", default=".", help="Worktree/repo root")
    ap.add_argument("--evidence-dir", default="evidence/akribeia_akatamachetos", help="Evidence directory")
    ap.add_argument("--cleanroom-repro", action="store_true", help="Export HEAD via git archive and verify cleanroom build")
    ap.add_argument("--skip-sig-check", action="store_true", help="Only if openssl unavailable on host")
    ap.add_argument("--write-receipt", default="", help="Optional path to write INDEPENDENT_VERIFICATION.json")
    args = ap.parse_args(argv)

    repo_root = Path(args.repo_root).resolve()
    ev_dir = Path(args.evidence_dir)
    if not ev_dir.is_absolute():
        ev_dir = repo_root / ev_dir
    ev_dir = ev_dir.resolve()

    failures: list[str] = []

    missing_req = [r for r in REQUIRED_EVIDENCE_FILES if not (ev_dir / r).is_file()]
    if missing_req:
        failures.append(f"Missing required evidence files: {missing_req}")

    sums_ok, sums_detail = verify_sha256sums(ev_dir)
    if not sums_ok:
        failures.append(f"SHA256SUMS verification failed: {sums_detail}")

    leaked_keys = scan_for_private_keys([ev_dir, repo_root / "release_artifacts"])
    if leaked_keys:
        failures.append(f"Private key material detected inside repo/evidence: {leaked_keys}")

    if not args.skip_sig_check:
        sig_ok, sig_detail = verify_ed25519_manifest(ev_dir)
        if not sig_ok:
            failures.append(f"Ed25519 signature verification failed: {sig_detail}")
    else:
        sig_ok, sig_detail = False, {"skipped": True}

    tsv_path = repo_root / "BOOTSTRAP_BASELINES.tsv"
    tsv_sha = sha256_file(tsv_path) if tsv_path.is_file() else ""
    tsv_ok = (tsv_sha == EXPECTED_TSV_SHA256)
    if not tsv_ok:
        failures.append(f"BOOTSTRAP_BASELINES.tsv mutated! actual={tsv_sha}")

    def load_json(name: str) -> dict:
        p = ev_dir / name
        return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}

    warn_r = load_json("COMPILER_WARNING_LEDGER.json")
    make_r = load_json("MAKE_SEMANTIC_PARITY.json")
    repro_r = load_json("REPRODUCIBILITY_LEDGER.json")
    ddc_r = load_json("DDC_VERIFICATION_RECEIPT.json")
    win_r = load_json("NATIVE_WINDOWS_EXECUTION_RECEIPT.json")
    arm_r = load_json("ARM64_EXECUTION_RECEIPT.json")
    wasm_r = load_json("WASM_RUNTIME_CONFORMANCE_RECEIPT.json")
    par_r = load_json("PARALLEL_BUILD_BENCHMARK_REPORT.json")
    diff_r = load_json("EXPANDED_DIFFERENTIAL_REPORT.json")
    up_r = load_json("UPSTREAM_CONFORMANCE_REPORT.json")
    neg_r = load_json("NEGATIVE_CONTROL_REPORT.json")
    boot_r = load_json("BOOTSTRAP_PROVENANCE.json")
    ci_r = load_json("HOSTED_CI_RECEIPT.json")
    gate_r = load_json("GATE_MATRIX.json")
    term_r = load_json("TERMINAL_ADJUDICATION.json")

    recomputed = {
        "warnings_zero_strict": (
            warn_r.get("verdict") == "PASS"
            and warn_r.get("post_reconciliation_strict_werror", {}).get("gcc_warnings_observed") == 0
            and warn_r.get("post_reconciliation_strict_werror", {}).get("clang_warnings_observed") == 0
        ),
        "make_semantic_parity": (
            make_r.get("verdict") == "PASS"
            and make_r.get("target_counts", {}).get("missing_targets") == []
        ),
        "reproducibility_ledger": (
            repro_r.get("verdict") == "PASS"
            and all(v.get("identical") is True for v in repro_r.get("artifacts", {}).values())
        ),
        "ddc_convergence": (
            ddc_r.get("verdict") == "PASS"
            and ddc_r.get("stage1_diverse_binaries") is True
            and ddc_r.get("stage2_stage3_assembly_converged") is True
            and ddc_r.get("stage2_stage3_binary_converged") is True
        ),
        "wasm_runtime_conformance": (
            wasm_r.get("verdict") == "PASS"
            and wasm_r.get("webassembly_validate") is True
            and all(x.get("parity") is True for x in wasm_r.get("function_results", []))
        ),
        "parallel_build_reproducible": (
            par_r.get("verdict") == "PASS"
            and par_r.get("binary_equivalence_with_single_invocation") is True
        ),
        "expanded_differential_25k": (
            diff_r.get("verdict") == "PASS"
            and diff_r.get("total_instruction_cases", 0) >= 25000
            and diff_r.get("failure_count") == 0
        ),
        "bootstrap_fixed_point": (
            boot_r.get("fixed_point_zcc2s_eq_zcc3s") is True
            and boot_r.get("verdict") in ("UNKNOWN_ENVIRONMENT_UNQUALIFIED", "EXACT_APPROVED_MATCH")
        ),
        "negative_controls": (
            neg_r.get("verdict") == "PASS"
            and neg_r.get("total_controls", 0) >= 18
            and neg_r.get("rejected_count") == neg_r.get("total_controls")
        ),
    }

    for k, ok in recomputed.items():
        if not ok:
            failures.append(f"Raw receipt gate check failed: {k}")

    # Consistency check: qualified commit across TERMINAL_ADJUDICATION, BOOTSTRAP_PROVENANCE, HOSTED_CI
    q_commit = term_r.get("qualified_commit", "")
    boot_commit = boot_r.get("source_commit", "")
    ci_commit = ci_r.get("qualified_commit", "")
    if not q_commit or q_commit != boot_commit or (ci_commit and ci_commit != q_commit):
        failures.append(f"Commit mismatch: term={q_commit} boot={boot_commit} ci={ci_commit}")

    # Enforce truthful gate matrix status vs raw receipts (prevent inflating PARTIAL / NOT_EXECUTED -> PASS)
    gates_map = gate_r.get("gates", {})
    if gates_map.get("G11", {}).get("status") == "PASS" and wasm_r.get("verdict") != "PASS":
        failures.append("Misleading G11 status in GATE_MATRIX.json")
    if gates_map.get("G14", {}).get("status") == "PASS" and up_r.get("verdict") != "PASS":
        failures.append("Misleading G14 status: UPSTREAM_CONFORMANCE_REPORT verdict is not PASS")
    if gates_map.get("G09", {}).get("status") == "PASS" and win_r.get("verdict") != "PASS":
        failures.append("Misleading G09 status: NATIVE_WINDOWS_EXECUTION_RECEIPT verdict is not PASS")

    # Enforce Governing Verdict Policy
    claimed_verdict = term_r.get("overall_verdict", "")
    if claimed_verdict not in PERMITTED_TERMINAL_VERDICTS:
        failures.append(f"Invalid overall_verdict: {claimed_verdict!r}")
    hosted_status = ci_r.get("hosted_ci_for_qualified_commit", "NOT_EXECUTED")
    is_non_prod_key = bool(sig_detail.get("non_production_key", True))
    if claimed_verdict == "PASS_QUALIFIED":
        external_ok = (
            hosted_status == "PASS"
            and not is_non_prod_key
            and gates_map.get("G16", {}).get("status") == "PASS"
            and gates_map.get("G17", {}).get("status") == "PASS"
            and gates_map.get("G18", {}).get("status") == "PASS"
        )
        if not external_ok:
            failures.append("Inflated overall_verdict='PASS_QUALIFIED' rejected while external gates remain incomplete/HOLD")

    cr_res = {"status": "NOT_EXECUTED"}
    if args.cleanroom_repro:
        ws_zcc = repo_root / "zcc"
        ws_sha = sha256_file(ws_zcc) if ws_zcc.is_file() else ""
        cr_res = run_cleanroom_repro(repo_root, ws_sha)
        if cr_res.get("status") != "PASS":
            failures.append(f"Cleanroom reproduction failed: {cr_res}")

    verdict = claimed_verdict if (not failures and claimed_verdict) else "FAIL_QUALIFICATION"
    if not failures and claimed_verdict == "PASS_QUALIFIED":
        verdict = "PASS_QUALIFIED"

    receipt = {
        "schema": "zkaedi.akribeia.independent_verification.v1",
        "verified_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "runtime": f"Python {sys.version.split()[0]} on {sys.platform}",
        "sha256sums": sums_detail,
        "leaked_private_keys": leaked_keys,
        "ed25519_verification": sig_detail,
        "historical_tsv_preserved": {"sha256": tsv_sha, "unchanged": tsv_ok},
        "recomputed_gates": recomputed,
        "observed_honest_classifications": {
            "G09_windows_local": win_r.get("verdict"),
            "G10_arm64_local": arm_r.get("local_emulated_verdict"),
            "G10_arm64_hosted_macos": arm_r.get("hosted_macos_arm64_status"),
            "G14_upstream_conformance": up_r.get("verdict"),
            "G15_hosted_ci": hosted_status,
        },
        "claimed_overall_verdict": claimed_verdict,
        "cleanroom_reproduction": cr_res,
        "failures": failures,
        "verdict": verdict,
    }

    if args.write_receipt:
        wp = Path(args.write_receipt)
        if not wp.is_absolute():
            wp = repo_root / wp
        wp.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")

    print(f"AKRIBEIA_VERDICT={verdict} failures={len(failures)} hashed={sums_detail.get('files_hashed', 0)}")
    for fl in failures:
        print("  FAIL:", fl)
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
