#!/usr/bin/env python3
"""G49: SysV AMD64 80-bit extended-precision long double ABI & precision suite.
Zero Python assert statements — uses explicit fail-closed checks.
"""
from decimal import Decimal, getcontext
import json
import os
import pathlib
import subprocess
import sys
import tempfile

getcontext().prec = 120

ROOT = pathlib.Path(__file__).resolve().parent.parent
ZCC = ROOT / "zcc"
ZCC2 = ROOT / "zcc2"
OUT_JSON = ROOT / "evidence" / "hegemonikon_omega" / "LONG_DOUBLE_ABI_CONFORMANCE.json"

UNIT_MAIN_C = r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <stdarg.h>
#include <float.h>
#include <fenv.h>

struct S1 { long double x; };
struct S2 { char tag; long double x; int k; };

static const long double G_PREC = 1.0L + 0x1p-63L;
static const long double G_NEG  = -0.3L;
static const long double G_ARR[3] = { 1.5L, 1.0L + 0x1p-62L, -2.75L };
static const struct S2 G_STRUCT = { 'Z', 1.0L + 0x1p-61L, 77 };

static void get10(long double v, unsigned char out[10]) {
    memset(out, 0, 10);
    memcpy(out, &v, 10);
}

static long double ret_ld(long double a, long double b) {
    return a + b * 0x1p-63L;
}

static struct S1 ret_s1(struct S1 a) {
    a.x = a.x + 0x1p-62L;
    return a;
}

static struct S2 ret_s2(struct S2 s) {
    s.x = s.x * 3.0L;
    s.k += 10;
    return s;
}

static long double mix_abi(int g1, int g2, int g3, int g4, int g5, int g6, int g7,
                           double d1, double d2, long double l1, int g8, long double l2) {
    long double acc = l1 + l2;
    acc += (long double)(g1 + g2 + g3 + g4 + g5 + g6 + g7 + g8);
    acc += (long double)(d1 + d2);
    return acc;
}

static long double sum_va(long double first, int n, ...) {
    va_list ap;
    long double s = first;
    int i;
    va_start(ap, n);
    for (i = 0; i < n; i++) {
        if ((i % 2) == 0) {
            s += va_arg(ap, long double);
        } else {
            s += (long double)va_arg(ap, int);
        }
    }
    va_end(ap);
    return s;
}

static int check(int cond, const char *name) {
    if (!cond) {
        fprintf(stderr, "FAIL: %s\n", name);
        return 1;
    }
    return 0;
}

static int hex10(char *buf, const unsigned char b[10]) {
    int i;
    for (i = 0; i < 10; i++) sprintf(buf + i * 2, "%02x", b[i]);
    buf[20] = '\0';
    return 0;
}

