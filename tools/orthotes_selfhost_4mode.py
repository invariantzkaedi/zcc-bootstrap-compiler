#!/usr/bin/env python3
"""
I20: Four-Mode Self-Hosting Convergence (-O0, -O1, -O2, -Os) + -O2 -fverify-opt-state check.
Verifies Stage 2 == Stage 3 .s, -emit-obj .o, and stripped ELF executables.
Zero assert statements (-O -B safe).
"""

import datetime
import hashlib
import json
import os
import subprocess
import tempfile
import time

ROOT = "/mnt/d/zcc-synergeia-wt"
EVIDENCE_DIR = os.path.join(ROOT, "evidence", "orthotes_omega")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            c = f.read(65536)
            if not c:
                break
            h.update(c)
    return h.hexdigest()


def run_mode(mode, extra_flags=None, fatal_verify=False):
    t0 = time.time()
    zcc = os.path.join(ROOT, "zcc")
    zcc_c = os.path.join(ROOT, "zcc.c")
    flags = [mode] + (extra_flags or [])
    env = dict(os.environ)
    if fatal_verify:
        env["ZCC_VERIFY_OPT_STATE_FATAL"] = "1"

    with tempfile.TemporaryDirectory(prefix=f"orth_sh_{mode.strip('-')}_") as td:
        zcc2 = os.path.join(td, "zcc2")
        zcc3 = os.path.join(td, "zcc3")
        zcc2_s = os.path.join(td, "zcc2.s")
        zcc3_s = os.path.join(td, "zcc3.s")
        zcc2_o = os.path.join(td, "zcc2.o")
        zcc3_o = os.path.join(td, "zcc3.o")

        print(f"[I20 {mode}] Stage 1: zcc {' '.join(flags)} -> zcc2 + zcc2.s ...", flush=True)
        subprocess.run([zcc, *flags, zcc_c, "-o", zcc2], cwd=ROOT, env=env, check=True, timeout=240)
        subprocess.run(["strip", "--strip-all", zcc2], check=True, timeout=30)
        subprocess.run([zcc, *flags, "-S", zcc_c, "-o", zcc2_s], cwd=ROOT, env=env, check=True, timeout=240)

        print(f"[I20 {mode}] Stage 2: zcc2 {' '.join(flags)} -> zcc3 + zcc3.s ...", flush=True)
        subprocess.run([zcc2, *flags, zcc_c, "-o", zcc3], cwd=ROOT, env=env, check=True, timeout=240)
        subprocess.run(["strip", "--strip-all", zcc3], check=True, timeout=30)
        subprocess.run([zcc2, *flags, "-S", zcc_c, "-o", zcc3_s], cwd=ROOT, env=env, check=True, timeout=240)

        print(f"[I20 {mode}] Stage 2/3 -emit-obj parity ...", flush=True)
        subprocess.run([zcc2, "-emit-obj", zcc2_s, "-o", zcc2_o], cwd=ROOT, check=True, timeout=180)
        subprocess.run([zcc3, "-emit-obj", zcc3_s, "-o", zcc3_o], cwd=ROOT, check=True, timeout=180)

        s2, s3 = sha256_file(zcc2_s), sha256_file(zcc3_s)
        o2, o3 = sha256_file(zcc2_o), sha256_file(zcc3_o)
        b2, b3 = sha256_file(zcc2), sha256_file(zcc3)
        ok = (s2 == s3) and (o2 == o3) and (b2 == b3)
        if not ok:
            raise RuntimeError(f"Bootstrap convergence failed in {mode}: s=({s2[:12]},{s3[:12]}) o=({o2[:12]},{o3[:12]}) b=({b2[:12]},{b3[:12]})")

        rec = {
            "mode": mode,
            "flags": flags,
            "asm_identical": s2 == s3,
            "asm_sha256": s2,
            "asm_bytes": os.path.getsize(zcc2_s),
            "obj_identical": o2 == o3,
            "obj_sha256": o2,
            "obj_bytes": os.path.getsize(zcc2_o),
            "bin_stripped_identical": b2 == b3,
            "bin_sha256": b2,
            "bin_bytes": os.path.getsize(zcc2),
            "elapsed_s": round(time.time() - t0, 2),
            "verdict": "PASS",
        }
        print(f"[I20 {mode}] PASS asm={s2[:12]} obj={o2[:12]} bin={b2[:12]} ({rec['elapsed_s']}s)", flush=True)
        return rec


def main():
    zcc_sha = sha256_file(os.path.join(ROOT, "zcc"))
    t0 = time.time()
    modes = {}
    for m in ("-O0", "-O1", "-O2", "-Os"):
        modes[m] = run_mode(m)
    modes["-O2 -fverify-opt-state"] = run_mode("-O2", extra_flags=["-fverify-opt-state"], fatal_verify=True)

    doc = {
        "gate": "I20",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_sha256": zcc_sha,
        "modes": modes,
        "total_elapsed_s": round(time.time() - t0, 2),
        "verdict": "PASS" if all(v["verdict"] == "PASS" for v in modes.values()) else "FAIL",
    }
    out_p = os.path.join(EVIDENCE_DIR, "SELFHOST_CONVERGENCE.json")
    with open(out_p, "w") as f:
        json.dump(doc, f, indent=2)
    print(f"I20 4-mode + shadow selfhost verdict={doc['verdict']} -> {out_p}", flush=True)


if __name__ == "__main__":
    main()
