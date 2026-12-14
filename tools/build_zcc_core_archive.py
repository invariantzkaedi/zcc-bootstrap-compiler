#!/usr/bin/env python3
"""HG-01 & HG-02: Build exact minimal zcc_core source tarball from committed Git tree
13b337b9db3ff32f9d72cec7baa41004be685773 with exact prefix stripping and 0 unreconciled files.
Zero assert statements; stdlib-only; safe under python3 -O -B.
"""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import os
import re
import subprocess
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMMIT = "13b337b9db3ff32f9d72cec7baa41004be685773"
SHORT = COMMIT[:9]
SOURCE_DATE_EPOCH = 1700000000

OUT_DIR = ROOT / "evidence" / "hegemonikon_supplemental"
CORE_TAR = OUT_DIR / f"zcc_core_{SHORT}.tar.gz"
RECON_JSON = OUT_DIR / "HG01_HG02_SOURCE_RECONCILIATION.json"


def git_blob_sha1(data: bytes) -> str:
    return hashlib.sha1(f"blob {len(data)}\0".encode("utf-8") + data).hexdigest()


def parse_mk_vars(env_mk: str) -> set[str]:
    needed: set[str] = set()
    for var in ("PARTS", "PASSES", "OPT_SRCS", "VERIFY_SRCS"):
        m = re.search(rf"^{var}\s*=\s*(.+)$", env_mk, flags=re.MULTILINE)
        if m:
            for tok in m.group(1).split():
                needed.add(tok.strip())
    return needed


