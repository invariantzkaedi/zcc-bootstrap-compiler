/*
 * ZCC Isodynamia Omega Phase III — G45: 10,000-Case Defined-Behavior Corpus
 *
 * 20 strictly UB-free ISO C99 kernels (500 deterministic vectors each = 10,000 cases):
 *   - Compiles freestanding with `zcc --target=wasm32`
 *   - Compiles natively with `zcc` (SysV x86-64) and `zcc -mabi=ms` (Win64)
 *   - Links cleanly with `-DHOST_G45_DRIVER` (reference oracle) or `-DHOST_G45_NATIVE_CALLER`
 */

#ifndef HOST_G45_NATIVE_CALLER

unsigned int g45_wrap_poly(unsigned int a, unsigned int b, unsigned int c) {
    unsigned int t1 = (a * 2654435761u) + (b * 2246822519u);
    unsigned int t2 = (c * 3266489917u) ^ (a >> 3);
    return (t1 - t2) + ((a ^ b) * (c | 1u));
}

int g45_safe_sdiv_srem(int a, int b) {
    if (b == 0) return -777777;
    if (a == (-2147483647 - 1) && b == -1) return 2147483647;
    {
        unsigned int q = (unsigned int)(a / b);
        unsigned int r = (unsigned int)(a % b);
        return (int)(q * 31u + r);
    }
}

unsigned int g45_safe_udiv_umod(unsigned int a, unsigned int b) {
    if (b == 0u) return 0xFFFFFFFFu;
    return (a / b) ^ ((a % b) * 1664525u + 1013904223u);
}

unsigned int g45_bit_rot_mix(unsigned int x, unsigned int s) {
    unsigned int k = s & 31u;
    unsigned int rot = (k == 0u) ? x : ((x << k) | (x >> (32u - k)));
    return (rot ^ 0xA5A55A5Au) + (x & 0x0F0F0F0Fu);
}

int g45_popcount32(unsigned int x) {
    int cnt = 0;
    while (x != 0u) {
        cnt += (int)(x & 1u);
        x >>= 1u;
    }
    return cnt;
}

int g45_clz32(unsigned int x) {
    int n = 0;
    unsigned int m = 0x80000000u;
    if (x == 0u) return 32;
    while ((x & m) == 0u) {
        n += 1;
        m >>= 1u;
    }
    return n;
}

int g45_branch_ladder(int a, int b, int c) {
    unsigned int acc = 0u;
    if (a < b) {
        acc += 13u;
        if (b < c) {
            acc += (unsigned int)(c & 255) * 3u;
        } else {
            acc ^= 0x55u;
        }
    } else if (a > b) {
        acc += 29u;
        if (c == 0) {
            acc += 7u;
        } else {
            acc += ((unsigned int)a ^ (unsigned int)c) & 0xFFu;
        }
    } else {
        acc = 101u + (((unsigned int)c) & 31u);
    }
    return (int)acc;
}

int g45_switch_alu(int op, int a, int b) {
    unsigned int ua = (unsigned int)a;
    unsigned int ub = (unsigned int)b;
    unsigned int res = 0u;
    switch (op & 7) {
        case 0: res = ua + ub; break;
        case 1: res = ua - ub; break;
        case 2: res = ua * ub; break;
        case 3: res = (ua ^ ub) + 0x9Eu; break;
        case 4: res = (ua & ub) - (ua | ub); break;
        case 5: res = ua + (ub << (ua & 7u)); break;
        case 6: res = (a < b) ? ub : ua; break;
        default: res = (a == b) ? 1u : 0xFFFFFFFFu; break;
    }
    return (int)res;
}

int g45_collatz_bounded(int n) {
    unsigned int u = (unsigned int)n & 0xFFFFu;
    int steps = 0;
    if (u == 0u) return 0;
    while (u != 1u && steps < 128) {
        if ((u & 1u) == 0u) {
            u >>= 1u;
        } else {
            u = u * 3u + 1u;
        }
        steps += 1;
    }
    return (int)(((unsigned int)steps << 16) ^ (u & 0xFFFFu));
}

