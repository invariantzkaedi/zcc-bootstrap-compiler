/* SPDX-License-Identifier: MIT */
/* include/zmath_cr_contract.h — AKRIBEIA / POLYMORPHIA II Contract Layer
 *
 * Wraps frozen include/zmath_cr.h (sha256 2891d0d305eb64c4e0e6e2170999d9713815ca4ed3ada5fb3632569b7963e20e)
 * without modifying it, adding:
 *   1. Build-time FP contraction & fast-math rejection (#pragma STDC FP_CONTRACT OFF)
 *   2. Runtime MXCSR enforcement (FE_TONEAREST, FTZ=0, DAZ=0) via stmxcsr
 *   3. Domain-guarded Error-Free Transformations (zm_two_sum_checked, zm_two_prod_checked)
 *      with IEEE-754 binary64 overflow (2^996) and Dekker-split underflow (2^-969) bounds
 *   4. Contract-enforced wrappers around zm_{sqrtf,expf,logf,sinf,cosf,atan2f}
 */
#ifndef ZMATH_CR_CONTRACT_H
#define ZMATH_CR_CONTRACT_H

#pragma STDC FP_CONTRACT OFF

#ifdef __FAST_MATH__
#error "[ZMATH-CONTRACT] POLYMORPHIA-II VIOLATION: -ffast-math / __FAST_MATH__ breaks IEEE-754 EFTs"
#endif

#if defined(__FINITE_MATH_ONLY__) && (__FINITE_MATH_ONLY__ != 0)
#error "[ZMATH-CONTRACT] POLYMORPHIA-II VIOLATION: -ffinite-math-only breaks NaN/Inf contracts"
#endif

#if defined(__FMA__) && !defined(ZMATH_BUILD_FP_CONTRACT_OFF)
#error "[ZMATH-CONTRACT] POLYMORPHIA-II VIOLATION: FMA ISA enabled without verified -ffp-contract=off build flag"
#endif

#include "zmath_cr.h"

#define ZM_CONTRACT_OK             0u
#define ZM_CONTRACT_ERR_ROUNDING   1u
#define ZM_CONTRACT_ERR_FTZ        2u
#define ZM_CONTRACT_ERR_DAZ        4u
#define ZM_CONTRACT_ERR_UNDERFLOW  8u
#define ZM_CONTRACT_ERR_OVERFLOW   16u
#define ZM_CONTRACT_ERR_NONFINITE  32u

/* Exact binary64 threshold encodings:
 *   2^996  = 0x7e30000000000000ULL (above this, (2^27 + 1) * x overflows binary64)
 *   2^-969 = 0x0360000000000000ULL (below this, Dekker a_lo * b_lo enters subnormals)
 */
#define ZM_EFT_OVERFLOW_BITS   0x7e30000000000000ULL
#define ZM_EFT_UNDERFLOW_BITS  0x0360000000000000ULL
#define ZM_F64_ABS_MASK        0x7fffffffffffffffULL
#define ZM_F64_INF_BITS        0x7ff0000000000000ULL

static inline zm_u64 zm_dabs_bits(double x) {
    return zm_d2u(x) & ZM_F64_ABS_MASK;
}

static inline int zm_d_isfinite(double x) {
    return zm_dabs_bits(x) < ZM_F64_INF_BITS;
}

static inline zm_u32 zm_read_mxcsr(void) {
    unsigned int csr = 0u;
    __asm__ volatile("stmxcsr %0" : "=m"(csr));
    return (zm_u32)csr;
}

static inline zm_u32 zm_fp_env_check(zm_u32 *out_csr) {
    zm_u32 csr = zm_read_mxcsr();
    zm_u32 err = ZM_CONTRACT_OK;
    if (out_csr) *out_csr = csr;
    if ((csr & 0x6000u) != 0u) err |= ZM_CONTRACT_ERR_ROUNDING;
    if ((csr & 0x8000u) != 0u) err |= ZM_CONTRACT_ERR_FTZ;
    if ((csr & 0x0040u) != 0u) err |= ZM_CONTRACT_ERR_DAZ;
    return err;
}

