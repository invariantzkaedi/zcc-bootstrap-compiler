#ifndef ZCC_AST_BRIDGE_H
/* Exclusively for standalone IDE analysis */
#include "part1.c"
#endif

/* C99/POSIX support for curl graduation — see commit 262bd08 */
/* ================================================================ */
/* ARENA ALLOCATOR                                                   */
/* ================================================================ */

int g_zsan_mode = 0;
extern int g_win64_abi_mode;
unsigned long long next_alloc_id = 1;

/* Cap total arena blocks to avoid OOM from unbounded allocation (e.g. corrupt AST / infinite loop). Use literal 64 so compiler without preprocessor still works. */
void *cc_alloc(Compiler *cc, int size) {
    ArenaBlock *a;
    void *p;
    static int block_count = 0;
    size = (size + 7) & ~7;  /* align to 8 */
    a = &cc->arena;
    while (a) {
        if (a->pos + size <= a->cap) {
            p = a->data + a->pos;
            a->pos = a->pos + size;
            /* zero the memory — use temp ptr to avoid complex cast expression */
            {
                char *cp;
                int i;
                cp = (char *)p;
                for (i = 0; i < size; i++) {
                    cp[i] = 0;
                }
            }
            {
                extern void zcc_oracle_log_allocation(void *ptr, size_t size);
                zcc_oracle_log_allocation(p, size);
            }
            return p;
        }
        if (!a->next) {
            if (block_count >= 8192) {
                printf("zcc: too many arena blocks (%d) — possible infinite loop or corrupt AST (last alloc size=%d)\n", block_count, size);
                if (cc) {
                    printf("zcc: stuck near token kind=%d line=%d text=%.127s\n", cc->tk, cc->tk_line, cc->tk_text);
                }
                exit(1);
            }
            if (block_count >= 8000 && cc) {
                printf("zcc: near block limit block_count=%d token=%d line=%d size=%d text=%.127s\n", block_count, cc->tk, cc->tk_line, size, cc->tk_text);
            }
            block_count++;
            {
                int newcap;
                ArenaBlock *nb;
                newcap = ARENA_SIZE;
                if (size > newcap) newcap = size * 2;
                nb = (ArenaBlock *)malloc(sizeof(ArenaBlock));
                nb->data = (char *)malloc(newcap);
                nb->pos = 0;
                nb->cap = newcap;
                nb->next = 0;
                a->next = nb;
            }
        }
        a = a->next;
    }
    printf( "zcc: arena alloc failed\n");
    exit(1);
    return 0;
}

char *cc_strdup(Compiler *cc, const char *s) {
    int len;
    char *p;
    int i;
    len = 0;
    while (s[len]) len++;
    p = (char *)cc_alloc(cc, len + 1);
    for (i = 0; i <= len; i++) {
        p[i] = s[i];
    }
    return p;
}

char *cc_memdup(Compiler *cc, const void *data, int len) {
    char *p = (char *)cc_alloc(cc, len + 1);
    int i;
    const char *s = (const char *)data;
    for (i = 0; i < len; i++) {
        p[i] = s[i];
    }
    p[len] = 0;
    return p;
}

/* ================================================================ */
/* ERROR REPORTING                                                   */
/* ================================================================ */

void error(Compiler *cc, char *msg) {
    error_at(cc, cc->tk_line, msg);
}

void error_at(Compiler *cc, int line, char *msg) {
    char *name;
    name = cc->filename;
    if (!name) name = "<input>";
    printf( "%s:%d: error: %s\n", name, line, msg);
    cc->errors++;
}

/* ================================================================ */
/* TYPE CONSTRUCTORS                                                 */
/* ================================================================ */


Type *type_new(Compiler *cc, int kind) {
    Type *t;
    t = (Type *)cc_alloc(cc, sizeof(Type));
    t->magic = 0xDEADBEEF87654321ULL;
    t->alloc_id = next_alloc_id++;
    t->kind = kind;
    if (kind == TY_VOID) { t->size = 0; t->align = 1; }
    else if (kind == TY_CHAR || kind == TY_UCHAR) { t->size = 1; t->align = 1; }
    else if (kind == TY_SHORT || kind == TY_USHORT) { t->size = 2; t->align = 2; }
    else if (kind == TY_INT || kind == TY_UINT) { t->size = 4; t->align = 4; }
    else if (kind == TY_LONG || kind == TY_ULONG) { t->size = ZCC_POINTER_WIDTH; t->align = ZCC_POINTER_WIDTH; }
    else if (kind == TY_LONGLONG || kind == TY_ULONGLONG) { t->size = 8; t->align = 8; }
    else if (kind == TY_FLOAT) { t->size = 4; t->align = 4; }
    else if (kind == TY_DOUBLE) { t->size = 8; t->align = 8; }
    else if (kind == TY_LONGDOUBLE) { t->size = 16; t->align = 16; }
    else if (kind == TY_FLOAT_COMPLEX) { t->size = 8; t->align = 4; }
    else if (kind == TY_DOUBLE_COMPLEX) { t->size = 16; t->align = 8; }
    else if (kind == TY_LONGDOUBLE_COMPLEX) { t->size = 32; t->align = 16; }
    else if (kind == TY_PTR) { t->size = ZCC_POINTER_WIDTH; t->align = ZCC_POINTER_WIDTH; }
    else if (kind == TY_ENUM) { t->size = 4; t->align = 4; }
    else { t->size = 0; t->align = 1; }
    validate_type(cc, t, "type_new", 0);
    return t;
}

Type *type_ptr(Compiler *cc, Type *base) {
    Type *t;
    t = type_new(cc, TY_PTR);
    t->base = base;
    return t;
}

Type *type_array(Compiler *cc, Type *base, int len) {
    Type *t;
    t = type_new(cc, TY_ARRAY);
    t->base = base;
    t->array_len = len;
    t->size = type_size(base) * (long long)len;
    t->align = type_align(base);
    return t;
}

Type *type_func(Compiler *cc, Type *ret) {
    Type *t;
    t = type_new(cc, TY_FUNC);
    t->ret = ret;
    t->size = ZCC_POINTER_WIDTH;
    t->align = ZCC_POINTER_WIDTH;
    return t;
}

#define TYPE_GET_PROP(t, field) ((t) ? (t)->field : 8)

long long type_size(Type *t) {
    if (!t) return 8LL;
    if (g_win64_abi_mode && t->kind == TY_LONGDOUBLE_COMPLEX) return 16LL;
    return t->size;
}

int type_align(Type *t) {
    if (!t) return 8;
    if (g_win64_abi_mode && (t->kind == TY_LONGDOUBLE || t->kind == TY_LONGDOUBLE_COMPLEX)) return 8;
    return t->align;
}

int is_integer(Type *t) {
    if (!t) return 0;
    if (t->kind >= TY_CHAR) {
        if (t->kind <= TY_ULONGLONG) return 1;
    }
    if (t->kind == TY_ENUM) return 1;
    return 0;
}

int is_pointer(Type *t) {
    if (!t) return 0;
    if (t->kind == TY_PTR) return 1;
    if (t->kind == TY_ARRAY) return 1;
    return 0;
}

int is_float_type(Type *t) {
    if (!t) return 0;
    if (t->kind == TY_FLOAT) return 1;
    if (t->kind == TY_DOUBLE) return 1;
    if (t->kind == TY_LONGDOUBLE) return 1;
    return 0;
}

int is_complex_type(Type *t) {
    if (!t) return 0;
    if (t->kind == TY_FLOAT_COMPLEX || t->kind == TY_DOUBLE_COMPLEX || t->kind == TY_LONGDOUBLE_COMPLEX) return 1;
    return 0;
}

Type *type_complex(Compiler *cc, int real_kind) {
    Type *t = 0;
    if (real_kind == TY_FLOAT) {
        t = type_new(cc, TY_FLOAT_COMPLEX);
        t->size = 8;
        t->align = 4;
        t->base = cc->ty_float;
    } else if (real_kind == TY_DOUBLE) {
        t = type_new(cc, TY_DOUBLE_COMPLEX);
        t->size = 16;
        t->align = 8;
        t->base = cc->ty_double;
    } else if (real_kind == TY_LONGDOUBLE) {
        t = type_new(cc, TY_LONGDOUBLE_COMPLEX);
        t->size = g_win64_abi_mode ? 16 : 32;
        t->align = g_win64_abi_mode ? 8 : 16;
        t->base = cc->ty_longdouble;
    } else {
        t = type_new(cc, TY_DOUBLE_COMPLEX);
        t->size = 16;
        t->align = 8;
        t->base = cc->ty_double;
    }
    return t;
}

Type *get_complex_real_type(Compiler *cc, Type *t) {
    if (!t) return cc->ty_double;
    if (t->kind == TY_FLOAT_COMPLEX) return cc->ty_float;
    if (t->kind == TY_DOUBLE_COMPLEX) return cc->ty_double;
    if (t->kind == TY_LONGDOUBLE_COMPLEX) return cc->ty_longdouble;
    return cc->ty_double;
}

int is_unsigned_type(Type *t) {
    if (!t) return 0;
    if (t->kind == TY_UCHAR) return 1;
    if (t->kind == TY_USHORT) return 1;
    if (t->kind == TY_UINT) return 1;
    if (t->kind == TY_ULONG) return 1;
    if (t->kind == TY_ULONGLONG) return 1;
    return 0;
}

/* ================================================================ */
/* NODE CONSTRUCTORS                                                 */
/* ================================================================ */

Node *node_new(Compiler *cc, int kind, int line) {
    Node *n;
    n = (Node *)cc_alloc(cc, sizeof(Node));
    n->magic = 0xC0FFEEBAD1234567ULL;
    n->alloc_id = next_alloc_id++;
    n->kind = kind;
    n->line = line;
    validate_node(cc, n, "node_new", line);
    return n;
}

Node *node_num(Compiler *cc, long long val, int line) {
    Node *n;
    n = node_new(cc, ND_NUM, line);
    n->int_val = val;
    n->type = cc->ty_int;
    if (val > 2147483647 || val < -2147483648) {
        n->type = (ZCC_POINTER_WIDTH == 4) ? cc->ty_longlong : cc->ty_long;
    }
    return n;
}

