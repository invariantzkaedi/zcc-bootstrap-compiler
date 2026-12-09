#!/usr/bin/env python3
"""tests/test_digenesis_absoluta.py — Gates G27 (DIGENESIS ABSOLUTA) & G28 (APODESMEUSIS).

Three-lane compiler provenance & backend diversity qualification:
  Lane 1: Frozen Historical Option A Control (Commit N bbf3e015f under canonical build contract)
  Lane 2: Exact Delivery-Target Wheeler DDC (G27: GCC-15 vs Clang-21 Stage 1 -> identical Stage 2/3 ELF)
  Lane 3: Extended Backend Diversity (G28: GCC+GNU-BFD vs Clang+LLVM-LLD end-to-end Stage 1/2/3)

Zero ast.Assert statements (-O -B safe).
"""
import argparse
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
OPTION_A_OID = "bbf3e015f4bb421a37148ab3055a690dbdc57693"
OPT_A_EXP_S = "72a64a6eea451941b077ab4ec90210d838104812539db9e0916f208633a0715a"
OPT_A_EXP_MD5 = "e5827dcf0612e23cdc783d77adb83337"
OPT_A_EXP_ELF = "3e463e4c120533522733ca266cdc115c5ab7c6fc1de3f28811aee292fa0fa6fe"


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while True:
            b = f.read(65536)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def md5_file(p: Path) -> str:
    h = hashlib.md5()
    with p.open("rb") as f:
        while True:
            b = f.read(65536)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def first_line(cmd: list[str]) -> str:
    try:
        out = subprocess.check_output(cmd, text=True, stderr=subprocess.STDOUT)
        return out.splitlines()[0].strip() if out.splitlines() else ""
    except Exception as exc:
        return f"ERR:{exc}"


def collect_toolchain_inventory() -> dict:
    inv = {}
    bins = ["gcc", "clang", "as", "ld", "ld.lld", "strip"]
    for b in bins:
        p = shutil.which(b)
        if not p:
            inv[b] = {"path": None}
            continue
        rp = os.path.realpath(p)
        inv[b] = {
            "path": p,
            "realpath": rp,
            "sha256": sha256_file(Path(rp)),
            "version": first_line([p, "--version"]),
        }
    return inv


def collect_ldd(bin_path: Path) -> list[str]:
    out = subprocess.check_output(["ldd", str(bin_path)], text=True)
    return [ln.strip() for ln in out.splitlines() if ln.strip()]


def evaluate_lane_diversity(s1_a: str, s1_b: str) -> bool:
    return bool(s1_a) and bool(s1_b) and (s1_a != s1_b)


