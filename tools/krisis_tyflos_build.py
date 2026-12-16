#!/home/ZKAEDI/.venv/bin/python
"""
ZKAEDI KRISIS OMEGA / TYFLOS — Blind Benchmark Builder & Blinder.
Builds 6 finalists (m00, m09, m15, m25, m29, m31) x 11 workloads + 3 identical-binary A/A clones
(clone_m00, clone_m25, clone_m29), authenticates frozen zcc + constitution, assigns opaque randomized
identifiers BLIND_01..BLIND_09 via SystemRandom, writes:
  - evidence/krisis_omega/TYFLOS_BLIND_MANIFEST.json  (zero true config names!)
  - evidence/krisis_omega/TYFLOS_UNBLIND_KEY.sealed.json
Zero Python assert statements (-O -B safe).
"""
from __future__ import annotations

import datetime
import hashlib
import json
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import krisis_stats as ks

ROOT = Path("/mnt/d/zcc-krisis-wt")
ZCC_BIN = ROOT / "zcc"
EV_DIR = ROOT / "evidence" / "krisis_omega"
BIN_ROOT = Path("/tmp/krisis_tyflos_bins")

FINALISTS = [0, 9, 15, 25, 29, 31]
CLONE_SOURCES = ["m00", "m25", "m29"]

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

LUA_BENCH_SCRIPT = r'''
local function fib_iter(n)
  local a, b = 0, 1
  for i = 1, n do
    a, b = b, (a + b) % 1000000007
  end
  return a
end
local acc = 0
for k = 1, 80000 do
  local r = (k * 2654435761) & 0x7fffffff
  acc = (acc ~ r ~ fib_iter((k % 25) + 5)) & 0xffffffff
end
print(string.format("LUA_BENCH=%08x", acc))
'''

QJS_BENCH_SCRIPT = r'''
function step_vm(n) {
  var a = 0, b = 1;
  for (var i = 0; i < n; i++) {
    var t = (a + b) & 0x3fffffff;
    a = b;
    b = t;
  }
  return a;
}
var acc = 0;
for (var k = 0; k < 250; k++) {
  var s = step_vm(20);
  for (var i = 1; i <= 3000; i++) {
    s = (s + (i * 2654435761)) & 0x7fffffff;
  }
  acc = (acc ^ s) >>> 0;
}
print("QJS_BENCH=" + acc);
'''

SQL_BENCH_SCRIPT = (
    "CREATE TABLE t(id INTEGER PRIMARY KEY, k INT, v INT);\n"
    "WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM r WHERE n<100000) "
    "INSERT INTO t SELECT n, (n * 1103515245) & 1023, (n * 2654435761) & 65535 FROM r;\n"
    "CREATE INDEX idx_k ON t(k);\n"
    "SELECT COUNT(*), SUM(v), AVG(v) FROM t WHERE (v & 7) = 3 OR k BETWEEN 10 AND 25;\n"
)


def mask_flags(mask: int) -> list[str]:
    return [POS_FLAGS[i] if ((mask >> i) & 1) else NEG_FLAGS[i] for i in range(5)]


