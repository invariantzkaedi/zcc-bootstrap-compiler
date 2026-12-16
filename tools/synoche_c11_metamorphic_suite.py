#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI ELENCHOS III / SYNOCHE OMEGA — Gates C11 & C12:
Comprehensive Metamorphic Evidence Test Suite (>=135 controls):
Tests contradictory leaf vs summary records, missing/empty collections,
partial-verification substitution, swapped Z3 obligation/control names, missing --zcc-bin,
tampered CIs / Pareto / 99 workload medians / aa_clone_audit / unblinded finalists / E07 -Os,
C15 cleanroom tampering, and full FP01..FP16 replays.
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path("/mnt/d/zcc-synoche-wt")
EV_SY = ROOT / "evidence" / "synoche_omega"
EV_EL = ROOT / "evidence" / "elenchos_omega"
EV_KR = ROOT / "evidence" / "krisis_omega"

sys.path.insert(0, str(ROOT / "tools"))
import elenchos_stats as es  # noqa: E402
import synoche_independent_verifier as siv  # noqa: E402


def warm_full_cache(kr_dir: Path) -> dict:
    """Warm SHA-keyed bootstrap cache for unmutated TYFLOS (5,184 calls) + K08 -Os (96 calls)."""
    cache = {}
    manifest = json.loads((kr_dir / "TYFLOS_BLIND_MANIFEST.json").read_text(encoding="utf-8"))
    blind_ids = manifest["blind_ids"]
    wkeys = sorted(manifest["workloads"].keys())
    sessions = [json.loads((kr_dir / f"TYFLOS_RAW_SESSION_{i}.json").read_text(encoding="utf-8")) for i in range(1, 6)]

    def add_pair(cand_s, ref_s, n_boot, skey):
        csig = hashlib.sha256((f"{skey}|{n_boot}|" + ",".join(f"{x:.6f}" for x in cand_s) + "|" + ",".join(f"{x:.6f}" for x in ref_s)).encode()).hexdigest()
        if csig not in cache:
            cache[csig] = es.separated_bootstrap_stats(cand_s, ref_s, n_resamples=n_boot, seed_key=skey)

    agg_by_sess = {
        bid: [[sum(s["workloads"][w]["samples_ms"][bid][t] for w in wkeys) for t in range(50)] for s in sessions]
        for bid in blind_ids
    }
    agg_pooled = {bid: [x for sl in agg_by_sess[bid] for x in sl] for bid in blind_ids}
    for bc in blind_ids:
        for br in blind_ids:
            if bc == br:
                continue
            add_pair(agg_pooled[bc], agg_pooled[br], 10000, f"pooled|all11_aggregate|{bc}|{br}")
            for si in range(5):
                add_pair(agg_by_sess[bc][si], agg_by_sess[br][si], 3000, f"sess{si}|all11_aggregate|{bc}|{br}")

    for w in wkeys:
        s_by_s = {b: [s["workloads"][w]["samples_ms"][b] for s in sessions] for b in blind_ids}
        s_pool = {b: [x for lst in s_by_s[b] for x in lst] for b in blind_ids}
        for bc in blind_ids:
            for br in blind_ids:
                if bc == br:
                    continue
                add_pair(s_pool[bc], s_pool[br], 10000, f"pooled|{w}|{bc}|{br}")
                for si in range(5):
                    add_pair(s_by_s[bc][si], s_by_s[br][si], 3000, f"sess{si}|{w}|{bc}|{br}")

    # K08 -Os
    k08 = json.loads((kr_dir / "K08_OS_FULL11_QUALIFICATION.json").read_text(encoding="utf-8"))
    cand_list = [f"m{m:02d}" for m in (9, 15, 25, 29, 31)] + ["clone_m00_os", "clone_m29_os"]
    for w in wkeys:
        k_cfgs = k08["workloads"][w]["configs"]
        for cn in cand_list:
            add_pair(k_cfgs[cn]["samples_ms"], k_cfgs["m00"]["samples_ms"], 10000, f"os|{w}|{cn}|m00")
        add_pair(k_cfgs["clone_m29_os"]["samples_ms"], k_cfgs["m29"]["samples_ms"], 10000, f"os|{w}|clone_m29_os|m29")
    all_cn = ["m00", "m09", "m15", "m25", "m29", "m31", "clone_m00_os", "clone_m29_os", "gcc_Os", "clang_Os"]
    os_agg = {cn: [sum(k08["workloads"][w]["configs"][cn]["samples_ms"][t] for w in wkeys) for t in range(30)] for cn in all_cn}
    for cn in cand_list:
        add_pair(os_agg[cn], os_agg["m00"], 10000, f"os|all11|{cn}|m00")
    add_pair(os_agg["clone_m29_os"], os_agg["m29"], 10000, "os|all11|clone_m29_os|m29")
    return cache


def reseal_blind(el_dir: Path, sealed_obj: dict) -> None:
    p = el_dir / "ELENCHOS_TYFLOS_BLIND_SEALED.json"
    raw = (json.dumps(sealed_obj, separators=(",", ":")) + "\n").encode("utf-8")
    p.write_bytes(raw)
    sha = es.sha256_bytes(raw)
    sp = el_dir / "ELENCHOS_TYFLOS_BLIND_SEAL.sha256"
    srec = json.loads(sp.read_text(encoding="utf-8"))
    srec["blind_analysis_sha256"] = sha
    srec["size_bytes"] = len(raw)
    sp.write_text(json.dumps(srec, indent=2) + "\n", encoding="utf-8")
    up = el_dir / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json"
    unb = json.loads(up.read_text(encoding="utf-8"))
    unb["blind_analysis_sha256_verified"] = sha
    up.write_text(json.dumps(unb, indent=2) + "\n", encoding="utf-8")


