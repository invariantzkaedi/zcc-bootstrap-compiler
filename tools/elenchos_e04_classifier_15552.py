#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI KRISIS II / ELENCHOS OMEGA — Gate E04:
Exhaustive 15,552-Scenario Orthogonal Classifier Verification (2x3x2x3x3x2x3x3x8 = 15,552)
+ Cross-PYTHONHASHSEED Bootstrap Determinism Proof.
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import datetime
import itertools
import json
import math
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import elenchos_stats as es

EV_DIR = Path("/mnt/d/zcc-elenchos-wt/evidence/elenchos_omega")


def spec_oracle(
    valid: bool,
    bin_id: str,
    env_unstable: bool,
    p_sign: str,
    d_sign: str,
    ci_excl: bool,
    p_holm: float,
    eff_band: str,
    sess_key: str,
    sess_dirs: list[str] | None,
) -> str:
    if not valid or bin_id == "MISSING_HASH":
        return "INVALID_MEASUREMENT"
    if bin_id == "IDENTICAL":
        return "BINARY_IDENTICAL"
    if env_unstable:
        return "ENVIRONMENTALLY_UNSTABLE"
    if sess_key == "MIXED_REVERSAL":
        return "SESSION_DEPENDENT"
    same_sign = (p_sign == "NEG" and d_sign == "NEG") or (p_sign == "POS" and d_sign == "POS")
    if not (p_holm < 0.05 and ci_excl and same_sign):
        return "STATISTICALLY_INCONCLUSIVE"
    if eff_band in ("BOUNDARY_EQUAL", "BELOW"):
        return "BELOW_PRACTICAL_THRESHOLD"
    if sess_dirs is not None:
        want = "FASTER" if d_sign == "NEG" else "SLOWER"
        if sum(1 for d in sess_dirs if d == want) < math.ceil(0.8 * len(sess_dirs)):
            return "SESSION_DEPENDENT"
    return "FASTER_CONFIRMED" if d_sign == "NEG" else "SLOWER_CONFIRMED"


