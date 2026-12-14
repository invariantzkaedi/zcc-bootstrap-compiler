#include <stdio.h>

static int g_se = 0;
static int f_true(int d) { g_se += d; return 1; }
static int f_false(int d) { g_se += d; return 0; }

static long demorgan_xor(long a, long b) {
    return (a | b) & ~(a & b);
}

static long m_add(long x, long y) { return (x ^ y) + ((x & y) << 1); }
static long m_sub(long x, long y) { return x + (~y + 1L); }
static long m_xor(long x, long y) { return demorgan_xor(x, y); }
static long m_band(long x, long y) { return (x & 0xffffL) + (y & 0xffffL); }

static long spill_alt(long a1, int a2, long a3, int a4, long a5, int a6, long a7, int a8, long a9) {
    long part1 = (a1 + (a1 << 1)) - (long)(a2 << 1);
    long part2 = demorgan_xor(a3, (long)a4) + (a5 * (1L << 2)) - (long)a6;
    long part3 = (a7 * 5L) - (long)(a8 * 7) + a9;
    return part1 + part2 + part3;
}

int main(void) {
    long data[16] = { 899, 338, 285, 411, 384, 766, 582, 132, 545, 574, 708, 158, 379, 259, 346, 945 };
    int s1 = (f_false(33) && f_true(1000));
    int s2 = (f_true(14) || f_true(2000));
    int s3 = (f_true(104) && f_false(20) && f_true(3000));

    long acc = (long)(1469598103934665603ULL & 0x7fffffffffffffffULL);
    int k = 0;
    while (k < 16) {
        long v = data[k];
        long arg2 = (long)(k + 39);
        long res = 0;
        if ((k & 3) == 0) res = m_add(v, arg2);
        else if ((k & 3) == 1) res = m_sub(v, arg2);
        else if ((k & 3) == 2) res = m_xor(v, arg2);
        else res = m_band(v, arg2);
        acc = (long)((((unsigned long)demorgan_xor(acc, res)) * 1099511628211UL) & 0x7fffffffUL);
        k = k + 1;
    }

    long pa = data[3] + 33L;
    long pb = demorgan_xor(data[11], 14L);
    long vx = pa * 3L + 104L;
    long vy = demorgan_xor(pb, pa) + 20L;
    long vz = 39L + vx - vy;
    int vtag = 11;

    long spill_sum = 0;
    int i;
    for (i = 0; i < 14; i = i + 1) {
        long r = spill_alt(
            (long)(i + 33),
            i + 14,
            data[i & 15],
            (i * 3) + 1,
            (long)(i + 104),
            (i * 5) + 2,
            data[(i + 7) & 15],
            i + 20,
            vz
        );
        int rem = i & 3;
        if (rem == 0) spill_sum = spill_sum + r;
        else if (rem == 1) spill_sum = spill_sum - (r >> 1);
        else if (rem == 2) spill_sum = demorgan_xor(spill_sum, r & 0xfffffL);
        else spill_sum = spill_sum + (r % 39L);
    }

    printf("SEED=9290 SE=%d,%d,%d,%d ACC=%ld VEC=%ld,%ld,%ld,%d SPILL=%ld\n",
           g_se, s1, s2, s3, acc, vx, vy, vz, vtag, spill_sum);
    return 0;
}
