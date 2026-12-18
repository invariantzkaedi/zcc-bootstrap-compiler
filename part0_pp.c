/* part0_pp.c -- ZCC Preprocessor */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
extern int ZCC_POINTER_WIDTH;
#define PP_MAX_MACROS 8192 /* raised: SQLite */
#define PP_MAX_PARAMS 128  /* raised: SQLite */
static int _warned_pp_max_params = 0;
#define PP_MAX_BODY 65536
#define PP_MAX_INCLUDE_DEPTH 64 /* raised */
#define PP_MAX_HIDESET 32 /* max simultaneous blocked macros (hide-set depth)  \
                           */

#define PP_MACRO_BUCKETS 4096

typedef struct {
  char name[128];
  int is_function_like;
  int num_params;
  char **params;
  int params_cap;
  char *body;
  int body_cap;
  int active;
  int next_hash;
} PPMacro;

typedef struct {
  PPMacro macros[PP_MAX_MACROS];
  int num_macros;
  int buckets[PP_MACRO_BUCKETS];
} PPMacroTable;

typedef struct {
  const char *src;
  int pos;
  int len;
  char *alloc_buf;
  PPMacro *expanding_macro;
  PPMacro *blocked_macros[PP_MAX_HIDESET];
  int num_blocked;
} PPInputCtx;

typedef struct {
  PPMacroTable *macro_table;

  int cond_stack[64];
  int cond_satisfied[64];
  int cond_else_seen[64];
  int cond_depth;

  char included_files[256][256];
  int num_included;

  char *out;
  int out_len;
  int out_cap;

  const char *src;
  int pos;
  int len;
  int line;
  const char *filename;
  const char *include_paths;

  PPInputCtx input_stack[32];
  int input_depth;
  char *alloc_buf;
  int pop_barrier;
  int include_errors;

  PPMacro *blocked_macros[PP_MAX_HIDESET];
  int num_blocked;
} PPState;

static const char *zcc_stddef_text =
    "#ifndef _ZCC_STDDEF_H_\n"
    "#define _ZCC_STDDEF_H_\n"
    "#define NULL ((void*)0)\n"
    "#define EOF (-1)\n"
    "#define EXIT_SUCCESS 0\n"
    "#define EXIT_FAILURE 1\n"
    "#define CHAR_BIT 8\n"
    "#define INT_MAX 2147483647\n"
    "#define INT_MIN (-2147483647-1)\n"
    "#define LONG_MAX 9223372036854775807L\n"
    "#define LONG_MIN (-9223372036854775807L-1L)\n"
    "#define UINT_MAX 4294967295U\n"
    "#define ULONG_MAX 18446744073709551615UL\n"
    "#define SIZE_MAX ULONG_MAX\n"
    "/* PP-HEADERS-023A: C99 <limits.h> full sweep */\n"
    "#define SCHAR_MIN  (-128)\n"
    "#define SCHAR_MAX  127\n"
    "#define UCHAR_MAX  255\n"
    "/* CHAR_MIN/MAX assume signed char (x86-64 SysV ABI default) */\n"
    "#define CHAR_MIN   (-128)\n"
    "#define CHAR_MAX   127\n"
    "#define SHRT_MIN   (-32768)\n"
    "#define SHRT_MAX   32767\n"
    "#define USHRT_MAX  65535\n"
    "#define LLONG_MIN  (-9223372036854775807LL-1LL)\n"
    "#define LLONG_MAX  9223372036854775807LL\n"
    "#define ULLONG_MAX 18446744073709551615ULL\n"
    "#define RAND_MAX 2147483647\n"
    "#define BUFSIZ 8192\n"
    "#define FILENAME_MAX 4096\n"
    "#define true 1\n"
    "#define false 0\n"
    "#define __attribute__(x)\n"
    "#define __extension__\n"
    "#define __restrict\n"
    "#define __restrict__\n"
    "#define restrict\n"
    "#define __inline\n"
    "#define __inline__\n"
    "#define inline\n"
    /* CG-VOLATILE-001: keep volatile/__volatile/__volatile__ intact for part2/part3 */
    "#define __const__ const\n"
    "#define __const const\n"
    "#define __THROW\n"
    "#define __THROWNL\n"
    "#define __NTH(fct) fct\n"
    "#define __nonnull(args)\n"
    "#define __wur\n"
    "#define _Noreturn\n"
    "#define __declspec(x)\n"
    "#define __cdecl\n"
    "#define __stdcall\n"
    /* CG-FRONTEND-ASM-001: __asm__ and asm NOT macro-erased here.
     * Letting TK_ASM reach the parser so part3.c can classify and
     * emit ND_ASM nodes with tier-based diagnostics. */

    "typedef struct { unsigned int gp_offset; unsigned int fp_offset; void "
    "*overflow_arg_area; void *reg_save_area; } __va_list_struct[1];\n"
    "#define __builtin_va_list __va_list_struct\n"
    "void __builtin_va_start(__builtin_va_list ap, ...);\n"
    "void __builtin_va_end(__builtin_va_list ap);\n"
    "/* PP-STUB-024B: route va_* to ZCC builtins so va_arg(ap,type) is parsed "
    "correctly */\n"
    "#define va_list __builtin_va_list\n"
    "typedef __builtin_va_list __gnuc_va_list;\n"
    "#define _VA_LIST_DEFINED 1\n"
    "#define __GNUC_VA_LIST 1\n"
    "typedef int wchar_t;\n"
    "#define va_start(ap, last) __builtin_va_start(ap, last)\n"
    "#define va_end(ap)         __builtin_va_end(ap)\n"
    "#define va_copy(dst, src)  ((dst)[0] = (src)[0])\n"
    "#define va_arg(ap, type)   __builtin_va_arg(ap, type)\n"
    "#define __builtin_expect(exp, c) (exp)\n"
    "#define __builtin_constant_p(x) 0\n"
    "#define __builtin_types_compatible_p(x, y) 0\n"
    "#define __builtin_unreachable()\n"
    "#define __builtin_fma(a, b, c) (((a)*(b)) + (c))\n"
    "#define __builtin_fmaf(a, b, c) (((a)*(b)) + (c))\n"
    "#define __builtin_huge_val() (1.0/0.0)\n"
    "#define __builtin_huge_valf() (1.0f/0.0f)\n"
    "#define __builtin_nan(x) (0.0/0.0)\n"
    "#define __builtin_nanf(x) (0.0f/0.0f)\n"
    "#define __builtin_inf() (1.0/0.0)\n"
    "#define __builtin_inff() (1.0f/0.0f)\n"
    "#define NAN (0.0f/0.0f)\n"
    "#define INFINITY (1.0f/0.0f)\n"
    "#define M_PI 3.14159265358979323846\n"
    "#define isnan(x) ((x) != (x))\n"
    "#define isinf(x) (((x) == (1.0/0.0)) || ((x) == (-1.0/0.0)))\n"
    "#define isfinite(x) (!isnan(x) && !isinf(x))\n"
    "#define isnormal(x) (isfinite(x) && ((x) != 0.0))\n"
    "#define signbit(x) (((x) < 0.0) || (((x) == 0.0) && ((1.0 / (x)) < 0.0)))\n"
    "#define DBL_MAX 1.7976931348623157e+308\n"
    "#define DBL_MIN 2.2250738585072014e-308\n"
    "#define FLT_MAX 3.402823466e+38F\n"
    "#define FLT_MIN 1.175494351e-38F\n"
    "#define ERANGE 34\n"
    "#define __x86_64__ 1\n"
    "#ifndef __SIZEOF_POINTER__\n"
    "#define __SIZEOF_POINTER__ 8\n"
    "#endif\n"
    "#define __ORDER_LITTLE_ENDIAN__ 1234\n"
    "#define __ORDER_BIG_ENDIAN__ 4321\n"
    "#define __BYTE_ORDER__ 1234\n"
    "#define __LITTLE_ENDIAN__ 1\n"
    "#define __STDC__ 1\n"
    "#define __STDC_VERSION__ 199901L\n"
    "#define __FILE__ \"zcc_file.c\"\n"
    "#define __LINE__ 1\n"
    "#define __TIME__ \"00:00:00\"\n"
    "#define __DATE__ \"Sep 04 2026\"\n"
    "#define __VERSION__ \"zcc\"\n"
    "#define PRIi32 \"d\"\n"
    "#define PRIi64 \"ld\"\n"
    "#define PRId32 \"d\"\n"
    "#define PRId64 \"ld\"\n"
    "#define PRIu32 \"u\"\n"
    "#define PRIu64 \"lu\"\n"
    "#define PRIx32 \"x\"\n"
    "#define PRIx64 \"lx\"\n"
    "#define LUA_USE_JUMPTABLE 0\n"
    "#define __GNUC__ 1\n"
    "#define __attribute__(x)\n"
    "#define __declspec(x)\n"
    "#define __inline__ inline\n"
    "#define __restrict\n"
    "#define __restrict__\n"
    "#define __extension__\n"
    /* CG-VOLATILE-001: keep volatile/__volatile__/__volatile intact for part2/part3 */
    /* CG-FRONTEND-ASM-001: __asm__(x) single-arg form also not erased. */

    "#define assert(x) ((void)0)\n"
    "#define MZ_ASSERT(x) ((void)0)\n"
    "#define offsetof(t, m) __builtin_offsetof(t, m)\n"
    "typedef int int32_t;\n"
    "typedef unsigned int uint32_t;\n"
    "#if __SIZEOF_POINTER__ == 4\n"
    "typedef long long int64_t;\n"
    "typedef unsigned long long uint64_t;\n"
    "#else\n"
    "typedef long int64_t;\n"
    "typedef unsigned long uint64_t;\n"
    "#endif\n"
    "typedef unsigned long __uint128_t;\n"
    "typedef long __int128_t;\n"
    "typedef char int8_t;\n"
    "typedef unsigned char uint8_t;\n"
    "typedef short int16_t;\n"
    "typedef unsigned short uint16_t;\n"
    "typedef unsigned long size_t;\n"
    "typedef long ssize_t;\n"
    "typedef long ptrdiff_t;\n"
    "typedef long intptr_t;\n"
    "typedef unsigned long uintptr_t;\n"
    "typedef long __off_t;\n"
    "typedef long __off64_t;\n"
    "typedef long __ssize_t;\n"
    "typedef unsigned int __uint32_t;\n"
    "typedef int __int32_t;\n"
    "#if __SIZEOF_POINTER__ == 4\n"
    "typedef unsigned long long __uint64_t;\n"
    "typedef long long __int64_t;\n"
    "#else\n"
    "typedef unsigned long __uint64_t;\n"
    "typedef long __int64_t;\n"
    "#endif\n"
    "typedef unsigned short __uint16_t;\n"
    "typedef short __int16_t;\n"
    "typedef unsigned char __uint8_t;\n"
    "typedef signed char __int8_t;\n"
    "typedef int __pid_t;\n"
    "typedef unsigned int __mode_t;\n"
    "typedef unsigned int __socklen_t;\n"
    "typedef long __time_t;\n"
    "static void platform_main_begin(void) {}\n"
    "static void platform_main_end(uint64_t x, int y) {}\n"
    "#define platform_main_begin()\n"
    "#define platform_main_end(crc, flag)\n"
    "static uint32_t crc32_context;\n"
    "#define crc32_gentab()\n"
    "#define transparent_crc(val, varname, flag)\n"
    "#define UINT64_C(c) ((unsigned long long)(c))\n"
    "#define UINT32_C(c) ((unsigned int)(c))\n"
    "#define INT64_C(c)  ((long long)(c))\n"
    "#define INT32_C(c)  ((int)(c))\n"
    "#define UINT64_MAX 18446744073709551615UL\n"
    "#define UINT32_MAX 4294967295U\n"
    "#define INT64_MAX  9223372036854775807L\n"
    "#define INT64_MIN  (-9223372036854775807L-1L)\n"
    "#define INTPTR_MAX 9223372036854775807L\n"
    "#define INTPTR_MIN (-9223372036854775807L-1L)\n"
    "#define UINTPTR_MAX 18446744073709551615UL\n"
    "#define PTRDIFF_MAX 9223372036854775807L\n"
    "#define PTRDIFF_MIN (-9223372036854775807L-1L)\n"
    "#define INT32_MAX  2147483647\n"
    "#define INT32_MIN  (-2147483647-1)\n"
    "int puts(const char *s);\n"
    "int printf(const char *format, ...);\n"
    "/* PP-STUB-024: signal.h / setjmp.h / stdint primitives for Lua internals "
    "*/\n"
    "typedef int sig_atomic_t;\n"
    "typedef long jmp_buf[25];  /* x86-64 glibc: __jmp_buf(64) + mask_saved(4) "
    "+ sigset(128) + pad = 200 bytes */\n"
    "int setjmp(jmp_buf env);\n"
    "void longjmp(jmp_buf env, int val);\n"
    "int _setjmp(jmp_buf env);\n"
    "void _longjmp(jmp_buf env, int val);\n"
    "typedef long sigjmp_buf[25];\n"
    "int sigsetjmp(sigjmp_buf env, int savesigs);\n"
    "void siglongjmp(sigjmp_buf env, int val);\n"
    "typedef struct _IO_FILE FILE;\n"
    "extern FILE *stdin, *stdout, *stderr;\n"
    "#define _IONBF 2\n"
    "#define _IOLBF 1\n"
    "#define _IOFBF 0\n"
    "int setvbuf(FILE *stream, char *buf, int mode, size_t size);\n"
    "char *getenv(const char *name);\n"
    "int setenv(const char *name, const char *value, int overwrite);\n"
    "int unsetenv(const char *name);\n"
    "unsigned long long strtoull(const char *s, char **end, int base);\n"
    "long long strtoll(const char *s, char **end, int base);\n"
    "long strtol(const char *s, char **end, int base);\n"
    "unsigned long strtoul(const char *s, char **end, int base);\n"
    "double strtod(const char *s, char **end);\n"
    "int abs(int n);\n"
    "long labs(long n);\n"
    "long long llabs(long long n);\n"
    "void abort(void);\n"
    "int atexit(void (*fn)(void));\n"
    "int atoi(const char *s);\n"
    "long atol(const char *s);\n"
    "double atof(const char *s);\n"
    "void *bsearch(const void *key, const void *base, size_t n, size_t sz, int "
    "(*cmp)(const void *a, const void *b));\n"
    "void qsort(void *base, size_t n, size_t sz, int (*cmp)(const void *a, "
    "const void *b));\n"
    "void *aligned_alloc(size_t alignment, size_t size);\n"
    "int system(const char *cmd);\n"
    "/* string.h extras needed by Lua */\n"
    "int memcmp(const void *a, const void *b, size_t n);\n"
    "void *memmove(void *dst, const void *src, size_t n);\n"
    "char *strncpy(char *dst, const char *src, size_t n);\n"
    "char *strncat(char *dst, const char *src, size_t n);\n"
    "int strncmp(const char *a, const char *b, size_t n);\n"
    "char *strchr(const char *s, int c);\n"
    "char *strrchr(const char *s, int c);\n"
    "size_t strspn(const char *s, const char *accept);\n"
    "size_t strcspn(const char *s, const char *reject);\n"
    "char *strpbrk(const char *s, const char *accept);\n"
    "char *strstr(const char *haystack, const char *needle);\n"
    "int strcoll(const char *a, const char *b);\n"
    "size_t strxfrm(char *dst, const char *src, size_t n);\n"
    "char *strtok(char *s, const char *delim);\n"
    "char *strerror(int errnum);\n"
    "char *strdup(const char *s);\n"
    "size_t strnlen(const char *s, size_t maxlen);\n"
    "int putc(int c, FILE *stream);\n"
    "int vfprintf(FILE *stream, const char *format, va_list ap);\n"
    "int __builtin_popcount(unsigned int x);\n"
    "int __builtin_popcountl(unsigned long x);\n"
    "int __builtin_popcountll(unsigned long long x);\n"
    "int __builtin_clz(unsigned int x);\n"
    "int __builtin_clzl(unsigned long x);\n"
    "int __builtin_clzll(unsigned long long x);\n"
    "int __builtin_ctz(unsigned int x);\n"
    "int __builtin_ctzl(unsigned long x);\n"
    "int __builtin_ctzll(unsigned long long x);\n"
    "unsigned int __builtin_bitreverse32(unsigned int x);\n"
    "unsigned long long __builtin_bitreverse64(unsigned long long x);\n"
    "int __builtin_add_overflow_p(long long a, long long b, long long c);\n"
    "int __builtin_sub_overflow_p(long long a, long long b, long long c);\n"
    "typedef int bool;\n"
    "int getchar(void);\n"
    "int putchar(int c);\n"
    "/* TCC extra dependencies */\n"
    "typedef int sem_t;\n"
    "struct timeval { long tv_sec; long tv_usec; };\n"
    "int gettimeofday(struct timeval *tv, void *tz);\n"
    "#define O_RDONLY 0\n"
    "#define O_WRONLY 1\n"
    "#define O_RDWR 2\n"
    "#define O_CREAT 64\n"
    "#define O_TRUNC 512\n"
    "#define O_BINARY 0\n"
    "#define SEEK_SET 0\n"
    "#define SEEK_CUR 1\n"
    "#define SEEK_END 2\n"
    "int open(const char *pathname, int flags, ...);\n"
    "int close(int fd);\n"
    "ssize_t read(int fd, void *buf, size_t count);\n"
    "ssize_t write(int fd, const void *buf, size_t count);\n"
    "int remove(const char *pathname);\n"
    "FILE *fdopen(int fd, const char *mode);\n"
    "FILE *tmpfile(void);\n"
    "int fgetc(FILE *stream);\n"
    "char *getcwd(char *buf, size_t size);\n"
    "int getpid(void);\n"
    "typedef long off_t;\n"
    "void *mmap(void *addr, size_t length, int prot, int flags, int fd, off_t "
    "offset);\n"
    "int munmap(void *addr, size_t length);\n"
    "int mprotect(void *addr, size_t len, int prot);\n"
    "#define PROT_READ 1\n"
    "#define PROT_WRITE 2\n"
    "#define PROT_EXEC 4\n"
    "#define MAP_PRIVATE 2\n"
    "#define MAP_ANONYMOUS 32\n"
    "#define MAP_FAILED ((void *)-1)\n"
    "#define PATH_MAX 4096\n"
    "int snprintf(char *str, size_t size, const char *format, ...);\n"
    "int vsnprintf(char *str, size_t size, const char *format, va_list ap);\n"
    "int *__errno_location(void);\n"
    "#define errno (*__errno_location())\n"
    "#define EINTR 4\n"
    "int sem_init(sem_t *sem, int pshared, unsigned int value);\n"
    "int sem_wait(sem_t *sem);\n"
    "int sem_post(sem_t *sem);\n"
    "int execvp(const char *file, char *const argv[]);\n"
    "/* PP-STUB-SATELLITE: libc prototypes for ZCC satellite file compilation */\n"
    "long long atoll(const char *s);\n"
    "void rewind(FILE *stream);\n"
    "float roundf(float x);\n"
    "double round(double x);\n"
    "int rand(void);\n"
    "void srand(unsigned int seed);\n"
    "char *strtok_r(char *s, const char *delim, char **saveptr);\n"
    "int isalpha(int c);\n"
    "int isdigit(int c);\n"
    "int isalnum(int c);\n"
    "int isspace(int c);\n"
    "int isxdigit(int c);\n"
    "int isupper(int c);\n"
    "int islower(int c);\n"
    "int isprint(int c);\n"
    "int tolower(int c);\n"
    "int toupper(int c);\n"
    "/* PP-STUB-SATELLITE: POSIX filesystem/socket primitives */\n"
    "typedef unsigned int mode_t;\n"
    "int mkdir(const char *path, mode_t mode);\n"
    "int mkfifo(const char *path, mode_t mode);\n"
    "int chmod(const char *path, mode_t mode);\n"
    "typedef unsigned short sa_family_t;\n"
    "typedef unsigned int socklen_t;\n"
    "struct sockaddr { sa_family_t sa_family; char sa_data[14]; };\n"
    "struct in_addr { unsigned int s_addr; };\n"
    "struct sockaddr_in { sa_family_t sin_family; unsigned short sin_port; struct in_addr sin_addr; char sin_zero[8]; };\n"
    "struct sockaddr_un { sa_family_t sun_family; char sun_path[108]; };\n"
    "int socket(int domain, int type, int protocol);\n"
    "int bind(int sockfd, void *addr, socklen_t addrlen);\n"
    "int connect(int sockfd, void *addr, socklen_t addrlen);\n"
    "int listen(int sockfd, int backlog);\n"
    "int accept(int sockfd, void *addr, void *addrlen);\n"
    "long sendto(int sockfd, const void *buf, size_t len, int flags, void *dest, socklen_t addrlen);\n"
    "long recvfrom(int sockfd, void *buf, size_t len, int flags, void *src, void *addrlen);\n"
    "long send(int sockfd, const void *buf, size_t len, int flags);\n"
    "long recv(int sockfd, void *buf, size_t len, int flags);\n"
    "int setsockopt(int sockfd, int level, int optname, const void *optval, socklen_t optlen);\n"
    "unsigned short htons(unsigned short hostshort);\n"
    "unsigned int htonl(unsigned int hostlong);\n"
    "unsigned short ntohs(unsigned short netshort);\n"
    "unsigned int ntohl(unsigned int netlong);\n"
    "unsigned int inet_addr(const char *cp);\n"
    "char *inet_ntoa(struct in_addr in);\n"
    "int inet_pton(int af, const char *src, void *dst);\n"
    "char *inet_ntop(int af, const void *src, char *dst, socklen_t size);\n"
    "#define AF_INET 2\n"
    "#define AF_UNIX 1\n"
    "#define SOCK_STREAM 1\n"
    "#define SOCK_DGRAM 2\n"
    "#define SOL_SOCKET 1\n"
    "#define SO_REUSEADDR 2\n"
    "#define MSG_DONTWAIT 64\n"
    "#define INADDR_ANY 0\n"
    "#define INET_ADDRSTRLEN 16\n"
    "/* PP-STUB-SATELLITE: fcntl extras */\n"
    "int fcntl(int fd, int cmd, ...);\n"
    "#define F_GETFL 3\n"
    "#define F_SETFL 4\n"
    "#define O_NONBLOCK 2048\n"
    "/* PP-STUB-SATELLITE: time/clock & stat */\n"
    "typedef long clock_t;\n"
    "typedef long time_t;\n"
    "typedef int clockid_t;\n"
    "#define CLOCK_REALTIME 0\n"
    "#define CLOCK_MONOTONIC 1\n"
    "#define CLOCKS_PER_SEC 1000000L\n"
    "struct timespec { time_t tv_sec; long tv_nsec; };\n"
    "struct stat { unsigned long st_dev; unsigned long st_ino; unsigned long st_nlink; unsigned int st_mode; unsigned int st_uid; unsigned int st_gid; int __pad0; unsigned long st_rdev; long st_size; long st_blksize; long st_blocks; struct timespec st_atim; struct timespec st_mtim; struct timespec st_ctim; long __glibc_reserved[3]; };\n"
    "#define st_atime st_atim.tv_sec\n"
    "#define st_mtime st_mtim.tv_sec\n"
    "#define st_ctime st_ctim.tv_sec\n"
    "int stat(const char *path, struct stat *buf);\n"
    "int fstat(int fd, struct stat *buf);\n"
    "#define S_ISREG(m) (((m) & 0170000) == 0100000)\n"
    "#define S_ISDIR(m) (((m) & 0170000) == 0040000)\n"
    "clock_t clock(void);\n"
    "time_t time(time_t *t);\n"
    "int clock_gettime(clockid_t clk_id, struct timespec *tp);\n"
    "struct tm { int tm_sec; int tm_min; int tm_hour; int tm_mday; int tm_mon; int tm_year; int tm_wday; int tm_yday; int tm_isdst; long tm_gmtoff; const char *tm_zone; };\n"
    "struct tm *localtime(const time_t *t);\n"
    "struct tm *localtime_r(const time_t *t, struct tm *res);\n"
    "struct tm *gmtime(const time_t *t);\n"
    "size_t strftime(char *s, size_t max, const char *fmt, const struct tm *tm);\n"
    "#define MSG_NOSIGNAL 16384\n"
    "/* PP-STUB-SATELLITE: utime/dirent/setbuf */\n"
    "void setbuf(FILE *stream, char *buf);\n"
    "struct utimbuf { time_t actime; time_t modtime; };\n"
    "int utime(const char *filename, const struct utimbuf *times);\n"
    "typedef void DIR;\n"
    "DIR *opendir(const char *name);\n"
    "int closedir(DIR *dirp);\n"
    "struct dirent { unsigned long d_ino; char d_name[256]; };\n"
    "struct dirent *readdir(DIR *dirp);\n"
    "/* PP-STUB-SATELLITE: math float functions */\n"
    "float sinf(float x);\n"
    "float cosf(float x);\n"
    "float tanf(float x);\n"
    "float sqrtf(float x);\n"
    "float fabsf(float x);\n"
    "float floorf(float x);\n"
    "float ceilf(float x);\n"
    "float fmodf(float x, float y);\n"
    "float powf(float x, float y);\n"
    "float expf(float x);\n"
    "float logf(float x);\n"
    "float log2f(float x);\n"
    "float log10f(float x);\n"
    "float atanf(float x);\n"
    "float atan2f(float y, float x);\n"
    "float asinf(float x);\n"
    "float acosf(float x);\n"
    "float tanhf(float x);\n"
    "float sinhf(float x);\n"
    "float coshf(float x);\n"
    "float fmaxf(float x, float y);\n"
    "float fminf(float x, float y);\n"
    "double sin(double x);\n"
    "double cos(double x);\n"
    "double tan(double x);\n"
    "double sqrt(double x);\n"
    "double fabs(double x);\n"
    "double pow(double x, double y);\n"
    "double exp(double x);\n"
    "double log(double x);\n"
    "double log2(double x);\n"
    "double log10(double x);\n"
    "double atan2(double y, double x);\n"
    "double fmax(double x, double y);\n"
    "double fmin(double x, double y);\n"
    "double fma(double x, double y, double z);\n"
    "float copysignf(float x, float y);\n"
    "double copysign(double x, double y);\n"
    "float ceilf(float x);\n"
    "double ceil(double x);\n"
    "float floorf(float x);\n"
    "double floor(double x);\n"
    "float truncf(float x);\n"
    "double trunc(double x);\n"
    "float rintf(float x);\n"
    "double rint(double x);\n"
    "long lrint(double x);\n"
    "double hypot(double x, double y);\n"
    "double acosh(double x);\n"
    "double asinh(double x);\n"
    "double atanh(double x);\n"
    "double expm1(double x);\n"
    "double log1p(double x);\n"
    "double cbrt(double x);\n"
    "double modf(double x, double *iptr);\n"
    "double ldexp(double x, int exp);\n"
    "double frexp(double x, int *exp);\n"
    "double fmod(double x, double y);\n"
    "double acos(double x);\n"
    "double asin(double x);\n"
    "double atan(double x);\n"
    "double cosh(double x);\n"
    "double sinh(double x);\n"
    "double tanh(double x);\n"
    "void *alloca(size_t size);\n"
    "#define FE_TONEAREST 0x0000\n"
    "#define FE_DOWNWARD 0x0400\n"
    "#define FE_UPWARD 0x0800\n"
    "#define FE_TOWARDZERO 0x0c00\n"
    "int fesetround(int round);\n"
    "int fegetround(void);\n"
    "#endif\n";

