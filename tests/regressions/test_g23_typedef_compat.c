#include <stdio.h>

typedef struct _FILE FILE;
typedef struct _ALT_OPAQUE_FILE FILE;

struct G23Box {
    int a;
    long b;
};
typedef struct G23Box G23BoxAlias;
typedef struct G23Box G23BoxAlias;

int main(void) {
    FILE *p = 0;
    G23BoxAlias box;
    box.a = 42;
    box.b = 100L;
    printf("G23_TYPEDEF_COMPAT=%d,%ld,%d\n", box.a, box.b, p == 0);
    return 0;
}
