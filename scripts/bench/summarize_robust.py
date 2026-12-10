#!/usr/bin/env python3
import argparse
import csv
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from scipy.stats import mannwhitneyu

REQUIRED_COLUMNS = ("benchmark", "variant", "compile_us", "run_us")


def load_suite_inventory(suite_path: str) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    p = Path(suite_path)
    if not p.exists() or not p.is_file():
        return [], [f"suite inventory file not found: '{suite_path}'"]
    seen: set[str] = set()
    stems: list[str] = []
    for line_no, raw in enumerate(p.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        stem = Path(line).stem
        if not stem:
            errors.append(f"suite '{suite_path}' line {line_no}: empty benchmark identity")
            continue
        if stem in seen:
            errors.append(f"suite '{suite_path}' line {line_no}: duplicate benchmark identity '{stem}'")
            continue
        seen.add(stem)
        stems.append(stem)
    if not stems and not errors:
        errors.append(f"suite inventory file '{suite_path}' contains zero benchmarks")
    return stems, errors


def trimmed_mean(xs, trim):
    xs = sorted(xs)
    n = len(xs)
    k = int(n * trim)
    core = xs[k : n - k] if n - 2 * k > 0 else xs
    return sum(core) / len(core) if core else 0.0


def geomean(xs):
    xs = [x for x in xs if x > 0]
    if not xs:
        return 0.0
    return math.exp(sum(math.log(x) for x in xs) / len(xs))


def _parse_positive_finite(raw_val, col_name, row_num, bench_label, errors):
    s = (raw_val or "").strip()
    if s == "":
        return None
    try:
        val = float(s)
    except ValueError:
        errors.append(f"row {row_num} ({bench_label}): non-numeric {col_name}={raw_val!r}")
        return None
    if not math.isfinite(val) or val <= 0.0:
        errors.append(f"row {row_num} ({bench_label}): non-positive or non-finite {col_name}={raw_val!r}")
        return None
    return val


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples", required=True)
    ap.add_argument("--trim", type=float, default=0.10)
    ap.add_argument("--min-samples", type=int, default=2)
    ap.add_argument("--suite", default=None)
    ap.add_argument("--expected-runs", type=int, default=None)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    validation_errors = []

    if not math.isfinite(args.trim) or args.trim < 0.0 or args.trim >= 0.5:
        validation_errors.append(f"invalid --trim={args.trim!r}; must be finite in [0.0, 0.5)")
    if args.min_samples < 1:
        validation_errors.append(f"invalid --min-samples={args.min_samples!r}; must be >= 1")
    if args.expected_runs is not None and args.expected_runs < args.min_samples:
        validation_errors.append(
            f"invalid --expected-runs={args.expected_runs!r}; must be >= --min-samples ({args.min_samples})"
        )

    expected_benchmarks = None
    if args.suite is not None:
        expected_benchmarks, suite_errs = load_suite_inventory(args.suite)
        validation_errors.extend(suite_errs)

    comp = defaultdict(lambda: defaultdict(list))
    run = defaultdict(lambda: defaultdict(list))
    seen_benchmarks = set()

    try:
        with open(args.samples, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            fieldnames = list(reader.fieldnames or [])
            missing_cols = [c for c in REQUIRED_COLUMNS if c not in fieldnames]
            if not fieldnames or missing_cols:
                validation_errors.append(f"CSV missing required columns {missing_cols}; found {fieldnames}")
            else:
                for row_num, r in enumerate(reader, start=2):
                    if None in r or any(k is None for k in r):
                        validation_errors.append(f"row {row_num}: malformed CSV column count")
                        continue
                    b = (r.get("benchmark") or "").strip()
                    v = (r.get("variant") or "").strip()
                    if not b:
                        validation_errors.append(f"row {row_num}: empty benchmark name")
                        continue
                    seen_benchmarks.add(b)
                    if v not in ("base", "cand"):
                        validation_errors.append(f"row {row_num} ({b}): invalid variant={v!r}; expected 'base' or 'cand'")
                        continue
                    c_val = _parse_positive_finite(r.get("compile_us"), "compile_us", row_num, b, validation_errors)
                    if c_val is not None:
                        comp[b][v].append(c_val)
                    r_val = _parse_positive_finite(r.get("run_us"), "run_us", row_num, b, validation_errors)
                    if r_val is not None:
                        run[b][v].append(r_val)
    except OSError as e:
        validation_errors.append(f"failed to read samples CSV '{args.samples}': {e}")

    details = []
    comp_factors = []
    speedups = []
    regressed = 0

    for b in sorted(seen_benchmarks):
        rb = run[b].get("base", [])
        rc = run[b].get("cand", [])
        if "base" not in run[b] or "cand" not in run[b]:
            validation_errors.append(
                f"benchmark '{b}': incomplete observations (base_samples={len(rb)}, cand_samples={len(rc)})"
            )
            continue
        if len(rb) < args.min_samples or len(rc) < args.min_samples:
            validation_errors.append(
                f"benchmark '{b}': insufficient runtime samples (base={len(rb)}, cand={len(rc)}, min={args.min_samples})"
            )
            continue
        if args.expected_runs is not None and (len(rb) != args.expected_runs or len(rc) != args.expected_runs):
            validation_errors.append(
                f"benchmark '{b}': observation count mismatch (base={len(rb)}, cand={len(rc)}, expected={args.expected_runs})"
            )
            continue

        cb = comp[b].get("base", [])
        cc = comp[b].get("cand", [])

        rb_tm = trimmed_mean(rb, args.trim)
        rc_tm = trimmed_mean(rc, args.trim)
        cb_tm = trimmed_mean(cb, args.trim) if cb else 0.0
        cc_tm = trimmed_mean(cc, args.trim) if cc else 0.0

        if not (math.isfinite(rb_tm) and rb_tm > 0.0 and math.isfinite(rc_tm) and rc_tm > 0.0):
            validation_errors.append(
                f"benchmark '{b}': invalid trimmed runtime mean (base={rb_tm!r}, cand={rc_tm!r})"
            )
            continue

        speed = rb_tm / rc_tm
        speed_pct = (speed - 1.0) * 100.0
        comp_over = ((cc_tm - cb_tm) / cb_tm * 100.0) if cb_tm > 0 else 0.0

        if not (math.isfinite(speed) and speed > 0.0 and math.isfinite(speed_pct) and math.isfinite(comp_over)):
            validation_errors.append(f"benchmark '{b}': non-finite computed metric")
            continue

        if len(set(rb) | set(rc)) == 1:
            p = 1.0
            p_status = "all_equal_tied"
        else:
            p = float(mannwhitneyu(rb, rc, alternative="two-sided").pvalue)
            if not math.isfinite(p) or p < 0.0 or p > 1.0:
                validation_errors.append(
                    f"benchmark '{b}': non-finite or out-of-range mannwhitneyu p-value ({p!r})"
                )
                p = None
                p_status = "non_finite"
            else:
                p_status = "ok"

        if speed_pct < 0:
            regressed += 1

        speedups.append(speed)
        comp_factors.append(1.0 + comp_over / 100.0)

        details.append({
            "benchmark": b,
            "compile_base_trimmed_us": cb_tm,
            "compile_cand_trimmed_us": cc_tm,
            "compile_overhead_pct": comp_over,
            "runtime_base_trimmed_us": rb_tm,
            "runtime_cand_trimmed_us": rc_tm,
            "runtime_speedup_x": speed,
            "runtime_delta_pct": speed_pct,
            "runtime_pvalue_mannwhitney": p,
            "runtime_pvalue_status": p_status,
            "runtime_samples_base": len(rb),
            "runtime_samples_cand": len(rc),
        })

    if len(details) == 0:
        validation_errors.append("zero valid benchmarks evaluated")

    if expected_benchmarks is not None:
        evaluated_set = {d["benchmark"] for d in details}
        expected_set = set(expected_benchmarks)
        missing_benches = sorted(expected_set - evaluated_set)
        extra_benches = sorted(evaluated_set - expected_set)
        if missing_benches:
            validation_errors.append(f"missing expected suite benchmarks: {missing_benches}")
        if extra_benches:
            validation_errors.append(f"unexpected benchmarks outside suite inventory: {extra_benches}")

    comp_gm_over = (geomean(comp_factors) - 1.0) * 100.0 if comp_factors else 0.0
    run_gm_speed = geomean(speedups) if speedups else 1.0
    run_gm_delta = (run_gm_speed - 1.0) * 100.0 if speedups else 0.0

    for name, val in (
        ("compile_geomean_overhead_pct", comp_gm_over),
        ("runtime_geomean_delta_pct", run_gm_delta),
        ("runtime_geomean_speedup_x", run_gm_speed),
    ):
        if not math.isfinite(val):
            validation_errors.append(f"non-finite aggregate {name}={val!r}")

    evidence_valid = len(validation_errors) == 0

    summary = {
        "evidence_valid": evidence_valid,
        "validation_errors": validation_errors,
        "min_samples_per_variant": args.min_samples,
        "expected_runs_per_variant": args.expected_runs,
        "expected_benchmarks": expected_benchmarks,
        "bench_count": len(details),
        "compile_geomean_overhead_pct": comp_gm_over,
        "runtime_geomean_delta_pct": run_gm_delta,
        "runtime_geomean_speedup_x": run_gm_speed,
        "regressed_benchmark_count": regressed,
        "details": details,
    }

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, allow_nan=False)

    if not evidence_valid:
        for err in validation_errors:
            print(f"Summarize FAIL [EVIDENCE_INVALID]: {err}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