int main(void) {
    int fails = 0;
    unsigned char b0[10], b1[10];
    char hbuf[32], sbuf[128];

    /* 1. Layout & alignment */
    fails += check(sizeof(long double) == 16, "sizeof_ld_16");
    fails += check(_Alignof(long double) == 16, "alignof_ld_16");
    fails += check(sizeof(_Complex long double) == 32, "sizeof_cld_32");
    fails += check(_Alignof(_Complex long double) == 16, "alignof_cld_16");
    {
        struct S2 tmp;
        long off_x = (char *)&tmp.x - (char *)&tmp;
        long off_k = (char *)&tmp.k - (char *)&tmp;
        fails += check(off_x == 16, "struct_s2_off_x_16");
        fails += check(off_k == 32, "struct_s2_off_k_32");
        fails += check(sizeof(struct S2) == 48, "sizeof_struct_s2_48");
        fails += check((((uintptr_t)&tmp.x) & 15) == 0, "stack_align_16");
    }

    /* 2. Extended 64-bit mantissa precision */
    {
        volatile long double one = 1.0L;
        volatile long double tiny = 0x1p-63L;
        long double sum = one + tiny;
        long double diff = sum - one;
        fails += check(sum > one, "eps_63_gt_one");
        fails += check(diff == tiny, "eps_63_exact_diff");

        volatile long double big = 1e18L;
        volatile long double bigp1 = big + 1.0L;
        fails += check((bigp1 - big) == 1.0L, "1e18_plus_1_exact");
        fails += check((G_PREC - 1.0L) == 0x1p-63L, "global_prec_exact");
        fails += check((G_ARR[1] - 1.0L) == 0x1p-62L, "global_arr_exact");
        fails += check((G_STRUCT.x - 1.0L) == 0x1p-61L && G_STRUCT.k == 77, "global_struct_exact");
        get10(sum, b0);
        hex10(hbuf, b0);
        printf("BITS_1_PLUS_2M63=%s\n", hbuf);
    }

    /* 3. Arithmetic, unary neg, inc/dec, compound, ternary, discard stack pop */
    {
        long double x = 10.0L, y = 3.0L;
        fails += check((x + y) == 13.0L, "add");
        fails += check((x - y) == 7.0L, "sub");
        fails += check((x * y) == 30.0L, "mul");
        fails += check((20.0L / 4.0L) == 5.0L, "div");
        fails += check((-x) == -10.0L, "neg");
        x += 2.5L; fails += check(x == 12.5L, "add_assign");
        x -= 1.5L; fails += check(x == 11.0L, "sub_assign");
        x *= 2.0L; fails += check(x == 22.0L, "mul_assign");
        x /= 4.0L; fails += check(x == 5.5L, "div_assign");
        fails += check((++x) == 6.5L && x == 6.5L, "pre_inc");
        fails += check((x++) == 6.5L && x == 7.5L, "post_inc");
        fails += check((--x) == 6.5L && x == 6.5L, "pre_dec");
        fails += check((x--) == 6.5L && x == 5.5L, "post_dec");

        /* Stack leak stress: 200 discarded calls/expressions (x87 depth is only 8) */
        int i;
        for (i = 0; i < 200; i++) {
            ret_ld(1.0L, 2.0L);
            (void)(x + 1.0L);
            (1.0L + 2.0L), (x = x);
        }
        fails += check(ret_ld(1.0L, 1.0L) == (1.0L + 0x1p-63L), "post_200_discard_ok");
    }

    /* 4. Special values: -0.0L, +inf, -inf, NaN, subnormal */
    {
        volatile long double pz = 0.0L;
        volatile long double nz = -0.0L;
        volatile long double pinf = 1.0L / pz;
        volatile long double ninf = -1.0L / pz;
        volatile long double nanv = pinf - pinf;
        volatile long double sub = LDBL_TRUE_MIN;
        get10(pz, b0);
        get10(nz, b1);
        fails += check((b0[9] & 0x80) == 0 && (b1[9] & 0x80) == 0x80, "neg_zero_signbit");
        fails += check(pz == nz && !(pz < nz) && !(pz > nz), "neg_zero_cmp");
        fails += check(!(nz ? 1 : 0) && !nz, "neg_zero_falsy");
        fails += check((nanv ? 1 : 0) && !(!nanv), "nan_truthy");
        fails += check(!(nanv < 0.0L) && !(nanv <= 0.0L) && !(nanv > 0.0L) && !(nanv >= 0.0L), "nan_ord_cmp");
        fails += check(!(nanv == nanv) && (nanv != nanv), "nan_eq_ne");
        fails += check(pinf > LDBL_MAX && ninf < -LDBL_MAX && pinf == pinf, "inf_cmp");
        fails += check(sub > 0.0L && (sub + sub) == (2.0L * sub), "subnormal");
    }

    /* 5. Casts i8..i64, u8..u64, float, double */
    {
        volatile long double v1 = -42.9L;
        volatile long double v2 = 9007199254740993.0L; /* 2^53 + 1 */
        volatile uint64_t u64a = 0xffffffffffffffffULL;
        volatile uint64_t u64b = 0x8000000000000123ULL;
        long double ldu_a = (long double)u64a;
        long double ldu_b = (long double)u64b;
        volatile long double big_pos = (long double)(1ULL << 63) + 12345.0L;
        fails += check((long long)v1 == -42LL, "ld_to_i64_trunc");
        fails += check((int)(3.9L) == 3, "ld_to_i32_trunc");
        fails += check((uint64_t)v2 == 9007199254740993ULL, "ld_to_u64_exact_2p53p1");
        fails += check((uint64_t)ldu_a == u64a, "u64max_roundtrip");
        fails += check((uint64_t)ldu_b == u64b, "u64high_roundtrip");
        fails += check((uint64_t)big_pos == ((1ULL << 63) + 12345ULL), "ld_to_u64_ge_2p63");
        fails += check((double)(1.0L + 0x1p-63L) == 1.0, "ld_to_double_rounds");
        fails += check((long double)(0.5f) == 0.5L, "float_to_ld");
    }

    /* 6. Calls, stack align, structs, variadic %Lf */
    {
        long double r = mix_abi(1, 2, 3, 4, 5, 6, 7, 1.5, 2.5,
                                1.0L + 0x1p-58L, 8, 2.0L + 0x1p-58L);
        /* 1..8 sum = 36, 1.5+2.5=4, + 1 + 2 = 43 + 2^-57 (beyond 53-bit double, exact in 64-bit mantissa) */
        fails += check((r - 43.0L) == 0x1p-57L, "mix_abi_stack_align");

        struct S1 s1; s1.x = 1.0L;
        struct S1 s1r = ret_s1(s1);
        fails += check((s1r.x - 1.0L) == 0x1p-62L, "struct_s1_ret");

        struct S2 s2; s2.tag = 'A'; s2.x = 2.0L + 0x1p-58L; s2.k = 5;
        struct S2 s2r = ret_s2(s2);
        fails += check(s2r.tag == 'A' && s2r.k == 15 && (s2r.x - 6.0L) == (3.0L * 0x1p-58L), "struct_s2_ret");

        long double vs = sum_va(0.0L, 4, 1.0L + 0x1p-58L, 10, 2.0L + 0x1p-58L, 20);
        fails += check((vs - 33.0L) == 0x1p-57L, "va_arg_ld");

        long double pval = 1.0L + 0x1p-63L;
        snprintf(sbuf, sizeof(sbuf), "%.21Lf", pval);
        printf("FMT_1_PLUS_2M63=%s\n", sbuf);
        snprintf(sbuf, sizeof(sbuf), "%.20Lf", G_NEG);
        printf("FMT_NEG_03=%s\n", sbuf);
    }

    /* 7. Rounding modes via fesetround */
    {
        volatile long double one = 1.0L;
        volatile long double half_ulp = 0x1p-64L;
        int orig = fegetround();
        fesetround(FE_UPWARD);
        long double up = one + half_ulp;
        fesetround(FE_DOWNWARD);
        long double dn = one + half_ulp;
        fesetround(FE_TOWARDZERO);
        long double neg_tz = (-1.0L) - half_ulp;
        fesetround(FE_DOWNWARD);
        long double neg_dn = (-1.0L) - half_ulp;
        fesetround(orig);
        fails += check(up > one && (up - one) == 0x1p-63L, "round_upward");
        fails += check(dn == one, "round_downward");
        fails += check(neg_tz == -1.0L, "round_towardzero_neg");
        fails += check(neg_dn < -1.0L, "round_downward_neg");
    }

    /* 8. Series beyond 53-bit double precision: sum_{k=1..60} 1/(2^k) + 1.0 + eps */
    {
        long double acc = 1.0L;
        int k;
        for (k = 1; k <= 63; k++) {
            long double term = 1.0L;
            int j;
            for (j = 0; j < k; j++) term *= 0.5L;
            acc += term;
        }
        /* Exact sum = 2.0L - 2^-63 */
        fails += check((2.0L - acc) == 0x1p-63L, "geometric_63_series");
    }

    return fails ? 1 : 0;
}
"""

INTEROP_A_C = r"""
#include <stdarg.h>
#include <stdint.h>

