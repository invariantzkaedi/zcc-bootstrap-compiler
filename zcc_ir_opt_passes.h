/* zcc_ir_opt_passes.h */
#ifndef ZCC_IR_OPT_PASSES_H
#define ZCC_IR_OPT_PASSES_H

#include "src/zcc_smt_prover.h"
#include "src/opt/prime_v2_regalloc_opt.h"
#include <stdlib.h>


static inline bool opt_is_power_of_2(int64_t v) { return v > 0 && (v & (v - 1)) == 0; }
static inline int opt_log2_exact(int64_t v) { int n = 0; while (v > 1) { v >>= 1; n++; } return n; }

static inline uint32_t opt_constant_fold_pass(Function *fn) {
    uint32_t count = 0;
    licm_build_def_block(fn);
    for (uint32_t bi = 0; bi < fn->n_blocks; bi++) {
        Block *blk = fn->blocks[bi];
        if (!blk || !blk->reachable) continue;
        for (Instr *ins = blk->head; ins; ins = ins->next) {
            if (ins->dead) continue;
            
            // Binary Arithmetic ops
            if (ins->n_src >= 2) {
                if (ins->op == OP_ADD || ins->op == OP_SUB || ins->op == OP_MUL || ins->op == OP_DIV || 
                    ins->op == OP_MOD || ins->op == OP_BAND || ins->op == OP_BOR || ins->op == OP_BXOR ||
                    ins->op == OP_SHL || ins->op == OP_SHR || ins->op == OP_EQ || ins->op == OP_NE ||
                    ins->op == OP_LT) {
                    
                    Instr *d0 = fn->def_of[ins->src[0]];
                    Instr *d1 = fn->def_of[ins->src[1]];
                    
                    if (d0 && d0->op == OP_CONST && d1 && d1->op == OP_CONST) {
                        int64_t a = d0->imm;
                        int64_t b = d1->imm;
                        int64_t res = 0;
                        bool ok = true;
                        
                        switch(ins->op) {
                            case OP_ADD: res = a + b; break;
                            case OP_SUB: res = a - b; break;
                            case OP_MUL: res = a * b; break;
                            case OP_DIV: if (b == 0) res = 0; else res = a / b; break;
                            case OP_MOD: if (b == 0) res = 0; else res = a % b; break;
                            case OP_BAND: res = a & b; break;
                            case OP_BOR: res = a | b; break;
                            case OP_BXOR: res = a ^ b; break;
                            case OP_SHL: res = a << b; break;
                            case OP_SHR:
                                if (ins->ir_type == IR_TY_U32) {
                                    res = (int64_t)((uint32_t)a >> b);
                                } else if (ins->ir_type == IR_TY_U64) {
                                    res = (int64_t)((uint64_t)a >> b);
                                } else if (ins->ir_type == IR_TY_I32) {
                                    res = (int64_t)((int32_t)a >> b);
                                } else {
                                    res = a >> b;
                                }
                                break;
                            case OP_EQ: res = (a == b); break;
                            case OP_NE: res = (a != b); break;
                            case OP_LT: res = (a < b); break;
                            default: ok = false;
                        }
                        
                        if (ok) {
                            ins->op = OP_CONST;
                            ins->imm = res;
                            ins->n_src = 0;
                            count++;
                        }
                    }
                }
            } else if (ins->n_src == 1) {
                if (ins->op == OP_BNOT) {
                    Instr *d0 = fn->def_of[ins->src[0]];
                    if (d0 && d0->op == OP_CONST) {
                        ins->op = OP_CONST;
                        ins->imm = ~d0->imm;
                        ins->n_src = 0;
                        count++;
                    }
                }
            }
        }
    }
    return count;
}

