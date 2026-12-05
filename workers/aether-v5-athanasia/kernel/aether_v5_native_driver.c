/* SPDX-License-Identifier: MIT */
/* ZKAEDI AETHER v4.0 — 17-Kernel Native Reference Driver (compiled by both ./zcc and gcc) */
#ifndef _POSIX_C_SOURCE
#define _POSIX_C_SOURCE 199309L
#endif
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#ifndef CLOCK_MONOTONIC
#define CLOCK_MONOTONIC 1
#endif
#ifndef CLOCK_PROCESS_CPUTIME_ID
#define CLOCK_PROCESS_CPUTIME_ID 2
#endif

#include "aether_v5_kernels.c"

#define SHA_ROTR32(x, n) (((x) >> (n)) | ((x) << (32U - (n))))

typedef struct {
    uint32_t state[8];
    uint64_t bitlen;
    uint8_t  buf[64];
    size_t   buf_len;
} aether_sha256_ctx_t;

static void aether_sha256_transform(aether_sha256_ctx_t *ctx, const uint8_t block[64]) {
    static const uint32_t k[64] = {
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
    uint32_t w[64];
    unsigned int i;
    uint32_t a, b, c, d, e, f, g, h;
    for (i = 0U; i < 16U; i++) {
        size_t j = (size_t)i * 4U;
        w[i] = ((uint32_t)block[j] << 24) | ((uint32_t)block[j + 1U] << 16) |
               ((uint32_t)block[j + 2U] << 8) | (uint32_t)block[j + 3U];
    }
    for (i = 16U; i < 64U; i++) {
        uint32_t s0 = SHA_ROTR32(w[i - 15U], 7U) ^ SHA_ROTR32(w[i - 15U], 18U) ^ (w[i - 15U] >> 3U);
        uint32_t s1 = SHA_ROTR32(w[i - 2U], 17U) ^ SHA_ROTR32(w[i - 2U], 19U) ^ (w[i - 2U] >> 10U);
        w[i] = w[i - 16U] + s0 + w[i - 7U] + s1;
    }
    a = ctx->state[0]; b = ctx->state[1]; c = ctx->state[2]; d = ctx->state[3];
    e = ctx->state[4]; f = ctx->state[5]; g = ctx->state[6]; h = ctx->state[7];
    for (i = 0U; i < 64U; i++) {
        uint32_t S1 = SHA_ROTR32(e, 6U) ^ SHA_ROTR32(e, 11U) ^ SHA_ROTR32(e, 25U);
        uint32_t ch = (e & f) ^ ((~e) & g);
        uint32_t temp1 = h + S1 + ch + k[i] + w[i];
        uint32_t S0 = SHA_ROTR32(a, 2U) ^ SHA_ROTR32(a, 13U) ^ SHA_ROTR32(a, 22U);
        uint32_t maj = (a & b) ^ (a & c) ^ (b & c);
        uint32_t temp2 = S0 + maj;
        h = g; g = f; f = e; e = d + temp1;
        d = c; c = b; b = a; a = temp1 + temp2;
    }
    ctx->state[0] += a; ctx->state[1] += b; ctx->state[2] += c; ctx->state[3] += d;
    ctx->state[4] += e; ctx->state[5] += f; ctx->state[6] += g; ctx->state[7] += h;
}

static void aether_sha256_hex(const void *data, size_t len, char out_hex[65]) {
    static const char hx[] = "0123456789abcdef";
    aether_sha256_ctx_t ctx;
    const uint8_t *p = (const uint8_t *)data;
    uint8_t digest[32];
    size_t i = 0U;
    int j;

    ctx.state[0] = 0x6A09E667U; ctx.state[1] = 0xBB67AE85U;
    ctx.state[2] = 0x3C6EF372U; ctx.state[3] = 0xA54FF53AU;
    ctx.state[4] = 0x510E527FU; ctx.state[5] = 0x9B05688CU;
    ctx.state[6] = 0x1F83D9ABU; ctx.state[7] = 0x5BE0CD19U;
    ctx.bitlen = 0ULL;
    ctx.buf_len = 0U;

    while (i + 64U <= len) {
        aether_sha256_transform(&ctx, p + i);
        ctx.bitlen += 512ULL;
        i += 64U;
    }
    while (i < len) {
        ctx.buf[ctx.buf_len++] = p[i++];
    }
    i = ctx.buf_len;
    if (i < 56U) {
        ctx.buf[i++] = 0x80U;
        while (i < 56U) ctx.buf[i++] = 0U;
    } else {
        ctx.buf[i++] = 0x80U;
        while (i < 64U) ctx.buf[i++] = 0U;
        aether_sha256_transform(&ctx, ctx.buf);
        memset(ctx.buf, 0, 56U);
    }
    ctx.bitlen += (uint64_t)ctx.buf_len * 8ULL;
    for (j = 0; j < 8; j++) {
        ctx.buf[56 + j] = (uint8_t)((ctx.bitlen >> (56 - j * 8)) & 0xFFULL);
    }
    aether_sha256_transform(&ctx, ctx.buf);
    for (j = 0; j < 8; j++) {
        digest[j * 4 + 0] = (uint8_t)((ctx.state[j] >> 24) & 0xFFU);
        digest[j * 4 + 1] = (uint8_t)((ctx.state[j] >> 16) & 0xFFU);
        digest[j * 4 + 2] = (uint8_t)((ctx.state[j] >> 8) & 0xFFU);
        digest[j * 4 + 3] = (uint8_t)(ctx.state[j] & 0xFFU);
    }
    for (j = 0; j < 32; j++) {
        out_hex[j * 2] = hx[(digest[j] >> 4) & 0xFU];
        out_hex[j * 2 + 1] = hx[digest[j] & 0xFU];
    }
    out_hex[64] = '\0';
}

static double now_sec(int clk) {
    struct timespec ts;
    memset(&ts, 0, sizeof(ts));
    clock_gettime((clockid_t)clk, &ts);
    return (double)ts.tv_sec + (double)ts.tv_nsec * 1e-9;
}

static int cmp_double(const void *a, const void *b) {
    double da = *(const double *)a;
    double db = *(const double *)b;
    if (da < db) return -1;
    if (da > db) return 1;
    return 0;
}

typedef struct {
    const char *name;
    char sha256[65];
    uint64_t scalar_val;
    int iterations;
    double cpu_ms_total;
    double wall_ms_total;
    double p50_ms_per_call;
    double p95_ms_per_call;
    double p99_ms_per_call;
    double calls_per_sec;
} kernel_bench_res_t;

static void compute_stats(double *samples_ms, int n_batches, int batch_iters, double cpu_ms, double wall_ms, kernel_bench_res_t *out) {
    int i;
    qsort(samples_ms, (size_t)n_batches, sizeof(double), cmp_double);
    out->cpu_ms_total = cpu_ms;
    out->wall_ms_total = wall_ms;
    out->p50_ms_per_call = samples_ms[n_batches / 2] / (double)batch_iters;
    {
        int i95 = (int)((double)(n_batches - 1) * 0.95);
        int i99 = (int)((double)(n_batches - 1) * 0.99);
        out->p95_ms_per_call = samples_ms[i95] / (double)batch_iters;
        out->p99_ms_per_call = samples_ms[i99] / (double)batch_iters;
    }
    out->calls_per_sec = (wall_ms > 0.0) ? ((double)out->iterations / (wall_ms / 1000.0)) : 0.0;
}

static long read_proc_vmhwm_kib(void) {
    FILE *fp = fopen("/proc/self/status", "r");
    char line[256];
    long val = 0;
    if (!fp) return 0;
    while (fgets(line, sizeof(line), fp) != NULL) {
        if (strncmp(line, "VmHWM:", 6) == 0) {
            val = strtol(line + 6, NULL, 10);
            break;
        }
    }
    fclose(fp);
    return val;
}

int main(int argc, char **argv) {
    int iterations = 1000;
    int fast_iterations = 20000;
    int hamil_iterations = 2000;
    int micro_iterations = 500000;
    int warmup = 100;
    int seed = 1337;
    int i, b, k;
    const int n_batches = 25;
    double samples[25];
    kernel_bench_res_t results[17];
    long peak_rss_kib = 0;
    volatile uint32_t sink = 0;

    for (i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--iterations") == 0 && i + 1 < argc) {
            iterations = atoi(argv[++i]);
        } else if (strcmp(argv[i], "--fast-iterations") == 0 && i + 1 < argc) {
            fast_iterations = atoi(argv[++i]);
        } else if (strcmp(argv[i], "--hamil-iterations") == 0 && i + 1 < argc) {
            hamil_iterations = atoi(argv[++i]);
        } else if (strcmp(argv[i], "--micro-iterations") == 0 && i + 1 < argc) {
            micro_iterations = atoi(argv[++i]);
        } else if (strcmp(argv[i], "--warmup") == 0 && i + 1 < argc) {
            warmup = atoi(argv[++i]);
        } else if (strcmp(argv[i], "--seed") == 0 && i + 1 < argc) {
            seed = atoi(argv[++i]);
        }
    }
    if (iterations < 25) iterations = 25;
    if (fast_iterations < 25) fast_iterations = 25;
    if (hamil_iterations < 25) hamil_iterations = 25;
    if (micro_iterations < 25) micro_iterations = 25;

    aether_init_fixtures(seed);

    /* 1. vec_fma_like_f32 (n=1024) */
    {
        int batch_iters = fast_iterations / n_batches;
        int actual_iters = batch_iters * n_batches;
        double c0, c1, w0, w1;
        for (i = 0; i < warmup; i++) sink ^= (uint32_t)aether_vec_fma_like_f32(1024);
        c0 = now_sec(CLOCK_PROCESS_CPUTIME_ID); w0 = now_sec(CLOCK_MONOTONIC);
        for (b = 0; b < n_batches; b++) {
            double bw0 = now_sec(CLOCK_MONOTONIC);
            for (i = 0; i < batch_iters; i++) sink ^= (uint32_t)aether_vec_fma_like_f32(1024);
            samples[b] = (now_sec(CLOCK_MONOTONIC) - bw0) * 1000.0;
        }
        w1 = now_sec(CLOCK_MONOTONIC); c1 = now_sec(CLOCK_PROCESS_CPUTIME_ID);
        results[0].name = "vec_fma_like_f32";
        results[0].iterations = actual_iters;
        results[0].scalar_val = (uint64_t)(uint32_t)aether_vec_fma_like_f32(1024);
        aether_sha256_hex(aether_buf_out(), 1024U * sizeof(float), results[0].sha256);
        compute_stats(samples, n_batches, batch_iters, (c1 - c0) * 1000.0, (w1 - w0) * 1000.0, &results[0]);
    }

    /* 2. dot_i16_s (n=1024) */
    {
        int batch_iters = fast_iterations / n_batches;
        int actual_iters = batch_iters * n_batches;
        double c0, c1, w0, w1;
        int dot_val = 0;
        uint8_t le4[4];
        for (i = 0; i < warmup; i++) sink ^= (uint32_t)aether_dot_i16_s(1024);
        c0 = now_sec(CLOCK_PROCESS_CPUTIME_ID); w0 = now_sec(CLOCK_MONOTONIC);
        for (b = 0; b < n_batches; b++) {
            double bw0 = now_sec(CLOCK_MONOTONIC);
            for (i = 0; i < batch_iters; i++) { dot_val = aether_dot_i16_s(1024); sink ^= (uint32_t)dot_val; }
            samples[b] = (now_sec(CLOCK_MONOTONIC) - bw0) * 1000.0;
        }
        w1 = now_sec(CLOCK_MONOTONIC); c1 = now_sec(CLOCK_PROCESS_CPUTIME_ID);
        le4[0] = (uint8_t)((uint32_t)dot_val & 0xFFU); le4[1] = (uint8_t)(((uint32_t)dot_val >> 8) & 0xFFU);
        le4[2] = (uint8_t)(((uint32_t)dot_val >> 16) & 0xFFU); le4[3] = (uint8_t)(((uint32_t)dot_val >> 24) & 0xFFU);
        results[1].name = "dot_i16_s";
        results[1].iterations = actual_iters;
        results[1].scalar_val = (uint64_t)(uint32_t)dot_val;
        aether_sha256_hex(le4, 4U, results[1].sha256);
        compute_stats(samples, n_batches, batch_iters, (c1 - c0) * 1000.0, (w1 - w0) * 1000.0, &results[1]);
    }

    /* 3. fnv1a_hash32 (n=1024) */
    {
        int batch_iters = fast_iterations / n_batches;
        int actual_iters = batch_iters * n_batches;
        double c0, c1, w0, w1;
        uint32_t hval = 0;
        uint8_t le4[4];
        for (i = 0; i < warmup; i++) sink ^= aether_fnv1a_hash32(1024);
        c0 = now_sec(CLOCK_PROCESS_CPUTIME_ID); w0 = now_sec(CLOCK_MONOTONIC);
        for (b = 0; b < n_batches; b++) {
            double bw0 = now_sec(CLOCK_MONOTONIC);
            for (i = 0; i < batch_iters; i++) { hval = aether_fnv1a_hash32(1024); sink ^= hval; }
            samples[b] = (now_sec(CLOCK_MONOTONIC) - bw0) * 1000.0;
        }
        w1 = now_sec(CLOCK_MONOTONIC); c1 = now_sec(CLOCK_PROCESS_CPUTIME_ID);
        le4[0] = (uint8_t)(hval & 0xFFU); le4[1] = (uint8_t)((hval >> 8) & 0xFFU);
        le4[2] = (uint8_t)((hval >> 16) & 0xFFU); le4[3] = (uint8_t)((hval >> 24) & 0xFFU);
        results[2].name = "fnv1a_hash32";
        results[2].iterations = actual_iters;
        results[2].scalar_val = (uint64_t)hval;
        aether_sha256_hex(le4, 4U, results[2].sha256);
        compute_stats(samples, n_batches, batch_iters, (c1 - c0) * 1000.0, (w1 - w0) * 1000.0, &results[2]);
    }

    /* 4. mandelbrot_tile (32x32, max_iter=64) */
    {
        int batch_iters = iterations / n_batches;
        int actual_iters = batch_iters * n_batches;
        double c0, c1, w0, w1;
        int msum = 0;
        for (i = 0; i < warmup; i++) sink ^= (uint32_t)aether_mandelbrot_tile(32, 32, 64);
        c0 = now_sec(CLOCK_PROCESS_CPUTIME_ID); w0 = now_sec(CLOCK_MONOTONIC);
        for (b = 0; b < n_batches; b++) {
            double bw0 = now_sec(CLOCK_MONOTONIC);
            for (i = 0; i < batch_iters; i++) { msum = aether_mandelbrot_tile(32, 32, 64); sink ^= (uint32_t)msum; }
            samples[b] = (now_sec(CLOCK_MONOTONIC) - bw0) * 1000.0;
        }
        w1 = now_sec(CLOCK_MONOTONIC); c1 = now_sec(CLOCK_PROCESS_CPUTIME_ID);
        results[3].name = "mandelbrot_tile";
        results[3].iterations = actual_iters;
        results[3].scalar_val = (uint64_t)(uint32_t)msum;
        aether_sha256_hex(aether_buf_mandel(), 1024U * sizeof(aether_i32), results[3].sha256);
        compute_stats(samples, n_batches, batch_iters, (c1 - c0) * 1000.0, (w1 - w0) * 1000.0, &results[3]);
    }

    /* 5. hamiltonian_step (n=256, steps=32) */
    {
        int batch_iters = hamil_iterations / n_batches;
        int actual_iters = batch_iters * n_batches;
        double c0, c1, w0, w1;
        for (i = 0; i < warmup; i++) sink ^= (uint32_t)aether_hamiltonian_step(256, 32);
        c0 = now_sec(CLOCK_PROCESS_CPUTIME_ID); w0 = now_sec(CLOCK_MONOTONIC);
        for (b = 0; b < n_batches; b++) {
            double bw0 = now_sec(CLOCK_MONOTONIC);
            for (i = 0; i < batch_iters; i++) sink ^= (uint32_t)aether_hamiltonian_step(256, 32);
            samples[b] = (now_sec(CLOCK_MONOTONIC) - bw0) * 1000.0;
        }
        w1 = now_sec(CLOCK_MONOTONIC); c1 = now_sec(CLOCK_PROCESS_CPUTIME_ID);
        results[4].name = "hamiltonian_step";
        results[4].iterations = actual_iters;
        results[4].scalar_val = (uint64_t)(uint32_t)aether_hamiltonian_step(256, 32);
        aether_sha256_hex(aether_buf_out(), 256U * sizeof(float), results[4].sha256);
        compute_stats(samples, n_batches, batch_iters, (c1 - c0) * 1000.0, (w1 - w0) * 1000.0, &results[4]);
    }

    /* 6. anima_micro_step */
    {
        int batch_iters = micro_iterations / n_batches;
        int actual_iters = batch_iters * n_batches;
        double c0, c1, w0, w1;
        uint32_t acc = (uint32_t)seed;
        uint8_t le4[4];
        for (i = 0; i < warmup; i++) acc = aether_anima_micro_step(acc, (uint32_t)i);
        sink ^= acc; acc = (uint32_t)seed;
        c0 = now_sec(CLOCK_PROCESS_CPUTIME_ID); w0 = now_sec(CLOCK_MONOTONIC);
        for (b = 0; b < n_batches; b++) {
            double bw0 = now_sec(CLOCK_MONOTONIC);
            for (i = 0; i < batch_iters; i++) acc = aether_anima_micro_step(acc, (uint32_t)(b * batch_iters + i));
            samples[b] = (now_sec(CLOCK_MONOTONIC) - bw0) * 1000.0;
        }
        w1 = now_sec(CLOCK_MONOTONIC); c1 = now_sec(CLOCK_PROCESS_CPUTIME_ID);
        sink ^= acc;
        le4[0] = (uint8_t)(acc & 0xFFU); le4[1] = (uint8_t)((acc >> 8) & 0xFFU);
        le4[2] = (uint8_t)((acc >> 16) & 0xFFU); le4[3] = (uint8_t)((acc >> 24) & 0xFFU);
        results[5].name = "anima_micro_step";
        results[5].iterations = actual_iters;
        results[5].scalar_val = (uint64_t)acc;
        aether_sha256_hex(le4, 4U, results[5].sha256);
        compute_stats(samples, n_batches, batch_iters, (c1 - c0) * 1000.0, (w1 - w0) * 1000.0, &results[5]);
    }

    /* 7. sha256_bytes (n=1024) */
    {
        int batch_iters = hamil_iterations / n_batches;
        int actual_iters = batch_iters * n_batches;
        double c0, c1, w0, w1;
        int sres = 0;
        for (i = 0; i < warmup; i++) sink ^= (uint32_t)aether_sha256_bytes(1024);
        c0 = now_sec(CLOCK_PROCESS_CPUTIME_ID); w0 = now_sec(CLOCK_MONOTONIC);
        for (b = 0; b < n_batches; b++) {
            double bw0 = now_sec(CLOCK_MONOTONIC);
            for (i = 0; i < batch_iters; i++) { sres = aether_sha256_bytes(1024); sink ^= (uint32_t)sres; }
            samples[b] = (now_sec(CLOCK_MONOTONIC) - bw0) * 1000.0;
        }
        w1 = now_sec(CLOCK_MONOTONIC); c1 = now_sec(CLOCK_PROCESS_CPUTIME_ID);
        results[6].name = "sha256_bytes";
        results[6].iterations = actual_iters;
        results[6].scalar_val = (uint64_t)(uint32_t)sres;
        aether_sha256_hex(aether_buf_sha256(), 32U, results[6].sha256);
        compute_stats(samples, n_batches, batch_iters, (c1 - c0) * 1000.0, (w1 - w0) * 1000.0, &results[6]);
    }

    /* 8. julia_tile (32x32, max_iter=64) */
    {
        int batch_iters = iterations / n_batches;
        int actual_iters = batch_iters * n_batches;
        double c0, c1, w0, w1;
        int jsum = 0;
        for (i = 0; i < warmup; i++) sink ^= (uint32_t)aether_julia_tile(32, 32, 64);
        c0 = now_sec(CLOCK_PROCESS_CPUTIME_ID); w0 = now_sec(CLOCK_MONOTONIC);
        for (b = 0; b < n_batches; b++) {
            double bw0 = now_sec(CLOCK_MONOTONIC);
            for (i = 0; i < batch_iters; i++) { jsum = aether_julia_tile(32, 32, 64); sink ^= (uint32_t)jsum; }
            samples[b] = (now_sec(CLOCK_MONOTONIC) - bw0) * 1000.0;
        }
        w1 = now_sec(CLOCK_MONOTONIC); c1 = now_sec(CLOCK_PROCESS_CPUTIME_ID);
        results[7].name = "julia_tile";
        results[7].iterations = actual_iters;
        results[7].scalar_val = (uint64_t)(uint32_t)jsum;
        aether_sha256_hex(aether_buf_mandel(), 1024U * sizeof(aether_i32), results[7].sha256);
        compute_stats(samples, n_batches, batch_iters, (c1 - c0) * 1000.0, (w1 - w0) * 1000.0, &results[7]);
    }

    /* 9. wave_1d_step (n=256, steps=32) */
    {
        int batch_iters = hamil_iterations / n_batches;
        int actual_iters = batch_iters * n_batches;
        double c0, c1, w0, w1;
        int wres = 0;
        for (i = 0; i < warmup; i++) sink ^= (uint32_t)aether_wave_1d_step(256, 32);
        c0 = now_sec(CLOCK_PROCESS_CPUTIME_ID); w0 = now_sec(CLOCK_MONOTONIC);
        for (b = 0; b < n_batches; b++) {
            double bw0 = now_sec(CLOCK_MONOTONIC);
            for (i = 0; i < batch_iters; i++) { wres = aether_wave_1d_step(256, 32); sink ^= (uint32_t)wres; }
            samples[b] = (now_sec(CLOCK_MONOTONIC) - bw0) * 1000.0;
        }
        w1 = now_sec(CLOCK_MONOTONIC); c1 = now_sec(CLOCK_PROCESS_CPUTIME_ID);
        results[8].name = "wave_1d_step";
        results[8].iterations = actual_iters;
        results[8].scalar_val = (uint64_t)(uint32_t)wres;
        aether_sha256_hex(aether_buf_out(), 256U * sizeof(float), results[8].sha256);
        compute_stats(samples, n_batches, batch_iters, (c1 - c0) * 1000.0, (w1 - w0) * 1000.0, &results[8]);
    }

    /* 10. nbody_2d_step (n=16, steps=16) */
    {
        int batch_iters = hamil_iterations / n_batches;
        int actual_iters = batch_iters * n_batches;
        double c0, c1, w0, w1;
        int nres = 0;
        for (i = 0; i < warmup; i++) sink ^= (uint32_t)aether_nbody_2d_step(16, 16);
        c0 = now_sec(CLOCK_PROCESS_CPUTIME_ID); w0 = now_sec(CLOCK_MONOTONIC);
        for (b = 0; b < n_batches; b++) {
            double bw0 = now_sec(CLOCK_MONOTONIC);
            for (i = 0; i < batch_iters; i++) { nres = aether_nbody_2d_step(16, 16); sink ^= (uint32_t)nres; }
            samples[b] = (now_sec(CLOCK_MONOTONIC) - bw0) * 1000.0;
        }
        w1 = now_sec(CLOCK_MONOTONIC); c1 = now_sec(CLOCK_PROCESS_CPUTIME_ID);
        results[9].name = "nbody_2d_step";
        results[9].iterations = actual_iters;
        results[9].scalar_val = (uint64_t)(uint32_t)nres;
        aether_sha256_hex(aether_buf_out(), 64U * sizeof(float), results[9].sha256);
        compute_stats(samples, n_batches, batch_iters, (c1 - c0) * 1000.0, (w1 - w0) * 1000.0, &results[9]);
    }

    /* 11. voronoi_field (32x32, sites=12) */
    {
        int batch_iters = iterations / n_batches;
        int actual_iters = batch_iters * n_batches;
        double c0, c1, w0, w1;
        int vsum = 0;
        for (i = 0; i < warmup; i++) sink ^= (uint32_t)aether_voronoi_field(32, 32, 12, seed);
        c0 = now_sec(CLOCK_PROCESS_CPUTIME_ID); w0 = now_sec(CLOCK_MONOTONIC);
        for (b = 0; b < n_batches; b++) {
            double bw0 = now_sec(CLOCK_MONOTONIC);
            for (i = 0; i < batch_iters; i++) { vsum = aether_voronoi_field(32, 32, 12, seed); sink ^= (uint32_t)vsum; }
            samples[b] = (now_sec(CLOCK_MONOTONIC) - bw0) * 1000.0;
        }
        w1 = now_sec(CLOCK_MONOTONIC); c1 = now_sec(CLOCK_PROCESS_CPUTIME_ID);
        results[10].name = "voronoi_field";
        results[10].iterations = actual_iters;
        results[10].scalar_val = (uint64_t)(uint32_t)vsum;
        aether_sha256_hex(aether_buf_mandel(), 1024U * sizeof(aether_i32), results[10].sha256);
        compute_stats(samples, n_batches, batch_iters, (c1 - c0) * 1000.0, (w1 - w0) * 1000.0, &results[10]);
    }

    /* 12. fft_1d (n=64, forward) */
    {
        int batch_iters = hamil_iterations / n_batches;
        int actual_iters = batch_iters * n_batches;
        double c0, c1, w0, w1;
        int fres = 0;
        for (i = 0; i < warmup; i++) { aether_fft_preset(64, 0); sink ^= (uint32_t)aether_fft_1d(64, 0); }
        c0 = now_sec(CLOCK_PROCESS_CPUTIME_ID); w0 = now_sec(CLOCK_MONOTONIC);
        for (b = 0; b < n_batches; b++) {
            double bw0 = now_sec(CLOCK_MONOTONIC);
            for (i = 0; i < batch_iters; i++) { aether_fft_preset(64, 0); fres = aether_fft_1d(64, 0); sink ^= (uint32_t)fres; }
            samples[b] = (now_sec(CLOCK_MONOTONIC) - bw0) * 1000.0;
        }
        w1 = now_sec(CLOCK_MONOTONIC); c1 = now_sec(CLOCK_PROCESS_CPUTIME_ID);
        results[11].name = "fft_1d";
        results[11].iterations = actual_iters;
        results[11].scalar_val = (uint64_t)(uint32_t)fres;
        aether_sha256_hex(aether_buf_out(), 128U * sizeof(float), results[11].sha256);
        compute_stats(samples, n_batches, batch_iters, (c1 - c0) * 1000.0, (w1 - w0) * 1000.0, &results[11]);
    }

    /* 13. matmul_tiled_f32 (dim=16) */
    {
        int batch_iters = hamil_iterations / n_batches;
        int actual_iters = batch_iters * n_batches;
        double c0, c1, w0, w1;
        int mres = 0;
        for (i = 0; i < warmup; i++) sink ^= (uint32_t)aether_matmul_tiled_f32(16);
        c0 = now_sec(CLOCK_PROCESS_CPUTIME_ID); w0 = now_sec(CLOCK_MONOTONIC);
        for (b = 0; b < n_batches; b++) {
            double bw0 = now_sec(CLOCK_MONOTONIC);
            for (i = 0; i < batch_iters; i++) { mres = aether_matmul_tiled_f32(16); sink ^= (uint32_t)mres; }
            samples[b] = (now_sec(CLOCK_MONOTONIC) - bw0) * 1000.0;
        }
        w1 = now_sec(CLOCK_MONOTONIC); c1 = now_sec(CLOCK_PROCESS_CPUTIME_ID);
        results[12].name = "matmul_tiled_f32";
        results[12].iterations = actual_iters;
        results[12].scalar_val = (uint64_t)(uint32_t)mres;
        aether_sha256_hex(aether_buf_mat_c(), 256U * sizeof(float), results[12].sha256);
        compute_stats(samples, n_batches, batch_iters, (c1 - c0) * 1000.0, (w1 - w0) * 1000.0, &results[12]);
    }

    /* 14. gemm_i8 (dim=16) */
    {
        int batch_iters = hamil_iterations / n_batches;
        int actual_iters = batch_iters * n_batches;
        double c0, c1, w0, w1;
        int gres = 0;
        for (i = 0; i < warmup; i++) sink ^= (uint32_t)aether_gemm_i8(16);
        c0 = now_sec(CLOCK_PROCESS_CPUTIME_ID); w0 = now_sec(CLOCK_MONOTONIC);
        for (b = 0; b < n_batches; b++) {
            double bw0 = now_sec(CLOCK_MONOTONIC);
            for (i = 0; i < batch_iters; i++) { gres = aether_gemm_i8(16); sink ^= (uint32_t)gres; }
            samples[b] = (now_sec(CLOCK_MONOTONIC) - bw0) * 1000.0;
        }
        w1 = now_sec(CLOCK_MONOTONIC); c1 = now_sec(CLOCK_PROCESS_CPUTIME_ID);
        results[13].name = "gemm_i8";
        results[13].iterations = actual_iters;
        results[13].scalar_val = (uint64_t)(uint32_t)gres;
        aether_sha256_hex(aether_buf_i32_c(), 256U * sizeof(aether_i32), results[13].sha256);
        compute_stats(samples, n_batches, batch_iters, (c1 - c0) * 1000.0, (w1 - w0) * 1000.0, &results[13]);
    }

    /* 15. interval_poly_f32 (n=128, deg=4) */
    {
        int batch_iters = hamil_iterations / n_batches;
        int actual_iters = batch_iters * n_batches;
        double c0, c1, w0, w1;
        int ires = 0;
        for (i = 0; i < warmup; i++) sink ^= (uint32_t)aether_interval_poly_f32(128, 4);
        c0 = now_sec(CLOCK_PROCESS_CPUTIME_ID); w0 = now_sec(CLOCK_MONOTONIC);
        for (b = 0; b < n_batches; b++) {
            double bw0 = now_sec(CLOCK_MONOTONIC);
            for (i = 0; i < batch_iters; i++) { ires = aether_interval_poly_f32(128, 4); sink ^= (uint32_t)ires; }
            samples[b] = (now_sec(CLOCK_MONOTONIC) - bw0) * 1000.0;
        }
        w1 = now_sec(CLOCK_MONOTONIC); c1 = now_sec(CLOCK_PROCESS_CPUTIME_ID);
        results[14].name = "interval_poly_f32";
        results[14].iterations = actual_iters;
        results[14].scalar_val = (uint64_t)(uint32_t)ires;
        aether_sha256_hex(aether_buf_out(), 256U * sizeof(float), results[14].sha256);
        compute_stats(samples, n_batches, batch_iters, (c1 - c0) * 1000.0, (w1 - w0) * 1000.0, &results[14]);
    }

    /* 16. quat_julia_tile (32x32, max_iter=48) */
    {
        int batch_iters = iterations / n_batches;
        int actual_iters = batch_iters * n_batches;
        double c0, c1, w0, w1;
        int qsum = 0;
        for (i = 0; i < warmup; i++) sink ^= (uint32_t)aether_quat_julia_tile(32, 32, 48);
        c0 = now_sec(CLOCK_PROCESS_CPUTIME_ID); w0 = now_sec(CLOCK_MONOTONIC);
        for (b = 0; b < n_batches; b++) {
            double bw0 = now_sec(CLOCK_MONOTONIC);
            for (i = 0; i < batch_iters; i++) { qsum = aether_quat_julia_tile(32, 32, 48); sink ^= (uint32_t)qsum; }
            samples[b] = (now_sec(CLOCK_MONOTONIC) - bw0) * 1000.0;
        }
        w1 = now_sec(CLOCK_MONOTONIC); c1 = now_sec(CLOCK_PROCESS_CPUTIME_ID);
        results[15].name = "quat_julia_tile";
        results[15].iterations = actual_iters;
        results[15].scalar_val = (uint64_t)(uint32_t)qsum;
        aether_sha256_hex(aether_buf_mandel(), 1024U * sizeof(aether_i32), results[15].sha256);
        compute_stats(samples, n_batches, batch_iters, (c1 - c0) * 1000.0, (w1 - w0) * 1000.0, &results[15]);
    }

    /* 17. monte_carlo_sim (samples=256, seed=seed) */
    {
        int batch_iters = iterations / n_batches;
        int actual_iters = batch_iters * n_batches;
        double c0, c1, w0, w1;
        int mcres = 0;
        for (i = 0; i < warmup; i++) sink ^= (uint32_t)aether_monte_carlo_sim(256, seed);
        c0 = now_sec(CLOCK_PROCESS_CPUTIME_ID); w0 = now_sec(CLOCK_MONOTONIC);
        for (b = 0; b < n_batches; b++) {
            double bw0 = now_sec(CLOCK_MONOTONIC);
            for (i = 0; i < batch_iters; i++) { mcres = aether_monte_carlo_sim(256, seed); sink ^= (uint32_t)mcres; }
            samples[b] = (now_sec(CLOCK_MONOTONIC) - bw0) * 1000.0;
        }
        w1 = now_sec(CLOCK_MONOTONIC); c1 = now_sec(CLOCK_PROCESS_CPUTIME_ID);
        results[16].name = "monte_carlo_sim";
        results[16].iterations = actual_iters;
        results[16].scalar_val = (uint64_t)(uint32_t)mcres;
        aether_sha256_hex(aether_buf_mc_out(), 8U * sizeof(aether_i32), results[16].sha256);
        compute_stats(samples, n_batches, batch_iters, (c1 - c0) * 1000.0, (w1 - w0) * 1000.0, &results[16]);
    }

    peak_rss_kib = read_proc_vmhwm_kib();

#ifndef AETHER_COMPILER_NAME
#define AETHER_COMPILER_NAME "native"
#endif

    printf("{\"compiler\":\"%s\",\"seed\":%d,\"peak_rss_kib\":%ld,\"sink\":%u,\"kernels\":{",
           AETHER_COMPILER_NAME, seed, peak_rss_kib, (unsigned int)sink);
    for (k = 0; k < 17; k++) {
        printf("\"%s\":{\"sha256\":\"%s\",\"scalar_val\":%llu,\"iterations\":%d,"
               "\"cpu_ms_total\":%.6f,\"wall_ms_total\":%.6f,"
               "\"p50_ms_per_call\":%.9f,\"p95_ms_per_call\":%.9f,\"p99_ms_per_call\":%.9f,"
               "\"calls_per_sec\":%.2f}%s",
               results[k].name, results[k].sha256,
               (unsigned long long)results[k].scalar_val, results[k].iterations,
               results[k].cpu_ms_total, results[k].wall_ms_total,
               results[k].p50_ms_per_call, results[k].p95_ms_per_call, results[k].p99_ms_per_call,
               results[k].calls_per_sec, (k < 16) ? "," : "");
    }
    printf("}}\n");
    return 0;
}