def build_canonical_lane(wt_dir: Path, rev: str, stage1_cc: str, host_cc_env: str = "", host_ld_env: str = "", stage_part4: Path | None = None, stage_part5: Path | None = None, audit_phase6: bool = True) -> dict:
    if wt_dir.exists():
        subprocess.run(["git", "worktree", "remove", "--force", str(wt_dir)], cwd=str(REPO_ROOT), capture_output=True)
    r_add = subprocess.run(["git", "worktree", "add", "--detach", str(wt_dir), rev], cwd=str(REPO_ROOT), capture_output=True, text=True)
    if r_add.returncode != 0:
        raise RuntimeError(f"git worktree add {wt_dir} failed: {r_add.stderr}")
    if stage_part4 is not None:
        shutil.copy2(stage_part4, wt_dir / "part4.c")
    if stage_part5 is not None:
        shutil.copy2(stage_part5, wt_dir / "part5.c")

    r_s1 = subprocess.run(["make", "-j4", f"CC={stage1_cc}", "zcc"], cwd=str(wt_dir), capture_output=True, text=True)
    if r_s1.returncode != 0:
        raise RuntimeError(f"Stage 1 make CC={stage1_cc} failed in {wt_dir}:\n{r_s1.stderr[-1000:]}")

    zcc1 = wt_dir / "zcc"
    zcc1_sha = sha256_file(zcc1)
    zcc_c_sha = sha256_file(wt_dir / "zcc.c")
    part4_sha = sha256_file(wt_dir / "part4.c")
    part5_sha = sha256_file(wt_dir / "part5.c")

    env = {
        "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
        "LC_ALL": "C",
        "LANG": "C",
        "TZ": "UTC",
        "ZCC_DEBUG_PREFIX_MAP": f"{wt_dir}=.",
    }
    if host_cc_env:
        env["ZCC_HOST_CC"] = host_cc_env
    if host_ld_env:
        env["ZCC_HOST_LINKER_FLAGS"] = host_ld_env
    if audit_phase6:
        env["ZCC_HOST_COMPILER_POLICY"] = "AUDIT"

    zcc_c_abs = str(wt_dir / "zcc.c")
    s2_s = wt_dir / "zcc2.s"
    s2_bin = wt_dir / "zcc2"
    s3_s = wt_dir / "zcc3.s"
    s3_bin = wt_dir / "zcc3"

    steps = [
        ([str(zcc1), zcc_c_abs, "-S", "-o", str(s2_s)], "stage2.s"),
        ([str(zcc1), zcc_c_abs, "-o", str(s2_bin)], "stage2.bin"),
        (["strip", "--strip-all", str(s2_bin)], "strip stage2"),
        ([str(s2_bin), zcc_c_abs, "-S", "-o", str(s3_s)], "stage3.s"),
        ([str(s2_bin), zcc_c_abs, "-o", str(s3_bin)], "stage3.bin"),
        (["strip", "--strip-all", str(s3_bin)], "strip stage3"),
    ]
    audit_lines = []
    for cmd, lbl in steps:
        proc = subprocess.run(cmd, cwd=str(wt_dir), env=env, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"{stage1_cc}/{host_cc_env or 'default'} {lbl} failed:\n{proc.stdout[-800:]}\n{proc.stderr[-800:]}")
        for ln in (proc.stderr or "").splitlines():
            if "[ZCC-ANANKE] AUDIT:" in ln:
                audit_lines.append({"step": lbl, "cmd_prefix": ln[:220]})

    if sha256_file(zcc1) != zcc1_sha:
        raise RuntimeError(f"zcc1 mutated unexpectedly during build in {wt_dir}")

    return {
        "worktree": str(wt_dir),
        "rev": rev,
        "stage1_cc": stage1_cc,
        "host_cc_env": host_cc_env or "default(gcc)",
        "host_ld_env": host_ld_env or "default(ld.bfd)",
        "part4_sha256": part4_sha,
        "part5_sha256": part5_sha,
        "zcc_c_sha256": zcc_c_sha,
        "zcc1_sha256": zcc1_sha,
        "zcc2_s_sha256": sha256_file(s2_s),
        "zcc2_s_md5": md5_file(s2_s),
        "zcc3_s_sha256": sha256_file(s3_s),
        "zcc2_bin_sha256": sha256_file(s2_bin),
        "zcc3_bin_sha256": sha256_file(s3_bin),
        "selfhost_asm_identical": sha256_file(s2_s) == sha256_file(s3_s),
        "selfhost_bin_identical": sha256_file(s2_bin) == sha256_file(s3_bin),
        "ldd_runtime_deps": collect_ldd(s2_bin),
        "phase6_audit_samples": audit_lines,
    }