static inline uint32_t opt_copy_prop_pass(Function *fn) {
    uint32_t count = 0;
    licm_build_def_block(fn);
    
    RegID *copy_map = calloc(MAX_INSTRS, sizeof(RegID));
    for (uint32_t bi = 0; bi < fn->n_blocks; bi++) {
        Block *blk = fn->blocks[bi];
        if (!blk || !blk->reachable) continue;
        for (Instr *ins = blk->head; ins; ins = ins->next) {
            if (ins->dead) continue;
            if (ins->op == OP_COPY && ins->n_src == 1 && !ins->sbt_has_cast && !ins->is_float && !ins->src_is_float) {
                copy_map[ins->dst] = ins->src[0];
            }
        }
    }
    
    // Resolve chains: a -> b, b -> c => a -> c
    for (int i = 1; i < MAX_INSTRS; i++) {
        if (copy_map[i]) {
            RegID curr = copy_map[i];
            int depth = 0;
            while (copy_map[curr] && depth++ < 50) {
                curr = copy_map[curr];
            }
            copy_map[i] = curr;
        }
    }
    
    for (uint32_t bi = 0; bi < fn->n_blocks; bi++) {
        Block *blk = fn->blocks[bi];
        if (!blk || !blk->reachable) continue;
        for (Instr *ins = blk->head; ins; ins = ins->next) {
            if (ins->dead) continue;
            for (uint32_t s = 0; s < ins->n_src; s++) {
                if (ins->op == OP_BR) continue; /* src[0] is BlockID */
                if (ins->op == OP_CONDBR && s >= 1) continue; /* src[1], src[2] are BlockIDs */
                if (copy_map[ins->src[s]]) {
                    ins->src[s] = copy_map[ins->src[s]];
                    count++;
                }
            }
            if (ins->op == OP_CALL) {
                for (uint32_t a = 0; a < ins->n_call_args; a++) {
                    if (copy_map[ins->call_args[a]]) {
                        ins->call_args[a] = copy_map[ins->call_args[a]];
                        count++;
                    }
                }
            }
            if (ins->op == OP_PHI) {
                for (uint32_t p = 0; p < ins->n_phi; p++) {
                    if (copy_map[ins->phi[p].reg]) {
                        ins->phi[p].reg = copy_map[ins->phi[p].reg];
                        count++;
                    }
                }
            }
            if (ins->op == OP_RET && ins->n_src == 1) {
                if (copy_map[ins->src[0]]) {
                    ins->src[0] = copy_map[ins->src[0]];
                    count++;
                }
            }
        }
    }
    free(copy_map);
    return count;
}

static RegID opt_create_const(Function *fn, Block *blk, uint32_t block_idx, Instr *ins, int64_t val) {
    RegID new_reg = fn->n_regs++;
    Instr *new_const = calloc(1, sizeof(Instr));
    new_const->op = OP_CONST;
    new_const->dst = new_reg;
    new_const->imm = val;
    new_const->n_src = 0;
    
    new_const->next = ins;
    new_const->prev = ins->prev;
    if (ins->prev) ins->prev->next = new_const;
    else blk->head = new_const;
    ins->prev = new_const;
    blk->n_instrs++;
    
    fn->def_of[new_reg] = new_const;
    fn->def_block[new_reg] = block_idx;
    return new_reg;
}

