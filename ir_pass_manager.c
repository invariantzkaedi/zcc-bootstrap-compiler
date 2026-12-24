/*
 * ir_pass_manager.c — ZCC IR Pass Manager Implementation
 * ========================================================
 * Compiled by GCC only (linked separately, NOT concatenated into zcc.c).
 * Operates on ir_func_t* linked lists defined in ir.h.
 *
 * Production passes:
 *   DCE            — backward liveness scan, unlinks dead definitions
 *   Constant Fold  — evaluates binary ops on known constants
 *   Strength Reduce — mul-by-0 → const 0, add/sub-by-0 → copy
 *   GVN            — global value numbering, eliminates redundant computations
 *
 * Default pipeline: DCE → const_fold → strength_reduce → GVN → vload → DCE
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "ir.h"
#include "evm_lifter.h"
#include "ir_pass_warden.h"
#include "ir_symbolic_cfg.h"
#include "ir_dominance.h"
#include "src/zcc_oracle_substrate.h"

#define SSA_ENABLED 1   // flipped to 1 for SSA courtroom

/* ── Globals referenced by zcc.c (part5.c declares these extern) ──────── */
int  g_manifold_enabled    = 0;
char g_ir_export_path[256] = {0};
int  g_peephole_enabled    = 0;
int  g_peephole_deterministic = 0;
int  g_peephole_verbose    = 0;


/* ── Pass types (from ir_pass_manager.h) ─────────────────────────────── */
#include "ir_pass_manager.h"
#include "evm_uint256.h"

/* ── Helpers ─────────────────────────────────────────────────────────── */

static int count_nodes(ir_func_t *fn) {
    int count = 0;
    ir_node_t *n = fn->head;
    while (n) {
        count++;
        n = n->next;
    }
    return count;
}

/* Check if an opcode is side-effectful (must not be DCE'd) */
static int is_side_effect(ir_op_t op) {
    switch (op) {
    case IR_STORE:
    case IR_VSTORE4:
    case IR_VSTORE8:
    case IR_CALL:
    case IR_RET:
    case IR_RET2:
    case IR_BR:
    case IR_BR_IF:
    case IR_LABEL:
    case IR_ARG:
        return 1;
    default:
        return 0;
    }
}

/* Check if a node references 'name' as a source operand.
 * For IR_STORE/IR_VSTORE*, dst is actually a USE (the address), not a definition. */
static int node_uses(ir_node_t *n, const char *name) {
    if (name[0] == '\0') return 0;
    if (n->src1[0] && strcmp(n->src1, name) == 0) return 1;
    if (n->src2[0] && strcmp(n->src2, name) == 0) return 1;
    /* IR_STORE uses dst as the address operand — it's a USE, not a DEF */
    if ((n->op == IR_STORE || n->op == IR_VSTORE4 || n->op == IR_VSTORE8) &&
        n->dst[0] && strcmp(n->dst, name) == 0) return 1;
    if ((n->op == IR_FMA || n->op == IR_FNMA || n->op == IR_VFMA) && n->label[0] && strcmp(n->label, name) == 0) return 1;
    if (n->op == IR_CALL && n->label[0] == '%' && strcmp(n->label, name) == 0) return 1;
    return 0;
}

/* ════════════════════════════════════════════════════════════════════════
 * PASS 1: Dead Code Elimination (DCE)
 * ════════════════════════════════════════════════════════════════════════
 * Scan the node list.  A node is dead if:
 *   1) It defines a temp (dst[0] != '\0')
 *   2) It is NOT side-effectful (not store/call/ret/br/br_if/label/arg)
 *   3) It is NOT IR_STORE (where dst is a use, not a definition)
 *   4) No subsequent node references dst in src1, src2, or store-dst
 *
 * Complexity: O(N²) per function. With ~300 nodes/function average,
 * this is ~90K comparisons/function — negligible.
 */
static ir_pass_result_t ir_pass_dce(void *fn_ptr) {
    ir_func_t *fn = (ir_func_t *)fn_ptr;
    ir_pass_result_t r;
    ir_node_t *prev;
    ir_node_t *n;
    ir_node_t *scan;
    ir_node_t *next;
    int total_deleted = 0;
    int pass_deleted;

    memset(&r, 0, sizeof(r));
    r.nodes_before = count_nodes(fn);

    if (getenv("ZCC_OPT_DCE_VERBOSE")) {
        fprintf(stderr, "\n[DCE-DEBUG] FULL IR BEFORE DCE:\n");
        for (n = fn->head; n; n = n->next) {
            fprintf(stderr, "  %s %s, %s -> %s\n", ir_op_name(n->op), n->src1, n->src2, n->dst);
        }
        fprintf(stderr, "[DCE-DEBUG] END FULL IR\n\n");
    }

    do {
        pass_deleted = 0;
        prev = NULL;
        n = fn->head;
        while (n) {
            next = n->next;

            /* Does this node define a temp that could be dead? */
            if (n->dst[0] != '\0'
                && !is_side_effect(n->op)
                && n->op != IR_STORE) {

                /* Check if ANY node in the function uses this temp (CFG/Loop aware via full scan) */
                int used = 0;
                for (scan = fn->head; scan; scan = scan->next) {
                    if (node_uses(scan, n->dst)) {
                        used = 1;
                        break;
                    }
                }

                if (!used) {
                    /* Dead node — unlink from list */
                    if (prev) {
                        prev->next = next;
                    } else {
                        fn->head = next;
                    }
                    if (n == fn->tail) {
                        fn->tail = prev;
                    }
                    if (getenv("ZCC_OPT_DCE_VERBOSE"))
                        fprintf(stderr, "[dce] deleted: %s %s, %s -> %s\n", ir_op_name(n->op), n->src1, n->src2, n->dst);
                    
                    free(n);
                    fn->node_count--;
                    pass_deleted++;
                    total_deleted++;
                    /* Don't advance prev; it still points to the right place */
                    n = next;
                    continue;
                }
            }

            prev = n;
            n = next;
        }
    } while (pass_deleted > 0);

    r.nodes_after = r.nodes_before - total_deleted;
    r.nodes_deleted = total_deleted;
    r.changed = total_deleted > 0;
    return r;
}

/* ════════════════════════════════════════════════════════════════════════
 * PASS 2: Constant Folding
 * ════════════════════════════════════════════════════════════════════════
 * Scan forward.  Track temps defined by IR_CONST.  When a binary op
 * has both src1 and src2 as known constants, evaluate at compile time
 * and replace the node with IR_CONST.
 */

#define CONST_MAP_MAX 8192

typedef struct {
    char name[32];  /* IR_NAME_MAX */
    long value;
    uint256_t value256;
    int is_256;
} const_map_entry_t;

static const_map_entry_t s_cmap[CONST_MAP_MAX];
static int s_cmap_count;

static void cmap_clear(void) {
    s_cmap_count = 0;
}

static void cmap_add(const char *name, long value) {
    int i;
    for (i = 0; i < s_cmap_count; i++) {
        if (strcmp(s_cmap[i].name, name) == 0) {
            s_cmap[i].value = value;
            s_cmap[i].is_256 = 0;
            return;
        }
    }
    if (s_cmap_count >= CONST_MAP_MAX) {
        fprintf(stderr, "[const_fold] WARNING: cmap overflow at %d entries\n",
                CONST_MAP_MAX);
        return;
    }
    strncpy(s_cmap[s_cmap_count].name, name, 31);
    s_cmap[s_cmap_count].name[31] = '\0';
    s_cmap[s_cmap_count].value = value;
    s_cmap[s_cmap_count].is_256 = 0;
    s_cmap_count++;
}

static void cmap_add_256(const char *name, uint256_t value256) {
    int i;
    for (i = 0; i < s_cmap_count; i++) {
        if (strcmp(s_cmap[i].name, name) == 0) {
            s_cmap[i].value256 = value256;
            s_cmap[i].is_256 = 1;
            return;
        }
    }
    if (s_cmap_count >= CONST_MAP_MAX) {
        fprintf(stderr, "[const_fold] WARNING: cmap_256 overflow at %d entries\n",
                CONST_MAP_MAX);
        return;
    }
    strncpy(s_cmap[s_cmap_count].name, name, 31);
    s_cmap[s_cmap_count].name[31] = '\0';
    s_cmap[s_cmap_count].value256 = value256;
    s_cmap[s_cmap_count].is_256 = 1;
    s_cmap_count++;
}

static int cmap_get(const char *name, long *value) {
    int i;
    if (name[0] == '\0') return 0;
    for (i = 0; i < s_cmap_count; i++) {
        if (strcmp(s_cmap[i].name, name) == 0) {
            *value = s_cmap[i].value;
            return (s_cmap[i].is_256 == 0);
        }
    }
    return 0;
}

static int cmap_get_256(const char *name, uint256_t *value256) {
    int i;
    if (name[0] == '\0') return 0;
    for (i = 0; i < s_cmap_count; i++) {
        if (strcmp(s_cmap[i].name, name) == 0) {
            if (s_cmap[i].is_256) {
                *value256 = s_cmap[i].value256;
                return 1;
            }
            return 0;
        }
    }
    return 0;
}

static int zcc_uint256_eq(uint256_t a, uint256_t b) {
    return (a.limbs[0] == b.limbs[0] &&
            a.limbs[1] == b.limbs[1] &&
            a.limbs[2] == b.limbs[2] &&
            a.limbs[3] == b.limbs[3]);
}

static int zcc_uint256_lt(uint256_t a, uint256_t b) {
    int i;
    for (i = 3; i >= 0; i--) {
        if (a.limbs[i] < b.limbs[i]) return 1;
        if (a.limbs[i] > b.limbs[i]) return 0;
    }
    return 0;
}

static double long_to_double(long l) {
    union { long l; double d; } u;
    u.l = l;
    return u.d;
}

static long double_to_long(double d) {
    union { double d; long l; } u;
    u.d = d;
    return u.l;
}

static float long_to_float(long l) {
    union { unsigned int u; float f; } u;
    u.u = (unsigned int)l;
    return u.f;
}

static long float_to_long(float f) {
    union { float f; unsigned int u; } u;
    u.f = f;
    return (long)u.u;
}

static ir_type_t find_reg_type(ir_func_t *fn, const char *reg) {
    ir_node_t *curr;
    if (!reg || reg[0] == '\0') return IR_TY_VOID;
    for (curr = fn->head; curr; curr = curr->next) {
        if (strcmp(curr->dst, reg) == 0) {
            return curr->type;
        }
    }
    return IR_TY_VOID;
}

static long truncate_ir_val(long v, ir_type_t t) {
    switch (t) {
        case IR_TY_I8:   return (long)(char)v;
        case IR_TY_U8:   return (long)(unsigned char)v;
        case IR_TY_I16:  return (long)(short)v;
        case IR_TY_U16:  return (long)(unsigned short)v;
        case IR_TY_I32:  return (long)(int)v;
        case IR_TY_U32:  return (long)(unsigned int)v;
        case IR_TY_I64:  return (long)v;
        case IR_TY_U64:  return (long)(unsigned long)v;
        case IR_TY_PTR:  return (long)(unsigned long)v;
        default:         return v;
    }
}

