/* SPDX-License-Identifier: MIT */
/* ZKAEDI QUANTUM AETHERIUM — Freestanding Zero-Import C99 Quantum Engine */
#ifndef QUANTUM_AETHERIUM_KERNEL_C
#define QUANTUM_AETHERIUM_KERNEL_C

#ifndef QA_USE_SIMD128
#define QA_USE_SIMD128 0
#endif

#define QA_N64 64
#define QA_PI 3.14159265358979323846f
#define QA_TWO_PI 6.28318530717958647692f
#define QA_HALF_PI 1.57079632679489661923f
#define QA_INV_SQRT2 0.70710678118654752440f
#define QA_SQRT2 1.41421356237309504880f
#define QA_LN2 0.69314718055994530942f

/* Static state buffers — zero dynamic allocation, zero imports */
static float g_psi_re[QA_N64];
static float g_psi_im[QA_N64];
static float g_psi0_re[QA_N64];
static float g_psi0_im[QA_N64];
static float g_probs[QA_N64];
static float g_obs[16];

/* RK4 workspace for 8x8 2D torus CTQW + Gross-Pitaevskii soliton */
static float g_k1_re[QA_N64];
static float g_k1_im[QA_N64];
static float g_k2_re[QA_N64];
static float g_k2_im[QA_N64];
static float g_k3_re[QA_N64];
static float g_k3_im[QA_N64];
static float g_k4_re[QA_N64];
static float g_k4_im[QA_N64];
static float g_tmp_re[QA_N64];
static float g_tmp_im[QA_N64];
static float g_dens[QA_N64];
static float g_scale_buf[QA_N64];
static float g_h_re[QA_N64];
static float g_h_im[QA_N64];

/* 6-qubit statevector (2^6 = 64 amplitudes) + experiment output buffers */
static float g_q_re[QA_N64];
static float g_q_im[QA_N64];
static float g_chsh[32];
static float g_grover[32];
static float g_qec[16];

int qa_simd_compiled(void) {
#if defined(QA_WASM) && (QA_USE_SIMD128 == 1)
    return 1;
#else
    return 0;
#endif
}

float *qa_buf_psi_re(void) { return g_psi_re; }
float *qa_buf_psi_im(void) { return g_psi_im; }
float *qa_buf_probs(void) { return g_probs; }
float *qa_buf_obs(void) { return g_obs; }
float *qa_buf_qstate_re(void) { return g_q_re; }
float *qa_buf_qstate_im(void) { return g_q_im; }
float *qa_buf_chsh(void) { return g_chsh; }
float *qa_buf_grover(void) { return g_grover; }
float *qa_buf_qec(void) { return g_qec; }

/* Deterministic freestanding IEEE-754 float32 math (no libm, no union punning) */
static float qa_fabsf(float x) {
    return (x < 0.0f) ? -x : x;
}

static float qa_sqrtf(float x) {
    float y;
    float s;
    int e;
    int i;
    if (x <= 0.0f) return 0.0f;
    s = x;
    e = 0;
    while (s >= 4.0f) {
        s *= 0.25f;
        e += 1;
    }
    while (s < 1.0f) {
        s *= 4.0f;
        e -= 1;
    }
    y = 0.5f * (1.0f + s);
    for (i = 0; i < 8; i++) {
        y = 0.5f * (y + (s / y));
    }
    while (e > 0) {
        y *= 2.0f;
        e -= 1;
    }
    while (e < 0) {
        y *= 0.5f;
        e += 1;
    }
    return y;
}

static float qa_wrap_pi(float x) {
    while (x > QA_PI) x -= QA_TWO_PI;
    while (x < -QA_PI) x += QA_TWO_PI;
    return x;
}

static float qa_sin_core(float x) {
    float x2 = x * x;
    float term = x;
    float sum = x;
    term *= -x2 / 6.0f;
    sum += term;
    term *= -x2 / 20.0f;
    sum += term;
    term *= -x2 / 42.0f;
    sum += term;
    term *= -x2 / 72.0f;
    sum += term;
    term *= -x2 / 110.0f;
    sum += term;
    return sum;
}

static float qa_cos_core(float x) {
    float x2 = x * x;
    float term = 1.0f;
    float sum = 1.0f;
    term *= -x2 / 2.0f;
    sum += term;
    term *= -x2 / 12.0f;
    sum += term;
    term *= -x2 / 30.0f;
    sum += term;
    term *= -x2 / 56.0f;
    sum += term;
    term *= -x2 / 90.0f;
    sum += term;
    return sum;
}