static inline uint32_t opt_strength_reduction_pass(Function *fn) {
    uint32_t count = 0;
    licm_build_def_block(fn);
    
    // To emit a new constant we need a fresh instruction, but mutating existing ones is cleaner.
    // If we change MUL x, 2 to ADD x, x, no new instrs are needed!
    for (uint32_t bi = 0; bi < fn->n_blocks; bi++) {
        Block *blk = fn->blocks[bi];
        if (!blk || !blk->reachable) continue;
        for (Instr *ins = blk->head; ins; ins = ins->next) {
            if (ins->dead) continue;
            if (ins->is_float) continue;
            
            if (ins->op == OP_MUL && ins->n_src == 2) {
                Instr *d0 = fn->def_of[ins->src[0]];
                Instr *d1 = fn->def_of[ins->src[1]];
                
                if (d1 && d1->op == OP_CONST && d1->imm == 2) {
                    if (g_emit_smt_proofs) {
                        smt_prove_ir_strength_reduction("ir_mul2_add", OP_MUL, OP_ADD, 2, 0, 64, ins->dst);
                    }
                    ins->op = OP_ADD;
                    ins->src[1] = ins->src[0]; 
                    count++;
                } else if (d0 && d0->op == OP_CONST && d0->imm == 2) {
                    if (g_emit_smt_proofs) {
                        smt_prove_ir_strength_reduction("ir_mul2_add_comm", OP_MUL, OP_ADD, 2, 0, 64, ins->dst);
                    }
                    ins->op = OP_ADD;
                    ins->src[0] = ins->src[1]; 
                    count++;
                } else if (d1 && d1->op == OP_CONST && opt_is_power_of_2(d1->imm)) {
                    int64_t imm = d1->imm;
                    int64_t shift = opt_log2_exact(imm);
                    if (g_emit_smt_proofs) {
                        smt_prove_ir_strength_reduction("ir_mul_shl", OP_MUL, OP_SHL, imm, shift, 64, ins->dst);
                    }
                    ins->op = OP_SHL;
                    ins->src[1] = opt_create_const(fn, blk, bi, ins, shift);
                    count++;
                } else if (d0 && d0->op == OP_CONST && opt_is_power_of_2(d0->imm)) {
                    int64_t imm = d0->imm;
                    int64_t shift = opt_log2_exact(imm);
                    if (g_emit_smt_proofs) {
                        smt_prove_ir_strength_reduction("ir_mul_shl_comm", OP_MUL, OP_SHL, imm, shift, 64, ins->dst);
                    }
                    ins->op = OP_SHL;
                    ins->src[0] = ins->src[1]; // SHL takes value in 0, shift in 1
                    ins->src[1] = opt_create_const(fn, blk, bi, ins, shift);
                    count++;
                }
            } else if (ins->op == OP_DIV && ins->n_src == 2 && (ins->ir_type == IR_TY_U32 || ins->ir_type == IR_TY_U64)) {
                Instr *d1 = fn->def_of[ins->src[1]];
                if (d1 && d1->op == OP_CONST && opt_is_power_of_2(d1->imm)) {
                    int64_t imm = d1->imm;
                    int64_t shift = opt_log2_exact(imm);
                    if (g_emit_smt_proofs) {
                        smt_prove_ir_strength_reduction("ir_div_shr", OP_DIV, OP_SHR, imm, shift, 64, ins->dst);
                    }
                    ins->op = OP_SHR;
                    ins->src[1] = opt_create_const(fn, blk, bi, ins, shift);
                    count++;
                }
            } else if (ins->op == OP_MOD && ins->n_src == 2 && (ins->ir_type == IR_TY_U32 || ins->ir_type == IR_TY_U64)) {
                Instr *d1 = fn->def_of[ins->src[1]];
                if (d1 && d1->op == OP_CONST && opt_is_power_of_2(d1->imm)) {
                    int64_t imm = d1->imm;
                    if (g_emit_smt_proofs) {
                        smt_prove_ir_strength_reduction("ir_mod_band", OP_MOD, OP_BAND, imm, imm - 1, 64, ins->dst);
                    }
                    ins->op = OP_BAND;
                    ins->src[1] = opt_create_const(fn, blk, bi, ins, imm - 1);
                    count++;
                }
            }
        }
    }
    return count;
}

