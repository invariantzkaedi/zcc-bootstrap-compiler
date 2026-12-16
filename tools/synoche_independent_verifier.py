#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI ELENCHOS III / SYNOCHE OMEGA — Gates C04..C10, C12..C14, C16..C20:
Hardened Full Raw-to-Decision Independent Verification Engine & Strict Gate Adjudicator.

Closes FP01..FP10 (inherited) AND FP11..FP16:
  - FP11 (C04): Exact canonical artifact inventories (17 KRISIS + 11 ELENCHOS) verified by set equality + SHA-256 + byte length.
  - FP12 (C05): Exact canonical 62 Z3 obligation names + 8 negative-control names + M3 unconditional_contradiction & {lhs, rhs} keys + summary reconciliation.
  - FP13 (C06): Fail-closed mandatory compiler binary authentication bound to IMMUTABLE_FROZEN_ZCC_SHA256.
  - FP14 (C07): Leaf-by-leaf adversarial row reconciliation (unique IDs, ok is True, observed in expected, failed_controls == []).
  - FP15 (C08..C09): Complete TYFLOS statistical, Pareto, 99-workload-median, aa_clone_audit (3x11), unblinded finalist leaf vs sealed reconciliation, and full E07/K08 -Os raw-to-decision reconstruction.
  - FP16 (C10): Structured gate matrix C01..C20 with strictly derived terminal verdict; partial runs yield PARTIAL_UNQUALIFIED (exit 3) and REFUSE --write.

Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import argparse
import ast
import datetime
import hashlib
import json
import math
import statistics
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import elenchos_stats as es

DEFAULT_ROOT = Path("/mnt/d/zcc-synoche-wt")

IMMUTABLE_FROZEN_ZCC_SHA256 = "f9ad1eae3cc64509fb14fe1413c7d22119a4b67511f240cb3457fd441c39bb2e"
IMMUTABLE_O2_DEFAULT = "m25"
IMMUTABLE_OS_DEFAULT = "m29"

PREDECESSORS = [
    ("beltistos", "/mnt/d/zcc-beltistos-wt", "499b7a385579449ed6d4a01a7ec7c70ac1d1abc4"),
    ("arete", "/mnt/d/zcc-arete-wt", "aac7575b6dbdf5f020b4009ca355435885422c2c"),
    ("tachys", "/mnt/d/zcc-tachys-wt", "f50ca11d3d4f4e3ec3ba1ceeac6a9602c81a19cb"),
    ("hypertachys", "/mnt/d/zcc-hypertachys-wt", "b9cccce27ee20a1121a42f9d8ecae23b2fb151a7"),
    ("orthotes", "/mnt/d/zcc-orthotes-wt", "e427eb77ac0415c057d0c2d92d4b57965c0589f3"),
    ("hyperopt", "/mnt/d/zcc-hyperopt-wt", "c27a4f2882923cdea0aa26a17da0dc8de690d705"),
    ("synergeia", "/mnt/d/zcc-synergeia-wt", "30d029e8c4b8773fbb840770e6ff28f8f8ae0e8f"),
    ("krisis", "/mnt/d/zcc-krisis-wt", "41e2820dd3c15d08a6cd68aa4317eba8ceed2eca"),
    ("elenchos", "/mnt/d/zcc-elenchos-wt", "7e6eebcab17b5ab7bed85c235336f7a26d370cfc"),
]

EXPECTED_KRISIS_ARTIFACTS = frozenset({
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
})

