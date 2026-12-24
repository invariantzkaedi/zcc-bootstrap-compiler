/* SPDX-License-Identifier: MIT */
/*
 * src/ir_to_wasm.c — ZCC SSA-IR (ir_module_t) to WebAssembly (WASM32) Lowerer
 * ============================================================================
 * Lowers optimized ZCC IR (post `ir_pm_run_default`) to standalone WASI/WebAssembly
 * binaries via `src/wasm_emit.h`. Shares linear memory layout, WASI synthesis,
 * and allocator synthesis with `src/wasm_emit.c` while keeping the AST-direct
 * `part6_wasm.c` pipeline untouched.
 */

#define _GNU_SOURCE
#define _POSIX_C_SOURCE 200809L

#include <ctype.h>
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "../ir.h"
#include "../zcc_ast_types.h"
#include "wasm_emit.h"

/* Helpers exported by part2.c */
extern long long type_size(Type *t);
extern int is_pointer(Type *t);
extern int is_float_type(Type *t);
extern int is_unsigned_type(Type *t);

/* Shared WASM driver flags exported by part5.c */
extern int zcc_wasm_export_minimal;
extern int zcc_wasm_export_runtime;
extern uint32_t zcc_wasm_max_pages;
extern const char *zcc_wasm_export_list;

/* Extra WASM opcode needed by widening arithmetic shift & signed compares */
#define IRW_OP_I32_LT_S 0x48
#define IRW_OP_I32_LT_U 0x49
#define IRW_OP_I32_GT_S 0x4A
#define IRW_OP_I32_GT_U 0x4B
#define IRW_OP_I32_LE_S 0x4C
#define IRW_OP_I32_LE_U 0x4D
#define IRW_OP_I32_GE_S 0x4E
#define IRW_OP_I32_GE_U 0x4F
#define IRW_OP_I64_EQ   0x51

/* ========================================================================= */
/* Global & String Table State                                               */
/* ========================================================================= */

typedef struct {
    char name[256];
    uint32_t offset;
    int size;
    Type *type;
    Node *init;
} IrwGlobalVar;

typedef struct {
    IrwGlobalVar *vars;
    int count;
    int cap;
    uint32_t *str_offsets;
    int num_str_offsets;
} IrwGlobalMap;

/* ========================================================================= */
/* AST & Type Helpers                                                        */
/* ========================================================================= */

static uint8_t irw_valtype_from_ctype(Type *type) {
    if (!type) return WASM_TYPE_I32;
    switch (type->kind) {
        case TY_VOID:
            return WASM_TYPE_VOID;
        case TY_FLOAT:
            return WASM_TYPE_F32;
        case TY_DOUBLE:
        case TY_LONGDOUBLE:
            return WASM_TYPE_F64;
        case TY_LONG:
        case TY_ULONG:
            return (type->size == 8) ? WASM_TYPE_I64 : WASM_TYPE_I32;
        case TY_LONGLONG:
        case TY_ULONGLONG:
            return WASM_TYPE_I64;
        case TY_PTR:
        case TY_ARRAY:
        case TY_FUNC:
            return WASM_TYPE_I32;
        default:
            return WASM_TYPE_I32;
    }
}

static uint8_t irw_valtype_from_ir(ir_type_t ty) {
    switch (ty) {
        case IR_TY_VOID:
            return WASM_TYPE_VOID;
        case IR_TY_F32:
            return WASM_TYPE_F32;
        case IR_TY_F64:
            return WASM_TYPE_F64;
        case IR_TY_V4F64:
        case IR_TY_V8F64:
            return WASM_TYPE_V128;
        case IR_TY_I64:
        case IR_TY_U64:
            return WASM_TYPE_I64;
        case IR_TY_I8:
        case IR_TY_I16:
        case IR_TY_I32:
        case IR_TY_U8:
        case IR_TY_U16:
        case IR_TY_U32:
        case IR_TY_PTR:
        default:
            return WASM_TYPE_I32;
    }
}

static ir_type_t irw_ir_type_from_ctype(Type *type) {
    if (!type) return IR_TY_I32;
    switch (type->kind) {
        case TY_VOID:      return IR_TY_VOID;
        case TY_CHAR:      return IR_TY_I8;
        case TY_UCHAR:     return IR_TY_U8;
        case TY_SHORT:     return IR_TY_I16;
        case TY_USHORT:    return IR_TY_U16;
        case TY_INT:
        case TY_ENUM:      return IR_TY_I32;
        case TY_UINT:      return IR_TY_U32;
        case TY_LONG:      return (type->size == 8) ? IR_TY_I64 : IR_TY_I32;
        case TY_ULONG:     return (type->size == 8) ? IR_TY_U64 : IR_TY_U32;
        case TY_LONGLONG:  return IR_TY_I64;
        case TY_ULONGLONG: return IR_TY_U64;
        case TY_FLOAT:     return IR_TY_F32;
        case TY_DOUBLE:
        case TY_LONGDOUBLE:return IR_TY_F64;
        case TY_PTR:
        case TY_ARRAY:
        case TY_FUNC:      return IR_TY_PTR;
        default:           return IR_TY_I32;
    }
}

static ir_type_t irw_default_ir_from_vt(uint8_t vt) {
    switch (vt) {
        case WASM_TYPE_I64: return IR_TY_I64;
        case WASM_TYPE_F32: return IR_TY_F32;
        case WASM_TYPE_F64: return IR_TY_F64;
        case WASM_TYPE_VOID:return IR_TY_VOID;
        default:            return IR_TY_I32;
    }
}

static int irw_is_float_ir(ir_type_t ty) {
    return (ty == IR_TY_F32 || ty == IR_TY_F64 || ty == IR_TY_V4F64 || ty == IR_TY_V8F64);
}

static int irw_is_unsigned_ir(ir_type_t ty) {
    return (ty == IR_TY_PTR || ir_type_unsigned(ty));
}

static int irw_is_aggregate(Type *t) {
    return (t && (t->kind == TY_STRUCT || t->kind == TY_UNION));
}

static int irw_name_in_csv(const char *csv, const char *name) {
    if (!csv || !name || !name[0]) return 0;
    size_t nlen = strlen(name);
    const char *p = csv;
    while (*p) {
        while (*p == ' ' || *p == '\t' || *p == ',') p++;
        if (!*p) break;
        const char *start = p;
        while (*p && *p != ',') p++;
        const char *end = p;
        while (end > start && (end[-1] == ' ' || end[-1] == '\t')) end--;
        if ((size_t)(end - start) == nlen && memcmp(start, name, nlen) == 0) return 1;
        if (*p == ',') p++;
    }
    return 0;
}

static const char *irw_node_var_name(Node *n) {
    if (!n) return NULL;
    if (n->sym && n->sym->asm_name[0]) return n->sym->asm_name;
    if (n->name[0]) return n->name;
    if (n->sym && n->sym->name[0]) return n->sym->name;
    return NULL;
}

static StructField *irw_find_struct_member(Type *type, const char *name, long long *out_offset) {
    if (!type || !name) return NULL;
    for (StructField *f = type->fields; f; f = f->next) {
        if (f->name[0] && strcmp(f->name, name) == 0) {
            if (out_offset) *out_offset += f->offset;
            return f;
        }
        if (!f->name[0] && f->type && (f->type->kind == TY_STRUCT || f->type->kind == TY_UNION)) {
            long long sub_off = 0;
            StructField *sub = irw_find_struct_member(f->type, name, &sub_off);
            if (sub) {
                if (out_offset) *out_offset += f->offset + sub_off;
                return sub;
            }
        }
    }
    return NULL;
}

static Symbol *irw_find_scope_symbol(Compiler *cc, const char *name) {
    Scope *sc = cc ? cc->current_scope : NULL;
    while (sc) {
        for (Symbol *s = sc->symbols; s; s = s->next) {
            if (!s->is_typedef && s->name[0] && strcmp(s->name, name) == 0) return s;
        }
        sc = sc->parent;
    }
    return NULL;
}

static Node *irw_find_func_def(Node *prog, const char *name) {
    if (!name || !name[0]) return NULL;
    for (Node *c = prog; c; c = c->next) {
        if (c->kind == ND_FUNC_DEF && strcmp(c->func_def_name, name) == 0) return c;
    }
    return NULL;
}

static IrwGlobalVar *irw_global_find(IrwGlobalMap *gmap, const char *name) {
    if (!gmap || !name || !name[0]) return NULL;
    const char *lookup = (name[0] == '%') ? name + 1 : name;
    for (int i = 0; i < gmap->count; i++) {
        if (strcmp(gmap->vars[i].name, lookup) == 0) return &gmap->vars[i];
    }
    return NULL;
}

static int irw_is_builtin_intrinsic(const char *name) {
    if (!name || !name[0]) return 0;
    return (strcmp(name, "sqrt") == 0 || strcmp(name, "sqrtf") == 0 ||
            strcmp(name, "fabs") == 0 || strcmp(name, "fabsf") == 0 ||
            strcmp(name, "alloca") == 0 || strcmp(name, "__builtin_alloca") == 0 ||
            strcmp(name, "__builtin_clz") == 0 || strcmp(name, "__builtin_clzl") == 0 ||
            strcmp(name, "__builtin_clzll") == 0 || strcmp(name, "__builtin_ctz") == 0 ||
            strcmp(name, "__builtin_ctzl") == 0 || strcmp(name, "__builtin_ctzll") == 0 ||
            strcmp(name, "__builtin_popcount") == 0 || strcmp(name, "__builtin_popcountl") == 0 ||
            strcmp(name, "__builtin_popcountll") == 0 ||
            strcmp(name, "__builtin_va_start") == 0 || strcmp(name, "__builtin_va_arg") == 0 ||
            strcmp(name, "__builtin_va_copy") == 0 || strcmp(name, "__builtin_va_end") == 0);
}

static int irw_is_runtime_reserved(const char *name) {
    if (!name || !name[0]) return 1;
    if (strncmp(name, "__builtin_", 10) == 0 || strncmp(name, "__zcc_wasm_", 11) == 0) return 1;
    if (irw_is_builtin_intrinsic(name)) return 1;
    return (strcmp(name, "puts") == 0 || strcmp(name, "putchar") == 0 ||
            strcmp(name, "write") == 0 || strcmp(name, "read") == 0 ||
            strcmp(name, "exit") == 0 || strcmp(name, "_start") == 0 ||
            strcmp(name, "malloc") == 0 || strcmp(name, "free") == 0 ||
            strcmp(name, "calloc") == 0 || strcmp(name, "realloc") == 0 ||
            strcmp(name, "zcc_heap_used") == 0 || strcmp(name, "zcc_heap_capacity") == 0);
}

/* ========================================================================= */
/* Global Data Segment Initialization (LP64 offsets aligned to IR)           */
/* ========================================================================= */

static long long irw_eval_const_int(Node *n, int *ok) {
    if (!n) { *ok = 0; return 0; }
    switch (n->kind) {
        case ND_NUM:
        case ND_CHAR_LIT:
        case ND_SIZEOF:
            return n->int_val;
        case ND_VAR:
            if (n->sym && n->sym->is_enum_const) return n->sym->enum_val;
            *ok = 0;
            return 0;
        case ND_CAST:
            return irw_eval_const_int(n->lhs, ok);
        case ND_NEG:
            return -irw_eval_const_int(n->lhs, ok);
        case ND_BNOT:
            return ~irw_eval_const_int(n->lhs, ok);
        case ND_LNOT:
            return !irw_eval_const_int(n->lhs, ok);
        case ND_TERNARY: {
            long long c = irw_eval_const_int(n->cond, ok);
            if (!*ok) return 0;
            return c ? irw_eval_const_int(n->then_body, ok)
                     : irw_eval_const_int(n->else_body, ok);
        }
        default:
            break;
    }
    if (!n->lhs || !n->rhs) { *ok = 0; return 0; }
    long long l = irw_eval_const_int(n->lhs, ok);
    if (!*ok) return 0;
    long long r = irw_eval_const_int(n->rhs, ok);
    if (!*ok) return 0;
    switch (n->kind) {
        case ND_ADD:  return l + r;
        case ND_SUB:  return l - r;
        case ND_MUL:  return l * r;
        case ND_DIV:  if (r == 0) { *ok = 0; return 0; } return l / r;
        case ND_MOD:  if (r == 0) { *ok = 0; return 0; } return l % r;
        case ND_BAND: return l & r;
        case ND_BOR:  return l | r;
        case ND_BXOR: return l ^ r;
        case ND_SHL:  return l << (r & 63);
        case ND_SHR:  return l >> (r & 63);
        case ND_EQ:   return l == r;
        case ND_NE:   return l != r;
        case ND_LT:   return l < r;
        case ND_LE:   return l <= r;
        case ND_GT:   return l > r;
        case ND_GE:   return l >= r;
        case ND_LAND: return l && r;
        case ND_LOR:  return l || r;
        default:      *ok = 0; return 0;
    }
}

static uint32_t irw_str_offset_by_id(const IrwGlobalMap *gmap, int str_id) {
    if (gmap && gmap->str_offsets && str_id >= 0 && str_id < gmap->num_str_offsets &&
        gmap->str_offsets[str_id] > 0) {
        return gmap->str_offsets[str_id];
    }
    return 1024U;
}

static uint32_t irw_lookup_str_label(Compiler *cc, const IrwGlobalMap *gmap, const char *lbl) {
    if (!lbl || !lbl[0]) return 1024U;
    if (strncmp(lbl, ".LS", 3) == 0 && cc) {
        int lid = atoi(lbl + 3);
        for (int s = 0; s < cc->num_strings && s < MAX_STRINGS; s++) {
            if (cc->strings[s].label_id == lid) {
                return irw_str_offset_by_id(gmap, s);
            }
        }
    }
    if (strncmp(lbl, ".Lstr_", 6) == 0) {
        int sid = atoi(lbl + 6);
        return irw_str_offset_by_id(gmap, sid);
    }
    return 1024U;
}

static int irw_func_table_slot(const WasmModule *mod, const char *name) {
    return wasm_module_find_func_idx(mod, name);
}

static int irw_eval_ginit_ptr(const WasmModule *mod, IrwGlobalMap *gmap, Node *n, int64_t *out_val) {
    while (n && n->kind == ND_CAST) n = n->lhs;
    if (!n) return 0;
    if (n->kind == ND_STR) {
        *out_val = (int64_t)(uint64_t)irw_str_offset_by_id(gmap, n->str_id);
        return 1;
    }
    if (n->kind == ND_ADDR && n->lhs) {
        Node *inner = (n->lhs->kind == ND_DEREF && n->lhs->lhs) ? n->lhs->lhs : n->lhs;
        return irw_eval_ginit_ptr(mod, gmap, inner, out_val);
    }
    if (n->kind == ND_MEMBER && n->lhs) {
        Node *mbase = (n->lhs->kind == ND_DEREF && n->lhs->lhs) ? n->lhs->lhs : n->lhs;
        if (irw_eval_ginit_ptr(mod, gmap, mbase, out_val)) {
            *out_val += (int64_t)n->member_offset;
            return 1;
        }
        return 0;
    }
    if (n->kind == ND_VAR) {
        const char *nm = irw_node_var_name(n);
        if (nm && nm[0]) {
            IrwGlobalVar *gv = irw_global_find(gmap, nm);
            if (gv) { *out_val = (int64_t)(uint64_t)gv->offset; return 1; }
            int fidx = irw_func_table_slot(mod, nm);
            if (fidx >= 0) { *out_val = (int64_t)fidx; return 1; }
        }
        return 0;
    }
    if ((n->kind == ND_ADD || n->kind == ND_SUB) && n->lhs && n->rhs) {
        int64_t base = 0;
        int ok = 1;
        if (irw_eval_ginit_ptr(mod, gmap, n->lhs, &base)) {
            int64_t idx = (int64_t)irw_eval_const_int(n->rhs, &ok);
            if (ok) {
                int64_t esz = 1;
                if (n->lhs->type && (is_pointer(n->lhs->type) || n->lhs->type->kind == TY_ARRAY) &&
                    n->lhs->type->base) {
                    long long bsz = type_size(n->lhs->type->base);
                    if (bsz > 0 && bsz <= 0x10000000LL) esz = (int64_t)bsz;
                }
                *out_val = base + ((n->kind == ND_SUB) ? -idx : idx) * esz;
                return 1;
            }
        }
    }
    return 0;
}

static int irw_eval_ginit_double(Node *n, double *out) {
    if (!n || !out) return 0;
    while (n && n->kind == ND_CAST) n = n->lhs;
    if (!n) return 0;
    if (n->kind == ND_FLIT) { *out = n->f_val; return 1; }
    if (n->kind == ND_NUM)  { *out = (double)n->int_val; return 1; }
    if (n->kind == ND_NEG && n->lhs) {
        double v = 0.0;
        if (irw_eval_ginit_double(n->lhs, &v)) { *out = -v; return 1; }
        return 0;
    }
    if ((n->kind == ND_ADD || n->kind == ND_SUB || n->kind == ND_MUL || n->kind == ND_DIV) &&
        n->lhs && n->rhs) {
        double lv = 0.0, rv = 0.0;
        if (irw_eval_ginit_double(n->lhs, &lv) && irw_eval_ginit_double(n->rhs, &rv)) {
            if (n->kind == ND_ADD) *out = lv + rv;
            else if (n->kind == ND_SUB) *out = lv - rv;
            else if (n->kind == ND_MUL) *out = lv * rv;
            else if (rv != 0.0) *out = lv / rv;
            else *out = 0.0;
            return 1;
        }
    }
    return 0;
}

