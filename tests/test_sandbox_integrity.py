#!/usr/bin/env python3
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import chimera_mutagen_daemon
import error_handling
import sandbox_attestation
import sandbox_entrypoint
import sign_release_artifacts
import verify_release_artifacts


class TestSandboxDefensiveIntegrity(unittest.TestCase):
    def test_01_error_handling_strips_omnicatch_envelope_cleanly(self):
        rc, out, err = error_handling.run_bounded_subprocess([sys.executable, "-c", "print('clean_stdout')"], timeout_sec=5)
        self.assertEqual(rc, 0)
        self.assertEqual(out.strip(), "clean_stdout")
        self.assertEqual(err, "")
        self.assertNotIn("# OMNICATCH", out)
        self.assertNotIn("# EXIT:", out)

        rc_empty, out_empty, _ = error_handling.run_bounded_subprocess([sys.executable, "-c", "pass"], timeout_sec=5)
        self.assertEqual(rc_empty, 0)
        self.assertEqual(out_empty.strip(), "")

        rc_fail, out_fail, err_fail = error_handling.run_bounded_subprocess([sys.executable, "-c", "print('boom'); raise SystemExit(7)"], timeout_sec=5)
        self.assertEqual(rc_fail, 7)
        self.assertEqual(out_fail.strip(), "boom")
        self.assertEqual(err_fail.strip(), "boom")

    def test_02_error_handling_preserves_size_limit_and_timeout(self):
        rc_lim, _, err_lim = error_handling.run_bounded_subprocess(
            [sys.executable, "-c", "print('A' * 10000)"],
            timeout_sec=5,
            max_stdout_bytes=64,
            max_stderr_bytes=64,
        )
        self.assertEqual(rc_lim, -3)
        self.assertEqual(err_lim, "output_limit_exceeded")

        rc_to, _, err_to = error_handling.run_bounded_subprocess(
            [sys.executable, "-c", "import time; time.sleep(3)"],
            timeout_sec=0.3,
        )
        self.assertEqual(rc_to, -1)
        self.assertEqual(err_to, "TIMEOUT_EXCEEDED")

    def test_03_daemon_and_entrypoint_fail_closed_on_failure(self):
        with tempfile.TemporaryDirectory() as td:
            old_cwd = os.getcwd()
            try:
                os.chdir(td)
                shutil.copy2(REPO_ROOT / "fortify_policy.json", Path(td) / "fortify_policy.json")
                with patch.dict(os.environ, {"CHIMERA_SANDBOX_ONLY": "1"}), patch.object(
                    chimera_mutagen_daemon, "compute_baseline_checksum", return_value=None
                ), patch.object(
                    chimera_mutagen_daemon, "get_compiler_provenance", return_value={"compiler_version": "gcc"}
                ):
                    rep = chimera_mutagen_daemon.orchestrate()
                    self.assertEqual(rep["status"], "failed")
                    self.assertEqual(rep["errors"][0]["code"], "baseline_checksum_failed")

                    with patch.object(sandbox_entrypoint, "_copy_runtime_inputs_to_scratch"), patch.object(
                        sandbox_entrypoint, "orchestrate", return_value=rep
                    ):
                        rc_bad = sandbox_entrypoint.main()
                    self.assertEqual(rc_bad, 1)
                    self.assertIn("-lm", chimera_mutagen_daemon.COMPILER_CMD)

                    with patch.object(sandbox_entrypoint, "_copy_runtime_inputs_to_scratch"), patch.object(
                        sandbox_entrypoint, "orchestrate", return_value={"status": "ok", "generations_completed": 3}
                    ):
                        rc_ok = sandbox_entrypoint.main()
                    self.assertEqual(rc_ok, 0)
            finally:
                os.chdir(old_cwd)

    def test_04_daemon_rejects_zero_completed_generations_when_status_ok(self):
        with tempfile.TemporaryDirectory() as td:
            old_cwd = os.getcwd()
            try:
                os.chdir(td)
                shutil.copy2(REPO_ROOT / "fortify_policy.json", Path(td) / "fortify_policy.json")
                # Force compile pass and binary missing or runtime fault on all generations -> 0 completed
                with patch.dict(os.environ, {"CHIMERA_SANDBOX_ONLY": "1"}), patch.object(
                    chimera_mutagen_daemon, "compute_baseline_checksum", return_value=12345
                ), patch.object(
                    chimera_mutagen_daemon, "fortify_check_file", return_value=(True, "FORTIFY_PASS")
                ), patch.object(
                    chimera_mutagen_daemon, "run_bounded_subprocess", return_value=(0, "", "")
                ), patch.object(
                    chimera_mutagen_daemon, "get_compiler_provenance", return_value={"compiler_version": "gcc"}
                ):
                    rep = chimera_mutagen_daemon.orchestrate()
                    self.assertEqual(rep["status"], "failed")
                    self.assertEqual(rep["generations_completed"], 0)
            finally:
                os.chdir(old_cwd)

    def test_05_standalone_attestation_security_and_provenance(self):
        with tempfile.TemporaryDirectory() as td:
            old_cwd = os.getcwd()
            try:
                os.chdir(td)
                clean_env = {k: v for k, v in os.environ.items() if not any(p in k.upper() for p in sandbox_attestation.RISK_PREFIXES)}
                clean_env["CHIMERA_SANDBOX_ONLY"] = "1"
                # 1) Passing offline attestation WITHOUT fortify_policy.json in CWD (resolves from module dir)
                with patch.dict(os.environ, clean_env, clear=True), patch.object(
                    sandbox_attestation, "probe_network_egress", return_value=False
                ):
                    sandbox_attestation.run_attestation()
                att = json.loads((Path(td) / "sandbox_attestation.json").read_text(encoding="utf-8"))
                self.assertEqual(att["status"], "ok")
                self.assertFalse(att["network_reachable"])
                self.assertTrue(att["policy_hash"].startswith("sha256:"))
                prov = att["compiler_provenance"]
                self.assertNotIn("# OMNICATCH", prov["compiler_path"])
                self.assertNotIn("# OMNICATCH", prov["compiler_version"])
                if os.name == "posix" and shutil.which("gcc"):
                    self.assertTrue(prov["compiler_path"].startswith("/"))
                    self.assertTrue(prov["compiler_sha256"].startswith("sha256:"))
                    self.assertEqual(len(prov["compiler_sha256"]), len("sha256:") + 64)

                # 2) Egress reachable fails closed
                with patch.dict(os.environ, clean_env, clear=True), patch.object(
                    sandbox_attestation, "probe_network_egress", return_value=True
                ):
                    with self.assertRaises(SystemExit) as ctx_net:
                        sandbox_attestation.run_attestation()
                    self.assertEqual(ctx_net.exception.code, 1)

                # 3) Missing CHIMERA_SANDBOX_ONLY fails closed
                no_sb_env = dict(clean_env)
                no_sb_env.pop("CHIMERA_SANDBOX_ONLY", None)
                with patch.dict(os.environ, no_sb_env, clear=True), patch.object(
                    sandbox_attestation, "probe_network_egress", return_value=False
                ):
                    with self.assertRaises(SystemExit) as ctx_sb:
                        sandbox_attestation.run_attestation()
                    self.assertEqual(ctx_sb.exception.code, 1)

                # 4) Secret leak fails closed
                sec_env = dict(clean_env)
                sec_env["GITHUB_TOKEN"] = "ghp_synthetic_secret_test"
                with patch.dict(os.environ, sec_env, clear=True), patch.object(
                    sandbox_attestation, "probe_network_egress", return_value=False
                ):
                    with self.assertRaises(SystemExit) as ctx_sec:
                        sandbox_attestation.run_attestation()
                    self.assertEqual(ctx_sec.exception.code, 1)
            finally:
                os.chdir(old_cwd)

    def test_06_manifest_sign_verify_and_tamper_controls(self):
        with tempfile.TemporaryDirectory() as td:
            old_cwd = os.getcwd()
            try:
                os.chdir(td)
                ra = Path(td) / "release_artifacts"
                ra.mkdir()

                # Missing manifest must fail closed
                self.assertEqual(verify_release_artifacts.verify_manifest(), 1)

                (ra / "chimera_run_report.json").write_text('{"status": "ok"}\n', encoding="utf-8")
                (ra / "sandbox_attestation.json").write_text('{"status": "ok"}\n', encoding="utf-8")
                sign_release_artifacts.generate_manifest()

                # Valid manifest passes
                self.assertEqual(verify_release_artifacts.verify_manifest(), 0)

                # Unlisted extra file fails
                (ra / "rogue.json").write_text("{}\n", encoding="utf-8")
                self.assertEqual(verify_release_artifacts.verify_manifest(), 1)
                (ra / "rogue.json").unlink()
                self.assertEqual(verify_release_artifacts.verify_manifest(), 0)

                # Tampered artifact bytes fail
                orig_bytes = (ra / "chimera_run_report.json").read_text(encoding="utf-8")
                (ra / "chimera_run_report.json").write_text('{"status": "tampered"}\n', encoding="utf-8")
                self.assertEqual(verify_release_artifacts.verify_manifest(), 1)
                (ra / "chimera_run_report.json").write_text(orig_bytes, encoding="utf-8")

                # Tampered bundle_hash fails
                manifest_p = ra / "manifest.json"
                m = json.loads(manifest_p.read_text(encoding="utf-8"))
                good_m = json.dumps(m, indent=2)
                m["bundle_hash"] = "sha256:" + "0" * 64
                manifest_p.write_text(json.dumps(m, indent=2), encoding="utf-8")
                self.assertEqual(verify_release_artifacts.verify_manifest(), 1)

                # Path traversal fails
                m2 = json.loads(good_m)
                m2["artifacts"][0]["path"] = "../outside.json"
                manifest_p.write_text(json.dumps(m2, indent=2), encoding="utf-8")
                self.assertEqual(verify_release_artifacts.verify_manifest(), 1)

                # Symlink fails
                manifest_p.write_text(good_m, encoding="utf-8")
                outside = Path(td) / "outside.txt"
                outside.write_text("x", encoding="utf-8")
                (ra / "sym.json").symlink_to(outside)
                self.assertEqual(verify_release_artifacts.verify_manifest(), 1)
                (ra / "sym.json").unlink()

                # Missing listed artifact fails
                (ra / "sandbox_attestation.json").unlink()
                self.assertEqual(verify_release_artifacts.verify_manifest(), 1)
            finally:
                os.chdir(old_cwd)


if __name__ == "__main__":
    unittest.main()
