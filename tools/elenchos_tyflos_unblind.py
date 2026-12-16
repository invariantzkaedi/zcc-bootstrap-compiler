#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI KRISIS II / ELENCHOS OMEGA — Gates E06, E11 & E14:
Unblinds ELENCHOS_TYFLOS_BLIND_SEALED.json strictly after seal verification, verifies 3/3 A/A
clones BINARY_IDENTICAL, diffs verdicts vs KRISIS I (documenting e.g. 3/5 session reclassifications
and unique-SHA Holm adjustments), verifies cross-PYTHONHASHSEED determinism (E11), and applies K00
constitution mechanically for -O2.
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path("/mnt/d/zcc-elenchos-wt")
KRISIS_EV = ROOT / "evidence" / "krisis_omega"
EV_DIR = ROOT / "evidence" / "elenchos_omega"


def main():
    seal_info = json.loads((EV_DIR / "ELENCHOS_TYFLOS_BLIND_SEAL.sha256").read_text(encoding="utf-8"))
    sealed_bytes = (EV_DIR / "ELENCHOS_TYFLOS_BLIND_SEALED.json").read_bytes()
    actual_sha = hashlib.sha256(sealed_bytes).hexdigest()
    if actual_sha != seal_info["blind_analysis_sha256"]:
        raise RuntimeError(f"ELENCHOS sealed analysis SHA mismatch: {actual_sha} != {seal_info['blind_analysis_sha256']}")

    sealed = json.loads(sealed_bytes.decode("utf-8"))
    key_data = json.loads((KRISIS_EV / "TYFLOS_UNBLIND_KEY.sealed.json").read_text(encoding="utf-8"))
    if key_data["blind_manifest_sha256"] != sealed["blind_manifest_sha256"]:
        raise RuntimeError("Unblind key manifest SHA mismatch")

    constitution = json.loads((KRISIS_EV / "K00_POLICY_CONSTITUTION.json").read_text(encoding="utf-8"))
    krisis_unblind = json.loads((KRISIS_EV / "TYFLOS_UNBLIND_REPORT.json").read_text(encoding="utf-8"))

    b2t = key_data["blind_to_true"]
    t2b = {v: k for k, v in b2t.items()}

    revealed_rankings = [{"true_id": b2t[r["blind_id"]], **r} for r in sealed["blind_rankings_all11"]]

    aa_clone_audit = []
    for clone_name, src_name in key_data["clones"].items():
        b_clone, b_src = t2b[clone_name], t2b[src_name]
        agg_e = [p for p in sealed["pairwise_all11_aggregate"] if p["cand"] == b_clone and p["ref"] == b_src][0]
        w_verd = {}
        for w, plist in sealed["pairwise_per_workload"].items():
            we = [p for p in plist if p["cand"] == b_clone and p["ref"] == b_src][0]
            w_verd[w] = {"verdict": we["classification"]["verdict"], "pooled_sym_abs_pct": we["pooled"]["sym_abs_pct_diff"]}
        aa_clone_audit.append({
            "clone": clone_name, "source": src_name,
            "aggregate_verdict": agg_e["classification"]["verdict"],
            "aggregate_sym_abs_pct": agg_e["pooled"]["sym_abs_pct_diff"],
            "per_workload": w_verd,
        })

    finalists = key_data["finalists"]

    def extract_vs(ref_true: str):
        b_ref = t2b[ref_true]
        out = {}
        for fn in finalists:
            if fn == ref_true:
                continue
            bfn = t2b[fn]
            agg = [p for p in sealed["pairwise_all11_aggregate"] if p["cand"] == bfn and p["ref"] == b_ref][0]
            per_w = {}
            for w, plist in sealed["pairwise_per_workload"].items():
                we = [p for p in plist if p["cand"] == bfn and p["ref"] == b_ref][0]
                per_w[w] = {
                    "verdict": we["classification"]["verdict"],
                    "reason": we["classification"]["reason"],
                    "holm_family_unique_shas": we["holm_family_unique_shas"],
                    "paired_median_diff": we["pooled"]["paired_median_diff"],
                    "diff_of_medians": we["pooled"]["diff_of_medians"],
                    "p_holm_paired": we["p_holm_paired"],
                    "p_holm_diff_med": we["p_holm_diff_med"],
                    "session_directions": we["session_directions"],
                }
            out[fn] = {
                "aggregate_verdict": agg["classification"],
                "aggregate_holm_unique_shas": agg["holm_family_unique_shas"],
                "aggregate_pooled": agg["pooled"],
                "aggregate_p_holm_paired": agg["p_holm_paired"],
                "aggregate_p_holm_diff_med": agg["p_holm_diff_med"],
                "aggregate_session_directions": agg["session_directions"],
                "per_workload": per_w,
            }
        return out

    vs_m00 = extract_vs("m00")
    vs_m25 = extract_vs("m25")

    # Compare verdicts against KRISIS I cleanly to document exact deltas caused by fixing FP01/FP02/FP07
    verdict_deltas = []
    for fn in finalists:
        if fn == "m00":
            continue
        k_agg = krisis_unblind["finalists_vs_m00"][fn]["aggregate_verdict"]["verdict"]
        e_agg = vs_m00[fn]["aggregate_verdict"]["verdict"]
        if k_agg != e_agg:
            verdict_deltas.append({"scope": "all11_aggregate", "config": fn, "krisis_i": k_agg, "elenchos": e_agg})
        for w, wv in vs_m00[fn]["per_workload"].items():
            k_w = krisis_unblind["finalists_vs_m00"][fn]["per_workload"][w]["verdict"]
            e_w = wv["verdict"]
            if k_w != e_w:
                verdict_deltas.append({"scope": w, "config": fn, "krisis_i": k_w, "elenchos": e_w, "session_directions": wv["session_directions"]})

    # Constitutional -O2 adjudication
    challengers = [
        fn for fn, d in vs_m25.items()
        if d["aggregate_verdict"]["verdict"] == "FASTER_CONFIRMED"
        and not any(wv["verdict"] == "SLOWER_CONFIRMED" for wv in d["per_workload"].values())
    ]
    if challengers:
        best = min(challengers, key=lambda fn: [r["all11_pooled_median_ms"] for r in revealed_rankings if r["true_id"] == fn][0])
        pol = {"recommended_O2_policy": best, "incumbent": "m25", "action": "REPLACE_INCUMBENT"}
    else:
        pol = {
            "recommended_O2_policy": "m25",
            "incumbent": "m25",
            "action": "PRESERVE_INCUMBENT_M25",
            "reason": "No challenger achieved FASTER_CONFIRMED vs m25 on all11 aggregate under strict ELENCHOS classification; retain incumbent m25 per K00.",
        }

    # Verify cross-PYTHONHASHSEED determinism (E11)
    print("[E11] Testing cross-PYTHONHASHSEED determinism on full TYFLOS blind analysis...", flush=True)
    h1 = subprocess.check_output(
        ["/home/ZKAEDI/.venv/bin/python", "-O", "-B", str(ROOT / "tools" / "elenchos_tyflos_reanalyze.py"), "--canonical-only-stdout"],
        env={**os.environ, "PYTHONHASHSEED": "1"}, text=True, timeout=360,
    ).strip().splitlines()[-1]
    h2 = subprocess.check_output(
        ["/home/ZKAEDI/.venv/bin/python", "-O", "-B", str(ROOT / "tools" / "elenchos_tyflos_reanalyze.py"), "--canonical-only-stdout"],
        env={**os.environ, "PYTHONHASHSEED": "424242"}, text=True, timeout=360,
    ).strip().splitlines()[-1]
    e11_det = (len(h1) == 64 and h1 == h2)

    report = {
        "schema": "zkaedi.elenchos.tyflos_unblind_report.v2",
        "unblinded_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "blind_analysis_sha256_verified": actual_sha,
        "blind_to_true": b2t,
        "revealed_rankings_all11": revealed_rankings,
        "revealed_pareto_frontiers": {
            "runtime_vs_size": [b2t[b] for b in sealed["blind_pareto_frontiers"]["runtime_vs_size"]],
            "geomean_vs_size": [b2t[b] for b in sealed["blind_pareto_frontiers"]["geomean_vs_size"]],
        },
        "aa_noise_calibration": sealed["aa_noise_calibration"],
        "aa_clone_audit": aa_clone_audit,
        "finalists_vs_m00": vs_m00,
        "finalists_vs_m25": vs_m25,
        "verdict_deltas_vs_krisis_i": verdict_deltas,
        "k00_policy_adjudication_O2": pol,
        "e11_pythonhashseed_determinism": {"hash_seed_1": h1, "hash_seed_424242": h2, "identical": e11_det},
        "experimental_gating_note": constitution["experimental_gating_policy"],
        "pass": bool(
            e11_det
            and all(a["aggregate_verdict"] == "BINARY_IDENTICAL" and all(wv["verdict"] == "BINARY_IDENTICAL" for wv in a["per_workload"].values()) for a in aa_clone_audit)
        ),
    }
    (EV_DIR / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"[ELENCHOS E06/E11] PASS={report['pass']} | O2={pol['recommended_O2_policy']} | Verdict deltas vs KRISIS I={len(verdict_deltas)}", flush=True)
    for vd in verdict_deltas:
        print("  DELTA:", vd, flush=True)
    if not report["pass"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
