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
 * ZKAEDI PANTOMATH DYNAMIS SSA & Register-Resident Peephole Pass (R1..R8)
 * Integrated from experiments/pantomath_omega_iv/g02_dynamis_ssa_part5.patch
 * (SHA-256 fda8b52d861ed4a99c4702f1b5cfc22fd0ec51d53d89541d849d7ae869da28c1).
 * Independent formal Z3 SMT + differential + negative-control evidence:
 * tests/test_dynamis_ssa.py -> DYNAMIS_SSA_QUALIFICATION_RECEIPT.json
 * ============================================================================ */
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
    if (zcc_dyn_is_skip(nl)) return 1;
    if (strncmp(nl, "    .section ", 13) == 0 || strncmp(nl, "    .p2align ", 13) == 0 ||
        strncmp(nl, "    .long ", 10) == 0 || strncmp(nl, "    .quad ", 10) == 0 ||
        strcmp(nl, "    .text\n") == 0 || strncmp(nl, ".LS_flit_", 9) == 0) {
        return 1;
    }
    return 0;
}

static int zcc_dyn_is_rax_overwrite(const char *nl) {
    int nlen;
    if (strcmp(nl, "    movd %xmm0, %eax\n") == 0 ||
        strcmp(nl, "    movq %xmm0, %rax\n") == 0 ||
        strcmp(nl, "    xorq %rax, %rax\n") == 0 ||
        strcmp(nl, "    xorl %eax, %eax\n") == 0 ||
        strcmp(nl, "    popq %rax\n") == 0) {
        return 1;
    }
    nlen = (int)strlen(nl);
    if ((strncmp(nl, "    movq ", 9) == 0 || strncmp(nl, "    movl ", 9) == 0 || strncmp(nl, "    leaq ", 9) == 0) &&
        nlen >= 7 &&
        (strcmp(nl + nlen - 7, ", %rax\n") == 0 || strcmp(nl + nlen - 7, ", %eax\n") == 0) &&
        !strstr(nl, "(%rax)") && !strstr(nl, "%rax,") && !strstr(nl, "%eax,") &&
        !strstr(nl, "%ax") && !strstr(nl, "%al")) {
        return 1;
    }
    return 0;
}

static int zcc_dyn_rax_dead_after(char **line_ptrs, int nlines, int start_idx) {
    int k;
    for (k = start_idx; k < nlines && k < start_idx + 18; k++) {
        char *nl = line_ptrs[k];
        if (zcc_dyn_is_rodata_skip(nl)) continue;
        if (strchr(nl, ':') != NULL || strncmp(nl, "    j", 5) == 0 ||
            strstr(nl, "call") != NULL || strstr(nl, "ret") != NULL || strstr(nl, "leave") != NULL) {
            return 0;
        }
        if (zcc_dyn_is_rax_overwrite(nl)) return 1;
        if (strstr(nl, "%rax") == NULL && strstr(nl, "%eax") == NULL &&
            strstr(nl, "%ax") == NULL && strstr(nl, "%al") == NULL) {
            continue;
        }
        return 0;
    }
    return 0;
}

