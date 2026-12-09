/* SPDX-License-Identifier: MIT */
/* zmath_metron.h — ZKAEDI METRON ABSOLUTE:
   Freestanding, zero-import, zero-libm deterministic IEEE-754 float32 math library
   with 320-bit Payne-Hanek range reduction across [-FLT_MAX, +FLT_MAX] and exact
   IEEE-754 special-value handling (subnormals, signed zeros, inf, NaN).
   Compiles identically on ZCC WASM32, ZCC x86-64, GCC -ffp-contract=off, and Clang. */
#ifndef ZMATH_METRON_H
#define ZMATH_METRON_H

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

#define ZM_HALF_PI_HI 1.5707963267948966
#define ZM_HALF_PI_LO 6.123233995736766e-17
#define ZM_PI_D       3.141592653589793
#define ZM_PI_OVER_4  0.7853981633974483
#define ZM_TWO_OVER_PI 0.6366197723675814
#define ZM_LN2_HI     0.6931471805599453
#define ZM_LN2_LO     2.3190468138462996e-17
#define ZM_INV_LN2    1.4426950408889634
#define ZM_TAN_PI8    0.41421356237309503

/* Exact 320-bit binary expansion of 2/pi (big-endian 32-bit words, bit -1 .. bit -320) */
static const zm_u32 ZM_2OVERPI_W[10] = {
    0xa2f9836eu, 0x4e441529u, 0xfc2757d1u, 0xf534ddc0u, 0xdb629599u,
    0x3c439041u, 0xfe5163abu, 0xdebbc561u, 0xb7246e3au, 0x424dd2e0u
};

/* ---------- zm_sqrtf: exact IEEE-754 special values + double Newton refinement ---------- */
static inline float zm_sqrtf(float x) {
    zm_u32 u = zm_f2u(x);
    zm_u32 ax = u & 0x7fffffffu;
    int exp_unbiased;
    zm_u64 d_bits;
    double xd, yd;
    int iter;
    if (ax == 0u) return x;                       /* preserve +0.0f / -0.0f */
    if ((u & 0x7f800000u) == 0x7f800000u) {
        if ((u & 0x007fffffu) != 0u) return ZM_NANF;
        return (u >> 31) ? ZM_NANF : ZM_PINFF;
    }
    if (u >> 31) return ZM_NANF;                  /* x < 0 -> NaN */
    xd = (double)x;
    d_bits = zm_d2u(xd);
    exp_unbiased = (int)((d_bits >> 52) & 0x7ffu) - 1023;
    yd = zm_u2d(((zm_u64)((exp_unbiased >> 1) + 1023) << 52) | (d_bits & 0x000fffffffffffffull));
    for (iter = 0; iter < 6; iter++) {
        yd = 0.5 * (yd + (xd / yd));
    }
    return (float)yd;
}

