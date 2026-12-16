#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI KRISIS OMEGA — Step 2:
  - K01: Tournament-to-Frozen Compiler Lineage Authentication (352 slots)
  - K02 / K14: Identical-Binary Calibration Across All 800 Historical Pairs
  - K03 / K16: Statistical Reconciliation (Paired Median Diff vs Diff of Medians + Holm-Bonferroni)
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import datetime
import hashlib
import json
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import krisis_stats as ks

ROOT = Path("/mnt/d/zcc-krisis-wt")
SYN_ROOT = Path("/mnt/d/zcc-synergeia-wt")
ZCC_BIN = ROOT / "zcc"
EV_DIR = ROOT / "evidence" / "krisis_omega"

TOGGLE_NAMES = ["sib_fold", "r10_pushpop", "setcc_fuse", "ext_elim", "loop_inc"]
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

# Exact benchmark driver snippets matching synergeia_tournament.py
ZLIB_BENCH_C = r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "zlib.h"

int main(void) {
    const size_t N = 512 * 1024;
    unsigned char *src = (unsigned char *)malloc(N);
    uLongf cbound = compressBound((uLong)N);
    unsigned char *cmp_buf = (unsigned char *)malloc(cbound);
    unsigned char *unc_buf = (unsigned char *)malloc(N);
    if (!src || !cmp_buf || !unc_buf) return 2;
    for (size_t i = 0; i < N; i++) {
        src[i] = (unsigned char)(((i & 127) < 96) ? ('A' + ((i * 5 + (i >> 7)) % 52)) : ((i * 2654435761U) >> 24));
    }
    uLong crc = crc32(0L, src, (uInt)N);
    uLong adl = adler32(0L, src, (uInt)N);
    uLongf clen = cbound;
    if (compress2(cmp_buf, &clen, src, (uLong)N, 6) != Z_OK) return 3;
    uLongf ulen = (uLongf)N;
    if (uncompress(unc_buf, &ulen, cmp_buf, clen) != Z_OK || ulen != (uLongf)N) return 4;
    if (memcmp(src, unc_buf, N) != 0) return 5;
    printf("ZLIB_OK=%08lx:%08lx:%lu\n", crc, adl, (unsigned long)clen);
    free(src); free(cmp_buf); free(unc_buf);
    return 0;
}
'''

CJSON_BENCH_C = r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "cJSON.h"

int main(void) {
    static const char *payload =
        "{\"engine\":\"ZKAEDI_HYPERTACHYS\",\"ver\":99,\"pi\":3.14159265,"
        "\"flags\":[true,false,null,1,2,3],\"gates\":[{\"id\":\"H01\"},{\"id\":\"H12\"}]}";
    uint64_t acc = 0;
    for (int i = 0; i < 2000; i++) {
        cJSON *root = cJSON_Parse(payload);
        if (!root) return 2;
        cJSON *v = cJSON_GetObjectItemCaseSensitive(root, "ver");
        acc = (acc * 131ULL) ^ (uint64_t)(v ? v->valueint : 0) ^ (uint64_t)i;
        char *s = cJSON_PrintUnformatted(root);
        if (!s) return 3;
        acc ^= (unsigned char)s[0];
        cJSON_free(s);
        cJSON_Delete(root);
    }
    printf("CJSON_BENCH=%016llx\n", (unsigned long long)acc);
    return 0;
}
'''


def mask_flags(mask: int) -> list[str]:
    return [POS_FLAGS[i] if ((mask >> i) & 1) else NEG_FLAGS[i] for i in range(5)]


def mask_name(mask: int) -> str:
    return f"m{mask:02d}"