static int zcc_dyn_rax_r11_dead_after(char **line_ptrs, int nlines, int start_idx) {
    int k;
    int rax_dead = 0;
    int r11_dead = 0;
    for (k = start_idx; k < nlines && k < start_idx + 20; k++) {
        char *nl = line_ptrs[k];
        if (zcc_dyn_is_rodata_skip(nl)) continue;
        if (strchr(nl, ':') != NULL || strncmp(nl, "    j", 5) == 0 ||
            strstr(nl, "call") != NULL || strstr(nl, "ret") != NULL || strstr(nl, "leave") != NULL) {
            return 0;
        }
        if (!rax_dead && strstr(nl, "%rax") == NULL && strstr(nl, "%eax") == NULL &&
            strstr(nl, "%ax") == NULL && strstr(nl, "%al") == NULL) {
            /* ok */
        } else if (!rax_dead) {
            if (zcc_dyn_is_rax_overwrite(nl)) rax_dead = 1;
            else return 0;
        }
        if (!r11_dead) {
            if (strstr(nl, "%r11") == NULL) {
                /* ok */
            } else if ((strncmp(nl, "    movslq ", 11) == 0 || strncmp(nl, "    movq ", 9) == 0 ||
                        strncmp(nl, "    movl ", 9) == 0 || strcmp(nl, "    xorq %r11, %r11\n") == 0 ||
                        strcmp(nl, "    popq %r11\n") == 0) &&
                       strstr(nl, ", %r11\n") != NULL && !strstr(nl, "%r11,") && !strstr(nl, "(%r11)")) {
                r11_dead = 1;
            } else if (strcmp(nl, "    xorq %r11, %r11\n") == 0) {
                r11_dead = 1;
            } else {
                return 0;
            }
        }
        if (rax_dead && r11_dead) return 1;
    }
    return 0;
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
    if (getenv("ZCC_NO_DYNAMIS")) return 0;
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
                        sprintf(line_ptrs[i], "    movslq %%%s, %%r11\n", r32);
                        line_ptrs[i + 1][0] = 0; line_ptrs[i + 2][0] = 0;
                        line_ptrs[i + 3][0] = 0; line_ptrs[i + 4][0] = 0;
                        eliminated += 4; i += 5; continue;
                    }
                }
            }
            /* R2: Elide dead movq/movd XMM <-> GPR roundtrips */
            if (i + 1 < nlines &&
                (strcmp(l1, "    movq %xmm0, %rax\n") == 0 || strcmp(l1, "    movd %xmm0, %eax\n") == 0) &&
                (strcmp(line_ptrs[i + 1], "    movd %eax, %xmm0\n") == 0 ||
                 strcmp(line_ptrs[i + 1], "    movq %rax, %xmm0\n") == 0) &&
                zcc_dyn_rax_dead_after(line_ptrs, nlines, i + 2)) {
                line_ptrs[i][0] = 0; line_ptrs[i + 1][0] = 0;
                eliminated += 2; i += 2; continue;
            }
            /* R2c: Elide dead movd %xmm0, %eax immediately after float store when %rax/%eax is dead */
            if (i > 0 &&
                strcmp(l1, "    movd %xmm0, %eax\n") == 0 &&
                (strncmp(line_ptrs[i - 1], "    movss %xmm0, ", 17) == 0 ||
                 strncmp(line_ptrs[i - 1], "    movsd %xmm0, ", 17) == 0) &&
                zcc_dyn_rax_dead_after(line_ptrs, nlines, i + 1)) {
                line_ptrs[i][0] = 0;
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
                        if (strcmp(l2, "    movq (%rax), %rax\n") == 0) {
                            sprintf(line_ptrs[i], "    movq %s, %%rax\n", mem);
                            line_ptrs[i + 1][0] = 0; eliminated += 1; i += 2; continue;
                        }
                        if (strcmp(l2, "    movl (%rax), %eax\n") == 0) {
                            sprintf(line_ptrs[i], "    movl %s, %%eax\n", mem);
                            line_ptrs[i + 1][0] = 0; eliminated += 1; i += 2; continue;
                        }
                        if (strcmp(l2, "    movss (%rax), %xmm0\n") == 0 &&
                            zcc_dyn_rax_dead_after(line_ptrs, nlines, i + 2)) {
                            sprintf(line_ptrs[i], "    movss %s, %%xmm0\n", mem);
                            line_ptrs[i + 1][0] = 0; eliminated += 1; i += 2; continue;
                        }
                        if (strcmp(l2, "    movsd (%rax), %xmm0\n") == 0 &&
                            zcc_dyn_rax_dead_after(line_ptrs, nlines, i + 2)) {
                            sprintf(line_ptrs[i], "    movsd %s, %%xmm0\n", mem);
                            line_ptrs[i + 1][0] = 0; eliminated += 1; i += 2; continue;
                        }
                        if (strcmp(l2, "    movss %xmm0, (%rax)\n") == 0 &&
                            zcc_dyn_rax_dead_after(line_ptrs, nlines, i + 2)) {
                            sprintf(line_ptrs[i], "    movss %%xmm0, %s\n", mem);
                            line_ptrs[i + 1][0] = 0; eliminated += 1; i += 2; continue;
                        }
                        if (strcmp(l2, "    movsd %xmm0, (%rax)\n") == 0 &&
                            zcc_dyn_rax_dead_after(line_ptrs, nlines, i + 2)) {
                            sprintf(line_ptrs[i], "    movsd %%xmm0, %s\n", mem);
                            line_ptrs[i + 1][0] = 0; eliminated += 1; i += 2; continue;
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
                zcc_dyn_rax_r11_dead_after(line_ptrs, nlines, i + 4)) {
                char mem[80];
                mem[0] = 0;
                if (sscanf(line_ptrs[i + 2], "    leaq %79[^,], %%rax\n", mem) == 1 &&
                    strstr(mem, "(%rbp)") != NULL && !strstr(mem, "%rax") && !strstr(mem, "%r11")) {
                    sprintf(line_ptrs[i], "    movss %%xmm0, %s\n", mem);
                    line_ptrs[i + 1][0] = 0; line_ptrs[i + 2][0] = 0; line_ptrs[i + 3][0] = 0;
                    eliminated += 3; i += 4; continue;
                }
            }
            /* R4: Direct float32 XMM store without GPR push/pop spill */
            if (i + 4 < nlines &&
                strcmp(l1, "    movd %xmm0, %eax\n") == 0 &&
                strcmp(line_ptrs[i + 1], "    pushq %rax\n") == 0) {
                int k;
                int found = -1;
                for (k = i + 2; k + 1 < nlines && k < i + 10; k++) {
                    char *lk = line_ptrs[k];
                    if (zcc_dyn_is_skip(lk)) continue;
                    if (strcmp(lk, "    popq %r11\n") == 0 && strcmp(line_ptrs[k + 1], "    movl %r11d, (%rax)\n") == 0) {
                        found = k; break;
                    }
                    if (strstr(lk, "%rsp") || strstr(lk, "%xmm0") || strstr(lk, "call") ||
                        strstr(lk, "jmp") || strstr(lk, "ret") || strstr(lk, "push") ||
                        strstr(lk, "pop") || strchr(lk, ':') != NULL || strncmp(lk, "    j", 5) == 0) {
                        break;
                    }
                }
                if (found >= 0) {
                    line_ptrs[i][0] = 0;
                    line_ptrs[i + 1][0] = 0;
                    line_ptrs[found][0] = 0;
                    sprintf(line_ptrs[found + 1], "    movss %%xmm0, (%%rax)\n");
                    if (found + 2 < nlines && strcmp(line_ptrs[found + 2], "    movq %r11, %rax\n") == 0) {
                        sprintf(line_ptrs[found + 2], "    movd %%xmm0, %%eax\n");
                    }
                    eliminated += 3; i += 2; continue;
                }
            }
            /* R5: SIB scaled-index fusion (GNU as mode only; ZCC internal asm only accepts disp(%base)) */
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
                if ((match_load || match_store) && zcc_dyn_rax_r11_dead_after(line_ptrs, nlines, i + 3)) {
                    if (strcmp(l3, "    movss (%rax), %xmm0\n") == 0) sprintf(line_ptrs[i], "    movss (%%rax,%%r11,%d), %%xmm0\n", scale);
                    else if (strcmp(l3, "    movsd (%rax), %xmm0\n") == 0) sprintf(line_ptrs[i], "    movsd (%%rax,%%r11,%d), %%xmm0\n", scale);
                    else if (strcmp(l3, "    movl (%rax), %eax\n") == 0) sprintf(line_ptrs[i], "    movl (%%rax,%%r11,%d), %%eax\n", scale);
                    else if (strcmp(l3, "    movq (%rax), %rax\n") == 0) sprintf(line_ptrs[i], "    movq (%%rax,%%r11,%d), %%rax\n", scale);
                    else if (strcmp(l3, "    movss %xmm0, (%rax)\n") == 0) sprintf(line_ptrs[i], "    movss %%xmm0, (%%rax,%%r11,%d)\n", scale);
                    else sprintf(line_ptrs[i], "    movsd %%xmm0, (%%rax,%%r11,%d)\n", scale);
                    line_ptrs[i + 1][0] = 0; line_ptrs[i + 2][0] = 0;
                    eliminated += 2; i += 3; continue;
                }
            }
            /* R6: Leaf + Multi-Reg (%xmm2..%xmm7) scalar float stack-spill promotion */
            if (i + 3 < nlines && strcmp(l1, "    subq $8, %rsp\n") == 0 &&
                (strcmp(line_ptrs[i + 1], "    movss %xmm0, (%rsp)\n") == 0 ||
                 strcmp(line_ptrs[i + 1], "    movsd %xmm0, (%rsp)\n") == 0)) {
                int is_sd = (line_ptrs[i + 1][7] == 'd');
                const char *pop_pat = is_sd ? "    movsd (%rsp), %xmm1\n" : "    movss (%rsp), %xmm1\n";
                int k, found = -1, uses_xmm1 = 0;
                for (k = i + 2; k + 1 < nlines && k < i + 24; k++) {
                    char *lk = line_ptrs[k];
                    if (zcc_dyn_is_rodata_skip(lk)) continue;
                    if (strcmp(lk, pop_pat) == 0 && strcmp(line_ptrs[k + 1], "    addq $8, %rsp\n") == 0) {
                        found = k; break;
                    }
                    if (strstr(lk, "%xmm1") != NULL) uses_xmm1 = 1;
                    if (strstr(lk, "%rsp") || strstr(lk, "call") || strstr(lk, "jmp") ||
                        strstr(lk, "ret") || strstr(lk, "leave") || strstr(lk, "push") ||
                        strstr(lk, "pop") || strchr(lk, ':') != NULL || strncmp(lk, "    j", 5) == 0) {
                        break;
                    }
                }
                if (found >= 0) {
                    int xreg = uses_xmm1 ? zcc_dyn_find_free_xmm(line_ptrs, nlines, i) : 1;
                    if (xreg >= 1) {
                        sprintf(line_ptrs[i], "    movaps %%xmm0, %%xmm%d\n", xreg);
                        line_ptrs[i + 1][0] = 0;
                        if (xreg == 1) {
                            line_ptrs[found][0] = 0;
                            line_ptrs[found + 1][0] = 0;
                            eliminated += 3;
                        } else {
                            int m2 = found + 2;
                            while (m2 < nlines && zcc_dyn_is_skip(line_ptrs[m2])) m2++;
                            if (m2 < nlines &&
                                (strcmp(line_ptrs[m2], "    addss %xmm1, %xmm0\n") == 0 ||
                                 strcmp(line_ptrs[m2], "    mulss %xmm1, %xmm0\n") == 0 ||
                                 strcmp(line_ptrs[m2], "    subss %xmm1, %xmm0\n") == 0 ||
                                 strcmp(line_ptrs[m2], "    divss %xmm1, %xmm0\n") == 0 ||
                                 strcmp(line_ptrs[m2], "    addsd %xmm1, %xmm0\n") == 0 ||
                                 strcmp(line_ptrs[m2], "    mulsd %xmm1, %xmm0\n") == 0)) {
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
                        }
                        i += 2; continue;
                    }
                }
            }
            /* R7: Commutative scalar float memory-operand fusion */
            if (i + 2 < nlines && strcmp(l1, "    movaps %xmm0, %xmm1\n") == 0) {
                char *l2 = line_ptrs[i + 1], *l3 = line_ptrs[i + 2];
                char mem[80], op[16];
                mem[0] = 0; op[0] = 0;
                if ((strncmp(l2, "    movss ", 10) == 0 && strstr(l2, "(%rbp), %xmm0\n") != NULL &&
                     (strcmp(l3, "    mulss %xmm1, %xmm0\n") == 0 || strcmp(l3, "    addss %xmm1, %xmm0\n") == 0)) ||
                    (strncmp(l2, "    movsd ", 10) == 0 && strstr(l2, "(%rbp), %xmm0\n") != NULL &&
                     (strcmp(l3, "    mulsd %xmm1, %xmm0\n") == 0 || strcmp(l3, "    addsd %xmm1, %xmm0\n") == 0))) {
                    if (sscanf(l2, "    mov%*2s %79[^,], %%xmm0\n", mem) == 1 && sscanf(l3, "    %15s", op) == 1) {
                        sprintf(line_ptrs[i], "    %s %s, %%xmm0\n", op, mem);
                        line_ptrs[i + 1][0] = 0; line_ptrs[i + 2][0] = 0;
                        eliminated += 2; i += 3; continue;
                    }
                }
            }
            /* R8: Compare-Branch fusion */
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
                        int fall_dead = 0, tgt_dead = 0, k;
                        char tgt_hdr[70];
                        sprintf(tgt_hdr, "%s:\n", lbl);
                        for (k = i + 5; k < nlines && k < i + 10; k++) {
                            if (zcc_dyn_is_skip(line_ptrs[k])) continue;
                            if (zcc_dyn_is_rax_overwrite(line_ptrs[k])) fall_dead = 1;
                            break;
                        }
                        for (k = i + 5; k < nlines; k++) {
                            if (strcmp(line_ptrs[k], tgt_hdr) == 0) {
                                int k2;
                                for (k2 = k + 1; k2 < nlines && k2 < k + 8; k2++) {
                                    if (zcc_dyn_is_skip(line_ptrs[k2])) continue;
                                    if (zcc_dyn_is_rax_overwrite(line_ptrs[k2])) tgt_dead = 1;
                                    break;
                                }
                                break;
                            }
                        }
                        if (fall_dead && tgt_dead) {
                            line_ptrs[i + 1][0] = 0;
                            line_ptrs[i + 2][0] = 0;
                            line_ptrs[i + 3][0] = 0;
                            sprintf(line_ptrs[i + 4], "    %s %s\n", jcc, lbl);
                            eliminated += 3; i += 5; continue;
                        }
                    }
                }
            }
            i++;
        }
    }
    *nlines_ptr = compact_peep_lines_ex(line_ptrs, nlines, 0);
    return eliminated;
}