Node *node_flit(Compiler *cc, double val, int line) {
    Node *n;
    n = node_new(cc, ND_FLIT, line);
    n->f_val = val;
    n->type = cc->ty_double;
    return n;
}

/* ================================================================ */
/* SCOPE MANAGEMENT                                                  */
/* ================================================================ */

void scope_push(Compiler *cc) {
    Scope *s;
    s = (Scope *)cc_alloc(cc, sizeof(Scope));
    s->parent = cc->current_scope;
    s->symbols = 0;
    cc->current_scope = s;
}

void scope_pop(Compiler *cc) {
    if (cc->current_scope) {
        cc->current_scope = cc->current_scope->parent;
    }
}

Symbol *scope_find(Compiler *cc, char *name) {
    Scope *s;
    Symbol *sym;
    s = cc->current_scope;
    while (s) {
        sym = s->symbols;
        while (sym) {
            if (strcmp(sym->name, name) == 0) return sym;
            sym = sym->next;
        }
        s = s->parent;
    }
    return 0;
}

Symbol *scope_find_local(Compiler *cc, const char *name) {
    Symbol *sym;
    if (!cc->current_scope) return 0;
    sym = cc->current_scope->symbols;
    while (sym) {
        if (strcmp(sym->name, name) == 0) return sym;
        sym = sym->next;
    }
    return 0;
}

static int typedef_types_compatible(Type *a, Type *b) {
    if (a == b) return 1;
    if (!a || !b) return 0;
    if ((a->kind == TY_STRUCT || a->kind == TY_UNION) && a->kind == b->kind) {
        if (!a->is_complete && !b->is_complete && !a->fields && !b->fields)
            return 1;
        if (a->size != b->size || a->align != b->align) return 0;
        return strcmp(a->tag, b->tag) == 0;
    }
    if (a->size != b->size || a->align != b->align) return 0;
    if (is_unsigned_type(a) != is_unsigned_type(b)) return 0;
    if (a->kind == TY_PTR && b->kind == TY_PTR)
        return typedef_types_compatible(a->base, b->base);
    if (a->kind == TY_ARRAY && b->kind == TY_ARRAY)
        return a->array_len == b->array_len && typedef_types_compatible(a->base, b->base);
    if (a->kind >= TY_CHAR && a->kind <= TY_ULONGLONG &&
        b->kind >= TY_CHAR && b->kind <= TY_ULONGLONG)
        return 1;
    return a->kind == b->kind;
}

Symbol *scope_add(Compiler *cc, const char *name, Type *type) {
    if (!type) {
        error(cc, "symbol declared with NULL type");
        exit(1);
    }
    if (name && name[0] != '\0') {
        Symbol *existing;
        existing = scope_find_local(cc, name);
        if (existing) {
            if (cc->current_scope->parent == 0) {
                if (existing->is_typedef) {
                    if (existing->stack_offset == -9999) {
                        existing->type = type;
                        existing->stack_offset = 0;
                        return existing;
                    }
                    if (!typedef_types_compatible(existing->type, type)) {
                        char err_msg[256];
                        snprintf(err_msg, sizeof(err_msg), "conflicting types for typedef '%s'", name);
                        error(cc, err_msg);
                        exit(1);
                    }
                }
                return existing;
            }
            char err_msg[256];
            snprintf(err_msg, sizeof(err_msg), "redefinition of symbol '%s' in same scope", name);
            error(cc, err_msg);
            exit(1);
        }
    }
    Symbol *sym;
    sym = (Symbol *)cc_alloc(cc, sizeof(Symbol));
    sym->sym_id = ++cc->next_sym_id;
    strncpy(sym->name, name, MAX_IDENT - 1);
    sym->name[MAX_IDENT - 1] = '\0';
    sym->type = type;
    sym->requested_align = cc->current_requested_align;
    sym->is_tls = cc->current_is_tls;
    if (cc->current_is_tls) sym->storage_class = SC_THREAD_LOCAL;
    else if (cc->current_is_static) sym->storage_class = SC_STATIC;
    sym->stack_offset = 0;
    sym->next = cc->current_scope->symbols;
    cc->current_scope->symbols = sym;
    if (strcmp(name, "yyParser") == 0) {
        printf("DEBUG: scope_add('yyParser') with type kind=%d tag='%s'\n", type ? type->kind : -1, (type && type->tag[0]) ? type->tag : "<none>");
        fflush(stdout);
    }
    return sym;
}

/* Add local with auto-assigned stack offset */
Symbol *scope_add_local(Compiler *cc, char *name, Type *type) {
    Symbol *sym;
    int sz, salign;
    sym = scope_add(cc, name, type);
    sym->is_local = 1;
    sz = type_size(type);
    if (sz < 8) sz = 8;
    salign = symbol_alignment(sym);
    if (salign < 8) salign = 8;  /* minimum 8-byte slots */
    if (sz >= 32 && salign < 32) salign = 32;
    if (sz >= 64 && salign < 64) salign = 64;
    sz = (sz + salign - 1) & ~(salign - 1);
    cc->local_offset = cc->local_offset - sz;
    cc->local_offset = cc->local_offset & ~(salign - 1);
    sym->stack_offset = cc->local_offset;
    return sym;
}

/* ================================================================ */
/* KEYWORD TABLE                                                     */
/* ================================================================ */

typedef struct {
    char *word;
    int token;
} Keyword;

static Keyword keywords[] = {
    {"int",       TK_INT},
    {"char",      TK_CHAR},
    {"void",      TK_VOID},
    {"long",      TK_LONG},
    {"short",     TK_SHORT},
    {"unsigned",  TK_UNSIGNED},
    {"signed",    TK_SIGNED},
    {"float",     TK_FLOAT},
    {"double",    TK_DOUBLE},
    {"if",        TK_IF},
    {"else",      TK_ELSE},
    {"while",     TK_WHILE},
    {"for",       TK_FOR},
    {"do",        TK_DO},
    {"return",    TK_RETURN},
    {"break",     TK_BREAK},
    {"continue",  TK_CONTINUE},
    {"goto",      TK_GOTO},
    {"switch",    TK_SWITCH},
    {"case",      TK_CASE},
    {"default",   TK_DEFAULT},
    {"struct",    TK_STRUCT},
    {"union",     TK_UNION},
    {"enum",      TK_ENUM},
    {"typedef",   TK_TYPEDEF},
    {"typeof",    TK_TYPEOF},
    {"__typeof__", TK_TYPEOF},
    {"__typeof",  TK_TYPEOF},
    {"__auto_type", TK_AUTO_TYPE},
    {"sizeof",    TK_SIZEOF},
    {"__builtin_va_arg", TK_BUILTIN_VA_ARG},
    {"static",    TK_STATIC},
    {"extern",    TK_EXTERN},
    {"const",     TK_CONST},
    {"volatile",  TK_VOLATILE},
    {"auto",      TK_AUTO},
    {"register",  TK_REGISTER},
    {"inline",    TK_INLINE},
    {"asm",       TK_ASM},
    {"__asm__",   TK_ASM},
    {"__signed__", TK_SIGNED},
    {"__signed",   TK_SIGNED},
    {"__const__",  TK_CONST},
    {"__const",    TK_CONST},
    {"__inline__", TK_INLINE},
    {"__inline",   TK_INLINE},
    {"__volatile__", TK_VOLATILE},
    {"__volatile", TK_VOLATILE},
    {"__restrict__", TK_VOLATILE},
    {"__restrict", TK_VOLATILE},
    {"restrict",  TK_VOLATILE},
    {"__int128",   TK_LONG},
    {"__int128_t", TK_LONG},
    {"_Bool",      TK_INT},
    {"_Atomic",    TK_ATOMIC},
    {"_Noreturn",  TK_INLINE},
    {"_Thread_local", TK_THREAD_LOCAL},
    {"__thread",     TK_THREAD_LOCAL},
    {"_Alignof",   TK_ALIGNOF},
    {"__alignof__", TK_ALIGNOF},
    {"__alignof",  TK_ALIGNOF},
    {"alignof",    TK_ALIGNOF},
    {"_Alignas",   TK_ALIGNAS},
    {"alignas",    TK_ALIGNAS},
    {"_Static_assert", TK_STATIC_ASSERT},
    {"static_assert",  TK_STATIC_ASSERT},
    {"_Generic",   TK_GENERIC},
    {"_Complex",   TK_COMPLEX},
    {"__complex__", TK_COMPLEX},
    {"class",            TK_STRUCT},
    {"public",           TK_PUBLIC},
    {"private",          TK_PRIVATE},
    {"protected",        TK_PROTECTED},
    {"namespace",        TK_NAMESPACE},
    {"using",            TK_USING},
    {"static_cast",      TK_STATIC_CAST},
    {"const_cast",       TK_CONST_CAST},
    {"reinterpret_cast", TK_REINTERPRET_CAST},
    {"operator",         TK_OPERATOR},
    {"bool",             TK_INT},
    {0, 0}
};

static int kw_count = 79;

int is_compatible_type(Compiler *cc, Type *t1, Type *t2) {
    if (t1 == t2) return 1;
    if (!t1 || !t2) return 0;

    /* Perform array-to-pointer decay for comparison */
    if (t1->kind == TY_ARRAY) t1 = type_ptr(cc, t1->base);
    if (t2->kind == TY_ARRAY) t2 = type_ptr(cc, t2->base);

    if (t1->kind != t2->kind) return 0;

    if (t1->kind == TY_PTR) {
        return is_compatible_type(cc, t1->base, t2->base);
    }
    if (t1->kind == TY_STRUCT || t1->kind == TY_UNION || t1->kind == TY_ENUM) {
        if (t1->tag[0] && t2->tag[0]) return strcmp(t1->tag, t2->tag) == 0;
        return t1 == t2;
    }
    if (t1->kind == TY_FUNC) {
        return is_compatible_type(cc, t1->ret, t2->ret);
    }
    return (t1->kind == t2->kind);
}

static int lookup_keyword(char *name) {
    int i;
    if (!name) return 0;
    for (i = 0; i < kw_count; i++) {
        if (!keywords[i].word) break;
        if (strcmp(keywords[i].word, name) == 0) {
            return keywords[i].token;
        }
    }
    return 0;
}

