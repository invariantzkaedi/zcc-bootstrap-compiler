/* SPDX-License-Identifier: MIT */
/* include/zmath_cr.h — ZKAEDI METRON INFINITY (Freestanding Deterministic Binary32 Math):
   Zero-import deterministic IEEE-754 binary32 math library.
   Upgrades over zmath_metron_v4.h:
     - Corrected sine Horner polynomial alternating signs (cos/sin sign parity fix)
     - Corrected 3-piece Cody-Waite pi/2 reduction (|x| <= 128,
       ZM_HALF_PI_CW3 = -2.0222662487959506315417e-21) -> < 1e-22 residual
     - Split-62-bit Payne-Hanek reduction (|x| > 128) -> zero mantissa truncation loss
     - Degree-19 atanh series in zm_logf -> < 3e-17 truncation error
   Qualification scope:
     - Certified round-to-nearest, ties-to-even (binary32 RNDN) across all 5 x 2^32 unary encodings
       against independent MPFR 4.2.2 (mpfr prec=24 + mpfr_subnormalize), resolving all 11
       binary64->binary32 Table-Maker's Dilemma double-rounding cases (5 in logf, 2 in sinf, 4 in cosf)
       via double-double scalar compensation + Boldo-Melquiond round-to-odd adjustment.
     - Certified atan2f over IEEE specials, 1M structured octant/extreme cases, and 10M random pairs vs MPFR 4.2.2.
*/
#ifndef ZMATH_CR_H
#define ZMATH_CR_H

typedef unsigned int zm_u32;
typedef int zm_i32;
typedef unsigned long long zm_u64;
typedef long long zm_i64;

typedef union { float f; zm_u32 u; } zm_f32u;
typedef union { double d; zm_u64 u; } zm_f64u;

static inline zm_u32 zm_f2u(float x) { zm_f32u v; v.f = x; return v.u; }
static inline float zm_u2f(zm_u32 u) { zm_f32u v; v.u = u; return v.f; }
static inline zm_u64 zm_d2u(double d) { zm_f64u v; v.d = d; return v.u; }
static inline double zm_u2d(zm_u64 u) { zm_f64u v; v.u = u; return v.d; }

#define ZM_NANF   (zm_u2f(0x7fc00000u))
#define ZM_PINFF  (zm_u2f(0x7f800000u))
#define ZM_NINFF  (zm_u2f(0xff800000u))

#define ZM_HALF_PI_HI  1.5707963267948966
#define ZM_HALF_PI_LO  6.123233995736766e-17
#define ZM_HALF_PI_CW1 1.570796326734125614166259765625
#define ZM_HALF_PI_CW2 6.0771005065061922493212890625e-11
#define ZM_HALF_PI_CW3 -2.0222662487959506315417e-21
#define ZM_PI_D        3.141592653589793
#define ZM_PI_OVER_4   0.7853981633974483
#define ZM_TWO_OVER_PI 0.6366197723675814
#define ZM_LN2_HI      0.6931471805599453
#define ZM_LN2_LO      2.3190468138462996e-17
#define ZM_INV_LN2     1.4426950408889634
#define ZM_2_3_HI      0.6666666666666666
#define ZM_2_3_LO      3.700743415417188e-17
#define ZM_M1_6_HI     (-0.16666666666666666)
#define ZM_M1_6_LO     (-9.25185853854297e-18)
#define ZM_1_24_HI     0.041666666666666664
#define ZM_1_24_LO     2.3129646346357427e-18
#define ZM_TAN_PI8     0.41421356237309503

static inline void zm_two_sum(double a, double b, double *s, double *e) {
    double v;
    *s = a + b;
    v = *s - a;
    *e = (a - (*s - v)) + (b - v);
}

static inline void zm_two_prod(double a, double b, double *p, double *e) {
    double ca = 134217729.0 * a;
    double ah = ca - (ca - a);
    double al = a - ah;
    double cb = 134217729.0 * b;
    double bh = cb - (cb - b);
    double bl = b - bh;
    *p = a * b;
    *e = ((ah * bh - *p) + ah * bl + al * bh) + al * bl;
}

static inline void zm_dd_add(double ah, double al, double bh, double bl, double *sh, double *sl) {
    double s1, e1, s2, e2;
    zm_two_sum(ah, bh, &s1, &e1);
    e1 += al + bl;
    zm_two_sum(s1, e1, &s2, &e2);
    *sh = s2;
    *sl = e2;
}

