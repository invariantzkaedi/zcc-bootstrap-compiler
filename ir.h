/*
 * ir.h — ZCC 3-Address Intermediate Representation
 *
 * Design constraints:
 *   1. ZCC-parseable: no #include <stdint.h>, no _Static_assert
 *   2. Native LP64 types only (char=1, short=2, int=4, long=8 on x86-64)
 *   3. GCC boundary fn zcc_run_passes_log: UNCHANGED, never included here
 *   4. All IR nodes heap-allocated via ir_node_alloc()
 *   5. ir_module_free() is the single cleanup entry point
 *
 * Text format (one node per line):
 *   LABEL   .L0:
 *   ALLOCA  i64  t0  8
 *   CONST   i32  t1  42
 *   ADD     i32  t2  t0  t1
 *   STORE   ptr  t0  t2
 *   LOAD    i32  t3  t0
 *   BR_IF       t3  .L1
 *   BR          .L2
 *   CALL    i32  rv  printf  [args follow as IR_ARG nodes]
 *   ARG     i32      t3
 *   RET     i32      t2
 */

#ifndef ZCC_IR_H
#define ZCC_IR_H

/* ── stdio.h is always available to ZCC ─────────────────────────────── */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* ── Field size constants ────────────────────────────────────────────── */
enum {
    IR_NAME_MAX   = 64,    /* max length of a variable/temp name        */
    IR_LABEL_MAX  = 64,    /* max length of a branch label              */
    IR_FUNC_MAX   = 64,    /* max length of a function name             */
    IR_MAX_FUNCS  = 8192,  /* max functions per module                  */
    IR_STR_MAX    = 256    /* max string literal length in IR           */
};

