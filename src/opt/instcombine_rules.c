// NOTE:
// - These are integer-safe rules.
// - Skip FP unless fast-math mode exists.
// - Helper API names are illustrative; adapt to your IR.

#include <stddef.h>
#include "zcc_ir.h"
#include "zcc_ir_opt_helpers.h"

extern Instr *g_ic_snapshot;
extern int g_ic_snapshot_cap;

static inline Instr* ic_snapshot_def_of(int reg) {
    if (!g_ic_snapshot || reg <= 0 || reg >= g_ic_snapshot_cap || g_ic_snapshot[reg].op == OP_NOP) return NULL;
    return &g_ic_snapshot[reg];
}

static inline bool ic_snapshot_reg_is_const(int reg, int64_t *out) {
    Instr *d = ic_snapshot_def_of(reg);
    if (d && d->op == OP_CONST) {
        *out = d->imm;
        return true;
    }
    return false;
}

#define def_of(fn, reg) ic_snapshot_def_of(reg)
#define reg_is_const(fn, reg, out) ic_snapshot_reg_is_const(reg, out)

typedef struct {
    Function *fn;
    Instr *it;
} ICtx;

#if 0
static inline bool is_int_binop(const Instr *it) {
    return it->op==OP_ADD || it->op==OP_SUB || it->op==OP_MUL ||
           it->op==OP_AND || it->op==OP_OR  || it->op==OP_XOR  ||
           it->op==OP_SHL || it->op==OP_SHR || it->op==OP_ASHR;
}
#endif

/* ----------------------------
 * Helpers expected from infra:
 * ----------------------------
 * bool reg_is_const(Function*, int reg, int64_t *out);
 * int  make_const(Function*, Type ty, int64_t k);
 * Instr* def_of(Function*, int reg);
 * bool replace_all_uses(Function*, int old_reg, int new_reg);
 * bool erase_instr(Function*, Instr*);
 * bool rewrite_binop_rhs_const(Function*, Instr*, int64_t c);
 * bool rewrite_to_copy(Function*, Instr*, int src_reg);
 * bool rewrite_to_const(Function*, Instr*, int64_t k);
 * bool has_no_side_effects(const Instr*);
 * bool is_poison_sensitive(const Instr*); // if your IR models poison/UB
 * bool will_overflow_add(Type ty, int64_t a, int64_t b); // optional policy
 * bool will_overflow_mul(Type ty, int64_t a, int64_t b); // optional policy
 */

/* Rule 1: x + 0 -> x */
bool ic_rule_add_zero(ICtx *c) {
    Instr *it = c->it;
    if (it->op != OP_ADD) return false;
    int64_t k;
    if (reg_is_const(c->fn, it->src2, &k) && k == 0)
        return rewrite_to_copy(c->fn, it, it->src1);
    if (reg_is_const(c->fn, it->src1, &k) && k == 0)
        return rewrite_to_copy(c->fn, it, it->src2);
    return false;
}

/* Rule 2: x - 0 -> x */
bool ic_rule_sub_zero(ICtx *c) {
    Instr *it = c->it;
    if (it->op != OP_SUB) return false;
    int64_t k;
    if (reg_is_const(c->fn, it->src2, &k) && k == 0)
        return rewrite_to_copy(c->fn, it, it->src1);
    return false;
}

/* Rule 3: x * 1 -> x */
bool ic_rule_mul_one(ICtx *c) {
    Instr *it = c->it;
    if (it->op != OP_MUL) return false;
    int64_t k;
    if (reg_is_const(c->fn, it->src2, &k) && k == 1)
        return rewrite_to_copy(c->fn, it, it->src1);
    if (reg_is_const(c->fn, it->src1, &k) && k == 1)
        return rewrite_to_copy(c->fn, it, it->src2);
    return false;
}

/* Rule 4: x * 0 -> 0 */
bool ic_rule_mul_zero(ICtx *c) {
    Instr *it = c->it;
    if (it->op != OP_MUL) return false;
    int64_t k;
    if ((reg_is_const(c->fn, it->src1, &k) && k == 0) ||
        (reg_is_const(c->fn, it->src2, &k) && k == 0))
        return rewrite_to_const(c->fn, it, 0);
    return false;
}

