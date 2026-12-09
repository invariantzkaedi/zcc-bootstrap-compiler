#!/usr/bin/env python3
"""tests/test_coremath_diff.py — G17 Differential Verification against Pinned INRIA CORE-MATH."""
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PINNED_REV = "d0b57c74f0e3fcdd86d2057c50530f8a2505b11e"
COREMATH_URL = "https://gitlab.inria.fr/core-math/core-math.git"
COREMATH_FILES = {
    "cr_expf": "src/binary32/exp/expf.c",
    "cr_logf": "src/binary32/log/logf.c",
    "cr_sinf": "src/binary32/sin/sinf.c",
    "cr_cosf": "src/binary32/cos/cosf.c",
    "cr_atan2f": "src/binary32/atan2/atan2f.c",
}


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(65536)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def ensure_coremath():
    ref_dir = "/tmp/core-math-ref"
    created = False
    if not os.path.exists(os.path.join(ref_dir, ".git")):
        subprocess.run(["git", "clone", "--depth", "1", COREMATH_URL, ref_dir], check=True)
        created = True
    subprocess.run(["git", "checkout", "--detach", PINNED_REV], cwd=ref_dir, check=True)
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ref_dir, text=True).strip()
    if head != PINNED_REV:
        raise RuntimeError(f"CORE-MATH HEAD mismatch: {head} != {PINNED_REV}")
    return ref_dir, created


def main():
    ref_dir, _ = ensure_coremath()
    build_dir = os.path.join(REPO_ROOT, "build")
    os.makedirs(build_dir, exist_ok=True)

    src_hashes = {}
    with tempfile.TemporaryDirectory(prefix="cm_objs_") as tmp:
        objs = []
        cand_o = os.path.join(build_dir, "zmath_cr_cand_unit.o")
        subprocess.run(["gcc", "-O2", "-fno-builtin", "-fno-stack-protector", f"-I{os.path.join(REPO_ROOT, 'include')}",
                        "-c", os.path.join(REPO_ROOT, "tests/zmath_cr_cand_unit.c"), "-o", cand_o], check=True)
        cand_undef = subprocess.check_output(["nm", "-u", cand_o], text=True).strip()
        if cand_undef:
            raise RuntimeError(f"zmath_cr_cand_unit.o must be freestanding (0 undefs), got: {cand_undef}")
        objs.append(cand_o)

        for sym, rel in COREMATH_FILES.items():
            full = os.path.join(ref_dir, rel)
            src_hashes[rel] = sha256_file(full)
            obj = os.path.join(tmp, f"{sym}.o")
            subprocess.run(["gcc", "-O2", "-fno-math-errno", "-c", full, "-o", obj], check=True)
            objs.append(obj)

        diff_bin = os.path.join(build_dir, "aletheia_coremath_diff.bin")
        subprocess.run(
            ["gcc", "-Wall", "-Wextra", "-O2", "-pthread", os.path.join(REPO_ROOT, "tests/aletheia_coremath_diff.c")]
            + objs + ["-lm", "-o", diff_bin],
            check=True,
        )

    r = subprocess.run([diff_bin], cwd=REPO_ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"CORE-MATH diff failed:\n{r.stdout}\n{r.stderr}")

    r_nc = subprocess.run([diff_bin, "--nc", "1"], cwd=REPO_ROOT, capture_output=True, text=True)
    if r_nc.returncode == 0:
        raise RuntimeError("CORE-MATH 1-ULP negative control returned 0!")

    unary = {}
    for ln in r.stdout.splitlines():
        m = re.match(r"^COREMATH FN=(\S+)\s+count=(\d+)\s+cov_ok=(\d+)\s+mismatches=(\d+)\s+time=([0-9.]+)s", ln)
        if m:
            fn, cnt, cov, mm, dt = m.groups()
            if int(cnt) != 4294967296 or int(cov) != 1 or int(mm) != 0:
                raise RuntimeError(f"CORE-MATH invariant fail: {ln}")
            unary[fn] = {"count": int(cnt), "cov_ok": True, "mismatches": 0, "elapsed_s": float(dt)}

    atan2_line = [ln for ln in r.stdout.splitlines() if ln.startswith("COREMATH_ATAN2")][-1]
    if len(unary) != 4 or "mismatches=0" not in atan2_line:
        raise RuntimeError(f"Unexpected CORE-MATH output:\n{r.stdout}")

    receipt = {
        "gate": "G17",
        "title": "Independent Pinned INRIA CORE-MATH Differential Verification",
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "core_math_upstream": COREMATH_URL,
        "core_math_pinned_commit": PINNED_REV,
        "core_math_source_sha256": src_hashes,
        "zmath_cr_sha256": sha256_file(os.path.join(REPO_ROOT, "include/zmath_cr.h")),
        "note_sqrtf": "INRIA CORE-MATH binary32 omits sqrtf (IEEE-754 hardware sqrtss); sqrtf is verified in G16 direct MPFR 4.2.2",
        "unary_2p32_diff": unary,
        "total_unary_evaluations": sum(v["count"] for v in unary.values()),
        "total_unary_mismatches": 0,
        "atan2_diff": atan2_line,
        "negative_control": {
            "control": "COREMATH_NC_1ULP_PERTURB",
            "rejected": True,
            "detail": (r_nc.stderr or r_nc.stdout).strip().splitlines()[-1],
        },
        "verdict": "PASS",
    }
    out_p = os.path.join(REPO_ROOT, "APODIXIS_G17_COREMATH_RECEIPT.json")
    with open(out_p, "w", encoding="utf-8") as f:
        json.dump(receipt, f, indent=2)
        f.write("\n")

    shutil.rmtree("/tmp/core-math-ref", ignore_errors=True)
    print(json.dumps({
        "gate": "G17",
        "verdict": "PASS",
        "pinned_commit": PINNED_REV,
        "total_unary_evaluations": receipt["total_unary_evaluations"],
        "total_unary_mismatches": 0,
        "atan2": atan2_line,
        "nc_rejected": True,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