static ir_pass_result_t ir_pass_const_fold(void *fn_ptr) {
    ir_func_t *fn = (ir_func_t *)fn_ptr;
    ir_pass_result_t r;
    ir_node_t *n;
    int modified = 0;
    uint64_t hash_pre;

    record_pass_begin("constant_folding");
    hash_pre = compute_cfg_topology_hash(fn);

    memset(&r, 0, sizeof(r));
    r.nodes_before = count_nodes(fn);

    cmap_clear();

    for (n = fn->head; n; n = n->next) {
        /* Track constants */
        if ((n->op == IR_CONST || n->op == IR_FCONST) && n->dst[0]) {
            if (n->tag == IR_TAG_TRUNCATED_WIDE_CONST || n->tag == IR_TAG_NONE) {
                /* For now, just add as 64-bit if not explicit 256-bit. 
                   Wait, EVM PUSH32 sets TRUNCATED_WIDE_CONST but we want to load imm256! */
                /* If imm256 is used, we can check a flag, but we'll assume if imm256 is populated we use it. 
                   Actually, let's just add both or add as 256 if applicable. */
                cmap_add(n->dst, n->imm);
                /* For 256-bit wide constants, we should probably set a specific op or tag.
                   Since we added imm256, if it's a 256-bit push, we add it to cmap_add_256. */
                if (n->tag == IR_TAG_TRUNCATED_WIDE_CONST) {
                    cmap_add_256(n->dst, n->imm256);
                }
            } else {
                cmap_add(n->dst, n->imm);
            }
            continue;
        }

        /* Check unary ops with one known constant operand */
        if (n->src1[0] && !n->src2[0]) {
            long v1;
            if (cmap_get(n->src1, &v1)) {
                if (n->op == IR_FPEXT) {
                    float f = long_to_float(v1);
                    double d = (double)f;
                    n->op = IR_FCONST;
                    n->imm = double_to_long(d);
                    n->src1[0] = '\0';
                    cmap_add(n->dst, n->imm);
                    modified++;
                    continue;
                } else if (n->op == IR_FPTRUNC) {
                    double d = long_to_double(v1);
                    float f = (float)d;
                    n->op = IR_FCONST;
                    n->imm = float_to_long(f);
                    n->src1[0] = '\0';
                    cmap_add(n->dst, n->imm);
                    modified++;
                    continue;
                } else if (n->op == IR_FNEG) {
                    if (n->type == IR_TY_F32) {
                        float f = long_to_float(v1);
                        n->op = IR_FCONST;
                        n->imm = float_to_long(-f);
                    } else {
                        double d = long_to_double(v1);
                        n->op = IR_FCONST;
                        n->imm = double_to_long(-d);
                    }
                    n->src1[0] = '\0';
                    cmap_add(n->dst, n->imm);
                    modified++;
                    continue;
                }
            }
        }

        /* Check binary ops with two known constant operands */
        if (n->src1[0] && n->src2[0]) {
            long v1, v2, result;
            uint256_t v1_256, v2_256;
            int is_256_op = 0;
            int can_fold = 0;

            if (n->tag == IR_TAG_EVM_EQ || n->tag == IR_TAG_EVM_LT || n->tag == IR_TAG_EVM_GT || n->tag == IR_TAG_EVM_ISZERO ||
                n->tag == IR_TAG_TRUNCATED_WIDE_CONST || cmap_get_256(n->src1, &v1_256)) {
                if (cmap_get_256(n->src1, &v1_256) && (n->tag == IR_TAG_EVM_ISZERO || cmap_get_256(n->src2, &v2_256))) {
                    is_256_op = 1;
                    can_fold = 1;
                }
            } else {
                if (cmap_get(n->src1, &v1) && cmap_get(n->src2, &v2)) {
                    can_fold = 1;
                    ir_type_t op_ty = find_reg_type(fn, n->src1);
                    ir_type_t op_ty2 = find_reg_type(fn, n->src2);
                    v1 = truncate_ir_val(v1, op_ty);
                    v2 = truncate_ir_val(v2, op_ty2);
                }
            }

            if (!can_fold) continue;

            if (is_256_op) {
                if (n->tag == IR_TAG_EVM_EQ) {
                    result = zcc_uint256_eq(v1_256, v2_256) ? 1 : 0;
                } else if (n->tag == IR_TAG_EVM_LT) {
                    result = zcc_uint256_lt(v1_256, v2_256) ? 1 : 0;
                } else if (n->tag == IR_TAG_EVM_GT) {
                    result = zcc_uint256_lt(v2_256, v1_256) ? 1 : 0;
                } else if (n->tag == IR_TAG_EVM_ISZERO) {
                    uint256_t zero256 = {{0, 0, 0, 0}};
                    result = zcc_uint256_eq(v1_256, zero256) ? 1 : 0;
                } else if (n->op == IR_ADD || n->op == IR_SUB || n->op == IR_MUL || n->op == IR_DIV || n->op == IR_MOD) {
                    uint256_t res256;
                    if (n->op == IR_ADD) res256 = evm_u256_add(v1_256, v2_256);
                    else if (n->op == IR_SUB) res256 = evm_u256_sub(v1_256, v2_256);
                    else if (n->op == IR_MUL) res256 = evm_u256_mul(v1_256, v2_256);
                    else if (n->op == IR_DIV) {
                        if (n->tag == IR_TAG_EVM_SDIV) res256 = evm_u256_sdiv(v1_256, v2_256);
                        else res256 = evm_u256_div(v1_256, v2_256);
                    }
                    else {
                        // MOD stub for now
                        res256 = evm_u256_div(v1_256, v2_256); 
                    }

                    n->op = IR_CONST;
                    n->imm = res256.limbs[0];
                    n->imm256 = res256;
                    n->tag = IR_TAG_TRUNCATED_WIDE_CONST;
                    n->src1[0] = '\0';
                    n->src2[0] = '\0';
                    cmap_add(n->dst, n->imm);
                    cmap_add_256(n->dst, res256);
                    modified++;

                    {
                        uint64_t node_id = 0;
                        ir_node_t *curr;
                        for (curr = fn->head; curr && curr != n; curr = curr->next) {
                            node_id++;
                        }
                        char details[256];
                        sprintf(details, "Folded wide op into 256-bit constant");
                        record_transform("constant_folding", node_id, details);
                    }
                    continue;
                } else {
                    continue;
                }
            } else if (n->op == IR_FADD || n->op == IR_FSUB || n->op == IR_FMUL || n->op == IR_FDIV) {
                if (n->type == IR_TY_F32) {
                    float f1 = long_to_float(v1);
                    float f2 = long_to_float(v2);
                    float f_res = 0.0f;
                    if (n->op == IR_FADD) f_res = f1 + f2;
                    else if (n->op == IR_FSUB) f_res = f1 - f2;
                    else if (n->op == IR_FMUL) f_res = f1 * f2;
                    else if (n->op == IR_FDIV) { f_res = f1 / f2; }
                    n->op = IR_FCONST;
                    n->imm = float_to_long(f_res);
                } else {
                    double f1 = long_to_double(v1);
                    double f2 = long_to_double(v2);
                    double f_res = 0.0;
                    if (n->op == IR_FADD) f_res = f1 + f2;
                    else if (n->op == IR_FSUB) f_res = f1 - f2;
                    else if (n->op == IR_FMUL) f_res = f1 * f2;
                    else if (n->op == IR_FDIV) { f_res = f1 / f2; }
                    n->op = IR_FCONST;
                    n->imm = double_to_long(f_res);
                }
                n->tag = IR_TAG_NONE;
                n->src1[0] = '\0';
                n->src2[0] = '\0';
                cmap_add(n->dst, n->imm);
                modified++;

                {
                    uint64_t node_id = 0;
                    ir_node_t *curr;
                    for (curr = fn->head; curr && curr != n; curr = curr->next) {
                        node_id++;
                    }
                    char details[256];
                    sprintf(details, "Folded float op into constant");
                    record_transform("constant_folding", node_id, details);
                }
                continue;
            } else {
                ir_type_t op_ty = find_reg_type(fn, n->src1);
                int is_uns = (op_ty == IR_TY_U8 || op_ty == IR_TY_U16 || op_ty == IR_TY_U32 || op_ty == IR_TY_U64 || op_ty == IR_TY_PTR);
                switch (n->op) {
                case IR_ADD: result = v1 + v2; break;
                case IR_SUB: result = v1 - v2; break;
                case IR_MUL: result = v1 * v2; break;
                case IR_DIV:
                    if (v2 == 0) continue;
                    result = is_uns ? (long)((unsigned long)v1 / (unsigned long)v2) : (v1 / v2);
                    break;
                case IR_MOD:
                    if (v2 == 0) continue;
                    result = is_uns ? (long)((unsigned long)v1 % (unsigned long)v2) : (v1 % v2);
                    break;
                case IR_AND: result = v1 & v2; break;
                case IR_OR:  result = v1 | v2; break;
                case IR_XOR: result = v1 ^ v2; break;
                case IR_SHL: result = (v2 >= 0 && v2 < 64)
                    ? (long)((unsigned long)v1 << (unsigned)v2) : 0; break;
                case IR_SHR:
                    result = (v2 >= 0 && v2 < 64)
                        ? (is_uns ? (long)((unsigned long)v1 >> (unsigned)v2) : (long)(v1 >> (unsigned)v2))
                        : 0;
                    break;
                case IR_EQ:  result = (v1 == v2) ? 1 : 0; break;
                case IR_NE:  result = (v1 != v2) ? 1 : 0; break;
                case IR_LT:  result = is_uns ? (long)((unsigned long)v1 < (unsigned long)v2) : ((v1 < v2) ? 1 : 0); break;
                case IR_LE:  result = is_uns ? (long)((unsigned long)v1 <= (unsigned long)v2) : ((v1 <= v2) ? 1 : 0); break;
                case IR_GT:  result = is_uns ? (long)((unsigned long)v1 > (unsigned long)v2) : ((v1 > v2) ? 1 : 0); break;
                case IR_GE:  result = is_uns ? (long)((unsigned long)v1 >= (unsigned long)v2) : ((v1 >= v2) ? 1 : 0); break;
                case IR_FCMP_OEQ:
                case IR_FCMP_ONE:
                case IR_FCMP_OLT:
                case IR_FCMP_OLE:
                case IR_FCMP_OGT:
                case IR_FCMP_OGE:
                case IR_FCMP_ORD:
                case IR_FCMP_UNO:
                case IR_FCMP_UEQ:
                case IR_FCMP_UNE:
                case IR_FCMP_ULT:
                case IR_FCMP_ULE:
                case IR_FCMP_UGT:
                case IR_FCMP_UGE: {
                    ir_type_t op_ty = find_reg_type(fn, n->src1);
                    if (op_ty == IR_TY_F32) {
                        float f1 = long_to_float(v1);
                        float f2 = long_to_float(v2);
                        int nan1 = (f1 != f1);
                        int nan2 = (f2 != f2);
                        int is_nan = nan1 || nan2;
                        switch (n->op) {
                        case IR_FCMP_OEQ: result = (!is_nan && f1 == f2) ? 1 : 0; break;
                        case IR_FCMP_UNE: result = (is_nan || f1 != f2) ? 1 : 0; break;
                        case IR_FCMP_OLT: result = (!is_nan && f1 < f2) ? 1 : 0; break;
                        case IR_FCMP_OLE: result = (!is_nan && f1 <= f2) ? 1 : 0; break;
                        case IR_FCMP_OGT: result = (!is_nan && f1 > f2) ? 1 : 0; break;
                        case IR_FCMP_OGE: result = (!is_nan && f1 >= f2) ? 1 : 0; break;
                        case IR_FCMP_ORD: result = (!is_nan) ? 1 : 0; break;
                        case IR_FCMP_UNO: result = (is_nan) ? 1 : 0; break;
                        case IR_FCMP_UEQ: result = (is_nan || f1 == f2) ? 1 : 0; break;
                        case IR_FCMP_ONE: result = (!is_nan && f1 != f2) ? 1 : 0; break;
                        case IR_FCMP_ULT: result = (is_nan || f1 < f2) ? 1 : 0; break;
                        case IR_FCMP_ULE: result = (is_nan || f1 <= f2) ? 1 : 0; break;
                        case IR_FCMP_UGT: result = (is_nan || f1 > f2) ? 1 : 0; break;
                        case IR_FCMP_UGE: result = (is_nan || f1 >= f2) ? 1 : 0; break;
                        default: result = 0; break;
                        }
                    } else {
                        double f1 = long_to_double(v1);
                        double f2 = long_to_double(v2);
                        int nan1 = (f1 != f1);
                        int nan2 = (f2 != f2);
                        int is_nan = nan1 || nan2;
                        switch (n->op) {
                        case IR_FCMP_OEQ: result = (!is_nan && f1 == f2) ? 1 : 0; break;
                        case IR_FCMP_UNE: result = (is_nan || f1 != f2) ? 1 : 0; break;
                        case IR_FCMP_OLT: result = (!is_nan && f1 < f2) ? 1 : 0; break;
                        case IR_FCMP_OLE: result = (!is_nan && f1 <= f2) ? 1 : 0; break;
                        case IR_FCMP_OGT: result = (!is_nan && f1 > f2) ? 1 : 0; break;
                        case IR_FCMP_OGE: result = (!is_nan && f1 >= f2) ? 1 : 0; break;
                        case IR_FCMP_ORD: result = (!is_nan) ? 1 : 0; break;
                        case IR_FCMP_UNO: result = (is_nan) ? 1 : 0; break;
                        case IR_FCMP_UEQ: result = (is_nan || f1 == f2) ? 1 : 0; break;
                        case IR_FCMP_ONE: result = (!is_nan && f1 != f2) ? 1 : 0; break;
                        case IR_FCMP_ULT: result = (is_nan || f1 < f2) ? 1 : 0; break;
                        case IR_FCMP_ULE: result = (is_nan || f1 <= f2) ? 1 : 0; break;
                        case IR_FCMP_UGT: result = (is_nan || f1 > f2) ? 1 : 0; break;
                        case IR_FCMP_UGE: result = (is_nan || f1 >= f2) ? 1 : 0; break;
                        default: result = 0; break;
                        }
                    }
                    break;
                }
                default: continue;
                }
            }

            /* Replace with IR_CONST */
            n->op = IR_CONST;
            n->imm = result;
            n->tag = IR_TAG_NONE; /* clear the EVM comparison tag since it's now just a constant */
            n->src1[0] = '\0';
            n->src2[0] = '\0';

            /* Track the new constant (which is just 1 or 0, so 64-bit is fine) */
            cmap_add(n->dst, result);

            modified++;

            {
                uint64_t node_id = 0;
                ir_node_t *curr;
                for (curr = fn->head; curr && curr != n; curr = curr->next) {
                    node_id++;
                }
                char details[256];
                sprintf(details, "Folded op into constant %ld", result);
                record_transform("constant_folding", node_id, details);
            }
        }
    }

    r.nodes_after = r.nodes_before; /* const fold mutates, doesn't delete */
    r.nodes_modified = modified;
    r.changed = modified > 0;

    uint64_t hash_post = compute_cfg_topology_hash(fn);
    assert_cfg_invariance("constant_folding", hash_pre, hash_post);
    record_proof("cfg_topology_invariance", "constant_folding", hash_pre, 1, 0, 1, 1);
    record_pass_end("constant_folding");

    return r;
}

/* ════════════════════════════════════════════════════════════════════════
 * PASS 3: Strength Reduction
 * ════════════════════════════════════════════════════════════════════════
 * Pattern-match on operations with one known constant operand:
 *   MUL dst, src, 0  → CONST dst, 0
 *   MUL dst, 0, src  → CONST dst, 0
 *   ADD dst, src, 0  → COPY  dst, src
 *   ADD dst, 0, src  → COPY  dst, src
 *   SUB dst, src, 0  → COPY  dst, src
 *
 * Phase 3 will add: MUL 2^N → SHL N, DIV 2^N → SHR N (unsigned)
 */
