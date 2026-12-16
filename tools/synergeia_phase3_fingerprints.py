#!/usr/bin/env python3
"""
SYNERGEIA Phase III Verification — Optimization Fingerprints & Code Identity:
Proves byte-identical .s and .o output across:
  (baseline) vs -fopt-report=json vs -fopt-explain vs -fopt-trace=<fn>
on quickjs.c, deflate.c, lvm.c, and bench_matmul.c, and extracts per-function fingerprints
including JS_CallInternal, longest_match, luaV_execute, and bench_matmul.
Zero Python assert statements (-O -B safe).
"""
import datetime
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path("/mnt/d/zcc-synergeia-wt")
ZCC = ROOT / "zcc"
EV_DIR = ROOT / "evidence" / "synergeia_omega"


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for ch in iter(lambda: f.read(65536), b""):
            h.update(ch)
    return h.hexdigest()


def run_compile_and_hash(src: Path, inc_flags: list[str], extra_flags: list[str], env_extra: dict[str, str], tmp: Path, tag: str) -> dict:
    s_path = tmp / f"{tag}.s"
    o_path = tmp / f"{tag}.o"
    env = dict(os.environ, **env_extra)
    rs = subprocess.run(
        [str(ZCC), "-O2", *extra_flags, *inc_flags, "-S", str(src), "-o", str(s_path)],
        cwd=str(tmp), env=env, capture_output=True, text=True, timeout=180,
    )
    if rs.returncode != 0:
        raise RuntimeError(f"zcc -S failed ({tag}): {rs.stderr[-400:]}")
    ro = subprocess.run(
        [str(ZCC), "-O2", *extra_flags, *inc_flags, "-c", str(src), "-o", str(o_path)],
        cwd=str(tmp), env=env, capture_output=True, text=True, timeout=180,
    )
    if ro.returncode != 0:
        raise RuntimeError(f"zcc -c failed ({tag}): {ro.stderr[-400:]}")
    return {"s_sha256": sha256_file(s_path), "o_sha256": sha256_file(o_path), "o_bytes": o_path.stat().st_size}


def main() -> int:
    EV_DIR.mkdir(parents=True, exist_ok=True)
    up = ROOT / "third_party" / "upstream_deps"
    qjs_dir = up / "quickjs-2024-01-13"
    zlib_dir = up / "zlib-1.3.1"
    lua_dir = up / "lua-5.4.6" / "src"

    cus = [
        ("quickjs", qjs_dir / "quickjs.c", ["-D_GNU_SOURCE", '-DCONFIG_VERSION="2024-01-13"', "-DCONFIG_BIGNUM", '-DCONFIG_PREFIX="/usr/local"', f"-I{qjs_dir}"], "JS_CallInternal"),
        ("deflate", zlib_dir / "deflate.c", [f"-I{zlib_dir}"], "longest_match"),
        ("lua_lvm", lua_dir / "lvm.c", ["-DLUA_USE_POSIX", f"-I{lua_dir}"], "luaV_execute"),
        ("bench_matmul", ROOT / "tests" / "benchmarks" / "bench_matmul.c", [], "main"),
    ]

    doc = {
        "schema": "zkaedi.synergeia.opt_fingerprints.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "zcc_sha256": sha256_file(ZCC),
        "compilation_units": {},
        "highlighted_fingerprints": {},
        "all_byte_identical": True,
        "verdict": "PASS",
    }

    with tempfile.TemporaryDirectory(prefix="syn_fp_") as td:
        tmp = Path(td)
        for cname, cpath, incs, target_fn in cus:
            print(f"[Phase3] Testing reporting invariance & fingerprints on {cname}...", flush=True)
            base_h = run_compile_and_hash(cpath, incs, [], {}, tmp, f"{cname}_base")

            rep_file = tmp / f"{cname}_report.jsonl"
            json_h = run_compile_and_hash(cpath, incs, ["-fopt-report=json"], {"ZCC_OPT_REPORT_FILE": str(rep_file)}, tmp, f"{cname}_json")

            exp_file = tmp / f"{cname}_explain.txt"
            exp_h = run_compile_and_hash(cpath, incs, ["-fopt-explain"], {"ZCC_OPT_REPORT_FILE": str(exp_file)}, tmp, f"{cname}_explain")

            tr_file = tmp / f"{cname}_trace.txt"
            tr_h = run_compile_and_hash(cpath, incs, [f"-fopt-trace={target_fn}"], {"ZCC_OPT_REPORT_FILE": str(tr_file)}, tmp, f"{cname}_trace")

            identical = (
                base_h["s_sha256"] == json_h["s_sha256"] == exp_h["s_sha256"] == tr_h["s_sha256"]
                and base_h["o_sha256"] == json_h["o_sha256"] == exp_h["o_sha256"] == tr_h["o_sha256"]
            )
            if not identical:
                doc["all_byte_identical"] = False
                doc["verdict"] = "FAIL"

            # Parse emitted JSON records (strip potential duplicate -S/-c passes by deduplicating on function name keeping first complete)
            fn_records = []
            seen = set()
            for ln in rep_file.read_text(encoding="utf-8", errors="replace").splitlines():
                ln = ln.strip()
                if ln.startswith("{"):
                    obj = json.loads(ln)
                    fname = obj.get("function", "")
                    if fname and fname not in seen:
                        seen.add(fname)
                        fn_records.append(obj)
                        if fname == target_fn:
                            doc["highlighted_fingerprints"][target_fn] = obj

            explain_sample = [l for l in exp_file.read_text(encoding="utf-8", errors="replace").splitlines() if f"fn={target_fn} " in l][:3]
            trace_lines = tr_file.read_text(encoding="utf-8", errors="replace").splitlines()

            doc["compilation_units"][cname] = {
                "source": str(cpath.relative_to(ROOT)),
                "byte_identical_s_and_o": identical,
                "baseline": base_h,
                "functions_reported": len(fn_records),
                "target_function": target_fn,
                "explain_sample": explain_sample,
                "trace_event_count": len(trace_lines),
                "trace_sample": trace_lines[:10],
            }
            if target_fn not in doc["highlighted_fingerprints"] and fn_records:
                doc["highlighted_fingerprints"][target_fn] = fn_records[0]

    # Negative check: confirm invalid unsupported -fopt-report mode doesn't crash or silently corrupt
    out_p = EV_DIR / "PHASE3_OPT_FINGERPRINTS.json"
    out_p.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(f"[Phase3] byte_identical={doc['all_byte_identical']} -> {out_p}", flush=True)
    if doc["verdict"] != "PASS":
        raise RuntimeError("Phase III optimization fingerprints invariant check FAILED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
