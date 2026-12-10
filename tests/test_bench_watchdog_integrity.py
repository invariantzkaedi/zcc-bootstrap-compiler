#!/usr/bin/env python3
import importlib.util
import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
SUMMARIZE_PY = REPO_ROOT / "scripts" / "bench" / "summarize_robust.py"
WATCHDOG_PY = REPO_ROOT / "scripts" / "bench" / "regression_watchdog.py"


def _load_summarize_module():
    spec = importlib.util.spec_from_file_location("summarize_robust_under_test", SUMMARIZE_PY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _write_csv(path: Path, rows: list[tuple], header: str = "benchmark,variant,compile_us,run_us"):
    with open(path, "w", encoding="utf-8") as f:
        f.write(header + "\n")
        for r in rows:
            f.write(",".join(str(x) for x in r) + "\n")


def _mk_series(benches, base_vals, cand_vals):
    rows = []
    for b in benches:
        for v in base_vals:
            rows.append((b, "base", "", v))
        for v in cand_vals:
            rows.append((b, "cand", "", v))
    return rows


class TestWatchdogStatisticalIntegrity(unittest.TestCase):
    def _run_pipeline(self, rows, *, extra_sum=None, extra_wd=None, header="benchmark,variant,compile_us,run_us"):
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            csv_p = td_p / "samples.csv"
            out_p = td_p / "summary.json"
            _write_csv(csv_p, rows, header=header)
            sum_cmd = [sys.executable, str(SUMMARIZE_PY), "--samples", str(csv_p), "--trim", "0.10", "--out", str(out_p)]
            if extra_sum:
                sum_cmd.extend(extra_sum)
            ps = subprocess.run(sum_cmd, capture_output=True, text=True, timeout=30)
            wd_cmd = [
                sys.executable,
                str(WATCHDOG_PY),
                "--summary",
                str(out_p),
                "--max-hard-regressions",
                "2",
                "--hard-threshold-pct",
                "-2.0",
            ]
            if extra_wd:
                wd_cmd.extend(extra_wd)
            pw = subprocess.run(wd_cmd, capture_output=True, text=True, timeout=30)
            raw_json = out_p.read_text(encoding="utf-8")
            summary = json.loads(raw_json)
            return ps, pw, summary, raw_json

    def test_01_comparable_performance_passes(self):
        rows = _mk_series(["b1", "b2", "b3"], [1000 + i for i in range(10)], [1001 + i for i in range(10)])
        ps, pw, summary, _ = self._run_pipeline(rows)
        self.assertEqual(ps.returncode, 0, ps.stderr)
        self.assertTrue(summary["evidence_valid"])
        self.assertEqual(summary["bench_count"], 3)
        self.assertEqual(pw.returncode, 0, pw.stderr)
        self.assertIn("Watchdog PASS", pw.stdout)

    def test_02_clear_regression_exceeds_budget(self):
        rows = _mk_series(["b1", "b2", "b3"], [1000 + i for i in range(10)], [1250 + i for i in range(10)])
        ps, pw, summary, _ = self._run_pipeline(rows)
        self.assertEqual(ps.returncode, 0, ps.stderr)
        self.assertTrue(summary["evidence_valid"])
        self.assertEqual(pw.returncode, 1)
        self.assertIn("Watchdog FAIL: too many hard regressions", pw.stdout)
        self.assertNotIn("EVIDENCE_INVALID", pw.stderr)

    def test_03_clear_improvement_passes(self):
        rows = _mk_series(["b1", "b2", "b3"], [1250 + i for i in range(10)], [1000 + i for i in range(10)])
        ps, pw, summary, _ = self._run_pipeline(rows)
        self.assertEqual(ps.returncode, 0, ps.stderr)
        self.assertTrue(summary["evidence_valid"])
        self.assertGreater(summary["runtime_geomean_delta_pct"], 20.0)
        self.assertEqual(pw.returncode, 0)

    def test_04_equal_tied_ranks_strict_json_and_explicit_status(self):
        rows = _mk_series(["b_tied"], [1000] * 10, [1000] * 10)
        ps, pw, summary, raw_json = self._run_pipeline(rows)
        self.assertEqual(ps.returncode, 0, ps.stderr)
        self.assertNotIn("NaN", raw_json)
        self.assertNotIn("Infinity", raw_json)
        self.assertTrue(summary["evidence_valid"])
        d = summary["details"][0]
        self.assertEqual(d["runtime_pvalue_mannwhitney"], 1.0)
        self.assertEqual(d["runtime_pvalue_status"], "all_equal_tied")
        self.assertEqual(pw.returncode, 0)

    def test_05_invalid_zero_runtime_rejected_green_after(self):
        rows = [("b_zero_runtime", "base", "", 1000), ("b_zero_runtime", "base", "", 1001), ("b_zero_runtime", "cand", "", 0), ("b_zero_runtime", "cand", "", 1000)]
        ps, pw, summary, _ = self._run_pipeline(rows, extra_wd=["--max-hard-regressions", "99"])
        self.assertEqual(ps.returncode, 1)
        self.assertFalse(summary["evidence_valid"])
        self.assertEqual(pw.returncode, 1)
        self.assertIn("EVIDENCE_INVALID", pw.stderr)

    def test_06_legacy_zero_runtime_summary_rejected_regardless_of_budget(self):
        legacy = {
            "bench_count": 1,
            "details": [
                {
                    "benchmark": "b_zero_runtime",
                    "runtime_base_trimmed_us": 1000.0,
                    "runtime_cand_trimmed_us": 0.0,
                    "runtime_speedup_x": 0.0,
                    "runtime_delta_pct": -100.0,
                    "runtime_pvalue_mannwhitney": 1.0,
                    "runtime_samples_base": 5,
                    "runtime_samples_cand": 5,
                }
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "legacy.json"
            p.write_text(json.dumps(legacy), encoding="utf-8")
            pw = subprocess.run(
                [sys.executable, str(WATCHDOG_PY), "--summary", str(p), "--max-hard-regressions", "999", "--hard-threshold-pct", "-99.0"],
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(pw.returncode, 1)
            self.assertIn("EVIDENCE_INVALID", pw.stderr)

    def test_07_negative_runtime_rejected(self):
        rows = _mk_series(["b_neg"], [100, 102], [-5, 100])
        ps, pw, summary, _ = self._run_pipeline(rows)
        self.assertEqual(ps.returncode, 1)
        self.assertFalse(summary["evidence_valid"])
        self.assertEqual(pw.returncode, 1)
        self.assertIn("EVIDENCE_INVALID", pw.stderr)

    def test_08_non_finite_csv_and_non_finite_json_rejected(self):
        rows = _mk_series(["b_nan"], [100, 102], ["nan", 104])
        ps, pw, summary, _ = self._run_pipeline(rows)
        self.assertEqual(ps.returncode, 1)
        self.assertFalse(summary["evidence_valid"])
        self.assertEqual(pw.returncode, 1)
        self.assertIn("EVIDENCE_INVALID", pw.stderr)

        with tempfile.TemporaryDirectory() as td:
            bad_json = Path(td) / "nan.json"
            bad_json.write_text(
                '{"evidence_valid": true, "bench_count": 1, "details": [{"benchmark": "b", "runtime_base_trimmed_us": 100.0, "runtime_cand_trimmed_us": 100.0, "runtime_speedup_x": 1.0, "runtime_delta_pct": 0.0, "runtime_pvalue_mannwhitney": NaN, "runtime_samples_base": 5, "runtime_samples_cand": 5}]}',
                encoding="utf-8",
            )
            pw2 = subprocess.run([sys.executable, str(WATCHDOG_PY), "--summary", str(bad_json)], capture_output=True, text=True, timeout=30)
            self.assertEqual(pw2.returncode, 1)
            self.assertIn("EVIDENCE_INVALID", pw2.stderr)

    def test_09_incomplete_missing_variant_alongside_valid_bench_fails(self):
        rows = _mk_series(["b_ok"], [100, 102, 104], [100, 101, 103]) + [("b_incomplete", "base", "", 200), ("b_incomplete", "base", "", 205)]
        ps, pw, summary, _ = self._run_pipeline(rows)
        self.assertEqual(ps.returncode, 1)
        self.assertFalse(summary["evidence_valid"])
        self.assertEqual(pw.returncode, 1)
        self.assertIn("incomplete observations", pw.stderr)

    def test_10_insufficient_samples_rejected(self):
        rows = [("b_short", "base", "", 1000), ("b_short", "cand", "", 1000)]
        ps, pw, summary, _ = self._run_pipeline(rows)
        self.assertEqual(ps.returncode, 1)
        self.assertFalse(summary["evidence_valid"])
        self.assertEqual(pw.returncode, 1)
        self.assertIn("insufficient", pw.stderr)

    def test_11_empty_csv_bad_header_and_empty_summary_rejected(self):
        ps, pw, summary, _ = self._run_pipeline([])
        self.assertEqual(ps.returncode, 1)
        self.assertFalse(summary["evidence_valid"])
        self.assertEqual(pw.returncode, 1)
        self.assertIn("EVIDENCE_INVALID", pw.stderr)

        ps_h, pw_h, summary_h, _ = self._run_pipeline([("b1", "base", "10")], header="bad,col,names")
        self.assertEqual(ps_h.returncode, 1)
        self.assertFalse(summary_h["evidence_valid"])
        self.assertEqual(pw_h.returncode, 1)
        self.assertIn("EVIDENCE_INVALID", pw_h.stderr)

        with tempfile.TemporaryDirectory() as td:
            empty_sum = Path(td) / "empty.json"
            empty_sum.write_text('{"details": []}', encoding="utf-8")
            pw_e = subprocess.run([sys.executable, str(WATCHDOG_PY), "--summary", str(empty_sum)], capture_output=True, text=True, timeout=30)
            self.assertEqual(pw_e.returncode, 1)
            self.assertIn("EVIDENCE_INVALID", pw_e.stderr)

    def test_12_non_finite_mannwhitney_pvalue_rejected_cleanly(self):
        mod = _load_summarize_module()
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            csv_p = td_p / "samples.csv"
            out_p = td_p / "summary.json"
            _write_csv(csv_p, _mk_series(["b_weird"], [100, 101, 102], [110, 111, 112]))

            class _FakeRes:
                pvalue = float("nan")

            with patch.object(mod, "mannwhitneyu", return_value=_FakeRes()), patch.object(
                sys, "argv", ["summarize_robust.py", "--samples", str(csv_p), "--out", str(out_p)]
            ):
                with self.assertRaises(SystemExit) as ctx:
                    mod.main()
            self.assertEqual(ctx.exception.code, 1)
            summary = json.loads(out_p.read_text(encoding="utf-8"))
            self.assertFalse(summary["evidence_valid"])
            self.assertEqual(summary["details"][0]["runtime_pvalue_status"], "non_finite")
            self.assertIsNone(summary["details"][0]["runtime_pvalue_mannwhitney"])

            pw = subprocess.run([sys.executable, str(WATCHDOG_PY), "--summary", str(out_p)], capture_output=True, text=True, timeout=30)
            self.assertEqual(pw.returncode, 1)
            self.assertIn("EVIDENCE_INVALID", pw.stderr)


if __name__ == "__main__":
    unittest.main()