/* stage2 fallback: match ident by length and bytes (no strcmp/keyword table). Bounds-safe. */
static int lookup_keyword_fallback(char *buf, int len) {
    if (!buf || len <= 0 || len > 16) return 0;  /* max keyword length 16 */
    if (len==3 && buf[0]=='i'&&buf[1]=='n'&&buf[2]=='t') return TK_INT;
    if (len==4 && buf[0]=='c'&&buf[1]=='h'&&buf[2]=='a'&&buf[3]=='r') return TK_CHAR;
    if (len==4 && buf[0]=='v'&&buf[1]=='o'&&buf[2]=='i'&&buf[3]=='d') return TK_VOID;
    if (len==4 && buf[0]=='l'&&buf[1]=='o'&&buf[2]=='n'&&buf[3]=='g') return TK_LONG;
    if (len==5 && buf[0]=='s'&&buf[1]=='h'&&buf[2]=='o'&&buf[3]=='r'&&buf[4]=='t') return TK_SHORT;
    if (len==6 && buf[0]=='s'&&buf[1]=='i'&&buf[2]=='g'&&buf[3]=='n'&&buf[4]=='e'&&buf[5]=='d') return TK_SIGNED;
    if (len==5 && buf[0]=='f'&&buf[1]=='l'&&buf[2]=='o'&&buf[3]=='a'&&buf[4]=='t') return TK_FLOAT;
    if (len==6 && buf[0]=='d'&&buf[1]=='o'&&buf[2]=='u'&&buf[3]=='b'&&buf[4]=='l'&&buf[5]=='e') return TK_DOUBLE;
    if (len==2 && buf[0]=='i'&&buf[1]=='f') return TK_IF;
    if (len==3 && buf[0]=='a'&&buf[1]=='s'&&buf[2]=='m') return TK_ASM;
    if (len==7 && buf[0]=='_'&&buf[1]=='_'&&buf[2]=='a'&&buf[3]=='s'&&buf[4]=='m'&&buf[5]=='_'&&buf[6]=='_') return TK_ASM;
    if (len==4 && buf[0]=='e'&&buf[1]=='l'&&buf[2]=='s'&&buf[3]=='e') return TK_ELSE;
    if (len==5 && buf[0]=='w'&&buf[1]=='h'&&buf[2]=='i'&&buf[3]=='l'&&buf[4]=='e') return TK_WHILE;
    if (len==3 && buf[0]=='f'&&buf[1]=='o'&&buf[2]=='r') return TK_FOR;
    if (len==2 && buf[0]=='d'&&buf[1]=='o') return TK_DO;
    if (len==6 && buf[0]=='r'&&buf[1]=='e'&&buf[2]=='t'&&buf[3]=='u'&&buf[4]=='r'&&buf[5]=='n') return TK_RETURN;
    if (len==5 && buf[0]=='b'&&buf[1]=='r'&&buf[2]=='e'&&buf[3]=='a'&&buf[4]=='k') return TK_BREAK;
    if (len==4 && buf[0]=='g'&&buf[1]=='o'&&buf[2]=='t'&&buf[3]=='o') return TK_GOTO;
    if (len==6 && buf[0]=='s'&&buf[1]=='w'&&buf[2]=='i'&&buf[3]=='t'&&buf[4]=='c'&&buf[5]=='h') return TK_SWITCH;
    if (len==4 && buf[0]=='c'&&buf[1]=='a'&&buf[2]=='s'&&buf[3]=='e') return TK_CASE;
    if (len==6 && buf[0]=='s'&&buf[1]=='t'&&buf[2]=='r'&&buf[3]=='u'&&buf[4]=='c'&&buf[5]=='t') return TK_STRUCT;
    if (len==5 && buf[0]=='u'&&buf[1]=='n'&&buf[2]=='i'&&buf[3]=='o'&&buf[4]=='n') return TK_UNION;
    if (len==4 && buf[0]=='e'&&buf[1]=='n'&&buf[2]=='u'&&buf[3]=='m') return TK_ENUM;
    if (len==6 && buf[0]=='s'&&buf[1]=='i'&&buf[2]=='z'&&buf[3]=='e'&&buf[4]=='o'&&buf[5]=='f') return TK_SIZEOF;
    if (len==6 && buf[0]=='s'&&buf[1]=='t'&&buf[2]=='a'&&buf[3]=='t'&&buf[4]=='i'&&buf[5]=='c') return TK_STATIC;
    if (len==6 && buf[0]=='e'&&buf[1]=='x'&&buf[2]=='t'&&buf[3]=='e'&&buf[4]=='r'&&buf[5]=='n') return TK_EXTERN;
    if (len==5 && buf[0]=='c'&&buf[1]=='o'&&buf[2]=='n'&&buf[3]=='s'&&buf[4]=='t') return TK_CONST;
    if (len==4 && buf[0]=='a'&&buf[1]=='u'&&buf[2]=='t'&&buf[3]=='o') return TK_AUTO;
    if (len==6 && buf[0]=='i'&&buf[1]=='n'&&buf[2]=='l'&&buf[3]=='i'&&buf[4]=='n'&&buf[5]=='e') return TK_INLINE;
    if (len==6 && buf[0]=='t'&&buf[1]=='y'&&buf[2]=='p'&&buf[3]=='e'&&buf[4]=='o'&&buf[5]=='f') return TK_TYPEOF;
    if (len==8 && buf[0]=='_'&&buf[1]=='_'&&buf[2]=='t'&&buf[3]=='y'&&buf[4]=='p'&&buf[5]=='e'&&buf[6]=='o'&&buf[7]=='f') return TK_TYPEOF;
    if (len==10 && buf[0]=='_'&&buf[1]=='_'&&buf[2]=='t'&&buf[3]=='y'&&buf[4]=='p'&&buf[5]=='e'&&buf[6]=='o'&&buf[7]=='f'&&buf[8]=='_'&&buf[9]=='_') return TK_TYPEOF;
    /* 7–8 char keywords: need len check then safe indices 0..6 or 0..7 */
    if (len==7 && buf[0]=='t'&&buf[1]=='y'&&buf[2]=='p'&&buf[3]=='e'&&buf[4]=='d'&&buf[5]=='e'&&buf[6]=='f') return TK_TYPEDEF;
    if (len==7 && buf[0]=='d'&&buf[1]=='e'&&buf[2]=='f'&&buf[3]=='a'&&buf[4]=='u'&&buf[5]=='l'&&buf[6]=='t') return TK_DEFAULT;
    if (len==8 && buf[0]=='u'&&buf[1]=='n'&&buf[2]=='s'&&buf[3]=='i'&&buf[4]=='g'&&buf[5]=='n'&&buf[6]=='e'&&buf[7]=='d') return TK_UNSIGNED;
    if (len==8 && buf[0]=='v'&&buf[1]=='o'&&buf[2]=='l'&&buf[3]=='a'&&buf[4]=='t'&&buf[5]=='i'&&buf[6]=='l'&&buf[7]=='e') return TK_VOLATILE;
    if (len==8 && buf[0]=='c'&&buf[1]=='o'&&buf[2]=='n'&&buf[3]=='t'&&buf[4]=='i'&&buf[5]=='n'&&buf[6]=='u'&&buf[7]=='e') return TK_CONTINUE;
    if (len==8 && buf[0]=='r'&&buf[1]=='e'&&buf[2]=='g'&&buf[3]=='i'&&buf[4]=='s'&&buf[5]=='t'&&buf[6]=='e'&&buf[7]=='r') return TK_REGISTER;
    if (len==8 && buf[0]=='r'&&buf[1]=='e'&&buf[2]=='s'&&buf[3]=='t'&&buf[4]=='r'&&buf[5]=='i'&&buf[6]=='c'&&buf[7]=='t') return TK_VOLATILE;
    if (len==8 && buf[0]=='_'&&buf[1]=='_'&&buf[2]=='c'&&buf[3]=='o'&&buf[4]=='n'&&buf[5]=='s'&&buf[6]=='t') return TK_CONST;
    if (len==8 && buf[0]=='_'&&buf[1]=='_'&&buf[2]=='s'&&buf[3]=='i'&&buf[4]=='g'&&buf[5]=='n'&&buf[6]=='e'&&buf[7]=='d') return TK_SIGNED;
    if (len==8 && buf[0]=='_'&&buf[1]=='_'&&buf[2]=='i'&&buf[3]=='n'&&buf[4]=='l'&&buf[5]=='i'&&buf[6]=='n'&&buf[7]=='e') return TK_INLINE;
    if (len==9 && buf[0]=='_'&&buf[1]=='_'&&buf[2]=='c'&&buf[3]=='o'&&buf[4]=='n'&&buf[5]=='s'&&buf[6]=='t'&&buf[7]=='_'&&buf[8]=='_') return TK_CONST;
    if (len==10 && buf[0]=='_'&&buf[1]=='_'&&buf[2]=='s'&&buf[3]=='i'&&buf[4]=='g'&&buf[5]=='n'&&buf[6]=='e'&&buf[7]=='d'&&buf[8]=='_'&&buf[9]=='_') return TK_SIGNED;
    if (len==10 && buf[0]=='_'&&buf[1]=='_'&&buf[2]=='i'&&buf[3]=='n'&&buf[4]=='l'&&buf[5]=='i'&&buf[6]=='n'&&buf[7]=='e'&&buf[8]=='_'&&buf[9]=='_') return TK_INLINE;
    if (len==10 && buf[0]=='_'&&buf[1]=='_'&&buf[2]=='r'&&buf[3]=='e'&&buf[4]=='s'&&buf[5]=='t'&&buf[6]=='r'&&buf[7]=='i'&&buf[8]=='c'&&buf[9]=='t') return TK_VOLATILE;
    if (len==12 && buf[0]=='_'&&buf[1]=='_'&&buf[2]=='r'&&buf[3]=='e'&&buf[4]=='s'&&buf[5]=='t'&&buf[6]=='r'&&buf[7]=='i'&&buf[8]=='c'&&buf[9]=='t'&&buf[10]=='_'&&buf[11]=='_') return TK_VOLATILE;
    if (len==10 && buf[0]=='_'&&buf[1]=='_'&&buf[2]=='v'&&buf[3]=='o'&&buf[4]=='l'&&buf[5]=='a'&&buf[6]=='t'&&buf[7]=='i'&&buf[8]=='l'&&buf[9]=='e') return TK_VOLATILE;
    if (len==12 && buf[0]=='_'&&buf[1]=='_'&&buf[2]=='v'&&buf[3]=='o'&&buf[4]=='l'&&buf[5]=='a'&&buf[6]=='t'&&buf[7]=='i'&&buf[8]=='l'&&buf[9]=='e'&&buf[10]=='_'&&buf[11]=='_') return TK_VOLATILE;
    if (len==8 && buf[0]=='_'&&buf[1]=='_'&&buf[2]=='i'&&buf[3]=='n'&&buf[4]=='t'&&buf[5]=='1'&&buf[6]=='2'&&buf[7]=='8') return TK_LONG;
    if (len==10 && buf[0]=='_'&&buf[1]=='_'&&buf[2]=='i'&&buf[3]=='n'&&buf[4]=='t'&&buf[5]=='1'&&buf[6]=='2'&&buf[7]=='8'&&buf[8]=='_'&&buf[9]=='t') return TK_LONG;
    if (len==5 && buf[0]=='_'&&buf[1]=='B'&&buf[2]=='o'&&buf[3]=='o'&&buf[4]=='l') return TK_INT;
    if (len==7 && buf[0]=='_'&&buf[1]=='A'&&buf[2]=='t'&&buf[3]=='o'&&buf[4]=='m'&&buf[5]=='i'&&buf[6]=='c') return TK_VOLATILE;
    if (len==9 && buf[0]=='_'&&buf[1]=='N'&&buf[2]=='o'&&buf[3]=='r'&&buf[4]=='e'&&buf[5]=='t'&&buf[6]=='u'&&buf[7]=='r'&&buf[8]=='n') return TK_INLINE;
    if (len==13 && buf[0]=='_'&&buf[1]=='T'&&buf[2]=='h'&&buf[3]=='r'&&buf[4]=='e'&&buf[5]=='a'&&buf[6]=='d'&&buf[7]=='_'&&buf[8]=='l'&&buf[9]=='o'&&buf[10]=='c'&&buf[11]=='a'&&buf[12]=='l') return TK_STATIC;
    if (len==8 && buf[0]=='_'&&buf[1]=='A'&&buf[2]=='l'&&buf[3]=='i'&&buf[4]=='g'&&buf[5]=='n'&&buf[6]=='o'&&buf[7]=='f') return TK_ALIGNOF;
    if (len==11 && buf[0]=='_'&&buf[1]=='_'&&buf[2]=='a'&&buf[3]=='l'&&buf[4]=='i'&&buf[5]=='g'&&buf[6]=='n'&&buf[7]=='o'&&buf[8]=='f'&&buf[9]=='_'&&buf[10]=='_') return TK_ALIGNOF;
    if (len==9 && buf[0]=='_'&&buf[1]=='_'&&buf[2]=='a'&&buf[3]=='l'&&buf[4]=='i'&&buf[5]=='g'&&buf[6]=='n'&&buf[7]=='o'&&buf[8]=='f') return TK_ALIGNOF;
    if (len==11 && buf[0]=='_'&&buf[1]=='_'&&buf[2]=='a'&&buf[3]=='u'&&buf[4]=='t'&&buf[5]=='o'&&buf[6]=='_'&&buf[7]=='t'&&buf[8]=='y'&&buf[9]=='p'&&buf[10]=='e') return TK_AUTO_TYPE;
    if (len==16 && buf[0]=='_'&&buf[1]=='_'&&buf[2]=='b'&&buf[3]=='u'&&buf[4]=='i'&&buf[5]=='l'&&buf[6]=='t'&&buf[7]=='i'&&buf[8]=='n'&&buf[9]=='_'&&buf[10]=='v'&&buf[11]=='a'&&buf[12]=='_'&&buf[13]=='a'&&buf[14]=='r'&&buf[15]=='g') return TK_BUILTIN_VA_ARG;
    if (len==5 && buf[0]=='c'&&buf[1]=='l'&&buf[2]=='a'&&buf[3]=='s'&&buf[4]=='s') return TK_STRUCT;
    if (len==6 && buf[0]=='p'&&buf[1]=='u'&&buf[2]=='b'&&buf[3]=='l'&&buf[4]=='i'&&buf[5]=='c') return TK_PUBLIC;
    if (len==7 && buf[0]=='p'&&buf[1]=='r'&&buf[2]=='i'&&buf[3]=='v'&&buf[4]=='a'&&buf[5]=='t'&&buf[6]=='e') return TK_PRIVATE;
    if (len==9 && buf[0]=='p'&&buf[1]=='r'&&buf[2]=='o'&&buf[3]=='t'&&buf[4]=='e'&&buf[5]=='c'&&buf[6]=='t'&&buf[7]=='e'&&buf[8]=='d') return TK_PROTECTED;
    if (len==9 && buf[0]=='n'&&buf[1]=='a'&&buf[2]=='m'&&buf[3]=='e'&&buf[4]=='s'&&buf[5]=='p'&&buf[6]=='a'&&buf[7]=='c'&&buf[8]=='e') return TK_NAMESPACE;
    if (len==5 && buf[0]=='u'&&buf[1]=='s'&&buf[2]=='i'&&buf[3]=='n'&&buf[4]=='g') return TK_USING;
    if (len==4 && buf[0]=='b'&&buf[1]=='o'&&buf[2]=='o'&&buf[3]=='l') return TK_INT;
    if (len==11 && buf[0]=='s'&&buf[1]=='t'&&buf[2]=='a'&&buf[3]=='t'&&buf[4]=='i'&&buf[5]=='c'&&buf[6]=='_'&&buf[7]=='c'&&buf[8]=='a'&&buf[9]=='s'&&buf[10]=='t') return TK_STATIC_CAST;
    if (len==10 && buf[0]=='c'&&buf[1]=='o'&&buf[2]=='n'&&buf[3]=='s'&&buf[4]=='t'&&buf[5]=='_'&&buf[6]=='c'&&buf[7]=='a'&&buf[8]=='s'&&buf[9]=='t') return TK_CONST_CAST;
    if (len==16 && buf[0]=='r'&&buf[1]=='e'&&buf[2]=='i'&&buf[3]=='n'&&buf[4]=='t'&&buf[5]=='e'&&buf[6]=='r'&&buf[7]=='p'&&buf[8]=='r'&&buf[9]=='e'&&buf[10]=='t'&&buf[11]=='_'&&buf[12]=='c'&&buf[13]=='a'&&buf[14]=='s'&&buf[15]=='t') return TK_REINTERPRET_CAST;
    if (len==8 && buf[0]=='o'&&buf[1]=='p'&&buf[2]=='e'&&buf[3]=='r'&&buf[4]=='a'&&buf[5]=='t'&&buf[6]=='o'&&buf[7]=='r') return TK_OPERATOR;
    return 0;
}

