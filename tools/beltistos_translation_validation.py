#!/usr/bin/env python3
"""G72: BELTISTOS OMEGA Translation Validation & Full Zero-Regression Suite.
Zero Python assert statements; explicit timeouts; safe under python3 -O -B.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ZCC = ROOT / "zcc"
LUA_SRC_DIR = ROOT / "third_party" / "upstream_deps" / "lua-5.4.6" / "src"
LUA_TESTS_DIR = ROOT / "third_party" / "upstream_deps" / "lua-5.4.6-tests"
AMAL_DIR = ROOT / "third_party" / "upstream_deps" / "sqlite-amalgamation-3450000"
G48_HARNESS_C = ROOT / "tests" / "regressions" / "test_g48_sqlite_official.c"
G51_HARNESS_C = ROOT / "tests" / "regressions" / "test_g51_concurrency.c"
OUT_JSON = ROOT / "evidence" / "beltistos_omega" / "G72_TRANSLATION_VALIDATION.json"
G54_OUT_JSON = ROOT / "evidence" / "beltistos_omega" / "G54_CLEANROOM_BELTISTOS.json"
G49_OUT_JSON = ROOT / "evidence" / "beltistos_omega" / "G49_LONG_DOUBLE_BELTISTOS.json"

OPT_LANES = [
    ("zcc_O0", [str(ZCC), "-O0"]),
    ("zcc_O1", [str(ZCC), "-O1"]),
    ("zcc_O2", [str(ZCC), "-O2"]),
    ("zcc_O3", [str(ZCC), "-O3"]),
    ("zcc_Os", [str(ZCC), "-Os"]),
    ("gcc_O2", ["gcc", "-O2"]),
    ("clang_O2", ["clang", "-O2"]),
]

BENCH_FILES = [
    "bench_matmul.c",
    "bench_sieve.c",
    "bench_crypto_hash.c",
    "bench_sort.c",
    "bench_struct_walk.c",
    "bench_calls_fib.c",
]

SEEDS = ["9020", "9181", "9226", "9234", "9290"]

C99_EDGE_CASES = [
    (
        "ec01_volatile_preservation",
        r"""#include <stdio.h>
#include <stdint.h>
static volatile uint32_t g_mmio = 0x10203040U;
__attribute__((noinline)) uint32_t volatile_probe(volatile int *flag) {
    uint32_t a = g_mmio;
    g_mmio = a ^ 0x01010101U;
    uint32_t b = g_mmio;
    *flag = 7;
    int f1 = *flag;
    *flag = 19;
    int f2 = *flag;
    return a + b + (uint32_t)(f1 * 13 + f2 * 29);
}
int main(void) {
    volatile int slot = 3;
    uint32_t r1 = volatile_probe(&slot);
    uint32_t r2 = volatile_probe(&slot);
    printf("EC01=%u:%u:%u:%d\n", r1, r2, g_mmio, slot);
    return 0;
}
""",
    ),
    (
        "ec02_setjmp_longjmp",
        r"""#include <stdio.h>
#include <setjmp.h>
static jmp_buf g_jb;
static void bounce(int step) {
    if (step == 3) {
        longjmp(g_jb, 42);
    }
}
int main(void) {
    volatile int acc = 10;
    int code = setjmp(g_jb);
    if (code == 0) {
        acc += 5;
        bounce(3);
        acc += 999;
    } else {
        acc += code;
    }
    printf("EC02=%d:%d\n", code, acc);
    return 0;
}
""",
    ),
    (
        "ec03_pointer_aliasing_escape",
        r"""#include <stdio.h>
__attribute__((noinline)) void clobber(int **pp, int *q) {
    **pp = *q + 11;
    *pp = q;
    **pp += 5;
}
int main(void) {
    int x = 100, y = 200;
    int *p = &x;
    clobber(&p, &y);
    printf("EC03=%d:%d:%d\n", x, y, *p);
    return 0;
}
""",
    ),
    (
        "ec04_bitfields_signed_unsigned",
        r"""#include <stdio.h>
