#include <limits.h>
#include <stdint.h>
#include <stdio.h>

struct __attribute__((packed)) packed_u16 { uint16_t v; };
struct __attribute__((packed)) packed_u32 { uint32_t v; };

static inline uint32_t t_get_u16(const uint8_t *p) {
    return ((const struct packed_u16 *)p)->v;
}

static inline int32_t t_get_i32(const uint8_t *p) {
    return (int32_t)((const struct packed_u32 *)p)->v;
}

static inline void t_put_u32(uint8_t *p, uint32_t val) {
    ((struct packed_u32 *)p)->v = val;
}

static int dense_signed_switch(int x) {
    int acc = 0;
    switch (x) {
    case -3: acc += 100; /* fallthrough */
    case -2: acc += 20; break;
    case -1: return 31;
    case 0:  return 47;
    case 1:  return 53;
    case 3:  return 79;
    case 5:  return 113;
    default: return 999 + x;
    }
    return acc;
}

static uint32_t dense_u32_high_switch(uint32_t x) {
    switch (x) {
    case 0x80000000U: return 11U;
    case 0x80000001U: return 22U;
    case 0x80000003U: return 33U;
    case 0x80000004U: return 44U;
    case 0x80000006U: return 55U;
    default: return x ^ 0x55AAU;
    }
}

static uint64_t sparse_s64_switch(long long x) {
    switch (x) {
    case -9223372036854775807LL - 1LL: return 101ULL;
    case -1000000000000LL: return 202ULL;
    case -5LL: return 303ULL;
    case 0LL: return 404ULL;
    case 17LL: return 505ULL;
    case 999999999999LL: return 606ULL;
    case 2147483647LL: return 707ULL;
    case 9223372036854775807LL: return 808ULL;
    default: return (uint64_t)x ^ 0xCAFEBABE1234ULL;
    }
}

static uint64_t sparse_u64_switch(uint64_t x) {
    switch (x) {
    case 0ULL: return 11ULL;
    case 7ULL: return 22ULL;
    case 0x7fffffffULL: return 33ULL;
    case 0x80000000ULL: return 44ULL;
    case 0x100000000ULL: return 55ULL;
    case 0x123456789abcdef0ULL: return 66ULL;
    case 0xfffffffffffffffeULL: return 77ULL;
    case 0xffffffffffffffffULL: return 88ULL;
    default: return x + 9ULL;
    }
}

static uint64_t vm_loop_test(uint8_t *buf, int len) {
    uint8_t *pc = buf;
    uint8_t *end = buf + len;
    uint64_t h = 1469598103934665603ULL;
    int32_t s = -10;
    uint32_t u = 1U;
    while (pc + 4 <= end) {
        uint32_t op = pc[0];
        switch (op) {
        case 0:
            h ^= t_get_u16(pc + 1);
            pc += 3;
            s -= 3;
            break;
        case 1:
            h += (uint64_t)(int64_t)t_get_i32(pc + 1);
            pc += 5;
            u += 5U;
            break;
        case 2:
            t_put_u32(pc + 1, (uint32_t)(h ^ u));
            pc += 5;
            break;
        case 3:
            h = (h * 1099511628211ULL) ^ (uint32_t)s;
            pc += 1;
            break;
        case 4:
            h ^= (uint64_t)dense_signed_switch((int)(pc[1]) - 5);
            pc += 2;
            break;
        default:
            pc += 1;
            break;
        }
    }
    return h ^ (uint64_t)(uint32_t)s ^ u;
}

int main(void) {
    int i;
    uint64_t acc = 0;
    for (i = -6; i <= 8; i++) {
        acc = (acc * 131ULL) ^ (uint64_t)(uint32_t)dense_signed_switch(i);
    }
    uint32_t ucases[7] = {0x7fffffffU, 0x80000000U, 0x80000001U, 0x80000002U, 0x80000003U, 0x80000006U, 0x80000007U};
    for (i = 0; i < 7; i++) {
        acc = (acc * 131ULL) ^ dense_u32_high_switch(ucases[i]);
    }
    long long s64_cases[10] = {
        (-9223372036854775807LL - 1LL), -1000000000000LL, -5LL, 0LL, 17LL,
        999999999999LL, 2147483647LL, 9223372036854775807LL, -42LL, 123456789LL
    };
    for (i = 0; i < 10; i++) {
        acc ^= sparse_s64_switch(s64_cases[i]) * (uint64_t)(i + 1);
    }
    uint64_t u64_cases[10] = {
        0ULL, 7ULL, 0x7fffffffULL, 0x80000000ULL, 0x100000000ULL,
        0x123456789abcdef0ULL, 0xfffffffffffffffeULL, 0xffffffffffffffffULL, 5ULL, 0xdeadbeefULL
    };
    for (i = 0; i < 10; i++) {
        acc ^= sparse_u64_switch(u64_cases[i]) * (uint64_t)(i + 3);
    }
    uint8_t buf[64];
    for (i = 0; i < 64; i++) buf[i] = (uint8_t)((i * 7 + 3) % 6);
    acc ^= vm_loop_test(buf, 64);
    for (i = 0; i < 64; i += 4) acc ^= t_get_i32(buf + i);
    printf("T1_HASH=%016llx\n", (unsigned long long)acc);
    return 0;
}
