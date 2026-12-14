#!/usr/bin/env python3
"""
ZKAEDI G12 — Object-Based Parallel Compilation Championship Benchmark.

Compares single-invocation `make zcc` vs object-based `.o/.d` `make zcc-parallel`
across -j1..-j32, incremental 1-file & header rebuilds, interrupted build recovery,
concurrent worktrees, CPU utilization, peak RSS, and byte-identical determinism.
Zero `assert` statements (`python3 -O -B` safe).
"""
from __future__ import annotations

import datetime
import hashlib
import json
import math
import os
import re
import resource
import shutil
import signal
import statistics
import subprocess
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
EV_DIR = REPO_ROOT / "evidence" / "akribeia_akatamachetos"


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def run_timed(cmd: list[str], cwd: Path) -> dict:
    """Execute cmd via `/usr/bin/time -v` to measure wall clock, CPU%, and peak RSS."""
    t0 = time.monotonic()
    r = subprocess.run(
        ["/usr/bin/time", "-v"] + cmd,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=240,
    )
    wall = round(time.monotonic() - t0, 3)
    stderr = r.stderr or ""
    rss = None
    cpu_pct = None
    m_rss = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", stderr)
    if m_rss:
        rss = int(m_rss.group(1))
    m_cpu = re.search(r"Percent of CPU this job got:\s*(\d+)%", stderr)
    if m_cpu:
        cpu_pct = int(m_cpu.group(1))
    return {"rc": r.returncode, "wall_s": wall, "peak_rss_kb": rss, "cpu_pct": cpu_pct}


def summarize(samples: list[dict], baseline_median: float | None = None) -> dict:
    walls = sorted(s["wall_s"] for s in samples)
    n = len(walls)
    med = round(statistics.median(walls), 3)
    mean = statistics.mean(walls)
    sd = statistics.stdev(walls) if n > 1 else 0.0
    ci95 = round(1.96 * sd / math.sqrt(n), 3) if n > 1 else 0.0
    p95_idx = min(n - 1, max(0, math.ceil(0.95 * n) - 1))
    rss_vals = [s["peak_rss_kb"] for s in samples if s["peak_rss_kb"] is not None]
    cpu_vals = [s["cpu_pct"] for s in samples if s["cpu_pct"] is not None]
    out = {
        "n": n,
        "rc_all_zero": all(s["rc"] == 0 for s in samples),
        "walls_s": [s["wall_s"] for s in samples],
        "median_s": med,
        "mean_s": round(mean, 3),
        "ci95_half_width_s": ci95,
        "p95_s": walls[p95_idx],
        "min_s": walls[0],
        "max_s": walls[-1],
        "peak_rss_kb_max": max(rss_vals) if rss_vals else None,
        "cpu_pct_mean": round(statistics.mean(cpu_vals), 1) if cpu_vals else None,
    }
    if baseline_median:
        out["speedup_vs_baseline"] = round(baseline_median / med, 3)
    return out


