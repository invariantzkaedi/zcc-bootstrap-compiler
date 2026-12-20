#include "ctqw_ssa_pass.h"
#include "zcc_ir.h"
#include "zcc_ir_opt_helpers.h"
#include "zcc_opt_metrics.h"
#include "include/zcc_ctqw.h"
#include <math.h>
#include <stdlib.h>
#include <string.h>

static bool is_pinned_barrier(const Instr *ins) {
    if (!ins) return true;
    if (ins->is_param) return true;
    switch (ins->op) {
        case OP_PHI:
        case OP_ALLOCA:
        case OP_CALL:
        case OP_ASM:
        case OP_VLA_ALLOC:
        case OP_RET:
        case OP_BR:
        case OP_CONDBR:
        case OP_PGO_COUNTER_ADDR:
            return true;
        default:
            return false;
    }
}

static int instr_latency_weight(Opcode op) {
    switch (op) {
        case OP_DIV:
        case OP_MOD:
            return 6;
        case OP_LOAD:
            return 5;
        case OP_MUL:
            return 4;
        case OP_SHL:
        case OP_SHR:
        case OP_GEP:
            return 2;
        default:
            return 1;
    }
}

static bool instr_reads_reg(const Instr *ins, RegID r) {
    if (r == 0 || !ins) return false;
    for (uint32_t k = 0; k < ins->n_src && k < MAX_OPERANDS; k++) {
        if (ins->src[k] == r) return true;
    }
    if (ins->amf.folded && ins->amf.base == r) return true;
    return false;
}

static bool is_div_or_mod(Opcode op) {
    return op == OP_DIV || op == OP_MOD;
}

