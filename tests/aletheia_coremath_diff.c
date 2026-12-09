/* SPDX-License-Identifier: MIT */
/* tests/aletheia_coremath_diff.c — G17 Differential Comparison: zmath_cr vs Pinned INRIA CORE-MATH
   Links build/zmath_cr_cand_unit.o against INRIA CORE-MATH binary32 cr_{expf,logf,sinf,cosf,atan2f}.
*/
#define _POSIX_C_SOURCE 200809L
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <pthread.h>

extern float zmath_cand_expf(float x);
extern float zmath_cand_logf(float x);
extern float zmath_cand_sinf(float x);
extern float zmath_cand_cosf(float x);
extern float zmath_cand_atan2f(float y, float x);

extern float cr_expf(float x);
extern float cr_logf(float x);
extern float cr_sinf(float x);
extern float cr_cosf(float x);
extern float cr_atan2f(float y, float x);

typedef enum { CM_EXP = 0, CM_LOG = 1, CM_SIN = 2, CM_COS = 3 } cm_fn_t;

static inline uint32_t f2u(float f) { uint32_t u; memcpy(&u, &f, 4); return u; }
static inline float u2f(uint32_t u) { float f; memcpy(&f, &u, 4); return f; }
static inline int is_nan32(uint32_t u) { return (u & 0x7FFFFFFFu) > 0x7F800000u; }

static volatile int g_nc = 0;

typedef struct {
    int tid, nthreads;
    cm_fn_t fn;
    uint64_t count, mismatches;
    uint32_t xor_sum, first_x, first_cand, first_ref;
    __uint128_t add_sum;
} cm_job_t;

static void *cm_worker(void *arg) {
    cm_job_t *j = (cm_job_t *)arg;
    uint64_t s = ((uint64_t)j->tid * 0x100000000ULL) / (uint64_t)j->nthreads;
    uint64_t e = ((uint64_t)(j->tid + 1) * 0x100000000ULL) / (uint64_t)j->nthreads;
    uint64_t cnt = 0, mm = 0;
    uint32_t xs = 0;
    __uint128_t as = 0;
    for (uint64_t it = s; it < e; it++) {
        uint32_t ux = (uint32_t)it;
        cnt++; xs ^= ux; as += ux;
        float fx = u2f(ux);
        uint32_t cand = 0, ref = 0;
        switch (j->fn) {
            case CM_EXP: cand = f2u(zmath_cand_expf(fx)); ref = f2u(cr_expf(fx)); break;
            case CM_LOG: cand = f2u(zmath_cand_logf(fx)); ref = f2u(cr_logf(fx)); break;
            case CM_SIN: cand = f2u(zmath_cand_sinf(fx)); ref = f2u(cr_sinf(fx)); break;
            case CM_COS: cand = f2u(zmath_cand_cosf(fx)); ref = f2u(cr_cosf(fx)); break;
        }
        if (g_nc == 1 && ux == 0x3F800001u) cand ^= 1u;
        if (cand != ref && !(is_nan32(cand) && is_nan32(ref))) {
            if (mm == 0) { j->first_x = ux; j->first_cand = cand; j->first_ref = ref; }
            mm++;
        }
    }
    j->count = cnt; j->xor_sum = xs; j->add_sum = as; j->mismatches = mm;
    return NULL;
}

static int run_unary(cm_fn_t fn, const char *name, int nthreads) {
    struct timespec t0, t1;
    clock_gettime(CLOCK_MONOTONIC, &t0);
    pthread_t th[32]; cm_job_t jobs[32];
    if (nthreads > 32) nthreads = 32;
    for (int i = 0; i < nthreads; i++) {
        memset(&jobs[i], 0, sizeof(jobs[i]));
        jobs[i].tid = i; jobs[i].nthreads = nthreads; jobs[i].fn = fn;
        pthread_create(&th[i], NULL, cm_worker, &jobs[i]);
    }
    uint64_t tot = 0, mm = 0; uint32_t xs = 0, bx = 0, bc = 0, br = 0; __uint128_t as = 0;
    for (int i = 0; i < nthreads; i++) {
        pthread_join(th[i], NULL);
        tot += jobs[i].count; xs ^= jobs[i].xor_sum; as += jobs[i].add_sum;
        if (jobs[i].mismatches && mm == 0) {
            bx = jobs[i].first_x; bc = jobs[i].first_cand; br = jobs[i].first_ref;
        }
        mm += jobs[i].mismatches;
    }
    clock_gettime(CLOCK_MONOTONIC, &t1);
    double dt = (t1.tv_sec - t0.tv_sec) + (t1.tv_nsec - t0.tv_nsec) * 1e-9;
    const __uint128_t exp_sum = (((__uint128_t)0xFFFFFFFFULL) * ((__uint128_t)0x80000000ULL));
    int cov_ok = (tot == 0x100000000ULL) && (xs == 0u) && (as == exp_sum);
    printf("COREMATH FN=%-5s count=%llu cov_ok=%d mismatches=%llu time=%.2fs\n",
           name, (unsigned long long)tot, cov_ok, (unsigned long long)mm, dt);
    if (mm > 0) {
        fprintf(stderr, "COREMATH_MISMATCH %s: x=0x%08x cand=0x%08x cr=0x%08x\n", name, bx, bc, br);
    }
    return (cov_ok && mm == 0) ? 0 : 1;
}

typedef struct {
    int tid, nthreads;
    uint64_t total_pairs, mismatches;
    uint32_t fy, fx, fc, fr;
} cm_atan2_job_t;

