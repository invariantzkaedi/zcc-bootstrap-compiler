/* SPDX-License-Identifier: MIT */
/* tests/test_dynamis_guards.c — G06 Mechanical Live-Register & Fail-Closed Guard Tests
   Links directly against src/x86_codegen_sse.c and invokes zcc_dynamis_ssa_peephole()
   on 12 adversarial live-state / unknown-insn cases + positive controls.
   Compile: gcc -O2 -I. tests/test_dynamis_guards.c src/x86_codegen_sse.c -o build/test_dynamis_guards.bin
*/
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

extern int zcc_dynamis_ssa_peephole(char **line_ptrs, int *nlines_ptr, int in_mem_asm);

int compact_peep_lines_ex(char **line_ptrs, int nlines, int keep_empty) {
    int w = 0;
    (void)keep_empty;
    for (int i = 0; i < nlines; i++) {
        if (line_ptrs[i] && line_ptrs[i][0] != '\0') {
            line_ptrs[w++] = line_ptrs[i];
        }
    }
    return w;
}

static int run_case(const char *name, const char **init_lines, int cnt, int in_mem_asm,
                    int expect_zero_elim, const char *must_contain, const char *must_not_contain) {
    char *ptrs[64];
    int n = cnt;
    int elim;
    int has_must = (must_contain == NULL);
    int has_bad = 0;

    for (int i = 0; i < cnt; i++) {
        ptrs[i] = (char *)malloc(256);
        strcpy(ptrs[i], init_lines[i]);
    }
    elim = zcc_dynamis_ssa_peephole(ptrs, &n, in_mem_asm);

    for (int i = 0; i < n; i++) {
        if (must_contain && strstr(ptrs[i], must_contain)) has_must = 1;
        if (must_not_contain && strstr(ptrs[i], must_not_contain)) has_bad = 1;
    }
    if ((expect_zero_elim && elim != 0) || (!expect_zero_elim && elim <= 0) || !has_must || has_bad) {
        fprintf(stderr, "FAIL %s: elim=%d expect_zero=%d has_must=%d has_bad=%d\n",
                name, elim, expect_zero_elim, has_must, has_bad);
        for (int i = 0; i < n; i++) fprintf(stderr, "  [%d] %s", i, ptrs[i]);
        return 1;
    }
    printf("PASS %s (elim=%d)\n", name, elim);
    return 0;
}