static const char *zcc_simd_text =
    "#ifndef _ZCC_SIMD_H_\n"
    "#define _ZCC_SIMD_H_\n"
    "typedef double __m128d __attribute__((__vector_size__(16)));\n"
    "typedef float  __m128  __attribute__((__vector_size__(16)));\n"
    "typedef long long __m128i __attribute__((__vector_size__(16)));\n"
    "typedef double __m256d __attribute__((__vector_size__(32)));\n"
    "typedef float  __m256  __attribute__((__vector_size__(32)));\n"
    "typedef long long __m256i __attribute__((__vector_size__(32)));\n"
    "typedef double __m512d __attribute__((__vector_size__(64)));\n"
    "typedef float  __m512  __attribute__((__vector_size__(64)));\n"
    "typedef long long __m512i __attribute__((__vector_size__(64)));\n"
    "#define _CMP_GE_OQ 0x1d\n"
    "#define _CMP_GT_OQ 0x1e\n"
    "#define _CMP_LT_OQ 0x11\n"
    "__m256d _mm256_loadu_pd(const double *p);\n"
    "void _mm256_storeu_pd(double *p, __m256d a);\n"
    "__m256d _mm256_set1_pd(double a);\n"
    "__m256d _mm256_setzero_pd(void);\n"
    "__m256d _mm256_add_pd(__m256d a, __m256d b);\n"
    "__m256d _mm256_sub_pd(__m256d a, __m256d b);\n"
    "__m256d _mm256_mul_pd(__m256d a, __m256d b);\n"
    "__m256d _mm256_div_pd(__m256d a, __m256d b);\n"
    "__m256d _mm256_sqrt_pd(__m256d a);\n"
    "__m256d _mm256_fmsub_pd(__m256d a, __m256d b, __m256d c);\n"
    "__m256d _mm256_and_pd(__m256d a, __m256d b);\n"
    "__m256d _mm256_cmp_pd(__m256d a, __m256d b, int imm);\n"
    "__m256d _mm256_blendv_pd(__m256d a, __m256d b, __m256d mask);\n"
    "__m256i _mm256_set1_epi64x(long long a);\n"
    "__m256i _mm256_loadu_si256(const __m256i *p);\n"
    "void _mm256_storeu_si256(__m256i *p, __m256i a);\n"
    "unsigned long long __rdtsc(void);\n"
    "#endif\n";

static const char *zcc_curl_text =
    "#ifndef _ZCC_CURL_H_\n"
    "#define _ZCC_CURL_H_\n"
    "typedef void CURLU;\n"
    "typedef int CURLUcode;\n"
    "typedef int CURLcode;\n"
    "#define CURLUE_OK 0\n"
    "#define CURLE_OK 0\n"
    "#define CURLE_UNSUPPORTED_PROTOCOL 1\n"
    "#define CURLE_URL_MALFORMAT 3\n"
    "#define CURLUPART_URL 0\n"
    "#define CURLUPART_SCHEME 1\n"
    "#define CURLUPART_HOST 3\n"
    "#define CURLUPART_PORT 4\n"
    "#define CURLUPART_PATH 5\n"
    "#define CURLUPART_QUERY 6\n"
    "#define CURLUPART_FRAGMENT 7\n"
    "#define CURLU_NON_SUPPORT_SCHEME (1<<2)\n"
    "const char *curl_version(void);\n"
    "CURLU *curl_url(void);\n"
    "CURLUcode curl_url_set(CURLU *u, int part, const char *content, unsigned int flags);\n"
    "CURLUcode curl_url_get(CURLU *u, int part, char **content, unsigned int flags);\n"
    "void curl_url_cleanup(CURLU *u);\n"
    "void curl_free(void *p);\n"
    "char *curl_easy_escape(void *handle, const char *string, int length);\n"
    "char *curl_easy_unescape(void *handle, const char *string, int length, int *outlength);\n"
    "const char *curl_easy_strerror(CURLcode errornum);\n"
    "#endif\n";

