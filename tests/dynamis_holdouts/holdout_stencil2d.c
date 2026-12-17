#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#define W 160
#define H 160

int main(void) {
    uint64_t *cur = (uint64_t *)malloc((size_t)W * H * sizeof(uint64_t));
    uint64_t *nxt = (uint64_t *)malloc((size_t)W * H * sizeof(uint64_t));
    if (!cur || !nxt) return 2;

    for (int i = 0; i < W * H; i++) {
        cur[i] = (uint64_t)((i * 2654435761U + 13U) & 0xFFFFU);
        nxt[i] = cur[i];
    }

    for (int it = 0; it < 120; it++) {
        for (int r = 1; r < H - 1; r++) {
            for (int c = 1; c < W - 1; c++) {
                uint64_t v = cur[r * W + c] * 4ULL
                           + cur[(r - 1) * W + c]
                           + cur[(r + 1) * W + c]
                           + cur[r * W + c - 1]
                           + cur[r * W + c + 1];
                nxt[r * W + c] = (v >> 3) ^ ((uint64_t)it & 0xFFULL);
            }
        }
        uint64_t *tmp = cur;
        cur = nxt;
        nxt = tmp;
    }

    uint64_t h = 14695981039346656037ULL;
    for (int i = 0; i < W * H; i++) {
        h ^= cur[i];
        h *= 1099511628211ULL;
    }
    printf("HOLDOUT_STENCIL2D=%016llx\n", (unsigned long long)h);
    free(cur);
    free(nxt);
    return 0;
}
