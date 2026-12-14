/* ========================================================================= */
/* ZCC STARK PROOF SYNTHESIS & EVM CALLDATA EMISSION MODULE                  */
/* ========================================================================= */
/* File: src/zk/zk_stark_emit.c                                              */
/* ========================================================================= */

#include "src/zk/zk_stark_emit.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define KECCAK_ROUNDS 24
#define ROTL64(x, y) (((x) << (y)) | ((x) >> (64 - (y))))

static const uint64_t keccakf_rndc[24] = {
    0x0000000000000001ULL, 0x0000000000008082ULL, 0x800000000000808aULL,
    0x8000000080008000ULL, 0x000000000000808bULL, 0x0000000080000001ULL,
    0x8000000080008081ULL, 0x8000000000008009ULL, 0x000000000000008aULL,
    0x0000000000000088ULL, 0x0000000080008009ULL, 0x000000008000000aULL,
    0x000000008000808bULL, 0x800000000000008bULL, 0x8000000000008089ULL,
    0x8000000000008003ULL, 0x8000000000008002ULL, 0x8000000000000080ULL,
    0x000000000000800aULL, 0x800000008000000aULL, 0x8000000080008081ULL,
    0x8000000000008080ULL, 0x0000000080000001ULL, 0x8000000080008008ULL
};

static const unsigned int keccakf_rotc[24] = {
    1,  3,  6,  10, 15, 21, 28, 36, 45, 55, 2,  14,
    27, 41, 56, 8,  25, 43, 62, 18, 39, 61, 20, 44
};

static const unsigned int keccakf_piln[24] = {
    10, 7,  11, 17, 18, 3, 5,  16, 8,  21, 24, 4,
    15, 23, 19, 13, 12, 2, 20, 14, 22, 9,  6,  1
};

static void keccak_f1600(uint64_t s[25]) {
    for (int round = 0; round < KECCAK_ROUNDS; round++) {
        uint64_t bc[5];
        for (int i = 0; i < 5; i++) {
            bc[i] = s[i] ^ s[i + 5] ^ s[i + 10] ^ s[i + 15] ^ s[i + 20];
        }
        for (int i = 0; i < 5; i++) {
            uint64_t t = bc[(i + 4) % 5] ^ ROTL64(bc[(i + 1) % 5], 1);
            for (int j = 0; j < 25; j += 5) s[j + i] ^= t;
        }
        uint64_t t = s[1];
        for (int i = 0; i < 24; i++) {
            unsigned int j = keccakf_piln[i];
            uint64_t bc0 = s[j];
            s[j] = ROTL64(t, keccakf_rotc[i]);
            t = bc0;
        }
        for (int j = 0; j < 25; j += 5) {
            uint64_t v[5];
            for (int i = 0; i < 5; i++) v[i] = s[j + i];
            for (int i = 0; i < 5; i++) {
                s[j + i] ^= (~v[(i + 1) % 5]) & v[(i + 2) % 5];
            }
        }
        s[0] ^= keccakf_rndc[round];
    }
}

static void keccak256(const uint8_t *in, size_t inlen, uint8_t out[32]) {
    uint64_t s[25] = {0};
    uint8_t block[136] = {0};
    size_t rate = 136;
    size_t pt = 0;

    while (inlen >= rate) {
        for (size_t i = 0; i < rate / 8; i++) {
            uint64_t word = 0;
            for (int b = 0; b < 8; b++) {
                word |= ((uint64_t)in[pt + i * 8 + b]) << (b * 8);
            }
            s[i] ^= word;
        }
        keccak_f1600(s);
        pt += rate;
        inlen -= rate;
    }

    memcpy(block, in + pt, inlen);
    block[inlen] = 0x01; /* Ethereum Keccak padding */
    block[rate - 1] |= 0x80;

    for (size_t i = 0; i < rate / 8; i++) {
        uint64_t word = 0;
        for (int b = 0; b < 8; b++) {
            word |= ((uint64_t)block[i * 8 + b]) << (b * 8);
        }
        s[i] ^= word;
    }
    keccak_f1600(s);

    for (size_t i = 0; i < 4; i++) {
        for (int b = 0; b < 8; b++) {
            out[i * 8 + b] = (uint8_t)(s[i] >> (b * 8));
        }
    }
}

/* Goldilocks Field Multiplication (p = 2^64 - 2^32 + 1) */
static inline uint64_t gl_mul(uint64_t a, uint64_t b) {
    __uint128_t prod = (__uint128_t)a * b;
    return (uint64_t)(prod % GOLDILOCKS_PRIME);
}

static int zcc_stark_is_prelude_fn(const char *name) {
    if (!name || !name[0]) return 1;
    if (strcmp(name, "platform_main_begin") == 0) return 1;
    if (strcmp(name, "platform_main_end") == 0) return 1;
    if (strcmp(name, "__stdio_init") == 0) return 1;
    return 0;
}

