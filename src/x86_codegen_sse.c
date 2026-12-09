/*
 * x86_codegen_sse.c — SSE2 floating-point code generation
 * =======================================================
 * Emits double-precision scalar instructions (addsd, subsd, mulsd, divsd)
 * and type conversion instructions.
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../ir.h"
#include "../regalloc.h"

void sse_emit_float_binop(FILE *out, const char *op, const char *dst, const char *src1, const char *src2) {
    /* If src1 is the same as dst, we can do op src2, dst */
    if (strcmp(dst, src1) == 0) {
        fprintf(out, "    %s %s, %s\n", op, src2, dst);
    } else if (strcmp(dst, src2) == 0) {
        /* Since floating point subtraction/division are not commutative,
           if dst == src2, we must use a scratch register or swap.
           But usually regalloc ensures dst == src1 for binary ops if we enforce 2-address format,
           or we just move src1 to dst then op src2.
           ZCC usually does: mov src1, dst; op src2, dst. */
        fprintf(out, "    movsd %s, %%xmm7\n", src1);
        fprintf(out, "    %s %s, %%xmm7\n", op, src2);
        fprintf(out, "    movsd %%xmm7, %s\n", dst);
    } else {
        fprintf(out, "    movsd %s, %s\n", src1, dst);
        fprintf(out, "    %s %s, %s\n", op, src2, dst);
    }
}

void sse_emit_cvtsi2sd(FILE *out, const char *dst, const char *src) {
    fprintf(out, "    cvtsi2sd %s, %s\n", src, dst);
}

void sse_emit_cvttsd2si(FILE *out, const char *dst, const char *src) {
    fprintf(out, "    cvttsd2si %s, %s\n", src, dst);
}

typedef struct {
    char val_line[48];
    char label[32];
} FlitPoolEntry;

static int parse_imm_line(const char *line, const char *prefix, const char *suffix, long long *out) {
    size_t plen = strlen(prefix);
    if (!line || strncmp(line, prefix, plen) != 0) return 0;
    const char *p = line + plen;
    if (*p == ' ' || *p == '\t' || *p == '\0') return 0;
    char *endp = NULL;
    long long v = (*p == '-') ? strtoll(p, &endp, 0) : (long long)strtoull(p, &endp, 0);
    if (!endp || endp == p || strcmp(endp, suffix) != 0) return 0;
    if (out) *out = v;
    return 1;
}

static int is_loc_hoistable_prev(const char *m) {
    if (!m || strncmp(m, "    ", 4) != 0) return 0;
    if (m[4] == '.' || strncmp(m, "    call", 8) == 0 || strncmp(m, "    j", 5) == 0 ||
        strncmp(m, "    ret", 7) == 0 || strncmp(m, "    leave", 9) == 0 ||
        strncmp(m, "    rep", 7) == 0 || strncmp(m, "    set", 7) == 0) {
        return 0;
    }
    return 1;
}

static int is_rax_rsp_disjoint_rc_insn(const char *m) {
    if (!m || m[0] == 0) return 0;
    if (strstr(m, "%rax") || strstr(m, "%eax") || strstr(m, "%ax") ||
        strstr(m, "%al") || strstr(m, "%ah") || strstr(m, "%rsp")) {
        return 0;
    }
    if ((strncmp(m, "    movq $", 10) == 0 && strstr(m, ", %r11\n")) ||
        (strncmp(m, "    movq ", 9) == 0 && strstr(m, "(%rbp), %r11\n")) ||
        (strncmp(m, "    movslq ", 11) == 0 && strstr(m, "(%rbp), %r11\n")) ||
        (strncmp(m, "    leaq ", 9) == 0 && strstr(m, "(%rbp), %r11\n")) ||
        strcmp(m, "    xorq %r11, %r11\n") == 0 ||
        (strncmp(m, "    shlq $", 10) == 0 && strstr(m, ", %r11\n")) ||
        (strncmp(m, "    imulq $", 11) == 0 && strstr(m, ", %r11\n")) ||
        strcmp(m, "    addq %r11, %r11\n") == 0 ||
        (strncmp(m, "    movss ", 10) == 0 && strstr(m, "(%rbp), %xmm1\n")) ||
        (strncmp(m, "    movsd ", 10) == 0 && strstr(m, "(%rbp), %xmm1\n"))) {
        return 1;
    }
    return 0;
}

static int compact_peep_lines_ex(char **line_ptrs, int nlines, int hoist_loc) {
    int active = 0;
    for (int i = 0; i < nlines; i++) {
        if (line_ptrs[i][0] != 0) {
            int pos = active;
            line_ptrs[active++] = line_ptrs[i];
            if (hoist_loc && strncmp(line_ptrs[pos], "    .loc ", 9) == 0) {
                int steps = 0;
                while (pos > 0 && steps < 6 && is_loc_hoistable_prev(line_ptrs[pos - 1])) {
                    char *tmp = line_ptrs[pos - 1];
                    line_ptrs[pos - 1] = line_ptrs[pos];
                    line_ptrs[pos] = tmp;
                    pos--;
                    steps++;
                }
            }
        }
    }
    return active;
}

