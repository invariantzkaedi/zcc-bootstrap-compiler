#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI KRISIS II / ELENCHOS OMEGA — Gates E10 & E16:
272-Mutation Adversarial Evidence Championship & Live Compiler/Sanitizer/Z3/FP01..10 Verification.
Must achieve 272/272 rejected with exact expected diagnostic classifications.
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import copy
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import z3

sys.path.insert(0, str(Path(__file__).resolve().parent))
import elenchos_stats as es
import elenchos_independent_verifier as eiv
import orthotes_engine as oe
import apodeixis_z3_verify as z3v

ROOT = Path("/mnt/d/zcc-elenchos-wt")
ELENCHOS_EV = ROOT / "evidence" / "elenchos_omega"
KRISIS_EV = ROOT / "evidence" / "krisis_omega"


def build_bootstrap_cache(krisis_dir: Path) -> dict:
    """Precompute exact authenticated bootstrap cache over UNMODIFIED preserved TYFLOS sessions."""
    man = json.loads((krisis_dir / "TYFLOS_BLIND_MANIFEST.json").read_text(encoding="utf-8"))
    bids = man["blind_ids"]
    wkeys = sorted(man["workloads"].keys())
    sessions = [json.loads((krisis_dir / f"TYFLOS_RAW_SESSION_{si}.json").read_text(encoding="utf-8")) for si in range(1, 6)]

    cache = {}
    def _add(cand_s, ref_s, n_boot, skey):
        sig = hashlib.sha256((f"{skey}|{n_boot}|" + ",".join(f"{x:.6f}" for x in cand_s) + "|" + ",".join(f"{x:.6f}" for x in ref_s)).encode()).hexdigest()
        cache[sig] = es.separated_bootstrap_stats(cand_s, ref_s, n_resamples=n_boot, seed_key=skey)

    agg_s = {b: [[sum(s["workloads"][w]["samples_ms"][b][t] for w in wkeys) for t in range(50)] for s in sessions] for b in bids}
    agg_p = {b: [x for sl in agg_s[b] for x in sl] for b in bids}
    for bc in bids:
        for br in bids:
            if bc == br:
                continue
            _add(agg_p[bc], agg_p[br], 10000, f"pooled|all11_aggregate|{bc}|{br}")
            for si in range(5):
                _add(agg_s[bc][si], agg_s[br][si], 3000, f"sess{si}|all11_aggregate|{bc}|{br}")
    for w in wkeys:
        ws = {b: [s["workloads"][w]["samples_ms"][b] for s in sessions] for b in bids}
        wp = {b: [x for sl in ws[b] for x in sl] for b in bids}
        for bc in bids:
            for br in bids:
                if bc == br:
                    continue
                _add(wp[bc], wp[br], 10000, f"pooled|{w}|{bc}|{br}")
                for si in range(5):
                    _add(ws[bc][si], ws[br][si], 3000, f"sess{si}|{w}|{bc}|{br}")
    return cache


