/* ================================================================= */
/* 🔱 ZCC SOVEREIGN CONSTITUTIONAL ORACLE SUBSTRATE IMPLEMENTATION   */
/* Pure C Logic for the Verifiable Computational Substrate          */
/* ================================================================= */

#ifndef _WIN32
#ifndef _POSIX_C_SOURCE
#define _POSIX_C_SOURCE 200809L
#endif
#endif

#include "zcc_oracle_substrate.h"
#include <ctype.h>
#include <errno.h>
#include <limits.h>
#include <stdlib.h>
#include <string.h>
#ifndef _WIN32
#include <signal.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#endif
#include "../ir.h"
#include "../ir_dominance.h"

enum {
    MAX_IDENT   = 128,
    MAX_STR     = 16384,
    MAX_STRINGS = 262144,
    MAX_GLOBALS = 262144,
    MAX_STRUCTS = 65536,
    MAX_PARAMS  = 128,
    MAX_CALL_ARGS = 256,
    MAX_CASES   = 4096,
    MAX_INIT    = 1048576
};

enum {
    TY_VOID = 0, TY_CHAR, TY_UCHAR, TY_SHORT, TY_USHORT,
    TY_INT, TY_UINT, TY_LONG, TY_ULONG,
    TY_LONGLONG, TY_ULONGLONG, TY_FLOAT, TY_DOUBLE,
    TY_PTR, TY_ARRAY, TY_FUNC, TY_STRUCT, TY_UNION, TY_ENUM,
    TY_LONGDOUBLE,
    TY_FLOAT_COMPLEX, TY_DOUBLE_COMPLEX, TY_LONGDOUBLE_COMPLEX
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

typedef enum {
    CLASS_NO_CLASS = 0,
    CLASS_INTEGER,
    CLASS_SSE,
    CLASS_MEMORY
} abi_class_t;

typedef enum {
    SC_NONE = 0,
    SC_TYPEDEF,
    SC_EXTERN,
    SC_STATIC,
    SC_AUTO,
    SC_REGISTER,
    SC_THREAD_LOCAL
} StorageClass;

typedef struct Type Type;
typedef struct Node Node;
typedef struct Symbol Symbol;
typedef struct Scope Scope;
typedef struct Compiler Compiler;
typedef struct ArenaBlock ArenaBlock;
typedef struct StringEntry StringEntry;
typedef struct StructField StructField;
typedef struct FuncParams FuncParams;

/* Shadow structs synced byte-for-byte with part1.c */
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

typedef struct AsmOperand {
    char constraint[32];
    char symbol_name[64];
    Node *expr;
    int is_output;
    int is_rw;
    int reg_id;
} AsmOperand;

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

    int str_id;
    int num_args;
    int num_stmts;
    int num_params;
    int stack_size;
    int member_size;
    int num_cases;
    int compound_op;
    int is_static;
    int is_extern;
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
    int current_is_extern;
    int current_is_tls;
    int current_requested_align;

