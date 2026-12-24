/* SPDX-License-Identifier: MIT */
/*
 * src/ir_to_spirv.c — General ZCC SSA-IR (ir_module_t) to SPIR-V 1.0 Lowerer
 * ============================================================================
 * Lowers arbitrary single/multi-block ZCC IR modules (`ir_module_t`) into
 * Vulkan 1.0 Shader SPIR-V (`SpvCapabilityShader`, `AddressingModel Logical`,
 * `MemoryModel GLSL450`) validated by `spirv-val --target-env vulkan1.0`.
 *
 * Keeps the frozen Track 21B op-id kernel emitter (`src/part6_spirv.c`) intact.
 */

#define _GNU_SOURCE
#define _POSIX_C_SOURCE 200809L

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "../ir.h"

/* ========================================================================= */
/* SPIR-V 1.0 Constants & Instructions                                       */
/* ========================================================================= */

#define IRSPV_MAGIC         0x07230203U
#define IRSPV_VERSION_1_0   0x00010000U
#define IRSPV_GENERATOR_ID  0x5A434300U /* "ZCC\0" */

enum {
    SPV_OP_NOP                     = 0,
    SPV_OP_NAME                    = 5,
    SPV_OP_EXT_INST_IMPORT         = 11,
    SPV_OP_EXT_INST                = 12,
    SPV_OP_MEMORY_MODEL            = 14,
    SPV_OP_ENTRY_POINT             = 15,
    SPV_OP_EXECUTION_MODE          = 16,
    SPV_OP_CAPABILITY              = 17,
    SPV_OP_TYPE_VOID               = 19,
    SPV_OP_TYPE_BOOL               = 20,
    SPV_OP_TYPE_INT                = 21,
    SPV_OP_TYPE_FLOAT              = 22,
    SPV_OP_TYPE_RUNTIME_ARRAY      = 29,
    SPV_OP_TYPE_STRUCT             = 30,
    SPV_OP_TYPE_POINTER            = 32,
    SPV_OP_TYPE_FUNCTION           = 33,
    SPV_OP_CONSTANT_TRUE           = 41,
    SPV_OP_CONSTANT_FALSE          = 42,
    SPV_OP_CONSTANT                = 43,
    SPV_OP_FUNCTION                = 54,
    SPV_OP_FUNCTION_PARAMETER      = 55,
    SPV_OP_FUNCTION_END            = 56,
    SPV_OP_VARIABLE                = 59,
    SPV_OP_LOAD                    = 61,
    SPV_OP_STORE                   = 62,
    SPV_OP_ACCESS_CHAIN            = 65,
    SPV_OP_DECORATE                = 71,
    SPV_OP_MEMBER_DECORATE         = 72,
    SPV_OP_CONVERT_FTOU            = 109,
    SPV_OP_CONVERT_FTOS            = 110,
    SPV_OP_CONVERT_STOF            = 111,
    SPV_OP_CONVERT_UTOF            = 112,
    SPV_OP_UCONVERT                = 113,
    SPV_OP_SCONVERT                = 114,
    SPV_OP_FCONVERT                = 115,
    SPV_OP_BITCAST                 = 124,
    SPV_OP_SNEGATE                 = 126,
    SPV_OP_FNEGATE                 = 127,
    SPV_OP_IADD                    = 128,
    SPV_OP_FADD                    = 129,
    SPV_OP_ISUB                    = 130,
    SPV_OP_FSUB                    = 131,
    SPV_OP_IMUL                    = 132,
    SPV_OP_FMUL                    = 133,
    SPV_OP_UDIV                    = 134,
    SPV_OP_SDIV                    = 135,
    SPV_OP_FDIV                    = 136,
    SPV_OP_UMOD                    = 137,
    SPV_OP_SREM                    = 138,
    SPV_OP_IS_NAN                  = 156,
    SPV_OP_LOGICAL_OR              = 166,
    SPV_OP_LOGICAL_AND             = 167,
    SPV_OP_LOGICAL_NOT             = 168,
    SPV_OP_SELECT                  = 169,
    SPV_OP_IEQUAL                  = 170,
    SPV_OP_INOT_EQUAL              = 171,
    SPV_OP_UGREATER_THAN           = 172,
    SPV_OP_SGREATER_THAN           = 173,
    SPV_OP_UGREATER_THAN_EQUAL     = 174,
    SPV_OP_SGREATER_THAN_EQUAL     = 175,
    SPV_OP_ULESS_THAN              = 176,
    SPV_OP_SLESS_THAN              = 177,
    SPV_OP_ULESS_THAN_EQUAL        = 178,
    SPV_OP_SLESS_THAN_EQUAL        = 179,
    SPV_OP_FORD_EQUAL              = 180,
    SPV_OP_FUNORD_EQUAL            = 181,
    SPV_OP_FORD_NOT_EQUAL          = 182,
    SPV_OP_FUNORD_NOT_EQUAL        = 183,
    SPV_OP_FORD_LESS_THAN          = 184,
    SPV_OP_FUNORD_LESS_THAN        = 185,
    SPV_OP_FORD_GREATER_THAN       = 186,
    SPV_OP_FUNORD_GREATER_THAN     = 187,
    SPV_OP_FORD_LESS_THAN_EQUAL    = 188,
    SPV_OP_FUNORD_LESS_THAN_EQUAL  = 189,
    SPV_OP_FORD_GREATER_THAN_EQUAL = 190,
    SPV_OP_FUNORD_GREATER_THAN_EQ  = 191,
    SPV_OP_SHR_LOGICAL             = 194,
    SPV_OP_SHR_ARITHMETIC          = 195,
    SPV_OP_SHL                     = 196,
    SPV_OP_BITWISE_OR              = 197,
    SPV_OP_BITWISE_XOR             = 198,
    SPV_OP_BITWISE_AND             = 199,
    SPV_OP_NOT                     = 200,
    SPV_OP_LOOP_MERGE              = 246,
    SPV_OP_SELECTION_MERGE         = 247,
    SPV_OP_LABEL                   = 248,
    SPV_OP_BRANCH                  = 249,
    SPV_OP_BRANCH_CONDITIONAL      = 250,
    SPV_OP_SWITCH                  = 251,
    SPV_OP_RETURN                  = 253,
    SPV_OP_RETURN_VALUE            = 254,
    SPV_OP_FUNCTION_CALL           = 57
};

enum {
    SPV_CAP_SHADER      = 1,
    SPV_CAP_FLOAT64     = 10,
    SPV_CAP_INT64       = 11,
    SPV_ADDR_LOGICAL    = 0,
    SPV_MEM_GLSL450     = 1,
    SPV_EXEC_GLCOMPUTE  = 5,
    SPV_MODE_LOCAL_SIZE = 17,
    SPV_SC_UNIFORM      = 2,
    SPV_SC_PRIVATE      = 6,
    SPV_SC_FUNCTION     = 7,
    SPV_DEC_BUFFER_BLOCK = 3,
    SPV_DEC_ARRAY_STRIDE = 6,
    SPV_DEC_BINDING      = 33,
    SPV_DEC_DESCRIPTOR_SET = 34,
    SPV_DEC_OFFSET       = 35,
    GLSL_FABS            = 4,
    GLSL_SQRT            = 31,
    GLSL_FMA             = 50
};

/* ========================================================================= */
/* Growable Word Buffer                                                      */
/* ========================================================================= */

typedef struct {
    uint32_t *words;
    size_t len;
    size_t cap;
    int oom;
} SpvBuf;

static void spvb_init(SpvBuf *b) { memset(b, 0, sizeof(*b)); }
static void spvb_free(SpvBuf *b) { free(b->words); memset(b, 0, sizeof(*b)); }

static void spvb_push(SpvBuf *b, uint32_t w) {
    if (b->oom) return;
    if (b->len >= b->cap) {
        size_t nc = b->cap ? b->cap * 2 : 256;
        uint32_t *nw = (uint32_t *)realloc(b->words, nc * sizeof(uint32_t));
        if (!nw) { b->oom = 1; return; }
        b->words = nw;
        b->cap = nc;
    }
    b->words[b->len++] = w;
}

static void spvb_op(SpvBuf *b, uint16_t op, uint16_t wc) {
    spvb_push(b, ((uint32_t)wc << 16) | (uint32_t)op);
}

static size_t spvb_str_words(const char *s) {
    size_t n = s ? strlen(s) : 0;
    return (n + 1 + 3) / 4;
}

static void spvb_push_str(SpvBuf *b, const char *s) {
    size_t n = s ? strlen(s) : 0;
    size_t nw = (n + 1 + 3) / 4;
    for (size_t wi = 0; wi < nw; wi++) {
        uint32_t w = 0;
        for (size_t bi = 0; bi < 4; bi++) {
            size_t idx = wi * 4 + bi;
            uint32_t ch = (idx < n) ? (uint8_t)s[idx] : 0U;
            w |= (ch << (bi * 8));
        }
        spvb_push(b, w);
    }
}

static void spvb_append(SpvBuf *dst, const SpvBuf *src) {
    for (size_t i = 0; i < src->len; i++) spvb_push(dst, src->words[i]);
}

/* ========================================================================= */
/* Canonical Scalar Type System (Vulkan 1.0 Baseline + Adaptive 64-bit)      */
/* ========================================================================= */

typedef enum {
    IRSPV_T_VOID = 0,
    IRSPV_T_BOOL,
    IRSPV_T_I32,
    IRSPV_T_U32,
    IRSPV_T_I64,
    IRSPV_T_U64,
    IRSPV_T_F32,
    IRSPV_T_F64,
    IRSPV_T_COUNT
} IrSpvScalarTy;

typedef struct {
    int n_params;
    IrSpvScalarTy ret;
    IrSpvScalarTy params[16];
    uint32_t id;
} IrSpvFnType;

typedef struct {
    IrSpvScalarTy ty;
    uint64_t bits;
    uint32_t id;
} IrSpvConst;

#define IRSPV_MAX_SSBOS 16
#define IRSPV_MAX_SCALAR_PARAMS 16

typedef struct {
    int param_idx;
    uint32_t binding;
    IrSpvScalarTy elem_ty;
    int has_access;
    int stride_bytes;
    int stride_shift;
    uint32_t elem_tid;
    uint32_t arr_tid;
    uint32_t struct_tid;
    uint32_t ptr_struct_tid;
    uint32_t ptr_elem_tid;
    uint32_t var_id;
} SpvSsboDesc;

typedef struct {
    int param_idx;
    IrSpvScalarTy scalar_ty;
    uint32_t offset;
    uint32_t ptr_member_tid;
} SpvScalarParamDesc;

typedef struct {
    char name[IR_NAME_MAX];
    int is_ptr_slot;
    int ssbo_idx;
    int has_non_ssbo_ptr;
    int conflict;
    char alias_target[IR_NAME_MAX];
} SpvPreSlot;

typedef struct {
    int active;
    SpvSsboDesc ssbos[IRSPV_MAX_SSBOS];
    int num_ssbos;
    SpvScalarParamDesc scalar_params[IRSPV_MAX_SCALAR_PARAMS];
    int num_scalar_params;
    uint32_t params_struct_tid;
    uint32_t params_ptr_struct_tid;
    uint32_t params_var_id;
    int param_to_ssbo[16];
    int param_to_scalar[16];
    SpvPreSlot *slots;
    int num_slots;
    int cap_slots;
} SpvEntryPlan;

typedef struct {
    uint32_t next_id;
    int need_i64;
    int need_f64;
    uint32_t glsl_id;

    uint32_t scalar_ids[IRSPV_T_COUNT];
    uint32_t ptr_func_ids[IRSPV_T_COUNT];
    uint32_t ptr_priv_ids[IRSPV_T_COUNT];
    uint32_t ptr_uniform_ids[IRSPV_T_COUNT];

    uint32_t ssbo_struct_id;
    uint32_t ptr_uniform_u32_id;
    uint32_t ptr_uniform_struct_id;
    uint32_t out_buf_var_id;

    SpvEntryPlan *entry_plan;

    uint32_t true_id;
    uint32_t false_id;

    IrSpvFnType *fn_types;
    int num_fn_types, cap_fn_types;

    IrSpvConst *consts;
    int num_consts, cap_consts;

    SpvBuf sec_names;
    SpvBuf sec_annots;
    SpvBuf sec_types_consts;
    SpvBuf sec_funcs;
} IrSpvMod;

static uint32_t spvm_fresh_id(IrSpvMod *m) { return m->next_id++; }

static IrSpvScalarTy spvm_scalar_from_ir(ir_type_t it) {
    switch (it) {
    case IR_TY_VOID: return IRSPV_T_VOID;
    case IR_TY_I8:
    case IR_TY_I16:
    case IR_TY_I32:
    case IR_TY_PTR:  return IRSPV_T_I32; /* Logical addressing slots */
    case IR_TY_U8:
    case IR_TY_U16:
    case IR_TY_U32:  return IRSPV_T_U32;
    case IR_TY_I64:  return IRSPV_T_I64;
    case IR_TY_U64:  return IRSPV_T_U64;
    case IR_TY_F32:  return IRSPV_T_F32;
    case IR_TY_F64:  return IRSPV_T_F64;
    default:         return IRSPV_T_I32;
    }
}

static uint32_t spvm_type_id(IrSpvMod *m, IrSpvScalarTy st) {
    if (m->scalar_ids[st]) return m->scalar_ids[st];
    uint32_t id = spvm_fresh_id(m);
    m->scalar_ids[st] = id;
    switch (st) {
    case IRSPV_T_VOID:
        spvb_op(&m->sec_types_consts, SPV_OP_TYPE_VOID, 2);
        spvb_push(&m->sec_types_consts, id);
        break;
    case IRSPV_T_BOOL:
        spvb_op(&m->sec_types_consts, SPV_OP_TYPE_BOOL, 2);
        spvb_push(&m->sec_types_consts, id);
        break;
    case IRSPV_T_I32:
    case IRSPV_T_U32:
        spvb_op(&m->sec_types_consts, SPV_OP_TYPE_INT, 4);
        spvb_push(&m->sec_types_consts, id);
        spvb_push(&m->sec_types_consts, 32U);
        spvb_push(&m->sec_types_consts, (st == IRSPV_T_I32) ? 1U : 0U);
        break;
    case IRSPV_T_I64:
    case IRSPV_T_U64:
        m->need_i64 = 1;
        spvb_op(&m->sec_types_consts, SPV_OP_TYPE_INT, 4);
        spvb_push(&m->sec_types_consts, id);
        spvb_push(&m->sec_types_consts, 64U);
        spvb_push(&m->sec_types_consts, (st == IRSPV_T_I64) ? 1U : 0U);
        break;
    case IRSPV_T_F32:
        spvb_op(&m->sec_types_consts, SPV_OP_TYPE_FLOAT, 3);
        spvb_push(&m->sec_types_consts, id);
        spvb_push(&m->sec_types_consts, 32U);
        break;
    case IRSPV_T_F64:
        m->need_f64 = 1;
        spvb_op(&m->sec_types_consts, SPV_OP_TYPE_FLOAT, 3);
        spvb_push(&m->sec_types_consts, id);
        spvb_push(&m->sec_types_consts, 64U);
        break;
    default:
        break;
    }
    return id;
}

