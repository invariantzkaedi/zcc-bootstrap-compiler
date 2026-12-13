/* ================================================================ */
/* RUST FRONTEND (FOUNDATION)                                       */
/* ================================================================ */

#ifndef ZCC_AST_BRIDGE_H
#include "part1.c"
#endif

enum {
    RUST_TK_EOF = 0,
    RUST_TK_IDENT,
    RUST_TK_NUM,
    RUST_TK_FN,
    RUST_TK_LET,
    RUST_TK_RETURN,
    RUST_TK_IF,
    RUST_TK_ELSE,
    RUST_TK_WHILE,
    RUST_TK_TRUE,
    RUST_TK_FALSE,
    RUST_TK_I32,
    RUST_TK_LPAREN,
    RUST_TK_RPAREN,
    RUST_TK_LBRACE,
    RUST_TK_RBRACE,
    RUST_TK_COLON,
    RUST_TK_SEMI,
    RUST_TK_COMMA,
    RUST_TK_ASSIGN,
    RUST_TK_PLUS,
    RUST_TK_MINUS,
    RUST_TK_STAR,
    RUST_TK_SLASH,
    RUST_TK_EQ,
    RUST_TK_NE,
    RUST_TK_LT,
    RUST_TK_LE,
    RUST_TK_GT,
    RUST_TK_GE,
    RUST_TK_LAND,
    RUST_TK_LOR,
    RUST_TK_BANG,
    RUST_TK_ARROW,
    RUST_TK_F32,
    RUST_TK_F64,
    RUST_TK_FLIT,
    RUST_TK_STRUCT,
    RUST_TK_IMPL,
    RUST_TK_ENUM,
    RUST_TK_MATCH,
    RUST_TK_PUB,
    RUST_TK_SELF,
    RUST_TK_FAT_ARROW,
    RUST_TK_COLONCOLON,
    RUST_TK_DOT,
    RUST_TK_AMP
};

enum {
    RUST_STMT_LET = 1,
    RUST_STMT_RETURN,
    RUST_STMT_EXPR,
    RUST_STMT_IF,
    RUST_STMT_WHILE,
    RUST_STMT_ASSIGN,
    RUST_STMT_MATCH
};

enum {
    RUST_EXPR_IDENT = 1,
    RUST_EXPR_NUM,
    RUST_EXPR_BOOL,
    RUST_EXPR_FLIT,
    RUST_EXPR_BINARY,
    RUST_EXPR_UNARY,
    RUST_EXPR_CALL,
    RUST_EXPR_FIELD,
    RUST_EXPR_METHOD_CALL,
    RUST_EXPR_STRUCT_LIT,
    RUST_EXPR_ENUM_CONSTRUCT,
    RUST_EXPR_MATCH
};

typedef enum RustTypeKind {
    RUST_TYPE_ERROR = 0,
    RUST_TYPE_I32,
    RUST_TYPE_BOOL,
    RUST_TYPE_F32,
    RUST_TYPE_F64,
    RUST_TYPE_PTR,
    RUST_TYPE_STRUCT,
    RUST_TYPE_ENUM
} RustTypeKind;

typedef enum RustFlowKind {
    RUST_FLOW_MAY_CONTINUE = 0,
    RUST_FLOW_ALWAYS_RETURNS = 1
} RustFlowKind;

typedef struct RustToken {
    int kind;
    int line;
    int col;
    long long num;
    double f_val;
    char text[128];
} RustToken;

struct RustDiag {
    int kind; /* 0=error, 1=note */
    char code[32];
    int line;
    int col;
    char message[256];
    char hint[256];
};

struct RustStmt;

typedef struct RustField {
    char name[64];
    char type_name[64];
    int offset;
    int size;
} RustField;

typedef struct RustStruct {
    char name[64];
    RustField fields[32];
    int field_count;
    int size;
    int align;
    struct RustStruct *next;
} RustStruct;

typedef struct RustVariant {
    char name[64];
    int tag;
    char payload_type[64];
    int payload_size;
} RustVariant;

typedef struct RustEnum {
    char name[64];
    RustVariant variants[32];
    int variant_count;
    int size;
    int align;
    struct RustEnum *next;
} RustEnum;

typedef struct RustMatchArm {
    char enum_name[64];
    char variant_name[64];
    char binding_name[64];
    RustSymbolId binding_symbol_id;
    struct RustStmt *body_head;
    struct RustExpr *body_expr;
    struct RustMatchArm *next;
} RustMatchArm;

typedef struct RustExpr {
    int kind;
    char text[128];
    RustSymbolId symbol_id;
    int line;
    int col;
    long long num;
    double f_val;
    int bool_val;
    int op;
    struct RustExpr *lhs;
    struct RustExpr *rhs;
    char call_callee[128];
    RustSymbolId call_callee_symbol_id;
    struct RustExpr **call_args;
    int call_arg_count;
    /* Field access & method call */
    char field_name[64];
    /* Struct literal */
    char struct_name[64];
    char struct_field_names[16][64];
    struct RustExpr *struct_field_exprs[16];
    int struct_field_count;
    /* Enum constructor */
    char enum_name[64];
    char variant_name[64];
    struct RustExpr *enum_payload;
    /* Match */
    struct RustExpr *match_target;
    struct RustMatchArm *match_arms;
    int match_arm_count;
} RustExpr;

typedef struct RustStmt {
    int kind;
    int line;
    int col;
    char name[128];
    RustSymbolId symbol_id;
    int name_line;
    int name_col;
    char type_name[64];
    int has_type_annotation;
    int is_mut;
    RustExpr *expr;
    RustExpr *cond;
    struct RustStmt *then_head;
    struct RustStmt *else_head;
    struct RustStmt *body_head;
    struct RustStmt *next;
    /* Match */
    RustExpr *match_target;
    RustMatchArm *match_arms;
} RustStmt;

typedef struct RustFunction {
    char name[128];
    RustSymbolId symbol_id;
    int name_line;
    int name_col;
    char ret_type[64];
    int has_explicit_ret_type;
    int num_params;
    char param_names[MAX_PARAMS][128];
    char param_types[MAX_PARAMS][64];
    int param_lines[MAX_PARAMS];
    int param_cols[MAX_PARAMS];
    RustSymbolId param_symbol_ids[MAX_PARAMS];
    RustStmt *body_head;
    int stmt_count;
    struct RustFunction *next;
} RustFunction;

struct RustAst {
    RustFunction *functions;
    int function_count;
    RustStruct *structs;
    int struct_count;
    RustEnum *enums;
    int enum_count;
};

typedef struct RustParser {
    const char *filename;
    const char *src;
    int len;
    int pos;
    int line;
    int col;
    RustToken tk;
    RustDiag diags[256];
    int num_diags;
    RustAst ast;
} RustParser;

static void rust_add_diag(RustParser *p, const char *code, int line, int col, const char *msg, const char *hint) {
    RustDiag *d;
    if (p->num_diags >= 256) return;
    d = &p->diags[p->num_diags++];
    d->kind = 0;
    strncpy(d->code, code, 31);
    d->code[31] = 0;
    d->line = line;
    d->col = col;
    strncpy(d->message, msg, 255);
    d->message[255] = 0;
    if (hint) {
        strncpy(d->hint, hint, 255);
        d->hint[255] = 0;
    } else {
        d->hint[0] = 0;
    }
}

static int rust_peek(RustParser *p) {
    if (p->pos >= p->len) return 0;
    return p->src[p->pos];
}

static int rust_read(RustParser *p) {
    int c = rust_peek(p);
    if (!c) return 0;
    p->pos++;
    if (c == '\n') {
        p->line++;
        p->col = 1;
    } else {
        p->col++;
    }
    return c;
}

static int rust_is_space(int c) {
    return c == ' ' || c == '\t' || c == '\n' || c == '\r';
}

static int rust_is_alpha(int c) {
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || c == '_';
}

static int rust_is_digit(int c) {
    return c >= '0' && c <= '9';
}

static void rust_skip_ws_comments(RustParser *p) {
    int c;
    for (;;) {
        c = rust_peek(p);
        while (rust_is_space(c)) {
            rust_read(p);
            c = rust_peek(p);
        }
        if (c == '/' && p->pos + 1 < p->len && p->src[p->pos + 1] == '/') {
            while (c && c != '\n') c = rust_read(p);
            continue;
        }
        break;
    }
}

static int rust_kw(const char *s) {
    if (strcmp(s, "fn") == 0) return RUST_TK_FN;
    if (strcmp(s, "let") == 0) return RUST_TK_LET;
    if (strcmp(s, "return") == 0) return RUST_TK_RETURN;
    if (strcmp(s, "if") == 0) return RUST_TK_IF;
    if (strcmp(s, "else") == 0) return RUST_TK_ELSE;
    if (strcmp(s, "while") == 0) return RUST_TK_WHILE;
    if (strcmp(s, "true") == 0) return RUST_TK_TRUE;
    if (strcmp(s, "false") == 0) return RUST_TK_FALSE;
    if (strcmp(s, "i32") == 0) return RUST_TK_I32;
    if (strcmp(s, "f32") == 0) return RUST_TK_F32;
    if (strcmp(s, "f64") == 0) return RUST_TK_F64;
    if (strcmp(s, "struct") == 0) return RUST_TK_STRUCT;
    if (strcmp(s, "impl") == 0) return RUST_TK_IMPL;
    if (strcmp(s, "enum") == 0) return RUST_TK_ENUM;
    if (strcmp(s, "match") == 0) return RUST_TK_MATCH;
    if (strcmp(s, "pub") == 0) return RUST_TK_PUB;
    if (strcmp(s, "self") == 0) return RUST_TK_SELF;
    return RUST_TK_IDENT;
}

static void rust_next(RustParser *p) {
    int c;
    int i;
    rust_skip_ws_comments(p);
    p->tk.kind = RUST_TK_EOF;
    p->tk.text[0] = 0;
    p->tk.num = 0;
    p->tk.line = p->line;
    p->tk.col = p->col;
    c = rust_peek(p);
    if (!c) return;
    if (rust_is_alpha(c)) {
        i = 0;
        while (rust_is_alpha(rust_peek(p)) || rust_is_digit(rust_peek(p))) {
            if (i < 127) p->tk.text[i++] = (char)rust_read(p);
            else rust_read(p);
        }
        p->tk.text[i] = 0;
        p->tk.kind = rust_kw(p->tk.text);
        return;
    }
    if (rust_is_digit(c)) {
        int i = 0;
        int has_dot = 0;
        while (rust_is_digit(rust_peek(p)) || (rust_peek(p) == '.' && !has_dot && rust_is_digit(p->pos + 1 < p->len ? p->src[p->pos + 1] : 0))) {
            if (rust_peek(p) == '.') has_dot = 1;
            if (i < 127) p->tk.text[i++] = (char)rust_read(p);
            else rust_read(p);
        }
        int saved_pos = p->pos;
        int saved_col = p->col;
        int saved_line = p->line;
        char suffix[16] = {0};
        int si = 0;
        while (rust_peek(p) && (rust_is_alpha(rust_peek(p)) || rust_is_digit(rust_peek(p)))) {
            if (si < 15) suffix[si++] = (char)rust_read(p);
            else rust_read(p);
        }
        suffix[si] = 0;
        int is_f32 = (strcmp(suffix, "f32") == 0);
        int is_f64 = (strcmp(suffix, "f64") == 0);
        if (is_f32 || is_f64) {
            int sj = 0;
            while (suffix[sj] && i < 127) p->tk.text[i++] = suffix[sj++];
            p->tk.text[i] = 0;
        } else {
            p->pos = saved_pos;
            p->col = saved_col;
            p->line = saved_line;
        }
        p->tk.text[i] = 0;
        if (has_dot || is_f32 || is_f64) {
            p->tk.kind = RUST_TK_FLIT;
            p->tk.f_val = strtod(p->tk.text, NULL);
            p->tk.num = is_f32 ? RUST_TYPE_F32 : RUST_TYPE_F64;
        } else {
            p->tk.kind = RUST_TK_NUM;
            p->tk.num = strtoll(p->tk.text, NULL, 10);
        }
        return;
    }
    if (c == '=' && p->pos + 1 < p->len && p->src[p->pos + 1] == '>') {
        rust_read(p); rust_read(p);
        p->tk.kind = RUST_TK_FAT_ARROW;
        return;
    }
    if (c == ':' && p->pos + 1 < p->len && p->src[p->pos + 1] == ':') {
        rust_read(p); rust_read(p);
        p->tk.kind = RUST_TK_COLONCOLON;
        return;
    }
    if (c == '-' && p->pos + 1 < p->len && p->src[p->pos + 1] == '>') {
        rust_read(p); rust_read(p);
        p->tk.kind = RUST_TK_ARROW;
        return;
    }
    if (c == '=' && p->pos + 1 < p->len && p->src[p->pos + 1] == '=') {
        rust_read(p); rust_read(p);
        p->tk.kind = RUST_TK_EQ;
        return;
    }
    if (c == '!' && p->pos + 1 < p->len && p->src[p->pos + 1] == '=') {
        rust_read(p); rust_read(p);
        p->tk.kind = RUST_TK_NE;
        return;
    }
    if (c == '<' && p->pos + 1 < p->len && p->src[p->pos + 1] == '=') {
        rust_read(p); rust_read(p);
        p->tk.kind = RUST_TK_LE;
        return;
    }
    if (c == '&' && p->pos + 1 < p->len && p->src[p->pos + 1] == '&') {
        rust_read(p); rust_read(p);
        p->tk.kind = RUST_TK_LAND;
        return;
    }
    if (c == '|' && p->pos + 1 < p->len && p->src[p->pos + 1] == '|') {
        rust_read(p); rust_read(p);
        p->tk.kind = RUST_TK_LOR;
        return;
    }
    if (c == '>' && p->pos + 1 < p->len && p->src[p->pos + 1] == '=') {
        rust_read(p); rust_read(p);
        p->tk.kind = RUST_TK_GE;
        return;
    }
    rust_read(p);
    if (c == '(') p->tk.kind = RUST_TK_LPAREN;
    else if (c == ')') p->tk.kind = RUST_TK_RPAREN;
    else if (c == '{') p->tk.kind = RUST_TK_LBRACE;
    else if (c == '}') p->tk.kind = RUST_TK_RBRACE;
    else if (c == ':') p->tk.kind = RUST_TK_COLON;
    else if (c == ';') p->tk.kind = RUST_TK_SEMI;
    else if (c == ',') p->tk.kind = RUST_TK_COMMA;
    else if (c == '=') p->tk.kind = RUST_TK_ASSIGN;
    else if (c == '!') p->tk.kind = RUST_TK_BANG;
    else if (c == '<') p->tk.kind = RUST_TK_LT;
    else if (c == '>') p->tk.kind = RUST_TK_GT;
    else if (c == '+') p->tk.kind = RUST_TK_PLUS;
    else if (c == '-') p->tk.kind = RUST_TK_MINUS;
    else if (c == '*') p->tk.kind = RUST_TK_STAR;
    else if (c == '/') p->tk.kind = RUST_TK_SLASH;
    else if (c == '.') p->tk.kind = RUST_TK_DOT;
    else if (c == '&') p->tk.kind = RUST_TK_AMP;
    else {
        rust_add_diag(p, "RUSTLEX001", p->tk.line, p->tk.col, "unsupported character in Rust source", "remove or replace unsupported syntax");
        p->tk.kind = RUST_TK_EOF;
    }
}

static int rust_accept(RustParser *p, int kind) {
    if (p->tk.kind == kind) {
        rust_next(p);
        return 1;
    }
    return 0;
}

static int rust_expect(RustParser *p, int kind, const char *msg, const char *hint) {
    if (p->tk.kind == kind) {
        rust_next(p);
        return 1;
    }
    rust_add_diag(p, "RUSTPARSE001", p->tk.line, p->tk.col, msg, hint);
    return 0;
}

static RustExpr *rust_new_expr(int kind) {
    RustExpr *e = (RustExpr *)calloc(1, sizeof(RustExpr));
    if (!e) exit(1);
    e->kind = kind;
    e->symbol_id = RUST_SYMBOL_INVALID;
    return e;
}

static RustStmt *rust_new_stmt(int kind, int line) {
    RustStmt *s = (RustStmt *)calloc(1, sizeof(RustStmt));
    if (!s) exit(1);
    s->kind = kind;
    s->line = line;
    s->symbol_id = RUST_SYMBOL_INVALID;
    return s;
}

static RustExpr *rust_parse_expr(RustParser *p);
static RustExpr *rust_parse_call_from_ident(RustParser *p, const char *callee_name, int line, int col);
static RustExpr *rust_parse_cmp(RustParser *p);
static RustExpr *rust_parse_add(RustParser *p);
static RustExpr *rust_parse_lor(RustParser *p);
static RustExpr *rust_parse_land(RustParser *p);
static RustExpr *rust_parse_unary(RustParser *p);
static RustExpr *rust_parse_postfix(RustParser *p);
static RustStmt *rust_parse_stmt(RustParser *p);
static RustStmt *rust_parse_block(RustParser *p);

static RustStruct *rust_find_struct(const RustAst *ast, const char *name) {
    const RustStruct *s;
    if (!ast || !name) return 0;
    s = ast->structs;
    while (s) {
        if (strcmp(s->name, name) == 0) return (RustStruct *)s;
        s = s->next;
    }
    return 0;
}

static RustEnum *rust_find_enum(const RustAst *ast, const char *name) {
    const RustEnum *e;
    if (!ast || !name) return 0;
    e = ast->enums;
    while (e) {
        if (strcmp(e->name, name) == 0) return (RustEnum *)e;
        e = e->next;
    }
    return 0;
}

static int rust_type_size(const RustAst *ast, const char *type_name) {
    if (!type_name || !type_name[0]) return 4;
    if (strcmp(type_name, "i32") == 0 || strcmp(type_name, "f32") == 0 || strcmp(type_name, "bool") == 0) return 4;
    if (strcmp(type_name, "f64") == 0 || type_name[0] == '&' || type_name[0] == '*') return 8;
    RustStruct *st = rust_find_struct(ast, type_name);
    if (st) return st->size > 0 ? st->size : 8;
    RustEnum *en = rust_find_enum(ast, type_name);
    if (en) return 16;
    return 8;
}

static RustExpr *rust_parse_primary(RustParser *p) {
    RustExpr *e;
    if (p->tk.kind == RUST_TK_NUM) {
        e = rust_new_expr(RUST_EXPR_NUM);
        e->num = p->tk.num;
        e->line = p->tk.line;
        e->col = p->tk.col;
        rust_next(p);
        return e;
    }
    if (p->tk.kind == RUST_TK_FLIT) {
        e = rust_new_expr(RUST_EXPR_FLIT);
        e->f_val = p->tk.f_val;
        e->num = p->tk.num; /* Contains RUST_TYPE_F32 / RUST_TYPE_F64 */
        e->line = p->tk.line;
        e->col = p->tk.col;
        rust_next(p);
        return e;
    }
    if (p->tk.kind == RUST_TK_TRUE || p->tk.kind == RUST_TK_FALSE) {
        e = rust_new_expr(RUST_EXPR_BOOL);
        e->bool_val = (p->tk.kind == RUST_TK_TRUE) ? 1 : 0;
        e->line = p->tk.line;
        e->col = p->tk.col;
        rust_next(p);
        return e;
    }
    if (p->tk.kind == RUST_TK_IDENT || p->tk.kind == RUST_TK_SELF) {
        char ident_name[128];
        int ident_line = p->tk.line;
        int ident_col = p->tk.col;
        strncpy(ident_name, p->tk.text, 127);
        ident_name[127] = 0;
        rust_next(p);
        /* Enum::Variant(payload) */
        if (p->tk.kind == RUST_TK_COLONCOLON) {
            rust_next(p);
            char variant_name[64];
            strncpy(variant_name, p->tk.text, 63);
            variant_name[63] = 0;
            rust_next(p);
            e = rust_new_expr(RUST_EXPR_ENUM_CONSTRUCT);
            strncpy(e->enum_name, ident_name, 63);
            strncpy(e->variant_name, variant_name, 63);
            e->line = ident_line;
            e->col = ident_col;
            if (p->tk.kind == RUST_TK_LPAREN) {
                rust_next(p);
                e->enum_payload = rust_parse_expr(p);
                rust_expect(p, RUST_TK_RPAREN, "expected ')' after variant payload", "close variant with ')'");
            }
            return e;
        }
        /* Struct { ... } */
        if (p->tk.kind == RUST_TK_LBRACE && rust_find_struct(&p->ast, ident_name)) {
            rust_next(p);
            e = rust_new_expr(RUST_EXPR_STRUCT_LIT);
            strncpy(e->struct_name, ident_name, 63);
            e->line = ident_line;
            e->col = ident_col;
            while (p->tk.kind != RUST_TK_RBRACE && p->tk.kind != RUST_TK_EOF) {
                if (p->tk.kind == RUST_TK_IDENT) {
                    int sfi = e->struct_field_count++;
                    strncpy(e->struct_field_names[sfi], p->tk.text, 63);
                    rust_next(p);
                    rust_expect(p, RUST_TK_COLON, "expected ':' after field name", "specify field value");
                    e->struct_field_exprs[sfi] = rust_parse_expr(p);
                    rust_accept(p, RUST_TK_COMMA);
                } else {
                    rust_next(p);
                }
            }
            rust_expect(p, RUST_TK_RBRACE, "expected '}' after struct literal", "close struct literal with '}'");
            return e;
        }
        if (p->tk.kind == RUST_TK_LPAREN) {
            return rust_parse_call_from_ident(p, ident_name, ident_line, ident_col);
        }
        e = rust_new_expr(RUST_EXPR_IDENT);
        strncpy(e->text, ident_name, 127);
        e->text[127] = 0;
        e->line = ident_line;
        e->col = ident_col;
        return e;
    }
    if (rust_accept(p, RUST_TK_LPAREN)) {
        e = rust_parse_expr(p);
        rust_expect(p, RUST_TK_RPAREN, "expected ')' after expression", "close parenthesized expression");
        return e;
    }
    rust_add_diag(p, "RUSTPARSE002", p->tk.line, p->tk.col, "expected expression", "use identifier, number, bool literal, or parenthesized expression");
    rust_next(p);
    return rust_new_expr(RUST_EXPR_NUM);
}

static RustExpr *rust_parse_call_from_ident(RustParser *p, const char *callee_name, int line, int col) {
    RustExpr *call = rust_new_expr(RUST_EXPR_CALL);
    RustExpr **args = 0;
    int arg_cap = 0;
    strncpy(call->call_callee, callee_name, 127);
    call->call_callee[127] = 0;
    call->line = line;
    call->col = col;
    call->call_callee_symbol_id = RUST_SYMBOL_INVALID;
    rust_expect(p, RUST_TK_LPAREN, "expected '(' after callee name", "call syntax is callee(arg1, arg2)");
    while (p->tk.kind != RUST_TK_RPAREN && p->tk.kind != RUST_TK_EOF) {
        RustExpr *arg = rust_parse_expr(p);
        if (call->call_arg_count == arg_cap) {
            int next_cap = arg_cap ? arg_cap * 2 : 4;
            RustExpr **new_args = (RustExpr **)realloc(args, (size_t)next_cap * sizeof(RustExpr *));
            if (!new_args) {
                rust_add_diag(p, "RUSTPARSE011", p->tk.line, p->tk.col, "out of memory parsing call arguments", "simplify call expression");
                break;
            }
            args = new_args;
            arg_cap = next_cap;
        }
        args[call->call_arg_count++] = arg;
        if (!rust_accept(p, RUST_TK_COMMA)) break;
    }
    rust_expect(p, RUST_TK_RPAREN, "expected ')' after call arguments", "close call argument list");
    call->call_args = args;
    return call;
}

static RustExpr *rust_parse_postfix(RustParser *p) {
    RustExpr *e = rust_parse_primary(p);
    while (p->tk.kind == RUST_TK_DOT) {
        rust_next(p);
        char mem_name[128] = {0};
        strncpy(mem_name, p->tk.text, 127);
        mem_name[127] = 0;
        int mline = p->tk.line;
        int mcol = p->tk.col;
        rust_next(p);
        if (p->tk.kind == RUST_TK_LPAREN) {
            RustExpr *mc = rust_new_expr(RUST_EXPR_METHOD_CALL);
            mc->lhs = e;
            strncpy(mc->field_name, mem_name, 63);
            mc->line = mline;
            mc->col = mcol;
            RustExpr **args = 0;
            int arg_cap = 0;
            rust_expect(p, RUST_TK_LPAREN, "expected '(' after method name", "call method with ()");
            while (p->tk.kind != RUST_TK_RPAREN && p->tk.kind != RUST_TK_EOF) {
                RustExpr *arg = rust_parse_expr(p);
                if (mc->call_arg_count == arg_cap) {
                    int next_cap = arg_cap ? arg_cap * 2 : 4;
                    RustExpr **new_args = (RustExpr **)realloc(args, (size_t)next_cap * sizeof(RustExpr *));
                    if (!new_args) break;
                    args = new_args;
                    arg_cap = next_cap;
                }
                args[mc->call_arg_count++] = arg;
                if (!rust_accept(p, RUST_TK_COMMA)) break;
            }
            rust_expect(p, RUST_TK_RPAREN, "expected ')' after method arguments", "close arguments with ')'");
            mc->call_args = args;
            e = mc;
        } else {
            RustExpr *fa = rust_new_expr(RUST_EXPR_FIELD);
            fa->lhs = e;
            strncpy(fa->field_name, mem_name, 63);
            fa->line = mline;
            fa->col = mcol;
            e = fa;
        }
    }
    return e;
}

static RustExpr *rust_parse_unary(RustParser *p) {
    if (p->tk.kind == RUST_TK_BANG || p->tk.kind == RUST_TK_MINUS) {
        RustExpr *u = rust_new_expr(RUST_EXPR_UNARY);
        u->op = p->tk.kind;
        u->line = p->tk.line;
        u->col = p->tk.col;
        rust_next(p);
        u->lhs = rust_parse_unary(p);
        return u;
    }
    return rust_parse_postfix(p);
}

static RustExpr *rust_parse_mul(RustParser *p) {
    RustExpr *lhs = rust_parse_unary(p);
    while (p->tk.kind == RUST_TK_STAR || p->tk.kind == RUST_TK_SLASH) {
        RustExpr *bin = rust_new_expr(RUST_EXPR_BINARY);
        bin->op = p->tk.kind;
        bin->line = p->tk.line;
        bin->col = p->tk.col;
        rust_next(p);
        bin->lhs = lhs;
        bin->rhs = rust_parse_unary(p);
        lhs = bin;
    }
    return lhs;
}

static RustExpr *rust_parse_add(RustParser *p) {
    RustExpr *lhs = rust_parse_mul(p);
    while (p->tk.kind == RUST_TK_PLUS || p->tk.kind == RUST_TK_MINUS) {
        RustExpr *bin = rust_new_expr(RUST_EXPR_BINARY);
        bin->op = p->tk.kind;
        bin->line = p->tk.line;
        bin->col = p->tk.col;
        rust_next(p);
        bin->lhs = lhs;
        bin->rhs = rust_parse_mul(p);
        lhs = bin;
    }
    return lhs;
}

static RustExpr *rust_parse_cmp(RustParser *p) {
    RustExpr *lhs = rust_parse_add(p);
    while (p->tk.kind == RUST_TK_EQ || p->tk.kind == RUST_TK_NE ||
           p->tk.kind == RUST_TK_LT || p->tk.kind == RUST_TK_LE ||
           p->tk.kind == RUST_TK_GT || p->tk.kind == RUST_TK_GE) {
        RustExpr *bin = rust_new_expr(RUST_EXPR_BINARY);
        bin->op = p->tk.kind;
        bin->line = p->tk.line;
        bin->col = p->tk.col;
        rust_next(p);
        bin->lhs = lhs;
        bin->rhs = rust_parse_add(p);
        lhs = bin;
    }
    return lhs;
}

static RustExpr *rust_parse_land(RustParser *p) {
    RustExpr *lhs = rust_parse_cmp(p);
    while (p->tk.kind == RUST_TK_LAND) {
        RustExpr *bin = rust_new_expr(RUST_EXPR_BINARY);
        bin->op = p->tk.kind;
        bin->line = p->tk.line;
        bin->col = p->tk.col;
        rust_next(p);
        bin->lhs = lhs;
        bin->rhs = rust_parse_cmp(p);
        lhs = bin;
    }
    return lhs;
}

static RustExpr *rust_parse_lor(RustParser *p) {
    RustExpr *lhs = rust_parse_land(p);
    while (p->tk.kind == RUST_TK_LOR) {
        RustExpr *bin = rust_new_expr(RUST_EXPR_BINARY);
        bin->op = p->tk.kind;
        bin->line = p->tk.line;
        bin->col = p->tk.col;
        rust_next(p);
        bin->lhs = lhs;
        bin->rhs = rust_parse_land(p);
        lhs = bin;
    }
    return lhs;
}

static RustExpr *rust_parse_expr(RustParser *p) {
    return rust_parse_lor(p);
}

static void rust_append_stmt(RustStmt **head, RustStmt *s) {
    RustStmt *cur;
    if (!*head) {
        *head = s;
        return;
    }
    cur = *head;
    while (cur->next) cur = cur->next;
    cur->next = s;
}

static int rust_next_token_kind_lookahead(const RustParser *p) {
    RustParser probe;
    if (!p) return RUST_TK_EOF;
    probe = *p;
    rust_next(&probe);
    return probe.tk.kind;
}