struct S1 { long double x; };
struct S2 { char tag; long double x; int k; };

extern long double peer_fn(int g1, int g2, double d1, long double a, long double b);
extern struct S1 peer_s1(struct S1 in);
extern struct S2 peer_s2(struct S2 in);
extern long double peer_va(long double base, int count, ...);

long double host_fn(int g1, int g2, double d1, long double a, long double b) {
    return (a - b) + (long double)(g1 + g2) + (long double)d1;
}

struct S1 host_s1(struct S1 in) {
    in.x += 0x1p-63L;
    return in;
}

struct S2 host_s2(struct S2 in) {
    in.x *= 2.0L;
    in.k += 100;
    return in;
}

long double host_va(long double base, int count, ...) {
    va_list ap;
    long double acc = base;
    int i;
    va_start(ap, count);
    for (i = 0; i < count; i++) {
        acc += va_arg(ap, long double);
    }
    va_end(ap);
    return acc;
}

int main(void) {
    long double r1 = peer_fn(3, 4, 0.5, 1.0L + 0x1p-58L, 2.0L);
    /* 1 + 2^-58 + 2 + 7 + 0.5 = 10.5 + 2^-58 */
    if ((r1 - 10.5L) != 0x1p-58L) return 2;

    struct S1 s1; s1.x = 1.0L;
    struct S1 r2 = peer_s1(s1);
    if ((r2.x - 1.0L) != 0x1p-62L) return 3;

    struct S2 s2; s2.tag = 'K'; s2.x = 1.0L + 0x1p-58L; s2.k = 9;
    struct S2 r3 = peer_s2(s2);
    if (r3.tag != 'K' || r3.k != 29 || (r3.x - 3.0L) != (3.0L * 0x1p-58L)) return 4;

    long double r4 = peer_va(10.0L, 2, 1.0L + 0x1p-58L, 2.0L + 0x1p-58L);
    if ((r4 - 13.0L) != 0x1p-57L) return 5;

    return 0;
}
"""

INTEROP_B_C = r"""
#include <stdarg.h>

