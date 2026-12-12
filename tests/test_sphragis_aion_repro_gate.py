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


    def _make_autarkeia_slots(self, root: Path) -> tuple[list[Path], str, str, Path]:
        slots, s3_sha = _make_synthetic_slots(root, include_g35=True)
        inv_path = REPO_ROOT / "scripts" / "sphragis_pass_inventory.json"
        inv = json.loads(inv_path.read_text(encoding="utf-8"))
        pass_map = {item["path"]: item["sha256"] for item in inv["pass_sources"]}
        all63_bytes = b"SYNTHETIC_ALL63_STAGE3_ELF64_" * 128
        all63_sha = hashlib.sha256(all63_bytes).hexdigest()

        for idx, sd in enumerate(slots, start=1):
            (sd / "zcc-stage3-autarkeia-all63-linux-x86_64").write_bytes(all63_bytes)
            gdoc = json.loads((sd / f"g35_ddc_boundary_receipt_{idx}.json").read_text(encoding="utf-8"))
            gdoc["zcc_pass_total_count"] = inv["expected_total_count"]
            gdoc["zcc_pass_compilable_count"] = inv["expected_compilable_count"]
            gdoc["zcc_pass_ddc_identical_count"] = inv["expected_ddc_identical_count"]
            gdoc["zcc_pass_non_compilable_sources"] = []
            gdoc["pass_source_sha256s"] = pass_map
            gdoc["all63_self_compiled_raw_ddc_verified"] = True
            gdoc["all63_self_compiled_gen3_matches_stage3"] = True
            gdoc["all63_self_compiled_raw_sha256"] = all63_sha
            (sd / f"g35_ddc_boundary_receipt_{idx}.json").write_text(json.dumps(gdoc), encoding="utf-8")
            (sd / f"g52_g54_autogenesis_generational_receipt_{idx}.json").write_text(
                json.dumps({
                    "schema": "zkaedi.sphragis.g52_g54_autogenesis.v1",
                    "declared_tu_count": 63,
                    "fresh_generations_per_seed": 4,
                    "reused_object_count": 0,
                    "gcc_gen1_to_gen4_identical": True,
                    "clang_gen1_to_gen4_identical": True,
                    "cross_seed_gen4_identical": True,
                    "gen4_raw_bin_sha256": all63_sha,
                }),
                encoding="utf-8",
            )
        return slots, s3_sha, all63_sha, inv_path

    def test_09_autarkeia_62_pass_inventory_and_all63_happy_path(self):
        with tempfile.TemporaryDirectory(prefix="g46_ok_") as td:
            root = Path(td)
            slots, s3_sha, all63_sha, inv_path = self._make_autarkeia_slots(root)
            rc, receipt = evaluate_reproducibility_slots(
                slot_dirs=slots,
                attested_dir=root / "attested_bundle",
                diag_dir=root / "repro_diagnostics",
                subjects_path=root / "subjects.sha256",
                preregistered_sha256=s3_sha,
                require_g35=True,
                pass_inventory_path=inv_path,
                temporal_replay=True,
                preregistered_all63_sha256=all63_sha,
            )
            self.assertEqual(rc, 0)
            self.assertEqual(receipt["schema"], "zkaedi.sphragis.g57_autogenesis_repro.v4")
            self.assertTrue(receipt["pass_inventory_verified"])
            self.assertTrue(receipt["all63_3x_bit_identical"])
            self.assertTrue(receipt["all63_boundary_verified"])
            self.assertTrue(receipt["autogenesis_gen4_verified"])
            self.assertTrue(receipt["preregistered_all63_match"])
            self.assertTrue(receipt["temporal_replay_mode"])
            subjects_text = (root / "subjects.sha256").read_text(encoding="utf-8")
            self.assertIn("zcc-stage3-linux-x86_64", subjects_text)
            self.assertIn("zcc-stage3-autarkeia-all63-linux-x86_64", subjects_text)
            self.assertIn("g52_g54_autogenesis_generational_receipt.json", subjects_text)

    def test_10_negative_control_60_of_62_rejected_against_inventory(self):
        with tempfile.TemporaryDirectory(prefix="g46_60_") as td:
            root = Path(td)
            slots, _, _, inv_path = self._make_autarkeia_slots(root)
            gdoc = json.loads((slots[0] / "g35_ddc_boundary_receipt_1.json").read_text(encoding="utf-8"))
            gdoc["zcc_pass_compilable_count"] = 60
            gdoc["zcc_pass_ddc_identical_count"] = 60
            (slots[0] / "g35_ddc_boundary_receipt_1.json").write_text(json.dumps(gdoc), encoding="utf-8")
            rc, receipt = evaluate_reproducibility_slots(
                slot_dirs=slots,
                attested_dir=root / "attested_bundle",
                diag_dir=root / "repro_diagnostics",
                subjects_path=root / "subjects.sha256",
                require_g35=True,
                pass_inventory_path=inv_path,
            )
            self.assertEqual(rc, 1)
            self.assertFalse(receipt["pass_inventory_verified"])
            self.assertIn("pass_inventory_verified", receipt["failed_predicates"])

    def test_11_negative_control_undeclared_exclusion_or_source_hash_drift_rejected(self):
        with tempfile.TemporaryDirectory(prefix="g46_drift_") as td:
            root = Path(td)
            slots, _, _, inv_path = self._make_autarkeia_slots(root)
            gdoc = json.loads((slots[1] / "g35_ddc_boundary_receipt_2.json").read_text(encoding="utf-8"))
            gdoc["pass_source_sha256s"]["src/codegen.c"] = "0" * 64
            (slots[1] / "g35_ddc_boundary_receipt_2.json").write_text(json.dumps(gdoc), encoding="utf-8")
            rc, receipt = evaluate_reproducibility_slots(
                slot_dirs=slots,
                attested_dir=root / "attested_bundle",
                diag_dir=root / "repro_diagnostics",
                subjects_path=root / "subjects.sha256",
                require_g35=True,
                pass_inventory_path=inv_path,
            )
            self.assertEqual(rc, 1)
            self.assertIn("pass_inventory_verified", receipt["failed_predicates"])

    def test_12_negative_control_all63_slot_divergence_rejected(self):
        with tempfile.TemporaryDirectory(prefix="g46_all63_") as td:
            root = Path(td)
            slots, _, _, inv_path = self._make_autarkeia_slots(root)
            (slots[2] / "zcc-stage3-autarkeia-all63-linux-x86_64").write_bytes(b"TAMPERED_ALL63")
            rc, receipt = evaluate_reproducibility_slots(
                slot_dirs=slots,
                attested_dir=root / "attested_bundle",
                diag_dir=root / "repro_diagnostics",
                subjects_path=root / "subjects.sha256",
                require_g35=True,
                pass_inventory_path=inv_path,
            )
            self.assertEqual(rc, 1)
            self.assertFalse(receipt["all63_3x_bit_identical"])
            self.assertIn("all63_eq", receipt["failed_predicates"])

    def test_13_negative_control_temporal_replay_without_preregistered_rejected(self):
        with tempfile.TemporaryDirectory(prefix="g46_temp_") as td:
            root = Path(td)
            slots, _, all63_sha, inv_path = self._make_autarkeia_slots(root)
            rc, receipt = evaluate_reproducibility_slots(
                slot_dirs=slots,
                attested_dir=root / "attested_bundle",
                diag_dir=root / "repro_diagnostics",
                subjects_path=root / "subjects.sha256",
                preregistered_sha256="",
                require_g35=True,
                pass_inventory_path=inv_path,
                temporal_replay=True,
                preregistered_all63_sha256=all63_sha,
            )
            self.assertEqual(rc, 1)
            self.assertIn("temporal_replay_requires_preregistered_sha256", receipt["failed_predicates"])

    def test_14_autogenesis_gen4_non_temporal_attaches_all_8_subjects(self):
        with tempfile.TemporaryDirectory(prefix="g57_gen4_ok_") as td:
            root = Path(td)
            slots, s3_sha, all63_sha, inv_path = self._make_autarkeia_slots(root)
            rc, receipt = evaluate_reproducibility_slots(
                slot_dirs=slots,
                attested_dir=root / "attested_bundle",
                diag_dir=root / "repro_diagnostics",
                subjects_path=root / "subjects.sha256",
                preregistered_sha256=s3_sha,
                require_g35=True,
                pass_inventory_path=inv_path,
                temporal_replay=False,
                preregistered_all63_sha256=all63_sha,
            )
            self.assertEqual(rc, 0)
            lines = [ln for ln in (root / "subjects.sha256").read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(lines), 8)
            self.assertTrue(receipt["autogenesis_gen4_verified"])

    def test_15_negative_control_temporal_replay_without_all63_prereg_rejected_aut_02(self):
        with tempfile.TemporaryDirectory(prefix="g57_no_all63_") as td:
            root = Path(td)
            slots, s3_sha, _, inv_path = self._make_autarkeia_slots(root)
            rc, receipt = evaluate_reproducibility_slots(
                slot_dirs=slots,
                attested_dir=root / "attested_bundle",
                diag_dir=root / "repro_diagnostics",
                subjects_path=root / "subjects.sha256",
                preregistered_sha256=s3_sha,
                require_g35=True,
                pass_inventory_path=inv_path,
                temporal_replay=True,
                preregistered_all63_sha256="",
            )
            self.assertEqual(rc, 1)
            self.assertIn("temporal_replay_requires_preregistered_all63_sha256", receipt["failed_predicates"])

    def test_16_negative_control_preregistered_all63_mismatch_rejected_aut_02(self):
        with tempfile.TemporaryDirectory(prefix="g57_mis_63_") as td:
            root = Path(td)
            slots, s3_sha, _, inv_path = self._make_autarkeia_slots(root)
            rc, receipt = evaluate_reproducibility_slots(
                slot_dirs=slots,
                attested_dir=root / "attested_bundle",
                diag_dir=root / "repro_diagnostics",
                subjects_path=root / "subjects.sha256",
                preregistered_sha256=s3_sha,
                require_g35=True,
                pass_inventory_path=inv_path,
                temporal_replay=True,
                preregistered_all63_sha256="e" * 64,
            )
            self.assertEqual(rc, 1)
            self.assertFalse(receipt["preregistered_all63_match"])
            self.assertIn("preregistered_all63_match", receipt["failed_predicates"])

    def test_17_negative_control_reused_objects_rejected_aut_01(self):
        with tempfile.TemporaryDirectory(prefix="g57_reuse_") as td:
            root = Path(td)
            slots, s3_sha, all63_sha, inv_path = self._make_autarkeia_slots(root)
            d4 = json.loads((slots[0] / "g52_g54_autogenesis_generational_receipt_1.json").read_text(encoding="utf-8"))
            d4["reused_object_count"] = 62
            (slots[0] / "g52_g54_autogenesis_generational_receipt_1.json").write_text(json.dumps(d4), encoding="utf-8")
            rc, receipt = evaluate_reproducibility_slots(
                slot_dirs=slots,
                attested_dir=root / "attested_bundle",
                diag_dir=root / "repro_diagnostics",
                subjects_path=root / "subjects.sha256",
                preregistered_sha256=s3_sha,
                require_g35=True,
                pass_inventory_path=inv_path,
                temporal_replay=True,
                preregistered_all63_sha256=all63_sha,
            )
            self.assertEqual(rc, 1)
            self.assertFalse(receipt["autogenesis_gen4_verified"])
            self.assertIn("autogenesis_gen4_verified", receipt["failed_predicates"])

    def test_18_negative_control_cross_seed_gen4_divergence_rejected_aut_01(self):
        with tempfile.TemporaryDirectory(prefix="g57_seed_") as td:
            root = Path(td)
            slots, s3_sha, all63_sha, inv_path = self._make_autarkeia_slots(root)
            d4 = json.loads((slots[1] / "g52_g54_autogenesis_generational_receipt_2.json").read_text(encoding="utf-8"))
            d4["cross_seed_gen4_identical"] = False
            (slots[1] / "g52_g54_autogenesis_generational_receipt_2.json").write_text(json.dumps(d4), encoding="utf-8")
            rc, receipt = evaluate_reproducibility_slots(
                slot_dirs=slots,
                attested_dir=root / "attested_bundle",
                diag_dir=root / "repro_diagnostics",
                subjects_path=root / "subjects.sha256",
                preregistered_sha256=s3_sha,
                require_g35=True,
                pass_inventory_path=inv_path,
                temporal_replay=True,
                preregistered_all63_sha256=all63_sha,
            )
            self.assertEqual(rc, 1)
            self.assertFalse(receipt["autogenesis_gen4_verified"])
            self.assertIn("autogenesis_gen4_verified", receipt["failed_predicates"])


if __name__ == "__main__":
    unittest.main()
