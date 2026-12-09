#!/usr/bin/env python3
"""tests/test_harmonia_reconcile.py — Gates G25 (HARMONIA II) & G26 (AUTARKIA).

Causally reconciles all three historical assembly SHA-256 namespaces (257bb54d, d94fc848,
72a64a6e) and two ELF binary namespaces (c2e974d1, 3e463e4c) on immutable Option A
Commit N (bbf3e015f4bb421a37148ab3055a690dbdc57693), and proves offline closure inside
detached worktrees. Zero ast.Assert statements (-O -B safe).
"""
import argparse
import datetime
import difflib
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
IMMUTABLE_OPT_A_OID = "bbf3e015f4bb421a37148ab3055a690dbdc57693"

EXP_DIRTY_ZCC_C = "9736fa80eccda7d49cf19c0e50b897ff232770c00117f75134f3f3621173ee47"
EXP_DIRTY_S = "257bb54da38538b62497c841b5147b8048a9d17b231fa42b2303b0d8e6b96a15"
EXP_CLEAN_ZCC_C = "43375788a3f6fd353b8b30e99e13293e3eb02e426bc80307280db25093363313"
EXP_LANE_A_S = "d94fc848e22250f3f399dea5c9b141bc5bea19b6dd350e45a9e2726e82f983a3"
EXP_LANE_A_ELF = "c2e974d1467d0f163c54162fe889d9d295e136636327f010834c6036aa93e9c5"
EXP_LANE_B_S = "72a64a6eea451941b077ab4ec90210d838104812539db9e0916f208633a0715a"
EXP_LANE_B_MD5 = "e5827dcf0612e23cdc783d77adb83337"
EXP_LANE_B_ELF = "3e463e4c120533522733ca266cdc115c5ab7c6fc1de3f28811aee292fa0fa6fe"


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def md5_file(p: Path) -> str:
    return hashlib.md5(p.read_bytes()).hexdigest()