static int irw_register_global(IrwGlobalMap *gmap, uint32_t *static_off, Node *gvar) {
    if (!gmap || !static_off || !gvar) return 0;
    const char *gname = irw_node_var_name(gvar);
    if (!gname || !gname[0]) return 0;
    long long raw_sz = gvar->type ? type_size(gvar->type) : 0;
    if (raw_sz < 0 || raw_sz > 0x10000000LL) return -1;
    int sz = (int)raw_sz;
    if (gvar->type && gvar->type->kind == TY_ARRAY && gvar->type->base &&
        gvar->initializer && gvar->initializer->kind == ND_INIT_LIST) {
        long long esz_ll = type_size(gvar->type->base);
        int esz = (esz_ll > 0 && esz_ll <= 0x10000000LL) ? (int)esz_ll : 4;
        long long list_sz = (long long)esz * (long long)gvar->initializer->num_args;
        if (list_sz > 0x10000000LL) return -1;
        if ((int)list_sz > sz) sz = (int)list_sz;
    }
    if (gvar->type && gvar->type->kind == TY_STRUCT &&
        gvar->initializer && gvar->initializer->kind == ND_INIT_LIST) {
        StructField *f = gvar->type->fields;
        for (int i = 0; i < gvar->initializer->num_args && f; i++, f = f->next) {
            Node *elem = gvar->initializer->args[i];
            long long foff = f->offset;
            if (elem && elem->member_name[0]) {
                long long dummy_off = 0;
                StructField *sf = irw_find_struct_member(gvar->type, elem->member_name, &dummy_off);
                if (sf) { f = sf; foff = dummy_off; }
            }
            if (f->type && f->type->kind == TY_ARRAY && f->type->array_len <= 0 && f->type->base) {
                long long esz_ll = type_size(f->type->base);
                int esz = (esz_ll > 0 && esz_ll <= 0x10000000LL) ? (int)esz_ll : 4;
                int count = (elem && elem->kind == ND_INIT_LIST)
                            ? elem->num_args
                            : ((f->next == NULL) ? (gvar->initializer->num_args - i) : 1);
                long long end_off = foff + (long long)esz * (long long)count;
                if (end_off < 0 || end_off > 0x10000000LL) return -1;
                if ((int)end_off > sz) sz = (int)end_off;
                if (!elem || elem->kind != ND_INIT_LIST) break;
            }
        }
    }
    if (sz <= 0) sz = 4;
    IrwGlobalVar *existing = irw_global_find(gmap, gname);
    if (existing) {
        if (sz > existing->size) {
            uint32_t galign = (sz >= 8) ? 8U : 4U;
            *static_off = (*static_off + (galign - 1U)) & ~(galign - 1U);
            existing->offset = *static_off;
            existing->size = sz;
            existing->type = gvar->type;
            *static_off += (uint32_t)sz;
        }
        if (!existing->init && gvar->initializer) {
            existing->init = gvar->initializer;
            if (gvar->type && (!existing->type || type_size(gvar->type) >= existing->size)) {
                existing->type = gvar->type;
            }
        }
        return 0;
    }
    if (gmap->count >= gmap->cap) {
        int new_cap = gmap->cap ? gmap->cap * 2 : 64;
        IrwGlobalVar *nv = (IrwGlobalVar *)realloc(gmap->vars, (size_t)new_cap * sizeof(IrwGlobalVar));
        if (!nv) return -1;
        memset(nv + gmap->cap, 0, (size_t)(new_cap - gmap->cap) * sizeof(IrwGlobalVar));
        gmap->vars = nv;
        gmap->cap = new_cap;
    }
    uint32_t galign = (sz >= 8) ? 8U : 4U;
    *static_off = (*static_off + (galign - 1U)) & ~(galign - 1U);
    int g_idx = gmap->count++;
    IrwGlobalVar *gv = &gmap->vars[g_idx];
    memset(gv, 0, sizeof(IrwGlobalVar));
    strncpy(gv->name, gname, sizeof(gv->name) - 1);
    gv->offset = *static_off;
    gv->size = sz;
    gv->type = gvar->type;
    gv->init = gvar->initializer;
    *static_off += (uint32_t)sz;
    return 0;
}

static void irw_fill_ginit(Compiler *cc, const WasmModule *mod, IrwGlobalMap *gmap,
                           Node *init, Type *t, uint8_t *dst, int max_sz) {
    if (!init || max_sz <= 0) return;
    if (init->kind == ND_INIT_LIST) {
        if (t && (t->kind == TY_STRUCT || t->kind == TY_UNION)) {
            StructField *f = t->fields;
            for (int i = 0; i < init->num_args && f; i++, f = f->next) {
                Node *elem = init->args[i];
                long long foff_ll = f->offset;
                if (elem && elem->member_name[0]) {
                    long long dummy_off = 0;
                    StructField *sf = irw_find_struct_member(t, elem->member_name, &dummy_off);
                    if (sf) { f = sf; foff_ll = dummy_off; }
                }
                if (foff_ll < 0 || foff_ll > (long long)max_sz) {
                    if (t->kind == TY_UNION) break;
                    continue;
                }
                int foff = (int)foff_ll;
                if (f->is_bitfield) {
                    long long c_off_ll = f->offset;
                    if (c_off_ll < 0 || c_off_ll > (long long)max_sz) {
                        if (t->kind == TY_UNION) break;
                        continue;
                    }
                    int c_off = (int)c_off_ll;
                    long long c_sz_ll = f->type ? type_size(f->type) : 0;
                    int c_sz = (c_sz_ll > 0 && c_sz_ll <= 8) ? (int)c_sz_ll : 4;
                    uint64_t bit_accum = 0;
                    if (c_off >= 0 && c_sz > 0 && c_off + c_sz <= max_sz) {
                        memcpy(&bit_accum, dst + c_off, c_sz <= 8 ? (size_t)c_sz : 8);
                    }
                    while (f && f->is_bitfield && f->offset == c_off_ll && i < init->num_args) {
                        Node *belem = init->args[i];
                        while (belem && belem->kind == ND_CAST) belem = belem->lhs;
                        int bok = 1;
                        long long bval = irw_eval_const_int(belem, &bok);
                        uint64_t bmask = (f->bit_size >= 64) ? ~0ULL : ((1ULL << f->bit_size) - 1ULL);
                        bit_accum = (bit_accum & ~(bmask << f->bit_offset)) | (((uint64_t)bval & bmask) << f->bit_offset);
                        if (f->next && f->next->is_bitfield && f->next->offset == c_off_ll && (i + 1) < init->num_args) {
                            f = f->next;
                            i++;
                        } else {
                            break;
                        }
                    }
                    if (c_off >= 0 && c_sz > 0 && c_off + c_sz <= max_sz) {
                        memcpy(dst + c_off, &bit_accum, c_sz <= 8 ? (size_t)c_sz : 8);
                    }
                    if (t->kind == TY_UNION) break;
                    continue;
                }
                long long fsz_ll = f->type ? type_size(f->type) : 0;
                int fsz = (fsz_ll > 0 && fsz_ll <= (long long)max_sz) ? (int)fsz_ll : 0;
                if (f->type && f->type->kind == TY_ARRAY && f->type->array_len <= 0 && foff >= 0 && foff < max_sz) {
                    fsz = max_sz - foff;
                    if (elem && elem->kind != ND_INIT_LIST && f->next == NULL) {
                        Type *et = f->type->base;
                        long long esz_ll = et ? type_size(et) : 0;
                        int esz = (esz_ll > 0 && esz_ll <= (long long)max_sz) ? (int)esz_ll : 4;
                        for (int fi = 0; i < init->num_args && foff + (fi + 1) * esz <= max_sz; i++, fi++) {
                            irw_fill_ginit(cc, mod, gmap, init->args[i], et, dst + foff + fi * esz, esz);
                        }
                        break;
                    }
                }
                if (f->type && foff >= 0 && fsz > 0 && foff + fsz <= max_sz) {
                    irw_fill_ginit(cc, mod, gmap, elem, f->type, dst + foff, fsz);
                }
                if (t->kind == TY_UNION) break;
            }
        } else {
            Type *et = (t && t->base) ? t->base : t;
            if (init->num_args == 1 && init->args[0] && init->args[0]->kind == ND_STR &&
                t && t->kind == TY_ARRAY && et && type_size(et) == 1) {
                irw_fill_ginit(cc, mod, gmap, init->args[0], t, dst, max_sz);
                return;
            }
            long long esz_ll = et ? type_size(et) : 0;
            int esz = (esz_ll > 0 && esz_ll <= (long long)max_sz) ? (int)esz_ll : 4;
            for (int i = 0; i < init->num_args && (i + 1) * esz <= max_sz; i++) {
                irw_fill_ginit(cc, mod, gmap, init->args[i], et, dst + i * esz, esz);
            }
        }
        return;
    }
    if (t && (t->kind == TY_STRUCT || t->kind == TY_UNION) &&
        !(init->type && (init->type->kind == TY_STRUCT || init->type->kind == TY_UNION))) {
        if (t->fields && t->fields->type &&
            t->fields->offset >= 0 && t->fields->offset < (long long)max_sz) {
            int foff0 = (int)t->fields->offset;
            long long fsz_ll = type_size(t->fields->type);
            int fsz = (fsz_ll > 0 && (long long)foff0 + fsz_ll <= (long long)max_sz)
                      ? (int)fsz_ll : (max_sz - foff0);
            irw_fill_ginit(cc, mod, gmap, init, t->fields->type, dst + foff0, fsz);
        }
        return;
    }
    while (init && init->kind == ND_CAST) init = init->lhs;
    if (!init) return;
    if (init->kind == ND_STR) {
        int s_idx = init->str_id;
        if (t && t->kind == TY_ARRAY && cc && s_idx >= 0 && s_idx < cc->num_strings && cc->strings[s_idx].data) {
            int slen = cc->strings[s_idx].len;
            if (slen < 0) slen = (int)strlen(cc->strings[s_idx].data);
            int cpy = (slen + 1 <= max_sz) ? (slen + 1) : max_sz;
            if (cpy > 0) memcpy(dst, cc->strings[s_idx].data, (size_t)cpy);
            return;
        }
        uint64_t pval = (uint64_t)irw_str_offset_by_id(gmap, s_idx);
        memcpy(dst, &pval, max_sz <= 8 ? (size_t)max_sz : 8);
        return;
    }
    if (init->kind == ND_FLIT ||
        (init->kind == ND_NEG && init->lhs && init->lhs->kind == ND_FLIT) ||
        (t && (t->kind == TY_FLOAT || t->kind == TY_DOUBLE))) {
        double dv = 0.0;
        if (!irw_eval_ginit_double(init, &dv)) {
            int ok = 1;
            long long iv = irw_eval_const_int(init, &ok);
            dv = ok ? (double)iv : (double)init->int_val;
        }
        if (t && t->kind == TY_FLOAT) {
            float fv = (float)dv;
            if (max_sz >= 4) memcpy(dst, &fv, 4);
        } else if (max_sz >= 8) {
            memcpy(dst, &dv, 8);
        }
        return;
    }
    int64_t ptr_val = 0;
    if (irw_eval_ginit_ptr(mod, gmap, init, &ptr_val)) {
        memcpy(dst, &ptr_val, max_sz <= 8 ? (size_t)max_sz : 8);
        return;
    }
    while (init && (init->kind == ND_CAST || init->kind == ND_ADDR)) init = init->lhs;
    if (!init) return;
    const char *nm = irw_node_var_name(init);
    int fidx = (nm && nm[0]) ? irw_func_table_slot(mod, nm) : -1, ok = 1;
    int64_t val = (fidx >= 0) ? (int64_t)fidx : (int64_t)irw_eval_const_int(init, &ok);
    if (fidx < 0 && !ok) val = (int64_t)init->int_val;
    memcpy(dst, &val, max_sz <= 8 ? (size_t)max_sz : 8);
}

/* ========================================================================= */
/* Per-Function Virtual Register Map & Stack Frame Analysis                  */
/* ========================================================================= */

typedef struct {
    char name[IR_NAME_MAX];
    ir_type_t ir_ty;
    uint8_t vt;
    uint32_t local_idx;
    uint32_t vec_locals[4];
    uint8_t vec_chunks;
} IrwVReg;

typedef struct {
    IrwVReg *regs;
    int count;
    int cap;

    int neg_span;        /* linear memory bytes reserved for negative %stack_ offsets */
    int frame_size;      /* 16-byte aligned total frame size */
    int has_alloca;
    int fp_local_idx;
    int saved_sp_idx;
    int va_ptr_local_idx;
    int pc_local_idx;
    int ret_local_idx;
    int tmp_i32_a;
    int tmp_i32_b;
    int tmp_i64_a;
    int tmp_f32_a;
    int tmp_f64_a;
} IrwFuncCtx;

static IrwVReg *irw_vreg_find(IrwFuncCtx *ctx, const char *name) {
    if (!ctx || !name || !name[0]) return NULL;
    for (int i = 0; i < ctx->count; i++) {
        if (strcmp(ctx->regs[i].name, name) == 0) return &ctx->regs[i];
    }
    return NULL;
}

static IrwVReg *irw_vreg_ensure(IrwFuncCtx *ctx, WasmFunction *fn, const char *name, ir_type_t ir_ty) {
    if (!ctx || !name || !name[0]) return NULL;
    IrwVReg *ex = irw_vreg_find(ctx, name);
    if (ex) return ex;
    if (ctx->count >= ctx->cap) {
        int nc = ctx->cap ? ctx->cap * 2 : 64;
        IrwVReg *nr = (IrwVReg *)realloc(ctx->regs, (size_t)nc * sizeof(IrwVReg));
        if (!nr) return NULL;
        ctx->regs = nr;
        ctx->cap = nc;
    }
    uint8_t vt = irw_valtype_from_ir(ir_ty);
    if (vt == WASM_TYPE_VOID) vt = WASM_TYPE_I32;
    int chunks = (ir_ty == IR_TY_V8F64) ? 4 : ((ir_ty == IR_TY_V4F64) ? 2 : 0);
    int need_locals = chunks > 0 ? chunks : 1;
    if (wasm_func_reserve_locals(fn, fn->num_locals + (uint32_t)need_locals) < 0) return NULL;
    uint32_t first_lidx = fn->num_params + fn->num_locals;
    uint32_t vec_locs[4] = {0, 0, 0, 0};
    for (int k = 0; k < need_locals; k++) {
        uint32_t idx = fn->num_params + fn->num_locals;
        fn->local_types[fn->num_locals++] = vt;
        if (k < 4) vec_locs[k] = idx;
    }
    IrwVReg *vr = &ctx->regs[ctx->count++];
    memset(vr, 0, sizeof(IrwVReg));
    snprintf(vr->name, IR_NAME_MAX, "%s", name);
    vr->ir_ty = ir_ty;
    vr->vt = vt;
    vr->local_idx = first_lidx;
    vr->vec_chunks = (uint8_t)chunks;
    for (int k = 0; k < 4; k++) vr->vec_locals[k] = vec_locs[k];
    return vr;
}

static ir_type_t irw_dst_value_type(const ir_node_t *n) {
    if (!n) return IR_TY_I32;
    if (n->op == IR_VLOAD4) return IR_TY_V4F64;
    if (n->op == IR_VLOAD8) return IR_TY_V8F64;
    if (n->op >= IR_FCMP_OEQ && n->op <= IR_FCMP_UGE) return IR_TY_I32;
    if (n->op >= IR_EQ && n->op <= IR_GE) return IR_TY_I32;
    if (n->op == IR_VEXTRACT) return (n->type == IR_TY_I64 || n->type == IR_TY_U64 || n->type == IR_TY_F64) ? n->type : IR_TY_I32;
    return (n->type == IR_TY_VOID) ? IR_TY_I32 : n->type;
}

static int irw_parse_stack_offset(const char *s, int *out_off) {
    if (!s || strncmp(s, "%stack_", 7) != 0) return 0;
    char *end = NULL;
    long v = strtol(s + 7, &end, 10);
    if (!end || end == s + 7 || *end != '\0') return 0;
    *out_off = (int)v;
    return 1;
}

static int irw_is_vreg_token(const IrwGlobalMap *gmap, const char *s) {
    if (!s || s[0] != '%' || !s[1]) return 0;
    int dummy = 0;
    if (irw_parse_stack_offset(s, &dummy)) return 0;
    if (irw_global_find((IrwGlobalMap *)gmap, s) != NULL) return 0;
    return 1;
}

static int irw_alloc_scratch_local(WasmFunction *fn, uint8_t vt) {
    if (wasm_func_reserve_locals(fn, fn->num_locals + 1U) < 0) return -1;
    int idx = (int)(fn->num_params + fn->num_locals);
    fn->local_types[fn->num_locals++] = vt;
    return idx;
}

/* ========================================================================= */
/* CFG Partitioning for Flat ir_node_t List                                  */
/* ========================================================================= */

typedef enum {
    IRW_TERM_FALL = 0,
    IRW_TERM_BR,
    IRW_TERM_BR_IF,
    IRW_TERM_RET,
    IRW_TERM_EXIT
} IrwTermKind;

typedef struct {
    char label[IR_LABEL_MAX];
    const ir_node_t **insns;
    int num_insns;
    int cap_insns;
    IrwTermKind term;
    const ir_node_t *term_node;
    int target;
    int fall_target;
} IrwBlock;

typedef struct {
    IrwBlock *blocks;
    int count;
    int cap;
} IrwCfg;

static void irw_cfg_free(IrwCfg *cfg) {
    if (!cfg) return;
    for (int i = 0; i < cfg->count; i++) {
        free((void *)cfg->blocks[i].insns);
    }
    free(cfg->blocks);
    cfg->blocks = NULL;
    cfg->count = 0;
    cfg->cap = 0;
}

static int irw_cfg_new_block(IrwCfg *cfg, const char *label) {
    if (cfg->count >= cfg->cap) {
        int nc = cfg->cap ? cfg->cap * 2 : 32;
        IrwBlock *nb = (IrwBlock *)realloc(cfg->blocks, (size_t)nc * sizeof(IrwBlock));
        if (!nb) return -1;
        cfg->blocks = nb;
        cfg->cap = nc;
    }
    int id = cfg->count++;
    IrwBlock *b = &cfg->blocks[id];
    memset(b, 0, sizeof(IrwBlock));
    if (label && label[0]) strncpy(b->label, label, IR_LABEL_MAX - 1);
    b->target = -1;
    b->fall_target = -1;
    return id;
}

static int irw_cfg_find_or_create_label(IrwCfg *cfg, const char *label) {
    if (!label || !label[0]) return -1;
    for (int i = 0; i < cfg->count; i++) {
        if (cfg->blocks[i].label[0] && strcmp(cfg->blocks[i].label, label) == 0) {
            return i;
        }
    }
    return irw_cfg_new_block(cfg, label);
}

static int irw_cfg_append_insn(IrwCfg *cfg, int blk_id, const ir_node_t *n) {
    if (blk_id < 0 || blk_id >= cfg->count) return -1;
    IrwBlock *b = &cfg->blocks[blk_id];
    if (b->num_insns >= b->cap_insns) {
        int nc = b->cap_insns ? b->cap_insns * 2 : 16;
        const ir_node_t **ni = (const ir_node_t **)realloc(b->insns, (size_t)nc * sizeof(ir_node_t *));
        if (!ni) return -1;
        b->insns = ni;
        b->cap_insns = nc;
    }
    b->insns[b->num_insns++] = n;
    return 0;
}

static int irw_build_cfg(const ir_func_t *fn, IrwCfg *cfg) {
    memset(cfg, 0, sizeof(IrwCfg));
    int cur = irw_cfg_new_block(cfg, "");
    if (cur < 0) return -1;

    /* Pre-create labeled blocks so forward branches resolve cleanly without realloc races */
    for (const ir_node_t *n = fn->head; n; n = n->next) {
        if (n->op == IR_NOP || (n->flags & IRF_DEAD)) continue;
        if (n->op == IR_LABEL && n->label[0]) {
            if (irw_cfg_find_or_create_label(cfg, n->label) < 0) goto oom;
        }
    }

    for (const ir_node_t *n = fn->head; n; n = n->next) {
        if (n->op == IR_NOP || (n->flags & IRF_DEAD)) continue;

        if (n->op == IR_LABEL) {
            int lbl_blk = n->label[0] ? irw_cfg_find_or_create_label(cfg, n->label) : irw_cfg_new_block(cfg, "");
            if (lbl_blk < 0) goto oom;
            if (cur >= 0 && cur != lbl_blk && cfg->blocks[cur].term == IRW_TERM_FALL &&
                cfg->blocks[cur].fall_target < 0) {
                cfg->blocks[cur].fall_target = lbl_blk;
            }
            cur = lbl_blk;
            continue;
        }

        if (cur < 0) {
            cur = irw_cfg_new_block(cfg, "");
            if (cur < 0) goto oom;
        }

        if (n->op == IR_BR) {
            int tgt = n->label[0] ? irw_cfg_find_or_create_label(cfg, n->label) : -1;
            if (n->label[0] && tgt < 0) goto oom;
            cfg->blocks[cur].term = IRW_TERM_BR;
            cfg->blocks[cur].term_node = n;
            cfg->blocks[cur].target = tgt;
            cur = -1;
        } else if (n->op == IR_BR_IF) {
            int tgt = n->label[0] ? irw_cfg_find_or_create_label(cfg, n->label) : -1;
            if (n->label[0] && tgt < 0) goto oom;
            int fall = irw_cfg_new_block(cfg, "");
            if (fall < 0) goto oom;
            cfg->blocks[cur].term = IRW_TERM_BR_IF;
            cfg->blocks[cur].term_node = n;
            cfg->blocks[cur].target = tgt;
            cfg->blocks[cur].fall_target = fall;
            cur = fall;
        } else if (n->op == IR_RET || n->op == IR_RET2) {
            cfg->blocks[cur].term = IRW_TERM_RET;
            cfg->blocks[cur].term_node = n;
            cur = -1;
        } else {
            if (irw_cfg_append_insn(cfg, cur, n) < 0) goto oom;
        }
    }

    if (cur >= 0 && cfg->blocks[cur].term == IRW_TERM_FALL && cfg->blocks[cur].fall_target < 0) {
        cfg->blocks[cur].term = IRW_TERM_EXIT;
    }
    return 0;

oom:
    irw_cfg_free(cfg);
    return -1;
}

