#include <stdint.h>
#include <stdio.h>

static uint64_t leaf_mix(uint64_t a, uint64_t b, uint64_t c, uint64_t d) {
    uint64_t x = (a * 3ULL + b) ^ (c + d * 7ULL);
    return x ^ (x >> 13);
}

static uint64_t step_poly(uint64_t x, int depth) {
    if (depth <= 0) return leaf_mix(x, x + 1, x + 3, x + 7);
    uint64_t u = step_poly(x + 1, depth - 1);
    return leaf_mix(u, x, (uint64_t)depth, u ^ x);
}

int main(void) {
    uint64_t acc = 0;
    int i;
    for (i = 0; i < 1500000; i++) {
        acc += step_poly((uint64_t)i, 4);
    }
    printf("BENCH_CALLS_FIB=%016llx\n", (unsigned long long)acc);
    return 0;
}