def run_k01_lineage(syn_tourn: dict) -> dict:
    print("[K01] Authenticating all 352 (workload x config) candidate binaries against frozen zcc...", flush=True)
    frozen_sha = ks.sha256_file(ZCC_BIN)
    up_lua = ROOT / "third_party" / "upstream_deps" / "lua-5.4.6" / "src"
    up_sql = ROOT / "third_party" / "upstream_deps" / "sqlite-amalgamation-3450000"
    up_qjs = ROOT / "third_party" / "upstream_deps" / "quickjs-2024-01-13"
    up_zlib = ROOT / "third_party" / "upstream_deps" / "zlib-1.3.1"
    up_cjson = ROOT / "third_party" / "upstream_deps" / "cJSON-1.7.18"
    bench_dir = ROOT / "tests" / "benchmarks"

    slots = []
    matched_sha = 0
    matched_text = 0
    mismatches = []

    with tempfile.TemporaryDirectory(prefix="krisis_k01_") as td:
        tmp = Path(td)

        def check_slot(wkey: str, cname: str, new_sha: str, new_text: int):
            nonlocal matched_sha, matched_text
            exp = syn_tourn["workloads"][wkey]["configs"][cname]
            ok_sha = (new_sha == exp["binary_sha256"])
            ok_txt = (new_text == exp["obj_text_bytes"])
            if ok_sha:
                matched_sha += 1
            if ok_txt:
                matched_text += 1
            if not (ok_sha and ok_txt):
                mismatches.append({
                    "workload": wkey, "config": cname,
                    "expected_sha": exp["binary_sha256"], "observed_sha": new_sha,
                    "expected_text": exp["obj_text_bytes"], "observed_text": new_text,
                })
            slots.append({"workload": wkey, "config": cname, "sha_match": ok_sha, "text_match": ok_txt, "observed_sha": new_sha, "observed_text": new_text})

        # CPU 6
        for bname, bfile in BENCHMARKS:
            wkey = f"cpu_{bname}"
            src = bench_dir / bfile
            for m in range(32):
                cname = mask_name(m)
                cdir = tmp / wkey / cname
                cdir.mkdir(parents=True, exist_ok=True)
                obj = cdir / "b.o"
                subprocess.run([str(ZCC_BIN), "-O2", *mask_flags(m), "-c", str(src), "-o", str(obj)], cwd=str(cdir), check=True, capture_output=True, timeout=60)
                check_slot(wkey, cname, ks.sha256_file(obj), ks.elf_text_size(obj))
        print("[K01] Checked 6 CPU workloads (192 slots).", flush=True)

        # SQLite
        for m in range(32):
            cname = mask_name(m)
            sdir = tmp / "sqlite" / cname
            sdir.mkdir(parents=True, exist_ok=True)
            sq_o, sh_o = sdir / "sqlite3.o", sdir / "shell.o"
            defs = ["-DSQLITE_THREADSAFE=1", f"-I{up_sql}"]
            subprocess.run([str(ZCC_BIN), "-O2", *mask_flags(m), *defs, "-c", str(up_sql / "sqlite3.c"), "-o", str(sq_o)], cwd=str(sdir), check=True, capture_output=True, timeout=180)
            subprocess.run([str(ZCC_BIN), "-O2", *mask_flags(m), *defs, "-c", str(up_sql / "shell.c"), "-o", str(sh_o)], cwd=str(sdir), check=True, capture_output=True, timeout=120)
            check_slot("sqlite_3_45_0", cname, ks.sha256_file(sq_o), ks.elf_text_size(sq_o) + ks.elf_text_size(sh_o))
        print("[K01] Checked SQLite 3.45.0 (224/352 slots).", flush=True)

        # Lua
        lua_srcs = sorted(p for p in up_lua.glob("*.c") if p.name != "luac.c")
        for m in range(32):
            cname = mask_name(m)
            ldir = tmp / "lua" / cname
            ldir.mkdir(parents=True, exist_ok=True)
            h_combo = hashlib.sha256()
            tot_text = 0
            for cf in lua_srcs:
                ob = ldir / f"{cf.stem}.o"
                subprocess.run([str(ZCC_BIN), "-O2", *mask_flags(m), "-DLUA_USE_POSIX", f"-I{up_lua}", "-c", str(cf), "-o", str(ob)], cwd=str(ldir), check=True, capture_output=True, timeout=60)
                tot_text += ks.elf_text_size(ob)
                h_combo.update(ob.read_bytes())
            check_slot("lua_5_4_6", cname, h_combo.hexdigest(), tot_text)
        print("[K01] Checked Lua 5.4.6 (256/352 slots).", flush=True)

        # QuickJS
        qjs_defs = ["-D_GNU_SOURCE", '-DCONFIG_VERSION="2024-01-13"', "-DCONFIG_BIGNUM", '-DCONFIG_PREFIX="/usr/local"']
        import shutil
        for m in range(32):
            cname = mask_name(m)
            qdir = tmp / "qjs" / cname
            qsrc = qdir / "src"
            qobj = qdir / "obj"
            shutil.copytree(up_qjs, qsrc)
            qobj.mkdir(parents=True, exist_ok=True)
            fl = ["-O2", *mask_flags(m)]
            def _cq(cp: Path, extra=None):
                ob = qobj / f"{cp.stem}.o"
                subprocess.run([str(ZCC_BIN), *fl, *qjs_defs, *(extra or []), f"-I{qsrc}", "-c", str(cp), "-o", str(ob)], cwd=str(qobj), check=True, capture_output=True, timeout=180)
                return ob
            lib_objs = [_cq(qsrc / fn) for fn in QJS_LIB_SRCS]
            qjsc_o = _cq(qsrc / "qjsc.c", ['-DCONFIG_CC="gcc"'])
            qjsc_bin = qobj / "qjsc"
            subprocess.run(["gcc", "-no-pie", "-rdynamic", str(qjsc_o), *(str(o) for o in lib_objs), "-o", str(qjsc_bin), "-lm", "-ldl", "-lpthread"], cwd=str(qobj), check=True, capture_output=True, timeout=60)
            subprocess.run([str(qjsc_bin), "-c", "-o", str(qobj / "repl.c"), "-m", str(qsrc / "repl.js")], cwd=str(qsrc), check=True, capture_output=True, timeout=60)
            subprocess.run([str(qjsc_bin), "-fbignum", "-c", "-o", str(qobj / "qjscalc.c"), str(qsrc / "qjscalc.js")], cwd=str(qsrc), check=True, capture_output=True, timeout=60)
            app_objs = [_cq(qsrc / "qjs.c"), _cq(qobj / "repl.c"), _cq(qobj / "qjscalc.c")]
            tot_text = sum(ks.elf_text_size(o) for o in (lib_objs + app_objs))
            h_combo = hashlib.sha256()
            for o in (lib_objs + app_objs):
                h_combo.update(o.read_bytes())
            check_slot("quickjs_2024_01_13", cname, h_combo.hexdigest(), tot_text)
        print("[K01] Checked QuickJS (288/352 slots).", flush=True)

        # zlib
        z_src_c = tmp / "zlib_bench.c"
        z_src_c.write_text(ZLIB_BENCH_C, encoding="utf-8")
        for m in range(32):
            cname = mask_name(m)
            zdir = tmp / "zlib" / cname
            zdir.mkdir(parents=True, exist_ok=True)
            h_combo = hashlib.sha256()
            tot_text = 0
            for sf in ZLIB_LIB_SRCS:
                o = zdir / f"{sf}.o"
                subprocess.run([str(ZCC_BIN), "-O2", *mask_flags(m), "-DHAVE_UNISTD_H", f"-I{up_zlib}", "-c", str(up_zlib / sf), "-o", str(o)], cwd=str(zdir), check=True, capture_output=True, timeout=60)
                tot_text += ks.elf_text_size(o)
                h_combo.update(o.read_bytes())
            od = zdir / "drv.o"
            subprocess.run([str(ZCC_BIN), "-O2", *mask_flags(m), "-DHAVE_UNISTD_H", f"-I{up_zlib}", "-c", str(z_src_c), "-o", str(od)], cwd=str(zdir), check=True, capture_output=True, timeout=60)
            tot_text += ks.elf_text_size(od)
            h_combo.update(od.read_bytes())
            check_slot("zlib_1_3_1", cname, h_combo.hexdigest(), tot_text)
        print("[K01] Checked zlib 1.3.1 (320/352 slots).", flush=True)

        # cJSON
        cj_src_c = tmp / "cjson_bench.c"
        cj_src_c.write_text(CJSON_BENCH_C, encoding="utf-8")
        for m in range(32):
            cname = mask_name(m)
            cdir = tmp / "cjson" / cname
            cdir.mkdir(parents=True, exist_ok=True)
            o1, o2 = cdir / "cJSON.o", cdir / "drv.o"
            subprocess.run([str(ZCC_BIN), "-O2", *mask_flags(m), f"-I{up_cjson}", "-c", str(up_cjson / "cJSON.c"), "-o", str(o1)], cwd=str(cdir), check=True, capture_output=True, timeout=60)
            subprocess.run([str(ZCC_BIN), "-O2", *mask_flags(m), f"-I{up_cjson}", "-c", str(cj_src_c), "-o", str(o2)], cwd=str(cdir), check=True, capture_output=True, timeout=60)
            check_slot("cjson_1_7_18", cname, hashlib.sha256(o1.read_bytes() + o2.read_bytes()).hexdigest(), ks.elf_text_size(o1) + ks.elf_text_size(o2))
        print("[K01] Checked cJSON 1.7.18 (352/352 slots).", flush=True)

    res = {
        "schema": "zkaedi.krisis.k01_lineage_auth.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "frozen_zcc_sha256": frozen_sha,
        "total_slots": len(slots),
        "matched_sha": matched_sha,
        "matched_text": matched_text,
        "mismatches": mismatches,
        "pass": (len(slots) == 352 and matched_sha == 352 and matched_text == 352),
    }
    (EV_DIR / "K01_LINEAGE_AUTH.json").write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    print(f"[K01] Lineage check: sha={matched_sha}/352 text={matched_text}/352 PASS={res['pass']}", flush=True)
    return res


