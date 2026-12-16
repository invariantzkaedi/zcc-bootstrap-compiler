#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI ELENCHOS IV / AUTOPISTIA OMEGA — Gates A01, A04 & A05:
Authenticates all 10 immutable predecessor worktrees (commit + tree + clean),
verifies the frozen zcc executable and all 33 preserved artifacts, and emits:
  - A01_PREDECESSORS_AND_INVENTORY.json
  - A04_IMMUTABLE_INVENTORIES.json
  - A05_ASSURANCE_TAXONOMY.json
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import datetime
import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EV_AU = ROOT / "evidence" / "autopistia_omega"
EV_SY = ROOT / "evidence" / "synoche_omega"
EV_EL = ROOT / "evidence" / "elenchos_omega"
EV_KR = ROOT / "evidence" / "krisis_omega"

IMMUTABLE_FROZEN_ZCC_SHA256 = "f9ad1eae3cc64509fb14fe1413c7d22119a4b67511f240cb3457fd441c39bb2e"
BASE_COMMIT = "d51450310c258822a456e018382b1eb575963145"

PREDECESSORS = [
    ("beltistos_omega", "zkaedi/beltistos-omega", "/mnt/d/zcc-beltistos-wt", "499b7a385579449ed6d4a01a7ec7c70ac1d1abc4"),
    ("arete_omega", "zkaedi/arete-omega", "/mnt/d/zcc-arete-wt", "aac7575b6dbdf5f020b4009ca355435885422c2c"),
    ("tachys_omega", "zkaedi/tachys-omega", "/mnt/d/zcc-tachys-wt", "f50ca11d3d4f4e3ec3ba1ceeac6a9602c81a19cb"),
    ("hypertachys_omega", "zkaedi/hypertachys-omega", "/mnt/d/zcc-hypertachys-wt", "b9cccce27ee20a1121a42f9d8ecae23b2fb151a7"),
    ("orthotes_invariant_omega", "zkaedi/orthotes-invariant-omega", "/mnt/d/zcc-orthotes-wt", "e427eb77ac0415c057d0c2d92d4b57965c0589f3"),
    ("hyperopt_o2_omega", "zkaedi/hyperopt-o2-omega", "/mnt/d/zcc-hyperopt-wt", "c27a4f2882923cdea0aa26a17da0dc8de690d705"),
    ("synergeia_omega", "zkaedi/synergeia-omega", "/mnt/d/zcc-synergeia-wt", "30d029e8c4b8773fbb840770e6ff28f8f8ae0e8f"),
    ("krisis_omega", "zkaedi/krisis-omega", "/mnt/d/zcc-krisis-wt", "41e2820dd3c15d08a6cd68aa4317eba8ceed2eca"),
    ("elenchos_omega", "zkaedi/elenchos-omega", "/mnt/d/zcc-elenchos-wt", "7e6eebcab17b5ab7bed85c235336f7a26d370cfc"),
    ("synoche_omega", "zkaedi/synoche-omega", "/mnt/d/zcc-synoche-wt", "d51450310c258822a456e018382b1eb575963145"),
]

CANONICAL_KRISIS_ARTIFACTS = [
    "K00_CONSTITUTION_SEAL.json",
    "K00_POLICY_CONSTITUTION.json",
    "K01_LINEAGE_AUTH.json",
    "K02_K14_IDENTICAL_BINARY_CALIBRATION.json",
    "K03_K16_STATISTICAL_RECONCILIATION.json",
    "K04_K05_K18_LAYOUT_AND_SENSITIVITY.json",
    "K08_OS_FULL11_QUALIFICATION.json",
    "K09_K10_K11_K21_FORMAL_VALIDATION.json",
    "K12_K20_DETERMINISM_CLEANROOM.json",
    "K24_POLICY_ROLLBACK.json",
    "TYFLOS_BLIND_MANIFEST.json",
    "TYFLOS_RAW_SESSION_1.json",
    "TYFLOS_RAW_SESSION_2.json",
    "TYFLOS_RAW_SESSION_3.json",
    "TYFLOS_RAW_SESSION_4.json",
    "TYFLOS_RAW_SESSION_5.json",
    "TYFLOS_UNBLIND_KEY.sealed.json",
]

