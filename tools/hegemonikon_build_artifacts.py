#!/usr/bin/env python3
"""
ZKAEDI HEGEMONIKON OMEGA -- Step C Packaging, Git Tree Attribution (G45),
Upstream Dependency Capsule (G46), Binary Capsule, and CycloneDX 1.5 SBOM Generator.

Zero assert statements; stdlib-only; safe under python3 -O -B.
"""
from __future__ import annotations

import datetime
import gzip
import hashlib
import io
import json
import os
import re
import subprocess
import tarfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EV_DIR = ROOT / "evidence" / "hegemonikon_omega"
CLOSURE_DIR = ROOT / "evidence" / "hegemonikon_omega_closure"

SOURCE_DATE_EPOCH = 1700000000

UPSTREAM_ARCHIVES = [
    {
        "name": "lua-5.4.6.tar.gz",
        "project": "Lua",
        "version": "5.4.6",
        "license": "MIT",
        "sha256": "7d5ea1b9cb6aa0b59ca3dde1c6adcb57ef83a1ba8e5432c0ecd06bf439b3ad88",
        "url": "https://www.lua.org/ftp/lua-5.4.6.tar.gz",
    },
    {
        "name": "lua-5.4.6-tests.tar.gz",
        "project": "Lua Test Suite",
        "version": "5.4.6",
        "license": "MIT",
        "sha256": "63ed5f5bcfd15dfd2f72e04c2f8c10585bb8de9e558df62b335cb9e5c1a4ef34",
        "url": "https://www.lua.org/tests/lua-5.4.6-tests.tar.gz",
    },
    {
        "name": "sqlite-amalgamation-3450000.zip",
        "project": "SQLite Amalgamation",
        "version": "3.45.0",
        "license": "blessing",
        "sha256": "bde30d13ebdf84926ddd5e8b6df145be03a577a48fd075a087a5dd815bcdf740",
        "url": "https://www.sqlite.org/2024/sqlite-amalgamation-3450000.zip",
    },
    {
        "name": "sqlite-src-3450000.zip",
        "project": "SQLite Full Source & Test Suite",
        "version": "3.45.0",
        "license": "blessing",
        "sha256": "14dc2db487e8563ce286a38949042cb1e87ca66d872d5ea43c76391004941fe2",
        "url": "https://www.sqlite.org/2024/sqlite-src-3450000.zip",
    },
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def git_blob_sha1(data: bytes) -> str:
    hdr = f"blob {len(data)}\0".encode("utf-8")
    return hashlib.sha1(hdr + data).hexdigest()


def run_cmd(cmd: list[str], cwd: Path = ROOT, timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout)


def write_deterministic_targz(dst_path: Path, entries: list[tuple[str, bytes, int]]) -> dict:
    """Write deterministic tar.gz sorted by arcname with fixed mtime, uid=0, gid=0, gzip mtime=0."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as tf:
        for arcname, payload, mode in sorted(entries, key=lambda x: x[0]):
            ti = tarfile.TarInfo(name=arcname)
            ti.size = len(payload)
            ti.mtime = SOURCE_DATE_EPOCH
            ti.mode = mode
            ti.uid = 0
            ti.gid = 0
            ti.uname = "root"
            ti.gname = "root"
            tf.addfile(ti, io.BytesIO(payload))
    raw_tar = buf.getvalue()
    gz_buf = io.BytesIO()
    with gzip.GzipFile(fileobj=gz_buf, mode="wb", mtime=0, compresslevel=6) as gf:
        gf.write(raw_tar)
    gz_bytes = gz_buf.getvalue()
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    dst_path.write_bytes(gz_bytes)
    return {
        "filename": dst_path.name,
        "size_bytes": len(gz_bytes),
        "sha256": hashlib.sha256(gz_bytes).hexdigest(),
        "entry_count": len(entries),
    }


def build_g45_and_minimal_src(commit: str, tree_sha: str, short: str) -> tuple[dict, dict, dict]:
    ls_tree = run_cmd(["git", "-c", "safe.directory=*", "ls-tree", "-r", "-z", commit])
    if ls_tree.returncode != 0:
        raise RuntimeError(f"git ls-tree failed: {ls_tree.stderr}")

    tracked_blobs: dict[str, tuple[str, str]] = {}
    for rec in ls_tree.stdout.split("\x00"):
        if not rec:
            continue
        meta, path = rec.split("\t", 1)
        mode, obj_type, blob_sha = meta.split()
        tracked_blobs[path] = (mode, blob_sha)

    blob_verified = 0
    blob_mismatches = []
    wrangler_hits = []
    for path, (_, blob_sha) in tracked_blobs.items():
        if ".wrangler" in path:
            wrangler_hits.append(path)
        fp = ROOT / path
        if not fp.is_file():
            blob_mismatches.append({"path": path, "reason": "missing_on_disk"})
            continue
        if fp.is_symlink():
            data = os.readlink(fp).encode("utf-8")
        else:
            data = fp.read_bytes()
        got_sha = git_blob_sha1(data)
        if got_sha != blob_sha:
            blob_mismatches.append({"path": path, "expected": blob_sha, "actual": got_sha})
        else:
            blob_verified += 1

    # Export minimal compiler-only source via git archive honoring .gitattributes export-ignore
    arch_p = subprocess.run(
        ["git", "-c", "safe.directory=*", "archive", "--format=tar", "--worktree-attributes", commit],
        cwd=str(ROOT),
        capture_output=True,
        timeout=120,
    )
    if arch_p.returncode != 0:
        raise RuntimeError(f"git archive failed: {arch_p.stderr.decode('utf-8', errors='replace')}")

    included_files = []
    excluded_tracked = []
    entries = []
    with tarfile.open(fileobj=io.BytesIO(arch_p.stdout), mode="r:") as src_tf:
        for member in src_tf.getmembers():
            if not member.isfile():
                continue
            arc = member.name[2:] if member.name.startswith("./") else member.name
            if ".wrangler" in arc or arc.startswith("evidence/") or arc.startswith("third_party/"):
                raise RuntimeError(f"Forbidden path leaked into git archive: {arc}")
            if arc not in tracked_blobs:
                raise RuntimeError(f"Archive path does not match committed Git tree: {arc}")
            if git_blob_sha1(payload) != tracked_blobs[arc][1]:
                raise RuntimeError(f"Archive member blob SHA-1 mismatch: {arc}")
            fobj = src_tf.extractfile(member)
            payload = fobj.read() if fobj else b""
            mode = 0o755 if (member.mode & 0o111) else 0o644
            entries.append((arc, payload, mode))
            included_files.append(arc)

    included_set = set(included_files)
    for p in sorted(tracked_blobs.keys()):
        if p not in included_set:
            excluded_tracked.append(p)

    # Also record untracked/generated top-level items on disk for explicit inventory completeness
    untracked_p = run_cmd(["git", "-c", "safe.directory=*", "status", "--porcelain", "-uall"])
    untracked_or_ignored = [l.strip() for l in untracked_p.stdout.splitlines() if l.strip()]

    cap_name = f"hegemonikon_{short}_minimal_src.tar.gz"
    cap_meta = write_deterministic_targz(CLOSURE_DIR / cap_name, entries)

    git_attr = {
        "schema": "zkaedi.hegemonikon.git_tree_attribution.v1",
        "gate": "G45",
        "commit_sha": commit,
        "commit_short": short,
        "tree_sha": tree_sha,
        "branch": "zkaedi/hegemonikon-omega",
        "tracked_file_count": len(tracked_blobs),
        "tracked_blob_verified_count": blob_verified,
        "blob_mismatches": len(blob_mismatches),
        "mismatch_details": blob_mismatches,
        "wrangler_in_tree_count": len(wrangler_hits),
        "verdict": "PASS" if (len(blob_mismatches) == 0 and len(wrangler_hits) == 0) else "FAIL",
    }

    src_inv = {
        "schema": "zkaedi.hegemonikon.source_inventory.v1",
        "gate": "G45",
        "commit_sha": commit,
        "tree_sha": tree_sha,
        "included_count": len(included_files),
        "excluded_tracked_count": len(excluded_tracked),
        "excluded_tracked_prefixes": sorted({p.split("/")[0] for p in excluded_tracked}),
        "worktree_status_entries_count": len(untracked_or_ignored),
        "minimal_source_capsule": cap_meta,
        "deterministic_packaging": {
            "source_date_epoch": SOURCE_DATE_EPOCH,
            "tar_format": "USTAR",
            "uid": 0,
            "gid": 0,
            "gzip_mtime": 0,
        },
        "verdict": "PASS" if git_attr["verdict"] == "PASS" else "FAIL",
    }
    return git_attr, src_inv, cap_meta


def build_g46_upstream_capsule(short: str) -> dict:
    deps_dir = ROOT / "third_party" / "upstream_deps"
    records = []
    entries = []
    for item in UPSTREAM_ARCHIVES:
        p = deps_dir / item["name"]
        if not p.is_file():
            raise RuntimeError(f"Missing upstream archive: {p}")
        data = p.read_bytes()
        got = hashlib.sha256(data).hexdigest()
        if got != item["sha256"]:
            raise RuntimeError(f"Upstream SHA-256 mismatch for {item['name']}: got {got}")
        rec = dict(item)
        rec["size_bytes"] = len(data)
        rec["verified"] = True
        records.append(rec)
        entries.append((f"upstream_deps/{item['name']}", data, 0o644))

    prov_payload = json.dumps(
        {
            "schema": "zkaedi.hegemonikon.upstream_provenance.v1",
            "offline_reproduction_ready": True,
            "archives": records,
            "toolchain_requirements": {
                "c_compiler": "GCC or Clang (C99/POSIX)",
                "assembler_linker": "GNU Binutils as/ld",
                "python": "Python 3.10+ stdlib only for verification runners",
                "optional_tclsh": "Not required for C API + CLI conformance; needed only for upstream SQLite Tcl testfixture",
            },
        },
        indent=2,
    ).encode("utf-8") + b"\n"
    entries.append(("upstream_deps/PROVENANCE_AND_LICENSES.json", prov_payload, 0o644))

    cap_meta = write_deterministic_targz(CLOSURE_DIR / f"hegemonikon_{short}_upstream_deps.tar.gz", entries)
    return {
        "schema": "zkaedi.hegemonikon.upstream_dependency_manifest.v1",
        "gate": "G46",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "archives": records,
        "upstream_capsule": cap_meta,
        "verdict": "PASS",
    }


def first_line(cmd: list[str]) -> str:
    try:
        r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=15)
        lines = (r.stdout or r.stderr).splitlines()
        return lines[0].strip() if lines else "unavailable"
    except Exception:
        return "unavailable"


def build_binary_capsule(commit: str, short: str) -> dict:
    bin_names = ["zcc", "zcc-opt", "zcc-verify", "zcc2", "zcc3", "zcc2.s", "zcc3.s", "zcc.c"]
    entries = []
    bin_hashes = {}
    for name in bin_names:
        p = ROOT / name
        if not p.is_file():
            raise RuntimeError(f"Mandatory current-gen binary artifact missing: {p}")
        data = p.read_bytes()
        mode = 0o755 if name in {"zcc", "zcc-opt", "zcc-verify", "zcc2", "zcc3"} else 0o644
        entries.append((name, data, mode))
        bin_hashes[name] = {"size_bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}

    toolchain_receipt = {
        "schema": "zkaedi.hegemonikon.toolchain_receipt.v1",
        "commit_sha": commit,
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "gcc_version": first_line(["gcc", "--version"]),
        "clang_version": first_line(["clang", "--version"]),
        "ld_version": first_line(["ld", "--version"]),
        "ldd_version": first_line(["ldd", "--version"]),
        "artifacts": bin_hashes,
        "stage2_3_asm_identical": bin_hashes["zcc2.s"]["sha256"] == bin_hashes["zcc3.s"]["sha256"],
        "stage2_3_bin_identical": bin_hashes["zcc2"]["sha256"] == bin_hashes["zcc3"]["sha256"],
    }
    entries.append(("TOOLCHAIN_RECEIPT.json", json.dumps(toolchain_receipt, indent=2).encode("utf-8") + b"\n", 0o644))
    cap_meta = write_deterministic_targz(CLOSURE_DIR / f"hegemonikon_{short}_binaries.tar.gz", entries)
    return {"capsule": cap_meta, "toolchain_receipt": toolchain_receipt}


def build_sbom(commit: str, dep_manifest: dict) -> dict:
    serial = f"urn:uuid:{uuid.uuid4()}"
    core_srcs = [
        ("zcc-core", "ZCC Bootstrap Compiler Core", "zcc.c", "library", "MIT"),
        ("zcc-opt", "ZCC IR Optimizer (zcc-opt)", "src/opt/zcc_opt_main.c", "application", "MIT"),
        ("zcc-verify", "ZCC IR Verifier (zcc-verify)", "src/opt/zcc_verify_main.c", "application", "MIT"),
        ("zcc-codegen", "ZCC Native Assembler & ELF/PE/WASM Emitter", "src/codegen.c", "library", "MIT"),
        ("zcc-pp", "ZCC C99 Preprocessor", "part0_pp.c", "library", "MIT"),
    ]
    components = []
    for bref, name, rel, ctype, lic in core_srcs:
        p = ROOT / rel
        hashes = [{"alg": "SHA-256", "content": sha256_file(p)}] if p.is_file() else []
        components.append({
            "type": ctype,
            "bom-ref": bref,
            "name": name,
            "version": commit[:12],
            "hashes": hashes,
            "licenses": [{"license": {"id": lic}}],
            "properties": [{"name": "zcc:sourcePath", "value": rel}],
        })

    for arch in dep_manifest["archives"]:
        components.append({
            "type": "library",
            "bom-ref": arch["name"],
            "name": arch["project"],
            "version": arch["version"],
            "hashes": [{"alg": "SHA-256", "content": arch["sha256"]}],
            "licenses": [{"license": {"id": arch["license"]}}],
            "properties": [{"name": "zcc:upstreamUrl", "value": arch["url"]}],
        })

    external = [
        ("gcc-host", "GNU GCC Host Compiler", first_line(["gcc", "--version"]), "GPL-3.0-or-later"),
        ("glibc-runtime", "GNU C Library / libm", first_line(["ldd", "--version"]), "LGPL-2.1-or-later"),
        ("binutils-ld", "GNU Binutils Linker & Assembler", first_line(["ld", "--version"]), "GPL-3.0-or-later"),
        ("clang-oracle", "LLVM Clang Compiler", first_line(["clang", "--version"]), "Apache-2.0"),
        ("openssl-cli", "OpenSSL Ed25519 Verifier", first_line(["openssl", "version"]), "Apache-2.0"),
        ("python3-runtime", "Python 3 Runtime", first_line(["python3", "--version"]), "PSF-2.0"),
    ]
    for bref, name, ver, lic in external:
        components.append({
            "type": "library" if bref == "glibc-runtime" else "application",
            "bom-ref": bref,
            "name": name,
            "version": ver,
            "licenses": [{"license": {"id": lic}}],
        })

    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": serial,
        "version": 1,
        "metadata": {
            "timestamp": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "component": {
                "type": "application",
                "bom-ref": "zcc-suite",
                "name": "zcc-bootstrap-compiler",
                "version": f"0.0.0+git.{commit[:12]}",
                "licenses": [{"license": {"id": "MIT"}}],
                "properties": [
                    {"name": "zcc:gitCommit", "value": commit},
                    {"name": "zcc:branch", "value": "zkaedi/hegemonikon-omega"},
                ],
            },
        },
        "components": components,
        "dependencies": [
            {"ref": "zcc-suite", "dependsOn": ["zcc-core", "zcc-opt", "zcc-verify", "gcc-host", "glibc-runtime", "binutils-ld"]},
            {"ref": "zcc-core", "dependsOn": ["zcc-pp", "zcc-codegen", "glibc-runtime"]},
            {"ref": "zcc-opt", "dependsOn": ["glibc-runtime"]},
            {"ref": "zcc-verify", "dependsOn": ["glibc-runtime"]},
            {"ref": "zcc-pp", "dependsOn": []},
            {"ref": "zcc-codegen", "dependsOn": []},
            {"ref": "lua-5.4.6.tar.gz", "dependsOn": []},
            {"ref": "lua-5.4.6-tests.tar.gz", "dependsOn": ["lua-5.4.6.tar.gz"]},
            {"ref": "sqlite-amalgamation-3450000.zip", "dependsOn": []},
            {"ref": "sqlite-src-3450000.zip", "dependsOn": []},
            {"ref": "gcc-host", "dependsOn": []},
            {"ref": "glibc-runtime", "dependsOn": []},
            {"ref": "binutils-ld", "dependsOn": []},
            {"ref": "clang-oracle", "dependsOn": []},
            {"ref": "openssl-cli", "dependsOn": []},
            {"ref": "python3-runtime", "dependsOn": []},
        ],
    }


def main() -> int:
    EV_DIR.mkdir(parents=True, exist_ok=True)
    CLOSURE_DIR.mkdir(parents=True, exist_ok=True)

    commit = run_cmd(["git", "-c", "safe.directory=*", "rev-parse", "HEAD"]).stdout.strip()
    tree_sha = run_cmd(["git", "-c", "safe.directory=*", "rev-parse", "HEAD^{tree}"]).stdout.strip()
    short = commit[:9]

    git_attr, src_inv, _ = build_g45_and_minimal_src(commit, tree_sha, short)
    dep_man = build_g46_upstream_capsule(short)
    bin_info = build_binary_capsule(commit, short)
    sbom = build_sbom(commit, dep_man)

    (EV_DIR / "GIT_TREE_ATTRIBUTION.json").write_text(json.dumps(git_attr, indent=2) + "\n", encoding="utf-8")
    (EV_DIR / "SOURCE_DISTRIBUTION_INVENTORY.json").write_text(json.dumps(src_inv, indent=2) + "\n", encoding="utf-8")
    (EV_DIR / "UPSTREAM_DEPENDENCY_MANIFEST.json").write_text(json.dumps(dep_man, indent=2) + "\n", encoding="utf-8")
    (EV_DIR / "SBOM.json").write_text(json.dumps(sbom, indent=2) + "\n", encoding="utf-8")

    print(
        f"STEP_C_CAPSULES_OK commit={short} tree={tree_sha[:9]} "
        f"tracked={git_attr['tracked_blob_verified_count']}/{git_attr['tracked_file_count']} "
        f"src_cap={src_inv['minimal_source_capsule']['sha256'][:12]} "
        f"dep_cap={dep_man['upstream_capsule']['sha256'][:12]} "
        f"bin_cap={bin_info['capsule']['sha256'][:12]}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
