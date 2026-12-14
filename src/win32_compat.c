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

/* ── G40: POSIX Memory Mapping (`mmap` / `munmap`) & SRWLOCK ────────────── */

#define MAX_WIN32_MMAPS 64

typedef struct {
    void *addr;
    HANDLE hMap;
    int is_virtual_alloc;
} Win32MmapEntry;

static SRWLOCK g_compat_lock = SRWLOCK_INIT;
static Win32MmapEntry g_mmaps[MAX_WIN32_MMAPS];

void *mmap(void *addr, size_t length, int prot, int flags, int fd, size_t offset) {
    (void)addr;
    if (length == 0) {
        errno = EINVAL;
        return (void *)-1;
    }
    int share_bits = flags & 0x03; /* MAP_SHARED=0x01, MAP_PRIVATE=0x02 */
    if (share_bits == 0 || share_bits == 0x03) {
        errno = EINVAL;
        return (void *)-1;
    }
    if ((uint64_t)length > UINT64_MAX - (uint64_t)offset) {
        errno = EINVAL;
        return (void *)-1;
    }

    int want_read = (prot & 1) != 0;
    int want_write = (prot & 2) != 0;
    int want_exec = (prot & 4) != 0;
    int want_none = (prot & 7) == 0;
    int is_private = (flags & 0x02) != 0;
    int is_anon = (fd < 0) || ((flags & 0x20) != 0);

    AcquireSRWLockExclusive(&g_compat_lock);
    int slot = -1;
    for (int i = 0; i < MAX_WIN32_MMAPS; i++) {
        if (g_mmaps[i].addr == NULL) {
            slot = i;
            g_mmaps[i].addr = (void *)(uintptr_t)1; /* reserve slot */
            break;
        }
    }
    ReleaseSRWLockExclusive(&g_compat_lock);

    if (slot < 0) {
        errno = ENOMEM;
        return (void *)-1;
    }

    if (is_anon) {
        DWORD vprot;
        if (want_none) {
            vprot = PAGE_NOACCESS;
        } else if (want_exec) {
            vprot = want_write ? PAGE_EXECUTE_READWRITE : (want_read ? PAGE_EXECUTE_READ : PAGE_EXECUTE);
        } else {
            vprot = want_write ? PAGE_READWRITE : PAGE_READONLY;
        }
        void *p = VirtualAlloc(NULL, length, MEM_COMMIT | MEM_RESERVE, vprot);
        if (!p) {
            AcquireSRWLockExclusive(&g_compat_lock);
            g_mmaps[slot].addr = NULL;
            ReleaseSRWLockExclusive(&g_compat_lock);
            errno = ENOMEM;
            return (void *)-1;
        }
        AcquireSRWLockExclusive(&g_compat_lock);
        g_mmaps[slot].addr = p;
        g_mmaps[slot].hMap = NULL;
        g_mmaps[slot].is_virtual_alloc = 1;
        ReleaseSRWLockExclusive(&g_compat_lock);
        return p;
    }

    HANDLE hFile = (HANDLE)_get_osfhandle(fd);
    if (hFile == INVALID_HANDLE_VALUE) {
        AcquireSRWLockExclusive(&g_compat_lock);
        g_mmaps[slot].addr = NULL;
        ReleaseSRWLockExclusive(&g_compat_lock);
        errno = EBADF;
        return (void *)-1;
    }

    LARGE_INTEGER cur_size;
    if (!GetFileSizeEx(hFile, &cur_size)) {
        AcquireSRWLockExclusive(&g_compat_lock);
        g_mmaps[slot].addr = NULL;
        ReleaseSRWLockExclusive(&g_compat_lock);
        errno = EBADF;
        return (void *)-1;
    }

    uint64_t req_end = (uint64_t)offset + (uint64_t)length;
    if ((uint64_t)cur_size.QuadPart < req_end) {
        if (is_private || !want_write) {
            AcquireSRWLockExclusive(&g_compat_lock);
            g_mmaps[slot].addr = NULL;
            ReleaseSRWLockExclusive(&g_compat_lock);
            errno = EINVAL;
            return (void *)-1;
        }
        LARGE_INTEGER new_end;
        new_end.QuadPart = (LONGLONG)req_end;
        if (!SetFilePointerEx(hFile, new_end, NULL, FILE_BEGIN) || !SetEndOfFile(hFile)) {
            AcquireSRWLockExclusive(&g_compat_lock);
            g_mmaps[slot].addr = NULL;
            ReleaseSRWLockExclusive(&g_compat_lock);
            errno = EIO;
            return (void *)-1;
        }
    }

    DWORD flProtect;
    DWORD dwAccess;
    if (want_none) {
        flProtect = PAGE_READONLY;
        dwAccess = FILE_MAP_READ;
    } else if (is_private && want_write) {
        flProtect = want_exec ? PAGE_EXECUTE_WRITECOPY : PAGE_WRITECOPY;
        dwAccess = FILE_MAP_COPY | (want_exec ? FILE_MAP_EXECUTE : 0);
    } else if (want_exec) {
        flProtect = want_write ? PAGE_EXECUTE_READWRITE : PAGE_EXECUTE_READ;
        dwAccess = (want_write ? FILE_MAP_ALL_ACCESS : FILE_MAP_READ) | FILE_MAP_EXECUTE;
    } else {
        flProtect = want_write ? PAGE_READWRITE : PAGE_READONLY;
        dwAccess = want_write ? (FILE_MAP_WRITE | FILE_MAP_READ) : FILE_MAP_READ;
    }

    HANDLE hMap = CreateFileMappingA(hFile, NULL, flProtect, 0, 0, NULL);
    if (!hMap) {
        AcquireSRWLockExclusive(&g_compat_lock);
        g_mmaps[slot].addr = NULL;
        ReleaseSRWLockExclusive(&g_compat_lock);
        errno = EACCES;
        return (void *)-1;
    }

    void *view = MapViewOfFile(
        hMap,
        dwAccess,
        (DWORD)((uint64_t)offset >> 32),
        (DWORD)((uint64_t)offset & 0xFFFFFFFFULL),
        length
    );
    if (!view) {
        CloseHandle(hMap);
        AcquireSRWLockExclusive(&g_compat_lock);
        g_mmaps[slot].addr = NULL;
        ReleaseSRWLockExclusive(&g_compat_lock);
        errno = ENOMEM;
        return (void *)-1;
    }

    if (want_none) {
        DWORD old_prot = 0;
        if (!VirtualProtect(view, length, PAGE_NOACCESS, &old_prot)) {
            UnmapViewOfFile(view);
            CloseHandle(hMap);
            AcquireSRWLockExclusive(&g_compat_lock);
            g_mmaps[slot].addr = NULL;
            ReleaseSRWLockExclusive(&g_compat_lock);
            errno = EACCES;
            return (void *)-1;
        }
    }

    AcquireSRWLockExclusive(&g_compat_lock);
    g_mmaps[slot].addr = view;
    g_mmaps[slot].hMap = hMap;
    g_mmaps[slot].is_virtual_alloc = 0;
    ReleaseSRWLockExclusive(&g_compat_lock);
    return view;
}