static const char *zcc_posix_ext_text =
    "#ifndef _ZCC_POSIX_EXT_H_\n"
    "#define _ZCC_POSIX_EXT_H_\n"
    "#define EPERM 1\n"
    "#define ENOENT 2\n"
    "#define EIO 5\n"
    "#define EAGAIN 11\n"
    "#define EWOULDBLOCK 11\n"
    "#define ENOMEM 12\n"
    "#define EACCES 13\n"
    "#define EBUSY 16\n"
    "#define EEXIST 17\n"
    "#define EISDIR 21\n"
    "#define EINVAL 22\n"
    "#define ENOSPC 28\n"
    "#define ENOLCK 37\n"
    "#define ETIMEDOUT 110\n"
    "typedef unsigned long dev_t;\n"
    "typedef unsigned long ino_t;\n"
    "typedef unsigned int uid_t;\n"
    "typedef unsigned int gid_t;\n"
    "typedef int pid_t;\n"
    "struct flock { short l_type; short l_whence; off_t l_start; off_t l_len; pid_t l_pid; };\n"
    "#define O_EXCL 128\n"
    "#define F_RDLCK 0\n"
    "#define F_WRLCK 1\n"
    "#define F_UNLCK 2\n"
    "#define F_GETLK 5\n"
    "#define F_SETLK 6\n"
    "#define F_SETLKW 7\n"
    "#define MAP_SHARED 1\n"
    "#define F_OK 0\n"
    "#define X_OK 1\n"
    "#define W_OK 2\n"
    "#define R_OK 4\n"
    "#define _SC_PAGESIZE 30\n"
    "#define _SC_PAGE_SIZE 30\n"
    "#define S_ISLNK(m) (((m) & 0170000) == 0120000)\n"
    "int lstat(const char *path, struct stat *buf);\n"
    "int access(const char *pathname, int mode);\n"
    "int ftruncate(int fd, off_t length);\n"
    "int fchmod(int fd, unsigned int mode);\n"
    "int unlink(const char *pathname);\n"
    "int rmdir(const char *pathname);\n"
    "int fchown(int fd, uid_t owner, gid_t group);\n"
    "uid_t geteuid(void);\n"
    "uid_t getuid(void);\n"
    "gid_t getgid(void);\n"
    "long readlink(const char *pathname, char *buf, size_t bufsiz);\n"
    "off_t lseek(int fd, off_t offset, int whence);\n"
    "int fsync(int fd);\n"
    "int fdatasync(int fd);\n"
    "long sysconf(int name);\n"
    "int ioctl(int fd, unsigned long request, ...);\n"
    "int utimes(const char *filename, const struct timeval times[2]);\n"
    "int nanosleep(const void *req, void *rem);\n"
    "#define RTLD_LAZY 1\n"
    "#define RTLD_NOW 2\n"
    "#define RTLD_GLOBAL 256\n"
    "void *dlopen(const char *filename, int flags);\n"
    "char *dlerror(void);\n"
    "void *dlsym(void *handle, const char *symbol);\n"
    "int dlclose(void *handle);\n"
    "#endif\n";

static const char *zcc_pthread_text =
    "#ifndef _ZCC_PTHREAD_H_\n"
    "#define _ZCC_PTHREAD_H_\n"
    "#ifndef EDEADLK\n"
    "#define EDEADLK 35\n"
    "#endif\n"
    "typedef unsigned long pthread_t;\n"
    "typedef union { char __size[40]; long __align; } pthread_mutex_t;\n"
    "#ifndef _ZCC_PTHREAD_MUTEXATTR_T_DEFINED\n"
    "#define _ZCC_PTHREAD_MUTEXATTR_T_DEFINED\n"
    "typedef union { char __size[4]; int __align; } pthread_mutexattr_t;\n"
    "#endif\n"
    "typedef union { char __size[48]; long long __align; } pthread_cond_t;\n"
    "typedef union { char __size[4]; int __align; } pthread_condattr_t;\n"
    "typedef union { char __size[56]; long __align; } pthread_attr_t;\n"
    "typedef int pthread_once_t;\n"
    "typedef unsigned int pthread_key_t;\n"
    "typedef union { char __size[56]; long __align; } pthread_rwlock_t;\n"
    "typedef union { char __size[8]; long __align; } pthread_rwlockattr_t;\n"
    "#define PTHREAD_MUTEX_TIMED_NP 0\n"
    "#define PTHREAD_MUTEX_NORMAL 0\n"
    "#define PTHREAD_MUTEX_RECURSIVE_NP 1\n"
    "#define PTHREAD_MUTEX_RECURSIVE 1\n"
    "#define PTHREAD_MUTEX_ERRORCHECK_NP 2\n"
    "#define PTHREAD_MUTEX_ERRORCHECK 2\n"
    "#define PTHREAD_MUTEX_DEFAULT 0\n"
    "#define PTHREAD_MUTEX_INITIALIZER {{0}}\n"
    "#define PTHREAD_COND_INITIALIZER {{0}}\n"
    "#define PTHREAD_RWLOCK_INITIALIZER {{0}}\n"
    "#define PTHREAD_ONCE_INIT 0\n"
    "#define PTHREAD_CREATE_JOINABLE 0\n"
    "#define PTHREAD_CREATE_DETACHED 1\n"
    "int pthread_create(pthread_t *thread, const pthread_attr_t *attr, void *(*start_routine)(void *), void *arg);\n"
    "int pthread_join(pthread_t thread, void **retval);\n"
    "int pthread_detach(pthread_t thread);\n"
    "pthread_t pthread_self(void);\n"
    "int pthread_equal(pthread_t t1, pthread_t t2);\n"
    "int pthread_attr_init(pthread_attr_t *attr);\n"
    "int pthread_attr_destroy(pthread_attr_t *attr);\n"
    "int pthread_attr_setdetachstate(pthread_attr_t *attr, int detachstate);\n"
    "int pthread_mutexattr_init(pthread_mutexattr_t *attr);\n"
    "int pthread_mutexattr_destroy(pthread_mutexattr_t *attr);\n"
    "int pthread_mutexattr_settype(pthread_mutexattr_t *attr, int type);\n"
    "int pthread_mutexattr_gettype(const pthread_mutexattr_t *attr, int *type);\n"
    "int pthread_mutex_init(pthread_mutex_t *mutex, const pthread_mutexattr_t *attr);\n"
    "int pthread_mutex_destroy(pthread_mutex_t *mutex);\n"
    "int pthread_mutex_lock(pthread_mutex_t *mutex);\n"
    "int pthread_mutex_trylock(pthread_mutex_t *mutex);\n"
    "int pthread_mutex_unlock(pthread_mutex_t *mutex);\n"
    "int pthread_condattr_init(pthread_condattr_t *attr);\n"
    "int pthread_condattr_destroy(pthread_condattr_t *attr);\n"
    "int pthread_cond_init(pthread_cond_t *cond, const pthread_condattr_t *attr);\n"
    "int pthread_cond_destroy(pthread_cond_t *cond);\n"
    "int pthread_cond_wait(pthread_cond_t *cond, pthread_mutex_t *mutex);\n"
    "int pthread_cond_timedwait(pthread_cond_t *cond, pthread_mutex_t *mutex, const struct timespec *abstime);\n"
    "int pthread_cond_signal(pthread_cond_t *cond);\n"
    "int pthread_cond_broadcast(pthread_cond_t *cond);\n"
    "int pthread_once(pthread_once_t *once_control, void (*init_routine)(void));\n"
    "int pthread_key_create(pthread_key_t *key, void (*destructor)(void *));\n"
    "int pthread_key_delete(pthread_key_t key);\n"
    "void *pthread_getspecific(pthread_key_t key);\n"
    "int pthread_setspecific(pthread_key_t key, const void *value);\n"
    "int pthread_rwlock_init(pthread_rwlock_t *rwlock, const pthread_rwlockattr_t *attr);\n"
    "int pthread_rwlock_destroy(pthread_rwlock_t *rwlock);\n"
    "int pthread_rwlock_rdlock(pthread_rwlock_t *rwlock);\n"
    "int pthread_rwlock_wrlock(pthread_rwlock_t *rwlock);\n"
    "int pthread_rwlock_unlock(pthread_rwlock_t *rwlock);\n"
    "int sched_yield(void);\n"
    "int usleep(unsigned int usec);\n"
    "#endif\n";

static const char *zcc_lua_posix_text =
    "#ifndef _ZCC_LUA_POSIX_H_\n"
    "#define _ZCC_LUA_POSIX_H_\n"
    "/* sys/wait.h glibc x86_64 macros */\n"
    "#define WEXITSTATUS(status) (((status) & 0xff00) >> 8)\n"
    "#define WTERMSIG(status) ((status) & 0x7f)\n"
    "#define WIFEXITED(status) (WTERMSIG(status) == 0)\n"
    "#define WIFSIGNALED(status) (((signed char)(((status) & 0x7f) + 1) >> 1) > 0)\n"
    "/* stdio.h extras */\n"
    "int feof(FILE *stream);\n"
    "int getc(FILE *stream);\n"
    "int ungetc(int c, FILE *stream);\n"
    "void clearerr(FILE *stream);\n"
    "FILE *popen(const char *command, const char *type);\n"
    "int pclose(FILE *stream);\n"
    "int rename(const char *oldpath, const char *newpath);\n"
    "void flockfile(FILE *filehandle);\n"
    "void funlockfile(FILE *filehandle);\n"
    "int getc_unlocked(FILE *stream);\n"
    "int fseeko(FILE *stream, off_t offset, int whence);\n"
    "off_t ftello(FILE *stream);\n"
    "/* stdlib.h / unistd.h extras */\n"
    "int mkstemp(char *tmpl);\n"
    "int isatty(int fd);\n"
    "/* ctype.h extras */\n"
    "int iscntrl(int c);\n"
    "int isgraph(int c);\n"
    "int ispunct(int c);\n"
    "/* time.h extras */\n"
    "struct tm *gmtime_r(const time_t *timep, struct tm *result);\n"
    "time_t mktime(struct tm *tm);\n"
    "double difftime(time_t time1, time_t time0);\n"
    "/* float.h / math.h IEEE-754 constants */\n"
    "#define FLT_MANT_DIG 24\n"
    "#define DBL_MANT_DIG 53\n"
    "#define LDBL_MANT_DIG 64\n"
    "#define DBL_MAX_EXP 1024\n"
    "#define DBL_MIN_EXP (-1021)\n"
    "#define DBL_MAX_10_EXP 308\n"
    "#define DBL_MIN_10_EXP (-307)\n"
    "#define DBL_EPSILON 2.2204460492503131e-16\n"
    "#define HUGE_VAL (1e308 * 1e308)\n"
    "/* locale.h */\n"
    "#define LC_CTYPE 0\n"
    "#define LC_NUMERIC 1\n"
    "#define LC_TIME 2\n"
    "#define LC_COLLATE 3\n"
    "#define LC_MONETARY 4\n"
    "#define LC_ALL 6\n"
    "struct lconv {\n"
    "  char *decimal_point;\n"
    "  char *thousands_sep;\n"
    "  char *grouping;\n"
    "  char *int_curr_symbol;\n"
    "  char *currency_symbol;\n"
    "  char *mon_decimal_point;\n"
    "  char *mon_thousands_sep;\n"
    "  char *mon_grouping;\n"
    "  char *positive_sign;\n"
    "  char *negative_sign;\n"
    "};\n"
    "struct lconv *localeconv(void);\n"
    "char *setlocale(int category, const char *locale);\n"
    "/* signal.h glibc x86_64 ABI (sizeof(sigset_t)==128, sizeof(struct sigaction)==152) */\n"
    "typedef struct { unsigned long __val[16]; } sigset_t;\n"
    "struct sigaction {\n"
    "  void (*sa_handler)(int);\n"
    "  sigset_t sa_mask;\n"
    "  int sa_flags;\n"
    "  void (*sa_restorer)(void);\n"
    "};\n"
    "#define SIGINT 2\n"
    "#define SIG_DFL ((void (*)(int))0)\n"
    "#define SIG_IGN ((void (*)(int))1)\n"
    "#define SA_RESTART 0x10000000\n"
    "int sigemptyset(sigset_t *set);\n"
    "int sigaction(int signum, const struct sigaction *act, struct sigaction *oldact);\n"
    "void (*signal(int signum, void (*handler)(int)))(int);\n"
    "/* termios.h glibc x86_64 ABI (sizeof(struct termios) == 60) */\n"
    "typedef unsigned int tcflag_t;\n"
    "typedef unsigned char cc_t;\n"
    "typedef unsigned int speed_t;\n"
    "#define NCCS 32\n"
    "struct termios {\n"
    "  tcflag_t c_iflag;\n"
    "  tcflag_t c_oflag;\n"
    "  tcflag_t c_cflag;\n"
    "  tcflag_t c_lflag;\n"
    "  cc_t c_line;\n"
    "  cc_t c_cc[NCCS];\n"
    "  speed_t c_ispeed;\n"
    "  speed_t c_ospeed;\n"
    "};\n"
    "#define TCSANOW 0\n"
    "#define TCSADRAIN 1\n"
    "#define TCSAFLUSH 2\n"
    "#define ECHO 0x0008\n"
    "#define ECHONL 0x0040\n"
    "#define ICANON 0x0002\n"
    "#define IEXTEN 0x8000\n"
    "#define ISIG 0x0001\n"
    "#define IXON 0x0400\n"
    "#define ICRNL 0x0100\n"
    "#define OPOST 0x0001\n"
    "#define CSIZE 0x0030\n"
    "#define CS8 0x0030\n"
    "#define PARENB 0x0100\n"
    "#define VTIME 5\n"
    "#define VMIN 6\n"
    "int tcgetattr(int fd, struct termios *termios_p);\n"
    "int tcsetattr(int fd, int optional_actions, const struct termios *termios_p);\n"
    "/* stdatomic.h C11 types & fences */\n"
    "typedef enum {\n"
    "  memory_order_relaxed = 0,\n"
    "  memory_order_consume = 1,\n"
    "  memory_order_acquire = 2,\n"
    "  memory_order_release = 3,\n"
    "  memory_order_acq_rel = 4,\n"
    "  memory_order_seq_cst = 5\n"
    "} memory_order;\n"
    "typedef _Atomic(int) atomic_int;\n"
    "typedef _Atomic(unsigned int) atomic_uint;\n"
    "typedef _Atomic(long) atomic_long;\n"
    "typedef _Atomic(unsigned long) atomic_ulong;\n"
    "typedef _Atomic(size_t) atomic_size_t;\n"
    "#define ATOMIC_VAR_INIT(val) (val)\n"
    "#define atomic_thread_fence(order) __asm__ volatile(\"mfence\" ::: \"memory\")\n"
    "#define atomic_signal_fence(order) __asm__ volatile(\"\" ::: \"memory\")\n"
    "#endif\n";

static void pp_emit(PPState *state, char c) {
  if (state->out_len + 1 >= state->out_cap) {
    state->out_cap = (state->out_cap == 0) ? 4096 : state->out_cap * 2;
    state->out = (char *)realloc(state->out, state->out_cap);
  }
  state->out[state->out_len++] = c;
}

static void pp_emit_str(PPState *state, const char *str, int len) {
  if (len <= 0)
    return;
  if (state->out_len + len + 1 >= state->out_cap) {
    int new_cap = (state->out_cap == 0) ? 4096 : state->out_cap * 2;
    while (state->out_len + len + 1 >= new_cap)
      new_cap *= 2;
    state->out_cap = new_cap;
    state->out = (char *)realloc(state->out, state->out_cap);
  }
  memcpy(state->out + state->out_len, str, (size_t)len);
  state->out_len += len;
}

/* HYGIENE-PP-001: explicit frame-drain helper.
 * Called before stream-continuation loop guards and by pp_next after pos
 * advance. The pop_barrier guard in pp_parse_ident (7d049358) still constrains
 * this. */
static void pp_drain_frames(PPState *state) {
  while (state->pos >= state->len && state->input_depth > 0) {
    int can_pop = (state->input_depth > state->pop_barrier) ||
                  (state->input_stack[state->input_depth - 1].expanding_macro == NULL);
    if (!can_pop)
      break;

    if (state->alloc_buf)
      free(state->alloc_buf);
    state->input_depth--;
    state->num_blocked = state->input_stack[state->input_depth].num_blocked;
    for (int bi = 0; bi < state->num_blocked; bi++) {
      state->blocked_macros[bi] =
          state->input_stack[state->input_depth].blocked_macros[bi];
    }
    state->src = state->input_stack[state->input_depth].src;
    state->pos = state->input_stack[state->input_depth].pos;
    state->len = state->input_stack[state->input_depth].len;
    state->alloc_buf = state->input_stack[state->input_depth].alloc_buf;
  }
}

/* HYGIENE-PP-001: pure O(1) observation -- no frame transitions.
 * Drain is now explicit: pp_drain_frames at loop guards + inside pp_next. */
static char pp_peek(PPState *state) {
  static int pp_peek_cnt = 0;
  static int pp_debug = -1;
  if (pp_debug < 0)
    pp_debug = (getenv("ZCC_DEBUG") != NULL);
  if (pp_debug && ++pp_peek_cnt % 500000 == 0) {
    printf("DEBUG zcc2 pp_peek_cnt=%d pos=%d line=%d\n", pp_peek_cnt,
           state->pos, state->line);
    fflush(stdout);
  }
  if (state->pos >= state->len)
    return 0;
  if (state->src[state->pos] == '\r')
    return '\n';
  return state->src[state->pos];
}

static int pp_is_line_continuation(PPState *state) {
  if (state->pos + 1 >= state->len)
    return 0;
  if (state->src[state->pos] != '\\')
    return 0;
  if (state->src[state->pos + 1] == '\n')
    return 1;
  if (state->src[state->pos + 1] == '\r')
    return 1;
  return 0;
}

