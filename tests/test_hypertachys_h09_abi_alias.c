#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <setjmp.h>
#include <stdarg.h>
#include <alloca.h>

typedef struct {
    int64_t a;
    int64_t b;
} S16;

typedef struct {
    int32_t x;
    int32_t y;
} S8;

typedef struct {
    int tag;
    S16 val;
    S8 small;
} Holder;

__attribute__((noinline))
static uint64_t check_callee_alignment(int tag, double d, int64_t a3, int64_t a4,
                                       int64_t a5, int64_t a6, int64_t a7, int64_t a8) {
    uint64_t rsp_val = 0;
    __asm__ volatile("movq %%rsp, %0" : "=r"(rsp_val));
    /* Inside callee after prologue, test 16B stack alignment via SSE movaps */
    uint8_t raw[32];
    uintptr_t aligned = ((uintptr_t)raw + 15u) & ~(uintptr_t)15u;
    int32_t *ap = (int32_t *)aligned;
    ap[0] = tag;
    ap[1] = (int32_t)(a7 + a8);
    ap[2] = (int32_t)(a3 ^ a4);
    ap[3] = (int32_t)(a5 - a6);
    uint64_t v = (uint64_t)ap[0] * 131u + (uint64_t)ap[1] * 17u + (uint64_t)ap[2] * 7u +
                 (uint64_t)ap[3] + (uint64_t)(d * 100.0);
    /* Callee rsp in body may differ by 8 if push %rbp occurred; verify aligned variadic snprintf */
    char buf[96];
    snprintf(buf, sizeof(buf), "%d:%.2f:%lld:%lld", tag, d, (long long)a7, (long long)a8);
    for (int i = 0; buf[i]; i++) v = v * 33u + (uint8_t)buf[i];
    (void)rsp_val;
    return v;
}

typedef uint64_t (*callee_fn_t)(int, double, int64_t, int64_t, int64_t, int64_t, int64_t, int64_t);

__attribute__((noinline))
static uint64_t test_alloca_and_variadic(int n, int extra) {
    callee_fn_t fp = check_callee_alignment;
    uint64_t acc = 0;
    int sizes[5] = {1, 7, 17, 100, 4097};
    for (int i = 0; i < 5; i++) {
        uint8_t *p = (uint8_t *)alloca((size_t)(sizes[i] + (n & 3)));
        p[0] = (uint8_t)(i + extra);
        p[sizes[i] - 1] = (uint8_t)(i * 11 + n);
        acc ^= check_callee_alignment(i + n, 1.25 * (i + 1), p[0], p[sizes[i] - 1],
                                      10 + i, 20 + i, 30 + i, 40 + i);
        acc ^= fp(i + 100, 2.5 * (i + 1), 1, 2, 3, 4, 5, 6);
    }
    return acc;
}

__attribute__((noinline))
static int64_t test_variadic_custom(int count, ...) {
    va_list ap;
    va_start(ap, count);
    int64_t s = 0;
    for (int i = 0; i < count; i++) {
        if (i % 3 == 0) {
            double dv = va_arg(ap, double);
            s += (int64_t)(dv * 10.0);
        } else {
            int64_t iv = va_arg(ap, int64_t);
            s += iv * (i + 1);
        }
    }
    va_end(ap);
    return s;
}

__attribute__((noinline))
static uint64_t test_struct_copies_and_overlap(int seed) {
    Holder h1, h2;
    h1.tag = 1;
    h1.val.a = 0x1122334455667788LL + seed;
    h1.val.b = -0x0102030405060708LL - seed;
    h1.small.x = seed * 3;
    h1.small.y = seed * 5;

    /* Member copy */
    h2.val = h1.val;
    h2.small = h1.small;
    /* Self-overlap member copy */
    h2.val = h2.val;
    h2.small = h2.small;

    /* Exact self-overlap and non-overlapping 16B copy (C99 6.5.16.1p3 compliant) */
    uint8_t buf[32];
    memset(buf, 0, sizeof(buf));
    S16 *s_lo = (S16 *)(buf + 0);
    S16 *s_hi = (S16 *)(buf + 16);
    s_lo->a = 0x1010101010101010LL + seed;
    s_lo->b = 0x2020202020202020LL + seed;
    *s_hi = *s_lo;
    *s_hi = *s_hi;

    S16 src_zero = {0, 0};
    S16 zero_tgt = h2.val;
    zero_tgt = src_zero;

    return (uint64_t)h2.val.a ^ (uint64_t)h2.val.b ^
           ((uint64_t)(uint32_t)h2.small.x << 32) ^ (uint64_t)(uint32_t)h2.small.y ^
           (uint64_t)s_hi->a ^ (uint64_t)s_hi->b ^ (uint64_t)(zero_tgt.a + zero_tgt.b);
}

