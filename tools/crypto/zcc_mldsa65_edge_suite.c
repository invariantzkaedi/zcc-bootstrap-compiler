/* SPDX-License-Identifier: MIT */
/* AXIOMARTYRIA SPHRAGIS IV — Standalone Freestanding C99 FIPS 204 ML-DSA-65 Sign + Verify Suite
 * Zero Imports, Zero libc, Flat Static Buffers, ZCC & Clang WASM32 Compatible.
 */
#include <stdint.h>

#define MLDSA_Q 8380417
#define MLDSA_D 13
#define MLDSA_N 256
#define MLDSA_K 6
#define MLDSA_L 5
#define MLDSA_ETA 4
#define MLDSA_GAMMA1 (1 << 19)
#define MLDSA_GAMMA2 ((MLDSA_Q - 1) / 32)
#define MLDSA_TAU 49
#define MLDSA_BETA 196
#define MLDSA_OMEGA 55
#define MLDSA_PKBYTES 1952
#define MLDSA_SKBYTES 4032
#define MLDSA_SIGBYTES 3309
#define MLDSA_RNDBYTES 32
#define MLDSA_CTILDE 48
#define MLDSA_TRBYTES 64
#define MLDSA_POLYW1_BYTES 128
#define MLDSA_POLYZ_BYTES 640
#define MLDSA_POLYETA_BYTES 128
#define MLDSA_POLYT0_BYTES 416
#define MLDSA_QINV 58728449U
#define ZCC_MSG_CAP 65536

/* Static WASM linear-memory I/O buffers */
static uint8_t g_pk[MLDSA_PKBYTES];
static uint8_t g_sk[MLDSA_SKBYTES];
static uint8_t g_rnd[MLDSA_RNDBYTES];
static uint8_t g_sig[MLDSA_SIGBYTES];
static uint8_t g_ctx[256];
static uint8_t g_msg[ZCC_MSG_CAP];

/* Flat global working buffers */
static uint64_t g_keccak_s[25];
static uint32_t g_keccak_pos;
static uint32_t g_keccak_rate;

static uint8_t g_rho[32];
static uint8_t g_key[32];
static uint8_t g_tr[64];
static uint8_t g_mu[64];
static uint8_t g_rhoprime_in[128];
static uint8_t g_rhoprime[64];
static uint8_t g_c_tilde[MLDSA_CTILDE];
static uint8_t g_c_tilde_prime[MLDSA_CTILDE];
static uint8_t g_c_in[64 + MLDSA_K * MLDSA_POLYW1_BYTES];
static uint8_t g_squeeze_buf[840];
static uint8_t g_y_buf[MLDSA_POLYZ_BYTES];

static int32_t g_z[MLDSA_L * MLDSA_N];
static int32_t g_h[MLDSA_K * MLDSA_N];
static int32_t g_cp[MLDSA_N];
static int32_t g_t1[MLDSA_N];
static int32_t g_mat_ij[MLDSA_N];
static int32_t g_w[MLDSA_N];
static int32_t g_tmp[MLDSA_N];
static int32_t g_w1[MLDSA_N];

/* Signing-specific flat global buffers */
static int32_t g_mat[MLDSA_K * MLDSA_L * MLDSA_N];
static int32_t g_s1[MLDSA_L * MLDSA_N];
static int32_t g_s2[MLDSA_K * MLDSA_N];
static int32_t g_t0[MLDSA_K * MLDSA_N];
static int32_t g_y[MLDSA_L * MLDSA_N];
static int32_t g_yhat[MLDSA_L * MLDSA_N];
static int32_t g_w0_vec[MLDSA_K * MLDSA_N];
static int32_t g_w1_vec[MLDSA_K * MLDSA_N];
static int32_t g_cs2[MLDSA_N];
static int32_t g_ct0[MLDSA_N];

static const uint64_t k_rndc[24] = {
    0x0000000000000001ULL, 0x0000000000008082ULL, 0x800000000000808aULL,
    0x8000000080008000ULL, 0x000000000000808bULL, 0x0000000080000001ULL,
    0x8000000080008081ULL, 0x8000000000008009ULL, 0x000000000000008aULL,
    0x0000000000000088ULL, 0x0000000080008009ULL, 0x000000008000000aULL,
    0x000000008000808bULL, 0x800000000000008bULL, 0x8000000000008089ULL,
    0x8000000000008003ULL, 0x8000000000008002ULL, 0x8000000000000080ULL,
    0x000000000000800aULL, 0x800000008000000aULL, 0x8000000080008081ULL,
    0x8000000000008080ULL, 0x0000000080000001ULL, 0x8000000080008008ULL
};

static const uint32_t k_rotc[24] = {
    1U, 3U, 6U, 10U, 15U, 21U, 28U, 36U, 45U, 55U, 2U, 14U,
    27U, 41U, 56U, 8U, 25U, 43U, 62U, 18U, 39U, 61U, 20U, 44U
};

static const uint32_t k_piln[24] = {
    10U, 7U, 11U, 17U, 18U, 3U, 5U, 16U, 8U, 21U, 24U, 4U,
    15U, 23U, 19U, 13U, 12U, 2U, 20U, 14U, 22U, 9U, 6U, 1U
};