static float qa_sinf(float x) {
    float r = qa_wrap_pi(x);
    if (r > QA_HALF_PI) {
        r = QA_PI - r;
    } else if (r < -QA_HALF_PI) {
        r = -QA_PI - r;
    }
    return qa_sin_core(r);
}

static float qa_cosf(float x) {
    float r = qa_wrap_pi(x);
    if (r > QA_HALF_PI) {
        return -qa_cos_core(QA_PI - r);
    }
    if (r < -QA_HALF_PI) {
        return -qa_cos_core(-QA_PI - r);
    }
    return qa_cos_core(r);
}

static float qa_expf_neg(float x) {
    /* Evaluates exp(-x) for x >= 0 via squaring or direct Taylor on small x */
    float sum;
    float term;
    int k;
    int halvings = 0;
    float z = -x;
    while (z < -0.5f) {
        z *= 0.5f;
        halvings += 1;
    }
    sum = 1.0f;
    term = 1.0f;
    for (k = 1; k <= 10; k++) {
        term = term * z / (float)k;
        sum += term;
    }
    while (halvings > 0) {
        sum = sum * sum;
        halvings -= 1;
    }
    return sum;
}

static float qa_logf(float x) {
    float m;
    float u;
    float u2;
    float powu;
    float series;
    int k = 0;
    int n;
    if (x <= 0.0f) return -32.236191f;
    m = x;
    while (m > QA_SQRT2) {
        m *= 0.5f;
        k += 1;
    }
    while (m < QA_INV_SQRT2) {
        m *= 2.0f;
        k -= 1;
    }
    u = (m - 1.0f) / (m + 1.0f);
    u2 = u * u;
    powu = u;
    series = 0.0f;
    for (n = 1; n <= 13; n += 2) {
        series += powu / (float)n;
        powu *= u2;
    }
    return (2.0f * series) + ((float)k * QA_LN2);
}

/* ========================================================================= */
/* Experiment 1: 8x8 2D Lattice CTQW + Gross-Pitaevskii + Aharonov-Bohm Flux */
/* ========================================================================= */

static void qa_compute_density(float *dst, const float *re, const float *im) {
    int i;
#if defined(QA_WASM) && (QA_USE_SIMD128 == 1)
    for (i = 0; i < QA_N64; i++) {
        dst[i] = re[i] * re[i];
    }
    for (i = 0; i < QA_N64; i++) {
        g_tmp_re[i] = im[i] * im[i];
    }
    for (i = 0; i < QA_N64; i++) {
        dst[i] += g_tmp_re[i];
    }
#else
    for (i = QA_N64 - 1; i >= 0; i--) {
        float rr = re[i] * re[i];
        float ii = im[i] * im[i];
        dst[i] = rr + ii;
    }
#endif
}

static void qa_apply_hamiltonian_2d(
    const float *in_re, const float *in_im,
    float *out_re, float *out_im,
    float kappa, float cflux, float sflux
) {
    int y, x, i;
    /* Step 1: density |psi|^2 */
    for (i = 0; i < QA_N64; i++) {
        g_dens[i] = (in_re[i] * in_re[i]) + (in_im[i] * in_im[i]);
    }
    /* Step 2: H|psi> on 8x8 periodic torus with Peierls flux along +x/-x */
    for (y = 0; y < 8; y++) {
        int ym = (y + 7) & 7;
        int yp = (y + 1) & 7;
        for (x = 0; x < 8; x++) {
            int idx = (y << 3) | x;
            int xm = (x + 7) & 7;
            int xp = (x + 1) & 7;
            int i_xm = (y << 3) | xm;
            int i_xp = (y << 3) | xp;
            int i_ym = (ym << 3) | x;
            int i_yp = (yp << 3) | x;

            float vr = in_re[idx];
            float vi = in_im[idx];
            float nl = 4.0f + (kappa * g_dens[idx]);

            /* +x neighbor with exp(+i*flux) */
            float pr = (cflux * in_re[i_xp]) - (sflux * in_im[i_xp]);
            float pi = (sflux * in_re[i_xp]) + (cflux * in_im[i_xp]);
            /* -x neighbor with exp(-i*flux) */
            float mr = (cflux * in_re[i_xm]) + (sflux * in_im[i_xm]);
            float mi = (-sflux * in_re[i_xm]) + (cflux * in_im[i_xm]);

            float sum_re = pr + mr + in_re[i_yp] + in_re[i_ym];
            float sum_im = pi + mi + in_im[i_yp] + in_im[i_ym];

            float hr = (nl * vr) - sum_re;
            float hi = (nl * vi) - sum_im;

            /* -i * H|psi> => (hi, -hr) */
            out_re[idx] = hi;
            out_im[idx] = -hr;
        }
    }
}

