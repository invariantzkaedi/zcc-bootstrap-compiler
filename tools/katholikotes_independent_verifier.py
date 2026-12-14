#!/usr/bin/env python3
"""
ZKAEDI KATHOLIKOTES OMEGA — Standalone Independent Qualification Verifier.

Strictly stdlib-only: never imports repo adjudication modules, zero `assert` statements
(`python3 -O -B` safe). Verifies 100% SHA256SUMS coverage, zero leaked private keys,
Ed25519 signature via external OpenSSL, historical TSV immutability, raw-receipt gate
recomputation across G19..G34, cross-receipt consistency, all 10 KATHOLIKOTES anti-fraud
invariants, and optional `git archive HEAD` cleanroom reproduction.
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
UUID4_URN_RE = re.compile(
    r"^urn:uuid:[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
)
T_CRIT_95 = {
    1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571,
    6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228,
}

REQUIRED_EVIDENCE_FILES = [
    "PROVENANCE_GENERATION_RECONCILIATION.json",
    "REMOTE_EVIDENCE_CLOSURE_RECEIPT.json",
    "SEED_FORENSICS_REPORT.json",
    "PARALLEL_BUILD_STATISTICAL_REPORT.json",
    "CROSS_HOST_ELF_DIFFERENTIAL.json",
    "MAKE_SEMANTIC_PARITY.json",
    "STDLIB_POSIX_COMPATIBILITY_RECEIPT.json",
    "UPSTREAM_COMPATIBILITY_REPORT.json",
    "NATIVE_WINDOWS_EXECUTION_RECEIPT.json",
    "ARM64_EXECUTION_RECEIPT.json",
    "ABI_SEMANTIC_EQUIVALENCE_REPORT.json",
    "VARIED_EPOCH_REPRODUCIBILITY.json",
    "ASSEMBLER_NORMALIZATION_AUDIT.json",
    "EXPANDED_DIFFERENTIAL_REPORT.json",
    "SBOM.json",
    "BOOTSTRAP_PROVENANCE.json",
    "HOSTED_CI_RECEIPT.json",
    "NEGATIVE_CONTROL_REPORT.json",
    "GATE_MATRIX.json",
    "AT_FINDINGS_CLOSURE_MATRIX.json",
    "TERMINAL_ADJUDICATION.json",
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


def validate_sbom(sbom: dict) -> tuple[bool, str]:
    if sbom.get("bomFormat") != "CycloneDX" or sbom.get("specVersion") != "1.5":
        return False, "Invalid SBOM format/specVersion"
    if not UUID4_URN_RE.match(sbom.get("serialNumber", "")):
        return False, "SBOM serialNumber is not a valid RFC4122 UUIDv4 URN"
    comps = sbom.get("components", [])
    deps = sbom.get("dependencies", [])
    meta_ref = sbom.get("metadata", {}).get("component", {}).get("bom-ref")
    if not comps or not deps or not meta_ref:
        return False, "SBOM missing components, dependencies, or metadata.component.bom-ref"
    refs = {meta_ref} | {c.get("bom-ref", "") for c in comps}
    if "" in refs:
        return False, "SBOM component missing bom-ref"
    if any(not c.get("licenses") for c in comps):
        return False, "SBOM component missing license declaration"
    for d in deps:
        if d.get("ref") not in refs or any(t not in refs for t in d.get("dependsOn", [])):
            return False, "SBOM dependency references unknown bom-ref"
    return True, "OK"


def validate_par_stats(par_r: dict) -> tuple[bool, str]:
    if par_r.get("verdict") != "PASS":
        return False, "PARALLEL_BUILD_STATISTICAL_REPORT verdict != PASS"
    if not par_r.get("cross_filesystem_binary_identical"):
        return False, "cross_filesystem_binary_identical != True"
    for fs_key in ("drvfs", "native_ext4"):
        fs = par_r.get(fs_key, {})
        bmed = fs.get("baseline_single_invocation", {}).get("median_s", 0)
        t3x = fs.get("correct_3x_target_s", -1)
        if not bmed or abs(t3x - round(bmed / 3.0, 3)) > 0.002:
            return False, f"Invalid 3x benchmark target formula in {fs_key}: {t3x} vs {bmed}/3"
        for jk, jv in fs.get("parallel_object_builds", {}).items():
            df = jv.get("df")
            tc = jv.get("t_crit_95")
            if df not in T_CRIT_95 or abs(tc - T_CRIT_95[df]) > 0.002:
                return False, f"Invalid Student's t critical value in {fs_key}.{jk}"
        if not fs.get("all_parallel_byte_identical_to_baseline"):
            return False, f"Parallel build byte identity failed in {fs_key}"
    return True, "OK"


def run_cleanroom_repro(repo_root: Path, ref_zcc_sha: str) -> dict:
    cr_dir = Path("/tmp/zcc_katholikotes_cleanroom")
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
        r_mk = subprocess.run(["make", "-j8", "codegen-strict", "all", "STRICT_WARNINGS=1"], cwd=str(cr_dir), capture_output=True, text=True, timeout=240)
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
    ap = argparse.ArgumentParser(description="KATHOLIKOTES Standalone Independent Verifier")
    ap.add_argument("--repo-root", default=".", help="Worktree/repo root")
    ap.add_argument("--evidence-dir", default="evidence/katholikotes_omega", help="Evidence directory")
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

    rec_r = load_json("PROVENANCE_GENERATION_RECONCILIATION.json")
    rem_r = load_json("REMOTE_EVIDENCE_CLOSURE_RECEIPT.json")
    seed_r = load_json("SEED_FORENSICS_REPORT.json")
    par_r = load_json("PARALLEL_BUILD_STATISTICAL_REPORT.json")
    elf_r = load_json("CROSS_HOST_ELF_DIFFERENTIAL.json")
    make_r = load_json("MAKE_SEMANTIC_PARITY.json")
    posix_r = load_json("STDLIB_POSIX_COMPATIBILITY_RECEIPT.json")
    up_r = load_json("UPSTREAM_COMPATIBILITY_REPORT.json")
    win_r = load_json("NATIVE_WINDOWS_EXECUTION_RECEIPT.json")
    arm_r = load_json("ARM64_EXECUTION_RECEIPT.json")
    abi_r = load_json("ABI_SEMANTIC_EQUIVALENCE_REPORT.json")
    ep_r = load_json("VARIED_EPOCH_REPRODUCIBILITY.json")
    norm_r = load_json("ASSEMBLER_NORMALIZATION_AUDIT.json")
    diff_r = load_json("EXPANDED_DIFFERENTIAL_REPORT.json")
    sbom_r = load_json("SBOM.json")
    boot_r = load_json("BOOTSTRAP_PROVENANCE.json")
    ci_r = load_json("HOSTED_CI_RECEIPT.json")
    neg_r = load_json("NEGATIVE_CONTROL_REPORT.json")
    gate_r = load_json("GATE_MATRIX.json")
    term_r = load_json("TERMINAL_ADJUDICATION.json")

    par_ok, par_msg = validate_par_stats(par_r)
    if not par_ok:
        failures.append(f"Benchmark statistical check failed: {par_msg}")

    sbom_ok, sbom_msg = validate_sbom(sbom_r)
    if not sbom_ok:
        failures.append(f"SBOM validation failed: {sbom_msg}")

    # Reject historical July generation substitution
    boot_gen = boot_r.get("generation_id", "")
    boot_ts = boot_r.get("generated_utc", "")
    if "1784295143" in str(boot_gen) or boot_ts.startswith("2026-07"):
        failures.append("Historical July generation substituted into active BOOTSTRAP_PROVENANCE.json")

    # Separate assembly vs executable identity in CROSS_HOST_ELF_DIFFERENTIAL.json
    if (
        not elf_r.get("current_workspace_stage2_stage3", {}).get("stage2_assembly_identical")
        or not elf_r.get("current_workspace_stage2_stage3", {}).get("stage2_linked_executable_identical")
    ):
        failures.append("Assembly identity and linked executable identity not independently established")

    # Prevent adapted upstream source misclassification and missing execution
    sq_pr = up_r.get("sqlite_pristine_upstream", {})
    lua_info = up_r.get("lua_5_4_6", {})
    if sq_pr.get("classification_label") != "PRISTINE_UNMODIFIED_UPSTREAM" or not sq_pr.get("drivers"):
        failures.append("Pristine SQLite provenance or executed driver results missing/misclassified")
    if lua_info.get("classification_label") != "ADAPTED_ZCC_AMALGAMATION" or not lua_info.get("subtests"):
        failures.append("Lua classification or executed subtests missing/misclassified as pristine upstream")

    # Prevent emulated QEMU execution from being labeled native ARM64
    if arm_r.get("local_execution_mode") != "EMULATED_QEMU_AARCH64" or any(
        c.get("execution_mode") != "EMULATED_QEMU_AARCH64" for c in arm_r.get("local_cases", [])
    ):
        failures.append("Local QEMU ARM64 execution improperly labeled as native ARM64")

    # G30 positive vs negative control separation
    if not diff_r.get("positive_controls") or "tab_vs_space_parity" in diff_r.get("negative_boundaries", {}):
        failures.append("Positive control mixed inside negative_boundaries or missing")

    recomputed = {
        "remote_evidence_closure": (
            rem_r.get("verdict") == "PASS"
            and rem_r.get("downloaded_and_recomputed_matches", 0) >= 26
            and rem_r.get("akribeia_35_member_manifest_verified") == 35
            and rem_r.get("owner_only_verified") is True
        ),
        "seed_forensics": (
            seed_r.get("verdict") == "PASS"
            and seed_r.get("all_seed_oracle_pairs_pass") is True
            and 9234 in seed_r.get("preserved_historical_divergences", [])
        ),
        "g19_g20_statistical_parallel": par_ok,
        "g21_cross_host_elf_diff": elf_r.get("verdict") == "PASS",
        "g22_make_semantic_parity": (
            make_r.get("verdict") == "PASS"
            and make_r.get("post_fix_audit", {}).get("rc") == 0
            and make_r.get("post_fix_audit", {}).get("matrix", {}).get("parityPassed") is True
            and make_r.get("post_fix_audit", {}).get("matrix", {}).get("missingBaselineTargets") == []
            and make_r.get("post_fix_audit", {}).get("matrix", {}).get("missingPhonyTargetsUnintended") == []
        ),
        "g23_stdlib_posix_compat": (
            posix_r.get("verdict") == "PASS"
            and posix_r.get("tests", {}).get("test_g23_typedef_compat", {}).get("passed") is True
            and posix_r.get("tests", {}).get("test_g23_typedef_conflict_neg", {}).get("rejected") is True
        ),
        "g28_abi_semantic_eq": abi_r.get("verdict") == "PASS",
        "g29_varied_epoch_repro": (
            ep_r.get("verdict") == "PASS"
            and len({r.get("SOURCE_DATE_EPOCH") for r in ep_r.get("runs", [])}) >= 2
            and all(ep_r.get("cross_epoch_tz_locale_path_identical", {}).values())
        ),
        "g30_expanded_diff_and_norm": (
            diff_r.get("verdict") == "PASS"
            and diff_r.get("total_instruction_cases", 0) >= 25000
            and diff_r.get("failure_count") == 0
            and norm_r.get("verdict") == "PASS"
        ),
        "g31_sbom_cyclonedx": sbom_ok,
        "bootstrap_fixed_point": (
            boot_r.get("fixed_point_zcc2s_eq_zcc3s") is True
            and boot_r.get("verdict") in ("UNKNOWN_ENVIRONMENT_UNQUALIFIED", "EXACT_APPROVED_MATCH")
        ),
        "negative_controls": (
            neg_r.get("verdict") == "PASS"
            and neg_r.get("total_controls", 0) >= 28
            and neg_r.get("rejected_count") == neg_r.get("total_controls")
        ),
    }

    for k, ok in recomputed.items():
        if not ok:
            failures.append(f"Raw receipt gate check failed: {k}")

    q_commit = term_r.get("qualified_commit", "")
    boot_commit = boot_r.get("source_commit", "")
    ci_commit = ci_r.get("qualified_commit", "")
    if not q_commit or q_commit != boot_commit or (ci_commit and ci_commit != q_commit):
        failures.append(f"Commit mismatch: term={q_commit} boot={boot_commit} ci={ci_commit}")

    gates_map = gate_r.get("gates", {})
    if gates_map.get("G22", {}).get("status") == "PASS" and not recomputed["g22_make_semantic_parity"]:
        failures.append("Misleading G22 status: Make parity auditor exited non-zero or failed")
    if gates_map.get("G24", {}).get("status") == "PASS" and lua_info.get("pristine_upstream_lua_files_on_host", 0) == 0:
        failures.append("Misleading G24 status: adapted lua_zcc.c cannot be labeled full pristine upstream PASS")
    if gates_map.get("G26", {}).get("status") == "PASS":
        win_ok = (win_r.get("verdict") == "PASS") or (ci_r.get("windows_verify_ir_suite_24") == "PASS")
        if not win_ok:
            failures.append("Misleading G26 status: Windows verifier 24-case suite did not pass")
    if gates_map.get("G27", {}).get("status") == "PASS" and arm_r.get("hosted_linux_arm64_status") != "PASS" and arm_r.get("hosted_macos_arm64_status") != "PASS":
        failures.append("Misleading G27 status: native ARM64 execution not achieved")

    claimed_verdict = term_r.get("overall_verdict", "")
    if claimed_verdict not in PERMITTED_TERMINAL_VERDICTS:
        failures.append(f"Invalid overall_verdict: {claimed_verdict!r}")
    hosted_status = ci_r.get("hosted_ci_for_qualified_commit", "NOT_EXECUTED")
    is_non_prod_key = bool(sig_detail.get("non_production_key", True))
    if claimed_verdict == "PASS_QUALIFIED":
        external_ok = (
            hosted_status == "PASS"
            and not is_non_prod_key
            and gates_map.get("G33", {}).get("status") == "PASS"
            and gates_map.get("G34", {}).get("status") == "PASS"
        )
        if not external_ok:
            failures.append("Inflated overall_verdict='PASS_QUALIFIED' rejected while G33/G34 remain HOLD")

    cr_res = {"status": "NOT_EXECUTED"}
    if args.cleanroom_repro:
        ws_zcc = repo_root / "zcc"
        ws_sha = sha256_file(ws_zcc) if ws_zcc.is_file() else ""
        cr_res = run_cleanroom_repro(repo_root, ws_sha)
        if cr_res.get("status") != "PASS":
            failures.append(f"Cleanroom reproduction failed: {cr_res}")

    verdict = claimed_verdict if (not failures and claimed_verdict) else "FAIL_QUALIFICATION"
    receipt = {
        "schema": "zkaedi.katholikotes.independent_verification.v1",
        "verified_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "runtime": f"Python {sys.version.split()[0]} on {sys.platform}",
        "sha256sums": sums_detail,
        "leaked_private_keys": leaked_keys,
        "ed25519_verification": sig_detail,
        "historical_tsv_preserved": {"sha256": tsv_sha, "unchanged": tsv_ok},
        "recomputed_gates": recomputed,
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

    print(f"KATHOLIKOTES_VERDICT={verdict} failures={len(failures)} hashed={sums_detail.get('files_hashed', 0)}")
    for fl in failures:
        print("  FAIL:", fl)
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