int zcc_x86_peephole_boost(char **line_ptrs, int *nlines_ptr) {
    int nlines = *nlines_ptr;
    int eliminated = 0;
    const char *zopt = getenv("ZCC_OPT");
    if (!zopt || zopt[0] != '1' || nlines < 100) return 0;
    int glvl = (zopt[1] >= '1' && zopt[1] <= '8') ? (zopt[1] - '0') : 8;
    unsigned int pmask = (1U << (glvl + 1)) - 1U;
    int hoist_loc = (zopt[1] == '9') ? 1 : 0;
    int max_bpass = (glvl >= 8) ? 5 : 4;
    FlitPoolEntry *flit_pool = (FlitPoolEntry *)calloc(256, sizeof(FlitPoolEntry));
    if (!flit_pool) return 0;
    int pool_count = 0;

    nlines = compact_peep_lines_ex(line_ptrs, nlines, hoist_loc);

    /* Pass 0a: Normalize 32-bit movabsq $imm, %rax -> movq $imm, %rax (and $0 -> xorl when EFLAGS not live) */
    if (pmask & 0x001U) {
        for (int i = 0; i < nlines; i++) {
            if (strncmp(line_ptrs[i], "    movabsq $", 13) == 0 && strcmp(line_ptrs[i] + strlen(line_ptrs[i]) - 7, ", %rax\n") == 0) {
                char *endp = NULL;
                const char *p = line_ptrs[i] + 13;
                long long imm = (*p == '-') ? strtoll(p, &endp, 0) : (long long)strtoull(p, &endp, 0);
                if (endp && endp > p && strcmp(endp, ", %rax\n") == 0 &&
                    imm >= -2147483648LL && imm <= 2147483647LL) {
                    if (imm == 0) {
                        int k = i + 1;
                        while (k < nlines && (line_ptrs[k][0] == 0 || strncmp(line_ptrs[k], "    .loc ", 9) == 0 || strncmp(line_ptrs[k], "    .file ", 10) == 0)) k++;
                        if (k >= nlines || (strncmp(line_ptrs[k], "    set", 7) != 0 && strncmp(line_ptrs[k], "    cmov", 8) != 0 &&
                            (strncmp(line_ptrs[k], "    j", 5) != 0 || strncmp(line_ptrs[k], "    jmp", 7) == 0))) {
                            sprintf(line_ptrs[i], "    xorl %%eax, %%eax\n");
                        } else {
                            sprintf(line_ptrs[i], "    movq $0, %%rax\n");
                        }
                    } else {
                        sprintf(line_ptrs[i], "    movq $%lld, %%rax\n", imm);
                    }
                }
            }
        }
    }

    /* Pass 0b: Float/Double .rodata Zero-Idiom (pxor) & Constant Pool Deduplication */
    for (int i = 0; (pmask & 0x001U) && i + 5 < nlines; i++) {
        if (strcmp(line_ptrs[i], "    .section .rodata\n") == 0 &&
            (strcmp(line_ptrs[i + 1], "    .p2align 2\n") == 0 || strcmp(line_ptrs[i + 1], "    .p2align 3\n") == 0) &&
            strncmp(line_ptrs[i + 2], ".LS_flit_", 9) == 0 &&
            (strncmp(line_ptrs[i + 3], "    .long ", 10) == 0 || strncmp(line_ptrs[i + 3], "    .quad ", 10) == 0) &&
            strcmp(line_ptrs[i + 4], "    .text\n") == 0 &&
            (strncmp(line_ptrs[i + 5], "    movss .LS_flit_", 19) == 0 || strncmp(line_ptrs[i + 5], "    movsd .LS_flit_", 19) == 0) &&
            strstr(line_ptrs[i + 5], "(%rip), %xmm0\n") != NULL) {

            char lbl_buf[32], ref_lbl[32], mop_buf[16];
            if (sscanf(line_ptrs[i + 2], "%31[^:]:", lbl_buf) != 1 ||
                sscanf(line_ptrs[i + 5], "    %15s %31[^(](%%rip), %%xmm0", mop_buf, ref_lbl) != 2 ||
                strcmp(lbl_buf, ref_lbl) != 0 ||
                (strcmp(mop_buf, "movss") == 0 && strncmp(line_ptrs[i + 3], "    .long ", 10) != 0) ||
                (strcmp(mop_buf, "movsd") == 0 && strncmp(line_ptrs[i + 3], "    .quad ", 10) != 0)) {
                continue;
            }

            if (strcmp(line_ptrs[i + 3], "    .long 0\n") == 0 || strcmp(line_ptrs[i + 3], "    .quad 0\n") == 0) {
                sprintf(line_ptrs[i], "    pxor %%xmm0, %%xmm0\n");
                line_ptrs[i + 1][0] = 0;
                line_ptrs[i + 2][0] = 0;
                line_ptrs[i + 3][0] = 0;
                line_ptrs[i + 4][0] = 0;
                line_ptrs[i + 5][0] = 0;
                eliminated += 5;
                i += 5;
                continue;
            }

            int found_idx = -1;
            for (int p = 0; p < pool_count; p++) {
                if (strcmp(flit_pool[p].val_line, line_ptrs[i + 3]) == 0) {
                    found_idx = p;
                    break;
                }
            }
            if (found_idx >= 0) {
                const char *mop = (strncmp(line_ptrs[i + 5], "    movss", 9) == 0) ? "movss" : "movsd";
                sprintf(line_ptrs[i], "    %s %s(%%rip), %%xmm0\n", mop, flit_pool[found_idx].label);
                line_ptrs[i + 1][0] = 0;
                line_ptrs[i + 2][0] = 0;
                line_ptrs[i + 3][0] = 0;
                line_ptrs[i + 4][0] = 0;
                line_ptrs[i + 5][0] = 0;
                eliminated += 5;
                i += 5;
                continue;
            } else if (pool_count < 256 && strlen(line_ptrs[i + 3]) < 47) {
                strcpy(flit_pool[pool_count].val_line, line_ptrs[i + 3]);
                strcpy(flit_pool[pool_count].label, lbl_buf);
                pool_count++;
            }
        }
    }

    /* Multi-pass fixed-point peephole optimization */
    for (int bpass = 0; bpass < max_bpass; bpass++) {
        nlines = compact_peep_lines_ex(line_ptrs, nlines, hoist_loc);
        for (int i = 0; i < nlines;) {
            char *l1 = line_ptrs[i];
            if (l1[0] == 0) {
                i++;
                continue;
            }

            /* 1a. Local int postfix increment/decrement (10 lines -> 3 lines) */
            if ((pmask & 0x001U) && strncmp(l1, "    leaq ", 9) == 0 && strstr(l1, "(%rbp), %rax\n") && i + 9 < nlines &&
                strcmp(line_ptrs[i + 1], "    pushq %rax\n") == 0 &&
                strcmp(line_ptrs[i + 2], "    movslq (%rax), %rax\n") == 0 &&
                strcmp(line_ptrs[i + 3], "    pushq %rax\n") == 0 &&
                (strcmp(line_ptrs[i + 4], "    addq $1, %rax\n") == 0 || strcmp(line_ptrs[i + 4], "    subq $1, %rax\n") == 0) &&
                strcmp(line_ptrs[i + 5], "    movq %rax, %r11\n") == 0 &&
                strcmp(line_ptrs[i + 6], "    popq %rdx\n") == 0 &&
                strcmp(line_ptrs[i + 7], "    popq %rax\n") == 0 &&
                strcmp(line_ptrs[i + 8], "    movl %r11d, (%rax)\n") == 0 &&
                strcmp(line_ptrs[i + 9], "    movq %rdx, %rax\n") == 0) {
                char disp[64];
                if (sscanf(l1, "    leaq %63[^(](%%rbp), %%rax", disp) == 1) {
                    int step = (strncmp(line_ptrs[i + 4], "    addq", 8) == 0) ? 1 : -1;
                    sprintf(line_ptrs[i], "    movslq %s(%%rbp), %%rax\n", disp);
                    sprintf(line_ptrs[i + 1], "    leaq %d(%%rax), %%r11\n", step);
                    sprintf(line_ptrs[i + 2], "    movl %%r11d, %s(%%rbp)\n", disp);
                    for (int k = 3; k <= 9; k++) line_ptrs[i + k][0] = 0;
                    eliminated += 7;
                    i += 10;
                    continue;
                }
            }

            /* 1b. General pointer/field/global int postfix increment/decrement (9 lines -> 4 lines) */
            if ((pmask & 0x001U) && strcmp(l1, "    pushq %rax\n") == 0 && i + 8 < nlines &&
                strcmp(line_ptrs[i + 1], "    movslq (%rax), %rax\n") == 0 &&
                strcmp(line_ptrs[i + 2], "    pushq %rax\n") == 0 &&
                (strcmp(line_ptrs[i + 3], "    addq $1, %rax\n") == 0 || strcmp(line_ptrs[i + 3], "    subq $1, %rax\n") == 0) &&
                strcmp(line_ptrs[i + 4], "    movq %rax, %r11\n") == 0 &&
                strcmp(line_ptrs[i + 5], "    popq %rdx\n") == 0 &&
                strcmp(line_ptrs[i + 6], "    popq %rax\n") == 0 &&
                strcmp(line_ptrs[i + 7], "    movl %r11d, (%rax)\n") == 0 &&
                strcmp(line_ptrs[i + 8], "    movq %rdx, %rax\n") == 0) {
                int step = (strncmp(line_ptrs[i + 3], "    addq", 8) == 0) ? 1 : -1;
                sprintf(line_ptrs[i], "    movq %%rax, %%rdx\n");
                sprintf(line_ptrs[i + 1], "    movslq (%%rdx), %%rax\n");
                sprintf(line_ptrs[i + 2], "    leaq %d(%%rax), %%r11\n", step);
                sprintf(line_ptrs[i + 3], "    movl %%r11d, (%%rdx)\n");
                for (int k = 4; k <= 8; k++) line_ptrs[i + k][0] = 0;
                eliminated += 5;
                i += 9;
                continue;
            }

            /* 1c. Identity multiplication by 1 after movabsq -> movq normalization */
            if ((pmask & 0x001U) && strcmp(l1, "    pushq %rax\n") == 0 && i + 3 < nlines &&
                strcmp(line_ptrs[i + 1], "    movq $1, %rax\n") == 0) {
                if (strcmp(line_ptrs[i + 2], "    popq %r11\n") == 0 &&
                    strcmp(line_ptrs[i + 3], "    imulq %r11, %rax\n") == 0) {
                    sprintf(line_ptrs[i], "    movq %%rax, %%r11\n");
                    line_ptrs[i + 1][0] = 0; line_ptrs[i + 2][0] = 0; line_ptrs[i + 3][0] = 0;
                    eliminated += 3; i += 4; continue;
                }
                if (i + 4 < nlines && strcmp(line_ptrs[i + 2], "    cltq\n") == 0 &&
                    strcmp(line_ptrs[i + 3], "    popq %r11\n") == 0 &&
                    strcmp(line_ptrs[i + 4], "    imulq %r11, %rax\n") == 0) {
                    sprintf(line_ptrs[i], "    movq %%rax, %%r11\n");
                    line_ptrs[i + 1][0] = 0; line_ptrs[i + 2][0] = 0; line_ptrs[i + 3][0] = 0; line_ptrs[i + 4][0] = 0;
                    eliminated += 4; i += 5; continue;
                }
            }

            /* 2. Push/Load/Pop Quads & Triads */
            if ((pmask & 0x002U) && strcmp(l1, "    pushq %rax\n") == 0) {
                if (i + 3 < nlines && strcmp(line_ptrs[i + 2], "    movq %rax, %r11\n") == 0 &&
                    strcmp(line_ptrs[i + 3], "    popq %rax\n") == 0) {
                    char *l2 = line_ptrs[i + 1];
                    int l2_len = (int)strlen(l2);
                    if (l2_len > 16 && strncmp(l2, "    movq $", 10) == 0 && strcmp(l2 + l2_len - 7, ", %rax\n") == 0) {
                        char imm[64];
                        if (sscanf(l2, "    movq %63[^,]", imm) == 1) {
                            sprintf(line_ptrs[i], "    movq %s, %%r11\n", imm);
                            line_ptrs[i + 1][0] = 0; line_ptrs[i + 2][0] = 0; line_ptrs[i + 3][0] = 0;
                            eliminated += 3; i += 4; continue;
                        }
                    } else if (strcmp(l2, "    xorl %eax, %eax\n") == 0) {
                        sprintf(line_ptrs[i], "    xorq %%r11, %%r11\n");
                        line_ptrs[i + 1][0] = 0; line_ptrs[i + 2][0] = 0; line_ptrs[i + 3][0] = 0;
                        eliminated += 3; i += 4; continue;
                    } else if (strstr(l2, "(%rbp), %rax\n") && (strncmp(l2, "    movslq ", 11) == 0 || strncmp(l2, "    movq ", 9) == 0)) {
                        char op[16], disp[64];
                        if (sscanf(l2, "    %15s %63[^,]", op, disp) == 2) {
                            sprintf(line_ptrs[i], "    %s %s, %%r11\n", op, disp);
                            line_ptrs[i + 1][0] = 0; line_ptrs[i + 2][0] = 0; line_ptrs[i + 3][0] = 0;
                            eliminated += 3; i += 4; continue;
                        }
                    } else if (strstr(l2, "(%rbp), %eax\n") && strncmp(l2, "    movl ", 9) == 0) {
                        char disp[64];
                        if (sscanf(l2, "    movl %63[^,]", disp) == 1) {
                            sprintf(line_ptrs[i], "    movl %s, %%r11d\n", disp);
                            line_ptrs[i + 1][0] = 0; line_ptrs[i + 2][0] = 0; line_ptrs[i + 3][0] = 0;
                            eliminated += 3; i += 4; continue;
                        }
                    }
                }
                if (i + 3 < nlines && strncmp(line_ptrs[i + 1], "    movq $", 10) == 0 &&
                    strlen(line_ptrs[i + 1]) > 16 &&
                    strcmp(line_ptrs[i + 1] + strlen(line_ptrs[i + 1]) - 7, ", %rax\n") == 0 &&
                    strcmp(line_ptrs[i + 2], "    movq %rax, %rcx\n") == 0 &&
                    strcmp(line_ptrs[i + 3], "    popq %rax\n") == 0) {
                    char imm[64];
                    if (sscanf(line_ptrs[i + 1], "    movq %63[^,]", imm) == 1) {
                        sprintf(line_ptrs[i], "    movq %s, %%rcx\n", imm);
                        line_ptrs[i + 1][0] = 0; line_ptrs[i + 2][0] = 0; line_ptrs[i + 3][0] = 0;
                        eliminated += 3; i += 4; continue;
                    }
                }
                if (i + 1 < nlines && strncmp(line_ptrs[i + 1], "    popq ", 9) == 0) {
                    char preg[32];
                    if (sscanf(line_ptrs[i + 1], "    popq %31s", preg) == 1 && preg[0] == '%') {
                        if (strcmp(preg, "%rax") == 0) {
                            line_ptrs[i][0] = 0; line_ptrs[i + 1][0] = 0;
                            eliminated += 2; i += 2; continue;
                        } else {
                            sprintf(line_ptrs[i], "    movq %%rax, %s\n", preg);
                            line_ptrs[i + 1][0] = 0;
                            eliminated += 1; i += 2; continue;
                        }
                    }
                }
                if ((pmask & 0x100U) && i + 2 < nlines && strcmp(line_ptrs[i + 2], "    popq %rax\n") == 0 &&
                    is_rax_rsp_disjoint_rc_insn(line_ptrs[i + 1])) {
                    line_ptrs[i][0] = 0; line_ptrs[i + 2][0] = 0;
                    eliminated += 2; i += 1; continue;
                }
                if ((pmask & 0x100U) && i + 3 < nlines && strcmp(line_ptrs[i + 3], "    popq %rax\n") == 0 &&
                    is_rax_rsp_disjoint_rc_insn(line_ptrs[i + 1]) &&
                    is_rax_rsp_disjoint_rc_insn(line_ptrs[i + 2])) {
                    line_ptrs[i][0] = 0; line_ptrs[i + 3][0] = 0;
                    eliminated += 2; i += 1; continue;
                }
                if (i + 2 < nlines && strcmp(line_ptrs[i + 2], "    popq %r11\n") == 0) {
                    char *l2 = line_ptrs[i + 1];
                    if ((strstr(l2, "(%rbp), %rax\n") && (strncmp(l2, "    movq ", 9) == 0 || strncmp(l2, "    movslq ", 11) == 0 || strncmp(l2, "    leaq ", 9) == 0)) ||
                        ((pmask & 0x100U) && strstr(l2, "(%rip), %rax\n") && (strncmp(l2, "    movq ", 9) == 0 || strncmp(l2, "    movslq ", 11) == 0 || strncmp(l2, "    leaq ", 9) == 0)) ||
                        (strncmp(l2, "    movq $", 10) == 0 && strstr(l2, ", %rax\n")) ||
                        strcmp(l2, "    xorl %eax, %eax\n") == 0) {
                        sprintf(line_ptrs[i], "    movq %%rax, %%r11\n");
                        line_ptrs[i + 2][0] = 0;
                        eliminated += 1; i += 2; continue;
                    }
                }
                if ((pmask & 0x100U) && i + 3 < nlines && strcmp(line_ptrs[i + 3], "    popq %r11\n") == 0) {
                    char *l2 = line_ptrs[i + 1];
                    char *l3 = line_ptrs[i + 2];
                    if (((strstr(l2, "(%rbp), %rax\n") || strstr(l2, "(%rip), %rax\n")) &&
                         (strncmp(l2, "    movq ", 9) == 0 || strncmp(l2, "    movslq ", 11) == 0 || strncmp(l2, "    leaq ", 9) == 0)) &&
                        strncmp(l3, "    addq $", 10) == 0 && strstr(l3, ", %rax\n")) {
                        sprintf(line_ptrs[i], "    movq %%rax, %%r11\n");
                        line_ptrs[i + 3][0] = 0;
                        eliminated += 1; i += 2; continue;
                    }
                }
            }
            if ((pmask & 0x002U) && strcmp(l1, "    cltq\n") == 0 && i + 1 < nlines && strcmp(line_ptrs[i + 1], "    cltq\n") == 0) {
                line_ptrs[i + 1][0] = 0; eliminated += 1; i += 2; continue;
            }

            /* 3. Constant %r11 Index & Offset Algebraic Folding */
            if ((pmask & 0x002U) && strcmp(l1, "    xorq %r11, %r11\n") == 0 && i + 1 < nlines) {
                char *l2 = line_ptrs[i + 1];
                if ((strncmp(l2, "    shlq $", 10) == 0 || strncmp(l2, "    imulq $", 11) == 0) && strstr(l2, ", %r11\n")) {
                    line_ptrs[i + 1][0] = 0; eliminated += 1; i += 2; continue;
                }
                if (strcmp(l2, "    addq %r11, %r11\n") == 0) {
                    line_ptrs[i + 1][0] = 0; eliminated += 1; i += 2; continue;
                }
                if (strcmp(l2, "    addq %r11, %rax\n") == 0 || strcmp(l2, "    subq %r11, %rax\n") == 0) {
                    line_ptrs[i][0] = 0; line_ptrs[i + 1][0] = 0; eliminated += 2; i += 2; continue;
                }
                if (strcmp(l2, "    movq %rax, %r11\n") == 0) {
                    line_ptrs[i][0] = 0; eliminated += 1; i += 1; continue;
                }
            }
            if ((pmask & 0x002U) && strncmp(l1, "    movq $", 10) == 0 && strstr(l1, ", %r11\n") && i + 1 < nlines) {
                long long c = 0, s = 0;
                char *l2 = line_ptrs[i + 1];
                if (parse_imm_line(l1, "    movq $", ", %r11\n", &c)) {
                    if (parse_imm_line(l2, "    shlq $", ", %r11\n", &s) && s >= 0 && s < 62) {
                        long long nc = c << s;
                        if (nc >= -2147483647LL && nc <= 2147483647LL) {
                            sprintf(line_ptrs[i], "    movq $%lld, %%r11\n", nc);
                            line_ptrs[i + 1][0] = 0; eliminated += 1; i += 2; continue;
                        }
                    } else if (strcmp(l2, "    addq %r11, %r11\n") == 0) {
                        long long nc = c * 2;
                        if (nc >= -2147483647LL && nc <= 2147483647LL) {
                            sprintf(line_ptrs[i], "    movq $%lld, %%r11\n", nc);
                            line_ptrs[i + 1][0] = 0; eliminated += 1; i += 2; continue;
                        }
                    } else if (parse_imm_line(l2, "    imulq $", ", %r11\n", &s)) {
                        long long nc = c * s;
                        if (nc >= -2147483647LL && nc <= 2147483647LL) {
                            sprintf(line_ptrs[i], "    movq $%lld, %%r11\n", nc);
                            line_ptrs[i + 1][0] = 0; eliminated += 1; i += 2; continue;
                        }
                    } else if ((strcmp(l2, "    addq %r11, %rax\n") == 0 || strcmp(l2, "    subq %r11, %rax\n") == 0) &&
                               c >= -2147483647LL && c <= 2147483647LL) {
                        const char *aop = (strncmp(l2, "    addq", 8) == 0) ? "addq" : "subq";
                        sprintf(line_ptrs[i], "    %s $%lld, %%rax\n", aop, c);
                        line_ptrs[i + 1][0] = 0; eliminated += 1; i += 2; continue;
                    }
                }
            }

            /* 4a. leaq disp(%rbp), %rax + addq $c, %rax -> leaq (disp+c)(%rbp), %rax */
            if ((pmask & 0x004U) && strncmp(l1, "    leaq ", 9) == 0 && strstr(l1, "(%rbp), %rax\n") && i + 1 < nlines) {
                long long d1 = 0, d2 = 0;
                if (parse_imm_line(l1, "    leaq ", "(%rbp), %rax\n", &d1) &&
                    parse_imm_line(line_ptrs[i + 1], "    addq $", ", %rax\n", &d2)) {
                    sprintf(line_ptrs[i], "    leaq %lld(%%rbp), %%rax\n", d1 + d2);
                    line_ptrs[i + 1][0] = 0; eliminated += 1; i += 2; continue;
                }
            }

            /* 4b. Base-Displacement Local Load & Store Folding */
            if ((pmask & 0x004U) && strncmp(l1, "    leaq ", 9) == 0 && strstr(l1, "(%rbp), %rax\n") && i + 1 < nlines) {
                char disp[64];
                if (sscanf(l1, "    leaq %63[^(](%%rbp), %%rax", disp) == 1) {
                    char *l2 = line_ptrs[i + 1];
                    const char *op = NULL;
                    const char *dest = "%rax";
                    if (strcmp(l2, "    movslq (%rax), %rax\n") == 0) { op = "movslq"; dest = "%rax"; }
                    else if (strcmp(l2, "    movq (%rax), %rax\n") == 0) { op = "movq"; dest = "%rax"; }
                    else if (strcmp(l2, "    movl (%rax), %eax\n") == 0) { op = "movl"; dest = "%eax"; }
                    else if (strcmp(l2, "    movzbl (%rax), %eax\n") == 0) { op = "movzbl"; dest = "%eax"; }
                    else if (strcmp(l2, "    movzwl (%rax), %eax\n") == 0) { op = "movzwl"; dest = "%eax"; }
                    else if (strcmp(l2, "    movsbq (%rax), %rax\n") == 0) { op = "movsbq"; dest = "%rax"; }
                    else if (strcmp(l2, "    movswq (%rax), %rax\n") == 0) { op = "movswq"; dest = "%rax"; }
                    else if (strcmp(l2, "    movss (%rax), %xmm0\n") == 0) { op = "movss"; dest = "%xmm0"; }
                    else if (strcmp(l2, "    movsd (%rax), %xmm0\n") == 0) { op = "movsd"; dest = "%xmm0"; }
                    if (op) {
                        sprintf(line_ptrs[i], "    %s %s(%%rbp), %s\n", op, disp, dest);
                        line_ptrs[i + 1][0] = 0; eliminated += 1; i += 2; continue;
                    }
                    {
                        const char *sop = NULL, *src = NULL;
                        if (strcmp(l2, "    movl %r11d, (%rax)\n") == 0) { sop = "movl"; src = "%r11d"; }
                        else if (strcmp(l2, "    movq %r11, (%rax)\n") == 0) { sop = "movq"; src = "%r11"; }
                        else if (strcmp(l2, "    movb %r11b, (%rax)\n") == 0) { sop = "movb"; src = "%r11b"; }
                        else if (strcmp(l2, "    movw %r11w, (%rax)\n") == 0) { sop = "movw"; src = "%r11w"; }
                        if (sop) {
                            sprintf(line_ptrs[i], "    %s %s, %s(%%rbp)\n", sop, src, disp);
                            line_ptrs[i + 1][0] = 0; eliminated += 1; i += 2; continue;
                        }
                    }
                }
            }

            /* 4c. Consecutive addq $c1, %rax + addq $c2, %rax & Struct-Member Offset Load/Store Folding */
            if ((pmask & 0x004U) && strncmp(l1, "    addq $", 10) == 0 && strstr(l1, ", %rax\n") && i + 1 < nlines) {
                long long d1 = 0, d2 = 0;
                char *l2 = line_ptrs[i + 1];
                if (parse_imm_line(l1, "    addq $", ", %rax\n", &d1) &&
                    parse_imm_line(l2, "    addq $", ", %rax\n", &d2)) {
                    long long sum = d1 + d2;
                    if (sum == 0) {
                        line_ptrs[i][0] = 0; line_ptrs[i + 1][0] = 0; eliminated += 2; i += 2; continue;
                    } else if (sum >= -2147483647LL && sum <= 2147483647LL) {
                        sprintf(line_ptrs[i], "    addq $%lld, %%rax\n", sum);
                        line_ptrs[i + 1][0] = 0; eliminated += 1; i += 2; continue;
                    }
                }
                char imm[64], op[16], dst[16];
                if (sscanf(l1, "    addq $%63[^,], %%rax", imm) == 1) {
                    if (strstr(l2, " (%rax), %") &&
                        (strncmp(l2, "    movq (", 10) == 0 || strncmp(l2, "    movslq (", 12) == 0 ||
                         strncmp(l2, "    movl (", 10) == 0 || strncmp(l2, "    movzbl (", 12) == 0 ||
                         strncmp(l2, "    movzwl (", 12) == 0 || strncmp(l2, "    movsbq (", 12) == 0 ||
                         strncmp(l2, "    movswq (", 12) == 0 || strncmp(l2, "    movss (", 11) == 0 ||
                         strncmp(l2, "    movsd (", 11) == 0) &&
                        sscanf(l2, "    %15s (%%rax), %15s", op, dst) == 2) {
                        sprintf(line_ptrs[i], "    %s %s(%%rax), %s\n", op, imm, dst);
                        line_ptrs[i + 1][0] = 0; eliminated += 1; i += 2; continue;
                    }
                    if (i + 2 < nlines && strcmp(l2, "    popq %r11\n") == 0) {
                        char *l3 = line_ptrs[i + 2];
                        const char *sop = NULL, *src = NULL;
                        if (strcmp(l3, "    movl %r11d, (%rax)\n") == 0) { sop = "movl"; src = "%r11d"; }
                        else if (strcmp(l3, "    movq %r11, (%rax)\n") == 0) { sop = "movq"; src = "%r11"; }
                        else if (strcmp(l3, "    movb %r11b, (%rax)\n") == 0) { sop = "movb"; src = "%r11b"; }
                        else if (strcmp(l3, "    movw %r11w, (%rax)\n") == 0) { sop = "movw"; src = "%r11w"; }
                        if (sop) {
                            sprintf(line_ptrs[i], "    popq %%r11\n");
                            sprintf(line_ptrs[i + 1], "    %s %s, %s(%%rax)\n", sop, src, imm);
                            line_ptrs[i + 2][0] = 0; eliminated += 1; i += 2; continue;
                        }
                    }
                }
            }

            /* 5a. Redundant GPR<->XMM Roundtrip & Direct XMM Store */
            if ((pmask & 0x008U) && (strcmp(l1, "    movd %xmm0, %eax\n") == 0 || strcmp(l1, "    movq %xmm0, %rax\n") == 0) && i + 1 < nlines) {
                if (strcmp(line_ptrs[i + 1], "    movd %eax, %xmm0\n") == 0 || strcmp(line_ptrs[i + 1], "    movq %rax, %xmm0\n") == 0) {
                    line_ptrs[i + 1][0] = 0; eliminated += 1;
                    if (i + 2 < nlines && (strcmp(line_ptrs[i + 2], "    subq $8, %rsp\n") == 0 ||
                                           strcmp(line_ptrs[i + 2], "    movss (%rsp), %xmm1\n") == 0 ||
                                           strcmp(line_ptrs[i + 2], "    movsd (%rsp), %xmm1\n") == 0)) {
                        line_ptrs[i][0] = 0; eliminated += 1;
                    }
                    i += 2; continue;
                }
            }
            if ((pmask & 0x008U) && (strcmp(l1, "    movd %xmm0, %eax\n") == 0 || strcmp(l1, "    movq %xmm0, %rax\n") == 0) &&
                i + 2 < nlines && strcmp(line_ptrs[i + 1], "    movq %rax, %r11\n") == 0) {
                char *l3 = line_ptrs[i + 2];
                int is_f32_store = (strncmp(l3, "    movl %r11d, ", 16) == 0);
                int is_f64_store = (strncmp(l3, "    movq %r11, ", 15) == 0 && strncmp(l1, "    movq", 8) == 0);
                if ((is_f32_store || is_f64_store) && (strstr(l3, "(%rbp)\n") || strstr(l3, "(%rax)\n"))) {
                    const char *xop = is_f64_store ? "movsd" : "movss";
                    int mlen = is_f64_store ? 15 : 16;
                    char mem[64];
                    if (sscanf(l3 + mlen, "%63s", mem) == 1) {
                        char orig_l1[32];
                        strcpy(orig_l1, l1);
                        sprintf(line_ptrs[i], "    %s %%xmm0, %s\n", xop, mem);
                        strcpy(line_ptrs[i + 1], orig_l1);
                        line_ptrs[i + 2][0] = 0; eliminated += 1;
                        if (i + 3 < nlines && strcmp(line_ptrs[i + 3], "    movq %r11, %rax\n") == 0) {
                            line_ptrs[i + 3][0] = 0; eliminated += 1;
                        }
                        i += 1; continue;
                    }
                } else if (i + 3 < nlines && strncmp(l3, "    movq ", 9) == 0 && strstr(l3, "(%rbp), %rax\n")) {
                    char *l4 = line_ptrs[i + 3];
                    int is_f32_ind = (strncmp(l4, "    movl %r11d, ", 16) == 0);
                    int is_f64_ind = (strncmp(l4, "    movq %r11, ", 15) == 0 && strncmp(l1, "    movq", 8) == 0);
                    if ((is_f32_ind || is_f64_ind) && strstr(l4, "(%rax)\n")) {
                        const char *xop = is_f64_ind ? "movsd" : "movss";
                        int mlen = is_f64_ind ? 15 : 16;
                        char load_ln[64], mem[64], orig_l1[32];
                        if (strlen(l3) < 63 && sscanf(l4 + mlen, "%63s", mem) == 1) {
                            strcpy(orig_l1, l1);
                            strcpy(load_ln, l3);
                            strcpy(line_ptrs[i], load_ln);
                            sprintf(line_ptrs[i + 1], "    %s %%xmm0, %s\n", xop, mem);
                            strcpy(line_ptrs[i + 2], orig_l1);
                            line_ptrs[i + 3][0] = 0; eliminated += 1;
                            if (i + 4 < nlines && strcmp(line_ptrs[i + 4], "    movq %r11, %rax\n") == 0) {
                                line_ptrs[i + 4][0] = 0; eliminated += 1;
                            }
                            i += 2; continue;
                        }
                    }
                }
            }

            /* 5b. Bounded-Window SSE Stack Spill Elision */
            if ((pmask & 0x008U) && strcmp(l1, "    subq $8, %rsp\n") == 0 && i + 3 < nlines &&
                (strcmp(line_ptrs[i + 1], "    movss %xmm0, (%rsp)\n") == 0 || strcmp(line_ptrs[i + 1], "    movsd %xmm0, (%rsp)\n") == 0)) {
                int matched_spill = 0;
                int limit = (i + 10 < nlines - 1) ? (i + 10) : (nlines - 2);
                for (int j = i + 2; j <= limit; j++) {
                    char *mj = line_ptrs[j];
                    if (mj[0] == 0) continue;
                    if ((strcmp(mj, "    movss (%rsp), %xmm1\n") == 0 || strcmp(mj, "    movsd (%rsp), %xmm1\n") == 0) &&
                        strcmp(line_ptrs[j + 1], "    addq $8, %rsp\n") == 0) {
                        if (j > i + 2) {
                            sprintf(line_ptrs[i], "    movaps %%xmm0, %%xmm1\n");
                            line_ptrs[i + 1][0] = 0;
                            line_ptrs[j][0] = 0;
                            line_ptrs[j + 1][0] = 0;
                            eliminated += 3;
                            matched_spill = 1;
                        }
                        break;
                    }
                    if (strstr(mj, "%rsp") || strstr(mj, "%xmm1") ||
                        strncmp(mj, "    call", 8) == 0 || strncmp(mj, "    j", 5) == 0 ||
                        strncmp(mj, "    push", 8) == 0 || strncmp(mj, "    pop", 7) == 0 ||
                        strncmp(mj, "    ret", 7) == 0 || mj[0] != ' ') {
                        break;
                    }
                }
                if (matched_spill) {
                    i += 2; continue;
                }
            }

            /* 5c. Dead GPR Mirror before SSE Operation, Direct Float Store & XMM Call Argument Stack Bypass */
            if ((pmask & 0x008U) && (strcmp(l1, "    movq %xmm0, %rax\n") == 0 || strcmp(l1, "    movd %xmm0, %eax\n") == 0) && i + 3 < nlines &&
                strcmp(line_ptrs[i + 1], "    movq %rax, %r11\n") == 0 &&
                strcmp(line_ptrs[i + 2], "    popq %rax\n") == 0 &&
                (strcmp(line_ptrs[i + 3], "    movl %r11d, (%rax)\n") == 0 || strcmp(line_ptrs[i + 3], "    movq %r11, (%rax)\n") == 0)) {
                const char *xst = (strcmp(line_ptrs[i + 3], "    movl %r11d, (%rax)\n") == 0) ? "movss" : "movsd";
                char orig_l1[32];
                strcpy(orig_l1, l1);
                sprintf(line_ptrs[i], "    popq %%rax\n");
                sprintf(line_ptrs[i + 1], "    %s %%xmm0, (%%rax)\n", xst);
                strcpy(line_ptrs[i + 2], orig_l1);
                line_ptrs[i + 3][0] = 0; eliminated += 1;
                if (i + 4 < nlines && strcmp(line_ptrs[i + 4], "    movq %r11, %rax\n") == 0) {
                    line_ptrs[i + 4][0] = 0; eliminated += 1;
                }
                i += 2; continue;
            }
            if ((pmask & 0x008U) && (strcmp(l1, "    movq %xmm0, %rax\n") == 0 || strcmp(l1, "    movd %xmm0, %eax\n") == 0) && i + 3 < nlines &&
                strcmp(line_ptrs[i + 1], "    pushq %rax\n") == 0) {
                int sdepth = 0, found_j = -1;
                char txmm[16] = {0};
                int limit = (i + 28 < nlines - 1) ? (i + 28) : (nlines - 2);
                for (int j = i + 2; j <= limit; j++) {
                    char *mj = line_ptrs[j];
                    if (mj[0] == 0 || strncmp(mj, "    .loc ", 9) == 0 || strncmp(mj, "    .file ", 10) == 0) continue;
                    if (sdepth == 0 && strcmp(mj, "    popq %rax\n") == 0 &&
                        (strncmp(line_ptrs[j + 1], "    movq %rax, %xmm", 19) == 0 || strncmp(line_ptrs[j + 1], "    movd %eax, %xmm", 19) == 0)) {
                        if (sscanf(line_ptrs[j + 1] + 15, "%15s", txmm) == 1) {
                            int touched = 0;
                            for (int k = i + 2; k < j; k++) {
                                if (line_ptrs[k][0] != 0 && strstr(line_ptrs[k], txmm)) { touched = 1; break; }
                            }
                            if (!touched) {
                                int nk = j + 2;
                                while (nk < nlines && (line_ptrs[nk][0] == 0 || strncmp(line_ptrs[nk], "    .loc ", 9) == 0 || strncmp(line_ptrs[nk], "    .file ", 10) == 0 || strncmp(line_ptrs[nk], "    movaps ", 11) == 0)) nk++;
                                if (nk < nlines) {
                                    int nk_len = (int)strlen(line_ptrs[nk]);
                                    if (strcmp(line_ptrs[nk], "    popq %rax\n") == 0 || strcmp(line_ptrs[nk], "    xorl %eax, %eax\n") == 0 ||
                                        (nk_len > 16 && strncmp(line_ptrs[nk], "    movl $", 10) == 0 && strcmp(line_ptrs[nk] + nk_len - 7, ", %eax\n") == 0)) {
                                        found_j = j;
                                    }
                                }
                            }
                        }
                        break;
                    }
                    if (strncmp(mj, "    pushq ", 10) == 0 || strcmp(mj, "    subq $8, %rsp\n") == 0) sdepth++;
                    else if (strncmp(mj, "    popq ", 9) == 0 || strcmp(mj, "    addq $8, %rsp\n") == 0) { if (sdepth == 0) break; sdepth--; }
                    else if (strstr(mj, "%rsp") || strncmp(mj, "    call", 8) == 0 || strncmp(mj, "    j", 5) == 0 || strncmp(mj, "    ret", 7) == 0 || (mj[0] != ' ' && strncmp(mj, ".LS_flit_", 9) != 0 && strncmp(mj, ".LC", 3) != 0)) break;
                }
                if (found_j != -1) {
                    if (strcmp(txmm, "%xmm0") == 0) {
                        line_ptrs[i][0] = 0; line_ptrs[i + 1][0] = 0;
                        line_ptrs[found_j][0] = 0; line_ptrs[found_j + 1][0] = 0;
                        eliminated += 4; i += 2; continue;
                    } else {
                        sprintf(line_ptrs[i], "    movaps %%xmm0, %s\n", txmm);
                        line_ptrs[i + 1][0] = 0;
                        line_ptrs[found_j][0] = 0; line_ptrs[found_j + 1][0] = 0;
                        eliminated += 3; i += 2; continue;
                    }
                }
            }
            if ((pmask & 0x008U) && (strcmp(l1, "    movq %xmm0, %rax\n") == 0 || strcmp(l1, "    movd %xmm0, %eax\n") == 0) && i + 1 < nlines) {
                char *l2 = line_ptrs[i + 1];
                if (strcmp(l2, "    movaps %xmm0, %xmm1\n") == 0 ||
                    strcmp(l2, "    movss (%rsp), %xmm1\n") == 0 ||
                    strcmp(l2, "    movsd (%rsp), %xmm1\n") == 0 ||
                    strncmp(l2, "    addss ", 10) == 0 || strncmp(l2, "    subss ", 10) == 0 ||
                    strncmp(l2, "    mulss ", 10) == 0 || strncmp(l2, "    divss ", 10) == 0 ||
                    strncmp(l2, "    addsd ", 10) == 0 || strncmp(l2, "    subsd ", 10) == 0 ||
                    strncmp(l2, "    mulsd ", 10) == 0 || strncmp(l2, "    divsd ", 10) == 0 ||
                    strncmp(l2, "    ucomiss ", 12) == 0 || strncmp(l2, "    ucomisd ", 12) == 0 ||
                    strncmp(l2, "    cvtss2sd ", 13) == 0 || strncmp(l2, "    cvtsd2ss ", 13) == 0 ||
                    (strcmp(l2, "    subq $8, %rsp\n") == 0 && i + 2 < nlines &&
                     (strcmp(line_ptrs[i + 2], "    movss %xmm0, (%rsp)\n") == 0 || strcmp(line_ptrs[i + 2], "    movsd %xmm0, (%rsp)\n") == 0))) {
                    int k = i + 2;
                    while (k < nlines && (line_ptrs[k][0] == 0 || strncmp(line_ptrs[k], "    .loc ", 9) == 0 || strncmp(line_ptrs[k], "    .file ", 10) == 0 ||
                           strncmp(line_ptrs[k], "    movaps ", 11) == 0 || strncmp(line_ptrs[k], "    movss ", 10) == 0 || strncmp(line_ptrs[k], "    movsd ", 10) == 0 ||
                           strncmp(line_ptrs[k], "    addss ", 10) == 0 || strncmp(line_ptrs[k], "    subss ", 10) == 0 || strncmp(line_ptrs[k], "    mulss ", 10) == 0 || strncmp(line_ptrs[k], "    divss ", 10) == 0 ||
                           strncmp(line_ptrs[k], "    addsd ", 10) == 0 || strncmp(line_ptrs[k], "    subsd ", 10) == 0 || strncmp(line_ptrs[k], "    mulsd ", 10) == 0 || strncmp(line_ptrs[k], "    divsd ", 10) == 0 ||
                           strncmp(line_ptrs[k], "    ucomiss ", 12) == 0 || strncmp(line_ptrs[k], "    ucomisd ", 12) == 0 || strncmp(line_ptrs[k], "    cvtss2sd ", 13) == 0 || strncmp(line_ptrs[k], "    cvtsd2ss ", 13) == 0 ||
                           strcmp(line_ptrs[k], "    pxor %xmm0, %xmm0\n") == 0 || strcmp(line_ptrs[k], "    subq $8, %rsp\n") == 0 || strcmp(line_ptrs[k], "    addq $8, %rsp\n") == 0)) k++;
                    if (k < nlines) {
                        char *nl = line_ptrs[k];
                        int nlen = (int)strlen(nl);
                        if (strcmp(nl, "    movq %xmm0, %rax\n") == 0 || strcmp(nl, "    movd %xmm0, %eax\n") == 0 ||
                            strncmp(nl, "    set", 7) == 0 || strncmp(nl, "    cvttss2si ", 14) == 0 || strncmp(nl, "    cvttsd2si ", 14) == 0 ||
                            strcmp(nl, "    xorl %eax, %eax\n") == 0 || strcmp(nl, "    xorq %rax, %rax\n") == 0 ||
                            (nlen >= 7 && (strcmp(nl + nlen - 7, ", %rax\n") == 0 || strcmp(nl + nlen - 7, ", %eax\n") == 0) &&
                             !strstr(nl, "(%rax)") && !strstr(nl, "(%eax)") &&
                             (strncmp(nl, "    movq $", 10) == 0 || strncmp(nl, "    movl $", 10) == 0 ||
                              ((strncmp(nl, "    mov", 7) == 0 || strncmp(nl, "    lea", 7) == 0) && (strstr(nl, "(%rbp)") || strstr(nl, "(%rip)")))))) {
                            line_ptrs[i][0] = 0; eliminated += 1; i += 1; continue;
                        }
                    }
                }
            }

            /* 6. DPO-Evolved Reverse-Coupled Register Back-Propagation & Commutative Pop Fusion */
            if ((pmask & 0x080U) && (strncmp(l1, "    movss ", 10) == 0 || strncmp(l1, "    movsd ", 10) == 0) &&
                strstr(l1, "(%rbp), %xmm0\n") && i + 2 < nlines &&
                strcmp(line_ptrs[i + 1], "    movaps %xmm0, %xmm1\n") == 0) {
                int k = i + 2;
                while (k < nlines && (line_ptrs[k][0] == 0 || strncmp(line_ptrs[k], "    .loc ", 9) == 0 || strncmp(line_ptrs[k], "    .file ", 10) == 0)) k++;
                if (k < nlines) {
                    char *nl = line_ptrs[k];
                    if (((strncmp(nl, "    movss ", 10) == 0 || strncmp(nl, "    movsd ", 10) == 0) &&
                         (strstr(nl, "(%rbp), %xmm0\n") || strstr(nl, "(%rip), %xmm0\n"))) ||
                        strcmp(nl, "    pxor %xmm0, %xmm0\n") == 0) {
                        int l1_len = (int)strlen(l1);
                        if (l1_len > 14) {
                            l1[l1_len - 2] = '1';
                            line_ptrs[i + 1][0] = 0;
                            eliminated += 1; i += 2; continue;
                        }
                    }
                }
            }
            if ((pmask & 0x080U) && i + 1 < nlines && strcmp(line_ptrs[i + 1], "    movl %eax, %eax\n") == 0) {
                int l1_len = (int)strlen(l1);
                long long imm = -1;
                if (strcmp(l1, "    xorl %eax, %eax\n") == 0 || strcmp(l1, "    movzbl %al, %eax\n") == 0 ||
                    (l1_len > 16 && strncmp(l1, "    movl $", 10) == 0 && strcmp(l1 + l1_len - 7, ", %eax\n") == 0) ||
                    (parse_imm_line(l1, "    movq $", ", %rax\n", &imm) && imm >= 0 && imm <= 2147483647LL)) {
                    line_ptrs[i + 1][0] = 0;
                    eliminated += 1;
                }
            }
            if (pmask & 0x100U) {
                int l1_len = (int)strlen(l1);
                if (l1_len > 12 && strcmp(l1 + l1_len - 7, ", %rax\n") == 0 &&
                    ((strncmp(l1, "    leaq ", 9) == 0 && (strstr(l1, "(%rbp), %rax\n") || strstr(l1, "(%rip), %rax\n"))) ||
                     (strncmp(l1, "    movq ", 9) == 0 && (strstr(l1, "(%rbp), %rax\n") || strstr(l1, "(%rip), %rax\n"))) ||
                     (strncmp(l1, "    movslq ", 11) == 0 && (strstr(l1, "(%rbp), %rax\n") || strstr(l1, "(%rip), %rax\n"))) ||
                     strncmp(l1, "    movq $", 10) == 0)) {
                    int k1 = i + 1;
                    while (k1 < nlines && (line_ptrs[k1][0] == 0 || strncmp(line_ptrs[k1], "    .loc ", 9) == 0 || strncmp(line_ptrs[k1], "    .file ", 10) == 0)) k1++;
                    if (k1 < nlines && strcmp(line_ptrs[k1], "    movq %rax, %r11\n") == 0) {
                        int k2 = k1 + 1;
                        while (k2 < nlines && (line_ptrs[k2][0] == 0 || strncmp(line_ptrs[k2], "    .loc ", 9) == 0 || strncmp(line_ptrs[k2], "    .file ", 10) == 0)) k2++;
                        if (k2 < nlines) {
                            char *nl = line_ptrs[k2];
                            int nlen = (int)strlen(nl);
                            if ((strncmp(nl, "    leaq ", 9) == 0 && (strstr(nl, "(%rbp), %rax\n") || strstr(nl, "(%rip), %rax\n"))) ||
                                (strncmp(nl, "    movq ", 9) == 0 && (strstr(nl, "(%rbp), %rax\n") || strstr(nl, "(%rip), %rax\n"))) ||
                                (strncmp(nl, "    movslq ", 11) == 0 && (strstr(nl, "(%rbp), %rax\n") || strstr(nl, "(%rip), %rax\n"))) ||
                                (nlen > 16 && strncmp(nl, "    movq $", 10) == 0 && strcmp(nl + nlen - 7, ", %rax\n") == 0) ||
                                strcmp(nl, "    xorl %eax, %eax\n") == 0 ||
                                strcmp(nl, "    popq %rax\n") == 0) {
                                memcpy(l1 + l1_len - 7, ", %r11\n", 7);
                                line_ptrs[k1][0] = 0;
                                eliminated += 1; i = k2; continue;
                            }
                        }
                    } else if (k1 < nlines && strcmp(line_ptrs[k1], "    pushq %rax\n") == 0) {
                        int k2 = k1 + 1;
                        while (k2 < nlines && (line_ptrs[k2][0] == 0 || strncmp(line_ptrs[k2], "    .loc ", 9) == 0 || strncmp(line_ptrs[k2], "    .file ", 10) == 0)) k2++;
                        if (k2 < nlines) {
                            char *nl = line_ptrs[k2];
                            int nlen = (int)strlen(nl);
                            if ((strncmp(nl, "    leaq ", 9) == 0 && (strstr(nl, "(%rbp), %rax\n") || strstr(nl, "(%rip), %rax\n"))) ||
                                (strncmp(nl, "    movq ", 9) == 0 && (strstr(nl, "(%rbp), %rax\n") || strstr(nl, "(%rip), %rax\n"))) ||
                                (strncmp(nl, "    movslq ", 11) == 0 && (strstr(nl, "(%rbp), %rax\n") || strstr(nl, "(%rip), %rax\n"))) ||
                                (nlen > 16 && strncmp(nl, "    movq $", 10) == 0 && strcmp(nl + nlen - 7, ", %rax\n") == 0) ||
                                strcmp(nl, "    xorl %eax, %eax\n") == 0) {
                                int k3 = k2 + 1;
                                while (k3 < nlines && (line_ptrs[k3][0] == 0 || strncmp(line_ptrs[k3], "    .loc ", 9) == 0 || strncmp(line_ptrs[k3], "    .file ", 10) == 0)) k3++;
                                if (k3 < nlines && strncmp(line_ptrs[k3], "    addq $", 10) == 0 && strstr(line_ptrs[k3], ", %rax\n")) {
                                    k3++;
                                    while (k3 < nlines && (line_ptrs[k3][0] == 0 || strncmp(line_ptrs[k3], "    .loc ", 9) == 0 || strncmp(line_ptrs[k3], "    .file ", 10) == 0)) k3++;
                                }
                                if (k3 < nlines && strcmp(line_ptrs[k3], "    popq %r11\n") == 0) {
                                    memcpy(l1 + l1_len - 7, ", %r11\n", 7);
                                    line_ptrs[k1][0] = 0;
                                    line_ptrs[k3][0] = 0;
                                    eliminated += 2; i = k2; continue;
                                }
                            }
                        }
                    }
                }
            }
            if ((pmask & 0x010U) && bpass == (max_bpass - 1) && strcmp(l1, "    movq %rax, %r11\n") == 0 && i + 2 < nlines &&
                strcmp(line_ptrs[i + 1], "    popq %rax\n") == 0) {
                char *l3 = line_ptrs[i + 2];
                if (strcmp(l3, "    addq %r11, %rax\n") == 0 ||
                    strcmp(l3, "    imulq %r11, %rax\n") == 0 ||
                    strcmp(l3, "    andq %r11, %rax\n") == 0 ||
                    strcmp(l3, "    orq %r11, %rax\n") == 0 ||
                    strcmp(l3, "    xorq %r11, %rax\n") == 0) {
                    sprintf(line_ptrs[i], "    popq %%r11\n");
                    line_ptrs[i + 1][0] = 0;
                    eliminated += 1;
                    i += 1; continue;
                }
            }

            /* 7. Dead %rax/%eax Write Before Immediate Overwrite & Ping-Pong Moves */
            if ((pmask & 0x020U) && strcmp(l1, "    movq %rax, %r11\n") == 0 && i + 1 < nlines) {
                if (strcmp(line_ptrs[i + 1], "    movq %r11, %rax\n") == 0) {
                    line_ptrs[i + 1][0] = 0; eliminated += 1; i += 2; continue;
                }
                if (strcmp(line_ptrs[i + 1], "    movq %rax, %r11\n") == 0) {
                    line_ptrs[i][0] = 0; eliminated += 1; i += 1; continue;
                }
            }
            if ((pmask & 0x020U) && (strcmp(l1, "    movq %r11, %rax\n") == 0 || strcmp(l1, "    movd %xmm0, %eax\n") == 0 ||
                strcmp(l1, "    movq %xmm0, %rax\n") == 0 || strcmp(l1, "    movq %rdx, %rax\n") == 0)) {
                int k = i + 1;
                while (k < nlines && (line_ptrs[k][0] == 0 || strncmp(line_ptrs[k], "    .loc ", 9) == 0 || strncmp(line_ptrs[k], "    .file ", 10) == 0)) k++;
                if (k < nlines) {
                    char *nl = line_ptrs[k];
                    int nlen = (int)strlen(nl);
                    if (nlen >= 7 && (strcmp(nl + nlen - 7, ", %rax\n") == 0 || strcmp(nl + nlen - 7, ", %eax\n") == 0) &&
                        !strstr(nl, "(%rax)") && !strstr(nl, "(%eax)") &&
                        (((strncmp(nl, "    mov", 7) == 0 || strncmp(nl, "    lea", 7) == 0) && (strstr(nl, "(%rbp)") || strstr(nl, "(%rip)"))) ||
                         strncmp(nl, "    movq $", 10) == 0 || strncmp(nl, "    movl $", 10) == 0 ||
                         strcmp(nl, "    xorl %eax, %eax\n") == 0 || strcmp(nl, "    xorq %rax, %rax\n") == 0)) {
                        line_ptrs[i][0] = 0; eliminated += 1; i += 1; continue;
                    }
                }
            }

            i++;
        }
    }

    /* 8. Intra-Function Static %rsp 16-Byte Call Alignment Elision */
    nlines = compact_peep_lines_ex(line_ptrs, nlines, hoist_loc);
    if ((pmask & 0x040U) && nlines >= 600) {
        long long rsp_depth = -1;
        int i = 0;
        while (i < nlines) {
            char *l = line_ptrs[i];
            if (strcmp(l, "    movq %rsp, %rbp\n") == 0 || strcmp(l, "    movq %rbp, %rsp\n") == 0 || strcmp(l, "    leave\n") == 0) {
                rsp_depth = 0;
                i++; continue;
            }
            if (strcmp(l, "    movq %rsp, %r11\n") == 0 && i + 10 < nlines &&
                strcmp(line_ptrs[i + 1], "    andq $15, %r11\n") == 0 &&
                strcmp(line_ptrs[i + 2], "    testq %r11, %r11\n") == 0 &&
                strncmp(line_ptrs[i + 3], "    je .Lcall_aligned_", 22) == 0 &&
                strcmp(line_ptrs[i + 4], "    subq $8, %rsp\n") == 0 &&
                strncmp(line_ptrs[i + 5], "    call ", 9) == 0 &&
                strcmp(line_ptrs[i + 6], "    addq $8, %rsp\n") == 0 &&
                strncmp(line_ptrs[i + 7], "    jmp .Lcall_end_", 19) == 0 &&
                strncmp(line_ptrs[i + 8], ".Lcall_aligned_", 15) == 0 &&
                strcmp(line_ptrs[i + 9], line_ptrs[i + 5]) == 0 &&
                strncmp(line_ptrs[i + 10], ".Lcall_end_", 11) == 0) {
                if (rsp_depth >= 0 && (rsp_depth % 16) == 0) {
                    line_ptrs[i][0] = 0; line_ptrs[i + 1][0] = 0; line_ptrs[i + 2][0] = 0;
                    line_ptrs[i + 3][0] = 0; line_ptrs[i + 4][0] = 0;
                    line_ptrs[i + 6][0] = 0; line_ptrs[i + 7][0] = 0;
                    line_ptrs[i + 8][0] = 0; line_ptrs[i + 9][0] = 0; line_ptrs[i + 10][0] = 0;
                    eliminated += 10;
                } else if (rsp_depth >= 0 && (rsp_depth % 16) == 8) {
                    line_ptrs[i][0] = 0; line_ptrs[i + 1][0] = 0; line_ptrs[i + 2][0] = 0;
                    line_ptrs[i + 3][0] = 0;
                    line_ptrs[i + 7][0] = 0; line_ptrs[i + 8][0] = 0;
                    line_ptrs[i + 9][0] = 0; line_ptrs[i + 10][0] = 0;
                    eliminated += 8;
                }
                i += 11; continue;
            }
            if (rsp_depth >= 0) {
                long long val = 0;
                if (parse_imm_line(l, "    subq $", ", %rsp\n", &val)) {
                    rsp_depth += val;
                } else if (parse_imm_line(l, "    addq $", ", %rsp\n", &val)) {
                    rsp_depth -= val;
                } else if (strncmp(l, "    pushq ", 10) == 0 && strcmp(l, "    pushq %rbp\n") != 0) {
                    rsp_depth += 8;
                } else if (strncmp(l, "    popq ", 9) == 0 && strcmp(l, "    popq %rbp\n") != 0) {
                    rsp_depth -= 8;
                } else if (strchr(l, ':') != NULL || strncmp(l, "    j", 5) == 0 || strncmp(l, "    ret", 7) == 0 ||
                           (strstr(l, "%rsp") && strncmp(l, "    .", 5) != 0 && !strstr(l, "(%rsp)") &&
                            strcmp(l, "    movq %rsp, %r11\n") != 0 && strcmp(l, "    cmpq %r11, %rsp\n") != 0)) {
                    rsp_depth = -1;
                }
            }
            i++;
        }
    }

    *nlines_ptr = compact_peep_lines_ex(line_ptrs, nlines, 0);
    free(flit_pool);
    return eliminated;
}

