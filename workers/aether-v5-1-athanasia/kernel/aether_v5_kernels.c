/* SPDX-License-Identifier: MIT */
/* ZKAEDI AETHER v4.0 ("PANTODYNAMIS OMEGA") — 17 Freestanding Zero-Import C99 Kernels */
#ifndef AETHER_V4_KERNELS_C
#define AETHER_V4_KERNELS_C

#ifndef AETHER_USE_SIMD128
#define AETHER_USE_SIMD128 0
#endif

typedef signed char        aether_i8;
typedef unsigned char      aether_u8;
typedef short              aether_i16;
typedef int                aether_i32;
typedef unsigned int       aether_u32;
typedef long long          aether_i64;
typedef unsigned long long aether_u64;

typedef union {
    float      f;
    aether_u32 u;
} aether_f32u;

#if defined(AETHER_WASM) && (AETHER_USE_SIMD128 == 1)
void __zcc_wasm_i32x4_splat_mem(void *dst, int val);
void __zcc_wasm_i32x4_add_mem(void *dst, const void *a, const void *b);
void __zcc_wasm_i32x4_dot_i16x8_s_mem(void *dst, const void *a, const void *b);
int  __zcc_wasm_i32x4_extract_lane_mem(const void *src, int lane);
#endif

#define AETHER_VEC_CAP     4096
#define AETHER_MANDEL_CAP  4096
#define AETHER_HAMIL_CAP   1024
#define AETHER_FFT_CAP     256
#define AETHER_MAT_CAP     1024
#define AETHER_IV_CAP      512

static float      g_a[AETHER_VEC_CAP];
static float      g_b[AETHER_VEC_CAP];
static float      g_c[AETHER_VEC_CAP];
static float      g_out[AETHER_VEC_CAP];
static float      g_state_v[AETHER_HAMIL_CAP];
static float      g_state_w[AETHER_HAMIL_CAP];
static float      g_tmp[AETHER_HAMIL_CAP];
static float      g_tmp2[AETHER_HAMIL_CAP];
static float      g_wave_prev[AETHER_HAMIL_CAP];
static float      g_wave_curr[AETHER_HAMIL_CAP];
static float      g_wave_next[AETHER_HAMIL_CAP];
static float      g_nbody_state[256];
static aether_i16 g_i16_a[AETHER_VEC_CAP];
static aether_i16 g_i16_b[AETHER_VEC_CAP];
static aether_u8  g_hash_buf[AETHER_VEC_CAP];
static aether_u8  g_sha256_out[32];
static aether_i32 g_mandel_out[AETHER_MANDEL_CAP];

/* v4.0 DEMIOURGOS Static Buffers (~24 KiB) */
static float      g_fft_re[AETHER_FFT_CAP];
static float      g_fft_im[AETHER_FFT_CAP];
static float      g_mat_a[AETHER_MAT_CAP];
static float      g_mat_b[AETHER_MAT_CAP];
static float      g_mat_c[AETHER_MAT_CAP];
static aether_i8  g_i8_a[AETHER_MAT_CAP];
static aether_i8  g_i8_b[AETHER_MAT_CAP];
static aether_i32 g_i32_c[AETHER_MAT_CAP];
static aether_i16 g_i16_wrow[32];
static aether_i16 g_i16_wcol[32];
static float      g_iv_in_lo[AETHER_IV_CAP];
static float      g_iv_in_hi[AETHER_IV_CAP];
static float      g_iv_lo[AETHER_IV_CAP];
static float      g_iv_hi[AETHER_IV_CAP];
static float      g_iv_coeff[8];
static aether_i32 g_mc_out[8];

static const aether_u32 g_sha256_k[64] = {
    0x428A2F98U, 0x71374491U, 0xB5C0FBCFU, 0xE9B5DBA5U,
    0x3956C25BU, 0x59F111F1U, 0x923F82A4U, 0xAB1C5ED5U,
    0xD807AA98U, 0x12835B01U, 0x243185BEU, 0x550C7DC3U,
    0x72BE5D74U, 0x80DEB1FEU, 0x9BDC06A7U, 0xC19BF174U,
    0xE49B69C1U, 0xEFBE4786U, 0x0FC19DC6U, 0x240CA1CCU,
    0x2DE92C6FU, 0x4A7484AAU, 0x5CB0A9DCU, 0x76F988DAU,
    0x983E5152U, 0xA831C66DU, 0xB00327C8U, 0xBF597FC7U,
    0xC6E00BF3U, 0xD5A79147U, 0x06CA6351U, 0x14292967U,
    0x27B70A85U, 0x2E1B2138U, 0x4D2C6DFCU, 0x53380D13U,
    0x650A7354U, 0x766A0ABBU, 0x81C2C92EU, 0x92722C85U,
    0xA2BFE8A1U, 0xA81A664BU, 0xC24B8B70U, 0xC76C51A3U,
    0xD192E819U, 0xD6990624U, 0xF40E3585U, 0x106AA070U,
    0x19A4C116U, 0x1E376C08U, 0x2748774CU, 0x34B0BCB5U,
    0x391C0CB3U, 0x4ED8AA4AU, 0x5B9CCA4FU, 0x682E6FF3U,
    0x748F82EEU, 0x78A5636FU, 0x84C87814U, 0x8CC70208U,
    0x90BEFFFAU, 0xA4506CEBU, 0xBEF9A3F7U, 0xC67178F2U
};

int aether_simd_compiled(void) {
#if defined(AETHER_WASM) && (AETHER_USE_SIMD128 == 1)
    return 1;
#else
    return 0;
#endif
}

float *aether_buf_a(void) { return g_a; }
float *aether_buf_b(void) { return g_b; }
float *aether_buf_c(void) { return g_c; }
float *aether_buf_out(void) { return g_out; }
aether_i16 *aether_buf_i16_a(void) { return g_i16_a; }
aether_i16 *aether_buf_i16_b(void) { return g_i16_b; }
aether_u8 *aether_buf_hash(void) { return g_hash_buf; }
aether_u8 *aether_buf_sha256(void) { return g_sha256_out; }
aether_i32 *aether_buf_mandel(void) { return g_mandel_out; }