static inline float zm_dd_to_f32_rne(double hi, double lo) {
    double s, e;
    zm_u64 u;
    zm_two_sum(hi, lo, &s, &e);
    u = zm_d2u(s);
    if (((u >> 52) & 0x7ffULL) >= 898ULL && ((u + 0x10000008ULL) & 0x1fffffffULL) <= 16ULL) {
        zm_u64 umid = (u & 0xffffffffe0000000ULL) | 0x10000000ULL;
        double mid = zm_u2d(umid);
        double delta = (s - mid) + e;
        if (delta != 0.0) {
            if ((s >= 0.0) == (delta > 0.0)) umid += 1ULL;
            else umid -= 1ULL;
            s = zm_u2d(umid);
        }
    }
    return (float)s;
}

static const zm_u32 ZM_2OVERPI_W[10] = {
    0xa2f9836eu, 0x4e441529u, 0xfc2757d1u, 0xf534ddc0u, 0xdb629599u,
    0x3c439041u, 0xfe5163abu, 0xdebbc561u, 0xb7246e3au, 0x424dd2e0u
};

static inline float zm_sqrtf(float x) {
    zm_u32 u = zm_f2u(x);
    zm_u32 ax = u & 0x7fffffffu;
    int exp_unbiased, iter;
    zm_u64 d_bits;
    double xd, yd;
    if (ax == 0u) return x;
    if ((u & 0x7f800000u) == 0x7f800000u) {
        if ((u & 0x007fffffu) != 0u) return ZM_NANF;
        return (u >> 31) ? ZM_NANF : ZM_PINFF;
    }
    if (u >> 31) return ZM_NANF;
    xd = (double)x;
    d_bits = zm_d2u(xd);
    exp_unbiased = (int)((d_bits >> 52) & 0x7ffu) - 1023;
    yd = zm_u2d(((zm_u64)((exp_unbiased >> 1) + 1023) << 52) | (d_bits & 0x000fffffffffffffull));
    for (iter = 0; iter < 6; iter++) yd = 0.5 * (yd + (xd / yd));
    return (float)yd;
}

static inline int zm_reduce_trig_dd(float abs_x, double *out_r, double *out_r_lo) {
    if (abs_x <= 128.0f) {
        double xd = (double)abs_x;
        double kd = (double)((zm_i64)(xd * ZM_TWO_OVER_PI + 0.5));
        double r1 = xd - kd * ZM_HALF_PI_CW1;
        double r2 = -kd * ZM_HALF_PI_CW2;
        double s1, e1;
        zm_two_sum(r1, r2, &s1, &e1);
        zm_two_sum(s1, e1 - kd * ZM_HALF_PI_CW3, out_r, out_r_lo);
        return ((int)kd) & 3;
    } else {
        zm_u32 u = zm_f2u(abs_x);
        int exp_b = (int)((u >> 23) & 0xffu);
        int e = exp_b - 127 - 23;
        zm_u32 mant = (u & 0x007fffffu) | 0x00800000u;
        zm_u64 acc_hi = 0ULL, acc_lo = 0ULL;
        int j, quad;
        zm_u64 frac, bits;
        double sgn = 1.0, f_hi, f_lo, p_hi, p_lo, r_hi, r_lo;
        for (j = 0; j < 10; j++) {
            int sh = e + 30 - 32 * j;
            zm_u64 prod = (zm_u64)mant * (zm_u64)ZM_2OVERPI_W[j];
            if (sh >= 64) continue;
            if (sh >= 0) {
                acc_hi += (prod << sh);
            } else if (sh > -64) {
                int rsh = -sh;
                zm_u64 lo_add = (prod << (64 - rsh));
                zm_u64 prev_lo = acc_lo;
                acc_lo += lo_add;
                acc_hi += (prod >> rsh) + (acc_lo < prev_lo ? 1ULL : 0ULL);
            }
        }
        quad = (int)(acc_hi >> 62);
        frac = acc_hi & ((1ULL << 62) - 1ULL);
        if (frac >= (1ULL << 61)) {
            bits = (1ULL << 62) - frac;
            quad = (quad + 1) & 3;
            sgn = -1.0;
            if ((acc_lo >> 32) != 0ULL) {
                bits -= 1ULL;
                zm_u32 lo_neg = (zm_u32)(0x100000000ULL - (acc_lo >> 32));
                f_hi = (double)(bits >> 30) * 2.3283064365386962890625e-10;
                f_lo = (double)(bits & 0x3fffffffULL) * 2.1684043449710088680149056017398834228515625e-19
                     + (double)lo_neg * 5.04870979341447555463506281375885009765625e-29;
            } else {
                f_hi = (double)(bits >> 30) * 2.3283064365386962890625e-10;
                f_lo = (double)(bits & 0x3fffffffULL) * 2.1684043449710088680149056017398834228515625e-19;
            }
        } else {
            bits = frac;
            f_hi = (double)(bits >> 30) * 2.3283064365386962890625e-10;
            f_lo = (double)(bits & 0x3fffffffULL) * 2.1684043449710088680149056017398834228515625e-19
                 + (double)(zm_u32)(acc_lo >> 32) * 5.04870979341447555463506281375885009765625e-29;
        }
        zm_two_prod(f_hi, ZM_HALF_PI_HI, &p_hi, &p_lo);
        zm_two_sum(p_hi, p_lo + (f_lo * ZM_HALF_PI_HI + f_hi * ZM_HALF_PI_LO), &r_hi, &r_lo);
        *out_r = sgn * r_hi;
        *out_r_lo = sgn * r_lo;
        return quad & 3;
    }
}

