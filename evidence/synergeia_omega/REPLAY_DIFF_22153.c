#include <stdint.h>
#include <stdio.h>
#include <alloca.h>

typedef struct { int64_t x, y; } S16;
typedef struct { int32_t x, y; } S8;
typedef struct { S16 v; S8 sm; } Holder;

__attribute__((noinline))
static int64_t orth_helper(int64_t a, int64_t b, int64_t c, int64_t d,
                           int64_t e, int64_t f, int64_t g, int64_t h) {
    return (a ^ b) + (c - d) + ((e + f) & 0xFFFF) + (g * 3 + h);
}

__attribute__((noinline)) uint64_t orth_fn_22153(int64_t p0, int64_t p1) {
    int64_t a = p0 + 3, b = p1 ^ 7, c = (p0 - p1) | 1, d = (p0 + p1) & 255;
    volatile int v = (int)(p0 & 63);
    S16 s1 = {a, b}, s2 = {c, d};
    S8 sm = {(int32_t)a, (int32_t)b};
    int64_t *pa = &a;
    int64_t k0 = 3; int64_t k1 = k0 + 2; int64_t k2 = (k1 * 3) ^ k0;
    c += k2 + ((int64_t)(((int64_t)((int32_t)(((int64_t)((int32_t)(c) * (int32_t)(a)))) * (int32_t)(((int64_t)((int32_t)(b) * (int32_t)(213))))))) > (int64_t)(((int64_t)(-95) == (int64_t)(((int64_t)(151) + (int64_t)(240))))));
    Holder h; h.v = s1; h.sm = sm;
    h.v = h.v;
    s2 = h.v;
    a ^= s2.x + s2.y + h.sm.x + h.sm.y;
    return (uint64_t)(a * 131 + b * 17 + c * 7 + d + s1.x + s2.y + v);
}
int main(void) {
    uint64_t acc = 0x9e3779b97f4a7c15ULL;
    { uint64_t r = orth_fn_22153(91LL, -708LL); acc = (acc * 1315423911ULL) ^ r; }
    printf("%016llx\n", (unsigned long long)acc);
    return 0;
}