/* ── Opcodes ─────────────────────────────────────────────────────────── */
typedef enum {
    /* Terminators (must end a basic block) */
    IR_RET     = 0, /* return [src1]                                      */
    IR_BR,          /* unconditional jump → label                         */
    IR_BR_IF,       /* if src1 != 0, jump → label                        */

    /* Memory */
    IR_ALLOCA,      /* dst = alloca(imm) — stack slot, imm = bytes        */
    IR_LOAD,        /* dst = *src1                                         */
    IR_STORE,       /* *dst = src1   (dst is an address, src1 is value)   */

    /* Arithmetic */
    IR_ADD,         /* dst = src1 + src2                                   */
    IR_SUB,         /* dst = src1 - src2                                   */
    IR_MUL,         /* dst = src1 * src2                                   */
    IR_DIV,         /* dst = src1 / src2  (signed or unsigned per type)   */
    IR_MOD,         /* dst = src1 % src2                                   */
    IR_NEG,         /* dst = -src1                                         */

    /* Bitwise */
    IR_AND,         /* dst = src1 & src2                                   */
    IR_OR,          /* dst = src1 | src2                                   */
    IR_XOR,         /* dst = src1 ^ src2                                   */
    IR_NOT,         /* dst = ~src1                                         */
    IR_SHL,         /* dst = src1 << src2                                  */
    IR_SHR,         /* dst = src1 >> src2  (arithmetic if signed type)    */

    /* Comparisons — always produce i32 0 or 1 */
    IR_EQ,          /* dst = (src1 == src2)                                */
    IR_NE,          /* dst = (src1 != src2)                                */
    IR_LT,          /* dst = (src1 <  src2)                                */
    IR_LE,          /* dst = (src1 <= src2)                                */
    IR_GT,          /* dst = (src1 >  src2)                                */
    IR_GE,          /* dst = (src1 >= src2)                                */

    /* Type operations */
    IR_CAST,        /* dst = (type)src1  — widen/narrow/ptr-cast           */
    IR_COPY,        /* dst = src1  — identity, phi-lowering target         */

    /* Constants */
    IR_CONST,       /* dst = imm  (integer immediate, stored in .imm)     */
    IR_CONST_STR,   /* dst = &str_literal  (label points into .rodata)    */

    /* Function call */
    IR_CALL,        /* dst = call label(...)  — args via IR_ARG nodes      */
    IR_ARG,         /* argument to the preceding IR_CALL                   */

    /* SSA */
    IR_PHI,         /* dst = phi(src1 from label, src2 from label2)       */
    IR_ADDR,        /* dst = &src1                                        */

    /* Pseudo */
    IR_LABEL,       /* label definition — label field only                 */
    IR_NOP,         /* no operation — used as placeholder during passes    */

    /* Floating-point operations */
    IR_FCONST,      /* dst = float_imm  (double stored bitwise in .imm)   */
    IR_FADD,        /* dst = src1 +f src2  (double add)                    */
    IR_FSUB,        /* dst = src1 -f src2  (double sub)                    */
    IR_FMUL,        /* dst = src1 *f src2  (double mul)                    */
    IR_FDIV,        /* dst = src1 /f src2  (double div)                    */
    IR_FMA,         /* dst = (src1 *f src2) +f src3 (Fused Multiply-Add)   */
    IR_FNMA,        /* dst = -(src1 *f src2) +f src3 (Fused Neg-Mul-Add)   */
    IR_ITOF,        /* dst = (double)src1  (signed int64 to double)        */
    IR_FTOI,        /* dst = (int64)src1   (double to signed int64)        */
    IR_FNEG,        /* dst = -f src1       (double negation)               */
    IR_FCMP_OEQ,    /* ordered equal */
    IR_FCMP_ONE,    /* ordered not-equal (NaN -> false) */
    IR_FCMP_OLT,    /* ordered less-than */
    IR_FCMP_OLE,    /* ordered less-than-or-equal */
    IR_FCMP_OGT,    /* ordered greater-than */
    IR_FCMP_OGE,    /* ordered greater-than-or-equal */
    IR_FCMP_ORD,    /* ordered (no NaNs) */
    IR_FCMP_UNO,    /* unordered (has NaNs) */
    IR_FCMP_UEQ,    /* unordered equal */
    IR_FCMP_UNE,    /* unordered not-equal (NaN -> true) */
    IR_FCMP_ULT,    /* unordered less-than */
    IR_FCMP_ULE,    /* unordered less-than-or-equal */
    IR_FCMP_UGT,    /* unordered greater-than */
    IR_FCMP_UGE,    /* unordered greater-than-or-equal */
    IR_FPEXT,       /* dst = (double)src1 (float to double extension)      */
    IR_FPTRUNC,     /* dst = (float)src1  (double to float truncation)     */
    IR_ASM,         /* dst = asm_string                                    */

    /* Legacy pseudo-vector Operations */
    IR_VLOAD,       /* dst = *(vec*)src1   (Coalesced Vector Load - GPR)   */
    IR_VEXTRACT,    /* dst = src1[imm]     (Vector Element Extract - GPR)  */

    /* 256-bit AVX/FMA3 and 512-bit AVX-512 Vector Operations */
    IR_VLOAD4,      /* dst = *(v4f64*)src1 (256-bit 4x double vector load) */
    IR_VSTORE4,     /* *(v4f64*)dst = src1 (256-bit 4x double vector store)*/
    IR_VLOAD8,      /* dst = *(v8f64*)src1 (512-bit 8x double vector load) */
    IR_VSTORE8,     /* *(v8f64*)dst = src1 (512-bit 8x double vector store)*/
    IR_VFADD,       /* dst = src1 +v src2  (Vector float add)              */
    IR_VFSUB,       /* dst = src1 -v src2  (Vector float sub)              */
    IR_VFMUL,       /* dst = src1 *v src2  (Vector float mul)              */
    IR_VFMA,        /* dst = (src1 * src2) + label (FMA3 vector FMA)       */
    IR_RET2,        /* return [src1], [src2] (SysV %rax, %rdx dual return) */

    IR_OP_COUNT     /* sentinel — keep last                                */
} ir_op_t;

/* ── Type system ─────────────────────────────────────────────────────── */
/*
 * Encodes C's type width AND signedness.
 * Signedness matters for: DIV, MOD, SHR, LT/LE/GT/GE, CAST.
 * Unsigned types: U8..U64.  Signed: I8..I64.
 */
typedef enum {
    IR_TY_VOID = 0,
    IR_TY_I8,       /* signed  8-bit                                       */
    IR_TY_I16,      /* signed 16-bit                                       */
    IR_TY_I32,      /* signed 32-bit  — default int                        */
    IR_TY_I64,      /* signed 64-bit  — long on LP64                       */
    IR_TY_U8,       /* unsigned  8-bit                                     */
    IR_TY_U16,      /* unsigned 16-bit                                     */
    IR_TY_U32,      /* unsigned 32-bit                                     */
    IR_TY_U64,      /* unsigned 64-bit                                     */
    IR_TY_PTR,      /* generic pointer — 8 bytes LP64                      */
    IR_TY_F32,      /* float   — 4 bytes single precision                  */
    IR_TY_F64,      /* double  — 8 bytes double precision                  */
    IR_TY_V4F64,    /* v4f64   — 32 bytes (4x 64-bit IEEE-754 floats)      */
    IR_TY_V8F64,    /* v8f64   — 64 bytes (8x 64-bit IEEE-754 floats)      */
    IR_TY_COUNT     /* sentinel                                             */
} ir_type_t;

