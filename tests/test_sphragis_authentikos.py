#!/usr/bin/env python3
"""
ZKAEDI SPHRAGIS OMEGA I — Preregistered Positive & Defensive Negative Control Suite (G05).
"""
from __future__ import annotations

import ast
import copy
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
VERIFIER_PATH = TOOLS_DIR / "sphragis_independent_verify.py"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import sign_release_artifacts
import sphragis_provenance
import sphragis_independent_verify
import verify_release_artifacts

COMMIT_A = "9129ab54d6007c62cb624096894db2468a5f7e7b"
REPO_NAME = "invariantzkaedi/zcc-bootstrap-compiler"
CONTRACT_SMOKE = "voxel-graveyard-ci-smoke-4pass-v1"
POLICY_HASH = "sha256:548b03136b15c24decbd755069e267d389509c166ab79370537591693693876a"
ZCC_SHA = "sha256:" + "1" * 64
GCC_SHA = "sha256:" + "2" * 64
SIGNED_AT = "2026-12-10T06:00:00Z"


def _generate_ephemeral_keypair(ext_dir: Path, name: str = "ephem") -> tuple[Path, Path, str]:
    priv_p = ext_dir / f"{name}_priv.pem"
    pub_p = ext_dir / f"{name}_pub.pem"
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        priv = Ed25519PrivateKey.generate()
        priv_p.write_bytes(
            priv.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        )
        pub_bytes = priv.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        pub_p.write_bytes(pub_bytes)
    except ImportError:
        ossl = sphragis_provenance._find_openssl_bin()
        if not ossl:
            raise RuntimeError("No Ed25519 keygen backend available")
        subprocess.run(
            [ossl, "genpkey", "-algorithm", "Ed25519", "-out", str(priv_p)],
            check=True,
            capture_output=True,
            timeout=15,
        )
        subprocess.run(
            [ossl, "pkey", "-in", str(priv_p), "-pubout", "-out", str(pub_p)],
            check=True,
            capture_output=True,
            timeout=15,
        )
        pub_bytes = pub_p.read_bytes()
    if os.name == "posix":
        os.chmod(priv_p, 0o600)
    kid = sphragis_provenance.derive_key_id_from_public_pem(pub_bytes)
    return priv_p, pub_p, kid


def _write_trust_roots(
    path: Path,
    pub_pem_str: str,
    kid: str,
    status: str = "active",
    not_before: str = "2026-12-01T00:00:00Z",
    not_after: str = "2027-12-01T00:00:00Z",
    allowed_repos: list[str] | None = None,
    revocation_reason: str | None = None,
) -> None:
    entry: dict = {
        "key_id": kid,
        "public_key_pem": pub_pem_str,
        "status": status,
        "not_before_utc": not_before,
        "not_after_utc": not_after,
        "allowed_repositories": [REPO_NAME] if allowed_repos is None else allowed_repos,
        "non_production_allowed": True,
    }
    if status == "revoked":
        entry["revoked_at_utc"] = "2026-12-10T06:05:00Z"
        entry["revocation_reason"] = revocation_reason or "preregistered_revocation_control"
    doc = {
        "schema": "zkaedi.sphragis.trust-roots.v1",
        "trusted_keys": [entry],
    }
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")


