#!/usr/bin/env python3
"""
SYNERGEIA S01/S02 Verification Integrity Gate & Negative Controls:
1. Replay REPLAY_DIFF_22153.c via check_defined_behavior_i04 -> SANITIZER_CONFIRMED_UB with explicit diagnostic.
2. Verify nonzero exit without UB returns NONZERO_PROGRAM_EXIT (not UB).
3. Prove Clang disagreement (GCC=123, ZCC=123, Clang=456) fails closed as ORACLE_DISAGREEMENT via worker_run_batch/run_stage.
4. Smoke-verify all 8 structurally distinct I17 holdout families against GCC -O2, Clang -O2, ZCC -O2, and Python oracle.
Zero assert statements (-O -B safe).
"""
import datetime
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path("/mnt/d/zcc-synergeia-wt")
sys.path.insert(0, str(ROOT / "tools"))
import orthotes_engine as oe
import orthotes_diff_campaign as odc


def test_clang_disagreement_negative_control():
    orig_compile = odc.compile_and_run_subset
    orig_build = odc.build_batch_items
    try:
        def fake_build(start_idx, count, batch_seed):
            return [(start_idx + i, f"/* fn {i} */", i, i + 1) for i in range(count)]

        def fake_compile(zcc_bin, zcc_flags, items, td, tag, check_clang=False, env_extra=None, ubsan=False):
            # Only item 7 triggers GCC=123, ZCC=123, Clang=456
            has_7 = any(fi == 7 for fi, _, _, _ in items)
            if has_7:
                return "123", "123", "int main(void){return 0;}\n", ("456" if check_clang else None)
            return "999", "999", "int main(void){return 0;}\n", ("999" if check_clang else None)

        odc.build_batch_items = fake_build
        odc.compile_and_run_subset = fake_compile
        zcc_bin = str(ROOT / "zcc")
        zcc_sha = odc.sha256_file(zcc_bin)
        res = odc.run_stage(
            "S01_SYNTHETIC_CLANG_DISAGREE", 500, 500, 1, zcc_bin, zcc_sha, ["-O2"],
            seed=12345, clang_spot_batches=1, env_extra=None, ubsan_sample_batches=0,
        )
        return res
    finally:
        odc.compile_and_run_subset = orig_compile
        odc.build_batch_items = orig_build


def main():
    ev_dir = ROOT / "evidence" / "synergeia_omega"
    ev_dir.mkdir(parents=True, exist_ok=True)

    # 1. Replay original_diff_22153.c
    replay_p = ev_dir / "REPLAY_DIFF_22153.c"
    replay_ub = oe.check_defined_behavior_i04(str(replay_p))
    if replay_ub["classification"] != "SANITIZER_CONFIRMED_UB" or not replay_ub.get("diagnostic"):
        raise RuntimeError(f"Expected SANITIZER_CONFIRMED_UB on REPLAY_DIFF_22153.c, got {replay_ub}")

    # 2. Nonzero exit control (must NOT be classified as UB)
    with tempfile.TemporaryDirectory(prefix="syn_nz_") as td:
        nz_p = os.path.join(td, "nz.c")
        open(nz_p, "w").write("int main(void) { return 1; }\n")
        nz_ub = oe.check_defined_behavior_i04(nz_p)
        if nz_ub["classification"] != "NONZERO_PROGRAM_EXIT":
            raise RuntimeError(f"Expected NONZERO_PROGRAM_EXIT, got {nz_ub}")

    # 3. Synthetic Clang disagreement negative control (must return verdict == FAIL with ORACLE_DISAGREEMENT)
    clang_nc = test_clang_disagreement_negative_control()
    if clang_nc["verdict"] != "FAIL" or clang_nc["oracle_disagreements"] < 1:
        raise RuntimeError(f"Clang disagreement negative control FAILED to catch discrepancy: {clang_nc}")

    # 4. All 8 holdout generator families batch smoke test vs GCC, Clang, ZCC, Python oracle
    zcc_bin = str(ROOT / "zcc")
    zcc_sha = odc.sha256_file(zcc_bin)
    passed, py_chk, py_mis, odis, fam_cnts, err = odc._run_holdout_batch((0, 500, zcc_bin, zcc_sha))
    if passed != 500 or py_chk != 500 or py_mis != 0 or odis != 0 or err is not None:
        raise RuntimeError(f"8-family holdout smoke failed: passed={passed} py={py_chk} mis={py_mis} odis={odis} err={err}")

    doc = {
        "gate": "S01_S02",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "zcc_sha256": zcc_sha,
        "replay_diff_22153": {
            "classification": replay_ub["classification"],
            "diagnostic": replay_ub.get("diagnostic", ""),
            "pass": True,
        },
        "nonzero_exit_control": {
            "classification": nz_ub["classification"],
            "pass": True,
        },
        "clang_disagreement_negative_control": {
            "gcc_out": "123",
            "zcc_out": "123",
            "clang_out": "456",
            "verdict_returned": clang_nc["verdict"],
            "oracle_disagreements": clang_nc["oracle_disagreements"],
            "caught": True,
        },
        "holdout_8_families_smoke": {
            "passed": passed,
            "python_checked": py_chk,
            "python_mismatches": py_mis,
            "oracle_disagreements": odis,
            "family_counts": fam_cnts,
            "pass": True,
        },
        "verdict": "PASS",
    }
    out_p = ev_dir / "S01_S02_VERIFICATION_INTEGRITY.json"
    out_p.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print("S01/S02 VERIFICATION_INTEGRITY=PASS ->", out_p, flush=True)


if __name__ == "__main__":
    main()