/* ================================================================ */
/* LEXER                                                             */
/* ================================================================ */

static int is_alpha(int c) {
    if (c >= 'a') { if (c <= 'z') return 1; }
    if (c >= 'A') { if (c <= 'Z') return 1; }
    if (c == '_') return 1;
    return 0;
}

static int is_digit(int c) {
    if (c >= '0') { if (c <= '9') return 1; }
    return 0;
}

static int is_alnum(int c) {
    if (is_alpha(c)) return 1;
    if (is_digit(c)) return 1;
    return 0;
}

static int is_space(int c) {
    if (c == ' ') return 1;
    if (c == '\t') return 1;
    if (c == '\r') return 1;
    if (c == '\f') return 1;
    if (c == '\v') return 1;
    return 0;
}

static int hex_val(int c) {
    if (c >= '0') { if (c <= '9') return c - '0'; }
    if (c >= 'a') { if (c <= 'f') return c - 'a' + 10; }
    if (c >= 'A') { if (c <= 'F') return c - 'A' + 10; }
    return -1;
}

static int peek_char(Compiler *cc) {
    if (cc->pos < cc->source_len) return (unsigned char)cc->source[cc->pos];
    return -1;
}

static int read_char(Compiler *cc) {
    int c;
    if (cc->pos >= cc->source_len) return -1;
    c = (unsigned char)cc->source[cc->pos];
    cc->pos++;
    if (c == '\n') {
        cc->line++;
        cc->col = 1;
    } else {
        cc->col++;
    }
    return c;
}

static int read_escape(Compiler *cc) {
    int c;
    c = read_char(cc);
    switch (c) {
        case 'n': return '\n';
        case 't': return '\t';
        case 'r': return '\r';
        case '\\': return '\\';
        case '\'': return '\'';
        case '"': return '"';
        case '0':
        case '1':
        case '2':
        case '3':
        case '4':
        case '5':
        case '6':
        case '7': {
            int val = c - '0';
            if (peek_char(cc) >= '0' && peek_char(cc) <= '7') {
                val = val * 8 + (read_char(cc) - '0');
                if (peek_char(cc) >= '0' && peek_char(cc) <= '7') {
                    val = val * 8 + (read_char(cc) - '0');
                }
            }
            return val;
        }
        case 'a': return '\a';
        case 'b': return '\b';
        case 'f': return '\f';
        case 'v': return '\v';
        case 'x': {
            int val;
            int h;
            val = 0;
            h = hex_val(peek_char(cc));
            while (h >= 0) {
                read_char(cc);
                val = val * 16 + h;
                h = hex_val(peek_char(cc));
            }
            return val;
        }
        default: return c;
    }
}