static inline zm_u32 zm_two_sum_checked(double a, double b, double *hi, double *lo) {
    zm_u32 env_err = zm_fp_env_check((zm_u32 *)0);
    if (env_err != ZM_CONTRACT_OK) {
        *hi = 0.0;
        *lo = 0.0;
        return env_err;
    }
    if (!zm_d_isfinite(a) || !zm_d_isfinite(b)) {
        *hi = a + b;
        *lo = 0.0;
        return ZM_CONTRACT_ERR_NONFINITE;
    }
    zm_two_sum(a, b, hi, lo);
    if (!zm_d_isfinite(*hi) || !zm_d_isfinite(*lo)) {
        return ZM_CONTRACT_ERR_OVERFLOW;
    }
    return ZM_CONTRACT_OK;
}

static inline zm_u32 zm_two_prod_checked(double a, double b, double *hi, double *lo) {
    zm_u32 env_err = zm_fp_env_check((zm_u32 *)0);
    zm_u64 aa, bb, pp;
    double prod;
    if (env_err != ZM_CONTRACT_OK) {
        *hi = 0.0;
        *lo = 0.0;
        return env_err;
    }
    if (!zm_d_isfinite(a) || !zm_d_isfinite(b)) {
        *hi = a * b;
        *lo = 0.0;
        return ZM_CONTRACT_ERR_NONFINITE;
    }
    aa = zm_dabs_bits(a);
    bb = zm_dabs_bits(b);
    if (aa == 0ULL || bb == 0ULL) {
        *hi = a * b;
        *lo = 0.0;
        return ZM_CONTRACT_OK;
    }
    if (aa >= ZM_EFT_OVERFLOW_BITS || bb >= ZM_EFT_OVERFLOW_BITS) {
        *hi = 0.0;
        *lo = 0.0;
        return ZM_CONTRACT_ERR_OVERFLOW;
    }
    prod = a * b;
    pp = zm_dabs_bits(prod);
    if (!zm_d_isfinite(prod) || pp >= ZM_EFT_OVERFLOW_BITS) {
        *hi = prod;
        *lo = 0.0;
        return ZM_CONTRACT_ERR_OVERFLOW;
    }
    if (aa < ZM_EFT_UNDERFLOW_BITS || bb < ZM_EFT_UNDERFLOW_BITS || pp < ZM_EFT_UNDERFLOW_BITS) {
        *hi = prod;
        *lo = 0.0;
        return ZM_CONTRACT_ERR_UNDERFLOW;
    }
    zm_two_prod(a, b, hi, lo);
    return ZM_CONTRACT_OK;
}

static inline zm_u32 zm_sqrtf_checked(float x, float *out) {
    zm_u32 err = zm_fp_env_check((zm_u32 *)0);
    if (err != ZM_CONTRACT_OK) { *out = ZM_NANF; return err; }
    *out = zm_sqrtf(x);
    return ZM_CONTRACT_OK;
}

static inline zm_u32 zm_expf_checked(float x, float *out) {
    zm_u32 err = zm_fp_env_check((zm_u32 *)0);
    if (err != ZM_CONTRACT_OK) { *out = ZM_NANF; return err; }
    *out = zm_expf(x);
    return ZM_CONTRACT_OK;
}

static inline zm_u32 zm_logf_checked(float x, float *out) {
    zm_u32 err = zm_fp_env_check((zm_u32 *)0);
    if (err != ZM_CONTRACT_OK) { *out = ZM_NANF; return err; }
    *out = zm_logf(x);
    return ZM_CONTRACT_OK;
}

static inline zm_u32 zm_sinf_checked(float x, float *out) {
    zm_u32 err = zm_fp_env_check((zm_u32 *)0);
    if (err != ZM_CONTRACT_OK) { *out = ZM_NANF; return err; }
    *out = zm_sinf(x);
    return ZM_CONTRACT_OK;
}

static inline zm_u32 zm_cosf_checked(float x, float *out) {
    zm_u32 err = zm_fp_env_check((zm_u32 *)0);
    if (err != ZM_CONTRACT_OK) { *out = ZM_NANF; return err; }
    *out = zm_cosf(x);
    return ZM_CONTRACT_OK;
}

static inline zm_u32 zm_atan2f_checked(float y, float x, float *out) {
    zm_u32 err = zm_fp_env_check((zm_u32 *)0);
    if (err != ZM_CONTRACT_OK) { *out = ZM_NANF; return err; }
    *out = zm_atan2f(y, x);
    return ZM_CONTRACT_OK;
}

#endif /* ZMATH_CR_CONTRACT_H */