static void qa_vec_mac(float *dst, const float *base, const float *dir, float h) {
    int i;
#if defined(QA_WASM) && (QA_USE_SIMD128 == 1)
    for (i = 0; i < QA_N64; i++) {
        g_scale_buf[i] = h;
    }
    for (i = 0; i < QA_N64; i++) {
        dst[i] = dir[i] * g_scale_buf[i];
    }
    for (i = 0; i < QA_N64; i++) {
        dst[i] += base[i];
    }
#else
    for (i = QA_N64 - 1; i >= 0; i--) {
        dst[i] = base[i] + (dir[i] * h);
    }
#endif
}

static void qa_vec_rk4_combine(float *state, const float *k1, const float *k2, const float *k3, const float *k4, float dt6) {
    int i;
#if defined(QA_WASM) && (QA_USE_SIMD128 == 1)
    for (i = 0; i < QA_N64; i++) {
        g_scale_buf[i] = 2.0f * k2[i];
    }
    for (i = 0; i < QA_N64; i++) {
        g_dens[i] = 2.0f * k3[i];
    }
    for (i = 0; i < QA_N64; i++) {
        g_scale_buf[i] += k1[i];
    }
    for (i = 0; i < QA_N64; i++) {
        g_scale_buf[i] += g_dens[i];
    }
    for (i = 0; i < QA_N64; i++) {
        g_scale_buf[i] += k4[i];
    }
    for (i = 0; i < QA_N64; i++) {
        g_dens[i] = dt6;
    }
    for (i = 0; i < QA_N64; i++) {
        g_scale_buf[i] *= g_dens[i];
    }
    for (i = 0; i < QA_N64; i++) {
        state[i] += g_scale_buf[i];
    }
#else
    for (i = QA_N64 - 1; i >= 0; i--) {
        float acc = k1[i] + (2.0f * k2[i]) + (2.0f * k3[i]) + k4[i];
        state[i] += dt6 * acc;
    }
#endif
}

static void qa_vec_scale(float *arr, float s) {
    int i;
#if defined(QA_WASM) && (QA_USE_SIMD128 == 1)
    for (i = 0; i < QA_N64; i++) {
        g_scale_buf[i] = s;
    }
    for (i = 0; i < QA_N64; i++) {
        arr[i] *= g_scale_buf[i];
    }
#else
    for (i = QA_N64 - 1; i >= 0; i--) {
        arr[i] *= s;
    }
#endif
}

int qa_lattice_init(int cx, int cy, int mode) {
    int y, x, i;
    float norm2 = 0.0f;
    float inv_norm;
    int cx_wrap = cx & 7;
    int cy_wrap = cy & 7;

    for (i = 0; i < QA_N64; i++) {
        g_psi_re[i] = 0.0f;
        g_psi_im[i] = 0.0f;
    }

    if (mode == 0) {
        int idx = (cy_wrap << 3) | cx_wrap;
        g_psi_re[idx] = 1.0f;
    } else if (mode == 1) {
        int s1 = (cy_wrap << 3) | ((cx_wrap + 6) & 7);
        int s2 = (cy_wrap << 3) | ((cx_wrap + 2) & 7);
        g_psi_re[s1] = QA_INV_SQRT2;
        g_psi_re[s2] = QA_INV_SQRT2;
    } else {
        for (y = 0; y < 8; y++) {
            for (x = 0; x < 8; x++) {
                int idx = (y << 3) | x;
                int dx = x - cx_wrap;
                int dy = y - cy_wrap;
                float r2;
                float amp;
                float phase;
                if (dx > 4) dx -= 8;
                if (dx < -4) dx += 8;
                if (dy > 4) dy -= 8;
                if (dy < -4) dy += 8;
                r2 = (float)((dx * dx) + (dy * dy));
                amp = qa_expf_neg(r2 * 0.35f);
                phase = 0.9f * (float)dx + 0.45f * (float)dy;
                g_psi_re[idx] = amp * qa_cosf(phase);
                g_psi_im[idx] = amp * qa_sinf(phase);
            }
        }
    }

    for (i = 0; i < QA_N64; i++) {
        norm2 += (g_psi_re[i] * g_psi_re[i]) + (g_psi_im[i] * g_psi_im[i]);
    }
    inv_norm = (norm2 > 0.0f) ? (1.0f / qa_sqrtf(norm2)) : 1.0f;
    for (i = 0; i < QA_N64; i++) {
        g_psi_re[i] *= inv_norm;
        g_psi_im[i] *= inv_norm;
        g_psi0_re[i] = g_psi_re[i];
        g_psi0_im[i] = g_psi_im[i];
        g_probs[i] = (g_psi_re[i] * g_psi_re[i]) + (g_psi_im[i] * g_psi_im[i]);
    }
    return QA_N64;
}

