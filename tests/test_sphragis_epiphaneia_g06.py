#!/usr/bin/env python3
"""
ZKAEDI SPHRAGIS OMEGA IV (EPIPHANEIA G06) — Direct Hosted Verification,
Authoritative Manifest Subject Binding, Trust Policy Requirements, and Repo URI
Adversarial Controls (`EP-01`..`EP-05`).

Zero bare `assert` statements (`python -O -B` safe).
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = REPO_ROOT / "tools"
TESTS_DIR = REPO_ROOT / "tests"
for p in (REPO_ROOT, TOOLS_DIR, TESTS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import sphragis_hosted_attestation_adapter as hosted_adapter
import sphragis_independent_verify as verifier
import test_sphragis_authentikos as auth_fixtures
import test_sphragis_epiphaneia as ep_fixtures


def _write_gh_cli_shim(
    shim_dir: Path,
    *,
    repo_uri: str = f"https://github.com/{auth_fixtures.REPO_NAME}",
    commit: str = auth_fixtures.COMMIT_A,
    workflow_ref: str = f"{ep_fixtures.WORKFLOW_REF}@refs/heads/main",
    exit_code: int = 0,
    corrupt_manifest_digest: bool = False,
) -> Path:
    """Write a cross-platform Python shim acting as a controlled offline `gh` CLI."""
    shim_py = shim_dir / "fake_gh_impl.py"
    shim_py.write_text(
        f'''import hashlib, json, sys
from pathlib import Path

if {exit_code} != 0:
    sys.stderr.write("simulated gh attestation verify failure\\n")
    raise SystemExit({exit_code})

# argv: gh attestation verify <subject_path> ...
sub_path = Path(sys.argv[3])
sub_hex = hashlib.sha256(sub_path.read_bytes()).hexdigest()
if {corrupt_manifest_digest} and sub_path.name == "manifest.json":
    sub_hex = ("0" if sub_hex[0] != "0" else "1") + sub_hex[1:]

records = [{{
    "verificationResult": {{
        "signature": {{
            "certificate": {{
                "issuer": "https://token.actions.githubusercontent.com",
                "subjectAlternativeName": "https://github.com/{workflow_ref}",
                "buildSignerURI": "https://github.com/{workflow_ref}",
                "sourceRepositoryURI": "{repo_uri}",
                "sourceRepositoryDigest": "{commit}",
            }}
        }},
        "statement": {{
            "_type": "https://in-toto.io/Statement/v1",
            "predicateType": "https://slsa.dev/provenance/v1",
            "subject": [{{"name": sub_path.name, "digest": {{"sha256": sub_hex}}}}],
        }},
    }}
}}]
print(json.dumps(records))
''',
        encoding="utf-8",
    )
    if os.name == "nt":
        wrapper = shim_dir / "fake_gh.cmd"
        wrapper.write_text(f'@echo off\r\n"{sys.executable}" "{shim_py}" %*\r\n', encoding="utf-8")
        return wrapper
    wrapper = shim_dir / "fake_gh.sh"
    wrapper.write_text(f'#!/usr/bin/env sh\nexec "{sys.executable}" "{shim_py}" "$@"\n', encoding="utf-8")
    os.chmod(wrapper, os.stat(wrapper).st_mode | stat.S_IXUSR)
    return wrapper


class TestSphragisEpiphaneiaG06(unittest.TestCase):
    def test_ep01_direct_gh_verify_and_unauthenticated_receipt_fail_closed(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle_dir, _, pol_p, ext_root = ep_fixtures._build_hosted_origin_bundle(
                root, execution_origin="github_hosted_runner", omit_ed25519_sig=True
            )
            sigstore_bundle = ext_root / "sigstore.bundle"
            sigstore_bundle.write_text('{"mediaType":"application/vnd.dev.sigstore.bundle+json;version=0.3"}\n', encoding="utf-8")

            shim_ok = _write_gh_cli_shim(ext_root)
            v_live = verifier.verify_bundle(
                bundle_dir=bundle_dir,
                acceptance_policy_path=pol_p,
                allow_hosted_oidc_only=True,
                verify_hosted_attestations_live=True,
                sigstore_bundle_path=sigstore_bundle,
                gh_bin=str(shim_ok),
            )
            self.assertEqual(v_live["overall_verdict"], "AUTHENTICATED_PROVENANCE_PASS", v_live["errors"])
            self.assertEqual(v_live["qualification_verdict"], "HOSTED_OPERATIONAL_AUTHENTICATED")
            self.assertEqual(v_live["hosted_verification_source"], "direct_gh_sigstore_verify")
            self.assertEqual(v_live["hosted_cryptographic_verification"], "PASS")
            self.assertEqual(v_live["hosted_attestation"], "PASS")
            self.assertTrue((v_live["sigstore_bundle_sha256"] or "").startswith("sha256:"))

            # CLI exit code MUST be 0 for direct live verify and 1 for failed gh verify
            rc_live = verifier.main([
                "--bundle-dir", str(bundle_dir),
                "--acceptance-policy", str(pol_p),
                "--allow-hosted-oidc-only",
                "--verify-hosted-attestations-live",
                "--gh-bin", str(shim_ok),
            ])
            self.assertEqual(rc_live, 0)

            fail_dir = ext_root / "fail_shim"
            fail_dir.mkdir(exist_ok=True)
            shim_fail = _write_gh_cli_shim(fail_dir, exit_code=1)
            v_fail = verifier.verify_bundle(
                bundle_dir=bundle_dir,
                acceptance_policy_path=pol_p,
                allow_hosted_oidc_only=True,
                verify_hosted_attestations_live=True,
                gh_bin=str(shim_fail),
            )
            self.assertEqual(v_fail["overall_verdict"], "FAIL")
            self.assertEqual(v_fail["hosted_cryptographic_verification"], "FAIL")

            # Combining --verify-hosted-attestations-live with receipt MUST fail closed
            hr_p = ext_root / "receipt.json"
            hr_p.write_text(json.dumps(ep_fixtures._build_synthetic_hosted_receipt(bundle_dir)) + "\n", encoding="utf-8")
            v_amb = verifier.verify_bundle(
                bundle_dir=bundle_dir,
                acceptance_policy_path=pol_p,
                hosted_attestation_receipt_path=hr_p,
                allow_hosted_oidc_only=True,
                verify_hosted_attestations_live=True,
                gh_bin=str(shim_ok),
            )
            self.assertEqual(v_amb["overall_verdict"], "FAIL")
            self.assertTrue(any("EP01_AMBIGUOUS_HOSTED_VERIFICATION_INPUTS" in e for e in v_amb["errors"]))

    def test_ep02_manifest_subject_required_and_verified_in_adapter_and_verifier(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle_dir, _, pol_p, ext_root = ep_fixtures._build_hosted_origin_bundle(
                root, execution_origin="github_hosted_runner", omit_ed25519_sig=True
            )

            # Synthetic receipt dropping `release_artifacts/manifest.json` fails EP-02
            hr_missing_man = ep_fixtures._build_synthetic_hosted_receipt(
                bundle_dir, drop_subject="release_artifacts/manifest.json"
            )
            hr_mm_path = ext_root / "missing_man.json"
            hr_mm_path.write_text(json.dumps(hr_missing_man, indent=2) + "\n", encoding="utf-8")
            v_mm = verifier.verify_bundle(
                bundle_dir=bundle_dir,
                acceptance_policy_path=pol_p,
                hosted_attestation_receipt_path=hr_mm_path,
                allow_synthetic_hosted_receipt_fixture=True,
                allow_hosted_oidc_only=True,
            )
            self.assertEqual(v_mm["overall_verdict"], "FAIL")
            self.assertTrue(any("EP02_HOSTED_ATTESTATION_MISSING_MANIFEST_SUBJECT" in e for e in v_mm["errors"]))

            # Direct adapter + live verifier both catch tampered manifest.json digest
            shim_bad_man = _write_gh_cli_shim(ext_root, corrupt_manifest_digest=True)
            v_bad_man = verifier.verify_bundle(
                bundle_dir=bundle_dir,
                acceptance_policy_path=pol_p,
                allow_hosted_oidc_only=True,
                verify_hosted_attestations_live=True,
                gh_bin=str(shim_bad_man),
            )
            self.assertEqual(v_bad_man["overall_verdict"], "FAIL")

            out_adapter_receipt = ext_root / "adapter_receipt.json"
            shim_ok = _write_gh_cli_shim(ext_root)
            rec, rc = hosted_adapter.verify_bundle_hosted_attestations(
                bundle_dir=bundle_dir,
                expected_repo=auth_fixtures.REPO_NAME,
                expected_commit=auth_fixtures.COMMIT_A,
                expected_signer_workflow=ep_fixtures.WORKFLOW_REF,
                out_receipt_path=out_adapter_receipt,
                gh_bin=str(shim_ok),
            )
            self.assertEqual(rc, 0)
            self.assertTrue(rec["includes_manifest_subject"])
            self.assertIn("release_artifacts/manifest.json", [s["path"] for s in rec["verified_subjects"]])

    def test_ep03_ep05_policy_trust_requirements_and_exact_repo_uri(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle_dir, _, pol_p, ext_root = ep_fixtures._build_hosted_origin_bundle(
                root, execution_origin="github_hosted_runner", omit_ed25519_sig=True
            )
            shim_ok = _write_gh_cli_shim(ext_root)

            # EP-03: allow_hosted_oidc_only without external acceptance policy MUST fail closed
            v_no_pol = verifier.verify_bundle(
                bundle_dir=bundle_dir,
                expected_repo=auth_fixtures.REPO_NAME,
                expected_commit=auth_fixtures.COMMIT_A,
                expected_workload_contract=auth_fixtures.CONTRACT_SMOKE,
                expected_zcc_sha256=auth_fixtures.ZCC_SHA,
                expected_policy_hash=auth_fixtures.POLICY_HASH,
                allow_hosted_oidc_only=True,
                verify_hosted_attestations_live=True,
                gh_bin=str(shim_ok),
            )
            self.assertEqual(v_no_pol["overall_verdict"], "FAIL")
            self.assertTrue(any("EP03_HOSTED_OIDC_ONLY_REQUIRES_EXTERNAL_ACCEPTANCE_POLICY" in e for e in v_no_pol["errors"]))

            # EP-03: hosted_operational acceptance policy without expected_workflow_ref MUST fail
            pol_no_wf = ext_root / "pol_no_wf.json"
            pol_data = json.loads(pol_p.read_text(encoding="utf-8"))
            pol_data.pop("expected_workflow_ref", None)
            pol_no_wf.write_text(json.dumps(pol_data, indent=2) + "\n", encoding="utf-8")
            v_nwf = verifier.verify_bundle(
                bundle_dir=bundle_dir,
                acceptance_policy_path=pol_no_wf,
                allow_hosted_oidc_only=True,
                verify_hosted_attestations_live=True,
                gh_bin=str(shim_ok),
            )
            self.assertEqual(v_nwf["overall_verdict"], "FAIL")
            self.assertTrue(any("EP03_HOSTED_POLICY_MISSING_EXPECTED_WORKFLOW_REF" in e for e in v_nwf["errors"]))

            # EP-05: Prefix-spoofed GitHub repo URI rejected by BOTH adapter & live verifier
            spoof_uri = f"https://github.com/evil-{auth_fixtures.REPO_NAME}"
            spoof_raw = json.dumps([
                {
                    "verificationResult": {
                        "signature": {
                            "certificate": {
                                "issuer": "https://token.actions.githubusercontent.com",
                                "subjectAlternativeName": f"https://github.com/{ep_fixtures.WORKFLOW_REF}@refs/heads/main",
                                "buildSignerURI": f"https://github.com/{ep_fixtures.WORKFLOW_REF}@refs/heads/main",
                                "sourceRepositoryURI": spoof_uri,
                                "sourceRepositoryDigest": auth_fixtures.COMMIT_A,
                            }
                        },
                        "statement": {
                            "_type": "https://in-toto.io/Statement/v1",
                            "predicateType": "https://slsa.dev/provenance/v1",
                            "subject": [{"name": "a", "digest": {"sha256": hashlib.sha256(b"x").hexdigest()}}],
                        },
                    }
                }
            ]).encode("utf-8")
            with self.assertRaises(ValueError):
                hosted_adapter.parse_gh_attestation_verify_json(
                    spoof_raw,
                    expected_repo=auth_fixtures.REPO_NAME,
                    expected_commit=auth_fixtures.COMMIT_A,
                    expected_signer_workflow=ep_fixtures.WORKFLOW_REF,
                    subject_path="a",
                    subject_sha256_hex=hashlib.sha256(b"x").hexdigest(),
                )

            shim_spoof = _write_gh_cli_shim(ext_root, repo_uri=spoof_uri)
            v_spoof = verifier.verify_bundle(
                bundle_dir=bundle_dir,
                acceptance_policy_path=pol_p,
                allow_hosted_oidc_only=True,
                verify_hosted_attestations_live=True,
                gh_bin=str(shim_spoof),
            )
            self.assertEqual(v_spoof["overall_verdict"], "FAIL")
            self.assertTrue(any("EP01_NO_MATCHING_LIVE_SIGSTORE_RECORD" in e for e in v_spoof["errors"]))

    def test_verifier_zero_repo_imports_and_sandbox_pilot_untouched(self):
        v_src = (REPO_ROOT / "tools" / "sphragis_independent_verify.py").read_text(encoding="utf-8")
        tree = ast.parse(v_src)
        forbidden = {"sphragis_provenance", "sphragis_evidence_collector", "sphragis_hosted_attestation_adapter", "sandbox_attestation"}
        found: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                found.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                found.add(node.module.split(".")[0])
        self.assertEqual(found & forbidden, set())
        from tests.test_sphragis_post_activation_contract import validate_active_sphragis_workflow
        wf_dir = REPO_ROOT / ".github" / "workflows"
        wf_files = sorted(p.name for p in wf_dir.iterdir() if p.is_file())
        self.assertIn("sandbox-pilot.yml", wf_files)
        for p in sorted(wf_dir.glob("sphragis-*.yml")):
            errs = validate_active_sphragis_workflow(p.read_text(encoding="utf-8"), p.name)
            self.assertEqual(errs, [], f"Post-activation Model B guardrail violation in {p.name}: {errs}")


if __name__ == "__main__":
    unittest.main()
