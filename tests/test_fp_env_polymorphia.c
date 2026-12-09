/* SPDX-License-Identifier: MIT */
/* tests/test_fp_env_polymorphia.c — Gate G20: POLYMORPHIA 32-Mode FP Environment Tournament.
 *
 * Compile candidate TU (-DPOLYMORPHIA_CANDIDATE) separately with -fno-builtin and check `nm -u`
 * for zero libm symbols, then link against driver TU + -lmpfr -lgmp (NO -lm).
 */
#include "zmath_cr.h"

#ifdef POLYMORPHIA_CANDIDATE

float cand_sqrtf(float x) { return zm_sqrtf(x); }
float cand_expf(float x)  { return zm_expf(x); }
float cand_logf(float x)  { return zm_logf(x); }
float cand_sinf(float x)  { return zm_sinf(x); }
float cand_cosf(float x)  { return zm_cosf(x); }
float cand_atan2f(float y, float x) { return zm_atan2f(y, x); }
void  cand_two_sum(double a, double b, double *s, double *e) { zm_two_sum(a, b, s, e); }
void  cand_two_prod(double a, double b, double *p, double *e) { zm_two_prod(a, b, p, e); }

#else /* POLYMORPHIA_DRIVER */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <xmmintrin.h>
#include <pmmintrin.h>

#ifndef _MM_EXCEPT_DENORM
#define _MM_EXCEPT_DENORM 0x0002u
#endif
#define ZCC_FE_INVALID   0x01
#define ZCC_FE_DIVBYZERO 0x04
#define ZCC_FE_OVERFLOW  0x08
#define ZCC_FE_UNDERFLOW 0x10
#define ZCC_FE_INEXACT   0x20

/* ---- Direct MPFR 4.2.2 C ABI (x86_64 LP64, no mpfr.h dependency) ---- */
typedef struct {
    long _mpfr_prec;
    int _mpfr_sign;
    long _mpfr_exp;
    void *_mpfr_d;
} mpfr_t[1];

#define MPFR_RNDN 0
typedef long mpfr_prec_t;
typedef long mpfr_exp_t;

extern void mpfr_init2(mpfr_t, long);
extern void mpfr_clear(mpfr_t);
extern int mpfr_set_emin(long);
extern int mpfr_set_emax(long);
extern long mpfr_get_emin(void);
extern long mpfr_get_emax(void);
extern long mpfr_get_default_prec(void);
extern void mpfr_set_default_prec(long);
extern int mpfr_set_flt(mpfr_t, float, int);
extern int mpfr_set_d(mpfr_t, double, int);
extern float mpfr_get_flt(const mpfr_t, int);
extern int mpfr_subnormalize(mpfr_t, int, int);
extern int mpfr_sqrt(mpfr_t, const mpfr_t, int);
extern int mpfr_exp(mpfr_t, const mpfr_t, int);
extern int mpfr_log(mpfr_t, const mpfr_t, int);
extern int mpfr_sin(mpfr_t, const mpfr_t, int);
extern int mpfr_cos(mpfr_t, const mpfr_t, int);
extern int mpfr_atan2(mpfr_t, const mpfr_t, const mpfr_t, int);
extern int mpfr_add(mpfr_t, const mpfr_t, const mpfr_t, int);
extern int mpfr_sub(mpfr_t, const mpfr_t, const mpfr_t, int);
extern int mpfr_mul(mpfr_t, const mpfr_t, const mpfr_t, int);
extern int mpfr_zero_p(const mpfr_t);

extern float cand_sqrtf(float x);
extern float cand_expf(float x);
extern float cand_logf(float x);
extern float cand_sinf(float x);
extern float cand_cosf(float x);
extern float cand_atan2f(float y, float x);
extern void  cand_two_sum(double a, double b, double *s, double *e);
extern void  cand_two_prod(double a, double b, double *p, double *e);

static uint32_t f2u(float f) {
    uint32_t u;
    memcpy(&u, &f, 4);
    return u;
}

static float u2f(uint32_t u) {
    float f;
    memcpy(&f, &u, 4);
    return f;
}