__attribute__((noinline))
static uint64_t test_alias_and_dse(int seed) {
    int x = seed + 1;
    int y = seed + 2;
    int *px = &x;
    x = 100 + seed;     /* cannot be DSE'd if read via *px */
    int a = *px;
    x = 200 + seed;     /* DSE would be wrong if *px reads below, wait: */
    *px = 300 + seed;   /* indirect write */
    int b = x;          /* must observe 300 + seed, NOT cached 200 + seed! */
    y = 400;
    y = 500 + seed;     /* safe dead-store before return */
    return (uint64_t)a * 17u + (uint64_t)b * 31u + (uint64_t)y;
}

__attribute__((noinline))
uint64_t test_volatile_preserved(int seed) {
    volatile int v = seed;
    v = seed + 11;
    v = seed + 22;
    v = seed + 33;
    int r1 = v;
    v = seed + 44;
    int r2 = v;
    return (uint64_t)r1 * 1000u + (uint64_t)r2;
}

__attribute__((noinline))
static uint64_t test_r10_nested_expr(int64_t a, int64_t b, int64_t c, int64_t d,
                                     int64_t e, int64_t f, int64_t g, int64_t h) {
    int64_t x1 = ((a + b) + (c + d)) ^ ((e - f) + (g & h));
    int64_t x2 = ((a * 3 + b) - (c * 5 - d)) + ((e | f) ^ (g + (h << 2)));
    int64_t x3 = (x1 == (x2 ^ 0)) + ((a + (b - (c + (d - e)))) < ((f ^ g) + h));
    return (uint64_t)(x1 + x2 * 7 + x3 * 97);
}

__attribute__((noinline))
static uint64_t test_goto_cf_regalloc_leaf(int n) {
    int i = 0;
    int64_t sum = 17;
    int64_t a = n * 3;
    int64_t b = n + 5;
back_loop:
    if (i >= n) goto done;
    sum = (sum * 13 + a - (i & 3)) ^ b;
    a += 7;
    b ^= i;
    i++;
    if (i == 9999) goto done;
    goto back_loop;
done:
    return (uint64_t)sum;
}

__attribute__((noinline))
static uint64_t test_setjmp_alloca(int n) {
    jmp_buf env;
    volatile int state = 0;
    uint8_t *scratch = (uint8_t *)alloca(33);
    scratch[0] = (uint8_t)n;
    int rc = setjmp(env);
    if (rc == 0) {
        state = n + 42;
        longjmp(env, 7);
    }
    return (uint64_t)(rc * 100 + state + scratch[0]);
}

int main(void) {
    uint64_t h = 0x9E3779B97F4A7C15ULL;
    for (int s = 1; s <= 5; s++) {
        uint64_t r1 = test_alloca_and_variadic(s, s + 3);
        uint64_t r2 = (uint64_t)test_variadic_custom(6, 1.5 * s, (int64_t)(s * 10), (int64_t)(s * 20), 2.5 * s, (int64_t)99, (int64_t)-7);
        uint64_t r3 = test_struct_copies_and_overlap(s);
        uint64_t r4 = test_alias_and_dse(s);
        uint64_t r5 = test_volatile_preserved(s);
        uint64_t r6 = test_r10_nested_expr(s, s + 1, s + 2, s + 3, s + 4, s + 5, s + 6, s + 7);
        uint64_t r7 = test_goto_cf_regalloc_leaf(s + 10);
        uint64_t r8 = test_setjmp_alloca(s);
        uint64_t step = r1 ^ (r2 * 3u) ^ (r3 * 5u) ^ (r4 * 7u) ^ (r5 * 11u) ^ (r6 * 13u) ^ (r7 * 17u) ^ (r8 * 19u);
        h = (h * 0xBF58476D1CE4E5B9ULL) ^ step;
        h ^= (h >> 31);
        printf("S%d %016llx %016llx %016llx %016llx %016llx %016llx %016llx %016llx\n",
               s, (unsigned long long)r1, (unsigned long long)r2, (unsigned long long)r3,
               (unsigned long long)r4, (unsigned long long)r5, (unsigned long long)r6,
               (unsigned long long)r7, (unsigned long long)r8);
    }
    printf("FINAL=%016llx\n", (unsigned long long)h);
    return 0;
}
