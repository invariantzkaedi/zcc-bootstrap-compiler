/* SPDX-License-Identifier: MIT */
/* Native C99 runner & canonical float32 hex-dump harness for ZKAEDI QUANTUM AETHERIUM */
#ifndef _POSIX_C_SOURCE
#define _POSIX_C_SOURCE 199309L
#endif
#include <stdio.h>
#include <time.h>

#define QA_USE_SIMD128 0
#include "quantum_aetherium_kernel.c"

static double now_ms(void) {
    struct timespec ts;
    clock_gettime(1, &ts);
    return ((double)ts.tv_sec * 1000.0) + ((double)ts.tv_nsec / 1000000.0);
}

static void dump_f32_le_hex(const char *label, const float *arr, int count) {
    int i;
    printf("%s=", label);
    for (i = 0; i < count; i++) {
        union {
            float f;
            unsigned int u;
        } conv;
        unsigned int u;
        conv.f = arr[i];
        u = conv.u;
        printf("%02x%02x%02x%02x",
               u & 0xffu,
               (u >> 8) & 0xffu,
               (u >> 16) & 0xffu,
               (u >> 24) & 0xffu);
    }
    printf("\n");
}

static void dump_f32_json_arr(const char *label, const float *arr, int count) {
    int i;
    printf("%s=[", label);
    for (i = 0; i < count; i++) {
        printf("%s%.8g", (i > 0) ? "," : "", (double)arr[i]);
    }
    printf("]\n");
}

int main(void) {
    double t0, t1;
    int chsh_ent, chsh_prod, dom, best_k, iters;
    int err;

    printf("SIMD_COMPILED=%d\n", qa_simd_compiled());

    /* 1a. Linear CTQW on 8x8 torus (localized center (3,3), dt=0.05, 40 steps = t=2.0) */
    qa_lattice_init(3, 3, 0);
    qa_lattice_step(40, 0.05f, 0.0f, 0.0f);
    dom = qa_lattice_observables(0.0f, 0.0f);
    printf("CTQW_LIN_DOM=%d\n", dom);
    dump_f32_le_hex("CTQW_LIN_PROBS_HEX", qa_buf_probs(), 64);
    dump_f32_le_hex("CTQW_LIN_OBS_HEX", qa_buf_obs(), 8);
    dump_f32_json_arr("CTQW_LIN_OBS_VAL", qa_buf_obs(), 8);

    /* 1b. Aharonov-Bohm Peierls flux CTQW (dual-slit mode=1, flux=0.785398f, 40 steps) */
    qa_lattice_init(3, 3, 1);
    qa_lattice_step(40, 0.05f, 0.0f, 0.785398f);
    dom = qa_lattice_observables(0.0f, 0.785398f);
    printf("CTQW_AB_DOM=%d\n", dom);
    dump_f32_le_hex("CTQW_AB_PROBS_HEX", qa_buf_probs(), 64);
    dump_f32_le_hex("CTQW_AB_OBS_HEX", qa_buf_obs(), 8);
    dump_f32_json_arr("CTQW_AB_OBS_VAL", qa_buf_obs(), 8);

    /* 1c. Nonlinear Gross-Pitaevskii soliton (localized (3,3), kappa=4.0f, 60 steps) */
    qa_lattice_init(3, 3, 0);
    qa_lattice_step(60, 0.04f, 4.0f, 0.0f);
    dom = qa_lattice_observables(4.0f, 0.0f);
    printf("CTQW_GP_DOM=%d\n", dom);
    dump_f32_le_hex("CTQW_GP_PROBS_HEX", qa_buf_probs(), 64);
    dump_f32_le_hex("CTQW_GP_OBS_HEX", qa_buf_obs(), 8);
    dump_f32_json_arr("CTQW_GP_OBS_VAL", qa_buf_obs(), 8);

    /* 2. CHSH Bell Inequality Sweep (entangled=1 vs product=0) */
    chsh_ent = qa_run_chsh_sweep(1);
    printf("CHSH_ENT_MAX_X10000=%d\n", chsh_ent);
    dump_f32_le_hex("CHSH_ENT_HEX", qa_buf_chsh(), 32);
    dump_f32_json_arr("CHSH_ENT_VAL", qa_buf_chsh(), 32);

    chsh_prod = qa_run_chsh_sweep(0);
    printf("CHSH_PROD_MAX_X10000=%d\n", chsh_prod);
    dump_f32_le_hex("CHSH_PROD_HEX", qa_buf_chsh(), 32);
    dump_f32_json_arr("CHSH_PROD_VAL", qa_buf_chsh(), 32);

    /* 3a. 3-Qubit Bit-Flip QEC across err_mask=0..7 */
    for (err = 0; err < 8; err++) {
        int syn = qa_run_qec_3qubit(1.25f, err);
        char lbl[32];
        sprintf(lbl, "QEC_MASK%d_HEX", err);
        printf("QEC_MASK%d_SYN=%d\n", err, syn);
        dump_f32_le_hex(lbl, qa_buf_qec(), 8);
        sprintf(lbl, "QEC_MASK%d_VAL", err);
        dump_f32_json_arr(lbl, qa_buf_qec(), 8);
    }

    /* 3b. Gram-Schmidt U(2) Drift Test (1000 layers) */
    qa_gram_schmidt_u2_drift_test(1000);
    dump_f32_le_hex("GS_DRIFT_HEX", qa_buf_qec() + 8, 4);
    dump_f32_json_arr("GS_DRIFT_VAL", qa_buf_qec() + 8, 4);

    /* 4. 4-Qubit Grover Amplitude Amplification (target=11, max_iters=8) */
    best_k = qa_run_grover_4q(11, 8);
    printf("GROVER_BEST_K=%d\n", best_k);
    dump_f32_le_hex("GROVER_CURVE_HEX", qa_buf_grover(), 9);
    dump_f32_json_arr("GROVER_CURVE_VAL", qa_buf_grover(), 9);
    dump_f32_le_hex("GROVER_PROBS_HEX", qa_buf_grover() + 16, 16);
    dump_f32_json_arr("GROVER_PROBS_VAL", qa_buf_grover() + 16, 16);

    /* 5. Micro-benchmark: 500 calls of qa_lattice_step(20, 0.04f, 2.0f, 0.5f) */
    qa_lattice_init(3, 3, 0);
    t0 = now_ms();
    for (iters = 0; iters < 500; iters++) {
        qa_lattice_step(20, 0.04f, 2.0f, 0.5f);
    }
    t1 = now_ms();
    printf("BENCH_500X20_MS=%.3f\n", t1 - t0);
    return 0;
}
