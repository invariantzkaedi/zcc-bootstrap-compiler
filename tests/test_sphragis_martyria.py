#!/usr/bin/env python3
"""
ZKAEDI SPHRAGIS OMEGA III (MARTYRIA) — Acceptance Policy, Trust Compatibility, Resource
Budgets, Independent Execution Collector & Hosted Boundary Qualification Tests.
"""
from __future__ import annotations

import ast
import base64
import hashlib
import json
import os
import shutil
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

import sphragis_evidence_collector as collector
import sphragis_provenance as producer
import sphragis_independent_verify as verifier
import test_sphragis_authentikos as auth_fixtures


def _write_acceptance_policy(
    path: Path,
    mode: str = "operational",
    require_collector: bool = True,
    require_hosted: bool = False,
    **overrides,
) -> None:
    doc: dict = {
        "schema": "zkaedi.sphragis.acceptance-policy.v1",
        "mode": mode,
        "repository": auth_fixtures.REPO_NAME,
        "source_commit": auth_fixtures.COMMIT_A,
        "workload_contract_id": auth_fixtures.CONTRACT_SMOKE,
        "require_hosted_attestation": require_hosted,
    }
    if mode in ("operational", "hosted_operational"):
        doc.update(
            {
                "policy_hash": auth_fixtures.POLICY_HASH,
                "max_runtime_seconds": 10.0,
                "executing_zcc_sha256": auth_fixtures.ZCC_SHA,
                "expected_observations": ["baseline", "gen1", "gen2", "gen3"],
                "expected_workflows": ["sandbox_execution", "sandbox_attestation", "manifest_signing"],
                "require_independent_collector": require_collector,
            }
        )
    doc.update(overrides)
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")


def _write_keyed_trust_roots(path: Path, pub_pem: str, kid: str, key_class: str = "non_production", non_prod_allowed: bool = True) -> None:
    doc = {
        "schema": "zkaedi.sphragis.trust-roots.v1",
        "trusted_keys": [
            {
                "key_id": kid,
                "public_key_pem": pub_pem,
                "status": "active",
                "key_class": key_class,
                "non_production_allowed": non_prod_allowed,
                "not_before_utc": "2026-12-01T00:00:00Z",
                "not_after_utc": "2027-12-01T00:00:00Z",
                "allowed_repositories": [auth_fixtures.REPO_NAME],
            }
        ],
    }
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")


