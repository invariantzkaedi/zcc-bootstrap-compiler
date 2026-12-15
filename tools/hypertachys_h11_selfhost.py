#!/usr/bin/env python3
"""H11 — 3-Mode Self-Hosting Convergence (-O0, -O1, -O2)."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def run_mode(root: Path, mode: str) -> dict:
    t0 = time.time()
    zcc = root / "zcc"
    zcc_c = root / "zcc.c"
    if not zcc.exists() or not zcc_c.exists():
        raise FileNotFoundError("Missing zcc or zcc.c")

    with tempfile.TemporaryDirectory(prefix=f"zcc_h11_{mode.strip('-')}_") as td:
        tdp = Path(td)
        zcc2 = tdp / "zcc2"
        zcc3 = tdp / "zcc3"
        zcc2_s = tdp / "zcc2.s"
        zcc3_s = tdp / "zcc3.s"
        zcc2_o = tdp / "zcc2.o"
        zcc3_o = tdp / "zcc3.o"

        print(f"[H11 {mode}] Stage 1: zcc -> zcc2 + zcc2.s ...", flush=True)
        subprocess.run([str(zcc), mode, str(zcc_c), "-o", str(zcc2)], cwd=str(root), check=True, timeout=180)
        subprocess.run(["strip", "--strip-all", str(zcc2)], check=True, timeout=30)
        subprocess.run([str(zcc), mode, "-S", str(zcc_c), "-o", str(zcc2_s)], cwd=str(root), check=True, timeout=180)

        print(f"[H11 {mode}] Stage 2: zcc2 -> zcc3 + zcc3.s ...", flush=True)
        subprocess.run([str(zcc2), mode, str(zcc_c), "-o", str(zcc3)], cwd=str(root), check=True, timeout=180)
        subprocess.run(["strip", "--strip-all", str(zcc3)], check=True, timeout=30)
        subprocess.run([str(zcc2), mode, "-S", str(zcc_c), "-o", str(zcc3_s)], cwd=str(root), check=True, timeout=180)

        print(f"[H11 {mode}] Stage 2/3 -emit-obj check ...", flush=True)
        subprocess.run([str(zcc2), "-emit-obj", str(zcc2_s), "-o", str(zcc2_o)], cwd=str(root), check=True, timeout=120)
        subprocess.run([str(zcc3), "-emit-obj", str(zcc3_s), "-o", str(zcc3_o)], cwd=str(root), check=True, timeout=120)

        s2_sha = sha256_file(zcc2_s)
        s3_sha = sha256_file(zcc3_s)
        o2_sha = sha256_file(zcc2_o)
        o3_sha = sha256_file(zcc3_o)
        b2_sha = sha256_file(zcc2)
        b3_sha = sha256_file(zcc3)

        ok = (s2_sha == s3_sha) and (o2_sha == o3_sha) and (b2_sha == b3_sha)
        if not ok:
            raise RuntimeError(
                f"H11 convergence mismatch in {mode}: "
                f"s={s2_sha[:12]} vs {s3_sha[:12]}, "
                f"o={o2_sha[:12]} vs {o3_sha[:12]}, "
                f"bin={b2_sha[:12]} vs {b3_sha[:12]}"
            )

        rec = {
            "mode": mode,
            "asm_identical": s2_sha == s3_sha,
            "asm_sha256": s2_sha,
            "asm_bytes": zcc2_s.stat().st_size,
            "obj_identical": o2_sha == o3_sha,
            "obj_sha256": o2_sha,
            "obj_bytes": zcc2_o.stat().st_size,
            "bin_stripped_identical": b2_sha == b3_sha,
            "bin_sha256": b2_sha,
            "bin_bytes": zcc2.stat().st_size,
            "elapsed_s": round(time.time() - t0, 2),
            "verdict": "PASS",
        }
        print(f"[H11 {mode}] PASS asm={s2_sha[:12]} obj={o2_sha[:12]} bin={b2_sha[:12]} ({rec['elapsed_s']}s)", flush=True)
        return rec


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    modes = {}
    all_pass = True
    t0 = time.time()
    for m in ("-O0", "-O1", "-O2"):
        try:
            modes[m] = run_mode(root, m)
        except Exception as exc:
            modes[m] = {"mode": m, "verdict": "FAIL", "error": str(exc)}
            all_pass = False
    out_doc = {
        "gate": "H11",
        "modes": modes,
        "elapsed_s": round(time.time() - t0, 2),
        "verdict": "PASS" if all_pass else "FAIL",
    }
    out_p = root / "evidence" / "hypertachys_omega" / "H11_SELFHOST_CONVERGENCE.json"
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(out_doc, indent=2) + "\n", encoding="utf-8")
    print(f"H11_DONE verdict={out_doc['verdict']}", flush=True)
    return 0 if all_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
