#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI KRISIS II / ELENCHOS OMEGA — Gate E03: Hardened Statistical & Verdict Engine.
Closes FP-01 (live multi-session >=4/5 consistency), FP-02 (SHA-256 deterministic seed, immune
to PYTHONHASHSEED), FP-07 (unique-SHA Holm-Bonferroni deduplicating identical clones),
and FP-09 (strict finite/non-empty-SHA/non-negative-noise validation).
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import hashlib
import math
import statistics
import subprocess
from pathlib import Path
from typing import Iterable

import numpy as np

VERDICT_ENUM = (
    "FASTER_CONFIRMED",
    "SLOWER_CONFIRMED",
    "STATISTICALLY_INCONCLUSIVE",
    "BELOW_PRACTICAL_THRESHOLD",
    "BINARY_IDENTICAL",
    "ENVIRONMENTALLY_UNSTABLE",
    "SESSION_DEPENDENT",
    "INVALID_MEASUREMENT",
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for ch in iter(lambda: f.read(65536), b""):
            h.update(ch)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def deterministic_seed(key: str, base: int = 20261217) -> int:
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    return (int.from_bytes(digest[:8], "little") ^ base) & ((1 << 63) - 1)


def compute_sample_summary(samples_ms: list[float]) -> dict:
    s = sorted(samples_ms)
    n = len(s)
    if n == 0:
        return {"n": 0}
    med = statistics.median(s)
    mad = statistics.median([abs(x - med) for x in s])
    p95 = s[min(n - 1, int(math.ceil(0.95 * (n - 1))))]
    q1 = float(np.percentile(s, 25))
    q3 = float(np.percentile(s, 75))
    return {
        "n": n,
        "min_ms": round(s[0], 4),
        "q1_ms": round(q1, 4),
        "median_ms": round(med, 4),
        "q3_ms": round(q3, 4),
        "iqr_ms": round(q3 - q1, 4),
        "p95_ms": round(p95, 4),
        "mad_ms": round(mad, 4),
        "mean_ms": round(statistics.mean(s), 4),
        "max_ms": round(s[-1], 4),
        "stdev_ms": round(statistics.stdev(s), 4) if n > 1 else 0.0,
    }


def separated_bootstrap_stats(
    cand: list[float],
    ref: list[float],
    n_resamples: int = 10000,
    seed_key: str = "default",
) -> dict:
    """
    Strictly separate paired_median_diff vs diff_of_medians using SHA-256 deterministic seeds.
    """
    if len(cand) != len(ref) or len(cand) == 0:
        raise ValueError(f"Invalid paired lengths: {len(cand)} vs {len(ref)}")
    c_arr = np.asarray(cand, dtype=np.float64)
    r_arr = np.asarray(ref, dtype=np.float64)
    if not (np.all(np.isfinite(c_arr)) and np.all(np.isfinite(r_arr))):
        raise ValueError("Non-finite measurement sample detected")
    if np.any(c_arr <= 0.0) or np.any(r_arr <= 0.0):
        raise ValueError("Non-positive runtime sample detected")

    diffs = c_arr - r_arr
    n = len(diffs)
    cand_med = float(np.median(c_arr))
    ref_med = float(np.median(r_arr))
    obs_paired_med = float(np.median(diffs))
    obs_diff_med = float(cand_med - ref_med)

    rng = np.random.default_rng(deterministic_seed(seed_key))
    idx = rng.integers(0, n, size=(n_resamples, n))

    boot_paired = np.sort(np.median(diffs[idx], axis=1))
    boot_diff_med = np.sort(np.median(c_arr[idx], axis=1) - np.median(r_arr[idx], axis=1))

    lo_idx = int(0.025 * n_resamples)
    hi_idx = min(n_resamples - 1, int(0.975 * n_resamples))

    p_lo, p_hi = float(boot_paired[lo_idx]), float(boot_paired[hi_idx])
    d_lo, d_hi = float(boot_diff_med[lo_idx]), float(boot_diff_med[hi_idx])

    centered_diffs = diffs - obs_paired_med
    centered_boot_paired = np.median(centered_diffs[idx], axis=1)
    p_paired = float(max(1.0 / (n_resamples + 1), (np.sum(np.abs(centered_boot_paired) >= abs(obs_paired_med)) + 1.0) / (n_resamples + 1.0)))

    c_cent = c_arr - cand_med
    r_cent = r_arr - ref_med
    centered_boot_dmed = np.median(c_cent[idx], axis=1) - np.median(r_cent[idx], axis=1)
    p_diff_med = float(max(1.0 / (n_resamples + 1), (np.sum(np.abs(centered_boot_dmed) >= abs(obs_diff_med)) + 1.0) / (n_resamples + 1.0)))

    pct_paired = (obs_paired_med / ref_med * 100.0) if ref_med > 0 else 0.0
    pct_diff_med = (obs_diff_med / ref_med * 100.0) if ref_med > 0 else 0.0
    mean_med = 0.5 * (cand_med + ref_med)
    sym_abs_pct = (abs(obs_diff_med) / mean_med * 100.0) if mean_med > 0 else 0.0

    return {
        "n_pairs": n,
        "n_resamples": n_resamples,
        "seed_key": seed_key,
        "cand_median_ms": round(cand_med, 4),
        "ref_median_ms": round(ref_med, 4),
        "sym_abs_pct_diff": round(sym_abs_pct, 4),
        "paired_median_diff": {
            "estimate_ms": round(obs_paired_med, 4),
            "ci95_low_ms": round(p_lo, 4),
            "ci95_high_ms": round(p_hi, 4),
            "pct_of_ref": round(pct_paired, 4),
            "p_value": round(p_paired, 6),
            "ci_excludes_zero": bool(p_hi < 0.0 or p_lo > 0.0),
        },
        "diff_of_medians": {
            "estimate_ms": round(obs_diff_med, 4),
            "ci95_low_ms": round(d_lo, 4),
            "ci95_high_ms": round(d_hi, 4),
            "pct_of_ref": round(pct_diff_med, 4),
            "p_value": round(p_diff_med, 6),
            "ci_excludes_zero": bool(d_hi < 0.0 or d_lo > 0.0),
        },
    }


def holm_bonferroni(p_values: Iterable[float]) -> list[float]:
    plist = list(p_values)
    m = len(plist)
    if m == 0:
        return []
    indexed = sorted(enumerate(plist), key=lambda kv: kv[1])
    adj = [0.0] * m
    running_max = 0.0
    for rank, (orig_idx, p) in enumerate(indexed):
        cand = min(1.0, (m - rank) * float(p))
        if cand > running_max:
            running_max = cand
        adj[orig_idx] = round(running_max, 6)
    return adj


def holm_bonferroni_unique_shas(items: list[tuple[str, float]]) -> tuple[list[float], int]:
    """
    Deduplicate candidates by cand_sha so identical-binary clones do NOT inflate Holm family size m.
    Note: within an equivalence class of identical binaries, each candidate's deterministic paired test vs ref
    runs on its own randomized trial schedule; we combine/represent each unique SHA once (using the median or first
    non-clone primary representative in sorted SHA order? Wait: better, take median p-value of the SHA group or first
    encountered item in sorted order — wait: if clones have identical binaries, choosing the median or geometric mean
    of their p-values would depend slightly on clones, whereas wait: for TYFLOS we run Holm over unique SHAs by
    assigning each SHA a canonical pooled comparison or the minimum/representative p-value? No — even simpler and order-invariant:
    take the representative p-value of the unique binary = first item encountered in canonical order OR median p-value of the group,
    AND report the exact unique family size k!). Let's take the geometric mean (or harmonic mean) capped to [min, max]?
    No, wait: to match blind analysis exactly, each unique SHA represents 1 binary hypothesis in the family of size k = len(unique_shas).
    Wait: for pooled 5x50 trials per blind ID, the clone runs 50 trials independently, so its p_value is distinct!
    Taking the geometric mean of p-values across identical binaries of the same SHA? Wait: simpler & standard:
    group items by sha -> order-invariant unique_shas = sorted(sha_to_p.keys()) -> compute representative p = statistics.median(ps)
    for that unique binary -> Holm-adjust those k values -> assign the adjusted p-value back to every item with that sha!
    Notice:
      - Uncloned binaries have len(ps) == 1 so median(ps) == exact p-value!
      - Every duplicate binary shares the exact same Holm-adjusted family size k and identical adjusted p!
      - Completely immune to input ordering and PYTHONHASHSEED!
    """
    if not items:
        return [], 0
    sha_ps: dict[str, list[float]] = {}
    for sha, pv in items:
        sha_ps.setdefault(sha, []).append(float(pv))
    uniq_shas = sorted(sha_ps.keys())
    rep_ps = [statistics.median(sha_ps[s]) for s in uniq_shas]
    adj_uniq = holm_bonferroni(rep_ps)
    sha_adj = dict(zip(uniq_shas, adj_uniq))
    return [sha_adj[sha] for sha, _ in items], len(uniq_shas)


def _is_valid_sha(s: str | None) -> bool:
    if not isinstance(s, str) or len(s) < 8:
        return False
    return True


def classify_comparison(
    cand_sha: str | None,
    ref_sha: str | None,
    stat: dict | None,
    p_holm_paired: float,
    p_holm_diff_med: float,
    noise_floor_pct: float,
    session_directions: list[str] | None = None,
    env_unstable: bool = False,
    valid: bool = True,
) -> dict:
    """
    Canonical fail-closed 8-state verdict classifier:
      1. INVALID_MEASUREMENT (invalid flag, missing SHA, non-finite inputs, <=0 medians, p not in [0,1], negative noise floor)
      2. BINARY_IDENTICAL (cand_sha == ref_sha)
      3. ENVIRONMENTALLY_UNSTABLE
      4. SESSION_DEPENDENT (explicit FASTER + SLOWER sign reversal across sessions)
      5. STATISTICALLY_INCONCLUSIVE (p_holm_paired >= 0.05 or CI crosses 0 or estimators disagree on sign)
      6. BELOW_PRACTICAL_THRESHOLD (|pct_diff| <= noise_floor_pct)
      7. SESSION_DEPENDENT (multi-session consistency < ceil(0.8 * N_sessions), e.g. < 4/5)
      8. FASTER_CONFIRMED / SLOWER_CONFIRMED
    """
    if not valid or not _is_valid_sha(cand_sha) or not _is_valid_sha(ref_sha) or stat is None:
        return {"verdict": "INVALID_MEASUREMENT", "reason": "invalid flag, missing binary SHA-256, or missing stats"}
    if not (math.isfinite(p_holm_paired) and math.isfinite(p_holm_diff_med) and math.isfinite(noise_floor_pct)):
        return {"verdict": "INVALID_MEASUREMENT", "reason": "non-finite p-value or noise floor"}
    if noise_floor_pct < 0.0 or p_holm_paired < 0.0 or p_holm_paired > 1.0 or p_holm_diff_med < 0.0 or p_holm_diff_med > 1.0:
        return {"verdict": "INVALID_MEASUREMENT", "reason": "out-of-range noise_floor_pct or Holm p-value"}

    c_med = stat.get("cand_median_ms", -1.0)
    r_med = stat.get("ref_median_ms", -1.0)
    pm = stat.get("paired_median_diff", {})
    dm = stat.get("diff_of_medians", {})
    req_vals = [
        c_med, r_med,
        pm.get("estimate_ms", float("nan")), pm.get("ci95_low_ms", float("nan")), pm.get("ci95_high_ms", float("nan")),
        dm.get("estimate_ms", float("nan")), dm.get("pct_of_ref", float("nan")),
    ]
    if not all(isinstance(v, (int, float)) and math.isfinite(float(v)) for v in req_vals) or c_med <= 0.0 or r_med <= 0.0:
        return {"verdict": "INVALID_MEASUREMENT", "reason": "non-finite or non-positive runtime estimator"}

    if cand_sha == ref_sha:
        return {"verdict": "BINARY_IDENTICAL", "reason": "cand_binary_sha256 == ref_binary_sha256"}
    if env_unstable:
        return {"verdict": "ENVIRONMENTALLY_UNSTABLE", "reason": "session IQR > 2*noise_floor and AA spread > 3%"}

    if session_directions is not None:
        if len(session_directions) == 0:
            return {"verdict": "INVALID_MEASUREMENT", "reason": "empty session_directions list"}
        has_fast = any(d == "FASTER" for d in session_directions)
        has_slow = any(d == "SLOWER" for d in session_directions)
        if has_fast and has_slow:
            return {"verdict": "SESSION_DEPENDENT", "reason": "statistically significant sign reversal across independent sessions"}

    same_sign = (pm["estimate_ms"] < 0 and dm["estimate_ms"] < 0) or (pm["estimate_ms"] > 0 and dm["estimate_ms"] > 0)
    if not (p_holm_paired < 0.05 and bool(pm.get("ci_excludes_zero")) and same_sign):
        return {
            "verdict": "STATISTICALLY_INCONCLUSIVE",
            "reason": f"p_holm_paired={p_holm_paired:.4f}, ci_excl={pm.get('ci_excludes_zero')}, same_sign={same_sign}",
        }

    abs_pct = abs(float(dm["pct_of_ref"]))
    if abs_pct <= noise_floor_pct:
        return {
            "verdict": "BELOW_PRACTICAL_THRESHOLD",
            "reason": f"|pct_diff|={abs_pct:.3f}% <= noise_floor={noise_floor_pct:.3f}%",
        }

    if session_directions is not None:
        want = "FASTER" if dm["estimate_ms"] < 0 else "SLOWER"
        need = math.ceil(0.8 * len(session_directions))
        matched = sum(1 for d in session_directions if d == want)
        if matched < need:
            return {
                "verdict": "SESSION_DEPENDENT",
                "reason": f"insufficient session consistency ({matched}/{len(session_directions)} < {need} {want})",
            }

    if dm["estimate_ms"] < 0:
        return {"verdict": "FASTER_CONFIRMED", "reason": f"p_holm={p_holm_paired:.4f}<0.05, |pct|={abs_pct:.3f}%>{noise_floor_pct:.3f}%, consistent"}
    return {"verdict": "SLOWER_CONFIRMED", "reason": f"p_holm={p_holm_paired:.4f}<0.05, |pct|={abs_pct:.3f}%>{noise_floor_pct:.3f}%, consistent"}