/* v4.0 Buffer Exports */
float *aether_buf_fft_re(void) { return g_fft_re; }
float *aether_buf_fft_im(void) { return g_fft_im; }
float *aether_buf_mat_a(void) { return g_mat_a; }
float *aether_buf_mat_b(void) { return g_mat_b; }
float *aether_buf_mat_c(void) { return g_mat_c; }
aether_i8 *aether_buf_i8_a(void) { return g_i8_a; }
aether_i8 *aether_buf_i8_b(void) { return g_i8_b; }
aether_i32 *aether_buf_i32_c(void) { return g_i32_c; }
float *aether_buf_iv_in_lo(void) { return g_iv_in_lo; }
float *aether_buf_iv_in_hi(void) { return g_iv_in_hi; }
float *aether_buf_iv_lo(void) { return g_iv_lo; }
float *aether_buf_iv_hi(void) { return g_iv_hi; }
float *aether_buf_iv_coeff(void) { return g_iv_coeff; }
aether_i32 *aether_buf_mc_out(void) { return g_mc_out; }

static aether_u32 aether_lcg_next(aether_u32 *state) {
    aether_u32 x = *state;
    x = x * 1664525U + 1013904223U;
    *state = x;
    return x;
}

int aether_init_fixtures(int seed) {
    aether_u32 st = (aether_u32)seed ^ 0x9E3779B9U;
    int i;
    for (i = 0; i < AETHER_VEC_CAP; i++) {
        aether_u32 r0 = aether_lcg_next(&st);
        aether_u32 r1 = aether_lcg_next(&st);
        aether_u32 r2 = aether_lcg_next(&st);
        aether_i32 q0 = (aether_i32)(r0 & 0xFFU) - 128;
        aether_i32 q1 = (aether_i32)(r1 & 0xFFU) - 128;
        aether_i32 q2 = (aether_i32)(r2 & 0xFFU) - 128;
        g_a[i] = (float)q0 * 0.015625f;
        g_b[i] = (float)q1 * 0.015625f;
        g_c[i] = (float)q2 * 0.0078125f;
        g_out[i] = 0.0f;
        g_i16_a[i] = (aether_i16)q0;
        g_i16_b[i] = (aether_i16)q1;
        g_hash_buf[i] = (aether_u8)((r0 ^ (r1 >> 8) ^ (aether_u32)i) & 0xFFU);
    }
    for (i = 0; i < AETHER_HAMIL_CAP; i++) {
        g_state_v[i] = g_a[i];
        g_state_w[i] = g_b[i];
        g_tmp[i] = 0.0f;
        g_tmp2[i] = 0.0f;
        g_wave_prev[i] = 0.0f;
        g_wave_curr[i] = 0.0f;
        g_wave_next[i] = 0.0f;
    }
    for (i = 0; i < 256; i++) {
        g_nbody_state[i] = 0.0f;
    }
    for (i = 0; i < AETHER_MANDEL_CAP; i++) {
        g_mandel_out[i] = 0;
    }
    for (i = 0; i < 32; i++) {
        g_sha256_out[i] = 0U;
    }
    for (i = 0; i < AETHER_FFT_CAP; i++) {
        g_fft_re[i] = g_a[i];
        g_fft_im[i] = 0.0f;
    }
    for (i = 0; i < AETHER_MAT_CAP; i++) {
        aether_i32 qa = (aether_i32)((aether_u32)(g_hash_buf[i] & 0x7FU)) - 64;
        aether_i32 qb = (aether_i32)((aether_u32)(g_hash_buf[(i * 7 + 3) & 1023] & 0x7FU)) - 64;
        g_mat_a[i] = g_a[i];
        g_mat_b[i] = g_b[i];
        g_mat_c[i] = 0.0f;
        g_i8_a[i] = (aether_i8)qa;
        g_i8_b[i] = (aether_i8)qb;
        g_i32_c[i] = 0;
    }
    for (i = 0; i < AETHER_IV_CAP; i++) {
        float x = g_a[i];
        g_iv_in_lo[i] = x - 0.0078125f;
        g_iv_in_hi[i] = x + 0.0078125f;
        g_iv_lo[i] = 0.0f;
        g_iv_hi[i] = 0.0f;
    }
    g_iv_coeff[0] = 0.25f;
    g_iv_coeff[1] = -0.5f;
    g_iv_coeff[2] = 0.125f;
    g_iv_coeff[3] = 0.0625f;
    g_iv_coeff[4] = -0.03125f;
    g_iv_coeff[5] = 0.0f;
    g_iv_coeff[6] = 0.0f;
    g_iv_coeff[7] = 0.0f;
    for (i = 0; i < 8; i++) {
        g_mc_out[i] = 0;
    }
    return AETHER_VEC_CAP;
}

/* Kernel 1: Vector FMA-equivalent f32: out[i] = (a[i] * b[i]) + c[i] */
int aether_vec_fma_like_f32(int n) {
    int i;
    if (n <= 0 || n > AETHER_VEC_CAP) return -1;
#if defined(AETHER_WASM) && (AETHER_USE_SIMD128 == 1)
    for (i = 0; i < n; i++) {
        g_out[i] = g_a[i] * g_b[i];
    }
    for (i = 0; i < n; i++) {
        g_out[i] += g_c[i];
    }
#else
    for (i = n - 1; i >= 0; i--) {
        g_out[i] = (g_a[i] * g_b[i]) + g_c[i];
    }
#endif
    return n;
}

/* Kernel 2: INT16x8 -> INT32x4 dot product reduction */
int aether_dot_i16_s(int n) {
    int i;
    int total = 0;
    if (n <= 0 || n > AETHER_VEC_CAP || (n & 7) != 0) return 0;
#if defined(AETHER_WASM) && (AETHER_USE_SIMD128 == 1)
    {
        int acc[4];
        int tmp[4];
        __zcc_wasm_i32x4_splat_mem(acc, 0);
        for (i = 0; i < n; i += 8) {
            __zcc_wasm_i32x4_dot_i16x8_s_mem(tmp, g_i16_a + i, g_i16_b + i);
            __zcc_wasm_i32x4_add_mem(acc, acc, tmp);
        }
        total = __zcc_wasm_i32x4_extract_lane_mem(acc, 0) +
                __zcc_wasm_i32x4_extract_lane_mem(acc, 1) +
                __zcc_wasm_i32x4_extract_lane_mem(acc, 2) +
                __zcc_wasm_i32x4_extract_lane_mem(acc, 3);
    }
#else
    for (i = n - 1; i >= 0; i--) {
        total += (int)g_i16_a[i] * (int)g_i16_b[i];
    }
#endif
    return total;
}