/* ============================================================================
 * ZKAEDI PANTOMATH DYNAMIS II — Shared Instruction-Effect Engine & Guards (R1..R8)
 * Lineage: experiments/pantomath_omega_iv/g02_dynamis_ssa_part5.patch
 *          (SHA-256 fda8b52d861ed4a99c4702f1b5cfc22fd0ec51d53d89541d849d7ae869da28c1)
 * Fail-closed governance: Rewrite permitted iff semantic equivalence AND all
 * mechanical liveness preconditions are proven via ZccDynInsnEffect.
 * ============================================================================ */
enum {
    ZCC_DYN_RAX = 0, ZCC_DYN_RCX, ZCC_DYN_RDX, ZCC_DYN_RBX,
    ZCC_DYN_RSP, ZCC_DYN_RBP, ZCC_DYN_RSI, ZCC_DYN_RDI,
    ZCC_DYN_R8,  ZCC_DYN_R9,  ZCC_DYN_R10, ZCC_DYN_R11,
    ZCC_DYN_R12, ZCC_DYN_R13, ZCC_DYN_R14, ZCC_DYN_R15
};

typedef struct {
    unsigned int gpr_read;
    unsigned int gpr_write;
    unsigned int gpr_partial_wr;
    unsigned int xmm_read;
    unsigned int xmm_read_64;
    unsigned int xmm_write;
    unsigned int xmm_write_full;
    unsigned int xmm_read_upper;
    unsigned int xmm_zero_hi32;
    unsigned int xmm_zero_hi64;
    int flags_read;
    int flags_write;
    int reads_mem;
    int writes_mem;
    int touches_rsp;
    int is_cf_barrier;
    int is_local_label;
    int is_terminal;
    int is_skip;
    int known;
    char jmp_target[64];
} ZccDynInsnEffect;

