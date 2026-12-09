#!/usr/bin/env python3
"""tests/test_digenesis_ddc.py — Gate G21: DIGENESIS Formal Wheeler Diverse Double-Compilation.

Executes David A. Wheeler's Diverse Double-Compilation (DDC) protocol across two isolated
detached git worktrees at clean commit HEAD:
  - s_P: Clean compiler source at HEAD
  - Compiler under test c_P: zcc2_gcc (built via host gcc 15.2.0 -> zcc1_gcc -> zcc2_gcc)
  - Trusted diverse origin compiler T: host clang 21.1.8
  - c_1 = compile(T, s_P)       = zcc1_clang  (must differ bitwise from zcc1_gcc)
  - c_2 = compile(c_1, s_P)     = zcc2_clang  (zcc2_clang.s)
  - c_P_out = compile(c_P, s_P) = zcc3_gcc    (zcc3_gcc.s)
  Also verifies c_3 = compile(c_2, s_P) = zcc3_clang (zcc3_clang.s) so full self-host
  convergence holds in both diverse roots.

Zero ast.Assert statements (-O -B safe).
"""
import argparse
import datetime
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def md5_file(p: Path) -> str:
    h = hashlib.md5()
    with p.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def verify_ddc_equivalence(
    zcc1_gcc_sha: str,
    zcc1_clang_sha: str,
    s2_gcc_s_sha: str,
    s2_clang_s_sha: str,
    s3_gcc_s_sha: str,
    s3_clang_s_sha: str,
    c_P_sha: str,
    c_2_sha: str,
    c_P_out_sha: str,
    zcc3_clang_sha: str,
) -> tuple[bool, dict]:
    if zcc1_gcc_sha == zcc1_clang_sha:
        return False, {"reason_code": "DDC_NO_DIVERSITY", "detail": "zcc1_gcc == zcc1_clang"}
    asm_set = {s2_gcc_s_sha, s2_clang_s_sha, s3_gcc_s_sha, s3_clang_s_sha}
    if len(asm_set) != 1:
        return False, {"reason_code": "DDC_ASM_MISMATCH_REJECT", "detail": f"4-way asm hashes diverged: {sorted(asm_set)}"}
    bin_set = {c_P_sha, c_2_sha, c_P_out_sha, zcc3_clang_sha}
    if len(bin_set) != 1:
        return False, {"reason_code": "DDC_BINARY_MISMATCH_REJECT", "detail": f"c_2 vs c_P_out binary mismatch: {sorted(bin_set)}"}
    return True, {"reason_code": "PASS", "detail": "Diverse Stage 1 + bit-identical Stage 2/3 assembly and ELF binaries"}


def run_nc09_divergent_binary() -> tuple[bool, dict]:
    zcc2_path = REPO_ROOT / "zcc2"
    src_bin = zcc2_path if zcc2_path.exists() else (REPO_ROOT / "zcc")
    if not src_bin.exists():
        return False, {"control": "NC09_DIVERGENT_DDC_BINARY", "rejected": False, "reason_code": "MISSING_BIN"}
    with tempfile.TemporaryDirectory(prefix="nc09_ddc_") as tmp:
        tdir = Path(tmp)
        b_ref = tdir / "c_P_out"
        b_mut = tdir / "c_2_corrupt"
        raw = bytearray(src_bin.read_bytes())
        raw[-1] ^= 0x01
        b_ref.write_bytes(src_bin.read_bytes())
        b_mut.write_bytes(bytes(raw))
        ref_sha = sha256_file(b_ref)
        mut_sha = sha256_file(b_mut)
        ok, info = verify_ddc_equivalence(
            "1" * 64, "2" * 64,
            "a" * 64, "a" * 64, "a" * 64, "a" * 64,
            ref_sha, mut_sha, ref_sha, mut_sha,
        )
        rejected = (not ok) and info.get("reason_code") == "DDC_BINARY_MISMATCH_REJECT"
        return rejected, {
            "control": "NC09_DIVERGENT_DDC_BINARY",
            "rejected": rejected,
            "reason_code": info.get("reason_code"),
            "detail": info.get("detail"),
        }