/* Kernel 3: FNV-1a 32-bit hash + Murmur3 fmix32 finalizer */
aether_u32 aether_fnv1a_hash32(int n) {
    aether_u32 h = 2166136261U;
    int i;
    if (n <= 0 || n > AETHER_VEC_CAP) return 0U;
    for (i = 0; i < n; i++) {
        h ^= (aether_u32)g_hash_buf[i];
        h *= 16777619U;
    }
    h ^= h >> 16;
    h *= 0x85EBCA6BU;
    h ^= h >> 13;
    h *= 0xC2B2AE35U;
    h ^= h >> 16;
    return h;
}

/* Kernel 4: Mandelbrot fractal tile kernel (CHRYSOPOEIA interior bailout) */
int aether_mandelbrot_viewport(float x0, float y0, float span_x, float span_y,
                               int width, int height, int max_iter) {
    int y, x, sum = 0;
    float dx, dy;
    if (width <= 0 || height <= 0 || max_iter <= 0 || max_iter > 256 ||
        (width * height) > AETHER_MANDEL_CAP) {
        return -1;
    }
    dx = span_x / (float)width;
    dy = span_y / (float)height;
    for (y = 0; y < height; y++) {
        float ci = y0 + (float)y * dy;
        float ci2 = ci * ci;
        for (x = 0; x < width; x++) {
            float cr = x0 + (float)x * dx;
            float zr = 0.0f;
            float zi = 0.0f;
            float q = (cr - 0.25f) * (cr - 0.25f) + ci2;
            int iter = 0;
            if ((q * (q + (cr - 0.25f)) < (0.249f * ci2)) ||
                (((cr + 1.0f) * (cr + 1.0f) + ci2) < 0.0620f)) {
                iter = max_iter;
            } else {
                while (iter < max_iter) {
                    float zr2 = zr * zr;
                    float zi2 = zi * zi;
                    float nzi;
                    float nzr;
                    if ((zr2 + zi2) > 4.0f) {
                        break;
                    }
                    nzi = (2.0f * zr * zi) + ci;
                    nzr = (zr2 - zi2) + cr;
                    zr = nzr;
                    zi = nzi;
                    iter++;
                }
            }
            g_mandel_out[y * width + x] = iter;
            sum += iter;
        }
    }
    return sum;
}

int aether_mandelbrot_tile(int width, int height, int max_iter) {
    return aether_mandelbrot_viewport(-2.0f, -1.25f, 2.75f, 2.50f, width, height, max_iter);
}

/* Kernel 5: Discrete coupled Hamiltonian / FHN-like oscillator integrator */
int aether_hamiltonian_step(int n, int steps) {
    int s, i;
    float dt = 0.03125f;
    float alpha = 0.9375f;
    float beta = 0.25f;
    if (n <= 0 || n > AETHER_HAMIL_CAP || steps <= 0) return -1;
#if defined(AETHER_WASM) && (AETHER_USE_SIMD128 == 1)
    for (i = 0; i < n; i++) {
        g_state_v[i] = g_a[i];
    }
    for (i = 0; i < n; i++) {
        g_state_w[i] = g_b[i];
    }
    for (s = 0; s < steps; s++) {
        for (i = 0; i < n; i++) {
            g_tmp[i] = g_state_v[i] * alpha;
        }
        for (i = 0; i < n; i++) {
            g_tmp[i] -= g_state_w[i];
        }
        for (i = 0; i < n; i++) {
            g_tmp[i] += g_c[i];
        }
        for (i = 0; i < n; i++) {
            g_tmp[i] *= dt;
        }
        for (i = 0; i < n; i++) {
            g_state_v[i] += g_tmp[i];
        }

        for (i = 0; i < n; i++) {
            g_tmp[i] = g_state_w[i] * beta;
        }
        for (i = 0; i < n; i++) {
            g_tmp[i] = g_state_v[i] - g_tmp[i];
        }
        for (i = 0; i < n; i++) {
            g_tmp[i] *= dt;
        }
        for (i = 0; i < n; i++) {
            g_state_w[i] += g_tmp[i];
        }
    }
    for (i = 0; i < n; i++) {
        g_out[i] = g_state_v[i] * 1.0f;
    }
#else
    for (i = n - 1; i >= 0; i--) {
        g_state_v[i] = g_a[i];
        g_state_w[i] = g_b[i];
    }
    for (s = 0; s < steps; s++) {
        for (i = n - 1; i >= 0; i--) {
            float u1 = alpha * g_state_v[i];
            float u2 = u1 - g_state_w[i];
            float u3 = u2 + g_c[i];
            float vnew = g_state_v[i] + (dt * u3);
            float u4 = beta * g_state_w[i];
            float u5 = vnew - u4;
            float wnew = g_state_w[i] + (dt * u5);
            g_state_v[i] = vnew;
            g_state_w[i] = wnew;
        }
    }
    for (i = n - 1; i >= 0; i--) {
        g_out[i] = g_state_v[i];
    }
#endif
    return n;
}

/* Kernel 6: ANIMA micro-step */
aether_u32 aether_anima_micro_step(aether_u32 x, aether_u32 y) {
    aether_u32 z = x ^ (y * 0x9E3779B9U);
    z ^= z >> 16;
    z *= 0x85EBCA6BU;
    z ^= z >> 13;
    z += (x << 5) ^ (y >> 3);
    return z;
}

static aether_u32 aether_rotr32(aether_u32 x, aether_u32 n) {
    return (x >> n) | (x << (32U - n));
}

