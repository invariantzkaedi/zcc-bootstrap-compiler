/*
 * ir_to_x86.c — ZCC IR-to-x86_64 Lowering Backend
 *
 * Walks the ir_module_t and generates System V x86-64 assembly,
 * completely replacing the AST-based codegen in part4.c.
 *
 * v2: Linear-scan register allocator (regalloc.c) assigns physical
 *     registers to %tN temporaries where possible, eliminating
 *     redundant load/store pairs.  %stack_* locals are unchanged.
 */

#include "ir.h"
#include "regalloc.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static const char *preg_name32(PhysReg r) {
    if (r == PREG_RBX) return "ebx";
    if (r == PREG_R12) return "r12d";
    if (r == PREG_R13) return "r13d";
    if (r == PREG_R14) return "r14d";
    if (r == PREG_R15) return "r15d";
    if (r == PREG_R10) return "r10d";
    if (r == PREG_R11) return "r11d";
    return preg_name(r);
}
typedef struct {
    char name[IR_NAME_MAX];
    int offset;
} ir_var_t;

static ir_var_t *vars = 0;
static int max_vars = 0;
static int num_vars = 0;
static int next_offset_from_rbp = -8;

static int get_or_create_var_sz(const char *name, int sz) {
    int i;
    if (!name || name[0] == '\0' || name[0] == '-') return 0;
    
    if (strncmp(name, "%stack_", 7) == 0) {
        return atoi(name + 7);
    }
    
    for (i = 0; i < num_vars; i++) {
        if (strcmp(vars[i].name, name) == 0) return vars[i].offset;
    }
    
    if (num_vars >= max_vars) {
        max_vars = (max_vars == 0) ? 2048 : max_vars * 2;
        ir_var_t *new_vars = (ir_var_t *)realloc(vars, max_vars * sizeof(ir_var_t));
        if (!new_vars) {
            fprintf(stderr, "\n[FATAL] IR Backend: Variable limit exceeded and out of memory!\n");
            fprintf(stderr, "Tried to allocate %d variables.\n", max_vars);
            exit(1);
        }
        vars = new_vars;
    }
    
    if (sz < 8) sz = 8;
    if (sz >= 64) {
        while ((-next_offset_from_rbp) % 64 != 0) {
            next_offset_from_rbp -= 8;
        }
        next_offset_from_rbp -= (sz - 8);
    } else if (sz >= 32) {
        while ((-next_offset_from_rbp) % 32 != 0) {
            next_offset_from_rbp -= 8;
        }
        next_offset_from_rbp -= (sz - 8);
    } else if (sz >= 16) {
        next_offset_from_rbp -= (sz - 8);
    }
    int off;
    strncpy(vars[num_vars].name, name, IR_NAME_MAX - 1);
    vars[num_vars].name[IR_NAME_MAX - 1] = '\0';
    vars[num_vars].offset = next_offset_from_rbp;
    off = vars[num_vars].offset;
    next_offset_from_rbp -= 8;
    num_vars++;
    return off;
}

static int get_or_create_var(const char *name) {
    return get_or_create_var_sz(name, 8);
}

static void load_operand_ymm(FILE *out, const char *src, const char *dst_ymm) {
    int off = get_or_create_var_sz(src, 32);
    fprintf(out, "    vmovupd %d(%%rbp), %%%s\n", off, dst_ymm);
}

static void store_result_ymm(FILE *out, const char *dst, const char *src_ymm) {
    int off = get_or_create_var_sz(dst, 32);
    fprintf(out, "    vmovupd %%%s, %d(%%rbp)\n", src_ymm, off);
}

static void load_operand_zmm(FILE *out, const char *src, const char *dst_zmm) {
    int off = get_or_create_var_sz(src, 64);
    fprintf(out, "    vmovupd %d(%%rbp), %%%s\n", off, dst_zmm);
}

static void store_result_zmm(FILE *out, const char *dst, const char *src_zmm) {
    int off = get_or_create_var_sz(dst, 64);
    fprintf(out, "    vmovupd %%%s, %d(%%rbp)\n", src_zmm, off);
}

/* ── Register-aware operand helpers ──────────────────────────────────── */

static int is_constant_num(const char *src) {
    if (!src || src[0] == '\0') return 0;
    int i = 0;
    if (src[0] == '$') i++;
    if (src[i] == '-' || src[i] == '+') i++;
    if (src[i] == '\0') return 0;
    for (; src[i]; i++) {
        if (src[i] < '0' || src[i] > '9') return 0;
    }
    return 1;
}

/*
 * Emit code to load operand `src` into x86 register `dst_reg`.
 * If `src` has a physical register assigned by the allocator, emit a
 * register-to-register move.  Otherwise fall back to the stack slot.
 *
 * `ra` may be NULL (disabled / non-IR path).
 */
static void load_operand(FILE *out, const char *src, const char *dst_reg,
                         const RegAllocator *ra) {
    if (is_constant_num(src)) {
        const char *p = (src[0] == '$') ? src + 1 : src;
        fprintf(out, "    movq $%s, %s\n", p, dst_reg);
        return;
    }
    if (ra) {
        PhysReg pr = ra_get(ra, src);
        if (pr != PREG_NONE) {
            const char *pname = preg_name(pr);
            if (strcmp(pname, dst_reg + 1) != 0) /* avoid "movq %rbx, %rbx" */
                fprintf(out, "    movq %%%s, %s\n", pname, dst_reg);
            return;
        }
    }
    /* Stack slot fallback */
    int off = get_or_create_var(src);
    fprintf(out, "    movq %d(%%rbp), %s\n", off, dst_reg);
}

/*
 * Emit code to store x86 register `src_reg` into the location for `dst`.
 * If `dst` has a physical register, emit reg→reg.  Otherwise stack slot.
 */
static void store_result(FILE *out, const char *dst, const char *src_reg,
                         const RegAllocator *ra) {
    if (ra) {
        PhysReg pr = ra_get(ra, dst);
        if (pr != PREG_NONE) {
            const char *pname = preg_name(pr);
            if (strcmp(pname, src_reg + 1) != 0)
                fprintf(out, "    movq %s, %%%s\n", src_reg, pname);
            return;
        }
    }
    int off = get_or_create_var(dst);
    fprintf(out, "    movq %s, %d(%%rbp)\n", src_reg, off);
}

static void load_operand_xmm(FILE *out, const char *src, const char *dst_reg, ir_type_t ty, const RegAllocator *ra) {
    int is_f32 = (ty == IR_TY_F32);
    const char *mov_op = is_f32 ? "movss" : "movsd";
    if (ra) {
        PhysReg pr = ra_get(ra, src);
        if (pr != PREG_NONE) {
            const char *pname = preg_name(pr);
            if (strcmp(pname, dst_reg + 1) != 0) {
                if (pr >= PREG_XMM0) fprintf(out, "    %s %%%s, %s\n", mov_op, pname, dst_reg);
                else                 fprintf(out, "    movq %%%s, %s\n", pname, dst_reg);
            }
            return;
        }
    }
    int off = get_or_create_var(src);
    fprintf(out, "    %s %d(%%rbp), %s\n", mov_op, off, dst_reg);
}

static void store_result_xmm(FILE *out, const char *dst, const char *src_reg, ir_type_t ty, const RegAllocator *ra) {
    int is_f32 = (ty == IR_TY_F32);
    const char *mov_op = is_f32 ? "movss" : "movsd";
    if (ra) {
        PhysReg pr = ra_get(ra, dst);
        if (pr != PREG_NONE) {
            const char *pname = preg_name(pr);
            if (strcmp(pname, src_reg + 1) != 0) {
                if (pr >= PREG_XMM0) fprintf(out, "    %s %s, %%%s\n", mov_op, src_reg, pname);
                else                 fprintf(out, "    movq %s, %%%s\n", src_reg, pname);
            }
            return;
        }
    }
    int off = get_or_create_var(dst);
    fprintf(out, "    %s %s, %d(%%rbp)\n", mov_op, src_reg, off);
}