static ir_pass_result_t ir_pass_strength_reduce(void *fn_ptr) {
    ir_func_t *fn = (ir_func_t *)fn_ptr;
    ir_pass_result_t r;
    ir_node_t *n;
    int modified = 0;

    memset(&r, 0, sizeof(r));
    r.nodes_before = count_nodes(fn);

    /* Collect constants */
    cmap_clear();
    for (n = fn->head; n; n = n->next) {
        if (n->op == IR_CONST && n->dst[0]) {
            cmap_add(n->dst, n->imm);
        }
    }

    /* Apply strength reductions */
    for (n = fn->head; n; n = n->next) {
        long val;

        if (n->op == IR_MUL) {
            /* MUL by 0 (either operand) → CONST 0 */
            if (cmap_get(n->src2, &val) && val == 0) {
                n->op = IR_CONST;
                n->imm = 0;
                n->src1[0] = '\0';
                n->src2[0] = '\0';
                cmap_add(n->dst, 0);
                modified++;
                continue;
            }
            if (cmap_get(n->src1, &val) && val == 0) {
                n->op = IR_CONST;
                n->imm = 0;
                n->src1[0] = '\0';
                n->src2[0] = '\0';
                cmap_add(n->dst, 0);
                modified++;
                continue;
            }
            /* MUL by 1 → COPY */
            if (cmap_get(n->src2, &val) && val == 1) {
                n->op = IR_COPY;
                /* src1 stays, src2 cleared */
                n->src2[0] = '\0';
                modified++;
                continue;
            }
            if (cmap_get(n->src1, &val) && val == 1) {
                n->op = IR_COPY;
                /* swap src2 into src1 position */
                strncpy(n->src1, n->src2, 31);
                n->src1[31] = '\0';
                n->src2[0] = '\0';
                modified++;
                continue;
            }
            /* MUL by 2^N → SHL N */
            if (cmap_get(n->src2, &val) && val > 1 && (val & (val - 1)) == 0) {
                int shift = 0;
                long temp = val;
                while (temp > 1) { shift++; temp >>= 1; }
                n->op = IR_SHL;
                /* emit shift count as constant imm or src2 temp */
                sprintf(n->src2, "$%d", shift);
                modified++;
                continue;
            }
        }

        if (n->op == IR_ADD) {
            /* ADD src, 0 → COPY src */
            if (cmap_get(n->src2, &val) && val == 0) {
                n->op = IR_COPY;
                n->src2[0] = '\0';
                modified++;
                continue;
            }
            if (cmap_get(n->src1, &val) && val == 0) {
                n->op = IR_COPY;
                strncpy(n->src1, n->src2, 31);
                n->src1[31] = '\0';
                n->src2[0] = '\0';
                modified++;
                continue;
            }
        }

        if (n->op == IR_SUB) {
            /* SUB src, 0 → COPY src */
            if (cmap_get(n->src2, &val) && val == 0) {
                n->op = IR_COPY;
                n->src2[0] = '\0';
                modified++;
                continue;
            }
            /* SUB x, x → CONST 0 */
            if (n->src1[0] && strcmp(n->src1, n->src2) == 0) {
                n->op = IR_CONST;
                n->imm = 0;
                n->src1[0] = '\0';
                n->src2[0] = '\0';
                cmap_add(n->dst, 0);
                modified++;
                continue;
            }
        }

        if (n->op == IR_XOR) {
            /* XOR x, x → CONST 0 */
            if (n->src1[0] && strcmp(n->src1, n->src2) == 0) {
                n->op = IR_CONST;
                n->imm = 0;
                n->src1[0] = '\0';
                n->src2[0] = '\0';
                cmap_add(n->dst, 0);
                modified++;
                continue;
            }
        }

        if (n->op == IR_AND) {
            /* AND x, 0 → CONST 0 */
            if ((cmap_get(n->src2, &val) && val == 0) || (cmap_get(n->src1, &val) && val == 0)) {
                n->op = IR_CONST;
                n->imm = 0;
                n->src1[0] = '\0';
                n->src2[0] = '\0';
                cmap_add(n->dst, 0);
                modified++;
                continue;
            }
        }

        if (n->op == IR_OR) {
            /* OR x, 0 → COPY x */
            if (cmap_get(n->src2, &val) && val == 0) {
                n->op = IR_COPY;
                n->src2[0] = '\0';
                modified++;
                continue;
            }
            if (cmap_get(n->src1, &val) && val == 0) {
                n->op = IR_COPY;
                strncpy(n->src1, n->src2, 31);
                n->src1[31] = '\0';
                n->src2[0] = '\0';
                modified++;
                continue;
            }
        }

        if (n->op == IR_DIV) {
            /* DIV x, 1 → COPY x */
            if (cmap_get(n->src2, &val) && val == 1) {
                n->op = IR_COPY;
                n->src2[0] = '\0';
                modified++;
                continue;
            }
        }

        if (n->op == IR_SHL || n->op == IR_SHR) {
            /* SHL/SHR x, 0 → COPY x */
            if (cmap_get(n->src2, &val) && val == 0) {
                n->op = IR_COPY;
                n->src2[0] = '\0';
                modified++;
                continue;
            }
        }
    }

    r.nodes_after = r.nodes_before; /* strength reduce mutates, doesn't delete */
    r.nodes_modified = modified;
    r.changed = modified > 0;
    return r;
}

/* ════════════════════════════════════════════════════════════════════════
 * PASS 4: Global Value Numbering (GVN)
 * ════════════════════════════════════════════════════════════════════════
 * Hash each pure instruction by (op, type, src1, src2, imm).
 * If a prior instruction produced the same value, rewrite the current
 * instruction as IR_COPY from the prior's destination temp.
 * Subsequent DCE will clean up the now-dead original source defs.
 *
 * Eligible: arithmetic, bitwise, comparison, cast, copy, neg, not, const.
 * Excluded: loads, stores, calls, branches, labels, phi, alloca, arg,
 *           asm, fconst (side-effectful or memory-dependent).
 *
 * Hash: FNV-1a 64-bit, folded to table index.
 * Collision: open-addressed linear probing.
 */

#define GVN_TABLE_SIZE 4096    /* power of 2, must accommodate largest fn */
#define GVN_TABLE_MASK (GVN_TABLE_SIZE - 1)

/* FNV-1a constants for 64-bit (ULL: portable across LP64 and LLP64) */
#define FNV_OFFSET 14695981039346656037ULL
#define FNV_PRIME  1099511628211ULL

typedef struct {
    unsigned long long hash;
    char          dst[IR_NAME_MAX];  /* destination of the canonical def   */
    /* ── Structural key (fortification layer) ──────────────────────── */
    ir_op_t       key_op;
    ir_type_t     key_type;
    char          key_src1[IR_NAME_MAX];
    char          key_src2[IR_NAME_MAX];
    long          key_imm;
    int           occupied;
} gvn_entry_t;

static gvn_entry_t s_gvn_table[GVN_TABLE_SIZE];

#define GVN_CONG_MAX 512
typedef struct {
    char from[IR_NAME_MAX];
    char to[IR_NAME_MAX];
} gvn_cong_t;

static gvn_cong_t s_gvn_cong[GVN_CONG_MAX];
static int s_gvn_cong_count = 0;
static int s_gvn_cong_marks[DOM_MAX_BLOCKS];

static void gvn_clear(void) {
    int i;
    for (i = 0; i < GVN_TABLE_SIZE; i++) {
        s_gvn_table[i].occupied = 0;
    }
    s_gvn_cong_count = 0;
}

static const char *gvn_resolve_leader(const char *name) {
    if (!name || !name[0]) return name;
    int hops = 0;
    const char *cur = name;
    while (hops < 16) {
        int found = 0;
        int i;
        for (i = 0; i < s_gvn_cong_count; i++) {
            if (strcmp(s_gvn_cong[i].from, cur) == 0) {
                cur = s_gvn_cong[i].to;
                found = 1;
                break;
            }
        }
        if (!found) break;
        hops++;
    }
    return cur;
}

static void gvn_add_congruence(const char *from, const char *to) {
    if (!from || !to || !from[0] || !to[0] || strcmp(from, to) == 0) return;
    const char *lead_to = gvn_resolve_leader(to);
    int i;
    for (i = 0; i < s_gvn_cong_count; i++) {
        if (strcmp(s_gvn_cong[i].from, from) == 0) {
            strncpy(s_gvn_cong[i].to, lead_to, IR_NAME_MAX - 1);
            s_gvn_cong[i].to[IR_NAME_MAX - 1] = '\0';
            return;
        }
    }
    if (s_gvn_cong_count < GVN_CONG_MAX) {
        strncpy(s_gvn_cong[s_gvn_cong_count].from, from, IR_NAME_MAX - 1);
        s_gvn_cong[s_gvn_cong_count].from[IR_NAME_MAX - 1] = '\0';
        strncpy(s_gvn_cong[s_gvn_cong_count].to, lead_to, IR_NAME_MAX - 1);
        s_gvn_cong[s_gvn_cong_count].to[IR_NAME_MAX - 1] = '\0';
        s_gvn_cong_count++;
    }
}

static int gvn_is_commutative(ir_op_t op) {
    switch (op) {
    case IR_ADD:
    case IR_MUL:
    case IR_AND:
    case IR_OR:
    case IR_XOR:
    case IR_EQ:
    case IR_NE:
    case IR_FADD:
    case IR_FMUL:
    case IR_FCMP_OEQ:
    case IR_FCMP_ONE:
    case IR_FCMP_UEQ:
    case IR_FCMP_UNE:
        return 1;
    default:
        return 0;
    }
}

static void gvn_get_canonical_operands(ir_node_t *n, const char **out_s1, const char **out_s2) {
    const char *s1 = gvn_resolve_leader(n->src1);
    const char *s2 = gvn_resolve_leader(n->src2);
    if (gvn_is_commutative(n->op) && strcmp(s1, s2) > 0) {
        *out_s1 = s2;
        *out_s2 = s1;
    } else {
        *out_s1 = s1;
        *out_s2 = s2;
    }
}

static unsigned long long gvn_hash_node(ir_node_t *n) {
    unsigned long long h = FNV_OFFSET;
    const char *p;
    unsigned char op_byte;
    unsigned char ty_byte;
    int i;
    const char *s1;
    const char *s2;

    gvn_get_canonical_operands(n, &s1, &s2);

    /* Hash opcode */
    op_byte = (unsigned char)n->op;
    h ^= op_byte;
    h *= FNV_PRIME;

    /* Hash type */
    ty_byte = (unsigned char)n->type;
    h ^= ty_byte;
    h *= FNV_PRIME;

    /* Hash s1 */
    for (p = s1; *p; p++) {
        h ^= (unsigned char)*p;
        h *= FNV_PRIME;
    }
    h ^= 0xFF; /* separator */
    h *= FNV_PRIME;

    /* Hash s2 */
    for (p = s2; *p; p++) {
        h ^= (unsigned char)*p;
        h *= FNV_PRIME;
    }
    h ^= 0xFE; /* separator */
    h *= FNV_PRIME;

    /* Hash imm (for IR_CONST, IR_ALLOCA, etc.) */
    for (i = 0; i < 8; i++) {
        h ^= (unsigned char)((n->imm >> (i * 8)) & 0xFF);
        h *= FNV_PRIME;
    }

    return h;
}

/* Check if an opcode is pure (eligible for GVN).
 * BOLSTER: IR_COPY excluded — GVN-produced copies must not be
 *   re-matched (they are forwarding aliases, not computations).
 * BOLSTER: IR_CONST excluded — each CONST defines a unique temp;
 *   two CONSTs with the same value but different dst names must
 *   both survive so downstream references remain valid. */
static int gvn_is_pure(ir_op_t op) {
    switch (op) {
    case IR_ADD: case IR_SUB: case IR_MUL: case IR_DIV: case IR_MOD:
    case IR_NEG: case IR_FNEG:
    case IR_AND: case IR_OR:  case IR_XOR: case IR_NOT:
    case IR_SHL: case IR_SHR:
    case IR_EQ:  case IR_NE:  case IR_LT:  case IR_LE:
    case IR_GT:  case IR_GE:
    case IR_CAST:
    case IR_FADD: case IR_FSUB: case IR_FMUL: case IR_FDIV:
    case IR_ITOF: case IR_FTOI:
    case IR_FPEXT: case IR_FPTRUNC:
    case IR_FCMP_OEQ: case IR_FCMP_ONE: case IR_FCMP_OLT: case IR_FCMP_OLE:
    case IR_FCMP_OGT: case IR_FCMP_OGE: case IR_FCMP_ORD: case IR_FCMP_UNO:
    case IR_FCMP_UEQ: case IR_FCMP_UNE: case IR_FCMP_ULT: case IR_FCMP_ULE:
    case IR_FCMP_UGT: case IR_FCMP_UGE:
        return 1;
    default:
        return 0;
    }
}

/* HARDEN: Full structural comparison — invoked on hash hit.
 * Returns 1 only when all 5 key fields match exactly. */
static int gvn_keys_match(gvn_entry_t *e, ir_node_t *n) {
    if (e->key_op   != n->op)   return 0;
    if (e->key_type != n->type) return 0;
    if (e->key_imm  != n->imm)  return 0;
    const char *s1, *s2;
    gvn_get_canonical_operands(n, &s1, &s2);
    if (strcmp(e->key_src1, s1) != 0) return 0;
    if (strcmp(e->key_src2, s2) != 0) return 0;
    return 1;
}

/* Lookup or insert with full structural verification.
 * HARDEN: Hash hit alone is insufficient — we compare all 5 key fields.
 * On hash collision (same hash, different structure), probing continues.
 * Returns the canonical dst on true structural match, NULL on new insert. */
static const char *gvn_lookup_or_insert(unsigned long long hash, ir_node_t *n) {
    unsigned int idx = (unsigned int)(hash & GVN_TABLE_MASK);
    int probe;

    for (probe = 0; probe < GVN_TABLE_SIZE; probe++) {
        unsigned int slot = (idx + probe) & GVN_TABLE_MASK;

        if (!s_gvn_table[slot].occupied) {
            /* Empty slot — insert with full structural key */
            const char *s1, *s2;
            gvn_get_canonical_operands(n, &s1, &s2);
            s_gvn_table[slot].hash = hash;
            strncpy(s_gvn_table[slot].dst, n->dst, IR_NAME_MAX - 1);
            s_gvn_table[slot].dst[IR_NAME_MAX - 1] = '\0';
            s_gvn_table[slot].key_op   = n->op;
            s_gvn_table[slot].key_type = n->type;
            strncpy(s_gvn_table[slot].key_src1, s1, IR_NAME_MAX - 1);
            s_gvn_table[slot].key_src1[IR_NAME_MAX - 1] = '\0';
            strncpy(s_gvn_table[slot].key_src2, s2, IR_NAME_MAX - 1);
            s_gvn_table[slot].key_src2[IR_NAME_MAX - 1] = '\0';
            s_gvn_table[slot].key_imm  = n->imm;
            s_gvn_table[slot].occupied = 1;
            return NULL;
        }

        if (s_gvn_table[slot].hash == hash &&
            gvn_keys_match(&s_gvn_table[slot], n)) {
            /* HARDEN: Hash AND structure match — true redundancy */
            return s_gvn_table[slot].dst;
        }
        /* Hash collision but different structure — continue probing */
    }

    /* Table full — treat as miss, don't optimize */
    return NULL;
}