typedef struct {
#ifdef _WIN32
    unsigned long long limbs[4]; /* 4x64-bit limbs = 256 bits */
#else
    unsigned long limbs[4]; /* 4x64-bit limbs = 256 bits */
#endif
} uint256_t;

/* ── IR node flags (ir_node_t.flags bitmask) ───────────────────────── */
#define IRF_RET_IMM   0x00000001u  /* IR_RET carries imm directly, skip regalloc */
#define IRF_DEAD      0x00000002u  /* node is dead, skip emission                */

/* ── Core node ───────────────────────────────────────────────────────── */
/*
 * Every IR instruction is one ir_node_t.
 * Layout:
 *   binary:  op  type  dst  src1  src2
 *   unary:   op  type  dst  src1  (src2 = "")
 *   branch:  op        src1 label (dst/src2 = "")
 *   label:   IR_LABEL  label (all others = "")
 *   const:   IR_CONST  type  dst  imm
 *   call:    IR_CALL   type  dst  label (label = fn name)
 *   arg:     IR_ARG    type      src1
 *   phi:     IR_PHI    type  dst  src1  src2  label (src1 from label, src2 from label2)
 *   alloca:  IR_ALLOCA ptr   dst  imm (bytes)
 *   store:   IR_STORE  type  dst(addr)  src1(val)
 *   load:    IR_LOAD   type  dst  src1(addr)
 */

/* ── SSA Extensions ───────────────────────────────────────────────────── */
/* Phi operand: (incoming_value, incoming_block_label) */
typedef struct {
    char value[IR_NAME_MAX];
    char block[IR_LABEL_MAX];   /* .L_evm_xxx or basic block id */
} ir_phi_operand_t;

typedef struct ir_node_t {
    ir_op_t            op;
    ir_type_t          type;

    char               dst[IR_NAME_MAX];    /* destination temp/var       */
    char               src1[IR_NAME_MAX];   /* first source               */
    char               src2[IR_NAME_MAX];   /* second source (if any)     */
    char               label[IR_LABEL_MAX]; /* branch target / label name */
    char               label2[IR_LABEL_MAX];/* phi: label for src2        */

    char              *asm_string;          /* assembly string            */

#ifdef _WIN32
    long long          imm;      /* integer immediate (CONST, ALLOCA)     */
#else
    long               imm;      /* integer immediate (CONST, ALLOCA)     */
#endif
    uint256_t          imm256;   /* 256-bit wide integer immediate        */
    int                lineno;   /* source file line number               */

    /* Security/analysis tag — set by EVM lifter and other analysis passes.
     * Value 0 (IR_TAG_NONE) means "untagged, no security concern".
     * Non-zero values are defined in evm_lifter.h (evm_ir_tag_t).
     * Callers using ir_node_alloc() / calloc get tag=0 automatically.
     * Future: RegisterWarden, liveness/dominance passes can query this field
     * to detect reentrancy-vulnerable call sites and other security events.  */
    int                tag;      /* legacy EVM security tag (evm_ir_tag_t)  */

    /* Vulnerability tag bitmask — IR vulnerability/security tag schema.
     * Bit-flag field: multiple tags can be OR-ed together.
     * Zero (IR_VULN_NONE) is the safe default from calloc/ir_node_alloc().
     * Defined in ir_vuln_tag.h (ir_vuln_tag_t).
     * Use ir_vuln_tag_set() / ir_vuln_tag_has() to manipulate.
     * Consumed by ir_pass_vuln_scan() and future liveness/dominance passes. */
    unsigned int       vuln_tags; /* ir_vuln_tag_t bitmask                 */
    unsigned int       flags;     /* IRF_* bitmask (IRF_RET_IMM etc.)      */

    /* SSA-specific */
    int                phi_count;              /* 0 = normal node          */
    ir_phi_operand_t  *phi_ops;                /* dynamically allocated    */
    int                phi_capacity;
    
    /* Dominance & numbering */
    int                dom_id;
    int                ssa_version;            /* for renaming             */

    struct ir_node_t  *next;     /* intrusive singly-linked list          */
} ir_node_t;