int qa_lattice_step(int steps, float dt, float kappa, float flux) {
    int s, i;
    float half_dt = 0.5f * dt;
    float dt6 = dt / 6.0f;
    float cflux = qa_cosf(flux);
    float sflux = qa_sinf(flux);

    if (steps <= 0 || steps > 20000) return -1;

    for (s = 0; s < steps; s++) {
        float norm2 = 0.0f;
        float inv_norm;

        qa_apply_hamiltonian_2d(g_psi_re, g_psi_im, g_k1_re, g_k1_im, kappa, cflux, sflux);

        qa_vec_mac(g_tmp_re, g_psi_re, g_k1_re, half_dt);
        qa_vec_mac(g_tmp_im, g_psi_im, g_k1_im, half_dt);
        qa_apply_hamiltonian_2d(g_tmp_re, g_tmp_im, g_k2_re, g_k2_im, kappa, cflux, sflux);

        qa_vec_mac(g_tmp_re, g_psi_re, g_k2_re, half_dt);
        qa_vec_mac(g_tmp_im, g_psi_im, g_k2_im, half_dt);
        qa_apply_hamiltonian_2d(g_tmp_re, g_tmp_im, g_k3_re, g_k3_im, kappa, cflux, sflux);

        qa_vec_mac(g_tmp_re, g_psi_re, g_k3_re, dt);
        qa_vec_mac(g_tmp_im, g_psi_im, g_k3_im, dt);
        qa_apply_hamiltonian_2d(g_tmp_re, g_tmp_im, g_k4_re, g_k4_im, kappa, cflux, sflux);

        qa_vec_rk4_combine(g_psi_re, g_k1_re, g_k2_re, g_k3_re, g_k4_re, dt6);
        qa_vec_rk4_combine(g_psi_im, g_k1_im, g_k2_im, g_k3_im, g_k4_im, dt6);

        qa_compute_density(g_probs, g_psi_re, g_psi_im);
        for (i = 0; i < QA_N64; i++) {
            norm2 += g_probs[i];
        }
        inv_norm = (norm2 > 0.0f) ? (1.0f / qa_sqrtf(norm2)) : 1.0f;
        qa_vec_scale(g_psi_re, inv_norm);
        qa_vec_scale(g_psi_im, inv_norm);
    }

    qa_compute_density(g_probs, g_psi_re, g_psi_im);
    return steps;
}

int qa_lattice_observables(float kappa, float flux) {
    int i, y, x;
    float norm = 0.0f;
    float sum_p2 = 0.0f;
    float entropy = 0.0f;
    float ov_re = 0.0f;
    float ov_im = 0.0f;
    float max_p = -1.0f;
    int dom_idx = 0;
    float mean_x = 0.0f;
    float mean_y = 0.0f;
    float var_r = 0.0f;
    float cflux = qa_cosf(flux);
    float sflux = qa_sinf(flux);
    float energy = 0.0f;

    qa_compute_density(g_probs, g_psi_re, g_psi_im);
    for (i = 0; i < QA_N64; i++) {
        float p = g_probs[i];
        norm += p;
        sum_p2 += p * p;
        if (p > 1e-12f) {
            entropy -= p * qa_logf(p);
        }
        ov_re += (g_psi0_re[i] * g_psi_re[i]) + (g_psi0_im[i] * g_psi_im[i]);
        ov_im += (g_psi0_re[i] * g_psi_im[i]) - (g_psi0_im[i] * g_psi_re[i]);
        if (p > max_p) {
            max_p = p;
            dom_idx = i;
        }
        x = i & 7;
        y = i >> 3;
        mean_x += p * (float)x;
        mean_y += p * (float)y;
    }

    for (i = 0; i < QA_N64; i++) {
        float dx = (float)(i & 7) - mean_x;
        float dy = (float)(i >> 3) - mean_y;
        var_r += g_probs[i] * ((dx * dx) + (dy * dy));
    }

    qa_apply_hamiltonian_2d(g_psi_re, g_psi_im, g_h_re, g_h_im, kappa, cflux, sflux);
    /* Remember apply_hamiltonian returns -i * H|psi> = (Hi, -Hr), so H|psi> = (-g_h_im, g_h_re) */
    for (i = 0; i < QA_N64; i++) {
        float hr = -g_h_im[i];
        float hi = g_h_re[i];
        energy += (g_psi_re[i] * hr) + (g_psi_im[i] * hi);
    }

    g_obs[0] = norm;
    g_obs[1] = (sum_p2 > 1e-12f) ? (1.0f / sum_p2) : 0.0f;
    g_obs[2] = entropy;
    g_obs[3] = (ov_re * ov_re) + (ov_im * ov_im);
    g_obs[4] = energy;
    g_obs[5] = qa_sqrtf(var_r);
    g_obs[6] = max_p;
    g_obs[7] = (float)dom_idx;
    return dom_idx;
}