static void *cm_atan2_worker(void *arg) {
    cm_atan2_job_t *j = (cm_atan2_job_t *)arg;
    uint64_t per = j->total_pairs / (uint64_t)j->nthreads;
    uint64_t rng = 0xD1B54A32D192ED03ULL ^ ((uint64_t)(j->tid + 1) * 0x9E3779B97F4A7C15ULL);
    uint64_t mm = 0;
    for (uint64_t i = 0; i < per; i++) {
        rng = rng * 6364136223846793005ULL + 1442695040888963407ULL;
        uint32_t uy = (uint32_t)(rng >> 32);
        rng = rng * 6364136223846793005ULL + 1442695040888963407ULL;
        uint32_t ux = (uint32_t)(rng >> 32);
        uint32_t cand = f2u(zmath_cand_atan2f(u2f(uy), u2f(ux)));
        uint32_t ref = f2u(cr_atan2f(u2f(uy), u2f(ux)));
        if (cand != ref && !(is_nan32(cand) && is_nan32(ref))) {
            if (mm == 0) { j->fy = uy; j->fx = ux; j->fc = cand; j->fr = ref; }
            mm++;
        }
    }
    j->mismatches = mm;
    return NULL;
}

static int run_atan2(int nthreads) {
    uint32_t specials[] = {
        0x00000000u, 0x80000000u, 0x3F800000u, 0xBF800000u,
        0x7F800000u, 0xFF800000u, 0x7FC00000u, 0x00000001u,
        0x80000001u, 0x00800000u, 0x80800000u, 0x7F7FFFFFu,
        0xFF7FFFFFu, 0x3F3504F3u, 0xBF3504F3u, 0x40000000u,
    };
    int ns = (int)(sizeof(specials) / sizeof(specials[0]));
    uint64_t sp = 0, mm = 0;
    for (int iy = 0; iy < ns; iy++) {
        for (int ix = 0; ix < ns; ix++) {
            uint32_t uy = specials[iy], ux = specials[ix];
            uint32_t cand = f2u(zmath_cand_atan2f(u2f(uy), u2f(ux)));
            uint32_t ref = f2u(cr_atan2f(u2f(uy), u2f(ux)));
            sp++;
            if (cand != ref && !(is_nan32(cand) && is_nan32(ref))) {
                fprintf(stderr, "COREMATH_ATAN2_SPECIAL_MISMATCH y=0x%08x x=0x%08x cand=0x%08x cr=0x%08x\n", uy, ux, cand, ref);
                mm++;
            }
        }
    }
    uint64_t rng = 0x123456789ABCDEF0ULL, st = 1000000ULL;
    for (uint64_t i = 0; i < st; i++) {
        rng = rng * 6364136223846793005ULL + 1442695040888963407ULL;
        uint32_t uy = (uint32_t)(rng >> 32) & 0x7F7FFFFFu;
        uint32_t ux;
        if (i % 4 == 0) ux = uy ^ (uint32_t)(i & 0xFFu);
        else if (i % 4 == 1) ux = 0x3F800000u ^ ((uint32_t)i);
        else if (i % 4 == 2) { ux = uy; uy = (uy & 0x007FFFFFu) | 0x00800000u; }
        else ux = ((uint32_t)(rng & 0xFFFFFFFFu)) & 0x7F7FFFFFu;
        if (i & 8) uy |= 0x80000000u;
        if (i & 16) ux |= 0x80000000u;
        uint32_t cand = f2u(zmath_cand_atan2f(u2f(uy), u2f(ux)));
        uint32_t ref = f2u(cr_atan2f(u2f(uy), u2f(ux)));
        if (cand != ref && !(is_nan32(cand) && is_nan32(ref))) {
            if (mm == 0) fprintf(stderr, "COREMATH_ATAN2_STRUCT_MISMATCH y=0x%08x x=0x%08x cand=0x%08x cr=0x%08x\n", uy, ux, cand, ref);
            mm++;
        }
    }
    if (nthreads > 32) nthreads = 32;
    pthread_t th[32]; cm_atan2_job_t jobs[32];
    uint64_t rc = 10000000ULL - (10000000ULL % (uint64_t)nthreads);
    for (int i = 0; i < nthreads; i++) {
        memset(&jobs[i], 0, sizeof(jobs[i]));
        jobs[i].tid = i; jobs[i].nthreads = nthreads; jobs[i].total_pairs = rc;
        pthread_create(&th[i], NULL, cm_atan2_worker, &jobs[i]);
    }
    for (int i = 0; i < nthreads; i++) {
        pthread_join(th[i], NULL);
        if (jobs[i].mismatches && mm == 0) {
            fprintf(stderr, "COREMATH_ATAN2_RAND_MISMATCH y=0x%08x x=0x%08x cand=0x%08x cr=0x%08x\n",
                    jobs[i].fy, jobs[i].fx, jobs[i].fc, jobs[i].fr);
        }
        mm += jobs[i].mismatches;
    }
    printf("COREMATH_ATAN2 special=%llu structured=%llu random=%llu mismatches=%llu\n",
           (unsigned long long)sp, (unsigned long long)st, (unsigned long long)rc, (unsigned long long)mm);
    return mm == 0 ? 0 : 1;
}

int main(int argc, char **argv) {
    int nthreads = 16;
    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--nc") == 0 && i + 1 < argc) g_nc = atoi(argv[++i]);
    }
    if (g_nc == 1) {
        return run_unary(CM_LOG, "logf", nthreads);
    }
    int r = 0;
    r |= run_unary(CM_EXP, "expf", nthreads);
    r |= run_unary(CM_LOG, "logf", nthreads);
    r |= run_unary(CM_SIN, "sinf", nthreads);
    r |= run_unary(CM_COS, "cosf", nthreads);
    r |= run_atan2(nthreads);
    return r;
}
