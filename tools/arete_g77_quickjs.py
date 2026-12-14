#!/usr/bin/env python3
"""G77: Unmodified Upstream QuickJS 2024-01-13 Multi-Compiler Qualification (ZCC -O2 vs GCC -O2 vs Clang -O2).
Zero Python assert statements; explicit timeouts; safe under python3 -O -B.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ZCC = ROOT / "zcc"
QJS_SRC_DIR = ROOT / "third_party" / "upstream_deps" / "quickjs-2024-01-13"
QJS_TAR_XZ = ROOT / "third_party" / "upstream_deps" / "quickjs-2024-01-13.tar.xz"
EXPECTED_TAR_SHA256 = "3c4bf8f895bfa54beb486c8d1218112771ecfc5ac3be1036851ef41568212e03"
OUT_JSON = ROOT / "evidence" / "arete_omega" / "G77_QUICKJS_QUALIFICATION.json"

LIB_SRCS = [
    "cutils.c",
    "libunicode.c",
    "libregexp.c",
    "libbf.c",
    "quickjs.c",
    "quickjs-libc.c",
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def run_cmd(cmd: list[str], cwd: Path, timeout: int = 120) -> dict:
    t0 = time.monotonic()
    p = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout)
    return {
        "rc": p.returncode,
        "stdout": p.stdout,
        "stderr": p.stderr,
        "elapsed_s": round(time.monotonic() - t0, 4),
    }


def log(msg: str) -> None:
    print(f"[G77] {msg}", flush=True)


def build_quickjs_with(tc: str, src_copy: Path, opt: str = "-O2") -> tuple[bool, Path | None, dict]:
    defines = [
        "-D_GNU_SOURCE",
        '-DCONFIG_VERSION="2024-01-13"',
        "-DCONFIG_BIGNUM",
        '-DCONFIG_PREFIX="/usr/local"',
    ]
    obj_dir = src_copy / f"_build_{tc}"
    obj_dir.mkdir(parents=True, exist_ok=True)
    cc_cmd = [str(ZCC), opt] if tc == "zcc" else [tc, opt]
    linker = ["gcc", "-no-pie", "-rdynamic"] if tc == "zcc" else [tc, "-rdynamic"]

    def _compile(c_path: Path, extra_defs: list[str] | None = None):
        obj = obj_dir / f"{c_path.stem}.o"
        cmd = cc_cmd + defines + (extra_defs or []) + [f"-I{src_copy}", "-c", str(c_path), "-o", str(obj)]
        r = run_cmd(cmd, cwd=obj_dir, timeout=120)
        return c_path.name, obj, r

    lib_objs = []
    errors = []
    t0 = time.monotonic()
    with ThreadPoolExecutor(max_workers=4) as pool:
        for name, obj, r in pool.map(lambda fn: _compile(src_copy / fn), LIB_SRCS):
            if r["rc"] != 0:
                errors.append({"file": name, "rc": r["rc"], "stderr": (r["stdout"] + r["stderr"])[-600:]})
            else:
                lib_objs.append(str(obj))

    if not errors:
        name, obj_qjsc, r_qjsc = _compile(src_copy / "qjsc.c", [f'-DCONFIG_CC="{tc}"'])
        if r_qjsc["rc"] != 0:
            errors.append({"file": name, "rc": r_qjsc["rc"], "stderr": (r_qjsc["stdout"] + r_qjsc["stderr"])[-600:]})
        else:
            qjsc_bin = obj_dir / "qjsc"
            rl = run_cmd(linker + [str(obj_qjsc)] + lib_objs + ["-o", str(qjsc_bin), "-lm", "-ldl", "-lpthread"], cwd=obj_dir, timeout=60)
            if rl["rc"] != 0:
                errors.append({"stage": "link_qjsc", "rc": rl["rc"], "stderr": (rl["stdout"] + rl["stderr"])[-600:]})
            else:
                g1 = run_cmd([str(qjsc_bin), "-c", "-o", str(obj_dir / "repl.c"), "-m", str(src_copy / "repl.js")], cwd=src_copy, timeout=60)
                g2 = run_cmd([str(qjsc_bin), "-fbignum", "-c", "-o", str(obj_dir / "qjscalc.c"), str(src_copy / "qjscalc.js")], cwd=src_copy, timeout=60)
                if g1["rc"] != 0 or g2["rc"] != 0:
                    errors.append({"stage": "gen_js_c", "g1": g1, "g2": g2})

    qjs_bin = obj_dir / "qjs"
    if not errors:
        qjs_objs = []
        for c_src in [src_copy / "qjs.c", obj_dir / "repl.c", obj_dir / "qjscalc.c"]:
            name, obj, r = _compile(c_src)
            if r["rc"] != 0:
                errors.append({"file": name, "rc": r["rc"], "stderr": (r["stdout"] + r["stderr"])[-600:]})
            else:
                qjs_objs.append(str(obj))
        if not errors:
            rl2 = run_cmd(linker + qjs_objs + lib_objs + ["-o", str(qjs_bin), "-lm", "-ldl", "-lpthread"], cwd=obj_dir, timeout=60)
            if rl2["rc"] != 0:
                errors.append({"stage": "link_qjs", "rc": rl2["rc"], "stderr": (rl2["stdout"] + rl2["stderr"])[-600:]})
            else:
                qjscalc_link = obj_dir / "qjscalc"
                if qjscalc_link.exists() or qjscalc_link.is_symlink():
                    qjscalc_link.unlink()
                qjscalc_link.symlink_to(qjs_bin.name)
                bjson_c = src_copy / "tests" / "bjson.c"
                if bjson_c.is_file():
                    bjson_obj = obj_dir / "bjson.pic.o"
                    bjson_defs = defines + ["-fPIC", "-DJS_SHARED_LIBRARY"] if tc != "zcc" else defines + ["-DJS_SHARED_LIBRARY"]
                    bc = run_cmd(cc_cmd + bjson_defs + [f"-I{src_copy}", "-c", str(bjson_c), "-o", str(bjson_obj)], cwd=obj_dir, timeout=60)
                    if bc["rc"] == 0:
                        bl_cmd = ([tc, "-shared"] if tc != "zcc" else ["gcc", "-shared"]) + [str(bjson_obj), "-o", str(src_copy / "tests" / "bjson.so"), "-lm"]
                        bl = run_cmd(bl_cmd, cwd=obj_dir, timeout=60)
                        if bl["rc"] != 0:
                            errors.append({"stage": "link_bjson_so", "rc": bl["rc"], "stderr": (bl["stdout"] + bl["stderr"])[-600:]})
                    else:
                        errors.append({"stage": "compile_bjson_c", "rc": bc["rc"], "stderr": (bc["stdout"] + bc["stderr"])[-600:]})

    elapsed = round(time.monotonic() - t0, 4)
    return (len(errors) == 0 and qjs_bin.is_file()), (qjs_bin if len(errors) == 0 else None), {"compile_s": elapsed, "errors": errors}


def main() -> int:
    if not ZCC.is_file():
        raise RuntimeError(f"Missing compiler: {ZCC}")
    if not QJS_TAR_XZ.is_file() or sha256_file(QJS_TAR_XZ) != EXPECTED_TAR_SHA256:
        raise RuntimeError(f"QuickJS tarball checksum mismatch or missing: {QJS_TAR_XZ}")

    with tempfile.TemporaryDirectory(prefix="zcc_arete_g77_") as td_str:
        td = Path(td_str)
        toolchains = ["zcc", "gcc", "clang"]
        builds = {}
        bins = {}
        test_results = {}

        for tc in toolchains:
            src_copy = td / f"qjs_src_{tc}"
            shutil.copytree(QJS_SRC_DIR, src_copy)
            log(f"Compiling unmodified QuickJS 2024-01-13 with {tc} -O2...")
            ok, qjs_bin, info = build_quickjs_with(tc, src_copy, "-O2")
            builds[tc] = {"compile_ok": ok, **info}
            if ok and qjs_bin:
                bins[tc] = (qjs_bin, src_copy / "tests")
            else:
                log(f"  {tc} BUILD FAILED: {info['errors'][:1]}")

        js_tests = sorted(p.name for p in (QJS_SRC_DIR / "tests").glob("test_*.js"))
        for tc in toolchains:
            if tc not in bins:
                test_results[tc] = {"status": "BUILD_FAIL"}
                continue
            qjs_bin, test_dir = bins[tc]
            per_test = {}
            passed = 0
            for tname in js_tests:
                cmd = [str(qjs_bin)]
                if "qjscalc" in tname:
                    cmd.append("--qjscalc")
                elif "bignum" in tname or "op_overloading" in tname or "bjson" in tname:
                    cmd.append("--bignum")
                cmd.append(tname)
                res = run_cmd(cmd, cwd=test_dir, timeout=60)
                t_ok = (res["rc"] == 0)
                if t_ok:
                    passed += 1
                per_test[tname] = {
                    "rc": res["rc"],
                    "elapsed_s": res["elapsed_s"],
                    "status": "PASS" if t_ok else "FAIL",
                    "tail": (res["stdout"] + res["stderr"])[-300:],
                }
            # Direct QuickJS -e arithmetic & eval smoke test
            ev = run_cmd([str(qjs_bin), "-e", "let s=0; for(let i=1;i<=100;i++) s+=i; print('QJS_SUM='+s);"], cwd=test_dir, timeout=20)
            eval_ok = (ev["rc"] == 0 and ev["stdout"].strip() == "QJS_SUM=5050")
            test_results[tc] = {
                "passed": passed,
                "total": len(js_tests),
                "eval_smoke_ok": eval_ok,
                "tests": per_test,
            }
            log(f"  {tc} tests: {passed}/{len(js_tests)} eval_ok={eval_ok}")

    z_ok = builds.get("zcc", {}).get("compile_ok") is True
    consensus_ok = False
    if z_ok and all(builds[t]["compile_ok"] for t in toolchains):
        z_t = test_results["zcc"]["tests"]
        g_t = test_results["gcc"]["tests"]
        c_t = test_results["clang"]["tests"]
        consensus_ok = (
            all(z_t[k]["rc"] == g_t[k]["rc"] == c_t[k]["rc"] for k in z_t)
            and test_results["zcc"]["eval_smoke_ok"]
            and all(z_t[k]["status"] == "PASS" for k in z_t)
        )

    report = {
        "schema": "zkaedi.arete.g77_quickjs.v1",
        "gate": "G77",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tarball_sha256": EXPECTED_TAR_SHA256,
        "builds": builds,
        "test_results": test_results,
        "three_way_consensus": consensus_ok,
        "verdict": "PASS" if consensus_ok else "FAIL",
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    log(f"G77_COMPLETE verdict={report['verdict']}")
    return 0 if consensus_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
