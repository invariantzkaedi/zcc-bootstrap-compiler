#!/usr/bin/env python3
"""
Cross-platform Python SDK Quickstart Demo (zero assert statements per ZCC-EF-0).
Verifies hybrid ES256 + ML-DSA-65 quorum signatures and executes reference vectors
for shipped `.zcar` computational cartridges on Windows, Linux, and macOS.
"""

from __future__ import annotations

import json
import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from sdk.zcar_sdk import execute_zcar_vectors, verify_zcar_bundle  # noqa: E402


def main() -> int:
    anchor_path = REPO_ROOT / "releases" / "aether-v6.3-anexelegktos" / "QUALIFICATION_ROOT_ANCHOR.json"
    anchor = json.loads(anchor_path.read_text(encoding="utf-8"))

    cartridges = [
        REPO_ROOT / "cartridges" / "aether_vec_fma_v1.zcar",
        REPO_ROOT / "cartridges" / "aether_fft1d_v1.zcar",
    ]
    results = []
    for zcar in cartridges:
        verified = verify_zcar_bundle(zcar, anchor)
        exec_res = execute_zcar_vectors(zcar, anchor, use_simd=False)
        if exec_res.get("verdict") != "PASS":
            raise RuntimeError(f"Vector parity failure in {zcar.name}: {exec_res}")
        results.append(
            {
                "cartridge": zcar.name,
                "kernel_id": verified["manifest"]["kernel"]["id"],
                "sha256_entries_verified": len(verified["entries"]),
                "checks_passed": int(exec_res.get("checks", 0)),
                "os_process_containment": exec_res.get("os_process_containment"),
                "verdict": exec_res.get("verdict"),
            }
        )

    print(json.dumps({"SDK_PYTHON_DEMO": "PASS", "cartridges": results}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
