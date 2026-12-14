#!/usr/bin/env python3
"""
ZKAEDI SPHRAGIS OMEGA IV (EPIPHANEIA) — Hosted Activation Readiness & Verification
Adapter Qualification Suite (`M-01`..`M-07`, `MT-01`..`MT-07`).

Zero bare `assert` statements (`python -O -B` safe).
"""
from __future__ import annotations

import ast
import hashlib
import json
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

import sphragis_evidence_collector as collector
import sphragis_hosted_attestation_adapter as hosted_adapter
import sphragis_independent_verify as verifier
import sphragis_provenance as producer
import test_sphragis_authentikos as auth_fixtures
import test_sphragis_martyria as martyria_fixtures

WORKFLOW_REF = f"{auth_fixtures.REPO_NAME}/.github/workflows/sandbox-pilot.yml"


def _synthetic_gh_attestation_payload(
    *,
    subject_path: str,
    subject_sha256_hex: str,
    repo: str = auth_fixtures.REPO_NAME,
    commit: str = auth_fixtures.COMMIT_A,
    workflow_ref: str = f"{WORKFLOW_REF}@refs/heads/main",
    oidc_issuer: str = "https://token.actions.githubusercontent.com",
    predicate_type: str = "https://slsa.dev/provenance/v1",
) -> bytes:
    records = [
        {
            "verificationResult": {
                "signature": {
                    "certificate": {
                        "issuer": oidc_issuer,
                        "subjectAlternativeName": f"https://github.com/{workflow_ref}",
                        "buildSignerURI": f"https://github.com/{workflow_ref}",
                        "sourceRepositoryURI": f"https://github.com/{repo}",
                        "sourceRepositoryDigest": commit,
                    }
                },
                "statement": {
                    "_type": "https://in-toto.io/Statement/v1",
                    "predicateType": predicate_type,
                    "subject": [
                        {
                            "name": subject_path,
                            "digest": {"sha256": subject_sha256_hex},
                        }
                    ],
                },
            }
        }
    ]
    return json.dumps(records).encode("utf-8")


def _build_synthetic_hosted_receipt(
    bundle_dir: Path,
    *,
    repo: str = auth_fixtures.REPO_NAME,
    commit: str = auth_fixtures.COMMIT_A,
    workflow: str = WORKFLOW_REF,
    drop_subject: str | None = None,
    tamper_digest_subject: str | None = None,
) -> dict:
    manifest = json.loads((bundle_dir / "manifest.json").read_text(encoding="utf-8"))
    verified_subjects = []
    subjects_iter = list(manifest["artifacts"]) + [
        {
            "path": f"{bundle_dir.name}/manifest.json",
            "sha256": "sha256:" + hashlib.sha256((bundle_dir / "manifest.json").read_bytes()).hexdigest(),
        }
    ]
    for item in subjects_iter:
        rel = item["path"]
        if drop_subject and rel == drop_subject:
            continue
        hex_digest = item["sha256"][7:] if item["sha256"].startswith("sha256:") else item["sha256"]
        if tamper_digest_subject and rel == tamper_digest_subject:
            hex_digest = ("0" if hex_digest[0] != "0" else "1") + hex_digest[1:]
        raw = _synthetic_gh_attestation_payload(
            subject_path=rel,
            subject_sha256_hex=hex_digest,
            repo=repo,
            commit=commit,
            workflow_ref=f"{workflow}@refs/heads/main",
        )
        parsed = hosted_adapter.parse_gh_attestation_verify_json(
            raw,
            expected_repo=repo,
            expected_commit=commit,
            expected_signer_workflow=workflow,
            subject_path=rel,
            subject_sha256_hex=hex_digest,
        )
        verified_subjects.append(parsed)

    return {
        "schema": hosted_adapter.HOSTED_RECEIPT_SCHEMA_V1,
        "verifier_tool": "gh attestation verify",
        "verified_at_utc": "2026-12-10T07:30:00Z",
        "repository": repo,
        "source_commit": commit.lower(),
        "signer_workflow": workflow,
        "oidc_issuer": hosted_adapter.DEFAULT_OIDC_ISSUER,
        "predicate_type": hosted_adapter.SLSA_PREDICATE_V1,
        "includes_manifest_subject": drop_subject != f"{bundle_dir.name}/manifest.json",
        "gh_exit_code": 0,
        "all_subjects_verified": drop_subject is None and tamper_digest_subject is None,
        "verified_subjects": verified_subjects,
        "errors": [],
    }


