/* Freestanding WASM32 quickstart kernel compilable with:
 *   ./zcc --target=wasm32 -O2 examples/quickstart/vec_dot_wasm.c -o /tmp/vec_dot_wasm.wasm
 */

int dot_i32(int n) {
    int acc = 0;
    int i;
    if (n < 0) {
        return -1;
    }
    for (i = 1; i <= n; i++) {
        acc += i * (i + 1);
    }
    return acc;
}

int fma_sum(int n) {
    int acc = 0;
    int i;
    if (n < 0) {
        return -1;
    }
    for (i = 1; i <= n; i++) {
        acc += (i * 3) + 7;
    }
    return acc;
}
