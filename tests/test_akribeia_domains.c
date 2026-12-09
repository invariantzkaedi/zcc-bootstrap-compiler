/* SPDX-License-Identifier: MIT */
/* tests/test_akribeia_domains.c — Gate G29 (AKRIBEIA) 256-bit MPFR 4.2.2
 * Domain & Boundary Qualification Oracle (linked against libmpfr.so.6, ZERO -lm).
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../include/zmath_cr_contract.h"

/* Direct LP64 ABI layout for GNU MPFR 4.2.2 */
typedef struct {
    long _mpfr_prec;
    int _mpfr_sign;
    long _mpfr_exp;
    void *_mpfr_d;
} mpfr_struct;
typedef mpfr_struct mpfr_t[1];
typedef const mpfr_struct *mpfr_srcptr;
typedef mpfr_struct *mpfr_ptr;

#define MPFR_RNDN 0
#define MPFR_RNDU 2
#define MPFR_RNDD 3
#define F32_EMIN (-148L)
#define F32_EMAX 128L
#define HIGH_PREC 256L

extern void mpfr_init2(mpfr_ptr x, long prec);
extern void mpfr_clear(mpfr_ptr x);
extern int mpfr_set_emin(long exp);
extern int mpfr_set_emax(long exp);
extern long mpfr_get_emin(void);
extern long mpfr_get_emax(void);
extern int mpfr_set_flt(mpfr_ptr rop, float op, int rnd);
extern int mpfr_set_d(mpfr_ptr rop, double op, int rnd);
extern float mpfr_get_flt(mpfr_srcptr op, int rnd);
extern double mpfr_get_d(mpfr_srcptr op, int rnd);
extern int mpfr_subnormalize(mpfr_ptr x, int t, int rnd);
extern int mpfr_sqrt(mpfr_ptr rop, mpfr_srcptr op, int rnd);
extern int mpfr_exp(mpfr_ptr rop, mpfr_srcptr op, int rnd);
extern int mpfr_log(mpfr_ptr rop, mpfr_srcptr op, int rnd);
extern int mpfr_sin(mpfr_ptr rop, mpfr_srcptr op, int rnd);
extern int mpfr_cos(mpfr_ptr rop, mpfr_srcptr op, int rnd);
extern int mpfr_atan2(mpfr_ptr rop, mpfr_srcptr y, mpfr_srcptr x, int rnd);
extern int mpfr_add(mpfr_ptr rop, mpfr_srcptr op1, mpfr_srcptr op2, int rnd);
extern int mpfr_sub(mpfr_ptr rop, mpfr_srcptr op1, mpfr_srcptr op2, int rnd);
extern int mpfr_mul(mpfr_ptr rop, mpfr_srcptr op1, mpfr_srcptr op2, int rnd);
extern int mpfr_cmp(mpfr_srcptr op1, mpfr_srcptr op2);
extern int mpfr_set(mpfr_ptr rop, mpfr_srcptr op, int rnd);
extern const char *mpfr_get_version(void);

typedef float (*zm_unary_fn)(float);

static zm_u32 f2u(float x) { return zm_f2u(x); }
static float u2f(zm_u32 u) { return zm_u2f(u); }

static int bits_eq_f32(zm_u32 a, zm_u32 b) {
    int a_nan = ((a & 0x7f800000u) == 0x7f800000u) && ((a & 0x007fffffu) != 0u);
    int b_nan = ((b & 0x7f800000u) == 0x7f800000u) && ((b & 0x007fffffu) != 0u);
    if (a_nan && b_nan) return 1;
    return a == b;
}

typedef int (*mpfr_u1_fn)(mpfr_ptr, mpfr_srcptr, int);

/* High-precision 256-bit + exact binary32 RNDN subnormalized oracle,
 * plus independent directional RNDD / RNDU monotonicity sandwich check.
 */