static bool schedule_window(Block *bb, Instr **win, int n, bool use_ctqw) {
    if (!bb || !win || n < 2 || n > CTQW_MAX_SITES) return false;

    uint8_t *dag = calloc((size_t)(n * n), sizeof(uint8_t));
    uint8_t *adj = use_ctqw ? calloc((size_t)(n * n), sizeof(uint8_t)) : NULL;
    int *in_deg = calloc((size_t)n, sizeof(int));
    int *height = calloc((size_t)n, sizeof(int));
    uint8_t *emitted = calloc((size_t)n, sizeof(uint8_t));
    int *order = calloc((size_t)n, sizeof(int));
    double *prob = use_ctqw ? calloc((size_t)n, sizeof(double)) : NULL;
    if (!dag || !in_deg || !height || !emitted || !order || (use_ctqw && (!adj || !prob))) {
        free(dag);
        free(adj);
        free(in_deg);
        free(height);
        free(emitted);
        free(order);
        free(prob);
        return false;
    }

    /* 1. Build exact directed dependency DAG for i < j */
    for (int i = 0; i < n; i++) {
        for (int j = i + 1; j < n; j++) {
            bool edge = false;
            /* RAW */
            if (win[i]->dst != 0 && instr_reads_reg(win[j], win[i]->dst)) {
                edge = true;
            }
            /* Defensive WAW */
            if (win[i]->dst != 0 && win[i]->dst == win[j]->dst) {
                edge = true;
            }
            /* Anti-aliasing store barrier (zcc_ctqw.h v6) */
            if ((win[i]->op == OP_STORE && (win[j]->op == OP_LOAD || win[j]->op == OP_STORE)) ||
                (win[j]->op == OP_STORE && (win[i]->op == OP_LOAD || win[i]->op == OP_STORE))) {
                edge = true;
            }
            /* Trap safety: keep DIV/MOD ordered with other DIV/MOD and STORE */
            if ((is_div_or_mod(win[i]->op) && (is_div_or_mod(win[j]->op) || win[j]->op == OP_STORE)) ||
                (is_div_or_mod(win[j]->op) && win[i]->op == OP_STORE)) {
                edge = true;
            }
            if (edge) {
                dag[i * n + j] = 1;
                in_deg[j]++;
                if (adj) {
                    adj[i * n + j] = 1;
                    adj[j * n + i] = 1;
                }
            }
        }
    }

    /* 2. Bottom-up critical-path heights and marked potential well */
    int marked_site = 0;
    int max_height = -1;
    for (int i = n - 1; i >= 0; i--) {
        int best_succ = 0;
        for (int j = i + 1; j < n; j++) {
            if (dag[i * n + j] && height[j] > best_succ) {
                best_succ = height[j];
            }
        }
        height[i] = instr_latency_weight(win[i]->op) + best_succ;
    }
    for (int i = 0; i < n; i++) {
        if (height[i] > max_height) {
            max_height = height[i];
            marked_site = i;
        }
    }

    /* 3. Optionally evolve in-tree 4th-order Chebyshev unitary CTQW */
    if (use_ctqw) {
        ctqw_state_t st;
        ctqw_hamiltonian_t h;
        ctqw_state_init_superposition(&st, n);
        ctqw_hamiltonian_build(&h, adj, n, marked_site, CTQW_DEFAULT_LAMBDA);
        for (int s = 0; s < CTQW_DEFAULT_STEPS; s++) {
            ctqw_unitary_step(&st, &h, CTQW_DEFAULT_DT);
        }
        for (int i = 0; i < n; i++) {
            prob[i] = st.re[i] * st.re[i] + st.im[i] * st.im[i];
        }
    }

    /* 4. Deterministic DAG topological list scheduling */
    int out_n = 0;
    for (int step = 0; step < n; step++) {
        int best = -1;
        double best_prob = -1.0;
        int best_height = -1;
        for (int i = 0; i < n; i++) {
            if (emitted[i] || in_deg[i] != 0) continue;
            bool better = false;
            if (best < 0) {
                better = true;
            } else if (use_ctqw) {
                if (prob[i] > best_prob + 1e-12 ||
                    (fabs(prob[i] - best_prob) <= 1e-12 &&
                     (height[i] > best_height ||
                      (height[i] == best_height && i < best)))) {
                    better = true;
                }
            } else {
                if (height[i] > best_height ||
                    (height[i] == best_height && i < best)) {
                    better = true;
                }
            }
            if (better) {
                best = i;
                best_prob = use_ctqw ? prob[i] : 0.0;
                best_height = height[i];
            }
        }
        if (best < 0) break;
        emitted[best] = 1;
        order[out_n++] = best;
        for (int j = best + 1; j < n; j++) {
            if (dag[best * n + j]) {
                in_deg[j]--;
            }
        }
    }

    bool changed = false;
    if (out_n == n) {
        bool identity = true;
        for (int k = 0; k < n; k++) {
            if (order[k] != k) {
                identity = false;
                break;
            }
        }
        if (!identity) {
            Instr *before_win = win[0]->prev;
            Instr *after_win = win[n - 1]->next;
            for (int k = 0; k < n; k++) {
                Instr *cur = win[order[k]];
                cur->prev = (k == 0) ? before_win : win[order[k - 1]];
                cur->next = (k == n - 1) ? after_win : win[order[k + 1]];
            }
            if (before_win) {
                before_win->next = win[order[0]];
            } else {
                bb->head = win[order[0]];
            }
            if (after_win) {
                after_win->prev = win[order[n - 1]];
            } else {
                bb->tail = win[order[n - 1]];
            }
            changed = true;
        }
    }

    free(dag);
    free(adj);
    free(in_deg);
    free(height);
    free(emitted);
    free(order);
    free(prob);
    return changed;
}

static bool run_sched_pass(Function *fn, OptMetricsSink *metrics, bool use_ctqw, const char *pass_name) {
    if (!fn) return false;

    const int instr_before = fn_count_instructions(fn);
    const int blocks_before = fn_count_blocks(fn);
    const int64_t t0 = zcc_now_us();
    bool changed = false;

    Instr *win[CTQW_MAX_SITES];

    for (uint32_t bi = 0; bi < fn->n_blocks; bi++) {
        Block *bb = fn->blocks[bi];
        if (!bb || !bb->reachable) continue;

        Instr *cur = bb->head;
        while (cur) {
            while (cur && is_pinned_barrier(cur)) {
                cur = cur->next;
            }
            int win_n = 0;
            while (cur && !is_pinned_barrier(cur) && win_n < CTQW_MAX_SITES) {
                win[win_n++] = cur;
                cur = cur->next;
            }
            if (win_n >= 2) {
                if (schedule_window(bb, win, win_n, use_ctqw)) {
                    changed = true;
                }
            }
        }
    }

    if (changed) {
        rebuild_def_use(fn);
    }

    if (metrics) {
        OptPassMetricRow row = {
            .pass_name = pass_name,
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

bool opt_ctqw_ssa_pass(Function *fn, OptMetricsSink *metrics) {
    return run_sched_pass(fn, metrics, true, "ctqw_ssa");
}

bool opt_list_sched_ssa_pass(Function *fn, OptMetricsSink *metrics) {
    return run_sched_pass(fn, metrics, false, "list_sched");
}
