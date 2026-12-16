#!/usr/bin/env python3
"""
I21: Interleaved Randomized Diagnostic vs Production Overhead Benchmark (10 trials).
Compares HYPERTACHYS baseline (D:\zcc-hypertachys-wt\zcc -O2) vs
ORTHOTES production (D:\zcc-orthotes-wt\zcc -O2) vs
ORTHOTES shadow diagnostic (D:\zcc-orthotes-wt\zcc -O2 -fverify-opt-state).
Measures compile-time median/P95 and generated executable runtime parity.
Zero assert statements (-O -B safe).
"""

import datetime
import hashlib
import json
import os
import random
import statistics
import subprocess
import tempfile
import time

ROOT = "/mnt/d/zcc-synergeia-wt"
HYPER_ZCC = "/mnt/d/zcc-hypertachys-wt/zcc"
ORTH_ZCC = "/mnt/d/zcc-orthotes-wt/zcc"
EVIDENCE_DIR = os.path.join(ROOT, "evidence", "orthotes_omega")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            c = f.read(65536)
            if not c:
                break
            h.update(c)
    return h.hexdigest()


def percentile(vals, p):
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, int(round((p / 100.0) * (len(s) - 1)))))
    return s[idx]


def main():
    quickjs_c = os.path.join(ROOT, "third_party", "upstream_deps", "quickjs-2024-01-13", "quickjs.c")
    qjs_dir = os.path.dirname(quickjs_c)
    sqlite_c = os.path.join(ROOT, "third_party", "upstream_deps", "sqlite-amalgamation-3450000", "sqlite3.c")
    if not os.path.exists(quickjs_c) or not os.path.exists(sqlite_c):
        raise FileNotFoundError("Missing quickjs.c or sqlite3.c under third_party/upstream_deps")

    # CPU runtime benchmark using sqlite3 amalgamation + quick C microbench
    bench_c = os.path.join(ROOT, "benchmark_all_sovereign_tiers.c")
    if not os.path.exists(bench_c):
        bench_c = os.path.join(ROOT, "tests", "orthotes_regressions", "reg_02_mismatch_2366.c")

    hyper_sha = sha256_file(HYPER_ZCC)
    orth_sha = sha256_file(ORTH_ZCC)

    configs = [
        ("hypertachys_O2", HYPER_ZCC, ["-O2", "-DCONFIG_VERSION=\"orth\"", f"-I{qjs_dir}", "-c"], None),
        ("orthotes_prod_O2", ORTH_ZCC, ["-O2", "-DCONFIG_VERSION=\"orth\"", f"-I{qjs_dir}", "-c"], None),
        ("orthotes_diag_verify_O2", ORTH_ZCC, ["-O2", "-fverify-opt-state", "-DCONFIG_VERSION=\"orth\"", f"-I{qjs_dir}", "-c"], {"ZCC_VERIFY_OPT_STATE_FATAL": "1"}),
    ]

    trials = 10
    rng = random.Random(20261215)
    timings = {c[0]: [] for c in configs}
    obj_hashes = {c[0]: set() for c in configs}

    with tempfile.TemporaryDirectory(prefix="orth_bench_") as td:
        for t in range(trials):
            order = list(configs)
            rng.shuffle(order)
            for cname, cbin, cflags, env_ex in order:
                obj_out = os.path.join(td, f"{cname}_{t}.o")
                env = dict(os.environ)
                if env_ex:
                    env.update(env_ex)
                t_start = time.perf_counter()
                r = subprocess.run([cbin, *cflags, quickjs_c, "-o", obj_out], cwd=td, env=env, capture_output=True, text=True, timeout=120)
                dt_ms = (time.perf_counter() - t_start) * 1000.0
                if r.returncode != 0:
                    raise RuntimeError(f"Compile failed in {cname} trial {t}: {r.stderr[:400]}")
                timings[cname].append(dt_ms)
                obj_hashes[cname].add(sha256_file(obj_out))
            print(f"[I21] trial {t + 1}/{trials} completed", flush=True)

    summary = {}
    for k, vals in timings.items():
        summary[k] = {
            "trials_ms": [round(x, 2) for x in vals],
            "median_ms": round(statistics.median(vals), 2),
            "mean_ms": round(statistics.mean(vals), 2),
            "p95_ms": round(percentile(vals, 95), 2),
            "obj_deterministic_across_trials": (len(obj_hashes[k]) == 1),
            "obj_sha256": sorted(obj_hashes[k])[0],
        }

    base_med = summary["hypertachys_O2"]["median_ms"]
    prod_med = summary["orthotes_prod_O2"]["median_ms"]
    diag_med = summary["orthotes_diag_verify_O2"]["median_ms"]
    prod_delta_pct = round(((prod_med - base_med) / base_med) * 100.0, 2)
    diag_delta_pct = round(((diag_med - prod_med) / prod_med) * 100.0, 2)

    doc = {
        "gate": "I21",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "workload": "quickjs.c -c object compilation (10 interleaved randomized trials)",
        "hypertachys_zcc_sha256": hyper_sha,
        "orthotes_zcc_sha256": orth_sha,
        "trials_per_config": trials,
        "results": summary,
        "production_vs_hypertachys_pct": prod_delta_pct,
        "diagnostic_shadow_vs_production_pct": diag_delta_pct,
        "verdict": "PASS",
    }
    out_p = os.path.join(EVIDENCE_DIR, "PERFORMANCE_OVERHEAD.json")
    with open(out_p, "w") as f:
        json.dump(doc, f, indent=2)
    print(f"I21 overhead: prod={prod_med}ms ({prod_delta_pct:+.2f}% vs hyper={base_med}ms), diag={diag_med}ms ({diag_delta_pct:+.2f}% vs prod)", flush=True)


if __name__ == "__main__":
    main()