static int rust_parse_type_name(RustParser *p, char *buf, int buf_len) {
    if (!p || !buf || buf_len <= 0) return 0;
    if (p->tk.kind == RUST_TK_AMP) {
        rust_next(p);
        buf[0] = '&';
        int ok = rust_parse_type_name(p, buf + 1, buf_len - 1);
        return ok;
    }
    if (p->tk.kind == RUST_TK_I32) {
        strncpy(buf, "i32", (size_t)buf_len - 1);
        buf[buf_len - 1] = 0;
        rust_next(p);
        return 1;
    }
    if (p->tk.kind == RUST_TK_F32) {
        strncpy(buf, "f32", (size_t)buf_len - 1);
        buf[buf_len - 1] = 0;
        rust_next(p);
        return 1;
    }
    if (p->tk.kind == RUST_TK_F64) {
        strncpy(buf, "f64", (size_t)buf_len - 1);
        buf[buf_len - 1] = 0;
        rust_next(p);
        return 1;
    }
    if (p->tk.kind == RUST_TK_IDENT) {
        strncpy(buf, p->tk.text, (size_t)buf_len - 1);
        buf[buf_len - 1] = 0;
        rust_next(p);
        return 1;
    }
    return 0;
}

static RustStmt *rust_parse_block(RustParser *p) {
    RustStmt *head = 0;
    if (!rust_expect(p, RUST_TK_LBRACE, "expected '{' to begin block", "add block braces")) return head;
    while (p->tk.kind != RUST_TK_RBRACE && p->tk.kind != RUST_TK_EOF) {
        RustStmt *s = rust_parse_stmt(p);
        if (s) rust_append_stmt(&head, s);
    }
    rust_expect(p, RUST_TK_RBRACE, "expected '}' to end block", "close block opened with '{'");
    return head;
}

static RustStmt *rust_parse_match_stmt(RustParser *p) {
    int line = p->tk.line;
    int col = p->tk.col;
    rust_expect(p, RUST_TK_MATCH, "expected 'match'", "use syntax: match expr { ... }");
    RustStmt *s = rust_new_stmt(RUST_STMT_MATCH, line);
    s->col = col;
    s->match_target = rust_parse_expr(p);
    rust_expect(p, RUST_TK_LBRACE, "expected '{' after match target", "begin match body with '{'");
    RustMatchArm *arm_tail = 0;
    while (p->tk.kind != RUST_TK_RBRACE && p->tk.kind != RUST_TK_EOF) {
        RustMatchArm *arm = (RustMatchArm *)calloc(1, sizeof(RustMatchArm));
        if (!arm) exit(1);
        char first_id[64] = {0};
        strncpy(first_id, p->tk.text, 63);
        rust_next(p);
        if (p->tk.kind == RUST_TK_COLONCOLON) {
            rust_next(p);
            strncpy(arm->enum_name, first_id, 63);
            strncpy(arm->variant_name, p->tk.text, 63);
            rust_next(p);
        } else {
            strncpy(arm->variant_name, first_id, 63);
        }
        if (p->tk.kind == RUST_TK_LPAREN) {
            rust_next(p);
            strncpy(arm->binding_name, p->tk.text, 63);
            rust_next(p);
            rust_expect(p, RUST_TK_RPAREN, "expected ')' after pattern binding", "close pattern with ')'");
        }
        rust_expect(p, RUST_TK_FAT_ARROW, "expected '=>' in match arm", "syntax: Pattern => { ... }");
        if (p->tk.kind == RUST_TK_LBRACE) {
            arm->body_head = rust_parse_block(p);
        } else {
            arm->body_expr = rust_parse_expr(p);
        }
        rust_accept(p, RUST_TK_COMMA);
        if (!s->match_arms) s->match_arms = arm;
        else arm_tail->next = arm;
        arm_tail = arm;
    }
    rust_expect(p, RUST_TK_RBRACE, "expected '}' after match arms", "close match with '}'");
    return s;
}

static RustStmt *rust_parse_stmt(RustParser *p) {
    RustStmt *s;
    int line = p->tk.line;
    int col = p->tk.col;
    while (rust_accept(p, RUST_TK_SEMI)) {
        /* empty statement */
        if (p->tk.kind == RUST_TK_RBRACE || p->tk.kind == RUST_TK_EOF) return 0;
    }
    if (p->tk.kind == RUST_TK_MATCH) {
        s = rust_parse_match_stmt(p);
        rust_accept(p, RUST_TK_SEMI);
        return s;
    }
    if (rust_accept(p, RUST_TK_LET)) {
        s = rust_new_stmt(RUST_STMT_LET, line);
        s->col = col;
        if (p->tk.kind == RUST_TK_IDENT && strcmp(p->tk.text, "mut") == 0) {
            s->is_mut = 1;
            rust_next(p);
        }
        if (p->tk.kind == RUST_TK_IDENT) {
            strncpy(s->name, p->tk.text, 127);
            s->name[127] = 0;
            s->name_line = p->tk.line;
            s->name_col = p->tk.col;
            rust_next(p);
        } else {
            rust_add_diag(p, "RUSTPARSE003", p->tk.line, p->tk.col, "expected identifier after 'let'", "declare variable name");
        }
        if (rust_accept(p, RUST_TK_COLON)) {
            s->has_type_annotation = 1;
            if (!rust_parse_type_name(p, s->type_name, 64)) {
                rust_add_diag(p, "RUSTPARSE004", p->tk.line, p->tk.col, "expected type in let binding", "specify variable type");
            }
        } else {
            s->has_type_annotation = 0;
            strncpy(s->type_name, "i32", 63);
        }
        rust_expect(p, RUST_TK_ASSIGN, "expected '=' in let binding", "initialize let binding with expression");
        s->expr = rust_parse_expr(p);
        rust_expect(p, RUST_TK_SEMI, "expected ';' after let statement", "terminate statement with semicolon");
        return s;
    }
    if (rust_accept(p, RUST_TK_RETURN)) {
        s = rust_new_stmt(RUST_STMT_RETURN, line);
        s->col = col;
        s->expr = rust_parse_expr(p);
        rust_expect(p, RUST_TK_SEMI, "expected ';' after return statement", "terminate return with semicolon");
        return s;
    }
    if (rust_accept(p, RUST_TK_IF)) {
        s = rust_new_stmt(RUST_STMT_IF, line);
        s->col = col;
        s->cond = rust_parse_expr(p);
        s->then_head = rust_parse_block(p);
        if (rust_accept(p, RUST_TK_ELSE)) {
            s->else_head = rust_parse_block(p);
        }
        return s;
    }
    if (rust_accept(p, RUST_TK_WHILE)) {
        s = rust_new_stmt(RUST_STMT_WHILE, line);
        s->col = col;
        s->cond = rust_parse_expr(p);
        s->body_head = rust_parse_block(p);
        return s;
    }
    if (p->tk.kind == RUST_TK_IDENT && rust_next_token_kind_lookahead(p) == RUST_TK_ASSIGN) {
        s = rust_new_stmt(RUST_STMT_ASSIGN, line);
        s->col = col;
        strncpy(s->name, p->tk.text, 127);
        s->name[127] = 0;
        s->name_line = p->tk.line;
        s->name_col = p->tk.col;
        rust_next(p);
        rust_expect(p, RUST_TK_ASSIGN, "expected '=' in assignment statement", "assign to existing mutable local with `name = expr;`");
        s->expr = rust_parse_expr(p);
        rust_expect(p, RUST_TK_SEMI, "expected ';' after assignment statement", "terminate statement with semicolon");
        return s;
    }
    s = rust_new_stmt(RUST_STMT_EXPR, line);
    s->col = col;
    s->expr = rust_parse_expr(p);
    rust_expect(p, RUST_TK_SEMI, "expected ';' after expression statement", "terminate statement with semicolon");
    return s;
}

static RustFunction *rust_parse_function(RustParser *p) {
    RustFunction *fn;
    RustStmt *cur;
    int param_idx;
    if (!rust_expect(p, RUST_TK_FN, "expected 'fn' at top level", "declare functions with 'fn name() -> i32 { ... }'")) return 0;
    fn = (RustFunction *)calloc(1, sizeof(RustFunction));
    if (!fn) exit(1);
    if (p->tk.kind == RUST_TK_IDENT) {
        strncpy(fn->name, p->tk.text, 127);
        fn->name[127] = 0;
        fn->name_line = p->tk.line;
        fn->name_col = p->tk.col;
        rust_next(p);
    } else {
        rust_add_diag(p, "RUSTPARSE005", p->tk.line, p->tk.col, "expected function name", "provide identifier after 'fn'");
        strncpy(fn->name, "<anon>", 127);
    }
    rust_expect(p, RUST_TK_LPAREN, "expected '(' after function name", "write function parameter list");
    while (p->tk.kind != RUST_TK_RPAREN && p->tk.kind != RUST_TK_EOF) {
        if (fn->num_params >= MAX_PARAMS) {
            rust_add_diag(p, "RUSTPARSE008", p->tk.line, p->tk.col, "too many function parameters", "reduce parameter count");
            break;
        }
        param_idx = fn->num_params;
        if (p->tk.kind == RUST_TK_AMP) {
            rust_next(p);
            if (p->tk.kind == RUST_TK_SELF || (p->tk.kind == RUST_TK_IDENT && strcmp(p->tk.text, "self") == 0)) {
                strncpy(fn->param_names[param_idx], "self", 127);
                fn->param_lines[param_idx] = p->tk.line;
                fn->param_cols[param_idx] = p->tk.col;
                rust_next(p);
                strncpy(fn->param_types[param_idx], "&self", 63);
                fn->param_symbol_ids[param_idx] = RUST_SYMBOL_INVALID;
                fn->num_params++;
                if (!rust_accept(p, RUST_TK_COMMA)) break;
                continue;
            }
        }
        if (p->tk.kind == RUST_TK_IDENT) {
            strncpy(fn->param_names[param_idx], p->tk.text, 127);
            fn->param_names[param_idx][127] = 0;
            fn->param_lines[param_idx] = p->tk.line;
            fn->param_cols[param_idx] = p->tk.col;
            rust_next(p);
        } else {
            rust_add_diag(p, "RUSTPARSE009", p->tk.line, p->tk.col, "expected parameter name", "use syntax: name: type");
            break;
        }
        rust_expect(p, RUST_TK_COLON, "expected ':' in parameter", "use syntax: name: type");
        if (!rust_parse_type_name(p, fn->param_types[param_idx], 64)) {
            rust_add_diag(p, "RUSTPARSE010", p->tk.line, p->tk.col, "expected parameter type", "specify valid parameter type");
            strncpy(fn->param_types[param_idx], "i32", 63);
        }
        fn->param_symbol_ids[param_idx] = RUST_SYMBOL_INVALID;
        fn->num_params++;
        if (!rust_accept(p, RUST_TK_COMMA)) break;
    }
    rust_expect(p, RUST_TK_RPAREN, "expected ')' after parameter list", "close parameter list");
    if (rust_accept(p, RUST_TK_ARROW)) {
        fn->has_explicit_ret_type = 1;
        if (!rust_parse_type_name(p, fn->ret_type, 64)) {
            rust_add_diag(p, "RUSTPARSE006", p->tk.line, p->tk.col, "expected return type after '->'", "specify valid return type");
            strncpy(fn->ret_type, "i32", 63);
        }
    } else {
        fn->has_explicit_ret_type = 0;
        strncpy(fn->ret_type, "i32", 63);
    }
    fn->body_head = rust_parse_block(p);
    cur = fn->body_head;
    while (cur) {
        fn->stmt_count++;
        cur = cur->next;
    }
    return fn;
}

static void rust_parse_struct(RustParser *p) {
    rust_expect(p, RUST_TK_STRUCT, "expected 'struct'", "use syntax: struct Name { ... }");
    RustStruct *st = (RustStruct *)calloc(1, sizeof(RustStruct));
    if (!st) exit(1);
    strncpy(st->name, p->tk.text, 63);
    st->name[63] = 0;
    rust_next(p);
    rust_expect(p, RUST_TK_LBRACE, "expected '{' after struct name", "begin struct body with '{'");
    int cur_offset = 0;
    while (p->tk.kind != RUST_TK_RBRACE && p->tk.kind != RUST_TK_EOF) {
        if (p->tk.kind == RUST_TK_PUB) rust_next(p);
        if (p->tk.kind == RUST_TK_IDENT) {
            int fi = st->field_count++;
            strncpy(st->fields[fi].name, p->tk.text, 63);
            rust_next(p);
            rust_expect(p, RUST_TK_COLON, "expected ':' after field name", "specify field type with ':'");
            rust_parse_type_name(p, st->fields[fi].type_name, 64);
            int fsize = (strcmp(st->fields[fi].type_name, "f64") == 0 || st->fields[fi].type_name[0] == '&') ? 8 : 4;
            st->fields[fi].size = fsize;
            st->fields[fi].offset = cur_offset;
            cur_offset += fsize;
            rust_accept(p, RUST_TK_COMMA);
        } else {
            rust_next(p);
        }
    }
    rust_expect(p, RUST_TK_RBRACE, "expected '}' after struct fields", "close struct body with '}'");
    st->size = cur_offset;
    if (st->size % 4 != 0) st->size += 4 - (st->size % 4);
    st->align = 4;
    RustStruct *tail = p->ast.structs;
    if (!tail) {
        p->ast.structs = st;
    } else {
        while (tail->next) tail = tail->next;
        tail->next = st;
    }
    p->ast.struct_count++;
}

static void rust_parse_enum(RustParser *p) {
    rust_expect(p, RUST_TK_ENUM, "expected 'enum'", "use syntax: enum Name { ... }");
    RustEnum *en = (RustEnum *)calloc(1, sizeof(RustEnum));
    if (!en) exit(1);
    strncpy(en->name, p->tk.text, 63);
    en->name[63] = 0;
    rust_next(p);
    rust_expect(p, RUST_TK_LBRACE, "expected '{' after enum name", "begin enum body with '{'");
    while (p->tk.kind != RUST_TK_RBRACE && p->tk.kind != RUST_TK_EOF) {
        if (p->tk.kind == RUST_TK_PUB) rust_next(p);
        if (p->tk.kind == RUST_TK_IDENT) {
            int vi = en->variant_count++;
            strncpy(en->variants[vi].name, p->tk.text, 63);
            en->variants[vi].tag = vi;
            rust_next(p);
            if (p->tk.kind == RUST_TK_LPAREN) {
                rust_next(p);
                rust_parse_type_name(p, en->variants[vi].payload_type, 64);
                en->variants[vi].payload_size = 4;
                rust_expect(p, RUST_TK_RPAREN, "expected ')' after variant payload", "close variant payload with ')'");
            } else {
                en->variants[vi].payload_type[0] = 0;
                en->variants[vi].payload_size = 0;
            }
            rust_accept(p, RUST_TK_COMMA);
        } else {
            rust_next(p);
        }
    }
    rust_expect(p, RUST_TK_RBRACE, "expected '}' after enum variants", "close enum body with '}'");
    en->size = 16; /* 4B tag + 4B pad + 8B payload */
    en->align = 8;
    RustEnum *tail = p->ast.enums;
    if (!tail) {
        p->ast.enums = en;
    } else {
        while (tail->next) tail = tail->next;
        tail->next = en;
    }
    p->ast.enum_count++;
}

static void rust_parse_impl(RustParser *p) {
    rust_expect(p, RUST_TK_IMPL, "expected 'impl'", "use syntax: impl TypeName { ... }");
    char type_name[64];
    strncpy(type_name, p->tk.text, 63);
    type_name[63] = 0;
    rust_next(p);
    rust_expect(p, RUST_TK_LBRACE, "expected '{' after impl type name", "begin impl block with '{'");
    while (p->tk.kind != RUST_TK_RBRACE && p->tk.kind != RUST_TK_EOF) {
        if (p->tk.kind == RUST_TK_PUB) rust_next(p);
        if (p->tk.kind == RUST_TK_FN) {
            RustFunction *fn = rust_parse_function(p);
            if (fn) {
                char mangled[128];
                snprintf(mangled, sizeof(mangled), "%.62s_%.62s", type_name, fn->name);
                strncpy(fn->name, mangled, 127);
                if (fn->num_params > 0 && strcmp(fn->param_names[0], "self") == 0) {
                    snprintf(fn->param_types[0], 64, "&%.62s", type_name);
                }
                RustFunction *tail = p->ast.functions;
                if (!tail) {
                    p->ast.functions = fn;
                } else {
                    while (tail->next) tail = tail->next;
                    tail->next = fn;
                }
                p->ast.function_count++;
            }
        } else {
            rust_next(p);
        }
    }
    rust_expect(p, RUST_TK_RBRACE, "expected '}' to close impl block", "close impl block with '}'");
}

static RustAst *rust_parse_program_internal(RustParser *p) {
    RustFunction *tail = p->ast.functions;
    while (tail && tail->next) tail = tail->next;
    rust_next(p);
    while (p->tk.kind != RUST_TK_EOF) {
        if (p->tk.kind == RUST_TK_PUB) {
            rust_next(p);
        }
        if (p->tk.kind == RUST_TK_STRUCT) {
            rust_parse_struct(p);
            continue;
        }
        if (p->tk.kind == RUST_TK_ENUM) {
            rust_parse_enum(p);
            continue;
        }
        if (p->tk.kind == RUST_TK_IMPL) {
            rust_parse_impl(p);
            tail = p->ast.functions;
            while (tail && tail->next) tail = tail->next;
            continue;
        }
        if (p->tk.kind == RUST_TK_FN) {
            RustFunction *fn = rust_parse_function(p);
            if (!fn) break;
            if (!p->ast.functions) p->ast.functions = fn;
            else tail->next = fn;
            tail = fn;
            p->ast.function_count++;
            continue;
        }
        rust_add_diag(p, "RUSTPARSE007", p->tk.line, p->tk.col, "expected top-level item", "v2 frontend accepts fn, struct, enum, and impl");
        rust_next(p);
    }
    return &p->ast;
}

static void rust_dump_expr(FILE *out, RustExpr *e, int indent) {
    int i;
    for (i = 0; i < indent; i++) fprintf(out, " ");
    if (!e) {
        fprintf(out, "Expr <null>\n");
        return;
    }
    if (e->kind == RUST_EXPR_IDENT) fprintf(out, "Expr Ident %s\n", e->text);
    else if (e->kind == RUST_EXPR_NUM) fprintf(out, "Expr Num %lld\n", e->num);
    else if (e->kind == RUST_EXPR_BOOL) fprintf(out, "Expr Bool %s\n", e->bool_val ? "true" : "false");
    else if (e->kind == RUST_EXPR_FLIT) fprintf(out, "Expr Float %f\n", e->f_val);
    else if (e->kind == RUST_EXPR_CALL) {
        int ai;
        fprintf(out, "Expr Call %s argc=%d\n", e->call_callee, e->call_arg_count);
        for (ai = 0; ai < e->call_arg_count; ai++) {
            rust_dump_expr(out, e->call_args[ai], indent + 2);
        }
    }
    else if (e->kind == RUST_EXPR_UNARY) {
        fprintf(out, "Expr Unary op=%d\n", e->op);
        rust_dump_expr(out, e->lhs, indent + 2);
    }
    else if (e->kind == RUST_EXPR_FIELD) {
        fprintf(out, "Expr Field .%s\n", e->field_name);
        rust_dump_expr(out, e->lhs, indent + 2);
    }
    else if (e->kind == RUST_EXPR_METHOD_CALL) {
        int ai;
        fprintf(out, "Expr MethodCall .%s argc=%d\n", e->field_name, e->call_arg_count);
        rust_dump_expr(out, e->lhs, indent + 2);
        for (ai = 0; ai < e->call_arg_count; ai++) {
            rust_dump_expr(out, e->call_args[ai], indent + 2);
        }
    }
    else if (e->kind == RUST_EXPR_STRUCT_LIT) {
        int fi;
        fprintf(out, "Expr StructLit %s fields=%d\n", e->struct_name, e->struct_field_count);
        for (fi = 0; fi < e->struct_field_count; fi++) {
            for (i = 0; i < indent + 2; i++) fprintf(out, " ");
            fprintf(out, "Field %s:\n", e->struct_field_names[fi]);
            rust_dump_expr(out, e->struct_field_exprs[fi], indent + 4);
        }
    }
    else if (e->kind == RUST_EXPR_ENUM_CONSTRUCT) {
        fprintf(out, "Expr EnumConstruct %s::%s\n", e->enum_name, e->variant_name);
        if (e->enum_payload) rust_dump_expr(out, e->enum_payload, indent + 2);
    }
    else {
        fprintf(out, "Expr Binary op=%d\n", e->op);
        rust_dump_expr(out, e->lhs, indent + 2);
        rust_dump_expr(out, e->rhs, indent + 2);
    }
}

static void rust_dump_stmt(FILE *out, RustStmt *s, int indent) {
    int i;
    while (s) {
        for (i = 0; i < indent; i++) fprintf(out, " ");
        if (s->kind == RUST_STMT_LET) {
            fprintf(out, "Stmt Let%s %s : %s\n", s->is_mut ? " mut" : "", s->name, s->type_name);
            rust_dump_expr(out, s->expr, indent + 2);
        } else if (s->kind == RUST_STMT_ASSIGN) {
            fprintf(out, "Stmt Assign %s\n", s->name);
            rust_dump_expr(out, s->expr, indent + 2);
        } else if (s->kind == RUST_STMT_RETURN) {
            fprintf(out, "Stmt Return\n");
            rust_dump_expr(out, s->expr, indent + 2);
        } else if (s->kind == RUST_STMT_IF) {
            fprintf(out, "Stmt If\n");
            for (i = 0; i < indent + 2; i++) fprintf(out, " ");
            fprintf(out, "Cond\n");
            rust_dump_expr(out, s->cond, indent + 4);
            for (i = 0; i < indent + 2; i++) fprintf(out, " ");
            fprintf(out, "Then\n");
            rust_dump_stmt(out, s->then_head, indent + 4);
            if (s->else_head) {
                for (i = 0; i < indent + 2; i++) fprintf(out, " ");
                fprintf(out, "Else\n");
                rust_dump_stmt(out, s->else_head, indent + 4);
            }
        } else if (s->kind == RUST_STMT_WHILE) {
            fprintf(out, "Stmt While\n");
            for (i = 0; i < indent + 2; i++) fprintf(out, " ");
            fprintf(out, "Cond\n");
            rust_dump_expr(out, s->cond, indent + 4);
            for (i = 0; i < indent + 2; i++) fprintf(out, " ");
            fprintf(out, "Body\n");
            rust_dump_stmt(out, s->body_head, indent + 4);
        } else if (s->kind == RUST_STMT_MATCH) {
            fprintf(out, "Stmt Match\n");
            rust_dump_expr(out, s->match_target, indent + 2);
            RustMatchArm *arm = s->match_arms;
            while (arm) {
                for (i = 0; i < indent + 2; i++) fprintf(out, " ");
                fprintf(out, "Arm %s::%s(%s) =>\n", arm->enum_name, arm->variant_name, arm->binding_name);
                if (arm->body_head) rust_dump_stmt(out, arm->body_head, indent + 4);
                if (arm->body_expr) rust_dump_expr(out, arm->body_expr, indent + 4);
                arm = arm->next;
            }
        } else {
            fprintf(out, "Stmt Expr\n");
            rust_dump_expr(out, s->expr, indent + 2);
        }
        s = s->next;
    }
}

static void rust_dump_ast(FILE *out, RustAst *ast) {
    RustFunction *fn = ast->functions;
    int pi;
    fprintf(out, "RustAst v1\n");
    fprintf(out, "Functions %d\n", ast->function_count);
    while (fn) {
        fprintf(out, "Function %s -> %s\n", fn->name, fn->ret_type[0] ? fn->ret_type : "i32");
        for (pi = 0; pi < fn->num_params; pi++) {
            fprintf(out, "  Param %s : %s\n", fn->param_names[pi], fn->param_types[pi][0] ? fn->param_types[pi] : "i32");
        }
        rust_dump_stmt(out, fn->body_head, 2);
        fn = fn->next;
    }
}

static void rust_dump_symbol_id(FILE *out, RustSymbolId id) {
    if (id == RUST_SYMBOL_INVALID) fprintf(out, "invalid");
    else fprintf(out, "%u", id);
}

typedef enum RustDumpNameMode {
    RUST_DUMP_NAME_UNQUOTED = 0,
    RUST_DUMP_NAME_QUOTED = 1
} RustDumpNameMode;

#define RUST_DUMP_NAME_MAX_BYTES 80

static void rust_append_text(char *buf, int cap, int *len, const char *text) {
    int i = 0;
    if (!buf || cap <= 0 || !len || !text) return;
    while (text[i] != '\0' && *len < cap - 1) {
        buf[*len] = text[i];
        (*len)++;
        i++;
    }
    buf[*len] = '\0';
}

static void rust_append_char(char *buf, int cap, int *len, char ch) {
    if (!buf || cap <= 0 || !len) return;
    if (*len >= cap - 1) return;
    buf[*len] = ch;
    (*len)++;
    buf[*len] = '\0';
}

static void rust_append_escaped_name(char *buf, int cap, int *len, const char *name, RustDumpNameMode mode) {
    int i;
    int emitted = 0;
    int raw_len;
    char tmp[32];
    (void)mode;
    if (!name) {
        rust_append_text(buf, cap, len, "<missing>");
        return;
    }
    raw_len = (int)strlen(name);
    for (i = 0; name[i] != '\0'; i++) {
        unsigned char c = (unsigned char)name[i];
        if (emitted >= RUST_DUMP_NAME_MAX_BYTES) {
            sprintf(tmp, "...(len=%d)", raw_len);
            rust_append_text(buf, cap, len, tmp);
            return;
        }
        if (c == '\n') {
            rust_append_text(buf, cap, len, "\\n"); emitted += 2;
        } else if (c == '\r') {
            rust_append_text(buf, cap, len, "\\r"); emitted += 2;
        } else if (c == '\t') {
            rust_append_text(buf, cap, len, "\\t"); emitted += 2;
        } else if (c == '\\') {
            rust_append_text(buf, cap, len, "\\\\"); emitted += 2;
        } else if (c == '"') {
            rust_append_text(buf, cap, len, "\\\""); emitted += 2;
        } else if (c < 0x20 || c == 0x7f) {
            sprintf(tmp, "\\x%02X", c);
            rust_append_text(buf, cap, len, tmp); emitted += 4;
        } else {
            rust_append_char(buf, cap, len, (char)c); emitted++;
        }
    }
}

static void rust_format_ident_message(char *buf, int cap, const char *prefix, const char *name, const char *suffix) {
    int len = 0;
    if (!buf || cap <= 0) return;
    buf[0] = '\0';
    rust_append_text(buf, cap, &len, prefix);
    rust_append_char(buf, cap, &len, '`');
    rust_append_escaped_name(buf, cap, &len, name, RUST_DUMP_NAME_UNQUOTED);
    rust_append_char(buf, cap, &len, '`');
    rust_append_text(buf, cap, &len, suffix);
}

static void rust_dump_name(FILE *out, const char *name, RustDumpNameMode mode) {
    size_t raw_len;
    size_t emitted;
    size_t i;
    (void)mode;
    if (!out) return;
    if (!name) {
        fputs("<missing>", out);
        return;
    }
    raw_len = strlen(name);
    emitted = 0;
    for (i = 0; name[i] != '\0'; i++) {
        unsigned char c = (unsigned char)name[i];
        if (emitted >= RUST_DUMP_NAME_MAX_BYTES) {
            fprintf(out, "...(len=%zu)", raw_len);
            return;
        }
        if (c == '\n') {
            fputs("\\n", out); emitted += 2;
        } else if (c == '\r') {
            fputs("\\r", out); emitted += 2;
        } else if (c == '\t') {
            fputs("\\t", out); emitted += 2;
        } else if (c == '\\') {
            fputs("\\\\", out); emitted += 2;
        } else if (c == '"') {
            fputs("\\\"", out); emitted += 2;
        } else if (c < 0x20 || c == 0x7f) {
            fprintf(out, "\\x%02X", c); emitted += 4;
        } else {
            fputc((int)c, out); emitted++;
        }
    }
}

static void rust_dump_expr_with_symbols(FILE *out, RustExpr *e, int indent) {
    int i;
    for (i = 0; i < indent; i++) fprintf(out, " ");
    if (!e) {
        fprintf(out, "Expr <null>\n");
        return;
    }
    if (e->kind == RUST_EXPR_IDENT) {
        fputs("Ident name=\"", out);
        rust_dump_name(out, e->text, RUST_DUMP_NAME_QUOTED);
        fputs("\" symbol=", out);
        rust_dump_symbol_id(out, e->symbol_id);
        fprintf(out, "\n");
    } else if (e->kind == RUST_EXPR_CALL) {
        int ai;
        fputs("Call callee=\"", out);
        rust_dump_name(out, e->call_callee, RUST_DUMP_NAME_QUOTED);
        fputs("\" symbol=", out);
        rust_dump_symbol_id(out, e->call_callee_symbol_id);
        fprintf(out, " argc=%d\n", e->call_arg_count);
        for (ai = 0; ai < e->call_arg_count; ai++) {
            rust_dump_expr_with_symbols(out, e->call_args[ai], indent + 2);
        }
    } else if (e->kind == RUST_EXPR_UNARY) {
        fprintf(out, "Unary op=%d\n", e->op);
        rust_dump_expr_with_symbols(out, e->lhs, indent + 2);
    } else if (e->kind == RUST_EXPR_FIELD) {
        fprintf(out, "Field .%s\n", e->field_name);
        rust_dump_expr_with_symbols(out, e->lhs, indent + 2);
    } else if (e->kind == RUST_EXPR_METHOD_CALL) {
        int ai;
        fprintf(out, "MethodCall .%s argc=%d\n", e->field_name, e->call_arg_count);
        rust_dump_expr_with_symbols(out, e->lhs, indent + 2);
        for (ai = 0; ai < e->call_arg_count; ai++) {
            rust_dump_expr_with_symbols(out, e->call_args[ai], indent + 2);
        }
    } else if (e->kind == RUST_EXPR_STRUCT_LIT) {
        int fi;
        fprintf(out, "StructLit %s fields=%d\n", e->struct_name, e->struct_field_count);
        for (fi = 0; fi < e->struct_field_count; fi++) {
            rust_dump_expr_with_symbols(out, e->struct_field_exprs[fi], indent + 2);
        }
    } else if (e->kind == RUST_EXPR_ENUM_CONSTRUCT) {
        fprintf(out, "EnumConstruct %s::%s\n", e->enum_name, e->variant_name);
        if (e->enum_payload) rust_dump_expr_with_symbols(out, e->enum_payload, indent + 2);
    } else if (e->kind == RUST_EXPR_NUM) {
        fprintf(out, "Int %lld\n", e->num);
    } else if (e->kind == RUST_EXPR_FLIT) {
        fprintf(out, "Float %f\n", e->f_val);
    } else if (e->kind == RUST_EXPR_BOOL) {
        fprintf(out, "Bool %s\n", e->bool_val ? "true" : "false");
    } else {
        fprintf(out, "Binary op=%d\n", e->op);
        rust_dump_expr_with_symbols(out, e->lhs, indent + 2);
        rust_dump_expr_with_symbols(out, e->rhs, indent + 2);
    }
}