int g45_gcd_euclid(int a, int b) {
    unsigned int ua = (a < 0) ? (0u - (unsigned int)a) : (unsigned int)a;
    unsigned int ub = (b < 0) ? (0u - (unsigned int)b) : (unsigned int)b;
    ua &= 0xFFFFFu;
    ub &= 0xFFFFFu;
    while (ub != 0u) {
        unsigned int t = ua % ub;
        ua = ub;
        ub = t;
    }
    return (int)ua;
}

unsigned int g45_fib_iter(int n) {
    int k = n & 31;
    unsigned int a = 0u;
    unsigned int b = 1u;
    int i;
    if (k == 0) return 0u;
    for (i = 1; i < k; i += 1) {
        unsigned int next = a + b;
        a = b;
        b = next;
    }
    return b;
}

int g45_fib_rec(int n) {
    int k = n & 15;
    if (k <= 0) return 0;
    if (k == 1) return 1;
    return g45_fib_rec(k - 1) + g45_fib_rec(k - 2);
}

unsigned int g45_xorshift32_n(unsigned int seed, int steps) {
    unsigned int x = (seed == 0u) ? 0x9E3779B9u : seed;
    int n = (steps & 15) + 1;
    int i;
    for (i = 0; i < n; i += 1) {
        x ^= x << 13;
        x ^= x >> 17;
        x ^= x << 5;
    }
    return x;
}

unsigned int g45_fnv1a_32_mix(unsigned int a, unsigned int b) {
    unsigned int h = 2166136261u;
    int i;
    for (i = 0; i < 4; i += 1) {
        h ^= (a >> ((unsigned int)i * 8u)) & 0xFFu;
        h *= 16777619u;
    }
    for (i = 0; i < 4; i += 1) {
        h ^= (b >> ((unsigned int)i * 8u)) & 0xFFu;
        h *= 16777619u;
    }
    return h;
}

unsigned int g45_crc32_word(unsigned int x) {
    unsigned int crc = 0xFFFFFFFFu;
    int i;
    int j;
    for (i = 0; i < 4; i += 1) {
        unsigned int byte = (x >> ((unsigned int)i * 8u)) & 0xFFu;
        crc ^= byte;
        for (j = 0; j < 8; j += 1) {
            if ((crc & 1u) != 0u) {
                crc = (crc >> 1u) ^ 0xEDB88320u;
            } else {
                crc >>= 1u;
            }
        }
    }
    return crc ^ 0xFFFFFFFFu;
}

unsigned int g45_nested_grid(int r, int c) {
    int rows = (r & 7) + 1;
    int cols = (c & 7) + 1;
    unsigned int acc = 0u;
    int i;
    int j;
    for (i = 0; i < rows; i += 1) {
        for (j = 0; j < cols; j += 1) {
            acc = (acc * 33u) + (unsigned int)((i + 1) * (j + 3));
            if (((i + j) & 1) == 0) {
                acc ^= 0x1357u;
            }
        }
    }
    return acc;
}

unsigned int g45_isqrt_u32(unsigned int x) {
    unsigned int lo = 0u;
    unsigned int hi = 65535u;
    unsigned int ans = 0u;
    while (lo <= hi) {
        unsigned int mid = lo + ((hi - lo) >> 1u);
        unsigned int sq = mid * mid;
        if (sq == x) return mid;
        if (sq < x) {
            ans = mid;
            lo = mid + 1u;
        } else {
            if (mid == 0u) break;
            hi = mid - 1u;
        }
    }
    return ans;
}

int g45_mem_prefix_sum(int *buf, int len) {
    int n = (len < 1) ? 1 : ((len > 16) ? 16 : len);
    unsigned int acc = 0u;
    int i;
    for (i = 1; i < n; i += 1) {
        buf[i] = (int)((unsigned int)buf[i] + (unsigned int)buf[i - 1]);
    }
    for (i = 0; i < n; i += 1) {
        acc += (unsigned int)buf[i] * (unsigned int)(i + 1);
    }
    return (int)acc;
}

