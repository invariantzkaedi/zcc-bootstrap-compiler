/* SPDX-License-Identifier: MIT */
/* tests/verify_zmath_cr_2p32.c — Exhaustive 2^32 binary32 qualification for include/zmath_cr.h
   Compile:
     gcc -O3 -fno-builtin -c tests/zmath_cr_cand_unit.c -o build/zmath_cr_cand_unit.o
     gcc -O2 -fno-builtin -c tests/zmath_cr_ref_oracle.c -o build/zmath_cr_ref_oracle.o
     gcc -O3 -fopenmp tests/verify_zmath_cr_2p32.c build/zmath_cr_cand_unit.o build/zmath_cr_ref_oracle.o -lm -o build/verify_zmath_cr_2p32.bin
*/
#include <math.h>
#include <omp.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

extern float zmath_cand_sqrtf(float x);
extern float zmath_cand_expf(float x);
extern float zmath_cand_logf(float x);
extern float zmath_cand_sinf(float x);
extern float zmath_cand_cosf(float x);
extern float zmath_cand_atan2f(float y, float x);

extern float zmath_ref_sqrtf(float x, uint64_t *tally);
extern float zmath_ref_expf(float x, uint64_t *tally);
extern float zmath_ref_logf(float x, uint64_t *tally);
extern float zmath_ref_sinf(float x, uint64_t *tally);
extern float zmath_ref_cosf(float x, uint64_t *tally);
extern float zmath_ref_atan2f(float y, float x, uint64_t *tally);

static inline float u2f_bits(uint32_t u) {
    float f;
    memcpy(&f, &u, sizeof(f));
    return f;
}

static inline uint32_t f2u_bits(float f) {
    uint32_t u;
    memcpy(&u, &f, sizeof(u));
    return u;
}

static inline int32_t ordered_f32_idx(uint32_t u) {
    return (u & 0x80000000u) ? -(int32_t)(u & 0x7fffffffu) : (int32_t)u;
}

static inline uint32_t ulp_dist(uint32_t ua, uint32_t ub) {
    int na = ((ua & 0x7fffffffu) > 0x7f800000u);
    int nb = ((ub & 0x7fffffffu) > 0x7f800000u);
    if (na && nb) return 0u;
    if (na || nb) return 0xffffffffu;
    if ((ua & 0x7fffffffu) == 0u && (ub & 0x7fffffffu) == 0u) return 0u;
    int64_t ia = (int64_t)ordered_f32_idx(ua);
    int64_t ib = (int64_t)ordered_f32_idx(ub);
    int64_t d = ia - ib;
    return (uint32_t)(d < 0 ? -d : d);
}

#define MAX_SAMPLES 64