static void rust_dump_stmt_with_symbols(FILE *out, RustStmt *s, int indent) {
    int i;
    while (s) {
        for (i = 0; i < indent; i++) fprintf(out, " ");
        if (s->kind == RUST_STMT_LET) {
            fputs(s->is_mut ? "LetMut name=\"" : "Let name=\"", out);
            rust_dump_name(out, s->name, RUST_DUMP_NAME_QUOTED);
            fputs("\" symbol=", out);
            rust_dump_symbol_id(out, s->symbol_id);
            fprintf(out, "\n");
            rust_dump_expr_with_symbols(out, s->expr, indent + 2);
        } else if (s->kind == RUST_STMT_ASSIGN) {
            fputs("Assign name=\"", out);
            rust_dump_name(out, s->name, RUST_DUMP_NAME_QUOTED);
            fputs("\" symbol=", out);
            rust_dump_symbol_id(out, s->symbol_id);
            fprintf(out, "\n");
            rust_dump_expr_with_symbols(out, s->expr, indent + 2);
        } else if (s->kind == RUST_STMT_RETURN) {
            fprintf(out, "Return\n");
            rust_dump_expr_with_symbols(out, s->expr, indent + 2);
        } else if (s->kind == RUST_STMT_IF) {
            fprintf(out, "If\n");
            for (i = 0; i < indent + 2; i++) fprintf(out, " ");
            fprintf(out, "Cond\n");
            rust_dump_expr_with_symbols(out, s->cond, indent + 4);
            for (i = 0; i < indent + 2; i++) fprintf(out, " ");
            fprintf(out, "Then\n");
            rust_dump_stmt_with_symbols(out, s->then_head, indent + 4);
            if (s->else_head) {
                for (i = 0; i < indent + 2; i++) fprintf(out, " ");
                fprintf(out, "Else\n");
                rust_dump_stmt_with_symbols(out, s->else_head, indent + 4);
            }
        } else if (s->kind == RUST_STMT_WHILE) {
            fprintf(out, "While\n");
            for (i = 0; i < indent + 2; i++) fprintf(out, " ");
            fprintf(out, "Cond\n");
            rust_dump_expr_with_symbols(out, s->cond, indent + 4);
            for (i = 0; i < indent + 2; i++) fprintf(out, " ");
            fprintf(out, "Body\n");
            rust_dump_stmt_with_symbols(out, s->body_head, indent + 4);
        } else if (s->kind == RUST_STMT_MATCH) {
            fprintf(out, "Match\n");
            rust_dump_expr_with_symbols(out, s->match_target, indent + 2);
            RustMatchArm *arm = s->match_arms;
            while (arm) {
                for (i = 0; i < indent + 2; i++) fprintf(out, " ");
                fprintf(out, "Arm %s::%s binding=\"%s\" symbol=", arm->enum_name, arm->variant_name, arm->binding_name);
                rust_dump_symbol_id(out, arm->binding_symbol_id);
                fprintf(out, "\n");
                if (arm->body_head) rust_dump_stmt_with_symbols(out, arm->body_head, indent + 4);
                if (arm->body_expr) rust_dump_expr_with_symbols(out, arm->body_expr, indent + 4);
                arm = arm->next;
            }
        } else {
            fprintf(out, "ExprStmt\n");
            rust_dump_expr_with_symbols(out, s->expr, indent + 2);
        }
        s = s->next;
    }
}

static void rust_dump_ast_with_symbols(FILE *out, RustAst *ast) {
    RustFunction *fn = ast->functions;
    int pi;
    fprintf(out, "RustAstSymbols v1\n");
    while (fn) {
        fputs("Function name=\"", out);
        rust_dump_name(out, fn->name, RUST_DUMP_NAME_QUOTED);
        fputs("\" symbol=", out);
        rust_dump_symbol_id(out, fn->symbol_id);
        fprintf(out, " return=%s\n", fn->ret_type[0] ? fn->ret_type : "i32");
        for (pi = 0; pi < fn->num_params; pi++) {
            fputs("  Param name=\"", out);
            rust_dump_name(out, fn->param_names[pi], RUST_DUMP_NAME_QUOTED);
            fputs("\" symbol=", out);
            rust_dump_symbol_id(out, fn->param_symbol_ids[pi]);
            fprintf(out, "\n");
        }
        fprintf(out, "  Block\n");
        rust_dump_stmt_with_symbols(out, fn->body_head, 4);
        fn = fn->next;
    }
}

static const char *rust_symbol_kind_name(RustSymbolKind kind) {
    if (kind == RUST_SYMBOL_FUNCTION) return "function";
    if (kind == RUST_SYMBOL_PARAM) return "param";
    if (kind == RUST_SYMBOL_LOCAL) return "local";
    return "unknown";
}

static void rust_dump_symbol_table(const RustResolveContext *ctx) {
    int i;
    if (!ctx || !ctx->symbols) return;
    for (i = 0; i < ctx->symbol_count; i++) {
        const RustSymbol *sym = &ctx->symbols[i];
        const char *fname = ctx->filename ? ctx->filename : "<unknown>";
        printf("symbol %u %s ", sym->id, rust_symbol_kind_name(sym->kind));
        rust_dump_name(stdout, sym->name ? sym->name : "<anon>", RUST_DUMP_NAME_UNQUOTED);
        printf(" %s:%d:%d scope=%u\n", fname, sym->line, sym->col, sym->scope_depth);
    }
}

static void rust_print_diag(const char *filename, RustDiag *d) {
    FILE *out = stderr;
    if (!d) return;
    if (d->kind == 1) {
        fprintf(out, "note: %s\n", d->message);
        fprintf(out, "  --> %s:%d:%d\n", filename, d->line, d->col);
        return;
    }
    fprintf(out, "error[%s]: %s\n", d->code, d->message);
    fprintf(out, "  --> %s:%d:%d\n", filename, d->line, d->col);
}

static void rust_print_diags(const char *filename, RustDiag *diags, int count) {
    int i = 0;
    while (i < count) {
        RustDiag *d = &diags[i];
        if (d->kind == 1) {
            rust_print_diag(filename, d);
            i++;
            continue;
        }
        rust_print_diag(filename, d);
        i++;
        while (i < count && diags[i].kind == 1) {
            rust_print_diag(filename, &diags[i]);
            i++;
        }
        if (d->hint[0]) {
            fprintf(stderr, "  hint: %s\n", d->hint);
        }
    }
}

typedef struct RustBinding {
    const char *name;
    RustSymbolId symbol_id;
    int line;
    int col;
} RustBinding;

typedef struct RustScope {
    RustBinding *bindings;
    int binding_count;
    int binding_capacity;
} RustScope;

typedef struct RustResolver {
    RustResolveContext *ctx;
    RustScope *scopes;
    int scope_count;
    int scope_capacity;
    RustSymbolId next_symbol_id;
} RustResolver;

static int rust_resolver_add_diag(RustResolveContext *ctx, const char *code, int line, int col, const char *msg, const char *hint) {
    RustDiag *d;
    if (!ctx || !ctx->diags || !ctx->num_diags) return 0;
    if (*(ctx->num_diags) >= ctx->max_diags) return 0;
    d = &ctx->diags[*(ctx->num_diags)];
    d->kind = 0;
    strncpy(d->code, code, 31); d->code[31] = 0;
    d->line = line;
    d->col = col;
    strncpy(d->message, msg, 255); d->message[255] = 0;
    if (hint) {
        strncpy(d->hint, hint, 255); d->hint[255] = 0;
    } else {
        d->hint[0] = 0;
    }
    (*(ctx->num_diags))++;
    ctx->had_error = 1;
    return 1;
}

static int rust_resolver_add_note(RustResolveContext *ctx, int line, int col, const char *msg) {
    RustDiag *d;
    if (!ctx || !ctx->diags || !ctx->num_diags) return 0;
    if (*(ctx->num_diags) >= ctx->max_diags) return 0;
    d = &ctx->diags[*(ctx->num_diags)];
    d->kind = 1;
    d->code[0] = 0;
    d->line = line;
    d->col = col;
    strncpy(d->message, msg, 255); d->message[255] = 0;
    d->hint[0] = 0;
    (*(ctx->num_diags))++;
    return 1;
}

static int rust_typecheck_add_diag(RustTypecheckContext *ctx, const char *code, int line, int col, const char *msg, const char *hint) {
    RustDiag *d;
    if (!ctx || !ctx->diags || !ctx->num_diags) return 0;
    if (*(ctx->num_diags) >= ctx->max_diags) return 0;
    d = &ctx->diags[*(ctx->num_diags)];
    d->kind = 0;
    strncpy(d->code, code, 31); d->code[31] = 0;
    d->line = line;
    d->col = col;
    strncpy(d->message, msg, 255); d->message[255] = 0;
    if (hint) {
        strncpy(d->hint, hint, 255); d->hint[255] = 0;
    } else {
        d->hint[0] = 0;
    }
    (*(ctx->num_diags))++;
    ctx->had_error = 1;
    return 1;
}

static int rust_lower_add_diag(RustLowerContext *ctx, int line, int col, const char *msg, const char *hint) {
    RustDiag *d;
    if (!ctx || !ctx->diags || !ctx->num_diags) return 0;
    if (*(ctx->num_diags) >= ctx->max_diags) return 0;
    d = &ctx->diags[*(ctx->num_diags)];
    d->kind = 0;
    strncpy(d->code, "RUST-LOWER-E9999", 31); d->code[31] = 0;
    d->line = line;
    d->col = col;
    strncpy(d->message, msg, 255); d->message[255] = 0;
    if (hint) {
        strncpy(d->hint, hint, 255); d->hint[255] = 0;
    } else {
        d->hint[0] = 0;
    }
    (*(ctx->num_diags))++;
    ctx->had_error = 1;
    return 1;
}

static const char *rust_type_name(RustTypeKind ty);

static RustTypeKind rust_type_from_symbol(RustTypecheckContext *ctx, RustSymbolId id, int line, int col) {
    if (id == RUST_SYMBOL_INVALID) {
        rust_typecheck_add_diag(ctx, "RUST-TYPE-E9999", line, col, "unresolved symbol reached typechecker", "resolver must succeed before typecheck");
        return RUST_TYPE_ERROR;
    }
    if (!ctx->symbol_types || id >= (RustSymbolId)ctx->symbol_types_len) {
        rust_typecheck_add_diag(ctx, "RUST-TYPE-E9999", line, col, "missing symbol type information in typechecker", "resolver/typecheck contract broken");
        return RUST_TYPE_ERROR;
    }
    return (RustTypeKind)ctx->symbol_types[id];
}

static const RustSymbol *rust_type_find_symbol(RustTypecheckContext *ctx, RustSymbolId id) {
    int i;
    if (!ctx || !ctx->symbols || id == RUST_SYMBOL_INVALID) return 0;
    for (i = 0; i < ctx->symbol_count; i++) {
        if (ctx->symbols[i].id == id) return &ctx->symbols[i];
    }
    return 0;
}

static RustFunction *rust_find_function_by_symbol_id(RustAst *ast, RustSymbolId id) {
    RustFunction *fn;
    if (!ast || id == RUST_SYMBOL_INVALID) return 0;
    fn = ast->functions;
    while (fn) {
        if (fn->symbol_id == id) return fn;
        fn = fn->next;
    }
    return 0;
}

static void rust_type_assign_symbol(RustTypecheckContext *ctx, RustSymbolId id, RustTypeKind ty, int line, int col) {
    if (id == RUST_SYMBOL_INVALID) {
        rust_typecheck_add_diag(ctx, "RUST-TYPE-E9999", line, col, "unresolved symbol reached typechecker", "resolver must succeed before typecheck");
        return;
    }
    if (!ctx->symbol_types || id >= (RustSymbolId)ctx->symbol_types_len) {
        rust_typecheck_add_diag(ctx, "RUST-TYPE-E9999", line, col, "missing symbol type information in typechecker", "resolver/typecheck contract broken");
        return;
    }
    ctx->symbol_types[id] = (int)ty;
}

static void rust_type_report_expected(RustTypecheckContext *ctx, const char *code, int line, int col, RustTypeKind expected, RustTypeKind got, const char *hint_prefix) {
    char msg[256];
    int n = 0;
    msg[0] = '\0';
    n += snprintf(msg + n, sizeof(msg) - (size_t)n, "expected `%s`, found `%s`", rust_type_name(expected), rust_type_name(got));
    if (hint_prefix && hint_prefix[0]) {
        rust_typecheck_add_diag(ctx, code, line, col, msg, hint_prefix);
    } else {
        rust_typecheck_add_diag(ctx, code, line, col, msg, 0);
    }
}

static void rust_type_report_missing_return(RustTypecheckContext *ctx, const char *fn_name, int line, int col) {
    char msg[256];
    rust_format_ident_message(msg, 256, "missing return from function ", fn_name, "");
    rust_typecheck_add_diag(ctx, "RUST-TYPE-E0004", line, col, msg, "add a return expression on all control-flow paths");
}

static int rust_resolver_grow(void **items, int *cap, int elem_size) {
    int old = *cap;
    int next = old ? old * 2 : 8;
    void *mem;
    if (next < old) return 0;
    mem = realloc(*items, (size_t)next * (size_t)elem_size);
    if (!mem) return 0;
    *items = mem;
    *cap = next;
    return 1;
}

static int rust_resolver_push_scope(RustResolver *r) {
    RustScope *s;
    if (r->scope_count == r->scope_capacity) {
        if (!rust_resolver_grow((void **)&r->scopes, &r->scope_capacity, (int)sizeof(RustScope))) return 0;
    }
    s = &r->scopes[r->scope_count++];
    s->bindings = 0;
    s->binding_count = 0;
    s->binding_capacity = 0;
    return 1;
}

static void rust_resolver_pop_scope(RustResolver *r) {
    RustScope *s;
    if (!r || r->scope_count <= 0) return;
    s = &r->scopes[r->scope_count - 1];
    free(s->bindings);
    r->scope_count--;
}

static RustBinding *rust_find_current_scope(RustResolver *r, const char *name) {
    RustScope *s;
    int i;
    if (!r || r->scope_count <= 0 || !name) return 0;
    s = &r->scopes[r->scope_count - 1];
    for (i = 0; i < s->binding_count; i++) {
        if (strcmp(s->bindings[i].name, name) == 0) return &s->bindings[i];
    }
    return 0;
}

static RustBinding *rust_find_visible(RustResolver *r, const char *name) {
    int si;
    if (!r || !name) return 0;
    for (si = r->scope_count - 1; si >= 0; si--) {
        RustScope *s = &r->scopes[si];
        int i;
        for (i = 0; i < s->binding_count; i++) {
            if (strcmp(s->bindings[i].name, name) == 0) return &s->bindings[i];
        }
    }
    return 0;
}

static RustSymbolId rust_add_symbol(RustResolver *r, RustSymbolKind kind, const char *name, int line, int col) {
    RustResolveContext *ctx = r->ctx;
    RustSymbol *sym;
    RustSymbolId id;
    if (ctx->symbol_count == ctx->symbol_capacity) {
        if (!rust_resolver_grow((void **)&ctx->symbols, &ctx->symbol_capacity, (int)sizeof(RustSymbol))) {
            rust_resolver_add_diag(ctx, "RUST-E9999", line, col, "out of memory while creating symbol", "try simplifying the source file");
            return RUST_SYMBOL_INVALID;
        }
    }
    id = r->next_symbol_id++;
    sym = &ctx->symbols[ctx->symbol_count++];
    sym->id = id;
    sym->kind = kind;
    sym->name = name;
    sym->line = line;
    sym->col = col;
    sym->scope_depth = (unsigned)((r->scope_count > 0) ? (r->scope_count - 1) : 0);
    return id;
}

static RustSymbolId rust_declare(RustResolver *r, RustSymbolKind kind, const char *name, int line, int col) {
    RustScope *scope;
    RustBinding *b;
    RustBinding *exists;
    RustSymbolId id;
    char msg[256];
    if (!r || !name || !name[0]) return RUST_SYMBOL_INVALID;
    if (r->scope_count == 0) {
        if (!rust_resolver_push_scope(r)) {
            rust_resolver_add_diag(r->ctx, "RUST-E9999", line, col, "out of memory while creating scope", "try simplifying the source file");
            return RUST_SYMBOL_INVALID;
        }
    }
    exists = rust_find_current_scope(r, name);
    if (exists) {
        rust_format_ident_message(msg, 256, "duplicate binding ", name, " in the same scope");
        rust_resolver_add_diag(r->ctx, "RUST-E0001", line, col, msg, "rename this binding or remove the previous declaration");
        if (exists->line > 0 && exists->col > 0) {
            rust_resolver_add_note(r->ctx, exists->line, exists->col, "previous binding declared here");
        }
        return RUST_SYMBOL_INVALID;
    }
    scope = &r->scopes[r->scope_count - 1];
    if (scope->binding_count == scope->binding_capacity) {
        if (!rust_resolver_grow((void **)&scope->bindings, &scope->binding_capacity, (int)sizeof(RustBinding))) {
            rust_resolver_add_diag(r->ctx, "RUST-E9999", line, col, "out of memory while declaring binding", "try simplifying this scope");
            return RUST_SYMBOL_INVALID;
        }
    }
    id = rust_add_symbol(r, kind, name, line, col);
    if (id == RUST_SYMBOL_INVALID) return id;
    b = &scope->bindings[scope->binding_count++];
    b->name = name;
    b->symbol_id = id;
    b->line = line;
    b->col = col;
    return id;
}

static RustSymbolId rust_use_name(RustResolver *r, const char *name, int line, int col) {
    RustBinding *b = rust_find_visible(r, name);
    char msg[256];
    if (!b) {
        rust_format_ident_message(msg, 256, "cannot find name ", name, " in this scope");
        rust_resolver_add_diag(r->ctx, "RUST-E0002", line, col, msg, "declare the binding before using it");
        return RUST_SYMBOL_INVALID;
    }
    return b->symbol_id;
}

static void rust_resolve_expr(RustResolver *r, RustExpr *e) {
    if (!e) return;
    if (e->kind == RUST_EXPR_IDENT) {
        e->symbol_id = rust_use_name(r, e->text, e->line, e->col);
        return;
    }
    if (e->kind == RUST_EXPR_CALL) {
        int ai;
        e->call_callee_symbol_id = rust_use_name(r, e->call_callee, e->line, e->col);
        for (ai = 0; ai < e->call_arg_count; ai++) {
            rust_resolve_expr(r, e->call_args[ai]);
        }
        return;
    }
    if (e->kind == RUST_EXPR_UNARY) {
        rust_resolve_expr(r, e->lhs);
        return;
    }
    if (e->kind == RUST_EXPR_BINARY) {
        rust_resolve_expr(r, e->lhs);
        rust_resolve_expr(r, e->rhs);
        return;
    }
    if (e->kind == RUST_EXPR_FIELD) {
        rust_resolve_expr(r, e->lhs);
        return;
    }
    if (e->kind == RUST_EXPR_METHOD_CALL) {
        int ai;
        rust_resolve_expr(r, e->lhs);
        for (ai = 0; ai < e->call_arg_count; ai++) {
            rust_resolve_expr(r, e->call_args[ai]);
        }
        return;
    }
    if (e->kind == RUST_EXPR_STRUCT_LIT) {
        int fi;
        for (fi = 0; fi < e->struct_field_count; fi++) {
            rust_resolve_expr(r, e->struct_field_exprs[fi]);
        }
        return;
    }
    if (e->kind == RUST_EXPR_ENUM_CONSTRUCT) {
        if (e->enum_payload) {
            rust_resolve_expr(r, e->enum_payload);
        }
        return;
    }
}

static void rust_resolve_stmt_list_in_new_scope(RustResolver *r, RustStmt *s);
static void rust_typecheck_stmt_list(RustTypecheckContext *ctx, RustStmt *s, RustTypeKind fn_ret);
static RustTypeKind rust_typecheck_expr(RustTypecheckContext *ctx, RustExpr *e);
static RustFlowKind rust_typecheck_stmt_list_flow(RustTypecheckContext *ctx, RustStmt *s);
static RustFlowKind rust_typecheck_stmt_flow(RustTypecheckContext *ctx, RustStmt *s);

static int rust_stmt_list_symbol_is_mut_local(const RustStmt *s, RustSymbolId symbol_id) {
    while (s) {
        if (s->kind == RUST_STMT_LET && s->symbol_id == symbol_id) return s->is_mut ? 1 : 0;
        if (s->kind == RUST_STMT_IF) {
            if (rust_stmt_list_symbol_is_mut_local(s->then_head, symbol_id)) return 1;
            if (rust_stmt_list_symbol_is_mut_local(s->else_head, symbol_id)) return 1;
        } else if (s->kind == RUST_STMT_WHILE) {
            if (rust_stmt_list_symbol_is_mut_local(s->body_head, symbol_id)) return 1;
        } else if (s->kind == RUST_STMT_MATCH) {
            RustMatchArm *arm = s->match_arms;
            while (arm) {
                if (rust_stmt_list_symbol_is_mut_local(arm->body_head, symbol_id)) return 1;
                arm = arm->next;
            }
        }
        s = s->next;
    }
    return 0;
}

static int rust_ast_symbol_is_mut_local(const RustAst *ast, RustSymbolId symbol_id) {
    const RustFunction *fn;
    if (!ast || symbol_id == RUST_SYMBOL_INVALID) return 0;
    fn = ast->functions;
    while (fn) {
        if (rust_stmt_list_symbol_is_mut_local(fn->body_head, symbol_id)) return 1;
        fn = fn->next;
    }
    return 0;
}

static const char *rust_type_name(RustTypeKind ty) {
    if (ty == RUST_TYPE_I32) return "i32";
    if (ty == RUST_TYPE_BOOL) return "bool";
    if (ty == RUST_TYPE_F32) return "f32";
    if (ty == RUST_TYPE_F64) return "f64";
    if (ty == RUST_TYPE_PTR) return "&";
    if (ty == RUST_TYPE_STRUCT) return "struct";
    if (ty == RUST_TYPE_ENUM) return "enum";
    return "<error>";
}

static RustTypeKind rust_parse_type_kind_name_ast(const RustAst *ast, const char *name) {
    if (!name || !name[0]) return RUST_TYPE_I32;
    if (strcmp(name, "i32") == 0) return RUST_TYPE_I32;
    if (strcmp(name, "bool") == 0) return RUST_TYPE_BOOL;
    if (strcmp(name, "f32") == 0) return RUST_TYPE_F32;
    if (strcmp(name, "f64") == 0) return RUST_TYPE_F64;
    if (name[0] == '&') return RUST_TYPE_PTR;
    if (ast && rust_find_enum(ast, name)) return RUST_TYPE_ENUM;
    if (ast && rust_find_struct(ast, name)) return RUST_TYPE_STRUCT;
    return RUST_TYPE_STRUCT;
}

static RustTypeKind rust_parse_type_kind_name(const char *name) {
    return rust_parse_type_kind_name_ast(NULL, name);
}

static int rust_is_cmp_op(int op) {
    return op == RUST_TK_EQ || op == RUST_TK_NE ||
           op == RUST_TK_LT || op == RUST_TK_LE ||
           op == RUST_TK_GT || op == RUST_TK_GE;
}

static int rust_is_logic_op(int op) {
    return op == RUST_TK_LAND || op == RUST_TK_LOR;
}

static void rust_resolve_stmt_list_no_new_scope(RustResolver *r, RustStmt *s);

static void rust_resolve_stmt(RustResolver *r, RustStmt *s) {
    if (!s) return;
    if (s->kind == RUST_STMT_LET) {
        /* Resolve initializer first so let x = x + 1 binds outer x. */
        rust_resolve_expr(r, s->expr);
        s->symbol_id = rust_declare(r, RUST_SYMBOL_LOCAL, s->name, s->name_line, s->name_col);
        return;
    }
    if (s->kind == RUST_STMT_RETURN || s->kind == RUST_STMT_EXPR) {
        rust_resolve_expr(r, s->expr);
        return;
    }
    if (s->kind == RUST_STMT_ASSIGN) {
        RustSymbolId target = rust_use_name(r, s->name, s->name_line, s->name_col);
        s->symbol_id = target;
        rust_resolve_expr(r, s->expr);
        if (target != RUST_SYMBOL_INVALID && !rust_ast_symbol_is_mut_local(r->ctx->ast, target)) {
            char msg[256];
            snprintf(msg, sizeof(msg), "cannot assign to immutable binding `%s`", s->name[0] ? s->name : "<unknown>");
            rust_resolver_add_diag(r->ctx, "RUST-E0003", s->name_line, s->name_col, msg, "declare with `let mut`, for example: `let mut x: i32 = 0;`");
        }
        return;
    }
    if (s->kind == RUST_STMT_IF) {
        rust_resolve_expr(r, s->cond);
        rust_resolve_stmt_list_in_new_scope(r, s->then_head);
        if (s->else_head) rust_resolve_stmt_list_in_new_scope(r, s->else_head);
        return;
    }
    if (s->kind == RUST_STMT_WHILE) {
        rust_resolve_expr(r, s->cond);
        rust_resolve_stmt_list_in_new_scope(r, s->body_head);
        return;
    }
    if (s->kind == RUST_STMT_MATCH) {
        RustMatchArm *arm;
        rust_resolve_expr(r, s->match_target);
        arm = s->match_arms;
        while (arm) {
            if (!rust_resolver_push_scope(r)) {
                rust_resolver_add_diag(r->ctx, "RUST-E9999", s->line, s->col, "out of memory while entering match arm scope", "try simplifying match arms");
            } else {
                if (arm->binding_name[0]) {
                    arm->binding_symbol_id = rust_declare(r, RUST_SYMBOL_LOCAL, arm->binding_name, s->line, s->col);
                }
                if (arm->body_head) {
                    rust_resolve_stmt_list_no_new_scope(r, arm->body_head);
                }
                if (arm->body_expr) {
                    rust_resolve_expr(r, arm->body_expr);
                }
                rust_resolver_pop_scope(r);
            }
            arm = arm->next;
        }
        return;
    }
}

static void rust_resolve_stmt_list_no_new_scope(RustResolver *r, RustStmt *s) {
    while (s) {
        rust_resolve_stmt(r, s);
        s = s->next;
    }
}

static void rust_resolve_stmt_list_in_new_scope(RustResolver *r, RustStmt *s) {
    if (!rust_resolver_push_scope(r)) {
        rust_resolver_add_diag(r->ctx, "RUST-E9999", 0, 0, "out of memory while entering block scope", "try simplifying nested blocks");
        rust_resolve_stmt_list_no_new_scope(r, s);
        return;
    }
    rust_resolve_stmt_list_no_new_scope(r, s);
    rust_resolver_pop_scope(r);
}

int rust_resolve_names(RustResolveContext *ctx) {
    RustResolver r;
    RustFunction *fn;
    if (!ctx || !ctx->ast) return 1;
    ctx->had_error = 0;
    memset(&r, 0, sizeof(r));
    r.ctx = ctx;
    r.next_symbol_id = 1;
    if (!rust_resolver_push_scope(&r)) return 1;

    /* Pass 1: declare top-level function names. */
    fn = ctx->ast->functions;
    while (fn) {
        fn->symbol_id = rust_declare(&r, RUST_SYMBOL_FUNCTION, fn->name, fn->name_line, fn->name_col);
        fn = fn->next;
    }

    /* Pass 2: resolve function bodies with function-local scope. */
    fn = ctx->ast->functions;
    while (fn) {
        int pi;
        if (!rust_resolver_push_scope(&r)) {
            rust_resolver_add_diag(ctx, "RUST-E9999", fn->name_line, fn->name_col, "out of memory while entering function scope", "try simplifying function body");
            rust_resolve_stmt_list_no_new_scope(&r, fn->body_head);
        } else {
            for (pi = 0; pi < fn->num_params; pi++) {
                fn->param_symbol_ids[pi] = rust_declare(&r, RUST_SYMBOL_PARAM, fn->param_names[pi], fn->param_lines[pi], fn->param_cols[pi]);
            }
            rust_resolve_stmt_list_no_new_scope(&r, fn->body_head);
            rust_resolver_pop_scope(&r);
        }
        fn = fn->next;
    }

    while (r.scope_count > 0) rust_resolver_pop_scope(&r);
    free(r.scopes);
    return ctx->had_error ? 1 : 0;
}

