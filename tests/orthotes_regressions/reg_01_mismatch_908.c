#include <stdint.h>
#include <stdio.h>

/* Regression reg_01 (mismatch_908 pattern): multi-width bitwise, shift, and spill pressure */
__attribute__((noinline))
static uint64_t eval_m908(int32_t a, int32_t b, int32_t c, uint32_t u) {
    int64_t s0 = (int64_t)(((uint64_t)(uint32_t)a << 3) ^ (uint64_t)(uint32_t)(b >> 2));
    int64_t s1 = (int64_t)((uint64_t)(uint32_t)(a - b) * 2654435761ULL);
    uint64_t s2 = ((uint64_t)u << 17) | ((uint64_t)u >> 15);
    uint32_t t0 = ((uint32_t)a ^ (uint32_t)c) + ((uint32_t)b & 0x7ffU);
    uint32_t t1 = (t0 << 5) - ((uint32_t)c >> 1);
    uint64_t acc = (uint64_t)s0 + ((uint64_t)s1 & 0xffffffffULL) - (s2 & 0xffffffULL);
    for (int i = 0; i < 6; i++) {
        t0 = (t0 * 131U + t1 + (uint32_t)i) ^ ((uint32_t)b + (uint32_t)i);
        t1 = (t1 >> 1) + (t0 & 0xffU);
        acc ^= (((uint64_t)t0) << (i & 7)) + (uint64_t)t1;
    }
    return acc ^ (uint64_t)t0;
}

int main(void) {
    uint64_t h = 0x9e3779b97f4a7c15ULL;
    for (int i = -10; i < 10; i++) {
        uint64_t r = eval_m908(i * 17 - 3, i * -23 + 9, i ^ 0x55, (uint32_t)(i + 100));
        h = (h * 1315423911ULL) ^ r;
    }
    printf("REG01:%llu\n", (unsigned long long)h);
    return 0;
}
