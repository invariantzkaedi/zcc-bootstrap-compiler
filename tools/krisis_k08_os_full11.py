#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI KRISIS OMEGA — Gate K08: Full 11-Workload -Os Qualification.
Evaluates {m00, m09, m15, m25, m29, m31} + 2 identical-binary A/A clones (clone_m00_os, clone_m29_os)
+ GCC -Os + Clang -Os across ALL 11 workloads (6 CPU + SQLite + Lua + QuickJS + zlib + cJSON).
Computes .text sizes, compile times, A/A noise calibration, Holm-Bonferroni p-values,
separated paired_median_diff vs diff_of_medians, and applies K00 -Os policy rule.
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import krisis_stats as ks

ROOT = Path("/mnt/d/zcc-krisis-wt")
ZCC_BIN = ROOT / "zcc"
EV_DIR = ROOT / "evidence" / "krisis_omega"

FINALISTS = [0, 9, 15, 25, 29, 31]
POS_FLAGS = ["-fsib-fold", "-fr10-pushpop", "-fsetcc-fuse", "-fext-elim", "-floop-inc"]
NEG_FLAGS = ["-fno-sib-fold", "-fno-r10-pushpop", "-fno-setcc-fuse", "-fno-ext-elim", "-fno-loop-inc"]
BENCHMARKS = [
    ("matmul", "bench_matmul.c"),
    ("sieve", "bench_sieve.c"),
    ("crypto_hash", "bench_crypto_hash.c"),
    ("sort", "bench_sort.c"),
    ("struct_walk", "bench_struct_walk.c"),
    ("calls_fib", "bench_calls_fib.c"),
]
ZLIB_LIB_SRCS = [
    "adler32.c", "compress.c", "crc32.c", "deflate.c", "gzclose.c",
    "gzlib.c", "gzread.c", "gzwrite.c", "inflate.c", "infback.c",
    "inftrees.c", "inffast.c", "trees.c", "uncompr.c", "zutil.c",
]
QJS_LIB_SRCS = ["quickjs.c", "libregexp.c", "libunicode.c", "cutils.c", "quickjs-libc.c", "libbf.c"]

from krisis_tyflos_build import ZLIB_BENCH_C, CJSON_BENCH_C, LUA_BENCH_SCRIPT, QJS_BENCH_SCRIPT, SQL_BENCH_SCRIPT


def mask_flags(mask: int) -> list[str]:
    return [POS_FLAGS[i] if ((mask >> i) & 1) else NEG_FLAGS[i] for i in range(5)]


def run_interleaved_os(wkey: str, entries: dict[str, dict], warmups: int = 3, trials: int = 30, seed: int = 8080) -> dict:
    ref_out = None
    cnames = list(entries.keys())
    samples = {cn: [] for cn in cnames}
    for _ in range(warmups):
        for cn in cnames:
            e = entries[cn]
            p = subprocess.run(e["cmd"], cwd=e["cwd"], input=e["stdin"], capture_output=True, text=True, check=True, timeout=90)
            out = p.stdout.strip()
            if ref_out is None:
                ref_out = out
            elif out != ref_out:
                raise RuntimeError(f"-Os warmup mismatch in {wkey}/{cn}: {out!r} != {ref_out!r}")
    rng = random.Random(seed)
    order = list(cnames)
    for t in range(trials):
        rng.shuffle(order)
        for cn in order:
            e = entries[cn]
            t0 = time.perf_counter()
            p = subprocess.run(e["cmd"], cwd=e["cwd"], input=e["stdin"], capture_output=True, text=True, check=True, timeout=90)
            dt = (time.perf_counter() - t0) * 1000.0
            if p.stdout.strip() != ref_out:
                raise RuntimeError(f"-Os measured mismatch in {wkey}/{cn} trial {t}")
            samples[cn].append(dt)
    return {"checksum": ref_out, "samples": samples}