int rust_typecheck(RustTypecheckContext *ctx) {
    RustFunction *fn;
    if (!ctx || !ctx->ast) return 1;
    ctx->had_error = 0;
    if (!ctx->symbol_types || ctx->symbol_types_len <= 0) {
        rust_typecheck_add_diag(ctx, "RUST-TYPE-E9999", 0, 0, "typechecker missing symbol type table", "resolver/typecheck contract broken");
        return 1;
    }
    fn = ctx->ast->functions;
    while (fn) {
        int pi;
        RustTypeKind fn_ret = rust_parse_type_kind_name_ast(ctx->ast, fn->ret_type);
        if (ctx->strict_function_signatures && !fn->has_explicit_ret_type) {
            char msg[256];
            snprintf(msg, sizeof(msg), "function `%s` requires explicit return type in strict signature mode", fn->name[0] ? fn->name : "<anon>");
            rust_typecheck_add_diag(ctx, "RUST-TYPE-E0015", fn->name_line, fn->name_col, msg, "add `-> i32` or `-> bool`, for example: `fn name(...) -> i32 { ... }`");
        }
        if (fn->symbol_id == RUST_SYMBOL_INVALID) {
            rust_typecheck_add_diag(ctx, "RUST-TYPE-E9999", fn->name_line, fn->name_col, "unresolved symbol reached typechecker", "resolver must succeed before typecheck");
            ctx->had_error = 1;
        }
        for (pi = 0; pi < fn->num_params; pi++) {
            if (fn->param_symbol_ids[pi] == RUST_SYMBOL_INVALID) {
                rust_typecheck_add_diag(ctx, "RUST-TYPE-E9999", fn->param_lines[pi], fn->param_cols[pi], "unresolved symbol reached typechecker", "resolver must succeed before typecheck");
                ctx->had_error = 1;
            } else {
                RustTypeKind pty = rust_parse_type_kind_name_ast(ctx->ast, fn->param_types[pi]);
                if (pty == RUST_TYPE_ERROR) {
                    rust_typecheck_add_diag(ctx, "RUST-TYPE-E9999", fn->param_lines[pi], fn->param_cols[pi], "unsupported parameter type reached typechecker", "v1 supports only i32, bool, f32, and f64 parameters");
                    ctx->had_error = 1;
                } else {
                    rust_type_assign_symbol(ctx, fn->param_symbol_ids[pi], pty, fn->param_lines[pi], fn->param_cols[pi]);
                }
            }
        }
        if (fn_ret == RUST_TYPE_ERROR) {
            rust_typecheck_add_diag(ctx, "RUST-TYPE-E9999", fn->name_line, fn->name_col, "unsupported function return type reached typechecker", "v1 supports only i32, bool, f32, and f64");
            fn_ret = RUST_TYPE_ERROR;
        }
        rust_typecheck_stmt_list(ctx, fn->body_head, fn_ret);
        if (fn_ret == RUST_TYPE_I32 || fn_ret == RUST_TYPE_F32 || fn_ret == RUST_TYPE_F64) {
            RustFlowKind flow = rust_typecheck_stmt_list_flow(ctx, fn->body_head);
            if (flow != RUST_FLOW_ALWAYS_RETURNS) {
                rust_type_report_missing_return(ctx, fn->name, fn->name_line, fn->name_col);
            }
        }
        (void)fn_ret;
        fn = fn->next;
    }
    return ctx->had_error ? 1 : 0;
}

static RustTypeKind rust_typecheck_expr(RustTypecheckContext *ctx, RustExpr *e) {
    if (!ctx || !e) return RUST_TYPE_ERROR;
    if (e->kind == RUST_EXPR_NUM) return RUST_TYPE_I32;
    if (e->kind == RUST_EXPR_FLIT) return (RustTypeKind)e->num;
    if (e->kind == RUST_EXPR_BOOL) return RUST_TYPE_BOOL;
    if (e->kind == RUST_EXPR_FIELD) {
        rust_typecheck_expr(ctx, e->lhs);
        return RUST_TYPE_I32;
    }
    if (e->kind == RUST_EXPR_METHOD_CALL) {
        rust_typecheck_expr(ctx, e->lhs);
        int ai;
        for (ai = 0; ai < e->call_arg_count; ai++) {
            rust_typecheck_expr(ctx, e->call_args[ai]);
        }
        return RUST_TYPE_I32;
    }
    if (e->kind == RUST_EXPR_STRUCT_LIT) {
        int fi;
        for (fi = 0; fi < e->struct_field_count; fi++) {
            rust_typecheck_expr(ctx, e->struct_field_exprs[fi]);
        }
        return RUST_TYPE_STRUCT;
    }
    if (e->kind == RUST_EXPR_ENUM_CONSTRUCT) {
        if (e->enum_payload) {
            rust_typecheck_expr(ctx, e->enum_payload);
        }
        return RUST_TYPE_ENUM;
    }
    if (e->kind == RUST_EXPR_IDENT) {
        return rust_type_from_symbol(ctx, e->symbol_id, e->line, e->col);
    } else if (e->kind == RUST_EXPR_UNARY) {
        RustTypeKind ut = rust_typecheck_expr(ctx, e->lhs);
        if (e->op == RUST_TK_MINUS) {
            if (ut == RUST_TYPE_ERROR) return RUST_TYPE_ERROR;
            if (ut != RUST_TYPE_I32 && ut != RUST_TYPE_F64) {
                rust_typecheck_add_diag(ctx, "RUST-TYPE-E0010", e->line, e->col, "negation operand must be numeric (`i32` or `f64`)", "use a numeric expression with `-`");
                return RUST_TYPE_ERROR;
            }
            return ut;
        }
        if (e->op == RUST_TK_BANG) {
            if (ut == RUST_TYPE_ERROR) return RUST_TYPE_ERROR;
            if (ut != RUST_TYPE_BOOL) {
                rust_typecheck_add_diag(ctx, "RUST-TYPE-E0009", e->line, e->col, "logical not operand must be `bool`", "use a bool expression with `!`");
                return RUST_TYPE_ERROR;
            }
            return RUST_TYPE_BOOL;
        }
        return RUST_TYPE_ERROR;
    } else if (e->kind == RUST_EXPR_CALL) {
        const RustSymbol *callee_sym;
        RustFunction *callee_fn;
        int ai;
        if (e->call_callee_symbol_id == RUST_SYMBOL_INVALID) return RUST_TYPE_ERROR;
        callee_sym = rust_type_find_symbol(ctx, e->call_callee_symbol_id);
        if (!callee_sym) {
            rust_typecheck_add_diag(ctx, "RUST-TYPE-E9999", e->line, e->col, "missing callee symbol in typechecker", "resolver/typecheck contract broken");
            return RUST_TYPE_ERROR;
        }
        if (callee_sym->kind != RUST_SYMBOL_FUNCTION) {
            char msg[256];
            rust_format_ident_message(msg, 256, "called value ", e->call_callee, " is not a function");
            rust_typecheck_add_diag(ctx, "RUST-TYPE-E0005", e->line, e->col, msg, "call expressions require a function name");
            for (ai = 0; ai < e->call_arg_count; ai++) {
                rust_typecheck_expr(ctx, e->call_args[ai]);
            }
            return RUST_TYPE_ERROR;
        }
        callee_fn = rust_find_function_by_symbol_id(ctx->ast, e->call_callee_symbol_id);
        if (!callee_fn) {
            rust_typecheck_add_diag(ctx, "RUST-TYPE-E9999", e->line, e->col, "callee function metadata missing", "resolver/typecheck contract broken");
            return RUST_TYPE_ERROR;
        }
        if (e->call_arg_count != callee_fn->num_params) {
            char msg[256];
            snprintf(msg, sizeof(msg), "function `%s` expects %d %s but found %d",
                     e->call_callee, callee_fn->num_params,
                     (callee_fn->num_params == 1) ? "argument" : "arguments",
                     e->call_arg_count);
            rust_typecheck_add_diag(ctx, "RUST-TYPE-E0006", e->line, e->col, msg, "pass the expected number of arguments");
        }
        for (ai = 0; ai < e->call_arg_count; ai++) {
            RustTypeKind aty = rust_typecheck_expr(ctx, e->call_args[ai]);
            RustTypeKind pty = (ai < callee_fn->num_params) ? rust_parse_type_kind_name_ast(ctx->ast, callee_fn->param_types[ai]) : RUST_TYPE_ERROR;
            if (ai < callee_fn->num_params && pty == RUST_TYPE_ERROR) {
                rust_typecheck_add_diag(ctx, "RUST-TYPE-E9999", e->line, e->col, "unsupported parameter type reached typechecker", "v1 supports only i32, bool, f32, and f64 parameters");
            } else if (ai < callee_fn->num_params && aty != RUST_TYPE_ERROR && aty != pty) {
                char msg[256];
                snprintf(msg, sizeof(msg),
                         "argument %d to function `%s` has mismatched type: expected `%s`, found `%s`",
                         ai + 1, e->call_callee, rust_type_name(pty), rust_type_name(aty));
                rust_typecheck_add_diag(ctx, "RUST-TYPE-E0007", e->line, e->col, msg, "pass an argument with the declared parameter type");
            }
        }
        return rust_parse_type_kind_name_ast(ctx->ast, callee_fn->ret_type);
    } else if (e->kind == RUST_EXPR_BINARY) {
        RustTypeKind lt = rust_typecheck_expr(ctx, e->lhs);
        RustTypeKind rt = rust_typecheck_expr(ctx, e->rhs);
        if (lt == RUST_TYPE_ERROR || rt == RUST_TYPE_ERROR) return RUST_TYPE_ERROR;
        if (rust_is_logic_op(e->op)) {
            if (lt != RUST_TYPE_BOOL || rt != RUST_TYPE_BOOL) {
                char msg[256];
                snprintf(msg, sizeof(msg),
                         "logical operands must be `bool`: left is `%s`, right is `%s`",
                         rust_type_name(lt), rust_type_name(rt));
                rust_typecheck_add_diag(ctx, "RUST-TYPE-E0010", e->line, e->col, msg, "use bool expressions with logical operators");
                return RUST_TYPE_ERROR;
            }
            return RUST_TYPE_BOOL;
        } else if (rust_is_cmp_op(e->op)) {
            if (lt == RUST_TYPE_F32 || lt == RUST_TYPE_F64 || rt == RUST_TYPE_F32 || rt == RUST_TYPE_F64) {
                if (lt != rt) {
                    char msg[256];
                    snprintf(msg, sizeof(msg),
                             "comparison operands must be of matching type: left is `%s`, right is `%s`",
                             rust_type_name(lt), rust_type_name(rt));
                    rust_typecheck_add_diag(ctx, "RUST-TYPE-E0008", e->line, e->col, msg, "compare matching types");
                    return RUST_TYPE_ERROR;
                }
            } else {
                if (lt != RUST_TYPE_I32 || rt != RUST_TYPE_I32) {
                    char msg[256];
                    snprintf(msg, sizeof(msg),
                             "comparison operands must be `i32`: left is `%s`, right is `%s`",
                             rust_type_name(lt), rust_type_name(rt));
                    rust_typecheck_add_diag(ctx, "RUST-TYPE-E0008", e->line, e->col, msg, "compare integer expressions");
                    return RUST_TYPE_ERROR;
                }
            }
            return RUST_TYPE_BOOL;
        } else {
            if (lt == RUST_TYPE_F32 || lt == RUST_TYPE_F64 || rt == RUST_TYPE_F32 || rt == RUST_TYPE_F64) {
                if (lt != rt) {
                    char msg[256];
                    snprintf(msg, sizeof(msg),
                             "arithmetic operands must match: left is `%s`, right is `%s`",
                             rust_type_name(lt), rust_type_name(rt));
                    rust_typecheck_add_diag(ctx, "RUST-TYPE-E0001", e->line, e->col, msg, "ensure types match");
                    return RUST_TYPE_ERROR;
                }
                return lt;
            }
            if (lt != RUST_TYPE_I32) {
                rust_type_report_expected(ctx, "RUST-TYPE-E0001", e->line, e->col, RUST_TYPE_I32, lt, "use i32 operands for arithmetic expressions");
                return RUST_TYPE_ERROR;
            }
            if (rt != RUST_TYPE_I32) {
                rust_type_report_expected(ctx, "RUST-TYPE-E0001", e->line, e->col, RUST_TYPE_I32, rt, "use i32 operands for arithmetic expressions");
                return RUST_TYPE_ERROR;
            }
            return RUST_TYPE_I32;
        }
    }
    return RUST_TYPE_ERROR;
}

static void rust_typecheck_stmt_list(RustTypecheckContext *ctx, RustStmt *s, RustTypeKind fn_ret) {
    while (s) {
        if (s->kind == RUST_STMT_LET) {
            RustTypeKind init_ty;
            RustTypeKind decl_ty;
            if (ctx->strict_let_annotations && !s->has_type_annotation) {
                char msg[256];
                snprintf(msg, sizeof(msg), "let binding `%s` requires explicit type annotation in strict mode", s->name[0] ? s->name : "<unknown>");
                rust_typecheck_add_diag(ctx, "RUST-TYPE-E0014", s->line, s->col, msg, "add `: i32` or `: f32`, for example: `let x: i32 = 1;`");
            }
            if (s->symbol_id == RUST_SYMBOL_INVALID) {
                rust_typecheck_add_diag(ctx, "RUST-TYPE-E9999", s->name_line, s->name_col, "unresolved symbol reached typechecker", "resolver must succeed before typecheck");
                ctx->had_error = 1;
            }
            init_ty = rust_typecheck_expr(ctx, s->expr);
            if (s->has_type_annotation) {
                decl_ty = rust_parse_type_kind_name_ast(ctx->ast, s->type_name);
                if (decl_ty == RUST_TYPE_ERROR) {
                    rust_typecheck_add_diag(ctx, "RUST-TYPE-E9999", s->line, s->col, "unsupported let annotation type reached typechecker", "v1 supports only i32, bool, f32, and f64");
                } else if (init_ty != RUST_TYPE_ERROR && init_ty != decl_ty) {
                    char msg[256];
                    snprintf(msg, sizeof(msg), "let initializer type mismatch: expected `%s`, found `%s`", rust_type_name(decl_ty), rust_type_name(init_ty));
                    rust_typecheck_add_diag(ctx, "RUST-TYPE-E0013", s->line, s->col, msg, "make initializer match annotation, e.g. `let x: f32 = 1.0;`");
                }
            } else {
                decl_ty = init_ty;
            }
            if (decl_ty != RUST_TYPE_ERROR) {
                rust_type_assign_symbol(ctx, s->symbol_id, decl_ty, s->name_line, s->name_col);
            }
        } else if (s->kind == RUST_STMT_ASSIGN) {
            RustTypeKind target_ty;
            RustTypeKind expr_ty;
            if (s->symbol_id == RUST_SYMBOL_INVALID) {
                rust_typecheck_add_diag(ctx, "RUST-TYPE-E9999", s->name_line, s->name_col, "unresolved assignment target reached typechecker", "resolver must succeed before typecheck");
                ctx->had_error = 1;
                s = s->next;
                continue;
            }
            if (!rust_ast_symbol_is_mut_local(ctx->ast, s->symbol_id)) {
                char msg[256];
                snprintf(msg, sizeof(msg), "cannot assign to immutable binding `%s`", s->name[0] ? s->name : "<unknown>");
                rust_typecheck_add_diag(ctx, "RUST-TYPE-E0011", s->name_line, s->name_col, msg, "declare the binding with `let mut`");
            }
            target_ty = rust_type_from_symbol(ctx, s->symbol_id, s->name_line, s->name_col);
            expr_ty = rust_typecheck_expr(ctx, s->expr);
            if (target_ty != RUST_TYPE_ERROR && expr_ty != RUST_TYPE_ERROR && target_ty != expr_ty) {
                char msg[256];
                snprintf(msg, sizeof(msg), "assignment type mismatch: expected `%s`, found `%s`", rust_type_name(target_ty), rust_type_name(expr_ty));
                rust_typecheck_add_diag(ctx, "RUST-TYPE-E0012", s->line, s->col, msg, "assign a value with the same type as the binding");
            }
        } else if (s->kind == RUST_STMT_RETURN || s->kind == RUST_STMT_EXPR) {
            RustTypeKind rt = rust_typecheck_expr(ctx, s->expr);
            if (s->kind == RUST_STMT_RETURN && rt != RUST_TYPE_ERROR && rt != fn_ret) {
                char msg[256];
                snprintf(msg, sizeof(msg), "return type mismatch: expected `%s`, found `%s`", rust_type_name(fn_ret), rust_type_name(rt));
                rust_typecheck_add_diag(ctx, "RUST-TYPE-E0003", s->line, s->col, msg, "return an expression matching the function return type");
            }
        } else if (s->kind == RUST_STMT_IF) {
            RustTypeKind ct = rust_typecheck_expr(ctx, s->cond);
            if (ct != RUST_TYPE_ERROR && ct != RUST_TYPE_BOOL) {
                rust_type_report_expected(ctx, "RUST-TYPE-E0002", s->line, s->col, RUST_TYPE_BOOL, ct, "use a bool expression for condition");
            }
            rust_typecheck_stmt_list(ctx, s->then_head, fn_ret);
            rust_typecheck_stmt_list(ctx, s->else_head, fn_ret);
        } else if (s->kind == RUST_STMT_WHILE) {
            RustTypeKind ct = rust_typecheck_expr(ctx, s->cond);
            if (ct != RUST_TYPE_ERROR && ct != RUST_TYPE_BOOL) {
                rust_type_report_expected(ctx, "RUST-TYPE-E0002", s->line, s->col, RUST_TYPE_BOOL, ct, "use a bool expression for condition");
            }
            rust_typecheck_stmt_list(ctx, s->body_head, fn_ret);
        } else if (s->kind == RUST_STMT_MATCH) {
            rust_typecheck_expr(ctx, s->match_target);
            RustMatchArm *arm = s->match_arms;
            while (arm) {
                if (arm->binding_symbol_id != RUST_SYMBOL_INVALID) {
                    RustTypeKind pty = RUST_TYPE_I32;
                    const RustEnum *ren = rust_find_enum(ctx->ast, arm->enum_name);
                    if (ren) {
                        int vi;
                        for (vi = 0; vi < ren->variant_count; vi++) {
                            if (strcmp(ren->variants[vi].name, arm->variant_name) == 0) {
                                pty = rust_parse_type_kind_name_ast(ctx->ast, ren->variants[vi].payload_type);
                                break;
                            }
                        }
                    }
                    rust_type_assign_symbol(ctx, arm->binding_symbol_id, pty, s->line, s->col);
                }
                if (arm->body_head) {
                    rust_typecheck_stmt_list(ctx, arm->body_head, fn_ret);
                }
                if (arm->body_expr) {
                    rust_typecheck_expr(ctx, arm->body_expr);
                }
                arm = arm->next;
            }
        }
        s = s->next;
    }
}

static RustFlowKind rust_typecheck_stmt_flow(RustTypecheckContext *ctx, RustStmt *s) {
    (void)ctx;
    if (!s) return RUST_FLOW_MAY_CONTINUE;
    if (s->kind == RUST_STMT_RETURN) return RUST_FLOW_ALWAYS_RETURNS;
    if (s->kind == RUST_STMT_IF) {
        if (!s->else_head) return RUST_FLOW_MAY_CONTINUE;
        if (rust_typecheck_stmt_list_flow(ctx, s->then_head) == RUST_FLOW_ALWAYS_RETURNS &&
            rust_typecheck_stmt_list_flow(ctx, s->else_head) == RUST_FLOW_ALWAYS_RETURNS) {
            return RUST_FLOW_ALWAYS_RETURNS;
        }
        return RUST_FLOW_MAY_CONTINUE;
    }
    if (s->kind == RUST_STMT_WHILE) {
        return RUST_FLOW_MAY_CONTINUE;
    }
    if (s->kind == RUST_STMT_MATCH) {
        RustMatchArm *arm = s->match_arms;
        if (!arm) return RUST_FLOW_MAY_CONTINUE;
        while (arm) {
            if (rust_typecheck_stmt_list_flow(ctx, arm->body_head) != RUST_FLOW_ALWAYS_RETURNS) {
                return RUST_FLOW_MAY_CONTINUE;
            }
            arm = arm->next;
        }
        return RUST_FLOW_ALWAYS_RETURNS;
    }
    return RUST_FLOW_MAY_CONTINUE;
}

static RustFlowKind rust_typecheck_stmt_list_flow(RustTypecheckContext *ctx, RustStmt *s) {
    while (s) {
        RustFlowKind fk = rust_typecheck_stmt_flow(ctx, s);
        if (fk == RUST_FLOW_ALWAYS_RETURNS) return RUST_FLOW_ALWAYS_RETURNS;
        s = s->next;
    }
    return RUST_FLOW_MAY_CONTINUE;
}

static void rust_lower_indent(int indent) {
    int i;
    for (i = 0; i < indent; i++) fputc(' ', stdout);
}

static const char *rust_lower_bin_name(int op) {
    if (op == RUST_TK_PLUS) return "add";
    if (op == RUST_TK_MINUS) return "sub";
    if (op == RUST_TK_STAR) return "mul";
    if (op == RUST_TK_SLASH) return "div";
    if (op == RUST_TK_EQ) return "eq";
    if (op == RUST_TK_NE) return "ne";
    if (op == RUST_TK_LT) return "lt";
    if (op == RUST_TK_LE) return "le";
    if (op == RUST_TK_GT) return "gt";
    if (op == RUST_TK_GE) return "ge";
    if (op == RUST_TK_LAND) return "and";
    if (op == RUST_TK_LOR) return "or";
    return 0;
}

static void rust_lower_dump_expr(RustLowerContext *ctx, RustExpr *e) {
    int ai;
    const char *op_name;
    if (!ctx || !e) {
        fputs("(error)", stdout);
        return;
    }
    if (e->kind == RUST_EXPR_NUM) {
        printf("(const %lld)", e->num);
        return;
    }
    if (e->kind == RUST_EXPR_BOOL) {
        printf("(bool %s)", e->bool_val ? "true" : "false");
        return;
    }
    if (e->kind == RUST_EXPR_IDENT) {
        fputs("(load ", stdout);
        rust_dump_name(stdout, e->text, RUST_DUMP_NAME_UNQUOTED);
        fputc(')', stdout);
        return;
    }
    if (e->kind == RUST_EXPR_UNARY) {
        if (e->op == RUST_TK_BANG) {
            fputs("(not ", stdout);
            rust_lower_dump_expr(ctx, e->lhs);
            fputc(')', stdout);
            return;
        }
        rust_lower_add_diag(ctx, e->line, e->col, "unsupported unary operator in Rust lowering", "this unary operator is not supported by the current lowering pass");
        fputs("(error)", stdout);
        return;
    }
    if (e->kind == RUST_EXPR_BINARY) {
        op_name = rust_lower_bin_name(e->op);
        if (!op_name) {
            rust_lower_add_diag(ctx, e->line, e->col, "unsupported binary operator in Rust lowering", "this binary operator is not supported by the current lowering pass");
            fputs("(error)", stdout);
            return;
        }
        printf("(%s ", op_name);
        rust_lower_dump_expr(ctx, e->lhs);
        fputc(' ', stdout);
        rust_lower_dump_expr(ctx, e->rhs);
        fputc(')', stdout);
        return;
    }
    if (e->kind == RUST_EXPR_CALL) {
        fputs("(call ", stdout);
        rust_dump_name(stdout, e->call_callee, RUST_DUMP_NAME_UNQUOTED);
        for (ai = 0; ai < e->call_arg_count; ai++) {
            fputc(' ', stdout);
            rust_lower_dump_expr(ctx, e->call_args[ai]);
        }
        fputc(')', stdout);
        return;
    }
    if (e->kind == RUST_EXPR_FIELD) {
        fputs("(field ", stdout);
        rust_lower_dump_expr(ctx, e->lhs);
        printf(" %s)", e->field_name);
        return;
    }
    if (e->kind == RUST_EXPR_METHOD_CALL) {
        int ai;
        fputs("(method-call ", stdout);
        rust_lower_dump_expr(ctx, e->lhs);
        printf(" %s", e->field_name);
        for (ai = 0; ai < e->call_arg_count; ai++) {
            fputc(' ', stdout);
            rust_lower_dump_expr(ctx, e->call_args[ai]);
        }
        fputc(')', stdout);
        return;
    }
    if (e->kind == RUST_EXPR_STRUCT_LIT) {
        printf("(struct %s)", e->struct_name);
        return;
    }
    if (e->kind == RUST_EXPR_ENUM_CONSTRUCT) {
        printf("(enum %s::%s)", e->enum_name, e->variant_name);
        return;
    }
    rust_lower_add_diag(ctx, e->line, e->col, "unsupported expression reached Rust lowering", "this expression is not supported by the current lowering pass");
    fputs("(error)", stdout);
}

static void rust_lower_dump_stmt_list(RustLowerContext *ctx, RustStmt *st, int indent) {
    while (st) {
        if (st->kind == RUST_STMT_LET) {
            if (!st->expr) {
                rust_lower_add_diag(ctx, st->line, st->col, "unsupported let without initializer in lowering", "v1 lowering expects initialized locals");
            } else {
                rust_lower_indent(indent);
                fputs("let ", stdout);
                rust_dump_name(stdout, st->name, RUST_DUMP_NAME_UNQUOTED);
                fputs(" <- ", stdout);
                rust_lower_dump_expr(ctx, st->expr);
                fputc('\n', stdout);
            }
        } else if (st->kind == RUST_STMT_ASSIGN) {
            rust_lower_indent(indent);
            fputs("set ", stdout);
            rust_dump_name(stdout, st->name, RUST_DUMP_NAME_UNQUOTED);
            fputs(" <- ", stdout);
            rust_lower_dump_expr(ctx, st->expr);
            fputc('\n', stdout);
        } else if (st->kind == RUST_STMT_RETURN) {
            if (!st->expr) {
                rust_lower_add_diag(ctx, st->line, st->col, "unsupported bare return in lowering", "return an i32 expression");
            } else {
                rust_lower_indent(indent);
                fputs("ret ", stdout);
                rust_lower_dump_expr(ctx, st->expr);
                fputc('\n', stdout);
            }
        } else if (st->kind == RUST_STMT_EXPR) {
            rust_lower_indent(indent);
            fputs("eval ", stdout);
            rust_lower_dump_expr(ctx, st->expr);
            fputc('\n', stdout);
        } else if (st->kind == RUST_STMT_IF) {
            rust_lower_indent(indent);
            fputs("if ", stdout);
            rust_lower_dump_expr(ctx, st->cond);
            fputc('\n', stdout);
            rust_lower_indent(indent);
            fputs("then\n", stdout);
            rust_lower_dump_stmt_list(ctx, st->then_head, indent + 2);
            if (st->else_head) {
                rust_lower_indent(indent);
                fputs("else\n", stdout);
                rust_lower_dump_stmt_list(ctx, st->else_head, indent + 2);
            }
            rust_lower_indent(indent);
            fputs("end\n", stdout);
        } else if (st->kind == RUST_STMT_WHILE) {
            rust_lower_indent(indent);
            fputs("while ", stdout);
            rust_lower_dump_expr(ctx, st->cond);
            fputc('\n', stdout);
            rust_lower_indent(indent);
            fputs("do\n", stdout);
            rust_lower_dump_stmt_list(ctx, st->body_head, indent + 2);
            rust_lower_indent(indent);
            fputs("end\n", stdout);
        } else if (st->kind == RUST_STMT_MATCH) {
            rust_lower_indent(indent);
            fputs("match ", stdout);
            rust_lower_dump_expr(ctx, st->match_target);
            fputc('\n', stdout);
        } else if (ctx->dump_ir) {
            rust_lower_add_diag(ctx, st->line, st->col, "unsupported statement reached lowering", "typecheck should gate unsupported forms");
        }
        st = st->next;
    }
}

static int rust_lower_expr_supported(RustLowerContext *ctx, RustExpr *e) {
    int ai;
    if (!e) return 1;
    if (e->kind == RUST_EXPR_NUM || e->kind == RUST_EXPR_BOOL || e->kind == RUST_EXPR_IDENT) {
        return 1;
    }
    if (e->kind == RUST_EXPR_UNARY) {
        if (e->op != RUST_TK_BANG) {
            rust_lower_add_diag(ctx, e->line, e->col, "unsupported unary operator in Rust lowering", "this unary operator is not supported by the current lowering pass");
            return 0;
        }
        return rust_lower_expr_supported(ctx, e->lhs);
    }
    if (e->kind == RUST_EXPR_BINARY) {
        if (!rust_lower_bin_name(e->op)) {
            rust_lower_add_diag(ctx, e->line, e->col, "unsupported binary operator in Rust lowering", "this binary operator is not supported by the current lowering pass");
            return 0;
        }
        if (!rust_lower_expr_supported(ctx, e->lhs)) return 0;
        if (!rust_lower_expr_supported(ctx, e->rhs)) return 0;
        return 1;
    }
    if (e->kind == RUST_EXPR_CALL) {
        const RustSymbol *callee = 0;
        int si;
        if (e->call_callee_symbol_id == RUST_SYMBOL_INVALID) {
            rust_lower_add_diag(ctx, e->line, e->col, "unresolved call callee reached Rust lowering", "resolver/typecheck contract broken before lowering");
            return 0;
        }
        for (si = 0; si < ctx->symbol_count; si++) {
            if (ctx->symbols[si].id == e->call_callee_symbol_id) {
                callee = &ctx->symbols[si];
                break;
            }
        }
        if (!callee) {
            rust_lower_add_diag(ctx, e->line, e->col, "missing call callee symbol in Rust lowering", "resolver/typecheck contract broken before lowering");
            return 0;
        }
        if (callee->kind != RUST_SYMBOL_FUNCTION) {
            rust_lower_add_diag(ctx, e->line, e->col, "call target is not a function in Rust lowering", "only function symbols are valid call targets");
            return 0;
        }
        for (ai = 0; ai < e->call_arg_count; ai++) {
            if (!rust_lower_expr_supported(ctx, e->call_args[ai])) return 0;
        }
        return 1;
    }
    rust_lower_add_diag(ctx, e->line, e->col, "unsupported expression reached Rust lowering", "this expression is not supported by the current lowering pass");
    return 0;
}

