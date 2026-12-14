#!/usr/bin/env python3
"""
ZKAEDI KATHOLIKOTES (G19 & G20) — Native Linux ext4 vs drvfs Parallel-Build Profiler.

Fixes AT-01 (`proposed_3x_target_s = baseline_median / 3.0`) and AT-06 (Student's t
95% confidence intervals for small sample sizes, CPU user/sys + I/O wait proxy).
Benchmarks single-invocation `make zcc` vs object-based `make zcc-parallel` (-j1..32)
on BOTH Windows 9P drvfs (`/mnt/d/...`) and native Linux ext4 (`/tmp/...`).
Zero `assert` statements (`python3 -O -B` safe).
"""
from __future__ import annotations

import datetime
import hashlib
import json
import math
import os
import re
import shutil
import statistics
import subprocess
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
EV_DIR = REPO_ROOT / "evidence" / "katholikotes_omega"

# Exact two-sided Student's t critical values for 95% confidence (alpha=0.05)
T_CRIT_95 = {
    1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571,
    6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228,
}


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def run_timed(cmd: list[str], cwd: Path) -> dict:
    t0 = time.monotonic()
    r = subprocess.run(
        ["/usr/bin/time", "-v"] + cmd,
        cwd=str(cwd), capture_output=True, text=True, timeout=240,
    )
    wall = round(time.monotonic() - t0, 3)
    err = r.stderr or ""
    def grab_float(pat: str):
        m = re.search(pat, err)
        return float(m.group(1)) if m else None
    def grab_int(pat: str):
        m = re.search(pat, err)
        return int(m.group(1)) if m else None
    usr = grab_float(r"User time \(seconds\):\s*([0-9.]+)")
    sys_t = grab_float(r"System time \(seconds\):\s*([0-9.]+)")
    rss = grab_int(r"Maximum resident set size \(kbytes\):\s*(\d+)")
    cpu = grab_int(r"Percent of CPU this job got:\s*(\d+)%")
    return {
        "rc": r.returncode,
        "wall_s": wall,
        "user_s": usr,
        "sys_s": sys_t,
        "cpu_pct": cpu,
        "peak_rss_kb": rss,
    }


def summarize_t(samples: list[dict], baseline_med: float | None = None) -> dict:
    walls = sorted(s["wall_s"] for s in samples)
    n = len(walls)
    med = round(statistics.median(walls), 3)
    mean = statistics.mean(walls)
    sd = statistics.stdev(walls) if n > 1 else 0.0
    df = max(1, n - 1)
    t_crit = T_CRIT_95.get(df, 1.96)
    ci95 = round(t_crit * sd / math.sqrt(n), 3) if n > 1 else 0.0
    p95_idx = min(n - 1, max(0, math.ceil(0.95 * n) - 1))
    usr_vals = [s["user_s"] for s in samples if s["user_s"] is not None]
    sys_vals = [s["sys_s"] for s in samples if s["sys_s"] is not None]
    cpu_vals = [s["cpu_pct"] for s in samples if s["cpu_pct"] is not None]
    rss_vals = [s["peak_rss_kb"] for s in samples if s["peak_rss_kb"] is not None]
    out = {
        "n": n,
        "df": df,
        "t_crit_95": t_crit,
        "walls_s": [s["wall_s"] for s in samples],
        "median_s": med,
        "mean_s": round(mean, 3),
        "stdev_s": round(sd, 3),
        "student_t_ci95_half_width_s": ci95,
        "p95_s": walls[p95_idx],
        "min_s": walls[0],
        "max_s": walls[-1],
        "user_s_mean": round(statistics.mean(usr_vals), 3) if usr_vals else None,
        "sys_s_mean": round(statistics.mean(sys_vals), 3) if sys_vals else None,
        "cpu_pct_mean": round(statistics.mean(cpu_vals), 1) if cpu_vals else None,
        "peak_rss_kb_max": max(rss_vals) if rss_vals else None,
        "rc_all_zero": all(s["rc"] == 0 for s in samples),
    }
    if baseline_med:
        out["speedup_vs_baseline"] = round(baseline_med / med, 3)
    return out


