#!/usr/bin/env python3
"""G33 PHROURA ABSOLUTE Negative Controls & Positive Contract Tests (closes AION-01)."""

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

from sphragis_aion_repro_gate import evaluate_reproducibility_slots  # noqa: E402


def _make_synthetic_slots(root: Path, include_g35: bool = True) -> tuple[list[Path], str]:
    s3_bytes = b"SYNTHETIC_STAGE3_ELF64_" * 128
    s1_bytes = b"SYNTHETIC_STAGE1_ELF64_" * 96
    lock_bytes = b"binutils=2.40-2\nclang=1:14.0-55.7~deb12u1\ngcc=4:12.2.0-3\n"
    s3_sha = hashlib.sha256(s3_bytes).hexdigest()
    asm_sha = hashlib.sha256(b"SYNTHETIC_ASM").hexdigest()

    slot_dirs: list[Path] = []
    for idx in (1, 2, 3):
        sd = root / f"aion-build-{idx}"
        sd.mkdir(parents=True, exist_ok=True)
        (sd / "zcc-stage3-linux-x86_64").write_bytes(s3_bytes)
        (sd / "zcc-stage1-linux-x86_64").write_bytes(s1_bytes)
        (sd / f"container_dpkg_lock_{idx}.txt").write_bytes(lock_bytes)
        (sd / f"ddc_in_container_receipt_{idx}.json").write_text(
            json.dumps({
                "raw_unstripped_fixpoint_verified": True,
                "converged_stage3_raw_sha256": s3_sha,
                "converged_stage3_asm_sha256": asm_sha,
            }),
            encoding="utf-8",
        )
        if include_g35:
            (sd / f"g35_ddc_boundary_receipt_{idx}.json").write_text(
                json.dumps({
                    "clang_pass_linked_asm_matches_stage3": True,
                    "clang_pass_linked_asm_sha256": asm_sha,
                    "zcc_pass_compilable_count": 60,
                    "zcc_pass_ddc_identical_count": 60,
                }),
                encoding="utf-8",
            )
        slot_dirs.append(sd)
    return slot_dirs, s3_sha