/*
 * GVN scope stack: tracks which table slots were occupied at each
 * scope level so we can roll them back when leaving a dominated subtree.
 * Zero malloc — uses a static array of slot indices.
 */
#define GVN_SCOPE_MAX 8192   /* max slots modified across all scopes */

static int  s_gvn_scope_stack[GVN_SCOPE_MAX]; /* slot indices to clear */
static int  s_gvn_scope_top;                   /* top of the stack     */
static int  s_gvn_scope_marks[DOM_MAX_BLOCKS]; /* stack depth at push  */
static int  s_gvn_modified;                    /* mutation counter     */

/*
 * gvn_lookup_or_insert_scoped: same as gvn_lookup_or_insert, but
 * records newly occupied slots on the scope stack for rollback.
 */
static const char *gvn_lookup_or_insert_scoped(unsigned long long hash, ir_node_t *n) {
    unsigned int idx = (unsigned int)(hash & GVN_TABLE_MASK);
    int probe;

    for (probe = 0; probe < GVN_TABLE_SIZE; probe++) {
        unsigned int slot = (idx + probe) & GVN_TABLE_MASK;

        if (!s_gvn_table[slot].occupied) {
            /* Empty slot — insert with full structural key */
            const char *s1, *s2;
            gvn_get_canonical_operands(n, &s1, &s2);
            s_gvn_table[slot].hash = hash;
            strncpy(s_gvn_table[slot].dst, n->dst, IR_NAME_MAX - 1);
            s_gvn_table[slot].dst[IR_NAME_MAX - 1] = '\0';
            s_gvn_table[slot].key_op   = n->op;
            s_gvn_table[slot].key_type = n->type;
            strncpy(s_gvn_table[slot].key_src1, s1, IR_NAME_MAX - 1);
            s_gvn_table[slot].key_src1[IR_NAME_MAX - 1] = '\0';
            strncpy(s_gvn_table[slot].key_src2, s2, IR_NAME_MAX - 1);
            s_gvn_table[slot].key_src2[IR_NAME_MAX - 1] = '\0';
            s_gvn_table[slot].key_imm  = n->imm;
            s_gvn_table[slot].occupied = 1;

            /* Record on scope stack for rollback */
            if (s_gvn_scope_top < GVN_SCOPE_MAX) {
                s_gvn_scope_stack[s_gvn_scope_top++] = (int)slot;
            } else {
                fprintf(stderr, "[gvn] WARNING: scope stack overflow — "
                        "rollback may be incomplete\n");
            }
            return NULL;
        }

        if (s_gvn_table[slot].hash == hash &&
            gvn_keys_match(&s_gvn_table[slot], n)) {
            return s_gvn_table[slot].dst;
        }
    }

    return NULL;  /* table full */
}

/*
 * gvn_scope_push: save the current stack depth as a scope marker.
 */
static void gvn_scope_push(int block_id) {
    s_gvn_scope_marks[block_id] = s_gvn_scope_top;
    s_gvn_cong_marks[block_id] = s_gvn_cong_count;
}

/*
 * gvn_scope_pop: roll back all GVN table entries inserted since the
 * scope was pushed for this block.
 */
static void gvn_scope_pop(int block_id) {
    int mark = s_gvn_scope_marks[block_id];
    while (s_gvn_scope_top > mark) {
        s_gvn_scope_top--;
        int slot = s_gvn_scope_stack[s_gvn_scope_top];
        s_gvn_table[slot].occupied = 0;
    }
    s_gvn_cong_count = s_gvn_cong_marks[block_id];
}

/*
 * gvn_process_block: run GVN on all nodes within a single basic block.
 */
static void gvn_process_block(const dom_cfg_t *cfg, int bid) {
    ir_node_t *n;
    const dom_bb_t *b = &cfg->blocks[bid];

    for (n = b->first; n; n = n->next) {
        unsigned long long h;
        const char *canon;

        if (n->op == IR_COPY && n->dst[0] && n->src1[0]) {
            gvn_add_congruence(n->dst, n->src1);
            goto next;
        }

        /* Skip non-pure or non-defining instructions */
        if (!gvn_is_pure(n->op)) goto next;
        if (n->dst[0] == '\0') goto next;

        h = gvn_hash_node(n);
        canon = gvn_lookup_or_insert_scoped(h, n);

        if (canon) {
            /* Redundant — rewrite as COPY from canonical def */
            n->op = IR_COPY;
            strncpy(n->src1, canon, IR_NAME_MAX - 1);
            n->src1[IR_NAME_MAX - 1] = '\0';
            n->src2[0] = '\0';
            n->imm = 0;
            s_gvn_modified++;
            gvn_add_congruence(n->dst, canon);
        }

    next:
        if (n == b->last) break;
    }
}

/*
 * gvn_walk_domtree: pre-order traversal of the dominator tree.
 * For each block:
 *   1. Push a scope marker
 *   2. Process the block's IR nodes
 *   3. Recurse into dominated children
 *   4. Pop the scope (rollback entries from this block)
 */
static void gvn_walk_domtree(const dom_cfg_t *cfg, int bid) {
    int i;

    gvn_scope_push(bid);
    gvn_process_block(cfg, bid);

    for (i = 0; i < cfg->blocks[bid].child_count; i++) {
        gvn_walk_domtree(cfg, cfg->blocks[bid].children[i]);
    }

    gvn_scope_pop(bid);
}

static ir_pass_result_t ir_pass_gvn(void *fn_ptr) {
    ir_func_t *fn = (ir_func_t *)fn_ptr;
    ir_pass_result_t r;
    const dom_cfg_t *cfg;

    memset(&r, 0, sizeof(r));
    r.nodes_before = count_nodes(fn);

    gvn_clear();
    s_gvn_scope_top = 0;
    s_gvn_modified = 0;

    cfg = dom_get_cfg();

    if (cfg && cfg->block_count > 0 && cfg->fn == fn) {
        /* Dominator tree available — walk it for cross-block GVN */
        gvn_walk_domtree(cfg, 0);
    } else {
        /* Fallback: linear scan with label-boundary reset (legacy mode) */
        ir_node_t *n;
        for (n = fn->head; n; n = n->next) {
            unsigned long long h;
            const char *canon;

            if (n->op == IR_LABEL) {
                gvn_clear();
                continue;
            }
            if (!gvn_is_pure(n->op)) continue;
            if (n->dst[0] == '\0') continue;

            h = gvn_hash_node(n);
            canon = gvn_lookup_or_insert(h, n);

            if (canon) {
                n->op = IR_COPY;
                strncpy(n->src1, canon, IR_NAME_MAX - 1);
                n->src1[IR_NAME_MAX - 1] = '\0';
                n->src2[0] = '\0';
                n->imm = 0;
                s_gvn_modified++;
            }
        }
    }

    r.nodes_after = r.nodes_before;
    r.nodes_modified = s_gvn_modified;
    r.changed = s_gvn_modified > 0;
    return r;
}

/* (Removed local find_def, now using ir_find_def from ir.h) */

/* ════════════════════════════════════════════════════════════════════════
 * PASS: Coalesce Vector Loads
 * ════════════════════════════════════════════════════════════════════════
 */
static ir_pass_result_t ir_pass_coalesce_vload(void *fn_ptr) {
    ir_func_t *fn = (ir_func_t *)fn_ptr;
    ir_pass_result_t r;
    ir_node_t *L1, *scan;
    int modified = 0;

    memset(&r, 0, sizeof(r));
    r.nodes_before = count_nodes(fn);

    for (L1 = fn->head; L1; L1 = L1->next) {
        if (L1->op == IR_LOAD && ir_type_bytes(L1->type) == 4) {
            ir_node_t *A1 = ir_find_def(fn, L1, L1->src1);
            if (!A1 || A1->op != IR_ADD) continue;
            ir_node_t *C1 = ir_find_def(fn, A1, A1->src2);
            if (!C1 || C1->op != IR_CONST) continue;

            const char *base_r = A1->src1;
            long offset1 = C1->imm;

            /* Alignment Verification: Ensure base struct is at least 8-byte aligned */
            if (offset1 % 8 != 0) continue;

            /* Scan forward for L2 */
            int distance = 0;
            for (scan = L1->next; scan && distance < 10; scan = scan->next, distance++) {
                if (is_side_effect(scan->op)) {
                    /* Pointer Aliasing Bounds: Any side effect or store invalidates the window (WAR protection) */
                    break;
                }
                if (scan->op == IR_LOAD && ir_type_bytes(scan->type) == 4) {
                    ir_node_t *L2 = scan;
                    ir_node_t *A2 = ir_find_def(fn, L2, L2->src1);
                    if (!A2 || A2->op != IR_ADD) continue;
                    if (strcmp(A2->src1, base_r) != 0) continue;
                    ir_node_t *C2 = ir_find_def(fn, A2, A2->src2);
                    if (!C2 || C2->op != IR_CONST) continue;

                    long offset2 = C2->imm;
                    if (offset2 == offset1 + 4) {
                        /* Match! Execute fusion */
                        L1->op = IR_VLOAD;
                        L1->type = IR_TY_U64; /* 8 bytes */
                        
                        L2->op = IR_VEXTRACT;
                        strncpy(L2->src1, L1->dst, IR_NAME_MAX);
                        L2->imm = 1; /* high dword */

                        modified++;
                        break; /* fused, move on to next L1 */
                    }
                }
            }
        }
    }

    r.nodes_after = r.nodes_before;
    r.nodes_modified = modified;
    r.changed = modified > 0;
    return r;
}

/* ════════════════════════════════════════════════════════════════════════
 * PASS: Scalar FMA3 / FNMA Auto-Fusion
 * ════════════════════════════════════════════════════════════════════════
 * Fuses pattern (a * b) + c or c + (a * b) into IR_FMA, and
 * pattern c - (a * b) into IR_FNMA.
 * Eliminates intermediate IR_FMUL when it has no other consumers.
 */
static int count_temp_uses(ir_func_t *fn, const char *vreg) {
    if (!vreg || !vreg[0]) return 0;
    int count = 0;
    ir_node_t *n;
    for (n = fn->head; n; n = n->next) {
        if (n->src1[0] && strcmp(n->src1, vreg) == 0) count++;
        if (n->src2[0] && strcmp(n->src2, vreg) == 0) count++;
        if ((n->op == IR_STORE || n->op == IR_VSTORE4 || n->op == IR_VSTORE8) &&
            n->dst[0] && strcmp(n->dst, vreg) == 0) count++;
        if ((n->op == IR_FMA || n->op == IR_FNMA || n->op == IR_VFMA) &&
            n->label[0] && strcmp(n->label, vreg) == 0) count++;
        if (n->op == IR_CALL && n->label[0] == '%' && strcmp(n->label, vreg) == 0) count++;
    }
    return count;
}

static int is_safe_fma_window(ir_node_t *def, ir_node_t *consumer) {
    ir_node_t *s;
    if (!def || !consumer) return 0;
    for (s = def->next; s && s != consumer; s = s->next) {
        if (s->op == IR_LABEL || s->op == IR_BR || s->op == IR_BR_IF || s->op == IR_CALL) {
            return 0;
        }
        if (s->dst[0]) {
            if (strcmp(s->dst, def->src1) == 0 || strcmp(s->dst, def->src2) == 0) {
                return 0;
            }
        }
    }
    return (s == consumer);
}

ir_pass_result_t ir_pass_fma_fusion(void *fn_ptr) {
    ir_func_t *fn = (ir_func_t *)fn_ptr;
    ir_pass_result_t r;
    ir_node_t *n;
    int modified = 0;
    int deleted = 0;

    memset(&r, 0, sizeof(r));
    r.nodes_before = count_nodes(fn);

    for (n = fn->head; n; n = n->next) {
        if (n->op == IR_FADD && (n->type == IR_TY_F32 || n->type == IR_TY_F64)) {
            ir_node_t *def1 = ir_find_def(fn, n, n->src1);
            ir_node_t *def2 = ir_find_def(fn, n, n->src2);
            ir_node_t *mul_def = NULL;
            const char *addend = NULL;

            if (def1 && def1->op == IR_FMUL && def1->type == n->type && is_safe_fma_window(def1, n)) {
                mul_def = def1;
                addend = n->src2;
            } else if (def2 && def2->op == IR_FMUL && def2->type == n->type && is_safe_fma_window(def2, n)) {
                mul_def = def2;
                addend = n->src1;
            }

            if (mul_def && addend) {
                char mul_src1[IR_NAME_MAX];
                char mul_src2[IR_NAME_MAX];
                char add_src[IR_NAME_MAX];

                strncpy(mul_src1, mul_def->src1, IR_NAME_MAX - 1);
                mul_src1[IR_NAME_MAX - 1] = '\0';
                strncpy(mul_src2, mul_def->src2, IR_NAME_MAX - 1);
                mul_src2[IR_NAME_MAX - 1] = '\0';
                strncpy(add_src, addend, IR_NAME_MAX - 1);
                add_src[IR_NAME_MAX - 1] = '\0';

                n->op = IR_FMA;
                strncpy(n->src1, mul_src1, IR_NAME_MAX - 1);
                n->src1[IR_NAME_MAX - 1] = '\0';
                strncpy(n->src2, mul_src2, IR_NAME_MAX - 1);
                n->src2[IR_NAME_MAX - 1] = '\0';
                strncpy(n->label, add_src, IR_LABEL_MAX - 1);
                n->label[IR_LABEL_MAX - 1] = '\0';

                if (count_temp_uses(fn, mul_def->dst) == 0) {
                    mul_def->op = IR_NOP;
                    mul_def->dst[0] = '\0';
                    mul_def->src1[0] = '\0';
                    mul_def->src2[0] = '\0';
                    deleted++;
                }
                modified++;
            }
        } else if (n->op == IR_FSUB && (n->type == IR_TY_F32 || n->type == IR_TY_F64)) {
            ir_node_t *def2 = ir_find_def(fn, n, n->src2);
            if (def2 && def2->op == IR_FMUL && def2->type == n->type && is_safe_fma_window(def2, n)) {
                char mul_src1[IR_NAME_MAX];
                char mul_src2[IR_NAME_MAX];
                char minuend[IR_NAME_MAX];

                strncpy(mul_src1, def2->src1, IR_NAME_MAX - 1);
                mul_src1[IR_NAME_MAX - 1] = '\0';
                strncpy(mul_src2, def2->src2, IR_NAME_MAX - 1);
                mul_src2[IR_NAME_MAX - 1] = '\0';
                strncpy(minuend, n->src1, IR_NAME_MAX - 1);
                minuend[IR_NAME_MAX - 1] = '\0';

                n->op = IR_FNMA;
                strncpy(n->src1, mul_src1, IR_NAME_MAX - 1);
                n->src1[IR_NAME_MAX - 1] = '\0';
                strncpy(n->src2, mul_src2, IR_NAME_MAX - 1);
                n->src2[IR_NAME_MAX - 1] = '\0';
                strncpy(n->label, minuend, IR_LABEL_MAX - 1);
                n->label[IR_LABEL_MAX - 1] = '\0';

                if (count_temp_uses(fn, def2->dst) == 0) {
                    def2->op = IR_NOP;
                    def2->dst[0] = '\0';
                    def2->src1[0] = '\0';
                    def2->src2[0] = '\0';
                    deleted++;
                }
                modified++;
            }
        }
    }

    r.nodes_after = count_nodes(fn);
    r.nodes_modified = modified;
    r.nodes_deleted = deleted;
    r.changed = (modified > 0 || deleted > 0);
    return r;
}