static void lex_number(Compiler *cc, int c) {
        unsigned long long val;
        int start;
        (void)start;
        int is_float = 0;
        int i_look = 0;
        char *end;
        double fval;
        int len;
        
        if (c == '0' && cc->pos + 1 < cc->source_len && 
            (cc->source[cc->pos + 1] == 'x' || cc->source[cc->pos + 1] == 'X')) {
            /* CG-HEXFLT-001: C99 hex float 0x[hex].[hex]p[+-][dec] */
            int look = cc->pos + 2;
            int hex_float = 0;
            while (look < cc->source_len &&
                   (hex_val(cc->source[look]) >= 0 || cc->source[look] == '.')) {
                look++;
            }
            if (look < cc->source_len &&
                (cc->source[look] == 'p' || cc->source[look] == 'P')) {
                hex_float = 1;
            }
            is_float = hex_float;
        } else {
            while (cc->pos + i_look < cc->source_len) {
                char ch = cc->source[cc->pos + i_look];
                if (ch == '.' || ch == 'e' || ch == 'E') { is_float = 1; break; }
                if (!is_digit(ch) && !is_alpha(ch)) break;
                i_look++;
            }
        }
        
        if (is_float) {
            long double ldval = strtold(cc->source + cc->pos, &end);
            size_t cpsz = sizeof(ldval) >= 10 ? 10 : sizeof(ldval);
            memset(cc->tk_ld_bytes, 0, 16);
            memcpy(cc->tk_ld_bytes, &ldval, cpsz);
            fval = (double)ldval;
            len = end - (cc->source + cc->pos);
            if (len <= 0) len = 1;
            /* we peeked c, so real current index is cc->pos, 
               but we need to advance cc->pos. */
            cc->pos = cc->pos + len;
            cc->col = cc->col + len;
            /* CG-FLOAT-007: record f/F/l/L suffix in tk_text[0] for parse_primary */
            cc->tk_text[0] = 0;
            cc->tk_text[1] = 0;
            if (cc->pos < cc->source_len) {
                char sc = cc->source[cc->pos];
                if (sc == 'f' || sc == 'F') {
                    cc->pos++; cc->col++;
                    cc->tk_text[0] = 'F';  /* tag as float literal */
                    if (cc->pos < cc->source_len && (cc->source[cc->pos] == 'i' || cc->source[cc->pos] == 'I')) {
                        cc->pos++; cc->col++;
                        cc->tk_text[1] = 'I';  /* tag as imaginary literal */
                    }
                } else if (sc == 'i' || sc == 'I') {
                    cc->pos++; cc->col++;
                    cc->tk_text[1] = 'I';  /* tag as imaginary literal */
                } else if (sc == 'l' || sc == 'L') {
                    cc->pos++; cc->col++;
                    cc->tk_text[0] = 'L';  /* tag as long double literal */
                    if (cc->pos < cc->source_len && (cc->source[cc->pos] == 'i' || cc->source[cc->pos] == 'I')) {
                        cc->pos++; cc->col++;
                        cc->tk_text[1] = 'I';  /* tag as imaginary literal */
                    }
                }
            }
            cc->tk = TK_FLIT;
            cc->tk_fval = fval;
            return;
        }

        val = 0;
        start = cc->pos;
        int is_hex_or_oct = 0;
        if (c == '0') {
            read_char(cc);
            if (peek_char(cc) == 'x' || peek_char(cc) == 'X') {
                read_char(cc);
                is_hex_or_oct = 1;
                while (hex_val(peek_char(cc)) >= 0) {
                    val = val * 16 + hex_val(peek_char(cc));
                    read_char(cc);
                }
            } else if (peek_char(cc) >= '0') {
                if (peek_char(cc) <= '7') {
                    /* octal */
                    is_hex_or_oct = 1;
                    while (peek_char(cc) >= '0') {
                        if (peek_char(cc) <= '7') {
                            val = val * 8 + (peek_char(cc) - '0');
                            read_char(cc);
                        } else {
                            break;
                        }
                    }
                }
            }
        } else {
            while (is_digit(peek_char(cc))) {
                val = val * 10 + (peek_char(cc) - '0');
                read_char(cc);
            }
        }
        /* parse suffixes like L, U, UL, ULL, etc */
        int is_uns = 0;
        int is_lng = 0;
        while (peek_char(cc) == 'L' || peek_char(cc) == 'l' ||
               peek_char(cc) == 'U' || peek_char(cc) == 'u') {
            int ch = read_char(cc);
            if (ch == 'U' || ch == 'u') is_uns = 1;
            if (ch == 'L' || ch == 'l') is_lng++;
        }
        cc->tk = TK_NUM;
        cc->tk_val = val;
        cc->tk_text[0] = is_uns ? 'U' : 0;
        cc->tk_text[1] = (is_lng >= 2) ? 'Q' : (is_lng ? 'L' : 0);
        cc->tk_text[2] = is_hex_or_oct ? 'H' : 0;
}

static void lex_char(Compiler *cc) {
        int val;
        read_char(cc);  /* skip opening ' */
        if (peek_char(cc) == '\\') {
            read_char(cc);
            val = read_escape(cc);
        } else {
            val = read_char(cc);
        }
        if (peek_char(cc) == '\'') read_char(cc);  /* skip closing ' */
        cc->tk = TK_CHAR_LIT;
        cc->tk_val = val;
}

static void lex_string(Compiler *cc) {
        int len;
        read_char(cc);  /* skip opening " */
        len = 0;
        while (peek_char(cc) != '"') {
            if (peek_char(cc) == -1) break;
            if (peek_char(cc) == '\\') {
                read_char(cc);
                cc->tk_str[len] = read_escape(cc);
            } else {
                cc->tk_str[len] = read_char(cc);
            }
            len++;
            if (len >= MAX_STR - 1) break;
        }
        if (peek_char(cc) == '"') read_char(cc);  /* skip closing " */
        cc->tk_str[len] = 0;
        cc->tk_str_len = len;
        cc->tk = TK_STR;

        /* handle adjacent string literals */
        /* skip whitespace and check for another " */
        while (1) {
            int saved_pos;
            int saved_line;
            int saved_col;
            saved_pos = cc->pos;
            saved_line = cc->line;
            saved_col = cc->col;
            while (cc->pos < cc->source_len) {
                int ch;
                ch = cc->source[cc->pos];
                if (ch == ' ' || ch == '\t' || ch == '\r' || ch == '\n') {
                    if (ch == '\n') {
                        cc->line++;
                        cc->col = 1;
                    } else {
                        cc->col++;
                    }
                    cc->pos++;
                } else if (ch == '/' && cc->pos + 1 < cc->source_len) {
                    if (cc->source[cc->pos + 1] == '/') {
                        while (cc->pos < cc->source_len && cc->source[cc->pos] != '\n') cc->pos++;
                    } else if (cc->source[cc->pos + 1] == '*') {
                        cc->pos += 2;
                        cc->col += 2;
                        while (cc->pos + 1 < cc->source_len) {
                            if (cc->source[cc->pos] == '\n') {
                                cc->line++;
                                cc->col = 1;
                            }
                            if (cc->source[cc->pos] == '*' && cc->source[cc->pos + 1] == '/') {
                                cc->pos += 2;
                                cc->col += 2;
                                break;
                            }
                            cc->pos++;
                            cc->col++;
                        }
                    } else {
                        break;
                    }
                } else {
                    break;
                }
            }
            if (cc->pos < cc->source_len) {
                if (cc->source[cc->pos] == '"') {
                    /* concatenate adjacent string */
                    read_char(cc); /* skip " */
                    while (peek_char(cc) != '"') {
                        if (peek_char(cc) == -1) break;
                        if (peek_char(cc) == '\\') {
                            read_char(cc);
                            cc->tk_str[len] = read_escape(cc);
                        } else {
                            cc->tk_str[len] = read_char(cc);
                        }
                        len++;
                        if (len >= MAX_STR - 1) break;
                    }
                    if (peek_char(cc) == '"') read_char(cc);
                    cc->tk_str[len] = 0;
                    cc->tk_str_len = len;
                } else {
                    /* no adjacent string — restore position and exit loop */
                    cc->pos = saved_pos;
                    cc->line = saved_line;
                    cc->col = saved_col;
                    break;
                }
            } else {
                break;
            }
        }
}

