#!/usr/bin/env python3
"""METROLOGIA K-01 producer telemetry tests for chimera_mutagen_daemon.py."""
from __future__ import annotations

import hashlib
import importlib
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
        import chimera_mutagen_daemon as d
        importlib.reload(d)
        return d
    finally:
        kill_switch.assert_not_globally_disabled = orig


class TestMetrologiaTelemetry(unittest.TestCase):
    def _run_with_fakes(
        self,
        *,
        profile: str = "ci_smoke",
        run_fn=None,
        monotonic_fn=None,
    ) -> dict:
        d = _load_daemon()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            td_p = Path(td)
            (td_p / "fortify_policy.json").write_text(
                (REPO_ROOT / "fortify_policy.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            rep_p = td_p / "chimera_run_report.json"

            def default_run(cmd, **kwargs):
                if any("zcc" in arg for arg in cmd[:2]):
                    Path("a.out").write_text("stub", encoding="utf-8")
                    return 0, "", ""
                return 0, "ENERGY: 0.250000000\nCHECKSUM: 8021013079935326793\n", ""

            exec_fn = run_fn or default_run
            env_patch = {"CHIMERA_SANDBOX_ONLY": "1", "CHIMERA_REPORT_PATH": str(rep_p)}
            if profile:
                env_patch["CHIMERA_WORKLOAD_PROFILE"] = profile

            orig_cwd = os.getcwd()
            try:
                os.chdir(td_p)
                with patch.dict(os.environ, env_patch, clear=False):
                    if not profile:
                        os.environ.pop("CHIMERA_WORKLOAD_PROFILE", None)
                    p_run = patch.object(d, "run_bounded_subprocess", side_effect=exec_fn)
                    p_prov = patch.object(
                        d,
                        "get_compiler_provenance",
                        return_value={"compiler_version": "gcc-test", "compiler_sha256": "sha256:" + ("b" * 64)},
                    )
                    if monotonic_fn is not None:
                        import time as real_time
                        class _TimeProxy:
                            @staticmethod
                            def time():
                                return real_time.time()
                            @staticmethod
                            def monotonic():
                                return monotonic_fn()
                        with p_run, p_prov, patch.object(d, "time", _TimeProxy):
                            d.orchestrate()
                    else:
                        with p_run, p_prov:
                            d.orchestrate()
            finally:
                os.chdir(orig_cwd)
            return json.loads(rep_p.read_text(encoding="utf-8"))

    def test_01_ci_smoke_records_monotonic_observations_and_budget_true(self):
        rep = self._run_with_fakes(profile="ci_smoke")
        self.assertEqual(rep["status"], "ok")
        self.assertEqual(rep["workload_contract_id"], "voxel-graveyard-ci-smoke-4pass-v1")
        self.assertEqual(rep["timing_clock"], "time.monotonic")
        self.assertEqual(rep["observation_ids"], ["baseline", "gen1", "gen2", "gen3"])
        self.assertEqual(len(rep["observations"]), 4)
        self.assertTrue(rep["within_10s_policy_budget"])
        for obs in rep["observations"]:
            self.assertEqual(obs["status"], "ok")
            self.assertEqual(obs["exit_code"], 0)
            self.assertFalse(obs["timed_out"])
            self.assertEqual(obs["checksum"], 8021013079935326793)
            self.assertGreater(obs["wall_time_s"], 0.0)
            self.assertLessEqual(obs["wall_time_s"], 10.0)

    def test_02_overbudget_measured_wall_time_sets_budget_false(self):
        clock = {"now": 100.0, "exec_n": 0}

        def slow_gen2_run(cmd, **kwargs):
            if any("zcc" in arg for arg in cmd[:2]):
                Path("a.out").write_text("stub", encoding="utf-8")
                return 0, "", ""
            clock["exec_n"] += 1
            clock["now"] += 10.25 if clock["exec_n"] == 3 else 0.5
            return 0, "ENERGY: 0.250000000\nCHECKSUM: 8021013079935326793\n", ""

        rep = self._run_with_fakes(
            profile="ci_smoke",
            run_fn=slow_gen2_run,
            monotonic_fn=lambda: clock["now"],
        )
        self.assertEqual(rep["status"], "ok")
        self.assertEqual(rep["observation_ids"], ["baseline", "gen1", "gen2", "gen3"])
        self.assertFalse(rep["within_10s_policy_budget"])
        self.assertAlmostEqual(rep["observations"][2]["wall_time_s"], 10.25, places=4)

    def test_03_timeout_and_runtime_fault_recorded_accurately(self):
        exec_idx = {"n": 0}

        def fake_run(cmd, **kwargs):
            if any("zcc" in arg for arg in cmd[:2]):
                Path("a.out").write_text("stub", encoding="utf-8")
                return 0, "", ""
            exec_idx["n"] += 1
            if exec_idx["n"] == 3:  # gen2
                return -1, "", "TIMEOUT_EXCEEDED"
            return 0, "ENERGY: 0.250000000\nCHECKSUM: 8021013079935326793\n", ""

        rep = self._run_with_fakes(profile="ci_smoke", run_fn=fake_run)
        self.assertEqual(rep["status"], "failed")
        self.assertFalse(rep["within_10s_policy_budget"])
        self.assertEqual(rep["observation_ids"], ["baseline", "gen1", "gen2", "gen3"])
        gen2 = rep["observations"][2]
        self.assertEqual(gen2["status"], "timeout")
        self.assertEqual(gen2["exit_code"], -1)
        self.assertTrue(gen2["timed_out"])

    def test_04_checksum_mismatch_and_parse_error_recorded_accurately(self):
        exec_idx = {"n": 0}

        def fake_run(cmd, **kwargs):
            if any("zcc" in arg for arg in cmd[:2]):
                Path("a.out").write_text("stub", encoding="utf-8")
                return 0, "", ""
            exec_idx["n"] += 1
            if exec_idx["n"] == 2:  # gen1
                return 0, "ENERGY: 0.250000000\nCHECKSUM: 9999999\n", ""
            if exec_idx["n"] == 3:  # gen2
                return 0, "CORRUPTED_STDOUT\n", ""
            return 0, "ENERGY: 0.250000000\nCHECKSUM: 8021013079935326793\n", ""

        rep = self._run_with_fakes(profile="ci_smoke", run_fn=fake_run)
        self.assertEqual(rep["status"], "failed")
        self.assertFalse(rep["within_10s_policy_budget"])
        self.assertEqual(rep["observations"][1]["status"], "checksum_mismatch")
        self.assertEqual(rep["observations"][2]["status"], "output_parse_failed")

    def test_05_baseline_failure_records_failed_observation_and_fails_closed(self):
        def fake_run(cmd, **kwargs):
            if any("zcc" in arg for arg in cmd[:2]):
                Path("a.out").write_text("stub", encoding="utf-8")
                return 0, "", ""
            return -1, "", "TIMEOUT_EXCEEDED"

        rep = self._run_with_fakes(profile="ci_smoke", run_fn=fake_run)
        self.assertEqual(rep["status"], "failed")
        self.assertFalse(rep["within_10s_policy_budget"])
        self.assertEqual(rep["observation_ids"], ["baseline"])
        self.assertEqual(rep["observations"][0]["status"], "timeout")
        self.assertTrue(rep["observations"][0]["timed_out"])

    def test_06_extended_profile_preserves_7pass_contract_and_records_observations(self):
        d = _load_daemon()
        expected_242 = {
            1: "a81bf7e5d3d75c5f08803dca6fd1305e633e930f6cda3f5ccaf4d51847309f4b",
            2: "a37d04fa0e68067f52c19efec9b32ad3cc24ce7f717a2d6a30719c581e634d5f",
            3: "4ad09d52532ba34bad258b52d51fcc488c5302c7e37e9255352f459a5ed05747",
        }
        for gen, exp_h in expected_242.items():
            src = d.generate_bounded_c_template(gen, "default-seed", workload_profile="extended")
            self.assertEqual(hashlib.sha256(src.encode("utf-8")).hexdigest(), exp_h)

        rep = self._run_with_fakes(profile="")
        self.assertEqual(rep["status"], "ok")
        self.assertEqual(rep["workload_contract_id"], "voxel-graveyard-extended-7pass-v1")
        self.assertEqual(rep["total_passes_per_exec"], 7)
        self.assertEqual(rep["observation_ids"], ["baseline", "gen1", "gen2", "gen3"])

    def test_07_real_producer_report_passes_sphragis_collector_and_verifier_schema(self):
        import sphragis_evidence_collector as sec
        sys.path.insert(0, str(REPO_ROOT / "tools"))
        import sphragis_independent_verify as siv

        rep = self._run_with_fakes(profile="ci_smoke")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            rp = Path(td) / "chimera_run_report.json"
            rp.write_text(json.dumps(rep, indent=2) + "\n", encoding="utf-8")
            rec = sec.reconcile_chimera_correctness(
                rp,
                expected_observations=["baseline", "gen1", "gen2", "gen3"],
                max_runtime_seconds=10.0,
            )
            self.assertEqual(rec["status"], "ok")
            ok, raw_timings, errs = siv._check_raw_timings_from_report(rep, 10.0)
            self.assertTrue(ok, f"Unexpected verifier timing errors: {errs}")
            self.assertEqual(len(raw_timings), 4)

    def test_08_mtl02_no_mutable_global_observation_state(self):
        d = _load_daemon()
        self.assertFalse(hasattr(d, "_LAST_BASELINE_OBSERVATION"))
        pol = json.loads((REPO_ROOT / "fortify_policy.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            td_p = Path(td)
            orig_cwd = os.getcwd()
            try:
                os.chdir(td_p)

                def fake_ok(cmd, **kwargs):
                    if any("zcc" in arg for arg in cmd[:2]):
                        Path("a.out").write_text("stub", encoding="utf-8")
                        return 0, "", ""
                    return 0, "ENERGY: 0.200000000\nCHECKSUM: 8021013079935326793\n", ""

                def fake_fail(cmd, **kwargs):
                    if any("zcc" in arg for arg in cmd[:2]):
                        Path("a.out").write_text("stub", encoding="utf-8")
                        return 0, "", ""
                    return -1, "", "TIMEOUT_EXCEEDED"

                with patch.object(d, "run_bounded_subprocess", side_effect=fake_ok):
                    chk1, obs1 = d._run_baseline_measurement(pol, workload_profile="ci_smoke")
                with patch.object(d, "run_bounded_subprocess", side_effect=fake_fail):
                    chk2, obs2 = d._run_baseline_measurement(pol, workload_profile="ci_smoke")
                self.assertEqual(chk1, 8021013079935326793)
                self.assertEqual(obs1["status"], "ok")
                self.assertIsNone(chk2)
                self.assertEqual(obs2["status"], "timeout")
                # First observation object remains isolated and unmutated
                self.assertEqual(obs1["status"], "ok")
                self.assertEqual(obs1["checksum"], 8021013079935326793)
            finally:
                os.chdir(orig_cwd)

    def test_09_mtl03_overbudget_execution_separates_process_status_from_qualification(self):
        clock = {"now": 100.0, "exec_n": 0}

        def slow_run(cmd, **kwargs):
            if any("zcc" in arg for arg in cmd[:2]):
                Path("a.out").write_text("stub", encoding="utf-8")
                return 0, "", ""
            clock["exec_n"] += 1
            clock["now"] += 10.25 if clock["exec_n"] == 3 else 0.5
            return 0, "ENERGY: 0.250000000\nCHECKSUM: 8021013079935326793\n", ""

        rep = self._run_with_fakes(profile="ci_smoke", run_fn=slow_run, monotonic_fn=lambda: clock["now"])
        self.assertEqual(rep["execution_status"], "ok")
        self.assertTrue(rep["observation_inventory_complete"])
        self.assertTrue(rep["all_observations_ok"])
        self.assertFalse(rep["within_10s_policy_budget"])
        self.assertFalse(rep["policy_budget_compliant"])
        self.assertFalse(rep["operational_qualification_eligible"])
        self.assertEqual(rep["policy_compliance_status"], "BUDGET_EXCEEDED")

    def test_10_mtl03_incomplete_observations_never_qualifies_despite_ok_status(self):
        d = _load_daemon()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            td_p = Path(td)
            (td_p / "fortify_policy.json").write_text(
                (REPO_ROOT / "fortify_policy.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            rep_p = td_p / "chimera_run_report.json"

            def fake_gen_only(cmd, **kwargs):
                if any("zcc" in arg for arg in cmd[:2]):
                    Path("a.out").write_text("stub", encoding="utf-8")
                    return 0, "", ""
                return 0, "ENERGY: 0.250000000\nCHECKSUM: 8021013079935326793\n", ""

            orig_cwd = os.getcwd()
            try:
                os.chdir(td_p)
                with (
                    patch.dict(os.environ, {"CHIMERA_SANDBOX_ONLY": "1", "CHIMERA_WORKLOAD_PROFILE": "ci_smoke", "CHIMERA_REPORT_PATH": str(rep_p)}, clear=False),
                    patch.object(d, "compute_baseline_checksum", return_value=8021013079935326793),
                    patch.object(d, "run_bounded_subprocess", side_effect=fake_gen_only),
                    patch.object(d, "get_compiler_provenance", return_value={"compiler_version": "gcc-test", "compiler_sha256": "sha256:" + ("b" * 64)}),
                ):
                    rep = d.orchestrate()
            finally:
                os.chdir(orig_cwd)
            self.assertEqual(rep["execution_status"], "ok")
            self.assertFalse(rep["observation_inventory_complete"])
            self.assertFalse(rep["within_10s_policy_budget"])
            self.assertFalse(rep["policy_budget_compliant"])
            self.assertFalse(rep["operational_qualification_eligible"])
            self.assertEqual(rep["policy_compliance_status"], "INCOMPLETE_OBSERVATIONS")


if __name__ == "__main__":
    unittest.main()