int munmap(void *addr, size_t length) {
    (void)length;
    if (!addr || addr == (void *)-1) {
        errno = EINVAL;
        return -1;
    }
    AcquireSRWLockExclusive(&g_compat_lock);
    for (int i = 0; i < MAX_WIN32_MMAPS; i++) {
        if (g_mmaps[i].addr == addr) {
            HANDLE hMap = g_mmaps[i].hMap;
            int is_va = g_mmaps[i].is_virtual_alloc;
            g_mmaps[i].addr = NULL;
            g_mmaps[i].hMap = NULL;
            g_mmaps[i].is_virtual_alloc = 0;
            ReleaseSRWLockExclusive(&g_compat_lock);
            int ok = 0;
            if (is_va) {
                ok = VirtualFree(addr, 0, MEM_RELEASE) ? 0 : -1;
            } else {
                ok = UnmapViewOfFile(addr) ? 0 : -1;
                if (hMap) {
                    CloseHandle(hMap);
                }
            }
            return ok;
        }
    }
    ReleaseSRWLockExclusive(&g_compat_lock);
    if (UnmapViewOfFile(addr)) return 0;
    if (VirtualFree(addr, 0, MEM_RELEASE)) return 0;
    errno = EINVAL;
    return -1;
}

/* ── G41 / G53: Memory Streams (`fmemopen` / `open_memstream` + wrap) ── */

#define MAX_WIN32_MEMSTREAMS 64

typedef struct {
    FILE *fp;
    char **ptr;
    size_t *sizeloc;
    char *owned_buf;
    int is_fmemopen;
    char *caller_buf;
    size_t caller_cap;
    int writable;
} Win32Memstream;

static Win32Memstream g_memstreams[MAX_WIN32_MEMSTREAMS];