static uint32_t spvm_ptr_type(IrSpvMod *m, uint32_t sc, IrSpvScalarTy st) {
    uint32_t *cache = (sc == SPV_SC_FUNCTION) ? m->ptr_func_ids
                    : (sc == SPV_SC_UNIFORM)  ? m->ptr_uniform_ids
                                              : m->ptr_priv_ids;
    if (cache[st]) return cache[st];
    uint32_t elem = spvm_type_id(m, st);
    uint32_t id = spvm_fresh_id(m);
    cache[st] = id;
    spvb_op(&m->sec_types_consts, SPV_OP_TYPE_POINTER, 4);
    spvb_push(&m->sec_types_consts, id);
    spvb_push(&m->sec_types_consts, sc);
    spvb_push(&m->sec_types_consts, elem);
    return id;
}

static uint32_t spvm_fn_type(IrSpvMod *m, IrSpvScalarTy ret, const IrSpvScalarTy *params, int n) {
    if (n > 16) return 0;
    for (int i = 0; i < m->num_fn_types; i++) {
        IrSpvFnType *ft = &m->fn_types[i];
        if (ft->ret == ret && ft->n_params == n &&
            (n == 0 || memcmp(ft->params, params, (size_t)n * sizeof(IrSpvScalarTy)) == 0)) {
            return ft->id;
        }
    }
    if (m->num_fn_types >= m->cap_fn_types) {
        int nc = m->cap_fn_types ? m->cap_fn_types * 2 : 16;
        IrSpvFnType *nf = (IrSpvFnType *)realloc(m->fn_types, (size_t)nc * sizeof(IrSpvFnType));
        if (!nf) return 0;
        m->fn_types = nf;
        m->cap_fn_types = nc;
    }
    uint32_t r_id = spvm_type_id(m, ret);
    uint32_t pids[16];
    for (int i = 0; i < n; i++) pids[i] = spvm_type_id(m, params[i]);

    uint32_t id = spvm_fresh_id(m);
    spvb_op(&m->sec_types_consts, SPV_OP_TYPE_FUNCTION, (uint16_t)(3 + n));
    spvb_push(&m->sec_types_consts, id);
    spvb_push(&m->sec_types_consts, r_id);
    for (int i = 0; i < n; i++) spvb_push(&m->sec_types_consts, pids[i]);

    IrSpvFnType *ft = &m->fn_types[m->num_fn_types++];
    ft->ret = ret;
    ft->n_params = n;
    if (n > 0) memcpy(ft->params, params, (size_t)n * sizeof(IrSpvScalarTy));
    ft->id = id;
    return id;
}

static uint32_t spvm_bool_const(IrSpvMod *m, int val) {
    uint32_t btid = spvm_type_id(m, IRSPV_T_BOOL);
    if (val) {
        if (!m->true_id) {
            m->true_id = spvm_fresh_id(m);
            spvb_op(&m->sec_types_consts, SPV_OP_CONSTANT_TRUE, 3);
            spvb_push(&m->sec_types_consts, btid);
            spvb_push(&m->sec_types_consts, m->true_id);
        }
        return m->true_id;
    } else {
        if (!m->false_id) {
            m->false_id = spvm_fresh_id(m);
            spvb_op(&m->sec_types_consts, SPV_OP_CONSTANT_FALSE, 3);
            spvb_push(&m->sec_types_consts, btid);
            spvb_push(&m->sec_types_consts, m->false_id);
        }
        return m->false_id;
    }
}

static uint32_t spvm_const_bits(IrSpvMod *m, IrSpvScalarTy st, uint64_t bits) {
    if (st == IRSPV_T_BOOL) return spvm_bool_const(m, bits != 0);
    if (st == IRSPV_T_VOID) st = IRSPV_T_I32;
    if (st == IRSPV_T_I32 || st == IRSPV_T_U32 || st == IRSPV_T_F32) bits = (uint32_t)bits;
    for (int i = 0; i < m->num_consts; i++) {
        if (m->consts[i].ty == st && m->consts[i].bits == bits) return m->consts[i].id;
    }
    if (m->num_consts >= m->cap_consts) {
        int nc = m->cap_consts ? m->cap_consts * 2 : 64;
        IrSpvConst *ncst = (IrSpvConst *)realloc(m->consts, (size_t)nc * sizeof(IrSpvConst));
        if (!ncst) return 0;
        m->consts = ncst;
        m->cap_consts = nc;
    }
    uint32_t tid = spvm_type_id(m, st);
    uint32_t id = spvm_fresh_id(m);
    int is64 = (st == IRSPV_T_I64 || st == IRSPV_T_U64 || st == IRSPV_T_F64);
    spvb_op(&m->sec_types_consts, SPV_OP_CONSTANT, is64 ? 5 : 4);
    spvb_push(&m->sec_types_consts, tid);
    spvb_push(&m->sec_types_consts, id);
    spvb_push(&m->sec_types_consts, (uint32_t)(bits & 0xFFFFFFFFULL));
    if (is64) spvb_push(&m->sec_types_consts, (uint32_t)(bits >> 32));

    IrSpvConst *c = &m->consts[m->num_consts++];
    c->ty = st;
    c->bits = bits;
    c->id = id;
    return id;
}

static void spvm_op_name(IrSpvMod *m, uint32_t id, const char *name) {
    if (!name || !name[0]) return;
    size_t sw = spvb_str_words(name);
    spvb_op(&m->sec_names, SPV_OP_NAME, (uint16_t)(2 + sw));
    spvb_push(&m->sec_names, id);
    spvb_push_str(&m->sec_names, name);
}

/* ========================================================================= */
/* Per-Function Variable & CFG Context                                       */
/* ========================================================================= */

typedef struct {
    char name[IR_NAME_MAX];
    IrSpvScalarTy scalar_ty;
    ir_type_t orig_ir_ty;
    uint32_t var_id;     /* OpVariable ... Function */
    char alias_target[IR_NAME_MAX]; /* for IR_ADDR / pointer aliasing */
    int has_alias;
    int is_ptr_slot;     /* 1 if stack slot stores a StorageBuffer pointer */
    int ssbo_idx;        /* >= 0 if StorageBuffer index, -1 otherwise */
    uint32_t ssbo_off_var; /* OpVariable <ptr_func_i32> Function holding byte offset */
} SpvSlot;

typedef struct {
    const char *label;
    int first_idx;
    int count;
    const ir_node_t **insns;
    int num_insns, cap_insns;
    int term_kind; /* 0=fall, 1=br, 2=br_if, 3=ret */
    const ir_node_t *term;
    int target;
    int fall;
    uint32_t blk_id;
} SpvBlock;

typedef struct {
    char name[IR_FUNC_MAX];
    uint32_t fn_id;
    IrSpvScalarTy ret_ty;
    int n_params;
    IrSpvScalarTy param_tys[16];
} SpvFuncDecl;

typedef struct {
    IrSpvMod *m;
    const ir_func_t *ir_fn;
    SpvFuncDecl *decls;
    int num_decls;
    int is_entry_fn;

    SpvSlot *slots;
    int num_slots, cap_slots;

    uint32_t *param_ids;
    int n_param_ids;

    SpvBuf fn_vars;
    SpvBuf fn_body;
} SpvFnCtx;

static void spvp_free_plan(SpvEntryPlan *plan) {
    if (!plan) return;
    free(plan->slots);
    plan->slots = NULL;
    plan->num_slots = 0;
    plan->cap_slots = 0;
}

static SpvPreSlot *spvp_get_slot(SpvEntryPlan *plan, const char *name, int create) {
    if (!plan || !name || !name[0]) return NULL;
    for (int i = 0; i < plan->num_slots; i++) {
        if (strcmp(plan->slots[i].name, name) == 0) return &plan->slots[i];
    }
    if (!create) return NULL;
    if (plan->num_slots >= plan->cap_slots) {
        int nc = plan->cap_slots ? plan->cap_slots * 2 : 128;
        SpvPreSlot *ns = (SpvPreSlot *)realloc(plan->slots, (size_t)nc * sizeof(SpvPreSlot));
        if (!ns) return NULL;
        plan->slots = ns;
        plan->cap_slots = nc;
    }
    SpvPreSlot *s = &plan->slots[plan->num_slots++];
    memset(s, 0, sizeof(*s));
    snprintf(s->name, IR_NAME_MAX, "%s", name);
    s->ssbo_idx = -1;
    return s;
}

static SpvPreSlot *spvp_resolve_mem(SpvEntryPlan *plan, const char *name) {
    SpvPreSlot *s = spvp_get_slot(plan, name, 0);
    int hops = 0;
    while (s && s->alias_target[0] && hops < 16) {
        SpvPreSlot *nx = spvp_get_slot(plan, s->alias_target, 0);
        if (!nx) break;
        s = nx;
        hops++;
    }
    return s;
}

static int spvp_merge_ssbo(SpvPreSlot *dst, int ssbo_idx, int is_ptr_slot) {
    if (!dst || ssbo_idx < 0) return 0;
    if (dst->ssbo_idx == -1) {
        dst->ssbo_idx = ssbo_idx;
        dst->is_ptr_slot = is_ptr_slot;
        return 1;
    }
    if (dst->ssbo_idx != ssbo_idx || dst->is_ptr_slot != is_ptr_slot) {
        dst->conflict = 1;
    }
    return 0;
}

