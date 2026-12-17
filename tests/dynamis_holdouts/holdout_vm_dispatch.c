#include <stdint.h>
#include <stdio.h>

enum { OP_LOAD = 0, OP_ADD = 1, OP_MUL = 2, OP_XOR = 3, OP_ROTL = 4, OP_JMPNZ = 5, OP_HALT = 6 };

__attribute__((noinline)) static uint64_t vm_run(const uint8_t *code, int len, uint64_t seed) {
    uint64_t regs[8];
    for (int i = 0; i < 8; i++) regs[i] = seed + (uint64_t)i * 17ULL;
    int pc = 0;
    int budget = 500000;
    uint64_t acc = 0;
dispatch:
    if (pc < 0 || pc >= len || budget <= 0) goto halt_vm;
    budget--;
    uint8_t op = code[pc];
    uint8_t rd = code[pc + 1] & 7U;
    uint8_t rs = (code[pc + 1] >> 3) & 7U;
    uint8_t imm = code[pc + 2];
    switch (op) {
        case OP_LOAD: {
            uint64_t v = (uint64_t)imm + (regs[rs] & 0xffULL);
            regs[rd] = v * 3ULL;
            pc += 3;
            goto dispatch;
        }
        case OP_ADD: {
            uint64_t v = regs[rd] + regs[rs] + (uint64_t)imm;
            regs[rd] = v;
            acc ^= v;
            pc += 3;
            goto dispatch;
        }
        case OP_MUL: {
            uint64_t m = (regs[rd] | 1ULL) * ((uint64_t)imm + 3ULL);
            regs[rd] = m;
            pc += 3;
            goto dispatch;
        }
        case OP_XOR: {
            regs[rd] ^= regs[rs] ^ ((uint64_t)imm << 4);
            acc += regs[rd];
            pc += 3;
            goto dispatch;
        }
        case OP_ROTL: {
            uint32_t s = imm & 31U;
            uint32_t lo = (uint32_t)regs[rd];
            uint32_t rot = (s == 0U) ? lo : ((lo << s) | (lo >> (32U - s)));
            regs[rd] = ((uint64_t)rot << 32) | (regs[rs] & 0xffffffffULL);
            pc += 3;
            goto dispatch;
        }
        case OP_JMPNZ: {
            if (regs[rd] > 0ULL && budget > (int)imm) {
                regs[rd]--;
                pc = 0;
                goto dispatch;
            }
            pc += 3;
            goto dispatch;
        }
        case OP_HALT:
        default:
            goto halt_vm;
    }
halt_vm:
    for (int i = 0; i < 8; i++) acc = (acc * 1315423911ULL) ^ regs[i];
    return acc;
}

int main(void) {
    static const uint8_t prog[] = {
        OP_LOAD, (0 | (1 << 3)), 19,
        OP_ADD,  (2 | (0 << 3)), 7,
        OP_MUL,  (3 | (2 << 3)), 11,
        OP_XOR,  (4 | (3 << 3)), 5,
        OP_ROTL, (5 | (4 << 3)), 13,
        OP_ADD,  (6 | (5 << 3)), 23,
        OP_XOR,  (7 | (6 << 3)), 29,
        OP_JMPNZ,(7 | (0 << 3)), 1,
        OP_HALT, 0, 0
    };
    uint64_t total = 0;
    for (int r = 0; r < 12; r++) {
        total ^= vm_run(prog, (int)sizeof(prog), 0x12345678ULL + (uint64_t)r * 97ULL);
    }
    printf("HOLDOUT_VM=%016llx\n", (unsigned long long)total);
    return 0;
}
