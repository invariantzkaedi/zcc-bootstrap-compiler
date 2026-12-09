/* SPDX-License-Identifier: MIT */
/* tests/zmath_cr_cand_unit.c — Separate TU for freestanding zmath_cr candidate functions.
   Compile with: gcc -O3 -fno-builtin -c tests/zmath_cr_cand_unit.c -o build/zmath_cr_cand_unit.o
   Must NEVER include <math.h> or link against -lm.
*/
#include "../include/zmath_cr.h"

__attribute__((noinline)) float zmath_cand_sqrtf(float x) {
    return zm_sqrtf(x);
}

__attribute__((noinline)) float zmath_cand_expf(float x) {
    return zm_expf(x);
}

__attribute__((noinline)) float zmath_cand_logf(float x) {
    return zm_logf(x);
}

__attribute__((noinline)) float zmath_cand_sinf(float x) {
    return zm_sinf(x);
}

__attribute__((noinline)) float zmath_cand_cosf(float x) {
    return zm_cosf(x);
}

__attribute__((noinline)) float zmath_cand_atan2f(float y, float x) {
    return zm_atan2f(y, x);
}