def _create_signed_fixture(root_tmp: Path) -> tuple[Path, Path, Path, Path, str]:
    key_dir = root_tmp / "external_keys"
    key_dir.mkdir(parents=True, exist_ok=True)
    priv_p, pub_p, kid = _generate_ephemeral_keypair(key_dir, "primary")

    trust_p = root_tmp / "external_trust_roots.json"
    _write_trust_roots(trust_p, pub_p.read_text(encoding="ascii"), kid)

    bundle_dir = root_tmp / "bundle_ws" / "release_artifacts"
    bundle_dir.mkdir(parents=True, exist_ok=True)

    chimera = {
        "status": "ok",
        "sandbox_mode": True,
        "policy_hash": POLICY_HASH,
        "workload_profile": "ci_smoke",
        "workload_contract_id": CONTRACT_SMOKE,
        "evidence_classification": "ci_smoke_local_qualification",
        "generations_requested": 3,
        "generations_completed": 3,
        "baseline_checksum": 8021013079935326793,
        "duration_ms": 19000,
        "observations": [
            {"id": "baseline", "wall_time_s": 6.68},
            {"id": "gen1", "wall_time_s": 2.62},
            {"id": "gen2", "wall_time_s": 2.67},
            {"id": "gen3", "wall_time_s": 6.58},
        ],
        "within_10s_policy_budget": True,
    }
    attestation = {
        "status": "ok",
        "sandbox_mode": True,
        "network_probe_performed": True,
        "network_reachable": False,
        "secrets_detected": False,
        "local_network_override_used": False,
        "policy_hash": POLICY_HASH,
        "compiler_provenance": {
            "compiler_command": "gcc",
            "compiler_path": "/usr/bin/gcc",
            "compiler_version": "gcc (Debian 12.2.0-14+deb12u1) 12.2.0",
            "compiler_sha256": GCC_SHA,
        },
    }
    wf_receipt = {
        "executed_workflows": [
            {"id": "sandbox_execution", "status": "ok"},
            {"id": "sandbox_attestation", "status": "ok"},
            {"id": "manifest_signing", "status": "ok"},
        ]
    }
    (bundle_dir / "chimera_run_report.json").write_text(json.dumps(chimera, indent=2) + "\n", encoding="utf-8")
    (bundle_dir / "sandbox_attestation.json").write_text(json.dumps(attestation, indent=2) + "\n", encoding="utf-8")
    (bundle_dir / "zcc_container.sha256").write_text(f"{ZCC_SHA[7:]}  /app/zcc\n", encoding="utf-8")
    (bundle_dir / "workflow_execution_receipt.json").write_text(json.dumps(wf_receipt, indent=2) + "\n", encoding="utf-8")

    sphragis_provenance.generate_authenticated_bundle(
        bundle_dir=bundle_dir,
        private_key_path=priv_p,
        repository=REPO_NAME,
        source_commit=COMMIT_A,
        workload_contract_id=CONTRACT_SMOKE,
        git_ref="refs/heads/test-authentikos",
        workload_profile="ci_smoke",
        evidence_classification="ci_smoke_local_qualification",
        zcc_sha256=ZCC_SHA,
        policy_hash=POLICY_HASH,
        gcc_sha256=GCC_SHA,
        gcc_version="gcc 12.2.0",
        non_production_key=True,
        signed_at_utc=SIGNED_AT,
    )
    return bundle_dir, trust_p, priv_p, pub_p, kid


def _verify(bundle_dir: Path, trust_p: Path | None, **overrides) -> dict:
    kwargs = {
        "bundle_dir": bundle_dir,
        "trust_roots_path": trust_p,
        "expected_repo": REPO_NAME,
        "expected_commit": COMMIT_A,
        "expected_workload_contract": CONTRACT_SMOKE,
        "expected_zcc_sha256": ZCC_SHA,
        "expected_policy_hash": POLICY_HASH,
        "max_runtime_seconds": 10.0,
        "expected_observations": ["baseline", "gen1", "gen2", "gen3"],
        "expected_workflows": ["sandbox_execution", "sandbox_attestation", "manifest_signing"],
        "reference_time_utc": "2026-12-10T06:10:00Z",
        "allow_non_production_keys": True,
        "allow_legacy_unauthenticated": False,
        "crypto_backend": "auto",
    }
    kwargs.update(overrides)
    return sphragis_independent_verify.verify_bundle(**kwargs)


