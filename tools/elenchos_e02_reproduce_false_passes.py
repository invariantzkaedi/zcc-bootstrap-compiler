#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI KRISIS II / ELENCHOS OMEGA — Gate E02:
Reproduces all 10 confirmed KRISIS I false-pass / determinism conditions BEFORE implementing fixes,
strictly against UNMODIFIED /mnt/d/zcc-krisis-wt/tools and isolated /tmp copies of KRISIS evidence.
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

KRISIS_TOOLS = Path("/mnt/d/zcc-krisis-wt/tools")
KRISIS_EV = Path("/mnt/d/zcc-krisis-wt/evidence/krisis_omega")
KRISIS_VERIFIER = KRISIS_TOOLS / "krisis_independent_verifier.py"
ELENCHOS_EV = Path("/mnt/d/zcc-elenchos-wt/evidence/elenchos_omega")

sys.path.insert(0, str(KRISIS_TOOLS))
import krisis_stats as k_stats  # unmodified KRISIS I module


def run_krisis_verifier_on_copy(ev_copy: Path) -> tuple[int, str]:
    r = subprocess.run(
        [
            "/home/ZKAEDI/.venv/bin/python", "-O", "-B", str(KRISIS_VERIFIER),
            "--evidence-dir", str(ev_copy),
            "--zcc-bin", "/mnt/d/zcc-krisis-wt/zcc",
            "--root-dir", "/mnt/d/zcc-krisis-wt",
            "--no-predecessors", "--no-k22",
        ],
        capture_output=True, text=True, timeout=60,
    )
    return r.returncode, (r.stdout + "\n" + r.stderr).strip()[:300]


def make_dummy_stat(est=-5.0, pct=-5.0):
    return {
        "cand_median_ms": 95.0,
        "ref_median_ms": 100.0,
        "paired_median_diff": {"estimate_ms": est, "ci95_low_ms": -7.0, "ci95_high_ms": -3.0, "pct_of_ref": pct, "p_value": 0.001, "ci_excludes_zero": True},
        "diff_of_medians": {"estimate_ms": est, "ci95_low_ms": -7.0, "ci95_high_ms": -3.0, "pct_of_ref": pct, "p_value": 0.001, "ci_excludes_zero": True},
    }