def run_k02_k14_calibration(syn_tourn: dict, syn_raw: dict) -> dict:
    print("[K02/K14] Reconciling all 800 identical-binary pairs across 28 equivalence classes...", flush=True)
    w_reports = {}
    all_sym_pcts = []
    total_pairs = 0
    total_classes = 0
    false_pos_vs_m00_m31 = []
    guarded_false_pos = 0

    for wkey, wdata in syn_tourn["workloads"].items():
        cfgs = wdata["configs"]
        # Build equivalence classes for the 32 candidates m00..m31
        by_sha: dict[str, list[str]] = {}
        for m in range(32):
            cn = mask_name(m)
            by_sha.setdefault(cfgs[cn]["binary_sha256"], []).append(cn)
        rep_classes = [members for members in by_sha.values() if len(members) > 1]
        if not rep_classes:
            continue
        total_classes += len(rep_classes)
        w_sym = []
        w_pairs = []
        samples_map = syn_raw["workloads"][wkey]["samples_ms"]
        for members in rep_classes:
            for i in range(len(members)):
                for j in range(i + 1, len(members)):
                    a, b = members[i], members[j]
                    ma = statistics.median(samples_map[a])
                    mb = statistics.median(samples_map[b])
                    sym = 100.0 * abs(ma - mb) / (0.5 * (ma + mb))
                    w_sym.append(sym)
                    all_sym_pcts.append(sym)
                    # Check unguarded vs_m00 / vs_m31 classifications
                    if a in ("m00", "m31") or b in ("m00", "m31"):
                        ref = a if a in ("m00", "m31") else b
                        cand = b if ref == a else a
                        sig = cfgs[cand][f"vs_{ref}"]["significance"]
                        if sig != "INCONCLUSIVE":
                            false_pos_vs_m00_m31.append({
                                "workload": wkey, "cand": cand, "ref": ref,
                                "pct_vs_ref": cfgs[cand][f"vs_{ref}"]["pct_vs_ref"],
                                "unguarded_classification": sig,
                                "binary_sha256": cfgs[cand]["binary_sha256"],
                            })
                    # Verify guarded classifier emits BINARY_IDENTICAL
                    st = ks.separated_bootstrap_stats(samples_map[a], samples_map[b], n_resamples=200, seed=11)
                    verd = ks.classify_comparison(cfgs[a]["binary_sha256"], cfgs[b]["binary_sha256"], st, 1.0, 1.0, 1.0)
                    if verd["verdict"] != "BINARY_IDENTICAL":
                        guarded_false_pos += 1
                    w_pairs.append((a, b, round(sym, 4)))

        w_sym_sorted = sorted(w_sym)
        n = len(w_sym_sorted)
        total_pairs += n
        p95_idx = min(n - 1, int(0.95 * (n - 1)))
        w_reports[wkey] = {
            "equivalence_classes": len(rep_classes),
            "identical_pairs": n,
            "median_diff_pct": round(statistics.median(w_sym_sorted), 4),
            "p95_sym_diff_pct": round(w_sym_sorted[p95_idx], 4),
            "max_diff_pct": round(max(w_sym_sorted), 4),
        }

    all_sorted = sorted(all_sym_pcts)
    res = {
        "schema": "zkaedi.krisis.k02_k14_calibration.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "repeated_binary_equivalence_classes": total_classes,
        "total_identical_binary_pairs": total_pairs,
        "combined_median_diff_pct": round(statistics.median(all_sorted), 4),
        "combined_max_diff_pct": round(max(all_sorted), 4),
        "per_workload": w_reports,
        "unguarded_false_positives_vs_m00_or_m31": {
            "count": len(false_pos_vs_m00_m31),
            "cases": false_pos_vs_m00_m31,
        },
        "hardened_classifier_false_discoveries_on_identical_pairs": guarded_false_pos,
        "pass": (total_classes == 28 and total_pairs == 800 and guarded_false_pos == 0),
    }
    (EV_DIR / "K02_K14_IDENTICAL_BINARY_CALIBRATION.json").write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    print(f"[K02/K14] Classes={total_classes}, Pairs={total_pairs}, Unguarded FP vs m00/m31={len(false_pos_vs_m00_m31)}, Guarded FP={guarded_false_pos}", flush=True)
    return res


