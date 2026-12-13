#!/usr/bin/env python3
"""
ZKAEDI CHRONOS — Versioned Bootstrap Provenance & Fail-Closed Drift Engine.

Stdlib-only, zero-assert (safe under `python3 -O -B`).
Never auto-approves newly encountered environments or newly observed CI hashes.
Preserves historical `BOOTSTRAP_BASELINES.tsv` unmodified.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path


SCHEMA_PROVENANCE = "zkaedi.chronos.bootstrap_provenance.v2"
SCHEMA_REGISTRY = "zkaedi.chronos.baselines.v2"

RC_EXACT_APPROVED_MATCH = 0
RC_REPRODUCIBILITY_DRIFT_FAIL = 1
RC_BUILD_OR_INPUT_ERROR = 2
RC_UNKNOWN_ENVIRONMENT_UNQUALIFIED = 3


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def md5_file(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def run_first_line(cmd: list[str], cwd: Path | None = None) -> str:
    try:
        r = subprocess.run(cmd, cwd=str(cwd) if cwd else None, capture_output=True, text=True, timeout=15)
        txt = (r.stdout or r.stderr or "").strip()
        return txt.splitlines()[0].strip() if txt else ""
    except Exception:
        return ""


def compute_source_tree_digest(repo_root: Path) -> dict[str, object]:
    files: set[Path] = set()
    for pat in ("Makefile", "sync_bridge.py", "part*.c", "ir*.c", "ir*.h",
                "regalloc.c", "compiler_passes*.c", "evm_*.c", "zcc_*.c",
                "sym_type_ast_ir.c", "forgezero_receipt_stub.c", "transient_state.c"):
        for p in repo_root.glob(pat):
            if p.is_file():
                files.add(p)
    for d in ("mk", "src", "include"):
        sub = repo_root / d
        if sub.is_dir():
            for p in sub.rglob("*"):
                if p.is_file() and p.suffix in (".c", ".h", ".inc", ".mk"):
                    files.add(p)
    entries = []
    for p in sorted(files, key=lambda x: x.relative_to(repo_root).as_posix()):
        rel = p.relative_to(repo_root).as_posix()
        entries.append([rel, sha256_file(p)])
    payload = json.dumps(entries, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return {
        "file_count": len(entries),
        "source_tree_sha256": hashlib.sha256(payload).hexdigest(),
    }


def extract_make_flags(repo_root: Path) -> dict[str, str]:
    mk_env = repo_root / "mk" / "environment.mk"
    mk_main = repo_root / "Makefile"
    txt = ""
    if mk_env.is_file():
        txt = mk_env.read_text(encoding="utf-8", errors="replace")
    elif mk_main.is_file():
        txt = mk_main.read_text(encoding="utf-8", errors="replace")
    cflags = ""
    ldflags = ""
    warn_flags = ""
    for line in txt.splitlines():
        m = re.match(r"^(CFLAGS|LDFLAGS|WARN_FLAGS)\s*\??=\s*(.+)$", line.strip())
        if m:
            if m.group(1) == "CFLAGS":
                cflags = m.group(2).strip()
            elif m.group(1) == "LDFLAGS":
                ldflags = m.group(2).strip()
            elif m.group(1) == "WARN_FLAGS":
                warn_flags = m.group(2).strip()
    return {"cflags": cflags, "ldflags": ldflags, "warn_flags": warn_flags}


def collect_provenance(repo_root: Path, cc_cmd: str) -> dict[str, object]:
    cc_resolved = shutil.which(cc_cmd) or cc_cmd
    cc_real = os.path.realpath(cc_resolved)
    cc_path = Path(cc_real)
    cc_ver = run_first_line([cc_real, "--version"])
    cc_family = "clang" if "clang" in cc_ver.lower() else ("gcc" if "gcc" in cc_ver.lower() else "unknown")
    target_triple = run_first_line([cc_real, "-dumpmachine"])
    ld_path = os.path.realpath(shutil.which("ld") or "/usr/bin/ld")
    as_path = os.path.realpath(shutil.which("as") or "/usr/bin/as")
    strip_path = os.path.realpath(shutil.which("strip") or "/usr/bin/strip")
    make_path = os.path.realpath(shutil.which("make") or "/usr/bin/make")

    source_commit = run_first_line(["git", "rev-parse", "HEAD"], cwd=repo_root) or "unknown"
    tree_info = compute_source_tree_digest(repo_root)
    flags = extract_make_flags(repo_root)

    det_env = {
        "SOURCE_DATE_EPOCH": os.environ.get("SOURCE_DATE_EPOCH", ""),
        "LC_ALL": os.environ.get("LC_ALL", ""),
        "LANG": os.environ.get("LANG", ""),
        "TZ": os.environ.get("TZ", ""),
        "PYTHONNOUSERSITE": os.environ.get("PYTHONNOUSERSITE", ""),
    }

    env_identity = {
        "compiler_exe_path": cc_real,
        "compiler_exe_sha256": sha256_file(cc_path) if cc_path.is_file() else "",
        "compiler_family": cc_family,
        "compiler_version": cc_ver,
        "target_triple": target_triple,
        "arch": platform.machine(),
        "os_kernel": f"{platform.system()} {platform.release()} {platform.machine()}",
        "libc_abi": run_first_line(["ldd", "--version"]),
        "linker_version": run_first_line([ld_path, "--version"]),
        "assembler_version": run_first_line([as_path, "--version"]),
        "cflags": flags["cflags"],
        "warn_flags": flags["warn_flags"],
        "ldflags": flags["ldflags"],
        "dependency_fingerprints": {
            "as_sha256": sha256_file(Path(as_path)) if os.path.isfile(as_path) else "",
            "ld_sha256": sha256_file(Path(ld_path)) if os.path.isfile(ld_path) else "",
            "strip_sha256": sha256_file(Path(strip_path)) if os.path.isfile(strip_path) else "",
            "make_version": run_first_line([make_path, "--version"]),
        },
        "deterministic_env": det_env,
    }
    env_canon = json.dumps(env_identity, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    env_fp = hashlib.sha256(env_canon).hexdigest()

    stages = {}
    for artifact in ("zcc", "zcc2.s", "zcc2", "zcc3.s", "zcc3"):
        ap = repo_root / artifact
        if ap.is_file():
            entry = {"exists": True, "size": ap.stat().st_size, "sha256": sha256_file(ap)}
            if artifact == "zcc2.s":
                entry["md5"] = md5_file(ap)
            stages[artifact] = entry
        else:
            stages[artifact] = {"exists": False, "size": 0, "sha256": None}

    z2s = repo_root / "zcc2.s"
    z3s = repo_root / "zcc3.s"
    fixpoint_equal = False
    if z2s.is_file() and z3s.is_file():
        fixpoint_equal = (stages["zcc2.s"]["sha256"] == stages["zcc3.s"]["sha256"])

    return {
        "schema": SCHEMA_PROVENANCE,
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source_commit": source_commit,
        "source_tree": tree_info,
        "environment_fingerprint_sha256": env_fp,
        "environment": env_identity,
        "stages": stages,
        "fixed_point_zcc2s_eq_zcc3s": fixpoint_equal,
    }


def evaluate_baseline(prov: dict[str, object], registry_path: Path) -> tuple[str, int, str]:
    if not prov["fixed_point_zcc2s_eq_zcc3s"]:
        return ("REPRODUCIBILITY_DRIFT_FAIL", RC_REPRODUCIBILITY_DRIFT_FAIL, "Stage 2/3 assembly fixed-point (zcc2.s == zcc3.s) failed.")

    stages = prov["stages"]
    if not isinstance(stages, dict) or not stages.get("zcc2.s", {}).get("exists"):
        return ("REPRODUCIBILITY_DRIFT_FAIL", RC_BUILD_OR_INPUT_ERROR, "Missing zcc2.s bootstrap artifact.")

    if not registry_path.is_file():
        return ("UNKNOWN_ENVIRONMENT_UNQUALIFIED", RC_UNKNOWN_ENVIRONMENT_UNQUALIFIED, f"Approved baseline registry missing: {registry_path}")

    reg = json.loads(registry_path.read_text(encoding="utf-8"))
    if reg.get("schema") != SCHEMA_REGISTRY or not isinstance(reg.get("approved"), list):
        return ("REPRODUCIBILITY_DRIFT_FAIL", RC_BUILD_OR_INPUT_ERROR, "Invalid v2 baseline registry schema.")

    env_fp = prov["environment_fingerprint_sha256"]
    src_commit = prov["source_commit"]
    src_tree = prov["source_tree"]["source_tree_sha256"]
    cur_z2s = stages["zcc2.s"]["sha256"]

    matches = [
        item for item in reg["approved"]
        if isinstance(item, dict)
        and item.get("approved") is True
        and item.get("environment_fingerprint_sha256") == env_fp
        and item.get("source_commit") == src_commit
        and (not item.get("source_tree_sha256") or item.get("source_tree_sha256") == src_tree)
    ]

    if not matches:
        return (
            "UNKNOWN_ENVIRONMENT_UNQUALIFIED",
            RC_UNKNOWN_ENVIRONMENT_UNQUALIFIED,
            f"No human-approved baseline for env_fp={env_fp[:16]}... commit={src_commit[:12]}. Unqualified until reviewed.",
        )

    expected = matches[-1].get("expected_zcc2_s_sha256")
    if cur_z2s == expected:
        return ("EXACT_APPROVED_MATCH", RC_EXACT_APPROVED_MATCH, "Exact environment, source commit/tree, and Stage 2/3 digest match approved baseline.")

    return (
        "REPRODUCIBILITY_DRIFT_FAIL",
        RC_REPRODUCIBILITY_DRIFT_FAIL,
        f"Drift vs approved baseline: expected zcc2.s sha256={expected}, observed={cur_z2s}.",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ZKAEDI CHRONOS v2 bootstrap provenance & drift check")
    parser.add_argument("--repo-root", default=".", help="Path to ZCC repo/worktree")
    parser.add_argument("--cc", default=os.environ.get("CC", "gcc"), help="Host C compiler binary")
    parser.add_argument("--registry", default="BOOTSTRAP_BASELINES_V2.json", help="Approved v2 baselines JSON")
    parser.add_argument("--output", default="", help="Write provenance JSON receipt path")
    parser.add_argument("--check", action="store_true", help="Verify against approved v2 baseline fail-closed")
    args = parser.parse_args(argv)

    repo_root = Path(args.repo_root).resolve()
    prov = collect_provenance(repo_root, args.cc)
    reg_path = Path(args.registry)
    if not reg_path.is_absolute():
        reg_path = repo_root / reg_path

    verdict, rc, detail = evaluate_baseline(prov, reg_path)
    prov["verdict"] = verdict
    prov["exit_code"] = rc
    prov["detail"] = detail

    if args.output:
        out_p = Path(args.output)
        if not out_p.is_absolute():
            out_p = repo_root / out_p
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(prov, indent=2) + "\n", encoding="utf-8")

    print(f"CHRONOS_V2_VERDICT={verdict} rc={rc} env_fp={prov['environment_fingerprint_sha256'][:16]}...")
    print(f"DETAIL={detail}")
    return rc if args.check else 0


if __name__ == "__main__":
    raise SystemExit(main())