def main():
    print("[E02] Reproducing 10 confirmed KRISIS I false-pass conditions before applying fixes...", flush=True)
    repro = []

    # FP01: Dead multi-session consistency variable in krisis_stats.classify_comparison
    v1 = k_stats.classify_comparison(
        "sha_a", "sha_b", make_dummy_stat(), 0.001, 0.001, 2.0,
        session_directions=["INCONCLUSIVE", "FASTER", "FASTER", "FASTER", "INCONCLUSIVE"],
    )
    repro.append({
        "id": "FP01_dead_multisession_consistency",
        "observed_krisis_output": v1,
        "reproduced": (v1["verdict"] == "FASTER_CONFIRMED"),
        "detail": "krisis_stats computed 'consistent' for 3/5 sessions and never enforced >=4/5 consistency.",
    })

    # FP02: PYTHONHASHSEED nondeterminism via builtin hash()
    s1 = subprocess.check_output(["/home/ZKAEDI/.venv/bin/python", "-O", "-B", "-c", "print(9101 + hash('all11_aggregateBLIND_01BLIND_02') % 997)"], env={**os.environ, "PYTHONHASHSEED": "1"}, text=True).strip()
    s2 = subprocess.check_output(["/home/ZKAEDI/.venv/bin/python", "-O", "-B", "-c", "print(9101 + hash('all11_aggregateBLIND_01BLIND_02') % 997)"], env={**os.environ, "PYTHONHASHSEED": "99999"}, text=True).strip()
    repro.append({
        "id": "FP02_pythonhashseed_nondeterminism",
        "seed_PYTHONHASHSEED_1": int(s1),
        "seed_PYTHONHASHSEED_99999": int(s2),
        "reproduced": (s1 != s2),
        "detail": "Builtin hash() varies across processes unless PYTHONHASHSEED is ignored in favor of SHA-256 seeds.",
    })

    with tempfile.TemporaryDirectory(prefix="elenchos_e02_") as td:
        tmp = Path(td)

        def copy_ev(tag: str) -> Path:
            dst = tmp / tag
            shutil.copytree(KRISIS_EV, dst)
            return dst

        # FP03: Tamper recommended_O2_policy -> m31 in TYFLOS_UNBLIND_REPORT.json
        e3 = copy_ev("fp03")
        up = e3 / "TYFLOS_UNBLIND_REPORT.json"
        u = json.loads(up.read_text(encoding="utf-8"))
        u["k00_policy_adjudication_O2"]["recommended_O2_policy"] = "m31"
        up.write_text(json.dumps(u), encoding="utf-8")
        rc3, out3 = run_krisis_verifier_on_copy(e3)
        repro.append({
            "id": "FP03_unreconstructed_policy_tamper",
            "krisis_verifier_rc": rc3, "output": out3,
            "reproduced": (rc3 == 0),
        })

        # FP04: Empty K10 negative_mutation_controls=[] while summary says 8
        e4 = copy_ev("fp04")
        k10p = e4 / "K10_APODEIXIS_Z3.json"
        k10 = json.loads(k10p.read_text(encoding="utf-8"))
        k10["negative_mutation_controls"] = []
        k10p.write_text(json.dumps(k10), encoding="utf-8")
        rc4, out4 = run_krisis_verifier_on_copy(e4)
        repro.append({
            "id": "FP04_empty_z3_negative_controls",
            "krisis_verifier_rc": rc4, "output": out4,
            "reproduced": (rc4 == 0),
        })

        # FP05: Swapped blind_to_true in unblind report + blank timestamps
        e5 = copy_ev("fp05")
        up5 = e5 / "TYFLOS_UNBLIND_REPORT.json"
        u5 = json.loads(up5.read_text(encoding="utf-8"))
        keys = sorted(u5["blind_to_true"].keys())
        u5["blind_to_true"][keys[0]], u5["blind_to_true"][keys[1]] = u5["blind_to_true"][keys[1]], u5["blind_to_true"][keys[0]]
        u5["unblinded_utc"] = ""
        up5.write_text(json.dumps(u5), encoding="utf-8")
        sp5 = e5 / "TYFLOS_BLIND_ANALYSIS_SEALED.json"
        s5 = json.loads(sp5.read_text(encoding="utf-8"))
        s5["sealed_utc"] = ""
        sb5 = (json.dumps(s5, separators=(",", ":")) + "\n").encode("utf-8")
        sp5.write_bytes(sb5)
        import hashlib
        srp5 = e5 / "TYFLOS_BLIND_ANALYSIS_SEAL.sha256"
        sr5 = json.loads(srp5.read_text(encoding="utf-8"))
        sr5["blind_analysis_sha256"] = hashlib.sha256(sb5).hexdigest()
        srp5.write_text(json.dumps(sr5), encoding="utf-8")
        u5["blind_analysis_sha256_verified"] = sr5["blind_analysis_sha256"]
        up5.write_text(json.dumps(u5), encoding="utf-8")
        rc5, out5 = run_krisis_verifier_on_copy(e5)
        repro.append({
            "id": "FP05_swapped_unblind_key_and_blank_timestamps",
            "krisis_verifier_rc": rc5, "output": out5,
            "reproduced": (rc5 == 0),
        })

        # FP06: Corrupt K08 clone verdicts & empty K12 isolated_builds while keeping pass=True
        e6 = copy_ev("fp06")
        k08p = e6 / "K08_OS_FULL11_QUALIFICATION.json"
        k08 = json.loads(k08p.read_text(encoding="utf-8"))
        first_w = next(iter(k08["workloads"].keys()))
        k08["workloads"][first_w]["configs"]["clone_m00_os"]["vs_m00"]["classification"]["verdict"] = "FASTER_CONFIRMED"
        k08p.write_text(json.dumps(k08), encoding="utf-8")
        k12p = e6 / "K12_K20_DETERMINISM_CLEANROOM.json"
        k12 = json.loads(k12p.read_text(encoding="utf-8"))
        k12["k20_compiler_determinism"]["isolated_builds"] = []
        k12p.write_text(json.dumps(k12), encoding="utf-8")
        rc6, out6 = run_krisis_verifier_on_copy(e6)
        repro.append({
            "id": "FP06_hardcoded_gate_pass_and_unverified_inner_fields",
            "krisis_verifier_rc": rc6, "output": out6,
            "reproduced": (rc6 == 0),
        })

        # FP07: Unused seen_shas in krisis_tyflos_analyze.py -> Holm family includes duplicate clones
        ta_txt = (KRISIS_TOOLS / "krisis_tyflos_analyze.py").read_text(encoding="utf-8")
        repro_fp7 = ("seen_shas.add(p[\"cand_sha\"])" in ta_txt) and ("fam_indices.append((idx, p))" in ta_txt)
        repro.append({
            "id": "FP07_duplicate_clone_holm_inflation",
            "reproduced": repro_fp7,
            "detail": "fam_indices appended non-identical SHAs unconditionally instead of deduplicating clones via seen_shas (m=7 or 8 instead of 5).",
        })

        # FP08: Literal config strings & hardcoded 0.5 noise floor in K08
        k08_txt = (KRISIS_TOOLS / "krisis_k08_os_full11.py").read_text(encoding="utf-8")
        repro_fp8 = ('ks.classify_comparison(cn, "m00", st, hp[cn], hd[cn], noise_floor_pct=0.5)' in k08_txt)
        repro.append({
            "id": "FP08_os_hardcoded_noise_and_string_sha",
            "reproduced": repro_fp8,
            "detail": "krisis_k08_os_full11 passed literal config name strings and hardcoded noise_floor_pct=0.5 on aggregate -Os classification.",
        })

        # FP09: Empty/missing SHA and negative noise_floor / NaN bypass INVALID_MEASUREMENT
        v9a = k_stats.classify_comparison("", "", make_dummy_stat(), 0.001, 0.001, 2.0)
        v9b = k_stats.classify_comparison("sha_a", "sha_b", make_dummy_stat(), float("nan"), float("nan"), -5.0)
        repro.append({
            "id": "FP09_missing_sha_and_nan_bypass",
            "empty_sha_verdict": v9a["verdict"],
            "nan_neg_noise_verdict": v9b["verdict"],
            "reproduced": (v9a["verdict"] != "INVALID_MEASUREMENT" and v9b["verdict"] != "INVALID_MEASUREMENT"),
        })

        # FP10: Unrandomized identical trial_orders + negative sample injected without tripping KRISIS verifier
        e10 = copy_ev("fp10")
        s1p = e10 / "TYFLOS_RAW_SESSION_1.json"
        s1d = json.loads(s1p.read_text(encoding="utf-8"))
        wk0 = next(iter(s1d["workloads"].keys()))
        bids = sorted(s1d["workloads"][wk0]["samples_ms"].keys())
        s1d["workloads"][wk0]["trial_orders"] = [bids for _ in range(50)]
        s1d["workloads"][wk0]["samples_ms"][bids[0]][0] = -5.0
        s1p.write_text(json.dumps(s1d), encoding="utf-8")
        rc10, out10 = run_krisis_verifier_on_copy(e10)
        repro.append({
            "id": "FP10_unrandomized_trial_orders_and_negative_samples",
            "krisis_verifier_rc": rc10, "output": out10,
            "reproduced": (rc10 == 0),
        })

    rep_cnt = sum(1 for r in repro if r["reproduced"])
    out = {
        "schema": "zkaedi.elenchos.e02_false_pass_reproductions.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "target_under_test": "/mnt/d/zcc-krisis-wt (unmodified KRISIS I)",
        "total_conditions": len(repro),
        "reproduced_count": rep_cnt,
        "conditions": repro,
        "pass": (rep_cnt == 10),
    }
    (ELENCHOS_EV / "E02_FALSE_PASS_REPRODUCTIONS.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"[E02] Reproduced false-pass conditions: {rep_cnt}/10 PASS={out['pass']}", flush=True)
    if not out["pass"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