static int spvp_analyze_entry(const ir_func_t *fn, SpvEntryPlan *plan) {
    memset(plan, 0, sizeof(*plan));
    for (int p = 0; p < 16; p++) {
        plan->param_to_ssbo[p] = -1;
        plan->param_to_scalar[p] = -1;
    }
    if (!fn) return 0;
    if (fn->num_params > 8) {
        fprintf(stderr, "zcc: spirv backend: entry kernel supports at most 8 parameters (got %d)\n", fn->num_params);
        return -1;
    }

    int np = fn->num_params;
    for (int p = 0; p < np; p++) {
        ir_type_t pt = (p < 8 && fn->param_types[p] != IR_TY_VOID) ? fn->param_types[p] : IR_TY_I32;
        if (pt == IR_TY_PTR) {
            if (plan->num_ssbos >= IRSPV_MAX_SSBOS) {
                fprintf(stderr, "zcc: spirv backend: too many StorageBuffer pointer parameters (max %d)\n", IRSPV_MAX_SSBOS);
                spvp_free_plan(plan);
                return -1;
            }
            int si = plan->num_ssbos++;
            SpvSsboDesc *sd = &plan->ssbos[si];
            sd->param_idx = p;
            sd->binding = (uint32_t)(1 + si);
            sd->elem_ty = IRSPV_T_U32;
            sd->stride_bytes = 4;
            sd->stride_shift = 2;
            plan->param_to_ssbo[p] = si;

            char sbuf[32];
            snprintf(sbuf, sizeof(sbuf), "%%stack_%d", -8 * (p + 1));
            SpvPreSlot *ps = spvp_get_slot(plan, sbuf, 1);
            if (!ps) { spvp_free_plan(plan); return -1; }
            ps->is_ptr_slot = 1;
            ps->ssbo_idx = si;
        } else {
            if (plan->num_scalar_params >= IRSPV_MAX_SCALAR_PARAMS) {
                fprintf(stderr, "zcc: spirv backend: too many scalar parameters on entry function (max %d)\n", IRSPV_MAX_SCALAR_PARAMS);
                spvp_free_plan(plan);
                return -1;
            }
            int ki = plan->num_scalar_params++;
            plan->scalar_params[ki].param_idx = p;
            plan->scalar_params[ki].scalar_ty = spvm_scalar_from_ir(pt);
            plan->param_to_scalar[p] = ki;
        }
    }
    plan->active = 1;
    if (plan->num_ssbos == 0) return 0;

    /* Propagate StorageBuffer pointer provenance cleanly across assignments and indexing */
    for (int pass = 0, changed = 1; pass < 8 && changed; pass++) {
        changed = 0;
        for (const ir_node_t *n = fn->head; n; n = n->next) {
            if (n->op == IR_NOP || (n->flags & IRF_DEAD)) continue;
            if (n->op == IR_ADDR && n->dst[0] && n->src1[0]) {
                SpvPreSlot *d = spvp_get_slot(plan, n->dst, 1);
                if (d && strncmp(n->src1, "%stack_", 7) == 0) {
                    if (strcmp(d->alias_target, n->src1) != 0) {
                        snprintf(d->alias_target, IR_NAME_MAX, "%s", n->src1);
                        d->has_non_ssbo_ptr = 1;
                        changed = 1;
                    }
                    spvp_get_slot(plan, n->src1, 1);
                } else if (d) {
                    if (!d->has_non_ssbo_ptr) { d->has_non_ssbo_ptr = 1; changed = 1; }
                }
            } else if ((n->op == IR_CAST || n->op == IR_COPY) && n->dst[0] && n->src1[0]) {
                SpvPreSlot *s1 = spvp_get_slot(plan, n->src1, 0);
                SpvPreSlot *d = spvp_get_slot(plan, n->dst, 1);
                if (d && s1 && !s1->is_ptr_slot && s1->ssbo_idx >= 0) {
                    if (spvp_merge_ssbo(d, s1->ssbo_idx, 0)) changed = 1;
                } else if (d && s1 && s1->alias_target[0] && strcmp(d->alias_target, s1->alias_target) != 0) {
                    snprintf(d->alias_target, IR_NAME_MAX, "%s", s1->alias_target);
                    changed = 1;
                } else if (d && ((s1 && s1->has_non_ssbo_ptr) || (!s1 && n->type == IR_TY_PTR))) {
                    if (!d->has_non_ssbo_ptr) { d->has_non_ssbo_ptr = 1; changed = 1; }
                }
            } else if (n->op == IR_CONST && n->type == IR_TY_PTR && n->dst[0]) {
                SpvPreSlot *d = spvp_get_slot(plan, n->dst, 1);
                if (d && !d->has_non_ssbo_ptr) { d->has_non_ssbo_ptr = 1; changed = 1; }
            } else if (n->op == IR_LOAD && n->dst[0] && n->src1[0]) {
                SpvPreSlot *direct = spvp_get_slot(plan, n->src1, 0);
                if (direct && !direct->is_ptr_slot && direct->ssbo_idx >= 0) {
                    if (n->type == IR_TY_PTR) {
                        fprintf(stderr, "zcc: spirv backend: loading pointer values from StorageBuffer unsupported\n");
                        spvp_free_plan(plan);
                        return -1;
                    }
                } else {
                    SpvPreSlot *mem = spvp_resolve_mem(plan, n->src1);
                    SpvPreSlot *d = spvp_get_slot(plan, n->dst, 1);
                    if (mem && mem->is_ptr_slot && mem->ssbo_idx >= 0) {
                        if (d && spvp_merge_ssbo(d, mem->ssbo_idx, 0)) changed = 1;
                    }
                    if (d && mem && mem->has_non_ssbo_ptr && !d->has_non_ssbo_ptr) {
                        d->has_non_ssbo_ptr = 1; changed = 1;
                    }
                }
            } else if (n->op == IR_STORE && n->dst[0]) {
                SpvPreSlot *direct = spvp_get_slot(plan, n->dst, 0);
                if (direct && !direct->is_ptr_slot && direct->ssbo_idx >= 0) {
                    if (n->imm > 0) {
                        fprintf(stderr, "zcc: spirv backend: aggregate memcpy into StorageBuffer unsupported\n");
                        spvp_free_plan(plan);
                        return -1;
                    }
                    /* Element store into SSBO */
                    SpvPreSlot *sv = spvp_get_slot(plan, n->src1, 0);
                    if (sv && !sv->is_ptr_slot && sv->ssbo_idx >= 0) {
                        fprintf(stderr, "zcc: spirv backend: storing StorageBuffer pointer into buffer unsupported\n");
                        spvp_free_plan(plan);
                        return -1;
                    }
                } else {
                    SpvPreSlot *sv = spvp_get_slot(plan, n->src1, 0);
                    SpvPreSlot *addr = spvp_resolve_mem(plan, n->dst);
                    if (!addr && strncmp(n->dst, "%stack_", 7) == 0) addr = spvp_get_slot(plan, n->dst, 1);
                    if (sv && !sv->is_ptr_slot && sv->ssbo_idx >= 0) {
                        if (addr && strncmp(addr->name, "%stack_", 7) == 0) {
                            if (spvp_merge_ssbo(addr, sv->ssbo_idx, 1)) changed = 1;
                        }
                    } else if (addr && (n->type == IR_TY_PTR || (sv && sv->has_non_ssbo_ptr))) {
                        if (!addr->has_non_ssbo_ptr) { addr->has_non_ssbo_ptr = 1; changed = 1; }
                    }
                }
            } else if ((n->op == IR_ADD || n->op == IR_SUB) && n->dst[0]) {
                SpvPreSlot *s1 = spvp_get_slot(plan, n->src1, 0);
                SpvPreSlot *s2 = (n->op == IR_ADD) ? spvp_get_slot(plan, n->src2, 0) : NULL;
                int p1 = (s1 && !s1->is_ptr_slot && s1->ssbo_idx >= 0);
                int p2 = (s2 && !s2->is_ptr_slot && s2->ssbo_idx >= 0);
                if (p1 && p2) {
                    fprintf(stderr, "zcc: spirv backend: adding two StorageBuffer pointers unsupported\n");
                    spvp_free_plan(plan);
                    return -1;
                }
                if (p1 || p2) {
                    int idx = p1 ? s1->ssbo_idx : s2->ssbo_idx;
                    SpvPreSlot *d = spvp_get_slot(plan, n->dst, 1);
                    if (d && spvp_merge_ssbo(d, idx, 0)) changed = 1;
                }
            }
        }
    }

    for (int i = 0; i < plan->num_slots; i++) {
        if (plan->slots[i].conflict ||
            (plan->slots[i].ssbo_idx >= 0 && plan->slots[i].has_non_ssbo_ptr)) {
            fprintf(stderr, "zcc: spirv backend: dynamic or mixed aliasing across StorageBuffer bindings unsupported (slot %s)\n", plan->slots[i].name);
            spvp_free_plan(plan);
            return -1;
        }
    }

    /* Validate element types and disallow passing SSBO pointers across calls/rets */
    for (const ir_node_t *n = fn->head; n; n = n->next) {
        if (n->op == IR_NOP || (n->flags & IRF_DEAD)) continue;
        if (n->op == IR_ARG || n->op == IR_RET || n->op == IR_RET2) {
            SpvPreSlot *sv = spvp_get_slot(plan, n->src1, 0);
            if (sv && !sv->is_ptr_slot && sv->ssbo_idx >= 0) {
                fprintf(stderr, "zcc: spirv backend: passing or returning StorageBuffer pointers unsupported in Vulkan 1.0 Logical mode\n");
                spvp_free_plan(plan);
                return -1;
            }
        }
        int acc_ssbo = -1;
        if (n->op == IR_LOAD) {
            SpvPreSlot *s = spvp_get_slot(plan, n->src1, 0);
            if (s && !s->is_ptr_slot && s->ssbo_idx >= 0) acc_ssbo = s->ssbo_idx;
        } else if (n->op == IR_STORE) {
            SpvPreSlot *s = spvp_get_slot(plan, n->dst, 0);
            if (s && !s->is_ptr_slot && s->ssbo_idx >= 0) acc_ssbo = s->ssbo_idx;
        }
        if (acc_ssbo >= 0) {
            if (n->type == IR_TY_I8 || n->type == IR_TY_U8 || n->type == IR_TY_I16 ||
                n->type == IR_TY_U16 || n->type == IR_TY_V4F64 || n->type == IR_TY_V8F64 ||
                n->type == IR_TY_VOID || n->type == IR_TY_PTR) {
                fprintf(stderr, "zcc: spirv backend: unsupported StorageBuffer element type %s (requires 32/64-bit scalar)\n", ir_type_name(n->type));
                spvp_free_plan(plan);
                return -1;
            }
            IrSpvScalarTy et = spvm_scalar_from_ir(n->type);
            int width = (et == IRSPV_T_I64 || et == IRSPV_T_U64 || et == IRSPV_T_F64) ? 8 : 4;
            SpvSsboDesc *sd = &plan->ssbos[acc_ssbo];
            if (!sd->has_access) {
                sd->has_access = 1;
                sd->elem_ty = et;
                sd->stride_bytes = width;
                sd->stride_shift = (width == 8) ? 3 : 2;
            } else if (sd->stride_bytes != width) {
                fprintf(stderr, "zcc: spirv backend: mixed element widths on StorageBuffer binding %u unsupported\n", sd->binding);
                spvp_free_plan(plan);
                return -1;
            }
        }
    }
    return 0;
}

static SpvSlot *spvf_find_slot(SpvFnCtx *ctx, const char *name) {
    if (!name || !name[0]) return NULL;
    for (int i = 0; i < ctx->num_slots; i++) {
        if (strcmp(ctx->slots[i].name, name) == 0) return &ctx->slots[i];
    }
    return NULL;
}

static SpvSlot *spvf_ensure_slot(SpvFnCtx *ctx, const char *name, ir_type_t ir_ty) {
    SpvSlot *ex = spvf_find_slot(ctx, name);
    if (ex) return ex;
    if (ctx->num_slots >= ctx->cap_slots) {
        int nc = ctx->cap_slots ? ctx->cap_slots * 2 : 64;
        SpvSlot *ns = (SpvSlot *)realloc(ctx->slots, (size_t)nc * sizeof(SpvSlot));
        if (!ns) return NULL;
        ctx->slots = ns;
        ctx->cap_slots = nc;
    }
    IrSpvScalarTy st = spvm_scalar_from_ir(ir_ty);
    if (st == IRSPV_T_VOID) st = IRSPV_T_I32;
    uint32_t pty = spvm_ptr_type(ctx->m, SPV_SC_FUNCTION, st);
    uint32_t vid = spvm_fresh_id(ctx->m);
    spvb_op(&ctx->fn_vars, SPV_OP_VARIABLE, 4);
    spvb_push(&ctx->fn_vars, pty);
    spvb_push(&ctx->fn_vars, vid);
    spvb_push(&ctx->fn_vars, SPV_SC_FUNCTION);

    SpvSlot *s = &ctx->slots[ctx->num_slots++];
    memset(s, 0, sizeof(*s));
    strncpy(s->name, name, IR_NAME_MAX - 1);
    s->scalar_ty = st;
    s->orig_ir_ty = ir_ty;
    s->var_id = vid;
    s->ssbo_idx = -1;
    if (ctx->is_entry_fn && ctx->m->entry_plan && ctx->m->entry_plan->active) {
        SpvPreSlot *ps = spvp_get_slot(ctx->m->entry_plan, name, 0);
        if (ps && ps->ssbo_idx >= 0) {
            s->is_ptr_slot = ps->is_ptr_slot;
            s->ssbo_idx = ps->ssbo_idx;
            s->ssbo_off_var = spvm_fresh_id(ctx->m);
            spvb_op(&ctx->fn_vars, SPV_OP_VARIABLE, 4);
            spvb_push(&ctx->fn_vars, spvm_ptr_type(ctx->m, SPV_SC_FUNCTION, IRSPV_T_I32));
            spvb_push(&ctx->fn_vars, s->ssbo_off_var);
            spvb_push(&ctx->fn_vars, SPV_SC_FUNCTION);
        }
    }
    return s;
}

static int spvf_is_signed_scalar(IrSpvScalarTy st) {
    return (st == IRSPV_T_I32 || st == IRSPV_T_I64);
}
static int spvf_is_float_scalar(IrSpvScalarTy st) {
    return (st == IRSPV_T_F32 || st == IRSPV_T_F64);
}
static int spvf_scalar_bits(IrSpvScalarTy st) {
    return (st == IRSPV_T_I64 || st == IRSPV_T_U64 || st == IRSPV_T_F64) ? 64 : 32;
}

static uint32_t spvf_cast(SpvFnCtx *ctx, uint32_t val_id, IrSpvScalarTy from, IrSpvScalarTy to) {
    if (!val_id || from == to || to == IRSPV_T_VOID) return val_id;
    IrSpvMod *m = ctx->m;
    uint32_t to_id = spvm_type_id(m, to);

    /* Convert from Bool first to I32 if target isn't Bool */
    if (from == IRSPV_T_BOOL) {
        uint32_t i32_id = spvm_type_id(m, IRSPV_T_I32);
        uint32_t c1 = spvm_const_bits(m, IRSPV_T_I32, 1);
        uint32_t c0 = spvm_const_bits(m, IRSPV_T_I32, 0);
        uint32_t b32 = spvm_fresh_id(m);
        spvb_op(&ctx->fn_body, SPV_OP_SELECT, 6);
        spvb_push(&ctx->fn_body, i32_id);
        spvb_push(&ctx->fn_body, b32);
        spvb_push(&ctx->fn_body, val_id);
        spvb_push(&ctx->fn_body, c1);
        spvb_push(&ctx->fn_body, c0);
        val_id = b32;
        from = IRSPV_T_I32;
        if (to == IRSPV_T_I32) return val_id;
    }

    if (to == IRSPV_T_BOOL) {
        uint32_t z = spvm_const_bits(m, from, 0);
        uint32_t res = spvm_fresh_id(m);
        uint16_t op = spvf_is_float_scalar(from) ? SPV_OP_FUNORD_NOT_EQUAL : SPV_OP_INOT_EQUAL;
        spvb_op(&ctx->fn_body, op, 5);
        spvb_push(&ctx->fn_body, to_id);
        spvb_push(&ctx->fn_body, res);
        spvb_push(&ctx->fn_body, val_id);
        spvb_push(&ctx->fn_body, z);
        return res;
    }

    int ff = spvf_is_float_scalar(from);
    int tf = spvf_is_float_scalar(to);
    int fb = spvf_scalar_bits(from);
    int tb = spvf_scalar_bits(to);

    uint32_t res = spvm_fresh_id(m);
    if (!ff && !tf) {
        if (fb == tb) {
            spvb_op(&ctx->fn_body, SPV_OP_BITCAST, 4);
        } else {
            spvb_op(&ctx->fn_body, spvf_is_signed_scalar(to) ? SPV_OP_SCONVERT : SPV_OP_UCONVERT, 4);
        }
    } else if (ff && tf) {
        spvb_op(&ctx->fn_body, SPV_OP_FCONVERT, 4);
    } else if (!ff && tf) {
        spvb_op(&ctx->fn_body, spvf_is_signed_scalar(from) ? SPV_OP_CONVERT_STOF : SPV_OP_CONVERT_UTOF, 4);
    } else {
        spvb_op(&ctx->fn_body, spvf_is_signed_scalar(to) ? SPV_OP_CONVERT_FTOS : SPV_OP_CONVERT_FTOU, 4);
    }
    spvb_push(&ctx->fn_body, to_id);
    spvb_push(&ctx->fn_body, res);
    spvb_push(&ctx->fn_body, val_id);
    return res;
}

static uint32_t spvf_load_token(SpvFnCtx *ctx, const char *tok, IrSpvScalarTy want_ty, IrSpvScalarTy *out_src_ty) {
    IrSpvMod *m = ctx->m;
    if (!tok || !tok[0]) {
        if (out_src_ty) *out_src_ty = want_ty;
        return spvm_const_bits(m, want_ty, 0);
    }
    if (tok[0] == '$' || ((tok[0] == '-' || (tok[0] >= '0' && tok[0] <= '9')) && strchr(tok, '%') == NULL)) {
        const char *ns = (tok[0] == '$') ? tok + 1 : tok;
        int64_t iv = strtoll(ns, NULL, 0);
        uint32_t cid = spvm_const_bits(m, want_ty, (uint64_t)iv);
        if (out_src_ty) *out_src_ty = want_ty;
        return cid;
    }
    SpvSlot *s = spvf_find_slot(ctx, tok);
    if (s) {
        uint32_t v = spvm_fresh_id(m);
        uint32_t tid = spvm_type_id(m, s->scalar_ty);
        spvb_op(&ctx->fn_body, SPV_OP_LOAD, 4);
        spvb_push(&ctx->fn_body, tid);
        spvb_push(&ctx->fn_body, v);
        spvb_push(&ctx->fn_body, s->var_id);
        if (out_src_ty) *out_src_ty = s->scalar_ty;
        return spvf_cast(ctx, v, s->scalar_ty, want_ty);
    }
    if (out_src_ty) *out_src_ty = want_ty;
    return spvm_const_bits(m, want_ty, 0);
}

static void spvf_store_slot(SpvFnCtx *ctx, SpvSlot *dst, uint32_t val_id, IrSpvScalarTy val_ty) {
    if (!dst || !val_id) return;
    uint32_t cast_id = spvf_cast(ctx, val_id, val_ty, dst->scalar_ty);
    spvb_op(&ctx->fn_body, SPV_OP_STORE, 3);
    spvb_push(&ctx->fn_body, dst->var_id);
    spvb_push(&ctx->fn_body, cast_id);
}

static SpvSlot *spvf_resolve_mem_slot(SpvFnCtx *ctx, const char *tok) {
    SpvSlot *s = spvf_find_slot(ctx, tok);
    int hops = 0;
    while (s && s->has_alias && hops < 16) {
        SpvSlot *next = spvf_find_slot(ctx, s->alias_target);
        if (!next) break;
        s = next;
        hops++;
    }
    return s;
}