/* ---------- Payne-Hanek 320-bit / Cody-Waite trig range reduction ---------- */
static inline int zm_reduce_trig(float abs_x, double *out_r) {
    if (abs_x <= 128.0f) {
        double xd = (double)abs_x;
        double kd = (double)((zm_i64)(xd * ZM_TWO_OVER_PI + 0.5));
        *out_r = (xd - kd * ZM_HALF_PI_HI) - kd * ZM_HALF_PI_LO;
        return ((int)kd) & 3;
    } else {
        zm_u32 u = zm_f2u(abs_x);
        int exp_b = (int)((u >> 23) & 0xffu);
        int e = exp_b - 127 - 23;
        zm_u32 mant = (u & 0x007fffffu) | 0x00800000u;
        /* Use Q2.62 high accumulator + Q2.94 guard accumulator for zero cancellation drift */
        zm_u64 acc_hi = 0ULL;
        zm_u64 acc_lo = 0ULL;
        int j;
        for (j = 0; j < 10; j++) {
            int sh = e + 30 - 32 * j; /* bit position of prod LSB relative to 2^-62 */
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
        int quad = (int)(acc_hi >> 62);
        zm_u64 frac = acc_hi & ((1ULL << 62) - 1ULL);
        double f;
        if (frac >= (1ULL << 61)) {
            zm_u64 neg_bits = (1ULL << 62) - frac;
            quad = (quad + 1) & 3;
            f = -((double)neg_bits * 2.1684043449710088680149056017398834228515625e-19);
            /* minus guard contribution from acc_lo top 32 bits */
            f += ((double)(zm_u32)(acc_lo >> 32) * 5.04870979341447555463506281375885009765625e-29);
        } else {
            f = (double)frac * 2.1684043449710088680149056017398834228515625e-19;
            f += ((double)(zm_u32)(acc_lo >> 32) * 5.04870979341447555463506281375885009765625e-29);
        }
        *out_r = f * ZM_HALF_PI_HI + f * ZM_HALF_PI_LO;
        return quad & 3;
    }
}

static inline double zm_sin_kernel_d(double r) {
    double r2 = r * r;
    double p = (((((((-7.64716373181981641e-13 * r2
        + 1.60590438368216133e-10) * r2
        - 2.50521083854417202e-08) * r2
        + 2.75573192239858925e-06) * r2
        - 1.98412698412698413e-04) * r2
        + 8.33333333333333322e-03) * r2
        - 1.66666666666666657e-01) * r2
        + 1.0);
    return r * p;
}

static inline double zm_cos_kernel_d(double r) {
    double r2 = r * r;
    return ((((((((-1.14707455977297245e-11 * r2
        + 2.08767569878681002e-09) * r2
        - 2.75573192239858883e-07) * r2
        + 2.48015873015873016e-05) * r2
        - 1.38888888888888894e-03) * r2
        + 4.16666666666666644e-02) * r2
        - 5.00000000000000000e-01) * r2
        + 1.0));
}

static inline float zm_sinf(float x) {
    zm_u32 u = zm_f2u(x);
    zm_u32 ax = u & 0x7fffffffu;
    zm_u32 sign = u >> 31;
    double r, v;
    int q;
    if (ax == 0u) return x;                       /* preserve sin(+-0.0f) */
    if (ax >= 0x7f800000u) return ZM_NANF;        /* inf / NaN -> NaN */
    if (ax < 0x39000000u) return x;               /* |x| < 2^-13 -> sin(x) == x in float32 */
    q = zm_reduce_trig(zm_u2f(ax), &r);
    if ((q & 1) == 0) v = zm_sin_kernel_d(r);
    else v = zm_cos_kernel_d(r);
    if ((q & 2) != 0) v = -v;
    if (sign) v = -v;
    return (float)v;
}

static inline float zm_cosf(float x) {
    zm_u32 u = zm_f2u(x);
    zm_u32 ax = u & 0x7fffffffu;
    double r, v;
    int q;
    if (ax == 0u) return 1.0f;                    /* cos(+-0.0f) == +1.0f */
    if (ax >= 0x7f800000u) return ZM_NANF;        /* inf / NaN -> NaN */
    if (ax < 0x39800000u) return 1.0f;            /* |x| < 2^-12 -> cos(x) == 1.0f */
    q = zm_reduce_trig(zm_u2f(ax), &r);
    if (q == 0) v = zm_cos_kernel_d(r);
    else if (q == 1) v = -zm_sin_kernel_d(r);
    else if (q == 2) v = -zm_cos_kernel_d(r);
    else v = zm_sin_kernel_d(r);
    return (float)v;
}

/* ---------- zm_expf: full range with IEEE-754 subnormal and overflow preservation ---------- */
static inline float zm_expf(float x) {
    zm_u32 u = zm_f2u(x);
    zm_u32 ax = u & 0x7fffffffu;
    double xd, kd, r, poly, scale;
    int k, ik;
    if ((u & 0x7f800000u) == 0x7f800000u) {
        if ((u & 0x007fffffu) != 0u) return ZM_NANF;
        return (u >> 31) ? 0.0f : ZM_PINFF;
    }
    if (ax == 0u) return 1.0f;
    if (x > 88.722839f) return ZM_PINFF;
    if (x < -104.0f) return 0.0f;
    xd = (double)x;
    {
        double z = xd * ZM_INV_LN2;
        ik = (z >= 0.0) ? (int)(z + 0.5) : (int)(z - 0.5);
        kd = (double)ik;
    }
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
    k = ik;
    /* Scale in double using IEEE-754 exponent bits (always normal in double since |k| <= 150) */
    scale = zm_u2d(((zm_u64)(k + 1023)) << 52);
    return (float)(poly * scale);
}

/* ---------- zm_logf: exact special values + normalized t=(m-1)/(m+1) polynomial ---------- */
static inline float zm_logf(float x) {
    zm_u32 u = zm_f2u(x);
    zm_u32 ax = u & 0x7fffffffu;
    zm_u64 db;
    double m, t, t2, p, ed;
    int e;
    if (ax == 0u) return ZM_NINFF;                 /* log(+-0.0f) == -inf */
    if ((u & 0x7f800000u) == 0x7f800000u) {
        if ((u & 0x007fffffu) != 0u) return ZM_NANF;
        return (u >> 31) ? ZM_NANF : ZM_PINFF;
    }
    if (u >> 31) return ZM_NANF;                  /* x < 0 -> NaN */
    db = zm_d2u((double)x);
    e = (int)((db >> 52) & 0x7ffu) - 1023;
    m = zm_u2d(((zm_u64)1023 << 52) | (db & 0x000fffffffffffffull));
    if (m > 1.4142135623730951) {
        m *= 0.5;
        e += 1;
    }
    t = (m - 1.0) / (m + 1.0);
    t2 = t * t;
    p = t * (2.0 + t2 * ((2.0 / 3.0) + t2 * ((2.0 / 5.0) + t2 * ((2.0 / 7.0)
        + t2 * ((2.0 / 9.0) + t2 * ((2.0 / 11.0) + t2 * ((2.0 / 13.0) + t2 * (2.0 / 15.0))))))));
    ed = (double)e;
    return (float)(ed * ZM_LN2_HI + (ed * ZM_LN2_LO + p));
}

/* ---------- zm_atan2f: octant-reduced Chebyshev kernel + IEEE-754 special matrix ---------- */
static inline double zm_atan_pos_d(double x) {
    int inv = 0;
    int oct = 0;
    double u, u2, p;
    if (x > 1.0) {
        x = 1.0 / x;
        inv = 1;
    }
    if (x > ZM_TAN_PI8) {
        u = (x - 1.0) / (x + 1.0);
        oct = 1;
    } else {
        u = x;
    }
    u2 = u * u;
    p = u * (9.99999999999973244e-01 + u2 * (-3.33333333308034441e-01
        + u2 * (1.99999996048919770e-01 + u2 * (-1.42856904238392868e-01
        + u2 * (1.11103850461480136e-01 + u2 * (-9.07839207294342393e-02
        + u2 * (7.56370355191519211e-02 + u2 * (-5.87450562130783088e-02
        + u2 * 3.06624403704244472e-02))))))));
    if (oct) p += ZM_PI_OVER_4;
    if (inv) p = ZM_HALF_PI_HI - p + ZM_HALF_PI_LO;
    return p;
}

static inline float zm_atan2f(float y, float x) {
    zm_u32 uy = zm_f2u(y);
    zm_u32 ux = zm_f2u(x);
    zm_u32 ay = uy & 0x7fffffffu;
    zm_u32 ax = ux & 0x7fffffffu;
    zm_u32 sy = uy >> 31;
    zm_u32 sx = ux >> 31;
    int y_inf = (ay == 0x7f800000u);
    int x_inf = (ax == 0x7f800000u);
    double r;
    if (ay > 0x7f800000u || ax > 0x7f800000u) return ZM_NANF;
    if (ay == 0u) {
        if (ax == 0u) {
            r = sx ? ZM_PI_D : 0.0;
            return sy ? (float)(-r) : (float)r;
        }
        r = sx ? ZM_PI_D : 0.0;
        return sy ? (float)(-r) : (float)r;
    }
    if (ax == 0u) return sy ? (float)(-ZM_HALF_PI_HI) : (float)ZM_HALF_PI_HI;
    if (y_inf && x_inf) {
        r = sx ? (3.0 * ZM_PI_OVER_4) : ZM_PI_OVER_4;
        return sy ? (float)(-r) : (float)r;
    }
    if (y_inf) return sy ? (float)(-ZM_HALF_PI_HI) : (float)ZM_HALF_PI_HI;
    if (x_inf) {
        r = sx ? ZM_PI_D : 0.0;
        return sy ? (float)(-r) : (float)r;
    }
    {
        double yd = (double)zm_u2f(ay);
        double xd = (double)zm_u2f(ax);
        if (sx) r = ZM_PI_D - zm_atan_pos_d(yd / xd);
        else r = zm_atan_pos_d(yd / xd);
        return sy ? (float)(-r) : (float)r;
    }
}

#endif /* ZMATH_METRON_H */
