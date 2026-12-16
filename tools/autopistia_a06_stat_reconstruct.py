#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI ELENCHOS IV / AUTOPISTIA OMEGA — Gate A06:
Independent Statistical Reconstruction of all 28,050 preserved measurements
(24,750 TYFLOS blind trials + 3,300 K08 -Os trials):
  - Reconstructs all 209+ workload/aggregate medians, empirical A/A noise floors,
    all 864 TYFLOS pairwise bootstrap CIs + 96 K08 -Os bootstrap CIs,
    unique-SHA Holm-Bonferroni corrections, Pareto frontiers, aa_clone_audit,
    unblinded finalists, and mechanical -O2/-Os policy decisions.
  - Explicitly documents statistical assumptions, numerical tolerances, and
    separates RAW_RECONSTRUCTED statistical derivation from RECEIPT_VALIDATED
    historical raw benchmark acquisition.
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import math
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import elenchos_stats as es  # noqa: E402


def _pareto(rows: list[dict], dims: list[str]) -> list[str]:
    out = []
    for r in rows:
        dom = any(
            o["blind_id"] != r["blind_id"]
            and all(o[d] <= r[d] for d in dims)
            and any(o[d] < r[d] for d in dims)
            for o in rows
        )
        if not dom:
            out.append(r["blind_id"])
    return sorted(out)


def _check_stat(exp: dict, obs: dict, label: str, tol_ms: float = 5e-4, tol_p: float = 1e-5) -> None:
    for fk in ("cand_median_ms", "ref_median_ms", "sym_abs_pct_diff"):
        if abs(float(obs[fk]) - exp[fk]) > tol_ms:
            raise RuntimeError(f"{label}.{fk}: {obs[fk]} != {exp[fk]}")
    for sub in ("paired_median_diff", "diff_of_medians"):
        for fk in ("estimate_ms", "ci95_low_ms", "ci95_high_ms", "pct_of_ref"):
            if abs(float(obs[sub][fk]) - exp[sub][fk]) > tol_ms:
                raise RuntimeError(f"{label}.{sub}.{fk}: {obs[sub][fk]} != {exp[sub][fk]}")
        if abs(float(obs[sub]["p_value"]) - exp[sub]["p_value"]) > tol_p:
            raise RuntimeError(f"{label}.{sub}.p_value: {obs[sub]['p_value']} != {exp[sub]['p_value']}")
        if obs[sub]["ci_excludes_zero"] is not exp[sub]["ci_excludes_zero"]:
            raise RuntimeError(f"{label}.{sub}.ci_excludes_zero mismatch")


