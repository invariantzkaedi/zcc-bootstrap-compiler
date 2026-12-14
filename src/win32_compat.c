/*
 * ZCC Autonomia / Isodynamia Omega — Full Win32 / PE32+ Runtime Compatibility Layer
 *
 * Implements real Windows backends (zero ENOSYS stubs) for:
 *   - G39: POSIX shared memory (`shm_open`, `shm_unlink`)
 *   - G40: POSIX file & anonymous memory mapping (`mmap`, `munmap`)
 *   - G41: POSIX memory streams (`fmemopen`, `open_memstream` synced via
 *          `--wrap=fclose` / `--wrap=fflush`)
 *   - Environment helpers (`setenv`, `unsetenv`)
 *   - Strong PE/COFF definitions matching `src/opt/ir_verify.c` weak symbols
 *
 * Compiled and linked into `zcc` ONLY on Windows / MinGW / MSYS targets.
 */
#ifdef _WIN32

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <io.h>
#include <fcntl.h>
#include <share.h>
#include <sys/stat.h>
#include <ctype.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdbool.h>
#include "prelude.h"
#include "zcc_ir_verify.h"

#ifndef _S_IREAD
#define _S_IREAD 0400
#endif
#ifndef _S_IWRITE
#define _S_IWRITE 0200
#endif

extern int __real_fclose(FILE *fp);
extern int __real_fflush(FILE *fp);

/* ── Temporary Delete-on-Close Helper ─────────────────────────────────── */

static FILE *open_temp_delete_on_close(void) {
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
    return fp;
}

/* ── Environment Variables ────────────────────────────────────────────── */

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

/* ── G39: POSIX Shared Memory Backing (`shm_open` / `shm_unlink`) ─────── */

static int build_shm_path(const char *name, char *out, size_t out_cap) {
    char tmp_dir[MAX_PATH];
    if (!name || !*name) {
        errno = EINVAL;
        return -1;
    }
    while (*name == '/') name++;
    if (!*name) {
        errno = EINVAL;
        return -1;
    }
    DWORD dlen = GetTempPathA((DWORD)sizeof(tmp_dir), tmp_dir);
    if (dlen == 0 || dlen >= (DWORD)sizeof(tmp_dir)) {
        errno = EIO;
        return -1;
    }
    char safe[160];
    size_t i = 0;
    for (; name[i] && i + 1 < sizeof(safe); i++) {
        unsigned char c = (unsigned char)name[i];
        safe[i] = (isalnum(c) || c == '_' || c == '-' || c == '.') ? (char)c : '_';
    }
    safe[i] = '\0';
    int n = snprintf(out, out_cap, "%szcc_shm_%s.bin", tmp_dir, safe);
    if (n <= 0 || (size_t)n >= out_cap) {
        errno = ENAMETOOLONG;
        return -1;
    }
    return 0;
}

int shm_open(const char *name, int oflag, int mode) {
    (void)mode;
    char path[MAX_PATH];
    if (build_shm_path(name, path, sizeof(path)) != 0) {
        return -1;
    }

    int acc = oflag & 3;
    int win_flags = _O_BINARY;
    if (acc == 1) {
        win_flags |= _O_WRONLY;
    } else if (acc == 2) {
        win_flags |= _O_RDWR;
    } else {
        win_flags |= _O_RDONLY;
    }

    if (oflag & (0x40 | _O_CREAT)) win_flags |= _O_CREAT;
    if (oflag & (0x80 | _O_EXCL)) win_flags |= _O_EXCL;
    if (oflag & (0x200 | _O_TRUNC)) win_flags |= _O_TRUNC;

    int fd = -1;
    errno_t err = _sopen_s(&fd, path, win_flags, _SH_DENYNO, _S_IREAD | _S_IWRITE);
    if (err != 0 || fd < 0) {
        errno = (err == EEXIST) ? EEXIST : ENOENT;
        return -1;
    }
    return fd;
}

int shm_unlink(const char *name) {
    char path[MAX_PATH];
    if (build_shm_path(name, path, sizeof(path)) != 0) {
        return -1;
    }
    if (!DeleteFileA(path)) {
        errno = ENOENT;
        return -1;
    }
    return 0;
}

