#!/usr/bin/env python3
"""
Differential & Fail-Closed Test Suite for ZCC SSA-IR -> WASM32 (`--ir --target=wasm32`)
========================================================================================
Validates the optimized `ir_module_t` -> WebAssembly lowering pipeline (`src/ir_to_wasm.c`)
against native GCC and AST-direct `--target=wasm32`, using V8 (`WebAssembly.validate`)
and Node 22 (`node:wasi`).
"""

import json
import os
import shutil
import struct
import subprocess
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ZCC_BIN = os.path.join(REPO_ROOT, "zcc")


def find_node_bin() -> str:
    found = shutil.which("node")
    if found:
        return found
    candidate = os.path.expanduser("~/.local/bin/node")
    if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
        return candidate
    raise RuntimeError("Node.js binary not found on PATH or at ~/.local/bin/node")


def run_wasm_export(node_bin: str, wasm_path: str, export_name: str, args=None) -> str:
    args = args or []
    js = r"""
const fs = require("fs");
const [wasmPath, exportName, argsJson] = process.argv.slice(1);
const bytes = fs.readFileSync(wasmPath);
if (!WebAssembly.validate(bytes)) {
  console.error("WebAssembly.validate failed:", wasmPath);
  process.exit(99);
}
const args = JSON.parse(argsJson);
const mod = new WebAssembly.Module(bytes);
const inst = new WebAssembly.Instance(mod, {});
const fn = inst.exports[exportName];
if (typeof fn !== "function") {
  console.error("Missing export:", exportName, "exports=", Object.keys(inst.exports));
  process.exit(98);
}
const res = fn(...args);
process.stdout.write(String(res));
"""
    p = subprocess.run(
        [node_bin, "-e", js, wasm_path, export_name, json.dumps(args)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if p.returncode != 0:
        raise AssertionError(
            f"WASM execution failed (rc={p.returncode}) for {wasm_path}::{export_name}: {p.stderr}"
        )
    return p.stdout


def run_wasi_wasm(node_bin: str, wasm_path: str):
    js = r"""
const fs = require("fs");
const { WASI } = require("node:wasi");
const wasmPath = process.argv[1];
const bytes = fs.readFileSync(wasmPath);
if (!WebAssembly.validate(bytes)) {
  console.error("WebAssembly.validate failed:", wasmPath);
  process.exit(99);
}
const wasi = new WASI({ version: "preview1", args: [wasmPath], env: {} });
const mod = new WebAssembly.Module(bytes);
const inst = new WebAssembly.Instance(mod, wasi.getImportObject());
const rc = wasi.start(inst);
process.exit(typeof rc === "number" ? rc : 0);
"""
    return subprocess.run(
        [node_bin, "-e", js, wasm_path],
        capture_output=True,
        text=True,
        timeout=30,
    )


def run_gcc_host(src_path: str, exe_path: str, main_args=None) -> subprocess.CompletedProcess:
    c = subprocess.run(
        ["gcc", "-O0", "-w", src_path, "-o", exe_path, "-lm"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if c.returncode != 0:
        raise AssertionError(f"GCC failed: {c.stderr}")
    return subprocess.run([exe_path], capture_output=True, text=True, timeout=30)


class TestIrToWasm(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.node_bin = find_node_bin()
        if not os.path.isfile(ZCC_BIN):
            raise RuntimeError("./zcc not built; run `make zcc` first.")
        cls.tmp_dir = tempfile.mkdtemp(prefix="zcc_ir_wasm_")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp_dir, ignore_errors=True)

    def _compile_ir_wasm(self, name: str, c_src: str, extra_flags=None):
        src_path = os.path.join(self.tmp_dir, f"{name}.c")
        wasm_path = os.path.join(self.tmp_dir, f"{name}.ir.wasm")
        with open(src_path, "w") as f:
            f.write(c_src)
        cmd = [ZCC_BIN, "--ir", "--target=wasm32"]
        if extra_flags:
            cmd.extend(extra_flags)
        cmd.extend([src_path, "-o", wasm_path])
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0, f"zcc --ir --target=wasm32 failed:\n{p.stdout}\n{p.stderr}")
        self.assertTrue(os.path.isfile(wasm_path), f"Missing output wasm {wasm_path}")
        return src_path, wasm_path

    def _compile_ast_wasm(self, name: str, c_src: str):
        src_path = os.path.join(self.tmp_dir, f"{name}.ast.c")
        wasm_path = os.path.join(self.tmp_dir, f"{name}.ast.wasm")
        with open(src_path, "w") as f:
            f.write(c_src)
        p = subprocess.run(
            [ZCC_BIN, "--target=wasm32", src_path, "-o", wasm_path],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(p.returncode, 0, f"zcc --target=wasm32 failed:\n{p.stdout}\n{p.stderr}")
        return wasm_path

    def test_01_scalar_loops_recursion_multiarg_diff(self):
        c_src = r"""
int fib(int n) {
    if (n <= 1) return n;
    return fib(n - 1) + fib(n - 2);
}

int sum8(int a, int b, int c, int d, int e, int f, int g, int h) {
    return a + b + c + d + e + f + g + h;
}

int loop_test(int limit) {
    int acc = 0;
    int i = 0;
    while (i < limit) {
        i = i + 1;
        if (i == 3) continue;
        if (i == 9) break;
        acc = acc + i;
    }
    for (int j = 0; j < 4; j = j + 1) {
        acc = acc + (j * 2);
    }
    return acc;
}

unsigned int uns_ops(unsigned int x, unsigned int y) {
    unsigned int d = x / y;
    unsigned int m = x % y;
    unsigned int s = x >> 3;
    return d + m + s + (x > y ? 10 : 0);
}

int goto_ternary(int v) {
    int r = (v > 5) ? (v * 2) : (v + 7);
    if (v == 4) goto early;
    r = r + 100;
early:
    return r;
}

int main(void) {
    int f = fib(10);
    int s8 = sum8(1, 2, 3, 4, 5, 6, 7, 8);
    int lp = loop_test(20);
    unsigned int u = uns_ops(0x80000009U, 7U);
    int gt1 = goto_ternary(4);
    int gt2 = goto_ternary(7);
    return (f + s8 + lp + (int)(u & 0xFFU) + gt1 + gt2) & 0xFF;
}
"""
        pre_ir = os.path.join(self.tmp_dir, "scalar.pre.ir")
        opt_ir = os.path.join(self.tmp_dir, "scalar.opt.ir")
        src_path, ir_wasm = self._compile_ir_wasm(
            "scalar", c_src, ["--emit-ir-pre", pre_ir, "--emit-ir-graph", opt_ir]
        )
        ast_wasm = self._compile_ast_wasm("scalar", c_src)
        exe_path = os.path.join(self.tmp_dir, "scalar_gcc")

        gcc_res = run_gcc_host(src_path, exe_path)
        ir_out = int(run_wasm_export(self.node_bin, ir_wasm, "main")) & 0xFF
        ast_out = int(run_wasm_export(self.node_bin, ast_wasm, "main")) & 0xFF

        self.assertEqual(ir_out, gcc_res.returncode, "IR-WASM differs from GCC")
        self.assertEqual(ir_out, ast_out, "IR-WASM differs from AST-WASM")

        # Verify IR pass manager artifacts were generated cleanly
        self.assertTrue(os.path.isfile(pre_ir) and os.path.getsize(pre_ir) > 100)
        self.assertTrue(os.path.isfile(opt_ir) and os.path.getsize(opt_ir) > 100)

    def test_02_pointers_arrays_structs_globals_vload(self):
        c_src = r"""
struct Box {
    int x;
    int y;
    long long total;
};

int g_table[4] = {5, 10, 15, 20};
struct Box g_box = {11, 22, 33};
const char *g_strs[2] = {"alpha", "beta"};

int main(void) {
    struct Box local_a;
    struct Box local_b;
    local_a.x = 7;
    local_a.y = 8;
    local_a.total = 1000000000000LL;
    local_b = local_a;

    int *p = g_table;
    int arr_sum = p[0] + p[1] + p[2] + p[3];
    /* Two adjacent 4-byte loads trigger coalesce_vload (IR_VLOAD + IR_VEXTRACT) */
    int box_pair = g_box.x + g_box.y + (int)g_box.total;
    int local_sum = local_b.x + local_b.y + (local_b.total == 1000000000000LL ? 5 : 0);
    int str_check = g_strs[0][0] + g_strs[1][1];
    return (arr_sum + box_pair + local_sum + str_check) & 0xFF;
}
"""
        src_path, ir_wasm = self._compile_ir_wasm("mem", c_src)
        exe_path = os.path.join(self.tmp_dir, "mem_gcc")
        gcc_res = run_gcc_host(src_path, exe_path)
        ir_out = int(run_wasm_export(self.node_bin, ir_wasm, "main")) & 0xFF
        self.assertEqual(ir_out, gcc_res.returncode)

    def test_03_floats_fma_conversions_comparisons(self):
        c_src = r"""
extern double sqrt(double x);
extern float fabsf(float x);

double poly_fma(double a, double b, double c) {
    double t = a * b + c;
    return c - (a * b) + t;
}

int cmp_bits(double x, double y) {
    int r = 0;
    if (x < y) r += 1;
    if (x <= y) r += 2;
    if (x > y) r += 4;
    if (x == y) r += 8;
    if (x != y) r += 16;
    return r;
}

int main(void) {
    float f1 = -3.5f;
    float f2 = fabsf(f1);
    double d1 = sqrt(16.0);
    double d2 = poly_fma(2.5, 4.0, 3.0); /* (3 - 10) + (10 + 3) = 6.0 */
    int c1 = cmp_bits(1.5, 2.5);
    int c2 = cmp_bits(2.5, 2.5);
    int iv = (int)(f2 * 2.0f) + (int)d1 + (int)d2;
    return (iv + c1 + c2) & 0xFF;
}
"""
        src_path, ir_wasm = self._compile_ir_wasm("fp", c_src)
        exe_path = os.path.join(self.tmp_dir, "fp_gcc")
        gcc_res = run_gcc_host(src_path, exe_path)
        ir_out = int(run_wasm_export(self.node_bin, ir_wasm, "main")) & 0xFF
        self.assertEqual(ir_out, gcc_res.returncode)

    def test_04_wasi_io_malloc_alloca_fnptr(self):
        c_src = r"""
#include <stdio.h>
#include <stdlib.h>

extern void *alloca(unsigned long size);
static int add_one(int v) { return v + 1; }
static int mul_two(int v) { return v * 2; }

int apply(int (*fn)(int), int x) {
    return fn(x);
}

int main(void) {
    puts("IR_WASM_HELLO");
    putchar('Z');
    putchar('\n');

    int *buf = (int *)malloc(4 * sizeof(int));
    if (!buf) return 2;
    for (int i = 0; i < 4; i = i + 1) {
        buf[i] = i * 10 + 3;
    }
    int r1 = apply(add_one, buf[2]); /* 23 + 1 = 24 */
    int r2 = apply(mul_two, buf[1]); /* 13 * 2 = 26 */
    free(buf);

    int *stk = (int *)alloca(16);
    stk[0] = 7;
    int total = r1 + r2 + stk[0]; /* 57 */
    if (total != 57) return 3;
    exit(42);
    return 0;
}
"""
        _, ir_wasm = self._compile_ir_wasm("wasi_io", c_src)
        p = run_wasi_wasm(self.node_bin, ir_wasm)
        self.assertEqual(p.returncode, 42, f"Expected WASI exit(42), got {p.returncode}, stderr={p.stderr}")
        self.assertEqual(p.stdout, "IR_WASM_HELLO\nZ\n")

    def test_05_negative_controls_fail_closed(self):
        # NC-1: Invalid C source must fail non-zero and must not emit a valid .wasm
        bad_c = os.path.join(self.tmp_dir, "bad.c")
        bad_wasm = os.path.join(self.tmp_dir, "bad.wasm")
        with open(bad_c, "w") as f:
            f.write("int broken(void) { return undeclared_ident_xyz + ; }\n")
        p_bad = subprocess.run(
            [ZCC_BIN, "--ir", "--target=wasm32", bad_c, "-o", bad_wasm],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertNotEqual(p_bad.returncode, 0, "Invalid C unexpectedly succeeded")
        self.assertFalse(os.path.isfile(bad_wasm), "Invalid C produced an output .wasm")

        # NC-2: 1-byte magic corruption must fail WebAssembly.validate()
        _, good_wasm = self._compile_ir_wasm("nc_good", "int main(void) { return 7; }\n")
        with open(good_wasm, "rb") as f:
            raw = bytearray(f.read())
        raw[0] ^= 0xFF
        corrupt_wasm = os.path.join(self.tmp_dir, "corrupt.wasm")
        with open(corrupt_wasm, "wb") as f:
            f.write(raw)
        js_val = r"""
const fs = require("fs");
const bytes = fs.readFileSync(process.argv[1]);
process.stdout.write(WebAssembly.validate(bytes) ? "VALID" : "INVALID");
"""
        pv = subprocess.run([self.node_bin, "-e", js_val, corrupt_wasm], capture_output=True, text=True, timeout=15)
        self.assertEqual(pv.returncode, 0)
        self.assertEqual(pv.stdout, "INVALID")

        # NC-3: Branch polarity negative control (if (0) must NOT enter true branch; if (1) MUST)
        pol_c = r"""
int check_branch(int cond) {
    if (cond) return 111;
    return 222;
}
int main(void) {
    return check_branch(0) == 222 && check_branch(1) == 111 ? 1 : 0;
}
"""
        _, pol_wasm = self._compile_ir_wasm("pol", pol_c)
        self.assertEqual(run_wasm_export(self.node_bin, pol_wasm, "main"), "1")

    def test_06_env_import_64bit_dynamic_fp_realloc_and_dce(self):
        c_src = r"""
#include <stdlib.h>

extern int host_mix(int a, int b);
extern double sqrt(double x);
extern double fabs(double x);

long long calc64(long long a, long long b) {
    unsigned long long ua = (unsigned long long)a;
    long long d = a / b;
    long long m = a % b;
    unsigned long long s = ua >> 4ULL;
    return d + m + (long long)(s & 0xFFFFULL);
}

int dynamic_fp(double x, float y) {
    double a = sqrt(fabs(x));
    double p = (double)y;
    float back = (float)(a + p);
    return (int)(back * 2.0f);
}

int dce_and_mem(int n) {
    int dead1 = n * 17 + 999;
    int dead2 = dead1 ^ 0x1234;
    (void)dead2;

    int *p = (int *)calloc(4, sizeof(int));
    p[2] = 31;
    int *q = (int *)realloc(p, 8 * sizeof(int));
    q[6] = 19;
    int out = q[0] + q[2] + q[6];
    free(q);
    return out + host_mix(n, 5);
}

int run_all(double x) {
    long long v64 = calc64(1000000007LL, 97LL);
    int fpv = dynamic_fp(x, 1.5f);
    int mv = dce_and_mem(7);
    return (int)(v64 & 0xFFFFLL) + fpv + mv;
}
"""
        pre_ir = os.path.join(self.tmp_dir, "adv.pre.ir")
        opt_ir = os.path.join(self.tmp_dir, "adv.opt.ir")
        src_path, ir_wasm = self._compile_ir_wasm(
            "adv", c_src, ["--emit-ir-pre", pre_ir, "--emit-ir-graph", opt_ir]
        )

        with open(pre_ir) as f:
            pre_cnt = sum(1 for ln in f if ln.lstrip().startswith("inst "))
        with open(opt_ir) as f:
            opt_cnt = sum(1 for ln in f if ln.lstrip().startswith("inst "))
        self.assertLess(opt_cnt, pre_cnt, f"Expected IR pass pipeline to reduce instructions ({pre_cnt} -> {opt_cnt})")

        js = r"""
const fs = require("fs");
const wasmPath = process.argv[1];
const bytes = fs.readFileSync(wasmPath);
if (!WebAssembly.validate(bytes)) process.exit(99);
const mod = new WebAssembly.Module(bytes);
const inst = new WebAssembly.Instance(mod, {
  env: { host_mix: (a, b) => (a * b + 11) | 0 }
});
const out = inst.exports.run_all(-25.0);
process.stdout.write(String(out));
"""
        p = subprocess.run([self.node_bin, "-e", js, ir_wasm], capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0, f"WASM execution failed: {p.stderr}")

        # Differential check against native GCC using matching host_mix
        driver_c = c_src + r"""
#include <stdio.h>
int host_mix(int a, int b) { return a * b + 11; }
int main(void) { printf("%d\n", run_all(-25.0)); return 0; }
"""
        drv_path = os.path.join(self.tmp_dir, "adv_gcc.c")
        exe_path = os.path.join(self.tmp_dir, "adv_gcc")
        with open(drv_path, "w") as f:
            f.write(driver_c)
        gcc_res = run_gcc_host(drv_path, exe_path)
        self.assertEqual(gcc_res.returncode, 0, gcc_res.stderr)
        self.assertEqual(p.stdout.strip(), gcc_res.stdout.strip())

    def test_07_control_flow_switch_dowhile_shortcircuit_and_lnot(self):
        c_src = r"""
int putchar(int c);
int puts(const char *s);

static void out_u(unsigned int v) {
    char buf[16];
    int n = 0;
    if (v == 0U) { putchar('0'); return; }
    while (v > 0U) { buf[n++] = (char)('0' + (v % 10U)); v /= 10U; }
    while (n > 0) putchar(buf[--n]);
}

static void out_i(int v) {
    unsigned int u;
    if (v < 0) { putchar('-'); u = (unsigned int)(-(long long)v); }
    else { u = (unsigned int)v; }
    out_u(u);
}

static void out_sep(int v) { putchar(','); out_i(v); }
static void out_usep(unsigned int u) { putchar(','); out_u(u); }

static int g_hits = 0;
static int bump(int v) {
    g_hits = g_hits + v;
    return v;
}

int sw_signed(int x) {
    int out = 0;
    switch (x) {
        case -2: out = 700; break;
        case 0:  out = 100; break;
        case 1:  out = out + 10; /* fallthrough */
        case 2:  out = out + 20; break;
        default: out = 7; break;
    }
    return out;
}

unsigned int sw_unsigned(unsigned int u) {
    switch (u) {
        case 10U:        return 42U;
        case 0x80000005U: return 99U;
        default:         return 9U;
    }
}

int dw_loops(int n, double d0) {
    int sum = 0;
    int i = 0;
    do {
        i = i + 1;
        if (i == 2) continue;
        if (i == 6) break;
        sum = sum + i;
    } while (i < n);

    int once = 0;
    do {
        once = once + 1;
    } while (0);

    int fcnt = 0;
    do {
        fcnt = fcnt + 1;
    } while (d0);

    return sum * 100 + once * 10 + fcnt;
}

int main(void) {
    volatile double neg_zero = -0.0;
    volatile double pos_val = 3.5;
    volatile long long hi64 = 1LL << 32;
    volatile long long zero64 = 0LL;

    g_hits = 0;
    int a1 = (5 && 20);
    int a2 = (0 && bump(10));
    int h1 = g_hits;
    int a3 = (1 && bump(2));
    int h2 = g_hits;

    int o1 = (42 || bump(100));
    int h3 = g_hits;
    int o2 = (0 || 7);
    int o3 = (0 || bump(3));
    int h4 = g_hits;

    int n1 = !hi64;
    int n2 = !zero64;
    int n3 = !neg_zero;
    int n4 = !pos_val;

    out_i(sw_signed(-2)); out_sep(sw_signed(0)); out_sep(sw_signed(1)); out_sep(sw_signed(9));
    out_usep(sw_unsigned(10U)); out_usep(sw_unsigned(0x80000005U)); out_usep(sw_unsigned(1U));
    putchar('|');
    out_i(dw_loops(10, neg_zero)); out_sep(dw_loops(3, neg_zero));
    putchar('|');
    out_i(a1); out_sep(a2); out_sep(a3); out_sep(o1); out_sep(o2); out_sep(o3);
    putchar('|');
    out_i(h1); out_sep(h2); out_sep(h3); out_sep(h4);
    putchar('|');
    out_i(n1); out_sep(n2); out_sep(n3); out_sep(n4);
    putchar('\n');
    return 0;
}
"""
        ir_dump = os.path.join(self.tmp_dir, "ctrl.ir")
        src_path, ir_wasm = self._compile_ir_wasm("ctrl", c_src, ["--emit-ir-graph", ir_dump])
        ast_wasm = self._compile_ast_wasm("ctrl", c_src)
        exe_path = os.path.join(self.tmp_dir, "ctrl_gcc")

        gcc_res = run_gcc_host(src_path, exe_path)
        ir_res = run_wasi_wasm(self.node_bin, ir_wasm)
        ast_res = run_wasi_wasm(self.node_bin, ast_wasm)

        self.assertEqual(gcc_res.returncode, 0, gcc_res.stderr)
        self.assertEqual(ir_res.returncode, 0, ir_res.stderr)
        self.assertEqual(ast_res.returncode, 0, ast_res.stderr)
        self.assertEqual(ir_res.stdout, gcc_res.stdout)
        self.assertEqual(ir_res.stdout, ast_res.stdout)

        with open(ir_dump, "r") as f:
            ir_text = f.read()
        self.assertIn("op=ne", ir_text)

    def test_08_ir_serialization_ast_layout_and_replay(self):
        # Verify single-source zcc_ast_types.h compiles standalone and agrees on constants
        layout_probe = r"""
#include "zcc_ast_types.h"
#include "ir.h"
_Static_assert(ZCC_ND_GLOBAL_VAR == ND_GLOBAL_VAR, "global var kind mismatch");
_Static_assert(TY_FUNC == 15, "TY_FUNC enum mismatch");
_Static_assert(IR_TY_COUNT == 14, "IR_TY_COUNT mismatch");
int ok(void) { return (int)sizeof(Node); }
"""
        probe_p = subprocess.run(
            ["gcc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", REPO_ROOT, "-c", "-x", "c", "-", "-o", os.devnull],
            input=layout_probe,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(probe_p.returncode, 0, f"zcc_ast_types.h compile check failed: {probe_p.stderr}")

        c_src = r"""
int putchar(int c);
int puts(const char *s);

static void out_i(int v) {
    char buf[16];
    int n = 0;
    unsigned int u;
    if (v < 0) { putchar('-'); u = (unsigned int)(-(long long)v); }
    else { u = (unsigned int)v; }
    if (u == 0U) { putchar('0'); return; }
    while (u > 0U) { buf[n++] = (char)('0' + (u % 10U)); u /= 10U; }
    while (n > 0) putchar(buf[--n]);
}

int g_counter = 100;
int g_arr[4] = {10, 20, 30, 40};
const char *g_banner = "REPLAY_OK";

int mix_sig(int a, double b, int *p, long long c) {
    return a + (int)(b * 10.0) + p[2] + (int)(c - 1000LL);
}

int sum_variadic_stub(int base, ...) {
    return base + 15;
}

int main(void) {
    int m = mix_sig(g_counter, 2.5, g_arr, 1020LL);
    int v = sum_variadic_stub(15, 100, 200);
    puts(g_banner);
    out_i(m);
    putchar(':');
    out_i(v);
    putchar('\n');
    return 0;
}
"""
        ir_dump = os.path.join(self.tmp_dir, "replay_src.ir")
        src_path, orig_wasm = self._compile_ir_wasm("replay_src", c_src, ["--emit-ir-graph", ir_dump])

        with open(ir_dump, "r") as f:
            ir_txt = f.read()
        self.assertIn('global name="g_counter"', ir_txt)
        self.assertIn('global name="g_arr"', ir_txt)
        self.assertIn('global name="g_banner"', ir_txt)
        self.assertNotIn('global name=""', ir_txt)
        self.assertIn("param_types=i32,f64,ptr,i64", ir_txt)
        self.assertIn("variadic=1", ir_txt)

        repl_wasm = os.path.join(self.tmp_dir, "replay_out.wasm")
        rp = subprocess.run(
            [ZCC_BIN, "--replay-ir", ir_dump, "--target=wasm32", "-o", repl_wasm],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(rp.returncode, 0, f"--replay-ir wasm32 failed:\n{rp.stdout}\n{rp.stderr}")
        self.assertTrue(os.path.isfile(repl_wasm))

        exe_path = os.path.join(self.tmp_dir, "replay_gcc")
        gcc_res = run_gcc_host(src_path, exe_path)
        orig_res = run_wasi_wasm(self.node_bin, orig_wasm)
        repl_res = run_wasi_wasm(self.node_bin, repl_wasm)
        self.assertEqual(gcc_res.returncode, 0, gcc_res.stderr)
        self.assertEqual(orig_res.returncode, 0, orig_res.stderr)
        self.assertEqual(repl_res.returncode, 0, repl_res.stderr)
        self.assertEqual(orig_res.stdout, gcc_res.stdout)
        self.assertEqual(repl_res.stdout, gcc_res.stdout)

        # Fail-closed negative controls: empty and corrupt .ir inputs must fail
        empty_ir = os.path.join(self.tmp_dir, "empty.ir")
        corrupt_ir = os.path.join(self.tmp_dir, "corrupt.ir")
        with open(empty_ir, "w") as f:
            f.write("")
        with open(corrupt_ir, "w") as f:
            f.write("GARBAGE_NOT_AN_IR_MODULE\nunknown_directive foo=bar\n")
        for idx, bad_ir in enumerate((empty_ir, corrupt_ir)):
            bad_out = os.path.join(self.tmp_dir, f"bad_replay_{idx}.wasm")
            bp = subprocess.run(
                [ZCC_BIN, "--replay-ir", bad_ir, "--target=wasm32", "-o", bad_out],
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertNotEqual(bp.returncode, 0, f"Empty/corrupt IR unexpectedly succeeded: {bad_ir}")
            self.assertFalse(os.path.exists(bad_out), f"Stale output written for invalid IR: {bad_out}")

    def test_09_wasm_simd_f64x2_and_bytecode_vm_workload(self):
        simd_ir = os.path.join(self.tmp_dir, "simd_vec.ir")
        simd_wasm = os.path.join(self.tmp_dir, "simd_vec.wasm")
        with open(simd_ir, "w") as f:
            f.write(
                "; ZCC IR Graph Dump\n"
                'func name="simd4_kernel" ret=f64 num_params=4 id=0 stack_size=32 variadic=0 '
                'param_types=ptr,ptr,ptr,ptr params=[%pa,%pb,%pc,%pout]\n'
                'block id=0 label=".L0"\n'
                '  inst op=load type=ptr dst="%pa_v" src1="%stack_-8" src2="" label="" label2="" imm=0 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                '  inst op=load type=ptr dst="%pb_v" src1="%stack_-16" src2="" label="" label2="" imm=0 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                '  inst op=load type=ptr dst="%pc_v" src1="%stack_-24" src2="" label="" label2="" imm=0 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                '  inst op=load type=ptr dst="%po_v" src1="%stack_-32" src2="" label="" label2="" imm=0 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                '  inst op=vload4 type=v4f64 dst="%va" src1="%pa_v" src2="" label="" label2="" imm=0 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                '  inst op=vload4 type=v4f64 dst="%vb" src1="%pb_v" src2="" label="" label2="" imm=0 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                '  inst op=vload4 type=v4f64 dst="%vc" src1="%pc_v" src2="" label="" label2="" imm=0 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                '  inst op=vfadd type=v4f64 dst="%vsum" src1="%va" src2="%vb" label="" label2="" imm=0 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                '  inst op=vfsub type=v4f64 dst="%vdiff" src1="%vsum" src2="%vb" label="" label2="" imm=0 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                '  inst op=vfmul type=v4f64 dst="%vprod" src1="%vdiff" src2="%vb" label="" label2="" imm=0 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                '  inst op=vfma type=v4f64 dst="%vfma" src1="%va" src2="%vb" label="%vc" label2="" imm=0 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                '  inst op=vstore4 type=v4f64 dst="%po_v" src1="%vfma" src2="" label="" label2="" imm=0 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                '  inst op=vextract type=f64 dst="%chk" src1="%vprod" src2="" label="" label2="" imm=2 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                '  inst op=ret type=f64 dst="" src1="%chk" src2="" label="" label2="" imm=0 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                "end func\n"
                'func name="simd8_add" ret=f64 num_params=3 id=1 stack_size=24 variadic=0 '
                'param_types=ptr,ptr,ptr params=[%pa,%pb,%pout]\n'
                'block id=0 label=".L0"\n'
                '  inst op=load type=ptr dst="%pa8" src1="%stack_-8" src2="" label="" label2="" imm=0 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                '  inst op=load type=ptr dst="%pb8" src1="%stack_-16" src2="" label="" label2="" imm=0 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                '  inst op=load type=ptr dst="%po8" src1="%stack_-24" src2="" label="" label2="" imm=0 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                '  inst op=vload8 type=v8f64 dst="%va8" src1="%pa8" src2="" label="" label2="" imm=0 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                '  inst op=vload8 type=v8f64 dst="%vb8" src1="%pb8" src2="" label="" label2="" imm=0 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                '  inst op=vfadd type=v8f64 dst="%vs8" src1="%va8" src2="%vb8" label="" label2="" imm=0 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                '  inst op=vstore8 type=v8f64 dst="%po8" src1="%vs8" src2="" label="" label2="" imm=0 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                '  inst op=vextract type=f64 dst="%chk8" src1="%vs8" src2="" label="" label2="" imm=7 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                '  inst op=ret type=f64 dst="" src1="%chk8" src2="" label="" label2="" imm=0 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                "end func\n"
            )
        sp = subprocess.run(
            [ZCC_BIN, "--replay-ir", simd_ir, "--target=wasm32", "-o", simd_wasm],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(sp.returncode, 0, f"SIMD WASM compile failed:\n{sp.stdout}\n{sp.stderr}")
        with open(simd_wasm, "rb") as f:
            wasm_bytes = f.read()
        # Verify real v128 f64x2 SIMD opcodes are encoded (0xFD prefix + ULEB128 opcode)
        self.assertIn(b"\xfd\xf0\x01", wasm_bytes, "Missing f64x2.add opcode")
        self.assertIn(b"\xfd\xf2\x01", wasm_bytes, "Missing f64x2.mul opcode")
        self.assertIn(b"\xfd\x21", wasm_bytes, "Missing f64x2.extract_lane opcode")

        node_simd = r"""
const fs = require("fs");
const bytes = fs.readFileSync(process.argv[1]);
if (!WebAssembly.validate(bytes)) process.exit(99);
const mod = new WebAssembly.Module(bytes);
const inst = new WebAssembly.Instance(mod, {});
const mem = inst.exports.memory.buffer;
const f64 = new Float64Array(mem);
const ba = 8192, bb = 8320, bc = 8448, bo = 8576;
f64.set([1.5, 2.0, 3.0, 4.0], ba / 8);
f64.set([2.0, 3.0, 4.0, 0.5], bb / 8);
f64.set([0.5, 1.0, 2.0, 10.0], bc / 8);
const chk4 = inst.exports.simd4_kernel(ba, bb, bc, bo);
const out4 = Array.from(f64.subarray(bo / 8, bo / 8 + 4));

const ba8 = 9216, bb8 = 9344, bo8 = 9472;
f64.set([1, 2, 3, 4, 5, 6, 7, 8], ba8 / 8);
f64.set([10, 20, 30, 40, 50, 60, 70, 80], bb8 / 8);
const chk8 = inst.exports.simd8_add(ba8, bb8, bo8);
const out8 = Array.from(f64.subarray(bo8 / 8, bo8 / 8 + 8));
console.log(JSON.stringify({ chk4, out4, chk8, out8 }));
"""
        np = subprocess.run([self.node_bin, "-e", node_simd, simd_wasm], capture_output=True, text=True, timeout=30)
        self.assertEqual(np.returncode, 0, np.stderr)
        sdata = json.loads(np.stdout.strip())
        self.assertEqual(sdata["out4"], [3.5, 7.0, 14.0, 12.0])
        self.assertEqual(sdata["chk4"], 12.0)
        self.assertEqual(sdata["out8"], [11.0, 22.0, 33.0, 44.0, 55.0, 66.0, 77.0, 88.0])
        self.assertEqual(sdata["chk8"], 88.0)

        # Stateful bytecode VM with indirect dispatch table (function pointers)
        vm_c = r"""
int putchar(int c);

static void vm_put_i(int v) {
    char buf[16];
    int n = 0;
    unsigned int u;
    if (v < 0) { putchar('-'); u = (unsigned int)(-(long long)v); }
    else { u = (unsigned int)v; }
    if (u == 0U) { putchar('0'); return; }
    while (u > 0U) { buf[n++] = (char)('0' + (u % 10U)); u /= 10U; }
    while (n > 0) putchar(buf[--n]);
}

typedef struct {
    int stack[32];
    int sp;
    int ip;
    int halted;
    int err;
} VM;

typedef void (*OpFn)(VM *, int);

static void op_push(VM *vm, int imm) {
    if (vm->sp >= 32) { vm->err = 1; vm->halted = 1; return; }
    vm->stack[vm->sp++] = imm;
    vm->ip++;
}
static void op_add(VM *vm, int imm) {
    (void)imm;
    if (vm->sp < 2) { vm->err = 2; vm->halted = 1; return; }
    int b = vm->stack[--vm->sp];
    vm->stack[vm->sp - 1] += b;
    vm->ip++;
}
static void op_mul(VM *vm, int imm) {
    (void)imm;
    if (vm->sp < 2) { vm->err = 2; vm->halted = 1; return; }
    int b = vm->stack[--vm->sp];
    vm->stack[vm->sp - 1] *= b;
    vm->ip++;
}
static void op_sub(VM *vm, int imm) {
    (void)imm;
    if (vm->sp < 2) { vm->err = 2; vm->halted = 1; return; }
    int b = vm->stack[--vm->sp];
    vm->stack[vm->sp - 1] -= b;
    vm->ip++;
}
static void op_jnz(VM *vm, int imm) {
    if (vm->sp < 1) { vm->err = 3; vm->halted = 1; return; }
    int top = vm->stack[--vm->sp];
    if (top != 0) vm->ip = imm;
    else vm->ip++;
}
static void op_halt(VM *vm, int imm) {
    (void)imm;
    vm->halted = 1;
}

static int run_prog(const int *code, const int *args, int len, int *out_val) {
    OpFn table[6] = { op_push, op_add, op_mul, op_sub, op_jnz, op_halt };
    VM vm;
    vm.sp = 0; vm.ip = 0; vm.halted = 0; vm.err = 0;
    int steps = 0;
    while (!vm.halted && vm.ip >= 0 && vm.ip < len && steps < 256) {
        int opc = code[vm.ip];
        int imm = args[vm.ip];
        if (opc < 0 || opc >= 6) { vm.err = 9; break; }
        table[opc](&vm, imm);
        steps++;
    }
    *out_val = (vm.sp > 0) ? vm.stack[vm.sp - 1] : -1;
    return vm.err;
}

int main(void) {
    int code_ok[8]  = {0, 0, 2, 0, 1, 0, 3, 5};
    int args_ok[8]  = {7, 9, 0, 12, 0, 5, 0, 0}; /* (7*9 + 12) - 5 = 70 */
    int code_bad[3] = {0, 1, 5};                  /* stack underflow on add */
    int args_bad[3] = {4, 0, 0};
    int v1 = 0, v2 = 0;
    int e1 = run_prog(code_ok, args_ok, 8, &v1);
    int e2 = run_prog(code_bad, args_bad, 3, &v2);
    vm_put_i(e1); putchar(':'); vm_put_i(v1); putchar(':');
    vm_put_i(e2); putchar(':'); vm_put_i(v2); putchar('\n');
    return (e1 == 0 && v1 == 70 && e2 == 2) ? 0 : 1;
}
"""
        vm_src, vm_ir_wasm = self._compile_ir_wasm("vm", vm_c)
        vm_ast_wasm = self._compile_ast_wasm("vm", vm_c)
        vm_exe = os.path.join(self.tmp_dir, "vm_gcc")

        gcc_res = run_gcc_host(vm_src, vm_exe)
        ir_res = run_wasi_wasm(self.node_bin, vm_ir_wasm)
        ast_res = run_wasi_wasm(self.node_bin, vm_ast_wasm)

        self.assertEqual(gcc_res.returncode, 0, gcc_res.stderr)
        self.assertEqual(ir_res.returncode, 0, ir_res.stderr)
        self.assertEqual(ast_res.returncode, 0, ast_res.stderr)
        self.assertEqual(ir_res.stdout, gcc_res.stdout)
        self.assertEqual(ir_res.stdout, ast_res.stdout)

    def test_10_ir_to_spirv_vulkan10_and_negative_controls(self):
        spirv_val = shutil.which("spirv-val")
        self.assertIsNotNone(spirv_val, "spirv-val must be installed for fail-closed Vulkan 1.0 SPIR-V verification")
        spirv_dis = shutil.which("spirv-dis")

        shader_c = r"""
double sqrt(double x);
double fabs(double x);

static double helper_norm(double a, double b) {
    return sqrt(a * a + b * b);
}

unsigned int kernel_main(unsigned int n) {
    unsigned int acc = 0U;
    unsigned int i = 0U;
    while (i < n) {
        if ((i & 1U) == 0U) {
            acc = acc + i * 3U;
        } else {
            acc = acc + i;
        }
        i = i + 1U;
    }
    switch (n) {
        case 0U: acc = acc + 10U; break;
        case 4U: acc = acc + 25U; break;
        default: acc = acc + 1U; break;
    }
    double d = helper_norm(3.0, -4.0) + fabs(-2.0);
    return acc + (unsigned int)d;
}

unsigned int main(void) {
    return kernel_main(4U);
}
"""
        shader_src = os.path.join(self.tmp_dir, "shader.c")
        shader_ir = os.path.join(self.tmp_dir, "shader.ir")
        shader_spv = os.path.join(self.tmp_dir, "shader.spv")
        replay_spv = os.path.join(self.tmp_dir, "shader_replay.spv")
        with open(shader_src, "w") as f:
            f.write(shader_c)

        p = subprocess.run(
            [ZCC_BIN, "--ir", "--target=spirv", "--emit-ir-graph", shader_ir, shader_src, "-o", shader_spv],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(p.returncode, 0, f"zcc --ir --target=spirv failed:\n{p.stdout}\n{p.stderr}")
        self.assertTrue(os.path.isfile(shader_spv))
        with open(shader_spv, "rb") as f:
            spv_bytes = f.read()
        self.assertEqual(int.from_bytes(spv_bytes[:4], "little"), 0x07230203)

        val_p = subprocess.run([spirv_val, "--target-env", "vulkan1.0", shader_spv], capture_output=True, text=True, timeout=30)
        self.assertEqual(val_p.returncode, 0, f"spirv-val failed:\n{val_p.stderr}")

        if spirv_dis:
            dis_p = subprocess.run([spirv_dis, "--no-color", shader_spv], capture_output=True, text=True, timeout=30)
            self.assertEqual(dis_p.returncode, 0, dis_p.stderr)
            self.assertIn("OpLoopMerge", dis_p.stdout)
            self.assertIn("OpSelectionMerge", dis_p.stdout)
            self.assertIn("OpSwitch", dis_p.stdout)
            self.assertIn("OpFunctionCall", dis_p.stdout)

        rp = subprocess.run(
            [ZCC_BIN, "--replay-ir", shader_ir, "--target=spirv", "-o", replay_spv],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(rp.returncode, 0, f"--replay-ir --target=spirv failed:\n{rp.stdout}\n{rp.stderr}")
        val_rp = subprocess.run([spirv_val, "--target-env", "vulkan1.0", replay_spv], capture_output=True, text=True, timeout=30)
        self.assertEqual(val_rp.returncode, 0, f"replayed spirv-val failed:\n{val_rp.stderr}")

        # Negative control 1: unresolved host call must fail closed in SPIR-V backend
        bad_c = os.path.join(self.tmp_dir, "bad_host.c")
        bad_spv = os.path.join(self.tmp_dir, "bad_host.spv")
        with open(bad_c, "w") as f:
            f.write("extern int host_unknown_fn(int x);\nint main(void) { return host_unknown_fn(5); }\n")
        bp = subprocess.run(
            [ZCC_BIN, "--ir", "--target=spirv", bad_c, "-o", bad_spv],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertNotEqual(bp.returncode, 0, "Unresolved extern call must fail closed under --target=spirv")
        self.assertFalse(os.path.exists(bad_spv), "Invalid SPIR-V output must not be emitted on failure")

        # Negative control 2: 1-byte mutation of valid SPIR-V must be rejected by spirv-val
        mutated_spv = os.path.join(self.tmp_dir, "mutated.spv")
        corrupted = bytearray(spv_bytes)
        corrupted[len(corrupted) - 4] ^= 0xFF  # Corrupt final OpFunctionEnd word
        with open(mutated_spv, "wb") as f:
            f.write(corrupted)
        vp = subprocess.run([spirv_val, "--target-env", "vulkan1.0", mutated_spv], capture_output=True, text=True, timeout=30)
        self.assertNotEqual(vp.returncode, 0, "Mutated SPIR-V unexpectedly passed spirv-val")

    def test_11_builtin_va_args_wasm32_and_replay(self):
        c_src = r"""
#include <stdarg.h>
int putchar(int c);
int puts(const char *s);

static void put_ll(long long v) {
    char buf[32];
    int n = 0;
    unsigned long long u;
    if (v < 0) { putchar('-'); u = (unsigned long long)(-v); }
    else { u = (unsigned long long)v; }
    if (u == 0ULL) { putchar('0'); return; }
    while (u > 0ULL) { buf[n++] = (char)('0' + (u % 10ULL)); u /= 10ULL; }
    while (n > 0) putchar(buf[--n]);
}

long long sum_mixed_var(int count, ...) {
    va_list ap, ap2;
    va_start(ap, count);
    va_copy(ap2, ap);

    int a = va_arg(ap, int);
    double d = va_arg(ap, double);
    long long ll = va_arg(ap, long long);
    const char *msg = va_arg(ap, const char *);
    puts(msg);

    int a2 = va_arg(ap2, int);
    double d2 = va_arg(ap2, double);
    va_end(ap2);
    va_end(ap);

    return (long long)count + (long long)a + (long long)(d * 4.0) + ll + (long long)a2 + (long long)(d2 * 4.0);
}

int main(void) {
    long long res = sum_mixed_var(4, 10, 2.5, 10000000000LL, "VA_OK");
    put_ll(res);
    putchar('\n');
    return (int)(res % 100LL);
}
"""
        ir_dump = os.path.join(self.tmp_dir, "va_test.ir")
        src_path, ir_wasm = self._compile_ir_wasm("va_test", c_src, ["--emit-ir-graph", ir_dump])
        ast_wasm = self._compile_ast_wasm("va_test", c_src)
        rep_wasm = os.path.join(self.tmp_dir, "va_replay.wasm")
        rp = subprocess.run(
            [ZCC_BIN, "--replay-ir", ir_dump, "--target=wasm32", "-o", rep_wasm],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(rp.returncode, 0, f"--replay-ir va failed:\n{rp.stdout}\n{rp.stderr}")

        exe_path = os.path.join(self.tmp_dir, "va_gcc")
        gcc_res = run_gcc_host(src_path, exe_path)
        ir_res = run_wasi_wasm(self.node_bin, ir_wasm)
        ast_res = run_wasi_wasm(self.node_bin, ast_wasm)
        rep_res = run_wasi_wasm(self.node_bin, rep_wasm)

        self.assertEqual(gcc_res.returncode, 44, f"Unexpected GCC rc: {gcc_res.returncode}")
        self.assertEqual(ir_res.returncode, gcc_res.returncode)
        self.assertEqual(ast_res.returncode, gcc_res.returncode)
        self.assertEqual(rep_res.returncode, gcc_res.returncode)
        self.assertEqual(ir_res.stdout, gcc_res.stdout)
        self.assertEqual(ast_res.stdout, gcc_res.stdout)
        self.assertEqual(rep_res.stdout, gcc_res.stdout)

    def test_12_c_slp_v4f64_simd_and_alias_negative_control(self):
        c_src = r"""
int putchar(int c);

static void put_ll(long long v) {
    char buf[32];
    int n = 0;
    unsigned long long u;
    if (v < 0) { putchar('-'); u = (unsigned long long)(-v); }
    else { u = (unsigned long long)v; }
    if (u == 0ULL) { putchar('0'); return; }
    while (u > 0ULL) { buf[n++] = (char)('0' + (u % 10ULL)); u /= 10ULL; }
    while (n > 0) putchar(buf[--n]);
}

void vec4_ptr_safe(double *out, const double *a, const double *b, const double *c) {
    double r0 = a[0] * b[0] + c[0];
    double r1 = a[1] * b[1] + c[1];
    double r2 = a[2] * b[2] + c[2];
    double r3 = a[3] * b[3] + c[3];
    out[0] = r0;
    out[1] = r1;
    out[2] = r2;
    out[3] = r3;
}

void vec4_alias_neg(double *p, double *q) {
    p[0] = q[0] * 2.0 + 1.0;
    p[1] = q[1] * 2.0 + 1.0;
    p[2] = q[2] * 2.0 + 1.0;
    p[3] = q[3] * 2.0 + 1.0;
}

int main(void) {
    double la[4] = {2.5, 4.0, 6.25, 8.0};
    double lb[4] = {10.0, 10.0, 8.0, 10.0};
    double lc[4] = {10.0, 30.0, 90.0, 40.0};
    double lout[4] = {0.0, 0.0, 0.0, 0.0};
    for (int i = 0; i < 4; i++) lout[i] = la[i] * lb[i] + lc[i];

    double pa[4] = {1.5, 2.0, 3.0, 4.0};
    double pb[4] = {4.0, 10.0, 20.0, 100.0};
    double pc[4] = {11.0, 30.0, 80.0, 50.0};
    double pout[4] = {0.0, 0.0, 0.0, 0.0};
    vec4_ptr_safe(pout, pa, pb, pc);

    double overlap[5] = {1.0, 2.0, 3.0, 4.0, 5.0};
    vec4_alias_neg(overlap + 1, overlap);

    double arr[13] = {
        lout[0], lout[1], lout[2], lout[3],
        pout[0], pout[1], pout[2], pout[3],
        overlap[0], overlap[1], overlap[2], overlap[3], overlap[4]
    };
    for (int k = 0; k < 13; k++) {
        if (k) putchar(',');
        put_ll((long long)arr[k]);
    }
    putchar('\n');
    return 0;
}
"""
        ir_dump = os.path.join(self.tmp_dir, "c_slp.ir")
        src_path, ir_wasm = self._compile_ir_wasm("c_slp", c_src, ["--emit-ir-graph", ir_dump])
        ast_wasm = self._compile_ast_wasm("c_slp", c_src)
        rep_wasm = os.path.join(self.tmp_dir, "c_slp_rep.wasm")
        rp = subprocess.run(
            [ZCC_BIN, "--replay-ir", ir_dump, "--target=wasm32", "-o", rep_wasm],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(rp.returncode, 0, rp.stderr)

        # Native x86_64 --ir path (AVX2+FMA) when host CPU supports it
        ir_s = os.path.join(self.tmp_dir, "c_slp.s")
        ir_exe = os.path.join(self.tmp_dir, "c_slp_ir_x86")
        zx = subprocess.run([ZCC_BIN, "--ir", src_path, "-o", ir_s], capture_output=True, text=True, timeout=30)
        self.assertEqual(zx.returncode, 0, zx.stderr)
        ax = subprocess.run(["gcc", "-no-pie", "-mfma", "-mavx2", ir_s, "-o", ir_exe], capture_output=True, text=True, timeout=30)
        self.assertEqual(ax.returncode, 0, ax.stderr)

        exe_path = os.path.join(self.tmp_dir, "c_slp_gcc")
        gcc_res = run_gcc_host(src_path, exe_path)
        ir_res = run_wasi_wasm(self.node_bin, ir_wasm)
        ast_res = run_wasi_wasm(self.node_bin, ast_wasm)
        rep_res = run_wasi_wasm(self.node_bin, rep_wasm)

        expected = "35,70,140,120,17,50,140,450,1,3,7,15,31\n"
        self.assertEqual(gcc_res.stdout, expected)
        self.assertEqual(ir_res.stdout, expected)
        self.assertEqual(ast_res.stdout, expected)
        self.assertEqual(rep_res.stdout, expected)

        with open("/proc/cpuinfo") as cpu_f:
            cpu_txt = cpu_f.read()
        if "avx2" in cpu_txt and "fma" in cpu_txt:
            x86_res = subprocess.run([ir_exe], capture_output=True, text=True, timeout=30)
            self.assertEqual(x86_res.returncode, 0, x86_res.stderr)
            self.assertEqual(x86_res.stdout, expected)

        fn_ops = {}
        cur_fn = None
        with open(ir_dump, "r") as f:
            for line in f:
                s = line.strip()
                if s.startswith('func name="'):
                    cur_fn = s.split('"')[1]
                    fn_ops[cur_fn] = {}
                elif s.startswith("inst op=") and cur_fn:
                    op = s.split()[1].split("=")[1]
                    fn_ops[cur_fn][op] = fn_ops[cur_fn].get(op, 0) + 1
        self.assertGreaterEqual(fn_ops["main"].get("vstore4", 0), 1)
        self.assertGreaterEqual(fn_ops["vec4_ptr_safe"].get("vstore4", 0), 1)
        self.assertEqual(fn_ops["vec4_alias_neg"].get("vstore4", 0), 0, "Aliasing negative control unexpectedly vectorized")

        with open(ir_wasm, "rb") as fb:
            wb = fb.read()
        self.assertIn(b"\xfd\xf2\x01", wb, "Expected f64x2.mul in C->SIMD WASM output")
        self.assertIn(b"\xfd\xf0\x01", wb, "Expected f64x2.add in C->SIMD WASM output")

    def test_13_spirv_ssbo_arrays_and_live_vulkan_dispatch(self):
        spirv_val = shutil.which("spirv-val")
        self.assertIsNotNone(spirv_val, "spirv-val must be installed")
        self.assertTrue(os.path.exists("/usr/include/vulkan/vulkan.h"), "vulkan/vulkan.h must be present")

        vk_runner_c = r"""
#define _POSIX_C_SOURCE 200809L
#define VK_NO_PROTOTYPES
#include <vulkan/vulkan.h>
#include <dlfcn.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int read_bin(const char *path, uint32_t **out_w, size_t *out_sz) {
    FILE *fp = fopen(path, "rb");
    if (!fp) return -1;
    fseek(fp, 0, SEEK_END);
    long sz = ftell(fp);
    fseek(fp, 0, SEEK_SET);
    if (sz <= 0 || (sz % 4) != 0) { fclose(fp); return -1; }
    uint32_t *b = (uint32_t *)malloc((size_t)sz);
    if (!b || fread(b, 1, (size_t)sz, fp) != (size_t)sz) { free(b); fclose(fp); return -1; }
    fclose(fp);
    *out_w = b; *out_sz = (size_t)sz; return 0;
}

static int find_mt(const VkPhysicalDeviceMemoryProperties *mp, uint32_t bits, VkMemoryPropertyFlags w) {
    for (uint32_t i = 0; i < mp->memoryTypeCount; i++) {
        if ((bits & (1u << i)) && (mp->memoryTypes[i].propertyFlags & w) == w) return (int)i;
    }
    return -1;
}

int main(int argc, char **argv) {
    if (argc < 4) return 2;
    int nb = atoi(argv[2]);
    if (nb <= 0 || nb > 16 || argc != 3 + nb) return 2;
    uint32_t *spv_w = NULL; size_t spv_sz = 0;
    if (read_bin(argv[1], &spv_w, &spv_sz) != 0) return 3;
    void *vklib = dlopen("libvulkan.so.1", RTLD_NOW | RTLD_LOCAL);
    if (!vklib) return 4;
    PFN_vkGetInstanceProcAddr gipa = (PFN_vkGetInstanceProcAddr)dlsym(vklib, "vkGetInstanceProcAddr");
    PFN_vkCreateInstance ci = (PFN_vkCreateInstance)gipa(VK_NULL_HANDLE, "vkCreateInstance");
    if (!ci) return 4;
    VkApplicationInfo app = {0};
    app.sType = VK_STRUCTURE_TYPE_APPLICATION_INFO;
    app.apiVersion = VK_API_VERSION_1_0;
    VkInstanceCreateInfo ici = {0};
    ici.sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO;
    ici.pApplicationInfo = &app;
    VkInstance inst = VK_NULL_HANDLE;
    if (ci(&ici, NULL, &inst) != VK_SUCCESS) return 5;
#define LI(fn) PFN_##fn p_##fn = (PFN_##fn)gipa(inst, #fn)
    LI(vkDestroyInstance); LI(vkEnumeratePhysicalDevices); LI(vkGetPhysicalDeviceProperties);
    LI(vkGetPhysicalDeviceFeatures); LI(vkGetPhysicalDeviceQueueFamilyProperties);
    LI(vkGetPhysicalDeviceMemoryProperties); LI(vkCreateDevice); LI(vkGetDeviceProcAddr);
    uint32_t pdn = 16; VkPhysicalDevice pds[16]; p_vkEnumeratePhysicalDevices(inst, &pdn, pds);
    if (pdn == 0) return 6;
    VkPhysicalDevice pd = VK_NULL_HANDLE; uint32_t qf = 0; VkPhysicalDeviceFeatures pf = {0};
    for (uint32_t d = 0; d < pdn; d++) {
        VkPhysicalDeviceProperties props; p_vkGetPhysicalDeviceProperties(pds[d], &props);
        uint32_t qn = 16; VkQueueFamilyProperties qps[16];
        p_vkGetPhysicalDeviceQueueFamilyProperties(pds[d], &qn, qps);
        for (uint32_t q = 0; q < qn; q++) {
            if (qps[q].queueFlags & VK_QUEUE_COMPUTE_BIT) { pd = pds[d]; qf = q; p_vkGetPhysicalDeviceFeatures(pd, &pf); break; }
        }
        if (pd && props.deviceType == VK_PHYSICAL_DEVICE_TYPE_CPU) break;
    }
    if (!pd) return 7;
    VkPhysicalDeviceFeatures ef = {0};
    ef.shaderInt64 = pf.shaderInt64; ef.shaderFloat64 = pf.shaderFloat64;
    float prio = 1.0f;
    VkDeviceQueueCreateInfo qci = {0};
    qci.sType = VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO;
    qci.queueFamilyIndex = qf; qci.queueCount = 1; qci.pQueuePriorities = &prio;
    VkDeviceCreateInfo dci = {0};
    dci.sType = VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO;
    dci.queueCreateInfoCount = 1; dci.pQueueCreateInfos = &qci; dci.pEnabledFeatures = &ef;
    VkDevice dev = VK_NULL_HANDLE;
    if (p_vkCreateDevice(pd, &dci, NULL, &dev) != VK_SUCCESS) return 8;
#define LD(fn) PFN_##fn p_##fn = (PFN_##fn)p_vkGetDeviceProcAddr(dev, #fn)
    LD(vkDestroyDevice); LD(vkGetDeviceQueue); LD(vkCreateBuffer); LD(vkDestroyBuffer);
    LD(vkGetBufferMemoryRequirements); LD(vkAllocateMemory); LD(vkFreeMemory); LD(vkBindBufferMemory);
    LD(vkMapMemory); LD(vkUnmapMemory); LD(vkCreateShaderModule); LD(vkDestroyShaderModule);
    LD(vkCreateDescriptorSetLayout); LD(vkDestroyDescriptorSetLayout); LD(vkCreatePipelineLayout);
    LD(vkDestroyPipelineLayout); LD(vkCreateComputePipelines); LD(vkDestroyPipeline);
    LD(vkCreateDescriptorPool); LD(vkDestroyDescriptorPool); LD(vkAllocateDescriptorSets);
    LD(vkUpdateDescriptorSets); LD(vkCreateCommandPool); LD(vkDestroyCommandPool);
    LD(vkAllocateCommandBuffers); LD(vkBeginCommandBuffer); LD(vkEndCommandBuffer);
    LD(vkCmdBindPipeline); LD(vkCmdBindDescriptorSets); LD(vkCmdDispatch);
    LD(vkQueueSubmit); LD(vkQueueWaitIdle);
    VkQueue q = VK_NULL_HANDLE; p_vkGetDeviceQueue(dev, qf, 0, &q);
    VkPhysicalDeviceMemoryProperties mp; p_vkGetPhysicalDeviceMemoryProperties(pd, &mp);
    VkBuffer bufs[16] = {0}; VkDeviceMemory mems[16] = {0}; size_t szs[16] = {0};
    VkDescriptorSetLayoutBinding lbs[16] = {0}; VkDescriptorBufferInfo bis[16] = {0};
    for (int i = 0; i < nb; i++) {
        FILE *fp = fopen(argv[3 + i], "rb");
        if (!fp) return 10;
        fseek(fp, 0, SEEK_END); long fs = ftell(fp); fseek(fp, 0, SEEK_SET);
        szs[i] = (size_t)(fs > 0 ? fs : 4);
        void *hd = calloc(1, szs[i]);
        if (fs > 0 && fread(hd, 1, (size_t)fs, fp) != (size_t)fs) return 10;
        fclose(fp);
        VkBufferCreateInfo bci = {0};
        bci.sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO; bci.size = szs[i];
        bci.usage = VK_BUFFER_USAGE_STORAGE_BUFFER_BIT; bci.sharingMode = VK_SHARING_MODE_EXCLUSIVE;
        if (p_vkCreateBuffer(dev, &bci, NULL, &bufs[i]) != VK_SUCCESS) return 11;
        VkMemoryRequirements mr; p_vkGetBufferMemoryRequirements(dev, bufs[i], &mr);
        int mt = find_mt(&mp, mr.memoryTypeBits, VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT);
        if (mt < 0) return 12;
        VkMemoryAllocateInfo mai = {0};
        mai.sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO; mai.allocationSize = mr.size; mai.memoryTypeIndex = (uint32_t)mt;
        if (p_vkAllocateMemory(dev, &mai, NULL, &mems[i]) != VK_SUCCESS) return 13;
        if (p_vkBindBufferMemory(dev, bufs[i], mems[i], 0) != VK_SUCCESS) return 14;
        void *pm = NULL; p_vkMapMemory(dev, mems[i], 0, szs[i], 0, &pm);
        memcpy(pm, hd, szs[i]); p_vkUnmapMemory(dev, mems[i]); free(hd);
        lbs[i].binding = (uint32_t)i; lbs[i].descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER;
        lbs[i].descriptorCount = 1; lbs[i].stageFlags = VK_SHADER_STAGE_COMPUTE_BIT;
        bis[i].buffer = bufs[i]; bis[i].range = szs[i];
    }
    VkDescriptorSetLayoutCreateInfo dslci = {0};
    dslci.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO;
    dslci.bindingCount = (uint32_t)nb; dslci.pBindings = lbs;
    VkDescriptorSetLayout dsl = VK_NULL_HANDLE; p_vkCreateDescriptorSetLayout(dev, &dslci, NULL, &dsl);
    VkPipelineLayoutCreateInfo plci = {0};
    plci.sType = VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO;
    plci.setLayoutCount = 1; plci.pSetLayouts = &dsl;
    VkPipelineLayout pl = VK_NULL_HANDLE; p_vkCreatePipelineLayout(dev, &plci, NULL, &pl);
    VkShaderModuleCreateInfo smci = {0};
    smci.sType = VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO; smci.codeSize = spv_sz; smci.pCode = spv_w;
    VkShaderModule sm = VK_NULL_HANDLE; p_vkCreateShaderModule(dev, &smci, NULL, &sm);
    VkComputePipelineCreateInfo cpci = {0};
    cpci.sType = VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO;
    cpci.stage.sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO;
    cpci.stage.stage = VK_SHADER_STAGE_COMPUTE_BIT; cpci.stage.module = sm; cpci.stage.pName = "main"; cpci.layout = pl;
    VkPipeline pipe = VK_NULL_HANDLE;
    if (p_vkCreateComputePipelines(dev, VK_NULL_HANDLE, 1, &cpci, NULL, &pipe) != VK_SUCCESS) return 18;
    VkDescriptorPoolSize dps = { VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, (uint32_t)nb };
    VkDescriptorPoolCreateInfo dpci = {0};
    dpci.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO; dpci.maxSets = 1; dpci.poolSizeCount = 1; dpci.pPoolSizes = &dps;
    VkDescriptorPool dp = VK_NULL_HANDLE; p_vkCreateDescriptorPool(dev, &dpci, NULL, &dp);
    VkDescriptorSetAllocateInfo dsai = {0};
    dsai.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO; dsai.descriptorPool = dp; dsai.descriptorSetCount = 1; dsai.pSetLayouts = &dsl;
    VkDescriptorSet ds = VK_NULL_HANDLE; p_vkAllocateDescriptorSets(dev, &dsai, &ds);
    VkWriteDescriptorSet ws[16] = {0};
    for (int i = 0; i < nb; i++) {
        ws[i].sType = VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET; ws[i].dstSet = ds;
        ws[i].dstBinding = (uint32_t)i; ws[i].descriptorCount = 1;
        ws[i].descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER; ws[i].pBufferInfo = &bis[i];
    }
    p_vkUpdateDescriptorSets(dev, (uint32_t)nb, ws, 0, NULL);
    VkCommandPoolCreateInfo cpi = {0}; cpi.sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO; cpi.queueFamilyIndex = qf;
    VkCommandPool cp = VK_NULL_HANDLE; p_vkCreateCommandPool(dev, &cpi, NULL, &cp);
    VkCommandBufferAllocateInfo cbai = {0};
    cbai.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO; cbai.commandPool = cp;
    cbai.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY; cbai.commandBufferCount = 1;
    VkCommandBuffer cb = VK_NULL_HANDLE; p_vkAllocateCommandBuffers(dev, &cbai, &cb);
    VkCommandBufferBeginInfo cbbi = {0}; cbbi.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO;
    cbbi.flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT;
    p_vkBeginCommandBuffer(cb, &cbbi); p_vkCmdBindPipeline(cb, VK_PIPELINE_BIND_POINT_COMPUTE, pipe);
    p_vkCmdBindDescriptorSets(cb, VK_PIPELINE_BIND_POINT_COMPUTE, pl, 0, 1, &ds, 0, NULL);
    p_vkCmdDispatch(cb, 1, 1, 1); p_vkEndCommandBuffer(cb);
    VkSubmitInfo si = {0}; si.sType = VK_STRUCTURE_TYPE_SUBMIT_INFO; si.commandBufferCount = 1; si.pCommandBuffers = &cb;
    if (p_vkQueueSubmit(q, 1, &si, VK_NULL_HANDLE) != VK_SUCCESS) return 23;
    p_vkQueueWaitIdle(q);
    for (int i = 0; i < nb; i++) {
        void *pm = NULL; p_vkMapMemory(dev, mems[i], 0, szs[i], 0, &pm);
        FILE *fp = fopen(argv[3 + i], "wb"); fwrite(pm, 1, szs[i], fp); fclose(fp);
        p_vkUnmapMemory(dev, mems[i]);
    }
    p_vkDestroyCommandPool(dev, cp, NULL); p_vkDestroyDescriptorPool(dev, dp, NULL);
    p_vkDestroyPipeline(dev, pipe, NULL); p_vkDestroyShaderModule(dev, sm, NULL);
    p_vkDestroyPipelineLayout(dev, pl, NULL); p_vkDestroyDescriptorSetLayout(dev, dsl, NULL);
    for (int i = 0; i < nb; i++) { p_vkDestroyBuffer(dev, bufs[i], NULL); p_vkFreeMemory(dev, mems[i], NULL); }
    p_vkDestroyDevice(dev, NULL); p_vkDestroyInstance(inst, NULL); dlclose(vklib); free(spv_w);
    return 0;
}
"""
        vk_src = os.path.join(self.tmp_dir, "vk_runner.c")
        vk_bin = os.path.join(self.tmp_dir, "vk_runner")
        with open(vk_src, "w") as f:
            f.write(vk_runner_c)
        vk_bld = subprocess.run(
            ["gcc", "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror", vk_src, "-ldl", "-o", vk_bin],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(vk_bld.returncode, 0, vk_bld.stderr)

        vk_env = dict(os.environ)
        if os.path.exists("/usr/share/vulkan/icd.d/lvp_icd.json"):
            vk_env["VK_ICD_FILENAMES"] = "/usr/share/vulkan/icd.d/lvp_icd.json"

        k_c = r"""
float helper_fma(float x, float y, float z) {
    return x * y + z;
}
unsigned int saxpy_f32(float *out, const float *a, const float *b, unsigned int n, float alpha) {
    unsigned int i = 0U;
    float sum = 0.0f;
    while (i < n) {
        float v = helper_fma(a[i], alpha, b[i]);
        out[i] = v;
        sum = sum + v;
        i = i + 1U;
    }
    return (unsigned int)sum;
}
"""
        k_host = k_c + r"""
#include <stdio.h>
int main(void) {
    float a[6] = {1.5f, 2.0f, 3.5f, 4.0f, -1.0f, 8.25f};
    float b[6] = {10.0f, 20.0f, 30.0f, 40.0f, 5.5f, 1.5f};
    float out[6] = {0};
    unsigned int rc = saxpy_f32(out, a, b, 6U, 2.0f);
    printf("%u", rc);
    for (int i = 0; i < 6; i++) printf(",%.6f", out[i]);
    return 0;
}
"""
        kc_p = os.path.join(self.tmp_dir, "vk_saxpy.c")
        kir_p = os.path.join(self.tmp_dir, "vk_saxpy.ir")
        kspv_p = os.path.join(self.tmp_dir, "vk_saxpy.spv")
        krep_p = os.path.join(self.tmp_dir, "vk_saxpy_rep.spv")
        khc_p = os.path.join(self.tmp_dir, "vk_saxpy_host.c")
        khb_p = os.path.join(self.tmp_dir, "vk_saxpy_host")
        with open(kc_p, "w") as f:
            f.write(k_c)
        with open(khc_p, "w") as f:
            f.write(k_host)
        self.assertEqual(subprocess.run([ZCC_BIN, "--ir", "--target=spirv", "--emit-ir-graph", kir_p, kc_p, "-o", kspv_p], capture_output=True, text=True, timeout=30).returncode, 0)
        self.assertEqual(subprocess.run([spirv_val, "--target-env", "vulkan1.0", kspv_p], capture_output=True, text=True, timeout=30).returncode, 0)
        self.assertEqual(subprocess.run([ZCC_BIN, "--replay-ir", kir_p, "--target=spirv", "-o", krep_p], capture_output=True, text=True, timeout=30).returncode, 0)
        self.assertEqual(subprocess.run([spirv_val, "--target-env", "vulkan1.0", krep_p], capture_output=True, text=True, timeout=30).returncode, 0)

        self.assertEqual(subprocess.run(["gcc", "-O2", khc_p, "-o", khb_p], capture_output=True, text=True, timeout=30).returncode, 0)
        gcc_ref = subprocess.run([khb_p], capture_output=True, text=True, timeout=30).stdout.strip()

        for tag, spv_p in (("direct", kspv_p), ("replay", krep_p)):
            b0 = os.path.join(self.tmp_dir, f"{tag}_b0.bin")
            b1 = os.path.join(self.tmp_dir, f"{tag}_b1.bin")
            b2 = os.path.join(self.tmp_dir, f"{tag}_b2.bin")
            b3 = os.path.join(self.tmp_dir, f"{tag}_b3.bin")
            b4 = os.path.join(self.tmp_dir, f"{tag}_b4.bin")
            with open(b0, "wb") as f: f.write(struct.pack("<I", 0))
            with open(b1, "wb") as f: f.write(struct.pack("<6f", *([0.0] * 6)))
            with open(b2, "wb") as f: f.write(struct.pack("<6f", 1.5, 2.0, 3.5, 4.0, -1.0, 8.25))
            with open(b3, "wb") as f: f.write(struct.pack("<6f", 10.0, 20.0, 30.0, 40.0, 5.5, 1.5))
            with open(b4, "wb") as f: f.write(struct.pack("<If", 6, 2.0))
            vr = subprocess.run([vk_bin, spv_p, "5", b0, b1, b2, b3, b4], env=vk_env, capture_output=True, text=True, timeout=30)
            self.assertEqual(vr.returncode, 0, f"Vulkan dispatch ({tag}) failed: {vr.stderr}")
            with open(b0, "rb") as f:
                zout = struct.unpack("<I", f.read())[0]
            with open(b1, "rb") as f:
                arr_out = struct.unpack("<6f", f.read())
            vk_str = ",".join([str(zout)] + [f"{x:.6f}" for x in arr_out])
            self.assertEqual(vk_str, gcc_ref)

        # Negative controls for StorageBuffer restrictions: must fail closed
        for bname, bsrc in (
            ("dyn_alias", "void f(int *a, int *b, int c) { int *p = c ? a : b; p[0] = 1; }\n"),
            ("sub32", "void f(char *a) { a[0] = 1; }\n"),
            ("mixed_w", "void f(int *a) { a[0] = 1; ((double*)a)[1] = 2.0; }\n"),
            ("local_mix", "void f(int *a, int c) { int loc[4] = {0,0,0,0}; int *p = c ? a : loc; p[0] = 1; }\n"),
            ("too_many_p", "void f(int *p0, int p1, int p2, int p3, int p4, int p5, int p6, int p7, int p8) { p0[0] = p8; }\n"),
        ):
            bc = os.path.join(self.tmp_dir, f"neg_{bname}.c")
            bs = os.path.join(self.tmp_dir, f"neg_{bname}.spv")
            with open(bc, "w") as f:
                f.write(bsrc)
            bp = subprocess.run([ZCC_BIN, "--ir", "--target=spirv", bc, "-o", bs], capture_output=True, text=True, timeout=30)
            self.assertNotEqual(bp.returncode, 0, f"{bname} should fail closed under --target=spirv")
            self.assertFalse(os.path.exists(bs))

    def test_14_hardening_va_slp_and_ir_fail_closed_controls(self):
        # 1. Variadic edge cases: 0 extra args, float promotion, unused (void)va_arg, nested va_list forwarding
        va_edge_c = r"""
#include <stdarg.h>
int putchar(int c);

static void put_ll(long long v) {
    char buf[32];
    int n = 0;
    unsigned long long u;
    if (v < 0) { putchar('-'); u = (unsigned long long)(-v); }
    else { u = (unsigned long long)v; }
    if (u == 0ULL) { putchar('0'); return; }
    while (u > 0ULL) { buf[n++] = (char)('0' + (u % 10ULL)); u /= 10ULL; }
    while (n > 0) putchar(buf[--n]);
}

static long long fwd_va(int n, va_list ap) {
    if (n <= 0) return 77LL;
    unsigned int u = va_arg(ap, unsigned int);
    double flt = va_arg(ap, double);
    int skipped = va_arg(ap, int);
    (void)skipped;
    long long tail = va_arg(ap, long long);
    return (long long)(unsigned long long)u + (long long)(flt * 2.0) + tail;
}

long long call_fwd(int n, ...) {
    va_list ap;
    va_start(ap, n);
    long long r = fwd_va(n, ap);
    va_end(ap);
    return r;
}

int main(void) {
    long long a = call_fwd(0);
    long long b = call_fwd(4, 0x80000005U, 3.5f, 999, 100LL);
    put_ll(a);
    putchar(':');
    put_ll(b);
    putchar('\n');
    return 0;
}
"""
        src_p, ir_w = self._compile_ir_wasm("va_edge", va_edge_c)
        ast_w = self._compile_ast_wasm("va_edge", va_edge_c)
        gcc_res = run_gcc_host(src_p, os.path.join(self.tmp_dir, "va_edge_gcc"))
        ir_res = run_wasi_wasm(self.node_bin, ir_w)
        ast_res = run_wasi_wasm(self.node_bin, ast_w)
        self.assertEqual(gcc_res.stdout, "77:2147483760\n")
        self.assertEqual(ir_res.stdout, gcc_res.stdout)
        self.assertEqual(ast_res.stdout, gcc_res.stdout)

        # Also verify unused `(void)va_arg(ap, int)` in `--ir` + `--replay-ir` advances ap cleanly
        va_void_c = va_edge_c.replace("    int skipped = va_arg(ap, int);\n    (void)skipped;", "    (void)va_arg(ap, int);")
        va_void_ir = os.path.join(self.tmp_dir, "va_void.ir")
        va_void_src, va_void_w = self._compile_ir_wasm("va_void", va_void_c, ["--emit-ir-graph", va_void_ir])
        va_void_rep = os.path.join(self.tmp_dir, "va_void_rep.wasm")
        self.assertEqual(subprocess.run([ZCC_BIN, "--replay-ir", va_void_ir, "--target=wasm32", "-o", va_void_rep], capture_output=True, text=True, timeout=30).returncode, 0)
        self.assertEqual(run_wasi_wasm(self.node_bin, va_void_w).stdout, "77:2147483760\n")
        self.assertEqual(run_wasi_wasm(self.node_bin, va_void_rep).stdout, "77:2147483760\n")

        # 2. Malformed/invalid IR fail-closed negative controls in ir_to_wasm
        bad_irs = {
            "va_copy_1arg": (
                "; ZCC IR Graph Dump\n"
                'func name="f" ret=void num_params=0 id=0 stack_size=32 variadic=1\n'
                'block id=0 label=".L0"\n'
                '  inst op=addr type=ptr dst="%ap" src1="%stack_-16" src2="" label="" label2="" imm=0 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                '  inst op=arg type=ptr dst="" src1="%ap" src2="" label="" label2="" imm=0 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                '  inst op=call type=void dst="%rv" src1="" src2="" label="__builtin_va_copy" label2="" imm=0 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                '  inst op=ret type=void dst="" src1="" src2="" label="" label2="" imm=0 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                "end func\n"
            ),
            "bad_vstore4": (
                "; ZCC IR Graph Dump\n"
                'func name="f" ret=void num_params=1 id=0 stack_size=16 variadic=0 param_types=ptr\n'
                'block id=0 label=".L0"\n'
                '  inst op=load type=ptr dst="%p" src1="%stack_-8" src2="" label="" label2="" imm=0 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                '  inst op=const type=f64 dst="%notvec" src1="" src2="" label="" label2="" imm=0 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                '  inst op=vstore4 type=v4f64 dst="%p" src1="%notvec" src2="" label="" label2="" imm=0 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                '  inst op=ret type=void dst="" src1="" src2="" label="" label2="" imm=0 lineno=0 tag=0 vuln_tags=0 flags=0\n'
                "end func\n"
            ),
        }
        for name, txt in bad_irs.items():
            irp = os.path.join(self.tmp_dir, f"bad_{name}.ir")
            outw = os.path.join(self.tmp_dir, f"bad_{name}.wasm")
            with open(irp, "w") as f:
                f.write(txt)
            rp = subprocess.run([ZCC_BIN, "--replay-ir", irp, "--target=wasm32", "-o", outw], capture_output=True, text=True, timeout=30)
            self.assertNotEqual(rp.returncode, 0, f"{name} unexpectedly succeeded")
            self.assertFalse(os.path.exists(outw))

        # 3. SLP escaped pointer-slot (&p) must NOT vectorize and must remain bit-exact
        slp_neg_c = r"""
int putchar(int c);
void escaped_ptr_fn(double *out, double *a, double *b) {
    double **pp = &out;
    double *other = out;
    out[0] = a[0] * b[0] + 1.0;
    *pp = other + 1;
    out[1] = a[1] * b[1] + 1.0;
    out[2] = a[2] * b[2] + 1.0;
    out[3] = a[3] * b[3] + 1.0;
}
int main(void) {
    double a[4] = {1.0, 2.0, 3.0, 4.0};
    double b[4] = {10.0, 10.0, 10.0, 10.0};
    double out[6] = {0, 0, 0, 0, 0, 0};
    escaped_ptr_fn(out, a, b);
    int s = (int)out[0] + (int)out[1] + (int)out[2] + (int)out[3] + (int)out[4];
    putchar('0' + (s / 100)); putchar('0' + ((s / 10) % 10)); putchar('0' + (s % 10)); putchar('\n');
    return 0;
}
"""
        slp_ir = os.path.join(self.tmp_dir, "slp_esc.ir")
        slp_src, slp_w = self._compile_ir_wasm("slp_esc", slp_neg_c, ["--emit-ir-graph", slp_ir])
        slp_gcc = run_gcc_host(slp_src, os.path.join(self.tmp_dir, "slp_esc_gcc"))
        slp_w_res = run_wasi_wasm(self.node_bin, slp_w)
        self.assertEqual(slp_w_res.stdout, slp_gcc.stdout)
        cur_fn = None
        esc_vstore = 0
        with open(slp_ir, "r") as f:
            for line in f:
                s = line.strip()
                if s.startswith('func name="'):
                    cur_fn = s.split('"')[1]
                elif s.startswith("inst op=vstore4") and cur_fn == "escaped_ptr_fn":
                    esc_vstore += 1
        self.assertEqual(esc_vstore, 0, "Escaped ptr slot &out must never SLP-vectorize")


if __name__ == "__main__":
    unittest.main(verbosity=2)
