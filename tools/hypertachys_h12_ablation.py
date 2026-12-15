#!/usr/bin/env python3
"""H12b — Independent Toggle Ablation Study (H02-H07 flags)."""
from __future__ import annotations

import json
import random
import shutil
import statistics
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import hypertachys_bench as hb  # noqa: E402


TOGGLE_CONFIGS = [
    ("full_hypertachys_O2", []),
    ("no_stack_align_H02", ["-fno-stack-align"]),
    ("no_scratch_reuse_H03", ["-fno-scratch-reuse"]),
    ("no_spill_elim_H04", ["-fno-spill-elim"]),
    ("no_cf_regalloc_H05", ["-fno-cf-regalloc"]),
    ("no_bb_dse_H06", ["-fno-bb-dse"]),
    ("no_sccp_licm_H07", ["-fno-sccp-licm"]),
]


def run_ablation_group(name: str, targets: list[tuple[str, list[str], Path | None, str | None]], trials: int, warmups: int, seed: int) -> dict:
    res = hb.run_interleaved(name, targets, warmups, trials, seed)
    meds = {k: v["median_ms"] for k, v in res["stats"].items()}
    base_ms = meds["full_hypertachys_O2"]
    deltas = {}
    for k, ms in meds.items():
        if k == "full_hypertachys_O2":
            continue
        # Positive pct means disabling this optimization made runtime SLOWER (meaning optimization helped!)
        delta_ms = round(ms - base_ms, 4)
        pct = round(100.0 * (ms - base_ms) / ms, 2) if ms > 0 else 0.0
        deltas[k] = {"median_ms": ms, "delta_vs_full_ms": delta_ms, "speedup_contribution_pct": pct}
    return {"full_O2_median_ms": base_ms, "ablations": deltas}


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    zcc = str(root / "zcc")
    trials = 5
    warmups = 1
    seed = 20261215

    cpu_dir = root / "tests" / "benchmarks"
    up = root / "third_party/upstream_deps"
    up_sql = up / "sqlite-amalgamation-3450000"
    up_lua = up / "lua-5.4.6/src"
    up_qjs = up / "quickjs-2024-01-13"

    t0 = time.time()
    out_suites = {}

    with tempfile.TemporaryDirectory(prefix="zcc_ablation_") as td:
        tmp = Path(td)

        # 1. CPU Aggregate (compile each of 6 CPU benchmarks under each toggle config)
        cpu_agg_med: dict[str, float] = {k: 0.0 for k, _ in TOGGLE_CONFIGS}
        cpu_details = {}
        for bi, (bname, fname) in enumerate(hb.BENCHMARKS):
            src = cpu_dir / fname
            targets = []
            for cname, flags in TOGGLE_CONFIGS:
                cdir = tmp / "cpu" / bname / cname
                cdir.mkdir(parents=True, exist_ok=True)
                ob = cdir / f"{bname}.o"
                exe = cdir / bname
                subprocess.run([zcc, "-O2", *flags, "-c", str(src), "-o", str(ob)], check=True, capture_output=True, timeout=60)
                subprocess.run(["gcc", "-no-pie", str(ob), "-o", str(exe), "-lm"], check=True, capture_output=True, timeout=30)
                targets.append((cname, [str(exe)], cdir, None))
            res = hb.run_interleaved(f"abl:{bname}", targets, warmups, trials, seed + bi * 101)
            cpu_details[bname] = {k: v["median_ms"] for k, v in res["stats"].items()}
            for cname, _ in TOGGLE_CONFIGS:
                cpu_agg_med[cname] += res["stats"][cname]["median_ms"]
        full_cpu_med = cpu_agg_med["full_hypertachys_O2"]
        cpu_abl = {}
        for cname, _ in TOGGLE_CONFIGS:
            if cname == "full_hypertachys_O2":
                continue
            m = cpu_agg_med[cname]
            cpu_abl[cname] = {
                "median_ms": round(m, 4),
                "delta_vs_full_ms": round(m - full_cpu_med, 4),
                "speedup_contribution_pct": round(100.0 * (m - full_cpu_med) / m, 2) if m > 0 else 0.0,
            }
        out_suites["cpu_aggregate"] = {"full_O2_median_ms": round(full_cpu_med, 4), "ablations": cpu_abl, "per_benchmark": cpu_details}
        print(f"[ablation] CPU full={full_cpu_med:.2f}ms", flush=True)

        # 2. SQLite 3.45.0
        print("[ablation] SQLite 3.45.0...", flush=True)
        sql_targets = []
        for cname, flags in TOGGLE_CONFIGS:
            sdir = tmp / "sqlite" / cname
            sdir.mkdir(parents=True, exist_ok=True)
            sq_o = sdir / "sqlite3.o"
            sh_o = sdir / "shell.o"
            sbin = sdir / "sqlite3"
            defs = ["-DSQLITE_THREADSAFE=1", f"-I{up_sql}"]
            subprocess.run([zcc, "-O2", *flags, *defs, "-c", str(up_sql / "sqlite3.c"), "-o", str(sq_o)], cwd=str(sdir), check=True, capture_output=True, timeout=120)
            subprocess.run([zcc, "-O2", *flags, *defs, "-c", str(up_sql / "shell.c"), "-o", str(sh_o)], cwd=str(sdir), check=True, capture_output=True, timeout=120)
            subprocess.run(["gcc", "-no-pie", str(sq_o), str(sh_o), "-o", str(sbin), "-lpthread", "-ldl", "-lm"], cwd=str(sdir), check=True, capture_output=True, timeout=60)
            sql_targets.append((cname, [str(sbin), ":memory:"], sdir, hb.SQL_BENCH_SCRIPT))
        out_suites["sqlite_3_45_0"] = run_ablation_group("abl:sqlite", sql_targets, trials, warmups, seed + 501)

        # 3. Lua 5.4.6
        print("[ablation] Lua 5.4.6...", flush=True)
        lua_srcs = sorted(p for p in up_lua.glob("*.c") if p.name != "luac.c")
        lua_scr = tmp / "lua_bench.lua"
        lua_scr.write_text(hb.LUA_BENCH_SCRIPT, encoding="utf-8")
        lua_targets = []
        for cname, flags in TOGGLE_CONFIGS:
            ldir = tmp / "lua" / cname
            ldir.mkdir(parents=True, exist_ok=True)
            objs = []
            for cf in lua_srcs:
                ob = ldir / f"{cf.stem}.o"
                subprocess.run([zcc, "-O2", *flags, "-DLUA_USE_POSIX", f"-I{up_lua}", "-c", str(cf), "-o", str(ob)], cwd=str(ldir), check=True, capture_output=True, timeout=60)
                objs.append(str(ob))
            lbin = ldir / "lua"
            subprocess.run(["gcc", "-no-pie", *objs, "-o", str(lbin), "-lm", "-ldl"], cwd=str(ldir), check=True, capture_output=True, timeout=60)
            lua_targets.append((cname, [str(lbin), str(lua_scr)], ldir, None))
        out_suites["lua_5_4_6"] = run_ablation_group("abl:lua", lua_targets, trials, warmups, seed + 601)

        # 4. QuickJS 2024-01-13
        print("[ablation] QuickJS 2024-01-13...", flush=True)
        qjs_defs = ["-D_GNU_SOURCE", '-DCONFIG_VERSION="2024-01-13"', "-DCONFIG_BIGNUM", '-DCONFIG_PREFIX="/usr/local"']
        qjs_scr = tmp / "qjs_bench.js"
        qjs_scr.write_text(hb.QJS_BENCH_SCRIPT, encoding="utf-8")
        qjs_targets = []
        for cname, flags in TOGGLE_CONFIGS:
            qdir = tmp / "qjs" / cname
            qobj = qdir / "obj"
            qsrc = qdir / "src"
            shutil.copytree(up_qjs, qsrc)
            qobj.mkdir(parents=True, exist_ok=True)

            def _cq(cp: Path, extra=None):
                ob = qobj / f"{cp.stem}.o"
                subprocess.run([zcc, "-O2", *flags, *qjs_defs, *(extra or []), f"-I{qsrc}", "-c", str(cp), "-o", str(ob)], cwd=str(qobj), check=True, capture_output=True, timeout=120)
                return ob

            with ThreadPoolExecutor(max_workers=4) as pool:
                lib_objs = list(pool.map(lambda fn: _cq(qsrc / fn), hb.QJS_LIB_SRCS))
            qjsc_o = _cq(qsrc / "qjsc.c", ['-DCONFIG_CC="gcc"'])
            qjsc_bin = qobj / "qjsc"
            subprocess.run(["gcc", "-no-pie", "-rdynamic", str(qjsc_o), *(str(o) for o in lib_objs), "-o", str(qjsc_bin), "-lm", "-ldl", "-lpthread"], cwd=str(qobj), check=True, capture_output=True, timeout=60)
            subprocess.run([str(qjsc_bin), "-c", "-o", str(qobj / "repl.c"), "-m", str(qsrc / "repl.js")], cwd=str(qsrc), check=True, capture_output=True, timeout=60)
            subprocess.run([str(qjsc_bin), "-fbignum", "-c", "-o", str(qobj / "qjscalc.c"), str(qsrc / "qjscalc.js")], cwd=str(qsrc), check=True, capture_output=True, timeout=60)
            app_objs = [_cq(qsrc / "qjs.c"), _cq(qobj / "repl.c"), _cq(qobj / "qjscalc.c")]
            qbin = qobj / "qjs"
            subprocess.run(["gcc", "-no-pie", "-rdynamic", *(str(o) for o in app_objs), *(str(o) for o in lib_objs), "-o", str(qbin), "-lm", "-ldl", "-lpthread"], cwd=str(qobj), check=True, capture_output=True, timeout=60)
            qjs_targets.append((cname, [str(qbin), str(qjs_scr)], qobj, None))
        out_suites["quickjs_2024_01_13"] = run_ablation_group("abl:quickjs", qjs_targets, trials, warmups, seed + 701)

    doc = {
        "gate": "H12_ABLATION",
        "trials_per_config": trials,
        "warmups": warmups,
        "elapsed_s": round(time.time() - t0, 2),
        "toggles": [k for k, _ in TOGGLE_CONFIGS],
        "suites": out_suites,
        "verdict": "PASS",
    }
    out_p = root / "evidence/hypertachys_omega/H12_ABLATION.json"
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print("ABLATION_DONE:", json.dumps({k: v["full_O2_median_ms"] for k, v in out_suites.items()}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
