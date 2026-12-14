/*
 * ZCC Isodynamia Omega — Win64 Microsoft x64 ABI Callee Corpus (G44, G47, G47-II)
 *
 * Compiled directly by ZCC (`./zcc.exe -mabi=ms tests/win64_abi_callee.c`)
 * and linked against native GCC (`tests/win64_abi_driver.c`) into a Win64 PE32+ executable.
 */

struct Win64Pair {
    long long x;
    long long y;
};

extern long long host_combine4(long long a, long long b, long long c, long long d);

long long win64_add4(long long a, long long b, long long c, long long d) {
    return (a * 3LL) + (b * 2LL) - c + d;
}

long long win64_weighted6(long long a, long long b, long long c, long long d, long long e, long long f) {
    return a + (b * 2LL) + (c * 3LL) + (d * 4LL) + (e * 5LL) + (f * 6LL);
}

int win64_rec_fib(int n) {
    if (n <= 0) return 0;
    if (n == 1) return 1;
    return win64_rec_fib(n - 1) + win64_rec_fib(n - 2);
}

long long win64_call_host(long long a, long long b, long long c, long long d) {
    return host_combine4(a + 1LL, b - 2LL, c * 2LL, d ^ 0x55LL) + 100LL;
}

double win64_fp4(double a, double b, double c, double d) {
    return (a * 2.0) + b - c + (d * 0.5);
}

long long win64_struct_sum(struct Win64Pair *p, long long scale) {
    return (p->x + p->y) * scale;
}

long long win64_callee_saved_stress(long long a, long long b, long long c, long long d) {
    long long s0 = a + 1LL;
    long long s1 = b + 2LL;
    long long s2 = c + 3LL;
    long long s3 = d + 4LL;
    long long s4 = s0 * s1;
    long long s5 = s2 * s3;
    long long s6 = s4 - s5;
    long long s7 = s0 ^ s3;
    return s0 + s1 + s2 + s3 + s4 + s5 + s6 + s7;
}