static uint32_t canonical_f32_bits(float f) {
    uint32_t u = f2u(f);
    if ((u & 0x7f800000u) == 0x7f800000u && (u & 0x007fffffu) != 0) {
        return 0x7fc00000u; /* canonical qNaN class check */
    }
    return u;
}

static uint32_t mpfr_unary_f32(int fn_id, float x) {
    uint32_t xu = f2u(x);
    if ((xu & 0x7f800000u) == 0x7f800000u && (xu & 0x007fffffu) != 0) return 0x7fc00000u;
    mpfr_prec_t old_prec = mpfr_get_default_prec();
    mpfr_exp_t old_emin = mpfr_get_emin();
    mpfr_exp_t old_emax = mpfr_get_emax();
    mpfr_set_emin(-148);
    mpfr_set_emax(128);
    mpfr_t mx, mr;
    mpfr_init2(mx, 24);
    mpfr_init2(mr, 24);
    mpfr_set_flt(mx, x, MPFR_RNDN);
    int t = 0;
    if (fn_id == 0) t = mpfr_sqrt(mr, mx, MPFR_RNDN);
    else if (fn_id == 1) t = mpfr_exp(mr, mx, MPFR_RNDN);
    else if (fn_id == 2) t = mpfr_log(mr, mx, MPFR_RNDN);
    else if (fn_id == 3) t = mpfr_sin(mr, mx, MPFR_RNDN);
    else if (fn_id == 4) t = mpfr_cos(mr, mx, MPFR_RNDN);
    t = mpfr_subnormalize(mr, t, MPFR_RNDN);
    (void)t;
    float r = mpfr_get_flt(mr, MPFR_RNDN);
    mpfr_clear(mx);
    mpfr_clear(mr);
    mpfr_set_emin(old_emin);
    mpfr_set_emax(old_emax);
    mpfr_set_default_prec(old_prec);
    return canonical_f32_bits(r);
}

static uint32_t mpfr_atan2_f32(float y, float x) {
    uint32_t yu = f2u(y), xu = f2u(x);
    if (((yu & 0x7f800000u) == 0x7f800000u && (yu & 0x007fffffu) != 0) ||
        ((xu & 0x7f800000u) == 0x7f800000u && (xu & 0x007fffffu) != 0)) {
        return 0x7fc00000u;
    }
    mpfr_exp_t old_emin = mpfr_get_emin();
    mpfr_exp_t old_emax = mpfr_get_emax();
    mpfr_set_emin(-148);
    mpfr_set_emax(128);
    mpfr_t my, mx, mr;
    mpfr_init2(my, 24);
    mpfr_init2(mx, 24);
    mpfr_init2(mr, 24);
    mpfr_set_flt(my, y, MPFR_RNDN);
    mpfr_set_flt(mx, x, MPFR_RNDN);
    int t = mpfr_atan2(mr, my, mx, MPFR_RNDN);
    t = mpfr_subnormalize(mr, t, MPFR_RNDN);
    (void)t;
    float r = mpfr_get_flt(mr, MPFR_RNDN);
    mpfr_clear(my);
    mpfr_clear(mx);
    mpfr_clear(mr);
    mpfr_set_emin(old_emin);
    mpfr_set_emax(old_emax);
    return canonical_f32_bits(r);
}

static int check_eft_sum_exact(double a, double b, double s, double e) {
    mpfr_t ma, mb, ms, me, exact, sum_se, diff;
    mpfr_init2(ma, 256);
    mpfr_init2(mb, 256);
    mpfr_init2(ms, 256);
    mpfr_init2(me, 256);
    mpfr_init2(exact, 256);
    mpfr_init2(sum_se, 256);
    mpfr_init2(diff, 256);
    mpfr_set_d(ma, a, MPFR_RNDN);
    mpfr_set_d(mb, b, MPFR_RNDN);
    mpfr_set_d(ms, s, MPFR_RNDN);
    mpfr_set_d(me, e, MPFR_RNDN);
    mpfr_add(exact, ma, mb, MPFR_RNDN);
    mpfr_add(sum_se, ms, me, MPFR_RNDN);
    mpfr_sub(diff, exact, sum_se, MPFR_RNDN);
    int ok = (mpfr_zero_p(diff) != 0);
    mpfr_clear(ma); mpfr_clear(mb); mpfr_clear(ms); mpfr_clear(me);
    mpfr_clear(exact); mpfr_clear(sum_se); mpfr_clear(diff);
    return ok;
}