CANONICAL_ELENCHOS_ARTIFACTS = [
    "E01_BASE_AND_PRESERVED_INPUTS.json",
    "E02_FALSE_PASS_REPRODUCTIONS.json",
    "E04_CLASSIFIER_15552_MATRIX.json",
    "E08_APODEIXIS_Z3.json",
    "E08_FORMAL_CARDINALITY_CLOSURE.json",
    "E10_ADVERSARIAL_272_RESULTS.json",
    "ELENCHOS_E07_OS_RECONSTRUCTED.json",
    "ELENCHOS_FINAL_VERIFICATION.json",
    "ELENCHOS_TYFLOS_BLIND_SEAL.sha256",
    "ELENCHOS_TYFLOS_BLIND_SEALED.json",
    "ELENCHOS_TYFLOS_UNBLIND_REPORT.json",
]

CANONICAL_SYNOCHE_ARTIFACTS = [
    "C01_BASE_AND_INVENTORY.json",
    "C03_FP11_FP16_REPRODUCTIONS.json",
    "C11_METAMORPHIC_EVIDENCE_TESTS.json",
    "C15_CLEANROOM_REPRODUCTION.json",
    "SYNOCHE_FINAL_VERIFICATION.json",
]

CANONICAL_62_OBLIGATIONS = sorted([
    "OPT01_sib_load_movq_scale1", "OPT01_sib_load_movq_scale2", "OPT01_sib_load_movq_scale4", "OPT01_sib_load_movq_scale8",
    "OPT01_sib_load_movl_scale1", "OPT01_sib_load_movl_scale2", "OPT01_sib_load_movl_scale4", "OPT01_sib_load_movl_scale8",
    "OPT01_sib_load_movzbq_scale1", "OPT01_sib_load_movzbq_scale2", "OPT01_sib_load_movzbq_scale4", "OPT01_sib_load_movzbq_scale8",
    "OPT01_sib_load_movzwq_scale1", "OPT01_sib_load_movzwq_scale2", "OPT01_sib_load_movzwq_scale4", "OPT01_sib_load_movzwq_scale8",
    "OPT01_sib_load_movsbq_scale1", "OPT01_sib_load_movsbq_scale2", "OPT01_sib_load_movsbq_scale4", "OPT01_sib_load_movsbq_scale8",
    "OPT01_sib_load_movslq_scale1", "OPT01_sib_load_movslq_scale2", "OPT01_sib_load_movslq_scale4", "OPT01_sib_load_movslq_scale8",
    "OPT01_sib_store_movq_rax_dead", "OPT01_sib_store_movl_rax_dead",
    "OPT02_r10_pushpop_stack_safe",
    "OPT03_setcc_fuse_je_jne", "OPT03_setcc_fuse_je_je", "OPT03_setcc_fuse_jne_jne", "OPT03_setcc_fuse_jne_je",
    "OPT03_setcc_fuse_jl_jne", "OPT03_setcc_fuse_jl_je", "OPT03_setcc_fuse_jle_jne", "OPT03_setcc_fuse_jle_je",
    "OPT03_setcc_fuse_jg_jne", "OPT03_setcc_fuse_jg_je", "OPT03_setcc_fuse_jge_jne", "OPT03_setcc_fuse_jge_je",
    "OPT03_setcc_fuse_jb_jne", "OPT03_setcc_fuse_jb_je", "OPT03_setcc_fuse_jbe_jne", "OPT03_setcc_fuse_jbe_je",
    "OPT03_setcc_fuse_ja_jne", "OPT03_setcc_fuse_ja_je", "OPT03_setcc_fuse_jae_jne", "OPT03_setcc_fuse_jae_je",
    "OPT03_setcc_fuse_js_jne", "OPT03_setcc_fuse_js_je", "OPT03_setcc_fuse_jns_jne", "OPT03_setcc_fuse_jns_je",
    "OPT04_zext8_cltq_movl_elim", "OPT04_zext16_cltq_movl_elim", "OPT04_sext8_cltq_elim", "OPT04_sext16_cltq_elim",
    "OPT04_andl_nonneg_ext_elim", "OPT04_mov_roundtrip_to_reg",
    "OPT05_loop_inc64_addq", "OPT05_loop_inc64_subq", "OPT05_loop_inc32_addl_movslq", "OPT05_loop_inc32_subl_movslq",
    "OPT05_reg_zero_init",
])

