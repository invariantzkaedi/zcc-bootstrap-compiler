#!/usr/bin/env python3
"""
ZKAEDI TELEIOSIS R8 SPHRAGIS — Cryptographic Provenance & Cross-Runner Verifier (G54)
Zero ast.Assert invariant: safe under `python -O -B`.
Strictly enforces R8-01..R8-05:
  - Full cryptographic policy pinning (--repo, --signer-workflow, --source-ref,
    --source-digest, --signer-digest, --cert-oidc-issuer, --predicate-type,
    --deny-self-hosted-runners).
  - Pre-reconciliation attestation verification of BOTH Runner A and Runner B (R8-03).
  - Online AND offline (--bundle + --custom-trusted-root) consumer verification
    with all 11 mandatory positive/negative cryptographic controls (R8-05).
NEVER grants G54 PASS to local, unsigned, tampered, wrong-repo, or wrong-commit artifacts.
"""

import ast
import base64
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time

THIS_DIR = pathlib.Path(__file__).resolve().parent
REPO_ROOT = THIS_DIR.parent.parent
EXPECTED_REPO = "invariantzkaedi/zcc-bootstrap-compiler"
EXPECTED_SIGNER_WORKFLOW = f"{EXPECTED_REPO}/.github/workflows/polyaletheia-teleiosis-r8-sphragis.yml"
EXPECTED_SOURCE_REF = "refs/heads/qual/polyaletheia-teleiosis-r6"
EXPECTED_CERT_OIDC_ISSUER = "https://token.actions.githubusercontent.com"
EXPECTED_PREDICATE_TYPE = "https://slsa.dev/provenance/v1"
EXPECTED_PINNING_CLASS = "RECORDED_DYNAMIC_APT_INVENTORY_NOT_IMMUTABLE_CONTAINER"
HEX40_RE = re.compile(r"^[0-9a-f]{40}$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")

DETERMINISTIC_COMPUTATIONAL_FILES = [
    "wsA_zcc2",
    "wsA_zcc3",
    "wsB_zcc2",
    "wsB_zcc3",
    "zcc2.s",
    "zcc3.s",
    "ZCC_TELEIOSIS_R8_COMPUTATIONAL_ARTIFACTS.tar.gz",
]

ALL_EXPECTED_RUNNER_FILES = sorted(
    DETERMINISTIC_COMPUTATIONAL_FILES
    + [
        "R8_QUALIFICATION_RECEIPT.json",
        "TEST_LOGS.txt",
        "TOOLCHAIN_INVENTORY.json",
    ]
)


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def files_byte_identical(path_a: pathlib.Path, path_b: pathlib.Path) -> tuple:
    if not path_a.is_file() or not path_b.is_file():
        return False, "missing_file"
    sa = path_a.stat().st_size
    sb = path_b.stat().st_size
    if sa != sb:
        return False, f"size_mismatch:{sa}!={sb}"
    offset = 0
    with path_a.open("rb") as fa, path_b.open("rb") as fb:
        while True:
            ca = fa.read(1 << 20)
            cb = fb.read(1 << 20)
            if ca != cb:
                for idx, (ba, bb) in enumerate(zip(ca, cb)):
                    if ba != bb:
                        return False, f"byte_diff_at:{offset + idx}"
                return False, f"byte_diff_near:{offset}"
            if not ca:
                break
            offset += len(ca)
    return True, "identical"


def check_zero_ast_assert(py_path: pathlib.Path) -> int:
    tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
    return sum(1 for node in ast.walk(tree) if isinstance(node, ast.Assert))


def verify_sha256sums_dir(directory: pathlib.Path) -> tuple:
    sums_path = directory / "SHA256SUMS"
    if not sums_path.is_file():
        return False, [f"Missing SHA256SUMS in {directory}"]
    entries = {}
    errors = []
    for raw_line in sums_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) < 2 or not HEX64_RE.match(parts[0]):
            errors.append(f"Malformed SHA256SUMS line: {raw_line}")
            continue
        fname = line[len(parts[0]):].strip()
        if fname.startswith("*"):
            fname = fname[1:]
        entries[fname] = parts[0]
    for req in ALL_EXPECTED_RUNNER_FILES:
        fp = directory / req
        if not fp.is_file():
            errors.append(f"Missing required runner file: {req}")
            continue
        if req not in entries:
            errors.append(f"Missing SHA256SUMS entry: {req}")
            continue
        actual = sha256_file(fp)
        if actual != entries[req]:
            errors.append(f"SHA256 mismatch for {req}: expected={entries[req]} actual={actual}")
    return (len(errors) == 0), errors


