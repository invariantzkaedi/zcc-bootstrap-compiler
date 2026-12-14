/*
 * ZCC Isodynamia Omega Phase II — Win32 Runtime Compatibility Gate Tests
 * (G39, G40, G41, G51, G52, G53, G54 / ISO-01..ISO-04)
 */
#include <errno.h>
#include <fcntl.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <io.h>
#define close _close
#else
#include <sys/mman.h>
#include <unistd.h>
#endif

#include "prelude.h"
#include "zcc_ir_verify.h"

#ifdef _WIN32
extern int setenv(const char *name, const char *value, int overwrite);
extern int unsetenv(const char *name);
extern int shm_open(const char *name, int oflag, int mode);
extern int shm_unlink(const char *name);
extern void *mmap(void *addr, size_t length, int prot, int flags, int fd, size_t offset);
extern int munmap(void *addr, size_t length);
extern FILE *fmemopen(void *buf, size_t size, const char *mode);
extern FILE *open_memstream(char **ptr, size_t *sizeloc);
#endif

extern char g_reg_types[MAX_INSTRS][16];
extern bool g_reg_is_param[MAX_INSTRS];
extern char g_fn_ret_type[16];
extern void load_func_reg_info(Function *fn);

static int test_setenv_unsetenv(void) {
    if (setenv("ZCC_ISO_VAR", "alpha", 1) != 0) return 0;
    const char *v1 = getenv("ZCC_ISO_VAR");
    if (!v1 || strcmp(v1, "alpha") != 0) return 0;

    if (setenv("ZCC_ISO_VAR", "beta", 0) != 0) return 0;
    const char *v2 = getenv("ZCC_ISO_VAR");
    if (!v2 || strcmp(v2, "alpha") != 0) return 0;

    if (setenv("ZCC_ISO_VAR", "gamma", 1) != 0) return 0;
    const char *v3 = getenv("ZCC_ISO_VAR");
    if (!v3 || strcmp(v3, "gamma") != 0) return 0;

    if (unsetenv("ZCC_ISO_VAR") != 0) return 0;
    const char *v4 = getenv("ZCC_ISO_VAR");
    if (v4 != NULL && v4[0] != '\0') return 0;
    return 1;
}

static int test_shm_open_and_mmap(void) {
    const char *shm_name = "zcc_isodynamia_ring_test";
    const char payload[] = "ISODYNAMIA_SHM_MAGIC_2026";
    (void)shm_unlink(shm_name);

    int fd1 = shm_open(shm_name, 2 | 0x40 | 0x200 /* O_RDWR|O_CREAT|O_TRUNC */, 0600);
    if (fd1 < 0) return 0;

    void *m1 = mmap(NULL, 4096, 1 | 2 /* PROT_READ|PROT_WRITE */, 1 /* MAP_SHARED */, fd1, 0);
    if (m1 == (void *)-1 || m1 == NULL) {
        close(fd1);
        (void)shm_unlink(shm_name);
        return 0;
    }
    memcpy(m1, payload, sizeof(payload));

    int fd2 = shm_open(shm_name, 2 /* O_RDWR */, 0);
    if (fd2 < 0) {
        munmap(m1, 4096);
        close(fd1);
        (void)shm_unlink(shm_name);
        return 0;
    }

    void *m2 = mmap(NULL, 4096, 1 | 2, 1, fd2, 0);
    int ok = 0;
    if (m2 != (void *)-1 && m2 != NULL) {
        ok = (memcmp(m2, payload, sizeof(payload)) == 0);
        munmap(m2, 4096);
    }

    munmap(m1, 4096);
    close(fd2);
    close(fd1);
    if (shm_unlink(shm_name) != 0) return 0;
    return ok;
}

static int test_anon_mmap(void) {
    void *p = mmap(NULL, 8192, 1 | 2, 0x22 /* MAP_PRIVATE|MAP_ANONYMOUS */, -1, 0);
    if (p == (void *)-1 || p == NULL) return 0;
    volatile uint32_t *words = (volatile uint32_t *)p;
    words[0] = 0xCAFEBABEu;
    words[1024] = 0x12345678u;
    int ok = (words[0] == 0xCAFEBABEu && words[1024] == 0x12345678u);
    if (munmap(p, 8192) != 0) return 0;
    return ok;
}