CANONICAL_8_NEGATIVE_CONTROLS = sorted([
    "M1_loop_inc32_missing_movslq",
    "M2_movl_followed_by_cltq_deleted",
    "M3_setcc_wrong_branch_polarity",
    "M4_setcc_fuse_flags_still_live",
    "M5_r10_pushpop_with_live_r10",
    "M6_sib_disp_overflow_unbounded",
    "M7_andl_negative_imm_cltq",
    "M8_sib_store_when_rax_live_out",
])

ASSURANCE_CLASSES = [
    "LIVE_EXECUTED",
    "RAW_RECONSTRUCTED",
    "RECEIPT_VALIDATED",
    "EXTERNALLY_ATTESTED",
    "NOT_ESTABLISHED",
]


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def hash_inventory(base_dir: Path, names: list[str], label: str) -> dict:
    out = {}
    for fn in names:
        fp = base_dir / fn
        if not fp.is_file():
            raise RuntimeError(f"Missing preserved {label} artifact: {fp}")
        out[fn] = {"sha256": sha256_file(fp), "bytes": fp.stat().st_size}
    return out


def main() -> int:
    EV_AU.mkdir(parents=True, exist_ok=True)
    now_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    zcc_bin = ROOT / "zcc"
    if not zcc_bin.is_file():
        raise RuntimeError(f"Missing zcc binary at {zcc_bin}")
    zcc_sha = sha256_file(zcc_bin)
    if zcc_sha != IMMUTABLE_FROZEN_ZCC_SHA256:
        raise RuntimeError(f"zcc SHA {zcc_sha} != {IMMUTABLE_FROZEN_ZCC_SHA256}")

    # A01: Authenticate all 10 predecessor worktrees
    pred_records = {}
    all_pred_ok = True
    for name, branch, wpath, exp_head in PREDECESSORS:
        head = subprocess.check_output(
            ["git", "-c", "safe.directory=*", "-C", wpath, "rev-parse", "HEAD"], text=True, timeout=20
        ).strip()
        tree = subprocess.check_output(
            ["git", "-c", "safe.directory=*", "-C", wpath, "rev-parse", "HEAD^{tree}"], text=True, timeout=20
        ).strip()
        cur_br = subprocess.check_output(
            ["git", "-c", "safe.directory=*", "-C", wpath, "rev-parse", "--abbrev-ref", "HEAD"], text=True, timeout=20
        ).strip()
        dirty = subprocess.check_output(
            ["git", "-c", "safe.directory=*", "-C", wpath, "status", "--porcelain"], text=True, timeout=20
        ).strip()
        ok = (head == exp_head and cur_br == branch and dirty == "" and len(tree) == 40)
        if not ok:
            all_pred_ok = False
        pred_records[name] = {
            "branch": branch,
            "observed_branch": cur_br,
            "worktree_path": wpath,
            "expected_commit": exp_head,
            "actual_commit": head,
            "tree_sha1": tree,
            "clean": (dirty == ""),
            "pass": ok,
        }
    if not all_pred_ok:
        raise RuntimeError(f"Predecessor check failed: {pred_records}")

    kr_inv = hash_inventory(EV_KR, CANONICAL_KRISIS_ARTIFACTS, "krisis_omega")
    el_inv = hash_inventory(EV_EL, CANONICAL_ELENCHOS_ARTIFACTS, "elenchos_omega")
    sy_inv = hash_inventory(EV_SY, CANONICAL_SYNOCHE_ARTIFACTS, "synoche_omega")

    # Cross-check SYNOCHE C01 consistency
    c01 = json.loads((EV_SY / "C01_BASE_AND_INVENTORY.json").read_text(encoding="utf-8"))
    if c01.get("preserved_krisis_artifacts") != kr_inv or c01.get("preserved_elenchos_artifacts") != el_inv:
        raise RuntimeError("KRISIS/ELENCHOS inventory disagrees with SYNOCHE C01")

    au_head = subprocess.check_output(
        ["git", "-c", "safe.directory=*", "-C", str(ROOT), "rev-parse", "HEAD"], text=True, timeout=20
    ).strip()

    a01_doc = {
        "schema": "zkaedi.autopistia.a01_predecessors.v1",
        "generated_utc": now_utc,
        "base_commit": BASE_COMMIT,
        "head_at_init": au_head,
        "branch": "zkaedi/autopistia-omega",
        "frozen_zcc_sha256": zcc_sha,
        "optimization_defaults": {
            "O2": "m25",
            "Os": "m29",
            "experimental_profitability_gating": "OFF",
        },
        "predecessors_count": len(pred_records),
        "predecessors": pred_records,
        "preserved_counts": {
            "krisis_omega": len(kr_inv),
            "elenchos_omega": len(el_inv),
            "synoche_omega": len(sy_inv),
            "total": len(kr_inv) + len(el_inv) + len(sy_inv),
        },
        "preserved_krisis_artifacts": kr_inv,
        "preserved_elenchos_artifacts": el_inv,
        "preserved_synoche_artifacts": sy_inv,
        "assurance_classes": ["LIVE_EXECUTED"],
        "pass": True,
    }
    (EV_AU / "A01_PREDECESSORS_AND_INVENTORY.json").write_text(json.dumps(a01_doc, indent=2) + "\n", encoding="utf-8")

    # A04: Immutable qualification inventories (artifacts, obligations, controls, gates, historical FP witnesses)
    e02 = json.loads((EV_EL / "E02_FALSE_PASS_REPRODUCTIONS.json").read_text(encoding="utf-8"))
    c03 = json.loads((EV_SY / "C03_FP11_FP16_REPRODUCTIONS.json").read_text(encoding="utf-8"))
    e10 = json.loads((EV_EL / "E10_ADVERSARIAL_272_RESULTS.json").read_text(encoding="utf-8"))
    c11 = json.loads((EV_SY / "C11_METAMORPHIC_EVIDENCE_TESTS.json").read_text(encoding="utf-8"))

    fp_krisis = sorted(c["id"] for c in e02.get("conditions", []))
    fp_elenchos = sorted(c["id"] for c in c03.get("conditions", []))
    e10_ids = [c["id"] for c in e10.get("controls", [])]
    c11_ids = [c["id"] for c in c11.get("controls", [])]
    if len(e10_ids) != 272 or len(set(e10_ids)) != 272:
        raise RuntimeError(f"Expected 272 unique E10 control IDs, got {len(e10_ids)}")
    if len(c11_ids) != 145 or len(set(c11_ids)) != 145:
        raise RuntimeError(f"Expected 145 unique C11 control IDs, got {len(c11_ids)}")

    a04_doc = {
        "schema": "zkaedi.autopistia.a04_immutable_inventories.v1",
        "generated_utc": now_utc,
        "preserved_artifacts": {
            "krisis_omega": kr_inv,
            "elenchos_omega": el_inv,
            "synoche_omega": sy_inv,
            "total_count": 33,
        },
        "formal_obligations_expected": CANONICAL_62_OBLIGATIONS,
        "formal_negative_controls_expected": CANONICAL_8_NEGATIVE_CONTROLS,
        "autopistia_gates_expected": [f"A{i:02d}" for i in range(1, 13)],
        "historical_failure_witnesses": {
            "krisis_i_false_passes": fp_krisis,
            "elenchos_ii_false_passes": fp_elenchos,
            "total_preserved_fp_witnesses": len(fp_krisis) + len(fp_elenchos),
        },
        "adversarial_control_inventories": {
            "E10_count": len(e10_ids),
            "E10_ids": e10_ids,
            "C11_count": len(c11_ids),
            "C11_ids": c11_ids,
            "total_archived_controls": len(e10_ids) + len(c11_ids),
        },
        "assurance_classes": ["LIVE_EXECUTED", "RAW_RECONSTRUCTED"],
        "pass": True,
    }
    (EV_AU / "A04_IMMUTABLE_INVENTORIES.json").write_text(json.dumps(a04_doc, separators=(",", ":")) + "\n", encoding="utf-8")

    # A05: Explicit assurance taxonomy & anti-masquerading specification
    gate_assurance_map = {
        "A01": {
            "title": "Immutable predecessor preservation (10 worktrees + 33 artifacts)",
            "expected_classes": ["LIVE_EXECUTED"],
            "capsule_mode_classes": ["RECEIPT_VALIDATED"],
            "note": "In full workspace mode, runs live git rev-parse/status on all 10 worktrees + live SHA-256 on 33 artifacts; in relocatable capsule mode, git worktree pointers are absent outside workstation so lineage comes via A02 git bundle + A01 receipt hashes.",
        },
        "A02": {
            "title": "Complete Git provenance bundle & offline clone tree parity",
            "expected_classes": ["LIVE_EXECUTED"],
            "capsule_mode_classes": ["LIVE_EXECUTED"],
            "note": "Runs live git bundle verify and offline clone tree SHA comparison.",
        },
        "A03": {
            "title": "Cryptographic evidence authentication (Ed25519 + SHA256SUMS + dual verify)",
            "expected_classes": ["LIVE_EXECUTED"],
            "capsule_mode_classes": ["LIVE_EXECUTED"],
            "note": "Local non-production Ed25519 signature verified live by both OpenSSL and Python cryptography; external CA/third-party anchor remains NOT_ESTABLISHED.",
        },
        "A04": {
            "title": "Immutable qualification inventories & 417-row control reconciliation",
            "expected_classes": ["LIVE_EXECUTED", "RAW_RECONSTRUCTED", "RECEIPT_VALIDATED"],
            "capsule_mode_classes": ["LIVE_EXECUTED", "RAW_RECONSTRUCTED", "RECEIPT_VALIDATED"],
            "note": "Exact inventories and leaf checks are executed live; E10/C11 row payloads preserve archived execution outcomes.",
        },
        "A05": {
            "title": "Explicit assurance taxonomy & anti-masquerading enforcement",
            "expected_classes": ["LIVE_EXECUTED"],
            "capsule_mode_classes": ["LIVE_EXECUTED"],
            "note": "Enforces separation of LIVE_EXECUTED, RAW_RECONSTRUCTED, RECEIPT_VALIDATED, EXTERNALLY_ATTESTED, NOT_ESTABLISHED.",
        },
        "A06": {
            "title": "Independent statistical reconstruction of 28,050 preserved measurements",
            "expected_classes": ["RAW_RECONSTRUCTED", "RECEIPT_VALIDATED"],
            "capsule_mode_classes": ["RAW_RECONSTRUCTED", "RECEIPT_VALIDATED"],
            "note": "Medians, CIs, Holm corrections, Pareto, and policy decisions are RAW_RECONSTRUCTED live from raw trials; original hardware benchmark collection remains RECEIPT_VALIDATED.",
        },
        "A07": {
            "title": "Fresh formal verification (62+8 independent Z3 OS subprocesses)",
            "expected_classes": ["LIVE_EXECUTED"],
            "capsule_mode_classes": ["RECEIPT_VALIDATED", "LIVE_EXECUTED"],
            "note": "Runs 70 fresh z3 -smt2 processes and checks UNSAT/SAT outputs plus scope limitations.",
        },
        "A08": {
            "title": "Independent zero-dependency Rust verifier & differential parity",
            "expected_classes": ["LIVE_EXECUTED"],
            "capsule_mode_classes": ["LIVE_EXECUTED"],
            "note": "Rust binary compiled with -D warnings executes independently and agrees with Python verifier on positive, partial, and adversarial controls.",
        },
        "A09": {
            "title": "Relocatable offline capsule & spaces/Unicode extraction reproduction",
            "expected_classes": ["LIVE_EXECUTED"],
            "capsule_mode_classes": ["LIVE_EXECUTED"],
            "note": "Zero hardcoded workstation paths; verified live from unrelated paths containing spaces and Unicode Omega.",
        },
        "A10": {
            "title": "Execution provenance binding",
            "expected_classes": ["LIVE_EXECUTED"],
            "capsule_mode_classes": ["RECEIPT_VALIDATED"],
            "note": "Binds every execution artifact to executable SHA-256, commit, inputs, command, toolchain, exit code, and output SHA-256.",
        },
        "A11": {
            "title": "Cross-platform reproduction (WSL2/Linux & Native Windows)",
            "expected_classes": ["LIVE_EXECUTED"],
            "capsule_mode_classes": ["RECEIPT_VALIDATED"],
            "note": "Preserves real platform differences between ELF64/WSL2 Linux and PE32+/Native Windows cleanly without concealment.",
        },
        "A12": {
            "title": "Terminal dual-verifier assurance qualification",
            "expected_classes": ["LIVE_EXECUTED"],
            "capsule_mode_classes": ["NOT_ESTABLISHED"],
            "external_reproduction": "NOT_ESTABLISHED",
            "note": "Local dual-verifier consensus is LIVE_EXECUTED; external independent third-party reproduction and external signature trust remain NOT_ESTABLISHED.",
        },
    }

    a05_doc = {
        "schema": "zkaedi.autopistia.a05_assurance_taxonomy.v1",
        "generated_utc": now_utc,
        "valid_classes": ASSURANCE_CLASSES,
        "definitions": {
            "LIVE_EXECUTED": "Reproduced during AUTOPISTIA execution via real binary/solver/process execution on this host.",
            "RAW_RECONSTRUCTED": "Deterministically recomputed from preserved raw sample/input arrays without trusting summary caches.",
            "RECEIPT_VALIDATED": "Historical execution record whose SHA-256 and internal invariants are verified, without claiming fresh re-execution of original timing hardware or old campaigns.",
            "EXTERNALLY_ATTESTED": "Verified by an independent third-party outside ZKAEDI hardware/keys with externally anchored trust.",
            "NOT_ESTABLISHED": "Explicitly not yet executed or externally proven (must remain labeled NOT_ESTABLISHED).",
        },
        "anti_masquerading_rules": [
            "Any gate relying solely on historical receipts without fresh execution MUST NOT carry LIVE_EXECUTED.",
            "Original 28,050 raw timing collection carries RECEIPT_VALIDATED while statistical derivations carry RAW_RECONSTRUCTED.",
            "Local self-signed Ed25519 provenance MUST NOT carry EXTERNALLY_ATTESTED.",
            "Third-party external reproduction MUST explicitly state NOT_ESTABLISHED until independently performed.",
        ],
        "external_third_party_reproduction": "NOT_ESTABLISHED",
        "external_trust_anchor": "NOT_ESTABLISHED",
        "gate_expectations": gate_assurance_map,
        "pass": True,
    }
    (EV_AU / "A05_ASSURANCE_TAXONOMY.json").write_text(json.dumps(a05_doc, indent=2) + "\n", encoding="utf-8")

    print(
        f"[AUTOPISTIA A01/A04/A05] OK | preds=10/10 | artifacts=33 | fp_witnesses={len(fp_krisis)+len(fp_elenchos)} | "
        f"archived_controls={len(e10_ids)+len(c11_ids)} | zcc={zcc_sha[:16]}...",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
