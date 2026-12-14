#!/usr/bin/env python3
"""G51: Pthread semantics + SQLite WAL concurrent endurance across 1, 2, 4, 8, 16 threads.
Zero assert statements; safe under python -O -B.
"""

import json
import statistics
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AMAL_DIR = ROOT / "third_party" / "upstream_deps" / "sqlite-amalgamation-3450000"
HARNESS_C = ROOT / "tests" / "regressions" / "test_g51_concurrency.c"
OUT_JSON = ROOT / "evidence" / "hegemonikon_omega" / "CONCURRENCY_ENDURANCE_REPORT.json"

THREAD_LEVELS = [1, 2, 4, 8, 16]
ITERS_PER_THREAD = 20
TRIALS = 3


def run_cmd(cmd, timeout=90):
    t0 = time.monotonic()
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return {
        "rc": p.returncode,
        "stdout": p.stdout,
        "stderr": p.stderr,
        "elapsed_s": round(time.monotonic() - t0, 4),
    }


def latency_stats_ms(samples_us):
    ms = sorted(u / 1000.0 for u in samples_us)
    if not ms:
        return {}
    p95_idx = min(len(ms) - 1, max(0, int(round(0.95 * (len(ms) - 1)))))
    return {
        "min_ms": round(ms[0], 3),
        "median_ms": round(statistics.median(ms), 3),
        "p95_ms": round(ms[p95_idx], 3),
        "max_ms": round(ms[-1], 3),
    }


def parse_concurrency_line(stdout_text):
    for line in stdout_text.splitlines():
        if line.startswith("CONCURRENCY|"):
            fields = {}
            for part in line.split("|")[1:]:
                if "=" in part:
                    k, v = part.split("=", 1)
                    fields[k] = v
            return fields
    return None


def main() -> int:
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    zcc_bin = ROOT / "zcc"
    sqlite3_c = AMAL_DIR / "sqlite3.c"
    inc_flag = f"-I{AMAL_DIR}"
    toolchains = ["zcc", "gcc", "clang"]

    builds = {}
    results = {}

    with tempfile.TemporaryDirectory(prefix="zcc_g51_conc_") as tmp_str:
        tmp = Path(tmp_str)
        for tc in toolchains:
            tdir = tmp / tc
            tdir.mkdir(parents=True, exist_ok=True)
            obj_sq = tdir / "sqlite3.o"
            obj_c = tdir / "conc.o"
            bin_c = tdir / f"test_g51_{tc}"
            if tc == "zcc":
                r1 = run_cmd([str(zcc_bin), "-DSQLITE_THREADSAFE=1", inc_flag, "-c", str(sqlite3_c), "-o", str(obj_sq)])
                r2 = run_cmd([str(zcc_bin), "-DSQLITE_THREADSAFE=1", inc_flag, "-c", str(HARNESS_C), "-o", str(obj_c)])
                r3 = run_cmd(["gcc", "-no-pie", str(obj_sq), str(obj_c), "-o", str(bin_c), "-lpthread", "-ldl", "-lm"])
            else:
                r1 = run_cmd([tc, "-O2", "-DSQLITE_THREADSAFE=1", inc_flag, "-c", str(sqlite3_c), "-o", str(obj_sq)])
                r2 = run_cmd([tc, "-O2", "-DSQLITE_THREADSAFE=1", inc_flag, "-c", str(HARNESS_C), "-o", str(obj_c)])
                r3 = run_cmd([tc, str(obj_sq), str(obj_c), "-o", str(bin_c), "-lpthread", "-ldl", "-lm"])
            builds[tc] = {
                "sqlite3_rc": r1["rc"],
                "harness_rc": r2["rc"],
                "link_rc": r3["rc"],
            }
            if any(x["rc"] != 0 for x in [r1, r2, r3]):
                raise RuntimeError(f"G51 build failed for {tc}: {r1}\n{r2}\n{r3}")

            results[tc] = {}
            for nth in THREAD_LEVELS:
                samples_us = []
                committed_vals = set()
                sum_vals = set()
                all_pass = True
                retries_total = 0
                for tr in range(TRIALS):
                    db_p = tdir / f"conc_{nth}_{tr}.db"
                    run = run_cmd([str(bin_c), str(db_p), str(nth), str(ITERS_PER_THREAD)], timeout=60)
                    parsed = parse_concurrency_line(run["stdout"])
                    if run["rc"] != 0 or not parsed or parsed.get("status") != "PASS":
                        all_pass = False
                        raise RuntimeError(f"G51 run failed ({tc} threads={nth} trial={tr}): rc={run['rc']} out={run['stdout']} err={run['stderr']}")
                    samples_us.append(int(parsed["elapsed_us"]))
                    committed_vals.add(int(parsed["committed"]))
                    sum_vals.add(int(parsed["sum"]))
                    retries_total += int(parsed["retries"])

                results[tc][str(nth)] = {
                    "trials": TRIALS,
                    "iters_per_thread": ITERS_PER_THREAD,
                    "expected_rows": nth * ITERS_PER_THREAD,
                    "committed_rows": list(committed_vals)[0],
                    "deterministic_sum": list(sum_vals)[0],
                    "busy_retries_total": retries_total,
                    "latency": latency_stats_ms(samples_us),
                    "pass": all_pass,
                }

    # Verify strict 3-way mathematical consensus per thread level
    consensus = {}
    for nth in THREAD_LEVELS:
        key = str(nth)
        rows_set = {results[tc][key]["committed_rows"] for tc in toolchains}
        sums_set = {results[tc][key]["deterministic_sum"] for tc in toolchains}
        pass_all = all(results[tc][key]["pass"] for tc in toolchains)
        ok = (len(rows_set) == 1 and len(sums_set) == 1 and pass_all)
        consensus[key] = {
            "committed_rows": list(rows_set)[0],
            "deterministic_sum": list(sums_set)[0],
            "three_way_consensus": ok,
        }
        if not ok:
            raise RuntimeError(f"3-way consensus mismatch at threads={nth}: {results}")

    report = {
        "gate": "G51",
        "title": "Extended Pthread Semantics & SQLite 3.45.0 WAL Concurrency Endurance",
        "thread_levels": THREAD_LEVELS,
        "iters_per_thread": ITERS_PER_THREAD,
        "trials_per_level": TRIALS,
        "builds": builds,
        "results": results,
        "consensus": consensus,
        "verdict": "PASS",
    }
    OUT_JSON.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"G51_VERDICT=PASS levels={THREAD_LEVELS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