/* ========================================================================= */
/* Universal 6-Qubit Statevector Engine (2^6 = 64 complex amplitudes)        */
/* ========================================================================= */

static void qa_q_reset(void) {
    int i;
    for (i = 0; i < QA_N64; i++) {
        g_q_re[i] = 0.0f;
        g_q_im[i] = 0.0f;
    }
    g_q_re[0] = 1.0f;
}

static void qa_q_gate1(int q, float u00r, float u00i, float u01r, float u01i,
                       float u10r, float u10i, float u11r, float u11i) {
    int i;
    int bit = 1 << q;
    for (i = 0; i < QA_N64; i++) {
        if ((i & bit) == 0) {
            int j = i | bit;
            float a_r = g_q_re[i];
            float a_i = g_q_im[i];
            float b_r = g_q_re[j];
            float b_i = g_q_im[j];
            g_q_re[i] = ((u00r * a_r) - (u00i * a_i)) + ((u01r * b_r) - (u01i * b_i));
            g_q_im[i] = ((u00r * a_i) + (u00i * a_r)) + ((u01r * b_i) + (u01i * b_r));
            g_q_re[j] = ((u10r * a_r) - (u10i * a_i)) + ((u11r * b_r) - (u11i * b_i));
            g_q_im[j] = ((u10r * a_i) + (u10i * a_r)) + ((u11r * b_i) + (u11i * b_r));
        }
    }
}

static void qa_q_h(int q) {
    qa_q_gate1(q, QA_INV_SQRT2, 0.0f, QA_INV_SQRT2, 0.0f,
                  QA_INV_SQRT2, 0.0f, -QA_INV_SQRT2, 0.0f);
}

static void qa_q_x(int q) {
    qa_q_gate1(q, 0.0f, 0.0f, 1.0f, 0.0f, 1.0f, 0.0f, 0.0f, 0.0f);
}

static void qa_q_ry(int q, float theta) {
    float half = 0.5f * theta;
    float c = qa_cosf(half);
    float s = qa_sinf(half);
    qa_q_gate1(q, c, 0.0f, -s, 0.0f, s, 0.0f, c, 0.0f);
}

static void qa_q_cnot(int ctrl, int tgt) {
    int i;
    int cbit = 1 << ctrl;
    int tbit = 1 << tgt;
    for (i = 0; i < QA_N64; i++) {
        if (((i & cbit) != 0) && ((i & tbit) == 0)) {
            int j = i | tbit;
            float tr = g_q_re[i];
            float ti = g_q_im[i];
            g_q_re[i] = g_q_re[j];
            g_q_im[i] = g_q_im[j];
            g_q_re[j] = tr;
            g_q_im[j] = ti;
        }
    }
}

/* ========================================================================= */
/* Experiment 2: CHSH Bell Inequality Sweep (Entangled vs Separable)         */
/* ========================================================================= */

static float qa_measure_zz_01(void) {
    int i;
    float exp_val = 0.0f;
    for (i = 0; i < QA_N64; i++) {
        float p = (g_q_re[i] * g_q_re[i]) + (g_q_im[i] * g_q_im[i]);
        int b0 = i & 1;
        int b1 = (i >> 1) & 1;
        float sgn = (b0 == b1) ? 1.0f : -1.0f;
        exp_val += sgn * p;
    }
    return exp_val;
}

static float qa_eval_bell_correlator(int entangled, float ang_a, float ang_b) {
    qa_q_reset();
    if (entangled != 0) {
        qa_q_h(0);
        qa_q_cnot(0, 1);
    }
    qa_q_ry(0, -ang_a);
    qa_q_ry(1, -ang_b);
    return qa_measure_zz_01();
}

