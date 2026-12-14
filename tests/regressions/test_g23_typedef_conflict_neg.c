struct G23StructA {
    int a;
};
struct G23StructB {
    int a;
    long b;
};

typedef struct G23StructA G23ConflictType;
typedef struct G23StructB G23ConflictType;

int main(void) {
    return 0;
}