def _build_collector_fixture(root: Path, crypto_backend: str = "auto") -> tuple[Path, Path, Path, Path, Path, str]:
    ext_keys = root / "ext_keys"
    ext_keys.mkdir(parents=True, exist_ok=True)
    priv_p, pub_p, kid = auth_fixtures._generate_ephemeral_keypair(ext_keys, "martyria")

    trust_p = root / "trust_roots.json"
    _write_keyed_trust_roots(trust_p, pub_p.read_text(encoding="ascii"), kid, key_class="non_production", non_prod_allowed=True)

    pol_p = root / "acceptance_policy.json"
    _write_acceptance_policy(pol_p, mode="operational", require_collector=True, require_hosted=False)

    bundle_dir = root / "ws" / "release_artifacts"
    bundle_dir.mkdir(parents=True, exist_ok=True)

    chimera = {
        "status": "ok",
        "sandbox_mode": True,
        "policy_hash": auth_fixtures.POLICY_HASH,
        "workload_profile": "ci_smoke",
        "workload_contract_id": auth_fixtures.CONTRACT_SMOKE,
        "observations": [
            {"id": "baseline", "wall_time_s": 6.68},
            {"id": "gen1", "wall_time_s": 2.62},
            {"id": "gen2", "wall_time_s": 2.67},
            {"id": "gen3", "wall_time_s": 6.58},
        ],
        "within_10s_policy_budget": True,
    }
    att = {
        "status": "ok",
        "sandbox_mode": True,
        "network_probe_performed": True,
        "network_reachable": False,
        "secrets_detected": False,
        "local_network_override_used": False,
        "policy_hash": auth_fixtures.POLICY_HASH,
        "compiler_provenance": {
            "compiler_command": "gcc",
            "compiler_path": "/usr/bin/gcc",
            "compiler_sha256": auth_fixtures.GCC_SHA,
        },
    }
    (bundle_dir / "chimera_run_report.json").write_text(json.dumps(chimera, indent=2) + "\n", encoding="utf-8")
    (bundle_dir / "sandbox_attestation.json").write_text(json.dumps(att, indent=2) + "\n", encoding="utf-8")
    (bundle_dir / "zcc_container.sha256").write_text(f"{auth_fixtures.ZCC_SHA[7:]}  /app/zcc\n", encoding="utf-8")

    # Host-side collector executes independent benign steps outside monitored workload
    steps = [
        collector.run_monitored_step("sandbox_execution", [sys.executable, "-c", "print('exec_ok')"], timeout_sec=10),
        collector.run_monitored_step("sandbox_attestation", [sys.executable, "-c", "print('att_ok')"], timeout_sec=10),
        collector.run_monitored_step("manifest_signing", [sys.executable, "-c", "print('sign_ok')"], timeout_sec=10),
    ]
    obs_arts = collector.collect_observed_artifacts(bundle_dir)
    collector.write_execution_receipt(bundle_dir, steps, obs_arts, auth_fixtures.POLICY_HASH, auth_fixtures.CONTRACT_SMOKE)

    producer.generate_authenticated_bundle(
        bundle_dir=bundle_dir,
        private_key_path=priv_p,
        repository=auth_fixtures.REPO_NAME,
        source_commit=auth_fixtures.COMMIT_A,
        workload_contract_id=auth_fixtures.CONTRACT_SMOKE,
        git_ref="refs/heads/test-martyria",
        workload_profile="ci_smoke",
        evidence_classification="ci_smoke_local_qualification",
        zcc_sha256=auth_fixtures.ZCC_SHA,
        policy_hash=auth_fixtures.POLICY_HASH,
        gcc_sha256=auth_fixtures.GCC_SHA,
        gcc_version="gcc 12.2.0",
        non_production_key=True,
        crypto_backend=crypto_backend,
        signed_at_utc=auth_fixtures.SIGNED_AT,
    )
    return bundle_dir, trust_p, pol_p, priv_p, pub_p, kid


