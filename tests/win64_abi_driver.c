/*
 * ZCC Isodynamia Omega Phase II — Win64 MS x64 ABI + Direct PE32+ Execution Driver
 * (G44, G47, G47-II, G57 / ISO-06)
 */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#endif

/* Direct prototypes from src/win64_pe_emit.c (avoids PE struct redef with <windows.h>) */
extern int zcc_emit_win64_pe_file_ex(const char *filename, const uint8_t *code_bytes,
                                     size_t code_len, uint32_t entry_offset);
extern void zcc_win64_pe_calc_iat_rvas(size_t code_len, const char **imported_funcs,
                                       size_t num_imported_funcs, uint32_t *out_iat_rvas);
extern int zcc_emit_win64_pe_file_with_imports(const char *filename, const uint8_t *code_bytes,
                                               size_t code_len, uint32_t entry_offset,
                                               const char **imported_funcs, size_t num_imported_funcs);

struct Win64Pair {
    long long x;
    long long y;
};

extern long long win64_add4(long long a, long long b, long long c, long long d);
extern long long win64_weighted6(long long a, long long b, long long c, long long d, long long e, long long f);
extern int win64_rec_fib(int n);
extern long long win64_call_host(long long a, long long b, long long c, long long d);
extern double win64_fp4(double a, double b, double c, double d);
extern long long win64_struct_sum(struct Win64Pair *p, long long scale);
extern long long win64_callee_saved_stress(long long a, long long b, long long c, long long d);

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
    if (read_u16_le(hdr) != 0x5A4D) return 0;
    uint32_t lfanew = read_u32_le(hdr + 0x3C);
    if (lfanew != 0x80 || (size_t)(lfanew + 24 + 2) > n) return 0;
    if (read_u32_le(hdr + lfanew) != 0x00004550u) return 0;
    uint16_t machine = read_u16_le(hdr + lfanew + 4);
    uint16_t opt_magic = read_u16_le(hdr + lfanew + 24);
    return (machine == 0x8664 && opt_magic == 0x020B) ? 1 : 0;
}

static int verify_direct_pe_exec(uint32_t expected_code) {
#ifdef _WIN32
    const char *pe_path = "zcc_direct_pe_exec.exe";
    const char *imports[1] = { "ExitProcess" };
    uint32_t iat_rva = 0;
    zcc_win64_pe_calc_iat_rvas(15, imports, 1, &iat_rva);
    if (iat_rva == 0) return 0;

    int32_t rip_disp = (int32_t)(iat_rva - (0x1000u + 15u));
    uint8_t code[15];
    /* sub rsp, 0x28 */
    code[0] = 0x48; code[1] = 0x83; code[2] = 0xEC; code[3] = 0x28;
    /* mov ecx, expected_code */
    code[4] = 0xB9;
    code[5] = (uint8_t)(expected_code & 0xFFu);
    code[6] = (uint8_t)((expected_code >> 8) & 0xFFu);
    code[7] = (uint8_t)((expected_code >> 16) & 0xFFu);
    code[8] = (uint8_t)((expected_code >> 24) & 0xFFu);
    /* call qword ptr [rip + rip_disp] */
    code[9]  = 0xFF;
    code[10] = 0x15;
    code[11] = (uint8_t)((uint32_t)rip_disp & 0xFFu);
    code[12] = (uint8_t)(((uint32_t)rip_disp >> 8) & 0xFFu);
    code[13] = (uint8_t)(((uint32_t)rip_disp >> 16) & 0xFFu);
    code[14] = (uint8_t)(((uint32_t)rip_disp >> 24) & 0xFFu);

    remove(pe_path);
    if (zcc_emit_win64_pe_file_with_imports(pe_path, code, sizeof(code), 0, imports, 1) != 0) {
        remove(pe_path);
        return 0;
    }

    STARTUPINFOA si;
    PROCESS_INFORMATION pi;
    memset(&si, 0, sizeof(si));
    si.cb = sizeof(si);
    memset(&pi, 0, sizeof(pi));

    char cmd[64];
    snprintf(cmd, sizeof(cmd), "%s", pe_path);
    if (!CreateProcessA(NULL, cmd, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi)) {
        remove(pe_path);
        return 0;
    }

    DWORD wait_rc = WaitForSingleObject(pi.hProcess, 10000);
    DWORD got_code = 0xFFFFFFFFu;
    int got_ok = GetExitCodeProcess(pi.hProcess, &got_code);
    CloseHandle(pi.hProcess);
    CloseHandle(pi.hThread);
    remove(pe_path);

    return (wait_rc == WAIT_OBJECT_0 && got_ok != 0 && got_code == expected_code) ? 1 : 0;
#else
    (void)expected_code;
    return 0;
#endif
}