/* ── Function container ──────────────────────────────────────────────── */
typedef struct {
    char       name[IR_FUNC_MAX];
    ir_type_t  ret_type;

    ir_node_t *head;          /* first node in the function               */
    ir_node_t *tail;          /* last  node — O(1) append                 */
    int        node_count;

    int        tmp_counter;   /* monotonic counter for fresh temps        */
    int        lbl_counter;   /* monotonic counter for fresh labels       */
    int        id;            /* monotonic function ID for end labels      */
    char       end_label[64]; /* .Lfunc_end_N convergence label            */
    
    int        num_params;
    ir_type_t  param_types[8];
    int        stack_size;    /* AST-computed frame size in bytes          */
    char       param_names[8][IR_NAME_MAX]; /* SystemV up to 6 in regs, keep 8 safe */
} ir_func_t;

/* ── Module container ────────────────────────────────────────────────── */
typedef struct {
    ir_func_t *funcs[IR_MAX_FUNCS];
    int        func_count;
} ir_module_t;

/* ── Global emit-IR flag (set by zcc.c at startup) ───────────────────── */
/*
 * When non-zero, ZCC's codegen routes through ir_append_node() instead
 * of writing x86-64 assembly directly.
 * Set by:  ZCC_EMIT_IR=1 environment variable
 *      or: --emit-ir command-line flag
 */
extern int g_emit_ir;

/* Active function during code generation — set by codegen before emitting */
extern ir_func_t *g_ir_cur_func;

/* Active module — created once per compilation unit */
extern ir_module_t *g_ir_module;

/* ── Construction API ────────────────────────────────────────────────── */

/* Allocate and zero a single ir_node_t.  Never returns NULL (exits on OOM). */
ir_node_t   *ir_node_alloc(void);

/* Append a pre-built node to a function's node list. */
void         ir_append(ir_func_t *fn, ir_node_t *n);

/* Create and append a node in one call. Returns the new node. */
#ifdef _WIN32
ir_node_t   *ir_emit(ir_func_t *fn, ir_op_t op, ir_type_t ty,
                     const char *dst, const char *src1, const char *src2,
                     const char *label, long long imm, int lineno);
#else
ir_node_t   *ir_emit(ir_func_t *fn, ir_op_t op, ir_type_t ty,
                     const char *dst, const char *src1, const char *src2,
                     const char *label, long imm, int lineno);
#endif

/* Fresh temporaries and labels (function-scoped counters) */
void         ir_fresh_tmp(ir_func_t *fn, char *buf);    /* writes "t<N>" */
void         ir_fresh_label(ir_func_t *fn, char *buf);  /* writes ".L<N>" */

/* Module lifecycle */
ir_module_t *ir_module_create(void);
ir_func_t   *ir_func_create(ir_module_t *mod, const char *name,
                             ir_type_t ret_type, int num_params);
void         ir_module_free(ir_module_t *mod);

/* ── Emission API ────────────────────────────────────────────────────── */

/* Emit IR text for one function to fp (stdout or output file). */
void         ir_func_emit_text(const ir_func_t *fn, FILE *fp);

/* Emit the entire module. */
void         ir_module_emit_text(const ir_module_t *mod, FILE *fp);

/* ── Query helpers ───────────────────────────────────────────────────── */

/* Opcode → mnemonic string ("ADD", "LOAD", ...) */
const char  *ir_op_name(ir_op_t op);

/* Type → string ("i32", "ptr", ...) */
const char  *ir_type_name(ir_type_t ty);

/* Width in bytes of a type (0 for void, -1 for unknown) */
int          ir_type_bytes(ir_type_t ty);

/* Non-zero if type is unsigned integer */
int          ir_type_unsigned(ir_type_t ty);

/* Non-zero if op is a basic-block terminator */
int          ir_op_is_terminator(ir_op_t op);

/* Find the unique definition of a temporary register before end_node */
ir_node_t   *ir_find_def(ir_func_t *fn, ir_node_t *end_node, const char *vreg);
int          ir_fold_const_ret(ir_func_t *fn);
int          ir_fold_const_ret_module(ir_module_t *mod);

/* EVM Yul Weaver */
void evm_yul_weaver(ir_func_t *fn, FILE *out);

#endif /* ZCC_IR_H */