/* ========================================================================= */
/* WASM Code Emission Primitives                                             */
/* ========================================================================= */

static void irw_emit_memarg(WASMBuffer *b, uint32_t align_log2, uint32_t offset) {
    wasm_buf_append_uleb128(b, align_log2);
    wasm_buf_append_uleb128(b, offset);
}

static void irw_emit_zero(WASMBuffer *b, uint8_t vt) {
    switch (vt) {
        case WASM_TYPE_I64:
            wasm_buf_append_u8(b, WASM_OP_I64_CONST);
            wasm_buf_append_sleb128_i64(b, 0);
            break;
        case WASM_TYPE_F32:
            wasm_buf_append_u8(b, WASM_OP_F32_CONST);
            wasm_buf_append_f32(b, 0.0f);
            break;
        case WASM_TYPE_F64:
            wasm_buf_append_u8(b, WASM_OP_F64_CONST);
            wasm_buf_append_f64(b, 0.0);
            break;
        default:
            wasm_buf_append_u8(b, WASM_OP_I32_CONST);
            wasm_buf_append_sleb128(b, 0);
            break;
    }
}

static void irw_emit_narrow_i32(WASMBuffer *b, ir_type_t dst_ir) {
    switch (dst_ir) {
        case IR_TY_U8:
            wasm_buf_append_u8(b, WASM_OP_I32_CONST);
            wasm_buf_append_sleb128(b, 0xFF);
            wasm_buf_append_u8(b, WASM_OP_I32_AND);
            break;
        case IR_TY_I8:
            wasm_buf_append_u8(b, WASM_OP_I32_CONST);
            wasm_buf_append_sleb128(b, 24);
            wasm_buf_append_u8(b, WASM_OP_I32_SHL);
            wasm_buf_append_u8(b, WASM_OP_I32_CONST);
            wasm_buf_append_sleb128(b, 24);
            wasm_buf_append_u8(b, WASM_OP_I32_SHR_S);
            break;
        case IR_TY_U16:
            wasm_buf_append_u8(b, WASM_OP_I32_CONST);
            wasm_buf_append_sleb128(b, 0xFFFF);
            wasm_buf_append_u8(b, WASM_OP_I32_AND);
            break;
        case IR_TY_I16:
            wasm_buf_append_u8(b, WASM_OP_I32_CONST);
            wasm_buf_append_sleb128(b, 16);
            wasm_buf_append_u8(b, WASM_OP_I32_SHL);
            wasm_buf_append_u8(b, WASM_OP_I32_CONST);
            wasm_buf_append_sleb128(b, 16);
            wasm_buf_append_u8(b, WASM_OP_I32_SHR_S);
            break;
        default:
            break;
    }
}

static void irw_emit_cast(WASMBuffer *b, ir_type_t src_ir, ir_type_t dst_ir, int explicit_narrow) {
    if (dst_ir == IR_TY_VOID || src_ir == IR_TY_VOID) return;
    uint8_t svt = irw_valtype_from_ir(src_ir);
    uint8_t dvt = irw_valtype_from_ir(dst_ir);
    int s_uns = irw_is_unsigned_ir(src_ir);

    if (svt == WASM_TYPE_I32 && dvt == WASM_TYPE_I32) {
        if (explicit_narrow || (src_ir != dst_ir &&
            (dst_ir == IR_TY_I8 || dst_ir == IR_TY_U8 || dst_ir == IR_TY_I16 || dst_ir == IR_TY_U16))) {
            irw_emit_narrow_i32(b, dst_ir);
        }
        return;
    }
    if (svt == WASM_TYPE_I32 && dvt == WASM_TYPE_I64) {
        if (src_ir == IR_TY_I8 || src_ir == IR_TY_I16) irw_emit_narrow_i32(b, src_ir);
        wasm_buf_append_u8(b, s_uns ? WASM_OP_I64_EXTEND_I32_U : WASM_OP_I64_EXTEND_I32_S);
        return;
    }
    if (svt == WASM_TYPE_I64 && dvt == WASM_TYPE_I32) {
        wasm_buf_append_u8(b, WASM_OP_I32_WRAP_I64);
        irw_emit_narrow_i32(b, dst_ir);
        return;
    }
    if (svt == WASM_TYPE_F32 && dvt == WASM_TYPE_F64) {
        wasm_buf_append_u8(b, WASM_OP_F64_PROMOTE_F32);
        return;
    }
    if (svt == WASM_TYPE_F64 && dvt == WASM_TYPE_F32) {
        wasm_buf_append_u8(b, WASM_OP_F32_DEMOTE_F64);
        return;
    }
    if (svt == WASM_TYPE_I32 && dvt == WASM_TYPE_F32) {
        wasm_buf_append_u8(b, s_uns ? WASM_OP_F32_CONVERT_I32_U : WASM_OP_F32_CONVERT_I32_S);
        return;
    }
    if (svt == WASM_TYPE_I32 && dvt == WASM_TYPE_F64) {
        wasm_buf_append_u8(b, s_uns ? WASM_OP_F64_CONVERT_I32_U : WASM_OP_F64_CONVERT_I32_S);
        return;
    }
    if (svt == WASM_TYPE_I64 && dvt == WASM_TYPE_F32) {
        wasm_buf_append_u8(b, s_uns ? WASM_OP_F32_CONVERT_I64_U : WASM_OP_F32_CONVERT_I64_S);
        return;
    }
    if (svt == WASM_TYPE_I64 && dvt == WASM_TYPE_F64) {
        wasm_buf_append_u8(b, s_uns ? WASM_OP_F64_CONVERT_I64_U : WASM_OP_F64_CONVERT_I64_S);
        return;
    }
    if (svt == WASM_TYPE_F32 && dvt == WASM_TYPE_I32) {
        int d_uns = irw_is_unsigned_ir(dst_ir);
        wasm_buf_append_u8(b, d_uns ? WASM_OP_I32_TRUNC_F32_U : WASM_OP_I32_TRUNC_F32_S);
        irw_emit_narrow_i32(b, dst_ir);
        return;
    }
    if (svt == WASM_TYPE_F64 && dvt == WASM_TYPE_I32) {
        int d_uns = irw_is_unsigned_ir(dst_ir);
        wasm_buf_append_u8(b, d_uns ? WASM_OP_I32_TRUNC_F64_U : WASM_OP_I32_TRUNC_F64_S);
        irw_emit_narrow_i32(b, dst_ir);
        return;
    }
    if (svt == WASM_TYPE_F32 && dvt == WASM_TYPE_I64) {
        int d_uns = irw_is_unsigned_ir(dst_ir);
        wasm_buf_append_u8(b, d_uns ? WASM_OP_I64_TRUNC_F32_U : WASM_OP_I64_TRUNC_F32_S);
        return;
    }
    if (svt == WASM_TYPE_F64 && dvt == WASM_TYPE_I64) {
        int d_uns = irw_is_unsigned_ir(dst_ir);
        wasm_buf_append_u8(b, d_uns ? WASM_OP_I64_TRUNC_F64_U : WASM_OP_I64_TRUNC_F64_S);
        return;
    }
}

static void irw_emit_typed_load_op(WASMBuffer *b, ir_type_t ir_ty, uint32_t offset) {
    switch (ir_ty) {
        case IR_TY_I8:
            wasm_buf_append_u8(b, WASM_OP_I32_LOAD8_S);
            irw_emit_memarg(b, 0, offset);
            break;
        case IR_TY_U8:
            wasm_buf_append_u8(b, WASM_OP_I32_LOAD8_U);
            irw_emit_memarg(b, 0, offset);
            break;
        case IR_TY_I16:
            wasm_buf_append_u8(b, WASM_OP_I32_LOAD16_S);
            irw_emit_memarg(b, 0, offset);
            break;
        case IR_TY_U16:
            wasm_buf_append_u8(b, WASM_OP_I32_LOAD16_U);
            irw_emit_memarg(b, 0, offset);
            break;
        case IR_TY_I64:
        case IR_TY_U64:
            wasm_buf_append_u8(b, WASM_OP_I64_LOAD);
            irw_emit_memarg(b, 0, offset);
            break;
        case IR_TY_F32:
            wasm_buf_append_u8(b, WASM_OP_F32_LOAD);
            irw_emit_memarg(b, 0, offset);
            break;
        case IR_TY_F64:
            wasm_buf_append_u8(b, WASM_OP_F64_LOAD);
            irw_emit_memarg(b, 0, offset);
            break;
        case IR_TY_I32:
        case IR_TY_U32:
        case IR_TY_PTR:
        default:
            wasm_buf_append_u8(b, WASM_OP_I32_LOAD);
            irw_emit_memarg(b, 0, offset);
            break;
    }
}

static void irw_emit_to_bool_i32(WASMBuffer *b, ir_type_t src_ir) {
    uint8_t vt = irw_valtype_from_ir(src_ir);
    if (vt == WASM_TYPE_I32) {
        wasm_buf_append_u8(b, WASM_OP_I32_EQZ);
        wasm_buf_append_u8(b, WASM_OP_I32_EQZ);
    } else if (vt == WASM_TYPE_I64) {
        wasm_buf_append_u8(b, WASM_OP_I64_EQZ);
        wasm_buf_append_u8(b, WASM_OP_I32_EQZ);
    } else if (vt == WASM_TYPE_F32) {
        wasm_buf_append_u8(b, WASM_OP_F32_CONST);
        wasm_buf_append_f32(b, 0.0f);
        wasm_buf_append_u8(b, WASM_OP_F32_NE);
    } else if (vt == WASM_TYPE_F64) {
        wasm_buf_append_u8(b, WASM_OP_F64_CONST);
        wasm_buf_append_f64(b, 0.0);
        wasm_buf_append_u8(b, WASM_OP_F64_NE);
    }
}

static void irw_emit_stack_addr(WasmFunction *fn, IrwFuncCtx *ctx, int stack_off) {
    uint32_t rel = (uint32_t)(ctx->neg_span + stack_off);
    wasm_buf_append_u8(&fn->body, WASM_OP_LOCAL_GET);
    wasm_buf_append_uleb128(&fn->body, (uint32_t)ctx->fp_local_idx);
    if (rel != 0) {
        wasm_buf_append_u8(&fn->body, WASM_OP_I32_CONST);
        wasm_buf_append_sleb128(&fn->body, (int32_t)rel);
        wasm_buf_append_u8(&fn->body, WASM_OP_I32_ADD);
    }
}

/* Emit address (always pushes WASM i32 onto value stack) */
static void irw_emit_addr_of(Compiler *cc, const WasmModule *mod, WasmFunction *fn,
                             IrwFuncCtx *ctx, IrwGlobalMap *gmap, const char *tok) {
    int stack_off = 0;
    if (!tok || !tok[0]) {
        wasm_buf_append_u8(&fn->body, WASM_OP_I32_CONST);
        wasm_buf_append_sleb128(&fn->body, 0);
        return;
    }
    if (irw_parse_stack_offset(tok, &stack_off)) {
        irw_emit_stack_addr(fn, ctx, stack_off);
        return;
    }
    if (strncmp(tok, ".LS", 3) == 0 || strncmp(tok, ".Lstr_", 6) == 0) {
        uint32_t soff = irw_lookup_str_label(cc, gmap, tok);
        wasm_buf_append_u8(&fn->body, WASM_OP_I32_CONST);
        wasm_buf_append_sleb128(&fn->body, (int32_t)soff);
        return;
    }
    IrwGlobalVar *gv = irw_global_find(gmap, tok);
    if (gv) {
        wasm_buf_append_u8(&fn->body, WASM_OP_I32_CONST);
        wasm_buf_append_sleb128(&fn->body, (int32_t)gv->offset);
        return;
    }
    const char *fname = (tok[0] == '%') ? tok + 1 : tok;
    int fidx = irw_func_table_slot(mod, fname);
    if (fidx >= 0) {
        wasm_buf_append_u8(&fn->body, WASM_OP_I32_CONST);
        wasm_buf_append_sleb128(&fn->body, (int32_t)fidx);
        return;
    }
    IrwVReg *vr = irw_vreg_find(ctx, tok);
    if (vr) {
        wasm_buf_append_u8(&fn->body, WASM_OP_LOCAL_GET);
        wasm_buf_append_uleb128(&fn->body, vr->local_idx);
        irw_emit_cast(&fn->body, vr->ir_ty, IR_TY_PTR, 0);
        return;
    }
    wasm_buf_append_u8(&fn->body, WASM_OP_I32_CONST);
    wasm_buf_append_sleb128(&fn->body, 0);
}

/* Load an IR operand onto the WASM stack coerced to `want_ir`, return its IR type before cast if known */
static ir_type_t irw_operand_ir_type(const IrwFuncCtx *ctx, const IrwGlobalMap *gmap,
                                     const char *tok, ir_type_t fallback) {
    if (!tok || !tok[0]) return fallback;
    if (isdigit((unsigned char)tok[0]) || (tok[0] == '-' && isdigit((unsigned char)tok[1]))) {
        return (fallback == IR_TY_VOID) ? IR_TY_I64 : fallback;
    }
    IrwVReg *vr = irw_vreg_find((IrwFuncCtx *)ctx, tok);
    if (vr) return vr->ir_ty;
    IrwGlobalVar *gv = irw_global_find((IrwGlobalMap *)gmap, tok);
    if (gv && gv->type) return irw_ir_type_from_ctype(gv->type);
    return fallback;
}

static void irw_emit_load_operand(Compiler *cc, const WasmModule *mod, WasmFunction *fn,
                                  IrwFuncCtx *ctx, IrwGlobalMap *gmap,
                                  const char *tok, ir_type_t want_ir) {
    uint8_t want_vt = irw_valtype_from_ir(want_ir);
    if (want_vt == WASM_TYPE_VOID) want_vt = WASM_TYPE_I32;

    if (!tok || !tok[0]) {
        irw_emit_zero(&fn->body, want_vt);
        return;
    }
    if (isdigit((unsigned char)tok[0]) || (tok[0] == '-' && isdigit((unsigned char)tok[1]))) {
        long long v = strtoll(tok, NULL, 0);
        if (want_vt == WASM_TYPE_I64) {
            wasm_buf_append_u8(&fn->body, WASM_OP_I64_CONST);
            wasm_buf_append_sleb128_i64(&fn->body, (int64_t)v);
        } else if (want_vt == WASM_TYPE_F32) {
            wasm_buf_append_u8(&fn->body, WASM_OP_F32_CONST);
            wasm_buf_append_f32(&fn->body, (float)v);
        } else if (want_vt == WASM_TYPE_F64) {
            wasm_buf_append_u8(&fn->body, WASM_OP_F64_CONST);
            wasm_buf_append_f64(&fn->body, (double)v);
        } else {
            wasm_buf_append_u8(&fn->body, WASM_OP_I32_CONST);
            wasm_buf_append_sleb128(&fn->body, (int32_t)v);
            irw_emit_narrow_i32(&fn->body, want_ir);
        }
        return;
    }
    if (strncmp(tok, ".LS", 3) == 0 || strncmp(tok, ".Lstr_", 6) == 0) {
        uint32_t soff = irw_lookup_str_label(cc, gmap, tok);
        wasm_buf_append_u8(&fn->body, WASM_OP_I32_CONST);
        wasm_buf_append_sleb128(&fn->body, (int32_t)soff);
        irw_emit_cast(&fn->body, IR_TY_PTR, want_ir, 0);
        return;
    }
    int stack_off = 0;
    if (irw_parse_stack_offset(tok, &stack_off)) {
        irw_emit_stack_addr(fn, ctx, stack_off);
        irw_emit_typed_load_op(&fn->body, want_ir, 0);
        return;
    }
    IrwVReg *vr = irw_vreg_find(ctx, tok);
    if (vr) {
        wasm_buf_append_u8(&fn->body, WASM_OP_LOCAL_GET);
        wasm_buf_append_uleb128(&fn->body, vr->local_idx);
        irw_emit_cast(&fn->body, vr->ir_ty, want_ir, 0);
        return;
    }
    IrwGlobalVar *gv = irw_global_find(gmap, tok);
    if (gv) {
        ir_type_t g_ir = gv->type ? irw_ir_type_from_ctype(gv->type) : want_ir;
        wasm_buf_append_u8(&fn->body, WASM_OP_I32_CONST);
        wasm_buf_append_sleb128(&fn->body, (int32_t)gv->offset);
        if (gv->type && (gv->type->kind == TY_ARRAY || gv->type->kind == TY_STRUCT || gv->type->kind == TY_UNION)) {
            irw_emit_cast(&fn->body, IR_TY_PTR, want_ir, 0);
        } else {
            irw_emit_typed_load_op(&fn->body, g_ir, 0);
            irw_emit_cast(&fn->body, g_ir, want_ir, 0);
        }
        return;
    }
    const char *fname = (tok[0] == '%') ? tok + 1 : tok;
    int fidx = irw_func_table_slot(mod, fname);
    if (fidx >= 0) {
        wasm_buf_append_u8(&fn->body, WASM_OP_I32_CONST);
        wasm_buf_append_sleb128(&fn->body, (int32_t)fidx);
        irw_emit_cast(&fn->body, IR_TY_PTR, want_ir, 0);
        return;
    }
    irw_emit_zero(&fn->body, want_vt);
}

static void irw_emit_store_dst(WasmFunction *fn, IrwVReg *dst) {
    if (!dst) {
        wasm_buf_append_u8(&fn->body, WASM_OP_DROP);
        return;
    }
    wasm_buf_append_u8(&fn->body, WASM_OP_LOCAL_SET);
    wasm_buf_append_uleb128(&fn->body, dst->local_idx);
}