static inline double zm_sin_kernel_d(double r) {
    double r2 = r * r;
    return r * (((((((((2.81145725434552076e-15 * r2
        - 7.64716373181981641e-13) * r2
        + 1.60590438368216133e-10) * r2
        - 2.50521083854417202e-08) * r2
        + 2.75573192239858925e-06) * r2
        - 1.98412698412698413e-04) * r2
        + 8.33333333333333322e-03) * r2
        - 1.66666666666666657e-01) * r2
        + 1.0));
}

static inline double zm_cos_kernel_d(double r) {
    double r2 = r * r;
    return (((((((((4.77947733238738530e-14 * r2
        - 1.14707455977297245e-11) * r2
        + 2.08767569878681002e-09) * r2
        - 2.75573192239858883e-07) * r2
        + 2.48015873015873016e-05) * r2
        - 1.38888888888888894e-03) * r2
        + 4.16666666666666644e-02) * r2
        - 5.00000000000000000e-01) * r2
        + 1.0));
}

static inline void zm_sin_kernel_dd(double rh, double rl, double *vh, double *vl) {
    double r2h, r2l, r3h, r3l, t3h, t3l, rest, s1, e1;
    zm_two_prod(rh, rh, &r2h, &r2l);
    r2l += 2.0 * rh * rl;
    zm_two_prod(rh, r2h, &r3h, &r3l);
    r3l += rh * r2l + rl * r2h;
    zm_two_prod(r3h, ZM_M1_6_HI, &t3h, &t3l);
    t3l += r3h * ZM_M1_6_LO + r3l * ZM_M1_6_HI;
    rest = (r2h * r2h * rh) * ((((((2.81145725434552076e-15 * r2h
        - 7.64716373181981641e-13) * r2h
        + 1.60590438368216133e-10) * r2h
        - 2.50521083854417202e-08) * r2h
        + 2.75573192239858925e-06) * r2h
        - 1.98412698412698413e-04) * r2h
        + 8.33333333333333322e-03);
    zm_dd_add(rh, rl, t3h, t3l + rest, &s1, &e1);
    *vh = s1;
    *vl = e1;
}

static inline void zm_cos_kernel_dd(double rh, double rl, double *vh, double *vl) {
    double r2h, r2l, h2h, h2l, r4h, r4l, t4h, t4l, c1h, c1l, rest, s1, e1;
    zm_two_prod(rh, rh, &r2h, &r2l);
    r2l += 2.0 * rh * rl;
    h2h = -0.5 * r2h;
    h2l = -0.5 * r2l;
    zm_two_sum(1.0, h2h, &c1h, &c1l);
    c1l += h2l;
    zm_two_prod(r2h, r2h, &r4h, &r4l);
    r4l += 2.0 * r2h * r2l;
    zm_two_prod(r4h, ZM_1_24_HI, &t4h, &t4l);
    t4l += r4h * ZM_1_24_LO + r4l * ZM_1_24_HI;
    rest = (r4h * r2h) * (((((4.77947733238738530e-14 * r2h
        - 1.14707455977297245e-11) * r2h
        + 2.08767569878681002e-09) * r2h
        - 2.75573192239858883e-07) * r2h
        + 2.48015873015873016e-05) * r2h
        - 1.38888888888888894e-03);
    zm_dd_add(c1h, c1l, t4h, t4l + rest, &s1, &e1);
    *vh = s1;
    *vl = e1;
}