def build_and_stage_in_worktree(wt_dir: Path, cc_name: str, rev: str) -> dict:
    r_add = subprocess.run(
        ["git", "worktree", "add", "--detach", str(wt_dir), rev],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )
    if r_add.returncode != 0:
        raise RuntimeError(f"git worktree add failed: {r_add.stderr}")

    r_make = subprocess.run(
        ["make", "-j4", f"CC={cc_name}", "zcc"],
        cwd=str(wt_dir),
        capture_output=True,
        text=True,
    )
    if r_make.returncode != 0:
        raise RuntimeError(f"make CC={cc_name} zcc failed in {wt_dir}:\n{r_make.stdout[-1200:]}\n{r_make.stderr[-1200:]}")

    zcc1_sha_before = sha256_file(wt_dir / "zcc")

    cmds = [
        (["./zcc", "zcc.c", "-S", "-o", "zcc2.s"], "stage2.s"),
        (["./zcc", "zcc.c", "-o", "zcc2"], "stage2.bin"),
        (["strip", "--strip-all", "zcc2"], "strip stage2"),
        (["./zcc2", "zcc.c", "-S", "-o", "zcc3.s"], "stage3.s"),
        (["./zcc2", "zcc.c", "-o", "zcc3"], "stage3.bin"),
        (["strip", "--strip-all", "zcc3"], "strip stage3"),
    ]
    for cmd, label in cmds:
        rc = subprocess.run(cmd, cwd=str(wt_dir), capture_output=True, text=True)
        if rc.returncode != 0:
            raise RuntimeError(f"{cc_name} {label} failed:\n{rc.stdout[-1000:]}\n{rc.stderr[-1000:]}")

    zcc_c_p = wt_dir / "zcc.c"
    zcc1_p = wt_dir / "zcc"
    zcc2_p = wt_dir / "zcc2"
    zcc3_p = wt_dir / "zcc3"
    s2_p = wt_dir / "zcc2.s"
    s3_p = wt_dir / "zcc3.s"
    zcc1_sha_after = sha256_file(zcc1_p)
    if zcc1_sha_before != zcc1_sha_after:
        raise RuntimeError(f"zcc Stage 1 mutated during Stage 2/3 build: {zcc1_sha_before} != {zcc1_sha_after}")
    return {
        "cc": cc_name,
        "zcc_c_sha256": sha256_file(zcc_c_p),
        "zcc1_sha256": zcc1_sha_after,
        "zcc2_sha256": sha256_file(zcc2_p),
        "zcc3_sha256": sha256_file(zcc3_p),
        "zcc2_s_sha256": sha256_file(s2_p),
        "zcc3_s_sha256": sha256_file(s3_p),
        "zcc2_s_md5": md5_file(s2_p),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Gate G21 DIGENESIS Formal Wheeler DDC Verifier")
    ap.add_argument("--rev", default="HEAD", help="Git revision to test in detached clean worktrees")
    ap.add_argument("--nc", type=int, default=0, help="Run NC09 divergent binary control (exits 1 when rejected)")
    args = ap.parse_args()

    if args.nc == 1:
        rejected, info = run_nc09_divergent_binary()
        print(json.dumps(info, indent=2))
        return 1 if rejected else 0

    rev_oid = subprocess.check_output(["git", "rev-parse", args.rev], cwd=str(REPO_ROOT), text=True).strip()
    gcc_ver = subprocess.check_output(["gcc", "--version"], text=True).splitlines()[0].strip()
    clang_ver = subprocess.check_output(["clang", "--version"], text=True).splitlines()[0].strip()

    wt_gcc = Path("/tmp/zcc_ddc_gcc")
    wt_clang = Path("/tmp/zcc_ddc_clang")
    for p in (wt_gcc, wt_clang):
        if p.exists():
            subprocess.run(["git", "worktree", "remove", "--force", str(p)], cwd=str(REPO_ROOT), capture_output=True)

    try:
        res_gcc = build_and_stage_in_worktree(wt_gcc, "gcc", rev_oid)
        res_clang = build_and_stage_in_worktree(wt_clang, "clang", rev_oid)
    finally:
        for p in (wt_gcc, wt_clang):
            subprocess.run(["git", "worktree", "remove", "--force", str(p)], cwd=str(REPO_ROOT), capture_output=True)

    ddc_ok, ddc_info = verify_ddc_equivalence(
        res_gcc["zcc1_sha256"],
        res_clang["zcc1_sha256"],
        res_gcc["zcc2_s_sha256"],
        res_clang["zcc2_s_sha256"],
        res_gcc["zcc3_s_sha256"],
        res_clang["zcc3_s_sha256"],
        res_gcc["zcc2_sha256"],
        res_clang["zcc2_sha256"],
        res_gcc["zcc3_sha256"],
        res_clang["zcc3_sha256"],
    )
    nc_rejected, nc_info = run_nc09_divergent_binary()
    passed = ddc_ok and nc_rejected

    receipt = {
        "gate": "G21",
        "codename": "DIGENESIS",
        "methodology": "David A. Wheeler Diverse Double-Compilation (DDC)",
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "s_P_commit": rev_oid,
        "toolchains": {"gcc": gcc_ver, "clang": clang_ver},
        "wheeler_mapping": {
            "s_P": f"clean git tree {rev_oid}",
            "compiler_under_test_c_P": f"zcc2_gcc ({res_gcc['zcc2_sha256']})",
            "trusted_compiler_T": clang_ver,
            "c_1_compile_T_s_P": f"zcc1_clang ({res_clang['zcc1_sha256']})",
            "c_2_compile_c1_s_P": f"zcc2_clang ({res_clang['zcc2_sha256']})",
            "c_P_out_compile_cP_s_P": f"zcc3_gcc ({res_gcc['zcc3_sha256']})",
        },
        "tcb_scope_disclosure": (
            "part5.c:3453 invokes host `gcc` to assemble zcc.c-generated .s output and compile/link $PASSES "
            "during Stage 2/3 builds. Accordingly, compiler diversity between GCC and Clang spans all of Stage 1 "
            "(zcc.c + $PASSES -> zcc1_gcc vs zcc1_clang) and all ZCC-emitted assembly (zcc2.s == zcc3.s), while the "
            "Stage 2/3 backend assembler and $PASSES C linker remain a shared host GCC driver TCB boundary."
        ),
        "gcc_lane": res_gcc,
        "clang_lane": res_clang,
        "predicates": {
            "zcc1_diverse": res_gcc["zcc1_sha256"] != res_clang["zcc1_sha256"],
            "four_way_asm_identical": len({
                res_gcc["zcc2_s_sha256"], res_clang["zcc2_s_sha256"],
                res_gcc["zcc3_s_sha256"], res_clang["zcc3_s_sha256"],
            }) == 1,
            "c_2_equals_c_P_out": res_clang["zcc2_sha256"] == res_gcc["zcc3_sha256"],
            "four_way_bin_identical": len({
                res_gcc["zcc2_sha256"], res_clang["zcc2_sha256"],
                res_gcc["zcc3_sha256"], res_clang["zcc3_sha256"],
            }) == 1,
            "zcc_c_identical_across_worktrees": res_gcc["zcc_c_sha256"] == res_clang["zcc_c_sha256"],
        },
        "negative_control_nc09": nc_info,
        "verdict": "PASS" if passed else "FAIL",
    }
    out_p = REPO_ROOT / "APODIXIS_G21_DDC_RECEIPT.json"
    out_p.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "verdict": receipt["verdict"],
        "s_P_commit": rev_oid,
        "zcc1_gcc_sha256": res_gcc["zcc1_sha256"],
        "zcc1_clang_sha256": res_clang["zcc1_sha256"],
        "zcc2_s_sha256_4way": res_gcc["zcc2_s_sha256"],
        "zcc2_s_md5": res_gcc["zcc2_s_md5"],
        "zcc2_bin_sha256_4way": res_gcc["zcc2_sha256"],
        "predicates": receipt["predicates"],
        "nc09_rejected": nc_rejected,
    }, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