static void irw_emit_memcpy(WasmFunction *fn, IrwFuncCtx *ctx, int src_is_null, uint32_t nbytes) {
    /* Expects tmp_i32_a = dst_ptr, tmp_i32_b = src_ptr */
    WASMBuffer *b = &fn->body;
    if (nbytes == 0) return;
    if (src_is_null) {
        for (uint32_t off = 0; off < nbytes;) {
            wasm_buf_append_u8(b, WASM_OP_LOCAL_GET);
            wasm_buf_append_uleb128(b, (uint32_t)ctx->tmp_i32_a);
            if (off + 8U <= nbytes) {
                wasm_buf_append_u8(b, WASM_OP_I64_CONST);
                wasm_buf_append_sleb128_i64(b, 0);
                wasm_buf_append_u8(b, WASM_OP_I64_STORE);
                irw_emit_memarg(b, 0, off);
                off += 8U;
            } else if (off + 4U <= nbytes) {
                wasm_buf_append_u8(b, WASM_OP_I32_CONST);
                wasm_buf_append_sleb128(b, 0);
                wasm_buf_append_u8(b, WASM_OP_I32_STORE);
                irw_emit_memarg(b, 0, off);
                off += 4U;
            } else {
                wasm_buf_append_u8(b, WASM_OP_I32_CONST);
                wasm_buf_append_sleb128(b, 0);
                wasm_buf_append_u8(b, WASM_OP_I32_STORE8);
                irw_emit_memarg(b, 0, off);
                off += 1U;
            }
        }
        return;
    }
    for (uint32_t off = 0; off < nbytes;) {
        wasm_buf_append_u8(b, WASM_OP_LOCAL_GET);
        wasm_buf_append_uleb128(b, (uint32_t)ctx->tmp_i32_a);
        wasm_buf_append_u8(b, WASM_OP_LOCAL_GET);
        wasm_buf_append_uleb128(b, (uint32_t)ctx->tmp_i32_b);
        if (off + 8U <= nbytes) {
            wasm_buf_append_u8(b, WASM_OP_I64_LOAD);
            irw_emit_memarg(b, 0, off);
            wasm_buf_append_u8(b, WASM_OP_I64_STORE);
            irw_emit_memarg(b, 0, off);
            off += 8U;
        } else if (off + 4U <= nbytes) {
            wasm_buf_append_u8(b, WASM_OP_I32_LOAD);
            irw_emit_memarg(b, 0, off);
            wasm_buf_append_u8(b, WASM_OP_I32_STORE);
            irw_emit_memarg(b, 0, off);
            off += 4U;
        } else {
            wasm_buf_append_u8(b, WASM_OP_I32_LOAD8_U);
            irw_emit_memarg(b, 0, off);
            wasm_buf_append_u8(b, WASM_OP_I32_STORE8);
            irw_emit_memarg(b, 0, off);
            off += 1U;
        }
    }
}

/* Emit ordered / unordered float comparison yielding i32 (0 or 1) */
static void irw_emit_fcmp_op(Compiler *cc, const WasmModule *mod, WasmFunction *fn,
                             IrwFuncCtx *ctx, IrwGlobalMap *gmap, const ir_node_t *n) {
    WASMBuffer *b = &fn->body;
    int is_f32 = (n->type == IR_TY_F32);
    ir_type_t cmp_ty = is_f32 ? IR_TY_F32 : IR_TY_F64;

    if (n->op == IR_FCMP_OEQ || n->op == IR_FCMP_OLT || n->op == IR_FCMP_OLE ||
        n->op == IR_FCMP_OGT || n->op == IR_FCMP_OGE || n->op == IR_FCMP_UNE) {
        irw_emit_load_operand(cc, mod, fn, ctx, gmap, n->src1, cmp_ty);
        irw_emit_load_operand(cc, mod, fn, ctx, gmap, n->src2, cmp_ty);
        uint8_t op = WASM_OP_F64_EQ;
        switch (n->op) {
            case IR_FCMP_OEQ: op = is_f32 ? WASM_OP_F32_EQ : WASM_OP_F64_EQ; break;
            case IR_FCMP_UNE: op = is_f32 ? WASM_OP_F32_NE : WASM_OP_F64_NE; break;
            case IR_FCMP_OLT: op = is_f32 ? WASM_OP_F32_LT : WASM_OP_F64_LT; break;
            case IR_FCMP_OGT: op = is_f32 ? WASM_OP_F32_GT : WASM_OP_F64_GT; break;
            case IR_FCMP_OLE: op = is_f32 ? WASM_OP_F32_LE : WASM_OP_F64_LE; break;
            case IR_FCMP_OGE: op = is_f32 ? WASM_OP_F32_GE : WASM_OP_F64_GE; break;
            default: break;
        }
        wasm_buf_append_u8(b, op);
        return;
    }

    if (n->op == IR_FCMP_ULT || n->op == IR_FCMP_ULE ||
        n->op == IR_FCMP_UGT || n->op == IR_FCMP_UGE) {
        irw_emit_load_operand(cc, mod, fn, ctx, gmap, n->src1, cmp_ty);
        irw_emit_load_operand(cc, mod, fn, ctx, gmap, n->src2, cmp_ty);
        uint8_t inv_op = WASM_OP_F64_GE;
        if (n->op == IR_FCMP_ULT) inv_op = is_f32 ? WASM_OP_F32_GE : WASM_OP_F64_GE;
        else if (n->op == IR_FCMP_ULE) inv_op = is_f32 ? WASM_OP_F32_GT : WASM_OP_F64_GT;
        else if (n->op == IR_FCMP_UGT) inv_op = is_f32 ? WASM_OP_F32_LE : WASM_OP_F64_LE;
        else if (n->op == IR_FCMP_UGE) inv_op = is_f32 ? WASM_OP_F32_LT : WASM_OP_F64_LT;
        wasm_buf_append_u8(b, inv_op);
        wasm_buf_append_u8(b, WASM_OP_I32_EQZ);
        return;
    }

    /* Remaining ordered/unordered combinations: ORD, UNO, ONE, UEQ */
    int tmp_l = is_f32 ? ctx->tmp_f32_a : ctx->tmp_f64_a;
    int tmp_r = irw_alloc_scratch_local(fn, is_f32 ? WASM_TYPE_F32 : WASM_TYPE_F64);
    if (tmp_r < 0) tmp_r = tmp_l;
    irw_emit_load_operand(cc, mod, fn, ctx, gmap, n->src1, cmp_ty);
    wasm_buf_append_u8(b, WASM_OP_LOCAL_SET);
    wasm_buf_append_uleb128(b, (uint32_t)tmp_l);
    irw_emit_load_operand(cc, mod, fn, ctx, gmap, n->src2, cmp_ty);
    wasm_buf_append_u8(b, WASM_OP_LOCAL_SET);
    wasm_buf_append_uleb128(b, (uint32_t)tmp_r);

    uint8_t eq_op = is_f32 ? WASM_OP_F32_EQ : WASM_OP_F64_EQ;
    uint8_t ne_op = is_f32 ? WASM_OP_F32_NE : WASM_OP_F64_NE;

    if (n->op == IR_FCMP_ORD || n->op == IR_FCMP_ONE) {
        /* (l == l) & (r == r) [& (l != r)] */
        wasm_buf_append_u8(b, WASM_OP_LOCAL_GET); wasm_buf_append_uleb128(b, (uint32_t)tmp_l);
        wasm_buf_append_u8(b, WASM_OP_LOCAL_GET); wasm_buf_append_uleb128(b, (uint32_t)tmp_l);
        wasm_buf_append_u8(b, eq_op);
        wasm_buf_append_u8(b, WASM_OP_LOCAL_GET); wasm_buf_append_uleb128(b, (uint32_t)tmp_r);
        wasm_buf_append_u8(b, WASM_OP_LOCAL_GET); wasm_buf_append_uleb128(b, (uint32_t)tmp_r);
        wasm_buf_append_u8(b, eq_op);
        wasm_buf_append_u8(b, WASM_OP_I32_AND);
        if (n->op == IR_FCMP_ONE) {
            wasm_buf_append_u8(b, WASM_OP_LOCAL_GET); wasm_buf_append_uleb128(b, (uint32_t)tmp_l);
            wasm_buf_append_u8(b, WASM_OP_LOCAL_GET); wasm_buf_append_uleb128(b, (uint32_t)tmp_r);
            wasm_buf_append_u8(b, ne_op);
            wasm_buf_append_u8(b, WASM_OP_I32_AND);
        }
        return;
    }

    /* UNO or UEQ: (l != l) | (r != r) [| (l == r)] */
    wasm_buf_append_u8(b, WASM_OP_LOCAL_GET); wasm_buf_append_uleb128(b, (uint32_t)tmp_l);
    wasm_buf_append_u8(b, WASM_OP_LOCAL_GET); wasm_buf_append_uleb128(b, (uint32_t)tmp_l);
    wasm_buf_append_u8(b, ne_op);
    wasm_buf_append_u8(b, WASM_OP_LOCAL_GET); wasm_buf_append_uleb128(b, (uint32_t)tmp_r);
    wasm_buf_append_u8(b, WASM_OP_LOCAL_GET); wasm_buf_append_uleb128(b, (uint32_t)tmp_r);
    wasm_buf_append_u8(b, ne_op);
    wasm_buf_append_u8(b, WASM_OP_I32_OR);
    if (n->op == IR_FCMP_UEQ) {
        wasm_buf_append_u8(b, WASM_OP_LOCAL_GET); wasm_buf_append_uleb128(b, (uint32_t)tmp_l);
        wasm_buf_append_u8(b, WASM_OP_LOCAL_GET); wasm_buf_append_uleb128(b, (uint32_t)tmp_r);
        wasm_buf_append_u8(b, eq_op);
        wasm_buf_append_u8(b, WASM_OP_I32_OR);
    }
}

static int irw_emit_builtin_intrinsic(Compiler *cc, const WasmModule *mod, WasmFunction *fn,
                                      IrwFuncCtx *ctx, IrwGlobalMap *gmap,
                                      const char *fname, const ir_node_t *const *args, int nargs,
                                      const char *fallback_arg, ir_type_t ret_ir, IrwVReg *dst) {
    WASMBuffer *b = &fn->body;
    const ir_node_t *arg_node = (nargs > 0 && args) ? args[0] : NULL;
    const char *arg_tok = arg_node ? arg_node->src1 : fallback_arg;
    ir_type_t arg_ir = arg_node ? arg_node->type : irw_operand_ir_type(ctx, gmap, arg_tok, ret_ir);

    if (strcmp(fname, "__builtin_va_start") == 0) {
        if (nargs < 1 || !args || !args[0] || !arg_tok || !arg_tok[0]) return -1;
        irw_emit_load_operand(cc, mod, fn, ctx, gmap, arg_tok, IR_TY_PTR);
        if (ctx->va_ptr_local_idx >= 0) {
            wasm_buf_append_u8(b, WASM_OP_LOCAL_GET);
            wasm_buf_append_uleb128(b, (uint32_t)ctx->va_ptr_local_idx);
        } else {
            wasm_buf_append_u8(b, WASM_OP_I32_CONST);
            wasm_buf_append_sleb128(b, 0);
        }
        wasm_buf_append_u8(b, WASM_OP_I32_STORE);
        irw_emit_memarg(b, 0, 8);
        if (dst) { irw_emit_zero(b, dst->vt); irw_emit_store_dst(fn, dst); }
        return 0;
    }
    if (strcmp(fname, "__builtin_va_copy") == 0) {
        if (nargs < 2 || !args || !args[0] || !args[1] ||
            !args[0]->src1[0] || !args[1]->src1[0]) return -1;
        irw_emit_load_operand(cc, mod, fn, ctx, gmap, args[0]->src1, IR_TY_PTR);
        irw_emit_load_operand(cc, mod, fn, ctx, gmap, args[1]->src1, IR_TY_PTR);
        wasm_buf_append_u8(b, WASM_OP_I32_LOAD);
        irw_emit_memarg(b, 0, 8);
        wasm_buf_append_u8(b, WASM_OP_I32_STORE);
        irw_emit_memarg(b, 0, 8);
        if (dst) { irw_emit_zero(b, dst->vt); irw_emit_store_dst(fn, dst); }
        return 0;
    }
    if (strcmp(fname, "__builtin_va_end") == 0) {
        if (dst) { irw_emit_zero(b, dst->vt); irw_emit_store_dst(fn, dst); }
        return 0;
    }
    if (strcmp(fname, "__builtin_va_arg") == 0) {
        if (nargs < 1 || !args || !args[0] || !arg_tok || !arg_tok[0]) return -1;
        irw_emit_load_operand(cc, mod, fn, ctx, gmap, arg_tok, IR_TY_PTR);
        wasm_buf_append_u8(b, WASM_OP_LOCAL_TEE);
        wasm_buf_append_uleb128(b, (uint32_t)ctx->tmp_i32_a);
        wasm_buf_append_u8(b, WASM_OP_I32_LOAD);
        irw_emit_memarg(b, 0, 8);
        wasm_buf_append_u8(b, WASM_OP_LOCAL_TEE);
        wasm_buf_append_uleb128(b, (uint32_t)ctx->tmp_i32_b);

        wasm_buf_append_u8(b, WASM_OP_LOCAL_GET);
        wasm_buf_append_uleb128(b, (uint32_t)ctx->tmp_i32_a);
        wasm_buf_append_u8(b, WASM_OP_LOCAL_GET);
        wasm_buf_append_uleb128(b, (uint32_t)ctx->tmp_i32_b);
        wasm_buf_append_u8(b, WASM_OP_I32_CONST);
        wasm_buf_append_sleb128(b, 8);
        wasm_buf_append_u8(b, WASM_OP_I32_ADD);
        wasm_buf_append_u8(b, WASM_OP_I32_STORE);
        irw_emit_memarg(b, 0, 8);

        wasm_buf_append_u8(b, WASM_OP_LOCAL_GET);
        wasm_buf_append_uleb128(b, (uint32_t)ctx->tmp_i32_b);
        if (ret_ir == IR_TY_F32) {
            wasm_buf_append_u8(b, WASM_OP_F64_LOAD);
            irw_emit_memarg(b, 0, 0);
            wasm_buf_append_u8(b, WASM_OP_F32_DEMOTE_F64);
            if (dst) irw_emit_cast(b, IR_TY_F32, dst->ir_ty, 0);
        } else if (ret_ir == IR_TY_F64) {
            wasm_buf_append_u8(b, WASM_OP_F64_LOAD);
            irw_emit_memarg(b, 0, 0);
            if (dst) irw_emit_cast(b, IR_TY_F64, dst->ir_ty, 0);
        } else if (ret_ir == IR_TY_I64 || ret_ir == IR_TY_U64) {
            wasm_buf_append_u8(b, WASM_OP_I64_LOAD);
            irw_emit_memarg(b, 0, 0);
            if (dst) irw_emit_cast(b, ret_ir, dst->ir_ty, 0);
        } else {
            wasm_buf_append_u8(b, WASM_OP_I32_LOAD);
            irw_emit_memarg(b, 0, 0);
            irw_emit_narrow_i32(b, ret_ir);
            if (dst && dst->ir_ty != ret_ir) irw_emit_cast(b, ret_ir, dst->ir_ty, 0);
        }
        irw_emit_store_dst(fn, dst);
        return 0;
    }

    if (strcmp(fname, "sqrtf") == 0 || strcmp(fname, "fabsf") == 0) {
        irw_emit_load_operand(cc, mod, fn, ctx, gmap, arg_tok, IR_TY_F32);
        wasm_buf_append_u8(b, strcmp(fname, "sqrtf") == 0 ? WASM_OP_F32_SQRT : WASM_OP_F32_ABS);
        if (dst) { irw_emit_cast(b, IR_TY_F32, dst->ir_ty, 0); irw_emit_store_dst(fn, dst); }
        else wasm_buf_append_u8(b, WASM_OP_DROP);
        return 0;
    }
    if (strcmp(fname, "sqrt") == 0 || strcmp(fname, "fabs") == 0) {
        irw_emit_load_operand(cc, mod, fn, ctx, gmap, arg_tok, IR_TY_F64);
        wasm_buf_append_u8(b, strcmp(fname, "sqrt") == 0 ? WASM_OP_F64_SQRT : WASM_OP_F64_ABS);
        if (dst) { irw_emit_cast(b, IR_TY_F64, dst->ir_ty, 0); irw_emit_store_dst(fn, dst); }
        else wasm_buf_append_u8(b, WASM_OP_DROP);
        return 0;
    }
    if (strcmp(fname, "alloca") == 0 || strcmp(fname, "__builtin_alloca") == 0) {
        irw_emit_load_operand(cc, mod, fn, ctx, gmap, arg_tok, IR_TY_I32);
        wasm_buf_append_u8(b, WASM_OP_I32_CONST); wasm_buf_append_sleb128(b, 15);
        wasm_buf_append_u8(b, WASM_OP_I32_ADD);
        wasm_buf_append_u8(b, WASM_OP_I32_CONST); wasm_buf_append_sleb128(b, -16);
        wasm_buf_append_u8(b, WASM_OP_I32_AND);
        wasm_buf_append_u8(b, WASM_OP_LOCAL_TEE); wasm_buf_append_uleb128(b, (uint32_t)ctx->tmp_i32_a);
        wasm_buf_append_u8(b, WASM_OP_I32_CONST); wasm_buf_append_sleb128(b, 16);
        wasm_buf_append_u8(b, WASM_OP_I32_LT_S);
        wasm_buf_append_u8(b, WASM_OP_IF); wasm_buf_append_u8(b, WASM_TYPE_VOID);
            wasm_buf_append_u8(b, WASM_OP_I32_CONST); wasm_buf_append_sleb128(b, 16);
            wasm_buf_append_u8(b, WASM_OP_LOCAL_SET); wasm_buf_append_uleb128(b, (uint32_t)ctx->tmp_i32_a);
        wasm_buf_append_u8(b, WASM_OP_END);
        wasm_buf_append_u8(b, WASM_OP_GLOBAL_GET); wasm_buf_append_uleb128(b, 0);
        wasm_buf_append_u8(b, WASM_OP_LOCAL_GET); wasm_buf_append_uleb128(b, (uint32_t)ctx->tmp_i32_a);
        wasm_buf_append_u8(b, WASM_OP_I32_SUB);
        wasm_buf_append_u8(b, WASM_OP_LOCAL_TEE); wasm_buf_append_uleb128(b, (uint32_t)ctx->tmp_i32_b);
        wasm_buf_append_u8(b, WASM_OP_GLOBAL_SET); wasm_buf_append_uleb128(b, 0);
        wasm_buf_append_u8(b, WASM_OP_LOCAL_GET); wasm_buf_append_uleb128(b, (uint32_t)ctx->tmp_i32_b);
        if (dst) { irw_emit_cast(b, IR_TY_PTR, dst->ir_ty, 0); irw_emit_store_dst(fn, dst); }
        else wasm_buf_append_u8(b, WASM_OP_DROP);
        return 0;
    }

    int is_64 = (strcmp(fname + strlen(fname) - 2, "ll") == 0 ||
                 fname[strlen(fname) - 1] == 'l');
    ir_type_t in_ty = is_64 ? IR_TY_U64 : IR_TY_U32;
    (void)arg_ir;
    irw_emit_load_operand(cc, mod, fn, ctx, gmap, arg_tok, in_ty);
    if (strncmp(fname, "__builtin_clz", 13) == 0) {
        wasm_buf_append_u8(b, is_64 ? WASM_OP_I64_CLZ : WASM_OP_I32_CLZ);
        if (is_64) wasm_buf_append_u8(b, WASM_OP_I32_WRAP_I64);
    } else if (strncmp(fname, "__builtin_ctz", 13) == 0) {
        wasm_buf_append_u8(b, is_64 ? WASM_OP_I64_CTZ : WASM_OP_I32_CTZ);
        if (is_64) wasm_buf_append_u8(b, WASM_OP_I32_WRAP_I64);
    } else {
        wasm_buf_append_u8(b, is_64 ? WASM_OP_I64_POPCNT : WASM_OP_I32_POPCNT);
        if (is_64) wasm_buf_append_u8(b, WASM_OP_I32_WRAP_I64);
    }
    if (dst) { irw_emit_cast(b, IR_TY_I32, dst->ir_ty, 0); irw_emit_store_dst(fn, dst); }
    else wasm_buf_append_u8(b, WASM_OP_DROP);
    return 0;
}

