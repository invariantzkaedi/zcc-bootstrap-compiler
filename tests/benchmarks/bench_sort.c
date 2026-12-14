#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#define CNT 150000

static void sift_down(int32_t *arr, int start, int end) {
    int root = start;
    while (root * 2 + 1 <= end) {
        int child = root * 2 + 1;
        int swap_idx = root;
        if (arr[swap_idx] < arr[child]) swap_idx = child;
        if (child + 1 <= end && arr[swap_idx] < arr[child + 1]) swap_idx = child + 1;
        if (swap_idx == root) return;
        int32_t tmp = arr[root];
        arr[root] = arr[swap_idx];
        arr[swap_idx] = tmp;
        root = swap_idx;
    }
}

static void heapsort_i32(int32_t *arr, int n) {
    int start = (n - 2) / 2;
    while (start >= 0) {
        sift_down(arr, start, n - 1);
        start--;
    }
    int end = n - 1;
    while (end > 0) {
        int32_t tmp = arr[end];
        arr[end] = arr[0];
        arr[0] = tmp;
        end--;
        sift_down(arr, 0, end);
    }
}

int main(void) {
    int32_t *arr = (int32_t *)malloc((size_t)CNT * sizeof(int32_t));
    if (!arr) return 2;
    uint64_t total_hash = 0;
    int r;
    for (r = 0; r < 4; r++) {
        uint32_t rng = 0x12345678u + (uint32_t)(r * 997);
        int i;
        for (i = 0; i < CNT; i++) {
            rng = rng * 1664525u + 1013904223u;
            arr[i] = (int32_t)(rng ^ (rng >> 11));
        }
        heapsort_i32(arr, CNT);
        for (i = 1; i < CNT; i++) {
            if (arr[i - 1] > arr[i]) {
                free(arr);
                return 3;
            }
        }
        for (i = 0; i < CNT; i += 97) {
            total_hash = total_hash * 1315423911ULL + (uint64_t)(uint32_t)arr[i];
        }
    }
    printf("BENCH_SORT=%016llx\n", (unsigned long long)total_hash);
    free(arr);
    return 0;
}