static void sweep_unary(int fn_id, const char *name) {
    uint64_t ulp_0 = 0, ulp_1 = 0, ulp_gt1 = 0, sign_mis = 0;
    uint64_t executed_count = 0, ref_calls = 0;
    uint64_t sum_u = 0, sum_u2_mod64 = 0;
    uint64_t cand_hash = 0, ref_hash = 0;
    uint32_t xor_u = 0;
    uint32_t max_ulp = 0, worst_ux = 0;
    uint32_t samples[MAX_SAMPLES];
    int sample_cnt = 0;
    uint32_t *buckets = (uint32_t *)calloc(65536u, sizeof(uint32_t));
    if (!buckets) abort();
    double t0 = omp_get_wtime();

    #pragma omp parallel reduction(+:ulp_0,ulp_1,ulp_gt1,sign_mis,executed_count,ref_calls,sum_u,sum_u2_mod64,cand_hash,ref_hash) reduction(^:xor_u)
    {
        uint32_t loc_max = 0, loc_worst = 0;
        uint32_t loc_s[MAX_SAMPLES];
        int loc_sc = 0;
        uint64_t loc_ref_calls = 0;
        uint32_t *loc_buckets = (uint32_t *)calloc(65536u, sizeof(uint32_t));
        if (!loc_buckets) abort();

        #pragma omp for schedule(static)
        for (uint64_t u = 0; u < 4294967296ULL; u++) {
#ifdef NC_SKIP_RANGE
            if (u >= 0x12340000ULL && u < 0x12341000ULL) continue;
#endif
#ifdef NC_DUP_RANGE
            uint32_t eff_u = (u >= 0x12340000ULL && u < 0x12350000ULL)
                ? (uint32_t)(u - 0x10000ULL)
                : (uint32_t)u;
#else
            uint32_t eff_u = (uint32_t)u;
#endif
            float x = u2f_bits(eff_u);
            float got, ref;
            if (fn_id == 0) {
                got = zmath_cand_sqrtf(x);
#ifdef NC_SUB_CAND_FOR_REF
                ref = got;
#else
                ref = zmath_ref_sqrtf(x, &loc_ref_calls);
#endif
            } else if (fn_id == 1) {
                got = zmath_cand_expf(x);
#ifdef NC_SUB_CAND_FOR_REF
                ref = got;
#else
                ref = zmath_ref_expf(x, &loc_ref_calls);
#endif
            } else if (fn_id == 2) {
                got = zmath_cand_logf(x);
#ifdef NC_SUB_CAND_FOR_REF
                ref = got;
#else
                ref = zmath_ref_logf(x, &loc_ref_calls);
#endif
            } else if (fn_id == 3) {
                got = zmath_cand_sinf(x);
#ifdef NC_SUB_CAND_FOR_REF
                ref = got;
#else
                ref = zmath_ref_sinf(x, &loc_ref_calls);
#endif
            } else {
                got = zmath_cand_cosf(x);
#ifdef NC_SUB_CAND_FOR_REF
                ref = got;
#else
                ref = zmath_ref_cosf(x, &loc_ref_calls);
#endif
            }
            uint32_t ug = f2u_bits(got);
            uint32_t ur = f2u_bits(ref);
#ifdef NC_ERR_1ULP
            if (eff_u == 0x3f800000u) ug ^= 1u;
#endif
            uint32_t d = ulp_dist(ug, ur);

            executed_count++;
            sum_u += (uint64_t)eff_u;
            sum_u2_mod64 += (uint64_t)eff_u * (uint64_t)eff_u;
            xor_u ^= eff_u;
            loc_buckets[eff_u >> 16]++;
            cand_hash += ((uint64_t)ug * 0x9E3779B97F4A7C15ULL) ^ (uint64_t)eff_u;
            ref_hash += ((uint64_t)ur * 0x9E3779B97F4A7C15ULL) ^ (uint64_t)eff_u;

            if (!isnan(ref) && (ug >> 31) != (ur >> 31) && ((ug & 0x7fffffffu) != 0u || (ur & 0x7fffffffu) != 0u)) {
                sign_mis++;
            }
            if (d == 0u) {
                ulp_0++;
            } else {
                if (d == 1u) ulp_1++;
                else ulp_gt1++;
                if (d > loc_max) { loc_max = d; loc_worst = eff_u; }
                if (loc_sc < MAX_SAMPLES) loc_s[loc_sc++] = eff_u;
            }
        }
        ref_calls += loc_ref_calls;
        #pragma omp critical
        {
            for (uint32_t b = 0; b < 65536u; b++) buckets[b] += loc_buckets[b];
            if (loc_max > max_ulp) { max_ulp = loc_max; worst_ux = loc_worst; }
            for (int i = 0; i < loc_sc && sample_cnt < MAX_SAMPLES; i++) {
                samples[sample_cnt++] = loc_s[i];
            }
        }
        free(loc_buckets);
    }

    uint32_t buckets_valid = 0, buckets_bad = 0;
    uint32_t min_bucket = 0xffffffffu, max_bucket = 0u;
    for (uint32_t b = 0; b < 65536u; b++) {
        uint32_t cnt = buckets[b];
        if (cnt == 65536u) buckets_valid++;
        else buckets_bad++;
        if (cnt < min_bucket) min_bucket = cnt;
        if (cnt > max_bucket) max_bucket = cnt;
    }
    free(buckets);

    double dt = omp_get_wtime() - t0;
    printf("{\"fn\":\"%s\",\"elapsed_s\":%.3f,\"executed_count\":%llu,\"ref_calls\":%llu,"
           "\"ulp_0\":%llu,\"ulp_1\":%llu,\"ulp_gt1\":%llu,\"max_ulp\":%u,\"sign_mis\":%llu,"
           "\"sum_u\":%llu,\"sum_u2_mod64\":%llu,\"xor_u\":%u,"
           "\"buckets_valid\":%u,\"buckets_bad\":%u,\"min_bucket\":%u,\"max_bucket\":%u,"
           "\"cand_hash\":\"0x%016llx\",\"ref_hash\":\"0x%016llx\","
           "\"worst_ux\":\"0x%08x\",\"non0_samples\":[",
           name, dt, (unsigned long long)executed_count, (unsigned long long)ref_calls,
           (unsigned long long)ulp_0, (unsigned long long)ulp_1, (unsigned long long)ulp_gt1,
           max_ulp, (unsigned long long)sign_mis,
           (unsigned long long)sum_u, (unsigned long long)sum_u2_mod64, xor_u,
           buckets_valid, buckets_bad, min_bucket, max_bucket,
           (unsigned long long)cand_hash, (unsigned long long)ref_hash, worst_ux);
    for (int i = 0; i < sample_cnt; i++) {
        printf("%s\"0x%08x\"", i ? "," : "", samples[i]);
    }
    printf("]}\n");
    fflush(stdout);
}