def _build_hosted_origin_bundle(
    root: Path,
    *,
    execution_origin: str = "github_hosted_runner",
    omit_ed25519_sig: bool = False,
) -> tuple[Path, Path, Path, Path]:
    ext_keys = root / "ext_keys"
    ext_keys.mkdir(parents=True, exist_ok=True)
    priv_p, pub_p, kid = auth_fixtures._generate_ephemeral_keypair(ext_keys, "epiphaneia")

    trust_p = root / "trust_roots.json"
    martyria_fixtures._write_keyed_trust_roots(
        trust_p, pub_p.read_text(encoding="ascii"), kid, key_class="production", non_prod_allowed=False
    )

    pol_p = root / "acceptance_policy_hosted.json"
    martyria_fixtures._write_acceptance_policy(
        pol_p,
        mode="hosted_operational",
        require_collector=True,
        require_hosted=True,
        expected_workflow_ref=WORKFLOW_REF,
    )

    bundle_dir = root / "ws" / "release_artifacts"
    bundle_dir.mkdir(parents=True, exist_ok=True)

    chimera = {
        "status": "ok",
        "sandbox_mode": True,
        "policy_hash": auth_fixtures.POLICY_HASH,
        "workload_profile": "ci_smoke",
        "workload_contract_id": auth_fixtures.CONTRACT_SMOKE,
        "baseline_checksum": 8021013079935326793,
        "generations_requested": 3,
        "generations_completed": 3,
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

    steps_dir = root / "collector_steps"
    steps_dir.mkdir(parents=True, exist_ok=True)
    for idx, sid in enumerate(("sandbox_execution", "sandbox_attestation", "manifest_signing")):
        proc = subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "sphragis_evidence_collector.py"),
                "run-step",
                "--id",
                sid,
                "--out",
                str(steps_dir / f"{idx}_{sid}.json"),
                "--",
                sys.executable,
                "-c",
                f"print('{sid}_ok')",
            ],
            capture_output=True,
            text=True,
            timeout=20,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Collector CLI run-step failed: {proc.stderr}")

    fin_cmd = [
        sys.executable,
        str(REPO_ROOT / "sphragis_evidence_collector.py"),
        "finalize-receipt",
        "--bundle-dir",
        str(bundle_dir),
        "--steps",
        str(steps_dir / "0_sandbox_execution.json"),
        str(steps_dir / "1_sandbox_attestation.json"),
        str(steps_dir / "2_manifest_signing.json"),
        "--policy-hash",
        auth_fixtures.POLICY_HASH,
        "--workload-contract",
        auth_fixtures.CONTRACT_SMOKE,
        "--execution-origin",
        execution_origin,
        "--repository",
        auth_fixtures.REPO_NAME,
        "--commit",
        auth_fixtures.COMMIT_A,
        "--workflow-ref",
        WORKFLOW_REF,
    ]
    fin_proc = subprocess.run(fin_cmd, capture_output=True, text=True, timeout=20)
    if fin_proc.returncode != 0:
        raise RuntimeError(f"Collector CLI finalize-receipt failed: {fin_proc.stderr}")

    if omit_ed25519_sig:
        producer.generate_hosted_oidc_only_bundle(
            bundle_dir=bundle_dir,
            repository=auth_fixtures.REPO_NAME,
            source_commit=auth_fixtures.COMMIT_A,
            workload_contract_id=auth_fixtures.CONTRACT_SMOKE,
            zcc_sha256=auth_fixtures.ZCC_SHA,
            policy_hash=auth_fixtures.POLICY_HASH,
            gcc_sha256=auth_fixtures.GCC_SHA,
            gcc_version="gcc 12.2.0",
            signed_at_utc=auth_fixtures.SIGNED_AT,
        )
    else:
        producer.generate_authenticated_bundle(
            bundle_dir=bundle_dir,
            private_key_path=priv_p,
            repository=auth_fixtures.REPO_NAME,
            source_commit=auth_fixtures.COMMIT_A,
            workload_contract_id=auth_fixtures.CONTRACT_SMOKE,
            git_ref="refs/heads/test-epiphaneia",
            workload_profile="ci_smoke",
            evidence_classification="ci_smoke_local_qualification",
            zcc_sha256=auth_fixtures.ZCC_SHA,
            policy_hash=auth_fixtures.POLICY_HASH,
            gcc_sha256=auth_fixtures.GCC_SHA,
            gcc_version="gcc 12.2.0",
            non_production_key=False,
            signed_at_utc=auth_fixtures.SIGNED_AT,
        )

    return bundle_dir, trust_p, pol_p, root