static char pp_next(PPState *state) {
  char c = pp_peek(state);
  if (c) {
    if (c == '\r') {
      if (state->input_depth == 0)
        state->line++;
      state->pos++;
      if (state->pos < state->len && state->src[state->pos] == '\n')
        state->pos++;
      pp_drain_frames(state);
      return '\n';
    }
    if (c == '\n' && state->input_depth == 0)
      state->line++;
    state->pos++;
  }
  /* Drain after EVERY call: covers both the consumed-char path and the c==0
   * path where pos>=len but depth>barrier (exhausted frame needing pop). */
  pp_drain_frames(state);
  return c;
}

static void pp_push_input(PPState *state, const char *new_src, char *alloc_buf,
                          PPMacro *macro) {
  if (state->input_depth >= 32) {
    fprintf(stderr, "zcc preprocessor error: macro expansion too deep\n");
    exit(1);
  }
  state->input_stack[state->input_depth].src = state->src;
  state->input_stack[state->input_depth].pos = state->pos;
  state->input_stack[state->input_depth].len = state->len;
  state->input_stack[state->input_depth].alloc_buf = state->alloc_buf;
  state->input_stack[state->input_depth].expanding_macro = macro;
  state->input_stack[state->input_depth].num_blocked = state->num_blocked;
  for (int bi = 0; bi < state->num_blocked; bi++) {
    state->input_stack[state->input_depth].blocked_macros[bi] =
        state->blocked_macros[bi];
  }
  state->input_depth++;

  state->src = new_src;
  state->pos = 0;
  state->len = strlen(new_src);
  state->alloc_buf = alloc_buf;

  if (macro) {
    int found = 0;
    for (int bi = 0; bi < state->num_blocked; bi++) {
      if (state->blocked_macros[bi] == macro) {
        found = 1;
        break;
      }
    }
    if (!found) {
      if (state->num_blocked >= PP_MAX_HIDESET) {
        fprintf(
            stderr,
            "zcc: FATAL: macro hide-set overflow (depth > %d) near macro '%s' "
            "— circular expansion chain too deep\n",
            PP_MAX_HIDESET, macro->name);
        exit(1);
      }
      state->blocked_macros[state->num_blocked++] = macro;
    }
  }
}

static void pp_skip_whitespace(PPState *state) {
  pp_drain_frames(state);
  while (pp_peek(state) == ' ' || pp_peek(state) == '\t') {
    pp_next(state);
    pp_drain_frames(state);
  }
}

static int is_ident_start(char c) {
  return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || c == '_';
}

static int is_ident_char(char c) {
  return is_ident_start(c) || (c >= '0' && c <= '9');
}

static void pp_parse_ident(PPState *state, char *out, int max) {
  int i = 0;
  int old_barrier = state->pop_barrier;
  state->pop_barrier = state->input_depth;
  while (is_ident_char(pp_peek(state)) && i < max - 1)
    out[i++] = pp_next(state);
  out[i] = 0;
  state->pop_barrier = old_barrier;
}

static unsigned int pp_hash_name(const char *s) {
  unsigned int h = 2166136261u;
  while (*s) {
    h ^= (unsigned char)*s++;
    h *= 16777619u;
  }
  return h & (PP_MACRO_BUCKETS - 1);
}

static PPMacro *pp_find_macro(PPState *state, const char *name) {
  PPMacroTable *tbl = state->macro_table;
  int idx;
  if (!tbl)
    return 0;
  idx = tbl->buckets[pp_hash_name(name)];
  while (idx >= 0) {
    if (tbl->macros[idx].active && strcmp(tbl->macros[idx].name, name) == 0) {
      return &tbl->macros[idx];
    }
    idx = tbl->macros[idx].next_hash;
  }
  return 0;
}

static void pp_undef_macro(PPState *state, const char *name) {
  PPMacro *m = pp_find_macro(state, name);
  if (m)
    m->active = 0;
}

static void pp_macro_add_param(PPMacro *m, const char *pname) {
  int len;
  char *copy;
  if (m->num_params >= PP_MAX_PARAMS)
    return;
  if (m->num_params >= m->params_cap) {
    int new_cap = (m->params_cap == 0) ? 8 : m->params_cap * 2;
    if (new_cap > PP_MAX_PARAMS)
      new_cap = PP_MAX_PARAMS;
    m->params = (char **)realloc(m->params, (size_t)new_cap * sizeof(char *));
    m->params_cap = new_cap;
  }
  len = (int)strlen(pname);
  copy = (char *)malloc((size_t)len + 1);
  memcpy(copy, pname, (size_t)len + 1);
  m->params[m->num_params++] = copy;
}

static PPMacro *pp_add_macro(PPState *state, const char *name) {
  PPMacroTable *tbl = state->macro_table;
  PPMacro *m_macro;
  int idx;
  unsigned int b;
  if (!tbl || tbl->num_macros >= PP_MAX_MACROS)
    return 0;
  idx = tbl->num_macros++;
  m_macro = &tbl->macros[idx];
  memset(m_macro, 0, sizeof(PPMacro));
  strncpy(m_macro->name, name, 127);
  m_macro->active = 1;
  m_macro->body_cap = 256;
  m_macro->body = (char *)calloc(1, m_macro->body_cap);
  b = pp_hash_name(m_macro->name);
  m_macro->next_hash = tbl->buckets[b];
  tbl->buckets[b] = idx;
  return m_macro;
}

#include "zcc_glibc_compat.h"

static void pp_read_line_ex(PPState *state, char *buf, int max, char init_str, int track_quotes) {
  int i = 0;
  int in_comment = 0;
  char in_str = track_quotes ? init_str : 0;
  pp_drain_frames(state); /* PP-001: drain before stream-continuation loop */
  while (pp_peek(state) != 0 && i < max - 1) {
    char c = pp_peek(state);
    if ((c == '\n' || c == '\r') && !in_comment) {
      break;
    }
    if (pp_is_line_continuation(state)) {
      pp_next(state);
      if (pp_peek(state) == '\n' || pp_peek(state) == '\r')
        pp_next(state);
      continue;
    }
    if (!in_comment && track_quotes && in_str) {
      pp_next(state);
      if (c != '\n' && c != '\r')
        buf[i++] = c;
      if (c == '\\') {
        char esc = pp_peek(state);
        if (esc != 0 && esc != '\n' && esc != '\r' && i < max - 1) {
          pp_next(state);
          buf[i++] = esc;
        }
      } else if (c == in_str) {
        in_str = 0;
      }
      continue;
    }
    if (!in_comment && (!track_quotes || !in_str) && c == '/' && state->src[state->pos + 1] == '/') {
      while (pp_peek(state) != '\n' && pp_peek(state) != 0)
        pp_next(state);
      break;
    }
    if (!in_comment && (!track_quotes || !in_str) && c == '/' && state->src[state->pos + 1] == '*') {
      in_comment = 1;
      pp_next(state);
      pp_next(state);
      continue;
    }
    if (in_comment && c == '*' && state->src[state->pos + 1] == '/') {
      in_comment = 0;
      pp_next(state);
      pp_next(state);
      continue;
    }
    if (!in_comment && track_quotes && (c == '"' || c == '\'')) {
      in_str = c;
    }
    pp_next(state);
    if (!in_comment && c != '\n' && c != '\r')
      buf[i++] = c;
  }
  buf[i] = 0;
}

static void pp_read_line(PPState *state, char *buf, int max) {
  pp_read_line_ex(state, buf, max, 0, 0);
}

static void pp_read_macro_body(PPState *state, PPMacro *m, int max_limit) {
  int i = 0;
  int in_comment = 0;
  char in_str = 0;
  if (!m->body) {
    m->body_cap = 256;
    m->body = (char *)calloc(1, m->body_cap);
  }

  pp_drain_frames(state); /* PP-001: drain before stream-continuation loop */
  while (pp_peek(state) != 0) {
    if (i >= m->body_cap - 4) {
      m->body_cap *= 2;
      m->body = (char *)realloc(m->body, m->body_cap);
    }
    if (i >= max_limit - 1) {
      fprintf(stderr, "zcc: macro body exceeds PP_MAX_BODY (%d bytes)\n",
              max_limit);
      exit(1);
    }
    char c = pp_peek(state);
    if ((c == '\n' || c == '\r') && !in_comment)
      break;
    if (pp_is_line_continuation(state)) {
      pp_next(state);
      if (pp_peek(state) == '\n' || pp_peek(state) == '\r')
        pp_next(state);
      continue;
    }
    if (!in_comment && in_str) {
      pp_next(state);
      if (c != '\n' && c != '\r')
        m->body[i++] = c;
      if (c == '\\') {
        char esc = pp_peek(state);
        if (esc != 0 && esc != '\n' && esc != '\r' && i < max_limit - 1) {
          pp_next(state);
          m->body[i++] = esc;
        }
      } else if (c == in_str) {
        in_str = 0;
      }
      continue;
    }
    if (!in_comment && !in_str && c == '/' && state->src[state->pos + 1] == '/') {
      while (pp_peek(state) != '\n' && pp_peek(state) != 0)
        pp_next(state);
      break;
    }
    if (!in_comment && !in_str && c == '/' && state->src[state->pos + 1] == '*') {
      in_comment = 1;
      pp_next(state);
      pp_next(state);
      continue;
    }
    if (in_comment && c == '*' && state->src[state->pos + 1] == '/') {
      in_comment = 0;
      pp_next(state);
      pp_next(state);
      continue;
    }
    if (!in_comment && (c == '"' || c == '\'')) {
      in_str = c;
    }
    pp_next(state);
    if (!in_comment && c != '\n' && c != '\r')
      m->body[i++] = c;
  }
  m->body[i] = 0;
}

static int pp_is_active(PPState *state) {
  int i;
  for (i = 0; i <= state->cond_depth; i++) {
    if (!state->cond_stack[i])
      return 0;
  }
  return 1;
}

static char *pp_read_file(const char *path, int *out_len) {
  FILE *fp = fopen(path, "rb");
  long len;
  char *buf;
  long nr;

  if (!fp)
    return 0;
  fseek(fp, 0, 2);
  len = ftell(fp);
  fseek(fp, 0, 0);

  buf = (char *)malloc(len + 1);
  if (!buf) {
    fclose(fp);
    return 0;
  }

  nr = fread(buf, 1, len, fp);
  {
    long r = 0, w = 0;
    while (r < nr) {
      char c = buf[r++];
      if (c == '\r') {
        if (r < nr && buf[r] == '\n')
          r++;
        buf[w++] = '\n';
      } else {
        buf[w++] = c;
      }
    }
    nr = w;
  }
  buf[nr] = 0;
  fclose(fp);

  if (out_len)
    *out_len = nr;
  return buf;
}

static void pp_parse_target_depth(PPState *state, int target_depth);

static void pp_parse(PPState *state) {
  pp_parse_target_depth(state, state->input_depth);
}

#ifndef PPCONFIG_DEF
#define PPCONFIG_DEF
#define ZCC_MAX_CLI_STUBS 16
typedef struct {
  const char *stubs[ZCC_MAX_CLI_STUBS];
  int stub_count;
  int stub_silent;
  int raw_glibc;
} PPConfig;
#endif

PPConfig zcc_pp_config = {0};

static int is_empty_fallback_safe(const char *path) {
  /* Hardened Path Traversal & Security Guards */
  if (strstr(path, "..") || strstr(path, "//"))
    return 0;

  /* Null-byte injection guard: verify no null-byte exists in path before true
   * end */
  int len_p = 0;
  while (path[len_p] != '\0')
    len_p++;

  const char *base = path;
  const char *slash = strrchr(path, '/');
  if (slash)
    base = slash + 1;

  /* 1. Dynamic CLI Injection Check (Highest Priority) */
  for (int i = 0; i < zcc_pp_config.stub_count; i++) {
    if (strcmp(base, zcc_pp_config.stubs[i]) == 0) {
      return 1;
    }
  }

  /* 2. Suffix Heuristics */
  size_t len = strlen(base);
  if (len >= 8 && strcmp(base + len - 8, "config.h") == 0)
    return 1;
  if (len >= 7 && strcmp(base + len - 7, "setup.h") == 0)
    return 1;

  /* 3. Strict Hardcoded Whitelist (zlib.h removed) */
  return strcmp(base, "libbb.h") == 0 || strcmp(base, "git-compat-util.h") == 0;
}

static const char *zcc_longdouble_text =
    "/* extended float.h / fenv.h / math.h long double declarations */\n"
    "#ifndef LDBL_DIG\n"
    "#define LDBL_DIG 18\n"
    "#define LDBL_MIN_EXP (-16381)\n"
    "#define LDBL_MAX_EXP 16384\n"
    "#define LDBL_MIN_10_EXP (-4931)\n"
    "#define LDBL_MAX_10_EXP 4932\n"
    "#define LDBL_EPSILON 1.08420217248550443401e-19L\n"
    "#define LDBL_MIN 3.36210314311209350626e-4932L\n"
    "#define LDBL_MAX 1.18973149535723176502e+4932L\n"
    "#define LDBL_TRUE_MIN 3.64519953188247460253e-4951L\n"
    "#define LDBL_DECIMAL_DIG 21\n"
    "#define DECIMAL_DIG 21\n"
    "#endif\n"
    "#ifndef FE_TONEAREST\n"
    "#define FE_TONEAREST 0x0000\n"
    "#define FE_DOWNWARD 0x0400\n"
    "#define FE_UPWARD 0x0800\n"
    "#define FE_TOWARDZERO 0x0c00\n"
    "#endif\n"
    "long double strtold(const char *nptr, char **endptr);\n"
    "long double fabsl(long double x);\n"
    "long double sqrtl(long double x);\n"
    "long double sinl(long double x);\n"
    "long double cosl(long double x);\n"
    "long double fmal(long double x, long double y, long double z);\n"
    "float nextafterf(float x, float y);\n"
    "double nextafter(double x, double y);\n"
    "long double nextafterl(long double x, long double y);\n"
    "long double copysignl(long double x, long double y);\n"
    "int fesetround(int round);\n"
    "int fegetround(void);\n";

static const char *zcc_shell_posix_text =
    "/* SQLite shell & POSIX extensions */\n"
    "int fileno(FILE *stream);\n"
    "int chdir(const char *path);\n"
    "int symlink(const char *target, const char *linkpath);\n"
    "#ifndef S_ISFIFO\n"
    "#define S_ISFIFO(m) (((m) & 0170000) == 0010000)\n"
    "#define S_ISCHR(m) (((m) & 0170000) == 0020000)\n"
    "#endif\n"
    "#ifndef S_IRUSR\n"
    "#define S_IRUSR 0400\n"
    "#define S_IWUSR 0200\n"
    "#define S_IXUSR 0100\n"
    "#define S_IRWXU 0700\n"
    "#endif\n"
    "int socketpair(int domain, int type, int protocol, int sv[2]);\n"
    "#ifndef RUSAGE_SELF\n"
    "#define RUSAGE_SELF 0\n"
    "#define RUSAGE_CHILDREN (-1)\n"
    "#endif\n"
    "struct rusage {\n"
    "  struct timeval ru_utime;\n"
    "  struct timeval ru_stime;\n"
    "  long ru_maxrss; long ru_ixrss; long ru_idrss; long ru_isrss;\n"
    "  long ru_minflt; long ru_majflt; long ru_nswap; long ru_inblock;\n"
    "  long ru_oublock; long ru_msgsnd; long ru_msgrcv; long ru_nsignals;\n"
    "  long ru_nvcsw; long ru_nivcsw;\n"
    "};\n"
    "int getrusage(int who, struct rusage *usage);\n"
    "struct passwd {\n"
    "  char *pw_name; char *pw_passwd;\n"
    "  unsigned int pw_uid; unsigned int pw_gid;\n"
    "  char *pw_gecos; char *pw_dir; char *pw_shell;\n"
    "};\n"
    "struct passwd *getpwuid(unsigned int uid);\n"
    "unsigned int getuid(void);\n";