def verify_workflow_pins(yml_path: pathlib.Path) -> dict:
    errors = []
    if not yml_path.is_file():
        return {"workflow_verdict": "FAIL", "errors": [f"Missing workflow: {yml_path.name}"]}
    raw = yml_path.read_bytes()
    if b"\r\n" in raw:
        errors.append(f"{yml_path.name} contains CRLF line endings")
    txt = raw.decode("utf-8", errors="replace")
    uses = re.findall(r"uses:\s*([^\s#]+)", txt)
    if not uses:
        errors.append("No uses: action references found")
    for ref in uses:
        if "@" not in ref:
            errors.append(f"Unpinned action ref: {ref}")
            continue
        _, pin = ref.rsplit("@", 1)
        if not HEX40_RE.match(pin):
            errors.append(f"Mutable non-SHA action pin rejected: {ref}")
    if "actions/attest-build-provenance@4d101475d8b20a2381f78447822ac1eab6504dd8" not in txt:
        errors.append("Missing SHA-pinned actions/attest-build-provenance")
    if "attestations: write" not in txt or "id-token: write" not in txt:
        errors.append("Missing required OIDC/attestation write permissions")
    if "inputs.candidate_ref" in txt:
        errors.append("Mutable inputs.candidate_ref override is prohibited by R8-01")
    if "ZCC_TELEIOSIS_R8_COMPUTATIONAL_ARTIFACTS.tar.gz" not in txt:
        errors.append("Missing separated deterministic archive ZCC_TELEIOSIS_R8_COMPUTATIONAL_ARTIFACTS.tar.gz (R8-04)")
    if "--verify-runner-pair" not in txt:
        errors.append("Missing cross-runner pre-reconciliation attestation gate --verify-runner-pair (R8-03)")
    return {
        "workflow_verdict": "PASS" if not errors else "FAIL",
        "action_refs_checked": len(uses),
        "errors": errors,
    }


def verify_cryptographic_attestation(
    subject_path: pathlib.Path,
    expected_source_digest: str,
    expected_signer_digest: str,
    repo: str = EXPECTED_REPO,
    signer_workflow: str = EXPECTED_SIGNER_WORKFLOW,
    source_ref: str = EXPECTED_SOURCE_REF,
    cert_oidc_issuer: str = EXPECTED_CERT_OIDC_ISSUER,
    predicate_type: str = EXPECTED_PREDICATE_TYPE,
    deny_self_hosted_runners: bool = True,
    bundle_path: pathlib.Path | None = None,
    custom_trusted_root: pathlib.Path | None = None,
    retries: int = 1,
    retry_delay_sec: int = 10,
) -> dict:
    if not subject_path.is_file():
        return {"provenance_verdict": "FAIL", "reason": f"Missing subject file: {subject_path}"}
    if not expected_source_digest or not HEX40_RE.match(expected_source_digest):
        return {"provenance_verdict": "FAIL_INVALID_EXPECTED_SOURCE_DIGEST", "expected_source_digest": expected_source_digest}
    if not expected_signer_digest or not HEX40_RE.match(expected_signer_digest):
        return {"provenance_verdict": "FAIL_INVALID_EXPECTED_SIGNER_DIGEST", "expected_signer_digest": expected_signer_digest}
    if not shutil.which("gh"):
        return {"provenance_verdict": "HOLD_NO_GH_CLI", "reason": "gh CLI not available for Sigstore/OIDC verification"}
    if bundle_path is not None and not bundle_path.is_file():
        return {"provenance_verdict": "FAIL_MISSING_BUNDLE", "bundle": str(bundle_path)}
    if custom_trusted_root is not None and not custom_trusted_root.is_file():
        return {"provenance_verdict": "FAIL_MISSING_TRUSTED_ROOT", "trusted_root": str(custom_trusted_root)}

    cmd = [
        "gh", "attestation", "verify", str(subject_path),
        "--repo", repo,
        "--signer-workflow", signer_workflow,
        "--source-ref", source_ref,
        "--source-digest", expected_source_digest,
        "--signer-digest", expected_signer_digest,
        "--cert-oidc-issuer", cert_oidc_issuer,
        "--predicate-type", predicate_type,
        "--format", "json",
    ]
    if deny_self_hosted_runners:
        cmd.append("--deny-self-hosted-runners")
    if bundle_path is not None:
        cmd.extend(["--bundle", str(bundle_path)])
    if custom_trusted_root is not None:
        cmd.extend(["--custom-trusted-root", str(custom_trusted_root)])

    attempts = max(1, int(retries))
    proc = None
    for attempt in range(1, attempts + 1):
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
        if proc.returncode == 0:
            break
        if attempt < attempts:
            time.sleep(retry_delay_sec)

    if proc is None or proc.returncode != 0:
        return {
            "provenance_verdict": "FAIL_UNATTESTED_OR_MISMATCHED",
            "subject": subject_path.name,
            "subject_sha256": sha256_file(subject_path),
            "rc": proc.returncode if proc is not None else -1,
            "attempts": attempts,
            "stderr": (proc.stderr.strip()[:1000] if proc is not None else ""),
        }
    try:
        parsed = json.loads(proc.stdout)
    except Exception as exc:
        return {"provenance_verdict": "FAIL_MALFORMED_ATTESTATION_OUTPUT", "error": str(exc)}
    return {
        "provenance_verdict": "PASS_CRYPTOGRAPHICALLY_ATTESTED",
        "subject": subject_path.name,
        "subject_sha256": sha256_file(subject_path),
        "mode": "offline_bundle" if bundle_path is not None else "online_github_api",
        "repo": repo,
        "signer_workflow": signer_workflow,
        "source_ref": source_ref,
        "source_digest": expected_source_digest,
        "signer_digest": expected_signer_digest,
        "cert_oidc_issuer": cert_oidc_issuer,
        "predicate_type": predicate_type,
        "deny_self_hosted_runners": deny_self_hosted_runners,
        "attestation_count": len(parsed) if isinstance(parsed, list) else 1,
        "attestations": parsed,
    }