static int rust_lower_stmt_list_supported(RustLowerContext *ctx, RustStmt *st) {
    while (st) {
        if (st->kind == RUST_STMT_LET) {
            if (!st->expr) {
                rust_lower_add_diag(ctx, st->line, st->col, "unsupported let without initializer in lowering", "v1 lowering expects initialized locals");
                return 0;
            }
            if (!rust_lower_expr_supported(ctx, st->expr)) return 0;
        } else if (st->kind == RUST_STMT_ASSIGN) {
            if (!st->expr) {
                rust_lower_add_diag(ctx, st->line, st->col, "unsupported assignment without expression in lowering", "use `name = expr;`");
                return 0;
            }
            if (!rust_lower_expr_supported(ctx, st->expr)) return 0;
        } else if (st->kind == RUST_STMT_RETURN || st->kind == RUST_STMT_EXPR) {
            if (!st->expr) {
                rust_lower_add_diag(ctx, st->line, st->col, "unsupported bare return in lowering", "return an i32 expression");
                return 0;
            }
            if (!rust_lower_expr_supported(ctx, st->expr)) return 0;
        } else if (st->kind == RUST_STMT_IF) {
            if (!rust_lower_expr_supported(ctx, st->cond)) return 0;
            if (!rust_lower_stmt_list_supported(ctx, st->then_head)) return 0;
            if (!rust_lower_stmt_list_supported(ctx, st->else_head)) return 0;
        } else if (st->kind == RUST_STMT_WHILE) {
            if (!rust_lower_expr_supported(ctx, st->cond)) return 0;
            if (!rust_lower_stmt_list_supported(ctx, st->body_head)) return 0;
        } else {
            rust_lower_add_diag(ctx, st->line, st->col, "unsupported statement reached lowering", "typecheck should gate unsupported forms");
            return 0;
        }
        st = st->next;
    }
    return 1;
}

/* ================================================================ */
/* RUST AST TO ZCC IR LOWERING ENGINE                               */
/* ================================================================ */

#ifndef ZCC_IR_H
#include "ir.h"
#endif

extern ir_module_t *g_ir_module;

/* Context mappings for VReg allocation */
static char rust_sym_vregs[8192][IR_NAME_MAX];
static int rust_sym_is_mut[8192];

static void rust_lower_expr_ir(RustLowerContext *ctx, ir_func_t *ir_fn, RustExpr *e, char *out_vreg) {
    if (!e) return;

    if (e->kind == RUST_EXPR_NUM) {
        ir_fresh_tmp(ir_fn, out_vreg);
        ir_emit(ir_fn, IR_CONST, IR_TY_I32, out_vreg, "", "", "", e->num, e->line);
    } 
    else if (e->kind == RUST_EXPR_BOOL) {
        ir_fresh_tmp(ir_fn, out_vreg);
        ir_emit(ir_fn, IR_CONST, IR_TY_I32, out_vreg, "", "", "", e->bool_val ? 1 : 0, e->line);
    } 
    else if (e->kind == RUST_EXPR_IDENT) {
        if (rust_sym_is_mut[e->symbol_id]) {
            /* Mutable local: stored in memory/stack, must emit IR_LOAD */
            ir_fresh_tmp(ir_fn, out_vreg);
            ir_emit(ir_fn, IR_LOAD, IR_TY_I32, out_vreg, rust_sym_vregs[e->symbol_id], "", "", 0, e->line);
        } else {
            /* Immutable local: directly map to the SSA virtual register */
            strncpy(out_vreg, rust_sym_vregs[e->symbol_id], IR_NAME_MAX);
        }
    } 
    else if (e->kind == RUST_EXPR_BINARY) {
        char lhs_vreg[IR_NAME_MAX], rhs_vreg[IR_NAME_MAX];
        rust_lower_expr_ir(ctx, ir_fn, e->lhs, lhs_vreg);
        rust_lower_expr_ir(ctx, ir_fn, e->rhs, rhs_vreg);
        ir_fresh_tmp(ir_fn, out_vreg);
        
        ir_op_t ir_op;
        switch (e->op) {
            case RUST_TK_PLUS: ir_op = IR_ADD; break;
            case RUST_TK_MINUS: ir_op = IR_SUB; break;
            case RUST_TK_STAR: ir_op = IR_MUL; break;
            case RUST_TK_SLASH: ir_op = IR_DIV; break;
            case RUST_TK_EQ: ir_op = IR_EQ; break;
            case RUST_TK_NE: ir_op = IR_NE; break;
            case RUST_TK_LT: ir_op = IR_LT; break;
            case RUST_TK_LE: ir_op = IR_LE; break;
            case RUST_TK_GT: ir_op = IR_GT; break;
            case RUST_TK_GE: ir_op = IR_GE; break;
            case RUST_TK_LAND: ir_op = IR_AND; break;
            case RUST_TK_LOR: ir_op = IR_OR; break;
            default: ir_op = IR_NOP; break;
        }
        ir_emit(ir_fn, ir_op, IR_TY_I32, out_vreg, lhs_vreg, rhs_vreg, "", 0, e->line);
    } 
    else if (e->kind == RUST_EXPR_UNARY) {
        char lhs_vreg[IR_NAME_MAX];
        rust_lower_expr_ir(ctx, ir_fn, e->lhs, lhs_vreg);
        ir_fresh_tmp(ir_fn, out_vreg);
        if (e->op == RUST_TK_BANG) {
            /* EVM mapping: boolean NOT is IR_EQ(val, 0) */
            char zero_vreg[IR_NAME_MAX];
            ir_fresh_tmp(ir_fn, zero_vreg);
            ir_emit(ir_fn, IR_CONST, IR_TY_I32, zero_vreg, "", "", "", 0, e->line);
            ir_emit(ir_fn, IR_EQ, IR_TY_I32, out_vreg, lhs_vreg, zero_vreg, "", 0, e->line);
        }
    }
}

static void rust_lower_stmt_list_ir(RustLowerContext *ctx, ir_func_t *ir_fn, RustStmt *st) {
    while (st) {
        if (st->kind == RUST_STMT_LET) {
            char init_vreg[IR_NAME_MAX];
            rust_lower_expr_ir(ctx, ir_fn, st->expr, init_vreg);
            
            if (st->is_mut) {
                /* Mutable allocation: alloca space, store initial value */
                char ptr_vreg[IR_NAME_MAX];
                ir_fresh_tmp(ir_fn, ptr_vreg);
                ir_emit(ir_fn, IR_ALLOCA, IR_TY_PTR, ptr_vreg, "", "", "", 8, st->line);
                ir_emit(ir_fn, IR_STORE, IR_TY_I32, ptr_vreg, init_vreg, "", "", 0, st->line);
                
                strncpy(rust_sym_vregs[st->symbol_id], ptr_vreg, IR_NAME_MAX);
                rust_sym_is_mut[st->symbol_id] = 1;
            } else {
                /* Immutable bind: just forward the VReg alias */
                strncpy(rust_sym_vregs[st->symbol_id], init_vreg, IR_NAME_MAX);
                rust_sym_is_mut[st->symbol_id] = 0;
            }
        } 
        else if (st->kind == RUST_STMT_ASSIGN) {
            char val_vreg[IR_NAME_MAX];
            rust_lower_expr_ir(ctx, ir_fn, st->expr, val_vreg);
            ir_emit(ir_fn, IR_STORE, IR_TY_I32, rust_sym_vregs[st->symbol_id], val_vreg, "", "", 0, st->line);
        } 
        else if (st->kind == RUST_STMT_RETURN) {
            char ret_vreg[IR_NAME_MAX];
            rust_lower_expr_ir(ctx, ir_fn, st->expr, ret_vreg);
            ir_emit(ir_fn, IR_RET, IR_TY_I32, "", ret_vreg, "", "", 0, st->line);
        } 
        else if (st->kind == RUST_STMT_IF) {
            char cond_vreg[IR_NAME_MAX];
            rust_lower_expr_ir(ctx, ir_fn, st->cond, cond_vreg);
            
            char l_then[IR_LABEL_MAX], l_else[IR_LABEL_MAX], l_end[IR_LABEL_MAX];
            ir_fresh_label(ir_fn, l_then);
            ir_fresh_label(ir_fn, l_else);
            ir_fresh_label(ir_fn, l_end);

            /* Branching logic compatible with our EVM Dominator Trees */
            ir_emit(ir_fn, IR_BR_IF, IR_TY_VOID, "", cond_vreg, "", l_then, 0, st->line);
            ir_emit(ir_fn, IR_BR, IR_TY_VOID, "", "", "", st->else_head ? l_else : l_end, 0, st->line);
            
            ir_emit(ir_fn, IR_LABEL, IR_TY_VOID, "", "", "", l_then, 0, st->line);
            rust_lower_stmt_list_ir(ctx, ir_fn, st->then_head);
            ir_emit(ir_fn, IR_BR, IR_TY_VOID, "", "", "", l_end, 0, st->line);

            if (st->else_head) {
                ir_emit(ir_fn, IR_LABEL, IR_TY_VOID, "", "", "", l_else, 0, st->line);
                rust_lower_stmt_list_ir(ctx, ir_fn, st->else_head);
                ir_emit(ir_fn, IR_BR, IR_TY_VOID, "", "", "", l_end, 0, st->line);
            }
            ir_emit(ir_fn, IR_LABEL, IR_TY_VOID, "", "", "", l_end, 0, st->line);
        } 
        else if (st->kind == RUST_STMT_WHILE) {
            char l_cond[IR_LABEL_MAX], l_body[IR_LABEL_MAX], l_end[IR_LABEL_MAX];
            ir_fresh_label(ir_fn, l_cond);
            ir_fresh_label(ir_fn, l_body);
            ir_fresh_label(ir_fn, l_end);

            ir_emit(ir_fn, IR_LABEL, IR_TY_VOID, "", "", "", l_cond, 0, st->line);
            
            char cond_vreg[IR_NAME_MAX];
            rust_lower_expr_ir(ctx, ir_fn, st->cond, cond_vreg);
            
            ir_emit(ir_fn, IR_BR_IF, IR_TY_VOID, "", cond_vreg, "", l_body, 0, st->line);
            ir_emit(ir_fn, IR_BR, IR_TY_VOID, "", "", "", l_end, 0, st->line);

            ir_emit(ir_fn, IR_LABEL, IR_TY_VOID, "", "", "", l_body, 0, st->line);
            rust_lower_stmt_list_ir(ctx, ir_fn, st->body_head);
            ir_emit(ir_fn, IR_BR, IR_TY_VOID, "", "", "", l_cond, 0, st->line);

            ir_emit(ir_fn, IR_LABEL, IR_TY_VOID, "", "", "", l_end, 0, st->line);
        }
        st = st->next;
    }
}

int rust_lower_to_ir(RustLowerContext *ctx) {
    if (!ctx || !ctx->ast) return 1;
    ctx->had_error = 0;

    if (ctx->dump_ir) {
        RustFunction *pre_fn = ctx->ast->functions;
        while (pre_fn) {
            if (!rust_lower_stmt_list_supported(ctx, pre_fn->body_head)) {
                return 1;
            }
            pre_fn = pre_fn->next;
        }
        printf("RustIR v1\n");
    }

    /* Initialize the global IR module if it hasn't been */
    if (!g_ir_module) {
        g_ir_module = ir_module_create();
    }

    /* Reset symbol map */
    memset(rust_sym_vregs, 0, sizeof(rust_sym_vregs));
    memset(rust_sym_is_mut, 0, sizeof(rust_sym_is_mut));

    RustFunction *fn = ctx->ast->functions;
    while (fn) {
        if (ctx->dump_ir) {
            int pi;
            fputs("fn ", stdout);
            rust_dump_name(stdout, fn->name, RUST_DUMP_NAME_UNQUOTED);
            fputc('(', stdout);
            for (pi = 0; pi < fn->num_params; pi++) {
                if (pi) fputs(", ", stdout);
                rust_dump_name(stdout, fn->param_names[pi], RUST_DUMP_NAME_UNQUOTED);
                fputs(":i32", stdout);
            }
            fputs(") -> i32 {\n", stdout);
            rust_lower_dump_stmt_list(ctx, fn->body_head, 2);
            fputs("}\n", stdout);
        }

        ir_type_t ret_ty = (strcmp(fn->ret_type, "i32") == 0) ? IR_TY_I32 : IR_TY_VOID;
        ir_func_t *ir_fn = ir_func_create(g_ir_module, fn->name, ret_ty, fn->num_params);

        /* Map Rust function parameters to IR VRegs natively */
        int pi;
        for (pi = 0; pi < fn->num_params; pi++) {
            char param_vreg[IR_NAME_MAX];
            snprintf(param_vreg, IR_NAME_MAX, "p%d", pi);
            strncpy(ir_fn->param_names[pi], param_vreg, IR_NAME_MAX);
            
            /* Parameters in our subset are immutable */
            strncpy(rust_sym_vregs[fn->param_symbol_ids[pi]], param_vreg, IR_NAME_MAX);
            rust_sym_is_mut[fn->param_symbol_ids[pi]] = 0;
        }

        rust_lower_stmt_list_ir(ctx, ir_fn, fn->body_head);
        
        fn = fn->next;
    }

    return ctx->had_error ? 1 : 0;
}

int rust_frontend_compile_file(const char *filename, const char *source, int source_len, int dump_ast, int dump_ast_with_symbols, int dump_symbol_table, int dump_ir, int strict_let_annotations, int strict_function_signatures) {
    RustParser p;
    RustAst *ast;
    int i;
    RustResolveContext rctx;
    RustTypecheckContext tctx;
    RustLowerContext lctx;
    memset(&p, 0, sizeof(p));
    p.filename = filename;
    p.src = source;
    p.len = source_len;
    p.line = 1;
    p.col = 1;
    ast = rust_parse_program_internal(&p);
    if (dump_ast) {
        rust_dump_ast(stdout, ast);
    }
    rust_print_diags(filename, p.diags, p.num_diags);
    if (p.num_diags > 0) return 1;
    rctx.filename = filename; rctx.ast = ast;
    rctx.diags = p.diags; rctx.num_diags = &p.num_diags; rctx.max_diags = 256;
    rctx.symbols = 0; rctx.symbol_count = 0; rctx.symbol_capacity = 0; rctx.had_error = 0;
    tctx.filename = filename; tctx.ast = ast;
    tctx.diags = p.diags; tctx.num_diags = &p.num_diags; tctx.max_diags = 256;
    tctx.symbols = 0; tctx.symbol_count = 0; tctx.had_error = 0;
    tctx.symbol_types_len = 0;
    tctx.symbol_types = 0;
    tctx.strict_let_annotations = strict_let_annotations ? 1 : 0;
    tctx.strict_function_signatures = strict_function_signatures ? 1 : 0;
    lctx.filename = filename; lctx.ast = ast;
    lctx.symbols = 0; lctx.symbol_count = 0;
    lctx.diags = p.diags; lctx.num_diags = &p.num_diags; lctx.max_diags = 256; lctx.had_error = 0; lctx.dump_ir = dump_ir;
    if (rust_resolve_names(&rctx) != 0) {
        if (dump_ast_with_symbols) {
            rust_dump_ast_with_symbols(stdout, ast);
        }
        if (dump_symbol_table) {
            rust_dump_symbol_table(&rctx);
        }
        rust_print_diags(filename, p.diags, p.num_diags);
        free(rctx.symbols);
        return 1;
    }
    tctx.symbols = rctx.symbols;
    tctx.symbol_count = rctx.symbol_count;
    lctx.symbols = rctx.symbols;
    lctx.symbol_count = rctx.symbol_count;
    tctx.symbol_types_len = rctx.symbol_count + 1;
    tctx.symbol_types = (int *)calloc((size_t)tctx.symbol_types_len, sizeof(int));
    if (!tctx.symbol_types) {
        rust_typecheck_add_diag(&tctx, "RUST-TYPE-E9999", 0, 0, "typechecker allocation failed", "try again with more memory");
        rust_print_diags(filename, p.diags, p.num_diags);
        free(rctx.symbols);
        return 1;
    }
    if (dump_ast_with_symbols) {
        rust_dump_ast_with_symbols(stdout, ast);
    }
    if (dump_symbol_table) {
        rust_dump_symbol_table(&rctx);
    }
    if (rust_typecheck(&tctx) != 0) {
        rust_print_diags(filename, p.diags, p.num_diags);
        free(tctx.symbol_types);
        free(rctx.symbols);
        return 1;
    }
    if (rust_lower_to_ir(&lctx) != 0) {
        rust_print_diags(filename, p.diags, p.num_diags);
        free(tctx.symbol_types);
        free(rctx.symbols);
        return 1;
    }
    free(tctx.symbol_types);
    free(rctx.symbols);
    return 0;
}

static int rust_backend_add_diag(RustParser *p, int line, int col, const char *msg, const char *hint) {
    RustDiag *d;
    if (!p) return 0;
    if (p->num_diags >= 256) return 0;
    d = &p->diags[p->num_diags++];
    d->kind = 0;
    strncpy(d->code, "RUST-BACKEND-E9999", 31);
    d->code[31] = 0;
    d->line = line;
    d->col = col;
    strncpy(d->message, msg, 255);
    d->message[255] = 0;
    if (hint) {
        strncpy(d->hint, hint, 255);
        d->hint[255] = 0;
    } else {
        d->hint[0] = 0;
    }
    return 1;
}

static int rust_backend_add_diag_code(RustParser *p, const char *code, int line, int col, const char *msg, const char *hint) {
    RustDiag *d;
    if (!p) return 0;
    if (p->num_diags >= 256) return 0;
    d = &p->diags[p->num_diags++];
    d->kind = 0;
    strncpy(d->code, code ? code : "RUST-BACKEND-E9999", 31);
    d->code[31] = 0;
    d->line = line;
    d->col = col;
    strncpy(d->message, msg, 255);
    d->message[255] = 0;
    if (hint) {
        strncpy(d->hint, hint, 255);
        d->hint[255] = 0;
    } else {
        d->hint[0] = 0;
    }
    return 1;
}

typedef struct RustBackendLocal {
    RustSymbolId symbol_id;
    int kind; /* 1=i32, 2=bool */
    long long value;
    int has_value;
} RustBackendLocal;

enum {
    RUST_SLOT_I32 = 1,
    RUST_SLOT_BOOL = 2,
    RUST_SLOT_PTR = 3,
    RUST_SLOT_STRUCT = 4,
    RUST_SLOT_ENUM = 5
};

typedef struct RustBackendSlot {
    RustSymbolId symbol_id;
    int offset;
    int kind; /* RUST_SLOT_* */
    int size;
} RustBackendSlot;

static int rust_find_field_offset(const RustAst *ast, const char *struct_name, const char *field_name) {
    const RustStruct *st;
    if (struct_name && struct_name[0]) {
        st = rust_find_struct(ast, struct_name);
        if (st) {
            int i;
            for (i = 0; i < st->field_count; i++) {
                if (strcmp(st->fields[i].name, field_name) == 0) return st->fields[i].offset;
            }
        }
    }
    if (ast) {
        st = ast->structs;
        while (st) {
            int i;
            for (i = 0; i < st->field_count; i++) {
                if (strcmp(st->fields[i].name, field_name) == 0) return st->fields[i].offset;
            }
            st = st->next;
        }
    }
    return 0;
}

static int rust_find_variant_tag(const RustAst *ast, const char *enum_name, const char *variant_name) {
    const RustEnum *en;
    if (enum_name && enum_name[0]) {
        en = rust_find_enum(ast, enum_name);
        if (en) {
            int i;
            for (i = 0; i < en->variant_count; i++) {
                if (strcmp(en->variants[i].name, variant_name) == 0) return en->variants[i].tag;
            }
        }
    }
    if (ast) {
        en = ast->enums;
        while (en) {
            int i;
            for (i = 0; i < en->variant_count; i++) {
                if (strcmp(en->variants[i].name, variant_name) == 0) return en->variants[i].tag;
            }
            en = en->next;
        }
    }
    return 0;
}

static const char *rust_find_method_function_label(const RustAst *ast, const char *type_name, const char *method_name, char *buf, int buf_len) {
    if (type_name && type_name[0]) {
        snprintf(buf, (size_t)buf_len, "%s_%s", type_name, method_name);
        return buf;
    }
    if (ast) {
        const RustFunction *fn = ast->functions;
        size_t mlen = strlen(method_name);
        while (fn) {
            size_t flen = strlen(fn->name);
            if (flen > mlen + 1 && fn->name[flen - mlen - 1] == '_' && strcmp(fn->name + flen - mlen, method_name) == 0) {
                snprintf(buf, (size_t)buf_len, "%s", fn->name);
                return buf;
            }
            fn = fn->next;
        }
    }
    snprintf(buf, (size_t)buf_len, "%s", method_name);
    return buf;
}

typedef struct RustBackendEvalState {
    RustAst *ast;
    RustSymbolId call_stack[256];
    int call_stack_len;
} RustBackendEvalState;

static const RustFunction *rust_backend_find_main_function(const RustAst *ast) {
    const RustFunction *fn;
    if (!ast) return 0;
    fn = ast->functions;
    while (fn) {
        if (strcmp(fn->name, "main") == 0) return fn;
        fn = fn->next;
    }
    return 0;
}

static const RustFunction *rust_backend_find_function_by_symbol_in_ast(const RustAst *ast, RustSymbolId symbol_id) {
    const RustFunction *fn;
    if (!ast || symbol_id == RUST_SYMBOL_INVALID) return 0;
    fn = ast->functions;
    while (fn) {
        if (fn->symbol_id == symbol_id) return fn;
        fn = fn->next;
    }
    return 0;
}

static void rust_backend_runtime_function_label(char *buf, int buf_len, const RustFunction *fn) {
    if (!buf || buf_len <= 0 || !fn) return;
    snprintf(buf, (size_t)buf_len, "%s", fn->name);
}

static int rust_backend_runtime_expr_supported(const RustAst *ast, const RustExpr *e, const RustSymbolId *call_stack, int call_stack_len);
static int rust_backend_runtime_stmt_supported(const RustAst *ast, const RustStmt *st, const RustSymbolId *call_stack, int call_stack_len);
static int rust_backend_runtime_function_supported(const RustAst *ast, const RustFunction *fn, const RustSymbolId *call_stack, int call_stack_len);
static int rust_ir_emit_function(const RustAst *ast, const RustFunction *fn);
static int rust_ir_whitelisted(const char *name);
static int rust_backend_emit_ir_function_to_x86(FILE *out, const RustAst *ast, const RustFunction *fn);

static int rust_backend_runtime_expr_supported(const RustAst *ast, const RustExpr *e, const RustSymbolId *call_stack, int call_stack_len) {
    if (!e) return 0;
    if (e->kind == RUST_EXPR_NUM || e->kind == RUST_EXPR_BOOL || e->kind == RUST_EXPR_IDENT || e->kind == RUST_EXPR_FLIT) return 1;
    if (e->kind == RUST_EXPR_FIELD) {
        return rust_backend_runtime_expr_supported(ast, e->lhs, call_stack, call_stack_len);
    }
    if (e->kind == RUST_EXPR_METHOD_CALL) {
        int ai;
        if (!rust_backend_runtime_expr_supported(ast, e->lhs, call_stack, call_stack_len)) return 0;
        for (ai = 0; ai < e->call_arg_count; ai++) {
            if (!rust_backend_runtime_expr_supported(ast, e->call_args[ai], call_stack, call_stack_len)) return 0;
        }
        return 1;
    }
    if (e->kind == RUST_EXPR_STRUCT_LIT) {
        int fi;
        for (fi = 0; fi < e->struct_field_count; fi++) {
            if (!rust_backend_runtime_expr_supported(ast, e->struct_field_exprs[fi], call_stack, call_stack_len)) return 0;
        }
        return 1;
    }
    if (e->kind == RUST_EXPR_ENUM_CONSTRUCT) {
        if (e->enum_payload) {
            return rust_backend_runtime_expr_supported(ast, e->enum_payload, call_stack, call_stack_len);
        }
        return 1;
    }
    if (e->kind == RUST_EXPR_CALL) {
        const RustFunction *callee;
        int ai;
        if (!ast) return 0;
        if (e->call_callee_symbol_id == RUST_SYMBOL_INVALID) return 0;
        callee = rust_backend_find_function_by_symbol_in_ast(ast, e->call_callee_symbol_id);
        if (!callee) return 0;
        if (e->call_arg_count != callee->num_params) return 0;
        for (ai = 0; ai < e->call_arg_count; ai++) {
            if (!rust_backend_runtime_expr_supported(ast, e->call_args[ai], call_stack, call_stack_len)) return 0;
        }
        return 1;
    }
    if (e->kind == RUST_EXPR_BINARY) {
        if (e->op == RUST_TK_PLUS || e->op == RUST_TK_MINUS || e->op == RUST_TK_STAR || e->op == RUST_TK_SLASH) {
            if (e->op == RUST_TK_SLASH && e->rhs && e->rhs->kind == RUST_EXPR_NUM && e->rhs->num == 0) return 0;
            return rust_backend_runtime_expr_supported(ast, e->lhs, call_stack, call_stack_len) &&
                   rust_backend_runtime_expr_supported(ast, e->rhs, call_stack, call_stack_len);
        }
        if (e->op == RUST_TK_EQ || e->op == RUST_TK_NE || e->op == RUST_TK_LT || e->op == RUST_TK_LE || e->op == RUST_TK_GT || e->op == RUST_TK_GE) {
            return rust_backend_runtime_expr_supported(ast, e->lhs, call_stack, call_stack_len) &&
                   rust_backend_runtime_expr_supported(ast, e->rhs, call_stack, call_stack_len);
        }
        if (e->op == RUST_TK_LAND || e->op == RUST_TK_LOR) {
            return rust_backend_runtime_expr_supported(ast, e->lhs, call_stack, call_stack_len) &&
                   rust_backend_runtime_expr_supported(ast, e->rhs, call_stack, call_stack_len);
        }
        return 0;
    }
    if (e->kind == RUST_EXPR_UNARY) {
        if (e->op != RUST_TK_BANG && e->op != RUST_TK_MINUS) return 0;
        return rust_backend_runtime_expr_supported(ast, e->lhs, call_stack, call_stack_len);
    }
    return 0;
}

static int rust_backend_runtime_expr_kind(const RustExpr *e) {
    if (!e) return 0;
    if (e->kind == RUST_EXPR_BOOL) return 2;
    if (e->kind == RUST_EXPR_BINARY &&
        (e->op == RUST_TK_EQ || e->op == RUST_TK_NE || e->op == RUST_TK_LT ||
         e->op == RUST_TK_LE || e->op == RUST_TK_GT || e->op == RUST_TK_GE ||
         e->op == RUST_TK_LAND || e->op == RUST_TK_LOR)) {
        return 2;
    }
    if (e->kind == RUST_EXPR_UNARY && e->op == RUST_TK_BANG) {
        return 2;
    }
    return 1;
}

static int rust_backend_runtime_stmt_supported(const RustAst *ast, const RustStmt *st, const RustSymbolId *call_stack, int call_stack_len) {
    while (st) {
        if (st->kind == RUST_STMT_LET || st->kind == RUST_STMT_RETURN || st->kind == RUST_STMT_ASSIGN) {
            if (!st->expr || !rust_backend_runtime_expr_supported(ast, st->expr, call_stack, call_stack_len)) return 0;
            if (st->kind == RUST_STMT_LET && st->symbol_id == RUST_SYMBOL_INVALID) return 0;
            if (st->kind == RUST_STMT_ASSIGN &&
                (st->symbol_id == RUST_SYMBOL_INVALID || !rust_ast_symbol_is_mut_local(ast, st->symbol_id))) return 0;
        } else if (st->kind == RUST_STMT_IF) {
            if (!st->cond || !rust_backend_runtime_expr_supported(ast, st->cond, call_stack, call_stack_len)) return 0;
            if (!rust_backend_runtime_stmt_supported(ast, st->then_head, call_stack, call_stack_len)) return 0;
            if (!rust_backend_runtime_stmt_supported(ast, st->else_head, call_stack, call_stack_len)) return 0;
        } else if (st->kind == RUST_STMT_WHILE) {
            if (!st->cond || !rust_backend_runtime_expr_supported(ast, st->cond, call_stack, call_stack_len)) return 0;
            if (!rust_backend_runtime_stmt_supported(ast, st->body_head, call_stack, call_stack_len)) return 0;
        } else if (st->kind == RUST_STMT_MATCH) {
            RustMatchArm *arm;
            if (!st->match_target || !rust_backend_runtime_expr_supported(ast, st->match_target, call_stack, call_stack_len)) return 0;
            arm = st->match_arms;
            while (arm) {
                if (arm->body_head && !rust_backend_runtime_stmt_supported(ast, arm->body_head, call_stack, call_stack_len)) return 0;
                if (arm->body_expr && !rust_backend_runtime_expr_supported(ast, arm->body_expr, call_stack, call_stack_len)) return 0;
                arm = arm->next;
            }
        } else {
            return 0;
        }
        st = st->next;
    }
    return 1;
}