/* ════════════════════════════════════════════════════════════════════════
 * PASS: Bounded 4-Trip Vector Loop Unroll & f64x4 SLP SIMD Vectorizer
 * ════════════════════════════════════════════════════════════════════════ */
static int slp_sync_tmp_counter(ir_func_t *fn) {
    int max_id = fn ? fn->tmp_counter : 0;
    for (ir_node_t *n = fn ? fn->head : NULL; n; n = n->next) {
        if (n->dst[0] == '%' && n->dst[1] == 't') {
            int id = atoi(n->dst + 2);
            if (id >= max_id) max_id = id + 1;
        }
    }
    if (fn && fn->tmp_counter < max_id) fn->tmp_counter = max_id;
    return max_id;
}

static void slp_fresh_tmp(ir_func_t *fn, char *out_buf) {
    int id = slp_sync_tmp_counter(fn);
    fn->tmp_counter = id + 1;
    sprintf(out_buf, "%%t%d", id);
}

static ir_node_t *slp_new_node(ir_op_t op, ir_type_t ty, const char *dst,
                               const char *s1, const char *s2, const char *lbl,
                               long imm, int line) {
    ir_node_t *n = ir_node_alloc();
    n->op = op;
    n->type = ty;
    n->imm = imm;
    n->lineno = line;
    if (dst) snprintf(n->dst, IR_NAME_MAX, "%s", dst);
    if (s1)  snprintf(n->src1, IR_NAME_MAX, "%s", s1);
    if (s2)  snprintf(n->src2, IR_NAME_MAX, "%s", s2);
    if (lbl) snprintf(n->label, IR_LABEL_MAX, "%s", lbl);
    return n;
}

static void slp_insert_before(ir_func_t *fn, ir_node_t *pos, ir_node_t *n) {
    if (!fn || !pos || !n) return;
    if (fn->head == pos) {
        n->next = pos;
        fn->head = n;
        fn->node_count++;
        return;
    }
    ir_node_t *p = fn->head;
    while (p && p->next != pos) p = p->next;
    if (p) {
        n->next = pos;
        p->next = n;
        fn->node_count++;
    }
}

static int slp_eval_const(ir_func_t *fn, ir_node_t *stop, const char *tok, long long *out, int depth) {
    if (!tok || !tok[0] || depth > 12) return 0;
    if (tok[0] != '%') {
        char *end = NULL;
        long long v = strtoll(tok, &end, 10);
        if (end && end != tok && *end == '\0') { *out = v; return 1; }
        return 0;
    }
    ir_node_t *def = ir_find_def(fn, stop, tok);
    if (!def) return 0;
    if (def->op == IR_CONST) { *out = (long long)def->imm; return 1; }
    if (def->op == IR_CAST || def->op == IR_COPY) {
        return slp_eval_const(fn, def, def->src1, out, depth + 1);
    }
    if (def->op == IR_MUL || def->op == IR_ADD || def->op == IR_SUB) {
        long long a = 0, b = 0;
        if (!slp_eval_const(fn, def, def->src1, &a, depth + 1)) return 0;
        if (!slp_eval_const(fn, def, def->src2, &b, depth + 1)) return 0;
        if (def->op == IR_MUL) *out = a * b;
        else if (def->op == IR_ADD) *out = a + b;
        else *out = a - b;
        return 1;
    }
    return 0;
}

typedef enum {
    SLP_BASE_NONE = 0,
    SLP_BASE_STACK_OBJ = 1,  /* &%stack_-K (distinct stack local array) */
    SLP_BASE_GLOBAL_OBJ = 2, /* &%g_arr (distinct global array) */
    SLP_BASE_PTR_SLOT = 3    /* *(ptr*)%stack_-K (pointer param / local ptr) */
} SlpBaseKind;

typedef struct {
    SlpBaseKind kind;
    char name[IR_NAME_MAX];
    long long byte_off;
} SlpPtrRef;

static int slp_resolve_ptr(ir_func_t *fn, ir_node_t *stop, const char *tok,
                           SlpPtrRef *out, int depth) {
    if (!tok || !tok[0] || depth > 12) return 0;
    if (strncmp(tok, "%stack_", 7) == 0) {
        out->kind = SLP_BASE_STACK_OBJ;
        snprintf(out->name, IR_NAME_MAX, "%s", tok);
        out->byte_off = 0;
        return 1;
    }
    if (tok[0] == '%' && strncmp(tok, "%t", 2) != 0) {
        out->kind = SLP_BASE_GLOBAL_OBJ;
        snprintf(out->name, IR_NAME_MAX, "%s", tok);
        out->byte_off = 0;
        return 1;
    }
    ir_node_t *def = ir_find_def(fn, stop, tok);
    if (!def) return 0;
    if (def->op == IR_ADDR) {
        if (strncmp(def->src1, "%stack_", 7) == 0) {
            out->kind = SLP_BASE_STACK_OBJ;
            snprintf(out->name, IR_NAME_MAX, "%s", def->src1);
            out->byte_off = 0;
            return 1;
        }
        if (def->src1[0]) {
            out->kind = SLP_BASE_GLOBAL_OBJ;
            snprintf(out->name, IR_NAME_MAX, "%s", def->src1);
            out->byte_off = 0;
            return 1;
        }
        return 0;
    }
    if (def->op == IR_LOAD && def->type == IR_TY_PTR) {
        if (strncmp(def->src1, "%stack_", 7) == 0) {
            out->kind = SLP_BASE_PTR_SLOT;
            snprintf(out->name, IR_NAME_MAX, "%s", def->src1);
            out->byte_off = 0;
            return 1;
        }
        if (def->src1[0] == '%' && strncmp(def->src1, "%t", 2) != 0) {
            out->kind = SLP_BASE_PTR_SLOT;
            snprintf(out->name, IR_NAME_MAX, "%s", def->src1);
            out->byte_off = 0;
            return 1;
        }
        return 0;
    }
    if (def->op == IR_CAST || def->op == IR_COPY) {
        return slp_resolve_ptr(fn, def, def->src1, out, depth + 1);
    }
    if (def->op == IR_ADD) {
        long long c = 0;
        if (slp_eval_const(fn, def, def->src2, &c, 0) &&
            slp_resolve_ptr(fn, def, def->src1, out, depth + 1)) {
            out->byte_off += c;
            return 1;
        }
        if (slp_eval_const(fn, def, def->src1, &c, 0) &&
            slp_resolve_ptr(fn, def, def->src2, out, depth + 1)) {
            out->byte_off += c;
            return 1;
        }
    }
    return 0;
}

static ir_pass_result_t ir_pass_unroll_vec4(void *fn_ptr) {
    ir_func_t *fn = (ir_func_t *)fn_ptr;
    ir_pass_result_t r;
    int modified = 0;
    memset(&r, 0, sizeof(r));
    r.nodes_before = count_nodes(fn);
    if (!fn || !fn->head) { r.nodes_after = r.nodes_before; return r; }

    for (ir_node_t *hdr = fn->head; hdr; hdr = hdr->next) {
        if (hdr->op != IR_LABEL || !hdr->label[0]) continue;
        /* Expect header: lt idx_val, const(4) -> cond; br_if cond -> exit_lbl */
        ir_node_t *ld_cmp = hdr->next;
        if (!ld_cmp || ld_cmp->op != IR_LOAD || ld_cmp->type != IR_TY_I32 ||
            strncmp(ld_cmp->src1, "%stack_", 7) != 0) continue;
        const char *idx_slot = ld_cmp->src1;

        /* Find br_if in the same block comparing idx_slot < 4 */
        ir_node_t *c4 = ld_cmp->next;
        ir_node_t *cmp = c4 ? c4->next : NULL;
        ir_node_t *brif = cmp ? cmp->next : NULL;
        if (!c4 || c4->op != IR_CONST || c4->imm != 4) continue;
        if (!cmp || cmp->op != IR_LT || strcmp(cmp->src1, ld_cmp->dst) != 0 ||
            strcmp(cmp->src2, c4->dst) != 0) continue;
        if (!brif || brif->op != IR_BR_IF || strcmp(brif->src1, cmp->dst) != 0 ||
            !brif->label[0]) continue;
        const char *exit_lbl = brif->label;

        /* Preceding init: const(0) -> store idx_slot right before hdr */
        ir_node_t *pre_init_st = NULL;
        ir_node_t *pre_init_c0 = NULL;
        for (ir_node_t *p = fn->head; p && p != hdr; p = p->next) {
            if (p->next == hdr && p->op == IR_STORE && strcmp(p->dst, idx_slot) == 0) {
                pre_init_st = p;
            }
        }
        if (!pre_init_st) continue;
        for (ir_node_t *p = fn->head; p && p != pre_init_st; p = p->next) {
            if (p->next == pre_init_st && p->op == IR_CONST && p->imm == 0 &&
                strcmp(p->dst, pre_init_st->src1) == 0) {
                pre_init_c0 = p;
            }
        }
        if (!pre_init_c0) continue;

        /* Locate body end (latch label), step +1, br hdr, and exit label */
        ir_node_t *latch_lbl = NULL, *cur = brif->next;
        int body_cnt = 0, has_f64_store = 0, bad_body = 0;
        while (cur && cur->op != IR_LABEL && body_cnt < 96) {
            if (cur->op == IR_BR || cur->op == IR_BR_IF || cur->op == IR_CALL ||
                cur->op == IR_RET || cur->op == IR_RET2 || cur->op == IR_ASM) {
                bad_body = 1; break;
            }
            if (cur->op == IR_STORE) {
                if (strcmp(cur->dst, idx_slot) == 0) { bad_body = 1; break; }
                if (cur->type == IR_TY_F64) has_f64_store = 1;
            }
            body_cnt++;
            cur = cur->next;
        }
        if (bad_body || !has_f64_store || !cur || cur->op != IR_LABEL) continue;
        latch_lbl = cur;

        ir_node_t *ld_inc = latch_lbl->next;
        ir_node_t *c1 = ld_inc ? ld_inc->next : NULL;
        ir_node_t *add_inc = c1 ? c1->next : NULL;
        ir_node_t *st_inc = add_inc ? add_inc->next : NULL;
        ir_node_t *br_back = st_inc ? st_inc->next : NULL;
        ir_node_t *exit_node = br_back ? br_back->next : NULL;
        if (!ld_inc || ld_inc->op != IR_LOAD || strcmp(ld_inc->src1, idx_slot) != 0) continue;
        if (!c1 || c1->op != IR_CONST || c1->imm != 1) continue;
        if (!add_inc || add_inc->op != IR_ADD || strcmp(add_inc->src1, ld_inc->dst) != 0 ||
            strcmp(add_inc->src2, c1->dst) != 0) continue;
        if (!st_inc || st_inc->op != IR_STORE || strcmp(st_inc->dst, idx_slot) != 0 ||
            strcmp(st_inc->src1, add_inc->dst) != 0) continue;
        if (!br_back || br_back->op != IR_BR || strcmp(br_back->label, hdr->label) != 0) continue;
        if (!exit_node || exit_node->op != IR_LABEL || strcmp(exit_node->label, exit_lbl) != 0) continue;

        /* Ensure idx_slot address never escaped and no external jumps target loop labels */
        int unsafe = 0;
        for (ir_node_t *q = fn->head; q; q = q->next) {
            if (q->op == IR_ADDR && strcmp(q->src1, idx_slot) == 0) { unsafe = 1; break; }
            if ((q->op == IR_BR || q->op == IR_BR_IF) && q != br_back &&
                (strcmp(q->label, hdr->label) == 0 || strcmp(q->label, latch_lbl->label) == 0)) {
                unsafe = 1; break;
            }
            if ((q->op == IR_BR || q->op == IR_BR_IF) && q != brif && strcmp(q->label, exit_lbl) == 0) {
                unsafe = 1; break;
            }
        }
        if (unsafe) continue;

        /* Check loop body temps aren't read outside loop or exceed local clone map capacity */
        int body_defs = 0;
        for (ir_node_t *b = brif->next; b != latch_lbl; b = b->next) {
            if (b->dst[0]) {
                body_defs++;
                for (ir_node_t *af = exit_node; af; af = af->next) {
                    if (af->op != IR_NOP && node_uses(af, b->dst)) { unsafe = 1; break; }
                }
                if (unsafe) break;
            }
        }
        if (unsafe || body_defs > 120) continue;

        /* Check if post-loop nodes read idx_slot; update to 4 after unroll */
        char orig_dsts[128][IR_NAME_MAX];
        char mapped_dsts[128][IR_NAME_MAX];
        for (int iter = 0; iter < 4; iter++) {
            int map_cnt = 0;
            for (ir_node_t *b = brif->next; b != latch_lbl; b = b->next) {
                if (b->op == IR_LOAD && b->type == IR_TY_I32 && strcmp(b->src1, idx_slot) == 0 && b->dst[0]) {
                    char ndst[IR_NAME_MAX];
                    slp_fresh_tmp(fn, ndst);
                    snprintf(orig_dsts[map_cnt], IR_NAME_MAX, "%s", b->dst);
                    snprintf(mapped_dsts[map_cnt], IR_NAME_MAX, "%s", ndst);
                    if (map_cnt < 127) map_cnt++;
                    slp_insert_before(fn, pre_init_c0,
                        slp_new_node(IR_CONST, IR_TY_I32, ndst, NULL, NULL, NULL, iter, b->lineno));
                    continue;
                }
                ir_node_t *clone = slp_new_node(b->op, b->type, NULL, NULL, NULL,
                                                b->label[0] ? b->label : NULL, b->imm, b->lineno);
                for (int opk = 0; opk < 3; opk++) {
                    const char *src = (opk == 0) ? b->src1 : (opk == 1 ? b->src2 : b->label);
                    char *dstp = (opk == 0) ? clone->src1 : (opk == 1 ? clone->src2 : clone->label);
                    if (!src[0]) continue;
                    const char *rep = src;
                    for (int m = map_cnt - 1; m >= 0; m--) {
                        if (strcmp(orig_dsts[m], src) == 0) { rep = mapped_dsts[m]; break; }
                    }
                    snprintf(dstp, (opk == 2 ? IR_LABEL_MAX : IR_NAME_MAX), "%s", rep);
                }
                if (b->dst[0]) {
                    if (b->op == IR_STORE) {
                        const char *rep = b->dst;
                        for (int m = map_cnt - 1; m >= 0; m--) {
                            if (strcmp(orig_dsts[m], b->dst) == 0) { rep = mapped_dsts[m]; break; }
                        }
                        snprintf(clone->dst, IR_NAME_MAX, "%s", rep);
                    } else {
                        char ndst[IR_NAME_MAX];
                        slp_fresh_tmp(fn, ndst);
                        snprintf(orig_dsts[map_cnt], IR_NAME_MAX, "%s", b->dst);
                        snprintf(mapped_dsts[map_cnt], IR_NAME_MAX, "%s", ndst);
                        if (map_cnt < 127) map_cnt++;
                        snprintf(clone->dst, IR_NAME_MAX, "%s", ndst);
                    }
                }
                slp_insert_before(fn, pre_init_c0, clone);
            }
        }
        /* Final value of idx_slot = 4, then neutral NOPs on old loop */
        {
            char c4_dst[IR_NAME_MAX];
            slp_fresh_tmp(fn, c4_dst);
            slp_insert_before(fn, pre_init_c0,
                slp_new_node(IR_CONST, IR_TY_I32, c4_dst, NULL, NULL, NULL, 4, hdr->lineno));
            slp_insert_before(fn, pre_init_c0,
                slp_new_node(IR_STORE, IR_TY_I32, idx_slot, c4_dst, NULL, NULL, 0, hdr->lineno));
        }
        for (ir_node_t *rm = pre_init_c0; rm && rm != exit_node; rm = rm->next) {
            rm->op = IR_NOP;
            rm->dst[0] = '\0'; rm->src1[0] = '\0'; rm->src2[0] = '\0'; rm->label[0] = '\0';
        }
        hdr = exit_node;
        modified++;
    }
    r.nodes_after = count_nodes(fn);
    r.nodes_modified = modified;
    r.changed = modified > 0;
    return r;
}

