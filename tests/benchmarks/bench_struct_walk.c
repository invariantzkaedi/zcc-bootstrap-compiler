#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#define NODES 131072

typedef struct {
    uint32_t next;
    uint32_t tag;
    int64_t val;
    int64_t weight;
} BNode;

int main(void) {
    BNode *nodes = (BNode *)malloc((size_t)NODES * sizeof(BNode));
    if (!nodes) return 2;
    int i;
    for (i = 0; i < NODES; i++) {
        nodes[i].next = (uint32_t)((i * 7919 + 1) % NODES);
        nodes[i].tag = (uint32_t)(i & 15);
        nodes[i].val = (int64_t)((i * 17) - 50000);
        nodes[i].weight = (int64_t)((i % 7) + 1);
    }

    int64_t acc = 0;
    int r;
    for (r = 0; r < 40; r++) {
        uint32_t idx = (uint32_t)((r * 131) % NODES);
        int steps;
        for (steps = 0; steps < NODES; steps++) {
            BNode *p = &nodes[idx];
            if (p->tag & 1u) {
                acc += p->val * p->weight;
            } else {
                acc -= p->val;
            }
            idx = p->next;
        }
    }
    printf("BENCH_STRUCT_WALK=%lld\n", (long long)acc);
    free(nodes);
    return 0;
}