def main() -> int:
    EV_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Baseline single-invocation `make clean && make zcc` (N=3)
    print("=== [G12 1/5] Single-invocation baseline (`make zcc`, N=3) ===", flush=True)
    base_samples = []
    base_sha = None
    for i in range(3):
        subprocess.run(["make", "clean"], cwd=REPO_ROOT, check=True, capture_output=True)
        res = run_timed(["make", "-j1", "zcc"], REPO_ROOT)
        if res["rc"] != 0:
            raise RuntimeError(f"Baseline make zcc failed: {res}")
        h = sha256(REPO_ROOT / "zcc")
        if base_sha is None:
            base_sha = h
        res["sha256"] = h
        base_samples.append(res)
        print(f"  baseline run {i+1}/3: wall={res['wall_s']}s cpu={res['cpu_pct']}% rss={res['peak_rss_kb']}KB", flush=True)
    base_summary = summarize(base_samples)
    baseline_med = base_summary["median_s"]

    # 2. Object-based `make -j{1,2,4,8,16,32} zcc-parallel`
    print("=== [G12 2/5] Parallel object-based `make zcc-parallel` (-j1..32) ===", flush=True)
    jobs_cfg = [(1, 3), (2, 5), (4, 5), (8, 5), (16, 5), (32, 5)]
    par_results = {}
    par_shas = set()
    for j, n_runs in jobs_cfg:
        samples = []
        for i in range(n_runs):
            subprocess.run(["make", "clean"], cwd=REPO_ROOT, check=True, capture_output=True)
            res = run_timed(["make", f"-j{j}", "zcc-parallel"], REPO_ROOT)
            if res["rc"] != 0:
                raise RuntimeError(f"zcc-parallel -j{j} failed: {res}")
            h = sha256(REPO_ROOT / "zcc-parallel")
            par_shas.add(h)
            res["sha256"] = h
            samples.append(res)
            print(f"  -j{j} run {i+1}/{n_runs}: wall={res['wall_s']}s cpu={res['cpu_pct']}% rss={res['peak_rss_kb']}KB", flush=True)
        st = summarize(samples, baseline_median=baseline_med)
        st["byte_identical_to_baseline_zcc"] = all(s["sha256"] == base_sha for s in samples)
        par_results[f"j{j}"] = st

    # 3. Warm / incremental 1-file & header rebuild comparison (make zcc vs make zcc-parallel)
    print("=== [G12 3/5] Warm & incremental rebuild benchmarks ===", flush=True)
    # Build both fresh once
    subprocess.run(["make", "-j16", "zcc", "zcc-parallel"], cwd=REPO_ROOT, check=True, capture_output=True)
    warm_noop = run_timed(["make", "-j16", "zcc-parallel"], REPO_ROOT)

    # Incremental single C file modification (`src/codegen.c`)
    orig_cg = (REPO_ROOT / "src" / "codegen.c").stat()
    subprocess.run(["touch", str(REPO_ROOT / "src" / "codegen.c")], check=True)
    inc_codegen_par = run_timed(["make", "-j16", "zcc-parallel"], REPO_ROOT)
    h_inc_cg = sha256(REPO_ROOT / "zcc-parallel")
    subprocess.run(["touch", str(REPO_ROOT / "src" / "codegen.c")], check=True)
    inc_codegen_mono = run_timed(["make", "-j16", "zcc"], REPO_ROOT)
    os.utime(REPO_ROOT / "src" / "codegen.c", (orig_cg.st_atime, orig_cg.st_mtime))
    subprocess.run(["make", "-j16", "zcc", "zcc-parallel"], cwd=REPO_ROOT, check=True, capture_output=True)

    # Incremental header dependency rebuild (`ir.h`)
    orig_irh = (REPO_ROOT / "ir.h").stat()
    subprocess.run(["touch", str(REPO_ROOT / "ir.h")], check=True)
    inc_hdr_par = run_timed(["make", "-j16", "zcc-parallel"], REPO_ROOT)
    h_inc_hdr = sha256(REPO_ROOT / "zcc-parallel")
    os.utime(REPO_ROOT / "ir.h", (orig_irh.st_atime, orig_irh.st_mtime))
    subprocess.run(["make", "-j16", "zcc", "zcc-parallel"], cwd=REPO_ROOT, check=True, capture_output=True)

    # 4. Interrupted build recovery
    print("=== [G12 4/5] Interrupted build recovery & concurrent worktrees ===", flush=True)
    subprocess.run(["make", "clean"], cwd=REPO_ROOT, check=True, capture_output=True)
    proc = subprocess.Popen(["make", "-j8", "zcc-parallel"], cwd=REPO_ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    time.sleep(2.5)
    proc.send_signal(signal.SIGINT)
    proc.wait(timeout=15)
    recov = run_timed(["make", "-j8", "zcc-parallel"], REPO_ROOT)
    h_recov = sha256(REPO_ROOT / "zcc-parallel")

    # Concurrent independent worktrees exported from HEAD
    wt1 = Path("/tmp/zcc_g12_wt1")
    wt2 = Path("/tmp/zcc_g12_wt2")
    for wd in (wt1, wt2):
        if wd.exists():
            shutil.rmtree(wd, ignore_errors=True)
        wd.mkdir(parents=True)
        ar = subprocess.run(["git", "-C", str(REPO_ROOT), "archive", "--format=tar", "HEAD"], capture_output=True, check=True)
        subprocess.run(["tar", "-xf", "-", "-C", str(wd)], input=ar.stdout, check=True, capture_output=True)
        shutil.copy2(REPO_ROOT / "mk" / "core.mk", wd / "mk" / "core.mk")
    try:
        p1 = subprocess.Popen(["make", "-j8", "zcc-parallel"], cwd=wt1, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        p2 = subprocess.Popen(["make", "-j8", "zcc-parallel"], cwd=wt2, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        p1.communicate(timeout=180)
        p2.communicate(timeout=180)
        h_w1 = sha256(wt1 / "zcc-parallel") if (wt1 / "zcc-parallel").is_file() else None
        h_w2 = sha256(wt2 / "zcc-parallel") if (wt2 / "zcc-parallel").is_file() else None
        wt_ok = (p1.returncode == 0 and p2.returncode == 0 and h_w1 == base_sha and h_w2 == base_sha)
    finally:
        shutil.rmtree(wt1, ignore_errors=True)
        shutil.rmtree(wt2, ignore_errors=True)

    # Final rebuild of all standard binaries cleanly
    subprocess.run(["make", "-j16", "all", "STRICT_WARNINGS=1"], cwd=REPO_ROOT, check=True, capture_output=True)

    best_j = min(par_results.items(), key=lambda kv: kv[1]["median_s"])
    det_ok = (len(par_shas) == 1 and next(iter(par_shas)) == base_sha)
    inc_ok = (inc_codegen_par["rc"] == 0 and h_inc_cg == base_sha and inc_hdr_par["rc"] == 0 and h_inc_hdr == base_sha)
    recov_ok = (recov["rc"] == 0 and h_recov == base_sha)

    report = {
        "schema": "zkaedi.akribeia.parallel_build_benchmark.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "host_cpu_count": os.cpu_count(),
        "baseline_single_invocation": {**base_summary, "sha256": base_sha},
        "parallel_object_builds": par_results,
        "best_parallel_configuration": {
            "jobs": best_j[0],
            "median_s": best_j[1]["median_s"],
            "speedup_vs_baseline": best_j[1]["speedup_vs_baseline"],
            "time_reduction_pct": round((1.0 - best_j[1]["median_s"] / baseline_med) * 100.0, 2),
        },
        "warm_and_incremental": {
            "warm_noop": warm_noop,
            "incremental_codegen_c_parallel": {**inc_codegen_par, "sha256": h_inc_cg, "matches_clean": h_inc_cg == base_sha},
            "incremental_codegen_c_monolithic": inc_codegen_mono,
            "incremental_codegen_speedup": round(inc_codegen_mono["wall_s"] / max(inc_codegen_par["wall_s"], 0.001), 2),
            "incremental_header_ir_h_parallel": {**inc_hdr_par, "sha256": h_inc_hdr, "matches_clean": h_inc_hdr == base_sha},
        },
        "interrupted_build_recovery": {**recov, "sha256": h_recov, "matches_clean": recov_ok},
        "concurrent_worktrees": {"rc1": p1.returncode, "rc2": p2.returncode, "sha1": h_w1, "sha2": h_w2, "identical_to_baseline": wt_ok},
        "binary_equivalence_with_single_invocation": det_ok,
        "target_comparison": {
            "proposed_3x_target_s": 5.393,
            "baseline_median_s": baseline_med,
            "achieved_best_median_s": best_j[1]["median_s"],
            "meets_proposed_3x_target": best_j[1]["speedup_vs_baseline"] >= 3.0,
        },
        "verdict": "PASS" if (det_ok and inc_ok and recov_ok and wt_ok) else "FAIL",
    }
    out_p = EV_DIR / "PARALLEL_BUILD_BENCHMARK_REPORT.json"
    out_p.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(
        f"G12_VERDICT={report['verdict']} base_med={baseline_med}s "
        f"best={best_j[0]}:{best_j[1]['median_s']}s ({best_j[1]['speedup_vs_baseline']}x) "
        f"inc_par={inc_codegen_par['wall_s']}s vs mono={inc_codegen_mono['wall_s']}s "
        f"identical={det_ok}",
        flush=True,
    )
    return 0 if report["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