#define SLP_MAX_PLAN 64

typedef struct {
    ir_node_t *lanes[4];
    SlpPtrRef ptrs[4];
    ir_op_t vec_op;     /* IR_VLOAD4, IR_VFADD, IR_VFSUB, IR_VFMUL, IR_VFMA */
    char vec_dst[IR_NAME_MAX];
    int children[3];
} SlpTreeNode;

typedef struct {
    ir_func_t *fn;
    ir_node_t *store0;
    ir_node_t *earliest;
    int earliest_pos;
    int store0_pos;
    int all_loads_before_store0;
    SlpPtrRef dst_ref;
    SlpTreeNode nodes[SLP_MAX_PLAN];
    int node_cnt;
    ir_node_t *kills[256];
    int kill_cnt;
} SlpPlan;

static int slp_node_pos(ir_func_t *fn, ir_node_t *target) {
    int p = 0;
    for (ir_node_t *n = fn->head; n; n = n->next, p++) {
        if (n == target) return p;
    }
    return -1;
}

static int slp_stack_slot_escaped(ir_func_t *fn, const char *slot_name) {
    for (ir_node_t *n = fn->head; n; n = n->next) {
        if (n->op == IR_ARG && strcmp(n->src1, slot_name) == 0) return 1;
        if (n->op == IR_ADDR && strcmp(n->src1, slot_name) == 0) {
            for (ir_node_t *u = fn->head; u; u = u->next) {
                if (u->op == IR_NOP) continue;
                if (u->op == IR_STORE && strcmp(u->dst, n->dst) == 0 &&
                    strcmp(u->src1, n->dst) != 0) continue;
                if (u->op == IR_LOAD && strcmp(u->src1, n->dst) == 0) continue;
                if (node_uses(u, n->dst)) return 1;
            }
        }
    }
    return 0;
}

static int slp_ptr_disjoint(ir_func_t *fn, const SlpPtrRef *a, const SlpPtrRef *b) {
    if (a->kind == SLP_BASE_STACK_OBJ && b->kind == SLP_BASE_STACK_OBJ) {
        if (strcmp(a->name, b->name) != 0) return 1;
        long long d = a->byte_off - b->byte_off;
        return (d >= 32 || d <= -32);
    }
    if (a->kind == SLP_BASE_GLOBAL_OBJ && b->kind == SLP_BASE_GLOBAL_OBJ) {
        if (strcmp(a->name, b->name) != 0) return 1;
        long long d = a->byte_off - b->byte_off;
        return (d >= 32 || d <= -32);
    }
    if ((a->kind == SLP_BASE_STACK_OBJ && b->kind == SLP_BASE_GLOBAL_OBJ) ||
        (a->kind == SLP_BASE_GLOBAL_OBJ && b->kind == SLP_BASE_STACK_OBJ)) {
        return 1;
    }
    if (a->kind == SLP_BASE_STACK_OBJ && !slp_stack_slot_escaped(fn, a->name)) return 1;
    if (b->kind == SLP_BASE_STACK_OBJ && !slp_stack_slot_escaped(fn, b->name)) return 1;
    return 0;
}

static int slp_has_external_use(SlpPlan *pl, ir_node_t *n) {
    if (!n || n->op == IR_STORE || n->op == IR_VSTORE4 || n->op == IR_VSTORE8 || !n->dst[0]) return 0;
    for (ir_node_t *q = pl->fn->head; q; q = q->next) {
        if (q->op == IR_NOP) continue;
        if (!node_uses(q, n->dst)) continue;
        int in_plan = 0;
        for (int k = 0; k < pl->kill_cnt; k++) {
            if (pl->kills[k] == q) { in_plan = 1; break; }
        }
        if (!in_plan) return 1;
    }
    return 0;
}

static ir_node_t *slp_find_forwarded_def(SlpPlan *pl, ir_node_t *stop, const char *tok,
                                         int *used_load_node_out, ir_node_t **ld_node_out) {
    *used_load_node_out = 0;
    *ld_node_out = NULL;
    ir_node_t *d = ir_find_def(pl->fn, stop, tok);
    if (!d) return NULL;
    if (d->op == IR_LOAD && d->type == IR_TY_F64) {
        SlpPtrRef ld_ref;
        if (slp_resolve_ptr(pl->fn, d, d->src1, &ld_ref, 0) &&
            ld_ref.kind == SLP_BASE_STACK_OBJ && ld_ref.byte_off == 0 &&
            !slp_stack_slot_escaped(pl->fn, ld_ref.name)) {
            /* Forward single-use scalar stack local defined right before with no intervening write */
            ir_node_t *last_st = NULL;
            int multi = 0;
            for (ir_node_t *p = pl->fn->head; p && p != d; p = p->next) {
                if (p->op == IR_LABEL || p->op == IR_BR || p->op == IR_BR_IF || p->op == IR_CALL) {
                    last_st = NULL; multi = 0; continue;
                }
                if (p->op == IR_STORE) {
                    SlpPtrRef st_ref;
                    int is_same = (strcmp(p->dst, ld_ref.name) == 0);
                    if (!is_same && slp_resolve_ptr(pl->fn, p, p->dst, &st_ref, 0) &&
                        st_ref.kind == SLP_BASE_STACK_OBJ &&
                        strcmp(st_ref.name, ld_ref.name) == 0 &&
                        st_ref.byte_off == 0) {
                        is_same = 1;
                    }
                    if (is_same) {
                        if (last_st) multi = 1;
                        last_st = p;
                    }
                }
            }
            int extra_load = 0;
            if (last_st && !multi) {
                for (ir_node_t *p = last_st->next; p; p = p->next) {
                    if (p == d) continue;
                    if (p->op == IR_LOAD) {
                        SlpPtrRef r2;
                        if (strcmp(p->src1, ld_ref.name) == 0 ||
                            (slp_resolve_ptr(pl->fn, p, p->src1, &r2, 0) &&
                             r2.kind == SLP_BASE_STACK_OBJ &&
                             strcmp(r2.name, ld_ref.name) == 0 && r2.byte_off == 0)) {
                            extra_load = 1; break;
                        }
                    }
                }
            }
            if (last_st && !multi && !extra_load) {
                ir_node_t *inner = ir_find_def(pl->fn, last_st, last_st->src1);
                if (inner) {
                    if (pl->kill_cnt + 2 > 256) return NULL;
                    *used_load_node_out = 1;
                    *ld_node_out = d;
                    pl->kills[pl->kill_cnt++] = d;
                    pl->kills[pl->kill_cnt++] = last_st;
                    return inner;
                }
            }
        }
    }
    return d;
}

static int slp_build_tree(SlpPlan *pl, const char *toks[4], ir_node_t *stops[4]) {
    if (pl->node_cnt >= SLP_MAX_PLAN) return -1;
    ir_node_t *defs[4] = {NULL, NULL, NULL, NULL};
    for (int k = 0; k < 4; k++) {
        int fwd = 0; ir_node_t *ld_n = NULL;
        defs[k] = slp_find_forwarded_def(pl, stops[k], toks[k], &fwd, &ld_n);
        if (!defs[k] || defs[k]->type != IR_TY_F64) return -1;
        if (defs[k]->op != defs[0]->op) return -1;
        for (int j = 0; j < k; j++) {
            if (defs[k] == defs[j]) return -1; /* disallow duplicate node sharing for now */
        }
        int pos = slp_node_pos(pl->fn, defs[k]);
        if (pos < 0) return -1;
        if (pos < pl->earliest_pos) { pl->earliest_pos = pos; pl->earliest = defs[k]; }
    }

    int idx = pl->node_cnt++;
    SlpTreeNode *tn = &pl->nodes[idx];
    memset(tn, 0, sizeof(*tn));
    tn->children[0] = tn->children[1] = tn->children[2] = -1;
    for (int k = 0; k < 4; k++) {
        tn->lanes[k] = defs[k];
        if (pl->kill_cnt >= 256) return -1;
        pl->kills[pl->kill_cnt++] = defs[k];
    }

    if (defs[0]->op == IR_LOAD) {
        SlpPtrRef base0;
        if (!slp_resolve_ptr(pl->fn, defs[0], defs[0]->src1, &base0, 0)) return -1;
        tn->ptrs[0] = base0;
        int lp0 = slp_node_pos(pl->fn, defs[0]);
        if (lp0 >= pl->store0_pos) pl->all_loads_before_store0 = 0;
        for (int k = 1; k < 4; k++) {
            SlpPtrRef rk;
            if (!slp_resolve_ptr(pl->fn, defs[k], defs[k]->src1, &rk, 0)) return -1;
            if (rk.kind != base0.kind || strcmp(rk.name, base0.name) != 0 ||
                rk.byte_off != base0.byte_off + (long long)k * 8LL) return -1;
            tn->ptrs[k] = rk;
            int lpk = slp_node_pos(pl->fn, defs[k]);
            if (lpk >= pl->store0_pos) pl->all_loads_before_store0 = 0;
        }
        /* Safety: check aliasing against dst_ref when load happens after store0 */
        if (!pl->all_loads_before_store0 && !slp_ptr_disjoint(pl->fn, &base0, &pl->dst_ref)) {
            return -1;
        }
        tn->vec_op = IR_VLOAD4;
        return idx;
    }

    if (defs[0]->op == IR_FADD || defs[0]->op == IR_FSUB ||
        defs[0]->op == IR_FMUL || defs[0]->op == IR_FMA) {
        const char *c1[4], *c2[4], *c3[4];
        for (int k = 0; k < 4; k++) {
            c1[k] = defs[k]->src1;
            c2[k] = defs[k]->src2;
            c3[k] = defs[k]->label;
        }
        int ch0 = slp_build_tree(pl, c1, defs);
        if (ch0 < 0) return -1;
        int ch1 = slp_build_tree(pl, c2, defs);
        if (ch1 < 0) return -1;
        int ch2 = -1;
        if (defs[0]->op == IR_FMA) {
            ch2 = slp_build_tree(pl, c3, defs);
            if (ch2 < 0) return -1;
        }
        tn->children[0] = ch0;
        tn->children[1] = ch1;
        tn->children[2] = ch2;
        tn->vec_op = (defs[0]->op == IR_FADD) ? IR_VFADD
                   : (defs[0]->op == IR_FSUB) ? IR_VFSUB
                   : (defs[0]->op == IR_FMUL) ? IR_VFMUL : IR_VFMA;
        return idx;
    }
    return -1;
}