def run_nc_zcc_policy(nc_id: int) -> tuple[bool, dict]:
    zcc_bin = REPO_ROOT / "zcc"
    if not zcc_bin.exists():
        return False, {"control": f"NC{nc_id}", "rejected": False, "reason_code": "MISSING_ZCC_BIN"}
    with tempfile.TemporaryDirectory(prefix=f"zcc_nc_{nc_id}_") as tmp:
        o_p = Path(tmp) / "t.out"
        env = dict(os.environ)
        for k in ("ZCC_HOST_CC", "ZCC_HOST_LINKER_FLAGS", "ZCC_HOST_COMPILER_POLICY"):
            env.pop(k, None)
        if nc_id == 12:
            env["ZCC_HOST_CC"] = "gcc; id"
            exp_rc, exp_tok, name = 78, "ZCC-HOST-CC-REJECT", "NC12_HOST_CC_INJECTION"
        elif nc_id == 13:
            env["ZCC_HOST_LINKER_FLAGS"] = "-Wl,--bad"
            exp_rc, exp_tok, name = 79, "ZCC-HOST-LD-REJECT", "NC13_HOST_LD_INJECTION"
        elif nc_id == 14:
            env["ZCC_HOST_COMPILER_POLICY"] = "DENY"
            exp_rc, exp_tok, name = 77, "ZCC-ANANKE] DENY", "NC14_HOST_POLICY_DENY"
        else:
            return False, {"control": f"NC{nc_id}", "rejected": False, "reason_code": "UNKNOWN_NC"}

        proc = subprocess.run([str(zcc_bin), str(REPO_ROOT / "zcc.c"), "-o", str(o_p)], cwd=str(REPO_ROOT), env=env, capture_output=True, text=True)
        combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
        rejected = (proc.returncode == exp_rc) and (exp_tok in combined)
        return rejected, {
            "control": name,
            "rejected": rejected,
            "exit_code": proc.returncode,
            "expected_exit_code": exp_rc,
            "reason_code": exp_tok if rejected else "FAIL_OPEN",
            "detail": combined.strip().splitlines()[-1] if combined.strip() else "",
        }


