#include <stdint.h>
#include <stdio.h>

/* Regression reg_03 (CG-VOLATILE-001): volatile reads/writes, adjacent DSE barriers, alias safety */
volatile int32_t g_v32 = 17;
volatile int64_t g_v64 = 1000003LL;

__attribute__((noinline))
static int64_t test_volatile_barriers(int64_t seed) {
    volatile int64_t lv = seed;
    int64_t normal = 10;
    normal = 20;
    int64_t r1 = lv;
    normal = normal + 5;
    lv = seed + 99;
    int64_t r2 = lv;
    g_v32 = (int32_t)(seed & 127);
    int32_t g1 = g_v32;
    g_v32 = g1 + 7;
    int32_t g2 = g_v32;
    g_v64 = r1 + r2;
    return normal + r1 + r2 + (int64_t)g1 + (int64_t)g2 + g_v64;
}

int main(void) {
    uint64_t sum = 0;
    for (int i = 0; i < 16; i++) {
        sum = (sum * 31) ^ (uint64_t)test_volatile_barriers(i * 11 - 5);
    }
    printf("REG03:%llu\n", (unsigned long long)sum);
    return 0;
}