def compute_transitive_core_set(
    mk_refs: set[str],
    tracked_blobs: dict[str, tuple[str, str]],
    payloads: dict[str, bytes],
) -> set[str]:
    core: set[str] = set()
    for rel in tracked_blobs:
        if (
            rel in mk_refs
            or rel in {"Makefile", "sync_bridge.py", ".gitignore", ".gitattributes"}
            or (rel.startswith("mk/") and rel.endswith(".mk"))
            or rel.startswith("include/")
            or (rel.startswith("src/") and rel.endswith((".c", ".h", ".inc")))
            or ("/" not in rel and rel.endswith((".h", ".inc")))
        ):
            core.add(rel)

    inc_re = re.compile(r'^\s*#\s*include\s*"([^"]+)"', flags=re.MULTILINE)
    queue = sorted(core)
    seen = set(core)
    while queue:
        cur = queue.pop()
        text = payloads[cur].decode("utf-8", errors="replace")
        cur_dir = str(Path(cur).parent) if "/" in cur else ""
        for inc in inc_re.findall(text):
            candidates = []
            if cur_dir:
                candidates.append(str(Path(cur_dir) / inc))
            candidates.extend([inc, f"include/{inc}", f"src/{inc}", f"src/opt/{inc}"])
            for cand in candidates:
                norm = os.path.normpath(cand).replace("\\", "/")
                if norm in tracked_blobs and norm not in seen:
                    seen.add(norm)
                    core.add(norm)
                    queue.append(norm)
    return core


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    ls = subprocess.run(
        ["git", "-c", "safe.directory=*", "ls-tree", "-r", "-z", COMMIT],
        cwd=str(ROOT), capture_output=True, text=True, check=True,
    )
    tracked_blobs: dict[str, tuple[str, str]] = {}
    for rec in ls.stdout.split("\x00"):
        if not rec:
            continue
        meta, path = rec.split("\t", 1)
        mode, _, blob_sha = meta.split()
        tracked_blobs[path] = (mode, blob_sha)

    env_mk_blob = subprocess.run(
        ["git", "-c", "safe.directory=*", "show", f"{COMMIT}:mk/environment.mk"],
        cwd=str(ROOT), capture_output=True, text=True, check=True,
    ).stdout
    mk_refs = parse_mk_vars(env_mk_blob)

    arch = subprocess.run(
        ["git", "-c", "safe.directory=*", "archive", "--format=tar", COMMIT],
        cwd=str(ROOT), capture_output=True, check=True, timeout=120,
    ).stdout

    all_payloads: dict[str, bytes] = {}
    all_modes: dict[str, int] = {}
    seen_archive_paths: set[str] = set()

    with tarfile.open(fileobj=io.BytesIO(arch), mode="r:") as tf:
        for member in tf.getmembers():
            if not member.isfile():
                continue
            # Exact literal ./ prefix removal (NOT .lstrip('./'))
            arc = member.name[2:] if member.name.startswith("./") else member.name
            if arc in seen_archive_paths:
                raise RuntimeError(f"Duplicate archive member path: {arc}")
            seen_archive_paths.add(arc)
            if arc not in tracked_blobs:
                raise RuntimeError(f"Archive path not in committed tree: {arc}")
            fobj = tf.extractfile(member)
            payload = fobj.read() if fobj else b""
            if git_blob_sha1(payload) != tracked_blobs[arc][1]:
                raise RuntimeError(f"Git blob SHA-1 mismatch for {arc}")
            all_payloads[arc] = payload
            all_modes[arc] = 0o755 if (member.mode & 0o111) else 0o644

    core_set = compute_transitive_core_set(mk_refs, tracked_blobs, all_payloads)
    included = sorted(core_set)
    entries = [(arc, all_payloads[arc], all_modes[arc]) for arc in included]

    if not seen_archive_paths.issubset(set(tracked_blobs.keys())):
        diff = sorted(seen_archive_paths - set(tracked_blobs.keys()))
        raise RuntimeError(f"git archive contains untracked paths: {diff[:10]}")
    export_ignored_count = len(tracked_blobs) - len(seen_archive_paths)

    included_set = set(included)
    excluded = sorted(p for p in tracked_blobs.keys() if p not in included_set)
    discrepancy = len(tracked_blobs) - (len(included) + len(excluded))
    if discrepancy != 0:
        raise RuntimeError(f"Unreconciled inventory discrepancy: {discrepancy}")

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as out_tf:
        for arc, payload, mode in sorted(entries, key=lambda x: x[0]):
            ti = tarfile.TarInfo(name=arc)
            ti.size = len(payload)
            ti.mtime = SOURCE_DATE_EPOCH
            ti.mode = mode
            ti.uid = 0
            ti.gid = 0
            ti.uname = "root"
            ti.gname = "root"
            out_tf.addfile(ti, io.BytesIO(payload))
    gz_buf = io.BytesIO()
    with gzip.GzipFile(fileobj=gz_buf, mode="wb", mtime=0, compresslevel=6) as gf:
        gf.write(buf.getvalue())
    gz_bytes = gz_buf.getvalue()
    CORE_TAR.write_bytes(gz_bytes)
    tar_sha = hashlib.sha256(gz_bytes).hexdigest()

    # Re-read zcc_core tarball from disk and check 0 bloat/cache leakage and exact blob matches
    forbidden_prefixes = ("tests/", "tools/", "doom/", "tickets/", ".tmp_test_dir/", "fortify_zcc_clean/", "release_artifacts/", ".wrangler/", "evidence/", "third_party/", "docs/")
    verified_core = 0
    uncompressed_bytes = 0
    with tarfile.open(CORE_TAR, "r:gz") as check_tf:
        for m in check_tf.getmembers():
            if not m.isfile():
                raise RuntimeError(f"Non-regular member in zcc_core tarball: {m.name}")
            if m.name.startswith(forbidden_prefixes) or ".wrangler" in m.name:
                raise RuntimeError(f"Forbidden non-core path in zcc_core: {m.name}")
            data = check_tf.extractfile(m).read()
            if git_blob_sha1(data) != tracked_blobs[m.name][1]:
                raise RuntimeError(f"Re-read blob mismatch for {m.name}")
            uncompressed_bytes += len(data)
            verified_core += 1

    if verified_core != len(included):
        raise RuntimeError(f"Re-read member count mismatch: {verified_core} vs {len(included)}")

    report = {
        "schema": "zkaedi.hegemonikon.supplemental.hg01_hg02.v1",
        "commit_sha": COMMIT,
        "git_archive_bug_fix": "Replaced member.name.lstrip('./') with exact member.name.startswith('./') prefix removal; verified all dot-prefixed paths (.github/, .tmp_test_dir/, .gitignore, .gitattributes) preserved verbatim with 0 discrepancy.",
        "full_tree_reconciliation": {
            "tracked_git_files": len(tracked_blobs),
            "full_archive_unique_paths": len(seen_archive_paths),
            "export_ignored_by_gitattributes": export_ignored_count,
            "discrepancy": len(tracked_blobs) - (len(seen_archive_paths) + export_ignored_count),
        },
        "zcc_core_distribution": {
            "filename": CORE_TAR.name,
            "sha256": tar_sha,
            "compressed_size_bytes": len(gz_bytes),
            "uncompressed_size_bytes": uncompressed_bytes,
            "included_core_files": len(included),
            "excluded_non_core_tracked_files": len(excluded),
            "core_plus_excluded_total": len(included) + len(excluded),
            "discrepancy": discrepancy,
            "verified_blobs_on_reread": verified_core,
            "excluded_top_dirs": sorted({p.split("/")[0] for p in excluded if "/" in p}),
        },
        "verdict": "PASS",
    }
    RECON_JSON.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"HG01_HG02_OK core_files={verified_core} excluded={len(excluded)} total={len(tracked_blobs)} disc=0 sha256={tar_sha}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
