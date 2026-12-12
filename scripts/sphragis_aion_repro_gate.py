#!/usr/bin/env python3
"""G33/G46/G57 AUTOGENESIS PHROURA: Fail-Closed Reproducibility, Fresh Gen-4 & Dual Preregistration Gate.

Closes AION-01, ATH-02, and AUT-02 by enforcing ALL mandatory predicates before attestation:
  - s3_eq: pairwise raw byte & SHA-256 equality of zcc-stage3-linux-x86_64 across all slots
  - s1_eq: pairwise raw byte & SHA-256 equality of zcc-stage1-linux-x86_64 across all slots
  - locks_eq: pairwise raw byte & SHA-256 equality of container_dpkg_lock_{i}.txt across all slots
  - ddc_all_verified: all slots verify raw_unstripped_fixpoint_verified=True & identical raw/asm SHA-256
  - g35_boundary_verified: when required/present, all slots prove Clang-pass behavioral equivalence & pass-DDC parity
  - pass_inventory_verified: when --pass-inventory is supplied, enforces exact 62/62 pass source SHAs & zero exclusions
  - all63_eq / all63_boundary_verified: bitwise equality & boundary verification for zcc-stage3-autarkeia-all63-linux-x86_64
  - autogenesis_gen4_verified: when inventory requires fresh Gen-4 reconstruction, verifies 0 reused objects,
    4 fresh 63-TU generations per seed (GCC & Clang), internal convergence, and cross-seed Gen-4 identity
  - preregistered_match: enforces expected Stage-3 raw SHA-256
  - preregistered_all63_match: enforces expected All-63 raw SHA-256 (mandatory in temporal replay when All-63 enabled)

Zero `assert` statements so behavior is identical under `python -O -B`.
"""

from __future__ import annotations

import argparse
import filecmp
import hashlib
import json
import os
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _all_pairwise_equal(paths: list[Path], digests: dict[str, str]) -> bool:
    if len(set(digests.values())) != 1:
        return False
    first = paths[0]
    for other in paths[1:]:
        if not filecmp.cmp(first, other, shallow=False):
            return False
    return True