static const char *zcc_dyn_reg32(const char *r64) {
    if (strcmp(r64, "r12") == 0) return "r12d";
    if (strcmp(r64, "r13") == 0) return "r13d";
    if (strcmp(r64, "r14") == 0) return "r14d";
    if (strcmp(r64, "r15") == 0) return "r15d";
    if (strcmp(r64, "rbx") == 0) return "ebx";
    if (strcmp(r64, "rcx") == 0) return "ecx";
    if (strcmp(r64, "rdx") == 0) return "edx";
    if (strcmp(r64, "rsi") == 0) return "esi";
    if (strcmp(r64, "rdi") == 0) return "edi";
    if (strcmp(r64, "r8") == 0) return "r8d";
    if (strcmp(r64, "r9") == 0) return "r9d";
    if (strcmp(r64, "r10") == 0) return "r10d";
    return NULL;
}

static int zcc_dyn_is_skip(const char *nl) {
    if (!nl || nl[0] == 0) return 1;
    if (strncmp(nl, "    .loc ", 9) == 0 || strncmp(nl, "    .file ", 10) == 0) return 1;
    return 0;
}

static int zcc_dyn_is_rodata_skip(const char *nl) {
    const char *s;
    if (zcc_dyn_is_skip(nl)) return 1;
    s = nl;
    while (*s == ' ' || *s == '\t') s++;
    if (*s == '\0' || *s == '\n' || *s == '#') return 1;
    if (strncmp(nl, "    .section ", 13) == 0 || strncmp(nl, "    .p2align ", 13) == 0 ||
        strncmp(nl, "    .align ", 11) == 0 || strncmp(nl, "    .long ", 10) == 0 ||
        strncmp(nl, "    .quad ", 10) == 0 || strncmp(nl, "    .byte ", 10) == 0 ||
        strncmp(nl, "    .word ", 10) == 0 || strncmp(nl, "    .zero ", 10) == 0 ||
        strncmp(nl, "    .asciz ", 11) == 0 || strcmp(nl, "    .text\n") == 0 ||
        strcmp(nl, "    .text\r\n") == 0 || strncmp(nl, ".LS_flit_", 9) == 0) {
        return 1;
    }
    return 0;
}

static int zcc_dyn_parse_gpr(const char *tok, int *width_bits) {
    const char *r;
    if (!tok || tok[0] != '%') return -1;
    r = tok + 1;
    if (strcmp(r, "rax") == 0) { *width_bits = 64; return ZCC_DYN_RAX; }
    if (strcmp(r, "eax") == 0) { *width_bits = 32; return ZCC_DYN_RAX; }
    if (strcmp(r, "ax") == 0 || strcmp(r, "al") == 0 || strcmp(r, "ah") == 0) { *width_bits = 8; return ZCC_DYN_RAX; }
    if (strcmp(r, "rcx") == 0) { *width_bits = 64; return ZCC_DYN_RCX; }
    if (strcmp(r, "ecx") == 0) { *width_bits = 32; return ZCC_DYN_RCX; }
    if (strcmp(r, "cx") == 0 || strcmp(r, "cl") == 0 || strcmp(r, "ch") == 0) { *width_bits = 8; return ZCC_DYN_RCX; }
    if (strcmp(r, "rdx") == 0) { *width_bits = 64; return ZCC_DYN_RDX; }
    if (strcmp(r, "edx") == 0) { *width_bits = 32; return ZCC_DYN_RDX; }
    if (strcmp(r, "dx") == 0 || strcmp(r, "dl") == 0 || strcmp(r, "dh") == 0) { *width_bits = 8; return ZCC_DYN_RDX; }
    if (strcmp(r, "rbx") == 0) { *width_bits = 64; return ZCC_DYN_RBX; }
    if (strcmp(r, "ebx") == 0) { *width_bits = 32; return ZCC_DYN_RBX; }
    if (strcmp(r, "bx") == 0 || strcmp(r, "bl") == 0 || strcmp(r, "bh") == 0) { *width_bits = 8; return ZCC_DYN_RBX; }
    if (strcmp(r, "rsp") == 0) { *width_bits = 64; return ZCC_DYN_RSP; }
    if (strcmp(r, "esp") == 0) { *width_bits = 32; return ZCC_DYN_RSP; }
    if (strcmp(r, "sp") == 0 || strcmp(r, "spl") == 0) { *width_bits = 8; return ZCC_DYN_RSP; }
    if (strcmp(r, "rbp") == 0) { *width_bits = 64; return ZCC_DYN_RBP; }
    if (strcmp(r, "ebp") == 0) { *width_bits = 32; return ZCC_DYN_RBP; }
    if (strcmp(r, "bp") == 0 || strcmp(r, "bpl") == 0) { *width_bits = 8; return ZCC_DYN_RBP; }
    if (strcmp(r, "rsi") == 0) { *width_bits = 64; return ZCC_DYN_RSI; }
    if (strcmp(r, "esi") == 0) { *width_bits = 32; return ZCC_DYN_RSI; }
    if (strcmp(r, "si") == 0 || strcmp(r, "sil") == 0) { *width_bits = 8; return ZCC_DYN_RSI; }
    if (strcmp(r, "rdi") == 0) { *width_bits = 64; return ZCC_DYN_RDI; }
    if (strcmp(r, "edi") == 0) { *width_bits = 32; return ZCC_DYN_RDI; }
    if (strcmp(r, "di") == 0 || strcmp(r, "dil") == 0) { *width_bits = 8; return ZCC_DYN_RDI; }
    if (r[0] == 'r' && r[1] >= '8' && r[1] <= '9' && r[2] == '\0') { *width_bits = 64; return ZCC_DYN_R8 + (r[1] - '8'); }
    if (r[0] == 'r' && r[1] == '1' && r[2] >= '0' && r[2] <= '5' && r[3] == '\0') { *width_bits = 64; return ZCC_DYN_R8 + 2 + (r[2] - '0'); }
    if (r[0] == 'r' && r[1] >= '8' && r[1] <= '9' && r[2] == 'd' && r[3] == '\0') { *width_bits = 32; return ZCC_DYN_R8 + (r[1] - '8'); }
    if (r[0] == 'r' && r[1] == '1' && r[2] >= '0' && r[2] <= '5' && r[3] == 'd' && r[4] == '\0') { *width_bits = 32; return ZCC_DYN_R8 + 2 + (r[2] - '0'); }
    if (r[0] == 'r' && r[1] >= '8' && r[1] <= '9' && (r[2] == 'w' || r[2] == 'b') && r[3] == '\0') { *width_bits = 8; return ZCC_DYN_R8 + (r[1] - '8'); }
    if (r[0] == 'r' && r[1] == '1' && r[2] >= '0' && r[2] <= '5' && (r[3] == 'w' || r[3] == 'b') && r[4] == '\0') { *width_bits = 8; return ZCC_DYN_R8 + 2 + (r[2] - '0'); }
    return -1;
}