static const int32_t mldsa_zetas[MLDSA_N] = {
           0,    25847, -2608894,  -518909,   237124,  -777960,  -876248,   466468,
     1826347,  2353451,  -359251, -2091905,  3119733, -2884855,  3111497,  2680103,
     2725464,  1024112, -1079900,  3585928,  -549488, -1119584,  2619752, -2108549,
    -2118186, -3859737, -1399561, -3277672,  1757237,   -19422,  4010497,   280005,
     2706023,    95776,  3077325,  3530437, -1661693, -3592148, -2537516,  3915439,
    -3861115, -3043716,  3574422, -2867647,  3539968,  -300467,  2348700,  -539299,
    -1699267, -1643818,  3505694, -3821735,  3507263, -2140649, -1600420,  3699596,
      811944,   531354,   954230,  3881043,  3900724, -2556880,  2071892, -2797779,
    -3930395, -1528703, -3677745, -3041255, -1452451,  3475950,  2176455, -1585221,
    -1257611,  1939314, -4083598, -1000202, -3190144, -3157330, -3632928,   126922,
     3412210,  -983419,  2147896,  2715295, -2967645, -3693493,  -411027, -2477047,
     -671102, -1228525,   -22981, -1308169,  -381987,  1349076,  1852771, -1430430,
    -3343383,   264944,   508951,  3097992,    44288, -1100098,   904516,  3958618,
    -3724342,    -8578,  1653064, -3249728,  2389356,  -210977,   759969, -1316856,
      189548, -3553272,  3159746, -1851402, -2409325,  -177440,  1315589,  1341330,
     1285669, -1584928,  -812732, -1439742, -3019102, -3881060, -3628969,  3839961,
     2091667,  3407706,  2316500,  3817976, -3342478,  2244091, -2446433, -3562462,
      266997,  2434439, -1235728,  3513181, -3520352, -3759364, -1197226, -3193378,
      900702,  1859098,   909542,   819034,   495491, -1613174,   -43260,  -522500,
     -655327, -3122442,  2031748,  3207046, -3556995,  -525098,  -768622, -3595838,
      342297,   286988, -2437823,  4108315,  3437287, -3342277,  1735879,   203044,
     2842341,  2691481, -2590150,  1265009,  4055324,  1247620,  2486353,  1595974,
    -3767016,  1250494,  2635921, -3548272, -2994039,  1869119,  1903435, -1050970,
    -1333058,  1237275, -3318210, -1430225,  -451100,  1312455,  3306115, -1962642,
    -1279661,  1917081, -2546312, -1374803,  1500165,   777191,  2235880,  3406031,
     -542412, -2831860, -1671176, -1846953, -2584293, -3724270,   594136, -3776993,
    -2013608,  2432395,  2454455,  -164721,  1957272,  3369112,   185531, -1207385,
    -3183426,   162844,  1616392,  3014001,   810149,  1652634, -3694233, -1799107,
    -3038916,  3523897,  3866901,   269760,  2213111,  -975884,  1717735,   472078,
     -426683,  1723600, -1803090,  1910376, -1667432, -1104333,  -260646, -3833893,
    -2939036, -2235985,  -420899, -2286327,   183443,  -976891,  1612842, -3545687,
     -554416,  3919660,   -48306, -1362209,  3937738,  1400424,  -846154,  1976782
};

static void wipe_bytes(void *ptr, uint32_t len) {
    volatile uint8_t *p = (volatile uint8_t *)ptr;
    uint32_t i;
    for (i = 0U; i < len; i++) {
        p[i] = 0U;
    }
}

static uint64_t k_rotl64(uint64_t x, uint32_t n) {
    return (x << n) | (x >> (64U - n));
}

static void keccak_f1600_global(void) {
    uint64_t bc[5];
    uint64_t c[5];
    uint64_t d[5];
    int round;
    int i;
    int j;
    for (round = 0; round < 24; round++) {
        for (i = 0; i < 5; i++) {
            bc[i] = g_keccak_s[i] ^ g_keccak_s[i + 5] ^ g_keccak_s[i + 10] ^ g_keccak_s[i + 15] ^ g_keccak_s[i + 20];
        }
        for (i = 0; i < 5; i++) {
            d[i] = bc[(i + 4) % 5] ^ k_rotl64(bc[(i + 1) % 5], 1U);
        }
        for (i = 0; i < 25; i++) {
            g_keccak_s[i] ^= d[i % 5];
        }
        uint64_t cur = g_keccak_s[1];
        for (i = 0; i < 24; i++) {
            uint32_t idx = k_piln[i];
            uint64_t tmp = g_keccak_s[idx];
            g_keccak_s[idx] = k_rotl64(cur, k_rotc[i]);
            cur = tmp;
        }
        for (j = 0; j < 25; j += 5) {
            for (i = 0; i < 5; i++) { c[i] = g_keccak_s[j + i]; }
            for (i = 0; i < 5; i++) {
                g_keccak_s[j + i] ^= (~c[(i + 1) % 5]) & c[(i + 2) % 5];
            }
        }
        g_keccak_s[0] ^= k_rndc[round];
    }
}

static void keccak_init_g(uint32_t rate) {
    uint32_t i;
    for (i = 0U; i < 25U; i++) { g_keccak_s[i] = 0ULL; }
    g_keccak_pos = 0U;
    g_keccak_rate = rate;
}

