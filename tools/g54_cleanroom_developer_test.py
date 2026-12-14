#!/usr/bin/env python3
"""G54: Cleanroom External Developer Installation, Build, Incremental Compile & Uninstall Verification.
Zero assert statements; stdlib-only; safe under python3 -O -B.
"""

import argparse
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT_JSON = ROOT / "evidence" / "hegemonikon_omega" / "CLEANROOM_INSTALLATION_REPORT.json"


def run_cmd(cmd, cwd, env=None, timeout=180):
    t0 = time.monotonic()
    p = subprocess.run(
        cmd,
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    return {
        "rc": p.returncode,
        "stdout": p.stdout,
        "stderr": p.stderr,
        "elapsed_s": round(time.monotonic() - t0, 4),
    }


def export_clean_source_tree(dst_src: Path) -> int:
    ls = run_cmd(["git", "-c", "safe.directory=*", "ls-files"], ROOT, timeout=30)
    if ls["rc"] != 0:
        raise RuntimeError(f"git ls-files failed: {ls['stderr']}")
    excluded_prefixes = (
        "evidence/",
        "scratch/",
        "artifacts/",
        "experiments/",
        "datasets/",
        "logs/",
        "models/",
    )
    count = 0
    for rel in ls["stdout"].splitlines():
        rel = rel.strip()
        if not rel:
            continue
        if rel.startswith(".wrangler") or rel.startswith("third_party/"):
            raise RuntimeError(f"Forbidden path in tracked files: {rel}")
        if rel.startswith(excluded_prefixes):
            continue
        src_p = ROOT / rel
        if not src_p.is_file():
            raise RuntimeError(f"Tracked file missing on disk: {src_p}")
        out_p = dst_src / rel
        out_p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_p, out_p)
        count += 1
    return count


