#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI KRISIS OMEGA / TYFLOS — Strict Unblinder & K00 Constitutional Policy Adjudicator.
Verifies seal on TYFLOS_BLIND_ANALYSIS_SEALED.json BEFORE opening TYFLOS_UNBLIND_KEY.sealed.json,
reveals blind IDs without altering any sealed statistics/rankings, audits 100% of A/A clones,
and applies K00_POLICY_CONSTITUTION.json mechanically for the -O2 recommendation.
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import datetime
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path("/mnt/d/zcc-krisis-wt")
EV_DIR = ROOT / "evidence" / "krisis_omega"


def main():
    seal_info = json.loads((EV_DIR / "TYFLOS_BLIND_ANALYSIS_SEAL.sha256").read_text(encoding="utf-8"))
    sealed_bytes = (EV_DIR / "TYFLOS_BLIND_ANALYSIS_SEALED.json").read_bytes()
    actual_sha = hashlib.sha256(sealed_bytes).hexdigest()
    if actual_sha != seal_info["blind_analysis_sha256"]:
        raise RuntimeError(f"TYFLOS sealed analysis tampered: {actual_sha} != {seal_info['blind_analysis_sha256']}")

    sealed = json.loads(sealed_bytes.decode("utf-8"))
    key_data = json.loads((EV_DIR / "TYFLOS_UNBLIND_KEY.sealed.json").read_text(encoding="utf-8"))
    if key_data["blind_manifest_sha256"] != sealed["blind_manifest_sha256"]:
        raise RuntimeError("Unblind key manifest SHA mismatch")

    constitution = json.loads((EV_DIR / "K00_POLICY_CONSTITUTION.json").read_text(encoding="utf-8"))
    b2t = key_data["blind_to_true"]
    t2b = {v: k for k, v in b2t.items()}

    # Reveal rankings cleanly
    revealed_rankings = []
    for r in sealed["blind_rankings_all11"]:
        bid = r["blind_id"]
        revealed_rankings.append({"true_id": b2t[bid], **r})

    # Verify 100% of identical-binary clones receive BINARY_IDENTICAL against their source
    aa_clone_audit = []
    for clone_name, src_name in key_data["clones"].items():
        b_clone, b_src = t2b[clone_name], t2b[src_name]
        agg_entry = [p for p in sealed["pairwise_all11_aggregate"] if p["cand"] == b_clone and p["ref"] == b_src][0]
        w_verdicts = {}
        for w, plist in sealed["pairwise_per_workload"].items():
            we = [p for p in plist if p["cand"] == b_clone and p["ref"] == b_src][0]
            w_verdicts[w] = {
                "verdict": we["classification"]["verdict"],
                "pooled_sym_abs_pct": we["pooled"]["sym_abs_pct_diff"],
            }
        aa_clone_audit.append({
            "clone": clone_name, "source": src_name,
            "aggregate_verdict": agg_entry["classification"]["verdict"],
            "aggregate_sym_abs_pct": agg_entry["pooled"]["sym_abs_pct_diff"],
            "per_workload": w_verdicts,
        })

    # Finalists vs m00 and vs m25 (incumbent) across aggregate and per-workload
    finalists = key_data["finalists"]
    b_m00 = t2b["m00"]
    b_m25 = t2b["m25"]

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
                    "paired_median_diff": we["pooled"]["paired_median_diff"],
                    "diff_of_medians": we["pooled"]["diff_of_medians"],
                    "p_holm_paired": we["p_holm_paired"],
                    "p_holm_diff_med": we["p_holm_diff_med"],
                    "session_directions": we["session_directions"],
                }
            out[fn] = {
                "aggregate_verdict": agg["classification"],
                "aggregate_pooled": agg["pooled"],
                "aggregate_p_holm_paired": agg["p_holm_paired"],
                "aggregate_p_holm_diff_med": agg["p_holm_diff_med"],
                "aggregate_session_directions": agg["session_directions"],
                "per_workload": per_w,
            }
        return out

    vs_m00 = extract_vs("m00")
    vs_m25 = extract_vs("m25")

    # Apply K00 constitution mechanically for -O2 recommendation
    # Incumbent is m25. Replace m25 ONLY if another finalist achieves FASTER_CONFIRMED vs m25 on all11_aggregate
    # without SLOWER_CONFIRMED on any major workload.
    challengers_faster_confirmed = [
        fn for fn, d in vs_m25.items()
        if d["aggregate_verdict"]["verdict"] == "FASTER_CONFIRMED"
        and not any(wv["verdict"] == "SLOWER_CONFIRMED" for wv in d["per_workload"].values())
    ]
    if challengers_faster_confirmed:
        # Pick smallest aggregate pooled median among qualifying challengers
        best = min(challengers_faster_confirmed, key=lambda fn: [r["all11_pooled_median_ms"] for r in revealed_rankings if r["true_id"] == fn][0])
        policy_decision = {
            "recommended_O2_policy": best,
            "incumbent": "m25",
            "action": "REPLACE_INCUMBENT",
            "reason": f"{best} achieved FASTER_CONFIRMED vs m25 on all11 aggregate with zero SLOWER_CONFIRMED workloads.",
        }
    else:
        policy_decision = {
            "recommended_O2_policy": "m25",
            "incumbent": "m25",
            "action": "PRESERVE_INCUMBENT_M25",
            "reason": "No challenger achieved unreversed FASTER_CONFIRMED vs incumbent m25 under K00 constitution without regressions; per K00 incumbent preservation rule, retain m25.",
        }

    # Check if m25 itself has any SESSION_DEPENDENT or SLOWER_CONFIRMED workloads vs m00 (documented explicitly)
    m25_flags = {
        w: wv["verdict"] for w, wv in vs_m00["m25"]["per_workload"].items()
    }
    report = {
        "schema": "zkaedi.krisis.tyflos_unblind_report.v1",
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
        "m25_per_workload_verdicts_vs_m00": m25_flags,
        "k00_policy_adjudication_O2": policy_decision,
        "experimental_gating_note": constitution["experimental_gating_policy"],
        "pass": all(
            a["aggregate_verdict"] == "BINARY_IDENTICAL" and all(wv["verdict"] == "BINARY_IDENTICAL" for wv in a["per_workload"].values())
            for a in aa_clone_audit
        ),
    }
    (EV_DIR / "TYFLOS_UNBLIND_REPORT.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"[TYFLOS UNBLIND] A/A clone check PASS={report['pass']} | -O2 recommendation={policy_decision['action']} -> {policy_decision['recommended_O2_policy']}", flush=True)


if __name__ == "__main__":
    main()
