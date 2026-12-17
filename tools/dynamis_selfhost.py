#!/usr/bin/env python3
"""
ZKAEDI DYNAMIS OMEGA — 5-Mode Self-Hosting Convergence Gate:
  -O0, -O1, -O2, -Os, and -O2 -fverify-opt-state (fatal shadow check).
Verifies Stage 2 == Stage 3 byte-identity across .s, .o, and stripped ELF.
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path("/mnt/d/zcc-dynamis-wt")
ZCC = ROOT / "zcc"
OUT_JSON = ROOT / "evidence" / "dynamis_omega" / "DYNAMIS_SELFHOST.json"

MODES = [
    ("O0", ["-O0", "-fno-asynchronous-unwind-tables"], {}),
    ("O1", ["-O1", "-fno-asynchronous-unwind-tables"], {}),
    ("O2", ["-O2", "-fno-asynchronous-unwind-tables"], {}),
    ("Os", ["-Os", "-fno-asynchronous-unwind-tables"], {}),
    ("O2_verify_fatal", ["-O2", "-fno-asynchronous-unwind-tables", "-fverify-opt-state"], {"ZCC_VERIFY_OPT_STATE": "fatal"}),
]


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while True:
            b = f.read(65536)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def run_cmd(cmd: list[str], cwd: Path, extra_env: dict[str, str], timeout: int = 300) -> None:
    env = os.environ.copy()
    env.update(extra_env)
    p = subprocess.run(cmd, cwd=str(cwd), env=env, capture_output=True, text=True, timeout=timeout)
    if p.returncode != 0:
        raise RuntimeError(f"Command failed: {' '.join(cmd)}\n{p.stdout[-1500:]}\n{p.stderr[-1500:]}")


def main() -> int:
    t0 = time.monotonic()
    zcc_c = ROOT / "zcc.c"
    results = []

    with tempfile.TemporaryDirectory(prefix="dynamis_selfhost_") as td_str:
        td = Path(td_str)
        for mname, flags, eenv in MODES:
            mt0 = time.monotonic()
            mdir = td / mname
            mdir.mkdir(parents=True, exist_ok=True)
            z1, z2, z3 = mdir / "zcc1", mdir / "zcc2", mdir / "zcc3"
            s2, s3 = mdir / "zcc2.s", mdir / "zcc3.s"
            o2, o3 = mdir / "zcc2.o", mdir / "zcc3.o"
            e2, e3 = mdir / "zcc2.stripped", mdir / "zcc3.stripped"

            print(f"[SELFHOST:{mname}] Stage 1 -> 2 -> 3...", flush=True)
            run_cmd([str(ZCC), *flags, "zcc.c", "-o", str(z1)], ROOT, eenv)
            run_cmd([str(z1), *flags, "-S", "zcc.c", "-o", str(s2)], ROOT, eenv)
            run_cmd([str(z1), *flags, "-c", "zcc.c", "-o", str(o2)], ROOT, eenv)
            run_cmd([str(z1), *flags, "zcc.c", "-o", str(z2)], ROOT, eenv)

            run_cmd([str(z2), *flags, "-S", "zcc.c", "-o", str(s3)], ROOT, eenv)
            run_cmd([str(z2), *flags, "-c", "zcc.c", "-o", str(o3)], ROOT, eenv)
            run_cmd([str(z2), *flags, "zcc.c", "-o", str(z3)], ROOT, eenv)

            run_cmd(["strip", "-s", str(z2), "-o", str(e2)], ROOT, {}, 30)
            run_cmd(["strip", "-s", str(z3), "-o", str(e3)], ROOT, {}, 30)

            s2h, s3h = sha256_file(s2), sha256_file(s3)
            o2h, o3h = sha256_file(o2), sha256_file(o3)
            e2h, e3h = sha256_file(e2), sha256_file(e3)
            ok = (s2h == s3h and o2h == o3h and e2h == e3h)
            results.append({
                "mode": mname,
                "flags": flags,
                "stage2_s_sha256": s2h,
                "stage3_s_sha256": s3h,
                "s_match": (s2h == s3h),
                "stage2_o_sha256": o2h,
                "stage3_o_sha256": o3h,
                "o_match": (o2h == o3h),
                "stage2_stripped_sha256": e2h,
                "stage3_stripped_sha256": e3h,
                "stripped_elf_match": (e2h == e3h),
                "elapsed_s": round(time.monotonic() - mt0, 2),
                "verdict": "PASS" if ok else "FAIL",
            })
            print(f"  [{mname}] s={s2h[:12]} o={o2h[:12]} elf={e2h[:12]} -> {'PASS' if ok else 'FAIL'} ({results[-1]['elapsed_s']}s)", flush=True)
            if not ok:
                raise RuntimeError(f"Self-host mismatch in mode {mname}!")

    doc = {
        "gate": "DYNAMIS_SELFHOST_5MODE",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_sha256": sha256_file(ZCC),
        "modes_total": len(results),
        "modes_passed": sum(1 for r in results if r["verdict"] == "PASS"),
        "results": results,
        "elapsed_s": round(time.monotonic() - t0, 2),
        "verdict": "PASS" if all(r["verdict"] == "PASS" for r in results) else "FAIL",
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(doc, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