def main():
    print("[E04] Running exhaustive 15,552-scenario statistical classifier verification...", flush=True)
    valid_vals = [True, False]
    bin_vals = ["DIFFERENT", "IDENTICAL", "MISSING_HASH"]
    env_vals = [False, True]
    p_signs = ["NEG", "ZERO", "POS"]
    d_signs = ["NEG", "ZERO", "POS"]
    ci_vals = [True, False]
    p_holms = [0.001, 0.05, 0.25]
    eff_bands = [("ABOVE", 5.0, 2.0), ("BOUNDARY_EQUAL", 2.0, 2.0), ("BELOW", 0.5, 2.0)]
    sess_patterns = [
        ("NONE", None),
        ("5_FAST", ["FASTER"] * 5),
        ("4_FAST_1_INC", ["FASTER", "FASTER", "INCONCLUSIVE", "FASTER", "FASTER"]),
        ("3_FAST_2_INC", ["INCONCLUSIVE", "FASTER", "FASTER", "FASTER", "INCONCLUSIVE"]),
        ("5_SLOW", ["SLOWER"] * 5),
        ("4_SLOW_1_INC", ["SLOWER", "INCONCLUSIVE", "SLOWER", "SLOWER", "SLOWER"]),
        ("3_SLOW_2_INC", ["SLOWER", "INCONCLUSIVE", "SLOWER", "SLOWER", "INCONCLUSIVE"]),
        ("MIXED_REVERSAL", ["FASTER", "INCONCLUSIVE", "SLOWER", "INCONCLUSIVE", "INCONCLUSIVE"]),
    ]

    sign_to_val = {"NEG": -1.0, "ZERO": 0.0, "POS": 1.0}
    total = 0
    matched = 0
    verdict_counts = {v: 0 for v in es.VERDICT_ENUM}
    invariants_violated = []
    mismatches = []

    for valid, bin_id, env_u, ps, ds, ci_ex, ph, (eb, mag, nf), (sk, sd) in itertools.product(
        valid_vals, bin_vals, env_vals, p_signs, d_signs, ci_vals, p_holms, eff_bands, sess_patterns
    ):
        total += 1
        c_sha = "sha_cand_001" if bin_id != "MISSING_HASH" else ""
        r_sha = "sha_cand_001" if bin_id == "IDENTICAL" else ("sha_ref_002" if bin_id == "DIFFERENT" else "sha_ref_002")
        p_est = sign_to_val[ps] * mag
        d_est = sign_to_val[ds] * mag
        pct_ref = sign_to_val[ds] * mag
        stat = {
            "cand_median_ms": 100.0 + d_est,
            "ref_median_ms": 100.0,
            "paired_median_diff": {
                "estimate_ms": p_est,
                "ci95_low_ms": p_est - 0.5,
                "ci95_high_ms": p_est + 0.5,
                "pct_of_ref": sign_to_val[ps] * mag,
                "p_value": ph,
                "ci_excludes_zero": ci_ex,
            },
            "diff_of_medians": {
                "estimate_ms": d_est,
                "ci95_low_ms": d_est - 0.5,
                "ci95_high_ms": d_est + 0.5,
                "pct_of_ref": pct_ref,
                "p_value": ph,
                "ci_excludes_zero": ci_ex,
            },
        }
        got = es.classify_comparison(c_sha, r_sha, stat, ph, ph, nf, session_directions=sd, env_unstable=env_u, valid=valid)["verdict"]
        exp = spec_oracle(valid, bin_id, env_u, ps, ds, ci_ex, ph, eb, sk, sd)
        verdict_counts[got] = verdict_counts.get(got, 0) + 1
        if got == exp:
            matched += 1
        elif len(mismatches) < 10:
            mismatches.append({"got": got, "exp": exp, "params": [valid, bin_id, env_u, ps, ds, ci_ex, ph, eb, sk]})

        # Safety invariants (zero false discoveries!)
        if bin_id == "IDENTICAL" and valid and got in ("FASTER_CONFIRMED", "SLOWER_CONFIRMED"):
            invariants_violated.append(("identical_binary_speedup", total))
        if sk in ("3_FAST_2_INC", "3_SLOW_2_INC") and got in ("FASTER_CONFIRMED", "SLOWER_CONFIRMED"):
            invariants_violated.append(("3_of_5_false_confirm", total))
        if ph >= 0.05 and got in ("FASTER_CONFIRMED", "SLOWER_CONFIRMED"):
            invariants_violated.append(("alpha_boundary_confirm", total))
        if eb in ("BOUNDARY_EQUAL", "BELOW") and got in ("FASTER_CONFIRMED", "SLOWER_CONFIRMED"):
            invariants_violated.append(("noise_boundary_confirm", total))
        if ps != ds and got in ("FASTER_CONFIRMED", "SLOWER_CONFIRMED"):
            invariants_violated.append(("sign_disagreement_confirm", total))

    # Also test cross-PYTHONHASHSEED bootstrap invariance explicitly
    py_code = (
        "import json, sys; sys.path.insert(0, '/mnt/d/zcc-elenchos-wt/tools'); "
        "import elenchos_stats as es; "
        "c=[10.1,10.3,9.9,10.0,10.2,10.4,9.8,10.1,10.0,10.2]; "
        "r=[10.8,10.7,10.5,10.9,10.6,11.0,10.4,10.7,10.8,10.6]; "
        "print(json.dumps(es.separated_bootstrap_stats(c, r, 5000, 'test_key'), sort_keys=True))"
    )
    o1 = subprocess.check_output(["/home/ZKAEDI/.venv/bin/python", "-O", "-B", "-c", py_code], env={**os.environ, "PYTHONHASHSEED": "1"}, text=True).strip()
    o2 = subprocess.check_output(["/home/ZKAEDI/.venv/bin/python", "-O", "-B", "-c", py_code], env={**os.environ, "PYTHONHASHSEED": "99999"}, text=True).strip()
    det_match = (o1 == o2)

    passed = (total == 15552 and matched == 15552 and len(invariants_violated) == 0 and det_match)
    out = {
        "schema": "zkaedi.elenchos.e04_classifier_15552.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "dimensions": "2 x 3 x 2 x 3 x 3 x 2 x 3 x 3 x 8 = 15552",
        "total_scenarios": total,
        "oracle_exact_matches": matched,
        "verdict_distribution": verdict_counts,
        "safety_invariants_violated": invariants_violated,
        "cross_pythonhashseed_bootstrap_identical": det_match,
        "pass": passed,
    }
    (EV_DIR / "E04_CLASSIFIER_15552_MATRIX.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"[E04] Scenarios={matched}/{total} | Invariants_violated={len(invariants_violated)} | Cross-PYTHONHASHSEED={det_match} | PASS={passed}", flush=True)
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
