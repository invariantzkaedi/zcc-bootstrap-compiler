#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct {
    int32_t a;
    int32_t b;
} Pair8;

typedef struct {
    int64_t x;
    uint64_t y;
} Pair16;

typedef struct {
    int32_t tag;
    Pair8 p8;
    Pair16 p16;
    struct {
        uint8_t u8;
        int16_t s16;
        uint32_t u32;
        int64_t s64;
    } inner;
} BigObj;

__attribute__((noinline)) static Pair8 make_p8(int32_t a, int32_t b) {
    Pair8 r;
    r.a = a;
    r.b = b;
    return r;
}

__attribute__((noinline)) static Pair16 make_p16(int64_t x, uint64_t y) {
    Pair16 r;
    r.x = x;
    r.y = y;
    return r;
}

__attribute__((noinline)) static uint64_t test_t1_01_struct_copies(int sel) {
    Pair8 a = make_p8(11, -22);
    Pair8 b = {0};
    Pair8 c = {0};
    Pair16 p = make_p16(-123456789LL, 987654321ULL);
    Pair16 q = {0};
    Pair16 r = {0};
    BigObj box;
    memset(&box, 0, sizeof(box));

    c = b = a;
    r = q = (sel & 1) ? p : make_p16(77, 88);
    box.p8 = (sel & 2) ? make_p8(3, 4) : c;
    box.p16 = r;

    /* Explicit 0-assign test (zero-init via assignment) */
    Pair8 z8;
    Pair16 z16;
    z8 = (Pair8){0};
    z16 = (Pair16){0};

    return (uint64_t)(uint32_t)c.a + (uint64_t)(int64_t)c.b * 3ULL +
           (uint64_t)q.x + r.y + (uint64_t)(int64_t)box.p8.a +
           (uint64_t)z8.a + (uint64_t)z8.b + (uint64_t)z16.x + z16.y;
}

__attribute__((noinline)) static uint64_t test_t1_02_member_disp_fold(BigObj *volatile vp, BigObj *p) {
    uint64_t acc = 0;
    /* Keep p on stack by passing through volatile helper or many locals */
    BigObj *s0 = p;
    BigObj *s1 = p;
    BigObj *s2 = p;
    BigObj *s3 = p;
    BigObj *s4 = p;
    BigObj *s5 = p;
    s0->inner.u8 = 0xFEU;
    s1->inner.s16 = -321;
    s2->inner.u32 = 0x80000005U;
    s3->inner.s64 = -9999999999LL;
    s4->tag = 42;
    acc += (uint64_t)s5->inner.u8;
    acc += (uint64_t)(int64_t)s5->inner.s16;
    acc += (uint64_t)s5->inner.u32;
    acc += (uint64_t)s5->inner.s64;
    acc += (uint64_t)(int64_t)s5->tag;
    acc += (uint64_t)vp->inner.u8;

    /* Array-of-1-struct -> syntax (like cJSON printbuffer buffer[1]) */
    BigObj arr1[1];
    memset(arr1, 0, sizeof(arr1));
    arr1->tag = 99;
    arr1->inner.s64 = -777LL;
    acc += (uint64_t)(int64_t)arr1->tag + (uint64_t)arr1->inner.s64;
    return acc;
}

__attribute__((noinline)) static uint64_t helper_pure(uint64_t a, int32_t b, uint32_t c,
                                                      int16_t d, uint8_t e, const char *s) {
    return a * 31ULL + (uint64_t)(int64_t)b + (uint64_t)c +
           (uint64_t)(int64_t)d + (uint64_t)e + (uint64_t)(unsigned char)s[0];
}

__attribute__((noinline)) static int varargs_sum(int n, ...) {
    __builtin_va_list ap;
    __builtin_va_start(ap, n);
    int s = 0;
    for (int i = 0; i < n; i++) {
        s += __builtin_va_arg(ap, int);
    }
    __builtin_va_end(ap);
    return s;
}

__attribute__((noinline)) static uint64_t test_t1_03_04_05(uint32_t *uarr, int32_t *sarr,
                                                            uint64_t *larr, int n) {
    uint64_t acc = 0;
    int32_t s_cnt = 10;
    uint32_t u_cnt = 0xFFFFFFFCU;
    int64_t l_cnt = -5;
    int *ptr_walk = sarr;

    for (int i = 0; i < n; i++) {
        int idx = (i * 3 + 1) % n;
        /* T1-03 regbase index on both sides + negative index */
        acc += (uint64_t)sarr[idx];
        acc += (uint64_t)idx[uarr];
        if (i > 0) {
            int *mid = sarr + i;
            acc += (uint64_t)(int64_t)mid[-1];
        }
        /* T1-03 compound mem fast: statement + expression context */
        larr[idx] += (uint64_t)(i + 7);
        larr[idx] -= (uint64_t)(i & 3);
        uarr[idx] &= 0xFFFF00FFU;
        uarr[idx] |= (uint32_t)(i << 8);
        sarr[idx] ^= (i * 17);
        int32_t e1 = (sarr[idx] -= 3);
        uint32_t e2 = (uarr[idx] += 5U);
        uint64_t e3 = (larr[idx] ^= 0x55AAULL);
        acc += (uint64_t)(int64_t)e1 + (uint64_t)e2 + e3;
    }

    /* T1-04 stack-local pre/post inc/dec in statement & expression contexts */
    for (int r = 0; r < 3; r++) {
        volatile int keep_on_stack = r;
        int *p_ref = &s_cnt;
        (void)p_ref;
        s_cnt++;
        ++s_cnt;
        s_cnt--;
        int a1 = s_cnt++;
        int a2 = --s_cnt;
        uint32_t b1 = u_cnt++;
        uint32_t b2 = u_cnt++;
        l_cnt += 100;
        l_cnt -= 3;
        ptr_walk++;
        int v_walk = *--ptr_walk;
        acc += (uint64_t)(int64_t)(a1 + a2 + v_walk + keep_on_stack);
        acc += (uint64_t)b1 + (uint64_t)b2 + (uint64_t)l_cnt;
    }

    /* Regvar compound assign XOR invariant (Bug 1 guard) */
    uint64_t reg_h = 14695981039346656037ULL;
    for (int i = 0; i < n; i++) {
        reg_h ^= larr[i];
        reg_h *= 1099511628211ULL;
    }

    /* T1-05 direct call args vs variadic call */
    int32_t neg_i = -42;
    uint32_t big_u = 0x90000001U;
    int16_t s16 = -7;
    uint8_t u8 = 250;
    acc += helper_pure(reg_h, neg_i, big_u, s16, u8, "ZKAEDI");
    acc += (uint64_t)(int64_t)varargs_sum(4, 10, -20, 30, -5);
    return acc;
}

int main(void) {
    uint32_t uarr[16];
    int32_t sarr[16];
    uint64_t larr[16];
    for (int i = 0; i < 16; i++) {
        uarr[i] = (uint32_t)(i * 1000003U + 7U);
        sarr[i] = (i & 1) ? -(i * 13 + 5) : (i * 17 + 3);
        larr[i] = (uint64_t)i * 0x123456789ULL + 11ULL;
    }
    BigObj bo;
    memset(&bo, 0, sizeof(bo));
    uint64_t h = 0;
    h ^= test_t1_01_struct_copies(0);
    h ^= test_t1_01_struct_copies(3) * 1315423911ULL;
    h ^= test_t1_02_member_disp_fold(&bo, &bo) * 2654435761ULL;
    h ^= test_t1_03_04_05(uarr, sarr, larr, 16);
    printf("KRATOS_T1_REG=%016llx\n", (unsigned long long)h);
    return 0;
}