def extract_clean_archive(arch_path: Path, dst_src: Path) -> tuple[int, str]:
    import hashlib
    h = hashlib.sha256()
    with arch_path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    arch_sha = h.hexdigest()
    count = 0
    with tarfile.open(arch_path, "r:gz") as tf:
        for member in tf.getmembers():
            if member.isdir():
                continue
            if not member.isfile():
                raise RuntimeError(f"Non-regular member in cleanroom archive: {member.name}")
            rel = member.name[2:] if member.name.startswith("./") else member.name
            if rel.startswith("/") or ".." in Path(rel).parts:
                raise RuntimeError(f"Unsafe path in cleanroom archive: {rel}")
            out_p = dst_src / rel
            out_p.parent.mkdir(parents=True, exist_ok=True)
            fobj = tf.extractfile(member)
            out_p.write_bytes(fobj.read() if fobj else b"")
            os.chmod(out_p, 0o755 if (member.mode & 0o111) else 0o644)
            count += 1
    return count, arch_sha


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from-archive", type=Path, default=None, help="Extract exact source tarball instead of exporting git ls-files")
    ap.add_argument("--out-json", type=Path, default=DEFAULT_OUT_JSON)
    args = ap.parse_args()

    out_json = args.out_json.resolve()
    out_json.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="zcc_g54_cleanroom_") as tmp_str:
        tmp = Path(tmp_str)
        src_dir = tmp / "clean_src"
        stage_dir = tmp / "destdir"
        dev_dir = tmp / "external_dev_workspace"
        src_dir.mkdir(parents=True, exist_ok=True)
        stage_dir.mkdir(parents=True, exist_ok=True)
        dev_dir.mkdir(parents=True, exist_ok=True)

        source_archive_sha = None
        if args.from_archive:
            copied_files, source_archive_sha = extract_clean_archive(args.from_archive.resolve(), src_dir)
            source_mode = f"archive:{args.from_archive.name}"
        else:
            copied_files = export_clean_source_tree(src_dir)
            source_mode = "git_ls_files"
        # Verify cleanroom preconditions: no .git, no prebuilt compiler binaries
        preclean_ok = (
            not (src_dir / ".git").exists()
            and not (src_dir / "zcc").exists()
            and not (src_dir / "zcc2").exists()
            and not (src_dir / ".wrangler").exists()
        )
        if not preclean_ok:
            raise RuntimeError("Cleanroom source directory contains forbidden .git or prebuilt binary")

        build_res = run_cmd(
            ["make", "-j8", "codegen-strict", "all", "STRICT_WARNINGS=1"],
            src_dir,
            timeout=240,
        )
        if build_res["rc"] != 0:
            raise RuntimeError(f"Cleanroom build failed:\n{build_res['stdout']}\n{build_res['stderr']}")

        install_res = run_cmd(
            ["make", "install", f"DESTDIR={stage_dir}", "PREFIX=/usr/local"],
            src_dir,
            timeout=60,
        )
        if install_res["rc"] != 0:
            raise RuntimeError(f"make install failed:\n{install_res['stdout']}\n{install_res['stderr']}")

        inst_bin = stage_dir / "usr" / "local" / "bin"
        inst_inc = stage_dir / "usr" / "local" / "include" / "zcc"
        installed_bins = {
            name: ((inst_bin / name).is_file() and os.access(inst_bin / name, os.X_OK))
            for name in ["zcc", "zcc-opt", "zcc-verify"]
        }
        installed_headers = sorted(p.name for p in inst_inc.glob("*.h")) if inst_inc.is_dir() else []
        if not all(installed_bins.values()) or len(installed_headers) == 0:
            raise RuntimeError(f"Missing installed files: bins={installed_bins}, headers={len(installed_headers)}")

        # Run entirely outside the repository tree using ONLY installed binaries
        dev_env = dict(os.environ)
        dev_env["PATH"] = f"{inst_bin}:{dev_env.get('PATH', '')}"

        zcc_installed = str(inst_bin / "zcc")
        zcc_opt_installed = str(inst_bin / "zcc-opt")
        zcc_verify_installed = str(inst_bin / "zcc-verify")

        # (A) Single-file compile + execute outside repo
        single_c = dev_dir / "single.c"
        single_c.write_text(
            '#include <stdio.h>\n'
            'int main(void) { printf("SINGLE=%d\\n", 42 * 2); return 0; }\n',
            encoding="utf-8",
        )
        r_single_c = run_cmd([zcc_installed, "single.c", "-o", "single"], dev_dir, env=dev_env)
        r_single_run = run_cmd(["./single"], dev_dir, env=dev_env)
        if r_single_c["rc"] != 0 or r_single_run["rc"] != 0 or r_single_run["stdout"].strip() != "SINGLE=84":
            raise RuntimeError(f"Single-file developer compile/run failed: {r_single_c} / {r_single_run}")

        # (B) Multi-file separate compilation (default -c output naming) + explicit -o link
        (dev_dir / "util.h").write_text("int compute_val(int x);\n", encoding="utf-8")
        (dev_dir / "util.c").write_text(
            '#include "util.h"\n'
            'int compute_val(int x) { return x * 10; }\n',
            encoding="utf-8",
        )
        (dev_dir / "app_main.c").write_text(
            '#include <stdio.h>\n'
            '#include "util.h"\n'
            'int main(void) { printf("MULTI=%d\\n", compute_val(21)); return 0; }\n',
            encoding="utf-8",
        )
        r_u1 = run_cmd([zcc_installed, "-c", "util.c"], dev_dir, env=dev_env)
        r_m1 = run_cmd([zcc_installed, "-c", "app_main.c"], dev_dir, env=dev_env)
        if r_u1["rc"] != 0 or r_m1["rc"] != 0 or not (dev_dir / "util.o").is_file() or not (dev_dir / "app_main.o").is_file():
            raise RuntimeError(f"Default -c object emission failed: {r_u1} / {r_m1}")

        r_link1 = run_cmd([zcc_installed, "app_main.o", "util.o", "-o", "multi_app"], dev_dir, env=dev_env)
        r_run1 = run_cmd(["./multi_app"], dev_dir, env=dev_env)
        if r_link1["rc"] != 0 or r_run1["rc"] != 0 or r_run1["stdout"].strip() != "MULTI=210":
            raise RuntimeError(f"Multi-file link/run failed: {r_link1} / {r_run1}")

        # (C) Incremental rebuild of 1 TU + link-only default a.out
        main_obj_mtime_before = (dev_dir / "app_main.o").stat().st_mtime_ns
        (dev_dir / "util.c").write_text(
            '#include "util.h"\n'
            'int compute_val(int x) { return x * 20; }\n',
            encoding="utf-8",
        )
        r_u2 = run_cmd([zcc_installed, "-c", "util.c"], dev_dir, env=dev_env)
        main_obj_mtime_after = (dev_dir / "app_main.o").stat().st_mtime_ns
        r_link2 = run_cmd([zcc_installed, "app_main.o", "util.o"], dev_dir, env=dev_env)
        r_run2 = run_cmd(["./a.out"], dev_dir, env=dev_env)
        if (
            r_u2["rc"] != 0
            or r_link2["rc"] != 0
            or not (dev_dir / "a.out").is_file()
            or r_run2["rc"] != 0
            or r_run2["stdout"].strip() != "MULTI=420"
            or main_obj_mtime_before != main_obj_mtime_after
        ):
            raise RuntimeError(f"Incremental rebuild failed: u2={r_u2} l2={r_link2} run2={r_run2}")

        # (D) Installed zcc-verify and zcc-opt smoke tests (positive + negative)
        valid_ir = dev_dir / "valid.ir"
        invalid_ir = dev_dir / "invalid.ir"
        opt_ir = dev_dir / "opt.ir"
        valid_ir.write_text(
            "func @p01() -> i32 {\n"
            "bb0:\n"
            "  %a = const i32 20\n"
            "  %b = const i32 22\n"
            "  %c = add i32 %a, %b\n"
            "  ret i32 %c\n"
            "}\n",
            encoding="utf-8",
        )
        invalid_ir.write_text(
            "func @bad() -> i32 {\n"
            "bb0:\n"
            "  ret i32 %missing_reg\n"
            "}\n",
            encoding="utf-8",
        )
        r_ver_pos = run_cmd([zcc_verify_installed, str(valid_ir)], dev_dir, env=dev_env)
        r_ver_neg = run_cmd([zcc_verify_installed, str(invalid_ir)], dev_dir, env=dev_env)
        r_opt = run_cmd([zcc_opt_installed, str(valid_ir), "-o", str(opt_ir)], dev_dir, env=dev_env)
        if r_ver_pos["rc"] != 0 or r_ver_neg["rc"] == 0 or r_opt["rc"] != 0 or not opt_ir.is_file():
            raise RuntimeError(f"zcc-verify/zcc-opt smoke failed: pos={r_ver_pos} neg={r_ver_neg} opt={r_opt}")

        # (E) Clean uninstall verification
        uninstall_res = run_cmd(
            ["make", "uninstall", f"DESTDIR={stage_dir}", "PREFIX=/usr/local"],
            src_dir,
            timeout=60,
        )
        if uninstall_res["rc"] != 0:
            raise RuntimeError(f"make uninstall failed: {uninstall_res}")
        leftovers = [
            p for p in [inst_bin / "zcc", inst_bin / "zcc-opt", inst_bin / "zcc-verify", inst_inc]
            if p.exists()
        ]
        if leftovers:
            raise RuntimeError(f"Uninstall left behind artifacts: {leftovers}")

    report = {
        "gate": "G54",
        "title": "Cleanroom External Developer Install, Standalone Usage, Incremental Rebuild & Uninstall",
        "source_mode": source_mode,
        "source_archive_sha256": source_archive_sha,
        "copied_tracked_files": copied_files,
        "preclean_isolation_ok": preclean_ok,
        "cleanroom_build": {"rc": build_res["rc"], "elapsed_s": build_res["elapsed_s"]},
        "install": {
            "rc": install_res["rc"],
            "binaries": installed_bins,
            "installed_header_count": len(installed_headers),
        },
        "external_workspace_tests": {
            "outside_repo_cwd": True,
            "single_file_compile_run": {"rc": r_single_run["rc"], "stdout": r_single_run["stdout"].strip()},
            "multi_file_default_obj_compile_link": {"rc": r_run1["rc"], "stdout": r_run1["stdout"].strip()},
            "incremental_rebuild_single_tu_default_aout": {"rc": r_run2["rc"], "stdout": r_run2["stdout"].strip()},
            "zcc_verify_positive_rc": r_ver_pos["rc"],
            "zcc_verify_negative_rc": r_ver_neg["rc"],
            "zcc_opt_rc": r_opt["rc"],
        },
        "uninstall": {
            "rc": uninstall_res["rc"],
            "leftovers": [],
        },
        "verdict": "PASS",
    }
    out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"G54_VERDICT=PASS mode={source_mode} headers={len(installed_headers)} copied={copied_files}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
