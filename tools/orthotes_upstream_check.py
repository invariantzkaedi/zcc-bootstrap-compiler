#!/usr/bin/env python3
"""
I19: Upstream Workload Conformance + -fverify-opt-state Shadow Verification on QuickJS, Lua 5.4.6, and SQLite 3.45.
Runs hypertachys_h10_run.py (G72 TV, QuickJS, SQLite, zlib, cJSON, Lua) and compiles
quickjs.c, lvm.c, and sqlite3.c under ZCC_VERIFY_OPT_STATE_FATAL=1 in isolated temp working dirs.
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


def verify_compile_fatal(zcc, label, c_file, extra_flags):
    if not os.path.exists(c_file):
        raise FileNotFoundError(f"Missing upstream C file for {label}: {c_file}")
    env = dict(os.environ, ZCC_VERIFY_OPT_STATE_FATAL="1")
    with tempfile.TemporaryDirectory(prefix=f"orth_up_{label}_") as td:
        obj = os.path.join(td, f"{label}.o")
        t0 = time.time()
        r = subprocess.run(
            [zcc, "-O2", "-fverify-opt-state", *extra_flags, "-c", c_file, "-o", obj],
            cwd=td, env=env, capture_output=True, text=True, timeout=180,
        )
        ok = (r.returncode == 0 and os.path.exists(obj))
        return {
            "label": label,
            "source": os.path.relpath(c_file, ROOT),
            "returncode": r.returncode,
            "obj_bytes": os.path.getsize(obj) if ok else 0,
            "obj_sha256": sha256_file(obj) if ok else None,
            "elapsed_s": round(time.time() - t0, 2),
            "stderr_tail": "\n".join(r.stderr.strip().splitlines()[-5:]) if not ok else "",
            "verdict": "PASS" if ok else "FAIL",
        }


def main():
    zcc = os.path.join(ROOT, "zcc")
    zcc_sha = sha256_file(zcc)
    t0 = time.time()

    print("[I19] Running upstream workload suite (hypertachys_h10_run.py)...", flush=True)
    rh10 = subprocess.run(
        ["/usr/bin/python3", "-O", "-B", os.path.join(ROOT, "tools", "hypertachys_h10_run.py")],
        cwd=ROOT, capture_output=True, text=True, timeout=600,
    )
    h10_path = os.path.join(ROOT, "evidence", "hypertachys_omega", "H10_UPSTREAM_WORKLOADS.json")
    h10_doc = json.load(open(h10_path)) if os.path.exists(h10_path) else {"verdict": "FAIL"}
    if rh10.returncode != 0 or h10_doc.get("verdict") != "PASS":
        raise RuntimeError(f"H10 upstream workloads failed: rc={rh10.returncode} tail={rh10.stdout[-400:]} err={rh10.stderr[-400:]}")

    print("[I19] Compiling quickjs.c, lvm.c, sqlite3.c under ZCC_VERIFY_OPT_STATE_FATAL=1 ...", flush=True)
    qjs_dir = os.path.join(ROOT, "third_party", "upstream_deps", "quickjs-2024-01-13")
    lua_dir = os.path.join(ROOT, "third_party", "upstream_deps", "lua-5.4.6", "src")
    sql_dir = os.path.join(ROOT, "third_party", "upstream_deps", "sqlite-amalgamation-3450000")

    shadow_checks = {
        "quickjs_c": verify_compile_fatal(zcc, "quickjs", os.path.join(qjs_dir, "quickjs.c"), ["-DCONFIG_VERSION=\"orth\"", f"-I{qjs_dir}"]),
        "lua_lvm_c": verify_compile_fatal(zcc, "lua_lvm", os.path.join(lua_dir, "lvm.c"), ["-DLUA_USE_POSIX", f"-I{lua_dir}"]),
        "sqlite3_c": verify_compile_fatal(zcc, "sqlite3", os.path.join(sql_dir, "sqlite3.c"), ["-DSQLITE_THREADSAFE=0", f"-I{sql_dir}"]),
    }

    shadow_ok = all(v["verdict"] == "PASS" for v in shadow_checks.values())
    doc = {
        "gate": "I19",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_sha256": zcc_sha,
        "h10_upstream_suites": h10_doc,
        "shadow_verified_large_cus": shadow_checks,
        "elapsed_s": round(time.time() - t0, 2),
        "verdict": "PASS" if (h10_doc.get("verdict") == "PASS" and shadow_ok) else "FAIL",
    }
    out_p = os.path.join(EVIDENCE_DIR, "UPSTREAM_CONFORMANCE.json")
    with open(out_p, "w") as f:
        json.dump(doc, f, indent=2)
    print(f"I19 upstream conformance verdict={doc['verdict']} -> {out_p}", flush=True)
    if doc["verdict"] != "PASS":
        raise RuntimeError("Upstream conformance failed!")


if __name__ == "__main__":
    main()