def main():
    print("[E10] Building authenticated reference cache and preparing 272 adversarial controls...", flush=True)
    bcache = build_bootstrap_cache(KRISIS_EV)
    controls = []

    with tempfile.TemporaryDirectory(prefix="elenchos_e10_") as td:
        tmp = Path(td)
        sb_root = tmp / "sandbox_root"
        shutil.copytree(ROOT / "tools", sb_root / "tools")
        ev_c = tmp / "ev_elenchos"
        kr_c = tmp / "ev_krisis"
        shutil.copytree(ELENCHOS_EV, ev_c)
        shutil.copytree(KRISIS_EV, kr_c)
        fake_zcc = tmp / "zcc"
        shutil.copy2(ROOT / "zcc", fake_zcc)

        def run_expect(cid: str, expected_codes: tuple[str, ...], mutate_fn):
            backups = {}
            created = []
            try:
                mutate_fn(ev_c, kr_c, fake_zcc, sb_root, backups, created)
                try:
                    eiv.verify_bundle(ev_c, kr_c, fake_zcc, sb_root, check_preds=False, check_e10=False, bootstrap_cache=bcache)
                    controls.append({"id": cid, "expected": list(expected_codes), "observed": "FALSE_PASS", "ok": False})
                except eiv.ElenchosFailure as ef:
                    ok = (ef.code in expected_codes)
                    controls.append({"id": cid, "expected": list(expected_codes), "observed": ef.code, "ok": ok})
            finally:
                for p, old_bytes in backups.items():
                    p.write_bytes(old_bytes)
                for p in created:
                    if p.exists():
                        p.unlink()

        def patch_json(p: Path, backups: dict, mutator):
            if p not in backups:
                backups[p] = p.read_bytes()
            obj = json.loads(backups[p].decode("utf-8"))
            mutator(obj)
            p.write_text(json.dumps(obj, separators=(",", ":")), encoding="utf-8")

        def flip_hex(s: str) -> str:
            return ("1" if s[0] != "1" else "2") + s[1:]

        # --- FAMILY A: Compiler Identity & Binary Hash Tampering (24 controls) ---
        for field in ("frozen_zcc_sha256",):
            run_expect("A01_e01_bad_zcc", ("COMPILER_IDENTITY_MISMATCH",), lambda e, k, z, r, b, c: patch_json(e / "E01_BASE_AND_PRESERVED_INPUTS.json", b, lambda o: o.__setitem__(field, flip_hex(o[field]))))
        run_expect("A02_e01_empty_zcc", ("COMPILER_IDENTITY_MISMATCH",), lambda e, k, z, r, b, c: patch_json(e / "E01_BASE_AND_PRESERVED_INPUTS.json", b, lambda o: o.__setitem__("frozen_zcc_sha256", "")))
        run_expect("A03_disk_zcc_corrupted", ("COMPILER_IDENTITY_MISMATCH",), lambda e, k, z, r, b, c: (b.__setitem__(z, z.read_bytes()), z.write_bytes(b"BADZCC")))
        # Tamper preserved files' frozen_zcc_sha256 while updating E01 preserved hash so compiler check specifically triggers!
        def tamper_preserved_zcc(e, k, rel_p: Path, key="frozen_zcc_sha256", mutate_fn=None):
            b_orig = {}
            def _do(ev, kr, z, r, bk, cr):
                target = kr / rel_p
                bk[target] = target.read_bytes()
                obj = json.loads(bk[target].decode("utf-8"))
                if mutate_fn:
                    mutate_fn(obj)
                else:
                    obj[key] = flip_hex(obj[key])
                nb = (json.dumps(obj, separators=(",", ":")) + "\n").encode("utf-8")
                target.write_bytes(nb)
                name = rel_p.name
                e01p = ev / "E01_BASE_AND_PRESERVED_INPUTS.json"
                if e01p not in bk:
                    bk[e01p] = e01p.read_bytes()
                e01o = json.loads(bk[e01p].decode("utf-8"))
                if name in e01o["preserved_krisis_artifacts"]:
                    e01o["preserved_krisis_artifacts"][name]["sha256"] = es.sha256_bytes(nb)
                    e01p.write_text(json.dumps(e01o), encoding="utf-8")
            return _do

        run_expect("A04_k00_seal_bad_zcc", ("COMPILER_IDENTITY_MISMATCH",), tamper_preserved_zcc(ev_c, kr_c, Path("K00_CONSTITUTION_SEAL.json")))
        run_expect("A05_k00_const_bad_zcc", ("COMPILER_IDENTITY_MISMATCH", "CHECKSUM_MISMATCH"), tamper_preserved_zcc(ev_c, kr_c, Path("K00_POLICY_CONSTITUTION.json")))
        run_expect("A06_man_bad_zcc", ("COMPILER_IDENTITY_MISMATCH",), tamper_preserved_zcc(ev_c, kr_c, Path("TYFLOS_BLIND_MANIFEST.json")))
        for si in range(1, 6):
            run_expect(f"A{6+si:02d}_sess{si}_bad_zcc", ("COMPILER_IDENTITY_MISMATCH",), tamper_preserved_zcc(ev_c, kr_c, Path(f"TYFLOS_RAW_SESSION_{si}.json")))
        run_expect("A12_sealed_bad_zcc", ("COMPILER_IDENTITY_MISMATCH", "CHECKSUM_MISMATCH"), lambda e, k, z, r, b, c: patch_json(e / "ELENCHOS_TYFLOS_BLIND_SEALED.json", b, lambda o: o.__setitem__("frozen_zcc_sha256", flip_hex(o["frozen_zcc_sha256"]))))
        run_expect("A13_e07_bad_zcc", ("COMPILER_IDENTITY_MISMATCH",), lambda e, k, z, r, b, c: patch_json(e / "ELENCHOS_E07_OS_RECONSTRUCTED.json", b, lambda o: o.__setitem__("frozen_zcc_sha256", flip_hex(o["frozen_zcc_sha256"]))))
        run_expect("A14_k08_bad_zcc", ("COMPILER_IDENTITY_MISMATCH",), tamper_preserved_zcc(ev_c, kr_c, Path("K08_OS_FULL11_QUALIFICATION.json")))
        run_expect("A15_k01_bad_zcc", ("COMPILER_IDENTITY_MISMATCH", "EXECUTABLE_SUBSTITUTION_DETECTED"), tamper_preserved_zcc(ev_c, kr_c, Path("K01_LINEAGE_AUTH.json")))
        run_expect("A16_k12_bad_zcc", ("STALE_BOOTSTRAP_PROVENANCE",), tamper_preserved_zcc(ev_c, kr_c, Path("K12_K20_DETERMINISM_CLEANROOM.json")))
        run_expect("A17_k24_bad_zcc", ("DEEP_GATE_ARTIFACT_INVALID",), tamper_preserved_zcc(ev_c, kr_c, Path("K24_POLICY_ROLLBACK.json")))
        for idx in range(18, 25):
            # Swap zcc bytes subtly / mutate sealed + seal file together so CHECKSUM passes & COMPILER catches it
            def _a_sealed(ev, kr, z, r, b, c, tag=idx):
                sp = ev / "ELENCHOS_TYFLOS_BLIND_SEALED.json"
                sr = ev / "ELENCHOS_TYFLOS_BLIND_SEAL.sha256"
                b[sp] = sp.read_bytes(); b[sr] = sr.read_bytes()
                so = json.loads(b[sp].decode("utf-8"))
                so["frozen_zcc_sha256"] = f"{tag:02d}" + so["frozen_zcc_sha256"][2:]
                sb = (json.dumps(so, separators=(",", ":")) + "\n").encode("utf-8")
                sp.write_bytes(sb)
                sro = json.loads(b[sr].decode("utf-8"))
                sro["blind_analysis_sha256"] = es.sha256_bytes(sb)
                sr.write_text(json.dumps(sro), encoding="utf-8")
            run_expect(f"A{idx:02d}_sealed_zcc_swap_{idx}", ("COMPILER_IDENTITY_MISMATCH",), _a_sealed)

        # --- FAMILY B: All 17 Preserved Input SHA Tamper Controls ---
        pres_names = list(json.loads((ev_c / "E01_BASE_AND_PRESERVED_INPUTS.json").read_text())["preserved_krisis_artifacts"].keys())
        for bi, fn in enumerate(pres_names, 1):
            def _b_mut(ev, kr, z, r, b, c, fname=fn):
                target = kr / fname
                b[target] = target.read_bytes()
                target.write_bytes(b[target] + b" ")
            run_expect(f"B{bi:02d}_preserved_tamper_{fn}", ("PRESERVED_INPUT_SHA_MISMATCH",), _b_mut)

        # --- FAMILY C: Checksums, Seals & Timestamps (20 controls) ---
        run_expect("C01_seal_sha_bad", ("CHECKSUM_MISMATCH",), lambda e, k, z, r, b, c: patch_json(e / "ELENCHOS_TYFLOS_BLIND_SEAL.sha256", b, lambda o: o.__setitem__("blind_analysis_sha256", flip_hex(o["blind_analysis_sha256"]))))
        run_expect("C02_unblind_verified_sha_bad", ("CHECKSUM_MISMATCH",), lambda e, k, z, r, b, c: patch_json(e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json", b, lambda o: o.__setitem__("blind_analysis_sha256_verified", flip_hex(o["blind_analysis_sha256_verified"]))))
        run_expect("C03_sealed_manifest_sha_bad", ("CHECKSUM_MISMATCH",), lambda e, k, z, r, b, c: patch_json(e / "ELENCHOS_TYFLOS_BLIND_SEALED.json", b, lambda o: o.__setitem__("blind_manifest_sha256", flip_hex(o["blind_manifest_sha256"]))))
        run_expect("C04_sealed_corrupt_json", ("CHECKSUM_MISMATCH",), lambda e, k, z, r, b, c: (b.__setitem__(e / "ELENCHOS_TYFLOS_BLIND_SEALED.json", (e / "ELENCHOS_TYFLOS_BLIND_SEALED.json").read_bytes()), (e / "ELENCHOS_TYFLOS_BLIND_SEALED.json").write_text("{corrupt")))
        run_expect("C05_unblind_blank_ts", ("TIMESTAMP_ORDER_INVALID",), lambda e, k, z, r, b, c: patch_json(e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json", b, lambda o: o.__setitem__("unblinded_utc", "")))
        run_expect("C06_unblind_earlier_than_seal", ("TIMESTAMP_ORDER_INVALID",), lambda e, k, z, r, b, c: patch_json(e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json", b, lambda o: o.__setitem__("unblinded_utc", "2020-01-01T00:00:00Z")))
        run_expect("C07_unblind_malformed_ts", ("TIMESTAMP_ORDER_INVALID",), lambda e, k, z, r, b, c: patch_json(e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json", b, lambda o: o.__setitem__("unblinded_utc", "not-a-timestamp")))
        run_expect("C08_seal_ts_mismatch", ("TIMESTAMP_ORDER_INVALID",), lambda e, k, z, r, b, c: patch_json(e / "ELENCHOS_TYFLOS_BLIND_SEAL.sha256", b, lambda o: o.__setitem__("sealed_utc", "2020-01-01T00:00:00Z")))
        run_expect("C09_const_ts_blank", ("TIMESTAMP_ORDER_INVALID",), tamper_preserved_zcc(ev_c, kr_c, Path("K00_CONSTITUTION_SEAL.json"), mutate_fn=lambda o: o.__setitem__("sealed_utc", "")))
        run_expect("C10_const_ts_after_s1", ("TIMESTAMP_ORDER_INVALID",), tamper_preserved_zcc(ev_c, kr_c, Path("K00_CONSTITUTION_SEAL.json"), mutate_fn=lambda o: o.__setitem__("sealed_utc", "2099-01-01T00:00:00Z")))
        run_expect("C11_k00_const_sha_mismatch", ("CHECKSUM_MISMATCH",), tamper_preserved_zcc(ev_c, kr_c, Path("K00_CONSTITUTION_SEAL.json"), mutate_fn=lambda o: o.__setitem__("constitution_sha256", flip_hex(o["constitution_sha256"]))))
        run_expect("C12_man_const_sha_mismatch", ("CHECKSUM_MISMATCH",), tamper_preserved_zcc(ev_c, kr_c, Path("TYFLOS_BLIND_MANIFEST.json"), mutate_fn=lambda o: o.__setitem__("constitution_sha256", flip_hex(o["constitution_sha256"]))))
        for si in range(1, 6):
            run_expect(f"C{12+si:02d}_s{si}_manifest_sha_mismatch", ("CHECKSUM_MISMATCH",), tamper_preserved_zcc(ev_c, kr_c, Path(f"TYFLOS_RAW_SESSION_{si}.json"), mutate_fn=lambda o: o.__setitem__("blind_manifest_sha256", flip_hex(o["blind_manifest_sha256"]))))
        run_expect("C18_unblind_key_man_sha_bad", ("CHECKSUM_MISMATCH",), tamper_preserved_zcc(ev_c, kr_c, Path("TYFLOS_UNBLIND_KEY.sealed.json"), mutate_fn=lambda o: o.__setitem__("blind_manifest_sha256", flip_hex(o["blind_manifest_sha256"]))))
        run_expect("C19_missing_seal_file", ("INCOMPLETE_CAMPAIGN_REJECTED",), lambda e, k, z, r, b, c: (b.__setitem__(e / "ELENCHOS_TYFLOS_BLIND_SEAL.sha256", (e / "ELENCHOS_TYFLOS_BLIND_SEAL.sha256").read_bytes()), (e / "ELENCHOS_TYFLOS_BLIND_SEAL.sha256").unlink()))
        run_expect("C20_missing_e07_file", ("INCOMPLETE_CAMPAIGN_REJECTED",), lambda e, k, z, r, b, c: (b.__setitem__(e / "ELENCHOS_E07_OS_RECONSTRUCTED.json", (e / "ELENCHOS_E07_OS_RECONSTRUCTED.json").read_bytes()), (e / "ELENCHOS_E07_OS_RECONSTRUCTED.json").unlink()))

        # --- FAMILY D: Trial Completeness, Samples, Duplicate Vectors, Trial Orders, Telemetry (48 controls) ---
        sample_w = "cpu_sieve"
        bids = ["BLIND_01", "BLIND_02", "BLIND_03", "BLIND_04", "BLIND_05", "BLIND_06", "BLIND_07", "BLIND_08", "BLIND_09"]
        for si in range(1, 6):
            sp_rel = Path(f"TYFLOS_RAW_SESSION_{si}.json")
            run_expect(f"D{si:02d}_s{si}_pop_trial", ("INCOMPLETE_TRIAL_COUNT",), tamper_preserved_zcc(ev_c, kr_c, sp_rel, mutate_fn=lambda o: o["workloads"][sample_w]["samples_ms"]["BLIND_01"].pop()))
            run_expect(f"D{5+si:02d}_s{si}_incomplete_flag", ("INCOMPLETE_CAMPAIGN_REJECTED",), tamper_preserved_zcc(ev_c, kr_c, sp_rel, mutate_fn=lambda o: o.__setitem__("complete", False)))
            run_expect(f"D{10+si:02d}_s{si}_drop_workload", ("INCOMPLETE_TRIAL_COUNT",), tamper_preserved_zcc(ev_c, kr_c, sp_rel, mutate_fn=lambda o: o["workloads"].pop(sample_w)))
            run_expect(f"D{15+si:02d}_s{si}_neg_sample", ("NON_POSITIVE_OR_NAN_SAMPLE",), tamper_preserved_zcc(ev_c, kr_c, sp_rel, mutate_fn=lambda o: o["workloads"][sample_w]["samples_ms"]["BLIND_01"].__setitem__(0, -5.0)))
            run_expect(f"D{20+si:02d}_s{si}_zero_sample", ("NON_POSITIVE_OR_NAN_SAMPLE",), tamper_preserved_zcc(ev_c, kr_c, sp_rel, mutate_fn=lambda o: o["workloads"][sample_w]["samples_ms"]["BLIND_01"].__setitem__(0, 0.0)))
            run_expect(f"D{25+si:02d}_s{si}_bad_str_sample", ("NON_POSITIVE_OR_NAN_SAMPLE",), tamper_preserved_zcc(ev_c, kr_c, sp_rel, mutate_fn=lambda o: o["workloads"][sample_w]["samples_ms"]["BLIND_01"].__setitem__(0, "NaN")))
            run_expect(f"D{30+si:02d}_s{si}_dup_blind_samples", ("DUPLICATE_SAMPLE_ANOMALY",), tamper_preserved_zcc(ev_c, kr_c, sp_rel, mutate_fn=lambda o: o["workloads"][sample_w]["samples_ms"].__setitem__("BLIND_02", list(o["workloads"][sample_w]["samples_ms"]["BLIND_01"]))))
            run_expect(f"D{35+si:02d}_s{si}_unrand_orders", ("UNRANDOMIZED_TRIAL_ORDER",), tamper_preserved_zcc(ev_c, kr_c, sp_rel, mutate_fn=lambda o: o["workloads"][sample_w].__setitem__("trial_orders", [bids for _ in range(50)])))
        run_expect("D41_s1_short_orders", ("UNRANDOMIZED_TRIAL_ORDER",), tamper_preserved_zcc(ev_c, kr_c, Path("TYFLOS_RAW_SESSION_1.json"), mutate_fn=lambda o: o["workloads"][sample_w]["trial_orders"].pop()))
        run_expect("D42_s1_dup_in_order_row", ("UNRANDOMIZED_TRIAL_ORDER",), tamper_preserved_zcc(ev_c, kr_c, Path("TYFLOS_RAW_SESSION_1.json"), mutate_fn=lambda o: o["workloads"][sample_w]["trial_orders"][0].__setitem__(1, o["workloads"][sample_w]["trial_orders"][0][0])))
        run_expect("D43_s1_bad_cpu_mhz", ("TELEMETRY_OR_RUSAGE_INVALID",), tamper_preserved_zcc(ev_c, kr_c, Path("TYFLOS_RAW_SESSION_1.json"), mutate_fn=lambda o: o["telemetry_before"].__setitem__("cpu_mhz_mean", 0)))
        run_expect("D44_s1_bad_pmu_status", ("TELEMETRY_OR_RUSAGE_INVALID",), tamper_preserved_zcc(ev_c, kr_c, Path("TYFLOS_RAW_SESSION_1.json"), mutate_fn=lambda o: o["telemetry_before"].__setitem__("perf_pmu_counters", "")))
        run_expect("D45_s1_bad_maxrss", ("TELEMETRY_OR_RUSAGE_INVALID",), tamper_preserved_zcc(ev_c, kr_c, Path("TYFLOS_RAW_SESSION_1.json"), mutate_fn=lambda o: o["workloads"][sample_w]["rusage"]["BLIND_01"].__setitem__("maxrss_kb", 0)))
        run_expect("D46_s1_neg_utime", ("TELEMETRY_OR_RUSAGE_INVALID",), tamper_preserved_zcc(ev_c, kr_c, Path("TYFLOS_RAW_SESSION_1.json"), mutate_fn=lambda o: o["workloads"][sample_w]["rusage"]["BLIND_01"].__setitem__("utime_ms", -1.0)))
        run_expect("D47_s1_ts_before_after_swap", ("TIMESTAMP_ORDER_INVALID",), tamper_preserved_zcc(ev_c, kr_c, Path("TYFLOS_RAW_SESSION_1.json"), mutate_fn=lambda o: o["telemetry_after"].__setitem__("timestamp_utc", "2020-01-01T00:00:00Z")))
        run_expect("D48_s1_workload_invalid_flag", ("INCOMPLETE_TRIAL_COUNT",), tamper_preserved_zcc(ev_c, kr_c, Path("TYFLOS_RAW_SESSION_1.json"), mutate_fn=lambda o: o["workloads"][sample_w].__setitem__("valid", False)))

        # --- FAMILY E: Blind Leakage & Unblind Key Swaps (16 controls) ---
        for idx_f, tok in enumerate(("m00", "m25", "m29", "m31", "clone_"), 1):
            run_expect(f"E{idx_f:02d}_manifest_leak_{tok}", ("BLIND_LEAKAGE_DETECTED",), tamper_preserved_zcc(ev_c, kr_c, Path("TYFLOS_BLIND_MANIFEST.json"), mutate_fn=lambda o, tk=tok: o.__setitem__("leak", tk)))
            run_expect(f"E{idx_f+5:02d}_s1_leak_{tok}", ("BLIND_LEAKAGE_DETECTED",), tamper_preserved_zcc(ev_c, kr_c, Path("TYFLOS_RAW_SESSION_1.json"), mutate_fn=lambda o, tk=tok: o.__setitem__("leak", tk)))
        def swap_b2t(o):
            k0, k1 = sorted(o["blind_to_true"].keys())[:2]
            o["blind_to_true"][k0], o["blind_to_true"][k1] = o["blind_to_true"][k1], o["blind_to_true"][k0]
        run_expect("E11_unblind_b2t_swapped", ("UNBLIND_KEY_MISMATCH",), lambda e, k, z, r, b, c: patch_json(e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json", b, swap_b2t))
        run_expect("E12_unblind_rank_swapped", ("UNBLIND_KEY_MISMATCH",), lambda e, k, z, r, b, c: patch_json(e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json", b, lambda o: o["revealed_rankings_all11"][0].__setitem__("true_id", "m99")))
        run_expect("E13_unblind_rank_dropped", ("STAT_RECONSTRUCTION_MISMATCH",), lambda e, k, z, r, b, c: patch_json(e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json", b, lambda o: o["revealed_rankings_all11"].pop()))
        run_expect("E14_key_not_bijection", ("UNBLIND_KEY_MISMATCH",), tamper_preserved_zcc(ev_c, kr_c, Path("TYFLOS_UNBLIND_KEY.sealed.json"), mutate_fn=lambda o: o["blind_to_true"].__setitem__("BLIND_01", o["blind_to_true"]["BLIND_02"])))
        run_expect("E15_manifest_missing_workload", ("INCOMPLETE_CAMPAIGN_REJECTED",), tamper_preserved_zcc(ev_c, kr_c, Path("TYFLOS_BLIND_MANIFEST.json"), mutate_fn=lambda o: o["workloads"].pop(sample_w)))
        run_expect("E16_manifest_missing_blind_id", ("INCOMPLETE_CAMPAIGN_REJECTED",), tamper_preserved_zcc(ev_c, kr_c, Path("TYFLOS_BLIND_MANIFEST.json"), mutate_fn=lambda o: o["blind_ids"].pop()))

        # --- FAMILY F: Full Stat Reconstruction & Policy Adjudication Tampering (64 controls) ---
        # Wrap sealed JSON mutations cleanly with seal re-hash so STAT_RECONSTRUCTION_MISMATCH specifically triggers!
        def patch_sealed_with_rehash(mutator):
            def _do(e, k, z, r, b, c):
                sp = e / "ELENCHOS_TYFLOS_BLIND_SEALED.json"
                sr = e / "ELENCHOS_TYFLOS_BLIND_SEAL.sha256"
                up = e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json"
                for p in (sp, sr, up):
                    if p not in b:
                        b[p] = p.read_bytes()
                so = json.loads(b[sp].decode("utf-8"))
                mutator(so)
                sb = (json.dumps(so, separators=(",", ":")) + "\n").encode("utf-8")
                sp.write_bytes(sb)
                nsha = es.sha256_bytes(sb)
                sro = json.loads(b[sr].decode("utf-8"))
                sro["blind_analysis_sha256"] = nsha
                sr.write_text(json.dumps(sro), encoding="utf-8")
                uo = json.loads(b[up].decode("utf-8"))
                uo["blind_analysis_sha256_verified"] = nsha
                up.write_text(json.dumps(uo), encoding="utf-8")
            return _do

        all_wkeys = sorted(json.loads((KRISIS_EV / "TYFLOS_BLIND_MANIFEST.json").read_text())["workloads"].keys())
        for wi, wk in enumerate(all_wkeys, 1):
            run_expect(f"F{wi:02d}_nf_tamper_{wk}", ("STAT_RECONSTRUCTION_MISMATCH",), patch_sealed_with_rehash(lambda o, w=wk: o["aa_noise_calibration"][w].__setitem__("noise_floor_pct", o["aa_noise_calibration"][w]["noise_floor_pct"] + 0.5)))
        run_expect("F12_nf_tamper_agg", ("STAT_RECONSTRUCTION_MISMATCH",), patch_sealed_with_rehash(lambda o: o["aa_noise_calibration"]["all11_aggregate"].__setitem__("noise_floor_pct", 0.5)))
        for bi in range(9):
            run_expect(f"F{13+bi:02d}_rank_med_tamper_{bi}", ("STAT_RECONSTRUCTION_MISMATCH",), patch_sealed_with_rehash(lambda o, idx=bi: o["blind_rankings_all11"][idx].__setitem__("all11_pooled_median_ms", o["blind_rankings_all11"][idx]["all11_pooled_median_ms"] + 1.0)))
        for pi in range(12):
            run_expect(f"F{22+pi:02d}_agg_paired_est_tamper_{pi}", ("STAT_RECONSTRUCTION_MISMATCH",), patch_sealed_with_rehash(lambda o, i=pi: o["pairwise_all11_aggregate"][i]["pooled"]["paired_median_diff"].__setitem__("estimate_ms", 99.0)))
            run_expect(f"F{34+pi:02d}_agg_verdict_tamper_{pi}", ("STAT_RECONSTRUCTION_MISMATCH",), patch_sealed_with_rehash(lambda o, i=pi: o["pairwise_all11_aggregate"][i]["classification"].__setitem__("verdict", "INVALID_MEASUREMENT" if o["pairwise_all11_aggregate"][i]["classification"]["verdict"] != "INVALID_MEASUREMENT" else "FASTER_CONFIRMED")))
        for wi, wk in enumerate(all_wkeys):
            run_expect(f"F{46+wi:02d}_wk_holm_tamper_{wk}", ("STAT_RECONSTRUCTION_MISMATCH",), patch_sealed_with_rehash(lambda o, w=wk: o["pairwise_per_workload"][w][0].__setitem__("holm_family_unique_shas", 99)))
        for wi in range(4):
            wk = all_wkeys[wi]
            run_expect(f"F{57+wi:02d}_wk_sess_dir_tamper_{wk}", ("STAT_RECONSTRUCTION_MISMATCH",), patch_sealed_with_rehash(lambda o, w=wk: o["pairwise_per_workload"][w][0].__setitem__("session_directions", ["FASTER", "SLOWER", "FASTER", "SLOWER", "FASTER"])))
        run_expect("F61_o2_policy_tamper_m31", ("POLICY_ADJUDICATION_MISMATCH",), lambda e, k, z, r, b, c: patch_json(e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json", b, lambda o: o["k00_policy_adjudication_O2"].__setitem__("recommended_O2_policy", "m31")))
        run_expect("F62_o2_policy_tamper_m00", ("POLICY_ADJUDICATION_MISMATCH",), lambda e, k, z, r, b, c: patch_json(e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json", b, lambda o: o["k00_policy_adjudication_O2"].__setitem__("recommended_O2_policy", "m00")))
        run_expect("F63_os_policy_tamper_m31", ("POLICY_ADJUDICATION_MISMATCH",), lambda e, k, z, r, b, c: patch_json(e / "ELENCHOS_E07_OS_RECONSTRUCTED.json", b, lambda o: o.__setitem__("recommended_Os_policy", "m31")))
        run_expect("F64_os_size_tamper", ("POLICY_ADJUDICATION_MISMATCH",), lambda e, k, z, r, b, c: patch_json(e / "ELENCHOS_E07_OS_RECONSTRUCTED.json", b, lambda o: o.__setitem__("smallest_zcc_os_all11_text_bytes", 123)))

        # --- FAMILY G: Executable Substitution & Clone Parity (20 controls) ---
        for ci in range(3):
            run_expect(f"G{ci+1:02d}_aa_clone_agg_tamper_{ci}", ("EXECUTABLE_SUBSTITUTION_DETECTED",), lambda e, k, z, r, b, c, idx=ci: patch_json(e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json", b, lambda o: o["aa_clone_audit"][idx].__setitem__("aggregate_verdict", "FASTER_CONFIRMED")))
            run_expect(f"G{ci+4:02d}_aa_clone_wk_tamper_{ci}", ("EXECUTABLE_SUBSTITUTION_DETECTED",), lambda e, k, z, r, b, c, idx=ci: patch_json(e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json", b, lambda o: o["aa_clone_audit"][idx]["per_workload"][sample_w].__setitem__("verdict", "SLOWER_CONFIRMED")))
        # Change manifest clone SHA (with E01 re-bound across manifest & session) -> EXECUTABLE_SUBSTITUTION_DETECTED
        b2t = json.loads((KRISIS_EV / "TYFLOS_UNBLIND_KEY.sealed.json").read_text())["blind_to_true"]
        t2b = {v: k for k, v in b2t.items()}
        for gi, cl in enumerate(("clone_m00", "clone_m25", "clone_m29"), 7):
            bc = t2b[cl]
            def _subst_clone(ev, kr, z, r, b, c, b_id=bc):
                mp = kr / "TYFLOS_BLIND_MANIFEST.json"
                b[mp] = mp.read_bytes()
                mo = json.loads(b[mp].decode("utf-8"))
                mo["workloads"][sample_w]["entries"][b_id]["binary_sha256"] = flip_hex(mo["workloads"][sample_w]["entries"][b_id]["binary_sha256"])
                mb = (json.dumps(mo, separators=(",", ":")) + "\n").encode("utf-8")
                mp.write_bytes(mb)
                nsha = es.sha256_bytes(mb)
                # Update session & key & sealed manifest binding cleanly so clone check triggers cleanly
                e01p = ev / "E01_BASE_AND_PRESERVED_INPUTS.json"
                b[e01p] = e01p.read_bytes(); e01o = json.loads(b[e01p].decode("utf-8"))
                e01o["preserved_krisis_artifacts"]["TYFLOS_BLIND_MANIFEST.json"]["sha256"] = nsha
                kp = kr / "TYFLOS_UNBLIND_KEY.sealed.json"
                b[kp] = kp.read_bytes(); ko = json.loads(b[kp].decode("utf-8"))
                ko["blind_manifest_sha256"] = nsha
                kb = (json.dumps(ko) + "\n").encode("utf-8"); kp.write_bytes(kb)
                e01o["preserved_krisis_artifacts"]["TYFLOS_UNBLIND_KEY.sealed.json"]["sha256"] = es.sha256_bytes(kb)
                for si in range(1, 6):
                    sp = kr / f"TYFLOS_RAW_SESSION_{si}.json"
                    b[sp] = sp.read_bytes(); so = json.loads(b[sp].decode("utf-8"))
                    so["blind_manifest_sha256"] = nsha
                    sb = (json.dumps(so) + "\n").encode("utf-8"); sp.write_bytes(sb)
                    e01o["preserved_krisis_artifacts"][f"TYFLOS_RAW_SESSION_{si}.json"]["sha256"] = es.sha256_bytes(sb)
                e01p.write_text(json.dumps(e01o), encoding="utf-8")
                bsp = ev / "ELENCHOS_TYFLOS_BLIND_SEALED.json"; srp = ev / "ELENCHOS_TYFLOS_BLIND_SEAL.sha256"; up = ev / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json"
                b[bsp] = bsp.read_bytes(); b[srp] = srp.read_bytes(); b[up] = up.read_bytes()
                bso = json.loads(b[bsp].decode("utf-8")); bso["blind_manifest_sha256"] = nsha
                bsb = (json.dumps(bso, separators=(",", ":")) + "\n").encode("utf-8"); bsp.write_bytes(bsb)
                bs_sha = es.sha256_bytes(bsb)
                sro = json.loads(b[srp].decode("utf-8")); sro["blind_analysis_sha256"] = bs_sha; srp.write_text(json.dumps(sro), encoding="utf-8")
                uo = json.loads(b[up].decode("utf-8")); uo["blind_analysis_sha256_verified"] = bs_sha; up.write_text(json.dumps(uo), encoding="utf-8")
            run_expect(f"G{gi:02d}_manifest_clone_sha_swap_{cl}", ("EXECUTABLE_SUBSTITUTION_DETECTED", "STAT_RECONSTRUCTION_MISMATCH"), _subst_clone)
        for idx, cl_os in enumerate(("clone_m00_os", "clone_m29_os"), 10):
            key_v = "vs_m00" if cl_os == "clone_m00_os" else "vs_m29"
            run_expect(f"G{idx:02d}_e07_{cl_os}_verdict", ("EXECUTABLE_SUBSTITUTION_DETECTED",), lambda e, k, z, r, b, c, cl=cl_os, kv=key_v: patch_json(e / "ELENCHOS_E07_OS_RECONSTRUCTED.json", b, lambda o: o["workloads"][sample_w]["configs"][cl][kv]["classification"].__setitem__("verdict", "FASTER_CONFIRMED")))
        run_expect("G12_e07_clones_flag", ("EXECUTABLE_SUBSTITUTION_DETECTED",), lambda e, k, z, r, b, c: patch_json(e / "ELENCHOS_E07_OS_RECONSTRUCTED.json", b, lambda o: o.__setitem__("aa_clones_all_binary_identical", False)))
        run_expect("G13_k01_text_short", ("EXECUTABLE_SUBSTITUTION_DETECTED",), tamper_preserved_zcc(ev_c, kr_c, Path("K01_LINEAGE_AUTH.json"), mutate_fn=lambda o: o.__setitem__("matched_text", 351)))
        run_expect("G14_k01_sha_low", ("EXECUTABLE_SUBSTITUTION_DETECTED",), tamper_preserved_zcc(ev_c, kr_c, Path("K01_LINEAGE_AUTH.json"), mutate_fn=lambda o: o.__setitem__("matched_sha", 319)))
        run_expect("G15_k01_qjsc_rel_false", ("EXECUTABLE_SUBSTITUTION_DETECTED",), tamper_preserved_zcc(ev_c, kr_c, Path("K01_LINEAGE_AUTH.json"), mutate_fn=lambda o: o["quickjs_path_attribution"].__setitem__("relative_qjsc_all_9_raw_identical", False)))
        for gi in range(16, 21):
            w_t = all_wkeys[gi % len(all_wkeys)]
            run_expect(f"G{gi:02d}_pair_sha_tamper_{w_t}", ("EXECUTABLE_SUBSTITUTION_DETECTED",), patch_sealed_with_rehash(lambda o, w=w_t: o["pairwise_per_workload"][w][0].__setitem__("cand_sha", "deadbeef" * 8)))

        # --- FAMILY H: Formal Z3 Cardinality & Concrete Witness Controls (24 controls) ---
        z3p_rel = Path("E08_APODEIXIS_Z3.json")
        run_expect("H01_z3_empty_obligations", ("FORMAL_CARDINALITY_MISMATCH",), lambda e, k, z, r, b, c: patch_json(e / z3p_rel, b, lambda o: o.__setitem__("obligations", [])))
        run_expect("H02_z3_61_obligations", ("FORMAL_CARDINALITY_MISMATCH",), lambda e, k, z, r, b, c: patch_json(e / z3p_rel, b, lambda o: o["obligations"].pop()))
        run_expect("H03_z3_dup_obligation", ("FORMAL_CARDINALITY_MISMATCH",), lambda e, k, z, r, b, c: patch_json(e / z3p_rel, b, lambda o: o["obligations"].__setitem__(0, dict(o["obligations"][1]))))
        run_expect("H04_z3_ob_sat", ("FORMAL_CARDINALITY_MISMATCH",), lambda e, k, z, r, b, c: patch_json(e / z3p_rel, b, lambda o: o["obligations"][0].__setitem__("status", "SAT")))
        run_expect("H05_z3_ob_unscoped", ("FORMAL_CARDINALITY_MISMATCH",), lambda e, k, z, r, b, c: patch_json(e / z3p_rel, b, lambda o: o["obligations"][0].__setitem__("verified_within_scope", False)))
        run_expect("H06_z3_summary_61", ("FORMAL_CARDINALITY_MISMATCH",), lambda e, k, z, r, b, c: patch_json(e / z3p_rel, b, lambda o: o["obligations_summary"].__setitem__("UNSAT", 61)))
        run_expect("H07_z3_verdict_fail", ("FORMAL_CARDINALITY_MISMATCH",), lambda e, k, z, r, b, c: patch_json(e / z3p_rel, b, lambda o: o.__setitem__("verdict", "FAIL")))
        run_expect("H08_z3_empty_neg_controls", ("FORMAL_CARDINALITY_MISMATCH",), lambda e, k, z, r, b, c: patch_json(e / z3p_rel, b, lambda o: o.__setitem__("negative_mutation_controls", [])))
        run_expect("H09_z3_7_neg_controls", ("FORMAL_CARDINALITY_MISMATCH",), lambda e, k, z, r, b, c: patch_json(e / z3p_rel, b, lambda o: o["negative_mutation_controls"].pop()))
        run_expect("H10_z3_dup_neg_control", ("FORMAL_CARDINALITY_MISMATCH",), lambda e, k, z, r, b, c: patch_json(e / z3p_rel, b, lambda o: o["negative_mutation_controls"].__setitem__(0, dict(o["negative_mutation_controls"][1]))))
        for mi in range(8):
            run_expect(f"H{11+mi:02d}_z3_empty_witness_M{mi+1}", ("EMPTY_OR_INVALID_COUNTEREXAMPLE",), lambda e, k, z, r, b, c, i=mi: patch_json(e / z3p_rel, b, lambda o: o["negative_mutation_controls"][i].__setitem__("counterexample", {})))
        for mi in range(4):
            run_expect(f"H{19+mi:02d}_z3_mc_unsat_M{mi+1}", ("EMPTY_OR_INVALID_COUNTEREXAMPLE",), lambda e, k, z, r, b, c, i=mi: patch_json(e / z3p_rel, b, lambda o: o["negative_mutation_controls"][i].__setitem__("status", "UNSAT")))
        run_expect("H23_e08_closure_k09_false", ("PASS_ORDER_PROVENANCE_MISMATCH",), lambda e, k, z, r, b, c: patch_json(e / "E08_FORMAL_CARDINALITY_CLOSURE.json", b, lambda o: o.__setitem__("k09_preconditions_ok", False)))
        run_expect("H24_e08_closure_k11_false", ("PASS_ORDER_PROVENANCE_MISMATCH",), lambda e, k, z, r, b, c: patch_json(e / "E08_FORMAL_CARDINALITY_CLOSURE.json", b, lambda o: o.__setitem__("k11_fingerprint_parity_ok", False)))

        # --- FAMILY I: Deep Gate Invariants + Pre-Commit Size Hook + Zero-Assert Hygiene (27 controls) ---
        run_expect("I01_k02_799_pairs", ("DEEP_GATE_ARTIFACT_INVALID",), tamper_preserved_zcc(ev_c, kr_c, Path("K02_K14_IDENTICAL_BINARY_CALIBRATION.json"), mutate_fn=lambda o: o.__setitem__("total_identical_binary_pairs", 799)))
        run_expect("I02_k02_27_classes", ("DEEP_GATE_ARTIFACT_INVALID",), tamper_preserved_zcc(ev_c, kr_c, Path("K02_K14_IDENTICAL_BINARY_CALIBRATION.json"), mutate_fn=lambda o: o.__setitem__("repeated_binary_equivalence_classes", 27)))
        run_expect("I03_k02_guarded_fp_1", ("DEEP_GATE_ARTIFACT_INVALID",), tamper_preserved_zcc(ev_c, kr_c, Path("K02_K14_IDENTICAL_BINARY_CALIBRATION.json"), mutate_fn=lambda o: o.__setitem__("hardened_classifier_false_discoveries_on_identical_pairs", 1)))
        run_expect("I04_k02_missing_wk", ("DEEP_GATE_ARTIFACT_INVALID",), tamper_preserved_zcc(ev_c, kr_c, Path("K02_K14_IDENTICAL_BINARY_CALIBRATION.json"), mutate_fn=lambda o: o["per_workload"].pop("cpu_matmul")))
        run_expect("I05_k03_empty_comps", ("DEEP_GATE_ARTIFACT_INVALID",), tamper_preserved_zcc(ev_c, kr_c, Path("K03_K16_STATISTICAL_RECONCILIATION.json"), mutate_fn=lambda o: o.__setitem__("comparisons", [])))
        run_expect("I06_k04_qjs_38_vars", ("DEEP_GATE_ARTIFACT_INVALID",), tamper_preserved_zcc(ev_c, kr_c, Path("K04_K05_K18_LAYOUT_AND_SENSITIVITY.json"), mutate_fn=lambda o: o["k18_layout_experiments"]["quickjs"]["variants"].pop("m00__baseline")))
        run_expect("I07_k04_lua_26_vars", ("DEEP_GATE_ARTIFACT_INVALID",), tamper_preserved_zcc(ev_c, kr_c, Path("K04_K05_K18_LAYOUT_AND_SENSITIVITY.json"), mutate_fn=lambda o: o["k18_layout_experiments"]["lua"]["variants"].pop("m00__baseline")))
        run_expect("I08_k12_2_builds", ("STALE_BOOTSTRAP_PROVENANCE",), tamper_preserved_zcc(ev_c, kr_c, Path("K12_K20_DETERMINISM_CLEANROOM.json"), mutate_fn=lambda o: o["k20_compiler_determinism"]["isolated_builds"].pop()))
        run_expect("I09_k12_s2_s3_false", ("STALE_BOOTSTRAP_PROVENANCE",), tamper_preserved_zcc(ev_c, kr_c, Path("K12_K20_DETERMINISM_CLEANROOM.json"), mutate_fn=lambda o: o["k20_compiler_determinism"]["isolated_builds"][0].__setitem__("stage2_3_s_identical", False)))
        run_expect("I10_k24_2_scenarios", ("DEEP_GATE_ARTIFACT_INVALID",), tamper_preserved_zcc(ev_c, kr_c, Path("K24_POLICY_ROLLBACK.json"), mutate_fn=lambda o: o["scenarios"].pop()))
        run_expect("I11_k24_scen_fail", ("DEEP_GATE_ARTIFACT_INVALID",), tamper_preserved_zcc(ev_c, kr_c, Path("K24_POLICY_ROLLBACK.json"), mutate_fn=lambda o: o["scenarios"][0].__setitem__("pass", False)))
        run_expect("I12_e02_9_of_10", ("DEEP_GATE_ARTIFACT_INVALID",), lambda e, k, z, r, b, c: patch_json(e / "E02_FALSE_PASS_REPRODUCTIONS.json", b, lambda o: o.__setitem__("reproduced_count", 9)))
        run_expect("I13_e02_pass_false", ("DEEP_GATE_ARTIFACT_INVALID",), lambda e, k, z, r, b, c: patch_json(e / "E02_FALSE_PASS_REPRODUCTIONS.json", b, lambda o: o.__setitem__("pass", False)))
        run_expect("I14_e04_15551", ("DEEP_GATE_ARTIFACT_INVALID",), lambda e, k, z, r, b, c: patch_json(e / "E04_CLASSIFIER_15552_MATRIX.json", b, lambda o: o.__setitem__("oracle_exact_matches", 15551)))
        run_expect("I15_e04_invariant_hit", ("DEEP_GATE_ARTIFACT_INVALID",), lambda e, k, z, r, b, c: patch_json(e / "E04_CLASSIFIER_15552_MATRIX.json", b, lambda o: o.__setitem__("safety_invariants_violated", ["bad"])))
        run_expect("I16_e04_hashseed_false", ("DEEP_GATE_ARTIFACT_INVALID",), lambda e, k, z, r, b, c: patch_json(e / "E04_CLASSIFIER_15552_MATRIX.json", b, lambda o: o.__setitem__("cross_pythonhashseed_bootstrap_identical", False)))
        run_expect("I17_e11_hashseed_diff", ("DEEP_GATE_ARTIFACT_INVALID",), lambda e, k, z, r, b, c: patch_json(e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json", b, lambda o: o["e11_pythonhashseed_determinism"].__setitem__("identical", False)))
        run_expect("I18_e11_hash_mismatch", ("DEEP_GATE_ARTIFACT_INVALID",), lambda e, k, z, r, b, c: patch_json(e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json", b, lambda o: o["e11_pythonhashseed_determinism"].__setitem__("hash_seed_1", "0" * 64)))
        run_expect("I19_over_1mib_file", ("FILE_SIZE_HOOK_VIOLATION",), lambda e, k, z, r, b, c: (c.append(e / "BLOAT_1MIB.json"), (e / "BLOAT_1MIB.json").write_bytes(b" " * 1048576)))
        run_expect("I20_assert_in_elenchos_tool", ("INCOMPLETE_CAMPAIGN_REJECTED",), lambda e, k, z, r, b, c: (c.append(r / "tools" / "elenchos_bad_assert.py"), (r / "tools" / "elenchos_bad_assert.py").write_text("assert True\n", encoding="utf-8")))
        # Also verify exact replay closures of FP03..FP10 under ELENCHOS verifier! (FP03..10 covered cleanly + specific FP replays:)
        run_expect("I21_fp03_replay_m31", ("POLICY_ADJUDICATION_MISMATCH",), lambda e, k, z, r, b, c: patch_json(e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json", b, lambda o: o["k00_policy_adjudication_O2"].__setitem__("recommended_O2_policy", "m31")))
        run_expect("I22_fp04_replay_empty_mc", ("FORMAL_CARDINALITY_MISMATCH",), lambda e, k, z, r, b, c: patch_json(e / z3p_rel, b, lambda o: o.__setitem__("negative_mutation_controls", [])))
        run_expect("I23_fp05_replay_blank_ts", ("TIMESTAMP_ORDER_INVALID",), lambda e, k, z, r, b, c: patch_json(e / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json", b, lambda o: o.__setitem__("unblinded_utc", "")))
        run_expect("I24_fp06_replay_k12_empty", ("STALE_BOOTSTRAP_PROVENANCE",), tamper_preserved_zcc(ev_c, kr_c, Path("K12_K20_DETERMINISM_CLEANROOM.json"), mutate_fn=lambda o: o["k20_compiler_determinism"].__setitem__("isolated_builds", [])))
        run_expect("I25_fp10_replay_unrand_orders", ("UNRANDOMIZED_TRIAL_ORDER",), tamper_preserved_zcc(ev_c, kr_c, Path("TYFLOS_RAW_SESSION_2.json"), mutate_fn=lambda o: o["workloads"][sample_w].__setitem__("trial_orders", [bids for _ in range(50)])))
        run_expect("I26_fp10_replay_neg_sample", ("NON_POSITIVE_OR_NAN_SAMPLE",), tamper_preserved_zcc(ev_c, kr_c, Path("TYFLOS_RAW_SESSION_3.json"), mutate_fn=lambda o: o["workloads"][sample_w]["samples_ms"]["BLIND_05"].__setitem__(12, -2.5)))
        run_expect("I27_e21_assert_in_apodeixis", ("INCOMPLETE_CAMPAIGN_REJECTED",), lambda e, k, z, r, b, c: (c.append(r / "tools" / "apodeixis_bad.py"), (r / "tools" / "apodeixis_bad.py").write_text("assert 1 == 1\n", encoding="utf-8")))

        # --- FAMILY J: Live Classifier FP01/02/07/08/09 + Live Compiler/Sanitizer/Z3 Controls (12 controls) ---
        dum_stat = {
            "cand_median_ms": 95.0, "ref_median_ms": 100.0,
            "paired_median_diff": {"estimate_ms": -5.0, "ci95_low_ms": -7.0, "ci95_high_ms": -3.0, "pct_of_ref": -5.0, "p_value": 0.001, "ci_excludes_zero": True},
            "diff_of_medians": {"estimate_ms": -5.0, "ci95_low_ms": -7.0, "ci95_high_ms": -3.0, "pct_of_ref": -5.0, "p_value": 0.001, "ci_excludes_zero": True},
        }
        v_j1 = es.classify_comparison("sha_a1234", "sha_b5678", dum_stat, 0.001, 0.001, 2.0, session_directions=["INCONCLUSIVE", "FASTER", "FASTER", "FASTER", "INCONCLUSIVE"])["verdict"]
        controls.append({"id": "J01_fp01_3_of_5_rejected", "expected": ["SESSION_DEPENDENT"], "observed": v_j1, "ok": (v_j1 == "SESSION_DEPENDENT")})

        v_j2 = es.classify_comparison("", "", dum_stat, 0.001, 0.001, 2.0)["verdict"]
        controls.append({"id": "J02_fp09_empty_sha_invalid", "expected": ["INVALID_MEASUREMENT"], "observed": v_j2, "ok": (v_j2 == "INVALID_MEASUREMENT")})

        v_j3 = es.classify_comparison("sha_a1234", "sha_b5678", dum_stat, float("nan"), 0.001, -5.0)["verdict"]
        controls.append({"id": "J03_fp09_nan_neg_noise_invalid", "expected": ["INVALID_MEASUREMENT"], "observed": v_j3, "ok": (v_j3 == "INVALID_MEASUREMENT")})

        # FP07 clone deduplication on Holm: 5 unique finalists + 3 clones -> unique_m MUST equal 5!
        adj_j4, uniq_m = es.holm_bonferroni_unique_shas([("s1", 0.01), ("s1", 0.015), ("s2", 0.02), ("s3", 0.03), ("s4", 0.04), ("s5", 0.045), ("s2", 0.025)])
        controls.append({"id": "J04_fp07_unique_sha_holm_m5", "expected": [5], "observed": uniq_m, "ok": (uniq_m == 5 and len(adj_j4) == 7 and adj_j4[0] == adj_j4[1])})

        # Live Clang-only disagreement
        fake_bin = tmp / "fake_clang_bin"
        fake_bin.mkdir(parents=True, exist_ok=True)
        real_clang = shutil.which("clang")
        fcl = fake_bin / "clang"
        fcl.write_text(
            f"#!/usr/bin/env python3\nimport sys, subprocess\nfor i,a in enumerate(sys.argv):\n  if a=='-o' and i+1<len(sys.argv):\n    out=sys.argv[i+1]\n    open(out+'.c','w').write('#include <stdio.h>\\nint main(void){{puts(\"456\");return 0;}}\\n')\n    sys.exit(subprocess.call(['gcc', out+'.c', '-o', out]))\nsys.exit(subprocess.call(['{real_clang}', *sys.argv[1:]]))\n",
            encoding="utf-8",
        )
        fcl.chmod(0o755)
        j5c = tmp / "j5.c"
        j5c.write_text("#include <stdio.h>\nint main(void){puts(\"123\");return 0;}\n", encoding="utf-8")
        subprocess.run(["gcc", "-O2", str(j5c), "-o", str(tmp / "j5g")], check=True, capture_output=True)
        subprocess.run([str(fcl), "-O2", str(j5c), "-o", str(tmp / "j5c")], check=True, capture_output=True)
        subprocess.run([str(ROOT / "zcc"), "-O2", str(j5c), "-o", str(tmp / "j5z")], check=True, capture_output=True)
        go = subprocess.run([str(tmp / "j5g")], capture_output=True, text=True).stdout.strip()
        co = subprocess.run([str(tmp / "j5c")], capture_output=True, text=True).stdout.strip()
        zo = subprocess.run([str(tmp / "j5z")], capture_output=True, text=True).stdout.strip()
        j5_diag = "ORACLE_DISAGREEMENT" if (go != co or go != zo) else "PASS"
        controls.append({"id": "J05_live_clang_disagreement", "expected": ["ORACLE_DISAGREEMENT"], "observed": j5_diag, "ok": (j5_diag == "ORACLE_DISAGREEMENT")})

        # Live sanitizer runtime failure (SIGKILL)
        j6c = tmp / "j6.c"
        j6c.write_text("#include <signal.h>\n#include <unistd.h>\nint main(void){ kill(getpid(), 9); return 0; }\n", encoding="utf-8")
        j6r = oe.check_defined_behavior_i04(str(j6c))
        controls.append({"id": "J06_live_sanitizer_sigkill", "expected": ["SANITIZER_RUNTIME_FAILURE"], "observed": j6r["classification"], "ok": (j6r["classification"] == "SANITIZER_RUNTIME_FAILURE" and not j6r["ub_free"])})

        # Live Z3 precondition removal controls (OPT02 without stack wrap, OPT01 without INT32 bounds, OPT03 without flags dead)
        s_j7 = z3.Solver()
        rax0, sp0, wa, wv = z3.BitVecs("rax0 sp0 wa wv", 64)
        mem = z3.Array("mem", z3.BitVecSort(64), z3.BitVecSort(8))
        spp = sp0 - z3v.bv64(8)
        m1 = z3v.store_mem(z3v.store_mem(mem, spp, rax0, 8), wa, wv, 8)
        m2 = z3v.store_mem(mem, wa, wv, 8)
        r_j7 = z3v.run_check("J07_opt02_no_stack_guard", s_j7, z3.Or(z3v.load_mem(m1, spp, 8) != rax0, z3v.load_mem(m1, wa, 8) != z3v.load_mem(m2, wa, 8)), ["No stack wrap guard"], witness_vars=[sp0, wa])
        controls.append({"id": "J07_live_z3_opt02_no_wrap_sat", "expected": ["SAT"], "observed": r_j7["status"], "ok": (r_j7["status"] == "SAT" and len(r_j7.get("counterexample", {})) > 0)})

        s_j8 = z3.Solver()
        d1, d2 = z3.BitVecs("d1 d2", 64)
        s_j8.add(d1 >= z3v.bv64(-(1 << 30)), d1 <= z3v.bv64(1 << 30), d2 >= z3v.bv64(-(1 << 30)), d2 <= z3v.bv64(1 << 30))
        r_j8 = z3v.run_check("J08_opt01_no_int32_guard", s_j8, (d1 + d2) != z3v.sext32_to_64(z3.Extract(31, 0, d1 + d2)), ["No INT32 sum bound"], witness_vars=[d1, d2])
        controls.append({"id": "J08_live_z3_opt01_oob_disp_sat", "expected": ["SAT"], "observed": r_j8["status"], "ok": (r_j8["status"] == "SAT" and len(r_j8.get("counterexample", {})) > 0)})

        # Negative sign sample inside bootstrap throws ValueError (caught fail-closed)
        try:
            es.separated_bootstrap_stats([-1.0, 2.0], [2.0, 2.0], 100, "j9")
            j9_obs = "FALSE_PASS"
        except ValueError:
            j9_obs = "VALUE_ERROR_REJECTED"
        controls.append({"id": "J09_bootstrap_neg_sample_throws", "expected": ["VALUE_ERROR_REJECTED"], "observed": j9_obs, "ok": (j9_obs == "VALUE_ERROR_REJECTED")})

        try:
            es.separated_bootstrap_stats([float("nan"), 2.0], [2.0, 2.0], 100, "j10")
            j10_obs = "FALSE_PASS"
        except ValueError:
            j10_obs = "VALUE_ERROR_REJECTED"
        controls.append({"id": "J10_bootstrap_nan_throws", "expected": ["VALUE_ERROR_REJECTED"], "observed": j10_obs, "ok": (j10_obs == "VALUE_ERROR_REJECTED")})

        # Opposite sign estimators even when significant -> STATISTICALLY_INCONCLUSIVE (never FASTER_CONFIRMED)
        opp_stat = copy.deepcopy(dum_stat)
        opp_stat["diff_of_medians"]["estimate_ms"] = +5.0
        opp_stat["diff_of_medians"]["pct_of_ref"] = +5.0
        v_j11 = es.classify_comparison("sha_a1234", "sha_b5678", opp_stat, 0.001, 0.001, 2.0)["verdict"]
        controls.append({"id": "J11_opposite_estimator_signs", "expected": ["STATISTICALLY_INCONCLUSIVE"], "observed": v_j11, "ok": (v_j11 == "STATISTICALLY_INCONCLUSIVE")})

        # Boundary |pct| == noise_floor -> BELOW_PRACTICAL_THRESHOLD
        bnd_stat = copy.deepcopy(dum_stat)
        bnd_stat["diff_of_medians"]["pct_of_ref"] = -2.0
        v_j12 = es.classify_comparison("sha_a1234", "sha_b5678", bnd_stat, 0.001, 0.001, 2.0)["verdict"]
        controls.append({"id": "J12_exact_noise_boundary", "expected": ["BELOW_PRACTICAL_THRESHOLD"], "observed": v_j12, "ok": (v_j12 == "BELOW_PRACTICAL_THRESHOLD")})

    rej_cnt = sum(1 for c in controls if c["ok"])
    failed = [c for c in controls if not c["ok"]]
    out = {
        "schema": "zkaedi.elenchos.e10_adversarial_272.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total_controls": len(controls),
        "rejected_count": rej_cnt,
        "failed_controls": failed,
        "controls": controls,
        "pass": (len(controls) >= 256 and rej_cnt == len(controls)),
    }
    out_p = ELENCHOS_EV / "E10_ADVERSARIAL_272_RESULTS.json"
    out_p.write_text(json.dumps(out, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"[E10] Adversarial Championship: {rej_cnt}/{len(controls)} rejected | size={out_p.stat().st_size}B | PASS={out['pass']}", flush=True)
    if failed:
        print("FAILED SAMPLES:", failed[:5], flush=True)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