static int zcc_dyn_parse_xmm(const char *tok) {
    const char *p;
    if (!tok || strncmp(tok, "%xmm", 4) != 0) return -1;
    p = tok + 4;
    if (p[0] >= '0' && p[0] <= '9' && p[1] == '\0') return p[0] - '0';
    if (p[0] == '1' && p[1] >= '0' && p[1] <= '5' && p[2] == '\0') return 10 + (p[1] - '0');
    return -1;
}

static void zcc_dyn_fail_closed(ZccDynInsnEffect *ef) {
    memset(ef, 0, sizeof(*ef));
    ef->gpr_read = 0xFFFFu;
    ef->xmm_read = 0xFFFFu;
    ef->xmm_read_64 = 0xFFFFu;
    ef->xmm_read_upper = 0xFFFFu;
    ef->flags_read = 1;
    ef->touches_rsp = 1;
    ef->is_cf_barrier = 1;
    ef->known = 0;
}

static int zcc_dyn_scan_mem_regs(const char *op, int mark_mem_read, int mark_mem_write, ZccDynInsnEffect *ef) {
    const char *lp = strchr(op, '(');
    const char *rp = lp ? strrchr(op, ')') : NULL;
    const char *p;
    if (!lp || !rp || rp <= lp) return 0;
    if (mark_mem_read) ef->reads_mem = 1;
    if (mark_mem_write) ef->writes_mem = 1;
    p = lp + 1;
    while (p < rp) {
        if (*p == '%') {
            char regbuf[16];
            int k = 0;
            int w = 0, g;
            while (p < rp && k < 15 && ((*p >= 'a' && *p <= 'z') || (*p >= '0' && *p <= '9') || *p == '%')) {
                regbuf[k++] = *p++;
            }
            regbuf[k] = '\0';
            if (strcmp(regbuf, "%rip") == 0 || strcmp(regbuf, "%eip") == 0) continue;
            g = zcc_dyn_parse_gpr(regbuf, &w);
            if (g < 0) return -1;
            ef->gpr_read |= (1u << g);
            if (g == ZCC_DYN_RSP) ef->touches_rsp = 1;
        } else {
            p++;
        }
    }
    return 1;
}

static void zcc_dyn_trim_op(const char *src, char *dst, size_t cap) {
    size_t len;
    while (*src == ' ' || *src == '\t') src++;
    len = strlen(src);
    while (len > 0 && (src[len - 1] == ' ' || src[len - 1] == '\t' || src[len - 1] == '\n' || src[len - 1] == '\r')) {
        len--;
    }
    if (len >= cap) len = cap - 1;
    memcpy(dst, src, len);
    dst[len] = '\0';
}

static int zcc_dyn_op_is_mem(const char *op) {
    return strchr(op, '(') != NULL;
}

static void zcc_dyn_analyze_insn(const char *nl, ZccDynInsnEffect *ef) {
    char mnem[32], op1[128], op2[128];
    const char *p, *comma = NULL;
    int depth = 0, has_op1 = 0, has_op2 = 0;
    size_t mi = 0;

    memset(ef, 0, sizeof(*ef));
    if (zcc_dyn_is_rodata_skip(nl)) { ef->known = 1; ef->is_skip = 1; return; }
    p = nl;
    while (*p == ' ' || *p == '\t') p++;
    if (*p == '\0' || *p == '\n') { ef->known = 1; ef->is_skip = 1; return; }
    if (strchr(p, ':') != NULL) {
        if (p[0] == '.' && p[1] == 'L') {
            char lbuf[128];
            size_t tlen;
            zcc_dyn_trim_op(p, lbuf, sizeof(lbuf));
            tlen = strlen(lbuf);
            if (tlen >= 3 && lbuf[tlen - 1] == ':' && strchr(lbuf, ':') == lbuf + tlen - 1) {
                ef->is_local_label = 1;
                ef->is_cf_barrier = 1;
                ef->known = 1;
                return;
            }
        }
        zcc_dyn_fail_closed(ef); return;
    }

    while (*p && *p != ' ' && *p != '\t' && *p != '\n' && *p != '\r' && mi < sizeof(mnem) - 1) mnem[mi++] = *p++;
    mnem[mi] = '\0';
    while (*p == ' ' || *p == '\t') p++;
    op1[0] = '\0'; op2[0] = '\0';
    for (const char *q = p; *q && *q != '\n' && *q != '\r'; q++) {
        if (*q == '(') depth++;
        else if (*q == ')') depth--;
        else if (*q == ',' && depth == 0 && !comma) { comma = q; break; }
    }
    if (comma) {
        size_t n1 = (size_t)(comma - p);
        char raw1[128];
        if (n1 >= sizeof(raw1)) n1 = sizeof(raw1) - 1;
        memcpy(raw1, p, n1); raw1[n1] = '\0';
        zcc_dyn_trim_op(raw1, op1, sizeof(op1));
        zcc_dyn_trim_op(comma + 1, op2, sizeof(op2));
        has_op1 = (op1[0] != '\0'); has_op2 = (op2[0] != '\0');
    } else if (*p && *p != '\n' && *p != '\r') {
        zcc_dyn_trim_op(p, op1, sizeof(op1));
        has_op1 = (op1[0] != '\0');
    }

    if (strcmp(mnem, "nop") == 0 || strcmp(mnem, "endbr64") == 0) { ef->known = 1; return; }
    if (strcmp(mnem, "leave") == 0) {
        ef->gpr_read = (1u << ZCC_DYN_RBP);
        ef->gpr_write = (1u << ZCC_DYN_RSP) | (1u << ZCC_DYN_RBP);
        ef->touches_rsp = 1; ef->reads_mem = 1; ef->known = 1; return;
    }
    if (strcmp(mnem, "ret") == 0 || strcmp(mnem, "retq") == 0) {
        ef->gpr_read = (1u << ZCC_DYN_RAX) | (1u << ZCC_DYN_RDX) | (1u << ZCC_DYN_RBX) |
                       (1u << ZCC_DYN_RBP) | (1u << ZCC_DYN_RSP) | (1u << ZCC_DYN_R12) |
                       (1u << ZCC_DYN_R13) | (1u << ZCC_DYN_R14) | (1u << ZCC_DYN_R15);
        ef->gpr_write = (1u << ZCC_DYN_RCX) | (1u << ZCC_DYN_RSI) | (1u << ZCC_DYN_RDI) |
                        (1u << ZCC_DYN_R8)  | (1u << ZCC_DYN_R9)  | (1u << ZCC_DYN_R10) |
                        (1u << ZCC_DYN_R11);
        ef->xmm_read = 0x3u;
        ef->xmm_read_64 = 0x3u;
        ef->xmm_write = 0xFFFCu;
        ef->xmm_write_full = 0xFFFFu;
        ef->flags_read = 0; ef->flags_write = 1;
        ef->touches_rsp = 1; ef->reads_mem = 1; ef->is_terminal = 1; ef->known = 1; return;
    }
    if ((strcmp(mnem, "call") == 0 || strcmp(mnem, "callq") == 0) &&
        has_op1 && !has_op2 && op1[0] != '*' && strchr(op1, '%') == NULL) {
        ef->gpr_read = (1u << ZCC_DYN_RAX) | (1u << ZCC_DYN_RDI) | (1u << ZCC_DYN_RSI) |
                       (1u << ZCC_DYN_RDX) | (1u << ZCC_DYN_RCX) | (1u << ZCC_DYN_R8)  |
                       (1u << ZCC_DYN_R9)  | (1u << ZCC_DYN_R10) | (1u << ZCC_DYN_RBX) |
                       (1u << ZCC_DYN_RBP) | (1u << ZCC_DYN_RSP) | (1u << ZCC_DYN_R12) |
                       (1u << ZCC_DYN_R13) | (1u << ZCC_DYN_R14) | (1u << ZCC_DYN_R15);
        ef->gpr_write = (1u << ZCC_DYN_RAX) | (1u << ZCC_DYN_RCX) | (1u << ZCC_DYN_RDX) |
                        (1u << ZCC_DYN_RSI) | (1u << ZCC_DYN_RDI) | (1u << ZCC_DYN_R8)  |
                        (1u << ZCC_DYN_R9)  | (1u << ZCC_DYN_R10) | (1u << ZCC_DYN_R11);
        ef->xmm_read = 0xFFu;
        ef->xmm_read_64 = 0xFFu;
        ef->xmm_read_upper = 0xFFu;
        ef->xmm_write = 0xFFFFu;
        ef->xmm_write_full = 0xFFFFu;
        ef->flags_read = 0; ef->flags_write = 1;
        ef->touches_rsp = 1; ef->reads_mem = 1; ef->writes_mem = 1; ef->known = 1; return;
    }
    if (strcmp(mnem, "jmp") == 0 && has_op1 && !has_op2 && op1[0] == '.' && strlen(op1) < 63) {
        strcpy(ef->jmp_target, op1);
        ef->is_cf_barrier = 1; ef->known = 1; return;
    }
    if (mnem[0] == 'j' || strncmp(mnem, "call", 4) == 0 || strcmp(mnem, "syscall") == 0) {
        zcc_dyn_fail_closed(ef); return;
    }
    if (strcmp(mnem, "cltq") == 0 || strcmp(mnem, "cdqe") == 0) {
        ef->gpr_read = (1u << ZCC_DYN_RAX); ef->gpr_write = (1u << ZCC_DYN_RAX); ef->known = 1; return;
    }
    if (strcmp(mnem, "cqto") == 0 || strcmp(mnem, "cdq") == 0) {
        ef->gpr_read = (1u << ZCC_DYN_RAX); ef->gpr_write = (1u << ZCC_DYN_RDX); ef->known = 1; return;
    }
    if (strcmp(mnem, "pushq") == 0 || strcmp(mnem, "popq") == 0) {
        int is_push = (mnem[1] == 'u');
        ef->touches_rsp = 1;
        ef->gpr_read |= (1u << ZCC_DYN_RSP); ef->gpr_write |= (1u << ZCC_DYN_RSP);
        if (!has_op1) { zcc_dyn_fail_closed(ef); return; }
        if (op1[0] == '%') {
            int w = 0, g = zcc_dyn_parse_gpr(op1, &w);
            if (g < 0) { zcc_dyn_fail_closed(ef); return; }
            if (is_push) { ef->gpr_read |= (1u << g); ef->writes_mem = 1; }
            else { ef->gpr_write |= (1u << g); ef->reads_mem = 1; }
        } else if (zcc_dyn_op_is_mem(op1)) {
            if (zcc_dyn_scan_mem_regs(op1, is_push, !is_push, ef) < 0) { zcc_dyn_fail_closed(ef); return; }
        } else if (!is_push || op1[0] != '$') { zcc_dyn_fail_closed(ef); return; }
        else ef->writes_mem = 1;
        ef->known = 1; return;
    }
    if (strncmp(mnem, "set", 3) == 0 && has_op1 && !has_op2) {
        int w = 0, g = zcc_dyn_parse_gpr(op1, &w);
        ef->flags_read = 1;
        if (g >= 0) { ef->gpr_read |= (1u << g); ef->gpr_partial_wr |= (1u << g); ef->known = 1; return; }
        if (zcc_dyn_op_is_mem(op1) && zcc_dyn_scan_mem_regs(op1, 0, 1, ef) >= 0) { ef->known = 1; return; }
        zcc_dyn_fail_closed(ef); return;
    }
    if (has_op1 && !has_op2 &&
        (strcmp(mnem, "negq") == 0 || strcmp(mnem, "negl") == 0 || strcmp(mnem, "notq") == 0 || strcmp(mnem, "notl") == 0 ||
         strcmp(mnem, "incq") == 0 || strcmp(mnem, "incl") == 0 || strcmp(mnem, "decq") == 0 || strcmp(mnem, "decl") == 0 ||
         strcmp(mnem, "idivq") == 0 || strcmp(mnem, "idivl") == 0 || strcmp(mnem, "divq") == 0 || strcmp(mnem, "divl") == 0)) {
        int w = 0, g = (op1[0] == '%') ? zcc_dyn_parse_gpr(op1, &w) : -1;
        int is_div = (strncmp(mnem, "div", 3) == 0 || strncmp(mnem, "idiv", 4) == 0);
        int is_not = (strncmp(mnem, "not", 3) == 0);
        int is_incdec = (strncmp(mnem, "inc", 3) == 0 || strncmp(mnem, "dec", 3) == 0);
        if (g >= 0) {
            ef->gpr_read |= (1u << g);
            if (!is_div) { if (w >= 32) ef->gpr_write |= (1u << g); else ef->gpr_partial_wr |= (1u << g); }
            if (g == ZCC_DYN_RSP) ef->touches_rsp = 1;
        } else if (zcc_dyn_op_is_mem(op1)) {
            if (zcc_dyn_scan_mem_regs(op1, 1, !is_div, ef) < 0) { zcc_dyn_fail_closed(ef); return; }
        } else { zcc_dyn_fail_closed(ef); return; }
        if (is_div) {
            ef->gpr_read |= (1u << ZCC_DYN_RAX) | (1u << ZCC_DYN_RDX);
            ef->gpr_write |= (1u << ZCC_DYN_RAX) | (1u << ZCC_DYN_RDX);
            ef->flags_write = 1;
        } else if (!is_not && !is_incdec) ef->flags_write = 1;
        ef->known = 1; return;
    }
    if (!has_op1 || !has_op2) { zcc_dyn_fail_closed(ef); return; }

    {
        int w1 = 0, w2 = 0;
        int g1 = (op1[0] == '%') ? zcc_dyn_parse_gpr(op1, &w1) : -1;
        int g2 = (op2[0] == '%') ? zcc_dyn_parse_gpr(op2, &w2) : -1;
        int x1 = zcc_dyn_parse_xmm(op1), x2 = zcc_dyn_parse_xmm(op2);
        if ((op1[0] == '%' && g1 < 0 && x1 < 0) || (op2[0] == '%' && g2 < 0 && x2 < 0)) { zcc_dyn_fail_closed(ef); return; }

        if (strcmp(mnem, "movl") == 0 || strcmp(mnem, "movw") == 0 || strcmp(mnem, "movb") == 0 ||
            strcmp(mnem, "movabsq") == 0 || strcmp(mnem, "movslq") == 0 || strcmp(mnem, "movsbl") == 0 ||
            strcmp(mnem, "movswl") == 0 || strcmp(mnem, "movsbq") == 0 || strcmp(mnem, "movswq") == 0 ||
            strcmp(mnem, "movzbl") == 0 || strcmp(mnem, "movzwl") == 0 || strcmp(mnem, "movzbq") == 0 ||
            strcmp(mnem, "movzwq") == 0 || strcmp(mnem, "leaq") == 0 || strcmp(mnem, "movq") == 0 ||
            strcmp(mnem, "movd") == 0) {
            int is_lea = (strcmp(mnem, "leaq") == 0);
            if (g1 >= 0) { ef->gpr_read |= (1u << g1); if (g1 == ZCC_DYN_RSP) ef->touches_rsp = 1; }
            else if (x1 >= 0) {
                ef->xmm_read |= (1u << x1);
                if (strcmp(mnem, "movq") == 0) ef->xmm_read_64 |= (1u << x1);
            }
            else if (zcc_dyn_op_is_mem(op1) && zcc_dyn_scan_mem_regs(op1, !is_lea, 0, ef) < 0) { zcc_dyn_fail_closed(ef); return; }
            if (g2 >= 0) {
                if (w2 >= 32) ef->gpr_write |= (1u << g2);
                else { ef->gpr_partial_wr |= (1u << g2); ef->gpr_read |= (1u << g2); }
                if (g2 == ZCC_DYN_RSP) ef->touches_rsp = 1;
            } else if (x2 >= 0) {
                ef->xmm_write |= (1u << x2); ef->xmm_write_full |= (1u << x2);
                if (strcmp(mnem, "movd") == 0) { ef->xmm_zero_hi32 |= (1u << x2); ef->xmm_zero_hi64 |= (1u << x2); }
                else if (strcmp(mnem, "movq") == 0) { ef->xmm_zero_hi64 |= (1u << x2); }
            } else if (zcc_dyn_op_is_mem(op2)) {
                if (zcc_dyn_scan_mem_regs(op2, 0, 1, ef) < 0) { zcc_dyn_fail_closed(ef); return; }
            } else { zcc_dyn_fail_closed(ef); return; }
            ef->known = 1; return;
        }
        if (strcmp(mnem, "cmpq") == 0 || strcmp(mnem, "cmpl") == 0 || strcmp(mnem, "cmpw") == 0 || strcmp(mnem, "cmpb") == 0 ||
            strcmp(mnem, "testq") == 0 || strcmp(mnem, "testl") == 0 || strcmp(mnem, "testw") == 0 || strcmp(mnem, "testb") == 0) {
            if (g1 >= 0) ef->gpr_read |= (1u << g1);
            else if (zcc_dyn_op_is_mem(op1) && zcc_dyn_scan_mem_regs(op1, 1, 0, ef) < 0) { zcc_dyn_fail_closed(ef); return; }
            if (g2 >= 0) ef->gpr_read |= (1u << g2);
            else if (zcc_dyn_op_is_mem(op2) && zcc_dyn_scan_mem_regs(op2, 1, 0, ef) < 0) { zcc_dyn_fail_closed(ef); return; }
            ef->flags_write = 1; ef->known = 1; return;
        }
        if (strcmp(mnem, "addq") == 0 || strcmp(mnem, "addl") == 0 || strcmp(mnem, "addw") == 0 || strcmp(mnem, "addb") == 0 ||
            strcmp(mnem, "subq") == 0 || strcmp(mnem, "subl") == 0 || strcmp(mnem, "subw") == 0 || strcmp(mnem, "subb") == 0 ||
            strcmp(mnem, "imulq") == 0 || strcmp(mnem, "imull") == 0 ||
            strcmp(mnem, "andq") == 0 || strcmp(mnem, "andl") == 0 || strcmp(mnem, "andw") == 0 || strcmp(mnem, "andb") == 0 ||
            strcmp(mnem, "orq") == 0 || strcmp(mnem, "orl") == 0 || strcmp(mnem, "orw") == 0 || strcmp(mnem, "orb") == 0 ||
            strcmp(mnem, "xorq") == 0 || strcmp(mnem, "xorl") == 0 || strcmp(mnem, "xorw") == 0 || strcmp(mnem, "xorb") == 0 ||
            strcmp(mnem, "shlq") == 0 || strcmp(mnem, "shll") == 0 || strcmp(mnem, "shlw") == 0 || strcmp(mnem, "shlb") == 0 ||
            strcmp(mnem, "shrq") == 0 || strcmp(mnem, "shrl") == 0 || strcmp(mnem, "shrw") == 0 || strcmp(mnem, "shrb") == 0 ||
            strcmp(mnem, "sarq") == 0 || strcmp(mnem, "sarl") == 0 || strcmp(mnem, "sarw") == 0 || strcmp(mnem, "sarb") == 0) {
            int is_self_xor = ((strcmp(mnem, "xorq") == 0 || strcmp(mnem, "xorl") == 0) && g1 >= 0 && g1 == g2 && w1 == w2);
            if (!is_self_xor) {
                if (g1 >= 0) { ef->gpr_read |= (1u << g1); if (g1 == ZCC_DYN_RSP) ef->touches_rsp = 1; }
                else if (zcc_dyn_op_is_mem(op1) && zcc_dyn_scan_mem_regs(op1, 1, 0, ef) < 0) { zcc_dyn_fail_closed(ef); return; }
            }
            if (g2 >= 0) {
                if (!is_self_xor) ef->gpr_read |= (1u << g2);
                if (w2 >= 32) ef->gpr_write |= (1u << g2);
                else ef->gpr_partial_wr |= (1u << g2);
                if (g2 == ZCC_DYN_RSP) ef->touches_rsp = 1;
            } else if (zcc_dyn_op_is_mem(op2)) {
                if (zcc_dyn_scan_mem_regs(op2, 1, 1, ef) < 0) { zcc_dyn_fail_closed(ef); return; }
            } else { zcc_dyn_fail_closed(ef); return; }
            ef->flags_write = 1; ef->known = 1; return;
        }
        if (strncmp(mnem, "cmov", 4) == 0 && g2 >= 0) {
            ef->flags_read = 1;
            if (g1 >= 0) ef->gpr_read |= (1u << g1);
            else if (zcc_dyn_op_is_mem(op1) && zcc_dyn_scan_mem_regs(op1, 1, 0, ef) < 0) { zcc_dyn_fail_closed(ef); return; }
            ef->gpr_read |= (1u << g2);
            if (w2 >= 32) ef->gpr_write |= (1u << g2); else ef->gpr_partial_wr |= (1u << g2);
            if (g2 == ZCC_DYN_RSP) ef->touches_rsp = 1;
            ef->known = 1; return;
        }
        if (strcmp(mnem, "movss") == 0 || strcmp(mnem, "movsd") == 0) {
            int is_sd = (mnem[4] == 'd');
            if (x2 >= 0 && zcc_dyn_op_is_mem(op1)) {
                if (zcc_dyn_scan_mem_regs(op1, 1, 0, ef) < 0) { zcc_dyn_fail_closed(ef); return; }
                ef->xmm_write |= (1u << x2); ef->xmm_write_full |= (1u << x2);
                if (!is_sd) ef->xmm_zero_hi32 |= (1u << x2);
                ef->xmm_zero_hi64 |= (1u << x2);
                ef->known = 1; return;
            }
            if (x2 >= 0 && x1 >= 0) {
                ef->xmm_read |= (1u << x1);
                if (is_sd) ef->xmm_read_64 |= (1u << x1);
                ef->xmm_write |= (1u << x2); ef->known = 1; return;
            }
            if (x1 >= 0 && zcc_dyn_op_is_mem(op2)) {
                if (zcc_dyn_scan_mem_regs(op2, 0, 1, ef) < 0) { zcc_dyn_fail_closed(ef); return; }
                ef->xmm_read |= (1u << x1);
                if (is_sd) ef->xmm_read_64 |= (1u << x1);
                ef->known = 1; return;
            }
            zcc_dyn_fail_closed(ef); return;
        }
        if (strcmp(mnem, "movaps") == 0 || strcmp(mnem, "movups") == 0 || strcmp(mnem, "movapd") == 0 ||
            strcmp(mnem, "movupd") == 0 || strcmp(mnem, "movdqa") == 0 || strcmp(mnem, "movdqu") == 0) {
            if (x1 >= 0) { ef->xmm_read |= (1u << x1); ef->xmm_read_64 |= (1u << x1); ef->xmm_read_upper |= (1u << x1); }
            else if (zcc_dyn_op_is_mem(op1) && zcc_dyn_scan_mem_regs(op1, 1, 0, ef) < 0) { zcc_dyn_fail_closed(ef); return; }
            if (x2 >= 0) { ef->xmm_write |= (1u << x2); ef->xmm_write_full |= (1u << x2); }
            else if (zcc_dyn_op_is_mem(op2) && zcc_dyn_scan_mem_regs(op2, 0, 1, ef) < 0) { zcc_dyn_fail_closed(ef); return; }
            ef->known = 1; return;
        }
        if (strcmp(mnem, "pxor") == 0 || strcmp(mnem, "xorps") == 0 || strcmp(mnem, "xorpd") == 0) {
            if (x1 >= 0 && x1 == x2) {
                ef->xmm_write |= (1u << x2); ef->xmm_write_full |= (1u << x2);
                ef->xmm_zero_hi32 |= (1u << x2); ef->xmm_zero_hi64 |= (1u << x2);
                ef->known = 1; return;
            }
            if (x1 >= 0) { ef->xmm_read |= (1u << x1); ef->xmm_read_64 |= (1u << x1); ef->xmm_read_upper |= (1u << x1); }
            else if (zcc_dyn_op_is_mem(op1) && zcc_dyn_scan_mem_regs(op1, 1, 0, ef) < 0) { zcc_dyn_fail_closed(ef); return; }
            if (x2 >= 0) { ef->xmm_read |= (1u << x2); ef->xmm_read_64 |= (1u << x2); ef->xmm_read_upper |= (1u << x2); ef->xmm_write |= (1u << x2); ef->xmm_write_full |= (1u << x2); ef->known = 1; return; }
            zcc_dyn_fail_closed(ef); return;
        }
        if ((strcmp(mnem, "addss") == 0 || strcmp(mnem, "subss") == 0 || strcmp(mnem, "mulss") == 0 || strcmp(mnem, "divss") == 0 ||
             strcmp(mnem, "minss") == 0 || strcmp(mnem, "maxss") == 0 || strcmp(mnem, "sqrtss") == 0 ||
             strcmp(mnem, "addsd") == 0 || strcmp(mnem, "subsd") == 0 || strcmp(mnem, "mulsd") == 0 || strcmp(mnem, "divsd") == 0 ||
             strcmp(mnem, "minsd") == 0 || strcmp(mnem, "maxsd") == 0 || strcmp(mnem, "sqrtsd") == 0 ||
             strcmp(mnem, "cvtss2sd") == 0 || strcmp(mnem, "cvtsd2ss") == 0) && x2 >= 0) {
            int is_src_sd = (mnem[strlen(mnem) - 1] == 'd' && strcmp(mnem, "cvtss2sd") != 0) || strcmp(mnem, "cvtsd2ss") == 0;
            int is_dst_sd = (mnem[strlen(mnem) - 1] == 'd' && strcmp(mnem, "cvtss2sd") != 0);
            if (x1 >= 0) {
                ef->xmm_read |= (1u << x1);
                if (is_src_sd) ef->xmm_read_64 |= (1u << x1);
            } else if (zcc_dyn_op_is_mem(op1) && zcc_dyn_scan_mem_regs(op1, 1, 0, ef) < 0) { zcc_dyn_fail_closed(ef); return; }
            if (strcmp(mnem, "cvtss2sd") != 0 && strcmp(mnem, "cvtsd2ss") != 0) {
                ef->xmm_read |= (1u << x2);
                if (is_dst_sd) ef->xmm_read_64 |= (1u << x2);
            }
            ef->xmm_write |= (1u << x2); ef->known = 1; return;
        }
        if ((strncmp(mnem, "cvtsi2ss", 8) == 0 || strncmp(mnem, "cvtsi2sd", 8) == 0) && x2 >= 0) {
            if (g1 >= 0) ef->gpr_read |= (1u << g1);
            else if (zcc_dyn_op_is_mem(op1) && zcc_dyn_scan_mem_regs(op1, 1, 0, ef) < 0) { zcc_dyn_fail_closed(ef); return; }
            ef->xmm_write |= (1u << x2); ef->known = 1; return;
        }
        if ((strncmp(mnem, "cvttss2si", 9) == 0 || strncmp(mnem, "cvttsd2si", 9) == 0 ||
             strncmp(mnem, "cvtss2si", 8) == 0 || strncmp(mnem, "cvtsd2si", 8) == 0) && g2 >= 0) {
            int is_src_sd = (strstr(mnem, "sd2si") != NULL);
            if (x1 >= 0) {
                ef->xmm_read |= (1u << x1);
                if (is_src_sd) ef->xmm_read_64 |= (1u << x1);
            } else if (zcc_dyn_op_is_mem(op1) && zcc_dyn_scan_mem_regs(op1, 1, 0, ef) < 0) { zcc_dyn_fail_closed(ef); return; }
            ef->gpr_write |= (1u << g2); if (g2 == ZCC_DYN_RSP) ef->touches_rsp = 1; ef->known = 1; return;
        }
        if ((strcmp(mnem, "ucomiss") == 0 || strcmp(mnem, "ucomisd") == 0 ||
             strcmp(mnem, "comiss") == 0 || strcmp(mnem, "comisd") == 0) && x2 >= 0) {
            int is_sd = (mnem[strlen(mnem) - 1] == 'd');
            if (x1 >= 0) {
                ef->xmm_read |= (1u << x1);
                if (is_sd) ef->xmm_read_64 |= (1u << x1);
            } else if (zcc_dyn_op_is_mem(op1) && zcc_dyn_scan_mem_regs(op1, 1, 0, ef) < 0) { zcc_dyn_fail_closed(ef); return; }
            ef->xmm_read |= (1u << x2);
            if (is_sd) ef->xmm_read_64 |= (1u << x2);
            ef->flags_write = 1; ef->known = 1; return;
        }
    }
    zcc_dyn_fail_closed(ef);
}