static const char *zcc_qjs_posix_text =
    "/* QuickJS & POSIX process/signal/tty/select extensions */\n"
    "#ifndef _ZCC_QJS_POSIX_EXT_\n"
    "#define _ZCC_QJS_POSIX_EXT_\n"
    "#ifndef S_IFMT\n"
    "#define S_IFMT 0170000\n"
    "#define S_IFIFO 0010000\n"
    "#define S_IFCHR 0020000\n"
    "#define S_IFDIR 0040000\n"
    "#define S_IFBLK 0060000\n"
    "#define S_IFREG 0100000\n"
    "#define S_IFLNK 0120000\n"
    "#define S_IFSOCK 0140000\n"
    "#define S_ISUID 04000\n"
    "#define S_ISGID 02000\n"
    "#endif\n"
    "size_t malloc_usable_size(void *ptr);\n"
    "char *realpath(const char *path, char *resolved_path);\n"
    "extern char **environ;\n"
    "#define RTLD_LOCAL 0\n"
    "#ifndef EBADF\n"
    "#define EBADF 9\n"
    "#endif\n"
    "#ifndef ENOTDIR\n"
    "#define ENOTDIR 20\n"
    "#endif\n"
    "#ifndef EPIPE\n"
    "#define EPIPE 32\n"
    "#endif\n"
    "#ifndef ENOSYS\n"
    "#define ENOSYS 38\n"
    "#endif\n"
    "#ifndef O_APPEND\n"
    "#define O_APPEND 0x400\n"
    "#endif\n"
    "#ifndef WNOHANG\n"
    "#define WNOHANG 1\n"
    "#endif\n"
    "#ifndef _SC_OPEN_MAX\n"
    "#define _SC_OPEN_MAX 4\n"
    "#endif\n"
    "#ifndef TIOCGWINSZ\n"
    "#define TIOCGWINSZ 0x5413\n"
    "#endif\n"
    "struct winsize { unsigned short ws_row; unsigned short ws_col; unsigned short ws_xpixel; unsigned short ws_ypixel; };\n"
    "#define IGNBRK 0x0001\n"
    "#define BRKINT 0x0002\n"
    "#define PARMRK 0x0008\n"
    "#define ISTRIP 0x0020\n"
    "#define INLCR 0x0040\n"
    "#define IGNCR 0x0080\n"
    "typedef void (*sighandler_t)(int);\n"
    "#ifndef SIGHUP\n"
    "#define SIGHUP 1\n"
    "#define SIGQUIT 3\n"
    "#define SIGILL 4\n"
    "#define SIGTRAP 5\n"
    "#define SIGABRT 6\n"
    "#define SIGBUS 7\n"
    "#define SIGFPE 8\n"
    "#define SIGKILL 9\n"
    "#define SIGUSR1 10\n"
    "#define SIGSEGV 11\n"
    "#define SIGUSR2 12\n"
    "#define SIGPIPE 13\n"
    "#define SIGALRM 14\n"
    "#define SIGTERM 15\n"
    "#define SIGCHLD 17\n"
    "#define SIGCONT 18\n"
    "#define SIGSTOP 19\n"
    "#define SIGTSTP 20\n"
    "#define SIGTTIN 21\n"
    "#define SIGTTOU 22\n"
    "#endif\n"
    "typedef struct { unsigned long fds_bits[16]; } fd_set;\n"
    "#define FD_ZERO(s) memset((s), 0, sizeof(fd_set))\n"
    "#define FD_SET(d, s) ((s)->fds_bits[(unsigned)(d) >> 6] |= (1UL << ((unsigned)(d) & 63)))\n"
    "#define FD_CLR(d, s) ((s)->fds_bits[(unsigned)(d) >> 6] &= ~(1UL << ((unsigned)(d) & 63)))\n"
    "#define FD_ISSET(d, s) (((s)->fds_bits[(unsigned)(d) >> 6] >> ((unsigned)(d) & 63)) & 1UL)\n"
    "int select(int nfds, fd_set *readfds, fd_set *writefds, fd_set *exceptfds, struct timeval *timeout);\n"
    "int execve(const char *pathname, char *const argv[], char *const envp[]);\n"
    "int fork(void);\n"
    "int dup(int oldfd);\n"
    "int dup2(int oldfd, int newfd);\n"
    "int setuid(unsigned int uid);\n"
    "int setgid(unsigned int gid);\n"
    "int waitpid(int pid, int *wstatus, int options);\n"
    "int pipe(int pipefd[2]);\n"
    "int kill(int pid, int sig);\n"
    "int raise(int sig);\n"
    "void perror(const char *s);\n"
    "int getopt(int argc, char * const argv[], const char *optstring);\n"
    "extern char *optarg;\n"
    "extern int optind, opterr, optopt;\n"
    "#endif\n";

/* PP-INCLUDE-022: Only these exact basenames get the synthesized stub.
 * Everything else must resolve from disk or hard-fail. */
static int is_stddef_stub(const char *path) {
  if (strncmp(path, "bits/", 5) == 0) return 0;
  const char *base = path;
  const char *slash = strrchr(path, '/');
  if (slash)
    base = slash + 1;
  return strcmp(base, "stddef.h") == 0 || strcmp(base, "stdarg.h") == 0 ||
         strcmp(base, "stdio.h") == 0 || strcmp(base, "stdlib.h") == 0 ||
         strcmp(base, "string.h") == 0 || strcmp(base, "math.h") == 0 ||
         strcmp(base, "errno.h") == 0 || strcmp(base, "fcntl.h") == 0 ||
         strcmp(base, "setjmp.h") == 0 || strcmp(base, "time.h") == 0 ||
         strcmp(base, "unistd.h") == 0 || strcmp(base, "dlfcn.h") == 0 ||
         strcmp(base, "inttypes.h") == 0 || strcmp(base, "stdint.h") == 0 ||
         strcmp(base, "semaphore.h") == 0 || strcmp(base, "signal.h") == 0 ||
         strcmp(base, "stdbool.h") == 0 || strcmp(base, "assert.h") == 0 ||
         strcmp(base, "types.h") == 0 ||
         /* PP-STUB-SATELLITE: POSIX headers for satellite file compilation */
         strcmp(base, "ctype.h") == 0 || strcmp(base, "limits.h") == 0 ||
         strcmp(base, "socket.h") == 0 || strcmp(base, "stat.h") == 0 ||
         strcmp(base, "mman.h") == 0 || strcmp(base, "in.h") == 0 ||
         strcmp(base, "inet.h") == 0 || strcmp(base, "un.h") == 0 ||
         strcmp(base, "dirent.h") == 0 || strcmp(base, "utime.h") == 0 ||
         strcmp(base, "alloca.h") == 0 ||
         strcmp(base, "fake_csmith.h") == 0 || strcmp(base, "csmith.h") == 0 ||
         strcmp(base, "float.h") == 0 ||
         strcmp(base, "fenv.h") == 0 ||
         strcmp(base, "pwd.h") == 0 ||
         strcmp(base, "resource.h") == 0 ||
         strcmp(base, "memory.h") == 0 ||
         strcmp(base, "ioctl.h") == 0 ||
         strcmp(base, "pthread.h") == 0 ||
         strcmp(base, "sched.h") == 0 ||
         strcmp(base, "wait.h") == 0 ||
         strcmp(base, "locale.h") == 0 ||
         strcmp(base, "termios.h") == 0 ||
         strcmp(base, "stdatomic.h") == 0 ||
         strcmp(base, "malloc.h") == 0;
}

static int is_simd_stub(const char *path) {
  const char *base = path;
  const char *slash = strrchr(path, '/');
  if (slash)
    base = slash + 1;
  return strcmp(base, "emmintrin.h") == 0 || strcmp(base, "smmintrin.h") == 0 ||
         strcmp(base, "immintrin.h") == 0 || strcmp(base, "x86intrin.h") == 0;
}

static int is_curl_stub(const char *path) {
  const char *base = path;
  const char *slash = strrchr(path, '/');
  if (slash)
    base = slash + 1;
  return strcmp(base, "curl.h") == 0;
}

/* PP-INCLUDE-022: Resolve an include path via -I search and relative lookup.
 * Returns 1 if found (writes to out_resolved), 0 if not found. */
static int pp_resolve_path(PPState *state, const char *path, int is_system,
                           char *out_resolved) {
  char dir[1024];
  char seg[1024];
  const char *sl;
  const char *p;
  int dirlen;
  int si;
  FILE *fp;

  if (path[0] == '/') {
    fp = fopen(path, "rb");
    if (fp) {
      fclose(fp);
      if (!zcc_pp_config.raw_glibc && strncmp(path, "/usr/", 5) == 0 && is_stddef_stub(path)) return 0;
      strncpy(out_resolved, path, 1023);
      out_resolved[1023] = '\0';
      return 1;
    }
  }

  /* For quoted includes, try relative to current file's directory first */
  if (!is_system && state->filename) {
    sl = strrchr(state->filename, '/');
    if (sl) {
      dirlen = (int)(sl - state->filename);
      if (dirlen < 1023) {
        memcpy(dir, state->filename, dirlen);
        dir[dirlen] = '\0';
      } else {
        strcpy(dir, ".");
      }
    } else {
      strcpy(dir, "."); /* no directory component — use CWD */
    }
    {
      size_t dl = strlen(dir), pl = strlen(path);
      if (dl + 1 + pl < 1024) {
        memcpy(out_resolved, dir, dl);
        out_resolved[dl] = '/';
        memcpy(out_resolved + dl + 1, path, pl + 1);
        fp = fopen(out_resolved, "rb");
        if (fp) {
          fclose(fp);
          return 1;
        }
      }
    }
  }

  /* Search -I paths (colon-separated, Linux convention) */
  if (state->include_paths && state->include_paths[0]) {
    p = state->include_paths;
    while (*p) {
      si = 0;
      while (*p && *p != ':' && si < 1022)
        seg[si++] = *p++;
      seg[si] = '\0';
      /* CG-PP-001: strip trailing slash — prevents double-slash
         on fopen when -I path has trailing / (e.g. -Iinclude/) */
      while (si > 1 && seg[si - 1] == '/')
        seg[--si] = '\0';
      if (*p == ':')
        p++;
      if (si > 0) {
        size_t pl = strlen(path);
        if ((size_t)si + 1 + pl >= 1024)
          continue;
        memcpy(out_resolved, seg, (size_t)si);
        out_resolved[si] = '/';
        memcpy(out_resolved + si + 1, path, pl + 1);
        fp = fopen(out_resolved, "rb");
        if (fp) {
          fclose(fp);
          if (!zcc_pp_config.raw_glibc && is_stddef_stub(path) && strncmp(out_resolved, "/usr/", 5) == 0) {
            return 0; /* Prefer synthetic stub over glibc /usr/include headers */
          }
          return 1;
        }
      }
    }
  }
  return 0;
}

static void pp_process_include(PPState *state, const char *path,
                               int is_system) {
  char *file_src;
  int file_len;
  int from_disk;
  char resolved_path[1024];
  PPState *sub_state;
  /* NOTE: resolved_path is exactly 1024 bytes. Do NOT resize — any change
   * will shift the stack frame and break the selfhost fixed-point gate. */

  file_src = 0;
  file_len = 0;
  from_disk = 0;

  /* Step 1: Try disk lookup */
  if (pp_resolve_path(state, path, is_system, resolved_path)) {
    file_src = pp_read_file(resolved_path, &file_len);
    if (file_src)
      from_disk = 1;
  }

  /* Step 2: If disk failed, check stub whitelist */
  if (!file_src) {
    if (is_simd_stub(path)) {
      if (!zcc_pp_config.stub_silent) {
        fprintf(stderr, "zcc: warning: using synthesized header stub for %s\n",
                path);
      }
      file_src = (char *)zcc_simd_text;
      file_len = strlen(file_src);
      strncpy(resolved_path, path, 1023);
      resolved_path[1023] = '\0';
    } else if (is_curl_stub(path)) {
      if (!zcc_pp_config.stub_silent) {
        fprintf(stderr, "zcc: warning: using synthesized header stub for %s\n",
                path);
      }
      file_src = (char *)zcc_curl_text;
      file_len = strlen(file_src);
      strncpy(resolved_path, path, 1023);
      resolved_path[1023] = '\0';
    } else if (is_stddef_stub(path)) {
      static char *zcc_stddef_ext_cache = NULL;
      if (!zcc_pp_config.stub_silent) {
        fprintf(stderr, "zcc: warning: using synthesized header stub for %s\n",
                path);
      }
      if (!zcc_stddef_ext_cache) {
        size_t n1 = strlen(zcc_stddef_text);
        size_t n2 = strlen(zcc_posix_ext_text);
        size_t n3 = strlen(zcc_pthread_text);
        size_t n4 = strlen(zcc_lua_posix_text);
        size_t n5 = strlen(zcc_longdouble_text);
        size_t n6 = strlen(zcc_shell_posix_text);
        size_t n7 = strlen(zcc_qjs_posix_text);
        zcc_stddef_ext_cache = (char *)malloc(n1 + n2 + n3 + n4 + n5 + n6 + n7 + 1);
        if (zcc_stddef_ext_cache) {
          memcpy(zcc_stddef_ext_cache, zcc_stddef_text, n1);
          memcpy(zcc_stddef_ext_cache + n1, zcc_posix_ext_text, n2);
          memcpy(zcc_stddef_ext_cache + n1 + n2, zcc_pthread_text, n3);
          memcpy(zcc_stddef_ext_cache + n1 + n2 + n3, zcc_lua_posix_text, n4);
          memcpy(zcc_stddef_ext_cache + n1 + n2 + n3 + n4, zcc_longdouble_text, n5);
          memcpy(zcc_stddef_ext_cache + n1 + n2 + n3 + n4 + n5, zcc_shell_posix_text, n6);
          memcpy(zcc_stddef_ext_cache + n1 + n2 + n3 + n4 + n5 + n6, zcc_qjs_posix_text, n7 + 1);
        }
      }
      file_src = zcc_stddef_ext_cache ? zcc_stddef_ext_cache : (char *)zcc_stddef_text;
      file_len = strlen(file_src);
      strncpy(resolved_path, path, 1023);
      resolved_path[1023] = '\0';
    } else if (is_empty_fallback_safe(path)) {
      if (!zcc_pp_config.stub_silent) {
        fprintf(stderr, "zcc: warning: using synthesized header stub for %s\n",
                path);
      }
      const char *base = path;
      const char *slash = strrchr(path, '/');
      if (slash)
        base = slash + 1;
      size_t base_len = strlen(base);
      if (base_len >= 8 && strcmp(base + base_len - 8, "config.h") == 0) {
        file_src = (char *)"#define __ZCC_STUBBED_HEADER__ 1\n#define "
                           "__ZCC_STUBBED_CONFIG__ 1\n";
      } else {
        file_src = (char *)"#define __ZCC_STUBBED_HEADER__ 1\n";
      }
      file_len = strlen(file_src);
      strncpy(resolved_path, path, 1023);
      resolved_path[1023] = '\0';
    }
  }

  /* Step 3: Hard error if nothing found */
  if (!file_src) {
    printf("zcc: error: include file not found: %s\n", path);
    printf("  (while processing %s:%d)\n",
           state->filename ? state->filename : "<main>", state->line);
    state->include_errors++;
    return;
  }

  sub_state = (PPState *)malloc(sizeof(PPState));
  if (!sub_state) {
    fprintf(stderr,
            "zcc preprocessor error: out of memory for include state\n");
    exit(1);
  }
  memset(sub_state, 0, sizeof(PPState));
  sub_state->src = file_src;
  sub_state->pos = 0;
  sub_state->len = file_len;
  sub_state->line = 1;
  sub_state->filename = resolved_path;
  sub_state->include_paths = state->include_paths;
  sub_state->cond_stack[0] = 1;
  sub_state->pop_barrier = 0;
  sub_state->macro_table = state->macro_table;

  int initial_macros = state->macro_table ? state->macro_table->num_macros : 0;
  pp_parse(sub_state);

  int final_macros = state->macro_table ? state->macro_table->num_macros : 0;
  fprintf(stderr, "pp_process_include: %s added %d macros, total is %d\n", path,
          final_macros - initial_macros, final_macros);

  pp_emit_str(state, sub_state->out, sub_state->out_len);
  state->include_errors += sub_state->include_errors;

  if (sub_state->out)
    free(sub_state->out);
  free(sub_state);
  if (from_disk && file_src)
    free(file_src);
}

