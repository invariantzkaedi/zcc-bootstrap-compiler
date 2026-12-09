/* SPDX-License-Identifier: MIT */
/* tests/zmath_cr_ref_oracle.c — Separate TU for independent double-libm-to-float32 reference oracle.
   Compile with: gcc -O2 -fno-builtin -c tests/zmath_cr_ref_oracle.c -o build/zmath_cr_ref_oracle.o
   Must NEVER include zmath_cr.h; emits external libm calls and increments *tally per call.
*/
#include <math.h>
#include <stdint.h>

__attribute__((noinline)) float zmath_ref_sqrtf(float x, uint64_t *tally) {
    (*tally)++;
    return (isnan(x) || x < 0.0f) ? NAN : (float)sqrt((double)x);
}

__attribute__((noinline)) float zmath_ref_expf(float x, uint64_t *tally) {
    (*tally)++;
    return isnan(x) ? NAN : (float)exp((double)x);
}

__attribute__((noinline)) float zmath_ref_logf(float x, uint64_t *tally) {
    (*tally)++;
    return (isnan(x) || x < 0.0f) ? NAN : (float)log((double)x);
}

__attribute__((noinline)) float zmath_ref_sinf(float x, uint64_t *tally) {
    (*tally)++;
    return (isnan(x) || isinf(x)) ? NAN : (fabsf(x) == 0.0f ? x : (float)sin((double)x));
}

__attribute__((noinline)) float zmath_ref_cosf(float x, uint64_t *tally) {
    (*tally)++;
    return (isnan(x) || isinf(x)) ? NAN : (fabsf(x) == 0.0f ? 1.0f : (float)cos((double)x));
}

__attribute__((noinline)) float zmath_ref_atan2f(float y, float x, uint64_t *tally) {
    (*tally)++;
    return (isnan(y) || isnan(x)) ? NAN : (float)atan2((double)y, (double)x);
}