int qa_run_chsh_sweep(int entangled) {
    int k;
    float max_abs_s = 0.0f;
    for (k = 0; k < 32; k++) {
        float th = (QA_TWO_PI * (float)k) / 32.0f;
        float a = 0.0f;
        float ap = QA_HALF_PI;
        float b = th;
        float bp = th + QA_HALF_PI;
        float e_ab = qa_eval_bell_correlator(entangled, a, b);
        float e_abp = qa_eval_bell_correlator(entangled, a, bp);
        float e_apb = qa_eval_bell_correlator(entangled, ap, b);
        float e_apbp = qa_eval_bell_correlator(entangled, ap, bp);
        float s_val = e_ab - e_abp + e_apb + e_apbp;
        float abs_s = qa_fabsf(s_val);
        g_chsh[k] = s_val;
        if (abs_s > max_abs_s) max_abs_s = abs_s;
    }
    return (int)((max_abs_s * 10000.0f) + 0.5f);
}

/* ========================================================================= */
/* Experiment 3: 3-Qubit Bit-Flip QEC + Gram-Schmidt U(2) Drift Stabilizer   */
/* ========================================================================= */

static float qa_q0_fidelity(float target_re0, float target_re1) {
    int i;
    float p0_re = 0.0f;
    float p0_im = 0.0f;
    /* Marginal overlap with (target_re0|0> + target_re1|1>) on q0 traced over other qubits */
    float fid = 0.0f;
    for (i = 0; i < QA_N64; i += 2) {
        int j = i | 1;
        float r0 = g_q_re[i];
        float im0 = g_q_im[i];
        float r1 = g_q_re[j];
        float im1 = g_q_im[j];
        p0_re = (target_re0 * r0) + (target_re1 * r1);
        p0_im = (target_re0 * im0) + (target_re1 * im1);
        fid += (p0_re * p0_re) + (p0_im * p0_im);
    }
    return fid;
}

int qa_run_qec_3qubit(float theta, int err_mask) {
    int i;
    float c0 = qa_cosf(0.5f * theta);
    float s1 = qa_sinf(0.5f * theta);
    float fid_before;
    float fid_after;
    float p_syn[4];
    float norm = 0.0f;
    int dom_syn = 0;
    float best_syn_p = -1.0f;

    qa_q_reset();
    qa_q_ry(0, theta);
    qa_q_cnot(0, 1);
    qa_q_cnot(0, 2);

    if ((err_mask & 1) != 0) qa_q_x(0);
    if ((err_mask & 2) != 0) qa_q_x(1);
    if ((err_mask & 4) != 0) qa_q_x(2);

    /* Uncorrected fidelity if decoded directly without syndrome correction */
    qa_q_cnot(0, 1);
    qa_q_cnot(0, 2);
    fid_before = qa_q0_fidelity(c0, s1);

    /* Re-run full protected syndrome extraction + recovery */
    qa_q_reset();
    qa_q_ry(0, theta);
    qa_q_cnot(0, 1);
    qa_q_cnot(0, 2);

    if ((err_mask & 1) != 0) qa_q_x(0);
    if ((err_mask & 2) != 0) qa_q_x(1);
    if ((err_mask & 4) != 0) qa_q_x(2);

    /* Syndrome ancillas q3 = Z0 Z1, q4 = Z1 Z2 */
    qa_q_cnot(0, 3);
    qa_q_cnot(1, 3);
    qa_q_cnot(1, 4);
    qa_q_cnot(2, 4);

    for (i = 0; i < 4; i++) {
        p_syn[i] = 0.0f;
    }
    for (i = 0; i < QA_N64; i++) {
        float p = (g_q_re[i] * g_q_re[i]) + (g_q_im[i] * g_q_im[i]);
        int syn = ((i >> 3) & 1) | (((i >> 4) & 1) << 1);
        p_syn[syn] += p;
        norm += p;
    }
    for (i = 0; i < 4; i++) {
        if (p_syn[i] > best_syn_p) {
            best_syn_p = p_syn[i];
            dom_syn = i;
        }
    }

    /* Syndrome-conditioned X recovery: syn==1 (s0=1,s1=0)->q0, syn==3->q1, syn==2->q2 */
    for (i = 0; i < QA_N64; i++) {
        int s0 = (i >> 3) & 1;
        int s1b = (i >> 4) & 1;
        int tgt_bit = 0;
        if (s0 == 1 && s1b == 0) tgt_bit = 1;
        else if (s0 == 1 && s1b == 1) tgt_bit = 2;
        else if (s0 == 0 && s1b == 1) tgt_bit = 4;
        if (tgt_bit != 0 && ((i & tgt_bit) == 0)) {
            int j = i | tgt_bit;
            float tr = g_q_re[i];
            float ti = g_q_im[i];
            g_q_re[i] = g_q_re[j];
            g_q_im[i] = g_q_im[j];
            g_q_re[j] = tr;
            g_q_im[j] = ti;
        }
    }

    /* Decode */
    qa_q_cnot(0, 1);
    qa_q_cnot(0, 2);
    fid_after = qa_q0_fidelity(c0, s1);

    g_qec[0] = fid_before;
    g_qec[1] = fid_after;
    g_qec[2] = (float)dom_syn;
    g_qec[3] = p_syn[0];
    g_qec[4] = p_syn[1];
    g_qec[5] = p_syn[3];
    g_qec[6] = p_syn[2];
    g_qec[7] = norm;
    return dom_syn;
}