static void sweep_atan2(void) {
    uint64_t vectors = 50000000ULL, ulp_0 = 0, ulp_1 = 0, ulp_gt1 = 0, ref_calls = 0;
    uint32_t max_ulp = 0, wx = 0, wy = 0;
    double t0 = omp_get_wtime();

    #pragma omp parallel reduction(+:ulp_0,ulp_1,ulp_gt1,ref_calls)
    {
        int tid = omp_get_thread_num();
        uint64_t rng = 0x9E3779B97F4A7C15ULL ^ ((uint64_t)(tid + 1) * 0xBF58476D1CE4E5B9ULL);
        uint32_t loc_max = 0, lwx = 0, lwy = 0;
        uint64_t loc_ref_calls = 0;
        #pragma omp for schedule(static)
        for (uint64_t i = 0; i < vectors; i++) {
            rng ^= rng >> 12; rng ^= rng << 25; rng ^= rng >> 27;
            uint32_t uy = (uint32_t)(rng * 0x2545F4914F6CDD1DULL);
            uint32_t ux = (uint32_t)((rng >> 32) ^ (i * 2654435761u));
            float y = u2f_bits(uy), x = u2f_bits(ux);
            float got = zmath_cand_atan2f(y, x);
            float ref = zmath_ref_atan2f(y, x, &loc_ref_calls);
            uint32_t d = ulp_dist(f2u_bits(got), f2u_bits(ref));
            if (d == 0u) ulp_0++;
            else if (d == 1u) ulp_1++;
            else ulp_gt1++;
            if (d > loc_max) { loc_max = d; lwx = ux; lwy = uy; }
        }
        ref_calls += loc_ref_calls;
        #pragma omp critical
        {
            if (loc_max > max_ulp) { max_ulp = loc_max; wx = lwx; wy = lwy; }
        }
    }
    double dt = omp_get_wtime() - t0;
    printf("{\"fn\":\"zm_atan2f_50m\",\"elapsed_s\":%.3f,\"vectors\":%llu,\"ref_calls\":%llu,"
           "\"ulp_0\":%llu,\"ulp_1\":%llu,\"ulp_gt1\":%llu,\"max_ulp\":%u,"
           "\"worst_ux\":\"0x%08x\",\"worst_uy\":\"0x%08x\"}\n",
           dt, (unsigned long long)vectors, (unsigned long long)ref_calls,
           (unsigned long long)ulp_0, (unsigned long long)ulp_1, (unsigned long long)ulp_gt1,
           max_ulp, wx, wy);
    fflush(stdout);
}

static int eval_hex_mode(void) {
    char buf[64];
    while (fgets(buf, sizeof(buf), stdin) != NULL) {
        unsigned long uval = 0;
        if (sscanf(buf, "%lx", &uval) != 1) continue;
        uint32_t u = (uint32_t)uval;
        float x = u2f_bits(u);
        printf("%08x %08x %08x %08x %08x %08x\n",
               u,
               f2u_bits(zmath_cand_sqrtf(x)),
               f2u_bits(zmath_cand_expf(x)),
               f2u_bits(zmath_cand_logf(x)),
               f2u_bits(zmath_cand_sinf(x)),
               f2u_bits(zmath_cand_cosf(x)));
    }
    fflush(stdout);
    return 0;
}

int main(int argc, char **argv) {
    if (argc >= 2 && strcmp(argv[1], "--eval-hex") == 0) {
        return eval_hex_mode();
    }
    if (argc >= 3 && strcmp(argv[1], "--fn") == 0) {
        if (strcmp(argv[2], "zm_sqrtf") == 0) { sweep_unary(0, "zm_sqrtf"); return 0; }
        if (strcmp(argv[2], "zm_expf") == 0) { sweep_unary(1, "zm_expf"); return 0; }
        if (strcmp(argv[2], "zm_logf") == 0) { sweep_unary(2, "zm_logf"); return 0; }
        if (strcmp(argv[2], "zm_sinf") == 0) { sweep_unary(3, "zm_sinf"); return 0; }
        if (strcmp(argv[2], "zm_cosf") == 0) { sweep_unary(4, "zm_cosf"); return 0; }
        fprintf(stderr, "Unknown --fn: %s\n", argv[2]);
        return 2;
    }
    sweep_unary(0, "zm_sqrtf");
    sweep_unary(1, "zm_expf");
    sweep_unary(2, "zm_logf");
    sweep_unary(3, "zm_sinf");
    sweep_unary(4, "zm_cosf");
    sweep_atan2();
    return 0;
}