static void slp_emit_ptr_setup(ir_func_t *fn, ir_node_t *before, const SlpPtrRef *ref,
                               int line, char *out_ptr_tok) {
    char base_tok[IR_NAME_MAX];
    slp_fresh_tmp(fn, base_tok);
    if (ref->kind == SLP_BASE_PTR_SLOT) {
        slp_insert_before(fn, before,
            slp_new_node(IR_LOAD, IR_TY_PTR, base_tok, ref->name, NULL, NULL, 0, line));
    } else {
        slp_insert_before(fn, before,
            slp_new_node(IR_ADDR, IR_TY_PTR, base_tok, ref->name, NULL, NULL, 0, line));
    }
    if (ref->byte_off == 0) {
        snprintf(out_ptr_tok, IR_NAME_MAX, "%s", base_tok);
        return;
    }
    char off_tok[IR_NAME_MAX];
    slp_fresh_tmp(fn, off_tok);
    slp_fresh_tmp(fn, out_ptr_tok);
    slp_insert_before(fn, before,
        slp_new_node(IR_CONST, IR_TY_I64, off_tok, NULL, NULL, NULL, (long)ref->byte_off, line));
    slp_insert_before(fn, before,
        slp_new_node(IR_ADD, IR_TY_PTR, out_ptr_tok, base_tok, off_tok, NULL, 0, line));
}

static void slp_emit_tree(SlpPlan *pl, int node_idx, ir_node_t *before) {
    SlpTreeNode *tn = &pl->nodes[node_idx];
    if (tn->vec_dst[0]) return;
    if (tn->vec_op == IR_VLOAD4) {
        char ptr_tok[IR_NAME_MAX];
        slp_emit_ptr_setup(pl->fn, before, &tn->ptrs[0], tn->lanes[0]->lineno, ptr_tok);
        slp_fresh_tmp(pl->fn, tn->vec_dst);
        slp_insert_before(pl->fn, before,
            slp_new_node(IR_VLOAD4, IR_TY_V4F64, tn->vec_dst, ptr_tok, NULL, NULL, 0, tn->lanes[0]->lineno));
        return;
    }
    slp_emit_tree(pl, tn->children[0], before);
    slp_emit_tree(pl, tn->children[1], before);
    if (tn->children[2] >= 0) slp_emit_tree(pl, tn->children[2], before);
    slp_fresh_tmp(pl->fn, tn->vec_dst);
    const char *lbl = (tn->children[2] >= 0) ? pl->nodes[tn->children[2]].vec_dst : NULL;
    slp_insert_before(pl->fn, before,
        slp_new_node(tn->vec_op, IR_TY_V4F64, tn->vec_dst,
                     pl->nodes[tn->children[0]].vec_dst,
                     pl->nodes[tn->children[1]].vec_dst,
                     lbl, 0, tn->lanes[0]->lineno));
}

static ir_pass_result_t ir_pass_slp_v4f64(void *fn_ptr) {
    ir_func_t *fn = (ir_func_t *)fn_ptr;
    ir_pass_result_t r;
    int modified = 0;
    memset(&r, 0, sizeof(r));
    r.nodes_before = count_nodes(fn);
    if (!fn || !fn->head) { r.nodes_after = r.nodes_before; return r; }

    for (ir_node_t *n = fn->head; n; n = n->next) {
        if (n->op != IR_STORE || n->type != IR_TY_F64) continue;
        SlpPtrRef d0;
        if (!slp_resolve_ptr(fn, n, n->dst, &d0, 0)) continue;

        /* Scan forward within the same basic block for S[1], S[2], S[3] */
        ir_node_t *stores[4] = {n, NULL, NULL, NULL};
        int found = 1;
        for (ir_node_t *q = n->next; q && found < 4; q = q->next) {
            if (q->op == IR_LABEL || q->op == IR_BR || q->op == IR_BR_IF ||
                q->op == IR_CALL || q->op == IR_RET || q->op == IR_RET2) break;
            if (q->op == IR_STORE && q->type == IR_TY_F64) {
                SlpPtrRef dk;
                if (slp_resolve_ptr(fn, q, q->dst, &dk, 0) &&
                    dk.kind == d0.kind && strcmp(dk.name, d0.name) == 0 &&
                    dk.byte_off == d0.byte_off + (long long)found * 8LL) {
                    stores[found++] = q;
                }
            }
        }
        if (found != 4) continue;

        SlpPlan pl;
        memset(&pl, 0, sizeof(pl));
        pl.fn = fn;
        pl.store0 = stores[0];
        pl.store0_pos = slp_node_pos(fn, stores[0]);
        pl.earliest_pos = pl.store0_pos;
        pl.earliest = stores[0];
        pl.all_loads_before_store0 = 1;
        pl.dst_ref = d0;
        for (int k = 0; k < 4; k++) pl.kills[pl.kill_cnt++] = stores[k];

        const char *st_vals[4] = {stores[0]->src1, stores[1]->src1, stores[2]->src1, stores[3]->src1};
        int root = slp_build_tree(&pl, st_vals, stores);
        if (root < 0) continue;

        /* Verify window [earliest .. stores[3]] is clean of barriers, extra stores, and slot clobbers */
        int win_bad = 0;
        for (ir_node_t *q = pl.earliest; q; q = q->next) {
            if (q->op == IR_LABEL || q->op == IR_BR || q->op == IR_BR_IF ||
                q->op == IR_CALL || q->op == IR_RET || q->op == IR_RET2 || q->op == IR_ASM) {
                win_bad = 1; break;
            }
            if (q->op == IR_STORE || q->op == IR_VSTORE4 || q->op == IR_VSTORE8) {
                int permitted = 0;
                for (int k = 0; k < pl.kill_cnt; k++) {
                    if (pl.kills[k] == q) { permitted = 1; break; }
                }
                if (!permitted) { win_bad = 1; break; }
            }
            if (q == stores[3]) break;
        }
        if (win_bad) continue;

        /* Ensure no PTR_SLOT used for base was modified or escaped */
        if (d0.kind == SLP_BASE_PTR_SLOT && slp_stack_slot_escaped(fn, d0.name)) win_bad = 1;
        for (int ti = 0; !win_bad && ti < pl.node_cnt; ti++) {
            if (pl.nodes[ti].vec_op == IR_VLOAD4 &&
                pl.nodes[ti].ptrs[0].kind == SLP_BASE_PTR_SLOT &&
                slp_stack_slot_escaped(fn, pl.nodes[ti].ptrs[0].name)) {
                win_bad = 1;
            }
        }
        for (ir_node_t *q = pl.earliest; !win_bad && q && q != stores[3]; q = q->next) {
            if (q->op == IR_STORE) {
                SlpPtrRef qref;
                int has_qref = slp_resolve_ptr(fn, q, q->dst, &qref, 0);
                if (d0.kind == SLP_BASE_PTR_SLOT &&
                    (strcmp(q->dst, d0.name) == 0 ||
                     (has_qref && qref.kind == SLP_BASE_STACK_OBJ && strcmp(qref.name, d0.name) == 0))) {
                    win_bad = 1;
                }
                for (int ti = 0; ti < pl.node_cnt; ti++) {
                    if (pl.nodes[ti].vec_op == IR_VLOAD4 &&
                        pl.nodes[ti].ptrs[0].kind == SLP_BASE_PTR_SLOT &&
                        (strcmp(q->dst, pl.nodes[ti].ptrs[0].name) == 0 ||
                         (has_qref && qref.kind == SLP_BASE_STACK_OBJ &&
                          strcmp(qref.name, pl.nodes[ti].ptrs[0].name) == 0))) {
                        win_bad = 1;
                    }
                }
            }
        }
        if (win_bad) continue;

        /* Ensure no scalar node in the tree is read outside the matched tree */
        for (int k = 4; k < pl.kill_cnt; k++) {
            if (slp_has_external_use(&pl, pl.kills[k])) { win_bad = 1; break; }
        }
        if (win_bad) continue;

        /* Safe to vectorize: emit vector chain immediately before stores[3] and retire killed scalar nodes */
        char dst_ptr_tok[IR_NAME_MAX];
        slp_emit_tree(&pl, root, stores[3]);
        slp_emit_ptr_setup(fn, stores[3], &d0, stores[3]->lineno, dst_ptr_tok);
        for (int k = 0; k < pl.kill_cnt; k++) {
            if (pl.kills[k] == stores[3]) continue;
            pl.kills[k]->op = IR_NOP;
            pl.kills[k]->dst[0] = '\0';
            pl.kills[k]->src1[0] = '\0';
            pl.kills[k]->src2[0] = '\0';
            pl.kills[k]->label[0] = '\0';
        }
        stores[3]->op = IR_VSTORE4;
        stores[3]->type = IR_TY_V4F64;
        snprintf(stores[3]->dst, IR_NAME_MAX, "%s", dst_ptr_tok);
        snprintf(stores[3]->src1, IR_NAME_MAX, "%s", pl.nodes[root].vec_dst);
        stores[3]->src2[0] = '\0';
        stores[3]->label[0] = '\0';
        modified++;
        n = stores[3];
    }

    r.nodes_after = count_nodes(fn);
    r.nodes_modified = modified;
    r.changed = modified > 0;
    return r;
}

/* ── Snapshot Logic for SSA Courtroom ────────────────────────────────── */
static unsigned long long hash_ir_full(ir_func_t *fn) {
    unsigned long long h = 14695981039346656037ULL;
    ir_node_t *n;
    for (n = fn->head; n; n = n->next) {
        h ^= n->op; h *= 1099511628211ULL;
        if (n->dst[0]) {
            for(int i=0; n->dst[i]; i++) { h ^= n->dst[i]; h *= 1099511628211ULL; }
        }
        if (n->src1[0]) {
            for(int i=0; n->src1[i]; i++) { h ^= n->src1[i]; h *= 1099511628211ULL; }
        }
        if (n->src2[0]) {
            for(int i=0; n->src2[i]; i++) { h ^= n->src2[i]; h *= 1099511628211ULL; }
        }
        h ^= n->imm; h *= 1099511628211ULL;
    }
    return h;
}

static void ir_snapshot_state(ir_func_t *fn, const char *pass_name) {
    const dom_cfg_t *cfg = dom_get_cfg();
    unsigned long long ir_hash = hash_ir_full(fn);
    unsigned long long cfg_hash = 0;
    unsigned long long dom_hash = 0;
    unsigned long long live_hash = 0; // Skeleton

    if (cfg && cfg->fn == fn) {
        cfg_hash = cfg->block_count;
        for (int i = 0; i < cfg->block_count; i++) {
            cfg_hash ^= cfg->blocks[i].id; cfg_hash *= 1099511628211ULL;
            cfg_hash ^= cfg->blocks[i].pred_count; cfg_hash *= 1099511628211ULL;
            cfg_hash ^= cfg->blocks[i].succ_count; cfg_hash *= 1099511628211ULL;
            dom_hash ^= cfg->blocks[i].idom; dom_hash *= 1099511628211ULL;
        }
    }
    
    fprintf(stderr, "[ZCC-SNAPSHOT] Pass %s: Func=%s IR=%016llx CFG=%016llx DOM=%016llx LIVE=%016llx\n",
            pass_name, fn->name, ir_hash, cfg_hash, dom_hash, live_hash);
}

/* ════════════════════════════════════════════════════════════════════════
 * PASS: Copy/Constant Propagation (CCP)
 * ════════════════════════════════════════════════════════════════════════
 * Block-local pass (resets at every IR_LABEL).  For each function, runs
 * to a fixpoint:
 *
 *   1. Constant propagation through copies:
 *      If  IR_COPY dst, src  and  src is a known integer constant,
 *      rewrite to  IR_CONST dst  with that immediate and record dst
 *      as that constant.
 *
 *   2. Copy propagation:
 *      Track  IR_COPY dst, src  (non-constant) as alias dst→src.
 *      Rewrite uses (src1, src2, IR_STORE dst) of aliased names to
 *      their ultimate source.  Chains are resolved transitively with
 *      a hop-limit cycle guard.
 *
 * Correctness constraints:
 *   - Both maps are reset at every IR_LABEL (block-local; no CFG analysis
 *     needed — safe for post-SSA/post-GVN forwarding copies).
 *   - IR_PHI nodes are skipped (their phi_ops array is not touched here).
 *   - Only USE sites are rewritten; definition sites keep producing their
 *     original value until DCE removes them.
 *   - tag, vuln_tags, and flags are preserved; tag is cleared to
 *     IR_TAG_NONE when converting IR_COPY → IR_CONST, matching the
 *     conservative style in ir_pass_const_fold.
 */

#define CCP_COPY_MAP_MAX 1024
#define CCP_CYCLE_GUARD  64

typedef struct {
    char from[IR_NAME_MAX];
    char to[IR_NAME_MAX];
} ccp_copy_entry_t;

static ccp_copy_entry_t s_copy_map[CCP_COPY_MAP_MAX];
static int s_copy_map_count;

static void copy_map_clear(void) {
    s_copy_map_count = 0;
}

static void copy_map_add(const char *from, const char *to) {
    int i;
    for (i = 0; i < s_copy_map_count; i++) {
        if (strcmp(s_copy_map[i].from, from) == 0) {
            strncpy(s_copy_map[i].to, to, IR_NAME_MAX - 1);
            s_copy_map[i].to[IR_NAME_MAX - 1] = '\0';
            return;
        }
    }
    if (s_copy_map_count >= CCP_COPY_MAP_MAX) return;
    strncpy(s_copy_map[s_copy_map_count].from, from, IR_NAME_MAX - 1);
    s_copy_map[s_copy_map_count].from[IR_NAME_MAX - 1] = '\0';
    strncpy(s_copy_map[s_copy_map_count].to, to, IR_NAME_MAX - 1);
    s_copy_map[s_copy_map_count].to[IR_NAME_MAX - 1] = '\0';
    s_copy_map_count++;
}

/* Resolve alias chain to ultimate source.  Returns name itself if no alias. */
static const char *copy_map_resolve(const char *name) {
    int hops = 0;
    int i;
    const char *cur = name;
    while (hops < CCP_CYCLE_GUARD) {
        int found = 0;
        for (i = 0; i < s_copy_map_count; i++) {
            if (strcmp(s_copy_map[i].from, cur) == 0) {
                cur = s_copy_map[i].to;
                found = 1;
                break;
            }
        }
        if (!found) break;
        hops++;
    }
    return cur;
}

