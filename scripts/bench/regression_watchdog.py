#!/usr/bin/env python3
import argparse
import json
import math
import sys
from pathlib import Path


def _is_finite_number(val) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val)


def _is_int_ge(val, minimum: int) -> bool:
    return isinstance(val, int) and not isinstance(val, bool) and val >= minimum


def _reject_non_finite_json(constant: str):
    raise ValueError(f"Non-standard non-finite JSON constant rejected: {constant}")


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


def validate_summary_evidence(
    summary,
    min_samples: int,
    expected_benchmarks: list[str] | None = None,
    expected_runs: int | None = None,
) -> list[str]:
    errors = []
    if not isinstance(summary, dict):
        return ["summary JSON root must be an object"]

    if summary.get("evidence_valid") is False:
        upstream_errs = summary.get("validation_errors")
        if isinstance(upstream_errs, list) and upstream_errs:
            errors.extend(str(e) for e in upstream_errs)
        else:
            errors.append("summary flagged evidence_valid=false")

    if isinstance(summary.get("validation_errors"), list) and summary.get("evidence_valid") is not False:
        for e in summary["validation_errors"]:
            errors.append(str(e))

    details = summary.get("details")
    if not isinstance(details, list) or len(details) == 0:
        errors.append("zero benchmarks evaluated in summary (Rule ZCC-EF-0: vacuous pass prohibited)")
        return errors

    if "bench_count" in summary:
        bc = summary["bench_count"]
        if not _is_int_ge(bc, 1) or bc != len(details):
            errors.append(f"bench_count mismatch: bench_count={bc!r}, len(details)={len(details)}")

    summary_expected_runs = summary.get("expected_runs_per_variant")
    if expected_runs is not None and summary_expected_runs is not None and summary_expected_runs != expected_runs:
        errors.append(
            f"expected_runs_per_variant mismatch: summary={summary_expected_runs!r}, cli={expected_runs!r}"
        )
    effective_expected_runs = expected_runs if expected_runs is not None else summary_expected_runs
    if effective_expected_runs is not None and not _is_int_ge(effective_expected_runs, min_samples):
        errors.append(f"invalid expected_runs_per_variant={effective_expected_runs!r} (min={min_samples})")
        effective_expected_runs = None

    effective_expected_benches = expected_benchmarks
    if effective_expected_benches is None and summary.get("expected_benchmarks") is not None:
        raw_exp = summary.get("expected_benchmarks")
        if not isinstance(raw_exp, list) or not raw_exp or not all(isinstance(x, str) and x.strip() for x in raw_exp):
            errors.append(f"malformed expected_benchmarks in summary: {raw_exp!r}")
        elif len(set(raw_exp)) != len(raw_exp):
            errors.append(f"duplicate entries in summary expected_benchmarks: {raw_exp!r}")
        else:
            effective_expected_benches = raw_exp
    elif expected_benchmarks is not None and summary.get("expected_benchmarks") is not None:
        raw_exp = summary.get("expected_benchmarks")
        if not isinstance(raw_exp, list) or set(raw_exp) != set(expected_benchmarks) or len(raw_exp) != len(expected_benchmarks):
            errors.append(f"summary expected_benchmarks={raw_exp!r} does not match CLI suite={expected_benchmarks!r}")

    seen_names: set[str] = set()
    for idx, d in enumerate(details):
        if not isinstance(d, dict):
            errors.append(f"details[{idx}]: entry must be an object")
            continue
        b = d.get("benchmark")
        if not isinstance(b, str) or not b.strip():
            errors.append(f"details[{idx}]: missing benchmark name")
            b = f"index_{idx}"
        else:
            if b in seen_names:
                errors.append(f"duplicate benchmark identity in details: '{b}'")
            seen_names.add(b)

        base_us = d.get("runtime_base_trimmed_us")
        cand_us = d.get("runtime_cand_trimmed_us")
        speed_x = d.get("runtime_speedup_x")
        delta_pct = d.get("runtime_delta_pct")
        pval = d.get("runtime_pvalue_mannwhitney")
        pstatus = d.get("runtime_pvalue_status")
        n_base = d.get("runtime_samples_base")
        n_cand = d.get("runtime_samples_cand")

        if not _is_finite_number(base_us) or base_us <= 0.0:
            errors.append(f"{b}: invalid runtime_base_trimmed_us={base_us!r} (must be finite > 0)")
        if not _is_finite_number(cand_us) or cand_us <= 0.0:
            errors.append(f"{b}: invalid runtime_cand_trimmed_us={cand_us!r} (must be finite > 0)")
        if not _is_finite_number(speed_x) or speed_x <= 0.0:
            errors.append(f"{b}: invalid runtime_speedup_x={speed_x!r} (must be finite > 0)")
        if not _is_finite_number(delta_pct):
            errors.append(f"{b}: invalid runtime_delta_pct={delta_pct!r} (must be finite)")
        if pstatus == "non_finite":
            errors.append(f"{b}: non-finite Mann-Whitney U result (runtime_pvalue_status='non_finite')")
        if not _is_finite_number(pval) or pval < 0.0 or pval > 1.0:
            errors.append(f"{b}: invalid runtime_pvalue_mannwhitney={pval!r} (must be finite in [0, 1])")
        if not _is_int_ge(n_base, min_samples):
            errors.append(f"{b}: insufficient runtime_samples_base={n_base!r} (min={min_samples})")
        if not _is_int_ge(n_cand, min_samples):
            errors.append(f"{b}: insufficient runtime_samples_cand={n_cand!r} (min={min_samples})")
        if effective_expected_runs is not None:
            if n_base != effective_expected_runs or n_cand != effective_expected_runs:
                errors.append(
                    f"{b}: observation count mismatch (base={n_base!r}, cand={n_cand!r}, expected={effective_expected_runs})"
                )

        if (
            _is_finite_number(base_us) and base_us > 0.0
            and _is_finite_number(cand_us) and cand_us > 0.0
            and _is_finite_number(speed_x) and speed_x > 0.0
            and _is_finite_number(delta_pct)
        ):
            expected_speed = base_us / cand_us
            expected_delta = (expected_speed - 1.0) * 100.0
            if not math.isclose(speed_x, expected_speed, rel_tol=1e-6, abs_tol=1e-9):
                errors.append(f"{b}: runtime_speedup_x={speed_x!r} inconsistent with {base_us}/{cand_us}={expected_speed!r}")
            if not math.isclose(delta_pct, expected_delta, rel_tol=1e-5, abs_tol=1e-4):
                errors.append(f"{b}: runtime_delta_pct={delta_pct!r} inconsistent with expected {expected_delta!r}")

    if effective_expected_benches is not None:
        expected_set = set(effective_expected_benches)
        missing_benches = sorted(expected_set - seen_names)
        extra_benches = sorted(seen_names - expected_set)
        if missing_benches:
            errors.append(f"missing expected suite benchmarks: {missing_benches}")
        if extra_benches:
            errors.append(f"unexpected benchmarks outside suite inventory: {extra_benches}")

    return errors


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--summary", required=True)
    ap.add_argument("--max-hard-regressions", type=int, default=2)
    ap.add_argument("--hard-threshold-pct", type=float, default=-2.0)
    ap.add_argument("--min-samples", type=int, default=2)
    ap.add_argument("--suite", default=None)
    ap.add_argument("--expected-runs", type=int, default=None)
    args = ap.parse_args()

    if args.max_hard_regressions < 0:
        print(f"Watchdog FAIL [EVIDENCE_INVALID]: negative --max-hard-regressions={args.max_hard_regressions}", file=sys.stderr)
        sys.exit(1)
    if not math.isfinite(args.hard_threshold_pct):
        print(f"Watchdog FAIL [EVIDENCE_INVALID]: non-finite --hard-threshold-pct={args.hard_threshold_pct}", file=sys.stderr)
        sys.exit(1)
    if args.min_samples < 1:
        print(f"Watchdog FAIL [EVIDENCE_INVALID]: --min-samples must be >= 1", file=sys.stderr)
        sys.exit(1)
    if args.expected_runs is not None and args.expected_runs < args.min_samples:
        print(
            f"Watchdog FAIL [EVIDENCE_INVALID]: --expected-runs={args.expected_runs} < --min-samples={args.min_samples}",
            file=sys.stderr,
        )
        sys.exit(1)

    expected_benches = None
    if args.suite is not None:
        expected_benches, suite_errs = load_suite_inventory(args.suite)
        if suite_errs:
            for err in suite_errs:
                print(f"Watchdog FAIL [EVIDENCE_INVALID]: {err}", file=sys.stderr)
            sys.exit(1)

    try:
        with open(args.summary, encoding="utf-8") as f:
            raw_text = f.read()
        summary = json.loads(raw_text, parse_constant=_reject_non_finite_json)
    except (OSError, ValueError) as e:
        print(f"Watchdog FAIL [EVIDENCE_INVALID]: failed to parse summary '{args.summary}': {e}", file=sys.stderr)
        sys.exit(1)

    # Stage 1: Independent benchmark evidence validation (never bypassed by regression budget)
    evidence_errors = validate_summary_evidence(
        summary,
        min_samples=args.min_samples,
        expected_benchmarks=expected_benches,
        expected_runs=args.expected_runs,
    )
    if evidence_errors:
        for err in evidence_errors:
            print(f"Watchdog FAIL [EVIDENCE_INVALID]: {err}", file=sys.stderr)
        sys.exit(1)

    # Stage 2: Statistical regression-budget evaluation
    details = summary["details"]
    hard = [d for d in details if d["runtime_delta_pct"] < args.hard_threshold_pct]

    print(f"Benchmarks evaluated: {len(details)}")
    print(f"Hard regressions: {len(hard)}")
    for d in sorted(hard, key=lambda x: x["runtime_delta_pct"]):
        print(f"- {d['benchmark']}: {d['runtime_delta_pct']:.2f}% (p={d['runtime_pvalue_mannwhitney']:.4f})")

    if len(hard) > args.max_hard_regressions:
        print("Watchdog FAIL: too many hard regressions")
        sys.exit(1)
    print("Watchdog PASS")


if __name__ == "__main__":
    main()