static int rust_backend_runtime_function_supported(const RustAst *ast, const RustFunction *fn, const RustSymbolId *call_stack, int call_stack_len) {
    int pi;
    if (!ast || !fn || !call_stack || call_stack_len <= 0) return 0;
    if (!fn->body_head) return 0;
    for (pi = 0; pi < fn->num_params; pi++) {
        if (fn->param_symbol_ids[pi] == RUST_SYMBOL_INVALID) return 0;
    }
    return rust_backend_runtime_stmt_supported(ast, fn->body_head, call_stack, call_stack_len);
}

static int rust_backend_runtime_program_supported(const RustAst *ast) {
    const RustFunction *fn;
    RustSymbolId call_stack[1];
    if (!ast) return 0;
    fn = ast->functions;
    while (fn) {
        call_stack[0] = fn->symbol_id;
        if (!rust_backend_runtime_function_supported(ast, fn, call_stack, 1)) return 0;
        fn = fn->next;
    }
    return 1;
}

static int rust_backend_find_slot(const RustBackendSlot *slots, int slot_count, RustSymbolId symbol_id, int *out_offset, int *out_kind) {
    int i;
    if (!slots || !out_offset || symbol_id == RUST_SYMBOL_INVALID) return 0;
    for (i = 0; i < slot_count; i++) {
        if (slots[i].symbol_id == symbol_id) {
            *out_offset = slots[i].offset;
            if (out_kind) *out_kind = slots[i].kind;
            return 1;
        }
    }
    return 0;
}

/* Walk the same stmt shapes as rust_backend_runtime_stmt_supported / rust_backend_emit_runtime_stmt_list
 * so every runtime-supported `let` gets a stack slot (including under if/else/while/match bodies). */
static int rust_backend_collect_runtime_slots_from_stmt_list(
    RustParser *p,
    RustBackendSlot *slots,
    int *slot_count,
    int *alloc_bytes,
    const RustStmt *st,
    const RustAst *ast
) {
    while (st) {
        if (st->kind == RUST_STMT_LET) {
            if (*slot_count >= 256) {
                rust_backend_add_diag(p, st->line, st->col, "backend runtime slot table overflow", "reduce parameter/local bindings for backend-v1 runtime codegen");
                return 1;
            }
            int size = 4;
            int align = 4;
            int kind = RUST_SLOT_I32;
            if (st->type_name[0]) {
                if (st->type_name[0] == '&') {
                    size = 8; align = 8; kind = RUST_SLOT_PTR;
                } else if (rust_find_enum(ast, st->type_name)) {
                    size = 16; align = 8; kind = RUST_SLOT_ENUM;
                } else if (rust_find_struct(ast, st->type_name)) {
                    size = 8; align = 8; kind = RUST_SLOT_STRUCT;
                } else if (strcmp(st->type_name, "bool") == 0) {
                    size = 4; align = 4; kind = RUST_SLOT_BOOL;
                }
            } else if (st->expr) {
                if (st->expr->kind == RUST_EXPR_STRUCT_LIT) {
                    size = 8; align = 8; kind = RUST_SLOT_STRUCT;
                } else if (st->expr->kind == RUST_EXPR_ENUM_CONSTRUCT) {
                    size = 16; align = 8; kind = RUST_SLOT_ENUM;
                } else if (st->expr->kind == RUST_EXPR_BOOL) {
                    kind = RUST_SLOT_BOOL;
                }
            }
            while (*alloc_bytes % align != 0) (*alloc_bytes) += 4;
            (*alloc_bytes) += size;
            slots[*slot_count].symbol_id = st->symbol_id;
            slots[*slot_count].offset = -(*alloc_bytes);
            slots[*slot_count].kind = kind;
            slots[*slot_count].size = size;
            (*slot_count)++;
        } else if (st->kind == RUST_STMT_MATCH) {
            RustMatchArm *arm = st->match_arms;
            while (arm) {
                if (arm->binding_symbol_id != RUST_SYMBOL_INVALID) {
                    if (*slot_count >= 256) {
                        rust_backend_add_diag(p, st->line, st->col, "backend runtime slot table overflow", "reduce parameter/local bindings for backend-v1 runtime codegen");
                        return 1;
                    }
                    while (*alloc_bytes % 8 != 0) (*alloc_bytes) += 4;
                    (*alloc_bytes) += 8;
                    slots[*slot_count].symbol_id = arm->binding_symbol_id;
                    slots[*slot_count].offset = -(*alloc_bytes);
                    slots[*slot_count].kind = RUST_SLOT_I32;
                    slots[*slot_count].size = 8;
                    (*slot_count)++;
                }
                if (arm->body_head) {
                    if (rust_backend_collect_runtime_slots_from_stmt_list(p, slots, slot_count, alloc_bytes, arm->body_head, ast) != 0) return 1;
                }
                arm = arm->next;
            }
        } else if (st->kind == RUST_STMT_IF) {
            if (rust_backend_collect_runtime_slots_from_stmt_list(p, slots, slot_count, alloc_bytes, st->then_head, ast) != 0) return 1;
            if (rust_backend_collect_runtime_slots_from_stmt_list(p, slots, slot_count, alloc_bytes, st->else_head, ast) != 0) return 1;
        } else if (st->kind == RUST_STMT_WHILE) {
            if (rust_backend_collect_runtime_slots_from_stmt_list(p, slots, slot_count, alloc_bytes, st->body_head, ast) != 0) return 1;
        }
        st = st->next;
    }
    return 0;
}

static int rust_backend_emit_runtime_expr(FILE *out, RustParser *p, const RustAst *ast, const RustExpr *e, const RustBackendSlot *slots, int slot_count, int *label_id) {
    int off;
    int sk;
    if (!out || !p || !e) return 1;
    if (e->kind == RUST_EXPR_NUM) {
        fprintf(out, "    movl $%lld, %%eax\n", e->num);
        return 0;
    }
    if (e->kind == RUST_EXPR_BOOL) {
        fprintf(out, "    movl $%d, %%eax\n", e->bool_val ? 1 : 0);
        return 0;
    }
    if (e->kind == RUST_EXPR_IDENT) {
        if (!rust_backend_find_slot(slots, slot_count, e->symbol_id, &off, &sk)) {
            rust_backend_add_diag(p, e->line, e->col, "unsupported Rust backend feature `runtime identifier binding`", "this Rust construct is not supported by the current backend runtime bridge");
            return 1;
        }
        if (sk == RUST_SLOT_PTR) {
            fprintf(out, "    movq %d(%%rbp), %%rax\n", off);
        } else {
            fprintf(out, "    movl %d(%%rbp), %%eax\n", off);
        }
        return 0;
    }
    if (e->kind == RUST_EXPR_FIELD) {
        if (!rust_backend_find_slot(slots, slot_count, e->lhs->symbol_id, &off, &sk)) {
            rust_backend_add_diag(p, e->line, e->col, "unsupported Rust backend feature `runtime field access`", "symbol not found");
            return 1;
        }
        int foff = rust_find_field_offset(ast, "", e->field_name);
        if (sk == RUST_SLOT_PTR) {
            fprintf(out, "    movq %d(%%rbp), %%rcx\n", off);
            fprintf(out, "    movl %d(%%rcx), %%eax\n", foff);
        } else {
            fprintf(out, "    movl %d(%%rbp), %%eax\n", off + foff);
        }
        return 0;
    }
    if (e->kind == RUST_EXPR_METHOD_CALL) {
        char label[128];
        if (e->lhs && e->lhs->kind == RUST_EXPR_IDENT) {
            rust_backend_find_slot(slots, slot_count, e->lhs->symbol_id, &off, &sk);
            fprintf(out, "    leaq %d(%%rbp), %%rdi\n", off);
        }
        rust_find_method_function_label(ast, "", e->field_name, label, (int)sizeof(label));
        fprintf(out, "    call %s\n", label);
        return 0;
    }
    if (e->kind == RUST_EXPR_CALL) {
        const RustFunction *callee;
        char label[64];
        static const char *arg_regs[6] = {"%edi", "%esi", "%edx", "%ecx", "%r8d", "%r9d"};
        int ai;
        int n;
        int n_reg;
        int n_stack;
        int align_pad;
        int room;
        int si;
        int cleanup;
        if (!ast || e->call_callee_symbol_id == RUST_SYMBOL_INVALID) {
            rust_backend_add_diag(p, e->line, e->col, "unsupported Rust backend feature `runtime call expression`", "this Rust construct is not supported by the current backend runtime bridge");
            return 1;
        }
        callee = rust_backend_find_function_by_symbol_in_ast(ast, e->call_callee_symbol_id);
        if (!callee) {
            rust_backend_add_diag(p, e->line, e->col, "unsupported Rust backend feature `runtime call callee`", "resolver/typecheck contract broken before backend runtime bridge");
            return 1;
        }
        if (e->call_arg_count != callee->num_params) {
            rust_backend_add_diag(p, e->line, e->col, "unsupported Rust backend feature `runtime call arguments`", "call argument count does not match callee parameter count");
            return 1;
        }
        if (callee->num_params == 1 && rust_find_enum(ast, callee->param_types[0])) {
            int aoff;
            int ask;
            if (e->call_args[0]->kind == RUST_EXPR_IDENT && rust_backend_find_slot(slots, slot_count, e->call_args[0]->symbol_id, &aoff, &ask)) {
                fprintf(out, "    movq %d(%%rbp), %%rdi\n", aoff);
                fprintf(out, "    movq %d(%%rbp), %%rsi\n", aoff + 8);
                rust_backend_runtime_function_label(label, (int)sizeof(label), callee);
                fprintf(out, "    call %s\n", label);
                return 0;
            }
        }
        n = e->call_arg_count;
        n_reg = n < 6 ? n : 6;
        n_stack = n > 6 ? n - 6 : 0;
        align_pad = (n_stack & 1) ? 8 : 0;
        room = 8 * n_stack + align_pad;
        for (ai = n_reg - 1; ai >= 0; ai--) {
            if (rust_backend_emit_runtime_expr(out, p, ast, e->call_args[ai], slots, slot_count, label_id) != 0) return 1;
            fprintf(out, "    pushq %%rax\n");
        }
        for (ai = 0; ai < n_reg; ai++) {
            fprintf(out, "    popq %%rax\n");
            fprintf(out, "    movl %%eax, %s\n", arg_regs[ai]);
        }
        if (room > 0) {
            fprintf(out, "    subq $%d, %%rsp\n", room);
            for (ai = 6; ai < n; ai++) {
                if (rust_backend_emit_runtime_expr(out, p, ast, e->call_args[ai], slots, slot_count, label_id) != 0) return 1;
                si = 8 * (ai - 6);
                fprintf(out, "    movl %%eax, %d(%%rsp)\n", si);
            }
        }
        rust_backend_runtime_function_label(label, (int)sizeof(label), callee);
        fprintf(out, "    call %s\n", label);
        cleanup = room;
        if (cleanup > 0) {
            fprintf(out, "    addq $%d, %%rsp\n", cleanup);
        }
        return 0;
    }
    if (e->kind == RUST_EXPR_UNARY) {
        if (e->op == RUST_TK_MINUS) {
            if (rust_backend_emit_runtime_expr(out, p, ast, e->lhs, slots, slot_count, label_id) != 0) return 1;
            fprintf(out, "    negl %%eax\n");
            return 0;
        }
        if (e->op != RUST_TK_BANG) {
            rust_backend_add_diag(p, e->line, e->col, "unsupported Rust backend feature `runtime unary operator`", "this Rust construct is not supported by the current backend runtime bridge");
            return 1;
        }
        if (rust_backend_emit_runtime_expr(out, p, ast, e->lhs, slots, slot_count, label_id) != 0) return 1;
        fprintf(out, "    cmpl $0, %%eax\n");
        fprintf(out, "    sete %%al\n");
        fprintf(out, "    movzbl %%al, %%eax\n");
        return 0;
    }
    if (e->kind == RUST_EXPR_BINARY) {
        if (e->op == RUST_TK_LAND) {
            int id = (*label_id)++;
            if (rust_backend_emit_runtime_expr(out, p, ast, e->lhs, slots, slot_count, label_id) != 0) return 1;
            fprintf(out, "    cmpl $0, %%eax\n");
            fprintf(out, "    je .Lrust_logic_false_%d\n", id);
            if (rust_backend_emit_runtime_expr(out, p, ast, e->rhs, slots, slot_count, label_id) != 0) return 1;
            fprintf(out, "    cmpl $0, %%eax\n");
            fprintf(out, "    je .Lrust_logic_false_%d\n", id);
            fprintf(out, "    movl $1, %%eax\n");
            fprintf(out, "    jmp .Lrust_logic_end_%d\n", id);
            fprintf(out, ".Lrust_logic_false_%d:\n", id);
            fprintf(out, "    movl $0, %%eax\n");
            fprintf(out, ".Lrust_logic_end_%d:\n", id);
            return 0;
        }
        if (e->op == RUST_TK_LOR) {
            int id = (*label_id)++;
            if (rust_backend_emit_runtime_expr(out, p, ast, e->lhs, slots, slot_count, label_id) != 0) return 1;
            fprintf(out, "    cmpl $0, %%eax\n");
            fprintf(out, "    jne .Lrust_logic_true_%d\n", id);
            if (rust_backend_emit_runtime_expr(out, p, ast, e->rhs, slots, slot_count, label_id) != 0) return 1;
            fprintf(out, "    cmpl $0, %%eax\n");
            fprintf(out, "    jne .Lrust_logic_true_%d\n", id);
            fprintf(out, "    movl $0, %%eax\n");
            fprintf(out, "    jmp .Lrust_logic_end_%d\n", id);
            fprintf(out, ".Lrust_logic_true_%d:\n", id);
            fprintf(out, "    movl $1, %%eax\n");
            fprintf(out, ".Lrust_logic_end_%d:\n", id);
            return 0;
        }
        if (rust_backend_emit_runtime_expr(out, p, ast, e->lhs, slots, slot_count, label_id) != 0) return 1;
        fprintf(out, "    pushq %%rax\n");
        if (rust_backend_emit_runtime_expr(out, p, ast, e->rhs, slots, slot_count, label_id) != 0) return 1;
        fprintf(out, "    movl %%eax, %%ecx\n");
        fprintf(out, "    popq %%rax\n");
        if (e->op == RUST_TK_PLUS) fprintf(out, "    addl %%ecx, %%eax\n");
        else if (e->op == RUST_TK_MINUS) fprintf(out, "    subl %%ecx, %%eax\n");
        else if (e->op == RUST_TK_STAR) fprintf(out, "    imull %%ecx, %%eax\n");
        else if (e->op == RUST_TK_SLASH) {
            fprintf(out, "    cltd\n");
            fprintf(out, "    idivl %%ecx\n");
        } else if (e->op == RUST_TK_EQ || e->op == RUST_TK_NE || e->op == RUST_TK_LT || e->op == RUST_TK_LE || e->op == RUST_TK_GT || e->op == RUST_TK_GE) {
            fprintf(out, "    cmpl %%ecx, %%eax\n");
            if (e->op == RUST_TK_EQ) fprintf(out, "    sete %%al\n");
            else if (e->op == RUST_TK_NE) fprintf(out, "    setne %%al\n");
            else if (e->op == RUST_TK_LT) fprintf(out, "    setl %%al\n");
            else if (e->op == RUST_TK_LE) fprintf(out, "    setle %%al\n");
            else if (e->op == RUST_TK_GT) fprintf(out, "    setg %%al\n");
            else fprintf(out, "    setge %%al\n");
            fprintf(out, "    movzbl %%al, %%eax\n");
        } else {
            rust_backend_add_diag(p, e->line, e->col, "unsupported Rust backend feature `runtime binary operator`", "this Rust construct is not supported by the current backend runtime bridge");
            return 1;
        }
        return 0;
    }
    rust_backend_add_diag(p, e->line, e->col, "unsupported Rust backend feature `runtime expression`", "this Rust construct is not supported by the current backend runtime bridge");
    return 1;
}

static int rust_backend_emit_runtime_stmt_list(FILE *out, RustParser *p, const RustAst *ast, const RustStmt *st, RustBackendSlot *slots, int slot_count, int *label_id) {
    while (st) {
        if (st->kind == RUST_STMT_LET) {
            int off;
            int sk;
            if (!rust_backend_find_slot(slots, slot_count, st->symbol_id, &off, &sk)) {
                rust_backend_add_diag(p, st->line, st->col, "unsupported Rust backend feature `runtime let slot binding`", "this Rust construct is not supported by the current backend runtime bridge");
                return 1;
            }
            if (st->expr && st->expr->kind == RUST_EXPR_STRUCT_LIT) {
                int fi;
                for (fi = 0; fi < st->expr->struct_field_count; fi++) {
                    int foff = rust_find_field_offset(ast, st->expr->struct_name, st->expr->struct_field_names[fi]);
                    if (rust_backend_emit_runtime_expr(out, p, ast, st->expr->struct_field_exprs[fi], slots, slot_count, label_id) != 0) return 1;
                    fprintf(out, "    movl %%eax, %d(%%rbp)\n", off + foff);
                }
            } else if (st->expr && st->expr->kind == RUST_EXPR_ENUM_CONSTRUCT) {
                int vtag = rust_find_variant_tag(ast, st->expr->enum_name, st->expr->variant_name);
                fprintf(out, "    movq $%d, %d(%%rbp)\n", vtag, off);
                if (st->expr->enum_payload) {
                    if (rust_backend_emit_runtime_expr(out, p, ast, st->expr->enum_payload, slots, slot_count, label_id) != 0) return 1;
                    fprintf(out, "    movq %%rax, %d(%%rbp)\n", off + 8);
                }
            } else {
                if (rust_backend_emit_runtime_expr(out, p, ast, st->expr, slots, slot_count, label_id) != 0) return 1;
                if (sk == RUST_SLOT_PTR) {
                    fprintf(out, "    movq %%rax, %d(%%rbp)\n", off);
                } else {
                    fprintf(out, "    movl %%eax, %d(%%rbp)\n", off);
                }
            }
        } else if (st->kind == RUST_STMT_ASSIGN) {
            int off;
            if (st->symbol_id == RUST_SYMBOL_INVALID || !rust_ast_symbol_is_mut_local(ast, st->symbol_id)) {
                rust_backend_add_diag(p, st->line, st->col, "unsupported Rust backend feature `runtime assignment target`", "assignment requires an existing mutable local");
                return 1;
            }
            if (!rust_backend_find_slot(slots, slot_count, st->symbol_id, &off, 0)) {
                rust_backend_add_diag(p, st->line, st->col, "unsupported Rust backend feature `runtime assignment slot binding`", "this Rust construct is not supported by the current backend runtime bridge");
                return 1;
            }
            if (rust_backend_emit_runtime_expr(out, p, ast, st->expr, slots, slot_count, label_id) != 0) return 1;
            fprintf(out, "    movl %%eax, %d(%%rbp)\n", off);
        } else if (st->kind == RUST_STMT_RETURN) {
            if (rust_backend_emit_runtime_expr(out, p, ast, st->expr, slots, slot_count, label_id) != 0) return 1;
            fprintf(out, "    leave\n");
            fprintf(out, "    ret\n");
        } else if (st->kind == RUST_STMT_IF) {
            int id = (*label_id)++;
            if (rust_backend_emit_runtime_expr(out, p, ast, st->cond, slots, slot_count, label_id) != 0) return 1;
            fprintf(out, "    cmpl $0, %%eax\n");
            fprintf(out, "    je .Lrust_else_%d\n", id);
            if (rust_backend_emit_runtime_stmt_list(out, p, ast, st->then_head, slots, slot_count, label_id) != 0) return 1;
            fprintf(out, "    jmp .Lrust_end_if_%d\n", id);
            fprintf(out, ".Lrust_else_%d:\n", id);
            if (rust_backend_emit_runtime_stmt_list(out, p, ast, st->else_head, slots, slot_count, label_id) != 0) return 1;
            fprintf(out, ".Lrust_end_if_%d:\n", id);
        } else if (st->kind == RUST_STMT_WHILE) {
            int id = (*label_id)++;
            fprintf(out, ".Lrust_while_start_%d:\n", id);
            if (rust_backend_emit_runtime_expr(out, p, ast, st->cond, slots, slot_count, label_id) != 0) return 1;
            fprintf(out, "    cmpl $0, %%eax\n");
            fprintf(out, "    je .Lrust_while_end_%d\n", id);
            if (rust_backend_emit_runtime_stmt_list(out, p, ast, st->body_head, slots, slot_count, label_id) != 0) return 1;
            fprintf(out, "    jmp .Lrust_while_start_%d\n", id);
            fprintf(out, ".Lrust_while_end_%d:\n", id);
        } else if (st->kind == RUST_STMT_MATCH) {
            int end_id = (*label_id)++;
            int target_off = 0;
            int target_sk = 0;
            if (st->match_target && st->match_target->kind == RUST_EXPR_IDENT) {
                rust_backend_find_slot(slots, slot_count, st->match_target->symbol_id, &target_off, &target_sk);
            }
            RustMatchArm *arm = st->match_arms;
            while (arm) {
                int arm_next_id = (*label_id)++;
                int vtag = rust_find_variant_tag(ast, arm->enum_name, arm->variant_name);
                fprintf(out, "    movl %d(%%rbp), %%eax\n", target_off);
                fprintf(out, "    cmpl $%d, %%eax\n", vtag);
                fprintf(out, "    jne .Lrust_match_arm_next_%d\n", arm_next_id);
                if (arm->binding_symbol_id != RUST_SYMBOL_INVALID) {
                    int bind_off = 0;
                    if (rust_backend_find_slot(slots, slot_count, arm->binding_symbol_id, &bind_off, 0)) {
                        fprintf(out, "    movl %d(%%rbp), %%eax\n", target_off + 8);
                        fprintf(out, "    movl %%eax, %d(%%rbp)\n", bind_off);
                    }
                }
                if (arm->body_head) {
                    if (rust_backend_emit_runtime_stmt_list(out, p, ast, arm->body_head, slots, slot_count, label_id) != 0) return 1;
                }
                if (arm->body_expr) {
                    if (rust_backend_emit_runtime_expr(out, p, ast, arm->body_expr, slots, slot_count, label_id) != 0) return 1;
                }
                fprintf(out, "    jmp .Lrust_match_end_%d\n", end_id);
                fprintf(out, ".Lrust_match_arm_next_%d:\n", arm_next_id);
                arm = arm->next;
            }
            fprintf(out, ".Lrust_match_end_%d:\n", end_id);
        } else {
            rust_backend_add_diag(p, st->line, st->col, "unsupported Rust backend feature `runtime statement`", "this Rust construct is not supported by the current backend runtime bridge");
            return 1;
        }
        st = st->next;
    }
    return 0;
}

static int rust_backend_stmt_list_ends_with_return(const RustStmt *st) {
    if (!st) return 0;
    while (st->next) {
        st = st->next;
    }
    return (st->kind == RUST_STMT_RETURN);
}

static int rust_backend_emit_runtime_function(FILE *out, RustParser *p, const RustAst *ast, const RustFunction *fn, int *label_id) {
    RustBackendSlot slots[256];
    int slot_count = 0;
    int alloc_bytes = 0;
    int pi;
    int stack_bytes;
    char fn_label[64];
    static const char *reg_names_64[6] = {"%rdi", "%rsi", "%rdx", "%rcx", "%r8", "%r9"};
    static const char *reg_names_32[6] = {"%edi", "%esi", "%edx", "%ecx", "%r8d", "%r9d"};
    int reg_idx = 0;
    if (!out || !p || !fn) return 1;
    for (pi = 0; pi < fn->num_params; pi++) {
        if (slot_count >= 256) {
            rust_backend_add_diag(p, fn->name_line, fn->name_col, "backend runtime slot table overflow", "reduce parameter/local bindings for backend-v1 runtime codegen");
            return 1;
        }
        int size = 4;
        int align = 4;
        int kind = RUST_SLOT_I32;
        if (fn->param_types[pi][0] == '&') {
            size = 8; align = 8; kind = RUST_SLOT_PTR;
        } else if (rust_find_enum(ast, fn->param_types[pi])) {
            size = 16; align = 8; kind = RUST_SLOT_ENUM;
        } else if (rust_find_struct(ast, fn->param_types[pi])) {
            size = 8; align = 8; kind = RUST_SLOT_STRUCT;
        } else if (strcmp(fn->param_types[pi], "bool") == 0) {
            size = 4; align = 4; kind = RUST_SLOT_BOOL;
        }
        while (alloc_bytes % align != 0) alloc_bytes += 4;
        alloc_bytes += size;
        slots[slot_count].symbol_id = fn->param_symbol_ids[pi];
        slots[slot_count].offset = -alloc_bytes;
        slots[slot_count].kind = kind;
        slots[slot_count].size = size;
        slot_count++;
    }
    if (rust_backend_collect_runtime_slots_from_stmt_list(p, slots, &slot_count, &alloc_bytes, fn->body_head, ast) != 0) return 1;
    stack_bytes = alloc_bytes;
    if (stack_bytes > 0) {
        int rem = stack_bytes % 16;
        if (rem != 0) stack_bytes += 16 - rem;
    }
    rust_backend_runtime_function_label(fn_label, (int)sizeof(fn_label), fn);
    fprintf(out, "%s:\n", fn_label);
    fprintf(out, "    pushq %%rbp\n");
    fprintf(out, "    movq %%rsp, %%rbp\n");
    if (stack_bytes > 0) {
        fprintf(out, "    subq $%d, %%rsp\n", stack_bytes);
    }
    for (pi = 0; pi < fn->num_params; pi++) {
        if (slots[pi].kind == RUST_SLOT_PTR) {
            if (reg_idx < 6) {
                fprintf(out, "    movq %s, %d(%%rbp)\n", reg_names_64[reg_idx++], slots[pi].offset);
            }
        } else if (slots[pi].kind == RUST_SLOT_ENUM) {
            if (reg_idx < 6) {
                fprintf(out, "    movq %s, %d(%%rbp)\n", reg_names_64[reg_idx++], slots[pi].offset);
            }
            if (reg_idx < 6) {
                fprintf(out, "    movq %s, %d(%%rbp)\n", reg_names_64[reg_idx++], slots[pi].offset + 8);
            }
        } else {
            if (reg_idx < 6) {
                fprintf(out, "    movl %s, %d(%%rbp)\n", reg_names_32[reg_idx++], slots[pi].offset);
            } else {
                int incoming_off = 16 + 8 * (reg_idx - 6);
                fprintf(out, "    movl %d(%%rbp), %%eax\n", incoming_off);
                fprintf(out, "    movl %%eax, %d(%%rbp)\n", slots[pi].offset);
                reg_idx++;
            }
        }
    }
    if (rust_backend_emit_runtime_stmt_list(out, p, ast, fn->body_head, slots, slot_count, label_id) != 0) return 1;
    if (!rust_backend_stmt_list_ends_with_return(fn->body_head)) {
        fprintf(out, "    movl $0, %%eax\n");
        fprintf(out, "    leave\n");
        fprintf(out, "    ret\n");
    }
    return 0;
}

static int rust_ir_whitelisted(const char *name) {
    if (!name) return 0;
    if (getenv("ZCC_IR_BACKEND") || getenv("ZCC_IR_LOWER")) return 1;
    return 0;
}

static int rust_backend_emit_runtime_program(FILE *out, RustParser *p, const RustAst *ast) {
    const RustFunction *fn;
    int label_id = 0;
    char fn_label[64];
    if (!out || !p || !ast) return 1;
    fprintf(out, ".text\n");
    fn = ast->functions;
    while (fn) {
        rust_backend_runtime_function_label(fn_label, (int)sizeof(fn_label), fn);
        fprintf(out, ".globl %s\n", fn_label);
        fn = fn->next;
    }

    /* Build the IR module for all whitelisted functions */
    ir_module_t *mod = ir_module_create();
    if (!mod) return 1;

    ir_module_t *prev_mod = g_ir_module;
    int prev_emit = g_emit_ir;
    g_ir_module = mod;
    g_emit_ir = 1;

    int ir_func_count = 0;
    fn = ast->functions;
    while (fn) {
        if (rust_ir_whitelisted(fn->name)) {
            if (rust_ir_emit_function(ast, fn) != 0) {
                g_ir_module = prev_mod; g_emit_ir = prev_emit;
                ir_module_free(mod);
                return 1;
            }
            ir_func_count++;
        }
        fn = fn->next;
    }

    g_ir_module = prev_mod;
    g_emit_ir = prev_emit;

    if (ir_func_count > 0) {
        /* Run optimizations on all whitelisted functions */
        extern void ir_pm_run_default(void *mod_ptr, int verbose);
        ir_pm_run_default(mod, 0);

        /* Lower them to x86 assembly */
        extern void ir_module_lower_x86(const ir_module_t *mod, FILE *out, int safe_div);
        ir_module_lower_x86(mod, out, getenv("ZCC_SAFE_DIV") != NULL);
    }
    ir_module_free(mod);

    /* Compile non-whitelisted functions using AST-direct backend */
    fn = ast->functions;
    while (fn) {
        if (!rust_ir_whitelisted(fn->name)) {
            if (rust_backend_emit_runtime_function(out, p, ast, fn, &label_id) != 0) return 1;
        }
        fn = fn->next;
    }

    fprintf(out, "    .section .note.GNU-stack,\"\",@progbits\n");
    return 0;
}

