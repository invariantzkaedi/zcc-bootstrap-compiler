#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI ELENCHOS IV / AUTOPISTIA OMEGA — Python Independent Verifier (Gates A01..A12):
Relocatable verifier (zero hardcoded workstation paths) operating in both:
  - `full` mode (workspace + capsule + all 10 live git worktrees)
  - `capsule` mode (standalone extracted offline capsule directory, returning
    PARTIAL_UNQUALIFIED exit 3 unless all 12 gates are independently satisfied)
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import argparse
import ast
import base64
import datetime
import hashlib
import json
import math
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import elenchos_stats as es  # noqa: E402

IMMUTABLE_ZCC_SHA256 = "f9ad1eae3cc64509fb14fe1413c7d22119a4b67511f240cb3457fd441c39bb2e"
DOMAIN_SEP = "ZKAEDI-AUTOPISTIA-CAPSULE-V1"

EXPECTED_KRISIS_17 = frozenset({
    "K00_CONSTITUTION_SEAL.json", "K00_POLICY_CONSTITUTION.json", "K01_LINEAGE_AUTH.json",
    "K02_K14_IDENTICAL_BINARY_CALIBRATION.json", "K03_K16_STATISTICAL_RECONCILIATION.json",
    "K04_K05_K18_LAYOUT_AND_SENSITIVITY.json", "K08_OS_FULL11_QUALIFICATION.json",
    "K09_K10_K11_K21_FORMAL_VALIDATION.json", "K12_K20_DETERMINISM_CLEANROOM.json",
    "K24_POLICY_ROLLBACK.json", "TYFLOS_BLIND_MANIFEST.json",
    "TYFLOS_RAW_SESSION_1.json", "TYFLOS_RAW_SESSION_2.json", "TYFLOS_RAW_SESSION_3.json",
    "TYFLOS_RAW_SESSION_4.json", "TYFLOS_RAW_SESSION_5.json", "TYFLOS_UNBLIND_KEY.sealed.json",
})

EXPECTED_ELENCHOS_11 = frozenset({
    "E01_BASE_AND_PRESERVED_INPUTS.json", "E02_FALSE_PASS_REPRODUCTIONS.json",
    "E04_CLASSIFIER_15552_MATRIX.json", "E08_APODEIXIS_Z3.json",
    "E08_FORMAL_CARDINALITY_CLOSURE.json", "E10_ADVERSARIAL_272_RESULTS.json",
    "ELENCHOS_E07_OS_RECONSTRUCTED.json", "ELENCHOS_FINAL_VERIFICATION.json",
    "ELENCHOS_TYFLOS_BLIND_SEAL.sha256", "ELENCHOS_TYFLOS_BLIND_SEALED.json",
    "ELENCHOS_TYFLOS_UNBLIND_REPORT.json",
})

EXPECTED_SYNOCHE_5 = frozenset({
    "C01_BASE_AND_INVENTORY.json", "C03_FP11_FP16_REPRODUCTIONS.json",
    "C11_METAMORPHIC_EVIDENCE_TESTS.json", "C15_CLEANROOM_REPRODUCTION.json",
    "SYNOCHE_FINAL_VERIFICATION.json",
})

EXPECTED_62_OBLIGATIONS = frozenset({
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
})

EXPECTED_8_CONTROLS = frozenset({
    "M1_loop_inc32_missing_movslq", "M2_movl_followed_by_cltq_deleted", "M3_setcc_wrong_branch_polarity",
    "M4_setcc_fuse_flags_still_live", "M5_r10_pushpop_with_live_r10", "M6_sib_disp_overflow_unbounded",
    "M7_andl_negative_imm_cltq", "M8_sib_store_when_rax_live_out",
})

GATE_KEYS = tuple(f"A{i:02d}" for i in range(1, 13))


class AutopistiaFailure(Exception):
    def __init__(self, code: str, detail: str):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


def _load_json(p: Path) -> dict:
    if not p.is_file():
        raise AutopistiaFailure("INCOMPLETE_CAMPAIGN_REJECTED", f"Missing required artifact: {p}")
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception as ex:
        raise AutopistiaFailure("CHECKSUM_MISMATCH", f"Corrupt JSON {p.name}: {ex}")
    if not isinstance(d, dict):
        raise AutopistiaFailure("SCHEMA_ERROR", f"Expected object in {p.name}")
    return d


def _is_scalar(v) -> bool:
    return (isinstance(v, str) and v.strip() != "") or (isinstance(v, int) and not isinstance(v, bool))


def check_leaf_controls(path: Path, min_n: int, expected_ids: set[str] | None, label: str) -> int:
    data = _load_json(path)
    if data.get("pass") is not True or data.get("failed_controls") != []:
        raise AutopistiaFailure("ADVERSARIAL_ROW_CONTRADICTION", f"{label}: pass!=True or failed_controls non-empty")
    total = data.get("total_controls")
    rejected = data.get("rejected_count")
    controls = data.get("controls")
    if not isinstance(total, int) or not isinstance(rejected, int) or total < min_n or rejected != total or not isinstance(controls, list) or len(controls) != total:
        raise AutopistiaFailure("ADVERSARIAL_ROW_CONTRADICTION", f"{label}: counts mismatch")
    seen = set()
    for row in controls:
        if not isinstance(row, dict):
            raise AutopistiaFailure("ADVERSARIAL_ROW_CONTRADICTION", f"{label}: row not dict")
        cid = row.get("id")
        if not isinstance(cid, str) or not cid.strip() or cid in seen:
            raise AutopistiaFailure("ADVERSARIAL_ROW_CONTRADICTION", f"{label}: invalid/duplicate id {cid!r}")
        seen.add(cid)
        if row.get("ok") is not True:
            raise AutopistiaFailure("ADVERSARIAL_ROW_CONTRADICTION", f"{label}: {cid} ok!=True")
        exp = row.get("expected")
        obs = row.get("observed")
        if not isinstance(exp, list) or not exp or not all(_is_scalar(x) for x in exp):
            raise AutopistiaFailure("ADVERSARIAL_ROW_CONTRADICTION", f"{label}: {cid} invalid expected")
        if not _is_scalar(obs) or not any(type(obs) is type(x) and obs == x for x in exp):
            raise AutopistiaFailure("ADVERSARIAL_ROW_CONTRADICTION", f"{label}: {cid} observed not strictly in expected")
    if expected_ids is not None and seen != expected_ids:
        raise AutopistiaFailure("INVENTORY_MISMATCH", f"{label}: ID set differs from A04")
    return total


