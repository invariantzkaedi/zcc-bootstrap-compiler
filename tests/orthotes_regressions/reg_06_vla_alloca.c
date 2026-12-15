#include <alloca.h>
#include <stdint.h>
#include <stdio.h>

/* Regression reg_06: alloca + VLA + 8-arg RSP stack alignment invariance */
__attribute__((noinline))
static int64_t sink8(int64_t a, int64_t b, int64_t c, int64_t d,
                     int64_t e, int64_t f, int64_t g, int64_t h) {
    return a * 3 + b * 5 + c * 7 + d * 11 + e * 13 + f * 17 + g * 19 + h * 23;
}

__attribute__((noinline))
static uint64_t run_vla_alloca(int n, int sz) {
    int vla[n];
    for (int i = 0; i < n; i++) vla[i] = i * 9 + sz;
    uint8_t *dyn = (uint8_t *)alloca((size_t)sz);
    for (int i = 0; i < sz; i++) dyn[i] = (uint8_t)((i * 37 + n) & 0xff);
    int64_t s = sink8(vla[0], vla[n - 1], dyn[0], dyn[sz - 1], n, sz, vla[n / 2], dyn[sz / 2]);
    return (uint64_t)s;
}

int main(void) {
    uint64_t h = 0;
    int sizes[5] = {1, 7, 17, 33, 63};
    for (int i = 0; i < 5; i++) {
        h = (h * 131) ^ run_vla_alloca(3 + i * 2, sizes[i]);
    }
    printf("REG06:%llu\n", (unsigned long long)h);
    return 0;
}
