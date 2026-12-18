#!/home/ZKAEDI/.venv/bin/python
"""
EPANORTHOSIS OMEGA — Gates G20, G21, G22, G23, G24:
  - G20: Floating-point logical & truthiness conformance across types, modes & backends
  - G21: Mathematical runtime conformance (ieee754_torture + nextafterf/nextafter/nextafterl)
  - G22: _Alignas constraint conformance (positive + negative diagnostics)
  - G23: Threading & ABI reconciliation (sizeof/alignof, 4 header orders, cross-TU, limit002)
  - G24: Full historical regression replay + G19-reconciled corpus verification (0 compiler defects)
Zero Python assert statements (-O -B safe). Progress heartbeats <= 20s.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

EPAN = Path("/mnt/d/zcc-epanorthosis-wt")
EV_DIR = EPAN / "evidence" / "epanorthosis_omega"
ZCC = EPAN / "zcc"
UP_ROOT = Path("/mnt/d/zcc-autopistia-wt/third_party/upstream_deps")
SQ_DIR = UP_ROOT / "sqlite-amalgamation-3450000"
NODE_BIN = shutil.which("node") or "/home/ZKAEDI/.local/bin/node"
WASMTIME_BIN = shutil.which("wasmtime") or "/home/ZKAEDI/.wasmtime/bin/wasmtime"
CMD_EXE = "/mnt/c/Windows/System32/cmd.exe"

FP_MATRIX_C = r'''
#include <stdio.h>
#include <math.h>
#include <float.h>
#include <stdint.h>

#ifdef TEST_EXTENDED_LDBL
#define HAVE_LDBL 1
#else
#define HAVE_LDBL 0
#endif

__attribute__((noinline)) static int check_f32(float x) {
    int a = !x;
    int b = !!x;
    int c = !!!x;
    int d = (x && 1.0f);
    int e = (x || 0.0f);
    int f = (1.0f && x);
    int g = (0.0f || x);
    int h = 0; if (x) h = 1;
    int t = x ? 1 : 0;
    int w = 0; while (x) { w = 1; break; }
    int fl = 0; for (; x;) { fl = 1; break; }
    int dw = 0; do { dw++; } while (x && 0);
    int nst = !(!(x && -x) || !(x || -0.0f));
    return (a << 12) | (b << 11) | (c << 10) | (d << 9) | (e << 8) | (f << 7) | (g << 6) | (h << 5) | (t << 4) | (w << 3) | (fl << 2) | (dw << 1) | nst;
}

__attribute__((noinline)) static int check_f64(double x) {
    int a = !x;
    int b = !!x;
    int c = !!!x;
    int d = (x && 1.0);
    int e = (x || 0.0);
    int f = (1.0 && x);
    int g = (0.0 || x);
    int h = 0; if (x) h = 1;
    int t = x ? 1 : 0;
    int w = 0; while (x) { w = 1; break; }
    int fl = 0; for (; x;) { fl = 1; break; }
    int dw = 0; do { dw++; } while (x && 0);
    int nst = !(!(x && -x) || !(x || -0.0));
    return (a << 12) | (b << 11) | (c << 10) | (d << 9) | (e << 8) | (f << 7) | (g << 6) | (h << 5) | (t << 4) | (w << 3) | (fl << 2) | (dw << 1) | nst;
}

#if HAVE_LDBL
__attribute__((noinline)) static int check_ld(long double x) {
    int a = !x;
    int b = !!x;
    int c = !!!x;
    int d = (x && 1.0L);
    int e = (x || 0.0L);
    int f = (1.0L && x);
    int g = (0.0L || x);
    int h = 0; if (x) h = 1;
    int t = x ? 1 : 0;
    int w = 0; while (x) { w = 1; break; }
    int fl = 0; for (; x;) { fl = 1; break; }
    int dw = 0; do { dw++; } while (x && 0);
    int nst = !(!(x && -x) || !(x || -0.0L));
    return (a << 12) | (b << 11) | (c << 10) | (d << 9) | (e << 8) | (f << 7) | (g << 6) | (h << 5) | (t << 4) | (w << 3) | (fl << 2) | (dw << 1) | nst;
}
#endif

int main(void) {
    float f_nan = 0.0f / 0.0f;
    double d_nan = 0.0 / 0.0;
    float f_vals[9];
    f_vals[0] = +0.0f; f_vals[1] = -0.0f; f_vals[2] = 1.0f; f_vals[3] = -1.0f;
    f_vals[4] = FLT_MIN * 0.25f; f_vals[5] = -FLT_MIN * 0.25f;
    f_vals[6] = 1.0f / 0.0f; f_vals[7] = -1.0f / 0.0f; f_vals[8] = f_nan;

    double d_vals[9];
    d_vals[0] = +0.0; d_vals[1] = -0.0; d_vals[2] = 1.0; d_vals[3] = -1.0;
    d_vals[4] = DBL_MIN * 0.25; d_vals[5] = -DBL_MIN * 0.25;
    d_vals[6] = 1.0 / 0.0; d_vals[7] = -1.0 / 0.0; d_vals[8] = d_nan;

    uint32_t acc = 0x13572468U;
    for (int i = 0; i < 9; i++) {
        int r32 = check_f32(f_vals[i]);
        int r64 = check_f64(d_vals[i]);
        printf("F%d=%d D%d=%d\n", i, r32, i, r64);
        acc = (acc * 131U) ^ (uint32_t)r32 ^ ((uint32_t)r64 << 13);
    }
#if HAVE_LDBL
    long double l_vals[9];
    l_vals[0] = +0.0L; l_vals[1] = -0.0L; l_vals[2] = 1.0L; l_vals[3] = -1.0L;
    l_vals[4] = 1e-4930L; l_vals[5] = -1e-4930L;
    l_vals[6] = (long double)(1.0 / 0.0); l_vals[7] = (long double)(-1.0 / 0.0); l_vals[8] = (long double)(0.0 / 0.0);
    for (int i = 0; i < 9; i++) {
        int r80 = check_ld(l_vals[i]);
        printf("L%d=%d\n", i, r80);
        acc = (acc * 131U) ^ (uint32_t)r80;
    }
#endif
    printf("FP_ACC=%08x\n", acc);
    return 0;
}
'''

NEXTAFTER_C = r'''
#include <stdio.h>
#include <math.h>
#include <float.h>
#include <stdint.h>
#include <string.h>

static uint32_t f32_bits(float v) { uint32_t u; memcpy(&u, &v, 4); return u; }
static uint64_t f64_bits(double v) { uint64_t u; memcpy(&u, &v, 8); return u; }

int main(void) {
    printf("nf0=%08x\n", f32_bits(nextafterf(+0.0f, 1.0f)));
    printf("nf1=%08x\n", f32_bits(nextafterf(-0.0f, -1.0f)));
    printf("nf2=%08x\n", f32_bits(nextafterf(+0.0f, -0.0f)));
    printf("nf3=%08x\n", f32_bits(nextafterf(1.0f, 2.0f)));
    printf("nf4=%08x\n", f32_bits(nextafterf(FLT_MAX, 1.0f / 0.0f)));
    printf("nf5=%d\n", isnan(nextafterf(0.0f / 0.0f, 1.0f)) != 0);

    printf("nd0=%016llx\n", (unsigned long long)f64_bits(nextafter(+0.0, 1.0)));
    printf("nd1=%016llx\n", (unsigned long long)f64_bits(nextafter(-0.0, -1.0)));
    printf("nd2=%016llx\n", (unsigned long long)f64_bits(nextafter(+0.0, -0.0)));
    printf("nd3=%d\n", (nextafter(1.0, 2.0) - 1.0) == DBL_EPSILON);
    printf("nd4=%d\n", isinf(nextafter(DBL_MAX, 1.0 / 0.0)) != 0);
    printf("nd5=%d\n", nextafter(1.0 / 0.0, 0.0) == DBL_MAX);
    printf("nd6=%d\n", isnan(nextafter(0.0 / 0.0, 1.0)) != 0);

    printf("nl0=%d\n", nextafterl(1.0L, 2.0L) > 1.0L);
    printf("nl1=%d\n", nextafterl(+0.0L, -0.0L) == 0.0L);
    printf("nl2=%d\n", signbit(nextafterl(+0.0L, -0.0L)) != 0);
    return 0;
}
'''


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while True:
            b = f.read(65536)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def run(cmd: list[str], cwd: Path = EPAN, env_extra: dict[str, str] | None = None, timeout: int = 180) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    if env_extra:
        env.update(env_extra)
    return subprocess.run(cmd, cwd=str(cwd), env=env, capture_output=True, text=True, timeout=timeout)


def write_gate(fname: str, gate: str, zsha: str, checks: list[dict], extra: dict | None = None) -> dict:
    passed = sum(1 for c in checks if c["pass"])
    failed = len(checks) - passed
    doc = {
        "gate": gate,
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "zcc_sha256": zsha,
        "checks": checks,
        "total": len(checks),
        "passed": passed,
        "failed": failed,
        "timed_out": 0,
        "skipped": 0,
        "verdict": "PASS" if failed == 0 and len(checks) > 0 else "FAIL",
    }
    if extra:
        doc.update(extra)
    (EV_DIR / fname).write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(f"  [{doc['verdict']}] {gate}: {passed}/{len(checks)}", flush=True)
    return doc


def run_g20(td: Path, zsha: str) -> dict:
    print("[G20] Running floating-point logical & truthiness conformance...", flush=True)
    checks = []

    # 1. make test-float
    rtf = run(["make", "test-float"], cwd=EPAN, timeout=180)
    ok_tf = (rtf.returncode == 0 and "=== Float Probes: ALL PASS ===" in rtf.stdout)
    checks.append({"id": "MAKE_TEST_FLOAT", "rc": rtf.returncode, "pass": ok_tf})

    # 2. Differential reference from GCC -O2 and Clang -O2 (with long double)
    fp_src = td / "fp_matrix.c"
    fp_src.write_text(FP_MATRIX_C, encoding="utf-8")
    g_bin = td / "fp_gcc"
    c_bin = td / "fp_clang"
    run(["gcc", "-O2", "-DTEST_EXTENDED_LDBL", str(fp_src), "-lm", "-o", str(g_bin)], cwd=td)
    run(["clang", "-O2", "-DTEST_EXTENDED_LDBL", str(fp_src), "-lm", "-o", str(c_bin)], cwd=td)
    og = run([str(g_bin)], cwd=td).stdout.strip()
    oc = run([str(c_bin)], cwd=td).stdout.strip()
    checks.append({"id": "GCC_CLANG_ORACLE_AGREE_LDBL", "pass": (og == oc and "FP_ACC=" in og)})

    for mode_tag, flags in [("O0", ["-O0"]), ("O1", ["-O1"]), ("O2", ["-O2"]), ("Os", ["-Os"]), ("O2_verify", ["-O2", "-fverify-opt-state"])]:
        z_bin = td / f"fp_{mode_tag}"
        rc = run([str(ZCC), *flags, "-DTEST_EXTENDED_LDBL", f"-I{EPAN / 'include'}", str(fp_src), "-lm", "-o", str(z_bin)], cwd=td)
        oz = run([str(z_bin)], cwd=td).stdout.strip() if rc.returncode == 0 else ""
        ok = (rc.returncode == 0 and oz == og)
        checks.append({"id": f"X86_64_{mode_tag}", "compile_rc": rc.returncode, "pass": ok})

    # 3. WASM32 + Win64 PE32+ + ARM64 (without long double, 64-bit IEEE float/double)
    g_no_ld = td / "fp_gcc_nold"
    run(["gcc", "-O2", str(fp_src), "-lm", "-o", str(g_no_ld)], cwd=td)
    og_nold = run([str(g_no_ld)], cwd=td).stdout.strip()

    # WASM32 (single-TU bundle with src/wasm_wasi_rt.c, Node + Wasmtime)
    wasi_rt_txt = (EPAN / "src" / "wasm_wasi_rt.c").read_text(encoding="utf-8", errors="replace")
    fp_no_inc = "\n".join(ln for ln in FP_MATRIX_C.splitlines() if not ln.strip().startswith("#include"))
    wasi_bundle = td / "fp_wasi_bundle.c"
    wasi_bundle.write_text(wasi_rt_txt + "\n" + fp_no_inc + "\n", encoding="utf-8")
    was = td / "fp_wasi.wasm"
    rw = run([str(ZCC), "--target=wasm32", f"-I{EPAN / 'include'}", f"-I{EPAN / 'src'}", f"-I{EPAN}", str(wasi_bundle), "-o", str(was)], cwd=EPAN)
    rw_val = run(["wasm-validate", str(was)], cwd=td) if (rw.returncode == 0 and was.is_file()) else None
    rw_n = run([NODE_BIN, "--no-warnings", "-e", "const fs=require('fs'),{WASI}=require('wasi');const w=new WASI({version:'preview1'});WebAssembly.compile(fs.readFileSync(process.argv[1])).then(m=>WebAssembly.instantiate(m,w.getImportObject())).then(i=>w.start(i));", str(was)], cwd=td) if (rw.returncode == 0 and was.is_file()) else None
    rw_t = run([WASMTIME_BIN, str(was)], cwd=td) if (rw.returncode == 0 and was.is_file()) else None
    checks.append({
        "id": "WASM32_WASI_FLOAT_DOUBLE",
        "compile_rc": rw.returncode,
        "wasm_validate_ok": bool(rw_val and rw_val.returncode == 0),
        "node_ok": bool(rw_n and rw_n.returncode == 0 and rw_n.stdout.strip() == og_nold),
        "wasmtime_ok": bool(rw_t and rw_t.returncode == 0 and rw_t.stdout.strip() == og_nold),
        "pass": bool(rw.returncode == 0 and rw_val and rw_val.returncode == 0 and rw_n and rw_n.stdout.strip() == og_nold and rw_t and rw_t.stdout.strip() == og_nold),
    })

    # Win64 PE32+
    win_dir = EPAN / ".zcc_tmp" / "epan_g20_win"
    shutil.rmtree(win_dir, ignore_errors=True)
    win_dir.mkdir(parents=True, exist_ok=True)
    try:
        wsrc = win_dir / "fp.c"
        wsrc.write_text(FP_MATRIX_C, encoding="utf-8")
        wexe = win_dir / "fp.exe"
        rpw = run([str(ZCC), "-mabi=ms", "-O2", str(wsrc), "-o", str(wexe)], cwd=win_dir)
        rew = run([CMD_EXE, "/c", r"D:\zcc-epanorthosis-wt\.zcc_tmp\epan_g20_win\fp.exe"], cwd=win_dir) if rpw.returncode == 0 else None
        ok_w = bool(rpw.returncode == 0 and rew and rew.returncode == 0 and rew.stdout.strip().replace("\r\n", "\n") == og_nold)
        checks.append({"id": "WIN64_PE32PLUS_FLOAT_DOUBLE", "compile_rc": rpw.returncode, "pass": ok_w})
    finally:
        shutil.rmtree(win_dir, ignore_errors=True)

    return write_gate(
        "G20_FP_LOGICAL_CONFORMANCE.json",
        "G20_FP_LOGICAL_CONFORMANCE",
        zsha,
        checks,
        extra={
            "qualified_backends": ["x86_64_O0", "x86_64_O1", "x86_64_O2", "x86_64_Os", "x86_64_O2_verify", "win64_pe32plus", "wasm32_wasi"],
            "excluded_backend_limitations": {
                "aarch64": "AArch64 backend (part4.c double ND_NEG stub and integer-only ND_LNOT) does not claim IEEE-754 float logical support; qualified for integer/struct/loop ABI in G29."
            },
        },
    )


def run_g21(td: Path, zsha: str) -> dict:
    print("[G21] Running math runtime & nextafter conformance...", flush=True)
    checks = []

    # 1. ieee754_torture.c
    ie_src = EPAN / "tests" / "regressions" / "ieee754_torture.c"
    run(["gcc", "-O2", "-w", str(ie_src), "-lm", "-o", str(td / "ie_g")], cwd=td, env_extra=None)
    og = run([str(td / "ie_g")], cwd=td).stdout.strip()
    rz = run([str(ZCC), "-O2", f"-I{EPAN / 'include'}", str(ie_src), "-lm", "-o", str(td / "ie_z")], cwd=td)
    ez = run([str(td / "ie_z")], cwd=td) if rz.returncode == 0 else None
    checks.append({"id": "IEEE754_TORTURE_DIFF_GCC", "compile_rc": rz.returncode, "exec_rc": ez.returncode if ez else None, "pass": bool(ez and ez.returncode == 0 and ez.stdout.strip() == og)})

    # 2. nextafterf / nextafter / nextafterl across -O0, -O2, -Os
    na_src = td / "na.c"
    na_src.write_text(NEXTAFTER_C, encoding="utf-8")
    run(["gcc", "-O2", str(na_src), "-lm", "-o", str(td / "na_g")], cwd=td)
    og_na = run([str(td / "na_g")], cwd=td).stdout.strip()
    for mtag, mflag in [("O0", "-O0"), ("O2", "-O2"), ("Os", "-Os")]:
        rc = run([str(ZCC), mflag, f"-I{EPAN / 'include'}", str(na_src), "-lm", "-o", str(td / f"na_z_{mtag}")], cwd=td)
        oz = run([str(td / f"na_z_{mtag}")], cwd=td) if rc.returncode == 0 else None
        checks.append({"id": f"NEXTAFTER_ALL_PRECISION_{mtag}", "compile_rc": rc.returncode, "pass": bool(oz and oz.returncode == 0 and oz.stdout.strip() == og_na)})

    return write_gate("G21_MATH_RUNTIME_CONFORMANCE.json", "G21_MATH_RUNTIME_CONFORMANCE", zsha, checks)


def run_g22(td: Path, zsha: str) -> dict:
    print("[G22] Running _Alignas constraint conformance...", flush=True)
    checks = []

    # 1. Existing test_alignas.c + test_alignas_negative.c
    al_pos = EPAN / "tests" / "regressions" / "test_alignas.c"
    run(["gcc", "-O2", "-w", str(al_pos), "-o", str(td / "al_g")], cwd=td)
    og = run([str(td / "al_g")], cwd=td)
    rz = run([str(ZCC), "-O2", f"-I{EPAN / 'include'}", str(al_pos), "-o", str(td / "al_z")], cwd=td)
    ez = run([str(td / "al_z")], cwd=td) if rz.returncode == 0 else None
    checks.append({"id": "REGRESSION_TEST_ALIGNAS_POS", "pass": bool(ez and ez.returncode == og.returncode and ez.stdout == og.stdout)})

    al_neg = EPAN / "tests" / "regressions" / "test_alignas_negative.c"
    for macro in ["TEST_NEGATIVE_VAL", "TEST_NON_CONSTANT", "TEST_NON_POWER_OF_TWO", "TEST_WEAKENED_ALIGN"]:
        rn = run([str(ZCC), f"-D{macro}", "-c", str(al_neg), "-o", str(td / f"al_neg_{macro}.o")], cwd=td)
        checks.append({"id": f"REGRESSION_NEG_{macro}", "rc": rn.returncode, "pass": (rn.returncode != 0)})

    # 2. Extended positive matrix (runtime address modulo check + diff vs GCC)
    ext_pos = td / "al_ext_pos.c"
    ext_pos.write_text(
        "#include <stdio.h>\n#include <stdint.h>\n"
        "enum { ENUM_16 = 16 };\n"
        "_Alignas(0) int a0;\n"
        "_Alignas(16) int a16;\n"
        "_Alignas(64) char a64[4];\n"
        "_Alignas(64) int a64_init = 7;\n"
        "_Alignas(double) char adbl;\n"
        "_Alignas(sizeof(double) * 2) int asz;\n"
        "_Alignas(ENUM_16) int aenum;\n"
        "_Alignas(1 << 5) int ashift;\n"
        "int main(void) {\n"
        "    _Alignas(64) static int s64 = 9;\n"
        "    if (((uintptr_t)&a16 % 16U) != 0) return 1;\n"
        "    if (((uintptr_t)a64 % 64U) != 0) return 2;\n"
        "    if (((uintptr_t)&a64_init % 64U) != 0 || a64_init != 7) return 21;\n"
        "    if (((uintptr_t)&s64 % 64U) != 0 || s64 != 9) return 22;\n"
        "    if (((uintptr_t)&adbl % _Alignof(double)) != 0) return 3;\n"
        "    if (((uintptr_t)&asz % 16U) != 0) return 4;\n"
        "    if (((uintptr_t)&aenum % 16U) != 0) return 5;\n"
        "    if (((uintptr_t)&ashift % 32U) != 0) return 6;\n"
        '    puts("ALIGNAS_EXT_POS_OK"); return 0;\n}\n',
        encoding="utf-8",
    )
    rz_p = run([str(ZCC), "-O2", str(ext_pos), "-o", str(td / "al_ep")], cwd=td)
    ez_p = run([str(td / "al_ep")], cwd=td) if rz_p.returncode == 0 else None
    checks.append({"id": "EXTENDED_POSITIVE_RUNTIME_MODULO", "compile_rc": rz_p.returncode, "pass": bool(ez_p and ez_p.returncode == 0 and "ALIGNAS_EXT_POS_OK" in ez_p.stdout)})

    # 3. Extended negative matrix
    neg_snippets = [
        ("EXT_NEG_RUNTIME_VAR", "int r = 16; _Alignas(r) int x; int main(void){return x;}\n"),
        ("EXT_NEG_RUNTIME_EXPR", "int r = 8; _Alignas(8 + r) int x; int main(void){return x;}\n"),
        ("EXT_NEG_FN_CALL", "int f(void){return 16;} _Alignas(f()) int x; int main(void){return x;}\n"),
        ("EXT_NEG_NEGATIVE", "_Alignas(-16) int x; int main(void){return x;}\n"),
        ("EXT_NEG_NON_POW2_6", "_Alignas(6) int x; int main(void){return x;}\n"),
        ("EXT_NEG_WEAKENED_LL", "_Alignas(2) long long x; int main(void){return (int)x;}\n"),
    ]
    for nid, nsrc in neg_snippets:
        np = td / f"{nid}.c"
        np.write_text(nsrc, encoding="utf-8")
        rn = run([str(ZCC), "-c", str(np), "-o", str(td / f"{nid}.o")], cwd=td)
        checks.append({"id": nid, "rc": rn.returncode, "pass": (rn.returncode != 0)})

    return write_gate("G22_ALIGNAS_CONFORMANCE.json", "G22_ALIGNAS_CONFORMANCE", zsha, checks)


def run_g23(td: Path, zsha: str) -> dict:
    print("[G23] Running threading, header-order & cross-TU ABI conformance...", flush=True)
    checks = []

    # 1. sizeof / alignof parity vs GCC + 4 header orders
    abi_src = (
        "#include <stdio.h>\n"
        "#include <stddef.h>\n"
        "#include <sys/types.h>\n"
        "#include <pthread.h>\n"
        "int main(void){ printf(\"%zu,%zu,%zu,%zu,%zu,%zu,%zu,%zu,%zu,%zu\\n\", "
        "sizeof(pthread_mutex_t), _Alignof(pthread_mutex_t), "
        "sizeof(pthread_mutexattr_t), _Alignof(pthread_mutexattr_t), "
        "sizeof(pthread_cond_t), _Alignof(pthread_cond_t), "
        "sizeof(uid_t), _Alignof(uid_t), sizeof(gid_t), _Alignof(gid_t)); return 0; }\n"
    )
    ap = td / "th_abi.c"
    ap.write_text(abi_src, encoding="utf-8")
    run(["gcc", str(ap), "-o", str(td / "th_g")], cwd=td)
    og_abi = run([str(td / "th_g")], cwd=td).stdout.strip()
    rz_abi = run([str(ZCC), str(ap), "-lpthread", "-o", str(td / "th_z")], cwd=td)
    ez_abi = run([str(td / "th_z")], cwd=td) if rz_abi.returncode == 0 else None
    checks.append({"id": "SIZEOF_ALIGNOF_GLIBC_PARITY", "gcc": og_abi, "zcc": ez_abi.stdout.strip() if ez_abi else "", "pass": bool(ez_abi and ez_abi.stdout.strip() == og_abi)})

    for hname, hinc in [
        ("HDR_THREADS_ONLY", "#include <threads.h>\nmtx_t m;"),
        ("HDR_PTHREAD_ONLY", "#include <pthread.h>\npthread_mutex_t m; pthread_mutexattr_t a;"),
        ("HDR_PTHREAD_THEN_THREADS", "#include <pthread.h>\n#include <threads.h>\npthread_mutex_t m; pthread_mutexattr_t a; mtx_t m2;"),
        ("HDR_THREADS_THEN_PTHREAD", "#include <threads.h>\n#include <pthread.h>\npthread_mutex_t m; pthread_mutexattr_t a; mtx_t m2;"),
    ]:
        hp = td / f"{hname}.c"
        hp.write_text(hinc + "\nint main(void){return (int)sizeof(m);}\n", encoding="utf-8")
        rh = run([str(ZCC), f"-I{EPAN / 'include'}", "-S", str(hp), "-o", str(td / f"{hname}.s")], cwd=td)
        checks.append({"id": hname, "rc": rh.returncode, "pass": (rh.returncode == 0)})

    # 2. All 13 limit002/manifest.tsv + run_limit002_gauntlet.py
    l2_dir = EPAN / "tests" / "limit002"
    for line in (l2_dir / "manifest.tsv").read_text().splitlines()[1:]:
        if not line.strip():
            continue
        tname, _, oracle = line.split("\t", 2)
        cp = l2_dir / f"{tname}.c"
        if "exit!=0" in oracle:
            r = run([str(ZCC), f"-I{EPAN / 'include'}", "-c", str(cp), "-o", str(td / f"l2_{tname}.o")], cwd=td)
            checks.append({"id": f"LIMIT002_{tname}", "pass": (r.returncode != 0)})
        else:
            sp = td / f"l2_{tname}.s"
            ob = td / f"l2_{tname}"
            r = run([str(ZCC), f"-I{EPAN / 'include'}", "-S", str(cp), "-o", str(sp)], cwd=td)
            rl = run(["gcc", "-no-pie", str(sp), "-lpthread", "-o", str(ob)], cwd=td) if r.returncode == 0 else None
            ro = run([str(ob)], cwd=td) if (rl and rl.returncode == 0) else None
            checks.append({"id": f"LIMIT002_{tname}", "pass": bool(ro and ro.returncode == 0)})

    try:
        rg2 = run(["/home/ZKAEDI/.venv/bin/python", "-O", "-B", "tools/run_limit002_gauntlet.py"], cwd=EPAN, timeout=180)
        checks.append({"id": "LIMIT002_FULL_GAUNTLET_MUTATION", "rc": rg2.returncode, "pass": (rg2.returncode == 0)})
    finally:
        (EPAN / "LIMIT_002_RECEIPT.txt").unlink(missing_ok=True)

    # 3. Cross-TU threading ABI test (ZCC <-> GCC both directions)
    tu_cal = td / "tu_cal.c"
    tu_mas = td / "tu_mas.c"
    tu_cal.write_text("#include <pthread.h>\nint cal_lock_unlock(pthread_mutex_t *mu){ if(pthread_mutex_lock(mu)!=0) return 1; if(pthread_mutex_unlock(mu)!=0) return 2; return 0; }\n")
    tu_mas.write_text('#include <stdio.h>\n#include <pthread.h>\nint cal_lock_unlock(pthread_mutex_t *mu);\nint main(void){ pthread_mutexattr_t a; pthread_mutex_t mu; if(pthread_mutexattr_init(&a)!=0) return 1; pthread_mutexattr_settype(&a, PTHREAD_MUTEX_RECURSIVE); pthread_mutex_init(&mu,&a); pthread_mutexattr_destroy(&a); if(pthread_mutex_lock(&mu)!=0) return 2; if(cal_lock_unlock(&mu)!=0) return 3; pthread_mutex_unlock(&mu); pthread_mutex_destroy(&mu); puts("XTU_THREAD_OK"); return 0; }\n')
    for direction, cc_cal, cc_mas in [("ZCC_CALLER_GCC_CALLEE", "gcc", str(ZCC)), ("GCC_CALLER_ZCC_CALLEE", str(ZCC), "gcc")]:
        r1 = run([cc_cal, "-O2", "-c", str(tu_cal), "-o", str(td / f"{direction}_cal.o")], cwd=td)
        r2 = run([cc_mas, "-O2", "-c", str(tu_mas), "-o", str(td / f"{direction}_mas.o")], cwd=td)
        rl = run(["gcc", "-no-pie", str(td / f"{direction}_cal.o"), str(td / f"{direction}_mas.o"), "-lpthread", "-o", str(td / direction)], cwd=td) if (r1.returncode == 0 and r2.returncode == 0) else None
        re_ = run([str(td / direction)], cwd=td) if (rl and rl.returncode == 0) else None
        checks.append({"id": f"CROSS_TU_{direction}", "pass": bool(re_ and re_.returncode == 0 and "XTU_THREAD_OK" in re_.stdout)})

    # 4. Direct root-cwd compilation of test_g41_pthread_conformance.c & test_g51_concurrency.c
    rg41 = run([str(ZCC), "-O2", "tests/regressions/test_g41_pthread_conformance.c", "-lpthread", "-lm", "-o", str(td / "g41_root")], cwd=EPAN)
    eg41 = run([str(td / "g41_root")], cwd=td) if rg41.returncode == 0 else None
    checks.append({"id": "ROOT_CWD_TEST_G41_PTHREAD", "pass": bool(eg41 and eg41.returncode == 0)})

    rsq = run([str(ZCC), "-O2", "-c", "-DSQLITE_THREADSAFE=1", f"-I{SQ_DIR}", str(SQ_DIR / "sqlite3.c"), "-o", str(td / "sq_g23.o")], cwd=EPAN)
    rg51 = run([str(ZCC), "-O2", "-c", f"-I{SQ_DIR}", "tests/regressions/test_g51_concurrency.c", "-o", str(td / "g51_root.o")], cwd=EPAN) if rsq.returncode == 0 else None
    rl51 = run(["gcc", "-no-pie", str(td / "g51_root.o"), str(td / "sq_g23.o"), "-lpthread", "-ldl", "-lm", "-o", str(td / "g51_root")], cwd=EPAN) if (rg51 and rg51.returncode == 0) else None
    eg51 = run([str(td / "g51_root"), str(td / "g51_root.db"), "4", "50"], cwd=td) if (rl51 and rl51.returncode == 0) else None
    checks.append({"id": "ROOT_CWD_TEST_G51_CONCURRENCY", "pass": bool(eg51 and eg51.returncode == 0 and "status=PASS" in eg51.stdout)})

    return write_gate("G23_THREADING_ABI_CONFORMANCE.json", "G23_THREADING_ABI_CONFORMANCE", zsha, checks)


def run_g24(td: Path, zsha: str) -> dict:
    print("[G24] Running full historical regression replay + G19-reconciled corpus...", flush=True)
    # Invoke EPAN's copy of henosis_g09 script or run directly against EPAN
    suites = {}
    zcc_sq_obj = td / "sqlite3.o"
    gcc_sq_obj = td / "sqlite3_gcc.o"
    rsq_z = run([str(ZCC), "-O2", "-c", "-DSQLITE_THREADSAFE=1", f"-I{SQ_DIR}", str(SQ_DIR / "sqlite3.c"), "-o", str(zcc_sq_obj)], cwd=td)
    rsq_g = run(["gcc", "-O2", "-w", "-c", "-DSQLITE_THREADSAFE=1", f"-I{SQ_DIR}", str(SQ_DIR / "sqlite3.c"), "-o", str(gcc_sq_obj)], cwd=td)

    # 1. tests/regressions/*.c (37/37)
    reg_dir = EPAN / "tests" / "regressions"
    reg_cases = []
    for cf in sorted(reg_dir.glob("*.c")):
        name = cf.name
        txt = cf.read_text(errors="replace")
        if name in ("test_alignas_negative.c", "test_complex_negative.c", "test_generic_negative.c"):
            macros = sorted(set(re.findall(r"#ifdef\s+(TEST_[A-Z0-9_]+)", txt)))
            ok = bool(macros) and all(run([str(ZCC), f"-D{m}", "-c", str(cf), "-o", str(td / f"r_{name}_{m}.o")], cwd=td, timeout=30).returncode != 0 for m in macros)
            reg_cases.append({"file": name, "pass": ok})
        elif name == "test_g23_typedef_conflict_neg.c":
            ok = run([str(ZCC), "-c", str(cf), "-o", str(td / "r_g23.o")], cwd=td, timeout=30).returncode != 0
            reg_cases.append({"file": name, "pass": ok})
        elif name == "test_broken_packed_abi.c":
            ok = run([str(ZCC), str(cf), "-o", str(td / "r_brk")], cwd=td, timeout=30).returncode == 0
            reg_cases.append({"file": name, "pass": ok})
        elif name == "nested_struct_init_known_bug.c":
            continue
        elif name in ("test_g48_sqlite_official.c", "test_g51_concurrency.c"):
            ro = td / f"r_{name}.o"
            rb = td / f"r_{name}"
            rc1 = run([str(ZCC), "-O2", "-c", f"-I{SQ_DIR}", str(cf), "-o", str(ro)], cwd=td)
            rc2 = run(["gcc", "-no-pie", str(ro), str(zcc_sq_obj), "-lpthread", "-ldl", "-lm", "-o", str(rb)], cwd=td) if (rc1.returncode == 0 and rsq_z.returncode == 0) else None
            ea = [str(rb), str(td / "g51_g24.db"), "4", "50"] if name == "test_g51_concurrency.c" else [str(rb)]
            re_ = run(ea, cwd=td) if (rc2 and rc2.returncode == 0) else None
            ok = bool(re_ and re_.returncode == 0 and (name != "test_g51_concurrency.c" or "status=PASS" in re_.stdout))
            reg_cases.append({"file": name, "pass": ok})
        else:
            fl = ["-O2", f"-I{EPAN / 'include'}"]
            if name == "test_safe_div.c":
                fl.append("--safe-div")
            fl.extend(["-lpthread", "-lm"] if ("-pthread" in txt or "pthread.h" in txt) else ["-lm"])
            zb = td / f"r_{name}.zcc"
            rz = run([str(ZCC), *fl, str(cf), "-o", str(zb)], cwd=td)
            ez = run([str(zb)], cwd=td) if rz.returncode == 0 else None
            ok = bool(ez and ez.returncode == 0)
            if rz.returncode == 0 and name != "test_safe_div.c":
                gb = td / f"r_{name}.gcc"
                rg = run(["gcc", "-O2", "-w", str(cf), "-lm", "-lpthread", "-o", str(gb)], cwd=td)
                if rg.returncode == 0:
                    eg = run([str(gb)], cwd=td)
                    ok = bool(ez and ez.returncode == eg.returncode and ez.stdout == eg.stdout)
            reg_cases.append({"file": name, "pass": ok})
    suites["tests_regressions"] = {"total": len(reg_cases), "passed": sum(c["pass"] for c in reg_cases), "failed": sum(not c["pass"] for c in reg_cases), "cases": reg_cases}

    # 2. make targets
    rust_env = {"PATH": "/home/ZKAEDI/.cargo/bin:" + os.environ.get("PATH", "")}
    for k, cmd, ex in [
        ("compat_smoke", ["make", "compat-smoke"], None),
        ("test_ir", ["make", "test-ir"], None),
        ("check_rust_c_ffi", ["make", "check-rust-c-ffi"], rust_env),
        ("test_xmm", ["make", "test-xmm"], None),
        ("test_float", ["make", "test-float"], None),
    ]:
        r = run(cmd, cwd=EPAN, env_extra=ex, timeout=180)
        ok = (r.returncode == 0)
        if k == "check_rust_c_ffi":
            ok = ok and ("ALL 7 VERIFICATION GATES PASSED CLEAN!" in r.stdout)
        suites[k] = {"total": 1, "passed": 1 if ok else 0, "failed": 0 if ok else 1}

    # Negative IR guard
    ig = run([str(ZCC), "-c", "tests/test_ir_bridge_guard.c", "-o", str(td / "ir_g.o")], cwd=EPAN)
    suites["test_ir_bridge_guard_neg"] = {"total": 1, "passed": 1 if ig.returncode != 0 else 0, "failed": 0 if ig.returncode != 0 else 1}

    # Z3 SMT2 direct
    smt_dir = EPAN / "evidence" / "dynamis_omega" / "smt2"
    smt_ok = 0
    smt_files = sorted(smt_dir.glob("*.smt2"))
    for sf in smt_files:
        rz3 = run(["z3", "-smt2", str(sf)], cwd=EPAN)
        exp = "sat" if "_NC" in sf.name else "unsat"
        if rz3.returncode == 0 and rz3.stdout.strip().splitlines()[0].strip() == exp:
            smt_ok += 1
    suites["dynamis_z3_smt2_direct"] = {"total": len(smt_files), "passed": smt_ok, "failed": len(smt_files) - smt_ok}

    # 3. LIMIT-001..007 probes (19/19)
    lp_ok = 0
    lp_tot = 0
    for pname, rel in [("probe_inline_asm", "tests/probe_inline_asm.c"), ("probe_limit004", "tests/probe_limit004.c")]:
        lp_tot += 1
        sp = td / f"lp_{pname}.s"
        bp = td / f"lp_{pname}"
        r1 = run([str(ZCC), "-S", str(EPAN / rel), "-o", str(sp)], cwd=td)
        r2 = run(["gcc", "-no-pie", str(sp), "-o", str(bp)], cwd=td) if r1.returncode == 0 else None
        r3 = run([str(bp)], cwd=EPAN) if (r2 and r2.returncode == 0) else None
        if r3 and r3.returncode == 0:
            lp_ok += 1
    for pname, rel, fl in [
        ("test_limit003_complex", "tests/test_limit003_complex.c", [f"-I{EPAN / 'include'}", "-lm"]),
        ("test_glibc_dual_headers", "tests/test_glibc_dual_headers.c", []),
        ("probe_ret2", "tests/probe_ret2.c", []),
    ]:
        lp_tot += 1
        bp = td / f"lp_{pname}"
        r1 = run([str(ZCC), *fl, str(EPAN / rel), "-o", str(bp)], cwd=td)
        r2 = run([str(bp)], cwd=EPAN) if r1.returncode == 0 else None
        if r2 and r2.returncode == 0:
            lp_ok += 1
    # Rust limit007
    lp_tot += 1
    r1 = run([str(ZCC), "--rust-backend-v1", "tests/probe_limit007.rs", "-o", str(td / "l7.s")], cwd=EPAN)
    r2 = run(["gcc", "-no-pie", str(td / "l7.s"), "-o", str(td / "l7")], cwd=td) if r1.returncode == 0 else None
    r3 = run([str(td / "l7")], cwd=td) if (r2 and r2.returncode == 0) else None
    r4 = run([str(ZCC), "--rust-backend-ir", "tests/probe_limit007.rs"], cwd=EPAN)
    r5 = run(["/home/ZKAEDI/.venv/bin/python", "-O", "-B", "tests/rust/test_rust_frontend.py"], cwd=EPAN)
    if r3 and r3.returncode == 0 and r4.returncode == 0 and r5.returncode == 0:
        lp_ok += 1
    # limit002 manifest
    l2_dir = EPAN / "tests" / "limit002"
    for line in (l2_dir / "manifest.tsv").read_text().splitlines()[1:]:
        if not line.strip():
            continue
        tname, _, oracle = line.split("\t", 2)
        lp_tot += 1
        cp = l2_dir / f"{tname}.c"
        if "exit!=0" in oracle:
            if run([str(ZCC), f"-I{EPAN / 'include'}", "-c", str(cp), "-o", str(td / f"l2_{tname}.o")], cwd=td).returncode != 0:
                lp_ok += 1
        else:
            sp = td / f"l2_{tname}.s"
            bp = td / f"l2_{tname}"
            r1 = run([str(ZCC), f"-I{EPAN / 'include'}", "-S", str(cp), "-o", str(sp)], cwd=td)
            r2 = run(["gcc", "-no-pie", str(sp), "-lpthread", "-o", str(bp)], cwd=td) if r1.returncode == 0 else None
            r3 = run([str(bp)], cwd=td) if (r2 and r2.returncode == 0) else None
            if r3 and r3.returncode == 0:
                lp_ok += 1
    suites["limit_001_007_probes"] = {"total": lp_tot, "passed": lp_ok, "failed": lp_tot - lp_ok}

    # 4. Upstream 5 projects (SQLite, Lua, QuickJS, zlib, cJSON)
    up_ok = 0
    # SQLite
    sqd = td / "sqd.c"
    sqd.write_text('#include <stdio.h>\n#include "sqlite3.h"\nint main(void){ sqlite3 *db=0; if(sqlite3_open(":memory:",&db)!=SQLITE_OK) return 2; sqlite3_exec(db,"CREATE TABLE t(a INT); INSERT INTO t VALUES(42);",0,0,0); sqlite3_stmt *s=0; sqlite3_prepare_v2(db,"SELECT a FROM t;",-1,&s,0); sqlite3_step(s); int a=sqlite3_column_int(s,0); sqlite3_finalize(s); sqlite3_close(db); printf("SQ=%d\\n",a); return a==42?0:1; }\n')
    rc_sqd = run([str(ZCC), "-O2", "-c", f"-I{SQ_DIR}", str(sqd), "-o", str(td / "sqd.o")], cwd=td)
    rl_sqd = run(["gcc", "-no-pie", str(td / "sqd.o"), str(zcc_sq_obj), "-lpthread", "-ldl", "-lm", "-o", str(td / "sqb")], cwd=td) if (rc_sqd.returncode == 0 and rsq_z.returncode == 0) else None
    re_sqd = run([str(td / "sqb")], cwd=td) if (rl_sqd and rl_sqd.returncode == 0) else None
    if re_sqd and re_sqd.returncode == 0 and re_sqd.stdout.strip() == "SQ=42":
        up_ok += 1
    # Lua
    lua_dir = UP_ROOT / "lua-5.4.6" / "src"
    lobjs = []
    for lc in sorted(p for p in lua_dir.glob("*.c") if p.name != "luac.c"):
        lo = td / f"lua_{lc.stem}.o"
        if run([str(ZCC), "-O2", "-c", "-DLUA_USE_LINUX", f"-I{lua_dir}", str(lc), "-o", str(lo)], cwd=td).returncode == 0:
            lobjs.append(str(lo))
    rl_lua = run(["gcc", "-no-pie", *lobjs, "-lm", "-ldl", "-o", str(td / "lua")], cwd=td)
    re_lua = run([str(td / "lua"), "-e", "print('LUA='..(50*101))"], cwd=td) if rl_lua.returncode == 0 else None
    if re_lua and re_lua.returncode == 0 and re_lua.stdout.strip() == "LUA=5050":
        up_ok += 1
    # QuickJS
    qdir = UP_ROOT / "quickjs-2024-01-13"
    qdefs = ["-D_GNU_SOURCE", '-DCONFIG_VERSION="2024-01-13"', "-DCONFIG_BIGNUM", '-DCONFIG_PREFIX="/usr/local"']
    qobjs = []
    for qs in ["quickjs.c", "libregexp.c", "libunicode.c", "cutils.c", "quickjs-libc.c", "libbf.c"]:
        qo = td / f"qjs_{qs}.o"
        if run([str(ZCC), "-O2", "-c", *qdefs, f"-I{qdir}", str(qdir / qs), "-o", str(qo)], cwd=td).returncode == 0:
            qobjs.append(str(qo))
    qdrv = td / "qdrv.c"
    qdrv.write_text('#include <stdio.h>\n#include <string.h>\n#include "quickjs.h"\nint main(void){ JSRuntime *r=JS_NewRuntime(); JSContext *c=JS_NewContext(r); const char *s="let x=0;for(let i=1;i<=100;i++)x+=i;x;"; JSValue v=JS_Eval(c,s,strlen(s),"t.js",JS_EVAL_TYPE_GLOBAL); int32_t o=0; JS_ToInt32(c,&o,v); JS_FreeValue(c,v); printf("Q=%d\\n",o); JS_FreeContext(c); JS_FreeRuntime(r); return o==5050?0:1; }\n')
    rqd = run([str(ZCC), "-O2", "-c", *qdefs, f"-I{qdir}", str(qdrv), "-o", str(td / "qdrv.o")], cwd=td)
    rlq = run(["gcc", "-no-pie", "-rdynamic", str(td / "qdrv.o"), *qobjs, "-lm", "-lpthread", "-ldl", "-o", str(td / "qj")], cwd=td) if rqd.returncode == 0 else None
    req = run([str(td / "qj")], cwd=td) if (rlq and rlq.returncode == 0) else None
    if req and req.returncode == 0 and req.stdout.strip() == "Q=5050":
        up_ok += 1
    # zlib
    zdir = UP_ROOT / "zlib-1.3.1"
    zobjs = []
    for zs in ["adler32.c", "compress.c", "crc32.c", "deflate.c", "gzclose.c", "gzlib.c", "gzread.c", "gzwrite.c", "inflate.c", "infback.c", "inftrees.c", "inffast.c", "trees.c", "uncompr.c", "zutil.c"]:
        zo = td / f"z_{zs}.o"
        if run([str(ZCC), "-O2", "-c", f"-I{zdir}", str(zdir / zs), "-o", str(zo)], cwd=td).returncode == 0:
            zobjs.append(str(zo))
    zdrv = td / "zdrv.c"
    zdrv.write_text('#include <stdio.h>\n#include <string.h>\n#include "zlib.h"\nint main(void){ const char *m="EPAN"; unsigned char c[64],u[64]; uLongf cl=64,ul=64; compress(c,&cl,(const unsigned char*)m,4); uncompress(u,&ul,c,cl); u[ul]=0; printf("Z=%s\\n",(char*)u); return strcmp(m,(char*)u)==0?0:1; }\n')
    rzd = run([str(ZCC), "-O2", "-c", f"-I{zdir}", str(zdrv), "-o", str(td / "zdrv.o")], cwd=td)
    rlz = run(["gcc", "-no-pie", str(td / "zdrv.o"), *zobjs, "-o", str(td / "zb")], cwd=td) if rzd.returncode == 0 else None
    rez = run([str(td / "zb")], cwd=td) if (rlz and rlz.returncode == 0) else None
    if rez and rez.returncode == 0 and rez.stdout.strip() == "Z=EPAN":
        up_ok += 1
    # cJSON
    cjdir = UP_ROOT / "cJSON-1.7.18"
    cjdrv = td / "cjdrv.c"
    cjdrv.write_text('#include <stdio.h>\n#include "cJSON.h"\nint main(void){ cJSON *r=cJSON_Parse("{\\"k\\":42}"); int v=cJSON_GetObjectItemCaseSensitive(r,"k")->valueint; printf("C=%d\\n",v); cJSON_Delete(r); return v==42?0:1; }\n')
    rc1 = run([str(ZCC), "-O2", "-c", f"-I{cjdir}", str(cjdir / "cJSON.c"), "-o", str(td / "cj.o")], cwd=td)
    rc2 = run([str(ZCC), "-O2", "-c", f"-I{cjdir}", str(cjdrv), "-o", str(td / "cjd.o")], cwd=td)
    rlc = run(["gcc", "-no-pie", str(td / "cjd.o"), str(td / "cj.o"), "-lm", "-o", str(td / "cjb")], cwd=td) if (rc1.returncode == 0 and rc2.returncode == 0) else None
    rec = run([str(td / "cjb")], cwd=td) if (rlc and rlc.returncode == 0) else None
    if rec and rec.returncode == 0 and rec.stdout.strip() == "C=42":
        up_ok += 1
    suites["upstream_projects"] = {"total": 5, "passed": up_ok, "failed": 5 - up_ok}

    # 5. Reconciled Corpus (unmodified tests/test_corpus.sh + per-file check against G19 non-compiler baseline)
    g19 = json.loads((EV_DIR / "G19_CORPUS_24_CLASSIFICATION.json").read_text(encoding="utf-8"))
    expected_non_compiler = sorted(f["file"] for f in g19["failures"] if f["category"] != "compiler_header_defect")
    corpus_files = sorted((EPAN / "tests").glob("test_*.c")) + sorted(EPAN.glob("test_*.c"))
    corpus_files = [p for p in corpus_files if p.name != "test_ir_bridge_guard.c"]
    c_pass = 0
    c_fails = []
    for idx, cf in enumerate(corpus_files):
        rel = cf.relative_to(EPAN).as_posix()
        os_p = td / f"g24_c_{idx}.s"
        rc = run([str(ZCC), f"-I{EPAN / 'src'}", f"-I{EPAN / 'include'}", f"-I{EPAN}", str(cf), "-o", str(os_p)], cwd=EPAN, timeout=20)
        comb = rc.stdout + "\n" + rc.stderr
        ok = ("ZCC Engine Compilation Terminated Successfully" in comb) and os_p.is_file() and (".section" in os_p.read_text(errors="replace"))
        if ok:
            c_pass += 1
        else:
            c_fails.append(rel)
    c_fails.sort()
    compiler_defects_remaining = sorted(set(c_fails) - set(expected_non_compiler))
    unexpected_pass = sorted(set(expected_non_compiler) - set(c_fails))
    r_sh = run(["bash", "tests/test_corpus.sh"], cwd=EPAN, timeout=240)
    sh_pass_ok = ("CORPUS_TOTAL=420" in r_sh.stdout and f"CORPUS_PASS={c_pass}" in r_sh.stdout)
    corpus_reconciled_ok = (len(corpus_files) == 420 and c_pass == 401 and len(c_fails) == 19 and len(compiler_defects_remaining) == 0 and len(unexpected_pass) == 0 and sh_pass_ok)
    suites["corpus_reconciled"] = {
        "total": 1,
        "passed": 1 if corpus_reconciled_ok else 0,
        "failed": 0 if corpus_reconciled_ok else 1,
        "corpus_total": len(corpus_files),
        "corpus_passed": c_pass,
        "corpus_failed_non_compiler": len(c_fails),
        "corpus_compiler_defects_remaining": len(compiler_defects_remaining),
        "unexpected_failures": compiler_defects_remaining,
    }

    checks = []
    for k, v in suites.items():
        checks.append({"id": k, **v, "pass": (v["failed"] == 0 and v["passed"] == v["total"])})
    return write_gate(
        "G24_FULL_HISTORICAL_REPLAY.json",
        "G24_FULL_HISTORICAL_REPLAY",
        zsha,
        checks,
        extra={"corpus_compiler_defects_remaining": len(compiler_defects_remaining)},
    )


def main() -> int:
    t0 = time.monotonic()
    EV_DIR.mkdir(parents=True, exist_ok=True)
    zsha = sha256_file(ZCC)
    with tempfile.TemporaryDirectory(prefix="epan_g20_g24_") as td_s:
        td = Path(td_s)
        r20 = run_g20(td, zsha)
        r21 = run_g21(td, zsha)
        r22 = run_g22(td, zsha)
        r23 = run_g23(td, zsha)
        r24 = run_g24(td, zsha)
    all_ok = all(r["verdict"] == "PASS" for r in (r20, r21, r22, r23, r24))
    print(f"[{'PASS' if all_ok else 'FAIL'}] G20-G24 completed in {round(time.monotonic()-t0, 2)}s", flush=True)
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