def run_nc15_no_diversity() -> tuple[bool, dict]:
    synthetic_identical = "0123456789abcdef" * 4
    rejected = not evaluate_lane_diversity(synthetic_identical, synthetic_identical)
    return rejected, {
        "control": "NC15_DDC_NO_DIVERSITY",
        "rejected": rejected,
        "reason_code": "DDC_NO_DIVERSITY",
        "detail": "evaluate_lane_diversity() rejects identical Stage 1 hashes across nominally diverse lanes.",
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Gates G27 & G28 Three-Lane Qualification")
    ap.add_argument("--rev", default="HEAD", help="Target git revision for Lanes 2 & 3")
    ap.add_argument("--stage-part4", default=None, help="Optional clean part4.c path to inject into worktrees before Commit P")
    ap.add_argument("--stage-part5", default=None, help="Optional clean part5.c path to inject into worktrees before Commit P")
    ap.add_argument("--nc", type=int, default=0, help="Run NC12..NC15 (exits 1 when rejected)")
    args = ap.parse_args()

    if args.nc in (12, 13, 14):
        rejected, info = run_nc_zcc_policy(args.nc)
        print(json.dumps(info, indent=2))
        return 1 if rejected else 0
    if args.nc == 15:
        rejected, info = run_nc15_no_diversity()
        print(json.dumps(info, indent=2))
        return 1 if rejected else 0

    stage_p4 = Path(args.stage_part4).resolve() if args.stage_part4 else None
    stage_p5 = Path(args.stage_part5).resolve() if args.stage_part5 else None
    target_oid = subprocess.check_output(["git", "rev-parse", args.rev], cwd=str(REPO_ROOT), text=True).strip()
    inv = collect_toolchain_inventory()

    wts = [
        Path("/tmp/zcc_p_lane1_optA"),
        Path("/tmp/zcc_p_lane2_gcc"),
        Path("/tmp/zcc_p_lane2_clang"),
        Path("/tmp/zcc_p_lane3_gnu_bfd"),
        Path("/tmp/zcc_p_lane3_llvm_lld"),
    ]
    try:
        lane1 = build_canonical_lane(wts[0], OPTION_A_OID, "gcc", audit_phase6=True)
        lane2_gcc = build_canonical_lane(wts[1], target_oid, "gcc", stage_part4=stage_p4, stage_part5=stage_p5, audit_phase6=True)
        lane2_clang = build_canonical_lane(wts[2], target_oid, "clang", stage_part4=stage_p4, stage_part5=stage_p5, audit_phase6=True)
        lane3_gnu = build_canonical_lane(wts[3], target_oid, "gcc", "/usr/bin/gcc", "-fuse-ld=bfd", stage_part4=stage_p4, stage_part5=stage_p5, audit_phase6=True)
        lane3_llvm = build_canonical_lane(wts[4], target_oid, "clang", "/usr/bin/clang", "-fuse-ld=lld", stage_part4=stage_p4, stage_part5=stage_p5, audit_phase6=True)
    finally:
        for w in wts:
            subprocess.run(["git", "worktree", "remove", "--force", str(w)], cwd=str(REPO_ROOT), capture_output=True)

    lane1_ok = (
        lane1["zcc2_s_sha256"] == OPT_A_EXP_S
        and lane1["zcc2_s_md5"] == OPT_A_EXP_MD5
        and lane1["zcc2_bin_sha256"] == OPT_A_EXP_ELF
        and lane1["selfhost_asm_identical"]
        and lane1["selfhost_bin_identical"]
    )
    lane2_asm_set = {lane2_gcc["zcc2_s_sha256"], lane2_clang["zcc2_s_sha256"], lane2_gcc["zcc3_s_sha256"], lane2_clang["zcc3_s_sha256"]}
    lane2_bin_set = {lane2_gcc["zcc2_bin_sha256"], lane2_clang["zcc2_bin_sha256"], lane2_gcc["zcc3_bin_sha256"], lane2_clang["zcc3_bin_sha256"]}
    lane2_ok = (
        evaluate_lane_diversity(lane2_gcc["zcc1_sha256"], lane2_clang["zcc1_sha256"])
        and len(lane2_asm_set) == 1
        and len(lane2_bin_set) == 1
    )

    lane3_asm_set = {
        lane3_gnu["zcc2_s_sha256"], lane3_llvm["zcc2_s_sha256"],
        lane3_gnu["zcc3_s_sha256"], lane3_llvm["zcc3_s_sha256"],
        lane2_gcc["zcc2_s_sha256"],
    }
    lane3_llvm_audit_ok = (
        len(lane3_llvm["phase6_audit_samples"]) > 0
        and all("/usr/bin/clang" in a["cmd_prefix"] and "-fuse-ld=lld" in a["cmd_prefix"] for a in lane3_llvm["phase6_audit_samples"])
    )
    lane3_ok = (
        evaluate_lane_diversity(lane3_gnu["zcc1_sha256"], lane3_llvm["zcc1_sha256"])
        and len(lane3_asm_set) == 1
        and lane3_gnu["selfhost_bin_identical"]
        and lane3_llvm["selfhost_bin_identical"]
        and lane3_llvm_audit_ok
    )

    ncs = []
    for n in (12, 13, 14):
        rej, ninfo = run_nc_zcc_policy(n)
        ncs.append(ninfo)
    rej15, n15 = run_nc15_no_diversity()
    ncs.append(n15)
    all_nc_ok = all(x["rejected"] for x in ncs)

    passed = lane1_ok and lane2_ok and lane3_ok and all_nc_ok
    receipt = {
        "gates": ["G27_DIGENESIS_ABSOLUTA", "G28_APODESMEUSIS"],
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "target_rev": target_oid,
        "staged_part4_override": str(stage_p4) if stage_p4 else None,
        "staged_part5_override": str(stage_p5) if stage_p5 else None,
        "remediated_defects_caught_mid_gate": [
            {
                "defect_id": "G28-DWARF-DUP-FILE1",
                "detected_by": "Lane 3 /usr/bin/clang integrated assembler (Clang 21.1.8)",
                "raw_symptom": "zcc2.s: error: file number already allocated: .file 1 \"zcc.c\" (duplicate after zcc_debug_loc already emitted .file 1 under ZCC_DEBUG_PREFIX_MAP)",
                "remediation": "part4.c:8053-8071 only emit fallback .file 1 when g_dbg_file_count == 0, honoring ZCC_DEBUG_PREFIX_MAP and registering g_dbg_files[0]",
                "authorized_via": "exit_plan_mode Option 1",
            }
        ],
        "toolchain_inventory": inv,
        "lane_1_frozen_option_a_control": {
            "oid": OPTION_A_OID,
            "matches_canonical_72a64a6e_3e463e4c": lane1_ok,
            "data": lane1,
        },
        "lane_2_exact_delivery_ddc_g27": {
            "zcc1_diverse": lane2_gcc["zcc1_sha256"] != lane2_clang["zcc1_sha256"],
            "four_way_asm_identical": len(lane2_asm_set) == 1,
            "four_way_delivery_elf_identical": len(lane2_bin_set) == 1,
            "delivery_zcc_c_sha256": lane2_gcc["zcc_c_sha256"],
            "delivery_zcc2_s_sha256": lane2_gcc["zcc2_s_sha256"],
            "delivery_zcc2_s_md5": lane2_gcc["zcc2_s_md5"],
            "delivery_elf_sha256": lane2_gcc["zcc2_bin_sha256"],
            "gcc_lane": lane2_gcc,
            "clang_lane": lane2_clang,
            "verdict": "PASS" if lane2_ok else "FAIL",
        },
        "lane_3_backend_diversity_g28": {
            "zcc1_diverse": lane3_gnu["zcc1_sha256"] != lane3_llvm["zcc1_sha256"],
            "zcc_asm_identical_across_gnu_and_llvm": len(lane3_asm_set) == 1,
            "gnu_selfhost_elf_identical": lane3_gnu["selfhost_bin_identical"],
            "llvm_lld_selfhost_elf_identical": lane3_llvm["selfhost_bin_identical"],
            "cross_backend_elf_identical": lane3_gnu["zcc2_bin_sha256"] == lane3_llvm["zcc2_bin_sha256"],
            "llvm_phase6_isolated_from_gcc": lane3_llvm_audit_ok,
            "gnu_bfd_lane": lane3_gnu,
            "clang_lld_lane": lane3_llvm,
            "verdict": "PASS" if lane3_ok else "FAIL",
        },
        "residual_shared_tcb_inventory": {
            "host_kernel_and_libc": "Linux x86_64 kernel, glibc libc.so.6, libm.so.6, dynamic linker ld-linux-x86-64.so.2",
            "build_bootstrap_tools": "GNU Make, strip (/usr/bin/strip), coreutils, and Stage 1 host C compilers (gcc 15.2.0 / clang 21.1.8)",
            "lane_2_delivery_target_tcb": "Stage 2/3 assembly and $PASSES linking invoke default host gcc driver (converging bit-identically with Stage 2/3 across GCC-15 & Clang-21 Stage 1 roots)",
            "lane_3_gnu_vs_llvm_tcb": "Lane 3 LLVM eliminates host gcc/as/ld.bfd from Stage 1, Stage 2, and Stage 3 ($PASSES compiled by /usr/bin/clang and linked by /usr/bin/ld.lld), leaving only OS/libc/libm/strip shared between lanes.",
        },
        "negative_controls": ncs,
        "verdict": "PASS" if passed else "FAIL",
    }

    out_p = REPO_ROOT / "ANAMPHISBETETOS_G27_G28_THREE_LANE_RECEIPT.json"
    out_p.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "verdict": receipt["verdict"],
        "lane1_option_a_control": lane1_ok,
        "lane2_delivery_ddc": lane2_ok,
        "delivery_zcc2_s_sha256": lane2_gcc["zcc2_s_sha256"],
        "delivery_zcc2_s_md5": lane2_gcc["zcc2_s_md5"],
        "delivery_elf_sha256": lane2_gcc["zcc2_bin_sha256"],
        "lane3_gnu_vs_llvm_g28": lane3_ok,
        "gnu_elf_sha256": lane3_gnu["zcc2_bin_sha256"],
        "llvm_lld_elf_sha256": lane3_llvm["zcc2_bin_sha256"],
        "cross_backend_elf_identical": receipt["lane_3_backend_diversity_g28"]["cross_backend_elf_identical"],
        "negative_controls_rejected": f"{sum(1 for x in ncs if x['rejected'])}/{len(ncs)}",
    }, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