def sync_c01_hashes(sy_dir: Path, el_dir: Path, kr_dir: Path) -> None:
    """Update E01 first, then C01 hashes so statistical/contradiction mutations isolate the exact target check instead of tripping C04."""
    e01_p = el_dir / "E01_BASE_AND_PRESERVED_INPUTS.json"
    e01 = json.loads(e01_p.read_text(encoding="utf-8"))
    for fn, meta in e01["preserved_krisis_artifacts"].items():
        fp = kr_dir / fn
        if fp.is_file():
            meta["sha256"] = es.sha256_file(fp)
            meta["bytes"] = fp.stat().st_size
    e01_p.write_text(json.dumps(e01, indent=2) + "\n", encoding="utf-8")

    c01_p = sy_dir / "C01_BASE_AND_INVENTORY.json"
    c01 = json.loads(c01_p.read_text(encoding="utf-8"))
    for fn, meta in c01["preserved_elenchos_artifacts"].items():
        fp = el_dir / fn
        if fp.is_file():
            meta["sha256"] = es.sha256_file(fp)
            meta["bytes"] = fp.stat().st_size
    for fn, meta in c01["preserved_krisis_artifacts"].items():
        fp = kr_dir / fn
        if fp.is_file():
            meta["sha256"] = es.sha256_file(fp)
            meta["bytes"] = fp.stat().st_size
    c01_p.write_text(json.dumps(c01, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    print("[SYNOCHE C11] Starting comprehensive metamorphic evidence test suite...", flush=True)
    tmp_root = Path("/tmp/synoche_meta")
    if tmp_root.exists():
        shutil.rmtree(tmp_root)
    tmp_root.mkdir(parents=True, exist_ok=True)

    controls = []
    bcache = None

    try:
        print("[SYNOCHE C11] Warming unified SHA-keyed bootstrap cache...", flush=True)
        bcache = warm_full_cache(EV_KR)
        print(f"[SYNOCHE C11] Warmed {len(bcache)} bootstrap entries.", flush=True)

        # Build clean sandbox copy of repo evidence + tools
        base_case = tmp_root / "clean_base"
        shutil.copytree(EV_SY, base_case / "evidence" / "synoche_omega")
        shutil.copytree(EV_EL, base_case / "evidence" / "elenchos_omega")
        shutil.copytree(EV_KR, base_case / "evidence" / "krisis_omega")
        shutil.copytree(ROOT / "tools", base_case / "tools")
        zcc_copy = base_case / "zcc"
        shutil.copy2(ROOT / "zcc", zcc_copy)

        # Remove FINAL verification if present, synthesize local sandbox C15/C11 stubs for isolated testing
        fv = base_case / "evidence" / "synoche_omega" / "SYNOCHE_FINAL_VERIFICATION.json"
        if fv.exists():
            fv.unlink()
        (base_case / "evidence" / "synoche_omega" / "C15_CLEANROOM_REPRODUCTION.json").write_text(json.dumps({
            "schema": "zkaedi.synoche.c15_cleanroom.stub",
            "pass": True,
            "cleanroom_strict_warnings": 0,
            "cleanroom_zcc_sha256": siv.IMMUTABLE_FROZEN_ZCC_SHA256,
            "stage2_3_s_identical": True,
            "stage2_3_o_or_elf_identical": True,
            "cross_seed_canonical_identical": True,
            "partial_write_refused": True,
            "partial_exit_code": 3,
            "partial_verdict": "PARTIAL_UNQUALIFIED",
            "all_18_cleanroom_gates_pass": True,
        }, indent=2) + "\n", encoding="utf-8")
        dummy_meta = [{"id": f"M_{i:03d}", "expected": ["REJ"], "observed": "REJ", "ok": True} for i in range(128)]
        (base_case / "evidence" / "synoche_omega" / "C11_METAMORPHIC_EVIDENCE_TESTS.json").write_text(json.dumps({
            "pass": True, "total_controls": 128, "rejected_count": 128, "failed_controls": [], "controls": dummy_meta,
        }, separators=(",", ":")) + "\n", encoding="utf-8")

        def run_case(cid: str, expected_codes: list[str], mut_fn, sync_hashes: bool = True, check_cleanroom: bool = False, check_meta: bool = False, custom_zcc=None):
            wdir = tmp_root / "work"
            if wdir.exists():
                shutil.rmtree(wdir)
            shutil.copytree(base_case, wdir)
            sy = wdir / "evidence" / "synoche_omega"
            el = wdir / "evidence" / "elenchos_omega"
            kr = wdir / "evidence" / "krisis_omega"
            zbin = (wdir / "zcc") if custom_zcc is None else custom_zcc
            mut_fn(wdir, sy, el, kr)
            if sync_hashes:
                sync_c01_hashes(sy, el, kr)
            try:
                res = siv.verify_bundle(
                    sy, el, kr, zbin, wdir,
                    check_preds=False, check_e10=True,
                    check_metamorphic=check_meta, check_cleanroom=check_cleanroom,
                    bootstrap_cache=bcache,
                )
                obs = f"FALSE_PASS:{res.get('verdict')}"
            except siv.SynocheFailure as sf:
                obs = sf.code
            ok = obs in expected_codes
            controls.append({"id": cid, "expected": expected_codes, "observed": obs, "ok": ok})

        # Positive control: clean sandbox bundle passes 20/20!
        wpos = tmp_root / "work_pos"
        shutil.copytree(base_case, wpos)
        pos_res = siv.verify_bundle(
            wpos / "evidence" / "synoche_omega",
            wpos / "evidence" / "elenchos_omega",
            wpos / "evidence" / "krisis_omega",
            wpos / "zcc", wpos,
            check_preds=False, check_e10=True, check_metamorphic=True, check_cleanroom=True, bootstrap_cache=bcache,
        )
        if pos_res.get("gates_C01_C20", {}).get("C18", {}).get("status") != "SKIPPED_PARTIAL_RUN" or pos_res.get("verdict") != "PARTIAL_UNQUALIFIED":
            raise RuntimeError(f"Expected positive partial control in --no-preds sandbox, got {pos_res.get('verdict')}")
        print("[SYNOCHE C11] Positive sandbox control verified (partial flags => PARTIAL_UNQUALIFIED, 0 FAIL).", flush=True)

        # ================= CATEGORY A: FP11..FP16 Closure Regressions (24 controls) =================
        run_case("A01_fp11_empty_e01_inventory", ["INVENTORY_MISMATCH"], lambda w, s, e, k: (e / "E01_BASE_AND_PRESERVED_INPUTS.json").write_text(json.dumps({**json.loads((e / "E01_BASE_AND_PRESERVED_INPUTS.json").read_text()), "preserved_krisis_artifacts": {}}) + "\n"), sync_hashes=False)
        run_case("A02_fp11_drop_1_krisis_from_e01", ["INVENTORY_MISMATCH"], lambda w, s, e, k: (e / "E01_BASE_AND_PRESERVED_INPUTS.json").write_text(json.dumps({**json.loads((e / "E01_BASE_AND_PRESERVED_INPUTS.json").read_text()), "preserved_krisis_artifacts": {kk: vv for kk, vv in json.loads((e / "E01_BASE_AND_PRESERVED_INPUTS.json").read_text())["preserved_krisis_artifacts"].items() if kk != "TYFLOS_RAW_SESSION_5.json"}}) + "\n"), sync_hashes=False)
        run_case("A03_fp11_empty_c01_krisis", ["INVENTORY_MISMATCH"], lambda w, s, e, k: (s / "C01_BASE_AND_INVENTORY.json").write_text(json.dumps({**json.loads((s / "C01_BASE_AND_INVENTORY.json").read_text()), "preserved_krisis_artifacts": {}}) + "\n"), sync_hashes=False)
        run_case("A04_fp11_drop_1_elenchos_from_c01", ["INVENTORY_MISMATCH"], lambda w, s, e, k: (s / "C01_BASE_AND_INVENTORY.json").write_text(json.dumps({**json.loads((s / "C01_BASE_AND_INVENTORY.json").read_text()), "preserved_elenchos_artifacts": {kk: vv for kk, vv in json.loads((s / "C01_BASE_AND_INVENTORY.json").read_text())["preserved_elenchos_artifacts"].items() if kk != "E08_APODEIXIS_Z3.json"}}) + "\n"), sync_hashes=False)
        run_case("A05_fp11_extra_key_in_c01_elenchos", ["INVENTORY_MISMATCH"], lambda w, s, e, k: (s / "C01_BASE_AND_INVENTORY.json").write_text(json.dumps({**json.loads((s / "C01_BASE_AND_INVENTORY.json").read_text()), "preserved_elenchos_artifacts": {**json.loads((s / "C01_BASE_AND_INVENTORY.json").read_text())["preserved_elenchos_artifacts"], "BOGUS.json": {"sha256": "0"*64, "bytes": 1}}}) + "\n"), sync_hashes=False)
        run_case("A06_fp11_sha_mismatch_elenchos", ["CHECKSUM_MISMATCH"], lambda w, s, e, k: (s / "C01_BASE_AND_INVENTORY.json").write_text(json.dumps({**json.loads((s / "C01_BASE_AND_INVENTORY.json").read_text()), "preserved_elenchos_artifacts": {**json.loads((s / "C01_BASE_AND_INVENTORY.json").read_text())["preserved_elenchos_artifacts"], "E04_CLASSIFIER_15552_MATRIX.json": {"sha256": "f"*64, "bytes": 10}}}) + "\n"), sync_hashes=False)

        def m_swap_ob_name(w, s, e, k):
            d = json.loads((e / "E08_APODEIXIS_Z3.json").read_text())
            d["obligations"][0]["name"] = "FAKE_OB_00"
            (e / "E08_APODEIXIS_Z3.json").write_text(json.dumps(d) + "\n")

        def m_swap_all_ob_names(w, s, e, k):
            d = json.loads((e / "E08_APODEIXIS_Z3.json").read_text())
            for idx, o in enumerate(d["obligations"]):
                o["name"] = f"FAKE_OB_{idx}"
            (e / "E08_APODEIXIS_Z3.json").write_text(json.dumps(d) + "\n")

        def m_swap_mc_name(w, s, e, k):
            d = json.loads((e / "E08_APODEIXIS_Z3.json").read_text())
            d["negative_mutation_controls"][0]["name"] = "FAKE_MC_1"
            (e / "E08_APODEIXIS_Z3.json").write_text(json.dumps(d) + "\n")

        def m_m3_no_uncond(w, s, e, k):
            d = json.loads((e / "E08_APODEIXIS_Z3.json").read_text())
            d["negative_mutation_controls"][2]["unconditional_contradiction"] = False
            (e / "E08_APODEIXIS_Z3.json").write_text(json.dumps(d) + "\n")

        def m_m3_drop_lhs(w, s, e, k):
            d = json.loads((e / "E08_APODEIXIS_Z3.json").read_text())
            d["negative_mutation_controls"][2]["counterexample"] = {"rhs": "0x0"}
            (e / "E08_APODEIXIS_Z3.json").write_text(json.dumps(d) + "\n")

        def m_m3_drop_rhs(w, s, e, k):
            d = json.loads((e / "E08_APODEIXIS_Z3.json").read_text())
            d["negative_mutation_controls"][2]["counterexample"] = {"lhs": "0x0"}
            (e / "E08_APODEIXIS_Z3.json").write_text(json.dumps(d) + "\n")

        def m_ob_summary_sat(w, s, e, k):
            d = json.loads((e / "E08_APODEIXIS_Z3.json").read_text())
            d["obligations_summary"]["SAT"] = 1
            (e / "E08_APODEIXIS_Z3.json").write_text(json.dumps(d) + "\n")

        def m_mc_summary_wrong(w, s, e, k):
            d = json.loads((e / "E08_APODEIXIS_Z3.json").read_text())
            d["negative_controls_summary"]["SAT"] = 7
            (e / "E08_APODEIXIS_Z3.json").write_text(json.dumps(d) + "\n")

        run_case("A07_fp12_swap_1_ob_name", ["FORMAL_IDENTITY_MISMATCH"], m_swap_ob_name)
        run_case("A08_fp12_swap_all_62_ob_names", ["FORMAL_IDENTITY_MISMATCH"], m_swap_all_ob_names)
        run_case("A09_fp12_swap_mc_name", ["FORMAL_IDENTITY_MISMATCH"], m_swap_mc_name)
        run_case("A10_fp12_m3_unconditional_false", ["FORMAL_NEGATIVE_CONTROL_INVALID"], m_m3_no_uncond)
        run_case("A11_fp12_m3_missing_lhs", ["FORMAL_NEGATIVE_CONTROL_INVALID"], m_m3_drop_lhs)
        run_case("A12_fp12_m3_missing_rhs", ["FORMAL_NEGATIVE_CONTROL_INVALID"], m_m3_drop_rhs)
        run_case("A13_fp12_ob_summary_mismatch", ["FORMAL_IDENTITY_MISMATCH"], m_ob_summary_sat)
        run_case("A14_fp12_mc_summary_mismatch", ["FORMAL_IDENTITY_MISMATCH"], m_mc_summary_wrong)

        # FP13
        run_case("A15_fp13_zcc_none", ["COMPILER_IDENTITY_MISSING"], lambda w, s, e, k: None, custom_zcc=Path("/nonexistent/zcc_bin"))
        run_case("A16_fp13_zcc_empty_file", ["COMPILER_IDENTITY_MISMATCH"], lambda w, s, e, k: (w / "zcc").write_bytes(b"#!/bin/sh\necho bad\n"))
        run_case("A17_fp13_zcc_dir_not_file", ["COMPILER_IDENTITY_MISSING"], lambda w, s, e, k: None, custom_zcc=tmp_root)
        # Test empty CLI --zcc-bin "" subprocess
        p13_cli = subprocess.run(
            ["/home/ZKAEDI/.venv/bin/python", "-O", "-B", str(ROOT / "tools" / "synoche_independent_verifier.py"),
             "--evidence-dir", str(base_case / "evidence" / "synoche_omega"),
             "--elenchos-ev-dir", str(base_case / "evidence" / "elenchos_omega"),
             "--krisis-ev-dir", str(base_case / "evidence" / "krisis_omega"),
             "--root-dir", str(base_case), "--zcc-bin", ""],
            capture_output=True, text=True, timeout=60,
        )
        controls.append({
            "id": "A18_fp13_cli_empty_zcc_bin",
            "expected": ["RC2_COMPILER_IDENTITY_MISSING"],
            "observed": f"RC{p13_cli.returncode}_" + (p13_cli.stdout.strip().split("code=")[-1].split()[0] if "code=" in p13_cli.stdout else p13_cli.stdout.strip()),
            "ok": (p13_cli.returncode == 2 and "COMPILER_IDENTITY_MISSING" in p13_cli.stdout),
        })

        # FP14
        def m_e10_leaf_false(w, s, e, k):
            d = json.loads((e / "E10_ADVERSARIAL_272_RESULTS.json").read_text())
            d["controls"][0]["ok"] = False
            d["controls"][0]["observed"] = "FALSE_PASS"
            (e / "E10_ADVERSARIAL_272_RESULTS.json").write_text(json.dumps(d) + "\n")

        def m_e10_dup_id(w, s, e, k):
            d = json.loads((e / "E10_ADVERSARIAL_272_RESULTS.json").read_text())
            d["controls"][1]["id"] = d["controls"][0]["id"]
            (e / "E10_ADVERSARIAL_272_RESULTS.json").write_text(json.dumps(d) + "\n")

        def m_e10_failed_nonempty(w, s, e, k):
            d = json.loads((e / "E10_ADVERSARIAL_272_RESULTS.json").read_text())
            d["failed_controls"] = [d["controls"][0]]
            (e / "E10_ADVERSARIAL_272_RESULTS.json").write_text(json.dumps(d) + "\n")

        def m_c11_leaf_false(w, s, e, k):
            p = s / "C11_METAMORPHIC_EVIDENCE_TESTS.json"
            d = json.loads(p.read_text())
            d["controls"][5]["ok"] = False
            p.write_text(json.dumps(d) + "\n")

        def m_c11_bool_coercion(w, s, e, k):
            d = json.loads((e / "E10_ADVERSARIAL_272_RESULTS.json").read_text())
            d["controls"][0] = {"id": "BOOL_COERCE", "expected": [1], "observed": True, "ok": True}
            (e / "E10_ADVERSARIAL_272_RESULTS.json").write_text(json.dumps(d) + "\n")

        run_case("A19_fp14_e10_leaf_ok_false", ["ADVERSARIAL_ROW_CONTRADICTION"], m_e10_leaf_false)
        run_case("A20_fp14_e10_dup_control_id", ["ADVERSARIAL_ROW_CONTRADICTION"], m_e10_dup_id)
        run_case("A21_fp14_e10_nonempty_failed", ["ADVERSARIAL_ROW_CONTRADICTION"], m_e10_failed_nonempty)
        run_case("A22_fp14_c11_leaf_ok_false", ["ADVERSARIAL_ROW_CONTRADICTION"], m_c11_leaf_false, check_meta=True)
        run_case("A22b_fp14_bool_not_int_1", ["ADVERSARIAL_ROW_CONTRADICTION"], m_c11_bool_coercion)

        # FP16 CLI partial-verification substitution & --write refusal
        for flag_id, flags in (
            ("A23_fp16_partial_no_preds_write", ["--no-predecessors", "--write"]),
            ("A24_fp16_partial_no_e10_write", ["--no-predecessors", "--no-e10", "--write"]),
            ("A25_fp16_partial_no_meta_no_clean_write", ["--no-predecessors", "--no-metamorphic", "--no-cleanroom", "--write"]),
        ):
            print(f"[SYNOCHE C11] Running live CLI test {flag_id} {flags}...", flush=True)
            fp_dir = tmp_root / f"cli_{flag_id}"
            shutil.copytree(base_case, fp_dir)
            out_fv = fp_dir / "evidence" / "synoche_omega" / "SYNOCHE_FINAL_VERIFICATION.json"
            if out_fv.exists():
                out_fv.unlink()
            pr = subprocess.run(
                ["/home/ZKAEDI/.venv/bin/python", "-O", "-B", str(ROOT / "tools" / "synoche_independent_verifier.py"),
                 "--evidence-dir", str(fp_dir / "evidence" / "synoche_omega"),
                 "--elenchos-ev-dir", str(fp_dir / "evidence" / "elenchos_omega"),
                 "--krisis-ev-dir", str(fp_dir / "evidence" / "krisis_omega"),
                 "--root-dir", str(fp_dir), "--zcc-bin", str(fp_dir / "zcc")] + flags,
                capture_output=True, text=True, timeout=600,
            )
            ok = (pr.returncode == 3 and "REFUSED_PARTIAL_WRITE" in pr.stdout and not out_fv.exists())
            controls.append({
                "id": flag_id,
                "expected": ["RC3_REFUSED_PARTIAL_WRITE"],
                "observed": ("RC3_REFUSED_PARTIAL_WRITE" if ok else f"RC{pr.returncode}_wrote={out_fv.exists()}"),
                "ok": ok,
            })
            print(f"[SYNOCHE C11] {flag_id} ok={ok} (rc={pr.returncode})", flush=True)
        print(f"[SYNOCHE C11] Category A done ({len(controls)} controls).", flush=True)

        # ================= CATEGORY B: Contradictory Leaf vs Summary Records (34 controls) =================
        for fn_idx, fn in enumerate(("m09", "m15", "m25", "m29", "m31")):
            def _make_m00_agg(fn_name=fn):
                def _m(w, s, e, k):
                    u = json.loads((e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").read_text())
                    u["finalists_vs_m00"][fn_name]["aggregate_verdict"]["verdict"] = "FASTER_CONFIRMED" if u["finalists_vs_m00"][fn_name]["aggregate_verdict"]["verdict"] != "FASTER_CONFIRMED" else "STATISTICALLY_INCONCLUSIVE"
                    (e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").write_text(json.dumps(u) + "\n")
                return _m
            run_case(f"B{fn_idx+1:02d}_unblind_m00_{fn}_agg_verdict", ["UNBLIND_CONTRADICTION"], _make_m00_agg())

            def _make_m00_wk(fn_name=fn):
                def _m(w, s, e, k):
                    u = json.loads((e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").read_text())
                    u["finalists_vs_m00"][fn_name]["per_workload"]["zlib_1_3_1"]["verdict"] = "SLOWER_CONFIRMED"
                    (e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").write_text(json.dumps(u) + "\n")
                return _m
            run_case(f"B{fn_idx+6:02d}_unblind_m00_{fn}_wk_verdict", ["UNBLIND_CONTRADICTION"], _make_m00_wk())

        for fn_idx, fn in enumerate(("m00", "m09", "m15", "m29", "m31")):
            def _make_m25_agg(fn_name=fn):
                def _m(w, s, e, k):
                    u = json.loads((e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").read_text())
                    u["finalists_vs_m25"][fn_name]["aggregate_verdict"]["verdict"] = "FASTER_CONFIRMED"
                    (e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").write_text(json.dumps(u) + "\n")
                return _m
            run_case(f"B{fn_idx+11:02d}_unblind_m25_{fn}_agg_verdict", ["UNBLIND_CONTRADICTION"], _make_m25_agg())

            def _make_m25_holm(fn_name=fn):
                def _m(w, s, e, k):
                    u = json.loads((e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").read_text())
                    u["finalists_vs_m25"][fn_name]["per_workload"]["lua_5_4_6"]["p_holm_diff_med"] = 0.0001
                    (e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").write_text(json.dumps(u) + "\n")
                return _m
            run_case(f"B{fn_idx+16:02d}_unblind_m25_{fn}_wk_holm", ["UNBLIND_CONTRADICTION"], _make_m25_holm())

        def m_drop_m31_m25(w, s, e, k):
            u = json.loads((e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").read_text())
            del u["finalists_vs_m25"]["m31"]
            (e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").write_text(json.dumps(u) + "\n")

        def m_m00_drop_wk(w, s, e, k):
            u = json.loads((e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").read_text())
            del u["finalists_vs_m00"]["m25"]["per_workload"]["cpu_matmul"]
            (e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").write_text(json.dumps(u) + "\n")

        def m_m00_pooled_ci(w, s, e, k):
            u = json.loads((e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").read_text())
            u["finalists_vs_m00"]["m25"]["aggregate_pooled"]["paired_median_diff"]["ci95_low_ms"] += 1.0
            (e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").write_text(json.dumps(u) + "\n")

        def m_m25_wk_sess_dir(w, s, e, k):
            u = json.loads((e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").read_text())
            u["finalists_vs_m25"]["m09"]["per_workload"]["cpu_sieve"]["session_directions"][0] = "FASTER"
            (e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").write_text(json.dumps(u) + "\n")

        run_case("B21_unblind_drop_finalist_m31", ["UNBLIND_CONTRADICTION"], m_drop_m31_m25)
        run_case("B22_unblind_drop_workload_cpu_matmul", ["UNBLIND_CONTRADICTION"], m_m00_drop_wk)
        run_case("B23_unblind_leaf_pooled_ci_mismatch", ["UNBLIND_CONTRADICTION"], m_m00_pooled_ci)
        run_case("B24_unblind_wk_session_dir_mismatch", ["UNBLIND_CONTRADICTION"], m_m25_wk_sess_dir)

        # aa_clone_audit & Pareto & O2 policy & E08 closure & E04
        def m_aa_empty(w, s, e, k):
            u = json.loads((e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").read_text())
            u["aa_clone_audit"] = []
            (e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").write_text(json.dumps(u) + "\n")

        def m_aa_drop_1_clone(w, s, e, k):
            u = json.loads((e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").read_text())
            u["aa_clone_audit"] = u["aa_clone_audit"][:2]
            (e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").write_text(json.dumps(u) + "\n")

        def m_aa_swap_source(w, s, e, k):
            u = json.loads((e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").read_text())
            u["aa_clone_audit"][0]["source"] = "m25"
            (e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").write_text(json.dumps(u) + "\n")

        def m_aa_empty_wk(w, s, e, k):
            u = json.loads((e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").read_text())
            u["aa_clone_audit"][1]["per_workload"] = {}
            (e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").write_text(json.dumps(u) + "\n")

        def m_aa_wk_inconclusive(w, s, e, k):
            u = json.loads((e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").read_text())
            u["aa_clone_audit"][2]["per_workload"]["cjson_1_7_18"]["verdict"] = "STATISTICALLY_INCONCLUSIVE"
            (e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").write_text(json.dumps(u) + "\n")

        def m_aa_sym_pct_tamper(w, s, e, k):
            u = json.loads((e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").read_text())
            u["aa_clone_audit"][0]["aggregate_sym_abs_pct"] += 0.5
            (e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").write_text(json.dumps(u) + "\n")

        def m_rev_pareto_empty(w, s, e, k):
            u = json.loads((e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").read_text())
            u["revealed_pareto_frontiers"]["runtime_vs_size"] = []
            (e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").write_text(json.dumps(u) + "\n")

        def m_o2_policy_tamper(w, s, e, k):
            u = json.loads((e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").read_text())
            u["k00_policy_adjudication_O2"]["recommended_O2_policy"] = "m31"
            (e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").write_text(json.dumps(u) + "\n")

        def m_e08_cl_contradict(w, s, e, k):
            d = json.loads((e / "E08_FORMAL_CARDINALITY_CLOSURE.json").read_text())
            d["z3_cardinality_audit"]["obligations_unsat_count"] = 61
            (e / "E08_FORMAL_CARDINALITY_CLOSURE.json").write_text(json.dumps(d) + "\n")

        def m_e04_fail(w, s, e, k):
            d = json.loads((e / "E04_CLASSIFIER_15552_MATRIX.json").read_text())
            d["total_scenarios"] = 15551
            (e / "E04_CLASSIFIER_15552_MATRIX.json").write_text(json.dumps(d) + "\n")

        run_case("B25_aa_clone_audit_empty", ["UNBLIND_CONTRADICTION"], m_aa_empty)
        run_case("B26_aa_clone_audit_drop_clone", ["UNBLIND_CONTRADICTION"], m_aa_drop_1_clone)
        run_case("B27_aa_clone_audit_wrong_source", ["UNBLIND_CONTRADICTION"], m_aa_swap_source)
        run_case("B28_aa_clone_audit_empty_wk", ["UNBLIND_CONTRADICTION"], m_aa_empty_wk)
        run_case("B29_aa_clone_audit_wk_verdict", ["UNBLIND_CONTRADICTION"], m_aa_wk_inconclusive)
        run_case("B30_aa_clone_audit_sym_pct", ["UNBLIND_CONTRADICTION"], m_aa_sym_pct_tamper)
        run_case("B31_revealed_pareto_empty", ["UNBLIND_CONTRADICTION"], m_rev_pareto_empty)
        run_case("B32_o2_policy_override_m31", ["POLICY_ADJUDICATION_MISMATCH"], m_o2_policy_tamper)
        run_case("B33_e08_closure_contradiction", ["PASS_ORDER_PROVENANCE_MISMATCH"], m_e08_cl_contradict)
        run_case("B34_e04_matrix_count_mismatch", ["DEEP_GATE_ARTIFACT_INVALID"], m_e04_fail)
        print(f"[SYNOCHE C11] Category B done ({len(controls)} controls).", flush=True)

        # ================= CATEGORY C: Complete Statistical & Pareto Reconstruction Tampering (40 controls) =================
        def sealed_pair_mut(idx_list_key, pair_i, mut_pair_fn):
            def _m(w, s, e, k):
                sd = json.loads((e / "ELENCHOS_TYFLOS_BLIND_SEALED.json").read_text())
                p = sd[idx_list_key][pair_i] if idx_list_key == "pairwise_all11_aggregate" else sd[idx_list_key]["lua_5_4_6"][pair_i]
                mut_pair_fn(p)
                reseal_blind(e, sd)
            return _m

        pair_fields = [
            ("C01_agg_pm_ci_low", "pairwise_all11_aggregate", 1, lambda p: p["pooled"]["paired_median_diff"].__setitem__("ci95_low_ms", p["pooled"]["paired_median_diff"]["ci95_low_ms"] - 2.0)),
            ("C02_agg_pm_ci_high", "pairwise_all11_aggregate", 1, lambda p: p["pooled"]["paired_median_diff"].__setitem__("ci95_high_ms", p["pooled"]["paired_median_diff"]["ci95_high_ms"] + 2.0)),
            ("C03_agg_pm_pct_ref", "pairwise_all11_aggregate", 1, lambda p: p["pooled"]["paired_median_diff"].__setitem__("pct_of_ref", p["pooled"]["paired_median_diff"]["pct_of_ref"] + 1.5)),
            ("C04_agg_pm_ci_excl", "pairwise_all11_aggregate", 1, lambda p: p["pooled"]["paired_median_diff"].__setitem__("ci_excludes_zero", not p["pooled"]["paired_median_diff"]["ci_excludes_zero"])),
            ("C05_agg_dm_ci_low", "pairwise_all11_aggregate", 2, lambda p: p["pooled"]["diff_of_medians"].__setitem__("ci95_low_ms", p["pooled"]["diff_of_medians"]["ci95_low_ms"] - 3.0)),
            ("C06_agg_dm_ci_high", "pairwise_all11_aggregate", 2, lambda p: p["pooled"]["diff_of_medians"].__setitem__("ci95_high_ms", p["pooled"]["diff_of_medians"]["ci95_high_ms"] + 3.0)),
            ("C07_agg_dm_pct_ref", "pairwise_all11_aggregate", 2, lambda p: p["pooled"]["diff_of_medians"].__setitem__("pct_of_ref", p["pooled"]["diff_of_medians"]["pct_of_ref"] - 1.5)),
            ("C08_agg_dm_ci_excl", "pairwise_all11_aggregate", 2, lambda p: p["pooled"]["diff_of_medians"].__setitem__("ci_excludes_zero", not p["pooled"]["diff_of_medians"]["ci_excludes_zero"])),
            ("C09_agg_cand_median", "pairwise_all11_aggregate", 3, lambda p: p["pooled"].__setitem__("cand_median_ms", p["pooled"]["cand_median_ms"] + 1.0)),
            ("C10_agg_ref_median", "pairwise_all11_aggregate", 3, lambda p: p["pooled"].__setitem__("ref_median_ms", p["pooled"]["ref_median_ms"] - 1.0)),
            ("C11_agg_sym_abs_pct", "pairwise_all11_aggregate", 3, lambda p: p["pooled"].__setitem__("sym_abs_pct_diff", p["pooled"]["sym_abs_pct_diff"] + 0.5)),
            ("C12_agg_n_resamples", "pairwise_all11_aggregate", 3, lambda p: p["pooled"].__setitem__("n_resamples", 9999)),
            ("C13_agg_seed_key", "pairwise_all11_aggregate", 3, lambda p: p["pooled"].__setitem__("seed_key", "tampered_seed")),
            ("C14_agg_p_holm_paired", "pairwise_all11_aggregate", 5, lambda p: p.__setitem__("p_holm_paired", 0.55)),
            ("C15_agg_p_holm_dmed", "pairwise_all11_aggregate", 5, lambda p: p.__setitem__("p_holm_diff_med", 0.55)),
            ("C16_agg_holm_uniq", "pairwise_all11_aggregate", 5, lambda p: p.__setitem__("holm_family_unique_shas", 9)),
            ("C17_agg_sess_dirs", "pairwise_all11_aggregate", 5, lambda p: p["session_directions"].__setitem__(0, "SLOWER" if p["session_directions"][0] != "SLOWER" else "FASTER")),
            ("C18_agg_verdict", "pairwise_all11_aggregate", 5, lambda p: p["classification"].__setitem__("verdict", "FASTER_CONFIRMED" if p["classification"]["verdict"] != "FASTER_CONFIRMED" else "SLOWER_CONFIRMED")),
            ("C19_wk_pm_ci_low", "pairwise_per_workload", 4, lambda p: p["pooled"]["paired_median_diff"].__setitem__("ci95_low_ms", p["pooled"]["paired_median_diff"]["ci95_low_ms"] - 1.0)),
            ("C20_wk_dm_ci_high", "pairwise_per_workload", 4, lambda p: p["pooled"]["diff_of_medians"].__setitem__("ci95_high_ms", p["pooled"]["diff_of_medians"]["ci95_high_ms"] + 1.0)),
            ("C21_wk_pm_pct", "pairwise_per_workload", 4, lambda p: p["pooled"]["paired_median_diff"].__setitem__("pct_of_ref", 99.0)),
            ("C22_wk_dm_ci_excl", "pairwise_per_workload", 4, lambda p: p["pooled"]["diff_of_medians"].__setitem__("ci_excludes_zero", not p["pooled"]["diff_of_medians"]["ci_excludes_zero"])),
            ("C23_wk_ident_holm_p", "pairwise_per_workload", 0, lambda p: p.__setitem__("p_holm_paired", 0.01)),
            ("C24_wk_ident_holm_m", "pairwise_per_workload", 0, lambda p: p.__setitem__("holm_family_unique_shas", 1)),
            ("C25_wk_drop_pair", "pairwise_per_workload", 0, None),
        ]
        for cid, lkey, pidx, fn in pair_fields:
            if cid == "C25_wk_drop_pair":
                def _m_drop(w, s, e, k):
                    sd = json.loads((e / "ELENCHOS_TYFLOS_BLIND_SEALED.json").read_text())
                    sd["pairwise_per_workload"]["lua_5_4_6"] = sd["pairwise_per_workload"]["lua_5_4_6"][:-1]
                    reseal_blind(e, sd)
                run_case(cid, ["STAT_RECONSTRUCTION_MISMATCH"], _m_drop)
            else:
                run_case(cid, ["STAT_RECONSTRUCTION_MISMATCH"], sealed_pair_mut(lkey, pidx, fn))

        def sealed_rank_mut(mut_fn):
            def _m(w, s, e, k):
                sd = json.loads((e / "ELENCHOS_TYFLOS_BLIND_SEALED.json").read_text())
                mut_fn(sd)
                reseal_blind(e, sd)
            return _m

        run_case("C26_rank_sess_median", ["STAT_RECONSTRUCTION_MISMATCH"], sealed_rank_mut(lambda sd: sd["blind_rankings_all11"][0]["all11_session_medians_ms"].__setitem__(2, 123.45)))
        run_case("C27_rank_iqr_pct", ["STAT_RECONSTRUCTION_MISMATCH"], sealed_rank_mut(lambda sd: sd["blind_rankings_all11"][0].__setitem__("session_median_iqr_pct", 0.1234)))
        run_case("C28_rank_geomean", ["STAT_RECONSTRUCTION_MISMATCH"], sealed_rank_mut(lambda sd: sd["blind_rankings_all11"][1].__setitem__("geomean_vs_cohort", 1.55555)))
        run_case("C29_rank_text_bytes", ["STAT_RECONSTRUCTION_MISMATCH"], sealed_rank_mut(lambda sd: sd["blind_rankings_all11"][2].__setitem__("all11_text_bytes", 42)))
        run_case("C30_rank_compile_s", ["STAT_RECONSTRUCTION_MISMATCH"], sealed_rank_mut(lambda sd: sd["blind_rankings_all11"][2].__setitem__("total_compile_s", 99.9)))
        run_case("C31_rank_per_wk_med", ["STAT_RECONSTRUCTION_MISMATCH"], sealed_rank_mut(lambda sd: sd["blind_rankings_all11"][0]["per_workload_pooled_median_ms"].__setitem__("zlib_1_3_1", 1.0)))
        run_case("C32_rank_drop_wk_med", ["STAT_RECONSTRUCTION_MISMATCH"], sealed_rank_mut(lambda sd: sd["blind_rankings_all11"][0]["per_workload_pooled_median_ms"].pop("zlib_1_3_1")))
        run_case("C33_rank_agg_sha", ["EXECUTABLE_SUBSTITUTION_DETECTED"], sealed_rank_mut(lambda sd: sd["blind_rankings_all11"][0].__setitem__("agg_binary_sha256", "0"*64)))
        run_case("C34_rank_order_swap", ["STAT_RECONSTRUCTION_MISMATCH"], sealed_rank_mut(lambda sd: sd["blind_rankings_all11"].reverse()))
        run_case("C35_pareto_rt_empty", ["STAT_RECONSTRUCTION_MISMATCH"], sealed_rank_mut(lambda sd: sd["blind_pareto_frontiers"].__setitem__("runtime_vs_size", [])))
        run_case("C36_pareto_gm_empty", ["STAT_RECONSTRUCTION_MISMATCH"], sealed_rank_mut(lambda sd: sd["blind_pareto_frontiers"].__setitem__("geomean_vs_size", [])))
        run_case("C37_pareto_rt_extra_dom", ["STAT_RECONSTRUCTION_MISMATCH"], sealed_rank_mut(lambda sd: sd["blind_pareto_frontiers"]["runtime_vs_size"].append("BLIND_07")))
        run_case("C38_pareto_gm_drop", ["STAT_RECONSTRUCTION_MISMATCH"], sealed_rank_mut(lambda sd: sd["blind_pareto_frontiers"].__setitem__("geomean_vs_size", sd["blind_pareto_frontiers"]["geomean_vs_size"][:1])))
        run_case("C39_noise_cal_sealed_diff", ["STAT_RECONSTRUCTION_MISMATCH"], sealed_rank_mut(lambda sd: sd["aa_noise_calibration"]["cpu_sieve"].__setitem__("noise_floor_pct", 0.99)))
        run_case("C40_agg_noise_cal_diff", ["STAT_RECONSTRUCTION_MISMATCH"], sealed_rank_mut(lambda sd: sd["aa_noise_calibration"]["all11_aggregate"].__setitem__("noise_floor_pct", 0.50)))
        print(f"[SYNOCHE C11] Category C done ({len(controls)} controls).", flush=True)

        # ================= CATEGORY D: Complete E07/K08 -Os Raw-to-Decision Tampering (24 controls) =================
        def e07_mut(mut_fn):
            def _m(w, s, e, k):
                d = json.loads((e / "ELENCHOS_E07_OS_RECONSTRUCTED.json").read_text())
                mut_fn(d)
                (e / "ELENCHOS_E07_OS_RECONSTRUCTED.json").write_text(json.dumps(d) + "\n")
            return _m

        run_case("D01_e07_agg_nf", ["OS_RECONSTRUCTION_MISMATCH"], e07_mut(lambda d: d.__setitem__("aggregate_aa_noise_floor_pct", 0.5)))
        run_case("D02_e07_agg_sym_pcts", ["OS_RECONSTRUCTION_MISMATCH"], e07_mut(lambda d: d["aggregate_aa_sym_pcts"].__setitem__(0, 0.1)))
        run_case("D03_e07_wk_nf", ["OS_RECONSTRUCTION_MISMATCH"], e07_mut(lambda d: d["workloads"]["cpu_sieve"].__setitem__("aa_noise_floor_pct", 0.5)))
        run_case("D04_e07_wk_sym_pcts", ["OS_RECONSTRUCTION_MISMATCH"], e07_mut(lambda d: d["workloads"]["cpu_sieve"]["aa_sym_pcts"].__setitem__(1, 99.0)))
        run_case("D05_e07_wk_median", ["OS_RECONSTRUCTION_MISMATCH"], e07_mut(lambda d: d["workloads"]["lua_5_4_6"]["configs"]["m29"].__setitem__("median_ms", 1.0)))
        run_case("D06_e07_wk_text_bytes", ["OS_RECONSTRUCTION_MISMATCH"], e07_mut(lambda d: d["workloads"]["lua_5_4_6"]["configs"]["m29"].__setitem__("obj_text_bytes", 10)))
        run_case("D07_e07_wk_compile_s", ["OS_RECONSTRUCTION_MISMATCH"], e07_mut(lambda d: d["workloads"]["lua_5_4_6"]["configs"]["m29"].__setitem__("compile_s", 10.0)))
        run_case("D08_e07_wk_bin_sha", ["OS_RECONSTRUCTION_MISMATCH"], e07_mut(lambda d: d["workloads"]["lua_5_4_6"]["configs"]["m29"].__setitem__("binary_sha256", "a"*64)))
        run_case("D09_e07_wk_ci_low", ["STAT_RECONSTRUCTION_MISMATCH"], e07_mut(lambda d: d["workloads"]["cpu_sort"]["configs"]["m29"]["vs_m00"]["stat"]["paired_median_diff"].__setitem__("ci95_low_ms", -999.0)))
        run_case("D10_e07_wk_p_holm", ["OS_RECONSTRUCTION_MISMATCH"], e07_mut(lambda d: d["workloads"]["cpu_sort"]["configs"]["m29"]["vs_m00"].__setitem__("p_holm_paired", 0.0)))
        run_case("D11_e07_wk_holm_uniq", ["OS_RECONSTRUCTION_MISMATCH"], e07_mut(lambda d: d["workloads"]["cpu_sort"]["configs"]["m29"]["vs_m00"].__setitem__("holm_unique_shas", 1)))
        run_case("D12_e07_wk_verdict", ["OS_RECONSTRUCTION_MISMATCH"], e07_mut(lambda d: d["workloads"]["cpu_sort"]["configs"]["m29"]["vs_m00"]["classification"].__setitem__("verdict", "FASTER_CONFIRMED")))
        run_case("D13_e07_agg_median_sum", ["OS_RECONSTRUCTION_MISMATCH"], e07_mut(lambda d: d["aggregate_all11"]["m29"].__setitem__("all11_median_sum_ms", 1.0)))
        run_case("D14_e07_agg_text_bytes", ["OS_RECONSTRUCTION_MISMATCH"], e07_mut(lambda d: d["aggregate_all11"]["m29"].__setitem__("all11_text_bytes", 1)))
        run_case("D15_e07_agg_sha", ["OS_RECONSTRUCTION_MISMATCH"], e07_mut(lambda d: d["aggregate_all11"]["m29"].__setitem__("agg_binary_sha256", "b"*64)))
        run_case("D16_e07_agg_ci_high", ["STAT_RECONSTRUCTION_MISMATCH"], e07_mut(lambda d: d["aggregate_all11"]["m29"]["vs_m00"]["stat"]["diff_of_medians"].__setitem__("ci95_high_ms", 9999.0)))
        run_case("D17_e07_agg_p_holm_dm", ["OS_RECONSTRUCTION_MISMATCH"], e07_mut(lambda d: d["aggregate_all11"]["m29"]["vs_m00"].__setitem__("p_holm_diff_med", 0.0001)))
        run_case("D18_e07_agg_verdict", ["OS_RECONSTRUCTION_MISMATCH"], e07_mut(lambda d: d["aggregate_all11"]["m29"]["vs_m00"]["classification"].__setitem__("verdict", "FASTER_CONFIRMED")))
        run_case("D19_e07_agg_clone_verdict", ["EXECUTABLE_SUBSTITUTION_DETECTED"], e07_mut(lambda d: d["aggregate_all11"]["clone_m29_os"]["vs_m29"]["classification"].__setitem__("verdict", "INCONCLUSIVE")))
        run_case("D20_e07_policy_wrong_m31", ["POLICY_ADJUDICATION_MISMATCH"], e07_mut(lambda d: d.__setitem__("recommended_Os_policy", "m31")))
        run_case("D21_e07_drop_workload", ["OS_RECONSTRUCTION_MISMATCH"], e07_mut(lambda d: d["workloads"].pop("zlib_1_3_1")))
        run_case("D22_e07_drop_agg_cfg", ["OS_RECONSTRUCTION_MISMATCH"], e07_mut(lambda d: d["aggregate_all11"].pop("clang_Os")))
        run_case("D23_e07_source_k08_sha", ["CHECKSUM_MISMATCH"], e07_mut(lambda d: d.__setitem__("source_k08_sha256", "c"*64)))

        def m_k08_neg_sample(w, s, e, k):
            kp = k / "K08_OS_FULL11_QUALIFICATION.json"
            d = json.loads(kp.read_text())
            d["workloads"]["cpu_matmul"]["configs"]["m29"]["samples_ms"][0] = -1.0
            kp.write_text(json.dumps(d) + "\n")
            ep = e / "ELENCHOS_E07_OS_RECONSTRUCTED.json"
            ed = json.loads(ep.read_text())
            ed["source_k08_sha256"] = es.sha256_file(kp)
            ep.write_text(json.dumps(ed) + "\n")
        run_case("D24_k08_negative_sample", ["NON_POSITIVE_OR_NAN_SAMPLE"], m_k08_neg_sample)
        print(f"[SYNOCHE C11] Category D done ({len(controls)} controls).", flush=True)

        # ================= CATEGORY E: Core FP01..FP10, Cleanroom & Hygiene Controls (21 controls) =================
        def m_leak_man(w, s, e, k):
            d = json.loads((k / "TYFLOS_BLIND_MANIFEST.json").read_text())
            d["leak_note"] = "m25"
            (k / "TYFLOS_BLIND_MANIFEST.json").write_text(json.dumps(d) + "\n")
        run_case("E01_blind_leak_manifest", ["BLIND_LEAKAGE_DETECTED"], m_leak_man)

        def m_leak_sess(w, s, e, k):
            d = json.loads((k / "TYFLOS_RAW_SESSION_2.json").read_text())
            d["note"] = "clone_m00"
            (k / "TYFLOS_RAW_SESSION_2.json").write_text(json.dumps(d) + "\n")
        run_case("E02_blind_leak_session", ["BLIND_LEAKAGE_DETECTED"], m_leak_sess)

        def m_ts_order(w, s, e, k):
            d = json.loads((k / "TYFLOS_RAW_SESSION_1.json").read_text())
            d["telemetry_before"]["timestamp_utc"] = "2020-01-01T00:00:00Z"
            (k / "TYFLOS_RAW_SESSION_1.json").write_text(json.dumps(d) + "\n")
        run_case("E03_timestamp_precedes_const", ["TIMESTAMP_ORDER_INVALID"], m_ts_order)

        def m_cpu_mhz(w, s, e, k):
            d = json.loads((k / "TYFLOS_RAW_SESSION_3.json").read_text())
            d["telemetry_before"]["cpu_mhz_mean"] = 0
            (k / "TYFLOS_RAW_SESSION_3.json").write_text(json.dumps(d) + "\n")
        run_case("E04_invalid_cpu_mhz", ["TELEMETRY_OR_RUSAGE_INVALID"], m_cpu_mhz)

        def m_pmu(w, s, e, k):
            d = json.loads((k / "TYFLOS_RAW_SESSION_3.json").read_text())
            d["telemetry_before"]["perf_pmu_counters"] = "UNKNOWN"
            (k / "TYFLOS_RAW_SESSION_3.json").write_text(json.dumps(d) + "\n")
        run_case("E05_missing_pmu_status", ["TELEMETRY_OR_RUSAGE_INVALID"], m_pmu)

        def m_rusage(w, s, e, k):
            d = json.loads((k / "TYFLOS_RAW_SESSION_4.json").read_text())
            d["workloads"]["lua_5_4_6"]["rusage"]["BLIND_01"]["maxrss_kb"] = 0
            (k / "TYFLOS_RAW_SESSION_4.json").write_text(json.dumps(d) + "\n")
        run_case("E06_zero_maxrss", ["TELEMETRY_OR_RUSAGE_INVALID"], m_rusage)

        def m_unrand_orders(w, s, e, k):
            d = json.loads((k / "TYFLOS_RAW_SESSION_5.json").read_text())
            d["workloads"]["cjson_1_7_18"]["trial_orders"] = [d["workloads"]["cjson_1_7_18"]["trial_orders"][0]] * 50
            (k / "TYFLOS_RAW_SESSION_5.json").write_text(json.dumps(d) + "\n")
        run_case("E07_identical_trial_orders", ["UNRANDOMIZED_TRIAL_ORDER"], m_unrand_orders)

        def m_nan_sample(w, s, e, k):
            d = json.loads((k / "TYFLOS_RAW_SESSION_1.json").read_text())
            d["workloads"]["cpu_sieve"]["samples_ms"]["BLIND_02"][0] = -0.5
            (k / "TYFLOS_RAW_SESSION_1.json").write_text(json.dumps(d) + "\n")
        run_case("E08_negative_tyflos_sample", ["NON_POSITIVE_OR_NAN_SAMPLE"], m_nan_sample)

        def m_dup_vec(w, s, e, k):
            d = json.loads((k / "TYFLOS_RAW_SESSION_1.json").read_text())
            d["workloads"]["cpu_sieve"]["samples_ms"]["BLIND_02"] = list(d["workloads"]["cpu_sieve"]["samples_ms"]["BLIND_01"])
            (k / "TYFLOS_RAW_SESSION_1.json").write_text(json.dumps(d) + "\n")
        run_case("E09_duplicate_50trial_vec", ["DUPLICATE_SAMPLE_ANOMALY"], m_dup_vec)

        def m_trunc_trials(w, s, e, k):
            d = json.loads((k / "TYFLOS_RAW_SESSION_2.json").read_text())
            d["workloads"]["cpu_sieve"]["samples_ms"]["BLIND_04"].pop()
            (k / "TYFLOS_RAW_SESSION_2.json").write_text(json.dumps(d) + "\n")
        run_case("E10_truncated_trial_count", ["INCOMPLETE_TRIAL_COUNT"], m_trunc_trials)

        def m_unblind_swap(w, s, e, k):
            d = json.loads((k / "TYFLOS_UNBLIND_KEY.sealed.json").read_text())
            d["blind_to_true"]["BLIND_01"], d["blind_to_true"]["BLIND_07"] = d["blind_to_true"]["BLIND_07"], d["blind_to_true"]["BLIND_01"]
            (k / "TYFLOS_UNBLIND_KEY.sealed.json").write_text(json.dumps(d) + "\n")
        run_case("E11_unblind_key_swap", ["UNBLIND_KEY_MISMATCH"], m_unblind_swap)

        def m_seal_sha(w, s, e, k):
            d = json.loads((e / "ELENCHOS_TYFLOS_BLIND_SEAL.sha256").read_text())
            d["blind_analysis_sha256"] = "0"*64
            (e / "ELENCHOS_TYFLOS_BLIND_SEAL.sha256").write_text(json.dumps(d) + "\n")
        run_case("E12_seal_sha_mismatch", ["CHECKSUM_MISMATCH"], m_seal_sha)

        run_case("E13_ast_assert_violation", ["ASSERT_HYGIENE_VIOLATION"], lambda w, s, e, k: (w / "tools" / "synoche_bad_assert.py").write_text("def f(x):\n    assert x > 0\n"))
        run_case("E14_filesize_over_1mib", ["FILE_SIZE_HOOK_VIOLATION"], lambda w, s, e, k: (s / "BLOAT_TEST.bin").write_bytes(b"X" * 1048576))
        run_case("E15_e11_hashseed_fail", ["DEEP_GATE_ARTIFACT_INVALID"], lambda w, s, e, k: (e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").write_text(json.dumps({**json.loads((e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").read_text()), "e11_pythonhashseed_determinism": {"identical": False, "hash_seed_1": "a"*64, "hash_seed_424242": "b"*64}}) + "\n"))
        run_case("E16_c03_incomplete", ["DEEP_GATE_ARTIFACT_INVALID"], lambda w, s, e, k: (s / "C03_FP11_FP16_REPRODUCTIONS.json").write_text(json.dumps({**json.loads((s / "C03_FP11_FP16_REPRODUCTIONS.json").read_text()), "reproduced_count": 5}) + "\n"))
        run_case("E17_k01_bad_qjsc", ["EXECUTABLE_SUBSTITUTION_DETECTED"], lambda w, s, e, k: (k / "K01_LINEAGE_AUTH.json").write_text(json.dumps({**json.loads((k / "K01_LINEAGE_AUTH.json").read_text()), "matched_text": 351}) + "\n"))
        run_case("E18_k02_false_disc", ["DEEP_GATE_ARTIFACT_INVALID"], lambda w, s, e, k: (k / "K02_K14_IDENTICAL_BINARY_CALIBRATION.json").write_text(json.dumps({**json.loads((k / "K02_K14_IDENTICAL_BINARY_CALIBRATION.json").read_text()), "hardened_classifier_false_discoveries_on_identical_pairs": 1}) + "\n"))
        run_case("E19_k12_stage23_fail", ["STALE_BOOTSTRAP_PROVENANCE"], lambda w, s, e, k: (k / "K12_K20_DETERMINISM_CLEANROOM.json").write_text(json.dumps({**json.loads((k / "K12_K20_DETERMINISM_CLEANROOM.json").read_text()), "k20_compiler_determinism": {"isolated_builds": [{"stage2_3_s_identical": False, "stage2_3_o_identical": True}] * 3}}) + "\n"))
        run_case("E20_c15_cleanroom_fail", ["CLEANROOM_REPRODUCTION_FAILED"], lambda w, s, e, k: (s / "C15_CLEANROOM_REPRODUCTION.json").write_text(json.dumps({**json.loads((s / "C15_CLEANROOM_REPRODUCTION.json").read_text()), "partial_write_refused": False}) + "\n"), check_cleanroom=True)

        # Unit check for derive_terminal_verdict strictness
        g_pass = {f"C{i:02d}": {"status": "PASS"} for i in range(1, 21)}
        g_skip = {**g_pass, "C18": {"status": "SKIPPED_PARTIAL_RUN"}}
        g_fail = {**g_pass, "C08": {"status": "FAIL"}}
        v_checks = (
            siv.derive_terminal_verdict(g_pass) == "PASS"
            and siv.derive_terminal_verdict(g_skip) == "PARTIAL_UNQUALIFIED"
            and siv.derive_terminal_verdict(g_fail) == "FAIL"
            and siv.derive_terminal_verdict({k: v for k, v in g_pass.items() if k != "C20"}) == "FAIL"
        )
        controls.append({
            "id": "E21_derive_terminal_verdict_truth_table",
            "expected": ["TRUTH_TABLE_OK"],
            "observed": "TRUTH_TABLE_OK" if v_checks else "TRUTH_TABLE_FAIL",
            "ok": v_checks,
        })

    finally:
        if tmp_root.exists():
            shutil.rmtree(tmp_root, ignore_errors=True)

    failed = [c for c in controls if not c["ok"]]
    rejected = sum(1 for c in controls if c["ok"])
    out = {
        "schema": "zkaedi.synoche.c11_metamorphic_tests.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total_controls": len(controls),
        "rejected_count": rejected,
        "failed_controls": failed,
        "pass": (len(controls) >= 128 and rejected == len(controls) and len(failed) == 0),
        "controls": controls,
    }
    out_p = EV_SY / "C11_METAMORPHIC_EVIDENCE_TESTS.json"
    out_bytes = (json.dumps(out, separators=(",", ":")) + "\n").encode("utf-8")
    if len(out_bytes) >= 1048576:
        raise RuntimeError(f"C11_METAMORPHIC_EVIDENCE_TESTS.json >= 1 MiB ({len(out_bytes)} B)")
    out_p.write_bytes(out_bytes)
    print(f"[SYNOCHE C11] Done: {rejected}/{len(controls)} rejected | size={len(out_bytes)} B | pass={out['pass']}", flush=True)
    for fc in failed:
        print("  FAILED:", fc, flush=True)
    return 0 if out["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