def verify_runner_pair(
    runner_a_dir: pathlib.Path,
    runner_b_dir: pathlib.Path,
    expected_source_digest: str,
    expected_signer_digest: str,
    out_path: pathlib.Path | None = None,
    skip_attestation: bool = False,
    retries: int = 4,
    retry_delay_sec: int = 10,
) -> tuple:
    ok_sums_a, errs_a = verify_sha256sums_dir(runner_a_dir)
    ok_sums_b, errs_b = verify_sha256sums_dir(runner_b_dir)

    attest_subjects = [
        "wsA_zcc2",
        "zcc2.s",
        "ZCC_TELEIOSIS_R8_COMPUTATIONAL_ARTIFACTS.tar.gz",
        "R8_QUALIFICATION_RECEIPT.json",
    ]
    att_a = {}
    att_b = {}
    attestations_passed = False

    if ok_sums_a and ok_sums_b and not skip_attestation:
        for subj in attest_subjects:
            ra = verify_cryptographic_attestation(
                runner_a_dir / subj,
                expected_source_digest=expected_source_digest,
                expected_signer_digest=expected_signer_digest,
                retries=retries,
                retry_delay_sec=retry_delay_sec,
            )
            rb = verify_cryptographic_attestation(
                runner_b_dir / subj,
                expected_source_digest=expected_source_digest,
                expected_signer_digest=expected_signer_digest,
                retries=retries,
                retry_delay_sec=retry_delay_sec,
            )
            att_a[subj] = {k: v for k, v in ra.items() if k != "attestations"}
            att_b[subj] = {k: v for k, v in rb.items() if k != "attestations"}
        attestations_passed = (
            all(v.get("provenance_verdict") == "PASS_CRYPTOGRAPHICALLY_ATTESTED" for v in att_a.values())
            and all(v.get("provenance_verdict") == "PASS_CRYPTOGRAPHICALLY_ATTESTED" for v in att_b.values())
        )
    elif skip_attestation:
        att_a = {"mode": "SKIPPED_LOCAL_COMPARISON_ONLY"}
        att_b = {"mode": "SKIPPED_LOCAL_COMPARISON_ONLY"}
        attestations_passed = False

    ta = json.loads((runner_a_dir / "TOOLCHAIN_INVENTORY.json").read_text(encoding="utf-8")) if (runner_a_dir / "TOOLCHAIN_INVENTORY.json").is_file() else {}
    tb = json.loads((runner_b_dir / "TOOLCHAIN_INVENTORY.json").read_text(encoding="utf-8")) if (runner_b_dir / "TOOLCHAIN_INVENTORY.json").is_file() else {}

    cross_cmp = {}
    within_a = {}
    within_b = {}
    elf_hashes_a = {}
    elf_hashes_b = {}
    comp_all_identical = False

    # R8-03 invariant: when attestations are enabled, NEVER accept comparison unless both runners' attestations passed
    can_compare = (ok_sums_a and ok_sums_b and (skip_attestation or attestations_passed))
    if can_compare:
        for fn in DETERMINISTIC_COMPUTATIONAL_FILES:
            eq, detail = files_byte_identical(runner_a_dir / fn, runner_b_dir / fn)
            cross_cmp[fn] = {"identical": eq, "detail": detail}
        for elf in ("wsA_zcc2", "wsA_zcc3", "wsB_zcc2", "wsB_zcc3"):
            elf_hashes_a[elf] = sha256_file(runner_a_dir / elf)
            elf_hashes_b[elf] = sha256_file(runner_b_dir / elf)
            within_a[elf] = files_byte_identical(runner_a_dir / "wsA_zcc2", runner_a_dir / elf)[0]
            within_b[elf] = files_byte_identical(runner_b_dir / "wsA_zcc2", runner_b_dir / elf)[0]
        within_a["zcc2.s==zcc3.s"] = files_byte_identical(runner_a_dir / "zcc2.s", runner_a_dir / "zcc3.s")[0]
        within_b["zcc2.s==zcc3.s"] = files_byte_identical(runner_b_dir / "zcc2.s", runner_b_dir / "zcc3.s")[0]
        comp_all_identical = (
            all(v["identical"] for v in cross_cmp.values())
            and all(within_a.values())
            and all(within_b.values())
        )

    passed = (ok_sums_a and ok_sums_b and comp_all_identical and (True if skip_attestation else attestations_passed))
    if not ok_sums_a or not ok_sums_b:
        verdict = "FAIL_MISSING_OR_CORRUPT_RUNNER_FILES"
    elif not skip_attestation and not attestations_passed:
        verdict = "FAIL_PRE_RECONCILIATION_ATTESTATION_FAILED"
    elif not comp_all_identical:
        verdict = "DIVERGENCE_DETECTED_PRESERVED"
    elif skip_attestation:
        verdict = "PASS_LOCAL_BYTE_IDENTITY_UNATTESTED"
    else:
        verdict = "PASS_ATTESTED_CROSS_RUNNER_WHOLE_ELF_IDENTICAL"

    rec = {
        "schema": "polyaletheia.teleiosis.r8_cross_runner_reconciliation.v2",
        "governing_rule_version": "1.0.0",
        "commit_sha": expected_source_digest,
        "signer_digest": expected_signer_digest,
        "runner_a_sha256sums_ok": ok_sums_a,
        "runner_a_errors": errs_a,
        "runner_b_sha256sums_ok": ok_sums_b,
        "runner_b_errors": errs_b,
        "runner_a_attestations_verified": att_a,
        "runner_b_attestations_verified": att_b,
        "both_runners_attested_before_compare": attestations_passed,
        "environment_pinning_class": EXPECTED_PINNING_CLASS,
        "toolchains_recorded_identical": (
            ta.get("dpkg_packages") == tb.get("dpkg_packages")
            and ta.get("gcc") == tb.get("gcc")
            and ta.get("as") == tb.get("as")
        ),
        "runner_a_toolchain": ta,
        "runner_b_toolchain": tb,
        "runner_a_elf_sha256s": elf_hashes_a,
        "runner_b_elf_sha256s": elf_hashes_b,
        "runner_a_tarball_sha256": sha256_file(runner_a_dir / "ZCC_TELEIOSIS_R8_COMPUTATIONAL_ARTIFACTS.tar.gz") if (runner_a_dir / "ZCC_TELEIOSIS_R8_COMPUTATIONAL_ARTIFACTS.tar.gz").is_file() else None,
        "runner_b_tarball_sha256": sha256_file(runner_b_dir / "ZCC_TELEIOSIS_R8_COMPUTATIONAL_ARTIFACTS.tar.gz") if (runner_b_dir / "ZCC_TELEIOSIS_R8_COMPUTATIONAL_ARTIFACTS.tar.gz").is_file() else None,
        "runner_a_asm_sha256": sha256_file(runner_a_dir / "zcc2.s") if (runner_a_dir / "zcc2.s").is_file() else None,
        "runner_b_asm_sha256": sha256_file(runner_b_dir / "zcc2.s") if (runner_b_dir / "zcc2.s").is_file() else None,
        "within_runner_a_identity": within_a,
        "within_runner_b_identity": within_b,
        "cross_runner_byte_comparisons": cross_cmp,
        "verdict": verdict,
    }
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
    return passed, rec


