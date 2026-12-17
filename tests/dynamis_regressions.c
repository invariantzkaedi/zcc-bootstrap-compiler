#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

__attribute__((noinline)) static uint64_t callee_clobber(uint64_t a, uint64_t b, uint64_t c,
                                                          uint64_t d, uint64_t e, uint64_t f) {
    /* Verify 6-param direct reg-param prologue across negative signed ints & uint64 */
    return (a * 3ULL + b * 5ULL) ^ ((uint64_t)(int64_t)(int32_t)c) ^ (d << 7) ^ (e + f);
}

__attribute__((noinline)) static uint64_t test_u32_wrap_vs_i64_row(uint64_t *buf, int row, uint32_t uinv) {
    uint64_t sum = 0;
    /* Signed row index: valid row-base hoist */
    for (int j = 0; j < 4; j++) {
        sum += buf[row * 8 + j];
    }
    /* Unsigned 32-bit wrap: MUST NOT hoist (buf + uinv) and add j as 64-bit */
    for (uint32_t j = 16U; j < 48U; j++) {
        uint32_t idx = (uint32_t)(uinv + j);
        sum ^= buf[idx] * (uint64_t)(j + 1U);
        sum += buf[uinv + j];
    }
    return sum;
}

__attribute__((noinline)) static uint64_t test_call_free_and_spanning_ra(int n, uint64_t seed) {
    uint64_t arr[16];
    for (int i = 0; i < 16; i++) {
        arr[i] = seed ^ (uint64_t)(i * 131 + 7);
    }
    /* Span across call (must stay in callee-saved reg or stack, NEVER clobbered by %r8/%r9) */
    uint64_t across1 = seed + 17ULL;
    uint64_t across2 = seed ^ 0x55AAULL;
    uint64_t across3 = (uint64_t)n * 19ULL;
    uint64_t before_call_use = across1 + 3ULL;
    uint64_t c0 = callee_clobber(before_call_use, across2, (uint64_t)(uint32_t)(-7), 9ULL, 11ULL, 13ULL);

    /* Call-free hot inner loop with >5 live locals (must allow %r8/%r9 cleanly) */
    uint64_t *p = arr;
    uint64_t k1 = c0 ^ 11ULL;
    uint64_t k2 = across1 * 3ULL;
    uint64_t k3 = across2 + 5ULL;
    uint64_t k4 = across3 ^ 9ULL;
    uint64_t acc = 0;
    for (int i = 0; i < 16; i++) {
        int32_t neg_delta = -((i & 3) + 1);
        /* SIB compound mem assign: u64 += (int32_t)(-neg) MUST sign-extend properly */
        p[i] += neg_delta;
        p[i] ^= (k1 + k2 + (uint64_t)i);
        acc += p[i] + k3 + k4;
    }

    /* Post-loop call checking across* survived untouched AND passing live pre-call local */
    uint64_t tail_arg = acc ^ 0x1234ULL;
    uint64_t c1 = callee_clobber(tail_arg, across1, (uint64_t)(uint32_t)(-n), across2, across3, c0);
    return acc ^ c1 ^ across1 ^ across2 ^ across3;
}

__attribute__((noinline)) static uint64_t test_goto_intervals_and_switch(uint64_t x, int steps) {
    uint64_t acc = x ^ 0xCAFEULL;
    int pc = 0;
top_loop:
    if (pc >= steps) goto done_exit;
    switch (pc & 3) {
        case 0: {
            uint64_t tmp0 = acc * 3ULL + 1ULL;
            acc ^= (tmp0 >> 5);
            break;
        }
        case 1: {
            uint64_t tmp1 = acc + 0x9E37ULL;
            if ((tmp1 & 7ULL) == 3ULL) goto special_skip;
            acc += (tmp1 << 2);
            break;
        }
        case 2:
            acc ^= (uint64_t)pc * 17ULL;
            break;
        default:
            acc += 5ULL;
            break;
    }
    pc++;
    goto top_loop;
special_skip:
    acc ^= 0x999ULL;
    pc += 2;
    if (pc < steps) goto top_loop;
done_exit:
    return acc;
}

__attribute__((noinline)) static uint64_t test_bottom_loops_break_continue(int n) {
    uint64_t h = 0;
    /* 0-trip while and for */
    while (n < 0) {
        h += 999ULL;
    }
    for (int z = 10; z < 5; z++) {
        h += 777ULL;
    }
    /* 1-trip and multi-trip with continue + break */
    int i = 0;
    while (i < n) {
        i++;
        if ((i & 1) == 0) continue;
        if (i > 11) break;
        h = (h * 33ULL) + (uint64_t)i;
    }
    for (int j = 0; j < n; j++) {
        if (j == 2) continue;
        if (j == 7) break;
        h ^= (uint64_t)(j * 13 + 1);
    }
    /* Constant true while(1) with break */
    int k = 0;
    while (1) {
        k++;
        h += (uint64_t)k;
        if (k >= 3) break;
    }
    /* Local TY_ARRAY must not be rewritten as TY_PTR */
    uint32_t local_arr[4] = {10U, 20U, 30U, 40U};
    for (int r = 0; r < 2; r++) {
        for (int c = 0; c < 2; c++) {
            local_arr[r * 2 + c] += (uint32_t)(r + c + 1);
        }
    }
    for (int idx = 0; idx < 4; idx++) h ^= (uint64_t)local_arr[idx];
    return h;
}

int main(void) {
    uint64_t mem[64];
    for (int i = 0; i < 64; i++) mem[i] = (uint64_t)(i * 101 + 3);
    uint64_t r1 = test_u32_wrap_vs_i64_row(mem, 2, 0xFFFFFFF0U);
    uint64_t r2 = test_call_free_and_spanning_ra(12, 0x0123456789ABCDEFULL);
    uint64_t r3 = test_goto_intervals_and_switch(0xDEADBEEFULL, 19);
    uint64_t r4 = test_bottom_loops_break_continue(15);
    uint64_t r5 = callee_clobber(1ULL, 2ULL, (uint64_t)(uint32_t)(-5), 4ULL, 5ULL, 6ULL);
    printf("DYNAMIS_REG=%016llx:%016llx:%016llx:%016llx:%016llx\n",
           (unsigned long long)r1, (unsigned long long)r2,
           (unsigned long long)r3, (unsigned long long)r4, (unsigned long long)r5);
    return 0;
}