static int rust_backend_lookup_local(const RustBackendLocal *locals, int local_count, RustSymbolId symbol_id, long long *out_value) {
    int i;
    if (!locals || symbol_id == RUST_SYMBOL_INVALID || !out_value) return 0;
    for (i = 0; i < local_count; i++) {
        if (locals[i].symbol_id == symbol_id && locals[i].has_value) {
            *out_value = locals[i].value;
            return 1;
        }
    }
    return 0;
}

static int rust_backend_lookup_local_typed(const RustBackendLocal *locals, int local_count, RustSymbolId symbol_id, int expected_kind, long long *out_value) {
    int i;
    if (!locals || symbol_id == RUST_SYMBOL_INVALID || !out_value) return 0;
    for (i = 0; i < local_count; i++) {
        if (locals[i].symbol_id == symbol_id && locals[i].has_value && locals[i].kind == expected_kind) {
            *out_value = locals[i].value;
            return 1;
        }
    }
    return 0;
}

static int rust_backend_eval_const_i32_expr(RustParser *p, RustBackendEvalState *state, RustExpr *e, const RustBackendLocal *locals, int local_count, long long *out_value);
static int rust_backend_eval_const_bool_expr(RustParser *p, RustBackendEvalState *state, RustExpr *e, const RustBackendLocal *locals, int local_count, int *out_value);
static int rust_backend_eval_const_function_i32(
    RustParser *p,
    RustBackendEvalState *state,
    RustSymbolId function_symbol_id,
    const RustBackendLocal *args,
    int arg_count,
    int line,
    int col,
    long long *out_value
);

static const RustFunction *rust_backend_find_function_by_symbol_id(const RustBackendEvalState *state, RustSymbolId symbol_id) {
    const RustFunction *fn;
    if (!state || !state->ast || symbol_id == RUST_SYMBOL_INVALID) return 0;
    fn = state->ast->functions;
    while (fn) {
        if (fn->symbol_id == symbol_id) return fn;
        fn = fn->next;
    }
    return 0;
}

static int rust_backend_call_stack_contains(const RustBackendEvalState *state, RustSymbolId symbol_id) {
    int i;
    if (!state) return 0;
    for (i = 0; i < state->call_stack_len; i++) {
        if (state->call_stack[i] == symbol_id) return 1;
    }
    return 0;
}

static int rust_backend_eval_const_i32_expr(RustParser *p, RustBackendEvalState *state, RustExpr *e, const RustBackendLocal *locals, int local_count, long long *out_value) {
    long long lhs, rhs;
    if (!p || !e || !out_value) return 1;
    if (e->kind == RUST_EXPR_NUM) {
        *out_value = e->num;
        return 0;
    }
    if (e->kind == RUST_EXPR_IDENT) {
        if (!rust_backend_lookup_local_typed(locals, local_count, e->symbol_id, 1, out_value)) {
            rust_backend_add_diag(p, e->line, e->col, "unsupported Rust backend feature `identifier expression`", "this Rust construct is not supported by the current backend bridge");
            return 1;
        }
        return 0;
    }
    if (e->kind == RUST_EXPR_CALL) {
        RustBackendLocal arg_locals[256];
        int ai;
        if (e->call_callee_symbol_id == RUST_SYMBOL_INVALID) {
            rust_backend_add_diag(p, e->line, e->col, "unsupported Rust backend feature `unresolved call callee`", "resolver/typecheck contract broken before backend");
            return 1;
        }
        if (e->call_arg_count > 256) {
            rust_backend_add_diag(p, e->line, e->col, "unsupported Rust backend feature `too many call arguments`", "reduce argument count for backend-v1 constant calls");
            return 1;
        }
        for (ai = 0; ai < e->call_arg_count; ai++) {
            long long av = 0;
            if (rust_backend_eval_const_i32_expr(p, state, e->call_args[ai], locals, local_count, &av) != 0) return 1;
            arg_locals[ai].symbol_id = RUST_SYMBOL_INVALID;
            arg_locals[ai].kind = 1;
            arg_locals[ai].value = av;
            arg_locals[ai].has_value = 1;
        }
        return rust_backend_eval_const_function_i32(
            p, state, e->call_callee_symbol_id, arg_locals, e->call_arg_count, e->line, e->col, out_value
        );
    }
    if (e->kind == RUST_EXPR_UNARY) {
        if (e->op == RUST_TK_MINUS) {
            if (rust_backend_eval_const_i32_expr(p, state, e->lhs, locals, local_count, &lhs) != 0) return 1;
            *out_value = (int)-lhs;
            return 0;
        }
        if (e->op == RUST_TK_BANG) {
            if (rust_backend_eval_const_i32_expr(p, state, e->lhs, locals, local_count, &lhs) != 0) return 1;
            *out_value = !lhs;
            return 0;
        }
    }
    if (e->kind != RUST_EXPR_BINARY) {
        rust_backend_add_diag(p, e->line, e->col, "unsupported Rust backend feature `non-constant expression`", "this Rust construct is not supported by the current backend bridge");
        return 1;
    }
    if (e->op != RUST_TK_PLUS && e->op != RUST_TK_MINUS && e->op != RUST_TK_STAR && e->op != RUST_TK_SLASH) {
        rust_backend_add_diag(p, e->line, e->col, "unsupported Rust backend feature `non-arithmetic constant expression`", "backend v1 supports only +, -, *, / in constant return expressions");
        return 1;
    }
    if (rust_backend_eval_const_i32_expr(p, state, e->lhs, locals, local_count, &lhs) != 0) return 1;
    if (rust_backend_eval_const_i32_expr(p, state, e->rhs, locals, local_count, &rhs) != 0) return 1;
    if (e->op == RUST_TK_PLUS) *out_value = lhs + rhs;
    else if (e->op == RUST_TK_MINUS) *out_value = lhs - rhs;
    else if (e->op == RUST_TK_STAR) *out_value = lhs * rhs;
    else {
        if (rhs == 0) {
            rust_backend_add_diag_code(p, "RUST-BACKEND-E0001", e->line, e->col, "division by zero in constant expression", "avoid dividing by zero in constant expressions");
            return 1;
        }
        *out_value = lhs / rhs;
    }
    return 0;
}

static int rust_backend_eval_const_bool_expr(RustParser *p, RustBackendEvalState *state, RustExpr *e, const RustBackendLocal *locals, int local_count, int *out_value) {
    long long lhs, rhs;
    int lb, rb;
    if (!p || !e || !out_value) return 1;
    if (e->kind == RUST_EXPR_BOOL) {
        *out_value = e->bool_val ? 1 : 0;
        return 0;
    }
    if (e->kind == RUST_EXPR_IDENT) {
        if (!rust_backend_lookup_local_typed(locals, local_count, e->symbol_id, 2, &lhs)) {
            rust_backend_add_diag(p, e->line, e->col, "unsupported Rust backend feature `identifier bool expression`", "this Rust construct is not supported by the current backend bridge");
            return 1;
        }
        *out_value = lhs ? 1 : 0;
        return 0;
    }
    if (e->kind == RUST_EXPR_UNARY && e->op == RUST_TK_BANG) {
        if (rust_backend_eval_const_bool_expr(p, state, e->lhs, locals, local_count, &lb) != 0) return 1;
        *out_value = lb ? 0 : 1;
        return 0;
    }
    if (e->kind != RUST_EXPR_BINARY) {
        rust_backend_add_diag(p, e->line, e->col, "unsupported Rust backend feature `non-constant bool expression`", "this Rust construct is not supported by the current backend bridge");
        return 1;
    }
    if (e->op == RUST_TK_LAND || e->op == RUST_TK_LOR) {
        if (rust_backend_eval_const_bool_expr(p, state, e->lhs, locals, local_count, &lb) != 0) return 1;
        if (rust_backend_eval_const_bool_expr(p, state, e->rhs, locals, local_count, &rb) != 0) return 1;
        *out_value = (e->op == RUST_TK_LAND) ? ((lb && rb) ? 1 : 0) : ((lb || rb) ? 1 : 0);
        return 0;
    }
    if (e->op == RUST_TK_EQ || e->op == RUST_TK_NE || e->op == RUST_TK_LT || e->op == RUST_TK_LE || e->op == RUST_TK_GT || e->op == RUST_TK_GE) {
        if (rust_backend_eval_const_i32_expr(p, state, e->lhs, locals, local_count, &lhs) != 0) return 1;
        if (rust_backend_eval_const_i32_expr(p, state, e->rhs, locals, local_count, &rhs) != 0) return 1;
        if (e->op == RUST_TK_EQ) *out_value = (lhs == rhs) ? 1 : 0;
        else if (e->op == RUST_TK_NE) *out_value = (lhs != rhs) ? 1 : 0;
        else if (e->op == RUST_TK_LT) *out_value = (lhs < rhs) ? 1 : 0;
        else if (e->op == RUST_TK_LE) *out_value = (lhs <= rhs) ? 1 : 0;
        else if (e->op == RUST_TK_GT) *out_value = (lhs > rhs) ? 1 : 0;
        else *out_value = (lhs >= rhs) ? 1 : 0;
        return 0;
    }
    rust_backend_add_diag(p, e->line, e->col, "unsupported Rust backend feature `bool binary operator`", "this Rust construct is not supported by the current backend bridge");
    return 1;
}

static int rust_backend_eval_stmt_list(
    RustParser *p,
    RustBackendEvalState *state,
    RustStmt *st,
    RustBackendLocal *locals,
    int *local_count,
    long long *ret_value,
    int *did_return
) {
    while (st) {
        if (st->kind == RUST_STMT_LET) {
            long long v = 0;
            int b = 0;
            int i;
            int kind = 0;
            if (!st->expr) {
                rust_backend_add_diag(p, st->line, st->col, "unsupported Rust backend feature `let without initializer`", "backend v1 requires initialized local bindings");
                return 1;
            }
            if (st->symbol_id == RUST_SYMBOL_INVALID) {
                rust_backend_add_diag(p, st->line, st->col, "backend local symbol missing", "resolver/typecheck contract broken before backend");
                return 1;
            }
            if (st->expr->kind == RUST_EXPR_BOOL ||
                (st->expr->kind == RUST_EXPR_UNARY && st->expr->op == RUST_TK_BANG) ||
                (st->expr->kind == RUST_EXPR_BINARY &&
                 (st->expr->op == RUST_TK_EQ || st->expr->op == RUST_TK_NE ||
                  st->expr->op == RUST_TK_LT || st->expr->op == RUST_TK_LE ||
                  st->expr->op == RUST_TK_GT || st->expr->op == RUST_TK_GE ||
                  st->expr->op == RUST_TK_LAND || st->expr->op == RUST_TK_LOR))) {
                if (rust_backend_eval_const_bool_expr(p, state, st->expr, locals, *local_count, &b) != 0) return 1;
                v = b ? 1 : 0;
                kind = 2;
            } else {
                if (rust_backend_eval_const_i32_expr(p, state, st->expr, locals, *local_count, &v) != 0) return 1;
                kind = 1;
            }
            for (i = 0; i < *local_count; i++) {
                if (locals[i].symbol_id == st->symbol_id) {
                    locals[i].value = v;
                    locals[i].kind = kind;
                    locals[i].has_value = 1;
                    break;
                }
            }
            if (i == *local_count) {
                if (*local_count >= 256) {
                    rust_backend_add_diag(p, st->line, st->col, "backend local table overflow", "reduce local bindings for backend v1");
                    return 1;
                }
                locals[*local_count].symbol_id = st->symbol_id;
                locals[*local_count].value = v;
                locals[*local_count].kind = kind;
                locals[*local_count].has_value = 1;
                (*local_count)++;
            }
        } else if (st->kind == RUST_STMT_ASSIGN) {
            int i;
            int kind = 1;
            long long v = 0;
            int b = 0;
            if (st->symbol_id == RUST_SYMBOL_INVALID || !rust_ast_symbol_is_mut_local(state->ast, st->symbol_id)) {
                rust_backend_add_diag(p, st->line, st->col, "unsupported Rust backend feature `assignment statement`", "constant backend requires assignment to a resolved mutable local");
                return 1;
            }
            if (st->expr->kind == RUST_EXPR_BOOL ||
                (st->expr->kind == RUST_EXPR_UNARY && st->expr->op == RUST_TK_BANG) ||
                (st->expr->kind == RUST_EXPR_BINARY &&
                 (st->expr->op == RUST_TK_EQ || st->expr->op == RUST_TK_NE ||
                  st->expr->op == RUST_TK_LT || st->expr->op == RUST_TK_LE ||
                  st->expr->op == RUST_TK_GT || st->expr->op == RUST_TK_GE ||
                  st->expr->op == RUST_TK_LAND || st->expr->op == RUST_TK_LOR))) {
                if (rust_backend_eval_const_bool_expr(p, state, st->expr, locals, *local_count, &b) != 0) return 1;
                v = b ? 1 : 0;
                kind = 2;
            } else {
                if (rust_backend_eval_const_i32_expr(p, state, st->expr, locals, *local_count, &v) != 0) return 1;
                kind = 1;
            }
            for (i = 0; i < *local_count; i++) {
                if (locals[i].symbol_id == st->symbol_id) {
                    locals[i].value = v;
                    locals[i].kind = kind;
                    locals[i].has_value = 1;
                    break;
                }
            }
            if (i == *local_count) {
                rust_backend_add_diag(p, st->line, st->col, "unsupported Rust backend feature `assignment to unknown local`", "assignment target must already be bound");
                return 1;
            }
        } else if (st->kind == RUST_STMT_RETURN) {
            if (!st->expr) {
                rust_backend_add_diag(p, st->line, st->col, "unsupported Rust backend feature `bare return`", "backend v1 requires `return <constant-i32-expression>;`");
                return 1;
            }
            if (rust_backend_eval_const_i32_expr(p, state, st->expr, locals, *local_count, ret_value) != 0) return 1;
            *did_return = 1;
            if (st->next) {
                rust_backend_add_diag(p, st->line, st->col, "unsupported Rust backend feature `statements after return`", "backend v1 requires return as final statement in reachable path");
                return 1;
            }
            return 0;
        } else if (st->kind == RUST_STMT_IF) {
            int cond = 0;
            if (rust_backend_eval_const_bool_expr(p, state, st->cond, locals, *local_count, &cond) != 0) return 1;
            if (cond) {
                if (rust_backend_eval_stmt_list(p, state, st->then_head, locals, local_count, ret_value, did_return) != 0) return 1;
            } else {
                if (rust_backend_eval_stmt_list(p, state, st->else_head, locals, local_count, ret_value, did_return) != 0) return 1;
            }
            if (!*did_return) {
                rust_backend_add_diag(p, st->line, st->col, "unsupported Rust backend feature `if path without return`", "backend v1 requires a constant path that returns i32");
                return 1;
            }
            if (st->next) {
                rust_backend_add_diag(p, st->line, st->col, "unsupported Rust backend feature `statements after resolved if-return`", "backend v1 requires return as final statement in reachable path");
                return 1;
            }
            return 0;
        } else if (st->kind == RUST_STMT_WHILE) {
            rust_backend_add_diag(p, st->line, st->col, "unsupported Rust backend feature `while statement`", "this Rust construct is not supported by the current backend bridge");
            return 1;
        } else if (st->kind == RUST_STMT_EXPR) {
            rust_backend_add_diag(p, st->line, st->col, "unsupported Rust backend feature `expression statement`", "this Rust construct is not supported by the current backend bridge");
            return 1;
        } else {
            rust_backend_add_diag(p, st->line, st->col, "unsupported Rust backend feature `statement kind`", "this Rust construct is not supported by the current backend bridge");
            return 1;
        }
        st = st->next;
    }
    return 0;
}

static int rust_backend_eval_const_function_i32(
    RustParser *p,
    RustBackendEvalState *state,
    RustSymbolId function_symbol_id,
    const RustBackendLocal *args,
    int arg_count,
    int line,
    int col,
    long long *out_value
) {
    const RustFunction *fn;
    RustBackendLocal locals[256];
    int local_count = 0;
    int did_return = 0;
    int saved_depth;
    int pi;
    if (!p || !state || !out_value) return 1;
    if (rust_backend_call_stack_contains(state, function_symbol_id)) {
        rust_backend_add_diag_code(p, "RUST-BACKEND-E0002", line, col, "recursive constant function call is not supported", "backend-v1 can only evaluate non-recursive constant function calls");
        return 1;
    }
    fn = rust_backend_find_function_by_symbol_id(state, function_symbol_id);
    if (!fn) {
        rust_backend_add_diag(p, line, col, "unsupported Rust backend feature `missing called function`", "resolver/typecheck contract broken before backend");
        return 1;
    }
    if (fn->num_params != arg_count) {
        rust_backend_add_diag(p, line, col, "unsupported Rust backend feature `call arity mismatch in backend-v1`", "resolver/typecheck contract broken before backend");
        return 1;
    }
    for (pi = 0; pi < fn->num_params; pi++) {
        if (fn->param_symbol_ids[pi] == RUST_SYMBOL_INVALID) {
            rust_backend_add_diag(p, line, col, "unsupported Rust backend feature `function parameter binding`", "resolver/typecheck contract broken before backend");
            return 1;
        }
        if (!args || !args[pi].has_value || args[pi].kind != 1) {
            rust_backend_add_diag(p, line, col, "unsupported Rust backend feature `non-constant call argument`", "backend-v1 currently binds only constant i32 call arguments");
            return 1;
        }
        if (local_count >= 256) {
            rust_backend_add_diag(p, line, col, "backend local table overflow", "reduce local/parameter bindings for backend v1");
            return 1;
        }
        locals[local_count].symbol_id = fn->param_symbol_ids[pi];
        locals[local_count].kind = 1;
        locals[local_count].value = args[pi].value;
        locals[local_count].has_value = 1;
        local_count++;
    }
    if (state->call_stack_len >= 256) {
        rust_backend_add_diag(p, line, col, "backend call stack overflow", "reduce backend-v1 constant call depth");
        return 1;
    }
    saved_depth = state->call_stack_len;
    state->call_stack[state->call_stack_len++] = function_symbol_id;
    if (rust_backend_eval_stmt_list(p, state, fn->body_head, locals, &local_count, out_value, &did_return) != 0) {
        state->call_stack_len = saved_depth;
        return 1;
    }
    state->call_stack_len = saved_depth;
    if (!did_return) {
        rust_backend_add_diag(p, line, col, "unsupported Rust backend feature `called function without return`", "backend-v1 requires called functions to constant-evaluate to i32");
        return 1;
    }
    return 0;
}

static int rust_backend_extract_const_main(RustParser *p, RustAst *ast, long long *ret_value) {
    RustFunction *fn;
    RustBackendLocal locals[256];
    int local_count = 0;
    int did_return = 0;
    RustBackendEvalState state;
    if (!p || !ast || !ret_value) return 1;
    fn = ast->functions;
    while (fn && strcmp(fn->name, "main") != 0) {
        fn = fn->next;
    }
    if (!fn) {
        rust_backend_add_diag(p, 1, 1, "unsupported Rust backend feature `missing main`", "backend v1 requires an entrypoint `fn main() -> i32`");
        return 1;
    }
    if (fn->num_params != 0) {
        rust_backend_add_diag(p, fn->name_line, fn->name_col, "unsupported Rust backend feature `main parameters`", "backend v1 requires `main` to take no parameters");
        return 1;
    }
    if (!fn->body_head) {
        rust_backend_add_diag(p, fn->name_line, fn->name_col, "unsupported Rust backend feature `empty main body`", "backend v1 requires let-bindings followed by a final return");
        return 1;
    }
    memset(&state, 0, sizeof(state));
    state.ast = ast;
    state.call_stack_len = 0;
    if (rust_backend_eval_stmt_list(p, &state, fn->body_head, locals, &local_count, ret_value, &did_return) != 0) {
        return 1;
    }
    if (!did_return) {
        rust_backend_add_diag(p, fn->name_line, fn->name_col, "unsupported Rust backend feature `missing return`", "backend v1 requires a final return");
        return 1;
    }
    return 0;
}

/* ================================================================ */
/* RUST → IR BRIDGE                                                 */
/*                                                                   */
/* Emit ZCC SSA IR from the Rust AST, mirroring the existing         */
/* rust_backend_emit_runtime_* functions but targeting the IR layer   */
/* instead of x86-64 assembly. This routes Rust programs through     */
/* the same optimization pipeline (DCE, constant folding, mem2reg,   */
/* LICM) as C programs.                                              */
/*                                                                   */
/* Activation: --rust-backend-ir flag in part5.c                     */
/* ================================================================ */

static int rust_ir_tmp_counter;
static char rust_ir_tmp_buf[32];
static char rust_ir_last[32];

static char *rust_ir_fresh(void) {
    sprintf(rust_ir_tmp_buf, "%%rt%d", rust_ir_tmp_counter++);
    { int i; for (i = 0; rust_ir_tmp_buf[i]; i++) rust_ir_last[i] = rust_ir_tmp_buf[i]; rust_ir_last[i] = 0; }
    return rust_ir_tmp_buf;
}

static void rust_ir_save(char *dst) {
    int i; for (i = 0; rust_ir_last[i]; i++) dst[i] = rust_ir_last[i]; dst[i] = 0;
}

static int rust_ir_label_counter;

/* Map Rust token operator to IR opcode */
static ir_op_t rust_ir_map_binop(int op) {
    switch (op) {
    case RUST_TK_PLUS:  return IR_ADD;
    case RUST_TK_MINUS: return IR_SUB;
    case RUST_TK_STAR:  return IR_MUL;
    case RUST_TK_SLASH: return IR_DIV;
    case RUST_TK_EQ:    return IR_EQ;
    case RUST_TK_NE:    return IR_NE;
    case RUST_TK_LT:    return IR_LT;
    case RUST_TK_LE:    return IR_LE;
    case RUST_TK_GT:    return IR_GT;
    case RUST_TK_GE:    return IR_GE;
    default:            return IR_NOP;
    }
}

static int *g_rust_symbol_types = NULL;

static long rust_double_to_bits(double d, int is_f32) {
    if (is_f32) {
        union {
            float f;
            unsigned int u;
        } uval;
        uval.f = (float)d;
        return (long)uval.u;
    } else {
        union {
            double d;
            unsigned long long u;
        } uval;
        uval.d = d;
        return (long)uval.u;
    }
}

static ir_type_t rust_map_ir_type(RustTypeKind tyk) {
    if (tyk == RUST_TYPE_F32) return IR_TY_F32;
    if (tyk == RUST_TYPE_F64) return IR_TY_F64;
    return IR_TY_I32;
}

static RustTypeKind rust_infer_expr_type(const RustAst *ast, const RustExpr *e, const int *sym_types) {
    if (!e) return RUST_TYPE_ERROR;
    if (e->kind == RUST_EXPR_NUM) return RUST_TYPE_I32;
    if (e->kind == RUST_EXPR_FLIT) return (RustTypeKind)e->num;
    if (e->kind == RUST_EXPR_BOOL) return RUST_TYPE_BOOL;
    if (e->kind == RUST_EXPR_IDENT) {
        if (sym_types && e->symbol_id != RUST_SYMBOL_INVALID) {
            return (RustTypeKind)sym_types[e->symbol_id];
        }
        return RUST_TYPE_ERROR;
    }
    if (e->kind == RUST_EXPR_UNARY) {
        if (e->op == RUST_TK_BANG) return RUST_TYPE_BOOL;
        return RUST_TYPE_ERROR;
    }
    if (e->kind == RUST_EXPR_BINARY) {
        if (rust_is_cmp_op(e->op) || rust_is_logic_op(e->op)) return RUST_TYPE_BOOL;
        return rust_infer_expr_type(ast, e->lhs, sym_types);
    }
    if (e->kind == RUST_EXPR_CALL) {
        const RustFunction *fn = rust_backend_find_function_by_symbol_in_ast(ast, e->call_callee_symbol_id);
        if (fn) {
            return rust_parse_type_kind_name(fn->ret_type);
        }
        return RUST_TYPE_ERROR;
    }
    return RUST_TYPE_ERROR;
}

/* Forward declarations */
static int rust_ir_emit_expr(const RustAst *ast, const RustExpr *e,
                              const RustBackendSlot *slots, int slot_count);
static int rust_ir_emit_stmt_list(const RustAst *ast, const RustStmt *st,
                                   RustBackendSlot *slots, int slot_count);
static int rust_ir_emit_function(const RustAst *ast, const RustFunction *fn);