static SpvFuncDecl *spvf_find_decl(SpvFnCtx *ctx, const char *name) {
    for (int i = 0; i < ctx->num_decls; i++) {
        if (strcmp(ctx->decls[i].name, name) == 0) return &ctx->decls[i];
    }
    return NULL;
}

static int spvf_is_builtin_math(const char *name) {
    if (!name) return 0;
    return (strcmp(name, "sqrt") == 0 || strcmp(name, "sqrtf") == 0 ||
            strcmp(name, "fabs") == 0 || strcmp(name, "fabsf") == 0);
}

static uint32_t spvf_ssbo_access_ptr(SpvFnCtx *ctx, SpvSlot *ptr_slot, SpvSsboDesc **sd_out) {
    IrSpvMod *m = ctx->m;
    SpvSsboDesc *sd = &m->entry_plan->ssbos[ptr_slot->ssbo_idx];
    uint32_t off_i32 = spvm_fresh_id(m);
    spvb_op(&ctx->fn_body, SPV_OP_LOAD, 4);
    spvb_push(&ctx->fn_body, spvm_type_id(m, IRSPV_T_I32));
    spvb_push(&ctx->fn_body, off_i32);
    spvb_push(&ctx->fn_body, ptr_slot->ssbo_off_var);

    uint32_t u32_tid = spvm_type_id(m, IRSPV_T_U32);
    uint32_t off_u32 = spvm_fresh_id(m);
    spvb_op(&ctx->fn_body, SPV_OP_BITCAST, 4);
    spvb_push(&ctx->fn_body, u32_tid);
    spvb_push(&ctx->fn_body, off_u32);
    spvb_push(&ctx->fn_body, off_i32);

    uint32_t sh_c = spvm_const_bits(m, IRSPV_T_U32, (uint64_t)sd->stride_shift);
    uint32_t elem_idx = spvm_fresh_id(m);
    spvb_op(&ctx->fn_body, SPV_OP_SHR_LOGICAL, 5);
    spvb_push(&ctx->fn_body, u32_tid);
    spvb_push(&ctx->fn_body, elem_idx);
    spvb_push(&ctx->fn_body, off_u32);
    spvb_push(&ctx->fn_body, sh_c);

    uint32_t u32_0 = spvm_const_bits(m, IRSPV_T_U32, 0);
    uint32_t ptr_elem = spvm_fresh_id(m);
    spvb_op(&ctx->fn_body, SPV_OP_ACCESS_CHAIN, 6);
    spvb_push(&ctx->fn_body, sd->ptr_elem_tid);
    spvb_push(&ctx->fn_body, ptr_elem);
    spvb_push(&ctx->fn_body, sd->var_id);
    spvb_push(&ctx->fn_body, u32_0);
    spvb_push(&ctx->fn_body, elem_idx);
    if (sd_out) *sd_out = sd;
    return ptr_elem;
}

/* ========================================================================= */
/* Emit Single IR Instruction to SPIR-V                                      */
/* ========================================================================= */

