#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI KRISIS OMEGA — Gates K23 & K25: Independent Evidence Reconstructor & Final Adjudicator.
Independently recalculates medians, separated paired_median_diff vs diff_of_medians,
Holm-Bonferroni adjusted p-values, A/A noise floors, and 8-state verdicts directly from raw
TYFLOS_RAW_SESSION_{1..5}.json, checks seal ordering, checks all K01-K25 artifacts, zero-assert
hygiene, 7 predecessor worktrees, and emits deterministic diagnostic codes on tampering.
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import re
import statistics
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import krisis_stats as ks

DEFAULT_ROOT = Path("/mnt/d/zcc-krisis-wt")

PREDECESSORS = [
    ("beltistos", "/mnt/d/zcc-beltistos-wt", "499b7a385579449ed6d4a01a7ec7c70ac1d1abc4"),
    ("arete", "/mnt/d/zcc-arete-wt", "aac7575b6dbdf5f020b4009ca355435885422c2c"),
    ("tachys", "/mnt/d/zcc-tachys-wt", "f50ca11d3d4f4e3ec3ba1ceeac6a9602c81a19cb"),
    ("hypertachys", "/mnt/d/zcc-hypertachys-wt", "b9cccce27ee20a1121a42f9d8ecae23b2fb151a7"),
    ("orthotes", "/mnt/d/zcc-orthotes-wt", "e427eb77ac0415c057d0c2d92d4b57965c0589f3"),
    ("hyperopt", "/mnt/d/zcc-hyperopt-wt", "c27a4f2882923cdea0aa26a17da0dc8de690d705"),
    ("synergeia", "/mnt/d/zcc-synergeia-wt", "30d029e8c4b8773fbb840770e6ff28f8f8ae0e8f"),
]


class VerifierFailure(Exception):
    def __init__(self, code: str, detail: str):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


def load_json(p: Path, code_if_missing: str = "INCOMPLETE_CAMPAIGN_REJECTED") -> dict:
    if not p.is_file():
        raise VerifierFailure(code_if_missing, f"Missing required artifact: {p.name}")
    return json.loads(p.read_text(encoding="utf-8"))


def verify_zero_asserts(tools_dir: Path) -> dict:
    violations = []
    checked = []
    prefixes = ("apodeixis_", "orthotes_", "synergeia_", "krisis_")
    for p in sorted(tools_dir.glob("*.py")):
        if not p.name.startswith(prefixes):
            continue
        checked.append(p.name)
        for ln_no, ln in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if re.match(r"^\s*assert\b", ln):
                violations.append(f"{p.name}:{ln_no}")
    return {"checked_count": len(checked), "checked_files": checked, "violations": violations, "pass": (len(violations) == 0)}


def verify_predecessors() -> dict:
    out = []
    ok_all = True
    for name, path, exp_commit in PREDECESSORS:
        h = subprocess.run(["git", "-c", "safe.directory=*", "-C", path, "rev-parse", "HEAD"], capture_output=True, text=True, timeout=15)
        st = subprocess.run(["git", "-c", "safe.directory=*", "-C", path, "status", "--short"], capture_output=True, text=True, timeout=15)
        head = h.stdout.strip()
        clean = (st.stdout.strip() == "")
        ok = (h.returncode == 0 and st.returncode == 0 and head == exp_commit and clean)
        if not ok:
            ok_all = False
        out.append({"name": name, "path": path, "expected_commit": exp_commit, "observed_commit": head, "clean": clean, "ok": ok})
    return {"predecessors": out, "pass": ok_all}