def evaluate_reproducibility_slots(
    slot_dirs: list[Path],
    attested_dir: Path,
    diag_dir: Path,
    subjects_path: Path,
    preregistered_sha256: str = "",
    require_g35: bool = False,
    metadata: dict[str, str] | None = None,
    pass_inventory_path: Path | None = None,
    temporal_replay: bool = False,
    preregistered_all63_sha256: str = "",
) -> tuple[int, dict]:
    """Evaluate build slots fail-closed and return `(exit_code, receipt)`."""
    meta = dict(metadata or {})
    diag_dir.mkdir(parents=True, exist_ok=True)
    failed_predicates: list[str] = []

    if len(slot_dirs) < 2:
        raise ValueError(f"Expected >= 2 build slots, got {len(slot_dirs)}")

    autarkeia_mode = bool(pass_inventory_path is not None or temporal_replay or preregistered_all63_sha256.strip())

    inv_doc: dict | None = None
    expected_pass_map: dict[str, str] = {}
    require_all63 = False
    require_gen4 = False
    if pass_inventory_path is not None:
        if not pass_inventory_path.is_file():
            failed_predicates.append("pass_inventory_missing")
        else:
            try:
                inv_doc = json.loads(pass_inventory_path.read_text(encoding="utf-8"))
                expected_pass_map = {
                    str(item["path"]): str(item["sha256"])
                    for item in inv_doc.get("pass_sources", [])
                }
                require_all63 = bool(inv_doc.get("require_all63_self_compiled_link", False))
                require_gen4 = bool(inv_doc.get("require_fresh_gen4_reconstruction", False))
                if not expected_pass_map or len(expected_pass_map) != inv_doc.get("expected_total_count"):
                    failed_predicates.append("pass_inventory_malformed")
            except Exception:
                failed_predicates.append("pass_inventory_malformed")

    schema_id = (
        "zkaedi.sphragis.g57_autogenesis_repro.v4"
        if require_gen4 or bool(preregistered_all63_sha256.strip())
        else ("zkaedi.sphragis.g46_autarkeia_repro.v3" if autarkeia_mode else "zkaedi.sphragis.g33_phroura_repro.v2")
    )

    prereg = preregistered_sha256.strip().lower()
    prereg_all63 = preregistered_all63_sha256.strip().lower()
    if temporal_replay and not prereg:
        failed_predicates.append("temporal_replay_requires_preregistered_sha256")
    if temporal_replay and require_all63 and not prereg_all63:
        failed_predicates.append("temporal_replay_requires_preregistered_all63_sha256")

    s3_paths: list[Path] = []
    s1_paths: list[Path] = []
    all63_paths: list[Path] = []
    lock_paths: list[Path] = []
    ddc_paths: list[Path] = []
    g35_paths: list[Path] = []
    gen4_paths: list[Path] = []

    for idx, sdir in enumerate(slot_dirs, start=1):
        p_s3 = sdir / "zcc-stage3-linux-x86_64"
        p_s1 = sdir / "zcc-stage1-linux-x86_64"
        p_all63 = sdir / "zcc-stage3-autarkeia-all63-linux-x86_64"
        p_lock = sdir / f"container_dpkg_lock_{idx}.txt"
        p_ddc = sdir / f"ddc_in_container_receipt_{idx}.json"
        p_g35 = sdir / f"g35_ddc_boundary_receipt_{idx}.json"
        p_gen4 = sdir / f"g52_g54_autogenesis_generational_receipt_{idx}.json"
        req_items = [
            ("zcc-stage3-linux-x86_64", p_s3),
            ("zcc-stage1-linux-x86_64", p_s1),
            (f"container_dpkg_lock_{idx}.txt", p_lock),
            (f"ddc_in_container_receipt_{idx}.json", p_ddc),
        ]
        if require_all63:
            req_items.append(("zcc-stage3-autarkeia-all63-linux-x86_64", p_all63))
        if pass_inventory_path is not None:
            req_items.append((f"g35_ddc_boundary_receipt_{idx}.json", p_g35))
        if require_gen4:
            req_items.append((f"g52_g54_autogenesis_generational_receipt_{idx}.json", p_gen4))

        for req_name, req_p in req_items:
            if not req_p.is_file():
                failed_predicates.append(f"missing_slot_{idx}_{req_name}")
        s3_paths.append(p_s3)
        s1_paths.append(p_s1)
        all63_paths.append(p_all63)
        lock_paths.append(p_lock)
        ddc_paths.append(p_ddc)
        if p_g35.is_file():
            g35_paths.append(p_g35)
        if p_gen4.is_file():
            gen4_paths.append(p_gen4)

    if any(
        p.startswith("missing_slot_")
        or p.startswith("pass_inventory_")
        or p.startswith("temporal_replay_requires_")
        for p in failed_predicates
    ):
        receipt = {
            "schema": schema_id,
            "captured_utc": datetime.now(timezone.utc).isoformat(),
            "all_mandatory_predicates_passed": False,
            "failed_predicates": failed_predicates,
            "temporal_replay_mode": temporal_replay,
            "pass_inventory_verified": False if pass_inventory_path is not None else None,
            "autogenesis_gen4_verified": False if require_gen4 else None,
            "repository": meta.get("repository", ""),
            "source_commit": meta.get("source_commit", ""),
            "run_id": meta.get("run_id", ""),
            "run_attempt": meta.get("run_attempt", ""),
        }
        (diag_dir / "aion_reproducibility_receipt.json").write_text(
            json.dumps(receipt, indent=2) + "\n", encoding="utf-8"
        )
        return 1, receipt

    s3_shas = {str(i): sha256_file(p) for i, p in enumerate(s3_paths, start=1)}
    s1_shas = {str(i): sha256_file(p) for i, p in enumerate(s1_paths, start=1)}
    lock_shas = {str(i): sha256_file(p) for i, p in enumerate(lock_paths, start=1)}
    s3_bytes = {str(i): p.stat().st_size for i, p in enumerate(s3_paths, start=1)}
    s1_bytes = {str(i): p.stat().st_size for i, p in enumerate(s1_paths, start=1)}

    s3_eq = _all_pairwise_equal(s3_paths, s3_shas)
    s1_eq = _all_pairwise_equal(s1_paths, s1_shas)
    locks_eq = _all_pairwise_equal(lock_paths, lock_shas)

    if not s3_eq:
        failed_predicates.append("s3_eq")
    if not s1_eq:
        failed_predicates.append("s1_eq")
    if not locks_eq:
        failed_predicates.append("locks_eq")

    all63_present_all = all(p.is_file() for p in all63_paths)
    all63_shas: dict[str, str] | None = None
    all63_bytes: dict[str, int] | None = None
    all63_eq: bool | None = None
    if require_all63 or all63_present_all:
        all63_shas = {str(i): sha256_file(p) for i, p in enumerate(all63_paths, start=1)}
        all63_bytes = {str(i): p.stat().st_size for i, p in enumerate(all63_paths, start=1)}
        all63_eq = _all_pairwise_equal(all63_paths, all63_shas)
        if not all63_eq:
            failed_predicates.append("all63_eq")

    # Validate per-slot DDC receipts
    ddc_raw_set: set[str] = set()
    ddc_asm_set: set[str] = set()
    ddc_ok = True
    for idx, dp in enumerate(ddc_paths, start=1):
        try:
            doc = json.loads(dp.read_text(encoding="utf-8"))
        except Exception:
            ddc_ok = False
            break
        if doc.get("raw_unstripped_fixpoint_verified") is not True:
            ddc_ok = False
        raw_sha = doc.get("converged_stage3_raw_sha256", "")
        asm_sha = doc.get("converged_stage3_asm_sha256", "")
        if not re.fullmatch(r"[0-9a-f]{64}", str(raw_sha)):
            ddc_ok = False
        if not re.fullmatch(r"[0-9a-f]{64}", str(asm_sha)):
            ddc_ok = False
        if str(raw_sha) != s3_shas[str(idx)]:
            ddc_ok = False
        ddc_raw_set.add(str(raw_sha))
        ddc_asm_set.add(str(asm_sha))
    ddc_all_verified = ddc_ok and len(ddc_raw_set) == 1 and len(ddc_asm_set) == 1
    if not ddc_all_verified:
        failed_predicates.append("ddc_all_verified")

    # Validate G35/G54 boundary audit receipts when required or present
    g35_present_all = len(g35_paths) == len(slot_dirs)
    g35_present_any = len(g35_paths) > 0
    gen4_present_all = len(gen4_paths) == len(slot_dirs)
    g35_boundary_verified: bool | None = None
    pass_inventory_verified: bool | None = None
    all63_boundary_verified: bool | None = None
    autogenesis_gen4_verified: bool | None = None

    if require_g35 or g35_present_any or pass_inventory_path is not None:
        g35_ok = g35_present_all
        g35_asm_set: set[str] = set()
        g35_zcc_pass_counts: set[tuple[int, int]] = set()
        inv_ok = (inv_doc is not None and g35_present_all)
        all63_b_ok = (require_all63 and g35_present_all and all63_shas is not None)

        if g35_ok:
            for idx, gp in enumerate(g35_paths, start=1):
                try:
                    gdoc = json.loads(gp.read_text(encoding="utf-8"))
                except Exception:
                    g35_ok = False
                    inv_ok = False
                    all63_b_ok = False
                    break
                if gdoc.get("clang_pass_linked_asm_matches_stage3") is not True:
                    g35_ok = False
                c_asm = str(gdoc.get("clang_pass_linked_asm_sha256", ""))
                if not ddc_asm_set or c_asm not in ddc_asm_set:
                    g35_ok = False
                comp_cnt = gdoc.get("zcc_pass_compilable_count", -1)
                id_cnt = gdoc.get("zcc_pass_ddc_identical_count", -2)
                if not isinstance(comp_cnt, int) or comp_cnt <= 0 or comp_cnt != id_cnt:
                    g35_ok = False
                g35_asm_set.add(c_asm)
                g35_zcc_pass_counts.add((comp_cnt, id_cnt))

                if inv_doc is not None:
                    tot_cnt = gdoc.get("zcc_pass_total_count")
                    non_comp = gdoc.get("zcc_pass_non_compilable_sources")
                    slot_pass_map = gdoc.get("pass_source_sha256s")
                    if (
                        tot_cnt != inv_doc.get("expected_total_count")
                        or comp_cnt != inv_doc.get("expected_compilable_count")
                        or id_cnt != inv_doc.get("expected_ddc_identical_count")
                        or non_comp != inv_doc.get("declared_exclusions", [])
                        or slot_pass_map != expected_pass_map
                    ):
                        inv_ok = False

                if require_all63 and all63_shas is not None:
                    if (
                        gdoc.get("all63_self_compiled_raw_ddc_verified") is not True
                        or gdoc.get("all63_self_compiled_gen3_matches_stage3") is not True
                        or gdoc.get("all63_self_compiled_raw_sha256") != all63_shas[str(idx)]
                    ):
                        all63_b_ok = False

        g35_boundary_verified = bool(g35_ok and len(g35_asm_set) == 1 and len(g35_zcc_pass_counts) == 1)
        if not g35_boundary_verified:
            failed_predicates.append("g35_boundary_verified")

        if pass_inventory_path is not None:
            pass_inventory_verified = bool(inv_ok)
            if not pass_inventory_verified:
                failed_predicates.append("pass_inventory_verified")

        if require_all63:
            all63_boundary_verified = bool(all63_b_ok)
            if not all63_boundary_verified:
                failed_predicates.append("all63_boundary_verified")

    # Validate G52-G54 complete fresh 4-generation reconstruction receipt
    if require_gen4 or gen4_present_all:
        gen4_ok = gen4_present_all and (all63_shas is not None)
        if gen4_ok:
            for idx, gp4 in enumerate(gen4_paths, start=1):
                try:
                    d4 = json.loads(gp4.read_text(encoding="utf-8"))
                except Exception:
                    gen4_ok = False
                    break
                if (
                    d4.get("reused_object_count") != 0
                    or d4.get("declared_tu_count") != 63
                    or not isinstance(d4.get("fresh_generations_per_seed"), int)
                    or d4.get("fresh_generations_per_seed", 0) < 4
                    or d4.get("gcc_gen1_to_gen4_identical") is not True
                    or d4.get("clang_gen1_to_gen4_identical") is not True
                    or d4.get("cross_seed_gen4_identical") is not True
                    or d4.get("gen4_raw_bin_sha256") != all63_shas[str(idx)]
                ):
                    gen4_ok = False
        autogenesis_gen4_verified = bool(gen4_ok)
        if not autogenesis_gen4_verified:
            failed_predicates.append("autogenesis_gen4_verified")

    # Preregistered Stage-3 SHA-256 validation
    prereg_syntax_valid = True
    prereg_match: bool | None = None
    if prereg:
        if not re.fullmatch(r"[0-9a-f]{64}", prereg):
            prereg_syntax_valid = False
            prereg_match = False
            failed_predicates.append("preregistered_sha256_syntax")
        else:
            prereg_match = all(h == prereg for h in s3_shas.values())
            if not prereg_match:
                failed_predicates.append("preregistered_match")

    # Preregistered All-63 SHA-256 validation (AUT-02 / G57)
    prereg_all63_syntax_valid = True
    prereg_all63_match: bool | None = None
    if prereg_all63:
        if not re.fullmatch(r"[0-9a-f]{64}", prereg_all63):
            prereg_all63_syntax_valid = False
            prereg_all63_match = False
            failed_predicates.append("preregistered_all63_sha256_syntax")
        elif all63_shas is None:
            prereg_all63_match = False
            failed_predicates.append("preregistered_all63_match")
        else:
            prereg_all63_match = all(h == prereg_all63 for h in all63_shas.values())
            if not prereg_all63_match:
                failed_predicates.append("preregistered_all63_match")

    all_passed = len(failed_predicates) == 0

    receipt = {
        "schema": schema_id,
        "captured_utc": datetime.now(timezone.utc).isoformat(),
        "closes_finding": "AUT-01_AUT-02_AND_AION-01" if (require_gen4 or prereg_all63) else ("ATH-02" if autarkeia_mode else "AION-01"),
        "repository": meta.get("repository", ""),
        "source_commit": meta.get("source_commit", ""),
        "run_id": meta.get("run_id", ""),
        "run_attempt": meta.get("run_attempt", ""),
        "stage3_raw_sha256s": s3_shas,
        "stage3_raw_bytes": s3_bytes,
        "stage1_sha256s": s1_shas,
        "stage1_bytes": s1_bytes,
        "dpkg_lock_sha256s": lock_shas,
        "stage3_3x_bit_identical": s3_eq,
        "stage1_3x_bit_identical": s1_eq,
        "dpkg_locks_identical": locks_eq,
        "ddc_all_verified": ddc_all_verified,
        "g35_boundary_verified": g35_boundary_verified,
        "all63_raw_sha256s": all63_shas,
        "all63_raw_bytes": all63_bytes,
        "all63_3x_bit_identical": all63_eq,
        "all63_boundary_verified": all63_boundary_verified,
        "autogenesis_gen4_verified": autogenesis_gen4_verified,
        "pass_inventory_verified": pass_inventory_verified,
        "temporal_replay_mode": temporal_replay,
        "preregistered_expected_stage3_sha256": prereg or None,
        "preregistered_syntax_valid": prereg_syntax_valid,
        "preregistered_match": prereg_match,
        "preregistered_expected_all63_sha256": prereg_all63 or None,
        "preregistered_all63_syntax_valid": prereg_all63_syntax_valid,
        "preregistered_all63_match": prereg_all63_match,
        "all_mandatory_predicates_passed": all_passed,
        "failed_predicates": failed_predicates,
    }
    (diag_dir / "aion_reproducibility_receipt.json").write_text(
        json.dumps(receipt, indent=2) + "\n", encoding="utf-8"
    )

    if not all_passed:
        for idx in range(len(slot_dirs)):
            slot_num = idx + 1
            if s3_paths[idx].is_file():
                shutil.copy2(s3_paths[idx], diag_dir / f"zcc-stage3.build{slot_num}")
            if s1_paths[idx].is_file():
                shutil.copy2(s1_paths[idx], diag_dir / f"zcc-stage1.build{slot_num}")
            if all63_paths[idx].is_file():
                shutil.copy2(all63_paths[idx], diag_dir / f"zcc-stage3-autarkeia-all63.build{slot_num}")
            if ddc_paths[idx].is_file():
                shutil.copy2(ddc_paths[idx], diag_dir / f"ddc_{slot_num}.json")
            if lock_paths[idx].is_file():
                shutil.copy2(lock_paths[idx], diag_dir / f"dpkg_lock_{slot_num}.txt")
            if g35_present_any and idx < len(g35_paths):
                shutil.copy2(g35_paths[idx], diag_dir / f"g35_{slot_num}.json")
            if idx < len(gen4_paths):
                shutil.copy2(gen4_paths[idx], diag_dir / f"g52_g54_{slot_num}.json")
        return 1, receipt

    attested_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(s3_paths[0], attested_dir / "zcc-stage3-linux-x86_64")
    shutil.copy2(s1_paths[0], attested_dir / "zcc-stage1-linux-x86_64")
    os.chmod(attested_dir / "zcc-stage3-linux-x86_64", 0o755)
    os.chmod(attested_dir / "zcc-stage1-linux-x86_64", 0o755)
    if all63_present_all:
        shutil.copy2(all63_paths[0], attested_dir / "zcc-stage3-autarkeia-all63-linux-x86_64")
        os.chmod(attested_dir / "zcc-stage3-autarkeia-all63-linux-x86_64", 0o755)
    shutil.copy2(ddc_paths[0], attested_dir / "ddc_in_container_receipt.json")
    shutil.copy2(lock_paths[0], attested_dir / "container_dpkg_lock.txt")
    shutil.copy2(diag_dir / "aion_reproducibility_receipt.json", attested_dir / "aion_reproducibility_receipt.json")
    if g35_present_all:
        shutil.copy2(g35_paths[0], attested_dir / "g35_ddc_boundary_receipt.json")
    if gen4_present_all:
        shutil.copy2(gen4_paths[0], attested_dir / "g52_g54_autogenesis_generational_receipt.json")

    lines = []
    subject_prefix = attested_dir.name
    for p in sorted(attested_dir.rglob("*")):
        if p.is_file():
            rel = p.relative_to(attested_dir).as_posix()
            lines.append(f"{sha256_file(p)}  {subject_prefix}/{rel}")
    subjects_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0, receipt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fail-closed SPHRAGIS AUTOGENESIS reproducibility gate")
    parser.add_argument("--downloads-dir", type=Path, default=Path("downloaded_builds"))
    parser.add_argument("--slot-prefix", default="aion-build-")
    parser.add_argument("--slots", type=int, default=3)
    parser.add_argument("--attested-dir", type=Path, default=Path("attested_bundle"))
    parser.add_argument("--diag-dir", type=Path, default=Path("repro_diagnostics"))
    parser.add_argument("--subjects-out", type=Path, default=Path("subjects.sha256"))
    parser.add_argument("--preregistered-sha256", default=os.environ.get("PREREG_SHA", ""))
    parser.add_argument("--preregistered-all63-sha256", default=os.environ.get("PREREG_ALL63_SHA", ""))
    parser.add_argument("--require-g35", action="store_true")
    parser.add_argument("--pass-inventory", type=Path, default=None)
    parser.add_argument("--temporal-replay", action="store_true")
    args = parser.parse_args(argv)

    slot_dirs = [args.downloads_dir / f"{args.slot_prefix}{i}" for i in range(1, args.slots + 1)]
    metadata = {
        "repository": os.environ.get("GITHUB_REPO_VAL", ""),
        "source_commit": os.environ.get("GITHUB_SHA_VAL", ""),
        "run_id": os.environ.get("GITHUB_RUN_ID_VAL", ""),
        "run_attempt": os.environ.get("GITHUB_RUN_ATTEMPT_VAL", ""),
    }
    rc, receipt = evaluate_reproducibility_slots(
        slot_dirs=slot_dirs,
        attested_dir=args.attested_dir,
        diag_dir=args.diag_dir,
        subjects_path=args.subjects_out,
        preregistered_sha256=args.preregistered_sha256,
        require_g35=args.require_g35,
        metadata=metadata,
        pass_inventory_path=args.pass_inventory,
        temporal_replay=args.temporal_replay,
        preregistered_all63_sha256=args.preregistered_all63_sha256,
    )
    if rc != 0:
        print(f"FATAL: SPHRAGIS reproducibility gate failed: {receipt['failed_predicates']}", file=sys.stderr)
        return rc
    print(args.subjects_out.read_text(encoding="utf-8"), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
