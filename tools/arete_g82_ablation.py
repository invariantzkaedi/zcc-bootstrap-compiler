#!/usr/bin/env python3
"""
G82: ZKAEDI ARETE OMEGA — Orthogonal Pass-Disable Ablation Suite.
Measures -O2 vs -O0 vs each -fno-<pass> flag across the 6 CPU benchmarks.
Zero assert statements; stdlib-only; safe under python3 -O -B.
"""
from __future__ import annotations

import argparse
import datetime
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from beltistos_benchmark_suite import BENCHMARKS, BENCH_DIR, elf_text_size, time_exec

PASS_CONFIGS = [
    ("O2_full", ["-O2"]),
    ("O0", ["-O0"]),
    ("no_inline", ["-O2", "-fno-inline"]),
    ("no_sccp", ["-O2", "-fno-sccp"]),
    ("no_dce", ["-O2", "-fno-dce"]),
    ("no_cse", ["-O2", "-fno-cse"]),
    ("no_licm", ["-O2", "-fno-licm"]),
    ("no_peephole", ["-O2", "-fno-peephole"]),
    ("no_loadstore", ["-O2", "-fno-loadstore"]),
    ("no_cfg", ["-O2", "-fno-cfg"]),
    ("no_regalloc", ["-O2", "-fno-regalloc"]),
]


def main() -> int:
    parser = argparse.ArgumentParser(description="ARETE G82 Orthogonal Pass Ablation")
    parser.add_argument(
        "--out",
        default=str(ROOT / "evidence" / "arete_omega" / "G82_PASS_ABLATION.json"),
        help="Output JSON receipt path",
    )
    parser.add_argument("--trials", type=int, default=5)
    args = parser.parse_args()

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    zcc_bin = ROOT / "zcc"
    if not zcc_bin.is_file():
        raise RuntimeError(f"Missing compiler binary: {zcc_bin}")

    head_sha = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
        timeout=15,
    ).stdout.strip()

    with tempfile.TemporaryDirectory(prefix="arete_g82_") as td:
        tdir = Path(td)
        oracles: dict[str, str] = {}
        print("[G82] Generating GCC -O2 oracle outputs...", flush=True)
        for name, fname in BENCHMARKS:
            src = BENCH_DIR / fname
            exe = tdir / f"{name}_gcc_oracle"
            subprocess.run(
                ["gcc", "-O2", str(src), "-lm", "-o", str(exe)],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                check=True,
                timeout=60,
            )
            r = subprocess.run([str(exe)], capture_output=True, text=True, check=True, timeout=60)
            oracles[name] = r.stdout.strip()

        results: dict[str, dict] = {}
        parity_failures = []
        for idx, (cfg_name, flags) in enumerate(PASS_CONFIGS, 1):
            print(f"[G82] [{idx}/{len(PASS_CONFIGS)}] Running config {cfg_name} ({' '.join(flags)})...", flush=True)
            per_bench = {}
            total_text = 0
            total_med_ms = 0.0
            for name, fname in BENCHMARKS:
                src = BENCH_DIR / fname
                exe = tdir / f"{name}_{cfg_name}"
                subprocess.run(
                    [str(zcc_bin), *flags, str(src), "-lm", "-o", str(exe)],
                    cwd=str(ROOT),
                    capture_output=True,
                    text=True,
                    check=True,
                    timeout=60,
                )
                text_sz = elf_text_size(exe)
                stdout_val, timing = time_exec([str(exe)], trials=args.trials, exact_stdout=True)
                matched = stdout_val == oracles[name]
                if not matched:
                    parity_failures.append({"config": cfg_name, "benchmark": name, "expected": oracles[name], "got": stdout_val})
                total_text += text_sz
                total_med_ms += timing["median_ms"]
                per_bench[name] = {
                    "text_bytes": text_sz,
                    "stdout_matches_oracle": matched,
                    **timing,
                }
            results[cfg_name] = {
                "flags": flags,
                "benchmarks": per_bench,
                "aggregate_text_bytes": total_text,
                "aggregate_median_ms": round(total_med_ms, 3),
            }

    if parity_failures:
        raise RuntimeError(f"G82 oracle parity failed: {parity_failures}")

    base = results["O2_full"]
    base_text = base["aggregate_text_bytes"]
    base_ms = base["aggregate_median_ms"]
    deltas = {}
    for cfg_name, flags in PASS_CONFIGS:
        if cfg_name == "O2_full":
            continue
        cur = results[cfg_name]
        dt_ms = round(cur["aggregate_median_ms"] - base_ms, 3)
        dt_bytes = cur["aggregate_text_bytes"] - base_text
        deltas[cfg_name] = {
            "flags": flags,
            "text_delta_bytes": dt_bytes,
            "runtime_delta_ms": dt_ms,
            "runtime_delta_pct": round((dt_ms / base_ms) * 100.0, 3) if base_ms > 0 else 0.0,
            "per_bench_text_delta": {
                b: cur["benchmarks"][b]["text_bytes"] - base["benchmarks"][b]["text_bytes"]
                for b, _ in BENCHMARKS
            },
            "per_bench_runtime_delta_ms": {
                b: round(cur["benchmarks"][b]["median_ms"] - base["benchmarks"][b]["median_ms"], 3)
                for b, _ in BENCHMARKS
            },
        }

    report = {
        "gate": "G82",
        "mission": "ZKAEDI ARETE OMEGA",
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "commit": head_sha,
        "trials": args.trials,
        "configs_tested": len(PASS_CONFIGS),
        "parity_failures": parity_failures,
        "results": results,
        "ablation_deltas_vs_O2_full": deltas,
        "verdict": "PASS" if not parity_failures else "FAIL",
    }
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"verdict": report["verdict"], "O2_full_ms": base_ms, "O2_full_text": base_text, "out": str(out_path)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