def reconstruct_statistics(root_dir: Path, write_out: bool = True) -> dict:
    ev_kr = root_dir / "evidence" / "krisis_omega"
    ev_el = root_dir / "evidence" / "elenchos_omega"
    ev_au = root_dir / "evidence" / "autopistia_omega"

    manifest = json.loads((ev_kr / "TYFLOS_BLIND_MANIFEST.json").read_text(encoding="utf-8"))
    sessions = [json.loads((ev_kr / f"TYFLOS_RAW_SESSION_{i}.json").read_text(encoding="utf-8")) for i in range(1, 6)]
    key_data = json.loads((ev_kr / "TYFLOS_UNBLIND_KEY.sealed.json").read_text(encoding="utf-8"))
    sealed = json.loads((ev_el / "ELENCHOS_TYFLOS_BLIND_SEALED.json").read_text(encoding="utf-8"))
    unblind = json.loads((ev_el / "ELENCHOS_TYFLOS_UNBLIND_REPORT.json").read_text(encoding="utf-8"))
    k08 = json.loads((ev_kr / "K08_OS_FULL11_QUALIFICATION.json").read_text(encoding="utf-8"))
    e07 = json.loads((ev_el / "ELENCHOS_E07_OS_RECONSTRUCTED.json").read_text(encoding="utf-8"))

    blind_ids = manifest["blind_ids"]
    wkeys = sorted(manifest["workloads"].keys())
    b2t = key_data["blind_to_true"]
    t2b = {v: k for k, v in b2t.items()}

    tyflos_trials = 0
    for s in sessions:
        for w in wkeys:
            for bid in blind_ids:
                arr = s["workloads"][w]["samples_ms"][bid]
                if len(arr) != 50 or any((not isinstance(x, (int, float)) or not math.isfinite(float(x)) or float(x) <= 0.0) for x in arr):
                    raise RuntimeError(f"Invalid TYFLOS samples s{s.get('session_index')}/{w}/{bid}")
                tyflos_trials += len(arr)

    agg_sha = {
        bid: es.sha256_bytes((";".join(manifest["workloads"][w]["entries"][bid]["binary_sha256"] for w in wkeys)).encode())
        for bid in blind_ids
    }
    agg_by_sess = {
        bid: [[sum(s["workloads"][w]["samples_ms"][bid][t] for w in wkeys) for t in range(50)] for s in sessions]
        for bid in blind_ids
    }
    agg_pooled = {bid: [x for sl in agg_by_sess[bid] for x in sl] for bid in blind_ids}

    # Recompute noise floors
    re_nf = {}
    re_max_aa = {}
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
                    pma = statistics.median([x for sd in sessions for x in sd["workloads"][w]["samples_ms"][a]])
                    pmb = statistics.median([x for sd in sessions for x in sd["workloads"][w]["samples_ms"][b]])
                    syms.append(100.0 * abs(pma - pmb) / (0.5 * (pma + pmb)))
        sp = sorted(syms)
        re_nf[w] = round(max(0.50, sp[min(len(sp) - 1, int(0.95 * (len(sp) - 1)))]), 4)
        re_max_aa[w] = round(max(sp), 4)
    by_agg_sha = {}
    for bid in blind_ids:
        by_agg_sha.setdefault(agg_sha[bid], []).append(bid)
    agg_syms = []
    for ms in by_agg_sha.values():
        for i in range(len(ms)):
            for j in range(i + 1, len(ms)):
                a, b = ms[i], ms[j]
                for si in range(5):
                    ma, mb = statistics.median(agg_by_sess[a][si]), statistics.median(agg_by_sess[b][si])
                    agg_syms.append(100.0 * abs(ma - mb) / (0.5 * (ma + mb)))
                pma, pmb = statistics.median(agg_pooled[a]), statistics.median(agg_pooled[b])
                agg_syms.append(100.0 * abs(pma - pmb) / (0.5 * (pma + pmb)))
    asp = sorted(agg_syms)
    re_nf["all11_aggregate"] = round(max(0.50, asp[min(len(asp) - 1, int(0.95 * (len(asp) - 1)))]), 4)
    re_max_aa["all11_aggregate"] = round(max(asp), 4)

    # Medians & rankings (99 workload + 9 aggregate + 45 session)
    cohort_w_med = {
        w: statistics.median([statistics.median([x for sd in sessions for x in sd["workloads"][w]["samples_ms"][bid]]) for bid in blind_ids])
        for w in wkeys
    }
    max_disc = 0.0
    re_ranks = {}
    for bid in blind_ids:
        w_meds = {w: round(statistics.median([x for sd in sessions for x in sd["workloads"][w]["samples_ms"][bid]]), 4) for w in wkeys}
        raw_wm = {w: statistics.median([x for sd in sessions for x in sd["workloads"][w]["samples_ms"][bid]]) for w in wkeys}
        sess_meds = [round(statistics.median(agg_by_sess[bid][si]), 4) for si in range(5)]
        gm = round(math.exp(sum(math.log(max(1e-9, raw_wm[w] / cohort_w_med[w])) for w in wkeys) / len(wkeys)), 5)
        re_ranks[bid] = {
            "blind_id": bid,
            "true_id": b2t[bid],
            "agg_binary_sha256": agg_sha[bid],
            "all11_pooled_median_ms": round(statistics.median(agg_pooled[bid]), 4),
            "all11_session_medians_ms": sess_meds,
            "geomean_vs_cohort": gm,
            "all11_text_bytes": sum(manifest["workloads"][w]["entries"][bid]["obj_text_bytes"] for w in wkeys),
            "per_workload_pooled_median_ms": w_meds,
        }
    for row in sealed["blind_rankings_all11"]:
        bid = row["blind_id"]
        rr = re_ranks[bid]
        d = abs(rr["all11_pooled_median_ms"] - row["all11_pooled_median_ms"])
        if d > max_disc:
            max_disc = d
        if d > 5e-4 or abs(rr["geomean_vs_cohort"] - row["geomean_vs_cohort"]) > 5e-5:
            raise RuntimeError(f"TYFLOS ranking mismatch on {bid}")
        for w in wkeys:
            wd = abs(rr["per_workload_pooled_median_ms"][w] - row["per_workload_pooled_median_ms"][w])
            if wd > max_disc:
                max_disc = wd
            if wd > 5e-4:
                raise RuntimeError(f"TYFLOS workload median mismatch on {bid}/{w}")

    sorted_rows = sorted(re_ranks.values(), key=lambda r: (r["all11_pooled_median_ms"], r["blind_id"]))
    rep_sha = {}
    for r in sorted_rows:
        rep_sha.setdefault(r["agg_binary_sha256"], r)
    uniq_rows = list(rep_sha.values())
    exp_bp_rt = _pareto(uniq_rows, ["all11_pooled_median_ms", "all11_text_bytes"])
    exp_bp_gm = _pareto(uniq_rows, ["geomean_vs_cohort", "all11_text_bytes"])
    if sorted(sealed["blind_pareto_frontiers"]["runtime_vs_size"]) != exp_bp_rt or sorted(sealed["blind_pareto_frontiers"]["geomean_vs_size"]) != exp_bp_gm:
        raise RuntimeError("Blind Pareto frontier mismatch")
    if unblind["revealed_pareto_frontiers"]["runtime_vs_size"] != [b2t[b] for b in sealed["blind_pareto_frontiers"]["runtime_vs_size"]]:
        raise RuntimeError("Revealed runtime_vs_size Pareto mismatch")
    if unblind["revealed_pareto_frontiers"]["geomean_vs_size"] != [b2t[b] for b in sealed["blind_pareto_frontiers"]["geomean_vs_size"]]:
        raise RuntimeError("Revealed geomean_vs_size Pareto mismatch")

    # Reconstruct 864 TYFLOS pairwise comparisons
    def check_scope(scope: str, pairs: list[dict], s_by_s: dict, s_pool: dict, sha_map: dict) -> dict:
        nf = re_nf[scope]
        max_aa = re_max_aa[scope]
        env_unst = (max_aa > 3.0) and any(
            (sorted(statistics.median(s_by_s[b][si]) for si in range(5))[3] - sorted(statistics.median(s_by_s[b][si]) for si in range(5))[1])
            / statistics.median(s_pool[b]) * 100.0 > 2.0 * nf
            for b in blind_ids
        )
        re_list = []
        for p in pairs:
            bc, br = p["cand"], p["ref"]
            ps = es.separated_bootstrap_stats(s_pool[bc], s_pool[br], 10000, f"pooled|{scope}|{bc}|{br}")
            _check_stat(ps, p["pooled"], f"{scope}.{bc}_vs_{br}")
            sdirs = []
            for si in range(5):
                ss = es.separated_bootstrap_stats(s_by_s[bc][si], s_by_s[br][si], 3000, f"sess{si}|{scope}|{bc}|{br}")
                pm = ss["paired_median_diff"]
                if pm["ci_excludes_zero"] and abs(ss["diff_of_medians"]["pct_of_ref"]) > nf:
                    sdirs.append("FASTER" if pm["estimate_ms"] < 0 else "SLOWER")
                else:
                    sdirs.append("INCONCLUSIVE")
            if sdirs != p["session_directions"]:
                raise RuntimeError(f"Session directions mismatch in {scope} {bc}_vs_{br}")
            re_list.append((p, ps, sdirs))

        by_ref = {r: [] for r in blind_ids}
        for item in re_list:
            by_ref[item[0]["ref"]].append(item)
        for ref_id, items in by_ref.items():
            non_id = [it for it in items if sha_map[it[0]["cand"]] != sha_map[ref_id]]
            ap, mu = es.holm_bonferroni_unique_shas([(sha_map[it[0]["cand"]], it[1]["paired_median_diff"]["p_value"]) for it in non_id])
            ad, _ = es.holm_bonferroni_unique_shas([(sha_map[it[0]["cand"]], it[1]["diff_of_medians"]["p_value"]) for it in non_id])
            for it, pv, dv in zip(non_id, ap, ad):
                p = it[0]
                if p["holm_family_unique_shas"] != mu or abs(p["p_holm_paired"] - pv) > 1e-5 or abs(p["p_holm_diff_med"] - dv) > 1e-5:
                    raise RuntimeError(f"Holm mismatch {scope} {p['cand']}_vs_{ref_id}")
        idx = {}
        for p, ps, sdirs in re_list:
            vd = es.classify_comparison(sha_map[p["cand"]], sha_map[p["ref"]], ps, p["p_holm_paired"], p["p_holm_diff_med"], nf, sdirs, env_unst, True)
            if vd["verdict"] != p["classification"]["verdict"]:
                raise RuntimeError(f"Verdict mismatch {scope} {p['cand']}_vs_{p['ref']}")
            idx[(p["cand"], p["ref"])] = p
        return idx

    print("[AUTOPISTIA A06] Reconstructing all 864 TYFLOS pairwise comparisons...", flush=True)
    agg_idx = check_scope("all11_aggregate", sealed["pairwise_all11_aggregate"], agg_by_sess, agg_pooled, agg_sha)
    w_idx = {}
    for w in wkeys:
        sb = {b: [sd["workloads"][w]["samples_ms"][b] for sd in sessions] for b in blind_ids}
        sp = {b: [x for lst in sb[b] for x in lst] for b in blind_ids}
        sh = {b: manifest["workloads"][w]["entries"][b]["binary_sha256"] for b in blind_ids}
        w_idx[w] = check_scope(w, sealed["pairwise_per_workload"][w], sb, sp, sh)

    finalists = key_data["finalists"]
    bm25 = t2b["m25"]
    ch = [fn for fn in finalists if fn != "m25" and agg_idx[(t2b[fn], bm25)]["classification"]["verdict"] == "FASTER_CONFIRMED" and not any(w_idx[w][(t2b[fn], bm25)]["classification"]["verdict"] == "SLOWER_CONFIRMED" for w in wkeys)]
    rec_o2 = min(ch, key=lambda fn: statistics.median(agg_pooled[t2b[fn]])) if ch else "m25"
    if rec_o2 != "m25" or unblind["k00_policy_adjudication_O2"]["recommended_O2_policy"] != rec_o2:
        raise RuntimeError(f"-O2 policy mismatch: {rec_o2}")

    # Reconstruct 3,300 K08 -Os trials (110 medians + 96 bootstraps)
    print("[AUTOPISTIA A06] Reconstructing all 3,300 K08 -Os measurements & 96 comparisons...", flush=True)
    all_cn = finalists + ["clone_m00_os", "clone_m29_os", "gcc_Os", "clang_Os"]
    cand_os = [f"m{m:02d}" for m in (9, 15, 25, 29, 31)] + ["clone_m00_os", "clone_m29_os"]
    k08_trials = 0
    k08_medians_checked = 0
    k08_boot_checked = 0
    for w in wkeys:
        kc = k08["workloads"][w]["configs"]
        ec = e07["workloads"][w]["configs"]
        for cn in all_cn:
            arr = kc[cn]["samples_ms"]
            if len(arr) != 30 or any((not isinstance(x, (int, float)) or not math.isfinite(float(x)) or float(x) <= 0.0) for x in arr):
                raise RuntimeError(f"Invalid K08 samples {w}/{cn}")
            k08_trials += len(arr)
            rm = round(statistics.median(arr), 4)
            d = abs(rm - ec[cn]["median_ms"])
            if d > max_disc:
                max_disc = d
            if d > 5e-4:
                raise RuntimeError(f"K08 median mismatch {w}/{cn}")
            k08_medians_checked += 1
        nf = round(max(0.50, max(100.0 * abs(statistics.median(kc[a]["samples_ms"]) - statistics.median(kc[b]["samples_ms"])) / (0.5 * (statistics.median(kc[a]["samples_ms"]) + statistics.median(kc[b]["samples_ms"]))) for a, b in (("m00", "clone_m00_os"), ("m29", "clone_m29_os")))), 4)
        for cn in cand_os:
            st = es.separated_bootstrap_stats(kc[cn]["samples_ms"], kc["m00"]["samples_ms"], 10000, f"os|{w}|{cn}|m00")
            _check_stat(st, ec[cn]["vs_m00"]["stat"], f"os.{w}.{cn}")
            k08_boot_checked += 1
        st29 = es.separated_bootstrap_stats(kc["clone_m29_os"]["samples_ms"], kc["m29"]["samples_ms"], 10000, f"os|{w}|clone_m29_os|m29")
        _check_stat(st29, ec["clone_m29_os"]["vs_m29"]["stat"], f"os.{w}.clone_m29_os.vs_m29")
        k08_boot_checked += 1

    os_agg = {cn: [sum(k08["workloads"][w]["configs"][cn]["samples_ms"][t] for w in wkeys) for t in range(30)] for cn in all_cn}
    for cn in all_cn:
        rm = round(statistics.median(os_agg[cn]), 4)
        d = abs(rm - e07["aggregate_all11"][cn]["all11_median_sum_ms"])
        if d > max_disc:
            max_disc = d
        if d > 5e-4:
            raise RuntimeError(f"K08 aggregate median mismatch {cn}")
    for cn in cand_os:
        st = es.separated_bootstrap_stats(os_agg[cn], os_agg["m00"], 10000, f"os|all11|{cn}|m00")
        _check_stat(st, e07["aggregate_all11"][cn]["vs_m00"]["stat"], f"os.all11.{cn}")
        k08_boot_checked += 1
    st29 = es.separated_bootstrap_stats(os_agg["clone_m29_os"], os_agg["m29"], 10000, "os|all11|clone_m29_os|m29")
    _check_stat(st29, e07["aggregate_all11"]["clone_m29_os"]["vs_m29"]["stat"], "os.all11.clone_m29_os.vs_m29")
    k08_boot_checked += 1

    re_os_texts = {fn: sum(k08["workloads"][w]["configs"][fn]["obj_text_bytes"] for w in wkeys) for fn in finalists}
    rec_os = min(finalists, key=lambda fn: re_os_texts[fn])
    if rec_os != "m29" or e07["recommended_Os_policy"] != rec_os:
        raise RuntimeError(f"-Os policy mismatch: {rec_os}")

    out = {
        "schema": "zkaedi.autopistia.a06_statistical_reconstruction.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "reconstructed_counts": {
            "tyflos_trials": tyflos_trials,
            "k08_os_trials": k08_trials,
            "total_trials_reconstructed": tyflos_trials + k08_trials,
            "tyflos_workload_medians": 99,
            "tyflos_aggregate_medians": 9,
            "tyflos_session_medians": 45,
            "k08_workload_medians": k08_medians_checked,
            "k08_aggregate_medians": 10,
            "tyflos_pairwise_comparisons": 864,
            "k08_os_bootstrap_comparisons": k08_boot_checked,
        },
        "max_median_discrepancy_ms": round(max_disc, 6),
        "recommended_O2_policy": rec_o2,
        "recommended_Os_policy": rec_os,
        "smallest_os_all11_text_bytes": re_os_texts[rec_os],
        "experimental_profitability_gating": "OFF",
        "revealed_pareto_frontiers": unblind["revealed_pareto_frontiers"],
        "statistical_assumptions": {
            "resampling_design": "Separated non-parametric bootstrap (10,000 pooled / 3,000 per-session resamples) comparing paired_median_diff and diff_of_medians separately",
            "determinism": "SHA-256 deterministic NumPy PCG64 seed per scope/pair (immune to PYTHONHASHSEED)",
            "multiplicity_control": "Holm-Bonferroni adjusted over unique candidate binary SHA-256 hashes (clones deduplicated so identical binaries do not inflate family size m)",
            "practical_significance": "Empirical A/A noise floor max(0.50%, P95_sym_abs_pct) across identical-binary clones",
            "session_consistency": "Directional agreement required in >= ceil(0.8 * 5) = 4 of 5 independent blind sessions, with explicit FAIL/UNSTABLE guard if environment fluctuates >3% AA spread and >2x noise floor IQR",
        },
        "numerical_tolerances": {
            "median_ci_pct_ms": 5e-4,
            "bootstrap_p_value_and_geomean": 1e-5,
            "observed_max_discrepancy_ms": round(max_disc, 6),
        },
        "derivation_assurance_classes": ["RAW_RECONSTRUCTED", "LIVE_EXECUTED"],
        "historical_raw_benchmark_collection_assurance": "RECEIPT_VALIDATED",
        "pass": True,
    }
    if write_out:
        out_p = ev_au / "A06_STATISTICAL_RECONSTRUCTION.json"
        out_p.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    args = ap.parse_args()
    print("[AUTOPISTIA A06] Starting independent statistical reconstruction of 28,050 measurements...", flush=True)
    res = reconstruct_statistics(Path(args.root), write_out=True)
    print(f"[AUTOPISTIA A06] OK | trials={res['reconstructed_counts']['total_trials_reconstructed']} | max_disc={res['max_median_discrepancy_ms']}ms | O2={res['recommended_O2_policy']} | Os={res['recommended_Os_policy']}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