static void keccak_xor_byte(uint32_t pos, uint8_t b) {
    uint32_t lane = pos >> 3;
    uint32_t sh = (pos & 7U) * 8U;
    g_keccak_s[lane] ^= ((uint64_t)b) << sh;
}

static uint8_t keccak_get_byte(uint32_t pos) {
    uint32_t lane = pos >> 3;
    uint32_t sh = (pos & 7U) * 8U;
    return (uint8_t)((g_keccak_s[lane] >> sh) & 0xFFULL);
}

static void keccak_absorb_g(const uint8_t *in, uint32_t inlen) {
    uint32_t off = 0U;
    while (off < inlen) {
        keccak_xor_byte(g_keccak_pos, in[off]);
        g_keccak_pos++;
        off++;
        if (g_keccak_pos == g_keccak_rate) {
            keccak_f1600_global();
            g_keccak_pos = 0U;
        }
    }
}

static void keccak_finalize_g(uint8_t domain) {
    keccak_xor_byte(g_keccak_pos, domain);
    keccak_xor_byte(g_keccak_rate - 1U, 0x80U);
    keccak_f1600_global();
    g_keccak_pos = 0U;
}

static void keccak_squeeze_g(uint8_t *out, uint32_t outlen) {
    uint32_t off = 0U;
    while (off < outlen) {
        if (g_keccak_pos == g_keccak_rate) {
            keccak_f1600_global();
            g_keccak_pos = 0U;
        }
        out[off] = keccak_get_byte(g_keccak_pos);
        g_keccak_pos++;
        off++;
    }
}

static void shake256_one(uint8_t *out, uint32_t outlen, const uint8_t *in, uint32_t inlen) {
    keccak_init_g(136U);
    keccak_absorb_g(in, inlen);
    keccak_finalize_g(0x1FU);
    keccak_squeeze_g(out, outlen);
}

static int32_t mldsa_mont_red(int64_t a) {
    int32_t t = (int32_t)((uint32_t)a * MLDSA_QINV);
    return (int32_t)((a - (int64_t)t * (int64_t)MLDSA_Q) >> 32);
}

static int32_t mldsa_red32(int32_t a) {
    int32_t t = (a + (1 << 22)) >> 23;
    return a - t * MLDSA_Q;
}

static int32_t mldsa_caddq_s(int32_t a) {
    a += (a >> 31) & MLDSA_Q;
    return a;
}

static int32_t mldsa_decompose_s(int32_t *a0, int32_t a) {
    int32_t a1 = (a + 127) >> 7;
    a1 = (a1 * 1025 + (1 << 21)) >> 22;
    a1 &= 15;
    int32_t rem = a - a1 * 2 * MLDSA_GAMMA2;
    rem -= (((MLDSA_Q - 1) / 2 - rem) >> 31) & MLDSA_Q;
    *a0 = rem;
    return a1;
}

static uint32_t mldsa_make_hint_s(int32_t a0, int32_t a1) {
    if (a0 > MLDSA_GAMMA2 || a0 < -MLDSA_GAMMA2 || (a0 == -MLDSA_GAMMA2 && a1 != 0)) {
        return 1U;
    }
    return 0U;
}

static int32_t mldsa_use_hint_s(int32_t a, uint32_t hint) {
    int32_t a0 = 0;
    int32_t a1 = mldsa_decompose_s(&a0, a);
    if (hint == 0U) return a1;
    if (a0 > 0) return (a1 + 1) & 15;
    return (a1 - 1) & 15;
}

static void mldsa_ntt_flat(int32_t *a) {
    uint32_t k = 0U;
    uint32_t len;
    for (len = 128U; len > 0U; len >>= 1) {
        uint32_t start;
        for (start = 0U; start < (uint32_t)MLDSA_N; start = start + (len << 1)) {
            k++;
            int32_t zeta = mldsa_zetas[k];
            uint32_t j;
            for (j = start; j < start + len; j++) {
                int32_t t = mldsa_mont_red((int64_t)zeta * (int64_t)a[j + len]);
                a[j + len] = a[j] - t;
                a[j] = a[j] + t;
            }
        }
    }
}

static void mldsa_invntt_flat(int32_t *a) {
    const int32_t f = 41978;
    uint32_t k = 256U;
    uint32_t len;
    for (len = 1U; len < (uint32_t)MLDSA_N; len <<= 1) {
        uint32_t start;
        for (start = 0U; start < (uint32_t)MLDSA_N; start = start + (len << 1)) {
            k--;
            int32_t zeta = -mldsa_zetas[k];
            uint32_t j;
            for (j = start; j < start + len; j++) {
                int32_t t = a[j];
                a[j] = t + a[j + len];
                a[j + len] = mldsa_mont_red((int64_t)zeta * (int64_t)(t - a[j + len]));
            }
        }
    }
    uint32_t j;
    for (j = 0U; j < (uint32_t)MLDSA_N; j++) {
        a[j] = mldsa_mont_red((int64_t)f * (int64_t)a[j]);
    }
}