class TestSphragisEpiphaneia(unittest.TestCase):
    def test_m01_mt04_collector_cli_and_bounded_pipe_truncation(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # Small max_stream_bytes triggers bounded truncation while hashing full stdout bytes
            step = collector.run_monitored_step(
                "stream_bound_test",
                [sys.executable, "-c", "import sys; sys.stdout.write('A' * 4096)"],
                timeout_sec=15.0,
                max_stream_bytes=256,
            )
            self.assertEqual(step["status"], "ok")
            self.assertEqual(step["exit_code"], 0)
            self.assertEqual(step["stdout_total_bytes"], 4096)
            self.assertTrue(step["stdout_truncated"])
            self.assertEqual(step["stdout_sha256"], "sha256:" + hashlib.sha256(b"A" * 4096).hexdigest())

            # Full bundle generated through CLI `run-step` + `finalize-receipt`
            bundle_dir, trust_p, pol_p, ext_root = _build_hosted_origin_bundle(root, execution_origin="github_hosted_runner")
            receipt_obj = json.loads((bundle_dir / "workflow_execution_receipt.json").read_text(encoding="utf-8"))
            self.assertEqual(receipt_obj["collector_version"], "1.1.0")
            self.assertEqual(receipt_obj["execution_context"]["execution_origin"], "github_hosted_runner")

            hosted_receipt_path = ext_root / "hosted_attestation_receipt.json"
            hr = _build_synthetic_hosted_receipt(bundle_dir)
            hosted_receipt_path.write_text(json.dumps(hr, indent=2) + "\n", encoding="utf-8")

            # Unauthenticated receipt MUST fail closed without explicit synthetic opt-in (`EP-01`)
            v_unauth = verifier.verify_bundle(
                bundle_dir=bundle_dir,
                trust_roots_path=trust_p,
                acceptance_policy_path=pol_p,
                hosted_attestation_receipt_path=hosted_receipt_path,
                reference_time_utc="2026-12-10T06:10:00Z",
            )
            self.assertEqual(v_unauth["overall_verdict"], "FAIL")
            self.assertTrue(any("EP01_UNAUTHENTICATED_HOSTED_RECEIPT_REJECTED" in e for e in v_unauth["errors"]))

            # With explicit synthetic opt-in, verifier NEVER claims HOSTED_OPERATIONAL_AUTHENTICATED (`EP-01`)
            v = verifier.verify_bundle(
                bundle_dir=bundle_dir,
                trust_roots_path=trust_p,
                acceptance_policy_path=pol_p,
                hosted_attestation_receipt_path=hosted_receipt_path,
                allow_synthetic_hosted_receipt_fixture=True,
                reference_time_utc="2026-12-10T06:10:00Z",
            )
            self.assertEqual(v["schema"], "zkaedi.sphragis.verification_verdict.v4")
            self.assertEqual(v["overall_verdict"], "SYNTHETIC_FIXTURE_PASS_NOT_HOSTED_AUTHENTICATED", v["errors"])
            self.assertEqual(v["qualification_verdict"], "SYNTHETIC_HOSTED_FIXTURE_ACCEPTED_NOT_AUTHENTICATED")
            self.assertEqual(v["hosted_attestation"], "SYNTHETIC_FIXTURE_ONLY_NOT_CRYPTOGRAPHICALLY_VERIFIED")
            self.assertEqual(v["hosted_cryptographic_verification"], "NOT_EXECUTED_SYNTHETIC_FIXTURE")
            self.assertEqual(v["hosted_verification_source"], "synthetic_unauthenticated_receipt_fixture")
            self.assertEqual(v["execution_origin"], "github_hosted_runner")
            self.assertEqual(v["local_ed25519_authentication"], "PASS")
            # MT-06 verifier & policy hashes populated
            self.assertTrue(v["verifier_self_sha256"].startswith("sha256:"))
            self.assertTrue(v["acceptance_policy_sha256"].startswith("sha256:"))
            self.assertTrue(v["trust_roots_sha256"].startswith("sha256:"))
            self.assertTrue(v["hosted_attestation_receipt_sha256"].startswith("sha256:"))

    def test_m04_hosted_oidc_only_without_permanent_ed25519_key(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle_dir, _, pol_p, ext_root = _build_hosted_origin_bundle(
                root, execution_origin="github_hosted_runner", omit_ed25519_sig=True
            )
            hosted_receipt_path = ext_root / "hosted_attestation_receipt.json"
            hr = _build_synthetic_hosted_receipt(bundle_dir)
            hosted_receipt_path.write_text(json.dumps(hr, indent=2) + "\n", encoding="utf-8")

            # Without --allow-hosted-oidc-only, missing manifest.sig.json MUST fail closed
            v_reject = verifier.verify_bundle(
                bundle_dir=bundle_dir,
                acceptance_policy_path=pol_p,
                hosted_attestation_receipt_path=hosted_receipt_path,
                allow_synthetic_hosted_receipt_fixture=True,
                allow_hosted_oidc_only=False,
            )
            self.assertEqual(v_reject["overall_verdict"], "FAIL")

            # With --allow-hosted-oidc-only + explicit synthetic opt-in, synthetic verdict is clearly separated
            v_ok = verifier.verify_bundle(
                bundle_dir=bundle_dir,
                acceptance_policy_path=pol_p,
                hosted_attestation_receipt_path=hosted_receipt_path,
                allow_synthetic_hosted_receipt_fixture=True,
                allow_hosted_oidc_only=True,
            )
            self.assertEqual(v_ok["overall_verdict"], "SYNTHETIC_FIXTURE_PASS_NOT_HOSTED_AUTHENTICATED", v_ok["errors"])
            self.assertEqual(v_ok["qualification_verdict"], "SYNTHETIC_HOSTED_FIXTURE_ACCEPTED_NOT_AUTHENTICATED")
            self.assertEqual(v_ok["hosted_cryptographic_verification"], "NOT_EXECUTED_SYNTHETIC_FIXTURE")
            self.assertEqual(v_ok["local_ed25519_authentication"], "NOT_CONFIGURED_HOSTED_OIDC_ONLY")
            self.assertEqual(v_ok["key_class"], "hosted_oidc")
            self.assertEqual(v_ok["trust_root_key_id"], "oidc:sigstore")

    def test_m02_m05_mt02_hosted_adapter_and_incomplete_subject_rejection(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle_dir, trust_p, pol_p, ext_root = _build_hosted_origin_bundle(root, execution_origin="github_hosted_runner")

            # Direct adapter parser positive + negative controls (wrong repo / commit / issuer / digest)
            sub_hex = hashlib.sha256(b"payload").hexdigest()
            good_raw = _synthetic_gh_attestation_payload(subject_path="release_artifacts/chimera_run_report.json", subject_sha256_hex=sub_hex)
            parsed = hosted_adapter.parse_gh_attestation_verify_json(
                good_raw,
                expected_repo=auth_fixtures.REPO_NAME,
                expected_commit=auth_fixtures.COMMIT_A,
                expected_signer_workflow=WORKFLOW_REF,
                subject_path="release_artifacts/chimera_run_report.json",
                subject_sha256_hex=sub_hex,
            )
            self.assertTrue(parsed["attestation_verified"])

            for kwargs in (
                {"expected_repo": "other/repo"},
                {"expected_commit": "f" * 40},
                {"expected_signer_workflow": "invariantzkaedi/zcc-bootstrap-compiler/.github/workflows/evil.yml"},
                {"expected_oidc_issuer": "https://evil-issuer.example"},
                {"subject_sha256_hex": "0" * 64},
            ):
                base_kwargs = dict(
                    expected_repo=auth_fixtures.REPO_NAME,
                    expected_commit=auth_fixtures.COMMIT_A,
                    expected_signer_workflow=WORKFLOW_REF,
                    subject_path="release_artifacts/chimera_run_report.json",
                    subject_sha256_hex=sub_hex,
                    expected_oidc_issuer=hosted_adapter.DEFAULT_OIDC_ISSUER,
                )
                base_kwargs.update(kwargs)
                with self.assertRaises(ValueError):
                    hosted_adapter.parse_gh_attestation_verify_json(good_raw, **base_kwargs)

            # Missing even 1 manifested artifact in hosted_attestation_receipt MUST fail (`M-05`)
            hr_incomplete = _build_synthetic_hosted_receipt(bundle_dir, drop_subject="release_artifacts/zcc_container.sha256")
            hr_inc_path = ext_root / "hosted_incomplete.json"
            hr_inc_path.write_text(json.dumps(hr_incomplete, indent=2) + "\n", encoding="utf-8")
            v_inc = verifier.verify_bundle(
                bundle_dir=bundle_dir,
                trust_roots_path=trust_p,
                acceptance_policy_path=pol_p,
                hosted_attestation_receipt_path=hr_inc_path,
                reference_time_utc="2026-12-10T06:10:00Z",
            )
            self.assertEqual(v_inc["overall_verdict"], "FAIL")
            self.assertTrue(any("M05_HOSTED_ATTESTATION_MISSING_SUBJECT" in e for e in v_inc["errors"]))

            # Hosted receipt inside bundle rejected fail-closed
            inside_hr = bundle_dir / "hosted_inside.json"
            inside_hr.write_text(json.dumps(_build_synthetic_hosted_receipt(bundle_dir)) + "\n", encoding="utf-8")
            v_inside = verifier.verify_bundle(
                bundle_dir=bundle_dir,
                trust_roots_path=trust_p,
                acceptance_policy_path=pol_p,
                hosted_attestation_receipt_path=inside_hr,
                reference_time_utc="2026-12-10T06:10:00Z",
            )
            self.assertEqual(v_inside["overall_verdict"], "FAIL")
            self.assertTrue(any("HOSTED_RECEIPT_MUST_BE_OUTSIDE_BUNDLE" in e for e in v_inside["errors"]))

    def test_mt03_mt05_origin_and_workload_correctness_rejection(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # Local fixture claiming hosted_operational policy MUST fail (`MT-05`)
            bundle_dir, trust_p, pol_p, ext_root = _build_hosted_origin_bundle(root, execution_origin="local_fixture")
            hr_path = ext_root / "hosted_attestation_receipt.json"
            hr_path.write_text(json.dumps(_build_synthetic_hosted_receipt(bundle_dir), indent=2) + "\n", encoding="utf-8")

            v_loc = verifier.verify_bundle(
                bundle_dir=bundle_dir,
                trust_roots_path=trust_p,
                acceptance_policy_path=pol_p,
                hosted_attestation_receipt_path=hr_path,
                reference_time_utc="2026-12-10T06:10:00Z",
            )
            self.assertEqual(v_loc["overall_verdict"], "FAIL")
            self.assertTrue(any("MT05_LOCAL_FIXTURE_CANNOT_SATISFY_HOSTED_POLICY" in e for e in v_loc["errors"]))

            # Collector reconcile_chimera_correctness passes on valid report and raises on invalid MT-03 fields
            ok_rec = collector.reconcile_chimera_correctness(
                bundle_dir / "chimera_run_report.json",
                expected_observations=["baseline", "gen1", "gen2", "gen3"],
                max_runtime_seconds=10.0,
            )
            self.assertEqual(ok_rec["baseline_checksum"], 8021013079935326793)
            self.assertEqual(ok_rec["generations_completed"], 3)

            bad_cs_report = ext_root / "bad_checksum.json"
            bad_cs_report.write_text(
                json.dumps({"status": "ok", "baseline_checksum": "wrong_type"}),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                collector.reconcile_chimera_correctness(bad_cs_report)

            bad_gen_report = ext_root / "bad_generations.json"
            bad_gen_report.write_text(
                json.dumps({"status": "ok", "baseline_checksum": 123, "generations_requested": 3, "generations_completed": 1}),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                collector.reconcile_chimera_correctness(bad_gen_report)

            # Signed OIDC-only bundle carrying invalid MT-03 fields fails fail-closed in independent verifier
            bad_root = root / "bad_mt03"
            b_mt03, _, p_mt03, e_mt03 = _build_hosted_origin_bundle(bad_root, execution_origin="github_hosted_runner", omit_ed25519_sig=True)
            ch_mt03 = json.loads((b_mt03 / "chimera_run_report.json").read_text(encoding="utf-8"))
            ch_mt03["baseline_checksum"] = "wrong_type"
            ch_mt03["generations_completed"] = 1
            (b_mt03 / "chimera_run_report.json").write_text(json.dumps(ch_mt03, indent=2) + "\n", encoding="utf-8")
            producer.generate_hosted_oidc_only_bundle(
                bundle_dir=b_mt03,
                repository=auth_fixtures.REPO_NAME,
                source_commit=auth_fixtures.COMMIT_A,
                workload_contract_id=auth_fixtures.CONTRACT_SMOKE,
                zcc_sha256=auth_fixtures.ZCC_SHA,
                policy_hash=auth_fixtures.POLICY_HASH,
                gcc_sha256=auth_fixtures.GCC_SHA,
                gcc_version="gcc 12.2.0",
                signed_at_utc=auth_fixtures.SIGNED_AT,
            )
            hr_mt03 = e_mt03 / "hosted_mt03.json"
            hr_mt03.write_text(json.dumps(_build_synthetic_hosted_receipt(b_mt03), indent=2) + "\n", encoding="utf-8")
            v_mt03 = verifier.verify_bundle(
                bundle_dir=b_mt03,
                acceptance_policy_path=p_mt03,
                hosted_attestation_receipt_path=hr_mt03,
                allow_synthetic_hosted_receipt_fixture=True,
                allow_hosted_oidc_only=True,
            )
            self.assertEqual(v_mt03["overall_verdict"], "FAIL")
            self.assertTrue(any("MT03_INVALID_BASELINE_CHECKSUM" in e for e in v_mt03["errors"]))
            self.assertTrue(any("MT03_GENERATIONS_INCOMPLETE" in e for e in v_mt03["errors"]))

    def test_m07_verifier_ast_zero_repo_imports_and_non_activated_workflows(self):
        # Independent verifier MUST remain free of imports of repo producer/collector modules (`ZCC-EF-0`)
        v_src = (REPO_ROOT / "tools" / "sphragis_independent_verify.py").read_text(encoding="utf-8")
        tree = ast.parse(v_src)
        forbidden = {"sphragis_provenance", "sphragis_evidence_collector", "sphragis_hosted_attestation_adapter", "sandbox_attestation"}
        found_imports: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    found_imports.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                found_imports.add(node.module.split(".")[0])
        self.assertEqual(found_imports & forbidden, set())

        # Phase-aware governance check (G28 DIORTHOSIS / APO-03):
        # Prior to G08 hosted activation, sphragis-hosted-qualification.yml was absent;
        # post-G08, any active sphragis-*.yml workflow MUST enforce Model B least-privilege controls.
        from tests.test_sphragis_post_activation_contract import validate_active_sphragis_workflow
        wf_dir = REPO_ROOT / ".github" / "workflows"
        wf_files = sorted(p.name for p in wf_dir.iterdir() if p.is_file())
        self.assertIn("sandbox-pilot.yml", wf_files)
        for p in sorted(wf_dir.glob("sphragis-*.yml")):
            errs = validate_active_sphragis_workflow(p.read_text(encoding="utf-8"), p.name)
            self.assertEqual(errs, [], f"Post-activation Model B guardrail violation in {p.name}: {errs}")


if __name__ == "__main__":
    unittest.main()