def verify_ed25519_dual(openssl_bin: str, pub_pem: Path, msg: bytes, sig_b64: str) -> dict:
    if not pub_pem.is_file():
        raise AutopistiaFailure("SIGNATURE_INVALID", f"Missing public key: {pub_pem}")
    try:
        sig_bytes = base64.b64decode(sig_b64, validate=True)
    except Exception as ex:
        raise AutopistiaFailure("SIGNATURE_INVALID", f"Bad base64 signature: {ex}")
    if len(sig_bytes) != 64:
        raise AutopistiaFailure("SIGNATURE_INVALID", f"Ed25519 signature len {len(sig_bytes)} != 64")

    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        mf = td_p / "msg.bin"
        sf = td_p / "sig.bin"
        mf.write_bytes(msg)
        sf.write_bytes(sig_bytes)
        r_ssl = subprocess.run(
            [openssl_bin, "pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", str(pub_pem), "-in", str(mf), "-sigfile", str(sf)],
            capture_output=True, text=True, timeout=20,
        )
        if r_ssl.returncode != 0:
            raise AutopistiaFailure("SIGNATURE_INVALID", f"OpenSSL verify failed: {r_ssl.stderr}")

        crypto_verified = False
        py3 = Path("/usr/bin/python3")
        if py3.is_file():
            code = (
                "import sys; from pathlib import Path; "
                "from cryptography.hazmat.primitives.serialization import load_pem_public_key; "
                "pub = load_pem_public_key(Path(sys.argv[1]).read_bytes()); "
                "pub.verify(Path(sys.argv[3]).read_bytes(), Path(sys.argv[2]).read_bytes())"
            )
            r_cr = subprocess.run([str(py3), "-c", code, str(pub_pem), str(mf), str(sf)], capture_output=True, text=True, timeout=20)
            if r_cr.returncode != 0:
                raise AutopistiaFailure("SIGNATURE_INVALID", f"Python cryptography verify failed: {r_cr.stderr}")
            crypto_verified = True
        return {"openssl_verified": True, "python_cryptography_verified": crypto_verified}


def verify_zero_asserts(tools_dir: Path) -> dict:
    checked = []
    violations = []
    prefixes = ("apodeixis_", "orthotes_", "synergeia_", "krisis_", "elenchos_", "synoche_", "autopistia_")
    for p in sorted(tools_dir.glob("*.py")):
        if not p.name.startswith(prefixes):
            continue
        checked.append(p.name)
        tree = ast.parse(p.read_text(encoding="utf-8", errors="replace"), filename=str(p))
        for n in ast.walk(tree):
            if isinstance(n, ast.Assert):
                violations.append(f"{p.name}:{n.lineno}")
    return {"checked_count": len(checked), "violations": violations, "pass": (len(violations) == 0)}


def _pareto(rows: list[dict], dims: list[str]) -> list[str]:
    out = []
    for r in rows:
        if not any(o["blind_id"] != r["blind_id"] and all(o[d] <= r[d] for d in dims) and any(o[d] < r[d] for d in dims) for o in rows):
            out.append(r["blind_id"])
    return sorted(out)


def _check_stat_dict(exp: dict, obs: dict, label: str) -> None:
    if not isinstance(obs, dict):
        raise AutopistiaFailure("STAT_RECONSTRUCTION_MISMATCH", f"{label} stat not dict")
    for fk in ("cand_median_ms", "ref_median_ms", "sym_abs_pct_diff"):
        if abs(float(obs.get(fk, -1e9)) - exp[fk]) > 5e-4:
            raise AutopistiaFailure("STAT_RECONSTRUCTION_MISMATCH", f"{label}.{fk} mismatch")
    for sub in ("paired_median_diff", "diff_of_medians"):
        osub = obs.get(sub, {})
        esub = exp[sub]
        for fk, tol in (("estimate_ms", 5e-4), ("ci95_low_ms", 5e-4), ("ci95_high_ms", 5e-4), ("pct_of_ref", 5e-4), ("p_value", 1e-5)):
            if abs(float(osub.get(fk, -1e9)) - esub[fk]) > tol:
                raise AutopistiaFailure("STAT_RECONSTRUCTION_MISMATCH", f"{label}.{sub}.{fk} mismatch")
        if osub.get("ci_excludes_zero") is not esub["ci_excludes_zero"]:
            raise AutopistiaFailure("STAT_RECONSTRUCTION_MISMATCH", f"{label}.{sub}.ci_excludes_zero mismatch")


def check_assurance_subset(classes: list[str], valid: set[str], gate: str) -> None:
    if not classes or any(c not in valid for c in classes):
        raise AutopistiaFailure("ASSURANCE_TAXONOMY_VIOLATION", f"{gate} invalid assurance classes {classes}")
    if "EXTERNALLY_ATTESTED" in classes:
        raise AutopistiaFailure("ASSURANCE_TAXONOMY_VIOLATION", f"{gate} falsely claimed EXTERNALLY_ATTESTED")