static int test_mmap_prot_and_cow(void) {
#ifdef _WIN32
    errno = 0;
    void *bad = mmap(NULL, 4096, 1 | 2, 0 /* missing MAP_SHARED|MAP_PRIVATE */, -1, 0);
    if (bad != (void *)-1 || errno != EINVAL) return 0;

    void *p_ro = mmap(NULL, 4096, 1 /* PROT_READ */, 0x22, -1, 0);
    if (p_ro == (void *)-1) return 0;
    MEMORY_BASIC_INFORMATION mbi;
    memset(&mbi, 0, sizeof(mbi));
    if (VirtualQuery(p_ro, &mbi, sizeof(mbi)) == 0 || mbi.Protect != PAGE_READONLY) {
        munmap(p_ro, 4096);
        return 0;
    }
    munmap(p_ro, 4096);

    void *p_none = mmap(NULL, 4096, 0 /* PROT_NONE */, 0x22, -1, 0);
    if (p_none == (void *)-1) return 0;
    memset(&mbi, 0, sizeof(mbi));
    if (VirtualQuery(p_none, &mbi, sizeof(mbi)) == 0 || mbi.Protect != PAGE_NOACCESS) {
        munmap(p_none, 4096);
        return 0;
    }
    munmap(p_none, 4096);

    const char *cow_name = "zcc_cow_test_shm";
    (void)shm_unlink(cow_name);
    int fd = shm_open(cow_name, 2 | 0x40 | 0x200, 0600);
    if (fd < 0) return 0;
    char *shared = (char *)mmap(NULL, 4096, 1 | 2, 1 /* MAP_SHARED */, fd, 0);
    if (shared == (char *)-1) {
        close(fd);
        (void)shm_unlink(cow_name);
        return 0;
    }
    memcpy(shared, "BASE_COPY", 10);

    char *priv = (char *)mmap(NULL, 4096, 1 | 2, 2 /* MAP_PRIVATE */, fd, 0);
    if (priv == (char *)-1) {
        munmap(shared, 4096);
        close(fd);
        (void)shm_unlink(cow_name);
        return 0;
    }
    int cow_ok = (memcmp(priv, "BASE_COPY", 10) == 0);
    memcpy(priv, "PRIV_ONLY", 10);
    if (memcmp(shared, "BASE_COPY", 10) != 0 || memcmp(priv, "PRIV_ONLY", 10) != 0) {
        cow_ok = 0;
    }
    munmap(priv, 4096);
    munmap(shared, 4096);
    close(fd);
    (void)shm_unlink(cow_name);
    return cow_ok;
#else
    return 1;
#endif
}

static int test_fmemopen_read_writeback(void) {
    char src[] = "MOVQ $42, %RAX\nRET\n";
    FILE *fp = fmemopen(src, strlen(src), "r");
    if (!fp) return 0;
    char buf[64] = {0};
    size_t n = fread(buf, 1, sizeof(buf) - 1, fp);
    fclose(fp);
    if (n != strlen(src) || strcmp(buf, src) != 0) return 0;

    char wbuf[64];
    memset(wbuf, 'X', sizeof(wbuf));
    FILE *wp = fmemopen(wbuf, sizeof(wbuf), "w+");
    if (!wp) return 0;
    fprintf(wp, "part1=");
    if (fflush(wp) != 0 || strcmp(wbuf, "part1=") != 0) {
        fclose(wp);
        return 0;
    }
    fprintf(wp, "%d", 2026);
    if (fclose(wp) != 0 || strcmp(wbuf, "part1=2026") != 0) {
        return 0;
    }

    char abuf[64] = "head:";
    FILE *ap = fmemopen(abuf, sizeof(abuf), "a+");
    if (!ap) return 0;
    fprintf(ap, "tail");
    if (fclose(ap) != 0 || strcmp(abuf, "head:tail") != 0) {
        return 0;
    }
    return 1;
}

static int test_open_memstream_sync(void) {
    char *ptr = NULL;
    size_t sz = 9999;
    FILE *fp = open_memstream(&ptr, &sz);
    if (!fp) return 0;

    fprintf(fp, "alpha=%d;", 42);
    if (fflush(fp) != 0) {
        fclose(fp);
        free(ptr);
        return 0;
    }
    if (!ptr || sz != 9 || strcmp(ptr, "alpha=42;") != 0) {
        fclose(fp);
        free(ptr);
        return 0;
    }

    fprintf(fp, "beta=%s", "omega");
    if (fclose(fp) != 0) {
        free(ptr);
        return 0;
    }
    int ok = (ptr != NULL && sz == 19 && strcmp(ptr, "alpha=42;beta=omega") == 0);
    free(ptr);
    return ok;
}

