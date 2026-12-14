/*
 * ZCC Isodynamia Omega — Win64 MS x64 ABI + Direct PE32+ Verification Driver (G44, G47)
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "src/win64_pe_emit.h"

extern long long win64_add4(long long a, long long b, long long c, long long d);
extern long long win64_weighted6(long long a, long long b, long long c, long long d, long long e, long long f);
extern int win64_rec_fib(int n);
extern long long win64_call_host(long long a, long long b, long long c, long long d);

long long host_combine4(long long a, long long b, long long c, long long d) {
    return (a * 7LL) - (b * 5LL) + (c * 3LL) + d;
}

static uint16_t read_u16_le(const uint8_t *p) {
    return (uint16_t)p[0] | ((uint16_t)p[1] << 8);
}

static uint32_t read_u32_le(const uint8_t *p) {
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static int verify_direct_pe_emit(void) {
    const char *pe_path = "zcc_direct_pe_test.exe";
    /* mov eax, 42; ret */
    const uint8_t code[6] = { 0xB8, 0x2A, 0x00, 0x00, 0x00, 0xC3 };
    remove(pe_path);
    if (zcc_emit_win64_pe_file_ex(pe_path, code, sizeof(code), 0) != 0) {
        return 0;
    }

    FILE *f = fopen(pe_path, "rb");
    if (!f) {
        remove(pe_path);
        return 0;
    }
    uint8_t hdr[512];
    size_t n = fread(hdr, 1, sizeof(hdr), f);
    fclose(f);
    remove(pe_path);

    if (n < 0x100) return 0;
    /* DOS magic 'MZ' */
    if (read_u16_le(hdr) != 0x5A4D) return 0;
    uint32_t lfanew = read_u32_le(hdr + 0x3C);
    if (lfanew != 0x80 || (size_t)(lfanew + 24 + 2) > n) return 0;
    /* PE signature 'PE\0\0' */
    if (read_u32_le(hdr + lfanew) != 0x00004550u) return 0;
    /* Machine AMD64 (0x8664) & OptionalHeader Magic PE32+ (0x020B) */
    uint16_t machine = read_u16_le(hdr + lfanew + 4);
    uint16_t opt_magic = read_u16_le(hdr + lfanew + 24);
    return (machine == 0x8664 && opt_magic == 0x020B) ? 1 : 0;
}

int main(void) {
    int total = 0;
    int mismatches = 0;

    /* 1. 4-register GP arguments including 64-bit values > 32 bits */
    const long long add_cases[6][4] = {
        {1LL, 2LL, 3LL, 4LL},
        {-10LL, 25LL, -7LL, 100LL},
        {0x100000001LL, 0x200000002LL, 50LL, -999LL},
        {0LL, 0LL, 0LL, 0LL},
        {9876543210LL, -1234567890LL, 42LL, 17LL},
        {-0x400000000LL, 0x300000000LL, -1LL, 5LL},
    };
    for (int i = 0; i < 6; i++) {
        long long a = add_cases[i][0], b = add_cases[i][1], c = add_cases[i][2], d = add_cases[i][3];
        long long exp_v = (a * 3LL) + (b * 2LL) - c + d;
        long long got_v = win64_add4(a, b, c, d);
        total++;
        if (got_v != exp_v) mismatches++;
    }

    /* 2. 6-argument calls exercising Win64 5th & 6th stack parameters */
    const long long w6_cases[6][6] = {
        {1LL, 2LL, 3LL, 4LL, 5LL, 6LL},
        {-1LL, -2LL, -3LL, -4LL, -5LL, -6LL},
        {10LL, 0LL, -10LL, 20LL, -30LL, 40LL},
        {0x100000000LL, 2LL, 3LL, 4LL, 0x200000000LL, -7LL},
        {7LL, 11LL, 13LL, 17LL, 19LL, 23LL},
        {1000LL, -500LL, 250LL, -125LL, 64LL, -32LL},
    };
    for (int i = 0; i < 6; i++) {
        long long a = w6_cases[i][0], b = w6_cases[i][1], c = w6_cases[i][2];
        long long d = w6_cases[i][3], e = w6_cases[i][4], f = w6_cases[i][5];
        long long exp_v = a + (b * 2LL) + (c * 3LL) + (d * 4LL) + (e * 5LL) + (f * 6LL);
        long long got_v = win64_weighted6(a, b, c, d, e, f);
        total++;
        if (got_v != exp_v) mismatches++;
    }

    /* 3. Recursive calls exercising Win64 32-byte shadow space + stack alignment */
    const int fib_exp[7] = {0, 1, 1, 5, 21, 55, 610};
    const int fib_n[7]   = {0, 1, 2, 5,  8, 10,  15};
    for (int i = 0; i < 7; i++) {
        total++;
        if (win64_rec_fib(fib_n[i]) != fib_exp[i]) mismatches++;
    }

    /* 4. Bidirectional ZCC -> GCC MS x64 ABI calls */
    const long long cb_cases[5][4] = {
        {3LL, 10LL, 7LL, 0x11LL},
        {-5LL, 4LL, -8LL, 0x55LL},
        {0x100000000LL, 2LL, 3LL, 4LL},
        {0LL, 0LL, 0LL, 0LL},
        {123LL, -456LL, 789LL, 1024LL},
    };
    for (int i = 0; i < 5; i++) {
        long long a = cb_cases[i][0], b = cb_cases[i][1], c = cb_cases[i][2], d = cb_cases[i][3];
        long long exp_v = host_combine4(a + 1LL, b - 2LL, c * 2LL, d ^ 0x55LL) + 100LL;
        long long got_v = win64_call_host(a, b, c, d);
        total++;
        if (got_v != exp_v) mismatches++;
    }

    int pe_ok = verify_direct_pe_emit();
    int passed = (total >= 20 && mismatches == 0 && pe_ok == 1);

    printf(
        "{\n"
        "  \"schemaVersion\": \"2.1\",\n"
        "  \"vectorsEvaluated\": %d,\n"
        "  \"mismatches\": %d,\n"
        "  \"directPeHeaderValid\": %s,\n"
        "  \"passed\": %s\n"
        "}\n",
        total,
        mismatches,
        pe_ok ? "true" : "false",
        passed ? "true" : "false"
    );
    return passed ? 0 : 1;
}