static void aether_sha256_compress(aether_u32 st[8], const aether_u8 blk[64]) {
    aether_u32 w[64];
    aether_u32 a, b, c, d, e, f, g, h;
    int i;
    for (i = 0; i < 16; i++) {
        int j = i * 4;
        w[i] = ((aether_u32)blk[j] << 24) | ((aether_u32)blk[j + 1] << 16) |
               ((aether_u32)blk[j + 2] << 8) | (aether_u32)blk[j + 3];
    }
    for (i = 16; i < 64; i++) {
        aether_u32 s0 = aether_rotr32(w[i - 15], 7U) ^ aether_rotr32(w[i - 15], 18U) ^ (w[i - 15] >> 3U);
        aether_u32 s1 = aether_rotr32(w[i - 2], 17U) ^ aether_rotr32(w[i - 2], 19U) ^ (w[i - 2] >> 10U);
        w[i] = w[i - 16] + s0 + w[i - 7] + s1;
    }
    a = st[0]; b = st[1]; c = st[2]; d = st[3];
    e = st[4]; f = st[5]; g = st[6]; h = st[7];
    for (i = 0; i < 64; i++) {
        aether_u32 S1 = aether_rotr32(e, 6U) ^ aether_rotr32(e, 11U) ^ aether_rotr32(e, 25U);
        aether_u32 ch = (e & f) ^ ((~e) & g);
        aether_u32 temp1 = h + S1 + ch + g_sha256_k[i] + w[i];
        aether_u32 S0 = aether_rotr32(a, 2U) ^ aether_rotr32(a, 13U) ^ aether_rotr32(a, 22U);
        aether_u32 maj = (a & b) ^ (a & c) ^ (b & c);
        aether_u32 temp2 = S0 + maj;
        h = g; g = f; f = e; e = d + temp1;
        d = c; c = b; b = a; a = temp1 + temp2;
    }
    st[0] += a; st[1] += b; st[2] += c; st[3] += d;
    st[4] += e; st[5] += f; st[6] += g; st[7] += h;
}

/* Kernel 7: Freestanding SHA-256 */
int aether_sha256_bytes(int len) {
    aether_u32 st[8];
    aether_u8 blk[64];
    aether_u64 bitlen;
    int pos = 0;
    int rem;
    int i;
    if (len < 0 || len > AETHER_VEC_CAP) return -1;

    st[0] = 0x6A09E667U; st[1] = 0xBB67AE85U;
    st[2] = 0x3C6EF372U; st[3] = 0xA54FF53AU;
    st[4] = 0x510E527FU; st[5] = 0x9B05688CU;
    st[6] = 0x1F83D9ABU; st[7] = 0x5BE0CD19U;

    while (pos + 64 <= len) {
        aether_sha256_compress(st, g_hash_buf + pos);
        pos += 64;
    }
    rem = len - pos;
    for (i = 0; i < rem; i++) {
        blk[i] = g_hash_buf[pos + i];
    }
    blk[rem] = 0x80U;
    i = rem + 1;
    if (i > 56) {
        while (i < 64) blk[i++] = 0U;
        aether_sha256_compress(st, blk);
        i = 0;
    }
    while (i < 56) blk[i++] = 0U;
    bitlen = (aether_u64)(aether_u32)len * 8ULL;
    for (i = 0; i < 8; i++) {
        blk[56 + i] = (aether_u8)((bitlen >> (56 - i * 8)) & 0xFFULL);
    }
    aether_sha256_compress(st, blk);
    for (i = 0; i < 8; i++) {
        g_sha256_out[i * 4 + 0] = (aether_u8)((st[i] >> 24) & 0xFFU);
        g_sha256_out[i * 4 + 1] = (aether_u8)((st[i] >> 16) & 0xFFU);
        g_sha256_out[i * 4 + 2] = (aether_u8)((st[i] >> 8) & 0xFFU);
        g_sha256_out[i * 4 + 3] = (aether_u8)(st[i] & 0xFFU);
    }
    return len;
}

/* Kernel 8: Julia fractal viewport */
int aether_julia_viewport(float cr, float ci, float x0, float y0, float span_x, float span_y,
                          int width, int height, int max_iter) {
    int y, x, sum = 0;
    float dx, dy;
    if (width <= 0 || height <= 0 || max_iter <= 0 || max_iter > 256 ||
        (width * height) > AETHER_MANDEL_CAP || span_x <= 0.0f || span_y <= 0.0f) {
        return -1;
    }
    dx = span_x / (float)width;
    dy = span_y / (float)height;
    for (y = 0; y < height; y++) {
        float zi0 = y0 + (float)y * dy;
        for (x = 0; x < width; x++) {
            float zr = x0 + (float)x * dx;
            float zi = zi0;
            int iter = 0;
            while (iter < max_iter) {
                float zr2 = zr * zr;
                float zi2 = zi * zi;
                float nzi;
                float nzr;
                if ((zr2 + zi2) > 4.0f) {
                    break;
                }
                nzi = (2.0f * zr * zi) + ci;
                nzr = (zr2 - zi2) + cr;
                zr = nzr;
                zi = nzi;
                iter++;
            }
            g_mandel_out[y * width + x] = iter;
            sum += iter;
        }
    }
    return sum;
}

int aether_julia_tile(int width, int height, int max_iter) {
    return aether_julia_viewport(-0.74543f, 0.11301f, -1.6f, -1.2f, 3.2f, 2.4f, width, height, max_iter);
}

