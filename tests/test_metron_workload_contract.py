#!/usr/bin/env python3
"""METRON G01/G02 contract-separation tests for Sandbox Pilot workloads."""

import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _load_daemon():
    import kill_switch
    orig = kill_switch.assert_not_globally_disabled
    kill_switch.assert_not_globally_disabled = lambda: None
    try:
        import importlib
        import chimera_mutagen_daemon as d
        importlib.reload(d)
        return d
    finally:
        kill_switch.assert_not_globally_disabled = orig


class TestMetronWorkloadContract(unittest.TestCase):
    def test_01_default_extended_preserves_historical_242_source_hashes(self):
        d = _load_daemon()
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CHIMERA_WORKLOAD_PROFILE", None)
            name, prof = d.resolve_workload_profile()
        self.assertEqual(name, "extended")
        self.assertEqual(prof["contract_id"], "voxel-graveyard-extended-7pass-v1")
        self.assertEqual(prof["classification"], "extended_performance_qualification")
        self.assertEqual((prof["warmup_passes"], prof["measure_passes"]), (2, 5))

        # Exact byte-for-byte source hashes observed in Sandbox Pilot #242 (48452810718)
        expected_242 = {
            1: "a81bf7e5d3d75c5f08803dca6fd1305e633e930f6cda3f5ccaf4d51847309f4b",
            2: "a37d04fa0e68067f52c19efec9b32ad3cc24ce7f717a2d6a30719c581e634d5f",
            3: "4ad09d52532ba34bad258b52d51fcc488c5302c7e37e9255352f459a5ed05747",
        }
        for gen, exp_h in expected_242.items():
            src = d.generate_bounded_c_template(gen, "default-seed")
            self.assertIn("#define WARMUP_PASSES  2", src)
            self.assertIn("#define MEASURE_PASSES 5", src)
            actual_h = hashlib.sha256(src.encode("utf-8")).hexdigest()
            self.assertEqual(actual_h, exp_h)

    def test_02_ci_smoke_emits_4pass_contract_preserving_640x480_and_fortify(self):
        d = _load_daemon()
        with patch.dict(os.environ, {"CHIMERA_WORKLOAD_PROFILE": "ci_smoke"}):
            name, prof = d.resolve_workload_profile()
        self.assertEqual(name, "ci_smoke")
        self.assertEqual(prof["contract_id"], "voxel-graveyard-ci-smoke-4pass-v1")
        self.assertEqual(prof["classification"], "ci_smoke_operational_qualification")
        self.assertEqual((prof["warmup_passes"], prof["measure_passes"]), (1, 3))

        import fortify_gate
        for gen in range(0, 4):
            smoke_src = d.generate_bounded_c_template(gen, "default-seed", workload_profile="ci_smoke")
            ext_src = d.generate_bounded_c_template(gen, "default-seed", workload_profile="extended")
            self.assertNotEqual(smoke_src, ext_src)
            self.assertIn("#define WARMUP_PASSES  1", smoke_src)
            self.assertIn("#define MEASURE_PASSES 3", smoke_src)
            self.assertIn("#define FB_WIDTH     640", smoke_src)
            self.assertIn("#define FB_HEIGHT    480", smoke_src)
            with tempfile.NamedTemporaryFile("w", suffix=".c", encoding="utf-8", delete=False) as tf:
                tf.write(smoke_src)
                tf_p = Path(tf.name)
            try:
                ok, reason = fortify_gate.fortify_check_file(tf_p)
                self.assertTrue(ok, reason)
            finally:
                tf_p.unlink(missing_ok=True)

    def test_03_invalid_workload_profile_fails_closed(self):
        d = _load_daemon()
        with patch.dict(os.environ, {"CHIMERA_WORKLOAD_PROFILE": "bogus_profile", "CHIMERA_SANDBOX_ONLY": "1"}):
            with self.assertRaises(ValueError):
                d.resolve_workload_profile()
            with tempfile.TemporaryDirectory() as td:
                td_p = Path(td)
                (td_p / "fortify_policy.json").write_text(
                    (REPO_ROOT / "fortify_policy.json").read_text(encoding="utf-8"),
                    encoding="utf-8",
                )
                rep_p = td_p / "chimera_run_report.json"
                orig_cwd = os.getcwd()
                try:
                    os.chdir(td_p)
                    with (
                        patch.dict(os.environ, {"CHIMERA_REPORT_PATH": str(rep_p)}),
                        patch.object(d, "get_compiler_provenance", return_value={"compiler_version": "test"}),
                    ):
                        rep = d.orchestrate()
                finally:
                    os.chdir(orig_cwd)
                self.assertEqual(rep["status"], "failed")
                self.assertEqual(rep["workload_contract_id"], "invalid")
                self.assertEqual(rep["evidence_classification"], "rejected")
                self.assertFalse(rep["native_execution_attempted"])
                self.assertEqual(rep["errors"][0]["code"], "invalid_workload_profile")
                self.assertTrue(rep_p.is_file())

    def test_04_orchestrate_emits_distinct_contract_metadata(self):
        d = _load_daemon()
        for prof_env, exp_id, exp_cls, exp_total in [
            ("ci_smoke", "voxel-graveyard-ci-smoke-4pass-v1", "ci_smoke_operational_qualification", 4),
            ("", "voxel-graveyard-extended-7pass-v1", "extended_performance_qualification", 7),
        ]:
            env_patch = {"CHIMERA_SANDBOX_ONLY": "1"}
            if prof_env:
                env_patch["CHIMERA_WORKLOAD_PROFILE"] = prof_env
            with tempfile.TemporaryDirectory() as td:
                td_p = Path(td)
                (td_p / "fortify_policy.json").write_text(
                    (REPO_ROOT / "fortify_policy.json").read_text(encoding="utf-8"),
                    encoding="utf-8",
                )
                rep_p = td_p / "chimera_run_report.json"

                def fake_run(cmd, **kwargs):
                    if cmd[0].endswith("zcc") or cmd[0] == "./zcc":
                        Path("a.out").write_text("stub", encoding="utf-8")
                        return 0, "", ""
                    return 0, "ENERGY: 0.250000000\nCHECKSUM: 8021013079935326793\n", ""

                orig_cwd = os.getcwd()
                try:
                    os.chdir(td_p)
                    with patch.dict(os.environ, env_patch, clear=False):
                        if not prof_env:
                            os.environ.pop("CHIMERA_WORKLOAD_PROFILE", None)
                        with (
                            patch.dict(os.environ, {"CHIMERA_REPORT_PATH": str(rep_p)}),
                            patch.object(d, "run_bounded_subprocess", side_effect=fake_run),
                            patch.object(d, "get_compiler_provenance", return_value={"compiler_version": "test"}),
                        ):
                            rep = d.orchestrate()
                finally:
                    os.chdir(orig_cwd)
                self.assertEqual(rep["status"], "ok")
                self.assertEqual(rep["generations_completed"], 3)
                self.assertEqual(rep["workload_contract_id"], exp_id)
                self.assertEqual(rep["evidence_classification"], exp_cls)
                self.assertEqual(rep["total_passes_per_exec"], exp_total)

    def test_05_workflow_and_security_policy_invariants(self):
        pol_bytes = (REPO_ROOT / "fortify_policy.json").read_bytes()
        pol_sha = hashlib.sha256(pol_bytes).hexdigest()
        pol = json.loads(pol_bytes.decode("utf-8"))
        self.assertEqual(pol["max_runtime_seconds"], 10)
        self.assertEqual(pol_sha, "548b03136b15c24decbd755069e267d389509c166ab79370537591693693876a")

        wf = (REPO_ROOT / ".github" / "workflows" / "sandbox-pilot.yml").read_text(encoding="utf-8")
        for req in [
            "-e CHIMERA_WORKLOAD_PROFILE=ci_smoke",
            "voxel-graveyard-ci-smoke-4pass-v1",
            "ci_smoke_operational_qualification",
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "no-new-privileges",
            "--pids-limit=128",
            "--memory=512m",
            "--cpus=1",
        ]:
            self.assertIn(req, wf)


if __name__ == "__main__":
    unittest.main()