static void poly_uniform_flat(int32_t *a, const uint8_t *seed, uint16_t nonce) {
    uint8_t ext[34];
    uint32_t i;
    for (i = 0U; i < 32U; i++) { ext[i] = seed[i]; }
    ext[32] = (uint8_t)(nonce & 0xFFU);
    ext[33] = (uint8_t)((nonce >> 8) & 0xFFU);

    keccak_init_g(168U);
    keccak_absorb_g(ext, 34U);
    keccak_finalize_g(0x1FU);

    keccak_squeeze_g(g_squeeze_buf, 840U);
    uint32_t pos = 0U;
    uint32_t ctr = 0U;
    while (ctr < (uint32_t)MLDSA_N) {
        if (pos + 3U > 840U) {
            keccak_squeeze_g(g_squeeze_buf, 840U);
            pos = 0U;
        }
        uint32_t t = (uint32_t)g_squeeze_buf[pos] | ((uint32_t)g_squeeze_buf[pos + 1U] << 8) | ((uint32_t)g_squeeze_buf[pos + 2U] << 16);
        t &= 0x7FFFFFU;
        pos += 3U;
        if (t < (uint32_t)MLDSA_Q) {
            a[ctr] = (int32_t)t;
            ctr++;
        }
    }
}

static void poly_uniform_gamma1_flat(int32_t *a, const uint8_t *seed, uint16_t nonce) {
    uint8_t ext[66];
    uint32_t i;
    for (i = 0U; i < 64U; i++) { ext[i] = seed[i]; }
    ext[64] = (uint8_t)(nonce & 0xFFU);
    ext[65] = (uint8_t)((nonce >> 8) & 0xFFU);

    shake256_one(g_y_buf, (uint32_t)MLDSA_POLYZ_BYTES, ext, 66U);
    for (i = 0U; i < (uint32_t)(MLDSA_N / 2); i++) {
        uint32_t t0 = (uint32_t)g_y_buf[5U * i + 0U] |
                      ((uint32_t)g_y_buf[5U * i + 1U] << 8) |
                      (((uint32_t)g_y_buf[5U * i + 2U] & 0x0FU) << 16);
        uint32_t t1 = ((uint32_t)g_y_buf[5U * i + 2U] >> 4) |
                      ((uint32_t)g_y_buf[5U * i + 3U] << 4) |
                      ((uint32_t)g_y_buf[5U * i + 4U] << 12);
        a[2U * i + 0U] = MLDSA_GAMMA1 - (int32_t)t0;
        a[2U * i + 1U] = MLDSA_GAMMA1 - (int32_t)t1;
    }
    wipe_bytes(ext, 66U);
}

static void poly_challenge_flat(int32_t *c, const uint8_t *seed) {
    uint8_t buf[136];
    keccak_init_g(136U);
    keccak_absorb_g(seed, (uint32_t)MLDSA_CTILDE);
    keccak_finalize_g(0x1FU);
    keccak_squeeze_g(buf, 136U);

    uint64_t signs = 0ULL;
    int i;
    for (i = 0; i < 8; i++) {
        signs |= ((uint64_t)buf[i]) << (8U * (uint32_t)i);
    }
    for (i = 0; i < MLDSA_N; i++) { c[i] = 0; }
    uint32_t pos = 8U;
    for (i = MLDSA_N - MLDSA_TAU; i < MLDSA_N; i++) {
        uint8_t b = 255U;
        for (;;) {
            if (pos >= 136U) {
                keccak_squeeze_g(buf, 136U);
                pos = 0U;
            }
            b = buf[pos];
            pos++;
            if ((int32_t)b <= i) break;
        }
        c[i] = c[b];
        c[b] = 1 - 2 * (int32_t)(signs & 1ULL);
        signs >>= 1;
    }
}

static void polyeta_unpack_flat(int32_t *r, const uint8_t *a) {
    int i;
    for (i = 0; i < MLDSA_N / 2; i++) {
        uint8_t t0 = a[i] & 0x0FU;
        uint8_t t1 = a[i] >> 4;
        r[2 * i + 0] = MLDSA_ETA - (int32_t)t0;
        r[2 * i + 1] = MLDSA_ETA - (int32_t)t1;
    }
}

static void polyt0_unpack_flat(int32_t *r, const uint8_t *a) {
    int i;
    for (i = 0; i < MLDSA_N / 8; i++) {
        const uint8_t *p = a + 13 * i;
        uint32_t t[8];
        t[0] = ((uint32_t)p[0] | ((uint32_t)p[1] << 8)) & 0x1FFFU;
        t[1] = (((uint32_t)p[1] >> 5) | ((uint32_t)p[2] << 3) | ((uint32_t)p[3] << 11)) & 0x1FFFU;
        t[2] = (((uint32_t)p[3] >> 2) | ((uint32_t)p[4] << 6)) & 0x1FFFU;
        t[3] = (((uint32_t)p[4] >> 7) | ((uint32_t)p[5] << 1) | ((uint32_t)p[6] << 9)) & 0x1FFFU;
        t[4] = (((uint32_t)p[6] >> 4) | ((uint32_t)p[7] << 4) | ((uint32_t)p[8] << 12)) & 0x1FFFU;
        t[5] = (((uint32_t)p[8] >> 1) | ((uint32_t)p[9] << 7)) & 0x1FFFU;
        t[6] = (((uint32_t)p[9] >> 6) | ((uint32_t)p[10] << 2) | ((uint32_t)p[11] << 10)) & 0x1FFFU;
        t[7] = (((uint32_t)p[11] >> 3) | ((uint32_t)p[12] << 5)) & 0x1FFFU;
        int j;
        for (j = 0; j < 8; j++) {
            r[8 * i + j] = (1 << (MLDSA_D - 1)) - (int32_t)t[j];
        }
    }
}

