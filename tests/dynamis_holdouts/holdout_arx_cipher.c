#include <stdint.h>
#include <stdio.h>

static uint32_t rotl32(uint32_t x, uint32_t n) {
    return (x << n) | (x >> (32U - n));
}

static void qr(uint32_t s[16], int ia, int ib, int ic, int id) {
    uint32_t a = s[ia], b = s[ib], c = s[ic], d = s[id];
    a += b; d ^= a; d = rotl32(d, 16);
    c += d; b ^= c; b = rotl32(b, 12);
    a += b; d ^= a; d = rotl32(d, 8);
    c += d; b ^= c; b = rotl32(b, 7);
    s[ia] = a; s[ib] = b; s[ic] = c; s[id] = d;
}

int main(void) {
    uint32_t state[16];
    for (int i = 0; i < 16; i++) state[i] = 0x61707865U + (uint32_t)i * 0x9E3779B9U;

    uint64_t acc = 0;
    for (int blk = 0; blk < 180000; blk++) {
        uint32_t x[16];
        for (int i = 0; i < 16; i++) x[i] = state[i];
        x[12] += (uint32_t)blk;
        for (int r = 0; r < 4; r++) {
            qr(x, 0, 4, 8, 12);
            qr(x, 1, 5, 9, 13);
            qr(x, 2, 6, 10, 14);
            qr(x, 3, 7, 11, 15);
            qr(x, 0, 5, 10, 15);
            qr(x, 1, 6, 11, 12);
            qr(x, 2, 7, 8, 13);
            qr(x, 3, 4, 9, 14);
        }
        acc ^= ((uint64_t)(x[0] + state[0]) << 32) | (uint64_t)(x[15] + state[15]);
        state[0] ^= x[3];
    }
    printf("HOLDOUT_ARX=%016llx\n", (unsigned long long)acc);
    return 0;
}
