#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#define CNT 120000

static void mergesort_i32(int32_t *a, int32_t *tmp, int n) {
    for (int width = 1; width < n; width *= 2) {
        for (int left = 0; left < n; left += 2 * width) {
            int mid = left + width;
            int right = left + 2 * width;
            if (mid > n) mid = n;
            if (right > n) right = n;
            int i = left, j = mid, k = left;
            while (i < mid && j < right) {
                if (a[i] <= a[j]) tmp[k++] = a[i++];
                else tmp[k++] = a[j++];
            }
            while (i < mid) tmp[k++] = a[i++];
            while (j < right) tmp[k++] = a[j++];
        }
        for (int t = 0; t < n; t++) a[t] = tmp[t];
    }
}

int main(void) {
    int32_t *a = (int32_t *)malloc((size_t)CNT * sizeof(int32_t));
    int32_t *tmp = (int32_t *)malloc((size_t)CNT * sizeof(int32_t));
    if (!a || !tmp) return 2;

    uint64_t digest = 0;
    for (int r = 0; r < 3; r++) {
        uint32_t rng = 0xCAFE0001U + (uint32_t)(r * 31337);
        for (int i = 0; i < CNT; i++) {
            rng = rng * 1664525U + 1013904223U;
            a[i] = (int32_t)(rng ^ (rng >> 13));
        }
        mergesort_i32(a, tmp, CNT);
        for (int i = 1; i < CNT; i++) {
            if (a[i - 1] > a[i]) return 3;
        }
        for (int i = 0; i < CNT; i += 89) {
            digest = digest * 1315423911ULL + (uint64_t)(uint32_t)a[i];
        }
    }
    printf("HOLDOUT_MERGESORT=%016llx\n", (unsigned long long)digest);
    free(a);
    free(tmp);
    return 0;
}