/* Rule 5: x / 1 -> x (signed/unsigned safe) */
bool ic_rule_div_one(ICtx *c) {
    Instr *it = c->it;
    if (it->op != OP_SDIV && it->op != OP_UDIV) return false;
    int64_t k;
    if (reg_is_const(c->fn, it->src2, &k) && k == 1)
        return rewrite_to_copy(c->fn, it, it->src1);
    return false;
}

/* Rule 6: x & 0 -> 0 */
bool ic_rule_and_zero(ICtx *c) {
    Instr *it = c->it;
    if (it->op != OP_AND) return false;
    int64_t k;
    if ((reg_is_const(c->fn, it->src1, &k) && k == 0) ||
        (reg_is_const(c->fn, it->src2, &k) && k == 0))
        return rewrite_to_const(c->fn, it, 0);
    return false;
}

/* Rule 7: x & -1 -> x */
bool ic_rule_and_allones(ICtx *c) {
    Instr *it = c->it;
    if (it->op != OP_AND) return false;
    int64_t k;
    if (reg_is_const(c->fn, it->src2, &k) && is_all_ones_for_type(it->ty, k))
        return rewrite_to_copy(c->fn, it, it->src1);
    if (reg_is_const(c->fn, it->src1, &k) && is_all_ones_for_type(it->ty, k))
        return rewrite_to_copy(c->fn, it, it->src2);
    return false;
}

/* Rule 8: x | 0 -> x */
bool ic_rule_or_zero(ICtx *c) {
    Instr *it = c->it;
    if (it->op != OP_OR) return false;
    int64_t k;
    if (reg_is_const(c->fn, it->src2, &k) && k == 0)
        return rewrite_to_copy(c->fn, it, it->src1);
    if (reg_is_const(c->fn, it->src1, &k) && k == 0)
        return rewrite_to_copy(c->fn, it, it->src2);
    return false;
}

/* Rule 9: x ^ 0 -> x */
bool ic_rule_xor_zero(ICtx *c) {
    Instr *it = c->it;
    if (it->op != OP_XOR) return false;
    int64_t k;
    if (reg_is_const(c->fn, it->src2, &k) && k == 0)
        return rewrite_to_copy(c->fn, it, it->src1);
    if (reg_is_const(c->fn, it->src1, &k) && k == 0)
        return rewrite_to_copy(c->fn, it, it->src2);
    return false;
}

/* Rule 10: x ^ x -> 0 */
bool ic_rule_xor_self(ICtx *c) {
    Instr *it = c->it;
    if (it->op != OP_XOR) return false;
    if (it->src1 == it->src2)
        return rewrite_to_const(c->fn, it, 0);
    return false;
}

/* Rule 11: x - x -> 0 */
bool ic_rule_sub_self(ICtx *c) {
    Instr *it = c->it;
    if (it->op != OP_SUB) return false;
    if (it->src1 == it->src2)
        return rewrite_to_const(c->fn, it, 0);
    return false;
}

/* Rule 12: x << 0 / x >> 0 / x ashr 0 -> x */
bool ic_rule_shift_by_zero(ICtx *c) {
    Instr *it = c->it;
    if (it->op != OP_SHL && it->op != OP_SHR && it->op != OP_ASHR) return false;
    int64_t k;
    if (reg_is_const(c->fn, it->src2, &k) && k == 0)
        return rewrite_to_copy(c->fn, it, it->src1);
    return false;
}

/* Rule 13: (x + c1) + c2 -> x + (c1+c2) */
bool ic_rule_reassoc_add_consts(ICtx *c) {
    Instr *it = c->it;
    if (it->op != OP_ADD) return false;

    int64_t c2;
    if (!reg_is_const(c->fn, it->src2, &c2)) return false;
    if (c2 == 0) return false;

    Instr *d = def_of(c->fn, it->src1);
    if (!d || d->op != OP_ADD) return false;

    int64_t c1;
    if (!reg_is_const(c->fn, d->src2, &c1)) return false;
    if (c1 == 0) return false;

    if (will_overflow_add(it->ty, c1, c2)) return false; // policy gate

    int64_t sum = c1 + c2;
    int csum = make_const(c->fn, it->ty, sum, it);

    // rewrite current inst: add d->src1, csum
    it->src1 = resolve_copy(c->fn, d->src1);
    it->src2 = csum;
    return true;
}

