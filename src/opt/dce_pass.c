#include "dce_pass.h"
#include "zcc_ir.h"
#include "zcc_ir_opt_helpers.h"
#include "zcc_opt_metrics.h"
#include <stdlib.h>
#include <string.h>

/* Conditional Trap-Safe Dead Code Elimination (DK-F02 safe).
 *
 * Removes unused SSA instructions ONLY when provably free of side effects
 * and runtime traps:
 *   - Pure integer/bitwise/comparison/const/copy/phi ops are always removable.
 *   - Shifts (OP_SHL, OP_SHR/OP_ASHR) require a constant shift count in [0, width).
 *   - Division/modulo (OP_DIV, OP_MOD) require a constant divisor != 0 and != -1.
 *   - Stores, loads, calls, allocas, asm, and terminators are NEVER removed.
 *
 * Uses a self-contained exact use-counter scanning src[], phi[], call_args[],
 * and amf.base while ignoring block-ID operands in OP_BR and OP_CONDBR.
 */

static bool dce_instr_is_safely_removable(Function *fn, const Instr *it) {
    if (!it || it->dst == 0 || it->dst >= MAX_INSTRS || it->is_param) {
        return false;
    }

    switch (it->op) {
        case OP_CONST:
        case OP_COPY:
        case OP_ADD:
        case OP_SUB:
        case OP_MUL:
        case OP_BAND:
        case OP_BOR:
        case OP_BXOR:
        case OP_BNOT:
        case OP_EQ:
        case OP_NE:
        case OP_LT:
        case OP_LE:
        case OP_GT:
        case OP_GE:
        case OP_PHI:
        case OP_UNDEF:
        case OP_NOP:
            return true;

        case OP_SHL:
        case OP_SHR: {
            if (it->n_src < 2) return false;
            int64_t k = 0;
            if (!reg_is_const(fn, (int)it->src[1], &k)) return false;
            int64_t width = (it->ir_type == IR_TY_I32 || it->ir_type == IR_TY_U32) ? 32 : 64;
            return (k >= 0 && k < width);
        }

        case OP_DIV:
        case OP_MOD: {
            if (it->n_src < 2) return false;
            int64_t k = 0;
            if (!reg_is_const(fn, (int)it->src[1], &k)) return false;
            if (it->ir_type == IR_TY_I32 || it->ir_type == IR_TY_U32) {
                int32_t k32 = (int32_t)(uint32_t)k;
                return (k32 != 0 && k32 != -1);
            }
            return (k != 0 && k != -1);
        }

        default:
            return false;
    }
}

static uint32_t dce_compute_max_reg(const Function *fn) {
    uint32_t max_r = 0;
    for (uint32_t bi = 0; bi < fn->n_blocks; bi++) {
        const Block *bb = fn->blocks[bi];
        if (!bb) continue;
        for (const Instr *it = bb->head; it; it = it->next) {
            if (it->dst > max_r && it->dst < MAX_INSTRS) max_r = it->dst;
            if (it->op == OP_CONDBR) {
                if (it->n_src >= 1 && it->src[0] > max_r && it->src[0] < MAX_INSTRS) {
                    max_r = it->src[0];
                }
            } else if (it->op != OP_BR) {
                for (uint32_t k = 0; k < it->n_src && k < MAX_OPERANDS; k++) {
                    if (it->src[k] > max_r && it->src[k] < MAX_INSTRS) max_r = it->src[k];
                }
            }
            if (it->op == OP_PHI) {
                for (uint32_t k = 0; k < it->n_phi && k < MAX_PHI_SOURCES; k++) {
                    if (it->phi[k].reg > max_r && it->phi[k].reg < MAX_INSTRS) max_r = it->phi[k].reg;
                }
            }
            if (it->op == OP_CALL) {
                for (uint32_t k = 0; k < it->n_call_args && k < MAX_CALL_ARGS; k++) {
                    if (it->call_args[k] > max_r && it->call_args[k] < MAX_INSTRS) max_r = it->call_args[k];
                }
            }
            if (it->amf.folded && it->amf.base > max_r && it->amf.base < MAX_INSTRS) {
                max_r = it->amf.base;
            }
        }
    }
    return max_r;
}