#include <stdint.h>
struct BF {
    int s4 : 4;
    unsigned int u5 : 5;
    int s7 : 7;
    unsigned int hi : 16;
};
int main(void) {
    struct BF b;
    b.s4 = -5;
    b.u5 = 29U;
    b.s7 = -41;
    b.hi = 0xBEEFU;
    b.s4 -= 2;
    b.u5 += 5U; /* wraps mod 32 -> 2 */
    printf("EC04=%d:%u:%d:%u\n", (int)b.s4, (unsigned)b.u5, (int)b.s7, (unsigned)b.hi);
    return 0;
}
""",
    ),
    (
        "ec05_shift_edge_cases",
        r"""#include <stdio.h>
#include <stdint.h>
__attribute__((noinline)) int32_t asr32(int32_t x, int s) { return x >> s; }
__attribute__((noinline)) uint32_t lsr32(uint32_t x, int s) { return x >> s; }
__attribute__((noinline)) int64_t asr64(int64_t x, int s) { return x >> s; }
__attribute__((noinline)) uint64_t lsl64(uint64_t x, int s) { return x << s; }
int main(void) {
    int32_t a = asr32(-0x12345678, 7);
    uint32_t b = lsr32(0xEDCBA988U, 7);
    int64_t c = asr64(-0x1122334455667788LL, 17);
    uint64_t d = lsl64(0xCAFEBABE1234ULL, 19);
    printf("EC05=%d:%u:%lld:%llu\n", a, b, (long long)c, (unsigned long long)d);
    return 0;
}
""",
    ),
    (
        "ec06_variadics_va_list",
        r"""#include <stdio.h>
#include <stdarg.h>
static long long vmix(int count, ...) {
    va_list ap;
    va_start(ap, count);
    long long acc = 0;
    for (int i = 0; i < count; i++) {
        if ((i % 3) == 0) {
            acc += va_arg(ap, int);
        } else if ((i % 3) == 1) {
            acc += (long long)(va_arg(ap, double) * 100.0);
        } else {
            acc += va_arg(ap, long long);
        }
    }
    va_end(ap);
    return acc;
}
int main(void) {
    long long r = vmix(6, 7, 1.25, 10000000000LL, -9, 2.5, 42LL);
    printf("EC06=%lld\n", r);
    return 0;
}
""",
    ),
    (
        "ec07_long_double_80bit",
        r"""#include <stdio.h>
#include <string.h>
__attribute__((noinline)) long double ld_fma(long double a, long double b, long double c) {
    return (a * b) + c;
}
int main(void) {
    long double p = 1.0L + 0x1p-63L;
    long double r = ld_fma(p, 1.5L, -0.5L);
    unsigned char raw[10];
    memset(raw, 0, sizeof(raw));
    memcpy(raw, &p, 10);
    printf("EC07=%zu:%.21Lf:%02x%02x%02x%02x\n", sizeof(long double), r, raw[0], raw[1], raw[8], raw[9]);
    return 0;
}
""",
    ),
    (
        "ec08_vla_and_alloca",
        r"""#include <stdio.h>
#include <alloca.h>
__attribute__((noinline)) int run_vla(int n) {
    int arr[n];
    int *dyn = (int *)alloca((size_t)n * sizeof(int));
    int sum = 0;
    for (int i = 0; i < n; i++) {
        arr[i] = (i * 7) ^ 3;
        dyn[i] = i + 11;
    }
    for (int i = 0; i < n; i++) {
        sum += arr[i] * dyn[n - 1 - i];
    }
    return sum;
}
int main(void) {
    printf("EC08=%d:%d\n", run_vla(7), run_vla(13));
    return 0;
}
""",
    ),
    (
        "ec09_switch_fallthrough",
        r"""#include <stdio.h>
__attribute__((noinline)) int sw_eval(int k) {
    int acc = 10;
    switch (k) {
        case -3: acc += 100;
        case -1: acc += 20; break;
        case 0:  acc += 3;
        case 2:  acc += 5; break;
        default: acc -= 7; break;
    }
    return acc;
}
int main(void) {
    printf("EC09=%d:%d:%d:%d:%d\n", sw_eval(-3), sw_eval(-1), sw_eval(0), sw_eval(2), sw_eval(99));
    return 0;
}
""",
    ),
    (
        "ec10_goto_cross_block_liveness",
        r"""#include <stdio.h>