static void zcc_dyn_func_bounds(char **line_ptrs, int nlines, int pos, int *lo_out, int *hi_out) {
    int lo = pos, hi = pos;
    while (lo > 0) {
        const char *s = line_ptrs[lo];
        if (s && (strcmp(s, "    .cfi_startproc\n") == 0 || strncmp(s, "    .globl ", 11) == 0)) break;
        if (s && s[0] != '.' && s[0] != ' ' && s[0] != '\t' && s[0] != '\0' && strchr(s, ':') != NULL) break;
        lo--;
    }
    while (hi + 1 < nlines) {
        const char *s = line_ptrs[hi];
        if (s && strcmp(s, "    .cfi_endproc\n") == 0) break;
        if (hi > pos && s && s[0] != '.' && s[0] != ' ' && s[0] != '\t' && s[0] != '\0' && strchr(s, ':') != NULL) break;
        hi++;
    }
    *lo_out = lo;
    *hi_out = hi;
}

static int zcc_dyn_find_label(char **line_ptrs, int lo, int hi, const char *lbl) {
    char hdr[70];
    if (!lbl || !lbl[0]) return -1;
    snprintf(hdr, sizeof(hdr), "%s:\n", lbl);
    for (int k = lo; k <= hi; k++) {
        if (line_ptrs[k] && strcmp(line_ptrs[k], hdr) == 0) return k;
    }
    return -1;
}

static int zcc_dyn_prev_zero_hi(char **line_ptrs, int pos, unsigned int xmm_mask, int need_hi32) {
    int p = pos - 1;
    while (p >= 0 && zcc_dyn_is_rodata_skip(line_ptrs[p])) p--;
    if (p < 0) return 0;
    {
        ZccDynInsnEffect ef;
        zcc_dyn_analyze_insn(line_ptrs[p], &ef);
        if (!ef.known) return 0;
        if (need_hi32) return (ef.xmm_zero_hi32 & xmm_mask) != 0u;
        return (ef.xmm_zero_hi64 & xmm_mask) != 0u;
    }
}

static int zcc_dyn_gpr_dead_after(char **line_ptrs, int nlines, int start_idx, unsigned int gpr_mask) {
    unsigned int rem = gpr_mask;
    int scanned = 0, hops = 0, lo = 0, hi = nlines - 1;
    zcc_dyn_func_bounds(line_ptrs, nlines, start_idx > 0 ? start_idx - 1 : 0, &lo, &hi);
    for (int k = start_idx; k <= hi && scanned < 48; k++) {
        ZccDynInsnEffect ef;
        zcc_dyn_analyze_insn(line_ptrs[k], &ef);
        if (ef.is_skip || ef.is_local_label) continue;
        scanned++;
        if (!ef.known) return 0;
        if (ef.is_cf_barrier) {
            if (ef.jmp_target[0] && hops < 2) {
                int tgt = zcc_dyn_find_label(line_ptrs, lo, hi, ef.jmp_target);
                if (tgt >= 0) { k = tgt; hops++; continue; }
            }
            return 0;
        }
        if ((ef.gpr_read | ef.gpr_partial_wr) & rem) return 0;
        rem &= ~(ef.gpr_write);
        if (rem == 0u) return 1;
        if (ef.is_terminal) return 0;
    }
    return 0;
}

static int zcc_dyn_xmm_dead_after(char **line_ptrs, int nlines, int start_idx, unsigned int xmm_mask) {
    unsigned int rem = xmm_mask;
    int scanned = 0, hops = 0, lo = 0, hi = nlines - 1;
    zcc_dyn_func_bounds(line_ptrs, nlines, start_idx > 0 ? start_idx - 1 : 0, &lo, &hi);
    for (int k = start_idx; k <= hi && scanned < 48; k++) {
        ZccDynInsnEffect ef;
        zcc_dyn_analyze_insn(line_ptrs[k], &ef);
        if (ef.is_skip || ef.is_local_label) continue;
        scanned++;
        if (!ef.known) return 0;
        if (ef.is_cf_barrier) {
            if (ef.jmp_target[0] && hops < 2) {
                int tgt = zcc_dyn_find_label(line_ptrs, lo, hi, ef.jmp_target);
                if (tgt >= 0) { k = tgt; hops++; continue; }
            }
            return 0;
        }
        if ((ef.xmm_read | ef.xmm_read_64 | ef.xmm_read_upper) & rem) return 0;
        rem &= ~(ef.xmm_write_full);
        if (rem == 0u) return 1;
        if (ef.is_terminal) return 0;
    }
    return 0;
}