struct S1 { long double x; };
struct S2 { char tag; long double x; int k; };

long double peer_fn(int g1, int g2, double d1, long double a, long double b) {
    return a + b + (long double)(g1 + g2) + (long double)d1;
}

struct S1 peer_s1(struct S1 in) {
    in.x += 0x1p-62L;
    return in;
}

struct S2 peer_s2(struct S2 in) {
    in.x *= 3.0L;
    in.k += 20;
    return in;
}

long double peer_va(long double base, int count, ...) {
    va_list ap;
    long double acc = base;
    int i;
    va_start(ap, count);
    for (i = 0; i < count; i++) {
        acc += va_arg(ap, long double);
    }
    va_end(ap);
    return acc;
}
"""


def run_cmd(cmd, env=None):
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    return subprocess.run(cmd, capture_output=True, text=True, timeout=30, env=merged_env)


def oracle_decimal_check(stdout_text):
    kv = {}
    for line in stdout_text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            kv[k.strip()] = v.strip()
    exact_1_plus = Decimal(1) + (Decimal(1) / (Decimal(2) ** 63))
    expected_prefix = str(exact_1_plus)[:20]
    fmt_val = kv.get("FMT_1_PLUS_2M63", "")
    # 1 + 2^-63 = 1.0000000000000000001084202172... -> %.21Lf = 1.000000000000000000108
    # x87 80-bit extended has explicit integer bit (bit 63 = 0x80 at byte 7): 0100000000000080ff3f
    if kv.get("BITS_1_PLUS_2M63") != "0100000000000080ff3f":
        return False, f"wrong 80-bit pattern: {kv.get('BITS_1_PLUS_2M63')}"
    if not fmt_val.startswith(expected_prefix[:20]):
        return False, f"printf mismatch: got {fmt_val}, expected start {expected_prefix[:20]}"
    return True, kv


def main():
    results = {"gate": "G49", "lanes": {}, "interop": {}, "oracle": {}, "checks_passed": 0, "checks_total": 0}
    with tempfile.TemporaryDirectory() as td:
        tmp = pathlib.Path(td)
        main_c = tmp / "unit.c"
        main_c.write_text(UNIT_MAIN_C)
        a_c = tmp / "a.c"
        a_c.write_text(INTEROP_A_C)
        b_c = tmp / "b.c"
        b_c.write_text(INTEROP_B_C)

        # Single-TU reference lanes
        lanes = [
            ("gcc", ["gcc", "-O0", str(main_c), "-o", str(tmp / "u_gcc"), "-lm"], None),
            ("clang", ["clang", "-O0", str(main_c), "-o", str(tmp / "u_clang"), "-lm"], None),
            ("zcc_stage1", [str(ZCC), str(main_c), "-o", str(tmp / "u_zcc1"), "-lm"], None),
            ("zcc_stage1_inmem_c", None, {"ZCC_USE_IN_MEM_ASM": "1"}),
        ]
        if ZCC2.exists():
            lanes.append(("zcc_stage2", [str(ZCC2), str(main_c), "-o", str(tmp / "u_zcc2"), "-lm"], None))

        gcc_stdout = None
        for name, cmd, env in lanes:
            results["checks_total"] += 1
            if name == "zcc_stage1_inmem_c":
                obj = tmp / "u_inmem.o"
                exe = tmp / "u_inmem"
                r1 = run_cmd([str(ZCC), "-c", str(main_c), "-o", str(obj)], env=env)
                if r1.returncode != 0:
                    results["lanes"][name] = {"status": "FAIL", "stage": "compile", "stderr": r1.stderr}
                    continue
                r2 = run_cmd(["gcc", str(obj), "-o", str(exe), "-lm"])
                if r2.returncode != 0:
                    results["lanes"][name] = {"status": "FAIL", "stage": "link", "stderr": r2.stderr}
                    continue
                r3 = run_cmd([str(exe)])
                ok_or, detail = oracle_decimal_check(r3.stdout)
                passed = (r3.returncode == 0 and ok_or)
                results["lanes"][name] = {"status": "PASS" if passed else "FAIL", "rc": r3.returncode, "oracle": detail, "stderr": r3.stderr}
                if passed:
                    results["checks_passed"] += 1
                continue

            rc = run_cmd(cmd, env=env)
            if rc.returncode != 0:
                results["lanes"][name] = {"status": "FAIL", "stage": "compile", "stderr": rc.stderr}
                continue
            exe = cmd[cmd.index("-o") + 1]
            rr = run_cmd([exe])
            ok_or, detail = oracle_decimal_check(rr.stdout)
            if name == "gcc":
                gcc_stdout = rr.stdout
            passed = (rr.returncode == 0 and ok_or and (gcc_stdout is None or rr.stdout == gcc_stdout))
            results["lanes"][name] = {"status": "PASS" if passed else "FAIL", "rc": rr.returncode, "oracle": detail, "stderr": rr.stderr}
            if passed:
                results["checks_passed"] += 1

        # Bidirectional 2-TU interop: ZCC <-> GCC and ZCC <-> Clang
        interop_pairs = [
            ("zcc_calls_gcc", [str(ZCC), "-c", str(a_c), "-o", str(tmp / "az.o")], ["gcc", "-c", str(b_c), "-o", str(tmp / "bg.o")], str(tmp / "az.o"), str(tmp / "bg.o")),
            ("gcc_calls_zcc", ["gcc", "-c", str(a_c), "-o", str(tmp / "ag.o")], [str(ZCC), "-c", str(b_c), "-o", str(tmp / "bz.o")], str(tmp / "ag.o"), str(tmp / "bz.o")),
            ("zcc_calls_clang", [str(ZCC), "-c", str(a_c), "-o", str(tmp / "az2.o")], ["clang", "-c", str(b_c), "-o", str(tmp / "bc.o")], str(tmp / "az2.o"), str(tmp / "bc.o")),
            ("clang_calls_zcc", ["clang", "-c", str(a_c), "-o", str(tmp / "ac.o")], [str(ZCC), "-c", str(b_c), "-o", str(tmp / "bz2.o")], str(tmp / "ac.o"), str(tmp / "bz2.o")),
        ]
        for pname, c1, c2, o1, o2 in interop_pairs:
            results["checks_total"] += 1
            r1 = run_cmd(c1)
            r2 = run_cmd(c2)
            exe = tmp / f"interop_{pname}"
            rl = run_cmd(["gcc", o1, o2, "-o", str(exe), "-lm"]) if (r1.returncode == 0 and r2.returncode == 0) else None
            rr = run_cmd([str(exe)]) if (rl and rl.returncode == 0) else None
            ok = (rr is not None and rr.returncode == 0)
            results["interop"][pname] = {
                "status": "PASS" if ok else "FAIL",
                "c1_rc": r1.returncode,
                "c2_rc": r2.returncode,
                "link_rc": rl.returncode if rl else -1,
                "run_rc": rr.returncode if rr else -1,
                "stderr": (r1.stderr + r2.stderr + (rl.stderr if rl else "") + (rr.stderr if rr else ""))[:400],
            }
            if ok:
                results["checks_passed"] += 1

    results["oracle"] = {
        "decimal_precision_digits": 120,
        "expected_1_plus_2m63_80bit_hex": "0100000000000080ff3f",
        "expected_1_plus_2m63_decimal_prefix": str(Decimal(1) + (Decimal(1) / (Decimal(2) ** 63)))[:25],
    }
    results["verdict"] = "PASS" if (results["checks_passed"] == results["checks_total"] and results["checks_total"] > 0) else "FAIL"
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results, indent=2))
    return 0 if results["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