/* Rule 14: (x * c1) * c2 -> x * (c1*c2) */
bool ic_rule_reassoc_mul_consts(ICtx *c) {
    Instr *it = c->it;
    if (it->op != OP_MUL) return false;

    int64_t c2;
    if (!reg_is_const(c->fn, it->src2, &c2)) return false;
    if (c2 == 0 || c2 == 1) return false;

    Instr *d = def_of(c->fn, it->src1);
    if (!d || d->op != OP_MUL) return false;

    int64_t c1;
    if (!reg_is_const(c->fn, d->src2, &c1)) return false;
    if (c1 == 0 || c1 == 1) return false;

    if (will_overflow_mul(it->ty, c1, c2)) return false; // policy gate

    int64_t prod = c1 * c2;
    int cprod = make_const(c->fn, it->ty, prod, it);

    it->src1 = resolve_copy(c->fn, d->src1);
    it->src2 = cprod;
    return true;
}

/* Rule 15: icmp eq x, x -> true ; icmp ne x, x -> false (integers only) */
bool ic_rule_icmp_self(ICtx *c) {
    Instr *it = c->it;
    if (it->op != OP_ICMP_EQ && it->op != OP_ICMP_NE) return false;
    if (it->src1 != it->src2) return false;
    return rewrite_to_const(c->fn, it, (it->op == OP_ICMP_EQ) ? 1 : 0);
}

/* Rule 16: x * 2^k -> x << k (positive power-of-two constant) */
bool ic_rule_mul_pow2_to_shl(ICtx *c) {
    Instr *it = c->it;
    if (it->op != OP_MUL) return false;
    int64_t k;
    int src_reg = 0;

    if (reg_is_const(c->fn, it->src2, &k) && k > 1 && (k & (k - 1)) == 0) {
        src_reg = it->src1;
    } else if (reg_is_const(c->fn, it->src1, &k) && k > 1 && (k & (k - 1)) == 0) {
        src_reg = it->src2;
    } else {
        return false;
    }

    int shift_amt = 0;
    while ((k >> (shift_amt + 1)) != 0) {
        shift_amt++;
    }
#if defined(FAULT_INJECT_INSTCOMBINE)
    /* Fault injection mode: corrupt shift amount */
    shift_amt += 1;
#endif

    int cshift = make_const(c->fn, it->ty, shift_amt, it);
    it->op = OP_SHL;
    it->src1 = resolve_copy(c->fn, src_reg);
    it->src2 = cshift;
    return true;
}

/* Rule 17: icmp eq/ne x, 0 canonicalization for test instruction emission */
bool ic_rule_icmp_zero_canonical(ICtx *c) {
    Instr *it = c->it;
    if (it->op != OP_ICMP_EQ && it->op != OP_ICMP_NE) return false;
    int64_t k;
    if (reg_is_const(c->fn, it->src1, &k) && k == 0 && !reg_is_const(c->fn, it->src2, &k)) {
        int tmp = it->src1;
        it->src1 = it->src2;
        it->src2 = tmp;
        return true;
    }
    return false;
}

/* Rule 18: x / 2^k -> x >> k (unsigned power-of-two division) */
bool ic_rule_udiv_pow2_to_shr(ICtx *c) {
    Instr *it = c->it;
    if (it->op != OP_UDIV) return false;
    int64_t k;
    if (reg_is_const(c->fn, it->src2, &k) && k > 1 && (k & (k - 1)) == 0) {
        int shift_amt = 0;
        while ((k >> (shift_amt + 1)) != 0) {
            shift_amt++;
        }
        int cshift = make_const(c->fn, it->ty, shift_amt, it);
        it->op = OP_SHR;
        it->src1 = resolve_copy(c->fn, it->src1);
        it->src2 = cshift;
        return true;
    }
    return false;
}