static int spvf_emit_insn(SpvFnCtx *ctx, const ir_node_t *n,
                          const ir_node_t **pending_args, int *pending_count) {
    IrSpvMod *m = ctx->m;
    SpvSlot *dst = n->dst[0] ? spvf_find_slot(ctx, n->dst) : NULL;

    switch (n->op) {
    case IR_NOP:
    case IR_LABEL:
        return 0;

    case IR_ARG:
        if (*pending_count < 16) pending_args[(*pending_count)++] = n;
        return 0;

    case IR_CONST: {
        if (!dst) return 0;
        IrSpvScalarTy st = dst->scalar_ty;
        uint64_t bits = (uint64_t)n->imm;
        if (st == IRSPV_T_F32 && n->type != IR_TY_F32) {
            float fv = (float)n->imm;
            uint32_t u = 0;
            memcpy(&u, &fv, sizeof(u));
            bits = (uint64_t)u;
        } else if (st == IRSPV_T_F64 && n->type != IR_TY_F64) {
            double dv = (double)n->imm;
            memcpy(&bits, &dv, sizeof(bits));
        }
        uint32_t cid = spvm_const_bits(m, st, bits);
        spvf_store_slot(ctx, dst, cid, st);
        return 0;
    }

    case IR_FCONST: {
        if (!dst) return 0;
        IrSpvScalarTy cst = (n->type == IR_TY_F32) ? IRSPV_T_F32 : IRSPV_T_F64;
        uint32_t cid = spvm_const_bits(m, cst, (uint64_t)n->imm);
        spvf_store_slot(ctx, dst, cid, cst);
        return 0;
    }

    case IR_ALLOCA:
        /* Stack slot backing variable already created in spvf_ensure_slot */
        if (dst) {
            uint32_t z = spvm_const_bits(m, dst->scalar_ty, 0);
            spvf_store_slot(ctx, dst, z, dst->scalar_ty);
        }
        return 0;

    case IR_ADDR: {
        if (!dst) return 0;
        SpvSlot *target = spvf_resolve_mem_slot(ctx, n->src1);
        if (target) {
            dst->has_alias = 1;
            strncpy(dst->alias_target, target->name, IR_NAME_MAX - 1);
            dst->alias_target[IR_NAME_MAX - 1] = '\0';
        }
        uint32_t z = spvm_const_bits(m, dst->scalar_ty, 0);
        spvf_store_slot(ctx, dst, z, dst->scalar_ty);
        return 0;
    }

    case IR_LOAD: {
        if (!dst) return 0;
        SpvSlot *direct = spvf_find_slot(ctx, n->src1);
        if (direct && !direct->is_ptr_slot && direct->ssbo_idx >= 0 && m->entry_plan) {
            SpvSsboDesc *sd = NULL;
            uint32_t ptr_elem = spvf_ssbo_access_ptr(ctx, direct, &sd);
            uint32_t val_id = spvm_fresh_id(m);
            spvb_op(&ctx->fn_body, SPV_OP_LOAD, 4);
            spvb_push(&ctx->fn_body, sd->elem_tid);
            spvb_push(&ctx->fn_body, val_id);
            spvb_push(&ctx->fn_body, ptr_elem);
            spvf_store_slot(ctx, dst, val_id, sd->elem_ty);
            return 0;
        }
        SpvSlot *src = spvf_resolve_mem_slot(ctx, n->src1);
        if (!src) {
            uint32_t z = spvm_const_bits(m, dst->scalar_ty, 0);
            spvf_store_slot(ctx, dst, z, dst->scalar_ty);
            return 0;
        }
        if (src->is_ptr_slot && src->ssbo_idx >= 0 && dst->ssbo_idx >= 0 && !dst->is_ptr_slot) {
            uint32_t off_v = spvm_fresh_id(m);
            spvb_op(&ctx->fn_body, SPV_OP_LOAD, 4);
            spvb_push(&ctx->fn_body, spvm_type_id(m, IRSPV_T_I32));
            spvb_push(&ctx->fn_body, off_v);
            spvb_push(&ctx->fn_body, src->ssbo_off_var);
            spvb_op(&ctx->fn_body, SPV_OP_STORE, 3);
            spvb_push(&ctx->fn_body, dst->ssbo_off_var);
            spvb_push(&ctx->fn_body, off_v);
            spvf_store_slot(ctx, dst, spvm_const_bits(m, dst->scalar_ty, (uint64_t)(dst->ssbo_idx + 1)), dst->scalar_ty);
            return 0;
        }
        uint32_t v = spvf_load_token(ctx, src->name, dst->scalar_ty, NULL);
        spvf_store_slot(ctx, dst, v, dst->scalar_ty);
        return 0;
    }

    case IR_STORE: {
        SpvSlot *direct = spvf_find_slot(ctx, n->dst);
        if (direct && !direct->is_ptr_slot && direct->ssbo_idx >= 0 && m->entry_plan) {
            SpvSsboDesc *sd = NULL;
            uint32_t ptr_elem = spvf_ssbo_access_ptr(ctx, direct, &sd);
            uint32_t v = spvf_load_token(ctx, n->src1, sd->elem_ty, NULL);
            spvb_op(&ctx->fn_body, SPV_OP_STORE, 3);
            spvb_push(&ctx->fn_body, ptr_elem);
            spvb_push(&ctx->fn_body, v);
            return 0;
        }
        SpvSlot *addr = spvf_resolve_mem_slot(ctx, n->dst);
        if (!addr) return 0;
        if (n->imm == 0 && addr->is_ptr_slot && addr->ssbo_idx >= 0) {
            SpvSlot *sv = spvf_find_slot(ctx, n->src1);
            if (sv && !sv->is_ptr_slot && sv->ssbo_idx >= 0 && sv->ssbo_off_var) {
                uint32_t off_v = spvm_fresh_id(m);
                spvb_op(&ctx->fn_body, SPV_OP_LOAD, 4);
                spvb_push(&ctx->fn_body, spvm_type_id(m, IRSPV_T_I32));
                spvb_push(&ctx->fn_body, off_v);
                spvb_push(&ctx->fn_body, sv->ssbo_off_var);
                spvb_op(&ctx->fn_body, SPV_OP_STORE, 3);
                spvb_push(&ctx->fn_body, addr->ssbo_off_var);
                spvb_push(&ctx->fn_body, off_v);
                spvf_store_slot(ctx, addr, spvm_const_bits(m, addr->scalar_ty, (uint64_t)(addr->ssbo_idx + 1)), addr->scalar_ty);
                return 0;
            }
        }
        if (n->imm > 0) {
            SpvSlot *src = spvf_resolve_mem_slot(ctx, n->src1);
            uint32_t v = src ? spvf_load_token(ctx, src->name, addr->scalar_ty, NULL)
                             : spvm_const_bits(m, addr->scalar_ty, 0);
            spvf_store_slot(ctx, addr, v, addr->scalar_ty);
        } else {
            uint32_t v = spvf_load_token(ctx, n->src1, addr->scalar_ty, NULL);
            spvf_store_slot(ctx, addr, v, addr->scalar_ty);
        }
        return 0;
    }

    case IR_COPY:
    case IR_CAST:
    case IR_ITOF:
    case IR_FTOI:
    case IR_FPEXT:
    case IR_FPTRUNC: {
        if (!dst) return 0;
        SpvSlot *s1 = spvf_find_slot(ctx, n->src1);
        if ((n->op == IR_CAST || n->op == IR_COPY) && s1 && !s1->is_ptr_slot &&
            s1->ssbo_idx >= 0 && !dst->is_ptr_slot && dst->ssbo_idx >= 0) {
            uint32_t off_v = spvm_fresh_id(m);
            spvb_op(&ctx->fn_body, SPV_OP_LOAD, 4);
            spvb_push(&ctx->fn_body, spvm_type_id(m, IRSPV_T_I32));
            spvb_push(&ctx->fn_body, off_v);
            spvb_push(&ctx->fn_body, s1->ssbo_off_var);
            spvb_op(&ctx->fn_body, SPV_OP_STORE, 3);
            spvb_push(&ctx->fn_body, dst->ssbo_off_var);
            spvb_push(&ctx->fn_body, off_v);
            spvf_store_slot(ctx, dst, spvm_const_bits(m, dst->scalar_ty, (uint64_t)(dst->ssbo_idx + 1)), dst->scalar_ty);
            return 0;
        }
        if (n->op == IR_CAST || n->op == IR_COPY) {
            if (s1 && s1->has_alias && dst->orig_ir_ty == IR_TY_PTR) {
                dst->has_alias = 1;
                snprintf(dst->alias_target, IR_NAME_MAX, "%s", s1->alias_target);
            }
        }
        IrSpvScalarTy src_ty = s1 ? s1->scalar_ty : spvm_scalar_from_ir(n->type);
        if (n->op == IR_FPEXT && !spvf_is_float_scalar(src_ty)) src_ty = IRSPV_T_F32;
        if (n->op == IR_FPTRUNC && !spvf_is_float_scalar(src_ty)) src_ty = IRSPV_T_F64;
        uint32_t v = spvf_load_token(ctx, n->src1, src_ty, NULL);
        spvf_store_slot(ctx, dst, v, src_ty);
        return 0;
    }

    case IR_NEG:
    case IR_FNEG:
    case IR_NOT: {
        if (!dst) return 0;
        IrSpvScalarTy op_ty = (n->op == IR_FNEG)
            ? ((n->type == IR_TY_F32) ? IRSPV_T_F32 : IRSPV_T_F64)
            : dst->scalar_ty;
        if (n->op != IR_NOT && op_ty == IRSPV_T_U32) op_ty = IRSPV_T_I32;
        if (n->op != IR_NOT && op_ty == IRSPV_T_U64) op_ty = IRSPV_T_I64;
        uint32_t a = spvf_load_token(ctx, n->src1, op_ty, NULL);
        uint32_t res = spvm_fresh_id(m);
        uint16_t spv_op = (n->op == IR_NOT) ? SPV_OP_NOT
                        : (spvf_is_float_scalar(op_ty) ? SPV_OP_FNEGATE : SPV_OP_SNEGATE);
        spvb_op(&ctx->fn_body, spv_op, 4);
        spvb_push(&ctx->fn_body, spvm_type_id(m, op_ty));
        spvb_push(&ctx->fn_body, res);
        spvb_push(&ctx->fn_body, a);
        spvf_store_slot(ctx, dst, res, op_ty);
        return 0;
    }

    case IR_ADD: case IR_SUB: case IR_MUL: case IR_DIV: case IR_MOD:
    case IR_AND: case IR_OR:  case IR_XOR: case IR_SHL: case IR_SHR:
    case IR_FADD: case IR_FSUB: case IR_FMUL: case IR_FDIV: {
        if (!dst) return 0;
        if ((n->op == IR_ADD || n->op == IR_SUB) && !dst->is_ptr_slot && dst->ssbo_idx >= 0) {
            SpvSlot *p1 = spvf_find_slot(ctx, n->src1);
            SpvSlot *p2 = (n->op == IR_ADD) ? spvf_find_slot(ctx, n->src2) : NULL;
            SpvSlot *base_p = (p1 && !p1->is_ptr_slot && p1->ssbo_idx >= 0) ? p1 : p2;
            if (base_p && base_p->ssbo_off_var) {
                const char *delta_tok = (base_p == p1) ? n->src2 : n->src1;
                uint32_t base_off = spvm_fresh_id(m);
                spvb_op(&ctx->fn_body, SPV_OP_LOAD, 4);
                spvb_push(&ctx->fn_body, spvm_type_id(m, IRSPV_T_I32));
                spvb_push(&ctx->fn_body, base_off);
                spvb_push(&ctx->fn_body, base_p->ssbo_off_var);

                uint32_t d_i32 = spvf_load_token(ctx, delta_tok, IRSPV_T_I32, NULL);
                uint32_t res_off = spvm_fresh_id(m);
                spvb_op(&ctx->fn_body, (n->op == IR_SUB) ? SPV_OP_ISUB : SPV_OP_IADD, 5);
                spvb_push(&ctx->fn_body, spvm_type_id(m, IRSPV_T_I32));
                spvb_push(&ctx->fn_body, res_off);
                spvb_push(&ctx->fn_body, base_off);
                spvb_push(&ctx->fn_body, d_i32);

                spvb_op(&ctx->fn_body, SPV_OP_STORE, 3);
                spvb_push(&ctx->fn_body, dst->ssbo_off_var);
                spvb_push(&ctx->fn_body, res_off);
                spvf_store_slot(ctx, dst, spvm_const_bits(m, dst->scalar_ty, (uint64_t)(dst->ssbo_idx + 1)), dst->scalar_ty);
                return 0;
            }
        }
        int is_flt_op = (n->op >= IR_FADD && n->op <= IR_FDIV);
        IrSpvScalarTy op_ty = is_flt_op
            ? ((n->type == IR_TY_F32) ? IRSPV_T_F32 : IRSPV_T_F64)
            : spvm_scalar_from_ir(n->type == IR_TY_VOID ? dst->orig_ir_ty : n->type);
        if (!is_flt_op && spvf_is_float_scalar(op_ty) &&
            (n->op == IR_AND || n->op == IR_OR || n->op == IR_XOR || n->op == IR_SHL || n->op == IR_SHR || n->op == IR_MOD)) {
            op_ty = IRSPV_T_I32;
        }
        uint32_t a = spvf_load_token(ctx, n->src1, op_ty, NULL);
        uint32_t b = spvf_load_token(ctx, n->src2, op_ty, NULL);
        int is_uns = !spvf_is_signed_scalar(op_ty);
        int flt = spvf_is_float_scalar(op_ty);
        uint16_t spv_op = SPV_OP_IADD;
        switch (n->op) {
        case IR_ADD:  case IR_FADD: spv_op = flt ? SPV_OP_FADD : SPV_OP_IADD; break;
        case IR_SUB:  case IR_FSUB: spv_op = flt ? SPV_OP_FSUB : SPV_OP_ISUB; break;
        case IR_MUL:  case IR_FMUL: spv_op = flt ? SPV_OP_FMUL : SPV_OP_IMUL; break;
        case IR_DIV:  case IR_FDIV: spv_op = flt ? SPV_OP_FDIV : (is_uns ? SPV_OP_UDIV : SPV_OP_SDIV); break;
        case IR_MOD:  spv_op = is_uns ? SPV_OP_UMOD : SPV_OP_SREM; break;
        case IR_AND:  spv_op = SPV_OP_BITWISE_AND; break;
        case IR_OR:   spv_op = SPV_OP_BITWISE_OR;  break;
        case IR_XOR:  spv_op = SPV_OP_BITWISE_XOR; break;
        case IR_SHL:  spv_op = SPV_OP_SHL;         break;
        case IR_SHR:  spv_op = is_uns ? SPV_OP_SHR_LOGICAL : SPV_OP_SHR_ARITHMETIC; break;
        default: break;
        }
        uint32_t res = spvm_fresh_id(m);
        spvb_op(&ctx->fn_body, spv_op, 5);
        spvb_push(&ctx->fn_body, spvm_type_id(m, op_ty));
        spvb_push(&ctx->fn_body, res);
        spvb_push(&ctx->fn_body, a);
        spvb_push(&ctx->fn_body, b);
        spvf_store_slot(ctx, dst, res, op_ty);
        return 0;
    }

    case IR_FMA:
    case IR_FNMA: {
        if (!dst) return 0;
        IrSpvScalarTy fty = (n->type == IR_TY_F32) ? IRSPV_T_F32 : IRSPV_T_F64;
        uint32_t a = spvf_load_token(ctx, n->src1, fty, NULL);
        uint32_t b = spvf_load_token(ctx, n->src2, fty, NULL);
        uint32_t c = spvf_load_token(ctx, n->label, fty, NULL);
        if (n->op == IR_FNMA) {
            uint32_t na = spvm_fresh_id(m);
            spvb_op(&ctx->fn_body, SPV_OP_FNEGATE, 4);
            spvb_push(&ctx->fn_body, spvm_type_id(m, fty));
            spvb_push(&ctx->fn_body, na);
            spvb_push(&ctx->fn_body, a);
            a = na;
        }
        uint32_t prod = spvm_fresh_id(m);
        spvb_op(&ctx->fn_body, SPV_OP_FMUL, 5);
        spvb_push(&ctx->fn_body, spvm_type_id(m, fty));
        spvb_push(&ctx->fn_body, prod);
        spvb_push(&ctx->fn_body, a);
        spvb_push(&ctx->fn_body, b);
        uint32_t res = spvm_fresh_id(m);
        spvb_op(&ctx->fn_body, SPV_OP_FADD, 5);
        spvb_push(&ctx->fn_body, spvm_type_id(m, fty));
        spvb_push(&ctx->fn_body, res);
        spvb_push(&ctx->fn_body, prod);
        spvb_push(&ctx->fn_body, c);
        spvf_store_slot(ctx, dst, res, fty);
        return 0;
    }

    case IR_EQ: case IR_NE: case IR_LT: case IR_LE: case IR_GT: case IR_GE: {
        SpvSlot *s1 = spvf_find_slot(ctx, n->src1);
        IrSpvScalarTy cty = (n->type != IR_TY_VOID) ? spvm_scalar_from_ir(n->type)
                          : (s1 ? s1->scalar_ty : IRSPV_T_I32);
        if (s1 && spvf_scalar_bits(s1->scalar_ty) == 64 && spvf_scalar_bits(cty) == 32 && n->type == IR_TY_VOID) {
            cty = s1->scalar_ty;
        }
        uint32_t a = spvf_load_token(ctx, n->src1, cty, NULL);
        uint32_t b = spvf_load_token(ctx, n->src2, cty, NULL);
        int is_uns = !spvf_is_signed_scalar(cty);
        int flt = spvf_is_float_scalar(cty);
        uint16_t spv_op = SPV_OP_IEQUAL;
        switch (n->op) {
        case IR_EQ: spv_op = flt ? SPV_OP_FORD_EQUAL : SPV_OP_IEQUAL; break;
        case IR_NE: spv_op = flt ? SPV_OP_FUNORD_NOT_EQUAL : SPV_OP_INOT_EQUAL; break;
        case IR_LT: spv_op = flt ? SPV_OP_FORD_LESS_THAN : (is_uns ? SPV_OP_ULESS_THAN : SPV_OP_SLESS_THAN); break;
        case IR_LE: spv_op = flt ? SPV_OP_FORD_LESS_THAN_EQUAL : (is_uns ? SPV_OP_ULESS_THAN_EQUAL : SPV_OP_SLESS_THAN_EQUAL); break;
        case IR_GT: spv_op = flt ? SPV_OP_FORD_GREATER_THAN : (is_uns ? SPV_OP_UGREATER_THAN : SPV_OP_SGREATER_THAN); break;
        case IR_GE: spv_op = flt ? SPV_OP_FORD_GREATER_THAN_EQUAL : (is_uns ? SPV_OP_UGREATER_THAN_EQUAL : SPV_OP_SGREATER_THAN_EQUAL); break;
        default: break;
        }
        uint32_t bres = spvm_fresh_id(m);
        spvb_op(&ctx->fn_body, spv_op, 5);
        spvb_push(&ctx->fn_body, spvm_type_id(m, IRSPV_T_BOOL));
        spvb_push(&ctx->fn_body, bres);
        spvb_push(&ctx->fn_body, a);
        spvb_push(&ctx->fn_body, b);
        if (dst) spvf_store_slot(ctx, dst, bres, IRSPV_T_BOOL);
        return 0;
    }

    case IR_FCMP_OEQ: case IR_FCMP_ONE: case IR_FCMP_OLT: case IR_FCMP_OLE:
    case IR_FCMP_OGT: case IR_FCMP_OGE: case IR_FCMP_ORD: case IR_FCMP_UNO:
    case IR_FCMP_UEQ: case IR_FCMP_UNE: case IR_FCMP_ULT: case IR_FCMP_ULE:
    case IR_FCMP_UGT: case IR_FCMP_UGE: {
        SpvSlot *s1 = spvf_find_slot(ctx, n->src1);
        SpvSlot *s2 = spvf_find_slot(ctx, n->src2);
        IrSpvScalarTy fty = IRSPV_T_F64;
        if (n->type == IR_TY_F32 || n->type == IR_TY_F64) fty = spvm_scalar_from_ir(n->type);
        else if (s1 && spvf_is_float_scalar(s1->scalar_ty)) fty = s1->scalar_ty;
        else if (s2 && spvf_is_float_scalar(s2->scalar_ty)) fty = s2->scalar_ty;
        uint32_t a = spvf_load_token(ctx, n->src1, fty, NULL);
        uint32_t b = spvf_load_token(ctx, n->src2, fty, NULL);
        uint32_t btid = spvm_type_id(m, IRSPV_T_BOOL);
        uint32_t bres = spvm_fresh_id(m);
        if (n->op == IR_FCMP_UNO || n->op == IR_FCMP_ORD) {
            uint32_t na = spvm_fresh_id(m), nb = spvm_fresh_id(m), any_nan = spvm_fresh_id(m);
            spvb_op(&ctx->fn_body, SPV_OP_IS_NAN, 4); spvb_push(&ctx->fn_body, btid); spvb_push(&ctx->fn_body, na); spvb_push(&ctx->fn_body, a);
            spvb_op(&ctx->fn_body, SPV_OP_IS_NAN, 4); spvb_push(&ctx->fn_body, btid); spvb_push(&ctx->fn_body, nb); spvb_push(&ctx->fn_body, b);
            spvb_op(&ctx->fn_body, SPV_OP_LOGICAL_OR, 5); spvb_push(&ctx->fn_body, btid); spvb_push(&ctx->fn_body, (n->op == IR_FCMP_UNO) ? bres : any_nan); spvb_push(&ctx->fn_body, na); spvb_push(&ctx->fn_body, nb);
            if (n->op == IR_FCMP_ORD) {
                spvb_op(&ctx->fn_body, SPV_OP_LOGICAL_NOT, 4); spvb_push(&ctx->fn_body, btid); spvb_push(&ctx->fn_body, bres); spvb_push(&ctx->fn_body, any_nan);
            }
        } else {
            uint16_t fop = SPV_OP_FORD_EQUAL;
            switch (n->op) {
            case IR_FCMP_OEQ: fop = SPV_OP_FORD_EQUAL; break;
            case IR_FCMP_ONE: fop = SPV_OP_FORD_NOT_EQUAL; break;
            case IR_FCMP_OLT: fop = SPV_OP_FORD_LESS_THAN; break;
            case IR_FCMP_OLE: fop = SPV_OP_FORD_LESS_THAN_EQUAL; break;
            case IR_FCMP_OGT: fop = SPV_OP_FORD_GREATER_THAN; break;
            case IR_FCMP_OGE: fop = SPV_OP_FORD_GREATER_THAN_EQUAL; break;
            case IR_FCMP_UEQ: fop = SPV_OP_FUNORD_EQUAL; break;
            case IR_FCMP_UNE: fop = SPV_OP_FUNORD_NOT_EQUAL; break;
            case IR_FCMP_ULT: fop = SPV_OP_FUNORD_LESS_THAN; break;
            case IR_FCMP_ULE: fop = SPV_OP_FUNORD_LESS_THAN_EQUAL; break;
            case IR_FCMP_UGT: fop = SPV_OP_FUNORD_GREATER_THAN; break;
            case IR_FCMP_UGE: fop = SPV_OP_FUNORD_GREATER_THAN_EQ; break;
            default: break;
            }
            spvb_op(&ctx->fn_body, fop, 5);
            spvb_push(&ctx->fn_body, btid);
            spvb_push(&ctx->fn_body, bres);
            spvb_push(&ctx->fn_body, a);
            spvb_push(&ctx->fn_body, b);
        }
        if (dst) spvf_store_slot(ctx, dst, bres, IRSPV_T_BOOL);
        return 0;
    }

    case IR_CALL: {
        int nargs = *pending_count;
        *pending_count = 0;
        if (!n->label[0] || n->label[0] == '%') {
            fprintf(stderr, "zcc: spirv backend: indirect function call unsupported\n");
            return -1;
        }
        if (spvf_is_builtin_math(n->label)) {
            int is_f32 = (strcmp(n->label, "sqrtf") == 0 || strcmp(n->label, "fabsf") == 0);
            int is_abs = (strcmp(n->label, "fabs") == 0 || strcmp(n->label, "fabsf") == 0);
            IrSpvScalarTy fty = is_f32 ? IRSPV_T_F32 : IRSPV_T_F64;
            uint32_t a0 = (nargs > 0) ? spvf_load_token(ctx, pending_args[0]->src1, fty, NULL)
                                      : spvm_const_bits(m, fty, 0);
            uint32_t res = spvm_fresh_id(m);
            spvb_op(&ctx->fn_body, SPV_OP_EXT_INST, 6);
            spvb_push(&ctx->fn_body, spvm_type_id(m, fty));
            spvb_push(&ctx->fn_body, res);
            spvb_push(&ctx->fn_body, m->glsl_id);
            spvb_push(&ctx->fn_body, is_abs ? GLSL_FABS : GLSL_SQRT);
            spvb_push(&ctx->fn_body, a0);
            if (dst) spvf_store_slot(ctx, dst, res, fty);
            return 0;
        }
        SpvFuncDecl *callee = spvf_find_decl(ctx, n->label);
        if (!callee) {
            fprintf(stderr, "zcc: spirv backend: unresolved external call '%s' (host libc unavailable in SPIR-V shaders)\n", n->label);
            return -1;
        }
        uint32_t argv_ids[16];
        int np = callee->n_params < 16 ? callee->n_params : 16;
        for (int a = 0; a < np; a++) {
            if (a < nargs) argv_ids[a] = spvf_load_token(ctx, pending_args[a]->src1, callee->param_tys[a], NULL);
            else argv_ids[a] = spvm_const_bits(m, callee->param_tys[a], 0);
        }
        uint32_t res = spvm_fresh_id(m);
        spvb_op(&ctx->fn_body, SPV_OP_FUNCTION_CALL, (uint16_t)(4 + np));
        spvb_push(&ctx->fn_body, spvm_type_id(m, callee->ret_ty));
        spvb_push(&ctx->fn_body, res);
        spvb_push(&ctx->fn_body, callee->fn_id);
        for (int a = 0; a < np; a++) spvb_push(&ctx->fn_body, argv_ids[a]);
        if (dst && callee->ret_ty != IRSPV_T_VOID) {
            spvf_store_slot(ctx, dst, res, callee->ret_ty);
        }
        return 0;
    }

    default:
        /* Fail closed cleanly or ignore benign annotations */
        return 0;
    }
}

/* ========================================================================= */
/* CFG Builder + Structured Loop/Switch Lowering per Function                */
/* ========================================================================= */