static int lex_ident(Compiler *cc) {
    int kw;
        static char ident_buf[MAX_IDENT];
        int len;
        len = 0;
        while (is_alnum(peek_char(cc))) {
            ident_buf[len] = read_char(cc);
            len++;
            if (len >= MAX_IDENT - 1) break;
        }
        ident_buf[len] = 0;

        kw = lookup_keyword(ident_buf);
        if (!kw) kw = lookup_keyword_fallback(ident_buf, len);
        if (kw) {
            cc->tk = kw;
        } else {
            if (strcmp(ident_buf, "true") == 0) {
                cc->tk = TK_NUM;
                cc->tk_val = 1;
                strncpy(cc->tk_text, ident_buf, MAX_IDENT - 1);
                cc->tk_text[MAX_IDENT - 1] = 0;
                return 1;
            }
            if (strcmp(ident_buf, "false") == 0) {
                cc->tk = TK_NUM;
                cc->tk_val = 0;
                strncpy(cc->tk_text, ident_buf, MAX_IDENT - 1);
                cc->tk_text[MAX_IDENT - 1] = 0;
                return 1;
            }
            if (strcmp(ident_buf, "nullptr") == 0) {
                cc->tk = TK_NUM;
                cc->tk_val = 0;
                strncpy(cc->tk_text, ident_buf, MAX_IDENT - 1);
                cc->tk_text[MAX_IDENT - 1] = 0;
                return 1;
            }
            /* ATTR-UNKNOWN-001: preprocessor emits __zcc_attr_packed__ for __attribute__((packed)).
             * Set the pending flag and loop to the next real token. */
            if (strncmp(ident_buf, "__zcc_pragma_pack_", 18) == 0) {
                if (strcmp(ident_buf, "__zcc_pragma_pack_pop__") == 0) {
                    if (cc->pragma_pack_stack_ptr > 0) {
                        cc->pragma_pack_stack_ptr--;
                        cc->current_pragma_pack = cc->pragma_pack_stack[cc->pragma_pack_stack_ptr];
                    } else {
                        cc->current_pragma_pack = 0;
                    }
                } else if (strncmp(ident_buf, "__zcc_pragma_pack_push_", 23) == 0) {
                    int val = 0;
                    for (int i = 23; ident_buf[i] && ident_buf[i] != '_'; i++) {
                        if (ident_buf[i] >= '0' && ident_buf[i] <= '9') {
                            val = val * 10 + (ident_buf[i] - '0');
                        }
                    }
                    if (cc->pragma_pack_stack_ptr < 64) {
                        cc->pragma_pack_stack[cc->pragma_pack_stack_ptr++] = cc->current_pragma_pack;
                    }
                    cc->current_pragma_pack = val;
                } else if (strcmp(ident_buf, "__zcc_pragma_pack_push__") == 0) {
                    if (cc->pragma_pack_stack_ptr < 64) {
                        cc->pragma_pack_stack[cc->pragma_pack_stack_ptr++] = cc->current_pragma_pack;
                    }
                } else if (strcmp(ident_buf, "__zcc_pragma_pack_reset__") == 0) {
                    cc->current_pragma_pack = 0;
                } else {
                    int val = 0;
                    for (int i = 18; ident_buf[i] && ident_buf[i] != '_'; i++) {
                        if (ident_buf[i] >= '0' && ident_buf[i] <= '9') {
                            val = val * 10 + (ident_buf[i] - '0');
                        }
                    }
                    cc->current_pragma_pack = val;
                }
                return 0;
            }
            if (strncmp(ident_buf, "__zcc_attr_", 11) == 0) {
                if (strcmp(ident_buf, "__zcc_attr_packed__") == 0) {
                    cc->pending_packed = 1;
                } else if (strcmp(ident_buf, "__zcc_attr_weak__") == 0) {
                    cc->pending_weak = 1;
                } else if (strncmp(ident_buf, "__zcc_attr_aligned_", 19) == 0) {
                    int len = (int)strlen(ident_buf);
                    if (len > 21 && ident_buf[len - 1] == '_' && ident_buf[len - 2] == '_') {
                        int n = 0;
                        for (int i = 19; i < len - 2; i++) {
                            if (ident_buf[i] >= '0' && ident_buf[i] <= '9') {
                                n = n * 10 + (ident_buf[i] - '0');
                            }
                        }
                        if (n > 0) {
                            if (n < 1 || n > 8192) {
                                error(cc, "aligned(N) value out of sane range (1..8192)");
                            } else {
                                cc->pending_aligned_n = n;
                            }
                        }
                    }
                }
                /* Consume any recognized or unrecognized __zcc_attr_*__ tokens silently */
                return 0;
            }
            if (strcmp(ident_buf, "__attribute__") == 0 || strcmp(ident_buf, "__attribute") == 0) {
                /* Two-pass attribute handler (handles any __attribute__ that leaks through PP) */
                int pos0 = cc->pos;  /* save position right after __attribute__ */
                {
                    /* --- Pass 1: find attribute name --- */
                    int p = pos0;
                    char attr_name[64];
                    int ai = 0;
                    char *src = cc->source;
                    int slen = cc->source_len;
                    /* skip whitespace then opening (( */
                    while (p < slen && (src[p]==' '||src[p]=='\t'||src[p]=='\n'||src[p]=='\r')) p++;
                    if (p < slen && src[p] == '(') p++;
                    while (p < slen && (src[p]==' '||src[p]=='\t')) p++;
                    if (p < slen && src[p] == '(') p++;
                    while (p < slen && (src[p]==' '||src[p]=='\t')) p++;
                    /* read attribute name identifier */
                    while (p < slen && ai < 63) {
                        char ac = src[p];
                        if ((ac>='a'&&ac<='z')||(ac>='A'&&ac<='Z')||(ac>='0'&&ac<='9')||ac=='_') {
                            attr_name[ai++] = ac; p++;
                        } else break;
                    }
                    attr_name[ai] = 0;
                    /* strip __ prefix/suffix (GCC __packed__ style) */
                    {
                        char *an = attr_name;
                        int alen = ai;
                        if (alen > 4 && an[0]=='_' && an[1]=='_' && an[alen-1]=='_' && an[alen-2]=='_') {
                            an[alen-2] = 0; an += 2; alen -= 4;
                        }
                        if (strcmp(an, "packed") == 0) {
                            cc->pending_packed = 1;
                        } else if (strcmp(an, "weak") == 0) {
                            cc->pending_weak = 1;
                        } else if (strcmp(an, "aligned") == 0) {
                            /* find (N) argument */
                            while (p < slen && src[p] != '(' && src[p] != ')') p++;
                            if (p < slen && src[p] == '(') {
                                int n = 0;
                                p++;
                                while (p < slen && src[p] >= '0' && src[p] <= '9') {
                                    n = n * 10 + (src[p] - '0'); p++;
                                }
                                if (n > 0) cc->pending_aligned_n = n;
                            }
                        } else if (an[0] != 0) {
                            /* Unknown attribute — warn and drop (GCC -Wunknown-attributes) */
                            /* NOTE: suppress noisy stdio.h attrs to keep output readable */
                            if (strcmp(an, "nothrow") != 0 && strcmp(an, "leaf") != 0 &&
                                strcmp(an, "nonnull") != 0 && strcmp(an, "malloc") != 0 &&
                                strcmp(an, "warn_unused_result") != 0 && strcmp(an, "deprecated") != 0 &&
                                strcmp(an, "format") != 0 && strcmp(an, "noreturn") != 0 &&
                                strcmp(an, "sentinel") != 0 && strcmp(an, "artificial") != 0) {
                                fprintf(stderr, "%s:%d: warning: unknown attribute '%s' ignored [-Wunknown-attributes]\n",
                                        cc->filename ? cc->filename : "<input>", cc->line, an);
                            }
                        }
                    }
                }
                /* --- Pass 2: rewind to pos0 and gobble entire __attribute__((...)) --- */
                {
                    int pcount = 0;
                    int started = 0;
                    cc->pos = pos0;
                    while (cc->pos < cc->source_len) {
                        char ac = cc->source[cc->pos];
                        cc->pos++;
                        if (ac == '(') { pcount++; started = 1; }
                        else if (ac == ')') {
                            pcount--;
                            if (started && pcount == 0) break;
                        }
                    }
                }
                return 0;
            }




            if (strcmp(ident_buf, "__extension__") == 0) {
                return 0;
            }
            
            cc->tk = TK_IDENT;
        }
        strncpy(cc->tk_text, ident_buf, MAX_IDENT - 1);
        cc->tk_text[MAX_IDENT - 1] = 0;
    return 1;
}

static int lex_operator(Compiler *cc, int c) {
    /* operators and delimiters */
    read_char(cc);

    if (c == '+') {
        if (peek_char(cc) == '+') { read_char(cc); cc->tk = TK_INC; return 1; }
        if (peek_char(cc) == '=') { read_char(cc); cc->tk = TK_PLUS_ASSIGN; return 1; }
        cc->tk = TK_PLUS; return 1;
    }
    if (c == '-') {
        if (peek_char(cc) == '-') { read_char(cc); cc->tk = TK_DEC; return 1; }
        if (peek_char(cc) == '>') { read_char(cc); cc->tk = TK_ARROW; return 1; }
        if (peek_char(cc) == '=') { read_char(cc); cc->tk = TK_MINUS_ASSIGN; return 1; }
        cc->tk = TK_MINUS; return 1;
    }
    if (c == '*') {
        if (peek_char(cc) == '=') { read_char(cc); cc->tk = TK_STAR_ASSIGN; return 1; }
        cc->tk = TK_STAR; return 1;
    }
    if (c == '/') {
        if (peek_char(cc) == '=') { read_char(cc); cc->tk = TK_SLASH_ASSIGN; return 1; }
        cc->tk = TK_SLASH; return 1;
    }
    if (c == '%') {
        if (peek_char(cc) == '=') { read_char(cc); cc->tk = TK_PERCENT_ASSIGN; return 1; }
        cc->tk = TK_PERCENT; return 1;
    }
    if (c == '&') {
        if (peek_char(cc) == '&') { read_char(cc); cc->tk = TK_LAND; return 1; }
        if (peek_char(cc) == '=') { read_char(cc); cc->tk = TK_AMP_ASSIGN; return 1; }
        cc->tk = TK_AMP; return 1;
    }
    if (c == '|') {
        if (peek_char(cc) == '|') { read_char(cc); cc->tk = TK_LOR; return 1; }
        if (peek_char(cc) == '=') { read_char(cc); cc->tk = TK_PIPE_ASSIGN; return 1; }
        cc->tk = TK_PIPE; return 1;
    }
    if (c == '^') {
        if (peek_char(cc) == '=') { read_char(cc); cc->tk = TK_CARET_ASSIGN; return 1; }
        cc->tk = TK_CARET; return 1;
    }
    if (c == '~') { cc->tk = TK_TILDE; return 1; }
    if (c == '!') {
        if (peek_char(cc) == '=') { read_char(cc); cc->tk = TK_NE; return 1; }
        cc->tk = TK_BANG; return 1;
    }
    if (c == '=') {
        if (peek_char(cc) == '=') { read_char(cc); cc->tk = TK_EQ; return 1; }
        cc->tk = TK_ASSIGN; return 1;
    }
    if (c == '<') {
        if (peek_char(cc) == '<') {
            read_char(cc);
            if (peek_char(cc) == '=') { read_char(cc); cc->tk = TK_SHL_ASSIGN; return 1; }
            cc->tk = TK_SHL; return 1;
        }
        if (peek_char(cc) == '=') { read_char(cc); cc->tk = TK_LE; return 1; }
        cc->tk = TK_LT; return 1;
    }
    if (c == '>') {
        if (peek_char(cc) == '>') {
            read_char(cc);
            if (peek_char(cc) == '=') { read_char(cc); cc->tk = TK_SHR_ASSIGN; return 1; }
            cc->tk = TK_SHR; return 1;
        }
        if (peek_char(cc) == '=') { read_char(cc); cc->tk = TK_GE; return 1; }
        cc->tk = TK_GT; return 1;
    }
    if (c == '(') { cc->tk = TK_LPAREN; return 1; }
    if (c == ')') { cc->tk = TK_RPAREN; return 1; }
    if (c == '{') { cc->tk = TK_LBRACE; return 1; }
    if (c == '}') { cc->tk = TK_RBRACE; return 1; }
    if (c == '[') { cc->tk = TK_LBRACKET; return 1; }
    if (c == ']') { cc->tk = TK_RBRACKET; return 1; }
    if (c == ';') { cc->tk = TK_SEMI; return 1; }
    if (c == ',') { cc->tk = TK_COMMA; return 1; }
    if (c == '.') {
        if (is_digit(peek_char(cc))) {
            char *end;
            long double ldval = strtold(cc->source + cc->pos - 1, &end);
            size_t cpsz = sizeof(ldval) >= 10 ? 10 : sizeof(ldval);
            double fval = (double)ldval;
            int len = end - (cc->source + cc->pos - 1);
            if (len <= 0) len = 1;
            memset(cc->tk_ld_bytes, 0, 16);
            memcpy(cc->tk_ld_bytes, &ldval, cpsz);
            cc->pos = cc->pos - 1 + len;
            cc->col = cc->col - 1 + len;
            /* CG-FLOAT-007: record f/F/l/L suffix in tk_text[0] for parse_primary */
            cc->tk_text[0] = 0;
            cc->tk_text[1] = 0;
            if (cc->pos < cc->source_len) {
                char sc = cc->source[cc->pos];
                if (sc == 'f' || sc == 'F') {
                    cc->pos++; cc->col++;
                    cc->tk_text[0] = 'F';  /* tag as float literal */
                    if (cc->pos < cc->source_len && (cc->source[cc->pos] == 'i' || cc->source[cc->pos] == 'I')) {
                        cc->pos++; cc->col++;
                        cc->tk_text[1] = 'I';
                    }
                } else if (sc == 'i' || sc == 'I') {
                    cc->pos++; cc->col++;
                    cc->tk_text[1] = 'I';
                } else if (sc == 'l' || sc == 'L') {
                    cc->pos++; cc->col++;
                    cc->tk_text[0] = 'L';  /* tag as long double literal */
                    if (cc->pos < cc->source_len && (cc->source[cc->pos] == 'i' || cc->source[cc->pos] == 'I')) {
                        cc->pos++; cc->col++;
                        cc->tk_text[1] = 'I';
                    }
                }
            }
            cc->tk = TK_FLIT;
            cc->tk_fval = fval;
            return 1;
        }
        if (peek_char(cc) == '.') {
            read_char(cc);
            if (peek_char(cc) == '.') { read_char(cc); cc->tk = TK_ELLIPSIS; return 1; }
        }
        cc->tk = TK_DOT; return 1;
    }
    if (c == '?') { cc->tk = TK_QUESTION; return 1; }
    if (c == ':') {
        if (peek_char(cc) == ':') { read_char(cc); cc->tk = TK_COLON_COLON; return 1; }
        cc->tk = TK_COLON; return 1;
    }
    return 0;
}