/* Kernel 9: Discrete 1D Wave Equation Solver */
int aether_wave_1d_step(int n, int steps) {
    int s, i;
    float c2 = 0.1875f;
    float two = 2.0f;
    if (n < 4 || n > AETHER_HAMIL_CAP || steps < 1 || steps > 128) return -1;

    for (i = 0; i < n; i++) {
        g_wave_curr[i] = g_a[i];
        g_wave_prev[i] = g_a[i];
    }
    g_wave_curr[0] = 0.0f;
    g_wave_curr[n - 1] = 0.0f;
    g_wave_prev[0] = 0.0f;
    g_wave_prev[n - 1] = 0.0f;

#if defined(AETHER_WASM) && (AETHER_USE_SIMD128 == 1)
    {
        int m = n - 2;
        float *up = g_wave_prev + 1;
        float *uc = g_wave_curr + 1;
        float *ul = g_wave_curr;
        float *ur = g_wave_curr + 2;
        float *un = g_wave_next + 1;
        for (s = 0; s < steps; s++) {
            g_wave_next[0] = 0.0f;
            g_wave_next[n - 1] = 0.0f;
            for (i = 0; i < m; i++) {
                g_tmp[i] = ur[i] + ul[i];
            }
            for (i = 0; i < m; i++) {
                g_tmp2[i] = uc[i] * two;
            }
            for (i = 0; i < m; i++) {
                g_tmp[i] -= g_tmp2[i];
            }
            for (i = 0; i < m; i++) {
                g_tmp[i] *= c2;
            }
            for (i = 0; i < m; i++) {
                un[i] = g_tmp2[i] - up[i];
            }
            for (i = 0; i < m; i++) {
                un[i] += g_tmp[i];
            }
            for (i = 0; i < n; i++) {
                g_wave_prev[i] = g_wave_curr[i];
            }
            for (i = 0; i < n; i++) {
                g_wave_curr[i] = g_wave_next[i];
            }
        }
        for (i = 0; i < n; i++) {
            g_out[i] = g_wave_curr[i] * 1.0f;
        }
    }
#else
    for (s = 0; s < steps; s++) {
        g_wave_next[0] = 0.0f;
        g_wave_next[n - 1] = 0.0f;
        for (i = n - 2; i >= 1; i--) {
            float two_uc = g_wave_curr[i] * two;
            float lap = (g_wave_curr[i + 1] + g_wave_curr[i - 1]) - two_uc;
            float base = two_uc - g_wave_prev[i];
            g_wave_next[i] = base + (lap * c2);
        }
        for (i = n - 1; i >= 0; i--) {
            g_wave_prev[i] = g_wave_curr[i];
            g_wave_curr[i] = g_wave_next[i];
        }
    }
    for (i = n - 1; i >= 0; i--) {
        g_out[i] = g_wave_curr[i];
    }
#endif
    return n;
}

int aether_wave_energy_x1000(int n) {
    int i;
    float ke = 0.0f;
    float pe = 0.0f;
    float c2 = 0.1875f;
    if (n < 4 || n > AETHER_HAMIL_CAP) return -1;
    for (i = 0; i < n; i++) {
        float dv = g_wave_curr[i] - g_wave_prev[i];
        ke += dv * dv;
    }
    for (i = 0; i < n - 1; i++) {
        float du = g_wave_curr[i + 1] - g_wave_curr[i];
        pe += du * du;
    }
    return (int)((0.5f * ke + 0.5f * c2 * pe) * 1000.0f);
}

static float aether_sqrt_f32(float x) {
    float y;
    int k;
    if (x <= 0.0f) return 0.0f;
    y = x > 1.0f ? x * 0.5f : 1.0f;
    for (k = 0; k < 8; k++) {
        y = 0.5f * (y + (x / y));
    }
    return y;
}

static void aether_nbody_accel(int n, float ax[64], float ay[64]) {
    int i, j;
    float grav = 0.0625f;
    float eps2 = 0.0625f;
    for (i = 0; i < n; i++) {
        ax[i] = 0.0f;
        ay[i] = 0.0f;
    }
    for (i = 0; i < n; i++) {
        float xi = g_nbody_state[i * 4 + 0];
        float yi = g_nbody_state[i * 4 + 1];
        for (j = i + 1; j < n; j++) {
            float dx = g_nbody_state[j * 4 + 0] - xi;
            float dy = g_nbody_state[j * 4 + 1] - yi;
            float r2 = (dx * dx) + (dy * dy) + eps2;
            float r = aether_sqrt_f32(r2);
            float inv_r3 = grav / (r2 * r);
            float fx = dx * inv_r3;
            float fy = dy * inv_r3;
            ax[i] += fx;
            ay[i] += fy;
            ax[j] -= fx;
            ay[j] -= fy;
        }
    }
}

/* Kernel 10: Symplectic Velocity-Verlet 2D N-Body Integrator */
int aether_nbody_2d_step(int n, int steps) {
    float ax[64];
    float ay[64];
    float dt = 0.015625f;
    float half_dt = 0.0078125f;
    int i, s;
    if (n < 2 || n > 64 || steps < 1 || steps > 64) return -1;

    for (i = 0; i < n; i++) {
        g_nbody_state[i * 4 + 0] = g_a[i];
        g_nbody_state[i * 4 + 1] = g_b[i];
        g_nbody_state[i * 4 + 2] = g_c[i] * 0.25f;
        g_nbody_state[i * 4 + 3] = -g_c[i + 64] * 0.25f;
    }

    aether_nbody_accel(n, ax, ay);
    for (s = 0; s < steps; s++) {
        for (i = 0; i < n; i++) {
            float vx = g_nbody_state[i * 4 + 2] + (half_dt * ax[i]);
            float vy = g_nbody_state[i * 4 + 3] + (half_dt * ay[i]);
            g_nbody_state[i * 4 + 2] = vx;
            g_nbody_state[i * 4 + 3] = vy;
            g_nbody_state[i * 4 + 0] += dt * vx;
            g_nbody_state[i * 4 + 1] += dt * vy;
        }
        aether_nbody_accel(n, ax, ay);
        for (i = 0; i < n; i++) {
            g_nbody_state[i * 4 + 2] += half_dt * ax[i];
            g_nbody_state[i * 4 + 3] += half_dt * ay[i];
        }
    }
    for (i = 0; i < (n * 4); i++) {
        g_out[i] = g_nbody_state[i];
    }
    return n;
}

int aether_nbody_energy_x1000(int n) {
    int i, j;
    float ke = 0.0f;
    float pe = 0.0f;
    float grav = 0.0625f;
    float eps2 = 0.0625f;
    if (n < 2 || n > 64) return -1;
    for (i = 0; i < n; i++) {
        float vx = g_nbody_state[i * 4 + 2];
        float vy = g_nbody_state[i * 4 + 3];
        ke += 0.5f * ((vx * vx) + (vy * vy));
        for (j = i + 1; j < n; j++) {
            float dx = g_nbody_state[j * 4 + 0] - g_nbody_state[i * 4 + 0];
            float dy = g_nbody_state[j * 4 + 1] - g_nbody_state[i * 4 + 1];
            float r = aether_sqrt_f32((dx * dx) + (dy * dy) + eps2);
            pe -= grav / r;
        }
    }
    return (int)((ke + pe) * 1000.0f);
}

