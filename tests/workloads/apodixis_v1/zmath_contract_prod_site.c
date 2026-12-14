/* SPDX-License-Identifier: MIT */
/* tests/workloads/apodixis_v1/zmath_contract_prod_site.c
 * Production call-site integration exercising include/zmath_cr_contract.h
 * under both ZCC and GCC without modifying frozen G19 MNEMOSYNE files.
 */
#include <stdio.h>
#include <string.h>
#include "../../../include/zmath_cr_contract.h"

static void write_mxcsr(zm_u32 csr) {
    unsigned int v = (unsigned int)csr;
    __asm__ volatile("ldmxcsr %0" : : "m"(v));
}

int main(int argc, char **argv) {
    zm_u32 orig_csr = zm_read_mxcsr();
    zm_u32 err = zm_fp_env_check((zm_u32 *)0);
    float out_v = 0.0f;
    double hi = 0.0, lo = 0.0;

    if (argc > 1) {
        const char *mode = argv[1];
        if (strcmp(mode, "--nc-ftz") == 0) {
            write_mxcsr((orig_csr & ~0x8000u) | 0x8000u);
            err = zm_sinf_checked(1.25f, &out_v);
            write_mxcsr(orig_csr);
            printf("NC_FTZ err=%u rejected=%d\n", err, (err & ZM_CONTRACT_ERR_FTZ) != 0u);
            return ((err & ZM_CONTRACT_ERR_FTZ) != 0u) ? 1 : 0;
        }
        if (strcmp(mode, "--nc-daz") == 0) {
            write_mxcsr((orig_csr & ~0x0040u) | 0x0040u);
            err = zm_logf_checked(1.25f, &out_v);
            write_mxcsr(orig_csr);
            printf("NC_DAZ err=%u rejected=%d\n", err, (err & ZM_CONTRACT_ERR_DAZ) != 0u);
            return ((err & ZM_CONTRACT_ERR_DAZ) != 0u) ? 1 : 0;
        }
        if (strcmp(mode, "--nc-rnd") == 0) {
            write_mxcsr((orig_csr & ~0x6000u) | 0x2000u); /* FE_DOWNWARD */
            err = zm_expf_checked(0.75f, &out_v);
            write_mxcsr(orig_csr);
            printf("NC_RND err=%u rejected=%d\n", err, (err & ZM_CONTRACT_ERR_ROUNDING) != 0u);
            return ((err & ZM_CONTRACT_ERR_ROUNDING) != 0u) ? 1 : 0;
        }
        if (strcmp(mode, "--nc-underflow") == 0) {
            /* 2^-970 < 2^-969 triggers Dekker splitting underflow guard */
            err = zm_two_prod_checked(zm_u2d(0x0350000000000000ULL), 1.25, &hi, &lo);
            printf("NC_UNDERFLOW err=%u rejected=%d\n", err, (err & ZM_CONTRACT_ERR_UNDERFLOW) != 0u);
            return ((err & ZM_CONTRACT_ERR_UNDERFLOW) != 0u) ? 1 : 0;
        }
        if (strcmp(mode, "--nc-overflow") == 0) {
            /* 2^997 > 2^996 triggers Veltkamp split overflow guard */
            err = zm_two_prod_checked(zm_u2d(0x7e40000000000000ULL), 1.25, &hi, &lo);
            printf("NC_OVERFLOW err=%u rejected=%d\n", err, (err & ZM_CONTRACT_ERR_OVERFLOW) != 0u);
            return ((err & ZM_CONTRACT_ERR_OVERFLOW) != 0u) ? 1 : 0;
        }
    }

    if (err != ZM_CONTRACT_OK) {
        printf("CONTRACT_ENV_FAIL err=%u csr=0x%08x\n", err, orig_csr);
        return 2;
    }

    /* Production kernel slice: quantum evolution + TMD cases + EFT bounds */
    static const zm_u32 test_u[12] = {
        0x3fa00000u, /* 1.25f */
        0x3f800001u, /* 1 + eps */
        0x4342c75du, /* historical 194.77876f trap */
        0x43000000u, /* 128.0f Cody-Waite / Payne-Hanek seam */
        0x43000001u, /* just above 128.0f */
        0x3e89f482u, /* logf TMD point neighborhood */
        0x42b17218u, /* expf overflow edge */
        0xc2cff1b5u, /* expf underflow edge */
        0x00400000u, /* binary32 subnormal */
        0x7f7fffffu, /* FLT_MAX */
        0x3d000000u, /* small 0.03125f */
        0xbf800000u  /* -1.0f */
    };

    zm_u64 acc = 0ULL;
    int i;
    for (i = 0; i < 12; i++) {
        float x = zm_u2f(test_u[i]);
        float s = 0.0f, c = 0.0f, e_v = 0.0f, l_v = 0.0f, q_v = 0.0f, a_v = 0.0f;
        if (zm_sinf_checked(x, &s) != ZM_CONTRACT_OK) return 3;
        if (zm_cosf_checked(x, &c) != ZM_CONTRACT_OK) return 4;
        if (zm_expf_checked(x, &e_v) != ZM_CONTRACT_OK) return 5;
        if (zm_logf_checked(x, &l_v) != ZM_CONTRACT_OK) return 6;
        if (zm_sqrtf_checked(x, &q_v) != ZM_CONTRACT_OK) return 7;
        if (zm_atan2f_checked(s, c, &a_v) != ZM_CONTRACT_OK) return 8;
        printf("VEC[%02d] in=0x%08x sin=0x%08x cos=0x%08x exp=0x%08x log=0x%08x sqrt=0x%08x atan2=0x%08x\n",
               i, test_u[i], zm_f2u(s), zm_f2u(c), zm_f2u(e_v), zm_f2u(l_v), zm_f2u(q_v), zm_f2u(a_v));
        acc ^= ((zm_u64)zm_f2u(s) << 32) | (zm_u64)zm_f2u(c);
    }

    /* Boundary EFT checks inside valid domain */
    if (zm_two_sum_checked(1.0, 1e-16, &hi, &lo) != ZM_CONTRACT_OK) return 9;
    if (zm_two_prod_checked(zm_u2d(0x0360000000000000ULL), 1.0, &hi, &lo) != ZM_CONTRACT_OK) return 10; /* exact 2^-969 */
    if (zm_two_prod_checked(zm_u2d(0x7e20000000000000ULL), 1.0, &hi, &lo) != ZM_CONTRACT_OK) return 11; /* exact 2^995 */
    if (zm_two_prod_checked(zm_u2d(0x0350000000000000ULL), 1.25, &hi, &lo) != ZM_CONTRACT_ERR_UNDERFLOW) return 12;
    if (zm_two_prod_checked(zm_u2d(0x7e30000000000000ULL), 1.0, &hi, &lo) != ZM_CONTRACT_ERR_OVERFLOW) return 13;

    printf("ZMATH_CONTRACT_PROD_PASS csr=0x%08x acc=0x%016llx\n", orig_csr, (unsigned long long)acc);
    return 0;
}