static int zcc_dyn_xmm_hi_dead_after(char **line_ptrs, int nlines, int start_idx, unsigned int xmm_mask, int need_hi32) {
    unsigned int rem = xmm_mask;
    int scanned = 0, hops = 0, lo = 0, hi = nlines - 1;
    zcc_dyn_func_bounds(line_ptrs, nlines, start_idx > 0 ? start_idx - 1 : 0, &lo, &hi);
    for (int k = start_idx; k <= hi && scanned < 48; k++) {
        ZccDynInsnEffect ef;
        unsigned int rd_hi;
        zcc_dyn_analyze_insn(line_ptrs[k], &ef);
        if (ef.is_skip || ef.is_local_label) continue;
        scanned++;
        if (!ef.known) return 0;
        if (ef.is_cf_barrier) {
            if (ef.jmp_target[0] && hops < 2) {
                int tgt = zcc_dyn_find_label(line_ptrs, lo, hi, ef.jmp_target);
                if (tgt >= 0) { k = tgt; hops++; continue; }
            }
            return 0;
        }
        rd_hi = need_hi32 ? (ef.xmm_read_upper | ef.xmm_read_64) : ef.xmm_read_upper;
        if (rd_hi & rem) return 0;
        rem &= ~(ef.xmm_write_full);
        if (rem == 0u) return 1;
        if (ef.is_terminal) return 0;
    }
    return 0;
}

static int zcc_dyn_flags_dead_after(char **line_ptrs, int nlines, int start_idx) {
    int scanned = 0, hops = 0, lo = 0, hi = nlines - 1;
    zcc_dyn_func_bounds(line_ptrs, nlines, start_idx > 0 ? start_idx - 1 : 0, &lo, &hi);
    for (int k = start_idx; k <= hi && scanned < 48; k++) {
        ZccDynInsnEffect ef;
        zcc_dyn_analyze_insn(line_ptrs[k], &ef);
        if (ef.is_skip || ef.is_local_label) continue;
        scanned++;
        if (!ef.known) return 0;
        if (ef.is_cf_barrier) {
            if (ef.jmp_target[0] && hops < 2) {
                int tgt = zcc_dyn_find_label(line_ptrs, lo, hi, ef.jmp_target);
                if (tgt >= 0) { k = tgt; hops++; continue; }
            }
            return 0;
        }
        if (ef.flags_read) return 0;
        if (ef.flags_write) return 1;
        if (ef.is_terminal) return 0;
    }
    return 0;
}

static void zcc_dyn_write_json_str(FILE *f, const char *s) {
    fputc('"', f);
    for (const char *p = s; *p; p++) {
        if (*p == '\\' || *p == '"') { fputc('\\', f); fputc(*p, f); }
        else if (*p == '\n') fputs("\\n", f);
        else if (*p == '\r') fputs("\\r", f);
        else if (*p == '\t') fputs("\\t", f);
        else fputc(*p, f);
    }
    fputc('"', f);
}

static void zcc_dyn_emit_ctx_array(FILE *f, char **line_ptrs, int nlines, int start_idx, int max_cnt) {
    int first = 1, hops = 0, lo = 0, hi = nlines - 1, cnt = 0;
    if (start_idx < 0 || start_idx >= nlines || max_cnt <= 0) return;
    zcc_dyn_func_bounds(line_ptrs, nlines, start_idx > 0 ? start_idx - 1 : 0, &lo, &hi);
    for (int k = start_idx; k <= hi && cnt < max_cnt; k++) {
        ZccDynInsnEffect ef;
        if (!line_ptrs[k] || line_ptrs[k][0] == '\0') continue;
        zcc_dyn_analyze_insn(line_ptrs[k], &ef);
        if (ef.is_skip || ef.is_local_label) continue;
        if (ef.is_cf_barrier && ef.jmp_target[0] && hops < 2) {
            int tgt = zcc_dyn_find_label(line_ptrs, lo, hi, ef.jmp_target);
            if (tgt >= 0) { k = tgt; hops++; continue; }
        }
        if (!first) fputc(',', f);
        first = 0;
        zcc_dyn_write_json_str(f, line_ptrs[k]);
        cnt++;
        if (!ef.known || ef.is_cf_barrier || ef.is_terminal) break;
    }
}

static void zcc_dyn_dump_lines(const char *path, char **line_ptrs, int nlines) {
    FILE *f;
    if (!path || !path[0]) return;
    f = fopen(path, "w");
    if (!f) return;
    for (int k = 0; k < nlines; k++) {
        if (line_ptrs[k] && line_ptrs[k][0] != '\0') fputs(line_ptrs[k], f);
    }
    fclose(f);
}

static void zcc_dyn_cap_trace(const char *trace_path, int seq_id, const char *rule, int dpass, int line_idx,
                              char **line_ptrs, int nlines, int win_start, int win_len,
                              const char (*before_buf)[256], int post_start, int tgt_start, int tgt_count) {
    FILE *f;
    int first, prev_idx;
    if (!trace_path || !trace_path[0]) return;
    f = fopen(trace_path, "a");
    if (!f) return;
    prev_idx = win_start - 1;
    while (prev_idx >= 0 && zcc_dyn_is_rodata_skip(line_ptrs[prev_idx])) prev_idx--;
    fprintf(f, "{\"seq_id\":%d,\"rule\":\"%s\",\"dpass\":%d,\"line_idx\":%d,\"win_len\":%d,\"prev_insn\":",
            seq_id, rule, dpass, line_idx, win_len);
    zcc_dyn_write_json_str(f, (prev_idx >= 0 && line_ptrs[prev_idx]) ? line_ptrs[prev_idx] : "");
    fputs(",\"before\":[", f);
    first = 1;
    for (int k = 0; k < win_len; k++) {
        if (!first) fputc(',', f);
        first = 0;
        zcc_dyn_write_json_str(f, before_buf[k]);
    }
    fputs("],\"after_slots\":[", f);
    first = 1;
    for (int k = 0; k < win_len; k++) {
        const char *s = line_ptrs[win_start + k];
        if (!first) fputc(',', f);
        first = 0;
        zcc_dyn_write_json_str(f, s ? s : "");
    }
    fputs("],\"after\":[", f);
    first = 1;
    for (int k = 0; k < win_len; k++) {
        const char *s = line_ptrs[win_start + k];
        if (!s || s[0] == '\0') continue;
        if (!first) fputc(',', f);
        first = 0;
        zcc_dyn_write_json_str(f, s);
    }
    fputs("],\"post_context\":[", f);
    zcc_dyn_emit_ctx_array(f, line_ptrs, nlines, post_start, 48);
    fputs("],\"target_context\":[", f);
    if (tgt_count > 0) zcc_dyn_emit_ctx_array(f, line_ptrs, nlines, tgt_start, tgt_count);
    fputs("]}\n", f);
    fclose(f);
}

static int zcc_dyn_find_free_xmm(char **line_ptrs, int nlines, int pos) {
    int k, lo = pos, hi = pos;
    char pat[16];
    int r;
    while (lo > 0 && strcmp(line_ptrs[lo], "    .cfi_startproc\n") != 0 &&
           strcmp(line_ptrs[lo], "    pushq %rbp\n") != 0) {
        lo--;
    }
    while (hi + 1 < nlines && strcmp(line_ptrs[hi], "    .cfi_endproc\n") != 0 &&
           strcmp(line_ptrs[hi], "    ret\n") != 0) {
        hi++;
    }
    for (r = 2; r <= 7; r++) {
        int used = 0;
        sprintf(pat, "%%xmm%d", r);
        for (k = lo; k <= hi; k++) {
            if (line_ptrs[k][0] != 0 && strstr(line_ptrs[k], pat) != NULL) {
                used = 1;
                break;
            }
        }
        if (!used) return r;
    }
    return -1;
}

static const char *zcc_dyn_inv_cc(const char *setop, int is_je) {
    if (is_je) {
        if (strcmp(setop, "setge") == 0) return "jl";
        if (strcmp(setop, "setl") == 0) return "jge";
        if (strcmp(setop, "setle") == 0) return "jg";
        if (strcmp(setop, "setg") == 0) return "jle";
        if (strcmp(setop, "sete") == 0) return "jne";
        if (strcmp(setop, "setne") == 0) return "je";
        if (strcmp(setop, "setae") == 0) return "jb";
        if (strcmp(setop, "setb") == 0) return "jae";
        if (strcmp(setop, "setbe") == 0) return "ja";
        if (strcmp(setop, "seta") == 0) return "jbe";
    } else {
        if (strcmp(setop, "setge") == 0) return "jge";
        if (strcmp(setop, "setl") == 0) return "jl";
        if (strcmp(setop, "setle") == 0) return "jle";
        if (strcmp(setop, "setg") == 0) return "jg";
        if (strcmp(setop, "sete") == 0) return "je";
        if (strcmp(setop, "setne") == 0) return "jne";
        if (strcmp(setop, "setae") == 0) return "jae";
        if (strcmp(setop, "setb") == 0) return "jb";
        if (strcmp(setop, "setbe") == 0) return "jbe";
        if (strcmp(setop, "seta") == 0) return "ja";
    }
    return NULL;
}

