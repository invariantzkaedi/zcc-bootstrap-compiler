/*
 * ZCC Akribeia Omega — Cross-ISA WASM32 vs Host Native Differential Suite (AK-04)
 *
 * Pure freestanding C99 for `--target=wasm32`; compiles with `-DHOST_NATIVE_DRIVER`
 * against host libc on Linux x86_64 and macOS ARM64 as the reference oracle.
 */

int add_sub_mul(int a, int b, int c) {
    int t = (a - b) * c;
    return t + (a * 3) - (b * 2);
}

int safe_sdiv_srem(int a, int b) {
    if (b == 0) return -999999;
    if (a == (-2147483647 - 1) && b == -1) return 2147483647;
    return (a / b) * 31 + (a % b);
}

unsigned int safe_udiv_umod(unsigned int a, unsigned int b) {
    if (b == 0u) return 0xFFFFFFFFu;
    return (a / b) ^ ((a % b) * 2654435761u);
}

unsigned int bitwise_mix(unsigned int x, int shift) {
    unsigned int s = (unsigned int)(shift & 31);
    unsigned int rot = (s == 0u) ? x : ((x << s) | (x >> (32u - s)));
    return (rot ^ 0xA5A55A5Au) + (x & 0x0F0F0F0Fu);
}

int popcount_loop(unsigned int x) {
    int count = 0;
    while (x != 0u) {
        count += (int)(x & 1u);
        x >>= 1u;
    }
    return count;
}

int branch_cascade(int x, int y) {
    int score = 0;
    if (x < y) {
        score += 10;
        if (x < 0 && y >= 0) score += 7;
    } else if (x > y) {
        score -= 10;
        if ((x - y) > 100) score -= 5;
    } else {
        score = 42;
    }
    return score + ((x ^ y) & 15);
}

int dispatch_switch(int op, int a, int b) {
    switch (op & 7) {
        case 0: return a + b;
        case 1: return a - b;
        case 2: return a * b;
        case 3: return (a ^ b) + 17;
        case 4: return (a & b) - (a | b);
        case 5: return a + (b << 2);
        case 6: return (a < b) ? b : a;
        default: return (a == b) ? 1 : -1;
    }
}

int collatz_steps(int n) {
    int steps = 0;
    unsigned int u;
    if (n <= 0) return -1;
    u = (unsigned int)n;
    while (u != 1u && steps < 500) {
        if ((u & 1u) == 0u) {
            u >>= 1u;
        } else {
            u = u * 3u + 1u;
        }
        steps += 1;
    }
    return steps;
}

int fib_rec(int n) {
    if (n <= 0) return 0;
    if (n == 1) return 1;
    if (n > 24) return -1;
    return fib_rec(n - 1) + fib_rec(n - 2);
}

int gcd_rec(int a, int b) {
    if (a < 0) a = -a;
    if (b < 0) b = -b;
    if (b == 0) return a;
    return gcd_rec(b, a % b);
}

int mem_weighted_sum(int *arr, int len) {
    int sum = 0;
    int i;
    for (i = 0; i < len; i += 1) {
        sum += arr[i] * (i + 1);
    }
    return sum;
}

int mem_reverse_xor_checksum(int *arr, int len) {
    int i = 0;
    int j = len - 1;
    int acc = 0x13579BDF;
    while (i < j) {
        int tmp = arr[i];
        arr[i] = arr[j] + 1;
        arr[j] = tmp - 1;
        i += 1;
        j -= 1;
    }
    for (i = 0; i < len; i += 1) {
        acc = (acc * 33) ^ arr[i];
    }
    return acc;
}

#ifdef HOST_NATIVE_DRIVER
#include <stdio.h>
#include <stdint.h>

static void run_mem_vec(const char *fn, int id, const int *init_vals, int len, int mode) {
    int buf[32];
    int i;
    int res;
    for (i = 0; i < len && i < 32; i++) buf[i] = init_vals[i];
    if (mode == 0) {
        res = mem_weighted_sum(buf, len);
    } else {
        res = mem_reverse_xor_checksum(buf, len);
    }
    printf("{\"fn\":\"%s\",\"id\":%d,\"result\":%d,\"out\":[", fn, id, res);
    for (i = 0; i < len; i++) {
        printf("%s%d", i ? "," : "", buf[i]);
    }
    printf("]}\n");
}