def _tamper_bundle_signatures(src_bundle: pathlib.Path, dst_bundle: pathlib.Path) -> tuple:
    lines = src_bundle.read_text(encoding="utf-8").splitlines()
    mutated_lines = []
    mutated_count = 0
    for raw in lines:
        if not raw.strip():
            continue
        obj = json.loads(raw)
        modified = False
        dsse = obj.get("dsseEnvelope")
        if isinstance(dsse, dict) and isinstance(dsse.get("signatures"), list) and dsse["signatures"]:
            sig_obj = dsse["signatures"][0]
            sig_b64 = sig_obj.get("sig", "")
            raw_sig = bytearray(base64.b64decode(sig_b64))
            if raw_sig:
                raw_sig[0] ^= 0x01
                sig_obj["sig"] = base64.b64encode(bytes(raw_sig)).decode("ascii")
                modified = True
        msg_sig = obj.get("messageSignature")
        if not modified and isinstance(msg_sig, dict) and isinstance(msg_sig.get("signature"), str):
            raw_sig = bytearray(base64.b64decode(msg_sig["signature"]))
            if raw_sig:
                raw_sig[0] ^= 0x01
                msg_sig["signature"] = base64.b64encode(bytes(raw_sig)).decode("ascii")
                modified = True
        if modified:
            mutated_count += 1
        mutated_lines.append(json.dumps(obj))
    if mutated_count == 0 or mutated_count != len(mutated_lines):
        return False, f"unexpected_signature_fields:mutated={mutated_count},total={len(mutated_lines)}"
    dst_bundle.write_text("\n".join(mutated_lines) + "\n", encoding="utf-8")
    return True, f"mutated_{mutated_count}_bundle_lines"


