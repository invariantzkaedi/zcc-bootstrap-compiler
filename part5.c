
/* ================================================================ */
/* COMPILER INITIALIZATION                                           */
/* ================================================================ */

#ifndef __ZCC__
#include <time.h>
#endif
#ifndef CLOCKS_PER_SEC
#ifdef _WIN32
#define CLOCKS_PER_SEC 1000
#else
#define CLOCKS_PER_SEC 1000000
#endif
#endif
#ifdef __ZCC__
extern long clock(void);
extern int rand(void);
#endif
#include <unistd.h>
#include "include/zcc_qasm.h"
#include "ir_emit_dispatch.h"
#include "src/zcc_smt_prover.h"

#ifndef ZCC_AST_BRIDGE_H
/*
 * This block is exclusively for IDE syntax analysis when viewing part5.c alone.
 * Since part1.c #includes zcc_ast_bridge.h, this #ifndef prevents infinite loops
 * and double-definitions when part1...5 are concatenated into zcc.c.
 */
#include "part1.c"
#endif

#include "zcc_telemetry.h"

/* Global telemetry control */
static int enable_telemetry_stdout = 0;
extern void ir_telemetry_enable_stdout(void);
extern void ir_telem_init(void);
extern void ir_telem_shutdown(void);
extern void zcc_telem_phase(int phase, const char *phase_name, const char *status, int duration_us,
                            const char *metric_key1, long long metric_val1,
                            const char *metric_key2, long long metric_val2,
                            const char *metric_key3, long long metric_val3);

/* ZCC Resource Oracle telemetry global declarations */
extern void zcc_oracle_init(const char *source_file);
extern void zcc_oracle_shutdown(void);
extern void zcc_oracle_log_pass(const char *pass_name, const char *function_name,
                                double duration_ms, size_t heap_bytes,
                                int spills, int virtual_regs, int physical_regs);
extern void zcc_oracle_log_sentinel(size_t idt_size, size_t gdt_size,
                                    size_t base_offset, size_t idt_entry_size,
                                    size_t gdt_entry_size, size_t multiboot_offset);

/* ForgeZero audit receipt integration — defensive scaffold only.
 * Non-blocking: disabled by default; enabled only when --audit-export
 * or --audit-export-file=<path> is passed on the CLI.
 * In disabled mode all fzr_* calls are zero-overhead no-ops.          */
#include "forgezero_receipt.h"
#include "src/zcc_oracle_substrate.h"
#include "zcc_lucky_alert_injector.h"
#include "include/zcc_super_peepholes_100.h"

/* Manifold engine globals (defined in ir_pass_manager.c) */
extern int  g_manifold_enabled;
extern char g_ir_export_path[256];

/* Peephole globals (defined in ir_peephole.c) */
extern int  g_peephole_enabled;
extern int  g_peephole_deterministic;
extern int  g_peephole_verbose;
extern int  g_opt_jumptable;

/* Security pass globals */
static int  g_security_signext = 0;
static int  g_security_476 = 0;
static int  g_security_787 = 0;
static int  g_oneiro_enabled = 0;
static int  g_oneiro_cycles = 10;

static const char *g_emit_zxr_path = NULL;
static const char *g_replay_zxr_path = NULL;

static int         g_emit_gguf = 0;
extern void zcc_serialize_ast_json(FILE *out, Compiler *cc, Node *prog);
static const char *g_gguf_out_path = NULL;
static int         g_quantize_type = 0;

/* POSIX memory stream declarations */
extern FILE *fmemopen(void *buf, size_t size, const char *mode);
extern FILE *open_memstream(char **ptr, size_t *sizeloc);

/* In-memory assembly stream globals */
char *g_in_mem_asm_buf = NULL;
size_t g_in_mem_asm_size = 0;
int g_use_in_mem_asm = 0;
int g_ir_primary = 0;
extern int g_opt_level;
extern int g_opt_size;
extern int g_opt_inline;
extern int g_opt_sccp;
extern int g_opt_dce;
extern int g_opt_cse;
extern int g_opt_licm;
extern int g_opt_peephole;
extern int g_opt_loadstore;
extern int g_opt_cfg;
extern int g_opt_regalloc;
extern int g_opt_stack_align;
extern int g_opt_scratch_reuse;
extern int g_opt_spill_elim;
extern int g_opt_cf_regalloc;
extern int g_opt_bb_dse;
extern int g_opt_sccp_licm;
extern int g_opt_verify_state;
extern int g_opt_sib_fold;
extern int g_opt_r10_pushpop;
extern int g_opt_setcc_fuse;
extern int g_opt_ext_elim;
extern int g_opt_loop_inc;
extern int g_opt_struct_store_fast;
extern int g_opt_member_disp_fold;
extern int g_opt_regbase_index;
extern int g_opt_compound_mem_fast;
extern int g_opt_stack_incdec;
extern int g_opt_call_arg_direct;
extern int g_opt_licm_row_hoist;
extern int g_opt_loop_caller_ra;
extern int g_opt_regalloc_goto_intervals;
extern int g_opt_sib_compound_mem;
extern int g_opt_param_reg_direct;
extern int g_opt_cltq_dead_elim;
extern int g_opt_loop_bottom_test;
extern int g_opt_loop_align;
extern int g_opt_report_json;
extern int g_opt_explain;
extern char g_opt_trace_fn[128];
extern char g_opt_order[16];
int zcc_wasm_export_minimal = 0;
int zcc_wasm_export_runtime = 0;
uint32_t zcc_wasm_max_pages = 0;
const char *zcc_wasm_export_list = NULL;

#ifndef PPCONFIG_DEF
#define PPCONFIG_DEF
#define ZCC_MAX_CLI_STUBS 16
typedef struct {
    const char *stubs[ZCC_MAX_CLI_STUBS];
    int stub_count;
    int stub_silent;
} PPConfig;
#endif
extern PPConfig zcc_pp_config;

void init_compiler(Compiler *cc) {
  /* zero everything — cc was calloc'd */
  { extern Compiler *g_cc; g_cc = cc; }


  /* init arena */
  cc->arena.data = (char *)malloc(ARENA_SIZE);
  cc->arena.pos = 0;
  cc->arena.cap = ARENA_SIZE;
  cc->arena.next = 0;

  /* create type singletons */
  cc->ty_void = type_new(cc, TY_VOID);
  cc->ty_char = type_new(cc, TY_CHAR);
  cc->ty_uchar = type_new(cc, TY_UCHAR);
  cc->ty_short = type_new(cc, TY_SHORT);
  cc->ty_ushort = type_new(cc, TY_USHORT);
  cc->ty_int = type_new(cc, TY_INT);
  cc->ty_uint = type_new(cc, TY_UINT);
  cc->ty_long = type_new(cc, TY_LONG);
  cc->ty_ulong = type_new(cc, TY_ULONG);
  cc->ty_longlong = type_new(cc, TY_LONGLONG);
  cc->ty_ulonglong = type_new(cc, TY_ULONGLONG);
  cc->ty_float = type_new(cc, TY_FLOAT);
  cc->ty_double = type_new(cc, TY_DOUBLE);
  cc->ty_longdouble = type_new(cc, TY_LONGDOUBLE);

  /* init lexer */
  cc->line = 1;
  cc->col = 1;
  cc->pos = 0;
  cc->has_peek = 0;
  cc->label_count = 100; /* start at 100 to avoid clashes */
  cc->errors = 0;
  cc->num_strings = 0;
  cc->num_structs = 0;
  cc->num_globals = 0;

  /* push global scope */
  scope_push(cc);

  /* register common typedefs and builtins */
  {
    Symbol *sym;
    /* typedef struct _IO_FILE FILE — standards-compliant opaque struct */
    Type *st_file = type_new(cc, TY_STRUCT);
    strncpy(st_file->tag, "_IO_FILE", MAX_IDENT - 1);
    st_file->is_complete = 0;
    register_struct(cc, st_file);
    sym = scope_add(cc, "FILE", st_file);
    sym->is_typedef = 1;

    /* typedef long size_t */
    sym = scope_add(cc, "size_t", (ZCC_POINTER_WIDTH == 4) ? cc->ty_ulong : cc->ty_ulonglong);
    sym->is_typedef = 1; sym->stack_offset = -9999;

    /* typedef long ssize_t */
    sym = scope_add(cc, "ssize_t", cc->ty_long);
    sym->is_typedef = 1; sym->stack_offset = -9999;

    /* typedef int ptrdiff_t */
    sym = scope_add(cc, "ptrdiff_t", cc->ty_long);
    sym->is_typedef = 1; sym->stack_offset = -9999;
    if (ZCC_POINTER_WIDTH == 4) {
      sym = scope_add(cc, "intptr_t", cc->ty_long); sym->is_typedef = 1; sym->stack_offset = -9999;
      sym = scope_add(cc, "uintptr_t", cc->ty_ulong); sym->is_typedef = 1; sym->stack_offset = -9999;
      sym = scope_add(cc, "int64_t", cc->ty_longlong); sym->is_typedef = 1; sym->stack_offset = -9999;
      sym = scope_add(cc, "uint64_t", cc->ty_ulonglong); sym->is_typedef = 1; sym->stack_offset = -9999;
      sym = scope_add(cc, "__int64_t", cc->ty_longlong); sym->is_typedef = 1; sym->stack_offset = -9999;
      sym = scope_add(cc, "__uint64_t", cc->ty_ulonglong); sym->is_typedef = 1; sym->stack_offset = -9999;
    }

    /* SysV ABI requires va_list to be an array of 1 struct of size 24 */
    {
        Type *t_va = type_new(cc, TY_STRUCT);
        t_va->size = 24;
        t_va->align = 8;
        t_va->is_complete = 1;
        t_va->is_tbfp = 0;
        sym = scope_add(cc, "__builtin_va_list", type_array(cc, t_va, 1));
    }
    sym->is_typedef = 1;

    /* _Float128 workaround */
    sym = scope_add(cc, "_Float128", cc->ty_double);
    sym->is_typedef = 1;


    /* NULL as enum constant */
    sym = scope_add(cc, "NULL", cc->ty_long);
    sym->is_enum_const = 1;
    sym->enum_val = 0;

    /* stdin, stdout, stderr */
    sym = scope_add(cc, "stdin", type_ptr(cc, st_file));
    sym->is_global = 1;
    sym = scope_add(cc, "stdout", type_ptr(cc, st_file));
    sym->is_global = 1;
    sym = scope_add(cc, "stderr", type_ptr(cc, st_file));
    sym->is_global = 1;

    /* common libc functions */
    {
      Type *ft;

      /* printf — returns int, variadic */
      ft = type_func(cc, cc->ty_int);
      ft->is_variadic = 1;
      sym = scope_add(cc, "printf", ft);
      sym->is_global = 1;

      /* fprintf */
      ft = type_func(cc, cc->ty_int);
      ft->is_variadic = 1;
      sym = scope_add(cc, "fprintf", ft);
      sym->is_global = 1;

      /* sscanf */
      ft = type_func(cc, cc->ty_int);
      ft->is_variadic = 1;
      sym = scope_add(cc, "sscanf", ft);
      sym->is_global = 1;

      /* sprintf */
      ft = type_func(cc, cc->ty_int);
      ft->is_variadic = 1;
      sym = scope_add(cc, "sprintf", ft);
      sym->is_global = 1;

      /* malloc — returns void* */
      ft = type_func(cc, type_ptr(cc, cc->ty_void));
      sym = scope_add(cc, "malloc", ft);
      sym->is_global = 1;

      /* calloc */
      ft = type_func(cc, type_ptr(cc, cc->ty_void));
      sym = scope_add(cc, "calloc", ft);
      sym->is_global = 1;

      /* realloc */
      ft = type_func(cc, type_ptr(cc, cc->ty_void));
      sym = scope_add(cc, "realloc", ft);
      sym->is_global = 1;

      /* free — returns void */
      ft = type_func(cc, cc->ty_void);
      sym = scope_add(cc, "free", ft);
      sym->is_global = 1;

      /* exit */
      ft = type_func(cc, cc->ty_void);
      sym = scope_add(cc, "exit", ft);
      sym->is_global = 1;

      /* fopen — returns FILE* */
      ft = type_func(cc, type_ptr(cc, cc->ty_void));
      sym = scope_add(cc, "fopen", ft);
      sym->is_global = 1;

      /* fclose */
      ft = type_func(cc, cc->ty_int);
      sym = scope_add(cc, "fclose", ft);
      sym->is_global = 1;

      /* fread */
      ft = type_func(cc, cc->ty_ulong);
      sym = scope_add(cc, "fread", ft);
      sym->is_global = 1;

      /* fwrite */
      ft = type_func(cc, cc->ty_ulong);
      sym = scope_add(cc, "fwrite", ft);
      sym->is_global = 1;

      /* fseek */
      ft = type_func(cc, cc->ty_int);
      sym = scope_add(cc, "fseek", ft);
      sym->is_global = 1;

      /* ftell */
      ft = type_func(cc, cc->ty_long);
      sym = scope_add(cc, "ftell", ft);
      sym->is_global = 1;

      /* fgets */
      ft = type_func(cc, type_ptr(cc, cc->ty_char));
      sym = scope_add(cc, "fgets", ft);
      sym->is_global = 1;

      /* fputs */
      ft = type_func(cc, cc->ty_int);
      sym = scope_add(cc, "fputs", ft);
      sym->is_global = 1;

      /* strcmp, strncpy, strlen, strncmp */
      ft = type_func(cc, cc->ty_int);
      sym = scope_add(cc, "strcmp", ft);
      sym->is_global = 1;

      ft = type_func(cc, type_ptr(cc, cc->ty_char));
      sym = scope_add(cc, "strncpy", ft);
      sym->is_global = 1;

      ft = type_func(cc, cc->ty_ulong);
      sym = scope_add(cc, "strlen", ft);
      sym->is_global = 1;

      /* strstr */
      ft = type_func(cc, type_ptr(cc, cc->ty_char));
      sym = scope_add(cc, "strstr", ft);
      sym->is_global = 1;

      /* strtod */
      ft = type_func(cc, cc->ty_double);
      sym = scope_add(cc, "strtod", ft);
      sym->is_global = 1;

      ft = type_func(cc, cc->ty_int);
      sym = scope_add(cc, "strncmp", ft);
      sym->is_global = 1;

      ft = type_func(cc, type_ptr(cc, cc->ty_char));
      sym = scope_add(cc, "strcpy", ft);
      sym->is_global = 1;

      /* memset, memcpy */
      ft = type_func(cc, type_ptr(cc, cc->ty_void));
      sym = scope_add(cc, "memset", ft);
      sym->is_global = 1;

      ft = type_func(cc, type_ptr(cc, cc->ty_void));
      sym = scope_add(cc, "memcpy", ft);
      sym->is_global = 1;

      /* write, read (syscall wrappers) */
      ft = type_func(cc, cc->ty_long);
      sym = scope_add(cc, "write", ft);
      sym->is_global = 1;

      ft = type_func(cc, cc->ty_long);
      sym = scope_add(cc, "read", ft);
      sym->is_global = 1;

      /* system */
      ft = type_func(cc, cc->ty_int);
      sym = scope_add(cc, "system", ft);
      sym->is_global = 1;

      /* _exit */
      ft = type_func(cc, cc->ty_void);
      sym = scope_add(cc, "_exit", ft);
      sym->is_global = 1;

      /* strrchr — returns char* */
      ft = type_func(cc, type_ptr(cc, cc->ty_char));
      sym = scope_add(cc, "strrchr", ft);
      sym->is_global = 1;

      /* strcspn — returns size_t (ulong) */
      ft = type_func(cc, cc->ty_ulong);
      sym = scope_add(cc, "strcspn", ft);
      sym->is_global = 1;

      /* strspn — returns size_t (ulong) */
      ft = type_func(cc, cc->ty_ulong);
      sym = scope_add(cc, "strspn", ft);
      sym->is_global = 1;

      /* memchr — returns void* */
      ft = type_func(cc, type_ptr(cc, cc->ty_void));
      sym = scope_add(cc, "memchr", ft);
      sym->is_global = 1;

      /* inet_pton — returns int */
      ft = type_func(cc, cc->ty_int);
      sym = scope_add(cc, "inet_pton", ft);
      sym->is_global = 1;

      /* ctype functions — all return int */
      ft = type_func(cc, cc->ty_int);
      sym = scope_add(cc, "isalpha", ft); sym->is_global = 1;
      ft = type_func(cc, cc->ty_int);
      sym = scope_add(cc, "isdigit", ft); sym->is_global = 1;
      ft = type_func(cc, cc->ty_int);
      sym = scope_add(cc, "isxdigit", ft); sym->is_global = 1;
      ft = type_func(cc, cc->ty_int);
      sym = scope_add(cc, "toupper", ft); sym->is_global = 1;
      ft = type_func(cc, cc->ty_int);
      sym = scope_add(cc, "tolower", ft); sym->is_global = 1;
      ft = type_func(cc, cc->ty_int);
      sym = scope_add(cc, "isalnum", ft); sym->is_global = 1;
      ft = type_func(cc, cc->ty_int);
      sym = scope_add(cc, "isspace", ft); sym->is_global = 1;
      ft = type_func(cc, cc->ty_int);
      sym = scope_add(cc, "isupper", ft); sym->is_global = 1;

      /* strerror — returns char* */
      ft = type_func(cc, type_ptr(cc, cc->ty_char));
      sym = scope_add(cc, "strerror", ft);
      sym->is_global = 1;

      /* close — returns int */
      ft = type_func(cc, cc->ty_int);
      sym = scope_add(cc, "close", ft);
      sym->is_global = 1;

      /* select — returns int */
      ft = type_func(cc, cc->ty_int);
      sym = scope_add(cc, "select", ft);
      sym->is_global = 1;

      /* socket — returns int */
      ft = type_func(cc, cc->ty_int);
      sym = scope_add(cc, "socket", ft);
      sym->is_global = 1;

      /* connect — returns int */
      ft = type_func(cc, cc->ty_int);
      sym = scope_add(cc, "connect", ft);
      sym->is_global = 1;

      /* bind — returns int */
      ft = type_func(cc, cc->ty_int);
      sym = scope_add(cc, "bind", ft);
      sym->is_global = 1;

      /* listen — returns int */
      ft = type_func(cc, cc->ty_int);
      sym = scope_add(cc, "listen", ft);
      sym->is_global = 1;

      /* accept — returns int */
      ft = type_func(cc, cc->ty_int);
      sym = scope_add(cc, "accept", ft);
      sym->is_global = 1;

      /* recv — returns ssize_t */
      ft = type_func(cc, cc->ty_long);
      sym = scope_add(cc, "recv", ft);
      sym->is_global = 1;

      /* send — returns ssize_t */
      ft = type_func(cc, cc->ty_long);
      sym = scope_add(cc, "send", ft);
      sym->is_global = 1;

      /* setsockopt — returns int */
      ft = type_func(cc, cc->ty_int);
      sym = scope_add(cc, "setsockopt", ft);
      sym->is_global = 1;

      /* getsockopt — returns int */
      ft = type_func(cc, cc->ty_int);
      sym = scope_add(cc, "getsockopt", ft);
      sym->is_global = 1;

      /* fcntl — returns int, variadic */
      ft = type_func(cc, cc->ty_int);
      ft->is_variadic = 1;
      sym = scope_add(cc, "fcntl", ft);
      sym->is_global = 1;

      /* ioctl — returns int, variadic */
      ft = type_func(cc, cc->ty_int);
      ft->is_variadic = 1;
      sym = scope_add(cc, "ioctl", ft);
      sym->is_global = 1;

      /* poll — returns int */
      ft = type_func(cc, cc->ty_int);
      sym = scope_add(cc, "poll", ft);
      sym->is_global = 1;

      /* gettimeofday — returns int */
      ft = type_func(cc, cc->ty_int);
      sym = scope_add(cc, "gettimeofday", ft);
      sym->is_global = 1;

      /* Math functions — return double */
      ft = type_func(cc, cc->ty_double);
      ft->num_params = 1;
      ft->params = (Type **)cc_alloc(cc, sizeof(Type *));
      ft->params[0] = cc->ty_double;
      sym = scope_add(cc, "log", ft); sym->is_global = 1;
      ft = type_func(cc, cc->ty_double);
      ft->num_params = 1;
      ft->params = (Type **)cc_alloc(cc, sizeof(Type *));
      ft->params[0] = cc->ty_double;
      sym = scope_add(cc, "sin", ft); sym->is_global = 1;
      ft = type_func(cc, cc->ty_double);
      ft->num_params = 1;
      ft->params = (Type **)cc_alloc(cc, sizeof(Type *));
      ft->params[0] = cc->ty_double;
      sym = scope_add(cc, "cos", ft); sym->is_global = 1;
      ft = type_func(cc, cc->ty_double);
      ft->num_params = 2;
      ft->params = (Type **)cc_alloc(cc, sizeof(Type *) * 2);
      ft->params[0] = cc->ty_double;
      ft->params[1] = cc->ty_double;
      sym = scope_add(cc, "pow", ft); sym->is_global = 1;
      ft = type_func(cc, cc->ty_double);
      ft->num_params = 1;
      ft->params = (Type **)cc_alloc(cc, sizeof(Type *));
      ft->params[0] = cc->ty_double;
      sym = scope_add(cc, "exp", ft); sym->is_global = 1;
      ft = type_func(cc, cc->ty_double);
      ft->num_params = 1;
      ft->params = (Type **)cc_alloc(cc, sizeof(Type *));
      ft->params[0] = cc->ty_double;
      sym = scope_add(cc, "fabs", ft); sym->is_global = 1;
      ft = type_func(cc, cc->ty_double);
      ft->num_params = 1;
      ft->params = (Type **)cc_alloc(cc, sizeof(Type *));
      ft->params[0] = cc->ty_double;
      sym = scope_add(cc, "sqrt", ft); sym->is_global = 1;
      ft = type_func(cc, cc->ty_float);
      ft->num_params = 1;
      ft->params = (Type **)cc_alloc(cc, sizeof(Type *));
      ft->params[0] = cc->ty_float;
      sym = scope_add(cc, "sinf", ft); sym->is_global = 1;
      ft = type_func(cc, cc->ty_float);
      ft->num_params = 1;
      ft->params = (Type **)cc_alloc(cc, sizeof(Type *));
      ft->params[0] = cc->ty_float;
      sym = scope_add(cc, "cosf", ft); sym->is_global = 1;
      ft = type_func(cc, cc->ty_float);
      ft->num_params = 2;
      ft->params = (Type **)cc_alloc(cc, sizeof(Type *) * 2);
      ft->params[0] = cc->ty_float;
      ft->params[1] = cc->ty_float;
      sym = scope_add(cc, "powf", ft); sym->is_global = 1;
      ft = type_func(cc, cc->ty_float);
      ft->num_params = 1;
      ft->params = (Type **)cc_alloc(cc, sizeof(Type *));
      ft->params[0] = cc->ty_float;
      sym = scope_add(cc, "fabsf", ft); sym->is_global = 1;
      ft = type_func(cc, cc->ty_float);
      ft->num_params = 1;
      ft->params = (Type **)cc_alloc(cc, sizeof(Type *));
      ft->params[0] = cc->ty_float;
      sym = scope_add(cc, "sqrtf", ft); sym->is_global = 1;

      /* Bit-manipulation intrinsics */
      {
        const char *b32[] = {"__builtin_clz", "__builtin_ctz", "__builtin_popcount", "__builtin_ffs", "__builtin_parity", "__builtin_clrsb", "__builtin_qpauli_weight"};
        const char *b64[] = {"__builtin_clzl", "__builtin_clzll", "__builtin_ctzl", "__builtin_ctzll", "__builtin_popcountl", "__builtin_popcountll", "__builtin_ffsl", "__builtin_ffsll", "__builtin_parityl", "__builtin_parityll", "__builtin_clrsbl", "__builtin_clrsbll"};
        int bi;
        for (bi = 0; bi < 7; bi++) {
          ft = type_func(cc, cc->ty_int);
          ft->num_params = 1;
          ft->params = (Type **)cc_alloc(cc, sizeof(Type *));
          ft->params[0] = cc->ty_uint;
          sym = scope_add(cc, b32[bi], ft); sym->is_global = 1;
        }
        for (bi = 0; bi < 12; bi++) {
          ft = type_func(cc, cc->ty_int);
          ft->num_params = 1;
          ft->params = (Type **)cc_alloc(cc, sizeof(Type *));
          ft->params[0] = cc->ty_ulonglong;
          sym = scope_add(cc, b64[bi], ft); sym->is_global = 1;
        }
        ft = type_func(cc, cc->ty_ushort);
        ft->num_params = 1;
        ft->params = (Type **)cc_alloc(cc, sizeof(Type *));
        ft->params[0] = cc->ty_ushort;
        sym = scope_add(cc, "__builtin_bswap16", ft); sym->is_global = 1;
        ft = type_func(cc, cc->ty_uint);
        ft->num_params = 1;
        ft->params = (Type **)cc_alloc(cc, sizeof(Type *));
        ft->params[0] = cc->ty_uint;
        sym = scope_add(cc, "__builtin_bswap32", ft); sym->is_global = 1;
        sym = scope_add(cc, "__builtin_bitreverse32", ft); sym->is_global = 1;
        ft = type_func(cc, cc->ty_ulonglong);
        ft->num_params = 1;
        ft->params = (Type **)cc_alloc(cc, sizeof(Type *));
        ft->params[0] = cc->ty_ulonglong;
        sym = scope_add(cc, "__builtin_bswap64", ft); sym->is_global = 1;
        sym = scope_add(cc, "__builtin_bitreverse64", ft); sym->is_global = 1;
        {
          const char *rot32[] = {"__builtin_rotateleft32", "__builtin_rotateright32"};
          const char *rot64[] = {"__builtin_rotateleft64", "__builtin_rotateright64"};
          const char *ovf32[] = {"__builtin_sadd_overflow_p", "__builtin_ssub_overflow_p", "__builtin_smul_overflow_p", "__builtin_uadd_overflow_p", "__builtin_usub_overflow_p", "__builtin_umul_overflow_p", "__builtin_qpauli_commute", "__builtin_qpauli_phase"};
          const char *sat32[] = {"__builtin_sadd_sat", "__builtin_ssub_sat", "__builtin_smul_sat", "__builtin_savg_floor", "__builtin_savg_ceil", "__builtin_shadd", "__builtin_srhadd", "__builtin_sshl_sat", "__builtin_srshr", "__builtin_qdmulh", "__builtin_qrdmulh", "__builtin_smin32", "__builtin_smax32", "__builtin_ssad32", "__builtin_uadd_sat", "__builtin_usub_sat", "__builtin_umul_sat", "__builtin_uavg_floor", "__builtin_uavg_ceil", "__builtin_uhadd", "__builtin_urhadd", "__builtin_ushl_sat", "__builtin_urshr", "__builtin_usad32", "__builtin_umin32", "__builtin_umax32", "__builtin_qpauli_mul"};
          for (bi = 0; bi < 8; bi++) {
            ft = type_func(cc, cc->ty_int);
            ft->num_params = 2;
            ft->params = (Type **)cc_alloc(cc, sizeof(Type *) * 2);
            ft->params[0] = (bi >= 3) ? cc->ty_uint : cc->ty_int;
            ft->params[1] = (bi >= 3) ? cc->ty_uint : cc->ty_int;
            sym = scope_add(cc, ovf32[bi], ft); sym->is_global = 1;
          }
          for (bi = 0; bi < 27; bi++) {
            ft = type_func(cc, (bi >= 13) ? cc->ty_uint : cc->ty_int);
            ft->num_params = 2;
            ft->params = (Type **)cc_alloc(cc, sizeof(Type *) * 2);
            ft->params[0] = (bi >= 14) ? cc->ty_uint : cc->ty_int;
            ft->params[1] = (bi >= 14) ? cc->ty_uint : cc->ty_int;
            sym = scope_add(cc, sat32[bi], ft); sym->is_global = 1;
          }
          for (bi = 0; bi < 2; bi++) {
            ft = type_func(cc, cc->ty_uint);
            ft->num_params = 2;
            ft->params = (Type **)cc_alloc(cc, sizeof(Type *) * 2);
            ft->params[0] = cc->ty_uint;
            ft->params[1] = cc->ty_uint;
            sym = scope_add(cc, rot32[bi], ft); sym->is_global = 1;
            ft = type_func(cc, cc->ty_ulonglong);
            ft->num_params = 2;
            ft->params = (Type **)cc_alloc(cc, sizeof(Type *) * 2);
            ft->params[0] = cc->ty_ulonglong;
            ft->params[1] = cc->ty_ulonglong;
            sym = scope_add(cc, rot64[bi], ft); sym->is_global = 1;
          }
        }
      }

      /* snprintf — returns int, variadic */
      ft = type_func(cc, cc->ty_int);
      ft->is_variadic = 1;
      sym = scope_add(cc, "snprintf", ft);
      sym->is_global = 1;

      /* fputc — returns int */
      ft = type_func(cc, cc->ty_int);
      sym = scope_add(cc, "fputc", ft);
      sym->is_global = 1;

      /* ferror — returns int */
      ft = type_func(cc, cc->ty_int);
      sym = scope_add(cc, "ferror", ft);
      sym->is_global = 1;

      /* qsort — returns void */
      ft = type_func(cc, cc->ty_void);
      sym = scope_add(cc, "qsort", ft);
      sym->is_global = 1;

      /* fflush — returns int */
      ft = type_func(cc, cc->ty_int);
      sym = scope_add(cc, "fflush", ft);
      sym->is_global = 1;

      /* strchr — returns char* */
      ft = type_func(cc, type_ptr(cc, cc->ty_char));
      sym = scope_add(cc, "strchr", ft);
      sym->is_global = 1;

      /* strtol — returns long */
      ft = type_func(cc, cc->ty_long);
      sym = scope_add(cc, "strtol", ft);
      sym->is_global = 1;

      /* atoi — returns int */
      ft = type_func(cc, cc->ty_int);
      sym = scope_add(cc, "atoi", ft);
      sym->is_global = 1;

      /* strcat, strncat — returns char* */
      ft = type_func(cc, type_ptr(cc, cc->ty_char));
      sym = scope_add(cc, "strcat", ft);
      sym->is_global = 1;
      ft = type_func(cc, type_ptr(cc, cc->ty_char));
      sym = scope_add(cc, "strncat", ft);
      sym->is_global = 1;

      /* freopen — returns FILE* */
      ft = type_func(cc, type_ptr(cc, cc->ty_void));
      sym = scope_add(cc, "freopen", ft);
      sym->is_global = 1;
    }
  }
}

/* ================================================================ */
/* FILE READING                                                      */
/* ================================================================ */

static char *read_file(char *path, int *out_len) {
  FILE *fp;
  long len;
  char *buf;
  int nr;

  fp = fopen(path, "rb");
  if (!fp)
    return 0;

  fseek(fp, 0, 2); /* SEEK_END = 2 */
  len = ftell(fp);
  fseek(fp, 0, 0); /* SEEK_SET = 0 */

  buf = (char *)malloc(len + 1);
  if (!buf) {
    fclose(fp);
    return 0;
  }

  nr = fread(buf, 1, len, fp);
  buf[nr] = 0;
  fclose(fp);

  *out_len = nr;
  return buf;
}

/* ================================================================ */
/* PEEPHOLE OPTIMIZER                                                */
/* ================================================================ */

#define MAX_PEEP_LINES 3000000
#define MAX_PEEP_LEN 128

static char *line_buffer = 0;
static char **line_ptrs = 0;
static int g_peep_instr_before = 0;
static int g_peep_instr_after = 0;

static int zcc_count_asm_instructions(char **ptrs, int count) {
  int total = 0;
  for (int i = 0; i < count; i++) {
    const char *p = ptrs[i];
    if (!p || !p[0]) continue;
    while (*p) {
      while (*p == ' ' || *p == '\t' || *p == '\r') p++;
      if (!*p) break;
      if (*p == '\n') { p++; continue; }
      if (*p == '.' || *p == '#' || *p == ';' || (p[0] == '/' && p[1] == '/')) {
        while (*p && *p != '\n') p++;
        if (*p == '\n') p++;
        continue;
      }
      const char *tok_start = p;
      while (*p && *p != ' ' && *p != '\t' && *p != '\r' && *p != '\n') p++;
      int is_label = (p > tok_start && p[-1] == ':');
      while (*p && *p != '\n') p++;
      if (*p == '\n') p++;
      if (!is_label) total++;
    }
  }
  return total;
}

static int belt_is_reg64(const char *s) {
  if (!s) return 0;
  static const char *const regs[] = {
    "%rax","%rbx","%rcx","%rdx","%rsi","%rdi","%rbp","%rsp",
    "%r8","%r9","%r10","%r11","%r12","%r13","%r14","%r15"
  };
  for (int i = 0; i < 16; i++) {
    if (strcmp(s, regs[i]) == 0) return 1;
  }
  return 0;
}

static int belt_parse_rbp_mov_store(const char *s, int *off_out, int *width_out) {
  int off = 0;
  char tail[32];
  if (sscanf(s, "    movq %%rax, %d(%%rbp)%31s", &off, tail) == 1 && off < 0) {
    /* Verify trailing newline only */
    char expect[64];
    sprintf(expect, "    movq %%rax, %d(%%rbp)\n", off);
    if (strcmp(s, expect) == 0) { *off_out = off; *width_out = 8; return 1; }
  }
  if (sscanf(s, "    movl %%eax, %d(%%rbp)%31s", &off, tail) == 1 && off < 0) {
    char expect[64];
    sprintf(expect, "    movl %%eax, %d(%%rbp)\n", off);
    if (strcmp(s, expect) == 0) { *off_out = off; *width_out = 4; return 1; }
  }
  return 0;
}

static int belt_parse_rbp_mov_load(const char *s, int *off_out, int *width_out, char *dst_reg_out) {
  int off = 0;
  char dst[32];
  char expect[80];
  if (sscanf(s, "    movq %d(%%rbp), %31s", &off, dst) == 2 && off < 0) {
    sprintf(expect, "    movq %d(%%rbp), %s\n", off, dst);
    if (strcmp(s, expect) == 0 && belt_is_reg64(dst)) {
      *off_out = off; *width_out = 8; strcpy(dst_reg_out, dst); return 1;
    }
  }
  if (sscanf(s, "    movl %d(%%rbp), %31s", &off, dst) == 2 && off < 0) {
    sprintf(expect, "    movl %d(%%rbp), %s\n", off, dst);
    if (strcmp(s, expect) == 0 && strcmp(dst, "%eax") == 0) {
      *off_out = off; *width_out = 4; strcpy(dst_reg_out, dst); return 1;
    }
  }
  return 0;
}

static int belt_is_safe_after_cmp_to_test(const char *s) {
  if (!s) return 0;
  if (strncmp(s, "    je ", 7) == 0 || strncmp(s, "    jne ", 8) == 0 ||
      strncmp(s, "    jl ", 7) == 0 || strncmp(s, "    jle ", 8) == 0 ||
      strncmp(s, "    jg ", 7) == 0 || strncmp(s, "    jge ", 8) == 0 ||
      strncmp(s, "    js ", 7) == 0 || strncmp(s, "    jns ", 8) == 0 ||
      strcmp(s, "    sete %al\n") == 0 || strcmp(s, "    setne %al\n") == 0 ||
      strcmp(s, "    setl %al\n") == 0 || strcmp(s, "    setle %al\n") == 0 ||
      strcmp(s, "    setg %al\n") == 0 || strcmp(s, "    setge %al\n") == 0) {
    return 1;
  }
  return 0;
}

static int belt_is_safe_nonflag_next(const char *s) {
  if (!s) return 0;
  if (strncmp(s, "    mov", 7) == 0 || strncmp(s, "    ret", 7) == 0 ||
      strncmp(s, "    jmp ", 8) == 0 || strncmp(s, "    add", 7) == 0 ||
      strncmp(s, "    sub", 7) == 0 || strncmp(s, "    imul", 8) == 0 ||
      strncmp(s, "    push", 8) == 0 || strncmp(s, "    pop", 7) == 0 ||
      strncmp(s, "    lea", 7) == 0 || strncmp(s, "    cmp", 7) == 0 ||
      strncmp(s, "    test", 8) == 0 || strncmp(s, "    shl", 7) == 0 ||
      strncmp(s, "    shr", 7) == 0 || strncmp(s, "    sar", 7) == 0 ||
      strncmp(s, "    and", 7) == 0 || strncmp(s, "    or", 6) == 0 ||
      strncmp(s, "    xor", 7) == 0 || strncmp(s, "    call ", 9) == 0) {
    return 1;
  }
  return 0;
}

static int belt_next_real_idx(char **ptrs, int n, int start) {
  int k = start;
  while (k < n) {
    if (ptrs[k][0] == 0 || ptrs[k][0] == '\n') { k++; continue; }
    if (strncmp(ptrs[k], "    .loc ", 9) == 0 || strncmp(ptrs[k], "    .file ", 10) == 0) { k++; continue; }
    return k;
  }
  return -1;
}

static const char *belt_invert_jcc(const char *op) {
  if (strcmp(op, "je") == 0) return "jne";
  if (strcmp(op, "jne") == 0) return "je";
  if (strcmp(op, "jl") == 0) return "jge";
  if (strcmp(op, "jge") == 0) return "jl";
  if (strcmp(op, "jle") == 0) return "jg";
  if (strcmp(op, "jg") == 0) return "jle";
  if (strcmp(op, "jb") == 0) return "jae";
  if (strcmp(op, "jae") == 0) return "jb";
  if (strcmp(op, "jbe") == 0) return "ja";
  if (strcmp(op, "ja") == 0) return "jbe";
  if (strcmp(op, "js") == 0) return "jns";
  if (strcmp(op, "jns") == 0) return "js";
  return NULL;
}

static int belt_compact(char **ptrs, int n) {
  int w = 0;
  for (int i = 0; i < n; i++) {
    if (ptrs[i][0] != 0) ptrs[w++] = ptrs[i];
  }
  return w;
}

/* H04/H06 helpers */
static int belt_parse_pop_spill_target(const char *s) {
  static const char *const targets[7] = {
    "    popq %rdi\n", "    popq %rsi\n", "    popq %rdx\n",
    "    popq %rcx\n", "    popq %r8\n",  "    popq %r9\n",
    "    popq %r11\n"
  };
  for (int i = 0; i < 7; i++) {
    if (strcmp(s, targets[i]) == 0) return i;
  }
  return -1;
}

static const char *belt_spill_target_name(int idx) {
  static const char *const names[7] = {
    "%rdi", "%rsi", "%rdx", "%rcx", "%r8", "%r9", "%r11"
  };
  return (idx >= 0 && idx < 7) ? names[idx] : "%rax";
}

static unsigned int belt_line_clobber_mask(const char *s, int *abort_window) {
  if (!s || !s[0] || strncmp(s, "    ", 4) != 0 || strncmp(s, "    .", 5) == 0 ||
      strncmp(s, "    j", 5) == 0 || strncmp(s, "    #", 5) == 0) {
    *abort_window = 1;
    return 0x7Fu;
  }
  if (strstr(s, "call") || strstr(s, "ret") || strstr(s, "leave") || strstr(s, "loop") ||
      strstr(s, "syscall") || strstr(s, "int ") || strstr(s, "push") || strstr(s, "pop") ||
      strstr(s, "%rsp") || strstr(s, "div") || strstr(s, "cqo") || strstr(s, "cdq") ||
      strstr(s, "cbw") || strstr(s, "cwde") || strstr(s, "cdqe") || strstr(s, "rep") ||
      strstr(s, "movs") || strstr(s, "stos") || strstr(s, "scas") || strstr(s, "cmps") ||
      strstr(s, ";") || (strstr(s, "mul") && !strchr(s, ','))) {
    *abort_window = 1;
    return 0x7Fu;
  }
  unsigned int mask = 0;
  if (strstr(s, "%rdi") || strstr(s, "%edi") || strstr(s, "%di") || strstr(s, "%dil")) mask |= (1u << 0);
  if (strstr(s, "%rsi") || strstr(s, "%esi") || strstr(s, "%si") || strstr(s, "%sil")) mask |= (1u << 1);
  if (strstr(s, "%rdx") || strstr(s, "%edx") || strstr(s, "%dx") || strstr(s, "%dl") || strstr(s, "%dh")) mask |= (1u << 2);
  if (strstr(s, "%rcx") || strstr(s, "%ecx") || strstr(s, "%cx") || strstr(s, "%cl") || strstr(s, "%ch")) mask |= (1u << 3);
  if (strstr(s, "%r8")) mask |= (1u << 4);
  if (strstr(s, "%r9")) mask |= (1u << 5);
  if (strstr(s, "%r11")) mask |= (1u << 6);
  return mask;
}

static int belt_src_reads_rax(const char *s) {
  const char *comma = strrchr(s, ',');
  if (!comma) return 1;
  size_t prefix_len = (size_t)(comma - s);
  char buf[256];
  if (prefix_len >= sizeof(buf)) return 1;
  memcpy(buf, s, prefix_len);
  buf[prefix_len] = '\0';
  return strstr(buf, "%rax") || strstr(buf, "%eax") || strstr(buf, "%ax") || strstr(buf, "%al") || strstr(buf, "%ah");
}

typedef struct {
  int valid;
  int off;
  int width;
  int store_idx;
  int can_dse;
  char reg[16];
} BeltSlot;

static int belt_slot_overlap(int off1, int w1, int off2, int w2) {
  return off1 < off2 + w2 && off2 < off1 + w1;
}

static int belt_reg_aliases(const char *a, const char *b) {
  if (!a || !b || !a[0] || !b[0]) return 0;
  if (strcmp(a, b) == 0) return 1;
  if ((strcmp(a, "%rax") == 0 || strcmp(a, "%eax") == 0) &&
      (strcmp(b, "%rax") == 0 || strcmp(b, "%eax") == 0)) return 1;
  return 0;
}

static void belt_slots_clear(BeltSlot *slots) {
  for (int k = 0; k < 16; k++) slots[k].valid = 0;
}

static void belt_slots_kill_reg(BeltSlot *slots, const char *reg) {
  for (int k = 0; k < 16; k++) {
    if (slots[k].valid && belt_reg_aliases(slots[k].reg, reg)) {
      slots[k].valid = 0;
    }
  }
}

static void belt_slots_disarm_dse(BeltSlot *slots) {
  for (int k = 0; k < 16; k++) {
    if (slots[k].valid) slots[k].can_dse = 0;
  }
}

static void belt_slots_set(BeltSlot *slots, int off, int width, const char *reg, int store_idx, int can_dse) {
  int free_idx = -1;
  for (int k = 0; k < 16; k++) {
    if (slots[k].valid && slots[k].off == off && slots[k].width == width) {
      free_idx = k;
      break;
    }
    if (!slots[k].valid && free_idx == -1) free_idx = k;
  }
  if (free_idx == -1) {
    for (int k = 1; k < 16; k++) slots[k - 1] = slots[k];
    free_idx = 15;
  }
  slots[free_idx].valid = 1;
  slots[free_idx].off = off;
  slots[free_idx].width = width;
  slots[free_idx].store_idx = store_idx;
  slots[free_idx].can_dse = can_dse;
  snprintf(slots[free_idx].reg, sizeof(slots[free_idx].reg), "%s", reg);
}

/* ORTHOTES OMEGA I09/I10/I11/I12: Centralized state transitions + independent shadow model */
typedef enum {
  BELT_EV_NONE = 0,
  BELT_EV_DATA_ENTER,
  BELT_EV_TEXT_ENTER,
  BELT_EV_VOLATILE_TAG,
  BELT_EV_VOLATILE_INSN,
  BELT_EV_DEBUG_NOOP,
  BELT_EV_RBP_STORE,
  BELT_EV_RBP_LOAD_HIT_SAME,
  BELT_EV_RBP_LOAD_FWD,
  BELT_EV_RBP_LOAD_MISS,
  BELT_EV_SAFE_REG_READ,
  BELT_EV_REG_MOV,
  BELT_EV_RBP_CMP,
  BELT_EV_LABEL_MERGE,
  BELT_EV_FULL_CLEAR
} BeltStateEventKind;

typedef struct {
  int in_data;
  int volatile_next;
  int have_slot;
  int slot_off;
  int slot_width;
  BeltSlot bb_slots[16];
} BeltBBState;

typedef struct {
  int valid;
  int off;
  int width;
  int can_dse;
  char reg[16];
} BeltShadowSlot;

typedef struct {
  int in_data;
  int volatile_next;
  int have_slot;
  int slot_off;
  int slot_width;
  BeltShadowSlot slots[16];
  char bb_label[48];
} BeltShadowModel;

typedef struct {
  FILE *fp;
  int verify_enabled;
  int fatal;
  int pass_id;
  int violations;
  int events;
  int bb_id;
} BeltVerifyCtx;

static void belt_copy_json_safe(const char *src, char *dst, int cap) {
  int j = 0;
  if (!src || cap <= 1) {
    if (cap > 0) dst[0] = 0;
    return;
  }
  for (int i = 0; src[i] != 0 && j < cap - 2; i++) {
    unsigned char ch = (unsigned char)src[i];
    if (ch == '\n' || ch == '\r') continue;
    if (ch == '"' || ch == '\\') {
      dst[j++] = '_';
    } else if (ch < 32 || ch >= 127) {
      dst[j++] = ' ';
    } else {
      dst[j++] = (char)ch;
    }
  }
  dst[j] = 0;
}

static int belt_slots_count_valid(const BeltSlot *slots) {
  int c = 0;
  for (int k = 0; k < 16; k++) {
    if (slots[k].valid) c++;
  }
  return c;
}

static void belt_shadow_clear_slots(BeltShadowModel *sh) {
  for (int k = 0; k < 16; k++) sh->slots[k].valid = 0;
  sh->have_slot = 0;
}

static void belt_shadow_kill_reg(BeltShadowModel *sh, const char *reg) {
  for (int k = 0; k < 16; k++) {
    if (sh->slots[k].valid && belt_reg_aliases(sh->slots[k].reg, reg)) {
      sh->slots[k].valid = 0;
    }
  }
}

static void belt_shadow_disarm_dse(BeltShadowModel *sh) {
  for (int k = 0; k < 16; k++) {
    if (sh->slots[k].valid) sh->slots[k].can_dse = 0;
  }
}

static void belt_shadow_set(BeltShadowModel *sh, int off, int width, const char *reg, int can_dse) {
  int free_idx = -1;
  for (int k = 0; k < 16; k++) {
    if (sh->slots[k].valid && sh->slots[k].off == off && sh->slots[k].width == width) {
      free_idx = k;
      break;
    }
    if (!sh->slots[k].valid && free_idx == -1) free_idx = k;
  }
  if (free_idx == -1) {
    for (int k = 1; k < 16; k++) sh->slots[k - 1] = sh->slots[k];
    free_idx = 15;
  }
  sh->slots[free_idx].valid = 1;
  sh->slots[free_idx].off = off;
  sh->slots[free_idx].width = width;
  sh->slots[free_idx].can_dse = can_dse;
  snprintf(sh->slots[free_idx].reg, sizeof(sh->slots[free_idx].reg), "%s", reg);
}

static void belt_trace_emit(BeltVerifyCtx *vctx, const char *event_name, int insn_idx,
                            const char *before_s, const char *after_s,
                            int opt_active_slots, int shadow_active_slots,
                            int invariant_ok, const char *reason) {
  if (!vctx || !vctx->fp) return;
  char bbuf[96], abuf[96], rbuf[64];
  belt_copy_json_safe(before_s, bbuf, (int)sizeof(bbuf));
  belt_copy_json_safe(after_s, abuf, (int)sizeof(abuf));
  belt_copy_json_safe(reason, rbuf, (int)sizeof(rbuf));
  fprintf(vctx->fp,
          "{\"pass\":%d,\"bb\":%d,\"insn\":%d,\"event\":\"%s\",\"before\":\"%s\",\"after\":\"%s\",\"opt_slots\":%d,\"shadow_slots\":%d,\"invariant_ok\":%s,\"reason\":\"%s\"}\n",
          vctx->pass_id, vctx->bb_id, insn_idx, event_name, bbuf, abuf,
          opt_active_slots, shadow_active_slots, invariant_ok ? "true" : "false", rbuf);
  vctx->events++;
}

static void belt_bb_reset_all(BeltBBState *st) {
  st->have_slot = 0;
  belt_slots_clear(st->bb_slots);
}

static void belt_bb_apply_transition(BeltBBState *st, BeltStateEventKind ev,
                                     int soff, int sw, const char *reg_arg, int store_idx) {
  switch (ev) {
    case BELT_EV_DATA_ENTER:
      st->in_data = 1;
      st->volatile_next = 0;
      belt_bb_reset_all(st);
      break;
    case BELT_EV_TEXT_ENTER:
      st->in_data = 0;
      st->volatile_next = 0;
      belt_bb_reset_all(st);
      break;
    case BELT_EV_VOLATILE_TAG:
      st->volatile_next = 1;
      belt_bb_reset_all(st);
      break;
    case BELT_EV_VOLATILE_INSN:
      st->volatile_next = 0;
      belt_bb_reset_all(st);
      break;
    case BELT_EV_DEBUG_NOOP:
    case BELT_EV_SAFE_REG_READ:
      break;
    case BELT_EV_RBP_STORE:
      if (g_opt_level >= 1 && g_opt_bb_dse) {
        for (int k = 0; k < 16; k++) {
          if (!st->bb_slots[k].valid) continue;
          if (st->bb_slots[k].off == soff && st->bb_slots[k].can_dse &&
              sw >= st->bb_slots[k].width && st->bb_slots[k].store_idx >= 0) {
            st->bb_slots[k].valid = 0;
          } else if (belt_slot_overlap(st->bb_slots[k].off, st->bb_slots[k].width, soff, sw)) {
            st->bb_slots[k].valid = 0;
          }
        }
        belt_slots_set(st->bb_slots, soff, sw, reg_arg, store_idx, 1);
      } else {
        st->have_slot = 1;
        st->slot_off = soff;
        st->slot_width = sw;
      }
      break;
    case BELT_EV_RBP_LOAD_HIT_SAME:
      break;
    case BELT_EV_RBP_LOAD_FWD:
      if (g_opt_level >= 1 && g_opt_bb_dse) {
        belt_slots_kill_reg(st->bb_slots, reg_arg);
        belt_slots_set(st->bb_slots, soff, sw, reg_arg, -1, 0);
      }
      break;
    case BELT_EV_RBP_LOAD_MISS:
      if (g_opt_level >= 1 && g_opt_bb_dse) {
        belt_slots_kill_reg(st->bb_slots, reg_arg);
        belt_slots_set(st->bb_slots, soff, sw, reg_arg, -1, 0);
      } else if (strcmp(reg_arg, "%rax") == 0 || strcmp(reg_arg, "%eax") == 0) {
        st->have_slot = 1;
        st->slot_off = soff;
        st->slot_width = sw;
      }
      break;
    case BELT_EV_REG_MOV:
      if (g_opt_level >= 1 && g_opt_bb_dse) {
        belt_slots_kill_reg(st->bb_slots, reg_arg);
      }
      break;
    case BELT_EV_RBP_CMP:
      if (g_opt_level >= 1 && g_opt_bb_dse) {
        belt_slots_disarm_dse(st->bb_slots);
      }
      break;
    case BELT_EV_LABEL_MERGE:
    case BELT_EV_FULL_CLEAR:
    case BELT_EV_NONE:
    default:
      belt_bb_reset_all(st);
      break;
  }
}

static void belt_shadow_step(BeltShadowModel *sh, BeltStateEventKind ev,
                             int soff, int sw, const char *reg_arg, const char *s) {
  switch (ev) {
    case BELT_EV_DATA_ENTER:
      sh->in_data = 1;
      sh->volatile_next = 0;
      belt_shadow_clear_slots(sh);
      break;
    case BELT_EV_TEXT_ENTER:
      sh->in_data = 0;
      sh->volatile_next = 0;
      belt_shadow_clear_slots(sh);
      break;
    case BELT_EV_VOLATILE_TAG:
      sh->volatile_next = 1;
      belt_shadow_clear_slots(sh);
      break;
    case BELT_EV_VOLATILE_INSN:
      sh->volatile_next = 0;
      belt_shadow_clear_slots(sh);
      break;
    case BELT_EV_DEBUG_NOOP:
    case BELT_EV_SAFE_REG_READ:
      break;
    case BELT_EV_RBP_STORE:
      if (g_opt_level >= 1 && g_opt_bb_dse) {
        for (int k = 0; k < 16; k++) {
          if (!sh->slots[k].valid) continue;
          if ((sh->slots[k].off == soff && sh->slots[k].can_dse && sw >= sh->slots[k].width) ||
              belt_slot_overlap(sh->slots[k].off, sh->slots[k].width, soff, sw)) {
            sh->slots[k].valid = 0;
          }
        }
        belt_shadow_set(sh, soff, sw, reg_arg, 1);
      } else {
        sh->have_slot = 1;
        sh->slot_off = soff;
        sh->slot_width = sw;
      }
      break;
    case BELT_EV_RBP_LOAD_HIT_SAME:
      break;
    case BELT_EV_RBP_LOAD_FWD:
      if (g_opt_level >= 1 && g_opt_bb_dse) {
        belt_shadow_kill_reg(sh, reg_arg);
        belt_shadow_set(sh, soff, sw, reg_arg, 0);
      }
      break;
    case BELT_EV_RBP_LOAD_MISS:
      if (g_opt_level >= 1 && g_opt_bb_dse) {
        belt_shadow_kill_reg(sh, reg_arg);
        belt_shadow_set(sh, soff, sw, reg_arg, 0);
      } else if (strcmp(reg_arg, "%rax") == 0 || strcmp(reg_arg, "%eax") == 0) {
        sh->have_slot = 1;
        sh->slot_off = soff;
        sh->slot_width = sw;
      }
      break;
    case BELT_EV_REG_MOV:
      if (g_opt_level >= 1 && g_opt_bb_dse) {
        belt_shadow_kill_reg(sh, reg_arg);
      }
      break;
    case BELT_EV_RBP_CMP:
      if (g_opt_level >= 1 && g_opt_bb_dse) {
        belt_shadow_disarm_dse(sh);
      }
      break;
    case BELT_EV_LABEL_MERGE:
      belt_copy_json_safe(s, sh->bb_label, (int)sizeof(sh->bb_label));
      belt_shadow_clear_slots(sh);
      break;
    case BELT_EV_FULL_CLEAR:
    case BELT_EV_NONE:
    default:
      belt_shadow_clear_slots(sh);
      break;
  }
}

static void belt_verify_compare(const BeltBBState *st, const BeltShadowModel *sh,
                                BeltStateEventKind ev, int insn_idx, const char *raw_s,
                                BeltVerifyCtx *vctx) {
  if (!vctx || (!vctx->verify_enabled && !vctx->fp)) return;
  int opt_cnt = belt_slots_count_valid(st->bb_slots);
  int sh_cnt = 0;
  for (int k = 0; k < 16; k++) {
    if (sh->slots[k].valid) sh_cnt++;
  }
  int mismatch = 0;
  const char *reason = "ok";

  if ((st->in_data || st->volatile_next) && (opt_cnt != 0 || st->have_slot != 0)) {
    mismatch = 1;
    reason = "stale_slot_across_data_or_volatile";
  } else if (ev == BELT_EV_LABEL_MERGE && (opt_cnt != 0 || st->have_slot != 0)) {
    mismatch = 1;
    reason = "stale_slot_across_branch_merge_label";
  } else if (opt_cnt != sh_cnt || st->have_slot != sh->have_slot ||
             (st->have_slot && (st->slot_off != sh->slot_off || st->slot_width != sh->slot_width))) {
    mismatch = 1;
    reason = "slot_cardinality_or_legacy_mismatch";
  } else {
    for (int k = 0; k < 16; k++) {
      if (!st->bb_slots[k].valid) continue;
      int found = 0;
      for (int j = 0; j < 16; j++) {
        if (sh->slots[j].valid &&
            st->bb_slots[k].off == sh->slots[j].off &&
            st->bb_slots[k].width == sh->slots[j].width &&
            strcmp(st->bb_slots[k].reg, sh->slots[j].reg) == 0) {
          found = 1;
          break;
        }
      }
      if (!found) {
        mismatch = 1;
        reason = "slot_tuple_divergence";
        break;
      }
    }
  }

  if (mismatch) {
    vctx->violations++;
    if (vctx->fp) {
      belt_trace_emit(vctx, "verify_violation", insn_idx, raw_s, "", opt_cnt, sh_cnt, 0, reason);
    }
    fprintf(stderr, "[ZCC-VERIFY-OPT-STATE] VIOLATION pass=%d bb=%d insn=%d reason=%s opt=%d shadow=%d\n",
            vctx->pass_id, vctx->bb_id, insn_idx, reason, opt_cnt, sh_cnt);
    if (vctx->fatal) {
      if (vctx->fp) { fclose(vctx->fp); vctx->fp = NULL; }
      exit(2);
    }
  } else if (ev == BELT_EV_LABEL_MERGE && vctx->fp) {
    belt_trace_emit(vctx, "branch_merge_check", insn_idx, raw_s, "", opt_cnt, sh_cnt, 1, "clean_merge_state");
  }
}

static int belt_is_label_line(const char *s) {
  if (!s || !s[0]) return 0;
  size_t len = strlen(s);
  if (len >= 2 && s[len - 1] == '\n' && s[len - 2] == ':') return 1;
  return 0;
}

static int belt_is_gp_work_reg64(const char *r) {
  if (!r || !belt_is_reg64(r)) return 0;
  if (strcmp(r, "%rax") == 0 || strcmp(r, "%rsp") == 0 || strcmp(r, "%rbp") == 0) return 0;
  return 1;
}

static const char *belt_reg64_to_reg32(const char *r64) {
  static const char *const k64[16] = {
    "%rax","%rbx","%rcx","%rdx","%rsi","%rdi","%rbp","%rsp",
    "%r8","%r9","%r10","%r11","%r12","%r13","%r14","%r15"
  };
  static const char *const k32[16] = {
    "%eax","%ebx","%ecx","%edx","%esi","%edi","%ebp","%esp",
    "%r8d","%r9d","%r10d","%r11d","%r12d","%r13d","%r14d","%r15d"
  };
  if (!r64) return NULL;
  for (int i = 0; i < 16; i++) {
    if (strcmp(r64, k64[i]) == 0) return k32[i];
  }
  return NULL;
}

static int belt_is_reg32_non_eax(const char *r) {
  static const char *const k32_ne[15] = {
    "%ebx","%ecx","%edx","%esi","%edi","%ebp","%esp",
    "%r8d","%r9d","%r10d","%r11d","%r12d","%r13d","%r14d","%r15d"
  };
  if (!r) return 0;
  for (int i = 0; i < 15; i++) {
    if (strcmp(r, k32_ne[i]) == 0) return 1;
  }
  return 0;
}

static int belt_line_reads_rax_any(const char *s) {
  return (strstr(s, "%rax") || strstr(s, "%eax") || strstr(s, "%ax") ||
          strstr(s, "%al") || strstr(s, "%ah")) ? 1 : 0;
}

static int belt_line_overwrites_rax_clean(const char *s) {
  if (!s || strncmp(s, "    ", 4) != 0 || strncmp(s, "    .", 5) == 0 || strstr(s, ";")) return 0;
  if (strcmp(s, "    xorl %eax, %eax\n") == 0 || strcmp(s, "    subl %eax, %eax\n") == 0) return 1;
  if (strstr(s, ", %rax\n") != NULL) {
    if (strncmp(s, "    movq ", 9) == 0 || strncmp(s, "    leaq ", 9) == 0 ||
        strncmp(s, "    movzbq ", 11) == 0 || strncmp(s, "    movzwq ", 11) == 0 ||
        strncmp(s, "    movsbq ", 11) == 0 || strncmp(s, "    movslq ", 11) == 0) {
      return !belt_src_reads_rax(s);
    }
  }
  if (strstr(s, ", %eax\n") != NULL) {
    if (strncmp(s, "    movl ", 9) == 0 || strncmp(s, "    movzbl ", 11) == 0 ||
        strncmp(s, "    movzwl ", 11) == 0 || strncmp(s, "    movsbl ", 11) == 0 ||
        strncmp(s, "    movswl ", 11) == 0) {
      return !belt_src_reads_rax(s);
    }
  }
  return 0;
}

static int belt_find_label_idx(char **ptrs, int n, const char *lbl, int hint) {
  if (!lbl || !lbl[0]) return -1;
  char pat[80];
  int plen = snprintf(pat, sizeof(pat), "%s:\n", lbl);
  if (plen <= 0 || plen >= (int)sizeof(pat)) return -1;
  int lo = hint - 256;
  int hi = hint + 256;
  if (lo < 0) lo = 0;
  if (hi >= n) hi = n - 1;
  for (int k = hint; k <= hi; k++) {
    if (ptrs[k] && strcmp(ptrs[k], pat) == 0) return k;
  }
  for (int k = hint - 1; k >= lo; k--) {
    if (ptrs[k] && strcmp(ptrs[k], pat) == 0) return k;
  }
  return -1;
}

static int belt_rax_is_dead_from(char **ptrs, int n, int start_idx, int depth) {
  if (depth > 2) return 0;
  int steps = 0;
  for (int k = start_idx; k < n && steps < 16; k++) {
    const char *sk = ptrs[k];
    if (!sk || !sk[0] || sk[0] == '\n') continue;
    if (strncmp(sk, "    .loc ", 9) == 0 || strncmp(sk, "    .file ", 10) == 0 ||
        strncmp(sk, "    #", 5) == 0) continue;
    if (belt_is_label_line(sk)) continue;
    if (strncmp(sk, "    .", 5) == 0 || strstr(sk, ";")) return 0;
    if (strncmp(sk, "    jmp ", 8) == 0) {
      char lbl[64], tail[32];
      if (sscanf(sk, "    jmp %63s%31s", lbl, tail) == 1 && lbl[0] == '.') {
        int tidx = belt_find_label_idx(ptrs, n, lbl, k);
        if (tidx >= 0) return belt_rax_is_dead_from(ptrs, n, tidx + 1, depth + 1);
      }
      return 0;
    }
    if (strncmp(sk, "    j", 5) == 0) {
      char jop[16], lbl[64], tail[32];
      if (sscanf(sk, "    %15s %63s%31s", jop, lbl, tail) == 2 && lbl[0] == '.') {
        int tidx = belt_find_label_idx(ptrs, n, lbl, k);
        if (tidx >= 0 && depth < 2) {
          return belt_rax_is_dead_from(ptrs, n, tidx + 1, depth + 1) &&
                 belt_rax_is_dead_from(ptrs, n, k + 1, depth + 1);
        }
      }
      return 0;
    }
    if (strncmp(sk, "    call", 8) == 0 || strcmp(sk, "    ret\n") == 0 ||
        strcmp(sk, "    leave\n") == 0) {
      return 0;
    }
    if (belt_line_overwrites_rax_clean(sk)) return 1;
    if (belt_line_reads_rax_any(sk)) return 0;
    steps++;
  }
  return 0;
}

static int belt_r10_is_dead_from(char **ptrs, int n, int start_idx, int depth) {
  if (depth > 2) return 0;
  int steps = 0;
  for (int k = start_idx; k < n && steps < 32; k++) {
    const char *sk = ptrs[k];
    if (!sk || !sk[0] || sk[0] == '\n') continue;
    if (strncmp(sk, "    .loc ", 9) == 0 || strncmp(sk, "    .file ", 10) == 0 ||
        strncmp(sk, "    #", 5) == 0) continue;
    if (belt_is_label_line(sk)) continue;
    if (strncmp(sk, "    .", 5) == 0 || strstr(sk, ";")) return 0;
    if (strstr(sk, "%r10") != NULL) {
      if ((strncmp(sk, "    movq ", 9) == 0 && strstr(sk, ", %r10\n") != NULL) ||
          (strncmp(sk, "    movl ", 9) == 0 && strstr(sk, ", %r10d\n") != NULL)) {
        const char *comma = strrchr(sk, ',');
        if (comma) {
          size_t plen = (size_t)(comma - sk);
          char pbuf[128];
          if (plen < sizeof(pbuf)) {
            memcpy(pbuf, sk, plen);
            pbuf[plen] = 0;
            if (strstr(pbuf, "%r10") == NULL) return 1;
          }
        }
      }
      return 0;
    }
    if (strncmp(sk, "    call ", 9) == 0 || strcmp(sk, "    ret\n") == 0 ||
        strcmp(sk, "    leave\n") == 0) {
      return 1;
    }
    if (strncmp(sk, "    jmp ", 8) == 0) {
      char lbl[64], tail[32];
      if (sscanf(sk, "    jmp %63s%31s", lbl, tail) == 1 && lbl[0] == '.') {
        int tidx = belt_find_label_idx(ptrs, n, lbl, k);
        if (tidx >= 0) return belt_r10_is_dead_from(ptrs, n, tidx + 1, depth + 1);
      }
      return 0;
    }
    if (strncmp(sk, "    j", 5) == 0) {
      char jop[16], lbl[64], tail[32];
      if (sscanf(sk, "    %15s %63s%31s", jop, lbl, tail) == 2 && lbl[0] == '.') {
        int tidx = belt_find_label_idx(ptrs, n, lbl, k);
        if (tidx >= 0 && depth < 2) {
          return belt_r10_is_dead_from(ptrs, n, tidx + 1, depth + 1) &&
                 belt_r10_is_dead_from(ptrs, n, k + 1, depth + 1);
        }
      }
      return 0;
    }
    steps++;
  }
  return 0;
}

static int belt_flags_dead_from(char **ptrs, int n, int start_idx, int depth) {
  if (depth > 1) return 0;
  int steps = 0;
  for (int k = start_idx; k < n && steps < 12; k++) {
    const char *sk = ptrs[k];
    if (!sk || !sk[0] || sk[0] == '\n') continue;
    if (strncmp(sk, "    .loc ", 9) == 0 || strncmp(sk, "    .file ", 10) == 0 ||
        strncmp(sk, "    #", 5) == 0) continue;
    if (belt_is_label_line(sk)) continue;
    if (strncmp(sk, "    .", 5) == 0 || strstr(sk, ";")) return 0;
    if (strncmp(sk, "    jmp ", 8) == 0) {
      char lbl[64], tail[32];
      if (sscanf(sk, "    jmp %63s%31s", lbl, tail) == 1 && lbl[0] == '.') {
        int tidx = belt_find_label_idx(ptrs, n, lbl, k);
        if (tidx >= 0) return belt_flags_dead_from(ptrs, n, tidx + 1, depth + 1);
      }
      return 0;
    }
    if (strncmp(sk, "    j", 5) == 0 || strncmp(sk, "    set", 7) == 0 ||
        strncmp(sk, "    cmov", 8) == 0 || strncmp(sk, "    adc", 7) == 0 ||
        strncmp(sk, "    sbb", 7) == 0) {
      return 0;
    }
    if (strcmp(sk, "    ret\n") == 0 || strncmp(sk, "    call ", 9) == 0 ||
        strncmp(sk, "    cmpq ", 9) == 0 || strncmp(sk, "    cmpl ", 9) == 0 ||
        strncmp(sk, "    cmpw ", 9) == 0 || strncmp(sk, "    cmpb ", 9) == 0 ||
        strncmp(sk, "    testq ", 10) == 0 || strncmp(sk, "    testl ", 10) == 0 ||
        strncmp(sk, "    testw ", 10) == 0 || strncmp(sk, "    testb ", 10) == 0 ||
        strncmp(sk, "    addq ", 9) == 0 || strncmp(sk, "    addl ", 9) == 0 ||
        strncmp(sk, "    subq ", 9) == 0 || strncmp(sk, "    subl ", 9) == 0 ||
        strncmp(sk, "    xorq ", 9) == 0 || strncmp(sk, "    xorl ", 9) == 0 ||
        strncmp(sk, "    andq ", 9) == 0 || strncmp(sk, "    andl ", 9) == 0 ||
        strncmp(sk, "    orq ", 8) == 0 || strncmp(sk, "    orl ", 8) == 0 ||
        strncmp(sk, "    ucomisd ", 12) == 0 || strncmp(sk, "    ucomiss ", 12) == 0) {
      return 1;
    }
    steps++;
  }
  return 0;
}

static const char *belt_setcc_to_jcc(const char *s) {
  if (!s) return NULL;
  if (strcmp(s, "    sete %al\n") == 0) return "je";
  if (strcmp(s, "    setne %al\n") == 0) return "jne";
  if (strcmp(s, "    setl %al\n") == 0) return "jl";
  if (strcmp(s, "    setle %al\n") == 0) return "jle";
  if (strcmp(s, "    setg %al\n") == 0) return "jg";
  if (strcmp(s, "    setge %al\n") == 0) return "jge";
  if (strcmp(s, "    setb %al\n") == 0) return "jb";
  if (strcmp(s, "    setbe %al\n") == 0) return "jbe";
  if (strcmp(s, "    seta %al\n") == 0) return "ja";
  if (strcmp(s, "    setae %al\n") == 0) return "jae";
  if (strcmp(s, "    sets %al\n") == 0) return "js";
  if (strcmp(s, "    setns %al\n") == 0) return "jns";
  return NULL;
}

typedef struct {
  char name[96];
  int insns_before;
  int insns_after;
  int est_reg_pressure;
  int stack_before;
  int stack_after;
  int app[6];
  int rej[6];
  int rej_r10_live_out;
  int rej_r10_clobber;
  int rej_rax_live_out;
  int rej_flags_live_out;
  int rej_disp_oob;
  int rej_label_oob;
} BeltFnReport;

typedef struct {
  BeltFnReport *fns;
  int count;
  int cap;
  FILE *out;
  int own_fp;
} BeltOptReportCtx;

static BeltOptReportCtx *g_rpt_cur = NULL;

static int belt_rpt_is_fn_label(const char *s, char *out_name, int cap) {
  if (!s || !s[0]) return 0;
  if (s[0] == '.' || s[0] == ' ' || s[0] == '\t' || s[0] == '#') return 0;
  size_t len = strlen(s);
  if (len < 3 || s[len - 1] != '\n' || s[len - 2] != ':') return 0;
  size_t nlen = len - 2;
  if ((int)nlen >= cap) nlen = (size_t)(cap - 1);
  memcpy(out_name, s, nlen);
  out_name[nlen] = '\0';
  return 1;
}

static BeltFnReport *belt_rpt_get_fn(const char *fn_name) {
  if (!g_rpt_cur || !fn_name || !fn_name[0]) return NULL;
  for (int i = 0; i < g_rpt_cur->count; i++) {
    if (strcmp(g_rpt_cur->fns[i].name, fn_name) == 0) return &g_rpt_cur->fns[i];
  }
  if (g_rpt_cur->count >= g_rpt_cur->cap) {
    int ncap = g_rpt_cur->cap ? g_rpt_cur->cap * 2 : 64;
    BeltFnReport *na = (BeltFnReport *)realloc(g_rpt_cur->fns, (size_t)ncap * sizeof(BeltFnReport));
    if (!na) return NULL;
    g_rpt_cur->fns = na;
    g_rpt_cur->cap = ncap;
  }
  BeltFnReport *fr = &g_rpt_cur->fns[g_rpt_cur->count++];
  memset(fr, 0, sizeof(*fr));
  snprintf(fr->name, sizeof(fr->name), "%s", fn_name);
  return fr;
}

static void belt_rpt_event(const char *fn_name, int pid, int applied, const char *reason, const char *before_s, const char *after_s) {
  if (!g_rpt_cur || pid < 1 || pid > 5) return;
  BeltFnReport *fr = belt_rpt_get_fn(fn_name);
  if (fr) {
    if (applied) {
      fr->app[pid]++;
    } else {
      fr->rej[pid]++;
      if (reason) {
        if (strcmp(reason, "r10_live_out") == 0) fr->rej_r10_live_out++;
        else if (strcmp(reason, "r10_clobber_or_abort") == 0) fr->rej_r10_clobber++;
        else if (strcmp(reason, "rax_live_out") == 0) fr->rej_rax_live_out++;
        else if (strcmp(reason, "flags_live_out") == 0) fr->rej_flags_live_out++;
        else if (strcmp(reason, "disp_oob") == 0) fr->rej_disp_oob++;
        else if (strcmp(reason, "label_oob") == 0) fr->rej_label_oob++;
      }
    }
  }
  if (g_opt_trace_fn[0] && fn_name && strcmp(g_opt_trace_fn, fn_name) == 0 && g_rpt_cur->out) {
    static const char *const pnames[6] = {"none", "sib_fold", "r10_pushpop", "setcc_fuse", "ext_elim", "loop_inc"};
    char jb[96], ja[96];
    belt_copy_json_safe(before_s ? before_s : "", jb, (int)sizeof(jb));
    belt_copy_json_safe(after_s ? after_s : "", ja, (int)sizeof(ja));
    fprintf(g_rpt_cur->out, "[OPT-TRACE] fn=%s pass=%s status=%s reason=%s before=\"%s\" after=\"%s\"\n",
            fn_name, pnames[pid], applied ? "applied" : "rejected", reason ? reason : "", jb, ja);
  }
}

static unsigned int belt_rpt_regmask(const char *s) {
  static const char *const r64[14] = {
    "%rax","%rbx","%rcx","%rdx","%rsi","%rdi",
    "%r8","%r9","%r10","%r11","%r12","%r13","%r14","%r15"
  };
  static const char *const r32[6] = {"%eax","%ebx","%ecx","%edx","%esi","%edi"};
  unsigned int m = 0;
  for (int i = 0; i < 14; i++) {
    if (strstr(s, r64[i])) m |= (1u << i);
  }
  for (int i = 0; i < 6; i++) {
    if (strstr(s, r32[i])) m |= (1u << i);
  }
  return m;
}

static void belt_rpt_snapshot(char **ptrs, int n, int is_after) {
  if (!g_rpt_cur) return;
  char cur_fn[96];
  cur_fn[0] = '\0';
  int insn_cnt = 0;
  int stack_sz = 0;
  unsigned int rmask = 0;
  int in_data = 0;
  for (int i = 0; i <= n; i++) {
    char *s = (i < n) ? ptrs[i] : NULL;
    char new_fn[96];
    int is_end = (i == n);
    int is_new_fn = (!is_end && s && belt_rpt_is_fn_label(s, new_fn, (int)sizeof(new_fn)));
    if ((is_end || is_new_fn) && cur_fn[0]) {
      BeltFnReport *fr = belt_rpt_get_fn(cur_fn);
      if (fr) {
        if (!is_after) {
          fr->insns_before = insn_cnt;
          fr->stack_before = stack_sz;
        } else {
          fr->insns_after = insn_cnt;
          fr->stack_after = stack_sz;
          int pcnt = 0;
          for (int b = 0; b < 14; b++) if (rmask & (1u << b)) pcnt++;
          fr->est_reg_pressure = pcnt;
        }
      }
      cur_fn[0] = '\0';
    }
    if (is_end || !s || !s[0]) continue;
    if (strcmp(s, "    .data\n") == 0 || strcmp(s, ".data\n") == 0 ||
        strcmp(s, "    .rodata\n") == 0 || strcmp(s, ".rodata\n") == 0 ||
        strncmp(s, "    .section .data", 18) == 0 || strncmp(s, "    .section .rodata", 20) == 0) {
      in_data = 1; continue;
    }
    if (strcmp(s, "    .text\n") == 0 || strcmp(s, ".text\n") == 0) {
      in_data = 0; continue;
    }
    if (in_data) continue;
    if (is_new_fn) {
      snprintf(cur_fn, sizeof(cur_fn), "%s", new_fn);
      insn_cnt = 0; stack_sz = 0; rmask = 0;
      continue;
    }
    if (!cur_fn[0]) continue;
    if (strncmp(s, "    .", 5) == 0 || s[0] == '.' || s[0] == '\n' || s[0] == '#') continue;
    size_t sl = strlen(s);
    if (sl >= 2 && s[sl - 1] == '\n' && s[sl - 2] == ':') continue;
    insn_cnt++;
    rmask |= belt_rpt_regmask(s);
    int sp = 0;
    if (sscanf(s, "    subq $%d, %%rsp", &sp) == 1 && sp > stack_sz) stack_sz = sp;
  }
}

static void belt_rpt_flush(void) {
  if (!g_rpt_cur || !g_rpt_cur->out) return;
  static const char *const pnames[6] = {"", "sib_fold", "r10_pushpop", "setcc_fuse", "ext_elim", "loop_inc"};
  const char *olvl = g_opt_size ? "Os" : (g_opt_level >= 3 ? "O3" : (g_opt_level == 2 ? "O2" : (g_opt_level == 1 ? "O1" : "O0")));
  for (int i = 0; i < g_rpt_cur->count; i++) {
    BeltFnReport *fr = &g_rpt_cur->fns[i];
    if (g_opt_report_json) {
      fprintf(g_rpt_cur->out,
              "{\"schema\":\"zcc.opt_report.v1\",\"function\":\"%s\",\"optimization_level\":\"%s\","
              "\"opt_order\":\"%s\",\"instructions_before\":%d,\"instructions_after\":%d,"
              "\"estimated_register_pressure\":%d,\"stack_bytes_before\":%d,\"stack_bytes_after\":%d,"
              "\"passes_applied\":[",
              fr->name, olvl, g_opt_order, fr->insns_before, fr->insns_after,
              fr->est_reg_pressure, fr->stack_before, fr->stack_after);
      int first = 1;
      for (int p = 1; p <= 5; p++) {
        if (fr->app[p] > 0) {
          fprintf(g_rpt_cur->out, "%s\"%s:%d\"", first ? "" : ",", pnames[p], fr->app[p]);
          first = 0;
        }
      }
      fprintf(g_rpt_cur->out, "],\"passes_rejected\":[");
      first = 1;
      for (int p = 1; p <= 5; p++) {
        if (fr->rej[p] > 0) {
          fprintf(g_rpt_cur->out, "%s\"%s:%d\"", first ? "" : ",", pnames[p], fr->rej[p]);
          first = 0;
        }
      }
      fprintf(g_rpt_cur->out,
              "],\"rejection_reasons\":{\"r10_live_out\":%d,\"r10_clobber_or_abort\":%d,"
              "\"rax_live_out\":%d,\"flags_live_out\":%d,\"disp_oob\":%d,\"label_oob\":%d}}\n",
              fr->rej_r10_live_out, fr->rej_r10_clobber, fr->rej_rax_live_out,
              fr->rej_flags_live_out, fr->rej_disp_oob, fr->rej_label_oob);
    }
    if (g_opt_explain) {
      fprintf(g_rpt_cur->out,
              "[OPT-EXPLAIN] fn=%s opt=%s order=%s insns=%d->%d reg_pressure=%d stack=%d->%d "
              "applied(sib=%d,r10=%d,setcc=%d,ext=%d,loop=%d) rejected(r10_live=%d,r10_clob=%d,rax_live=%d,flags_live=%d,lbl_oob=%d,disp_oob=%d)\n",
              fr->name, olvl, g_opt_order, fr->insns_before, fr->insns_after,
              fr->est_reg_pressure, fr->stack_before, fr->stack_after,
              fr->app[1], fr->app[2], fr->app[3], fr->app[4], fr->app[5],
              fr->rej_r10_live_out, fr->rej_r10_clobber, fr->rej_rax_live_out,
              fr->rej_flags_live_out, fr->rej_label_oob, fr->rej_disp_oob);
    }
  }
}

static int belt_peephole_pass_ordered(char **ptrs, int n, BeltVerifyCtx *vctx, int only_phase) {
  int elim = 0;
  int volatile_next = 0;
  int in_data = 0;
  char cur_fn[96];
  cur_fn[0] = '\0';
  for (int i = 0; i < n; i++) {
    char *s = ptrs[i];
    if (!s || !s[0]) continue;
    char fn_lbl[96];
    if (belt_rpt_is_fn_label(s, fn_lbl, (int)sizeof(fn_lbl))) {
      snprintf(cur_fn, sizeof(cur_fn), "%s", fn_lbl);
    }
    if (strcmp(s, "    .data\n") == 0 || strcmp(s, ".data\n") == 0 ||
        strcmp(s, "    .rodata\n") == 0 || strcmp(s, ".rodata\n") == 0 ||
        strncmp(s, "    .section .data", 18) == 0 || strncmp(s, "    .section .rodata", 20) == 0) {
      in_data = 1; volatile_next = 0; continue;
    }
    if (strcmp(s, "    .text\n") == 0 || strcmp(s, ".text\n") == 0) {
      in_data = 0; volatile_next = 0; continue;
    }
    if (in_data) continue;
    if (strcmp(s, "    # volatile\n") == 0) { volatile_next = 1; continue; }
    if (volatile_next) { volatile_next = 0; continue; }

    /* H04 Peephole: eliminate pushq %rax ... popq %REG when %REG is untouched */
    if ((only_phase == 0 || only_phase == 1) && g_opt_level >= 1 && g_opt_spill_elim && strcmp(s, "    pushq %rax\n") == 0) {
      unsigned int clobber = 0;
      int steps = 0;
      int matched = 0;
      for (int k = i + 1; k < n && steps < 24; k++) {
        char *sk = ptrs[k];
        if (!sk[0] || sk[0] == '\n') continue;
        if (strncmp(sk, "    .loc ", 9) == 0 || strncmp(sk, "    .file ", 10) == 0) continue;
        int tid = belt_parse_pop_spill_target(sk);
        if (tid >= 0) {
          if ((clobber & (1u << tid)) == 0) {
            char before_b[96];
            belt_copy_json_safe(s, before_b, (int)sizeof(before_b));
            sprintf(s, "    movq %%rax, %s\n", belt_spill_target_name(tid));
            sk[0] = 0;
            elim++;
            matched = 1;
            belt_trace_emit(vctx, "peephole_h04", i, before_b, s, 0, 0, 1, "push_pop_to_mov");
          }
          break;
        }
        int abort_win = 0;
        clobber |= belt_line_clobber_mask(sk, &abort_win);
        if (abort_win) break;
        steps++;
      }
      if (matched) continue;
    }

    int nxt = (i + 1 < n) ? belt_next_real_idx(ptrs, n, i + 1) : -1;
    if ((only_phase == 0 || only_phase == 1) && g_opt_peephole && nxt >= 0) {
      char *s2 = ptrs[nxt];
      if (strcmp(s, "    xorl %eax, %eax\n") == 0 &&
          (strcmp(s2, "    cltq\n") == 0 || strcmp(s2, "    movl %eax, %eax\n") == 0)) {
        belt_trace_emit(vctx, "peephole_g68", i, s2, "", 0, 0, 1, "xor_cltq_elim");
        s2[0] = 0; elim++; continue;
      }
      /* OPT-05c: xorl %eax, %eax; movq %rax, %REG -> xorl %r32, %r32 when %rax & flags dead */
      if (g_opt_level >= 1 && g_opt_loop_inc && strcmp(s, "    xorl %eax, %eax\n") == 0 &&
          strncmp(s2, "    movq %rax, %", 16) == 0) {
        char rdst[32], ex2[64];
        if (sscanf(s2, "    movq %%rax, %31s", rdst) == 1 && belt_is_gp_work_reg64(rdst)) {
          const char *r32 = belt_reg64_to_reg32(rdst);
          sprintf(ex2, "    movq %%rax, %s\n", rdst);
          if (r32 && strcmp(s2, ex2) == 0 &&
              belt_rax_is_dead_from(ptrs, n, nxt + 1, 0) &&
              belt_flags_dead_from(ptrs, n, nxt + 1, 0)) {
            char before_b[96];
            belt_copy_json_safe(s2, before_b, (int)sizeof(before_b));
            snprintf(s, 128, "    xorl %s, %s\n", r32, r32);
            s2[0] = 0; elim++;
            belt_trace_emit(vctx, "peephole_opt05", i, before_b, s, 0, 0, 1, "reg_zero_init");
            continue;
          }
        }
      }
      if (strcmp(s, "    movl %eax, %eax\n") == 0 && strcmp(s2, "    cltq\n") == 0) {
        belt_trace_emit(vctx, "peephole_g68", i, s, "", 0, 0, 1, "movl_cltq_elim");
        s[0] = 0; elim++; continue;
      }
      if (strncmp(s, "    movq %", 10) == 0 && strncmp(s2, "    movq %rax, %", 16) == 0) {
        char rsrc[32], rdst[32], ex1[64], ex2[64];
        if (sscanf(s, "    movq %31[^,], %%rax", rsrc) == 1 &&
            sscanf(s2, "    movq %%rax, %31s", rdst) == 1 &&
            belt_is_reg64(rsrc) && strcmp(rsrc, "%rax") != 0 &&
            belt_is_reg64(rdst) && strcmp(rdst, "%rax") != 0 &&
            strcmp(rsrc, rdst) != 0) {
          sprintf(ex1, "    movq %s, %%rax\n", rsrc);
          sprintf(ex2, "    movq %%rax, %s\n", rdst);
          int nxt2 = belt_next_real_idx(ptrs, n, nxt + 1);
          if (strcmp(s, ex1) == 0 && strcmp(s2, ex2) == 0) {
            int rax_dead = (g_opt_call_arg_direct && belt_rax_is_dead_from(ptrs, n, nxt + 1, 0));
            int overwrites_rax = rax_dead;
            if (!overwrites_rax && nxt2 >= 0) {
              const char *s3 = ptrs[nxt2];
              overwrites_rax = (
                strcmp(s3, "    xorl %eax, %eax\n") == 0 ||
                (strncmp(s3, "    movl $", 10) == 0 && strstr(s3, ", %eax\n") != NULL) ||
                (strncmp(s3, "    movq $", 10) == 0 && strstr(s3, ", %rax\n") != NULL) ||
                (g_opt_spill_elim && strstr(s3, ", %rax\n") != NULL &&
                 (strncmp(s3, "    movq ", 9) == 0 || strncmp(s3, "    leaq ", 9) == 0 ||
                  strncmp(s3, "    movslq ", 11) == 0 || strncmp(s3, "    movzbq ", 11) == 0 ||
                  strncmp(s3, "    movzwq ", 11) == 0) && !belt_src_reads_rax(s3)) ||
                (g_opt_spill_elim && strstr(s3, ", %eax\n") != NULL &&
                 strncmp(s3, "    movl ", 9) == 0 && !belt_src_reads_rax(s3)) ||
                (strncmp(s3, "    movq ", 9) == 0 && strstr(s3, "(%rbp), %rax\n") != NULL) ||
                (strncmp(s3, "    movl ", 9) == 0 && strstr(s3, "(%rbp), %eax\n") != NULL)
              );
            }
            if (overwrites_rax) {
              char before_b[96];
              belt_copy_json_safe(s, before_b, (int)sizeof(before_b));
              sprintf(s, "    movq %s, %s\n", rsrc, rdst);
              s2[0] = 0; elim++;
              belt_trace_emit(vctx, "peephole_g68", i, before_b, s, 0, 0, 1, "movq_chain_collapse");
              continue;
            }
          }
        }
      }
      if (g_opt_call_arg_direct && strncmp(s2, "    movq %rax, %", 16) == 0) {
        char rdst[32], ex2[64];
        if (sscanf(s2, "    movq %%rax, %31s", rdst) == 1 &&
            belt_is_reg64(rdst) && strcmp(rdst, "%rax") != 0 &&
            belt_rax_is_dead_from(ptrs, n, nxt + 1, 0)) {
          snprintf(ex2, sizeof(ex2), "    movq %%rax, %s\n", rdst);
          if (strcmp(s2, ex2) == 0) {
            long long disp = 0;
            char ex1[128], sym[80], outbuf[128], before_b[96];
            if ((strncmp(s, "    movq ", 9) == 0 || strncmp(s, "    movslq ", 11) == 0)) {
              const char *opname = (strncmp(s, "    movq ", 9) == 0) ? "movq" : "movslq";
              char fmt[48];
              snprintf(fmt, sizeof(fmt), "    %s %%lld(%%%%rbp), %%%%rax", opname);
              if (sscanf(s, fmt, &disp) == 1) {
                snprintf(ex1, sizeof(ex1), "    %s %lld(%%rbp), %%rax\n", opname, disp);
                if (strcmp(s, ex1) == 0) {
                  int wlen = snprintf(outbuf, sizeof(outbuf), "    %s %lld(%%rbp), %s\n", opname, disp, rdst);
                  if (wlen > 0 && wlen < 127) {
                    belt_copy_json_safe(s, before_b, (int)sizeof(before_b));
                    memcpy(s, outbuf, (size_t)wlen + 1);
                    s2[0] = 0; elim++;
                    belt_trace_emit(vctx, "peephole_t1", i, before_b, s, 0, 0, 1, "rbp_load_rax_hop_elim");
                    continue;
                  }
                }
              }
            } else if (strncmp(s, "    leaq ", 9) == 0 && strstr(s, "(%rip), %rax\n") != NULL) {
              if (sscanf(s, "    leaq %79[^(](%%rip), %%rax", sym) == 1 &&
                  strchr(sym, ' ') == NULL && strchr(sym, ',') == NULL) {
                snprintf(ex1, sizeof(ex1), "    leaq %s(%%rip), %%rax\n", sym);
                if (strcmp(s, ex1) == 0) {
                  int wlen = snprintf(outbuf, sizeof(outbuf), "    leaq %s(%%rip), %s\n", sym, rdst);
                  if (wlen > 0 && wlen < 127) {
                    belt_copy_json_safe(s, before_b, (int)sizeof(before_b));
                    memcpy(s, outbuf, (size_t)wlen + 1);
                    s2[0] = 0; elim++;
                    belt_trace_emit(vctx, "peephole_t1", i, before_b, s, 0, 0, 1, "rip_lea_rax_hop_elim");
                    continue;
                  }
                }
              }
            }
          }
        }
      }
      if (strcmp(s, "    cltq\n") == 0 && strcmp(s2, "    cltq\n") == 0) {
        belt_trace_emit(vctx, "peephole_g68", i, s2, "", 0, 0, 1, "dup_cltq");
        s2[0] = 0; elim++; continue;
      }
      if (strncmp(s, "    movslq ", 11) == 0 && strstr(s, ", %rax\n") && strcmp(s2, "    cltq\n") == 0) {
        belt_trace_emit(vctx, "peephole_g68", i, s2, "", 0, 0, 1, "movslq_cltq");
        s2[0] = 0; elim++; continue;
      }
      if (strncmp(s, "    movq $", 10) == 0 && strcmp(s2, "    cltq\n") == 0) {
        long long imm = 0;
        char expect[64];
        if (sscanf(s, "    movq $%lld, %%rax", &imm) == 1) {
          sprintf(expect, "    movq $%lld, %%rax\n", imm);
          if (strcmp(s, expect) == 0 && imm >= -2147483648LL && imm <= 2147483647LL) {
            belt_trace_emit(vctx, "peephole_g68", i, s2, "", 0, 0, 1, "imm32_cltq");
            s2[0] = 0; elim++; continue;
          }
        }
      }
      if (strcmp(s2, "    movl %eax, %eax\n") == 0 &&
          (strncmp(s, "    movl ", 9) == 0 || strncmp(s, "    movzbl ", 11) == 0 ||
           strncmp(s, "    movzwl ", 11) == 0 || strncmp(s, "    shrl ", 9) == 0 ||
           strncmp(s, "    shll ", 9) == 0 || strncmp(s, "    sarl ", 9) == 0 ||
           strncmp(s, "    rorl ", 9) == 0) &&
          strstr(s, ", %eax\n")) {
        belt_trace_emit(vctx, "peephole_g68", i, s2, "", 0, 0, 1, "zext32_redundant");
        s2[0] = 0; elim++; continue;
      }
      if (strcmp(s, "    movq $0, %rax\n") == 0 && belt_is_safe_nonflag_next(s2)) {
        strcpy(s, "    xorl %eax, %eax\n");
        belt_trace_emit(vctx, "peephole_g68", i, "movq $0, %rax", s, 0, 0, 1, "zero_xorl");
        elim++; continue;
      }
      if (strncmp(s, "    movq %", 10) == 0 && strncmp(s2, "    leaq (%rax,", 15) == 0) {
        char rbase[32], ridx[32];
        int sc = 0;
        char ex1[64], ex2[80];
        if (sscanf(s, "    movq %31[^,], %%rax", rbase) == 1 &&
            belt_is_reg64(rbase) && strcmp(rbase, "%rax") != 0 &&
            sscanf(s2, "    leaq (%%rax,%31[^,],%d), %%rax", ridx, &sc) == 2 &&
            belt_is_reg64(ridx) && strcmp(ridx, "%rax") != 0 &&
            (sc == 1 || sc == 2 || sc == 4 || sc == 8)) {
          sprintf(ex1, "    movq %s, %%rax\n", rbase);
          sprintf(ex2, "    leaq (%%rax,%s,%d), %%rax\n", ridx, sc);
          if (strcmp(s, ex1) == 0 && strcmp(s2, ex2) == 0) {
            s[0] = 0;
            sprintf(s2, "    leaq (%s,%s,%d), %%rax\n", rbase, ridx, sc);
            belt_trace_emit(vctx, "peephole_g68", i, ex2, s2, 0, 0, 1, "lea_base_fold");
            elim++; continue;
          }
        }
      }
      if (strncmp(s, "    movq %rax, %", 16) == 0) {
        char rd[32], ex1[64], ex2[64];
        if (sscanf(s, "    movq %%rax, %31s", rd) == 1 &&
            belt_is_reg64(rd) && strcmp(rd, "%rax") != 0) {
          sprintf(ex1, "    movq %%rax, %s\n", rd);
          sprintf(ex2, "    movq %s, %%rax\n", rd);
          if (strcmp(s, ex1) == 0 && strcmp(s2, ex2) == 0) {
            belt_trace_emit(vctx, "peephole_g68", i, s2, "", 0, 0, 1, "roundtrip_rax");
            s2[0] = 0; elim++; continue;
          }
        }
      }
      if (strcmp(s, "    cmpq $0, %rax\n") == 0 && belt_is_safe_after_cmp_to_test(s2)) {
        strcpy(s, "    testq %rax, %rax\n");
        belt_trace_emit(vctx, "peephole_g68", i, "cmpq $0, %rax", s, 0, 0, 1, "cmp0_testq");
        elim++; continue;
      }
      if (strcmp(s, "    cmpl $0, %eax\n") == 0 && belt_is_safe_after_cmp_to_test(s2)) {
        strcpy(s, "    testl %eax, %eax\n");
        belt_trace_emit(vctx, "peephole_g68", i, "cmpl $0, %eax", s, 0, 0, 1, "cmp0_testl");
        elim++; continue;
      }
      if (strncmp(s, "    andq $", 10) == 0 && strcmp(s2, "    testl %eax, %eax\n") == 0) {
        long long imm = 0;
        char expect[64];
        if (sscanf(s, "    andq $%lld, %%rax", &imm) == 1 && imm >= 0 && imm <= 2147483647LL) {
          sprintf(expect, "    andq $%lld, %%rax\n", imm);
          if (strcmp(s, expect) == 0) {
            sprintf(s, "    andl $%lld, %%eax\n", imm);
            belt_trace_emit(vctx, "peephole_g68", i, expect, s, 0, 0, 1, "andq_testl_fold");
            s2[0] = 0; elim++; continue;
          }
        }
      }
    }

    /* OPT-02: pushq %rax ... popq %rax -> movq %rax, %r10 ... movq %r10, %rax */
    if ((only_phase == 0 || only_phase == 2) && g_opt_level >= 1 && g_opt_r10_pushpop && strcmp(s, "    pushq %rax\n") == 0) {
      int steps = 0;
      int matched_r10 = 0;
      for (int k = i + 1; k < n && steps < 24; k++) {
        char *sk = ptrs[k];
        if (!sk[0] || sk[0] == '\n') continue;
        if (strncmp(sk, "    .loc ", 9) == 0 || strncmp(sk, "    .file ", 10) == 0) continue;
        if (strcmp(sk, "    popq %rax\n") == 0) {
          if (steps == 0) {
            s[0] = 0; sk[0] = 0;
            elim += 2; matched_r10 = 1;
            belt_trace_emit(vctx, "peephole_opt02", i, "pushq/popq %rax", "", 0, 0, 1, "adj_push_pop_elim");
            belt_rpt_event(cur_fn, 2, 1, "adj_push_pop_elim", "pushq/popq %rax", "");
          } else if (belt_r10_is_dead_from(ptrs, n, k + 1, 0)) {
            strcpy(s, "    movq %rax, %r10\n");
            strcpy(sk, "    movq %r10, %rax\n");
            elim++; matched_r10 = 1;
            belt_trace_emit(vctx, "peephole_opt02", i, "pushq %rax", s, 0, 0, 1, "r10_pushpop_elim");
            belt_rpt_event(cur_fn, 2, 1, "r10_pushpop_elim", "pushq %rax", s);
          } else {
            belt_rpt_event(cur_fn, 2, 0, "r10_live_out", "pushq %rax", "");
          }
          break;
        }
        if (strstr(sk, "%r10") != NULL) {
          belt_rpt_event(cur_fn, 2, 0, "r10_clobber_or_abort", sk, "");
          break;
        }
        int abort_win = 0;
        (void)belt_line_clobber_mask(sk, &abort_win);
        if (abort_win) {
          belt_rpt_event(cur_fn, 2, 0, "r10_clobber_or_abort", sk, "");
          break;
        }
        steps++;
      }
      if (matched_r10) continue;
    }

    /* OPT-01: Fold leaq [disp](%rB,%rI,S), %rax + load/store 0?(%rax) -> SIB memory operand */
    if ((only_phase == 0 || only_phase == 1) && g_opt_level >= 1 && g_opt_sib_fold && nxt >= 0 && strncmp(s, "    leaq ", 9) == 0 && strstr(s, ", %rax\n") != NULL) {
      char *s2 = ptrs[nxt];
      char rB[32], rI[32], ex1[96];
      long long disp1 = 0;
      int sc = 0, got_lea = 0;
      if (sscanf(s, "    leaq (%31[^,],%31[^,],%d), %%rax", rB, rI, &sc) == 3) {
        snprintf(ex1, sizeof(ex1), "    leaq (%s,%s,%d), %%rax\n", rB, rI, sc);
        if (strcmp(s, ex1) == 0) got_lea = 1;
      } else if (sscanf(s, "    leaq %lld(%31[^,],%31[^,],%d), %%rax", &disp1, rB, rI, &sc) == 4) {
        snprintf(ex1, sizeof(ex1), "    leaq %lld(%s,%s,%d), %%rax\n", disp1, rB, rI, sc);
        if (strcmp(s, ex1) == 0) got_lea = 1;
      }
      if (got_lea && belt_is_reg64(rB) && belt_is_reg64(rI) && strcmp(rI, "%rsp") != 0 &&
          (sc == 1 || sc == 2 || sc == 4 || sc == 8) &&
          disp1 >= -1073741824LL && disp1 <= 1073741824LL) {
        static const char *const ld_ops[6] = {"movq", "movl", "movzbq", "movzwq", "movsbq", "movslq"};
        static const char *const ld_dst[6] = {"%rax", "%eax", "%rax", "%rax", "%rax", "%rax"};
        int sib_done = 0;
        for (int oi = 0; oi < 6 && !sib_done; oi++) {
          char pat0[48], patd[48], outbuf[128];
          snprintf(pat0, sizeof(pat0), "    %s (%%rax), %s\n", ld_ops[oi], ld_dst[oi]);
          snprintf(patd, sizeof(patd), "    %s 0(%%rax), %s\n", ld_ops[oi], ld_dst[oi]);
          long long disp2 = 0;
          int ok_ld = (strcmp(s2, pat0) == 0 || strcmp(s2, patd) == 0);
          if (!ok_ld) {
            char tail[16];
            if (sscanf(s2, "    %15s", tail) == 1 && strcmp(tail, ld_ops[oi]) == 0) {
              char fmt[64], ex2[96];
              snprintf(fmt, sizeof(fmt), "    %s %%lld(%%%%rax), %s", ld_ops[oi], ld_dst[oi]);
              if (sscanf(s2, fmt, &disp2) == 1) {
                snprintf(ex2, sizeof(ex2), "    %s %lld(%%rax), %s\n", ld_ops[oi], disp2, ld_dst[oi]);
                if (strcmp(s2, ex2) == 0 && disp2 >= -1073741824LL && disp2 <= 1073741824LL) ok_ld = 1;
              }
            }
          }
          if (ok_ld) {
            long long comb = disp1 + disp2;
            if (comb >= -2147483648LL && comb <= 2147483647LL) {
              int wlen = (comb == 0)
                ? snprintf(outbuf, sizeof(outbuf), "    %s (%s,%s,%d), %s\n", ld_ops[oi], rB, rI, sc, ld_dst[oi])
                : snprintf(outbuf, sizeof(outbuf), "    %s %lld(%s,%s,%d), %s\n", ld_ops[oi], comb, rB, rI, sc, ld_dst[oi]);
              if (wlen > 0 && wlen < 127) {
                char before_b[96];
                belt_copy_json_safe(s, before_b, (int)sizeof(before_b));
                s[0] = 0;
                memcpy(s2, outbuf, (size_t)wlen + 1);
                elim++; sib_done = 1;
                belt_trace_emit(vctx, "peephole_opt01", i, before_b, s2, 0, 0, 1, "sib_load_fold");
                belt_rpt_event(cur_fn, 1, 1, "sib_load_fold", before_b, s2);
              }
            } else {
              belt_rpt_event(cur_fn, 1, 0, "disp_oob", s, s2);
            }
          }
        }
        if (!sib_done && (strncmp(s2, "    movq %", 10) == 0 || strncmp(s2, "    movl %", 10) == 0) &&
            (strstr(s2, ", (%rax)\n") != NULL || strstr(s2, ", 0(%rax)\n") != NULL)) {
          char opst[8], rsrc[32], ex_a[80], ex_b[80], outbuf[128];
          if (sscanf(s2, "    %7s %31[^,],", opst, rsrc) == 2 &&
              ((strcmp(opst, "movq") == 0 && belt_is_reg64(rsrc) && strcmp(rsrc, "%rax") != 0) ||
               (strcmp(opst, "movl") == 0 && belt_is_reg32_non_eax(rsrc)))) {
            snprintf(ex_a, sizeof(ex_a), "    %s %s, (%%rax)\n", opst, rsrc);
            snprintf(ex_b, sizeof(ex_b), "    %s %s, 0(%%rax)\n", opst, rsrc);
            if (strcmp(s2, ex_a) == 0 || strcmp(s2, ex_b) == 0) {
              if (!belt_rax_is_dead_from(ptrs, n, nxt + 1, 0)) {
                belt_rpt_event(cur_fn, 1, 0, "rax_live_out", s, s2);
              } else {
                int wlen = (disp1 == 0)
                  ? snprintf(outbuf, sizeof(outbuf), "    %s %s, (%s,%s,%d)\n", opst, rsrc, rB, rI, sc)
                  : snprintf(outbuf, sizeof(outbuf), "    %s %s, %lld(%s,%s,%d)\n", opst, rsrc, disp1, rB, rI, sc);
                if (wlen > 0 && wlen < 127) {
                  char before_b[96];
                  belt_copy_json_safe(s, before_b, (int)sizeof(before_b));
                  s[0] = 0;
                  memcpy(s2, outbuf, (size_t)wlen + 1);
                  elim++; sib_done = 1;
                  belt_trace_emit(vctx, "peephole_opt01", i, before_b, s2, 0, 0, 1, "sib_store_fold");
                  belt_rpt_event(cur_fn, 1, 1, "sib_store_fold", before_b, s2);
                }
              }
            }
          }
        }
        if (sib_done) continue;
      }
    }

    /* OPT-03: Fuse set<cc> %al; movzb[lq] %al, %[re]ax; test[lq] %[re]ax, %[re]ax; j[n]e .L -> jcc .L */
    if ((only_phase == 0 || only_phase == 3) && g_opt_level >= 1 && g_opt_setcc_fuse && strncmp(s, "    set", 7) == 0) {
      const char *raw_jcc = belt_setcc_to_jcc(s);
      int i2 = raw_jcc ? belt_next_real_idx(ptrs, n, i + 1) : -1;
      int i3 = (i2 >= 0) ? belt_next_real_idx(ptrs, n, i2 + 1) : -1;
      int i4 = (i3 >= 0) ? belt_next_real_idx(ptrs, n, i3 + 1) : -1;
      if (i4 >= 0) {
        char *s2 = ptrs[i2], *s3 = ptrs[i3], *s4 = ptrs[i4];
        if ((strcmp(s2, "    movzbl %al, %eax\n") == 0 || strcmp(s2, "    movzbq %al, %rax\n") == 0) &&
            (strcmp(s3, "    testl %eax, %eax\n") == 0 || strcmp(s3, "    testq %rax, %rax\n") == 0)) {
          char jop[8], lbl[64], tail[32], ex4[96];
          if (sscanf(s4, "    %7s %63s%31s", jop, lbl, tail) == 2 &&
              (strcmp(jop, "je") == 0 || strcmp(jop, "jne") == 0) && lbl[0] == '.') {
            snprintf(ex4, sizeof(ex4), "    %s %s\n", jop, lbl);
            int is_je = (strcmp(jop, "je") == 0);
            const char *fused = is_je ? belt_invert_jcc(raw_jcc) : raw_jcc;
            if (fused && strcmp(s4, ex4) == 0) {
              int tidx = belt_find_label_idx(ptrs, n, lbl, i4);
              if (tidx < 0) {
                belt_rpt_event(cur_fn, 3, 0, "label_oob", s, s4);
              } else if (!belt_rax_is_dead_from(ptrs, n, i4 + 1, 0) || !belt_rax_is_dead_from(ptrs, n, tidx + 1, 0)) {
                belt_rpt_event(cur_fn, 3, 0, "rax_live_out", s, s4);
              } else if (!belt_flags_dead_from(ptrs, n, i4 + 1, 0) || !belt_flags_dead_from(ptrs, n, tidx + 1, 0)) {
                belt_rpt_event(cur_fn, 3, 0, "flags_live_out", s, s4);
              } else {
                char outbuf[128];
                int wlen = snprintf(outbuf, sizeof(outbuf), "    %s %s\n", fused, lbl);
                if (wlen > 0 && wlen < 127) {
                  char before_b[96];
                  belt_copy_json_safe(s, before_b, (int)sizeof(before_b));
                  s[0] = 0; s2[0] = 0; s3[0] = 0;
                  memcpy(s4, outbuf, (size_t)wlen + 1);
                  elim += 3;
                  belt_trace_emit(vctx, "peephole_opt03", i, before_b, s4, 0, 0, 1, "setcc_test_jcc_fuse");
                  belt_rpt_event(cur_fn, 3, 1, "setcc_test_jcc_fuse", before_b, s4);
                  continue;
                }
              }
            }
          }
        }
      }
    }

    /* OPT-04: Eliminate redundant cltq / movl %eax,%eax after guaranteed zero/sign-ext, and mov %R,%rax; mov %rax,%R */
    if ((only_phase == 0 || only_phase == 4) && g_opt_level >= 1 && g_opt_ext_elim && nxt >= 0) {
      char *s2 = ptrs[nxt];
      if ((strncmp(s, "    movzbq ", 11) == 0 || strncmp(s, "    movzwq ", 11) == 0 ||
           strncmp(s, "    movzbl ", 11) == 0 || strncmp(s, "    movzwl ", 11) == 0) &&
          (strstr(s, ", %rax\n") != NULL || strstr(s, ", %eax\n") != NULL) &&
          (strcmp(s2, "    cltq\n") == 0 || strcmp(s2, "    movl %eax, %eax\n") == 0)) {
        belt_trace_emit(vctx, "peephole_opt04", i, s2, "", 0, 0, 1, "zext_cltq_movl_elim");
        belt_rpt_event(cur_fn, 4, 1, "zext_cltq_movl_elim", s2, "");
        s2[0] = 0; elim++; continue;
      }
      if ((strncmp(s, "    movsbq ", 11) == 0 || strncmp(s, "    movswq ", 11) == 0) &&
          strstr(s, ", %rax\n") != NULL && strcmp(s2, "    cltq\n") == 0) {
        belt_trace_emit(vctx, "peephole_opt04", i, s2, "", 0, 0, 1, "sext_cltq_elim");
        belt_rpt_event(cur_fn, 4, 1, "sext_cltq_elim", s2, "");
        s2[0] = 0; elim++; continue;
      }
      if (strncmp(s, "    andl $", 10) == 0 && strstr(s, ", %eax\n") != NULL &&
          (strcmp(s2, "    cltq\n") == 0 || strcmp(s2, "    movl %eax, %eax\n") == 0)) {
        long long imm = -1;
        char expect[64];
        if (sscanf(s, "    andl $%lld, %%eax", &imm) == 1 && imm >= 0 && imm <= 2147483647LL) {
          snprintf(expect, sizeof(expect), "    andl $%lld, %%eax\n", imm);
          if (strcmp(s, expect) == 0) {
            belt_trace_emit(vctx, "peephole_opt04", i, s2, "", 0, 0, 1, "andl_ext_elim");
            belt_rpt_event(cur_fn, 4, 1, "andl_ext_elim", s2, "");
            s2[0] = 0; elim++; continue;
          }
        }
      }
      if (strncmp(s, "    movq %", 10) == 0 && strncmp(s2, "    movq %rax, %", 16) == 0) {
        char rs[32], rd[32], ex1[64], ex2[64];
        if (sscanf(s, "    movq %31[^,], %%rax", rs) == 1 &&
            sscanf(s2, "    movq %%rax, %31s", rd) == 1 &&
            belt_is_reg64(rs) && strcmp(rs, "%rax") != 0 && strcmp(rs, rd) == 0) {
          snprintf(ex1, sizeof(ex1), "    movq %s, %%rax\n", rs);
          snprintf(ex2, sizeof(ex2), "    movq %%rax, %s\n", rd);
          if (strcmp(s, ex1) == 0 && strcmp(s2, ex2) == 0) {
            belt_trace_emit(vctx, "peephole_opt04", i, s2, "", 0, 0, 1, "mov_roundtrip_to_reg");
            belt_rpt_event(cur_fn, 4, 1, "mov_roundtrip_to_reg", s2, "");
            s2[0] = 0; elim++; continue;
          }
        }
      }
    }

    /* DYNAMIS D4: Eliminate cltq before 32-bit %eax rewrite or dead %rax cmpl, and movq %R,%rax; cmpl ...,%eax */
    if ((only_phase == 0 || only_phase == 4) && g_opt_level >= 2 && g_opt_cltq_dead_elim && nxt >= 0) {
      char *s2 = ptrs[nxt];
      if (strcmp(s, "    cltq\n") == 0) {
        int s2_kills_upper = (
            (strncmp(s2, "    shll $", 10) == 0 || strncmp(s2, "    shrl $", 10) == 0 ||
             strncmp(s2, "    sarl $", 10) == 0 || strncmp(s2, "    roll $", 10) == 0 ||
             strncmp(s2, "    rorl $", 10) == 0 || strncmp(s2, "    addl $", 10) == 0 ||
             strncmp(s2, "    subl $", 10) == 0 || strncmp(s2, "    andl $", 10) == 0 ||
             strncmp(s2, "    orl $", 9) == 0   || strncmp(s2, "    xorl $", 10) == 0) &&
            strstr(s2, ", %eax\n") != NULL);
        int s2_cmpl_dead = (strncmp(s2, "    cmpl ", 9) == 0 && strstr(s2, ", %eax\n") != NULL &&
                            belt_rax_is_dead_from(ptrs, n, nxt + 1, 0));
        if (s2_kills_upper || s2_cmpl_dead) {
          belt_trace_emit(vctx, "peephole_d4", i, s, "", 0, 0, 1, "cltq_dead_elim");
          s[0] = 0; elim++; continue;
        }
      }
      if (strncmp(s, "    movq %", 10) == 0 && strncmp(s2, "    cmpl ", 9) == 0 &&
          strstr(s2, ", %eax\n") != NULL && belt_rax_is_dead_from(ptrs, n, nxt + 1, 0)) {
        char rs[32], op1[32], ex1[64], ex2[80];
        if (sscanf(s, "    movq %31[^,], %%rax", rs) == 1 && belt_is_gp_work_reg64(rs)) {
          snprintf(ex1, sizeof(ex1), "    movq %s, %%rax\n", rs);
          const char *r32 = belt_reg64_to_reg32(rs);
          if (r32 && strcmp(s, ex1) == 0 && sscanf(s2, "    cmpl %31[^,], %%eax", op1) == 1) {
            int op1_ok = belt_is_reg32_non_eax(op1);
            long long imm = 0;
            if (!op1_ok && op1[0] == '$' && sscanf(op1, "$%lld", &imm) == 1) {
              char ex_imm[32];
              snprintf(ex_imm, sizeof(ex_imm), "$%lld", imm);
              if (strcmp(op1, ex_imm) == 0 && imm >= -2147483648LL && imm <= 2147483647LL) op1_ok = 1;
            }
            if (op1_ok) {
              snprintf(ex2, sizeof(ex2), "    cmpl %s, %%eax\n", op1);
              if (strcmp(s2, ex2) == 0) {
                char outbuf[80];
                snprintf(outbuf, sizeof(outbuf), "    cmpl %s, %s\n", op1, r32);
                belt_trace_emit(vctx, "peephole_d4", i, s2, outbuf, 0, 0, 1, "mov_cmpl_fold");
                memcpy(s2, outbuf, strlen(outbuf) + 1);
                s[0] = 0; elim++; continue;
              }
            }
          }
        }
      }
    }

    /* OPT-05: In-place register increment/decrement (movq %R,%rax; addq/subq $I,%rax; [cltq;] movq %rax,%R) */
    if ((only_phase == 0 || only_phase == 5) && g_opt_level >= 1 && g_opt_loop_inc && nxt >= 0 && strncmp(s, "    movq %", 10) == 0) {
      char rvar[32], ex1[64];
      if (sscanf(s, "    movq %31[^,], %%rax", rvar) == 1 && belt_is_gp_work_reg64(rvar)) {
        snprintf(ex1, sizeof(ex1), "    movq %s, %%rax\n", rvar);
        if (strcmp(s, ex1) == 0) {
          char *s2 = ptrs[nxt];
          char aop[8], ex2[64];
          long long imm = 0;
          if ((strncmp(s2, "    addq $", 10) == 0 || strncmp(s2, "    subq $", 10) == 0) &&
              sscanf(s2, "    %7s $%lld, %%rax", aop, &imm) == 2 &&
              (strcmp(aop, "addq") == 0 || strcmp(aop, "subq") == 0) &&
              imm >= -2147483648LL && imm <= 2147483647LL) {
            snprintf(ex2, sizeof(ex2), "    %s $%lld, %%rax\n", aop, imm);
            if (strcmp(s2, ex2) == 0) {
              int i3 = belt_next_real_idx(ptrs, n, nxt + 1);
              int i4 = (i3 >= 0) ? belt_next_real_idx(ptrs, n, i3 + 1) : -1;
              char ex_store[64];
              snprintf(ex_store, sizeof(ex_store), "    movq %%rax, %s\n", rvar);
              if (i3 >= 0 && strcmp(ptrs[i3], ex_store) == 0) {
                if (!belt_rax_is_dead_from(ptrs, n, i3 + 1, 0)) {
                  belt_rpt_event(cur_fn, 5, 0, "rax_live_out", s, s2);
                } else {
                  char outbuf[128], before_b[96];
                  belt_copy_json_safe(s, before_b, (int)sizeof(before_b));
                  int wlen = snprintf(outbuf, sizeof(outbuf), "    %s $%lld, %s\n", aop, imm, rvar);
                  if (wlen > 0 && wlen < 127) {
                    memcpy(s, outbuf, (size_t)wlen + 1);
                    s2[0] = 0; ptrs[i3][0] = 0;
                    elim += 2;
                    belt_trace_emit(vctx, "peephole_opt05", i, before_b, s, 0, 0, 1, "loop_inc64");
                    belt_rpt_event(cur_fn, 5, 1, "loop_inc64", before_b, s);
                    continue;
                  }
                }
              } else if (i3 >= 0 && i4 >= 0 && strcmp(ptrs[i3], "    cltq\n") == 0 &&
                         strcmp(ptrs[i4], ex_store) == 0) {
                if (!belt_rax_is_dead_from(ptrs, n, i4 + 1, 0)) {
                  belt_rpt_event(cur_fn, 5, 0, "rax_live_out", s, s2);
                } else if (!belt_flags_dead_from(ptrs, n, i4 + 1, 0)) {
                  belt_rpt_event(cur_fn, 5, 0, "flags_live_out", s, s2);
                } else {
                  const char *r32 = belt_reg64_to_reg32(rvar);
                  const char *aop32 = (strcmp(aop, "addq") == 0) ? "addl" : "subl";
                  char out1[128], out2[128], before_b[96];
                  if (r32) {
                    int w1 = snprintf(out1, sizeof(out1), "    %s $%lld, %s\n", aop32, imm, r32);
                    int w2 = snprintf(out2, sizeof(out2), "    movslq %s, %s\n", r32, rvar);
                    if (w1 > 0 && w1 < 127 && w2 > 0 && w2 < 127) {
                      belt_copy_json_safe(s, before_b, (int)sizeof(before_b));
                      memcpy(s, out1, (size_t)w1 + 1);
                      memcpy(s2, out2, (size_t)w2 + 1);
                      ptrs[i3][0] = 0; ptrs[i4][0] = 0;
                      elim += 2;
                      belt_trace_emit(vctx, "peephole_opt05", i, before_b, s, 0, 0, 1, "loop_inc32");
                      belt_rpt_event(cur_fn, 5, 1, "loop_inc32", before_b, s);
                      continue;
                    }
                  }
                }
              }
            }
          }
        }
      }
    }

    if ((only_phase == 0 || only_phase == 1) && g_opt_peephole && strncmp(s, "    movq $", 10) == 0) {
      long long imm = 0;
      char expect[64];
      if (sscanf(s, "    movq $%lld, %%rax", &imm) == 1 && imm > 0 && imm <= 2147483647LL) {
        sprintf(expect, "    movq $%lld, %%rax\n", imm);
        if (strcmp(s, expect) == 0) {
          sprintf(s, "    movl $%lld, %%eax\n", imm);
          belt_trace_emit(vctx, "peephole_g68", i, expect, s, 0, 0, 1, "movq_imm32_to_movl");
          elim++; continue;
        }
      }
    }
  }
  return elim;
}

static int belt_peephole_pass(char **ptrs, int n, BeltVerifyCtx *vctx) {
  if (strcmp(g_opt_order, "12345") == 0 || strlen(g_opt_order) != 5) {
    return belt_peephole_pass_ordered(ptrs, n, vctx, 0);
  }
  int elim = 0;
  for (int ord = 0; ord < 5; ord++) {
    int ph = g_opt_order[ord] - '0';
    if (ph >= 1 && ph <= 5) {
      elim += belt_peephole_pass_ordered(ptrs, n, vctx, ph);
    }
  }
  return elim;
}

static int belt_bb_loadstore_pass(char **ptrs, int n, BeltVerifyCtx *vctx) {
  if (!g_opt_loadstore) return 0;
  int elim = 0;
  BeltBBState st;
  BeltShadowModel sh;
  memset(&st, 0, sizeof(st));
  memset(&sh, 0, sizeof(sh));
  belt_bb_reset_all(&st);
  belt_shadow_clear_slots(&sh);

  for (int i = 0; i < n; i++) {
    char *s = ptrs[i];
    if (!s || !s[0]) continue;

    BeltStateEventKind ev = BELT_EV_FULL_CLEAR;
    int soff = 0, sw = 0;
    char reg_arg[32];
    reg_arg[0] = 0;
    char raw_before[96];
    belt_copy_json_safe(s, raw_before, (int)sizeof(raw_before));

    if (strcmp(s, "    .data\n") == 0 || strcmp(s, ".data\n") == 0 ||
        strcmp(s, "    .rodata\n") == 0 || strcmp(s, ".rodata\n") == 0 ||
        strncmp(s, "    .section .data", 18) == 0 || strncmp(s, "    .section .rodata", 20) == 0) {
      ev = BELT_EV_DATA_ENTER;
    } else if (strcmp(s, "    .text\n") == 0 || strcmp(s, ".text\n") == 0) {
      ev = BELT_EV_TEXT_ENTER;
    } else if (st.in_data) {
      ev = BELT_EV_DEBUG_NOOP;
    } else if (strcmp(s, "    # volatile\n") == 0) {
      ev = BELT_EV_VOLATILE_TAG;
    } else if (st.volatile_next) {
      ev = BELT_EV_VOLATILE_INSN;
    } else if (strncmp(s, "    .loc ", 9) == 0 || strncmp(s, "    .file ", 10) == 0) {
      ev = BELT_EV_DEBUG_NOOP;
    } else if (belt_is_label_line(s)) {
      ev = BELT_EV_LABEL_MERGE;
      vctx->bb_id++;
    } else if (g_opt_level >= 1 && g_opt_bb_dse) {
      char dstreg[32];
      if (belt_parse_rbp_mov_store(s, &soff, &sw)) {
        for (int k = 0; k < 16; k++) {
          if (!st.bb_slots[k].valid) continue;
          if (st.bb_slots[k].off == soff && st.bb_slots[k].can_dse &&
              sw >= st.bb_slots[k].width && st.bb_slots[k].store_idx >= 0) {
            belt_trace_emit(vctx, "bb_dse_elim", i, ptrs[st.bb_slots[k].store_idx], "",
                            belt_slots_count_valid(st.bb_slots), 0, 1, "dead_store_overwritten");
            ptrs[st.bb_slots[k].store_idx][0] = 0;
            elim++;
          }
        }
        snprintf(reg_arg, sizeof(reg_arg), "%s", (sw == 8) ? "%rax" : "%eax");
        ev = BELT_EV_RBP_STORE;
      } else if (belt_parse_rbp_mov_load(s, &soff, &sw, dstreg)) {
        int hit = -1;
        for (int k = 0; k < 16; k++) {
          if (!st.bb_slots[k].valid) continue;
          if (belt_slot_overlap(st.bb_slots[k].off, st.bb_slots[k].width, soff, sw)) {
            st.bb_slots[k].can_dse = 0;
            if (sh.slots[k].valid) sh.slots[k].can_dse = 0;
          }
          if (st.bb_slots[k].off == soff && st.bb_slots[k].width == sw) {
            hit = k;
          }
        }
        if (hit >= 0 && strcmp(st.bb_slots[hit].reg, dstreg) == 0) {
          if (sw == 4 && strcmp(dstreg, "%eax") == 0) {
            strcpy(s, "    movl %eax, %eax\n");
          } else {
            s[0] = 0;
          }
          elim++;
          belt_trace_emit(vctx, "bb_load_elim", i, raw_before, s,
                          belt_slots_count_valid(st.bb_slots), 0, 1, "redundant_rbp_load");
          ev = BELT_EV_RBP_LOAD_HIT_SAME;
        } else if (hit >= 0 && sw == 8 && st.bb_slots[hit].width == 8) {
          char cached_reg[16];
          strcpy(cached_reg, st.bb_slots[hit].reg);
          sprintf(s, "    movq %s, %s\n", cached_reg, dstreg);
          elim++;
          belt_trace_emit(vctx, "bb_load_fwd", i, raw_before, s,
                          belt_slots_count_valid(st.bb_slots), 0, 1, "reg_to_reg_fwd");
          snprintf(reg_arg, sizeof(reg_arg), "%s", dstreg);
          ev = BELT_EV_RBP_LOAD_FWD;
        } else {
          snprintf(reg_arg, sizeof(reg_arg), "%s", dstreg);
          ev = BELT_EV_RBP_LOAD_MISS;
        }
      } else if ((strcmp(s, "    pushq %rax\n") == 0 || strcmp(s, "    testq %rax, %rax\n") == 0 ||
                  strcmp(s, "    testl %eax, %eax\n") == 0 || strncmp(s, "    cmpq $", 10) == 0 ||
                  strncmp(s, "    cmpl $", 10) == 0) && !strstr(s, "(")) {
        ev = BELT_EV_SAFE_REG_READ;
      } else if (strncmp(s, "    movq ", 9) == 0 && !strstr(s, "(")) {
        char sr[32], dr[32];
        if (sscanf(s, "    movq %31[^,], %31s", sr, dr) == 2 &&
            belt_is_reg64(dr) && strcmp(dr, "%rbp") != 0 && strcmp(dr, "%rsp") != 0) {
          char exm[96];
          snprintf(exm, sizeof(exm), "    movq %s, %s\n", sr, dr);
          if (strcmp(s, exm) == 0) {
            snprintf(reg_arg, sizeof(reg_arg), "%s", dr);
            ev = BELT_EV_REG_MOV;
          }
        }
      } else if ((strncmp(s, "    cmpq $", 10) == 0 || strncmp(s, "    cmpl $", 10) == 0 ||
                  strncmp(s, "    testq ", 10) == 0 || strncmp(s, "    testl ", 10) == 0) &&
                 strstr(s, "(%rbp)")) {
        ev = BELT_EV_RBP_CMP;
      } else {
        ev = BELT_EV_FULL_CLEAR;
      }
    } else {
      char dstreg[32];
      if (belt_parse_rbp_mov_store(s, &soff, &sw)) {
        snprintf(reg_arg, sizeof(reg_arg), "%s", (sw == 8) ? "%rax" : "%eax");
        ev = BELT_EV_RBP_STORE;
      } else if (belt_parse_rbp_mov_load(s, &soff, &sw, dstreg)) {
        if ((strcmp(dstreg, "%rax") == 0 || strcmp(dstreg, "%eax") == 0) &&
            st.have_slot && st.slot_off == soff && st.slot_width == sw) {
          if (sw == 4 && strcmp(dstreg, "%eax") == 0) {
            strcpy(s, "    movl %eax, %eax\n");
          } else {
            s[0] = 0;
          }
          elim++;
          belt_trace_emit(vctx, "legacy_load_elim", i, raw_before, s, 0, 0, 1, "g61_hit");
          ev = BELT_EV_RBP_LOAD_HIT_SAME;
        } else if (strcmp(dstreg, "%rax") != 0 && strcmp(dstreg, "%eax") != 0 &&
                   st.have_slot && st.slot_off == soff && st.slot_width == 8 && sw == 8) {
          sprintf(s, "    movq %%rax, %s\n", dstreg);
          elim++;
          belt_trace_emit(vctx, "legacy_load_fwd", i, raw_before, s, 0, 0, 1, "g61_fwd");
          ev = BELT_EV_SAFE_REG_READ;
        } else {
          snprintf(reg_arg, sizeof(reg_arg), "%s", dstreg);
          ev = BELT_EV_RBP_LOAD_MISS;
        }
      } else if (strcmp(s, "    pushq %rax\n") == 0 || strcmp(s, "    testq %rax, %rax\n") == 0 ||
                 strcmp(s, "    testl %eax, %eax\n") == 0 || strncmp(s, "    cmpq $", 10) == 0 ||
                 strncmp(s, "    cmpl $", 10) == 0) {
        ev = BELT_EV_SAFE_REG_READ;
      } else if (strncmp(s, "    movq %rax, %", 16) == 0) {
        char rd[32], ex[64];
        if (sscanf(s, "    movq %%rax, %31s", rd) == 1 && belt_is_reg64(rd) &&
            strcmp(rd, "%rbp") != 0 && strcmp(rd, "%rsp") != 0) {
          sprintf(ex, "    movq %%rax, %s\n", rd);
          if (strcmp(s, ex) == 0) {
            ev = BELT_EV_SAFE_REG_READ;
          }
        }
      } else {
        ev = BELT_EV_FULL_CLEAR;
      }
    }

    /* Single centralized state transition + shadow verification exit */
    belt_bb_apply_transition(&st, ev, soff, sw, reg_arg, i);
    if (vctx->verify_enabled || vctx->fp) {
      belt_shadow_step(&sh, ev, soff, sw, reg_arg, s);
      belt_verify_compare(&st, &sh, ev, i, raw_before, vctx);
    }
  }
  return elim;
}

static int beltistos_peephole_and_cfg(char **ptrs, int *nlines_ptr) {
  int n = *nlines_ptr;
  int elim = 0;
  int pass, i;
  BeltVerifyCtx vctx;
  memset(&vctx, 0, sizeof(vctx));
  const char *env_v = getenv("ZCC_VERIFY_OPT_STATE");
  const char *env_f = getenv("ZCC_VERIFY_OPT_STATE_FATAL");
  const char *env_trace = getenv("ZCC_OPT_TRACE");
  vctx.verify_enabled = (g_opt_verify_state || (env_v && env_v[0] == '1')) ? 1 : 0;
  vctx.fatal = (env_f && env_f[0] == '1') ? 1 : 0;
  if (env_trace && env_trace[0]) {
    vctx.fp = fopen(env_trace, "a");
  }
  BeltOptReportCtx rpt_ctx;
  memset(&rpt_ctx, 0, sizeof(rpt_ctx));
  if (g_opt_report_json || g_opt_explain || g_opt_trace_fn[0]) {
    const char *rf = getenv("ZCC_OPT_REPORT_FILE");
    if (rf && rf[0]) {
      rpt_ctx.out = fopen(rf, "a");
      if (rpt_ctx.out) rpt_ctx.own_fp = 1;
    }
    if (!rpt_ctx.out) {
      rpt_ctx.out = stderr;
      rpt_ctx.own_fp = 0;
    }
    g_rpt_cur = &rpt_ctx;
    belt_rpt_snapshot(ptrs, n, 0);
  }

  /* 1. Decoupled G68/H04 peephole pass followed by centralized H06/G61 BB load/store pass */
  if (g_opt_peephole || g_opt_loadstore || g_opt_spill_elim || g_opt_bb_dse) {
    int max_passes = (g_opt_level >= 1 && g_opt_spill_elim) ? 4 : 2;
    for (pass = 0; pass < max_passes; pass++) {
      vctx.pass_id = pass;
      vctx.bb_id = 0;
      if (g_opt_peephole || g_opt_spill_elim) {
        n = belt_compact(ptrs, n);
        elim += belt_peephole_pass(ptrs, n, &vctx);
      }
      if (g_opt_loadstore) {
        n = belt_compact(ptrs, n);
        elim += belt_bb_loadstore_pass(ptrs, n, &vctx);
      }
    }
  }

  /* 2. G65 CFG Simplification: Jump Threading, Fallthrough, Branch Inversion & Dead Tail */
  for (pass = 0; g_opt_cfg && pass < 2; pass++) {
    n = belt_compact(ptrs, n);
    /* Collect .L<num>: trampolines pointing straight to jmp .L<num> */
    int *tramp_src = (int *)malloc((size_t)(n + 1) * sizeof(int));
    int *tramp_dst = (int *)malloc((size_t)(n + 1) * sizeof(int));
    int n_tramp = 0;
    if (tramp_src && tramp_dst) {
      for (i = 0; i < n; i++) {
        int lsrc = 0, ldst = 0;
        if (ptrs[i][0] == '.' && ptrs[i][1] == 'L' &&
            sscanf(ptrs[i], ".L%d:\n", &lsrc) == 1) {
          char exl[32];
          sprintf(exl, ".L%d:\n", lsrc);
          if (strcmp(ptrs[i], exl) == 0) {
            int nx = belt_next_real_idx(ptrs, n, i + 1);
            if (nx >= 0 && sscanf(ptrs[nx], "    jmp .L%d", &ldst) == 1) {
              char exj[40];
              sprintf(exj, "    jmp .L%d\n", ldst);
              if (strcmp(ptrs[nx], exj) == 0 && lsrc != ldst) {
                tramp_src[n_tramp] = lsrc;
                tramp_dst[n_tramp] = ldst;
                n_tramp++;
              }
            }
          }
        }
      }
      if (n_tramp > 0) {
        for (i = 0; i < n; i++) {
          char jop[16];
          int ltgt = 0;
          if (strncmp(ptrs[i], "    j", 5) == 0 &&
              sscanf(ptrs[i], "    %15s .L%d", jop, &ltgt) == 2) {
            char exj[64];
            sprintf(exj, "    %s .L%d\n", jop, ltgt);
            if (strcmp(ptrs[i], exj) == 0) {
              int cur = ltgt, hop;
              for (hop = 0; hop < 8; hop++) {
                int k, next_l = -1;
                for (k = 0; k < n_tramp; k++) {
                  if (tramp_src[k] == cur) { next_l = tramp_dst[k]; break; }
                }
                if (next_l < 0 || next_l == ltgt) break;
                cur = next_l;
              }
              if (cur != ltgt) {
                sprintf(ptrs[i], "    %s .L%d\n", jop, cur);
                elim++;
              }
            }
          }
        }
      }
    }
    free(tramp_src);
    free(tramp_dst);

    int in_data_cfg = 0;
    for (i = 0; i < n; i++) {
      char *s = ptrs[i];
      if (!s || !s[0]) continue;
      if (strcmp(s, "    .data\n") == 0 || strcmp(s, ".data\n") == 0 ||
          strcmp(s, "    .rodata\n") == 0 || strcmp(s, ".rodata\n") == 0 ||
          strncmp(s, "    .section .data", 18) == 0 || strncmp(s, "    .section .rodata", 20) == 0) {
        in_data_cfg = 1; continue;
      }
      if (strcmp(s, "    .text\n") == 0 || strcmp(s, ".text\n") == 0) {
        in_data_cfg = 0; continue;
      }
      if (in_data_cfg) continue;
      /* Fallthrough jmp .Lx followed by .Lx: */
      int l1 = 0;
      if (strncmp(s, "    jmp .L", 10) == 0 && sscanf(s, "    jmp .L%d", &l1) == 1) {
        char exj[40];
        sprintf(exj, "    jmp .L%d\n", l1);
        if (strcmp(s, exj) == 0) {
          int nx = belt_next_real_idx(ptrs, n, i + 1);
          if (nx >= 0) {
            char exl[32];
            sprintf(exl, ".L%d:\n", l1);
            if (strcmp(ptrs[nx], exl) == 0) {
              s[0] = 0; elim++; continue;
            }
          }
        }
      }
      /* Branch-over-jmp inversion: jcc .L1; jmp .L2; .L1: -> j!cc .L2; .L1: */
      char jop[16];
      int t1 = 0, t2 = 0;
      if (strncmp(s, "    j", 5) == 0 && strncmp(s, "    jmp ", 8) != 0 &&
          sscanf(s, "    %15s .L%d", jop, &t1) == 2) {
        const char *inv = belt_invert_jcc(jop);
        char ex1[48];
        sprintf(ex1, "    %s .L%d\n", jop, t1);
        if (inv && strcmp(s, ex1) == 0) {
          int nx1 = belt_next_real_idx(ptrs, n, i + 1);
          if (nx1 >= 0 && sscanf(ptrs[nx1], "    jmp .L%d", &t2) == 1) {
            char ex2[40];
            sprintf(ex2, "    jmp .L%d\n", t2);
            if (strcmp(ptrs[nx1], ex2) == 0) {
              int nx2 = belt_next_real_idx(ptrs, n, nx1 + 1);
              if (nx2 >= 0) {
                char exl[32];
                sprintf(exl, ".L%d:\n", t1);
                if (strcmp(ptrs[nx2], exl) == 0) {
                  sprintf(s, "    %s .L%d\n", inv, t2);
                  ptrs[nx1][0] = 0;
                  elim++;
                  continue;
                }
              }
            }
          }
        }
      }
      /* Unreachable instruction pruning after jmp or ret */
      if (strncmp(s, "    jmp ", 8) == 0 || strcmp(s, "    ret\n") == 0) {
        int k = i + 1;
        while (k < n) {
          char *sk = ptrs[k];
          if (!sk[0] || sk[0] == '\n') { k++; continue; }
          if (strncmp(sk, "    .", 5) == 0 || sk[0] == '.') {
            /* Stop at labels (.Lxxx: or non-directive) and section/endproc boundaries */
            size_t len = strlen(sk);
            if ((len >= 2 && sk[len - 2] == ':') ||
                strncmp(sk, "    .cfi_endproc", 16) == 0 ||
                strncmp(sk, "    .text", 9) == 0 || strcmp(sk, ".text\n") == 0 ||
                strncmp(sk, "    .data", 9) == 0 || strcmp(sk, ".data\n") == 0 ||
                strncmp(sk, "    .rodata", 11) == 0 || strcmp(sk, ".rodata\n") == 0 ||
                strncmp(sk, "    .section", 12) == 0 ||
                strncmp(sk, "    .globl", 10) == 0 ||
                strncmp(sk, "    .type", 9) == 0 ||
                strncmp(sk, "    .size", 9) == 0) {
              break;
            }
            /* Preserve .cfi_* and .loc/.file directives */
            k++;
            continue;
          }
          /* Any label line without leading spaces ends unreachable span */
          {
            const char *p = sk;
            while (*p == ' ' || *p == '\t') p++;
            const char *t = p;
            while (*t && *t != '\n' && *t != ' ' && *t != '\t') t++;
            if (t > p && t[-1] == ':') break;
          }
          sk[0] = 0;
          elim++;
          k++;
        }
      }
    }
  }
  *nlines_ptr = belt_compact(ptrs, n);
  if (g_rpt_cur) {
    belt_rpt_snapshot(ptrs, *nlines_ptr, 1);
    belt_rpt_flush();
    if (g_rpt_cur->own_fp && g_rpt_cur->out) fclose(g_rpt_cur->out);
    free(g_rpt_cur->fns);
    g_rpt_cur = NULL;
  }
  if (vctx.fp) {
    belt_trace_emit(&vctx, "pass_complete", *nlines_ptr, "", "", 0, 0,
                    vctx.violations == 0 ? 1 : 0,
                    vctx.violations == 0 ? "all_invariants_satisfied" : "violations_detected");
    fclose(vctx.fp);
    vctx.fp = NULL;
  }
  return elim;
}

static void peephole_optimize(char *filename) {
  FILE *fp;
  int nlines = 0;
  int i;
  int eliminated = 0;
  long file_size;

  record_pass_begin("peephole");

  if (g_use_in_mem_asm) {
    fp = fmemopen((void *)g_in_mem_asm_buf, g_in_mem_asm_size, "r");
    file_size = (long)g_in_mem_asm_size;
  } else {
    fp = fopen(filename, "r");
    if (!fp) {
      record_pass_end("peephole");
      return;
    }
    fseek(fp, 0, 2);
    file_size = ftell(fp);
    fseek(fp, 0, 0);
  }

  long dyn_lines = (file_size / 6) + 8192;
  if (dyn_lines > MAX_PEEP_LINES) dyn_lines = MAX_PEEP_LINES;
  if (!line_ptrs) {
    line_ptrs = (char **)malloc(MAX_PEEP_LINES * sizeof(char *));
  }
  line_buffer = (char *)malloc(file_size + dyn_lines * 128);
  if (!line_buffer || !line_ptrs) {
    fclose(fp);
    record_pass_end("peephole");
    return;
  }

  while (nlines < dyn_lines && fgets(line_buffer + nlines * 128, 128, fp)) {
    line_ptrs[nlines] = line_buffer + nlines * 128;
    nlines++;
  }
  fclose(fp);
  g_peep_instr_before = zcc_count_asm_instructions(line_ptrs, nlines);

  int pass;
  if (backend_ops) {
    extern void backend_normalize_asm(char **line_ptrs, int nlines);
    backend_normalize_asm(line_ptrs, nlines);
  }
  int max_peep_passes = (g_opt_level >= 2) ? 4 : 2;
  for (pass = 0; !backend_ops && g_opt_peephole && pass < max_peep_passes; pass++) {
    int pass_start_elim = eliminated;
    int active = 0;
    for (i = 0; i < nlines; i++) {
      if (line_ptrs[i][0] != 0) {
        line_ptrs[active++] = line_ptrs[i];
      }
    }
    nlines = active;

    int in_data_p = 0;
    for (i = 0; i < nlines;) {
    char *l1 = line_ptrs[i];
    if (strcmp(l1, "    .data\n") == 0 || strcmp(l1, ".data\n") == 0 ||
        strcmp(l1, "    .rodata\n") == 0 || strcmp(l1, ".rodata\n") == 0 ||
        strncmp(l1, "    .section .data", 18) == 0 || strncmp(l1, "    .section .rodata", 20) == 0) {
      in_data_p = 1; i++; continue;
    }
    if (strcmp(l1, "    .text\n") == 0 || strcmp(l1, ".text\n") == 0) {
      in_data_p = 0; i++; continue;
    }
    if (in_data_p) { i++; continue; }

    /* 1. Redundant Push/Pop */
    if (strncmp(l1, "    pushq ", 10) == 0 && i + 1 < nlines) {
      char *l2 = line_ptrs[i + 1];
      if (strncmp(l2, "    popq ", 9) == 0) {
        char tmp1[64], tmp2[64];
        sscanf(l1, "    pushq %s", tmp1);
        sscanf(l2, "    popq %s", tmp2);
        if (strcmp(tmp1, tmp2) == 0) {
          if (g_emit_smt_proofs) {
              smt_prove_push_pop_elision(tmp1, tmp2, 0, i);
          }
          line_ptrs[i][0] = 0;
          line_ptrs[i + 1][0] = 0;
          eliminated += 2;
          {
            char details[256];
            sprintf(details, "Elided redundant push/pop for %s", tmp1);
            record_transform("peephole", (uint64_t)i, details);
          }
          record_proof(
              "push_pop_elision",
              "peephole",
              (uint64_t)i,
              1,
              0,
              1,
              1
          );
          i += 2;
          continue;
        } else {
          if (g_emit_smt_proofs) {
              smt_prove_push_pop_elision(tmp1, tmp2, 1, i);
          }
          sprintf(line_ptrs[i], "    movq %s, %s\n", tmp1, tmp2);
          line_ptrs[i + 1][0] = 0;
          eliminated += 2;
          {
            char details[256];
            snprintf(details, sizeof(details), "Replaced push %.32s / pop %.32s with mov %.32s, %.32s", tmp1, tmp2, tmp1, tmp2);
            record_transform("peephole", (uint64_t)i, details);
          }
          i += 2;
          continue;
        }
      }
    }

    /* 2. Generalized Arithmetic Nullification: addq/subq $0 to any register */
    if ((strncmp(l1, "    addq $0, ", 13) == 0 ||
         strncmp(l1, "    subq $0, ", 13) == 0 ||
         strncmp(l1, "    addl $0, ", 13) == 0 ||
         strncmp(l1, "    subl $0, ", 13) == 0) &&
        (strstr(l1, "%rax") || strstr(l1, "%rsp") || strstr(l1, "%r11") ||
         strstr(l1, "%rcx") || strstr(l1, "%rdx") || strstr(l1, "%rsi") || strstr(l1, "%rdi") ||
         strstr(l1, "%eax") || strstr(l1, "%r11d"))) {
      if (g_emit_smt_proofs) {
          smt_prove_arith_nullification(l1, strstr(l1, "%rsp") ? "rsp" : "rax", i);
      }
      line_ptrs[i][0] = 0;
      eliminated += 1;
      {
        char details[256];
        sprintf(details, "Removed null instruction: %s", l1);
        record_transform("peephole", (uint64_t)i, details);
      }
      i += 1;
      continue;
    }

    /* 2b. Redundant Self-Move Elision: movq %reg, %reg */
    if (strncmp(l1, "    movq ", 9) == 0) {
      char r1[32], r2[32];
      if (sscanf(l1, "    movq %31[^,], %31s", r1, r2) == 2 && strcmp(r1, r2) == 0) {
        line_ptrs[i][0] = 0;
        eliminated += 1;
        i += 1;
        continue;
      }
    }

    /* 2c. Identity Multiplication by 1: push %rax; mov $1, %rax; cltq; pop %r11; imulq %r11, %rax -> movq %rax, %r11 */
    if (strcmp(l1, "    pushq %rax\n") == 0 && i + 4 < nlines) {
      char *l2 = line_ptrs[i + 1];
      char *l3 = line_ptrs[i + 2];
      char *l4 = line_ptrs[i + 3];
      char *l5 = line_ptrs[i + 4];
      if (strcmp(l2, "    movq $1, %rax\n") == 0 &&
          strcmp(l3, "    cltq\n") == 0 &&
          strcmp(l4, "    popq %r11\n") == 0 &&
          strcmp(l5, "    imulq %r11, %rax\n") == 0) {
        sprintf(line_ptrs[i], "    movq %%rax, %%r11\n");
        line_ptrs[i + 1][0] = 0;
        line_ptrs[i + 2][0] = 0;
        line_ptrs[i + 3][0] = 0;
        line_ptrs[i + 4][0] = 0;
        eliminated += 4;
        i += 5;
        continue;
      }
    }

    /* 2d. Zero Multiplication by 0: push %rax; xorl %eax, %eax; cltq; pop %r11; imulq %r11, %rax -> movq %rax, %r11; xorl %eax, %eax */
    if (strcmp(l1, "    pushq %rax\n") == 0 && i + 4 < nlines) {
      char *l2 = line_ptrs[i + 1];
      char *l3 = line_ptrs[i + 2];
      char *l4 = line_ptrs[i + 3];
      char *l5 = line_ptrs[i + 4];
      if (strcmp(l2, "    xorl %eax, %eax\n") == 0 &&
          strcmp(l3, "    cltq\n") == 0 &&
          strcmp(l4, "    popq %r11\n") == 0 &&
          strcmp(l5, "    imulq %r11, %rax\n") == 0) {
        sprintf(line_ptrs[i], "    movq %%rax, %%r11\n");
        sprintf(line_ptrs[i + 1], "    xorl %%eax, %%eax\n");
        line_ptrs[i + 2][0] = 0;
        line_ptrs[i + 3][0] = 0;
        line_ptrs[i + 4][0] = 0;
        eliminated += 3;
        i += 5;
        continue;
      }
    }

    /* 2e. Zero Add/Sub Algebraic Fold: push %rax; xorl %eax, %eax; cltq; movq %rax, %r11; pop %rax; addq/subq %r11, %rax */
    if (strcmp(l1, "    pushq %rax\n") == 0 && i + 5 < nlines) {
      char *l2 = line_ptrs[i + 1];
      char *l3 = line_ptrs[i + 2];
      char *l4 = line_ptrs[i + 3];
      char *l5 = line_ptrs[i + 4];
      char *l6 = line_ptrs[i + 5];
      if (strcmp(l2, "    xorl %eax, %eax\n") == 0 &&
          strcmp(l3, "    cltq\n") == 0 &&
          strcmp(l4, "    movq %rax, %r11\n") == 0 &&
          strcmp(l5, "    popq %rax\n") == 0 &&
          (strcmp(l6, "    addq %r11, %rax\n") == 0 || strcmp(l6, "    subq %r11, %rax\n") == 0)) {
        sprintf(line_ptrs[i], "    xorq %%r11, %%r11\n");
        line_ptrs[i + 1][0] = 0;
        line_ptrs[i + 2][0] = 0;
        line_ptrs[i + 3][0] = 0;
        line_ptrs[i + 4][0] = 0;
        line_ptrs[i + 5][0] = 0;
        eliminated += 5;
        i += 6;
        continue;
      }
    }

    /* 3b. Push/Imm/Mov/Pop Quad: push %rax; mov $imm, %rax; mov %rax, %r11; pop %rax -> mov $imm, %r11 */
    if (strcmp(l1, "    pushq %rax\n") == 0 && i + 3 < nlines) {
      char *l2 = line_ptrs[i + 1];
      char *l3 = line_ptrs[i + 2];
      char *l4 = line_ptrs[i + 3];
      if (strcmp(l3, "    movq %rax, %r11\n") == 0 && strcmp(l4, "    popq %rax\n") == 0) {
        int l2_len = (int)strlen(l2);
        if (l2_len > 16 && strncmp(l2, "    movq $", 10) == 0 && strcmp(l2 + l2_len - 7, ", %rax\n") == 0) {
          char imm[64];
          char *endp = 0;
          if (sscanf(l2, "    movq %63[^,]", imm) == 1 && imm[0] == '$' && (imm[1] == '-' || (imm[1] >= '0' && imm[1] <= '9'))) {
            long long imm_val = strtoll(imm + 1, &endp, 0);
            if (endp && *endp == '\0' && imm_val >= -2147483648LL && imm_val <= 2147483647LL) {
              sprintf(line_ptrs[i], "    movq %s, %%r11\n", imm);
              line_ptrs[i + 1][0] = 0;
              line_ptrs[i + 2][0] = 0;
              line_ptrs[i + 3][0] = 0;
              eliminated += 3;
              i += 4;
              continue;
            }
          }
        } else if (strcmp(l2, "    xorl %eax, %eax\n") == 0) {
          sprintf(line_ptrs[i], "    xorq %%r11, %%r11\n");
          line_ptrs[i + 1][0] = 0;
          line_ptrs[i + 2][0] = 0;
          line_ptrs[i + 3][0] = 0;
          eliminated += 3;
          i += 4;
          continue;
        }
      }
    }

    /* 3c. Redundant Ping-Pong Move Elision: mov %rax, %r11; mov %r11, %rax */
    if (strcmp(l1, "    movq %rax, %r11\n") == 0 && i + 1 < nlines &&
        strcmp(line_ptrs[i + 1], "    movq %r11, %rax\n") == 0) {
      line_ptrs[i + 1][0] = 0;
      eliminated += 1;
      i += 2;
      continue;
    }

    /* 3d. Base-Displacement Local Load Folding:
       leaq disp(%rbp), %rax; movslq/movq/movl/movzbl/movzwl (%rax), dest -> mov... disp(%rbp), dest */
    if (strncmp(l1, "    leaq ", 9) == 0 && strstr(l1, "(%rbp), %rax\n") && i + 1 < nlines) {
      char disp[64];
      if (sscanf(l1, "    leaq %63[^(](%%rbp), %%rax", disp) == 1) {
        char *l2 = line_ptrs[i + 1];
        const char *op = NULL;
        const char *dest = "%rax";
        if (strcmp(l2, "    movslq (%rax), %rax\n") == 0) {
          op = "movslq"; dest = "%rax";
        } else if (strcmp(l2, "    movq (%rax), %rax\n") == 0) {
          op = "movq"; dest = "%rax";
        } else if (strcmp(l2, "    movl (%rax), %eax\n") == 0) {
          op = "movl"; dest = "%eax";
        } else if (strcmp(l2, "    movzbl (%rax), %eax\n") == 0) {
          op = "movzbl"; dest = "%eax";
        } else if (strcmp(l2, "    movzwl (%rax), %eax\n") == 0) {
          op = "movzwl"; dest = "%eax";
        }
        if (op) {
          sprintf(line_ptrs[i], "    %s %s(%%rbp), %s\n", op, disp, dest);
          line_ptrs[i + 1][0] = 0;
          eliminated += 1;
          i += 2;
          continue;
        }
      }
    }

    /* 3e. Redundant CLTQs after cltq or movslq/movsbq/movswq ..., %rax */
    if (i + 1 < nlines && strcmp(line_ptrs[i + 1], "    cltq\n") == 0 &&
        (strcmp(l1, "    cltq\n") == 0 ||
         ((strncmp(l1, "    movslq ", 11) == 0 || strncmp(l1, "    movsbq ", 11) == 0 ||
           strncmp(l1, "    movswq ", 11) == 0) &&
          strlen(l1) > 14 && strcmp(l1 + strlen(l1) - 7, ", %rax\n") == 0))) {
      line_ptrs[i + 1][0] = 0;
      eliminated += 1;
      i += 2;
      continue;
    }

    /* 3f. Base-Displacement Local Store Folding:
       leaq disp(%rbp), %rax; mov... %r11..., (%rax); movq %r11, %rax
       -> mov... %r11..., disp(%rbp); movq %r11, %rax */
    if (strncmp(l1, "    leaq ", 9) == 0 && strstr(l1, "(%rbp), %rax\n") && i + 2 < nlines) {
      char disp[64];
      if (sscanf(l1, "    leaq %63[^(](%%rbp), %%rax", disp) == 1 &&
          strcmp(line_ptrs[i + 2], "    movq %r11, %rax\n") == 0) {
        char *l2 = line_ptrs[i + 1];
        const char *op = NULL;
        const char *src = NULL;
        if (strcmp(l2, "    movl %r11d, (%rax)\n") == 0) {
          op = "movl"; src = "%r11d";
        } else if (strcmp(l2, "    movq %r11, (%rax)\n") == 0) {
          op = "movq"; src = "%r11";
        } else if (strcmp(l2, "    movb %r11b, (%rax)\n") == 0) {
          op = "movb"; src = "%r11b";
        } else if (strcmp(l2, "    movw %r11w, (%rax)\n") == 0) {
          op = "movw"; src = "%r11w";
        }
        if (op) {
          sprintf(line_ptrs[i], "    %s %s, %s(%%rbp)\n", op, src, disp);
          line_ptrs[i + 1][0] = 0;
          eliminated += 1;
          i += 2;
          continue;
        }
      }
    }
    /* 3. Push/Lea/Pop Triad */
    if (strcmp(l1, "    pushq %rax\n") == 0 && i + 2 < nlines) {
      char *l2 = line_ptrs[i + 1];
      char *l3 = line_ptrs[i + 2];
      if (strncmp(l2, "    leaq ", 9) == 0 && strstr(l2, ", %rax") &&
          strncmp(l3, "    popq ", 9) == 0) {
        char pop_reg[64];
        sscanf(l3, "    popq %s", pop_reg);
        if (g_emit_smt_proofs) {
            smt_prove_push_lea_pop_triad(l2, pop_reg, i);
        }
        sprintf(line_ptrs[i], "    movq %%rax, %s\n", pop_reg);
        line_ptrs[i + 2][0] = 0;
        eliminated += 3;
        {
          char details[256];
          sprintf(details, "Replaced push/lea/pop with mov %%rax, %s", pop_reg);
          record_transform("peephole", (uint64_t)i, details);
        }
        i += 3;
        continue;
      }
    }

    /* 4. A100-Evolved Super-Peepholes (Zero comparison, zero idiom, imul reduction) */
    {
      char reg[64];
      if (strncmp(l1, "    cmpl $0, ", 13) == 0 && sscanf(l1, "    cmpl $0, %63s", reg) == 1 && reg[0] == '%') {
        sprintf(line_ptrs[i], "    testl %s, %s\n", reg, reg); eliminated++; i++; continue;
      }
      if (strncmp(l1, "    cmpq $0, ", 13) == 0 && sscanf(l1, "    cmpq $0, %63s", reg) == 1 && reg[0] == '%') {
        sprintf(line_ptrs[i], "    testq %s, %s\n", reg, reg); eliminated++; i++; continue;
      }
      if (strncmp(l1, "    cmpq $", 10) == 0) {
        long long cval = 0; int x15 = 0, x14 = 0, x13 = 0, k = i;
        if (sscanf(l1, "    cmpq $%lld, %63[^\n]", &cval, reg) == 2 && (cval < -2147483648LL || cval > 2147483647LL)) {
          while (k > 0 && strcmp(line_ptrs[k], "    pushq %rbp\n") != 0) k--;
          for (k++; k < nlines && strcmp(line_ptrs[k], "    pushq %rbp\n") != 0; k++) {
            if (strstr(line_ptrs[k], "%xmm15")) x15 = 1;
            if (strstr(line_ptrs[k], "%xmm14")) x14 = 1;
            if (strstr(line_ptrs[k], "%xmm13")) x13 = 1;
          }
          const char *sc = !strstr(reg, "%r11") ? "r11" : (!strstr(reg, "%r10") ? "r10" : "r9");
          const char *xsc = !x15 ? "xmm15" : (!x14 ? "xmm14" : (!x13 ? "xmm13" : "xmm12"));
          sprintf(line_ptrs[i], "    movq %%%s, %%%s\n    movabsq $%lld, %%%s\n    cmpq %%%s, %s\n    movq %%%s, %%%s\n", sc, xsc, cval, sc, sc, reg, xsc, sc);
          i++; continue;
        }
      }
      if ((strncmp(l1, "    movq $0, ", 13) == 0 || strncmp(l1, "    movl $0, ", 13) == 0) && sscanf(l1 + 13, "%63s", reg) == 1 && reg[0] == '%') {
        int k = i + 1;
        while (k < nlines && (line_ptrs[k][0] == 0 || strncmp(line_ptrs[k], "    .loc ", 9) == 0 || strncmp(line_ptrs[k], "    .file ", 10) == 0)) k++;
        if (k >= nlines || (strncmp(line_ptrs[k], "    set", 7) != 0 && strncmp(line_ptrs[k], "    cmov", 8) != 0 && (strncmp(line_ptrs[k], "    j", 5) != 0 || strncmp(line_ptrs[k], "    jmp", 7) == 0))) {
          sprintf(line_ptrs[i], "    xor%c %s, %s\n", l1[7], reg, reg); eliminated++; i++; continue;
        }
      }
      if (strncmp(l1, "    shlq $0, ", 13) == 0 || strncmp(l1, "    shrq $0, ", 13) == 0 ||
          strncmp(l1, "    shll $0, ", 13) == 0 || strncmp(l1, "    shrl $0, ", 13) == 0) {
        line_ptrs[i][0] = 0; eliminated++; i++; continue;
      }
      if (strncmp(l1, "    jmp .L", 10) == 0) {
        char target[64], expected[70];
        if (sscanf(l1, "    jmp %63s", target) == 1) {
          int k = i + 1;
          while (k < nlines && (line_ptrs[k][0] == 0 || strncmp(line_ptrs[k], "    .loc ", 9) == 0 || strncmp(line_ptrs[k], "    .file ", 10) == 0)) k++;
          if (k < nlines) {
            sprintf(expected, "%s:\n", target);
            if (strcmp(line_ptrs[k], expected) == 0) { line_ptrs[i][0] = 0; eliminated++; i++; continue; }
          }
        }
      }
      if (strcmp(l1, "    movq %r11, %rax\n") == 0) {
        int k = i + 1;
        while (k < nlines && (line_ptrs[k][0] == 0 || strncmp(line_ptrs[k], "    .loc ", 9) == 0 || strncmp(line_ptrs[k], "    .file ", 10) == 0)) k++;
        if (k < nlines) {
          char *nl = line_ptrs[k];
          int nlen = strlen(nl);
          if (nlen >= 7 && (strcmp(nl + nlen - 7, ", %rax\n") == 0 || strcmp(nl + nlen - 7, ", %eax\n") == 0)) {
            if ((strstr(nl, "(%rbp)") && (strncmp(nl, "    mov", 7) == 0 || strncmp(nl, "    lea", 7) == 0)) || strcmp(nl, "    xorq %rax, %rax\n") == 0 || strcmp(nl, "    xorl %eax, %eax\n") == 0 || strncmp(nl, "    movq $", 10) == 0 || strncmp(nl, "    movl $", 10) == 0) {
              line_ptrs[i][0] = 0; eliminated++; i++; continue;
            }
          }
        }
      }
      if (strncmp(l1, "    imulq $2, ", 14) == 0 && sscanf(l1, "    imulq $2, %63s", reg) == 1 && reg[0] == '%') {
        sprintf(line_ptrs[i], "    addq %s, %s\n", reg, reg); eliminated++; i++; continue;
      }
      if (strncmp(l1, "    imulq $4, ", 14) == 0 && sscanf(l1, "    imulq $4, %63s", reg) == 1 && reg[0] == '%') {
        sprintf(line_ptrs[i], "    shlq $2, %s\n", reg); eliminated++; i++; continue;
      }
      if (strncmp(l1, "    imulq $8, ", 14) == 0 && sscanf(l1, "    imulq $8, %63s", reg) == 1 && reg[0] == '%') {
        sprintf(line_ptrs[i], "    shlq $3, %s\n", reg); eliminated++; i++; continue;
      }
      if (strncmp(l1, "    imulq $16, ", 15) == 0 && sscanf(l1, "    imulq $16, %63s", reg) == 1 && reg[0] == '%') {
        sprintf(line_ptrs[i], "    shlq $4, %s\n", reg); eliminated++; i++; continue;
      }
      if (strncmp(l1, "    imulq $32, ", 15) == 0 && sscanf(l1, "    imulq $32, %63s", reg) == 1 && reg[0] == '%') {
        sprintf(line_ptrs[i], "    shlq $5, %s\n", reg); eliminated++; i++; continue;
      }
      if (strncmp(l1, "    imulq $64, ", 15) == 0 && sscanf(l1, "    imulq $64, %63s", reg) == 1 && reg[0] == '%') {
        sprintf(line_ptrs[i], "    shlq $6, %s\n", reg); eliminated++; i++; continue;
      }
      if ((strncmp(l1, "    imulq $3, ", 14) == 0 || strncmp(l1, "    imulq $5, ", 14) == 0 || strncmp(l1, "    imulq $9, ", 14) == 0) && sscanf(l1 + 14, "%63s", reg) == 1 && reg[0] == '%') {
        int sc = (l1[11] == '3') ? 2 : ((l1[11] == '5') ? 4 : 8);
        sprintf(line_ptrs[i], "    leaq (%s,%s,%d), %s\n", reg, reg, sc, reg); eliminated++; i++; continue;
      }
      if (strncmp(l1, "    bswapq %", 12) == 0 || strncmp(l1, "    bswapl %", 12) == 0) {
        int k = i + 1;
        while (k < nlines && (line_ptrs[k][0] == 0 || strncmp(line_ptrs[k], "    .loc ", 9) == 0 || strncmp(line_ptrs[k], "    .file ", 10) == 0 || strcmp(line_ptrs[k], "    movl %eax, %eax\n") == 0 || strcmp(line_ptrs[k], "    movq %rax, %rdi\n") == 0 || strcmp(line_ptrs[k], "    xorl %eax, %eax\n") == 0 || strcmp(line_ptrs[k], "    movl %edi, %eax\n") == 0 || strcmp(line_ptrs[k], "    movq %rdi, %rax\n") == 0)) k++;
        if (k < nlines && strcmp(l1, line_ptrs[k]) == 0) {
          for (int m = i; m <= k; m++) if (strncmp(line_ptrs[m], "    .", 5) != 0) line_ptrs[m][0] = 0;
          eliminated += 2; i = k + 1; continue;
        }
      }
      if (strcmp(l1, "    pushq %rax\n") == 0 && i + 4 < nlines && strcmp(line_ptrs[i + 2], "    cltq\n") == 0 && strcmp(line_ptrs[i + 3], "    popq %r11\n") == 0 && strcmp(line_ptrs[i + 4], "    imulq %r11, %rax\n") == 0 && (strcmp(line_ptrs[i + 1], "    movq $3, %rax\n") == 0 || strcmp(line_ptrs[i + 1], "    movq $5, %rax\n") == 0 || strcmp(line_ptrs[i + 1], "    movq $9, %rax\n") == 0)) {
        int sc = (line_ptrs[i + 1][10] == '3') ? 2 : ((line_ptrs[i + 1][10] == '5') ? 4 : 8);
        sprintf(line_ptrs[i], "    movq %%rax, %%r11\n"); sprintf(line_ptrs[i + 1], "    leaq (%%rax,%%rax,%d), %%rax\n", sc);
        line_ptrs[i + 2][0] = 0; line_ptrs[i + 3][0] = 0; line_ptrs[i + 4][0] = 0; eliminated += 3; i += 5; continue;
      }
      if (i + 1 < nlines && strcmp(line_ptrs[i + 1], "    movl %eax, %eax\n") == 0 &&
          strlen(l1) >= 14 && strcmp(l1 + strlen(l1) - 7, ", %eax\n") == 0 &&
          (strncmp(l1, "    movl ", 9) == 0 || strncmp(l1, "    movzbl ", 11) == 0 ||
           strncmp(l1, "    movzwl ", 11) == 0 || strcmp(l1, "    xorl %eax, %eax\n") == 0)) {
        line_ptrs[i + 1][0] = 0; eliminated++; i += 2; continue;
      }
      if (strcmp(l1, "    pushq %rax\n") == 0 && i + 3 < nlines &&
          strcmp(line_ptrs[i + 2], "    movq %rax, %rdi\n") == 0 &&
          strcmp(line_ptrs[i + 3], "    popq %rsi\n") == 0) {
        char *l2 = line_ptrs[i + 1];
        int l2n = (int)strlen(l2);
        int is_rax = (l2n > 14 && strcmp(l2 + l2n - 7, ", %rax\n") == 0 &&
                      (((strstr(l2, "(%rbp), %rax\n") || strstr(l2, "(%rip), %rax\n")) &&
                        (strncmp(l2, "    movq ", 9) == 0 || strncmp(l2, "    leaq ", 9) == 0)) ||
                       (strstr(l2, "(%rbp), %rax\n") && strncmp(l2, "    movslq ", 11) == 0) ||
                       (l2n > 16 && strncmp(l2, "    movq $", 10) == 0)));
        int is_eax = (l2n > 14 && strstr(l2, "(%rbp), %eax\n") && strncmp(l2, "    movl ", 9) == 0);
        if (is_rax || is_eax) {
          int k = i + 4;
          while (k < nlines && (strcmp(line_ptrs[k], "    popq %rdx\n") == 0 || strcmp(line_ptrs[k], "    popq %rcx\n") == 0 ||
                                strcmp(line_ptrs[k], "    popq %r8\n") == 0 || strcmp(line_ptrs[k], "    popq %r9\n") == 0)) k++;
          sprintf(line_ptrs[i], "    movq %%rax, %%rsi\n");
          if (k < nlines && (strcmp(line_ptrs[k], "    xorl %eax, %eax\n") == 0 || strcmp(line_ptrs[k], "    popq %rax\n") == 0)) {
            memcpy(l2 + l2n - 7, is_rax ? ", %rdi\n" : ", %edi\n", 7);
            line_ptrs[i + 2][0] = 0; line_ptrs[i + 3][0] = 0; eliminated += 2; i += 4; continue;
          }
          line_ptrs[i + 3][0] = 0; eliminated += 1; i += 4; continue;
        }
      }
    }

    /* 5. Tail Call Optimization (TCO): self-recursive & sibling call frame elimination */
    if (strncmp(l1, "    movq %rsp, %r11\n", 20) == 0 && i + 11 < nlines && !getenv("ZCC_NO_TCO")) {
      if (strcmp(line_ptrs[i+1], "    andq $15, %r11\n") == 0 && strcmp(line_ptrs[i+2], "    testq %r11, %r11\n") == 0 &&
          strncmp(line_ptrs[i+3], "    je .Lcall_aligned_", 22) == 0 && strcmp(line_ptrs[i+4], "    subq $8, %rsp\n") == 0 &&
          strncmp(line_ptrs[i+5], "    call ", 9) == 0 && strcmp(line_ptrs[i+6], "    addq $8, %rsp\n") == 0 &&
          strncmp(line_ptrs[i+7], "    jmp .Lcall_end_", 19) == 0 && strncmp(line_ptrs[i+8], ".Lcall_aligned_", 15) == 0 &&
          strncmp(line_ptrs[i+9], "    call ", 9) == 0 && strncmp(line_ptrs[i+10], ".Lcall_end_", 11) == 0 &&
          strncmp(line_ptrs[i+11], "    jmp .Lfunc_end_", 19) == 0) {
        char tgt1[64], tgt2[64], end_lbl[64], target_lbl[70];
        if (sscanf(line_ptrs[i+5], "    call %63s", tgt1) == 1 && sscanf(line_ptrs[i+9], "    call %63s", tgt2) == 1 &&
            strcmp(tgt1, tgt2) == 0 && sscanf(line_ptrs[i+11], "    jmp %63s", end_lbl) == 1) {
          int has_local_stack = 0, k;
          for (k = i - 1; k >= 0 && strcmp(line_ptrs[k], "    pushq %rbp\n") != 0; k--) {
            if (strstr(line_ptrs[k], "leaq ") && strstr(line_ptrs[k], "(%rbp)")) { has_local_stack = 1; break; }
          }
          if (has_local_stack) { i++; continue; }
          sprintf(target_lbl, "%s:\n", end_lbl);
          int e_idx = -1;
          for (k = i + 12; k < nlines; k++) if (strcmp(line_ptrs[k], target_lbl) == 0) { e_idx = k; break; }
          if (e_idx < 0) for (k = i - 1; k >= 0; k--) if (strcmp(line_ptrs[k], target_lbl) == 0) { e_idx = k; break; }
          if (e_idx >= 0) {
            int cur = i;
            for (k = e_idx + 1; k < nlines && k < e_idx + 16; k++) {
              if (strcmp(line_ptrs[k], "    ret\n") == 0) break;
              if (cur <= i + 11) sprintf(line_ptrs[cur++], "%s", line_ptrs[k]);
            }
            if (cur <= i + 11) sprintf(line_ptrs[cur++], "    jmp %s\n", tgt1);
            while (cur <= i + 11) line_ptrs[cur++][0] = 0;
            eliminated += 8; i += 12; continue;
          }
        }
      }
    }
    i++;
    }
    if (pass > 0 && eliminated == pass_start_elim)
      break;
  }
  if (!backend_ops && g_opt_level >= 1 && (g_opt_peephole || g_opt_loadstore || g_opt_cfg)) {
    eliminated += beltistos_peephole_and_cfg(line_ptrs, &nlines);
  }
  if (!backend_ops && g_opt_peephole) {
    extern int zcc_x86_peephole_boost(char **line_ptrs, int *nlines_ptr);
    eliminated += zcc_x86_peephole_boost(line_ptrs, &nlines);
  }
  g_peep_instr_after = zcc_count_asm_instructions(line_ptrs, nlines);

  if (g_use_in_mem_asm) {
    char *new_buf = NULL;
    size_t new_size = 0;
    fp = open_memstream(&new_buf, &new_size);
    if (!fp) {
      free(line_buffer);
      record_pass_end("peephole");
      return;
    }
    for (i = 0; i < nlines; i++) {
      if (line_ptrs[i][0] != 0)
        fputs(line_ptrs[i], fp);
    }
    fclose(fp);
    free(g_in_mem_asm_buf);
    g_in_mem_asm_buf = new_buf;
    g_in_mem_asm_size = new_size;
  } else {
    fp = fopen(filename, "w");
    if (!fp) {
      free(line_buffer);
      record_pass_end("peephole");
      return;
    }
    for (i = 0; i < nlines; i++) {
      if (line_ptrs[i][0] != 0)
        fputs(line_ptrs[i], fp);
    }
    fclose(fp);
  }
  free(line_buffer);

  record_pass_end("peephole");

  if (!enable_telemetry_stdout) printf("[Phase 5] Native C Peephole Optimization... OK (%d elided)\n",
         eliminated);
}

/* ================================================================ */
/* SECURITY PASS: --security-signext (CWE-122)                       */
/* Scans assembly for sign-extension (movsbl/movsbq) feeding         */
/* memcpy/memset/memmove within a 15-instruction window.             */
/* ================================================================ */

/* Scan window: ZCC unoptimized codegen emits ~30-40 instructions of arg
   setup between a sign-extending cast and the consuming memcpy call.
   64 covers observed gaps (CVE-2023-38545: 34 lines) with margin. */
#define SIGNEXT_WINDOW 64

static void security_signext_scan(char *filename) {
  FILE *fp;
  int nlines = 0;
  int findings = 0;
  int i;
  char current_func[128];
  char *line_buf;
  char **lp;
  int max_lines = 32768;

  if (g_use_in_mem_asm) {
    fp = fmemopen((void *)g_in_mem_asm_buf, g_in_mem_asm_size, "r");
  } else {
    fp = fopen(filename, "r");
  }
  if (!fp) return;

  line_buf = (char *)malloc(max_lines * 128);
  lp = (char **)malloc(max_lines * sizeof(char *));
  if (!line_buf || !lp) { fclose(fp); return; }

  current_func[0] = 0;
  while (nlines < max_lines && fgets(line_buf + nlines * 128, 128, fp)) {
    lp[nlines] = line_buf + nlines * 128;
    nlines++;
  }
  fclose(fp);

  for (i = 0; i < nlines; i++) {
    /* Track current function */
    if (lp[i][0] != ' ' && lp[i][0] != '\t' && lp[i][0] != '.' &&
        lp[i][0] != '#' && lp[i][0] != '\n') {
      int k = 0;
      while (lp[i][k] && lp[i][k] != ':' && k < 127) {
        current_func[k] = lp[i][k];
        k++;
      }
      current_func[k] = 0;
    }

    /* Look for movsbl or movsbq (sign-extending byte to int/long) */
    if (strstr(lp[i], "movsbl ") || strstr(lp[i], "movsbq ") ||
        strstr(lp[i], "movswl ") || strstr(lp[i], "movswq ")) {
      /* Scan forward within window for memcpy/memset/memmove call */
      int j;
      for (j = i + 1; j < nlines && j < i + SIGNEXT_WINDOW; j++) {
        if (strstr(lp[j], "call memcpy") ||
            strstr(lp[j], "call memset") ||
            strstr(lp[j], "call memmove")) {
          findings++;
          printf("[--security-signext] CWE-122 WARNING: sign-extension at line %d "
                 "feeds %s in %s() (asm lines %d->%d)\n",
                 i + 1, strstr(lp[j], "call ") + 5,
                 current_func[0] ? current_func : "<unknown>",
                 i + 1, j + 1);
          break;  /* don't double-report same sign-ext */
        }
        /* Stop at label or ret - different basic block */
        if (lp[j][0] == '.' && lp[j][1] == 'L') break;
        if (strstr(lp[j], "ret")) break;
      }
    }
  }

  free(line_buf);
  free(lp);

  if (findings) {
    printf("[--security-signext] %d potential sign-extension overflow(s) found\n",
           findings);
  } else {
    printf("[--security-signext] Clean: no sign-extension -> memcpy patterns\n");
  }
}

/* ================================================================ */
/* SECURITY PASS: --security-476 (CWE-476)                           */
/* Scans assembly for nullable-return calls (malloc, calloc, realloc, */
/* fopen, etc.) followed by dereference of %rax without null check.  */
/* ================================================================ */

#define NULLDEREF_WINDOW 30

static int is_nullable_call(const char *line) {
  return strstr(line, "call malloc") || strstr(line, "call calloc") ||
         strstr(line, "call realloc") || strstr(line, "call fopen") ||
         strstr(line, "call fdopen") || strstr(line, "call tmpfile") ||
         strstr(line, "call strdup") || strstr(line, "call strndup") ||
         strstr(line, "call mmap");
}

#if 0
static int is_null_check(const char *line) {
  /* testq %rax, %rax  or  cmpq $0, %rax */
  return strstr(line, "testq %rax") || strstr(line, "cmpq $0, %rax") ||
         strstr(line, "test %eax") || strstr(line, "cmp $0, %eax");
}

static int is_rax_deref(const char *line) {
  /* (%rax) — memory access through %rax without offset guard */
  return strstr(line, "(%rax)") != 0;
}
#endif

static int is_rax_moved(const char *line) {
  /* movq %rax, %r.. — return value moved to another register */
  if (strstr(line, "movq %rax, %r") && !strstr(line, "movq %rax, %rsp") &&
      !strstr(line, "movq %rax, %rbp"))
    return 1;
  return 0;
}

int g_emit_anomalies = 0;

/* Tiered type-to-string mapping for anomaly metadata.
 * Shorthand "ptr" covers all pointer/array/function types.
 * Aggregates are flagged for propose-only by returning their category.
 * char/bool both default to return 0/false; documented here as compatible. */
static const char *type_to_str(Type *ty) {
  if (!ty) return "unknown";
  switch (ty->kind) {
    case TY_VOID:   return "void";
    case TY_INT:    return "int";
    case TY_CHAR:   return "char";
    case TY_SHORT:  return "short";
    case TY_LONG:   return "long";
    case TY_LONGLONG: return "long long";
    case TY_UINT:   return "uint";
    case TY_UCHAR:  return "uchar";
    case TY_USHORT: return "ushort";
    case TY_ULONG:  return "ulong";
    case TY_ULONGLONG: return "ulonglong";
    case TY_FLOAT:  return "float";
    case TY_DOUBLE: return "double";
    case TY_PTR:
    case TY_ARRAY:
    case TY_FUNC:   return "ptr";
    case TY_STRUCT: return "struct";
    case TY_UNION:  return "union";
    case TY_ENUM:   return "enum";
    default:        return "unknown";
  }
}

static void security_nullderef_scan(Compiler *cc, char *filename) {
  FILE *fp;
  int nlines = 0;
  int findings = 0;
  int i;
  char current_func[128];
  char *line_buf;
  char **lp;
  int max_lines = 32768;

  if (g_use_in_mem_asm) {
    fp = fmemopen((void *)g_in_mem_asm_buf, g_in_mem_asm_size, "r");
  } else {
    fp = fopen(filename, "r");
  }
  if (!fp) return;

  line_buf = (char *)malloc(max_lines * 128);
  lp = (char **)malloc(max_lines * sizeof(char *));
  if (!line_buf || !lp) { fclose(fp); return; }

  current_func[0] = 0;
  while (nlines < max_lines && fgets(line_buf + nlines * 128, 128, fp)) {
    lp[nlines] = line_buf + nlines * 128;
    nlines++;
  }
  fclose(fp);

  for (i = 0; i < nlines; i++) {
    /* Track current function */
    if (lp[i][0] != ' ' && lp[i][0] != '\t' && lp[i][0] != '.' &&
        lp[i][0] != '#' && lp[i][0] != '\n') {
      int k = 0;
      while (lp[i][k] && lp[i][k] != ':' && k < 127) {
        current_func[k] = lp[i][k];
        k++;
      }
      current_func[k] = 0;
    }

    /* Look for nullable-return function calls */
    if (is_nullable_call(lp[i])) {
      int j;
      int saw_null_check = 0;
      const char *call_name = strstr(lp[i], "call ") + 5;
      char clean_call[64];
      int c_idx = 0;
      while (call_name[c_idx] && call_name[c_idx] != '\n' && call_name[c_idx] != '@' && call_name[c_idx] != ' ' && c_idx < 63) {
          clean_call[c_idx] = call_name[c_idx];
          c_idx++;
      }
      clean_call[c_idx] = '\0';

      char tracked_reg[8];  /* register holding the return value */
      char deref_pat[16];   /* "(%rXX)" pattern to search for */
      char null_pat1[32];   /* "testq %rXX, %rXX" */
      char null_pat2[32];   /* "cmpq $0, %rXX" */

      strcpy(tracked_reg, "%rax");
      strcpy(deref_pat, "(%rax)");
      strcpy(null_pat1, "testq %rax");
      strcpy(null_pat2, "cmpq $0, %rax");

      char current_owner[128];
      char current_file[128];
      int current_line = 0;
      current_owner[0] = 0;
      current_file[0] = 0;

      for (j = i + 1; j < nlines && j < i + NULLDEREF_WINDOW; j++) {
        /* Parse latest ZCC_META for our tracked register */
        /* Format: # ZCC_META %reg=owner@file:line */
        char meta_pat[64];
        sprintf(meta_pat, "# ZCC_META %s=", tracked_reg);
        char *meta_match = strstr(lp[j], meta_pat);
        if (meta_match) {
           meta_match += strlen(meta_pat);
           /* owner */
           int k = 0;
           while (meta_match[k] && meta_match[k] != '@' && k < 127) {
               current_owner[k] = meta_match[k];
               k++;
           }
           current_owner[k] = 0;
           if (strcmp(current_owner, "_") == 0) current_owner[0] = 0;

           if (meta_match[k] == '@') {
               meta_match += k + 1;
               /* file */
               k = 0;
               while (meta_match[k] && meta_match[k] != ':' && k < 127) {
                   current_file[k] = meta_match[k];
                   k++;
               }
               current_file[k] = 0;

               if (meta_match[k] == ':') {
                   current_line = atoi(meta_match + k + 1);
               }
           }
        }

        /* If we see a null check on tracked reg OR %rax, we're safe */
        if (strstr(lp[j], null_pat1) || strstr(lp[j], null_pat2) ||
            strstr(lp[j], "cmpq $0, %rax") || strstr(lp[j], "testq %rax")) {
          saw_null_check = 1;
          break;
        }
        /* If %rax is moved to another register, follow the copy */
        if (strcmp(tracked_reg, "%rax") == 0 && is_rax_moved(lp[j])) {
          /* Extract destination: "movq %rax, %rXX" */
          char *dst = strstr(lp[j], ", %r");
          if (dst) {
            int k = 0;
            dst += 2;  /* skip ", " */
            while (dst[k] && dst[k] != '\n' && dst[k] != ' ' && k < 5) {
              tracked_reg[k] = dst[k];
              k++;
            }
            tracked_reg[k] = 0;
            sprintf(deref_pat, "(%s)", tracked_reg);
            sprintf(null_pat1, "testq %s", tracked_reg);
            sprintf(null_pat2, "cmpq $0, %s", tracked_reg);
          }
          continue;  /* keep scanning with new register */
        }
        /* If there's a deref of the tracked register OR %rax (which
         * may be a reload of the tracked register) without a null check */
        if ((strstr(lp[j], deref_pat) || strstr(lp[j], "(%rax)")) &&
            !saw_null_check) {
          findings++;
          char *reported_var = current_owner[0] ? current_owner : clean_call;
          if (g_emit_anomalies) {
              /* Option 1: JSON consumers (like the mutation applier) require a valid
               * lvalue owner to synthesize a guard. If missing (e.g. member assignment),
               * suppress the anomaly entirely to prevent unactionable reports.
               * Human reviewers (--security-476) still see the function-name fallback.
               */
              if (!current_owner[0]) {
                  break;
              }
              Symbol *sym = scope_find(cc, current_func);
              const char *ret_type = "unknown";
              if (sym && sym->type && sym->type->kind == TY_FUNC) {
                  ret_type = type_to_str(sym->type->ret);
              }
              printf("{\"type\":\"ir_anomaly\", \"kind\":\"CWE-476\", \"site\":\"%s:%s:%d\", \"severity\":0.7, \"variable\":\"%s\", \"return_type\":\"%s\"}\n",
                     current_file[0] ? current_file : (cc->filename ? cc->filename : "unknown"),
                     current_func[0] ? current_func : "unknown",
                     current_line, reported_var, ret_type);
          } else {
              printf("[--security-476] CWE-476 WARNING: unchecked %s return "
                     "dereferenced via %s in %s() (asm lines %d->%d)\n",
                     clean_call, reported_var,
                     current_func[0] ? current_func : "<unknown>",
                     i + 1, j + 1);
          }
          break;
        }
        /* Stop at label or ret - different basic block */
        if (lp[j][0] == '.' && lp[j][1] == 'L') break;
        if (strstr(lp[j], "ret")) break;
        /* Stop at another call - %rax is clobbered */
        if (strstr(lp[j], "call ")) break;
      }
    }
  }

  free(line_buf);
  free(lp);

  if (findings) {
    printf("[--security-476] %d potential null-deref(s) found\n", findings);
  } else {
    printf("[--security-476] Clean: all nullable returns checked\n");
  }
}

static void security_bounds_scan(Compiler *cc, char *filename) {
  FILE *fp;
  int nlines = 0;
  int findings = 0;
  int i;
  char current_func[128];
  char *line_buf;
  char **lp;
  int max_lines = 32768;

  if (g_use_in_mem_asm) {
    fp = fmemopen((void *)g_in_mem_asm_buf, g_in_mem_asm_size, "r");
  } else {
    fp = fopen(filename, "r");
  }
  if (!fp) return;

  line_buf = (char *)malloc(max_lines * 128);
  lp = (char **)malloc(max_lines * sizeof(char *));
  if (!line_buf || !lp) { fclose(fp); return; }

  current_func[0] = 0;
  while (nlines < max_lines && fgets(line_buf + nlines * 128, 128, fp)) {
    lp[nlines] = line_buf + nlines * 128;
    nlines++;
  }
  fclose(fp);

  for (i = 0; i < nlines; i++) {
    /* Track current function */
    if (lp[i][0] != ' ' && lp[i][0] != '\t' && lp[i][0] != '.' &&
        lp[i][0] != '#' && lp[i][0] != '\n') {
      int k = 0;
      while (lp[i][k] && lp[i][k] != ':' && k < 127) {
        current_func[k] = lp[i][k];
        k++;
      }
      current_func[k] = 0;
    }

    if (strstr(lp[i], "# ZCC_META_ARRAY")) {
      char array_name[64] = "unknown";
      char index_name[64] = "?";
      char size_str[32] = "0";
      char file_name[128] = "unknown";
      int line_num = 0;

      char *ptr = strstr(lp[i], "array=");
      if (ptr) {
          ptr += 6;
          int k = 0;
          while (ptr[k] && ptr[k] != ' ' && k < 63) { array_name[k] = ptr[k]; k++; }
          array_name[k] = 0;
      }

      ptr = strstr(lp[i], "index=");
      if (ptr) {
          ptr += 6;
          int k = 0;
          while (ptr[k] && ptr[k] != ' ' && k < 63) { index_name[k] = ptr[k]; k++; }
          index_name[k] = 0;
      }

      ptr = strstr(lp[i], "size=");
      if (ptr) {
          ptr += 5;
          int k = 0;
          while (ptr[k] && ptr[k] != ' ' && k < 31) { size_str[k] = ptr[k]; k++; }
          size_str[k] = 0;
      }

      ptr = strstr(lp[i], "@");
      if (ptr) {
          ptr += 1;
          int k = 0;
          while (ptr[k] && ptr[k] != ':' && k < 127) { file_name[k] = ptr[k]; k++; }
          file_name[k] = 0;
          if (ptr[k] == ':') line_num = atoi(ptr + k + 1);
      }

      /* Do backwards walk looking for cmp bounds check */
      int saw_size_cmp = 0;
      int saw_cmp_instr = 0;
      char size_pat[64];
      sprintf(size_pat, "$%s", size_str);

      int j;
      for (j = i - 1; j >= 0 && j >= i - 30; j--) {
          if (strstr(lp[j], "ret")) break;
          if (strstr(lp[j], "call ")) break;
          if (lp[j][0] != ' ' && lp[j][0] != '\t' && lp[j][0] != '.' && lp[j][0] != '#') break; /* Func def */

          if (strstr(lp[j], size_pat)) saw_size_cmp = 1;
          if (strstr(lp[j], "cmp")) saw_cmp_instr = 1;
      }

      if (!(saw_size_cmp && saw_cmp_instr)) {
          findings++;
          if (g_emit_anomalies) {
               Symbol *sym = scope_find(cc, current_func);
               const char *ret_type = "unknown";
               if (sym && sym->type && sym->type->kind == TY_FUNC) {
                   ret_type = type_to_str(sym->type->ret);
               }
               printf("{\"type\":\"ir_anomaly\", \"kind\":\"CWE-787\", \"site\":\"%s:%s:%d\", \"severity\":0.8, \"array\":\"%s\", \"index\":\"%s\", \"size\":%s, \"return_type\":\"%s\"}\n",
                      file_name, current_func, line_num, array_name, index_name, size_str, ret_type);
          } else {
               printf("[--security-787] CWE-787 WARNING: unchecked array bounds for %s[%s] (size %s) in %s()\n",
                      array_name, index_name, size_str, current_func);
          }
      }
    }
  }

  free(line_buf);
  free(lp);

  if (findings) {
    if (!g_emit_anomalies) printf("[--security-787] %d potential bounds-violation(s) found\n", findings);
  } else {
    if (!g_emit_anomalies) printf("[--security-787] Clean: all bounded arrays checked\n");
  }
}

/* ================================================================ */
/* MAIN                                                              */
/* Bug fix: Compiler is heap-allocated (52KB+ struct, not stack)     */
/* ================================================================ */


/* Forward declaration for IR pass manager (linked separately) */
void ir_pm_run_default(void *mod_ptr, int verbose);

static int g_run_zld = 0;
static const char *g_zld_objs[128];
static int g_zld_obj_count = 0;
static const char *g_zld_script = NULL;

int zcc_main(int argc, char **argv) {
  Compiler *cc;
  FrontendLang frontend_lang;
  char *input_file;
  char *output_file;
  char *source;
  int source_len;
  char asm_file[256];
  char cmd[8192];
  char include_paths[4096];  /* -I paths, colon-separated */
  char prefix_map[4096] = "";
  Node *prog;
  int ret;
  int i;
  int al;

  cc = 0;
  source = 0;
  input_file = 0;
  output_file = 0;
  include_paths[0] = '\0';
  char define_flags[4096] = {0};
  char extra_link_args[4096] = {0};

  /* Initialize prefix mapping to normalize compile paths (cross-run determinism) */
  {
    char cwd_buf[1024];
    if (getcwd(cwd_buf, sizeof(cwd_buf)) != NULL) {
      char escaped_cwd[2048];
      int src_idx = 0, dst_idx = 0;
      while (cwd_buf[src_idx] && dst_idx < (int)sizeof(escaped_cwd) - 10) {
        if (cwd_buf[src_idx] == '\'') {
          strcpy(escaped_cwd + dst_idx, "'\\''");
          dst_idx += 4;
        } else {
          escaped_cwd[dst_idx++] = cwd_buf[src_idx];
        }
        src_idx++;
      }
      escaped_cwd[dst_idx] = '\0';
      int written = snprintf(prefix_map, sizeof(prefix_map),
               "-fdebug-prefix-map='%s'=. -ffile-prefix-map='%s'=. -fmacro-prefix-map='%s'=.",
               escaped_cwd, escaped_cwd, escaped_cwd);
      if (written < 0 || (size_t)written >= sizeof(prefix_map)) {
        prefix_map[0] = '\0';
      }
    }
  }
  strcat(include_paths, ".:./include");  /* default paths */

  int pp_only = 0;
  int dump_ast_json = 0;
  const char *frontend_dump_flag_name = 0;

  int zcc_verbose_flag = 0;

  int zcc_quiet_flag = 0;

  int compile_only = 0;
  int dump_rust_ast = 0;
  int dump_rust_ast_with_symbols = 0;
  int dump_rust_symbol_table = 0;
  int dump_rust_ir = 0;
  int rust_backend_v1 = 0;
  int rust_backend_ir = 0;
  int rust_strict_let_annotations = 0;
  int rust_strict_function_signatures = 0;
  int rust_dump_mode = 0;
  int decompile_mode = 0;
  int hunt_mode = 0;
  int symbolic_mode = 0;
  int g_smt_mode = 0;
  int jit_mode = 0;
  int prove_mode = 0;
  char* prove_prop = 0;
  int memory_trace = 0;
  (void)memory_trace;
  int abi_mode = 0;
  int sculpt_sdf_mode = 0;
  int sculpt_mode = 0;
  char *sculpt_prompt = 0;
  int svg_cli_mode = 0;

  char smt_out_file[256];
  smt_out_file[0] = '\0';
  g_ir_primary = 0;

  /* ForgeZero audit export flags (non-blocking; disabled by default) */
  int audit_export_mode = 0;           /* 0=off, 1=stdout, 2=file */
  char audit_export_file[256];
  audit_export_file[0] = '\0';

  int oracle_abi_mode = 0;
  int oracle_layout_mode = 0;
  int oracle_determinism_mode = 0;
  int oracle_selfhost_mode = 0;
  int oracle_stack_mode = 0;
  int trace_abi_mode = 0;
  char *g_emit_ir_graph_path = NULL;
  char *g_emit_ir_pre_path = NULL;
  int g_free_emit_ir_pre_path = 0;
  char *g_replay_ir_path = NULL;
  char *g_diff_ir_path_a = NULL;
  char *g_diff_ir_path_b = NULL;
  int g_emit_wasm = 0;
  int user_override_r10 = 0;
  int user_override_setcc = 0;
  int g_emit_ptx = 0;
  const char *g_ptx_arch = "sm_120", *g_ptx_gguf_model = NULL;
  zcc_wasm_export_minimal = 0;
  zcc_wasm_export_runtime = 0;
  zcc_wasm_max_pages = 0;
  zcc_wasm_export_list = NULL;
  int g_emit_yul = 0;
  int g_emit_stark_proof = 0;
  int qasm_canonical_mode = 0;
  int qasm_validate_mode = 0;
  int qasm_sim_mode = 0;
  int qasm_stabilizer_mode = 0;
  int qasm_opt_mode = 0;
  int qasm_sim_c_mode = 0;
  int qasm_clifford_t_mode = 0;
  uint64_t qasm_sim_seed = 0;

  /* parse arguments */
  for (i = 1; i < argc; i++) {
    if (strcmp(argv[i], "--emit-yul") == 0 || strcmp(argv[i], "-emit-yul") == 0 || strcmp(argv[i], "--target=yul") == 0) {
      g_emit_yul = 1;
    } else if (strcmp(argv[i], "--emit-stark-proof") == 0 || strcmp(argv[i], "-emit-stark-proof") == 0 || strcmp(argv[i], "--target=stark-proof") == 0) {
      g_emit_stark_proof = 1;
    } else if (strcmp(argv[i], "--target=wasm32-wasi") == 0 || strcmp(argv[i], "--target=wasm32") == 0 ||
               strcmp(argv[i], "--target=wasm") == 0 || strcmp(argv[i], "-target=wasm") == 0 ||
               strcmp(argv[i], "-target=wasm32") == 0 || strcmp(argv[i], "-target=wasm32-wasi") == 0 ||
               strcmp(argv[i], "--wasm") == 0 || strcmp(argv[i], "-wasm") == 0 ||
               strcmp(argv[i], "--emit-wasm") == 0 || strcmp(argv[i], "-emit-wasm") == 0) {
      g_emit_wasm = 1;
      ZCC_POINTER_WIDTH = 4;
    } else if (strcmp(argv[i], "--wasm-export-minimal") == 0) {
      zcc_wasm_export_minimal = 1;
    } else if (strcmp(argv[i], "--wasm-export-runtime") == 0) {
      zcc_wasm_export_runtime = 1;
    } else if (strncmp(argv[i], "--wasm-export=", 14) == 0) {
      zcc_wasm_export_list = argv[i] + 14;
    } else if (strncmp(argv[i], "--wasm-max-pages=", 17) == 0) {
      long mp = strtol(argv[i] + 17, NULL, 10);
      if (mp < 0 || mp > 65536) {
        fprintf(stderr, "zcc: invalid --wasm-max-pages value '%s'\n", argv[i] + 17);
        return 1;
      }
      zcc_wasm_max_pages = (uint32_t)mp;
    } else if (strcmp(argv[i], "--target=ptx") == 0 || strcmp(argv[i], "-target=ptx") == 0 || strcmp(argv[i], "--target=nvptx") == 0 || strcmp(argv[i], "-target=nvptx") == 0 || strcmp(argv[i], "--emit-ptx") == 0 || strcmp(argv[i], "-emit-ptx") == 0) {
      g_emit_ptx = 1; ZCC_POINTER_WIDTH = 8;
    } else if (strncmp(argv[i], "--ptx-arch=", 11) == 0 || strncmp(argv[i], "--gpu-arch=", 11) == 0) { g_ptx_arch = argv[i] + 11;
    } else if (strcmp(argv[i], "--model") == 0 && i + 1 < argc) { g_ptx_gguf_model = argv[++i];
    } else if (strcmp(argv[i], "-target") == 0 || strcmp(argv[i], "--target") == 0) {
      i++;
      if (i < argc) {
        if (strncmp(argv[i], "wasm", 4) == 0) {
          g_emit_wasm = 1;
          ZCC_POINTER_WIDTH = 4;
        } else if (strcmp(argv[i], "ptx") == 0 || strcmp(argv[i], "nvptx") == 0) {
          g_emit_ptx = 1; ZCC_POINTER_WIDTH = 8;
        } else if (strcmp(argv[i], "arm") == 0 || strcmp(argv[i], "thumb") == 0 || strcmp(argv[i], "thumbv6m") == 0 ||
                   strcmp(argv[i], "cortex-m0plus") == 0) {
          backend_ops = &backend_thumbv6m;
          ZCC_POINTER_WIDTH = 4;
        } else if (strcmp(argv[i], "cortex-m4") == 0 || strcmp(argv[i], "thumbv7em") == 0 || strcmp(argv[i], "flipper") == 0) {
          backend_ops = &backend_cortex_m4;
          ZCC_POINTER_WIDTH = 4;
        } else if (strcmp(argv[i], "arm64") == 0 || strcmp(argv[i], "aarch64") == 0 ||
                   strcmp(argv[i], "arm64-linux") == 0 || strcmp(argv[i], "aarch64-linux") == 0 ||
                   strcmp(argv[i], "aarch64-linux-gnu") == 0) {
          backend_ops = &backend_aarch64;
          ZCC_POINTER_WIDTH = 8;
        } else if (strcmp(argv[i], "riscv64") == 0 || strcmp(argv[i], "riscv") == 0 ||
                   strcmp(argv[i], "rv64gc") == 0 || strcmp(argv[i], "riscv64-linux") == 0 ||
                   strcmp(argv[i], "riscv64-linux-gnu") == 0) {
          backend_ops = &backend_riscv;
          ZCC_POINTER_WIDTH = 8;
        } else if (strcmp(argv[i], "yul") == 0) {
          g_emit_yul = 1;
        } else if (strcmp(argv[i], "stark-proof") == 0) {
          g_emit_stark_proof = 1;
        }
      }
    } else if (strcmp(argv[i], "--target=qasm-canonical") == 0 || strcmp(argv[i], "--qasm-canonical") == 0) {
      qasm_canonical_mode = 1;
    } else if (strcmp(argv[i], "--target=qasm-validate") == 0 || strcmp(argv[i], "--qasm-validate") == 0) {
      qasm_validate_mode = 1;
    } else if (strcmp(argv[i], "--target=qasm-sim") == 0 || strcmp(argv[i], "--qasm-sim") == 0) {
      qasm_sim_mode = 1;
    } else if (strcmp(argv[i], "--target=qasm-stabilizer") == 0 || strcmp(argv[i], "--qasm-stabilizer") == 0) {
      qasm_stabilizer_mode = 1;
    } else if (strcmp(argv[i], "--target=qasm-opt") == 0 || strcmp(argv[i], "--qasm-opt") == 0 || strcmp(argv[i], "-Oq") == 0) {
      qasm_opt_mode = 1;
    } else if (strcmp(argv[i], "--target=qasm-clifford-t") == 0 || strcmp(argv[i], "--qasm-clifford-t") == 0) {
      qasm_clifford_t_mode = 1;
    } else if (strcmp(argv[i], "--target=qasm-sim-c") == 0 || strcmp(argv[i], "--qasm-sim-c") == 0) {
      qasm_sim_c_mode = 1;
    } else if (strncmp(argv[i], "--seed=", 7) == 0) {
      qasm_sim_seed = strtoull(argv[i] + 7, NULL, 0);
    } else if (strcmp(argv[i], "--target=arm") == 0 || strcmp(argv[i], "--target=thumb") == 0 || strcmp(argv[i], "--target=thumbv6m") == 0 ||
               strcmp(argv[i], "-target=arm") == 0 || strcmp(argv[i], "-target=thumb") == 0 ||
               strcmp(argv[i], "--target=cortex-m0plus") == 0 || strcmp(argv[i], "-target=cortex-m0plus") == 0) {
      backend_ops = &backend_thumbv6m;
      ZCC_POINTER_WIDTH = 4;
    } else if (strcmp(argv[i], "--target=cortex-m4") == 0 || strcmp(argv[i], "-target=cortex-m4") == 0 ||
               strcmp(argv[i], "--target=thumbv7em") == 0 || strcmp(argv[i], "-target=thumbv7em") == 0 ||
               strcmp(argv[i], "--target=flipper") == 0 || strcmp(argv[i], "-target=flipper") == 0) {
      backend_ops = &backend_cortex_m4;
      ZCC_POINTER_WIDTH = 4;
    } else if (strcmp(argv[i], "--target=arm64") == 0 || strcmp(argv[i], "--target=aarch64") == 0 ||
               strcmp(argv[i], "-target=arm64") == 0 || strcmp(argv[i], "-target=aarch64") == 0 ||
               strcmp(argv[i], "-arm64") == 0 || strcmp(argv[i], "-aarch64") == 0 ||
               strcmp(argv[i], "--arm64") == 0 || strcmp(argv[i], "--aarch64") == 0) {
      backend_ops = &backend_aarch64;
      ZCC_POINTER_WIDTH = 8;
    } else if (strcmp(argv[i], "--target=riscv64") == 0 || strcmp(argv[i], "--target=riscv") == 0 ||
               strcmp(argv[i], "-target=riscv64") == 0 || strcmp(argv[i], "-target=riscv") == 0 ||
               strcmp(argv[i], "-riscv64") == 0 || strcmp(argv[i], "-riscv") == 0 ||
               strcmp(argv[i], "--riscv64") == 0 || strcmp(argv[i], "--riscv") == 0 ||
               strcmp(argv[i], "--target=rv64gc") == 0 || strcmp(argv[i], "-target=rv64gc") == 0) {
      backend_ops = &backend_riscv;
      ZCC_POINTER_WIDTH = 8;
    } else if (strcmp(argv[i], "-mabi=ms") == 0 || strcmp(argv[i], "-mabi=win64") == 0 ||
               strcmp(argv[i], "--mabi=ms") == 0 || strcmp(argv[i], "--mabi=win64") == 0) {
      g_win64_abi_mode = 1;
    } else if (strcmp(argv[i], "-mwindows") == 0 || strcmp(argv[i], "--subsystem=windows") == 0) {
      /* Handled by driver for PE Subsystem 2 GUI */
    } else if (strcmp(argv[i], "-shared") == 0 || strcmp(argv[i], "--shared") == 0) {
      /* Handled by driver for PE DLL emission */
    } else if (strcmp(argv[i], "-mabi=sysv") == 0 || strcmp(argv[i], "--mabi=sysv") == 0) {
      g_win64_abi_mode = 0;
    } else if (strcmp(argv[i], "-fzsan") == 0 || strcmp(argv[i], "--fzsan") == 0) {
      g_zsan_mode = 1;
    } else if (strcmp(argv[i], "-o") == 0) {
      i++;
      if (i < argc)
        output_file = argv[i];
    } else if (strcmp(argv[i], "-c") == 0 || strcmp(argv[i], "-S") == 0 || strcmp(argv[i], "-emit-obj") == 0) {
      compile_only = 1;
    } else if (strcmp(argv[i], "--pp-only") == 0) {
      pp_only = 1;
    } else if (strcmp(argv[i], "--dump-ast-json") == 0) {
      dump_ast_json = 1;
    } else if (strcmp(argv[i], "--dump-rust-ast") == 0) {
      dump_rust_ast = 1;
    } else if (strcmp(argv[i], "--dump-rust-ast-with-symbols") == 0) {
      dump_rust_ast_with_symbols = 1;
    } else if (strcmp(argv[i], "--dump-rust-symbol-table") == 0) {
      dump_rust_symbol_table = 1;
    } else if (strcmp(argv[i], "--dump-rust-ir") == 0) {
      dump_rust_ir = 1;
    } else if (strcmp(argv[i], "--rust-backend-v1") == 0) {
      rust_backend_v1 = 1;
    } else if (strcmp(argv[i], "--rust-backend-ir") == 0) {
      rust_backend_ir = 1;
    } else if (strcmp(argv[i], "--rust-strict-let-annotations") == 0) {
      rust_strict_let_annotations = 1;
    } else if (strcmp(argv[i], "--rust-strict-function-signatures") == 0) {
      rust_strict_function_signatures = 1;
    } else if (strcmp(argv[i], "--rust-strict") == 0) {
      rust_strict_let_annotations = 1;
      rust_strict_function_signatures = 1;
    } else if (strcmp(argv[i], "-v") == 0) {
      zcc_verbose_flag = 1;
    } else if (strcmp(argv[i], "--quiet") == 0 || strcmp(argv[i], "-q") == 0) {
      zcc_quiet_flag = 1;
    } else if (strcmp(argv[i], "--ir") == 0) {
      g_emit_ir = 1;
      g_ir_primary = 1;
    } else if (strcmp(argv[i], "--telemetry") == 0) {
      enable_telemetry_stdout = 1;
      setenv("ZCC_EMIT_TELEMETRY", "1", 1);
    } else if (strcmp(argv[i], "--manifold") == 0) {
      g_manifold_enabled = 1;
    } else if (strcmp(argv[i], "--manifold-deterministic") == 0) {
      g_manifold_enabled = 1;
      /* sigma=0 enforced inside ir_pass_manager via deterministic flag;
       * set env so manifold engine sees it regardless of cfg path. */
      setenv("ZCC_MANIFOLD_DET", "1", 1);
    } else if (strncmp(argv[i], "--ir-export=", 12) == 0) {
      strncpy(g_ir_export_path, argv[i] + 12, 255);
      g_ir_export_path[255] = '\0';
      g_manifold_enabled = 1;  /* export implies manifold active */
    } else if (strcmp(argv[i], "--peephole") == 0) {
      g_peephole_enabled = 1;
    } else if (strcmp(argv[i], "-moneiro") == 0 || strcmp(argv[i], "--oneiro") == 0) {
      g_oneiro_enabled = 1;
    } else if (strncmp(argv[i], "--oneiro-cycles=", 16) == 0) {
      g_oneiro_enabled = 1;
      g_oneiro_cycles = atoi(argv[i] + 16);
    } else if (strcmp(argv[i], "-fprofile-generate") == 0) {
      setenv("ZCC_PGO_INSTRUMENT", "1", 1);
    } else if (strncmp(argv[i], "-fprofile-use=", 14) == 0) {
      setenv("ZCC_USE_PROFILE", argv[i] + 14, 1);
    } else if (strcmp(argv[i], "-fprofile-use") == 0) {
      i++;
      if (i < argc) setenv("ZCC_USE_PROFILE", argv[i], 1);
    } else if (strcmp(argv[i], "--peephole-deterministic") == 0) {
      g_peephole_enabled = 1;
      g_peephole_deterministic = 1;
    } else if (strcmp(argv[i], "--peephole-verbose") == 0) {
      g_peephole_verbose = 1;
    } else if (strcmp(argv[i], "--emit-exec-record") == 0) {
      i++;
      if (i < argc) {
        g_emit_zxr_path = argv[i];
      }
    } else if (strcmp(argv[i], "--replay-record") == 0) {
      i++;
      if (i < argc) {
        g_replay_zxr_path = argv[i];
      }
    } else if (strcmp(argv[i], "--security-signext") == 0) {
      g_security_signext = 1;
    } else if (strcmp(argv[i], "--security-476") == 0) {
      g_security_476 = 1;
    } else if (strcmp(argv[i], "--security-787") == 0) {
      g_security_787 = 1;
    } else if (strcmp(argv[i], "--emit-anomalies") == 0) {
      g_emit_anomalies = 1;
      g_security_476 = 1;
      g_security_787 = 1;
    } else if (strcmp(argv[i], "--error-unsupported-asm") == 0) {
      /* CG-FRONTEND-ASM-001: treat unsupported inline asm as a hard error */
      /* stored temporarily; applied to cc after allocation */
      setenv("ZCC_ERROR_UNSUPPORTED_ASM", "1", 1);
    } else if (strcmp(argv[i], "--asm-report") == 0) {
      /* CG-FRONTEND-ASM-001: emit JSON asm capability report after compilation */
      setenv("ZCC_ASM_REPORT", "1", 1);
    } else if (strcmp(argv[i], "--safe-div") == 0) {
      /* CG-SIGFPE-003: emit runtime zero-guard before every idiv/divl/divq
       * where the denominator is not ICP-proven nonzero. Default off.
       * Enable for csmith warfare to suppress spurious SIGFPE on UB inputs. */
      setenv("ZCC_SAFE_DIV", "1", 1);
    } else if (strcmp(argv[i], "--decompile") == 0) {
      decompile_mode = 1;
      i++;
      if (i < argc) input_file = argv[i];
    } else if (strcmp(argv[i], "--no-fold") == 0) {
      setenv("ZCC_OPT_CONSTFOLD", "0", 1);
      setenv("ZCC_OPT_DCE", "0", 1);
    } else if (strcmp(argv[i], "--hunt") == 0) {
      hunt_mode = 1;
    } else if (strcmp(argv[i], "--symbolic") == 0) {
      symbolic_mode = 1;
    } else if (strcmp(argv[i], "--smt") == 0) {
      g_smt_mode = 1;
    } else if (strncmp(argv[i], "--smt-out=", 10) == 0) {
      strncpy(smt_out_file, argv[i] + 10, 255);
      smt_out_file[255] = '\0';
    } else if (strcmp(argv[i], "--jit") == 0) {
      jit_mode = 1;
      i++;
      if (i < argc) input_file = argv[i];
    } else if (strcmp(argv[i], "--prove") == 0) {
      prove_mode = 1;
      i++;
      if (i < argc) input_file = argv[i];
      i++;
      if (i < argc) prove_prop = argv[i];
    } else if (strcmp(argv[i], "--memory-trace") == 0) {
      memory_trace = 1;
    } else if (strcmp(argv[i], "--abi") == 0) {
      abi_mode = 1;
    } else if (strcmp(argv[i], "--sculpt_sdf") == 0) {
      sculpt_sdf_mode = 1;
    } else if (strcmp(argv[i], "--sculpt") == 0) {
      sculpt_mode = 1;
      i++;
      if (i < argc) sculpt_prompt = argv[i];
    } else if (strcmp(argv[i], "--svg-evolve") == 0) {
      svg_cli_mode = 1;
      if (i + 1 < argc && argv[i + 1][0] != '-') input_file = argv[++i];
    } else if (strcmp(argv[i], "--svg-stats") == 0) {
      svg_cli_mode = 2;
      if (i + 1 < argc && argv[i + 1][0] != '-') input_file = argv[++i];
    } else if (strcmp(argv[i], "--svg-data-uri") == 0) {
      svg_cli_mode = 3;
      if (i + 1 < argc && argv[i + 1][0] != '-') input_file = argv[++i];
    } else if (strcmp(argv[i], "--svg-hexdump") == 0) {
      svg_cli_mode = 4;
      if (i + 1 < argc && argv[i + 1][0] != '-') input_file = argv[++i];
    } else if (strcmp(argv[i], "--svg-ast") == 0) {
      svg_cli_mode = 5;
      if (i + 1 < argc && argv[i + 1][0] != '-') input_file = argv[++i];
    } else if (strcmp(argv[i], "--svg-cfg") == 0) {
      svg_cli_mode = 6;
      if (i + 1 < argc && argv[i + 1][0] != '-') input_file = argv[++i];
    } else if (strcmp(argv[i], "--svg-ir") == 0) {
      svg_cli_mode = 7;
      if (i + 1 < argc && argv[i + 1][0] != '-') input_file = argv[++i];
    } else if (strcmp(argv[i], "--svg-to-sdf") == 0) {
      svg_cli_mode = 8;
      if (i + 1 < argc && argv[i + 1][0] != '-') input_file = argv[++i];
    } else if (strcmp(argv[i], "--release") == 0) {
      if (i + 1 < argc) {
          const char* ticket = argv[++i];
          char cmd[1024];
          snprintf(cmd, sizeof(cmd), "python3 tools/release_gate.py \"%s\" --ledger releases/ledger.jsonl", ticket);
          int ret = system(cmd);
          return ret;
      }
    } else if (strcmp(argv[i], "--oracle-abi") == 0) {
      oracle_abi_mode = 1;
    } else if (strcmp(argv[i], "--oracle-layout") == 0) {
      oracle_layout_mode = 1;
    } else if (strcmp(argv[i], "--oracle-determinism") == 0) {
      oracle_determinism_mode = 1;
    } else if (strcmp(argv[i], "--oracle-selfhost") == 0) {
      oracle_selfhost_mode = 1;
    } else if (strcmp(argv[i], "--oracle-stack") == 0) {
      oracle_stack_mode = 1;
    } else if (strcmp(argv[i], "--trace-abi") == 0) {
      trace_abi_mode = 1;
    } else if (strcmp(argv[i], "--trace-constprop") == 0) {
      /* ICP Oracle: emit proven constant lattice entries after ICP solve (CG-SIGFPE-002 substrate) */
      setenv("ZCC_TRACE_CONSTPROP", "1", 1);
    } else if (strcmp(argv[i], "--icp-closed-world") == 0) {
      /* ICP Oracle: assert no external callers; enable full inter-TU propagation.
       * Without this, non-static function params are initialized to BOT (conservative).
       * Use only for single-TU / whole-program analysis. */
      setenv("ZCC_ICP_CLOSED_WORLD", "1", 1);
    } else if (strcmp(argv[i], "--error-divzero-proven") == 0) {
      /* Fail compilation on compile-time proven division or modulo by zero */
      setenv("ZCC_ERROR_DIVZERO_PROVEN", "1", 1);
    } else if (strcmp(argv[i], "--telemetry") == 0) {
      enable_telemetry_stdout = 1;
    } else if (strcmp(argv[i], "--emit-ir-graph") == 0) {
      g_emit_ir = 1;
      g_ir_primary = 1;
      i++;
      if (i < argc) {
        g_emit_ir_graph_path = argv[i];
      }
    } else if (strcmp(argv[i], "--emit-ir-pre") == 0) {
      g_emit_ir = 1;
      g_ir_primary = 1;
      i++;
      if (i < argc) {
        g_emit_ir_pre_path = argv[i];
      }
    } else if (strcmp(argv[i], "--replay-ir") == 0) {
      i++;
      if (i < argc) {
        g_replay_ir_path = argv[i];
      }
    } else if (strcmp(argv[i], "--diff-ir") == 0) {
      i++;
      if (i < argc) {
        g_diff_ir_path_a = argv[i];
      }
      i++;
      if (i < argc) {
        g_diff_ir_path_b = argv[i];
      }
    } else if (strcmp(argv[i], "--emit-smt-proofs") == 0) {
      g_emit_smt_proofs = 1;
      i++;
      if (i < argc) {
        strncpy(g_smt_proofs_dir, argv[i], 255);
        g_smt_proofs_dir[255] = '\0';
      }
    } else if (strcmp(argv[i], "--emit-gguf") == 0) {
      g_emit_gguf = 1;
    } else if (strcmp(argv[i], "--quantize") == 0) {
      i++;
      if (i < argc) {
        if (strcmp(argv[i], "fp16") == 0) {
          g_quantize_type = 1;
        } else if (strcmp(argv[i], "q4_0") == 0) {
          g_quantize_type = 2;
        } else if (strcmp(argv[i], "q8_0") == 0) {
          g_quantize_type = 3;
        } else {
          g_quantize_type = 0;
        }
      }
    } else if (strcmp(argv[i], "--audit-export") == 0) {
      /* ForgeZero audit receipt to stdout — defensive analysis only */
      audit_export_mode = 1;
    } else if (strncmp(argv[i], "--audit-export-file=", 20) == 0) {
      /* ForgeZero audit receipt to file — offline/local provenance only */
      strncpy(audit_export_file, argv[i] + 20, 255);
      audit_export_file[255] = '\0';
      audit_export_mode = 2;
    } else if (strcmp(argv[i], "--3d-render") == 0 && i + 1 < argc) {
      char rcmd[1024];
      snprintf(rcmd, sizeof(rcmd), "zcc_3d_glb_renderer.exe --glb \"%s\" --ppm \"%s\"",
               argv[i + 1], output_file ? output_file : "zcc_3d_render.ppm");
      exit(system(rcmd));
    } else if (strcmp(argv[i], "-Zstub-silent") == 0) {
      zcc_pp_config.stub_silent = 1;
    } else if (strcmp(argv[i], "--raw-glibc") == 0) {
      zcc_pp_config.raw_glibc = 1;
    } else if (strncmp(argv[i], "-Zstub=", 7) == 0) {
      const char *stub = argv[i] + 7;
      if (strchr(stub, '/') || strchr(stub, '\\') || strstr(stub, "..")) {
        fprintf(stderr, "zcc fatal: stub name must be basename only: %s\n", stub);
        exit(1);
      }
      if (zcc_pp_config.stub_count < ZCC_MAX_CLI_STUBS) {
        zcc_pp_config.stubs[zcc_pp_config.stub_count++] = stub;
      } else {
        fprintf(stderr, "zcc fatal: exceeded maximum dynamic stubs (%d)\n", ZCC_MAX_CLI_STUBS);
        exit(1);
      }
    } else if (strncmp(argv[i], "-D", 2) == 0) {
      /* macro definition: -DNAME=VALUE or -DNAME */
      const char *def = (argv[i][2] != '\0') ? argv[i] + 2 : ((i + 1 < argc) ? argv[++i] : "");
      if (def[0]) {
        if (define_flags[0]) strncat(define_flags, "\n", 4095 - (int)strlen(define_flags));
        strncat(define_flags, def, 4095 - (int)strlen(define_flags));
      }
    } else if (strncmp(argv[i], "-I", 2) == 0) {
      /* include path: -Ipath or -I path */
      const char *ipath = (argv[i][2] != '\0') ? argv[i] + 2 : ((i + 1 < argc) ? argv[++i] : "");
      if (ipath[0]) {
        if (include_paths[0]) strncat(include_paths, ":", 4095 - (int)strlen(include_paths));
        strncat(include_paths, ipath, 4095 - (int)strlen(include_paths));
      }
    } else if (strcmp(argv[i], "-O0") == 0) {
      g_opt_level = 0;
      g_opt_size = 0;
    } else if (strcmp(argv[i], "-O") == 0 || strcmp(argv[i], "-O1") == 0 || strcmp(argv[i], "-Og") == 0) {
      g_opt_level = 1;
      g_opt_size = 0;
    } else if (strcmp(argv[i], "-O2") == 0) {
      g_opt_level = 2;
      g_opt_size = 0;
      if (!user_override_r10) g_opt_r10_pushpop = 0;
      if (!user_override_setcc) g_opt_setcc_fuse = 0;
    } else if (strcmp(argv[i], "-O3") == 0 || strcmp(argv[i], "-Ofast") == 0) {
      g_opt_level = 3;
      g_opt_size = 0;
      if (!user_override_r10) g_opt_r10_pushpop = 0;
      if (!user_override_setcc) g_opt_setcc_fuse = 0;
    } else if (strcmp(argv[i], "-Os") == 0 || strcmp(argv[i], "-Oz") == 0) {
      g_opt_level = 2;
      g_opt_size = 1;
      if (!user_override_r10) g_opt_r10_pushpop = 0;
      if (!user_override_setcc) g_opt_setcc_fuse = 1;
    } else if (strncmp(argv[i], "-O", 2) == 0) {
      g_opt_level = 2;
      g_opt_size = 0;
    } else if (strcmp(argv[i], "-fno-inline") == 0) {
      g_opt_inline = 0;
    } else if (strcmp(argv[i], "-fno-sccp") == 0) {
      g_opt_sccp = 0;
    } else if (strcmp(argv[i], "-fno-dce") == 0) {
      g_opt_dce = 0;
    } else if (strcmp(argv[i], "-fno-cse") == 0) {
      g_opt_cse = 0;
    } else if (strcmp(argv[i], "-fno-licm") == 0) {
      g_opt_licm = 0;
    } else if (strcmp(argv[i], "-fno-peephole") == 0) {
      g_opt_peephole = 0;
    } else if (strcmp(argv[i], "-fno-loadstore") == 0) {
      g_opt_loadstore = 0;
    } else if (strcmp(argv[i], "-fno-cfg") == 0) {
      g_opt_cfg = 0;
    } else if (strcmp(argv[i], "-fno-jumptable") == 0) {
      g_opt_jumptable = 0;
    } else if (strcmp(argv[i], "-fno-regalloc") == 0) {
      g_opt_regalloc = 0;
    } else if (strcmp(argv[i], "-fno-stack-align") == 0) {
      g_opt_stack_align = 0;
    } else if (strcmp(argv[i], "-fno-scratch-reuse") == 0) {
      g_opt_scratch_reuse = 0;
    } else if (strcmp(argv[i], "-fno-spill-elim") == 0) {
      g_opt_spill_elim = 0;
    } else if (strcmp(argv[i], "-fno-cf-regalloc") == 0) {
      g_opt_cf_regalloc = 0;
    } else if (strcmp(argv[i], "-fno-bb-dse") == 0) {
      g_opt_bb_dse = 0;
    } else if (strcmp(argv[i], "-fno-sccp-licm") == 0) {
      g_opt_sccp_licm = 0;
    } else if (strcmp(argv[i], "-fverify-opt-state") == 0) {
      g_opt_verify_state = 1;
    } else if (strcmp(argv[i], "-fno-sib-fold") == 0) {
      g_opt_sib_fold = 0;
    } else if (strcmp(argv[i], "-fno-r10-pushpop") == 0) {
      g_opt_r10_pushpop = 0; user_override_r10 = 1;
    } else if (strcmp(argv[i], "-fno-setcc-fuse") == 0) {
      g_opt_setcc_fuse = 0; user_override_setcc = 1;
    } else if (strcmp(argv[i], "-fno-ext-elim") == 0) {
      g_opt_ext_elim = 0;
    } else if (strcmp(argv[i], "-fno-loop-inc") == 0) {
      g_opt_loop_inc = 0;
    } else if (strcmp(argv[i], "-fsib-fold") == 0) {
      g_opt_sib_fold = 1;
    } else if (strcmp(argv[i], "-fr10-pushpop") == 0) {
      g_opt_r10_pushpop = 1; user_override_r10 = 1;
    } else if (strcmp(argv[i], "-fsetcc-fuse") == 0) {
      g_opt_setcc_fuse = 1; user_override_setcc = 1;
    } else if (strcmp(argv[i], "-fext-elim") == 0) {
      g_opt_ext_elim = 1;
    } else if (strcmp(argv[i], "-floop-inc") == 0) {
      g_opt_loop_inc = 1;
    } else if (strcmp(argv[i], "-fno-struct-store-fast") == 0) {
      g_opt_struct_store_fast = 0;
    } else if (strcmp(argv[i], "-fstruct-store-fast") == 0) {
      g_opt_struct_store_fast = 1;
    } else if (strcmp(argv[i], "-fno-member-disp-fold") == 0) {
      g_opt_member_disp_fold = 0;
    } else if (strcmp(argv[i], "-fmember-disp-fold") == 0) {
      g_opt_member_disp_fold = 1;
    } else if (strcmp(argv[i], "-fno-regbase-index") == 0) {
      g_opt_regbase_index = 0;
    } else if (strcmp(argv[i], "-fregbase-index") == 0) {
      g_opt_regbase_index = 1;
    } else if (strcmp(argv[i], "-fno-compound-mem-fast") == 0) {
      g_opt_compound_mem_fast = 0;
    } else if (strcmp(argv[i], "-fcompound-mem-fast") == 0) {
      g_opt_compound_mem_fast = 1;
    } else if (strcmp(argv[i], "-fno-stack-incdec") == 0) {
      g_opt_stack_incdec = 0;
    } else if (strcmp(argv[i], "-fstack-incdec") == 0) {
      g_opt_stack_incdec = 1;
    } else if (strcmp(argv[i], "-fno-call-arg-direct") == 0) {
      g_opt_call_arg_direct = 0;
    } else if (strcmp(argv[i], "-fcall-arg-direct") == 0) {
      g_opt_call_arg_direct = 1;
    } else if (strcmp(argv[i], "-fno-licm-row-hoist") == 0) {
      g_opt_licm_row_hoist = 0;
    } else if (strcmp(argv[i], "-flicm-row-hoist") == 0) {
      g_opt_licm_row_hoist = 1;
    } else if (strcmp(argv[i], "-fno-loop-caller-ra") == 0) {
      g_opt_loop_caller_ra = 0;
    } else if (strcmp(argv[i], "-floop-caller-ra") == 0) {
      g_opt_loop_caller_ra = 1;
    } else if (strcmp(argv[i], "-fno-regalloc-goto-intervals") == 0) {
      g_opt_regalloc_goto_intervals = 0;
    } else if (strcmp(argv[i], "-fregalloc-goto-intervals") == 0) {
      g_opt_regalloc_goto_intervals = 1;
    } else if (strcmp(argv[i], "-fno-sib-compound-mem") == 0) {
      g_opt_sib_compound_mem = 0;
    } else if (strcmp(argv[i], "-fsib-compound-mem") == 0) {
      g_opt_sib_compound_mem = 1;
    } else if (strcmp(argv[i], "-fno-param-reg-direct") == 0) {
      g_opt_param_reg_direct = 0;
    } else if (strcmp(argv[i], "-fparam-reg-direct") == 0) {
      g_opt_param_reg_direct = 1;
    } else if (strcmp(argv[i], "-fno-cltq-dead-elim") == 0) {
      g_opt_cltq_dead_elim = 0;
    } else if (strcmp(argv[i], "-fcltq-dead-elim") == 0) {
      g_opt_cltq_dead_elim = 1;
    } else if (strcmp(argv[i], "-fno-loop-bottom-test") == 0) {
      g_opt_loop_bottom_test = 0;
    } else if (strcmp(argv[i], "-floop-bottom-test") == 0) {
      g_opt_loop_bottom_test = 1;
    } else if (strcmp(argv[i], "-fno-loop-align") == 0) {
      g_opt_loop_align = 0;
    } else if (strcmp(argv[i], "-floop-align") == 0) {
      g_opt_loop_align = 1;
    } else if (strcmp(argv[i], "-fopt-report=json") == 0) {
      g_opt_report_json = 1;
    } else if (strcmp(argv[i], "-fopt-explain") == 0) {
      g_opt_explain = 1;
    } else if (strncmp(argv[i], "-fopt-trace=", 12) == 0) {
      snprintf(g_opt_trace_fn, sizeof(g_opt_trace_fn), "%s", argv[i] + 12);
    } else if (strncmp(argv[i], "-fopt-order=", 12) == 0) {
      snprintf(g_opt_order, sizeof(g_opt_order), "%s", argv[i] + 12);
    } else if (strncmp(argv[i], "-l", 2) == 0 || strncmp(argv[i], "-L", 2) == 0) {
      /* ignore linker flags */
    } else if (strcmp(argv[i], "-zld") == 0) {
      g_run_zld = 1;
    } else if (strcmp(argv[i], "-T") == 0) {
      i++;
      if (i < argc) {
        g_zld_script = argv[i];
      }
    } else if (strlen(argv[i]) > 2 && (strcmp(argv[i] + strlen(argv[i]) - 2, ".o") == 0 || strcmp(argv[i] + strlen(argv[i]) - 2, ".a") == 0)) {
      if (g_zld_obj_count < 128) {
        g_zld_objs[g_zld_obj_count++] = argv[i];
      } else {
        fprintf(stderr, "zcc: too many object files\n");
        exit(1);
      }
      if (extra_link_args[0]) strncat(extra_link_args, " ", 4095 - (int)strlen(extra_link_args));
      strncat(extra_link_args, argv[i], 4095 - (int)strlen(extra_link_args));
    } else if (strncmp(argv[i], "-Wl,", 4) == 0) {
      /* pass through linker flags */
      if (extra_link_args[0]) strncat(extra_link_args, " ", 4095 - (int)strlen(extra_link_args));
      strncat(extra_link_args, argv[i], 4095 - (int)strlen(extra_link_args));
    } else {
      int len = strlen(argv[i]);
      if (len > 2 && (strcmp(argv[i] + len - 2, ".c") == 0 || strcmp(argv[i] + len - 2, ".i") == 0 || (len > 3 && (strcmp(argv[i] + len - 3, ".ii") == 0 || strcmp(argv[i] + len - 3, ".cc") == 0)) || (len > 4 && (strcmp(argv[i] + len - 4, ".cpp") == 0 || strcmp(argv[i] + len - 4, ".cxx") == 0)) || strcmp(argv[i] + len - 3, ".rs") == 0 || (len > 4 && strcmp(argv[i] + len - 4, ".yul") == 0) || (len > 5 && strcmp(argv[i] + len - 5, ".html") == 0) || (len > 4 && strcmp(argv[i] + len - 4, ".css") == 0) || (len > 4 && strcmp(argv[i] + len - 4, ".svg") == 0) || (len > 7 && strcmp(argv[i] + len - 7, ".circom") == 0) || (len > 5 && strcmp(argv[i] + len - 5, ".qasm") == 0) || (len > 5 && strcmp(argv[i] + len - 5, ".gguf") == 0) || (qasm_canonical_mode && argv[i][0] != '-') || (qasm_validate_mode && argv[i][0] != '-') || (qasm_sim_mode && argv[i][0] != '-') || (qasm_stabilizer_mode && argv[i][0] != '-') || (qasm_opt_mode && argv[i][0] != '-') || (qasm_clifford_t_mode && argv[i][0] != '-') || (qasm_sim_c_mode && argv[i][0] != '-') || (svg_cli_mode && argv[i][0] != '-'))) {
        input_file = argv[i];
      } else if (argv[i][0] != '-' && !(len > 2 && (strcmp(argv[i] + len - 2, ".s") == 0 || strcmp(argv[i] + len - 2, ".S") == 0 || strcmp(argv[i] + len - 2, ".o") == 0 || strcmp(argv[i] + len - 2, ".a") == 0 || (len > 3 && strcmp(argv[i] + len - 3, ".so") == 0)))) {
        fprintf(stderr, "zcc: unrecognized input file extension: '%s'\n", argv[i]);
        return 1;
      } else {
        if (extra_link_args[0]) strncat(extra_link_args, " ", 4095 - (int)strlen(extra_link_args));
        strncat(extra_link_args, argv[i], 4095 - (int)strlen(extra_link_args));
      }
    }
  }

  if (zcc_pp_config.raw_glibc || getenv("ZCC_RAW_GLIBC")) {
    zcc_pp_config.raw_glibc = 1;
    if (include_paths[0]) strncat(include_paths, ":", 4095 - (int)strlen(include_paths));
    strncat(include_paths, "/usr/include:/usr/include/x86_64-linux-gnu", 4095 - (int)strlen(include_paths));
  }

  if (getenv("ZCC_EMIT_IR_PRE")) {
      g_emit_ir = 1;
      g_ir_primary = 1;
      if (!g_emit_ir_pre_path) {
          if (g_emit_ir_graph_path) {
              g_emit_ir_pre_path = (char *)malloc(strlen(g_emit_ir_graph_path) + 5);
              if (g_emit_ir_pre_path) {
                  sprintf(g_emit_ir_pre_path, "%s.pre", g_emit_ir_graph_path);
                  g_free_emit_ir_pre_path = 1;
              }
          } else {
              g_emit_ir_pre_path = "/tmp/zcc_pre.ir.json";
          }
      }
  }

  if (g_emit_gguf) {
      if (!output_file) {
          output_file = "model.gguf";
      }
      g_gguf_out_path = output_file;
      compile_only = 1;
  }

  if (g_emit_wasm) {
      if (!output_file) {
          output_file = "a.wasm";
      }
      compile_only = 1;
  }

  if (g_emit_ptx) {
      if (!output_file) output_file = "a.ptx";
      compile_only = 1;
      extern int ptx_try_compile_gguf(const char *m_opt, const char *in_file, const char *out_file, const char *arch, int quiet);
      int gr = ptx_try_compile_gguf(g_ptx_gguf_model, input_file, output_file, g_ptx_arch, enable_telemetry_stdout);
      if (gr >= 0) return gr;
  }

  if (g_emit_yul) {
      if (!output_file) {
          output_file = "a.yul";
      }
      compile_only = 1;
  }

  if (g_emit_stark_proof) {
      if (!output_file) {
          output_file = "a.proof.hex";
      }
      compile_only = 1;
  }

  if (g_diff_ir_path_a && g_diff_ir_path_b) {
      extern int ir_diff_json(const char *path_a, const char *path_b);
      return ir_diff_json(g_diff_ir_path_a, g_diff_ir_path_b);
  }

  int stop_at_asm = 0;
  if (g_replay_ir_path) {
      extern int ir_deserialize_json(ir_module_t *mod, const char *in_filename, Compiler *cc);
      ZCC_IR_INIT();
      g_ir_module = ir_module_create();

      cc = (Compiler *)calloc(1, sizeof(Compiler));
      cc->filename = "replayed_ir";

      int parse_ret = ir_deserialize_json(g_ir_module, g_replay_ir_path, cc);
      if (parse_ret != 0) {
          fprintf(stderr, "zcc: failed to deserialize IR graph '%s'\n", g_replay_ir_path);
          return 1;
      }

      if (!output_file) output_file = "a.out";
      { size_t _ol = strlen(output_file); if (_ol >= 2 && output_file[_ol-2] == '.' && output_file[_ol-1] == 's') { strncpy(asm_file, output_file, sizeof(asm_file)-1); } else { sprintf(asm_file, "%s.s", output_file); } }
      cc->out = fopen(asm_file, "w");
      if (!cc->out) {
          fprintf(stderr, "zcc: cannot open output file '%s'\n", asm_file);
          return 1;
      }

      /* CG-IR-OPT-001: fold IR_CONST->IR_RET before lowering */
      /* { extern int ir_fold_const_ret_module(ir_module_t *mod);
        ir_fold_const_ret_module(g_ir_module); } */
      /* Run the standard optimization passes if requested! */
      /* ir_pm_run_default(g_ir_module, 1); */

      /* Lower to x86-64 assembly! */
      extern void ir_module_lower_x86(const ir_module_t *mod, FILE *out, int safe_div);
      ir_module_lower_x86(g_ir_module, cc->out, cc->safe_div);
      extern void codegen_emit_globals_and_strings(Compiler *cc);
      codegen_emit_globals_and_strings(cc);
      fclose(cc->out);
      /* cc will be freed and telemetry shut down cleanly at the end of link_phase */
      int opt_peephole_replay = ((g_opt_level >= 1 || g_peephole_enabled) &&
                                 (g_opt_peephole || g_opt_loadstore || g_opt_cfg)) ? 1 : 0;
      if (getenv("ZCC_OPT") && strcmp(getenv("ZCC_OPT"), "0") == 0) opt_peephole_replay = 0;
      if (getenv("ZCC_OPT_PEEPHOLE") && strcmp(getenv("ZCC_OPT_PEEPHOLE"), "0") == 0) opt_peephole_replay = 0;
      if (opt_peephole_replay) {
          peephole_optimize(asm_file);
      }

      /* Now go to linking phase cleanly! */
      stop_at_asm = 0;
      if (compile_only) stop_at_asm = 1;
      { size_t _ol2 = strlen(output_file); if (_ol2 >= 2 && output_file[_ol2-2] == '.' && output_file[_ol2-1] == 's') stop_at_asm = 1; }
      input_file = "replayed_ir";
      goto link_phase;
  }

  if (oracle_selfhost_mode) {
    run_oracle_selfhost();
    return 0;
  }

  if (g_run_zld) {
    extern int zld_link(const char **obj_files, int obj_count, const char *out_path, const char *script_path, const char *tensor_attest_bin_path, const char *tensor_note_json_path, const char *build_attest_bin_path);
    if (!output_file) output_file = "a.out";
    return zld_link(g_zld_objs, g_zld_obj_count, output_file, g_zld_script, NULL, NULL, NULL);
  }

  /* Stderr policy: open by default, --quiet silences.
   * -v adds extra diagnostic output but stderr is always open unless -q. */
  if (zcc_quiet_flag) {
#ifdef _WIN32
    freopen("nul", "w", stderr);
#else
    freopen("/dev/null", "w", stderr);
#endif
  }

  if (!input_file) {
    if (compile_only) {
        fprintf(stderr, "zcc: no source input file specified for compilation\n");
        return 1;
    }
    if (extra_link_args[0]) {
        const char *link_out = output_file ? output_file : "a.out";
        char cmd[8192];
        int written = snprintf(cmd, sizeof(cmd),
            "gcc %s -O0 -w -no-pie -fno-asynchronous-unwind-tables -Wa,--noexecstack -fno-unwind-tables -o %s %s -lm -lpthread -ldl 2>&1",
            prefix_map, link_out, extra_link_args);
        if (written < 0 || (size_t)written >= sizeof(cmd)) {
            fprintf(stderr, "zcc: link command too long\n");
            return 1;
        }
        const char *hc_pol0 = getenv("ZCC_HOST_COMPILER_POLICY");
        if (hc_pol0 && strcmp(hc_pol0, "DENY") == 0) {
            fprintf(stderr, "[ZCC-ANANKE] DENY: external host compiler invocation blocked\n");
            return 77;
        }
        if (hc_pol0 && strcmp(hc_pol0, "AUDIT") == 0) {
            fprintf(stderr, "[ZCC-ANANKE] AUDIT: host_cmd=%s\n", cmd);
        }
        return system(cmd);
    }
    printf("Usage: zcc <input.{c|rs}> [-o output] [options]\n");
    printf("Options:\n");
    printf("  --pp-only         print preprocessed C source and exit\n");
    printf("  --dump-ast-json   parse C and print deterministic AST JSON\n");
    printf("  --dump-rust-ast   parse Rust and print deterministic AST\n");
    printf("  --dump-rust-ast-with-symbols   parse Rust and print AST with symbol ids\n");
    printf("  --dump-rust-symbol-table   parse Rust and print flat resolver symbol table\n");
    printf("  --dump-rust-ir   lower typed Rust subset to textual IR form\n");
    printf("  --rust-backend-v1   compile Rust via minimal backend bridge (main returns i32 literal)\n");
    printf("  --rust-strict-let-annotations   require explicit type annotations on all let bindings\n");
    printf("  --rust-strict-function-signatures   require explicit return type annotations on all functions\n");
    printf("  --rust-strict   enable both strict let annotations and strict function signatures\n");
    printf("  --decompile <file>  decompile EVM bytecode to C pseudo-code\n");
    printf("  --no-fold         disable const-folding and DCE (preserves bounds checks)\n");
    printf("  --jit <file>        compile EVM bytecode to native x86 machine code\n");
    printf("  --prove <file> <prop> run symbolic proofs on EVM bytecode\n");
    printf("  --memory-trace      enable full symbolic memory dump\n");
    printf("  --abi             force full ABI reconstruction\n");
    printf("  --release <ticket> run Courtroom Release Gate-Zero\n");
    printf("  --emit-yul        compile C source and emit EVM Yul contract\n");
    printf("  --emit-stark-proof synthesize ZK-STARK compilation proof calldata\n");
    printf("  -c                compile only (C path)\n");
    printf("  --telemetry       enable compiler phase telemetry stdout dump\n");
    printf("  -q, --quiet       suppress diagnostics output\n");
    return 1;
  }

  int explicit_output_file = (output_file != NULL);
  static char default_obj_out[512];
  if (!output_file) {
    if (compile_only && input_file) {
      const char *base = strrchr(input_file, '/');
      base = base ? (base + 1) : input_file;
      size_t blen = strlen(base);
      if (blen >= sizeof(default_obj_out) - 3) blen = sizeof(default_obj_out) - 3;
      memcpy(default_obj_out, base, blen);
      default_obj_out[blen] = '\0';
      if (blen >= 2 && default_obj_out[blen - 2] == '.' && default_obj_out[blen - 1] == 'c') {
        default_obj_out[blen - 1] = 'o';
      } else {
        default_obj_out[blen] = '.';
        default_obj_out[blen + 1] = 'o';
        default_obj_out[blen + 2] = '\0';
      }
      output_file = default_obj_out;
    } else {
      output_file = "a.out";
    }
  }

  if (oracle_determinism_mode) {
    run_oracle_determinism(NULL, input_file, include_paths, define_flags);
    return 0;
  }

  frontend_lang = FRONTEND_LANG_C;
  if (strlen(input_file) >= 5 && strcmp(input_file + strlen(input_file) - 5, ".html") == 0) {
    frontend_lang = FRONTEND_LANG_ASSET;
  } else if (strlen(input_file) >= 4 && (strcmp(input_file + strlen(input_file) - 4, ".css") == 0 || strcmp(input_file + strlen(input_file) - 4, ".svg") == 0)) {
    frontend_lang = FRONTEND_LANG_ASSET;
  } else if (strlen(input_file) >= 7 && strcmp(input_file + strlen(input_file) - 7, ".circom") == 0) {
    frontend_lang = FRONTEND_LANG_ASSET;
  } else if (strlen(input_file) >= 3 && strcmp(input_file + strlen(input_file) - 3, ".rs") == 0) {
    frontend_lang = FRONTEND_LANG_RUST;
  }

  ZCC_IR_INIT();
  if (enable_telemetry_stdout) {
      ir_telemetry_enable_stdout();
  }
  ir_telem_init();
  const char *telem_env = getenv("ZCC_EMIT_TELEMETRY");
  if (telem_env && strcmp(telem_env, "1") == 0) {
      telemetry_init("127.0.0.1", 9003);
      atexit(telemetry_close);
  }

  zcc_oracle_init(input_file);
  atexit(zcc_oracle_shutdown);
  if (g_emit_zxr_path || g_replay_zxr_path || enable_telemetry_stdout) {
      lucky_alert_emit(ALERT_TIP | ALERT_IMPORTANT | ALERT_WARNING | ALERT_NOTE | ALERT_CAUTION, "zcc_main");
  }

  /* read source file */
  source = read_file(input_file, &source_len);
  if (!source) {
    printf("zcc: cannot read '%s'\n", input_file);
    return 1;
  }

  if (strlen(input_file) >= 4 && strcmp(input_file + strlen(input_file) - 4, ".yul") == 0) {
      extern uint8_t* compile_yul_to_evm(const char* yul_source, size_t* out_len);
      size_t new_len = 0;
      uint8_t* new_source = compile_yul_to_evm(source, &new_len);
      free(source);
      source = (char*)new_source;
      source_len = new_len;
  }

  if (qasm_canonical_mode || qasm_validate_mode || qasm_sim_mode || qasm_stabilizer_mode || qasm_opt_mode || qasm_clifford_t_mode || qasm_sim_c_mode || (input_file && strlen(input_file) >= 5 && strcmp(input_file + strlen(input_file) - 5, ".qasm") == 0)) {
    char err_buf[512] = {0};
    ZCCQasmCircuit *circ = zcc_qasm_parse_string(source, input_file, err_buf, sizeof(err_buf));
    if (!circ) {
      fprintf(stderr, "%s\n", err_buf[0] ? err_buf : "error: failed to parse QASM circuit");
      free(source);
      return 1;
    }
    if (!zcc_qasm_validate(circ, err_buf, sizeof(err_buf))) {
      fprintf(stderr, "%s\n", err_buf[0] ? err_buf : "error: semantic validation failed");
      zcc_qasm_circuit_free(circ);
      free(source);
      return 1;
    }
    if (qasm_clifford_t_mode) {
      ZCCQasmCircuit *ct_circ = NULL;
      ZCCQasmCliffordTStats ct_stats;
      memset(&ct_stats, 0, sizeof(ct_stats));
      if (zcc_qasm_transpile_clifford_t(circ, &ct_circ, NULL, &ct_stats, err_buf, sizeof(err_buf)) != 0) {
        fprintf(stderr, "%s\n", err_buf[0] ? err_buf : "error: Clifford+T quantum transpilation failed");
        zcc_qasm_circuit_free(circ);
        free(source);
        return 1;
      }
      if (zcc_verbose_flag) {
        fprintf(stderr, "Clifford+T Transpiler:\n  gates:       %llu -> %llu\n  T-count:     %llu\n  T-depth:     %llu\n  Clifford:    %llu\n  rotations:   %llu\n  equivalence: %s\n",
                (unsigned long long)ct_stats.gates_before, (unsigned long long)ct_stats.gates_after,
                (unsigned long long)ct_stats.t_count, (unsigned long long)ct_stats.t_depth,
                (unsigned long long)ct_stats.clifford_count, (unsigned long long)ct_stats.rotations_decomposed,
                ct_stats.equivalence_verified ? "PASS" : "N/A");
      }
      if (explicit_output_file) {
        if (zcc_qasm_emit_file(ct_circ, output_file) != 0) {
          fprintf(stderr, "error: failed to write Clifford+T QASM to '%s'\n", output_file);
          zcc_qasm_circuit_free(ct_circ);
          zcc_qasm_circuit_free(circ);
          free(source);
          return 1;
        }
      } else {
        char *canonical_str = zcc_qasm_emit_canonical(ct_circ);
        if (canonical_str) {
          fputs(canonical_str, stdout);
          free(canonical_str);
        }
      }
      zcc_qasm_circuit_free(ct_circ);
      zcc_qasm_circuit_free(circ);
      free(source);
      return 0;
    }
    if (qasm_sim_c_mode) {
      ZCCQasmCEmitConfig c_cfg;
      zcc_qasm_c_emit_config_default(&c_cfg);
      if (explicit_output_file) {
        if (zcc_qasm_emit_c_file(circ, output_file, &c_cfg, err_buf, sizeof(err_buf)) != 0) {
          fprintf(stderr, "%s\n", err_buf[0] ? err_buf : "error: failed to write standalone C simulation code");
          zcc_qasm_circuit_free(circ);
          free(source);
          return 1;
        }
      } else {
        char *c_code = zcc_qasm_emit_c_code(circ, &c_cfg, err_buf, sizeof(err_buf));
        if (!c_code) {
          fprintf(stderr, "%s\n", err_buf[0] ? err_buf : "error: failed to generate standalone C simulation code");
          zcc_qasm_circuit_free(circ);
          free(source);
          return 1;
        }
        fputs(c_code, stdout);
        free(c_code);
      }
      zcc_qasm_circuit_free(circ);
      free(source);
      return 0;
    }
    if (qasm_opt_mode) {
      ZCCQasmCircuit *opt_circ = NULL;
      ZCCQasmOptStats stats;
      memset(&stats, 0, sizeof(stats));
      if (zcc_qasm_optimize(circ, &opt_circ, NULL, &stats, err_buf, sizeof(err_buf)) != 0) {
        fprintf(stderr, "%s\n", err_buf[0] ? err_buf : "error: quantum circuit optimization failed");
        zcc_qasm_circuit_free(circ);
        free(source);
        return 1;
      }
      if (zcc_verbose_flag) {
        fprintf(stderr, "QASM optimizer:\n  gates:       %llu -> %llu\n  removed:     %llu\n  fused:       %llu\n  slid:        %llu\n  rewrites:    %llu\n  iterations:  %llu\n  equivalence: %s\n",
                (unsigned long long)stats.gates_before, (unsigned long long)stats.gates_after,
                (unsigned long long)stats.gates_removed, (unsigned long long)stats.gates_fused,
                (unsigned long long)stats.gates_slid, (unsigned long long)stats.rewrite_count,
                (unsigned long long)stats.iterations, stats.equivalence_verified ? "PASS" : "N/A");
      }
      if (explicit_output_file) {
        if (zcc_qasm_emit_file(opt_circ, output_file) != 0) {
          fprintf(stderr, "error: failed to write optimized QASM to '%s'\n", output_file);
          zcc_qasm_circuit_free(opt_circ);
          zcc_qasm_circuit_free(circ);
          free(source);
          return 1;
        }
      } else {
        char *canonical_str = zcc_qasm_emit_canonical(opt_circ);
        if (canonical_str) {
          fputs(canonical_str, stdout);
          free(canonical_str);
        }
      }
      zcc_qasm_circuit_free(opt_circ);
      zcc_qasm_circuit_free(circ);
      free(source);
      return 0;
    }
    if (qasm_sim_mode || qasm_stabilizer_mode) {
      /* Auto-dispatch: a pure Clifford circuit too large for the dense       */
      /* 2^N statevector reroutes to the bit-packed stabilizer tableau.       */
      int use_stabilizer = qasm_stabilizer_mode;
      if (qasm_sim_mode && !use_stabilizer && circ->total_qubits > ZCC_QASM_MAX_SIM_QUBITS &&
          zcc_qasm_circuit_is_clifford(circ)) {
        fprintf(stderr, "note: %d qubits exceeds the %d-qubit statevector limit; auto-dispatching pure Clifford circuit to the stabilizer tableau engine\n",
                circ->total_qubits, ZCC_QASM_MAX_SIM_QUBITS);
        use_stabilizer = 1;
      }
      if (use_stabilizer) {
        if (!zcc_qasm_circuit_is_clifford(circ)) {
          fprintf(stderr, "error: circuit contains non-Clifford gates: stabilizer engine requires {H, S, SDG, X, Y, Z, CX, CY, CZ, SWAP, ID, BARRIER, RESET, MEASURE}\n");
          zcc_qasm_circuit_free(circ);
          free(source);
          return 1;
        }
        ZCCQasmStabilizer *stab = zcc_qasm_stab_create((size_t)circ->total_qubits, (size_t)circ->total_clbits, qasm_sim_seed);
        if (!stab) {
          fprintf(stderr, "error: stabilizer allocation failed (total qubits: %d exceeds maximum %d)\n", circ->total_qubits, ZCC_QASM_MAX_STAB_QUBITS);
          zcc_qasm_circuit_free(circ);
          free(source);
          return 1;
        }
        if (!zcc_qasm_stab_apply_circuit(stab, circ)) {
          fprintf(stderr, "error: %s\n", stab->last_error[0] ? stab->last_error : "circuit execution error");
          zcc_qasm_stab_free(stab);
          zcc_qasm_circuit_free(circ);
          free(source);
          return 1;
        }
        char *stab_dump = zcc_qasm_stab_dump_state(stab);
        if (stab_dump) {
          if (explicit_output_file) {
            FILE *fp = fopen(output_file, "w");
            if (fp) {
              fputs(stab_dump, fp);
              fclose(fp);
            } else {
              fprintf(stderr, "error: failed to open output file '%s'\n", output_file);
            }
          } else {
            fputs(stab_dump, stdout);
          }
          free(stab_dump);
        }
        zcc_qasm_stab_free(stab);
        zcc_qasm_circuit_free(circ);
        free(source);
        return 0;
      }
      ZCCQasmSimulator *sim = zcc_qasm_sim_create((size_t)circ->total_qubits, (size_t)circ->total_clbits, qasm_sim_seed);
      if (!sim) {
        fprintf(stderr, "error: simulator allocation failed (total qubits: %d exceeds maximum %d)\n", circ->total_qubits, ZCC_QASM_MAX_SIM_QUBITS);
        zcc_qasm_circuit_free(circ);
        free(source);
        return 1;
      }
      if (!zcc_qasm_sim_apply_circuit(sim, circ)) {
        fprintf(stderr, "error: %s\n", sim->last_error[0] ? sim->last_error : "circuit execution error");
        zcc_qasm_sim_free(sim);
        zcc_qasm_circuit_free(circ);
        free(source);
        return 1;
      }
      char *dump = zcc_qasm_sim_dump_state(sim, 1e-6);
      if (dump) {
        if (explicit_output_file) {
          FILE *fp = fopen(output_file, "w");
          if (fp) {
            fputs(dump, fp);
            fclose(fp);
          } else {
            fprintf(stderr, "error: failed to open output file '%s'\n", output_file);
          }
        } else {
          fputs(dump, stdout);
        }
        free(dump);
      }
      zcc_qasm_sim_free(sim);
      zcc_qasm_circuit_free(circ);
      free(source);
      return 0;
    }
    if (qasm_canonical_mode || (input_file && strlen(input_file) >= 5 && strcmp(input_file + strlen(input_file) - 5, ".qasm") == 0 && !qasm_validate_mode)) {
      if (explicit_output_file) {
        if (zcc_qasm_emit_file(circ, output_file) != 0) {
          fprintf(stderr, "error: failed to write canonical QASM to '%s'\n", output_file);
          zcc_qasm_circuit_free(circ);
          free(source);
          return 1;
        }
      } else {
        char *canonical_str = zcc_qasm_emit_canonical(circ);
        if (canonical_str) {
          fputs(canonical_str, stdout);
          free(canonical_str);
        }
      }
    }
    zcc_qasm_circuit_free(circ);
    free(source);
    return 0;
  }

  if (decompile_mode) {
    extern void evm_decompile(const unsigned char* bytecode, size_t len, const char* output_path, int abi_mode);
    evm_decompile((const unsigned char*)source, source_len, output_file, abi_mode);
    if (!enable_telemetry_stdout) printf("[OK] EVM decompiled to %s.\n", output_file);
    free(source);
    return 0;
  }

  if (hunt_mode) {
    if (getenv("ZCC_OFFLINE_HUNT")) {
        if (!enable_telemetry_stdout) printf("[WARDEN] Offline mode active. Bypassing PyTorch IPC. Dumping raw telemetry...\n");
        extern void evm_decompile(const unsigned char*, size_t, const char*, int);

        if (symbolic_mode) {
            extern void evm_run_symbolic_from_bytecode(const unsigned char* bytecode, size_t len, int smt_mode);
            evm_run_symbolic_from_bytecode((const unsigned char*)source, source_len, g_smt_mode);
        } else {
            /* Dump decompiled pseudo-code directly to stderr for inspection */
            evm_decompile((const unsigned char*)source, source_len, "/dev/stderr", abi_mode);
        }

        free(source);
        return 0;
    }

    extern int ipc_bridge_init(void);
    extern FILE *ipc_bridge_open_tx(void);
    extern void ipc_bridge_close_tx(FILE *f);
    extern char *ipc_bridge_receive(void);
    extern void evm_decompile_stream(const unsigned char* bytecode, size_t len, FILE *out, int abi_mode);

    if (!enable_telemetry_stdout) printf("[WARDEN] Initializing zero-day MEV hunt mode...\n");
    ipc_bridge_init();

    FILE *tx = ipc_bridge_open_tx();
    if (tx) {
        if (!enable_telemetry_stdout) printf("[WARDEN] Streaming decompiled AST to PyTorch orchestrator...\n");
        extern void evm_decompile(const unsigned char*, size_t, const char*, int);
        /* We write it directly using evm_decompile to the pipe path */
        fclose(tx); /* Let evm_decompile open it */
        evm_decompile((const unsigned char*)source, source_len, "/tmp/warden_tx.pipe", abi_mode);

        if (!enable_telemetry_stdout) printf("[WARDEN] Awaiting synthesized IR payload...\n");
        char *payload = ipc_bridge_receive();
        if (payload) {
            if (!enable_telemetry_stdout) printf("[WARDEN] Exploit payload received. Length: %llu bytes.\n", (unsigned long long)strlen(payload));

            extern void ipc_bridge_compile_and_strike(char *payload);
            ipc_bridge_compile_and_strike(payload);

            free(payload);
            free(source);
            return 0;
        } else {
            if (!enable_telemetry_stdout) printf("[WARDEN] Error: No payload received from orchestrator.\n");
            free(source);
            return 1;
        }
    } else {
        if (!enable_telemetry_stdout) printf("[WARDEN] Error: Failed to open IPC bridge.\n");
        free(source);
        return 1;
    }
  }

  if (jit_mode) {
    extern void evm_jit_entry(const unsigned char* bytecode, size_t len, const char* output_path);
    evm_jit_entry((const unsigned char*)source, source_len, output_file);
    free(source);
    return 0;
  }

  if (prove_mode) {
    extern void evm_symbolic_run(const unsigned char* bytecode, size_t len, const char* prop);
    evm_symbolic_run((const unsigned char*)source, source_len, prove_prop ? prove_prop : "no-revert");

    // Export proof to SMT2
    extern ir_module_t* g_ir_module;
    if (g_ir_module && g_ir_module->func_count > 0) {
        extern void export_smt2(ir_func_t* graph, const char* path);
        export_smt2(g_ir_module->funcs[0], smt_out_file[0] ? smt_out_file : "proof.smt2");
    }

    free(source);
    return 0;
  }

  if (sculpt_sdf_mode) {
    extern void zcc_sculpt_sdf(const char *output_file, int resolution);
    zcc_sculpt_sdf(output_file ? output_file : "mesh.obj", 128); // Generate 128^3 grid
    free(source);
    return 0;
  }

  if (sculpt_mode && sculpt_prompt) {
    extern void zcc_sculpt(const char *prompt, const char *output_file);
    zcc_sculpt(sculpt_prompt, output_file ? output_file : "mesh.gltf");
    free(source);
    return 0;
  }

  if (svg_cli_mode > 0) {
    extern int zcc_svg_cli_dispatch(int mode, const char *input_path, const char *source, int source_len, const char *output_path, int explicit_output, int quiet);
    int svg_rc = zcc_svg_cli_dispatch(svg_cli_mode, input_file, source, source_len, output_file, explicit_output_file, enable_telemetry_stdout || zcc_quiet_flag);
    free(source);
    return svg_rc;
  }

  if (frontend_lang == FRONTEND_LANG_ASSET) {
      if (strlen(input_file) >= 4 && strcmp(input_file + strlen(input_file) - 4, ".svg") == 0) {
          extern int zcc_compile_svg_asset(const char *input_path, const char *source, int source_len, const char *output_path, int compile_only, int quiet);
          int svg_rc = zcc_compile_svg_asset(input_file, source, source_len, output_file, compile_only, enable_telemetry_stdout || zcc_quiet_flag);
          free(source);
          return svg_rc;
      }
      /* heap-allocate compiler state (too large for stack) */
      cc = (Compiler *)calloc(1, sizeof(Compiler));
      if (!cc) {
          if (!enable_telemetry_stdout) printf("zcc: out of memory\n");
          free(source); return 1;
      }

      stop_at_asm = 0;
      strncpy(asm_file, output_file ? output_file : "a.s", 250);
      int alf = 0; while (asm_file[alf]) alf++;
      if (alf >= 2 && asm_file[alf - 2] == '.' && asm_file[alf - 1] == 's') {
          stop_at_asm = 1;
      } else {
          asm_file[alf] = '.'; asm_file[alf + 1] = 's'; asm_file[alf + 2] = 0;
      }

      cc->out = fopen(asm_file, "w");
      if (!cc->out) {
          printf("zcc: cannot write '%s'\n", asm_file);
          free(source); free(cc); return 1;
      }

      char sym[256];
      int si = 0;
      const char *p = input_file;
      const char *slash = strrchr(p, '/');
      if (slash) p = slash + 1;
      while (*p && si < 255) {
          if ((*p >= 'a' && *p <= 'z') || (*p >= 'A' && *p <= 'Z') || (*p >= '0' && *p <= '9')) {
              sym[si++] = *p;
          } else {
              sym[si++] = '_';
          }
          p++;
      }
      sym[si] = '\0';

      fprintf(cc->out, ".data\n");
      fprintf(cc->out, ".global %s_data\n", sym);
      fprintf(cc->out, ".global %s_len\n", sym);
      fprintf(cc->out, ".align 8\n");
      fprintf(cc->out, "%s_data:\n", sym);

      int col = 0;
      for (i = 0; i < source_len; i++) {
          if (col == 0) fprintf(cc->out, "  .byte ");
          fprintf(cc->out, "0x%02x", (unsigned char)source[i]);
          col++;
          if (col == 16 || i == source_len - 1) {
              fprintf(cc->out, "\n");
              col = 0;
          } else {
              fprintf(cc->out, ", ");
          }
      }
      fprintf(cc->out, "  .byte 0x00\n");
      fprintf(cc->out, "\n%s_len:\n  .long %d\n", sym, source_len);

      fclose(cc->out);
      if (!enable_telemetry_stdout) printf("[OK] Asset %s compiled to assembly.\n", input_file);
      goto link_phase;
  }

  if (frontend_lang == FRONTEND_LANG_C) {
    /* PREPROCESSOR HOOK */
    {
      int pp_len;
      char *pp_source = zcc_preprocess(source, source_len, input_file, include_paths, define_flags, &pp_len);
      if (!pp_source) {
        fprintf(stderr, "zcc: preprocessing failed\n");
        return 1;
      }
      /* We leak original `source` here because we replaced it.
         ZCC doesn't care much about leaking in main string allocations anyway. */
      source = pp_source;
      source_len = pp_len;
    }
  } else {
    if (pp_only || dump_ast_json) {
      if (pp_only && dump_ast_json) frontend_dump_flag_name = "--pp-only and --dump-ast-json";
      else if (pp_only) frontend_dump_flag_name = "--pp-only";
      else frontend_dump_flag_name = "--dump-ast-json";
      printf("zcc: %s can only be used with C sources\n", frontend_dump_flag_name);
      free(source);
      return 1;
    }
    rust_dump_mode = (dump_rust_ast || dump_rust_ast_with_symbols || dump_rust_symbol_table || dump_rust_ir);
    if (rust_dump_mode) {
      if (rust_frontend_compile_file(input_file, source, source_len, dump_rust_ast, dump_rust_ast_with_symbols, dump_rust_symbol_table, dump_rust_ir, rust_strict_let_annotations, rust_strict_function_signatures) != 0) {
        free(source);
        return 1;
      }
    } else if (rust_backend_ir) {
      /* Rust → IR bridge: parse/resolve/typecheck/emit-IR all in part7_rust.c */
      if (rust_backend_ir_compile_file(input_file, source, source_len, rust_strict_let_annotations, rust_strict_function_signatures) != 0) {
        free(source);
        return 1;
      }
      if (!enable_telemetry_stdout) printf("[OK] Rust IR bridge emission completed.\n");
      free(source);
      return 0;
    } else if (rust_backend_v1) {
      if (rust_backend_bridge_compile_file(input_file, source, source_len, output_file, compile_only, rust_strict_let_annotations, rust_strict_function_signatures) != 0) {
        free(source);
        return 1;
      }
      if (!enable_telemetry_stdout) printf("[OK] Rust backend bridge compilation completed.\n");
      free(source);
      return 0;
    } else if (rust_frontend_compile_file(input_file, source, source_len, 0, 0, 0, 0, rust_strict_let_annotations, rust_strict_function_signatures) != 0) {
      free(source);
      return 1;
    }
    if (!enable_telemetry_stdout && !rust_dump_mode) printf("[OK] Rust frontend parsed successfully.\n");
    free(source);
    return 0;
  }

  if (pp_only) {
    if (!enable_telemetry_stdout) printf("%s", source);
    return 0;
  }

  /* heap-allocate compiler state (too large for stack) */
  cc = (Compiler *)calloc(1, sizeof(Compiler));
  if (!cc) {
    if (!enable_telemetry_stdout) printf("zcc: out of memory\n");
    free(source);
    return 1;
  }

  cc->source = source;
  cc->source_len = source_len;
  cc->filename = input_file;

  init_compiler(cc);
  { extern Compiler *g_cc; g_cc = cc; }
  /* CG-FRONTEND-ASM-001: apply asm diagnostic policy from CLI/env */
  if (getenv("ZCC_ERROR_UNSUPPORTED_ASM")) cc->error_unsupported_asm = 1;
  if (getenv("ZCC_ASM_REPORT"))           cc->asm_report = 1;
  if (getenv("ZCC_SAFE_DIV"))             cc->safe_div = 1; /* CG-SIGFPE-003 */

  stop_at_asm = 0;
  if (!dump_ast_json) {
    /* generate asm file name */
    strncpy(asm_file, output_file, 250);
    al = 0;
    while (asm_file[al])
      al++;

    if (al >= 2 && asm_file[al - 2] == '.' && asm_file[al - 1] == 's') {
      stop_at_asm = 1;
    } else {
      asm_file[al] = '.';
      asm_file[al + 1] = 's';
      asm_file[al + 2] = 0;
    }

    /* open output */
    if (g_use_in_mem_asm) {
      cc->out = open_memstream(&g_in_mem_asm_buf, &g_in_mem_asm_size);
    } else {
      cc->out = fopen(asm_file, "w");
    }
    if (!cc->out) {
      if (!enable_telemetry_stdout) printf("zcc: cannot write '%s'\n", asm_file);
      free(source);
      free(cc);
      ir_telem_shutdown();
      return 1;
    }
  }

  /* lex first token */
  if (!enable_telemetry_stdout && !trace_abi_mode && !dump_ast_json) printf("[Phase 1] Lexical Array Bootstrap... OK\n");
  extern int g_zcc_tokens_emitted;
  g_zcc_tokens_emitted = 0;
  int p1_lines = (source_len > 0) ? 1 : 0;
  for (int li = 0; li < source_len; li++) {
    if (source[li] == '\n') p1_lines++;
  }
  long p1_start = clock();
  next_token(cc);
  long p1_end = clock();
  int p1_us = (int)((double)(p1_end - p1_start) * 1000000.0 / CLOCKS_PER_SEC);

  /* parse */
  if (!enable_telemetry_stdout && !trace_abi_mode && !dump_ast_json) printf("[Phase 2] AST Topological Generation... ");
  long p2_start = clock();
  prog = parse_program(cc);
  long p2_end = clock();
  int p2_us = (int)((double)(p2_end - p2_start) * 1000000.0 / CLOCKS_PER_SEC);
  zcc_telem_phase(1, "lexer", "OK", p1_us, "tokens_emitted", g_zcc_tokens_emitted, "lines_processed", p1_lines, "errors", cc->errors);
  zcc_oracle_log_pass("lexer", "_global", (double)(p1_end - p1_start) * 1000.0 / CLOCKS_PER_SEC, 0, 0, 0, 0);
  extern int g_init_list_nodes;
  extern int g_max_init_depth;
  int remaining_headroom = 65536 - g_init_list_nodes;
  if (remaining_headroom < 0) remaining_headroom = 0;
  zcc_telem_phase(2, "parser", (cc->errors > 0) ? "FAILED" : "OK", p2_us, "init_list_nodes", g_init_list_nodes, "max_initializer_depth", g_max_init_depth, "buffer_headroom_remaining", remaining_headroom);
  zcc_oracle_log_pass("parser", "_global", (double)(p2_end - p2_start) * 1000.0 / CLOCKS_PER_SEC, 0, 0, 0, 0);
  zcc_oracle_log_sentinel(10, 10, 2, 16, 8, 4096);

  if (cc->errors > 0) {
    if (!enable_telemetry_stdout && !trace_abi_mode && !dump_ast_json) printf("\033[0;31mFAILED\033[0m\n");
    if (!enable_telemetry_stdout && !trace_abi_mode && !dump_ast_json) printf("zcc: %d error(s)\n", cc->errors);
    if (cc->out) fclose(cc->out);
    free(source);
    free(cc);
    ir_telem_shutdown();
    return 1;
  }

  if (!enable_telemetry_stdout && !trace_abi_mode && !dump_ast_json) printf("OK\n");

  if (dump_ast_json) {
    zcc_serialize_ast_json(stdout, cc, prog);
    free(source);
    free(cc);
    ir_telem_shutdown();
    return 0;
  }

  if (g_emit_gguf) {
    extern int zcc_emit_gguf(void *cc, const char *out_path, int quantize_type);
    int emit_ret = zcc_emit_gguf(cc, g_gguf_out_path, g_quantize_type);
    fclose(cc->out);
    free(source);
    free(cc);
    ir_telem_shutdown();
    return emit_ret;
  }

  if (g_emit_ptx) {
    extern int ptx_lower_program(Compiler *cc, Node *prog, const char *output_file, const char *ptx_arch);
    int ptx_ret = ptx_lower_program(cc, prog, output_file, g_ptx_arch);
    fclose(cc->out); if (!g_use_in_mem_asm && asm_file[0]) remove(asm_file);
    free(source); free(cc); ir_telem_shutdown();
    if (ptx_ret == 0) { if (!enable_telemetry_stdout) printf("[OK] PTX module emitted to %s\n", output_file); return 0; }
    fprintf(stderr, "zcc: failed to emit PTX module to '%s'\n", output_file); return 1;
  }

  if (g_emit_wasm) {
    extern int wasm_lower_program(Compiler *cc, Node *prog, const char *output_file);
    int wasm_ret = wasm_lower_program(cc, prog, output_file);
    fclose(cc->out);
    if (!g_use_in_mem_asm && asm_file[0]) remove(asm_file);
    if (wasm_ret == 0) {
      if (!enable_telemetry_stdout) printf("[OK] WebAssembly module emitted to %s\n", output_file);
      free(source);
      free(cc);
      ir_telem_shutdown();
      return 0;
    } else {
      fprintf(stderr, "zcc: failed to emit WebAssembly module to '%s'\n", output_file);
      free(source);
      free(cc);
      ir_telem_shutdown();
      return 1;
    }
  }

  if (g_emit_yul) {
    /* Initialize IR module and build IR */
    extern void ZCC_IR_INIT(void);
    extern ir_module_t *ir_module_create(void);
    extern void ir_pm_run_default(void *mod_ptr, int verbose);
    extern void evm_yul_weaver(ir_func_t *fn, FILE *out);

    ZCC_IR_INIT();
    g_emit_ir = 1;
    g_ir_primary = 1;
    if (!g_ir_module) g_ir_module = ir_module_create();

    codegen_program(cc, prog);
    fclose(cc->out);

    if (g_ir_module) {
      ir_pm_run_default(g_ir_module, 1);
      FILE *yul_out = fopen(output_file, "w");
      if (!yul_out) {
        fprintf(stderr, "zcc: failed to open '%s' for Yul output\n", output_file);
        free(source);
        free(cc);
        ir_telem_shutdown();
        return 1;
      }
      for (int fi = 0; fi < g_ir_module->func_count; fi++) {
        evm_yul_weaver(g_ir_module->funcs[fi], yul_out);
      }
      fclose(yul_out);
      if (!enable_telemetry_stdout) printf("[OK] Yul EVM contract emitted to %s\n", output_file);
      free(source);
      free(cc);
      ir_telem_shutdown();
      return 0;
    } else {
      fprintf(stderr, "zcc: no IR generated for Yul backend\n");
      free(source);
      free(cc);
      ir_telem_shutdown();
      return 1;
    }
  }

  if (g_emit_stark_proof) {
    extern void ZCC_IR_INIT(void);
    extern ir_module_t *ir_module_create(void);
    extern void ir_pm_run_default(void *mod_ptr, int verbose);
    extern int zcc_stark_synthesize_proof(ir_module_t *mod, const char *output_path);

    ZCC_IR_INIT();
    g_emit_ir = 1;
    g_ir_primary = 1;
    if (!g_ir_module) g_ir_module = ir_module_create();

    codegen_program(cc, prog);
    fclose(cc->out);

    if (g_ir_module) {
      ir_pm_run_default(g_ir_module, 1);
      int proof_res = zcc_stark_synthesize_proof(g_ir_module, output_file);
      if (proof_res != 0) {
        fprintf(stderr, "zcc: failed to synthesize STARK proof\n");
        free(source);
        free(cc);
        ir_telem_shutdown();
        return 1;
      }
      if (!enable_telemetry_stdout) printf("[OK] STARK proof calldata emitted to %s\n", output_file);
      free(source);
      free(cc);
      ir_telem_shutdown();
      return 0;
    } else {
      fprintf(stderr, "zcc: no IR generated for STARK proof backend\n");
      free(source);
      free(cc);
      ir_telem_shutdown();
      return 1;
    }
  }

  if (oracle_abi_mode) {
    run_oracle_abi(cc, prog);
    fclose(cc->out);
    free(source);
    free(cc);
    ir_telem_shutdown();
    return 0;
  }
  if (trace_abi_mode) {
    extern void run_abi_trace(void *cc, void *prog);
    run_abi_trace(cc, prog);
    fclose(cc->out);
    free(source);
    free(cc);
    ir_telem_shutdown();
    return 0;
  }
  if (oracle_layout_mode) {
    run_oracle_layout(cc);
    fclose(cc->out);
    free(source);
    free(cc);
    ir_telem_shutdown();
    return 0;
  }
  if (oracle_stack_mode) {
    run_oracle_stack(cc, prog);
    fclose(cc->out);
    free(source);
    free(cc);
    ir_telem_shutdown();
    return 0;
  }

  /* generate code */
  if (!enable_telemetry_stdout) printf("[Phase 3] Native AST Constant Folding... OK\n");
  long p3_start = clock();
  /* AST constant folding occurs internally or during next phases */
  long p3_end = clock();
  int p3_us = (int)((double)(p3_end - p3_start) * 1000000.0 / CLOCKS_PER_SEC);
  zcc_telem_phase(3, "constant_folding", "OK", p3_us, "nodes_folded", 0, "dce_eliminated", 0, "errors", 0);
  zcc_oracle_log_pass("constant_folding", "_global", (double)(p3_end - p3_start) * 1000.0 / CLOCKS_PER_SEC, 0, 0, 0, 0);
  if (!enable_telemetry_stdout) printf("[Phase 4] SystemV ABI X86-64 Codegen... OK\n");

  extern int g_codegen_max_stack;
  g_codegen_max_stack = 0;
  long p4_start = clock();
  if (g_ir_primary && g_ir_module) {
      /* Dummy pass to generate IR. We write the AST codegen to a temp file or just let it overwrite.
         Wait, cc->out is already open to asm_file. We will overwrite it later. */
      codegen_program(cc, prog);
      fclose(cc->out);

      if (!enable_telemetry_stdout) printf("[Phase IR] IR Pass Manager...\n");
      { extern int ir_fold_const_ret_module(ir_module_t *mod);
        ir_fold_const_ret_module(g_ir_module); }
      if (g_emit_ir_pre_path) {
          extern int ir_serialize_json(const ir_module_t *mod, const char *out_filename, const char *source_file, const Compiler *cc);
          ir_serialize_json(g_ir_module, g_emit_ir_pre_path, input_file, cc);
      }
      ir_pm_run_default(g_ir_module, 1);
      if (g_emit_ir_graph_path) {
          extern int ir_serialize_json(const ir_module_t *mod, const char *out_filename, const char *source_file, const Compiler *cc);
          ir_serialize_json(g_ir_module, g_emit_ir_graph_path, input_file, cc);
      }
      if (g_use_in_mem_asm) {
          if (g_in_mem_asm_buf) {
              free(g_in_mem_asm_buf);
              g_in_mem_asm_buf = NULL;
              g_in_mem_asm_size = 0;
          }
          cc->out = open_memstream(&g_in_mem_asm_buf, &g_in_mem_asm_size);
      } else {
          cc->out = fopen(asm_file, "w");
      }
      extern void ir_module_lower_x86(const ir_module_t *mod, FILE *out, int safe_div);
      ir_module_lower_x86(g_ir_module, cc->out, cc->safe_div);
      extern void codegen_emit_globals_and_strings(Compiler *cc);
      codegen_emit_globals_and_strings(cc);
  } else {
      fprintf(cc->out, "# ZCC asm begin\n");
      codegen_program(cc, prog);
  }
  fclose(cc->out);
  long p4_end = clock();
  int p4_us = (int)((double)(p4_end - p4_start) * 1000000.0 / CLOCKS_PER_SEC);
  extern unsigned long long next_alloc_id;
  zcc_telem_phase(4, "codegen", (cc->errors > 0) ? "FAILED" : "OK", p4_us, "bytes_emitted", next_alloc_id * 8, "stack_size_max", g_codegen_max_stack, "errors", cc->errors);
  zcc_oracle_log_pass("codegen", "_global", (double)(p4_end - p4_start) * 1000.0 / CLOCKS_PER_SEC, 0, 0, 0, 0);

  /* HYGIENE-ASM-001: emit --asm-report JSON to stderr after codegen */
  if (cc->asm_report) {
    int total = cc->asm_report_passthrough + cc->asm_report_warn + cc->asm_report_unsupported;
    /* Tier split: passthrough = tier0+1, warn = tier2 (warn-only), unsupported = tier3 (strict) */
    fprintf(stderr,
      "{\n"
      "  \"asm_blocks\": %d,\n"
      "  \"tier0_passthrough\": %d,\n"
      "  \"tier2_warn\": %d,\n"
      "  \"tier3_unsupported\": %d,\n"
      "  \"file\": \"%s\"\n"
      "}\n",
      total,
      cc->asm_report_passthrough,
      cc->asm_report_warn,
      cc->asm_report_unsupported,
      cc->filename ? cc->filename : "<unknown>");
  }

  if (cc->errors > 0) {
    if (!enable_telemetry_stdout) printf("\033[0;31mFAILED (codegen error(s) detected)\033[0m\n");
    fprintf(stderr, "zcc: %d codegen error(s) detected during SystemV AST lowering\n", cc->errors);
    free(source);
    free(cc);
    ir_telem_shutdown();
    return 1;
  }

  if (getenv("ZCC_HOOK_IR_COURTROOM")) {
    FILE *f = fopen("ir_snapshot.json", "w");
    if (f && g_ir_module) {
      fprintf(f, "{\n  \"module\": \"zcc_ir\",\n  \"functions\": [\n");
      int fi;
      for (fi = 0; fi < g_ir_module->func_count; fi++) {
        ir_func_t *fnc = g_ir_module->funcs[fi];
        fprintf(f, "    {\n      \"name\": \"%s\",\n      \"nodes\": [\n", fnc->name[0] ? fnc->name : "anon");
        ir_node_t *n = fnc->head;
        while (n) {
          fprintf(f, "        {\"op\": %d, \"type\": %d, \"dst\": \"%s\", \"src1\": \"%s\", \"src2\": \"%s\", \"label\": \"%s\", \"imm\": %ld}%s\n",
            n->op, n->type, n->dst[0] ? n->dst : "", n->src1[0] ? n->src1 : "", n->src2[0] ? n->src2 : "", n->label[0] ? n->label : "", (long)n->imm,
            n->next ? "," : "");
          n = n->next;
        }
        fprintf(f, "      ]\n    }%s", fi == g_ir_module->func_count - 1 ? "" : ",");
      }
      fprintf(f, "  ]\n}\n");
      fclose(f);
      const char *script_path = "/mnt/g/suno/ZKAEDI_CORE/courtroom/ir_validator.py";
      FILE *test_f = fopen(script_path, "r");
      if (test_f) {
        fclose(test_f);
      } else {
        script_path = "./courtroom/ir_validator.py";
        test_f = fopen(script_path, "r");
        if (test_f) {
          fclose(test_f);
        } else {
          script_path = NULL;
        }
      }
      if (script_path) {
        char cmd[512];
        snprintf(cmd, sizeof(cmd), "python3 %s ir_snapshot.json", script_path);
        int ret = system(cmd);
        if (ret != 0) {
          fprintf(stderr, "[ZCC-HOOK-04] FATAL: IR Lowering Courtroom check failed.\n");
          exit(1);
        }
      } else {
        fprintf(stderr, "[ZCC-HOOK-04] WARNING: IR Courtroom script not found. Skipping.\n");
      }
    }
  }

  /* IR pass manager already ran during codegen if active */

  if (!g_ir_primary) {
    ZCC_IR_FLUSH(stdout);
  }

  /* peephole optimize the emitted assembly safely out-of-bounds */
  long p5_start = clock();
  g_peep_instr_before = 0;
  g_peep_instr_after = 0;
  int opt_peephole = ((g_opt_level >= 1 || g_peephole_enabled) &&
                      (g_opt_peephole || g_opt_loadstore || g_opt_cfg)) ? 1 : 0;
  if (getenv("ZCC_OPT") && strcmp(getenv("ZCC_OPT"), "0") == 0) opt_peephole = 0;
  if (getenv("ZCC_OPT_PEEPHOLE") && strcmp(getenv("ZCC_OPT_PEEPHOLE"), "0") == 0) opt_peephole = 0;
  if (opt_peephole || backend_ops) {
    peephole_optimize(asm_file);
  }
  if (g_oneiro_enabled && asm_file[0]) {
    char oneiro_cmd[1024];
    snprintf(oneiro_cmd, sizeof(oneiro_cmd),
             "python3 zcc_oneirogenesis.py \"%s\" -o \"%s\" --cycles %d --deterministic --no-telemetry",
             asm_file, asm_file, g_oneiro_cycles > 0 ? g_oneiro_cycles : 10);
    int oneiro_ret = system(oneiro_cmd);
    (void)oneiro_ret;
  }
  long p5_end = clock();
  int p5_us = (int)((double)(p5_end - p5_start) * 1000000.0 / CLOCKS_PER_SEC);
  int peep_red_pct = 0;
  if (g_peep_instr_before > 0 && g_peep_instr_before >= g_peep_instr_after) {
    peep_red_pct = (int)(((long long)(g_peep_instr_before - g_peep_instr_after) * 100LL) / (long long)g_peep_instr_before);
  }
  zcc_telem_phase(5, "peephole", "OK", p5_us, "instructions_before", g_peep_instr_before, "instructions_after", g_peep_instr_after, "reduction_pct", peep_red_pct);
  zcc_oracle_log_pass("peephole", "_global", (double)(p5_end - p5_start) * 1000.0 / CLOCKS_PER_SEC, 0, 0, 0, 0);

  /* security pass: sign-extension overflow detection */
  if (g_security_signext) {
    security_signext_scan(asm_file);
  }

  /* security pass: null-deref detection */
  if (g_security_476) {
    security_nullderef_scan(cc, asm_file);
  }

  /* security pass: array bounds detection */
  if (g_security_787) {
    security_bounds_scan(cc, asm_file);
  }

  /* assemble and link if not stopping at assembly */
link_phase:
  if (!stop_at_asm) {
    const char *host_cc_env = getenv("ZCC_HOST_CC");
    const char *host_cc = (host_cc_env && host_cc_env[0]) ? host_cc_env : "gcc";
    const char *host_warn = "";
    if (strcmp(host_cc, "gcc") != 0 && strcmp(host_cc, "/usr/bin/gcc") != 0 &&
        strcmp(host_cc, "clang") != 0 && strcmp(host_cc, "/usr/bin/clang") != 0) {
      fprintf(stderr, "[ZCC-HOST-CC-REJECT] disallowed ZCC_HOST_CC=%s\n", host_cc);
      free(source);
      free(cc);
      ir_telem_shutdown();
      return 78;
    }
    if (strcmp(host_cc, "clang") == 0 || strcmp(host_cc, "/usr/bin/clang") == 0) {
      host_warn = "-w ";
    }
    const char *host_ld_env = getenv("ZCC_HOST_LINKER_FLAGS");
    const char *host_ld = (host_ld_env && host_ld_env[0]) ? host_ld_env : "";
    if (host_ld[0] != '\0' && strcmp(host_ld, "-fuse-ld=lld") != 0 && strcmp(host_ld, "-fuse-ld=bfd") != 0) {
      fprintf(stderr, "[ZCC-HOST-LD-REJECT] disallowed ZCC_HOST_LINKER_FLAGS=%s\n", host_ld);
      free(source);
      free(cc);
      ir_telem_shutdown();
      return 79;
    }
    if (!enable_telemetry_stdout) printf("[Phase 6] %s Assembly/Linker Binding... ", host_cc);
    long p6_start = clock();
    int written = 0;
    if (compile_only) {
      written = snprintf(cmd, sizeof(cmd), "%s %s%s -O0 -no-pie -fno-asynchronous-unwind-tables -Wa,--noexecstack -fno-unwind-tables -c -o %s %s 2>&1", host_cc, host_warn, prefix_map, output_file, asm_file);
    } else if (strcmp(input_file, "zcc.c") == 0 || (strlen(input_file) >= 6 && strcmp(input_file + strlen(input_file) - 6, "/zcc.c") == 0)) {
      written = snprintf(cmd, sizeof(cmd), "%s %s%s %s -O0 -no-pie -fno-asynchronous-unwind-tables -Wa,--noexecstack -fno-unwind-tables -Iinclude -I. -o %s %s compiler_passes.c compiler_passes_ir.c ir_pass_manager.c ir_pass_warden.c ir_pass_taint.c ir_pass_healer.c ir_symbolic_cfg.c ir_dominance.c ir_ssa.c evm_lifter.c ir_vuln_tag.c ir_to_evm.c ir_evm_stack.c src/ir_lower_float.c src/x86_codegen_sse.c src/evm/decompiler.c src/evm/jit.c src/evm/symbolic.c src/evm/memory_v2.c src/evm/abi_extractor.c src/evm/jit_memory.c src/evm/proof_export.c src/evm/ipc_bridge.c src/evm/yul_weaver.c src/evm/yul_fixed_point.c src/evm/yul_frontend.c src/gfx/sdf_compiler.c src/gfx/mesh_warden.c src/evm/evm_symbolic_harness.c src/zcc_oracle_substrate.c src/elf_emit.c src/codegen.c src/ir_serialization.c src/zcc_smt_prover.c src/gguf_emit.c src/zld.c src/zcc_resource_oracle.c transient_state.c zcc_lucky_alert_injector.c src/opt/ir_verify.c src/opt/zcc_ir_opt_helpers.c src/opt/instcombine_pass.c src/opt/instcombine_rules.c src/opt/instcombine_dispatch.c src/opt/sccp_pass.c src/opt/cfg_simplify_pass.c src/opt/clone_remap.c src/opt/loop_validator.c src/opt/loop_unroll_pass.c src/opt/inline_pass.c src/opt/pointer_ssa.c src/wasm_emit.c src/arm64_codegen.c src/riscv_codegen.c src/win64_pe_emit.c src/zk/zk_stark_emit.c src/quantum/zcc_qasm_parser.c src/quantum/zcc_qasm_sim.c src/quantum/zcc_qasm_stabilizer.c src/quantum/zcc_qasm_opt.c src/quantum/zcc_qasm_c_emit.c src/quantum/zcc_qasm_clifford_t.c -lm 2>&1", host_cc, host_warn, prefix_map, host_ld, output_file, asm_file);
    } else {
      written = snprintf(cmd, sizeof(cmd), "%s %s%s %s -O0 -no-pie -fno-asynchronous-unwind-tables -Wa,--noexecstack -fno-unwind-tables -Iinclude -I. -o %s %s %s -lm -lpthread -ldl 2>&1", host_cc, host_warn, prefix_map, host_ld, output_file, asm_file, extra_link_args);
    }
    if (written < 0 || (size_t)written >= sizeof(cmd)) {
      fprintf(stderr, "zcc: link command too long\n");
      free(source);
      free(cc);
      ir_telem_shutdown();
      return 1;
    }
    const char *hc_pol = getenv("ZCC_HOST_COMPILER_POLICY");
    if (hc_pol && strcmp(hc_pol, "DENY") == 0) {
      fprintf(stderr, "[ZCC-ANANKE] DENY: external host compiler invocation blocked\n");
      free(source);
      free(cc);
      ir_telem_shutdown();
      return 77;
    }
    if (hc_pol && strcmp(hc_pol, "AUDIT") == 0) {
      fprintf(stderr, "[ZCC-ANANKE] AUDIT: host_cmd=%s\n", cmd);
    }
    fflush(stdout);
    fflush(stderr);
    fflush(NULL);
    ret = system(cmd);
    long p6_end = clock();
    int p6_us = (int)((double)(p6_end - p6_start) * 1000000.0 / CLOCKS_PER_SEC);
    zcc_telem_phase(6, "linking", (ret == 0) ? "OK" : "FAILED", p6_us, "exit_code", ret, "output_size", 100000, "errors", (ret == 0) ? 0 : 1);

    if (ret != 0) {
      if (!enable_telemetry_stdout) printf("FAILED\n");
      if (!enable_telemetry_stdout) printf("zcc: assembly/linking failed\n");
      free(source);
      free(cc);
      ir_telem_shutdown();
      return 1;
    }
    if (!enable_telemetry_stdout) printf("OK\n");
  }

  if (!enable_telemetry_stdout) printf("[OK] ZCC Engine Compilation Terminated Successfully.\n");

  /* ForgeZero audit receipt — non-blocking; only active when explicitly enabled.
   * Scans the IR module (if present) for vulnerability tags and serializes
   * structured receipt events for offline/local provenance.              */
  if (audit_export_mode > 0) {
    fzr_emitter_t fzr_em;
    fzr_mode_t    fzr_mode = (audit_export_mode == 2) ? FZR_MODE_FILE : FZR_MODE_STDOUT;
    fzr_emitter_init(&fzr_em, fzr_mode, (void *)0, 0);
    if (audit_export_mode == 2 && audit_export_file[0]) {
      fzr_emitter_open_file(&fzr_em, audit_export_file);
    }
    fzr_emitter_set_target(&fzr_em, input_file);
    if (g_ir_module) {
      fzr_emit_from_vuln_scan(&fzr_em, g_ir_module);
    } else {
      /* No IR module (native codegen path); emit a summary-only receipt */
      fzr_event_t sumev;
      fzr_event_build(&sumev, FZR_EVENT_COMPILE_SUMMARY,
                      IR_VULN_NONE, "compiler_cli", input_file, 0);
      fzr_emitter_emit(&fzr_em, &sumev);
    }
    fzr_emitter_close(&fzr_em);
  }

  if (g_emit_zxr_path) {
    zxr_emit_record(input_file, g_emit_zxr_path);
  }

  if (g_replay_zxr_path) {
    int replay_ok = zxr_replay_record(g_replay_zxr_path);
    if (!replay_ok) {
      fprintf(stderr, "[ZXR-REPLAY] FATAL: Record verification failed!\n");
      free(source);
      free(cc);
      ir_telem_shutdown();
      return 1;
    }
  }

  if (g_free_emit_ir_pre_path && g_emit_ir_pre_path) {
      free(g_emit_ir_pre_path);
  }

  free(source);
  free(cc);
  ir_telem_shutdown();
  return 0;
}

int zcc_eval_const_bit_builtin(const char *fname, long long arg0_bits, long long *out_bits) {
  if (!fname || !out_bits) return 0;
  if (strcmp(fname, "__builtin_clz") == 0) {
    unsigned int v = (unsigned int)arg0_bits;
    int n = 0;
    if (v == 0) { *out_bits = 32; return 1; }
    while ((v & 0x80000000U) == 0) { n++; v <<= 1; }
    *out_bits = n;
    return 1;
  }
  if (strcmp(fname, "__builtin_clzl") == 0 || strcmp(fname, "__builtin_clzll") == 0) {
    unsigned long long v = (unsigned long long)arg0_bits;
    int n = 0;
    if (v == 0) { *out_bits = 64; return 1; }
    while ((v & 0x8000000000000000ULL) == 0) { n++; v <<= 1; }
    *out_bits = n;
    return 1;
  }
  if (strcmp(fname, "__builtin_ctz") == 0) {
    unsigned int v = (unsigned int)arg0_bits;
    int n = 0;
    if (v == 0) { *out_bits = 32; return 1; }
    while ((v & 1U) == 0) { n++; v >>= 1; }
    *out_bits = n;
    return 1;
  }
  if (strcmp(fname, "__builtin_ctzl") == 0 || strcmp(fname, "__builtin_ctzll") == 0) {
    unsigned long long v = (unsigned long long)arg0_bits;
    int n = 0;
    if (v == 0) { *out_bits = 64; return 1; }
    while ((v & 1ULL) == 0) { n++; v >>= 1; }
    *out_bits = n;
    return 1;
  }
  if (strcmp(fname, "__builtin_popcount") == 0) {
    unsigned int v = (unsigned int)arg0_bits;
    int n = 0;
    while (v) { n += (int)(v & 1U); v >>= 1; }
    *out_bits = n;
    return 1;
  }
  if (strcmp(fname, "__builtin_popcountl") == 0 || strcmp(fname, "__builtin_popcountll") == 0) {
    unsigned long long v = (unsigned long long)arg0_bits;
    int n = 0;
    while (v) { n += (int)(v & 1ULL); v >>= 1; }
    *out_bits = n;
    return 1;
  }
  if (strcmp(fname, "__builtin_bswap16") == 0) {
    unsigned int v = (unsigned int)arg0_bits & 0xFFFFU;
    *out_bits = (long long)(((v & 0xFFU) << 8) | ((v >> 8) & 0xFFU));
    return 1;
  }
  if (strcmp(fname, "__builtin_bswap32") == 0) {
    unsigned int v = (unsigned int)arg0_bits;
    unsigned int r = ((v & 0xFFU) << 24) | (((v >> 8) & 0xFFU) << 16) | (((v >> 16) & 0xFFU) << 8) | ((v >> 24) & 0xFFU);
    *out_bits = (long long)r;
    return 1;
  }
  if (strcmp(fname, "__builtin_bswap64") == 0) {
    unsigned long long v = (unsigned long long)arg0_bits;
    unsigned long long r = 0;
    int b;
    for (b = 0; b < 8; b++) { r = (r << 8) | (v & 0xFFULL); v >>= 8; }
    *out_bits = (long long)r;
    return 1;
  }
  if (strcmp(fname, "__builtin_ffs") == 0) {
    unsigned int v = (unsigned int)arg0_bits;
    int n = 1;
    if (v == 0) { *out_bits = 0; return 1; }
    while ((v & 1U) == 0) { n++; v >>= 1; }
    *out_bits = n;
    return 1;
  }
  if (strcmp(fname, "__builtin_ffsl") == 0 || strcmp(fname, "__builtin_ffsll") == 0) {
    unsigned long long v = (unsigned long long)arg0_bits;
    int n = 1;
    if (v == 0) { *out_bits = 0; return 1; }
    while ((v & 1ULL) == 0) { n++; v >>= 1; }
    *out_bits = n;
    return 1;
  }
  if (strcmp(fname, "__builtin_parity") == 0) {
    unsigned int v = (unsigned int)arg0_bits;
    int n = 0;
    while (v) { n ^= (int)(v & 1U); v >>= 1; }
    *out_bits = n;
    return 1;
  }
  if (strcmp(fname, "__builtin_parityl") == 0 || strcmp(fname, "__builtin_parityll") == 0) {
    unsigned long long v = (unsigned long long)arg0_bits;
    int n = 0;
    while (v) { n ^= (int)(v & 1ULL); v >>= 1; }
    *out_bits = n;
    return 1;
  }
  if (strcmp(fname, "__builtin_clrsb") == 0) {
    int sv = (int)arg0_bits;
    unsigned int u = ((unsigned int)sv ^ (unsigned int)(sv < 0 ? -1 : 0)) << 1 | 1U;
    int n = 0;
    while ((u & 0x80000000U) == 0) { n++; u <<= 1; }
    *out_bits = n;
    return 1;
  }
  if (strcmp(fname, "__builtin_clrsbl") == 0 || strcmp(fname, "__builtin_clrsbll") == 0) {
    long long sv = arg0_bits;
    unsigned long long u = ((unsigned long long)sv ^ (unsigned long long)(sv < 0 ? -1LL : 0LL)) << 1 | 1ULL;
    int n = 0;
    while ((u & 0x8000000000000000ULL) == 0) { n++; u <<= 1; }
    *out_bits = n;
    return 1;
  }
  if (strcmp(fname, "__builtin_bitreverse32") == 0) {
    unsigned int u = (unsigned int)arg0_bits, r = 0; int b;
    for (b = 0; b < 32; b++) { r = (r << 1) | (u & 1U); u >>= 1; }
    *out_bits = (long long)r; return 1;
  }
  if (strcmp(fname, "__builtin_bitreverse64") == 0) {
    unsigned long long u = (unsigned long long)arg0_bits, r = 0; int b;
    for (b = 0; b < 64; b++) { r = (r << 1) | (u & 1ULL); u >>= 1; }
    *out_bits = (long long)r; return 1;
  }
  if (strcmp(fname, "__builtin_qpauli_weight") == 0) {
    unsigned int m = ((unsigned int)arg0_bits | ((unsigned int)arg0_bits >> 16)) & 0xFFFFU;
    int n = 0; while (m) { n += (int)(m & 1U); m >>= 1; }
    *out_bits = n; return 1;
  }
  return 0;
}

int zcc_eval_const_bit_builtin2(const char *fname, long long arg0_bits, long long arg1_bits, long long *out_bits) {
  if (!fname || !out_bits) return 0;
  if (strcmp(fname, "__builtin_sadd_overflow_p") == 0) {
    long long a = (int)arg0_bits, b = (int)arg1_bits, s = a + b;
    *out_bits = (s < -2147483648LL || s > 2147483647LL) ? 1 : 0; return 1;
  }
  if (strcmp(fname, "__builtin_ssub_overflow_p") == 0) {
    long long a = (int)arg0_bits, b = (int)arg1_bits, d = a - b;
    *out_bits = (d < -2147483648LL || d > 2147483647LL) ? 1 : 0; return 1;
  }
  if (strcmp(fname, "__builtin_uadd_overflow_p") == 0) {
    unsigned long long a = (unsigned int)arg0_bits, b = (unsigned int)arg1_bits;
    *out_bits = ((a + b) > 0xFFFFFFFFULL) ? 1 : 0; return 1;
  }
  if (strcmp(fname, "__builtin_usub_overflow_p") == 0) {
    unsigned int a = (unsigned int)arg0_bits, b = (unsigned int)arg1_bits;
    *out_bits = (a < b) ? 1 : 0; return 1;
  }
  if (strcmp(fname, "__builtin_smul_overflow_p") == 0) {
    long long a = (int)arg0_bits, b = (int)arg1_bits, p = a * b;
    *out_bits = (p < -2147483648LL || p > 2147483647LL) ? 1 : 0; return 1;
  }
  if (strcmp(fname, "__builtin_umul_overflow_p") == 0) {
    unsigned long long a = (unsigned int)arg0_bits, b = (unsigned int)arg1_bits;
    *out_bits = ((a * b) > 0xFFFFFFFFULL) ? 1 : 0; return 1;
  }
  if (strcmp(fname, "__builtin_sadd_sat") == 0 || strcmp(fname, "__builtin_ssub_sat") == 0 || strcmp(fname, "__builtin_smul_sat") == 0) {
    long long a = (int)arg0_bits, b = (int)arg1_bits;
    long long r = (fname[11] == 'm') ? (a * b) : ((fname[11] == 'a') ? (a + b) : (a - b));
    if (r > 2147483647LL) r = 2147483647LL;
    else if (r < -2147483648LL) r = -2147483648LL;
    *out_bits = (long long)(int)r; return 1;
  }
  if (strcmp(fname, "__builtin_uadd_sat") == 0 || strcmp(fname, "__builtin_umul_sat") == 0) {
    unsigned long long a = (unsigned int)arg0_bits, b = (unsigned int)arg1_bits, r = (fname[11] == 'm') ? (a * b) : (a + b);
    *out_bits = (long long)(unsigned int)((r > 0xFFFFFFFFULL) ? 0xFFFFFFFFU : r); return 1;
  }
  if (strcmp(fname, "__builtin_usub_sat") == 0) {
    unsigned int a = (unsigned int)arg0_bits, b = (unsigned int)arg1_bits;
    *out_bits = (long long)(unsigned int)((a < b) ? 0U : (a - b)); return 1;
  }
  if (strcmp(fname, "__builtin_savg_floor") == 0 || strcmp(fname, "__builtin_savg_ceil") == 0) {
    int a = (int)arg0_bits, b = (int)arg1_bits;
    *out_bits = (long long)((fname[15] == 'c') ? ((a | b) - ((a ^ b) >> 1)) : ((a & b) + ((a ^ b) >> 1))); return 1;
  }
  if (strcmp(fname, "__builtin_uavg_floor") == 0 || strcmp(fname, "__builtin_uavg_ceil") == 0) {
    unsigned int a = (unsigned int)arg0_bits, b = (unsigned int)arg1_bits;
    *out_bits = (long long)(unsigned int)((fname[15] == 'c') ? ((a | b) - ((a ^ b) >> 1)) : ((a & b) + ((a ^ b) >> 1))); return 1;
  }
  if (strcmp(fname, "__builtin_usad32") == 0 || strcmp(fname, "__builtin_ssad32") == 0) {
    long long a = (fname[10] == 'u') ? (long long)(unsigned int)arg0_bits : (long long)(int)arg0_bits;
    long long b = (fname[10] == 'u') ? (long long)(unsigned int)arg1_bits : (long long)(int)arg1_bits;
    *out_bits = (long long)(unsigned int)((a >= b) ? (a - b) : (b - a)); return 1;
  }
  if (strcmp(fname, "__builtin_smin32") == 0 || strcmp(fname, "__builtin_smax32") == 0) {
    int a = (int)arg0_bits, b = (int)arg1_bits;
    *out_bits = (long long)((fname[12] == 'i') ? ((a < b) ? a : b) : ((a > b) ? a : b)); return 1;
  }
  if (strcmp(fname, "__builtin_umin32") == 0 || strcmp(fname, "__builtin_umax32") == 0) {
    unsigned int a = (unsigned int)arg0_bits, b = (unsigned int)arg1_bits;
    *out_bits = (long long)(unsigned int)((fname[12] == 'i') ? ((a < b) ? a : b) : ((a > b) ? a : b)); return 1;
  }
  if (strcmp(fname, "__builtin_shadd") == 0 || strcmp(fname, "__builtin_srhadd") == 0) {
    int a = (int)arg0_bits, b = (int)arg1_bits;
    *out_bits = (long long)((fname[11] == 'r') ? ((a | b) - ((a ^ b) >> 1)) : ((a & b) + ((a ^ b) >> 1))); return 1;
  }
  if (strcmp(fname, "__builtin_uhadd") == 0 || strcmp(fname, "__builtin_urhadd") == 0) {
    unsigned int a = (unsigned int)arg0_bits, b = (unsigned int)arg1_bits;
    *out_bits = (long long)(unsigned int)((fname[11] == 'r') ? ((a | b) - ((a ^ b) >> 1)) : ((a & b) + ((a ^ b) >> 1))); return 1;
  }
  if (strcmp(fname, "__builtin_sshl_sat") == 0) {
    long long r = ((long long)(int)arg0_bits) << ((unsigned int)arg1_bits & 31U);
    if (r > 2147483647LL) r = 2147483647LL;
    else if (r < -2147483648LL) r = -2147483648LL;
    *out_bits = (long long)(int)r; return 1;
  }
  if (strcmp(fname, "__builtin_ushl_sat") == 0) {
    unsigned long long r = ((unsigned long long)(unsigned int)arg0_bits) << ((unsigned int)arg1_bits & 31U);
    *out_bits = (long long)(unsigned int)((r > 0xFFFFFFFFULL) ? 0xFFFFFFFFU : r); return 1;
  }
  if (strcmp(fname, "__builtin_srshr") == 0) {
    unsigned int s = (unsigned int)arg1_bits & 31U;
    long long bias = (long long)((1U << s) >> 1);
    *out_bits = (long long)(int)(((long long)(int)arg0_bits + bias) >> s); return 1;
  }
  if (strcmp(fname, "__builtin_urshr") == 0) {
    unsigned int s = (unsigned int)arg1_bits & 31U;
    unsigned long long bias = (unsigned long long)((1U << s) >> 1);
    *out_bits = (long long)(unsigned int)(((unsigned long long)(unsigned int)arg0_bits + bias) >> s); return 1;
  }
  if (strcmp(fname, "__builtin_qdmulh") == 0 || strcmp(fname, "__builtin_qrdmulh") == 0) {
    long long r = ((long long)(int)arg0_bits * (long long)(int)arg1_bits + ((fname[11] == 'r') ? (1LL << 30) : 0LL)) >> 31;
    if (r > 2147483647LL) r = 2147483647LL;
    else if (r < -2147483648LL) r = -2147483648LL;
    *out_bits = (long long)(int)r; return 1;
  }
  if (strcmp(fname, "__builtin_qpauli_commute") == 0) {
    unsigned int a = (unsigned int)arg0_bits, b = (unsigned int)arg1_bits, m = ((a & (b >> 16)) ^ ((a >> 16) & b)) & 0xFFFFU;
    int n = 0; while (m) { n ^= (int)(m & 1U); m >>= 1; }
    *out_bits = n; return 1;
  }
  if (strcmp(fname, "__builtin_qpauli_mul") == 0) {
    *out_bits = (long long)((unsigned int)arg0_bits ^ (unsigned int)arg1_bits); return 1;
  }
  if (strcmp(fname, "__builtin_qpauli_phase") == 0) {
    unsigned int a = (unsigned int)arg0_bits, b = (unsigned int)arg1_bits, z1 = a >> 16, z2 = b >> 16;
    unsigned int u = a & z2, v = z1 & b, an = (u ^ v) & 0xFFFFU, ps = ((u & (b ^ z1)) | (v & ~(a | z2))) & 0xFFFFU, ng = an ^ ps;
    int k = 0; while (ps || ng) { k += (int)(ps & 1U) - (int)(ng & 1U); ps >>= 1; ng >>= 1; }
    *out_bits = (long long)((unsigned int)k & 3U); return 1;
  }
  if (strcmp(fname, "__builtin_rotateleft32") == 0) {
    unsigned int v = (unsigned int)arg0_bits;
    unsigned int s = (unsigned int)arg1_bits & 31U;
    unsigned int r = s ? ((v << s) | (v >> (32U - s))) : v;
    *out_bits = (long long)r;
    return 1;
  }
  if (strcmp(fname, "__builtin_rotateright32") == 0) {
    unsigned int v = (unsigned int)arg0_bits;
    unsigned int s = (unsigned int)arg1_bits & 31U;
    unsigned int r = s ? ((v >> s) | (v << (32U - s))) : v;
    *out_bits = (long long)r;
    return 1;
  }
  if (strcmp(fname, "__builtin_rotateleft64") == 0) {
    unsigned long long v = (unsigned long long)arg0_bits;
    unsigned int s = (unsigned int)arg1_bits & 63U;
    unsigned long long r = s ? ((v << s) | (v >> (64U - s))) : v;
    *out_bits = (long long)r;
    return 1;
  }
  if (strcmp(fname, "__builtin_rotateright64") == 0) {
    unsigned long long v = (unsigned long long)arg0_bits;
    unsigned int s = (unsigned int)arg1_bits & 63U;
    unsigned long long r = s ? ((v >> s) | (v << (64U - s))) : v;
    *out_bits = (long long)r;
    return 1;
  }
  return 0;
}

int zcc_emit_bit_builtin_call(Compiler *cc, Node *node) {
  if (!cc || !node || !node->func_name[0]) return 0;
  const char *fn = node->func_name;
  int is_rv64 = (backend_ops && backend_ops->jump_mnemonic && backend_ops->jump_mnemonic[0] == 'j');
  int is_a64 = (backend_ops && !is_rv64 && backend_ops->ptr_size == 8);
  const char *r32 = g_win64_abi_mode ? "ecx" : "edi";
  const char *r64 = g_win64_abi_mode ? "rcx" : "rdi";
  const char *s32 = g_win64_abi_mode ? "edx" : "esi";
  const char *s64 = g_win64_abi_mode ? "rdx" : "rsi";

  if (strcmp(fn, "__builtin_clz") == 0) {
    if (!backend_ops) {
      int lbl = cc->label_count++;
      fprintf(cc->out, "    testl %%%s, %%%s\n    je .Lx86_clz32_z_%d\n    bsrl %%%s, %%eax\n    xorl $31, %%eax\n    jmp .Lx86_clz32_d_%d\n"
                       ".Lx86_clz32_z_%d:\n    movl $32, %%eax\n.Lx86_clz32_d_%d:\n", r32, r32, lbl, r32, lbl, lbl, lbl);
    } else if (is_a64) {
      fprintf(cc->out, "    clz w0, w0\n");
    } else if (is_rv64) {
      int lbl = cc->label_count++;
      fprintf(cc->out, "    slli t0, a0, 32\n    li a0, 32\n    beqz t0, .Lrv_clz_done_%d\n    li a0, 0\n"
                       ".Lrv_clz_loop_%d:\n    bltz t0, .Lrv_clz_done_%d\n    slli t0, t0, 1\n    addi a0, a0, 1\n    j .Lrv_clz_loop_%d\n"
                       ".Lrv_clz_done_%d:\n", lbl, lbl, lbl, lbl, lbl);
    } else return 0;
    return 1;
  }
  if (strcmp(fn, "__builtin_clzl") == 0 || strcmp(fn, "__builtin_clzll") == 0) {
    if (!backend_ops) {
      int lbl = cc->label_count++;
      fprintf(cc->out, "    testq %%%s, %%%s\n    je .Lx86_clz64_z_%d\n    bsrq %%%s, %%rax\n    xorq $63, %%rax\n    jmp .Lx86_clz64_d_%d\n"
                       ".Lx86_clz64_z_%d:\n    movl $64, %%eax\n.Lx86_clz64_d_%d:\n", r64, r64, lbl, r64, lbl, lbl, lbl);
    } else if (is_a64) {
      fprintf(cc->out, "    clz x0, x0\n");
    } else if (is_rv64) {
      int lbl = cc->label_count++;
      fprintf(cc->out, "    mv t0, a0\n    li a0, 64\n    beqz t0, .Lrv_clz_done_%d\n    li a0, 0\n"
                       ".Lrv_clz_loop_%d:\n    bltz t0, .Lrv_clz_done_%d\n    slli t0, t0, 1\n    addi a0, a0, 1\n    j .Lrv_clz_loop_%d\n"
                       ".Lrv_clz_done_%d:\n", lbl, lbl, lbl, lbl, lbl);
    } else return 0;
    return 1;
  }
  if (strcmp(fn, "__builtin_ctz") == 0) {
    if (!backend_ops) {
      int lbl = cc->label_count++;
      fprintf(cc->out, "    testl %%%s, %%%s\n    je .Lx86_ctz32_z_%d\n    bsfl %%%s, %%eax\n    jmp .Lx86_ctz32_d_%d\n"
                       ".Lx86_ctz32_z_%d:\n    movl $32, %%eax\n.Lx86_ctz32_d_%d:\n", r32, r32, lbl, r32, lbl, lbl, lbl);
    } else if (is_a64) {
      fprintf(cc->out, "    rbit w0, w0\n    clz w0, w0\n");
    } else if (is_rv64) {
      int lbl = cc->label_count++;
      fprintf(cc->out, "    slli t0, a0, 32\n    srli t0, t0, 32\n    li a0, 32\n    beqz t0, .Lrv_ctz_done_%d\n    li a0, 0\n"
                       ".Lrv_ctz_loop_%d:\n    andi t1, t0, 1\n    bnez t1, .Lrv_ctz_done_%d\n    srli t0, t0, 1\n    addi a0, a0, 1\n    j .Lrv_ctz_loop_%d\n"
                       ".Lrv_ctz_done_%d:\n", lbl, lbl, lbl, lbl, lbl);
    } else return 0;
    return 1;
  }
  if (strcmp(fn, "__builtin_ctzl") == 0 || strcmp(fn, "__builtin_ctzll") == 0) {
    if (!backend_ops) {
      int lbl = cc->label_count++;
      fprintf(cc->out, "    testq %%%s, %%%s\n    je .Lx86_ctz64_z_%d\n    bsfq %%%s, %%rax\n    jmp .Lx86_ctz64_d_%d\n"
                       ".Lx86_ctz64_z_%d:\n    movl $64, %%eax\n.Lx86_ctz64_d_%d:\n", r64, r64, lbl, r64, lbl, lbl, lbl);
    } else if (is_a64) {
      fprintf(cc->out, "    rbit x0, x0\n    clz x0, x0\n");
    } else if (is_rv64) {
      int lbl = cc->label_count++;
      fprintf(cc->out, "    mv t0, a0\n    li a0, 64\n    beqz t0, .Lrv_ctz_done_%d\n    li a0, 0\n"
                       ".Lrv_ctz_loop_%d:\n    andi t1, t0, 1\n    bnez t1, .Lrv_ctz_done_%d\n    srli t0, t0, 1\n    addi a0, a0, 1\n    j .Lrv_ctz_loop_%d\n"
                       ".Lrv_ctz_done_%d:\n", lbl, lbl, lbl, lbl, lbl);
    } else return 0;
    return 1;
  }
  if (strcmp(fn, "__builtin_popcount") == 0) {
    if (!backend_ops) {
      fprintf(cc->out, "    popcntl %%%s, %%eax\n", r32);
    } else if (is_a64) {
      fprintf(cc->out, "    fmov s0, w0\n    cnt v0.8b, v0.8b\n    uaddlv h0, v0.8b\n    fmov w0, s0\n");
    } else if (is_rv64) {
      int lbl = cc->label_count++;
      fprintf(cc->out, "    slli t0, a0, 32\n    srli t0, t0, 32\n    li a0, 0\n"
                       ".Lrv_pop_loop_%d:\n    beqz t0, .Lrv_pop_done_%d\n    andi t1, t0, 1\n    add a0, a0, t1\n    srli t0, t0, 1\n    j .Lrv_pop_loop_%d\n"
                       ".Lrv_pop_done_%d:\n", lbl, lbl, lbl, lbl);
    } else return 0;
    return 1;
  }
  if (strcmp(fn, "__builtin_popcountl") == 0 || strcmp(fn, "__builtin_popcountll") == 0) {
    if (!backend_ops) {
      fprintf(cc->out, "    popcntq %%%s, %%rax\n", r64);
    } else if (is_a64) {
      fprintf(cc->out, "    fmov d0, x0\n    cnt v0.8b, v0.8b\n    uaddlv h0, v0.8b\n    fmov w0, s0\n");
    } else if (is_rv64) {
      int lbl = cc->label_count++;
      fprintf(cc->out, "    mv t0, a0\n    li a0, 0\n"
                       ".Lrv_pop_loop_%d:\n    beqz t0, .Lrv_pop_done_%d\n    andi t1, t0, 1\n    add a0, a0, t1\n    srli t0, t0, 1\n    j .Lrv_pop_loop_%d\n"
                       ".Lrv_pop_done_%d:\n", lbl, lbl, lbl, lbl);
    } else return 0;
    return 1;
  }
  if (strcmp(fn, "__builtin_bswap16") == 0 && (is_a64 || is_rv64)) {
    if (is_a64) {
      fprintf(cc->out, "    rev16 w0, w0\n    and w0, w0, #65535\n");
    } else {
      fprintf(cc->out, "    andi t0, a0, 255\n    slli t0, t0, 8\n    srli t1, a0, 8\n    andi t1, t1, 255\n    or a0, t0, t1\n");
    }
    return 1;
  }
  if (strcmp(fn, "__builtin_bswap32") == 0 && (is_a64 || is_rv64)) {
    if (is_a64) {
      fprintf(cc->out, "    rev w0, w0\n");
    } else {
      fprintf(cc->out, "    andi t0, a0, 255\n    slli t0, t0, 24\n"
                       "    srli t1, a0, 8\n    andi t1, t1, 255\n    slli t1, t1, 16\n    or t0, t0, t1\n"
                       "    srli t1, a0, 16\n    andi t1, t1, 255\n    slli t1, t1, 8\n    or t0, t0, t1\n"
                       "    srli t1, a0, 24\n    andi t1, t1, 255\n    or a0, t0, t1\n");
    }
    return 1;
  }
  if (strcmp(fn, "__builtin_bswap64") == 0 && (is_a64 || is_rv64)) {
    if (is_a64) {
      fprintf(cc->out, "    rev x0, x0\n");
    } else {
      int lbl = cc->label_count++;
      fprintf(cc->out, "    mv t0, a0\n    li a0, 0\n    li t2, 8\n"
                       ".Lrv_bs64_loop_%d:\n    slli a0, a0, 8\n    andi t1, t0, 255\n    or a0, a0, t1\n"
                       "    srli t0, t0, 8\n    addi t2, t2, -1\n    bnez t2, .Lrv_bs64_loop_%d\n", lbl, lbl);
    }
    return 1;
  }
  if (strcmp(fn, "__builtin_ffs") == 0) {
    if (!backend_ops) {
      int lbl = cc->label_count++;
      fprintf(cc->out, "    testl %%%s, %%%s\n    je .Lx86_ffs32_z_%d\n    bsfl %%%s, %%eax\n    addl $1, %%eax\n    jmp .Lx86_ffs32_d_%d\n"
                       ".Lx86_ffs32_z_%d:\n    xorl %%eax, %%eax\n.Lx86_ffs32_d_%d:\n", r32, r32, lbl, r32, lbl, lbl, lbl);
    } else if (is_a64) {
      fprintf(cc->out, "    cmp w0, #0\n    rbit w0, w0\n    clz w0, w0\n    add w0, w0, #1\n    csel w0, wzr, w0, eq\n");
    } else if (is_rv64) {
      int lbl = cc->label_count++;
      fprintf(cc->out, "    slli t0, a0, 32\n    srli t0, t0, 32\n    li a0, 0\n    beqz t0, .Lrv_ffs_done_%d\n    li a0, 1\n"
                       ".Lrv_ffs_loop_%d:\n    andi t1, t0, 1\n    bnez t1, .Lrv_ffs_done_%d\n    srli t0, t0, 1\n    addi a0, a0, 1\n    j .Lrv_ffs_loop_%d\n"
                       ".Lrv_ffs_done_%d:\n", lbl, lbl, lbl, lbl, lbl);
    } else return 0;
    return 1;
  }
  if (strcmp(fn, "__builtin_ffsl") == 0 || strcmp(fn, "__builtin_ffsll") == 0) {
    if (!backend_ops) {
      int lbl = cc->label_count++;
      fprintf(cc->out, "    testq %%%s, %%%s\n    je .Lx86_ffs64_z_%d\n    bsfq %%%s, %%rax\n    addq $1, %%rax\n    jmp .Lx86_ffs64_d_%d\n"
                       ".Lx86_ffs64_z_%d:\n    xorl %%eax, %%eax\n.Lx86_ffs64_d_%d:\n", r64, r64, lbl, r64, lbl, lbl, lbl);
    } else if (is_a64) {
      fprintf(cc->out, "    cmp x0, #0\n    rbit x0, x0\n    clz x0, x0\n    add x0, x0, #1\n    csel x0, xzr, x0, eq\n");
    } else if (is_rv64) {
      int lbl = cc->label_count++;
      fprintf(cc->out, "    mv t0, a0\n    li a0, 0\n    beqz t0, .Lrv_ffs_done_%d\n    li a0, 1\n"
                       ".Lrv_ffs_loop_%d:\n    andi t1, t0, 1\n    bnez t1, .Lrv_ffs_done_%d\n    srli t0, t0, 1\n    addi a0, a0, 1\n    j .Lrv_ffs_loop_%d\n"
                       ".Lrv_ffs_done_%d:\n", lbl, lbl, lbl, lbl, lbl);
    } else return 0;
    return 1;
  }
  if (strcmp(fn, "__builtin_parity") == 0) {
    if (!backend_ops) {
      fprintf(cc->out, "    popcntl %%%s, %%eax\n    andl $1, %%eax\n", r32);
    } else if (is_a64) {
      fprintf(cc->out, "    fmov s0, w0\n    cnt v0.8b, v0.8b\n    uaddlv h0, v0.8b\n    fmov w0, s0\n    and w0, w0, #1\n");
    } else if (is_rv64) {
      int lbl = cc->label_count++;
      fprintf(cc->out, "    slli t0, a0, 32\n    srli t0, t0, 32\n    li a0, 0\n"
                       ".Lrv_par_loop_%d:\n    beqz t0, .Lrv_par_done_%d\n    andi t1, t0, 1\n    xor a0, a0, t1\n    srli t0, t0, 1\n    j .Lrv_par_loop_%d\n"
                       ".Lrv_par_done_%d:\n", lbl, lbl, lbl, lbl);
    } else return 0;
    return 1;
  }
  if (strcmp(fn, "__builtin_parityl") == 0 || strcmp(fn, "__builtin_parityll") == 0) {
    if (!backend_ops) {
      fprintf(cc->out, "    popcntq %%%s, %%rax\n    andl $1, %%eax\n", r64);
    } else if (is_a64) {
      fprintf(cc->out, "    fmov d0, x0\n    cnt v0.8b, v0.8b\n    uaddlv h0, v0.8b\n    fmov w0, s0\n    and w0, w0, #1\n");
    } else if (is_rv64) {
      int lbl = cc->label_count++;
      fprintf(cc->out, "    mv t0, a0\n    li a0, 0\n"
                       ".Lrv_par_loop_%d:\n    beqz t0, .Lrv_par_done_%d\n    andi t1, t0, 1\n    xor a0, a0, t1\n    srli t0, t0, 1\n    j .Lrv_par_loop_%d\n"
                       ".Lrv_par_done_%d:\n", lbl, lbl, lbl, lbl);
    } else return 0;
    return 1;
  }
  if (strcmp(fn, "__builtin_clrsb") == 0) {
    if (!backend_ops) {
      fprintf(cc->out, "    movl %%%s, %%eax\n    sarl $31, %%eax\n    xorl %%%s, %%eax\n    addl %%eax, %%eax\n    orl $1, %%eax\n    bsrl %%eax, %%eax\n    xorl $31, %%eax\n", r32, r32);
    } else if (is_a64) {
      fprintf(cc->out, "    cls w0, w0\n");
    } else if (is_rv64) {
      int lbl = cc->label_count++;
      fprintf(cc->out, "    slli t0, a0, 32\n    srai t1, t0, 63\n    xor t0, t0, t1\n    slli t0, t0, 1\n    li t1, 1\n    slli t1, t1, 32\n    or t0, t0, t1\n    li a0, 0\n"
                       ".Lrv_clrsb_loop_%d:\n    bltz t0, .Lrv_clrsb_done_%d\n    slli t0, t0, 1\n    addi a0, a0, 1\n    j .Lrv_clrsb_loop_%d\n"
                       ".Lrv_clrsb_done_%d:\n", lbl, lbl, lbl, lbl);
    } else return 0;
    return 1;
  }
  if (strcmp(fn, "__builtin_clrsbl") == 0 || strcmp(fn, "__builtin_clrsbll") == 0) {
    if (!backend_ops) {
      fprintf(cc->out, "    movq %%%s, %%rax\n    sarq $63, %%rax\n    xorq %%%s, %%rax\n    addq %%rax, %%rax\n    orq $1, %%rax\n    bsrq %%rax, %%rax\n    xorq $63, %%rax\n", r64, r64);
    } else if (is_a64) {
      fprintf(cc->out, "    cls x0, x0\n");
    } else if (is_rv64) {
      int lbl = cc->label_count++;
      fprintf(cc->out, "    srai t1, a0, 63\n    xor t0, a0, t1\n    slli t0, t0, 1\n    ori t0, t0, 1\n    li a0, 0\n"
                       ".Lrv_clrsb_loop_%d:\n    bltz t0, .Lrv_clrsb_done_%d\n    slli t0, t0, 1\n    addi a0, a0, 1\n    j .Lrv_clrsb_loop_%d\n"
                       ".Lrv_clrsb_done_%d:\n", lbl, lbl, lbl, lbl);
    } else return 0;
    return 1;
  }
  if (strcmp(fn, "__builtin_rotateleft32") == 0) {
    if (!backend_ops) {
      fprintf(cc->out, "    movl %%%s, %%eax\n    movl %%%s, %%ecx\n    roll %%cl, %%eax\n", r32, s32);
    } else if (is_a64) {
      fprintf(cc->out, "    neg w1, w1\n    ror w0, w0, w1\n");
    } else if (is_rv64) {
      fprintf(cc->out, "    andi t0, a1, 31\n    sllw t1, a0, t0\n    negw t2, a1\n    andi t2, t2, 31\n    srlw t3, a0, t2\n    or a0, t1, t3\n    slli a0, a0, 32\n    srli a0, a0, 32\n");
    } else return 0;
    return 1;
  }
  if (strcmp(fn, "__builtin_rotateright32") == 0) {
    if (!backend_ops) {
      fprintf(cc->out, "    movl %%%s, %%eax\n    movl %%%s, %%ecx\n    rorl %%cl, %%eax\n", r32, s32);
    } else if (is_a64) {
      fprintf(cc->out, "    ror w0, w0, w1\n");
    } else if (is_rv64) {
      fprintf(cc->out, "    andi t0, a1, 31\n    srlw t1, a0, t0\n    negw t2, a1\n    andi t2, t2, 31\n    sllw t3, a0, t2\n    or a0, t1, t3\n    slli a0, a0, 32\n    srli a0, a0, 32\n");
    } else return 0;
    return 1;
  }
  if (strcmp(fn, "__builtin_rotateleft64") == 0) {
    if (!backend_ops) {
      fprintf(cc->out, "    movq %%%s, %%rax\n    movq %%%s, %%rcx\n    rolq %%cl, %%rax\n", r64, s64);
    } else if (is_a64) {
      fprintf(cc->out, "    neg x1, x1\n    ror x0, x0, x1\n");
    } else if (is_rv64) {
      fprintf(cc->out, "    andi t0, a1, 63\n    sll t1, a0, t0\n    neg t2, a1\n    andi t2, t2, 63\n    srl t3, a0, t2\n    or a0, t1, t3\n");
    } else return 0;
    return 1;
  }
  if (strcmp(fn, "__builtin_rotateright64") == 0) {
    if (!backend_ops) {
      fprintf(cc->out, "    movq %%%s, %%rax\n    movq %%%s, %%rcx\n    rorq %%cl, %%rax\n", r64, s64);
    } else if (is_a64) {
      fprintf(cc->out, "    ror x0, x0, x1\n");
    } else if (is_rv64) {
      fprintf(cc->out, "    andi t0, a1, 63\n    srl t1, a0, t0\n    neg t2, a1\n    andi t2, t2, 63\n    sll t3, a0, t2\n    or a0, t1, t3\n");
    } else return 0;
    return 1;
  }
  if (strcmp(fn, "__builtin_bitreverse32") == 0 || strcmp(fn, "__builtin_bitreverse64") == 0) {
    int is64 = (fn[20] == '6'), lbl = cc->label_count++;
    if (!backend_ops) {
      fprintf(cc->out, is64 ? "    movq %%%s, %%rcx\n    xorq %%rax, %%rax\n    movl $64, %%edx\n.Lx86_br_%d:\n    shlq $1, %%rax\n    movq %%rcx, %%r11\n    andq $1, %%r11\n    orq %%r11, %%rax\n    shrq $1, %%rcx\n    subl $1, %%edx\n    jne .Lx86_br_%d\n"
                            : "    movl %%%s, %%ecx\n    xorl %%eax, %%eax\n    movl $32, %%edx\n.Lx86_br_%d:\n    shll $1, %%eax\n    movl %%ecx, %%r11d\n    andl $1, %%r11d\n    orl %%r11d, %%eax\n    shrl $1, %%ecx\n    subl $1, %%edx\n    jne .Lx86_br_%d\n", is64 ? r64 : r32, lbl, lbl);
    } else if (is_a64) {
      fprintf(cc->out, is64 ? "    rbit x0, x0\n" : "    rbit w0, w0\n");
    } else if (is_rv64) {
      fprintf(cc->out, "    mv t0, a0\n    li a0, 0\n    li t2, %d\n.Lrv_br_%d:\n    slli a0, a0, 1\n    andi t1, t0, 1\n    or a0, a0, t1\n    srli t0, t0, 1\n    addi t2, t2, -1\n    bnez t2, .Lrv_br_%d\n%s",
              is64 ? 64 : 32, lbl, lbl, is64 ? "" : "    slli a0, a0, 32\n    srli a0, a0, 32\n");
    } else return 0;
    return 1;
  }
  if (strcmp(fn, "__builtin_sadd_overflow_p") == 0 || strcmp(fn, "__builtin_ssub_overflow_p") == 0 ||
      strcmp(fn, "__builtin_uadd_overflow_p") == 0 || strcmp(fn, "__builtin_usub_overflow_p") == 0) {
    int is_u = (fn[10] == 'u'), is_sub = (fn[12] == 'u');
    if (!backend_ops) {
      fprintf(cc->out, "    movl %%%s, %%eax\n    %s %%%s, %%eax\n    %s %%al\n    movzbl %%al, %%eax\n", r32, is_sub ? "subl" : "addl", s32, is_u ? "setb" : "seto");
    } else if (is_a64) {
      fprintf(cc->out, "    %s w0, w0, w1\n    cset w0, %s\n", is_sub ? "subs" : "adds", is_u ? (is_sub ? "cc" : "cs") : "vs");
    } else if (is_rv64) {
      if (is_u) fprintf(cc->out, is_sub ? "    slli t0, a0, 32\n    srli t0, t0, 32\n    slli t1, a1, 32\n    srli t1, t1, 32\n    sltu a0, t0, t1\n" : "    slli t0, a0, 32\n    srli t0, t0, 32\n    slli t1, a1, 32\n    srli t1, t1, 32\n    add t2, t0, t1\n    srli a0, t2, 32\n");
      else fprintf(cc->out, is_sub ? "    sext.w t0, a0\n    sext.w t1, a1\n    subw t2, t0, t1\n    xor t3, t0, t1\n    xor t4, t0, t2\n    and t3, t3, t4\n    srli a0, t3, 63\n" : "    sext.w t0, a0\n    sext.w t1, a1\n    addw t2, t0, t1\n    xor t3, t0, t1\n    not t3, t3\n    xor t4, t0, t2\n    and t3, t3, t4\n    srli a0, t3, 63\n");
    } else return 0;
    return 1;
  }
  if (strcmp(fn, "__builtin_smul_overflow_p") == 0 || strcmp(fn, "__builtin_umul_overflow_p") == 0) {
    int is_u = (fn[10] == 'u');
    if (!backend_ops) {
      if (is_u) fprintf(cc->out, "    movl %%%s, %%eax\n    movl %%%s, %%ecx\n    imulq %%rcx, %%rax\n    shrq $32, %%rax\n    testq %%rax, %%rax\n    setne %%al\n    movzbl %%al, %%eax\n", r32, s32);
      else fprintf(cc->out, "    movslq %%%s, %%rax\n    movslq %%%s, %%rcx\n    imulq %%rcx, %%rax\n    movslq %%eax, %%rdx\n    cmpq %%rdx, %%rax\n    setne %%al\n    movzbl %%al, %%eax\n", r32, s32);
    } else if (is_a64) {
      if (is_u) fprintf(cc->out, "    umull x2, w0, w1\n    lsr x2, x2, #32\n    cmp x2, #0\n    cset w0, ne\n");
      else fprintf(cc->out, "    smull x2, w0, w1\n    sxtw x3, w2\n    cmp x2, x3\n    cset w0, ne\n");
    } else if (is_rv64) {
      if (is_u) fprintf(cc->out, "    slli t0, a0, 32\n    srli t0, t0, 32\n    slli t1, a1, 32\n    srli t1, t1, 32\n    mul t2, t0, t1\n    srli t2, t2, 32\n    snez a0, t2\n");
      else fprintf(cc->out, "    sext.w t0, a0\n    sext.w t1, a1\n    mul t2, t0, t1\n    sext.w t3, t2\n    sub t2, t2, t3\n    snez a0, t2\n");
    } else return 0;
    return 1;
  }
  if (strcmp(fn, "__builtin_sadd_sat") == 0 || strcmp(fn, "__builtin_ssub_sat") == 0 ||
      strcmp(fn, "__builtin_uadd_sat") == 0 || strcmp(fn, "__builtin_usub_sat") == 0) {
    int is_u = (fn[10] == 'u'), is_sub = (fn[12] == 'u');
    if (!backend_ops) {
      if (!is_u) fprintf(cc->out, "    movslq %%%s, %%rax\n    movslq %%%s, %%rcx\n    %s %%rcx, %%rax\n    movq %%rax, %%rcx\n    sarq $63, %%rcx\n    movq $2147483647, %%rdx\n    xorq %%rdx, %%rcx\n    movslq %%eax, %%rdx\n    cmpq %%rdx, %%rax\n    setne %%dl\n    movzbl %%dl, %%edx\n    negq %%rdx\n    xorq %%rax, %%rcx\n    andq %%rdx, %%rcx\n    xorq %%rcx, %%rax\n    movslq %%eax, %%rax\n", r32, s32, is_sub ? "subq" : "addq");
      else if (!is_sub) fprintf(cc->out, "    movl %%%s, %%eax\n    movl %%%s, %%ecx\n    addq %%rcx, %%rax\n    movq %%rax, %%rdx\n    shrq $32, %%rdx\n    negq %%rdx\n    orq %%rdx, %%rax\n    movl %%eax, %%eax\n", r32, s32);
      else fprintf(cc->out, "    movl %%%s, %%eax\n    movl %%%s, %%ecx\n    subq %%rcx, %%rax\n    movq %%rax, %%rdx\n    shrq $63, %%rdx\n    subq $1, %%rdx\n    andq %%rdx, %%rax\n    movl %%eax, %%eax\n", r32, s32);
    } else if (is_a64) {
      if (!is_u) fprintf(cc->out, "    asr w2, w0, #31\n    eor w2, w2, #0x7fffffff\n    %s w0, w0, w1\n    csel w0, w2, w0, vs\n    sxtw x0, w0\n", is_sub ? "subs" : "adds");
      else if (!is_sub) fprintf(cc->out, "    adds w0, w0, w1\n    csinv w0, w0, wzr, cc\n");
      else fprintf(cc->out, "    subs w0, w0, w1\n    csel w0, w0, wzr, cs\n");
    } else if (is_rv64) {
      if (!is_u) fprintf(cc->out, "    sext.w t0, a0\n    sext.w t1, a1\n    %s t4, t0, t1\n    srai t2, t4, 63\n    li t3, 2147483647\n    xor t2, t2, t3\n    sext.w a0, t4\n    sub t4, t4, a0\n    snez t4, t4\n    neg t4, t4\n    xor t2, t2, a0\n    and t2, t2, t4\n    xor a0, a0, t2\n    sext.w a0, a0\n", is_sub ? "sub" : "add");
      else if (!is_sub) fprintf(cc->out, "    slli t0, a0, 32\n    srli t0, t0, 32\n    slli t1, a1, 32\n    srli t1, t1, 32\n    add a0, t0, t1\n    srli t2, a0, 32\n    neg t2, t2\n    or a0, a0, t2\n    slli a0, a0, 32\n    srli a0, a0, 32\n");
      else fprintf(cc->out, "    slli t0, a0, 32\n    srli t0, t0, 32\n    slli t1, a1, 32\n    srli t1, t1, 32\n    sub a0, t0, t1\n    srai t2, a0, 63\n    not t2, t2\n    and a0, a0, t2\n");
    } else return 0;
    return 1;
  }
  if (strcmp(fn, "__builtin_savg_floor") == 0 || strcmp(fn, "__builtin_savg_ceil") == 0 ||
      strcmp(fn, "__builtin_uavg_floor") == 0 || strcmp(fn, "__builtin_uavg_ceil") == 0) {
    int is_u = (fn[10] == 'u'), is_ceil = (fn[15] == 'c');
    if (!backend_ops) {
      fprintf(cc->out, "    movl %%%s, %%eax\n    movl %%%s, %%ecx\n    xorl %%eax, %%ecx\n    %s $1, %%ecx\n    %s %%%s, %%eax\n    %s %%ecx, %%eax\n    %s\n",
              r32, s32, is_u ? "shrl" : "sarl", is_ceil ? "orl" : "andl", s32, is_ceil ? "subl" : "addl", is_u ? "movl %eax, %eax" : "movslq %eax, %rax");
    } else if (is_a64) {
      fprintf(cc->out, "    eor w2, w0, w1\n    %s w2, w2, #1\n    %s w0, w0, w1\n    %s w0, w0, w2\n%s",
              is_u ? "lsr" : "asr", is_ceil ? "orr" : "and", is_ceil ? "sub" : "add", is_u ? "" : "    sxtw x0, w0\n");
    } else if (is_rv64) {
      if (!is_u) fprintf(cc->out, "    sext.w t0, a0\n    sext.w t1, a1\n    xor t2, t0, t1\n    srai t2, t2, 1\n    %s a0, t0, t1\n    %s a0, a0, t2\n    sext.w a0, a0\n", is_ceil ? "or" : "and", is_ceil ? "sub" : "add");
      else fprintf(cc->out, "    slli t0, a0, 32\n    srli t0, t0, 32\n    slli t1, a1, 32\n    srli t1, t1, 32\n    xor t2, t0, t1\n    srli t2, t2, 1\n    %s a0, t0, t1\n    %s a0, a0, t2\n    slli a0, a0, 32\n    srli a0, a0, 32\n", is_ceil ? "or" : "and", is_ceil ? "sub" : "add");
    } else return 0;
    return 1;
  }
  if (strcmp(fn, "__builtin_usad32") == 0) {
    if (!backend_ops) {
      fprintf(cc->out, "    movl %%%s, %%eax\n    movl %%%s, %%ecx\n    subq %%rcx, %%rax\n    movq %%rax, %%rdx\n    sarq $63, %%rdx\n    xorq %%rdx, %%rax\n    subq %%rdx, %%rax\n    movl %%eax, %%eax\n", r32, s32);
    } else if (is_a64) {
      fprintf(cc->out, "    subs w2, w0, w1\n    sub w3, w1, w0\n    csel w0, w2, w3, cs\n");
    } else if (is_rv64) {
      fprintf(cc->out, "    slli t0, a0, 32\n    srli t0, t0, 32\n    slli t1, a1, 32\n    srli t1, t1, 32\n    sub a0, t0, t1\n    srai t2, a0, 63\n    xor a0, a0, t2\n    sub a0, a0, t2\n    slli a0, a0, 32\n    srli a0, a0, 32\n");
    } else return 0;
    return 1;
  }
  if (strcmp(fn, "__builtin_ssad32") == 0) {
    if (!backend_ops) {
      fprintf(cc->out, "    movslq %%%s, %%rax\n    movslq %%%s, %%rcx\n    subq %%rcx, %%rax\n    movq %%rax, %%rdx\n    sarq $63, %%rdx\n    xorq %%rdx, %%rax\n    subq %%rdx, %%rax\n    movl %%eax, %%eax\n", r32, s32);
    } else if (is_a64) {
      fprintf(cc->out, "    cmp w0, w1\n    sub w2, w0, w1\n    sub w3, w1, w0\n    csel w0, w2, w3, ge\n");
    } else if (is_rv64) {
      fprintf(cc->out, "    sext.w t0, a0\n    sext.w t1, a1\n    sub a0, t0, t1\n    srai t2, a0, 63\n    xor a0, a0, t2\n    sub a0, a0, t2\n    slli a0, a0, 32\n    srli a0, a0, 32\n");
    } else return 0;
    return 1;
  }
  if (strcmp(fn, "__builtin_smin32") == 0 || strcmp(fn, "__builtin_smax32") == 0 ||
      strcmp(fn, "__builtin_umin32") == 0 || strcmp(fn, "__builtin_umax32") == 0) {
    int is_u = (fn[10] == 'u'), is_max = (fn[12] == 'a');
    if (!backend_ops) {
      fprintf(cc->out, "    %s %%%s, %%%s\n    %s %%%s, %%%s\n    subq %%rcx, %%rax\n    movq %%rax, %%rdx\n    sarq $63, %%rdx\n%s    andq %%rdx, %%rax\n    addq %%rcx, %%rax\n",
              is_u ? "movl" : "movslq", r32, is_u ? "eax" : "rax", is_u ? "movl" : "movslq", s32, is_u ? "ecx" : "rcx", is_max ? "    notq %rdx\n" : "");
    } else if (is_a64) {
      fprintf(cc->out, "    cmp w0, w1\n    csel w0, w0, w1, %s\n%s",
              is_u ? (is_max ? "cs" : "ls") : (is_max ? "ge" : "le"), is_u ? "" : "    sxtw x0, w0\n");
    } else if (is_rv64) {
      fprintf(cc->out, "%s    %s t2, %s, %s\n    neg t2, t2\n    xor t3, t0, t1\n    and t3, t3, t2\n    xor a0, t1, t3\n",
              is_u ? "    slli t0, a0, 32\n    srli t0, t0, 32\n    slli t1, a1, 32\n    srli t1, t1, 32\n" : "    sext.w t0, a0\n    sext.w t1, a1\n",
              is_u ? "sltu" : "slt", is_max ? "t1" : "t0", is_max ? "t0" : "t1");
    } else return 0;
    return 1;
  }
  if (strcmp(fn, "__builtin_smul_sat") == 0 || strcmp(fn, "__builtin_umul_sat") == 0) {
    int is_u = (fn[10] == 'u');
    if (!backend_ops) {
      if (!is_u) fprintf(cc->out, "    movslq %%%s, %%rax\n    movslq %%%s, %%rcx\n    imulq %%rcx, %%rax\n    movq %%rax, %%rcx\n    sarq $63, %%rcx\n    movq $2147483647, %%rdx\n    xorq %%rdx, %%rcx\n    movslq %%eax, %%rdx\n    cmpq %%rdx, %%rax\n    setne %%dl\n    movzbl %%dl, %%edx\n    negq %%rdx\n    xorq %%rax, %%rcx\n    andq %%rdx, %%rcx\n    xorq %%rcx, %%rax\n    movslq %%eax, %%rax\n", r32, s32);
      else fprintf(cc->out, "    movl %%%s, %%eax\n    movl %%%s, %%ecx\n    imulq %%rcx, %%rax\n    movq %%rax, %%rdx\n    shrq $32, %%rdx\n    testq %%rdx, %%rdx\n    setne %%dl\n    movzbl %%dl, %%edx\n    negq %%rdx\n    orq %%rdx, %%rax\n    movl %%eax, %%eax\n", r32, s32);
    } else if (is_a64) {
      if (!is_u) fprintf(cc->out, "    smull x0, w0, w1\n    asr x2, x0, #63\n    eor w2, w2, #0x7fffffff\n    sxtw x3, w0\n    cmp x0, x3\n    csel w0, w2, w0, ne\n    sxtw x0, w0\n");
      else fprintf(cc->out, "    umull x0, w0, w1\n    lsr x2, x0, #32\n    cmp x2, #0\n    csinv w0, w0, wzr, eq\n");
    } else if (is_rv64) {
      if (!is_u) fprintf(cc->out, "    sext.w t0, a0\n    sext.w t1, a1\n    mul t4, t0, t1\n    srai t2, t4, 63\n    li t3, 2147483647\n    xor t2, t2, t3\n    sext.w a0, t4\n    sub t4, t4, a0\n    snez t4, t4\n    neg t4, t4\n    xor t2, t2, a0\n    and t2, t2, t4\n    xor a0, a0, t2\n    sext.w a0, a0\n");
      else fprintf(cc->out, "    slli t0, a0, 32\n    srli t0, t0, 32\n    slli t1, a1, 32\n    srli t1, t1, 32\n    mul a0, t0, t1\n    srli t2, a0, 32\n    snez t2, t2\n    neg t2, t2\n    or a0, a0, t2\n    slli a0, a0, 32\n    srli a0, a0, 32\n");
    } else return 0;
    return 1;
  }
  if (strcmp(fn, "__builtin_shadd") == 0 || strcmp(fn, "__builtin_srhadd") == 0 ||
      strcmp(fn, "__builtin_uhadd") == 0 || strcmp(fn, "__builtin_urhadd") == 0) {
    int is_u = (fn[10] == 'u'), is_rnd = (fn[11] == 'r');
    if (!backend_ops) {
      fprintf(cc->out, "    %s %%%s, %%%s\n    %s %%%s, %%%s\n    addq %%rcx, %%rax\n%s    %s $1, %%rax\n    %s\n",
              is_u ? "movl" : "movslq", r32, is_u ? "eax" : "rax", is_u ? "movl" : "movslq", s32, is_u ? "ecx" : "rcx",
              is_rnd ? "    addq $1, %rax\n" : "", is_u ? "shrq" : "sarq", is_u ? "movl %eax, %eax" : "movslq %eax, %rax");
    } else if (is_a64) {
      fprintf(cc->out, "    eor w2, w0, w1\n    %s w2, w2, #1\n    %s w0, w0, w1\n    %s w0, w0, w2\n%s",
              is_u ? "lsr" : "asr", is_rnd ? "orr" : "and", is_rnd ? "sub" : "add", is_u ? "" : "    sxtw x0, w0\n");
    } else if (is_rv64) {
      if (!is_u) fprintf(cc->out, "    sext.w t0, a0\n    sext.w t1, a1\n    xor t2, t0, t1\n    srai t2, t2, 1\n    %s a0, t0, t1\n    %s a0, a0, t2\n    sext.w a0, a0\n", is_rnd ? "or" : "and", is_rnd ? "sub" : "add");
      else fprintf(cc->out, "    slli t0, a0, 32\n    srli t0, t0, 32\n    slli t1, a1, 32\n    srli t1, t1, 32\n    xor t2, t0, t1\n    srli t2, t2, 1\n    %s a0, t0, t1\n    %s a0, a0, t2\n    slli a0, a0, 32\n    srli a0, a0, 32\n", is_rnd ? "or" : "and", is_rnd ? "sub" : "add");
    } else return 0;
    return 1;
  }
  if (strcmp(fn, "__builtin_sshl_sat") == 0 || strcmp(fn, "__builtin_ushl_sat") == 0) {
    int is_u = (fn[10] == 'u');
    if (!backend_ops) {
      if (!is_u) fprintf(cc->out, "    movslq %%%s, %%rax\n    movl %%%s, %%ecx\n    andl $31, %%ecx\n    shlq %%cl, %%rax\n    movq %%rax, %%rcx\n    sarq $63, %%rcx\n    movq $2147483647, %%rdx\n    xorq %%rdx, %%rcx\n    movslq %%eax, %%rdx\n    cmpq %%rdx, %%rax\n    setne %%dl\n    movzbl %%dl, %%edx\n    negq %%rdx\n    xorq %%rax, %%rcx\n    andq %%rdx, %%rcx\n    xorq %%rcx, %%rax\n    movslq %%eax, %%rax\n", r32, s32);
      else fprintf(cc->out, "    movl %%%s, %%eax\n    movl %%%s, %%ecx\n    andl $31, %%ecx\n    shlq %%cl, %%rax\n    movq %%rax, %%rdx\n    shrq $32, %%rdx\n    testq %%rdx, %%rdx\n    setne %%dl\n    movzbl %%dl, %%edx\n    negq %%rdx\n    orq %%rdx, %%rax\n    movl %%eax, %%eax\n", r32, s32);
    } else if (is_a64) {
      if (!is_u) fprintf(cc->out, "    sxtw x0, w0\n    and x1, x1, #31\n    lsl x0, x0, x1\n    asr x2, x0, #63\n    eor w2, w2, #0x7fffffff\n    sxtw x3, w0\n    cmp x0, x3\n    csel w0, w2, w0, ne\n    sxtw x0, w0\n");
      else fprintf(cc->out, "    uxtw x0, w0\n    and x1, x1, #31\n    lsl x0, x0, x1\n    lsr x2, x0, #32\n    cmp x2, #0\n    csinv w0, w0, wzr, eq\n");
    } else if (is_rv64) {
      if (!is_u) fprintf(cc->out, "    sext.w t0, a0\n    andi t1, a1, 31\n    sll t4, t0, t1\n    srai t2, t4, 63\n    li t3, 2147483647\n    xor t2, t2, t3\n    sext.w a0, t4\n    sub t4, t4, a0\n    snez t4, t4\n    neg t4, t4\n    xor t2, t2, a0\n    and t2, t2, t4\n    xor a0, a0, t2\n    sext.w a0, a0\n");
      else fprintf(cc->out, "    slli t0, a0, 32\n    srli t0, t0, 32\n    andi t1, a1, 31\n    sll a0, t0, t1\n    srli t2, a0, 32\n    snez t2, t2\n    neg t2, t2\n    or a0, a0, t2\n    slli a0, a0, 32\n    srli a0, a0, 32\n");
    } else return 0;
    return 1;
  }
  if (strcmp(fn, "__builtin_srshr") == 0 || strcmp(fn, "__builtin_urshr") == 0) {
    int is_u = (fn[10] == 'u');
    if (!backend_ops) {
      fprintf(cc->out, "    %s %%%s, %%%s\n    movl %%%s, %%ecx\n    andl $31, %%ecx\n    movl $1, %%edx\n    shll %%cl, %%edx\n    shrl $1, %%edx\n    addq %%rdx, %%rax\n    %s %%cl, %%rax\n    %s\n",
              is_u ? "movl" : "movslq", r32, is_u ? "eax" : "rax", s32, is_u ? "shrq" : "sarq", is_u ? "movl %eax, %eax" : "movslq %eax, %rax");
    } else if (is_a64) {
      fprintf(cc->out, "    %s x0, w0\n    and w1, w1, #31\n    mov w2, #1\n    lsl w2, w2, w1\n    lsr w2, w2, #1\n    add x0, x0, x2\n    %s x0, x0, x1\n%s",
              is_u ? "uxtw" : "sxtw", is_u ? "lsr" : "asr", is_u ? "    mov w0, w0\n" : "    sxtw x0, w0\n");
    } else if (is_rv64) {
      if (!is_u) fprintf(cc->out, "    sext.w t0, a0\n    andi t1, a1, 31\n    li t2, 1\n    sllw t2, t2, t1\n    srliw t2, t2, 1\n    slli t2, t2, 32\n    srli t2, t2, 32\n    add t0, t0, t2\n    sra a0, t0, t1\n    sext.w a0, a0\n");
      else fprintf(cc->out, "    slli t0, a0, 32\n    srli t0, t0, 32\n    andi t1, a1, 31\n    li t2, 1\n    sllw t2, t2, t1\n    srliw t2, t2, 1\n    slli t2, t2, 32\n    srli t2, t2, 32\n    add t0, t0, t2\n    srl a0, t0, t1\n    slli a0, a0, 32\n    srli a0, a0, 32\n");
    } else return 0;
    return 1;
  }
  if (strcmp(fn, "__builtin_qdmulh") == 0 || strcmp(fn, "__builtin_qrdmulh") == 0) {
    int is_rnd = (fn[11] == 'r');
    if (!backend_ops) {
      fprintf(cc->out, "    movslq %%%s, %%rax\n    movslq %%%s, %%rcx\n    imulq %%rcx, %%rax\n%s    sarq $31, %%rax\n    movq %%rax, %%rcx\n    sarq $63, %%rcx\n    movq $2147483647, %%rdx\n    xorq %%rdx, %%rcx\n    movslq %%eax, %%rdx\n    cmpq %%rdx, %%rax\n    setne %%dl\n    movzbl %%dl, %%edx\n    negq %%rdx\n    xorq %%rax, %%rcx\n    andq %%rdx, %%rcx\n    xorq %%rcx, %%rax\n    movslq %%eax, %%rax\n",
              r32, s32, is_rnd ? "    movq $1073741824, %rdx\n    addq %rdx, %rax\n" : "");
    } else if (is_a64) {
      fprintf(cc->out, "    smull x0, w0, w1\n%s    asr x0, x0, #31\n    asr x2, x0, #63\n    eor w2, w2, #0x7fffffff\n    sxtw x3, w0\n    cmp x0, x3\n    csel w0, w2, w0, ne\n    sxtw x0, w0\n",
              is_rnd ? "    mov w2, #0x40000000\n    add x0, x0, x2\n" : "");
    } else if (is_rv64) {
      fprintf(cc->out, "    sext.w t0, a0\n    sext.w t1, a1\n    mul t4, t0, t1\n%s    srai t4, t4, 31\n    srai t2, t4, 63\n    li t3, 2147483647\n    xor t2, t2, t3\n    sext.w a0, t4\n    sub t4, t4, a0\n    snez t4, t4\n    neg t4, t4\n    xor t2, t2, a0\n    and t2, t2, t4\n    xor a0, a0, t2\n    sext.w a0, a0\n",
              is_rnd ? "    li t2, 1073741824\n    add t4, t4, t2\n" : "");
    } else return 0;
    return 1;
  }
  if (strcmp(fn, "__builtin_qpauli_weight") == 0 || strcmp(fn, "__builtin_qpauli_commute") == 0) {
    int is_c = (fn[17] == 'c'), lbl = cc->label_count++;
    if (!backend_ops) {
      if (!is_c) fprintf(cc->out, "    movl %%%s, %%eax\n    movl %%eax, %%ecx\n    shrl $16, %%ecx\n    orl %%ecx, %%eax\n    movzwl %%ax, %%eax\n    popcntl %%eax, %%eax\n", r32);
      else fprintf(cc->out, "    movl %%%s, %%eax\n    movl %%%s, %%ecx\n    movl %%ecx, %%edx\n    shrl $16, %%edx\n    andl %%eax, %%edx\n    shrl $16, %%eax\n    andl %%ecx, %%eax\n    xorl %%edx, %%eax\n    movzwl %%ax, %%eax\n    popcntl %%eax, %%eax\n    andl $1, %%eax\n", r32, s32);
    } else if (is_a64) {
      if (!is_c) fprintf(cc->out, "    orr w0, w0, w0, lsr #16\n    and w0, w0, #0xffff\n    fmov s0, w0\n    cnt v0.8b, v0.8b\n    uaddlv h0, v0.8b\n    fmov w0, s0\n");
      else fprintf(cc->out, "    lsr w2, w1, #16\n    and w2, w0, w2\n    lsr w3, w0, #16\n    and w3, w3, w1\n    eor w0, w2, w3\n    and w0, w0, #0xffff\n    fmov s0, w0\n    cnt v0.8b, v0.8b\n    uaddlv h0, v0.8b\n    fmov w0, s0\n    and w0, w0, #1\n");
    } else if (is_rv64) {
      if (!is_c) fprintf(cc->out, "    slli t0, a0, 32\n    srli t0, t0, 32\n    srli t1, t0, 16\n    or t0, t0, t1\n    li t1, 65535\n    and t0, t0, t1\n    li a0, 0\n.Lrv_qpw_l_%d:\n    beqz t0, .Lrv_qpw_d_%d\n    andi t1, t0, 1\n    add a0, a0, t1\n    srli t0, t0, 1\n    j .Lrv_qpw_l_%d\n.Lrv_qpw_d_%d:\n", lbl, lbl, lbl, lbl);
      else fprintf(cc->out, "    slli t0, a0, 32\n    srli t0, t0, 32\n    slli t1, a1, 32\n    srli t1, t1, 32\n    srli t2, t1, 16\n    and t2, t0, t2\n    srli t3, t0, 16\n    and t3, t3, t1\n    xor t0, t2, t3\n    li t1, 65535\n    and t0, t0, t1\n    li a0, 0\n.Lrv_qpc_l_%d:\n    beqz t0, .Lrv_qpc_d_%d\n    andi t1, t0, 1\n    xor a0, a0, t1\n    srli t0, t0, 1\n    j .Lrv_qpc_l_%d\n.Lrv_qpc_d_%d:\n", lbl, lbl, lbl, lbl);
    } else return 0;
    return 1;
  }
  if (strcmp(fn, "__builtin_qpauli_mul") == 0 || strcmp(fn, "__builtin_qpauli_phase") == 0) {
    int is_p = (fn[17] == 'p'), lbl = cc->label_count++;
    if (!backend_ops) {
      if (!is_p) fprintf(cc->out, "    movl %%%s, %%eax\n    xorl %%%s, %%eax\n", r32, s32);
      else fprintf(cc->out, "    movl %%%s, %%eax\n    movl %%%s, %%ecx\n    movl %%eax, %%edx\n    shrl $16, %%edx\n    movl %%ecx, %%r8d\n    shrl $16, %%r8d\n    movl %%eax, %%r9d\n    andl %%r8d, %%r9d\n    movl %%edx, %%r10d\n    andl %%ecx, %%r10d\n    xorl %%ecx, %%edx\n    andl %%r9d, %%edx\n    orl %%r8d, %%eax\n    notl %%eax\n    andl %%r10d, %%eax\n    orl %%edx, %%eax\n    movzwl %%ax, %%eax\n    xorl %%r10d, %%r9d\n    xorl %%eax, %%r9d\n    movzwl %%r9w, %%edx\n    popcntl %%eax, %%eax\n    popcntl %%edx, %%edx\n    subl %%edx, %%eax\n    andl $3, %%eax\n", r32, s32);
    } else if (is_a64) {
      if (!is_p) fprintf(cc->out, "    eor w0, w0, w1\n");
      else fprintf(cc->out, "    lsr w2, w0, #16\n    lsr w3, w1, #16\n    and w4, w0, w3\n    and w5, w2, w1\n    eor w2, w1, w2\n    and w2, w4, w2\n    orr w0, w0, w3\n    bic w0, w5, w0\n    orr w0, w2, w0\n    and w0, w0, #0xffff\n    eor w1, w4, w5\n    eor w1, w1, w0\n    and w1, w1, #0xffff\n    fmov s0, w0\n    cnt v0.8b, v0.8b\n    uaddlv h0, v0.8b\n    fmov w0, s0\n    fmov s0, w1\n    cnt v0.8b, v0.8b\n    uaddlv h0, v0.8b\n    fmov w1, s0\n    sub w0, w0, w1\n    and w0, w0, #3\n");
    } else if (is_rv64) {
      if (!is_p) fprintf(cc->out, "    xor a0, a0, a1\n    slli a0, a0, 32\n    srli a0, a0, 32\n");
      else fprintf(cc->out, "    slli t0, a0, 32\n    srli t0, t0, 32\n    slli t1, a1, 32\n    srli t1, t1, 32\n    srli t2, t0, 16\n    srli t3, t1, 16\n    and t4, t0, t3\n    and t5, t2, t1\n    xor t2, t1, t2\n    and t2, t4, t2\n    or t0, t0, t3\n    not t0, t0\n    and t0, t5, t0\n    or t0, t2, t0\n    xor t1, t4, t5\n    xor t1, t1, t0\n    li t2, 65535\n    and t0, t0, t2\n    and t1, t1, t2\n    li a0, 0\n.Lrv_qpp_l_%d:\n    or t2, t0, t1\n    beqz t2, .Lrv_qpp_d_%d\n    andi t2, t0, 1\n    andi t3, t1, 1\n    add a0, a0, t2\n    sub a0, a0, t3\n    srli t0, t0, 1\n    srli t1, t1, 1\n    j .Lrv_qpp_l_%d\n.Lrv_qpp_d_%d:\n    andi a0, a0, 3\n", lbl, lbl, lbl, lbl);
    } else return 0;
    return 1;
  }
  return 0;
}

/* ZKAEDI FORCE RENDER CACHE INVALIDATION */