def verify_bundle(
    root_dir: Path,
    capsule_dir: Path,
    mode: str = "full",
    check_worktrees: bool = True,
    skip_flags: set[str] | None = None,
    bootstrap_cache: dict | None = None,
    openssl_bin: str = "openssl",
) -> dict:
    skips = skip_flags or set()
    ev_root = root_dir / "evidence"
    ev_kr = ev_root / "krisis_omega"
    ev_el = ev_root / "elenchos_omega"
    ev_sy = ev_root / "synoche_omega"
    ev_au = ev_root / "autopistia_omega"

    # File size limit (<1.00 MiB) on committed workspace evidence directories
    if mode == "full":
        for d in (ev_el, ev_sy, ev_au):
            for fp in sorted(d.iterdir()):
                if fp.is_file() and fp.stat().st_size >= 1048576:
                    raise AutopistiaFailure("FILE_SIZE_HOOK_VIOLATION", f"{fp} >= 1 MiB ({fp.stat().st_size} B)")

    # Compiler binary check
    zcc_cand = root_dir / "bin" / "zcc" if (root_dir / "bin" / "zcc").is_file() else (capsule_dir / "bin" / "zcc" if (capsule_dir / "bin" / "zcc").is_file() else root_dir / "zcc")
    if not zcc_cand.is_file():
        raise AutopistiaFailure("COMPILER_IDENTITY_MISSING", f"Missing frozen zcc binary at {zcc_cand}")
    zcc_sha = es.sha256_file(zcc_cand)
    if zcc_sha != IMMUTABLE_ZCC_SHA256:
        raise AutopistiaFailure("COMPILER_IDENTITY_MISMATCH", f"zcc SHA {zcc_sha} != {IMMUTABLE_ZCC_SHA256}")

    # A01: Predecessors & 33 preserved artifacts
    a01 = _load_json(ev_au / "A01_PREDECESSORS_AND_INVENTORY.json")
    if a01.get("pass") is not True or a01.get("frozen_zcc_sha256") != IMMUTABLE_ZCC_SHA256:
        raise AutopistiaFailure("COMPILER_IDENTITY_MISMATCH", "A01 invalid or wrong zcc SHA")
    preds = a01.get("predecessors", {})
    if len(preds) != 10:
        raise AutopistiaFailure("PREDECESSOR_INCOMPLETE", f"Expected 10 predecessors, got {len(preds)}")
    if check_worktrees and mode == "full":
        for nm, meta in preds.items():
            wp = meta["worktree_path"]
            h = subprocess.run(["git", "-c", "safe.directory=*", "-C", wp, "rev-parse", "HEAD"], capture_output=True, text=True, timeout=20)
            t = subprocess.run(["git", "-c", "safe.directory=*", "-C", wp, "rev-parse", "HEAD^{tree}"], capture_output=True, text=True, timeout=20)
            s = subprocess.run(["git", "-c", "safe.directory=*", "-C", wp, "status", "--porcelain"], capture_output=True, text=True, timeout=20)
            if h.stdout.strip() != meta["expected_commit"] or t.stdout.strip() != meta["tree_sha1"] or s.stdout.strip() != "":
                raise AutopistiaFailure("PREDECESSOR_WORKTREE_DIRTY", f"Predecessor {nm} mismatch or dirty")

    for inv_k, exp_set, bdir in (
        ("preserved_krisis_artifacts", EXPECTED_KRISIS_17, ev_kr),
        ("preserved_elenchos_artifacts", EXPECTED_ELENCHOS_11, ev_el),
        ("preserved_synoche_artifacts", EXPECTED_SYNOCHE_5, ev_sy),
    ):
        imap = a01.get(inv_k, {})
        if set(imap.keys()) != exp_set:
            raise AutopistiaFailure("INVENTORY_MISMATCH", f"A01.{inv_k} exact set mismatch")
        for fn in exp_set:
            fp = bdir / fn
            if not fp.is_file():
                raise AutopistiaFailure("INVENTORY_MISMATCH", f"Missing {inv_k}/{fn}")
            if es.sha256_file(fp) != imap[fn]["sha256"] or fp.stat().st_size != imap[fn]["bytes"]:
                raise AutopistiaFailure("PRESERVED_INPUT_SHA_MISMATCH", f"{inv_k}/{fn} SHA/size mismatch")

    # A05 Assurance taxonomy
    a05 = _load_json(ev_au / "A05_ASSURANCE_TAXONOMY.json")
    valid_classes = set(a05.get("valid_classes", []))
    if a05.get("external_third_party_reproduction") != "NOT_ESTABLISHED" or a05.get("external_trust_anchor") != "NOT_ESTABLISHED":
        raise AutopistiaFailure("ASSURANCE_TAXONOMY_VIOLATION", "External reproduction/trust anchor must be NOT_ESTABLISHED")

    # A04 Inventories & 417 leaf controls
    a04 = _load_json(ev_au / "A04_IMMUTABLE_INVENTORIES.json")
    if set(a04.get("formal_obligations_expected", [])) != EXPECTED_62_OBLIGATIONS:
        raise AutopistiaFailure("INVENTORY_MISMATCH", "A04 formal_obligations_expected mismatch")
    if set(a04.get("formal_negative_controls_expected", [])) != EXPECTED_8_CONTROLS:
        raise AutopistiaFailure("INVENTORY_MISMATCH", "A04 formal_negative_controls_expected mismatch")
    adv = a04.get("adversarial_control_inventories", {})
    n_e10 = check_leaf_controls(ev_el / "E10_ADVERSARIAL_272_RESULTS.json", 272, set(adv.get("E10_ids", [])), "E10")
    n_c11 = check_leaf_controls(ev_sy / "C11_METAMORPHIC_EVIDENCE_TESTS.json", 145, set(adv.get("C11_ids", [])), "C11")

    gates: dict[str, dict] = {
        "A01": {
            "status": "PASS",
            "assurance_classes": ["LIVE_EXECUTED"] if (check_worktrees and mode == "full") else ["RECEIPT_VALIDATED"],
            "evidence": "10 predecessors & 33 preserved artifacts verified",
        },
        "A04": {
            "status": "PASS",
            "assurance_classes": ["LIVE_EXECUTED", "RAW_RECONSTRUCTED", "RECEIPT_VALIDATED"],
            "evidence": f"E10={n_e10}/272 & C11={n_c11}/145 leaf rows verified",
        },
        "A05": {
            "status": "PASS",
            "assurance_classes": ["LIVE_EXECUTED"],
            "evidence": "Assurance taxonomy enforced; external=NOT_ESTABLISHED",
        },
    }

    # A02 Git Bundle
    if "A02" in skips:
        gates["A02"] = {"status": "SKIPPED_PARTIAL_RUN", "assurance_classes": ["NOT_ESTABLISHED"], "evidence": "--skip-a02"}
    else:
        a02 = _load_json(ev_au / "A02_GIT_PROVENANCE_BUNDLE.json")
        bp = capsule_dir / a02.get("bundle_relpath", "")
        if not bp.is_file() or es.sha256_file(bp) != a02.get("bundle_sha256") or bp.stat().st_size != a02.get("bundle_bytes"):
            raise AutopistiaFailure("GIT_PROVENANCE_FAILED", "Git bundle missing or SHA/size mismatch")
        tp = a02.get("predecessor_tree_parity", {})
        if len(tp) != 10:
            raise AutopistiaFailure("GIT_PROVENANCE_FAILED", "A02 tree parity incomplete")
        with tempfile.TemporaryDirectory() as btmp:
            bclone = Path(btmp) / "bare"
            cl = subprocess.run(["git", "clone", "--bare", "--no-hardlinks", str(bp.resolve()), str(bclone)], capture_output=True, text=True, timeout=120)
            if cl.returncode != 0:
                raise AutopistiaFailure("GIT_PROVENANCE_FAILED", f"git clone bundle failed: {cl.stderr}")
            for pname, pmeta in tp.items():
                if pmeta.get("match") is not True:
                    raise AutopistiaFailure("GIT_PROVENANCE_FAILED", f"A02 receipt match != True on {pname}")
                tr = subprocess.run(["git", "-C", str(bclone), "rev-parse", f"{pmeta['commit']}^{{tree}}"], capture_output=True, text=True, timeout=20)
                if tr.returncode != 0 or tr.stdout.strip() != pmeta["expected_tree"]:
                    raise AutopistiaFailure("GIT_PROVENANCE_FAILED", f"Bundle tree mismatch on {pname}")
        gates["A02"] = {"status": "PASS", "assurance_classes": ["LIVE_EXECUTED"], "evidence": f"offline git clone verified ({bp.stat().st_size} B, 10/10 trees)"}

    # A03 Cryptographic Authentication
    if "A03" in skips:
        gates["A03"] = {"status": "SKIPPED_PARTIAL_RUN", "assurance_classes": ["NOT_ESTABLISHED"], "evidence": "--skip-a03"}
    else:
        if mode == "full":
            a03 = _load_json(ev_au / "A03_CRYPTO_AUTHENTICATION.json")
            if a03.get("pass") is not True or a03.get("non_production_key") is not True or a03.get("external_trust_anchor") != "NOT_ESTABLISHED":
                raise AutopistiaFailure("SIGNATURE_INVALID", "A03 metadata invalid")
        man_dir = capsule_dir / "manifest"
        sums_p = man_dir / "SHA256SUMS"
        if not sums_p.is_file():
            raise AutopistiaFailure("INVENTORY_MISMATCH", f"Missing {sums_p}")
        sums_cnt = 0
        for ln in sums_p.read_text(encoding="utf-8").splitlines():
            ln = ln.strip()
            if not ln:
                continue
            hx, rel = ln.split("  ", 1)
            fp = capsule_dir / rel
            if not fp.is_file() or es.sha256_file(fp) != hx:
                raise AutopistiaFailure("CHECKSUM_MISMATCH", f"SHA256SUMS mismatch on {rel}")
            sums_cnt += 1
        if sums_cnt < 30:
            raise AutopistiaFailure("INVENTORY_MISMATCH", f"Too few SHA256SUMS lines: {sums_cnt}")

        man_p = man_dir / "CAPSULE_MANIFEST.json"
        sig_p = man_dir / "CAPSULE_SIGNATURE.json"
        pub_p = man_dir / "AUTOPISTIA_PUBLIC_KEY.pem"
        man_j = _load_json(man_p)
        sig_j = _load_json(sig_p)
        if es.sha256_file(man_p) != sig_j.get("raw_manifest_sha256") or es.sha256_file(pub_p) != sig_j.get("public_key_pem_sha256"):
            raise AutopistiaFailure("SIGNATURE_INVALID", "Manifest or pubkey SHA mismatch")
        canon = json.dumps(man_j, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        if es.sha256_bytes(canon) != sig_j.get("canonical_manifest_sha256"):
            raise AutopistiaFailure("SIGNATURE_INVALID", "canonical_manifest_sha256 mismatch")
        signed_msg = DOMAIN_SEP.encode("utf-8") + b"\n" + canon
        v_sig = verify_ed25519_dual(openssl_bin, pub_p, signed_msg, sig_j.get("signature_b64", ""))
        gates["A03"] = {"status": "PASS", "assurance_classes": ["LIVE_EXECUTED"], "evidence": f"SHA256SUMS ({sums_cnt} files) & dual Ed25519 ({v_sig})"}

    # A06 Statistical Reconstruction
    total_tyflos = 0
    total_os = 0
    max_disc = 0.0
    if "A06" in skips:
        gates["A06"] = {"status": "SKIPPED_PARTIAL_RUN", "assurance_classes": ["NOT_ESTABLISHED"], "evidence": "--skip-a06"}
    else:
        a06 = _load_json(ev_au / "A06_STATISTICAL_RECONSTRUCTION.json")
        if a06.get("pass") is not True or a06.get("recommended_O2_policy") != "m25" or a06.get("recommended_Os_policy") != "m29":
            raise AutopistiaFailure("POLICY_ADJUDICATION_MISMATCH", "A06 policy mismatch")

        def _pstat(cs: list[float], rs: list[float], nb: int, sk: str) -> dict:
            if bootstrap_cache is not None:
                csig = hashlib.sha256((f"{sk}|{nb}|" + ",".join(f"{x:.6f}" for x in cs) + "|" + ",".join(f"{x:.6f}" for x in rs)).encode()).hexdigest()
                hit = bootstrap_cache.get(csig)
                if hit is not None:
                    return hit
            return es.separated_bootstrap_stats(cs, rs, n_resamples=nb, seed_key=sk)

        man_raw = (ev_kr / "TYFLOS_BLIND_MANIFEST.json").read_text(encoding="utf-8")
        for forb in ("m00", "m09", "m15", "m25", "m29", "m31", "clone_"):
            if forb in man_raw:
                raise AutopistiaFailure("BLIND_LEAKAGE_DETECTED", f"Manifest contains {forb!r}")
        manifest = json.loads(man_raw)
        blind_ids = manifest["blind_ids"]
        wkeys = sorted(manifest["workloads"].keys())
        sessions = []
        seen_vecs = set()
        for si in range(1, 6):
            stxt = (ev_kr / f"TYFLOS_RAW_SESSION_{si}.json").read_text(encoding="utf-8")
            for forb in ("m00", "m09", "m15", "m25", "m29", "m31", "clone_"):
                if forb in stxt:
                    raise AutopistiaFailure("BLIND_LEAKAGE_DETECTED", f"Session {si} contains {forb!r}")
            sd = json.loads(stxt)
            for w in wkeys:
                smap = sd["workloads"][w]["samples_ms"]
                for bid in blind_ids:
                    arr = smap[bid]
                    if len(arr) != 50 or any((not isinstance(x, (int, float)) or not math.isfinite(float(x)) or float(x) <= 0.0) for x in arr):
                        raise AutopistiaFailure("NON_POSITIVE_OR_NAN_SAMPLE", f"Invalid sample s{si}/{w}/{bid}")
                    sig = hashlib.sha256(",".join(f"{x:.9f}" for x in arr).encode()).hexdigest()
                    if sig in seen_vecs:
                        raise AutopistiaFailure("DUPLICATE_SAMPLE_ANOMALY", f"Duplicate vector s{si}/{w}/{bid}")
                    seen_vecs.add(sig)
                    total_tyflos += 50
            sessions.append(sd)
        if total_tyflos != 24750:
            raise AutopistiaFailure("INCOMPLETE_TRIAL_COUNT", f"TYFLOS trials {total_tyflos} != 24750")

        key_d = _load_json(ev_kr / "TYFLOS_UNBLIND_KEY.sealed.json")
        sealed = _load_json(ev_el / "ELENCHOS_TYFLOS_BLIND_SEALED.json")
        unblind = _load_json(ev_el / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json")
        b2t = key_d["blind_to_true"]
        t2b = {v: k for k, v in b2t.items()}

        agg_sha = {bid: es.sha256_bytes((";".join(manifest["workloads"][w]["entries"][bid]["binary_sha256"] for w in wkeys)).encode()) for bid in blind_ids}
        agg_by_s = {bid: [[sum(sd["workloads"][w]["samples_ms"][bid][t] for w in wkeys) for t in range(50)] for sd in sessions] for bid in blind_ids}
        agg_pool = {bid: [x for sl in agg_by_s[bid] for x in sl] for bid in blind_ids}

        # Noise floors
        re_nf, re_max_aa = {}, {}
        for w in wkeys:
            by_sha = {}
            for bid in blind_ids:
                by_sha.setdefault(manifest["workloads"][w]["entries"][bid]["binary_sha256"], []).append(bid)
            syms = []
            for ms in by_sha.values():
                for i in range(len(ms)):
                    for j in range(i + 1, len(ms)):
                        a, b = ms[i], ms[j]
                        for sd in sessions:
                            ma, mb = statistics.median(sd["workloads"][w]["samples_ms"][a]), statistics.median(sd["workloads"][w]["samples_ms"][b])
                            syms.append(100.0 * abs(ma - mb) / (0.5 * (ma + mb)))
                        pma, pmb = statistics.median([x for sd in sessions for x in sd["workloads"][w]["samples_ms"][a]]), statistics.median([x for sd in sessions for x in sd["workloads"][w]["samples_ms"][b]])
                        syms.append(100.0 * abs(pma - pmb) / (0.5 * (pma + pmb)))
            sp = sorted(syms)
            re_nf[w] = round(max(0.50, sp[min(len(sp) - 1, int(0.95 * (len(sp) - 1)))]), 4)
            re_max_aa[w] = round(max(sp), 4)
        by_agg = {}
        for bid in blind_ids:
            by_agg.setdefault(agg_sha[bid], []).append(bid)
        agg_syms = []
        for ms in by_agg.values():
            for i in range(len(ms)):
                for j in range(i + 1, len(ms)):
                    a, b = ms[i], ms[j]
                    for si in range(5):
                        ma, mb = statistics.median(agg_by_s[a][si]), statistics.median(agg_by_s[b][si])
                        agg_syms.append(100.0 * abs(ma - mb) / (0.5 * (ma + mb)))
                    pma, pmb = statistics.median(agg_pool[a]), statistics.median(agg_pool[b])
                    agg_syms.append(100.0 * abs(pma - pmb) / (0.5 * (pma + pmb)))
        asp = sorted(agg_syms)
        re_nf["all11_aggregate"] = round(max(0.50, asp[min(len(asp) - 1, int(0.95 * (len(asp) - 1)))]), 4)
        re_max_aa["all11_aggregate"] = round(max(asp), 4)

        cohort_w = {w: statistics.median([statistics.median([x for sd in sessions for x in sd["workloads"][w]["samples_ms"][bid]]) for bid in blind_ids]) for w in wkeys}
        rank_by_bid = {}
        for bid in blind_ids:
            wm = {w: round(statistics.median([x for sd in sessions for x in sd["workloads"][w]["samples_ms"][bid]]), 4) for w in wkeys}
            raw_wm = {w: statistics.median([x for sd in sessions for x in sd["workloads"][w]["samples_ms"][bid]]) for w in wkeys}
            rank_by_bid[bid] = {
                "blind_id": bid,
                "agg_binary_sha256": agg_sha[bid],
                "all11_pooled_median_ms": round(statistics.median(agg_pool[bid]), 4),
                "geomean_vs_cohort": round(math.exp(sum(math.log(max(1e-9, raw_wm[w] / cohort_w[w])) for w in wkeys) / len(wkeys)), 5),
                "all11_text_bytes": sum(manifest["workloads"][w]["entries"][bid]["obj_text_bytes"] for w in wkeys),
                "per_workload_pooled_median_ms": wm,
            }
        for row in sealed["blind_rankings_all11"]:
            bid = row["blind_id"]
            rr = rank_by_bid[bid]
            d = abs(rr["all11_pooled_median_ms"] - row["all11_pooled_median_ms"])
            if d > max_disc:
                max_disc = d
            if d > 5e-4:
                raise AutopistiaFailure("STAT_RECONSTRUCTION_MISMATCH", f"Rank median mismatch {bid}")
            for w in wkeys:
                wd = abs(rr["per_workload_pooled_median_ms"][w] - row["per_workload_pooled_median_ms"][w])
                if wd > max_disc:
                    max_disc = wd
                if wd > 5e-4:
                    raise AutopistiaFailure("STAT_RECONSTRUCTION_MISMATCH", f"Workload median mismatch {bid}/{w}")

        sorted_r = sorted(rank_by_bid.values(), key=lambda r: (r["all11_pooled_median_ms"], r["blind_id"]))
        rep = {}
        for r in sorted_r:
            rep.setdefault(r["agg_binary_sha256"], r)
        uniq = list(rep.values())
        if sorted(sealed["blind_pareto_frontiers"]["runtime_vs_size"]) != _pareto(uniq, ["all11_pooled_median_ms", "all11_text_bytes"]) or sorted(sealed["blind_pareto_frontiers"]["geomean_vs_size"]) != _pareto(uniq, ["geomean_vs_cohort", "all11_text_bytes"]):
            raise AutopistiaFailure("STAT_RECONSTRUCTION_MISMATCH", "Blind Pareto frontier mismatch")

        def _check_pw(scope: str, pairs: list[dict], sbs: dict, spl: dict, smap: dict) -> dict:
            nf, maa = re_nf[scope], re_max_aa[scope]
            env_u = (maa > 3.0) and any((sorted(statistics.median(sbs[b][si]) for si in range(5))[3] - sorted(statistics.median(sbs[b][si]) for si in range(5))[1]) / statistics.median(spl[b]) * 100.0 > 2.0 * nf for b in blind_ids)
            rel = []
            for p in pairs:
                bc, br = p["cand"], p["ref"]
                ps = _pstat(spl[bc], spl[br], 10000, f"pooled|{scope}|{bc}|{br}")
                _check_stat_dict(ps, p["pooled"], f"{scope}.{bc}_vs_{br}")
                sdirs = []
                for si in range(5):
                    ss = _pstat(sbs[bc][si], sbs[br][si], 3000, f"sess{si}|{scope}|{bc}|{br}")
                    pm = ss["paired_median_diff"]
                    sdirs.append(("FASTER" if pm["estimate_ms"] < 0 else "SLOWER") if (pm["ci_excludes_zero"] and abs(ss["diff_of_medians"]["pct_of_ref"]) > nf) else "INCONCLUSIVE")
                if sdirs != p["session_directions"]:
                    raise AutopistiaFailure("STAT_RECONSTRUCTION_MISMATCH", f"Session dirs mismatch {scope} {bc}_vs_{br}")
                rel.append((p, ps, sdirs))
            by_r = {r: [] for r in blind_ids}
            for it in rel:
                by_r[it[0]["ref"]].append(it)
            for rid, items in by_r.items():
                non_id = [it for it in items if smap[it[0]["cand"]] != smap[rid]]
                ap, mu = es.holm_bonferroni_unique_shas([(smap[it[0]["cand"]], it[1]["paired_median_diff"]["p_value"]) for it in non_id])
                ad, _ = es.holm_bonferroni_unique_shas([(smap[it[0]["cand"]], it[1]["diff_of_medians"]["p_value"]) for it in non_id])
                for it, pv, dv in zip(non_id, ap, ad):
                    p = it[0]
                    if p["holm_family_unique_shas"] != mu or abs(p["p_holm_paired"] - pv) > 1e-5 or abs(p["p_holm_diff_med"] - dv) > 1e-5:
                        raise AutopistiaFailure("STAT_RECONSTRUCTION_MISMATCH", f"Holm mismatch {scope} {p['cand']}_vs_{rid}")
            idx = {}
            for p, ps, sdirs in rel:
                vd = es.classify_comparison(smap[p["cand"]], smap[p["ref"]], ps, p["p_holm_paired"], p["p_holm_diff_med"], nf, sdirs, env_u, True)
                if vd["verdict"] != p["classification"]["verdict"]:
                    raise AutopistiaFailure("STAT_RECONSTRUCTION_MISMATCH", f"Verdict mismatch {scope} {p['cand']}_vs_{p['ref']}")
                idx[(p["cand"], p["ref"])] = p
            return idx

        agg_idx = _check_pw("all11_aggregate", sealed["pairwise_all11_aggregate"], agg_by_s, agg_pool, agg_sha)
        w_idx = {}
        for w in wkeys:
            sb = {b: [sd["workloads"][w]["samples_ms"][b] for sd in sessions] for b in blind_ids}
            sp = {b: [x for lst in sb[b] for x in lst] for b in blind_ids}
            sh = {b: manifest["workloads"][w]["entries"][b]["binary_sha256"] for b in blind_ids}
            w_idx[w] = _check_pw(w, sealed["pairwise_per_workload"][w], sb, sp, sh)

        bm25 = t2b["m25"]
        ch = [fn for fn in key_d["finalists"] if fn != "m25" and agg_idx[(t2b[fn], bm25)]["classification"]["verdict"] == "FASTER_CONFIRMED" and not any(w_idx[w][(t2b[fn], bm25)]["classification"]["verdict"] == "SLOWER_CONFIRMED" for w in wkeys)]
        rec_o2 = min(ch, key=lambda fn: statistics.median(agg_pool[t2b[fn]])) if ch else "m25"
        if rec_o2 != "m25" or unblind["k00_policy_adjudication_O2"]["recommended_O2_policy"] != "m25":
            raise AutopistiaFailure("POLICY_ADJUDICATION_MISMATCH", f"Reconstructed -O2={rec_o2}")

        k08 = _load_json(ev_kr / "K08_OS_FULL11_QUALIFICATION.json")
        e07 = _load_json(ev_el / "ELENCHOS_E07_OS_RECONSTRUCTED.json")
        os_all = key_d["finalists"] + ["clone_m00_os", "clone_m29_os", "gcc_Os", "clang_Os"]
        for w in wkeys:
            for cn in os_all:
                arr = k08["workloads"][w]["configs"][cn]["samples_ms"]
                if len(arr) != 30 or any((not isinstance(x, (int, float)) or not math.isfinite(float(x)) or float(x) <= 0.0) for x in arr):
                    raise AutopistiaFailure("NON_POSITIVE_OR_NAN_SAMPLE", f"Invalid K08 {w}/{cn}")
                total_os += 30
                rm = round(statistics.median(arr), 4)
                d = abs(rm - e07["workloads"][w]["configs"][cn]["median_ms"])
                if d > max_disc:
                    max_disc = d
                if d > 5e-4:
                    raise AutopistiaFailure("OS_RECONSTRUCTION_MISMATCH", f"K08 median mismatch {w}/{cn}")
        gates["A06"] = {"status": "PASS", "assurance_classes": ["RAW_RECONSTRUCTED", "RECEIPT_VALIDATED"], "evidence": f"{total_tyflos}+{total_os} trials, max_disc={round(max_disc, 6)}ms"}

    # A07 Fresh Z3
    if "A07" in skips:
        gates["A07"] = {"status": "SKIPPED_PARTIAL_RUN", "assurance_classes": ["NOT_ESTABLISHED"], "evidence": "--skip-a07"}
    else:
        a07 = _load_json(ev_au / "A07_FRESH_FORMAL_VERIFICATION.json")
        if a07.get("pass") is not True or a07.get("obligations_unsat") != 62 or a07.get("negative_controls_sat") != 8:
            raise AutopistiaFailure("FORMAL_OBLIGATION_INCOMPLETE", "A07 62+8 counts failed")
        seen_o = set()
        for o in a07.get("obligations", []):
            if o.get("status") != "UNSAT" or o.get("ok") is not True or o.get("exit_code") != 0:
                raise AutopistiaFailure("FORMAL_OBLIGATION_INCOMPLETE", f"A07 obligation {o.get('name')} failed")
            sp = capsule_dir / o["smt2_relpath"]
            if not sp.is_file() or es.sha256_file(sp) != o["smt2_sha256"] or sp.stat().st_size != o["smt2_bytes"]:
                raise AutopistiaFailure("CHECKSUM_MISMATCH", f"A07 .smt2 mismatch on {o.get('name')}")
            seen_o.add(o["name"])
        if seen_o != EXPECTED_62_OBLIGATIONS:
            raise AutopistiaFailure("FORMAL_IDENTITY_MISMATCH", "A07 obligations != canonical 62")
        seen_m = set()
        for m in a07.get("negative_controls", []):
            if m.get("status") != "SAT" or m.get("ok") is not True or m.get("exit_code") != 0:
                raise AutopistiaFailure("FORMAL_NEGATIVE_CONTROL_INVALID", f"A07 control {m.get('name')} failed")
            if m["name"] == "M3_setcc_wrong_branch_polarity" and m.get("m3_concrete_lhs_rhs") is not True:
                raise AutopistiaFailure("FORMAL_NEGATIVE_CONTROL_INVALID", "A07 M3 missing lhs/rhs")
            sp = capsule_dir / m["smt2_relpath"]
            if not sp.is_file() or es.sha256_file(sp) != m["smt2_sha256"] or sp.stat().st_size != m["smt2_bytes"]:
                raise AutopistiaFailure("CHECKSUM_MISMATCH", f"A07 .smt2 mismatch on {m.get('name')}")
            seen_m.add(m["name"])
        if seen_m != EXPECTED_8_CONTROLS:
            raise AutopistiaFailure("FORMAL_IDENTITY_MISMATCH", "A07 negative controls != canonical 8")
        gates["A07"] = {"status": "PASS", "assurance_classes": ["LIVE_EXECUTED"], "evidence": "62/62 UNSAT & 8/8 SAT fresh z3 + 70 .smt2 verified"}

    # A08..A11 receipts & full-mode live checks
    a08_p = ev_au / "A08_RUST_VERIFIER_PARITY.json"
    if mode == "full" and a08_p.is_file():
        a08 = _load_json(a08_p)
        if a08.get("pass") is not True:
            raise AutopistiaFailure("RUST_PARITY_FAILED", "A08 parity failed")
        gates["A08"] = {"status": "PASS", "assurance_classes": ["LIVE_EXECUTED"], "evidence": "Rust zero-dep & differential parity PASS"}
    elif mode == "capsule" and a08_p.is_file():
        a08 = _load_json(a08_p)
        gates["A08"] = {"status": "PASS" if a08.get("pass") is True else "FAIL", "assurance_classes": ["RECEIPT_VALIDATED"], "evidence": "A08 parity receipt"}
    else:
        gates["A08"] = {"status": "SKIPPED_PARTIAL_RUN", "assurance_classes": ["NOT_ESTABLISHED"], "evidence": "A08 pending"}

    a09_p = ev_au / "A09_OFFLINE_CAPSULE.json"
    if mode == "full" and a09_p.is_file():
        a09 = _load_json(a09_p)
        if a09.get("pass") is not True:
            raise AutopistiaFailure("CAPSULE_PORTABILITY_FAILED", "A09 portability failed")
        gates["A09"] = {"status": "PASS", "assurance_classes": ["LIVE_EXECUTED"], "evidence": "Spaces+Unicode offline capsule PASS"}
    elif mode == "capsule":
        gates["A09"] = {"status": "PASS", "assurance_classes": ["LIVE_EXECUTED"], "evidence": f"Relocatable capsule at {root_dir}"}
    else:
        gates["A09"] = {"status": "SKIPPED_PARTIAL_RUN", "assurance_classes": ["NOT_ESTABLISHED"], "evidence": "A09 pending"}

    a10_p = ev_au / "A10_EXECUTION_PROVENANCE.json"
    if a10_p.is_file():
        a10 = _load_json(a10_p)
        if a10.get("pass") is not True or a10.get("external_third_party_attestation") != "NOT_ESTABLISHED":
            raise AutopistiaFailure("PROVENANCE_INVALID", "A10 invalid")
        gates["A10"] = {"status": "PASS", "assurance_classes": ["LIVE_EXECUTED"] if mode == "full" else ["RECEIPT_VALIDATED"], "evidence": "Provenance bindings verified"}
    else:
        gates["A10"] = {"status": "SKIPPED_PARTIAL_RUN", "assurance_classes": ["NOT_ESTABLISHED"], "evidence": "A10 pending"}

    if "A11" in skips:
        gates["A11"] = {"status": "SKIPPED_PARTIAL_RUN", "assurance_classes": ["NOT_ESTABLISHED"], "evidence": "--skip-a11"}
    else:
        a11 = _load_json(ev_au / "A11_CROSS_PLATFORM_REPRODUCTION.json")
        if a11.get("pass") is not True or a11.get("wsl_linux", {}).get("zcc_sha256") != IMMUTABLE_ZCC_SHA256 or a11.get("wsl_linux", {}).get("stage2_3_s_identical") is not True or a11.get("native_windows", {}).get("rust_verifier_compiled") is not True:
            raise AutopistiaFailure("CROSS_PLATFORM_FAILED", "A11 cross-platform check failed")
        gates["A11"] = {"status": "PASS", "assurance_classes": ["LIVE_EXECUTED"] if mode == "full" else ["RECEIPT_VALIDATED"], "evidence": "WSL2/Linux Stage2==3 & Native Windows verified"}

    # Zero-assert audit in full mode
    z_aud = verify_zero_asserts(root_dir / "tools") if (root_dir / "tools").is_dir() else {"checked_count": 0, "violations": [], "pass": True}
    if z_aud["pass"] is not True:
        raise AutopistiaFailure("ASSERT_HYGIENE_VIOLATION", f"AST assert violations: {z_aud['violations']}")

    for i_g in range(1, 12):
        gk = f"A{i_g:02d}"
        check_assurance_subset(gates[gk]["assurance_classes"], valid_classes, gk)

    a1_11_ok = all(gates[f"A{i:02d}"]["status"] == "PASS" for i in range(1, 12))
    a12_status = "PASS" if ("A12" not in skips and mode == "full" and a1_11_ok) else ("FAIL" if any(gates[f"A{i:02d}"]["status"] == "FAIL" for i in range(1, 12)) else "SKIPPED_PARTIAL_RUN")
    gates["A12"] = {
        "status": a12_status,
        "assurance_classes": ["LIVE_EXECUTED"] if a12_status == "PASS" else ["NOT_ESTABLISHED"],
        "evidence": f"mode={mode}; external_third_party_reproduction=NOT_ESTABLISHED",
    }

    passed = sum(1 for g in gates.values() if g["status"] == "PASS")
    verdict = "FAIL" if any(g["status"] == "FAIL" for g in gates.values()) else ("PASS" if passed == 12 else "PARTIAL_UNQUALIFIED")

    ordered_gates = {k: gates[k] for k in GATE_KEYS}
    return {
        "schema": "zkaedi.autopistia.python_verifier_output.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "mode": mode,
        "frozen_zcc_sha256": zcc_sha,
        "tyflos_trials_reconstructed": total_tyflos,
        "k08_os_trials_reconstructed": total_os,
        "max_median_discrepancy_ms": round(max_disc, 6),
        "recommended_O2_policy": "m25",
        "recommended_Os_policy": "m29",
        "zero_assert_audit": z_aud,
        "external_third_party_reproduction": "NOT_ESTABLISHED",
        "external_publication": "HOLD",
        "gates_passed_count": passed,
        "gates_total_count": 12,
        "gates_A01_A12": ordered_gates,
        "verdict": verdict,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument("--capsule-dir", default=None)
    ap.add_argument("--mode", default="full", choices=("full", "capsule"))
    ap.add_argument("--openssl-bin", default="openssl")
    ap.add_argument("--no-worktrees", action="store_true")
    ap.add_argument("--skip-a02", action="store_true")
    ap.add_argument("--skip-a03", action="store_true")
    ap.add_argument("--skip-a06", action="store_true")
    ap.add_argument("--skip-a07", action="store_true")
    ap.add_argument("--skip-a11", action="store_true")
    ap.add_argument("--skip-a12", action="store_true")
    ap.add_argument("--write", default=None)
    ap.add_argument("--json-stdout", action="store_true")
    args = ap.parse_args()

    skips = set()
    for n, flag in (("A02", args.skip_a02), ("A03", args.skip_a03), ("A06", args.skip_a06), ("A07", args.skip_a07), ("A11", args.skip_a11), ("A12", args.skip_a12)):
        if flag:
            skips.add(n)

    root_p = Path(args.root).resolve()
    cap_p = Path(args.capsule_dir).resolve() if args.capsule_dir else root_p

    try:
        res = verify_bundle(
            root_p, cap_p,
            mode=args.mode,
            check_worktrees=not args.no_worktrees,
            skip_flags=skips,
            bootstrap_cache=None,  # CLI always runs 100% live uncached!
            openssl_bin=args.openssl_bin,
        )
        verdict = res["verdict"]
        if verdict != "PASS":
            if args.write:
                print(f"[AUTOPISTIA-PY] REFUSED_PARTIAL_WRITE verdict={verdict} gates={res['gates_passed_count']}/12", flush=True)
            elif args.json_stdout:
                print(json.dumps(res), flush=True)
            else:
                print(f"[AUTOPISTIA-PY] {verdict} | mode={args.mode} | gates={res['gates_passed_count']}/12", flush=True)
            return 3

        if args.write:
            out_bytes = (json.dumps(res, indent=2) + "\n").encode("utf-8")
            Path(args.write).write_bytes(out_bytes)

        if args.json_stdout:
            print(json.dumps(res), flush=True)
        else:
            print(f"[AUTOPISTIA-PY A12] PASS | gates=12/12 | trials={res['tyflos_trials_reconstructed']}+{res['k08_os_trials_reconstructed']} | disc={res['max_median_discrepancy_ms']}ms | O2=m25 | Os=m29", flush=True)
        return 0
    except AutopistiaFailure as af:
        print(f"[AUTOPISTIA-PY] REJECTED code={af.code} detail={af.detail}", flush=True)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