def run_consumer_verification_suite(
    artifact: pathlib.Path,
    bundle: pathlib.Path,
    trusted_root: pathlib.Path,
    elf: pathlib.Path,
    elf_bundle: pathlib.Path,
    reconciliation: pathlib.Path,
    reconciliation_bundle: pathlib.Path,
    runner_a_dir: pathlib.Path,
    runner_b_dir: pathlib.Path,
    expected_commit: str,
    out_path: pathlib.Path | None = None,
) -> tuple:
    controls = []

    def strip_attest(r: dict) -> dict:
        return {k: v for k, v in r.items() if k != "attestations"}

    # C01: Positive Online Strict Policy (tarball + ELF + reconciliation)
    c01_tar = verify_cryptographic_attestation(artifact, expected_commit, expected_commit)
    c01_elf = verify_cryptographic_attestation(elf, expected_commit, expected_commit)
    c01_rec = verify_cryptographic_attestation(reconciliation, expected_commit, expected_commit)
    c01_ok = (
        c01_tar.get("provenance_verdict") == "PASS_CRYPTOGRAPHICALLY_ATTESTED"
        and c01_elf.get("provenance_verdict") == "PASS_CRYPTOGRAPHICALLY_ATTESTED"
        and c01_rec.get("provenance_verdict") == "PASS_CRYPTOGRAPHICALLY_ATTESTED"
    )
    controls.append({
        "id": "C01_POS_ONLINE_STRICT",
        "expected": "PASS",
        "passed": c01_ok,
        "detail": {"tarball": strip_attest(c01_tar), "elf": strip_attest(c01_elf), "reconciliation": strip_attest(c01_rec)},
    })

    # C02: Positive Offline Strict Policy (--bundle + --custom-trusted-root)
    c02_tar = verify_cryptographic_attestation(artifact, expected_commit, expected_commit, bundle_path=bundle, custom_trusted_root=trusted_root)
    c02_elf = verify_cryptographic_attestation(elf, expected_commit, expected_commit, bundle_path=elf_bundle, custom_trusted_root=trusted_root)
    c02_rec = verify_cryptographic_attestation(reconciliation, expected_commit, expected_commit, bundle_path=reconciliation_bundle, custom_trusted_root=trusted_root)
    c02_ok = (
        c02_tar.get("provenance_verdict") == "PASS_CRYPTOGRAPHICALLY_ATTESTED"
        and c02_elf.get("provenance_verdict") == "PASS_CRYPTOGRAPHICALLY_ATTESTED"
        and c02_rec.get("provenance_verdict") == "PASS_CRYPTOGRAPHICALLY_ATTESTED"
    )
    controls.append({
        "id": "C02_POS_OFFLINE_BUNDLE_TRUSTED_ROOT",
        "expected": "PASS",
        "passed": c02_ok,
        "detail": {"tarball": strip_attest(c02_tar), "elf": strip_attest(c02_elf), "reconciliation": strip_attest(c02_rec)},
    })

    with tempfile.TemporaryDirectory(prefix="r8_suite_nc_") as td:
        tp = pathlib.Path(td)

        # C03: Negative Control — 1-byte modified tarball
        bad_art = tp / "tampered_artifact.tar.gz"
        raw_art = bytearray(artifact.read_bytes())
        raw_art[0] ^= 0x01
        bad_art.write_bytes(bytes(raw_art))
        c03 = verify_cryptographic_attestation(bad_art, expected_commit, expected_commit, bundle_path=bundle, custom_trusted_root=trusted_root)
        controls.append({
            "id": "C03_NC_1BYTE_MODIFIED_ARTIFACT",
            "expected": "REJECT",
            "passed": c03.get("provenance_verdict") == "FAIL_UNATTESTED_OR_MISMATCHED",
            "detail": strip_attest(c03),
        })

        # C04: Negative Control — 1-byte modified bundle signature
        bad_bundle = tp / "tampered_bundle.jsonl"
        mut_ok, mut_msg = _tamper_bundle_signatures(bundle, bad_bundle)
        if mut_ok:
            c04 = verify_cryptographic_attestation(artifact, expected_commit, expected_commit, bundle_path=bad_bundle, custom_trusted_root=trusted_root)
            c04_passed = (c04.get("provenance_verdict") == "FAIL_UNATTESTED_OR_MISMATCHED")
            c04_detail = {"mutation": mut_msg, "verify": strip_attest(c04)}
        else:
            c04_passed = False
            c04_detail = {"mutation": mut_msg}
        controls.append({
            "id": "C04_NC_1BYTE_MODIFIED_BUNDLE_SIG",
            "expected": "REJECT",
            "passed": c04_passed,
            "detail": c04_detail,
        })

        # C05: Negative Control — wrong --repo
        c05 = verify_cryptographic_attestation(
            artifact, expected_commit, expected_commit,
            repo="invariantzkaedi/wrong-repo-control",
            bundle_path=bundle, custom_trusted_root=trusted_root,
        )
        controls.append({
            "id": "C05_NC_WRONG_REPO",
            "expected": "REJECT",
            "passed": c05.get("provenance_verdict") == "FAIL_UNATTESTED_OR_MISMATCHED",
            "detail": strip_attest(c05),
        })

        # C06: Negative Control — wrong --source-digest
        c06 = verify_cryptographic_attestation(
            artifact, "0" * 40, expected_commit,
            bundle_path=bundle, custom_trusted_root=trusted_root,
        )
        controls.append({
            "id": "C06_NC_WRONG_SOURCE_DIGEST",
            "expected": "REJECT",
            "passed": c06.get("provenance_verdict") == "FAIL_UNATTESTED_OR_MISMATCHED",
            "detail": strip_attest(c06),
        })

        # C07: Negative Control — wrong --signer-workflow
        c07 = verify_cryptographic_attestation(
            artifact, expected_commit, expected_commit,
            signer_workflow=f"{EXPECTED_REPO}/.github/workflows/wrong-workflow.yml",
            bundle_path=bundle, custom_trusted_root=trusted_root,
        )
        controls.append({
            "id": "C07_NC_WRONG_SIGNER_WORKFLOW",
            "expected": "REJECT",
            "passed": c07.get("provenance_verdict") == "FAIL_UNATTESTED_OR_MISMATCHED",
            "detail": strip_attest(c07),
        })

        # C08: Negative Control — wrong --signer-digest
        c08 = verify_cryptographic_attestation(
            artifact, expected_commit, "0" * 40,
            bundle_path=bundle, custom_trusted_root=trusted_root,
        )
        controls.append({
            "id": "C08_NC_WRONG_SIGNER_DIGEST",
            "expected": "REJECT",
            "passed": c08.get("provenance_verdict") == "FAIL_UNATTESTED_OR_MISMATCHED",
            "detail": strip_attest(c08),
        })

        # C09: Negative Control — wrong --predicate-type
        c09 = verify_cryptographic_attestation(
            artifact, expected_commit, expected_commit,
            predicate_type="https://example.invalid/not-slsa/v1",
            bundle_path=bundle, custom_trusted_root=trusted_root,
        )
        controls.append({
            "id": "C09_NC_WRONG_PREDICATE_TYPE",
            "expected": "REJECT",
            "passed": c09.get("provenance_verdict") == "FAIL_UNATTESTED_OR_MISMATCHED",
            "detail": strip_attest(c09),
        })

        # C10: Negative Control — synthetic unsigned / altered reconciliation receipt
        fake_rec = tp / "UNSIGNED_CROSS_RUNNER_RECONCILIATION.json"
        rec_obj = json.loads(reconciliation.read_text(encoding="utf-8"))
        rec_obj["tamper_control"] = "C10_UNSIGNED_RECONCILIATION"
        fake_rec.write_text(json.dumps(rec_obj, indent=2) + "\n", encoding="utf-8")
        c10_on = verify_cryptographic_attestation(fake_rec, expected_commit, expected_commit)
        c10_off = verify_cryptographic_attestation(fake_rec, expected_commit, expected_commit, bundle_path=reconciliation_bundle, custom_trusted_root=trusted_root)
        controls.append({
            "id": "C10_NC_UNSIGNED_RECONCILIATION",
            "expected": "REJECT",
            "passed": (
                c10_on.get("provenance_verdict") == "FAIL_UNATTESTED_OR_MISMATCHED"
                and c10_off.get("provenance_verdict") == "FAIL_UNATTESTED_OR_MISMATCHED"
            ),
            "detail": {"online": strip_attest(c10_on), "offline": strip_attest(c10_off)},
        })

        # C11: Negative Control — missing runner artifact AND 1-byte cross-runner mismatch
        ra_tmp = tp / "ra"
        rb_tmp = tp / "rb"
        shutil.copytree(runner_a_dir, ra_tmp)
        shutil.copytree(runner_b_dir, rb_tmp)
        (rb_tmp / "wsA_zcc2").unlink()
        ok_miss, rec_miss = verify_runner_pair(ra_tmp, rb_tmp, expected_commit, expected_commit, skip_attestation=True)

        shutil.copy2(ra_tmp / "wsA_zcc2", rb_tmp / "wsA_zcc2")
        mut_elf = bytearray((rb_tmp / "wsA_zcc2").read_bytes())
        mut_elf[128] ^= 0x01
        (rb_tmp / "wsA_zcc2").write_bytes(bytes(mut_elf))
        new_sums = "\n".join(f"{sha256_file(rb_tmp / fn)}  {fn}" for fn in ALL_EXPECTED_RUNNER_FILES) + "\n"
        (rb_tmp / "SHA256SUMS").write_text(new_sums, encoding="utf-8")
        ok_diff, rec_diff = verify_runner_pair(ra_tmp, rb_tmp, expected_commit, expected_commit, skip_attestation=True)

        controls.append({
            "id": "C11_NC_MISSING_OR_MISMATCHED_RUNNER",
            "expected": "REJECT",
            "passed": (not ok_miss and rec_miss["verdict"] == "FAIL_MISSING_OR_CORRUPT_RUNNER_FILES" and not ok_diff and rec_diff["verdict"] == "DIVERGENCE_DETECTED_PRESERVED"),
            "detail": {"missing_verdict": rec_miss["verdict"], "mismatch_verdict": rec_diff["verdict"]},
        })

    all_passed = (len(controls) == 11 and all(c["passed"] for c in controls))
    suite_report = {
        "schema": "polyaletheia.teleiosis.r8_consumer_verification_receipt.v1",
        "governing_rule_version": "1.0.0",
        "expected_commit_sha": expected_commit,
        "artifact_sha256": sha256_file(artifact),
        "elf_sha256": sha256_file(elf),
        "reconciliation_sha256": sha256_file(reconciliation),
        "controls_total": len(controls),
        "controls_passed": sum(1 for c in controls if c["passed"]),
        "verdict": "PASS_ALL_11_CRYPTOGRAPHIC_CONTROLS" if all_passed else "FAIL_CONTROL_DEFECT",
        "controls": controls,
    }
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(suite_report, indent=2) + "\n", encoding="utf-8")
    return all_passed, suite_report