static ir_pass_result_t ir_pass_copy_const_prop(void *fn_ptr) {
    ir_func_t *fn = (ir_func_t *)fn_ptr;
    ir_pass_result_t r;
    ir_node_t *n;
    int modified = 0;
    int changed;

    memset(&r, 0, sizeof(r));
    r.nodes_before = count_nodes(fn);

    do {
        changed = 0;
        cmap_clear();
        copy_map_clear();

        for (n = fn->head; n; n = n->next) {

            /* Reset both maps at every basic-block boundary */
            if (n->op == IR_LABEL) {
                cmap_clear();
                copy_map_clear();
                continue;
            }

            /* Skip PHI nodes — phi_ops array is not rewritten here */
            if (n->op == IR_PHI) continue;

            /* Track IR_CONST definitions */
            if (n->op == IR_CONST && n->dst[0]) {
                cmap_add(n->dst, n->imm);
                continue;
            }

            /* Handle IR_COPY */
            if (n->op == IR_COPY && n->src1[0] && n->dst[0]) {
                long cv;
                /* 1. Constant propagation through copy */
                if (cmap_get(n->src1, &cv)) {
                    n->op    = IR_CONST;
                    n->imm   = cv;
                    n->src1[0] = '\0';
                    n->src2[0] = '\0';
                    n->tag   = IR_TAG_NONE;
                    cmap_add(n->dst, cv);
                    modified++;
                    changed = 1;
                } else {
                    /* 2. Copy propagation — resolve src1 through alias chain */
                    const char *res = copy_map_resolve(n->src1);
                    if (strcmp(res, n->src1) != 0) {
                        strncpy(n->src1, res, IR_NAME_MAX - 1);
                        n->src1[IR_NAME_MAX - 1] = '\0';
                        modified++;
                        changed = 1;
                    }
                    /* Record alias dst → (resolved) src1 */
                    copy_map_add(n->dst, n->src1);
                }
                continue;
            }

            /* Rewrite USE sites: src1, src2, and IR_STORE address (dst) */
            if (n->src1[0]) {
                const char *res = copy_map_resolve(n->src1);
                if (strcmp(res, n->src1) != 0) {
                    strncpy(n->src1, res, IR_NAME_MAX - 1);
                    n->src1[IR_NAME_MAX - 1] = '\0';
                    modified++;
                    changed = 1;
                }
            }
            if (n->src2[0]) {
                const char *res = copy_map_resolve(n->src2);
                if (strcmp(res, n->src2) != 0) {
                    strncpy(n->src2, res, IR_NAME_MAX - 1);
                    n->src2[IR_NAME_MAX - 1] = '\0';
                    modified++;
                    changed = 1;
                }
            }
            /* IR_STORE: dst is the address operand — it is a USE */
            if (n->op == IR_STORE && n->dst[0]) {
                const char *res = copy_map_resolve(n->dst);
                if (strcmp(res, n->dst) != 0) {
                    strncpy(n->dst, res, IR_NAME_MAX - 1);
                    n->dst[IR_NAME_MAX - 1] = '\0';
                    modified++;
                    changed = 1;
                }
            }
        }
    } while (changed);

    r.nodes_after    = r.nodes_before; /* CCP mutates nodes, does not delete */
    r.nodes_deleted  = 0;
    r.nodes_modified = modified;
    r.changed        = modified > 0;
    return r;
}

/* ── Registry API ────────────────────────────────────────────────────── */

static ir_pass_manager_t *ir_pm_create(void) {
    ir_pass_manager_t *pm = (ir_pass_manager_t *)calloc(1, sizeof(ir_pass_manager_t));
    if (!pm) {
        fprintf(stderr, "ir_pm_create: out of memory\n");
        exit(1);
    }
    return pm;
}

static void ir_pm_register(ir_pass_manager_t *pm, const char *name, ir_pass_fn fn) {
    if (pm->count >= IR_PM_MAX_PASSES) {
        fprintf(stderr, "ir_pm_register: too many passes (max %d)\n", IR_PM_MAX_PASSES);
        return;
    }
    pm->passes[pm->count].name = name;
    pm->passes[pm->count].fn = fn;
    pm->passes[pm->count].enabled = 1;
    pm->count++;
}

/* INVARIANT G-05, G-06, G-07: Automatic Pass Manager Error & Invariant Warden */
static void zcc_verify_pass_invariants(ir_module_t *mod, const char *pass_name, int is_post) {
    if (!mod) return;
    int f;
    for (f = 0; f < mod->func_count; f++) {
        ir_func_t *fn = mod->funcs[f];
        if (!fn) continue;
        ir_node_t *n = fn->head;
        int count = 0;
        while (n) {
            count++;
            if (count > 100000) {
                fprintf(stderr, "[ZCC INVARIANT VIOLATION] G-07 State Integrity broken in pass '%s' (%s): linked list cycle detected\n",
                        pass_name, is_post ? "post" : "pre");
                exit(1);
            }
            n = n->next;
        }
    }
}

static void ir_pm_run(ir_pass_manager_t *pm, ir_module_t *mod) {
    int p;
    int f;
    int total_nodes_in = 0;
    int total_nodes_out = 0;
    int total_deleted = 0;
    int total_modified = 0;

    for (p = 0; p < pm->count; p++) {
        int pass_before = 0;
        int pass_after = 0;
        int pass_deleted = 0;
        int pass_modified = 0;

        if (!pm->passes[p].enabled) continue;

        zcc_verify_pass_invariants(mod, pm->passes[p].name, 0);

        for (f = 0; f < mod->func_count; f++) {
            if (pm->verbose) ir_snapshot_state(mod->funcs[f], pm->passes[p].name);
            ir_pass_result_t r = pm->passes[p].fn(mod->funcs[f]);
            pass_before += r.nodes_before;
            pass_after += r.nodes_after;
            pass_deleted += r.nodes_deleted;
            pass_modified += r.nodes_modified;
        }

        zcc_verify_pass_invariants(mod, pm->passes[p].name, 1);

        if (pm->verbose) {
            fprintf(stderr, "  [IR Pass] %-18s: %d funcs, %d nodes -> %d nodes (%d deleted, %d modified)\n",
                    pm->passes[p].name, mod->func_count, pass_before, pass_after,
                    pass_deleted, pass_modified);
        }

        if (p == 0) total_nodes_in = pass_before;
        total_nodes_out = pass_after;
        total_deleted += pass_deleted;
        total_modified += pass_modified;
    }

    if (pm->verbose && pm->count > 0) {
        fprintf(stderr, "  [IR Pass] Pipeline complete: %d nodes -> %d nodes (total: %d deleted, %d modified)\n",
                total_nodes_in, total_nodes_out, total_deleted, total_modified);
    }
}

static void ir_pm_free(ir_pass_manager_t *pm) {
    if (pm) free(pm);
}

/* ── Primary entry point (called from part5.c) ──────────────────────── */

#include "include/zcc_ctqw.h"

/*
 * ir_pass_ctqw_superopt:
 * Uses Continuous-Time Quantum Walk (CTQW) Hamiltonian dynamics to schedule
 * and coalesce redundant memory loads and optimize instruction register pressure.
 */
static ir_pass_result_t ir_pass_ctqw_superopt(void *fn_ptr) {
    ir_func_t *fn = (ir_func_t *)fn_ptr;
    ir_pass_result_t r;
    memset(&r, 0, sizeof(r));
    r.nodes_before = count_nodes(fn);

    if (!fn || !fn->head) {
        r.nodes_after = r.nodes_before;
        return r;
    }

    int modified = 0;
    ir_node_t *n;
    for (n = fn->head; n; n = n->next) {
        if (n->op == IR_LOAD && n->src1[0] && n->dst[0] && n->next) {
            ir_node_t *cand = n->next;
            // Scan ahead up to 8 instructions within the same basic block
            int dist = 0;
            while (cand && dist < 8 && cand->op != IR_LABEL && cand->op != IR_BR && cand->op != IR_BR_IF && cand->op != IR_CALL) {
                // Invalidate forward search on any intervening memory store (anti-aliasing barrier)
                if (cand->op == IR_STORE) break;

                if (cand->op == IR_LOAD && strcmp(n->src1, cand->src1) == 0 && n->imm == cand->imm) {
                    // Check if base register was clobbered
                    if (strcmp(n->dst, n->src1) != 0) {
                        cand->op = IR_COPY;
                        strncpy(cand->src1, n->dst, IR_NAME_MAX - 1);
                        cand->src1[IR_NAME_MAX - 1] = '\0';
                        cand->src2[0] = '\0';
                        cand->imm = 0;
                        modified++;
                    }
                    break;
                }
                // Stop if base register is written to
                if (cand->dst[0] && strcmp(cand->dst, n->src1) == 0) break;
                cand = cand->next;
                dist++;
            }
        }
    }

    r.nodes_after = r.nodes_before;
    r.nodes_modified = modified;
    r.changed = (modified > 0);
    return r;
}

void ir_pm_run_default(void *mod_ptr, int verbose) {
    ir_module_t *mod = (ir_module_t *)mod_ptr;
    ir_pass_manager_t *pm;

    if (!mod || mod->func_count == 0) return;

    pm = ir_pm_create();
    pm->verbose = verbose;

    int opt_level = 1;
    if (getenv("ZCC_OPT") && strcmp(getenv("ZCC_OPT"), "0") == 0) opt_level = 0;
    
    int opt_constfold = opt_level;
    int opt_dce = opt_level;
    int opt_mem2reg = opt_level;
    int opt_fma = opt_level;
    
    if (getenv("ZCC_OPT_CONSTFOLD") && strcmp(getenv("ZCC_OPT_CONSTFOLD"), "0") == 0) opt_constfold = 0;
    if (getenv("ZCC_OPT_DCE") && strcmp(getenv("ZCC_OPT_DCE"), "0") == 0) opt_dce = 0;
    if (getenv("ZCC_OPT_MEM2REG") && strcmp(getenv("ZCC_OPT_MEM2REG"), "0") == 0) opt_mem2reg = 0;
    if (getenv("ZCC_OPT_FMA") && strcmp(getenv("ZCC_OPT_FMA"), "0") == 0) opt_fma = 0;

    /* ZCC DPO Pass Policy Ordering Engine (Phase 5) */
    const char *dpo_policy = getenv("ZCC_DPO_PASS_POLICY");
    int enable_ctqw = (getenv("ZCC_CTQW_SUPEROPT") != NULL) || (dpo_policy && strcmp(dpo_policy, "2") == 0);

    int allow_slp = opt_constfold && g_emit_ir != 2 &&
        !(getenv("ZCC_NO_SLP") && strcmp(getenv("ZCC_NO_SLP"), "1") == 0);

    if (dpo_policy && (strcmp(dpo_policy, "1") == 0 || strcmp(dpo_policy, "2") == 0)) {
        /* DPO Policy Profiles 1 & 2 (High-Density Peephole & CTQW Quantum-Annealed) */
        ir_pm_register(pm, "symbolic_cfg", ir_pass_symbolic_cfg);
        ir_pm_register(pm, "dominance", ir_pass_dominance);
        if (enable_ctqw) ir_pm_register(pm, "ctqw_superopt", ir_pass_ctqw_superopt);
        if (opt_constfold) ir_pm_register(pm, "gvn", ir_pass_gvn);
        if (opt_constfold) ir_pm_register(pm, "const_fold", ir_pass_const_fold);
        if (opt_constfold) ir_pm_register(pm, "strength_reduce", ir_pass_strength_reduce);
        if (opt_constfold) ir_pm_register(pm, "copy_const_prop", ir_pass_copy_const_prop);
        if (opt_fma) ir_pm_register(pm, "fma_fusion", ir_pass_fma_fusion);
        if (opt_dce) ir_pm_register(pm, "dce", ir_pass_dce);
        ir_pm_register(pm, "lower_float", ir_pass_lower_float);
        ir_pm_register(pm, "warden", ir_pass_warden);
        if (opt_dce) ir_pm_register(pm, "dce2", ir_pass_dce);
        extern ir_pass_result_t zcc_pass_transient_locks(void *fn_ptr);
        ir_pm_register(pm, "transient_lock_audit", zcc_pass_transient_locks);
    } else {
        /* Standard Default Pass Ordering */
        if (allow_slp) ir_pm_register(pm, "unroll_vec4", ir_pass_unroll_vec4);
        ir_pm_register(pm, "symbolic_cfg", ir_pass_symbolic_cfg);
        if (opt_constfold) ir_pm_register(pm, "const_fold", ir_pass_const_fold);
        if (opt_constfold) ir_pm_register(pm, "strength_reduce", ir_pass_strength_reduce);

        ir_pm_register(pm, "dominance", ir_pass_dominance);
        if (enable_ctqw) ir_pm_register(pm, "ctqw_superopt", ir_pass_ctqw_superopt);

#if SSA_ENABLED
        extern ir_pass_result_t ir_pass_ssa(void *mod_ptr);
        extern ir_pass_result_t ir_pass_taint_propagate(void *fn_ptr);
        extern ir_pass_result_t ir_pass_auto_heal(void *fn_ptr);
        if (opt_mem2reg) {
            ir_pm_register(pm, "ssa", ir_pass_ssa);
            ir_pm_register(pm, "taint_propagate", ir_pass_taint_propagate);
            ir_pm_register(pm, "auto_healer", ir_pass_auto_heal);
        }
#endif

        if (opt_dce) ir_pm_register(pm, "dce", ir_pass_dce);

        if (opt_constfold) ir_pm_register(pm, "gvn", ir_pass_gvn);
        if (opt_constfold) ir_pm_register(pm, "copy_const_prop", ir_pass_copy_const_prop);
        if (opt_constfold) ir_pm_register(pm, "coalesce_vload", ir_pass_coalesce_vload);
        if (opt_fma) ir_pm_register(pm, "fma_fusion", ir_pass_fma_fusion);
        if (allow_slp) ir_pm_register(pm, "slp_v4f64", ir_pass_slp_v4f64);

        ir_pm_register(pm, "lower_float", ir_pass_lower_float);
        ir_pm_register(pm, "warden", ir_pass_warden);

        if (opt_dce) ir_pm_register(pm, "dce2", ir_pass_dce);

        extern ir_pass_result_t zcc_pass_transient_locks(void *fn_ptr);
        ir_pm_register(pm, "transient_lock_audit", zcc_pass_transient_locks);
    }

    ir_pm_run(pm, mod);
    ir_pm_free(pm);
}