static int sync_memstream_slot_locked(int idx) {
    Win32Memstream *ms = &g_memstreams[idx];
    if (!ms->fp) return 0;
    if (__real_fflush(ms->fp) != 0) return -1;

    if (ms->is_fmemopen) {
        if (!ms->writable || !ms->caller_buf || ms->caller_cap == 0) return 0;
        long long cur_pos = _ftelli64(ms->fp);
        if (cur_pos < 0) return -1;
        if (_fseeki64(ms->fp, 0, SEEK_END) != 0) return -1;
        long long eof_len = _ftelli64(ms->fp);
        if (eof_len < 0) {
            _fseeki64(ms->fp, cur_pos, SEEK_SET);
            return -1;
        }
        if (_fseeki64(ms->fp, 0, SEEK_SET) != 0) return -1;
        size_t to_copy = (size_t)eof_len;
        if (to_copy > ms->caller_cap) to_copy = ms->caller_cap;
        if (to_copy > 0) {
            size_t got = fread(ms->caller_buf, 1, to_copy, ms->fp);
            to_copy = got;
        }
        if (to_copy < ms->caller_cap) {
            ms->caller_buf[to_copy] = '\0';
        }
        _fseeki64(ms->fp, cur_pos, SEEK_SET);
        return 0;
    }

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

FILE *fmemopen(void *buf, size_t size, const char *mode) {
    if (!mode || !*mode) {
        errno = EINVAL;
        return NULL;
    }
    char m0 = mode[0];
    if (m0 != 'r' && m0 != 'w' && m0 != 'a') {
        errno = EINVAL;
        return NULL;
    }
    int is_plus = (strchr(mode, '+') != NULL);
    int writable = (m0 == 'w' || m0 == 'a' || is_plus);

    FILE *fp = open_temp_delete_on_close();
    if (!fp) return NULL;

    if (buf != NULL && size > 0) {
        if (m0 == 'r') {
            if (fwrite(buf, 1, size, fp) != size) {
                __real_fclose(fp);
                errno = EIO;
                return NULL;
            }
            rewind(fp);
        } else if (m0 == 'a') {
            const char *cb = (const char *)buf;
            size_t init_len = 0;
            while (init_len < size && cb[init_len] != '\0') init_len++;
            if (init_len > 0 && fwrite(buf, 1, init_len, fp) != init_len) {
                __real_fclose(fp);
                errno = EIO;
                return NULL;
            }
        }
    }

    if (writable && buf != NULL) {
        AcquireSRWLockExclusive(&g_compat_lock);
        int slot = -1;
        for (int i = 0; i < MAX_WIN32_MEMSTREAMS; i++) {
            if (g_memstreams[i].fp == NULL) {
                slot = i;
                break;
            }
        }
        if (slot < 0) {
            ReleaseSRWLockExclusive(&g_compat_lock);
            __real_fclose(fp);
            errno = EMFILE;
            return NULL;
        }
        g_memstreams[slot].fp = fp;
        g_memstreams[slot].ptr = NULL;
        g_memstreams[slot].sizeloc = NULL;
        g_memstreams[slot].owned_buf = NULL;
        g_memstreams[slot].is_fmemopen = 1;
        g_memstreams[slot].caller_buf = (char *)buf;
        g_memstreams[slot].caller_cap = size;
        g_memstreams[slot].writable = 1;
        ReleaseSRWLockExclusive(&g_compat_lock);
    }
    return fp;
}

FILE *open_memstream(char **ptr, size_t *sizeloc) {
    if (!ptr || !sizeloc) {
        errno = EINVAL;
        return NULL;
    }
    FILE *fp = open_temp_delete_on_close();
    if (!fp) return NULL;

    AcquireSRWLockExclusive(&g_compat_lock);
    int slot = -1;
    for (int i = 0; i < MAX_WIN32_MEMSTREAMS; i++) {
        if (g_memstreams[i].fp == NULL) {
            slot = i;
            break;
        }
    }
    if (slot < 0) {
        ReleaseSRWLockExclusive(&g_compat_lock);
        __real_fclose(fp);
        errno = EMFILE;
        return NULL;
    }
    *ptr = NULL;
    *sizeloc = 0;
    g_memstreams[slot].fp = fp;
    g_memstreams[slot].ptr = ptr;
    g_memstreams[slot].sizeloc = sizeloc;
    g_memstreams[slot].owned_buf = NULL;
    g_memstreams[slot].is_fmemopen = 0;
    g_memstreams[slot].caller_buf = NULL;
    g_memstreams[slot].caller_cap = 0;
    g_memstreams[slot].writable = 1;
    ReleaseSRWLockExclusive(&g_compat_lock);
    return fp;
}

int __wrap_fflush(FILE *fp) {
    if (fp == NULL) {
        AcquireSRWLockExclusive(&g_compat_lock);
        for (int i = 0; i < MAX_WIN32_MEMSTREAMS; i++) {
            if (g_memstreams[i].fp != NULL) {
                if (sync_memstream_slot_locked(i) != 0) {
                    ReleaseSRWLockExclusive(&g_compat_lock);
                    return EOF;
                }
            }
        }
        ReleaseSRWLockExclusive(&g_compat_lock);
        return __real_fflush(NULL);
    }
    AcquireSRWLockExclusive(&g_compat_lock);
    for (int i = 0; i < MAX_WIN32_MEMSTREAMS; i++) {
        if (g_memstreams[i].fp == fp) {
            int rc = sync_memstream_slot_locked(i);
            ReleaseSRWLockExclusive(&g_compat_lock);
            return (rc == 0) ? 0 : EOF;
        }
    }
    ReleaseSRWLockExclusive(&g_compat_lock);
    return __real_fflush(fp);
}

int __wrap_fclose(FILE *fp) {
    AcquireSRWLockExclusive(&g_compat_lock);
    for (int i = 0; i < MAX_WIN32_MEMSTREAMS; i++) {
        if (g_memstreams[i].fp == fp) {
            (void)sync_memstream_slot_locked(i);
            g_memstreams[i].fp = NULL;
            g_memstreams[i].ptr = NULL;
            g_memstreams[i].sizeloc = NULL;
            g_memstreams[i].owned_buf = NULL;
            g_memstreams[i].is_fmemopen = 0;
            g_memstreams[i].caller_buf = NULL;
            g_memstreams[i].caller_cap = 0;
            g_memstreams[i].writable = 0;
            break;
        }
    }
    ReleaseSRWLockExclusive(&g_compat_lock);
    return __real_fclose(fp);
}

/* Strong PE/COFF definitions matching src/opt/ir_verify.c symbols (G54) */
char g_reg_types[MAX_INSTRS][16];
bool g_reg_is_param[MAX_INSTRS];
char g_fn_ret_type[16];

static const char *win32_ir_type_str(const Instr *it) {
    if (it->is_float) return "f64";
    switch (it->ir_type) {
        case IR_TY_I32: return "i32";
        case IR_TY_U32: return "u32";
        case IR_TY_U64: return "u64";
        case IR_TY_I64:
        default:        return "i64";
    }
}

void load_func_reg_info(Function *fn) {
    memset(g_reg_types, 0, sizeof(g_reg_types));
    memset(g_reg_is_param, 0, sizeof(g_reg_is_param));
    memset(g_fn_ret_type, 0, sizeof(g_fn_ret_type));
    if (!fn) return;

    if (fn->ret_type[0] != '\0') {
        snprintf(g_fn_ret_type, sizeof(g_fn_ret_type), "%s", fn->ret_type);
    } else {
        snprintf(g_fn_ret_type, sizeof(g_fn_ret_type), "i64");
    }

    for (uint32_t bi = 0; bi < fn->n_blocks && bi < MAX_BLOCKS; bi++) {
        Block *bb = fn->blocks[bi];
        if (!bb) continue;
        for (Instr *it = bb->head; it; it = it->next) {
            if (it->dst > 0 && it->dst < MAX_INSTRS) {
                snprintf(g_reg_types[it->dst], sizeof(g_reg_types[it->dst]), "%s", win32_ir_type_str(it));
                if (it->is_param) {
                    g_reg_is_param[it->dst] = true;
                }
            }
            uint32_t ns = (it->n_src <= MAX_OPERANDS) ? it->n_src : MAX_OPERANDS;
            for (uint32_t si = 0; si < ns; si++) {
                RegID r = it->src[si];
                if (r > 0 && r < MAX_INSTRS && (fn->def_of[r] == NULL || fn->def_block[r] == NO_BLOCK)) {
                    g_reg_is_param[r] = true;
                    if (g_reg_types[r][0] == '\0') {
                        snprintf(g_reg_types[r], sizeof(g_reg_types[r]), "i64");
                    }
                }
            }
            if (it->op == OP_PHI) {
                uint32_t np = (it->n_phi <= MAX_PHI_SOURCES) ? it->n_phi : MAX_PHI_SOURCES;
                for (uint32_t pi = 0; pi < np; pi++) {
                    RegID r = it->phi[pi].reg;
                    if (r > 0 && r < MAX_INSTRS && (fn->def_of[r] == NULL || fn->def_block[r] == NO_BLOCK)) {
                        g_reg_is_param[r] = true;
                        if (g_reg_types[r][0] == '\0') {
                            snprintf(g_reg_types[r], sizeof(g_reg_types[r]), "i64");
                        }
                    }
                }
            }
            if (it->op == OP_CALL) {
                uint32_t na = (it->n_call_args <= MAX_CALL_ARGS) ? it->n_call_args : MAX_CALL_ARGS;
                for (uint32_t ai = 0; ai < na; ai++) {
                    RegID r = it->call_args[ai];
                    if (r > 0 && r < MAX_INSTRS && (fn->def_of[r] == NULL || fn->def_block[r] == NO_BLOCK)) {
                        g_reg_is_param[r] = true;
                        if (g_reg_types[r][0] == '\0') {
                            snprintf(g_reg_types[r], sizeof(g_reg_types[r]), "i64");
                        }
                    }
                }
            }
        }
    }
}

#else
typedef int zcc_win32_compat_unused;
#endif /* _WIN32 */