int main(void) {
    int i;

    const int add_v[8][3] = {
        {0, 0, 0}, {1, 2, 3}, {-5, 7, -2}, {100, -50, 4},
        {1234, 5678, -3}, {-999, -999, 17}, {32767, 1, 2}, {-1024, 256, 8}
    };
    for (i = 0; i < 8; i++)
        printf("{\"fn\":\"add_sub_mul\",\"id\":%d,\"result\":%d}\n",
               i, add_sub_mul(add_v[i][0], add_v[i][1], add_v[i][2]));

    const int sdiv_v[8][2] = {
        {10, 0}, {100, 7}, {-100, 7}, {100, -7},
        {-100, -7}, {0, 5}, {2147483647, -1}, {-2147483647 - 1, -1}
    };
    for (i = 0; i < 8; i++)
        printf("{\"fn\":\"safe_sdiv_srem\",\"id\":%d,\"result\":%d}\n",
               i, safe_sdiv_srem(sdiv_v[i][0], sdiv_v[i][1]));

    const uint32_t udiv_v[8][2] = {
        {42u, 0u}, {0xFFFFFFFFu, 3u}, {0x80000001u, 5u}, {1000000u, 97u},
        {0u, 1u}, {0xDEADBEEFu, 0x100u}, {0x7FFFFFFFu, 0x7FFFFFFFu}, {123456789u, 1111u}
    };
    for (i = 0; i < 8; i++)
        printf("{\"fn\":\"safe_udiv_umod\",\"id\":%d,\"result\":%u}\n",
               i, safe_udiv_umod(udiv_v[i][0], udiv_v[i][1]));

    const uint32_t bit_v[8][2] = {
        {0u, 0u}, {1u, 1u}, {0x80000001u, 3u}, {0xFFFFFFFFu, 16u},
        {0x12345678u, 7u}, {0xA5A5A5A5u, 31u}, {0x00FF00FFu, 32u}, {0xCAFEBABEu, 13u}
    };
    for (i = 0; i < 8; i++)
        printf("{\"fn\":\"bitwise_mix\",\"id\":%d,\"result\":%u}\n",
               i, bitwise_mix(bit_v[i][0], (int)bit_v[i][1]));

    const uint32_t pop_v[8] = {
        0u, 1u, 0xFFFFFFFFu, 0x80000000u, 0x55555555u, 0x12345678u, 0x0F0F0F0Fu, 7u
    };
    for (i = 0; i < 8; i++)
        printf("{\"fn\":\"popcount_loop\",\"id\":%d,\"result\":%d}\n",
               i, popcount_loop(pop_v[i]));

    const int br_v[8][2] = {
        {-5, 10}, {200, 10}, {50, 50}, {-100, -100},
        {0, 1}, {1000, -5}, {-50, -10}, {7, 7}
    };
    for (i = 0; i < 8; i++)
        printf("{\"fn\":\"branch_cascade\",\"id\":%d,\"result\":%d}\n",
               i, branch_cascade(br_v[i][0], br_v[i][1]));

    for (i = 0; i < 8; i++)
        printf("{\"fn\":\"dispatch_switch\",\"id\":%d,\"result\":%d}\n",
               i, dispatch_switch(i, 42 - i * 9, -11 + i * 5));

    const int col_v[8] = { -3, 0, 1, 2, 6, 9, 27, 97 };
    for (i = 0; i < 8; i++)
        printf("{\"fn\":\"collatz_steps\",\"id\":%d,\"result\":%d}\n",
               i, collatz_steps(col_v[i]));

    const int fib_v[8] = { -1, 0, 1, 2, 5, 10, 18, 25 };
    for (i = 0; i < 8; i++)
        printf("{\"fn\":\"fib_rec\",\"id\":%d,\"result\":%d}\n",
               i, fib_rec(fib_v[i]));

    const int gcd_v[8][2] = {
        {0, 0}, {0, 15}, {48, 18}, {-84, 30},
        {1071, 462}, {97, 89}, {-144, -60}, {1000000, 250}
    };
    for (i = 0; i < 8; i++)
        printf("{\"fn\":\"gcd_rec\",\"id\":%d,\"result\":%d}\n",
               i, gcd_rec(gcd_v[i][0], gcd_v[i][1]));

    {
        const int m0[] = {1, 2, 3, 4, 5};
        const int m1[] = {-10, 20, -30, 40};
        const int m2[] = {0};
        const int m3[] = {100, -200, 300, -400, 500, -600};
        const int m4[] = {7, 7, 7, 7, 7, 7, 7, 7};
        const int m5[] = {12345, -6789, 111, 222, 333};
        const int m6[] = {-1, -2, -3};
        const int m7[] = {10, 20, 30, 40, 50, 60, 70};
        const int *m_all[8] = {m0, m1, m2, m3, m4, m5, m6, m7};
        const int m_len[8] = {5, 4, 1, 6, 8, 5, 3, 7};
        for (i = 0; i < 8; i++) {
            run_mem_vec("mem_weighted_sum", i, m_all[i], m_len[i], 0);
            run_mem_vec("mem_reverse_xor_checksum", i, m_all[i], m_len[i], 1);
        }
    }
    return 0;
}
#endif