int main(void) {
    int fails = 0;

    { const char *c[] = {"    movd %xmm0, %eax\n", "    movd %eax, %xmm0\n", "    addq %rax, %rbx\n", "    ret\n"};
      fails += run_case("NC_R2_LIVE_RAX", c, 4, 0, 1, "movd %xmm0, %eax", NULL); }

    { const char *c[] = {"    movq %xmm0, %rax\n", "    movd %eax, %xmm0\n", "    xorl %eax, %eax\n", "    movaps %xmm0, (%rdi)\n"};
      fails += run_case("NC_R2_CROSS_WIDTH", c, 4, 0, 1, "movq %xmm0, %rax", NULL); }

    { const char *c[] = {"    movd %xmm0, %eax\n", "    movd %eax, %xmm0\n", "    xorl %eax, %eax\n", "    movaps %xmm0, (%rdi)\n"};
      fails += run_case("NC_R2_LIVE_UPPER_XMM0", c, 4, 0, 1, "movd %eax, %xmm0", NULL); }

    { const char *c[] = {"    movss %xmm0, -4(%rbp)\n", "    movd %xmm0, %eax\n", "    movq %rax, %rdi\n"};
      fails += run_case("NC_R2C_LIVE_RAX", c, 3, 0, 1, "movd %xmm0, %eax", NULL); }

    { const char *c[] = {"    leaq -8(%rbp), %rax\n", "    movss (%rax), %xmm0\n", "    movq %rax, %rdi\n"};
      fails += run_case("NC_R3_LIVE_RAX", c, 3, 0, 1, "leaq -8(%rbp), %rax", NULL); }

    { const char *c[] = {"    movd %xmm0, %eax\n", "    pushq %rax\n", "    leaq -8(%rbp), %rax\n",
                         "    popq %r11\n", "    movl %r11d, (%rax)\n", "    movq %r11, %rdi\n"};
      fails += run_case("NC_R4_LIVE_R11", c, 6, 0, 1, "pushq %rax", NULL); }

    { const char *c[] = {"    movd %xmm0, %eax\n", "    pushq %rax\n", "    addq $4, %rax\n",
                         "    popq %r11\n", "    movl %r11d, (%rax)\n", "    xorq %r11, %r11\n"};
      fails += run_case("NC_R4_READS_RAX_BEFORE_DEF", c, 6, 0, 1, "pushq %rax", NULL); }

    { const char *c[] = {"    shlq $2, %r11\n", "    addq %r11, %rax\n", "    movss (%rax), %xmm0\n",
                         "    je .L1\n", "    xorq %rax, %rax\n", "    xorq %r11, %r11\n"};
      fails += run_case("NC_R5_LIVE_FLAGS", c, 6, 0, 1, "shlq $2, %r11", NULL); }

    { const char *c[] = {"    shlq $2, %r11\n", "    addq %r11, %rax\n", "    movss (%rax), %xmm0\n",
                         "    xorl %eax, %eax\n", "    xorq %r11, %r11\n"};
      fails += run_case("NC_R5_IN_MEM_ASM", c, 5, 1, 1, "shlq $2, %r11", NULL); }

    { const char *c[] = {"    subq $8, %rsp\n", "    movss %xmm0, (%rsp)\n", "    movss -4(%rbp), %xmm1\n",
                         "    movss %xmm1, %xmm0\n", "    movss (%rsp), %xmm1\n", "    addq $8, %rsp\n",
                         "    addss %xmm1, %xmm0\n", "    addss %xmm1, %xmm0\n", "    movss -8(%rbp), %xmm1\n"};
      fails += run_case("NC_R6_FUSED_LIVE_XMM1", c, 9, 0, 0, "movaps %xmm2, %xmm1", "addss %xmm2, %xmm0"); }

    { const char *c[] = {"    movaps %xmm0, %xmm1\n", "    movss -4(%rbp), %xmm0\n",
                         "    addss %xmm1, %xmm0\n", "    addss %xmm1, %xmm0\n"};
      fails += run_case("NC_R7_LIVE_XMM1", c, 4, 0, 1, "movaps %xmm0, %xmm1", NULL); }

    { const char *c[] = {"    cmpl $0, %eax\n", "    setl %al\n", "    movzbl %al, %eax\n",
                         "    testl %eax, %eax\n", "    je .L1\n", "    cpuid\n", ".L1:\n", "    xorl %eax, %eax\n"};
      fails += run_case("NC_R8_UNKNOWN_INSN_CF", c, 8, 0, 1, "setl %al", NULL); }

    { const char *c[] = {"    movsd -8(%rbp), %xmm0\n", "    movq %xmm0, %rax\n", "    movd %eax, %xmm0\n",
                         "    xorl %eax, %eax\n", "    ucomisd %xmm1, %xmm0\n"};
      fails += run_case("NC_R2_DOUBLE_READ_AFTER_MOVD", c, 5, 0, 1, "movq %xmm0, %rax", NULL); }

    /* Positive control: dead RAX, dead R11, dead RFLAGS, dead XMM1, dead upper XMM0 -> MUST rewrite */
    { const char *c[] = {"    shlq $2, %r11\n", "    addq %r11, %rax\n", "    movss (%rax), %xmm0\n",
                         "    xorl %eax, %eax\n", "    xorq %r11, %r11\n", "    ret\n"};
      fails += run_case("PC_R5_SAFE", c, 6, 0, 0, "(%rax,%r11,4)", "shlq $2"); }

    return fails ? 1 : 0;
}