/* ── G40: POSIX Memory Mapping (`mmap` / `munmap`) ────────────────────── */

#define MAX_WIN32_MMAPS 64

typedef struct {
    void *addr;
    HANDLE hMap;
    int is_virtual_alloc;
} Win32MmapEntry;

static Win32MmapEntry g_mmaps[MAX_WIN32_MMAPS];

void *mmap(void *addr, size_t length, int prot, int flags, int fd, size_t offset) {
    (void)addr;
    (void)flags;
    if (length == 0) {
        errno = EINVAL;
        return (void *)-1;
    }

    int slot = -1;
    for (int i = 0; i < MAX_WIN32_MMAPS; i++) {
        if (g_mmaps[i].addr == NULL) {
            slot = i;
            break;
        }
    }
    if (slot < 0) {
        errno = ENOMEM;
        return (void *)-1;
    }

    int want_write = (prot & 2) != 0;
    int want_exec = (prot & 4) != 0;

    if (fd < 0) {
        DWORD vprot = want_exec ? PAGE_EXECUTE_READWRITE : PAGE_READWRITE;
        void *p = VirtualAlloc(NULL, length, MEM_COMMIT | MEM_RESERVE, vprot);
        if (!p) {
            errno = ENOMEM;
            return (void *)-1;
        }
        g_mmaps[slot].addr = p;
        g_mmaps[slot].hMap = NULL;
        g_mmaps[slot].is_virtual_alloc = 1;
        return p;
    }

    HANDLE hFile = (HANDLE)_get_osfhandle(fd);
    if (hFile == INVALID_HANDLE_VALUE) {
        errno = EBADF;
        return (void *)-1;
    }

    LARGE_INTEGER cur_size;
    if (!GetFileSizeEx(hFile, &cur_size)) {
        errno = EBADF;
        return (void *)-1;
    }

    uint64_t req_end = (uint64_t)offset + (uint64_t)length;
    if ((uint64_t)cur_size.QuadPart < req_end) {
        if (!want_write) {
            errno = EINVAL;
            return (void *)-1;
        }
        LARGE_INTEGER new_end;
        new_end.QuadPart = (LONGLONG)req_end;
        if (!SetFilePointerEx(hFile, new_end, NULL, FILE_BEGIN) || !SetEndOfFile(hFile)) {
            errno = EIO;
            return (void *)-1;
        }
    }

    DWORD flProtect = want_exec
        ? (want_write ? PAGE_EXECUTE_READWRITE : PAGE_EXECUTE_READ)
        : (want_write ? PAGE_READWRITE : PAGE_READONLY);
    HANDLE hMap = CreateFileMappingA(hFile, NULL, flProtect, 0, 0, NULL);
    if (!hMap) {
        errno = EACCES;
        return (void *)-1;
    }

    DWORD dwAccess = want_exec
        ? (want_write ? (FILE_MAP_ALL_ACCESS | FILE_MAP_EXECUTE) : (FILE_MAP_READ | FILE_MAP_EXECUTE))
        : (want_write ? FILE_MAP_ALL_ACCESS : FILE_MAP_READ);
    void *view = MapViewOfFile(
        hMap,
        dwAccess,
        (DWORD)((uint64_t)offset >> 32),
        (DWORD)((uint64_t)offset & 0xFFFFFFFFULL),
        length
    );
    if (!view) {
        CloseHandle(hMap);
        errno = ENOMEM;
        return (void *)-1;
    }

    g_mmaps[slot].addr = view;
    g_mmaps[slot].hMap = hMap;
    g_mmaps[slot].is_virtual_alloc = 0;
    return view;
}

int munmap(void *addr, size_t length) {
    (void)length;
    if (!addr || addr == (void *)-1) {
        errno = EINVAL;
        return -1;
    }
    for (int i = 0; i < MAX_WIN32_MMAPS; i++) {
        if (g_mmaps[i].addr == addr) {
            int ok = 0;
            if (g_mmaps[i].is_virtual_alloc) {
                ok = VirtualFree(addr, 0, MEM_RELEASE) ? 0 : -1;
            } else {
                ok = UnmapViewOfFile(addr) ? 0 : -1;
                if (g_mmaps[i].hMap) {
                    CloseHandle(g_mmaps[i].hMap);
                }
            }
            g_mmaps[i].addr = NULL;
            g_mmaps[i].hMap = NULL;
            g_mmaps[i].is_virtual_alloc = 0;
            return ok;
        }
    }
    if (UnmapViewOfFile(addr)) return 0;
    if (VirtualFree(addr, 0, MEM_RELEASE)) return 0;
    errno = EINVAL;
    return -1;
}

