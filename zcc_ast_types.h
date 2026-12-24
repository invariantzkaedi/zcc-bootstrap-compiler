/* SPDX-License-Identifier: MIT */
/*
 * zcc_ast_types.h — Single-Source Canonical AST Layout for Standalone C Modules
 * =============================================================================
 * Matches the exact constants, enums, and struct field order/alignment in
 * `part1.c` so `src/ir_serialization.c`, `src/ir_to_wasm.c`, and future IR
 * lowerers never suffer struct layout drift.
 */

#ifndef ZCC_AST_TYPES_H
#define ZCC_AST_TYPES_H

#include <stdio.h>
#include "zcc_ast_bridge_constants.h"

enum {
    MAX_IDENT     = 128,
    MAX_STR       = 16384,
    MAX_STRINGS   = 262144,
    MAX_GLOBALS   = 262144,
    MAX_STRUCTS   = 65536,
    MAX_PARAMS    = 128,
    MAX_CALL_ARGS = 256,
    MAX_CASES     = 4096,
    MAX_INIT      = 1048576,
    ARENA_SIZE    = 536870912
};

enum {
    ND_NUM = 1, ND_STR, ND_CHAR_LIT, ND_FLIT,
    ND_VAR, ND_ASSIGN,
    ND_ADD, ND_SUB, ND_MUL, ND_DIV, ND_MOD,
    ND_EQ, ND_NE, ND_LT, ND_LE, ND_GT, ND_GE,
    ND_LAND, ND_LOR, ND_LNOT,
    ND_BAND, ND_BOR, ND_BXOR, ND_BNOT,
    ND_SHL, ND_SHR,
    ND_FADD, ND_FSUB, ND_FMUL, ND_FDIV,
    ND_NEG, ND_ADDR, ND_DEREF,
    ND_CALL, ND_RETURN, ND_BLOCK,
    ND_IF, ND_WHILE, ND_FOR, ND_DO_WHILE,
    ND_BREAK, ND_CONTINUE, ND_GOTO, ND_GOTO_COMPUTED, ND_LABEL,
    ND_SWITCH, ND_CASE, ND_DEFAULT,
    ND_CAST, ND_SIZEOF, ND_VA_ARG, ND_ADDR_LABEL,
    ND_MEMBER, ND_PRE_INC, ND_PRE_DEC,
    ND_POST_INC, ND_POST_DEC,
    ND_TERNARY,
    ND_COMMA_EXPR,
    ND_FUNC_DEF, ND_GLOBAL_VAR,
    ND_COMPOUND_ASSIGN,
    ND_INIT_LIST,
    ND_ASM,
    ND_CREAL, ND_CIMAG, ND_CONJ, ND_COMPLEX_LIT,
    ND_NOP
};

enum {
    TY_VOID = 0, TY_CHAR, TY_UCHAR, TY_SHORT, TY_USHORT,
    TY_INT, TY_UINT, TY_LONG, TY_ULONG,
    TY_LONGLONG, TY_ULONGLONG, TY_FLOAT, TY_DOUBLE,
    TY_PTR, TY_ARRAY, TY_FUNC, TY_STRUCT, TY_UNION, TY_ENUM,
    TY_LONGDOUBLE,
    TY_FLOAT_COMPLEX, TY_DOUBLE_COMPLEX, TY_LONGDOUBLE_COMPLEX
};

typedef enum {
    SC_NONE = 0,
    SC_TYPEDEF,
    SC_EXTERN,
    SC_STATIC,
    SC_AUTO,
    SC_REGISTER,
    SC_THREAD_LOCAL
} StorageClass;

typedef struct ArenaBlock ArenaBlock;
typedef struct StructField StructField;
typedef struct Type Type;
typedef struct StringEntry StringEntry;
typedef struct Symbol Symbol;
typedef struct Scope Scope;
typedef struct FuncParams FuncParams;
typedef struct AsmOperand AsmOperand;
typedef struct Node Node;
typedef struct Compiler Compiler;

struct ArenaBlock {
    char *data;
    int pos;
    int cap;
    ArenaBlock *next;
};

struct StructField {
    Type *type;
    StructField *next;
    long long offset;
    int requested_align;
    int is_bitfield;
    int bit_offset;
    int bit_size;
    char name[MAX_IDENT];
};

struct Type {
    unsigned long long magic;
    unsigned long long alloc_id;
    Type *base;
    Type *ret;
    Type **params;
    StructField *fields;
    long long size;
    int kind;
    int align;
    int array_len;
    int num_params;
    int is_variadic;
    int is_complete;
    int is_packed;
    int explicit_align;
    int pragma_pack;
    int is_tbfp;
    int is_volatile;
    char tag[MAX_IDENT];
};