/* ── Expression IR emission ──────────────────────────────────────── */
static int rust_ir_emit_expr(const RustAst *ast, const RustExpr *e,
                              const RustBackendSlot *slots, int slot_count) {
    if (!e) return 1;

    if (e->kind == RUST_EXPR_NUM) {
        char *dst = rust_ir_fresh();
        ZCC_EMIT_CONST(IR_TY_I32, dst, (long)e->num, e->line);
        return 0;
    }

    if (e->kind == RUST_EXPR_FLIT) {
        char *dst = rust_ir_fresh();
        ir_type_t ir_ty = (e->num == RUST_TYPE_F32) ? IR_TY_F32 : IR_TY_F64;
        long bits = rust_double_to_bits(e->f_val, ir_ty == IR_TY_F32);
        ZCC_EMIT_FCONST(ir_ty, dst, bits, e->line);
        return 0;
    }

    if (e->kind == RUST_EXPR_BOOL) {
        char *dst = rust_ir_fresh();
        ZCC_EMIT_CONST(IR_TY_I32, dst, e->bool_val ? 1 : 0, e->line);
        return 0;
    }

    if (e->kind == RUST_EXPR_IDENT) {
        int off;
        char slot_name[32];
        char *dst;
        if (!rust_backend_find_slot(slots, slot_count, e->symbol_id, &off, 0))
            return 1;
        sprintf(slot_name, "%%stack_%d", off * 2);
        dst = rust_ir_fresh();
        RustTypeKind tyk = RUST_TYPE_I32;
        if (g_rust_symbol_types && e->symbol_id != RUST_SYMBOL_INVALID) {
            tyk = (RustTypeKind)g_rust_symbol_types[e->symbol_id];
        }
        ir_type_t ir_ty = rust_map_ir_type(tyk);
        ZCC_EMIT_LOAD(ir_ty, dst, slot_name, e->line);
        return 0;
    }

    if (e->kind == RUST_EXPR_UNARY) {
        if (e->op == RUST_TK_BANG) {
            /* !expr → (expr == 0) */
            char lhs_tmp[32];
            char zero_tmp[32];
            char *dst;
            if (rust_ir_emit_expr(ast, e->lhs, slots, slot_count) != 0) return 1;
            rust_ir_save(lhs_tmp);
            dst = rust_ir_fresh();
            ZCC_EMIT_CONST(IR_TY_I32, dst, 0, e->line);
            rust_ir_save(zero_tmp);
            dst = rust_ir_fresh();
            ZCC_EMIT_BINARY(IR_EQ, IR_TY_I32, dst, lhs_tmp, zero_tmp, e->line);
            return 0;
        } else if (e->op == RUST_TK_MINUS) {
            /* -expr → (0 - expr) */
            char sub_zero[32], operand[32];
            char *dst;
            if (rust_ir_emit_expr(ast, e->lhs, slots, slot_count) != 0) return 1;
            rust_ir_save(operand);
            dst = rust_ir_fresh();
            ZCC_EMIT_CONST(IR_TY_I32, dst, 0, e->line);
            rust_ir_save(sub_zero);
            dst = rust_ir_fresh();
            ZCC_EMIT_BINARY(IR_SUB, IR_TY_I32, dst, sub_zero, operand, e->line);
            return 0;
        }
        return 1;
    }

    if (e->kind == RUST_EXPR_BINARY) {
        /* Short-circuit && and || */
        if (e->op == RUST_TK_LAND) {
            int id = rust_ir_label_counter++;
            char lbl_false[32], lbl_end[32];
            char lhs_tmp[32];
            char *dst;
            sprintf(lbl_false, ".Lri_and_f_%d", id);
            sprintf(lbl_end, ".Lri_and_e_%d", id);
            /* eval lhs */
            if (rust_ir_emit_expr(ast, e->lhs, slots, slot_count) != 0) return 1;
            rust_ir_save(lhs_tmp);
            { char *z = rust_ir_fresh();
              char zero_tmp[32];
              char *cmp;
              ZCC_EMIT_CONST(IR_TY_I32, z, 0, e->line);
              rust_ir_save(zero_tmp);
              cmp = rust_ir_fresh();
              ZCC_EMIT_BINARY(IR_EQ, IR_TY_I32, cmp, lhs_tmp, zero_tmp, e->line);
              ZCC_EMIT_BR_IF(cmp, lbl_false, e->line);
            }
            /* eval rhs */
            if (rust_ir_emit_expr(ast, e->rhs, slots, slot_count) != 0) return 1;
            rust_ir_save(lhs_tmp);
            { char *z = rust_ir_fresh();
              char zero_tmp[32];
              char *cmp;
              ZCC_EMIT_CONST(IR_TY_I32, z, 0, e->line);
              rust_ir_save(zero_tmp);
              cmp = rust_ir_fresh();
              ZCC_EMIT_BINARY(IR_EQ, IR_TY_I32, cmp, lhs_tmp, zero_tmp, e->line);
              ZCC_EMIT_BR_IF(cmp, lbl_false, e->line);
            }
            /* true path: result = 1 */
            dst = rust_ir_fresh();
            ZCC_EMIT_CONST(IR_TY_I32, dst, 1, e->line);
            ZCC_EMIT_BR(lbl_end, e->line);
            /* false path: result = 0 */
            ZCC_EMIT_LABEL(lbl_false, e->line);
            dst = rust_ir_fresh();
            ZCC_EMIT_CONST(IR_TY_I32, dst, 0, e->line);
            ZCC_EMIT_LABEL(lbl_end, e->line);
            return 0;
        }

        if (e->op == RUST_TK_LOR) {
            int id = rust_ir_label_counter++;
            char lbl_true[32], lbl_end[32];
            char lhs_tmp[32];
            char *dst;
            sprintf(lbl_true, ".Lri_or_t_%d", id);
            sprintf(lbl_end, ".Lri_or_e_%d", id);
            /* eval lhs */
            if (rust_ir_emit_expr(ast, e->lhs, slots, slot_count) != 0) return 1;
            rust_ir_save(lhs_tmp);
            ZCC_EMIT_BR_IF(lhs_tmp, lbl_true, e->line);
            /* eval rhs */
            if (rust_ir_emit_expr(ast, e->rhs, slots, slot_count) != 0) return 1;
            rust_ir_save(lhs_tmp);
            ZCC_EMIT_BR_IF(lhs_tmp, lbl_true, e->line);
            /* false path */
            dst = rust_ir_fresh();
            ZCC_EMIT_CONST(IR_TY_I32, dst, 0, e->line);
            ZCC_EMIT_BR(lbl_end, e->line);
            /* true path */
            ZCC_EMIT_LABEL(lbl_true, e->line);
            dst = rust_ir_fresh();
            ZCC_EMIT_CONST(IR_TY_I32, dst, 1, e->line);
            ZCC_EMIT_LABEL(lbl_end, e->line);
            return 0;
        }

        /* Standard binary ops */
        {
            char lhs_tmp[32];
            ir_op_t op;
            char *dst;
            if (rust_ir_emit_expr(ast, e->lhs, slots, slot_count) != 0) return 1;
            rust_ir_save(lhs_tmp);
            if (rust_ir_emit_expr(ast, e->rhs, slots, slot_count) != 0) return 1;
            op = rust_ir_map_binop(e->op);
            if (op == IR_NOP) return 1;

            RustTypeKind operand_tyk = rust_infer_expr_type(ast, e->lhs, g_rust_symbol_types);
            ir_type_t op_ir_ty = rust_map_ir_type(operand_tyk);

            if (op_ir_ty == IR_TY_F32 || op_ir_ty == IR_TY_F64) {
                if      (op == IR_ADD) op = IR_FADD;
                else if (op == IR_SUB) op = IR_FSUB;
                else if (op == IR_MUL) op = IR_FMUL;
                else if (op == IR_DIV) op = IR_FDIV;
                else if (op == IR_EQ)  op = IR_FCMP_OEQ;
                else if (op == IR_NE)  op = IR_FCMP_UNE;
                else if (op == IR_LT)  op = IR_FCMP_OLT;
                else if (op == IR_LE)  op = IR_FCMP_OLE;
                else if (op == IR_GT)  op = IR_FCMP_OGT;
                else if (op == IR_GE)  op = IR_FCMP_OGE;
            }

            ir_type_t res_ir_ty = op_ir_ty;
            if (rust_is_cmp_op(e->op)) {
                res_ir_ty = IR_TY_I32;
            }

            { char rhs_tmp[32]; rust_ir_save(rhs_tmp);
              dst = rust_ir_fresh();
              ZCC_EMIT_BINARY(op, res_ir_ty, dst, lhs_tmp, rhs_tmp, e->line);
            }
            return 0;
        }
    }

    if (e->kind == RUST_EXPR_CALL) {
        const RustFunction *callee;
        char fn_label[64];
        int ai;
        char *dst;
        char arg_tmps[256][32];
        if (!ast || e->call_callee_symbol_id == RUST_SYMBOL_INVALID) return 1;
        callee = rust_backend_find_function_by_symbol_in_ast(ast, e->call_callee_symbol_id);
        if (!callee) return 1;
        /* evaluate args first */
        for (ai = 0; ai < e->call_arg_count; ai++) {
            if (rust_ir_emit_expr(ast, e->call_args[ai], slots, slot_count) != 0) return 1;
            rust_ir_save(arg_tmps[ai]);
        }
        /* emit arg instructions contiguously */
        for (ai = 0; ai < e->call_arg_count; ai++) {
            RustTypeKind pty = rust_infer_expr_type(ast, e->call_args[ai], g_rust_symbol_types);
            ZCC_EMIT_ARG(rust_map_ir_type(pty), arg_tmps[ai], e->line);
        }
        rust_backend_runtime_function_label(fn_label, (int)sizeof(fn_label), callee);
        dst = rust_ir_fresh();
        RustTypeKind ret_tyk = rust_parse_type_kind_name(callee->ret_type);
        ZCC_EMIT_CALL(rust_map_ir_type(ret_tyk), dst, fn_label, e->line);
        return 0;
    }

    if (e->kind == RUST_EXPR_FIELD) {
        if (e->lhs && e->lhs->kind == RUST_EXPR_IDENT) {
            int off = 0;
            if (rust_backend_find_slot(slots, slot_count, e->lhs->symbol_id, &off, 0)) {
                int si = 0;
                for (si = 0; si < slot_count; si++) {
                    if (slots[si].symbol_id == e->lhs->symbol_id) break;
                }
                if (si < slot_count) {
                    const RustStruct *st = ast ? ast->structs : NULL;
                    int f_off = 0;
                    while (st) {
                        f_off = rust_find_field_offset(ast, st->name, e->field_name);
                        if (f_off >= 0) break;
                        st = st->next;
                    }
                    if (f_off < 0) f_off = 0;
                    if (slots[si].kind == RUST_SLOT_PTR) {
                        char slot_name[32];
                        char *ptr_tmp;
                        char *dst;
                        sprintf(slot_name, "%%stack_%d", off * 2);
                        ptr_tmp = rust_ir_fresh();
                        ZCC_EMIT_LOAD(IR_TY_PTR, ptr_tmp, slot_name, e->line);
                        dst = rust_ir_fresh();
                        if (f_off > 0) {
                            char off_tmp[32];
                            char *off_const = rust_ir_fresh();
                            char *addr_tmp;
                            ZCC_EMIT_CONST(IR_TY_I64, off_const, f_off, e->line);
                            rust_ir_save(off_tmp);
                            addr_tmp = rust_ir_fresh();
                            ZCC_EMIT_BINARY(IR_ADD, IR_TY_PTR, addr_tmp, ptr_tmp, off_tmp, e->line);
                            ZCC_EMIT_LOAD(IR_TY_I32, dst, addr_tmp, e->line);
                        } else {
                            ZCC_EMIT_LOAD(IR_TY_I32, dst, ptr_tmp, e->line);
                        }
                        return 0;
                    } else {
                        char slot_name[32];
                        char *dst;
                        sprintf(slot_name, "%%stack_%d", (off - f_off) * 2);
                        dst = rust_ir_fresh();
                        ZCC_EMIT_LOAD(IR_TY_I32, dst, slot_name, e->line);
                        return 0;
                    }
                }
            }
        }
        return 1;
    }

    if (e->kind == RUST_EXPR_METHOD_CALL) {
        char fn_label[64];
        char *dst;
        int ai;
        char arg_tmps[256][32];
        const RustStruct *st = ast ? ast->structs : NULL;
        fn_label[0] = 0;
        while (st) {
            if (rust_find_method_function_label(ast, st->name, e->field_name, fn_label, sizeof(fn_label))) {
                break;
            }
            st = st->next;
        }
        if (!fn_label[0]) {
            snprintf(fn_label, sizeof(fn_label), "%s", e->field_name);
        }
        if (e->lhs && e->lhs->kind == RUST_EXPR_IDENT) {
            int off = 0;
            if (!rust_backend_find_slot(slots, slot_count, e->lhs->symbol_id, &off, 0))
                return 1;
            char slot_name[32];
            char *addr_tmp;
            sprintf(slot_name, "%%stack_%d", off * 2);
            addr_tmp = rust_ir_fresh();
            if (g_emit_ir && g_ir_cur_func) {
                ir_emit(g_ir_cur_func, IR_ADDR, IR_TY_PTR, addr_tmp, slot_name, 0, 0, 0, e->line);
            }
            rust_ir_save(arg_tmps[0]);
        } else {
            return 1;
        }
        for (ai = 0; ai < e->call_arg_count; ai++) {
            if (rust_ir_emit_expr(ast, e->call_args[ai], slots, slot_count) != 0) return 1;
            rust_ir_save(arg_tmps[ai + 1]);
        }
        ZCC_EMIT_ARG(IR_TY_PTR, arg_tmps[0], e->line);
        for (ai = 0; ai < e->call_arg_count; ai++) {
            RustTypeKind pty = rust_infer_expr_type(ast, e->call_args[ai], g_rust_symbol_types);
            ZCC_EMIT_ARG(rust_map_ir_type(pty), arg_tmps[ai + 1], e->line);
        }
        dst = rust_ir_fresh();
        ZCC_EMIT_CALL(IR_TY_I32, dst, fn_label, e->line);
        return 0;
    }

    if (e->kind == RUST_EXPR_STRUCT_LIT || e->kind == RUST_EXPR_ENUM_CONSTRUCT) {
        char *dst = rust_ir_fresh();
        ZCC_EMIT_CONST(IR_TY_I32, dst, 0, e->line);
        return 0;
    }

    return 1; /* unsupported expression */
}

/* ── Statement list IR emission ──────────────────────────────────── */
static int rust_ir_emit_stmt_list(const RustAst *ast, const RustStmt *st,
                                   RustBackendSlot *slots, int slot_count) {
    while (st) {
        if (st->kind == RUST_STMT_LET) {
            int off;
            char slot_name[32];
            if (!rust_backend_find_slot(slots, slot_count, st->symbol_id, &off, 0))
                return 1;
            sprintf(slot_name, "%%stack_%d", off * 2);
            if (st->expr) {
                if (st->expr->kind == RUST_EXPR_STRUCT_LIT) {
                    int fi;
                    for (fi = 0; fi < st->expr->struct_field_count; fi++) {
                        int f_off = rust_find_field_offset(ast, st->expr->struct_name, st->expr->struct_field_names[fi]);
                        if (f_off < 0) f_off = fi * 4;
                        char fslot[32];
                        char fval[32];
                        sprintf(fslot, "%%stack_%d", (off - f_off) * 2);
                        if (rust_ir_emit_expr(ast, st->expr->struct_field_exprs[fi], slots, slot_count) != 0) return 1;
                        rust_ir_save(fval);
                        ZCC_EMIT_STORE(IR_TY_I32, fslot, fval, st->line);
                    }
                } else if (st->expr->kind == RUST_EXPR_ENUM_CONSTRUCT) {
                    int tag = rust_find_variant_tag(ast, st->expr->enum_name, st->expr->variant_name);
                    if (tag < 0) tag = 0;
                    char tag_slot[32];
                    char *tag_imm = rust_ir_fresh();
                    sprintf(tag_slot, "%%stack_%d", off * 2);
                    ZCC_EMIT_CONST(IR_TY_I32, tag_imm, tag, st->line);
                    ZCC_EMIT_STORE(IR_TY_I32, tag_slot, tag_imm, st->line);
                    if (st->expr->enum_payload) {
                        char pay_slot[32];
                        char pay_val[32];
                        sprintf(pay_slot, "%%stack_%d", (off - 8) * 2);
                        if (rust_ir_emit_expr(ast, st->expr->enum_payload, slots, slot_count) != 0) return 1;
                        rust_ir_save(pay_val);
                        ZCC_EMIT_STORE(IR_TY_I32, pay_slot, pay_val, st->line);
                    }
                } else {
                    char val_tmp[32];
                    if (rust_ir_emit_expr(ast, st->expr, slots, slot_count) != 0) return 1;
                    rust_ir_save(val_tmp);
                    RustTypeKind tyk = RUST_TYPE_I32;
                    if (g_rust_symbol_types && st->symbol_id != RUST_SYMBOL_INVALID) {
                        tyk = (RustTypeKind)g_rust_symbol_types[st->symbol_id];
                    }
                    ir_type_t ir_ty = rust_map_ir_type(tyk);
                    ZCC_EMIT_STORE(ir_ty, slot_name, val_tmp, st->line);
                }
            }
        } else if (st->kind == RUST_STMT_ASSIGN) {
            int off;
            char slot_name[32];
            char val_tmp[32];
            if (st->symbol_id == RUST_SYMBOL_INVALID) return 1;
            if (!rust_backend_find_slot(slots, slot_count, st->symbol_id, &off, 0))
                return 1;
            sprintf(slot_name, "%%stack_%d", off * 2);
            if (rust_ir_emit_expr(ast, st->expr, slots, slot_count) != 0) return 1;
            rust_ir_save(val_tmp);
            RustTypeKind tyk = RUST_TYPE_I32;
            if (g_rust_symbol_types && st->symbol_id != RUST_SYMBOL_INVALID) {
                tyk = (RustTypeKind)g_rust_symbol_types[st->symbol_id];
            }
            ir_type_t ir_ty = rust_map_ir_type(tyk);
            ZCC_EMIT_STORE(ir_ty, slot_name, val_tmp, st->line);
        } else if (st->kind == RUST_STMT_RETURN) {
            char val_tmp[32];
            if (rust_ir_emit_expr(ast, st->expr, slots, slot_count) != 0) return 1;
            rust_ir_save(val_tmp);
            RustTypeKind tyk = rust_infer_expr_type(ast, st->expr, g_rust_symbol_types);
            ir_type_t ir_ty = rust_map_ir_type(tyk);
            ZCC_EMIT_RET(ir_ty, val_tmp, st->line);
        } else if (st->kind == RUST_STMT_IF) {
            int id = rust_ir_label_counter++;
            char lbl_else[32], lbl_end[32];
            char cond_tmp[32];
            sprintf(lbl_else, ".Lri_else_%d", id);
            sprintf(lbl_end, ".Lri_endif_%d", id);
            /* condition */
            if (rust_ir_emit_expr(ast, st->cond, slots, slot_count) != 0) return 1;
            rust_ir_save(cond_tmp);
            /* if cond == 0 goto else */
            ZCC_EMIT_BR_IF(cond_tmp, lbl_else, st->line);
            /* then */
            if (rust_ir_emit_stmt_list(ast, st->then_head, slots, slot_count) != 0) return 1;
            ZCC_EMIT_BR(lbl_end, st->line);
            /* else */
            ZCC_EMIT_LABEL(lbl_else, st->line);
            if (st->else_head) {
                if (rust_ir_emit_stmt_list(ast, st->else_head, slots, slot_count) != 0) return 1;
            }
            ZCC_EMIT_LABEL(lbl_end, st->line);
        } else if (st->kind == RUST_STMT_WHILE) {
            int id = rust_ir_label_counter++;
            char lbl_start[32], lbl_end[32];
            char cond_tmp[32];
            sprintf(lbl_start, ".Lri_wstart_%d", id);
            sprintf(lbl_end, ".Lri_wend_%d", id);
            ZCC_EMIT_LABEL(lbl_start, st->line);
            /* condition */
            if (rust_ir_emit_expr(ast, st->cond, slots, slot_count) != 0) return 1;
            rust_ir_save(cond_tmp);
            /* if cond == 0 goto end */
            ZCC_EMIT_BR_IF(cond_tmp, lbl_end, st->line);
            /* body */
            if (rust_ir_emit_stmt_list(ast, st->body_head, slots, slot_count) != 0) return 1;
            ZCC_EMIT_BR(lbl_start, st->line);
            ZCC_EMIT_LABEL(lbl_end, st->line);
        } else if (st->kind == RUST_STMT_MATCH) {
            int match_id = rust_ir_label_counter++;
            char lbl_match_end[32];
            sprintf(lbl_match_end, ".Lri_matchend_%d", match_id);
            int target_off = 0;
            if (st->match_target && st->match_target->kind == RUST_EXPR_IDENT) {
                rust_backend_find_slot(slots, slot_count, st->match_target->symbol_id, &target_off, 0);
            }
            RustMatchArm *arm = st->match_arms;
            int arm_idx = 0;
            while (arm) {
                int arm_id = rust_ir_label_counter++;
                char lbl_next_arm[32];
                sprintf(lbl_next_arm, ".Lri_armnext_%d", arm_id);
                int tag = rust_find_variant_tag(ast, arm->enum_name, arm->variant_name);
                if (tag < 0) tag = arm_idx;
                char tag_slot[32];
                char *tag_val;
                char *tag_imm;
                char tag_imm_tmp[32];
                char *cmp_res;
                char *not_res;
                char zero_imm_tmp[32];
                char *z;
                sprintf(tag_slot, "%%stack_%d", target_off * 2);
                tag_val = rust_ir_fresh();
                ZCC_EMIT_LOAD(IR_TY_I32, tag_val, tag_slot, st->line);
                tag_imm = rust_ir_fresh();
                ZCC_EMIT_CONST(IR_TY_I32, tag_imm, tag, st->line);
                rust_ir_save(tag_imm_tmp);
                cmp_res = rust_ir_fresh();
                ZCC_EMIT_BINARY(IR_EQ, IR_TY_I32, cmp_res, tag_val, tag_imm_tmp, st->line);
                z = rust_ir_fresh();
                ZCC_EMIT_CONST(IR_TY_I32, z, 0, st->line);
                rust_ir_save(zero_imm_tmp);
                not_res = rust_ir_fresh();
                ZCC_EMIT_BINARY(IR_EQ, IR_TY_I32, not_res, cmp_res, zero_imm_tmp, st->line);
                ZCC_EMIT_BR_IF(not_res, lbl_next_arm, st->line);

                if (arm->binding_symbol_id != RUST_SYMBOL_INVALID) {
                    int bind_off = 0;
                    if (rust_backend_find_slot(slots, slot_count, arm->binding_symbol_id, &bind_off, 0)) {
                        char payload_slot[32];
                        char bind_slot[32];
                        char *pay_val;
                        sprintf(payload_slot, "%%stack_%d", (target_off - 8) * 2);
                        sprintf(bind_slot, "%%stack_%d", bind_off * 2);
                        pay_val = rust_ir_fresh();
                        ZCC_EMIT_LOAD(IR_TY_I32, pay_val, payload_slot, st->line);
                        ZCC_EMIT_STORE(IR_TY_I32, bind_slot, pay_val, st->line);
                    }
                }
                if (arm->body_head) {
                    if (rust_ir_emit_stmt_list(ast, arm->body_head, slots, slot_count) != 0) return 1;
                }
                ZCC_EMIT_BR(lbl_match_end, st->line);
                ZCC_EMIT_LABEL(lbl_next_arm, st->line);
                arm = arm->next;
                arm_idx++;
            }
            ZCC_EMIT_LABEL(lbl_match_end, st->line);
        } else if (st->kind == RUST_STMT_EXPR) {
            if (rust_ir_emit_expr(ast, st->expr, slots, slot_count) != 0) return 1;
        } else {
            return 1; /* unsupported statement */
        }
        st = st->next;
    }
    return 0;
}

/* ── Function IR emission ────────────────────────────────────────── */
static int rust_ir_emit_function(const RustAst *ast, const RustFunction *fn) {
    RustBackendSlot slots[256];
    int slot_count = 0;
    int next_off = -4;
    int pi;
    char fn_label[64];

    if (!fn) return 1;

    /* Collect parameter slots */
    for (pi = 0; pi < fn->num_params; pi++) {
        if (slot_count >= 256) return 1;
        slots[slot_count].symbol_id = fn->param_symbol_ids[pi];
        slots[slot_count].offset = next_off;
        slots[slot_count].kind = 1;
        slot_count++;
        next_off -= 4;
    }
    /* Collect local variable slots */
    { RustParser tmp_p;
      int alloc_bytes = -next_off;
      memset(&tmp_p, 0, sizeof(tmp_p));
      if (rust_backend_collect_runtime_slots_from_stmt_list(&tmp_p, slots, &slot_count, &alloc_bytes, fn->body_head, ast) != 0) return 1;
    }

    rust_ir_tmp_counter = 0;
    rust_ir_last[0] = 0;

    rust_backend_runtime_function_label(fn_label, (int)sizeof(fn_label), fn);
    RustTypeKind ret_tyk = rust_parse_type_kind_name(fn->ret_type);
    ir_type_t ret_ir_ty = rust_map_ir_type(ret_tyk);
    ZCC_IR_FUNC_BEGIN(fn_label, ret_ir_ty, fn->num_params, slot_count * 8);
    if (g_ir_cur_func) {
        for (pi = 0; pi < fn->num_params; pi++) {
            RustTypeKind tyk = RUST_TYPE_I32;
            if (g_rust_symbol_types && fn->param_symbol_ids[pi] != RUST_SYMBOL_INVALID) {
                tyk = (RustTypeKind)g_rust_symbol_types[fn->param_symbol_ids[pi]];
            }
            g_ir_cur_func->param_types[pi] = rust_map_ir_type(tyk);
        }
    }

    /* Emit body */
    if (rust_ir_emit_stmt_list(ast, fn->body_head, slots, slot_count) != 0) return 1;

    /* Fallback return if function doesn't end with return */
    if (!rust_backend_stmt_list_ends_with_return(fn->body_head)) {
        char *z = rust_ir_fresh();
        if (ret_ir_ty == IR_TY_F32 || ret_ir_ty == IR_TY_F64) {
            long bits = rust_double_to_bits(0.0, ret_ir_ty == IR_TY_F32);
            ZCC_EMIT_FCONST(ret_ir_ty, z, bits, fn->name_line);
        } else {
            ZCC_EMIT_CONST(ret_ir_ty, z, 0, fn->name_line);
        }
        ZCC_EMIT_RET(ret_ir_ty, z, fn->name_line);
    }

    ZCC_IR_FUNC_END();
    return 0;
}

/* ── Program IR emission ─────────────────────────────────────────── */
static int rust_ir_emit_program(const RustAst *ast) {
    const RustFunction *fn;
    if (!ast) return 1;
    rust_ir_label_counter = 0;
    fn = ast->functions;
    while (fn) {
        if (rust_ir_emit_function(ast, fn) != 0) return 1;
        fn = fn->next;
    }
    return 0;
}

int rust_backend_bridge_compile_file(const char *filename, const char *source, int source_len, const char *output_file, int compile_only, int strict_let_annotations, int strict_function_signatures) {
    RustParser p;
    RustAst *ast;
    RustResolveContext rctx;
    RustTypecheckContext tctx;
    long long ret_value = 0;
    FILE *out;
    char asm_file[256];
    char cmd[512];
    int ret;
    int al;
    int stop_at_asm = 0;
    const RustFunction *main_fn = 0;

    memset(&p, 0, sizeof(p));
    p.filename = filename;
    p.src = source;
    p.len = source_len;
    p.line = 1;
    p.col = 1;
    ast = rust_parse_program_internal(&p);
    if (p.num_diags > 0) {
        rust_print_diags(filename, p.diags, p.num_diags);
        return 1;
    }
    memset(&rctx, 0, sizeof(rctx));
    rctx.filename = filename;
    rctx.ast = ast;
    rctx.diags = p.diags;
    rctx.num_diags = &p.num_diags;
    rctx.max_diags = 256;
    if (rust_resolve_names(&rctx) != 0) {
        rust_print_diags(filename, p.diags, p.num_diags);
        free(rctx.symbols);
        return 1;
    }
    memset(&tctx, 0, sizeof(tctx));
    tctx.filename = filename;
    tctx.ast = ast;
    tctx.diags = p.diags;
    tctx.num_diags = &p.num_diags;
    tctx.max_diags = 256;
    tctx.symbols = rctx.symbols;
    tctx.symbol_count = rctx.symbol_count;
    tctx.symbol_types_len = rctx.symbol_count + 1;
    tctx.symbol_types = (int *)calloc((size_t)tctx.symbol_types_len, sizeof(int));
    tctx.strict_let_annotations = strict_let_annotations ? 1 : 0;
    tctx.strict_function_signatures = strict_function_signatures ? 1 : 0;
    if (!tctx.symbol_types) {
        rust_backend_add_diag(&p, 0, 0, "backend bridge allocation failed", "try again with more memory");
        rust_print_diags(filename, p.diags, p.num_diags);
        free(rctx.symbols);
        return 1;
    }
    if (rust_typecheck(&tctx) != 0) {
        rust_print_diags(filename, p.diags, p.num_diags);
        free(tctx.symbol_types);
        free(rctx.symbols);
        return 1;
    }

    strncpy(asm_file, output_file, 250);
    al = 0;
    while (asm_file[al]) al++;
    if (al >= 2 && asm_file[al - 2] == '.' && asm_file[al - 1] == 's') {
        stop_at_asm = 1;
    } else {
        asm_file[al] = '.';
        asm_file[al + 1] = 's';
        asm_file[al + 2] = 0;
    }
    out = fopen(asm_file, "w");
    if (!out) {
        rust_backend_add_diag(&p, 0, 0, "cannot write backend assembly output", "check output path permissions");
        rust_print_diags(filename, p.diags, p.num_diags);
        free(tctx.symbol_types);
        free(rctx.symbols);
        return 1;
    }
    main_fn = rust_backend_find_main_function(ast);
    if ((main_fn || stop_at_asm || compile_only) && rust_backend_runtime_program_supported(ast)) {
        g_rust_symbol_types = tctx.symbol_types;
        int err = rust_backend_emit_runtime_program(out, &p, ast);
        g_rust_symbol_types = NULL;
        if (err != 0) {
            fclose(out);
            rust_print_diags(filename, p.diags, p.num_diags);
            free(tctx.symbol_types);
            free(rctx.symbols);
            return 1;
        }
    } else {
        if (rust_backend_extract_const_main(&p, ast, &ret_value) != 0) {
            fclose(out);
            rust_print_diags(filename, p.diags, p.num_diags);
            free(tctx.symbol_types);
            free(rctx.symbols);
            return 1;
        }
        fprintf(out, ".text\n");
        fprintf(out, ".globl main\n");
        fprintf(out, "main:\n");
        fprintf(out, "    movl $%lld, %%eax\n", ret_value);
        fprintf(out, "    ret\n");
    }
    fclose(out);

    if (!stop_at_asm) {
        if (compile_only) {
            sprintf(cmd, "gcc -O0 -w -fno-asynchronous-unwind-tables -Wa,--noexecstack -fno-unwind-tables -c -o %s %s 2>&1", output_file, asm_file);
        } else {
            sprintf(cmd, "gcc -O0 -w -fno-asynchronous-unwind-tables -Wa,--noexecstack -fno-unwind-tables -o %s %s -lm -lpthread -ldl 2>&1", output_file, asm_file);
        }
        ret = system(cmd);
        if (ret != 0) {
            rust_backend_add_diag(&p, 0, 0, "backend assembly/linking failed", "check toolchain and output permissions");
            rust_print_diags(filename, p.diags, p.num_diags);
            free(tctx.symbol_types);
            free(rctx.symbols);
            return 1;
        }
    }
    free(tctx.symbol_types);
    free(rctx.symbols);
    return 0;
}

/* ================================================================ */
/* Rust → IR Bridge Entry Point                                      */
/*                                                                   */
/* Called from part5.c when --rust-backend-ir is set.                 */
/* Performs: parse → resolve → typecheck → IR emit (via ZCC_EMIT_*)  */
/* IR text is dumped to stderr for inspection; IR module is left in   */
/* g_ir_module for the caller to further process or discard.          */
/* ================================================================ */
int rust_backend_ir_compile_file(const char *filename, const char *source, int source_len, int strict_let_annotations, int strict_function_signatures) {
    RustParser p;
    RustAst *ast;
    RustResolveContext rctx;
    RustTypecheckContext tctx;

    memset(&p, 0, sizeof(p));
    p.filename = filename;
    p.src = source;
    p.len = source_len;
    p.line = 1;
    p.col = 1;

    ast = rust_parse_program_internal(&p);
    if (p.num_diags > 0) {
        rust_print_diags(filename, p.diags, p.num_diags);
        return 1;
    }

    memset(&rctx, 0, sizeof(rctx));
    rctx.filename = filename;
    rctx.ast = ast;
    rctx.diags = p.diags;
    rctx.num_diags = &p.num_diags;
    rctx.max_diags = 256;
    if (rust_resolve_names(&rctx) != 0) {
        rust_print_diags(filename, p.diags, p.num_diags);
        free(rctx.symbols);
        return 1;
    }

    memset(&tctx, 0, sizeof(tctx));
    tctx.filename = filename;
    tctx.ast = ast;
    tctx.diags = p.diags;
    tctx.num_diags = &p.num_diags;
    tctx.max_diags = 256;
    tctx.symbols = rctx.symbols;
    tctx.symbol_count = rctx.symbol_count;
    tctx.symbol_types_len = rctx.symbol_count + 1;
    tctx.symbol_types = (int *)calloc((size_t)tctx.symbol_types_len, sizeof(int));
    tctx.strict_let_annotations = strict_let_annotations;
    tctx.strict_function_signatures = strict_function_signatures;
    if (!tctx.symbol_types) {
        rust_print_diags(filename, p.diags, p.num_diags);
        free(rctx.symbols);
        return 1;
    }
    if (rust_typecheck(&tctx) != 0) {
        rust_print_diags(filename, p.diags, p.num_diags);
        free(tctx.symbol_types);
        free(rctx.symbols);
        return 1;
    }

    /* Initialize IR module */
    g_emit_ir = 1;
    if (!g_ir_module) g_ir_module = ir_module_create();

    /* Emit IR from Rust AST */
    g_rust_symbol_types = tctx.symbol_types;
    if (rust_ir_emit_program(ast) != 0) {
        g_rust_symbol_types = NULL;
        free(tctx.symbol_types);
        free(rctx.symbols);
        return 1;
    }
    g_rust_symbol_types = NULL;

    /* Dump IR text to stderr for inspection */
    if (g_ir_module) {
        ir_module_emit_text(g_ir_module, stderr);
    }

    free(tctx.symbol_types);
    free(rctx.symbols);
    return 0;
}