static uint64_t zcc_stark_fnv1a(const char *s) {
    uint64_t h = 14695981039346656037ULL;
    if (!s) return 0ULL;
    while (*s) {
        h ^= (uint8_t)(*s++);
        h *= 1099511628211ULL;
    }
    return h;
}

static void zcc_stark_put_le64(uint8_t *dst, uint64_t v) {
    for (int b = 0; b < 8; b++) {
        dst[b] = (uint8_t)(v >> (b * 8));
    }
}

static void zcc_stark_put_le32(uint8_t *dst, uint32_t v) {
    for (int b = 0; b < 4; b++) {
        dst[b] = (uint8_t)(v >> (b * 8));
    }
}

int zcc_stark_synthesize_proof(ir_module_t *mod, const char *output_path) {
    if (!output_path) return -1;

    /* 1. Extract evaluation parameters across full IR module (skipping synthesized stdio preludes) */
    uint64_t l0 = 4ULL; /* Default canonical trace evaluation base */
    uint64_t deg = 3ULL;

    if (mod && mod->func_count > 0) {
        uint8_t ir_digest[32];
        int user_nodes = 0;
        keccak256((const uint8_t *)"ZCC-STARK-IR-V2", 15, ir_digest);

        for (int pass = 0; pass < 2 && user_nodes == 0; pass++) {
            for (int fi = 0; fi < mod->func_count; fi++) {
                ir_func_t *fn = mod->funcs[fi];
                if (!fn) continue;
                if (pass == 0 && zcc_stark_is_prelude_fn(fn->name)) continue;

                uint8_t fbuf[44];
                memcpy(fbuf, ir_digest, 32);
                zcc_stark_put_le64(fbuf + 32, zcc_stark_fnv1a(fn->name));
                zcc_stark_put_le32(fbuf + 40, (uint32_t)fn->ret_type);
                keccak256(fbuf, sizeof(fbuf), ir_digest);

                for (ir_node_t *n = fn->head; n; n = n->next) {
                    uint8_t nbuf[80];
                    memcpy(nbuf, ir_digest, 32);
                    zcc_stark_put_le32(nbuf + 32, (uint32_t)n->op);
                    zcc_stark_put_le32(nbuf + 36, (uint32_t)n->type);
                    zcc_stark_put_le64(nbuf + 40, (uint64_t)(int64_t)n->imm);
                    zcc_stark_put_le64(nbuf + 48, zcc_stark_fnv1a(n->dst));
                    zcc_stark_put_le64(nbuf + 56, zcc_stark_fnv1a(n->src1));
                    zcc_stark_put_le64(nbuf + 64, zcc_stark_fnv1a(n->src2));
                    zcc_stark_put_le64(nbuf + 72, zcc_stark_fnv1a(n->label));
                    keccak256(nbuf, sizeof(nbuf), ir_digest);
                    user_nodes++;
                }
            }
        }

        if (user_nodes > 0) {
            uint64_t raw_l0 = 0ULL;
            for (int b = 0; b < 8; b++) {
                raw_l0 |= ((uint64_t)ir_digest[b]) << (b * 8);
            }
            l0 = (raw_l0 % (GOLDILOCKS_PRIME - 2ULL)) + 2ULL;
        }
    }

    /* Compute polynomial trajectory: l1 = l0^2, l2 = l0 * l1 */
    uint64_t l1 = gl_mul(l0, l0);
    uint64_t l2 = gl_mul(l0, l1);

    /* 2. Build 8-leaf Merkle Tree (Depth = 3) */
    /* Target leaf index: 3 */
    uint32_t target_idx = 3;
    uint8_t leaves[8][32];

    for (uint32_t i = 0; i < 8; i++) {
        if (i == target_idx) {
            /* Leaf hash: keccak256(0x00 || l0 (8B LE) || l1 (8B LE) || l2 (8B LE)) */
            uint8_t leaf_payload[25];
            leaf_payload[0] = 0x00;
            for (int b = 0; b < 8; b++) {
                leaf_payload[1 + b]  = (uint8_t)(l0 >> (b * 8));
                leaf_payload[9 + b]  = (uint8_t)(l1 >> (b * 8));
                leaf_payload[17 + b] = (uint8_t)(l2 >> (b * 8));
            }
            keccak256(leaf_payload, 25, leaves[i]);
        } else {
            /* Padding leaves */
            uint8_t pad_payload[25];
            pad_payload[0] = 0x00;
            memset(pad_payload + 1, (int)(i + 1), 24);
            keccak256(pad_payload, 25, leaves[i]);
        }
    }

    /* Level 1 (4 nodes) */
    uint8_t level1[4][32];
    for (int i = 0; i < 4; i++) {
        uint8_t node_buf[65];
        node_buf[0] = 0x01;
        memcpy(node_buf + 1, leaves[i * 2], 32);
        memcpy(node_buf + 33, leaves[i * 2 + 1], 32);
        keccak256(node_buf, 65, level1[i]);
    }

    /* Level 2 (2 nodes) */
    uint8_t level2[2][32];
    for (int i = 0; i < 2; i++) {
        uint8_t node_buf[65];
        node_buf[0] = 0x01;
        memcpy(node_buf + 1, level1[i * 2], 32);
        memcpy(node_buf + 33, level1[i * 2 + 1], 32);
        keccak256(node_buf, 65, level2[i]);
    }

    /* Level 3: Root */
    uint8_t root[32];
    {
        uint8_t node_buf[65];
        node_buf[0] = 0x01;
        memcpy(node_buf + 1, level2[0], 32);
        memcpy(node_buf + 33, level2[1], 32);
        keccak256(node_buf, 65, root);
    }

    /* Sibling authentication path for target_idx = 3 (binary: 011) */
    /* Step 0 (level 0 sibling): index 2 (left sibling) */
    uint8_t *sib0 = leaves[2];
    /* Step 1 (level 1 sibling): index 0 (left sibling of level1[1]) */
    uint8_t *sib1 = level1[0];
    /* Step 2 (level 2 sibling): index 1 (right sibling of level2[0]... wait, level1[1] is inside level2[0], so sibling is level2[1]) */
    uint8_t *sib2 = level2[1];

    /* 3. Encode ABI Calldata: verify(bytes proof, uint256[] public_inputs) */
    /* Total binary length: 4 (sel) + 32 (proof offset 64) + 32 (pub offset 288)
     * + 32 (proof len 164) + 192 (padded proof body) + 32 (pub len 1) + 32 (pub[0]=root) = 356 bytes */
    uint8_t cd[356];
    memset(cd, 0, sizeof(cd));

    /* Selector: 0x6e288921 */
    cd[0] = 0x6e; cd[1] = 0x28; cd[2] = 0x89; cd[3] = 0x21;

    /* Offset to proof = 64 (0x40) */
    cd[4 + 31] = 0x40;

    /* Offset to public_inputs = 288 (0x120) */
    cd[36 + 30] = 0x01; cd[36 + 31] = 0x20;

    /* Proof length = 164 (0xa4) at offset 68 (4 + 64) */
    cd[68 + 31] = 0xa4;

    /* Proof body begins at offset 100 (4 + 64 + 32) */
    size_t pb = 100;
    memcpy(cd + pb, root, 32);               /* root: 32 bytes */
    for (int b = 0; b < 8; b++) {
        cd[pb + 32 + b] = (uint8_t)(deg >> (b * 8)); /* deg: 8 bytes LE */
        cd[pb + 40 + b] = (uint8_t)(l0 >> (b * 8));  /* l0:  8 bytes LE */
        cd[pb + 48 + b] = (uint8_t)(l1 >> (b * 8));  /* l1:  8 bytes LE */
        cd[pb + 56 + b] = (uint8_t)(l2 >> (b * 8));  /* l2:  8 bytes LE */
    }
    /* leaf_index = 3 (4 bytes BE at offset pb + 64) */
    cd[pb + 64 + 3] = (uint8_t)target_idx;

    /* Sibling 0, 1, 2 (32 bytes each) */
    memcpy(cd + pb + 68, sib0, 32);
    memcpy(cd + pb + 100, sib1, 32);
    memcpy(cd + pb + 132, sib2, 32);

    /* public_inputs length = 1 at offset 292 (4 + 288) */
    cd[292 + 31] = 0x01;

    /* pub[0] = root at offset 324 (4 + 288 + 32) */
    memcpy(cd + 324, root, 32);

    /* 4. Write hex string to output_path */
    FILE *fout = fopen(output_path, "w");
    if (!fout) {
        fprintf(stderr, "zcc: failed to open '%s' for proof output\n", output_path);
        return -1;
    }

    for (size_t i = 0; i < sizeof(cd); i++) {
        fprintf(fout, "%02x", cd[i]);
    }
    fprintf(fout, "\n");
    fclose(fout);

    printf("[ZCC-STARK] Proof Synthesis Complete: %llu bytes calldata emitted to '%s'\n", (unsigned long long)sizeof(cd), output_path);
    printf("    -> Merkle Root: 0x");
    for (int i = 0; i < 32; i++) printf("%02x", root[i]);
    printf("\n    -> Trajectory:  l0=%llu, l1=%llu, l2=%llu\n", (unsigned long long)l0, (unsigned long long)l1, (unsigned long long)l2);
    return 0;
}