static int spv_cfg_find_or_add(SpvBlock **blks, int *cnt, int *cap, const char *lbl) {
    if (lbl && lbl[0]) {
        for (int i = 0; i < *cnt; i++) {
            if (blks[0][i].label && strcmp(blks[0][i].label, lbl) == 0) return i;
        }
    }
    if (*cnt >= *cap) {
        int nc = *cap ? *cap * 2 : 16;
        SpvBlock *nb = (SpvBlock *)realloc(*blks, (size_t)nc * sizeof(SpvBlock));
        if (!nb) return -1;
        *blks = nb;
        *cap = nc;
    }
    int id = (*cnt)++;
    memset(&(*blks)[id], 0, sizeof(SpvBlock));
    (*blks)[id].label = lbl;
    (*blks)[id].target = -1;
    (*blks)[id].fall = -1;
    return id;
}

static int spv_blk_add_insn(SpvBlock *blk, const ir_node_t *n) {
    if (blk->num_insns >= blk->cap_insns) {
        int nc = blk->cap_insns ? blk->cap_insns * 2 : 16;
        const ir_node_t **ni = (const ir_node_t **)realloc((void *)blk->insns, (size_t)nc * sizeof(ir_node_t *));
        if (!ni) return -1;
        blk->insns = ni;
        blk->cap_insns = nc;
    }
    blk->insns[blk->num_insns++] = n;
    return 0;
}

static int spvf_is_vreg(const char *s) {
    if (!s || s[0] != '%' || !s[1]) return 0;
    if (strncmp(s, "%stack_", 7) == 0) return 0;
    return 1;
}

static int spvf_lower_function(IrSpvMod *m, const ir_func_t *ir_fn,
                               SpvFuncDecl *decls, int num_decls,
                               const SpvFuncDecl *self_decl, int is_entry_fn) {
    SpvFnCtx ctx;
    memset(&ctx, 0, sizeof(ctx));
    ctx.m = m;
    ctx.ir_fn = ir_fn;
    ctx.decls = decls;
    ctx.num_decls = num_decls;
    ctx.is_entry_fn = is_entry_fn;
    spvb_init(&ctx.fn_vars);
    spvb_init(&ctx.fn_body);

    /* Pre-seed parameter stack slots with their true ABI parameter types */
    for (int p = 0; p < self_decl->n_params; p++) {
        char sbuf[32];
        snprintf(sbuf, sizeof(sbuf), "%%stack_%d", -8 * (p + 1));
        ir_type_t it = (p < 8 && ir_fn->param_types[p] != IR_TY_VOID) ? ir_fn->param_types[p] : IR_TY_I32;
        spvf_ensure_slot(&ctx, sbuf, it);
    }

    /* Resolve virtual-register -> %stack_* alias map so concrete loads/stores determine stack slot type */
    typedef struct { char vreg[IR_NAME_MAX]; char stack[IR_NAME_MAX]; } SpvAliasPair;
    int alias_cap = 256, alias_cnt = 0;
    SpvAliasPair *aliases = (SpvAliasPair *)malloc((size_t)alias_cap * sizeof(SpvAliasPair));
    if (aliases) {
        for (const ir_node_t *n = ir_fn->head; n; n = n->next) {
            if (n->op == IR_NOP || (n->flags & IRF_DEAD)) continue;
            const char *stk_match = NULL;
            if (n->op == IR_ADDR && n->dst[0] && strncmp(n->src1, "%stack_", 7) == 0) {
                stk_match = n->src1;
            } else if ((n->op == IR_CAST || n->op == IR_COPY) && n->dst[0] && n->src1[0]) {
                for (int ai = alias_cnt - 1; ai >= 0; ai--) {
                    if (strcmp(aliases[ai].vreg, n->src1) == 0) {
                        stk_match = aliases[ai].stack;
                        break;
                    }
                }
            }
            if (stk_match) {
                if (alias_cnt >= alias_cap) {
                    alias_cap *= 2;
                    SpvAliasPair *na = (SpvAliasPair *)realloc(aliases, (size_t)alias_cap * sizeof(SpvAliasPair));
                    if (!na) break;
                    aliases = na;
                }
                snprintf(aliases[alias_cnt].vreg, IR_NAME_MAX, "%s", n->dst);
                snprintf(aliases[alias_cnt].stack, IR_NAME_MAX, "%s", stk_match);
                alias_cnt++;
            }
        }
        /* Create stack slots from concrete non-ADDR accesses before IR_ADDR fallback */
        for (const ir_node_t *n = ir_fn->head; n; n = n->next) {
            if (n->op == IR_NOP || (n->flags & IRF_DEAD) || n->type == IR_TY_VOID) continue;
            if (n->op == IR_LOAD && strncmp(n->src1, "%stack_", 7) == 0) {
                spvf_ensure_slot(&ctx, n->src1, n->type);
            } else if (n->op == IR_STORE && n->imm == 0 && strncmp(n->dst, "%stack_", 7) == 0) {
                spvf_ensure_slot(&ctx, n->dst, n->type);
            } else if (n->op == IR_LOAD) {
                for (int ai = alias_cnt - 1; ai >= 0; ai--) {
                    if (strcmp(aliases[ai].vreg, n->src1) == 0) {
                        spvf_ensure_slot(&ctx, aliases[ai].stack, n->type);
                        break;
                    }
                }
            } else if (n->op == IR_STORE && n->imm == 0) {
                for (int ai = alias_cnt - 1; ai >= 0; ai--) {
                    if (strcmp(aliases[ai].vreg, n->dst) == 0) {
                        spvf_ensure_slot(&ctx, aliases[ai].stack, n->type);
                        break;
                    }
                }
            }
        }
        free(aliases);
    }

    /* Ensure all remaining stack slots and virtual register slots exist */
    for (const ir_node_t *n = ir_fn->head; n; n = n->next) {
        if (n->op == IR_NOP || (n->flags & IRF_DEAD)) continue;
        if (strncmp(n->src1, "%stack_", 7) == 0) {
            spvf_ensure_slot(&ctx, n->src1, n->op == IR_ADDR ? IR_TY_I64 : n->type);
        }
        if (strncmp(n->src2, "%stack_", 7) == 0) {
            spvf_ensure_slot(&ctx, n->src2, n->type);
        }
        if (n->op == IR_STORE && strncmp(n->dst, "%stack_", 7) == 0) {
            spvf_ensure_slot(&ctx, n->dst, n->type);
        }
        if (n->dst[0] && n->op != IR_STORE && spvf_is_vreg(n->dst)) {
            ir_type_t dt = n->type;
            if (n->op >= IR_EQ && n->op <= IR_GE) dt = IR_TY_I32;
            if (n->op >= IR_FCMP_OEQ && n->op <= IR_FCMP_UGE) dt = IR_TY_I32;
            spvf_ensure_slot(&ctx, n->dst, dt);
        }
        if (spvf_is_vreg(n->src1)) spvf_ensure_slot(&ctx, n->src1, n->type == IR_TY_VOID ? IR_TY_I32 : n->type);
        if (spvf_is_vreg(n->src2)) spvf_ensure_slot(&ctx, n->src2, n->type == IR_TY_VOID ? IR_TY_I32 : n->type);
        if ((n->op == IR_FMA || n->op == IR_FNMA) && spvf_is_vreg(n->label)) {
            spvf_ensure_slot(&ctx, n->label, n->type);
        }
    }

    /* Partition flat instruction stream into basic blocks */
    SpvBlock *blks = NULL;
    int nblks = 0, cap_blks = 0;
    for (const ir_node_t *n = ir_fn->head; n; n = n->next) {
        if (n->op == IR_NOP || (n->flags & IRF_DEAD)) continue;
        if (n->op == IR_LABEL && n->label[0]) spv_cfg_find_or_add(&blks, &nblks, &cap_blks, n->label);
    }
    int cur = spv_cfg_find_or_add(&blks, &nblks, &cap_blks, "");
    for (const ir_node_t *n = ir_fn->head; n; n = n->next) {
        if (n->op == IR_NOP || (n->flags & IRF_DEAD)) continue;
        if (n->op == IR_LABEL) {
            int lb = spv_cfg_find_or_add(&blks, &nblks, &cap_blks, n->label);
            if (cur >= 0 && cur != lb && blks[cur].term_kind == 0 && blks[cur].fall < 0) blks[cur].fall = lb;
            cur = lb;
            continue;
        }
        if (cur < 0) cur = spv_cfg_find_or_add(&blks, &nblks, &cap_blks, "");
        if (n->op == IR_BR) {
            blks[cur].term_kind = 1;
            blks[cur].term = n;
            blks[cur].target = spv_cfg_find_or_add(&blks, &nblks, &cap_blks, n->label);
            cur = -1;
        } else if (n->op == IR_BR_IF) {
            int fall_id = spv_cfg_find_or_add(&blks, &nblks, &cap_blks, "");
            blks[cur].term_kind = 2;
            blks[cur].term = n;
            blks[cur].target = spv_cfg_find_or_add(&blks, &nblks, &cap_blks, n->label);
            blks[cur].fall = fall_id;
            cur = fall_id;
        } else if (n->op == IR_RET || n->op == IR_RET2) {
            blks[cur].term_kind = 3;
            blks[cur].term = n;
            cur = -1;
        } else {
            spv_blk_add_insn(&blks[cur], n);
        }
    }

    uint32_t fn_type_id = spvm_fn_type(m, self_decl->ret_ty, self_decl->param_tys, self_decl->n_params);
    uint32_t ret_type_id = spvm_type_id(m, self_decl->ret_ty);

    spvb_op(&m->sec_funcs, SPV_OP_FUNCTION, 5);
    spvb_push(&m->sec_funcs, ret_type_id);
    spvb_push(&m->sec_funcs, self_decl->fn_id);
    spvb_push(&m->sec_funcs, 0U); /* FunctionControl None */
    spvb_push(&m->sec_funcs, fn_type_id);
    spvm_op_name(m, self_decl->fn_id, ir_fn->name);

    uint32_t *pids = NULL;
    if (self_decl->n_params > 0) {
        pids = (uint32_t *)malloc((size_t)self_decl->n_params * sizeof(uint32_t));
        for (int p = 0; p < self_decl->n_params; p++) {
            pids[p] = spvm_fresh_id(m);
            spvb_op(&m->sec_funcs, SPV_OP_FUNCTION_PARAMETER, 3);
            spvb_push(&m->sec_funcs, spvm_type_id(m, self_decl->param_tys[p]));
            spvb_push(&m->sec_funcs, pids[p]);
        }
    }

    uint32_t entry_lbl = spvm_fresh_id(m);

    /* Dispatcher state variables if multiple blocks */
    uint32_t pc_var = 0, run_var = 0, ret_var = 0;
    uint32_t u32_tid = spvm_type_id(m, IRSPV_T_U32);
    uint32_t bool_tid = spvm_type_id(m, IRSPV_T_BOOL);
    if (nblks > 1) {
        pc_var = spvm_fresh_id(m);
        spvb_op(&ctx.fn_vars, SPV_OP_VARIABLE, 4);
        spvb_push(&ctx.fn_vars, spvm_ptr_type(m, SPV_SC_FUNCTION, IRSPV_T_U32));
        spvb_push(&ctx.fn_vars, pc_var);
        spvb_push(&ctx.fn_vars, SPV_SC_FUNCTION);

        run_var = spvm_fresh_id(m);
        spvb_op(&ctx.fn_vars, SPV_OP_VARIABLE, 4);
        spvb_push(&ctx.fn_vars, spvm_ptr_type(m, SPV_SC_FUNCTION, IRSPV_T_BOOL));
        spvb_push(&ctx.fn_vars, run_var);
        spvb_push(&ctx.fn_vars, SPV_SC_FUNCTION);

        if (self_decl->ret_ty != IRSPV_T_VOID) {
            ret_var = spvm_fresh_id(m);
            spvb_op(&ctx.fn_vars, SPV_OP_VARIABLE, 4);
            spvb_push(&ctx.fn_vars, spvm_ptr_type(m, SPV_SC_FUNCTION, self_decl->ret_ty));
            spvb_push(&ctx.fn_vars, ret_var);
            spvb_push(&ctx.fn_vars, SPV_SC_FUNCTION);
        }
    }

    /* Emit parameter spills to %stack_* right after entry variables */
    for (int p = 0; p < self_decl->n_params; p++) {
        char sbuf[32];
        snprintf(sbuf, sizeof(sbuf), "%%stack_%d", -8 * (p + 1));
        SpvSlot *ps = spvf_find_slot(&ctx, sbuf);
        if (ps) {
            if (ps->is_ptr_slot && ps->ssbo_idx >= 0 && ps->ssbo_off_var) {
                spvb_op(&ctx.fn_body, SPV_OP_STORE, 3);
                spvb_push(&ctx.fn_body, ps->ssbo_off_var);
                spvb_push(&ctx.fn_body, spvm_const_bits(m, IRSPV_T_I32, 0));
                spvf_store_slot(&ctx, ps, spvm_const_bits(m, ps->scalar_ty, (uint64_t)(ps->ssbo_idx + 1)), ps->scalar_ty);
            } else {
                spvf_store_slot(&ctx, ps, pids[p], self_decl->param_tys[p]);
            }
        }
    }
    free(pids);

    int rc = 0;
    if (nblks <= 1) {
        const ir_node_t *pending[16];
        int pcnt = 0;
        if (nblks == 1) {
            for (int i = 0; i < blks[0].num_insns; i++) {
                if (spvf_emit_insn(&ctx, blks[0].insns[i], pending, &pcnt) < 0) { rc = -1; goto done; }
            }
        }
        if (nblks == 1 && blks[0].term_kind == 3 && self_decl->ret_ty != IRSPV_T_VOID) {
            const ir_node_t *rn = blks[0].term;
            uint32_t rv = (rn->flags & IRF_RET_IMM)
                ? spvm_const_bits(m, self_decl->ret_ty, (uint64_t)rn->imm)
                : spvf_load_token(&ctx, rn->src1, self_decl->ret_ty, NULL);
            spvb_op(&ctx.fn_body, SPV_OP_RETURN_VALUE, 2);
            spvb_push(&ctx.fn_body, rv);
        } else if (self_decl->ret_ty != IRSPV_T_VOID) {
            spvb_op(&ctx.fn_body, SPV_OP_RETURN_VALUE, 2);
            spvb_push(&ctx.fn_body, spvm_const_bits(m, self_decl->ret_ty, 0));
        } else {
            spvb_op(&ctx.fn_body, SPV_OP_RETURN, 1);
        }
    } else {
        uint32_t l_head = spvm_fresh_id(m);
        uint32_t l_body = spvm_fresh_id(m);
        uint32_t l_sw_merge = spvm_fresh_id(m);
        uint32_t l_def = spvm_fresh_id(m);
        uint32_t l_cont = spvm_fresh_id(m);
        uint32_t l_exit = spvm_fresh_id(m);

        for (int bi = 0; bi < nblks; bi++) blks[bi].blk_id = spvm_fresh_id(m);

        uint32_t c_u32_0 = spvm_const_bits(m, IRSPV_T_U32, 0);
        uint32_t c_true = spvm_bool_const(m, 1);
        uint32_t c_false = spvm_bool_const(m, 0);
        spvb_op(&ctx.fn_body, SPV_OP_STORE, 3); spvb_push(&ctx.fn_body, pc_var); spvb_push(&ctx.fn_body, c_u32_0);
        spvb_op(&ctx.fn_body, SPV_OP_STORE, 3); spvb_push(&ctx.fn_body, run_var); spvb_push(&ctx.fn_body, c_true);
        if (ret_var) {
            uint32_t rz = spvm_const_bits(m, self_decl->ret_ty, 0);
            spvb_op(&ctx.fn_body, SPV_OP_STORE, 3); spvb_push(&ctx.fn_body, ret_var); spvb_push(&ctx.fn_body, rz);
        }
        spvb_op(&ctx.fn_body, SPV_OP_BRANCH, 2); spvb_push(&ctx.fn_body, l_head);

        /* Loop header */
        spvb_op(&ctx.fn_body, SPV_OP_LABEL, 2); spvb_push(&ctx.fn_body, l_head);
        spvb_op(&ctx.fn_body, SPV_OP_LOOP_MERGE, 4); spvb_push(&ctx.fn_body, l_exit); spvb_push(&ctx.fn_body, l_cont); spvb_push(&ctx.fn_body, 0U);
        spvb_op(&ctx.fn_body, SPV_OP_BRANCH, 2); spvb_push(&ctx.fn_body, l_body);

        /* Switch dispatch */
        spvb_op(&ctx.fn_body, SPV_OP_LABEL, 2); spvb_push(&ctx.fn_body, l_body);
        uint32_t pc_val = spvm_fresh_id(m);
        spvb_op(&ctx.fn_body, SPV_OP_LOAD, 4); spvb_push(&ctx.fn_body, u32_tid); spvb_push(&ctx.fn_body, pc_val); spvb_push(&ctx.fn_body, pc_var);
        spvb_op(&ctx.fn_body, SPV_OP_SELECTION_MERGE, 3); spvb_push(&ctx.fn_body, l_sw_merge); spvb_push(&ctx.fn_body, 0U);
        spvb_op(&ctx.fn_body, SPV_OP_SWITCH, (uint16_t)(3 + nblks * 2));
        spvb_push(&ctx.fn_body, pc_val);
        spvb_push(&ctx.fn_body, l_def);
        for (int bi = 0; bi < nblks; bi++) {
            spvb_push(&ctx.fn_body, (uint32_t)bi);
            spvb_push(&ctx.fn_body, blks[bi].blk_id);
        }

        /* Case blocks */
        for (int bi = 0; bi < nblks; bi++) {
            spvb_op(&ctx.fn_body, SPV_OP_LABEL, 2); spvb_push(&ctx.fn_body, blks[bi].blk_id);
            const ir_node_t *pending[16];
            int pcnt = 0;
            for (int ii = 0; ii < blks[bi].num_insns; ii++) {
                if (spvf_emit_insn(&ctx, blks[bi].insns[ii], pending, &pcnt) < 0) { rc = -1; goto done; }
            }
            if (blks[bi].term_kind == 1) {
                uint32_t tid = spvm_const_bits(m, IRSPV_T_U32, (uint64_t)(uint32_t)blks[bi].target);
                spvb_op(&ctx.fn_body, SPV_OP_STORE, 3); spvb_push(&ctx.fn_body, pc_var); spvb_push(&ctx.fn_body, tid);
            } else if (blks[bi].term_kind == 2) {
                uint32_t cnd = spvf_load_token(&ctx, blks[bi].term->src1, IRSPV_T_BOOL, NULL);
                uint32_t t_fall = spvm_const_bits(m, IRSPV_T_U32, (uint64_t)(uint32_t)blks[bi].fall);
                uint32_t t_taken = spvm_const_bits(m, IRSPV_T_U32, (uint64_t)(uint32_t)blks[bi].target);
                uint32_t next_pc = spvm_fresh_id(m);
                /* Branch to target when src1 == 0, else fallthrough */
                spvb_op(&ctx.fn_body, SPV_OP_SELECT, 6);
                spvb_push(&ctx.fn_body, u32_tid);
                spvb_push(&ctx.fn_body, next_pc);
                spvb_push(&ctx.fn_body, cnd);
                spvb_push(&ctx.fn_body, t_fall);
                spvb_push(&ctx.fn_body, t_taken);
                spvb_op(&ctx.fn_body, SPV_OP_STORE, 3); spvb_push(&ctx.fn_body, pc_var); spvb_push(&ctx.fn_body, next_pc);
            } else if (blks[bi].term_kind == 3) {
                if (ret_var) {
                    const ir_node_t *rn = blks[bi].term;
                    uint32_t rv = (rn->flags & IRF_RET_IMM)
                        ? spvm_const_bits(m, self_decl->ret_ty, (uint64_t)rn->imm)
                        : spvf_load_token(&ctx, rn->src1, self_decl->ret_ty, NULL);
                    spvb_op(&ctx.fn_body, SPV_OP_STORE, 3); spvb_push(&ctx.fn_body, ret_var); spvb_push(&ctx.fn_body, rv);
                }
                spvb_op(&ctx.fn_body, SPV_OP_STORE, 3); spvb_push(&ctx.fn_body, run_var); spvb_push(&ctx.fn_body, c_false);
            } else if (blks[bi].fall >= 0) {
                uint32_t fid = spvm_const_bits(m, IRSPV_T_U32, (uint64_t)(uint32_t)blks[bi].fall);
                spvb_op(&ctx.fn_body, SPV_OP_STORE, 3); spvb_push(&ctx.fn_body, pc_var); spvb_push(&ctx.fn_body, fid);
            } else {
                spvb_op(&ctx.fn_body, SPV_OP_STORE, 3); spvb_push(&ctx.fn_body, run_var); spvb_push(&ctx.fn_body, c_false);
            }
            spvb_op(&ctx.fn_body, SPV_OP_BRANCH, 2); spvb_push(&ctx.fn_body, l_sw_merge);
        }

        /* Default block */
        spvb_op(&ctx.fn_body, SPV_OP_LABEL, 2); spvb_push(&ctx.fn_body, l_def);
        spvb_op(&ctx.fn_body, SPV_OP_STORE, 3); spvb_push(&ctx.fn_body, run_var); spvb_push(&ctx.fn_body, c_false);
        spvb_op(&ctx.fn_body, SPV_OP_BRANCH, 2); spvb_push(&ctx.fn_body, l_sw_merge);

        /* Switch merge -> Loop continue */
        spvb_op(&ctx.fn_body, SPV_OP_LABEL, 2); spvb_push(&ctx.fn_body, l_sw_merge);
        spvb_op(&ctx.fn_body, SPV_OP_BRANCH, 2); spvb_push(&ctx.fn_body, l_cont);

        spvb_op(&ctx.fn_body, SPV_OP_LABEL, 2); spvb_push(&ctx.fn_body, l_cont);
        uint32_t rval = spvm_fresh_id(m);
        spvb_op(&ctx.fn_body, SPV_OP_LOAD, 4); spvb_push(&ctx.fn_body, bool_tid); spvb_push(&ctx.fn_body, rval); spvb_push(&ctx.fn_body, run_var);
        spvb_op(&ctx.fn_body, SPV_OP_BRANCH_CONDITIONAL, 4); spvb_push(&ctx.fn_body, rval); spvb_push(&ctx.fn_body, l_head); spvb_push(&ctx.fn_body, l_exit);

        spvb_op(&ctx.fn_body, SPV_OP_LABEL, 2); spvb_push(&ctx.fn_body, l_exit);
        if (ret_var) {
            uint32_t final_rv = spvm_fresh_id(m);
            spvb_op(&ctx.fn_body, SPV_OP_LOAD, 4); spvb_push(&ctx.fn_body, ret_type_id); spvb_push(&ctx.fn_body, final_rv); spvb_push(&ctx.fn_body, ret_var);
            spvb_op(&ctx.fn_body, SPV_OP_RETURN_VALUE, 2); spvb_push(&ctx.fn_body, final_rv);
        } else {
            spvb_op(&ctx.fn_body, SPV_OP_RETURN, 1);
        }
    }

    spvb_op(&m->sec_funcs, SPV_OP_LABEL, 2); spvb_push(&m->sec_funcs, entry_lbl);
    spvb_append(&m->sec_funcs, &ctx.fn_vars);
    spvb_append(&m->sec_funcs, &ctx.fn_body);
    spvb_op(&m->sec_funcs, SPV_OP_FUNCTION_END, 1);

done:
    for (int i = 0; i < nblks; i++) free((void *)blks[i].insns);
    free(blks);
    free(ctx.slots);
    spvb_free(&ctx.fn_vars);
    spvb_free(&ctx.fn_body);
    return rc;
}