static void dce_count_all_uses(const Function *fn, uint32_t *uses, uint32_t cap) {
    for (uint32_t bi = 0; bi < fn->n_blocks; bi++) {
        const Block *bb = fn->blocks[bi];
        if (!bb) continue;
        for (const Instr *it = bb->head; it; it = it->next) {
            if (it->op == OP_CONDBR) {
                if (it->n_src >= 1 && it->src[0] < cap) uses[it->src[0]]++;
            } else if (it->op != OP_BR) {
                for (uint32_t k = 0; k < it->n_src && k < MAX_OPERANDS; k++) {
                    if (it->src[k] < cap) uses[it->src[k]]++;
                }
            }
            if (it->op == OP_PHI) {
                for (uint32_t k = 0; k < it->n_phi && k < MAX_PHI_SOURCES; k++) {
                    if (it->phi[k].reg < cap) uses[it->phi[k].reg]++;
                }
            }
            if (it->op == OP_CALL) {
                for (uint32_t k = 0; k < it->n_call_args && k < MAX_CALL_ARGS; k++) {
                    if (it->call_args[k] < cap) uses[it->call_args[k]]++;
                }
            }
            if (it->amf.folded && it->amf.base < cap) {
                uses[it->amf.base]++;
            }
        }
    }
}

static void dce_decrement_uses(const Instr *it, uint32_t *uses, uint32_t cap) {
    if (!it) return;
    if (it->op == OP_CONDBR) {
        if (it->n_src >= 1 && it->src[0] < cap && uses[it->src[0]] > 0) uses[it->src[0]]--;
    } else if (it->op != OP_BR) {
        for (uint32_t k = 0; k < it->n_src && k < MAX_OPERANDS; k++) {
            if (it->src[k] < cap && uses[it->src[k]] > 0) uses[it->src[k]]--;
        }
    }
    if (it->op == OP_PHI) {
        for (uint32_t k = 0; k < it->n_phi && k < MAX_PHI_SOURCES; k++) {
            if (it->phi[k].reg < cap && uses[it->phi[k].reg] > 0) uses[it->phi[k].reg]--;
        }
    }
    if (it->op == OP_CALL) {
        for (uint32_t k = 0; k < it->n_call_args && k < MAX_CALL_ARGS; k++) {
            if (it->call_args[k] < cap && uses[it->call_args[k]] > 0) uses[it->call_args[k]]--;
        }
    }
    if (it->amf.folded && it->amf.base < cap && uses[it->amf.base] > 0) {
        uses[it->amf.base]--;
    }
}

bool opt_dce_pass(Function *fn, OptMetricsSink *metrics) {
    if (!fn) return false;
    const int instr_before = fn_count_instructions(fn);
    const int blocks_before = fn_count_blocks(fn);
    const int64_t t0 = zcc_now_us();

    bool changed = false;
    uint32_t total_removed = 0;
    int max_rounds = instr_before > 0 ? instr_before + 1 : 1;
    if (max_rounds > MAX_INSTRS) max_rounds = MAX_INSTRS;

    for (int round = 0; round < max_rounds; round++) {
        rebuild_def_use(fn);
        uint32_t max_r = dce_compute_max_reg(fn);
        uint32_t cap = max_r + 1;
        uint32_t *uses = (uint32_t *)calloc((size_t)cap, sizeof(uint32_t));
        if (!uses) break;

        dce_count_all_uses(fn, uses, cap);

        uint32_t round_removed = 0;
        for (int bi = (int)fn->n_blocks - 1; bi >= 0; bi--) {
            Block *bb = fn->blocks[bi];
            if (!bb) continue;
            for (Instr *it = bb->tail; it; ) {
                Instr *prev = it->prev;
                if (it->dst != 0 && it->dst < cap && uses[it->dst] == 0 &&
                    dce_instr_is_safely_removable(fn, it)) {
                    dce_decrement_uses(it, uses, cap);
                    if (erase_instr(fn, it)) {
                        round_removed++;
                    }
                }
                it = prev;
            }
        }
        free(uses);

        if (round_removed == 0) break;
        total_removed += round_removed;
        changed = true;
    }

    if (changed) {
        rebuild_def_use(fn);
        fn->stats.dce_instrs_removed += total_removed;
    }

    if (metrics) {
        OptPassMetricRow row = {
            .pass_name = "dce",
            .fn_name = fn->name,
            .instr_before = instr_before,
            .instr_after = fn_count_instructions(fn),
            .blocks_before = blocks_before,
            .blocks_after = fn_count_blocks(fn),
            .pass_time_us = zcc_now_us() - t0,
            .changed = changed
        };
        opt_metrics_push(metrics, row);
    }

    return changed;
}