int g45_mem_insert_sort(int *buf, int len) {
    int n = (len < 1) ? 1 : ((len > 16) ? 16 : len);
    int i;
    unsigned int h = 0u;
    for (i = 1; i < n; i += 1) {
        int key = buf[i];
        int j = i - 1;
        while (j >= 0 && buf[j] > key) {
            buf[j + 1] = buf[j];
            j -= 1;
        }
        buf[j + 1] = key;
    }
    for (i = 0; i < n; i += 1) {
        h = (h * 131u) ^ (unsigned int)buf[i];
    }
    return (int)h;
}

int g45_mem_bsearch_fold(int *buf, int len, int key) {
    int n = (len < 1) ? 1 : ((len > 16) ? 16 : len);
    int lo = 0;
    int hi = n - 1;
    int found = -1;
    (void)g45_mem_insert_sort(buf, n);
    while (lo <= hi) {
        int mid = lo + ((hi - lo) >> 1);
        if (buf[mid] == key) {
            found = mid;
            break;
        }
        if (buf[mid] < key) {
            lo = mid + 1;
        } else {
            hi = mid - 1;
        }
    }
    return (int)(((unsigned int)found * 31u) ^ (unsigned int)buf[0] ^ (unsigned int)buf[n - 1]);
}

#else

extern unsigned int g45_wrap_poly(unsigned int a, unsigned int b, unsigned int c);
extern int g45_safe_sdiv_srem(int a, int b);
extern unsigned int g45_safe_udiv_umod(unsigned int a, unsigned int b);
extern unsigned int g45_bit_rot_mix(unsigned int x, unsigned int s);
extern int g45_popcount32(unsigned int x);
extern int g45_clz32(unsigned int x);
extern int g45_branch_ladder(int a, int b, int c);
extern int g45_switch_alu(int op, int a, int b);
extern int g45_collatz_bounded(int n);
extern int g45_gcd_euclid(int a, int b);
extern unsigned int g45_fib_iter(int n);
extern int g45_fib_rec(int n);
extern unsigned int g45_xorshift32_n(unsigned int seed, int steps);
extern unsigned int g45_fnv1a_32_mix(unsigned int a, unsigned int b);
extern unsigned int g45_crc32_word(unsigned int x);
extern unsigned int g45_nested_grid(int r, int c);
extern unsigned int g45_isqrt_u32(unsigned int x);
extern int g45_mem_prefix_sum(int *buf, int len);
extern int g45_mem_insert_sort(int *buf, int len);
extern int g45_mem_bsearch_fold(int *buf, int len, int key);

#endif /* !HOST_G45_NATIVE_CALLER */

#if defined(HOST_G45_DRIVER) || defined(HOST_G45_NATIVE_CALLER)
#include <stdio.h>

static unsigned int g45_rng_state = 0x9E3779B9u;

static unsigned int g45_next_u32(void) {
    unsigned int x = g45_rng_state;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    g45_rng_state = x;
    return x;
}

