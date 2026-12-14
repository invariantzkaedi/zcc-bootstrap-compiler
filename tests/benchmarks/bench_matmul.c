#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#define N 160

int main(void) {
    int i, j, k, r;
    uint64_t *A = (uint64_t *)malloc((size_t)N * N * sizeof(uint64_t));
    uint64_t *B = (uint64_t *)malloc((size_t)N * N * sizeof(uint64_t));
    uint64_t *C = (uint64_t *)malloc((size_t)N * N * sizeof(uint64_t));
    if (!A || !B || !C) return 2;

    for (i = 0; i < N * N; i++) {
        A[i] = (uint64_t)((i * 2654435761U + 17U) & 0xFFFFU);
        B[i] = (uint64_t)((i * 2246822519U + 31U) & 0xFFFFU);
        C[i] = 0ULL;
    }

    for (r = 0; r < 4; r++) {
        for (i = 0; i < N; i++) {
            for (k = 0; k < N; k++) {
                uint64_t aik = A[i * N + k] + (uint64_t)r;
                for (j = 0; j < N; j++) {
                    C[i * N + j] += aik * B[k * N + j];
                }
            }
        }
    }

    uint64_t h = 14695981039346656037ULL;
    for (i = 0; i < N * N; i++) {
        h ^= C[i];
        h *= 1099511628211ULL;
    }
    printf("BENCH_MATMUL=%016llx\n", (unsigned long long)h);
    free(A);
    free(B);
    free(C);
    return 0;
}