static float mpfr_256_to_f32_rne(mpfr_u1_fn fn, float x, int *bracket_ok) {
    long def_emin = mpfr_get_emin();
    long def_emax = mpfr_get_emax();
    mpfr_t mx24, y_rne, y_dn, y_up, mx256, hi256, m_dn256, m_up256;
    int t_rne, t_dn, t_up, finite_x;
    float out, f_dn, f_up;
    zm_u32 u_out, u_dn, u_up;

    mpfr_set_emin(F32_EMIN);
    mpfr_set_emax(F32_EMAX);
    mpfr_init2(mx24, 24L);
    mpfr_init2(y_rne, 24L);
    mpfr_init2(y_dn, 24L);
    mpfr_init2(y_up, 24L);

    mpfr_set_flt(mx24, x, MPFR_RNDN);
    t_rne = fn(y_rne, mx24, MPFR_RNDN);
    mpfr_subnormalize(y_rne, t_rne, MPFR_RNDN);
    out = mpfr_get_flt(y_rne, MPFR_RNDN);

    t_dn = fn(y_dn, mx24, MPFR_RNDD);
    mpfr_subnormalize(y_dn, t_dn, MPFR_RNDD);
    f_dn = mpfr_get_flt(y_dn, MPFR_RNDD);

    t_up = fn(y_up, mx24, MPFR_RNDU);
    mpfr_subnormalize(y_up, t_up, MPFR_RNDU);
    f_up = mpfr_get_flt(y_up, MPFR_RNDU);

    mpfr_clear(mx24);
    mpfr_clear(y_rne);
    mpfr_clear(y_dn);
    mpfr_clear(y_up);
    mpfr_set_emin(def_emin);
    mpfr_set_emax(def_emax);

    u_out = f2u(out);
    u_dn = f2u(f_dn);
    u_up = f2u(f_up);
    *bracket_ok = (bits_eq_f32(u_out, u_dn) || bits_eq_f32(u_out, u_up)) ? 1 : 0;

    finite_x = ((f2u(x) & 0x7f800000u) != 0x7f800000u);
    if (*bracket_ok && finite_x && ((u_dn & 0x7f800000u) != 0x7f800000u) && ((u_up & 0x7f800000u) != 0x7f800000u)) {
        mpfr_init2(mx256, HIGH_PREC);
        mpfr_init2(hi256, HIGH_PREC);
        mpfr_init2(m_dn256, HIGH_PREC);
        mpfr_init2(m_up256, HIGH_PREC);
        mpfr_set_flt(mx256, x, MPFR_RNDN);
        fn(hi256, mx256, MPFR_RNDN);
        if ((u_out & 0x7f800000u) != 0x7f800000u) {
            mpfr_set_flt(m_dn256, f_dn, MPFR_RNDN);
            mpfr_set_flt(m_up256, f_up, MPFR_RNDN);
            if (!(mpfr_cmp(m_dn256, hi256) <= 0 && mpfr_cmp(hi256, m_up256) <= 0)) {
                *bracket_ok = 0;
            }
        }
        mpfr_clear(mx256);
        mpfr_clear(hi256);
        mpfr_clear(m_dn256);
        mpfr_clear(m_up256);
    }
    return out;
}

static float mpfr_256_atan2_to_f32_rne(float y, float x) {
    long def_emin = mpfr_get_emin();
    long def_emax = mpfr_get_emax();
    mpfr_t my24, mx24, res24;
    int t24;
    float out;

    mpfr_set_emin(F32_EMIN);
    mpfr_set_emax(F32_EMAX);
    mpfr_init2(my24, 24L);
    mpfr_init2(mx24, 24L);
    mpfr_init2(res24, 24L);

    mpfr_set_flt(my24, y, MPFR_RNDN);
    mpfr_set_flt(mx24, x, MPFR_RNDN);
    t24 = mpfr_atan2(res24, my24, mx24, MPFR_RNDN);
    mpfr_subnormalize(res24, t24, MPFR_RNDN);
    out = mpfr_get_flt(res24, MPFR_RNDN);

    mpfr_clear(my24);
    mpfr_clear(mx24);
    mpfr_clear(res24);
    mpfr_set_emin(def_emin);
    mpfr_set_emax(def_emax);
    return out;
}

static zm_u32 lcg(zm_u32 *st) {
    *st = (*st) * 1664525u + 1013904223u;
    return *st;
}