/* ========================================================================= */
/* Instruction Lowering Inside a Basic Block                                 */
/* ========================================================================= */

static int irw_emit_instruction(Compiler *cc, Node *prog, WasmModule *mod,
                                WasmFunction *fn, IrwFuncCtx *ctx, IrwGlobalMap *gmap,
                                const ir_node_t *n, const ir_node_t **pending_args,
                                int *pending_count, char *last_val_tok) {
    WASMBuffer *b = &fn->body;
    IrwVReg *dst = n->dst[0] ? irw_vreg_find(ctx, n->dst) : NULL;

    switch (n->op) {
        case IR_ARG:
            if (*pending_count >= MAX_CALL_ARGS) {
                fprintf(stderr, "zcc: wasm backend: argument count exceeds MAX_CALL_ARGS (%d)\n", MAX_CALL_ARGS);
                return -1;
            }
            pending_args[(*pending_count)++] = n;
            return 0;

        case IR_CONST: {
            uint8_t vt = dst ? dst->vt : irw_valtype_from_ir(n->type);
            if (vt == WASM_TYPE_I64) {
                wasm_buf_append_u8(b, WASM_OP_I64_CONST);
                wasm_buf_append_sleb128_i64(b, (int64_t)n->imm);
            } else if (vt == WASM_TYPE_F32) {
                uint32_t u = (uint32_t)n->imm;
                float fv = 0.0f;
                if (n->type == IR_TY_F32) memcpy(&fv, &u, sizeof(fv));
                else fv = (float)n->imm;
                wasm_buf_append_u8(b, WASM_OP_F32_CONST);
                wasm_buf_append_f32(b, fv);
            } else if (vt == WASM_TYPE_F64) {
                uint64_t u = (uint64_t)n->imm;
                double dv = 0.0;
                if (n->type == IR_TY_F64) memcpy(&dv, &u, sizeof(dv));
                else dv = (double)n->imm;
                wasm_buf_append_u8(b, WASM_OP_F64_CONST);
                wasm_buf_append_f64(b, dv);
            } else {
                wasm_buf_append_u8(b, WASM_OP_I32_CONST);
                wasm_buf_append_sleb128(b, (int32_t)n->imm);
                irw_emit_narrow_i32(b, dst ? dst->ir_ty : n->type);
            }
            irw_emit_store_dst(fn, dst);
            break;
        }

        case IR_FCONST: {
            if (n->type == IR_TY_F32) {
                uint32_t u = (uint32_t)n->imm;
                float fv = 0.0f;
                memcpy(&fv, &u, sizeof(fv));
                wasm_buf_append_u8(b, WASM_OP_F32_CONST);
                wasm_buf_append_f32(b, fv);
                if (dst) irw_emit_cast(b, IR_TY_F32, dst->ir_ty, 0);
            } else {
                uint64_t u = (uint64_t)n->imm;
                double dv = 0.0;
                memcpy(&dv, &u, sizeof(dv));
                wasm_buf_append_u8(b, WASM_OP_F64_CONST);
                wasm_buf_append_f64(b, dv);
                if (dst) irw_emit_cast(b, IR_TY_F64, dst->ir_ty, 0);
            }
            irw_emit_store_dst(fn, dst);
            break;
        }

        case IR_CONST_STR: {
            const char *lbl = n->src1[0] ? n->src1 : n->label;
            uint32_t soff = irw_lookup_str_label(cc, gmap, lbl);
            wasm_buf_append_u8(b, WASM_OP_I32_CONST);
            wasm_buf_append_sleb128(b, (int32_t)soff);
            if (dst) irw_emit_cast(b, IR_TY_PTR, dst->ir_ty, 0);
            irw_emit_store_dst(fn, dst);
            break;
        }

        case IR_ALLOCA: {
            if (n->imm > 0x10000000L) return -1;
            long req = n->imm > 0 ? ((n->imm + 15L) & ~15L) : 16L;
            wasm_buf_append_u8(b, WASM_OP_GLOBAL_GET);
            wasm_buf_append_uleb128(b, 0);
            wasm_buf_append_u8(b, WASM_OP_I32_CONST);
            wasm_buf_append_sleb128(b, (int32_t)req);
            wasm_buf_append_u8(b, WASM_OP_I32_SUB);
            wasm_buf_append_u8(b, WASM_OP_LOCAL_TEE);
            wasm_buf_append_uleb128(b, (uint32_t)ctx->tmp_i32_a);
            wasm_buf_append_u8(b, WASM_OP_GLOBAL_SET);
            wasm_buf_append_uleb128(b, 0);
            wasm_buf_append_u8(b, WASM_OP_LOCAL_GET);
            wasm_buf_append_uleb128(b, (uint32_t)ctx->tmp_i32_a);
            if (dst) irw_emit_cast(b, IR_TY_PTR, dst->ir_ty, 0);
            irw_emit_store_dst(fn, dst);
            break;
        }

        case IR_ADDR: {
            const char *target = n->src1[0] ? n->src1 : n->label;
            irw_emit_addr_of(cc, mod, fn, ctx, gmap, target);
            if (dst) irw_emit_cast(b, IR_TY_PTR, dst->ir_ty, 0);
            irw_emit_store_dst(fn, dst);
            break;
        }

        case IR_LOAD: {
            const char *addr_tok = n->src1;
            int stack_off_dummy = 0;
            if (addr_tok[0] == '%' &&
                !irw_parse_stack_offset(addr_tok, &stack_off_dummy) &&
                !irw_global_find(gmap, addr_tok) &&
                irw_func_table_slot(mod, addr_tok + 1) >= 0) {
                int fslot = irw_func_table_slot(mod, addr_tok + 1);
                wasm_buf_append_u8(b, WASM_OP_I32_CONST);
                wasm_buf_append_sleb128(b, (int32_t)fslot);
                if (dst) irw_emit_cast(b, IR_TY_PTR, dst->ir_ty, 0);
                irw_emit_store_dst(fn, dst);
                break;
            }
            irw_emit_addr_of(cc, mod, fn, ctx, gmap, addr_tok);
            irw_emit_typed_load_op(b, n->type, 0);
            if (dst) irw_emit_cast(b, n->type, dst->ir_ty, 0);
            irw_emit_store_dst(fn, dst);
            break;
        }

        case IR_VLOAD: {
            irw_emit_addr_of(cc, mod, fn, ctx, gmap, n->src1);
            wasm_buf_append_u8(b, WASM_OP_I64_LOAD);
            irw_emit_memarg(b, 0, 0);
            if (dst) irw_emit_cast(b, IR_TY_U64, dst->ir_ty, 0);
            irw_emit_store_dst(fn, dst);
            break;
        }

        case IR_VEXTRACT: {
            IrwVReg *sv = irw_vreg_find(ctx, n->src1);
            if (sv && sv->vec_chunks > 0) {
                int lane = (int)n->imm;
                int chunk = lane >> 1;
                int sub = lane & 1;
                if (lane < 0 || chunk < 0 || chunk >= (int)sv->vec_chunks) return -1;
                wasm_buf_append_u8(b, WASM_OP_LOCAL_GET);
                wasm_buf_append_uleb128(b, sv->vec_locals[chunk]);
                wasm_buf_append_u8(b, WASM_OP_SIMD_PREFIX);
                wasm_buf_append_uleb128(b, WASM_SIMD_F64X2_EXTRACT_LANE);
                wasm_buf_append_u8(b, (uint8_t)sub);
                if (dst) {
                    irw_emit_cast(b, IR_TY_F64, dst->ir_ty, 0);
                    irw_emit_store_dst(fn, dst);
                } else {
                    wasm_buf_append_u8(b, WASM_OP_DROP);
                }
                break;
            }
            ir_type_t src_ir = irw_operand_ir_type(ctx, gmap, n->src1, IR_TY_U64);
            irw_emit_load_operand(cc, mod, fn, ctx, gmap, n->src1, IR_TY_U64);
            if (n->imm > 0) {
                wasm_buf_append_u8(b, WASM_OP_I64_CONST);
                wasm_buf_append_sleb128_i64(b, 32 * n->imm);
                wasm_buf_append_u8(b, WASM_OP_I64_SHR_U);
            }
            if (dst) {
                irw_emit_cast(b, IR_TY_U64, dst->ir_ty, 0);
                irw_emit_store_dst(fn, dst);
            } else {
                wasm_buf_append_u8(b, WASM_OP_DROP);
            }
            (void)src_ir;
            break;
        }

        case IR_VLOAD4:
        case IR_VLOAD8: {
            int chunks = (n->op == IR_VLOAD8 || (dst && dst->vec_chunks == 4)) ? 4 : 2;
            if (!dst || (int)dst->vec_chunks < chunks || !n->src1[0]) return -1;
            irw_emit_addr_of(cc, mod, fn, ctx, gmap, n->src1);
            wasm_buf_append_u8(b, WASM_OP_LOCAL_SET);
            wasm_buf_append_uleb128(b, (uint32_t)ctx->tmp_i32_a);
            for (int c = 0; c < chunks; c++) {
                wasm_buf_append_u8(b, WASM_OP_LOCAL_GET);
                wasm_buf_append_uleb128(b, (uint32_t)ctx->tmp_i32_a);
                wasm_buf_append_u8(b, WASM_OP_SIMD_PREFIX);
                wasm_buf_append_uleb128(b, WASM_SIMD_V128_LOAD);
                irw_emit_memarg(b, 3, (uint32_t)(c * 16));
                wasm_buf_append_u8(b, WASM_OP_LOCAL_SET);
                wasm_buf_append_uleb128(b, dst->vec_locals[c]);
            }
            break;
        }

        case IR_VSTORE4:
        case IR_VSTORE8: {
            int chunks = (n->op == IR_VSTORE8) ? 4 : 2;
            IrwVReg *sv = irw_vreg_find(ctx, n->src1);
            if (!sv || (int)sv->vec_chunks < chunks || !n->dst[0]) return -1;
            chunks = (int)sv->vec_chunks;
            irw_emit_addr_of(cc, mod, fn, ctx, gmap, n->dst);
            wasm_buf_append_u8(b, WASM_OP_LOCAL_SET);
            wasm_buf_append_uleb128(b, (uint32_t)ctx->tmp_i32_a);
            for (int c = 0; c < chunks; c++) {
                wasm_buf_append_u8(b, WASM_OP_LOCAL_GET);
                wasm_buf_append_uleb128(b, (uint32_t)ctx->tmp_i32_a);
                wasm_buf_append_u8(b, WASM_OP_LOCAL_GET);
                wasm_buf_append_uleb128(b, sv->vec_locals[c]);
                wasm_buf_append_u8(b, WASM_OP_SIMD_PREFIX);
                wasm_buf_append_uleb128(b, WASM_SIMD_V128_STORE);
                irw_emit_memarg(b, 3, (uint32_t)(c * 16));
            }
            if (n->src1[0]) { snprintf(last_val_tok, IR_NAME_MAX, "%s", n->src1); }
            return 0;
        }

        case IR_VFADD:
        case IR_VFSUB:
        case IR_VFMUL: {
            IrwVReg *v1 = irw_vreg_find(ctx, n->src1);
            IrwVReg *v2 = irw_vreg_find(ctx, n->src2);
            uint32_t sop = (n->op == IR_VFADD) ? WASM_SIMD_F64X2_ADD
                         : (n->op == IR_VFSUB) ? WASM_SIMD_F64X2_SUB : WASM_SIMD_F64X2_MUL;
            if (!dst || dst->vec_chunks == 0 || !v1 || !v2 ||
                v1->vec_chunks < dst->vec_chunks || v2->vec_chunks < dst->vec_chunks) return -1;
            for (int c = 0; c < (int)dst->vec_chunks; c++) {
                wasm_buf_append_u8(b, WASM_OP_LOCAL_GET);
                wasm_buf_append_uleb128(b, v1->vec_locals[c]);
                wasm_buf_append_u8(b, WASM_OP_LOCAL_GET);
                wasm_buf_append_uleb128(b, v2->vec_locals[c]);
                wasm_buf_append_u8(b, WASM_OP_SIMD_PREFIX);
                wasm_buf_append_uleb128(b, sop);
                wasm_buf_append_u8(b, WASM_OP_LOCAL_SET);
                wasm_buf_append_uleb128(b, dst->vec_locals[c]);
            }
            break;
        }

        case IR_VFMA: {
            IrwVReg *v1 = irw_vreg_find(ctx, n->src1);
            IrwVReg *v2 = irw_vreg_find(ctx, n->src2);
            IrwVReg *v3 = irw_vreg_find(ctx, n->label);
            if (!dst || dst->vec_chunks == 0 || !v1 || !v2 || !v3 ||
                v1->vec_chunks < dst->vec_chunks || v2->vec_chunks < dst->vec_chunks ||
                v3->vec_chunks < dst->vec_chunks) return -1;
            for (int c = 0; c < (int)dst->vec_chunks; c++) {
                wasm_buf_append_u8(b, WASM_OP_LOCAL_GET);
                wasm_buf_append_uleb128(b, v1->vec_locals[c]);
                wasm_buf_append_u8(b, WASM_OP_LOCAL_GET);
                wasm_buf_append_uleb128(b, v2->vec_locals[c]);
                wasm_buf_append_u8(b, WASM_OP_SIMD_PREFIX);
                wasm_buf_append_uleb128(b, WASM_SIMD_F64X2_MUL);
                wasm_buf_append_u8(b, WASM_OP_LOCAL_GET);
                wasm_buf_append_uleb128(b, v3->vec_locals[c]);
                wasm_buf_append_u8(b, WASM_OP_SIMD_PREFIX);
                wasm_buf_append_uleb128(b, WASM_SIMD_F64X2_ADD);
                wasm_buf_append_u8(b, WASM_OP_LOCAL_SET);
                wasm_buf_append_uleb128(b, dst->vec_locals[c]);
            }
            break;
        }

        case IR_STORE: {
            /* dst field is target address; src1 field is value (or src address if imm > 0 aggregate copy) */
            if (n->imm > 0) {
                irw_emit_addr_of(cc, mod, fn, ctx, gmap, n->dst);
                wasm_buf_append_u8(b, WASM_OP_LOCAL_SET);
                wasm_buf_append_uleb128(b, (uint32_t)ctx->tmp_i32_a);
                int src_null = (!n->src1[0] || strcmp(n->src1, "0") == 0);
                if (!src_null) {
                    irw_emit_addr_of(cc, mod, fn, ctx, gmap, n->src1);
                    wasm_buf_append_u8(b, WASM_OP_LOCAL_SET);
                    wasm_buf_append_uleb128(b, (uint32_t)ctx->tmp_i32_b);
                }
                irw_emit_memcpy(fn, ctx, src_null, (uint32_t)n->imm);
            } else {
                irw_emit_addr_of(cc, mod, fn, ctx, gmap, n->dst);
                irw_emit_load_operand(cc, mod, fn, ctx, gmap, n->src1, n->type);
                switch (n->type) {
                    case IR_TY_I8:
                    case IR_TY_U8:
                        wasm_buf_append_u8(b, WASM_OP_I32_STORE8);
                        irw_emit_memarg(b, 0, 0);
                        break;
                    case IR_TY_I16:
                    case IR_TY_U16:
                        wasm_buf_append_u8(b, WASM_OP_I32_STORE16);
                        irw_emit_memarg(b, 0, 0);
                        break;
                    case IR_TY_PTR:
                        /* 32-bit ILP32 WASM pointer slot */
                        wasm_buf_append_u8(b, WASM_OP_I32_STORE);
                        irw_emit_memarg(b, 0, 0);
                        break;
                    case IR_TY_I64:
                    case IR_TY_U64:
                        wasm_buf_append_u8(b, WASM_OP_I64_STORE);
                        irw_emit_memarg(b, 0, 0);
                        break;
                    case IR_TY_F32:
                        wasm_buf_append_u8(b, WASM_OP_F32_STORE);
                        irw_emit_memarg(b, 0, 0);
                        break;
                    case IR_TY_F64:
                        wasm_buf_append_u8(b, WASM_OP_F64_STORE);
                        irw_emit_memarg(b, 0, 0);
                        break;
                    case IR_TY_I32:
                    case IR_TY_U32:
                    default:
                        wasm_buf_append_u8(b, WASM_OP_I32_STORE);
                        irw_emit_memarg(b, 0, 0);
                        break;
                }
            }
            if (n->src1[0]) { snprintf(last_val_tok, IR_NAME_MAX, "%s", n->src1); }
            return 0;
        }

        case IR_COPY:
        case IR_CAST:
        case IR_ITOF:
        case IR_FTOI:
        case IR_FPEXT:
        case IR_FPTRUNC: {
            if (n->op == IR_COPY && dst && dst->vec_chunks > 0) {
                IrwVReg *sv = irw_vreg_find(ctx, n->src1);
                if (sv && sv->vec_chunks >= dst->vec_chunks) {
                    for (int c = 0; c < (int)dst->vec_chunks; c++) {
                        wasm_buf_append_u8(b, WASM_OP_LOCAL_GET);
                        wasm_buf_append_uleb128(b, sv->vec_locals[c]);
                        wasm_buf_append_u8(b, WASM_OP_LOCAL_SET);
                        wasm_buf_append_uleb128(b, dst->vec_locals[c]);
                    }
                    break;
                }
            }
            ir_type_t src_ir = irw_operand_ir_type(ctx, gmap, n->src1, n->type);
            if (n->op == IR_FPEXT && !irw_is_float_ir(src_ir)) src_ir = IR_TY_F32;
            if (n->op == IR_FPTRUNC && !irw_is_float_ir(src_ir)) src_ir = IR_TY_F64;
            ir_type_t target_ir = dst ? dst->ir_ty : n->type;
            irw_emit_load_operand(cc, mod, fn, ctx, gmap, n->src1, src_ir);
            irw_emit_cast(b, src_ir, target_ir, (n->op != IR_COPY));
            irw_emit_store_dst(fn, dst);
            break;
        }

        case IR_NEG: {
            ir_type_t op_ty = dst ? dst->ir_ty : n->type;
            uint8_t vt = irw_valtype_from_ir(op_ty);
            if (vt == WASM_TYPE_F32 || vt == WASM_TYPE_F64) {
                irw_emit_load_operand(cc, mod, fn, ctx, gmap, n->src1, op_ty);
                wasm_buf_append_u8(b, vt == WASM_TYPE_F32 ? WASM_OP_F32_NEG : WASM_OP_F64_NEG);
            } else {
                irw_emit_zero(b, vt);
                irw_emit_load_operand(cc, mod, fn, ctx, gmap, n->src1, op_ty);
                wasm_buf_append_u8(b, vt == WASM_TYPE_I64 ? WASM_OP_I64_SUB : WASM_OP_I32_SUB);
                irw_emit_narrow_i32(b, op_ty);
            }
            irw_emit_store_dst(fn, dst);
            break;
        }

        case IR_FNEG: {
            ir_type_t op_ty = (n->type == IR_TY_F32) ? IR_TY_F32 : IR_TY_F64;
            irw_emit_load_operand(cc, mod, fn, ctx, gmap, n->src1, op_ty);
            wasm_buf_append_u8(b, op_ty == IR_TY_F32 ? WASM_OP_F32_NEG : WASM_OP_F64_NEG);
            if (dst) irw_emit_cast(b, op_ty, dst->ir_ty, 0);
            irw_emit_store_dst(fn, dst);
            break;
        }

        case IR_NOT: {
            ir_type_t op_ty = dst ? dst->ir_ty : n->type;
            uint8_t vt = irw_valtype_from_ir(op_ty);
            irw_emit_load_operand(cc, mod, fn, ctx, gmap, n->src1, op_ty);
            if (vt == WASM_TYPE_I64) {
                wasm_buf_append_u8(b, WASM_OP_I64_CONST);
                wasm_buf_append_sleb128_i64(b, -1);
                wasm_buf_append_u8(b, WASM_OP_I64_XOR);
            } else {
                wasm_buf_append_u8(b, WASM_OP_I32_CONST);
                wasm_buf_append_sleb128(b, -1);
                wasm_buf_append_u8(b, WASM_OP_I32_XOR);
                irw_emit_narrow_i32(b, op_ty);
            }
            irw_emit_store_dst(fn, dst);
            break;
        }

        case IR_ADD:
        case IR_SUB:
        case IR_MUL:
        case IR_DIV:
        case IR_MOD:
        case IR_AND:
        case IR_OR:
        case IR_XOR:
        case IR_SHL:
        case IR_SHR: {
            ir_type_t op_ty = (n->type == IR_TY_VOID && dst) ? dst->ir_ty : n->type;
            uint8_t vt = irw_valtype_from_ir(op_ty);
            int uns = irw_is_unsigned_ir(op_ty);
            if (vt == WASM_TYPE_F32 || vt == WASM_TYPE_F64) {
                int f32 = (vt == WASM_TYPE_F32);
                irw_emit_load_operand(cc, mod, fn, ctx, gmap, n->src1, op_ty);
                irw_emit_load_operand(cc, mod, fn, ctx, gmap, n->src2, op_ty);
                if (n->op == IR_ADD) wasm_buf_append_u8(b, f32 ? WASM_OP_F32_ADD : WASM_OP_F64_ADD);
                else if (n->op == IR_SUB) wasm_buf_append_u8(b, f32 ? WASM_OP_F32_SUB : WASM_OP_F64_SUB);
                else if (n->op == IR_MUL) wasm_buf_append_u8(b, f32 ? WASM_OP_F32_MUL : WASM_OP_F64_MUL);
                else if (n->op == IR_DIV) wasm_buf_append_u8(b, f32 ? WASM_OP_F32_DIV : WASM_OP_F64_DIV);
                if (dst) irw_emit_cast(b, op_ty, dst->ir_ty, 0);
                irw_emit_store_dst(fn, dst);
                break;
            }
            irw_emit_load_operand(cc, mod, fn, ctx, gmap, n->src1, op_ty);
            if (n->op == IR_SHR || n->op == IR_DIV || n->op == IR_MOD) {
                if (vt == WASM_TYPE_I32) irw_emit_narrow_i32(b, op_ty);
            }
            irw_emit_load_operand(cc, mod, fn, ctx, gmap, n->src2, op_ty);
            if (n->op == IR_DIV || n->op == IR_MOD) {
                if (vt == WASM_TYPE_I32) irw_emit_narrow_i32(b, op_ty);
            }
            uint8_t wop = WASM_OP_NOP;
            int is64 = (vt == WASM_TYPE_I64);
            switch (n->op) {
                case IR_ADD: wop = is64 ? WASM_OP_I64_ADD : WASM_OP_I32_ADD; break;
                case IR_SUB: wop = is64 ? WASM_OP_I64_SUB : WASM_OP_I32_SUB; break;
                case IR_MUL: wop = is64 ? WASM_OP_I64_MUL : WASM_OP_I32_MUL; break;
                case IR_DIV: wop = is64 ? (uns ? WASM_OP_I64_DIV_U : WASM_OP_I64_DIV_S)
                                        : (uns ? WASM_OP_I32_DIV_U : WASM_OP_I32_DIV_S); break;
                case IR_MOD: wop = is64 ? (uns ? WASM_OP_I64_REM_U : WASM_OP_I64_REM_S)
                                        : (uns ? WASM_OP_I32_REM_U : WASM_OP_I32_REM_S); break;
                case IR_AND: wop = is64 ? WASM_OP_I64_AND : WASM_OP_I32_AND; break;
                case IR_OR:  wop = is64 ? WASM_OP_I64_OR  : WASM_OP_I32_OR;  break;
                case IR_XOR: wop = is64 ? WASM_OP_I64_XOR : WASM_OP_I32_XOR; break;
                case IR_SHL: wop = is64 ? WASM_OP_I64_SHL : WASM_OP_I32_SHL; break;
                case IR_SHR: wop = is64 ? (uns ? WASM_OP_I64_SHR_U : WASM_OP_I64_SHR_S)
                                        : (uns ? WASM_OP_I32_SHR_U : WASM_OP_I32_SHR_S); break;
                default: break;
            }
            wasm_buf_append_u8(b, wop);
            if (!is64) irw_emit_narrow_i32(b, op_ty);
            if (dst) irw_emit_cast(b, op_ty, dst->ir_ty, 0);
            irw_emit_store_dst(fn, dst);
            break;
        }

        case IR_FADD:
        case IR_FSUB:
        case IR_FMUL:
        case IR_FDIV: {
            ir_type_t fty = (n->type == IR_TY_F32) ? IR_TY_F32 : IR_TY_F64;
            int is32 = (fty == IR_TY_F32);
            irw_emit_load_operand(cc, mod, fn, ctx, gmap, n->src1, fty);
            irw_emit_load_operand(cc, mod, fn, ctx, gmap, n->src2, fty);
            uint8_t wop = WASM_OP_F64_ADD;
            if (n->op == IR_FADD) wop = is32 ? WASM_OP_F32_ADD : WASM_OP_F64_ADD;
            else if (n->op == IR_FSUB) wop = is32 ? WASM_OP_F32_SUB : WASM_OP_F64_SUB;
            else if (n->op == IR_FMUL) wop = is32 ? WASM_OP_F32_MUL : WASM_OP_F64_MUL;
            else if (n->op == IR_FDIV) wop = is32 ? WASM_OP_F32_DIV : WASM_OP_F64_DIV;
            wasm_buf_append_u8(b, wop);
            if (dst) irw_emit_cast(b, fty, dst->ir_ty, 0);
            irw_emit_store_dst(fn, dst);
            break;
        }

        case IR_FMA:
        case IR_FNMA: {
            ir_type_t fty = (n->type == IR_TY_F32) ? IR_TY_F32 : IR_TY_F64;
            int is32 = (fty == IR_TY_F32);
            if (n->op == IR_FMA) {
                irw_emit_load_operand(cc, mod, fn, ctx, gmap, n->src1, fty);
                irw_emit_load_operand(cc, mod, fn, ctx, gmap, n->src2, fty);
                wasm_buf_append_u8(b, is32 ? WASM_OP_F32_MUL : WASM_OP_F64_MUL);
                irw_emit_load_operand(cc, mod, fn, ctx, gmap, n->label, fty);
                wasm_buf_append_u8(b, is32 ? WASM_OP_F32_ADD : WASM_OP_F64_ADD);
            } else {
                irw_emit_load_operand(cc, mod, fn, ctx, gmap, n->label, fty);
                irw_emit_load_operand(cc, mod, fn, ctx, gmap, n->src1, fty);
                irw_emit_load_operand(cc, mod, fn, ctx, gmap, n->src2, fty);
                wasm_buf_append_u8(b, is32 ? WASM_OP_F32_MUL : WASM_OP_F64_MUL);
                wasm_buf_append_u8(b, is32 ? WASM_OP_F32_SUB : WASM_OP_F64_SUB);
            }
            if (dst) irw_emit_cast(b, fty, dst->ir_ty, 0);
            irw_emit_store_dst(fn, dst);
            break;
        }

        case IR_EQ:
        case IR_NE:
        case IR_LT:
        case IR_LE:
        case IR_GT:
        case IR_GE: {
            ir_type_t cmp_ty = n->type;
            if (cmp_ty == IR_TY_VOID) cmp_ty = irw_operand_ir_type(ctx, gmap, n->src1, IR_TY_I64);
            uint8_t cmp_vt = irw_valtype_from_ir(cmp_ty);
            if (cmp_vt == WASM_TYPE_F32 || cmp_vt == WASM_TYPE_F64) {
                int f32 = (cmp_vt == WASM_TYPE_F32);
                irw_emit_load_operand(cc, mod, fn, ctx, gmap, n->src1, cmp_ty);
                irw_emit_load_operand(cc, mod, fn, ctx, gmap, n->src2, cmp_ty);
                uint8_t wop = WASM_OP_F64_EQ;
                if (n->op == IR_EQ) wop = f32 ? WASM_OP_F32_EQ : WASM_OP_F64_EQ;
                else if (n->op == IR_NE) wop = f32 ? WASM_OP_F32_NE : WASM_OP_F64_NE;
                else if (n->op == IR_LT) wop = f32 ? WASM_OP_F32_LT : WASM_OP_F64_LT;
                else if (n->op == IR_LE) wop = f32 ? WASM_OP_F32_LE : WASM_OP_F64_LE;
                else if (n->op == IR_GT) wop = f32 ? WASM_OP_F32_GT : WASM_OP_F64_GT;
                else if (n->op == IR_GE) wop = f32 ? WASM_OP_F32_GE : WASM_OP_F64_GE;
                wasm_buf_append_u8(b, wop);
            } else {
                int is64 = (cmp_vt == WASM_TYPE_I64);
                int uns = irw_is_unsigned_ir(cmp_ty);
                irw_emit_load_operand(cc, mod, fn, ctx, gmap, n->src1, cmp_ty);
                irw_emit_load_operand(cc, mod, fn, ctx, gmap, n->src2, cmp_ty);
                uint8_t wop = WASM_OP_I32_EQ;
                if (n->op == IR_EQ) wop = is64 ? IRW_OP_I64_EQ : WASM_OP_I32_EQ;
                else if (n->op == IR_NE) wop = is64 ? WASM_OP_I64_NE : WASM_OP_I32_NE;
                else if (n->op == IR_LT) wop = is64 ? (uns ? WASM_OP_I64_LT_U : WASM_OP_I64_LT_S)
                                                    : (uns ? IRW_OP_I32_LT_U : IRW_OP_I32_LT_S);
                else if (n->op == IR_LE) wop = is64 ? (uns ? WASM_OP_I64_LE_U : WASM_OP_I64_LE_S)
                                                    : (uns ? IRW_OP_I32_LE_U : IRW_OP_I32_LE_S);
                else if (n->op == IR_GT) wop = is64 ? (uns ? WASM_OP_I64_GT_U : WASM_OP_I64_GT_S)
                                                    : (uns ? IRW_OP_I32_GT_U : IRW_OP_I32_GT_S);
                else if (n->op == IR_GE) wop = is64 ? (uns ? WASM_OP_I64_GE_U : WASM_OP_I64_GE_S)
                                                    : (uns ? IRW_OP_I32_GE_U : IRW_OP_I32_GE_S);
                wasm_buf_append_u8(b, wop);
            }
            if (dst) irw_emit_cast(b, IR_TY_I32, dst->ir_ty, 0);
            irw_emit_store_dst(fn, dst);
            break;
        }

        case IR_FCMP_OEQ: case IR_FCMP_ONE: case IR_FCMP_OLT: case IR_FCMP_OLE:
        case IR_FCMP_OGT: case IR_FCMP_OGE: case IR_FCMP_ORD: case IR_FCMP_UNO:
        case IR_FCMP_UEQ: case IR_FCMP_UNE: case IR_FCMP_ULT: case IR_FCMP_ULE:
        case IR_FCMP_UGT: case IR_FCMP_UGE:
            irw_emit_fcmp_op(cc, mod, fn, ctx, gmap, n);
            if (dst) irw_emit_cast(b, IR_TY_I32, dst->ir_ty, 0);
            irw_emit_store_dst(fn, dst);
            break;

        case IR_CALL: {
            int nargs = *pending_count;
            *pending_count = 0;

            if (n->label[0] && irw_is_builtin_intrinsic(n->label)) {
                if (irw_emit_builtin_intrinsic(cc, mod, fn, ctx, gmap, n->label, pending_args, nargs, last_val_tok, n->type, dst) < 0) {
                    return -1;
                }
                break;
            }

            int callee_idx = (n->label[0] && n->label[0] != '%')
                             ? wasm_module_find_func_idx(mod, n->label) : -1;

            if (callee_idx >= 0) {
                int tidx = -1;
                if (callee_idx < mod->num_imports) tidx = (int)mod->imports[callee_idx].type_idx;
                else if (callee_idx - mod->num_imports < mod->num_funcs) tidx = mod->funcs[callee_idx - mod->num_imports].type_idx;

                Node *callee_def = irw_find_func_def(prog, n->label);
                Symbol *callee_sym = !callee_def ? irw_find_scope_symbol(cc, n->label) : NULL;
                Type *callee_ft = callee_def ? callee_def->func_type
                                : (callee_sym && callee_sym->type && callee_sym->type->kind == TY_FUNC ? callee_sym->type : NULL);
                int is_var = (callee_ft && callee_ft->is_variadic) ? 1 : 0;
                int has_sret = (callee_ft && irw_is_aggregate(callee_ft->ret)) ? 1 : 0;
                int fixed_p = callee_ft ? callee_ft->num_params : (tidx >= 0 ? mod->types[tidx].num_params : nargs);
                if (is_var && tidx >= 0) {
                    int max_fixed = (int)mod->types[tidx].num_params - 1 - has_sret;
                    if (max_fixed < 0) max_fixed = 0;
                    if (fixed_p > max_fixed) fixed_p = max_fixed;
                }

                int emit_fixed = is_var ? fixed_p : (tidx >= 0 ? mod->types[tidx].num_params : nargs);
                for (int a = 0; a < emit_fixed; a++) {
                    ir_type_t want_ir = (a < nargs) ? pending_args[a]->type : IR_TY_I32;
                    if (tidx >= 0 && a < mod->types[tidx].num_params) {
                        uint8_t pvt = mod->types[tidx].params[a];
                        if (irw_valtype_from_ir(want_ir) != pvt) want_ir = irw_default_ir_from_vt(pvt);
                    }
                    if (a < nargs) {
                        irw_emit_load_operand(cc, mod, fn, ctx, gmap, pending_args[a]->src1, want_ir);
                    } else {
                        irw_emit_zero(b, (tidx >= 0 && a < mod->types[tidx].num_params) ? mod->types[tidx].params[a] : WASM_TYPE_I32);
                    }
                }

                int va_sp_loc = -1;
                int va_alloc = 0;
                if (is_var) {
                    int n_extra = (nargs > fixed_p) ? (nargs - fixed_p) : 0;
                    if (n_extra < 0 || n_extra > MAX_CALL_ARGS) return -1;
                    va_alloc = n_extra > 0 ? ((n_extra * 8 + 15) & ~15) : 0;
                    if (va_alloc > 0x100000) return -1;
                    if (va_alloc > 0) {
                        va_sp_loc = irw_alloc_scratch_local(fn, WASM_TYPE_I32);
                        if (va_sp_loc < 0) return -1;
                        wasm_buf_append_u8(b, WASM_OP_GLOBAL_GET); wasm_buf_append_uleb128(b, 0);
                        wasm_buf_append_u8(b, WASM_OP_I32_CONST); wasm_buf_append_sleb128(b, va_alloc);
                        wasm_buf_append_u8(b, WASM_OP_I32_SUB);
                        wasm_buf_append_u8(b, WASM_OP_LOCAL_TEE); wasm_buf_append_uleb128(b, (uint32_t)va_sp_loc);
                        wasm_buf_append_u8(b, WASM_OP_GLOBAL_SET); wasm_buf_append_uleb128(b, 0);
                        for (int va = 0; va < n_extra; va++) {
                            const ir_node_t *an = pending_args[fixed_p + va];
                            wasm_buf_append_u8(b, WASM_OP_LOCAL_GET); wasm_buf_append_uleb128(b, (uint32_t)va_sp_loc);
                            ir_type_t vt_ir = (an->type == IR_TY_F32) ? IR_TY_F64 : an->type;
                            if (irw_valtype_from_ir(vt_ir) == WASM_TYPE_I32 && vt_ir != IR_TY_PTR) {
                                irw_emit_load_operand(cc, mod, fn, ctx, gmap, an->src1, vt_ir);
                                if (vt_ir != IR_TY_I32 && vt_ir != IR_TY_U32) {
                                    irw_emit_cast(b, vt_ir, IR_TY_I32, 0);
                                }
                                wasm_buf_append_u8(b, WASM_OP_I32_STORE);
                                irw_emit_memarg(b, 0, (uint32_t)(va * 8));
                            } else if (vt_ir == IR_TY_PTR) {
                                irw_emit_load_operand(cc, mod, fn, ctx, gmap, an->src1, IR_TY_PTR);
                                wasm_buf_append_u8(b, WASM_OP_I32_STORE);
                                irw_emit_memarg(b, 0, (uint32_t)(va * 8));
                            } else if (vt_ir == IR_TY_F64) {
                                irw_emit_load_operand(cc, mod, fn, ctx, gmap, an->src1, IR_TY_F64);
                                wasm_buf_append_u8(b, WASM_OP_F64_STORE);
                                irw_emit_memarg(b, 0, (uint32_t)(va * 8));
                            } else {
                                irw_emit_load_operand(cc, mod, fn, ctx, gmap, an->src1, IR_TY_I64);
                                wasm_buf_append_u8(b, WASM_OP_I64_STORE);
                                irw_emit_memarg(b, 0, (uint32_t)(va * 8));
                            }
                        }
                        wasm_buf_append_u8(b, WASM_OP_LOCAL_GET); wasm_buf_append_uleb128(b, (uint32_t)va_sp_loc);
                    } else {
                        wasm_buf_append_u8(b, WASM_OP_I32_CONST);
                        wasm_buf_append_sleb128(b, 0);
                    }
                }

                wasm_buf_append_u8(b, WASM_OP_CALL);
                wasm_buf_append_uleb128(b, (uint32_t)callee_idx);

                if (va_alloc > 0 && va_sp_loc >= 0) {
                    wasm_buf_append_u8(b, WASM_OP_LOCAL_GET); wasm_buf_append_uleb128(b, (uint32_t)va_sp_loc);
                    wasm_buf_append_u8(b, WASM_OP_I32_CONST); wasm_buf_append_sleb128(b, va_alloc);
                    wasm_buf_append_u8(b, WASM_OP_I32_ADD);
                    wasm_buf_append_u8(b, WASM_OP_GLOBAL_SET); wasm_buf_append_uleb128(b, 0);
                }

                if (tidx >= 0 && mod->types[tidx].num_results > 0) {
                    ir_type_t r_ir = irw_default_ir_from_vt(mod->types[tidx].results[0]);
                    if (dst && n->type != IR_TY_VOID) {
                        irw_emit_cast(b, r_ir, dst->ir_ty, 0);
                        irw_emit_store_dst(fn, dst);
                    } else {
                        wasm_buf_append_u8(b, WASM_OP_DROP);
                    }
                }
            } else {
                /* Indirect function pointer call */
                uint8_t ptypes[MAX_CALL_ARGS];
                for (int a = 0; a < nargs && a < MAX_CALL_ARGS; a++) {
                    ptypes[a] = irw_valtype_from_ir(pending_args[a]->type);
                    if (ptypes[a] == WASM_TYPE_VOID) ptypes[a] = WASM_TYPE_I32;
                    irw_emit_load_operand(cc, mod, fn, ctx, gmap, pending_args[a]->src1, pending_args[a]->type);
                }
                irw_emit_load_operand(cc, mod, fn, ctx, gmap, n->label, IR_TY_PTR);
                uint8_t rtypes[1];
                int nres = 0;
                if (n->type != IR_TY_VOID) {
                    rtypes[0] = irw_valtype_from_ir(n->type);
                    nres = 1;
                }
                int call_tidx = wasm_module_add_type(mod, ptypes, nargs < MAX_CALL_ARGS ? nargs : MAX_CALL_ARGS, rtypes, nres);
                if (call_tidx < 0) return -1;
                wasm_buf_append_u8(b, WASM_OP_CALL_INDIRECT);
                wasm_buf_append_uleb128(b, (uint32_t)call_tidx);
                wasm_buf_append_uleb128(b, 0);
                if (nres > 0) {
                    if (dst) {
                        irw_emit_cast(b, irw_default_ir_from_vt(rtypes[0]), dst->ir_ty, 0);
                        irw_emit_store_dst(fn, dst);
                    } else {
                        wasm_buf_append_u8(b, WASM_OP_DROP);
                    }
                }
            }
            break;
        }

        case IR_ASM:
            wasm_buf_append_u8(b, WASM_OP_NOP);
            return 0;

        default:
            wasm_buf_append_u8(b, WASM_OP_NOP);
            return 0;
    }

    if (n->dst[0]) { snprintf(last_val_tok, IR_NAME_MAX, "%s", n->dst); }
    return 0;
}