static void unpack_sk_flat(void) {
    uint32_t off = 0U;
    uint32_t i;
    for (i = 0U; i < 32U; i++) { g_rho[i] = g_sk[off + i]; }
    off += 32U;
    for (i = 0U; i < 32U; i++) { g_key[i] = g_sk[off + i]; }
    off += 32U;
    for (i = 0U; i < (uint32_t)MLDSA_TRBYTES; i++) { g_tr[i] = g_sk[off + i]; }
    off += (uint32_t)MLDSA_TRBYTES;
    for (i = 0U; i < (uint32_t)MLDSA_L; i++) {
        polyeta_unpack_flat(g_s1 + i * MLDSA_N, g_sk + off);
        off += (uint32_t)MLDSA_POLYETA_BYTES;
    }
    for (i = 0U; i < (uint32_t)MLDSA_K; i++) {
        polyeta_unpack_flat(g_s2 + i * MLDSA_N, g_sk + off);
        off += (uint32_t)MLDSA_POLYETA_BYTES;
    }
    for (i = 0U; i < (uint32_t)MLDSA_K; i++) {
        polyt0_unpack_flat(g_t0 + i * MLDSA_N, g_sk + off);
        off += (uint32_t)MLDSA_POLYT0_BYTES;
    }
}

static void pack_sig_flat(void) {
    int i;
    for (i = 0; i < MLDSA_CTILDE; i++) { g_sig[i] = g_c_tilde[i]; }
    uint32_t off = (uint32_t)MLDSA_CTILDE;
    for (i = 0; i < MLDSA_L; i++) {
        const int32_t *zi = g_z + i * MLDSA_N;
        uint8_t *r = g_sig + off;
        int j;
        for (j = 0; j < MLDSA_N / 2; j++) {
            uint32_t t0 = (uint32_t)(MLDSA_GAMMA1 - zi[2 * j + 0]);
            uint32_t t1 = (uint32_t)(MLDSA_GAMMA1 - zi[2 * j + 1]);
            r[5 * j + 0] = (uint8_t)(t0);
            r[5 * j + 1] = (uint8_t)(t0 >> 8);
            r[5 * j + 2] = (uint8_t)((t0 >> 16) | (t1 << 4));
            r[5 * j + 3] = (uint8_t)(t1 >> 4);
            r[5 * j + 4] = (uint8_t)(t1 >> 12);
        }
        off += (uint32_t)MLDSA_POLYZ_BYTES;
    }
    uint8_t *hp = g_sig + off;
    for (i = 0; i < MLDSA_OMEGA + MLDSA_K; i++) { hp[i] = 0U; }
    uint32_t k = 0U;
    for (i = 0; i < MLDSA_K; i++) {
        const int32_t *hi = g_h + i * MLDSA_N;
        int j;
        for (j = 0; j < MLDSA_N; j++) {
            if (hi[j] != 0) {
                hp[k] = (uint8_t)j;
                k++;
            }
        }
        hp[MLDSA_OMEGA + i] = (uint8_t)k;
    }
}

static int unpack_sig_flat(void) {
    int i;
    for (i = 0; i < MLDSA_CTILDE; i++) { g_c_tilde[i] = g_sig[i]; }
    uint32_t off = (uint32_t)MLDSA_CTILDE;
    for (i = 0; i < MLDSA_L; i++) {
        int j;
        int32_t *zi = g_z + i * MLDSA_N;
        const uint8_t *a = g_sig + off;
        for (j = 0; j < MLDSA_N / 2; j++) {
            uint32_t t0 = (uint32_t)a[5 * j + 0] | ((uint32_t)a[5 * j + 1] << 8) | (((uint32_t)a[5 * j + 2] & 0x0FU) << 16);
            uint32_t t1 = ((uint32_t)a[5 * j + 2] >> 4) | ((uint32_t)a[5 * j + 3] << 4) | ((uint32_t)a[5 * j + 4] << 12);
            zi[2 * j + 0] = MLDSA_GAMMA1 - (int32_t)t0;
            zi[2 * j + 1] = MLDSA_GAMMA1 - (int32_t)t1;
        }
        off += (uint32_t)MLDSA_POLYZ_BYTES;
    }
    const uint8_t *hp = g_sig + off;
    uint32_t k = 0U;
    for (i = 0; i < MLDSA_K; i++) {
        int j;
        int32_t *hi = g_h + i * MLDSA_N;
        for (j = 0; j < MLDSA_N; j++) { hi[j] = 0; }
        uint32_t limit = hp[MLDSA_OMEGA + i];
        if (limit < k || limit > (uint32_t)MLDSA_OMEGA) return -1;
        uint32_t p;
        for (p = k; p < limit; p++) {
            if (p > k && hp[p] <= hp[p - 1U]) return -1;
            hi[hp[p]] = 1;
        }
        k = limit;
    }
    uint32_t zj;
    for (zj = k; zj < (uint32_t)MLDSA_OMEGA; zj++) {
        if (hp[zj] != 0U) return -1;
    }
    return 0;
}