static float qa_u2_frobenius_drift(
    float u00r, float u00i, float u01r, float u01i,
    float u10r, float u10i, float u11r, float u11i
) {
    /* Compute M = U^dagger U - I and return Frobenius norm */
    float m00r = (u00r * u00r + u00i * u00i) + (u10r * u10r + u10i * u10i) - 1.0f;
    float m11r = (u01r * u01r + u01i * u01i) + (u11r * u11r + u11i * u11i) - 1.0f;
    float m01r = (u00r * u01r + u00i * u01i) + (u10r * u11r + u10i * u11i);
    float m01i = (u00r * u01i - u00i * u01r) + (u10r * u11i - u10i * u11r);
    float sum2 = (m00r * m00r) + (m11r * m11r) + (2.0f * ((m01r * m01r) + (m01i * m01i)));
    return qa_sqrtf(sum2);
}

int qa_gram_schmidt_u2_drift_test(int layers) {
    int k;
    /* Base step rotation slightly non-exact in float32 to accumulate IEEE-754 drift */
    float c = qa_cosf(0.371234f);
    float s = qa_sinf(0.371234f);
    float p_c = qa_cosf(0.2179f);
    float p_s = qa_sinf(0.2179f);
    /* Step matrix R = diag(1, e^{i*phi}) * Ry(2*theta) */
    float r00r = c, r00i = 0.0f;
    float r01r = -s, r01i = 0.0f;
    float r10r = p_c * s, r10i = p_s * s;
    float r11r = p_c * c, r11i = p_s * c;

    /* Unstabilized accumulator A */
    float a00r = 1.0f, a00i = 0.0f, a01r = 0.0f, a01i = 0.0f;
    float a10r = 0.0f, a10i = 0.0f, a11r = 1.0f, a11i = 0.0f;

    /* Gram-Schmidt stabilized accumulator B */
    float b00r = 1.0f, b00i = 0.0f, b01r = 0.0f, b01i = 0.0f;
    float b10r = 0.0f, b10i = 0.0f, b11r = 1.0f, b11i = 0.0f;

    if (layers <= 0 || layers > 50000) return -1;

    for (k = 0; k < layers; k++) {
        float na00r = (r00r * a00r - r00i * a00i) + (r01r * a10r - r01i * a10i);
        float na00i = (r00r * a00i + r00i * a00r) + (r01r * a10i + r01i * a10r);
        float na01r = (r00r * a01r - r00i * a01i) + (r01r * a11r - r01i * a11i);
        float na01i = (r00r * a01i + r00i * a01r) + (r01r * a11i + r01i * a11r);
        float na10r = (r10r * a00r - r10i * a00i) + (r11r * a10r - r11i * a10i);
        float na10i = (r10r * a00i + r10i * a00r) + (r11r * a10i + r11i * a10r);
        float na11r = (r10r * a01r - r10i * a01i) + (r11r * a11r - r11i * a11i);
        float na11i = (r10r * a01i + r10i * a01r) + (r11r * a11i + r11i * a11r);
        a00r = na00r; a00i = na00i; a01r = na01r; a01i = na01i;
        a10r = na10r; a10i = na10i; a11r = na11r; a11i = na11i;

        {
            float nb00r = (r00r * b00r - r00i * b00i) + (r01r * b10r - r01i * b10i);
            float nb00i = (r00r * b00i + r00i * b00r) + (r01r * b10i + r01i * b10r);
            float nb01r = (r00r * b01r - r00i * b01i) + (r01r * b11r - r01i * b11i);
            float nb01i = (r00r * b01i + r00i * b01r) + (r01r * b11i + r01i * b11r);
            float nb10r = (r10r * b00r - r10i * b00i) + (r11r * b10r - r11i * b10i);
            float nb10i = (r10r * b00i + r10i * b00r) + (r11r * b10i + r11i * b10r);
            float nb11r = (r10r * b01r - r10i * b01i) + (r11r * b11r - r11i * b11i);
            float nb11i = (r10r * b01i + r10i * b01r) + (r11r * b11i + r11i * b11r);

            /* Complex Gram-Schmidt orthogonalization on columns (col0, col1) */
            float n0 = qa_sqrtf((nb00r * nb00r + nb00i * nb00i) + (nb10r * nb10r + nb10i * nb10i));
            float inv0 = (n0 > 0.0f) ? (1.0f / n0) : 1.0f;
            float q00r = nb00r * inv0, q00i = nb00i * inv0;
            float q10r = nb10r * inv0, q10i = nb10i * inv0;
            float dotr = (q00r * nb01r + q00i * nb01i) + (q10r * nb11r + q10i * nb11i);
            float doti = (q00r * nb01i - q00i * nb01r) + (q10r * nb11i - q10i * nb11r);
            float v01r = nb01r - ((dotr * q00r) - (doti * q00i));
            float v01i = nb01i - ((dotr * q00i) + (doti * q00r));
            float v11r = nb11r - ((dotr * q10r) - (doti * q10i));
            float v11i = nb11i - ((dotr * q10i) + (doti * q10r));
            float n1 = qa_sqrtf((v01r * v01r + v01i * v01i) + (v11r * v11r + v11i * v11i));
            float inv1 = (n1 > 0.0f) ? (1.0f / n1) : 1.0f;

            b00r = q00r; b00i = q00i; b10r = q10r; b10i = q10i;
            b01r = v01r * inv1; b01i = v01i * inv1;
            b11r = v11r * inv1; b11i = v11i * inv1;
        }
    }

    g_qec[8] = qa_u2_frobenius_drift(a00r, a00i, a01r, a01i, a10r, a10i, a11r, a11i);
    g_qec[9] = qa_u2_frobenius_drift(b00r, b00i, b01r, b01i, b10r, b10i, b11r, b11i);
    g_qec[10] = (float)layers;
    g_qec[11] = (g_qec[9] > 0.0f) ? (g_qec[8] / g_qec[9]) : 0.0f;
    return layers;
}

