#include <stdio.h>
#include <stdint.h>

static uint32_t f32_bits(float v) {
    union { float f; uint32_t u; } x;
    x.f = v;
    return x.u;
}

#define N 48
#define STEPS 250

static float u_a[N * N];
static float u_b[N * N];

int main(void) {
    int i, j, s, it;
    for (i = 0; i < N; i++) {
        for (j = 0; j < N; j++) {
            float dx = (float)(i - N / 2) * 0.1f;
            float dy = (float)(j - N / 2) * 0.1f;
            float r2 = dx * dx + dy * dy;
            u_a[i * N + j] = 1.0f / (1.0f + r2);
            u_b[i * N + j] = u_a[i * N + j];
        }
    }

    const float c0 = 0.72f;
    const float c1 = 0.07f;

    for (s = 0; s < STEPS; s++) {
        float *src = (s & 1) ? u_b : u_a;
        float *dst = (s & 1) ? u_a : u_b;
        for (i = 1; i < N - 1; i++) {
            int row = i * N;
            for (j = 1; j < N - 1; j++) {
                int idx = row + j;
                float center = src[idx];
                float lap = src[idx - 1] + src[idx + 1] + src[idx - N] + src[idx + N];
                dst[idx] = c0 * center + c1 * lap;
            }
        }
    }

    float *fin = (STEPS & 1) ? u_b : u_a;
    float sum = 0.0f;
    for (it = 0; it < N * N; it++) {
        sum += fin[it];
    }

    printf("STENCIL_SUM %08x %.9g\n", f32_bits(sum), (double)sum);
    for (i = 0; i < 16; i++) {
        int idx = (i * 137 + 19) % (N * N);
        printf("SLICE %d %08x %.9g\n", i, f32_bits(fin[idx]), (double)fin[idx]);
    }
    return 0;
}