struct StringEntry {
    char *data;
    int len;
    int label_id;
};

struct Symbol {
    long long enum_val;
    Type *type;
    char *assigned_reg;
    Symbol *next;
    int sym_id;
    int is_local;
    int is_global;
    int is_typedef;
    int is_enum_const;
    int is_param;
    int is_tls;
    StorageClass storage_class;
    int stack_offset;
    int requested_align;
    int live_start;
    int live_end;
    char name[MAX_IDENT];
    char asm_name[MAX_IDENT];
};

struct Scope {
    Symbol *symbols;
    Scope *parent;
};

struct FuncParams {
    char names[MAX_PARAMS][MAX_IDENT];
    Type *types[MAX_PARAMS];
    Symbol *syms[MAX_PARAMS];
};

struct AsmOperand {
    char constraint[32];
    char symbol_name[64];
    Node *expr;
    int is_output;
    int is_rw;
    int reg_id;
};

struct Node {
    unsigned long long magic;
    unsigned long long alloc_id;
    int kind;
    int line;
    Type *type;

    long long int_val;
    double f_val;
    Symbol *sym;
    Node *lhs;
    Node *rhs;
    Node **args;
    Node *cond;
    Node *then_body;
    Node *else_body;
    Node *init;
    Node *inc;
    Node **stmts;
    Type *func_type;
    struct FuncParams *func_params;
    Node *body;
    Node **cases;
    Node *default_case;
    long long case_val;
    Node *case_body;
    Type *cast_type;
    Node *initializer;
    char *asm_string;
    AsmOperand *asm_operands;
    char **asm_clobbers;
    Node *next;

    long long member_offset;
    long long member_size;
    int str_id;
    int num_args;
    int num_stmts;
    int num_params;
    int stack_size;
    int num_cases;
    int compound_op;
    int is_static;
    int is_extern;
    int is_weak;
    int is_tls;
    int is_bitfield;
    int bit_offset;
    int bit_size;
    int asm_tier;
    int num_asm_operands;
    int num_asm_clobbers;

    char name[MAX_IDENT];
    char func_name[MAX_IDENT];
    char func_def_name[MAX_IDENT];
    char member_name[MAX_IDENT];
    char label_name[MAX_IDENT];
};

struct Compiler {
    ArenaBlock arena;
    int verbose;
    int next_sym_id;
    char *source;
    int source_len;
    int pos;
    char *filename;

    int tk;
    long long tk_val;
    double tk_fval;
    char tk_text[MAX_IDENT];
    char tk_str[MAX_STR];
    int tk_str_len;
    int tk_line;
    int tk_col;

    int has_peek;
    int peek_tk;
    long long peek_val;
    double peek_fval;
    char peek_text[MAX_IDENT];
    char peek_str[MAX_STR];
    int peek_str_len;
    int peek_line;
    int peek_col;

    int line;
    int col;

    Type *ty_void;
    Type *ty_char;
    Type *ty_uchar;
    Type *ty_short;
    Type *ty_ushort;
    Type *ty_int;
    Type *ty_uint;
    Type *ty_long;
    Type *ty_ulong;
    Type *ty_longlong;
    Type *ty_ulonglong;
    Type *ty_float;
    Type *ty_double;
    Type *ty_longdouble;

    Scope *current_scope;

    StringEntry strings[MAX_STRINGS];
    int num_strings;

    Type *structs[MAX_STRUCTS];
    int num_structs;

    Node *globals[MAX_GLOBALS];
    int num_globals;

    FILE *out;
    int label_count;
    int str_label_count;
    int stack_depth;
    int break_label;
    int continue_label;
    int switch_end_label;
    char current_func[MAX_IDENT];
    int func_end_label;
    int errors;
    int local_offset;
    int current_is_static;
    int current_is_tls;
    int current_requested_align;
    int pending_packed;
    int pending_weak;
    int pending_aligned_n;
    int pending_tbfp;
    int pragma_pack_stack[64];
    int pragma_pack_stack_ptr;
    int current_pragma_pack;
    int debug_abi_classes;
    int abi_scratch_offset;
    int sret_offset;
    int used_regs_mask;
    int is_forced_mask;
    int telemetry_depth;
    int error_unsupported_asm;
    int asm_report;
    int asm_report_passthrough;
    int asm_report_warn;
    int asm_report_unsupported;
    int safe_div;
};

#endif /* ZCC_AST_TYPES_H */