def profile_filesystem(label: str, work_dir: Path) -> dict:
    print(f"=== [G20] Profiling {label} at {work_dir} ===", flush=True)
    # 1. Baseline single-invocation `make clean && make zcc` (N=3)
    base_samples = []
    base_sha = None
    for i in range(3):
        subprocess.run(["make", "clean"], cwd=work_dir, check=True, capture_output=True)
        res = run_timed(["make", "-j1", "zcc"], work_dir)
        h = sha256(work_dir / "zcc")
        if base_sha is None:
            base_sha = h
        res["sha256"] = h
        base_samples.append(res)
        print(f"  [{label}] base {i+1}/3 wall={res['wall_s']}s sys={res['sys_s']}s cpu={res['cpu_pct']}%", flush=True)
    base_sum = summarize_t(base_samples)
    base_med = base_sum["median_s"]
    target_3x = round(base_med / 3.0, 3)

    # 2. Parallel object-based -j1..32
    par = {}
    par_shas = set()
    for j, n_runs in [(1, 3), (2, 5), (4, 5), (8, 5), (16, 5), (32, 5)]:
        samples = []
        for i in range(n_runs):
            subprocess.run(["make", "clean"], cwd=work_dir, check=True, capture_output=True)
            res = run_timed(["make", f"-j{j}", "zcc-parallel"], work_dir)
            h = sha256(work_dir / "zcc-parallel")
            par_shas.add(h)
            res["sha256"] = h
            samples.append(res)
        st = summarize_t(samples, baseline_med=base_med)
        st["byte_identical_to_baseline"] = all(s["sha256"] == base_sha for s in samples)
        par[f"j{j}"] = st
        print(f"  [{label}] -j{j} med={st['median_s']}s (±{st['student_t_ci95_half_width_s']}s) speedup={st['speedup_vs_baseline']}x cpu={st['cpu_pct_mean']}% sys={st['sys_s_mean']}s", flush=True)

    # Incremental single-file rebuild
    subprocess.run(["make", "-j16", "zcc", "zcc-parallel"], cwd=work_dir, check=True, capture_output=True)
    orig_st = (work_dir / "src/codegen.c").stat()
    subprocess.run(["touch", str(work_dir / "src/codegen.c")], check=True)
    inc_par = run_timed(["make", "-j16", "zcc-parallel"], work_dir)
    subprocess.run(["touch", str(work_dir / "src/codegen.c")], check=True)
    inc_mono = run_timed(["make", "-j16", "zcc"], work_dir)
    os.utime(work_dir / "src/codegen.c", (orig_st.st_atime, orig_st.st_mtime))
    subprocess.run(["make", "-j16", "zcc", "zcc-parallel"], cwd=work_dir, check=True, capture_output=True)

    best_j, best_v = min(par.items(), key=lambda kv: kv[1]["median_s"])
    return {
        "filesystem_label": label,
        "path": str(work_dir),
        "baseline_single_invocation": {**base_sum, "sha256": base_sha},
        "correct_3x_target_s": target_3x,
        "parallel_object_builds": par,
        "best_configuration": {
            "jobs": best_j,
            "median_s": best_v["median_s"],
            "speedup_vs_baseline": best_v["speedup_vs_baseline"],
            "time_reduction_pct": round((1.0 - best_v["median_s"] / base_med) * 100.0, 2),
            "meets_3x_target": best_v["speedup_vs_baseline"] >= 3.0,
        },
        "incremental_codegen_c": {
            "parallel_s": inc_par["wall_s"],
            "monolithic_s": inc_mono["wall_s"],
            "speedup": round(inc_mono["wall_s"] / max(inc_par["wall_s"], 0.001), 3),
        },
        "all_parallel_byte_identical_to_baseline": (len(par_shas) == 1 and next(iter(par_shas)) == base_sha),
    }


def main() -> int:
    EV_DIR.mkdir(parents=True, exist_ok=True)
    drvfs_res = profile_filesystem("wsl2_9p_drvfs", REPO_ROOT)

    ext4_dir = Path("/tmp/zcc_g20_ext4")
    if ext4_dir.exists():
        shutil.rmtree(ext4_dir, ignore_errors=True)
    ext4_dir.mkdir(parents=True)
    try:
        ar = subprocess.run(["git", "-C", str(REPO_ROOT), "archive", "--format=tar", "HEAD"], capture_output=True, check=True)
        subprocess.run(["tar", "-xf", "-", "-C", str(ext4_dir)], input=ar.stdout, check=True, capture_output=True)
        ext4_res = profile_filesystem("native_linux_ext4", ext4_dir)
    finally:
        shutil.rmtree(ext4_dir, ignore_errors=True)

    cross_fs_bin_match = (
        drvfs_res["baseline_single_invocation"]["sha256"]
        == ext4_res["baseline_single_invocation"]["sha256"]
    )
    rep = {
        "schema": "zkaedi.katholikotes.parallel_build_stats.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "host_cpu_count": os.cpu_count(),
        "methodology": "Student's t 95% confidence intervals (t_crit for df=n-1) with /usr/bin/time -v user/sys CPU and peak RSS telemetry",
        "drvfs": drvfs_res,
        "native_ext4": ext4_res,
        "cross_filesystem_binary_identical": cross_fs_bin_match,
        "drvfs_vs_ext4_best_speed_ratio": round(drvfs_res["best_configuration"]["median_s"] / max(ext4_res["best_configuration"]["median_s"], 0.001), 3),
        "verdict": "PASS" if (drvfs_res["all_parallel_byte_identical_to_baseline"] and ext4_res["all_parallel_byte_identical_to_baseline"] and cross_fs_bin_match) else "FAIL",
    }
    (EV_DIR / "PARALLEL_BUILD_STATISTICAL_REPORT.json").write_text(json.dumps(rep, indent=2) + "\n", encoding="utf-8")
    print(f"G19_G20_VERDICT={rep['verdict']} ext4_best={ext4_res['best_configuration']['median_s']}s ({ext4_res['best_configuration']['speedup_vs_baseline']}x) drvfs_best={drvfs_res['best_configuration']['median_s']}s ({drvfs_res['best_configuration']['speedup_vs_baseline']}x)", flush=True)
    return 0 if rep["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
