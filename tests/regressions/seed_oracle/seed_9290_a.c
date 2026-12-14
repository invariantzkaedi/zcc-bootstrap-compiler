#include <stdio.h>

typedef struct {
    long a;
    long b;
} Pair16;

typedef struct {
    long x;
    long y;
    long z;
    int tag;
} Vec28;

static int g_side_effects = 0;

static int bump_true(int delta) {
    g_side_effects = g_side_effects + delta;
    return 1;
}

static int bump_false(int delta) {
    g_side_effects = g_side_effects + delta;
    return 0;
}

static long op_add(long x, long y) { return x + y; }
static long op_sub(long x, long y) { return x - y; }
static long op_xor(long x, long y) { return x ^ y; }
static long op_band(long x, long y) { return (x & 65535L) + (y & 65535L); }

/* 9 arguments: 6 in registers (%rdi..%r9), 3 spilled on stack */
static long abi_spill_9(long a1, int a2, long a3, int a4, long a5, int a6, long a7, int a8, long a9) {
    return (a1 * 3L) - (long)(a2 * 2) + (a3 ^ (long)a4) + (a5 << 2) - (long)a6 + (a7 * 5L) - (long)(a8 * 7) + a9;
}

static Pair16 make_pair(long u, long v) {
    Pair16 p;
    p.a = u + 33L;
    p.b = v ^ 14L;
    return p;
}

static Vec28 transform_vec(Vec28 in, long scale) {
    Vec28 out;
    out.x = in.x * scale + 104L;
    out.y = (in.y ^ in.x) + 20L;
    out.z = in.z + out.x - out.y;
    out.tag = in.tag + 1;
    return out;
}

int main(void) {
    long arr[16] = { 899, 338, 285, 411, 384, 766, 582, 132, 545, 574, 708, 158, 379, 259, 346, 945 };
    long (*fn_table[4])(long, long);
    fn_table[0] = op_add;
    fn_table[1] = op_sub;
    fn_table[2] = op_xor;
    fn_table[3] = op_band;

    /* 1. Short-circuit evaluation test */
    int sc1 = (bump_false(33) && bump_true(1000));
    int sc2 = (bump_true(14) || bump_true(2000));
    int sc3 = (bump_true(104) && bump_false(20) && bump_true(3000));

    /* 2. Pointer stride & function pointer table (C99 6.2.5#9 unsigned modular FNV-1a) */
    long acc = (long)(1469598103934665603ULL & 0x7fffffffffffffffULL);
    long *p = &arr[0];
    int i;
    for (i = 0; i < 16; i = i + 1) {
        long v = *(p + i);
        long fn_res = fn_table[i & 3](v, (long)(i + 39));
        acc = (long)((((unsigned long)(acc ^ fn_res)) * 1099511628211UL) & 0x7fffffffUL);
    }

    /* 3. Struct value passing (INTEGER 16B & MEMORY 28B sret) */
    Pair16 pr = make_pair(arr[3], arr[11]);
    Vec28 v0;
    v0.x = pr.a;
    v0.y = pr.b;
    v0.z = 39L;
    v0.tag = 10;
    Vec28 v1 = transform_vec(v0, 3L);

    /* 4. 9-argument stack spill call */
    long spill_sum = 0;
    for (i = 0; i < 14; i = i + 1) {
        long r = abi_spill_9(
            (long)(i + 33),
            i + 14,
            arr[i & 15],
            (i * 3) + 1,
            (long)(i + 104),
            (i * 5) + 2,
            arr[(i + 7) & 15],
            i + 20,
            v1.z
        );
        switch (i & 3) {
            case 0: spill_sum = spill_sum + r; break;
            case 1: spill_sum = spill_sum - (r >> 1); break;
            case 2: spill_sum = spill_sum ^ (r & 0xfffffL); break;
            default: spill_sum = spill_sum + (r % 39L); break;
        }
    }

    printf("SEED=9290 SE=%d,%d,%d,%d ACC=%ld VEC=%ld,%ld,%ld,%d SPILL=%ld\n",
           g_side_effects, sc1, sc2, sc3, acc, v1.x, v1.y, v1.z, v1.tag, spill_sum);
    return 0;
}
