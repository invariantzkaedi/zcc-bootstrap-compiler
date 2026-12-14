#!/usr/bin/env python3
"""G85: Pinned Cross-Host Local OCI Rootfs Chroot Reproducibility Runner for ZKAEDI ARETE OMEGA.
Reuses pinned library/gcc:14.2.0-bookworm@sha256:82549aa8f90ada3236a8be70c74543132a76662ef33f0c3271ed802b81584a82,
executes tools/beltistos_g73_build_inside.sh inside the pinned OCI chroot, and writes
evidence/arete_omega/G85_LOCAL_PINNED_RECEIPT.json + evidence/arete_omega/pinned_local_21/*.
Requires root (`wsl -u root /usr/bin/python3 -O -B ...`). Zero Python assert statements.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from beltistos_g73_pinned_build import (
    PINNED_INDEX_DIGEST,
    PINNED_MANIFEST_DIGEST,
    ROOTFS_DIR,
    PINNED_IMAGE,
    ensure_layer_blob,
    extract_rootfs,
    fetch_manifest,
    get_pull_token,
    stage_source,
)

OUT_LOCAL_DIR = ROOT / "evidence" / "arete_omega_raw_pinned" / "local"
OUT_RECEIPT = ROOT / "evidence" / "arete_omega" / "G85_LOCAL_PINNED_RECEIPT.json"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--git-ref", default="HEAD", help="Git ref/commit to export cleanly")
    ap.add_argument("--rebuild-rootfs", action="store_true")
    args = ap.parse_args()

    if os.geteuid() != 0:
        raise RuntimeError("arete_g85_pinned_build.py must run as root (`wsl -u root /usr/bin/python3 -O -B ...`)")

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
            timeout=600,
        )
        if p_build.returncode != 0:
            raise RuntimeError(f"ARETE chroot build failed (rc={p_build.returncode}):\n{p_build.stdout}\n{p_build.stderr}")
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
        "gate": "G85_LOCAL_PINNED",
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
    print(f"G85_LOCAL_PINNED_VERDICT={report['verdict']} zcc2={inside_receipt['artifacts']['zcc2']['sha256']} zcc2_o2={inside_receipt['artifacts']['zcc2_o2']['sha256']}", flush=True)
    return 0 if all_fp_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
