#!/usr/bin/env python3
"""G73: Pinned Cross-Host Local OCI Rootfs Chroot Reproducibility Runner for BELTISTOS OMEGA.
Reuses pinned library/gcc:14.2.0-bookworm@sha256:82549aa8f90ada3236a8be70c74543132a76662ef33f0c3271ed802b81584a82,
verifies layer digests, runs tools/beltistos_g73_build_inside.sh inside chroot,
and writes evidence/beltistos_omega/G73_LOCAL_PINNED_RECEIPT.json.
Requires root (`wsl -u root /usr/bin/python3 -O -B ...`). Zero Python assert statements.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tarfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PINNED_IMAGE = "library/gcc"
PINNED_INDEX_DIGEST = "sha256:b99b86a28812b1e6453a231a947dc43d76fe192788a12f344a9b568bf9f5d24c"
PINNED_MANIFEST_DIGEST = "sha256:82549aa8f90ada3236a8be70c74543132a76662ef33f0c3271ed802b81584a82"

CACHE_DIR = Path("/tmp/zcc_g50_oci_cache")
ROOTFS_DIR = Path("/tmp/zcc_g50_rootfs")
OUT_LOCAL_DIR = ROOT / "evidence" / "beltistos_omega" / "g73_local_pinned"
OUT_RECEIPT = ROOT / "evidence" / "beltistos_omega" / "G73_LOCAL_PINNED_RECEIPT.json"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def get_pull_token() -> str:
    tok_url = f"https://auth.docker.io/token?service=registry.docker.io&scope=repository:{PINNED_IMAGE}:pull"
    req = urllib.request.Request(tok_url, method="GET")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))["token"]


def fetch_manifest(token: str) -> dict:
    man_cache = CACHE_DIR / f"{PINNED_MANIFEST_DIGEST.split(':')[1]}.manifest.json"
    if man_cache.is_file():
        raw = man_cache.read_bytes()
        if f"sha256:{sha256_bytes(raw)}" == PINNED_MANIFEST_DIGEST:
            return json.loads(raw.decode("utf-8"))

    url = f"https://registry-1.docker.io/v2/{PINNED_IMAGE}/manifests/{PINNED_MANIFEST_DIGEST}"
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json",
        },
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read()
    got_digest = f"sha256:{sha256_bytes(raw)}"
    if got_digest != PINNED_MANIFEST_DIGEST:
        raise RuntimeError(f"Manifest digest mismatch: got {got_digest}, expected {PINNED_MANIFEST_DIGEST}")
    man_cache.parent.mkdir(parents=True, exist_ok=True)
    man_cache.write_bytes(raw)
    return json.loads(raw.decode("utf-8"))


def ensure_layer_blob(token: str, digest: str, expected_size: int) -> Path:
    algo, hex_d = digest.split(":", 1)
    if algo != "sha256":
        raise RuntimeError(f"Unsupported layer digest algorithm: {digest}")
    blob_path = CACHE_DIR / "blobs" / f"{hex_d}.tar.gz"
    blob_path.parent.mkdir(parents=True, exist_ok=True)
    if blob_path.is_file() and blob_path.stat().st_size == expected_size and sha256_file(blob_path) == hex_d:
        return blob_path

    url = f"https://registry-1.docker.io/v2/{PINNED_IMAGE}/blobs/{digest}"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"}, method="GET")
    tmp_path = blob_path.with_suffix(".tmp")
    h = hashlib.sha256()
    written = 0
    with urllib.request.urlopen(req, timeout=180) as resp, tmp_path.open("wb") as out:
        for chunk in iter(lambda: resp.read(131072), b""):
            out.write(chunk)
            h.update(chunk)
            written += len(chunk)
    got_hex = h.hexdigest()
    if got_hex != hex_d or (expected_size and written != expected_size):
        tmp_path.unlink(missing_ok=True)
        raise RuntimeError(f"Blob verification failed for {digest}: sha={got_hex} bytes={written}")
    tmp_path.replace(blob_path)
    return blob_path


def apply_whiteouts(layer_tar: Path, rootfs: Path) -> None:
    with tarfile.open(layer_tar, "r:gz") as tf:
        for member in tf:
            name = member.name.lstrip("./")
            if not name:
                continue
            parts = name.split("/")
            base = parts[-1]
            parent_rel = "/".join(parts[:-1])
            parent_dir = rootfs / parent_rel if parent_rel else rootfs
            if base == ".wh..wh..opq":
                if parent_dir.is_dir():
                    for child in list(parent_dir.iterdir()):
                        if child.is_dir() and not child.is_symlink():
                            shutil.rmtree(child)
                        else:
                            child.unlink(missing_ok=True)
            elif base.startswith(".wh."):
                target_name = base[4:]
                target = parent_dir / target_name
                if target.is_dir() and not target.is_symlink():
                    shutil.rmtree(target)
                elif target.exists() or target.is_symlink():
                    target.unlink()


def extract_rootfs(layer_paths: list[Path], rootfs: Path, rebuild_rootfs: bool) -> None:
    marker = rootfs / ".g50_manifest_digest"
    if not rebuild_rootfs and marker.is_file() and marker.read_text(encoding="utf-8").strip() == PINNED_MANIFEST_DIGEST:
        print("Reusing verified cached rootfs:", rootfs, flush=True)
        return
    if rootfs.exists():
        shutil.rmtree(rootfs)
    rootfs.mkdir(parents=True, exist_ok=True)
    for idx, lp in enumerate(layer_paths):
        print(f"Extracting OCI layer {idx+1}/{len(layer_paths)}: {lp.name}", flush=True)
        apply_whiteouts(lp, rootfs)
        p = subprocess.run(
            ["tar", "-xzf", str(lp), "--numeric-owner", "--exclude=*/.wh.*", "--exclude=.wh.*", "-C", str(rootfs)],
            capture_output=True,
            text=True,
            timeout=180,
        )
        if p.returncode != 0:
            raise RuntimeError(f"tar extract failed on {lp}: {p.stderr}")
    marker.write_text(PINNED_MANIFEST_DIGEST + "\n", encoding="utf-8")


def stage_source(rootfs_src: Path, git_ref: str | None) -> str:
    if rootfs_src.exists():
        shutil.rmtree(rootfs_src)
    rootfs_src.mkdir(parents=True, exist_ok=True)
    if git_ref:
        rev = subprocess.run(
            ["git", "-c", "safe.directory=*", "rev-parse", git_ref],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        ).stdout.strip()
        p_arch = subprocess.Popen(
            ["git", "-c", "safe.directory=*", "archive", "--format=tar", rev],
            cwd=str(ROOT),
            stdout=subprocess.PIPE,
        )
        p_tar = subprocess.run(
            ["tar", "-xf", "-", "-C", str(rootfs_src)],
            stdin=p_arch.stdout,
            capture_output=True,
            text=True,
            timeout=120,
        )
        rc_arch = p_arch.wait(timeout=120)
        if rc_arch != 0 or p_tar.returncode != 0:
            raise RuntimeError(f"git archive staging failed: arch={rc_arch} tar={p_tar.returncode} {p_tar.stderr}")
        source_mode = f"git_commit:{rev}"
    else:
        ls = subprocess.run(
            ["git", "-c", "safe.directory=*", "ls-files"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        for rel in ls.stdout.splitlines():
            rel = rel.strip()
            if not rel:
                continue
            src_p = ROOT / rel
            if src_p.is_file():
                dst_p = rootfs_src / rel
                dst_p.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_p, dst_p)
        source_mode = "working_tree_tracked"
    sh_path = rootfs_src / "tools" / "beltistos_g73_build_inside.sh"
    raw_sh = sh_path.read_bytes().replace(b"\r\n", b"\n")
    sh_path.write_bytes(raw_sh)
    os.chmod(sh_path, 0o755)
    return source_mode


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--git-ref", default="HEAD", help="Git ref/commit to export cleanly")
    ap.add_argument("--rebuild-rootfs", action="store_true", help="Force re-extraction of OCI rootfs layers")
    args = ap.parse_args()

    if os.geteuid() != 0:
        raise RuntimeError("beltistos_g73_pinned_build.py must run as root (`wsl -u root /usr/bin/python3 -O -B ...`)")

    t0 = time.monotonic()
    token = get_pull_token()
    manifest = fetch_manifest(token)
    layers = manifest.get("layers", [])
    if not layers:
        raise RuntimeError(f"Empty OCI manifest layers: {manifest}")

    layer_paths = []
    layer_records = []
    for lyr in layers:
        dig = lyr["digest"]
        sz = int(lyr.get("size", 0))
        bp = ensure_layer_blob(token, dig, sz)
        layer_paths.append(bp)
        layer_records.append({"digest": dig, "size": sz})

    extract_rootfs(layer_paths, ROOTFS_DIR, args.rebuild_rootfs)

    work_dir = ROOTFS_DIR / "work"
    src_dir = work_dir / "zcc-src"
    out_dir = work_dir / "g73_out"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    source_mode = stage_source(src_dir, args.git_ref)

    mounts = []
    try:
        (ROOTFS_DIR / "dev").mkdir(exist_ok=True)
        (ROOTFS_DIR / "proc").mkdir(exist_ok=True)
        subprocess.run(["mount", "--bind", "/dev", str(ROOTFS_DIR / "dev")], check=True, timeout=30)
        mounts.append(ROOTFS_DIR / "dev")
        subprocess.run(["mount", "-t", "proc", "proc", str(ROOTFS_DIR / "proc")], check=True, timeout=30)
        mounts.append(ROOTFS_DIR / "proc")

        p_build = subprocess.run(
            ["chroot", str(ROOTFS_DIR), "/bin/bash", "/work/zcc-src/tools/beltistos_g73_build_inside.sh"],
            capture_output=True,
            text=True,
            timeout=360,
        )
        if p_build.returncode != 0:
            raise RuntimeError(f"G73 chroot build failed (rc={p_build.returncode}):\n{p_build.stdout}\n{p_build.stderr}")
    finally:
        for mp in reversed(mounts):
            subprocess.run(["umount", "-l", str(mp)], capture_output=True, timeout=30)

    OUT_LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    for item in OUT_LOCAL_DIR.iterdir():
        if item.is_file():
            item.unlink()
    for f in out_dir.iterdir():
        if f.is_file():
            shutil.copy2(f, OUT_LOCAL_DIR / f.name)

    inside_receipt = json.loads((OUT_LOCAL_DIR / "g73_pinned_receipt.json").read_text(encoding="utf-8"))
    fp = inside_receipt.get("fixed_points", {})
    all_fp_ok = all(
        fp.get(lvl, {}).get(k) is True
        for lvl in ("default_O1", "O0", "O2")
        for k in ("asm", "obj", "bin")
    )
    report = {
        "gate": "G73_LOCAL_PINNED",
        "pinned_image": PINNED_IMAGE,
        "pinned_index_digest": PINNED_INDEX_DIGEST,
        "pinned_manifest_digest": PINNED_MANIFEST_DIGEST,
        "source_mode": source_mode,
        "oci_layers": layer_records,
        "elapsed_s": round(time.monotonic() - t0, 3),
        "inside_receipt": inside_receipt,
        "verdict": "PASS" if all_fp_ok else "FAIL",
    }
    OUT_RECEIPT.parent.mkdir(parents=True, exist_ok=True)
    OUT_RECEIPT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"G73_LOCAL_PINNED_VERDICT={report['verdict']} zcc2={inside_receipt['artifacts']['zcc2']['sha256']} zcc2_o2={inside_receipt['artifacts']['zcc2_o2']['sha256']}", flush=True)
    return 0 if all_fp_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