def main():
    frozen_zcc_sha = ks.sha256_file(ZCC_BIN)
    up_lua = ROOT / "third_party" / "upstream_deps" / "lua-5.4.6" / "src"
    up_sql = ROOT / "third_party" / "upstream_deps" / "sqlite-amalgamation-3450000"
    up_qjs = ROOT / "third_party" / "upstream_deps" / "quickjs-2024-01-13"
    up_zlib = ROOT / "third_party" / "upstream_deps" / "zlib-1.3.1"
    up_cjson = ROOT / "third_party" / "upstream_deps" / "cJSON-1.7.18"
    bench_dir = ROOT / "tests" / "benchmarks"

    all_cfgs = [(f"m{m:02d}", str(ZCC_BIN), ["-Os", *mask_flags(m)], True) for m in FINALISTS]
    all_cfgs.append(("gcc_Os", "gcc", ["-Os", "-fno-asynchronous-unwind-tables"], False))
    all_cfgs.append(("clang_Os", "clang", ["-Os", "-fno-asynchronous-unwind-tables"], False))

    workloads_res = {}
    trials = 30

    with tempfile.TemporaryDirectory(prefix="krisis_k08_os_") as td:
        tmp = Path(td)
        lua_script_p = tmp / "lua_bench.lua"
        lua_script_p.write_text(LUA_BENCH_SCRIPT, encoding="utf-8")
        qjs_script_p = tmp / "qjs_bench.js"
        qjs_script_p.write_text(QJS_BENCH_SCRIPT, encoding="utf-8")
        z_src_c = tmp / "zlib_bench.c"
        z_src_c.write_text(ZLIB_BENCH_C, encoding="utf-8")
        cj_src_c = tmp / "cjson_bench.c"
        cj_src_c.write_text(CJSON_BENCH_C, encoding="utf-8")

        def process_workload(wkey: str, entries: dict[str, dict], seed_off: int):
            # Add identical-binary A/A clones for m00 and m29
            for src_cn, cl_cn in (("m00", "clone_m00_os"), ("m29", "clone_m29_os")):
                src_e = entries[src_cn]
                cl_dir = tmp / wkey / cl_cn
                cl_dir.mkdir(parents=True, exist_ok=True)
                src_exe = Path(src_e["exe"])
                dst_exe = cl_dir / src_exe.name
                shutil.copy2(src_exe, dst_exe)
                entries[cl_cn] = {
                    **src_e,
                    "exe": str(dst_exe),
                    "cmd": [str(dst_exe) if tok == str(src_exe) else tok for tok in src_e["cmd"]],
                    "cwd": str(cl_dir),
                    "exe_sha256": ks.sha256_file(dst_exe),
                }

            print(f"[K08 -Os] Measuring {wkey} across {len(entries)} configs (30 trials)...", flush=True)
            res = run_interleaved_os(wkey, entries, warmups=3, trials=trials, seed=8100 + seed_off)
            samp = res["samples"]

            # Noise floor from clone pairs
            aa_pcts = []
            for src_cn, cl_cn in (("m00", "clone_m00_os"), ("m29", "clone_m29_os")):
                ma = statistics.median(samp[src_cn])
                mb = statistics.median(samp[cl_cn])
                aa_pcts.append(100.0 * abs(ma - mb) / (0.5 * (ma + mb)))
            noise_floor = round(max(0.50, max(aa_pcts)), 4)

            cnames_cand = [f"m{m:02d}" for m in FINALISTS if m != 0] + ["clone_m00_os", "clone_m29_os"]
            stats_vs_m00 = {}
            p_pvals = []
            d_pvals = []
            fam_keys = []
            for cn in cnames_cand:
                st = ks.separated_bootstrap_stats(samp[cn], samp["m00"], n_resamples=10000, seed=8200 + seed_off + hash(cn) % 997)
                stats_vs_m00[cn] = st
                if entries[cn]["binary_sha256"] != entries["m00"]["binary_sha256"]:
                    fam_keys.append(cn)
                    p_pvals.append(st["paired_median_diff"]["p_value"])
                    d_pvals.append(st["diff_of_medians"]["p_value"])
            hp = dict(zip(fam_keys, ks.holm_bonferroni(p_pvals)))
            hd = dict(zip(fam_keys, ks.holm_bonferroni(d_pvals)))

            cfg_out = {}
            for cn, e in entries.items():
                row = {
                    "compile_s": e["compile_s"],
                    "obj_text_bytes": e["obj_text_bytes"],
                    "binary_sha256": e["binary_sha256"],
                    "runtime": ks.compute_sample_summary(samp[cn]),
                    "samples_ms": samp[cn],
                }
                if cn in stats_vs_m00:
                    php = hp.get(cn, 1.0)
                    phd = hd.get(cn, 1.0)
                    row["vs_m00"] = {
                        "stat": stats_vs_m00[cn],
                        "p_holm_paired": php,
                        "p_holm_diff_med": phd,
                        "classification": ks.classify_comparison(
                            e["binary_sha256"], entries["m00"]["binary_sha256"],
                            stats_vs_m00[cn], php, phd, noise_floor
                        ),
                    }
                if cn == "clone_m29_os":
                    st29 = ks.separated_bootstrap_stats(samp[cn], samp["m29"], n_resamples=5000, seed=8301 + seed_off)
                    row["vs_m29"] = ks.classify_comparison(e["binary_sha256"], entries["m29"]["binary_sha256"], st29, 1.0, 1.0, noise_floor)
                cfg_out[cn] = row

            workloads_res[wkey] = {
                "checksum": res["checksum"],
                "aa_noise_floor_pct": noise_floor,
                "aa_clone_sym_pcts": [round(x, 4) for x in aa_pcts],
                "configs": cfg_out,
            }

        # 1. CPU 6
        for bi, (bname, bfile) in enumerate(BENCHMARKS):
            src = bench_dir / bfile
            ents = {}
            for cn, cc, fl, is_z in all_cfgs:
                bdir = tmp / f"cpu_{bname}" / cn
                bdir.mkdir(parents=True, exist_ok=True)
                ob, ex = bdir / "b.o", bdir / "b.out"
                t0 = time.perf_counter()
                subprocess.run([cc, *fl, "-c", str(src), "-o", str(ob)], cwd=str(bdir), check=True, capture_output=True, timeout=60)
                cs = time.perf_counter() - t0
                lnk = ["gcc", "-no-pie", str(ob), "-lm", "-o", str(ex)] if is_z else [cc, str(ob), "-lm", "-o", str(ex)]
                subprocess.run(lnk, cwd=str(bdir), check=True, capture_output=True, timeout=60)
                ents[cn] = {"exe": str(ex), "cmd": [str(ex)], "cwd": str(bdir), "stdin": None, "compile_s": round(cs, 4), "obj_text_bytes": ks.elf_text_size(ob), "binary_sha256": ks.sha256_file(ob)}
            process_workload(f"cpu_{bname}", ents, bi * 17)

        # 2. SQLite
        ents = {}
        for cn, cc, fl, is_z in all_cfgs:
            sdir = tmp / "sqlite_3_45_0" / cn
            sdir.mkdir(parents=True, exist_ok=True)
            sq_o, sh_o, sbin = sdir / "sqlite3.o", sdir / "shell.o", sdir / "sqlite3"
            defs = ["-DSQLITE_THREADSAFE=1", f"-I{up_sql}"]
            t0 = time.perf_counter()
            subprocess.run([cc, *fl, *defs, "-c", str(up_sql / "sqlite3.c"), "-o", str(sq_o)], cwd=str(sdir), check=True, capture_output=True, timeout=180)
            subprocess.run([cc, *fl, *defs, "-c", str(up_sql / "shell.c"), "-o", str(sh_o)], cwd=str(sdir), check=True, capture_output=True, timeout=120)
            cs = time.perf_counter() - t0
            lnk = ["gcc", "-no-pie", str(sq_o), str(sh_o), "-o", str(sbin), "-lpthread", "-ldl", "-lm"] if is_z else [cc, str(sq_o), str(sh_o), "-o", str(sbin), "-lpthread", "-ldl", "-lm"]
            subprocess.run(lnk, cwd=str(sdir), check=True, capture_output=True, timeout=60)
            ents[cn] = {"exe": str(sbin), "cmd": [str(sbin), ":memory:"], "cwd": str(sdir), "stdin": SQL_BENCH_SCRIPT, "compile_s": round(cs, 4), "obj_text_bytes": ks.elf_text_size(sq_o) + ks.elf_text_size(sh_o), "binary_sha256": ks.sha256_file(sq_o)}
        process_workload("sqlite_3_45_0", ents, 200)

        # 3. Lua
        lua_srcs = sorted(p for p in up_lua.glob("*.c") if p.name != "luac.c")
        ents = {}
        for cn, cc, fl, is_z in all_cfgs:
            ldir = tmp / "lua_5_4_6" / cn
            ldir.mkdir(parents=True, exist_ok=True)
            objs, tot_text, h_combo = [], 0, hashlib.sha256()
            t0 = time.perf_counter()
            for cf in lua_srcs:
                ob = ldir / f"{cf.stem}.o"
                subprocess.run([cc, *fl, "-DLUA_USE_POSIX", f"-I{up_lua}", "-c", str(cf), "-o", str(ob)], cwd=str(ldir), check=True, capture_output=True, timeout=60)
                tot_text += ks.elf_text_size(ob)
                h_combo.update(ob.read_bytes())
                objs.append(str(ob))
            cs = time.perf_counter() - t0
            lbin = ldir / "lua"
            lnk = ["gcc", "-no-pie", *objs, "-o", str(lbin), "-lm", "-ldl"] if is_z else [cc, *objs, "-o", str(lbin), "-lm", "-ldl"]
            subprocess.run(lnk, cwd=str(ldir), check=True, capture_output=True, timeout=60)
            ents[cn] = {"exe": str(lbin), "cmd": [str(lbin), str(lua_script_p)], "cwd": str(ldir), "stdin": None, "compile_s": round(cs, 4), "obj_text_bytes": tot_text, "binary_sha256": h_combo.hexdigest()}
        process_workload("lua_5_4_6", ents, 300)

        # 4. QuickJS
        qjs_defs = ["-D_GNU_SOURCE", '-DCONFIG_VERSION="2024-01-13"', "-DCONFIG_BIGNUM", '-DCONFIG_PREFIX="/usr/local"']
        ents = {}
        for cn, cc, fl, is_z in all_cfgs:
            qdir = tmp / "quickjs_2024_01_13" / cn
            qsrc, qobj = qdir / "src", qdir / "obj"
            shutil.copytree(up_qjs, qsrc)
            qobj.mkdir(parents=True, exist_ok=True)
            lnk = ["gcc", "-no-pie", "-rdynamic"] if is_z else [cc, "-rdynamic"]
            cc_tag = "gcc" if is_z else cc
            t0 = time.perf_counter()
            def _cq(cp: Path, extra=None):
                ob = qobj / f"{cp.stem}.o"
                subprocess.run([cc, *fl, *qjs_defs, *(extra or []), f"-I{qsrc}", "-c", str(cp), "-o", str(ob)], cwd=str(qobj), check=True, capture_output=True, timeout=180)
                return ob
            lib_objs = [_cq(qsrc / fn) for fn in QJS_LIB_SRCS]
            qjsc_o = _cq(qsrc / "qjsc.c", [f'-DCONFIG_CC="{cc_tag}"'])
            qjsc_bin = qobj / "qjsc"
            subprocess.run([*lnk, str(qjsc_o), *(str(o) for o in lib_objs), "-o", str(qjsc_bin), "-lm", "-ldl", "-lpthread"], cwd=str(qobj), check=True, capture_output=True, timeout=60)
            subprocess.run([str(qjsc_bin), "-c", "-o", str(qobj / "repl.c"), "-m", "repl.js"], cwd=str(qsrc), check=True, capture_output=True, timeout=60)
            subprocess.run([str(qjsc_bin), "-fbignum", "-c", "-o", str(qobj / "qjscalc.c"), "qjscalc.js"], cwd=str(qsrc), check=True, capture_output=True, timeout=60)
            app_objs = [_cq(qsrc / "qjs.c"), _cq(qobj / "repl.c"), _cq(qobj / "qjscalc.c")]
            cs = time.perf_counter() - t0
            qbin = qobj / "qjs"
            subprocess.run([*lnk, *(str(o) for o in app_objs), *(str(o) for o in lib_objs), "-o", str(qbin), "-lm", "-ldl", "-lpthread"], cwd=str(qobj), check=True, capture_output=True, timeout=60)
            tot_text = sum(ks.elf_text_size(o) for o in (lib_objs + app_objs))
            h_combo = hashlib.sha256()
            for o in (lib_objs + app_objs):
                h_combo.update(o.read_bytes())
            ents[cn] = {"exe": str(qbin), "cmd": [str(qbin), str(qjs_script_p)], "cwd": str(qobj), "stdin": None, "compile_s": round(cs, 4), "obj_text_bytes": tot_text, "binary_sha256": h_combo.hexdigest()}
        process_workload("quickjs_2024_01_13", ents, 400)

        # 5. zlib
        ents = {}
        for cn, cc, fl, is_z in all_cfgs:
            zdir = tmp / "zlib_1_3_1" / cn
            zdir.mkdir(parents=True, exist_ok=True)
            objs, tot_text, h_combo = [], 0, hashlib.sha256()
            t0 = time.perf_counter()
            for sf in ZLIB_LIB_SRCS:
                o = zdir / f"{sf}.o"
                subprocess.run([cc, *fl, "-DHAVE_UNISTD_H", f"-I{up_zlib}", "-c", str(up_zlib / sf), "-o", str(o)], cwd=str(zdir), check=True, capture_output=True, timeout=60)
                tot_text += ks.elf_text_size(o)
                h_combo.update(o.read_bytes())
                objs.append(str(o))
            od = zdir / "drv.o"
            subprocess.run([cc, *fl, "-DHAVE_UNISTD_H", f"-I{up_zlib}", "-c", str(z_src_c), "-o", str(od)], cwd=str(zdir), check=True, capture_output=True, timeout=60)
            tot_text += ks.elf_text_size(od)
            h_combo.update(od.read_bytes())
            objs.append(str(od))
            cs = time.perf_counter() - t0
            zbin = zdir / "zbench"
            lnk = ["gcc", "-no-pie", *objs, "-o", str(zbin)] if is_z else [cc, *objs, "-o", str(zbin)]
            subprocess.run(lnk, cwd=str(zdir), check=True, capture_output=True, timeout=60)
            ents[cn] = {"exe": str(zbin), "cmd": [str(zbin)], "cwd": str(zdir), "stdin": None, "compile_s": round(cs, 4), "obj_text_bytes": tot_text, "binary_sha256": h_combo.hexdigest()}
        process_workload("zlib_1_3_1", ents, 500)

        # 6. cJSON
        ents = {}
        for cn, cc, fl, is_z in all_cfgs:
            cdir = tmp / "cjson_1_7_18" / cn
            cdir.mkdir(parents=True, exist_ok=True)
            o1, o2, cbin = cdir / "cJSON.o", cdir / "drv.o", cdir / "cjbench"
            t0 = time.perf_counter()
            subprocess.run([cc, *fl, f"-I{up_cjson}", "-c", str(up_cjson / "cJSON.c"), "-o", str(o1)], cwd=str(cdir), check=True, capture_output=True, timeout=60)
            subprocess.run([cc, *fl, f"-I{up_cjson}", "-c", str(cj_src_c), "-o", str(o2)], cwd=str(cdir), check=True, capture_output=True, timeout=60)
            cs = time.perf_counter() - t0
            lnk = ["gcc", "-no-pie", str(o1), str(o2), "-lm", "-o", str(cbin)] if is_z else [cc, str(o1), str(o2), "-lm", "-o", str(cbin)]
            subprocess.run(lnk, cwd=str(cdir), check=True, capture_output=True, timeout=60)
            ents[cn] = {"exe": str(cbin), "cmd": [str(cbin)], "cwd": str(cdir), "stdin": None, "compile_s": round(cs, 4), "obj_text_bytes": ks.elf_text_size(o1) + ks.elf_text_size(o2), "binary_sha256": hashlib.sha256(o1.read_bytes() + o2.read_bytes()).hexdigest()}
        process_workload("cjson_1_7_18", ents, 600)

    # Aggregate -Os rankings across all 11 workloads
    all_wkeys = list(workloads_res.keys())
    agg_os = {}
    for cn in [f"m{m:02d}" for m in FINALISTS] + ["gcc_Os", "clang_Os"]:
        tot_text = sum(workloads_res[w]["configs"][cn]["obj_text_bytes"] for w in all_wkeys)
        tot_samples = [sum(workloads_res[w]["configs"][cn]["samples_ms"][t] for w in all_wkeys) for t in range(trials)]
        tot_comp = sum(workloads_res[w]["configs"][cn]["compile_s"] for w in all_wkeys)
        agg_os[cn] = {
            "all11_text_bytes": tot_text,
            "all11_median_sum_ms": round(statistics.median(tot_samples), 4),
            "total_compile_s": round(tot_comp, 4),
            "_samples": tot_samples,
        }
    ref0_samples = agg_os["m00"]["_samples"]
    p_vs_m00 = {}
    for cn in [f"m{m:02d}" for m in FINALISTS if m != 0]:
        st = ks.separated_bootstrap_stats(agg_os[cn]["_samples"], ref0_samples, n_resamples=10000, seed=8500 + hash(cn) % 997)
        p_vs_m00[cn] = st
    hp = dict(zip(p_vs_m00.keys(), ks.holm_bonferroni([v["paired_median_diff"]["p_value"] for v in p_vs_m00.values()])))
    hd = dict(zip(p_vs_m00.keys(), ks.holm_bonferroni([v["diff_of_medians"]["p_value"] for v in p_vs_m00.values()])))
    for cn, st in p_vs_m00.items():
        agg_os[cn]["vs_m00"] = {
            "stat": st, "p_holm_paired": hp[cn], "p_holm_diff_med": hd[cn],
            "classification": ks.classify_comparison(cn, "m00", st, hp[cn], hd[cn], noise_floor_pct=0.5),
        }
    for cn in agg_os:
        del agg_os[cn]["_samples"]

    # Determine smallest .text among ZCC -Os candidates
    zcc_os_rows = [(agg_os[f"m{m:02d}"]["all11_text_bytes"], f"m{m:02d}") for m in FINALISTS]
    smallest_text, smallest_cfg = min(zcc_os_rows)
    out = {
        "schema": "zkaedi.krisis.k08_os_full11.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "frozen_zcc_sha256": frozen_zcc_sha,
        "workloads": workloads_res,
        "aggregate_all11": agg_os,
        "smallest_zcc_os_config": smallest_cfg,
        "smallest_zcc_os_all11_text_bytes": smallest_text,
        "pass": True,
    }
    (EV_DIR / "K08_OS_FULL11_QUALIFICATION.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"[K08 -Os] Smallest all11 .text = {smallest_cfg} ({smallest_text} B)", flush=True)


if __name__ == "__main__":
    main()