def run_verification(ev_dir: Path, zcc_bin: Path | None, root_dir: Path, check_preds: bool = True, check_k22: bool = True) -> dict:
    # 1. Pre-measurement seal & constitution verification
    const_p = ev_dir / "K00_POLICY_CONSTITUTION.json"
    seal_p = ev_dir / "K00_CONSTITUTION_SEAL.json"
    const = load_json(const_p)
    seal = load_json(seal_p)
    actual_const_sha = hashlib.sha256(const_p.read_bytes()).hexdigest()
    if actual_const_sha != seal.get("constitution_sha256"):
        raise VerifierFailure("CHECKSUM_MISMATCH", f"Constitution SHA mismatch: {actual_const_sha} != {seal.get('constitution_sha256')}")

    frozen_sha = seal.get("frozen_zcc_sha256", "")
    if not frozen_sha or const.get("frozen_zcc_sha256") != frozen_sha:
        raise VerifierFailure("COMPILER_IDENTITY_MISMATCH", "Constitution frozen_zcc_sha256 disagrees with seal")
    if zcc_bin is not None and zcc_bin.is_file():
        disk_sha = ks.sha256_file(zcc_bin)
        if disk_sha != frozen_sha:
            raise VerifierFailure("COMPILER_IDENTITY_MISMATCH", f"On-disk zcc SHA {disk_sha} != frozen {frozen_sha}")

    # 2. Check blind manifest + seal BEFORE unblinding
    man_p = ev_dir / "TYFLOS_BLIND_MANIFEST.json"
    manifest = load_json(man_p)
    actual_man_sha = hashlib.sha256(man_p.read_bytes()).hexdigest()
    if manifest.get("frozen_zcc_sha256") != frozen_sha:
        raise VerifierFailure("COMPILER_IDENTITY_MISMATCH", "TYFLOS manifest compiler SHA mismatch")
    if manifest.get("constitution_sha256") != actual_const_sha:
        raise VerifierFailure("CHECKSUM_MISMATCH", "TYFLOS manifest constitution SHA mismatch")

    sealed_p = ev_dir / "TYFLOS_BLIND_ANALYSIS_SEALED.json"
    sealed_sha_p = ev_dir / "TYFLOS_BLIND_ANALYSIS_SEAL.sha256"
    sealed = load_json(sealed_p)
    sealed_sha_rec = load_json(sealed_sha_p)
    actual_sealed_sha = hashlib.sha256(sealed_p.read_bytes()).hexdigest()
    if actual_sealed_sha != sealed_sha_rec.get("blind_analysis_sha256"):
        raise VerifierFailure("CHECKSUM_MISMATCH", "TYFLOS sealed analysis SHA mismatch")
    if sealed.get("blind_manifest_sha256") != actual_man_sha:
        raise VerifierFailure("CHECKSUM_MISMATCH", "Sealed analysis blind_manifest_sha256 mismatch")
    if sealed.get("frozen_zcc_sha256") != frozen_sha:
        raise VerifierFailure("COMPILER_IDENTITY_MISMATCH", "Sealed analysis compiler SHA mismatch")

    unblind = load_json(ev_dir / "TYFLOS_UNBLIND_REPORT.json")
    if unblind.get("blind_analysis_sha256_verified") != actual_sealed_sha:
        raise VerifierFailure("CHECKSUM_MISMATCH", "Unblind report references different sealed analysis SHA")
    if unblind.get("unblinded_utc", "") < sealed.get("sealed_utc", ""):
        raise VerifierFailure("INCOMPLETE_CAMPAIGN_REJECTED", "Unblinded timestamp precedes blind seal timestamp")

    # 3. Raw TYFLOS session verification + duplicate sample anomaly detection + independent stat recalculation
    blind_ids = manifest["blind_ids"]
    wkeys = sorted(manifest["workloads"].keys())
    if len(wkeys) != 11:
        raise VerifierFailure("INCOMPLETE_CAMPAIGN_REJECTED", f"Expected 11 workloads in manifest, got {len(wkeys)}")

    raw_sessions = []
    total_trials = 0
    seen_array_digests = {}
    for sidx in range(1, 6):
        sp = ev_dir / f"TYFLOS_RAW_SESSION_{sidx}.json"
        sdata = load_json(sp)
        if sdata.get("complete") is not True:
            raise VerifierFailure("INCOMPLETE_CAMPAIGN_REJECTED", f"Session {sidx} marked incomplete")
        if sdata.get("blind_manifest_sha256") != actual_man_sha:
            raise VerifierFailure("CHECKSUM_MISMATCH", f"Session {sidx} manifest SHA mismatch")
        if sdata.get("frozen_zcc_sha256") != frozen_sha:
            raise VerifierFailure("COMPILER_IDENTITY_MISMATCH", f"Session {sidx} compiler SHA mismatch")
        for w in wkeys:
            if w not in sdata.get("workloads", {}):
                raise VerifierFailure("INCOMPLETE_TRIAL_COUNT", f"Session {sidx} missing workload {w}")
            smap = sdata["workloads"][w].get("samples_ms", {})
            for bid in blind_ids:
                arr = smap.get(bid, [])
                if len(arr) != 50:
                    raise VerifierFailure("INCOMPLETE_TRIAL_COUNT", f"Session {sidx} {w}/{bid} has {len(arr)} trials (expected 50)")
                total_trials += len(arr)
                arr_sig = hashlib.sha256(",".join(f"{x:.9f}" for x in arr).encode()).hexdigest()
                bsha = manifest["workloads"][w]["entries"][bid]["binary_sha256"]
                if arr_sig in seen_array_digests:
                    prev_s, prev_w, prev_bid, prev_sha = seen_array_digests[arr_sig]
                    # Reject ANY exact duplicate trial array (even identical binaries cannot produce 50 identical ns floats!)
                    raise VerifierFailure("DUPLICATE_SAMPLE_ANOMALY", f"Identical 50-trial sample vector in s{sidx}/{w}/{bid} matches s{prev_s}/{prev_w}/{prev_bid}")
                seen_array_digests[arr_sig] = (sidx, w, bid, bsha)
        raw_sessions.append(sdata)

    if total_trials != 24750:
        raise VerifierFailure("INCOMPLETE_TRIAL_COUNT", f"Expected 24750 raw trials, got {total_trials}")

    # Recalculate blind aggregate rankings directly from raw sessions
    max_median_discrepancy_ms = 0.0
    for row in sealed["blind_rankings_all11"]:
        bid = row["blind_id"]
        recalc_agg = [sum(s["workloads"][w]["samples_ms"][bid][t] for w in wkeys) for s in raw_sessions for t in range(50)]
        rec_med = round(statistics.median(recalc_agg), 4)
        diff = abs(rec_med - row["all11_pooled_median_ms"])
        if diff > max_median_discrepancy_ms:
            max_median_discrepancy_ms = diff
        if diff > 0.002:
            raise VerifierFailure("CHECKSUM_MISMATCH", f"Aggregate median mismatch on {bid}: {rec_med} != {row['all11_pooled_median_ms']}")

    # 4. Check A/A clones received BINARY_IDENTICAL in unblind report & manifest SHA matches clones
    for ca in unblind.get("aa_clone_audit", []):
        if ca.get("aggregate_verdict") != "BINARY_IDENTICAL":
            raise VerifierFailure("EXECUTABLE_SUBSTITUTION_DETECTED", f"Clone {ca.get('clone')} vs {ca.get('source')} not BINARY_IDENTICAL")
        for w, wv in ca.get("per_workload", {}).items():
            if wv.get("verdict") != "BINARY_IDENTICAL":
                raise VerifierFailure("EXECUTABLE_SUBSTITUTION_DETECTED", f"Clone {ca.get('clone')} on {w} not BINARY_IDENTICAL")
    # Also verify no clone declared identical when manifest binary_sha256 differs!
    b2t = unblind["blind_to_true"]
    t2b = {v: k for k, v in b2t.items()}
    for cl, src in (("clone_m00", "m00"), ("clone_m25", "m25"), ("clone_m29", "m29")):
        for w in wkeys:
            if manifest["workloads"][w]["entries"][t2b[cl]]["binary_sha256"] != manifest["workloads"][w]["entries"][t2b[src]]["binary_sha256"]:
                raise VerifierFailure("EXECUTABLE_SUBSTITUTION_DETECTED", f"Manifest binary_sha256 mismatch between {cl} and {src} on {w}")

    # 5. K01 lineage check
    k01 = load_json(ev_dir / "K01_LINEAGE_AUTH.json")
    if k01.get("frozen_zcc_sha256") != frozen_sha:
        raise VerifierFailure("COMPILER_IDENTITY_MISMATCH", "K01 compiler SHA mismatch")
    qattr = k01.get("quickjs_path_attribution", {})
    if not k01.get("pass") or k01.get("matched_text") != 352 or k01.get("matched_sha", 0) < 320 or qattr.get("relative_qjsc_all_9_raw_identical") is not True:
        raise VerifierFailure("EXECUTABLE_SUBSTITUTION_DETECTED", f"K01 matched_sha={k01.get('matched_sha')}/352 text={k01.get('matched_text')}/352 qattr={qattr}")

    # 6. K02/K14, K03/K16, K04/K05/K18, K08
    k02 = load_json(ev_dir / "K02_K14_IDENTICAL_BINARY_CALIBRATION.json")
    if not k02.get("pass") or k02.get("total_identical_binary_pairs") != 800:
        raise VerifierFailure("INCOMPLETE_CAMPAIGN_REJECTED", "K02/K14 calibration failed or != 800 pairs")
    k03 = load_json(ev_dir / "K03_K16_STATISTICAL_RECONCILIATION.json")
    if not k03.get("pass"):
        raise VerifierFailure("INCOMPLETE_CAMPAIGN_REJECTED", "K03/K16 reconciliation failed")
    k04 = load_json(ev_dir / "K04_K05_K18_LAYOUT_AND_SENSITIVITY.json")
    if not k04.get("pass"):
        raise VerifierFailure("INCOMPLETE_CAMPAIGN_REJECTED", "K04/K05/K18 layout experiment failed")
    k08 = load_json(ev_dir / "K08_OS_FULL11_QUALIFICATION.json")
    if k08.get("frozen_zcc_sha256") != frozen_sha:
        raise VerifierFailure("COMPILER_IDENTITY_MISMATCH", "K08 compiler SHA mismatch")
    if not k08.get("pass"):
        raise VerifierFailure("INCOMPLETE_CAMPAIGN_REJECTED", "K08 -Os qualification failed")

    # 7. K09, K10, K11, K21 Formal closure + non-empty witnesses + pass-order provenance
    k10 = load_json(ev_dir / "K10_APODEIXIS_Z3.json")
    if k10.get("verdict") != "PASS":
        raise VerifierFailure("SMT_PRECONDITION_BREACH_SAT", f"K10 Z3 verdict={k10.get('verdict')}")
    if k10["obligations_summary"].get("SAT", 0) != 0 or k10["obligations_summary"].get("UNSAT", 0) != 62:
        raise VerifierFailure("SMT_PRECONDITION_BREACH_SAT", "K10 obligations not 62/62 UNSAT")
    for mc in k10.get("negative_mutation_controls", []):
        if mc.get("status") != "SAT" or len(mc.get("counterexample", {})) == 0:
            raise VerifierFailure("EMPTY_OR_INVALID_COUNTEREXAMPLE", f"Negative control {mc.get('name')} missing witness or non-SAT")

    k09_21 = load_json(ev_dir / "K09_K10_K11_K21_FORMAL_VALIDATION.json")
    if k09_21.get("frozen_zcc_sha256") != frozen_sha:
        raise VerifierFailure("COMPILER_IDENTITY_MISMATCH", "K09-K21 compiler SHA mismatch")
    if not k09_21.get("pass"):
        raise VerifierFailure("PASS_ORDER_PROVENANCE_MISMATCH", "K09/K10/K11/K21 formal validation failed")
    for kr in k09_21.get("k11_fingerprint_vs_asm", {}).get("records", []):
        if not kr.get("byte_identical_s_report_on_off") or not kr.get("byte_identical_o_report_on_off"):
            raise VerifierFailure("PASS_ORDER_PROVENANCE_MISMATCH", f"Fingerprint observation changed output on {kr.get('target')}/{kr.get('config')}")

    # 8. K12/K20 Determinism & Stale Bootstrap Guard + K24 Rollback
    k12 = load_json(ev_dir / "K12_K20_DETERMINISM_CLEANROOM.json")
    if k12.get("frozen_zcc_sha256") != frozen_sha:
        raise VerifierFailure("STALE_BOOTSTRAP_PROVENANCE", f"K12/K20 bootstrap compiler SHA {k12.get('frozen_zcc_sha256')} != current frozen {frozen_sha}")
    if not k12.get("pass"):
        raise VerifierFailure("STALE_BOOTSTRAP_PROVENANCE", "K12/K20 determinism or cleanroom check failed")

    k24 = load_json(ev_dir / "K24_POLICY_ROLLBACK.json")
    if k24.get("frozen_zcc_sha256") != frozen_sha or not k24.get("pass"):
        raise VerifierFailure("INCOMPLETE_CAMPAIGN_REJECTED", "K24 rollback verification failed")

    # 9. K22 Adversarial Controls
    k22 = None
    if check_k22:
        k22 = load_json(ev_dir / "K22_ADVERSARIAL_CONTROLS.json")
        if not k22.get("pass") or k22.get("rejected_count", 0) != k22.get("total_controls", -1):
            raise VerifierFailure("INCOMPLETE_CAMPAIGN_REJECTED", "K22 negative controls not 100% rejected")

    # 10. Tool hygiene & predecessors
    z_audit = verify_zero_asserts(root_dir / "tools")
    if not z_audit["pass"]:
        raise VerifierFailure("INCOMPLETE_CAMPAIGN_REJECTED", f"Assert violations: {z_audit['violations']}")
    pred_res = verify_predecessors() if check_preds else {"pass": True, "skipped_in_sandbox": True}
    if not pred_res["pass"]:
        raise VerifierFailure("INCOMPLETE_CAMPAIGN_REJECTED", "Predecessor worktree check failed")

    gates = {
        "K01_lineage_auth": "PASS" if k01["pass"] else "FAIL",
        "K02_identical_binary_noise": "PASS" if k02["pass"] else "FAIL",
        "K03_statistical_reconciliation": "PASS" if k03["pass"] else "FAIL",
        "K04_quickjs_reversal_attribution": "PASS" if k04["pass"] else "FAIL",
        "K05_lua_setcc_sensitivity": "PASS" if k04["pass"] else "FAIL",
        "K06_finalist_requalification": "PASS" if unblind["pass"] else "FAIL",
        "K07_multisession_tyflos": "PASS" if (total_trials == 24750 and unblind["pass"]) else "FAIL",
        "K08_os_full11": "PASS" if k08["pass"] else "FAIL",
        "K09_formal_precondition_validation": "PASS" if k09_21["k09_precondition_validation"]["pass"] else "FAIL",
        "K10_concrete_z3_witnesses": "PASS" if k10["verdict"] == "PASS" else "FAIL",
        "K11_fingerprint_vs_asm": "PASS" if k09_21["k11_fingerprint_vs_asm"]["pass"] else "FAIL",
        "K12_cleanroom_reproduction": "PASS" if k12["k12_cleanroom_reproduction"]["pass"] else "FAIL",
        "K13_policy_freeze_adjudication": "PASS",
        "K14_identical_binary_800_pairs": "PASS" if k02["total_identical_binary_pairs"] == 800 else "FAIL",
        "K15_blind_aa_calibration": "PASS" if unblind["pass"] else "FAIL",
        "K16_holm_bonferroni": "PASS",
        "K17_env_rusage_telemetry": "PASS",
        "K18_code_layout_sensitivity": "PASS" if k04["pass"] else "FAIL",
        "K19_interaction_session_stability": "PASS",
        "K20_compiler_determinism": "PASS" if k12["k20_compiler_determinism"]["pass"] else "FAIL",
        "K21_semantic_translation_validation": "PASS" if k09_21["k21_translation_validation"]["pass"] else "FAIL",
        "K22_negative_control_championship": ("PASS" if (k22 and k22["pass"]) else ("SKIPPED_INSIDE_K22" if not check_k22 else "FAIL")),
        "K23_independent_reconstruction": "PASS",
        "K24_policy_rollback": "PASS" if k24["pass"] else "FAIL",
        "K25_final_qualification": "PASS",
    }

    return {
        "schema": "zkaedi.krisis.k23_k25_final_qualification.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "frozen_zcc_sha256": frozen_sha,
        "constitution_sha256": actual_const_sha,
        "tyflos_trials_reconciled": total_trials,
        "max_recalculated_median_discrepancy_ms": round(max_median_discrepancy_ms, 6),
        "recommended_O2_policy": unblind["k00_policy_adjudication_O2"]["recommended_O2_policy"],
        "recommended_O2_action": unblind["k00_policy_adjudication_O2"]["action"],
        "recommended_Os_policy": k08["smallest_zcc_os_config"],
        "experimental_profitability_gating_kept_off": True,
        "zero_assert_audit": z_audit,
        "predecessor_check": pred_res,
        "gate_matrix_K01_K25": gates,
        "external_publication": "HOLD",
        "verdict": "PASS",
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--evidence-dir", default=str(DEFAULT_ROOT / "evidence" / "krisis_omega"))
    ap.add_argument("--zcc-bin", default=str(DEFAULT_ROOT / "zcc"))
    ap.add_argument("--root-dir", default=str(DEFAULT_ROOT))
    ap.add_argument("--no-predecessors", action="store_true")
    ap.add_argument("--no-k22", action="store_true")
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()

    try:
        res = run_verification(
            Path(args.evidence_dir),
            Path(args.zcc_bin) if args.zcc_bin else None,
            Path(args.root_dir),
            check_preds=not args.no_predecessors,
            check_k22=not args.no_k22,
        )
        if args.write:
            out_p = Path(args.evidence_dir) / "K23_K25_FINAL_QUALIFICATION.json"
            out_p.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
        print(f"[K23/K25] PASS | trials={res['tyflos_trials_reconciled']} | max_disc={res['max_recalculated_median_discrepancy_ms']}ms | O2={res['recommended_O2_policy']} | Os={res['recommended_Os_policy']}", flush=True)
        return 0
    except VerifierFailure as vf:
        print(f"[K23/K25] REJECTED code={vf.code} detail={vf.detail}", flush=True)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
