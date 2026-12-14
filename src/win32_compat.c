/*
 * ZCC Autonomia Omega — Win32 / PE32+ POSIX & COFF Linkage Compatibility Layer
 *
 * Compiled and linked into `zcc` ONLY on Windows / MinGW / MSYS targets.
 */
#ifdef _WIN32

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <io.h>
#include <fcntl.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdbool.h>
#include "prelude.h"
#include "zcc_ir_verify.h"

int setenv(const char *name, const char *value, int overwrite) {
    if (!name || !*name || strchr(name, '=') != NULL) {
        errno = EINVAL;
        return -1;
    }
    if (!overwrite && GetEnvironmentVariableA(name, NULL, 0) > 0) {
        return 0;
    }
    return (_putenv_s(name, value ? value : "") == 0) ? 0 : -1;
}

int unsetenv(const char *name) {
    if (!name || !*name || strchr(name, '=') != NULL) {
        errno = EINVAL;
        return -1;
    }
    return (_putenv_s(name, "") == 0) ? 0 : -1;
}

int shm_open(const char *name, int oflag, int mode) {
    (void)name;
    (void)oflag;
    (void)mode;
    errno = ENOSYS;
    return -1;
}

void *mmap(void *addr, size_t length, int prot, int flags, int fd, size_t offset) {
    (void)addr;
    (void)length;
    (void)prot;
    (void)flags;
    (void)fd;
    (void)offset;
    errno = ENOSYS;
    return (void *)-1;
}

FILE *fmemopen(void *buf, size_t size, const char *mode) {
    char tmp_dir[MAX_PATH];
    char tmp_file[MAX_PATH];
    DWORD dlen = GetTempPathA((DWORD)sizeof(tmp_dir), tmp_dir);
    if (dlen == 0 || dlen >= (DWORD)sizeof(tmp_dir)) {
        errno = EIO;
        return NULL;
    }
    if (GetTempFileNameA(tmp_dir, "zcc", 0, tmp_file) == 0) {
        errno = EIO;
        return NULL;
    }

    HANDLE h = CreateFileA(
        tmp_file,
        GENERIC_READ | GENERIC_WRITE,
        0,
        NULL,
        CREATE_ALWAYS,
        FILE_ATTRIBUTE_TEMPORARY | FILE_FLAG_DELETE_ON_CLOSE,
        NULL
    );
    if (h == INVALID_HANDLE_VALUE) {
        DeleteFileA(tmp_file);
        errno = EIO;
        return NULL;
    }

    int fd = _open_osfhandle((intptr_t)h, _O_RDWR | _O_BINARY);
    if (fd < 0) {
        CloseHandle(h);
        errno = EIO;
        return NULL;
    }

    FILE *fp = _fdopen(fd, "w+b");
    if (!fp) {
        _close(fd);
        errno = EIO;
        return NULL;
    }

    if (buf != NULL && size > 0 && (mode == NULL || mode[0] == 'r')) {
        if (fwrite(buf, 1, size, fp) != size) {
            fclose(fp);
            errno = EIO;
            return NULL;
        }
        rewind(fp);
    }
    return fp;
}

FILE *open_memstream(char **ptr, size_t *sizeloc) {
    if (ptr) *ptr = NULL;
    if (sizeloc) *sizeloc = 0;
    errno = ENOSYS;
    return NULL;
}

/* Strong PE/COFF definitions matching src/opt/ir_verify.c weak symbols
 * (fn_max_register is already strongly defined in src/opt/zcc_ir_opt_helpers.c) */
char g_reg_types[MAX_INSTRS][16];
bool g_reg_is_param[MAX_INSTRS];
char g_fn_ret_type[16];

void load_func_reg_info(Function *fn) {
    (void)fn;
}

#else
typedef int zcc_win32_compat_unused;
#endif /* _WIN32 */