/* Rule 19: x + x -> x << 1 */
bool ic_rule_add_self_to_shl(ICtx *c) {
    Instr *it = c->it;
    if (it->op != OP_ADD) return false;
    if (it->src1 != 0 && it->src1 == it->src2) {
        int cshift = make_const(c->fn, it->ty, 1, it);
        it->op = OP_SHL;
        it->src1 = resolve_copy(c->fn, it->src1);
        it->src2 = cshift;
        return true;
    }
    return false;
}

/* Rule 20: (x & c1) | (x & c2) -> x & (c1 | c2) */
bool ic_rule_bitwise_distributivity(ICtx *c) {
    Instr *it = c->it;
    if (it->op != OP_OR) return false;
    Instr *d1 = def_of(c->fn, it->src1);
    Instr *d2 = def_of(c->fn, it->src2);
    if (!d1 || d1->op != OP_AND || !d2 || d2->op != OP_AND) return false;

    int64_t c1, c2;
    if (!reg_is_const(c->fn, d1->src2, &c1) || !reg_is_const(c->fn, d2->src2, &c2)) return false;
    if (d1->src1 != d2->src1) return false;

    int64_t combined = c1 | c2;
    int ccomb = make_const(c->fn, it->ty, combined, it);
    it->op = OP_AND;
    it->src1 = resolve_copy(c->fn, d1->src1);
    it->src2 = ccomb;
    return true;
}

/* Rule 21: (x & c1) & c2 -> x & (c1 & c2) */
bool ic_rule_nested_and_consts(ICtx *c) {
    Instr *it = c->it;
    if (it->op != OP_AND) return false;
    int64_t c2;
    if (!reg_is_const(c->fn, it->src2, &c2)) return false;

    Instr *d = def_of(c->fn, it->src1);
    if (!d || d->op != OP_AND) return false;

    int64_t c1;
    if (!reg_is_const(c->fn, d->src2, &c1)) return false;

    int64_t combined = c1 & c2;
    int ccomb = make_const(c->fn, it->ty, combined, it);
    it->src1 = resolve_copy(c->fn, d->src1);
    it->src2 = ccomb;
    return true;
}

/* Rule 22: (x + y) - y -> x */
bool ic_rule_add_sub_cancel(ICtx *c) {
    Instr *it = c->it;
    if (it->op != OP_SUB) return false;
    Instr *d = def_of(c->fn, it->src1);
    if (!d || d->op != OP_ADD) return false;

    if (d->src2 == it->src2) {
        return rewrite_to_copy(c->fn, it, d->src1);
    }
    if (d->src1 == it->src2) {
        return rewrite_to_copy(c->fn, it, d->src2);
    }
    return false;
}

/* Rule 23: (x - y) + y -> x */
bool ic_rule_sub_add_cancel(ICtx *c) {
    Instr *it = c->it;
    if (it->op != OP_ADD) return false;
    Instr *d1 = def_of(c->fn, it->src1);
    if (d1 && d1->op == OP_SUB) {
        if (d1->src2 == it->src2) {
            return rewrite_to_copy(c->fn, it, d1->src1);
        }
    }
    Instr *d2 = def_of(c->fn, it->src2);
    if (d2 && d2->op == OP_SUB) {
        if (d2->src2 == it->src1) {
            return rewrite_to_copy(c->fn, it, d2->src1);
        }
    }
    return false;
}

/* Rule 24: (x ^ y) ^ y -> x */
bool ic_rule_xor_cancel(ICtx *c) {
    Instr *it = c->it;
    if (it->op != OP_XOR) return false;
    Instr *d = def_of(c->fn, it->src1);
    if (!d || d->op != OP_XOR) return false;

    if (d->src2 == it->src2) {
        return rewrite_to_copy(c->fn, it, d->src1);
    }
    if (d->src1 == it->src2) {
        return rewrite_to_copy(c->fn, it, d->src2);
    }
    return false;
}

