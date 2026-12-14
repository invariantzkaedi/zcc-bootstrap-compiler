/*
 * ZCC Isodynamia Omega — Win32 Runtime Compatibility Gate Tests (G39, G40, G41)
 *
 * Verifies non-stub Win32 implementations of:
 *   1. setenv / unsetenv
 *   2. shm_open + ftruncate/mmap + munmap + shm_unlink
 *   3. Anonymous mmap(MAP_ANONYMOUS) + munmap
 *   4. fmemopen + fseek/ftell + read parity
 *   5. open_memstream + fprintf + fflush (mid-stream sync) + fclose (final buffer)
 *   6. PE/COFF strong register metadata symbols
 */
#include <fcntl.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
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

static int test_fmemopen_read(void) {
    char src[] = "MOVQ $42, %RAX\nRET\n";
    FILE *fp = fmemopen(src, strlen(src), "r");
    if (!fp) return 0;
    char buf[64] = {0};
    size_t n = fread(buf, 1, sizeof(buf) - 1, fp);
    fclose(fp);
    return (n == strlen(src) && strcmp(buf, src) == 0);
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

static int test_coff_metadata_symbols(void) {
    snprintf(g_reg_types[7], sizeof(g_reg_types[7]), "i64");
    g_reg_is_param[7] = true;
    snprintf(g_fn_ret_type, sizeof(g_fn_ret_type), "i32");
    load_func_reg_info(NULL);
    return (strcmp(g_reg_types[7], "i64") == 0 && g_reg_is_param[7] && strcmp(g_fn_ret_type, "i32") == 0);
}

int main(void) {
    int r1 = test_setenv_unsetenv();
    int r2 = test_shm_open_and_mmap();
    int r3 = test_anon_mmap();
    int r4 = test_fmemopen_read();
    int r5 = test_open_memstream_sync();
    int r6 = test_coff_metadata_symbols();

    int total = 6;
    int passed = r1 + r2 + r3 + r4 + r5 + r6;
    int failed = total - passed;

    printf(
        "{\n"
        "  \"schemaVersion\": \"2.1\",\n"
        "  \"testsPassed\": %d,\n"
        "  \"testsFailed\": %d,\n"
        "  \"subsystems\": {\n"
        "    \"setenv_unsetenv\": %s,\n"
        "    \"shm_open_mmap\": %s,\n"
        "    \"anon_mmap\": %s,\n"
        "    \"fmemopen\": %s,\n"
        "    \"open_memstream\": %s,\n"
        "    \"coff_metadata\": %s\n"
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
        failed == 0 ? "true" : "false"
    );
    return failed == 0 ? 0 : 1;
}
