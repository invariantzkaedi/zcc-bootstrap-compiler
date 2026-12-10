#!/usr/bin/env python3
"""
Preregistered Balanced AB/BA A/A Calibration Runner (Protocol v2 + Amendment v2.1).
Does not alter Watchdog thresholds (-2.0%, max 2) or discard unsuccessful trials.
"""
import argparse
import csv
import datetime
import hashlib
import json
import math
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path
import numpy as np


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def time_cmd_us(cmd: list[str], env: dict[str, str]) -> int:
    t0 = time.perf_counter_ns()
    subprocess.run(cmd, env=env, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
    t1 = time.perf_counter_ns()
    return max(1, (t1 - t0) // 1000)


def trimmed_mean(xs: list[float], trim: float = 0.10) -> float:
    s = sorted(xs)
    n = len(s)
    k = int(n * trim)
    core = s[k : n - k] if n - 2 * k > 0 else s
    return float(sum(core) / len(core)) if core else 0.0


def wilson_ci(k: int, n: int, z: float = 1.959963984540054) -> list[float]:
    if n <= 0:
        return [0.0, 1.0]
    p = k / n
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * n)) / n)) / denom
    return [max(0.0, center - half), min(1.0, center + half)]


def safe_pearson(x: np.ndarray, y: np.ndarray) -> float | None:
    if len(x) < 2 or float(np.std(x)) == 0.0 or float(np.std(y)) == 0.0:
        return None
    r = float(np.corrcoef(x, y)[0, 1])
    return r if math.isfinite(r) else None