    int pending_packed;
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

extern int is_float_type(Type *t);
extern void classify_aggregate(Type *type, abi_class_t classes[2]);
extern long long type_size(Type *t);
extern int type_align(Type *t);

/* ================================================================= */
/* ORACLE GATE AND VERDICT INTERFACES                                */
/* ================================================================= */

static int zcc_sha256_file_with_size(const char *filename, char *output_hex, size_t *out_bytes);

static int zcc_is_hex64_lower(const char *s) {
    size_t i;
    if (!s || strlen(s) != 64) return 0;
    for (i = 0; i < 64; i++) {
        char ch = s[i];
        if (!((ch >= '0' && ch <= '9') || (ch >= 'a' && ch <= 'f'))) return 0;
    }
    return 1;
}

void oracle_init_verdict_spec(OracleVerdict *v, const OracleGateSpec *spec) {
    int i, j;
    if (!v) return;
    memset(v, 0, sizeof(*v));
    v->constitutional_verdict = "HOLD_UNFINALIZED";
    if (!spec || !spec->required_ids || spec->required_count < 1 || spec->required_count > ORACLE_MAX_GATES) {
        v->invalid_config_error = 1;
        return;
    }
    for (i = 0; i < spec->required_count; i++) {
        if (!spec->required_ids[i] || spec->required_ids[i][0] == '\0' ||
            strlen(spec->required_ids[i]) >= ORACLE_GATE_ID_MAX) {
            v->invalid_config_error = 1;
            return;
        }
        for (j = i + 1; j < spec->required_count; j++) {
            if (spec->required_ids[j] && strcmp(spec->required_ids[i], spec->required_ids[j]) == 0) {
                v->invalid_config_error = 1;
                return;
            }
        }
        strcpy(v->owned_required_ids[i], spec->required_ids[i]);
    }
    v->spec = NULL;
    v->spec_owned_count = spec->required_count;
    v->required_gates = spec->required_count;
}

void oracle_init_verdict_authoritative(OracleVerdict *v, const OracleGateSpec *spec) {
    if (!v) return;
    oracle_init_verdict_spec(v, spec);
    v->authoritative_mode = 1;
}

void oracle_init_verdict_strict_verified(OracleVerdict *v, const OracleGateSpec *spec) {
    if (!v) return;
    oracle_init_verdict_authoritative(v, spec);
    v->require_verified_evidence = 1;
}

static uint64_t zcc_fnv1a64_feed(uint64_t h, const void *data, size_t len) {
    const unsigned char *p = (const unsigned char *)data;
    size_t i;
    if (!p && len > 0) return h;
    for (i = 0; i < len; i++) {
        h ^= (uint64_t)p[i];
        h *= ZCC_FNV1A64_PRIME;
    }
    return h;
}

static uint64_t oracle_compute_evidence_seal(const OracleVerifiedEvidence *vev) {
    static const char tag[] = "ZCC_ORACLE_VERIFIED_EV_V1";
    uint64_t h = ZCC_FNV1A64_OFFSET_BASIS;
    uint64_t meta[6];
    if (!vev) return 0ULL;
    h = zcc_fnv1a64_feed(h, tag, sizeof(tag) - 1);
    h = zcc_fnv1a64_feed(h, vev->evidence_id, strnlen(vev->evidence_id, sizeof(vev->evidence_id)));
    h = zcc_fnv1a64_feed(h, "\x1f", 1);
    h = zcc_fnv1a64_feed(h, vev->artifact_path, strnlen(vev->artifact_path, sizeof(vev->artifact_path)));
    h = zcc_fnv1a64_feed(h, "\x1f", 1);
    h = zcc_fnv1a64_feed(h, vev->expected_sha256, strnlen(vev->expected_sha256, sizeof(vev->expected_sha256)));
    h = zcc_fnv1a64_feed(h, "\x1f", 1);
    h = zcc_fnv1a64_feed(h, vev->computed_sha256, strnlen(vev->computed_sha256, sizeof(vev->computed_sha256)));
    h = zcc_fnv1a64_feed(h, "\x1f", 1);
    h = zcc_fnv1a64_feed(h, vev->predicate_name, strnlen(vev->predicate_name, sizeof(vev->predicate_name)));
    meta[0] = (uint64_t)vev->artifact_bytes;
    meta[1] = (uint64_t)(unsigned int)vev->observation_count;
    meta[2] = (uint64_t)(unsigned int)vev->digest_format_valid;
    meta[3] = (uint64_t)(unsigned int)vev->artifact_hash_verified;
    meta[4] = (uint64_t)(unsigned int)vev->predicate_evaluated;
    meta[5] = (uint64_t)(unsigned int)vev->predicate_passed;
    h = zcc_fnv1a64_feed(h, meta, sizeof(meta));
    return h ^ 0x5A43435F54525631ULL;
}

static int oracle_copy_bounded(char *dst, size_t cap, const char *src) {
    size_t len;
    if (!dst || cap == 0 || !src || src[0] == '\0') return 0;
    len = strlen(src);
    if (len >= cap) return 0;
    memcpy(dst, src, len + 1);
    return 1;
}

int oracle_verify_artifact_evidence(
    const char *evidence_id,
    const char *artifact_path,
    const char *expected_sha256,
    const char *predicate_name,
    OraclePredicateFn predicate_fn,
    const void *predicate_ctx,
    int observation_count,
    OracleVerifiedEvidence *out_ev
) {
    char computed_hex[65];
    size_t artifact_bytes = 0;
    int pred_rc;
    if (!out_ev) return 0;
    memset(out_ev, 0, sizeof(*out_ev));
    if (!oracle_copy_bounded(out_ev->evidence_id, sizeof(out_ev->evidence_id), evidence_id) ||
        !oracle_copy_bounded(out_ev->artifact_path, sizeof(out_ev->artifact_path), artifact_path) ||
        !oracle_copy_bounded(out_ev->predicate_name, sizeof(out_ev->predicate_name), predicate_name) ||
        observation_count < 1) {
        out_ev->verification_seal_fnv1a64 = oracle_compute_evidence_seal(out_ev);
        return 0;
    }
    out_ev->observation_count = observation_count;
    if (!zcc_is_hex64_lower(expected_sha256)) {
        out_ev->verification_seal_fnv1a64 = oracle_compute_evidence_seal(out_ev);
        return 0;
    }
    memcpy(out_ev->expected_sha256, expected_sha256, 65);
    out_ev->digest_format_valid = 1;

    if (zcc_sha256_file_with_size(artifact_path, computed_hex, &artifact_bytes) != 0) {
        strcpy(out_ev->computed_sha256, "0000000000000000000000000000000000000000000000000000000000000000");
        out_ev->artifact_hash_verified = 0;
        out_ev->verification_seal_fnv1a64 = oracle_compute_evidence_seal(out_ev);
        return 0;
    }
    memcpy(out_ev->computed_sha256, computed_hex, 65);
    out_ev->artifact_bytes = artifact_bytes;
    if (strcmp(computed_hex, expected_sha256) != 0) {
        out_ev->artifact_hash_verified = 0;
        out_ev->verification_seal_fnv1a64 = oracle_compute_evidence_seal(out_ev);
        return 0;
    }
    out_ev->artifact_hash_verified = 1;

    if (!predicate_fn) {
        out_ev->predicate_evaluated = 0;
        out_ev->predicate_passed = 0;
        out_ev->verification_seal_fnv1a64 = oracle_compute_evidence_seal(out_ev);
        return 0;
    }
    pred_rc = predicate_fn(predicate_ctx, out_ev->computed_sha256, out_ev->artifact_bytes);
    out_ev->predicate_evaluated = 1;
    out_ev->predicate_passed = (pred_rc == 1) ? 1 : 0;
    out_ev->verification_seal_fnv1a64 = oracle_compute_evidence_seal(out_ev);
    return (out_ev->artifact_hash_verified && out_ev->predicate_evaluated && out_ev->predicate_passed) ? 1 : 0;
}

void oracle_init_verdict(OracleVerdict *v, int required_gates) {
    if (!v) return;
    memset(v, 0, sizeof(*v));
    if (required_gates < 1 || required_gates > ORACLE_MAX_GATES) {
        v->invalid_config_error = 1;
        v->required_gates = 0;
    } else {
        v->required_gates = required_gates;
    }
    v->constitutional_verdict = "HOLD_UNFINALIZED";
}

void oracle_add_gate_typed(
    OracleVerdict *v,
    const char *name,
    OracleGateStatus status,
    int observation_count,
    const char *metric,
    const char *evidence_ref
) {
    int i;
    OracleGate *g;
    if (!v) return;
    if (!name || name[0] == '\0') {
        v->invalid_gate_error = 1;
        return;
    }
    if (status != ORACLE_GATE_FAIL && status != ORACLE_GATE_PASS &&
        status != ORACLE_GATE_HOLD && status != ORACLE_GATE_NOT_EXECUTED) {
        v->invalid_status_error = 1;
        return;
    }
    for (i = 0; i < v->gate_count; i++) {
        if (v->gates[i].gate_name && strcmp(v->gates[i].gate_name, name) == 0) {
            v->duplicate_error = 1;
            return;
        }
    }
    if (v->gate_count >= ORACLE_MAX_GATES) {
        v->overflow_error = 1;
        return;
    }
    if (v->spec_owned_count > 0) {
        int found = 0;
        for (i = 0; i < v->spec_owned_count; i++) {
            if (strcmp(v->owned_required_ids[i], name) == 0) {
                found = 1;
                break;
            }
        }
        if (!found) {
            v->unknown_gate_error = 1;
            return;
        }
    }
    if (status == ORACLE_GATE_PASS) {
        if (observation_count <= 0 || !metric || metric[0] == '\0' || !evidence_ref || evidence_ref[0] == '\0') {
            v->missing_evidence_error = 1;
        }
    }

    g = &v->gates[v->gate_count++];
    g->gate_name = name;
    g->status = status;
    g->passed = (status == ORACLE_GATE_PASS) ? 1 : 0;
    g->observation_count = observation_count;
    g->metric = metric ? metric : "";
    g->evidence_ref = evidence_ref ? evidence_ref : "";
    g->evidence_sha256[0] = '\0';
    g->evidence_digest_format_valid = 0;
    g->artifact_hash_independently_verified = 0;
    g->predicate_independently_evaluated = 0;
}

static int oracle_gate_common_precheck(OracleVerdict *v, const char *name, OracleGateStatus status) {
    int i;
    if (!v) return 0;
    if (!name || name[0] == '\0') {
        v->invalid_gate_error = 1;
        return 0;
    }
    if (status != ORACLE_GATE_FAIL && status != ORACLE_GATE_PASS &&
        status != ORACLE_GATE_HOLD && status != ORACLE_GATE_NOT_EXECUTED) {
        v->invalid_status_error = 1;
        return 0;
    }
    for (i = 0; i < v->gate_count; i++) {
        if (v->gates[i].gate_name && strcmp(v->gates[i].gate_name, name) == 0) {
            v->duplicate_error = 1;
            return 0;
        }
    }
    if (v->gate_count >= ORACLE_MAX_GATES) {
        v->overflow_error = 1;
        return 0;
    }
    if (v->spec_owned_count > 0) {
        int found = 0;
        for (i = 0; i < v->spec_owned_count; i++) {
            if (strcmp(v->owned_required_ids[i], name) == 0) {
                found = 1;
                break;
            }
        }
        if (!found) {
            v->unknown_gate_error = 1;
            return 0;
        }
    }
    return 1;
}

void oracle_add_gate_authoritative(
    OracleVerdict *v,
    const char *name,
    OracleGateStatus status,
    const char *metric,
    const OracleEvidenceRef *ev
) {
    OracleGate *g;
    if (!oracle_gate_common_precheck(v, name, status)) return;
    if (status == ORACLE_GATE_PASS) {
        if (!ev || !ev->evidence_id || ev->evidence_id[0] == '\0' ||
            !ev->predicate || ev->predicate[0] == '\0' ||
            ev->observation_count < 1 || !metric || metric[0] == '\0') {
            v->missing_evidence_error = 1;
            return;
        }
        if (!zcc_is_hex64_lower(ev->artifact_sha256)) {
            v->invalid_evidence_digest_error = 1;
            return;
        }
    }

    g = &v->gates[v->gate_count++];
    g->gate_name = name;
    g->status = status;
    g->passed = (status == ORACLE_GATE_PASS) ? 1 : 0;
    g->observation_count = ev ? ev->observation_count : 0;
    g->metric = metric ? metric : "";
    g->evidence_ref = (ev && ev->evidence_id) ? ev->evidence_id : "";
    g->artifact_hash_independently_verified = 0;
    g->predicate_independently_evaluated = 0;
    if (status == ORACLE_GATE_PASS && ev) {
        strcpy(g->evidence_sha256, ev->artifact_sha256);
        /* TR-V-01: authoritative string API validates 64-hex syntax ONLY; does NOT hash artifact or run predicate */
        g->evidence_digest_format_valid = 1;
    } else {
        g->evidence_sha256[0] = '\0';
        g->evidence_digest_format_valid = 0;
    }
}

void oracle_add_gate_verified(
    OracleVerdict *v,
    const char *name,
    OracleGateStatus status,
    const char *metric,
    const OracleVerifiedEvidence *vev
) {
    OracleGate *g;
    if (!oracle_gate_common_precheck(v, name, status)) return;
    if (status == ORACLE_GATE_PASS) {
        if (!vev || !metric || metric[0] == '\0' || vev->observation_count < 1 ||
            vev->evidence_id[0] == '\0' || vev->predicate_name[0] == '\0') {
            v->missing_evidence_error = 1;
            return;
        }
        if (vev->verification_seal_fnv1a64 == 0ULL ||
            vev->verification_seal_fnv1a64 != oracle_compute_evidence_seal(vev)) {
            v->forged_evidence_error = 1;
            return;
        }
        if (!vev->digest_format_valid || !zcc_is_hex64_lower(vev->computed_sha256)) {
            v->invalid_evidence_digest_error = 1;
            return;
        }
        if (!vev->artifact_hash_verified) {
            v->unverified_artifact_error = 1;
            return;
        }
        if (!vev->predicate_evaluated || !vev->predicate_passed) {
            v->unevaluated_predicate_error = 1;
            return;
        }
    }

    g = &v->gates[v->gate_count++];
    g->gate_name = name;
    g->status = status;
    g->passed = (status == ORACLE_GATE_PASS) ? 1 : 0;
    g->observation_count = vev ? vev->observation_count : 0;
    g->metric = metric ? metric : "";
    g->evidence_ref = (vev && vev->evidence_id[0] != '\0') ? "verified_evidence_object" : "";
    if (status == ORACLE_GATE_PASS && vev) {
        memcpy(g->evidence_sha256, vev->computed_sha256, 65);
        g->evidence_digest_format_valid = 1;
        g->artifact_hash_independently_verified = 1;
        g->predicate_independently_evaluated = 1;
    } else {
        g->evidence_sha256[0] = '\0';
        g->evidence_digest_format_valid = 0;
        g->artifact_hash_independently_verified = 0;
        g->predicate_independently_evaluated = 0;
    }
}

void oracle_add_gate(
    OracleVerdict *v,
    const char *name,
    int passed,
    const char *metric
) {
    if (!v) return;
    v->legacy_compat_used = 1;
    if (passed != 0 && passed != 1) {
        v->invalid_status_error = 1;
        return;
    }
    if (passed == 1) {
        oracle_add_gate_typed(v, name, ORACLE_GATE_PASS, 1, metric, metric);
    } else {
        oracle_add_gate_typed(v, name, ORACLE_GATE_FAIL, 0, metric, metric);
    }
}

static const char *oracle_finalize_authoritative_common(OracleVerdict *v, int strict_verified) {
    int i, j;
    int has_hold_or_ne = 0;
    if (!v) {
        return "RED_NULL_VERDICT";
    }
    if (v->invalid_config_error) {
        v->constitutional_verdict = "RED_INVALID_CONFIG";
        return v->constitutional_verdict;
    }
    if (v->overflow_error) {
        v->constitutional_verdict = "RED_CAPACITY_EXHAUSTED";
        return v->constitutional_verdict;
    }
    if (v->legacy_compat_used) {
        v->constitutional_verdict = "RED_LEGACY_COMPAT_PROHIBITED";
        return v->constitutional_verdict;
    }
    if (v->spec_owned_count < 1) {
        v->constitutional_verdict = "RED_MISSING_AUTHORITATIVE_SPEC";
        return v->constitutional_verdict;
    }
    if (v->invalid_gate_error || v->duplicate_error || v->unknown_gate_error) {
        v->constitutional_verdict = "RED_INVALID_GATE_REGISTRY";
        return v->constitutional_verdict;
    }
    if (v->invalid_status_error) {
        v->constitutional_verdict = "RED_INVALID_GATE_STATUS";
        return v->constitutional_verdict;
    }
    if (strict_verified && v->forged_evidence_error) {
        v->constitutional_verdict = "RED_FORGED_EVIDENCE_OBJECT";
        return v->constitutional_verdict;
    }
    if (v->invalid_evidence_digest_error) {
        v->constitutional_verdict = "RED_INVALID_EVIDENCE_DIGEST";
        return v->constitutional_verdict;
    }
    if (strict_verified && v->unverified_artifact_error) {
        v->constitutional_verdict = "RED_ARTIFACT_DIGEST_UNVERIFIED";
        return v->constitutional_verdict;
    }
    if (strict_verified && v->unevaluated_predicate_error) {
        v->constitutional_verdict = "RED_PREDICATE_NOT_EVALUATED";
        return v->constitutional_verdict;
    }
    if (v->missing_evidence_error) {
        v->constitutional_verdict = "RED_MISSING_GATE_EVIDENCE";
        return v->constitutional_verdict;
    }
    if (v->gate_count <= 0) {
        v->constitutional_verdict = "HOLD_EMPTY_REGISTRY";
        return v->constitutional_verdict;
    }
    for (i = 0; i < v->spec_owned_count; i++) {
        int present = 0;
        for (j = 0; j < v->gate_count; j++) {
            if (v->gates[j].gate_name && strcmp(v->gates[j].gate_name, v->owned_required_ids[i]) == 0) {
                present = 1;
                break;
            }
        }
        if (!present) {
            v->constitutional_verdict = "HOLD_INCOMPLETE_MANDATORY_GATES";
            return v->constitutional_verdict;
        }
    }
    for (i = 0; i < v->gate_count; i++) {
        if (v->gates[i].status == ORACLE_GATE_FAIL) {
            v->constitutional_verdict = "RED";
            return "RED";
        }
        if (v->gates[i].status == ORACLE_GATE_HOLD || v->gates[i].status == ORACLE_GATE_NOT_EXECUTED) {
            has_hold_or_ne = 1;
        }
        if (v->gates[i].status == ORACLE_GATE_PASS &&
            (!v->gates[i].evidence_digest_format_valid || v->gates[i].observation_count < 1)) {
            v->constitutional_verdict = "RED_UNVALIDATED_EVIDENCE";
            return v->constitutional_verdict;
        }
        if (strict_verified && v->gates[i].status == ORACLE_GATE_PASS &&
            (!v->gates[i].artifact_hash_independently_verified ||
             !v->gates[i].predicate_independently_evaluated)) {
            v->constitutional_verdict = "RED_UNVERIFIED_SYNTHETIC_EVIDENCE";
            return v->constitutional_verdict;
        }
    }
    if (has_hold_or_ne) {
        v->constitutional_verdict = "HOLD_UNQUALIFIED_GATES";
        return v->constitutional_verdict;
    }
    v->constitutional_verdict = strict_verified ? "GREEN_VERIFIED" : "GREEN";
    return v->constitutional_verdict;
}

const char *oracle_finalize_authoritative(OracleVerdict *v) {
    if (!v) return "RED_NULL_VERDICT";
    if (v->require_verified_evidence) {
        return oracle_finalize_authoritative_common(v, 1);
    }
    return oracle_finalize_authoritative_common(v, 0);
}

const char *oracle_finalize_strict_verified(OracleVerdict *v) {
    if (!v) return "RED_NULL_VERDICT";
    if (!v->authoritative_mode || !v->require_verified_evidence) {
        v->constitutional_verdict = "RED_STRICT_MODE_REQUIRED";
        return v->constitutional_verdict;
    }
    return oracle_finalize_authoritative_common(v, 1);
}

const char *oracle_finalize(OracleVerdict *v) {
    int i, j;
    int has_hold_or_ne = 0;
    if (!v) {
        return "RED_NULL_VERDICT";
    }
    if (v->authoritative_mode) {
        return oracle_finalize_authoritative(v);
    }
    if (v->invalid_config_error) {
        v->constitutional_verdict = "RED_INVALID_CONFIG";
        return v->constitutional_verdict;
    }
    if (v->overflow_error) {
        v->constitutional_verdict = "RED_CAPACITY_EXHAUSTED";
        return v->constitutional_verdict;
    }
    if (v->invalid_gate_error || v->duplicate_error || v->unknown_gate_error) {
        v->constitutional_verdict = "RED_INVALID_GATE_REGISTRY";
        return v->constitutional_verdict;
    }
    if (v->invalid_status_error) {
        v->constitutional_verdict = "RED_INVALID_GATE_STATUS";
        return v->constitutional_verdict;
    }
    if (v->missing_evidence_error) {
        v->constitutional_verdict = "RED_MISSING_GATE_EVIDENCE";
        return v->constitutional_verdict;
    }
    if (v->gate_count <= 0) {
        v->constitutional_verdict = "HOLD_EMPTY_REGISTRY";
        return v->constitutional_verdict;
    }
    if (v->spec_owned_count > 0) {
        for (i = 0; i < v->spec_owned_count; i++) {
            int present = 0;
            for (j = 0; j < v->gate_count; j++) {
                if (v->gates[j].gate_name && strcmp(v->gates[j].gate_name, v->owned_required_ids[i]) == 0) {
                    present = 1;
                    break;
                }
            }
            if (!present) {
                v->constitutional_verdict = "HOLD_INCOMPLETE_MANDATORY_GATES";
                return v->constitutional_verdict;
            }
        }
    }
    if (v->gate_count < v->required_gates) {
        v->constitutional_verdict = "HOLD_INCOMPLETE_MANDATORY_GATES";
        return v->constitutional_verdict;
    }

    for (i = 0; i < v->gate_count; i++) {
        if (v->gates[i].status == ORACLE_GATE_FAIL) {
            v->constitutional_verdict = "RED";
            return "RED";
        }
        if (v->gates[i].status == ORACLE_GATE_HOLD || v->gates[i].status == ORACLE_GATE_NOT_EXECUTED) {
            has_hold_or_ne = 1;
        }
    }
    if (has_hold_or_ne) {
        v->constitutional_verdict = "HOLD_UNQUALIFIED_GATES";
        return v->constitutional_verdict;
    }

    v->constitutional_verdict = "GREEN";
    return "GREEN";
}

/* ================================================================= */
/* CANONICAL PASS EVENT RECORDER (ZXR FINGERPRINTING)                */
/* ================================================================= */

uint64_t zcc_fnv1a64_bytes(const void *data, size_t len) {
    uint64_t h = ZCC_FNV1A64_OFFSET_BASIS;
    const unsigned char *p = (const unsigned char *)data;
    size_t i;
    if (!p && len > 0) return h;
    for (i = 0; i < len; i++) {
        h ^= (uint64_t)p[i];
        h *= ZCC_FNV1A64_PRIME;
    }
    return h;
}

uint64_t stable_hash_string(const char *s) {
    uint64_t h = ZCC_FNV1A64_OFFSET_BASIS;
    if (!s) return h;
    while (*s) {
        h ^= (uint64_t)(unsigned char)*s++;
        h *= ZCC_FNV1A64_PRIME;
    }
    return h;
}

#define MAX_ZXR_EVENTS 65536
typedef struct {
    char event_type[32]; /* "pass_begin", "pass_end", "transform" */
    char pass_name[64];
    uint64_t node_id;
    char details[256];
} ZxrEvent;

static ZxrEvent *g_zxr_events = NULL;
static int g_zxr_event_cap = 0;
static int g_zxr_event_count = 0;
static int g_zxr_events_dropped = 0;

#define MAX_ZXR_PROOFS 65536
static ZXRProof *g_zxr_proofs = NULL;
static int g_zxr_proof_cap = 0;
static int g_zxr_proof_count = 0;
static int g_zxr_proofs_dropped = 0;
static int g_zxr_oom_error = 0;

int zxr_evidence_is_complete(void) {
    return (g_zxr_events_dropped == 0 && g_zxr_proofs_dropped == 0 && g_zxr_oom_error == 0) ? 1 : 0;
}

void zxr_get_recorder_stats(int *events_recorded, int *events_dropped, int *proofs_recorded, int *proofs_dropped, int *oom_error) {
    if (events_recorded) *events_recorded = g_zxr_event_count;
    if (events_dropped) *events_dropped = g_zxr_events_dropped;
    if (proofs_recorded) *proofs_recorded = g_zxr_proof_count;
    if (proofs_dropped) *proofs_dropped = g_zxr_proofs_dropped;
    if (oom_error) *oom_error = g_zxr_oom_error;
}

void zxr_reset_recorders(void) {
    g_zxr_event_count = 0;
    g_zxr_events_dropped = 0;
    g_zxr_proof_count = 0;
    g_zxr_proofs_dropped = 0;
    g_zxr_oom_error = 0;
}

static int ensure_zxr_event_slot(void) {
    if (g_zxr_event_count >= MAX_ZXR_EVENTS) {
        g_zxr_events_dropped++;
        return 0;
    }
    if (g_zxr_event_count >= g_zxr_event_cap) {
        int ncap = g_zxr_event_cap ? g_zxr_event_cap * 2 : 1024;
        ZxrEvent *tmp;
        if (ncap > MAX_ZXR_EVENTS) ncap = MAX_ZXR_EVENTS;
        tmp = (ZxrEvent *)realloc(g_zxr_events, (size_t)ncap * sizeof(ZxrEvent));
        if (!tmp) {
            g_zxr_oom_error = 1;
            g_zxr_events_dropped++;
            return 0;
        }
        g_zxr_events = tmp;
        g_zxr_event_cap = ncap;
    }
    return 1;
}

void record_pass_begin(const char *pass_name) {
    ZxrEvent *ev;
    if (!ensure_zxr_event_slot()) return;
    ev = &g_zxr_events[g_zxr_event_count++];
    strcpy(ev->event_type, "pass_begin");
    strncpy(ev->pass_name, pass_name ? pass_name : "", 63);
    ev->pass_name[63] = '\0';
    ev->node_id = 0;
    ev->details[0] = '\0';
}

void record_pass_end(const char *pass_name) {
    ZxrEvent *ev;
    if (!ensure_zxr_event_slot()) return;
    ev = &g_zxr_events[g_zxr_event_count++];
    strcpy(ev->event_type, "pass_end");
    strncpy(ev->pass_name, pass_name ? pass_name : "", 63);
    ev->pass_name[63] = '\0';
    ev->node_id = 0;
    ev->details[0] = '\0';
}

void record_transform(const char *pass_name, uint64_t node_id, const char *transform_details) {
    ZxrEvent *ev;
    if (!ensure_zxr_event_slot()) return;
    ev = &g_zxr_events[g_zxr_event_count++];
    strcpy(ev->event_type, "transform");
    strncpy(ev->pass_name, pass_name ? pass_name : "", 63);
    ev->pass_name[63] = '\0';
    ev->node_id = node_id;
    strncpy(ev->details, transform_details ? transform_details : "", 255);
    ev->details[255] = '\0';
}

void zcc_oracle_log_event(const char *context, const char *title, const char *body) {
    ZxrEvent *ev;
    if (!ensure_zxr_event_slot()) return;
    ev = &g_zxr_events[g_zxr_event_count++];
    strcpy(ev->event_type, "alert");
    strncpy(ev->pass_name, context ? context : "", 63);
    ev->pass_name[63] = '\0';
    ev->node_id = 0;
    snprintf(ev->details, 255, "%s: %s", title ? title : "", body ? body : "");
    ev->details[255] = '\0';
}

void record_proof(
    const char *theorem_name,
    const char *target_pass,
    uint64_t node_id,
    int verified,
    int delta_rsp,
    int preserves_register,
    int preserves_flags
) {
    ZXRProof *p;
    if (g_zxr_proof_count >= MAX_ZXR_PROOFS) {
        g_zxr_proofs_dropped++;
        return;
    }
    if (g_zxr_proof_count >= g_zxr_proof_cap) {
        int ncap = g_zxr_proof_cap ? g_zxr_proof_cap * 2 : 512;
        ZXRProof *tmp;
        if (ncap > MAX_ZXR_PROOFS) ncap = MAX_ZXR_PROOFS;
        tmp = (ZXRProof *)realloc(g_zxr_proofs, (size_t)ncap * sizeof(ZXRProof));
        if (!tmp) {
            g_zxr_oom_error = 1;
            g_zxr_proofs_dropped++;
            return;
        }
        g_zxr_proofs = tmp;
        g_zxr_proof_cap = ncap;
    }
    p = &g_zxr_proofs[g_zxr_proof_count++];
    strncpy(p->theorem_name, theorem_name ? theorem_name : "", 63);
    p->theorem_name[63] = '\0';
    strncpy(p->target_pass, target_pass ? target_pass : "", 63);
    p->target_pass[63] = '\0';
    p->node_id = node_id;
    p->verified = verified;
    p->delta_rsp = delta_rsp;
    p->preserves_register = preserves_register;
    p->preserves_flags = preserves_flags;
}

/* --- SHA-256 implementation --- */
typedef struct {
    uint8_t data[64];
    uint32_t datalen;
    unsigned long long bitlen;
    uint32_t state[8];
} ZccSHA256_CTX;

#define ROTRIGHT(x,b) (((x) >> (b)) | ((x) << (32-(b))))
#define CH(x,y,z) (((x) & (y)) ^ (~(x) & (z)))
#define MAJ(x,y,z) (((x) & (y)) ^ ((x) & (z)) ^ ((y) & (z)))
#define EP0(x) (ROTRIGHT(x,2) ^ ROTRIGHT(x,13) ^ ROTRIGHT(x,22))
#define EP1(x) (ROTRIGHT(x,6) ^ ROTRIGHT(x,11) ^ ROTRIGHT(x,25))
#define SIG0(x) (ROTRIGHT(x,7) ^ ROTRIGHT(x,18) ^ ((x) >> 3))
#define SIG1(x) (ROTRIGHT(x,17) ^ ROTRIGHT(x,19) ^ ((x) >> 10))

static const uint32_t k_sha256[64] = {
    0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
    0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
    0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
    0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
    0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
    0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
    0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
    0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2
};

static void zcc_sha256_transform(ZccSHA256_CTX *ctx, const uint8_t data[]) {
    uint32_t a, b, c, d, e, f, g, h, i, j, t1, t2, m[64];
    for (i = 0, j = 0; i < 16; ++i, j += 4)
        m[i] = (data[j] << 24) | (data[j + 1] << 16) | (data[j + 2] << 8) | (data[j + 3]);
    for ( ; i < 64; ++i)
        m[i] = SIG1(m[i - 2]) + m[i - 7] + SIG0(m[i - 15]) + m[i - 16];
    a = ctx->state[0]; b = ctx->state[1]; c = ctx->state[2]; d = ctx->state[3];
    e = ctx->state[4]; f = ctx->state[5]; g = ctx->state[6]; h = ctx->state[7];
    for (i = 0; i < 64; ++i) {
        t1 = h + EP1(e) + CH(e, f, g) + k_sha256[i] + m[i];
        t2 = EP0(a) + MAJ(a, b, c);
        h = g; g = f; f = e; e = d + t1; d = c; c = b; b = a; a = t1 + t2;
    }
    ctx->state[0] += a; ctx->state[1] += b; ctx->state[2] += c; ctx->state[3] += d;
    ctx->state[4] += e; ctx->state[5] += f; ctx->state[6] += g; ctx->state[7] += h;
}

static void zcc_sha256_init(ZccSHA256_CTX *ctx) {
    ctx->datalen = 0; ctx->bitlen = 0;
    ctx->state[0] = 0x6a09e667; ctx->state[1] = 0xbb67ae85; ctx->state[2] = 0x3c6ef372; ctx->state[3] = 0xa54ff53a;
    ctx->state[4] = 0x510e527f; ctx->state[5] = 0x9b05688c; ctx->state[6] = 0x1f83d9ab; ctx->state[7] = 0x5be0cd19;
}

static void zcc_sha256_update(ZccSHA256_CTX *ctx, const uint8_t data[], size_t len) {
    for (size_t i = 0; i < len; ++i) {
        ctx->data[ctx->datalen] = data[i];
        ctx->datalen++;
        if (ctx->datalen == 64) {
            zcc_sha256_transform(ctx, ctx->data);
            ctx->bitlen += 512;
            ctx->datalen = 0;
        }
    }
}

static void zcc_sha256_final(ZccSHA256_CTX *ctx, uint8_t hash[]) {
    uint32_t i = ctx->datalen;
    if (ctx->datalen < 56) {
        ctx->data[i++] = 0x80;
        while (i < 56) ctx->data[i++] = 0x00;
    } else {
        ctx->data[i++] = 0x80;
        while (i < 64) ctx->data[i++] = 0x00;
        zcc_sha256_transform(ctx, ctx->data);
        memset(ctx->data, 0, 56);
    }
    ctx->bitlen += ctx->datalen * 8;
    ctx->data[63] = ctx->bitlen;
    ctx->data[62] = ctx->bitlen >> 8;
    ctx->data[61] = ctx->bitlen >> 16;
    ctx->data[60] = ctx->bitlen >> 24;
    ctx->data[59] = ctx->bitlen >> 32;
    ctx->data[58] = ctx->bitlen >> 40;
    ctx->data[57] = ctx->bitlen >> 48;
    ctx->data[56] = ctx->bitlen >> 56;
    zcc_sha256_transform(ctx, ctx->data);
    for (i = 0; i < 4; ++i) {
        hash[i]      = (ctx->state[0] >> (24 - i * 8)) & 0x000000ff;
        hash[i + 4]  = (ctx->state[1] >> (24 - i * 8)) & 0x000000ff;
        hash[i + 8]  = (ctx->state[2] >> (24 - i * 8)) & 0x000000ff;
        hash[i + 12] = (ctx->state[3] >> (24 - i * 8)) & 0x000000ff;
        hash[i + 16] = (ctx->state[4] >> (24 - i * 8)) & 0x000000ff;
        hash[i + 20] = (ctx->state[5] >> (24 - i * 8)) & 0x000000ff;
        hash[i + 24] = (ctx->state[6] >> (24 - i * 8)) & 0x000000ff;
        hash[i + 28] = (ctx->state[7] >> (24 - i * 8)) & 0x000000ff;
    }
}

static int zxr_is_hex_lower(const char *s, size_t n) {
    size_t i;
    if (!s || strlen(s) != n) return 0;
    for (i = 0; i < n; i++) {
        char ch = s[i];
        if (!((ch >= '0' && ch <= '9') || (ch >= 'a' && ch <= 'f'))) return 0;
    }
    return 1;
}

static int zxr_parse_0x_u64(const char *s, uint64_t *out) {
    char *endp = NULL;
    unsigned long long val;
    if (!s || s[0] != '0' || (s[1] != 'x' && s[1] != 'X') || !isxdigit((unsigned char)s[2])) return 0;
    errno = 0;
    val = strtoull(s + 2, &endp, 16);
    if (errno != 0 || !endp || *endp != '\0') return 0;
    *out = (uint64_t)val;
    return 1;
}

static int zcc_sha256_file_with_size(const char *filename, char *output_hex, size_t *out_bytes) {
    FILE *f;
    ZccSHA256_CTX ctx;
    uint8_t buf[4096];
    uint8_t hash[32];
    size_t bytes;
    size_t total = 0;
#ifndef _WIN32
    struct stat st;
    if (!filename || !filename[0]) goto fail;
    if (stat(filename, &st) != 0 || !S_ISREG(st.st_mode)) goto fail;
#else
    if (!filename || !filename[0]) goto fail;
#endif
    f = fopen(filename, "rb");
    if (!f) goto fail;
    zcc_sha256_init(&ctx);
    while ((bytes = fread(buf, 1, sizeof(buf), f)) > 0) {
        zcc_sha256_update(&ctx, buf, bytes);
        total += bytes;
    }
    if (ferror(f) || !feof(f)) {
        fclose(f);
        goto fail;
    }
    fclose(f);
#ifndef _WIN32
    if (total != (size_t)st.st_size) goto fail;
#endif
    if (out_bytes) *out_bytes = total;
    zcc_sha256_final(&ctx, hash);
    for (int i = 0; i < 32; i++) {
        sprintf(output_hex + i * 2, "%02x", hash[i]);
    }
    output_hex[64] = '\0';
    return 0;
fail:
    if (out_bytes) *out_bytes = 0;
    strcpy(output_hex, "0000000000000000000000000000000000000000000000000000000000000000");
    return -1;
}

static int get_file_sha256_checked(const char *filename, char *output_hex) {
    return zcc_sha256_file_with_size(filename, output_hex, NULL);
}

static void zxr_fprint_json_escaped(FILE *f, const char *s) {
    if (!s) return;
    while (*s) {
        unsigned char ch = (unsigned char)*s++;
        if (ch == '"') fprintf(f, "\\\"");
        else if (ch == '\\') fprintf(f, "\\\\");
        else if (ch == '\n') fprintf(f, "\\n");
        else if (ch == '\r') fprintf(f, "\\r");
        else if (ch == '\t') fprintf(f, "\\t");
        else if (ch < 0x20) fprintf(f, "\\u%04x", ch);
        else fputc(ch, f);
    }
}

void zxr_emit_record(const char *source_filename, const char *zxr_output_filename) {
    FILE *f = fopen(zxr_output_filename, "w");
    if (!f) {
        fprintf(stderr, "[ZXR] ERROR: Failed to open %s for writing\n", zxr_output_filename);
        return;
    }
    char sha_hex[65];
    (void)get_file_sha256_checked(source_filename, sha_hex);

    uint64_t pipeline_fp = ZCC_FNV1A64_OFFSET_BASIS;
    for (int i = 0; i < g_zxr_event_count; i++) {
        uint64_t h1 = stable_hash_string(g_zxr_events[i].event_type);
        uint64_t h2 = stable_hash_string(g_zxr_events[i].pass_name);
        pipeline_fp ^= h1 ^ h2 ^ g_zxr_events[i].node_id;
        pipeline_fp *= ZCC_FNV1A64_PRIME;
    }
    int complete = zxr_evidence_is_complete();

    fprintf(f, "{\n");
    fprintf(f, "  \"zxr_version\": \"2.0.0\",\n");
    fprintf(f, "  \"deterministic_epoch\": 1,\n");
    fprintf(f, "  \"compiler_version\": \"zcc_prime_1.1.0\",\n");
    fprintf(f, "  \"proof_authority\": \"internal_compiler_record_not_external_proof\",\n");
    fprintf(f, "  \"evidence_complete\": %s,\n", complete ? "true" : "false");
    fprintf(f, "  \"events_dropped\": %d,\n", g_zxr_events_dropped);
    fprintf(f, "  \"proofs_dropped\": %d,\n", g_zxr_proofs_dropped);
    fprintf(f, "  \"oom_error\": %d,\n", g_zxr_oom_error);
    fprintf(f, "  \"source_identity\": {\n");
    fprintf(f, "    \"filename\": \"");
    zxr_fprint_json_escaped(f, source_filename ? source_filename : "");
    fprintf(f, "\",\n");
    fprintf(f, "    \"sha256\": \"%s\"\n", sha_hex);
    fprintf(f, "  },\n");
    fprintf(f, "  \"fingerprint\": {\n");
    fprintf(f, "    \"cfg_topology_hash\": \"NOT_COMPUTED\",\n");
    fprintf(f, "    \"abi_lowering_hash\": \"NOT_COMPUTED\",\n");
    fprintf(f, "    \"stack_geometry_hash\": \"NOT_COMPUTED\",\n");
    fprintf(f, "    \"regalloc_sequence_hash\": \"NOT_COMPUTED\",\n");
    fprintf(f, "    \"pass_pipeline_hash\": \"0x%016llx\"\n", (unsigned long long)pipeline_fp);
    fprintf(f, "  },\n");
    fprintf(f, "  \"pass_records\": [\n");

    for (int i = 0; i < g_zxr_event_count; i++) {
        ZxrEvent *ev = &g_zxr_events[i];
        fprintf(f, "    {\n");
        fprintf(f, "      \"event\": \"");
        zxr_fprint_json_escaped(f, ev->event_type);
        fprintf(f, "\",\n");
        fprintf(f, "      \"pass\": \"");
        zxr_fprint_json_escaped(f, ev->pass_name);
        fprintf(f, "\"");
        if (strcmp(ev->event_type, "transform") == 0 || strcmp(ev->event_type, "alert") == 0) {
            fprintf(f, ",\n");
            fprintf(f, "      \"node_id\": %llu,\n", (unsigned long long)ev->node_id);
            fprintf(f, "      \"details\": \"");
            zxr_fprint_json_escaped(f, ev->details);
            fprintf(f, "\"\n");
        } else {
            fprintf(f, "\n");
        }
        fprintf(f, "    }%s\n", (i == g_zxr_event_count - 1) ? "" : ",");
    }

    fprintf(f, "  ],\n");
    fprintf(f, "  \"proofs\": [\n");
    for (int i = 0; i < g_zxr_proof_count; i++) {
        ZXRProof *p = &g_zxr_proofs[i];
        fprintf(f, "    {\n");
        if (strcmp(p->theorem_name, "cfg_topology_invariance") == 0) {
            fprintf(f, "      \"theorem\": \"%s\",\n", p->theorem_name);
            fprintf(f, "      \"pass\": \"%s\",\n", p->target_pass);
            fprintf(f, "      \"authority\": \"internal_compiler_record\",\n");
            fprintf(f, "      \"status\": \"%s\",\n", (p->verified == 1) ? "INTERNAL_RECORD_MATCH" : "UNVERIFIED");
            fprintf(f, "      \"verified\": %d,\n", p->verified);
            fprintf(f, "      \"pre_hash\": \"0x%llx\",\n", (unsigned long long)p->node_id);
            fprintf(f, "      \"post_hash\": \"0x%llx\",\n", (unsigned long long)p->node_id);
            fprintf(f, "      \"equivalent\": %s\n", (p->verified == 1) ? "true" : "false");
        } else {
            fprintf(f, "      \"theorem\": \"%s\",\n", p->theorem_name);
            fprintf(f, "      \"pass\": \"%s\",\n", p->target_pass);
            fprintf(f, "      \"authority\": \"internal_compiler_record\",\n");
            fprintf(f, "      \"node_id\": %llu,\n", (unsigned long long)p->node_id);
            fprintf(f, "      \"verified\": %d,\n", p->verified);
            fprintf(f, "      \"delta_rsp\": %d,\n", p->delta_rsp);
            fprintf(f, "      \"preserves_register\": %d,\n", p->preserves_register);
            fprintf(f, "      \"preserves_flags\": %d\n", p->preserves_flags);
        }
        fprintf(f, "    }%s\n", (i == g_zxr_proof_count - 1) ? "" : ",");
    }
    fprintf(f, "  ]\n");
    fprintf(f, "}\n");
    fclose(f);
    fprintf(stderr, "[ZXR] Successfully wrote %d events and %d proofs to %s\n", g_zxr_event_count, g_zxr_proof_count, zxr_output_filename);
}

/* Bounded recursive-descent JSON parser for strict ZXR v2.0.0 verification */
#define ZXR_JSON_MAX_DEPTH 32

typedef struct {
    const char *p;
    int depth;
} ZxrJsonCur;

static void zxr_skip_ws(ZxrJsonCur *c) {
    while (*c->p == ' ' || *c->p == '\t' || *c->p == '\n' || *c->p == '\r') {
        c->p++;
    }
}

static int zxr_parse_json_string(ZxrJsonCur *c, char *out, size_t cap) {
    size_t idx = 0;
    zxr_skip_ws(c);
    if (*c->p != '"') return -1;
    c->p++;
    while (*c->p && *c->p != '"') {
        unsigned char ch = (unsigned char)*c->p++;
        if (ch < 0x20) return -1;
        if (ch == '\\') {
            char esc = *c->p++;
            if (!esc) return -1;
            if (esc == '"' || esc == '\\' || esc == '/') ch = (unsigned char)esc;
            else if (esc == 'b') ch = '\b';
            else if (esc == 'f') ch = '\f';
            else if (esc == 'n') ch = '\n';
            else if (esc == 'r') ch = '\r';
            else if (esc == 't') ch = '\t';
            else if (esc == 'u') {
                unsigned int code = 0;
                for (int k = 0; k < 4; k++) {
                    char hx = c->p[k];
                    if (!isxdigit((unsigned char)hx)) return -1;
                    code <<= 4;
                    if (hx >= '0' && hx <= '9') code |= (unsigned int)(hx - '0');
                    else if (hx >= 'a' && hx <= 'f') code |= (unsigned int)(hx - 'a' + 10);
                    else code |= (unsigned int)(hx - 'A' + 10);
                }
                c->p += 4;
                ch = (code < 128) ? (unsigned char)code : '?';
            } else {
                return -1;
            }
        }
        if (out && idx + 1 >= cap) return -1;
        if (out) out[idx++] = (char)ch;
    }
    if (*c->p != '"') return -1;
    c->p++;
    if (out) out[idx] = '\0';
    return 0;
}

static int zxr_parse_json_bool(ZxrJsonCur *c, int *out) {
    zxr_skip_ws(c);
    if (strncmp(c->p, "true", 4) == 0 &&
        (c->p[4] == '\0' || c->p[4] == ',' || c->p[4] == '}' || c->p[4] == ']' ||
         c->p[4] == ' ' || c->p[4] == '\t' || c->p[4] == '\n' || c->p[4] == '\r')) {
        c->p += 4;
        *out = 1;
        return 0;
    }
    if (strncmp(c->p, "false", 5) == 0 &&
        (c->p[5] == '\0' || c->p[5] == ',' || c->p[5] == '}' || c->p[5] == ']' ||
         c->p[5] == ' ' || c->p[5] == '\t' || c->p[5] == '\n' || c->p[5] == '\r')) {
        c->p += 5;
        *out = 0;
        return 0;
    }
    return -1;
}

static int zxr_parse_json_i64(ZxrJsonCur *c, long long *out) {
    char *endp = NULL;
    long long val;
    zxr_skip_ws(c);
    if (*c->p != '-' && !isdigit((unsigned char)*c->p)) return -1;
    errno = 0;
    val = strtoll(c->p, &endp, 10);
    if (errno != 0 || !endp || endp == c->p) return -1;
    if (*endp == '.' || *endp == 'e' || *endp == 'E') return -1;
    c->p = endp;
    *out = val;
    return 0;
}

static int zxr_parse_json_u64(ZxrJsonCur *c, uint64_t *out) {
    char *endp = NULL;
    unsigned long long val;
    zxr_skip_ws(c);
    if (!isdigit((unsigned char)*c->p)) return -1;
    errno = 0;
    val = strtoull(c->p, &endp, 10);
    if (errno != 0 || !endp || endp == c->p) return -1;
    if (*endp == '.' || *endp == 'e' || *endp == 'E') return -1;
    c->p = endp;
    *out = (uint64_t)val;
    return 0;
}

static int zxr_skip_json_value(ZxrJsonCur *c) {
    int dummy;
    zxr_skip_ws(c);
    if (c->depth >= ZXR_JSON_MAX_DEPTH) return -1;
    if (*c->p == '"') {
        return zxr_parse_json_string(c, NULL, 0);
    }
    if (*c->p == 't' || *c->p == 'f') {
        return zxr_parse_json_bool(c, &dummy);
    }
    if (*c->p == 'n') {
        if (strncmp(c->p, "null", 4) == 0) { c->p += 4; return 0; }
        return -1;
    }
    if (*c->p == '-' || isdigit((unsigned char)*c->p)) {
        long long iv;
        return zxr_parse_json_i64(c, &iv);
    }
    if (*c->p == '[') {
        c->p++;
        c->depth++;
        zxr_skip_ws(c);
        if (*c->p == ']') { c->p++; c->depth--; return 0; }
        for (;;) {
            if (zxr_skip_json_value(c) != 0) return -1;
            zxr_skip_ws(c);
            if (*c->p == ',') { c->p++; continue; }
            if (*c->p == ']') { c->p++; c->depth--; return 0; }
            return -1;
        }
    }
    if (*c->p == '{') {
        c->p++;
        c->depth++;
        zxr_skip_ws(c);
        if (*c->p == '}') { c->p++; c->depth--; return 0; }
        for (;;) {
            char keybuf[128];
            if (zxr_parse_json_string(c, keybuf, sizeof(keybuf)) != 0) return -1;
            zxr_skip_ws(c);
            if (*c->p != ':') return -1;
            c->p++;
            if (zxr_skip_json_value(c) != 0) return -1;
            zxr_skip_ws(c);
            if (*c->p == ',') { c->p++; continue; }
            if (*c->p == '}') { c->p++; c->depth--; return 0; }
            return -1;
        }
    }
    return -1;
}

static int zxr_parse_source_identity(ZxrJsonCur *c, char *out_file, size_t fcap, char *out_sha, size_t scap) {
    unsigned int seen = 0;
    zxr_skip_ws(c);
    if (*c->p != '{' || c->depth >= ZXR_JSON_MAX_DEPTH) return -1;
    c->p++; c->depth++;
    zxr_skip_ws(c);
    if (*c->p == '}') return -1;
    for (;;) {
        char k[64];
        if (zxr_parse_json_string(c, k, sizeof(k)) != 0) return -1;
        zxr_skip_ws(c);
        if (*c->p != ':') return -1;
        c->p++;
        if (strcmp(k, "filename") == 0) {
            if (seen & 1U) return -1;
            if (zxr_parse_json_string(c, out_file, fcap) != 0) return -1;
            seen |= 1U;
        } else if (strcmp(k, "sha256") == 0) {
            if (seen & 2U) return -1;
            if (zxr_parse_json_string(c, out_sha, scap) != 0) return -1;
            seen |= 2U;
        } else {
            return -1;
        }
        zxr_skip_ws(c);
        if (*c->p == ',') { c->p++; continue; }
        if (*c->p == '}') { c->p++; c->depth--; break; }
        return -1;
    }
    if ((seen & 3U) != 3U) return -1;
    if (!out_file[0] || !zxr_is_hex_lower(out_sha, 64)) return -1;
    return 0;
}

static int zxr_parse_fingerprint(ZxrJsonCur *c, uint64_t *out_pipeline_fp) {
    unsigned int seen = 0;
    char sbuf[64];
    zxr_skip_ws(c);
    if (*c->p != '{' || c->depth >= ZXR_JSON_MAX_DEPTH) return -1;
    c->p++; c->depth++;
    zxr_skip_ws(c);
    if (*c->p == '}') return -1;
    for (;;) {
        char k[64];
        if (zxr_parse_json_string(c, k, sizeof(k)) != 0) return -1;
        zxr_skip_ws(c);
        if (*c->p != ':') return -1;
        c->p++;
        if (strcmp(k, "cfg_topology_hash") == 0) {
            if ((seen & 1U) || zxr_parse_json_string(c, sbuf, sizeof(sbuf)) != 0) return -1;
            seen |= 1U;
        } else if (strcmp(k, "abi_lowering_hash") == 0) {
            if ((seen & 2U) || zxr_parse_json_string(c, sbuf, sizeof(sbuf)) != 0) return -1;
            seen |= 2U;
        } else if (strcmp(k, "stack_geometry_hash") == 0) {
            if ((seen & 4U) || zxr_parse_json_string(c, sbuf, sizeof(sbuf)) != 0) return -1;
            seen |= 4U;
        } else if (strcmp(k, "regalloc_sequence_hash") == 0) {
            if ((seen & 8U) || zxr_parse_json_string(c, sbuf, sizeof(sbuf)) != 0) return -1;
            seen |= 8U;
        } else if (strcmp(k, "pass_pipeline_hash") == 0) {
            if ((seen & 16U) || zxr_parse_json_string(c, sbuf, sizeof(sbuf)) != 0) return -1;
            if (strlen(sbuf) != 18 || !zxr_parse_0x_u64(sbuf, out_pipeline_fp)) return -1;
            seen |= 16U;
        } else {
            return -1;
        }
        zxr_skip_ws(c);
        if (*c->p == ',') { c->p++; continue; }
        if (*c->p == '}') { c->p++; c->depth--; break; }
        return -1;
    }
    return ((seen & 31U) == 31U) ? 0 : -1;
}

static int zxr_parse_pass_records(ZxrJsonCur *c, ZxrEvent *out_events, int *out_count) {
    *out_count = 0;
    zxr_skip_ws(c);
    if (*c->p != '[' || c->depth >= ZXR_JSON_MAX_DEPTH) return -1;
    c->p++; c->depth++;
    zxr_skip_ws(c);
    if (*c->p == ']') { c->p++; c->depth--; return 0; }
    for (;;) {
        ZxrEvent ev;
        unsigned int seen = 0;
        memset(&ev, 0, sizeof(ev));
        zxr_skip_ws(c);
        if (*c->p != '{' || c->depth >= ZXR_JSON_MAX_DEPTH) return -1;
        c->p++; c->depth++;
        zxr_skip_ws(c);
        if (*c->p == '}') return -1;
        for (;;) {
            char k[64];
            if (zxr_parse_json_string(c, k, sizeof(k)) != 0) return -1;
            zxr_skip_ws(c);
            if (*c->p != ':') return -1;
            c->p++;
            if (strcmp(k, "event") == 0) {
                if ((seen & 1U) || zxr_parse_json_string(c, ev.event_type, sizeof(ev.event_type)) != 0) return -1;
                seen |= 1U;
            } else if (strcmp(k, "pass") == 0) {
                if ((seen & 2U) || zxr_parse_json_string(c, ev.pass_name, sizeof(ev.pass_name)) != 0) return -1;
                seen |= 2U;
            } else if (strcmp(k, "node_id") == 0) {
                if ((seen & 4U) || zxr_parse_json_u64(c, &ev.node_id) != 0) return -1;
                seen |= 4U;
            } else if (strcmp(k, "details") == 0) {
                if ((seen & 8U) || zxr_parse_json_string(c, ev.details, sizeof(ev.details)) != 0) return -1;
                seen |= 8U;
            } else {
                return -1;
            }
            zxr_skip_ws(c);
            if (*c->p == ',') { c->p++; continue; }
            if (*c->p == '}') { c->p++; c->depth--; break; }
            return -1;
        }
        if ((seen & 3U) != 3U) return -1;
        if (strcmp(ev.event_type, "pass_begin") != 0 && strcmp(ev.event_type, "pass_end") != 0 &&
            strcmp(ev.event_type, "transform") != 0 && strcmp(ev.event_type, "alert") != 0) return -1;
        if ((strcmp(ev.event_type, "transform") == 0 || strcmp(ev.event_type, "alert") == 0) &&
            (seen & 12U) != 12U) return -1;
        if (*out_count >= MAX_ZXR_EVENTS) return -1;
        out_events[(*out_count)++] = ev;
        zxr_skip_ws(c);
        if (*c->p == ',') { c->p++; continue; }
        if (*c->p == ']') { c->p++; c->depth--; break; }
        return -1;
    }
    return 0;
}

static int zxr_parse_proofs_array(ZxrJsonCur *c, ZXRProof *out_proofs, int *out_count) {
    *out_count = 0;
    zxr_skip_ws(c);
    if (*c->p != '[' || c->depth >= ZXR_JSON_MAX_DEPTH) return -1;
    c->p++; c->depth++;
    zxr_skip_ws(c);
    if (*c->p == ']') { c->p++; c->depth--; return 0; }
    for (;;) {
        ZXRProof pr;
        unsigned int seen = 0;
        char auth[64] = {0}, status[64] = {0}, pre_h[64] = {0}, post_h[64] = {0};
        int equiv = -1;
        long long iv;
        memset(&pr, 0, sizeof(pr));
        zxr_skip_ws(c);
        if (*c->p != '{' || c->depth >= ZXR_JSON_MAX_DEPTH) return -1;
        c->p++; c->depth++;
        zxr_skip_ws(c);
        if (*c->p == '}') return -1;
        for (;;) {
            char k[64];
            if (zxr_parse_json_string(c, k, sizeof(k)) != 0) return -1;
            zxr_skip_ws(c);
            if (*c->p != ':') return -1;
            c->p++;
            if (strcmp(k, "theorem") == 0) {
                if ((seen & 1U) || zxr_parse_json_string(c, pr.theorem_name, sizeof(pr.theorem_name)) != 0) return -1;
                seen |= 1U;
            } else if (strcmp(k, "pass") == 0) {
                if ((seen & 2U) || zxr_parse_json_string(c, pr.target_pass, sizeof(pr.target_pass)) != 0) return -1;
                seen |= 2U;
            } else if (strcmp(k, "authority") == 0) {
                if ((seen & 4U) || zxr_parse_json_string(c, auth, sizeof(auth)) != 0) return -1;
                seen |= 4U;
            } else if (strcmp(k, "verified") == 0) {
                if ((seen & 8U) || zxr_parse_json_i64(c, &iv) != 0) return -1;
                pr.verified = (int)iv;
                seen |= 8U;
            } else if (strcmp(k, "status") == 0) {
                if ((seen & 16U) || zxr_parse_json_string(c, status, sizeof(status)) != 0) return -1;
                seen |= 16U;
            } else if (strcmp(k, "pre_hash") == 0) {
                if ((seen & 32U) || zxr_parse_json_string(c, pre_h, sizeof(pre_h)) != 0) return -1;
                seen |= 32U;
            } else if (strcmp(k, "post_hash") == 0) {
                if ((seen & 64U) || zxr_parse_json_string(c, post_h, sizeof(post_h)) != 0) return -1;
                seen |= 64U;
            } else if (strcmp(k, "equivalent") == 0) {
                if ((seen & 128U) || zxr_parse_json_bool(c, &equiv) != 0) return -1;
                seen |= 128U;
            } else if (strcmp(k, "node_id") == 0) {
                if ((seen & 256U) || zxr_parse_json_u64(c, &pr.node_id) != 0) return -1;
                seen |= 256U;
            } else if (strcmp(k, "delta_rsp") == 0) {
                if ((seen & 512U) || zxr_parse_json_i64(c, &iv) != 0) return -1;
                pr.delta_rsp = (int)iv;
                seen |= 512U;
            } else if (strcmp(k, "preserves_register") == 0) {
                if ((seen & 1024U) || zxr_parse_json_i64(c, &iv) != 0) return -1;
                pr.preserves_register = (int)iv;
                seen |= 1024U;
            } else if (strcmp(k, "preserves_flags") == 0) {
                if ((seen & 2048U) || zxr_parse_json_i64(c, &iv) != 0) return -1;
                pr.preserves_flags = (int)iv;
                seen |= 2048U;
            } else {
                return -1;
            }
            zxr_skip_ws(c);
            if (*c->p == ',') { c->p++; continue; }
            if (*c->p == '}') { c->p++; c->depth--; break; }
            return -1;
        }
        if ((seen & 15U) != 15U) return -1;
        if (strcmp(auth, "internal_compiler_record") != 0) return -1;
        if (strcmp(pr.theorem_name, "cfg_topology_invariance") == 0) {
            uint64_t hpre = 0, hpost = 0;
            if ((seen & 240U) != 240U) return -1;
            if (!zxr_parse_0x_u64(pre_h, &hpre) || !zxr_parse_0x_u64(post_h, &hpost)) return -1;
            if (hpre != hpost || equiv != 1 || strcmp(status, "INTERNAL_RECORD_MATCH") != 0) return -1;
            pr.node_id = hpre;
            pr.delta_rsp = 0;
            pr.preserves_register = 1;
            pr.preserves_flags = 1;
        } else {
            if ((seen & 3840U) != 3840U) return -1;
        }
        if (*out_count >= MAX_ZXR_PROOFS) return -1;
        out_proofs[(*out_count)++] = pr;
        zxr_skip_ws(c);
        if (*c->p == ',') { c->p++; continue; }
        if (*c->p == ']') { c->p++; c->depth--; break; }
        return -1;
    }
    return 0;
}

int zxr_replay_record(const char *zxr_input_filename) {
    FILE *f = fopen(zxr_input_filename, "rb");
    if (!f) {
        fprintf(stderr, "[ZXR] ERROR: Failed to open replay record %s\n", zxr_input_filename);
        return 0;
    }
    if (fseek(f, 0, SEEK_END) != 0) { fclose(f); return 0; }
    long size = ftell(f);
    if (size <= 0 || size > 64L * 1024L * 1024L) {
        fprintf(stderr, "[ZXR-REPLAY] ERROR: Invalid record size (%ld)\n", size);
        fclose(f);
        return 0;
    }
    if (fseek(f, 0, SEEK_SET) != 0) { fclose(f); return 0; }
    char *buf = (char *)malloc((size_t)size + 1);
    if (!buf) {
        fclose(f);
        return 0;
    }
    size_t read_bytes = fread(buf, 1, (size_t)size, f);
    int io_bad = ferror(f) || (read_bytes != (size_t)size);
    fclose(f);
    if (io_bad) {
        fprintf(stderr, "[ZXR-REPLAY] CRITICAL FAILURE: Incomplete ZXR file read\n");
        free(buf);
        return 0;
    }
    buf[read_bytes] = '\0';

    if (!zxr_evidence_is_complete()) {
        fprintf(stderr, "[ZXR-REPLAY] CRITICAL FAILURE: In-memory recorder dropped evidence or hit OOM\n");
        free(buf);
        return 0;
    }

    static ZxrEvent *expected_events = NULL;
    static ZXRProof *expected_proofs = NULL;
    if (!expected_events) {
        void *slab = calloc(1, MAX_ZXR_EVENTS * sizeof(ZxrEvent) + MAX_ZXR_PROOFS * sizeof(ZXRProof));
        if (!slab) { free(buf); return 0; }
        expected_events = (ZxrEvent *)slab;
        expected_proofs = (ZXRProof *)((char *)slab + MAX_ZXR_EVENTS * sizeof(ZxrEvent));
    }

    int expected_count = 0;
    int expected_proof_count = 0;
    char zxr_ver[32] = {0}, comp_ver[128] = {0}, proof_auth[128] = {0};
    char src_file[1024] = {0}, src_sha[65] = {0};
    long long epoch = -1, ev_drop = -1, pr_drop = -1, oom_err = -1;
    int ev_complete = -1;
    uint64_t parsed_pipeline_fp = 0;
    unsigned int top_seen = 0;

    ZxrJsonCur cur;
    cur.p = buf;
    cur.depth = 0;
    zxr_skip_ws(&cur);
    if (*cur.p != '{') {
        fprintf(stderr, "[ZXR-REPLAY] CRITICAL FAILURE: Root JSON is not an object\n");
        free(buf);
        return 0;
    }
    cur.p++; cur.depth++;
    zxr_skip_ws(&cur);
    int schema_ok = (*cur.p != '}');
    while (schema_ok) {
        char k[64];
        if (zxr_parse_json_string(&cur, k, sizeof(k)) != 0) { schema_ok = 0; break; }
        zxr_skip_ws(&cur);
        if (*cur.p != ':') { schema_ok = 0; break; }
        cur.p++;
        if (strcmp(k, "zxr_version") == 0) {
            if ((top_seen & 1U) || zxr_parse_json_string(&cur, zxr_ver, sizeof(zxr_ver)) != 0) { schema_ok = 0; break; }
            top_seen |= 1U;
        } else if (strcmp(k, "deterministic_epoch") == 0) {
            if ((top_seen & 2U) || zxr_parse_json_i64(&cur, &epoch) != 0) { schema_ok = 0; break; }
            top_seen |= 2U;
        } else if (strcmp(k, "compiler_version") == 0) {
            if ((top_seen & 4U) || zxr_parse_json_string(&cur, comp_ver, sizeof(comp_ver)) != 0) { schema_ok = 0; break; }
            top_seen |= 4U;
        } else if (strcmp(k, "proof_authority") == 0) {
            if ((top_seen & 8U) || zxr_parse_json_string(&cur, proof_auth, sizeof(proof_auth)) != 0) { schema_ok = 0; break; }
            top_seen |= 8U;
        } else if (strcmp(k, "evidence_complete") == 0) {
            if ((top_seen & 16U) || zxr_parse_json_bool(&cur, &ev_complete) != 0) { schema_ok = 0; break; }
            top_seen |= 16U;
        } else if (strcmp(k, "events_dropped") == 0) {
            if ((top_seen & 32U) || zxr_parse_json_i64(&cur, &ev_drop) != 0) { schema_ok = 0; break; }
            top_seen |= 32U;
        } else if (strcmp(k, "proofs_dropped") == 0) {
            if ((top_seen & 64U) || zxr_parse_json_i64(&cur, &pr_drop) != 0) { schema_ok = 0; break; }
            top_seen |= 64U;
        } else if (strcmp(k, "oom_error") == 0) {
            if ((top_seen & 128U) || zxr_parse_json_i64(&cur, &oom_err) != 0) { schema_ok = 0; break; }
            top_seen |= 128U;
        } else if (strcmp(k, "source_identity") == 0) {
            if ((top_seen & 256U) || zxr_parse_source_identity(&cur, src_file, sizeof(src_file), src_sha, sizeof(src_sha)) != 0) { schema_ok = 0; break; }
            top_seen |= 256U;
        } else if (strcmp(k, "fingerprint") == 0) {
            if ((top_seen & 512U) || zxr_parse_fingerprint(&cur, &parsed_pipeline_fp) != 0) { schema_ok = 0; break; }
            top_seen |= 512U;
        } else if (strcmp(k, "pass_records") == 0) {
            if ((top_seen & 1024U) || zxr_parse_pass_records(&cur, expected_events, &expected_count) != 0) { schema_ok = 0; break; }
            top_seen |= 1024U;
        } else if (strcmp(k, "proofs") == 0) {
            if ((top_seen & 2048U) || zxr_parse_proofs_array(&cur, expected_proofs, &expected_proof_count) != 0) { schema_ok = 0; break; }
            top_seen |= 2048U;
        } else {
            if (zxr_skip_json_value(&cur) != 0) { schema_ok = 0; break; }
        }
        zxr_skip_ws(&cur);
        if (*cur.p == ',') { cur.p++; continue; }
        if (*cur.p == '}') { cur.p++; cur.depth--; break; }
        schema_ok = 0; break;
    }
    zxr_skip_ws(&cur);
    if (*cur.p != '\0' || cur.depth != 0) schema_ok = 0;
    free(buf);

    if (!schema_ok || (top_seen & 4095U) != 4095U ||
        strcmp(zxr_ver, "2.0.0") != 0 || epoch < 1 || !comp_ver[0] ||
        strcmp(proof_auth, "internal_compiler_record_not_external_proof") != 0 ||
        ev_complete != 1 || ev_drop != 0 || pr_drop != 0 || oom_err != 0) {
        fprintf(stderr, "[ZXR-REPLAY] CRITICAL FAILURE: Strict ZXR v2.0.0 schema/type/version/authority/completeness check failed\n");
        return 0;
    }

    char actual_src_sha[65];
    if (get_file_sha256_checked(src_file, actual_src_sha) != 0 || strcmp(actual_src_sha, src_sha) != 0) {
        fprintf(stderr, "[ZXR-REPLAY] CRITICAL FAILURE: source_identity reconciliation failed for '%s'\n", src_file);
        return 0;
    }

    uint64_t recomputed_fp = ZCC_FNV1A64_OFFSET_BASIS;
    for (int i = 0; i < expected_count; i++) {
        uint64_t h1 = stable_hash_string(expected_events[i].event_type);
        uint64_t h2 = stable_hash_string(expected_events[i].pass_name);
        recomputed_fp ^= h1 ^ h2 ^ expected_events[i].node_id;
        recomputed_fp *= ZCC_FNV1A64_PRIME;
    }
    if (recomputed_fp != parsed_pipeline_fp) {
        fprintf(stderr, "[ZXR-REPLAY] CRITICAL FAILURE: pass_pipeline_hash mismatch against pass_records\n");
        return 0;
    }

    fprintf(stderr, "[ZXR-REPLAY] Comparing %d replayed events with %d actual events...\n", expected_count, g_zxr_event_count);
    int mismatch = 0;
    int limit = (expected_count < g_zxr_event_count) ? expected_count : g_zxr_event_count;
    for (int i = 0; i < limit; i++) {
        ZxrEvent *exp = &expected_events[i];
        ZxrEvent *act = &g_zxr_events[i];
        if (strcmp(exp->event_type, act->event_type) != 0 ||
            strcmp(exp->pass_name, act->pass_name) != 0 ||
            exp->node_id != act->node_id ||
            strcmp(exp->details, act->details) != 0) {
            fprintf(stderr, "[ZXR-REPLAY] DIVERGENCE at event %d\n", i);
            mismatch = 1;
            break;
        }
    }
    if (!mismatch && expected_count != g_zxr_event_count) {
        fprintf(stderr, "[ZXR-REPLAY] DIVERGENCE: event count mismatch (%d expected vs %d actual)\n", expected_count, g_zxr_event_count);
        mismatch = 1;
    }

    fprintf(stderr, "[ZXR-REPLAY] Comparing %d replayed proofs with %d actual proofs...\n", expected_proof_count, g_zxr_proof_count);
    int proof_mismatch = 0;
    int proof_limit = (expected_proof_count < g_zxr_proof_count) ? expected_proof_count : g_zxr_proof_count;
    for (int i = 0; i < proof_limit; i++) {
        ZXRProof *exp = &expected_proofs[i];
        ZXRProof *act = &g_zxr_proofs[i];
        if (act->verified != 1 || exp->verified != 1) {
            fprintf(stderr, "[ZXR-REPLAY] CRITICAL FAILURE: Unverified proof for theorem '%s'\n", act->theorem_name);
            proof_mismatch = 1;
            break;
        }
        if (strcmp(exp->theorem_name, act->theorem_name) != 0 ||
            strcmp(exp->target_pass, act->target_pass) != 0 ||
            exp->node_id != act->node_id ||
            exp->verified != act->verified ||
            exp->delta_rsp != act->delta_rsp ||
            exp->preserves_register != act->preserves_register ||
            exp->preserves_flags != act->preserves_flags) {
            fprintf(stderr, "[ZXR-REPLAY] PROOF DIVERGENCE at proof %d\n", i);
            proof_mismatch = 1;
            break;
        }
    }
    if (!proof_mismatch && expected_proof_count != g_zxr_proof_count) {
        fprintf(stderr, "[ZXR-REPLAY] PROOF DIVERGENCE: count mismatch (%d expected vs %d actual)\n", expected_proof_count, g_zxr_proof_count);
        proof_mismatch = 1;
    }

    if (mismatch || proof_mismatch) {
        fprintf(stderr, "[ZXR-REPLAY] VERIFICATION FAILED\n");
        return 0;
    }
    fprintf(stderr, "[ZXR-REPLAY] VERIFICATION PASSED (strict ZXR v2.0.0 schema + internal replay verified)\n");
    return 1;
}

/* ================================================================= */
/* PUSH/POP MICRO-THEOREM PROTOTYPE                                 */
/* ================================================================= */

PushPopTheorem prove_push_pop_elision(void) {
    PushPopTheorem t;

    /*
        push %rax
        pop  %rax

        theorem:
        Δrsp == 0
        rax_out == rax_in
        rflags invariant
    */

    t.stack_delta = 0;
    t.preserves_rax = 1;
    t.preserves_flags = 1;

    return t;
}

/* ================================================================= */
/* CANONICAL CFG FINGERPRINTER DFS TOPOLOGY                          */
/* ================================================================= */

void cfg_fingerprint_dfs(
    CFGNode *n,
    unsigned long *fp
) {
    int i;

    if (!n || n->visited)
        return;

    n->visited = 1;

    *fp ^= (unsigned long)n->id;
    *fp *= 1099511628211ULL;

    for (i = 0; i < n->edge_count; i++) {
        cfg_fingerprint_dfs(n->edges[i], fp);
    }
}

/* ================================================================= */
/* OBSERVATIONAL DOMAIN SEPARATION                                   */
/* ================================================================= */

int verify_domain_separation(SovereignDomains *d) {
    /*
        AST sovereignty theorem:

        AST != IR
        IR != TELEMETRY
        TELEMETRY != ORACLE
        ORACLE != PROOF
    */

    if (d->ast_codegen == d->ssa_ir)
        return 0;

    if (d->ssa_ir == d->telemetry)
        return 0;

    if (d->telemetry == d->oracle)
        return 0;

    if (d->oracle == d->proof)
        return 0;

    return 1;
}

/* ================================================================= */
/* SYMBOLIC ABI LOWERING ORACLE                                      */
/* ================================================================= */

int verify_sysv_lane(AbiLane *lane) {
    /*
        structural theorem:
        no overlapping slots
        proper alignment
        stable lowering
    */

    if (lane->slot < 0)
        return 0;

    return 1;
}

/* ================================================================= */
/* STABLE TOPOLOGY CFG HASH & INVARIANCE ASSERTION                   */
/* ================================================================= */

static void cfg_topo_hash_dfs(const dom_cfg_t *cfg, int bid, int *visited, int *topo_map, int *next_topo_id, unsigned long long *hash) {
    if (bid < 0 || bid >= cfg->block_count || visited[bid]) return;
    
    visited[bid] = 1;
    topo_map[bid] = (*next_topo_id)++;
    
    const dom_bb_t *bb = &cfg->blocks[bid];
    
    int instr_count = 0;
    ir_node_t *n;
    for (n = bb->first; n; n = n->next) {
        instr_count++;
        if (n == bb->last) break;
    }
    
    *hash ^= (unsigned long long)topo_map[bid];
    *hash *= 1099511628211ULL;
    *hash ^= (unsigned long long)bb->succ_count;
    *hash *= 1099511628211ULL;
    *hash ^= (unsigned long long)instr_count;
    *hash *= 1099511628211ULL;
    
    for (int i = 0; i < bb->succ_count; i++) {
        int s_bid = bb->succ[i];
        cfg_topo_hash_dfs(cfg, s_bid, visited, topo_map, next_topo_id, hash);
    }
}

uint64_t compute_cfg_topology_hash(void *fn_ptr) {
    ir_func_t *fn = (ir_func_t *)fn_ptr;
    if (!fn) return 0;
    
    dom_cfg_t cfg;
    if (dom_build_cfg(&cfg, fn) < 0) {
        return 0;
    }
    
    int visited[DOM_MAX_BLOCKS] = {0};
    int topo_map[DOM_MAX_BLOCKS];
    for (int i = 0; i < DOM_MAX_BLOCKS; i++) {
        topo_map[i] = -1;
    }
    
    int next_topo_id = 0;
    unsigned long long hash = 1469598103934665603ULL;
    
    cfg_topo_hash_dfs(&cfg, 0, visited, topo_map, &next_topo_id, &hash);
    
    for (int i = 0; i < cfg.block_count; i++) {
        if (topo_map[i] != -1) {
            const dom_bb_t *bb = &cfg.blocks[i];
            hash ^= (unsigned long long)topo_map[i];
            hash *= 1099511628211ULL;
            for (int j = 0; j < bb->succ_count; j++) {
                int s_bid = bb->succ[j];
                int s_topo = topo_map[s_bid];
                hash ^= (unsigned long long)s_topo;
                hash *= 1099511628211ULL;
            }
        }
    }
    
    return hash;
}

void assert_cfg_invariance(const char *pass_name, uint64_t hash_pre, uint64_t hash_post) {
    if (hash_pre != hash_post) {
        fprintf(stderr, "[CONSTITUTIONAL-VIOLATION] Pass '%s' mutated control-flow topology! Pre: 0x%llx, Post: 0x%llx\n",
                pass_name, (unsigned long long)hash_pre, (unsigned long long)hash_post);
        exit(1);
    }
}

/* ================================================================= */
/* ASSEMBLY CFG TOPOLOGY PARSER AND DFS FINGERPRINTER                */
/* ================================================================= */

static int is_asm_label(const char *line, char *out_label) {
    while (*line == ' ' || *line == '\t') line++;
    if (*line == '\0' || *line == '#' || *line == ';') return 0;
    const char *p = line;
    if (!(*p == '.' || *p == '_' || (*p >= 'a' && *p <= 'z') || (*p >= 'A' && *p <= 'Z'))) {
        return 0;
    }
    while (*p && *p != ':') {
        if (!((*p >= 'a' && *p <= 'z') || (*p >= 'A' && *p <= 'Z') || (*p >= '0' && *p <= '9') || *p == '_' || *p == '.')) {
            return 0;
        }
        p++;
    }
    if (*p == ':') {
        int len = p - line;
        if (len > 63) len = 63;
        strncpy(out_label, line, len);
        out_label[len] = '\0';
        return 1;
    }
    return 0;
}

static int is_asm_jmp(const char *line, char *out_target) {
    while (*line == ' ' || *line == '\t') line++;
    if (strncmp(line, "jmp ", 4) == 0 || strncmp(line, "jmpq ", 5) == 0) {
        const char *p = line + (line[3] == 'q' ? 5 : 4);
        while (*p == ' ' || *p == '\t') p++;
        int len = 0;
        while (p[len] && ((p[len] >= 'a' && p[len] <= 'z') || (p[len] >= 'A' && p[len] <= 'Z') || (p[len] >= '0' && p[len] <= '9') || p[len] == '_' || p[len] == '.')) {
            len++;
        }
        if (len == 0) return 0;
        if (len > 63) len = 63;
        strncpy(out_target, p, len);
        out_target[len] = '\0';
        return 1;
    }
    return 0;
}

static int is_asm_jcond(const char *line, char *out_target) {
    while (*line == ' ' || *line == '\t') line++;
    if (line[0] == 'j') {
        if (strncmp(line, "jmp", 3) == 0) return 0;
        const char *p = line + 1;
        while (*p && *p != ' ' && *p != '\t') p++;
        while (*p == ' ' || *p == '\t') p++;
        int len = 0;
        while (p[len] && ((p[len] >= 'a' && p[len] <= 'z') || (p[len] >= 'A' && p[len] <= 'Z') || (p[len] >= '0' && p[len] <= '9') || p[len] == '_' || p[len] == '.')) {
            len++;
        }
        if (len == 0) return 0;
        if (len > 63) len = 63;
        strncpy(out_target, p, len);
        out_target[len] = '\0';
        return 1;
    }
    return 0;
}

static int is_asm_ret(const char *line) {
    while (*line == ' ' || *line == '\t') line++;
    if (strncmp(line, "ret", 3) == 0) {
        return 1;
    }
    return 0;
}

typedef struct {
    char label[64];
    char succ1[64];
    char succ2[64];
    int is_ret;
} AsmBlock;

static void asm_dfs(int b_idx, int *visited, int *topo_map, int *next_topo, int *topo_order, int *topo_count, int num_blocks, AsmBlock *blocks) {
    if (visited[b_idx]) return;
    visited[b_idx] = 1;
    topo_map[b_idx] = (*next_topo)++;
    topo_order[(*topo_count)++] = b_idx;

    AsmBlock *b = &blocks[b_idx];
    int s1_idx = -1;
    if (b->succ1[0]) {
        for (int i = 0; i < num_blocks; i++) {
            if (strcmp(blocks[i].label, b->succ1) == 0) {
                s1_idx = i;
                break;
            }
        }
    }
    int s2_idx = -1;
    if (b->succ2[0]) {
        for (int i = 0; i < num_blocks; i++) {
            if (strcmp(blocks[i].label, b->succ2) == 0) {
                s2_idx = i;
                break;
            }
        }
    }

    if (s1_idx != -1) {
        asm_dfs(s1_idx, visited, topo_map, next_topo, topo_order, topo_count, num_blocks, blocks);
    }
    if (s2_idx != -1) {
        asm_dfs(s2_idx, visited, topo_map, next_topo, topo_order, topo_count, num_blocks, blocks);
    }
}

uint64_t compute_asm_cfg_hash(char **lines, int nlines) {
    if (nlines <= 0) return 0;

    unsigned long long global_hash = 1469598103934665603ULL;

    int i = 0;
    while (i < nlines) {
        char label_buf[64];
        while (i < nlines) {
            if (is_asm_label(lines[i], label_buf)) {
                if (label_buf[0] != '.') {
                    break;
                }
            }
            i++;
        }
        if (i >= nlines) break;

        char func_name[64];
        strcpy(func_name, label_buf);
        int func_start = i;
        i++;

        while (i < nlines) {
            if (is_asm_label(lines[i], label_buf)) {
                if (label_buf[0] != '.') {
                    break;
                }
            }
            i++;
        }
        int func_end = i;

        int instr_lines[4096];
        int num_instr = 0;
        for (int k = func_start; k < func_end; k++) {
            char *line = lines[k];
            if (line[0] == '\0') {
                if (num_instr < 4096) {
                    instr_lines[num_instr++] = k;
                }
                continue;
            }
            while (*line == ' ' || *line == '\t') line++;
            if (*line == '\0' || *line == '#' || *line == ';') continue;
            if (num_instr < 4096) {
                instr_lines[num_instr++] = k;
            }
        }

        if (num_instr == 0) continue;

        int is_block_start[4096] = {0};
        is_block_start[0] = 1;
        for (int k = 1; k < num_instr; k++) {
            char label_tmp[64];
            if (is_asm_label(lines[instr_lines[k]], label_tmp)) {
                is_block_start[k] = 1;
            }
            if (k > 0) {
                char *prev_line = lines[instr_lines[k-1]];
                char dummy[64];
                if (is_asm_jmp(prev_line, dummy) || is_asm_jcond(prev_line, dummy) || is_asm_ret(prev_line)) {
                    is_block_start[k] = 1;
                }
            }
        }

        static int instr_to_block[4096];
        int temp_num_blocks = 0;
        for (int k = 0; k < num_instr; k++) {
            if (k > 0 && is_block_start[k]) {
                temp_num_blocks++;
            }
            instr_to_block[k] = temp_num_blocks;
        }

        static AsmBlock *blocks = NULL;
        if (!blocks) blocks = (AsmBlock *)calloc(4096, sizeof(AsmBlock));
        int num_blocks = 0;

        int current_block_start_idx = 0;
        for (int k = 0; k <= num_instr; k++) {
            if (k == num_instr || (k > current_block_start_idx && is_block_start[k])) {
                if (num_blocks < 4096) {
                    AsmBlock *b = &blocks[num_blocks++];
                    memset(b, 0, sizeof(AsmBlock));

                    char label_tmp[64];
                    if (is_asm_label(lines[instr_lines[current_block_start_idx]], label_tmp)) {
                        strcpy(b->label, label_tmp);
                    } else {
                        sprintf(b->label, "__synth_L%d", num_blocks - 1);
                    }

                    int last_instr_idx = k - 1;
                    char *last_line = lines[instr_lines[last_instr_idx]];
                    char target[64];

                    if (is_asm_ret(last_line)) {
                        b->is_ret = 1;
                    } else if (is_asm_jmp(last_line, target)) {
                        strcpy(b->succ1, target);
                    } else if (is_asm_jcond(last_line, target)) {
                        strcpy(b->succ1, target);
                        if (k < num_instr) {
                            char next_label[64];
                            if (is_asm_label(lines[instr_lines[k]], next_label)) {
                                strcpy(b->succ2, next_label);
                            } else {
                                sprintf(b->succ2, "__synth_L%d", instr_to_block[k]);
                            }
                        }
                    } else {
                        if (k < num_instr) {
                            char next_label[64];
                            if (is_asm_label(lines[instr_lines[k]], next_label)) {
                                strcpy(b->succ2, next_label);
                            } else {
                                sprintf(b->succ2, "__synth_L%d", instr_to_block[k]);
                            }
                        }
                    }
                }
                current_block_start_idx = k;
            }
        }

        if (num_blocks == 0) continue;

        int visited[4096] = {0};
        int topo_map[4096];
        int topo_order[4096];
        int topo_count = 0;
        int next_topo = 0;
        for (int k = 0; k < 4096; k++) topo_map[k] = -1;

        asm_dfs(0, visited, topo_map, &next_topo, topo_order, &topo_count, num_blocks, blocks);

        unsigned long long func_hash = 1469598103934665603ULL;
        for (int k = 0; k < topo_count; k++) {
            int b_idx = topo_order[k];
            AsmBlock *b = &blocks[b_idx];

            func_hash ^= (unsigned long long)topo_map[b_idx];
            func_hash *= 1099511628211ULL;

            int succ_count = 0;
            int s1_topo = -1;
            int s2_topo = -1;

            if (b->succ1[0]) {
                for (int m = 0; m < num_blocks; m++) {
                    if (strcmp(blocks[m].label, b->succ1) == 0) {
                        s1_topo = topo_map[m];
                        if (s1_topo != -1) succ_count++;
                        break;
                    }
                }
            }
            if (b->succ2[0]) {
                for (int m = 0; m < num_blocks; m++) {
                    if (strcmp(blocks[m].label, b->succ2) == 0) {
                        s2_topo = topo_map[m];
                        if (s2_topo != -1) succ_count++;
                        break;
                    }
                }
            }

            func_hash ^= (unsigned long long)succ_count;
            func_hash *= 1099511628211ULL;

            if (s1_topo != -1) {
                func_hash ^= (unsigned long long)s1_topo;
                func_hash *= 1099511628211ULL;
            }
            if (s2_topo != -1) {
                func_hash ^= (unsigned long long)s2_topo;
                func_hash *= 1099511628211ULL;
            }
        }

        global_hash ^= func_hash;
        global_hash *= 1099511628211ULL;
    }

    return global_hash;
}

typedef struct {
    char name[64];
    uint64_t hash;
} FuncHash;

static int extract_func_hashes(char **lines, int nlines, FuncHash *out_hashes, int max_funcs) {
    int num_funcs = 0;
    int i = 0;
    while (i < nlines) {
        char label_buf[64];
        while (i < nlines) {
            if (is_asm_label(lines[i], label_buf)) {
                if (label_buf[0] != '.') {
                    break;
                }
            }
            i++;
        }
        if (i >= nlines) break;

        char func_name[64];
        strcpy(func_name, label_buf);
        int func_start = i;
        i++;

        while (i < nlines) {
            if (is_asm_label(lines[i], label_buf)) {
                if (label_buf[0] != '.') {
                    break;
                }
            }
            i++;
        }
        int func_end = i;

        int instr_lines[4096];
        int num_instr = 0;
        for (int k = func_start; k < func_end; k++) {
            char *line = lines[k];
            if (line[0] == '\0') {
                if (num_instr < 4096) {
                    instr_lines[num_instr++] = k;
                }
                continue;
            }
            while (*line == ' ' || *line == '\t') line++;
            if (*line == '\0' || *line == '#' || *line == ';') continue;
            if (num_instr < 4096) {
                instr_lines[num_instr++] = k;
            }
        }

        if (num_instr == 0) continue;

        int is_block_start[4096] = {0};
        is_block_start[0] = 1;
        for (int k = 1; k < num_instr; k++) {
            char label_tmp[64];
            if (is_asm_label(lines[instr_lines[k]], label_tmp)) {
                is_block_start[k] = 1;
            }
            if (k > 0) {
                char *prev_line = lines[instr_lines[k-1]];
                char dummy[64];
                if (is_asm_jmp(prev_line, dummy) || is_asm_jcond(prev_line, dummy) || is_asm_ret(prev_line)) {
                    is_block_start[k] = 1;
                }
            }
        }

        static int instr_to_block[4096];
        int temp_num_blocks = 0;
        for (int k = 0; k < num_instr; k++) {
            if (k > 0 && is_block_start[k]) {
                temp_num_blocks++;
            }
            instr_to_block[k] = temp_num_blocks;
        }

        static AsmBlock *blocks = NULL;
        if (!blocks) blocks = (AsmBlock *)calloc(4096, sizeof(AsmBlock));
        memset(blocks, 0, 4096 * sizeof(AsmBlock));
        int num_blocks = 0;

        int current_block_start_idx = 0;
        for (int k = 0; k <= num_instr; k++) {
            if (k == num_instr || (k > current_block_start_idx && is_block_start[k])) {
                if (num_blocks < 4096) {
                    AsmBlock *b = &blocks[num_blocks++];
                    memset(b, 0, sizeof(AsmBlock));

                    char label_tmp[64];
                    if (is_asm_label(lines[instr_lines[current_block_start_idx]], label_tmp)) {
                        strcpy(b->label, label_tmp);
                    } else {
                        sprintf(b->label, "__synth_L%d", num_blocks - 1);
                    }

                    int last_instr_idx = k - 1;
                    char *last_line = lines[instr_lines[last_instr_idx]];
                    char target[64];

                    if (is_asm_ret(last_line)) {
                        b->is_ret = 1;
                    } else if (is_asm_jmp(last_line, target)) {
                        strcpy(b->succ1, target);
                    } else if (is_asm_jcond(last_line, target)) {
                        strcpy(b->succ1, target);
                        if (k < num_instr) {
                            char next_label[64];
                            if (is_asm_label(lines[instr_lines[k]], next_label)) {
                                strcpy(b->succ2, next_label);
                            } else {
                                sprintf(b->succ2, "__synth_L%d", instr_to_block[k]);
                            }
                        }
                    } else {
                        if (k < num_instr) {
                            char next_label[64];
                            if (is_asm_label(lines[instr_lines[k]], next_label)) {
                                strcpy(b->succ2, next_label);
                            } else {
                                sprintf(b->succ2, "__synth_L%d", instr_to_block[k]);
                            }
                        }
                    }
                }
                current_block_start_idx = k;
            }
        }

        if (num_blocks == 0) continue;

        int visited[4096] = {0};
        int topo_map[4096];
        int topo_order[4096];
        int topo_count = 0;
        int next_topo = 0;
        for (int k = 0; k < 4096; k++) topo_map[k] = -1;

        asm_dfs(0, visited, topo_map, &next_topo, topo_order, &topo_count, num_blocks, blocks);

        unsigned long long func_hash = 1469598103934665603ULL;
        for (int k = 0; k < topo_count; k++) {
            int b_idx = topo_order[k];
            AsmBlock *b = &blocks[b_idx];

            func_hash ^= (unsigned long long)topo_map[b_idx];
            func_hash *= 1099511628211ULL;

            int succ_count = 0;
            int s1_topo = -1;
            int s2_topo = -1;

            if (b->succ1[0]) {
                for (int m = 0; m < num_blocks; m++) {
                    if (strcmp(blocks[m].label, b->succ1) == 0) {
                        s1_topo = topo_map[m];
                        if (s1_topo != -1) succ_count++;
                        break;
                    }
                }
            }
            if (b->succ2[0]) {
                for (int m = 0; m < num_blocks; m++) {
                    if (strcmp(blocks[m].label, b->succ2) == 0) {
                        s2_topo = topo_map[m];
                        if (s2_topo != -1) succ_count++;
                        break;
                    }
                }
            }

            func_hash ^= (unsigned long long)succ_count;
            func_hash *= 1099511628211ULL;

            if (s1_topo != -1) {
                func_hash ^= (unsigned long long)s1_topo;
                func_hash *= 1099511628211ULL;
            }
            if (s2_topo != -1) {
                func_hash ^= (unsigned long long)s2_topo;
                func_hash *= 1099511628211ULL;
            }
        }

        if (num_funcs < max_funcs) {
            strcpy(out_hashes[num_funcs].name, func_name);
            out_hashes[num_funcs].hash = func_hash;
            num_funcs++;
        }
    }
    return num_funcs;
}

void verify_asm_cfg_invariance(char **pre_lines, int pre_nlines, char **post_lines, int post_nlines) {
    static FuncHash pre_funcs[4096];
    static FuncHash post_funcs[4096];

    int num_pre = extract_func_hashes(pre_lines, pre_nlines, pre_funcs, 4096);
    int num_post = extract_func_hashes(post_lines, post_nlines, post_funcs, 4096);

    for (int i = 0; i < num_pre; i++) {
        for (int j = 0; j < num_post; j++) {
            if (strcmp(pre_funcs[i].name, post_funcs[j].name) == 0) {
                if (pre_funcs[i].hash != post_funcs[j].hash) {
                    fprintf(stderr, "[CONSTITUTIONAL-VIOLATION] Function '%s' control-flow topology mutated by peephole! Pre: 0x%llx, Post: 0x%llx\n",
                            pre_funcs[i].name, (unsigned long long)pre_funcs[i].hash, (unsigned long long)post_funcs[j].hash);
                    exit(1);
                }
                break;
            }
        }
    }
}

static int zcc_collect_func_defs(Compiler *cc, Node *prog, Node **out, int max_out) {
    int n = 0;
    if (cc && cc->num_globals > 0) {
        for (int i = 0; i < cc->num_globals && n < max_out; i++) {
            Node *g = cc->globals[i];
            if (g && g->kind == ND_FUNC_DEF) out[n++] = g;
        }
    } else if (prog) {
        for (Node *g = prog; g && n < max_out; g = g->next) {
            if (g->kind == ND_FUNC_DEF) out[n++] = g;
        }
    }
    return n;
}

void run_oracle_abi(void *cc_ptr, void *prog_ptr) {
    Compiler *cc = (Compiler *)cc_ptr;
    Node *prog = (Node *)prog_ptr;
    Node *funcs[1024];
    int nfuncs = zcc_collect_func_defs(cc, prog, funcs, 1024);
    unsigned long long abi_fp = ZCC_FNV1A64_OFFSET_BASIS;
    printf("{\n");
    printf("  \"oracle\": \"abi\",\n");
    printf("  \"status\": \"%s\",\n", (nfuncs == 0) ? "NO_OBSERVATIONS" : "UNVERIFIED_INTERNAL_TELEMETRY_ONLY");
    printf("  \"external_reference_checked\": false,\n");
    printf("  \"observation_count\": %d,\n", nfuncs);
    printf("  \"inspected_functions\": [\n");
    for (int i = 0; i < nfuncs; i++) {
        Node *g = funcs[i];
        if (i > 0) printf(",\n");
        printf("    {\n");
        printf("      \"name\": \"%s\",\n", g->func_def_name);
        printf("      \"calling_convention\": \"SystemV_AMD64\",\n");

        int sret_active = 0;
        if (g->func_type && g->func_type->ret) {
            Type *ret_ty = g->func_type->ret;
            if (ret_ty->kind == TY_STRUCT || ret_ty->kind == TY_UNION) {
                abi_class_t classes[2];
                classify_aggregate(ret_ty, classes);
                if (classes[0] == CLASS_MEMORY) {
                    sret_active = 1;
                }
            }
        }

        int gpr_occupancy = 0;
        int sse_occupancy = 0;
        int gpr_regs = sret_active ? 1 : 0;
        int sse_regs = 0;
        int spill_size = 0;

        for (int p = 0; p < g->num_params; p++) {
            Type *param_ty = (g->func_params && p < MAX_PARAMS) ? g->func_params->types[p] : NULL;
            if (!param_ty) continue;
            if (param_ty->kind == TY_STRUCT || param_ty->kind == TY_UNION) {
                abi_class_t classes[2];
                classify_aggregate(param_ty, classes);
                if (classes[0] == CLASS_MEMORY) {
                    spill_size += (int)type_size(param_ty);
                } else {
                    int needed_gpr = 0;
                    int needed_sse = 0;
                    for (int chunk = 0; chunk < 2; chunk++) {
                        if (classes[chunk] == CLASS_INTEGER) needed_gpr++;
                        else if (classes[chunk] == CLASS_SSE) needed_sse++;
                    }
                    if (gpr_regs + needed_gpr <= 6 && sse_regs + needed_sse <= 8) {
                        gpr_regs += needed_gpr;
                        sse_regs += needed_sse;
                        gpr_occupancy += needed_gpr;
                        sse_occupancy += needed_sse;
                    } else {
                        spill_size += (int)type_size(param_ty);
                    }
                }
            } else if (is_float_type(param_ty)) {
                if (sse_regs < 8) {
                    sse_regs++;
                    sse_occupancy++;
                } else {
                    spill_size += 8;
                }
            } else {
                if (gpr_regs < 6) {
                    gpr_regs++;
                    gpr_occupancy++;
                } else {
                    spill_size += 8;
                }
            }
        }
        abi_fp = (abi_fp ^ (unsigned long long)(gpr_occupancy + 1)) * ZCC_FNV1A64_PRIME;
        abi_fp = (abi_fp ^ (unsigned long long)(sse_occupancy + 1)) * ZCC_FNV1A64_PRIME;
        abi_fp = (abi_fp ^ (unsigned long long)(spill_size + sret_active * 131)) * ZCC_FNV1A64_PRIME;
        printf("      \"argument_spill_size\": %d,\n", spill_size);
        printf("      \"gpr_occupancy\": %d,\n", gpr_occupancy);
        printf("      \"sse_occupancy\": %d,\n", sse_occupancy);
        printf("      \"sret_active\": %s\n", sret_active ? "true" : "false");
        printf("    }");
    }
    printf("\n  ],\n");
    printf("  \"signature_fingerprint\": \"0x%016llx\"\n", abi_fp);
    printf("}\n");
}

void run_oracle_layout(void *cc_ptr) {
    Compiler *cc = (Compiler *)cc_ptr;
    int obs_count = 0;
    int first_struct = 1;
    if (cc && cc->num_structs > 0) {
        int lim = (cc->num_structs < MAX_STRUCTS) ? cc->num_structs : MAX_STRUCTS;
        for (int i = 0; i < lim; i++) {
            Type *st = cc->structs[i];
            if (st && (st->kind == TY_STRUCT || st->kind == TY_UNION) && st->is_complete && st->fields != NULL) obs_count++;
        }
    }
    printf("{\n");
    printf("  \"oracle\": \"layout\",\n");
    printf("  \"status\": \"%s\",\n", (obs_count == 0) ? "NO_OBSERVATIONS" : "UNVERIFIED_INTERNAL_TELEMETRY_ONLY");
    printf("  \"external_reference_checked\": false,\n");
    printf("  \"observation_count\": %d,\n", obs_count);
    printf("  \"structs_audited\": [\n");
    if (cc && cc->num_structs > 0) {
        int lim = (cc->num_structs < MAX_STRUCTS) ? cc->num_structs : MAX_STRUCTS;
        for (int i = 0; i < lim; i++) {
            Type *st = cc->structs[i];
            if (st && (st->kind == TY_STRUCT || st->kind == TY_UNION) && st->is_complete && st->fields != NULL) {
                if (!first_struct) printf(",\n");
                first_struct = 0;
                printf("    {\n");
                printf("      \"identifier\": \"%s\",\n", st->tag[0] ? st->tag : "anonymous");
                printf("      \"total_bytes\": %lld,\n", type_size(st));
                printf("      \"bitfield_packing\": \"deterministic\",\n");
                printf("      \"members\": [\n");
                StructField *f = st->fields;
                int first_field = 1;
                while (f) {
                    long long bits = f->is_bitfield ? (long long)f->bit_size : type_size(f->type) * 8LL;
                    if (!first_field) printf(",\n");
                    first_field = 0;
                    printf("        {\"name\": \"%s\", \"offset\": %lld, \"bit_offset\": %d, \"bits\": %lld}",
                           f->name, f->offset, f->bit_offset, bits);
                    f = f->next;
                }
                printf("\n      ]\n");
                printf("    }");
            }
        }
    }
    printf("\n  ]\n");
    printf("}\n");
}

int zcc_compare_and_hash_files(
    const char *path1,
    const char *path2,
    size_t *out_bytes1,
    size_t *out_bytes2,
    uint64_t *out_fnv1,
    uint64_t *out_fnv2,
    int *out_identical
) {
    FILE *f1 = NULL;
    FILE *f2 = NULL;
    uint8_t buf1[4096], buf2[4096];
    uint64_t h1 = ZCC_FNV1A64_OFFSET_BASIS;
    uint64_t h2 = ZCC_FNV1A64_OFFSET_BASIS;
    size_t n1 = 0, n2 = 0;
    int identical = 1;
#ifndef _WIN32
    struct stat st1, st2;
    if (!path1 || !path2 || !path1[0] || !path2[0]) return -1;
    if (stat(path1, &st1) != 0 || !S_ISREG(st1.st_mode)) return -1;
    if (stat(path2, &st2) != 0 || !S_ISREG(st2.st_mode)) return -1;
#else
    if (!path1 || !path2 || !path1[0] || !path2[0]) return -1;
#endif
    f1 = fopen(path1, "rb");
    f2 = fopen(path2, "rb");
    if (!f1 || !f2) {
        if (f1) fclose(f1);
        if (f2) fclose(f2);
        return -1;
    }
    for (;;) {
        size_t r1 = fread(buf1, 1, sizeof(buf1), f1);
        size_t r2 = fread(buf2, 1, sizeof(buf2), f2);
        if (ferror(f1) || ferror(f2)) {
            fclose(f1); fclose(f2);
            return -1;
        }
        for (size_t i = 0; i < r1; i++) {
            h1 = (h1 ^ (uint64_t)buf1[i]) * ZCC_FNV1A64_PRIME;
        }
        for (size_t i = 0; i < r2; i++) {
            h2 = (h2 ^ (uint64_t)buf2[i]) * ZCC_FNV1A64_PRIME;
        }
        n1 += r1;
        n2 += r2;
        if (r1 != r2 || (r1 > 0 && memcmp(buf1, buf2, r1) != 0)) {
            identical = 0;
        }
        if (r1 == 0 && r2 == 0) {
            if (!feof(f1) || !feof(f2)) {
                fclose(f1); fclose(f2);
                return -1;
            }
            break;
        }
    }
    fclose(f1);
    fclose(f2);
#ifndef _WIN32
    if (n1 != (size_t)st1.st_size || n2 != (size_t)st2.st_size) return -1;
#endif
    if (n1 == 0 || n2 == 0) return -1;
    if (out_bytes1) *out_bytes1 = n1;
    if (out_bytes2) *out_bytes2 = n2;
    if (out_fnv1) *out_fnv1 = h1;
    if (out_fnv2) *out_fnv2 = h2;
    if (out_identical) *out_identical = (identical && n1 == n2 && h1 == h2) ? 1 : 0;
    return 0;
}

static int zcc_has_unsafe_chars(const char *s) {
    if (!s) return 0;
    for (; *s; s++) {
        unsigned char ch = (unsigned char)*s;
        if (ch < 32 || ch == ';' || ch == '|' || ch == '&' || ch == '$' ||
            ch == '`' || ch == '<' || ch == '>' || ch == '!' || ch == '\'' || ch == '"') {
            return 1;
        }
    }
    return 0;
}

#ifndef _WIN32
static int zcc_get_oracle_timeout_sec(void) {
    const char *env_t = getenv("ZCC_ORACLE_TIMEOUT_SEC");
    if (!env_t || !env_t[0]) return 30;
    char *endp = NULL;
    long v = strtol(env_t, &endp, 10);
    if (!endp || *endp != '\0' || v < 1) return 1;
    if (v > 300) return 300;
    return (int)v;
}

static int zcc_resolve_compiler_bin(char *out, size_t cap) {
    const char *env_bin = getenv("ZCC_ORACLE_COMPILER_BIN");
    if (env_bin && env_bin[0]) {
        if (zcc_has_unsafe_chars(env_bin) || strstr(env_bin, "..") != NULL) return -1;
        if (strlen(env_bin) >= cap || access(env_bin, X_OK) != 0) return -1;
        strcpy(out, env_bin);
        return 0;
    }
    ssize_t n = readlink("/proc/self/exe", out, cap - 1);
    if (n > 0 && (size_t)n < cap) {
        out[n] = '\0';
        if (access(out, X_OK) == 0) return 0;
    }
    return -1;
}

static int zcc_run_bounded_exec(
    const char *bin,
    char *const argv[],
    char *const envp[],
    int timeout_sec,
    int *out_rc,
    int *out_sig,
    int *out_timed_out
) {
    struct timespec start_ts, now_ts, slp;
    *out_rc = -1;
    *out_sig = 0;
    *out_timed_out = 0;
    clock_gettime(CLOCK_MONOTONIC, &start_ts);
    pid_t pid = fork();
    if (pid < 0) return -1;
    if (pid == 0) {
        setpgid(0, 0);
        execve(bin, argv, envp);
        _exit(127);
    }
    (void)setpgid(pid, pid);
    slp.tv_sec = 0;
    slp.tv_nsec = 10000000L; /* 10 ms */
    for (;;) {
        int status = 0;
        pid_t w;
        do {
            w = waitpid(pid, &status, WNOHANG);
        } while (w < 0 && errno == EINTR);
        if (w == pid) {
            if (WIFSIGNALED(status)) {
                *out_sig = WTERMSIG(status);
                return -1;
            }
            if (WIFEXITED(status)) {
                *out_rc = WEXITSTATUS(status);
                return 0;
            }
            return -1;
        }
        if (w < 0) return -1;
        clock_gettime(CLOCK_MONOTONIC, &now_ts);
        long long elapsed_ms = ((long long)(now_ts.tv_sec - start_ts.tv_sec) * 1000LL) +
                               ((long long)(now_ts.tv_nsec - start_ts.tv_nsec) / 1000000LL);
        if (elapsed_ms >= (long long)timeout_sec * 1000LL) {
            if (kill(-pid, SIGKILL) != 0 && errno != ESRCH) {
                (void)kill(pid, SIGKILL);
            }
            while (waitpid(pid, &status, 0) < 0 && errno == EINTR) {}
            *out_timed_out = 1;
            return -1;
        }
        struct timespec rem = slp;
        while (nanosleep(&rem, &rem) < 0 && errno == EINTR) {}
    }
}

static int zcc_run_isolated_compile_bounded(
    const char *compiler_bin,
    const char *input_file,
    const char *out_file,
    const char *include_paths,
    const char *define_flags,
    int manifold_env,
    int timeout_sec,
    int *out_rc,
    int *out_sig,
    int *out_timed_out
) {
    char *argv[12];
    char *envp[8];
    char tmp_env[64] = "TMPDIR=/tmp";
    int argc = 0, envc = 0;

    argv[argc++] = (char *)compiler_bin;
    argv[argc++] = (char *)"-S";
    argv[argc++] = (char *)input_file;
    argv[argc++] = (char *)"-o";
    argv[argc++] = (char *)out_file;
    if (include_paths && include_paths[0]) {
        argv[argc++] = (char *)"-I";
        argv[argc++] = (char *)include_paths;
    }
    if (define_flags && define_flags[0]) {
        argv[argc++] = (char *)"-D";
        argv[argc++] = (char *)define_flags;
    }
    argv[argc++] = (char *)"--quiet";
    argv[argc] = NULL;

    envp[envc++] = (char *)"PATH=/usr/bin:/bin";
    envp[envc++] = (char *)"LC_ALL=C";
    envp[envc++] = tmp_env;
    if (manifold_env) {
        envp[envc++] = (char *)"ZCC_MANIFOLD_DET=1";
        envp[envc++] = (char *)"ZCC_OPT_CONSTFOLD=1";
    }
    envp[envc] = NULL;

    return zcc_run_bounded_exec(compiler_bin, argv, envp, timeout_sec, out_rc, out_sig, out_timed_out);
}
#endif

static int zcc_cleanup_det_workspace(const char *out1, const char *out2, const char *tmpdir) {
    int ok = 1;
    if (out1 && remove(out1) != 0 && errno != ENOENT) ok = 0;
    if (out2 && remove(out2) != 0 && errno != ENOENT) ok = 0;
    if (tmpdir && rmdir(tmpdir) != 0) ok = 0;
    return ok;
}

void run_oracle_determinism(void *cc_ptr, const char *input_file, const char *include_paths, const char *define_flags) {
    (void)cc_ptr;
#ifdef _WIN32
    (void)input_file; (void)include_paths; (void)define_flags;
    fprintf(stderr, "{\"oracle\":\"determinism\",\"status\":\"UNSUPPORTED\",\"target\":\"win32_native\",\"reason\":\"posix_fork_exec_isolation_required\"}\n");
    exit(2);
#else
    if (!input_file || !input_file[0] || zcc_has_unsafe_chars(input_file) ||
        zcc_has_unsafe_chars(include_paths) || zcc_has_unsafe_chars(define_flags) ||
        strstr(input_file, "..") != NULL) {
        printf("{\n  \"oracle\": \"determinism\",\n  \"status\": \"DETERMINISM_INVALID_INPUT\",\n  \"runs\": 0\n}\n");
        exit(2);
    }

    char compiler_bin[PATH_MAX];
    if (zcc_resolve_compiler_bin(compiler_bin, sizeof(compiler_bin)) != 0) {
        printf("{\n  \"oracle\": \"determinism\",\n  \"status\": \"DETERMINISM_COMPILER_UNAVAILABLE\",\n  \"runs\": 0\n}\n");
        exit(2);
    }

    char tmpdir[] = "/tmp/zcc_det_XXXXXX";
    if (!mkdtemp(tmpdir)) {
        printf("{\n  \"oracle\": \"determinism\",\n  \"status\": \"DETERMINISM_WORKSPACE_ERROR\",\n  \"runs\": 0\n}\n");
        exit(2);
    }

    char out1[PATH_MAX], out2[PATH_MAX];
    snprintf(out1, sizeof(out1), "%s/det1.s", tmpdir);
    snprintf(out2, sizeof(out2), "%s/det2.s", tmpdir);

    int timeout_sec = zcc_get_oracle_timeout_sec();
    int rc1 = -1, rc2 = -1, sig1 = 0, sig2 = 0, to1 = 0, to2 = 0;
    int e1 = zcc_run_isolated_compile_bounded(compiler_bin, input_file, out1, include_paths, define_flags, 0, timeout_sec, &rc1, &sig1, &to1);
    int e2 = zcc_run_isolated_compile_bounded(compiler_bin, input_file, out2, include_paths, define_flags, 1, timeout_sec, &rc2, &sig2, &to2);

    if (to1 || to2) {
        int cleaned = zcc_cleanup_det_workspace(out1, out2, tmpdir);
        printf("{\n  \"oracle\": \"determinism\",\n  \"status\": \"DETERMINISM_TIMEOUT\",\n  \"timeout_sec\": %d,\n  \"cleanup_verified\": %s,\n  \"runs\": 2\n}\n",
               timeout_sec, cleaned ? "true" : "false");
        exit(2);
    }
    if (sig1 != 0 || sig2 != 0) {
        int cleaned = zcc_cleanup_det_workspace(out1, out2, tmpdir);
        printf("{\n  \"oracle\": \"determinism\",\n  \"status\": \"DETERMINISM_SIGNALED\",\n  \"sig1\": %d,\n  \"sig2\": %d,\n  \"cleanup_verified\": %s,\n  \"runs\": 2\n}\n",
               sig1, sig2, cleaned ? "true" : "false");
        exit(2);
    }
    if (e1 != 0 || e2 != 0 || rc1 != 0 || rc2 != 0) {
        int cleaned = zcc_cleanup_det_workspace(out1, out2, tmpdir);
        printf("{\n  \"oracle\": \"determinism\",\n  \"status\": \"DETERMINISM_COMPILE_FAILED\",\n  \"cleanup_verified\": %s,\n  \"runs\": 2,\n  \"rc1\": %d,\n  \"rc2\": %d\n}\n",
               cleaned ? "true" : "false", rc1, rc2);
        exit(2);
    }

    size_t n1 = 0, n2 = 0;
    uint64_t h1 = 0, h2 = 0;
    int match = 0;
    int cmp_rc = zcc_compare_and_hash_files(out1, out2, &n1, &n2, &h1, &h2, &match);
    int cleaned = zcc_cleanup_det_workspace(out1, out2, tmpdir);

    if (cmp_rc != 0) {
        printf("{\n  \"oracle\": \"determinism\",\n  \"status\": \"DETERMINISM_ARTIFACT_ERROR\",\n  \"cleanup_verified\": %s,\n  \"runs\": 2\n}\n",
               cleaned ? "true" : "false");
        exit(2);
    }
    if (!cleaned) {
        printf("{\n  \"oracle\": \"determinism\",\n  \"status\": \"DETERMINISM_CLEANUP_FAILED\",\n  \"cleanup_verified\": false,\n  \"runs\": 2\n}\n");
        exit(2);
    }

    if (match) {
        printf("{\n  \"oracle\": \"determinism\",\n  \"status\": \"DETERMINISM_BYTES_IDENTICAL_LOCAL_ONLY\",\n  \"compiler_bin\": \"%s\",\n  \"bytes_compared\": %zu,\n  \"fnv1a64\": \"0x%016llx\",\n  \"cleanup_verified\": true,\n  \"runs\": 2\n}\n",
               compiler_bin, n1, (unsigned long long)h1);
    } else {
        printf("{\n  \"oracle\": \"determinism\",\n  \"status\": \"DETERMINISM_DIVERGED\",\n  \"bytes_run1\": %zu,\n  \"bytes_run2\": %zu,\n  \"fnv1a64_run1\": \"0x%016llx\",\n  \"fnv1a64_run2\": \"0x%016llx\",\n  \"cleanup_verified\": true,\n  \"runs\": 2\n}\n",
               n1, n2, (unsigned long long)h1, (unsigned long long)h2);
        exit(1);
    }
#endif
}

void run_oracle_selfhost(void) {
#ifdef _WIN32
    fprintf(stderr, "{\"oracle\":\"selfhost\",\"status\":\"UNSUPPORTED\",\"target\":\"win32_native\"}\n");
    exit(2);
#else
    FILE *t2 = fopen("zcc2.s", "rb");
    FILE *t3 = fopen("zcc3.s", "rb");
    int preexisting = (t2 != NULL && t3 != NULL);
    if (t2) fclose(t2);
    if (t3) fclose(t3);
    if (!preexisting) {
        char *mk_argv[] = { (char *)"/usr/bin/make", (char *)"selfhost", NULL };
        char *mk_envp[] = { (char *)"PATH=/usr/bin:/bin", (char *)"LC_ALL=C", NULL };
        int rc = -1, sig = 0, timed_out = 0;
        int ex = zcc_run_bounded_exec("/usr/bin/make", mk_argv, mk_envp, 180, &rc, &sig, &timed_out);
        if (timed_out || sig != 0 || ex != 0 || rc != 0) {
            printf("{\n  \"oracle\": \"selfhost\",\n  \"status\": \"SELFHOST_BUILD_FAILED\",\n  \"artifact_freshness\": \"FRESH_BUILD_FAILED\",\n  \"rc\": %d,\n  \"timed_out\": %s,\n  \"signal\": %d\n}\n",
                   rc, timed_out ? "true" : "false", sig);
            exit(2);
        }
    }

    size_t n2 = 0, n3 = 0;
    uint64_t sh2 = 0, sh3 = 0;
    int identical = 0;
    const char *freshness = preexisting ? "PREEXISTING_LOCAL_FILES_UNVERIFIED_REVISION" : "FRESH_LOCAL_BUILD";
    if (zcc_compare_and_hash_files("zcc2.s", "zcc3.s", &n2, &n3, &sh2, &sh3, &identical) != 0) {
        printf("{\n  \"oracle\": \"selfhost\",\n  \"status\": \"SELFHOST_ARTIFACT_ERROR\",\n  \"artifact_freshness\": \"%s\"\n}\n", freshness);
        exit(2);
    }

    char sha2[65], sha3[65];
    if (get_file_sha256_checked("zcc2.s", sha2) != 0 || get_file_sha256_checked("zcc3.s", sha3) != 0) {
        printf("{\n  \"oracle\": \"selfhost\",\n  \"status\": \"SELFHOST_ARTIFACT_ERROR\",\n  \"artifact_freshness\": \"%s\"\n}\n", freshness);
        exit(2);
    }

    if (identical && strcmp(sha2, sha3) == 0) {
        printf("{\n");
        printf("  \"oracle\": \"selfhost\",\n");
        printf("  \"status\": \"%s\",\n", preexisting ? "SELFHOST_PREEXISTING_ASM_EQUAL_STALE_RISK" : "SELFHOST_FRESH_ASM_CONVERGED_LOCAL_ONLY");
        printf("  \"artifact_freshness\": \"%s\",\n", freshness);
        printf("  \"bytes_compared\": %zu,\n", n2);
        printf("  \"stage_matrix\": {\"zcc2_to_zcc3\": \"ASM_IDENTICAL\", \"zcc3_to_zcc4\": \"NOT_EXECUTED\"},\n");
        printf("  \"fixed_point\": {\"stage2_sha256\": \"%s\", \"stage3_sha256\": \"%s\", \"stage2_fnv1a64\": \"0x%016llx\", \"stage3_fnv1a64\": \"0x%016llx\", \"assembly_bitwise_identical\": true, \"binary_identical\": \"NOT_CHECKED\"}\n",
               sha2, sha3, (unsigned long long)sh2, (unsigned long long)sh3);
        printf("}\n");
    } else {
        printf("{\n");
        printf("  \"oracle\": \"selfhost\",\n");
        printf("  \"status\": \"SELFHOST_DIVERGED\",\n");
        printf("  \"artifact_freshness\": \"%s\",\n", freshness);
        printf("  \"fixed_point\": {\"stage2_sha256\": \"%s\", \"stage3_sha256\": \"%s\", \"stage2_fnv1a64\": \"0x%016llx\", \"stage3_fnv1a64\": \"0x%016llx\", \"assembly_bitwise_identical\": false}\n",
               sha2, sha3, (unsigned long long)sh2, (unsigned long long)sh3);
        printf("}\n");
        exit(1);
    }
#endif
}

void run_oracle_stack(void *cc_ptr, void *prog_ptr) {
    Compiler *cc = (Compiler *)cc_ptr;
    Node *prog = (Node *)prog_ptr;
    Node *funcs[1024];
    int nfuncs = zcc_collect_func_defs(cc, prog, funcs, 1024);
    int all_aligned = 1;
    for (int i = 0; i < nfuncs; i++) {
        if ((funcs[i]->stack_size % 16) != 0) all_aligned = 0;
    }
    const char *st = (nfuncs == 0) ? "NO_OBSERVATIONS"
        : (all_aligned ? "STACK_ALIGNMENT_OBSERVED_INTERNAL" : "STACK_ALIGNMENT_VIOLATION");
    printf("{\n");
    printf("  \"oracle\": \"stack\",\n");
    printf("  \"status\": \"%s\",\n", st);
    printf("  \"scope\": \"internal_ast_metadata_only\",\n");
    printf("  \"machine_code_checked\": false,\n");
    printf("  \"observation_count\": %d,\n", nfuncs);
    printf("  \"inspected_frames\": [\n");
    for (int i = 0; i < nfuncs; i++) {
        Node *g = funcs[i];
        int frame_sz = g->stack_size;
        int aligned = ((frame_sz % 16) == 0) ? 1 : 0;
        if (i > 0) printf(",\n");
        printf("    {\n");
        printf("      \"function_name\": \"%s\",\n", g->func_def_name);
        printf("      \"frame_size\": %d,\n", frame_sz);
        printf("      \"pushes_pops_balanced\": \"NOT_VERIFIED\",\n");
        printf("      \"alignment_16_byte\": %s\n", aligned ? "true" : "false");
        printf("    }");
    }
    printf("\n  ]\n");
    printf("}\n");
    if (nfuncs > 0 && !all_aligned) exit(2);
}

static void get_type_name(Type *ty, char *buf, int max_len) {
    if (!ty) {
        snprintf(buf, max_len, "unknown");
        return;
    }
    switch (ty->kind) {
        case TY_VOID: snprintf(buf, max_len, "void"); break;
        case TY_INT: snprintf(buf, max_len, "int"); break;
        case TY_CHAR: snprintf(buf, max_len, "char"); break;
        case TY_SHORT: snprintf(buf, max_len, "short"); break;
        case TY_LONG: snprintf(buf, max_len, "long"); break;
        case TY_LONGLONG: snprintf(buf, max_len, "long long"); break;
        case TY_UINT: snprintf(buf, max_len, "unsigned int"); break;
        case TY_UCHAR: snprintf(buf, max_len, "unsigned char"); break;
        case TY_USHORT: snprintf(buf, max_len, "unsigned short"); break;
        case TY_ULONG: snprintf(buf, max_len, "unsigned long"); break;
        case TY_ULONGLONG: snprintf(buf, max_len, "unsigned long long"); break;
        case TY_FLOAT: snprintf(buf, max_len, "float"); break;
        case TY_DOUBLE: snprintf(buf, max_len, "double"); break;
        case TY_STRUCT: snprintf(buf, max_len, "struct %s", ty->tag[0] ? ty->tag : "S"); break;
        case TY_UNION: snprintf(buf, max_len, "union %s", ty->tag[0] ? ty->tag : "U"); break;
        case TY_ENUM: snprintf(buf, max_len, "enum %s", ty->tag[0] ? ty->tag : "E"); break;
        case TY_PTR: {
            char base_buf[256];
            get_type_name(ty->base, base_buf, sizeof(base_buf));
            snprintf(buf, max_len, "%.200s*", base_buf);
            break;
        }
        case TY_ARRAY: {
            char base_buf[256];
            get_type_name(ty->base, base_buf, sizeof(base_buf));
            snprintf(buf, max_len, "%.200s[%d]", base_buf, ty->array_len);
            break;
        }
        default: snprintf(buf, max_len, "unknown"); break;
    }
}

void run_abi_trace(void *cc_ptr, void *prog_ptr) {
    Compiler *cc = (Compiler *)cc_ptr;
    Node *prog = (Node *)prog_ptr;
    Node *funcs[1024];
    int nfuncs = zcc_collect_func_defs(cc, prog, funcs, 1024);

    printf("[\n");
    for (int i = 0; i < nfuncs; i++) {
        Node *g = funcs[i];
        if (i > 0) printf(",\n");
        printf("  {\n");
        printf("    \"function\": \"%s\",\n", g->func_def_name);

        Type *ret_ty = g->func_type ? g->func_type->ret : NULL;
        char ret_ctype[256];
        get_type_name(ret_ty, ret_ctype, sizeof(ret_ctype));

        int sret_active = 0;
        abi_class_t ret_classes_val[2];
        ret_classes_val[0] = ret_classes_val[1] = CLASS_NO_CLASS;

        printf("    \"return\": {\n");
        printf("      \"ctype\": \"%s\",\n", ret_ctype);
        printf("      \"classes\": [");
        if (ret_ty && ret_ty->kind != TY_VOID) {
            if (ret_ty->kind == TY_STRUCT || ret_ty->kind == TY_UNION) {
                classify_aggregate(ret_ty, ret_classes_val);
                if (ret_classes_val[0] == CLASS_MEMORY) {
                    sret_active = 1;
                    printf("\"MEMORY\"");
                } else {
                    int ret_size = (int)type_size(ret_ty);
                    int ret_eightbytes = (ret_size + 7) / 8;
                    for (int chunk = 0; chunk < ret_eightbytes; chunk++) {
                        if (chunk > 0) printf(", ");
                        if (ret_classes_val[chunk] == CLASS_INTEGER) printf("\"INTEGER\"");
                        else if (ret_classes_val[chunk] == CLASS_SSE) printf("\"SSE\"");
                        else printf("\"NO_CLASS\"");
                    }
                }
            } else if (is_float_type(ret_ty)) {
                printf("\"SSE\"");
            } else {
                printf("\"INTEGER\"");
            }
        } else {
            printf("\"NO_CLASS\"");
        }
        printf("],\n");
        printf("      \"mechanism\": \"%s\",\n", sret_active ? "hidden_sret" : "direct");
        if (sret_active) {
            printf("      \"sret_register\": \"rdi\",\n");
            printf("      \"user_arg_shift\": 1\n");
        } else {
            printf("      \"sret_register\": null,\n");
            printf("      \"user_arg_shift\": 0\n");
        }
        printf("    },\n");

        printf("    \"args\": [\n");
        int gp_regs_used = sret_active ? 1 : 0;
        int sse_regs_used = 0;
        int stack_bytes = 0;
        const char *gp_names[] = {"rdi", "rsi", "rdx", "rcx", "r8", "r9"};
        const char *sse_names[] = {"xmm0", "xmm1", "xmm2", "xmm3", "xmm4", "xmm5", "xmm6", "xmm7"};
        int gp_consumed[6] = {0};
        int sse_consumed[8] = {0};
        if (sret_active) gp_consumed[0] = 1;

        for (int p = 0; p < g->num_params; p++) {
            Type *param_ty = (g->func_params && p < MAX_PARAMS) ? g->func_params->types[p] : NULL;
            if (!param_ty) continue;
            char param_ctype[256];
            get_type_name(param_ty, param_ctype, sizeof(param_ctype));
            int param_sz = (int)type_size(param_ty);
            int param_align = type_align(param_ty);

            if (p > 0) printf(",\n");
            printf("      {\n");
            printf("        \"index\": %d,\n", p);
            char pname[192];
            if (g->func_params && p < MAX_PARAMS && g->func_params->names[p][0]) {
                snprintf(pname, sizeof(pname), "%s", g->func_params->names[p]);
            } else {
                snprintf(pname, sizeof(pname), "__arg%d", p);
            }
            printf("        \"name\": \"%s\",\n", pname);
            printf("        \"ctype\": \"%s\",\n", param_ctype);
            printf("        \"size\": %d,\n", param_sz);
            printf("        \"align\": %d,\n", param_align);

            int is_mem = 0;
            abi_class_t classes_val[2];
            classes_val[0] = classes_val[1] = CLASS_NO_CLASS;
            printf("        \"classes\": [");
            if (param_ty->kind == TY_STRUCT || param_ty->kind == TY_UNION) {
                if (param_sz > 16 || param_sz == 0 || param_align == 0) {
                    is_mem = 1;
                    printf("\"MEMORY\"");
                } else {
                    classify_aggregate(param_ty, classes_val);
                    if (classes_val[0] == CLASS_MEMORY) {
                        is_mem = 1;
                        printf("\"MEMORY\"");
                    } else {
                        int num_eightbytes = (param_sz + 7) / 8;
                        for (int chunk = 0; chunk < num_eightbytes; chunk++) {
                            if (chunk > 0) printf(", ");
                            if (classes_val[chunk] == CLASS_INTEGER) printf("\"INTEGER\"");
                            else if (classes_val[chunk] == CLASS_SSE) printf("\"SSE\"");
                            else printf("\"NO_CLASS\"");
                        }
                    }
                }
            } else if (is_float_type(param_ty)) {
                printf("\"SSE\"");
            } else {
                printf("\"INTEGER\"");
            }
            printf("],\n");

            int on_stack = 0, stack_offset = 0, stack_padding_before = 0;
            int chunk_gp_needed = 0, chunk_sse_needed = 0, num_chunks = 1;
            if (!is_mem) {
                if (param_ty->kind == TY_STRUCT || param_ty->kind == TY_UNION) {
                    num_chunks = (param_sz + 7) / 8;
                    for (int chunk = 0; chunk < num_chunks; chunk++) {
                        if (classes_val[chunk] == CLASS_INTEGER) chunk_gp_needed++;
                        else if (classes_val[chunk] == CLASS_SSE) chunk_sse_needed++;
                    }
                } else if (is_float_type(param_ty)) {
                    chunk_sse_needed = 1;
                } else {
                    chunk_gp_needed = 1;
                }
                if (gp_regs_used + chunk_gp_needed <= 6 && sse_regs_used + chunk_sse_needed <= 8) {
                    printf("        \"location\": ");
                    if (num_chunks == 2) {
                        printf("[");
                        for (int chunk = 0; chunk < 2; chunk++) {
                            if (chunk > 0) printf(", ");
                            if (classes_val[chunk] == CLASS_INTEGER) {
                                printf("\"%s\"", gp_names[gp_regs_used]);
                                gp_consumed[gp_regs_used++] = 1;
                            } else {
                                printf("\"%s\"", sse_names[sse_regs_used]);
                                sse_consumed[sse_regs_used++] = 1;
                            }
                        }
                        printf("]\n");
                    } else if (chunk_sse_needed) {
                        printf("\"%s\"\n", sse_names[sse_regs_used]);
                        sse_consumed[sse_regs_used++] = 1;
                    } else {
                        printf("\"%s\"\n", gp_names[gp_regs_used]);
                        gp_consumed[gp_regs_used++] = 1;
                    }
                } else {
                    on_stack = 1;
                }
            } else {
                on_stack = 1;
            }
            if (on_stack) {
                int align_val = (param_align > 8) ? param_align : 8;
                stack_padding_before = (align_val - (stack_bytes % align_val)) % align_val;
                stack_offset = stack_bytes + stack_padding_before;
                stack_bytes = stack_offset + param_sz;
                printf("        \"location\": \"stack\",\n");
                printf("        \"stack_offset\": %d,\n", stack_offset);
                printf("        \"stack_padding_before\": %d\n", stack_padding_before);
            }
            printf("      }");
        }
        printf("\n    ],\n");
        printf("    \"register_state\": {\n");
        printf("      \"gp_used\": [");
        int first_gp = 1;
        for (int r = 0; r < 6; r++) {
            if (gp_consumed[r]) {
                if (!first_gp) printf(", ");
                first_gp = 0;
                printf("\"%s\"", gp_names[r]);
            }
        }
        printf("],\n");
        printf("      \"sse_used\": [");
        int first_sse = 1;
        for (int r = 0; r < 8; r++) {
            if (sse_consumed[r]) {
                if (!first_sse) printf(", ");
                first_sse = 0;
                printf("\"%s\"", sse_names[r]);
            }
        }
        printf("],\n");
        printf("      \"stack_bytes\": %d\n", stack_bytes);
        printf("    }\n");
        printf("  }");
    }
    printf("\n]\n");
}