def run_selftest() -> int:
    controls = []
    dummy_sha = "70645fff9d0cb590a222fc3dccb2acba5aaf0ace"

    # C1: Zero ast.Assert in R8 Python scripts
    n1 = check_zero_ast_assert(THIS_DIR / "verify_r8_sphragis_provenance.py")
    n2 = check_zero_ast_assert(THIS_DIR / "run_r8_sphragis_qualification.py")
    controls.append(("C1_ZERO_AST_ASSERT", n1 == 0 and n2 == 0, [f"verify={n1}, runner={n2}"]))

    # C2: Workflow SHA-pin validation PASS on real template
    wf_res = verify_workflow_pins(THIS_DIR / "polyaletheia-teleiosis-r8-sphragis.yml")
    controls.append(("C2_WORKFLOW_SHA_PINS_PASS", wf_res["workflow_verdict"] == "PASS", wf_res["errors"]))

    with tempfile.TemporaryDirectory(prefix="r8_st_") as td:
        tp = pathlib.Path(td)
        # C3: Mutable @v4 action tag rejected
        bad_wf = tp / "bad_wf.yml"
        bad_wf.write_text(
            (THIS_DIR / "polyaletheia-teleiosis-r8-sphragis.yml").read_text(encoding="utf-8").replace("3d3c42e5aac5ba805825da76410c181273ba90b1", "v4"),
            encoding="utf-8",
        )
        bad_res = verify_workflow_pins(bad_wf)
        controls.append(("C3_NC_MUTABLE_WORKFLOW_TAG_REJECTED", bad_res["workflow_verdict"] == "FAIL", bad_res["errors"]))

        # C4: Unsigned synthetic tarball MUST be rejected fail-closed by gh attestation verify
        fake_art = tp / "fake_unsigned_artifact.tar.gz"
        fake_art.write_bytes(b"ZKAEDI_UNSIGNED_NEGATIVE_CONTROL_V1")
        att_res = verify_cryptographic_attestation(fake_art, dummy_sha, dummy_sha)
        controls.append((
            "C4_NC_UNSIGNED_ARTIFACT_REJECTED",
            att_res["provenance_verdict"] == "FAIL_UNATTESTED_OR_MISMATCHED",
            [att_res.get("provenance_verdict"), att_res.get("stderr", "")[:160]],
        ))

        # C5: Mutable candidate_ref workflow input MUST be rejected
        bad_ref_wf = tp / "bad_ref_wf.yml"
        bad_ref_wf.write_text(
            (THIS_DIR / "polyaletheia-teleiosis-r8-sphragis.yml").read_text(encoding="utf-8") + "\n# inputs.candidate_ref\n",
            encoding="utf-8",
        )
        bad_ref_res = verify_workflow_pins(bad_ref_wf)
        controls.append(("C5_NC_MUTABLE_CANDIDATE_REF_REJECTED", bad_ref_res["workflow_verdict"] == "FAIL", bad_ref_res["errors"]))

        # C6: Empty/missing runner pair MUST fail closed
        empty_a, empty_b = tp / "empty_a", tp / "empty_b"
        empty_a.mkdir()
        empty_b.mkdir()
        ok_pair, rec_pair = verify_runner_pair(empty_a, empty_b, dummy_sha, dummy_sha, skip_attestation=False)
        controls.append(("C6_NC_MISSING_RUNNER_PAIR_REJECTED", (not ok_pair and rec_pair["verdict"] == "FAIL_MISSING_OR_CORRUPT_RUNNER_FILES"), [rec_pair["verdict"]]))

    all_ok = all(ok for _, ok, _ in controls)
    print(json.dumps({
        "selftest_verdict": "PASS" if all_ok else "FAIL",
        "controls": [{"name": n, "passed": ok, "detail": d} for n, ok, d in controls],
    }, indent=2))
    return 0 if all_ok else 1