/*
 * Emit a binary arithmetic operand for src2: either a direct memory
 * operand (e.g. "addq -16(%rbp), %rax") or a register-to-register op.
 * Returns non-zero if the op was emitted inline; the caller does NOT
 * need to do anything else for src2.
 *
 * Only used for commutative/simple binary ops (ADD, SUB, MUL, AND, OR, XOR).
 */
static void emit_src2(FILE *out, const char *mnemonic, const char *src2,
                      const RegAllocator *ra) {
    if (is_constant_num(src2)) {
        const char *p = (src2[0] == '$') ? src2 + 1 : src2;
        fprintf(out, "    %s $%s, %%rax\n", mnemonic, p);
        return;
    }
    if (ra) {
        PhysReg pr = ra_get(ra, src2);
        if (pr != PREG_NONE) {
            fprintf(out, "    %s %%%s, %%rax\n", mnemonic, preg_name(pr));
            return;
        }
    }
    int off2 = get_or_create_var(src2);
    fprintf(out, "    %s %d(%%rbp), %%rax\n", mnemonic, off2);
}

/* ── Address-load helper (unchanged from v1) ─────────────────────────── */

static void load_address(FILE *out, const char *src, const char *reg) {
    if (strncmp(src, "%stack_", 7) == 0) {
        int off = get_or_create_var(src);
        fprintf(out, "    leaq %d(%%rbp), %s\n", off, reg);
    } else if (strncmp(src, "%t", 2) == 0 || (src[0] == 't' && src[1] >= '0' && src[1] <= '9')) {
        /* A temp holding an address: load its value (the pointer) */
        int off = get_or_create_var(src);
        fprintf(out, "    movq %d(%%rbp), %s\n", off, reg);
    } else {
        const char *name = src;
        if (name[0] == '%') name++; /* remove '%' prefix for globals */
        fprintf(out, "    leaq %s(%%rip), %s\n", name, reg);
    }
}

/* Address-load that is register-aware for %t temporaries holding pointers */
static void load_address_ra(FILE *out, const char *src, const char *reg,
                             const RegAllocator *ra) {
    if ((strncmp(src, "%t", 2) == 0 || (src[0] == 't' && src[1] >= '0' && src[1] <= '9')) && ra) {
        PhysReg pr = ra_get(ra, src);
        if (pr != PREG_NONE) {
            const char *pname = preg_name(pr);
            if (strcmp(pname, reg + 1) != 0)
                fprintf(out, "    movq %%%s, %s\n", pname, reg);
            return;
        }
    }
    load_address(out, src, reg);
}

#include "avx512_qw_peephole.c"
#include "avx512_caxpy_peephole.c"

/* Callee-save register tables — match get_callee_reg() order in part4.c
 * r12=0, r13=1, r14=2, r15=3, rbx=4 */
static const char *callee_regs[5] = {"%r12", "%r13", "%r14", "%r15", "%rbx"};
static const int   callee_flag[5] = {PREG_R12, PREG_R13, PREG_R14, PREG_R15, PREG_RBX};

static int is_unsigned_comparison(ir_func_t *fn, ir_node_t *n) {
    if (ir_type_unsigned(n->type)) return 1;
    ir_node_t *def1 = ir_find_def(fn, n, n->src1);
    ir_node_t *def2 = ir_find_def(fn, n, n->src2);
    if (def1 && ir_type_unsigned(def1->type)) return 1;
    if (def2 && ir_type_unsigned(def2->type)) return 1;
    return 0;
}

static void lower_cvtsi2fd(FILE *out, ir_type_t src_ty, int is_f32, const char *target_xmm, int fn_id, int *lbl_counter) {
    int is_unsigned = ir_type_unsigned(src_ty);
    int src_size = ir_type_bytes(src_ty);
    
    if (is_unsigned) {
        if (src_size == 8) {
            int l1 = (*lbl_counter)++;
            int l2 = (*lbl_counter)++;
            fprintf(out, "    testq %%rax, %%rax\n");
            fprintf(out, "    js .L_itof_%d_%d\n", fn_id, l1);
            if (is_f32) fprintf(out, "    cvtsi2ssq %%rax, %%%s\n", target_xmm);
            else        fprintf(out, "    cvtsi2sdq %%rax, %%%s\n", target_xmm);
            fprintf(out, "    jmp .L_itof_%d_%d\n", fn_id, l2);
            fprintf(out, ".L_itof_%d_%d:\n", fn_id, l1);
            fprintf(out, "    movq %%rax, %%rdx\n");
            fprintf(out, "    shrq $1, %%rdx\n");
            fprintf(out, "    andl $1, %%eax\n");
            fprintf(out, "    orq %%rax, %%rdx\n");
            if (is_f32) {
                fprintf(out, "    cvtsi2ssq %%rdx, %%%s\n", target_xmm);
                fprintf(out, "    addss %%%s, %%%s\n", target_xmm, target_xmm);
            } else {
                fprintf(out, "    cvtsi2sdq %%rdx, %%%s\n", target_xmm);
                fprintf(out, "    addsd %%%s, %%%s\n", target_xmm, target_xmm);
            }
            fprintf(out, ".L_itof_%d_%d:\n", fn_id, l2);
            return;
        } else {
            if (src_size == 4) {
                fprintf(out, "    movl %%eax, %%eax\n");
            } else if (src_size == 2) {
                fprintf(out, "    movzwl %%ax, %%eax\n");
            } else if (src_size == 1) {
                fprintf(out, "    movzbl %%al, %%eax\n");
            }
            if (is_f32) fprintf(out, "    cvtsi2ssq %%rax, %%%s\n", target_xmm);
            else        fprintf(out, "    cvtsi2sdq %%rax, %%%s\n", target_xmm);
            return;
        }
    }
    
    if (src_size == 1) {
        fprintf(out, "    movsbq %%al, %%rax\n");
    } else if (src_size == 2) {
        fprintf(out, "    movswq %%ax, %%rax\n");
    } else if (src_size == 4) {
        fprintf(out, "    movslq %%eax, %%rax\n");
    }
    if (is_f32) {
        fprintf(out, "    cvtsi2ssq %%rax, %%%s\n", target_xmm);
    } else {
        fprintf(out, "    cvtsi2sdq %%rax, %%%s\n", target_xmm);
    }
}

static void lower_cvttfd2si(FILE *out, ir_type_t dst_ty, int is_f32, const char *src_xmm, int fn_id, int *lbl_counter) {
    int is_unsigned = ir_type_unsigned(dst_ty);
    int dst_size = ir_type_bytes(dst_ty);
    
    if (is_unsigned && dst_size == 8) {
        int l1 = (*lbl_counter)++;
        int l2 = (*lbl_counter)++;
        
        if (is_f32) {
            fprintf(out, "    cvtss2sd %%%s, %%xmm0\n", src_xmm);
        } else {
            if (strcmp(src_xmm, "xmm0") != 0) {
                fprintf(out, "    movsd %%%s, %%xmm0\n", src_xmm);
            }
        }
        fprintf(out, "    movsd .Lf64_u64bias(%%rip), %%xmm1\n");
        fprintf(out, "    ucomisd %%xmm1, %%xmm0\n");
        fprintf(out, "    jae .L_ftoi_%d_%d\n", fn_id, l1);
        fprintf(out, "    cvttsd2si %%xmm0, %%rax\n");
        fprintf(out, "    jmp .L_ftoi_%d_%d\n", fn_id, l2);
        fprintf(out, ".L_ftoi_%d_%d:\n", fn_id, l1);
        fprintf(out, "    subsd %%xmm1, %%xmm0\n");
        fprintf(out, "    cvttsd2si %%xmm0, %%rax\n");
        fprintf(out, "    movabsq $0x8000000000000000, %%rdx\n");
        fprintf(out, "    xorq %%rdx, %%rax\n");
        fprintf(out, ".L_ftoi_%d_%d:\n", fn_id, l2);
        return;
    }
    
    if (is_f32) {
        fprintf(out, "    cvttss2si %%%s, %%rax\n", src_xmm);
    } else {
        fprintf(out, "    cvttsd2si %%%s, %%rax\n", src_xmm);
    }
}