/* Kernel 11: Deterministic 2D Voronoi Field */
int aether_voronoi_field(int width, int height, int sites, int seed) {
    aether_u32 st;
    float sx[32];
    float sy[32];
    int i, y, x, sum = 0;
    if (width <= 0 || height <= 0 || sites < 2 || sites > 32 ||
        (width * height) > AETHER_MANDEL_CAP) {
        return -1;
    }
    st = (aether_u32)seed ^ 0xA5A55A5AU;
    for (i = 0; i < sites; i++) {
        aether_u32 rx = aether_lcg_next(&st);
        aether_u32 ry = aether_lcg_next(&st);
        sx[i] = (float)(rx % (aether_u32)width) + 0.5f;
        sy[i] = (float)(ry % (aether_u32)height) + 0.5f;
    }
    for (y = 0; y < height; y++) {
        float py = (float)y + 0.5f;
        for (x = 0; x < width; x++) {
            float px = (float)x + 0.5f;
            float dx0 = px - sx[0];
            float dy0 = py - sy[0];
            float best_d2 = (dx0 * dx0) + (dy0 * dy0);
            int best_idx = 0;
            for (i = 1; i < sites; i++) {
                float dx = px - sx[i];
                float dy = py - sy[i];
                float d2 = (dx * dx) + (dy * dy);
                if (d2 < best_d2) {
                    best_d2 = d2;
                    best_idx = i;
                }
            }
            g_mandel_out[y * width + x] = best_idx;
            sum += best_idx;
        }
    }
    return sum;
}

/* ============================================================================
 * v4.0 DEMIOURGOS Scientific Genomes (12..17)
 * ============================================================================ */

static float aether_poly_sin_halfpi(float x) {
    float x2 = x * x;
    return x * (1.0f + x2 * (-0.16666667f + x2 * (0.008333333f + x2 * (-0.0001984127f + x2 * 0.000002755732f))));
}

static void aether_sincos_f32(float angle, float *s_out, float *c_out) {
    float pi = 3.14159265f;
    float twopi = 6.28318531f;
    float halfpi = 1.57079633f;
    float x = angle;
    float s, c;
    int sign_s = 1;
    int sign_c = 1;
    while (x > pi) x -= twopi;
    while (x < -pi) x += twopi;
    if (x < 0.0f) {
        x = -x;
        sign_s = -1;
    }
    if (x > halfpi) {
        x = pi - x;
        sign_c = -1;
    }
    s = aether_poly_sin_halfpi(x);
    c = aether_poly_sin_halfpi(halfpi - x);
    *s_out = (sign_s < 0) ? -s : s;
    *c_out = (sign_c < 0) ? -c : c;
}

/* Kernel 12: FOURIER — Radix-2 Cooley-Tukey 1D FFT/IFFT over g_fft_re/g_fft_im */
int aether_fft_preset(int n, int use_out) {
    int i;
    if (n < 4 || n > AETHER_FFT_CAP || (n & (n - 1)) != 0) return -1;
    for (i = 0; i < n; i++) {
        g_fft_re[i] = use_out ? g_out[i] : g_a[i];
        g_fft_im[i] = 0.0f;
    }
    return n;
}

int aether_fft_1d(int n, int inverse) {
    int i, j, len, half;
    float twopi = 6.28318531f;
    if (n < 4 || n > AETHER_FFT_CAP || (n & (n - 1)) != 0) return -1;

    /* Bit-reversal permutation */
    j = 0;
    for (i = 1; i < n; i++) {
        int bit = n >> 1;
        while (j & bit) {
            j ^= bit;
            bit >>= 1;
        }
        j ^= bit;
        if (i < j) {
            float tr = g_fft_re[i];
            float ti = g_fft_im[i];
            g_fft_re[i] = g_fft_re[j];
            g_fft_im[i] = g_fft_im[j];
            g_fft_re[j] = tr;
            g_fft_im[j] = ti;
        }
    }

    for (len = 2; len <= n; len <<= 1) {
        float ang = (inverse ? twopi : -twopi) / (float)len;
        float wlen_s = 0.0f, wlen_c = 1.0f;
        aether_sincos_f32(ang, &wlen_s, &wlen_c);
        half = len >> 1;
        for (i = 0; i < n; i += len) {
            float wr = 1.0f;
            float wi = 0.0f;
            for (j = 0; j < half; j++) {
                int idx0 = i + j;
                int idx1 = idx0 + half;
                float u_re = g_fft_re[idx0];
                float u_im = g_fft_im[idx0];
                float o_re = g_fft_re[idx1];
                float o_im = g_fft_im[idx1];
                float v_re = (o_re * wr) - (o_im * wi);
                float v_im = (o_re * wi) + (o_im * wr);
                float nwr, nwi;
                g_fft_re[idx0] = u_re + v_re;
                g_fft_im[idx0] = u_im + v_im;
                g_fft_re[idx1] = u_re - v_re;
                g_fft_im[idx1] = u_im - v_im;
                nwr = (wr * wlen_c) - (wi * wlen_s);
                nwi = (wr * wlen_s) + (wi * wlen_c);
                wr = nwr;
                wi = nwi;
            }
        }
    }

    if (inverse) {
        float inv_n = 1.0f / (float)n;
        for (i = 0; i < n; i++) {
            g_fft_re[i] *= inv_n;
            g_fft_im[i] *= inv_n;
        }
    }
    for (i = 0; i < n; i++) {
        g_out[i] = g_fft_re[i];
        g_out[n + i] = g_fft_im[i];
    }
    return n;
}