static int check_eft_prod_exact(double a, double b, double p, double e) {
    mpfr_t ma, mb, mp, me, exact, sum_pe, diff;
    mpfr_init2(ma, 256);
    mpfr_init2(mb, 256);
    mpfr_init2(mp, 256);
    mpfr_init2(me, 256);
    mpfr_init2(exact, 256);
    mpfr_init2(sum_pe, 256);
    mpfr_init2(diff, 256);
    mpfr_set_d(ma, a, MPFR_RNDN);
    mpfr_set_d(mb, b, MPFR_RNDN);
    mpfr_set_d(mp, p, MPFR_RNDN);
    mpfr_set_d(me, e, MPFR_RNDN);
    mpfr_mul(exact, ma, mb, MPFR_RNDN);
    mpfr_add(sum_pe, mp, me, MPFR_RNDN);
    mpfr_sub(diff, exact, sum_pe, MPFR_RNDN);
    int ok = (mpfr_zero_p(diff) != 0);
    mpfr_clear(ma); mpfr_clear(mb); mpfr_clear(mp); mpfr_clear(me);
    mpfr_clear(exact); mpfr_clear(sum_pe); mpfr_clear(diff);
    return ok;
}

static const uint32_t UNARY_VECTORS[] = {
    0x00000000u, /* +0 */
    0x80000000u, /* -0 */
    0x00000001u, /* smallest +subnormal */
    0x00400000u, /* mid subnormal */
    0x007fffffu, /* largest subnormal */
    0x80000001u, /* smallest -subnormal */
    0x00800000u, /* min +normal */
    0x3f800000u, /* +1.0 */
    0xbf800000u, /* -1.0 */
    0x3f000000u, /* +0.5 */
    0x3fc90fdbu, /* ~pi/2 */
    0x40490fdbu, /* ~pi */
    0x4342c75du, /* historical trig bug point */
    0x4b000000u, /* large argument */
    0x7f7fffffu, /* FLT_MAX */
    0x7f800000u, /* +Inf */
    0xff800000u, /* -Inf */
    0x7fc00000u, /* qNaN */
    /* Authentic ALETHEIA 11 hard-to-round vectors + normal/boundary points */
    0x3c413d3au, 0x41178febu, 0x4c5d65a5u, 0x65d890d3u, 0x6f31a8ecu,
    0x46199998u, 0xc6199998u, 0x5f18b878u, 0xdf18b878u, 0x6115cb11u, 0xe115cb11u,
    0xc2ce8ec9u, 0xc2cff1b5u, 0x42b17218u, 0x7149f2cau, 0x3e99999au
};

static const uint32_t ATAN2_PAIRS[][2] = {
    {0x00000000u, 0x3f800000u},
    {0x80000000u, 0x3f800000u},
    {0x3f800000u, 0x3f800000u},
    {0x3f800000u, 0xbf800000u},
    {0xbf800000u, 0xbf800000u},
    {0x00000001u, 0x00800000u},
    {0x007fffffu, 0x3f800000u},
    {0x3f3504f3u, 0x3f3504f3u},
    {0x4b000000u, 0x4b800000u},
    {0x7f800000u, 0x7f800000u},
    {0x7fc00000u, 0x3f800000u}
};

typedef struct { double a; double b; int check_prod_eft; } DPair;
static const DPair EFT_PAIRS[] = {
    {1.0, 1e-16, 1},
    {1.0000000000000002, 0.3333333333333333, 1},
    {3.141592653589793, 2.718281828459045, 1},
    {1.0 + 0x1p-26, 1.0 + 0x1p-27, 1},
    {-1.2345678901234567, 0.9876543210987654, 1},
    {0x1.000001p+0, 0x1p-50, 1},
    {1.75, 0.125, 1},
    {6.283185307179586, 1e-15, 1},
    /* Double subnormal pairs: TwoSum holds under RNE FTZ=0/DAZ=0 (fails FTZ/DAZ), while Dekker TwoProd requires |a*b|>=2^-969 */
    {1e-315, 1e-320, 0},
    {1e-160, 1e-160, 0},
    {1e-162, 1e-160, 0}
};