/* ── Main lowering entry point ───────────────────────────────────────── */

static int get_param_is_float(ir_func_t *fn, int pnum) {
    if (pnum >= 0 && pnum < 8) {
        ir_type_t ty = fn->param_types[pnum];
        if (ty == IR_TY_F32 || ty == IR_TY_F64) {
            return 1;
        }
        if (ty != IR_TY_VOID) {
            return 0;
        }
    }
    char stack_name[32];
    sprintf(stack_name, "%%stack_%d", -8 * (pnum + 1));
    ir_node_t *n = fn->head;
    while (n) {
        if (n->flags & IRF_DEAD) {
            n = n->next;
            continue;
        }
        if (n->op == IR_ADDR) {
            n = n->next;
            continue;
        }
        if (strcmp(n->dst, stack_name) == 0 ||
            strcmp(n->src1, stack_name) == 0 ||
            strcmp(n->src2, stack_name) == 0) {
            if (n->type == IR_TY_F32 || n->type == IR_TY_F64) {
                return 1;
            }
            return 0;
        }
        n = n->next;
    }
    return 0;
}

static ir_type_t get_operand_type(ir_func_t *fn, ir_node_t *n, const char *src) {
    if (!src || src[0] == '\0') return IR_TY_VOID;
    if (strncmp(src, "%stack_", 7) == 0) {
        int stack_idx = atoi(src + 7);
        int pnum = (-stack_idx / 8) - 1;
        if (pnum >= 0 && pnum < fn->num_params) {
            return get_param_is_float(fn, pnum) ? IR_TY_F64 : IR_TY_I64;
        }
    }
    ir_node_t *def = ir_find_def(fn, n, src);
    if (def) return def->type;
    return IR_TY_VOID;
}