static inline uint32_t opt_peephole_pass(Function *fn) {
    uint32_t count = 0;
    licm_build_def_block(fn);
    for (uint32_t bi = 0; bi < fn->n_blocks; bi++) {
        Block *blk = fn->blocks[bi];
        if (!blk || !blk->reachable) continue;
        for (Instr *ins = blk->head; ins; ins = ins->next) {
            if (ins->dead) continue;
            if (ins->is_float) continue;
            
            // Algebraic Identities: x - x -> CONST 0, x ^ x -> CONST 0
            if ((ins->op == OP_SUB || ins->op == OP_BXOR) && ins->n_src == 2 && ins->src[0] == ins->src[1]) {
                if (g_emit_smt_proofs) {
                    smt_prove_ir_peephole("ir_peep_self_zero", ins->op, OP_CONST, 0, 0, 0, 1, 64, ins->dst);
                }
                ins->op = OP_CONST;
                ins->imm = 0;
                ins->n_src = 0;
                count++;
                continue;
            }

            // Algebraic Identities: x & x -> COPY x, x | x -> COPY x
            if ((ins->op == OP_BAND || ins->op == OP_BOR) && ins->n_src == 2 && ins->src[0] == ins->src[1]) {
                if (g_emit_smt_proofs) {
                    smt_prove_ir_peephole("ir_peep_self_copy", ins->op, OP_COPY, 0, 0, 0, 0, 64, ins->dst);
                }
                ins->op = OP_COPY;
                ins->n_src = 1;
                count++;
                continue;
            }

            // Bitwise Complement Identities: x & ~x -> CONST 0
            if (ins->op == OP_BAND && ins->n_src == 2) {
                Instr *d0 = fn->def_of[ins->src[0]];
                Instr *d1 = fn->def_of[ins->src[1]];
                if ((d0 && d0->op == OP_BNOT && d0->n_src == 1 && d0->src[0] == ins->src[1]) ||
                    (d1 && d1->op == OP_BNOT && d1->n_src == 1 && d1->src[0] == ins->src[0])) {
                    if (g_emit_smt_proofs) {
                        smt_prove_ir_peephole("ir_peep_band_not_self", ins->op, OP_CONST, 0, 0, 0, 1, 64, ins->dst);
                    }
                    ins->op = OP_CONST;
                    ins->imm = 0;
                    ins->n_src = 0;
                    count++;
                    continue;
                }
            }

            // Bitwise Complement Identities: x | ~x -> CONST -1, x ^ ~x -> CONST -1
            if ((ins->op == OP_BOR || ins->op == OP_BXOR) && ins->n_src == 2) {
                Instr *d0 = fn->def_of[ins->src[0]];
                Instr *d1 = fn->def_of[ins->src[1]];
                if ((d0 && d0->op == OP_BNOT && d0->n_src == 1 && d0->src[0] == ins->src[1]) ||
                    (d1 && d1->op == OP_BNOT && d1->n_src == 1 && d1->src[0] == ins->src[0])) {
                    if (g_emit_smt_proofs) {
                        smt_prove_ir_peephole("ir_peep_bor_not_self", ins->op, OP_CONST, -1, -1, 0, 1, 64, ins->dst);
                    }
                    ins->op = OP_CONST;
                    ins->imm = -1;
                    ins->n_src = 0;
                    count++;
                    continue;
                }
            }

            // Double Negation: ~(~x) -> COPY x
            if (ins->op == OP_BNOT && ins->n_src == 1) {
                Instr *d0 = fn->def_of[ins->src[0]];
                if (d0 && d0->op == OP_BNOT && d0->n_src == 1) {
                    if (g_emit_smt_proofs) {
                        smt_prove_ir_peephole("ir_peep_double_bnot", ins->op, OP_COPY, 0, 0, 0, 0, 64, ins->dst);
                    }
                    ins->op = OP_COPY;
                    ins->src[0] = d0->src[0];
                    ins->n_src = 1;
                    count++;
                    continue;
                }
            }

            // Comparison Normalization: CONST op X -> X swapped_op CONST
            if ((ins->op == OP_EQ || ins->op == OP_NE || ins->op == OP_LT || ins->op == OP_LE || ins->op == OP_GT || ins->op == OP_GE) && ins->n_src == 2) {
                Instr *d0 = fn->def_of[ins->src[0]];
                Instr *d1 = fn->def_of[ins->src[1]];
                if (d0 && d0->op == OP_CONST && (!d1 || d1->op != OP_CONST)) {
                    RegID tmp = ins->src[0];
                    ins->src[0] = ins->src[1];
                    ins->src[1] = tmp;
                    switch (ins->op) {
                        case OP_LT: ins->op = OP_GT; break;
                        case OP_LE: ins->op = OP_GE; break;
                        case OP_GT: ins->op = OP_LT; break;
                        case OP_GE: ins->op = OP_LE; break;
                        default: break; /* OP_EQ, OP_NE are symmetric */
                    }
                    count++;
                }
            }
            
            // ADD x, 0 -> COPY x etc.
            if (ins->op == OP_ADD || ins->op == OP_SUB || ins->op == OP_BOR || ins->op == OP_BXOR || ins->op == OP_SHL || ins->op == OP_SHR) {
                Instr *d1 = (ins->n_src > 1) ? fn->def_of[ins->src[1]] : NULL;
                Instr *d0 = (ins->n_src > 0) ? fn->def_of[ins->src[0]] : NULL;
                
                if (d1 && d1->op == OP_CONST && d1->imm == 0) {
                    if (ins->op != OP_SHL && ins->op != OP_SHR) { // EXPLICIT FIX: Do not convert SHL/SHR by 0 to OP_COPY
                        if (g_emit_smt_proofs) {
                            smt_prove_ir_peephole("ir_peep_op_zero", ins->op, OP_COPY, 0, 0, 1, 0, 64, ins->dst);
                        }
                        ins->op = OP_COPY;
                        ins->n_src = 1; // Drop the 0
                        count++;
                    }
                } else if (ins->op != OP_SUB && ins->op != OP_SHL && ins->op != OP_SHR && d0 && d0->op == OP_CONST && d0->imm == 0) {
                    if (g_emit_smt_proofs) {
                        smt_prove_ir_peephole("ir_peep_zero_op", ins->op, OP_COPY, 0, 0, 1, 0, 64, ins->dst);
                    }
                    ins->op = OP_COPY;
                    ins->src[0] = ins->src[1];
                    ins->n_src = 1;
                    count++;
                }
            }
            
            // MUL x, 1 -> COPY x; DIV x, 1 -> COPY x
            if (ins->op == OP_MUL || ins->op == OP_DIV) {
                Instr *d1 = fn->def_of[ins->src[1]];
                Instr *d0 = fn->def_of[ins->src[0]];
                
                if (d1 && d1->op == OP_CONST && d1->imm == 1) {
                    if (g_emit_smt_proofs) {
                        smt_prove_ir_peephole("ir_peep_op_one", ins->op, OP_COPY, 1, 0, 1, 0, 64, ins->dst);
                    }
                    ins->op = OP_COPY;
                    ins->n_src = 1;
                    count++;
                } else if (ins->op == OP_MUL && d0 && d0->op == OP_CONST && d0->imm == 1) {
                    if (g_emit_smt_proofs) {
                        smt_prove_ir_peephole("ir_peep_one_mul", ins->op, OP_COPY, 1, 0, 1, 0, 64, ins->dst);
                    }
                    ins->op = OP_COPY;
                    ins->src[0] = ins->src[1];
                    ins->n_src = 1;
                    count++;
                }
            }
            
            // MUL x, 0 -> CONST 0; BAND x, 0 -> CONST 0
            if (ins->op == OP_MUL || ins->op == OP_BAND) {
                Instr *d1 = fn->def_of[ins->src[1]];
                Instr *d0 = fn->def_of[ins->src[0]];
                if ((d1 && d1->op == OP_CONST && d1->imm == 0) || 
                    (d0 && d0->op == OP_CONST && d0->imm == 0)) {
                    if (g_emit_smt_proofs) {
                        smt_prove_ir_peephole("ir_peep_op_zero_const", ins->op, OP_CONST, 0, 0, 1, 1, 64, ins->dst);
                    }
                    ins->op = OP_CONST;
                    ins->imm = 0;
                    ins->n_src = 0;
                    count++;
                } else if (d1 && d1->op == OP_CONST && d1->imm == -1) { // BAND x, -1 -> COPY x
                    if (g_emit_smt_proofs) {
                        smt_prove_ir_peephole("ir_peep_band_neg1", ins->op, OP_COPY, -1, 0, 1, 0, 64, ins->dst);
                    }
                    ins->op = OP_COPY;
                    ins->n_src = 1;
                    count++;
                } else if (d0 && d0->op == OP_CONST && d0->imm == -1) { // BAND -1, x -> COPY x
                    if (g_emit_smt_proofs) {
                        smt_prove_ir_peephole("ir_peep_neg1_band", ins->op, OP_COPY, -1, 0, 1, 0, 64, ins->dst);
                    }
                    ins->op = OP_COPY;
                    ins->src[0] = ins->src[1];
                    ins->n_src = 1;
                    count++;
                }
            }

            // BOR x, -1 -> CONST -1
            if (ins->op == OP_BOR && ins->n_src == 2) {
                Instr *d1 = fn->def_of[ins->src[1]];
                Instr *d0 = fn->def_of[ins->src[0]];
                if ((d1 && d1->op == OP_CONST && d1->imm == -1) || 
                    (d0 && d0->op == OP_CONST && d0->imm == -1)) {
                    if (g_emit_smt_proofs) {
                        smt_prove_ir_peephole("ir_peep_bor_neg1", ins->op, OP_CONST, -1, -1, 1, 1, 64, ins->dst);
                    }
                    ins->op = OP_CONST;
                    ins->imm = -1;
                    ins->n_src = 0;
                    count++;
                }
            }

            // BXOR x, -1 -> BNOT x
            if (ins->op == OP_BXOR && ins->n_src == 2) {
                Instr *d1 = fn->def_of[ins->src[1]];
                Instr *d0 = fn->def_of[ins->src[0]];
                if (d1 && d1->op == OP_CONST && d1->imm == -1) {
                    if (g_emit_smt_proofs) {
                        smt_prove_ir_peephole("ir_peep_bxor_neg1", ins->op, OP_BNOT, -1, 0, 1, 0, 64, ins->dst);
                    }
                    ins->op = OP_BNOT;
                    ins->n_src = 1;
                    count++;
                } else if (d0 && d0->op == OP_CONST && d0->imm == -1) {
                    if (g_emit_smt_proofs) {
                        smt_prove_ir_peephole("ir_peep_neg1_bxor", ins->op, OP_BNOT, -1, 0, 1, 0, 64, ins->dst);
                    }
                    ins->op = OP_BNOT;
                    ins->src[0] = ins->src[1];
                    ins->n_src = 1;
                    count++;
                }
            }

            // Comparison Identities: x == x -> CONST 1, x != x -> CONST 0, etc.
            if ((ins->op == OP_EQ || ins->op == OP_NE || ins->op == OP_LT || ins->op == OP_LE || ins->op == OP_GT || ins->op == OP_GE) && ins->n_src == 2 && ins->src[0] == ins->src[1]) {
                Opcode orig_op = ins->op;
                if (g_emit_smt_proofs) {
                    smt_prove_ir_peephole("ir_peep_cmp_self", ins->op, OP_CONST, 0, (orig_op == OP_EQ || orig_op == OP_LE || orig_op == OP_GE) ? 1 : 0, 0, 1, 64, ins->dst);
                }
                ins->op = OP_CONST;
                ins->imm = (orig_op == OP_EQ || orig_op == OP_LE || orig_op == OP_GE) ? 1 : 0;
                ins->n_src = 0;
                count++;
            }

            // Shift Identities: x << 0 -> COPY x, x >> 0 -> COPY x
            if ((ins->op == OP_SHL || ins->op == OP_SHR) && ins->n_src == 2) {
                Instr *d1 = fn->def_of[ins->src[1]];
                if (d1 && d1->op == OP_CONST && d1->imm == 0) {
                    if (g_emit_smt_proofs) {
                        smt_prove_ir_peephole("ir_peep_shift_zero", ins->op, OP_COPY, 0, 0, 1, 0, 64, ins->dst);
                    }
                    ins->op = OP_COPY;
                    ins->n_src = 1;
                    count++;
                }
            }
        }
    }
    return count;
}

