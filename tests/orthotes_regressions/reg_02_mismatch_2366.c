#include <stdint.h>
#include <stdio.h>

/* Regression reg_02 (mismatch_2366 pattern): deep arg spill, struct roundtrip, dense switch, BB DSE */
typedef struct {
    int64_t x;
    int32_t y;
    int32_t z;
} Pair2366;

__attribute__((noinline))
static int64_t combine2366(int64_t a, int64_t b, int64_t c, int64_t d,
                           int64_t e, int64_t f, int64_t g, int64_t h) {
    Pair2366 p = {a + e, (int32_t)(b ^ f), (int32_t)(c - g)};
    int64_t tmp = p.x;
    tmp = tmp + 19;
    int64_t dead = tmp * 3;
    dead = (a ^ h) + (int64_t)p.y - (int64_t)p.z;
    switch ((int)((a ^ d) & 7)) {
        case 0: dead += 11; break;
        case 1: dead -= 17; break;
        case 2: dead ^= 0x55aa; break;
        case 3: dead += f * 3; break;
        case 4: dead -= g * 5; break;
        case 5: dead ^= h << 2; break;
        case 6: dead += tmp; break;
        default: dead -= tmp; break;
    }
    return dead + d + e + f + g + h;
}

int main(void) {
    uint64_t acc = 0;
    for (int i = 0; i < 32; i++) {
        int64_t v = combine2366(i, i * 3 - 7, i ^ 19, i + 11, -i, i * 7, i & 15, i * 13 + 1);
        acc = (acc * 131) ^ (uint64_t)v;
    }
    printf("REG02:%llu\n", (unsigned long long)acc);
    return 0;
}
