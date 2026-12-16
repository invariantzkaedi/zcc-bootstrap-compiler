#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI KRISIS II / ELENCHOS OMEGA — Gates E05 & E11:
Deterministically re-analyzes preserved 24,750 TYFLOS blind raw trials using elenchos_stats
(SHA-256 deterministic seeds, unique-SHA Holm-Bonferroni deduplication, strict >=4/5 consistency).
Never opens TYFLOS_UNBLIND_KEY.sealed.json!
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
import elenchos_stats as es

ROOT = Path("/mnt/d/zcc-elenchos-wt")
KRISIS_EV = ROOT / "evidence" / "krisis_omega"
EV_DIR = ROOT / "evidence" / "elenchos_omega"


def pareto_frontier(rows: list[dict], dims: list[str]) -> list[str]:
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


def analyze_blind(out_path: Path | None = None, seal_path: Path | None = None) -> dict:
    e01 = json.loads((EV_DIR / "E01_BASE_AND_PRESERVED_INPUTS.json").read_text(encoding="utf-8"))
    pres = e01["preserved_krisis_artifacts"]

    man_p = KRISIS_EV / "TYFLOS_BLIND_MANIFEST.json"
    man_bytes = man_p.read_bytes()
    man_sha = es.sha256_bytes(man_bytes)
    if man_sha != pres["TYFLOS_BLIND_MANIFEST.json"]["sha256"]:
        raise RuntimeError("Preserved TYFLOS_BLIND_MANIFEST.json SHA mismatch vs E01!")
    manifest_txt = man_bytes.decode("utf-8")
    for forbidden in ("m00", "m09", "m15", "m25", "m29", "m31", "clone_"):
        if forbidden in manifest_txt:
            raise RuntimeError(f"Blind isolation violation: {forbidden!r} in manifest")
    manifest = json.loads(manifest_txt)

    blind_ids = manifest["blind_ids"]
    wkeys = sorted(manifest["workloads"].keys())
    sessions = []
    for sidx in range(1, 6):
        fn = f"TYFLOS_RAW_SESSION_{sidx}.json"
        sp = KRISIS_EV / fn
        sbytes = sp.read_bytes()
        if es.sha256_bytes(sbytes) != pres[fn]["sha256"]:
            raise RuntimeError(f"Preserved {fn} SHA mismatch vs E01!")
        stxt = sbytes.decode("utf-8")
        for forbidden in ("m00", "m09", "m15", "m25", "m29", "m31", "clone_"):
            if forbidden in stxt:
                raise RuntimeError(f"Blind isolation violation: {forbidden!r} in {fn}")
        sdata = json.loads(stxt)
        if sdata.get("blind_manifest_sha256") != man_sha or sdata.get("complete") is not True:
            raise RuntimeError(f"{fn} failed manifest binding or completeness check")
        sessions.append(sdata)

    # Identical-binary A/A equivalence classes & fresh noise floors
    aa_noise_floors = {}
    agg_sha = {
        bid: es.sha256_bytes((";".join(manifest["workloads"][w]["entries"][bid]["binary_sha256"] for w in wkeys)).encode())
        for bid in blind_ids
    }
    for w in wkeys:
        by_sha: dict[str, list[str]] = {}
        for bid in blind_ids:
            by_sha.setdefault(manifest["workloads"][w]["entries"][bid]["binary_sha256"], []).append(bid)
        ident_pairs = []
        sym_pcts = []
        for sha_val, members in sorted(by_sha.items()):
            if len(members) < 2:
                continue
            for i in range(len(members)):
                for j in range(i + 1, len(members)):
                    a, b = members[i], members[j]
                    sess_sym = []
                    for sdata in sessions:
                        sa = sdata["workloads"][w]["samples_ms"][a]
                        sb = sdata["workloads"][w]["samples_ms"][b]
                        ma, mb = statistics.median(sa), statistics.median(sb)
                        sym = 100.0 * abs(ma - mb) / (0.5 * (ma + mb))
                        sess_sym.append(round(sym, 4))
                        sym_pcts.append(sym)
                    pa = [x for s in sessions for x in s["workloads"][w]["samples_ms"][a]]
                    pb = [x for s in sessions for x in s["workloads"][w]["samples_ms"][b]]
                    pma, pmb = statistics.median(pa), statistics.median(pb)
                    psym = 100.0 * abs(pma - pmb) / (0.5 * (pma + pmb))
                    sym_pcts.append(psym)
                    ident_pairs.append({
                        "pair": [a, b], "binary_sha256": sha_val,
                        "pooled_sym_abs_pct": round(psym, 4), "session_sym_abs_pcts": sess_sym,
                    })
        s_pcts = sorted(sym_pcts)
        p95 = s_pcts[min(len(s_pcts) - 1, int(0.95 * (len(s_pcts) - 1)))] if s_pcts else 0.5
        aa_noise_floors[w] = {
            "equivalence_classes": {k: v for k, v in by_sha.items() if len(v) > 1},
            "identical_pairs": ident_pairs,
            "empirical_p95_pct": round(p95, 4),
            "max_aa_spread_pct": round(max(s_pcts), 4) if s_pcts else 0.0,
            "noise_floor_pct": round(max(0.50, p95), 4),
        }

    agg_samples_by_sess = {
        bid: [[sum(s["workloads"][w]["samples_ms"][bid][t] for w in wkeys) for t in range(50)] for s in sessions]
        for bid in blind_ids
    }
    agg_samples_pooled = {bid: [x for sl in agg_samples_by_sess[bid] for x in sl] for bid in blind_ids}

    by_agg_sha: dict[str, list[str]] = {}
    for bid in blind_ids:
        by_agg_sha.setdefault(agg_sha[bid], []).append(bid)
    agg_sym_pcts = []
    agg_ident_pairs = []
    for sha_val, members in sorted(by_agg_sha.items()):
        if len(members) < 2:
            continue
        for i in range(len(members)):
            for j in range(i + 1, len(members)):
                a, b = members[i], members[j]
                sess_sym = []
                for si in range(5):
                    ma, mb = statistics.median(agg_samples_by_sess[a][si]), statistics.median(agg_samples_by_sess[b][si])
                    sym = 100.0 * abs(ma - mb) / (0.5 * (ma + mb))
                    sess_sym.append(round(sym, 4))
                    agg_sym_pcts.append(sym)
                pma, pmb = statistics.median(agg_samples_pooled[a]), statistics.median(agg_samples_pooled[b])
                psym = 100.0 * abs(pma - pmb) / (0.5 * (pma + pmb))
                agg_sym_pcts.append(psym)
                agg_ident_pairs.append({
                    "pair": [a, b], "agg_binary_sha256": sha_val,
                    "pooled_sym_abs_pct": round(psym, 4), "session_sym_abs_pcts": sess_sym,
                })
    agg_s_sorted = sorted(agg_sym_pcts)
    agg_p95 = agg_s_sorted[min(len(agg_s_sorted) - 1, int(0.95 * (len(agg_s_sorted) - 1)))] if agg_s_sorted else 0.5
    agg_noise_floor = round(max(0.50, agg_p95), 4)
    aa_noise_floors["all11_aggregate"] = {
        "identical_pairs": agg_ident_pairs,
        "empirical_p95_pct": round(agg_p95, 4),
        "max_aa_spread_pct": round(max(agg_s_sorted), 4) if agg_s_sorted else 0.0,
        "noise_floor_pct": agg_noise_floor,
    }

    # Blind rankings
    cohort_w_med = {
        w: statistics.median([statistics.median([x for s in sessions for x in s["workloads"][w]["samples_ms"][bid]]) for bid in blind_ids])
        for w in wkeys
    }
    blind_rankings = []
    for bid in blind_ids:
        w_meds = {w: statistics.median([x for s in sessions for x in s["workloads"][w]["samples_ms"][bid]]) for w in wkeys}
        sess_meds = [round(statistics.median(agg_samples_by_sess[bid][si]), 4) for si in range(5)]
        gm_vs_cohort = math.exp(sum(math.log(max(1e-9, w_meds[w] / cohort_w_med[w])) for w in wkeys) / len(wkeys))
        tot_text = sum(manifest["workloads"][w]["entries"][bid]["obj_text_bytes"] for w in wkeys)
        tot_comp = sum(manifest["workloads"][w]["entries"][bid]["compile_s"] for w in wkeys)
        blind_rankings.append({
            "blind_id": bid,
            "agg_binary_sha256": agg_sha[bid],
            "all11_pooled_median_ms": round(statistics.median(agg_samples_pooled[bid]), 4),
            "all11_session_medians_ms": sess_meds,
            "session_median_iqr_pct": round((sorted(sess_meds)[3] - sorted(sess_meds)[1]) / statistics.median(sess_meds) * 100.0, 4),
            "geomean_vs_cohort": round(gm_vs_cohort, 5),
            "all11_text_bytes": tot_text,
            "total_compile_s": round(tot_comp, 4),
            "per_workload_pooled_median_ms": {w: round(w_meds[w], 4) for w in wkeys},
        })
    blind_rankings.sort(key=lambda r: (r["all11_pooled_median_ms"], r["blind_id"]))

    rep_by_sha = {}
    for r in blind_rankings:
        rep_by_sha.setdefault(r["agg_binary_sha256"], r)
    unique_rows = list(rep_by_sha.values())
    pareto_rt_size = pareto_frontier(unique_rows, ["all11_pooled_median_ms", "all11_text_bytes"])
    pareto_gm_size = pareto_frontier(unique_rows, ["geomean_vs_cohort", "all11_text_bytes"])

    def build_pairwise(scope: str, samp_by_sess_map: dict, samp_pooled_map: dict, sha_map: dict, noise_floor: float, max_aa_spread: float) -> list[dict]:
        raw_pairs = []
        for b_cand in blind_ids:
            for b_ref in blind_ids:
                if b_cand == b_ref:
                    continue
                pooled_stat = es.separated_bootstrap_stats(
                    samp_pooled_map[b_cand], samp_pooled_map[b_ref],
                    n_resamples=10000, seed_key=f"pooled|{scope}|{b_cand}|{b_ref}",
                )
                sess_stats = []
                sess_dirs = []
                for si in range(5):
                    sst = es.separated_bootstrap_stats(
                        samp_by_sess_map[b_cand][si], samp_by_sess_map[b_ref][si],
                        n_resamples=3000, seed_key=f"sess{si}|{scope}|{b_cand}|{b_ref}",
                    )
                    sess_stats.append(sst)
                    pm = sst["paired_median_diff"]
                    if pm["ci_excludes_zero"] and abs(sst["diff_of_medians"]["pct_of_ref"]) > noise_floor:
                        sess_dirs.append("FASTER" if pm["estimate_ms"] < 0 else "SLOWER")
                    else:
                        sess_dirs.append("INCONCLUSIVE")
                raw_pairs.append({
                    "scope": scope, "cand": b_cand, "ref": b_ref,
                    "cand_sha": sha_map[b_cand], "ref_sha": sha_map[b_ref],
                    "pooled": pooled_stat,
                    "session_directions": sess_dirs,
                    "session_paired_diff_ms": [s["paired_median_diff"]["estimate_ms"] for s in sess_stats],
                    "session_diff_of_medians_pct": [s["diff_of_medians"]["pct_of_ref"] for s in sess_stats],
                })

        # Deduplicate clones by cand_sha within each reference family so m is exact unique non-identical SHAs!
        by_ref = {r: [] for r in blind_ids}
        for idx, p in enumerate(raw_pairs):
            by_ref[p["ref"]].append((idx, p))
        for ref_id, items in by_ref.items():
            non_id = [(idx, p) for idx, p in items if p["cand_sha"] != p["ref_sha"]]
            for idx, p in items:
                if p["cand_sha"] == p["ref_sha"]:
                    p["p_holm_paired"] = 1.0
                    p["p_holm_diff_med"] = 1.0
                    p["holm_family_unique_shas"] = 0
            adj_p, m_uniq = es.holm_bonferroni_unique_shas([(p["cand_sha"], p["pooled"]["paired_median_diff"]["p_value"]) for _, p in non_id])
            adj_d, _ = es.holm_bonferroni_unique_shas([(p["cand_sha"], p["pooled"]["diff_of_medians"]["p_value"]) for _, p in non_id])
            for (_, p), pv, dv in zip(non_id, adj_p, adj_d):
                p["p_holm_paired"] = pv
                p["p_holm_diff_med"] = dv
                p["holm_family_unique_shas"] = m_uniq

        env_unst = (max_aa_spread > 3.0) and any(
            (sorted(statistics.median(samp_by_sess_map[b][si]) for si in range(5))[3] - sorted(statistics.median(samp_by_sess_map[b][si]) for si in range(5))[1])
            / statistics.median(samp_pooled_map[b]) * 100.0 > 2.0 * noise_floor
            for b in blind_ids
        )
        for p in raw_pairs:
            p["classification"] = es.classify_comparison(
                p["cand_sha"], p["ref_sha"], p["pooled"], p["p_holm_paired"], p["p_holm_diff_med"],
                noise_floor_pct=noise_floor, session_directions=p["session_directions"], env_unstable=env_unst, valid=True,
            )
        return raw_pairs

    agg_pairwise = build_pairwise(
        "all11_aggregate", agg_samples_by_sess, agg_samples_pooled, agg_sha,
        agg_noise_floor, aa_noise_floors["all11_aggregate"]["max_aa_spread_pct"],
    )
    per_w_pairwise = {}
    for w in wkeys:
        s_by_s = {b: [s["workloads"][w]["samples_ms"][b] for s in sessions] for b in blind_ids}
        s_pool = {b: [x for lst in s_by_s[b] for x in lst] for b in blind_ids}
        shas = {b: manifest["workloads"][w]["entries"][b]["binary_sha256"] for b in blind_ids}
        per_w_pairwise[w] = build_pairwise(
            w, s_by_s, s_pool, shas,
            aa_noise_floors[w]["noise_floor_pct"], aa_noise_floors[w]["max_aa_spread_pct"],
        )

    sealed_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out_payload = {
        "schema": "zkaedi.elenchos.tyflos_blind_analysis_sealed.v2",
        "sealed_utc": sealed_utc,
        "blind_manifest_sha256": man_sha,
        "constitution_sha256": pres["K00_POLICY_CONSTITUTION.json"]["sha256"],
        "frozen_zcc_sha256": e01["frozen_zcc_sha256"],
        "sessions_verified": 5,
        "trials_per_session_per_blind_id": 50,
        "total_measured_executions_verified": 24750,
        "aa_noise_calibration": aa_noise_floors,
        "blind_rankings_all11": blind_rankings,
        "blind_pareto_frontiers": {
            "runtime_vs_size": pareto_rt_size,
            "geomean_vs_size": pareto_gm_size,
        },
        "pairwise_all11_aggregate": agg_pairwise,
        "pairwise_per_workload": per_w_pairwise,
    }
    if out_path is not None:
        out_bytes = (json.dumps(out_payload, separators=(",", ":")) + "\n").encode("utf-8")
        out_path.write_bytes(out_bytes)
        seal_sha = hashlib.sha256(out_bytes).hexdigest()
        if seal_path is not None:
            seal_rec = {
                "sealed_utc": sealed_utc,
                "blind_analysis_file": str(out_path),
                "blind_analysis_sha256": seal_sha,
                "blind_manifest_sha256": man_sha,
                "size_bytes": len(out_bytes),
            }
            seal_path.write_text(json.dumps(seal_rec, indent=2) + "\n", encoding="utf-8")
    return out_payload


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--canonical-only-stdout", action="store_true")
    args = ap.parse_args()
    if args.canonical_only_stdout:
        payload = analyze_blind(None, None)
        payload_canon = dict(payload)
        payload_canon["sealed_utc"] = "CANONICAL"
        print(es.sha256_bytes(json.dumps(payload_canon, sort_keys=True, separators=(",", ":")).encode("utf-8")))
        return
    print("[ELENCHOS E05] Running hardened deterministic TYFLOS blind analysis over 24,750 preserved trials...", flush=True)
    out_p = EV_DIR / "ELENCHOS_TYFLOS_BLIND_SEALED.json"
    seal_p = EV_DIR / "ELENCHOS_TYFLOS_BLIND_SEAL.sha256"
    analyze_blind(out_p, seal_p)
    sz = out_p.stat().st_size
    if sz >= 1048576:
        raise RuntimeError(f"ELENCHOS_TYFLOS_BLIND_SEALED.json exceeds 1.00 MiB ({sz} B)")
    print(f"[ELENCHOS E05] Sealed blind analysis ({sz} B) -> {out_p.name}", flush=True)


if __name__ == "__main__":
    main()