/* ========================================================================= */
/* Per-Function Lowering Driver                                              */
/* ========================================================================= */

static int irw_lower_function(Compiler *cc, Node *prog, WasmModule *mod,
                              WasmFunction *fn, const ir_func_t *ir_fn,
                              IrwGlobalMap *gmap) {
    IrwFuncCtx ctx;
    memset(&ctx, 0, sizeof(IrwFuncCtx));
    ctx.fp_local_idx = -1;
    ctx.saved_sp_idx = -1;
    ctx.va_ptr_local_idx = -1;
    ctx.pc_local_idx = -1;
    ctx.ret_local_idx = -1;

    Node *fn_def = irw_find_func_def(prog, ir_fn->name);
    int tidx = fn->type_idx;
    uint8_t ret_vt = (tidx >= 0 && mod->types[tidx].num_results > 0)
                     ? mod->types[tidx].results[0] : WASM_TYPE_VOID;

    int min_stack_off = 0;
    int uses_stack = (ir_fn->num_params > 0 || ir_fn->stack_size > 0);

    for (const ir_node_t *n = ir_fn->head; n; n = n->next) {
        if (n->op == IR_NOP || (n->flags & IRF_DEAD)) continue;
        if (n->op == IR_ALLOCA) ctx.has_alloca = 1;

        int off = 0;
        if (irw_parse_stack_offset(n->src1, &off)) {
            uses_stack = 1;
            if (off < min_stack_off) min_stack_off = off;
        }
        if (irw_parse_stack_offset(n->src2, &off)) {
            uses_stack = 1;
            if (off < min_stack_off) min_stack_off = off;
        }
        if (n->op == IR_STORE && irw_parse_stack_offset(n->dst, &off)) {
            uses_stack = 1;
            if (off < min_stack_off) min_stack_off = off;
        }

        if (n->dst[0] && n->op != IR_STORE && irw_is_vreg_token(gmap, n->dst)) {
            ir_type_t dty = irw_dst_value_type(n);
            if (!irw_vreg_ensure(&ctx, fn, n->dst, dty)) goto fail;
        }
        if (n->src1[0] && irw_is_vreg_token(gmap, n->src1) && !irw_vreg_find(&ctx, n->src1)) {
            if (!irw_vreg_ensure(&ctx, fn, n->src1, n->type == IR_TY_VOID ? IR_TY_I64 : n->type)) goto fail;
        }
        if (n->src2[0] && irw_is_vreg_token(gmap, n->src2) && !irw_vreg_find(&ctx, n->src2)) {
            if (!irw_vreg_ensure(&ctx, fn, n->src2, n->type == IR_TY_VOID ? IR_TY_I64 : n->type)) goto fail;
        }
        if ((n->op == IR_FMA || n->op == IR_FNMA || n->op == IR_VFMA) && n->label[0] &&
            irw_is_vreg_token(gmap, n->label) && !irw_vreg_find(&ctx, n->label)) {
            if (!irw_vreg_ensure(&ctx, fn, n->label, n->type)) goto fail;
        }
    }

    int raw_span = ir_fn->stack_size > -min_stack_off ? ir_fn->stack_size : -min_stack_off;
    for (int p = 0; p < ir_fn->num_params; p++) {
        int poff = -8 * (p + 1);
        if (fn_def && fn_def->func_params && p < fn_def->num_params &&
            fn_def->func_params->syms[p] && fn_def->func_params->syms[p]->stack_offset != 0) {
            poff = fn_def->func_params->syms[p]->stack_offset;
        }
        if (-poff > raw_span) raw_span = -poff;
    }

    if (uses_stack || ctx.has_alloca) {
        if (raw_span < 16) raw_span = 16;
        ctx.neg_span = raw_span;
        ctx.frame_size = (raw_span + 15) & ~15;
        ctx.fp_local_idx = irw_alloc_scratch_local(fn, WASM_TYPE_I32);
        ctx.saved_sp_idx = irw_alloc_scratch_local(fn, WASM_TYPE_I32);
        if (ctx.fp_local_idx < 0 || ctx.saved_sp_idx < 0) goto fail;
    }

    ctx.pc_local_idx = irw_alloc_scratch_local(fn, WASM_TYPE_I32);
    ctx.tmp_i32_a    = irw_alloc_scratch_local(fn, WASM_TYPE_I32);
    ctx.tmp_i32_b    = irw_alloc_scratch_local(fn, WASM_TYPE_I32);
    ctx.tmp_i64_a    = irw_alloc_scratch_local(fn, WASM_TYPE_I64);
    ctx.tmp_f32_a    = irw_alloc_scratch_local(fn, WASM_TYPE_F32);
    ctx.tmp_f64_a    = irw_alloc_scratch_local(fn, WASM_TYPE_F64);
    if (ctx.pc_local_idx < 0 || ctx.tmp_f64_a < 0) goto fail;
    if (ret_vt != WASM_TYPE_VOID) {
        ctx.ret_local_idx = irw_alloc_scratch_local(fn, ret_vt);
        if (ctx.ret_local_idx < 0) goto fail;
    }

    IrwCfg cfg;
    if (irw_build_cfg(ir_fn, &cfg) < 0) goto fail;

    Symbol *fn_sym = !fn_def ? irw_find_scope_symbol(cc, ir_fn->name) : NULL;
    Type *fn_ft = (fn_def && fn_def->func_type) ? fn_def->func_type
                  : (fn_sym && fn_sym->type && fn_sym->type->kind == TY_FUNC ? fn_sym->type : NULL);
    if (fn_ft && fn_ft->is_variadic && fn->num_params > 0) {
        int vidx = (fn_ft->num_params >= 0 && fn_ft->num_params < (int)fn->num_params)
                   ? fn_ft->num_params : (int)(fn->num_params - 1U);
        if (vidx < 0 || vidx >= (int)fn->num_params) goto fail;
        ctx.va_ptr_local_idx = vidx;
    }

    WASMBuffer *b = &fn->body;

    /* Function Prologue: establish linear frame and spill parameters to %stack_* slots */
    if (ctx.frame_size > 0) {
        wasm_buf_append_u8(b, WASM_OP_GLOBAL_GET); wasm_buf_append_uleb128(b, 0);
        wasm_buf_append_u8(b, WASM_OP_LOCAL_TEE);  wasm_buf_append_uleb128(b, (uint32_t)ctx.saved_sp_idx);
        wasm_buf_append_u8(b, WASM_OP_I32_CONST);  wasm_buf_append_sleb128(b, ctx.frame_size);
        wasm_buf_append_u8(b, WASM_OP_I32_SUB);
        wasm_buf_append_u8(b, WASM_OP_LOCAL_TEE);  wasm_buf_append_uleb128(b, (uint32_t)ctx.fp_local_idx);
        wasm_buf_append_u8(b, WASM_OP_GLOBAL_SET); wasm_buf_append_uleb128(b, 0);

        int nparams = (int)fn->num_params;
        if (fn_ft && fn_ft->is_variadic && nparams > 0) nparams--;
        if (fn_ft && irw_is_aggregate(fn_ft->ret) && nparams > 0) nparams--;

        for (int p = 0; p < nparams; p++) {
            int poff = -8 * (p + 1);
            Type *ptype = NULL;
            if (fn_def && fn_def->func_params && p < fn_def->num_params) {
                if (fn_def->func_params->syms[p] && fn_def->func_params->syms[p]->stack_offset != 0) {
                    poff = fn_def->func_params->syms[p]->stack_offset;
                }
                ptype = fn_def->func_params->types[p];
            }
            uint8_t pvt = (tidx >= 0 && p < mod->types[tidx].num_params)
                          ? mod->types[tidx].params[p] : irw_valtype_from_ctype(ptype);
            irw_emit_stack_addr(fn, &ctx, poff);
            wasm_buf_append_u8(b, WASM_OP_LOCAL_GET);
            wasm_buf_append_uleb128(b, (uint32_t)p);
            if (pvt == WASM_TYPE_F32) {
                wasm_buf_append_u8(b, WASM_OP_F32_STORE);
                irw_emit_memarg(b, 0, 0);
            } else if (pvt == WASM_TYPE_F64) {
                wasm_buf_append_u8(b, WASM_OP_F64_STORE);
                irw_emit_memarg(b, 0, 0);
            } else if (pvt == WASM_TYPE_I64) {
                wasm_buf_append_u8(b, WASM_OP_I64_STORE);
                irw_emit_memarg(b, 0, 0);
            } else {
                wasm_buf_append_u8(b, WASM_OP_I32_STORE);
                irw_emit_memarg(b, 0, 0);
            }
        }
    }

    int nblk = cfg.count;
    wasm_buf_append_u8(b, WASM_OP_I32_CONST); wasm_buf_append_sleb128(b, 0);
    wasm_buf_append_u8(b, WASM_OP_LOCAL_SET); wasm_buf_append_uleb128(b, (uint32_t)ctx.pc_local_idx);

    wasm_buf_append_u8(b, WASM_OP_BLOCK); wasm_buf_append_u8(b, WASM_TYPE_VOID); /* $exit */
    wasm_buf_append_u8(b, WASM_OP_LOOP);  wasm_buf_append_u8(b, WASM_TYPE_VOID); /* $dispatch */

    for (int bi = 0; bi < nblk; bi++) {
        wasm_buf_append_u8(b, WASM_OP_BLOCK); wasm_buf_append_u8(b, WASM_TYPE_VOID);
    }
    wasm_buf_append_u8(b, WASM_OP_BLOCK); wasm_buf_append_u8(b, WASM_TYPE_VOID); /* $bad_pc */
    wasm_buf_append_u8(b, WASM_OP_LOCAL_GET); wasm_buf_append_uleb128(b, (uint32_t)ctx.pc_local_idx);
    wasm_buf_append_u8(b, WASM_OP_BR_TABLE);
    wasm_buf_append_uleb128(b, (uint32_t)nblk);
    for (int bi = 0; bi <= nblk; bi++) {
        wasm_buf_append_uleb128(b, (uint32_t)bi);
    }

    for (int bi = 0; bi < nblk; bi++) {
        wasm_buf_append_u8(b, WASM_OP_END); /* closes previous block -> enters block bi */
        IrwBlock *blk = &cfg.blocks[bi];
        uint32_t depth_dispatch = (uint32_t)(nblk - bi);
        uint32_t depth_exit = (uint32_t)(nblk - bi + 1);

        const ir_node_t *pending_args[MAX_CALL_ARGS];
        int pending_count = 0;
        char last_val_tok[IR_NAME_MAX] = {0};

        for (int ii = 0; ii < blk->num_insns; ii++) {
            if (irw_emit_instruction(cc, prog, mod, fn, &ctx, gmap, blk->insns[ii],
                                     pending_args, &pending_count, last_val_tok) < 0) {
                irw_cfg_free(&cfg);
                goto fail;
            }
        }

        switch (blk->term) {
            case IRW_TERM_BR:
                if (blk->target >= 0) {
                    wasm_buf_append_u8(b, WASM_OP_I32_CONST); wasm_buf_append_sleb128(b, blk->target);
                    wasm_buf_append_u8(b, WASM_OP_LOCAL_SET); wasm_buf_append_uleb128(b, (uint32_t)ctx.pc_local_idx);
                    wasm_buf_append_u8(b, WASM_OP_BR); wasm_buf_append_uleb128(b, depth_dispatch);
                } else {
                    wasm_buf_append_u8(b, WASM_OP_BR); wasm_buf_append_uleb128(b, depth_exit);
                }
                break;

            case IRW_TERM_BR_IF: {
                const ir_node_t *tn = blk->term_node;
                ir_type_t cty = irw_operand_ir_type(&ctx, gmap, tn->src1, IR_TY_I64);
                irw_emit_load_operand(cc, mod, fn, &ctx, gmap, tn->src1, cty);
                irw_emit_to_bool_i32(b, cty);
                /* ZCC IR_BR_IF branches to tn->label when src1 == 0 */
                wasm_buf_append_u8(b, WASM_OP_I32_EQZ);
                wasm_buf_append_u8(b, WASM_OP_IF); wasm_buf_append_u8(b, WASM_TYPE_VOID);
                    if (blk->target >= 0) {
                        wasm_buf_append_u8(b, WASM_OP_I32_CONST); wasm_buf_append_sleb128(b, blk->target);
                        wasm_buf_append_u8(b, WASM_OP_LOCAL_SET); wasm_buf_append_uleb128(b, (uint32_t)ctx.pc_local_idx);
                        wasm_buf_append_u8(b, WASM_OP_BR); wasm_buf_append_uleb128(b, depth_dispatch + 1U);
                    } else {
                        wasm_buf_append_u8(b, WASM_OP_BR); wasm_buf_append_uleb128(b, depth_exit + 1U);
                    }
                wasm_buf_append_u8(b, WASM_OP_END);
                if (blk->fall_target >= 0) {
                    wasm_buf_append_u8(b, WASM_OP_I32_CONST); wasm_buf_append_sleb128(b, blk->fall_target);
                    wasm_buf_append_u8(b, WASM_OP_LOCAL_SET); wasm_buf_append_uleb128(b, (uint32_t)ctx.pc_local_idx);
                    wasm_buf_append_u8(b, WASM_OP_BR); wasm_buf_append_uleb128(b, depth_dispatch);
                } else {
                    wasm_buf_append_u8(b, WASM_OP_BR); wasm_buf_append_uleb128(b, depth_exit);
                }
                break;
            }

            case IRW_TERM_RET: {
                const ir_node_t *rn = blk->term_node;
                if (ctx.ret_local_idx >= 0) {
                    ir_type_t r_want = irw_default_ir_from_vt(ret_vt);
                    if (rn->type != IR_TY_VOID && irw_valtype_from_ir(rn->type) == ret_vt) r_want = rn->type;
                    if ((rn->flags & IRF_RET_IMM) || (!rn->src1[0] && rn->type != IR_TY_VOID)) {
                        if (ret_vt == WASM_TYPE_I64) {
                            wasm_buf_append_u8(b, WASM_OP_I64_CONST);
                            wasm_buf_append_sleb128_i64(b, (int64_t)rn->imm);
                        } else if (ret_vt == WASM_TYPE_F32) {
                            uint32_t u = (uint32_t)rn->imm;
                            float fv = 0.0f; memcpy(&fv, &u, sizeof(fv));
                            wasm_buf_append_u8(b, WASM_OP_F32_CONST);
                            wasm_buf_append_f32(b, fv);
                        } else if (ret_vt == WASM_TYPE_F64) {
                            uint64_t u = (uint64_t)rn->imm;
                            double dv = 0.0; memcpy(&dv, &u, sizeof(dv));
                            wasm_buf_append_u8(b, WASM_OP_F64_CONST);
                            wasm_buf_append_f64(b, dv);
                        } else {
                            wasm_buf_append_u8(b, WASM_OP_I32_CONST);
                            wasm_buf_append_sleb128(b, (int32_t)rn->imm);
                        }
                    } else if (rn->src1[0]) {
                        irw_emit_load_operand(cc, mod, fn, &ctx, gmap, rn->src1, r_want);
                    } else {
                        irw_emit_zero(b, ret_vt);
                    }
                    wasm_buf_append_u8(b, WASM_OP_LOCAL_SET);
                    wasm_buf_append_uleb128(b, (uint32_t)ctx.ret_local_idx);
                }
                wasm_buf_append_u8(b, WASM_OP_BR);
                wasm_buf_append_uleb128(b, depth_exit);
                break;
            }

            case IRW_TERM_FALL:
                if (blk->fall_target >= 0) {
                    wasm_buf_append_u8(b, WASM_OP_I32_CONST); wasm_buf_append_sleb128(b, blk->fall_target);
                    wasm_buf_append_u8(b, WASM_OP_LOCAL_SET); wasm_buf_append_uleb128(b, (uint32_t)ctx.pc_local_idx);
                    wasm_buf_append_u8(b, WASM_OP_BR); wasm_buf_append_uleb128(b, depth_dispatch);
                } else {
                    wasm_buf_append_u8(b, WASM_OP_BR); wasm_buf_append_uleb128(b, depth_exit);
                }
                break;

            case IRW_TERM_EXIT:
            default:
                wasm_buf_append_u8(b, WASM_OP_BR); wasm_buf_append_uleb128(b, depth_exit);
                break;
        }
    }

    wasm_buf_append_u8(b, WASM_OP_END); /* closes $b_{N-1} */
    wasm_buf_append_u8(b, WASM_OP_BR); wasm_buf_append_uleb128(b, 1); /* break $exit on out-of-range $pc */
    wasm_buf_append_u8(b, WASM_OP_END); /* end loop $dispatch */
    wasm_buf_append_u8(b, WASM_OP_END); /* end block $exit */

    if (ctx.frame_size > 0 && ctx.saved_sp_idx >= 0) {
        wasm_buf_append_u8(b, WASM_OP_LOCAL_GET); wasm_buf_append_uleb128(b, (uint32_t)ctx.saved_sp_idx);
        wasm_buf_append_u8(b, WASM_OP_GLOBAL_SET); wasm_buf_append_uleb128(b, 0);
    }
    if (ctx.ret_local_idx >= 0) {
        wasm_buf_append_u8(b, WASM_OP_LOCAL_GET); wasm_buf_append_uleb128(b, (uint32_t)ctx.ret_local_idx);
    }
    wasm_buf_append_u8(b, WASM_OP_END);

    irw_cfg_free(&cfg);
    free(ctx.regs);
    return 0;

fail:
    free(ctx.regs);
    return -1;
}