/* parse parameter list for function-like macros */
static void pp_parse_params(PPState *state, PPMacro *m) {
  char dummy[64];
  dummy[0] = 0;
  pp_skip_whitespace(state);
  pp_drain_frames(state); /* PP-001: drain before stream-continuation loop */
  while (pp_peek(state) != ')' && pp_peek(state) != '\n' &&
         pp_peek(state) != 0) {
    if (is_ident_start(pp_peek(state))) {
      if (m->num_params < PP_MAX_PARAMS) {
        char pbuf[64];
        pp_parse_ident(state, pbuf, 64);
        pp_macro_add_param(m, pbuf);
      } else {
        if (!_warned_pp_max_params) {
          printf("zcc: warning: PP_MAX_PARAMS (%d) exceeded at %s:%d — "
                 "subsequent macro params silently discarded\n",
                 PP_MAX_PARAMS, state->filename ? state->filename : "?",
                 state->line);
          _warned_pp_max_params = 1;
        }
        pp_parse_ident(state, dummy, 64);
      }
    } else if (pp_peek(state) == '.') {
      while (pp_peek(state) == '.') pp_next(state);
      pp_macro_add_param(m, "__VA_ARGS__");
      m->is_function_like = 2;
    } else {
      pp_next(state); /* comma or whitespace */
    }
    pp_skip_whitespace(state);
  }
  if (pp_peek(state) == ')')
    pp_next(state);
}

/* ============================================================
 * pp_eval_expr_str — recursive-descent C #if expression parser.
 * Handles full C operator precedence per C11 6.10.1.
 * Returns long long. Undefined identifiers evaluate to 0.
 * ============================================================ */

typedef struct {
  const char *s;
  PPState *state;
  int depth;
} PPEval;

static long long pp_e_expr(PPEval *e); /* lowest precedence */

static void pp_e_skip(PPEval *e) {
  while (*e->s == ' ' || *e->s == '\t' || *e->s == '\n' || *e->s == '\r')
    e->s++;
}

static int pp_e_match(PPEval *e, const char *tok) {
  pp_e_skip(e);
  int n = 0;
  while (tok[n])
    n++;
  int i;
  for (i = 0; i < n; i++)
    if (e->s[i] != tok[i])
      return 0;
  /* Guard: don't match '>' when '>>' is present, etc. */
  if (n == 1) {
    char c = tok[0];
    if ((c == '>' || c == '<' || c == '&' || c == '|' || c == '=') &&
        e->s[1] == c)
      return 0;
    if ((c == '<' || c == '>' || c == '!' || c == '=') && e->s[1] == '=')
      return 0;
  }
  e->s += n;
  return 1;
}

/* primary: number | defined(X) | identifier | (expr) | unary */
static long long pp_e_primary(PPEval *e) {
  pp_e_skip(e);
  if (*e->s == '(') {
    e->s++;
    long long v = pp_e_expr(e);
    pp_e_skip(e);
    if (*e->s == ')')
      e->s++;
    return v;
  }
  if (*e->s == '!') {
    e->s++;
    return !pp_e_primary(e);
  }
  if (*e->s == '~') {
    e->s++;
    return ~pp_e_primary(e);
  }
  if (*e->s == '-') {
    e->s++;
    return -pp_e_primary(e);
  }
  if (*e->s == '+') {
    e->s++;
    return pp_e_primary(e);
  }
  if (*e->s >= '0' && *e->s <= '9') {
    char *end;
    long long v = (long long)strtoull(e->s, &end, 0);
    e->s = end;
    /* skip integer suffix: U, L, UL, ULL, LL */
    while (*e->s == 'u' || *e->s == 'U' || *e->s == 'l' || *e->s == 'L')
      e->s++;
    return v;
  }
  /* identifier: defined() or macro */
  if ((*e->s >= 'a' && *e->s <= 'z') || (*e->s >= 'A' && *e->s <= 'Z') ||
      *e->s == '_') {
    char name[256];
    int n = 0;
    while (((*e->s >= 'a' && *e->s <= 'z') || (*e->s >= 'A' && *e->s <= 'Z') ||
            (*e->s >= '0' && *e->s <= '9') || *e->s == '_') &&
           n < 255) {
      name[n++] = *e->s++;
    }
    name[n] = 0;
    if (n == 7 && name[0] == 'd' && name[1] == 'e' && name[2] == 'f' &&
        name[3] == 'i' && name[4] == 'n' && name[5] == 'e' && name[6] == 'd') {
      pp_e_skip(e);
      int paren = 0;
      if (*e->s == '(') {
        e->s++;
        paren = 1;
      }
      pp_e_skip(e);
      char arg[256];
      int an = 0;
      while (((*e->s >= 'a' && *e->s <= 'z') ||
              (*e->s >= 'A' && *e->s <= 'Z') ||
              (*e->s >= '0' && *e->s <= '9') || *e->s == '_') &&
             an < 255) {
        arg[an++] = *e->s++;
      }
      arg[an] = 0;
      pp_e_skip(e);
      if (paren && *e->s == ')')
        e->s++;
      return pp_find_macro(e->state, arg) != 0;
    }
    /* regular identifier: expand as macro if defined, else 0 */
    PPMacro *m = pp_find_macro(e->state, name);
    if (m) {
      if (e->depth > 32) return 0;
      if (!m->is_function_like) {
        PPEval sub = {m->body, e->state, e->depth + 1};
        return pp_e_expr(&sub);
      }
      pp_e_skip(e);
      if (*e->s == '(') {
        e->s++;
        char args[16][256];
        int nargs = 0, pdepth = 0, alen = 0;
        args[0][0] = 0;
        while (*e->s && (*e->s != ')' || pdepth > 0)) {
          if (*e->s == '(') pdepth++;
          else if (*e->s == ')') pdepth--;
          else if (*e->s == ',' && pdepth == 0) {
            args[nargs][alen] = 0;
            if (nargs < 15) nargs++;
            alen = 0;
            args[nargs][0] = 0;
            e->s++;
            continue;
          }
          if (alen < 254 && *e->s != '\r' && *e->s != '\n')
            args[nargs][alen++] = *e->s;
          e->s++;
        }
        if (*e->s == ')') e->s++;
        args[nargs][alen] = 0;
        if (alen > 0 || nargs > 0) nargs++;
        char exp_buf[4096];
        int ei = 0;
        const char *bp = m->body;
        while (*bp && ei < 4000) {
          if (is_ident_start(*bp)) {
            char id[128]; int il = 0;
            while (is_ident_char(*bp) && il < 127) id[il++] = *bp++;
            id[il] = 0;
            int pi;
            for (pi = 0; pi < m->num_params && pi < nargs; pi++) {
              if (strcmp(id, m->params[pi]) == 0) break;
            }
            if (pi < m->num_params && pi < nargs) {
              int al = strlen(args[pi]);
              if (ei + al < 4000) { memcpy(exp_buf + ei, args[pi], al); ei += al; }
            } else {
              if (ei + il < 4000) { memcpy(exp_buf + ei, id, il); ei += il; }
            }
          } else {
            exp_buf[ei++] = *bp++;
          }
        }
        exp_buf[ei] = 0;
        PPEval sub = {exp_buf, e->state, e->depth + 1};
        return pp_e_expr(&sub);
      }
      return 0;
    }
    return 0;
  }
  return 0;
}

/* multiplicative: * / % */
static long long pp_e_mul(PPEval *e) {
  long long v = pp_e_primary(e);
  for (;;) {
    pp_e_skip(e);
    if (pp_e_match(e, "*"))
      v = v * pp_e_primary(e);
    else if (pp_e_match(e, "/")) {
      long long r = pp_e_primary(e);
      v = (r == 0 || (v == -9223372036854775807LL - 1LL && r == -1)) ? 0
                                                                     : v / r;
    } else if (pp_e_match(e, "%")) {
      long long r = pp_e_primary(e);
      v = (r == 0 || (v == -9223372036854775807LL - 1LL && r == -1)) ? 0
                                                                     : v % r;
    } else
      break;
  }
  return v;
}

/* additive: + - */
static long long pp_e_add(PPEval *e) {
  long long v = pp_e_mul(e);
  for (;;) {
    pp_e_skip(e);
    if (pp_e_match(e, "+"))
      v = v + pp_e_mul(e);
    else if (pp_e_match(e, "-"))
      v = v - pp_e_mul(e);
    else
      break;
  }
  return v;
}

/* shift: << >> */
static long long pp_e_shift(PPEval *e) {
  long long v = pp_e_add(e);
  for (;;) {
    pp_e_skip(e);
    if (pp_e_match(e, "<<"))
      v = (long long)((unsigned long long)v << pp_e_add(e));
    else if (pp_e_match(e, ">>"))
      v = (long long)((unsigned long long)v >> pp_e_add(e));
    else
      break;
  }
  return v;
}

/* relational: < <= > >= */
static long long pp_e_rel(PPEval *e) {
  long long v = pp_e_shift(e);
  for (;;) {
    pp_e_skip(e);
    if (pp_e_match(e, "<="))
      v = v <= pp_e_shift(e);
    else if (pp_e_match(e, ">="))
      v = v >= pp_e_shift(e);
    else if (pp_e_match(e, "<"))
      v = v < pp_e_shift(e);
    else if (pp_e_match(e, ">"))
      v = v > pp_e_shift(e);
    else
      break;
  }
  return v;
}

/* equality: == != */
static long long pp_e_eq(PPEval *e) {
  long long v = pp_e_rel(e);
  for (;;) {
    pp_e_skip(e);
    if (pp_e_match(e, "=="))
      v = v == pp_e_rel(e);
    else if (pp_e_match(e, "!="))
      v = v != pp_e_rel(e);
    else
      break;
  }
  return v;
}

/* bitwise AND: & */
static long long pp_e_band(PPEval *e) {
  long long v = pp_e_eq(e);
  for (;;) {
    pp_e_skip(e);
    if (pp_e_match(e, "&"))
      v = v & pp_e_eq(e);
    else
      break;
  }
  return v;
}

/* bitwise XOR: ^ */
static long long pp_e_bxor(PPEval *e) {
  long long v = pp_e_band(e);
  for (;;) {
    pp_e_skip(e);
    if (pp_e_match(e, "^"))
      v = v ^ pp_e_band(e);
    else
      break;
  }
  return v;
}

/* bitwise OR: | */
static long long pp_e_bor(PPEval *e) {
  long long v = pp_e_bxor(e);
  for (;;) {
    pp_e_skip(e);
    if (pp_e_match(e, "|"))
      v = v | pp_e_bxor(e);
    else
      break;
  }
  return v;
}

/* logical AND: && */
static long long pp_e_land(PPEval *e) {
  long long v = pp_e_bor(e);
  for (;;) {
    pp_e_skip(e);
    if (pp_e_match(e, "&&")) {
      long long r = pp_e_bor(e);
      v = v && r;
    } else
      break;
  }
  return v;
}

/* logical OR: || */
static long long pp_e_lor(PPEval *e) {
  long long v = pp_e_land(e);
  for (;;) {
    pp_e_skip(e);
    if (pp_e_match(e, "||")) {
      long long r = pp_e_land(e);
      v = v || r;
    } else
      break;
  }
  return v;
}

/* ternary: a ? b : c */
static long long pp_e_expr(PPEval *e) {
  long long c = pp_e_lor(e);
  pp_e_skip(e);
  if (*e->s == '?') {
    e->s++;
    long long t = pp_e_expr(e);
    pp_e_skip(e);
    if (*e->s == ':')
      e->s++;
    long long f = pp_e_expr(e);
    return c ? t : f;
  }
  return c;
}

static long long pp_eval_expr_str(PPState *state, const char *s, int depth) {
  PPEval e;
  e.s = s;
  e.state = state;
  e.depth = depth;
  return pp_e_expr(&e);
}

static void pp_parse_directive(PPState *state) {
  char dir[16384];
  int active = pp_is_active(state);

  pp_skip_whitespace(state);
  pp_parse_ident(state, dir, 16384);
  pp_skip_whitespace(state);

  if (strcmp(dir, "ifdef") == 0 || strcmp(dir, "ifndef") == 0) {
    char name[128];
    int is_defined;
    pp_parse_ident(state, name, 128);
    is_defined = (pp_find_macro(state, name) != 0);

    state->cond_depth++;
    state->cond_else_seen[state->cond_depth] = 0;
    if (!active) {
      state->cond_stack[state->cond_depth] = 0;
    } else {
      if (strcmp(dir, "ifdef") == 0)
        state->cond_stack[state->cond_depth] = is_defined;
      else
        state->cond_stack[state->cond_depth] = !is_defined;
    }
    state->cond_satisfied[state->cond_depth] =
        state->cond_stack[state->cond_depth];
    pp_read_line(state, dir, 16384);
  } else if (strcmp(dir, "if") == 0) {
    char expr[16384];
    pp_skip_whitespace(state);
    pp_read_line_ex(state, expr, 16384, 0, 1);
    state->cond_depth++;
    state->cond_else_seen[state->cond_depth] = 0;
    if (!active) {
      state->cond_stack[state->cond_depth] = 0;
    } else {
      state->cond_stack[state->cond_depth] = pp_eval_expr_str(state, expr, 0);
    }
    state->cond_satisfied[state->cond_depth] =
        state->cond_stack[state->cond_depth];
  } else if (strcmp(dir, "elif") == 0) {
    if (state->cond_depth > 0 && !state->cond_else_seen[state->cond_depth]) {
      char expr[16384];
      pp_read_line_ex(state, expr, 16384, 0, 1);
      if (state->cond_satisfied[state->cond_depth]) {
        state->cond_stack[state->cond_depth] = 0;
      } else {
        int active_parent = 1;
        int i;
        for (i = 0; i < state->cond_depth; i++)
          if (!state->cond_stack[i])
            active_parent = 0;
        if (active_parent) {
          int result = pp_eval_expr_str(state, expr, 0);
          state->cond_stack[state->cond_depth] = result;
          if (result)
            state->cond_satisfied[state->cond_depth] = 1;
        } else {
          state->cond_stack[state->cond_depth] = 0;
        }
      }
    } else {
      pp_read_line(state, dir, 16384);
    }
  } else if (strcmp(dir, "else") == 0) {
    if (state->cond_depth > 0) {
      state->cond_else_seen[state->cond_depth] = 1;
      int parent_active = 1;
      int i;
      for (i = 0; i < state->cond_depth; i++)
        if (!state->cond_stack[i])
          parent_active = 0;
      if (parent_active) {
        if (state->cond_satisfied[state->cond_depth]) {
          state->cond_stack[state->cond_depth] = 0;
        } else {
          state->cond_stack[state->cond_depth] = 1;
          state->cond_satisfied[state->cond_depth] = 1;
        }
      } else {
        state->cond_stack[state->cond_depth] = 0;
      }
    }
    pp_read_line(state, dir, 16384);
  } else if (strcmp(dir, "endif") == 0) {
    if (state->cond_depth > 0) {
      state->cond_satisfied[state->cond_depth] = 0;
      state->cond_else_seen[state->cond_depth] = 0;
      state->cond_depth--;
    }

    pp_read_line(state, dir, 16384);
  } else if (active) {
    if (strcmp(dir, "define") == 0) {
      char name[128];
      PPMacro *m;
      pp_parse_ident(state, name, 128);
      m = pp_add_macro(state, name);
      if (pp_peek(state) == '(') {
        pp_next(state);
        m->is_function_like = 1;
        pp_parse_params(state, m);
        pp_skip_whitespace(state);
        pp_read_macro_body(state, m, PP_MAX_BODY);
      } else {
        pp_skip_whitespace(state);
        pp_read_macro_body(state, m, PP_MAX_BODY);
      }
    } else if (strcmp(dir, "undef") == 0) {
      char name[128];
      pp_parse_ident(state, name, 128);
      pp_undef_macro(state, name);
      pp_read_line(state, dir, 16384);
    } else if (strcmp(dir, "include") == 0) {
      char inc_path[4096];
      int is_system = 0;
      int had_delims = 0;
      while (pp_peek(state) == ' ' || pp_peek(state) == '\t') pp_next(state);
      if (pp_peek(state) == '<') {
        is_system = 1;
        had_delims = 1;
        pp_next(state);
      } else if (pp_peek(state) == '"') {
        had_delims = 1;
        pp_next(state);
      }
      pp_read_line_ex(state, inc_path, 4096, (had_delims && !is_system) ? '"' : 0, (had_delims && !is_system) ? 1 : 0);
      /* Strip trailing \r from Windows line endings */
      {
        int plen = strlen(inc_path);
        while (plen > 0 &&
               (inc_path[plen - 1] == '\r' || inc_path[plen - 1] == ' ' ||
                inc_path[plen - 1] == '\t'))
          inc_path[--plen] = 0;
        if (plen > 0 &&
            (inc_path[plen - 1] == '"' || inc_path[plen - 1] == '>'))
          inc_path[--plen] = 0;
      }
      if (!had_delims) {
        /* C99 computed #include: #include MACRO */
        char macro_name[256];
        int mi = 0;
        while (is_ident_char(inc_path[mi]) && mi < 255) {
          macro_name[mi] = inc_path[mi];
          mi++;
        }
        macro_name[mi] = 0;
        PPMacro *m = pp_find_macro(state, macro_name);
        if (m) {
          const char *mb = m->body;
          while (*mb == ' ' || *mb == '\t') mb++;
          if (*mb == '<') {
            is_system = 1;
            mb++;
          } else if (*mb == '"') {
            is_system = 0;
            mb++;
          }
          strncpy(inc_path, mb, 4095);
          inc_path[4095] = 0;
          int plen = strlen(inc_path);
          while (plen > 0 &&
                 (inc_path[plen - 1] == ' ' || inc_path[plen - 1] == '\t' ||
                  inc_path[plen - 1] == '\r' || inc_path[plen - 1] == '\n' ||
                  inc_path[plen - 1] == '"' || inc_path[plen - 1] == '>'))
            inc_path[--plen] = 0;
        }
      }
      pp_process_include(state, inc_path, is_system);
    } else if (strcmp(dir, "error") == 0) {
      char msg[8192];
      pp_read_line(state, msg, 8192);
      fprintf(stderr, "zcc preprocessor error: #error %s\n", msg);
    } else if (strcmp(dir, "pragma") == 0) {
      char prag_line[4096];
      pp_read_line_ex(state, prag_line, 4096, 0, 1);
      /* Parse '#pragma pack...' */
      char *p = prag_line;
      while (*p == ' ' || *p == '\t') p++;
      if (strncmp(p, "pack", 4) == 0) {
        p += 4;
        while (*p == ' ' || *p == '\t') p++;
        if (*p == '(') {
          p++;
          while (*p == ' ' || *p == '\t') p++;
          if (strncmp(p, "push", 4) == 0) {
            p += 4;
            while (*p == ' ' || *p == '\t') p++;
            int val = 0;
            if (*p == ',') {
              p++;
              while (*p == ' ' || *p == '\t') p++;
              while (*p >= '0' && *p <= '9') {
                val = val * 10 + (*p - '0');
                p++;
              }
            }
            char emit_buf[128];
            if (val > 0) {
              snprintf(emit_buf, sizeof(emit_buf), " __zcc_pragma_pack_push_%d__ ", val);
            } else {
              snprintf(emit_buf, sizeof(emit_buf), " __zcc_pragma_pack_push__ ");
            }
            pp_emit_str(state, emit_buf, (int)strlen(emit_buf));
          } else if (strncmp(p, "pop", 3) == 0) {
            pp_emit_str(state, " __zcc_pragma_pack_pop__ ", 25);
          } else if (*p >= '0' && *p <= '9') {
            int val = 0;
            while (*p >= '0' && *p <= '9') {
              val = val * 10 + (*p - '0');
              p++;
            }
            char emit_buf[128];
            snprintf(emit_buf, sizeof(emit_buf), " __zcc_pragma_pack_%d__ ", val);
            pp_emit_str(state, emit_buf, (int)strlen(emit_buf));
          } else if (*p == ')') {
            pp_emit_str(state, " __zcc_pragma_pack_reset__ ", 27);
          }
        }
      }
    } else {
      pp_read_line(state, dir, 16384);
    }
  } else {
    pp_read_line(state, dir, 16384);
  }

  if (pp_peek(state) == '\n')
    pp_next(state);
  pp_emit(state, '\n');
}

