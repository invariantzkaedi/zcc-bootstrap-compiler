#include <stdio.h>

int main(void) {
    int sum = 0;
    double acc = 0.0;
    int i;
    for (i = 1; i <= 10; i++) {
        sum += i;
    }
    for (i = 1; i <= 4; i++) {
        acc += (double)i * (double)i;
    }
    printf("ZCC_HELLO_OK sum=%d fma=%.2f\n", sum, acc);
    return 0;
}