def main():
    seal = json.loads((EV_DIR / "K00_CONSTITUTION_SEAL.json").read_text(encoding="utf-8"))
    actual_const_sha = ks.sha256_file(EV_DIR / "K00_POLICY_CONSTITUTION.json")
    actual_zcc_sha = ks.sha256_file(ZCC_BIN)
    if actual_const_sha != seal["constitution_sha256"]:
        raise RuntimeError("K00 constitution seal mismatch!")
    if actual_zcc_sha != seal["frozen_zcc_sha256"]:
        raise RuntimeError("Frozen zcc SHA-256 mismatch!")

    if BIN_ROOT.exists():
        shutil.rmtree(BIN_ROOT)
    BIN_ROOT.mkdir(parents=True, exist_ok=True)

    # Randomized opaque blind ID assignment
    true_identities = [f"m{m:02d}" for m in FINALISTS] + [f"clone_{src}" for src in CLONE_SOURCES]
    rng = secrets.SystemRandom()
    shuffled = list(true_identities)
    rng.shuffle(shuffled)
    blind_to_true = {f"BLIND_{i + 1:02d}": shuffled[i] for i in range(len(shuffled))}
    true_to_blind = {v: k for k, v in blind_to_true.items()}

    scripts_dir = BIN_ROOT / "scripts"
    scripts_dir.mkdir(parents=True, exist_ok=True)
    lua_script_p = scripts_dir / "lua_bench.lua"
    lua_script_p.write_text(LUA_BENCH_SCRIPT, encoding="utf-8")
    qjs_script_p = scripts_dir / "qjs_bench.js"
    qjs_script_p.write_text(QJS_BENCH_SCRIPT, encoding="utf-8")
    z_src_c = scripts_dir / "zlib_bench.c"
    z_src_c.write_text(ZLIB_BENCH_C, encoding="utf-8")
    cj_src_c = scripts_dir / "cjson_bench.c"
    cj_src_c.write_text(CJSON_BENCH_C, encoding="utf-8")

    up_lua = ROOT / "third_party" / "upstream_deps" / "lua-5.4.6" / "src"
    up_sql = ROOT / "third_party" / "upstream_deps" / "sqlite-amalgamation-3450000"
    up_qjs = ROOT / "third_party" / "upstream_deps" / "quickjs-2024-01-13"
    up_zlib = ROOT / "third_party" / "upstream_deps" / "zlib-1.3.1"
    up_cjson = ROOT / "third_party" / "upstream_deps" / "cJSON-1.7.18"
    bench_dir = ROOT / "tests" / "benchmarks"

    workloads_manifest = {}

    def verify_exe(cmd: list[str], cwd: Path, stdin_txt: str | None) -> str:
        r = subprocess.run(cmd, cwd=str(cwd), input=stdin_txt, capture_output=True, text=True, check=True, timeout=90)
        return r.stdout.strip()

    def build_for_all_identities(wkey: str, builder_fn):
        print(f"[TYFLOS BUILD] Building {wkey} for 6 finalists + 3 blind A/A clones...", flush=True)
        built_by_true = {}
        ref_out = None
        for m in FINALISTS:
            tname = f"m{m:02d}"
            bid = true_to_blind[tname]
            bdir = BIN_ROOT / wkey / bid
            bdir.mkdir(parents=True, exist_ok=True)
            info = builder_fn(m, bdir)
            out = verify_exe(info["cmd"], Path(info["cwd"]), info["stdin"])
            if ref_out is None:
                ref_out = out
            elif out != ref_out:
                raise RuntimeError(f"Output mismatch in {wkey}/{bid}: {out!r} != {ref_out!r}")
            built_by_true[tname] = info

        # Create exact identical-binary clones under separate blind directories
        for src_name in CLONE_SOURCES:
            cname = f"clone_{src_name}"
            bid = true_to_blind[cname]
            bdir = BIN_ROOT / wkey / bid
            bdir.mkdir(parents=True, exist_ok=True)
            src_info = built_by_true[src_name]
            src_exe = Path(src_info["exe"])
            dst_exe = bdir / src_exe.name
            shutil.copy2(src_exe, dst_exe)
            new_cmd = [str(dst_exe) if tok == str(src_exe) else tok for tok in src_info["cmd"]]
            out = verify_exe(new_cmd, bdir, src_info["stdin"])
            if out != ref_out:
                raise RuntimeError(f"Clone mismatch in {wkey}/{bid}")
            built_by_true[cname] = {
                "exe": str(dst_exe),
                "cmd": new_cmd,
                "cwd": str(bdir),
                "stdin": src_info["stdin"],
                "compile_s": src_info["compile_s"],
                "obj_text_bytes": src_info["obj_text_bytes"],
                "binary_sha256": src_info["binary_sha256"],
                "exe_sha256": ks.sha256_file(dst_exe),
            }

        # Populate blind manifest keyed ONLY by BLIND_01..BLIND_09 in sorted order
        blind_entries = {}
        for bid in sorted(blind_to_true.keys()):
            tname = blind_to_true[bid]
            blind_entries[bid] = built_by_true[tname]
        workloads_manifest[wkey] = {"expected_stdout": ref_out, "entries": blind_entries}

    # 1. Six CPU benchmarks
    for bname, bfile in BENCHMARKS:
        src = bench_dir / bfile
        def _b_cpu(m: int, bdir: Path, s=src):
            obj, exe = bdir / "b.o", bdir / "b.out"
            t0 = time.perf_counter()
            subprocess.run([str(ZCC_BIN), "-O2", *mask_flags(m), "-c", str(s), "-o", str(obj)], cwd=str(bdir), check=True, capture_output=True, timeout=60)
            cs = time.perf_counter() - t0
            subprocess.run(["gcc", "-no-pie", str(obj), "-lm", "-o", str(exe)], cwd=str(bdir), check=True, capture_output=True, timeout=60)
            return {
                "exe": str(exe), "cmd": [str(exe)], "cwd": str(bdir), "stdin": None,
                "compile_s": round(cs, 4), "obj_text_bytes": ks.elf_text_size(obj),
                "binary_sha256": ks.sha256_file(obj), "exe_sha256": ks.sha256_file(exe),
            }
        build_for_all_identities(f"cpu_{bname}", _b_cpu)

    # 2. SQLite 3.45.0
    def _b_sql(m: int, sdir: Path):
        sq_o, sh_o, sbin = sdir / "sqlite3.o", sdir / "shell.o", sdir / "sqlite3"
        defs = ["-DSQLITE_THREADSAFE=1", f"-I{up_sql}"]
        t0 = time.perf_counter()
        subprocess.run([str(ZCC_BIN), "-O2", *mask_flags(m), *defs, "-c", str(up_sql / "sqlite3.c"), "-o", str(sq_o)], cwd=str(sdir), check=True, capture_output=True, timeout=180)
        subprocess.run([str(ZCC_BIN), "-O2", *mask_flags(m), *defs, "-c", str(up_sql / "shell.c"), "-o", str(sh_o)], cwd=str(sdir), check=True, capture_output=True, timeout=120)
        cs = time.perf_counter() - t0
        subprocess.run(["gcc", "-no-pie", str(sq_o), str(sh_o), "-o", str(sbin), "-lpthread", "-ldl", "-lm"], cwd=str(sdir), check=True, capture_output=True, timeout=60)
        return {
            "exe": str(sbin), "cmd": [str(sbin), ":memory:"], "cwd": str(sdir), "stdin": SQL_BENCH_SCRIPT,
            "compile_s": round(cs, 4), "obj_text_bytes": ks.elf_text_size(sq_o) + ks.elf_text_size(sh_o),
            "binary_sha256": ks.sha256_file(sq_o), "exe_sha256": ks.sha256_file(sbin),
        }
    build_for_all_identities("sqlite_3_45_0", _b_sql)

    # 3. Lua 5.4.6
    lua_srcs = sorted(p for p in up_lua.glob("*.c") if p.name != "luac.c")
    def _b_lua(m: int, ldir: Path):
        objs = []
        tot_text = 0
        h_combo = hashlib.sha256()
        t0 = time.perf_counter()
        for cf in lua_srcs:
            ob = ldir / f"{cf.stem}.o"
            subprocess.run([str(ZCC_BIN), "-O2", *mask_flags(m), "-DLUA_USE_POSIX", f"-I{up_lua}", "-c", str(cf), "-o", str(ob)], cwd=str(ldir), check=True, capture_output=True, timeout=60)
            tot_text += ks.elf_text_size(ob)
            h_combo.update(ob.read_bytes())
            objs.append(str(ob))
        cs = time.perf_counter() - t0
        lbin = ldir / "lua"
        subprocess.run(["gcc", "-no-pie", *objs, "-o", str(lbin), "-lm", "-ldl"], cwd=str(ldir), check=True, capture_output=True, timeout=60)
        return {
            "exe": str(lbin), "cmd": [str(lbin), str(lua_script_p)], "cwd": str(ldir), "stdin": None,
            "compile_s": round(cs, 4), "obj_text_bytes": tot_text,
            "binary_sha256": h_combo.hexdigest(), "exe_sha256": ks.sha256_file(lbin),
        }
    build_for_all_identities("lua_5_4_6", _b_lua)

    # 4. QuickJS 2024-01-13
    qjs_defs = ["-D_GNU_SOURCE", '-DCONFIG_VERSION="2024-01-13"', "-DCONFIG_BIGNUM", '-DCONFIG_PREFIX="/usr/local"']
    def _b_qjs(m: int, qdir: Path):
        qsrc = qdir / "src"
        qobj = qdir / "obj"
        shutil.copytree(up_qjs, qsrc)
        qobj.mkdir(parents=True, exist_ok=True)
        fl = ["-O2", *mask_flags(m)]
        t0 = time.perf_counter()
        def _cq(cp: Path, extra=None):
            ob = qobj / f"{cp.stem}.o"
            subprocess.run([str(ZCC_BIN), *fl, *qjs_defs, *(extra or []), f"-I{qsrc}", "-c", str(cp), "-o", str(ob)], cwd=str(qobj), check=True, capture_output=True, timeout=180)
            return ob
        lib_objs = [_cq(qsrc / fn) for fn in QJS_LIB_SRCS]
        qjsc_o = _cq(qsrc / "qjsc.c", ['-DCONFIG_CC="gcc"'])
        qjsc_bin = qobj / "qjsc"
        subprocess.run(["gcc", "-no-pie", "-rdynamic", str(qjsc_o), *(str(o) for o in lib_objs), "-o", str(qjsc_bin), "-lm", "-ldl", "-lpthread"], cwd=str(qobj), check=True, capture_output=True, timeout=60)
        subprocess.run([str(qjsc_bin), "-c", "-o", str(qobj / "repl.c"), "-m", "repl.js"], cwd=str(qsrc), check=True, capture_output=True, timeout=60)
        subprocess.run([str(qjsc_bin), "-fbignum", "-c", "-o", str(qobj / "qjscalc.c"), "qjscalc.js"], cwd=str(qsrc), check=True, capture_output=True, timeout=60)
        app_objs = [_cq(qsrc / "qjs.c"), _cq(qobj / "repl.c"), _cq(qobj / "qjscalc.c")]
        cs = time.perf_counter() - t0
        qbin = qobj / "qjs"
        subprocess.run(["gcc", "-no-pie", "-rdynamic", *(str(o) for o in app_objs), *(str(o) for o in lib_objs), "-o", str(qbin), "-lm", "-ldl", "-lpthread"], cwd=str(qobj), check=True, capture_output=True, timeout=60)
        tot_text = sum(ks.elf_text_size(o) for o in (lib_objs + app_objs))
        h_combo = hashlib.sha256()
        for o in (lib_objs + app_objs):
            h_combo.update(o.read_bytes())
        return {
            "exe": str(qbin), "cmd": [str(qbin), str(qjs_script_p)], "cwd": str(qobj), "stdin": None,
            "compile_s": round(cs, 4), "obj_text_bytes": tot_text,
            "binary_sha256": h_combo.hexdigest(), "exe_sha256": ks.sha256_file(qbin),
        }
    build_for_all_identities("quickjs_2024_01_13", _b_qjs)

    # 5. zlib 1.3.1
    def _b_zlib(m: int, zdir: Path):
        h_combo = hashlib.sha256()
        tot_text = 0
        objs = []
        t0 = time.perf_counter()
        for sf in ZLIB_LIB_SRCS:
            o = zdir / f"{sf}.o"
            subprocess.run([str(ZCC_BIN), "-O2", *mask_flags(m), "-DHAVE_UNISTD_H", f"-I{up_zlib}", "-c", str(up_zlib / sf), "-o", str(o)], cwd=str(zdir), check=True, capture_output=True, timeout=60)
            tot_text += ks.elf_text_size(o)
            h_combo.update(o.read_bytes())
            objs.append(str(o))
        od = zdir / "drv.o"
        subprocess.run([str(ZCC_BIN), "-O2", *mask_flags(m), "-DHAVE_UNISTD_H", f"-I{up_zlib}", "-c", str(z_src_c), "-o", str(od)], cwd=str(zdir), check=True, capture_output=True, timeout=60)
        tot_text += ks.elf_text_size(od)
        h_combo.update(od.read_bytes())
        objs.append(str(od))
        cs = time.perf_counter() - t0
        zbin = zdir / "zbench"
        subprocess.run(["gcc", "-no-pie", *objs, "-o", str(zbin)], cwd=str(zdir), check=True, capture_output=True, timeout=60)
        return {
            "exe": str(zbin), "cmd": [str(zbin)], "cwd": str(zdir), "stdin": None,
            "compile_s": round(cs, 4), "obj_text_bytes": tot_text,
            "binary_sha256": h_combo.hexdigest(), "exe_sha256": ks.sha256_file(zbin),
        }
    build_for_all_identities("zlib_1_3_1", _b_zlib)

    # 6. cJSON 1.7.18
    def _b_cjson(m: int, cdir: Path):
        o1, o2, cbin = cdir / "cJSON.o", cdir / "drv.o", cdir / "cjbench"
        t0 = time.perf_counter()
        subprocess.run([str(ZCC_BIN), "-O2", *mask_flags(m), f"-I{up_cjson}", "-c", str(up_cjson / "cJSON.c"), "-o", str(o1)], cwd=str(cdir), check=True, capture_output=True, timeout=60)
        subprocess.run([str(ZCC_BIN), "-O2", *mask_flags(m), f"-I{up_cjson}", "-c", str(cj_src_c), "-o", str(o2)], cwd=str(cdir), check=True, capture_output=True, timeout=60)
        cs = time.perf_counter() - t0
        subprocess.run(["gcc", "-no-pie", str(o1), str(o2), "-lm", "-o", str(cbin)], cwd=str(cdir), check=True, capture_output=True, timeout=60)
        return {
            "exe": str(cbin), "cmd": [str(cbin)], "cwd": str(cdir), "stdin": None,
            "compile_s": round(cs, 4), "obj_text_bytes": ks.elf_text_size(o1) + ks.elf_text_size(o2),
            "binary_sha256": hashlib.sha256(o1.read_bytes() + o2.read_bytes()).hexdigest(), "exe_sha256": ks.sha256_file(cbin),
        }
    build_for_all_identities("cjson_1_7_18", _b_cjson)

    manifest = {
        "schema": "zkaedi.krisis.tyflos_blind_manifest.v1",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "constitution_sha256": actual_const_sha,
        "frozen_zcc_sha256": actual_zcc_sha,
        "blind_ids": sorted(blind_to_true.keys()),
        "workloads": workloads_manifest,
    }
    manifest_bytes = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
    # Self-audit: guarantee ZERO config names leaked into blind manifest
    manifest_text = manifest_bytes.decode("utf-8")
    for leaked in true_identities:
        if leaked in manifest_text:
            raise RuntimeError(f"BLINDING LEAKAGE DETECTED: {leaked!r} found in blind manifest!")

    manifest_path = EV_DIR / "TYFLOS_BLIND_MANIFEST.json"
    manifest_path.write_bytes(manifest_bytes)
    manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()

    unblind_key = {
        "schema": "zkaedi.krisis.tyflos_unblind_key.v1",
        "sealed_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "blind_manifest_sha256": manifest_sha,
        "blind_to_true": blind_to_true,
        "finalists": [f"m{m:02d}" for m in FINALISTS],
        "clones": {f"clone_{s}": s for s in CLONE_SOURCES},
    }
    (EV_DIR / "TYFLOS_UNBLIND_KEY.sealed.json").write_text(json.dumps(unblind_key, indent=2) + "\n", encoding="utf-8")
    print(f"[TYFLOS BUILD] Built 9 x 11 binaries cleanly; blind manifest SHA-256={manifest_sha}", flush=True)


if __name__ == "__main__":
    main()