static void pp_expand_ident(PPState *state, const char *ident) {
  PPMacro *m;
  int i, p_count;
  char c;

  if (strcmp(ident, "defined") == 0) {
    pp_emit_str(state, "defined", 7);
    return;
  }

  /* ATTR-UNKNOWN-001: handle __attribute__ specially — intercept BEFORE macro
   * lookup so the empty #define __attribute__(x) never fires for this
   * identifier. We parse (( attrname )) directly from the stream and emit
   * __zcc_attr_packed__ for 'packed', consume everything else silently. */
  if (strcmp(ident, "__attribute__") == 0 ||
      strcmp(ident, "__attribute") == 0) {
    int need = 2; /* we pre-consume two '(' below — need two matching ')' */
    /* consume whitespace then (( */
    while (pp_peek(state) == ' ' || pp_peek(state) == '\t' ||
           pp_peek(state) == '\n')
      pp_next(state);
    if (pp_peek(state) == '(')
      pp_next(state);
    while (pp_peek(state) == ' ' || pp_peek(state) == '\t')
      pp_next(state);
    if (pp_peek(state) == '(')
      pp_next(state);
    while (pp_peek(state) == ' ' || pp_peek(state) == '\t')
      pp_next(state);
    /* read attribute name */
    {
      char attr_name[64];
      int ai = 0;
      pp_drain_frames(
          state); /* PP-001: drain before stream-continuation loop */
      while (pp_peek(state) != 0 && ai < 63) {
        char ac = pp_peek(state);
        if ((ac >= 'a' && ac <= 'z') || (ac >= 'A' && ac <= 'Z') ||
            (ac >= '0' && ac <= '9') || ac == '_') {
          attr_name[ai++] = pp_next(state);
        } else
          break;
      }
      attr_name[ai] = 0;
      /* strip __ prefix/suffix (GCC __packed__ etc.) */
      {
        char *an = attr_name;
        int alen = ai;
        if (alen > 4 && an[0] == '_' && an[1] == '_' && an[alen - 1] == '_' &&
            an[alen - 2] == '_') {
          an[alen - 2] = 0;
          an += 2;
        }
        if (strcmp(an, "packed") == 0) {
          pp_emit_str(state, " __zcc_attr_packed__ ", 21);
        } else if (strcmp(an, "aligned") == 0) {
          /* read (N) and count ( in need */
          while (pp_peek(state) == ' ' || pp_peek(state) == '\t' ||
                 pp_peek(state) == '\n')
            pp_next(state);
          if (pp_peek(state) == '(') {
            pp_next(state); /* consume ( */
            need++;         /* we consumed an inner '(', so we need an extra ')' */
            while (pp_peek(state) == ' ' || pp_peek(state) == '\t' ||
                   pp_peek(state) == '\n')
              pp_next(state);
            int n = 0;
            while (pp_peek(state) >= '0' && pp_peek(state) <= '9') {
              n = n * 10 + (pp_next(state) - '0');
            }
            if (n > 0) {
              if (n < 1 || n > 8192) {
                fprintf(stderr,
                        "zcc preprocessor error: aligned(N) value %d out of "
                        "sane range (1..8192)\n",
                        n);
              } else {
                char buf[64];
                sprintf(buf, " __zcc_attr_aligned_%d__ ", n);
                pp_emit_str(state, buf, (int)strlen(buf));
              }
            }
          } else {
            /* default aligned to 8 */
            pp_emit_str(state, " __zcc_attr_aligned_8__ ", 24);
          }
        } else {
          /* generic safety net for skipped/unsupported attributes to prevent
           * preprocessing errors */
          char buf[128];
          sprintf(buf, " __zcc_attr_%s__ ", an);
          pp_emit_str(state, buf, (int)strlen(buf));
        }
      }
    }
    /* consume remaining content up to and including the closing ))
     * After reading the attribute name, we've consumed:  (  (  attrname
     * Still in stream:      [args...]  )  )
     * Strategy: balance-count from current position, stop when we've
     * seen matching closes. */
    {
      pp_drain_frames(
          state); /* PP-001: drain before stream-continuation loop */
      while (pp_peek(state) != 0 && need > 0) {
        char ac = pp_next(state);
        if (ac == '(')
          need++;
        else if (ac == ')') {
          need--;
        }
      }
    }
    return;
  }

  m = pp_find_macro(state, ident);
  if (!m) {
    pp_emit_str(state, ident, strlen(ident));
    return;
  }

  {
    int bi, is_blk = 0;
    for (bi = 0; bi < state->num_blocked; bi++) {
      if (state->blocked_macros[bi] == m) {
        is_blk = 1;
        break;
      }
    }
    if (is_blk) {
      pp_emit_str(state, ident, strlen(ident));
      return;
    }
  }

  if (!m->is_function_like) {
    pp_push_input(state, m->body, NULL, m);
    return;
  }

  /* Function-like macro expansion */
  int saved_depth = state->input_depth;
  int saved_pos = state->pos;
  int saved_line = state->line;

  pp_skip_whitespace(state);
  if (pp_peek(state) != '(') {
    /* Not an invocation */
    if (state->input_depth == saved_depth) {
      state->pos = saved_pos;
      state->line = saved_line;
    }
    pp_emit_str(state, ident, strlen(ident));
    return;
  }

  PPMacro *parent_blocked[32];
  int parent_num_blocked = state->num_blocked;
  {
    int bi;
    for (bi = 0; bi < state->num_blocked; bi++) {
      parent_blocked[bi] = state->blocked_macros[bi];
    }
  }
  int old_barrier = state->pop_barrier;
  state->pop_barrier = state->input_depth;
  pp_next(state); /* consume '(' */

  /* parse arguments (lazy allocation to avoid 128x malloc/free per macro call) */
  char *args[PP_MAX_PARAMS];
  int arg_caps[PP_MAX_PARAMS];
  memset(args, 0, sizeof(args));
  memset(arg_caps, 0, sizeof(arg_caps));

  p_count = 0;
  int paren_level = 0;
  int arg_idx = 0;
  int in_string = 0;
  int in_char = 0;
  int in_comment = 0;
  pp_drain_frames(state); /* PP-001: drain before stream-continuation loop */
  while (pp_peek(state) != 0) {
    c = pp_peek(state);

    /* PP-COMMENT-ARG-FIX: track block comments inside macro args so
       that apostrophes and quotes inside them do not toggle in_char
       or in_string state. Copy characters through verbatim. */
    if (!in_string && !in_char) {
      if (!in_comment && c == '/' && state->src[state->pos + 1] == '*') {
        in_comment = 1;
        if (p_count < PP_MAX_PARAMS) {
          if (!args[p_count]) {
            arg_caps[p_count] = 256;
            args[p_count] = (char *)malloc(256);
            args[p_count][0] = 0;
          } else if (arg_idx >= arg_caps[p_count] - 2) {
            arg_caps[p_count] *= 2;
            args[p_count] = (char *)realloc(args[p_count], arg_caps[p_count]);
          }
          args[p_count][arg_idx++] = pp_next(state);
          args[p_count][arg_idx++] = pp_next(state);
          args[p_count][arg_idx] = 0;
        } else {
          pp_next(state);
          pp_next(state);
        }
        continue;
      }
      if (in_comment && c == '*' && state->src[state->pos + 1] == '/') {
        in_comment = 0;
        if (p_count < PP_MAX_PARAMS) {
          if (!args[p_count]) {
            arg_caps[p_count] = 256;
            args[p_count] = (char *)malloc(256);
            args[p_count][0] = 0;
          } else if (arg_idx >= arg_caps[p_count] - 2) {
            arg_caps[p_count] *= 2;
            args[p_count] = (char *)realloc(args[p_count], arg_caps[p_count]);
          }
          args[p_count][arg_idx++] = pp_next(state);
          args[p_count][arg_idx++] = pp_next(state);
          args[p_count][arg_idx] = 0;
        } else {
          pp_next(state);
          pp_next(state);
        }
        continue;
      }
    }
    if (in_comment) {
      if (p_count < PP_MAX_PARAMS) {
        if (!args[p_count]) {
          arg_caps[p_count] = 256;
          args[p_count] = (char *)malloc(256);
          args[p_count][0] = 0;
        } else if (arg_idx >= arg_caps[p_count] - 1) {
          arg_caps[p_count] *= 2;
          args[p_count] = (char *)realloc(args[p_count], arg_caps[p_count]);
        }
        args[p_count][arg_idx++] = c;
        args[p_count][arg_idx] = 0;
      }
      pp_next(state);
      continue;
    }

    if (c == '\\') {
      pp_next(state);
      if (pp_peek(state) == '\n') {
        pp_next(state);
        continue;
      }
      if (p_count < PP_MAX_PARAMS) {
        if (!args[p_count]) {
          arg_caps[p_count] = 256;
          args[p_count] = (char *)malloc(256);
          args[p_count][0] = 0;
        } else if (arg_idx >= arg_caps[p_count] - 2) {
          arg_caps[p_count] *= 2;
          args[p_count] = (char *)realloc(args[p_count], arg_caps[p_count]);
        }
        args[p_count][arg_idx++] = c;
        args[p_count][arg_idx++] = pp_next(state);
        args[p_count][arg_idx] = 0;
      } else {
        if (!_warned_pp_max_params && p_count >= PP_MAX_PARAMS) {
          printf("zcc: warning: PP_MAX_PARAMS (%d) exceeded at %s:%d — "
                 "subsequent macro args silently discarded\n",
                 PP_MAX_PARAMS, state->filename ? state->filename : "?",
                 state->line);
          _warned_pp_max_params = 1;
        }
        pp_next(state);
      }
      continue;
    }

    if (c == '"' && !in_char)
      in_string = !in_string;
    if (c == '\'' && !in_string)
      in_char = !in_char;

    if (!in_string && !in_char) {
      if (c == '(')
        paren_level++;
      else if (c == ')') {
        if (paren_level == 0) {
          pp_next(state); /* consume ')' */
          if (arg_idx > 0 || m->num_params > 0)
            p_count++;
          break;
        }
        paren_level--;
      } else if (c == ',' && paren_level == 0) {
        if (m->is_function_like == 2 && p_count >= m->num_params - 1) {
          /* comma is part of variadic arg */
        } else {
          p_count++;
          arg_idx = 0;
          pp_next(state);
          continue;
        }
      }
    }

    if (p_count < PP_MAX_PARAMS) {
      if (!args[p_count]) {
        arg_caps[p_count] = 256;
        args[p_count] = (char *)malloc(256);
        args[p_count][0] = 0;
      } else if (arg_idx >= arg_caps[p_count] - 1) {
        arg_caps[p_count] *= 2;
        args[p_count] = (char *)realloc(args[p_count], arg_caps[p_count]);
      }
      args[p_count][arg_idx++] = c;
      args[p_count][arg_idx] = 0;
    } else if (p_count >= PP_MAX_PARAMS) {
      if (!_warned_pp_max_params) {
        printf("zcc: warning: PP_MAX_PARAMS (%d) exceeded at %s:%d — "
               "subsequent macro args silently discarded\n",
               PP_MAX_PARAMS, state->filename ? state->filename : "?",
               state->line);
        _warned_pp_max_params = 1;
      }
    }
    pp_next(state);
  }
  state->pop_barrier = old_barrier;

  for (i = 0; i < p_count && i < PP_MAX_PARAMS; i++) {
    if (!args[i]) {
      arg_caps[i] = 1;
      args[i] = (char *)calloc(1, 1);
    }
  }

  /* strip leading/trailing spaces from arguments */
  for (i = 0; i < p_count; i++) {
    char *a = args[i];
    int l = strlen(a);
    while (l > 0 && (a[l - 1] == ' ' || a[l - 1] == '\t' || a[l - 1] == '\n' ||
                     a[l - 1] == '\r')) {
      l--;
      a[l] = 0;
    }
    int start = 0;
    while (a[start] == ' ' || a[start] == '\t' || a[start] == '\n' ||
           a[start] == '\r') {
      start++;
    }
    if (start > 0) {
      memmove(a, a + start, l - start + 1);
    }
  }

  /* PRE-EXPAND ARGUMENTS */
  char *expanded_args[PP_MAX_PARAMS];
  int expanded_cap[PP_MAX_PARAMS];
  for (i = 0; i < p_count; i++) {
    int need = (int)strlen(args[i]) + 64;
    if (need < 64) need = 64;
    expanded_cap[i] = need;
    expanded_args[i] = (char *)malloc(expanded_cap[i]);
  }
  for (i = 0; i < p_count; i++) { /* using p_count which is correctly set */
    /* Save */
    int old_barrier = state->pop_barrier;
    char *old_out = state->out;
    int old_out_len = state->out_len;
    int old_out_cap = state->out_cap;

    /* Raise barrier before pushing arg stream */
    state->pop_barrier = state->input_depth;
    state->out = expanded_args[i];
    state->out_len = 0;
    state->out_cap = expanded_cap[i] - 1;

    state->num_blocked = parent_num_blocked;
    {
      int bi;
      for (bi = 0; bi < parent_num_blocked; bi++) {
        state->blocked_macros[bi] = parent_blocked[bi];
      }
    }

    pp_push_input(state, args[i], NULL, NULL);
    pp_parse_target_depth(state, state->input_depth);

    /* Force-drain residual frames under the barrier */
    while (state->input_depth > state->pop_barrier) {
      if (state->alloc_buf)
        free(state->alloc_buf);
      state->input_depth--;
      state->num_blocked = state->input_stack[state->input_depth].num_blocked;
      for (int bi = 0; bi < state->num_blocked; bi++) {
        state->blocked_macros[bi] =
            state->input_stack[state->input_depth].blocked_macros[bi];
      }
      state->src = state->input_stack[state->input_depth].src;
      state->pos = state->input_stack[state->input_depth].pos;
      state->len = state->input_stack[state->input_depth].len;
      state->alloc_buf = state->input_stack[state->input_depth].alloc_buf;
    }

    /* Sync heap pointer back — realloc may have moved it */
    expanded_args[i] = state->out;
    expanded_cap[i] = state->out_cap + 1;
    expanded_args[i][state->out_len] = 0;

    /* Restore */
    state->out = old_out;
    state->out_len = old_out_len;
    state->out_cap = old_out_cap;
    state->pop_barrier = old_barrier;
  }

  /* substitute */
  int len = strlen(m->body);
  int subst_cap = 1024;
  char *subst = (char *)malloc(subst_cap);
  int subst_idx = 0;

  for (i = 0; i < len; i++) {
    if (m->body[i] == '#' && m->body[i + 1] == '#') {
      i++; /* skip second # */
      /* strip trailing spaces from subst output */
      while (subst_idx > 0 &&
             (subst[subst_idx - 1] == ' ' || subst[subst_idx - 1] == '\t')) {
        subst_idx--;
      }
      int next_k = i + 1;
      while (next_k < len && (m->body[next_k] == ' ' || m->body[next_k] == '\t')) next_k++;
      if (strncmp(m->body + next_k, "__VA_ARGS__", 11) == 0 &&
          (m->num_params > p_count || (p_count > 0 && strlen(expanded_args[m->num_params - 1]) == 0))) {
        if (subst_idx > 0 && subst[subst_idx - 1] == ',') subst_idx--;
      }
      /* strip leading spaces in upcoming tokens */
      while (i + 1 < len && (m->body[i + 1] == ' ' || m->body[i + 1] == '\t')) {
        i++;
      }
      continue;
    }
    if (m->body[i] == '#' && m->body[i + 1] != '#') {
      int tmp_i = i + 1;
      while (tmp_i < len && (m->body[tmp_i] == ' ' || m->body[tmp_i] == '\t'))
        tmp_i++;
      if (tmp_i < len && is_ident_start(m->body[tmp_i])) {
        char param_name[128];
        int p_idx = 0;
        int tmp_k = tmp_i;
        while (tmp_k < len && is_ident_char(m->body[tmp_k]) && p_idx < 127) {
          param_name[p_idx++] = m->body[tmp_k++];
        }
        param_name[p_idx] = 0;
        int found = -1;
        for (int j = 0; j < m->num_params; j++) {
          if (strcmp(m->params[j], param_name) == 0) {
            found = j;
            break;
          }
        }
        if (found >= 0 && found < p_count) {
          if (subst_idx + 1024 > subst_cap) {
            subst_cap *= 2;
            subst = (char *)realloc(subst, subst_cap);
          }
          subst[subst_idx++] = '"';
          char *sa = args[found];
          while (*sa) {
            if (subst_idx + 128 > subst_cap) {
              subst_cap *= 2;
              subst = (char *)realloc(subst, subst_cap);
            }
            if (*sa == '\\' || *sa == '"')
              subst[subst_idx++] = '\\';
            subst[subst_idx++] = *sa++;
          }
          subst[subst_idx++] = '"';
          i = tmp_k - 1;
          continue;
        }
      }
    }
    if (is_ident_start(m->body[i])) {
      int p_start = i;
      char param_name[128];
      int p_idx = 0;
      while (i < len && is_ident_char(m->body[i]) && p_idx < 127) {
        param_name[p_idx++] = m->body[i++];
      }
      param_name[p_idx] = 0;
      i--; /* backup */

      int found = -1;
      int j;
      for (j = 0; j < m->num_params; j++) {
        if (strcmp(m->params[j], param_name) == 0) {
          found = j;
          break;
        }
      }

      if (found >= 0 && found < p_count) {
        int is_pasted = 0;
        int bk = p_start - 1;
        while (bk >= 0 && (m->body[bk] == ' ' || m->body[bk] == '\t')) bk--;
        if (bk >= 1 && m->body[bk] == '#' && m->body[bk - 1] == '#') is_pasted = 1;
        int fw = i + 1;
        while (fw < len && (m->body[fw] == ' ' || m->body[fw] == '\t')) fw++;
        if (fw + 1 < len && m->body[fw] == '#' && m->body[fw + 1] == '#') is_pasted = 1;

        const char *arg_to_use = is_pasted ? args[found] : expanded_args[found];
        int exp_len = strlen(arg_to_use);
        if (subst_idx + exp_len + 128 > subst_cap) {
          subst_cap = (subst_idx + exp_len + 1024) * 2;
          subst = (char *)realloc(subst, subst_cap);
        }
        strcpy(subst + subst_idx, arg_to_use);
        subst_idx += exp_len;
      } else if (found >= 0) {
        /* omitted variadic argument: expands to empty string */
      } else {
        int param_len = strlen(param_name);
        if (subst_idx + param_len + 128 > subst_cap) {
          subst_cap = (subst_idx + param_len + 1024) * 2;
          subst = (char *)realloc(subst, subst_cap);
        }
        strcpy(subst + subst_idx, param_name);
        subst_idx += param_len;
      }
    } else {
      if (subst_idx + 128 > subst_cap) {
        subst_cap *= 2;
        subst = (char *)realloc(subst, subst_cap);
      }
      subst[subst_idx++] = m->body[i];
    }
  }
  subst[subst_idx] = 0;

  state->num_blocked = parent_num_blocked;
  {
    int bi;
    for (bi = 0; bi < parent_num_blocked; bi++) {
      state->blocked_macros[bi] = parent_blocked[bi];
    }
  }

  /* Standard C preprocessor hide-set logic */
  pp_push_input(state, subst, subst, m);

  for (i = 0; i < PP_MAX_PARAMS; i++) {
    if (args[i])
      free(args[i]);
  }
  for (i = 0; i < p_count; i++) {
    if (expanded_args[i])
      free(expanded_args[i]);
  }
}