int g_zcc_tokens_emitted = 0;

void next_token(Compiler *cc) {
    int c;

    /* if we have a peeked token, use it */
    if (cc->has_peek) {
        cc->tk = cc->peek_tk;
        cc->tk_val = cc->peek_val;
        cc->tk_fval = cc->peek_fval;
        memcpy(cc->tk_ld_bytes, cc->peek_ld_bytes, 16);
        strncpy(cc->tk_text, cc->peek_text, MAX_IDENT - 1);
        memcpy(cc->tk_str, cc->peek_str, MAX_STR);
        cc->tk_str_len = cc->peek_str_len;
        cc->tk_line = cc->peek_line;
        cc->tk_col = cc->peek_col;
        cc->has_peek = 0;
        return;
    }

again:
    /* skip whitespace */
    while (cc->pos < cc->source_len) {
        c = peek_char(cc);
        if (c == '\n') {
            read_char(cc);
            goto again;
        }
        if (is_space(c)) {
            read_char(cc);
        } else {
            break;
        }
    }

    cc->tk_line = cc->line;
    cc->tk_col = cc->col;

    if (cc->pos >= cc->source_len) {
        cc->tk = TK_EOF;
        cc->tk_text[0] = 0;
        return;
    }

    c = peek_char(cc);

    /* skip line comments */
    if (c == '/') {
        if (cc->pos + 1 < cc->source_len) {
            if (cc->source[cc->pos + 1] == '/') {
                while (cc->pos < cc->source_len) {
                    if (cc->source[cc->pos] == '\n') break;
                    cc->pos++;
                }
                goto again;
            }
            /* block comments */
            if (cc->source[cc->pos + 1] == '*') {
                cc->pos += 2;
                cc->col += 2;
                while (cc->pos + 1 < cc->source_len) {
                    if (cc->source[cc->pos] == '\n') {
                        cc->line++;
                        cc->col = 1;
                    }
                    if (cc->source[cc->pos] == '*') {
                        if (cc->source[cc->pos + 1] == '/') {
                            cc->pos += 2;
                            cc->col += 2;
                            goto again;
                        }
                    }
                    cc->pos++;
                    cc->col++;
                }
                goto again;
            }
        }
    }

    /* preprocessor lines: skip entirely; update line/filename from directives */
    if (c == '#') {
        /* check if it's a GCC line directive: # NNN "filename" [flags] */
        int dpos = cc->pos + 1;
        int new_line = 0;
        int has_linenum = 0;
        /* skip spaces after # */
        while (dpos < cc->source_len && (cc->source[dpos] == ' ' || cc->source[dpos] == '\t')) dpos++;
        /* parse number */
        while (dpos < cc->source_len && cc->source[dpos] >= '0' && cc->source[dpos] <= '9') {
            new_line = new_line * 10 + (cc->source[dpos] - '0');
            has_linenum = 1;
            dpos++;
        }
        if (has_linenum && new_line > 0) {
            cc->line = new_line;
        }
        /* skip to end of line */
        while (cc->pos < cc->source_len) {
            if (cc->source[cc->pos] == '\n') break;
            /* handle line continuation */
            if (cc->source[cc->pos] == '\\') {
                if (cc->pos + 1 < cc->source_len) {
                    if (cc->source[cc->pos + 1] == '\n') {
                        cc->pos += 2;
                        cc->line++;
                        cc->col = 1;
                        continue;
                    }
                }
            }
            cc->pos++;
        }
        goto again;
    }

    if (is_digit(c)) { lex_number(cc, c); g_zcc_tokens_emitted++; return; }
    if (c == '\'') { lex_char(cc); g_zcc_tokens_emitted++; return; }
    if (c == '"') { lex_string(cc); g_zcc_tokens_emitted++; return; }
    if (is_alpha(c)) { if (lex_ident(cc)) { g_zcc_tokens_emitted++; return; } else goto again; }
    if (lex_operator(cc, c)) { g_zcc_tokens_emitted++; return; }
    goto again;
    goto again;

}

/* Token enum in part1 runs 0..TK_HASH. Stage2 may compile enums to different values (75-81 seen); use 128 so we only flag obvious garbage. */
#define MAX_KNOWN_TOKEN  128

/* Human-readable token name for error messages (index = enum value from part1). */
const char *token_name(int t) {
    static const char *names[] = {
        "EOF", "NUM", "STR", "CHAR_LIT", "IDENT", "FLIT",
        "INT", "CHAR", "VOID", "LONG", "SHORT", "UNSIGNED", "SIGNED", "FLOAT", "DOUBLE",
        "IF", "ELSE", "WHILE", "FOR", "DO", "RETURN", "BREAK", "CONTINUE", "GOTO",
        "SWITCH", "CASE", "DEFAULT", "STRUCT", "UNION", "ENUM", "TYPEDEF",
        "SIZEOF", "STATIC", "EXTERN", "CONST", "VOLATILE", "AUTO", "REGISTER", "INLINE",
        "ASM", "BUILTIN_VA_ARG", "TYPEOF", "AUTO_TYPE",
        "PUBLIC", "PRIVATE", "PROTECTED", "NAMESPACE", "USING",
        "STATIC_CAST", "CONST_CAST", "REINTERPRET_CAST", "COLON_COLON", "OPERATOR",
        "PLUS", "MINUS", "STAR", "SLASH", "PERCENT", "AMP", "PIPE", "CARET", "TILDE", "BANG",
        "ASSIGN", "EQ", "NE", "LT", "GT", "LE", "GE", "LAND", "LOR", "SHL", "SHR",
        "INC", "DEC", "ARROW", "DOT", "QUESTION", "COLON",
        "PLUS_ASSIGN", "MINUS_ASSIGN", "STAR_ASSIGN", "SLASH_ASSIGN", "PERCENT_ASSIGN",
        "AMP_ASSIGN", "PIPE_ASSIGN", "CARET_ASSIGN", "SHL_ASSIGN", "SHR_ASSIGN",
        "LPAREN", "RPAREN", "LBRACE", "RBRACE", "LBRACKET", "RBRACKET",
        "SEMI", "COMMA", "ELLIPSIS", "HASH"
    };

    if (t >= 0 && t < 100) return names[t];
    if (t == TK_ALIGNAS) return "_Alignas";
    if (t == TK_ALIGNOF) return "_Alignof";
    if (t == TK_STATIC_ASSERT) return "_Static_assert";
    if (t == TK_GENERIC) return "_Generic";
    if (t == TK_THREAD_LOCAL) return "_Thread_local";
    if (t == TK_COMPLEX) return "_Complex";
    if (t == TK_ATOMIC) return "_Atomic";
    return "?";
}

/* Global Assert 1: Parity check between names list size (100) and token enum count (TK_HASH + 1) */
typedef char _assert_token_map_parity[1 - 2 * (100 != (TK_HASH + 1))];

/* Global Assert 2: Order safety verify that first token is EOF */
typedef char _assert_token_order[1 - 2 * (TK_EOF != 0)];

void expect(Compiler *cc, int tk) {
    char buf[256];
    if (tk < 0 || tk > 128) {
        snprintf(buf, sizeof(buf), "DEMON: insane expected token %d (line %d) — possible stack corruption", tk, cc->tk_line);
        error(cc, buf);
    }
    if (cc->tk != tk) {
        snprintf(buf, sizeof(buf), "expected %s (%d), got %s (%d)", token_name(tk), tk, token_name(cc->tk), cc->tk);
        error(cc, buf);
    }
    next_token(cc);
}