int main(int argc, char **argv) {
    int nc_domain = 0;
    if (argc > 1 && strcmp(argv[1], "--nc-domain") == 0) {
        nc_domain = 1;
    }

    if (zm_fp_env_check((zm_u32 *)0) != ZM_CONTRACT_OK) {
        fprintf(stderr, "BAD_MXCSR\n");
        return 2;
    }

    long sqrt_checked = 0, exp_checked = 0, log_checked = 0, sin_checked = 0, cos_checked = 0, atan2_checked = 0, eft_checked = 0;
    long mismatches = 0, bracket_fail = 0;
    zm_u32 seed = 0x5A4B4145u;

    /* 1. Special & Subnormal + Normal Sweep per unary function */
    static const zm_u32 specials[] = {
        0x00000000u, 0x80000000u, 0x00000001u, 0x80000001u,
        0x007fffffu, 0x807fffffu, 0x00800000u, 0x80800000u,
        0x39800000u, 0xb9800000u, 0x39ffffffu, 0x3f7fffffu,
        0x3f800000u, 0x3f800001u, 0x42b17217u, 0x42b17218u,
        0x42b17219u, 0xc2cff1b4u, 0xc2cff1b5u, 0xc2cff1b6u,
        0x43000000u, 0x43000001u, 0x4342c75du, 0x7f7ffffeu,
        0x7f7fffffu, 0xff7fffffu, 0x7f800000u, 0xff800000u,
        0x7fc00000u, 0xffc00001u
    };
    int n_spec = (int)(sizeof(specials) / sizeof(specials[0]));

    for (int i = 0; i < n_spec; i++) {
        zm_u32 u = specials[i];
        float x = u2f(u);
        int bok = 1;
        zm_u32 r_ref, r_cand;

        r_ref = f2u(mpfr_256_to_f32_rne(mpfr_sqrt, x, &bok));
        r_cand = f2u(zm_sqrtf(x));
        if (!bits_eq_f32(r_ref, r_cand)) mismatches++;
        if (!bok) bracket_fail++;
        sqrt_checked++;

        r_ref = f2u(mpfr_256_to_f32_rne(mpfr_exp, x, &bok));
        r_cand = f2u(zm_expf(x));
        if (!bits_eq_f32(r_ref, r_cand)) mismatches++;
        if (!bok) bracket_fail++;
        exp_checked++;

        r_ref = f2u(mpfr_256_to_f32_rne(mpfr_log, x, &bok));
        r_cand = f2u(zm_logf(x));
        if (!bits_eq_f32(r_ref, r_cand)) mismatches++;
        if (!bok) bracket_fail++;
        log_checked++;

        r_ref = f2u(mpfr_256_to_f32_rne(mpfr_sin, x, &bok));
        r_cand = f2u(zm_sinf(x));
        if (!bits_eq_f32(r_ref, r_cand)) mismatches++;
        if (!bok) bracket_fail++;
        sin_checked++;

        r_ref = f2u(mpfr_256_to_f32_rne(mpfr_cos, x, &bok));
        r_cand = f2u(zm_cosf(x));
        if (!bits_eq_f32(r_ref, r_cand)) mismatches++;
        if (!bok) bracket_fail++;
        cos_checked++;
    }

    /* 2. Straddling expf overflow (0x42b17000..0x42b17400) & underflow (0xc2cfef00..0xc2cff400) & subnormal (0xc2aea800..0xc2aeac00) */
    for (zm_u32 u = 0x42b16e00u; u <= 0x42b17600u; u++) {
        int bok = 1;
        float x = u2f(u);
        if (!bits_eq_f32(f2u(mpfr_256_to_f32_rne(mpfr_exp, x, &bok)), f2u(zm_expf(x)))) mismatches++;
        if (!bok) bracket_fail++;
        exp_checked++;
    }
    for (zm_u32 u = 0xc2cfee00u; u <= 0xc2cff500u; u++) {
        int bok = 1;
        float x = u2f(u);
        if (!bits_eq_f32(f2u(mpfr_256_to_f32_rne(mpfr_exp, x, &bok)), f2u(zm_expf(x)))) mismatches++;
        if (!bok) bracket_fail++;
        exp_checked++;
    }
    for (zm_u32 u = 0xc2aea800u; u <= 0xc2aeac00u; u++) {
        int bok = 1;
        float x = u2f(u);
        if (!bits_eq_f32(f2u(mpfr_256_to_f32_rne(mpfr_exp, x, &bok)), f2u(zm_expf(x)))) mismatches++;
        if (!bok) bracket_fail++;
        exp_checked++;
    }

    /* 3. Linear subnormal/small trig regime (|x| <= 2^-12) + Cody-Waite/Payne-Hanek seam (128.0f) + FLT_MAX tail */
    for (int i = 0; i < 4096; i++) {
        zm_u32 u = 0x00000001u + (zm_u32)(i * 2047u);
        if (u > 0x39800000u) u = 0x39800000u - (zm_u32)i;
        for (int sgn = 0; sgn < 2; sgn++) {
            zm_u32 su = sgn ? (u | 0x80000000u) : u;
            int bok = 1;
            float x = u2f(su);
            if (!bits_eq_f32(f2u(mpfr_256_to_f32_rne(mpfr_sin, x, &bok)), f2u(zm_sinf(x)))) mismatches++;
            if (!bok) bracket_fail++;
            sin_checked++;
            if (!bits_eq_f32(f2u(mpfr_256_to_f32_rne(mpfr_cos, x, &bok)), f2u(zm_cosf(x)))) mismatches++;
            if (!bok) bracket_fail++;
            cos_checked++;
        }
    }
    for (zm_u32 u = 0x42fffc00u; u <= 0x43000400u; u++) {
        int bok = 1;
        float x = u2f(u);
        if (!bits_eq_f32(f2u(mpfr_256_to_f32_rne(mpfr_sin, x, &bok)), f2u(zm_sinf(x)))) mismatches++;
        if (!bok) bracket_fail++;
        sin_checked++;
        if (!bits_eq_f32(f2u(mpfr_256_to_f32_rne(mpfr_cos, x, &bok)), f2u(zm_cosf(x)))) mismatches++;
        if (!bok) bracket_fail++;
        cos_checked++;
    }
    for (zm_u32 u = 0x7f7ff800u; u <= 0x7f7fffffu; u++) {
        int bok = 1;
        float x = u2f(u);
        if (!bits_eq_f32(f2u(mpfr_256_to_f32_rne(mpfr_sin, x, &bok)), f2u(zm_sinf(x)))) mismatches++;
        if (!bok) bracket_fail++;
        sin_checked++;
        if (!bits_eq_f32(f2u(mpfr_256_to_f32_rne(mpfr_cos, x, &bok)), f2u(zm_cosf(x)))) mismatches++;
        if (!bok) bracket_fail++;
        cos_checked++;
    }

    /* 4. logf & sqrtf subnormals + boundary sweeps */
    for (int i = 0; i < 4096; i++) {
        zm_u32 u = (lcg(&seed) & 0x007fffffu) | 0x00000001u; /* random subnormal */
        int bok = 1;
        float x = u2f(u);
        if (!bits_eq_f32(f2u(mpfr_256_to_f32_rne(mpfr_sqrt, x, &bok)), f2u(zm_sqrtf(x)))) mismatches++;
        sqrt_checked++;
        if (!bits_eq_f32(f2u(mpfr_256_to_f32_rne(mpfr_log, x, &bok)), f2u(zm_logf(x)))) mismatches++;
        log_checked++;
    }
    for (zm_u32 u = 0x3f7ff800u; u <= 0x3f800800u; u++) {
        int bok = 1;
        float x = u2f(u);
        if (!bits_eq_f32(f2u(mpfr_256_to_f32_rne(mpfr_log, x, &bok)), f2u(zm_logf(x)))) mismatches++;
        if (!bok) bracket_fail++;
        log_checked++;
    }
    /* Deterministic seeded 4096-point domain sampler across all finite encodings for all 5 unary ops */
    for (int i = 0; i < 4096; i++) {
        zm_u32 u = lcg(&seed);
        if ((u & 0x7f800000u) == 0x7f800000u) u &= 0x7f7fffffu;
        int bok = 1;
        float x = u2f(u);
        if (!bits_eq_f32(f2u(mpfr_256_to_f32_rne(mpfr_sqrt, x, &bok)), f2u(zm_sqrtf(x)))) mismatches++;
        sqrt_checked++;
        if (!bits_eq_f32(f2u(mpfr_256_to_f32_rne(mpfr_exp, x, &bok)), f2u(zm_expf(x)))) mismatches++;
        exp_checked++;
        if (!bits_eq_f32(f2u(mpfr_256_to_f32_rne(mpfr_log, x, &bok)), f2u(zm_logf(x)))) mismatches++;
        log_checked++;
        if (!bits_eq_f32(f2u(mpfr_256_to_f32_rne(mpfr_sin, x, &bok)), f2u(zm_sinf(x)))) mismatches++;
        sin_checked++;
        if (!bits_eq_f32(f2u(mpfr_256_to_f32_rne(mpfr_cos, x, &bok)), f2u(zm_cosf(x)))) mismatches++;
        cos_checked++;
    }

    /* 5. atan2f 256-bit MPFR special/quadrant/ratio checks */
    for (int i = 0; i < n_spec; i++) {
        for (int j = 0; j < n_spec; j++) {
            float y = u2f(specials[i]);
            float x = u2f(specials[j]);
            zm_u32 r_ref = f2u(mpfr_256_atan2_to_f32_rne(y, x));
            zm_u32 r_cand = f2u(zm_atan2f(y, x));
            if (!bits_eq_f32(r_ref, r_cand)) mismatches++;
            atan2_checked++;
        }
    }
    for (int i = 0; i < 10000; i++) {
        float y = u2f(lcg(&seed));
        float x = u2f(lcg(&seed));
        zm_u32 r_ref = f2u(mpfr_256_atan2_to_f32_rne(y, x));
        zm_u32 r_cand = f2u(zm_atan2f(y, x));
        if (!bits_eq_f32(r_ref, r_cand)) mismatches++;
        atan2_checked++;
    }

    /* 6. 256-bit MPFR Veltkamp-Dekker EFT exactness certificate + NC21 rejection check */
    mpfr_t ma, mb, mhi, mlo, mexact, mrecon;
    mpfr_init2(ma, HIGH_PREC);
    mpfr_init2(mb, HIGH_PREC);
    mpfr_init2(mhi, HIGH_PREC);
    mpfr_init2(mlo, HIGH_PREC);
    mpfr_init2(mexact, HIGH_PREC);
    mpfr_init2(mrecon, HIGH_PREC);

    /* Test exact EFT at safe boundaries: 2^-969, 2^995, pi, 1 + 2^-26, and random pairs */
    double test_pairs[6][2] = {
        { zm_u2d(0x0360000000000000ULL), 1.0 },
        { zm_u2d(0x0360000000000001ULL), 1.25 },
        { zm_u2d(0x7e20000000000000ULL), 0.5 },
        { 3.141592653589793, 2.718281828459045 },
        { 1.0000000149011612, 0.9999999850988388 },
        { 1e-100, 1e100 }
    };
    for (int k = 0; k < 6; k++) {
        double a = test_pairs[k][0], b = test_pairs[k][1], hi = 0.0, lo = 0.0;
        if (zm_two_sum_checked(a, b, &hi, &lo) == ZM_CONTRACT_OK) {
            mpfr_set_d(ma, a, MPFR_RNDN);
            mpfr_set_d(mb, b, MPFR_RNDN);
            mpfr_add(mexact, ma, mb, MPFR_RNDN);
            mpfr_set_d(mhi, hi, MPFR_RNDN);
            mpfr_set_d(mlo, lo, MPFR_RNDN);
            mpfr_add(mrecon, mhi, mlo, MPFR_RNDN);
            if (mpfr_cmp(mexact, mrecon) != 0) mismatches++;
            eft_checked++;
        }
        if (k < 5 && zm_two_prod_checked(a, b, &hi, &lo) == ZM_CONTRACT_OK) {
            mpfr_set_d(ma, a, MPFR_RNDN);
            mpfr_set_d(mb, b, MPFR_RNDN);
            mpfr_mul(mexact, ma, mb, MPFR_RNDN);
            mpfr_set_d(mhi, hi, MPFR_RNDN);
            mpfr_set_d(mlo, lo, MPFR_RNDN);
            mpfr_add(mrecon, mhi, mlo, MPFR_RNDN);
            if (mpfr_cmp(mexact, mrecon) != 0) mismatches++;
            eft_checked++;
        }
    }

    /* NC21: Out-of-domain input (< 2^-969) passed to unchecked EFT vs checked contract */
    if (nc_domain) {
        double hi = 0.0, lo = 0.0;
        double bad_a = zm_u2d(0x0350000000000000ULL); /* 2^-970 */
        double bad_b = zm_u2d(0x3f80000000000001ULL);
        zm_u32 cerr = zm_two_prod_checked(bad_a, bad_b, &hi, &lo);
        printf("NC21_AKRIBEIA_DOMAIN_BOUNDARY_REJECT err=%u rejected=%d\n",
               cerr, (cerr & ZM_CONTRACT_ERR_UNDERFLOW) != 0u);
        mpfr_clear(ma); mpfr_clear(mb); mpfr_clear(mhi); mpfr_clear(mlo); mpfr_clear(mexact); mpfr_clear(mrecon);
        return ((cerr & ZM_CONTRACT_ERR_UNDERFLOW) != 0u) ? 1 : 0;
    }

    mpfr_clear(ma); mpfr_clear(mb); mpfr_clear(mhi); mpfr_clear(mlo); mpfr_clear(mexact); mpfr_clear(mrecon);

    printf("AKRIBEIA_G29 mpfr=%s prec=%ld sqrt=%ld exp=%ld log=%ld sin=%ld cos=%ld atan2=%ld eft=%ld mismatches=%ld bracket_fail=%ld\n",
           mpfr_get_version(), HIGH_PREC, sqrt_checked, exp_checked, log_checked, sin_checked, cos_checked, atan2_checked, eft_checked, mismatches, bracket_fail);
    return (mismatches == 0 && bracket_fail == 0) ? 0 : 1;
}
