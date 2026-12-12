/* Representative C translation unit for nonvacuous G49/G61 ABI, layout, and stack observations */
struct ExoPackedBits {
    unsigned int tag : 5;
    unsigned int flags : 11;
    unsigned short count : 16;
    long long value;
};

struct ExoMixed {
    double x;
    int a;
    char c;
};

long long exo_sum_fields(struct ExoPackedBits p, struct ExoMixed m, double scale, int k) {
    int buf[8];
    buf[0] = (int)p.tag + m.a + k;
    return p.value + (long long)(m.x * scale) + buf[0];
}

int exo_leaf(int a, int b) {
    return a * 3 + b * 7;
}