static int chknorm_vec(const int32_t *a, int n, int32_t bound) {
    int i;
    for (i = 0; i < n; i++) {
        int32_t v = a[i];
        int32_t t = v >> 31;
        v = v - (t & (2 * v));
        if (v >= bound) return 1;
    }
    return 0;
}

static void unpack_t1_row(int row) {
    const uint8_t *a = g_pk + 32 + row * 320;
    int i;
    for (i = 0; i < MLDSA_N / 4; i++) {
        g_t1[4 * i + 0] = (int32_t)(((uint32_t)a[5 * i + 0] >> 0) | ((uint32_t)a[5 * i + 1] << 8)) & 0x3FF;
        g_t1[4 * i + 1] = (int32_t)(((uint32_t)a[5 * i + 1] >> 2) | ((uint32_t)a[5 * i + 2] << 6)) & 0x3FF;
        g_t1[4 * i + 2] = (int32_t)(((uint32_t)a[5 * i + 2] >> 4) | ((uint32_t)a[5 * i + 3] << 4)) & 0x3FF;
        g_t1[4 * i + 3] = (int32_t)(((uint32_t)a[5 * i + 3] >> 6) | ((uint32_t)a[5 * i + 4] << 2)) & 0x3FF;
    }
}

#ifdef __wasm__
#define WASM_EXPORT(name) __attribute__((export_name(name)))
#else
#define WASM_EXPORT(name)
#endif

WASM_EXPORT("zcc_wasm_pk_ptr")
uint32_t zcc_wasm_pk_ptr(void) { return (uint32_t)(uintptr_t)g_pk; }

WASM_EXPORT("zcc_wasm_sk_ptr")
uint32_t zcc_wasm_sk_ptr(void) { return (uint32_t)(uintptr_t)g_sk; }

WASM_EXPORT("zcc_wasm_rnd_ptr")
uint32_t zcc_wasm_rnd_ptr(void) { return (uint32_t)(uintptr_t)g_rnd; }

WASM_EXPORT("zcc_wasm_sig_ptr")
uint32_t zcc_wasm_sig_ptr(void) { return (uint32_t)(uintptr_t)g_sig; }

WASM_EXPORT("zcc_wasm_ctx_ptr")
uint32_t zcc_wasm_ctx_ptr(void) { return (uint32_t)(uintptr_t)g_ctx; }

WASM_EXPORT("zcc_wasm_msg_ptr")
uint32_t zcc_wasm_msg_ptr(void) { return (uint32_t)(uintptr_t)g_msg; }

WASM_EXPORT("zcc_wasm_msg_cap")
uint32_t zcc_wasm_msg_cap(void) { return (uint32_t)ZCC_MSG_CAP; }

WASM_EXPORT("zcc_wasm_verify_ctx")
int32_t zcc_wasm_verify_ctx(int32_t msg_len, int32_t ctx_len) {
    if (msg_len < 0 || msg_len > ZCC_MSG_CAP || ctx_len < 0 || ctx_len > 255) {
        return -10;
    }
    if (unpack_sig_flat() != 0) {
        return -11;
    }
    if (chknorm_vec(g_z, MLDSA_L * MLDSA_N, MLDSA_GAMMA1 - MLDSA_BETA) != 0) {
        return -12;
    }

    int i;
    for (i = 0; i < 32; i++) { g_rho[i] = g_pk[i]; }

    shake256_one(g_tr, (uint32_t)MLDSA_TRBYTES, g_pk, (uint32_t)MLDSA_PKBYTES);

    uint8_t prefix[2];
    prefix[0] = 0x00U;
    prefix[1] = (uint8_t)ctx_len;
    keccak_init_g(136U);
    keccak_absorb_g(g_tr, (uint32_t)MLDSA_TRBYTES);
    keccak_absorb_g(prefix, 2U);
    if (ctx_len > 0) { keccak_absorb_g(g_ctx, (uint32_t)ctx_len); }
    if (msg_len > 0) { keccak_absorb_g(g_msg, (uint32_t)msg_len); }
    keccak_finalize_g(0x1FU);
    keccak_squeeze_g(g_mu, 64U);

    poly_challenge_flat(g_cp, g_c_tilde);
    mldsa_ntt_flat(g_cp);

    for (i = 0; i < MLDSA_L; i++) {
        mldsa_ntt_flat(g_z + i * MLDSA_N);
    }

    for (i = 0; i < 64; i++) { g_c_in[i] = g_mu[i]; }

    for (i = 0; i < MLDSA_K; i++) {
        int j;
        int k;
        for (k = 0; k < MLDSA_N; k++) { g_w[k] = 0; }
        for (j = 0; j < MLDSA_L; j++) {
            poly_uniform_flat(g_mat_ij, g_rho, (uint16_t)(((uint32_t)i << 8) + (uint32_t)j));
            const int32_t *zj = g_z + j * MLDSA_N;
            for (k = 0; k < MLDSA_N; k++) {
                g_tmp[k] = mldsa_mont_red((int64_t)g_mat_ij[k] * (int64_t)zj[k]);
                g_w[k] += g_tmp[k];
            }
        }
        unpack_t1_row(i);
        for (k = 0; k < MLDSA_N; k++) { g_t1[k] <<= MLDSA_D; }
        mldsa_ntt_flat(g_t1);
        for (k = 0; k < MLDSA_N; k++) {
            g_tmp[k] = mldsa_mont_red((int64_t)g_cp[k] * (int64_t)g_t1[k]);
            g_w[k] = mldsa_red32(g_w[k] - g_tmp[k]);
        }
        mldsa_invntt_flat(g_w);
        for (k = 0; k < MLDSA_N; k++) {
            g_w[k] = mldsa_caddq_s(g_w[k]);
        }
        const int32_t *hi = g_h + i * MLDSA_N;
        for (k = 0; k < MLDSA_N; k++) {
            g_w1[k] = mldsa_use_hint_s(g_w[k], (uint32_t)hi[k]);
        }
        uint8_t *w1p = g_c_in + 64 + i * MLDSA_POLYW1_BYTES;
        for (k = 0; k < MLDSA_N / 2; k++) {
            w1p[k] = (uint8_t)(g_w1[2 * k] | (g_w1[2 * k + 1] << 4));
        }
    }

    shake256_one(g_c_tilde_prime, (uint32_t)MLDSA_CTILDE, g_c_in, (uint32_t)(64 + MLDSA_K * MLDSA_POLYW1_BYTES));

    uint32_t diff = 0U;
    for (i = 0; i < MLDSA_CTILDE; i++) {
        diff |= (uint32_t)(g_c_tilde[i] ^ g_c_tilde_prime[i]);
    }
    return (diff == 0U) ? 0 : -1;
}

