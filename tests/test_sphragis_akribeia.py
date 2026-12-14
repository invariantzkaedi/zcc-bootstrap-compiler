#!/usr/bin/env python3
"""
ZKAEDI SPHRAGIS OMEGA II (AKRIBEIA) — Findings AK-01..AK-07 Regression Qualification Suite (G06).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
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

import sphragis_provenance
import sphragis_independent_verify
import test_sphragis_authentikos as auth_fixtures


class TestSphragisAkribeia(unittest.TestCase):
    def test_ak01_and_ak02_mandatory_verdict_consistency_and_gate_accounting(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle_dir, trust_p, _, _, _ = auth_fixtures._create_signed_fixture(root / "base")

            # Valid baseline populates all 14 mandatory gates as PASS
            v_ok = auth_fixtures._verify(bundle_dir, trust_p)
            self.assertEqual(v_ok["overall_verdict"], "AUTHENTICATED_PROVENANCE_PASS", v_ok["errors"])
            self.assertEqual(len(v_ok["mandatory_gates"]), 14)
            self.assertTrue(all(val == "PASS" for val in v_ok["mandatory_gates"].values()))

            # AK-01(a): BUNDLE_HASH_MISMATCH MUST fail content_integrity and overall_verdict
            b1 = root / "ak01a" / "bundle_ws" / "release_artifacts"
            shutil.copytree(bundle_dir.parent, b1.parent)
            mp = b1 / "manifest.json"
            m = json.loads(mp.read_text(encoding="utf-8"))
            m["bundle_hash"] = "sha256:" + "0" * 64
            mp.write_text(json.dumps(m, indent=2), encoding="utf-8")
            v1 = auth_fixtures._verify(b1, trust_p)
            self.assertEqual(v1["content_integrity"], "FAIL")
            self.assertEqual(v1["mandatory_gates"]["bundle_hash"], "FAIL")
            self.assertEqual(v1["overall_verdict"], "FAIL")

            # AK-01(b): SELF_EMBEDDED_KEY_FORBIDDEN_IN_MANIFEST MUST fail cryptographic_authentication and overall_verdict
            b2 = root / "ak01b" / "bundle_ws" / "release_artifacts"
            shutil.copytree(bundle_dir.parent, b2.parent)
            mp2 = b2 / "manifest.json"
            m2 = json.loads(mp2.read_text(encoding="utf-8"))
            m2["public_key_pem"] = "injected"
            mp2.write_text(json.dumps(m2, indent=2), encoding="utf-8")
            v2 = auth_fixtures._verify(b2, trust_p)
            self.assertEqual(v2["cryptographic_authentication"], "FAIL")
            self.assertEqual(v2["overall_verdict"], "FAIL")
            self.assertTrue(any("SELF_EMBEDDED_KEY_FORBIDDEN_IN_MANIFEST" in e for e in v2["errors"]))

    def test_ak03_authenticated_key_class_and_informational_isolation(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle_dir, trust_p, _, pub_p, kid = auth_fixtures._create_signed_fixture(root / "base")

            # Tampering non_production_key inside unsigned manifest.sig.json MUST fail closed
            b1 = root / "ak03_sig_tamper" / "bundle_ws" / "release_artifacts"
            shutil.copytree(bundle_dir.parent, b1.parent)
            sp = b1 / "manifest.sig.json"
            sig = json.loads(sp.read_text(encoding="utf-8"))
            sig["non_production_key"] = False
            sig["key_class"] = "production"
            sp.write_text(json.dumps(sig, indent=2), encoding="utf-8")
            v1 = auth_fixtures._verify(b1, trust_p)
            self.assertEqual(v1["cryptographic_authentication"], "FAIL")
            self.assertTrue(any("SIG_ENVELOPE_KEY_CLASS_MISMATCH" in e for e in v1["errors"]))

            # Production trust root MUST reject a signed non_production_key=true manifest even with allow_non_production_keys=True
            tr_prod = root / "prod_trust_roots.json"
            tr_doc = {
                "schema": "zkaedi.sphragis.trust-roots.v1",
                "trusted_keys": [
                    {
                        "key_id": kid,
                        "public_key_pem": pub_p.read_text(encoding="ascii"),
                        "status": "active",
                        "key_class": "production",
                        "non_production_allowed": False,
                        "not_before_utc": "2026-12-01T00:00:00Z",
                        "not_after_utc": "2027-12-01T00:00:00Z",
                        "allowed_repositories": [auth_fixtures.REPO_NAME],
                    }
                ],
            }
            tr_prod.write_text(json.dumps(tr_doc, indent=2), encoding="utf-8")
            v_prod_mismatch = auth_fixtures._verify(bundle_dir, tr_prod, allow_non_production_keys=True)
            self.assertEqual(v_prod_mismatch["cryptographic_authentication"], "FAIL")
            self.assertTrue(any("KEY_CLASS_MISMATCH_VS_TRUST_ROOT" in e for e in v_prod_mismatch["errors"]))

            # Changing informational metadata inside sig envelope is surfaced separately without breaking Ed25519 trust
            b3 = root / "ak03_info" / "bundle_ws" / "release_artifacts"
            shutil.copytree(bundle_dir.parent, b3.parent)
            sp3 = b3 / "manifest.sig.json"
            sig3 = json.loads(sp3.read_text(encoding="utf-8"))
            sig3["informational"]["crypto_backend"] = "informational-hint-only"
            sp3.write_text(json.dumps(sig3, indent=2), encoding="utf-8")
            v3 = auth_fixtures._verify(b3, trust_p)
            self.assertEqual(v3["overall_verdict"], "AUTHENTICATED_PROVENANCE_PASS", v3["errors"])
            self.assertEqual(v3["informational_metadata"]["crypto_backend"], "informational-hint-only")

    def test_ak04_and_ak05_observed_operational_evidence_and_compiler_reconciliation(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle_dir, trust_p, priv_p, _, _ = auth_fixtures._create_signed_fixture(root / "base")

            # AK-04(a): Generic bundle omitting operational files passes ONLY in generic mode, FAILS in default operational mode
            gen_ws = root / "generic_ws" / "release_artifacts"
            gen_ws.mkdir(parents=True)
            (gen_ws / "generic_note.json").write_text('{"note": "hello"}\n', encoding="utf-8")
            sphragis_provenance.generate_authenticated_bundle(
                bundle_dir=gen_ws,
                private_key_path=priv_p,
                repository=auth_fixtures.REPO_NAME,
                source_commit=auth_fixtures.COMMIT_A,
                workload_contract_id=auth_fixtures.CONTRACT_SMOKE,
                git_ref="refs/heads/test-akribeia",
                workload_profile="ci_smoke",
                evidence_classification="ci_smoke_local_qualification",
                zcc_sha256=auth_fixtures.ZCC_SHA,
                policy_hash=auth_fixtures.POLICY_HASH,
                gcc_sha256=auth_fixtures.GCC_SHA,
                signed_at_utc=auth_fixtures.SIGNED_AT,
            )
            v_op_fail = auth_fixtures._verify(gen_ws, trust_p, provenance_mode="operational")
            self.assertEqual(v_op_fail["build_provenance"], "FAIL")
            self.assertTrue(any("AK04_MISSING_OBSERVED_CHIMERA_RUN_REPORT" in e for e in v_op_fail["errors"]))

            v_gen_ok = auth_fixtures._verify(gen_ws, trust_p, provenance_mode="generic")
            self.assertEqual(v_gen_ok["overall_verdict"], "AUTHENTICATED_PROVENANCE_PASS", v_gen_ok["errors"])
            self.assertFalse(v_gen_ok["evidence_reconciliation"]["operational_qualification_claimed"])
            self.assertEqual(
                v_gen_ok["mandatory_gates"]["observed_operational_evidence_f02_f04"],
                "NOT_APPLICABLE_GENERIC_MODE",
            )

            # AK-04(b): workflow_execution_receipt missing or containing status!='ok' fails operational mode
            b_wf = root / "ak04_wf_fail" / "bundle_ws" / "release_artifacts"
            shutil.copytree(bundle_dir.parent, b_wf.parent)
            wf_doc = {"executed_workflows": [{"id": "sandbox_execution", "status": "failed"}, {"id": "sandbox_attestation", "status": "ok"}, {"id": "manifest_signing", "status": "ok"}]}
            (b_wf / "workflow_execution_receipt.json").write_text(json.dumps(wf_doc), encoding="utf-8")
            sphragis_provenance.generate_authenticated_bundle(
                bundle_dir=b_wf, private_key_path=priv_p, repository=auth_fixtures.REPO_NAME,
                source_commit=auth_fixtures.COMMIT_A, workload_contract_id=auth_fixtures.CONTRACT_SMOKE,
                git_ref="refs/heads/test-akribeia", workload_profile="ci_smoke",
                evidence_classification="ci_smoke_local_qualification",
                zcc_sha256=auth_fixtures.ZCC_SHA, policy_hash=auth_fixtures.POLICY_HASH,
                gcc_sha256=auth_fixtures.GCC_SHA, signed_at_utc=auth_fixtures.SIGNED_AT,
            )
            v_wf = auth_fixtures._verify(b_wf, trust_p)
            self.assertEqual(v_wf["build_provenance"], "FAIL")
            self.assertTrue(any("AK04_EXECUTED_WORKFLOW_NOT_OK" in e for e in v_wf["errors"]))

            # AK-05: zcc_container.sha256 digest disagreeing with provenance executing_compiler fails operational mode
            b_zcc = root / "ak05_zcc_mismatch" / "bundle_ws" / "release_artifacts"
            shutil.copytree(bundle_dir.parent, b_zcc.parent)
            (b_zcc / "zcc_container.sha256").write_text("9" * 64 + "  /app/zcc\n", encoding="utf-8")
            sphragis_provenance.generate_authenticated_bundle(
                bundle_dir=b_zcc, private_key_path=priv_p, repository=auth_fixtures.REPO_NAME,
                source_commit=auth_fixtures.COMMIT_A, workload_contract_id=auth_fixtures.CONTRACT_SMOKE,
                git_ref="refs/heads/test-akribeia", workload_profile="ci_smoke",
                evidence_classification="ci_smoke_local_qualification",
                zcc_sha256=auth_fixtures.ZCC_SHA, policy_hash=auth_fixtures.POLICY_HASH,
                gcc_sha256=auth_fixtures.GCC_SHA, signed_at_utc=auth_fixtures.SIGNED_AT,
            )
            v_zcc = auth_fixtures._verify(b_zcc, trust_p)
            self.assertEqual(v_zcc["build_provenance"], "FAIL")
            self.assertEqual(v_zcc["mandatory_gates"]["compiler_identity_f03"], "FAIL")
            self.assertTrue(any("AK05_ZCC_OBSERVED_MISMATCH" in e for e in v_zcc["errors"]))

    def test_ak06_strict_json_parsing_schema_and_bounds(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle_dir, trust_p, _, _, _ = auth_fixtures._create_signed_fixture(root / "base")

            # Duplicate JSON key in manifest.json rejected fail-closed
            b1 = root / "ak06_dup" / "bundle_ws" / "release_artifacts"
            shutil.copytree(bundle_dir.parent, b1.parent)
            (b1 / "manifest.json").write_text('{"version": 2, "version": 1}', encoding="utf-8")
            v1 = auth_fixtures._verify(b1, trust_p)
            self.assertEqual(v1["overall_verdict"], "FAIL")
            self.assertTrue(any("Duplicate JSON key" in e for e in v1["errors"]))

            # Missing explicit version rejected (must not silently default to 1!)
            b2 = root / "ak06_nover" / "bundle_ws" / "release_artifacts"
            shutil.copytree(bundle_dir.parent, b2.parent)
            m2 = json.loads((b2 / "manifest.json").read_text(encoding="utf-8"))
            m2.pop("version")
            (b2 / "manifest.json").write_text(json.dumps(m2), encoding="utf-8")
            v2 = auth_fixtures._verify(b2, trust_p)
            self.assertEqual(v2["overall_verdict"], "FAIL")
            self.assertTrue(any("MANIFEST_MISSING_EXPLICIT_VERSION" in e for e in v2["errors"]))

            # Boolean version=true rejected (bool is subclass of int in Python!)
            b3 = root / "ak06_boolver" / "bundle_ws" / "release_artifacts"
            shutil.copytree(bundle_dir.parent, b3.parent)
            m3 = json.loads((b3 / "manifest.json").read_text(encoding="utf-8"))
            m3["version"] = True
            (b3 / "manifest.json").write_text(json.dumps(m3), encoding="utf-8")
            v3 = auth_fixtures._verify(b3, trust_p)
            self.assertEqual(v3["overall_verdict"], "FAIL")
            self.assertTrue(any("UNSUPPORTED_MANIFEST_VERSION" in e for e in v3["errors"]))

            # NaN in manifest JSON rejected cleanly (before any checksum bypass)
            b4 = root / "ak06_nan" / "bundle_ws" / "release_artifacts"
            shutil.copytree(bundle_dir.parent, b4.parent)
            (b4 / "manifest.json").write_text('{"version": 2, "x": NaN}', encoding="utf-8")
            v4 = auth_fixtures._verify(b4, trust_p)
            self.assertEqual(v4["overall_verdict"], "FAIL")
            self.assertTrue(any("Non-standard JSON constant rejected" in e for e in v4["errors"]), v4["errors"])

    def test_ak07_custody_and_immutable_verification_boundaries(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle_dir, trust_p, priv_p, _, _ = auth_fixtures._create_signed_fixture(root / "base")

            # CLI rejects --json-out placed inside --bundle-dir (must never mutate verification inputs)
            proc = subprocess.run(
                [
                    sys.executable,
                    "-O",
                    "-B",
                    str(TOOLS_DIR / "sphragis_independent_verify.py"),
                    "--bundle-dir",
                    str(bundle_dir),
                    "--trust-roots",
                    str(trust_p),
                    "--json-out",
                    str(bundle_dir / "verdict_inside.json"),
                ],
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(proc.returncode, 1)
            self.assertIn("AK07_JSON_OUT_MUST_BE_OUTSIDE_BUNDLE", proc.stdout)
            self.assertFalse((bundle_dir / "verdict_inside.json").exists())

            # POSIX private key permission guard rejects chmod 0644 keys
            if os.name == "posix":
                os.chmod(priv_p, 0o644)
                try:
                    with self.assertRaises(PermissionError):
                        sphragis_provenance.assert_private_key_outside_forbidden_dirs(priv_p, bundle_dir)
                finally:
                    os.chmod(priv_p, 0o600)


if __name__ == "__main__":
    unittest.main()