/* ========================================================================= */
/* Public Module Entry Point                                                 */
/* ========================================================================= */

int ir_module_lower_spirv(const ir_module_t *mod, const char *output_file) {
    if (!mod || !output_file || mod->func_count <= 0) return -1;

    IrSpvMod m;
    memset(&m, 0, sizeof(m));
    m.next_id = 1;
    spvb_init(&m.sec_names);
    spvb_init(&m.sec_annots);
    spvb_init(&m.sec_types_consts);
    spvb_init(&m.sec_funcs);

    m.glsl_id = spvm_fresh_id(&m);
    spvm_type_id(&m, IRSPV_T_VOID);
    spvm_type_id(&m, IRSPV_T_BOOL);
    spvm_type_id(&m, IRSPV_T_U32);
    spvm_type_id(&m, IRSPV_T_I32);

    /* Output SSBO result slot at DescriptorSet 0 Binding 0 (Vulkan 1.0 Uniform BufferBlock) */
    uint32_t u32_id = spvm_type_id(&m, IRSPV_T_U32);
    uint32_t u32_zero = spvm_const_bits(&m, IRSPV_T_U32, 0);
    m.ssbo_struct_id = spvm_fresh_id(&m);
    spvb_op(&m.sec_types_consts, SPV_OP_TYPE_STRUCT, 3);
    spvb_push(&m.sec_types_consts, m.ssbo_struct_id);
    spvb_push(&m.sec_types_consts, u32_id);

    spvb_op(&m.sec_annots, SPV_OP_DECORATE, 3);
    spvb_push(&m.sec_annots, m.ssbo_struct_id);
    spvb_push(&m.sec_annots, SPV_DEC_BUFFER_BLOCK);
    spvb_op(&m.sec_annots, SPV_OP_MEMBER_DECORATE, 5);
    spvb_push(&m.sec_annots, m.ssbo_struct_id);
    spvb_push(&m.sec_annots, 0U);
    spvb_push(&m.sec_annots, SPV_DEC_OFFSET);
    spvb_push(&m.sec_annots, 0U);

    m.ptr_uniform_struct_id = spvm_fresh_id(&m);
    spvb_op(&m.sec_types_consts, SPV_OP_TYPE_POINTER, 4);
    spvb_push(&m.sec_types_consts, m.ptr_uniform_struct_id);
    spvb_push(&m.sec_types_consts, SPV_SC_UNIFORM);
    spvb_push(&m.sec_types_consts, m.ssbo_struct_id);

    m.ptr_uniform_u32_id = spvm_ptr_type(&m, SPV_SC_UNIFORM, IRSPV_T_U32);

    m.out_buf_var_id = spvm_fresh_id(&m);
    spvb_op(&m.sec_types_consts, SPV_OP_VARIABLE, 4);
    spvb_push(&m.sec_types_consts, m.ptr_uniform_struct_id);
    spvb_push(&m.sec_types_consts, m.out_buf_var_id);
    spvb_push(&m.sec_types_consts, SPV_SC_UNIFORM);
    spvm_op_name(&m, m.out_buf_var_id, "zcc_out");

    spvb_op(&m.sec_annots, SPV_OP_DECORATE, 4);
    spvb_push(&m.sec_annots, m.out_buf_var_id);
    spvb_push(&m.sec_annots, SPV_DEC_DESCRIPTOR_SET);
    spvb_push(&m.sec_annots, 0U);
    spvb_op(&m.sec_annots, SPV_OP_DECORATE, 4);
    spvb_push(&m.sec_annots, m.out_buf_var_id);
    spvb_push(&m.sec_annots, SPV_DEC_BINDING);
    spvb_push(&m.sec_annots, 0U);

    /* Declare function signatures */
    int nfuncs = mod->func_count;
    SpvFuncDecl *decls = (SpvFuncDecl *)calloc((size_t)nfuncs, sizeof(SpvFuncDecl));
    if (!decls) return -1;

    int entry_target = -1;
    for (int i = 0; i < nfuncs; i++) {
        const ir_func_t *fn = mod->funcs[i];
        if (!fn) continue;
        snprintf(decls[i].name, IR_FUNC_MAX, "%s", fn->name);
        decls[i].fn_id = spvm_fresh_id(&m);
        decls[i].ret_ty = spvm_scalar_from_ir(fn->ret_type);
        decls[i].n_params = (fn->num_params < 16) ? fn->num_params : 16;
        for (int p = 0; p < decls[i].n_params; p++) {
            ir_type_t pt = (p < 8 && fn->param_types[p] != IR_TY_VOID) ? fn->param_types[p] : IR_TY_I32;
            decls[i].param_tys[p] = spvm_scalar_from_ir(pt);
        }
        spvm_fn_type(&m, decls[i].ret_ty, decls[i].param_tys, decls[i].n_params);
        if (strcmp(fn->name, "main") == 0) entry_target = i;
    }
    if (entry_target < 0) {
        for (int i = nfuncs - 1; i >= 0; i--) {
            if (mod->funcs[i]) { entry_target = i; break; }
        }
    }

    /* Analyze StorageBuffer array bindings and scalar params on entry kernel */
    SpvEntryPlan entry_plan;
    if (entry_target < 0 || !mod->funcs[entry_target] ||
        spvp_analyze_entry(mod->funcs[entry_target], &entry_plan) < 0) {
        free(decls);
        free(m.fn_types);
        free(m.consts);
        spvb_free(&m.sec_names);
        spvb_free(&m.sec_annots);
        spvb_free(&m.sec_types_consts);
        spvb_free(&m.sec_funcs);
        return -1;
    }
    m.entry_plan = &entry_plan;

    for (int s = 0; s < entry_plan.num_ssbos; s++) {
        SpvSsboDesc *sd = &entry_plan.ssbos[s];
        sd->elem_tid = spvm_type_id(&m, sd->elem_ty);
        sd->arr_tid = spvm_fresh_id(&m);
        spvb_op(&m.sec_types_consts, SPV_OP_TYPE_RUNTIME_ARRAY, 3);
        spvb_push(&m.sec_types_consts, sd->arr_tid);
        spvb_push(&m.sec_types_consts, sd->elem_tid);
        spvb_op(&m.sec_annots, SPV_OP_DECORATE, 4);
        spvb_push(&m.sec_annots, sd->arr_tid);
        spvb_push(&m.sec_annots, SPV_DEC_ARRAY_STRIDE);
        spvb_push(&m.sec_annots, (uint32_t)sd->stride_bytes);

        sd->struct_tid = spvm_fresh_id(&m);
        spvb_op(&m.sec_types_consts, SPV_OP_TYPE_STRUCT, 3);
        spvb_push(&m.sec_types_consts, sd->struct_tid);
        spvb_push(&m.sec_types_consts, sd->arr_tid);
        spvb_op(&m.sec_annots, SPV_OP_DECORATE, 3);
        spvb_push(&m.sec_annots, sd->struct_tid);
        spvb_push(&m.sec_annots, SPV_DEC_BUFFER_BLOCK);
        spvb_op(&m.sec_annots, SPV_OP_MEMBER_DECORATE, 5);
        spvb_push(&m.sec_annots, sd->struct_tid);
        spvb_push(&m.sec_annots, 0U);
        spvb_push(&m.sec_annots, SPV_DEC_OFFSET);
        spvb_push(&m.sec_annots, 0U);

        sd->ptr_struct_tid = spvm_fresh_id(&m);
        spvb_op(&m.sec_types_consts, SPV_OP_TYPE_POINTER, 4);
        spvb_push(&m.sec_types_consts, sd->ptr_struct_tid);
        spvb_push(&m.sec_types_consts, SPV_SC_UNIFORM);
        spvb_push(&m.sec_types_consts, sd->struct_tid);

        sd->ptr_elem_tid = spvm_ptr_type(&m, SPV_SC_UNIFORM, sd->elem_ty);

        sd->var_id = spvm_fresh_id(&m);
        spvb_op(&m.sec_types_consts, SPV_OP_VARIABLE, 4);
        spvb_push(&m.sec_types_consts, sd->ptr_struct_tid);
        spvb_push(&m.sec_types_consts, sd->var_id);
        spvb_push(&m.sec_types_consts, SPV_SC_UNIFORM);
        char sname[32];
        snprintf(sname, sizeof(sname), "zcc_ssbo_%d", s);
        spvm_op_name(&m, sd->var_id, sname);

        spvb_op(&m.sec_annots, SPV_OP_DECORATE, 4);
        spvb_push(&m.sec_annots, sd->var_id);
        spvb_push(&m.sec_annots, SPV_DEC_DESCRIPTOR_SET);
        spvb_push(&m.sec_annots, 0U);
        spvb_op(&m.sec_annots, SPV_OP_DECORATE, 4);
        spvb_push(&m.sec_annots, sd->var_id);
        spvb_push(&m.sec_annots, SPV_DEC_BINDING);
        spvb_push(&m.sec_annots, sd->binding);
    }

    if (entry_plan.num_scalar_params > 0) {
        uint32_t m_tids[IRSPV_MAX_SCALAR_PARAMS];
        uint32_t cur_off = 0;
        entry_plan.params_struct_tid = spvm_fresh_id(&m);
        for (int k = 0; k < entry_plan.num_scalar_params; k++) {
            SpvScalarParamDesc *sp = &entry_plan.scalar_params[k];
            uint32_t align = (spvf_scalar_bits(sp->scalar_ty) == 64) ? 8U : 4U;
            cur_off = (cur_off + align - 1U) & ~(align - 1U);
            sp->offset = cur_off;
            cur_off += align;
            m_tids[k] = spvm_type_id(&m, sp->scalar_ty);
            sp->ptr_member_tid = spvm_ptr_type(&m, SPV_SC_UNIFORM, sp->scalar_ty);
            spvb_op(&m.sec_annots, SPV_OP_MEMBER_DECORATE, 5);
            spvb_push(&m.sec_annots, entry_plan.params_struct_tid);
            spvb_push(&m.sec_annots, (uint32_t)k);
            spvb_push(&m.sec_annots, SPV_DEC_OFFSET);
            spvb_push(&m.sec_annots, sp->offset);
        }
        spvb_op(&m.sec_types_consts, SPV_OP_TYPE_STRUCT, (uint16_t)(2 + entry_plan.num_scalar_params));
        spvb_push(&m.sec_types_consts, entry_plan.params_struct_tid);
        for (int k = 0; k < entry_plan.num_scalar_params; k++) spvb_push(&m.sec_types_consts, m_tids[k]);
        spvb_op(&m.sec_annots, SPV_OP_DECORATE, 3);
        spvb_push(&m.sec_annots, entry_plan.params_struct_tid);
        spvb_push(&m.sec_annots, SPV_DEC_BUFFER_BLOCK);

        entry_plan.params_ptr_struct_tid = spvm_fresh_id(&m);
        spvb_op(&m.sec_types_consts, SPV_OP_TYPE_POINTER, 4);
        spvb_push(&m.sec_types_consts, entry_plan.params_ptr_struct_tid);
        spvb_push(&m.sec_types_consts, SPV_SC_UNIFORM);
        spvb_push(&m.sec_types_consts, entry_plan.params_struct_tid);

        entry_plan.params_var_id = spvm_fresh_id(&m);
        spvb_op(&m.sec_types_consts, SPV_OP_VARIABLE, 4);
        spvb_push(&m.sec_types_consts, entry_plan.params_ptr_struct_tid);
        spvb_push(&m.sec_types_consts, entry_plan.params_var_id);
        spvb_push(&m.sec_types_consts, SPV_SC_UNIFORM);
        spvm_op_name(&m, entry_plan.params_var_id, "zcc_params");

        spvb_op(&m.sec_annots, SPV_OP_DECORATE, 4);
        spvb_push(&m.sec_annots, entry_plan.params_var_id);
        spvb_push(&m.sec_annots, SPV_DEC_DESCRIPTOR_SET);
        spvb_push(&m.sec_annots, 0U);
        spvb_op(&m.sec_annots, SPV_OP_DECORATE, 4);
        spvb_push(&m.sec_annots, entry_plan.params_var_id);
        spvb_push(&m.sec_annots, SPV_DEC_BINDING);
        spvb_push(&m.sec_annots, (uint32_t)(1 + entry_plan.num_ssbos));
    }

    int rc = 0;
    for (int i = 0; i < nfuncs; i++) {
        if (!mod->funcs[i]) continue;
        if (spvf_lower_function(&m, mod->funcs[i], decls, nfuncs, &decls[i], i == entry_target) < 0) {
            rc = -1;
            break;
        }
    }

    uint32_t entry_fn_id = spvm_fresh_id(&m);
    if (rc == 0) {
        /* Emit GLCompute EntryPoint wrapper calling target IR function */
        uint32_t void_id = spvm_type_id(&m, IRSPV_T_VOID);
        uint32_t entry_ft_id = spvm_fn_type(&m, IRSPV_T_VOID, NULL, 0);
        uint32_t entry_lbl = spvm_fresh_id(&m);
        SpvFuncDecl *ed = &decls[entry_target];

        spvb_op(&m.sec_funcs, SPV_OP_FUNCTION, 5);
        spvb_push(&m.sec_funcs, void_id);
        spvb_push(&m.sec_funcs, entry_fn_id);
        spvb_push(&m.sec_funcs, 0U);
        spvb_push(&m.sec_funcs, entry_ft_id);
        spvm_op_name(&m, entry_fn_id, "__zcc_compute_entry");
        spvb_op(&m.sec_funcs, SPV_OP_LABEL, 2);
        spvb_push(&m.sec_funcs, entry_lbl);

        uint32_t call_args[16];
        for (int p = 0; p < ed->n_params; p++) {
            int ki = entry_plan.param_to_scalar[p];
            if (ki >= 0 && entry_plan.params_var_id) {
                SpvScalarParamDesc *sp = &entry_plan.scalar_params[ki];
                uint32_t mp = spvm_fresh_id(&m);
                uint32_t mv = spvm_fresh_id(&m);
                spvb_op(&m.sec_funcs, SPV_OP_ACCESS_CHAIN, 5);
                spvb_push(&m.sec_funcs, sp->ptr_member_tid);
                spvb_push(&m.sec_funcs, mp);
                spvb_push(&m.sec_funcs, entry_plan.params_var_id);
                spvb_push(&m.sec_funcs, spvm_const_bits(&m, IRSPV_T_U32, (uint64_t)ki));
                spvb_op(&m.sec_funcs, SPV_OP_LOAD, 4);
                spvb_push(&m.sec_funcs, spvm_type_id(&m, sp->scalar_ty));
                spvb_push(&m.sec_funcs, mv);
                spvb_push(&m.sec_funcs, mp);
                call_args[p] = mv;
            } else {
                call_args[p] = spvm_const_bits(&m, ed->param_tys[p], 0);
            }
        }
        uint32_t call_res = spvm_fresh_id(&m);
        spvb_op(&m.sec_funcs, SPV_OP_FUNCTION_CALL, (uint16_t)(4 + ed->n_params));
        spvb_push(&m.sec_funcs, spvm_type_id(&m, ed->ret_ty));
        spvb_push(&m.sec_funcs, call_res);
        spvb_push(&m.sec_funcs, ed->fn_id);
        for (int p = 0; p < ed->n_params; p++) spvb_push(&m.sec_funcs, call_args[p]);

        /* Cast return value to u32 and store to zcc_out[0] */
        uint32_t store_u32 = spvm_const_bits(&m, IRSPV_T_U32, 0);
        if (ed->ret_ty == IRSPV_T_U32) {
            store_u32 = call_res;
        } else if (ed->ret_ty == IRSPV_T_I32 || ed->ret_ty == IRSPV_T_F32) {
            store_u32 = spvm_fresh_id(&m);
            spvb_op(&m.sec_funcs, SPV_OP_BITCAST, 4);
            spvb_push(&m.sec_funcs, u32_id);
            spvb_push(&m.sec_funcs, store_u32);
            spvb_push(&m.sec_funcs, call_res);
        } else if (ed->ret_ty == IRSPV_T_I64 || ed->ret_ty == IRSPV_T_U64) {
            store_u32 = spvm_fresh_id(&m);
            spvb_op(&m.sec_funcs, SPV_OP_UCONVERT, 4);
            spvb_push(&m.sec_funcs, u32_id);
            spvb_push(&m.sec_funcs, store_u32);
            spvb_push(&m.sec_funcs, call_res);
        } else if (ed->ret_ty == IRSPV_T_F64) {
            uint32_t u32_res = spvm_fresh_id(&m);
            spvb_op(&m.sec_funcs, SPV_OP_CONVERT_FTOU, 4);
            spvb_push(&m.sec_funcs, u32_id);
            spvb_push(&m.sec_funcs, u32_res);
            spvb_push(&m.sec_funcs, call_res);
            store_u32 = u32_res;
        } else if (ed->ret_ty == IRSPV_T_VOID) {
            store_u32 = spvm_const_bits(&m, IRSPV_T_U32, 0);
        }
        uint32_t ptr_slot = spvm_fresh_id(&m);
        spvb_op(&m.sec_funcs, SPV_OP_ACCESS_CHAIN, 5);
        spvb_push(&m.sec_funcs, m.ptr_uniform_u32_id);
        spvb_push(&m.sec_funcs, ptr_slot);
        spvb_push(&m.sec_funcs, m.out_buf_var_id);
        spvb_push(&m.sec_funcs, u32_zero);
        spvb_op(&m.sec_funcs, SPV_OP_STORE, 3);
        spvb_push(&m.sec_funcs, ptr_slot);
        spvb_push(&m.sec_funcs, store_u32);
        spvb_op(&m.sec_funcs, SPV_OP_RETURN, 1);
        spvb_op(&m.sec_funcs, SPV_OP_FUNCTION_END, 1);
    }

    SpvBuf out;
    spvb_init(&out);
    if (rc == 0) {
        /* Assemble final SPIR-V 1.0 stream in strict spec section order */
        spvb_push(&out, IRSPV_MAGIC);
        spvb_push(&out, IRSPV_VERSION_1_0);
        spvb_push(&out, IRSPV_GENERATOR_ID);
        spvb_push(&out, m.next_id);
        spvb_push(&out, 0U);

        spvb_op(&out, SPV_OP_CAPABILITY, 2); spvb_push(&out, SPV_CAP_SHADER);
        if (m.need_f64) { spvb_op(&out, SPV_OP_CAPABILITY, 2); spvb_push(&out, SPV_CAP_FLOAT64); }
        if (m.need_i64) { spvb_op(&out, SPV_OP_CAPABILITY, 2); spvb_push(&out, SPV_CAP_INT64); }

        size_t gsw = spvb_str_words("GLSL.std.450");
        spvb_op(&out, SPV_OP_EXT_INST_IMPORT, (uint16_t)(2 + gsw));
        spvb_push(&out, m.glsl_id);
        spvb_push_str(&out, "GLSL.std.450");

        spvb_op(&out, SPV_OP_MEMORY_MODEL, 3);
        spvb_push(&out, SPV_ADDR_LOGICAL);
        spvb_push(&out, SPV_MEM_GLSL450);

        size_t esw = spvb_str_words("main");
        spvb_op(&out, SPV_OP_ENTRY_POINT, (uint16_t)(3 + esw));
        spvb_push(&out, SPV_EXEC_GLCOMPUTE);
        spvb_push(&out, entry_fn_id);
        spvb_push_str(&out, "main");

        spvb_op(&out, SPV_OP_EXECUTION_MODE, 6);
        spvb_push(&out, entry_fn_id);
        spvb_push(&out, SPV_MODE_LOCAL_SIZE);
        spvb_push(&out, 1U); spvb_push(&out, 1U); spvb_push(&out, 1U);

        spvb_append(&out, &m.sec_names);
        spvb_append(&out, &m.sec_annots);
        spvb_append(&out, &m.sec_types_consts);
        spvb_append(&out, &m.sec_funcs);

        if (out.oom || m.sec_funcs.oom || m.sec_types_consts.oom ||
            m.sec_names.oom || m.sec_annots.oom) rc = -1;
    }

    if (rc == 0) {
        FILE *fp = fopen(output_file, "wb");
        if (!fp) {
            rc = -1;
        } else {
            size_t want = out.len * sizeof(uint32_t);
            if (fwrite(out.words, 1, want, fp) != want) rc = -1;
            if (fclose(fp) != 0) rc = -1;
        }
    }

    spvb_free(&out);
    spvp_free_plan(&entry_plan);
    free(decls);
    free(m.fn_types);
    free(m.consts);
    spvb_free(&m.sec_names);
    spvb_free(&m.sec_annots);
    spvb_free(&m.sec_types_consts);
    spvb_free(&m.sec_funcs);
    return rc;
}