void ir_module_lower_x86(const ir_module_t *mod, FILE *out, int safe_div) {
    int i;
    const char *arg_regs[] = {"%rdi", "%rsi", "%rdx", "%rcx", "%r8", "%r9"};

    fprintf(out, "    .text\n");
    
    for (i = 0; i < mod->func_count; i++) {
        ir_func_t *fn = mod->funcs[i];
        ir_node_t *n;
        int stack_size;
        int arg_idx;
        int call_padding = 0;
        int gp_arg_idx = 0;
        int fp_arg_idx = 0;
        int stack_arg_idx = 0;

        num_vars = 0;
        {
            /* Use the AST-computed stack size directly if available.
             * It accounts for the full extent of all local arrays and structs,
             * which basic block register/var scans cannot see (as they only
             * observe base pointers/accesses). CG-IR-FRAME-001. */
            if (fn->stack_size > 0) {
                next_offset_from_rbp = -(fn->stack_size) - 8;
            } else {
                int min_stack_off = -8 * fn->num_params;
                ir_node_t *scan = fn->head;
                while (scan) {
                    if (scan->flags & IRF_DEAD) {
                        scan = scan->next;
                        continue;
                    }
                    if (strncmp(scan->dst, "%stack_", 7) == 0) {
                        int off = atoi(scan->dst + 7);
                        if (off < min_stack_off) min_stack_off = off;
                    }
                    if (strncmp(scan->src1, "%stack_", 7) == 0) {
                        int off = atoi(scan->src1 + 7);
                        if (off < min_stack_off) min_stack_off = off;
                    }
                    if (strncmp(scan->src2, "%stack_", 7) == 0) {
                        int off = atoi(scan->src2 + 7);
                        if (off < min_stack_off) min_stack_off = off;
                    }
                    scan = scan->next;
                }
                next_offset_from_rbp = min_stack_off - 8;
            }
        }

        /* ── Pass 0: Run linear scan register allocator ── */
        RegAllocator *ra = ra_create();
        ra_run(ra, fn);

        /* ── Pass 1: Allocate stack slots for ALL vars/temps ── */
        /* We still allocate stack slots for ALL temps: allocated temps
         * use their physical register during computation but the slot
         * remains as a spill target if needed by loads/stores.         */
        n = fn->head;
        while (n) {
            if (n->flags & IRF_DEAD) {
                n = n->next;
                continue;
            }
            int sz = (n->type == IR_TY_V8F64 || n->op == IR_VLOAD8 || n->op == IR_VSTORE8) ? 64 :
                     ((n->type == IR_TY_V4F64 || n->op == IR_VLOAD4 || n->op == IR_VSTORE4) ? 32 : 8);
            if (n->dst[0]  != '\0' && n->dst[0]  != '-') get_or_create_var_sz(n->dst, sz);
            if (n->src1[0] != '\0' && n->src1[0] != '-') get_or_create_var_sz(n->src1, sz);
            if (n->src2[0] != '\0' && n->src2[0] != '-') get_or_create_var_sz(n->src2, sz);
            if (n->op == IR_ALLOCA) {
                next_offset_from_rbp -= n->imm;
            }
            n = n->next;
        }
        
        /* ── Task 1: Unified stack frame sizing (matches AST codegen_func) ── */
        /* raw slot bytes consumed so far (next_offset_from_rbp started at -8) */
        int stack_raw = -next_offset_from_rbp - 8; /* bytes for locals/temps */
        stack_size = stack_raw + 40 + 16; /* +40: 5 push slots, +16: ABI scratch CG-IR-019 */
        /* NOTE: variadic +176 is NOT applied here — ir_func_t has no is_variadic
         * field and the IR lowering path never handles variadic functions directly.
         * Variadic call-site setup is handled at the call instruction level. */
        if (stack_size < 256) stack_size = 256; /* minimum frame size */
        stack_size = (stack_size + 15) & ~15;   /* 16-byte align */

        /* ── Prologue ── */
        fprintf(out, "    .globl %s\n", fn->name);
        fprintf(out, "%s:\n", fn->name);
        fprintf(out, "    pushq %%rbp\n");
        fprintf(out, "    movq %%rsp, %%rbp\n");
        fprintf(out, "    subq $%d, %%rsp\n", stack_size);

        /* ── Task 2: Callee-saves via movq at %rbp-relative offsets ──
         * Mirrors: movq %r12, -(stack_raw + 8*(i+1))(%rbp)
         * (matching get_callee_reg() + codegen_func() in part4.c) */
        for (int ci = 0; ci < 5; ci++) {
            if (ra->used[callee_flag[ci]]) {
                int save_off = -(stack_raw + 8 * (ci + 1));
                fprintf(out, "    movq %s, %d(%%rbp)\n", callee_regs[ci], save_off);
            }
        }
        
        /* Store incoming parameters into their stack slots */
        int gp_param_idx = 0;
        int fp_param_idx = 0;
        int caller_stack_off = 16;
        for (int pnum = 0; pnum < fn->num_params; pnum++) {
            char param_name[32];
            sprintf(param_name, "%%stack_%d", -8 * (pnum + 1));
            int stack_off = get_or_create_var(param_name);
            int is_flt = get_param_is_float(fn, pnum);
            if (is_flt) {
                if (fp_param_idx < 8) {
                    fprintf(out, "    movsd %%xmm%d, %d(%%rbp)\n", fp_param_idx, stack_off);
                    fp_param_idx++;
                } else {
                    fprintf(out, "    movq %d(%%rbp), %%rax\n", caller_stack_off);
                    fprintf(out, "    movq %%rax, %d(%%rbp)\n", stack_off);
                    caller_stack_off += 8;
                }
            } else {
                if (gp_param_idx < 6) {
                    fprintf(out, "    movq %s, %d(%%rbp)\n", arg_regs[gp_param_idx], stack_off);
                    gp_param_idx++;
                } else {
                    fprintf(out, "    movq %d(%%rbp), %%rax\n", caller_stack_off);
                    fprintf(out, "    movq %%rax, %d(%%rbp)\n", stack_off);
                    caller_stack_off += 8;
                }
            }
        }

        arg_idx = 0;
        int has_ret = 0; /* tracks whether an explicit IR_RET was emitted */
        (void)has_ret;

        /* ── Pass 2: Emit assembly ── */
        n = fn->head;
        while (n) {
            /* CG-IR-OPT-001: skip dead nodes */
            if (n->flags & IRF_DEAD) { n = n->next; continue; }
            if (zcc_avx512_qw_gate()) {
                int consumed = zcc_try_emit_avx512_qw_axpy8(out, fn, n, ra);
                if (consumed > 0) {
                    while (consumed-- > 0 && n)
                        n = n->next;
                    continue;
                }
            }
            if (zcc_avx512_caxpy_gate()) {
                int consumed = zcc_try_emit_avx512_caxpy4(out, fn, n, ra);
                if (consumed > 0) {
                    while (consumed-- > 0 && n)
                        n = n->next;
                    continue;
                }
            }
            fprintf(out, "    # %s\n", ir_op_name(n->op));
            switch (n->op) {
                case IR_CONST: {
                    /* Task 3: use movq (not movabsq) to match AST codegen */
#ifdef _WIN32
                    fprintf(out, "    movq $%lld, %%rax\n", n->imm);
#else
                    fprintf(out, "    movq $%ld, %%rax\n", n->imm);
#endif
                    store_result(out, n->dst, "%rax", ra);
                    break;
                }
                case IR_CONST_STR: {
                    fprintf(out, "    leaq %s(%%rip), %%rax\n", n->src1);
                    store_result(out, n->dst, "%rax", ra);
                    break;
                }
                case IR_ADD:
                case IR_SUB:
                case IR_MUL:
                case IR_AND:
                case IR_OR:
                case IR_XOR:
                case IR_SHL:
                case IR_SHR: {
                    load_operand(out, n->src1, "%rax", ra);

                    if (n->op == IR_ADD)        emit_src2(out, "addq",  n->src2, ra);
                    else if (n->op == IR_SUB)   emit_src2(out, "subq",  n->src2, ra);
                    else if (n->op == IR_MUL)   emit_src2(out, "imulq", n->src2, ra);
                    else if (n->op == IR_AND)   emit_src2(out, "andq",  n->src2, ra);
                    else if (n->op == IR_OR)    emit_src2(out, "orq",   n->src2, ra);
                    else if (n->op == IR_XOR)   emit_src2(out, "xorq",  n->src2, ra);
                    else if (n->op == IR_SHL) {
                        /* shift count must be in %cl */
                        load_operand(out, n->src2, "%rcx", ra);
                        if (n->type == IR_TY_I32) fprintf(out, "    shll %%cl, %%eax\n    movslq %%eax, %%rax\n");
                        else if (n->type == IR_TY_U32) fprintf(out, "    shll %%cl, %%eax\n");
                        else if (n->type == IR_TY_I16) fprintf(out, "    shlw %%cl, %%ax\n    movswq %%ax, %%rax\n");
                        else if (n->type == IR_TY_U16) fprintf(out, "    shlw %%cl, %%ax\n");
                        else if (n->type == IR_TY_I8) fprintf(out, "    shlb %%cl, %%al\n    movsbq %%al, %%rax\n");
                        else if (n->type == IR_TY_U8) fprintf(out, "    shlb %%cl, %%al\n");
                        else fprintf(out, "    shlq %%cl, %%rax\n");
                    } else if (n->op == IR_SHR) {
                        load_operand(out, n->src2, "%rcx", ra);
                        if (ir_type_unsigned(n->type)) {
                            if (n->type == IR_TY_U32) fprintf(out, "    shrl %%cl, %%eax\n");
                            else if (n->type == IR_TY_U16) fprintf(out, "    shrw %%cl, %%ax\n");
                            else if (n->type == IR_TY_U8) fprintf(out, "    shrb %%cl, %%al\n");
                            else fprintf(out, "    shrq %%cl, %%rax\n");
                        } else {
                            if (n->type == IR_TY_I32) fprintf(out, "    sarl %%cl, %%eax\n    movslq %%eax, %%rax\n");
                            else if (n->type == IR_TY_I16) fprintf(out, "    sarw %%cl, %%ax\n    movswq %%ax, %%rax\n");
                            else if (n->type == IR_TY_I8) fprintf(out, "    sarb %%cl, %%al\n    movsbq %%al, %%rax\n");
                            else fprintf(out, "    sarq %%cl, %%rax\n");
                        }
                    }
                    store_result(out, n->dst, "%rax", ra);
                    break;
                }
                case IR_EQ:
                case IR_NE:
                case IR_LT:
                case IR_LE:
                case IR_GT:
                case IR_GE: {
                    load_operand(out, n->src1, "%rax", ra);
                    /* comparison: src2 as memory operand or reg */
                    if (ra) {
                        PhysReg pr2 = ra_get(ra, n->src2);
                        if (pr2 != PREG_NONE)
                            fprintf(out, "    cmpq %%%s, %%rax\n", preg_name(pr2));
                        else {
                            int off2 = get_or_create_var(n->src2);
                            fprintf(out, "    cmpq %d(%%rbp), %%rax\n", off2);
                        }
                    } else {
                        int off2 = get_or_create_var(n->src2);
                        fprintf(out, "    cmpq %d(%%rbp), %%rax\n", off2);
                    }
                    int is_uns = is_unsigned_comparison(fn, n);
                    if      (n->op == IR_EQ) fprintf(out, "    sete %%al\n");
                    else if (n->op == IR_NE) fprintf(out, "    setne %%al\n");
                    else if (n->op == IR_LT) fprintf(out, is_uns ? "    setb %%al\n" : "    setl %%al\n");
                    else if (n->op == IR_LE) fprintf(out, is_uns ? "    setbe %%al\n" : "    setle %%al\n");
                    else if (n->op == IR_GT) fprintf(out, is_uns ? "    seta %%al\n" : "    setg %%al\n");
                    else if (n->op == IR_GE) fprintf(out, is_uns ? "    setae %%al\n" : "    setge %%al\n");
                    fprintf(out, "    movzbq %%al, %%rax\n");
                    store_result(out, n->dst, "%rax", ra);
                    break;
                }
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
                    ir_type_t op_ty = get_operand_type(fn, n, n->src1);
                    if (op_ty == IR_TY_VOID) {
                        op_ty = get_operand_type(fn, n, n->src2);
                    }
                    if (op_ty == IR_TY_VOID) {
                        op_ty = IR_TY_F64;
                    }
                    int is_f32 = (op_ty == IR_TY_F32);
                    const char *op_ucomi = is_f32 ? "ucomiss" : "ucomisd";
                    load_operand_xmm(out, n->src1, "%xmm1", op_ty, ra);
                    load_operand_xmm(out, n->src2, "%xmm0", op_ty, ra);
                    fprintf(out, "    %s %%xmm0, %%xmm1\n", op_ucomi);
                    switch (n->op) {
                    case IR_FCMP_OEQ: fprintf(out, "    sete %%al\n    setnp %%r11b\n    andb %%r11b, %%al\n"); break;
                    case IR_FCMP_UNE: fprintf(out, "    setne %%al\n    setp %%r11b\n    orb %%r11b, %%al\n"); break;
                    case IR_FCMP_OLT: fprintf(out, "    setb %%al\n    setnp %%r11b\n    andb %%r11b, %%al\n"); break;
                    case IR_FCMP_OLE: fprintf(out, "    setbe %%al\n    setnp %%r11b\n    andb %%r11b, %%al\n"); break;
                    case IR_FCMP_OGT: fprintf(out, "    seta %%al\n    setnp %%r11b\n    andb %%r11b, %%al\n"); break;
                    case IR_FCMP_OGE: fprintf(out, "    setae %%al\n    setnp %%r11b\n    andb %%r11b, %%al\n"); break;
                    case IR_FCMP_ORD: fprintf(out, "    setnp %%al\n"); break;
                    case IR_FCMP_UNO: fprintf(out, "    setp %%al\n"); break;
                    case IR_FCMP_UEQ: fprintf(out, "    sete %%al\n    setp %%r11b\n    orb %%r11b, %%al\n"); break;
                    case IR_FCMP_ONE: fprintf(out, "    setne %%al\n    setnp %%r11b\n    andb %%r11b, %%al\n"); break;
                    case IR_FCMP_ULT: fprintf(out, "    setb %%al\n    setp %%r11b\n    orb %%r11b, %%al\n"); break;
                    case IR_FCMP_ULE: fprintf(out, "    setbe %%al\n    setp %%r11b\n    orb %%r11b, %%al\n"); break;
                    case IR_FCMP_UGT: fprintf(out, "    seta %%al\n    setp %%r11b\n    orb %%r11b, %%al\n"); break;
                    case IR_FCMP_UGE: fprintf(out, "    setae %%al\n    setp %%r11b\n    orb %%r11b, %%al\n"); break;
                    default: break;
                    }
                    fprintf(out, "    movzbq %%al, %%rax\n");
                    store_result(out, n->dst, "%rax", ra);
                    break;
                }
                case IR_DIV:
                case IR_MOD: {
                    load_operand(out, n->src1, "%rax", ra);
                    /* divisor: must be in a register or memory for idivq/divq */
                    int is_32 = (n->type == IR_TY_I32 || n->type == IR_TY_U32);
                    int sdiv_lbl = -1;
                    if (safe_div) {
                        static int sdiv_lbl_counter = 0;
                        sdiv_lbl = sdiv_lbl_counter++;
                        PhysReg pr2 = PREG_NONE;
                        if (ra) {
                            pr2 = ra_get(ra, n->src2);
                        }
                        if (pr2 != PREG_NONE) {
                            if (is_32) fprintf(out, "    testl %%%s, %%%s\n", preg_name32(pr2), preg_name32(pr2));
                            else       fprintf(out, "    testq %%%s, %%%s\n", preg_name(pr2), preg_name(pr2));
                        } else {
                            int off2 = get_or_create_var(n->src2);
                            if (is_32) fprintf(out, "    cmpl $0, %d(%%rbp)\n", off2);
                            else       fprintf(out, "    cmpq $0, %d(%%rbp)\n", off2);
                        }
                        fprintf(out, "    jne .Lsdiv_ok_%d\n", sdiv_lbl);
#if ZCC_UPGRADE_DIV
                        fprintf(out, "    movq %%rax, %%rdi\n");
                        fprintf(out, "    movq %%r11, %%rsi\n");
                        fprintf(out, "    movq $0, %%rdx\n");
                        fprintf(out, "    movq $0, %%rcx\n");
                        fprintf(out, "    call zcc_upgrade_div_i64\n");
#else
                        if (is_32) {
                            fprintf(out, "    xorl %%eax, %%eax\n");
                            fprintf(out, "    xorl %%edx, %%edx\n");
                        } else {
                            fprintf(out, "    xorq %%rax, %%rax\n");
                            fprintf(out, "    xorq %%rdx, %%rdx\n");
                        }
#endif
                        fprintf(out, "    jmp .Lsdiv_end_%d\n", sdiv_lbl);
                        fprintf(out, ".Lsdiv_ok_%d:\n", sdiv_lbl);
                    }

                    if (ir_type_unsigned(n->type)) {
                        if (is_32) fprintf(out, "    xorl %%edx, %%edx\n");
                        else       fprintf(out, "    xorq %%rdx, %%rdx\n");
                        
                        if (ra) {
                            PhysReg pr2 = ra_get(ra, n->src2);
                            if (pr2 != PREG_NONE) {
                                if (is_32) fprintf(out, "    divl %%%s\n", preg_name32(pr2));
                                else       fprintf(out, "    divq %%%s\n", preg_name(pr2));
                            } else {
                                int off2 = get_or_create_var(n->src2);
                                if (is_32) fprintf(out, "    divl %d(%%rbp)\n", off2);
                                else       fprintf(out, "    divq %d(%%rbp)\n", off2);
                            }
                        } else {
                            int off2 = get_or_create_var(n->src2);
                            if (is_32) fprintf(out, "    divl %d(%%rbp)\n", off2);
                            else       fprintf(out, "    divq %d(%%rbp)\n", off2);
                        }
                    } else {
                        if (is_32) fprintf(out, "    cltd\n");
                        else       fprintf(out, "    cqo\n");
                        
                        if (ra) {
                            PhysReg pr2 = ra_get(ra, n->src2);
                            if (pr2 != PREG_NONE) {
                                if (is_32) fprintf(out, "    idivl %%%s\n", preg_name32(pr2));
                                else       fprintf(out, "    idivq %%%s\n", preg_name(pr2));
                            } else {
                                int off2 = get_or_create_var(n->src2);
                                if (is_32) fprintf(out, "    idivl %d(%%rbp)\n", off2);
                                else       fprintf(out, "    idivq %d(%%rbp)\n", off2);
                            }
                        } else {
                            int off2 = get_or_create_var(n->src2);
                            if (is_32) fprintf(out, "    idivl %d(%%rbp)\n", off2);
                            else       fprintf(out, "    idivq %d(%%rbp)\n", off2);
                        }
                    }

                    if (safe_div) {
                        fprintf(out, ".Lsdiv_end_%d:\n", sdiv_lbl);
                    }
                    if (n->op == IR_MOD) store_result(out, n->dst, "%rdx", ra);
                    else                 store_result(out, n->dst, "%rax", ra);
                    break;
                }
                case IR_NOT:
                case IR_NEG: {
                    load_operand(out, n->src1, "%rax", ra);
                    if (n->op == IR_NOT) fprintf(out, "    notq %%rax\n");
                    else                 fprintf(out, "    negq %%rax\n");
                    store_result(out, n->dst, "%rax", ra);
                    break;
                }
                case IR_FNEG: {
                    load_operand(out, n->src1, "%rax", ra);
                    if (n->type == IR_TY_F32) {
                        fprintf(out, "    xorl $2147483648, %%eax\n");
                    } else {
                        fprintf(out, "    movabsq $-9223372036854775808, %%r11\n");
                        fprintf(out, "    xorq %%r11, %%rax\n");
                    }
                    store_result(out, n->dst, "%rax", ra);
                    break;
                }
                case IR_LOAD: {
                    load_address_ra(out, n->src1, "%rax", ra);
                    if (n->type == IR_TY_I32 || n->type == IR_TY_U32 || n->type == IR_TY_F32) {
                        fprintf(out, "    movl (%%rax), %%eax\n");
                        if (n->type != IR_TY_F32 && !ir_type_unsigned(n->type)) fprintf(out, "    movslq %%eax, %%rax\n");
                    } else if (n->type == IR_TY_I8 || n->type == IR_TY_U8) {
                        fprintf(out, "    movzbl (%%rax), %%eax\n");
                        if (!ir_type_unsigned(n->type)) fprintf(out, "    movsbq %%al, %%rax\n");
                    } else if (n->type == IR_TY_I16 || n->type == IR_TY_U16) {
                        fprintf(out, "    movzwl (%%rax), %%eax\n");
                        if (!ir_type_unsigned(n->type)) fprintf(out, "    movswq %%ax, %%rax\n");
                    } else {
                        fprintf(out, "    movq (%%rax), %%rax\n");
                    }
                    store_result(out, n->dst, "%rax", ra);
                    break;
                }
                case IR_VLOAD: {
                    load_address_ra(out, n->src1, "%rax", ra);
                    fprintf(out, "    movq (%%rax), %%rax\n");
                    store_result(out, n->dst, "%rax", ra);
                    break;
                }
                case IR_VEXTRACT: {
                    load_operand(out, n->src1, "%rax", ra);
                    fprintf(out, "    shrq $32, %%rax\n");
                    store_result(out, n->dst, "%rax", ra);
                    break;
                }
                case IR_VLOAD4: {
                    load_address_ra(out, n->src1, "%rax", ra);
                    fprintf(out, "    vmovupd (%%rax), %%ymm0\n");
                    store_result_ymm(out, n->dst, "ymm0");
                    break;
                }
                case IR_VSTORE4: {
                    load_operand_ymm(out, n->src1, "ymm0");
                    load_address_ra(out, n->dst, "%rax", ra);
                    fprintf(out, "    vmovupd %%ymm0, (%%rax)\n");
                    break;
                }
                case IR_VLOAD8: {
                    load_address_ra(out, n->src1, "%rax", ra);
                    fprintf(out, "    vmovupd (%%rax), %%zmm0\n");
                    store_result_zmm(out, n->dst, "zmm0");
                    break;
                }
                case IR_VSTORE8: {
                    load_operand_zmm(out, n->src1, "zmm0");
                    load_address_ra(out, n->dst, "%rax", ra);
                    fprintf(out, "    vmovupd %%zmm0, (%%rax)\n");
                    break;
                }
                case IR_VFADD: {
                    if (n->type == IR_TY_V8F64) {
                        load_operand_zmm(out, n->src1, "zmm0");
                        load_operand_zmm(out, n->src2, "zmm1");
                        fprintf(out, "    vaddpd %%zmm1, %%zmm0, %%zmm0\n");
                        store_result_zmm(out, n->dst, "zmm0");
                    } else {
                        load_operand_ymm(out, n->src1, "ymm0");
                        load_operand_ymm(out, n->src2, "ymm1");
                        fprintf(out, "    vaddpd %%ymm1, %%ymm0, %%ymm0\n");
                        store_result_ymm(out, n->dst, "ymm0");
                    }
                    break;
                }
                case IR_VFSUB: {
                    if (n->type == IR_TY_V8F64) {
                        load_operand_zmm(out, n->src1, "zmm0");
                        load_operand_zmm(out, n->src2, "zmm1");
#ifdef ZCC_MUT_VFSUB_TO_ADD
                        fprintf(out, "    vaddpd %%zmm1, %%zmm0, %%zmm0\n");
#else
                        fprintf(out, "    vsubpd %%zmm1, %%zmm0, %%zmm0\n");
#endif
                        store_result_zmm(out, n->dst, "zmm0");
                    } else {
                        load_operand_ymm(out, n->src1, "ymm0");
                        load_operand_ymm(out, n->src2, "ymm1");
#ifdef ZCC_MUT_VFSUB_TO_ADD
                        /* MUT-G3-S1-01: Invert vector subtraction to addition */
                        fprintf(out, "    vaddpd %%ymm1, %%ymm0, %%ymm0\n");
#else
                        fprintf(out, "    vsubpd %%ymm1, %%ymm0, %%ymm0\n");
#endif
                        store_result_ymm(out, n->dst, "ymm0");
                    }
                    break;
                }
                case IR_VFMUL: {
                    if (n->type == IR_TY_V8F64) {
                        load_operand_zmm(out, n->src1, "zmm0");
                        load_operand_zmm(out, n->src2, "zmm1");
                        fprintf(out, "    vmulpd %%zmm1, %%zmm0, %%zmm0\n");
                        store_result_zmm(out, n->dst, "zmm0");
                    } else {
                        load_operand_ymm(out, n->src1, "ymm0");
                        load_operand_ymm(out, n->src2, "ymm1");
                        fprintf(out, "    vmulpd %%ymm1, %%ymm0, %%ymm0\n");
                        store_result_ymm(out, n->dst, "ymm0");
                    }
                    break;
                }
                case IR_VFMA: {
                    /* dst = (src1 * src2) + label (addend) */
                    if (n->type == IR_TY_V8F64) {
                        load_operand_zmm(out, n->src1, "zmm0");
                        load_operand_zmm(out, n->src2, "zmm1");
                        load_operand_zmm(out, n->label, "zmm2");
                        fprintf(out, "    vfmadd213pd %%zmm1, %%zmm2, %%zmm0\n");
                        store_result_zmm(out, n->dst, "zmm0");
                    } else {
                        load_operand_ymm(out, n->src1, "ymm0");
                        load_operand_ymm(out, n->src2, "ymm1");
                        load_operand_ymm(out, n->label, "ymm2");
                        fprintf(out, "    vfmadd213pd %%ymm1, %%ymm2, %%ymm0\n");
                        store_result_ymm(out, n->dst, "ymm0");
                    }
                    break;
                }
                case IR_ADDR: {
                    if (strncmp(n->src1, "%stack_", 7) == 0) {
                        int off = get_or_create_var(n->src1);
                        fprintf(out, "    leaq %d(%%rbp), %%rax\n", off);
                    } else {
                        load_address_ra(out, n->src1, "%rax", ra);
                    }
                    store_result(out, n->dst, "%rax", ra);
                    break;
                }
                case IR_STORE: {
                    if (n->imm > 8 && n->imm <= 16) {
                        load_address_ra(out, n->dst, "%rax", ra);
                        int off_src = get_or_create_var(n->src1);
                        fprintf(out, "    leaq %d(%%rbp), %%rcx\n", off_src);
                        fprintf(out, "    movq 0(%%rcx), %%r10\n");
                        fprintf(out, "    movq %%r10, 0(%%rax)\n");
                        fprintf(out, "    movq 8(%%rcx), %%r10\n");
                        fprintf(out, "    movq %%r10, 8(%%rax)\n");
                    } else {
                        /* src1 = value, dst = address */
                        load_operand(out, n->src1, "%rcx", ra);
                        load_address_ra(out, n->dst, "%rax", ra);
                        if (n->type == IR_TY_I32 || n->type == IR_TY_U32 || n->type == IR_TY_F32)
                            fprintf(out, "    movl %%ecx, (%%rax)\n");
                        else if (n->type == IR_TY_I16 || n->type == IR_TY_U16)
                            fprintf(out, "    movw %%cx, (%%rax)\n");
                        else if (n->type == IR_TY_I8 || n->type == IR_TY_U8)
                            fprintf(out, "    movb %%cl, (%%rax)\n");
                        else
                            fprintf(out, "    movq %%rcx, (%%rax)\n");
                    }
                    break;
                }
                case IR_ALLOCA: {
                    int offd = get_or_create_var(n->dst);
                    fprintf(out, "    leaq %d(%%rbp), %%rax\n", offd - (int)n->imm);
                    store_result(out, n->dst, "%rax", ra);
                    break;
                }
                case IR_FPEXT: {
                    load_operand_xmm(out, n->src1, "%xmm0", IR_TY_F32, ra);
                    fprintf(out, "    cvtss2sd %%xmm0, %%xmm0\n");
                    store_result_xmm(out, n->dst, "%xmm0", IR_TY_F64, ra);
                    break;
                }
                case IR_FPTRUNC: {
                    load_operand_xmm(out, n->src1, "%xmm0", IR_TY_F64, ra);
                    fprintf(out, "    cvtsd2ss %%xmm0, %%xmm0\n");
                    store_result_xmm(out, n->dst, "%xmm0", IR_TY_F32, ra);
                    break;
                }
                case IR_COPY:
                case IR_CAST: {
                    ir_type_t src_ty = IR_TY_VOID;
                    if (n->src1[0] != '\0') {
                        if (strncmp(n->src1, "%stack_", 7) == 0) {
                            int stack_idx = atoi(n->src1 + 7);
                            int pnum = (-stack_idx / 8) - 1;
                            if (pnum >= 0 && pnum < fn->num_params) {
                                src_ty = get_param_is_float(fn, pnum) ? IR_TY_F64 : IR_TY_I64;
                            }
                        } else {
                            ir_node_t *def = ir_find_def(fn, n, n->src1);
                            if (def) src_ty = def->type;
                        }
                    }
                    int is_src_flt = (src_ty == IR_TY_F32 || src_ty == IR_TY_F64);
                    int is_dst_flt = (n->type == IR_TY_F32 || n->type == IR_TY_F64);

                    if (is_dst_flt || is_src_flt) {
                        if (is_dst_flt && is_src_flt) {
                            load_operand_xmm(out, n->src1, "%xmm0", src_ty, ra);
                            if (src_ty == IR_TY_F32 && n->type == IR_TY_F64) {
                                fprintf(out, "    cvtss2sd %%xmm0, %%xmm0\n");
                            } else if (src_ty == IR_TY_F64 && n->type == IR_TY_F32) {
                                fprintf(out, "    cvtsd2ss %%xmm0, %%xmm0\n");
                            }
                            store_result_xmm(out, n->dst, "%xmm0", n->type, ra);
                        } else if (is_dst_flt) {
                            load_operand(out, n->src1, "%rax", ra);
                            lower_cvtsi2fd(out, src_ty, n->type == IR_TY_F32, "xmm0", fn->id, &fn->lbl_counter);
                            store_result_xmm(out, n->dst, "%xmm0", n->type, ra);
                        } else {
                            load_operand_xmm(out, n->src1, "%xmm0", src_ty, ra);
                            lower_cvttfd2si(out, n->type, src_ty == IR_TY_F32, "xmm0", fn->id, &fn->lbl_counter);
                            store_result(out, n->dst, "%rax", ra);
                        }
                    } else {
                        load_operand(out, n->src1, "%rax", ra);
                        if (n->op == IR_CAST) {
                            if (n->type == IR_TY_I8) fprintf(out, "    movsbl %%al, %%eax\n    movsbq %%al, %%rax\n");
                            else if (n->type == IR_TY_U8) fprintf(out, "    movzbl %%al, %%eax\n");
                            else if (n->type == IR_TY_I16) fprintf(out, "    movswl %%ax, %%eax\n    movswq %%ax, %%rax\n");
                            else if (n->type == IR_TY_U16) fprintf(out, "    movzwl %%ax, %%eax\n");
                            else if (n->type == IR_TY_I32) fprintf(out, "    movslq %%eax, %%rax\n");
                            else if (n->type == IR_TY_U32) fprintf(out, "    movl %%eax, %%eax\n");
                        }
                        store_result(out, n->dst, "%rax", ra);
                    }
                    break;
                }
                case IR_LABEL: {
                    fprintf(out, "%s:\n", n->label);
                    break;
                }
                case IR_BR: {
                    fprintf(out, "    jmp %s\n", n->label);
                    break;
                }
                case IR_BR_IF: {
                    load_operand(out, n->src1, "%rax", ra);
                    fprintf(out, "    cmpq $0, %%rax\n");
                    fprintf(out, "    je %s\n", n->label);
                    break;
                }
                case IR_ARG: {
                    if (arg_idx == 0) {
                        int sim_gp = 0;
                        int sim_fp = 0;
                        int sim_stack = 0;
                        ir_node_t *scan = n;
                        while (scan && scan->op == IR_ARG) {
                            int is_flt = (scan->type == IR_TY_F32 || scan->type == IR_TY_F64);
                            if (is_flt) {
                                if (sim_fp < 8) sim_fp++;
                                else            sim_stack++;
                            } else {
                                if (sim_gp < 6) sim_gp++;
                                else            sim_stack++;
                            }
                            scan = scan->next;
                        }
                        if (sim_stack % 2 != 0) {
                            call_padding = 8;
                        } else {
                            call_padding = 0;
                        }
                        int alloc_size = sim_stack * 8 + call_padding;
                        if (alloc_size > 0) {
                            fprintf(out, "    subq $%d, %%rsp\n", alloc_size);
                        }
                        gp_arg_idx = 0;
                        fp_arg_idx = 0;
                        stack_arg_idx = 0;
                    }

                    int is_flt = (n->type == IR_TY_F32 || n->type == IR_TY_F64);
                    if (is_flt) {
                        if (fp_arg_idx < 8) {
                            char xmm_reg[16];
                            sprintf(xmm_reg, "%%xmm%d", fp_arg_idx);
                            load_operand_xmm(out, n->src1, xmm_reg, n->type, ra);
                            fp_arg_idx++;
                        } else {
                            load_operand(out, n->src1, "%rax", ra);
                            int offset = stack_arg_idx * 8;
                            fprintf(out, "    movq %%rax, %d(%%rsp)\n", offset);
                            stack_arg_idx++;
                        }
                    } else {
                        if (gp_arg_idx < 6) {
                            load_operand(out, n->src1, "%rax", ra);
                            fprintf(out, "    movq %%rax, %s\n", arg_regs[gp_arg_idx]);
                            gp_arg_idx++;
                        } else {
                            load_operand(out, n->src1, "%rax", ra);
                            int offset = stack_arg_idx * 8;
                            fprintf(out, "    movq %%rax, %d(%%rsp)\n", offset);
                            stack_arg_idx++;
                        }
                    }
                    arg_idx++;
                    break;
                }
                case IR_CALL: {
                    int val_al = fp_arg_idx > 8 ? 8 : fp_arg_idx;
                    fprintf(out, "    movb $%d, %%al\n", val_al);
                    if (n->label[0] == '%') {
                        load_operand(out, n->label, "%r10", ra);
                        fprintf(out, "    call *%%r10\n"); /* Task 3: call not callq */
                    } else {
                        fprintf(out, "    call %s\n", n->label); /* Task 3: call not callq */
                    }
                    int cleanup_size = stack_arg_idx * 8 + call_padding;
                    if (cleanup_size > 0) {
                        fprintf(out, "    addq $%d, %%rsp\n", cleanup_size);
                    }
                    if (n->dst[0] != '\0' && n->dst[0] != '-') {
                        if (n->imm > 8 && n->imm <= 16) {
                            int off = get_or_create_var_sz(n->dst, 16);
                            fprintf(out, "    movq %%rax, %d(%%rbp)\n", off);
                            fprintf(out, "    movq %%rdx, %d(%%rbp)\n", off + 8);
                        } else if (n->type == IR_TY_F32 || n->type == IR_TY_F64) {
                            store_result_xmm(out, n->dst, "%xmm0", n->type, ra);
                        } else {
                            store_result(out, n->dst, "%rax", ra);
                        }
                    }
                    arg_idx = 0;
                    call_padding = 0;
                    gp_arg_idx = 0;
                    fp_arg_idx = 0;
                    stack_arg_idx = 0;
                    break;
                }
                case IR_RET: {
                    /* CG-IR-OPT-001: IRF_RET_IMM — direct constant return, bypass regalloc */
                    if (n->flags & IRF_RET_IMM) {
#ifdef _WIN32
                        fprintf(out, "    movq $%lld, %%rax\n", n->imm);
#else
                        fprintf(out, "    movq $%ld, %%rax\n", n->imm);
#endif
                    } else if (n->src1[0] != '\0' && n->src1[0] != '-') {
                        if (n->type == IR_TY_F32 || n->type == IR_TY_F64) {
                            load_operand_xmm(out, n->src1, "%xmm0", n->type, ra);
                        } else {
                            load_operand(out, n->src1, "%rax", ra);
                            if (n->type == IR_TY_I8) fprintf(out, "    movsbl %%al, %%eax\n    movsbq %%al, %%rax\n");
                            else if (n->type == IR_TY_U8) fprintf(out, "    movzbl %%al, %%eax\n");
                            else if (n->type == IR_TY_I16) fprintf(out, "    movswl %%ax, %%eax\n    movswq %%ax, %%rax\n");
                            else if (n->type == IR_TY_U16) fprintf(out, "    movzwl %%ax, %%eax\n");
                        }
                    }
                    fprintf(out, "    jmp %s\n", fn->end_label);
                    has_ret = 1;
                    break;
                }
                case IR_RET2: {
                    if (n->src2[0] != '\0') {
                        load_operand(out, n->src1, "%rax", ra);
                        load_operand(out, n->src2, "%rdx", ra);
                    } else if (n->src1[0] != '\0') {
                        load_address_ra(out, n->src1, "%r10", ra);
                        fprintf(out, "    movq 0(%%r10), %%rax\n");
                        fprintf(out, "    movq 8(%%r10), %%rdx\n");
                    }
                    fprintf(out, "    jmp %s\n", fn->end_label);
                    has_ret = 1;
                    break;
                }
                case IR_FCONST: {
#ifdef _WIN32
                    fprintf(out, "    movabsq $%lld, %%rax\n", n->imm);
#else
                    fprintf(out, "    movabsq $%ld, %%rax\n", n->imm);
#endif
                    store_result(out, n->dst, "%rax", ra);
                    break;
                }
                case IR_FADD:
                case IR_FSUB:
                case IR_FMUL:
                case IR_FDIV: {
                    int is_f32 = (n->type == IR_TY_F32);
                    const char *op_suffix = is_f32 ? "ss" : "sd";
                    load_operand_xmm(out, n->src1, "%xmm0", n->type, ra);
                    if (ra) {
                        PhysReg pr2 = ra_get(ra, n->src2);
                        if (pr2 != PREG_NONE && pr2 >= PREG_XMM0) {
                            if      (n->op == IR_FADD) fprintf(out, "    add%s %%%s, %%xmm0\n", op_suffix, preg_name(pr2));
                            else if (n->op == IR_FSUB) fprintf(out, "    sub%s %%%s, %%xmm0\n", op_suffix, preg_name(pr2));
                            else if (n->op == IR_FMUL) fprintf(out, "    mul%s %%%s, %%xmm0\n", op_suffix, preg_name(pr2));
                            else                       fprintf(out, "    div%s %%%s, %%xmm0\n", op_suffix, preg_name(pr2));
                            store_result_xmm(out, n->dst, "%xmm0", n->type, ra);
                            break;
                        }
                    }
                    /* memory operand fallback */
                    int off2 = get_or_create_var(n->src2);
                    if      (n->op == IR_FADD) fprintf(out, "    add%s %d(%%rbp), %%xmm0\n", op_suffix, off2);
                    else if (n->op == IR_FSUB) fprintf(out, "    sub%s %d(%%rbp), %%xmm0\n", op_suffix, off2);
                    else if (n->op == IR_FMUL) fprintf(out, "    mul%s %d(%%rbp), %%xmm0\n", op_suffix, off2);
                    else                       fprintf(out, "    div%s %d(%%rbp), %%xmm0\n", op_suffix, off2);
                    store_result_xmm(out, n->dst, "%xmm0", n->type, ra);
                    break;
                }
                case IR_FMA:
                case IR_FNMA: {
                    int is_f32 = (n->type == IR_TY_F32);
                    const char *op_suffix = is_f32 ? "ss" : "sd";
                    load_operand_xmm(out, n->src1, "%xmm0", n->type, ra);
                    load_operand_xmm(out, n->src2, "%xmm1", n->type, ra);
                    if (n->label[0] != '\0') {
                        load_operand_xmm(out, n->label, "%xmm2", n->type, ra);
                    } else {
                        fprintf(out, "    xorps %%xmm2, %%xmm2\n");
                    }
                    if (n->op == IR_FMA) {
                        fprintf(out, "    vfmadd213%s %%xmm2, %%xmm1, %%xmm0\n", op_suffix);
                    } else {
                        fprintf(out, "    vfnmadd213%s %%xmm2, %%xmm1, %%xmm0\n", op_suffix);
                    }
                    store_result_xmm(out, n->dst, "%xmm0", n->type, ra);
                    break;
                }
                case IR_ITOF: {
                    load_operand(out, n->src1, "%rax", ra);
                    ir_type_t src_ty = IR_TY_I64;
                    if (n->src1[0] != '\0') {
                        ir_node_t *def = ir_find_def(fn, n, n->src1);
                        if (def) src_ty = def->type;
                    }
                    lower_cvtsi2fd(out, src_ty, n->type == IR_TY_F32, "xmm0", fn->id, &fn->lbl_counter);
                    store_result_xmm(out, n->dst, "%xmm0", n->type, ra);
                    break;
                }
                case IR_FTOI: {
                    ir_type_t src_ty = IR_TY_F64;
                    ir_node_t *def = ir_find_def(fn, n, n->src1);
                    if (def) src_ty = def->type;
                    load_operand_xmm(out, n->src1, "%xmm0", src_ty, ra);
                    lower_cvttfd2si(out, n->type, src_ty == IR_TY_F32, "xmm0", fn->id, &fn->lbl_counter);
                    store_result(out, n->dst, "%rax", ra);
                    break;
                }
                default: break;
            }
            n = n->next;
        }
        
        /* Convergence epilogue — all IR_RET paths jmp here */
        fprintf(out, "%s:\n", fn->end_label);
        for (int ci = 4; ci >= 0; ci--) {
            if (ra->used[callee_flag[ci]]) {
                int save_off = -(stack_raw + 8 * (ci + 1));
                fprintf(out, "    movq %d(%%rbp), %s\n", save_off, callee_regs[ci]);
            }
        }
        fprintf(out, "    movq %%rbp, %%rsp\n");
        fprintf(out, "    popq %%rbp\n");
        fprintf(out, "    ret\n");


        ra_free(ra);
    }
}