__attribute__((noinline)) int goto_machine(int n) {
    int a = 3, b = 5, c = 7, i = 0;
    if (n <= 0) goto done;
loop:
    a = (a * 13 + i) ^ b;
    b = (b + a + 1) & 0x7fff;
    c += (a ^ b) - i;
    i++;
    if ((i & 1) && i < n) goto skip_add;
    c += 17;
skip_add:
    if (i < n) goto loop;
done:
    return a + b + c;
}
int main(void) {
    printf("EC10=%d:%d\n", goto_machine(0), goto_machine(11));
    return 0;
}
""",
    ),
    (
        "ec11_struct_value_ret_and_copy",
        r"""#include <stdio.h>
typedef struct { long a; long b; } Pair16;
typedef struct { long x; long y; long z; long w; } Quad32;
__attribute__((noinline)) Pair16 mk_pair(long u, long v) {
    Pair16 p;
    p.a = u * 3 + 1;
    p.b = v ^ 0x5a5aL;
    return p;
}
__attribute__((noinline)) Quad32 mk_quad(Pair16 p, long k) {
    Quad32 q;
    q.x = p.a + k;
    q.y = p.b - k;
    q.z = p.a ^ p.b;
    q.w = k * 17;
    return q;
}
int main(void) {
    Pair16 p = mk_pair(19, 44);
    Quad32 q = mk_quad(p, 9);
    Quad32 q2 = q;
    q2.x += 100;
    printf("EC11=%ld:%ld:%ld:%ld:%ld\n", q.x, q.y, q.z, q.w, q2.x);
    return 0;
}
""",
    ),
    (
        "ec12_unsigned_wrap_and_narrow",
        r"""#include <stdio.h>
#include <stdint.h>
__attribute__((noinline)) uint32_t mix32(uint32_t a, uint32_t b) {
    uint16_t lo = (uint16_t)(a + b);
    uint8_t bt = (uint8_t)(a - b);
    return ((uint32_t)lo << 8) ^ (uint32_t)bt ^ (a * 0x9e3779b1U);
}
int main(void) {
    uint64_t u = 0xfffffffffffffffaULL;
    u += 20ULL;
    printf("EC12=%llu:%u\n", (unsigned long long)u, mix32(0xffffff00U, 0x201U));
    return 0;
}
""",
    ),
    (
        "ec13_mutual_recursion_and_static",
        r"""#include <stdio.h>
static int odd_fn(int n);
static int even_fn(int n) {
    static int calls = 0;
    calls++;
    if (n <= 0) return calls;
    return odd_fn(n - 1) + 2;
}
static int odd_fn(int n) {
    if (n <= 0) return 1;
    return even_fn(n - 1) + 3;
}
int main(void) {
    int r1 = even_fn(10);
    int r2 = odd_fn(7);
    printf("EC13=%d:%d\n", r1, r2);
    return 0;
}
""",
    ),
    (
        "ec14_static_leaf_and_nonleaf_inline_mix",
        r"""#include <stdio.h>
static int leaf_calc(int x, int y) {
    int t = (x * 5) + (y ^ 3);
    return t - (x & y);
}
__attribute__((noinline)) int non_leaf(int k) {
    int acc = 0;
    for (int i = 0; i < 6; i++) {
        acc += leaf_calc(k + i, i * 3);
    }
    return acc;
}
int main(void) {
    int s = leaf_calc(11, 22) + non_leaf(9);
    printf("EC14=%d\n", s);
    return 0;
}
""",
    ),
    (
        "ec15_short_circuit_side_effects",
        r"""#include <stdio.h>
