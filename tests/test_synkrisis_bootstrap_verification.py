#!/usr/bin/env python3
"""SY05 Positive & Negative Controls for SYNKRISIS OMEGA Bootstrap Verifier.

Zero `assert` statements so behavior is identical under `python3 -O -B`.
Validates:
  - Positive controls: live WSL2 baseline verification & WSL2-vs-Azure normalized match
  - NC-SY1: Unknown environment (kernel/OS/arch/compiler) -> UNQUALIFIED_ENVIRONMENT (exit 3)
  - NC-SY2: Stale historical TSV hash fails against active pinned baseline -> DRIFT_DETECTED (exit 4)
  - NC-SY3: Corrupt raw MD5 / SHA-256 -> DRIFT_DETECTED (exit 4)
  - NC-SY4: Non-path assembly mutation with valid .file directive -> DRIFT_DETECTED (exit 4)
  - NC-SY5: Malformed registry / duplicate JSON keys / corrupt TSV row -> MALFORMED_REGISTRY (exit 5)
  - NC-SY6: Stage2 != Stage3 divergence -> STAGE2_STAGE3_DIVERGENCE (exit 6)
  - NC-SY7: Verification never mutates ledgers & `--enroll` refuses silent overwrite (exit 8)
  - NC-SY8: Normalizer rejects multi-match, unexpected directory, or non-`/zcc.c` substitution
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import synkrisis_bootstrap as sb  # noqa: E402


def _make_padded_asm(file_line: str, extra_line: str = "    nop\n") -> bytes:
    header = (
        "# ZCC asm begin\n"
        '    .section .note.GNU-stack,"",@progbits\n'
        '    .file 1 "zcc.c"\n'
        "    .text\n"
        "platform_main_begin:\n"
        + file_line
    )
    body = extra_line * (sb.MIN_ASM_LINES + 10)
    return (header + body).encode("utf-8")


class TestSynkrisisBootstrapVerification(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="synkrisis_ctl_"))
        self.checkout = "/tmp/synkrisis_checkout"
        self.asm_bytes = _make_padded_asm(f'    .file 1 "{self.checkout}/zcc.c"\n')
        self.s2 = self.tmp / "zcc2.s"
        self.s3 = self.tmp / "zcc3.s"
        self.s2.write_bytes(self.asm_bytes)
        self.s3.write_bytes(self.asm_bytes)

        norm_bytes, repl = sb.normalize_bootstrap_asm(self.asm_bytes, checkout_root=self.checkout)
        self.assertEqual(repl, 1)
        self.raw_md5 = hashlib.md5(self.asm_bytes).hexdigest()
        self.raw_sha256 = hashlib.sha256(self.asm_bytes).hexdigest()
        self.norm_sha256 = hashlib.sha256(norm_bytes).hexdigest()

        self.tsv = self.tmp / "BOOTSTRAP_BASELINES.tsv"
        tsv_content = (
            "date\tcommit\tmd5_zcc2s\telisions\ttoolchain\tuname\tcomment\n"
            "2026-11-01T00:00:00Z\told00001\t11111111111111111111111111111111\t10\tgcc 15.2\tLinux 6.18.0-microsoft-standard-WSL2 x86_64\tstale\n"
            f"2026-12-24T00:00:00Z\tHEAD\t{self.raw_md5}\t2213\tgcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0\tLinux 6.18.58.1-microsoft-standard-WSL2 x86_64\tactive\n"
        )
        self.tsv.write_text(tsv_content, encoding="utf-8")
        self.tsv_sha = hashlib.sha256(self.tsv.read_bytes()).hexdigest()

        self.registry = self.tmp / "bootstrap_active_baselines.json"
        self.reg_data = {
            "schema_version": sb.SCHEMA_VERSION,
            "policy": {
                "fail_closed_unknown_env": True,
                "pin_single_active_baseline": True,
                "require_sha256": True,
                "require_normalized_sha256": True,
                "require_md5_legacy_parity": True,
                "separate_enrollment_from_verification": True,
            },
            "normalization": {
                "id": sb.NORMALIZER_ID,
                "expected_replacements": 1,
            },
            "legacy_tsv": {
                "path": "BOOTSTRAP_BASELINES.tsv",
                "frozen_commit": "HEAD",
                "frozen_sha256": self.tsv_sha,
            },
            "environments": {
                "wsl2_x86_64_gcc15_2": {
                    "env_kind": "wsl2",
                    "arch": "x86_64",
                    "compiler_family": "gcc",
                    "compiler_major_minor": "15.2",
                    "raw_md5": self.raw_md5,
                    "raw_sha256": self.raw_sha256,
                    "normalized_sha256": self.norm_sha256,
                    "elisions": 2213,
                }
            },
        }
        self.registry.write_text(json.dumps(self.reg_data, indent=2), encoding="utf-8")

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run_cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-O", "-B", str(REPO_ROOT / "scripts/synkrisis_bootstrap.py"), *args],
            capture_output=True,
            text=True,
            timeout=30,
        )

    def test_01_positive_active_baseline_and_cross_env_normalization(self) -> None:
        rec_a = self.tmp / "rec_a.json"
        r = self._run_cli(
            "verify",
            "--stage2-s", str(self.s2),
            "--stage3-s", str(self.s3),
            "--registry", str(self.registry),
            "--legacy-tsv", str(self.tsv),
            "--uname", "Linux 6.18.58.1-microsoft-standard-WSL2 x86_64",
            "--cc-version", "gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0",
            "--checkout-root", self.checkout,
            "--receipt-out", str(rec_a),
        )
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        self.assertIn("BOOTSTRAP_HASH_EXIT=0", r.stdout)

        # Simulate a second checkout path (like Azure) having different raw hashes but equal normalized hash.
        az_checkout = "/home/runner/work/zcc-bootstrap-compiler/zcc-bootstrap-compiler"
        az_asm = _make_padded_asm(f'    .file 1 "{az_checkout}/zcc.c"\n')
        az_s2, az_s3 = self.tmp / "az2.s", self.tmp / "az3.s"
        az_s2.write_bytes(az_asm)
        az_s3.write_bytes(az_asm)
        az_md5 = hashlib.md5(az_asm).hexdigest()
        az_sha = hashlib.sha256(az_asm).hexdigest()
        az_norm, _ = sb.normalize_bootstrap_asm(az_asm, checkout_root=az_checkout)
        az_norm_sha = hashlib.sha256(az_norm).hexdigest()
        self.assertNotEqual(az_sha, self.raw_sha256)
        self.assertEqual(az_norm_sha, self.norm_sha256)

        self.tsv.write_text(
            self.tsv.read_text(encoding="utf-8")
            + f"2026-12-24T00:00:00Z\tHEAD\t{az_md5}\t2213\tgcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0\tLinux 7.0.0-1024-azure x86_64\taz\n",
            encoding="utf-8",
        )
        self.reg_data["legacy_tsv"]["frozen_sha256"] = hashlib.sha256(self.tsv.read_bytes()).hexdigest()
        self.reg_data["environments"]["azure_x86_64_gcc15_2"] = {
            "env_kind": "azure",
            "arch": "x86_64",
            "compiler_family": "gcc",
            "compiler_major_minor": "15.2",
            "raw_md5": az_md5,
            "raw_sha256": az_sha,
            "normalized_sha256": az_norm_sha,
            "elisions": 2213,
        }
        self.registry.write_text(json.dumps(self.reg_data, indent=2), encoding="utf-8")

        rec_b = self.tmp / "rec_b.json"
        r2 = self._run_cli(
            "verify",
            "--stage2-s", str(az_s2),
            "--stage3-s", str(az_s3),
            "--registry", str(self.registry),
            "--legacy-tsv", str(self.tsv),
            "--uname", "Linux 7.0.0-1024-azure x86_64",
            "--cc-version", "gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0",
            "--checkout-root", az_checkout,
            "--receipt-out", str(rec_b),
        )
        self.assertEqual(r2.returncode, 0, msg=r2.stdout + r2.stderr)

        r_cmp = self._run_cli("compare", str(rec_a), str(rec_b))
        self.assertEqual(r_cmp.returncode, 0, msg=r_cmp.stdout + r_cmp.stderr)
        self.assertIn("CROSS_ENV_NORMALIZED_MATCH", r_cmp.stdout)

    def test_02_negative_unknown_environment_fails_closed(self) -> None:
        for uname, cc in (
            ("Linux 6.9.0-generic x86_64", "gcc (Ubuntu 15.2.0) 15.2.0"),
            ("Linux 7.0.0-1024-azure x86_64", "gcc (Ubuntu 13.3.0) 13.3.0"),
            ("Linux 7.0.0-1024-azure x86_64", "Ubuntu clang version 18.1.3"),
            ("Darwin 24.0.0 arm64", "gcc 15.2.0"),
        ):
            r = self._run_cli(
                "verify",
                "--stage2-s", str(self.s2),
                "--stage3-s", str(self.s3),
                "--registry", str(self.registry),
                "--legacy-tsv", str(self.tsv),
                "--uname", uname,
                "--cc-version", cc,
                "--checkout-root", self.checkout,
            )
            self.assertEqual(r.returncode, sb.EXIT_UNQUALIFIED, msg=r.stdout + r.stderr)
            self.assertIn("UNQUALIFIED_ENVIRONMENT", r.stdout + r.stderr)

    def test_03_negative_stale_historical_or_corrupt_digest_rejected(self) -> None:
        # Stale digest from 2026-11-01 present in TSV must still FAIL because active pinned hash differs.
        stale_asm = _make_padded_asm(f'    .file 1 "{self.checkout}/zcc.c"\n', "    ret\n")
        self.s2.write_bytes(stale_asm)
        self.s3.write_bytes(stale_asm)
        r = self._run_cli(
            "verify",
            "--stage2-s", str(self.s2),
            "--stage3-s", str(self.s3),
            "--registry", str(self.registry),
            "--legacy-tsv", str(self.tsv),
            "--uname", "Linux 6.18.58.1-microsoft-standard-WSL2 x86_64",
            "--cc-version", "gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0",
            "--checkout-root", self.checkout,
        )
        self.assertEqual(r.returncode, sb.EXIT_DRIFT, msg=r.stdout + r.stderr)
        self.assertIn("DRIFT_DETECTED", r.stdout + r.stderr)

        # Even if active MD5/SHA256 are tampered to stale values without matching TSV, fail closed.
        self.reg_data["environments"]["wsl2_x86_64_gcc15_2"]["raw_md5"] = "11111111111111111111111111111111"
        self.registry.write_text(json.dumps(self.reg_data, indent=2), encoding="utf-8")
        self.s2.write_bytes(self.asm_bytes)
        self.s3.write_bytes(self.asm_bytes)
        r2 = self._run_cli(
            "verify",
            "--stage2-s", str(self.s2),
            "--stage3-s", str(self.s3),
            "--registry", str(self.registry),
            "--legacy-tsv", str(self.tsv),
            "--uname", "Linux 6.18.58.1-microsoft-standard-WSL2 x86_64",
            "--cc-version", "gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0",
            "--checkout-root", self.checkout,
        )
        self.assertEqual(r2.returncode, sb.EXIT_LEDGER_MISMATCH, msg=r2.stdout + r2.stderr)

    def test_04_negative_malformed_registry_and_duplicate_keys_rejected(self) -> None:
        dup_json = '{"schema_version":"synkrisis.bootstrap_baselines.v1","schema_version":"synkrisis.bootstrap_baselines.v1"}'
        bad_reg = self.tmp / "dup.json"
        bad_reg.write_text(dup_json, encoding="utf-8")
        r = self._run_cli(
            "verify",
            "--stage2-s", str(self.s2),
            "--stage3-s", str(self.s3),
            "--registry", str(bad_reg),
            "--legacy-tsv", str(self.tsv),
            "--uname", "Linux 6.18.58.1-microsoft-standard-WSL2 x86_64",
            "--cc-version", "gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0",
            "--checkout-root", self.checkout,
        )
        self.assertEqual(r.returncode, sb.EXIT_MALFORMED, msg=r.stdout + r.stderr)

        # Tampered TSV (different SHA-256 than pinned frozen_sha256) -> EXIT_LEDGER_MISMATCH (7).
        tampered_tsv = self.tmp / "tampered.tsv"
        tampered_tsv.write_text("date\tcommit\tmd5_zcc2s\telisions\ttoolchain\tuname\tcomment\n", encoding="utf-8")
        r_tamper = self._run_cli(
            "verify",
            "--stage2-s", str(self.s2),
            "--stage3-s", str(self.s3),
            "--registry", str(self.registry),
            "--legacy-tsv", str(tampered_tsv),
            "--uname", "Linux 6.18.58.1-microsoft-standard-WSL2 x86_64",
            "--cc-version", "gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0",
            "--checkout-root", self.checkout,
        )
        self.assertEqual(r_tamper.returncode, sb.EXIT_LEDGER_MISMATCH, msg=r_tamper.stdout + r_tamper.stderr)
        self.assertIn("UNAUTHORIZED_BASELINE_CHANGE", r_tamper.stdout + r_tamper.stderr)

        # Malformed TSV whose hash matches a temporary registry's frozen_sha256 -> EXIT_MALFORMED (5).
        bad_tsv = self.tmp / "bad.tsv"
        bad_tsv.write_text("date\tcommit\tmd5_zcc2s\telisions\ttoolchain\tuname\tcomment\nbad\trow\n", encoding="utf-8")
        bad_reg_data = json.loads(json.dumps(self.reg_data))
        bad_reg_data["legacy_tsv"]["frozen_sha256"] = sb.sha256_bytes(bad_tsv.read_bytes())
        bad_tsv_reg = self.tmp / "bad_tsv_reg.json"
        bad_tsv_reg.write_text(json.dumps(bad_reg_data), encoding="utf-8")
        r_tsv = self._run_cli(
            "verify",
            "--stage2-s", str(self.s2),
            "--stage3-s", str(self.s3),
            "--registry", str(bad_tsv_reg),
            "--legacy-tsv", str(bad_tsv),
            "--uname", "Linux 6.18.58.1-microsoft-standard-WSL2 x86_64",
            "--cc-version", "gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0",
            "--checkout-root", self.checkout,
        )
        self.assertEqual(r_tsv.returncode, sb.EXIT_MALFORMED, msg=r_tsv.stdout + r_tsv.stderr)

        bad_md5_tsv = self.tmp / "bad_md5.tsv"
        bad_md5_tsv.write_text(
            "date\tcommit\tmd5_zcc2s\telisions\ttoolchain\tuname\tcomment\n"
            "2026-12-24T00:00:00Z\tabc\tnot_an_md5\t2213\tgcc 15.2.0\tLinux 6.18.58.1-microsoft-standard-WSL2 x86_64\tbad\n",
            encoding="utf-8",
        )
        bad_reg_data["legacy_tsv"]["frozen_sha256"] = sb.sha256_bytes(bad_md5_tsv.read_bytes())
        bad_md5_reg = self.tmp / "bad_md5_reg.json"
        bad_md5_reg.write_text(json.dumps(bad_reg_data), encoding="utf-8")
        r_md5 = self._run_cli(
            "verify",
            "--stage2-s", str(self.s2),
            "--stage3-s", str(self.s3),
            "--registry", str(bad_md5_reg),
            "--legacy-tsv", str(bad_md5_tsv),
            "--uname", "Linux 6.18.58.1-microsoft-standard-WSL2 x86_64",
            "--cc-version", "gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0",
            "--checkout-root", self.checkout,
        )
        self.assertEqual(r_md5.returncode, sb.EXIT_MALFORMED, msg=r_md5.stdout + r_md5.stderr)

    def test_05_negative_stage_divergence_and_normalizer_boundaries(self) -> None:
        self.s3.write_bytes(self.asm_bytes + b"    nop\n")
        r = self._run_cli(
            "verify",
            "--stage2-s", str(self.s2),
            "--stage3-s", str(self.s3),
            "--registry", str(self.registry),
            "--legacy-tsv", str(self.tsv),
            "--uname", "Linux 6.18.58.1-microsoft-standard-WSL2 x86_64",
            "--cc-version", "gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0",
            "--checkout-root", self.checkout,
        )
        self.assertEqual(r.returncode, sb.EXIT_STAGE_DIVERGENCE)
        self.assertIn("STAGE2_STAGE3_DIVERGENCE", r.stdout + r.stderr)

        # Wrong directory in .file 1 must fail closed rather than normalizing arbitrarily.
        self.s3.write_bytes(self.asm_bytes)
        r_bad_root = self._run_cli(
            "verify",
            "--stage2-s", str(self.s2),
            "--stage3-s", str(self.s3),
            "--registry", str(self.registry),
            "--legacy-tsv", str(self.tsv),
            "--uname", "Linux 6.18.58.1-microsoft-standard-WSL2 x86_64",
            "--cc-version", "gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0",
            "--checkout-root", "/wrong/dir",
        )
        self.assertEqual(r_bad_root.returncode, sb.EXIT_STAGE_DIVERGENCE)

        # Two .file .../zcc.c lines must be rejected (strict == 1 invariant).
        dup_file_asm = _make_padded_asm(
            f'    .file 1 "{self.checkout}/zcc.c"\n    .file 2 "{self.checkout}/zcc.c"\n'
        )
        self.s2.write_bytes(dup_file_asm)
        self.s3.write_bytes(dup_file_asm)
        r_dup_file = self._run_cli(
            "verify",
            "--stage2-s", str(self.s2),
            "--stage3-s", str(self.s3),
            "--registry", str(self.registry),
            "--legacy-tsv", str(self.tsv),
            "--uname", "Linux 6.18.58.1-microsoft-standard-WSL2 x86_64",
            "--cc-version", "gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0",
            "--checkout-root", self.checkout,
        )
        self.assertEqual(r_dup_file.returncode, sb.EXIT_STAGE_DIVERGENCE)

    def test_06_verification_is_readonly_and_enrollment_refuses_silent_overwrite(self) -> None:
        reg_before = self.registry.read_bytes()
        tsv_before = self.tsv.read_bytes()

        # Unknown env verify fails closed AND mutates neither file.
        self._run_cli(
            "verify",
            "--stage2-s", str(self.s2),
            "--stage3-s", str(self.s3),
            "--registry", str(self.registry),
            "--legacy-tsv", str(self.tsv),
            "--uname", "Linux 6.9.0-unknown x86_64",
            "--cc-version", "gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0",
            "--checkout-root", self.checkout,
        )
        self.assertEqual(self.registry.read_bytes(), reg_before)
        self.assertEqual(self.tsv.read_bytes(), tsv_before)

        # Trying to enroll mismatched active digest without --allow-update refuses (exit 8).
        mutated = _make_padded_asm(f'    .file 1 "{self.checkout}/zcc.c"\n', "    ret\n")
        self.s2.write_bytes(mutated)
        self.s3.write_bytes(mutated)
        r_enr = self._run_cli(
            "enroll",
            "--stage2-s", str(self.s2),
            "--stage3-s", str(self.s3),
            "--registry", str(self.registry),
            "--legacy-tsv", str(self.tsv),
            "--uname", "Linux 6.18.58.1-microsoft-standard-WSL2 x86_64",
            "--cc-version", "gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0",
            "--checkout-root", self.checkout,
            "--timestamp", "2026-12-24T05:00:00Z",
        )
        self.assertEqual(r_enr.returncode, sb.EXIT_ENROLLMENT_REFUSED)
        self.assertEqual(self.registry.read_bytes(), reg_before)

    def test_07_live_repo_registry_and_legacy_tsv_valid(self) -> None:
        reg_path = REPO_ROOT / "contracts" / "bootstrap_active_baselines.json"
        tsv_path = REPO_ROOT / "BOOTSTRAP_BASELINES.tsv"
        reg = sb.load_and_validate_registry(reg_path)
        for eid, entry in reg["environments"].items():
            policy = entry.get("legacy_tsv_policy", "match_toolchain_latest")
            info = sb.validate_legacy_tsv(
                reg,
                tsv_path,
                entry["env_kind"],
                entry["raw_md5"],
                check_frozen_hash=True,
                toolchain_major_minor=entry["compiler_major_minor"],
                legacy_tsv_policy=policy,
            )
            if policy == "match_toolchain_latest":
                self.assertEqual(info["latest_row_md5"], entry["raw_md5"], msg=f"mismatch for {eid}")
            else:
                self.assertEqual(info["policy"], "frozen_ledger_integrity_only")

    def test_08_multi_toolchain_identity_and_tsv_scoping_controls(self) -> None:
        # 1. Fail-closed UNQUALIFIED_ENVIRONMENT emits MEASURED_* telemetry and writes FAIL receipt without mutating registry.
        unqual_rec = self.tmp / "unqual_receipt.json"
        r_unq = self._run_cli(
            "verify",
            "--stage2-s", str(self.s2),
            "--stage3-s", str(self.s3),
            "--registry", str(self.registry),
            "--legacy-tsv", str(self.tsv),
            "--uname", "Linux 6.8.0-1018-azure x86_64",
            "--cc-version", "gcc (Ubuntu 13.3.0-6ubuntu2~24.04.1) 13.3.0",
            "--checkout-root", self.checkout,
            "--receipt-out", str(unqual_rec),
        )
        self.assertEqual(r_unq.returncode, sb.EXIT_UNQUALIFIED, msg=r_unq.stdout + r_unq.stderr)
        self.assertIn("UNQUALIFIED_ENVIRONMENT", r_unq.stdout + r_unq.stderr)
        self.assertIn("MEASURED_SHA256:", r_unq.stdout)
        self.assertIn("MEASURED_NORM_SHA256:", r_unq.stdout)
        rec_obj = json.loads(unqual_rec.read_text(encoding="utf-8"))
        self.assertEqual(rec_obj["status"], "FAIL")
        self.assertEqual(rec_obj["classification"], "UNQUALIFIED_ENVIRONMENT")
        self.assertEqual(rec_obj["measured"]["normalized_sha256"], self.norm_sha256)

        # 2. Exact compiler_patch mismatch (e.g. 15.2.1 vs pinned 15.2.0) fails closed cleanly.
        patched_reg = json.loads(json.dumps(self.reg_data))
        patched_reg["environments"]["wsl2_x86_64_gcc15_2"]["compiler_patch"] = "0"
        patched_reg_path = self.tmp / "patched_reg.json"
        patched_reg_path.write_text(json.dumps(patched_reg), encoding="utf-8")
        r_patch = self._run_cli(
            "verify",
            "--stage2-s", str(self.s2),
            "--stage3-s", str(self.s3),
            "--registry", str(patched_reg_path),
            "--legacy-tsv", str(self.tsv),
            "--uname", "Linux 6.18.58.1-microsoft-standard-WSL2 x86_64",
            "--cc-version", "gcc (Ubuntu 15.2.1-1ubuntu1) 15.2.1",
            "--checkout-root", self.checkout,
        )
        self.assertEqual(r_patch.returncode, sb.EXIT_UNQUALIFIED, msg=r_patch.stdout + r_patch.stderr)

        # 3. Toolchain scoping in validate_legacy_tsv isolates gcc 15.2 from appended gcc 13.3 Azure rows,
        #    and frozen_ledger_integrity_only validates frozen SHA-256 without overwriting history.
        az_checkout = "/home/runner/work/zcc-bootstrap-compiler/zcc-bootstrap-compiler"
        az13_asm = _make_padded_asm(f'    .file 1 "{az_checkout}/zcc.c"\n', "    ret\n")
        az13_s2 = self.tmp / "az13_2.s"
        az13_s3 = self.tmp / "az13_3.s"
        az13_s2.write_bytes(az13_asm)
        az13_s3.write_bytes(az13_asm)
        az13_md5 = sb.md5_bytes(az13_asm)
        az13_sha = sb.sha256_bytes(az13_asm)
        az13_norm = sb.sha256_bytes(sb.normalize_bootstrap_asm(az13_asm, az_checkout)[0])

        multi_tsv = self.tmp / "multi.tsv"
        multi_tsv.write_text(
            "date\tcommit\tmd5_zcc2s\telisions\ttoolchain\tuname\tcomment\n"
            "2026-11-22T02:55:00Z\t8b28903b\t8b28903bb66619f2c38397ae2a0ddfed\t2213\t"
            "gcc (Ubuntu 13.3.0-6ubuntu2~24.04.1) 13.3.0\tLinux 6.8.0-1018-azure x86_64\thistorical 13.3\n"
            f"2026-12-24T01:24:50Z\t19d3ab4b\t{self.raw_md5}\t2213\t"
            "gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0\tLinux 6.18.58.1-microsoft-standard-WSL2 x86_64\twsl 15.2\n"
            f"2026-12-24T01:47:41Z\t19d3ab4b\t{self.raw_md5}\t2213\t"
            "gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0\tLinux 7.0.0-1024-azure x86_64\tazure 15.2\n",
            encoding="utf-8",
        )
        multi_reg = json.loads(json.dumps(self.reg_data))
        multi_reg["legacy_tsv"]["frozen_sha256"] = sb.sha256_bytes(multi_tsv.read_bytes())
        multi_reg["environments"]["azure_x86_64_gcc13_3"] = {
            "env_kind": "azure",
            "arch": "x86_64",
            "compiler_family": "gcc",
            "compiler_major_minor": "13.3",
            "compiler_patch": "0",
            "compiler_version": "gcc (Ubuntu 13.3.0-6ubuntu2~24.04.1) 13.3.0",
            "legacy_tsv_policy": "frozen_ledger_integrity_only",
            "raw_md5": az13_md5,
            "raw_sha256": az13_sha,
            "normalized_sha256": az13_norm,
            "elisions": 2213,
        }
        multi_reg_path = self.tmp / "multi_reg.json"
        multi_reg_path.write_text(json.dumps(multi_reg), encoding="utf-8")

        r13 = self._run_cli(
            "verify",
            "--stage2-s", str(az13_s2),
            "--stage3-s", str(az13_s3),
            "--registry", str(multi_reg_path),
            "--legacy-tsv", str(multi_tsv),
            "--uname", "Linux 6.8.0-1018-azure x86_64",
            "--cc-version", "gcc (Ubuntu 13.3.0-6ubuntu2~24.04.1) 13.3.0",
            "--checkout-root", az_checkout,
        )
        self.assertEqual(r13.returncode, 0, msg=r13.stdout + r13.stderr)

        # Unknown legacy_tsv_policy must fail closed (EXIT_MALFORMED).
        bad_pol = json.loads(json.dumps(multi_reg))
        bad_pol["environments"]["azure_x86_64_gcc13_3"]["legacy_tsv_policy"] = "ignore_everything"
        bad_pol_path = self.tmp / "bad_pol.json"
        bad_pol_path.write_text(json.dumps(bad_pol), encoding="utf-8")
        r_pol = self._run_cli(
            "verify",
            "--stage2-s", str(az13_s2),
            "--stage3-s", str(az13_s3),
            "--registry", str(bad_pol_path),
            "--legacy-tsv", str(multi_tsv),
            "--uname", "Linux 6.8.0-1018-azure x86_64",
            "--cc-version", "gcc (Ubuntu 13.3.0-6ubuntu2~24.04.1) 13.3.0",
            "--checkout-root", az_checkout,
        )
        self.assertEqual(r_pol.returncode, sb.EXIT_MALFORMED, msg=r_pol.stdout + r_pol.stderr)

    def test_09_three_profile_polymorphia_matrix_and_negative_controls(self) -> None:
        live_reg = sb.load_and_validate_registry(REPO_ROOT / "contracts" / "bootstrap_active_baselines.json")
        for req_id in ("wsl2_x86_64_gcc15_2", "azure_x86_64_gcc15_2", "azure_x86_64_gcc13_3"):
            self.assertIn(req_id, live_reg["environments"])

        # Synthetic 3-profile verification sharing the same normalized SHA-256 across 2 GCC generations.
        az_checkout = "/home/runner/work/zcc-bootstrap-compiler/zcc-bootstrap-compiler"
        az_asm = _make_padded_asm(f'    .file 1 "{az_checkout}/zcc.c"\n')
        az_s2 = self.tmp / "poly_az_2.s"
        az_s3 = self.tmp / "poly_az_3.s"
        az_s2.write_bytes(az_asm)
        az_s3.write_bytes(az_asm)
        az_md5 = sb.md5_bytes(az_asm)
        az_sha = sb.sha256_bytes(az_asm)
        az_norm = sb.sha256_bytes(sb.normalize_bootstrap_asm(az_asm, az_checkout)[0])
        self.assertEqual(az_norm, self.norm_sha256)

        tsv3 = self.tmp / "poly.tsv"
        tsv3.write_text(
            "date\tcommit\tmd5_zcc2s\telisions\ttoolchain\tuname\tcomment\n"
            "2026-11-22T02:55:00Z\t8b28903b\t8b28903bb66619f2c38397ae2a0ddfed\t2213\t"
            "gcc (Ubuntu 13.3.0-6ubuntu2~24.04.1) 13.3.0\tLinux 6.8.0-1018-azure x86_64\thistorical\n"
            f"2026-12-24T01:24:50Z\t19d3ab4b\t{self.raw_md5}\t2213\t"
            "gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0\tLinux 6.18.58.1-microsoft-standard-WSL2 x86_64\twsl\n"
            f"2026-12-24T01:47:41Z\t19d3ab4b\t{az_md5}\t2213\t"
            "gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0\tLinux 7.0.0-1024-azure x86_64\tazure\n",
            encoding="utf-8",
        )
        reg3 = json.loads(json.dumps(self.reg_data))
        reg3["legacy_tsv"]["frozen_sha256"] = sb.sha256_bytes(tsv3.read_bytes())
        reg3["environments"]["wsl2_x86_64_gcc15_2"]["compiler_patch"] = "0"
        reg3["environments"]["wsl2_x86_64_gcc15_2"]["legacy_tsv_policy"] = "match_toolchain_latest"
        reg3["environments"]["azure_x86_64_gcc15_2"] = {
            "env_kind": "azure",
            "arch": "x86_64",
            "compiler_family": "gcc",
            "compiler_major_minor": "15.2",
            "compiler_patch": "0",
            "compiler_version": "gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0",
            "legacy_tsv_policy": "match_toolchain_latest",
            "raw_md5": az_md5,
            "raw_sha256": az_sha,
            "normalized_sha256": az_norm,
            "elisions": 2213,
        }
        reg3["environments"]["azure_x86_64_gcc13_3"] = {
            "env_kind": "azure",
            "arch": "x86_64",
            "compiler_family": "gcc",
            "compiler_major_minor": "13.3",
            "compiler_patch": "0",
            "compiler_version": "gcc (Ubuntu 13.3.0-6ubuntu2~24.04.1) 13.3.0",
            "legacy_tsv_policy": "frozen_ledger_integrity_only",
            "raw_md5": az_md5,
            "raw_sha256": az_sha,
            "normalized_sha256": az_norm,
            "elisions": 2213,
        }
        reg3_path = self.tmp / "reg3.json"
        reg3_path.write_text(json.dumps(reg3), encoding="utf-8")

        receipts = {}
        for eid, s2p, s3p, cr, un, cc in (
            (
                "wsl2_x86_64_gcc15_2",
                self.s2,
                self.s3,
                self.checkout,
                "Linux 6.18.58.1-microsoft-standard-WSL2 x86_64",
                "gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0",
            ),
            (
                "azure_x86_64_gcc15_2",
                az_s2,
                az_s3,
                az_checkout,
                "Linux 7.0.0-1024-azure x86_64",
                "gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0",
            ),
            (
                "azure_x86_64_gcc13_3",
                az_s2,
                az_s3,
                az_checkout,
                "Linux 7.0.0-1020-azure x86_64",
                "gcc (Ubuntu 13.3.0-6ubuntu2~24.04.1) 13.3.0",
            ),
        ):
            rec = self.tmp / f"{eid}.json"
            res = self._run_cli(
                "verify",
                "--stage2-s", str(s2p),
                "--stage3-s", str(s3p),
                "--registry", str(reg3_path),
                "--legacy-tsv", str(tsv3),
                "--uname", un,
                "--cc-version", cc,
                "--checkout-root", cr,
                "--receipt-out", str(rec),
            )
            self.assertEqual(res.returncode, 0, msg=f"{eid}: {res.stdout}\n{res.stderr}")
            receipts[eid] = rec

        for pair_b in ("azure_x86_64_gcc15_2", "azure_x86_64_gcc13_3"):
            rcmp = self._run_cli("compare", str(receipts["wsl2_x86_64_gcc15_2"]), str(receipts[pair_b]))
            self.assertEqual(rcmp.returncode, 0, msg=rcmp.stdout + rcmp.stderr)
            self.assertIn("CROSS_ENV_NORMALIZED_MATCH", rcmp.stdout)

        # Negative controls: AWS kernel & Clang & tampered frozen ledger remain fail-closed.
        aws_res = self._run_cli(
            "verify",
            "--stage2-s", str(az_s2),
            "--stage3-s", str(az_s3),
            "--registry", str(reg3_path),
            "--legacy-tsv", str(tsv3),
            "--uname", "Linux 7.0.0-1018-aws x86_64",
            "--cc-version", "gcc (Ubuntu 13.3.0-6ubuntu2~24.04.1) 13.3.0",
            "--checkout-root", az_checkout,
        )
        self.assertEqual(aws_res.returncode, sb.EXIT_UNQUALIFIED)
        self.assertIn("MEASURED_SHA256:", aws_res.stdout)

        tsv3_tamper = self.tmp / "poly_tamper.tsv"
        tsv3_tamper.write_text(tsv3.read_text(encoding="utf-8") + "# tamper\n", encoding="utf-8")
        res_tamper = self._run_cli(
            "verify",
            "--stage2-s", str(az_s2),
            "--stage3-s", str(az_s3),
            "--registry", str(reg3_path),
            "--legacy-tsv", str(tsv3_tamper),
            "--uname", "Linux 7.0.0-1020-azure x86_64",
            "--cc-version", "gcc (Ubuntu 13.3.0-6ubuntu2~24.04.1) 13.3.0",
            "--checkout-root", az_checkout,
        )
        self.assertEqual(res_tamper.returncode, sb.EXIT_LEDGER_MISMATCH)

    def test_10_katholikos_provenance_capsule_and_five_profile_controls(self) -> None:
        az_checkout = "/home/runner/work/zcc-bootstrap-compiler/zcc-bootstrap-compiler"
        az_asm = _make_padded_asm(f'    .file 1 "{az_checkout}/zcc.c"\n')
        az_s2 = self.tmp / "k5_az_2.s"
        az_s3 = self.tmp / "k5_az_3.s"
        az_s2.write_bytes(az_asm)
        az_s3.write_bytes(az_asm)
        az_md5 = sb.md5_bytes(az_asm)
        az_sha = sb.sha256_bytes(az_asm)
        az_norm = sb.sha256_bytes(sb.normalize_bootstrap_asm(az_asm, az_checkout)[0])

        capsule_p = self.tmp / "capsule.json"
        capsule_p.write_text(
            json.dumps({"gcc_dumpfullversion": "13.3.0", "gcc_dumpmachine": "x86_64-linux-gnu"}),
            encoding="utf-8",
        )

        # AWS kernel resolves strictly to aws_x86_64_gcc13_3 and fails closed until enrolled,
        # while writing --normalized-out and telemetry.
        aws_norm_out = self.tmp / "aws13.normalized.s"
        aws_unq_rec = self.tmp / "aws13_unq.json"
        r_aws_unq = self._run_cli(
            "verify",
            "--stage2-s", str(az_s2),
            "--stage3-s", str(az_s3),
            "--registry", str(self.registry),
            "--legacy-tsv", str(self.tsv),
            "--uname", "Linux 7.0.0-1018-aws x86_64",
            "--cc-version", "gcc (Ubuntu 13.3.0-6ubuntu2~24.04.1) 13.3.0",
            "--checkout-root", az_checkout,
            "--receipt-out", str(aws_unq_rec),
            "--normalized-out", str(aws_norm_out),
            "--toolchain-capsule", str(capsule_p),
            "--commit-full", "a" * 40,
            "--github-sha", "a" * 40,
            "--tree-sha", "b" * 40,
            "--pr-head-sha", "c" * 40,
            "--pr-base-sha", "d" * 40,
        )
        self.assertEqual(r_aws_unq.returncode, sb.EXIT_UNQUALIFIED, msg=r_aws_unq.stdout + r_aws_unq.stderr)
        self.assertIn("MEASURED_ENV_PROFILE: aws_x86_64_gcc13_3", r_aws_unq.stdout)
        self.assertTrue(aws_norm_out.is_file())
        self.assertEqual(sb.sha256_bytes(aws_norm_out.read_bytes()), az_norm)

        # Provenance mismatch: commit_full != github_sha must fail closed cleanly.
        r_prov_bad = self._run_cli(
            "verify",
            "--stage2-s", str(self.s2),
            "--stage3-s", str(self.s3),
            "--registry", str(self.registry),
            "--legacy-tsv", str(self.tsv),
            "--uname", "Linux 6.18.58.1-microsoft-standard-WSL2 x86_64",
            "--cc-version", "gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0",
            "--checkout-root", self.checkout,
            "--commit-full", "a" * 40,
            "--github-sha", "f" * 40,
        )
        self.assertEqual(r_prov_bad.returncode, sb.EXIT_MALFORMED, msg=r_prov_bad.stdout + r_prov_bad.stderr)
        self.assertIn("PROVENANCE_MISMATCH", r_prov_bad.stdout + r_prov_bad.stderr)

        # 5-profile convergence + raw normalized assembly byte cmp verification.
        tsv5 = self.tmp / "five.tsv"
        tsv5.write_text(
            "date\tcommit\tmd5_zcc2s\telisions\ttoolchain\tuname\tcomment\n"
            f"2026-12-24T01:24:50Z\t19d3ab4b\t{self.raw_md5}\t2213\t"
            "gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0\tLinux 6.18.58.1-microsoft-standard-WSL2 x86_64\twsl\n"
            f"2026-12-24T01:47:41Z\t19d3ab4b\t{az_md5}\t2213\t"
            "gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0\tLinux 7.0.0-1024-azure x86_64\tazure\n",
            encoding="utf-8",
        )
        reg5 = json.loads(json.dumps(self.reg_data))
        reg5["legacy_tsv"]["frozen_sha256"] = sb.sha256_bytes(tsv5.read_bytes())
        reg5["environments"]["wsl2_x86_64_gcc15_2"]["compiler_patch"] = "0"
        reg5["environments"]["wsl2_x86_64_gcc15_2"]["legacy_tsv_policy"] = "match_toolchain_latest"
        for eid, ekind, maj_min, cver, policy in (
            ("azure_x86_64_gcc15_2", "azure", "15.2", "gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0", "match_toolchain_latest"),
            ("azure_x86_64_gcc13_3", "azure", "13.3", "gcc (Ubuntu 13.3.0-6ubuntu2~24.04.1) 13.3.0", "frozen_ledger_integrity_only"),
            ("aws_x86_64_gcc15_2", "aws", "15.2", "gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0", "frozen_ledger_integrity_only"),
            ("aws_x86_64_gcc13_3", "aws", "13.3", "gcc (Ubuntu 13.3.0-6ubuntu2~24.04.1) 13.3.0", "frozen_ledger_integrity_only"),
        ):
            reg5["environments"][eid] = {
                "env_kind": ekind,
                "arch": "x86_64",
                "compiler_family": "gcc",
                "compiler_major_minor": maj_min,
                "compiler_patch": "0",
                "compiler_version": cver,
                "legacy_tsv_policy": policy,
                "raw_md5": az_md5,
                "raw_sha256": az_sha,
                "normalized_sha256": az_norm,
                "elisions": 2213,
            }
        reg5_p = self.tmp / "reg5.json"
        reg5_p.write_text(json.dumps(reg5), encoding="utf-8")

        recs, norms = {}, {}
        for eid, s2p, s3p, cr, un, cc in (
            ("wsl2_x86_64_gcc15_2", self.s2, self.s3, self.checkout, "Linux 6.18.58.1-microsoft-standard-WSL2 x86_64", "gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0"),
            ("azure_x86_64_gcc15_2", az_s2, az_s3, az_checkout, "Linux 7.0.0-1024-azure x86_64", "gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0"),
            ("azure_x86_64_gcc13_3", az_s2, az_s3, az_checkout, "Linux 7.0.0-1020-azure x86_64", "gcc (Ubuntu 13.3.0-6ubuntu2~24.04.1) 13.3.0"),
            ("aws_x86_64_gcc15_2", az_s2, az_s3, az_checkout, "Linux 7.0.0-1021-aws x86_64", "gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0"),
            ("aws_x86_64_gcc13_3", az_s2, az_s3, az_checkout, "Linux 7.0.0-1018-aws x86_64", "gcc (Ubuntu 13.3.0-6ubuntu2~24.04.1) 13.3.0"),
        ):
            rec_p = self.tmp / f"{eid}_5.json"
            nrm_p = self.tmp / f"{eid}_5.norm.s"
            r = self._run_cli(
                "verify",
                "--stage2-s", str(s2p),
                "--stage3-s", str(s3p),
                "--registry", str(reg5_p),
                "--legacy-tsv", str(tsv5),
                "--uname", un,
                "--cc-version", cc,
                "--checkout-root", cr,
                "--receipt-out", str(rec_p),
                "--normalized-out", str(nrm_p),
                "--toolchain-capsule", str(capsule_p),
                "--commit-full", "1" * 40,
                "--tree-sha", "2" * 40,
                "--parents", "3" * 40 + " " + "4" * 40,
                "--pr-head-sha", "4" * 40,
                "--pr-base-sha", "3" * 40,
            )
            self.assertEqual(r.returncode, 0, msg=f"{eid}: {r.stdout}\n{r.stderr}")
            recs[eid], norms[eid] = rec_p, nrm_p

        rec_obj = json.loads(recs["aws_x86_64_gcc13_3"].read_text(encoding="utf-8"))
        self.assertEqual(rec_obj["toolchain_capsule"]["gcc_dumpfullversion"], "13.3.0")
        self.assertEqual(len(rec_obj["provenance"]["parents"]), 2)

        for other in ("azure_x86_64_gcc15_2", "azure_x86_64_gcc13_3", "aws_x86_64_gcc15_2", "aws_x86_64_gcc13_3"):
            c_ok = self._run_cli(
                "compare", str(recs["wsl2_x86_64_gcc15_2"]), str(recs[other]),
                "--asm-a", str(norms["wsl2_x86_64_gcc15_2"]), "--asm-b", str(norms[other]),
            )
            self.assertEqual(c_ok.returncode, 0, msg=c_ok.stdout + c_ok.stderr)

        bad_norm = self.tmp / "tampered.norm.s"
        bad_norm.write_bytes(norms["aws_x86_64_gcc13_3"].read_bytes().replace(b"nop", b"ret", 1) + b"#")
        c_bad = self._run_cli(
            "compare", str(recs["wsl2_x86_64_gcc15_2"]), str(recs["aws_x86_64_gcc13_3"]),
            "--asm-a", str(norms["wsl2_x86_64_gcc15_2"]), "--asm-b", str(bad_norm),
        )
        self.assertEqual(c_bad.returncode, sb.EXIT_DRIFT)


if __name__ == "__main__":
    unittest.main(verbosity=2)