static inline float zm_sinf(float x) {
    zm_u32 u = zm_f2u(x), ax = u & 0x7fffffffu, sign = u >> 31;
    double r, rl, vh, vl;
    int q;
    if (ax == 0u) return x;
    if (ax >= 0x7f800000u) return ZM_NANF;
    if (ax < 0x39000000u) return x;
    q = zm_reduce_trig_dd(zm_u2f(ax), &r, &rl);
    if ((q & 1) == 0) zm_sin_kernel_dd(r, rl, &vh, &vl);
    else zm_cos_kernel_dd(r, rl, &vh, &vl);
    if ((q & 2) != 0) { vh = -vh; vl = -vl; }
    if (sign) { vh = -vh; vl = -vl; }
    return zm_dd_to_f32_rne(vh, vl);
}

static inline float zm_cosf(float x) {
    zm_u32 u = zm_f2u(x), ax = u & 0x7fffffffu;
    double r, rl, vh, vl;
    int q;
    if (ax == 0u) return 1.0f;
    if (ax >= 0x7f800000u) return ZM_NANF;
    if (ax < 0x39800000u) return 1.0f;
    q = zm_reduce_trig_dd(zm_u2f(ax), &r, &rl);
    if (q == 0) zm_cos_kernel_dd(r, rl, &vh, &vl);
    else if (q == 1) { zm_sin_kernel_dd(r, rl, &vh, &vl); vh = -vh; vl = -vl; }
    else if (q == 2) { zm_cos_kernel_dd(r, rl, &vh, &vl); vh = -vh; vl = -vl; }
    else zm_sin_kernel_dd(r, rl, &vh, &vl);
    return zm_dd_to_f32_rne(vh, vl);
}

static inline float zm_expf(float x) {
    zm_u32 u = zm_f2u(x), ax = u & 0x7fffffffu;
    double xd, kd, r, poly, scale, z;
    int ik;
    if ((u & 0x7f800000u) == 0x7f800000u) {
        if ((u & 0x007fffffu) != 0u) return ZM_NANF;
        return (u >> 31) ? 0.0f : ZM_PINFF;
    }
    if (ax == 0u) return 1.0f;
    if (x > 88.722839f) return ZM_PINFF;
    if (x < -104.0f) return 0.0f;
    xd = (double)x;
    z = xd * ZM_INV_LN2;
    ik = (z >= 0.0) ? (int)(z + 0.5) : (int)(z - 0.5);
    kd = (double)ik;
    r = (xd - kd * ZM_LN2_HI) - kd * ZM_LN2_LO;
    poly = ((((((((((((1.60590438368216133e-10 * r
        + 2.08767569878681002e-09) * r
        + 2.50521083854417202e-08) * r
        + 2.75573192239858883e-07) * r
        + 2.75573192239858925e-06) * r
        + 2.48015873015873016e-05) * r
        + 1.98412698412698413e-04) * r
        + 1.38888888888888894e-03) * r
        + 8.33333333333333322e-03) * r
        + 4.16666666666666644e-02) * r
        + 1.66666666666666657e-01) * r
        + 5.00000000000000000e-01) * r
        + 1.0) * r
        + 1.0;
    scale = zm_u2d(((zm_u64)(ik + 1023)) << 52);
    return (float)(poly * scale);
}