class TestSphragisMartyria(unittest.TestCase):
    def test_g01_acceptance_policy_contract_and_distinct_verdicts(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle_dir, trust_p, pol_p, _, _, _ = _build_collector_fixture(root)

            v_ok = verifier.verify_bundle(
                bundle_dir=bundle_dir,
                trust_roots_path=trust_p,
                acceptance_policy_path=pol_p,
                allow_non_production_keys=True,
                reference_time_utc="2026-12-10T06:10:00Z",
            )
            self.assertEqual(v_ok["overall_verdict"], "AUTHENTICATED_PROVENANCE_PASS", v_ok["errors"])
            self.assertEqual(v_ok["qualification_verdict"], "LOCAL_OPERATIONAL_AUTHENTICATED")
            self.assertEqual(v_ok["document_authentication"], "PASS")
            self.assertEqual(v_ok["provenance_consistency"], "PASS")
            self.assertEqual(v_ok["operational_evidence"], "PASS")
            self.assertEqual(v_ok["hosted_attestation"], "NOT_EXECUTED_LOCAL_ONLY")

            # Hosted acceptance policy fails closed until hosted attestation is executed & verified
            hosted_pol = root / "hosted_policy.json"
            _write_acceptance_policy(hosted_pol, mode="hosted_operational", require_collector=True, require_hosted=True)
            v_hosted = verifier.verify_bundle(
                bundle_dir=bundle_dir,
                trust_roots_path=trust_p,
                acceptance_policy_path=hosted_pol,
                allow_non_production_keys=True,
                reference_time_utc="2026-12-10T06:10:00Z",
            )
            self.assertEqual(v_hosted["overall_verdict"], "FAIL")
            self.assertEqual(v_hosted["qualification_verdict"], "REJECTED")
            self.assertEqual(v_hosted["hosted_attestation"], "FAIL_REQUIRED_BY_POLICY")
            self.assertIn("HOSTED_ATTESTATION_REQUIRED_BUT_UNVERIFIED", v_hosted["errors"])

            # Policy inside bundle is rejected fail-closed
            inside_pol = bundle_dir / "policy_inside.json"
            shutil.copy2(pol_p, inside_pol)
            v_inside = verifier.verify_bundle(
                bundle_dir=bundle_dir,
                trust_roots_path=trust_p,
                acceptance_policy_path=inside_pol,
                allow_non_production_keys=True,
            )
            self.assertEqual(v_inside["overall_verdict"], "FAIL")
            self.assertTrue(any("ACCEPTANCE_POLICY_MUST_BE_OUTSIDE_BUNDLE" in e for e in v_inside["errors"]))

            # CLI conflict with acceptance policy is rejected
            v_conf = verifier.verify_bundle(
                bundle_dir=bundle_dir,
                trust_roots_path=trust_p,
                acceptance_policy_path=pol_p,
                expected_commit="b" * 40,
                allow_non_production_keys=True,
            )
            self.assertEqual(v_conf["overall_verdict"], "FAIL")
            self.assertTrue(any("ACCEPTANCE_POLICY_CLI_CONFLICT" in e for e in v_conf["errors"]))

    def test_g02_key_class_conflict_and_authentikos_v2_compatibility(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle_dir, trust_p, pol_p, priv_p, pub_p, kid = _build_collector_fixture(root)

            # Conflicting trust root metadata (key_class='production' with non_production_allowed=true) fails closed
            bad_tr = root / "bad_trust_roots.json"
            _write_keyed_trust_roots(bad_tr, pub_p.read_text(encoding="ascii"), kid, key_class="production", non_prod_allowed=True)
            v_bad = verifier.verify_bundle(
                bundle_dir=bundle_dir,
                trust_roots_path=bad_tr,
                acceptance_policy_path=pol_p,
                allow_non_production_keys=True,
            )
            self.assertEqual(v_bad["overall_verdict"], "FAIL")
            self.assertTrue(any("TRUST_ROOT_KEY_CLASS_CONFLICT" in e for e in v_bad["errors"]))

            # Missing explicit key_class fails when acceptance policy is enforced
            no_kc_tr = root / "no_kc_trust_roots.json"
            tr_raw = json.loads(trust_p.read_text(encoding="utf-8"))
            tr_raw["trusted_keys"][0].pop("key_class")
            no_kc_tr.write_text(json.dumps(tr_raw), encoding="utf-8")
            v_nokc = verifier.verify_bundle(
                bundle_dir=bundle_dir,
                trust_roots_path=no_kc_tr,
                acceptance_policy_path=pol_p,
                allow_non_production_keys=True,
            )
            self.assertEqual(v_nokc["overall_verdict"], "FAIL")
            self.assertTrue(any("TRUST_ROOT_MISSING_EXPLICIT_KEY_CLASS" in e for e in v_nokc["errors"]))

            # Construct AUTHENTIKOS v2 legacy 10-key manifest + 12-key sig envelope signed genuinely with Ed25519
            leg_ws = root / "authentikos_v2" / "release_artifacts"
            shutil.copytree(bundle_dir, leg_ws)
            m_obj = json.loads((leg_ws / "manifest.json").read_text(encoding="utf-8"))
            m_obj.pop("key_class")
            m_obj.pop("non_production_key")
            m_bytes = (json.dumps(m_obj, indent=2, sort_keys=True) + "\n").encode("utf-8")
            (leg_ws / "manifest.json").write_bytes(m_bytes)
            canon = producer.canonical_json_bytes(m_obj)
            sig_bytes, cb, cv = producer.sign_ed25519_raw(
                producer.DOMAIN_SEPARATOR.encode("utf-8") + b"\n" + canon,
                priv_p.read_bytes(),
            )
            leg_sig = {
                "algorithm": "Ed25519",
                "crypto_backend": cb,
                "crypto_version": cv,
                "domain_separator": producer.DOMAIN_SEPARATOR,
                "key_id": kid,
                "manifest_canonical_sha256": f"sha256:{hashlib.sha256(canon).hexdigest()}",
                "manifest_path": "release_artifacts/manifest.json",
                "manifest_sha256": f"sha256:{hashlib.sha256(m_bytes).hexdigest()}",
                "non_production_key": True,
                "schema": "zkaedi.sphragis.signature.v2",
                "signature_b64": base64.b64encode(sig_bytes).decode("ascii"),
                "signed_at_utc": auth_fixtures.SIGNED_AT,
            }
            (leg_ws / "manifest.sig.json").write_text(json.dumps(leg_sig, indent=2) + "\n", encoding="utf-8")

            # Strict default rejects AUTHENTIKOS v2 legacy schema
            v_leg_strict = auth_fixtures._verify(leg_ws, trust_p, provenance_mode="generic")
            self.assertEqual(v_leg_strict["overall_verdict"], "FAIL")

            # Opt-in --allow-authentikos-v2-legacy verifies signature while explicitly flagging legacy compatibility
            v_leg_ok = auth_fixtures._verify(
                leg_ws, trust_p, provenance_mode="generic", allow_authentikos_v2_legacy=True
            )
            self.assertEqual(v_leg_ok["overall_verdict"], "AUTHENTICATED_PROVENANCE_PASS", v_leg_ok["errors"])
            self.assertEqual(v_leg_ok["manifest_compatibility"], "AUTHENTIKOS_V2_LEGACY_UNSIGNED_KEY_CLASS")
            self.assertEqual(v_leg_ok["qualification_verdict"], "AUTHENTIKOS_V2_LEGACY_AUTHENTICATED")
            self.assertEqual(v_leg_ok["key_class"], "unauthenticated_legacy_v2")

    def test_g03_resource_aggregate_bytes_and_depth_limits(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle_dir, trust_p, pol_p, _, _, _ = _build_collector_fixture(root)

            # Aggregate byte budget overflow rejected fail-closed
            v_bytes = verifier.verify_bundle(
                bundle_dir=bundle_dir,
                trust_roots_path=trust_p,
                acceptance_policy_path=pol_p,
                allow_non_production_keys=True,
                max_total_bundle_bytes=128,
            )
            self.assertEqual(v_bytes["overall_verdict"], "FAIL")
            self.assertTrue(any("BUNDLE_TOTAL_BYTES_EXCEEDED" in e for e in v_bytes["errors"]))

            # Excessive directory depth rejected fail-closed
            deep = bundle_dir / "a" / "b" / "c"
            deep.mkdir(parents=True)
            (deep / "leaf.txt").write_text("x", encoding="utf-8")
            v_depth = verifier.verify_bundle(
                bundle_dir=bundle_dir,
                trust_roots_path=trust_p,
                acceptance_policy_path=pol_p,
                allow_non_production_keys=True,
                max_dir_depth=2,
            )
            self.assertEqual(v_depth["overall_verdict"], "FAIL")
            self.assertTrue(any("BUNDLE_DIR_DEPTH_EXCEEDED" in e for e in v_depth["errors"]))

    def test_g04_independent_collector_guarantees_and_negative_controls(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle_dir, trust_p, pol_p, priv_p, _, _ = _build_collector_fixture(root)

            # 1. Collector refuses writing receipt when a monitored step failed (exit != 0)
            bad_step = collector.run_monitored_step(
                "sandbox_execution", [sys.executable, "-c", "raise SystemExit(2)"], timeout_sec=10
            )
            self.assertEqual(bad_step["status"], "failed")
            self.assertEqual(bad_step["exit_code"], 2)
            with self.assertRaises(ValueError):
                collector.write_execution_receipt(
                    bundle_dir,
                    [bad_step],
                    [{"path": "release_artifacts/zcc_container.sha256", "sha256": auth_fixtures.ZCC_SHA, "bytes": 10}],
                    auth_fixtures.POLICY_HASH,
                )

            # 2. Acceptance policy with require_independent_collector=True rejects minimal AKRIBEIA receipt without schema
            b_min = root / "min_receipt" / "release_artifacts"
            shutil.copytree(bundle_dir, b_min)
            (b_min / "workflow_execution_receipt.json").write_text(
                json.dumps(
                    {
                        "executed_workflows": [
                            {"id": "sandbox_execution", "status": "ok"},
                            {"id": "sandbox_attestation", "status": "ok"},
                            {"id": "manifest_signing", "status": "ok"},
                        ]
                    }
                ),
                encoding="utf-8",
            )
            producer.generate_authenticated_bundle(
                bundle_dir=b_min,
                private_key_path=priv_p,
                repository=auth_fixtures.REPO_NAME,
                source_commit=auth_fixtures.COMMIT_A,
                workload_contract_id=auth_fixtures.CONTRACT_SMOKE,
                git_ref="refs/heads/test-martyria",
                workload_profile="ci_smoke",
                evidence_classification="ci_smoke_local_qualification",
                zcc_sha256=auth_fixtures.ZCC_SHA,
                policy_hash=auth_fixtures.POLICY_HASH,
                gcc_sha256=auth_fixtures.GCC_SHA,
                signed_at_utc=auth_fixtures.SIGNED_AT,
            )
            v_min = verifier.verify_bundle(
                bundle_dir=b_min,
                trust_roots_path=trust_p,
                acceptance_policy_path=pol_p,
                allow_non_production_keys=True,
                reference_time_utc="2026-12-10T06:10:00Z",
            )
            self.assertEqual(v_min["overall_verdict"], "FAIL")
            self.assertTrue(any("MARTYRIA_INDEPENDENT_COLLECTOR_REQUIRED" in e for e in v_min["errors"]))

            # 3. Collector-observed artifact digest forged relative to manifest rejects
            b_forg = root / "forged_collector" / "release_artifacts"
            shutil.copytree(bundle_dir, b_forg)
            wf = json.loads((b_forg / "workflow_execution_receipt.json").read_text(encoding="utf-8"))
            wf["observed_artifacts"][0]["sha256"] = "sha256:" + "0" * 64
            (b_forg / "workflow_execution_receipt.json").write_text(json.dumps(wf, indent=2), encoding="utf-8")
            producer.generate_authenticated_bundle(
                bundle_dir=b_forg,
                private_key_path=priv_p,
                repository=auth_fixtures.REPO_NAME,
                source_commit=auth_fixtures.COMMIT_A,
                workload_contract_id=auth_fixtures.CONTRACT_SMOKE,
                git_ref="refs/heads/test-martyria",
                workload_profile="ci_smoke",
                evidence_classification="ci_smoke_local_qualification",
                zcc_sha256=auth_fixtures.ZCC_SHA,
                policy_hash=auth_fixtures.POLICY_HASH,
                gcc_sha256=auth_fixtures.GCC_SHA,
                signed_at_utc=auth_fixtures.SIGNED_AT,
            )
            v_forg = verifier.verify_bundle(
                bundle_dir=b_forg,
                trust_roots_path=trust_p,
                acceptance_policy_path=pol_p,
                allow_non_production_keys=True,
                reference_time_utc="2026-12-10T06:10:00Z",
            )
            self.assertEqual(v_forg["overall_verdict"], "FAIL")
            self.assertTrue(any("MARTYRIA_COLLECTOR_ARTIFACT_MISMATCH" in e for e in v_forg["errors"]))

    def test_g05_ast_zero_producer_or_collector_imports(self):
        tree = ast.parse((TOOLS_DIR / "sphragis_independent_verify.py").read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        forbidden = {
            "sign_release_artifacts",
            "verify_release_artifacts",
            "sphragis_provenance",
            "sphragis_evidence_collector",
            "sandbox_attestation",
            "chimera_mutagen_daemon",
            "sandbox_entrypoint",
        }
        self.assertEqual(imported & forbidden, set())


if __name__ == "__main__":
    unittest.main()