def check_option_a_control(lane_b_s_sha: str, lane_b_elf_sha: str) -> tuple[bool, dict]:
    ok = (lane_b_s_sha == EXP_LANE_B_S and lane_b_elf_sha == EXP_LANE_B_ELF)
    return ok, {
        "reason_code": "PASS" if ok else "OPT_A_CONTROL_DRIFT_REJECT",
        "expected_s_sha256": EXP_LANE_B_S,
        "observed_s_sha256": lane_b_s_sha,
        "expected_elf_sha256": EXP_LANE_B_ELF,
        "observed_elf_sha256": lane_b_elf_sha,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Gate G25 HARMONIA II & G26 AUTARKIA")
    ap.add_argument("--rev", default=IMMUTABLE_OPT_A_OID, help="Immutable Option A revision")
    ap.add_argument("--nc", type=int, default=0, help="16 = NC16 Option A drift detection (exits 1 when rejected)")
    args = ap.parse_args()

    if args.nc == 16:
        ok, info = check_option_a_control(EXP_LANE_A_S, EXP_LANE_A_ELF)
        rejected = (not ok) and info["reason_code"] == "OPT_A_CONTROL_DRIFT_REJECT"
        print(json.dumps({
            "control": "NC16_OPT_A_CONTROL_DRIFT_REJECT",
            "rejected": rejected,
            "reason_code": info["reason_code"],
            "detail": info,
        }, indent=2))
        return 1 if rejected else 0

    wt = Path("/tmp/zcc_g25_harmonia")
    tv_tmp = Path("/tmp/zcc_g25_tv.json")
    if wt.exists():
        subprocess.run(["git", "worktree", "remove", "--force", str(wt)], cwd=str(REPO_ROOT), capture_output=True)

    try:
        r_wt = subprocess.run(["git", "worktree", "add", "--detach", str(wt), args.rev], cwd=str(REPO_ROOT), capture_output=True, text=True)
        if r_wt.returncode != 0:
            raise RuntimeError(f"worktree add failed: {r_wt.stderr}")

        r_zcc = subprocess.run(["make", "-j4", "zcc"], cwd=str(wt), capture_output=True, text=True)
        if r_zcc.returncode != 0:
            raise RuntimeError(f"make zcc failed: {r_zcc.stderr}")

        clean_zcc_c_sha = sha256_file(wt / "zcc.c")
        ws_zcc_c_sha = sha256_file(REPO_ROOT / "zcc.c") if (REPO_ROOT / "zcc.c").exists() else ""

        # Lane A: Relative invocation (`./zcc zcc.c`), inherited env, no ZCC_DEBUG_PREFIX_MAP
        lane_a_s = wt / "lane_a.s"
        lane_a_bin = wt / "lane_a.bin"
        subprocess.run(["./zcc", "zcc.c", "-S", "-o", str(lane_a_s)], cwd=str(wt), check=True, capture_output=True)
        subprocess.run(["./zcc", "zcc.c", "-o", str(lane_a_bin)], cwd=str(wt), check=True, capture_output=True)
        subprocess.run(["strip", "--strip-all", str(lane_a_bin)], cwd=str(wt), check=True)
        lane_a_s_sha = sha256_file(lane_a_s)
        lane_a_bin_sha = sha256_file(lane_a_bin)

        # Lane B: Canonical gate.sh CLEAN_ENV + ZCC_DEBUG_PREFIX_MAP + absolute worktree/zcc.c
        clean_env = {
            "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
            "LC_ALL": "C",
            "LANG": "C",
            "TZ": "UTC",
            "ZCC_DEBUG_PREFIX_MAP": f"{wt}=.",
        }
        lane_b_s = wt / "lane_b.s"
        lane_b_bin = wt / "zcc2"
        subprocess.run([str(wt / "zcc"), str(wt / "zcc.c"), "-S", "-o", str(lane_b_s)], cwd=str(wt), env=clean_env, check=True, capture_output=True)
        subprocess.run([str(wt / "zcc"), str(wt / "zcc.c"), "-o", str(lane_b_bin)], cwd=str(wt), env=clean_env, check=True, capture_output=True)
        subprocess.run(["strip", "--strip-all", str(lane_b_bin)], cwd=str(wt), env=clean_env, check=True)
        lane_b_s_sha = sha256_file(lane_b_s)
        lane_b_s_md5 = md5_file(lane_b_s)
        lane_b_bin_sha = sha256_file(lane_b_bin)

        # Compute exact unified diff between Lane A .s and Lane B .s
        lines_a = lane_a_s.read_text(encoding="utf-8", errors="replace").splitlines()
        lines_b = lane_b_s.read_text(encoding="utf-8", errors="replace").splitlines()
        udiff = list(difflib.unified_diff(lines_a, lines_b, fromfile="lane_a_relative.s", tofile="lane_b_canonical.s", n=1))

        # Copy Commit O tools/dynamis_tv.py + predecessor bundle into disposable worktree ONLY to test G25/G26 cleanly
        shutil.copy2(REPO_ROOT / "tools" / "dynamis_tv.py", wt / "tools" / "dynamis_tv.py")
        shutil.copy2(REPO_ROOT / "tests" / "test_git_digest_reconciliation.py", wt / "tests" / "test_git_digest_reconciliation.py")
        shutil.copytree(REPO_ROOT / "deliverables" / "predecessor_bundle_v1", wt / "deliverables" / "predecessor_bundle_v1", dirs_exist_ok=True)
        if (wt / "experiments").exists():
            pass  # Commit N worktree has no untracked experiments/ files; verify offline bundle succeeds regardless

        r_tv = subprocess.run(
            [sys.executable, "-O", "-B", "tools/dynamis_tv.py", "--bootstrap-verify", "--canonical-env", "--receipt-out", str(tv_tmp)],
            cwd=str(wt), capture_output=True, text=True,
        )
        if r_tv.returncode != 0:
            raise RuntimeError(f"Canonical bootstrap TV failed:\n{r_tv.stdout}\n{r_tv.stderr}")
        tv_data = json.loads(tv_tmp.read_text(encoding="utf-8"))

        r_g15 = subprocess.run(
            [sys.executable, "-O", "-B", "tests/test_git_digest_reconciliation.py"],
            cwd=str(wt), capture_output=True, text=True,
        )
        if r_g15.returncode != 0:
            raise RuntimeError(f"Offline G15 bundle failed:\n{r_g15.stdout}\n{r_g15.stderr}")
        g15_out = json.loads(r_g15.stdout)

        r_ssa = subprocess.run(
            [sys.executable, "-O", "-B", "tests/test_dynamis_ssa.py"],
            cwd=str(wt), capture_output=True, text=True,
        )
        if r_ssa.returncode != 0:
            raise RuntimeError(f"Offline test_dynamis_ssa failed:\n{r_ssa.stdout}\n{r_ssa.stderr}")
        ssa_out = json.loads(r_ssa.stdout)

    finally:
        if wt.exists():
            subprocess.run(["git", "worktree", "remove", "--force", str(wt)], cwd=str(REPO_ROOT), capture_output=True)
        if tv_tmp.exists():
            tv_tmp.unlink()

    ctrl_ok, ctrl_info = check_option_a_control(lane_b_s_sha, lane_b_bin_sha)
    canonical_tv_matches_lane_b = (
        tv_data.get("stage2_traced_s_sha256") == lane_b_s_sha
        and tv_data.get("stage2_replay", {}).get("replayed_post_sha256") == lane_b_s_sha
    )
    lane_a_matches_historical = (lane_a_s_sha == EXP_LANE_A_S and lane_a_bin_sha == EXP_LANE_A_ELF)
    lane_b_matches_historical = (lane_b_s_sha == EXP_LANE_B_S and lane_b_s_md5 == EXP_LANE_B_MD5 and lane_b_bin_sha == EXP_LANE_B_ELF)
    g25_pass = (
        clean_zcc_c_sha == EXP_CLEAN_ZCC_C
        and lane_a_matches_historical
        and lane_b_matches_historical
        and canonical_tv_matches_lane_b
        and ctrl_ok
        and len(udiff) > 0
    )
    g26_pass = (
        g15_out.get("verdict") == "PASS"
        and ssa_out.get("verdict") == "PASS"
        and tv_data.get("verdict") == "PASS"
    )

    ledger = {
        "gate": "G25_HARMONIA_II",
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "immutable_option_a_oid": args.rev,
        "zcc_c_sha256_comparison": {
            "clean_worktree_zcc_c": clean_zcc_c_sha,
            "main_dirty_workspace_zcc_c": ws_zcc_c_sha,
            "historical_g18_receipt_zcc_c": EXP_DIRTY_ZCC_C,
            "causal_factor_0": "Pre-existing uncommitted part2.c changes in main workspace altered zcc.c (9736fa80 vs clean 43375788), explaining 257bb54d.",
        },
        "lanes": {
            "lane_0_dirty_workspace_g18": {
                "source": "APODIXIS_G18_BOOTSTRAP_TV_RECEIPT.json",
                "zcc_c_sha256": EXP_DIRTY_ZCC_C,
                "asm_s_sha256": EXP_DIRTY_S,
            },
            "lane_a_clean_relative_no_prefixmap": {
                "cmd": "./zcc zcc.c -S",
                "zcc_c_sha256": clean_zcc_c_sha,
                "asm_s_sha256": lane_a_s_sha,
                "elf_bin_sha256": lane_a_bin_sha,
                "matches_historical_g21_ddc_d94fc848_c2e974d1": lane_a_matches_historical,
            },
            "lane_b_clean_canonical_gate_contract": {
                "cmd": "env -i CLEAN_ENV ZCC_DEBUG_PREFIX_MAP=${WT}=. ${WT}/zcc ${WT}/zcc.c -S",
                "zcc_c_sha256": clean_zcc_c_sha,
                "asm_s_sha256": lane_b_s_sha,
                "asm_s_md5": lane_b_s_md5,
                "elf_bin_sha256": lane_b_bin_sha,
                "matches_historical_baseline_72a64a6e_3e463e4c": lane_b_matches_historical,
            },
            "canonical_dynamis_tv_replay": {
                "stage2_traced_s_sha256": tv_data.get("stage2_traced_s_sha256"),
                "stage2_replayed_post_sha256": tv_data.get("stage2_replay", {}).get("replayed_post_sha256"),
                "applied_rewrites": tv_data.get("stage2_replay", {}).get("applied_rewrites"),
                "validated_rewrites": tv_data.get("stage2_replay", {}).get("validated_rewrites"),
                "exact_match_with_lane_b_72a64a6e": canonical_tv_matches_lane_b,
            },
        },
        "lane_a_vs_lane_b_unified_diff_lines": udiff[:40],
        "option_a_control": ctrl_info,
        "verdict": "PASS" if g25_pass else "FAIL",
    }
    Path(REPO_ROOT / "ANAMPHISBETETOS_G25_HARMONIA_LEDGER.json").write_text(json.dumps(ledger, indent=2) + "\n", encoding="utf-8")

    autarkia = {
        "gate": "G26_AUTARKIA",
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "predecessor_bundle_manifest_sha256": g15_out.get("bundle_manifest_sha256"),
        "offline_g15_reconciliation": g15_out,
        "offline_dynamis_ssa": ssa_out,
        "offline_canonical_boot_tv": {
            "verdict": tv_data.get("verdict"),
            "stage2_traced_s_sha256": tv_data.get("stage2_traced_s_sha256"),
            "applied_rewrites": tv_data.get("stage2_replay", {}).get("applied_rewrites"),
            "validated_rewrites": tv_data.get("stage2_replay", {}).get("validated_rewrites"),
        },
        "verdict": "PASS" if g26_pass else "FAIL",
    }
    Path(REPO_ROOT / "ANAMPHISBETETOS_G26_AUTARKIA_RECEIPT.json").write_text(json.dumps(autarkia, indent=2) + "\n", encoding="utf-8")

    print(json.dumps({
        "G25_HARMONIA_II": ledger["verdict"],
        "G26_AUTARKIA": autarkia["verdict"],
        "lane_a_s_sha256": lane_a_s_sha,
        "lane_b_s_sha256": lane_b_s_sha,
        "canonical_tv_post_sha256": tv_data.get("stage2_replay", {}).get("replayed_post_sha256"),
        "lane_a_vs_b_diff_lines": len(udiff),
        "udiff_preview": udiff[:10],
    }, indent=2))
    return 0 if (g25_pass and g26_pass) else 1


if __name__ == "__main__":
    raise SystemExit(main())
