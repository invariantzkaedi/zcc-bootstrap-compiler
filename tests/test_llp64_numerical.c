/*
 * ZCC Isodynamia Omega — Win64 LLP64 vs LP64 Numerical Width Parity Suite (G43)
 *
 * Verifies identical 64-bit `ir_node_t.imm`, 256-bit `uint256_t` limb layout,
 * multi-limb arithmetic/shift/sign/multiplication, and 64-bit FNV-1a across
 * Linux x86-64, macOS ARM64, and Windows x86-64.
 */
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "ir.h"
#include "evm_uint256.h"

static uint256_t make_u256(uint64_t l3, uint64_t l2, uint64_t l1, uint64_t l0) {
    uint256_t r;
    r.limbs[0] = l0;
    r.limbs[1] = l1;
    r.limbs[2] = l2;
    r.limbs[3] = l3;
    return r;
}

static uint64_t fnv1a_u64(const char *s) {
    uint64_t h = 14695981039346656037ULL;
    while (*s) {
        h ^= (unsigned char)*s++;
        h *= 1099511628211ULL;
    }
    return h;
}

static void print_u256_hex(const char *label, uint256_t v) {
    printf("    \"%s\": \"%016llx_%016llx_%016llx_%016llx\"",
           label,
           (unsigned long long)v.limbs[3],
           (unsigned long long)v.limbs[2],
           (unsigned long long)v.limbs[1],
           (unsigned long long)v.limbs[0]);
}

int main(void) {
    int width_ok = (sizeof(uint256_t) == 32 && sizeof(((ir_node_t *)0)->imm) == 8);

    /* Multi-limb carry across 64-bit boundaries */
    uint256_t a1 = make_u256(0ULL, 0ULL, 0ULL, 0xFFFFFFFFFFFFFFFFULL);
    uint256_t b1 = make_u256(0ULL, 0ULL, 0ULL, 1ULL);
    uint256_t r_carry1 = evm_u256_add(a1, b1);

    uint256_t a2 = make_u256(0x7FFFFFFFFFFFFFFFULL, 0xFFFFFFFFFFFFFFFFULL, 0xFFFFFFFFFFFFFFFFULL, 0xFFFFFFFFFFFFFFFFULL);
    uint256_t r_carry_all = evm_u256_add(a2, b1);

    /* Multi-limb borrow 0 - 1 => all-ones two's complement */
    uint256_t zero = make_u256(0ULL, 0ULL, 0ULL, 0ULL);
    uint256_t r_neg1 = evm_u256_sub(zero, b1);

    /* High-word multiplication exercising >> 32 on 64-bit limbs */
    uint256_t m1 = make_u256(0ULL, 0ULL, 0x0000000100000002ULL, 0x123456789ABCDEF0ULL);
    uint256_t m2 = make_u256(0ULL, 0ULL, 0x0000000300000004ULL, 0xFEDCBA9876543210ULL);
    uint256_t r_mul = evm_u256_mul(m1, m2);

    /* MSB sign detection exercising >> 63 on limb[3] */
    uint256_t high_bit = make_u256(0x8000000000000000ULL, 0ULL, 0ULL, 0ULL);
    int neg_max = evm_u256_is_neg(r_neg1);
    int neg_high = evm_u256_is_neg(high_bit);
    int neg_pos = evm_u256_is_neg(r_carry1);
    int is_z = evm_u256_is_zero(evm_u256_add(r_neg1, b1));

    /* Negation + SDIV */
    uint256_t val_pos = make_u256(0ULL, 0x1122334455667788ULL, 0x99AABBCCDDEEFF00ULL, 0x0102030405060708ULL);
    uint256_t r_neg = evm_u256_neg(val_pos);
    uint256_t r_sdiv = evm_u256_sdiv(r_neg, b1);

    /* Full 64-bit ir_node_t.imm round-trip above 32-bit range */
    ir_node_t node;
    memset(&node, 0, sizeof(node));
    node.imm = (long long)0x123456789ABCDEF0LL;
    uint64_t imm_check = (uint64_t)node.imm;

    uint64_t h1 = fnv1a_u64("ZKAEDI_ISODYNAMIA_OMEGA_2026");
    uint64_t h2 = fnv1a_u64("uint256_limb_64bit_llp64_parity");

    int checks_ok = (
        width_ok &&
        r_carry1.limbs[0] == 0ULL && r_carry1.limbs[1] == 1ULL &&
        r_carry_all.limbs[3] == 0x8000000000000000ULL && r_carry_all.limbs[0] == 0ULL &&
        neg_max == 1 && neg_high == 1 && neg_pos == 0 && is_z == 1 &&
        memcmp(&r_sdiv, &r_neg, sizeof(uint256_t)) == 0 &&
        imm_check == 0x123456789ABCDEF0ULL &&
        h1 != 0ULL && h2 != 0ULL
    );

    printf("{\n");
    printf("  \"schemaVersion\": \"2.2\",\n");
    printf("  \"sizeofUint256\": %llu,\n", (unsigned long long)sizeof(uint256_t));
    printf("  \"sizeofIrImm\": %llu,\n", (unsigned long long)sizeof(node.imm));
    printf("  \"immHex\": \"0x%016llx\",\n", (unsigned long long)imm_check);
    printf("  \"fnv1aH1\": \"0x%016llx\",\n", (unsigned long long)h1);
    printf("  \"fnv1aH2\": \"0x%016llx\",\n", (unsigned long long)h2);
    printf("  \"signFlags\": [%d, %d, %d, %d],\n", neg_max, neg_high, neg_pos, is_z);
    printf("  \"vectors\": {\n");
    print_u256_hex("carry1", r_carry1); printf(",\n");
    print_u256_hex("carryAll", r_carry_all); printf(",\n");
    print_u256_hex("neg1", r_neg1); printf(",\n");
    print_u256_hex("mul", r_mul); printf(",\n");
    print_u256_hex("negVal", r_neg); printf(",\n");
    print_u256_hex("sdivVal", r_sdiv); printf("\n");
    printf("  },\n");
    printf("  \"passed\": %s\n", checks_ok ? "true" : "false");
    printf("}\n");

    return checks_ok ? 0 : 1;
}