int zcc_dynamis_ssa_peephole(char **line_ptrs, int *nlines_ptr, int in_mem_asm) {
    int nlines = *nlines_ptr;
    int eliminated = 0;
    int seq_id = 0;
    const char *trace_path = getenv("ZCC_DYNAMIS_TRACE");
    const char *pre_dump = trace_path ? getenv("ZCC_DYNAMIS_DUMP_PRE") : NULL;
    const char *post_dump = trace_path ? getenv("ZCC_DYNAMIS_DUMP_POST") : NULL;
    int strict_nan = (getenv("ZCC_STRICT_NAN_PAYLOAD") != NULL);
    unsigned int rax_bit = (1u << ZCC_DYN_RAX);
    unsigned int r11_bit = (1u << ZCC_DYN_R11);
    unsigned int xmm0_bit = (1u << 0);
    unsigned int xmm1_bit = (1u << 1);

    if (getenv("ZCC_NO_DYNAMIS")) return 0;
    if (pre_dump) zcc_dyn_dump_lines(pre_dump, line_ptrs, nlines);
    for (int dpass = 0; dpass < 4; dpass++) {
        nlines = compact_peep_lines_ex(line_ptrs, nlines, 0);
        for (int i = 0; i < nlines;) {
            char *l1 = line_ptrs[i];
            if (l1[0] == 0) { i++; continue; }

            /* R1: pushq %rax; movq %reg, %rax; cltq; movq %rax, %r11; popq %rax -> movslq %reg32, %r11 */
            if (i + 4 < nlines &&
                strcmp(l1, "    pushq %rax\n") == 0 &&
                strncmp(line_ptrs[i + 1], "    movq %", 10) == 0 &&
                strcmp(line_ptrs[i + 2], "    cltq\n") == 0 &&
                strcmp(line_ptrs[i + 3], "    movq %rax, %r11\n") == 0 &&
                strcmp(line_ptrs[i + 4], "    popq %rax\n") == 0) {
                char reg[16];
                const char *r32;
                reg[0] = 0;
                if (sscanf(line_ptrs[i + 1], "    movq %%%15[^,], %%rax\n", reg) == 1) {
                    r32 = zcc_dyn_reg32(reg);
                    if (r32) {
                        char bbuf[5][256];
                        if (trace_path) for (int z = 0; z < 5; z++) { strncpy(bbuf[z], line_ptrs[i + z], 255); bbuf[z][255] = 0; }
                        sprintf(line_ptrs[i], "    movslq %%%s, %%r11\n", r32);
                        line_ptrs[i + 1][0] = 0; line_ptrs[i + 2][0] = 0;
                        line_ptrs[i + 3][0] = 0; line_ptrs[i + 4][0] = 0;
                        if (trace_path) zcc_dyn_cap_trace(trace_path, seq_id++, "R1", dpass, i, line_ptrs, nlines, i, 5, bbuf, i + 5, 0, 0);
                        eliminated += 4; i += 5; continue;
                    }
                }
            }
            /* R2: Elide movd/movq XMM0 <-> GPR roundtrips (width-matched or zero/dead upper) */
            if (i + 1 < nlines) {
                int r2_m32 = (strcmp(l1, "    movd %xmm0, %eax\n") == 0 && strcmp(line_ptrs[i + 1], "    movd %eax, %xmm0\n") == 0);
                int r2_m64 = (strcmp(l1, "    movq %xmm0, %rax\n") == 0 && strcmp(line_ptrs[i + 1], "    movq %rax, %xmm0\n") == 0);
                int r2_c64_32 = (strcmp(l1, "    movq %xmm0, %rax\n") == 0 && strcmp(line_ptrs[i + 1], "    movd %eax, %xmm0\n") == 0);
                int r2_c32_64 = (strcmp(l1, "    movd %xmm0, %eax\n") == 0 && strcmp(line_ptrs[i + 1], "    movq %rax, %xmm0\n") == 0);
                if (r2_m32 || r2_m64 || r2_c64_32 || r2_c32_64) {
                    int need_hi32 = (r2_m32 || r2_c64_32 || r2_c32_64);
                    if (zcc_dyn_gpr_dead_after(line_ptrs, nlines, i + 2, rax_bit) &&
                        (zcc_dyn_prev_zero_hi(line_ptrs, i, xmm0_bit, need_hi32) ||
                         zcc_dyn_xmm_hi_dead_after(line_ptrs, nlines, i + 2, xmm0_bit, need_hi32))) {
                        char bbuf[2][256];
                        if (trace_path) for (int z = 0; z < 2; z++) { strncpy(bbuf[z], line_ptrs[i + z], 255); bbuf[z][255] = 0; }
                        line_ptrs[i][0] = 0; line_ptrs[i + 1][0] = 0;
                        if (trace_path) zcc_dyn_cap_trace(trace_path, seq_id++, "R2", dpass, i, line_ptrs, nlines, i, 2, bbuf, i + 2, 0, 0);
                        eliminated += 2; i += 2; continue;
                    }
                }
            }
            /* R2c: Elide dead movd %xmm0, %eax immediately after float store when %rax is dead */
            if (i > 0 &&
                strcmp(l1, "    movd %xmm0, %eax\n") == 0 &&
                (strncmp(line_ptrs[i - 1], "    movss %xmm0, ", 17) == 0 ||
                 strncmp(line_ptrs[i - 1], "    movsd %xmm0, ", 17) == 0) &&
                zcc_dyn_gpr_dead_after(line_ptrs, nlines, i + 1, rax_bit)) {
                char bbuf[1][256];
                if (trace_path) { strncpy(bbuf[0], line_ptrs[i], 255); bbuf[0][255] = 0; }
                line_ptrs[i][0] = 0;
                if (trace_path) zcc_dyn_cap_trace(trace_path, seq_id++, "R2c", dpass, i, line_ptrs, nlines, i, 1, bbuf, i + 1, 0, 0);
                eliminated += 1; i += 1; continue;
            }
            /* R3: Fuse leaq mem(%rbp/%rip), %rax; mov*(%rax), dst OR movss/movsd %xmm0, (%rax) */
            if (i + 1 < nlines && strncmp(l1, "    leaq ", 9) == 0) {
                int l1len = (int)strlen(l1);
                if (l1len > 16 && strcmp(l1 + l1len - 7, ", %rax\n") == 0) {
                    char mem[80];
                    mem[0] = 0;
                    if (sscanf(l1, "    leaq %79[^,], %%rax\n", mem) == 1 &&
                        (strstr(mem, "(%rbp)") != NULL || strstr(mem, "(%rip)") != NULL) &&
                        !strstr(mem, "%rax") && strlen(mem) < 76) {
                        char *l2 = line_ptrs[i + 1];
                        const char *rule_hit = NULL;
                        char rep_line[160];
                        if (strcmp(l2, "    movq (%rax), %rax\n") == 0) {
                            sprintf(rep_line, "    movq %s, %%rax\n", mem); rule_hit = "R3";
                        } else if (strcmp(l2, "    movl (%rax), %eax\n") == 0) {
                            sprintf(rep_line, "    movl %s, %%eax\n", mem); rule_hit = "R3";
                        } else if (strcmp(l2, "    movss (%rax), %xmm0\n") == 0 &&
                                   zcc_dyn_gpr_dead_after(line_ptrs, nlines, i + 2, rax_bit)) {
                            sprintf(rep_line, "    movss %s, %%xmm0\n", mem); rule_hit = "R3";
                        } else if (strcmp(l2, "    movsd (%rax), %xmm0\n") == 0 &&
                                   zcc_dyn_gpr_dead_after(line_ptrs, nlines, i + 2, rax_bit)) {
                            sprintf(rep_line, "    movsd %s, %%xmm0\n", mem); rule_hit = "R3";
                        } else if (strcmp(l2, "    movss %xmm0, (%rax)\n") == 0 &&
                                   zcc_dyn_gpr_dead_after(line_ptrs, nlines, i + 2, rax_bit)) {
                            sprintf(rep_line, "    movss %%xmm0, %s\n", mem); rule_hit = "R3";
                        } else if (strcmp(l2, "    movsd %xmm0, (%rax)\n") == 0 &&
                                   zcc_dyn_gpr_dead_after(line_ptrs, nlines, i + 2, rax_bit)) {
                            sprintf(rep_line, "    movsd %%xmm0, %s\n", mem); rule_hit = "R3";
                        }
                        if (rule_hit) {
                            char bbuf[2][256];
                            if (trace_path) for (int z = 0; z < 2; z++) { strncpy(bbuf[z], line_ptrs[i + z], 255); bbuf[z][255] = 0; }
                            strcpy(line_ptrs[i], rep_line);
                            line_ptrs[i + 1][0] = 0;
                            if (trace_path) zcc_dyn_cap_trace(trace_path, seq_id++, rule_hit, dpass, i, line_ptrs, nlines, i, 2, bbuf, i + 2, 0, 0);
                            eliminated += 1; i += 2; continue;
                        }
                    }
                }
            }
            /* R4c: Collapse 4-instr float store: movq %xmm0, %rax; movq %rax, %r11; leaq mem(%rbp), %rax; movl %r11d, (%rax) */
            if (i + 3 < nlines &&
                strcmp(l1, "    movq %xmm0, %rax\n") == 0 &&
                strcmp(line_ptrs[i + 1], "    movq %rax, %r11\n") == 0 &&
                strncmp(line_ptrs[i + 2], "    leaq ", 9) == 0 &&
                strcmp(line_ptrs[i + 3], "    movl %r11d, (%rax)\n") == 0 &&
                zcc_dyn_gpr_dead_after(line_ptrs, nlines, i + 4, rax_bit | r11_bit)) {
                char mem[80];
                mem[0] = 0;
                if (sscanf(line_ptrs[i + 2], "    leaq %79[^,], %%rax\n", mem) == 1 &&
                    strstr(mem, "(%rbp)") != NULL && !strstr(mem, "%rax") && !strstr(mem, "%r11")) {
                    char bbuf[4][256];
                    if (trace_path) for (int z = 0; z < 4; z++) { strncpy(bbuf[z], line_ptrs[i + z], 255); bbuf[z][255] = 0; }
                    sprintf(line_ptrs[i], "    movss %%xmm0, %s\n", mem);
                    line_ptrs[i + 1][0] = 0; line_ptrs[i + 2][0] = 0; line_ptrs[i + 3][0] = 0;
                    if (trace_path) zcc_dyn_cap_trace(trace_path, seq_id++, "R4c", dpass, i, line_ptrs, nlines, i, 4, bbuf, i + 4, 0, 0);
                    eliminated += 3; i += 4; continue;
                }
            }
            /* R4: Direct float32 XMM store without GPR push/pop spill (guarded via ZccDynInsnEffect) */
            if (i + 4 < nlines &&
                strcmp(l1, "    movd %xmm0, %eax\n") == 0 &&
                strcmp(line_ptrs[i + 1], "    pushq %rax\n") == 0) {
                int k;
                int found = -1;
                int rax_overwritten = 0;
                for (k = i + 2; k + 1 < nlines && k < i + 10; k++) {
                    char *lk = line_ptrs[k];
                    ZccDynInsnEffect ef;
                    if (zcc_dyn_is_skip(lk)) continue;
                    if (strcmp(lk, "    popq %r11\n") == 0 && strcmp(line_ptrs[k + 1], "    movl %r11d, (%rax)\n") == 0) {
                        if (rax_overwritten) found = k;
                        break;
                    }
                    zcc_dyn_analyze_insn(lk, &ef);
                    if (!ef.known || ef.is_cf_barrier || ef.touches_rsp || ef.is_terminal ||
                        (ef.xmm_read & xmm0_bit) || (ef.xmm_write & xmm0_bit) ||
                        (ef.gpr_read & r11_bit) || (ef.gpr_write & r11_bit) || (ef.gpr_partial_wr & r11_bit)) {
                        break;
                    }
                    if (!rax_overwritten) {
                        if ((ef.gpr_read | ef.gpr_partial_wr) & rax_bit) break;
                        if (ef.gpr_write & rax_bit) rax_overwritten = 1;
                    }
                }
                if (found >= 0) {
                    int has_trailing_mov = (found + 2 < nlines && strcmp(line_ptrs[found + 2], "    movq %r11, %rax\n") == 0);
                    int post_idx = has_trailing_mov ? (found + 3) : (found + 2);
                    if (zcc_dyn_gpr_dead_after(line_ptrs, nlines, post_idx, r11_bit)) {
                        int win_len = post_idx - i;
                        char bbuf[32][256];
                        if (win_len <= 32) {
                            if (trace_path) for (int z = 0; z < win_len; z++) { strncpy(bbuf[z], line_ptrs[i + z], 255); bbuf[z][255] = 0; }
                            line_ptrs[i][0] = 0;
                            line_ptrs[i + 1][0] = 0;
                            line_ptrs[found][0] = 0;
                            sprintf(line_ptrs[found + 1], "    movss %%xmm0, (%%rax)\n");
                            if (has_trailing_mov) {
                                sprintf(line_ptrs[found + 2], "    movd %%xmm0, %%eax\n");
                            }
                            if (trace_path) zcc_dyn_cap_trace(trace_path, seq_id++, "R4", dpass, i, line_ptrs, nlines, i, win_len, bbuf, post_idx, 0, 0);
                            eliminated += 3; i += 2; continue;
                        }
                    }
                }
            }
            /* R5: SIB scaled-index fusion (GNU as mode only + RAX/R11/RFLAGS dead) */
            if (!in_mem_asm && i + 2 < nlines &&
                (strcmp(l1, "    shlq $2, %r11\n") == 0 || strcmp(l1, "    shlq $3, %r11\n") == 0) &&
                strcmp(line_ptrs[i + 1], "    addq %r11, %rax\n") == 0) {
                int scale = (l1[10] == '2') ? 4 : 8;
                char *l3 = line_ptrs[i + 2];
                int match_load = (strcmp(l3, "    movss (%rax), %xmm0\n") == 0 ||
                                  strcmp(l3, "    movsd (%rax), %xmm0\n") == 0 ||
                                  strcmp(l3, "    movl (%rax), %eax\n") == 0 ||
                                  strcmp(l3, "    movq (%rax), %rax\n") == 0);
                int match_store = (strcmp(l3, "    movss %xmm0, (%rax)\n") == 0 ||
                                   strcmp(l3, "    movsd %xmm0, (%rax)\n") == 0);
                if ((match_load || match_store) &&
                    zcc_dyn_gpr_dead_after(line_ptrs, nlines, i + 3, rax_bit | r11_bit) &&
                    zcc_dyn_flags_dead_after(line_ptrs, nlines, i + 3)) {
                    char bbuf[3][256];
                    if (trace_path) for (int z = 0; z < 3; z++) { strncpy(bbuf[z], line_ptrs[i + z], 255); bbuf[z][255] = 0; }
                    if (strcmp(l3, "    movss (%rax), %xmm0\n") == 0) sprintf(line_ptrs[i], "    movss (%%rax,%%r11,%d), %%xmm0\n", scale);
                    else if (strcmp(l3, "    movsd (%rax), %xmm0\n") == 0) sprintf(line_ptrs[i], "    movsd (%%rax,%%r11,%d), %%xmm0\n", scale);
                    else if (strcmp(l3, "    movl (%rax), %eax\n") == 0) sprintf(line_ptrs[i], "    movl (%%rax,%%r11,%d), %%eax\n", scale);
                    else if (strcmp(l3, "    movq (%rax), %rax\n") == 0) sprintf(line_ptrs[i], "    movq (%%rax,%%r11,%d), %%rax\n", scale);
                    else if (strcmp(l3, "    movss %xmm0, (%rax)\n") == 0) sprintf(line_ptrs[i], "    movss %%xmm0, (%%rax,%%r11,%d)\n", scale);
                    else sprintf(line_ptrs[i], "    movsd %%xmm0, (%%rax,%%r11,%d)\n", scale);
                    line_ptrs[i + 1][0] = 0; line_ptrs[i + 2][0] = 0;
                    if (trace_path) zcc_dyn_cap_trace(trace_path, seq_id++, "R5", dpass, i, line_ptrs, nlines, i, 3, bbuf, i + 3, 0, 0);
                    eliminated += 2; i += 3; continue;
                }
            }
            /* R6: Leaf + Multi-Reg (%xmm1..%xmm7) scalar float stack-spill promotion */
            if (i + 3 < nlines && strcmp(l1, "    subq $8, %rsp\n") == 0 &&
                (strcmp(line_ptrs[i + 1], "    movss %xmm0, (%rsp)\n") == 0 ||
                 strcmp(line_ptrs[i + 1], "    movsd %xmm0, (%rsp)\n") == 0)) {
                int is_sd = (line_ptrs[i + 1][7] == 'd');
                const char *pop_pat = is_sd ? "    movsd (%rsp), %xmm1\n" : "    movss (%rsp), %xmm1\n";
                int k, found = -1, uses_xmm1 = 0;
                for (k = i + 2; k + 1 < nlines && k < i + 24; k++) {
                    char *lk = line_ptrs[k];
                    ZccDynInsnEffect ef;
                    if (strcmp(lk, pop_pat) == 0 && strcmp(line_ptrs[k + 1], "    addq $8, %rsp\n") == 0) {
                        found = k; break;
                    }
                    zcc_dyn_analyze_insn(lk, &ef);
                    if (ef.is_skip) continue;
                    if (!ef.known || ef.is_cf_barrier || ef.touches_rsp || ef.is_terminal) break;
                    if ((ef.xmm_read | ef.xmm_write | ef.xmm_read_64 | ef.xmm_read_upper) & xmm1_bit) uses_xmm1 = 1;
                }
                if (found >= 0) {
                    int need_hi32 = is_sd ? 0 : 1;
                    int x1_hi_safe = (zcc_dyn_prev_zero_hi(line_ptrs, i, xmm0_bit, need_hi32) ||
                                      zcc_dyn_xmm_hi_dead_after(line_ptrs, nlines, found + 2, xmm1_bit, need_hi32));
                    int xreg = uses_xmm1 ? zcc_dyn_find_free_xmm(line_ptrs, nlines, i) : 1;
                    if (xreg == 1 && !x1_hi_safe) {
                        xreg = zcc_dyn_find_free_xmm(line_ptrs, nlines, i);
                    }
                    if (xreg >= 1) {
                        int m2 = found + 2;
                        while (m2 < nlines && zcc_dyn_is_skip(line_ptrs[m2])) m2++;
                        int can_fuse_m2 = (xreg > 1 && m2 < nlines &&
                            (strcmp(line_ptrs[m2], "    addss %xmm1, %xmm0\n") == 0 ||
                             strcmp(line_ptrs[m2], "    mulss %xmm1, %xmm0\n") == 0 ||
                             strcmp(line_ptrs[m2], "    subss %xmm1, %xmm0\n") == 0 ||
                             strcmp(line_ptrs[m2], "    divss %xmm1, %xmm0\n") == 0 ||
                             strcmp(line_ptrs[m2], "    addsd %xmm1, %xmm0\n") == 0 ||
                             strcmp(line_ptrs[m2], "    mulsd %xmm1, %xmm0\n") == 0) &&
                            zcc_dyn_xmm_dead_after(line_ptrs, nlines, m2 + 1, xmm1_bit));
                        if (!can_fuse_m2 && !x1_hi_safe) xreg = -1;
                        if (xreg >= 1) {
                            int post_idx = can_fuse_m2 ? (m2 + 1) : (found + 2);
                        int win_len = post_idx - i;
                        if (win_len <= 32) {
                        char bbuf[32][256];
                        if (trace_path) {
                            for (int z = 0; z < win_len; z++) { strncpy(bbuf[z], line_ptrs[i + z], 255); bbuf[z][255] = 0; }
                        }
                        sprintf(line_ptrs[i], "    movaps %%xmm0, %%xmm%d\n", xreg);
                        line_ptrs[i + 1][0] = 0;
                        if (xreg == 1) {
                            line_ptrs[found][0] = 0;
                            line_ptrs[found + 1][0] = 0;
                            eliminated += 3;
                        } else if (can_fuse_m2) {
                            char opname[16];
                            sscanf(line_ptrs[m2], "    %15s", opname);
                            sprintf(line_ptrs[m2], "    %s %%xmm%d, %%xmm0\n", opname, xreg);
                            line_ptrs[found][0] = 0;
                            line_ptrs[found + 1][0] = 0;
                            eliminated += 3;
                        } else {
                            sprintf(line_ptrs[found], "    movaps %%xmm%d, %%xmm1\n", xreg);
                            line_ptrs[found + 1][0] = 0;
                            eliminated += 2;
                        }
                        if (trace_path) zcc_dyn_cap_trace(trace_path, seq_id++, "R6", dpass, i, line_ptrs, nlines, i, win_len, bbuf, post_idx, 0, 0);
                        i += 2; continue;
                        }
                        }
                    }
                }
            }
            /* R7: Commutative scalar float memory-operand fusion */
            if (!strict_nan && i + 2 < nlines && strcmp(l1, "    movaps %xmm0, %xmm1\n") == 0) {
                char *l2 = line_ptrs[i + 1], *l3 = line_ptrs[i + 2];
                char mem[80], op[16];
                mem[0] = 0; op[0] = 0;
                {
                    int is_r7_ss = (strncmp(l2, "    movss ", 10) == 0 && strstr(l2, "(%rbp), %xmm0\n") != NULL &&
                                    (strcmp(l3, "    mulss %xmm1, %xmm0\n") == 0 || strcmp(l3, "    addss %xmm1, %xmm0\n") == 0));
                    int is_r7_sd = (strncmp(l2, "    movsd ", 10) == 0 && strstr(l2, "(%rbp), %xmm0\n") != NULL &&
                                    (strcmp(l3, "    mulsd %xmm1, %xmm0\n") == 0 || strcmp(l3, "    addsd %xmm1, %xmm0\n") == 0));
                    if ((is_r7_ss || is_r7_sd) &&
                        zcc_dyn_xmm_dead_after(line_ptrs, nlines, i + 3, xmm1_bit) &&
                        (zcc_dyn_prev_zero_hi(line_ptrs, i, xmm0_bit, is_r7_ss) ||
                         zcc_dyn_xmm_hi_dead_after(line_ptrs, nlines, i + 3, xmm0_bit, is_r7_ss))) {
                        if (sscanf(l2, "    mov%*2s %79[^,], %%xmm0\n", mem) == 1 && sscanf(l3, "    %15s", op) == 1) {
                            char bbuf[3][256];
                            if (trace_path) for (int z = 0; z < 3; z++) { strncpy(bbuf[z], line_ptrs[i + z], 255); bbuf[z][255] = 0; }
                            sprintf(line_ptrs[i], "    %s %s, %%xmm0\n", op, mem);
                            line_ptrs[i + 1][0] = 0; line_ptrs[i + 2][0] = 0;
                            if (trace_path) zcc_dyn_cap_trace(trace_path, seq_id++, "R7", dpass, i, line_ptrs, nlines, i, 3, bbuf, i + 3, 0, 0);
                            eliminated += 2; i += 3; continue;
                        }
                    }
                }
            }
            /* R8: Compare-Branch fusion (%rax AND RFLAGS dead on both fall-through and target) */
            if (i + 4 < nlines &&
                (strncmp(l1, "    cmpl ", 9) == 0 || strncmp(l1, "    cmpq ", 9) == 0) &&
                strncmp(line_ptrs[i + 1], "    set", 7) == 0 &&
                strcmp(line_ptrs[i + 2], "    movzbl %al, %eax\n") == 0 &&
                strcmp(line_ptrs[i + 3], "    testl %eax, %eax\n") == 0 &&
                (strncmp(line_ptrs[i + 4], "    je ", 7) == 0 || strncmp(line_ptrs[i + 4], "    jne ", 8) == 0)) {
                char setop[16], lbl[64];
                setop[0] = 0; lbl[0] = 0;
                if (sscanf(line_ptrs[i + 1], "    %15s %%al", setop) == 1) {
                    int is_je = (strncmp(line_ptrs[i + 4], "    je ", 7) == 0);
                    const char *jcc = zcc_dyn_inv_cc(setop, is_je);
                    if (jcc && sscanf(line_ptrs[i + 4], is_je ? "    je %63s" : "    jne %63s", lbl) == 1) {
                        int fall_dead = (zcc_dyn_gpr_dead_after(line_ptrs, nlines, i + 5, rax_bit) &&
                                         zcc_dyn_flags_dead_after(line_ptrs, nlines, i + 5));
                        int tgt_idx = -1, k, tgt_dead = 0;
                        char tgt_hdr[70];
                        sprintf(tgt_hdr, "%s:\n", lbl);
                        if (fall_dead) {
                            for (k = i + 5; k < nlines; k++) {
                                if (strcmp(line_ptrs[k], tgt_hdr) == 0) {
                                    tgt_idx = k;
                                    tgt_dead = (zcc_dyn_gpr_dead_after(line_ptrs, nlines, k + 1, rax_bit) &&
                                                zcc_dyn_flags_dead_after(line_ptrs, nlines, k + 1));
                                    break;
                                }
                            }
                        }
                        if (fall_dead && tgt_dead && tgt_idx >= 0) {
                            char bbuf[5][256];
                            if (trace_path) for (int z = 0; z < 5; z++) { strncpy(bbuf[z], line_ptrs[i + z], 255); bbuf[z][255] = 0; }
                            line_ptrs[i + 1][0] = 0;
                            line_ptrs[i + 2][0] = 0;
                            line_ptrs[i + 3][0] = 0;
                            sprintf(line_ptrs[i + 4], "    %s %s\n", jcc, lbl);
                            if (trace_path) zcc_dyn_cap_trace(trace_path, seq_id++, "R8", dpass, i, line_ptrs, nlines, i, 5, bbuf, i + 5, tgt_idx + 1, 48);
                            eliminated += 3; i += 5; continue;
                        }
                    }
                }
            }
            i++;
        }
    }
    *nlines_ptr = compact_peep_lines_ex(line_ptrs, nlines, 0);
    if (post_dump) zcc_dyn_dump_lines(post_dump, line_ptrs, *nlines_ptr);
    if (trace_path && trace_path[0]) {
        FILE *tf = fopen(trace_path, "a");
        if (tf) {
            fprintf(tf, "{\"event\":\"summary\",\"applied_rewrites\":%d,\"lines_elided\":%d}\n", seq_id, eliminated);
            fclose(tf);
        }
    }
    return eliminated;
}

