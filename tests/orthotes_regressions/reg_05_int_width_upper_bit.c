#include <stdint.h>
#include <stdio.h>

/* Regression reg_05: upper-32-bit clearing, int32->uint64 vs int64 casts, 64-bit switch cases */
__attribute__((noinline))
static uint64_t test_upper_bits(int32_t x, uint32_t ux, int64_t sw) {
    uint64_t zx = (uint64_t)(uint32_t)x;
    int64_t sx = (int64_t)x;
    uint64_t mask_hi = ((uint64_t)ux) | (1ULL << 40);
    int32_t back32 = (int32_t)mask_hi;
    uint64_t pos_imm = 0x7fffffffULL;
    uint64_t sw_res = 0;
    switch (sw) {
        case -1LL: sw_res = 101; break;
        case 0x100000001LL: sw_res = 202; break;
        case 0x200000001LL: sw_res = 303; break;
        default: sw_res = (uint64_t)(sw & 0xff); break;
    }
    return zx ^ (uint64_t)sx ^ (uint64_t)(uint32_t)back32 ^ pos_imm ^ sw_res;
}

int main(void) {
    uint64_t r = 0;
    int64_t sws[4] = {-1LL, 0x100000001LL, 0x200000001LL, 7LL};
    for (int i = -4; i < 4; i++) {
        r ^= test_upper_bits(i * 1000003 - 1, (uint32_t)(0x80000000U + (uint32_t)i), sws[(i + 4) & 3]);
    }
    printf("REG05:%llu\n", (unsigned long long)r);
    return 0;
}