/* ========================================================================= */
/* Experiment 4: 4-Qubit Grover Amplitude Amplification (16 basis states)    */
/* ========================================================================= */

int qa_run_grover_4q(int target, int max_iters) {
    int k, i;
    int tgt = target & 15;
    int best_k = 0;
    float best_p = -1.0f;

    if (max_iters < 0) max_iters = 0;
    if (max_iters > 8) max_iters = 8;

    qa_q_reset();
    for (i = 0; i < 4; i++) {
        qa_q_h(i);
    }

    for (i = 0; i < 32; i++) {
        g_grover[i] = 0.0f;
    }

    g_grover[0] = (g_q_re[tgt] * g_q_re[tgt]) + (g_q_im[tgt] * g_q_im[tgt]);
    if (g_grover[0] > best_p) {
        best_p = g_grover[0];
        best_k = 0;
    }

    for (k = 1; k <= max_iters; k++) {
        float mean_re = 0.0f;
        float mean_im = 0.0f;
        float p_tgt;

        /* Oracle: phase flip |tgt> */
        g_q_re[tgt] = -g_q_re[tgt];
        g_q_im[tgt] = -g_q_im[tgt];

        /* Diffusion: 2|s><s| - I over 16 states */
        for (i = 0; i < 16; i++) {
            mean_re += g_q_re[i];
            mean_im += g_q_im[i];
        }
        mean_re *= 0.0625f;
        mean_im *= 0.0625f;
        for (i = 0; i < 16; i++) {
            g_q_re[i] = (2.0f * mean_re) - g_q_re[i];
            g_q_im[i] = (2.0f * mean_im) - g_q_im[i];
        }

        p_tgt = (g_q_re[tgt] * g_q_re[tgt]) + (g_q_im[tgt] * g_q_im[tgt]);
        g_grover[k] = p_tgt;
        if (p_tgt > best_p) {
            best_p = p_tgt;
            best_k = k;
        }
    }

    for (i = 0; i < 16; i++) {
        g_grover[16 + i] = (g_q_re[i] * g_q_re[i]) + (g_q_im[i] * g_q_im[i]);
    }
    g_grover[12] = (float)best_k;
    g_grover[13] = best_p;
    return best_k;
}

#endif /* QUANTUM_AETHERIUM_KERNEL_C */