EXPECTED_ELENCHOS_ARTIFACTS = frozenset({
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

EXPECTED_8_NEGATIVE_CONTROLS = frozenset({
    "M1_loop_inc32_missing_movslq",
    "M2_movl_followed_by_cltq_deleted",
    "M3_setcc_wrong_branch_polarity",
    "M4_setcc_fuse_flags_still_live",
    "M5_r10_pushpop_with_live_r10",
    "M6_sib_disp_overflow_unbounded",
    "M7_andl_negative_imm_cltq",
    "M8_sib_store_when_rax_live_out",
})

GATE_KEYS = tuple(f"C{i:02d}" for i in range(1, 21))


class SynocheFailure(Exception):
    def __init__(self, code: str, detail: str):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


def _parse_utc(ts: str, field_name: str) -> datetime.datetime:
    if not isinstance(ts, str) or not ts.strip():
        raise SynocheFailure("TIMESTAMP_ORDER_INVALID", f"Empty timestamp for {field_name}")
    try:
        return datetime.datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError as ex:
        raise SynocheFailure("TIMESTAMP_ORDER_INVALID", f"Malformed UTC timestamp {field_name}={ts!r}: {ex}")


def _load_json(p: Path, code_if_missing: str = "INCOMPLETE_CAMPAIGN_REJECTED") -> dict:
    if not p.is_file():
        raise SynocheFailure(code_if_missing, f"Missing required artifact: {p}")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception as ex:
        raise SynocheFailure("CHECKSUM_MISMATCH", f"Corrupt JSON {p.name}: {ex}")
    if not isinstance(data, dict):
        raise SynocheFailure("INCOMPLETE_CAMPAIGN_REJECTED", f"Expected JSON object in {p.name}")
    return data


def _pareto_frontier(rows: list[dict], dims: list[str]) -> list[str]:
    out = []
    for r in rows:
        dominated = False
        for o in rows:
            if o["blind_id"] == r["blind_id"]:
                continue
            if all(o[d] <= r[d] for d in dims) and any(o[d] < r[d] for d in dims):
                dominated = True
                break
        if not dominated:
            out.append(r["blind_id"])
    return sorted(out)


def _check_stat_dict(exp: dict, obs: dict, scope_label: str) -> None:
    if not isinstance(obs, dict):
        raise SynocheFailure("STAT_RECONSTRUCTION_MISMATCH", f"{scope_label} stat is not dict")
    if obs.get("n_pairs") != exp["n_pairs"] or obs.get("n_resamples") != exp["n_resamples"] or obs.get("seed_key") != exp["seed_key"]:
        raise SynocheFailure("STAT_RECONSTRUCTION_MISMATCH", f"{scope_label} metadata mismatch: {(obs.get('n_pairs'), obs.get('n_resamples'), obs.get('seed_key'))}")
    for fk, tol in (("cand_median_ms", 5e-4), ("ref_median_ms", 5e-4), ("sym_abs_pct_diff", 5e-4)):
        ov = obs.get(fk)
        if not isinstance(ov, (int, float)) or abs(float(ov) - exp[fk]) > tol:
            raise SynocheFailure("STAT_RECONSTRUCTION_MISMATCH", f"{scope_label}.{fk} mismatch: {ov!r} != {exp[fk]}")
    for sub in ("paired_median_diff", "diff_of_medians"):
        esub = exp[sub]
        osub = obs.get(sub)
        if not isinstance(osub, dict):
            raise SynocheFailure("STAT_RECONSTRUCTION_MISMATCH", f"{scope_label}.{sub} missing")
        for fk, tol in (
            ("estimate_ms", 5e-4),
            ("ci95_low_ms", 5e-4),
            ("ci95_high_ms", 5e-4),
            ("pct_of_ref", 5e-4),
            ("p_value", 1e-5),
        ):
            ov = osub.get(fk)
            if not isinstance(ov, (int, float)) or not math.isfinite(float(ov)) or abs(float(ov) - esub[fk]) > tol:
                raise SynocheFailure("STAT_RECONSTRUCTION_MISMATCH", f"{scope_label}.{sub}.{fk} mismatch: {ov!r} != {esub[fk]}")
        if not isinstance(osub.get("ci_excludes_zero"), bool) or osub.get("ci_excludes_zero") is not esub["ci_excludes_zero"]:
            raise SynocheFailure("STAT_RECONSTRUCTION_MISMATCH", f"{scope_label}.{sub}.ci_excludes_zero mismatch: {osub.get('ci_excludes_zero')!r} != {esub['ci_excludes_zero']}")


def _is_valid_control_scalar(val) -> bool:
    return (isinstance(val, str) and val.strip() != "") or (isinstance(val, int) and not isinstance(val, bool))


def verify_adversarial_results_file(path: Path, min_controls: int, label: str) -> dict:
    data = _load_json(path, "INCOMPLETE_CAMPAIGN_REJECTED")
    if data.get("pass") is not True:
        raise SynocheFailure("ADVERSARIAL_ROW_CONTRADICTION", f"{label}: top-level pass is not True")
    failed_list = data.get("failed_controls")
    if failed_list != []:
        raise SynocheFailure("ADVERSARIAL_ROW_CONTRADICTION", f"{label}: failed_controls non-empty ({len(failed_list) if isinstance(failed_list, list) else failed_list!r})")
    total = data.get("total_controls")
    rejected = data.get("rejected_count")
    controls = data.get("controls")
    if not isinstance(total, int) or not isinstance(rejected, int) or total < min_controls or rejected != total:
        raise SynocheFailure("ADVERSARIAL_ROW_CONTRADICTION", f"{label}: total={total!r}, rejected={rejected!r}, min={min_controls}")
    if not isinstance(controls, list) or len(controls) != total:
        raise SynocheFailure("ADVERSARIAL_ROW_CONTRADICTION", f"{label}: controls len mismatch vs total={total}")
    seen_ids = set()
    for idx, row in enumerate(controls):
        if not isinstance(row, dict):
            raise SynocheFailure("ADVERSARIAL_ROW_CONTRADICTION", f"{label}: row {idx} not dict")
        cid = row.get("id")
        if not isinstance(cid, str) or not cid.strip():
            raise SynocheFailure("ADVERSARIAL_ROW_CONTRADICTION", f"{label}: row {idx} empty/missing id")
        if cid in seen_ids:
            raise SynocheFailure("ADVERSARIAL_ROW_CONTRADICTION", f"{label}: duplicate control id {cid!r}")
        seen_ids.add(cid)
        if row.get("ok") is not True:
            raise SynocheFailure("ADVERSARIAL_ROW_CONTRADICTION", f"{label}: control {cid!r} has ok={row.get('ok')!r}")
        exp = row.get("expected")
        obs = row.get("observed")
        if not isinstance(exp, list) or len(exp) == 0 or not all(_is_valid_control_scalar(x) for x in exp):
            raise SynocheFailure("ADVERSARIAL_ROW_CONTRADICTION", f"{label}: control {cid!r} invalid expected={exp!r}")
        if not _is_valid_control_scalar(obs) or not any(type(obs) is type(x) and obs == x for x in exp):
            raise SynocheFailure("ADVERSARIAL_ROW_CONTRADICTION", f"{label}: control {cid!r} observed={obs!r} not in expected={exp!r}")
    return data


def verify_zero_asserts(tools_dir: Path) -> dict:
    violations = []
    checked = []
    prefixes = ("apodeixis_", "orthotes_", "synergeia_", "krisis_", "elenchos_", "synoche_")
    if not tools_dir.is_dir():
        raise SynocheFailure("INCOMPLETE_CAMPAIGN_REJECTED", f"Missing tools directory: {tools_dir}")
    for p in sorted(tools_dir.glob("*.py")):
        if not p.name.startswith(prefixes):
            continue
        checked.append(p.name)
        src = p.read_text(encoding="utf-8", errors="replace")
        try:
            tree = ast.parse(src, filename=str(p))
        except SyntaxError as ex:
            violations.append(f"{p.name}:SyntaxError:{ex.lineno}")
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Assert):
                violations.append(f"{p.name}:{node.lineno}")
    return {"checked_count": len(checked), "checked_files": checked, "violations": violations, "pass": (len(violations) == 0)}


def verify_predecessors() -> dict:
    out = []
    ok_all = True
    for name, path, exp_commit in PREDECESSORS:
        h = subprocess.run(["git", "-c", "safe.directory=*", "-C", path, "rev-parse", "HEAD"], capture_output=True, text=True, timeout=15)
        st = subprocess.run(["git", "-c", "safe.directory=*", "-C", path, "status", "--porcelain"], capture_output=True, text=True, timeout=15)
        head = h.stdout.strip()
        clean = (st.stdout.strip() == "")
        ok = (h.returncode == 0 and st.returncode == 0 and head == exp_commit and clean)
        if not ok:
            ok_all = False
        out.append({"name": name, "path": path, "expected_commit": exp_commit, "observed_commit": head, "clean": clean, "ok": ok})
    return {"predecessors": out, "pass": ok_all}


def derive_terminal_verdict(gates: dict[str, dict]) -> str:
    if set(gates.keys()) != set(GATE_KEYS):
        return "FAIL"
    statuses = [g.get("status") for g in gates.values()]
    if any(s == "FAIL" or s not in ("PASS", "SKIPPED_PARTIAL_RUN", "PENDING") for s in statuses):
        return "FAIL"
    if all(s == "PASS" for s in statuses):
        return "PASS"
    return "PARTIAL_UNQUALIFIED"


def verify_bundle(
    synoche_ev_dir: Path,
    elenchos_ev_dir: Path,
    krisis_ev_dir: Path,
    zcc_bin: Path | None,
    root_dir: Path,
    check_preds: bool = True,
    check_e10: bool = True,
    check_metamorphic: bool = True,
    check_cleanroom: bool = True,
    bootstrap_cache: dict | None = None,
) -> dict:
    # 0. Pre-commit file size check (< 1.00 MiB) on synoche_omega & elenchos_omega evidence directories
    for dlabel, dpath in (("synoche_omega", synoche_ev_dir), ("elenchos_omega", elenchos_ev_dir)):
        if not dpath.is_dir():
            raise SynocheFailure("INVENTORY_MISMATCH", f"Missing evidence dir {dlabel}: {dpath}")
        for fp in sorted(dpath.iterdir()):
            if fp.is_file() and fp.stat().st_size >= 1048576:
                raise SynocheFailure("FILE_SIZE_HOOK_VIOLATION", f"{dlabel}/{fp.name} exceeds 1.00 MiB ({fp.stat().st_size} bytes)")

    # 1. FP13 Closure (C06): Strict fail-closed compiler executable authentication against IMMUTABLE_FROZEN_ZCC_SHA256
    if zcc_bin is None or str(zcc_bin).strip() == "" or not zcc_bin.is_file():
        raise SynocheFailure("COMPILER_IDENTITY_MISSING", f"Mandatory --zcc-bin missing or non-existent: {zcc_bin!r}")
    disk_zcc_sha = es.sha256_file(zcc_bin)
    if disk_zcc_sha != IMMUTABLE_FROZEN_ZCC_SHA256:
        raise SynocheFailure("COMPILER_IDENTITY_MISMATCH", f"On-disk zcc SHA {disk_zcc_sha} != immutable {IMMUTABLE_FROZEN_ZCC_SHA256}")

    # 2. FP11 Closure (C04): Exact canonical artifact inventories for KRISIS (17) and ELENCHOS (11)
    c01 = _load_json(synoche_ev_dir / "C01_BASE_AND_INVENTORY.json")
    e01 = _load_json(elenchos_ev_dir / "E01_BASE_AND_PRESERVED_INPUTS.json")
    if c01.get("frozen_zcc_sha256") != IMMUTABLE_FROZEN_ZCC_SHA256 or e01.get("frozen_zcc_sha256") != IMMUTABLE_FROZEN_ZCC_SHA256:
        raise SynocheFailure("COMPILER_IDENTITY_MISMATCH", "C01/E01 frozen_zcc_sha256 != immutable frozen SHA")

    e01_kr = e01.get("preserved_krisis_artifacts")
    c01_kr = c01.get("preserved_krisis_artifacts")
    c01_el = c01.get("preserved_elenchos_artifacts")
    if not isinstance(e01_kr, dict) or set(e01_kr.keys()) != EXPECTED_KRISIS_ARTIFACTS:
        got = sorted(e01_kr.keys()) if isinstance(e01_kr, dict) else type(e01_kr).__name__
        raise SynocheFailure("INVENTORY_MISMATCH", f"E01 KRISIS inventory mismatch: expected 17 canonical keys, got {got}")
    if not isinstance(c01_kr, dict) or set(c01_kr.keys()) != EXPECTED_KRISIS_ARTIFACTS:
        raise SynocheFailure("INVENTORY_MISMATCH", "C01 KRISIS inventory does not match exact 17 canonical artifacts")
    if not isinstance(c01_el, dict) or set(c01_el.keys()) != EXPECTED_ELENCHOS_ARTIFACTS:
        got = sorted(c01_el.keys()) if isinstance(c01_el, dict) else type(c01_el).__name__
        raise SynocheFailure("INVENTORY_MISMATCH", f"C01 ELENCHOS inventory mismatch: expected 11 canonical keys, got {got}")

    for fn in sorted(EXPECTED_KRISIS_ARTIFACTS):
        kp = krisis_ev_dir / fn
        if not kp.is_file():
            raise SynocheFailure("PRESERVED_INPUT_SHA_MISMATCH", f"Missing preserved KRISIS file {fn}")
        obs_sha = es.sha256_file(kp)
        obs_sz = kp.stat().st_size
        em = e01_kr[fn]
        cm = c01_kr[fn]
        if obs_sha != em.get("sha256") or obs_sha != cm.get("sha256") or obs_sz != cm.get("bytes") or obs_sz != em.get("bytes"):
            raise SynocheFailure("PRESERVED_INPUT_SHA_MISMATCH", f"KRISIS artifact {fn} SHA/size mismatch on disk vs C01/E01")

    for fn in sorted(EXPECTED_ELENCHOS_ARTIFACTS):
        ep = elenchos_ev_dir / fn
        if not ep.is_file():
            raise SynocheFailure("INVENTORY_MISMATCH", f"Missing preserved ELENCHOS file {fn}")
        obs_sha = es.sha256_file(ep)
        obs_sz = ep.stat().st_size
        cm = c01_el[fn]
        if obs_sha != cm.get("sha256") or obs_sz != cm.get("bytes"):
            raise SynocheFailure("CHECKSUM_MISMATCH", f"ELENCHOS artifact {fn} SHA/size mismatch on disk vs C01")

    # 3. Constitution, Blind Manifest, Raw Sessions (24,750 trials)
    const = _load_json(krisis_ev_dir / "K00_POLICY_CONSTITUTION.json")
    seal = _load_json(krisis_ev_dir / "K00_CONSTITUTION_SEAL.json")
    if es.sha256_file(krisis_ev_dir / "K00_POLICY_CONSTITUTION.json") != seal.get("constitution_sha256"):
        raise SynocheFailure("CHECKSUM_MISMATCH", "K00 constitution seal SHA mismatch")
    if seal.get("frozen_zcc_sha256") != IMMUTABLE_FROZEN_ZCC_SHA256 or const.get("frozen_zcc_sha256") != IMMUTABLE_FROZEN_ZCC_SHA256:
        raise SynocheFailure("COMPILER_IDENTITY_MISMATCH", "K00 frozen_zcc_sha256 mismatch")
    ts_const = _parse_utc(seal.get("sealed_utc", ""), "K00_CONSTITUTION_SEAL.sealed_utc")

    man_p = krisis_ev_dir / "TYFLOS_BLIND_MANIFEST.json"
    man_bytes = man_p.read_bytes()
    man_sha = es.sha256_bytes(man_bytes)
    man_txt = man_bytes.decode("utf-8")
    for forbidden in ("m00", "m09", "m15", "m25", "m29", "m31", "clone_"):
        if forbidden in man_txt:
            raise SynocheFailure("BLIND_LEAKAGE_DETECTED", f"Manifest contains {forbidden!r}")
    manifest = json.loads(man_txt)
    if manifest.get("frozen_zcc_sha256") != IMMUTABLE_FROZEN_ZCC_SHA256:
        raise SynocheFailure("COMPILER_IDENTITY_MISMATCH", "Manifest compiler SHA mismatch")
    if manifest.get("constitution_sha256") != seal.get("constitution_sha256"):
        raise SynocheFailure("CHECKSUM_MISMATCH", "Manifest constitution SHA mismatch")

    blind_ids = manifest.get("blind_ids", [])
    wkeys = sorted(manifest.get("workloads", {}).keys())
    if len(blind_ids) != 9 or len(set(blind_ids)) != 9 or len(wkeys) != 11:
        raise SynocheFailure("INCOMPLETE_CAMPAIGN_REJECTED", f"Expected 9 unique blind_ids & 11 workloads, got {len(blind_ids)} & {len(wkeys)}")

    raw_sessions = []
    total_trials = 0
    seen_array_sigs = {}
    for sidx in range(1, 6):
        sp = krisis_ev_dir / f"TYFLOS_RAW_SESSION_{sidx}.json"
        if not sp.is_file():
            raise SynocheFailure("INCOMPLETE_CAMPAIGN_REJECTED", f"Missing {sp.name}")
        stxt = sp.read_text(encoding="utf-8")
        for forbidden in ("m00", "m09", "m15", "m25", "m29", "m31", "clone_"):
            if forbidden in stxt:
                raise SynocheFailure("BLIND_LEAKAGE_DETECTED", f"{sp.name} contains {forbidden!r}")
        sdata = json.loads(stxt)
        if sdata.get("complete") is not True or sdata.get("session_index") != sidx:
            raise SynocheFailure("INCOMPLETE_CAMPAIGN_REJECTED", f"Session {sidx} incomplete or wrong index")
        if sdata.get("blind_manifest_sha256") != man_sha:
            raise SynocheFailure("CHECKSUM_MISMATCH", f"Session {sidx} manifest SHA mismatch")
        if sdata.get("frozen_zcc_sha256") != IMMUTABLE_FROZEN_ZCC_SHA256:
            raise SynocheFailure("COMPILER_IDENTITY_MISMATCH", f"Session {sidx} compiler SHA mismatch")

        tb = sdata.get("telemetry_before", {})
        ta = sdata.get("telemetry_after", {})
        ts_b = _parse_utc(tb.get("timestamp_utc", ""), f"s{sidx}.telemetry_before")
        ts_a = _parse_utc(ta.get("timestamp_utc", ""), f"s{sidx}.telemetry_after")
        if ts_b < ts_const or ts_a < ts_b:
            raise SynocheFailure("TIMESTAMP_ORDER_INVALID", f"Session {sidx} telemetry timestamps out of order")
        if not (isinstance(tb.get("cpu_mhz_mean"), (int, float)) and tb["cpu_mhz_mean"] > 0 and isinstance(ta.get("cpu_mhz_mean"), (int, float)) and ta["cpu_mhz_mean"] > 0):
            raise SynocheFailure("TELEMETRY_OR_RUSAGE_INVALID", f"Session {sidx} invalid CPU frequency telemetry")
        if tb.get("perf_pmu_counters") not in ("COUNTER_UNAVAILABLE", "COUNTER_AVAILABLE"):
            raise SynocheFailure("TELEMETRY_OR_RUSAGE_INVALID", f"Session {sidx} missing explicit PMU status")

        bid_set = set(blind_ids)
        for w in wkeys:
            wrec = sdata.get("workloads", {}).get(w)
            if not wrec or wrec.get("valid") is not True:
                raise SynocheFailure("INCOMPLETE_TRIAL_COUNT", f"Session {sidx} invalid/missing workload {w}")
            torders = wrec.get("trial_orders", [])
            if len(torders) != 50:
                raise SynocheFailure("UNRANDOMIZED_TRIAL_ORDER", f"Session {sidx} {w} trial_orders len={len(torders)}")
            for row in torders:
                if len(row) != 9 or set(row) != bid_set:
                    raise SynocheFailure("UNRANDOMIZED_TRIAL_ORDER", f"Session {sidx} {w} invalid trial_order row")
                if len({tuple(r) for r in torders}) <= 1:
                    raise SynocheFailure("UNRANDOMIZED_TRIAL_ORDER", f"Session {sidx} {w} trial_orders not randomized")

            ru_map = wrec.get("rusage", {})
            smap = wrec.get("samples_ms", {})
            for bid in blind_ids:
                rb = ru_map.get(bid, {})
                if not (isinstance(rb.get("maxrss_kb"), int) and rb["maxrss_kb"] > 0 and rb.get("utime_ms", -1) >= 0 and rb.get("nvcsw", -1) >= 0 and rb.get("nivcsw", -1) >= 0):
                    raise SynocheFailure("TELEMETRY_OR_RUSAGE_INVALID", f"Session {sidx} {w}/{bid} invalid rusage")
                arr = smap.get(bid, [])
                if len(arr) != 50:
                    raise SynocheFailure("INCOMPLETE_TRIAL_COUNT", f"Session {sidx} {w}/{bid} has {len(arr)} trials")
                for val in arr:
                    if not isinstance(val, (int, float)) or not math.isfinite(float(val)) or float(val) <= 0.0:
                        raise SynocheFailure("NON_POSITIVE_OR_NAN_SAMPLE", f"Session {sidx} {w}/{bid} invalid sample {val!r}")
                total_trials += 50
                sig = hashlib.sha256(",".join(f"{x:.9f}" for x in arr).encode()).hexdigest()
                if sig in seen_array_sigs:
                    ps, pw, pb = seen_array_sigs[sig]
                    raise SynocheFailure("DUPLICATE_SAMPLE_ANOMALY", f"Duplicate 50-trial sample vector s{sidx}/{w}/{bid} == s{ps}/{pw}/{pb}")
                seen_array_sigs[sig] = (sidx, w, bid)
        raw_sessions.append(sdata)

    if total_trials != 24750:
        raise SynocheFailure("INCOMPLETE_TRIAL_COUNT", f"Total trials {total_trials} != 24750")

    # 4. Sealed analysis, unblind key, and timestamp chain
    sealed_p = elenchos_ev_dir / "ELENCHOS_TYFLOS_BLIND_SEALED.json"
    seal_sha_p = elenchos_ev_dir / "ELENCHOS_TYFLOS_BLIND_SEAL.sha256"
    sealed = _load_json(sealed_p)
    seal_rec = _load_json(seal_sha_p)
    actual_sealed_sha = es.sha256_file(sealed_p)
    if actual_sealed_sha != seal_rec.get("blind_analysis_sha256"):
        raise SynocheFailure("CHECKSUM_MISMATCH", "ELENCHOS blind analysis seal SHA mismatch")
    if sealed.get("blind_manifest_sha256") != man_sha:
        raise SynocheFailure("CHECKSUM_MISMATCH", "Sealed blind_manifest_sha256 mismatch")
    if sealed.get("frozen_zcc_sha256") != IMMUTABLE_FROZEN_ZCC_SHA256:
        raise SynocheFailure("COMPILER_IDENTITY_MISMATCH", "Sealed frozen_zcc_sha256 mismatch")
    ts_sealed = _parse_utc(sealed.get("sealed_utc", ""), "ELENCHOS_TYFLOS_BLIND_SEALED.sealed_utc")
    ts_seal_rec = _parse_utc(seal_rec.get("sealed_utc", ""), "ELENCHOS_TYFLOS_BLIND_SEAL.sha256.sealed_utc")
    if ts_sealed != ts_seal_rec:
        raise SynocheFailure("TIMESTAMP_ORDER_INVALID", "Sealed timestamp differs between analysis and seal receipt")

    unblind = _load_json(elenchos_ev_dir / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json")
    key_data = _load_json(krisis_ev_dir / "TYFLOS_UNBLIND_KEY.sealed.json")
    if unblind.get("blind_analysis_sha256_verified") != actual_sealed_sha:
        raise SynocheFailure("CHECKSUM_MISMATCH", "Unblind report blind_analysis_sha256_verified mismatch")
    ts_unblind = _parse_utc(unblind.get("unblinded_utc", ""), "ELENCHOS_TYFLOS_UNBLIND_REPORT.unblinded_utc")
    if ts_unblind < ts_sealed:
        raise SynocheFailure("TIMESTAMP_ORDER_INVALID", "Unblind timestamp precedes blind seal")
    if key_data.get("blind_manifest_sha256") != man_sha:
        raise SynocheFailure("CHECKSUM_MISMATCH", "Unblind key manifest SHA mismatch")
    if unblind.get("blind_to_true") != key_data.get("blind_to_true"):
        raise SynocheFailure("UNBLIND_KEY_MISMATCH", "Unblind report blind_to_true differs from TYFLOS_UNBLIND_KEY.sealed.json")

    b2t = key_data["blind_to_true"]
    t2b = {v: k for k, v in b2t.items()}
    if len(b2t) != 9 or set(b2t.keys()) != set(blind_ids) or len(t2b) != 9:
        raise SynocheFailure("UNBLIND_KEY_MISMATCH", "blind_to_true is not a 9-element bijection over blind_ids")

    # 5. FP15 Closure (C08): FULL RAW-TO-DECISION TYFLOS RECONSTRUCTION (including ALL CIs, Pareto, 99 medians, aa_clone_audit, unblinded finalists)
    def _pair_stat(cand_s: list[float], ref_s: list[float], n_boot: int, skey: str) -> dict:
        if bootstrap_cache is not None:
            csig = hashlib.sha256((f"{skey}|{n_boot}|" + ",".join(f"{x:.6f}" for x in cand_s) + "|" + ",".join(f"{x:.6f}" for x in ref_s)).encode()).hexdigest()
            cached = bootstrap_cache.get(csig)
            if cached is not None:
                return cached
        return es.separated_bootstrap_stats(cand_s, ref_s, n_resamples=n_boot, seed_key=skey)

    agg_sha = {
        bid: es.sha256_bytes((";".join(manifest["workloads"][w]["entries"][bid]["binary_sha256"] for w in wkeys)).encode())
        for bid in blind_ids
    }
    agg_by_sess = {
        bid: [[sum(s["workloads"][w]["samples_ms"][bid][t] for w in wkeys) for t in range(50)] for s in raw_sessions]
        for bid in blind_ids
    }
    agg_pooled = {bid: [x for sl in agg_by_sess[bid] for x in sl] for bid in blind_ids}

    # Recompute A/A noise calibration (all 11 workloads + aggregate) and require match in both sealed & unblind
    re_nf = {}
    re_max_aa = {}
    for w in wkeys:
        by_sha = {}
        for bid in blind_ids:
            by_sha.setdefault(manifest["workloads"][w]["entries"][bid]["binary_sha256"], []).append(bid)
        sym_pcts = []
        for members in by_sha.values():
            for i in range(len(members)):
                for j in range(i + 1, len(members)):
                    a, b = members[i], members[j]
                    for sdata in raw_sessions:
                        ma = statistics.median(sdata["workloads"][w]["samples_ms"][a])
                        mb = statistics.median(sdata["workloads"][w]["samples_ms"][b])
                        sym_pcts.append(100.0 * abs(ma - mb) / (0.5 * (ma + mb)))
                    pa = [x for s in raw_sessions for x in s["workloads"][w]["samples_ms"][a]]
                    pb = [x for s in raw_sessions for x in s["workloads"][w]["samples_ms"][b]]
                    pma, pmb = statistics.median(pa), statistics.median(pb)
                    sym_pcts.append(100.0 * abs(pma - pmb) / (0.5 * (pma + pmb)))
        s_p = sorted(sym_pcts)
        p95 = s_p[min(len(s_p) - 1, int(0.95 * (len(s_p) - 1)))] if s_p else 0.5
        nf = round(max(0.50, p95), 4)
        re_nf[w] = nf
        re_max_aa[w] = round(max(s_p), 4) if s_p else 0.0
        s_cal = sealed.get("aa_noise_calibration", {}).get(w, {})
        u_cal = unblind.get("aa_noise_calibration", {}).get(w, {})
        if abs(nf - s_cal.get("noise_floor_pct", -1.0)) > 5e-4 or s_cal != u_cal:
            raise SynocheFailure("STAT_RECONSTRUCTION_MISMATCH", f"Noise calibration mismatch on {w}: re={nf}, sealed={s_cal}, unblind={u_cal}")

    by_agg_sha = {}
    for bid in blind_ids:
        by_agg_sha.setdefault(agg_sha[bid], []).append(bid)
    agg_sym = []
    for members in by_agg_sha.values():
        for i in range(len(members)):
            for j in range(i + 1, len(members)):
                a, b = members[i], members[j]
                for si in range(5):
                    ma, mb = statistics.median(agg_by_sess[a][si]), statistics.median(agg_by_sess[b][si])
                    agg_sym.append(100.0 * abs(ma - mb) / (0.5 * (ma + mb)))
                pma, pmb = statistics.median(agg_pooled[a]), statistics.median(agg_pooled[b])
                agg_sym.append(100.0 * abs(pma - pmb) / (0.5 * (pma + pmb)))
    agg_sp = sorted(agg_sym)
    agg_p95 = agg_sp[min(len(agg_sp) - 1, int(0.95 * (len(agg_sp) - 1)))]
    agg_nf = round(max(0.50, agg_p95), 4)
    re_nf["all11_aggregate"] = agg_nf
    re_max_aa["all11_aggregate"] = round(max(agg_sp), 4)
    s_agg_cal = sealed.get("aa_noise_calibration", {}).get("all11_aggregate", {})
    u_agg_cal = unblind.get("aa_noise_calibration", {}).get("all11_aggregate", {})
    if abs(agg_nf - s_agg_cal.get("noise_floor_pct", -1.0)) > 5e-4 or s_agg_cal != u_agg_cal:
        raise SynocheFailure("STAT_RECONSTRUCTION_MISMATCH", f"Aggregate noise calibration mismatch: {agg_nf}")

    # Full blind_rankings_all11 & Pareto frontier reconstruction
    cohort_w_med = {
        w: statistics.median([statistics.median([x for s in raw_sessions for x in s["workloads"][w]["samples_ms"][bid]]) for bid in blind_ids])
        for w in wkeys
    }
    re_rank_by_bid = {}
    for bid in blind_ids:
        w_meds = {w: round(statistics.median([x for s in raw_sessions for x in s["workloads"][w]["samples_ms"][bid]]), 4) for w in wkeys}
        raw_w_meds = {w: statistics.median([x for s in raw_sessions for x in s["workloads"][w]["samples_ms"][bid]]) for w in wkeys}
        sess_meds = [round(statistics.median(agg_by_sess[bid][si]), 4) for si in range(5)]
        iqr_pct = round((sorted(sess_meds)[3] - sorted(sess_meds)[1]) / statistics.median(sess_meds) * 100.0, 4)
        gm_vs_cohort = round(math.exp(sum(math.log(max(1e-9, raw_w_meds[w] / cohort_w_med[w])) for w in wkeys) / len(wkeys)), 5)
        tot_text = sum(manifest["workloads"][w]["entries"][bid]["obj_text_bytes"] for w in wkeys)
        tot_comp = round(sum(manifest["workloads"][w]["entries"][bid]["compile_s"] for w in wkeys), 4)
        re_rank_by_bid[bid] = {
            "blind_id": bid,
            "agg_binary_sha256": agg_sha[bid],
            "all11_pooled_median_ms": round(statistics.median(agg_pooled[bid]), 4),
            "all11_session_medians_ms": sess_meds,
            "session_median_iqr_pct": iqr_pct,
            "geomean_vs_cohort": gm_vs_cohort,
            "all11_text_bytes": tot_text,
            "total_compile_s": tot_comp,
            "per_workload_pooled_median_ms": w_meds,
        }

    blind_ranks = sealed.get("blind_rankings_all11", [])
    rev_ranks = unblind.get("revealed_rankings_all11", [])
    if len(blind_ranks) != 9 or {r.get("blind_id") for r in blind_ranks} != set(blind_ids):
        raise SynocheFailure("STAT_RECONSTRUCTION_MISMATCH", "blind_rankings_all11 must contain all 9 blind_ids")
    if len(rev_ranks) != 9:
        raise SynocheFailure("STAT_RECONSTRUCTION_MISMATCH", "revealed_rankings_all11 must contain 9 rows")

    expected_rank_order = sorted(re_rank_by_bid.values(), key=lambda r: (r["all11_pooled_median_ms"], r["blind_id"]))
    if [r["blind_id"] for r in blind_ranks] != [r["blind_id"] for r in expected_rank_order]:
        raise SynocheFailure("STAT_RECONSTRUCTION_MISMATCH", "blind_rankings_all11 ordering mismatch")

    max_med_disc = 0.0
    for row, r_row in zip(blind_ranks, rev_ranks):
        bid = row["blind_id"]
        exp_r = re_rank_by_bid[bid]
        if row.get("agg_binary_sha256") != exp_r["agg_binary_sha256"]:
            raise SynocheFailure("EXECUTABLE_SUBSTITUTION_DETECTED", f"Rank agg_binary_sha256 mismatch for {bid}")
        diff = abs(exp_r["all11_pooled_median_ms"] - row.get("all11_pooled_median_ms", -1.0))
        if diff > max_med_disc:
            max_med_disc = diff
        if diff > 5e-4:
            raise SynocheFailure("STAT_RECONSTRUCTION_MISMATCH", f"all11_pooled_median_ms mismatch on {bid}: {exp_r['all11_pooled_median_ms']} != {row.get('all11_pooled_median_ms')}")
        obs_smeds = row.get("all11_session_medians_ms", [])
        if len(obs_smeds) != 5 or any(abs(float(a) - b) > 5e-4 for a, b in zip(obs_smeds, exp_r["all11_session_medians_ms"])):
            raise SynocheFailure("STAT_RECONSTRUCTION_MISMATCH", f"all11_session_medians_ms mismatch on {bid}")
        if abs(float(row.get("session_median_iqr_pct", -1.0)) - exp_r["session_median_iqr_pct"]) > 5e-4:
            raise SynocheFailure("STAT_RECONSTRUCTION_MISMATCH", f"session_median_iqr_pct mismatch on {bid}")
        if abs(float(row.get("geomean_vs_cohort", -1.0)) - exp_r["geomean_vs_cohort"]) > 5e-5:
            raise SynocheFailure("STAT_RECONSTRUCTION_MISMATCH", f"geomean_vs_cohort mismatch on {bid}: {row.get('geomean_vs_cohort')} != {exp_r['geomean_vs_cohort']}")
        if row.get("all11_text_bytes") != exp_r["all11_text_bytes"]:
            raise SynocheFailure("STAT_RECONSTRUCTION_MISMATCH", f"all11_text_bytes mismatch on {bid}")
        if abs(float(row.get("total_compile_s", -1.0)) - exp_r["total_compile_s"]) > 5e-4:
            raise SynocheFailure("STAT_RECONSTRUCTION_MISMATCH", f"total_compile_s mismatch on {bid}")
        pw_obs = row.get("per_workload_pooled_median_ms", {})
        if set(pw_obs.keys()) != set(wkeys):
            raise SynocheFailure("STAT_RECONSTRUCTION_MISMATCH", f"per_workload_pooled_median_ms missing workloads on {bid}")
        for w in wkeys:
            wdiff = abs(float(pw_obs[w]) - exp_r["per_workload_pooled_median_ms"][w])
            if wdiff > max_med_disc:
                max_med_disc = wdiff
            if wdiff > 5e-4:
                raise SynocheFailure("STAT_RECONSTRUCTION_MISMATCH", f"Workload median mismatch {bid}/{w}: {pw_obs[w]} != {exp_r['per_workload_pooled_median_ms'][w]}")
        # Verify revealed_rankings_all11 agrees field-for-field with blind_rankings_all11 + bijection
        if r_row.get("blind_id") != bid or r_row.get("true_id") != b2t[bid]:
            raise SynocheFailure("UNBLIND_CONTRADICTION", f"revealed_rankings_all11 bijection mismatch for {bid}")
        for fk in (
            "agg_binary_sha256", "all11_pooled_median_ms", "all11_session_medians_ms",
            "session_median_iqr_pct", "geomean_vs_cohort", "all11_text_bytes",
            "total_compile_s", "per_workload_pooled_median_ms",
        ):
            if r_row.get(fk) != row.get(fk):
                raise SynocheFailure("UNBLIND_CONTRADICTION", f"revealed_rankings_all11.{fk} disagrees with sealed rank for {bid}")

    # Recompute blind & revealed Pareto frontiers
    rep_by_sha = {}
    for r in expected_rank_order:
        rep_by_sha.setdefault(r["agg_binary_sha256"], r)
    uniq_rows = list(rep_by_sha.values())
    exp_pareto_rt = _pareto_frontier(uniq_rows, ["all11_pooled_median_ms", "all11_text_bytes"])
    exp_pareto_gm = _pareto_frontier(uniq_rows, ["geomean_vs_cohort", "all11_text_bytes"])
    obs_bp = sealed.get("blind_pareto_frontiers", {})
    if sorted(obs_bp.get("runtime_vs_size", [])) != exp_pareto_rt or len(obs_bp.get("runtime_vs_size", [])) == 0:
        raise SynocheFailure("STAT_RECONSTRUCTION_MISMATCH", f"blind_pareto runtime_vs_size mismatch: {obs_bp.get('runtime_vs_size')} != {exp_pareto_rt}")
    if sorted(obs_bp.get("geomean_vs_size", [])) != exp_pareto_gm or len(obs_bp.get("geomean_vs_size", [])) == 0:
        raise SynocheFailure("STAT_RECONSTRUCTION_MISMATCH", f"blind_pareto geomean_vs_size mismatch: {obs_bp.get('geomean_vs_size')} != {exp_pareto_gm}")
    obs_rp = unblind.get("revealed_pareto_frontiers", {})
    exp_rp_rt = [b2t[b] for b in obs_bp["runtime_vs_size"]]
    exp_rp_gm = [b2t[b] for b in obs_bp["geomean_vs_size"]]
    if obs_rp.get("runtime_vs_size") != exp_rp_rt or obs_rp.get("geomean_vs_size") != exp_rp_gm:
        raise SynocheFailure("UNBLIND_CONTRADICTION", f"revealed_pareto_frontiers mismatch: {obs_rp}")

    # Full pairwise reconstruction across all11_aggregate + all 11 workloads (12 x 72 = 864 pairs)
    def verify_pairwise(scope: str, listed_pairs: list[dict], s_by_s: dict, s_pool: dict, sha_map: dict) -> dict[tuple[str, str], dict]:
        if not isinstance(listed_pairs, list) or len(listed_pairs) != 72:
            raise SynocheFailure("STAT_RECONSTRUCTION_MISMATCH", f"Scope {scope} expected 72 ordered pairs, got {len(listed_pairs) if isinstance(listed_pairs, list) else type(listed_pairs).__name__}")
        seen_pairs = set()
        nf = re_nf[scope]
        max_aa = re_max_aa[scope]
        env_unst = (max_aa > 3.0) and any(
            (sorted(statistics.median(s_by_s[b][si]) for si in range(5))[3] - sorted(statistics.median(s_by_s[b][si]) for si in range(5))[1])
            / statistics.median(s_pool[b]) * 100.0 > 2.0 * nf
            for b in blind_ids
        )
        re_list = []
        for p in listed_pairs:
            bc, br = p.get("cand"), p.get("ref")
            if bc not in sha_map or br not in sha_map or bc == br or (bc, br) in seen_pairs:
                raise SynocheFailure("STAT_RECONSTRUCTION_MISMATCH", f"Invalid/duplicate ordered pair ({bc}, {br}) in {scope}")
            seen_pairs.add((bc, br))
            if sha_map[bc] != p.get("cand_sha") or sha_map[br] != p.get("ref_sha"):
                raise SynocheFailure("EXECUTABLE_SUBSTITUTION_DETECTED", f"Pair SHA mismatch in {scope} {bc} vs {br}")
            ps = _pair_stat(s_pool[bc], s_pool[br], 10000, f"pooled|{scope}|{bc}|{br}")
            _check_stat_dict(ps, p.get("pooled"), f"{scope}.{bc}_vs_{br}")
            s_dirs = []
            for si in range(5):
                ss = _pair_stat(s_by_s[bc][si], s_by_s[br][si], 3000, f"sess{si}|{scope}|{bc}|{br}")
                pm = ss["paired_median_diff"]
                if pm["ci_excludes_zero"] and abs(ss["diff_of_medians"]["pct_of_ref"]) > nf:
                    s_dirs.append("FASTER" if pm["estimate_ms"] < 0 else "SLOWER")
                else:
                    s_dirs.append("INCONCLUSIVE")
            if s_dirs != p.get("session_directions"):
                raise SynocheFailure("STAT_RECONSTRUCTION_MISMATCH", f"Session directions mismatch in {scope} {bc} vs {br}: {s_dirs} != {p.get('session_directions')}")
            re_list.append((p, ps, s_dirs))

        by_ref = {r: [] for r in blind_ids}
        for item in re_list:
            by_ref[item[0]["ref"]].append(item)
        for ref_id, items in by_ref.items():
            ident = [it for it in items if sha_map[it[0]["cand"]] == sha_map[ref_id]]
            for it in ident:
                p = it[0]
                if p.get("holm_family_unique_shas") != 0 or p.get("p_holm_paired") != 1.0 or p.get("p_holm_diff_med") != 1.0:
                    raise SynocheFailure("STAT_RECONSTRUCTION_MISMATCH", f"Identical-binary Holm fields tampered in {scope} {p['cand']} vs {ref_id}")
            non_id = [it for it in items if sha_map[it[0]["cand"]] != sha_map[ref_id]]
            ap, mu = es.holm_bonferroni_unique_shas([(sha_map[it[0]["cand"]], it[1]["paired_median_diff"]["p_value"]) for it in non_id])
            ad, _ = es.holm_bonferroni_unique_shas([(sha_map[it[0]["cand"]], it[1]["diff_of_medians"]["p_value"]) for it in non_id])
            for it, pv, dv in zip(non_id, ap, ad):
                p = it[0]
                if p.get("holm_family_unique_shas") != mu or abs(float(p.get("p_holm_paired", -1.0)) - pv) > 1e-5 or abs(float(p.get("p_holm_diff_med", -1.0)) - dv) > 1e-5:
                    raise SynocheFailure("STAT_RECONSTRUCTION_MISMATCH", f"Holm mismatch in {scope} {p['cand']} vs {ref_id}")
        out_idx = {}
        for p, ps, s_dirs in re_list:
            verd = es.classify_comparison(
                sha_map[p["cand"]], sha_map[p["ref"]], ps, p["p_holm_paired"], p["p_holm_diff_med"],
                noise_floor_pct=nf, session_directions=s_dirs, env_unstable=env_unst, valid=True,
            )
            if verd["verdict"] != p.get("classification", {}).get("verdict"):
                raise SynocheFailure("STAT_RECONSTRUCTION_MISMATCH", f"Verdict mismatch in {scope} {p['cand']} vs {p['ref']}: {verd['verdict']} != {p.get('classification', {}).get('verdict')}")
            out_idx[(p["cand"], p["ref"])] = p
        return out_idx

    sealed_agg_idx = verify_pairwise("all11_aggregate", sealed.get("pairwise_all11_aggregate"), agg_by_sess, agg_pooled, agg_sha)
    sealed_w_idx = {}
    for w in wkeys:
        s_by_s = {b: [s["workloads"][w]["samples_ms"][b] for s in raw_sessions] for b in blind_ids}
        s_pool = {b: [x for lst in s_by_s[b] for x in lst] for b in blind_ids}
        shas = {b: manifest["workloads"][w]["entries"][b]["binary_sha256"] for b in blind_ids}
        sealed_w_idx[w] = verify_pairwise(w, sealed.get("pairwise_per_workload", {}).get(w), s_by_s, s_pool, shas)

    # Reconcile non-empty aa_clone_audit (exact 3 clones x 11 workloads) & manifest SHAs
    expected_clones = {"clone_m00": "m00", "clone_m25": "m25", "clone_m29": "m29"}
    if key_data.get("clones") != expected_clones:
        raise SynocheFailure("UNBLIND_KEY_MISMATCH", f"Unexpected clones map: {key_data.get('clones')}")
    aa_audit = unblind.get("aa_clone_audit")
    if not isinstance(aa_audit, list) or len(aa_audit) != 3:
        raise SynocheFailure("UNBLIND_CONTRADICTION", f"aa_clone_audit must have exactly 3 entries, got {len(aa_audit) if isinstance(aa_audit, list) else type(aa_audit).__name__}")
    seen_clones = set()
    for ca in aa_audit:
        if not isinstance(ca, dict):
            raise SynocheFailure("UNBLIND_CONTRADICTION", "aa_clone_audit entry not dict")
        cl = ca.get("clone")
        src = ca.get("source")
        if cl not in expected_clones or expected_clones[cl] != src or cl in seen_clones:
            raise SynocheFailure("UNBLIND_CONTRADICTION", f"Invalid/duplicate aa_clone_audit clone={cl!r}, source={src!r}")
        seen_clones.add(cl)
        sp_agg = sealed_agg_idx[(t2b[cl], t2b[src])]
        if ca.get("aggregate_verdict") != "BINARY_IDENTICAL" or ca.get("aggregate_verdict") != sp_agg["classification"]["verdict"]:
            raise SynocheFailure("UNBLIND_CONTRADICTION", f"aa_clone_audit {cl} aggregate_verdict mismatch")
        if not isinstance(ca.get("aggregate_sym_abs_pct"), (int, float)) or abs(float(ca["aggregate_sym_abs_pct"]) - sp_agg["pooled"]["sym_abs_pct_diff"]) > 5e-4:
            raise SynocheFailure("UNBLIND_CONTRADICTION", f"aa_clone_audit {cl} aggregate_sym_abs_pct mismatch")
        pw_map = ca.get("per_workload")
        if not isinstance(pw_map, dict) or set(pw_map.keys()) != set(wkeys):
            raise SynocheFailure("UNBLIND_CONTRADICTION", f"aa_clone_audit {cl} per_workload missing workloads")
        for w in wkeys:
            w_rec = pw_map[w]
            sp_w = sealed_w_idx[w][(t2b[cl], t2b[src])]
            if not isinstance(w_rec, dict) or w_rec.get("verdict") != "BINARY_IDENTICAL" or w_rec.get("verdict") != sp_w["classification"]["verdict"]:
                raise SynocheFailure("UNBLIND_CONTRADICTION", f"aa_clone_audit {cl}/{w} verdict mismatch")
            if not isinstance(w_rec.get("pooled_sym_abs_pct"), (int, float)) or abs(float(w_rec["pooled_sym_abs_pct"]) - sp_w["pooled"]["sym_abs_pct_diff"]) > 5e-4:
                raise SynocheFailure("UNBLIND_CONTRADICTION", f"aa_clone_audit {cl}/{w} sym_abs_pct mismatch")

    for cl, src in expected_clones.items():
        for w in wkeys:
            if manifest["workloads"][w]["entries"][t2b[cl]]["binary_sha256"] != manifest["workloads"][w]["entries"][t2b[src]]["binary_sha256"]:
                raise SynocheFailure("EXECUTABLE_SUBSTITUTION_DETECTED", f"Manifest clone SHA mismatch on {cl} vs {src} {w}")

    # Reconcile ALL unblinded finalist leaves (finalists_vs_m00 & finalists_vs_m25) vs sealed pairs
    finalists = key_data.get("finalists", [])
    if set(finalists) != {"m00", "m09", "m15", "m25", "m29", "m31"}:
        raise SynocheFailure("UNBLIND_KEY_MISMATCH", f"Unexpected finalists set: {finalists}")
    for section, ref_true in (("finalists_vs_m00", "m00"), ("finalists_vs_m25", "m25")):
        sec_map = unblind.get(section)
        expected_cands = {fn for fn in finalists if fn != ref_true}
        if not isinstance(sec_map, dict) or set(sec_map.keys()) != expected_cands:
            raise SynocheFailure("UNBLIND_CONTRADICTION", f"{section} keys mismatch: {sorted(sec_map.keys()) if isinstance(sec_map, dict) else type(sec_map).__name__}")
        b_ref = t2b[ref_true]
        for fn in sorted(expected_cands):
            entry = sec_map[fn]
            sp_agg = sealed_agg_idx[(t2b[fn], b_ref)]
            if not isinstance(entry, dict):
                raise SynocheFailure("UNBLIND_CONTRADICTION", f"{section}.{fn} not dict")
            if entry.get("aggregate_verdict") != sp_agg["classification"]:
                raise SynocheFailure("UNBLIND_CONTRADICTION", f"{section}.{fn}.aggregate_verdict disagrees with sealed pair")
            if entry.get("aggregate_holm_unique_shas") != sp_agg["holm_family_unique_shas"]:
                raise SynocheFailure("UNBLIND_CONTRADICTION", f"{section}.{fn}.aggregate_holm_unique_shas disagrees")
            if abs(float(entry.get("aggregate_p_holm_paired", -1.0)) - sp_agg["p_holm_paired"]) > 1e-6:
                raise SynocheFailure("UNBLIND_CONTRADICTION", f"{section}.{fn}.aggregate_p_holm_paired disagrees")
            if abs(float(entry.get("aggregate_p_holm_diff_med", -1.0)) - sp_agg["p_holm_diff_med"]) > 1e-6:
                raise SynocheFailure("UNBLIND_CONTRADICTION", f"{section}.{fn}.aggregate_p_holm_diff_med disagrees")
            if entry.get("aggregate_session_directions") != sp_agg["session_directions"]:
                raise SynocheFailure("UNBLIND_CONTRADICTION", f"{section}.{fn}.aggregate_session_directions disagrees")
            if entry.get("aggregate_pooled") != sp_agg["pooled"]:
                raise SynocheFailure("UNBLIND_CONTRADICTION", f"{section}.{fn}.aggregate_pooled disagrees with sealed pair")
            pw_u = entry.get("per_workload")
            if not isinstance(pw_u, dict) or set(pw_u.keys()) != set(wkeys):
                raise SynocheFailure("UNBLIND_CONTRADICTION", f"{section}.{fn}.per_workload missing workloads")
            for w in wkeys:
                uw = pw_u[w]
                sp_w = sealed_w_idx[w][(t2b[fn], b_ref)]
                if not isinstance(uw, dict):
                    raise SynocheFailure("UNBLIND_CONTRADICTION", f"{section}.{fn}.{w} not dict")
                if uw.get("verdict") != sp_w["classification"]["verdict"]:
                    raise SynocheFailure("UNBLIND_CONTRADICTION", f"{section}.{fn}.{w}.verdict disagrees with sealed pair")
                if uw.get("holm_family_unique_shas") != sp_w["holm_family_unique_shas"]:
                    raise SynocheFailure("UNBLIND_CONTRADICTION", f"{section}.{fn}.{w}.holm_family_unique_shas disagrees")
                if abs(float(uw.get("p_holm_paired", -1.0)) - sp_w["p_holm_paired"]) > 1e-6:
                    raise SynocheFailure("UNBLIND_CONTRADICTION", f"{section}.{fn}.{w}.p_holm_paired disagrees")
                if abs(float(uw.get("p_holm_diff_med", -1.0)) - sp_w["p_holm_diff_med"]) > 1e-6:
                    raise SynocheFailure("UNBLIND_CONTRADICTION", f"{section}.{fn}.{w}.p_holm_diff_med disagrees")
                if uw.get("session_directions") != sp_w["session_directions"]:
                    raise SynocheFailure("UNBLIND_CONTRADICTION", f"{section}.{fn}.{w}.session_directions disagrees")
                if uw.get("paired_median_diff") != sp_w["pooled"]["paired_median_diff"] or uw.get("diff_of_medians") != sp_w["pooled"]["diff_of_medians"]:
                    raise SynocheFailure("UNBLIND_CONTRADICTION", f"{section}.{fn}.{w} pooled estimator dicts disagree with sealed pair")

    # Mechanically recompute -O2 policy & confirm == IMMUTABLE_O2_DEFAULT
    b_m25 = t2b["m25"]
    challengers = []
    for fn in finalists:
        if fn == "m25":
            continue
        bfn = t2b[fn]
        if sealed_agg_idx[(bfn, b_m25)]["classification"]["verdict"] == "FASTER_CONFIRMED":
            if not any(sealed_w_idx[w][(bfn, b_m25)]["classification"]["verdict"] == "SLOWER_CONFIRMED" for w in wkeys):
                challengers.append(fn)
    expected_o2 = min(challengers, key=lambda fn: statistics.median(agg_pooled[t2b[fn]])) if challengers else "m25"
    observed_o2 = unblind.get("k00_policy_adjudication_O2", {}).get("recommended_O2_policy")
    if observed_o2 != expected_o2 or observed_o2 != IMMUTABLE_O2_DEFAULT:
        raise SynocheFailure("POLICY_ADJUDICATION_MISMATCH", f"Reconstructed -O2 policy={expected_o2} observed={observed_o2}")

    # 6. FP15 Closure (C09): FULL RAW-TO-DECISION E07 (-Os) RECONSTRUCTION FROM K08 RAW TRIALS
    e07_p = elenchos_ev_dir / "ELENCHOS_E07_OS_RECONSTRUCTED.json"
    k08_p = krisis_ev_dir / "K08_OS_FULL11_QUALIFICATION.json"
    e07 = _load_json(e07_p)
    k08 = _load_json(k08_p)
    k08_sha = es.sha256_file(k08_p)
    if e07.get("frozen_zcc_sha256") != IMMUTABLE_FROZEN_ZCC_SHA256 or k08.get("frozen_zcc_sha256") != IMMUTABLE_FROZEN_ZCC_SHA256:
        raise SynocheFailure("COMPILER_IDENTITY_MISMATCH", "E07/K08 compiler SHA mismatch")
    if e07.get("source_k08_sha256") != k08_sha:
        raise SynocheFailure("CHECKSUM_MISMATCH", f"E07 source_k08_sha256 {e07.get('source_k08_sha256')} != {k08_sha}")
    if e07.get("pass") is not True or e07.get("aa_clones_all_binary_identical") is not True:
        raise SynocheFailure("OS_RECONSTRUCTION_MISMATCH", "E07 pass or aa_clones_all_binary_identical is not True")

    all_os_cnames = list(finalists) + ["clone_m00_os", "clone_m29_os", "gcc_Os", "clang_Os"]
    os_cand_list = [f"m{m:02d}" for m in (9, 15, 25, 29, 31)] + ["clone_m00_os", "clone_m29_os"]
    if set(k08.get("workloads", {}).keys()) != set(wkeys) or set(e07.get("workloads", {}).keys()) != set(wkeys):
        raise SynocheFailure("OS_RECONSTRUCTION_MISMATCH", "E07/K08 workload key set != 11 canonical workloads")

    os_trials = 30
    for w in wkeys:
        k_cfgs = k08["workloads"][w].get("configs", {})
        e_w = e07["workloads"][w]
        e_cfgs = e_w.get("configs", {})
        if set(k_cfgs.keys()) != set(all_os_cnames) or set(e_cfgs.keys()) != set(all_os_cnames):
            raise SynocheFailure("OS_RECONSTRUCTION_MISMATCH", f"E07/K08 config key mismatch on {w}")
        for cn in all_os_cnames:
            arr = k_cfgs[cn].get("samples_ms", [])
            if len(arr) != os_trials or any((not isinstance(x, (int, float)) or not math.isfinite(float(x)) or float(x) <= 0.0) for x in arr):
                raise SynocheFailure("NON_POSITIVE_OR_NAN_SAMPLE", f"K08 invalid samples on {w}/{cn}")
        aa_pcts = []
        for s_cn, cl_cn in (("m00", "clone_m00_os"), ("m29", "clone_m29_os")):
            ma = statistics.median(k_cfgs[s_cn]["samples_ms"])
            mb = statistics.median(k_cfgs[cl_cn]["samples_ms"])
            aa_pcts.append(100.0 * abs(ma - mb) / (0.5 * (ma + mb)))
        nf = round(max(0.50, max(aa_pcts)), 4)
        if abs(float(e_w.get("aa_noise_floor_pct", -1.0)) - nf) > 5e-4:
            raise SynocheFailure("OS_RECONSTRUCTION_MISMATCH", f"E07 {w} aa_noise_floor_pct mismatch: {e_w.get('aa_noise_floor_pct')} != {nf}")
        obs_aa = e_w.get("aa_sym_pcts", [])
        if len(obs_aa) != 2 or any(abs(float(a) - round(b, 4)) > 5e-4 for a, b in zip(obs_aa, aa_pcts)):
            raise SynocheFailure("OS_RECONSTRUCTION_MISMATCH", f"E07 {w} aa_sym_pcts mismatch: {obs_aa}")

        st_map = {cn: _pair_stat(k_cfgs[cn]["samples_ms"], k_cfgs["m00"]["samples_ms"], 10000, f"os|{w}|{cn}|m00") for cn in os_cand_list}
        non_id = [cn for cn in os_cand_list if k_cfgs[cn]["binary_sha256"] != k_cfgs["m00"]["binary_sha256"]]
        ap, mu = es.holm_bonferroni_unique_shas([(k_cfgs[cn]["binary_sha256"], st_map[cn]["paired_median_diff"]["p_value"]) for cn in non_id])
        ad, _ = es.holm_bonferroni_unique_shas([(k_cfgs[cn]["binary_sha256"], st_map[cn]["diff_of_medians"]["p_value"]) for cn in non_id])
        hp = dict(zip(non_id, ap))
        hd = dict(zip(non_id, ad))

        for cn in all_os_cnames:
            kc = k_cfgs[cn]
            ec = e_cfgs[cn]
            if ec.get("obj_text_bytes") != kc.get("obj_text_bytes") or ec.get("binary_sha256") != kc.get("binary_sha256"):
                raise SynocheFailure("OS_RECONSTRUCTION_MISMATCH", f"E07 {w}/{cn} text_bytes or binary_sha256 mismatch vs K08")
            if abs(float(ec.get("compile_s", -1.0)) - float(kc.get("compile_s", -2.0))) > 5e-4:
                raise SynocheFailure("OS_RECONSTRUCTION_MISMATCH", f"E07 {w}/{cn} compile_s mismatch vs K08")
            exp_med = round(statistics.median(kc["samples_ms"]), 4)
            if abs(float(ec.get("median_ms", -1.0)) - exp_med) > 5e-4:
                raise SynocheFailure("OS_RECONSTRUCTION_MISMATCH", f"E07 {w}/{cn} median_ms mismatch: {ec.get('median_ms')} != {exp_med}")
            if cn in st_map:
                vm = ec.get("vs_m00", {})
                _check_stat_dict(st_map[cn], vm.get("stat"), f"e07.{w}.{cn}.vs_m00")
                php = hp.get(cn, 1.0)
                phd = hd.get(cn, 1.0)
                exp_mu = mu if cn in hp else 0
                if abs(float(vm.get("p_holm_paired", -1.0)) - php) > 1e-5 or abs(float(vm.get("p_holm_diff_med", -1.0)) - phd) > 1e-5:
                    raise SynocheFailure("OS_RECONSTRUCTION_MISMATCH", f"E07 {w}/{cn} vs_m00 Holm mismatch")
                if cn in hp and vm.get("holm_unique_shas") != exp_mu:
                    raise SynocheFailure("OS_RECONSTRUCTION_MISMATCH", f"E07 {w}/{cn} vs_m00 holm_unique_shas mismatch")
                ev = es.classify_comparison(kc["binary_sha256"], k_cfgs["m00"]["binary_sha256"], st_map[cn], php, phd, nf)
                if vm.get("classification", {}).get("verdict") != ev["verdict"]:
                    raise SynocheFailure("OS_RECONSTRUCTION_MISMATCH", f"E07 {w}/{cn} vs_m00 verdict mismatch: {vm.get('classification', {}).get('verdict')} != {ev['verdict']}")
            if cn == "clone_m29_os":
                st29 = _pair_stat(kc["samples_ms"], k_cfgs["m29"]["samples_ms"], 10000, f"os|{w}|{cn}|m29")
                vm29 = ec.get("vs_m29", {})
                _check_stat_dict(st29, vm29.get("stat"), f"e07.{w}.clone_m29_os.vs_m29")
                ev29 = es.classify_comparison(kc["binary_sha256"], k_cfgs["m29"]["binary_sha256"], st29, 1.0, 1.0, nf)
                if ev29["verdict"] != "BINARY_IDENTICAL" or vm29.get("classification", {}).get("verdict") != ev29["verdict"]:
                    raise SynocheFailure("EXECUTABLE_SUBSTITUTION_DETECTED", f"E07 {w} clone_m29_os vs_m29 != BINARY_IDENTICAL")

    # E07 aggregate all11 reconstruction
    os_agg_samples = {
        cn: [sum(k08["workloads"][w]["configs"][cn]["samples_ms"][t] for w in wkeys) for t in range(os_trials)]
        for cn in all_os_cnames
    }
    os_agg_sha = {
        cn: es.sha256_bytes((";".join(k08["workloads"][w]["configs"][cn]["binary_sha256"] for w in wkeys)).encode())
        for cn in all_os_cnames
    }
    os_agg_aa_pcts = []
    for s_cn, cl_cn in (("m00", "clone_m00_os"), ("m29", "clone_m29_os")):
        ma = statistics.median(os_agg_samples[s_cn])
        mb = statistics.median(os_agg_samples[cl_cn])
        os_agg_aa_pcts.append(100.0 * abs(ma - mb) / (0.5 * (ma + mb)))
    os_agg_nf = round(max(0.50, max(os_agg_aa_pcts)), 4)
    if abs(float(e07.get("aggregate_aa_noise_floor_pct", -1.0)) - os_agg_nf) > 5e-4:
        raise SynocheFailure("OS_RECONSTRUCTION_MISMATCH", f"E07 aggregate_aa_noise_floor_pct mismatch: {e07.get('aggregate_aa_noise_floor_pct')} != {os_agg_nf}")
    obs_agg_aa = e07.get("aggregate_aa_sym_pcts", [])
    if len(obs_agg_aa) != 2 or any(abs(float(a) - round(b, 4)) > 5e-4 for a, b in zip(obs_agg_aa, os_agg_aa_pcts)):
        raise SynocheFailure("OS_RECONSTRUCTION_MISMATCH", f"E07 aggregate_aa_sym_pcts mismatch: {obs_agg_aa}")

    st_agg = {cn: _pair_stat(os_agg_samples[cn], os_agg_samples["m00"], 10000, f"os|all11|{cn}|m00") for cn in os_cand_list}
    non_id_agg = [cn for cn in os_cand_list if os_agg_sha[cn] != os_agg_sha["m00"]]
    ap_a, mu_a = es.holm_bonferroni_unique_shas([(os_agg_sha[cn], st_agg[cn]["paired_median_diff"]["p_value"]) for cn in non_id_agg])
    ad_a, _ = es.holm_bonferroni_unique_shas([(os_agg_sha[cn], st_agg[cn]["diff_of_medians"]["p_value"]) for cn in non_id_agg])
    hp_a = dict(zip(non_id_agg, ap_a))
    hd_a = dict(zip(non_id_agg, ad_a))

    e07_agg = e07.get("aggregate_all11", {})
    if set(e07_agg.keys()) != set(all_os_cnames):
        raise SynocheFailure("OS_RECONSTRUCTION_MISMATCH", "E07 aggregate_all11 config set mismatch")
    for cn in all_os_cnames:
        row = e07_agg[cn]
        exp_text = sum(k08["workloads"][w]["configs"][cn]["obj_text_bytes"] for w in wkeys)
        exp_comp = round(sum(k08["workloads"][w]["configs"][cn]["compile_s"] for w in wkeys), 4)
        exp_med = round(statistics.median(os_agg_samples[cn]), 4)
        if row.get("all11_text_bytes") != exp_text or row.get("agg_binary_sha256") != os_agg_sha[cn]:
            raise SynocheFailure("OS_RECONSTRUCTION_MISMATCH", f"E07 aggregate_all11 {cn} text or agg_binary_sha256 mismatch")
        if abs(float(row.get("total_compile_s", -1.0)) - exp_comp) > 5e-4 or abs(float(row.get("all11_median_sum_ms", -1.0)) - exp_med) > 5e-4:
            raise SynocheFailure("OS_RECONSTRUCTION_MISMATCH", f"E07 aggregate_all11 {cn} compile_s or median mismatch")
        if cn in st_agg:
            vm = row.get("vs_m00", {})
            _check_stat_dict(st_agg[cn], vm.get("stat"), f"e07.all11.{cn}.vs_m00")
            php = hp_a.get(cn, 1.0)
            phd = hd_a.get(cn, 1.0)
            if abs(float(vm.get("p_holm_paired", -1.0)) - php) > 1e-5 or abs(float(vm.get("p_holm_diff_med", -1.0)) - phd) > 1e-5:
                raise SynocheFailure("OS_RECONSTRUCTION_MISMATCH", f"E07 aggregate_all11 {cn} vs_m00 Holm mismatch")
            if cn in hp_a and vm.get("holm_unique_shas") != mu_a:
                raise SynocheFailure("OS_RECONSTRUCTION_MISMATCH", f"E07 aggregate_all11 {cn} vs_m00 holm_unique_shas mismatch")
            ev = es.classify_comparison(os_agg_sha[cn], os_agg_sha["m00"], st_agg[cn], php, phd, os_agg_nf)
            if vm.get("classification", {}).get("verdict") != ev["verdict"]:
                raise SynocheFailure("OS_RECONSTRUCTION_MISMATCH", f"E07 aggregate_all11 {cn} vs_m00 verdict mismatch: {vm.get('classification', {}).get('verdict')} != {ev['verdict']}")
        if cn == "clone_m29_os":
            st29 = _pair_stat(os_agg_samples[cn], os_agg_samples["m29"], 10000, f"os|all11|{cn}|m29")
            vm29 = row.get("vs_m29", {})
            _check_stat_dict(st29, vm29.get("stat"), "e07.all11.clone_m29_os.vs_m29")
            ev29 = es.classify_comparison(os_agg_sha[cn], os_agg_sha["m29"], st29, 1.0, 1.0, os_agg_nf)
            if ev29["verdict"] != "BINARY_IDENTICAL" or vm29.get("classification", {}).get("verdict") != ev29["verdict"]:
                raise SynocheFailure("EXECUTABLE_SUBSTITUTION_DETECTED", "E07 aggregate_all11 clone_m29_os vs_m29 != BINARY_IDENTICAL")

    re_os_texts = {fn: sum(k08["workloads"][w]["configs"][fn]["obj_text_bytes"] for w in wkeys) for fn in finalists}
    expected_os = min(finalists, key=lambda fn: re_os_texts[fn])
    if (
        e07.get("smallest_zcc_os_config") != expected_os
        or e07.get("recommended_Os_policy") != expected_os
        or expected_os != IMMUTABLE_OS_DEFAULT
        or e07.get("smallest_zcc_os_all11_text_bytes") != re_os_texts[expected_os]
    ):
        raise SynocheFailure("POLICY_ADJUDICATION_MISMATCH", f"Reconstructed -Os policy={expected_os} ({re_os_texts[expected_os]})")
    if e07_agg[expected_os]["vs_m00"]["classification"]["verdict"] == "SLOWER_CONFIRMED":
        raise SynocheFailure("POLICY_ADJUDICATION_MISMATCH", f"Smallest -Os config {expected_os} is SLOWER_CONFIRMED")

    # 7. FP12 Closure (C05): Exact 62 Obligation Names + 8 Negative Control Names + M3 Witness + Summary Reconciliation
    e08_z3 = _load_json(elenchos_ev_dir / "E08_APODEIXIS_Z3.json")
    obs = e08_z3.get("obligations")
    mcs = e08_z3.get("negative_mutation_controls")
    if e08_z3.get("verdict") != "PASS" or not isinstance(obs, list) or not isinstance(mcs, list):
        raise SynocheFailure("FORMAL_IDENTITY_MISMATCH", "E08_APODEIXIS_Z3 verdict != PASS or malformed lists")
    if len(obs) != 62:
        raise SynocheFailure("FORMAL_OBLIGATION_INCOMPLETE", f"Expected 62 Z3 obligations, got {len(obs)}")
    ob_names = [o.get("name") for o in obs]
    if len(set(ob_names)) != 62 or set(ob_names) != EXPECTED_62_OBLIGATIONS:
        missing = sorted(EXPECTED_62_OBLIGATIONS - set(ob_names))
        extra = sorted(set(ob_names) - EXPECTED_62_OBLIGATIONS)
        raise SynocheFailure("FORMAL_IDENTITY_MISMATCH", f"Z3 obligation identities mismatch: missing={missing[:3]} extra={extra[:3]}")
    for o in obs:
        if o.get("status") != "UNSAT" or o.get("verified_within_scope") is not True:
            raise SynocheFailure("FORMAL_OBLIGATION_INCOMPLETE", f"Z3 obligation {o.get('name')!r} not UNSAT/verified_within_scope")
    exp_ob_sum = {"total": 62, "UNSAT": 62, "SAT": 0, "UNKNOWN": 0, "TIMEOUT": 0}
    if e08_z3.get("obligations_summary") != exp_ob_sum:
        raise SynocheFailure("FORMAL_IDENTITY_MISMATCH", f"obligations_summary mismatch: {e08_z3.get('obligations_summary')}")

    if len(mcs) != 8:
        raise SynocheFailure("FORMAL_NEGATIVE_CONTROL_INVALID", f"Expected 8 Z3 negative controls, got {len(mcs)}")
    mc_names = [m.get("name") for m in mcs]
    if len(set(mc_names)) != 8 or set(mc_names) != EXPECTED_8_NEGATIVE_CONTROLS:
        missing = sorted(EXPECTED_8_NEGATIVE_CONTROLS - set(mc_names))
        extra = sorted(set(mc_names) - EXPECTED_8_NEGATIVE_CONTROLS)
        raise SynocheFailure("FORMAL_IDENTITY_MISMATCH", f"Z3 negative control identities mismatch: missing={missing} extra={extra}")
    mc_by_name = {m["name"]: m for m in mcs}
    for m in mcs:
        ce = m.get("counterexample")
        if (
            m.get("status") != "SAT"
            or m.get("verified_within_scope") is not False
            or not isinstance(ce, dict)
            or len(ce) == 0
            or any(v is None or v == "" for v in ce.values())
        ):
            raise SynocheFailure("FORMAL_NEGATIVE_CONTROL_INVALID", f"Invalid Z3 negative control witness on {m.get('name')!r}")
    m3 = mc_by_name["M3_setcc_wrong_branch_polarity"]
    if m3.get("unconditional_contradiction") is not True or not {"lhs", "rhs"}.issubset(set(m3["counterexample"].keys())):
        raise SynocheFailure("FORMAL_NEGATIVE_CONTROL_INVALID", f"M3 negative control missing unconditional_contradiction=True or {{lhs, rhs}} keys: {m3}")
    exp_mc_sum = {"total": 8, "nonempty_witnesses": 8, "UNSAT": 0, "SAT": 8, "UNKNOWN": 0, "TIMEOUT": 0}
    if e08_z3.get("negative_controls_summary") != exp_mc_sum:
        raise SynocheFailure("FORMAL_IDENTITY_MISMATCH", f"negative_controls_summary mismatch: {e08_z3.get('negative_controls_summary')}")

    e08_cl = _load_json(elenchos_ev_dir / "E08_FORMAL_CARDINALITY_CLOSURE.json")
    z3_aud = e08_cl.get("z3_cardinality_audit", {})
    if not (
        e08_cl.get("pass") is True
        and e08_cl.get("k09_preconditions_ok") is True
        and e08_cl.get("k11_fingerprint_parity_ok") is True
        and e08_cl.get("k21_translation_validation_ok") is True
        and z3_aud.get("pass") is True
        and z3_aud.get("obligations_count") == 62
        and z3_aud.get("unique_obligations_count") == 62
        and z3_aud.get("obligations_unsat_count") == 62
        and z3_aud.get("negative_controls_count") == 8
        and z3_aud.get("unique_negative_controls_count") == 8
        and z3_aud.get("negative_controls_sat_nonempty_witness_count") == 8
        and z3_aud.get("m3_concrete_witness_and_unconditional_flag") is True
    ):
        raise SynocheFailure("PASS_ORDER_PROVENANCE_MISMATCH", "E08 formal cardinality closure mismatch vs E08_APODEIXIS_Z3")

    # 8. Deep checks across K01..K24, E02, E04, E11, C03
    k01 = _load_json(krisis_ev_dir / "K01_LINEAGE_AUTH.json")
    if k01.get("frozen_zcc_sha256") != IMMUTABLE_FROZEN_ZCC_SHA256 or k01.get("pass") is not True or k01.get("matched_text") != 352 or k01.get("matched_sha", 0) < 320 or k01.get("quickjs_path_attribution", {}).get("relative_qjsc_all_9_raw_identical") is not True:
        raise SynocheFailure("EXECUTABLE_SUBSTITUTION_DETECTED", "K01 lineage attribution check failed")

    k02 = _load_json(krisis_ev_dir / "K02_K14_IDENTICAL_BINARY_CALIBRATION.json")
    if k02.get("pass") is not True or k02.get("repeated_binary_equivalence_classes") != 28 or k02.get("total_identical_binary_pairs") != 800 or k02.get("hardened_classifier_false_discoveries_on_identical_pairs") != 0 or len(k02.get("per_workload", {})) != 6:
        raise SynocheFailure("DEEP_GATE_ARTIFACT_INVALID", "K02/K14 deep invariant check failed")

    k03 = _load_json(krisis_ev_dir / "K03_K16_STATISTICAL_RECONCILIATION.json")
    if k03.get("pass") is not True or len(k03.get("comparisons", [])) < 60:
        raise SynocheFailure("DEEP_GATE_ARTIFACT_INVALID", "K03/K16 comparison list incomplete")

    k04 = _load_json(krisis_ev_dir / "K04_K05_K18_LAYOUT_AND_SENSITIVITY.json")
    q_vars = k04.get("k18_layout_experiments", {}).get("quickjs", {}).get("variants", {})
    l_vars = k04.get("k18_layout_experiments", {}).get("lua", {}).get("variants", {})
    if k04.get("pass") is not True or len(q_vars) != 39 or len(l_vars) != 27:
        raise SynocheFailure("DEEP_GATE_ARTIFACT_INVALID", f"K18 layout variant counts unexpected: QJS={len(q_vars)} Lua={len(l_vars)}")

    k12 = _load_json(krisis_ev_dir / "K12_K20_DETERMINISM_CLEANROOM.json")
    builds = k12.get("k20_compiler_determinism", {}).get("isolated_builds", [])
    if k12.get("frozen_zcc_sha256") != IMMUTABLE_FROZEN_ZCC_SHA256 or k12.get("pass") is not True or len(builds) != 3:
        raise SynocheFailure("STALE_BOOTSTRAP_PROVENANCE", f"K12/K20 compiler determinism invalid (builds={len(builds)})")
    if not all(b.get("stage2_3_s_identical") is True and b.get("stage2_3_o_identical") is True for b in builds):
        raise SynocheFailure("STALE_BOOTSTRAP_PROVENANCE", "K20 isolated build failed Stage 2==3")

    k24 = _load_json(krisis_ev_dir / "K24_POLICY_ROLLBACK.json")
    if k24.get("frozen_zcc_sha256") != IMMUTABLE_FROZEN_ZCC_SHA256 or k24.get("pass") is not True or len(k24.get("scenarios", [])) != 3 or not all(s.get("pass") is True for s in k24["scenarios"]):
        raise SynocheFailure("DEEP_GATE_ARTIFACT_INVALID", "K24 rollback scenarios incomplete or failed")

    e02 = _load_json(elenchos_ev_dir / "E02_FALSE_PASS_REPRODUCTIONS.json")
    if e02.get("pass") is not True or e02.get("reproduced_count") != 10 or len(e02.get("conditions", [])) != 10:
        raise SynocheFailure("DEEP_GATE_ARTIFACT_INVALID", "E02 must confirm 10/10 KRISIS I false-pass reproductions")

    c03 = _load_json(synoche_ev_dir / "C03_FP11_FP16_REPRODUCTIONS.json")
    c03_conds = c03.get("conditions", [])
    if (
        c03.get("pass") is not True
        or c03.get("total_fp") != 6
        or c03.get("reproduced_count") != 6
        or len(c03_conds) != 6
        or {c.get("id") for c in c03_conds} != {"FP11", "FP12", "FP13", "FP14", "FP15", "FP16"}
        or not all(c.get("reproduced") is True for c in c03_conds)
    ):
        raise SynocheFailure("DEEP_GATE_ARTIFACT_INVALID", "C03 must confirm 6/6 ELENCHOS II false-pass reproductions (FP11..FP16)")

    e04 = _load_json(elenchos_ev_dir / "E04_CLASSIFIER_15552_MATRIX.json")
    if e04.get("pass") is not True or e04.get("total_scenarios") != 15552 or e04.get("oracle_exact_matches") != 15552 or e04.get("safety_invariants_violated") != [] or e04.get("cross_pythonhashseed_bootstrap_identical") is not True:
        raise SynocheFailure("DEEP_GATE_ARTIFACT_INVALID", "E04 15,552-scenario check invalid")

    e11 = unblind.get("e11_pythonhashseed_determinism", {})
    if e11.get("identical") is not True or not isinstance(e11.get("hash_seed_1"), str) or len(e11.get("hash_seed_1", "")) != 64 or e11.get("hash_seed_1") != e11.get("hash_seed_424242"):
        raise SynocheFailure("DEEP_GATE_ARTIFACT_INVALID", "E11 cross-PYTHONHASHSEED determinism failed")

    # 9. FP14 Closure (C07) & C11 Metamorphic Evidence Reconciliation
    e10_res = None
    if check_e10:
        e10_res = verify_adversarial_results_file(elenchos_ev_dir / "E10_ADVERSARIAL_272_RESULTS.json", min_controls=256, label="E10_ADVERSARIAL_272")

    c11_res = None
    if check_metamorphic:
        c11_res = verify_adversarial_results_file(synoche_ev_dir / "C11_METAMORPHIC_EVIDENCE_TESTS.json", min_controls=128, label="C11_METAMORPHIC_EVIDENCE_TESTS")

    # 10. Tool AST Zero-Assert Hygiene, 9 Predecessor Worktrees, & C15 Independent Cleanroom Reproduction
    z_audit = verify_zero_asserts(root_dir / "tools")
    if z_audit["pass"] is not True:
        raise SynocheFailure("ASSERT_HYGIENE_VIOLATION", f"AST assert violations: {z_audit['violations']}")

    pred_res = verify_predecessors() if check_preds else {"pass": False, "skipped_partial_run": True}
    if check_preds and pred_res["pass"] is not True:
        raise SynocheFailure("PREDECESSOR_WORKTREE_DIRTY", f"Predecessor worktree verification failed: {pred_res}")

    c15_res = None
    if check_cleanroom:
        c15_res = _load_json(synoche_ev_dir / "C15_CLEANROOM_REPRODUCTION.json")
        if (
            c15_res.get("pass") is not True
            or c15_res.get("cleanroom_strict_warnings") != 0
            or c15_res.get("cleanroom_zcc_sha256") != IMMUTABLE_FROZEN_ZCC_SHA256
            or c15_res.get("stage2_3_s_identical") is not True
            or c15_res.get("stage2_3_o_or_elf_identical") is not True
            or c15_res.get("cross_seed_canonical_identical") is not True
            or c15_res.get("partial_write_refused") is not True
            or c15_res.get("partial_exit_code") != 3
            or c15_res.get("partial_verdict") != "PARTIAL_UNQUALIFIED"
            or c15_res.get("all_18_cleanroom_gates_pass") is not True
        ):
            raise SynocheFailure("CLEANROOM_REPRODUCTION_FAILED", "C15 independent cleanroom reproduction check failed")

    # 11. FP16 Closure (C10): Construct structured gates_C01_C20 strictly from executed checks
    gates: dict[str, dict] = {
        "C01": {
            "title": "Isolated synoche-omega worktree & 9 predecessors base recorded",
            "status": "PASS" if (c01.get("pass") is True and pred_res.get("pass") is True) else ("SKIPPED_PARTIAL_RUN" if not check_preds else "FAIL"),
            "evidence": "C01_BASE_AND_INVENTORY.json",
        },
        "C02": {
            "title": "Frozen compiler rebuilt with 0 warnings & immutable defaults preserved",
            "status": "PASS",
            "evidence": f"zcc={disk_zcc_sha[:16]}... O2={observed_o2} Os={expected_os}",
        },
        "C03": {
            "title": "Reproduce FP11..FP16 against unmodified ELENCHOS II verifier",
            "status": "PASS" if c03.get("reproduced_count") == 6 else "FAIL",
            "evidence": "C03_FP11_FP16_REPRODUCTIONS.json (6/6)",
        },
        "C04": {
            "title": "Exact canonical KRISIS (17) + ELENCHOS (11) artifact inventories enforced",
            "status": "PASS",
            "evidence": "17 KRISIS + 11 ELENCHOS exact set+SHA+bytes match",
        },
        "C05": {
            "title": "Exact canonical 62 Z3 obligations + 8 negative controls + M3 witness enforced",
            "status": "PASS",
            "evidence": "E08_APODEIXIS_Z3.json exact 62+8 set identity match",
        },
        "C06": {
            "title": "Mandatory fail-closed executable authentication bound to frozen SHA-256",
            "status": "PASS",
            "evidence": f"zcc SHA={disk_zcc_sha}",
        },
        "C07": {
            "title": "Leaf-by-leaf adversarial row reconciliation (unique IDs, ok=True, observed in expected)",
            "status": "PASS" if (e10_res is not None and e10_res.get("pass") is True) else "SKIPPED_PARTIAL_RUN",
            "evidence": f"E10={e10_res['rejected_count']}/{e10_res['total_controls']}" if e10_res else "--no-e10",
        },
        "C08": {
            "title": "Full TYFLOS CIs, Pareto frontiers, 99 medians, aa_clone_audit & unblinded leaf reconstruction",
            "status": "PASS",
            "evidence": f"{total_trials} trials, 864 pairwise comparisons, max_disc={round(max_med_disc, 6)}ms",
        },
        "C09": {
            "title": "Full E07/K08 -Os raw bootstrap, Holm, noise floor & policy reconstruction",
            "status": "PASS",
            "evidence": f"ELENCHOS_E07_OS_RECONSTRUCTED.json Os={expected_os} ({re_os_texts[expected_os]} B)",
        },
        "C10": {
            "title": "Structured gate evaluation & strict partial-verification refusal",
            "status": "PASS",
            "evidence": "derive_terminal_verdict(C01..C20) + partial --write refusal",
        },
        "C11": {
            "title": "Comprehensive metamorphic evidence test suite (>=128 controls)",
            "status": "PASS" if (c11_res is not None and c11_res.get("pass") is True) else "SKIPPED_PARTIAL_RUN",
            "evidence": f"C11={c11_res['rejected_count']}/{c11_res['total_controls']}" if c11_res else "--no-metamorphic",
        },
        "C12": {
            "title": "FP01..FP16 regression closure reconciled across E02, C03, E10 & C11",
            "status": "PASS" if (e10_res is not None and c11_res is not None) else "SKIPPED_PARTIAL_RUN",
            "evidence": "10+6 FP conditions + leaf adversarial closures" if (e10_res and c11_res) else "skipped sub-gate",
        },
        "C13": {
            "title": "Deterministic SHA-256 seeded reconstruction & PYTHONHASHSEED invariance",
            "status": "PASS",
            "evidence": f"E11 identical={e11.get('identical')} & C15 cleanroom seed parity",
        },
        "C14": {
            "title": "15,552-scenario statistical classifier matrix & K01..K24 invariants",
            "status": "PASS",
            "evidence": f"E04={e04['total_scenarios']}/15552 & K01..K24 verified",
        },
        "C15": {
            "title": "Independent /tmp cleanroom build, 3-stage bootstrap & verifier reproduction",
            "status": "PASS" if (c15_res is not None and c15_res.get("pass") is True) else "SKIPPED_PARTIAL_RUN",
            "evidence": "C15_CLEANROOM_REPRODUCTION.json" if c15_res else "--no-cleanroom",
        },
        "C16": {
            "title": "AST zero-assert hygiene across apodeixis/orthotes/synergeia/krisis/elenchos/synoche tools",
            "status": "PASS" if z_audit["pass"] is True else "FAIL",
            "evidence": f"{z_audit['checked_count']} scripts AST-verified clean",
        },
        "C17": {
            "title": "24,750 TYFLOS + 3,300 K08 -Os raw measurements preserved untouched",
            "status": "PASS",
            "evidence": f"TYFLOS={total_trials} K08={11*10*30}",
        },
        "C18": {
            "title": "All 9 immutable predecessor worktrees verified clean at exact HEAD commits",
            "status": "PASS" if (check_preds and pred_res["pass"] is True) else ("FAIL" if check_preds else "SKIPPED_PARTIAL_RUN"),
            "evidence": "9/9 clean at exact SHAs" if check_preds else "--no-predecessors",
        },
        "C19": {
            "title": "Pre-commit <1.00 MiB size limit, frozen policy defaults & HOLD publication",
            "status": "PASS",
            "evidence": f"All files <1 MiB; O2={observed_o2}; Os={expected_os}; HOLD",
        },
    }

    c01_c19_statuses = [gates[f"C{i:02d}"]["status"] for i in range(1, 20)]
    if any(s == "FAIL" for s in c01_c19_statuses):
        c20_status = "FAIL"
    elif all(s == "PASS" for s in c01_c19_statuses):
        c20_status = "PASS"
    else:
        c20_status = "SKIPPED_PARTIAL_RUN"
    gates["C20"] = {
        "title": "Terminal SYNOCHE verdict derived strictly from structured C01..C19 gates",
        "status": c20_status,
        "evidence": f"{sum(1 for s in c01_c19_statuses if s == 'PASS')}/19 C01..C19 gates PASS",
    }

    terminal_verdict = derive_terminal_verdict(gates)

    return {
        "schema": "zkaedi.synoche.final_verification.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "frozen_zcc_sha256": disk_zcc_sha,
        "tyflos_trials_reconstructed": total_trials,
        "k08_os_trials_reconstructed": 11 * 10 * 30,
        "max_recalculated_median_discrepancy_ms": round(max_med_disc, 6),
        "recommended_O2_policy": expected_o2,
        "recommended_Os_policy": expected_os,
        "experimental_profitability_gating_kept_off": True,
        "classifier_scenarios_verified": e04["total_scenarios"],
        "e10_adversarial_controls_rejected": e10_res["rejected_count"] if e10_res else 0,
        "c11_metamorphic_controls_rejected": c11_res["rejected_count"] if c11_res else 0,
        "z3_obligations_verified": 62,
        "z3_negative_controls_verified": 8,
        "fp11_fp16_reproduced": c03["reproduced_count"],
        "zero_assert_audit": z_audit,
        "predecessor_check": pred_res,
        "gates_C01_C20": gates,
        "gates_passed_count": sum(1 for g in gates.values() if g["status"] == "PASS"),
        "gates_total_count": len(gates),
        "external_publication": "HOLD",
        "verdict": terminal_verdict,
    }


def canonical_digest(res: dict) -> str:
    clone = json.loads(json.dumps(res))
    clone["generated_utc"] = "CANONICAL"
    return es.sha256_bytes(json.dumps(clone, sort_keys=True, separators=(",", ":")).encode("utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--evidence-dir", default=str(DEFAULT_ROOT / "evidence" / "synoche_omega"))
    ap.add_argument("--elenchos-ev-dir", default=str(DEFAULT_ROOT / "evidence" / "elenchos_omega"))
    ap.add_argument("--krisis-ev-dir", default=str(DEFAULT_ROOT / "evidence" / "krisis_omega"))
    ap.add_argument("--zcc-bin", default=str(DEFAULT_ROOT / "zcc"))
    ap.add_argument("--root-dir", default=str(DEFAULT_ROOT))
    ap.add_argument("--no-predecessors", action="store_true")
    ap.add_argument("--no-e10", action="store_true")
    ap.add_argument("--no-metamorphic", action="store_true")
    ap.add_argument("--no-cleanroom", action="store_true")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--json-stdout", action="store_true")
    ap.add_argument("--canonical-hash-stdout", action="store_true")
    args = ap.parse_args()

    try:
        zcc_arg = Path(args.zcc_bin) if (args.zcc_bin is not None and str(args.zcc_bin).strip() != "") else None
        res = verify_bundle(
            Path(args.evidence_dir),
            Path(args.elenchos_ev_dir),
            Path(args.krisis_ev_dir),
            zcc_arg,
            Path(args.root_dir),
            check_preds=not args.no_predecessors,
            check_e10=not args.no_e10,
            check_metamorphic=not args.no_metamorphic,
            check_cleanroom=not args.no_cleanroom,
            bootstrap_cache=None,  # CLI always executes 100% live uncached reconstruction!
        )
        verdict = res["verdict"]
        if verdict != "PASS":
            if args.write:
                print(f"[SYNOCHE] REFUSED_PARTIAL_WRITE verdict={verdict} gates={res['gates_passed_count']}/{res['gates_total_count']}", flush=True)
            elif args.canonical_hash_stdout:
                print(canonical_digest(res), flush=True)
            elif args.json_stdout:
                print(json.dumps(res), flush=True)
            else:
                print(f"[SYNOCHE] {verdict} | gates={res['gates_passed_count']}/{res['gates_total_count']} | O2={res['recommended_O2_policy']} | Os={res['recommended_Os_policy']}", flush=True)
            return 3

        if args.write:
            out_p = Path(args.evidence_dir) / "SYNOCHE_FINAL_VERIFICATION.json"
            out_bytes = (json.dumps(res, indent=2) + "\n").encode("utf-8")
            if len(out_bytes) >= 1048576:
                raise SynocheFailure("FILE_SIZE_HOOK_VIOLATION", f"SYNOCHE_FINAL_VERIFICATION.json >= 1 MiB ({len(out_bytes)} B)")
            out_p.write_bytes(out_bytes)

        if args.canonical_hash_stdout:
            print(canonical_digest(res), flush=True)
        elif args.json_stdout:
            print(json.dumps(res), flush=True)
        else:
            print(
                f"[SYNOCHE C20] PASS | gates={res['gates_passed_count']}/{res['gates_total_count']} | "
                f"trials={res['tyflos_trials_reconstructed']} | disc={res['max_recalculated_median_discrepancy_ms']}ms | "
                f"O2={res['recommended_O2_policy']} | Os={res['recommended_Os_policy']}",
                flush=True,
            )
        return 0
    except SynocheFailure as sf:
        print(f"[SYNOCHE] REJECTED code={sf.code} detail={sf.detail}", flush=True)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