/* ── G41: Memory Streams (`fmemopen` / `open_memstream` + wrap hooks) ─── */

FILE *fmemopen(void *buf, size_t size, const char *mode) {
    FILE *fp = open_temp_delete_on_close();
    if (!fp) return NULL;

    if (buf != NULL && size > 0 && (mode == NULL || mode[0] == 'r')) {
        if (fwrite(buf, 1, size, fp) != size) {
            __real_fclose(fp);
            errno = EIO;
            return NULL;
        }
        rewind(fp);
    }
    return fp;
}

#define MAX_WIN32_MEMSTREAMS 32

typedef struct {
    FILE *fp;
    char **ptr;
    size_t *sizeloc;
    char *owned_buf;
} Win32Memstream;

static Win32Memstream g_memstreams[MAX_WIN32_MEMSTREAMS];

static int sync_memstream_slot(int idx) {
    Win32Memstream *ms = &g_memstreams[idx];
    if (!ms->fp) return 0;
    if (__real_fflush(ms->fp) != 0) return -1;

    long long pos = _ftelli64(ms->fp);
    if (pos < 0) return -1;

    if (_fseeki64(ms->fp, 0, SEEK_SET) != 0) return -1;
    size_t nbytes = (size_t)pos;
    char *new_buf = (char *)realloc(ms->owned_buf, nbytes + 1);
    if (!new_buf) {
        _fseeki64(ms->fp, pos, SEEK_SET);
        errno = ENOMEM;
        return -1;
    }
    if (nbytes > 0) {
        size_t got = fread(new_buf, 1, nbytes, ms->fp);
        if (got < nbytes) nbytes = got;
    }
    new_buf[nbytes] = '\0';
    _fseeki64(ms->fp, pos, SEEK_SET);

    ms->owned_buf = new_buf;
    if (ms->ptr) *ms->ptr = new_buf;
    if (ms->sizeloc) *ms->sizeloc = nbytes;
    return 0;
}

FILE *open_memstream(char **ptr, size_t *sizeloc) {
    if (!ptr || !sizeloc) {
        errno = EINVAL;
        return NULL;
    }
    int slot = -1;
    for (int i = 0; i < MAX_WIN32_MEMSTREAMS; i++) {
        if (g_memstreams[i].fp == NULL) {
            slot = i;
            break;
        }
    }
    if (slot < 0) {
        errno = EMFILE;
        return NULL;
    }
    FILE *fp = open_temp_delete_on_close();
    if (!fp) return NULL;

    *ptr = NULL;
    *sizeloc = 0;
    g_memstreams[slot].fp = fp;
    g_memstreams[slot].ptr = ptr;
    g_memstreams[slot].sizeloc = sizeloc;
    g_memstreams[slot].owned_buf = NULL;
    return fp;
}

int __wrap_fflush(FILE *fp) {
    if (fp == NULL) {
        for (int i = 0; i < MAX_WIN32_MEMSTREAMS; i++) {
            if (g_memstreams[i].fp != NULL) {
                if (sync_memstream_slot(i) != 0) return EOF;
            }
        }
        return __real_fflush(NULL);
    }
    for (int i = 0; i < MAX_WIN32_MEMSTREAMS; i++) {
        if (g_memstreams[i].fp == fp) {
            return (sync_memstream_slot(i) == 0) ? 0 : EOF;
        }
    }
    return __real_fflush(fp);
}

int __wrap_fclose(FILE *fp) {
    for (int i = 0; i < MAX_WIN32_MEMSTREAMS; i++) {
        if (g_memstreams[i].fp == fp) {
            (void)sync_memstream_slot(i);
            g_memstreams[i].fp = NULL;
            g_memstreams[i].ptr = NULL;
            g_memstreams[i].sizeloc = NULL;
            g_memstreams[i].owned_buf = NULL;
            break;
        }
    }
    return __real_fclose(fp);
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