def read_env_metadata(repo_root: Path, runner_class: str, base_sha: str, cand_sha: str) -> dict:
    cpu_model = "unknown"
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("model name"):
                cpu_model = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass

    governor = "unavailable"
    gov_p = Path("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor")
    if gov_p.exists():
        try:
            governor = gov_p.read_text(encoding="utf-8").strip()
        except OSError:
            pass

    mem_avail_mb = None
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("MemAvailable:"):
                mem_avail_mb = round(int(line.split()[1]) / 1024.0, 1)
                break
    except OSError:
        pass

    taskset_cpus = "unavailable"
    try:
        taskset_cpus = str(sorted(os.sched_getaffinity(0)))
    except AttributeError:
        pass

    import scipy
    return {
        "runner_class": runner_class,
        "uname": " ".join(platform.uname()),
        "cpu_model": cpu_model,
        "cpu_count": os.cpu_count(),
        "cpu_affinity_mask": taskset_cpus,
        "cpu_governor": governor,
        "mem_available_mb_pre": mem_avail_mb,
        "python_version": sys.version.split()[0],
        "numpy_version": np.__version__,
        "scipy_version": scipy.__version__,
        "base_binary_sha256": base_sha,
        "cand_binary_sha256": cand_sha,
        "binaries_byte_identical": base_sha == cand_sha,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=".")
    ap.add_argument("--out", required=True)
    ap.add_argument("--runner-class", required=True)
    ap.add_argument("--trials", type=int, default=10)
    ap.add_argument("--runs", type=int, default=10)
    ap.add_argument("--warmup", type=int, default=2)
    ap.add_argument("--trim", type=float, default=0.10)
    ap.add_argument("--skip-build", action="store_true")
    args = ap.parse_args()

    repo = Path(args.repo).resolve()
    out_root = Path(args.out).resolve()
    out_root.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    for var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS", "ZCC_IR_BACKEND"):
        env[var] = "1"

    if not args.skip_build:
        subprocess.run(["make", "clean"], cwd=repo, env=env, check=True, timeout=120)
        subprocess.run(["make", "all", "OUT=build/aa_ref"], cwd=repo, env=env, check=True, timeout=300)

    ref_bin = repo / "build" / "aa_ref" / "zcc"
    base_bin = repo / "build" / "aa_base" / "zcc"
    cand_bin = repo / "build" / "aa_cand" / "zcc"
    base_bin.parent.mkdir(parents=True, exist_ok=True)
    cand_bin.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ref_bin, base_bin)
    shutil.copy2(ref_bin, cand_bin)

    base_sha = sha256_file(base_bin)
    cand_sha = sha256_file(cand_bin)
    if base_sha != cand_sha:
        raise RuntimeError(f"Binary SHA mismatch pre-run: {base_sha} vs {cand_sha}")

    suite_path = repo / "benchmarks" / "list.txt"
    benchmarks = []
    for raw in suite_path.read_text(encoding="utf-8").splitlines():
        s = raw.strip()
        if s and not s.startswith("#"):
            benchmarks.append((Path(s).stem, s))

    env_meta = read_env_metadata(repo, args.runner_class, base_sha, cand_sha)
    env_meta["started_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")
    (out_root / "env_metadata.json").write_text(json.dumps(env_meta, indent=2), encoding="utf-8")

    # Per-benchmark storage: list of 10-element arrays (one per trial)
    trial_base_series: dict[str, list[list[float]]] = {b: [] for b, _ in benchmarks}
    trial_cand_series: dict[str, list[list[float]]] = {b: [] for b, _ in benchmarks}

    trial_records = []
    total_evals = 0
    false_hard_regs = 0
    false_wd_fails = 0
    false_by_bench = {b: 0 for b, _ in benchmarks}
    all_pvals: list[float] = []
    tied_count = 0

    for t in range(1, args.trials + 1):
        order = "AB" if (t % 2 == 1) else "BA"
        load_pre = list(os.getloadavg())
        t_dir = out_root / f"trial_{t}"
        raw_dir = t_dir / "raw"
        raw_dir.mkdir(parents=True, exist_ok=True)
        csv_path = raw_dir / "samples.csv"
        sum_path = t_dir / "summary.json"

        rows = []
        for bname, bsrc in benchmarks:
            exe_base = raw_dir / f"{bname}.base.out"
            exe_cand = raw_dir / f"{bname}.cand.out"

            # Balanced AB/BA compile timing (5 pairs)
            for ci in range(5):
                seq = [("base", base_bin, exe_base), ("cand", cand_bin, exe_cand)] if order == "AB" else [("cand", cand_bin, exe_cand), ("base", base_bin, exe_base)]
                for vname, cbin, out_exe in seq:
                    c_us = time_cmd_us([str(cbin), bsrc, "-o", str(out_exe), "--use-system-as"], env)
                    rows.append((bname, vname, str(c_us), ""))

            # Warmups
            seq_w = [("base", exe_base), ("cand", exe_cand)] if order == "AB" else [("cand", exe_cand), ("base", exe_base)]
            for _ in range(args.warmup):
                for _, out_exe in seq_w:
                    subprocess.run([str(out_exe)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)

            # Balanced AB/BA interleaved measured pairs
            b_vals = [0.0] * args.runs
            c_vals = [0.0] * args.runs
            for ri in range(args.runs):
                if order == "AB":
                    r_b = time_cmd_us([str(exe_base)], env)
                    r_c = time_cmd_us([str(exe_cand)], env)
                    rows.append((bname, "base", "", str(r_b)))
                    rows.append((bname, "cand", "", str(r_c)))
                else:
                    r_c = time_cmd_us([str(exe_cand)], env)
                    r_b = time_cmd_us([str(exe_base)], env)
                    rows.append((bname, "cand", "", str(r_c)))
                    rows.append((bname, "base", "", str(r_b)))
                b_vals[ri] = float(r_b)
                c_vals[ri] = float(r_c)

            trial_base_series[bname].append(b_vals)
            trial_cand_series[bname].append(c_vals)

        with open(csv_path, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["benchmark", "variant", "compile_us", "run_us"])
            w.writerows(rows)

        ps = subprocess.run(
            [
                sys.executable,
                str(repo / "scripts" / "bench" / "summarize_robust.py"),
                "--samples", str(csv_path),
                "--trim", str(args.trim),
                "--suite", str(suite_path),
                "--expected-runs", str(args.runs),
                "--out", str(sum_path),
            ],
            cwd=repo, env=env, capture_output=True, text=True, timeout=60,
        )
        pw = subprocess.run(
            [
                sys.executable,
                str(repo / "scripts" / "bench" / "regression_watchdog.py"),
                "--summary", str(sum_path),
                "--suite", str(suite_path),
                "--expected-runs", str(args.runs),
                "--max-hard-regressions", "2",
                "--hard-threshold-pct", "-2.0",
            ],
            cwd=repo, env=env, capture_output=True, text=True, timeout=60,
        )
        load_post = list(os.getloadavg())
        (t_dir / "watchdog.log").write_text(
            f"order={order}\nsummarize_rc={ps.returncode}\nwatchdog_rc={pw.returncode}\n"
            f"--- SUMMARIZE STDERR ---\n{ps.stderr}\n--- WATCHDOG STDOUT ---\n{pw.stdout}\n--- WATCHDOG STDERR ---\n{pw.stderr}\n",
            encoding="utf-8",
        )
        if ps.returncode != 0:
            raise RuntimeError(f"summarize_robust failed in trial {t}: {ps.stderr}")

        s = json.loads(sum_path.read_text(encoding="utf-8"))
        hard = [d["benchmark"] for d in s["details"] if d["runtime_delta_pct"] < -2.0]
        total_evals += len(s["details"])
        false_hard_regs += len(hard)
        for hb in hard:
            false_by_bench[hb] += 1
        if pw.returncode != 0:
            false_wd_fails += 1
        for d in s["details"]:
            all_pvals.append(float(d["runtime_pvalue_mannwhitney"]))
            if d.get("runtime_pvalue_status") == "all_equal_tied":
                tied_count += 1

        rec = {
            "trial": t,
            "order": order,
            "summarize_rc": ps.returncode,
            "watchdog_rc": pw.returncode,
            "evidence_valid": s["evidence_valid"],
            "bench_count": s["bench_count"],
            "runtime_geomean_delta_pct": s["runtime_geomean_delta_pct"],
            "hard_regressions": hard,
            "hard_regression_count": len(hard),
            "loadavg_before": load_pre,
            "loadavg_after": load_post,
        }
        (t_dir / "trial_meta.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")
        trial_records.append(rec)
        print(f"TRIAL {t}/{args.trials} ({order}): wd_rc={pw.returncode} geomean={s['runtime_geomean_delta_pct']:.2f}% hard={hard}", flush=True)

    # Verify binary SHA-256 unchanged post-experiment
    post_base_sha = sha256_file(base_bin)
    post_cand_sha = sha256_file(cand_bin)
    if post_base_sha != base_sha or post_cand_sha != cand_sha:
        raise RuntimeError("Binary hash drifted during calibration")

    # Amendment v2.1 per-benchmark diagnostics
    rng = np.random.default_rng(20261209)
    bench_diag = {}
    for bname, _ in benchmarks:
        b_mat = np.array(trial_base_series[bname], dtype=float)  # (trials, runs)
        c_mat = np.array(trial_cand_series[bname], dtype=float)
        b_flat = b_mat.ravel()
        c_flat = c_mat.ravel()

        # Within-trial lag-1 autocorr pooled across trials
        lag1_b_vals = [safe_pearson(row[:-1], row[1:]) for row in b_mat]
        lag1_c_vals = [safe_pearson(row[:-1], row[1:]) for row in c_mat]
        lag1_b_clean = [x for x in lag1_b_vals if x is not None]
        lag1_c_clean = [x for x in lag1_c_vals if x is not None]
        lag1_b = float(np.mean(lag1_b_clean)) if lag1_b_clean else None
        lag1_c = float(np.mean(lag1_c_clean)) if lag1_c_clean else None
        r_pair = safe_pearson(b_flat, c_flat)

        # Hodges-Lehmann paired shift: median(cand - base) in us
        hl_shift_us = float(np.median(c_flat - b_flat))

        # Observed pooled trimmed delta %
        obs_tm_b = trimmed_mean(b_flat.tolist(), args.trim)
        obs_tm_c = trimmed_mean(c_flat.tolist(), args.trim)
        obs_delta_pct = ((obs_tm_b / obs_tm_c) - 1.0) * 100.0 if obs_tm_c > 0 else 0.0

        # 2,000-resample Trial-Block Paired Bootstrap 95% CI on runtime_delta_pct
        n_t = b_mat.shape[0]
        boot_block_deltas = []
        for _ in range(2000):
            idx = rng.integers(0, n_t, size=n_t)
            sb = b_mat[idx].ravel().tolist()
            sc = c_mat[idx].ravel().tolist()
            tb = trimmed_mean(sb, args.trim)
            tc = trimmed_mean(sc, args.trim)
            boot_block_deltas.append(((tb / tc) - 1.0) * 100.0)

        # 2,000-resample Paired-Observation Bootstrap 95% CI
        n_obs = len(b_flat)
        boot_pair_deltas = []
        for _ in range(2000):
            idx = rng.integers(0, n_obs, size=n_obs)
            sb = b_flat[idx].tolist()
            sc = c_flat[idx].tolist()
            tb = trimmed_mean(sb, args.trim)
            tc = trimmed_mean(sc, args.trim)
            boot_pair_deltas.append(((tb / tc) - 1.0) * 100.0)

        # Relative SD & approximate MDE (two-sample normal power formula at 80% power, alpha=0.05)
        pooled_mean = float(np.mean(np.concatenate([b_flat, c_flat])))
        diff_std = float(np.std(c_flat - b_flat, ddof=1)) if len(b_flat) > 1 else 0.0
        rel_pair_sd_pct = (diff_std / pooled_mean * 100.0) if pooled_mean > 0 else 0.0
        mde_pct = {
            str(n_s): round(2.8016 * rel_pair_sd_pct / math.sqrt(n_s), 2)
            for n_s in (10, 25, 50)
        }

        bench_diag[bname] = {
            "pooled_base_trimmed_us": round(obs_tm_b, 3),
            "pooled_cand_trimmed_us": round(obs_tm_c, 3),
            "pooled_delta_pct": round(obs_delta_pct, 4),
            "false_hard_regressions": false_by_bench[bname],
            "false_rate_wilson_95": [round(x, 4) for x in wilson_ci(false_by_bench[bname], args.trials)],
            "lag1_autocorr_base_mean": round(lag1_b, 4) if lag1_b is not None else None,
            "lag1_autocorr_cand_mean": round(lag1_c, 4) if lag1_c is not None else None,
            "within_pair_corr_r": round(r_pair, 4) if r_pair is not None else None,
            "hodges_lehmann_paired_shift_us": round(hl_shift_us, 3),
            "trial_block_bootstrap_95_ci_pct": [
                round(float(np.percentile(boot_block_deltas, 2.5)), 3),
                round(float(np.percentile(boot_block_deltas, 97.5)), 3),
            ],
            "paired_obs_bootstrap_95_ci_pct": [
                round(float(np.percentile(boot_pair_deltas, 2.5)), 3),
                round(float(np.percentile(boot_pair_deltas, 97.5)), 3),
            ],
            "mde_80pct_power_pct_by_runs": mde_pct,
        }

    p_le_05 = sum(1 for p in all_pvals if p <= 0.05)
    p_le_10 = sum(1 for p in all_pvals if p <= 0.10)

    summary_out = {
        "protocol_id": "ZKAEDI-AION-CAL-V2+V2.1",
        "runner_class": args.runner_class,
        "finished_utc": datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z"),
        "post_run_binary_sha256_match": (post_base_sha == base_sha and post_cand_sha == cand_sha),
        "n_trials": args.trials,
        "runs_per_variant": args.runs,
        "total_benchmark_evaluations": total_evals,
        "false_hard_regression_triggers": false_hard_regs,
        "false_hard_regression_rate": round(false_hard_regs / total_evals, 4) if total_evals else None,
        "false_hard_regression_wilson_95": [round(x, 4) for x in wilson_ci(false_hard_regs, total_evals)],
        "false_watchdog_fail_trials": false_wd_fails,
        "false_watchdog_fail_rate": round(false_wd_fails / args.trials, 4) if args.trials else None,
        "false_watchdog_fail_wilson_95": [round(x, 4) for x in wilson_ci(false_wd_fails, args.trials)],
        "discrete_null_pvalue_calibration": {
            "total_tests": len(all_pvals),
            "all_equal_tied_count": tied_count,
            "p_le_0_05_count": p_le_05,
            "p_le_0_05_rate": round(p_le_05 / len(all_pvals), 4) if all_pvals else None,
            "p_le_0_10_count": p_le_10,
            "p_le_0_10_rate": round(p_le_10 / len(all_pvals), 4) if all_pvals else None,
        },
        "per_benchmark_diagnostics": bench_diag,
        "trials": trial_records,
    }
    (out_root / "calibration_summary.json").write_text(json.dumps(summary_out, indent=2), encoding="utf-8")
    print("CALIBRATION_COMPLETE:", json.dumps({
        "runner_class": args.runner_class,
        "false_regs": f"{false_hard_regs}/{total_evals}",
        "false_wd_fails": f"{false_wd_fails}/{args.trials}",
        "p_le_05": f"{p_le_05}/{len(all_pvals)}",
    }))


if __name__ == "__main__":
    main()