/* Rule 25: (x | c1) | c2 -> x | (c1 | c2) */
bool ic_rule_nested_or_consts(ICtx *c) {
    Instr *it = c->it;
    if (it->op != OP_OR) return false;
    int64_t c2;
    if (!reg_is_const(c->fn, it->src2, &c2)) return false;

    Instr *d = def_of(c->fn, it->src1);
    if (!d || d->op != OP_OR) return false;

    int64_t c1;
    if (!reg_is_const(c->fn, d->src2, &c1)) return false;

    int64_t combined = c1 | c2;
    int ccomb = make_const(c->fn, it->ty, combined, it);
    it->src1 = resolve_copy(c->fn, d->src1);
    it->src2 = ccomb;
    return true;
}

/* Rule 27: (x + c1) + c2 -> x + (c1 + c2) */
bool ic_rule_nested_add_consts(ICtx *c) {
    Instr *it = c->it;
    if (it->op != OP_ADD) return false;
    int64_t c2;
    if (!reg_is_const(c->fn, it->src2, &c2)) return false;

    Instr *d = def_of(c->fn, it->src1);
    if (!d || d->op != OP_ADD) return false;

    int64_t c1;
    if (!reg_is_const(c->fn, d->src2, &c1)) return false;

    /* Prevent signed integer overflow UB: perform two's complement addition via unsigned */
    int64_t combined = (int64_t)((uint64_t)c1 + (uint64_t)c2);
    int ccomb = make_const(c->fn, it->ty, combined, it);
    it->src1 = resolve_copy(c->fn, d->src1);
    it->src2 = ccomb;
    return true;
}

/* Rule 28: (x ^ c1) ^ c2 -> x ^ (c1 ^ c2) */
bool ic_rule_nested_xor_consts(ICtx *c) {
    Instr *it = c->it;
    if (it->op != OP_XOR) return false;
    int64_t c2;
    if (!reg_is_const(c->fn, it->src2, &c2)) return false;

    Instr *d = def_of(c->fn, it->src1);
    if (!d || d->op != OP_XOR) return false;

    int64_t c1;
    if (!reg_is_const(c->fn, d->src2, &c1)) return false;

    int64_t combined = c1 ^ c2;
    int ccomb = make_const(c->fn, it->ty, combined, it);
    it->src1 = resolve_copy(c->fn, d->src1);
    it->src2 = ccomb;
    return true;
}

/* Rule 29: (x << c1) << c2 -> x << (c1 + c2) (SMT-proved sound for c1 + c2 < 64) */
bool ic_rule_nested_shl_consts(ICtx *c) {
    Instr *it = c->it;
    if (it->op != OP_SHL) return false;
    int64_t c2;
    if (!reg_is_const(c->fn, it->src2, &c2) || c2 < 0 || c2 >= 64) return false;

    Instr *d = def_of(c->fn, it->src1);
    if (!d || d->op != OP_SHL) return false;

    int64_t c1;
    if (!reg_is_const(c->fn, d->src2, &c1) || c1 < 0 || c1 >= 64) return false;

    int64_t sum = c1 + c2;
    if (sum >= 64) {
        return rewrite_to_const(c->fn, it, 0);
    }

    int ccomb = make_const(c->fn, it->ty, sum, it);
    it->src1 = resolve_copy(c->fn, d->src1);
    it->src2 = ccomb;
    return true;
}

/* Rule 30: (x & y) | x -> x  and  x | (x & y) -> x (SMT-proved absorption law) */
bool ic_rule_absorption_and_or(ICtx *c) {
    Instr *it = c->it;
    if (it->op != OP_OR) return false;

    int x_reg = 0;
    Instr *and_inst = NULL;

    Instr *d1 = def_of(c->fn, it->src1);
    if (d1 && d1->op == OP_AND) {
        and_inst = d1;
        x_reg = resolve_copy(c->fn, it->src2);
    } else {
        Instr *d2 = def_of(c->fn, it->src2);
        if (d2 && d2->op == OP_AND) {
            and_inst = d2;
            x_reg = resolve_copy(c->fn, it->src1);
        }
    }

    if (!and_inst || x_reg == 0) return false;

    int a = resolve_copy(c->fn, and_inst->src1);
    int b = resolve_copy(c->fn, and_inst->src2);

    if (a == x_reg || b == x_reg) {
        return rewrite_to_copy(c->fn, it, x_reg);
    }

    return false;
}
