#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define LIMIT 1500000

int main(void) {
    uint8_t *is_comp = (uint8_t *)malloc(LIMIT + 1);
    if (!is_comp) return 2;
    uint64_t acc = 0;
    int round;
    for (round = 0; round < 6; round++) {
        memset(is_comp, 0, LIMIT + 1);
        int i, j;
        for (i = 2; i * i <= LIMIT; i++) {
            if (!is_comp[i]) {
                for (j = i * i; j <= LIMIT; j += i) {
                    is_comp[j] = 1;
                }
            }
        }
        uint64_t cnt = 0;
        uint64_t xor_sum = 0;
        for (i = 2; i <= LIMIT; i++) {
            if (!is_comp[i]) {
                cnt++;
                xor_sum = (xor_sum * 131ULL) ^ (uint64_t)(i + round);
            }
        }
        acc ^= (cnt << 32) ^ xor_sum;
    }
    printf("BENCH_SIEVE=%016llx\n", (unsigned long long)acc);
    free(is_comp);
    return 0;
}
