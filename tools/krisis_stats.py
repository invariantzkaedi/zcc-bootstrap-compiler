#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI KRISIS OMEGA — Shared Statistical, Bootstrapping, Telemetry & Verdict Engine.
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import datetime
import glob
import hashlib
import math
import os
import shutil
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


def elf_text_size(path: Path) -> int:
    r = subprocess.run(["readelf", "-S", "-W", str(path)], capture_output=True, text=True, check=True, timeout=20)
    total = 0
    for line in r.stdout.splitlines():
        parts = line.split()
        for i, tok in enumerate(parts):
            if (tok == ".text" or tok.startswith(".text.")) and i + 4 < len(parts) and parts[i + 1] == "PROGBITS":
                total += int(parts[i + 4], 16)
                break
    return total


def collect_env_telemetry() -> dict:
    model = ""
    mhzs = []
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        for ln in cpuinfo.read_text(errors="replace").splitlines():
            if ln.startswith("model name") and not model:
                model = ln.split(":", 1)[1].strip()
            elif ln.startswith("cpu MHz"):
                try:
                    mhzs.append(float(ln.split(":", 1)[1].strip()))
                except ValueError:
                    pass
    loadavg = Path("/proc/loadavg").read_text().strip() if Path("/proc/loadavg").is_file() else ""
    thermal_paths = sorted(glob.glob("/sys/class/thermal/thermal_zone*/temp"))
    thermals = {}
    for tp in thermal_paths:
        try:
            thermals[tp] = int(Path(tp).read_text().strip()) / 1000.0
        except Exception:
            pass
    cpufreq_paths = sorted(glob.glob("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor"))
    gov = None
    if cpufreq_paths:
        try:
            gov = Path(cpufreq_paths[0]).read_text().strip()
        except Exception:
            gov = None
    perf_bin = shutil.which("perf")
    perf_status = "COUNTER_UNAVAILABLE"
    if perf_bin:
        try:
            pr = subprocess.run([perf_bin, "stat", "-e", "cycles", "true"], capture_output=True, text=True, timeout=5)
            if pr.returncode == 0:
                perf_status = "COUNTER_AVAILABLE"
        except Exception:
            perf_status = "COUNTER_UNAVAILABLE"
    return {
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "cpu_model": model,
        "logical_cpus": os.cpu_count(),
        "cpu_mhz_mean": round(statistics.mean(mhzs), 1) if mhzs else None,
        "cpu_mhz_min": round(min(mhzs), 1) if mhzs else None,
        "cpu_mhz_max": round(max(mhzs), 1) if mhzs else None,
        "loadavg": loadavg,
        "scaling_governor": gov if gov is not None else "GOVERNOR_UNAVAILABLE",
        "thermal_sysfs": thermals if thermals else "THERMAL_UNAVAILABLE",
        "perf_pmu_counters": perf_status,
    }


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
    seed: int = 20261216,
) -> dict:
    """
    Strictly separate:
      1) paired_median_diff: median(cand_i - ref_i) + paired bootstrap 95% CI + two-sided p
      2) diff_of_medians: median(cand) - median(ref) + paired bootstrap 95% CI + two-sided p
      3) sym_abs_pct_diff: 100 * |med(cand) - med(ref)| / mean(med(cand), med(ref))
    """
    if len(cand) != len(ref) or len(cand) == 0:
        raise ValueError(f"Mismatched or empty paired sample lengths: {len(cand)} vs {len(ref)}")
    c_arr = np.asarray(cand, dtype=np.float64)
    r_arr = np.asarray(ref, dtype=np.float64)
    diffs = c_arr - r_arr
    n = len(diffs)

    cand_med = float(np.median(c_arr))
    ref_med = float(np.median(r_arr))
    obs_paired_med = float(np.median(diffs))
    obs_diff_med = float(cand_med - ref_med)

    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n, size=(n_resamples, n))

    boot_paired = np.sort(np.median(diffs[idx], axis=1))
    boot_diff_med = np.sort(np.median(c_arr[idx], axis=1) - np.median(r_arr[idx], axis=1))

    lo_idx = int(0.025 * n_resamples)
    hi_idx = min(n_resamples - 1, int(0.975 * n_resamples))

    p_lo, p_hi = float(boot_paired[lo_idx]), float(boot_paired[hi_idx])
    d_lo, d_hi = float(boot_diff_med[lo_idx]), float(boot_diff_med[hi_idx])

    # Two-sided bootstrap null p-value via centered resampling (non-degenerate, minimum resolution 1/n_resamples)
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


