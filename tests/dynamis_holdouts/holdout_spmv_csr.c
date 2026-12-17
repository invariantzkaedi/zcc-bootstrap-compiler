#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#define ROWS 4096
#define K_DEG 10

int main(void) {
    int nnz = ROWS * K_DEG;
    int32_t *row_ptr = (int32_t *)malloc((size_t)(ROWS + 1) * sizeof(int32_t));
    int32_t *col_idx = (int32_t *)malloc((size_t)nnz * sizeof(int32_t));
    uint64_t *vals = (uint64_t *)malloc((size_t)nnz * sizeof(uint64_t));
    uint64_t *x = (uint64_t *)malloc((size_t)ROWS * sizeof(uint64_t));
    uint64_t *y = (uint64_t *)malloc((size_t)ROWS * sizeof(uint64_t));
    if (!row_ptr || !col_idx || !vals || !x || !y) return 2;

    for (int r = 0; r < ROWS; r++) {
        row_ptr[r] = r * K_DEG;
        x[r] = (uint64_t)((r * 2654435761U + 19U) & 0xFFFFU);
        y[r] = 0;
        for (int k = 0; k < K_DEG; k++) {
            int p = r * K_DEG + k;
            col_idx[p] = (r + k * 41) & (ROWS - 1);
            vals[p] = (uint64_t)(((p * 1103515245U + 12345U) >> 16) & 0xFFU) + 1ULL;
        }
    }
    row_ptr[ROWS] = nnz;

    for (int it = 0; it < 200; it++) {
        for (int r = 0; r < ROWS; r++) {
            uint64_t sum = (uint64_t)it;
            int start = row_ptr[r];
            int end = row_ptr[r + 1];
            for (int p = start; p < end; p++) {
                sum += vals[p] * x[col_idx[p]];
            }
            y[r] = sum;
        }
        for (int r = 0; r < ROWS; r++) x[r] = (y[r] & 0xFFFFFFULL) ^ (uint64_t)r;
    }

    uint64_t h = 14695981039346656037ULL;
    for (int r = 0; r < ROWS; r++) {
        h ^= y[r];
        h *= 1099511628211ULL;
    }
    printf("HOLDOUT_SPMV=%016llx\n", (unsigned long long)h);
    free(row_ptr); free(col_idx); free(vals); free(x); free(y);
    return 0;
}