/* Kernel 13: TENSORIS — 4x4 Tiled / Vectorized FP32 Matrix Multiply C = A * B */
int aether_matmul_tiled_f32(int dim) {
    int i, j, k, ii, jj;
    if (dim <= 0 || dim > 32) return -1;
#if defined(AETHER_WASM) && (AETHER_USE_SIMD128 == 1)
    for (i = 0; i < dim; i++) {
        float *crow = g_mat_c + (i * dim);
        for (j = 0; j < dim; j++) {
            crow[j] = 0.0f;
        }
        for (k = 0; k < dim; k++) {
            float aik = g_mat_a[i * dim + k];
            const float *brow = g_mat_b + (k * dim);
            for (j = 0; j < dim; j++) {
                g_tmp[j] = aik * brow[j];
            }
            for (j = 0; j < dim; j++) {
                crow[j] += g_tmp[j];
            }
        }
    }
#else
    for (i = 0; i < dim; i++) {
        for (j = 0; j < dim; j++) {
            g_mat_c[i * dim + j] = 0.0f;
        }
    }
    for (ii = 0; ii < dim; ii += 4) {
        int i_end = (ii + 4 < dim) ? (ii + 4) : dim;
        for (jj = 0; jj < dim; jj += 4) {
            int j_end = (jj + 4 < dim) ? (jj + 4) : dim;
            for (k = 0; k < dim; k++) {
                for (i = ii; i < i_end; i++) {
                    float aik = g_mat_a[i * dim + k];
                    for (j = jj; j < j_end; j++) {
                        g_mat_c[i * dim + j] += aik * g_mat_b[k * dim + j];
                    }
                }
            }
        }
    }
#endif
    return dim * dim;
}

/* Kernel 14: LOGISTIKON — INT8 Quantized GEMM -> INT32 Exact Accumulators */
int aether_gemm_i8(int dim) {
    int i, j, k;
    int checksum = 0;
    if (dim <= 0 || dim > 32) return -1;
#if defined(AETHER_WASM) && (AETHER_USE_SIMD128 == 1)
    if ((dim & 7) == 0) {
        for (j = 0; j < dim; j++) {
            for (k = 0; k < dim; k++) {
                g_i16_wcol[k] = (aether_i16)g_i8_b[k * dim + j];
            }
            for (i = 0; i < dim; i++) {
                int acc[4];
                int tmp[4];
                const aether_i8 *arow = g_i8_a + (i * dim);
                for (k = 0; k < dim; k++) {
                    g_i16_wrow[k] = (aether_i16)arow[k];
                }
                __zcc_wasm_i32x4_splat_mem(acc, 0);
                for (k = 0; k < dim; k += 8) {
                    __zcc_wasm_i32x4_dot_i16x8_s_mem(tmp, g_i16_wrow + k, g_i16_wcol + k);
                    __zcc_wasm_i32x4_add_mem(acc, acc, tmp);
                }
                {
                    int s = __zcc_wasm_i32x4_extract_lane_mem(acc, 0) +
                            __zcc_wasm_i32x4_extract_lane_mem(acc, 1) +
                            __zcc_wasm_i32x4_extract_lane_mem(acc, 2) +
                            __zcc_wasm_i32x4_extract_lane_mem(acc, 3);
                    g_i32_c[i * dim + j] = s;
                    checksum ^= (s + i * 17 + j);
                }
            }
        }
        return checksum;
    }
#endif
    for (i = 0; i < dim; i++) {
        for (j = 0; j < dim; j++) {
            aether_i32 sum = 0;
            for (k = 0; k < dim; k++) {
                sum += (aether_i32)g_i8_a[i * dim + k] * (aether_i32)g_i8_b[k * dim + j];
            }
            g_i32_c[i * dim + j] = sum;
            checksum ^= (sum + i * 17 + j);
        }
    }
    return checksum;
}

/* Kernel 15: APODEIXIS — Certified Outward-Rounded FP32 Interval Arithmetic */
static float aether_canon_zero(float x) {
    return (x == 0.0f) ? 0.0f : x;
}

static int aether_is_nan_f32(float x) {
    aether_f32u fu;
    fu.f = x;
    return (fu.u & 0x7FFFFFFFU) > 0x7F800000U;
}

static int aether_is_inf_f32(float x) {
    aether_f32u fu;
    fu.f = x;
    return (fu.u & 0x7FFFFFFFU) == 0x7F800000U;
}

static float aether_nextdown_f32(float x) {
    aether_f32u fu;
    if (aether_is_nan_f32(x)) return x;
    fu.f = x;
    if (fu.u == 0xFF800000U) return x; /* -inf stays -inf */
    if (x == 0.0f) {
        fu.u = 0x80000001U; /* -min_subnormal */
        return fu.f;
    }
    if (x > 0.0f) {
        fu.u -= 1U;
    } else {
        fu.u += 1U;
    }
    return fu.f;
}

static float aether_nextup_f32(float x) {
    aether_f32u fu;
    if (aether_is_nan_f32(x)) return x;
    fu.f = x;
    if (fu.u == 0x7F800000U) return x; /* +inf stays +inf */
    if (x == 0.0f) {
        fu.u = 0x00000001U; /* +min_subnormal */
        return fu.f;
    }
    if (x > 0.0f) {
        fu.u += 1U;
    } else {
        fu.u -= 1U;
    }
    return fu.f;
}

static float aether_min4(float a, float b, float c, float d) {
    float m1 = (a < b) ? a : b;
    float m2 = (c < d) ? c : d;
    return (m1 < m2) ? m1 : m2;
}

static float aether_max4(float a, float b, float c, float d) {
    float m1 = (a > b) ? a : b;
    float m2 = (c > d) ? c : d;
    return (m1 > m2) ? m1 : m2;
}

static void aether_iv_mul(float alo, float ahi, float blo, float bhi, float *rlo, float *rhi) {
    float p00, p01, p10, p11, mn, mx;
    if (aether_is_nan_f32(alo) || aether_is_nan_f32(ahi) || aether_is_nan_f32(blo) || aether_is_nan_f32(bhi)) {
        aether_f32u nanv;
        nanv.u = 0x7FC00000U;
        *rlo = nanv.f;
        *rhi = nanv.f;
        return;
    }
    p00 = aether_canon_zero(alo * blo);
    p01 = aether_canon_zero(alo * bhi);
    p10 = aether_canon_zero(ahi * blo);
    p11 = aether_canon_zero(ahi * bhi);
    mn = aether_min4(p00, p01, p10, p11);
    mx = aether_max4(p00, p01, p10, p11);
    *rlo = aether_is_inf_f32(mn) ? mn : aether_nextdown_f32(mn);
    *rhi = aether_is_inf_f32(mx) ? mx : aether_nextup_f32(mx);
}