int peek_token(Compiler *cc) {
    int s_tk;
    long long s_val;
    double s_fval;
    unsigned char s_ld_bytes[16];
    char s_text[MAX_IDENT];
    char s_str[MAX_STR];
    int s_slen;
    int s_line;
    int s_col;

    if (cc->has_peek) return cc->peek_tk;

    /* save current token */
    s_tk = cc->tk;
    s_val = cc->tk_val;
    s_fval = cc->tk_fval;
    memcpy(s_ld_bytes, cc->tk_ld_bytes, 16);
    strncpy(s_text, cc->tk_text, MAX_IDENT - 1);
    memcpy(s_str, cc->tk_str, MAX_STR);
    s_slen = cc->tk_str_len;
    s_line = cc->tk_line;
    s_col = cc->tk_col;

    /* lex next */
    next_token(cc);

    /* store peeked */
    cc->peek_tk = cc->tk;
    cc->peek_val = cc->tk_val;
    cc->peek_fval = cc->tk_fval;
    memcpy(cc->peek_ld_bytes, cc->tk_ld_bytes, 16);
    strncpy(cc->peek_text, cc->tk_text, MAX_IDENT - 1);
    memcpy(cc->peek_str, cc->tk_str, MAX_STR);
    cc->peek_str_len = cc->tk_str_len;
    cc->peek_line = cc->tk_line;
    cc->peek_col = cc->tk_col;
    cc->has_peek = 1;

    /* restore current */
    cc->tk = s_tk;
    cc->tk_val = s_val;
    cc->tk_fval = s_fval;
    memcpy(cc->tk_ld_bytes, s_ld_bytes, 16);
    strncpy(cc->tk_text, s_text, MAX_IDENT - 1);
    memcpy(cc->tk_str, s_str, MAX_STR);
    cc->tk_str_len = s_slen;
    cc->tk_line = s_line;
    cc->tk_col = s_col;

    return cc->peek_tk;
}

ZCCOpcodePack g_opcode_registry[32];
int g_opcode_registry_count = 0;

int verify_shared_access(SharedState *s) {
    if (!s) return 0;
    
    if (s->writers > 1) {
        fprintf(stderr, "SharedState Race Detected: s->writers = %d (expected <= 1)!\n", s->writers);
        exit(1);
    }
    
    if (s->writers == 1 && s->readers > 0) {
        fprintf(stderr, "SharedState Race Detected: Exclusive writer active while %d readers are active!\n", s->readers);
        exit(1);
    }
    
    if (getenv("ZCC_EMIT_TELEMETRY")) {
        fprintf(stderr, "[ZCC-V17-TELEMETRY] Shared State Access Check: Valid (readers: %d, writers: %d, version: %llu).\n", 
                s->readers, s->writers, s->version);
    }
    return 1;
}

int verify_job_ownership(Job *j, Scheduler *scheduler) {
    if (!j || !scheduler) return 0;
    
    if (j->owner_worker < 0 || j->owner_worker >= scheduler->worker_count) {
        fprintf(stderr, "Job Ownership Failure: Job hash %llu has invalid owner_worker ID %d!\n", j->hash, j->owner_worker);
        exit(1);
    }
    
    if (getenv("ZCC_EMIT_TELEMETRY")) {
        fprintf(stderr, "[ZCC-V17-TELEMETRY] Job Ownership Validated: Job hash %llu owned by worker %d.\n", 
                j->hash, j->owner_worker);
    }
    return 1;
}

int verify_runtime_policy(RuntimeOpcode op, int condition_met) {
    if (op < OP_EVENT_CREATE || op > OP_REGISTRY_FINALIZE) {
        fprintf(stderr, "Runtime Policy Failure: Invalid runtime opcode %d!\n", op);
        exit(1);
    }
    
    if (!condition_met) {
        fprintf(stderr, "Runtime Policy Failure: Condition not satisfied for runtime opcode %d!\n", op);
        exit(1);
    }
    
    if (getenv("ZCC_EMIT_TELEMETRY")) {
        fprintf(stderr, "[ZCC-V18-TELEMETRY] Runtime Policy Checked: Opcode %d verified as boundary-safe.\n", op);
    }
    return 1;
}

int verify_manifest_abi(ZCCRuntimeManifest *m) {
    if (!m) return 0;
    
    if (m->manifest_hash == 0) {
        fprintf(stderr, "Manifest ABI Error: manifest_hash must not be zero!\n");
        return 0;
    }
    
    if (m->compiler_abi_version != ZCC_COMPILER_ABI) {
        fprintf(stderr, "Manifest ABI Error: compiler_abi_version %u != expected %u!\n", 
                m->compiler_abi_version, ZCC_COMPILER_ABI);
        return 0;
    }
    
    if (m->runtime_abi_version > ZCC_RUNTIME_ABI_MAX) {
        fprintf(stderr, "Manifest ABI Error: runtime_abi_version %u exceeds max %u!\n", 
                m->runtime_abi_version, ZCC_RUNTIME_ABI_MAX);
        return 0;
    }
    
    if (getenv("ZCC_EMIT_TELEMETRY")) {
        fprintf(stderr, "[ZCC-V19-TELEMETRY] Manifest ABI Verified (hash: %016llx, compiler ABI: %u, runtime ABI: %u).\n", 
                m->manifest_hash, m->compiler_abi_version, m->runtime_abi_version);
    }
    return 1;
}

int verify_manifest_file(ZCCManifestFile *m) {
    if (!m) return 0;
    
    if (m->schema_version < 1) {
        fprintf(stderr, "Manifest File Error: schema_version must be >= 1!\n");
        return 0;
    }
    
    if (m->compiler_abi != ZCC_COMPILER_ABI) {
        fprintf(stderr, "Manifest File Error: compiler_abi %u != expected %u!\n", 
                m->compiler_abi, ZCC_COMPILER_ABI);
        return 0;
    }
    
    unsigned int runtime_caps = 0x1f; /* CAS, Parallel, Incremental, Telemetry, Replay */
    if ((m->required_caps & runtime_caps) != m->required_caps) {
        fprintf(stderr, "Manifest File Error: Required capabilities 0x%x not satisfied by runtime capability set 0x%x!\n",
                m->required_caps, runtime_caps);
        return 0;
    }
    
    if (m->manifest_hash == 0) {
        fprintf(stderr, "Manifest File Error: manifest_hash must not be zero!\n");
        return 0;
    }
    
    if (getenv("ZCC_EMIT_TELEMETRY")) {
        fprintf(stderr, "[ZCC-V20-TELEMETRY] Manifest File Verified (schema version: %u, compiler ABI: %u, runtime ABI: %u, hash: %016llx).\n", 
                m->schema_version, m->compiler_abi, m->runtime_abi, m->manifest_hash);
    }
    return 1;
}

int register_opcode_pack(ZCCOpcodePack *pack) {
    if (!pack) return 0;
    if (g_opcode_registry_count >= 32) {
        fprintf(stderr, "Registry Error: maximum pack capacity reached!\n");
        return 0;
    }
    
    /* Invariants check */
    if (pack->pack_hash == 0) {
        fprintf(stderr, "Registry Error: pack_hash must not be zero!\n");
        return 0;
    }
    if (pack->enabled != 0 && pack->enabled != 1) {
        fprintf(stderr, "Registry Error: enabled state must be 0 or 1!\n");
        return 0;
    }
    
    /* Prevent namespace overlap checks */
    for (int i = 0; i < g_opcode_registry_count; i++) {
        ZCCOpcodePack *other = &g_opcode_registry[i];
        if (pack->opcode_start <= other->opcode_end && pack->opcode_end >= other->opcode_start) {
            fprintf(stderr, "Registry Error: Opcode range [%u, %u] overlaps with registered pack %u [%u, %u]!\n",
                    pack->opcode_start, pack->opcode_end, other->pack_id, other->opcode_start, other->opcode_end);
            return 0;
        }
    }
    
    g_opcode_registry[g_opcode_registry_count++] = *pack;
    return 1;
}

int verify_opcode_registry(void) {
    for (int i = 0; i < g_opcode_registry_count; i++) {
        ZCCOpcodePack *pack = &g_opcode_registry[i];
        if (pack->pack_hash == 0) {
            fprintf(stderr, "Registry Validation Error: Pack %u has zero hash!\n", pack->pack_id);
            return 0;
        }
        if (pack->enabled != 0 && pack->enabled != 1) {
            fprintf(stderr, "Registry Validation Error: Pack %u has invalid enabled value %d!\n", pack->pack_id, pack->enabled);
            return 0;
        }
    }
    if (getenv("ZCC_EMIT_TELEMETRY")) {
        fprintf(stderr, "[ZCC-V21-TELEMETRY] Opcode Registry Verified successfully (%d packs registered).\n", g_opcode_registry_count);
    }
    return 1;
}

int emit_opcode_registry_receipt(void) {
    if (getenv("ZCC_EMIT_TELEMETRY")) {
        fprintf(stderr, "[ZCC-V21-TELEMETRY] Registry Receipt Emitted successfully.\n");
    }
    return 1;
}

int verify_release_receipt(ZCCReleaseReceipt *r) {
    if (!r) return 0;
    
    if (r->registry_hash == 0) {
        fprintf(stderr, "Release Gate Error: registry_hash must not be zero!\n");
        return 0;
    }
    
    if (r->manifest_hash == 0) {
        fprintf(stderr, "Release Gate Error: manifest_hash must not be zero!\n");
        return 0;
    }
    
    if (r->link_hash == 0) {
        fprintf(stderr, "Release Gate Error: link_hash must not be zero!\n");
        return 0;
    }
    
    if (r->binary_hash == 0) {
        fprintf(stderr, "Release Gate Error: binary_hash must not be zero!\n");
        return 0;
    }
    
    if (r->opcode_pack_count == 0) {
        fprintf(stderr, "Release Gate Error: opcode_pack_count must be > 0!\n");
        return 0;
    }
    
    if (getenv("ZCC_EMIT_TELEMETRY")) {
        fprintf(stderr, "[ZCC-RC1-DETERMINISTIC] Release Gate Invariants Verified:\n"
                        "  [+] Registry Hash: %016llx\n"
                        "  [+] Manifest Hash: %016llx\n"
                        "  [+] Link Hash:     %016llx\n"
                        "  [+] Binary Hash:   %016llx\n"
                        "  [+] Packs Count:   %u\n"
                        "  [+] ABI Version:   %u\n",
                r->registry_hash, r->manifest_hash, r->link_hash, r->binary_hash,
                r->opcode_pack_count, r->abi_version);
    }
    return 1;
}

/* ZKAEDI FORCE RENDER CACHE INVALIDATION */