WASM_EXPORT("zcc_wasm_sign_ctx")
int32_t zcc_wasm_sign_ctx(int32_t msg_len, int32_t ctx_len) {
    if (msg_len < 0 || msg_len > ZCC_MSG_CAP || ctx_len < 0 || ctx_len > 255) {
        return -10;
    }
    unpack_sk_flat();

    uint8_t prefix[2];
    prefix[0] = 0x00U;
    prefix[1] = (uint8_t)ctx_len;
    keccak_init_g(136U);
    keccak_absorb_g(g_tr, (uint32_t)MLDSA_TRBYTES);
    keccak_absorb_g(prefix, 2U);
    if (ctx_len > 0) { keccak_absorb_g(g_ctx, (uint32_t)ctx_len); }
    if (msg_len > 0) { keccak_absorb_g(g_msg, (uint32_t)msg_len); }
    keccak_finalize_g(0x1FU);
    keccak_squeeze_g(g_mu, 64U);

    int i;
    for (i = 0; i < 32; i++) { g_rhoprime_in[i] = g_key[i]; }
    for (i = 0; i < 32; i++) { g_rhoprime_in[32 + i] = g_rnd[i]; }
    for (i = 0; i < 64; i++) { g_rhoprime_in[64 + i] = g_mu[i]; }
    shake256_one(g_rhoprime, 64U, g_rhoprime_in, 128U);

    for (i = 0; i < MLDSA_K; i++) {
        int j;
        for (j = 0; j < MLDSA_L; j++) {
            poly_uniform_flat(g_mat + (i * MLDSA_L + j) * MLDSA_N, g_rho, (uint16_t)(((uint32_t)i << 8) + (uint32_t)j));
        }
    }
    for (i = 0; i < MLDSA_L; i++) { mldsa_ntt_flat(g_s1 + i * MLDSA_N); }
    for (i = 0; i < MLDSA_K; i++) {
        mldsa_ntt_flat(g_s2 + i * MLDSA_N);
        mldsa_ntt_flat(g_t0 + i * MLDSA_N);
    }
    for (i = 0; i < 64; i++) { g_c_in[i] = g_mu[i]; }

    uint32_t nonce = 0U;
    int32_t rc = -1;
    while (nonce < 65000U) {
        for (i = 0; i < MLDSA_L; i++) {
            poly_uniform_gamma1_flat(g_y + i * MLDSA_N, g_rhoprime, (uint16_t)nonce);
            nonce++;
            int k;
            const int32_t *yi = g_y + i * MLDSA_N;
            int32_t *yhi = g_yhat + i * MLDSA_N;
            for (k = 0; k < MLDSA_N; k++) { yhi[k] = yi[k]; }
            mldsa_ntt_flat(yhi);
        }

        for (i = 0; i < MLDSA_K; i++) {
            int j;
            int k;
            for (k = 0; k < MLDSA_N; k++) { g_w[k] = 0; }
            for (j = 0; j < MLDSA_L; j++) {
                const int32_t *mat_ij = g_mat + (i * MLDSA_L + j) * MLDSA_N;
                const int32_t *yhj = g_yhat + j * MLDSA_N;
                for (k = 0; k < MLDSA_N; k++) {
                    g_w[k] += mldsa_mont_red((int64_t)mat_ij[k] * (int64_t)yhj[k]);
                }
            }
            for (k = 0; k < MLDSA_N; k++) { g_w[k] = mldsa_red32(g_w[k]); }
            mldsa_invntt_flat(g_w);
            for (k = 0; k < MLDSA_N; k++) { g_w[k] = mldsa_caddq_s(g_w[k]); }
            int32_t *w0i = g_w0_vec + i * MLDSA_N;
            int32_t *w1i = g_w1_vec + i * MLDSA_N;
            for (k = 0; k < MLDSA_N; k++) {
                w1i[k] = mldsa_decompose_s(&w0i[k], g_w[k]);
            }
            uint8_t *w1p = g_c_in + 64 + i * MLDSA_POLYW1_BYTES;
            for (k = 0; k < MLDSA_N / 2; k++) {
                w1p[k] = (uint8_t)(w1i[2 * k] | (w1i[2 * k + 1] << 4));
            }
        }

        shake256_one(g_c_tilde, (uint32_t)MLDSA_CTILDE, g_c_in, (uint32_t)(64 + MLDSA_K * MLDSA_POLYW1_BYTES));

        poly_challenge_flat(g_cp, g_c_tilde);
        mldsa_ntt_flat(g_cp);

        int rejected = 0;
        for (i = 0; i < MLDSA_L; i++) {
            int k;
            const int32_t *s1i = g_s1 + i * MLDSA_N;
            const int32_t *yi = g_y + i * MLDSA_N;
            int32_t *zi = g_z + i * MLDSA_N;
            for (k = 0; k < MLDSA_N; k++) {
                zi[k] = mldsa_mont_red((int64_t)g_cp[k] * (int64_t)s1i[k]);
            }
            mldsa_invntt_flat(zi);
            for (k = 0; k < MLDSA_N; k++) {
                zi[k] = mldsa_red32(zi[k] + yi[k]);
            }
            if (chknorm_vec(zi, MLDSA_N, MLDSA_GAMMA1 - MLDSA_BETA) != 0) {
                rejected = 1;
                break;
            }
        }
        if (rejected) continue;

        for (i = 0; i < MLDSA_K; i++) {
            int k;
            const int32_t *s2i = g_s2 + i * MLDSA_N;
            int32_t *w0i = g_w0_vec + i * MLDSA_N;
            for (k = 0; k < MLDSA_N; k++) {
                g_cs2[k] = mldsa_mont_red((int64_t)g_cp[k] * (int64_t)s2i[k]);
            }
            mldsa_invntt_flat(g_cs2);
            for (k = 0; k < MLDSA_N; k++) {
                w0i[k] = mldsa_red32(w0i[k] - g_cs2[k]);
            }
            if (chknorm_vec(w0i, MLDSA_N, MLDSA_GAMMA2 - MLDSA_BETA) != 0) {
                rejected = 1;
                break;
            }
        }
        if (rejected) continue;

        uint32_t hint_weight = 0U;
        for (i = 0; i < MLDSA_K; i++) {
            int k;
            const int32_t *t0i = g_t0 + i * MLDSA_N;
            const int32_t *w1i = g_w1_vec + i * MLDSA_N;
            int32_t *w0i = g_w0_vec + i * MLDSA_N;
            int32_t *hi = g_h + i * MLDSA_N;
            for (k = 0; k < MLDSA_N; k++) {
                g_ct0[k] = mldsa_mont_red((int64_t)g_cp[k] * (int64_t)t0i[k]);
            }
            mldsa_invntt_flat(g_ct0);
            for (k = 0; k < MLDSA_N; k++) {
                g_ct0[k] = mldsa_red32(g_ct0[k]);
            }
            if (chknorm_vec(g_ct0, MLDSA_N, MLDSA_GAMMA2) != 0) {
                rejected = 1;
                break;
            }
            for (k = 0; k < MLDSA_N; k++) {
                w0i[k] += g_ct0[k];
                uint32_t bit = mldsa_make_hint_s(w0i[k], w1i[k]);
                hi[k] = (int32_t)bit;
                hint_weight += bit;
            }
        }
        if (rejected || hint_weight > (uint32_t)MLDSA_OMEGA) continue;

        pack_sig_flat();
        rc = 0;
        break;
    }

    wipe_bytes(g_sk, (uint32_t)sizeof(g_sk));
    wipe_bytes(g_rnd, (uint32_t)sizeof(g_rnd));
    wipe_bytes(g_key, (uint32_t)sizeof(g_key));
    wipe_bytes(g_rhoprime_in, (uint32_t)sizeof(g_rhoprime_in));
    wipe_bytes(g_rhoprime, (uint32_t)sizeof(g_rhoprime));
    wipe_bytes(g_s1, (uint32_t)sizeof(g_s1));
    wipe_bytes(g_s2, (uint32_t)sizeof(g_s2));
    wipe_bytes(g_t0, (uint32_t)sizeof(g_t0));
    wipe_bytes(g_y, (uint32_t)sizeof(g_y));
    wipe_bytes(g_yhat, (uint32_t)sizeof(g_yhat));
    wipe_bytes(g_y_buf, (uint32_t)sizeof(g_y_buf));
    wipe_bytes(g_w0_vec, (uint32_t)sizeof(g_w0_vec));
    wipe_bytes(g_cs2, (uint32_t)sizeof(g_cs2));
    wipe_bytes(g_ct0, (uint32_t)sizeof(g_ct0));
    wipe_bytes(g_keccak_s, (uint32_t)sizeof(g_keccak_s));
    return rc;
}
