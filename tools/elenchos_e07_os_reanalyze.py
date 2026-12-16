#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI KRISIS II / ELENCHOS OMEGA — Gate E07:
Re-analyzes preserved K08 -Os raw measurements fixing FP08 (composite aggregate binary_sha256,
empirical -Os A/A aggregate noise floor from clone_m00_os/clone_m29_os, unique-SHA Holm-Bonferroni,
and SHA-256 deterministic bootstrap seeds via elenchos_stats).
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import datetime
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import elenchos_stats as es

ROOT = Path("/mnt/d/zcc-elenchos-wt")
KRISIS_EV = ROOT / "evidence" / "krisis_omega"
EV_DIR = ROOT / "evidence" / "elenchos_omega"


def main():
    print("[E07] Re-analyzing K08 11-workload -Os raw measurements with hardened classifier...", flush=True)
    e01 = json.loads((EV_DIR / "E01_BASE_AND_PRESERVED_INPUTS.json").read_text(encoding="utf-8"))
    k08_p = KRISIS_EV / "K08_OS_FULL11_QUALIFICATION.json"
    k08_bytes = k08_p.read_bytes()
    k08_sha = es.sha256_bytes(k08_bytes)
    if k08_sha != e01["preserved_krisis_artifacts"]["K08_OS_FULL11_QUALIFICATION.json"]["sha256"]:
        raise RuntimeError("Preserved K08 SHA mismatch vs E01!")
    k08 = json.loads(k08_bytes.decode("utf-8"))

    wkeys = sorted(k08["workloads"].keys())
    finalists = ["m00", "m09", "m15", "m25", "m29", "m31"]
    all_cnames = finalists + ["clone_m00_os", "clone_m29_os", "gcc_Os", "clang_Os"]
    trials = 30

    re_workloads = {}
    for w in wkeys:
        wdata = k08["workloads"][w]
        cfgs = wdata["configs"]
        # Recompute empirical per-workload -Os A/A noise floor from clone pairs
        aa_pcts = []
        for s_cn, cl_cn in (("m00", "clone_m00_os"), ("m29", "clone_m29_os")):
            ma = statistics.median(cfgs[s_cn]["samples_ms"])
            mb = statistics.median(cfgs[cl_cn]["samples_ms"])
            aa_pcts.append(100.0 * abs(ma - mb) / (0.5 * (ma + mb)))
        nf = round(max(0.50, max(aa_pcts)), 4)

        cand_list = [f"m{m:02d}" for m in (9, 15, 25, 29, 31)] + ["clone_m00_os", "clone_m29_os"]
        st_map = {
            cn: es.separated_bootstrap_stats(cfgs[cn]["samples_ms"], cfgs["m00"]["samples_ms"], 10000, f"os|{w}|{cn}|m00")
            for cn in cand_list
        }
        non_id = [cn for cn in cand_list if cfgs[cn]["binary_sha256"] != cfgs["m00"]["binary_sha256"]]
        adj_p, m_uniq = es.holm_bonferroni_unique_shas([(cfgs[cn]["binary_sha256"], st_map[cn]["paired_median_diff"]["p_value"]) for cn in non_id])
        adj_d, _ = es.holm_bonferroni_unique_shas([(cfgs[cn]["binary_sha256"], st_map[cn]["diff_of_medians"]["p_value"]) for cn in non_id])
        hp = dict(zip(non_id, adj_p))
        hd = dict(zip(non_id, adj_d))

        re_cfgs = {}
        for cn in all_cnames:
            cobj = cfgs[cn]
            row = {
                "obj_text_bytes": cobj["obj_text_bytes"],
                "compile_s": cobj["compile_s"],
                "binary_sha256": cobj["binary_sha256"],
                "median_ms": round(statistics.median(cobj["samples_ms"]), 4),
            }
            if cn in st_map:
                php = hp.get(cn, 1.0)
                phd = hd.get(cn, 1.0)
                row["vs_m00"] = {
                    "stat": st_map[cn],
                    "p_holm_paired": php,
                    "p_holm_diff_med": phd,
                    "holm_unique_shas": m_uniq,
                    "classification": es.classify_comparison(
                        cobj["binary_sha256"], cfgs["m00"]["binary_sha256"],
                        st_map[cn], php, phd, nf,
                    ),
                }
            if cn == "clone_m29_os":
                st29 = es.separated_bootstrap_stats(cfgs[cn]["samples_ms"], cfgs["m29"]["samples_ms"], 10000, f"os|{w}|{cn}|m29")
                row["vs_m29"] = {
                    "stat": st29,
                    "classification": es.classify_comparison(cobj["binary_sha256"], cfgs["m29"]["binary_sha256"], st29, 1.0, 1.0, nf),
                }
            re_cfgs[cn] = row

        re_workloads[w] = {"aa_noise_floor_pct": nf, "aa_sym_pcts": [round(x, 4) for x in aa_pcts], "configs": re_cfgs}

    # Aggregate 11-workload -Os with composite SHA-256 and empirical aggregate A/A noise floor!
    agg_samples = {
        cn: [sum(k08["workloads"][w]["configs"][cn]["samples_ms"][t] for w in wkeys) for t in range(trials)]
        for cn in all_cnames
    }
    agg_sha = {
        cn: es.sha256_bytes((";".join(k08["workloads"][w]["configs"][cn]["binary_sha256"] for w in wkeys)).encode())
        for cn in all_cnames
    }
    agg_aa_pcts = []
    for s_cn, cl_cn in (("m00", "clone_m00_os"), ("m29", "clone_m29_os")):
        ma = statistics.median(agg_samples[s_cn])
        mb = statistics.median(agg_samples[cl_cn])
        agg_aa_pcts.append(100.0 * abs(ma - mb) / (0.5 * (ma + mb)))
    agg_nf = round(max(0.50, max(agg_aa_pcts)), 4)

    cand_agg = [f"m{m:02d}" for m in (9, 15, 25, 29, 31)] + ["clone_m00_os", "clone_m29_os"]
    st_agg = {
        cn: es.separated_bootstrap_stats(agg_samples[cn], agg_samples["m00"], 10000, f"os|all11|{cn}|m00")
        for cn in cand_agg
    }
    non_id_agg = [cn for cn in cand_agg if agg_sha[cn] != agg_sha["m00"]]
    hp_agg_list, m_uniq_agg = es.holm_bonferroni_unique_shas([(agg_sha[cn], st_agg[cn]["paired_median_diff"]["p_value"]) for cn in non_id_agg])
    hd_agg_list, _ = es.holm_bonferroni_unique_shas([(agg_sha[cn], st_agg[cn]["diff_of_medians"]["p_value"]) for cn in non_id_agg])
    hp_agg = dict(zip(non_id_agg, hp_agg_list))
    hd_agg = dict(zip(non_id_agg, hd_agg_list))

    re_agg = {}
    for cn in all_cnames:
        row = {
            "all11_text_bytes": sum(k08["workloads"][w]["configs"][cn]["obj_text_bytes"] for w in wkeys),
            "total_compile_s": round(sum(k08["workloads"][w]["configs"][cn]["compile_s"] for w in wkeys), 4),
            "agg_binary_sha256": agg_sha[cn],
            "all11_median_sum_ms": round(statistics.median(agg_samples[cn]), 4),
        }
        if cn in st_agg:
            php = hp_agg.get(cn, 1.0)
            phd = hd_agg.get(cn, 1.0)
            row["vs_m00"] = {
                "stat": st_agg[cn],
                "p_holm_paired": php,
                "p_holm_diff_med": phd,
                "holm_unique_shas": m_uniq_agg,
                "classification": es.classify_comparison(agg_sha[cn], agg_sha["m00"], st_agg[cn], php, phd, agg_nf),
            }
        if cn == "clone_m29_os":
            st29 = es.separated_bootstrap_stats(agg_samples[cn], agg_samples["m29"], 10000, f"os|all11|{cn}|m29")
            row["vs_m29"] = {
                "stat": st29,
                "classification": es.classify_comparison(agg_sha[cn], agg_sha["m29"], st29, 1.0, 1.0, agg_nf),
            }
        re_agg[cn] = row

    zcc_rows = [(re_agg[cn]["all11_text_bytes"], cn) for cn in finalists]
    smallest_text, smallest_cfg = min(zcc_rows)

    clone_ok = (
        re_agg["clone_m00_os"]["vs_m00"]["classification"]["verdict"] == "BINARY_IDENTICAL"
        and re_agg["clone_m29_os"]["vs_m29"]["classification"]["verdict"] == "BINARY_IDENTICAL"
        and all(
            re_workloads[w]["configs"]["clone_m00_os"]["vs_m00"]["classification"]["verdict"] == "BINARY_IDENTICAL"
            and re_workloads[w]["configs"]["clone_m29_os"]["vs_m29"]["classification"]["verdict"] == "BINARY_IDENTICAL"
            for w in wkeys
        )
    )
    os_verdict_ok = (re_agg[smallest_cfg]["vs_m00"]["classification"]["verdict"] != "SLOWER_CONFIRMED")
    out = {
        "schema": "zkaedi.elenchos.e07_os_reconstructed.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source_k08_sha256": k08_sha,
        "frozen_zcc_sha256": e01["frozen_zcc_sha256"],
        "aggregate_aa_noise_floor_pct": agg_nf,
        "aggregate_aa_sym_pcts": [round(x, 4) for x in agg_aa_pcts],
        "workloads": re_workloads,
        "aggregate_all11": re_agg,
        "smallest_zcc_os_config": smallest_cfg,
        "smallest_zcc_os_all11_text_bytes": smallest_text,
        "recommended_Os_policy": smallest_cfg,
        "aa_clones_all_binary_identical": clone_ok,
        "pass": bool(clone_ok and os_verdict_ok and smallest_cfg == "m29"),
    }
    (EV_DIR / "ELENCHOS_E07_OS_RECONSTRUCTED.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"[ELENCHOS E07] -Os smallest={smallest_cfg} ({smallest_text} B) | agg_nf={agg_nf}% | clones_ok={clone_ok} | PASS={out['pass']}", flush=True)
    if not out["pass"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