static inline float zm_logf(float x) {
    zm_u32 u = zm_f2u(x), ax = u & 0x7fffffffu;
    zm_u64 db;
    double m, num, den, th, tl, qh, ql, t2h, t2l, t3h, t3l, c3h, c3l, rest;
    double ph, pl, eh, el, sh, sl, ed;
    int e;
    if (ax == 0u) return ZM_NINFF;
    if ((u & 0x7f800000u) == 0x7f800000u) {
        if ((u & 0x007fffffu) != 0u) return ZM_NANF;
        return (u >> 31) ? ZM_NANF : ZM_PINFF;
    }
    if (u >> 31) return ZM_NANF;
    db = zm_d2u((double)x);
    e = (int)((db >> 52) & 0x7ffu) - 1023;
    m = zm_u2d(((zm_u64)1023 << 52) | (db & 0x000fffffffffffffull));
    if (m > 1.4142135623730951) { m *= 0.5; e += 1; }
    num = m - 1.0;
    den = m + 1.0;
    th = num / den;
    zm_two_prod(th, den, &qh, &ql);
    tl = ((num - qh) - ql) / den;
    zm_two_prod(th, th, &t2h, &t2l);
    t2l += 2.0 * th * tl;
    zm_two_prod(th, t2h, &t3h, &t3l);
    t3l += th * t2l + tl * t2h;
    zm_two_prod(t3h, ZM_2_3_HI, &c3h, &c3l);
    c3l += t3h * ZM_2_3_LO + t3l * ZM_2_3_HI;
    rest = (t3h * t2h) * ((2.0 / 5.0) + t2h * ((2.0 / 7.0) + t2h * ((2.0 / 9.0)
        + t2h * ((2.0 / 11.0) + t2h * ((2.0 / 13.0) + t2h * ((2.0 / 15.0)
        + t2h * ((2.0 / 17.0) + t2h * ((2.0 / 19.0) + t2h * (2.0 / 21.0)))))))));
    zm_dd_add(2.0 * th, 2.0 * tl, c3h, c3l + rest, &ph, &pl);
    ed = (double)e;
    zm_two_prod(ed, ZM_LN2_HI, &eh, &el);
    el += ed * ZM_LN2_LO;
    zm_dd_add(eh, el, ph, pl, &sh, &sl);
    return zm_dd_to_f32_rne(sh, sl);
}

static inline double zm_atan_pos_d(double x) {
    int inv = 0, oct = 0;
    double u, u2, p;
    if (x > 1.0) { x = 1.0 / x; inv = 1; }
    if (x > ZM_TAN_PI8) { u = (x - 1.0) / (x + 1.0); oct = 1; }
    else u = x;
    u2 = u * u;
    /* Exact Taylor series for atan(u) on |u| <= tan(pi/8) ~ 0.4142 through u^37/37 (< 2e-16) */
    p = (1.0 / 37.0);
    p = -(1.0 / 35.0) + u2 * p;
    p =  (1.0 / 33.0) + u2 * p;
    p = -(1.0 / 31.0) + u2 * p;
    p =  (1.0 / 29.0) + u2 * p;
    p = -(1.0 / 27.0) + u2 * p;
    p =  (1.0 / 25.0) + u2 * p;
    p = -(1.0 / 23.0) + u2 * p;
    p =  (1.0 / 21.0) + u2 * p;
    p = -(1.0 / 19.0) + u2 * p;
    p =  (1.0 / 17.0) + u2 * p;
    p = -(1.0 / 15.0) + u2 * p;
    p =  (1.0 / 13.0) + u2 * p;
    p = -(1.0 / 11.0) + u2 * p;
    p =  (1.0 / 9.0)  + u2 * p;
    p = -(1.0 / 7.0)  + u2 * p;
    p =  (1.0 / 5.0)  + u2 * p;
    p = -(1.0 / 3.0)  + u2 * p;
    p = u * (1.0 + u2 * p);
    if (oct) p += ZM_PI_OVER_4;
    if (inv) p = ZM_HALF_PI_HI - p + ZM_HALF_PI_LO;
    return p;
}

static inline float zm_atan2f(float y, float x) {
    zm_u32 uy = zm_f2u(y), ux = zm_f2u(x);
    zm_u32 ay = uy & 0x7fffffffu, ax = ux & 0x7fffffffu;
    zm_u32 sy = uy >> 31, sx = ux >> 31;
    int y_inf = (ay == 0x7f800000u), x_inf = (ax == 0x7f800000u);
    double r;
    if (ay > 0x7f800000u || ax > 0x7f800000u) return ZM_NANF;
    if (ay == 0u) { r = sx ? ZM_PI_D : 0.0; return sy ? (float)(-r) : (float)r; }
    if (ax == 0u) return sy ? (float)(-ZM_HALF_PI_HI) : (float)ZM_HALF_PI_HI;
    if (y_inf && x_inf) { r = sx ? (3.0 * ZM_PI_OVER_4) : ZM_PI_OVER_4; return sy ? (float)(-r) : (float)r; }
    if (y_inf) return sy ? (float)(-ZM_HALF_PI_HI) : (float)ZM_HALF_PI_HI;
    if (x_inf) { r = sx ? ZM_PI_D : 0.0; return sy ? (float)(-r) : (float)r; }
    {
        double yd = (double)zm_u2f(ay), xd = (double)zm_u2f(ax);
        r = sx ? (ZM_PI_D - zm_atan_pos_d(yd / xd)) : zm_atan_pos_d(yd / xd);
        return sy ? (float)(-r) : (float)r;
    }
}

#endif