__attribute__((noinline))
static long long call_callee_saved_probe(long long a, long long b, long long c, long long d, int *clobbered_out) {
    long long s0 = 0x1111222233334444LL;
    long long s1 = 0x2222333344445555LL;
    long long s2 = 0x3333444455556666LL;
    long long s3 = 0x4444555566667777LL;
    long long s4 = 0x5555666677778888LL;
    long long s5 = 0x6666777788889999LL;
    __asm__ volatile("" : "+r"(s0), "+r"(s1), "+r"(s2), "+r"(s3), "+r"(s4), "+r"(s5));
    long long res = win64_callee_saved_stress(a, b, c, d);
    __asm__ volatile("" : "+r"(s0), "+r"(s1), "+r"(s2), "+r"(s3), "+r"(s4), "+r"(s5));
    *clobbered_out = (
        s0 != 0x1111222233334444LL ||
        s1 != 0x2222333344445555LL ||
        s2 != 0x3333444455556666LL ||
        s3 != 0x4444555566667777LL ||
        s4 != 0x5555666677778888LL ||
        s5 != 0x6666777788889999LL
    ) ? 1 : 0;
    return res;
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

    /* 5. G47-II: Floating-point XMM0..XMM3 args & return */
    int fp_ok = 1;
    const double fp_cases[6][4] = {
        {1.0, 2.0, 3.0, 4.0},
        {-2.5, 10.25, 1.5, 8.0},
        {0.0, 0.0, 0.0, 0.0},
        {12.5, -3.5, 4.25, -6.0},
        {100.125, 50.25, 25.5, 10.0},
        {-7.75, -2.25, -5.0, 16.0},
    };
    for (int i = 0; i < 6; i++) {
        double a = fp_cases[i][0], b = fp_cases[i][1], c = fp_cases[i][2], d = fp_cases[i][3];
        double exp_v = (a * 2.0) + b - c + (d * 0.5);
        double got_v = win64_fp4(a, b, c, d);
        total++;
        if (fabs(got_v - exp_v) > 1e-12) {
            mismatches++;
            fp_ok = 0;
        }
    }

    /* 6. G47-II: Aggregate struct pointer passing */
    int struct_ok = 1;
    const long long st_cases[6][3] = {
        {10LL, 20LL, 3LL},
        {-5LL, 12LL, 4LL},
        {0x100000000LL, 5LL, 2LL},
        {0LL, 0LL, 99LL},
        {1234LL, -234LL, -7LL},
        {42LL, 58LL, 10LL},
    };
    for (int i = 0; i < 6; i++) {
        struct Win64Pair pr;
        pr.x = st_cases[i][0];
        pr.y = st_cases[i][1];
        long long exp_v = (pr.x + pr.y) * st_cases[i][2];
        long long got_v = win64_struct_sum(&pr, st_cases[i][2]);
        total++;
        if (got_v != exp_v) {
            mismatches++;
            struct_ok = 0;
        }
    }

    /* 7. G47-II: Non-volatile callee-saved register preservation */
    int cs_ok = 1;
    for (int i = 0; i < 6; i++) {
        long long a = add_cases[i][0], b = add_cases[i][1], c = add_cases[i][2], d = add_cases[i][3];
        long long s0 = a + 1LL, s1 = b + 2LL, s2 = c + 3LL, s3 = d + 4LL;
        long long s4 = s0 * s1, s5 = s2 * s3, s6 = s4 - s5, s7 = s0 ^ s3;
        long long exp_v = s0 + s1 + s2 + s3 + s4 + s5 + s6 + s7;
        int clobbered = 1;
        long long got_v = call_callee_saved_probe(a, b, c, d, &clobbered);
        total++;
        if (got_v != exp_v || clobbered != 0) {
            mismatches++;
            cs_ok = 0;
        }
    }

    int pe_hdr_ok = verify_direct_pe_emit();
    int pe_exec_42 = verify_direct_pe_exec(42u);
    int pe_exec_73 = verify_direct_pe_exec(73u);
    int pe_exec_ok = (pe_exec_42 == 1 && pe_exec_73 == 1);

    int passed = (
        total == 42 &&
        mismatches == 0 &&
        fp_ok == 1 &&
        struct_ok == 1 &&
        cs_ok == 1 &&
        pe_hdr_ok == 1 &&
        pe_exec_ok == 1
    );

    printf(
        "{\n"
        "  \"schemaVersion\": \"2.2\",\n"
        "  \"vectorsEvaluated\": %d,\n"
        "  \"mismatches\": %d,\n"
        "  \"fpAbiPassed\": %s,\n"
        "  \"structAbiPassed\": %s,\n"
        "  \"calleeSavedPassed\": %s,\n"
        "  \"directPeHeaderValid\": %s,\n"
        "  \"directPeExecuted\": %s,\n"
        "  \"directPeExitCodes\": [%d, %d],\n"
        "  \"passed\": %s\n"
        "}\n",
        total,
        mismatches,
        fp_ok ? "true" : "false",
        struct_ok ? "true" : "false",
        cs_ok ? "true" : "false",
        pe_hdr_ok ? "true" : "false",
        pe_exec_ok ? "true" : "false",
        pe_exec_42 ? 42 : -1,
        pe_exec_73 ? 73 : -1,
        passed ? "true" : "false"
    );
    return passed ? 0 : 1;
}
