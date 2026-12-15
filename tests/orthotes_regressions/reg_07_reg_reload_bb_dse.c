#include <stdint.h>
#include <stdio.h>

/* Regression reg_07: register reload, BB slot aliasing, movq %rX->%rax->%rY, branch-merge invalidation */
__attribute__((noinline))
static int64_t bb_merge_reload(int64_t cond, int64_t a, int64_t b, int64_t c) {
    int64_t x = a + 10;
    int64_t y = b + 20;
    if (cond & 1) {
        x = c * 3 + 7;
        y = x ^ a;
    } else {
        x = b * 5 - 11;
    }
    /* After merge label, x and y MUST NOT reuse pre-branch cached registers */
    int64_t z = x + y;
    int64_t w = z ^ x;
    z = w + 1;
    return z + x + y;
}

int main(void) {
    uint64_t h = 0;
    for (int i = 0; i < 20; i++) {
        h = (h * 65599ULL) ^ (uint64_t)bb_merge_reload(i, i + 3, i * 2 - 7, i ^ 19);
    }
    printf("REG07:%llu\n", (unsigned long long)h);
    return 0;
}
