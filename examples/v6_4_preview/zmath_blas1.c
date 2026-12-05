/* ZKAEDI v6.4.0 Preview: ZMath BLAS-1 Freestanding WASM32 Kernel
 * Compiles with:
 *   ./zcc --target=wasm32 -O2 examples/v6_4_preview/zmath_blas1.c -o /tmp/zmath_blas1.wasm
 */

static double x_buf[256];
static double y_buf[256];

double *zmath_buf_x(void) {
    return x_buf;
}

double *zmath_buf_y(void) {
    return y_buf;
}

int zmath_axpy_f64(int n, double alpha) {
    int i;
    if (n <= 0 || n > 256) {
        return -1;
    }
    for (i = 0; i < n; i++) {
        y_buf[i] = alpha * x_buf[i] + y_buf[i];
    }
    return n;
}

double zmath_dot_f64(int n) {
    double acc = 0.0;
    int i;
    if (n <= 0 || n > 256) {
        return 0.0;
    }
    for (i = 0; i < n; i++) {
        acc += x_buf[i] * y_buf[i];
    }
    return acc;
}

double zmath_l2_sq_f64(int n) {
    double acc = 0.0;
    int i;
    if (n <= 0 || n > 256) {
        return 0.0;
    }
    for (i = 0; i < n; i++) {
        acc += x_buf[i] * x_buf[i];
    }
    return acc;
}