#ifdef _WIN32
typedef struct {
    int tid;
    int ok;
} MtWorkerArg;

static DWORD WINAPI compat_mt_worker(LPVOID param) {
    MtWorkerArg *arg = (MtWorkerArg *)param;
    arg->ok = 1;
    for (int iter = 0; iter < 32; iter++) {
        void *p = mmap(NULL, 4096, 1 | 2, 0x22, -1, 0);
        if (p == (void *)-1 || p == NULL) {
            arg->ok = 0;
            return 1;
        }
        volatile uint64_t *q = (volatile uint64_t *)p;
        *q = ((uint64_t)arg->tid << 32) | (uint64_t)iter;
        if (*q != (((uint64_t)arg->tid << 32) | (uint64_t)iter)) {
            arg->ok = 0;
        }
        if (munmap(p, 4096) != 0) {
            arg->ok = 0;
            return 1;
        }

        char *ptr = NULL;
        size_t sz = 0;
        FILE *fp = open_memstream(&ptr, &sz);
        if (!fp) {
            arg->ok = 0;
            return 1;
        }
        char expected[64];
        snprintf(expected, sizeof(expected), "T%d:%d", arg->tid, iter);
        fprintf(fp, "%s", expected);
        if (fclose(fp) != 0 || !ptr || sz != strlen(expected) || strcmp(ptr, expected) != 0) {
            arg->ok = 0;
        }
        free(ptr);
        if (!arg->ok) return 1;
    }
    return 0;
}
#endif

static int test_multithread_stress(void) {
#ifdef _WIN32
    MtWorkerArg args[4];
    HANDLE threads[4];
    for (int i = 0; i < 4; i++) {
        args[i].tid = i;
        args[i].ok = 0;
        threads[i] = CreateThread(NULL, 0, compat_mt_worker, &args[i], 0, NULL);
        if (!threads[i]) return 0;
    }
    WaitForMultipleObjects(4, threads, TRUE, 30000);
    int all_ok = 1;
    for (int i = 0; i < 4; i++) {
        CloseHandle(threads[i]);
        if (!args[i].ok) all_ok = 0;
    }
    return all_ok;
#else
    return 1;
#endif
}

static int run_shm_child(const char *shm_name) {
    int fd = shm_open(shm_name, 2 /* O_RDWR */, 0);
    if (fd < 0) return 2;
    char *m = (char *)mmap(NULL, 4096, 1 | 2, 1 /* MAP_SHARED */, fd, 0);
    if (m == (char *)-1) {
        close(fd);
        return 3;
    }
    int rc = 0;
    if (strncmp(m, "PARENT_SENTINEL_V2", 18) != 0) {
        rc = 4;
    } else {
        memcpy(m + 64, "CHILD_ACK_V2", 13);
        FlushViewOfFile(m, 128);
    }
    munmap(m, 4096);
    close(fd);
    return rc;
}

static int test_multiprocess_shm(void) {
#ifdef _WIN32
    char self_exe[MAX_PATH];
    DWORD len = GetModuleFileNameA(NULL, self_exe, (DWORD)sizeof(self_exe));
    if (len == 0 || len >= (DWORD)sizeof(self_exe)) return 0;

    const char *shm_name = "zcc_multiproc_shm_test";
    (void)shm_unlink(shm_name);
    int fd = shm_open(shm_name, 2 | 0x40 | 0x200, 0600);
    if (fd < 0) return 0;

    char *m = (char *)mmap(NULL, 4096, 1 | 2, 1, fd, 0);
    if (m == (char *)-1) {
        close(fd);
        (void)shm_unlink(shm_name);
        return 0;
    }
    memset(m, 0, 128);
    memcpy(m, "PARENT_SENTINEL_V2", 19);
    FlushViewOfFile(m, 128);

    char cmdline[MAX_PATH * 2];
    snprintf(cmdline, sizeof(cmdline), "\"%s\" --shm-child %s", self_exe, shm_name);

    STARTUPINFOA si;
    PROCESS_INFORMATION pi;
    memset(&si, 0, sizeof(si));
    si.cb = sizeof(si);
    memset(&pi, 0, sizeof(pi));

    if (!CreateProcessA(NULL, cmdline, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi)) {
        munmap(m, 4096);
        close(fd);
        (void)shm_unlink(shm_name);
        return 0;
    }
    DWORD wait_rc = WaitForSingleObject(pi.hProcess, 10000);
    DWORD exit_code = 99;
    GetExitCodeProcess(pi.hProcess, &exit_code);
    CloseHandle(pi.hProcess);
    CloseHandle(pi.hThread);

    int ok = (wait_rc == WAIT_OBJECT_0 && exit_code == 0 && strcmp(m + 64, "CHILD_ACK_V2") == 0);
    munmap(m, 4096);
    close(fd);
    (void)shm_unlink(shm_name);
    return ok;
#else
    return 1;
#endif
}