/* ========================================================================= */
/* Public Module Entry Point                                                 */
/* ========================================================================= */

/**
 * Lowers an optimized ZCC SSA/3-address `ir_module_t` alongside AST string/global/
 * signature metadata (`Compiler *cc`, `Node *prog`) into a valid `.wasm` binary.
 */
int ir_module_lower_wasm(Compiler *cc, Node *prog, const ir_module_t *ir_mod, const char *output_file) {
    if (!ir_mod || !output_file) return -1;

    WasmModule mod;
    wasm_module_init(&mod);

    IrwGlobalMap gmap;
    memset(&gmap, 0, sizeof(gmap));

    uint32_t static_off = 1024U;

    /* 0. Coalesced String Literals in Linear Memory starting at 1024 */
    if (cc && cc->num_strings > 0) {
        int nstr = cc->num_strings < MAX_STRINGS ? cc->num_strings : MAX_STRINGS;
        gmap.str_offsets = (uint32_t *)calloc((size_t)nstr, sizeof(uint32_t));
        if (!gmap.str_offsets) goto fail_cleanup;
        gmap.num_str_offsets = nstr;

        WASMBuffer str_blob;
        wasm_buf_init(&str_blob);
        for (int s = 0; s < nstr; s++) {
            if (cc->strings[s].data) {
                int slen = cc->strings[s].len;
                if (slen < 0) slen = (int)strlen(cc->strings[s].data);
                while (str_blob.size & 3U) wasm_buf_append_u8(&str_blob, 0);
                gmap.str_offsets[s] = 1024U + (uint32_t)str_blob.size;
                if (slen > 0) wasm_buf_append_bytes(&str_blob, (const uint8_t *)cc->strings[s].data, (size_t)slen);
                wasm_buf_append_u8(&str_blob, 0);
            }
        }
        if (str_blob.size > 0) {
            int rc = wasm_module_add_data_segment(&mod, 1024U, str_blob.data, str_blob.size);
            static_off = 1024U + (uint32_t)str_blob.size;
            if (rc < 0) { wasm_buf_free(&str_blob); goto fail_cleanup; }
        }
        wasm_buf_free(&str_blob);
    }

    /* 1. Register Global Variables */
    if (cc) {
        for (int g = 0; g < cc->num_globals; g++) {
            Node *gvar = cc->globals[g];
            if (!gvar || gvar->kind != ND_GLOBAL_VAR) continue;
            if (irw_register_global(&gmap, &static_off, gvar) < 0) goto fail_cleanup;
        }
    }
    for (Node *curr = prog; curr; curr = curr->next) {
        if (curr->kind == ND_GLOBAL_VAR || (curr->kind == ND_VAR && curr->sym && curr->sym->is_global)) {
            if (irw_register_global(&gmap, &static_off, curr) < 0) goto fail_cleanup;
        }
    }

    if (wasm_module_configure_layout(&mod, static_off, zcc_wasm_max_pages) < 0) goto fail_cleanup;

    /* 2. Scan IR functions for WASI, Allocator & Main needs */
    int has_user_puts = 0, has_user_putchar = 0, has_user_write = 0, has_user_read = 0, has_user_exit = 0, has_user_start = 0;
    int needs_puts = 0, needs_putchar = 0, needs_write = 0, needs_read = 0, needs_exit = 0;
    int has_malloc = 0, has_free = 0, has_calloc = 0, has_realloc = 0, has_heap_used = 0, has_heap_cap = 0;
    int needs_malloc = 0, needs_free = 0, needs_calloc = 0, needs_realloc = 0, needs_heap_used = 0, needs_heap_cap = 0;
    int has_main = 0;

    for (int fi = 0; fi < ir_mod->func_count; fi++) {
        const ir_func_t *fn = ir_mod->funcs[fi];
        if (!fn) continue;
        if (strcmp(fn->name, "puts") == 0) has_user_puts = 1;
        if (strcmp(fn->name, "putchar") == 0) has_user_putchar = 1;
        if (strcmp(fn->name, "write") == 0) has_user_write = 1;
        if (strcmp(fn->name, "read") == 0) has_user_read = 1;
        if (strcmp(fn->name, "exit") == 0) has_user_exit = 1;
        if (strcmp(fn->name, "_start") == 0) has_user_start = 1;
        if (strcmp(fn->name, "malloc") == 0) has_malloc = 1;
        if (strcmp(fn->name, "free") == 0) has_free = 1;
        if (strcmp(fn->name, "calloc") == 0) has_calloc = 1;
        if (strcmp(fn->name, "realloc") == 0) has_realloc = 1;
        if (strcmp(fn->name, "zcc_heap_used") == 0) has_heap_used = 1;
        if (strcmp(fn->name, "zcc_heap_capacity") == 0) has_heap_cap = 1;
        if (strcmp(fn->name, "main") == 0) has_main = 1;
    }

    for (int fi = 0; fi < ir_mod->func_count; fi++) {
        const ir_func_t *fn = ir_mod->funcs[fi];
        if (!fn) continue;
        for (const ir_node_t *n = fn->head; n; n = n->next) {
            if (n->op != IR_CALL || (n->flags & IRF_DEAD)) continue;
            if (!n->label[0] || n->label[0] == '%') continue;
            if (!has_user_puts && strcmp(n->label, "puts") == 0) needs_puts = 1;
            if (!has_user_putchar && strcmp(n->label, "putchar") == 0) needs_putchar = 1;
            if (!has_user_write && strcmp(n->label, "write") == 0) needs_write = 1;
            if (!has_user_read && strcmp(n->label, "read") == 0) needs_read = 1;
            if (!has_user_exit && strcmp(n->label, "exit") == 0) needs_exit = 1;
            if (!has_malloc && strcmp(n->label, "malloc") == 0) needs_malloc = 1;
            if (!has_free && strcmp(n->label, "free") == 0) needs_free = 1;
            if (!has_calloc && strcmp(n->label, "calloc") == 0) needs_calloc = 1;
            if (!has_realloc && strcmp(n->label, "realloc") == 0) needs_realloc = 1;
            if (!has_heap_used && strcmp(n->label, "zcc_heap_used") == 0) needs_heap_used = 1;
            if (!has_heap_cap && strcmp(n->label, "zcc_heap_capacity") == 0) needs_heap_cap = 1;
        }
    }

    int has_wasi_calls = (needs_puts || needs_putchar || needs_write || needs_read || needs_exit);
    int synthesize_start = (!has_user_start && has_main && has_wasi_calls);

    int fd_write_imp_idx = -1, fd_read_imp_idx = -1, proc_exit_imp_idx = -1;
    if (needs_puts || needs_putchar || needs_write) {
        uint8_t p[4] = { WASM_TYPE_I32, WASM_TYPE_I32, WASM_TYPE_I32, WASM_TYPE_I32 };
        uint8_t r[1] = { WASM_TYPE_I32 };
        int tidx = wasm_module_add_type(&mod, p, 4, r, 1);
        fd_write_imp_idx = wasm_module_add_import_func(&mod, "wasi_snapshot_preview1", "fd_write", tidx);
        if (fd_write_imp_idx < 0) goto fail_cleanup;
    }
    if (needs_read) {
        uint8_t p[4] = { WASM_TYPE_I32, WASM_TYPE_I32, WASM_TYPE_I32, WASM_TYPE_I32 };
        uint8_t r[1] = { WASM_TYPE_I32 };
        int tidx = wasm_module_add_type(&mod, p, 4, r, 1);
        fd_read_imp_idx = wasm_module_add_import_func(&mod, "wasi_snapshot_preview1", "fd_read", tidx);
        if (fd_read_imp_idx < 0) goto fail_cleanup;
    }
    if (needs_exit || synthesize_start) {
        uint8_t p[1] = { WASM_TYPE_I32 };
        int tidx = wasm_module_add_type(&mod, p, 1, NULL, 0);
        proc_exit_imp_idx = wasm_module_add_import_func(&mod, "wasi_snapshot_preview1", "proc_exit", tidx);
        if (proc_exit_imp_idx < 0) goto fail_cleanup;
    }

    /* 3. Auto-import external prototype calls not defined in IR module */
    for (int fi = 0; fi < ir_mod->func_count; fi++) {
        const ir_func_t *fn = ir_mod->funcs[fi];
        if (!fn) continue;
        const ir_node_t *call_args[MAX_CALL_ARGS];
        int argc = 0;
        for (const ir_node_t *n = fn->head; n; n = n->next) {
            if (n->op == IR_NOP || (n->flags & IRF_DEAD)) continue;
            if (n->op == IR_ARG) {
                if (argc >= MAX_CALL_ARGS) goto fail_cleanup;
                call_args[argc++] = n;
                continue;
            }
            if (n->op != IR_CALL) continue;
            int nargs = argc;
            argc = 0;
            if (!n->label[0] || n->label[0] == '%') continue;
            if (irw_is_runtime_reserved(n->label)) continue;

            int defined_in_ir = 0;
            for (int dj = 0; dj < ir_mod->func_count; dj++) {
                if (ir_mod->funcs[dj] && strcmp(ir_mod->funcs[dj]->name, n->label) == 0) {
                    defined_in_ir = 1;
                    break;
                }
            }
            if (defined_in_ir || irw_global_find(&gmap, n->label)) continue;
            if (wasm_module_find_func_idx(&mod, n->label) >= 0) continue;

            uint8_t ptypes[MAX_PARAMS];
            uint8_t rtypes[1];
            int nparam = 0, nres = 0;
            Symbol *sym = irw_find_scope_symbol(cc, n->label);
            if (sym && sym->type && sym->type->kind == TY_FUNC) {
                nparam = sym->type->num_params;
                if (nparam == 0 && !sym->type->params && !sym->type->is_variadic && nargs > 0) {
                    nparam = nargs < MAX_PARAMS ? nargs : MAX_PARAMS;
                    for (int p = 0; p < nparam; p++) ptypes[p] = irw_valtype_from_ir(call_args[p]->type);
                } else {
                    if (nparam < 0 || nparam > MAX_PARAMS) goto fail_cleanup;
                    for (int p = 0; p < nparam; p++) {
                        Type *pt = sym->type->params ? sym->type->params[p] : NULL;
                        ptypes[p] = irw_valtype_from_ctype(pt);
                    }
                    if (sym->type->is_variadic && nparam < MAX_PARAMS) ptypes[nparam++] = WASM_TYPE_I32;
                }
                if (!sym->type->ret || sym->type->ret->kind != TY_VOID) {
                    rtypes[0] = irw_valtype_from_ctype(sym->type->ret);
                    nres = 1;
                }
            } else {
                nparam = nargs < MAX_PARAMS ? nargs : MAX_PARAMS;
                for (int p = 0; p < nparam; p++) ptypes[p] = irw_valtype_from_ir(call_args[p]->type);
                if (n->type != IR_TY_VOID) { rtypes[0] = irw_valtype_from_ir(n->type); nres = 1; }
            }
            int tidx = wasm_module_add_type(&mod, ptypes, nparam, rtypes, nres);
            if (tidx < 0) goto fail_cleanup;
            const char *imp_mod = "env";
            const char *imp_field = n->label;
            if (strncmp(n->label, "__wasi_", 7) == 0 && n->label[7] != '\0') {
                imp_mod = "wasi_snapshot_preview1";
                imp_field = n->label + 7;
            }
            if (wasm_module_add_import_func(&mod, imp_mod, imp_field, tidx) < 0) goto fail_cleanup;
        }
    }

    for (int g = 0; g < mod.num_imports; g++) {
        if (wasm_module_add_table_element(&mod, (uint32_t)g) < 0) goto fail_cleanup;
    }

    /* 4. Pre-declare all IR functions and register exports */
    int *ir_to_wasm_fn = (int *)calloc((size_t)(ir_mod->func_count > 0 ? ir_mod->func_count : 1), sizeof(int));
    if (!ir_to_wasm_fn) goto fail_cleanup;

    for (int fi = 0; fi < ir_mod->func_count; fi++) {
        const ir_func_t *ir_fn = ir_mod->funcs[fi];
        if (!ir_fn) { ir_to_wasm_fn[fi] = -1; continue; }

        Node *fn_def = irw_find_func_def(prog, ir_fn->name);
        Symbol *fn_sym = !fn_def ? irw_find_scope_symbol(cc, ir_fn->name) : NULL;
        Type *fn_ft = (fn_def && fn_def->func_type) ? fn_def->func_type
                      : (fn_sym && fn_sym->type && fn_sym->type->kind == TY_FUNC ? fn_sym->type : NULL);
        uint8_t ptypes[MAX_PARAMS];
        int nparams = ir_fn->num_params;
        if (fn_def) nparams = fn_def->num_params;
        if (nparams < 0 || nparams > MAX_PARAMS) { free(ir_to_wasm_fn); goto fail_cleanup; }

        for (int p = 0; p < nparams; p++) {
            Type *ptype = (fn_def && fn_def->func_params)
                          ? fn_def->func_params->types[p]
                          : ((fn_ft && fn_ft->params && p < fn_ft->num_params) ? fn_ft->params[p] : NULL);
            if (ptype) ptypes[p] = irw_valtype_from_ctype(ptype);
            else if (p < 8) ptypes[p] = irw_valtype_from_ir(ir_fn->param_types[p]);
            else ptypes[p] = WASM_TYPE_I32;
        }

        int is_var = (fn_ft && fn_ft->is_variadic && nparams < MAX_PARAMS) ? 1 : 0;
        if (is_var) ptypes[nparams++] = WASM_TYPE_I32;

        uint8_t rtypes[1];
        int nres = 0;
        Type *ret_type = fn_ft ? fn_ft->ret : NULL;
        if (ret_type) {
            if (ret_type->kind != TY_VOID) { rtypes[0] = irw_valtype_from_ctype(ret_type); nres = 1; }
        } else if (ir_fn->ret_type != IR_TY_VOID) {
            rtypes[0] = irw_valtype_from_ir(ir_fn->ret_type);
            nres = 1;
        }
        if (irw_is_aggregate(ret_type) && nparams < MAX_PARAMS) ptypes[nparams++] = WASM_TYPE_I32;

        int tidx = wasm_module_add_type(&mod, ptypes, nparams, rtypes, nres);
        int fidx = wasm_module_add_function(&mod, ir_fn->name, tidx);
        if (tidx < 0 || fidx < 0) { free(ir_to_wasm_fn); goto fail_cleanup; }
        mod.funcs[fidx].num_params = (uint32_t)nparams;
        ir_to_wasm_fn[fi] = fidx;

        uint32_t abs_idx = (uint32_t)(mod.num_imports + fidx);
        if (wasm_module_add_table_element(&mod, abs_idx) < 0) { free(ir_to_wasm_fn); goto fail_cleanup; }

        int is_stat = fn_def ? fn_def->is_static : 0;
        if (!is_stat) {
            int should_export = 1;
            if (zcc_wasm_export_list != NULL) {
                should_export = irw_name_in_csv(zcc_wasm_export_list, ir_fn->name);
            } else if (zcc_wasm_export_minimal) {
                should_export = (strcmp(ir_fn->name, "main") == 0 || strcmp(ir_fn->name, "_start") == 0);
            }
            if (should_export) wasm_module_add_export(&mod, ir_fn->name, WASM_EXPORT_FUNC, abs_idx);
        }
    }

    /* Emit initialized global data segments after functions are in Table 0 (supports fn pointers) */
    for (int g = 0; g < gmap.count; g++) {
        if (gmap.vars[g].init && gmap.vars[g].size > 0) {
            uint8_t *gbuf = (uint8_t *)calloc(1, (size_t)gmap.vars[g].size);
            if (!gbuf) { free(ir_to_wasm_fn); goto fail_cleanup; }
            irw_fill_ginit(cc, &mod, &gmap, gmap.vars[g].init, gmap.vars[g].type, gbuf, gmap.vars[g].size);
            int seg_rc = wasm_module_add_data_segment(&mod, gmap.vars[g].offset, gbuf, (size_t)gmap.vars[g].size);
            free(gbuf);
            if (seg_rc < 0) { free(ir_to_wasm_fn); goto fail_cleanup; }
        }
    }

    /* 5. Synthesize Freestanding Allocator & WASI Shims */
    if (wasm_emit_synth_allocator_ex(&mod, !has_malloc && needs_malloc, !has_free && needs_free,
                                     !has_calloc && needs_calloc, !has_realloc && needs_realloc,
                                     !has_heap_used && needs_heap_used, !has_heap_cap && needs_heap_cap,
                                     zcc_wasm_export_runtime) < 0) {
        free(ir_to_wasm_fn);
        goto fail_cleanup;
    }
    if (wasm_emit_synth_wasi(&mod, fd_write_imp_idx, fd_read_imp_idx, proc_exit_imp_idx,
                             !has_user_puts && needs_puts,
                             !has_user_putchar && needs_putchar,
                             !has_user_write && needs_write,
                             !has_user_read && needs_read,
                             !has_user_exit && needs_exit,
                             synthesize_start, zcc_wasm_export_runtime) < 0) {
        free(ir_to_wasm_fn);
        goto fail_cleanup;
    }

    if (zcc_wasm_export_list != NULL) {
        for (int fi = 0; fi < mod.num_funcs; fi++) {
            if (mod.funcs[fi].name[0] && irw_name_in_csv(zcc_wasm_export_list, mod.funcs[fi].name)) {
                wasm_module_add_export(&mod, mod.funcs[fi].name, WASM_EXPORT_FUNC, (uint32_t)(mod.num_imports + fi));
            }
        }
        int kept = 0;
        for (int ei = 0; ei < mod.num_exports; ei++) {
            if (irw_name_in_csv(zcc_wasm_export_list, mod.exports[ei].name)) {
                if (kept != ei) mod.exports[kept] = mod.exports[ei];
                kept++;
            }
        }
        mod.num_exports = kept;
    }

    /* 6. Lower Every IR Function Body */
    for (int fi = 0; fi < ir_mod->func_count; fi++) {
        int wfidx = ir_to_wasm_fn[fi];
        if (wfidx < 0 || !ir_mod->funcs[fi]) continue;
        if (irw_lower_function(cc, prog, &mod, &mod.funcs[wfidx], ir_mod->funcs[fi], &gmap) < 0) {
            free(ir_to_wasm_fn);
            goto fail_cleanup;
        }
    }
    free(ir_to_wasm_fn);

    int write_rc = wasm_module_write_file(&mod, output_file);
    free(gmap.vars);
    free(gmap.str_offsets);
    wasm_module_free(&mod);
    return write_rc;

fail_cleanup:
    free(gmap.vars);
    free(gmap.str_offsets);
    wasm_module_free(&mod);
    return -1;
}