static void aether_iv_add(float alo, float ahi, float blo, float bhi, float *rlo, float *rhi) {
    float sl, sh;
    if (aether_is_nan_f32(alo) || aether_is_nan_f32(ahi) || aether_is_nan_f32(blo) || aether_is_nan_f32(bhi)) {
        aether_f32u nanv;
        nanv.u = 0x7FC00000U;
        *rlo = nanv.f;
        *rhi = nanv.f;
        return;
    }
    sl = aether_canon_zero(alo + blo);
    sh = aether_canon_zero(ahi + bhi);
    *rlo = aether_is_inf_f32(sl) ? sl : aether_nextdown_f32(sl);
    *rhi = aether_is_inf_f32(sh) ? sh : aether_nextup_f32(sh);
}

int aether_interval_poly_f32(int n, int deg) {
    int i, d;
    if (n <= 0 || n > AETHER_IV_CAP || deg < 1 || deg > 6) return -1;
    for (i = 0; i < n; i++) {
        float xlo = aether_canon_zero(g_iv_in_lo[i]);
        float xhi = aether_canon_zero(g_iv_in_hi[i]);
        float acc_lo, acc_hi;
        if (xlo > xhi) {
            float t = xlo;
            xlo = xhi;
            xhi = t;
        }
        acc_lo = aether_canon_zero(g_iv_coeff[deg]);
        acc_hi = acc_lo;
        for (d = deg - 1; d >= 0; d--) {
            float mlo, mhi;
            float cd = aether_canon_zero(g_iv_coeff[d]);
            aether_iv_mul(acc_lo, acc_hi, xlo, xhi, &mlo, &mhi);
            aether_iv_add(mlo, mhi, cd, cd, &acc_lo, &acc_hi);
        }
        g_iv_lo[i] = acc_lo;
        g_iv_hi[i] = acc_hi;
        g_out[i] = acc_lo;
        g_out[n + i] = acc_hi;
    }
    return n;
}

/* Kernel 16: TESSERACT — 4D Quaternion Julia Fractal Slice */
int aether_quat_julia_4d(int w, int h, int max_iter,
                         float cx, float cy, float cz, float cw,
                         float z0, float w0) {
    int y, x, sum = 0;
    float span = 3.0f;
    float x0 = -1.5f;
    float y0 = -1.5f;
    float dx, dy;
    if (w <= 0 || h <= 0 || max_iter <= 0 || max_iter > 128 || (w * h) > AETHER_MANDEL_CAP) {
        return -1;
    }
    dx = span / (float)w;
    dy = span / (float)h;
    for (y = 0; y < h; y++) {
        float qi0 = y0 + (float)y * dy;
        for (x = 0; x < w; x++) {
            float qr = x0 + (float)x * dx;
            float qi = qi0;
            float qj = z0;
            float qk = w0;
            int iter = 0;
            while (iter < max_iter) {
                float r2 = qr * qr;
                float i2 = qi * qi;
                float j2 = qj * qj;
                float k2 = qk * qk;
                float nqr, nqi, nqj, nqk;
                if ((r2 + i2 + j2 + k2) > 4.0f) {
                    break;
                }
                nqr = (r2 - i2 - j2 - k2) + cx;
                nqi = (2.0f * qr * qi) + cy;
                nqj = (2.0f * qr * qj) + cz;
                nqk = (2.0f * qr * qk) + cw;
                qr = nqr;
                qi = nqi;
                qj = nqj;
                qk = nqk;
                iter++;
            }
            g_mandel_out[y * w + x] = iter;
            sum += iter;
        }
    }
    return sum;
}

int aether_quat_julia_tile(int width, int height, int max_iter) {
    return aether_quat_julia_4d(width, height, max_iter, -0.45f, 0.35f, 0.15f, -0.10f, 0.05f, -0.05f);
}

/* Kernel 17: STOCHASIS — Seeded Deterministic Monte Carlo Simulator */
int aether_monte_carlo_sim(int samples, int seed) {
    aether_u32 st;
    int i, k;
    int hits = 0;
    float sum_z = 0.0f;
    float sum_z2 = 0.0f;
    float mean_z, var_z, pi_est, stderr_pi;
    float scale_u = 1.0f / 16777216.0f;
    if (samples < 16 || samples > 65536) return -1;

    st = (aether_u32)seed ^ 0x517CC1B7U;
    for (i = 0; i < samples; i++) {
        aether_u32 rx = aether_lcg_next(&st);
        aether_u32 ry = aether_lcg_next(&st);
        float ux = (float)(rx >> 8) * scale_u;
        float uy = (float)(ry >> 8) * scale_u;
        float ih = -6.0f;
        if (((ux * ux) + (uy * uy)) <= 1.0f) {
            hits++;
        }
        for (k = 0; k < 12; k++) {
            aether_u32 ru = aether_lcg_next(&st);
            ih += (float)(ru >> 8) * scale_u;
        }
        sum_z += ih;
        sum_z2 += ih * ih;
    }
    mean_z = sum_z / (float)samples;
    var_z = (sum_z2 / (float)samples) - (mean_z * mean_z);
    pi_est = (4.0f * (float)hits) / (float)samples;
    stderr_pi = aether_sqrt_f32((pi_est * (4.0f - pi_est)) / (float)samples);

    g_mc_out[0] = samples;
    g_mc_out[1] = hits;
    g_mc_out[2] = (aether_i32)(pi_est * 1000000.0f);
    g_mc_out[3] = (aether_i32)(mean_z * 1000000.0f);
    g_mc_out[4] = (aether_i32)(var_z * 1000000.0f);
    g_mc_out[5] = (aether_i32)(1.96f * stderr_pi * 1000000.0f);
    g_mc_out[6] = seed;
    g_mc_out[7] = (aether_i32)st;
    return g_mc_out[2];
}

#endif /* AETHER_V4_KERNELS_C */