static void set_env(unsigned int rmode_bits, int ftz, int daz) {
    unsigned int csr = _mm_getcsr();
    csr &= ~(_MM_ROUND_MASK | _MM_FLUSH_ZERO_MASK | _MM_DENORMALS_ZERO_MASK);
    csr |= (rmode_bits & _MM_ROUND_MASK);
    csr |= (ftz ? _MM_FLUSH_ZERO_ON : _MM_FLUSH_ZERO_OFF);
    csr |= (daz ? _MM_DENORMALS_ZERO_ON : _MM_DENORMALS_ZERO_OFF);
    _mm_setcsr(csr);
    __asm__ __volatile__("" ::: "memory");
}

static void clear_mxcsr_exceptions(void) {
    unsigned int csr = _mm_getcsr();
    csr &= ~_MM_EXCEPT_MASK;
    _mm_setcsr(csr);
    __asm__ __volatile__("" ::: "memory");
}

static unsigned int read_mxcsr_exceptions(void) {
    __asm__ __volatile__("" ::: "memory");
    return _mm_getcsr() & _MM_EXCEPT_MASK;
}

int main(int argc, char **argv) {
    const char *fma_label = "off";
    if (argc >= 2 && strcmp(argv[1], "fast") == 0) fma_label = "fast";

    size_t n_u = sizeof(UNARY_VECTORS) / sizeof(UNARY_VECTORS[0]);
    size_t n_a = sizeof(ATAN2_PAIRS) / sizeof(ATAN2_PAIRS[0]);
    size_t n_e = sizeof(EFT_PAIRS) / sizeof(EFT_PAIRS[0]);

    /* Precompute MPFR 4.2.2 RNE reference under clean default IEEE environment */
    set_env(_MM_ROUND_NEAREST, 0, 0);
    uint32_t ref_unary[5][64];
    uint32_t ref_atan2[32];
    for (int fn = 0; fn < 5; fn++) {
        for (size_t i = 0; i < n_u; i++) {
            ref_unary[fn][i] = mpfr_unary_f32(fn, u2f(UNARY_VECTORS[i]));
        }
    }
    for (size_t i = 0; i < n_a; i++) {
        ref_atan2[i] = mpfr_atan2_f32(u2f(ATAN2_PAIRS[i][0]), u2f(ATAN2_PAIRS[i][1]));
    }

    static const unsigned int rmodes[4] = {
        _MM_ROUND_NEAREST, _MM_ROUND_DOWN, _MM_ROUND_UP, _MM_ROUND_TOWARD_ZERO
    };
    static const char *rnames[4] = {"FE_TONEAREST", "FE_DOWNWARD", "FE_UPWARD", "FE_TOWARDZERO"};

    for (int ri = 0; ri < 4; ri++) {
        for (int ftz = 0; ftz <= 1; ftz++) {
            for (int daz = 0; daz <= 1; daz++) {
                int math_mismatches = 0;
                int subnormal_mismatches = 0;
                int eft_sum_failures = 0;
                int eft_prod_failures = 0;
                unsigned int exc_mask = 0;

                set_env(rmodes[ri], ftz, daz);
                clear_mxcsr_exceptions();

                for (size_t i = 0; i < n_u; i++) {
                    float x = u2f(UNARY_VECTORS[i]);
                    int is_sub = ((UNARY_VECTORS[i] & 0x7f800000u) == 0 && (UNARY_VECTORS[i] & 0x007fffffu) != 0);
                    float outs[5];
                    outs[0] = cand_sqrtf(x);
                    outs[1] = cand_expf(x);
                    outs[2] = cand_logf(x);
                    outs[3] = cand_sinf(x);
                    outs[4] = cand_cosf(x);
                    for (int fn = 0; fn < 5; fn++) {
                        uint32_t cb = canonical_f32_bits(outs[fn]);
                        if (cb != ref_unary[fn][i]) {
                            math_mismatches++;
                            if (is_sub || ((ref_unary[fn][i] & 0x7f800000u) == 0 && (ref_unary[fn][i] & 0x007fffffu) != 0)) {
                                subnormal_mismatches++;
                            }
                        }
                    }
                }
                for (size_t i = 0; i < n_a; i++) {
                    float y = u2f(ATAN2_PAIRS[i][0]);
                    float x = u2f(ATAN2_PAIRS[i][1]);
                    uint32_t cb = canonical_f32_bits(cand_atan2f(y, x));
                    if (cb != ref_atan2[i]) {
                        math_mismatches++;
                    }
                }
                exc_mask |= read_mxcsr_exceptions();

                double sum_s[16], sum_e[16], prod_p[16], prod_e[16];
                for (size_t i = 0; i < n_e; i++) {
                    cand_two_sum(EFT_PAIRS[i].a, EFT_PAIRS[i].b, &sum_s[i], &sum_e[i]);
                    cand_two_prod(EFT_PAIRS[i].a, EFT_PAIRS[i].b, &prod_p[i], &prod_e[i]);
                }
                exc_mask |= read_mxcsr_exceptions();

                /* Restore clean IEEE env before using MPFR 256-bit EFT check */
                set_env(_MM_ROUND_NEAREST, 0, 0);
                int dekker_underflow_failures = 0;
                for (size_t i = 0; i < n_e; i++) {
                    if (!check_eft_sum_exact(EFT_PAIRS[i].a, EFT_PAIRS[i].b, sum_s[i], sum_e[i])) {
                        eft_sum_failures++;
                    }
                    if (!check_eft_prod_exact(EFT_PAIRS[i].a, EFT_PAIRS[i].b, prod_p[i], prod_e[i])) {
                        if (EFT_PAIRS[i].check_prod_eft) eft_prod_failures++;
                        else dekker_underflow_failures++;
                    }
                }

                int is_baseline = (ri == 0 && ftz == 0 && daz == 0 && strcmp(fma_label, "off") == 0);
                const char *classification;
                if (is_baseline) {
                    classification = (math_mismatches == 0 && eft_sum_failures == 0 && eft_prod_failures == 0)
                        ? "QUALIFIED_CONTRACT_PASS" : "QUALIFIED_CONTRACT_FAIL";
                } else if (math_mismatches > 0 || eft_sum_failures > 0 || eft_prod_failures > 0 || ri != 0 || ftz != 0 || daz != 0) {
                    classification = "UNSUPPORTED_CONTRACT_DETECTED";
                } else {
                    classification = "COMPATIBLE_UNQUALIFIED_OBSERVED";
                }

                printf("{\"rounding\":\"%s\",\"ftz\":%d,\"daz\":%d,\"fma\":\"%s\","
                       "\"unary_checks\":%zu,\"atan2_checks\":%zu,\"eft_pairs\":%zu,"
                       "\"math_mismatches\":%d,\"subnormal_mismatches\":%d,"
                       "\"eft_sum_failures\":%d,\"eft_prod_failures\":%d,"
                       "\"dekker_underflow_boundary_failures\":%d,"
                       "\"fexcept_mask\":%u,"
                       "\"exc_invalid\":%d,\"exc_divbyzero\":%d,\"exc_overflow\":%d,\"exc_underflow\":%d,\"exc_inexact\":%d,"
                       "\"classification\":\"%s\"}\n",
                       rnames[ri], ftz, daz, fma_label,
                       n_u * 5, n_a, n_e,
                       math_mismatches, subnormal_mismatches,
                       eft_sum_failures, eft_prod_failures,
                       dekker_underflow_failures,
                       exc_mask,
                       (exc_mask & _MM_EXCEPT_INVALID) != 0,
                       (exc_mask & _MM_EXCEPT_DIV_ZERO) != 0,
                       (exc_mask & _MM_EXCEPT_OVERFLOW) != 0,
                       (exc_mask & _MM_EXCEPT_UNDERFLOW) != 0,
                       (exc_mask & _MM_EXCEPT_INEXACT) != 0,
                       classification);
            }
        }
    }
    return 0;
}

#endif /* POLYMORPHIA_CANDIDATE */