class TestSphragisAuthentikos(unittest.TestCase):
    def test_pc01_valid_authenticated_bundle_and_v2_local_verifier(self):
        with tempfile.TemporaryDirectory() as td:
            bundle_dir, trust_p, _, _, _ = _create_signed_fixture(Path(td))
            v = _verify(bundle_dir, trust_p)
            self.assertEqual(v["content_integrity"], "PASS", v["errors"])
            self.assertEqual(v["cryptographic_authentication"], "PASS", v["errors"])
            self.assertEqual(v["build_provenance"], "PASS", v["errors"])
            self.assertEqual(v["overall_verdict"], "AUTHENTICATED_PROVENANCE_PASS", v["errors"])

            old_cwd = os.getcwd()
            try:
                os.chdir(bundle_dir.parent)
                self.assertEqual(verify_release_artifacts.verify_manifest(), 0)
            finally:
                os.chdir(old_cwd)

    def test_pc02_rotated_historical_key_within_validity_window(self):
        with tempfile.TemporaryDirectory() as td:
            bundle_dir, trust_p, _, pub_p, kid = _create_signed_fixture(Path(td))
            _write_trust_roots(
                trust_p,
                pub_p.read_text(encoding="ascii"),
                kid,
                status="rotated",
                not_before="2026-12-01T00:00:00Z",
                not_after="2026-12-15T00:00:00Z",
            )
            v = _verify(bundle_dir, trust_p, reference_time_utc="2027-02-01T00:00:00Z")
            self.assertEqual(v["overall_verdict"], "AUTHENTICATED_PROVENANCE_PASS", v["errors"])

    def test_pc03_legacy_v1_bundle_compat_labeled_unauthenticated(self):
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td) / "legacy"
            ra = ws / "release_artifacts"
            ra.mkdir(parents=True)
            (ra / "chimera_run_report.json").write_text('{"status": "ok"}\n', encoding="utf-8")
            old_cwd = os.getcwd()
            try:
                os.chdir(ws)
                sign_release_artifacts.generate_manifest()
            finally:
                os.chdir(old_cwd)

            v_strict = sphragis_independent_verify.verify_bundle(bundle_dir=ra)
            self.assertEqual(v_strict["overall_verdict"], "REJECTED_LEGACY_UNAUTHENTICATED")
            self.assertEqual(v_strict["content_integrity"], "PASS")
            self.assertEqual(v_strict["cryptographic_authentication"], "FAIL")

            v_compat = sphragis_independent_verify.verify_bundle(
                bundle_dir=ra, allow_legacy_unauthenticated=True
            )
            self.assertEqual(v_compat["overall_verdict"], "CONTENT_INTEGRITY_ONLY_LEGACY_UNAUTHENTICATED")
            self.assertEqual(v_compat["content_integrity"], "PASS")
            self.assertEqual(v_compat["cryptographic_authentication"], "UNAUTHENTICATED_LEGACY")
            self.assertEqual(v_compat["build_provenance"], "UNAUTHENTICATED_LEGACY")

    def test_pc04_verifier_ast_zero_producer_imports(self):
        tree = ast.parse(VERIFIER_PATH.read_text(encoding="utf-8"))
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
            "sandbox_attestation",
            "chimera_mutagen_daemon",
            "sandbox_entrypoint",
        }
        self.assertEqual(imported & forbidden, set())

    def test_nc01_to_nc20_defensive_negative_controls(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            base_bundle, base_trust, base_priv, base_pub, base_kid = _create_signed_fixture(root / "base")

            # Helper to clone fresh signed bundle + trust roots
            def clone_case(name: str) -> tuple[Path, Path]:
                cdir = root / name
                shutil.copytree(base_bundle.parent, cdir / "bundle_ws")
                tcopy = cdir / "trust_roots.json"
                shutil.copy2(base_trust, tcopy)
                return cdir / "bundle_ws" / "release_artifacts", tcopy

            # NC-01 tampered artifact byte
            b, t = clone_case("nc01")
            p = b / "sandbox_attestation.json"
            p.write_text(p.read_text(encoding="utf-8").replace("Debian", "Dabian"), encoding="utf-8")
            v = _verify(b, t)
            self.assertEqual(v["content_integrity"], "FAIL")
            self.assertEqual(v["overall_verdict"], "FAIL")

            # NC-02 tampered manifest without re-signing
            b, t = clone_case("nc02")
            mp = b / "manifest.json"
            m = json.loads(mp.read_text(encoding="utf-8"))
            m["signed_at_utc"] = "2026-12-10T06:00:01Z"
            mp.write_text(json.dumps(m, indent=2), encoding="utf-8")
            v = _verify(b, t)
            self.assertEqual(v["cryptographic_authentication"], "FAIL")
            self.assertEqual(v["overall_verdict"], "FAIL")

            # NC-03 corrupted Ed25519 signature bytes
            b, t = clone_case("nc03")
            sp = b / "manifest.sig.json"
            sig = json.loads(sp.read_text(encoding="utf-8"))
            sig["signature_b64"] = ("B" if sig["signature_b64"][0] != "B" else "C") + sig["signature_b64"][1:]
            sp.write_text(json.dumps(sig, indent=2), encoding="utf-8")
            v = _verify(b, t)
            self.assertEqual(v["cryptographic_authentication"], "FAIL")

            # NC-04 untrusted key ID
            b, t = clone_case("nc04")
            other_dir = root / "other_key"
            other_dir.mkdir()
            _, other_pub, other_kid = _generate_ephemeral_keypair(other_dir, "other")
            _write_trust_roots(t, other_pub.read_text(encoding="ascii"), other_kid)
            v = _verify(b, t)
            self.assertEqual(v["cryptographic_authentication"], "FAIL")
            self.assertTrue(any("UNTRUSTED_KEY_ID" in e for e in v["errors"]))

            # NC-05 self-supplied public key inside manifest or sig
            b, t = clone_case("nc05")
            sp = b / "manifest.sig.json"
            sig = json.loads(sp.read_text(encoding="utf-8"))
            sig["public_key_pem"] = base_pub.read_text(encoding="ascii")
            sp.write_text(json.dumps(sig, indent=2), encoding="utf-8")
            v = _verify(b, t)
            self.assertEqual(v["cryptographic_authentication"], "FAIL")
            self.assertTrue(any("SELF_EMBEDDED_KEY_FORBIDDEN" in e for e in v["errors"]))

            # NC-06 trust_roots.json placed inside bundle_dir
            b, _ = clone_case("nc06")
            inside_t = b / "trust_roots.json"
            shutil.copy2(base_trust, inside_t)
            v = _verify(b, inside_t)
            self.assertEqual(v["cryptographic_authentication"], "FAIL")
            self.assertTrue(any("TRUST_ROOTS_MUST_BE_OUTSIDE_BUNDLE" in e for e in v["errors"]))

            # NC-07 revoked key rejected
            b, t = clone_case("nc07")
            _write_trust_roots(t, base_pub.read_text(encoding="ascii"), base_kid, status="revoked")
            v = _verify(b, t)
            self.assertEqual(v["cryptographic_authentication"], "FAIL")
            self.assertTrue(any("KEY_REVOKED" in e for e in v["errors"]))

            # NC-08 expired active key rejected
            b, t = clone_case("nc08")
            _write_trust_roots(
                t,
                base_pub.read_text(encoding="ascii"),
                base_kid,
                status="active",
                not_before="2026-12-01T00:00:00Z",
                not_after="2026-12-10T06:05:00Z",
            )
            v = _verify(b, t, reference_time_utc="2026-12-11T00:00:00Z")
            self.assertEqual(v["cryptographic_authentication"], "FAIL")

            # NC-09 missing trust roots
            v = _verify(base_bundle, None)
            self.assertEqual(v["cryptographic_authentication"], "FAIL")
            self.assertTrue(any("MISSING_EXTERNAL_TRUST_ROOTS" in e for e in v["errors"]))

            # NC-10 duplicate/ambiguous key_id in trust_roots.json
            b, t = clone_case("nc10")
            tdoc = json.loads(t.read_text(encoding="utf-8"))
            tdoc["trusted_keys"].append(copy.deepcopy(tdoc["trusted_keys"][0]))
            t.write_text(json.dumps(tdoc, indent=2), encoding="utf-8")
            v = _verify(b, t)
            self.assertEqual(v["cryptographic_authentication"], "FAIL")
            self.assertTrue(any("AMBIGUOUS_DUPLICATE_TRUST_ROOT_KEY_ID" in e for e in v["errors"]))

            # NC-11 non-production key rejected without opt-in flag
            v = _verify(base_bundle, base_trust, allow_non_production_keys=False)
            self.assertEqual(v["cryptographic_authentication"], "FAIL")
            self.assertTrue(any("NON_PRODUCTION_KEY_REJECTED" in e for e in v["errors"]))

            # NC-12 wrong expected commit SHA
            v = _verify(base_bundle, base_trust, expected_commit="a" * 40)
            self.assertEqual(v["cryptographic_authentication"], "PASS")
            self.assertEqual(v["build_provenance"], "FAIL")
            self.assertTrue(any("PROVENANCE_COMMIT_MISMATCH" in e for e in v["errors"]))

            # NC-13 wrong repository
            v = _verify(base_bundle, base_trust, expected_repo="other/repo")
            self.assertEqual(v["cryptographic_authentication"], "FAIL")
            self.assertEqual(v["build_provenance"], "FAIL")

            # NC-14 wrong workload contract ID
            v = _verify(base_bundle, base_trust, expected_workload_contract="voxel-graveyard-extended-7pass-v1")
            self.assertEqual(v["build_provenance"], "FAIL")

            # NC-15 F03 ZCC vs reference GCC digest confusion
            v = _verify(base_bundle, base_trust, expected_zcc_sha256=GCC_SHA)
            self.assertEqual(v["build_provenance"], "FAIL")
            self.assertTrue(any("F03_" in e for e in v["errors"]))

            # NC-16 F02 spoofed timing boolean with >10s timing (re-signed by trusted key to isolate F02 check)
            c16 = root / "nc16" / "bundle_ws" / "release_artifacts"
            shutil.copytree(base_bundle, c16)
            ch = json.loads((c16 / "chimera_run_report.json").read_text(encoding="utf-8"))
            ch["observations"][0]["wall_time_s"] = 10.45
            ch["within_10s_policy_budget"] = True
            (c16 / "chimera_run_report.json").write_text(json.dumps(ch, indent=2) + "\n", encoding="utf-8")
            sphragis_provenance.generate_authenticated_bundle(
                bundle_dir=c16,
                private_key_path=base_priv,
                repository=REPO_NAME,
                source_commit=COMMIT_A,
                workload_contract_id=CONTRACT_SMOKE,
                git_ref="refs/heads/test-authentikos",
                workload_profile="ci_smoke",
                evidence_classification="ci_smoke_local_qualification",
                zcc_sha256=ZCC_SHA,
                policy_hash=POLICY_HASH,
                gcc_sha256=GCC_SHA,
                non_production_key=True,
                signed_at_utc=SIGNED_AT,
            )
            v = _verify(c16, base_trust)
            self.assertEqual(v["content_integrity"], "PASS")
            self.assertEqual(v["cryptographic_authentication"], "PASS")
            self.assertEqual(v["build_provenance"], "FAIL")
            self.assertTrue(any("F02_TIMING_BUDGET_EXCEEDED" in e for e in v["errors"]))

            # NC-17 F04 missing expected observation identity in verifier expectation
            v = _verify(base_bundle, base_trust, expected_observations=["baseline", "gen1", "gen2", "gen4"])
            self.assertEqual(v["build_provenance"], "FAIL")
            self.assertTrue(any("F04_" in e for e in v["errors"]))

            # NC-18 unlisted rogue file / symlink in bundle
            b, t = clone_case("nc18")
            (b / "rogue.json").write_text("{}\n", encoding="utf-8")
            v = _verify(b, t)
            self.assertEqual(v["content_integrity"], "FAIL")
            self.assertEqual(v["overall_verdict"], "FAIL")

            # NC-19 legacy v1 rejected in strict mode
            ws19 = root / "nc19" / "release_artifacts"
            ws19.mkdir(parents=True)
            (ws19 / "chimera_run_report.json").write_text('{"status":"ok"}\n', encoding="utf-8")
            old_cwd = os.getcwd()
            try:
                os.chdir(ws19.parent)
                sign_release_artifacts.generate_manifest()
            finally:
                os.chdir(old_cwd)
            v = sphragis_independent_verify.verify_bundle(bundle_dir=ws19)
            self.assertEqual(v["overall_verdict"], "REJECTED_LEGACY_UNAUTHENTICATED")

            # NC-20 producer refuses private key placed inside bundle or repo
            bad_key_inside_bundle = b / "leaked.pem"
            bad_key_inside_bundle.write_text(base_priv.read_text(encoding="ascii"), encoding="ascii")
            if os.name == "posix":
                os.chmod(bad_key_inside_bundle, 0o600)
            with self.assertRaises(ValueError):
                sphragis_provenance.generate_authenticated_bundle(
                    bundle_dir=b,
                    private_key_path=bad_key_inside_bundle,
                    repository=REPO_NAME,
                    source_commit=COMMIT_A,
                    workload_contract_id=CONTRACT_SMOKE,
                    git_ref="refs/heads/test-authentikos",
                    workload_profile="ci_smoke",
                    evidence_classification="ci_smoke_local_qualification",
                    zcc_sha256=ZCC_SHA,
                    policy_hash=POLICY_HASH,
                )


if __name__ == "__main__":
    unittest.main()