static int test_real_func_reg_info(void) {
    /* Seed stale garbage to prove load_func_reg_info(fn) clears and reloads real metadata */
    snprintf(g_reg_types[77], sizeof(g_reg_types[77]), "STALE");
    g_reg_is_param[77] = true;
    snprintf(g_fn_ret_type, sizeof(g_fn_ret_type), "STALE");

    Function *fn = (Function *)calloc(1, sizeof(Function));
    Block *bb = (Block *)calloc(1, sizeof(Block));
    Instr *ins = (Instr *)calloc(1, sizeof(Instr));
    if (!fn || !bb || !ins) {
        free(ins); free(bb); free(fn);
        return 0;
    }
    for (int i = 0; i < MAX_INSTRS; i++) fn->def_block[i] = NO_BLOCK;

    snprintf(fn->name, sizeof(fn->name), "probe_fn");
    snprintf(fn->ret_type, sizeof(fn->ret_type), "i32");
    fn->n_blocks = 1;
    fn->blocks[0] = bb;

    ins->op = OP_ADD;
    ins->dst = 2;
    ins->ir_type = IR_TY_I32;
    ins->n_src = 2;
    ins->src[0] = 1; /* undef / external param */
    ins->src[1] = 3; /* undef / external param */
    bb->head = ins;
    bb->tail = ins;
    bb->n_instrs = 1;

    fn->def_of[2] = ins;
    fn->def_block[2] = 0;

    load_func_reg_info(fn);

    int ok = (
        g_reg_types[77][0] == '\0' &&
        !g_reg_is_param[77] &&
        strcmp(g_fn_ret_type, "i32") == 0 &&
        g_reg_is_param[1] == true &&
        g_reg_is_param[3] == true &&
        g_reg_is_param[2] == false &&
        strcmp(g_reg_types[2], "i32") == 0
    );

    free(ins);
    free(bb);
    free(fn);
    return ok;
}

int main(int argc, char **argv) {
    if (argc == 3 && strcmp(argv[1], "--shm-child") == 0) {
        return run_shm_child(argv[2]);
    }

    int r1 = test_setenv_unsetenv();
    int r2 = test_shm_open_and_mmap();
    int r3 = test_anon_mmap();
    int r4 = test_mmap_prot_and_cow();
    int r5 = test_fmemopen_read_writeback();
    int r6 = test_open_memstream_sync();
    int r7 = test_multithread_stress();
    int r8 = test_multiprocess_shm();
    int r9 = test_real_func_reg_info();

    int total = 9;
    int passed = r1 + r2 + r3 + r4 + r5 + r6 + r7 + r8 + r9;
    int failed = total - passed;

    printf(
        "{\n"
        "  \"schemaVersion\": \"2.2\",\n"
        "  \"testsPassed\": %d,\n"
        "  \"testsFailed\": %d,\n"
        "  \"subsystems\": {\n"
        "    \"setenv_unsetenv\": %s,\n"
        "    \"shm_open_mmap\": %s,\n"
        "    \"anon_mmap\": %s,\n"
        "    \"mmap_prot_cow\": %s,\n"
        "    \"fmemopen_writeback\": %s,\n"
        "    \"open_memstream\": %s,\n"
        "    \"multithread_stress\": %s,\n"
        "    \"multiprocess_shm\": %s,\n"
        "    \"real_func_reg_info\": %s\n"
        "  },\n"
        "  \"passed\": %s\n"
        "}\n",
        passed,
        failed,
        r1 ? "true" : "false",
        r2 ? "true" : "false",
        r3 ? "true" : "false",
        r4 ? "true" : "false",
        r5 ? "true" : "false",
        r6 ? "true" : "false",
        r7 ? "true" : "false",
        r8 ? "true" : "false",
        r9 ? "true" : "false",
        failed == 0 ? "true" : "false"
    );
    return failed == 0 ? 0 : 1;
}