int main(void) {
    const int N = 500;
    int i;
    int k;
    int arr[16];

    for (i = 0; i < N; i += 1) {
        unsigned int a = g45_next_u32(), b = g45_next_u32(), c = g45_next_u32();
        printf("wrap_poly:%d=%u\n", i, g45_wrap_poly(a, b, c));
    }
    for (i = 0; i < N; i += 1) {
        int a = (int)g45_next_u32();
        int b = (int)g45_next_u32();
        if (i == 0) { a = 10; b = 0; }
        else if (i == 1) { a = (-2147483647 - 1); b = -1; }
        printf("safe_sdiv_srem:%d=%d\n", i, g45_safe_sdiv_srem(a, b));
    }
    for (i = 0; i < N; i += 1) {
        unsigned int a = g45_next_u32();
        unsigned int b = (i == 0) ? 0u : g45_next_u32();
        if (i == 0) (void)g45_next_u32();
        printf("safe_udiv_umod:%d=%u\n", i, g45_safe_udiv_umod(a, b));
    }
    for (i = 0; i < N; i += 1) {
        unsigned int x = g45_next_u32(), s = g45_next_u32();
        printf("bit_rot_mix:%d=%u\n", i, g45_bit_rot_mix(x, s));
    }
    for (i = 0; i < N; i += 1) {
        unsigned int x = (i == 0) ? 0u : ((i == 1) ? 0xFFFFFFFFu : g45_next_u32());
        if (i < 2) (void)g45_next_u32();
        printf("popcount32:%d=%d\n", i, g45_popcount32(x));
    }
    for (i = 0; i < N; i += 1) {
        unsigned int x = (i == 0) ? 0u : ((i == 1) ? 1u : g45_next_u32());
        if (i < 2) (void)g45_next_u32();
        printf("clz32:%d=%d\n", i, g45_clz32(x));
    }
    for (i = 0; i < N; i += 1) {
        int a = (int)g45_next_u32(), b = (int)g45_next_u32(), c = (int)g45_next_u32();
        printf("branch_ladder:%d=%d\n", i, g45_branch_ladder(a, b, c));
    }
    for (i = 0; i < N; i += 1) {
        int op = (int)g45_next_u32(), a = (int)g45_next_u32(), b = (int)g45_next_u32();
        printf("switch_alu:%d=%d\n", i, g45_switch_alu(op, a, b));
    }
    for (i = 0; i < N; i += 1) {
        int n = (int)g45_next_u32();
        printf("collatz_bounded:%d=%d\n", i, g45_collatz_bounded(n));
    }
    for (i = 0; i < N; i += 1) {
        int a = (int)g45_next_u32(), b = (int)g45_next_u32();
        printf("gcd_euclid:%d=%d\n", i, g45_gcd_euclid(a, b));
    }
    for (i = 0; i < N; i += 1) {
        int n = (int)g45_next_u32();
        printf("fib_iter:%d=%u\n", i, g45_fib_iter(n));
    }
    for (i = 0; i < N; i += 1) {
        int n = (int)g45_next_u32();
        printf("fib_rec:%d=%d\n", i, g45_fib_rec(n));
    }
    for (i = 0; i < N; i += 1) {
        unsigned int seed = g45_next_u32();
        int steps = (int)g45_next_u32();
        printf("xorshift32_n:%d=%u\n", i, g45_xorshift32_n(seed, steps));
    }
    for (i = 0; i < N; i += 1) {
        unsigned int a = g45_next_u32(), b = g45_next_u32();
        printf("fnv1a_32_mix:%d=%u\n", i, g45_fnv1a_32_mix(a, b));
    }
    for (i = 0; i < N; i += 1) {
        unsigned int x = g45_next_u32();
        printf("crc32_word:%d=%u\n", i, g45_crc32_word(x));
    }
    for (i = 0; i < N; i += 1) {
        int r = (int)g45_next_u32(), c = (int)g45_next_u32();
        printf("nested_grid:%d=%u\n", i, g45_nested_grid(r, c));
    }
    for (i = 0; i < N; i += 1) {
        unsigned int x = (i == 0) ? 0u : ((i == 1) ? 0xFFFFFFFFu : g45_next_u32());
        if (i < 2) (void)g45_next_u32();
        printf("isqrt_u32:%d=%u\n", i, g45_isqrt_u32(x));
    }
    for (i = 0; i < N; i += 1) {
        int len = (int)(g45_next_u32() & 15u) + 1;
        for (k = 0; k < len; k += 1) {
            arr[k] = (int)((g45_next_u32() & 0xFFFFu) - 32768u);
        }
        printf("mem_prefix_sum:%d=%d\n", i, g45_mem_prefix_sum(arr, len));
    }
    for (i = 0; i < N; i += 1) {
        int len = (int)(g45_next_u32() & 15u) + 1;
        for (k = 0; k < len; k += 1) {
            arr[k] = (int)g45_next_u32();
        }
        printf("mem_insert_sort:%d=%d\n", i, g45_mem_insert_sort(arr, len));
    }
    for (i = 0; i < N; i += 1) {
        int len = (int)(g45_next_u32() & 15u) + 1;
        int key;
        for (k = 0; k < len; k += 1) {
            arr[k] = (int)g45_next_u32();
        }
        key = ((i & 1) == 0) ? arr[i % len] : (int)g45_next_u32();
        if ((i & 1) == 0) (void)g45_next_u32();
        printf("mem_bsearch_fold:%d=%d\n", i, g45_mem_bsearch_fold(arr, len, key));
    }
    return 0;
}
#endif