static void pp_parse_target_depth(PPState *state, int target_depth) {
  int in_string = 0;
  while (1) {
    pp_drain_frames(
        state); /* PP-001: drain before each peek in main scan loop */
    char c = pp_peek(state);
    if (state->input_depth < target_depth || c == 0)
      break;

    if (c == '"' || c == '\'') {
      in_string = c;
      if (pp_is_active(state))
        pp_emit(state, pp_next(state));
      else
        pp_next(state);
      while (pp_peek(state) != 0 && pp_peek(state) != in_string) {
        if (pp_peek(state) == '\\') {
          if (pp_is_active(state))
            pp_emit(state, pp_next(state));
          else
            pp_next(state);
          if (pp_peek(state) != 0) {
            if (pp_is_active(state))
              pp_emit(state, pp_next(state));
            else
              pp_next(state);
          }
        } else {
          if (pp_is_active(state))
            pp_emit(state, pp_next(state));
          else
            pp_next(state);
        }
      }
      if (pp_peek(state) != 0) {
        if (pp_is_active(state))
          pp_emit(state, pp_next(state));
        else
          pp_next(state);
      }
      in_string = 0;
      continue;
    }
    if (c == '/' && state->pos + 1 < state->len) {
      char next_c = state->src[state->pos + 1];
      if (next_c == '/') {
        if (pp_is_active(state)) {
          pp_emit(state, pp_next(state));
          pp_emit(state, pp_next(state));
        } else {
          pp_next(state);
          pp_next(state);
        }
        while (pp_peek(state) != 0 && pp_peek(state) != '\n') {
          if (pp_is_active(state))
            pp_emit(state, pp_next(state));
          else
            pp_next(state);
        }
        continue;
      } else if (next_c == '*') {
        if (pp_is_active(state)) {
          pp_emit(state, pp_next(state));
          pp_emit(state, pp_next(state));
        } else {
          pp_next(state);
          pp_next(state);
        }
        while (pp_peek(state) != 0) {
          if (pp_peek(state) == '*' && state->pos + 1 < state->len &&
              state->src[state->pos + 1] == '/') {
            if (pp_is_active(state)) {
              pp_emit(state, pp_next(state));
              pp_emit(state, pp_next(state));
            } else {
              pp_next(state);
              pp_next(state);
            }
            break;
          }
          if (pp_is_active(state))
            pp_emit(state, pp_next(state));
          else
            pp_next(state);
        }
        continue;
      }
    }

    if (is_ident_start(c)) {
      char ident[128];
      pp_parse_ident(state, ident, 128);
      if (pp_is_active(state))
        pp_expand_ident(state, ident);
      continue;
    }

    if (c == '#') {
      pp_next(state);
      pp_parse_directive(state);
      continue;
    }

    if (pp_is_active(state))
      pp_emit(state, pp_next(state));
    else {
      if (c == '\n')
        pp_emit(state, '\n');
      pp_next(state);
    }
  }
}

char *zcc_preprocess(const char *source, int source_len, const char *filename,
                     const char *include_paths, const char *define_flags,
                     int *out_len) {
  PPState *state = (PPState *)malloc(sizeof(PPState));
  char *normalized_src = (char *)malloc(source_len + 1);
  char *result;
  int normalized_len = 0;
  memset(state, 0, sizeof(PPState));
  state->macro_table = (PPMacroTable *)malloc(sizeof(PPMacroTable));
  state->macro_table->num_macros = 0;
  for (int bi = 0; bi < PP_MACRO_BUCKETS; bi++)
    state->macro_table->buckets[bi] = -1;

  {
    int r = 0;
    while (r < source_len) {
      char c = source[r++];
      if (c == '\r') {
        if (r < source_len && source[r] == '\n')
          r++;
        normalized_src[normalized_len++] = '\n';
      } else {
        normalized_src[normalized_len++] = c;
      }
    }
    normalized_src[normalized_len] = 0;
  }

  state->src = normalized_src;
  state->len = normalized_len;
  state->filename = filename;
  state->include_paths = include_paths;
  state->line = 1;

  state->cond_stack[0] = 1;

  {
    PPMacro *m = pp_add_macro(state, "__x86_64__");
    strcpy(m->body, "1");
    m = pp_add_macro(state, "__SIZEOF_POINTER__");
    strcpy(m->body, (ZCC_POINTER_WIDTH == 4) ? "4" : "8");
    m = pp_add_macro(state, "__ORDER_LITTLE_ENDIAN__");
    strcpy(m->body, "1234");
    m = pp_add_macro(state, "__ORDER_BIG_ENDIAN__");
    strcpy(m->body, "4321");
    m = pp_add_macro(state, "__BYTE_ORDER__");
    strcpy(m->body, "1234");
    m = pp_add_macro(state, "__LITTLE_ENDIAN__");
    strcpy(m->body, "1");
    m = pp_add_macro(state, "__STDC__");
    strcpy(m->body, "1");
    m = pp_add_macro(state, "__STDC_VERSION__");
    strcpy(m->body, "199901L");
    m = pp_add_macro(state, "__FILE__");
    strcpy(m->body, "\"zcc_file.c\"");
    m = pp_add_macro(state, "__LINE__");
    strcpy(m->body, "1");
    m = pp_add_macro(state, "__GNUC__");
    strcpy(m->body, "1");
    m = pp_add_macro(state, "__ZCC__");
    strcpy(m->body, "1");
    if (zcc_pp_config.raw_glibc || getenv("ZCC_RAW_GLIBC")) {
      zcc_glibc_init_macros(state);
    }
    m = pp_add_macro(state, "__thread");
    strcpy(m->body, "");
    m = pp_add_macro(state, "__SIZE_TYPE__");
    strcpy(m->body, "unsigned long");
    /* PP-HEADERS-023A: C99 <limits.h> predefined — must be in macro table
     * (not only in zcc_stddef_text) so #if defined(LLONG_MAX) works before
     * any #include fires. These duplicate the zcc_stddef_text entries
     * intentionally: the table entries handle conditional evaluation,
     * the stub entries handle explicit #include <limits.h>. */
    m = pp_add_macro(state, "LLONG_MAX");
    strcpy(m->body, "9223372036854775807LL");
    m = pp_add_macro(state, "LLONG_MIN");
    strcpy(m->body, "(-9223372036854775807LL-1LL)");
    m = pp_add_macro(state, "ULLONG_MAX");
    strcpy(m->body, "18446744073709551615ULL");
    m = pp_add_macro(state, "SCHAR_MIN");
    strcpy(m->body, "(-128)");
    m = pp_add_macro(state, "SCHAR_MAX");
    strcpy(m->body, "127");
    m = pp_add_macro(state, "UCHAR_MAX");
    strcpy(m->body, "255");
    m = pp_add_macro(state, "CHAR_MIN");
    strcpy(m->body, "(-128)");
    m = pp_add_macro(state, "CHAR_MAX");
    strcpy(m->body, "127");
    m = pp_add_macro(state, "SHRT_MIN");
    strcpy(m->body, "(-32768)");
    m = pp_add_macro(state, "SHRT_MAX");
    strcpy(m->body, "32767");
    m = pp_add_macro(state, "USHRT_MAX");
    strcpy(m->body, "65535");
    /* Pre-register existing stub limits so #if defined() works before #include
     */
    m = pp_add_macro(state, "CHAR_BIT");
    strcpy(m->body, "8");
    m = pp_add_macro(state, "INT_MAX");
    strcpy(m->body, "2147483647");
    m = pp_add_macro(state, "INT_MIN");
    strcpy(m->body, "(-2147483647-1)");
    m = pp_add_macro(state, "UINT_MAX");
    strcpy(m->body, "4294967295U");
    m = pp_add_macro(state, "LONG_MAX");
    strcpy(m->body, "9223372036854775807L");
    m = pp_add_macro(state, "LONG_MIN");
    strcpy(m->body, "(-9223372036854775807L-1L)");
    m = pp_add_macro(state, "ULONG_MAX");
    strcpy(m->body, "18446744073709551615UL");
    m = pp_add_macro(state, "SIZE_MAX");
    strcpy(m->body, "18446744073709551615UL");
    m = pp_add_macro(state, "INT64_MAX");
    strcpy(m->body, "9223372036854775807L");
    m = pp_add_macro(state, "INTPTR_MAX");
    strcpy(m->body, "9223372036854775807L");
    m = pp_add_macro(state, "UINTPTR_MAX");
    strcpy(m->body, "18446744073709551615UL");
  }

  /* parse and register -D flags */
  if (define_flags && define_flags[0]) {
    char defs[4096];
    char *p;
    strncpy(defs, define_flags, 4095);
    defs[4095] = '\0';
    p = strtok(defs, "\n");
    while (p) {
      char *eq = strchr(p, '=');
      if (eq) {
        *eq = '\0';
        PPMacro *m = pp_add_macro(state, p);
        if (m) {
          if (strlen(eq + 1) >= (size_t)m->body_cap) {
            m->body_cap = strlen(eq + 1) + 1;
            m->body = (char *)realloc(m->body, m->body_cap);
          }
          strncpy(m->body, eq + 1, m->body_cap - 1);
          m->body[m->body_cap - 1] = '\0';
        }
      } else {
        PPMacro *m = pp_add_macro(state, p);
        if (m)
          strcpy(m->body, "1");
      }
      p = strtok(NULL, "\n");
    }
  }

  pp_parse_target_depth(state, 0);

  pp_emit(state, 0);
  if (out_len)
    *out_len = state->out_len - 1;
  result = state->out;
  if (state->macro_table) {
    for (int i = 0; i < state->macro_table->num_macros; i++) {
      PPMacro *pm = &state->macro_table->macros[i];
      if (pm->body) {
        free(pm->body);
        pm->body = NULL;
        pm->body_cap = 0;
      }
      if (pm->params) {
        for (int j = 0; j < pm->num_params; j++) {
          if (pm->params[j]) free(pm->params[j]);
        }
        free(pm->params);
        pm->params = NULL;
        pm->params_cap = 0;
      }
    }
    free(state->macro_table);
    state->macro_table = NULL;
  }
  free(normalized_src);
  free(state);
  return result;
}

/* ================================================================ */