def _arg_val(flag: str) -> str | None:
    if flag in sys.argv:
        idx = sys.argv.index(flag)
        if idx + 1 < len(sys.argv):
            return sys.argv[idx + 1]
    return None


def main() -> int:
    if "--selftest" in sys.argv:
        return run_selftest()
    if "--verify-workflow" in sys.argv:
        res = verify_workflow_pins(THIS_DIR / "polyaletheia-teleiosis-r8-sphragis.yml")
        print(json.dumps(res, indent=2))
        return 0 if res["workflow_verdict"] == "PASS" else 1
    if "--verify-runner-pair" in sys.argv:
        ra = _arg_val("--runner-a-dir")
        rb = _arg_val("--runner-b-dir")
        sd = _arg_val("--expected-source-digest")
        sg = _arg_val("--expected-signer-digest")
        out = _arg_val("--out")
        if not (ra and rb and sd and sg):
            print(json.dumps({"verdict": "FAIL", "reason": "Missing --runner-a-dir, --runner-b-dir, --expected-source-digest, or --expected-signer-digest"}))
            return 1
        passed, rec = verify_runner_pair(
            pathlib.Path(ra), pathlib.Path(rb), sd, sg,
            out_path=pathlib.Path(out) if out else None,
            skip_attestation=("--skip-attestation" in sys.argv),
        )
        print(json.dumps(rec, indent=2))
        return 0 if passed else 1
    if "--verify-suite" in sys.argv:
        req = {
            "artifact": _arg_val("--artifact"),
            "bundle": _arg_val("--bundle"),
            "trusted_root": _arg_val("--trusted-root"),
            "elf": _arg_val("--elf"),
            "elf_bundle": _arg_val("--elf-bundle"),
            "reconciliation": _arg_val("--reconciliation"),
            "reconciliation_bundle": _arg_val("--reconciliation-bundle"),
            "runner_a_dir": _arg_val("--runner-a-dir"),
            "runner_b_dir": _arg_val("--runner-b-dir"),
            "expected_commit": _arg_val("--expected-commit"),
        }
        missing = [k for k, v in req.items() if not v]
        if missing:
            print(json.dumps({"verdict": "FAIL", "missing_args": missing}))
            return 1
        out = _arg_val("--out")
        passed, rep = run_consumer_verification_suite(
            artifact=pathlib.Path(req["artifact"]),
            bundle=pathlib.Path(req["bundle"]),
            trusted_root=pathlib.Path(req["trusted_root"]),
            elf=pathlib.Path(req["elf"]),
            elf_bundle=pathlib.Path(req["elf_bundle"]),
            reconciliation=pathlib.Path(req["reconciliation"]),
            reconciliation_bundle=pathlib.Path(req["reconciliation_bundle"]),
            runner_a_dir=pathlib.Path(req["runner_a_dir"]),
            runner_b_dir=pathlib.Path(req["runner_b_dir"]),
            expected_commit=req["expected_commit"],
            out_path=pathlib.Path(out) if out else None,
        )
        print(json.dumps(rep, indent=2))
        return 0 if passed else 1
    if "--verify-subject" in sys.argv:
        subj = _arg_val("--verify-subject")
        sd = _arg_val("--source-digest")
        sg = _arg_val("--signer-digest")
        bundle = _arg_val("--bundle")
        tr = _arg_val("--custom-trusted-root")
        if not (subj and sd and sg):
            print(json.dumps({"provenance_verdict": "FAIL", "reason": "Requires --verify-subject, --source-digest, and --signer-digest"}))
            return 1
        res = verify_cryptographic_attestation(
            pathlib.Path(subj),
            expected_source_digest=sd,
            expected_signer_digest=sg,
            bundle_path=pathlib.Path(bundle) if bundle else None,
            custom_trusted_root=pathlib.Path(tr) if tr else None,
        )
        print(json.dumps(res, indent=2))
        return 0 if res["provenance_verdict"] == "PASS_CRYPTOGRAPHICALLY_ATTESTED" else 1
    print(json.dumps({"status": "G54_HOLD_AWAITING_HOSTED_ATTESTATION_EXECUTION"}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
