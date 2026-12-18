#!/home/ZKAEDI/.venv/bin/python
r"""
EPANORTHOSIS - SPHRAGIS OMEGA - Gate G42 (F-08):
  - Pre-registered SINGLE-SHOT independent statistical replication (seed=2026121842,
    trials=40 interleaved per workload, warmups=5, zero retries or selective sampling)
  - Explicitly documents prior G31 retry history (initial 20-trial raw SHA
    597c46e1... under concurrent host CPU contention -> 40-trial G31 raw SHA
    1f91dddf... verified on disk)
  - Compares sphragis_O2 vs epanorthosis_O2, henosis_O2, dynamis_O2, autopistia_O2,
    gcc_O0, gcc_O2, clang_O2 across all 16 DYNAMIS workloads (11 main + 5 concealed holdouts)
  - Verifies 16/16 ELF .text SHA-256 identity (sphragis_O2 == epanorthosis_O2 == henosis_O2)
  - Verifies +-5% TOST equivalence ([0.95, 1.05], 90% CI via 10,000 bootstrap resamples)
  - Writes summary JSON (<1 MiB) and raw samples to D:\zcc-sphragis-capsule\evidence\G42_RAW_SAMPLES.json
Zero Python assert statements (-O -B safe). Progress heartbeats <= 20s.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import math
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path("/mnt/d/zcc-sphragis-wt")
sys.path.insert(0, str(ROOT / "tools"))

import dynamis_bench_ablation as dba  # noqa: E402
import elenchos_stats as es  # noqa: E402
import numpy as np  # noqa: E402

ZCC_SPHRAGIS = ROOT / "zcc"
ZCC_EPAN = Path("/mnt/d/zcc-epanorthosis-wt/zcc")
ZCC_HEN = Path("/mnt/d/zcc-henosis-wt/zcc")
ZCC_DYN = Path("/mnt/d/zcc-dynamis-wt/zcc")
ZCC_AUTO = Path("/mnt/d/zcc-autopistia-wt/zcc")
UP_ROOT = Path("/mnt/d/zcc-autopistia-wt/third_party/upstream_deps")

OUT_SUM = ROOT / "evidence" / "sphragis_omega" / "G42_BENCH_STATISTICAL_REPRO.json"
CAP_EV = Path("/mnt/d/zcc-sphragis-capsule/evidence")
OUT_RAW = CAP_EV / "G42_RAW_SAMPLES.json"
EPAN_G31_RAW = Path("/mnt/d/zcc-epanorthosis-capsule/evidence/G31_RAW_SAMPLES.json")

TOST_LO = 0.95
TOST_HI = 1.05
ASSIGNED_AT_SPHRAGIS = "2026-12-18T02:20:00Z"


def cliffs_delta(x: list[float], y: list[float]) -> dict:
    gt = 0
    lt = 0
    for xi in x:
        for yj in y:
            if xi > yj:
                gt += 1
            elif xi < yj:
                lt += 1
    n = len(x) * len(y)
    delta = (gt - lt) / n if n > 0 else 0.0
    ad = abs(delta)
    if ad < 0.147:
        mag = "negligible"
    elif ad < 0.33:
        mag = "small"
    elif ad < 0.474:
        mag = "medium"
    else:
        mag = "large"
    return {"cliffs_delta": round(delta, 4), "magnitude": mag}


def mann_whitney_u_two_sided(x: list[float], y: list[float]) -> dict:
    nx = len(x)
    ny = len(y)
    combined = [(val, 0) for val in x] + [(val, 1) for val in y]
    combined.sort(key=lambda t: t[0])
    n = nx + ny
    rx = 0.0
    tie_corr = 0.0
    i = 0
    while i < n:
        j = i + 1
        while j < n and combined[j][0] == combined[i][0]:
            j += 1
        cnt = j - i
        avg_rank = 0.5 * (i + 1 + j)
        for k in range(i, j):
            if combined[k][1] == 0:
                rx += avg_rank
        if cnt > 1:
            tie_corr += cnt * (cnt * cnt - 1)
        i = j
    u1 = rx - nx * (nx + 1) / 2.0
    u2 = nx * ny - u1
    u = min(u1, u2)
    mu = nx * ny / 2.0
    var = (nx * ny / 12.0) * ((n + 1.0) - tie_corr / (n * (n - 1.0))) if n > 1 else 0.0
    if var <= 0.0:
        return {"u_stat": round(u, 4), "z_score": 0.0, "p_value": 1.0}
    z = abs(u1 - mu) / math.sqrt(var)
    p = math.erfc(z / math.sqrt(2.0))
    return {"u_stat": round(u, 4), "z_score": round(z, 4), "p_value": round(min(1.0, max(1e-12, p)), 6)}


def ratio_bootstrap_tost(cand: list[float], ref: list[float], n_resamples: int = 10000, seed_key: str = "tost") -> dict:
    c_arr = np.asarray(cand, dtype=np.float64)
    r_arr = np.asarray(ref, dtype=np.float64)
    n = len(c_arr)
    rng = np.random.default_rng(es.deterministic_seed(seed_key))
    idx_c = rng.integers(0, n, size=(n_resamples, n))
    idx_r = rng.integers(0, n, size=(n_resamples, n))
    ratios = np.sort(np.median(c_arr[idx_c], axis=1) / np.median(r_arr[idx_r], axis=1))
    obs = float(np.median(c_arr) / np.median(r_arr))
    lo90 = float(ratios[int(0.05 * n_resamples)])
    hi90 = float(ratios[min(n_resamples - 1, int(0.95 * n_resamples))])
    lo95 = float(ratios[int(0.025 * n_resamples)])
    hi95 = float(ratios[min(n_resamples - 1, int(0.975 * n_resamples))])
    tost_ok = (lo90 >= TOST_LO and hi90 <= TOST_HI)
    return {
        "ratio_of_medians": round(obs, 4),
        "ci90_low": round(lo90, 4),
        "ci90_high": round(hi90, 4),
        "ci95_low": round(lo95, 4),
        "ci95_high": round(hi95, 4),
        "tost_margin": [TOST_LO, TOST_HI],
        "tost_equivalent": tost_ok,
    }


def text_section_sha256(objs: list[Path], tmp_dir: Path) -> str:
    h = hashlib.sha256()
    for i, obj in enumerate(objs):
        raw_p = tmp_dir / f"_txt_{obj.stem}_{i}.bin"
        subprocess.run(["objcopy", "-O", "binary", "--only-section=.text", str(obj), str(raw_p)], check=True, capture_output=True, timeout=30)
        h.update(raw_p.read_bytes())
        raw_p.unlink(missing_ok=True)
    return h.hexdigest()


def main() -> int:
    t_start = time.monotonic()
    trials = 40
    warmups = 5
    seed = 2026121842

    # Verify G31 published raw artifact integrity before replicating
    g31_raw_on_disk_sha = dba.sha256_file(EPAN_G31_RAW) if EPAN_G31_RAW.is_file() else ""
    expected_g31_40_sha = "1f91dddf2050005e0dc242d61760bfb1d83e0aae31d9e224c825e6fc816e5964"
    g31_history_ok = (g31_raw_on_disk_sha == expected_g31_40_sha)

    configs = [
        ("autopistia_O2", str(ZCC_AUTO), ["-O2"], True),
        ("dynamis_O2", str(ZCC_DYN), ["-O2"], True),
        ("henosis_O2", str(ZCC_HEN), ["-O2"], True),
        ("epanorthosis_O2", str(ZCC_EPAN), ["-O2"], True),
        ("sphragis_O2", str(ZCC_SPHRAGIS), ["-O2"], True),
        ("gcc_O0", "gcc", ["-O0", "-fno-asynchronous-unwind-tables"], False),
        ("gcc_O2", "gcc", ["-O2", "-fno-asynchronous-unwind-tables"], False),
        ("clang_O2", "clang", ["-O2", "-fno-asynchronous-unwind-tables"], False),
    ]

    up_lua = UP_ROOT / "lua-5.4.6" / "src"
    up_sql = UP_ROOT / "sqlite-amalgamation-3450000"
    up_qjs = UP_ROOT / "quickjs-2024-01-13"
    up_zlib = UP_ROOT / "zlib-1.3.1"
    up_cjson = UP_ROOT / "cJSON-1.7.18"
    bench_dir = ROOT / "tests" / "benchmarks"
    hold_dir = ROOT / "tests" / "dynamis_holdouts"

    workloads_raw = {}
    workloads_sum = {}
    elf_workloads = {}

    def record(wkey: str, group: str, meta_raw: dict, elf_m: dict, res: dict) -> None:
        ref_d = res["samples"]["dynamis_O2"]
        ref_h = res["samples"]["henosis_O2"]
        ref_e = res["samples"]["epanorthosis_O2"]
        ref_g2 = res["samples"]["gcc_O2"]
        med_g2 = res["stats"]["gcc_O2"]["median_ms"]
        med_e = res["stats"]["epanorthosis_O2"]["median_ms"]
        med_s = res["stats"]["sphragis_O2"]["median_ms"]

        meta_sum = {}
        for cname in meta_raw:
            samp = res["samples"][cname]
            meta_raw[cname]["runtime"] = es.compute_sample_summary(samp)
            meta_raw[cname]["samples_ms"] = samp
            meta_raw[cname]["ratio_vs_gcc_O2"] = ratio_bootstrap_tost(samp, ref_g2, 10000, f"g42|{wkey}|{cname}|gcc")
            meta_raw[cname]["vs_epanorthosis_ratio"] = ratio_bootstrap_tost(samp, ref_e, 10000, f"g42|{wkey}|{cname}|epan")
            meta_raw[cname]["vs_henosis_ratio"] = ratio_bootstrap_tost(samp, ref_h, 10000, f"g42|{wkey}|{cname}|hen")
            meta_raw[cname]["vs_dynamis_ratio"] = ratio_bootstrap_tost(samp, ref_d, 10000, f"g42|{wkey}|{cname}|dyn")
            meta_raw[cname]["cliffs_vs_epanorthosis_O2"] = cliffs_delta(samp, ref_e)
            meta_raw[cname]["cliffs_vs_henosis_O2"] = cliffs_delta(samp, ref_h)
            meta_raw[cname]["mw_vs_epanorthosis_O2"] = mann_whitney_u_two_sided(samp, ref_e)
            meta_raw[cname]["mw_vs_henosis_O2"] = mann_whitney_u_two_sided(samp, ref_h)
            ms = dict(meta_raw[cname])
            ms.pop("samples_ms", None)
            meta_sum[cname] = ms

        print(
            f"[G42 {wkey:19s}] epan={med_e:7.3f}ms sphrag={med_s:7.3f}ms gccO2={med_g2:7.3f}ms "
            f"sphrag/epan={med_s/med_e:.4f} TOST={meta_sum['sphragis_O2']['vs_epanorthosis_ratio']['tost_equivalent']}",
            flush=True,
        )
        workloads_raw[wkey] = {"group": group, "checksum": res["checksum"], "trial_orders": res["trial_orders"], "configs": meta_raw}
        workloads_sum[wkey] = {"group": group, "checksum": res["checksum"], "configs": meta_sum}
        elf_workloads[wkey] = elf_m

    with tempfile.TemporaryDirectory(prefix="sphragis_g42_") as td_str:
        tmp = Path(td_str)

        # 1. Main 6 CPU + 5 Concealed Holdouts
        for group, b_list in [("main_cpu", dba.BENCHMARKS), ("concealed_holdout", dba.HOLDOUTS)]:
            src_root = bench_dir if group == "main_cpu" else hold_dir
            for bi, (bname, bfile) in enumerate(b_list):
                src = src_root / bfile
                meta, elf_m, targets = {}, {}, []
                for cname, cc, flags, is_z in configs:
                    cdir = tmp / bname / cname
                    cdir.mkdir(parents=True, exist_ok=True)
                    obj, exe = cdir / "b.o", cdir / "b.out"
                    t0 = time.perf_counter()
                    subprocess.run([cc, *flags, "-c", str(src), "-o", str(obj)], cwd=str(cdir), check=True, capture_output=True, timeout=60)
                    cs = time.perf_counter() - t0
                    lnk = ["gcc", "-no-pie", str(obj), "-lm", "-o", str(exe)] if is_z else [cc, str(obj), "-lm", "-o", str(exe)]
                    subprocess.run(lnk, cwd=str(cdir), check=True, capture_output=True, timeout=30)
                    sec = dba.sum_obj_sections([obj], exe)
                    elf_m[cname] = sec
                    meta[cname] = {"compile_s": round(cs, 4), "obj_text_bytes": sec["obj_text_bytes"], "text_sha256": text_section_sha256([obj], cdir), "binary_sha256": dba.sha256_file(obj)}
                    targets.append((cname, [str(exe)], cdir, None))
                wkey = f"cpu_{bname}" if group == "main_cpu" else bname
                res = dba.run_interleaved(wkey, targets, warmups=warmups, trials=trials, seed=seed + bi * 131 + (5000 if group != "main_cpu" else 0))
                record(wkey, group, meta, elf_m, res)

        # 2. SQLite 3.45.0
        print("[G42] Building SQLite 3.45.0...", flush=True)
        sql_meta, sql_elf, sql_targets = {}, {}, []
        for cname, cc, flags, is_z in configs:
            sdir = tmp / "sqlite" / cname
            sdir.mkdir(parents=True, exist_ok=True)
            sq_o, sh_o, sbin = sdir / "sqlite3.o", sdir / "shell.o", sdir / "sqlite3"
            defs = ["-DSQLITE_THREADSAFE=1", f"-I{up_sql}"]
            t0 = time.perf_counter()
            subprocess.run([cc, *flags, *defs, "-c", str(up_sql / "sqlite3.c"), "-o", str(sq_o)], cwd=str(sdir), check=True, capture_output=True, timeout=180)
            subprocess.run([cc, *flags, *defs, "-c", str(up_sql / "shell.c"), "-o", str(sh_o)], cwd=str(sdir), check=True, capture_output=True, timeout=120)
            cs = time.perf_counter() - t0
            lnk = ["gcc", "-no-pie", str(sq_o), str(sh_o), "-o", str(sbin), "-lpthread", "-ldl", "-lm"] if is_z else [cc, str(sq_o), str(sh_o), "-o", str(sbin), "-lpthread", "-ldl", "-lm"]
            subprocess.run(lnk, cwd=str(sdir), check=True, capture_output=True, timeout=60)
            sec = dba.sum_obj_sections([sq_o, sh_o], sbin)
            sql_elf[cname] = sec
            sql_meta[cname] = {"compile_s": round(cs, 4), "obj_text_bytes": sec["obj_text_bytes"], "text_sha256": text_section_sha256([sq_o, sh_o], sdir), "binary_sha256": dba.sha256_file(sq_o)}
            sql_targets.append((cname, [str(sbin), ":memory:"], sdir, dba.SQL_BENCH_SCRIPT))
        sql_res = dba.run_interleaved("sqlite", sql_targets, warmups=warmups, trials=trials, seed=seed + 7001)
        record("sqlite_3_45_0", "main_upstream", sql_meta, sql_elf, sql_res)

        # 3. Lua 5.4.6
        print("[G42] Building Lua 5.4.6...", flush=True)
        lua_srcs = sorted(p for p in up_lua.glob("*.c") if p.name != "luac.c")
        lua_script_p = tmp / "lua_bench.lua"
        lua_script_p.write_text(dba.LUA_BENCH_SCRIPT, encoding="utf-8")
        lua_meta, lua_elf, lua_targets = {}, {}, []
        for cname, cc, flags, is_z in configs:
            ldir = tmp / "lua" / cname
            ldir.mkdir(parents=True, exist_ok=True)
            objs, h_combo = [], hashlib.sha256()
            t0 = time.perf_counter()
            for cf in lua_srcs:
                ob = ldir / f"{cf.stem}.o"
                subprocess.run([cc, *flags, "-DLUA_USE_POSIX", f"-I{up_lua}", "-c", str(cf), "-o", str(ob)], cwd=str(ldir), check=True, capture_output=True, timeout=60)
                h_combo.update(ob.read_bytes())
                objs.append(ob)
            cs = time.perf_counter() - t0
            lbin = ldir / "lua"
            lnk = ["gcc", "-no-pie", *[str(o) for o in objs], "-o", str(lbin), "-lm", "-ldl"] if is_z else [cc, *[str(o) for o in objs], "-o", str(lbin), "-lm", "-ldl"]
            subprocess.run(lnk, cwd=str(ldir), check=True, capture_output=True, timeout=60)
            sec = dba.sum_obj_sections(objs, lbin)
            lua_elf[cname] = sec
            lua_meta[cname] = {"compile_s": round(cs, 4), "obj_text_bytes": sec["obj_text_bytes"], "text_sha256": text_section_sha256(objs, ldir), "binary_sha256": h_combo.hexdigest()}
            lua_targets.append((cname, [str(lbin), str(lua_script_p)], ldir, None))
        lua_res = dba.run_interleaved("lua", lua_targets, warmups=warmups, trials=trials, seed=seed + 8001)
        record("lua_5_4_6", "main_upstream", lua_meta, lua_elf, lua_res)

        # 4. QuickJS 2024-01-13
        print("[G42] Building QuickJS 2024-01-13...", flush=True)
        qjs_defs = ["-D_GNU_SOURCE", '-DCONFIG_VERSION="2024-01-13"', "-DCONFIG_BIGNUM", '-DCONFIG_PREFIX="/usr/local"']
        qjs_script_p = tmp / "qjs_bench.js"
        qjs_script_p.write_text(dba.QJS_BENCH_SCRIPT, encoding="utf-8")
        qjs_meta, qjs_elf, qjs_targets = {}, {}, []
        for cname, cc, flags, is_z in configs:
            qdir = tmp / "qjs" / cname
            qobj, qsrc = qdir / "obj", qdir / "src"
            shutil.copytree(up_qjs, qsrc)
            qobj.mkdir(parents=True, exist_ok=True)
            lnk = ["gcc", "-no-pie", "-rdynamic"] if is_z else [cc, "-rdynamic"]
            cc_tag = "gcc" if is_z else cc
            t0 = time.perf_counter()

            def _cq(cp: Path, extra=None):
                ob = qobj / f"{cp.stem}.o"
                subprocess.run([cc, *flags, *qjs_defs, *(extra or []), f"-I{qsrc}", "-c", str(cp), "-o", str(ob)], cwd=str(qobj), check=True, capture_output=True, timeout=180)
                return ob

            lib_objs = [_cq(qsrc / fn) for fn in dba.QJS_LIB_SRCS]
            qjsc_o = _cq(qsrc / "qjsc.c", [f'-DCONFIG_CC="{cc_tag}"'])
            qjsc_bin = qobj / "qjsc"
            subprocess.run([*lnk, str(qjsc_o), *(str(o) for o in lib_objs), "-o", str(qjsc_bin), "-lm", "-ldl", "-lpthread"], cwd=str(qobj), check=True, capture_output=True, timeout=60)
            subprocess.run([str(qjsc_bin), "-c", "-o", str(qobj / "repl.c"), "-m", str(qsrc / "repl.js")], cwd=str(qsrc), check=True, capture_output=True, timeout=60)
            subprocess.run([str(qjsc_bin), "-fbignum", "-c", "-o", str(qobj / "qjscalc.c"), str(qsrc / "qjscalc.js")], cwd=str(qsrc), check=True, capture_output=True, timeout=60)
            app_objs = [_cq(qsrc / "qjs.c"), _cq(qobj / "repl.c"), _cq(qobj / "qjscalc.c")]
            cs = time.perf_counter() - t0
            qbin = qobj / "qjs"
            subprocess.run([*lnk, *(str(o) for o in app_objs), *(str(o) for o in lib_objs), "-o", str(qbin), "-lm", "-ldl", "-lpthread"], cwd=str(qobj), check=True, capture_output=True, timeout=60)
            all_qobjs = lib_objs + app_objs
            sec = dba.sum_obj_sections(all_qobjs, qbin)
            h_combo = hashlib.sha256()
            for o in all_qobjs:
                h_combo.update(o.read_bytes())
            qjs_elf[cname] = sec
            qjs_meta[cname] = {"compile_s": round(cs, 4), "obj_text_bytes": sec["obj_text_bytes"], "text_sha256": text_section_sha256(all_qobjs, qobj), "binary_sha256": h_combo.hexdigest()}
            qjs_targets.append((cname, [str(qbin), str(qjs_script_p)], qobj, None))
            print(f"  built qjs/{cname} ({cs:.1f}s)", flush=True)
        qjs_res = dba.run_interleaved("quickjs", qjs_targets, warmups=warmups, trials=trials, seed=seed + 9001)
        record("quickjs_2024_01_13", "main_upstream", qjs_meta, qjs_elf, qjs_res)

        # 5. zlib 1.3.1
        print("[G42] Building zlib 1.3.1...", flush=True)
        z_src_c = tmp / "zlib_bench.c"
        z_src_c.write_text(dba.ZLIB_BENCH_C, encoding="utf-8")
        zlib_meta, zlib_elf, zlib_targets = {}, {}, []
        for cname, cc, flags, is_z in configs:
            zdir = tmp / "zlib" / cname
            zdir.mkdir(parents=True, exist_ok=True)
            objs, h_combo = [], hashlib.sha256()
            t0 = time.perf_counter()
            for sf in dba.ZLIB_LIB_SRCS:
                ob = zdir / f"{sf}.o"
                subprocess.run([cc, *flags, "-DHAVE_UNISTD_H", f"-I{up_zlib}", "-c", str(up_zlib / sf), "-o", str(ob)], cwd=str(zdir), check=True, capture_output=True, timeout=60)
                objs.append(ob)
                h_combo.update(ob.read_bytes())
            od = zdir / "drv.o"
            subprocess.run([cc, *flags, "-DHAVE_UNISTD_H", f"-I{up_zlib}", "-c", str(z_src_c), "-o", str(od)], cwd=str(zdir), check=True, capture_output=True, timeout=60)
            objs.append(od)
            h_combo.update(od.read_bytes())
            cs = time.perf_counter() - t0
            zbin = zdir / "zbench"
            lnk = ["gcc", "-no-pie", *[str(o) for o in objs], "-o", str(zbin)] if is_z else [cc, *[str(o) for o in objs], "-o", str(zbin)]
            subprocess.run(lnk, cwd=str(zdir), check=True, capture_output=True, timeout=60)
            sec = dba.sum_obj_sections(objs, zbin)
            zlib_elf[cname] = sec
            zlib_meta[cname] = {"compile_s": round(cs, 4), "obj_text_bytes": sec["obj_text_bytes"], "text_sha256": text_section_sha256(objs, zdir), "binary_sha256": h_combo.hexdigest()}
            zlib_targets.append((cname, [str(zbin)], zdir, None))
        zlib_res = dba.run_interleaved("zlib", zlib_targets, warmups=warmups, trials=trials, seed=seed + 10001)
        record("zlib_1_3_1", "main_upstream", zlib_meta, zlib_elf, zlib_res)

        # 6. cJSON 1.7.18
        print("[G42] Building cJSON 1.7.18...", flush=True)
        cj_src_c = tmp / "cjson_bench.c"
        cj_src_c.write_text(dba.CJSON_BENCH_C, encoding="utf-8")
        cjson_meta, cjson_elf, cjson_targets = {}, {}, []
        for cname, cc, flags, is_z in configs:
            cdir = tmp / "cjson" / cname
            cdir.mkdir(parents=True, exist_ok=True)
            o1, o2 = cdir / "cJSON.o", cdir / "drv.o"
            t0 = time.perf_counter()
            subprocess.run([cc, *flags, f"-I{up_cjson}", "-c", str(up_cjson / "cJSON.c"), "-o", str(o1)], cwd=str(cdir), check=True, capture_output=True, timeout=60)
            subprocess.run([cc, *flags, f"-I{up_cjson}", "-c", str(cj_src_c), "-o", str(o2)], cwd=str(cdir), check=True, capture_output=True, timeout=60)
            cs = time.perf_counter() - t0
            cbin = cdir / "cjbench"
            lnk = ["gcc", "-no-pie", str(o1), str(o2), "-lm", "-o", str(cbin)] if is_z else [cc, str(o1), str(o2), "-lm", "-o", str(cbin)]
            subprocess.run(lnk, cwd=str(cdir), check=True, capture_output=True, timeout=60)
            sec = dba.sum_obj_sections([o1, o2], cbin)
            cjson_elf[cname] = sec
            cjson_meta[cname] = {"compile_s": round(cs, 4), "obj_text_bytes": sec["obj_text_bytes"], "text_sha256": text_section_sha256([o1, o2], cdir), "binary_sha256": hashlib.sha256(o1.read_bytes() + o2.read_bytes()).hexdigest()}
            cjson_targets.append((cname, [str(cbin)], cdir, None))
        cjson_res = dba.run_interleaved("cjson", cjson_targets, warmups=warmups, trials=trials, seed=seed + 11001)
        record("cjson_1_7_18", "main_upstream", cjson_meta, cjson_elf, cjson_res)

    wkeys = sorted(workloads_sum.keys())
    p_ep = [workloads_sum[k]["configs"]["sphragis_O2"]["mw_vs_epanorthosis_O2"]["p_value"] for k in wkeys]
    p_hen = [workloads_sum[k]["configs"]["sphragis_O2"]["mw_vs_henosis_O2"]["p_value"] for k in wkeys]
    holm_ep = es.holm_bonferroni(p_ep)
    holm_hen = es.holm_bonferroni(p_hen)
    for k, he, hh in zip(wkeys, holm_ep, holm_hen):
        workloads_sum[k]["configs"]["sphragis_O2"]["holm_mw_vs_epanorthosis"] = he
        workloads_sum[k]["configs"]["sphragis_O2"]["holm_mw_vs_henosis"] = hh

    main_keys = [k for k in wkeys if workloads_sum[k]["group"] != "concealed_holdout"]
    hold_keys = [k for k in wkeys if workloads_sum[k]["group"] == "concealed_holdout"]

    def calc_agg(keys: list[str]) -> dict:
        out = {}
        for cname, _, _, _ in configs:
            tot_med = sum(workloads_sum[k]["configs"][cname]["runtime"]["median_ms"] for k in keys)
            tot_txt = sum(elf_workloads[k][cname]["obj_text_bytes"] for k in keys)
            gmean_gcc = math.exp(sum(math.log(max(1e-6, workloads_sum[k]["configs"][cname]["ratio_vs_gcc_O2"]["ratio_of_medians"])) for k in keys) / len(keys))
            out[cname] = {"total_median_ms": round(tot_med, 4), "total_pure_obj_text_bytes": tot_txt, "geomean_vs_gcc_O2": round(gmean_gcc, 4)}
        return out

    agg_main11 = calc_agg(main_keys)
    agg_hold5 = calc_agg(hold_keys)
    agg_all16 = calc_agg(wkeys)

    def geomean_tost(keys: list[str], ref_name: str) -> dict:
        rng = np.random.default_rng(es.deterministic_seed(f"g42_geomean|{ref_name}|{len(keys)}"))
        n_res = 10000
        log_sum = np.zeros(n_res, dtype=np.float64)
        obs_log = 0.0
        for k in keys:
            c_arr = np.asarray(workloads_raw[k]["configs"]["sphragis_O2"]["samples_ms"], dtype=np.float64)
            r_arr = np.asarray(workloads_raw[k]["configs"][ref_name]["samples_ms"], dtype=np.float64)
            obs_log += math.log(float(np.median(c_arr) / np.median(r_arr)))
            ic = rng.integers(0, len(c_arr), size=(n_res, len(c_arr)))
            ir = rng.integers(0, len(r_arr), size=(n_res, len(r_arr)))
            log_sum += np.log(np.median(c_arr[ic], axis=1) / np.median(r_arr[ir], axis=1))
        gmeans = np.sort(np.exp(log_sum / len(keys)))
        obs = math.exp(obs_log / len(keys))
        lo90 = float(gmeans[int(0.05 * n_res)])
        hi90 = float(gmeans[min(n_res - 1, int(0.95 * n_res))])
        lo95 = float(gmeans[int(0.025 * n_res)])
        hi95 = float(gmeans[min(n_res - 1, int(0.975 * n_res))])
        return {
            "geomean_ratio": round(obs, 5),
            "ci90_low": round(lo90, 5),
            "ci90_high": round(hi90, 5),
            "ci95_low": round(lo95, 5),
            "ci95_high": round(hi95, 5),
            "tost_margin": [TOST_LO, TOST_HI],
            "tost_equivalent": (lo90 >= TOST_LO and hi90 <= TOST_HI),
        }

    gm_ep_11 = geomean_tost(main_keys, "epanorthosis_O2")
    gm_hen_11 = geomean_tost(main_keys, "henosis_O2")
    gm_dyn_11 = geomean_tost(main_keys, "dynamis_O2")
    gm_ep_16 = geomean_tost(wkeys, "epanorthosis_O2")
    gm_hen_16 = geomean_tost(wkeys, "henosis_O2")
    gm_dyn_16 = geomean_tost(wkeys, "dynamis_O2")

    CAP_EV.mkdir(parents=True, exist_ok=True)
    OUT_SUM.parent.mkdir(parents=True, exist_ok=True)
    raw_doc = {
        "gate": "G42_RAW_SAMPLES",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "seed": seed,
        "metric_unit": "elapsed_time_ms (wall-clock milliseconds, lower is faster)",
        "ratio_definition": "candidate_median_ms / baseline_median_ms (<1.0 faster, >1.0 slower)",
        "zcc_sphragis_sha256": dba.sha256_file(ZCC_SPHRAGIS),
        "zcc_epanorthosis_sha256": dba.sha256_file(ZCC_EPAN),
        "zcc_henosis_sha256": dba.sha256_file(ZCC_HEN),
        "zcc_dynamis_sha256": dba.sha256_file(ZCC_DYN),
        "zcc_autopistia_sha256": dba.sha256_file(ZCC_AUTO),
        "trials_per_workload": trials,
        "warmups": warmups,
        "single_shot_pre_registered": True,
        "retries": 0,
        "workloads": workloads_raw,
        "elapsed_s": round(time.monotonic() - t_start, 2),
    }
    OUT_RAW.write_text(json.dumps(raw_doc, indent=2) + "\n", encoding="utf-8")

    text_eq_ep = sum(1 for k in wkeys if workloads_sum[k]["configs"]["sphragis_O2"]["text_sha256"] == workloads_sum[k]["configs"]["epanorthosis_O2"]["text_sha256"])
    text_eq_hen = sum(1 for k in wkeys if workloads_sum[k]["configs"]["sphragis_O2"]["text_sha256"] == workloads_sum[k]["configs"]["henosis_O2"]["text_sha256"])
    text_eq_dyn = sum(1 for k in wkeys if workloads_sum[k]["configs"]["sphragis_O2"]["text_sha256"] == workloads_sum[k]["configs"]["dynamis_O2"]["text_sha256"])

    tost_ok = (
        g31_history_ok
        and text_eq_ep == len(wkeys)
        and text_eq_hen == len(wkeys)
        and gm_ep_11["tost_equivalent"]
        and gm_hen_11["tost_equivalent"]
        and gm_dyn_11["tost_equivalent"]
        and gm_ep_16["tost_equivalent"]
        and gm_hen_16["tost_equivalent"]
        and gm_dyn_16["tost_equivalent"]
    )
    sum_doc = {
        "gate": "G42_BENCH_STATISTICAL_REPRO",
        "governing_rule_version": "ZCC-EF-7 v1.0.0",
        "evidence_tier": "E3",
        "evidence_tier_assigned_at": ASSIGNED_AT_SPHRAGIS,
        "generated_utc": raw_doc["generated_utc"],
        "single_shot_pre_registered": True,
        "retries": 0,
        "seed": seed,
        "metric_unit": raw_doc["metric_unit"],
        "ratio_definition": raw_doc["ratio_definition"],
        "zcc_sha256": raw_doc["zcc_sphragis_sha256"],
        "zcc_epanorthosis_sha256": raw_doc["zcc_epanorthosis_sha256"],
        "zcc_henosis_sha256": raw_doc["zcc_henosis_sha256"],
        "zcc_dynamis_sha256": raw_doc["zcc_dynamis_sha256"],
        "zcc_autopistia_sha256": raw_doc["zcc_autopistia_sha256"],
        "raw_samples_sha256": dba.sha256_file(OUT_RAW),
        "trials_per_workload": trials,
        "g31_prior_runs_history": {
            "initial_20_trial_run": {
                "trials_per_workload": 20,
                "raw_samples_sha256": "597c46e10f89060acc1f935db6167ce2af225f50657b03217628ccfe9fc72abf",
                "outcome": "FAILED_TOST_DUE_TO_HOST_CONTENTION",
                "explanation": "Initial 20-trial G31 run ran while an unrelated concurrent build/process (dynamis3-wt) contended for CPU, inflating host variance despite identical emitted ELF .text sections. Preserved hash and superseded without altering compiler binary.",
            },
            "published_40_trial_run": {
                "trials_per_workload": 40,
                "raw_samples_sha256": expected_g31_40_sha,
                "verified_on_disk_sha256": g31_raw_on_disk_sha,
                "hash_matches_on_disk": g31_history_ok,
                "outcome": "PASS",
            },
        },
        "text_machine_code_parity": {
            "total_workloads": len(wkeys),
            "identical_to_epanorthosis_O2": text_eq_ep,
            "identical_to_henosis_O2": text_eq_hen,
            "identical_to_dynamis_O2": text_eq_dyn,
        },
        "geomean_tost": {
            "main11_vs_epanorthosis_O2": gm_ep_11,
            "main11_vs_henosis_O2": gm_hen_11,
            "main11_vs_dynamis_O2": gm_dyn_11,
            "all16_vs_epanorthosis_O2": gm_ep_16,
            "all16_vs_henosis_O2": gm_hen_16,
            "all16_vs_dynamis_O2": gm_dyn_16,
        },
        "aggregates_main11": agg_main11,
        "aggregates_holdout5": agg_hold5,
        "aggregates_all16": agg_all16,
        "elf_workloads": elf_workloads,
        "workloads": workloads_sum,
        "total": len(wkeys),
        "passed": len(wkeys) if tost_ok else 0,
        "failed": 0 if tost_ok else len(wkeys),
        "timed_out": 0,
        "skipped": 0,
        "elapsed_s": raw_doc["elapsed_s"],
        "verdict": "PASS" if tost_ok else "FAIL",
    }
    OUT_SUM.write_text(json.dumps(sum_doc, indent=2) + "\n", encoding="utf-8")
    print("\n=== G42 SINGLE-SHOT REPLICATION SUMMARY ===", flush=True)
    for cname, a in agg_main11.items():
        print(f"  {cname:16s}: total={a['total_median_ms']:8.3f}ms .text={a['total_pure_obj_text_bytes']:8d}B gmean={a['geomean_vs_gcc_O2']:.4f}x", flush=True)
    print(f"  .text parity: epan={text_eq_ep}/{len(wkeys)} hen={text_eq_hen}/{len(wkeys)} dyn={text_eq_dyn}/{len(wkeys)}", flush=True)
    print(f"[{'PASS' if tost_ok else 'FAIL'}] G42 complete in {sum_doc['elapsed_s']}s", flush=True)
    return 0 if tost_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