static inline uint32_t opt_address_mode_folding_pass(Function *fn) {
    uint32_t count = 0;
    licm_build_def_block(fn);
    for (uint32_t bi = 0; bi < fn->n_blocks; bi++) {
        Block *blk = fn->blocks[bi];
        if (!blk || !blk->reachable) continue;
        for (Instr *ins = blk->head; ins; ins = ins->next) {
            if (ins->dead) continue;
            
            if (ins->op == OP_LOAD || ins->op == OP_STORE) {
                RegID addr_reg = (ins->op == OP_LOAD) ? ins->src[0] : ins->src[1];
                if (addr_reg == 0 || addr_reg >= MAX_INSTRS) continue;
                
                Instr *def_addr = fn->def_of[addr_reg];
                if (def_addr && def_addr->op == OP_ADD && def_addr->n_src == 2) {
                    RegID s0 = def_addr->src[0];
                    RegID s1 = def_addr->src[1];
                    if (s0 >= MAX_INSTRS || s1 >= MAX_INSTRS) continue;
                    
                    Instr *d0 = fn->def_of[s0];
                    Instr *d1 = fn->def_of[s1];
                    
                    RegID base_reg = 0;
                    int64_t disp = 0;
                    bool matched = false;
                    
                    if (d1 && d1->op == OP_CONST) {
                        base_reg = s0;
                        disp = d1->imm;
                        matched = true;
                    } else if (d0 && d0->op == OP_CONST) {
                        base_reg = s1;
                        disp = d0->imm;
                        matched = true;
                    }
                    
                    if (matched && base_reg != 0) {
                        /* Displacement boundary check for x86-64 sign-extended ModRM limit */
                        if (disp >= -2147483648LL && disp <= 2147483647LL) {
                            ins->amf.folded = true;
                            ins->amf.base = base_reg;
                            ins->amf.disp = disp;
                            
                            /* Update src of LOAD/STORE to use base register instead of computed pointer.
                             * This drops use-count of the intermediate OP_ADD, allowing DCE to sweep it. */
                            if (ins->op == OP_LOAD) {
                                ins->src[0] = base_reg;
                            } else {
                                ins->src[1] = base_reg;
                            }
                            count++;
                        }
                    }
                }
            }
        }
    }
    return count;
}

#endif