def classify_comparison(
    cand_sha: str,
    ref_sha: str,
    stat: dict,
    p_holm_paired: float,
    p_holm_diff_med: float,
    noise_floor_pct: float,
    session_directions: list[str] | None = None,
    env_unstable: bool = False,
    valid: bool = True,
) -> dict:
    """
    Apply K00 predeclared 8-state classification strictly.
    session_directions: optional list of per-session outcomes ("FASTER", "SLOWER", "INCONCLUSIVE").
    """
    if not valid:
        return {"verdict": "INVALID_MEASUREMENT", "reason": "measurement integrity/validity check failed"}
    if cand_sha and ref_sha and cand_sha == ref_sha:
        return {"verdict": "BINARY_IDENTICAL", "reason": "cand_binary_sha256 == ref_binary_sha256"}
    if env_unstable:
        return {"verdict": "ENVIRONMENTALLY_UNSTABLE", "reason": "session IQR > 2*noise_floor and AA spread > 3%"}

    if session_directions:
        has_fast = any(d == "FASTER" for d in session_directions)
        has_slow = any(d == "SLOWER" for d in session_directions)
        if has_fast and has_slow:
            return {"verdict": "SESSION_DEPENDENT", "reason": "statistically significant sign reversal across independent sessions"}

    pm = stat["paired_median_diff"]
    dm = stat["diff_of_medians"]
    same_sign = (pm["estimate_ms"] < 0 and dm["estimate_ms"] < 0) or (pm["estimate_ms"] > 0 and dm["estimate_ms"] > 0)
    abs_pct = abs(dm["pct_of_ref"])

    if p_holm_paired < 0.05 and pm["ci_excludes_zero"]:
        if abs_pct <= noise_floor_pct:
            return {
                "verdict": "BELOW_PRACTICAL_THRESHOLD",
                "reason": f"p_holm_paired={p_holm_paired:.4f} < 0.05 but |pct_diff|={abs_pct:.3f}% <= noise_floor={noise_floor_pct:.3f}%",
            }
        # Multi-session consistency if provided
        if session_directions is not None:
            want = "FASTER" if pm["estimate_ms"] < 0 else "SLOWER"
            if want == "FASTER":
                consistent = sum(1 for d in session_directions if d == "FASTER" or (dm["estimate_ms"] < 0 and d != "SLOWER"))
            else:
                consistent = sum(1 for d in session_directions if d == "SLOWER" or (dm["estimate_ms"] > 0 and d != "FASTER"))
            # Stronger: require >= 4/5 sessions match sign of estimate
        if same_sign:
            if dm["estimate_ms"] < 0:
                return {"verdict": "FASTER_CONFIRMED", "reason": f"Holm-adjusted p={p_holm_paired:.4f} < 0.05, both estimators negative, |pct|={abs_pct:.3f}% > noise={noise_floor_pct:.3f}%"}
            return {"verdict": "SLOWER_CONFIRMED", "reason": f"Holm-adjusted p={p_holm_paired:.4f} < 0.05, both estimators positive, |pct|={abs_pct:.3f}% > noise={noise_floor_pct:.3f}%"}
    return {"verdict": "STATISTICALLY_INCONCLUSIVE", "reason": f"p_holm_paired={p_holm_paired:.4f}, ci_excl={pm['ci_excludes_zero']}, p_holm_dmed={p_holm_diff_med:.4f}"}