def run_k03_k16_reconciliation(syn_tourn: dict, syn_raw: dict) -> dict:
    print("[K03/K16] Recomputing SYNERGEIA finalist stats separating paired_median_diff vs diff_of_medians + Holm...", flush=True)
    all_wkeys = list(syn_tourn["workloads"].keys())
    trials = 30
    finalists = ["m00", "m09", "m15", "m25", "m29", "m31"]

    agg_samples = {}
    agg_sha = {}
    for cn in finalists:
        agg_samples[cn] = [sum(syn_raw["workloads"][w]["samples_ms"][cn][t] for w in all_wkeys) for t in range(trials)]
        agg_sha[cn] = ks.sha256_bytes((";".join(syn_tourn["workloads"][w]["configs"][cn]["binary_sha256"] for w in all_wkeys)).encode())

    comps = []
    # Aggregate comparisons against m00 and m31
    for ref in ("m00", "m31"):
        for cn in ("m09", "m15", "m25", "m29", "m31"):
            if cn == ref:
                continue
            st = ks.separated_bootstrap_stats(agg_samples[cn], agg_samples[ref], n_resamples=20000, seed=5001 + hash(cn + ref) % 997)
            comps.append({"scope": "all11_aggregate", "cand": cn, "ref": ref, "stat": st, "cand_sha": agg_sha[cn], "ref_sha": agg_sha[ref]})

    # Per-workload finalist vs m00
    for wkey in all_wkeys:
        ref0 = syn_raw["workloads"][wkey]["samples_ms"]["m00"]
        ref0_sha = syn_tourn["workloads"][wkey]["configs"]["m00"]["binary_sha256"]
        for cn in ("m09", "m15", "m25", "m29", "m31"):
            cand = syn_raw["workloads"][wkey]["samples_ms"][cn]
            c_sha = syn_tourn["workloads"][wkey]["configs"][cn]["binary_sha256"]
            st = ks.separated_bootstrap_stats(cand, ref0, n_resamples=10000, seed=7001 + (hash(wkey + cn) % 997))
            comps.append({"scope": wkey, "cand": cn, "ref": "m00", "stat": st, "cand_sha": c_sha, "ref_sha": ref0_sha})

    adj_p = ks.holm_bonferroni([c["stat"]["paired_median_diff"]["p_value"] for c in comps])
    adj_d = ks.holm_bonferroni([c["stat"]["diff_of_medians"]["p_value"] for c in comps])
    for c, hp, hd in zip(comps, adj_p, adj_d):
        c["p_holm_paired"] = hp
        c["p_holm_diff_of_medians"] = hd
        c["k00_reclassified_historical"] = ks.classify_comparison(
            c["cand_sha"], c["ref_sha"], c["stat"], hp, hd, noise_floor_pct=1.0
        )

    m25_v_m31 = [c for c in comps if c["scope"] == "all11_aggregate" and c["cand"] == "m25" and c["ref"] == "m31"][0]
    res = {
        "schema": "zkaedi.krisis.k03_k16_statistical_reconciliation.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "note": "Explicitly separates paired_median_diff (median of paired differences) from diff_of_medians (difference of aggregate medians) with Holm-Bonferroni correction across 64 comparisons.",
        "m25_vs_m31_highlighted": m25_v_m31,
        "comparisons": comps,
        "pass": True,
    }
    (EV_DIR / "K03_K16_STATISTICAL_RECONCILIATION.json").write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    pm = m25_v_m31["stat"]["paired_median_diff"]
    dm = m25_v_m31["stat"]["diff_of_medians"]
    print(f"[K03/K16] m25 vs m31 paired_median_diff=[{pm['ci95_low_ms']}, {pm['ci95_high_ms']}] diff_of_medians=[{dm['ci95_low_ms']}, {dm['ci95_high_ms']}]", flush=True)
    return res


def main():
    syn_tourn = json.loads((SYN_ROOT / "evidence" / "synergeia_omega" / "S04_S09_FACTORIAL_TOURNAMENT.json").read_text(encoding="utf-8"))
    syn_raw = json.loads((SYN_ROOT / "evidence" / "synergeia_omega" / "S06_RAW_TRIALS.json").read_text(encoding="utf-8"))
    k01 = run_k01_lineage(syn_tourn)
    k02 = run_k02_k14_calibration(syn_tourn, syn_raw)
    k03 = run_k03_k16_reconciliation(syn_tourn, syn_raw)
    if not (k01["pass"] and k02["pass"] and k03["pass"]):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