static int g_hits = 0;
static int hit(int v) {
    g_hits = g_hits * 10 + v;
    return v != 0;
}
int main(void) {
    int r1 = (hit(0) && hit(2)) ? 1 : 0;
    int r2 = (hit(3) || hit(4)) ? 1 : 0;
    int r3 = (hit(5) && hit(0)) ? 1 : 0;
    int r4 = (hit(0) || hit(6)) ? 1 : 0;
    printf("EC15=%d:%d:%d:%d:%d\n", r1, r2, r3, r4, g_hits);
    return 0;
}
""",
    ),
]


def log(msg: str) -> None:
    print(f"[{datetime.datetime.now(datetime.timezone.utc).strftime('%H:%M:%SZ')}] {msg}", flush=True)


def run_cmd(cmd, cwd=None, input_text=None, timeout=60):
    t0 = time.monotonic()
    p = subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        input=input_text,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    return {
        "rc": p.returncode,
        "stdout": p.stdout,
        "stderr": p.stderr,
        "elapsed_s": round(time.monotonic() - t0, 4),
    }


def diff_compile_run(name: str, sources: list[Path], workdir: Path, link_flags: list[str] | None = None) -> dict:
    extra = link_flags or []
    lane_results = {}
    ref_stdout = None
    all_ok = True
    case_dir = workdir / name
    case_dir.mkdir(parents=True, exist_ok=True)
    for lane_name, cc_cmd in OPT_LANES:
        out_bin = case_dir / f"bin_{lane_name}"
        objs = []
        comp_ok = True
        comp_err = ""
        for idx, src in enumerate(sources):
            obj = case_dir / f"{lane_name}_{idx}.o"
            r = run_cmd(cc_cmd + ["-c", str(src), "-o", str(obj)], cwd=case_dir, timeout=60)
            if r["rc"] != 0:
                comp_ok = False
                comp_err = (r["stdout"] + r["stderr"])[-400:]
                break
            objs.append(str(obj))
        if not comp_ok:
            all_ok = False
            lane_results[lane_name] = {"status": "FAIL", "stage": "compile", "err": comp_err}
            continue
        linker = ["gcc", "-no-pie"] if lane_name.startswith("zcc") else [cc_cmd[0]]
        rl = run_cmd(linker + objs + ["-o", str(out_bin)] + extra, cwd=case_dir, timeout=30)
        if rl["rc"] != 0:
            all_ok = False
            lane_results[lane_name] = {"status": "FAIL", "stage": "link", "err": (rl["stdout"] + rl["stderr"])[-400:]}
            continue
        rr = run_cmd([str(out_bin)], cwd=case_dir, timeout=30)
        if rr["rc"] != 0:
            all_ok = False
            lane_results[lane_name] = {"status": "FAIL", "stage": "run", "rc": rr["rc"], "err": rr["stderr"][-400:]}
            continue
        if ref_stdout is None:
            ref_stdout = rr["stdout"]
        matched = (rr["stdout"] == ref_stdout)
        if not matched:
            all_ok = False
        lane_results[lane_name] = {
            "status": "PASS" if matched else "FAIL",
            "rc": rr["rc"],
            "stdout_preview": rr["stdout"].strip()[:120],
            "matches_reference": matched,
        }
    return {
        "name": name,
        "status": "PASS" if (all_ok and ref_stdout is not None) else "FAIL",
        "reference_stdout": (ref_stdout or "").strip()[:120],
        "lanes": lane_results,
    }


def check_volatile_asm(c_path: Path, workdir: Path) -> dict:
    asm_path = workdir / "ec01_volatile_O2.s"
    r = run_cmd([str(ZCC), "-O2", "-S", str(c_path), "-o", str(asm_path)], cwd=workdir, timeout=30)
    if r["rc"] != 0 or not asm_path.is_file():
        return {"status": "FAIL", "err": (r["stdout"] + r["stderr"])[-300:]}
    asm_txt = asm_path.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"volatile_probe:(.*?)(?:\n[a-zA-Z_][a-zA-Z0-9_]*:|\Z)", asm_txt, flags=re.S)
    body = m.group(1) if m else ""
    mem_refs = len(re.findall(r"\(%[a-z0-9]+\)", body))
    rip_refs = len(re.findall(r"g_mmio\(%rip\)|%[a-z0-9]+\(%rip\)", body))
    ok = (rip_refs >= 3 and mem_refs >= 4)
    return {
        "status": "PASS" if ok else "FAIL",
        "g_mmio_rip_accesses": rip_refs,
        "pointer_mem_accesses": mem_refs,
    }


def run_lua_regression(workdir: Path) -> dict:
    c_files = sorted(p for p in LUA_SRC_DIR.glob("*.c") if p.name != "luac.c")
    results = {}
    all_ok = True
    for opt in ("-O1", "-O2"):
        ldir = workdir / f"lua_{opt.strip('-')}"
        odir = ldir / "objs"
        odir.mkdir(parents=True, exist_ok=True)
        bin_lua = ldir / "lua_bin"

        def _c(src: Path):
            obj = odir / f"{src.stem}.o"
            r = run_cmd([str(ZCC), opt, "-DLUA_USE_POSIX", "-c", str(src), "-o", str(obj)], cwd=odir, timeout=45)
            return src.name, str(obj), r["rc"], r["stderr"]

        objs = []
        errs = []
        with ThreadPoolExecutor(max_workers=8) as pool:
            for name, obj, rc, err in pool.map(_c, c_files):
                if rc != 0:
                    errs.append({"file": name, "rc": rc, "stderr": err[-300:]})
                else:
                    objs.append(obj)
        if errs:
            all_ok = False
            results[opt] = {"status": "FAIL", "stage": "compile", "errors": errs}
            continue
        rl = run_cmd(["gcc", "-no-pie"] + objs + ["-o", str(bin_lua), "-lm", "-ldl"], cwd=ldir, timeout=30)
        if rl["rc"] != 0:
            all_ok = False
            results[opt] = {"status": "FAIL", "stage": "link", "stderr": rl["stderr"][-400:]}
            continue
        rr = run_cmd([str(bin_lua), "-e", "_U=true", "all.lua"], cwd=LUA_TESTS_DIR, timeout=180)
        ok = (rr["rc"] == 0 and "final OK !!!" in rr["stdout"])
        if not ok:
            all_ok = False
        results[opt] = {
            "status": "PASS" if ok else "FAIL",
            "rc": rr["rc"],
            "elapsed_s": rr["elapsed_s"],
            "has_final_ok": ("final OK !!!" in rr["stdout"]),
            "tail": rr["stdout"].splitlines()[-4:] if rr["stdout"] else [],
        }
    return {"status": "PASS" if all_ok else "FAIL", "lanes": results}


def run_sqlite_and_wal_regression(workdir: Path) -> dict:
    sqlite3_c = AMAL_DIR / "sqlite3.c"
    shell_c = AMAL_DIR / "shell.c"
    inc_flag = f"-I{AMAL_DIR}"
    sdir = workdir / "sqlite_o2"
    sdir.mkdir(parents=True, exist_ok=True)
    obj_sq = sdir / "sqlite3.o"
    obj_sh = sdir / "shell.o"
    obj_capi = sdir / "capi.o"
    obj_wal = sdir / "wal.o"
    bin_cli = sdir / "sqlite3_zcc"
    bin_capi = sdir / "capi_zcc"
    bin_wal = sdir / "wal_zcc"

    r1 = run_cmd([str(ZCC), "-O2", "-DSQLITE_THREADSAFE=1", inc_flag, "-c", str(sqlite3_c), "-o", str(obj_sq)], cwd=sdir, timeout=90)
    r2 = run_cmd([str(ZCC), "-O2", "-DSQLITE_THREADSAFE=1", inc_flag, "-c", str(shell_c), "-o", str(obj_sh)], cwd=sdir, timeout=90)
    r3 = run_cmd([str(ZCC), "-O2", "-DSQLITE_THREADSAFE=1", inc_flag, "-c", str(G48_HARNESS_C), "-o", str(obj_capi)], cwd=sdir, timeout=60)
    r4 = run_cmd([str(ZCC), "-O2", "-DSQLITE_THREADSAFE=1", inc_flag, "-c", str(G51_HARNESS_C), "-o", str(obj_wal)], cwd=sdir, timeout=60)
    if any(x["rc"] != 0 for x in (r1, r2, r3, r4)):
        return {"status": "FAIL", "stage": "compile", "rcs": [r1["rc"], r2["rc"], r3["rc"], r4["rc"]]}

    l1 = run_cmd(["gcc", "-no-pie", str(obj_sq), str(obj_sh), "-o", str(bin_cli), "-lpthread", "-ldl", "-lm"], cwd=sdir, timeout=30)
    l2 = run_cmd(["gcc", "-no-pie", str(obj_sq), str(obj_capi), "-o", str(bin_capi), "-lpthread", "-ldl", "-lm"], cwd=sdir, timeout=30)
    l3 = run_cmd(["gcc", "-no-pie", str(obj_sq), str(obj_wal), "-o", str(bin_wal), "-lpthread", "-ldl", "-lm"], cwd=sdir, timeout=30)
    if any(x["rc"] != 0 for x in (l1, l2, l3)):
        return {"status": "FAIL", "stage": "link", "rcs": [l1["rc"], l2["rc"], l3["rc"]]}

    db_wal = sdir / "g48_wal.db"
    capi_run = run_cmd([str(bin_capi), str(db_wal)], cwd=sdir, timeout=60)
    cli_run = run_cmd(
        [str(bin_cli), ":memory:"],
        cwd=sdir,
        input_text=(
            "WITH RECURSIVE cnt(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM cnt WHERE x<12) "
            "SELECT COUNT(*), SUM(x) FROM cnt;\n"
        ),
        timeout=30,
    )
    wal_runs = {}
    wal_ok = True
    for nth in (1, 4, 8):
        wdb = sdir / f"conc_{nth}.db"
        wr = run_cmd([str(bin_wal), str(wdb), str(nth), "15"], cwd=sdir, timeout=60)
        ok_w = (wr["rc"] == 0 and "status=PASS" in wr["stdout"])
        if not ok_w:
            wal_ok = False
        wal_runs[str(nth)] = {"rc": wr["rc"], "status": "PASS" if ok_w else "FAIL", "line": wr["stdout"].strip()[:160]}

    capi_ok = (capi_run["rc"] == 0 and "FAIL|" not in capi_run["stdout"])
    cli_ok = (cli_run["rc"] == 0 and cli_run["stdout"].strip() == "12|78")
    all_ok = (capi_ok and cli_ok and wal_ok)
    return {
        "status": "PASS" if all_ok else "FAIL",
        "capi_rc": capi_run["rc"],
        "capi_lines": len(capi_run["stdout"].splitlines()),
        "cli_stdout": cli_run["stdout"].strip(),
        "wal_threads": wal_runs,
    }


def run_g49_and_g54_and_warnings() -> dict:
    # G49 long double (run existing script, relocate report into evidence/beltistos_omega/)
    heg_dir = ROOT / "evidence" / "hegemonikon_omega"
    preexisting_heg = heg_dir.exists()
    r_g49 = run_cmd([sys.executable, "-O", "-B", str(ROOT / "tests" / "test_g49_long_double_abi.py")], cwd=ROOT, timeout=120)
    src_g49 = heg_dir / "LONG_DOUBLE_ABI_CONFORMANCE.json"
    if src_g49.is_file():
        G49_OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
        G49_OUT_JSON.write_text(src_g49.read_text(encoding="utf-8"), encoding="utf-8")
        if not preexisting_heg:
            shutil.rmtree(heg_dir, ignore_errors=True)
    g49_ok = (r_g49["rc"] == 0 and G49_OUT_JSON.is_file())

    # G54 cleanroom build/install/uninstall
    r_g54 = run_cmd(
        [sys.executable, "-O", "-B", str(ROOT / "tools" / "g54_cleanroom_developer_test.py"), "--out-json", str(G54_OUT_JSON)],
        cwd=ROOT,
        timeout=300,
    )
    g54_ok = (r_g54["rc"] == 0 and G54_OUT_JSON.is_file())

    # Strict warnings: GCC, Clang, MinGW
    r_wg = run_cmd(["make", "check-warnings", "STRICT_WARNINGS=1"], cwd=ROOT, timeout=120)
    r_wc = run_cmd(["make", "check-warnings-clang", "STRICT_WARNINGS=1"], cwd=ROOT, timeout=120)
    r_wm = run_cmd(
        [
            "x86_64-w64-mingw32-gcc",
            "-O0", "-Wall", "-Wextra", "-Werror", "-fno-asynchronous-unwind-tables",
            "-g0", "-DZCC_REAL_TELEMETRY", "-D__USE_MINGW_ANSI_STDIO=1",
            "-Iinclude", "-I.", "-Isrc", "-fsyntax-only", "src/codegen.c",
        ],
        cwd=ROOT,
        timeout=60,
    )
    return {
        "g49_long_double_abi": {"status": "PASS" if g49_ok else "FAIL", "rc": r_g49["rc"], "out_json": str(G49_OUT_JSON.relative_to(ROOT))},
        "g54_cleanroom_install": {"status": "PASS" if g54_ok else "FAIL", "rc": r_g54["rc"], "out_json": str(G54_OUT_JSON.relative_to(ROOT))},
        "warnings_gcc_strict": {"status": "PASS" if r_wg["rc"] == 0 else "FAIL", "rc": r_wg["rc"]},
        "warnings_clang_strict": {"status": "PASS" if r_wc["rc"] == 0 else "FAIL", "rc": r_wc["rc"]},
        "warnings_mingw_codegen_strict": {"status": "PASS" if r_wm["rc"] == 0 else "FAIL", "rc": r_wm["rc"]},
    }


def main() -> int:
    if not ZCC.is_file():
        raise RuntimeError(f"Missing compiler binary: {ZCC}")

    with tempfile.TemporaryDirectory(prefix="zcc_g72_tv_") as tmp_str:
        tmp = Path(tmp_str)

        log("Starting G72: 6 CPU benchmarks x 7 lanes...")
        bench_results = []
        for bfile in BENCH_FILES:
            src = ROOT / "tests" / "benchmarks" / bfile
            res = diff_compile_run(src.stem, [src], tmp)
            bench_results.append(res)
            log(f"  {src.stem}: {res['status']}")

        log("Running G56 5 historical metamorphic seed pairs (a & b) x 7 lanes...")
        seed_results = []
        for seed in SEEDS:
            sa = ROOT / "tests" / "regressions" / "seed_oracle" / f"seed_{seed}_a.c"
            sb = ROOT / "tests" / "regressions" / "seed_oracle" / f"seed_{seed}_b.c"
            ra = diff_compile_run(f"seed_{seed}_a", [sa], tmp)
            rb = diff_compile_run(f"seed_{seed}_b", [sb], tmp)
            pair_ok = (
                ra["status"] == "PASS"
                and rb["status"] == "PASS"
                and ra["reference_stdout"] == rb["reference_stdout"]
            )
            res = {
                "name": f"seed_{seed}",
                "status": "PASS" if pair_ok else "FAIL",
                "metamorphic_parity": (ra["reference_stdout"] == rb["reference_stdout"]),
                "variant_a": ra,
                "variant_b": rb,
            }
            seed_results.append(res)
            log(f"  seed_{seed}: {res['status']}")

        log("Running 15 C99 semantic edge-case programs x 7 lanes...")
        edge_results = []
        volatile_asm_audit = None
        for cname, csrc in C99_EDGE_CASES:
            cpath = tmp / f"{cname}.c"
            cpath.write_text(csrc, encoding="utf-8")
            extra = ["-lm"] if cname == "ec07_long_double_80bit" else []
            res = diff_compile_run(cname, [cpath], tmp, link_flags=extra)
            if cname == "ec01_volatile_preservation":
                volatile_asm_audit = check_volatile_asm(cpath, tmp)
                res["volatile_asm_audit"] = volatile_asm_audit
            edge_results.append(res)
            log(f"  {cname}: {res['status']}")

        log("Running fail-closed negative control...")
        bad_c = tmp / "neg_bad_syntax.c"
        bad_c.write_text("int main(void { return ; }\n", encoding="utf-8")
        r_neg_syntax = run_cmd([str(ZCC), "-O2", str(bad_c), "-o", str(tmp / "neg_bad")], cwd=tmp, timeout=20)
        div_a = tmp / "div_a.c"
        div_b = tmp / "div_b.c"
        div_a.write_text('#include <stdio.h>\nint main(void){puts("ONE");return 0;}\n', encoding="utf-8")
        div_b.write_text('#include <stdio.h>\nint main(void){puts("TWO");return 0;}\n', encoding="utf-8")
        ra = run_cmd([str(ZCC), "-O2", str(div_a), "-o", str(tmp / "bin_a")], cwd=tmp, timeout=20)
        rb = run_cmd([str(ZCC), "-O2", str(div_b), "-o", str(tmp / "bin_b")], cwd=tmp, timeout=20)
        oa = run_cmd([str(tmp / "bin_a")], cwd=tmp, timeout=20)
        ob = run_cmd([str(tmp / "bin_b")], cwd=tmp, timeout=20)
        neg_ctrl = {
            "syntax_error_rejected": (r_neg_syntax["rc"] != 0),
            "divergence_detected": (ra["rc"] == 0 and rb["rc"] == 0 and oa["stdout"] != ob["stdout"]),
        }
        neg_ctrl["status"] = "PASS" if (neg_ctrl["syntax_error_rejected"] and neg_ctrl["divergence_detected"]) else "FAIL"
        log(f"  negative_control: {neg_ctrl['status']}")

        log("Running G47 Lua 5.4.6 official test suite (-O1 & -O2)...")
        lua_res = run_lua_regression(tmp)
        log(f"  lua_regression: {lua_res['status']}")

        log("Running G48 SQLite C API/CLI & G51 WAL concurrency (-O2)...")
        sqlite_res = run_sqlite_and_wal_regression(tmp)
        log(f"  sqlite_wal_regression: {sqlite_res['status']}")

    log("Running G49 long double ABI, G54 cleanroom install & strict GCC/Clang/MinGW warnings...")
    compat_res = run_g49_and_g54_and_warnings()
    for k, v in compat_res.items():
        log(f"  {k}: {v['status']}")

    all_checks_ok = (
        all(x["status"] == "PASS" for x in bench_results)
        and all(x["status"] == "PASS" for x in seed_results)
        and all(x["status"] == "PASS" for x in edge_results)
        and (volatile_asm_audit is not None and volatile_asm_audit["status"] == "PASS")
        and neg_ctrl["status"] == "PASS"
        and lua_res["status"] == "PASS"
        and sqlite_res["status"] == "PASS"
        and all(v["status"] == "PASS" for v in compat_res.values())
    )

    commit = run_cmd(["git", "-c", "safe.directory=*", "rev-parse", "HEAD"], cwd=ROOT, timeout=15)["stdout"].strip()
    report = {
        "schema": "zkaedi.beltistos.translation_validation.v1",
        "gate": "G72",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "commit": commit,
        "lanes": [lane for lane, _ in OPT_LANES],
        "cpu_benchmarks": bench_results,
        "historical_5_seeds": seed_results,
        "c99_edge_cases": edge_results,
        "negative_control": neg_ctrl,
        "lua_5_4_6_regression": lua_res,
        "sqlite_and_wal_regression": sqlite_res,
        "abi_cleanroom_and_warnings": compat_res,
        "summary": {
            "benchmarks_passed": sum(1 for x in bench_results if x["status"] == "PASS"),
            "benchmarks_total": len(bench_results),
            "seeds_passed": sum(1 for x in seed_results if x["status"] == "PASS"),
            "seeds_total": len(seed_results),
            "edge_cases_passed": sum(1 for x in edge_results if x["status"] == "PASS"),
            "edge_cases_total": len(edge_results),
        },
        "verdict": "PASS" if all_checks_ok else "FAIL",
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    log(f"G72_COMPLETE verdict={report['verdict']} out={OUT_JSON}")
    return 0 if all_checks_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