class TestSphragisAionReproGate(unittest.TestCase):
    def test_01_happy_path_with_and_without_preregistered(self):
        for with_prereg in (False, True):
            with tempfile.TemporaryDirectory(prefix="g33_ok_") as td:
                root = Path(td)
                slots, s3_sha = _make_synthetic_slots(root, include_g35=True)
                rc, receipt = evaluate_reproducibility_slots(
                    slot_dirs=slots,
                    attested_dir=root / "attested_bundle",
                    diag_dir=root / "repro_diagnostics",
                    subjects_path=root / "subjects.sha256",
                    preregistered_sha256=s3_sha if with_prereg else "",
                    require_g35=True,
                )
                self.assertEqual(rc, 0)
                self.assertTrue(receipt["all_mandatory_predicates_passed"])
                self.assertEqual(receipt["failed_predicates"], [])
                self.assertTrue((root / "subjects.sha256").is_file())
                self.assertIn("g35_ddc_boundary_receipt.json", (root / "subjects.sha256").read_text(encoding="utf-8"))

    def test_02_negative_control_stage3_divergence_rejected(self):
        with tempfile.TemporaryDirectory(prefix="g33_s3_") as td:
            root = Path(td)
            slots, _ = _make_synthetic_slots(root)
            (slots[1] / "zcc-stage3-linux-x86_64").write_bytes(b"TAMPERED_STAGE3")
            rc, receipt = evaluate_reproducibility_slots(
                slot_dirs=slots,
                attested_dir=root / "attested_bundle",
                diag_dir=root / "repro_diagnostics",
                subjects_path=root / "subjects.sha256",
                require_g35=True,
            )
            self.assertEqual(rc, 1)
            self.assertIn("s3_eq", receipt["failed_predicates"])
            self.assertFalse((root / "subjects.sha256").exists())

    def test_03_negative_control_stage1_divergence_rejected_aion_01(self):
        with tempfile.TemporaryDirectory(prefix="g33_s1_") as td:
            root = Path(td)
            slots, _ = _make_synthetic_slots(root)
            (slots[2] / "zcc-stage1-linux-x86_64").write_bytes(b"DIVERGENT_STAGE1_SEED")
            rc, receipt = evaluate_reproducibility_slots(
                slot_dirs=slots,
                attested_dir=root / "attested_bundle",
                diag_dir=root / "repro_diagnostics",
                subjects_path=root / "subjects.sha256",
                require_g35=True,
            )
            self.assertEqual(rc, 1)
            self.assertTrue(receipt["stage3_3x_bit_identical"])
            self.assertFalse(receipt["stage1_3x_bit_identical"])
            self.assertIn("s1_eq", receipt["failed_predicates"])
            self.assertFalse((root / "subjects.sha256").exists())

    def test_04_negative_control_dpkg_lock_divergence_rejected_aion_01(self):
        with tempfile.TemporaryDirectory(prefix="g33_lock_") as td:
            root = Path(td)
            slots, _ = _make_synthetic_slots(root)
            (slots[1] / "container_dpkg_lock_2.txt").write_bytes(b"gcc=4:12.2.0-4\n")
            rc, receipt = evaluate_reproducibility_slots(
                slot_dirs=slots,
                attested_dir=root / "attested_bundle",
                diag_dir=root / "repro_diagnostics",
                subjects_path=root / "subjects.sha256",
                require_g35=True,
            )
            self.assertEqual(rc, 1)
            self.assertTrue(receipt["stage3_3x_bit_identical"])
            self.assertTrue(receipt["stage1_3x_bit_identical"])
            self.assertFalse(receipt["dpkg_locks_identical"])
            self.assertIn("locks_eq", receipt["failed_predicates"])
            self.assertFalse((root / "subjects.sha256").exists())

    def test_05_negative_control_ddc_fixpoint_false_rejected(self):
        with tempfile.TemporaryDirectory(prefix="g33_ddc_") as td:
            root = Path(td)
            slots, s3_sha = _make_synthetic_slots(root)
            doc = json.loads((slots[0] / "ddc_in_container_receipt_1.json").read_text(encoding="utf-8"))
            doc["raw_unstripped_fixpoint_verified"] = False
            (slots[0] / "ddc_in_container_receipt_1.json").write_text(json.dumps(doc), encoding="utf-8")
            rc, receipt = evaluate_reproducibility_slots(
                slot_dirs=slots,
                attested_dir=root / "attested_bundle",
                diag_dir=root / "repro_diagnostics",
                subjects_path=root / "subjects.sha256",
                preregistered_sha256=s3_sha,
                require_g35=True,
            )
            self.assertEqual(rc, 1)
            self.assertIn("ddc_all_verified", receipt["failed_predicates"])

    def test_06_negative_control_preregistered_mismatch_rejected(self):
        with tempfile.TemporaryDirectory(prefix="g33_pre_mis_") as td:
            root = Path(td)
            slots, _ = _make_synthetic_slots(root)
            rc, receipt = evaluate_reproducibility_slots(
                slot_dirs=slots,
                attested_dir=root / "attested_bundle",
                diag_dir=root / "repro_diagnostics",
                subjects_path=root / "subjects.sha256",
                preregistered_sha256="f" * 64,
                require_g35=True,
            )
            self.assertEqual(rc, 1)
            self.assertIn("preregistered_match", receipt["failed_predicates"])

    def test_07_negative_control_preregistered_malformed_rejected(self):
        with tempfile.TemporaryDirectory(prefix="g33_pre_bad_") as td:
            root = Path(td)
            slots, _ = _make_synthetic_slots(root)
            rc, receipt = evaluate_reproducibility_slots(
                slot_dirs=slots,
                attested_dir=root / "attested_bundle",
                diag_dir=root / "repro_diagnostics",
                subjects_path=root / "subjects.sha256",
                preregistered_sha256="not-a-sha256",
                require_g35=True,
            )
            self.assertEqual(rc, 1)
            self.assertFalse(receipt["preregistered_syntax_valid"])
            self.assertIn("preregistered_sha256_syntax", receipt["failed_predicates"])

    def test_08_negative_control_g35_boundary_failure_rejected(self):
        with tempfile.TemporaryDirectory(prefix="g33_g35_") as td:
            root = Path(td)
            slots, _ = _make_synthetic_slots(root)
            doc = json.loads((slots[2] / "g35_ddc_boundary_receipt_3.json").read_text(encoding="utf-8"))
            doc["clang_pass_linked_asm_matches_stage3"] = False
            (slots[2] / "g35_ddc_boundary_receipt_3.json").write_text(json.dumps(doc), encoding="utf-8")
            rc, receipt = evaluate_reproducibility_slots(
                slot_dirs=slots,
                attested_dir=root / "attested_bundle",
                diag_dir=root / "repro_diagnostics",
                subjects_path=root / "subjects.sha256",
                require_g35=True,
            )
            self.assertEqual(rc, 1)
            self.assertIn("g35_boundary_verified", receipt["failed_predicates"])


if __name__ == "__main__":
    unittest.main()
