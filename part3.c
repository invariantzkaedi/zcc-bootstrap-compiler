#ifndef ZCC_AST_BRIDGE_H
/* Exclusively for standalone IDE analysis */
#include "part1.c"
#endif
#include "zcc_telemetry.h"

/* ================================================================ */
/* PARSER                                                            */
/* ================================================================ */

static Type *find_struct(Compiler *cc, char *tag);
static char g_current_namespace[1024] = {0};

static void zcc_validate_alignof_operand(Compiler *cc, Type *t) {
    if (!t) return;
    if (t->kind == TY_FUNC) {
        error(cc, "_Alignof cannot be applied to a function type");
    } else if (t->kind == TY_VOID) {
        error(cc, "_Alignof cannot be applied to an incomplete type 'void'");
    } else if ((t->kind == TY_STRUCT || t->kind == TY_UNION) && !t->is_complete) {
        error(cc, "_Alignof cannot be applied to an incomplete struct/union type");
    }
}

static void resolve_cpp_identifiers(Compiler *cc) {
    while (cc->tk == TK_IDENT && peek_token(cc) == TK_COLON_COLON) {
        char merged_name[MAX_IDENT * 2];
        snprintf(merged_name, sizeof(merged_name), "%.120s_", cc->tk_text);
        next_token(cc); /* consume current identifier */
        next_token(cc); /* consume :: */
        if (cc->tk == TK_TILDE) {
            next_token(cc); /* consume ~ */
            strncat(merged_name, "destructor_", MAX_IDENT - strlen(merged_name) - 1);
        }
        if (cc->tk == TK_IDENT) {
            strncat(merged_name, cc->tk_text, MAX_IDENT - strlen(merged_name) - 1);
            strncpy(cc->tk_text, merged_name, MAX_IDENT - 1);
            cc->tk_text[MAX_IDENT - 1] = 0;
            cc->tk = TK_IDENT;
        } else {
            error(cc, "expected identifier after '::'");
            break;
        }
    }
}

static int is_type_token(Compiler *cc) {
    resolve_cpp_identifiers(cc);
    if (cc->tk >= TK_INT && cc->tk <= TK_DOUBLE) return 1;
    if (cc->tk >= TK_STATIC && cc->tk <= TK_INLINE) return 1;
    if (cc->tk == TK_ALIGNAS) return 1;
    if (cc->tk == TK_THREAD_LOCAL) return 1;
    if (cc->tk == TK_COMPLEX) return 1;
    if (cc->tk == TK_STRUCT) return 1;
    if (cc->tk == TK_UNION) return 1;
    if (cc->tk == TK_ENUM) return 1;
    if (cc->tk == TK_TYPEDEF) return 1;
    if (cc->tk == TK_TYPEOF) return 1;
    if (cc->tk == TK_AUTO_TYPE) return 1;
    if (cc->tk == TK_ATOMIC) return 1;
    if (cc->tk == TK_IDENT) {
        Symbol *sym;
        sym = scope_find(cc, cc->tk_text);
        if (sym) {
            if (sym->is_typedef) return 1;
            return 0;
        }
        if (g_current_namespace[0]) {
            char lookup_tag[MAX_IDENT * 2];
            sprintf(lookup_tag, "%.120s_%.120s", g_current_namespace, cc->tk_text);
            if (find_struct(cc, lookup_tag)) return 1;
        }
        if (find_struct(cc, cc->tk_text)) return 1;
    }
    return 0;
}

static Type *find_struct(Compiler *cc, char *tag) {
    int i;
    for (i = 0; i < cc->num_structs; i++) {
        if (strcmp(cc->structs[i]->tag, tag) == 0) return cc->structs[i];
    }
    return 0;
}

static void register_struct(Compiler *cc, Type *t) {
    if (cc->num_structs < MAX_STRUCTS) {
        cc->structs[cc->num_structs] = t;
        cc->num_structs++;
    }
}

/* ---------------------------------------------------------------- */
/* Parse struct/union body                                           */
/* ---------------------------------------------------------------- */

Type *parse_type(Compiler *cc);
Type *parse_declarator(Compiler *cc, Type *base, char *name_out);
static void parse_or_skip_gcc_attributes(Compiler *cc, Type *dtype);
static Type *inject_attribute_parser(Compiler *cc, Type *dtype);
#include "zcc_c11_c23.h"
static long long parse_const_expr_ternary(Compiler *cc);
static Node *ensure_type(Compiler *cc, Node *n, Type *ty);
static long long parse_const_expr_lor(Compiler *cc);
static long long parse_const_expr_land(Compiler *cc);
static long long parse_const_expr_bor(Compiler *cc);
static long long parse_const_expr_bxor(Compiler *cc);
static long long parse_const_expr_band(Compiler *cc);
static long long parse_const_expr_eq(Compiler *cc);
static long long parse_const_expr_rel(Compiler *cc);
static long long parse_const_expr_shift(Compiler *cc);
static long long parse_const_expr_add(Compiler *cc);
static long long parse_const_expr_mul(Compiler *cc);
static long long parse_const_expr_unary(Compiler *cc);
static long long parse_const_expr_primary(Compiler *cc);

static long long parse_const_expr(Compiler *cc) { return parse_const_expr_ternary(cc); }

static long long parse_const_expr_ternary(Compiler *cc) {
    long long val = parse_const_expr_lor(cc);
    if (cc->tk == TK_QUESTION) {
        next_token(cc);
        long long t_val = parse_const_expr(cc);
        expect(cc, TK_COLON);
        long long f_val = parse_const_expr_ternary(cc);
        return val ? t_val : f_val;
    }
    return val;
}
static long long parse_const_expr_lor(Compiler *cc) {
    long long val = parse_const_expr_land(cc);
    while (cc->tk == TK_LOR) { next_token(cc); long long rhs = parse_const_expr_land(cc); val = val || rhs; }
    return val;
}
static long long parse_const_expr_land(Compiler *cc) {
    long long val = parse_const_expr_bor(cc);
    while (cc->tk == TK_LAND) { next_token(cc); long long rhs = parse_const_expr_bor(cc); val = val && rhs; }
    return val;
}
static long long parse_const_expr_bor(Compiler *cc) {
    long long val = parse_const_expr_bxor(cc);
    while (cc->tk == TK_PIPE) { next_token(cc); val |= parse_const_expr_bxor(cc); }
    return val;
}
static long long parse_const_expr_bxor(Compiler *cc) {
    long long val = parse_const_expr_band(cc);
    while (cc->tk == TK_CARET) { next_token(cc); val ^= parse_const_expr_band(cc); }
    return val;
}
static long long parse_const_expr_band(Compiler *cc) {
    long long val = parse_const_expr_eq(cc);
    while (cc->tk == TK_AMP) { next_token(cc); val &= parse_const_expr_eq(cc); }
    return val;
}
static long long parse_const_expr_eq(Compiler *cc) {
    long long val = parse_const_expr_rel(cc);
    while (cc->tk == TK_EQ || cc->tk == TK_NE) {
        int tk = cc->tk; next_token(cc);
        if (tk == TK_EQ) val = (val == parse_const_expr_rel(cc));
        else val = (val != parse_const_expr_rel(cc));
    }
    return val;
}
static long long parse_const_expr_rel(Compiler *cc) {
    long long val = parse_const_expr_shift(cc);
    while (cc->tk == TK_LT || cc->tk == TK_GT || cc->tk == TK_LE || cc->tk == TK_GE) {
        int tk = cc->tk; next_token(cc);
        if (tk == TK_LT) val = (val < parse_const_expr_shift(cc));
        else if (tk == TK_GT) val = (val > parse_const_expr_shift(cc));
        else if (tk == TK_LE) val = (val <= parse_const_expr_shift(cc));
        else val = (val >= parse_const_expr_shift(cc));
    }
    return val;
}
static long long parse_const_expr_shift(Compiler *cc) {
    long long val = parse_const_expr_add(cc);
    while (cc->tk == TK_SHL || cc->tk == TK_SHR) {
        int tk = cc->tk; next_token(cc);
        if (tk == TK_SHL) val <<= parse_const_expr_add(cc);
        else val >>= parse_const_expr_add(cc);
    }
    return val;
}
static long long parse_const_expr_add(Compiler *cc) {
    long long val = parse_const_expr_mul(cc);
    while (cc->tk == TK_PLUS || cc->tk == TK_MINUS) {
        int tk = cc->tk; next_token(cc);
        if (tk == TK_PLUS) val += parse_const_expr_mul(cc);
        else val -= parse_const_expr_mul(cc);
    }
    return val;
}
static long long parse_const_expr_mul(Compiler *cc) {
    long long val = parse_const_expr_unary(cc);
    while (cc->tk == TK_STAR || cc->tk == TK_SLASH || cc->tk == TK_PERCENT) {
        int tk = cc->tk; next_token(cc);
        long long rhs = parse_const_expr_unary(cc);
        if (tk == TK_STAR) val *= rhs;
        else if (tk == TK_SLASH) { if (rhs) val /= rhs; }
        else if (tk == TK_PERCENT) { if (rhs) val %= rhs; }
    }
    return val;
}
static StructField *find_struct_member(Type *type, const char *name, long long *out_offset);
static long long parse_const_expr_unary(Compiler *cc) {
    if (cc->tk == TK_IDENT && strcmp(cc->tk_text, "__builtin_offsetof") == 0) {
        next_token(cc);
        expect(cc, TK_LPAREN);
        Type *st = parse_type(cc);
        char dummy[128];
        st = parse_declarator(cc, st, dummy);
        expect(cc, TK_COMMA);
        long long offset = 0;
        while (cc->tk == TK_IDENT) {
            char member[128];
            strncpy(member, cc->tk_text, 127);
            member[127] = 0;
            next_token(cc);
            long long sub_off = 0;
            StructField *f = find_struct_member(st, member, &sub_off);
            offset += sub_off;
            if (f) st = f->type;
            if (cc->tk == TK_DOT) next_token(cc);
            else break;
        }
        expect(cc, TK_RPAREN);
        return offset;
    }
    if (cc->tk == TK_LPAREN) {
        int is_cast = 0;
        int ptk = peek_token(cc);
        int curr_tk = cc->tk;
        char curr_txt[MAX_IDENT];
        strncpy(curr_txt, cc->tk_text, MAX_IDENT - 1);
        cc->tk = ptk;
        strncpy(cc->tk_text, cc->peek_text, MAX_IDENT - 1);
        if (is_type_token(cc)) is_cast = 1;
        cc->tk = curr_tk;
        strncpy(cc->tk_text, curr_txt, MAX_IDENT - 1);
        
        if (is_cast) {
            next_token(cc); /* consume ( */
            Type *st = parse_type(cc);
            char dummy[128];
            st = parse_declarator(cc, st, dummy);
            expect(cc, TK_RPAREN);
            return parse_const_expr_unary(cc);
        }
    }
    if (cc->tk == TK_MINUS) { next_token(cc); return -parse_const_expr_unary(cc); }
    if (cc->tk == TK_PLUS) { next_token(cc); return parse_const_expr_unary(cc); }
    if (cc->tk == TK_TILDE) { next_token(cc); return ~parse_const_expr_unary(cc); }
    if (cc->tk == TK_BANG) { next_token(cc); return !parse_const_expr_unary(cc); }
    if (cc->tk == TK_SIZEOF) {
        int has_paren = 0;
        next_token(cc);
        if (cc->tk == TK_LPAREN) {
            has_paren = 1;
            next_token(cc);
            if (is_type_token(cc)) {
                Type *st = parse_type(cc);
                char dummy[128];
                st = parse_declarator(cc, st, dummy);
                expect(cc, TK_RPAREN);
                return type_size(st);
            }
        }
        /* sizeof(expr) or sizeof expr — handle identifier with member access (->, .) and [] subscripts */
        int inner_parens = 0;
        while (cc->tk == TK_LPAREN) { inner_parens++; next_token(cc); }
        if (cc->tk == TK_IDENT) {
            Symbol *sym = scope_find(cc, cc->tk_text);
            if (sym && sym->type) {
                Type *t = sym->type;
                next_token(cc); /* consume identifier */
                for (;;) {
                    if (cc->tk == TK_RPAREN && inner_parens > 0) {
                        inner_parens--;
                        next_token(cc);
                    } else if (cc->tk == TK_LBRACKET) {
                        next_token(cc); /* consume [ */
                        parse_const_expr(cc); /* consume index expression */
                        expect(cc, TK_RBRACKET); /* consume ] */
                        if (t && t->kind == TY_ARRAY && t->base) {
                            t = t->base;
                        } else if (t && t->kind == TY_PTR && t->base) {
                            t = t->base;
                        } else {
                            error(cc, "subscripted value is neither array nor pointer");
                        }
                    } else if (cc->tk == TK_ARROW) {
                        next_token(cc); /* consume -> */
                        if (t && t->kind == TY_PTR && t->base) {
                            t = t->base;
                        }
                        if (cc->tk == TK_IDENT && t) {
                            long long offset = 0;
                            StructField *f = find_struct_member(t, cc->tk_text, &offset);
                            if (f) t = f->type;
                            next_token(cc);
                        }
                    } else if (cc->tk == TK_DOT) {
                        next_token(cc); /* consume . */
                        if (cc->tk == TK_IDENT && t) {
                            long long offset = 0;
                            StructField *f = find_struct_member(t, cc->tk_text, &offset);
                            if (f) t = f->type;
                            next_token(cc);
                        }
                    } else {
                        break;
                    }
                }
                while (cc->tk == TK_RPAREN && inner_parens > 0) { inner_parens--; next_token(cc); }
                if (has_paren) expect(cc, TK_RPAREN);
                return type_size(t);
            }
        }
        if (cc->tk == TK_STR) {
            int sz = cc->tk_str_len + 1;
            next_token(cc);
            if (has_paren) expect(cc, TK_RPAREN);
            return sz;
        }
        long long v = parse_const_expr(cc);
        if (has_paren) expect(cc, TK_RPAREN);
        return v;
    }
    if (cc->tk == TK_ALIGNOF) {
        int has_paren = 0;
        next_token(cc);
        if (cc->tk == TK_LPAREN) {
            has_paren = 1;
            next_token(cc);
            if (is_type_token(cc)) {
                Type *st = parse_type(cc);
                char dummy[128];
                st = parse_declarator(cc, st, dummy);
                expect(cc, TK_RPAREN);
                zcc_validate_alignof_operand(cc, st);
                return type_align(st);
            }
        }
        if (cc->tk == TK_IDENT) {
            Symbol *sym = scope_find(cc, cc->tk_text);
            if (sym && sym->type) {
                next_token(cc);
                if (has_paren) expect(cc, TK_RPAREN);
                zcc_validate_alignof_operand(cc, sym->type);
                return type_align(sym->type);
            }
        }
        parse_const_expr(cc);
        if (has_paren) expect(cc, TK_RPAREN);
        return 8;
    }
    return parse_const_expr_primary(cc);
}
static int g_const_expr_nonconst = 0;

static long long parse_const_expr_primary(Compiler *cc) {
    if (cc->tk == TK_LPAREN) {
        long long val;
        next_token(cc);
        val = parse_const_expr(cc);
        expect(cc, TK_RPAREN);
        return val;
    }
    if (cc->tk == TK_NUM || cc->tk == TK_CHAR_LIT) {
        long long val = cc->tk_val;
        next_token(cc);
        return val;
    }
    if (cc->tk == TK_IDENT) {
        char bname[64];
        Symbol *sym = scope_find(cc, cc->tk_text);
        if (sym && sym->is_enum_const) {
            long long val = sym->enum_val;
            next_token(cc);
            return val;
        }
        strncpy(bname, cc->tk_text, 63); bname[63] = '\0';
        next_token(cc);
        if (cc->tk == TK_LPAREN) {
            long long a0 = 0, a1 = 0, out_v = 0;
            extern int zcc_eval_const_bit_builtin(const char*, long long, long long*), zcc_eval_const_bit_builtin2(const char*, long long, long long, long long*);
            next_token(cc);
            if (cc->tk != TK_RPAREN) {
                a0 = parse_const_expr(cc);
                if (cc->tk == TK_COMMA) {
                    next_token(cc);
                    a1 = parse_const_expr(cc);
                    expect(cc, TK_RPAREN);
                    if (zcc_eval_const_bit_builtin2(bname, a0, a1, &out_v)) return out_v;
                    g_const_expr_nonconst = 1;
                    return 0;
                }
            }
            expect(cc, TK_RPAREN);
            if (zcc_eval_const_bit_builtin(bname, a0, &out_v)) return out_v;
            g_const_expr_nonconst = 1;
            return 0;
        }
        g_const_expr_nonconst = 1;
        return 0;
    }
    g_const_expr_nonconst = 1;
    next_token(cc);
    return 0;
}

static Type *parse_struct_or_union_body(Compiler *cc, Type *stype, int is_union);

static Type *parse_struct_or_union(Compiler *cc, int is_union) {
    Type *stype;
    char tag[MAX_IDENT];
    int has_tag;
    int local_is_packed = 0;
    int local_explicit_align = 0;
    Type attr_collector;

    has_tag = 0;
    tag[0] = 0;
    memset(&attr_collector, 0, sizeof(Type));

    /* Consume lexer-set pending attributes */
    if (cc->pending_packed) {
        local_is_packed = 1;
        cc->pending_packed = 0;
    }
    if (cc->pending_aligned_n > 0) {
        local_explicit_align = cc->pending_aligned_n;
        cc->pending_aligned_n = 0;
    }

    /* 1. Attributes immediately after struct/union keyword */
    if (cc->tk == TK_IDENT && 
        (strcmp(cc->tk_text, "__attribute__") == 0 || strcmp(cc->tk_text, "__attribute") == 0)) {
        parse_or_skip_gcc_attributes(cc, &attr_collector);
        if (attr_collector.is_packed) local_is_packed = 1;
        if (attr_collector.explicit_align > 0) local_explicit_align = attr_collector.explicit_align;
    }

    if (cc->tk == TK_IDENT) {
        if (g_current_namespace[0]) {
            snprintf(tag, MAX_IDENT, "%.60s_%.60s", g_current_namespace, cc->tk_text);
        } else {
            strncpy(tag, cc->tk_text, MAX_IDENT - 1);
        }
        has_tag = 1;
        next_token(cc);
    }

    /* 2. Attributes after tag name, before opening brace */
    if (cc->tk == TK_IDENT && 
        (strcmp(cc->tk_text, "__attribute__") == 0 || strcmp(cc->tk_text, "__attribute") == 0)) {
        parse_or_skip_gcc_attributes(cc, &attr_collector);
        if (attr_collector.is_packed) local_is_packed = 1;
        if (attr_collector.explicit_align > 0) local_explicit_align = attr_collector.explicit_align;
    }

    /* forward reference or existing struct */
    if (cc->tk != TK_LBRACE) {
        if (has_tag) {
            stype = find_struct(cc, tag);
            if (stype) {
                if (local_is_packed) stype->is_packed = 1;
                if (local_explicit_align > 0) {
                    stype->explicit_align = local_explicit_align;
                    stype->align = local_explicit_align;
                }
                return stype;
            }
            /* forward declaration */
            stype = type_new(cc, is_union ? TY_UNION : TY_STRUCT);
            strncpy(stype->tag, tag, MAX_IDENT - 1);
            stype->is_complete = 0;
            if (local_is_packed) stype->is_packed = 1;
            if (local_explicit_align > 0) {
                stype->explicit_align = local_explicit_align;
                stype->align = local_explicit_align;
            }
            register_struct(cc, stype);
            return stype;
        }
        error(cc, "expected struct/union tag or body");
        return cc->ty_int;
    }

    /* check if already declared */
    stype = 0;
    if (has_tag) {
        stype = find_struct(cc, tag);
    }
    if (!stype) {
        stype = type_new(cc, is_union ? TY_UNION : TY_STRUCT);
        if (cc->pending_tbfp) {
            stype->is_tbfp = 1;
            cc->pending_tbfp = 0;
        }
        if (has_tag) {
            strncpy(stype->tag, tag, MAX_IDENT - 1);
            register_struct(cc, stype);
        }
    } else if (cc->pending_tbfp) {
        stype->is_tbfp = 1;
        cc->pending_tbfp = 0;
    }

    if (stype) {
        stype->pragma_pack = cc->current_pragma_pack;
        if (local_is_packed) stype->is_packed = 1;
        if (local_explicit_align > 0) {
            stype->explicit_align = local_explicit_align;
            stype->align = local_explicit_align;
        }
    }

    return parse_struct_or_union_body(cc, stype, is_union);
}

#if 0
static int get_member_size(Type *stype, Type *ftype) {
    if (stype && stype->is_tbfp) {
        if (ftype->kind == TY_FLOAT) return 2;
        if (ftype->kind == TY_DOUBLE) return 5;
    }
    return type_size(ftype);
}
#endif

static Type *parse_struct_or_union_body(Compiler *cc, Type *stype, int is_union) {
    expect(cc, TK_LBRACE);

    {
        StructField *last_field;
        long long offset;
        long long max_size;
        int max_align;
        int bf_active;
        long long bf_unit_size;
        int bf_current_bit;
        long long bf_unit_offset;

        last_field = 0;
        offset = 0;
        max_size = 0;
        max_align = 1;
        bf_active = 0;
        bf_unit_size = 0;
        bf_current_bit = 0;
        bf_unit_offset = 0;

        while (cc->tk != TK_RBRACE) {
            Type *ftype;
            Type *base_ftype;
            char fname[MAX_IDENT];
            StructField *field;
            int falign;

            if (cc->tk == TK_EOF) break;

            if (cc->tk == TK_SEMI) {
                next_token(cc);
                continue;
            }

            if (cc->tk == TK_PUBLIC || cc->tk == TK_PRIVATE || cc->tk == TK_PROTECTED) {
                next_token(cc); /* consume public/private/protected */
                expect(cc, TK_COLON); /* consume : */
                continue;
            }

            if (cc->tk == TK_IDENT && strcmp(cc->tk_text, stype->tag) == 0 && peek_token(cc) == TK_LPAREN) {
                next_token(cc); /* consume constructor name */
                expect(cc, TK_LPAREN);
                int depth = 1;
                while (depth > 0 && cc->tk != TK_EOF) {
                    if (cc->tk == TK_LPAREN) depth++;
                    else if (cc->tk == TK_RPAREN) depth--;
                    next_token(cc);
                }
                if (cc->tk == TK_COLON) {
                    next_token(cc);
                    while (cc->tk != TK_LBRACE && cc->tk != TK_SEMI && cc->tk != TK_EOF) {
                        next_token(cc);
                    }
                }
                if (cc->tk == TK_LBRACE) {
                    int bdepth = 1;
                    next_token(cc);
                    while (bdepth > 0 && cc->tk != TK_EOF) {
                        if (cc->tk == TK_LBRACE) bdepth++;
                        else if (cc->tk == TK_RBRACE) bdepth--;
                        next_token(cc);
                    }
                } else if (cc->tk == TK_SEMI) {
                    next_token(cc);
                }
                continue;
            }

            if (cc->tk == TK_TILDE) {
                next_token(cc); /* consume ~ */
                if (cc->tk == TK_IDENT && strcmp(cc->tk_text, stype->tag) == 0) {
                    next_token(cc);
                    expect(cc, TK_LPAREN);
                    expect(cc, TK_RPAREN);
                    if (cc->tk == TK_LBRACE) {
                        int bdepth = 1;
                        next_token(cc);
                        while (bdepth > 0 && cc->tk != TK_EOF) {
                            if (cc->tk == TK_LBRACE) bdepth++;
                            else if (cc->tk == TK_RBRACE) bdepth--;
                            next_token(cc);
                        }
                    } else if (cc->tk == TK_SEMI) {
                        next_token(cc);
                    }
                    continue;
                }
            }

            if (cc->tk == TK_OPERATOR) {
                next_token(cc); /* consume operator */
                while (cc->tk != TK_LPAREN && cc->tk != TK_EOF) {
                    next_token(cc);
                }
                expect(cc, TK_LPAREN);
                int depth = 1;
                while (depth > 0 && cc->tk != TK_EOF) {
                    if (cc->tk == TK_LPAREN) depth++;
                    else if (cc->tk == TK_RPAREN) depth--;
                    next_token(cc);
                }
                if (cc->tk == TK_LBRACE) {
                    int bdepth = 1;
                    next_token(cc);
                    while (bdepth > 0 && cc->tk != TK_EOF) {
                        if (cc->tk == TK_LBRACE) bdepth++;
                        else if (cc->tk == TK_RBRACE) bdepth--;
                        next_token(cc);
                    }
                } else if (cc->tk == TK_SEMI) {
                    next_token(cc);
                }
                continue;
            }

            base_ftype = parse_type(cc);
            int decl_requested_align = cc->current_requested_align;

            if (cc->tk == TK_OPERATOR) {
                next_token(cc); /* consume operator */
                while (cc->tk != TK_LPAREN && cc->tk != TK_EOF) {
                    next_token(cc);
                }
                expect(cc, TK_LPAREN);
                int depth = 1;
                while (depth > 0 && cc->tk != TK_EOF) {
                    if (cc->tk == TK_LPAREN) depth++;
                    else if (cc->tk == TK_RPAREN) depth--;
                    next_token(cc);
                }
                if (cc->tk == TK_LBRACE) {
                    int bdepth = 1;
                    next_token(cc);
                    while (bdepth > 0 && cc->tk != TK_EOF) {
                        if (cc->tk == TK_LBRACE) bdepth++;
                        else if (cc->tk == TK_RBRACE) bdepth--;
                        next_token(cc);
                    }
                } else if (cc->tk == TK_SEMI) {
                    next_token(cc);
                }
                continue;
            }

            ftype = parse_declarator(cc, base_ftype, fname);

            if (ftype && ftype->kind == TY_FUNC && cc->tk == TK_LBRACE) {
                /* skip function body */
                int depth = 0;
                next_token(cc); /* consume { */
                depth = 1;
                while (depth > 0 && cc->tk != TK_EOF) {
                    if (cc->tk == TK_LBRACE) depth++;
                    else if (cc->tk == TK_RBRACE) depth--;
                    next_token(cc);
                }
                continue;
            }

            int is_bf = 0;
            int bf_size = 0;
            if (cc->tk == TK_COLON) {
                next_token(cc);
                bf_size = (int)parse_const_expr(cc);
                is_bf = 1;
            }

            field = (StructField *)cc_alloc(cc, sizeof(StructField));
            strncpy(field->name, fname, MAX_IDENT - 1);
            field->type = ftype;
            field->requested_align = decl_requested_align;
            field->is_bitfield = 0;
            field->bit_offset = 0;
            field->bit_size = 0;

            falign = type_align(ftype);
            if (field->requested_align > falign) falign = field->requested_align;
            if (stype) {
                if (stype->pragma_pack > 0 && falign > stype->pragma_pack) {
                    falign = stype->pragma_pack;
                }
                if (stype->is_packed && ftype->explicit_align == 0 && field->requested_align == 0) falign = 1;
            }
            if (falign > max_align) max_align = falign;

            if (is_union) {
                field->offset = 0;
                if (is_bf) {
                    field->is_bitfield = 1;
                    field->bit_size = bf_size;
                }
                if (type_size(ftype) > max_size) max_size = type_size(ftype);
            } else {
                if (is_bf) {
                    long long fsize = type_size(ftype);
                    int packing_active = (stype && (stype->is_packed || (stype->pragma_pack > 0 && stype->pragma_pack < 8)));
                    if (bf_active && (packing_active ? (bf_current_bit + bf_size <= 64) : (fsize == bf_unit_size && bf_current_bit + bf_size <= fsize * 8)) && bf_size > 0) {
                        field->offset = bf_unit_offset;
                        field->is_bitfield = 1;
                        field->bit_offset = bf_current_bit;
                        field->bit_size = bf_size;
                        bf_current_bit += bf_size;
                        if (packing_active) {
                            offset = bf_unit_offset + (long long)((bf_current_bit + 7) / 8);
                        }
                    } else {
                        bf_active = 1;
                        bf_unit_size = fsize;
                        bf_current_bit = 0;
                        if (falign > 1) {
                            offset = (offset + (long long)falign - 1LL) & ~((long long)falign - 1LL);
                        }
                        bf_unit_offset = offset;
                        if (bf_size > 0) {
                            field->offset = bf_unit_offset;
                            field->is_bitfield = 1;
                            field->bit_offset = 0;
                            field->bit_size = bf_size;
                            bf_current_bit = bf_size;
                            if (packing_active) {
                                offset = bf_unit_offset + (long long)((bf_current_bit + 7) / 8);
                            } else {
                                offset += fsize;
                            }
                        } else {
                            bf_active = 0;
                            bf_unit_size = 0;
                            bf_current_bit = 0;
                        }
                    }
                } else {
                    bf_active = 0;
                    if (falign > 1) {
                        offset = (offset + (long long)falign - 1LL) & ~((long long)falign - 1LL);
                    }
                    field->offset = offset;
                    offset = offset + type_size(ftype);
                }
            }

            field->next = 0;
            if (last_field) {
                last_field->next = field;
            } else {
                stype->fields = field;
            }
            last_field = field;

            /* handle multiple declarators: int *next, *prev; */
            while (cc->tk == TK_COMMA) {
                Type *ftype2;
                char fname2[MAX_IDENT];
                StructField *field2;
                int falign2;
                next_token(cc);
                ftype2 = parse_declarator(cc, base_ftype, fname2);

                int is_bf2 = 0;
                int bf_size2 = 0;
                if (cc->tk == TK_COLON) {
                    next_token(cc);
                    bf_size2 = (int)parse_const_expr(cc);
                    is_bf2 = 1;
                }

                field2 = (StructField *)cc_alloc(cc, sizeof(StructField));
                strncpy(field2->name, fname2, MAX_IDENT - 1);
                field2->type = ftype2;
                field2->requested_align = decl_requested_align;
                field2->is_bitfield = 0;
                field2->bit_offset = 0;
                field2->bit_size = 0;

                falign2 = type_align(ftype2);
                if (field2->requested_align > falign2) falign2 = field2->requested_align;
                if (stype) {
                    if (stype->pragma_pack > 0 && falign2 > stype->pragma_pack) {
                        falign2 = stype->pragma_pack;
                    }
                    if (stype->is_packed && ftype2->explicit_align == 0 && field2->requested_align == 0) falign2 = 1;
                }
                if (falign2 > max_align) max_align = falign2;

                if (is_union) {
                    field2->offset = 0;
                    if (is_bf2) {
                        field2->is_bitfield = 1;
                        field2->bit_size = bf_size2;
                    }
                    if (type_size(ftype2) > max_size) max_size = type_size(ftype2);
                } else {
                    if (is_bf2) {
                        long long fsize2 = type_size(ftype2);
                        int packing_active2 = (stype && (stype->is_packed || (stype->pragma_pack > 0 && stype->pragma_pack < 8)));
                        if (bf_active && (packing_active2 ? (bf_current_bit + bf_size2 <= 64) : (fsize2 == bf_unit_size && bf_current_bit + bf_size2 <= fsize2 * 8)) && bf_size2 > 0) {
                            field2->offset = bf_unit_offset;
                            field2->is_bitfield = 1;
                            field2->bit_offset = bf_current_bit;
                            field2->bit_size = bf_size2;
                            bf_current_bit += bf_size2;
                            if (packing_active2) {
                                offset = bf_unit_offset + (long long)((bf_current_bit + 7) / 8);
                            }
                        } else {
                            bf_active = 1;
                            bf_unit_size = fsize2;
                            bf_current_bit = 0;
                            if (falign2 > 1) {
                                offset = (offset + (long long)falign2 - 1LL) & ~((long long)falign2 - 1LL);
                            }
                            bf_unit_offset = offset;
                            if (bf_size2 > 0) {
                                field2->offset = bf_unit_offset;
                                field2->is_bitfield = 1;
                                field2->bit_offset = 0;
                                field2->bit_size = bf_size2;
                                bf_current_bit = bf_size2;
                                if (packing_active2) {
                                    offset = bf_unit_offset + (long long)((bf_current_bit + 7) / 8);
                                } else {
                                    offset += fsize2;
                                }
                            } else {
                                bf_active = 0;
                                bf_unit_size = 0;
                                bf_current_bit = 0;
                            }
                        }
                    } else {
                        bf_active = 0;
                        if (falign2 > 1) {
                            offset = (offset + (long long)falign2 - 1LL) & ~((long long)falign2 - 1LL);
                        }
                        field2->offset = offset;
                        offset = offset + type_size(ftype2);
                    }
                }
                field2->next = 0;
                last_field->next = field2;
                last_field = field2;
            }

            expect(cc, TK_SEMI);
        }

        if (is_union) {
            stype->size = max_size;
        } else {
            stype->size = offset;
        }
        
        int final_align = max_align;
        if (stype->explicit_align > 0) {
            final_align = stype->explicit_align;
        } else if (stype->is_packed) {
            if (max_align == 1) final_align = 1;
        }
        
        /* align total size */
        if (final_align > 1) {
            stype->size = (stype->size + (long long)final_align - 1LL) & ~((long long)final_align - 1LL);
        }
        stype->align = final_align;
        stype->is_complete = 1;

        if (stype) {
            int already_registered = 0;
            for (int i = 0; i < cc->num_structs; i++) {
                if (cc->structs[i] == stype) {
                    already_registered = 1;
                    break;
                }
            }
            if (!already_registered) {
                register_struct(cc, stype);
            }
        }
    }

    expect(cc, TK_RBRACE);
    return stype;
}

/* ---------------------------------------------------------------- */
/* Parse enum                                                        */
/* ---------------------------------------------------------------- */

static Type *parse_enum_def(Compiler *cc) {
    char tag[MAX_IDENT];
    Type *etype;

    tag[0] = 0;
    if (cc->tk == TK_IDENT) {
        strncpy(tag, cc->tk_text, MAX_IDENT - 1);
        next_token(cc);
    }

    etype = type_new(cc, TY_ENUM);

    if (cc->tk == TK_LBRACE) {
        long val;
        next_token(cc);
        val = 0;
        while (cc->tk != TK_RBRACE) {
            char name[MAX_IDENT];
            Symbol *sym;

            if (cc->tk == TK_EOF) break;
            if (cc->tk != TK_IDENT) {
                error(cc, "expected enum constant name");
                next_token(cc);
                continue;
            }
            strncpy(name, cc->tk_text, MAX_IDENT - 1);
            next_token(cc);

            if (cc->tk == TK_ASSIGN) {
                next_token(cc);
                val = parse_const_expr(cc);
            }

            sym = scope_add(cc, name, etype);
            sym->is_enum_const = 1;
            sym->enum_val = val;
            val++;

            if (cc->tk == TK_COMMA) {
                next_token(cc);
            } else {
                break;
            }
        }
        expect(cc, TK_RBRACE);
    }
    return etype;
}

/* ---------------------------------------------------------------- */
/* Parse base type                                                   */
/* ---------------------------------------------------------------- */

Type *parse_type(Compiler *cc) {
    resolve_cpp_identifiers(cc);
    Type *type = 0;
    int is_unsigned = 0;
    int is_signed = 0;
    int is_long = 0;
    int is_short = 0;
    int is_int = 0;
    int is_char = 0;
    int is_double = 0;
    int is_float = 0;
    int is_void = 0;
    int is_typedef_kw = 0;
    int is_static = 0;
    int is_extern = 0;
    (void)is_typedef_kw;
    (void)is_extern;
    int is_tls = 0;
    int is_complex = 0;
    int is_volatile_qual = 0;  /* CG-VOLATILE-001: track volatile qualifier */
    int requested_align = 0;

    /* storage class / qualifiers / basic types */
    skip_c23_attributes(cc);
    for (;;) {
        if (cc->tk == TK_STATIC) { is_static = 1; next_token(cc); }
        else if (cc->tk == TK_EXTERN) { is_extern = 1; next_token(cc); }
        else if (cc->tk == TK_THREAD_LOCAL) { is_tls = 1; next_token(cc); }
        else if (cc->tk == TK_COMPLEX) { is_complex = 1; next_token(cc); }
        else if (cc->tk == TK_CONST) { next_token(cc); }
        else if (cc->tk == TK_VOLATILE) { is_volatile_qual = 1; next_token(cc); }  /* CG-VOLATILE-001 */
        else if (cc->tk == TK_ATOMIC) {
            next_token(cc);
            if (cc->tk == TK_LPAREN) return parse_atomic_type_name(cc);
            is_volatile_qual = 1;
        }
        else if (cc->tk == TK_INLINE) { next_token(cc); }
        else if (cc->tk == TK_AUTO) { next_token(cc); }
        else if (cc->tk == TK_REGISTER) { next_token(cc); }
        else if (cc->tk == TK_TYPEDEF) { is_typedef_kw = 1; next_token(cc); }
        else if (cc->tk == TK_UNSIGNED) { is_unsigned = 1; next_token(cc); }
        else if (cc->tk == TK_SIGNED) { is_signed = 1; next_token(cc); }
        else if (cc->tk == TK_LONG) { is_long++; next_token(cc); }
        else if (cc->tk == TK_SHORT) { is_short = 1; next_token(cc); }
        else if (cc->tk == TK_INT) { is_int = 1; next_token(cc); }
        else if (cc->tk == TK_CHAR) { is_char = 1; next_token(cc); }
        else if (cc->tk == TK_DOUBLE) { is_double = 1; next_token(cc); }
        else if (cc->tk == TK_FLOAT) { is_float = 1; next_token(cc); }
        else if (cc->tk == TK_VOID) { is_void = 1; next_token(cc); }
        else if (cc->tk == TK_ALIGNAS) {
            next_token(cc);
            expect(cc, TK_LPAREN);
            int req_align = 0;
            if (is_type_token(cc)) {
                Type *at = parse_type(cc);
                char dummy[128];
                at = parse_declarator(cc, at, dummy);
                if (at) req_align = at->align;
            } else {
                g_const_expr_nonconst = 0;
                long long val = parse_const_expr(cc);
                if (g_const_expr_nonconst) {
                    error(cc, "_Alignas requires an integer constant expression");
                } else if (val < 0) {
                    error(cc, "_Alignas value must not be negative");
                } else if (val > 0 && (val & (val - 1)) != 0) {
                    error(cc, "_Alignas value is not a supported power-of-two alignment");
                } else {
                    req_align = (int)val;
                }
            }
            expect(cc, TK_RPAREN);
            if (req_align > requested_align) {
                requested_align = req_align;
            }
        }
        else break;
    }

    if (is_complex) {
        if (is_int || is_char || is_short || is_void || is_unsigned || is_signed) {
            error(cc, "invalid complex type specifier");
            type = type_complex(cc, TY_DOUBLE);
        } else if (is_float) {
            type = type_complex(cc, TY_FLOAT);
        } else if (is_double && is_long > 0) {
            type = type_complex(cc, TY_LONGDOUBLE);
        } else if (is_double) {
            type = type_complex(cc, TY_DOUBLE);
        } else {
            type = type_complex(cc, TY_DOUBLE);
        }
    }
    else if (is_void) { type = cc->ty_void; }
    else if (is_float) { type = cc->ty_float; }
    else if (is_double) {
        if (is_long > 0) type = cc->ty_longdouble;
        else type = cc->ty_double;
    }
    else if (is_char) {
        if (is_unsigned) { type = cc->ty_uchar; } else { type = cc->ty_char; }
    }
    else if (is_short) {
        if (is_unsigned) { type = cc->ty_ushort; } else { type = cc->ty_short; }
    }
    else if (is_long >= 2) {
        if (is_unsigned) { type = cc->ty_ulonglong; } else { type = cc->ty_longlong; }
    }
    else if (is_long == 1) {
        if (is_unsigned) { type = cc->ty_ulong; } else { type = cc->ty_long; }
    }
    else if (is_int || is_unsigned || is_signed) {
        if (is_unsigned) { type = cc->ty_uint; } else { type = cc->ty_int; }
    }

    if (!type) {
        if (cc->tk == TK_STRUCT) {
            next_token(cc);
            type = parse_struct_or_union(cc, 0);
            type = inject_attribute_parser(cc, type);
        }
        else if (cc->tk == TK_UNION) {
            next_token(cc);
            type = parse_struct_or_union(cc, 1);
            type = inject_attribute_parser(cc, type);
        }
        else if (cc->tk == TK_ENUM) {
            next_token(cc);
            type = parse_enum_def(cc);
        }
        else if (cc->tk == TK_TYPEOF) {
            next_token(cc);
            expect(cc, TK_LPAREN);
            Node *expr = parse_expr(cc);
            expect(cc, TK_RPAREN);
            type = expr->type;
            if (!type) type = cc->ty_int;
        }
        else if (cc->tk == TK_AUTO_TYPE) {
            next_token(cc);
            type = type_new(cc, TY_VOID);
            type->size = 0; /* placeholder */
        }
        else if (cc->tk == TK_IDENT) {
            /* could be a typedef name or a struct/class tag */
            Symbol *sym;
            sym = scope_find(cc, cc->tk_text);
            if (strcmp(cc->tk_text, "yyParser") == 0) {
                printf("DEBUG: parse_type lookup 'yyParser'. sym=%p\n", (void*)sym);
            }
            if (sym && sym->is_typedef) {
                type = sym->type;
                next_token(cc);
            } else {
                Type *st = 0;
                if (g_current_namespace[0]) {
                    char lookup_tag[MAX_IDENT * 2];
                    sprintf(lookup_tag, "%.120s_%.120s", g_current_namespace, cc->tk_text);
                    st = find_struct(cc, lookup_tag);
                }
                if (!st) {
                    st = find_struct(cc, cc->tk_text);
                }
                if (st) {
                    type = st;
                    next_token(cc);
                }
            }
        }
    }

    if (!type) {
        type = cc->ty_int;
    }

    /* skip trailing const/volatile (e.g. 'char const *') */
    while (cc->tk == TK_CONST || cc->tk == TK_VOLATILE) {
        if (cc->tk == TK_VOLATILE) is_volatile_qual = 1; /* CG-VOLATILE-001 */
        next_token(cc);
    }

    /* CG-VOLATILE-001: stamp volatile qualifier onto the resolved type.
     * We clone shared singleton types (ty_int etc.) before modifying to
     * avoid corrupting all int variables globally. */
    if (is_volatile_qual && type) {
        Type *vt = (Type *)cc_alloc(cc, sizeof(Type));
        *vt = *type;
        vt->is_volatile = 1;
        type = vt;
    }

    if (requested_align > 0 && type && requested_align < type->align) {
        error(cc, "requested alignment is weaker than natural alignment");
    }
    cc->current_requested_align = requested_align;
    cc->current_is_static = is_static;
    cc->current_is_tls = is_tls;
    return type;
}

/* ---------------------------------------------------------------- */
/* Parse declarator (pointers, arrays, function params)              */
/* ---------------------------------------------------------------- */

Node *parse_assign(Compiler *cc);

static long long force_truncate(long long v, Type *type) {
    if (!type) return v;
    switch (type->kind) {
        case TY_CHAR:      return (long long)(char)v;
        case TY_UCHAR:     return (long long)(unsigned char)v;
        case TY_SHORT:     return (long long)(short)v;
        case TY_USHORT:    return (long long)(unsigned short)v;
        case TY_INT:       return (long long)(int)v;
        case TY_UINT:      return (long long)(unsigned int)v;
        case TY_LONG:      return v;
        case TY_ULONG:     return (long long)(unsigned long long)v;
        case TY_LONGLONG:  return (long long)v;
        case TY_ULONGLONG: return (long long)(unsigned long long)v;
        default:           return v;
    }
}

static long long eval_const_expr_raw(Node *n);

static int is_unsigned_cmp(Node *n) {
    if (!n) return 0;
    return (n->lhs && n->lhs->type && is_unsigned_type(n->lhs->type)) ||
           (n->rhs && n->rhs->type && is_unsigned_type(n->rhs->type));
}

static long long eval_const_expr(Node *n) {
    if (!n) return 0;
    long long val = eval_const_expr_raw(n);
    return force_truncate(val, n->type);
}

static long long eval_const_expr_raw(Node *n) {
    if (!n) return 0;
    if (n->kind == ND_NUM) return n->int_val;
    if (n->kind == ND_ADD) return eval_const_expr(n->lhs) + eval_const_expr(n->rhs);
    if (n->kind == ND_SUB) return eval_const_expr(n->lhs) - eval_const_expr(n->rhs);
    if (n->kind == ND_MUL) return eval_const_expr(n->lhs) * eval_const_expr(n->rhs);
    if (n->kind == ND_DIV) {
        long long r = eval_const_expr(n->rhs);
        if (!r) {
            /* CG-SIGFPE-002: divisor is proven zero at constant-fold time.
             * The ICP oracle may have rewritten a variable to 0 before reaching here.
             * Emit diagnostic; return 0 (safe sentinel, not emitted to code). */
            extern Compiler *g_cc;
            if (g_cc) {
                fprintf(stderr, "%s:%d: warning: division by zero proven at compile time (CG-SIGFPE-002): divisor evaluates to 0\n",
                    g_cc->filename ? g_cc->filename : "<unknown>", n->line);
            }
            return 0;
        }
        int is_unsigned = (n->lhs && n->lhs->type && is_unsigned_type(n->lhs->type));
        if (is_unsigned)
            return (long long)((unsigned long long)eval_const_expr(n->lhs) / (unsigned long long)r);
        return eval_const_expr(n->lhs) / r;
    }
    if (n->kind == ND_MOD) {
        long long r = eval_const_expr(n->rhs);
        if (!r) {
            /* CG-SIGFPE-002: modulo by proven zero — same diagnostic path */
            extern Compiler *g_cc;
            if (g_cc) {
                fprintf(stderr, "%s:%d: warning: modulo by zero proven at compile time (CG-SIGFPE-002): divisor evaluates to 0\n",
                    g_cc->filename ? g_cc->filename : "<unknown>", n->line);
            }
            return 0;
        }
        int is_unsigned = (n->lhs && n->lhs->type && is_unsigned_type(n->lhs->type));
        if (is_unsigned)
            return (long long)((unsigned long long)eval_const_expr(n->lhs) % (unsigned long long)r);
        return eval_const_expr(n->lhs) % r;
    }
    if (n->kind == ND_SHL) return eval_const_expr(n->lhs) << eval_const_expr(n->rhs);
    if (n->kind == ND_SHR) {
        /* CG-CFOLD-UNSIGNED-001: unsigned types must use logical (zero-filling)
         * right shift, not arithmetic (sign-filling). Use unsigned long long.
         * Matches the same kind set as node_type_unsigned() in part1.c. */
        int lhs_kind = n->lhs && n->lhs->type ? n->lhs->type->kind : -1;
        int is_unsigned = (lhs_kind == TY_UCHAR || lhs_kind == TY_USHORT ||
                           lhs_kind == TY_UINT  || lhs_kind == TY_ULONG  ||
                           lhs_kind == TY_ULONGLONG);
        if (!is_unsigned && n->type) {
            int tk = n->type->kind;
            is_unsigned = (tk == TY_UCHAR || tk == TY_USHORT ||
                           tk == TY_UINT  || tk == TY_ULONG  ||
                           tk == TY_ULONGLONG);
        }
        if (is_unsigned)
            return (long long)((unsigned long long)eval_const_expr(n->lhs) >>
                               (unsigned long long)eval_const_expr(n->rhs));
        return eval_const_expr(n->lhs) >> eval_const_expr(n->rhs);
    }
    if (n->kind == ND_BAND) return eval_const_expr(n->lhs) & eval_const_expr(n->rhs);
    if (n->kind == ND_BOR) return eval_const_expr(n->lhs) | eval_const_expr(n->rhs);
    if (n->kind == ND_BXOR) return eval_const_expr(n->lhs) ^ eval_const_expr(n->rhs);
    if (n->kind == ND_EQ) {
        if (is_unsigned_cmp(n))
            return (unsigned long long)eval_const_expr(n->lhs) == (unsigned long long)eval_const_expr(n->rhs);
        return eval_const_expr(n->lhs) == eval_const_expr(n->rhs);
    }
    if (n->kind == ND_NE) {
        if (is_unsigned_cmp(n))
            return (unsigned long long)eval_const_expr(n->lhs) != (unsigned long long)eval_const_expr(n->rhs);
        return eval_const_expr(n->lhs) != eval_const_expr(n->rhs);
    }
    if (n->kind == ND_LT) {
        if (is_unsigned_cmp(n))
            return (unsigned long long)eval_const_expr(n->lhs) < (unsigned long long)eval_const_expr(n->rhs);
        return eval_const_expr(n->lhs) < eval_const_expr(n->rhs);
    }
    if (n->kind == ND_LE) {
        if (is_unsigned_cmp(n))
            return (unsigned long long)eval_const_expr(n->lhs) <= (unsigned long long)eval_const_expr(n->rhs);
        return eval_const_expr(n->lhs) <= eval_const_expr(n->rhs);
    }
    if (n->kind == ND_GT) {
        if (is_unsigned_cmp(n))
            return (unsigned long long)eval_const_expr(n->lhs) > (unsigned long long)eval_const_expr(n->rhs);
        return eval_const_expr(n->lhs) > eval_const_expr(n->rhs);
    }
    if (n->kind == ND_GE) {
        if (is_unsigned_cmp(n))
            return (unsigned long long)eval_const_expr(n->lhs) >= (unsigned long long)eval_const_expr(n->rhs);
        return eval_const_expr(n->lhs) >= eval_const_expr(n->rhs);
    }
    if (n->kind == ND_LAND) return eval_const_expr(n->lhs) && eval_const_expr(n->rhs);
    if (n->kind == ND_LOR)  return eval_const_expr(n->lhs) || eval_const_expr(n->rhs);
    if (n->kind == ND_CAST) {
        /* CG-CFOLD-CAST-TRUNC-001: stripping ND_CAST without truncation bleeds
         * 64-bit values through smaller-typed casts. Apply C-semantics truncation
         * based on the target type so that, e.g., (unsigned int)(~462LL) correctly
         * yields 4294966833, not 0xFFFFFFFFFFFFFE31. */
        long long v = eval_const_expr(n->lhs);
        if (!n->type) return v;
        switch (n->type->kind) {
            case TY_CHAR:      return (long long)(char)v;
            case TY_UCHAR:     return (long long)(unsigned char)v;
            case TY_SHORT:     return (long long)(short)v;
            case TY_USHORT:    return (long long)(unsigned short)v;
            case TY_INT:       return (long long)(int)v;
            case TY_UINT:      return (long long)(unsigned int)v;
            case TY_LONG:      return v;
            case TY_ULONG:     return (long long)(unsigned long long)v;
            case TY_LONGLONG:  return (long long)v;
            case TY_ULONGLONG: return (long long)(unsigned long long)v;
            default:           return v;
        }
    }
    /* Unary operators — critical for negative switch cases like case (-15):
     * CG-CFOLD-NEG-BNOT-UNSIGNED-002: for unsigned operand types, the result
     * must wrap at the operand's bit width (e.g., -(9200u) = 4294958096, not -9200).
     * Check lhs type and apply C-width truncation before returning. */
    if (n->kind == ND_NEG) {
        long long v = -eval_const_expr(n->lhs);
        if (n->lhs && n->lhs->type) switch (n->lhs->type->kind) {
            case TY_UCHAR:     return (long long)(unsigned char)v;
            case TY_USHORT:    return (long long)(unsigned short)v;
            case TY_UINT:      return (long long)(unsigned int)v;
            case TY_ULONG:     return (long long)(unsigned long long)v;
            case TY_ULONGLONG: return (long long)(unsigned long long)v;
            default: break;
        }
        return v;
    }
    if (n->kind == ND_BNOT) {
        long long v = ~eval_const_expr(n->lhs);
        if (n->lhs && n->lhs->type) switch (n->lhs->type->kind) {
            case TY_UCHAR:     return (long long)(unsigned char)v;
            case TY_USHORT:    return (long long)(unsigned short)v;
            case TY_UINT:      return (long long)(unsigned int)v;
            case TY_ULONG:     return (long long)(unsigned long long)v;
            case TY_ULONGLONG: return (long long)(unsigned long long)v;
            default: break;
        }
        return v;
    }
    if (n->kind == ND_LNOT) return !eval_const_expr(n->lhs);
    /* Relational and logical operators (commit 3cc64db6 — re-applied from history) */
    if (n->kind == ND_EQ) {
        if (is_unsigned_cmp(n))
            return (unsigned long long)eval_const_expr(n->lhs) == (unsigned long long)eval_const_expr(n->rhs);
        return eval_const_expr(n->lhs) == eval_const_expr(n->rhs);
    }
    if (n->kind == ND_NE) {
        if (is_unsigned_cmp(n))
            return (unsigned long long)eval_const_expr(n->lhs) != (unsigned long long)eval_const_expr(n->rhs);
        return eval_const_expr(n->lhs) != eval_const_expr(n->rhs);
    }
    if (n->kind == ND_LT) {
        if (is_unsigned_cmp(n))
            return (unsigned long long)eval_const_expr(n->lhs) < (unsigned long long)eval_const_expr(n->rhs);
        return eval_const_expr(n->lhs) < eval_const_expr(n->rhs);
    }
    if (n->kind == ND_LE) {
        if (is_unsigned_cmp(n))
            return (unsigned long long)eval_const_expr(n->lhs) <= (unsigned long long)eval_const_expr(n->rhs);
        return eval_const_expr(n->lhs) <= eval_const_expr(n->rhs);
    }
    if (n->kind == ND_GT) {
        if (is_unsigned_cmp(n))
            return (unsigned long long)eval_const_expr(n->lhs) > (unsigned long long)eval_const_expr(n->rhs);
        return eval_const_expr(n->lhs) > eval_const_expr(n->rhs);
    }
    if (n->kind == ND_GE) {
        if (is_unsigned_cmp(n))
            return (unsigned long long)eval_const_expr(n->lhs) >= (unsigned long long)eval_const_expr(n->rhs);
        return eval_const_expr(n->lhs) >= eval_const_expr(n->rhs);
    }
    if (n->kind == ND_LAND) return eval_const_expr(n->lhs) && eval_const_expr(n->rhs);
    if (n->kind == ND_LOR)  return eval_const_expr(n->lhs) || eval_const_expr(n->rhs);
    /* Ternary constant folding — enables (expr==0 ? 1 : expr) denominator patterns */
    if (n->kind == ND_TERNARY && n->cond && n->then_body && n->else_body)
        return eval_const_expr(n->cond) ? eval_const_expr(n->then_body)
                                        : eval_const_expr(n->else_body);
    /* Enum constants (global only — local vars are NOT constants) */
    if (n->kind == ND_VAR && n->sym && n->sym->is_enum_const && !n->sym->is_local)
        return n->sym->enum_val;
    /* offsetof macro constant folding (PARSER-OFFSETOF-001)
     * The traditional offsetof(T,f) macro expands to:
     *   ((unsigned long) & (((T*)0)->f))
     * which parses as:
     *   ND_CAST(ND_ADDR(ND_MEMBER(ND_DEREF(ND_CAST(T*, ND_NUM(0))), member_offset)))
     *
     * Since member_offset is precomputed by recompute_struct_layout and stored
     * directly on the ND_MEMBER node, fold:
     *   ND_MEMBER                → n->member_offset  (address relative to base)
     *   ND_ADDR(ND_MEMBER)       → n->lhs->member_offset
     *   ND_ADDR(ND_DEREF(x))     → eval(x)  (addr-of-deref cancels out)
     *   ND_DEREF(...)            → eval inner (address through null ptr = offset)
     *   ND_MEMBER by itself is a runtime lvalue access, NOT a constant.
      * Only ND_ADDR(ND_MEMBER) from offsetof(T, f) = &(((T*)0)->f) is a constant. */
    if (n->kind == ND_ADDR) {
        if (n->lhs && n->lhs->kind == ND_MEMBER)
            return (long long)n->lhs->member_offset;
        if (n->lhs && n->lhs->kind == ND_DEREF)
            return eval_const_expr(n->lhs->lhs); /* &(*p) == p */
    }
    if (n->kind == ND_DEREF)
        return eval_const_expr(n->lhs); /* *(base+offset) folded through null-ptr */
    if (n->kind == ND_CALL && strncmp(n->func_name, "__builtin_", 10) == 0) {
        long long out_b = 0; extern int zcc_eval_const_bit_builtin(const char*, long long, long long*), zcc_eval_const_bit_builtin2(const char*, long long, long long, long long*);
        if ((n->num_args == 1 && zcc_eval_const_bit_builtin(n->func_name, eval_const_expr(n->args[0]), &out_b)) || (n->num_args == 2 && zcc_eval_const_bit_builtin2(n->func_name, eval_const_expr(n->args[0]), eval_const_expr(n->args[1]), &out_b))) return out_b;
    }
    return 0; /* Fallback for unsupported complex compile-time bounds */
}



static Type *inject_base_type(Compiler *cc, Type *t, Type *base) {
    if (!t || t == cc->ty_int) return base;
    if (t->kind == TY_PTR) {
        return type_ptr(cc, inject_base_type(cc, t->base, base));
    }
    if (t->kind == TY_ARRAY) {
        return type_array(cc, inject_base_type(cc, t->base, base), t->array_len);
    }
    if (t->kind == TY_FUNC) {
        Type *n = type_func(cc, inject_base_type(cc, t->ret, base));
        n->params = t->params;
        n->num_params = t->num_params;
        n->is_variadic = t->is_variadic;
        return n;
    }
    return base;
}

static void parse_or_skip_gcc_attributes(Compiler *cc, Type *dtype) {
    int loop_guard = 0;
    while (cc->tk == TK_IDENT && 
           (strcmp(cc->tk_text, "__attribute__") == 0 || strcmp(cc->tk_text, "__attribute") == 0)) {
        next_token(cc); /* consume attribute */
        
        if (cc->tk == TK_LPAREN) {
            next_token(cc);
            if (cc->tk == TK_LPAREN) {
                next_token(cc);
                
                while (cc->tk != TK_RPAREN && cc->tk != TK_EOF) {
                    if (loop_guard++ > 500) {
                        error(cc, "loop limit exceeded in attribute parser");
                        return;
                    }
                    
                    if (cc->tk == TK_IDENT) {
                        if (strcmp(cc->tk_text, "packed") == 0 || strcmp(cc->tk_text, "__packed__") == 0) {
                            if (dtype) {
                                dtype->is_packed = 1;
                            }
                            next_token(cc);
                        } else if (strcmp(cc->tk_text, "aligned") == 0 || strcmp(cc->tk_text, "__aligned__") == 0) {
                            next_token(cc);
                            int align_val = 0;
                            if (cc->tk == TK_LPAREN) {
                                next_token(cc);
                                if (cc->tk == TK_NUM) {
                                    align_val = cc->tk_val;
                                    next_token(cc);
                                }
                                expect(cc, TK_RPAREN);
                            }
                            if (dtype) {
                                if (align_val > 0) {
                                    dtype->explicit_align = align_val;
                                    dtype->align = align_val;
                                } else {
                                    /* default aligned to 8 */
                                    dtype->explicit_align = 8;
                                    dtype->align = 8;
                                }
                            }
                        } else {
                            /* skip generic parameter or single identifiers like unused, format */
                            next_token(cc);
                            if (cc->tk == TK_LPAREN) {
                                int depth = 1;
                                next_token(cc);
                                while (depth > 0 && cc->tk != TK_EOF) {
                                    if (cc->tk == TK_LPAREN) depth++;
                                    else if (cc->tk == TK_RPAREN) depth--;
                                    next_token(cc);
                                }
                            }
                        }
                    } else if (cc->tk == TK_COMMA) {
                        next_token(cc);
                    } else {
                        next_token(cc);
                    }
                }
                if (cc->tk == TK_EOF) {
                    error(cc, "attribute block cut off by EOF");
                    return;
                }
                expect(cc, TK_RPAREN);
            }
            if (cc->tk == TK_EOF) {
                error(cc, "attribute block cut off by EOF");
                return;
            }
            expect(cc, TK_RPAREN);
        }
    }
}

static void recompute_struct_layout(Type *stype) {
    if (!stype || (stype->kind != TY_STRUCT && stype->kind != TY_UNION) || !stype->is_complete) return;
    
    int is_union = (stype->kind == TY_UNION);
    long long offset = 0;
    long long max_size = 0;
    int max_align = 1;
    int bf_active = 0;
    long long bf_unit_size = 0;
    int bf_current_bit = 0;
    long long bf_unit_offset = 0;
    
    StructField *field = stype->fields;
    while (field) {
        Type *ftype = field->type;
        int falign = type_align(ftype);
        if (field->requested_align > falign) falign = field->requested_align;
        if (stype->pragma_pack > 0 && falign > stype->pragma_pack) {
            falign = stype->pragma_pack;
        }
        if (stype->is_packed && ftype && ftype->explicit_align == 0 && field->requested_align == 0) falign = 1;
        if (falign > max_align) max_align = falign;
        
        if (is_union) {
            field->offset = 0;
            if (type_size(ftype) > max_size) max_size = type_size(ftype);
        } else {
            if (field->is_bitfield) {
                int bf_size = field->bit_size;
                long long fsize = type_size(ftype);
                int packing_active = (stype->is_packed || (stype->pragma_pack > 0 && stype->pragma_pack < 8));
                if (bf_active && (packing_active ? (bf_current_bit + bf_size <= 64) : (fsize == bf_unit_size && bf_current_bit + bf_size <= fsize * 8)) && bf_size > 0) {
                    field->offset = bf_unit_offset;
                    field->bit_offset = bf_current_bit;
                    bf_current_bit += bf_size;
                    if (packing_active) {
                        offset = bf_unit_offset + (long long)((bf_current_bit + 7) / 8);
                    }
                } else {
                    bf_active = 1;
                    bf_unit_size = fsize;
                    bf_current_bit = 0;
                    if (falign > 1) {
                        offset = (offset + (long long)falign - 1LL) & ~((long long)falign - 1LL);
                    }
                    bf_unit_offset = offset;
                    if (bf_size > 0) {
                        field->offset = bf_unit_offset;
                        field->bit_offset = 0;
                        bf_current_bit = bf_size;
                        if (packing_active) {
                            offset = bf_unit_offset + (long long)((bf_current_bit + 7) / 8);
                        } else {
                            offset += fsize;
                        }
                    } else {
                        bf_active = 0;
                        bf_unit_size = 0;
                        bf_current_bit = 0;
                    }
                }
            } else {
                bf_active = 0;
                if (falign > 1) {
                    offset = (offset + (long long)falign - 1LL) & ~((long long)falign - 1LL);
                }
                field->offset = offset;
                offset = offset + type_size(ftype);
            }
        }
        field = field->next;
    }
    
    if (is_union) {
        stype->size = max_size;
    } else {
        stype->size = offset;
    }
    
    int final_align = max_align;
    if (stype->explicit_align > 0) {
        final_align = stype->explicit_align;
    } else if (stype->is_packed) {
        if (max_align == 1) final_align = 1;
    }
    
    if (final_align > 1) {
        stype->size = (stype->size + (long long)final_align - 1LL) & ~((long long)final_align - 1LL);
    }
    stype->align = final_align;
}

static Type *inject_attribute_parser(Compiler *cc, Type *dtype) {
    if (!dtype) return NULL;
    skip_c23_attributes(cc);
    int was_packed = dtype->is_packed;
    int was_explicit = dtype->explicit_align;

    int needs_pack = cc->pending_packed;
    int needs_align = (cc->pending_aligned_n > 0);
    int has_attr = (cc->tk == TK_IDENT &&
                    (strcmp(cc->tk_text, "__attribute__") == 0 || strcmp(cc->tk_text, "__attribute") == 0));

    if (needs_pack || needs_align || has_attr) {
        if (dtype == cc->ty_void || dtype == cc->ty_char || dtype == cc->ty_uchar ||
            dtype == cc->ty_short || dtype == cc->ty_ushort || dtype == cc->ty_int ||
            dtype == cc->ty_uint || dtype == cc->ty_long || dtype == cc->ty_ulong ||
            dtype == cc->ty_longlong || dtype == cc->ty_ulonglong ||
            dtype == cc->ty_float || dtype == cc->ty_double || dtype == cc->ty_longdouble) {
            Type *nt = type_new(cc, dtype->kind);
            *nt = *dtype;
            dtype = nt;
        }

        if (needs_pack) {
            dtype->is_packed = 1;
            cc->pending_packed = 0;
        }
        if (needs_align) {
            dtype->explicit_align = cc->pending_aligned_n;
            dtype->align = cc->pending_aligned_n;
            cc->pending_aligned_n = 0;
        }
        if (has_attr) {
            parse_or_skip_gcc_attributes(cc, dtype);
        }
    }

    if (dtype && dtype->is_complete) {
        if (dtype->is_packed != was_packed || dtype->explicit_align != was_explicit) {
            recompute_struct_layout(dtype);
        }
    }
    return dtype;
}

Type *parse_declarator(Compiler *cc, Type *base, char *name_out) {
    Type *type;

    type = base;
    name_out[0] = 0;

    /* pointers */
    while (cc->tk == TK_STAR) {
        next_token(cc);
        /* skip const/volatile after * */
        while (cc->tk == TK_CONST || cc->tk == TK_VOLATILE) {
            next_token(cc);
        }
        type = type_ptr(cc, type);
    }

    /* attributes on pointers/declarator before identifier name */
    type = inject_attribute_parser(cc, type);

    /* name */
    resolve_cpp_identifiers(cc);
    if (cc->tk == TK_IDENT) {
        strncpy(name_out, cc->tk_text, MAX_IDENT - 1);
        next_token(cc);
    }
    else if (cc->tk == TK_LPAREN) {
        /* grouped declarator: (*name)(params) or (*name)[N] */
        int pk;
        pk = peek_token(cc);
        if (pk == TK_STAR || pk == TK_IDENT || pk == TK_LPAREN) {
            Type *inner;
            next_token(cc); /* consume ( */
            inner = parse_declarator(cc, cc->ty_int, name_out);
            if (cc->tk == TK_EOF) { error(cc, "unexpected EOF in nested declarator"); return NULL; }
            expect(cc, TK_RPAREN);
            /* process outer dimensions and function args first! */
            if (cc->tk == TK_LBRACKET) {
                int arr_lens[16];
                int arr_num = 0;
                while (cc->tk == TK_LBRACKET) {
                    int len = 0;
                    next_token(cc);
                    while (cc->tk == TK_STATIC || cc->tk == TK_CONST || cc->tk == TK_VOLATILE) next_token(cc);
                    if (cc->tk != TK_RBRACKET) len = (int)parse_const_expr(cc);
                    expect(cc, TK_RBRACKET);
                    if (arr_num < 16) arr_lens[arr_num++] = len;
                }
                while (arr_num > 0) {
                    arr_num--;
                    type = type_array(cc, type, arr_lens[arr_num]);
                }
            }
            while (cc->tk == TK_LPAREN) {
                Type *ftype;
                next_token(cc);
                ftype = type_func(cc, type);
                ftype->params = (Type **)cc_alloc(cc, sizeof(Type *) * MAX_PARAMS);
                ftype->num_params = 0;
                ftype->is_variadic = 0;
                if (cc->tk != TK_RPAREN) {
                    if (cc->tk == TK_VOID) {
                        int vpk;
                        vpk = peek_token(cc);
                        if (vpk == TK_RPAREN) {
                            next_token(cc);
                        } else {
                            goto parse_params_inner;
                        }
                    } else {
                        parse_params_inner:
                        while (cc->tk != TK_RPAREN) {
                            Type *ptype;
                            char pname[MAX_IDENT];
                            if (cc->tk == TK_ELLIPSIS) {
                                ftype->is_variadic = 1;
                                next_token(cc);
                                break;
                            }
                            if (cc->tk == TK_EOF) break;
                            ptype = parse_type(cc);
                            ptype = parse_declarator(cc, ptype, pname);
                            if (ptype->kind == TY_ARRAY) ptype = type_ptr(cc, ptype->base);
                            if (ftype->num_params < MAX_PARAMS) {
                                ftype->params[ftype->num_params] = ptype;
                                ftype->num_params++;
                            }
                            if (cc->tk == TK_COMMA) {
                                next_token(cc);
                            } else {
                                break;
                            }
                        }
                    }
                }
                expect(cc, TK_RPAREN);
                type = ftype;
            }
            type = inject_attribute_parser(cc, type);
            return inject_base_type(cc, inner, type);
        }
    }

    /* array dimensions */
    if (cc->tk == TK_LBRACKET) {
        int arr_lens[16];
        int arr_num = 0;
        while (cc->tk == TK_LBRACKET) {
            int len = 0;
            next_token(cc);
            while (cc->tk == TK_STATIC || cc->tk == TK_CONST || cc->tk == TK_VOLATILE) next_token(cc);
            if (cc->tk != TK_RBRACKET) len = (int)parse_const_expr(cc);
            expect(cc, TK_RBRACKET);
            if (arr_num < 16) arr_lens[arr_num++] = len;
        }
        while (arr_num > 0) {
            arr_num--;
            type = type_array(cc, type, arr_lens[arr_num]);
        }
    }

    /* function parameters */
    if (cc->tk == TK_LPAREN) {
        Type *ftype;
        next_token(cc);
        ftype = type_func(cc, type);
        ftype->params = (Type **)cc_alloc(cc, sizeof(Type *) * MAX_PARAMS);
        ftype->num_params = 0;
        ftype->is_variadic = 0;

        if (cc->tk != TK_RPAREN) {
            if (cc->tk == TK_VOID) {
                int pk;
                pk = peek_token(cc);
                if (pk == TK_RPAREN) {
                    next_token(cc); /* skip void */
                } else {
                    goto parse_params;
                }
            } else {
                parse_params:
                while (cc->tk != TK_RPAREN) {
                    Type *ptype;
                    char pname[MAX_IDENT];

                    if (cc->tk == TK_ELLIPSIS) {
                        ftype->is_variadic = 1;
                        next_token(cc);
                        break;
                    }
                    if (cc->tk == TK_EOF) break;

                    ptype = parse_type(cc);
                    ptype = parse_declarator(cc, ptype, pname);

                    if (ptype->kind == TY_ARRAY) ptype = type_ptr(cc, ptype->base);

                    if (ftype->num_params < MAX_PARAMS) {
                        ftype->params[ftype->num_params] = ptype;
                        ftype->num_params++;
                    }

                    if (cc->tk == TK_COMMA) {
                        next_token(cc);
                    } else {
                        break;
                    }
                }
            }
        }
        expect(cc, TK_RPAREN);
        type = ftype;
    }

    type = inject_attribute_parser(cc, type);
    return type;
}

/* ================================================================ */
/* EXPRESSION PARSING — FULL PRECEDENCE CHAIN                       */
/* ================================================================ */

/* --- primary --- */

Node *parse_primary(Compiler *cc) {
    resolve_cpp_identifiers(cc);
    Node *n;
    int line;

    line = cc->tk_line;

    if (cc->tk == TK_NUM) {
        n = node_num(cc, cc->tk_val, line);
        int is_hex_or_oct = (cc->tk_text[2] == 'H');
        unsigned long long uval = (unsigned long long)cc->tk_val;
        Type *ty64s = (ZCC_POINTER_WIDTH == 4) ? cc->ty_longlong : cc->ty_long;
        Type *ty64u = (ZCC_POINTER_WIDTH == 4) ? cc->ty_ulonglong : cc->ty_ulong;
        if (cc->tk_text[1] == 'L' || cc->tk_text[1] == 'Q') {
             if (cc->tk_text[0] == 'U' || uval > 9223372036854775807ULL) {
                 n->type = ty64u;
             } else {
                 n->type = ty64s;
             }
        } else if (cc->tk_text[0] == 'U') {
             if (uval <= 4294967295ULL) {
                 n->type = cc->ty_uint;
             } else {
                 n->type = ty64u;
             }
        } else {
             /* unsuffixed literal */
             if (is_hex_or_oct) {
                 if (uval <= 2147483647ULL) {
                     n->type = cc->ty_int;
                 } else if (uval <= 4294967295ULL) {
                     n->type = cc->ty_uint;
                 } else if (uval <= 9223372036854775807ULL) {
                     n->type = ty64s;
                 } else {
                     n->type = ty64u;
                 }
             } else {
                 if (uval <= 2147483647ULL) {
                     n->type = cc->ty_int;
                 } else if (uval <= 9223372036854775807ULL) {
                     n->type = ty64s;
                 } else {
                     n->type = ty64u;
                 }
             }
        }
        next_token(cc);
        return n;
    }

    if (cc->tk == TK_FLIT) {
        const char *s = cc->tk_text;
        char s0 = s[0] ? (char)toupper((unsigned char)s[0]) : 0;
        char s1 = s[1] ? (char)toupper((unsigned char)s[1]) : 0;

        int is_complex = (s0 == 'I' || s0 == 'J' || s1 == 'I' || s1 == 'J');
        int is_float = (s0 == 'F' || s1 == 'F');
        int is_longdouble = (s0 == 'L' || s1 == 'L');

        if (is_complex) {
            n = node_new(cc, ND_COMPLEX_LIT, line);
            n->f_val = cc->tk_fval;
            memcpy(n->ld_bytes, cc->tk_ld_bytes, 16);
            if (is_float) {
                n->type = type_complex(cc, TY_FLOAT);
            } else if (is_longdouble) {
                n->type = type_complex(cc, TY_LONGDOUBLE);
            } else {
                n->type = type_complex(cc, TY_DOUBLE);
            }
        } else {
            n = node_flit(cc, cc->tk_fval, line);
            memcpy(n->ld_bytes, cc->tk_ld_bytes, 16);
            if (is_float) {
                n->type = cc->ty_float;
            } else if (is_longdouble) {
                n->type = cc->ty_longdouble;
            } else {
                n->type = cc->ty_double;
            }
        }
        next_token(cc);
        return n;
    }

    if (cc->tk == TK_CHAR_LIT) {
        n = node_num(cc, cc->tk_val, line);
        n->type = cc->ty_char;
        next_token(cc);
        return n;
    }

    if (cc->tk == TK_STR) {
        int sid;
        StringEntry *se;

        sid = cc->num_strings;
        if (sid < MAX_STRINGS) {
            se = &cc->strings[sid];
            se->data = cc_memdup(cc, cc->tk_str, cc->tk_str_len);
            se->len = cc->tk_str_len;
            se->label_id = cc->label_count;
            cc->label_count++;
            cc->num_strings++;
        }
        n = node_new(cc, ND_STR, line);
        n->str_id = sid;
        n->type = type_ptr(cc, cc->ty_char);
        next_token(cc);
        return n;
    }

    if (cc->tk == TK_GENERIC) {
        int line = cc->tk_line;
        next_token(cc); /* consume _Generic */
        expect(cc, TK_LPAREN);

        Node *ctrl_expr = parse_assign(cc);
        expect(cc, TK_COMMA);

        Type *ctrl_type = ctrl_expr ? ctrl_expr->type : cc->ty_int;
        if (ctrl_type) {
            if (ctrl_type->kind == TY_ARRAY) ctrl_type = type_ptr(cc, ctrl_type->base);
            else if (ctrl_type->kind == TY_FUNC) ctrl_type = type_ptr(cc, ctrl_type);
        }

        Node *selected_node = NULL;
        Node *default_node = NULL;
        Type *assoc_types[64];
        int assoc_count = 0;
        int has_default = 0;

        while (cc->tk != TK_RPAREN && cc->tk != TK_EOF) {
            if (cc->tk == TK_DEFAULT) {
                next_token(cc); /* consume default */
                expect(cc, TK_COLON);
                if (has_default) {
                    error(cc, "duplicate 'default' association in _Generic selection");
                }
                has_default = 1;
                Node *assoc_expr = parse_assign(cc);
                default_node = assoc_expr;
            } else {
                Type *assoc_type = parse_type(cc);
                char dummy[MAX_IDENT];
                assoc_type = parse_declarator(cc, assoc_type, dummy);
                expect(cc, TK_COLON);

                for (int i = 0; i < assoc_count; i++) {
                    if (is_compatible_type(cc, assoc_type, assoc_types[i])) {
                        error(cc, "duplicate compatible type association in _Generic selection");
                    }
                }
                if (assoc_count < 64) {
                    assoc_types[assoc_count++] = assoc_type;
                }

                Node *assoc_expr = parse_assign(cc);

                if (is_compatible_type(cc, ctrl_type, assoc_type)) {
                    if (!selected_node) {
                        selected_node = assoc_expr;
                    }
                }
            }

            if (cc->tk == TK_COMMA) {
                next_token(cc);
            } else {
                break;
            }
        }
        expect(cc, TK_RPAREN);

        if (!selected_node) {
            if (has_default) {
                selected_node = default_node;
            } else {
                error(cc, "controlling expression type does not match any association in _Generic selection");
                selected_node = node_num(cc, 0, line);
            }
        }

        return selected_node;
    }

    if (cc->tk == TK_IDENT &&
        (strcmp(cc->tk_text, "__builtin_creal") == 0 ||
         strcmp(cc->tk_text, "__builtin_crealf") == 0 ||
         strcmp(cc->tk_text, "__builtin_creall") == 0 ||
         strcmp(cc->tk_text, "__builtin_cimag") == 0 ||
         strcmp(cc->tk_text, "__builtin_cimagf") == 0 ||
         strcmp(cc->tk_text, "__builtin_cimagl") == 0 ||
         strcmp(cc->tk_text, "__builtin_conj") == 0 ||
         strcmp(cc->tk_text, "__builtin_conjf") == 0 ||
         strcmp(cc->tk_text, "__builtin_conjl") == 0)) {
        char bname[64];
        strncpy(bname, cc->tk_text, 63);
        next_token(cc);
        expect(cc, TK_LPAREN);
        Node *arg = parse_assign(cc);
        expect(cc, TK_RPAREN);

        int kind = ND_CREAL;
        if (strstr(bname, "cimag")) kind = ND_CIMAG;
        else if (strstr(bname, "conj")) kind = ND_CONJ;

        n = node_new(cc, kind, line);
        n->lhs = arg;
        if (kind == ND_CREAL || kind == ND_CIMAG) {
            n->type = get_complex_real_type(cc, arg ? arg->type : NULL);
        } else {
            n->type = arg ? arg->type : type_complex(cc, TY_DOUBLE);
        }
        return n;
    }

    if (cc->tk == TK_IDENT) {
        Symbol *sym;
        n = node_new(cc, ND_VAR, line);
        strncpy(n->name, cc->tk_text, MAX_IDENT - 1);
        sym = scope_find(cc, cc->tk_text);
        
        if (strcmp(cc->tk_text, "yypParser") == 0 || strcmp(cc->tk_text, "pParser") == 0) {
            printf("DEBUG: parse_primary lookup '%s'. sym=%p, sym->type=%p, base=%p, base_tag='%s'\n", 
                   cc->tk_text,
                   (void*)sym, sym ? (void*)sym->type : NULL, 
                   (sym && sym->type) ? (void*)sym->type->base : NULL, 
                   (sym && sym->type && sym->type->base && sym->type->base->tag[0]) ? sym->type->base->tag : "<none>");
            fflush(stdout);
        }
        
        if (sym) {
            n->sym = sym;
            n->type = sym->type;
            if (strcmp(n->name, "OP_REGISTRY_FINALIZE") == 0 || strcmp(n->name, "OP_EVENT_CREATE") == 0) {
                fprintf(stderr, "[TRACE] name=%s sym=%p is_local=%d is_enum_const=%d enum_val=%lld line=%d\n",
                        n->name, (void*)sym, sym->is_local, sym->is_enum_const, (long long)sym->enum_val, n->line);
            }
            if (sym->asm_name[0]) {
                strncpy(n->name, sym->asm_name, MAX_IDENT - 1);
            }
            if (sym->is_enum_const && !sym->is_local) {
                /* Only fold to ND_NUM if this is truly a global enum constant.
                 * A local variable (is_local=1) with the same name as an outer
                 * enum constant must NOT be constant-folded — it is a live
                 * stack variable that must be loaded at runtime. */
                n->kind = ND_NUM;
                n->int_val = sym->enum_val;
                n->type = cc->ty_int;
            }
        } else {
            /* stdio global pointers: stdin, stdout, stderr are FILE* (size 8) */
            if (strcmp(n->name, "stdin") == 0 || strcmp(n->name, "stdout") == 0 || strcmp(n->name, "stderr") == 0) {
                n->type = type_ptr(cc, cc->ty_char);
            } else if (strcmp(n->name, "__func__") == 0 || strcmp(n->name, "__FUNCTION__") == 0 || strcmp(n->name, "__PRETTY_FUNCTION__") == 0) {
                const char *fn = cc->current_func[0] ? cc->current_func : "top_level";
                int sid = cc->num_strings;
                if (sid < MAX_STRINGS) {
                    StringEntry *se = &cc->strings[sid];
                    se->data = cc_strdup(cc, fn);
                    se->len = strlen(fn);
                    se->label_id = cc->label_count++;
                    cc->num_strings++;
                }
                n->kind = ND_STR;
                n->str_id = sid;
                n->type = type_ptr(cc, cc->ty_char);
            } else if (strcmp(n->name, "__builtin_bswap16") == 0) {
                n->type = type_func(cc, cc->ty_ushort);
            } else if (strcmp(n->name, "__builtin_bswap32") == 0) {
                n->type = type_func(cc, cc->ty_uint);
            } else if (strcmp(n->name, "__builtin_bswap64") == 0) {
                n->type = type_func(cc, cc->ty_ulong);
            } else if (strcmp(n->name, "__builtin_va_start") == 0 ||
                       strcmp(n->name, "__builtin_va_end") == 0 ||
                       strcmp(n->name, "__builtin_va_copy") == 0) {
                n->type = type_func(cc, cc->ty_void);
            } else if (strcmp(n->name, "__builtin_frame_address") == 0 ||
                       strcmp(n->name, "__builtin_return_address") == 0) {
                n->type = type_func(cc, type_ptr(cc, cc->ty_void));
            } else if (strncmp(n->name, "atomic_", 7) == 0 &&
                       (strcmp(n->name, "atomic_load") == 0 ||
                        strcmp(n->name, "atomic_load_explicit") == 0 ||
                        strcmp(n->name, "atomic_store") == 0 ||
                        strcmp(n->name, "atomic_store_explicit") == 0 ||
                        strcmp(n->name, "atomic_init") == 0 ||
                        strcmp(n->name, "atomic_exchange") == 0 ||
                        strcmp(n->name, "atomic_exchange_explicit") == 0 ||
                        strcmp(n->name, "atomic_fetch_add") == 0 ||
                        strcmp(n->name, "atomic_fetch_add_explicit") == 0 ||
                        strcmp(n->name, "atomic_fetch_sub") == 0 ||
                        strcmp(n->name, "atomic_fetch_sub_explicit") == 0 ||
                        strcmp(n->name, "atomic_fetch_and") == 0 ||
                        strcmp(n->name, "atomic_fetch_and_explicit") == 0 ||
                        strcmp(n->name, "atomic_fetch_or") == 0 ||
                        strcmp(n->name, "atomic_fetch_or_explicit") == 0 ||
                        strcmp(n->name, "atomic_fetch_xor") == 0 ||
                        strcmp(n->name, "atomic_fetch_xor_explicit") == 0 ||
                        strcmp(n->name, "atomic_compare_exchange_strong") == 0 ||
                        strcmp(n->name, "atomic_compare_exchange_strong_explicit") == 0 ||
                        strcmp(n->name, "atomic_compare_exchange_weak") == 0 ||
                        strcmp(n->name, "atomic_compare_exchange_weak_explicit") == 0)) {
                n->type = type_func(cc, cc->ty_int);
            } else {
                /* ZCC SCOPING HARDENING: undeclared identifiers must be rejected    */
                /* at AST build time. The old silent int decay caused CWE-476 healer */
                /* mutations (guards inserted before decl) to survive bootstrap,     */
                /* masking invalid C as applied_survived in the mutation log.        */
                char _ud_buf[256];
                sprintf(_ud_buf, "use of undeclared identifier '%s'", n->name);
                error(cc, _ud_buf);
                n->type = cc->ty_int;
            }
        }
        next_token(cc);
        return n;
    }

    if (cc->tk == TK_LPAREN) {
        next_token(cc);
        if (cc->tk == TK_LBRACE) {
            /* GNU Statement Expression: ({ ... }) */
            Node *block = parse_stmt(cc);
            expect(cc, TK_RPAREN);
            if (block && block->kind == ND_BLOCK && block->num_stmts > 0) {
                Node *last = block->stmts[block->num_stmts - 1];
                if (last && last->type) {
                    block->type = last->type;
                } else {
                    block->type = cc->ty_void;
                }
            } else if (block) {
                block->type = cc->ty_void;
            }
            return block;
        }
        n = parse_expr(cc);
        expect(cc, TK_RPAREN);
        return n;
    }

    if (cc->tk == TK_BUILTIN_VA_ARG) {
        Node *n;
        Node *ap_node;
        Type *ret_type;
        char dummy[MAX_IDENT];
        int line;
        
        line = cc->tk_line;
        next_token(cc); /* skip va_arg */
        expect(cc, TK_LPAREN);
        ap_node = parse_assign(cc);
        expect(cc, TK_COMMA);
        ret_type = parse_type(cc);
        ret_type = parse_declarator(cc, ret_type, dummy);
        expect(cc, TK_RPAREN);

        n = node_new(cc, ND_VA_ARG, line);
        n->lhs = ap_node;
        n->type = ret_type;
        return n;
    }

    if (cc->tk == TK_SIZEOF) {
        int pk;
        int is_type_in_parens;
        next_token(cc);
        if (cc->tk == TK_LPAREN) {
            pk = peek_token(cc);
            is_type_in_parens = 0;
            if (pk >= TK_INT) {
                if (pk <= TK_INLINE || pk == TK_STRUCT ||
                    pk == TK_UNION || pk == TK_ENUM || pk == TK_COMPLEX || pk == TK_ATOMIC) {
                    is_type_in_parens = 1;
                }
            }
            if (!is_type_in_parens && pk == TK_IDENT) {
                Symbol *sz_sym;
                sz_sym = scope_find(cc, cc->peek_text);
                if (sz_sym && sz_sym->is_typedef) is_type_in_parens = 1;
            }
            if (is_type_in_parens) {
                Type *st;
                char dummy[MAX_IDENT];
                next_token(cc);  /* skip ( */
                st = parse_type(cc);
                st = parse_declarator(cc, st, dummy);
                expect(cc, TK_RPAREN);
                n = node_num(cc, type_size(st), line);
                return n;
            }
            /* sizeof(expr) */
            Node *expr;
            expr = parse_unary(cc);
            n = node_num(cc, type_size(expr->type), line);
            return n;
        } else {
            Node *expr;
            expr = parse_unary(cc);
            n = node_num(cc, type_size(expr->type), line);
            return n;
        }
    }
    if (cc->tk == TK_ALIGNOF) {
        int pk;
        int is_type_in_parens;
        next_token(cc);
        if (cc->tk == TK_LPAREN) {
            pk = peek_token(cc);
            is_type_in_parens = 0;
            if (pk >= TK_INT) {
                if (pk <= TK_INLINE || pk == TK_STRUCT ||
                    pk == TK_UNION || pk == TK_ENUM || pk == TK_COMPLEX || pk == TK_ATOMIC) {
                    is_type_in_parens = 1;
                }
            }
            if (!is_type_in_parens && pk == TK_IDENT) {
                Symbol *sz_sym;
                sz_sym = scope_find(cc, cc->peek_text);
                if (sz_sym && sz_sym->is_typedef) is_type_in_parens = 1;
            }
            if (is_type_in_parens) {
                Type *st;
                char dummy[MAX_IDENT];
                next_token(cc);  /* skip ( */
                st = parse_type(cc);
                st = parse_declarator(cc, st, dummy);
                expect(cc, TK_RPAREN);
                zcc_validate_alignof_operand(cc, st);
                n = node_num(cc, type_align(st), line);
                return n;
            }
            /* _Alignof(expr) */
            Node *expr;
            expr = parse_unary(cc);
            if (expr) zcc_validate_alignof_operand(cc, expr->type);
            n = node_num(cc, type_align(expr->type), line);
            return n;
        } else {
            Node *expr;
            expr = parse_unary(cc);
            if (expr) zcc_validate_alignof_operand(cc, expr->type);
            n = node_num(cc, type_align(expr->type), line);
            return n;
        }
    }

    /* fallthrough — unexpected token */
    {
        char buf[256];
        sprintf(buf, "unexpected token %d (%s) in expression (text='%s' line=%d col=%d)", cc->tk, token_name(cc->tk), cc->tk_text, cc->tk_line, cc->tk_col);
        error(cc, buf);
        next_token(cc);
        n = node_num(cc, 0, line);
        return n;
    }
}

/* --- postfix: [], ., ->, (), ++, -- --- */
/* Bug fix: call handler inlined, && replaced with nested if */

static StructField *find_struct_member(Type *type, const char *name, long long *out_offset) {
    StructField *f;
    if (!type) {
        return 0;
    }

    for (f = type->fields; f; f = f->next) {
        if (f->name[0]) {
            if (strcmp(f->name, name) == 0) {
                *out_offset = f->offset;
                return f;
            }
        } else if (f->type && (f->type->kind == TY_STRUCT || f->type->kind == TY_UNION)) {
            long long sub_offset = 0;
            StructField *sub = find_struct_member(f->type, name, &sub_offset);
            if (sub) {
                *out_offset = f->offset + sub_offset;
                return sub;
            }
        }
    }
    return 0;
}

static Node *apply_default_promotions(Compiler *cc, Node *arg) {
    if (!arg || !arg->type) return arg;
    int k = arg->type->kind;
    Type *promo = 0;
    if (k == TY_CHAR || k == TY_UCHAR || k == TY_SHORT || k == TY_USHORT) {
        promo = cc->ty_int;
    } else if (k == TY_FLOAT) {
        promo = cc->ty_double;
    }
    if (promo && arg->type != promo) {
        Node *c = node_new(cc, ND_CAST, arg->line);
        c->lhs = arg;
        c->cast_type = promo;
        c->type = promo;
        return c;
    }
    return arg;
}

Node *parse_postfix(Compiler *cc) {
    Node *n;
    n = parse_primary(cc);

    for (;;) {
        int line;
        line = cc->tk_line;

        /* array subscript */
        if (cc->tk == TK_LBRACKET) {
            Node *idx;
            Node *add;
            next_token(cc);
            idx = parse_expr(cc);
            expect(cc, TK_RBRACKET);
            /* a[i] => *(a + i) */
            add = node_new(cc, ND_ADD, line);
            add->lhs = n;
            add->rhs = idx;
            if (is_pointer(n->type)) {
                add->type = n->type;
            } else {
                add->type = idx->type;
            }
            n = node_new(cc, ND_DEREF, line);
            n->lhs = add;
            if (add->type) {
                if (add->type->base) {
                    n->type = add->type->base;
                } else {
                    n->type = cc->ty_int;
                }
            } else {
                n->type = cc->ty_int;
            }
            continue;
        }

        /* struct member access */
        if (cc->tk == TK_DOT) {
            long long accumulated_offset = 0;
            StructField *f;
            Node *member;
            next_token(cc);
            if (cc->tk != TK_IDENT) {
                error(cc, "expected member name");
                break;
            }
            member = node_new(cc, ND_MEMBER, line);
            member->lhs = n;
            strncpy(member->member_name, cc->tk_text, MAX_IDENT - 1);
            /* find field */
            if (n->type) {
                f = find_struct_member(n->type, cc->tk_text, &accumulated_offset);
                if (f) {
                    member->member_offset = accumulated_offset;
                    member->type = f->type;
                    member->member_size = type_size(f->type);
                    member->is_bitfield = f->is_bitfield;
                    member->bit_offset = f->bit_offset;
                    member->bit_size = f->bit_size;
                } else {
                    char buf[256];
                    snprintf(buf, sizeof(buf), "unknown struct member '%.64s' in struct '%.64s' (type=%p, fields=%p)", cc->tk_text, (n->type && n->type->tag[0]) ? n->type->tag : "<anon>", (void*)n->type, n->type ? (void*)n->type->fields : NULL);
                    error(cc, buf);
                    member->type = cc->ty_int;
                }
            } else {
                member->type = cc->ty_int;
            }
            n = member;
            next_token(cc);
            continue;
        }

        /* arrow member access */
        if (cc->tk == TK_ARROW) {
            long long accumulated_offset = 0;
            StructField *f;
            Node *deref;
            next_token(cc);
            if (cc->tk != TK_IDENT) {
                error(cc, "expected member name after ->");
                break;
            }
            /* deref first */
            deref = node_new(cc, ND_DEREF, line);
            deref->lhs = n;
            if (n->type) {
                if (n->type->base) {
                    deref->type = n->type->base;
                } else {
                    deref->type = cc->ty_int;
                }
            } else {
                deref->type = cc->ty_int;
            }
            n = node_new(cc, ND_MEMBER, line);
            n->lhs = deref;
            strncpy(n->member_name, cc->tk_text, MAX_IDENT - 1);
            if (deref->type) {
                f = find_struct_member(deref->type, cc->tk_text, &accumulated_offset);
                if (f) {
                    n->member_offset = accumulated_offset;
                    n->type = f->type;
                    n->member_size = type_size(f->type);
                    n->is_bitfield = f->is_bitfield;
                    n->bit_offset = f->bit_offset;
                    n->bit_size = f->bit_size;
                } else {
                    char buf[256];
                    snprintf(buf, sizeof(buf), "unknown struct member '%.64s' after -> in struct '%.64s' (type=%p, fields=%p)", cc->tk_text, (deref->type && deref->type->tag[0]) ? deref->type->tag : "<anon>", (void*)deref->type, deref->type ? (void*)deref->type->fields : NULL);
                    error(cc, buf);
                    n->type = cc->ty_int;
                }
            } else {
                n->type = cc->ty_int;
            }
            next_token(cc);
            continue;
        }

        /* function call — inlined handler, nested ifs instead of && */
        if (cc->tk == TK_LPAREN) {
            int is_direct = 0;
            if (n->kind == ND_VAR) {
                if (!n->sym) is_direct = 1;
                else if (n->sym->type && n->sym->type->kind == TY_FUNC) is_direct = 1;
            }
            if (is_direct) {
                /* function call */
                Node *call;
                Symbol *sym;
                next_token(cc);
                call = node_new(cc, ND_CALL, line);
                strncpy(call->func_name, n->name, MAX_IDENT - 1);
                call->args = (Node **)cc_alloc(cc, sizeof(Node *) * MAX_CALL_ARGS);
                call->num_args = 0;
                while (cc->tk != TK_RPAREN) {
                    if (cc->tk == TK_EOF) break;
                    if (call->num_args < MAX_CALL_ARGS) {
                        call->args[call->num_args] = parse_assign(cc);
                        call->num_args = call->num_args + 1;
                    } else {
                        parse_assign(cc);
                    }
                    if (cc->tk == TK_COMMA) {
                        next_token(cc);
                    } else {
                        break;
                    }
                }
                expect(cc, TK_RPAREN);
                sym = scope_find(cc, call->func_name);
                if (sym) {
                    if (sym->type) {
                        if (sym->type->kind == TY_FUNC) {
                            if (sym->type->ret) {
                                call->type = sym->type->ret;
                            } else {
                                call->type = cc->ty_int;
                            }
                            /* ZKAEDI: Implicitly coerce arguments to parameter types */
                            for (int k = 0; k < call->num_args; k++) {
                                if (k < sym->type->num_params && sym->type->params && sym->type->params[k]) {
                                    Type *pty = sym->type->params[k];
                                    if (call->args[k] && call->args[k]->type && call->args[k]->type != pty) {
                                        Node *c = node_new(cc, ND_CAST, line);
                                        c->lhs = call->args[k];
                                        c->cast_type = pty;
                                        c->type = pty;
                                        call->args[k] = c;
                                    }
                                } else {
                                    call->args[k] = apply_default_promotions(cc, call->args[k]);
                                }
                            }
                        } else {
                            call->type = cc->ty_int;
                        }
                    } else {
                        call->type = cc->ty_int;
                    }
                } else {
                    if (strcmp(call->func_name, "__builtin_bswap16") == 0) {
                        call->type = cc->ty_ushort;
                    } else if (strcmp(call->func_name, "__builtin_bswap32") == 0 ||
                               strcmp(call->func_name, "__builtin_bitreverse32") == 0 ||
                               strcmp(call->func_name, "__builtin_uadd_sat") == 0 ||
                               strcmp(call->func_name, "__builtin_usub_sat") == 0 ||
                               strcmp(call->func_name, "__builtin_umul_sat") == 0 ||
                               strcmp(call->func_name, "__builtin_uavg_floor") == 0 ||
                               strcmp(call->func_name, "__builtin_uavg_ceil") == 0 ||
                               strcmp(call->func_name, "__builtin_uhadd") == 0 ||
                               strcmp(call->func_name, "__builtin_urhadd") == 0 ||
                               strcmp(call->func_name, "__builtin_ushl_sat") == 0 ||
                               strcmp(call->func_name, "__builtin_usad32") == 0 ||
                               strcmp(call->func_name, "__builtin_ssad32") == 0 ||
                               strcmp(call->func_name, "__builtin_umin32") == 0 ||
                               strcmp(call->func_name, "__builtin_umax32") == 0) {
                        call->type = cc->ty_uint;
                    } else if (strcmp(call->func_name, "__builtin_bswap64") == 0 ||
                               strcmp(call->func_name, "__builtin_bitreverse64") == 0) {
                        call->type = cc->ty_ulong;
                    } else if (strcmp(call->func_name, "__builtin_frame_address") == 0 ||
                               strcmp(call->func_name, "__builtin_return_address") == 0) {
                        call->type = type_ptr(cc, cc->ty_void);
                    } else if (strcmp(call->func_name, "__builtin_va_start") == 0 ||
                               strcmp(call->func_name, "__builtin_va_end") == 0 ||
                               strcmp(call->func_name, "__builtin_va_copy") == 0 ||
                               strcmp(call->func_name, "atomic_store") == 0 ||
                               strcmp(call->func_name, "atomic_store_explicit") == 0 ||
                               strcmp(call->func_name, "atomic_init") == 0) {
                        call->type = cc->ty_void;
                    } else if (strncmp(call->func_name, "atomic_", 7) == 0 &&
                               call->num_args >= 1 && call->args[0] &&
                               call->args[0]->type && call->args[0]->type->kind == TY_PTR &&
                               call->args[0]->type->base &&
                               !strstr(call->func_name, "compare_exchange")) {
                        call->type = call->args[0]->type->base;
                    } else {
                        call->type = cc->ty_int;
                    }
                }
                n = call;
                continue;
            }
            if (!is_direct) {
                /* indirect call through any expression (function pointer, comma expr, deref, etc) */
                Node *call;
                next_token(cc);
                call = node_new(cc, ND_CALL, line);
                call->func_name[0] = 0; /* empty = indirect */
                call->lhs = n; /* callee expression */
                call->args = (Node **)cc_alloc(cc, sizeof(Node *) * MAX_CALL_ARGS);
                call->num_args = 0;
                while (cc->tk != TK_RPAREN) {
                    if (cc->tk == TK_EOF) break;
                    if (call->num_args < MAX_CALL_ARGS) {
                        call->args[call->num_args] = parse_assign(cc);
                        call->num_args = call->num_args + 1;
                    } else {
                        parse_assign(cc);
                    }
                    if (cc->tk == TK_COMMA) {
                        next_token(cc);
                    } else {
                        break;
                    }
                }
                expect(cc, TK_RPAREN);
                /* derive return type from function pointer type */
                if (n->type) {
                    if (n->type->kind == TY_FUNC) {
                        call->type = n->type->ret ? n->type->ret : cc->ty_int;
                        for (int k = 0; k < call->num_args; k++) {
                            if (k < n->type->num_params && n->type->params && n->type->params[k]) {
                                Type *pty = n->type->params[k];
                                if (call->args[k] && call->args[k]->type && call->args[k]->type != pty) {
                                    Node *c = node_new(cc, ND_CAST, line);
                                    c->lhs = call->args[k];
                                    c->cast_type = pty;
                                    c->type = pty;
                                    call->args[k] = c;
                                }
                            } else {
                                call->args[k] = apply_default_promotions(cc, call->args[k]);
                            }
                        }
                    } else if (n->type->kind == TY_PTR && n->type->base && n->type->base->kind == TY_FUNC) {
                        call->type = n->type->base->ret ? n->type->base->ret : cc->ty_int;
                        for (int k = 0; k < call->num_args; k++) {
                            if (k < n->type->base->num_params && n->type->base->params && n->type->base->params[k]) {
                                Type *pty = n->type->base->params[k];
                                if (call->args[k] && call->args[k]->type && call->args[k]->type != pty) {
                                    Node *c = node_new(cc, ND_CAST, line);
                                    c->lhs = call->args[k];
                                    c->cast_type = pty;
                                    c->type = pty;
                                    call->args[k] = c;
                                }
                            } else {
                                call->args[k] = apply_default_promotions(cc, call->args[k]);
                            }
                        }
                    } else {
                        call->type = cc->ty_int;
                    }
                } else {
                    call->type = cc->ty_int;
                }
                n = call;
                continue;
            }
        }

        /* post increment */
        if (cc->tk == TK_INC) {
            Node *inc;
            next_token(cc);
            inc = node_new(cc, ND_POST_INC, line);
            inc->lhs = n;
            inc->type = n->type;
            n = inc;
            continue;
        }

        /* post decrement */
        if (cc->tk == TK_DEC) {
            Node *dec;
            next_token(cc);
            dec = node_new(cc, ND_POST_DEC, line);
            dec->lhs = n;
            dec->type = n->type;
            n = dec;
            continue;
        }

        break;
    }

    return n;
}

/* --- unary: -, +, !, ~, *, &, ++, --, cast, sizeof --- */
static Type *integer_promotion(Compiler *cc, Type *ty);

Node *parse_unary(Compiler *cc) {
    int line;
    Node *n;

    line = cc->tk_line;

    if (cc->tk == TK_STATIC_CAST || cc->tk == TK_CONST_CAST || cc->tk == TK_REINTERPRET_CAST) {
        Type *cast_type;
        char dummy[MAX_IDENT];
        next_token(cc); /* consume static_cast etc */
        expect(cc, TK_LT); /* consume < */
        cast_type = parse_type(cc);
        cast_type = parse_declarator(cc, cast_type, dummy);
        expect(cc, TK_GT); /* consume > */
        
        expect(cc, TK_LPAREN); /* consume ( */
        n = node_new(cc, ND_CAST, line);
        n->lhs = parse_expr(cc);
        expect(cc, TK_RPAREN); /* consume ) */
        
        n->type = cast_type;
        n->cast_type = cast_type;
        return n;
    }

    if (cc->tk == TK_IDENT && strcmp(cc->tk_text, "__builtin_offsetof") == 0) {
        next_token(cc);
        expect(cc, TK_LPAREN);
        Type *st = parse_type(cc);
        char dummy[128];
        st = parse_declarator(cc, st, dummy);
        expect(cc, TK_COMMA);
        int offset = 0;
        while (cc->tk == TK_IDENT) {
            char member[128];
            strncpy(member, cc->tk_text, 127);
            member[127] = 0;
            next_token(cc);
            long long sub_off = 0;
            StructField *f = find_struct_member(st, member, &sub_off);
            offset += sub_off;
            if (f) st = f->type;
            if (cc->tk == TK_DOT) next_token(cc);
            else break;
        }
        expect(cc, TK_RPAREN);
        n = node_new(cc, ND_NUM, line);
        n->type = cc->ty_int; // size_t is unsigned long, but ty_int is fine for offset
        n->int_val = offset;
        return n;
    }

    if (cc->tk == TK_SIZEOF) {
        Type *t = 0;
        long long sz = 0;
        int is_type = 0;
        next_token(cc);
        if (cc->tk == TK_LPAREN) {
            int pk = peek_token(cc);
            if ((pk >= TK_INT && pk <= TK_DOUBLE) || (pk >= TK_STATIC && pk <= TK_INLINE) || pk == TK_STRUCT || pk == TK_UNION || pk == TK_ENUM || pk == TK_TYPEDEF || pk == TK_COMPLEX || pk == TK_ATOMIC) {
                is_type = 1;
            } else if (pk == TK_IDENT) {
                Symbol *sym = scope_find(cc, cc->peek_text);
                if (sym && sym->is_typedef) is_type = 1;
            }
        }
        
        if (is_type) {
            char dummy[MAX_IDENT];
            next_token(cc);
            t = parse_type(cc);
            t = parse_declarator(cc, t, dummy);
            expect(cc, TK_RPAREN);
        } else {
            Node *expr_n = parse_unary(cc);
            if (expr_n && expr_n->kind == ND_STR) {
                sz = cc->strings[expr_n->str_id].len + 1;
            } else if (expr_n && expr_n->type) {
                t = expr_n->type;
            }
        }
        if (sz == 0 && t) sz = type_size(t);
        if (sz == 0) sz = 8;
        n = node_num(cc, sz, line);
        n->type = cc->ty_ulong;
        return n;
    }
    if (cc->tk == TK_ALIGNOF) {
        Type *t = 0;
        int sz = 0;
        int is_type = 0;
        next_token(cc);
        if (cc->tk == TK_LPAREN) {
            int pk = peek_token(cc);
            if ((pk >= TK_INT && pk <= TK_DOUBLE) || (pk >= TK_STATIC && pk <= TK_INLINE) || pk == TK_STRUCT || pk == TK_UNION || pk == TK_ENUM || pk == TK_TYPEDEF || pk == TK_COMPLEX || pk == TK_ATOMIC) {
                is_type = 1;
            } else if (pk == TK_IDENT) {
                Symbol *sym = scope_find(cc, cc->peek_text);
                if (sym && sym->is_typedef) is_type = 1;
            }
        }
        
        if (is_type) {
            char dummy[MAX_IDENT];
            next_token(cc);
            t = parse_type(cc);
            t = parse_declarator(cc, t, dummy);
            expect(cc, TK_RPAREN);
        } else {
            Node *expr_n = parse_unary(cc);
            if (expr_n && expr_n->type) {
                t = expr_n->type;
            }
        }
        if (t) {
            zcc_validate_alignof_operand(cc, t);
            sz = type_align(t);
        }
        if (sz == 0) sz = 8;
        n = node_num(cc, sz, line);
        n->type = cc->ty_ulong;
        return n;
    }

    if (cc->tk == TK_LPAREN) {
        int pk;
        int is_cast;
        int curr_tk;
        char curr_txt[MAX_IDENT];
        
        pk = peek_token(cc);
        is_cast = 0;
        curr_tk = cc->tk;
        strncpy(curr_txt, cc->tk_text, MAX_IDENT - 1);
        curr_txt[MAX_IDENT - 1] = 0;
        cc->tk = pk;
        strncpy(cc->tk_text, cc->peek_text, MAX_IDENT - 1);
        cc->tk_text[MAX_IDENT - 1] = 0;
        if (is_type_token(cc)) is_cast = 1;
        cc->tk = curr_tk;
        strncpy(cc->tk_text, curr_txt, MAX_IDENT - 1);
        cc->tk_text[MAX_IDENT - 1] = 0;
        
        if (is_cast) {
            char dummy[MAX_IDENT];
            Type *cast_type;
            next_token(cc); /* consume LPAREN */
            cast_type = parse_type(cc);
            cast_type = parse_declarator(cc, cast_type, dummy);
            expect(cc, TK_RPAREN);
            if (cc->tk == TK_LBRACE) {
                Symbol *sym;
                char tmp_name[32];
                sprintf(tmp_name, ".L_comp_%d", cc->label_count++);
                sym = scope_add_local(cc, tmp_name, cast_type);

                Node *var_n_final = node_new(cc, ND_VAR, line);
                strncpy(var_n_final->name, tmp_name, MAX_IDENT - 1);
                var_n_final->sym = sym;
                var_n_final->type = cast_type;

                Node *expr = 0;
                next_token(cc); /* skip { */

                if (cast_type->kind == TY_STRUCT || cast_type->kind == TY_UNION) {
                    StructField *sf = cast_type->fields;
                    while (cc->tk != TK_RBRACE && cc->tk != TK_EOF && sf) {
                        StructField *root_sf = sf;
                        long long member_off = sf->offset;
                        if (cc->tk == TK_DOT) {
                            Type *curr_t = cast_type;
                            int first_dot = 1;
                            member_off = 0;
                            while (cc->tk == TK_DOT) {
                                next_token(cc); /* consume '.' */
                                if (cc->tk == TK_IDENT) {
                                    long long sub_off = 0;
                                    StructField *matched = find_struct_member(curr_t, cc->tk_text, &sub_off);
                                    if (matched) {
                                        sf = matched;
                                        member_off += sub_off;
                                        curr_t = matched->type;
                                        if (first_dot) {
                                            root_sf = matched;
                                            first_dot = 0;
                                        }
                                    }
                                    next_token(cc); /* consume ident */
                                }
                            }
                            if (cc->tk == TK_ASSIGN) {
                                next_token(cc); /* consume '=' */
                            }
                        }
                        int sub_brace = 0;
                        while (cc->tk == TK_LBRACE && sf && sf->type && (sf->type->kind == TY_STRUCT || sf->type->kind == TY_UNION) && sf->type->fields) {
                            next_token(cc);
                            sub_brace++;
                            sf = sf->type->fields;
                            member_off += sf->offset;
                        }
                        Node *var_n = node_new(cc, ND_VAR, line);
                        strncpy(var_n->name, tmp_name, MAX_IDENT - 1);
                        var_n->sym = sym;
                        var_n->type = cast_type;

                        Node *mem_n = node_new(cc, ND_MEMBER, line);
                        mem_n->lhs = var_n;
                        strncpy(mem_n->member_name, sf->name, MAX_IDENT - 1);
                        mem_n->member_offset = member_off;
                        mem_n->type = sf->type;
                        mem_n->member_size = type_size(sf->type);
                        mem_n->is_bitfield = sf->is_bitfield;
                        mem_n->bit_offset = sf->bit_offset;
                        mem_n->bit_size = sf->bit_size;

                        Node *asgn_v = parse_assign(cc);
                        while (sub_brace > 0) { if (cc->tk == TK_COMMA) next_token(cc); expect(cc, TK_RBRACE); sub_brace--; }
                        Node *asgn_n = node_new(cc, ND_ASSIGN, line);
                        asgn_n->lhs = mem_n;
                        asgn_n->rhs = ensure_type(cc, asgn_v, mem_n->type);
                        asgn_n->type = mem_n->type;

                        if (expr) {
                            Node *cma = node_new(cc, ND_COMMA_EXPR, line);
                            cma->lhs = expr;
                            cma->rhs = asgn_n;
                            cma->type = asgn_n->type;
                            expr = cma;
                        } else {
                            expr = asgn_n;
                        }

                        if (cast_type->kind == TY_UNION) {
                            if (cc->tk == TK_COMMA) next_token(cc);
                            break;
                        }

                        sf = root_sf->next;
                        if (cc->tk == TK_COMMA) next_token(cc);
                    }
                } else if (cast_type->kind == TY_ARRAY) {
                    int idx = 0;
                    while (cc->tk != TK_RBRACE && cc->tk != TK_EOF) {
                        Node *var_n = node_new(cc, ND_VAR, line);
                        strncpy(var_n->name, tmp_name, MAX_IDENT - 1);
                        var_n->sym = sym;
                        var_n->type = cast_type;

                        Node *add_n = node_new(cc, ND_ADD, line);
                        add_n->lhs = var_n;
                        add_n->rhs = node_num(cc, (long long)idx, line);
                        add_n->type = cast_type;

                        Node *deref_n = node_new(cc, ND_DEREF, line);
                        deref_n->lhs = add_n;
                        deref_n->type = cast_type->base;

                        Node *asgn_v = parse_assign(cc);
                        Node *asgn_n = node_new(cc, ND_ASSIGN, line);
                        asgn_n->lhs = deref_n;
                        asgn_n->rhs = ensure_type(cc, asgn_v, cast_type->base);
                        asgn_n->type = cast_type->base;

                        if (expr) {
                            Node *cma = node_new(cc, ND_COMMA_EXPR, line);
                            cma->lhs = expr;
                            cma->rhs = asgn_n;
                            cma->type = asgn_n->type;
                            expr = cma;
                        } else {
                            expr = asgn_n;
                        }

                        idx++;
                        if (cc->tk == TK_COMMA) next_token(cc);
                    }
                } else {
                    Node *var_n = node_new(cc, ND_VAR, line);
                    strncpy(var_n->name, tmp_name, MAX_IDENT - 1);
                    var_n->sym = sym;
                    var_n->type = cast_type;

                    Node *asgn_v = parse_assign(cc);
                    Node *asgn_n = node_new(cc, ND_ASSIGN, line);
                    asgn_n->lhs = var_n;
                    asgn_n->rhs = ensure_type(cc, asgn_v, cast_type);
                    asgn_n->type = cast_type;
                    expr = asgn_n;
                    if (cc->tk == TK_COMMA) next_token(cc);
                }

                while (cc->tk != TK_RBRACE && cc->tk != TK_EOF) next_token(cc);
                expect(cc, TK_RBRACE);

                if (!expr) expr = var_n_final;
                else {
                    Node *cma = node_new(cc, ND_COMMA_EXPR, line);
                    cma->lhs = expr;
                    cma->rhs = var_n_final;
                    cma->type = cast_type;
                    expr = cma;
                }
                return expr;
            }

            n = node_new(cc, ND_CAST, line);
            n->lhs = parse_unary(cc);
            n->type = cast_type;
            n->cast_type = cast_type;
            return n;
        }
    }

    if (cc->tk == TK_MINUS) {
        next_token(cc);
        n = node_new(cc, ND_NEG, line);
        n->lhs = parse_unary(cc);
        n->type = n->lhs ? integer_promotion(cc, n->lhs->type) : cc->ty_int;
        n->lhs = ensure_type(cc, n->lhs, n->type);
        return n;
    }
    if (cc->tk == TK_PLUS) {
        next_token(cc);
        n = parse_unary(cc);
        return n ? ensure_type(cc, n, integer_promotion(cc, n->type)) : n;
    }
    if (cc->tk == TK_BANG) {
        next_token(cc);
        n = node_new(cc, ND_LNOT, line);
        n->lhs = parse_unary(cc);
        n->type = cc->ty_int;
        return n;
    }
    if (cc->tk == TK_TILDE) {
        next_token(cc);
        n = node_new(cc, ND_BNOT, line);
        n->lhs = parse_unary(cc);
        n->type = n->lhs ? integer_promotion(cc, n->lhs->type) : cc->ty_int;
        n->lhs = ensure_type(cc, n->lhs, n->type);
        return n;
    }
    if (cc->tk == TK_STAR) {
        next_token(cc);
        n = node_new(cc, ND_DEREF, line);
        n->lhs = parse_unary(cc);
        if (n->lhs->type) {
            if (n->lhs->type->base) {
                n->type = n->lhs->type->base;
            } else {
                n->type = cc->ty_int;
            }
        } else {
            n->type = cc->ty_int;
        }
        return n;
    }
    if (cc->tk == TK_AMP) {
        next_token(cc);
        n = node_new(cc, ND_ADDR, line);
        n->lhs = parse_unary(cc);
        n->type = type_ptr(cc, n->lhs->type);
        return n;
    }
    if (cc->tk == TK_LAND) {
        next_token(cc);
        n = node_new(cc, ND_ADDR_LABEL, line);
        if (cc->tk == TK_IDENT) {
            strncpy(n->label_name, cc->tk_text, MAX_IDENT - 1);
            n->label_name[MAX_IDENT - 1] = '\0';
            next_token(cc);
        }
        strncpy(n->func_name, cc->current_func, MAX_IDENT - 1);
        n->func_name[MAX_IDENT - 1] = '\0';
        n->type = type_ptr(cc, cc->ty_void);
        return n;
    }
    if (cc->tk == TK_INC) {
        next_token(cc);
        n = node_new(cc, ND_PRE_INC, line);
        n->lhs = parse_unary(cc);
        n->type = n->lhs->type;
        return n;
    }
    if (cc->tk == TK_DEC) {
        next_token(cc);
        n = node_new(cc, ND_PRE_DEC, line);
        n->lhs = parse_unary(cc);
        n->type = n->lhs->type;
        return n;
    }

    return parse_postfix(cc);
}

/* --- binary operators: mul, add, shift, relational, equality, bit, logical --- */

static Type *integer_promotion(Compiler *cc, Type *ty) {
    if (!ty) return ty;
    if (ty->kind == TY_CHAR || ty->kind == TY_UCHAR || ty->kind == TY_SHORT || ty->kind == TY_USHORT || ty->kind == TY_ENUM) {
        return cc->ty_int;
    }
    return ty;
}

static Type *usual_arith_conv(Compiler *cc, Type *t1, Type *t2) {
    if (!t1) return t2;
    if (!t2) return t1;
    if (is_complex_type(t1) || is_complex_type(t2)) {
        if (t1->kind == TY_LONGDOUBLE_COMPLEX || t2->kind == TY_LONGDOUBLE_COMPLEX) return type_complex(cc, TY_LONGDOUBLE);
        if (t1->kind == TY_DOUBLE_COMPLEX || t2->kind == TY_DOUBLE_COMPLEX) return type_complex(cc, TY_DOUBLE);
        if (t1->kind == TY_FLOAT_COMPLEX || t2->kind == TY_FLOAT_COMPLEX) {
            if (t1->kind == TY_DOUBLE || t2->kind == TY_DOUBLE) return type_complex(cc, TY_DOUBLE);
            if (t1->kind == TY_LONGDOUBLE || t2->kind == TY_LONGDOUBLE) return type_complex(cc, TY_LONGDOUBLE);
            return type_complex(cc, TY_FLOAT);
        }
        if (t1->kind == TY_LONGDOUBLE || t2->kind == TY_LONGDOUBLE) return type_complex(cc, TY_LONGDOUBLE);
        if (t1->kind == TY_DOUBLE || t2->kind == TY_DOUBLE) return type_complex(cc, TY_DOUBLE);
        return type_complex(cc, TY_FLOAT);
    }
    if (t1->kind == TY_LONGDOUBLE || t2->kind == TY_LONGDOUBLE) return cc->ty_longdouble;
    if (t1->kind == TY_DOUBLE || t2->kind == TY_DOUBLE) return cc->ty_double;
    if (t1->kind == TY_FLOAT || t2->kind == TY_FLOAT) return cc->ty_float;
    if (t1->kind == TY_PTR) return t1;
    if (t2->kind == TY_PTR) return t2;

    t1 = integer_promotion(cc, t1);
    t2 = integer_promotion(cc, t2);

    int sz1 = type_size(t1);
    int sz2 = type_size(t2);

    if (sz1 == sz2 && is_unsigned_type(t1) == is_unsigned_type(t2)) return t1;

    if (sz1 >= 8 || sz2 >= 8) {
        if (sz1 == sz2) {
            return is_unsigned_type(t1) ? t1 : t2;
        }
        Type *larger = (sz1 > sz2) ? t1 : t2;
        Type *smaller = (sz1 > sz2) ? t2 : t1;
        if (is_unsigned_type(larger) || !is_unsigned_type(smaller)) {
            return larger;
        }
        if (type_size(larger) > type_size(smaller)) {
            return larger;
        }
        return cc->ty_ulong;
    }

    if (is_unsigned_type(t1) || is_unsigned_type(t2)) return cc->ty_uint;
    return cc->ty_int;
}

static Node *ensure_type(Compiler *cc, Node *n, Type *ty) {
    if (!n || !n->type || !ty) return n;
    if (n->type == ty) return n;
    if (n->type->kind == ty->kind && !is_pointer(n->type) && n->type->kind != TY_ARRAY && n->type->kind != TY_STRUCT && n->type->kind != TY_UNION) return n;
    Node *c = node_new(cc, ND_CAST, n->line);
    c->lhs = n;
    c->cast_type = ty;
    c->type = ty;
    return c;
}

Node *parse_mul(Compiler *cc) {
    Node *n;
    n = parse_unary(cc);
    while (cc->tk == TK_STAR || cc->tk == TK_SLASH || cc->tk == TK_PERCENT) {
        int op;
        int line;
        Node *rhs;
        Node *binop;
        Type *pt;
        line = cc->tk_line;
        if (cc->tk == TK_STAR) op = ND_MUL;
        else if (cc->tk == TK_SLASH) op = ND_DIV;
        else op = ND_MOD;
        next_token(cc);
        rhs = parse_unary(cc);
        pt = usual_arith_conv(cc, n->type, rhs->type);
        n = ensure_type(cc, n, pt);
        rhs = ensure_type(cc, rhs, pt);
        binop = node_new(cc, op, line);
        binop->lhs = n;
        binop->rhs = rhs;
        binop->type = pt;
        n = binop;
    }
    return n;
}

Node *parse_add(Compiler *cc) {
    Node *n;
    Type *pt;
    n = parse_mul(cc);
    while (cc->tk == TK_PLUS || cc->tk == TK_MINUS) {
        int op;
        int line;
        Node *rhs;
        Node *binop;
        line = cc->tk_line;
        if (cc->tk == TK_PLUS) op = ND_ADD;
        else op = ND_SUB;
        next_token(cc);
        rhs = parse_mul(cc);
        binop = node_new(cc, op, line);
        binop->lhs = n;
        binop->rhs = rhs;
        /* pointer arithmetic */
        if (is_pointer(n->type)) {
            binop->type = n->type;
        } else if (is_pointer(rhs->type)) {
            binop->type = rhs->type;
        } else {
            pt = usual_arith_conv(cc, n->type, rhs->type);
            n = ensure_type(cc, n, pt);
            rhs = ensure_type(cc, rhs, pt);
            binop->lhs = n;
            binop->rhs = rhs;
            binop->type = pt;
        }
        n = binop;
    }
    return n;
}

Node *parse_shift(Compiler *cc) {
    Node *n;
    n = parse_add(cc);
    while (cc->tk == TK_SHL || cc->tk == TK_SHR) {
        int op;
        int line;
        Node *rhs;
        Node *binop;
        line = cc->tk_line;
        if (cc->tk == TK_SHL) op = ND_SHL;
        else op = ND_SHR;
        next_token(cc);
        rhs = parse_add(cc);
        Type *pt = integer_promotion(cc, n->type);
        n = ensure_type(cc, n, pt);
        rhs = ensure_type(cc, rhs, integer_promotion(cc, rhs->type));
        binop = node_new(cc, op, line);
        binop->lhs = n;
        binop->rhs = rhs;
        binop->type = pt;
        n = binop;
    }
    return n;
}

Node *parse_relational(Compiler *cc) {
    Node *n;
    n = parse_shift(cc);
    while (cc->tk == TK_LT || cc->tk == TK_GT || cc->tk == TK_LE || cc->tk == TK_GE) {
        int op;
        int line;
        Node *rhs;
        Node *binop;
        Type *pt;
        line = cc->tk_line;
        if (cc->tk == TK_LT) op = ND_LT;
        else if (cc->tk == TK_GT) op = ND_GT;
        else if (cc->tk == TK_LE) op = ND_LE;
        else op = ND_GE;
        next_token(cc);
        rhs = parse_shift(cc);
        pt = usual_arith_conv(cc, n->type, rhs->type);
        n = ensure_type(cc, n, pt);
        rhs = ensure_type(cc, rhs, pt);
        binop = node_new(cc, op, line);
        binop->lhs = n;
        binop->rhs = rhs;
        binop->type = cc->ty_int;
        n = binop;
    }
    return n;
}

Node *parse_equality(Compiler *cc) {
    Node *n;
    n = parse_relational(cc);
    while (cc->tk == TK_EQ || cc->tk == TK_NE) {
        int op;
        int line;
        Node *rhs;
        Node *binop;
        Type *pt;
        line = cc->tk_line;
        if (cc->tk == TK_EQ) op = ND_EQ;
        else op = ND_NE;
        next_token(cc);
        rhs = parse_relational(cc);
        pt = usual_arith_conv(cc, n->type, rhs->type);
        n = ensure_type(cc, n, pt);
        rhs = ensure_type(cc, rhs, pt);
        binop = node_new(cc, op, line);
        binop->lhs = n;
        binop->rhs = rhs;
        binop->type = cc->ty_int;
        n = binop;
    }
    return n;
}

Node *parse_bitand(Compiler *cc) {
    Node *n;
    n = parse_equality(cc);
    while (cc->tk == TK_AMP) {
        int line;
        Node *rhs;
        Node *binop;
        Type *pt;
        line = cc->tk_line;
        next_token(cc);
        rhs = parse_equality(cc);
        pt = usual_arith_conv(cc, n->type, rhs->type);
        n = ensure_type(cc, n, pt);
        rhs = ensure_type(cc, rhs, pt);
        binop = node_new(cc, ND_BAND, line);
        binop->lhs = n;
        binop->rhs = rhs;
        binop->type = pt;
        n = binop;
    }
    return n;
}

Node *parse_bitxor(Compiler *cc) {
    Node *n;
    n = parse_bitand(cc);
    while (cc->tk == TK_CARET) {
        int line;
        Node *rhs;
        Node *binop;
        Type *pt;
        line = cc->tk_line;
        next_token(cc);
        rhs = parse_bitand(cc);
        pt = usual_arith_conv(cc, n->type, rhs->type);
        n = ensure_type(cc, n, pt);
        rhs = ensure_type(cc, rhs, pt);
        binop = node_new(cc, ND_BXOR, line);
        binop->lhs = n;
        binop->rhs = rhs;
        binop->type = pt;
        n = binop;
    }
    return n;
}

Node *parse_bitor(Compiler *cc) {
    Node *n;
    Type *pt;
    n = parse_bitxor(cc);
    while (cc->tk == TK_PIPE) {
        int line;
        Node *rhs;
        Node *binop;
        line = cc->tk_line;
        next_token(cc);
        rhs = parse_bitxor(cc);
        pt = usual_arith_conv(cc, n->type, rhs->type);
        n = ensure_type(cc, n, pt);
        rhs = ensure_type(cc, rhs, pt);
        binop = node_new(cc, ND_BOR, line);
        binop->lhs = n;
        binop->rhs = rhs;
        binop->type = pt;
        n = binop;
    }
    return n;
}

Node *parse_logand(Compiler *cc) {
    Node *n;
    n = parse_bitor(cc);
    while (cc->tk == TK_LAND) {
        int line;
        Node *rhs;
        Node *binop;
        line = cc->tk_line;
        next_token(cc);
        rhs = parse_bitor(cc);
        binop = node_new(cc, ND_LAND, line);
        binop->lhs = n;
        binop->rhs = rhs;
        binop->type = cc->ty_int;
        n = binop;
    }
    return n;
}

Node *parse_logor(Compiler *cc) {
    Node *n;
    n = parse_logand(cc);
    while (cc->tk == TK_LOR) {
        int line;
        Node *rhs;
        Node *binop;
        line = cc->tk_line;
        next_token(cc);
        rhs = parse_logand(cc);
        binop = node_new(cc, ND_LOR, line);
        binop->lhs = n;
        binop->rhs = rhs;
        binop->type = cc->ty_int;
        n = binop;
    }
    return n;
}

Node *parse_ternary(Compiler *cc) {
    Node *n;
    n = parse_logor(cc);
    if (cc->tk == TK_QUESTION) {
        Node *tern;
        int line;
        line = cc->tk_line;
        next_token(cc);
        tern = node_new(cc, ND_TERNARY, line);
        tern->cond = n;
        tern->then_body = parse_expr(cc);
        expect(cc, TK_COLON);
        tern->else_body = parse_ternary(cc);
        tern->type = usual_arith_conv(cc, tern->then_body->type, tern->else_body->type);
        tern->then_body = ensure_type(cc, tern->then_body, tern->type);
        tern->else_body = ensure_type(cc, tern->else_body, tern->type);
        n = tern;
    }
    return n;
}

Node *parse_assign(Compiler *cc) {
    Node *n;
    n = parse_ternary(cc);

    if (cc->tk == TK_ASSIGN) {
        Node *asgn;
        int line;
        line = cc->tk_line;
        next_token(cc);
        asgn = node_new(cc, ND_ASSIGN, line);
        asgn->lhs = n;
        asgn->rhs = ensure_type(cc, parse_assign(cc), n->type);
        asgn->type = n->type;
        return asgn;
    }

    /* compound assignment: +=, -=, *=, /=, %=, &=, |=, ^=, <<=, >>= */
    if (cc->tk >= TK_PLUS_ASSIGN) {
        if (cc->tk <= TK_SHR_ASSIGN) {
            Node *ca;
            int line;
            int op;
            line = cc->tk_line;
            switch (cc->tk) {
                case TK_PLUS_ASSIGN:    op = ND_ADD; break;
                case TK_MINUS_ASSIGN:   op = ND_SUB; break;
                case TK_STAR_ASSIGN:    op = ND_MUL; break;
                case TK_SLASH_ASSIGN:   op = ND_DIV; break;
                case TK_PERCENT_ASSIGN: op = ND_MOD; break;
                case TK_AMP_ASSIGN:     op = ND_BAND; break;
                case TK_PIPE_ASSIGN:    op = ND_BOR; break;
                case TK_CARET_ASSIGN:   op = ND_BXOR; break;
                case TK_SHL_ASSIGN:     op = ND_SHL; break;
                case TK_SHR_ASSIGN:     op = ND_SHR; break;
                default: op = ND_ADD; break;
            }
            next_token(cc);
            Node *rhs = parse_assign(cc);
            Type *rt = (op == ND_SHL || op == ND_SHR || is_pointer(n->type))
                       ? integer_promotion(cc, rhs->type)
                       : usual_arith_conv(cc, n->type, rhs->type);
            ca = node_new(cc, ND_COMPOUND_ASSIGN, line);
            ca->compound_op = op;
            ca->lhs = n;
            ca->rhs = ensure_type(cc, rhs, rt);
            ca->type = n->type;
            return ca;
        }
    }

    return n;
}

Node *parse_expr_internal(Compiler *cc) {
    Node *n;
    n = parse_assign(cc);
    while (cc->tk == TK_COMMA) {
        Node *comma;
        int line;
        line = cc->tk_line;
        next_token(cc);
        comma = node_new(cc, ND_COMMA_EXPR, line);
        comma->lhs = n;
        comma->rhs = parse_assign(cc);
        comma->type = comma->rhs->type;
        n = comma;
    }
    return n;
}

Node *parse_expr(Compiler *cc) {
    Node *n;
    cc->telemetry_depth++;
    telemetry_emit_node(AST_ENTER_NODE, "expr", cc->telemetry_depth);
    n = parse_expr_internal(cc);
    telemetry_emit_node(AST_EXIT_NODE, "expr", cc->telemetry_depth);
    cc->telemetry_depth--;
    return n;
}

/* ================================================================ */
/* STATEMENT PARSING                                                 */
/* ================================================================ */

static Node *current_sw = 0;

static Node *parse_initializer_list(Compiler *cc, int *out_count) {
    Node *list = node_new(cc, ND_INIT_LIST, cc->line);
    int cap = 16;
    list->args = (Node **)cc_alloc(cc, sizeof(Node *) * cap);
    list->num_args = 0;
    
    if (cc->tk == TK_LBRACE) {
        next_token(cc);
    }
    
    if (cc->tk == TK_RBRACE) {
        next_token(cc);
        if (out_count) *out_count = 0;
        return list;
    }
    
    int cur_idx = 0;
    while (cc->tk != TK_EOF) {
        Node *item = NULL;
        char desig_names[8][MAX_IDENT];
        int desig_count = 0;
        int has_desig = 0;
        int desig_idx = -1;
        int range_hi = -1;
        if (cc->tk == TK_LBRACE) {
            item = parse_initializer_list(cc, NULL);
        } else if (cc->tk == TK_DOT || cc->tk == TK_LBRACKET) {
            if (cc->tk == TK_LBRACKET) {
                /* C99 array designated initializer: [index] = value or GNU [lo ... hi] = value */
                next_token(cc); /* consume '[' */
                long long idx_val = parse_const_expr(cc);
                cur_idx = desig_idx = (idx_val < 0) ? 0 : (int)idx_val;
                if (cc->tk == TK_ELLIPSIS) {
                    next_token(cc); /* consume '...' */
                    long long hi_val = parse_const_expr(cc);
                    range_hi = (hi_val < cur_idx) ? cur_idx : (int)hi_val;
                }
                expect(cc, TK_RBRACKET);
            }
            /* C99 designated initializer: .field = value
             * Consume the designator and parse the value. */
            while (cc->tk == TK_DOT) {
                next_token(cc); /* consume '.' */
                if (cc->tk == TK_IDENT) {
                    if (desig_count < 8) {
                        strncpy(desig_names[desig_count], cc->tk_text, MAX_IDENT - 1);
                        desig_names[desig_count][MAX_IDENT - 1] = '\0';
                        desig_count++;
                    }
                    has_desig = 1;
                    next_token(cc); /* consume field name */
                }
            }
            if (cc->tk == TK_ASSIGN) {
                next_token(cc); /* consume '=' */
            }
            if (cc->tk == TK_LBRACE) {
                item = parse_initializer_list(cc, NULL);
            } else {
                item = parse_assign(cc);
            }
        } else {
            item = parse_assign(cc);
        }
        
        int target_end = (range_hi >= cur_idx) ? range_hi : cur_idx;
        if (target_end >= cap) {
            Node **old_args = list->args;
            while (target_end >= cap) cap *= 2;
            list->args = (Node **)cc_alloc(cc, sizeof(Node *) * cap);
            for (int i = 0; i < list->num_args; i++) {
                list->args[i] = old_args[i];
            }
        }
        if (item && has_desig && desig_count > 0) {
            strncpy(item->member_name, desig_names[desig_count - 1], MAX_IDENT - 1);
            item->member_name[MAX_IDENT - 1] = '\0';
            for (int k = desig_count - 2; k >= 0; k--) {
                Node *wrapper = node_new(cc, ND_INIT_LIST, cc->line);
                wrapper->args = (Node **)cc_alloc(cc, sizeof(Node *));
                wrapper->args[0] = item;
                wrapper->num_args = 1;
                strncpy(wrapper->member_name, desig_names[k], MAX_IDENT - 1);
                wrapper->member_name[MAX_IDENT - 1] = '\0';
                item = wrapper;
            }
            if (desig_idx >= 0) {
                Node *outer = node_new(cc, ND_INIT_LIST, cc->line);
                outer->args = (Node **)cc_alloc(cc, sizeof(Node *));
                outer->args[0] = item;
                outer->num_args = 1;
                item = outer;
            }
        }
        for (int i = list->num_args; i < cur_idx; i++) {
            list->args[i] = node_num(cc, 0, cc->line);
        }
        for (int idx = cur_idx; idx <= target_end; idx++) {
            list->args[idx] = item;
        }
        cur_idx = target_end + 1;
        if (cur_idx > list->num_args) list->num_args = cur_idx;
        
        if (cc->tk == TK_COMMA) {
            next_token(cc);
            if (cc->tk == TK_RBRACE) {
                break;
            }
        } else {
            break;
        }
    }
    
    if (cc->tk == TK_RBRACE) {
        next_token(cc);
    } else {
        error(cc, "expected '}' in initializer list");
    }
    if (out_count) *out_count = list->num_args;
    return list;
}

int g_init_list_nodes = 0;
int g_max_init_depth = 0;

static int compute_initializer_depth(Node *init) {
    if (!init || init->kind != ND_INIT_LIST) return 0;
    int max_child_depth = 0;
    for (int i = 0; i < init->num_args; i++) {
        int d = compute_initializer_depth(init->args[i]);
        if (d > max_child_depth) max_child_depth = d;
    }
    return 1 + max_child_depth;
}

static void validate_initializer_dimensions(Compiler *cc, Type *t, Node *init) {
    if (!t || !init) return;
    
    if (init->kind == ND_INIT_LIST) {
        g_init_list_nodes++;
        
        int depth = compute_initializer_depth(init);
        if (depth > g_max_init_depth) {
            g_max_init_depth = depth;
        }
        
        if (t->kind == TY_ARRAY) {
            int len = t->array_len;
            if (len > 0 && init->num_args > len) {
                error_at(cc, init->line, "excess elements in array initializer");
            }
            Type *elem_type = t->base;
            for (int i = 0; i < init->num_args; i++) {
                Node *item = init->args[i];
                if (item->kind == ND_INIT_LIST) {
                    validate_initializer_dimensions(cc, elem_type, item);
                }
            }
        } else if (t->kind == TY_STRUCT || t->kind == TY_UNION) {
            StructField *f = t->fields;
            int field_count = 0;
            while (f) { field_count++; f = f->next; }
            
            if (init->num_args > field_count && t->kind == TY_STRUCT) {
                error_at(cc, init->line, "excess elements in struct initializer");
            }
            
            f = t->fields;
            for (int i = 0; i < init->num_args && f != NULL; i++, f = f->next) {
                Node *item = init->args[i];
                if (item && item->member_name[0]) {
                    for (StructField *sf = t->fields; sf != NULL; sf = sf->next) {
                        if (strcmp(sf->name, item->member_name) == 0) { f = sf; break; }
                    }
                }
                if (item->kind == ND_INIT_LIST) {
                    validate_initializer_dimensions(cc, f->type, item);
                }
            }
        } else {
            if (init->num_args > 1) {
                error_at(cc, init->line, "excess elements in scalar initializer");
            }
            for (int i = 0; i < init->num_args; i++) {
                Node *item = init->args[i];
                if (item->kind == ND_INIT_LIST) {
                    validate_initializer_dimensions(cc, t, item);
                }
            }
        }
    }
}

static void append_init_stmt(Compiler *cc, Node *block, int *cnt, int *cap, Node *stmt) {
    if (*cnt >= *cap) {
        Node **new_stmts = (Node **)cc_alloc(cc, sizeof(Node *) * (*cap) * 2);
        for (int j = 0; j < *cnt; j++) new_stmts[j] = block->stmts[j];
        block->stmts = new_stmts;
        *cap = (*cap) * 2;
    }
    block->stmts[(*cnt)++] = stmt;
}

static Node *make_zero_store_stmt(Compiler *cc, Node *base_var, Node *off_expr, Type *zt) {
    Node *bv = node_new(cc, ND_VAR, cc->line);
    *bv = *base_var;
    Node *cb = node_new(cc, ND_CAST, cc->line);
    cb->lhs = bv;
    cb->cast_type = cb->type = type_ptr(cc, cc->ty_char);
    Node *ad = node_new(cc, ND_ADD, cc->line);
    ad->lhs = cb;
    ad->rhs = off_expr;
    ad->type = cb->type;
    Node *ck = node_new(cc, ND_CAST, cc->line);
    ck->lhs = ad;
    ck->cast_type = ck->type = type_ptr(cc, zt);
    Node *df = node_new(cc, ND_DEREF, cc->line);
    df->lhs = ck;
    df->type = zt;
    Node *za = node_new(cc, ND_ASSIGN, cc->line);
    za->lhs = df;
    za->rhs = ensure_type(cc, node_num(cc, 0, cc->line), zt);
    za->type = zt;
    return za;
}

static void emit_local_initializer(Compiler *cc, Node *block, int *cnt, int *cap, Node *base_var, Type *curr_type, Node *init_list, long long offset) {
    if (curr_type->kind == TY_ARRAY) {
        Type *elem_type = curr_type->base;
        long long elem_sz = type_size(elem_type);
        long long total_sz = type_size(curr_type);
        int needs_zero_fill = (offset == 0 && total_sz > 0 &&
            (curr_type->array_len <= 0 || init_list->num_args < curr_type->array_len ||
             (elem_type && (elem_type->kind == TY_ARRAY || elem_type->kind == TY_STRUCT || elem_type->kind == TY_UNION))));
        if (needs_zero_fill) {
            if (total_sz <= 128LL) {
                for (long long z = 0; z < total_sz; ) {
                    long long step = (z + 8LL <= total_sz) ? 8LL : ((z + 4LL <= total_sz) ? 4LL : 1LL);
                    Type *zt = (step == 8LL) ? cc->ty_long : ((step == 4LL) ? cc->ty_int : cc->ty_char);
                    append_init_stmt(cc, block, cnt, cap,
                        make_zero_store_stmt(cc, base_var, node_num(cc, z, cc->line), zt));
                    z += step;
                }
            } else {
                long long aligned_sz = total_sz & ~7LL;
                char zname[64];
                snprintf(zname, sizeof(zname), "__zcc_az_%d", cc->label_count++);
                Symbol *zsym = scope_add_local(cc, zname, cc->ty_long);

                Node *zvar_init = node_new(cc, ND_VAR, cc->line);
                strncpy(zvar_init->name, zname, MAX_IDENT - 1);
                zvar_init->sym = zsym;
                zvar_init->type = cc->ty_long;
                Node *zinit_asgn = node_new(cc, ND_ASSIGN, cc->line);
                zinit_asgn->lhs = zvar_init;
                zinit_asgn->rhs = ensure_type(cc, node_num(cc, 0, cc->line), cc->ty_long);
                zinit_asgn->type = cc->ty_long;
                append_init_stmt(cc, block, cnt, cap, zinit_asgn);

                Node *zvar_cond = node_new(cc, ND_VAR, cc->line);
                strncpy(zvar_cond->name, zname, MAX_IDENT - 1);
                zvar_cond->sym = zsym;
                zvar_cond->type = cc->ty_long;
                Node *cond = node_new(cc, ND_LT, cc->line);
                cond->lhs = zvar_cond;
                cond->rhs = ensure_type(cc, node_num(cc, aligned_sz, cc->line), cc->ty_long);
                cond->type = cc->ty_int;

                Node *zvar_idx = node_new(cc, ND_VAR, cc->line);
                strncpy(zvar_idx->name, zname, MAX_IDENT - 1);
                zvar_idx->sym = zsym;
                zvar_idx->type = cc->ty_long;
                Node *store_stmt = make_zero_store_stmt(cc, base_var, zvar_idx, cc->ty_long);

                Node *zvar_lhs = node_new(cc, ND_VAR, cc->line);
                strncpy(zvar_lhs->name, zname, MAX_IDENT - 1);
                zvar_lhs->sym = zsym;
                zvar_lhs->type = cc->ty_long;
                Node *zvar_rhs = node_new(cc, ND_VAR, cc->line);
                strncpy(zvar_rhs->name, zname, MAX_IDENT - 1);
                zvar_rhs->sym = zsym;
                zvar_rhs->type = cc->ty_long;
                Node *zadd = node_new(cc, ND_ADD, cc->line);
                zadd->lhs = zvar_rhs;
                zadd->rhs = ensure_type(cc, node_num(cc, 8, cc->line), cc->ty_long);
                zadd->type = cc->ty_long;
                Node *zinc = node_new(cc, ND_ASSIGN, cc->line);
                zinc->lhs = zvar_lhs;
                zinc->rhs = zadd;
                zinc->type = cc->ty_long;

                Node *wbody = node_new(cc, ND_BLOCK, cc->line);
                wbody->stmts = (Node **)cc_alloc(cc, sizeof(Node *) * 2);
                wbody->stmts[0] = store_stmt;
                wbody->stmts[1] = zinc;
                wbody->num_stmts = 2;

                Node *wnode = node_new(cc, ND_WHILE, cc->line);
                wnode->cond = cond;
                wnode->body = wbody;
                append_init_stmt(cc, block, cnt, cap, wnode);

                for (long long z = aligned_sz; z < total_sz; z++) {
                    append_init_stmt(cc, block, cnt, cap,
                        make_zero_store_stmt(cc, base_var, node_num(cc, z, cc->line), cc->ty_char));
                }
            }
        }
        for (int i = 0; i < init_list->num_args; i++) {
            Node *item = init_list->args[i];
            if (item->kind == ND_INIT_LIST) {
                emit_local_initializer(cc, block, cnt, cap, base_var, elem_type, item, offset + (long long)i * elem_sz);
            } else if ((elem_type->kind == TY_ARRAY || elem_type->kind == TY_STRUCT || elem_type->kind == TY_UNION) &&
                       !(item->type && (item->type->kind == TY_STRUCT || item->type->kind == TY_UNION))) {
                Node dummy_list;
                Node *dargs[1];
                memset(&dummy_list, 0, sizeof(Node));
                dargs[0] = item;
                dummy_list.kind = ND_INIT_LIST;
                dummy_list.args = dargs;
                dummy_list.num_args = 1;
                emit_local_initializer(cc, block, cnt, cap, base_var, elem_type, &dummy_list, offset + (long long)i * elem_sz);
            } else {
                /* Cast base to char* so byte offset is not double-scaled */
                Node *cast_base = node_new(cc, ND_CAST, cc->line);
                cast_base->lhs = base_var;
                cast_base->cast_type = type_ptr(cc, cc->ty_char);
                cast_base->type = type_ptr(cc, cc->ty_char);

                Node *add = node_new(cc, ND_ADD, cc->line);
                add->lhs = cast_base;
                add->rhs = node_num(cc, offset + (long long)i * elem_sz, cc->line);
                add->type = type_ptr(cc, cc->ty_char);

                /* Cast result back to elem_type* for correct deref */
                Node *cast_back = node_new(cc, ND_CAST, cc->line);
                cast_back->lhs = add;
                cast_back->cast_type = type_ptr(cc, elem_type);
                cast_back->type = type_ptr(cc, elem_type);
                
                Node *deref = node_new(cc, ND_DEREF, cc->line);
                deref->lhs = cast_back;
                deref->type = elem_type;
                
                Node *asgn = node_new(cc, ND_ASSIGN, cc->line);
                asgn->lhs = deref;
                asgn->rhs = ensure_type(cc, item, elem_type);
                asgn->type = elem_type;
                
                append_init_stmt(cc, block, cnt, cap, asgn);
            }
        }
    } else if (curr_type->kind == TY_STRUCT || curr_type->kind == TY_UNION) {
        if (offset == 0) {
            for (long long z = 0, sz = type_size(curr_type); z < sz; ) {
                long long step = (z + 8LL <= sz) ? 8LL : ((z + 4LL <= sz) ? 4LL : 1LL);
                Type *zt = (step == 8LL) ? cc->ty_long : ((step == 4LL) ? cc->ty_int : cc->ty_char);
                Node *cb = node_new(cc, ND_CAST, cc->line); cb->lhs = base_var; cb->cast_type = cb->type = type_ptr(cc, cc->ty_char);
                Node *ad = node_new(cc, ND_ADD, cc->line); ad->lhs = cb; ad->rhs = node_num(cc, z, cc->line); ad->type = cb->type;
                Node *ck = node_new(cc, ND_CAST, cc->line); ck->lhs = ad; ck->cast_type = ck->type = type_ptr(cc, zt);
                Node *df = node_new(cc, ND_DEREF, cc->line); df->lhs = ck; df->type = zt;
                Node *za = node_new(cc, ND_ASSIGN, cc->line); za->lhs = df; za->rhs = ensure_type(cc, node_num(cc, 0, cc->line), zt); za->type = zt;
                append_init_stmt(cc, block, cnt, cap, za);
                z += step;
            }
        }
        StructField *f = curr_type->fields;
        int i = 0;
        while (i < init_list->num_args) {
            Node *item = init_list->args[i];
            i++;

            if (item && item->member_name[0]) {
                for (StructField *sf = curr_type->fields; sf != NULL; sf = sf->next) {
                    if (strcmp(sf->name, item->member_name) == 0) { f = sf; break; }
                }
            } else {
                /* Skip anonymous bitfields (e.g. :0 or :5) for positional items */
                while (f != NULL && f->name[0] == '\0' && f->type->kind != TY_STRUCT && f->type->kind != TY_UNION) {
                    f = f->next;
                }
            }
            if (f == NULL) break;

            if (item->kind == ND_INIT_LIST) {
                emit_local_initializer(cc, block, cnt, cap, base_var, f->type, item, offset + f->offset);
            } else if ((f->type->kind == TY_ARRAY || f->type->kind == TY_STRUCT || f->type->kind == TY_UNION) &&
                       !(item->type && (item->type->kind == TY_STRUCT || item->type->kind == TY_UNION))) {
                Node dummy_list; Node *dargs[1]; memset(&dummy_list, 0, sizeof(Node));
                dargs[0] = item; dummy_list.kind = ND_INIT_LIST; dummy_list.args = dargs; dummy_list.num_args = 1;
                emit_local_initializer(cc, block, cnt, cap, base_var, f->type, &dummy_list, offset + f->offset);
            } else {
                Node *target;
                if (f->is_bitfield) {
                    /* CG-BITFIELD-001: emit ND_MEMBER so part4.c:1028 (read-modify-write
                     * bitfield insert) is reached. ND_DEREF lhs silently bypasses it.
                     * Use a fresh ND_VAR per field (same sym) to avoid aliasing. */
                    Node *fresh_var = node_new(cc, ND_VAR, cc->line);
                    *fresh_var = *base_var;   /* copy all fields including sym, name, type */
                    target = node_new(cc, ND_MEMBER, cc->line);
                    target->lhs = fresh_var;  /* fresh var pointing to the struct symbol */
                    target->type = f->type;
                    target->is_bitfield   = 1;
                    target->bit_offset    = f->bit_offset;
                    target->bit_size      = f->bit_size;
                    target->member_offset = f->offset;       /* byte offset of storage unit */
                    target->member_size   = type_size(f->type); /* storage unit width */
                } else {
                    /* Cast base to char* so byte offset is not double-scaled */
                    Node *cast_base = node_new(cc, ND_CAST, cc->line);
                    cast_base->lhs = base_var;
                    cast_base->cast_type = type_ptr(cc, cc->ty_char);
                    cast_base->type = type_ptr(cc, cc->ty_char);

                    Node *add = node_new(cc, ND_ADD, cc->line);
                    add->lhs = cast_base;
                    add->rhs = node_num(cc, offset + f->offset, cc->line);
                    add->type = type_ptr(cc, cc->ty_char);

                    /* Cast result back to field type* for correct deref */
                    Node *cast_back = node_new(cc, ND_CAST, cc->line);
                    cast_back->lhs = add;
                    cast_back->cast_type = type_ptr(cc, f->type);
                    cast_back->type = type_ptr(cc, f->type);
                    
                    target = node_new(cc, ND_DEREF, cc->line);
                    target->lhs = cast_back;
                    target->type = f->type;
                }
                
                Node *asgn = node_new(cc, ND_ASSIGN, cc->line);
                asgn->lhs = target;
                asgn->rhs = ensure_type(cc, item, f->type);
                asgn->type = f->type;
                
                if (*cnt >= *cap) {
                    Node **new_stmts = (Node **)cc_alloc(cc, sizeof(Node *) * (*cap) * 2);
                    for (int j = 0; j < *cnt; j++) new_stmts[j] = block->stmts[j];
                    block->stmts = new_stmts;
                    *cap = (*cap) * 2;
                }
                block->stmts[(*cnt)++] = asgn;
            }
            f = f->next;
        }
    }
}

#define ZCC_INLINE_ASM_PARSE
#include "zcc_inline_asm.h"

Node *parse_stmt_internal(Compiler *cc) {
    int line;
    line = cc->tk_line;

    if (cc->tk == TK_LBRACKET && peek_token(cc) == TK_LBRACKET) {
        skip_c23_attributes(cc);
        if (cc->tk == TK_SEMI) {
            next_token(cc);
            return node_new(cc, ND_NOP, line);
        }
    }

    if (cc->tk == TK_STATIC_ASSERT) {
        extern void zcc_handle_static_assert(Node *condition, const char *message, int loc);
        next_token(cc);
        expect(cc, TK_LPAREN);
        Node *cond = parse_assign(cc);
        expect(cc, TK_COMMA);
        char *msg = 0;
        if (cc->tk == TK_STR) {
            msg = cc_strdup(cc, cc->tk_str);
            next_token(cc);
        } else {
            error(cc, "expected string literal for static assertion message");
        }
        expect(cc, TK_RPAREN);
        expect(cc, TK_SEMI);
        zcc_handle_static_assert(cond, msg, line);
        return node_new(cc, ND_NOP, line);
    }

    if (cc->tk == TK_USING) {
        while (cc->tk != TK_SEMI && cc->tk != TK_EOF) {
            next_token(cc);
        }
        if (cc->tk == TK_SEMI) {
            next_token(cc);
        }
        return node_new(cc, ND_NOP, line);
    }

    /* CG-FRONTEND-ASM-001: capture __asm__(...) / asm(...) statements.
     * Previously returned ND_NOP (silent elision). Now creates ND_ASM node
     * with the raw string and a capability tier so codegen can
     *   (a) emit zero-operand asm directly (Tier 0/1)
     *   (b) warn for constraint/clobber forms (Tier 2+)
     *   (c) error under --error-unsupported-asm (Tier 3+)
     *
     * Tier classification:
     *   0  = no operands, no clobbers — passthrough safe (nop/pause/hlt)
     *   1  = volatile qualifier only — passthrough safe
     *   2  = clobbers present ("eax","ebx"...) — warn
     *   3  = output/input operand constraints — warn or error
     */
    if (cc->tk == TK_ASM || (cc->tk == TK_IDENT && (
        strcmp(cc->tk_text, "__asm__") == 0 ||
        strcmp(cc->tk_text, "asm") == 0 ||
        strcmp(cc->tk_text, "__asm") == 0))) {
        char asm_buf[4096];
        int asm_tier = 0;
        int i = 0;
        Node *asmn;
        next_token(cc); /* consume asm keyword */
        /* skip optional volatile qualifier */
        if (cc->tk == TK_IDENT && (strcmp(cc->tk_text, "__volatile__") == 0 ||
            strcmp(cc->tk_text, "volatile") == 0)) {
            asm_tier = 1;
            next_token(cc);
        }
        if (cc->tk == TK_VOLATILE) {
            asm_tier = 1;
            next_token(cc);
        }
        asmn = node_new(cc, ND_ASM, line);
        /* Extract string from ("...") */
        if (cc->tk == TK_LPAREN) {
            next_token(cc);
            /* Grab string literal(s) as the asm template */
            while (cc->tk == TK_STR) {
                int slen = 0;
                const char *s = cc->tk_str;
                while (s[slen] && i < 4090) { asm_buf[i++] = s[slen++]; }
                asm_buf[i] = 0;
                next_token(cc);
            }
            if (cc->tk == TK_COLON) {
                parse_extended_asm_operands(cc, asmn);
                asm_tier = 3;
            } else {
                while (cc->tk != TK_RPAREN && cc->tk != TK_EOF) next_token(cc);
                if (cc->tk == TK_RPAREN) next_token(cc);
            }
        }
        if (cc->tk == TK_SEMI) next_token(cc);
        asmn->asm_string = cc_strdup(cc, asm_buf);
        asmn->asm_tier   = asm_tier;
        return asmn;
    }

    /* block */
    if (cc->tk == TK_LBRACE) {
        Node *block;
        int cap;
        int cnt;
        next_token(cc);
        scope_push(cc);
        block = node_new(cc, ND_BLOCK, line);
        cap = 64;
        block->stmts = (Node **)cc_alloc(cc, sizeof(Node *) * cap);
        cnt = 0;
        while (cc->tk != TK_RBRACE) {
            int prev_pos;
            int no_progress_count;
            if (cc->tk == TK_EOF) break;
            if (cnt >= 4096) {
                error(cc, "block has too many statements (possible parser loop)");
                break;
            }
            if (cnt >= cap) {
                Node **old;
                int newcap;
                int i;
                old = block->stmts;
                newcap = cap * 2;
                if (newcap > 4096) newcap = 4096;
                block->stmts = (Node **)cc_alloc(cc, sizeof(Node *) * newcap);
                for (i = 0; i < cnt; i++) block->stmts[i] = old[i];
                cap = newcap;
            }
            prev_pos = cc->pos;
            block->stmts[cnt] = parse_stmt(cc);
            cnt++;
            no_progress_count = 0;
            /* avoid infinite loop if parse_stmt didn't consume (e.g. after error) */
            while (cc->pos == prev_pos && cc->tk != TK_RBRACE && cc->tk != TK_EOF) {
                next_token(cc);
                no_progress_count++;
                if (no_progress_count > 1024) {
                    error(cc, "parser stuck (no progress after 1024 tokens)");
                    block->num_stmts = cnt;
                    scope_pop(cc);
                    return block;
                }
            }
        }
        block->num_stmts = cnt;
        scope_pop(cc);
        expect(cc, TK_RBRACE);
        return block;
    }

    /* return */
    if (cc->tk == TK_RETURN) {
        Node *ret;
        next_token(cc);
        ret = node_new(cc, ND_RETURN, line);
        if (cc->tk != TK_SEMI) {
            ret->lhs = parse_expr(cc);
        }
            expect(cc, TK_SEMI);
        return ret;
    }

    /* if */
    if (cc->tk == TK_IF) {
        Node *ifn;
        next_token(cc);
        expect(cc, TK_LPAREN);
        ifn = node_new(cc, ND_IF, line);
        ifn->cond = parse_expr(cc);
        expect(cc, TK_RPAREN);
        ifn->then_body = parse_stmt(cc);
        if (cc->tk == TK_ELSE) {
            next_token(cc);
            ifn->else_body = parse_stmt(cc);
        }
        return ifn;
    }

    /* while */
    if (cc->tk == TK_WHILE) {
        Node *wh;
        next_token(cc);
        expect(cc, TK_LPAREN);
        wh = node_new(cc, ND_WHILE, line);
        wh->cond = parse_expr(cc);
        expect(cc, TK_RPAREN);
        wh->body = parse_stmt(cc);
        return wh;
    }

    /* for */
    if (cc->tk == TK_FOR) {
        Node *forn;
        next_token(cc);
        expect(cc, TK_LPAREN);
        forn = node_new(cc, ND_FOR, line);

        scope_push(cc);

        /* init — could be declaration or expression */
        if (cc->tk == TK_SEMI) {
            next_token(cc);
            forn->init = 0;
        } else if (is_type_token(cc)) {
            forn->init = parse_stmt(cc);  /* handles the semicolon */
        } else {
            forn->init = parse_expr(cc);
            expect(cc, TK_SEMI);
        }

        /* condition */
        if (cc->tk == TK_SEMI) {
            forn->cond = 0;
        } else {
            forn->cond = parse_expr(cc);
        }
            expect(cc, TK_SEMI);

        /* increment */
        if (cc->tk == TK_RPAREN) {
            forn->inc = 0;
        } else {
            forn->inc = parse_expr(cc);
        }
        expect(cc, TK_RPAREN);

        forn->body = parse_stmt(cc);
        scope_pop(cc);
        return forn;
    }

    /* do-while */
    if (cc->tk == TK_DO) {
        Node *dow;
        next_token(cc);
        dow = node_new(cc, ND_DO_WHILE, line);
        dow->body = parse_stmt(cc);
        if (cc->tk != TK_WHILE) {
            error(cc, "expected 'while' after do body");
        }
        next_token(cc); /* skip 'while' */
        expect(cc, TK_LPAREN);
        dow->cond = parse_expr(cc);
        expect(cc, TK_RPAREN);
            expect(cc, TK_SEMI);
        return dow;
    }

    /* switch */
    if (cc->tk == TK_SWITCH) {
        Node *sw;
        next_token(cc);
        expect(cc, TK_LPAREN);
        sw = node_new(cc, ND_SWITCH, line);
        sw->cond = parse_expr(cc);
        expect(cc, TK_RPAREN);
        /* parse body — extract cases */
        sw->cases = (Node **)cc_alloc(cc, sizeof(Node *) * MAX_CASES);
        sw->num_cases = 0;
        sw->default_case = 0;
        
        Node *old_sw = current_sw;
        current_sw = sw;

        sw->body = parse_stmt(cc);

        current_sw = old_sw;
        return sw;
    }

    if (cc->tk == TK_CASE) {
        Node *cn;
        Node *cnode;
        Node *gto;
        long long val;
        next_token(cc);
        val = eval_const_expr(parse_assign(cc));
        expect(cc, TK_COLON);

        cn = node_new(cc, ND_LABEL, line);
        sprintf(cn->label_name, "__zc_%llx_%d", (unsigned long long)val, line);
        cn->lhs = parse_stmt(cc);

        if (current_sw && current_sw->num_cases < MAX_CASES) {
            cnode = node_new(cc, ND_CASE, line);
            cnode->case_val = val;
            gto = node_new(cc, ND_GOTO, line);
            strncpy(gto->label_name, cn->label_name, MAX_IDENT - 1);
            cnode->case_body = gto;
            current_sw->cases[current_sw->num_cases++] = cnode;
        }
        return cn;
    }

    if (cc->tk == TK_DEFAULT) {
        Node *dn;
        Node *dnode;
        Node *gto;
        next_token(cc);
        expect(cc, TK_COLON);

        dn = node_new(cc, ND_LABEL, line);
        sprintf(dn->label_name, "__zc_def_%d", line);
        dn->lhs = parse_stmt(cc);

        if (current_sw) {
            dnode = node_new(cc, ND_DEFAULT, line);
            gto = node_new(cc, ND_GOTO, line);
            strncpy(gto->label_name, dn->label_name, MAX_IDENT - 1);
            dnode->case_body = gto;
            current_sw->default_case = dnode;
        }
        return dn;
    }

    /* break */
    if (cc->tk == TK_STATIC_ASSERT) {
        next_token(cc);
        expect(cc, TK_LPAREN);
        parse_expr(cc);
        if (cc->tk == TK_COMMA) {
            next_token(cc);
            if (cc->tk == TK_STR) next_token(cc);
        }
        expect(cc, TK_RPAREN);
        if (cc->tk == TK_SEMI) next_token(cc);
        return node_new(cc, ND_NOP, line);
    }

    if (cc->tk == TK_BREAK) {
        Node *brk;
        next_token(cc);
        brk = node_new(cc, ND_BREAK, line);
            expect(cc, TK_SEMI);
        return brk;
    }

    /* continue */
    if (cc->tk == TK_CONTINUE) {
        Node *cont;
        next_token(cc);
        cont = node_new(cc, ND_CONTINUE, line);
            expect(cc, TK_SEMI);
        return cont;
    }

    /* goto */
    if (cc->tk == TK_GOTO) {
        Node *gto;
        next_token(cc);
        if (cc->tk == TK_STAR) {
            next_token(cc);
            gto = node_new(cc, ND_GOTO_COMPUTED, line);
            gto->lhs = parse_expr(cc);
            expect(cc, TK_SEMI);
            return gto;
        }
        gto = node_new(cc, ND_GOTO, line);
        strncpy(gto->label_name, cc->tk_text, MAX_IDENT - 1);
        next_token(cc);
            expect(cc, TK_SEMI);
        return gto;
    }

    /* label: check ident followed by colon */
    if (cc->tk == TK_IDENT) {
        int pk;
        pk = peek_token(cc);
        if (pk == TK_COLON) {
            Node *lbl;
            lbl = node_new(cc, ND_LABEL, line);
            strncpy(lbl->label_name, cc->tk_text, MAX_IDENT - 1);
            next_token(cc);  /* skip ident */
            next_token(cc);  /* skip : */
            lbl->lhs = parse_stmt(cc);
            return lbl;
        }
    }

    /* local variable declaration */
    if (is_type_token(cc)) {
        Type *base;
        int is_typedef = 0;
        if (cc->tk == TK_TYPEDEF) is_typedef = 1;
        base = parse_type(cc);
        int is_static_local = cc->current_is_static;
        int decl_requested_align = cc->current_requested_align;

        /* handle multiple declarators: int a, b, c; */
        {
            Node *block;
            int cap;
            int cnt;
            block = node_new(cc, ND_BLOCK, line);
            cap = 8;
            block->stmts = (Node **)cc_alloc(cc, sizeof(Node *) * cap);
            cnt = 0;

            for (;;) {
                Type *vtype;
                char vname[MAX_IDENT];
                Symbol *sym;

                vtype = parse_declarator(cc, base, vname);

                if (vname[0]) {
                    if (is_typedef) {
                        sym = scope_add(cc, vname, vtype);
                        sym->is_typedef = 1;
                    } else if (is_static_local) {
                        char mangled[MAX_IDENT];
                        snprintf(mangled, sizeof(mangled), "%.50s__%.50s__%d", cc->current_func, vname, cc->label_count++);
                        sym = scope_add_local(cc, vname, vtype);
                        sym->is_local = 0;
                        sym->is_global = 1;
                        sym->requested_align = decl_requested_align;
                        strncpy(sym->asm_name, mangled, MAX_IDENT - 1);

                        Node *gvar = node_new(cc, ND_GLOBAL_VAR, line);
                        strncpy(gvar->name, mangled, MAX_IDENT - 1);
                        gvar->type = vtype;
                        gvar->sym = sym;
                        gvar->is_static = 1;
                        gvar->is_extern = 0;

                        if (cc->tk == TK_ASSIGN) {
                            next_token(cc);
                            if (cc->tk == TK_LBRACE) {
                                int top_elems = 0;
                                Node *init_list = parse_initializer_list(cc, &top_elems);
                                gvar->initializer = init_list;
                                
                                if (gvar->type->kind == TY_ARRAY && gvar->type->array_len == 0) {
                                    gvar->type->array_len = top_elems;
                                    gvar->type->size = type_size(gvar->type->base) * (long long)top_elems;
                                    sym->type->array_len = top_elems;
                                    sym->type->size = gvar->type->size;
                                }
                            } else {
                                Node *init_node2 = parse_assign(cc);
                                gvar->initializer = init_node2;
                                                                /* Fix: if char[] initialized with string literal, update size */
                                if (init_node2 && init_node2->kind == ND_STR &&
                                    gvar->type->kind == TY_ARRAY && gvar->type->array_len == 0) {
                                    int slen2 = cc->strings[init_node2->str_id].len + 1;
                                    gvar->type->array_len = slen2;
                                    gvar->type->size = type_size(gvar->type->base) * (long long)slen2;
                                    sym->type->array_len = slen2;
                                    sym->type->size = gvar->type->size;
                                }
                            }
                        }

                        if (cc->num_globals < MAX_GLOBALS) cc->globals[cc->num_globals++] = gvar;
                    } else {
                        sym = scope_add_local(cc, vname, vtype);
                        if (decl_requested_align > sym->requested_align)
                            sym->requested_align = decl_requested_align;

                        /* initializer? */
                        if (cc->tk == TK_ASSIGN) {
                            Node *asgn;
                            Node *var;
                            next_token(cc);

                        /* check for array/struct initializer list */
                        if (cc->tk == TK_LBRACE) {
                            int top_elems = 0;
                            Node *init_list = parse_initializer_list(cc, &top_elems);
                            Type *elem_type = NULL;
                            Type *arr_type = vtype;
                            if (vtype->kind == TY_ARRAY) {
                                elem_type = vtype->base;
                                if (vtype->array_len == 0) {
                                    arr_type = type_array(cc, elem_type, top_elems);
                                    sym->type = arr_type;
                                    long long sz = type_size(arr_type);
                                    if (sz < 8) sz = 8;
                                    cc->local_offset = cc->local_offset + 8;
                                    cc->local_offset = cc->local_offset - sz;
                                    sym->stack_offset = cc->local_offset;
                                }
                            }
                            
                            if (vtype->kind == TY_ARRAY || vtype->kind == TY_STRUCT || vtype->kind == TY_UNION) {
                                Node *var_node = node_new(cc, ND_VAR, line);
                                strncpy(var_node->name, vname, MAX_IDENT - 1);
                                var_node->sym = sym;
                                var_node->type = arr_type;
                                validate_initializer_dimensions(cc, arr_type, init_list);
                                emit_local_initializer(cc, block, &cnt, &cap, var_node, arr_type, init_list, 0);
                            }
                        } else {
                            var = node_new(cc, ND_VAR, line);
                            strncpy(var->name, vname, MAX_IDENT - 1);
                            var->sym = sym;
                            Node *rhs_node = parse_assign(cc);
                            if (vtype && vtype->kind == TY_ARRAY && rhs_node && rhs_node->kind == ND_STR) {
                                char *s = cc->strings[rhs_node->str_id].data;
                                int slen = cc->strings[rhs_node->str_id].len;
                                if (vtype->array_len == 0) {
                                    vtype = type_array(cc, vtype->base ? vtype->base : cc->ty_char, slen + 1);
                                    sym->type = vtype;
                                    int sz = type_size(vtype);
                                    if (sz < 8) sz = 8;
                                    sz = (sz + 7) & ~7;
                                    cc->local_offset = cc->local_offset + 8 - sz;
                                    sym->stack_offset = cc->local_offset;
                                }
                                int copy_len = slen + 1;
                                if (vtype->array_len > 0 && copy_len > vtype->array_len)
                                    copy_len = vtype->array_len;
                                for (int k = 0; k < copy_len; k++) {
                                    Node *var_node = node_new(cc, ND_VAR, line);
                                    strncpy(var_node->name, vname, MAX_IDENT - 1);
                                    var_node->sym = sym;
                                    var_node->type = vtype;

                                    Node *cast_base = node_new(cc, ND_CAST, line);
                                    cast_base->lhs = var_node;
                                    cast_base->cast_type = type_ptr(cc, cc->ty_char);
                                    cast_base->type = type_ptr(cc, cc->ty_char);

                                    Node *add = node_new(cc, ND_ADD, line);
                                    add->lhs = cast_base;
                                    add->rhs = node_num(cc, k, line);
                                    add->type = type_ptr(cc, cc->ty_char);

                                    Node *deref = node_new(cc, ND_DEREF, line);
                                    deref->lhs = add;
                                    deref->type = cc->ty_char;

                                    Node *elem_asgn = node_new(cc, ND_ASSIGN, line);
                                    elem_asgn->lhs = deref;
                                    elem_asgn->rhs = node_num(cc, (unsigned char)s[k], line);
                                    elem_asgn->type = cc->ty_char;

                                    if (cnt >= cap) {
                                        Node **new_stmts = (Node **)cc_alloc(cc, sizeof(Node *) * cap * 2);
                                        for (int j = 0; j < cnt; j++) new_stmts[j] = block->stmts[j];
                                        block->stmts = new_stmts;
                                        cap = cap * 2;
                                    }
                                    block->stmts[cnt++] = elem_asgn;
                                }
                            } else {
                                if (vtype && vtype->kind == TY_VOID && rhs_node && rhs_node->type) {
                                    vtype = rhs_node->type;
                                    sym->type = vtype;
                                }
                                var->type = vtype;
                                asgn = node_new(cc, ND_ASSIGN, line);
                                asgn->lhs = var;
                                asgn->rhs = ensure_type(cc, rhs_node, vtype);
                                asgn->type = vtype;
                                if (cnt >= cap) {
                                    Node **new_stmts = (Node **)cc_alloc(cc, sizeof(Node *) * cap * 2);
                                    for (int j = 0; j < cnt; j++) new_stmts[j] = block->stmts[j];
                                    block->stmts = new_stmts;
                                    cap = cap * 2;
                                }
                                block->stmts[cnt++] = asgn;
                            }
                        }
                        } else {
                            if (vtype && vtype->kind == TY_ARRAY && vtype->array_len == 0) {
                                int vla_sz = 1024;
                                cc->local_offset = cc->local_offset + 8 - vla_sz;
                                sym->stack_offset = cc->local_offset;
                            }
                        }
                    }
                }

                if (cc->tk == TK_COMMA) {
                    next_token(cc);
                } else {
                    break;
                }
            }

            block->num_stmts = cnt;
            expect(cc, TK_SEMI);

            if (cnt == 0) {
                return node_new(cc, ND_NOP, line);
            }
            if (cnt == 1) {
                return block->stmts[0];
            }
            return block;
        }
    }

    /* empty statement */
    if (cc->tk == TK_SEMI) {
        next_token(cc);
        return node_new(cc, ND_NOP, line);
    }

    /* expression statement */
    {
        Node *expr;
        expr = parse_expr(cc);
            expect(cc, TK_SEMI);
        return expr;
    }
}

Node *parse_stmt(Compiler *cc) {
    Node *n;
    cc->telemetry_depth++;
    telemetry_emit_node(AST_ENTER_NODE, "stmt", cc->telemetry_depth);
    n = parse_stmt_internal(cc);
    telemetry_emit_node(AST_EXIT_NODE, "stmt", cc->telemetry_depth);
    cc->telemetry_depth--;
    return n;
}

/* ================================================================ */
/* TOP-LEVEL PARSING                                                 */
/* ================================================================ */

static Node *parse_func_def(Compiler *cc, Type *ret_type, char *name, int is_static, int is_weak) {
    Node *func;
    int line;
    int is_variadic = 0;
    Type *temp_param_types[MAX_PARAMS];
    char temp_param_names_buf[MAX_PARAMS][MAX_IDENT];
    Symbol *temp_param_syms[MAX_PARAMS];

    line = cc->tk_line;
    func = node_new(cc, ND_FUNC_DEF, line);
    strncpy(func->func_def_name, name, MAX_IDENT - 1);
    func->is_static = is_static;
    func->is_weak = is_weak;

    /* parse parameters */
    expect(cc, TK_LPAREN);
    scope_push(cc);
    cc->local_offset = g_zsan_mode ? -16 : 0;
    if (ret_type && (ret_type->kind == TY_STRUCT || ret_type->kind == TY_UNION)) {
        abi_class_t eb[2];
        classify_aggregate(ret_type, eb);
        if (eb[0] == CLASS_MEMORY) {
            cc->local_offset -= 8;
        }
    }

    func->num_params = 0;
    if (cc->tk != TK_RPAREN) {
        if (cc->tk == TK_VOID) {
            int pk;
            pk = peek_token(cc);
            if (pk == TK_RPAREN) {
                next_token(cc);
            } else {
                goto parse_fparams;
            }
        } else {
            parse_fparams:
            while (cc->tk != TK_RPAREN) {
                Type *ptype;
                char pname[MAX_IDENT];
                Symbol *psym;

                if (cc->tk == TK_ELLIPSIS) {
                    is_variadic = 1;
                    next_token(cc);
                    break;
                }
                if (cc->tk == TK_EOF) break;

                ptype = parse_type(cc);
                ptype = parse_declarator(cc, ptype, pname);

                if (ptype->kind == TY_ARRAY) ptype = type_ptr(cc, ptype->base);

                if (func->num_params < MAX_PARAMS) {
                    temp_param_types[func->num_params] = ptype;
                    strncpy(temp_param_names_buf[func->num_params], pname, MAX_IDENT - 1);
                    psym = scope_add_local(cc, pname, ptype);
                    if (psym) psym->is_param = 1;
                    temp_param_syms[func->num_params] = psym;
                    func->num_params++;
                }

                if (cc->tk == TK_COMMA) {
                    next_token(cc);
                } else if (cc->tk == TK_RPAREN) {
                    break;
                } else {
                    /* Unexpected token (e.g. ->) after parameter — skip to ) to avoid cascade */
                    if (cc->tk == TK_ARROW) {
                        error(cc, "unexpected '->' in parameter list (missing ',' or ')'?)");
                    } else {
                        error(cc, "expected ',' or ')' after parameter");
                    }
                    while (cc->tk != TK_RPAREN && cc->tk != TK_EOF) next_token(cc);
                    break;
                }
            }
        }
    }
    expect(cc, TK_RPAREN);

    if (cc->tk == TK_RPAREN) {
        next_token(cc);
    }

    if (cc->tk == TK_LPAREN) {
        next_token(cc);
        int pdepth = 1;
        while (pdepth > 0 && cc->tk != TK_EOF) {
            if (cc->tk == TK_LPAREN) pdepth++;
            else if (cc->tk == TK_RPAREN) pdepth--;
            next_token(cc);
        }
    }

    /* Populate func->func_params from the inline capture arrays so
     * codegen_func (part4.c) can safely do func->func_params->types[i].
     * cc_alloc uses the arena so this is lifetime-safe. */
    {
        struct FuncParams *fp = (struct FuncParams *)cc_alloc(cc, sizeof(struct FuncParams));
        int k;
        for (k = 0; k < func->num_params && k < MAX_PARAMS; k++) {
            fp->types[k] = temp_param_types[k];
            fp->syms[k] = temp_param_syms[k];
            strncpy(fp->names[k], temp_param_names_buf[k], MAX_IDENT - 1);
            fp->names[k][MAX_IDENT - 1] = '\0';
        }
        func->func_params = fp;
    }

    /* CG-IR-VARARGS: Reserve the first 48 bytes exclusively for reg_save_area */
    if (is_variadic && cc->local_offset > -48) {
        cc->local_offset = -48;
    }

    /* register function in global scope (forward decl and definition) */
    {
        Type *ftype;
        Symbol *fsym;
        ftype = type_func(cc, ret_type);
        ftype->num_params = func->num_params;
        ftype->is_variadic = is_variadic;
        if (func->num_params > 0) {
            ftype->params = (Type **)cc_alloc(cc, sizeof(Type *) * func->num_params);
            for (int k = 0; k < func->num_params; k++) {
                ftype->params[k] = temp_param_types[k];
            }
        }
        func->func_type = ftype;

        /* add to parent scope (global) */
        {
            Scope *cur;
            cur = cc->current_scope;
            cc->current_scope = cur->parent;
            fsym = scope_find(cc, name);
            if (!fsym) {
                fsym = scope_add(cc, name, ftype);
                fsym->is_global = 1;
            }
            cc->current_scope = cur;
        }
    }

    /* forward declaration: );  — do not parse body, do not add to codegen list */
    while (cc->tk == TK_ASM || (cc->tk == TK_IDENT && (
           strcmp(cc->tk_text, "__asm__") == 0 ||
           strcmp(cc->tk_text, "asm") == 0 ||
           strcmp(cc->tk_text, "__asm") == 0 ||
           strcmp(cc->tk_text, "__attribute__") == 0 ||
           strcmp(cc->tk_text, "__attribute") == 0))) {
        next_token(cc);
        if (cc->tk == TK_LPAREN) {
            int pdepth = 1;
            next_token(cc);
            while (pdepth > 0 && cc->tk != TK_EOF) {
                if (cc->tk == TK_LPAREN) pdepth++;
                else if (cc->tk == TK_RPAREN) pdepth--;
                next_token(cc);
            }
        }
    }
    if (cc->tk == TK_SEMI) {
        if (cc->pending_weak) { func->is_weak = 1; cc->pending_weak = 0; }
        next_token(cc);
        func->body = 0;
        scope_pop(cc);
        return func;
    }

    /* definition: ) { ... } */
    if (cc->pending_weak) { func->is_weak = 1; cc->pending_weak = 0; }
    char prev_func[MAX_IDENT];
    strncpy(prev_func, cc->current_func, MAX_IDENT - 1);
    prev_func[MAX_IDENT - 1] = '\0';
    strncpy(cc->current_func, name, MAX_IDENT - 1);
    cc->current_func[MAX_IDENT - 1] = '\0';

    func->body = parse_stmt(cc);

    strncpy(cc->current_func, prev_func, MAX_IDENT - 1);
    cc->current_func[MAX_IDENT - 1] = '\0';
    func->stack_size = -cc->local_offset;
    scope_pop(cc);

    if (func->body) {
        if (cc->num_globals < MAX_GLOBALS) {
            cc->globals[cc->num_globals++] = func;
        }
    }

    return func;
}

#ifndef MAP_SHARED
#define MAP_SHARED 1
#endif
#ifndef _WIN32
extern void *mmap(void *addr, size_t length, int prot, int flags, int fd, size_t offset);
extern int shm_open(const char *name, int oflag, int mode);
#ifdef __ZCC__
extern int close(int fd);
#else
#include <unistd.h>
#endif
#endif

/* ================================================================ */
/* Flat Wire → ND_INIT_LIST Converter (Zero Deserialization)        */
/* ================================================================ */


static Node* parse_value_from_wire(Compiler *cc, const uint8_t *ptr) {
    const struct WireInitNode *w = (const struct WireInitNode *)ptr;
    const uint8_t *payload = ptr + sizeof(struct WireInitNode);

    Node *n = NULL;
    switch (w->u.value.vkind) {
        case 0: { /* i64 */
            long long val = *(long long*)payload;
            n = node_num(cc, val, cc->line);
            break;
        }
        case 1: { /* f64 */
            double val = *(double*)payload;
            n = node_flit(cc, val, cc->line);
            break;
        }
        case 2: { /* string literal */
            n = node_new(cc, ND_STR, cc->line);
            int sid = cc->num_strings;
            if (sid < MAX_STRINGS) {
                StringEntry *se = &cc->strings[sid];
                se->data = cc_memdup(cc, (char*)payload, w->u.value.len);
                se->len = w->u.value.len;
                se->label_id = cc->label_count++;
                cc->num_strings++;
            }
            n->str_id = sid;
            n->type = type_ptr(cc, cc->ty_char);
            break;
        }
        case 3: { /* identifier */
            n = node_new(cc, ND_VAR, cc->line);
            strncpy(n->name, (const char*)payload, MAX_IDENT-1);
            Symbol *sym = scope_find(cc, n->name);
            if (sym) {
                n->sym = sym;
                n->type = sym->type;
            } else {
                n->type = cc->ty_int;
            }
            break;
        }
    }
    return n;
}

Node* zcc_build_from_wire(Compiler *cc, const uint8_t *data, size_t len) {
    if (!data || len < sizeof(WireInitNode)) return NULL;

    const WireInitNode *w = (const WireInitNode*)data;
    if (w->magic != WIRE_INIT_MAGIC) return NULL;

    Node *node = NULL;

    switch (w->kind) {
        case WIRE_LIST: {
            node = node_new(cc, ND_INIT_LIST, cc->line);
            node->num_args = 0;
            node->args = NULL;

            const uint8_t *child_ptr = data + sizeof(WireInitNode);
            for (uint32_t i = 0; i < w->u.list.child_count; i++) {
                Node *child = zcc_build_from_wire(cc, child_ptr, len - (child_ptr - data));
                if (child) {
                    if (node->num_args == 0) {
                        node->args = (Node**)cc_alloc(cc, 16 * sizeof(Node*));
                    }
                    node->args[node->num_args++] = child;
                }
                child_ptr += ((const WireInitNode*)child_ptr)->payload_size;
            }
            break;
        }

        case WIRE_VALUE:
            node = parse_value_from_wire(cc, data);
            break;

        case WIRE_DESIGNATED_FIELD:
        case WIRE_DESIGNATED_INDEX: {
            error(cc, "Designated initializers not yet supported in AST");
            break;
        }
    }

    return node;
}

ShmRingBuffer* zcc_shm_ring_open(void) {
#ifdef _WIN32
    return NULL;
#else
    int fd = shm_open("zcc_ast_ring", 2 /* O_RDWR */, 0);
    if (fd < 0) return NULL;
    ShmRingBuffer* ring = (ShmRingBuffer*)mmap(NULL, sizeof(ShmRingBuffer),
                                               1 | 2 /* PROT_READ | PROT_WRITE */, MAP_SHARED, fd, 0);
    close(fd);
    return ring;
#endif
}

Node* zcc_shm_ring_read(Compiler *cc, ShmRingBuffer* ring) {
    if (!ring) return NULL;

    uint64_t head = ring->head;
    uint64_t tail = ring->tail;

    if (head == tail) return NULL;   // empty

    size_t slot_size = SHM_RING_SIZE / MAX_SLOTS;
    size_t offset = (tail % MAX_SLOTS) * slot_size;
    const uint8_t* archived = ring->data + offset;

    Node* ast = zcc_build_from_wire(cc, archived, slot_size);

    ring->tail = (tail + 1) % MAX_SLOTS;
    return ast;
}


/* ================================================================ */
/* Cross-platform ZCC-RUST SHM entry — isolated to avoid ZCC stack  */
/* offset divergence from nested declarations.                      */
/* ================================================================ */

Node *zcc_rust_shm_entry(Compiler *cc) {
    ShmRingBuffer *ring;
    int spins;
    Node *init_tree;
    Node *global;

    ring = zcc_shm_ring_open();
    if (!ring) {
        error(cc, "[ZCC-RUST] Failed to open SHM ring buffer");
        return NULL;
    }

    spins = 0;
    while (spins < 2000000) {
        init_tree = zcc_shm_ring_read(cc, ring);
        if (init_tree) {
            printf("[ZCC-RUST] Adopted zero-copy ND_INIT_LIST tree from Rust SHM\n");
            global = node_new(cc, ND_GLOBAL_VAR, 0);
            strncpy(global->name, "rust_shm_tesseract", MAX_IDENT-1);
            global->initializer = init_tree;
            global->type = type_ptr(cc, cc->ty_int);
            return global;
        }
        spins++;
    }
    error(cc, "[ZCC-RUST] SHM timeout waiting for Rust frontend data");
    return NULL;
}

typedef struct {
    int pos;
    int line;
    int col;
    int tk;
    long long tk_val;
    double tk_fval;
    unsigned char tk_ld_bytes[16];
    char tk_text[MAX_IDENT];
    char tk_str[MAX_STR];
    int tk_str_len;
    int tk_line;
    int tk_col;
    int has_peek;
    int peek_tk;
    long long peek_val;
    double peek_fval;
    unsigned char peek_ld_bytes[16];
    char peek_text[MAX_IDENT];
    char peek_str[MAX_STR];
    int peek_str_len;
    int peek_line;
    int peek_col;
} TokenState;

static void save_token_state(Compiler *cc, TokenState *ts) {
    ts->pos = cc->pos;
    ts->line = cc->line;
    ts->col = cc->col;
    ts->tk = cc->tk;
    ts->tk_val = cc->tk_val;
    ts->tk_fval = cc->tk_fval;
    memcpy(ts->tk_ld_bytes, cc->tk_ld_bytes, 16);
    memcpy(ts->tk_text, cc->tk_text, MAX_IDENT);
    memcpy(ts->tk_str, cc->tk_str, MAX_STR);
    ts->tk_str_len = cc->tk_str_len;
    ts->tk_line = cc->tk_line;
    ts->tk_col = cc->tk_col;
    ts->has_peek = cc->has_peek;
    ts->peek_tk = cc->peek_tk;
    ts->peek_val = cc->peek_val;
    ts->peek_fval = cc->peek_fval;
    memcpy(ts->peek_ld_bytes, cc->peek_ld_bytes, 16);
    memcpy(ts->peek_text, cc->peek_text, MAX_IDENT);
    memcpy(ts->peek_str, cc->peek_str, MAX_STR);
    ts->peek_str_len = cc->peek_str_len;
    ts->peek_line = cc->peek_line;
    ts->peek_col = cc->peek_col;
}

static void restore_token_state(Compiler *cc, TokenState *ts) {
    cc->pos = ts->pos;
    cc->line = ts->line;
    cc->col = ts->col;
    cc->tk = ts->tk;
    cc->tk_val = ts->tk_val;
    cc->tk_fval = ts->tk_fval;
    memcpy(cc->tk_ld_bytes, ts->tk_ld_bytes, 16);
    memcpy(cc->tk_text, ts->tk_text, MAX_IDENT);
    memcpy(cc->tk_str, ts->tk_str, MAX_STR);
    cc->tk_str_len = ts->tk_str_len;
    cc->tk_line = ts->tk_line;
    cc->tk_col = ts->tk_col;
    cc->has_peek = ts->has_peek;
    cc->peek_tk = ts->peek_tk;
    cc->peek_val = ts->peek_val;
    cc->peek_fval = ts->peek_fval;
    memcpy(cc->peek_ld_bytes, ts->peek_ld_bytes, 16);
    memcpy(cc->peek_text, ts->peek_text, MAX_IDENT);
    memcpy(cc->peek_str, ts->peek_str, MAX_STR);
    cc->peek_str_len = ts->peek_str_len;
    cc->peek_line = ts->peek_line;
    cc->peek_col = ts->peek_col;
}

Node *parse_program(Compiler *cc) {
    Node *head;
    Node *tail;
    int top_count;
    int prev_pos;

    /* SHM hot path: delegate to isolated entry function */
    if (getenv("ZCC_RUST_SHM")) {
        printf("[ZCC-RUST] SHM hot path activated\n");
        return zcc_rust_shm_entry(cc);
    }

    head = 0;
    tail = 0;
    top_count = 0;

    while (cc->tk != TK_EOF) {
        Type *base;
        char name[MAX_IDENT];
        Type *dtype;
        int is_typedef_kw;
        int is_static;
        int is_extern;
        int line;

        skip_c23_attributes(cc);

        if (top_count >= 50000) {
            error(cc, "too many top-level declarations (possible parser loop)");
            break;
        }
        if (top_count > 0 && cc->pos == prev_pos) {
            next_token(cc);
        }
        top_count++;
        prev_pos = cc->pos;
        line = cc->tk_line;

        if (cc->tk == TK_STATIC_ASSERT) {
            extern void zcc_handle_static_assert(Node *condition, const char *message, int loc);
            next_token(cc);
            expect(cc, TK_LPAREN);
            Node *cond = parse_assign(cc);
            expect(cc, TK_COMMA);
            char *msg = 0;
            if (cc->tk == TK_STR) {
                msg = cc_strdup(cc, cc->tk_str);
                next_token(cc);
            } else {
                error(cc, "expected string literal for static assertion message");
            }
            expect(cc, TK_RPAREN);
            expect(cc, TK_SEMI);
            zcc_handle_static_assert(cond, msg, line);
            continue;
        }

        if (cc->tk == TK_IDENT && peek_token(cc) == TK_COLON_COLON) {
            next_token(cc); /* consume class name */
            next_token(cc); /* consume :: */
            if (cc->tk == TK_TILDE) {
                next_token(cc); /* consume ~ */
            }
            expect(cc, TK_IDENT); /* consume method name */
            expect(cc, TK_LPAREN);
            int depth = 1;
            while (depth > 0 && cc->tk != TK_EOF) {
                if (cc->tk == TK_LPAREN) depth++;
                else if (cc->tk == TK_RPAREN) depth--;
                next_token(cc);
            }
            if (cc->tk == TK_LBRACE) {
                int bdepth = 1;
                next_token(cc);
                while (bdepth > 0 && cc->tk != TK_EOF) {
                    if (cc->tk == TK_LBRACE) bdepth++;
                    else if (cc->tk == TK_RBRACE) bdepth--;
                    next_token(cc);
                }
            } else if (cc->tk == TK_SEMI) {
                next_token(cc);
            }
            continue;
        }

        if (cc->tk == TK_SEMI) {
            next_token(cc);
            continue;
        }

        if (cc->tk == TK_USING) {
            while (cc->tk != TK_SEMI && cc->tk != TK_EOF) {
                next_token(cc);
            }
            if (cc->tk == TK_SEMI) {
                next_token(cc);
            }
            continue;
        }

        if (cc->tk == TK_NAMESPACE) {
            next_token(cc); /* consume namespace */
            resolve_cpp_identifiers(cc);
            if (cc->tk == TK_IDENT) {
                if (g_current_namespace[0]) {
                    strncat(g_current_namespace, "_", sizeof(g_current_namespace) - strlen(g_current_namespace) - 1);
                    strncat(g_current_namespace, cc->tk_text, sizeof(g_current_namespace) - strlen(g_current_namespace) - 1);
                } else {
                    strncpy(g_current_namespace, cc->tk_text, sizeof(g_current_namespace) - 1);
                }
                next_token(cc); /* consume namespace identifier */
            }
            expect(cc, TK_LBRACE); /* consume { */
            continue;
        }

        if (cc->tk == TK_RBRACE) {
            next_token(cc); /* consume } from namespaces */
            char *last_under = strrchr(g_current_namespace, '_');
            if (last_under) {
                *last_under = '\0';
            } else {
                g_current_namespace[0] = '\0';
            }
            continue;
        }

        if (cc->tk == TK_OPERATOR) {
            next_token(cc); /* consume operator */
            while (cc->tk != TK_LPAREN && cc->tk != TK_EOF) {
                next_token(cc);
            }
            expect(cc, TK_LPAREN);
            int depth = 1;
            while (depth > 0 && cc->tk != TK_EOF) {
                if (cc->tk == TK_LPAREN) depth++;
                else if (cc->tk == TK_RPAREN) depth--;
                next_token(cc);
            }
            if (cc->tk == TK_LBRACE) {
                int bdepth = 1;
                next_token(cc);
                while (bdepth > 0 && cc->tk != TK_EOF) {
                    if (cc->tk == TK_LBRACE) bdepth++;
                    else if (cc->tk == TK_RBRACE) bdepth--;
                    next_token(cc);
                }
            } else if (cc->tk == TK_SEMI) {
                next_token(cc);
            }
            continue;
        }

        is_typedef_kw = 0;
        is_static = 0;
        is_extern = 0;
        int is_weak = cc->pending_weak;
        cc->pending_weak = 0;

        if (cc->tk == TK_STATIC_ASSERT) {
            next_token(cc);
            expect(cc, TK_LPAREN);
            parse_expr(cc);
            if (cc->tk == TK_COMMA) {
                next_token(cc);
                if (cc->tk == TK_STR) next_token(cc);
            }
            expect(cc, TK_RPAREN);
            if (cc->tk == TK_SEMI) next_token(cc);
            cc->pending_weak = 0;
            continue;
        }

        /* check storage class */
        if (cc->tk == TK_TYPEDEF) { is_typedef_kw = 1; }
        if (cc->tk == TK_STATIC) { is_static = 1; }
        if (cc->tk == TK_EXTERN) { is_extern = 1; }

        base = parse_type(cc);

        if (cc->tk == TK_IDENT && peek_token(cc) == TK_COLON_COLON) {
            next_token(cc); /* consume class name */
            next_token(cc); /* consume :: */
            if (cc->tk == TK_TILDE) {
                next_token(cc); /* consume ~ */
            }
            expect(cc, TK_IDENT); /* consume method name */
            expect(cc, TK_LPAREN);
            int depth = 1;
            while (depth > 0 && cc->tk != TK_EOF) {
                if (cc->tk == TK_LPAREN) depth++;
                else if (cc->tk == TK_RPAREN) depth--;
                next_token(cc);
            }
            if (cc->tk == TK_LBRACE) {
                int bdepth = 1;
                next_token(cc);
                while (bdepth > 0 && cc->tk != TK_EOF) {
                    if (cc->tk == TK_LBRACE) bdepth++;
                    else if (cc->tk == TK_RBRACE) bdepth--;
                    next_token(cc);
                }
            } else if (cc->tk == TK_SEMI) {
                next_token(cc);
            }
            continue;
        }

        if (cc->tk == TK_OPERATOR) {
            next_token(cc); /* consume operator */
            while (cc->tk != TK_LPAREN && cc->tk != TK_EOF) {
                next_token(cc);
            }
            expect(cc, TK_LPAREN);
            int depth = 1;
            while (depth > 0 && cc->tk != TK_EOF) {
                if (cc->tk == TK_LPAREN) depth++;
                else if (cc->tk == TK_RPAREN) depth--;
                next_token(cc);
            }
            if (cc->tk == TK_LBRACE) {
                int bdepth = 1;
                next_token(cc);
                while (bdepth > 0 && cc->tk != TK_EOF) {
                    if (cc->tk == TK_LBRACE) bdepth++;
                    else if (cc->tk == TK_RBRACE) bdepth--;
                    next_token(cc);
                }
            } else if (cc->tk == TK_SEMI) {
                next_token(cc);
            }
            continue;
        }

        /* bare struct/enum definition with no declarator */
        if (cc->tk == TK_SEMI) {
            next_token(cc);
            continue;
        }

        /* After base type, parse name and pointers only (not full declarator)
           so we can detect function defs before params are consumed */
        {
            Type *ptr_type;
            ptr_type = base;

            /* parse pointer stars */
            while (cc->tk == TK_STAR) {
                next_token(cc);
                while (cc->tk == TK_CONST || cc->tk == TK_VOLATILE) next_token(cc);
                ptr_type = type_ptr(cc, ptr_type);
            }

            /* get name — also handle grouped declarator (*name)(params) for function pointers */
            name[0] = 0;
            if (cc->tk == TK_LPAREN) {
                int gpk;
                gpk = peek_token(cc);
                if (gpk == TK_STAR) {
                    /* function pointer: typedef int (*name)(params); or int (*fp)(int); */
                    int gptr;
                    int arr_lens[8];
                    int arr_num;
                    next_token(cc); /* consume ( */
                    gptr = 0;
                    arr_num = 0;
                    while (cc->tk == TK_STAR) {
                        next_token(cc);
                        while (cc->tk == TK_CONST || cc->tk == TK_VOLATILE) next_token(cc);
                        gptr++;
                    }
                    if (cc->tk == TK_IDENT) {
                        if (g_current_namespace[0]) {
                            char prefixed_name[MAX_IDENT * 2];
                            sprintf(prefixed_name, "%.120s_%.120s", g_current_namespace, cc->tk_text);
                            strncpy(name, prefixed_name, MAX_IDENT - 1);
                            name[MAX_IDENT - 1] = 0;
                        } else {
                            strncpy(name, cc->tk_text, MAX_IDENT - 1);
                        }
                        next_token(cc);
                    }
                    int is_inner_func = 0;
                    TokenState ts_before_params;
                    if (cc->tk == TK_LPAREN) {
                        is_inner_func = 1;
                        save_token_state(cc, &ts_before_params);
                        next_token(cc);
                        int pcnt = 1;
                        while (pcnt > 0 && cc->tk != TK_EOF) {
                            if (cc->tk == TK_LPAREN) pcnt++;
                            else if (cc->tk == TK_RPAREN) pcnt--;
                            next_token(cc);
                        }
                    }
                    while (cc->tk == TK_LBRACKET) {
                        int alen = 0;
                        next_token(cc);
                        if (cc->tk != TK_RBRACKET) alen = (int)parse_const_expr(cc);
                        expect(cc, TK_RBRACKET);
                        if (arr_num < 8) arr_lens[arr_num++] = alen;
                    }
                    expect(cc, TK_RPAREN);
                    /* parse trailing (params) */
                    if (cc->tk == TK_LPAREN) {
                        Type *ftype;
                        next_token(cc);
                        ftype = type_func(cc, ptr_type);
                        ftype->params = (Type **)cc_alloc(cc, sizeof(Type *) * MAX_PARAMS);
                        ftype->num_params = 0;
                        ftype->is_variadic = 0;
                        if (cc->tk != TK_RPAREN) {
                            if (cc->tk == TK_VOID) {
                                int vpk2;
                                vpk2 = peek_token(cc);
                                if (vpk2 == TK_RPAREN) {
                                    next_token(cc);
                                } else {
                                    goto parse_gd_params;
                                }
                            } else {
                                parse_gd_params:
                                while (cc->tk != TK_RPAREN) {
                                    Type *ptype;
                                    char pname[128];
                                    if (cc->tk == TK_ELLIPSIS) {
                                        ftype->is_variadic = 1;
                                        next_token(cc);
                                        break;
                                    }
                                    if (cc->tk == TK_EOF) break;
                                    ptype = parse_type(cc);
                                    ptype = parse_declarator(cc, ptype, pname);
                                    if (ftype->num_params < MAX_PARAMS) {
                                        ftype->params[ftype->num_params] = ptype;
                                        ftype->num_params++;
                                    }
                                    if (cc->tk == TK_COMMA) {
                                        next_token(cc);
                                    } else {
                                        break;
                                    }
                                }
                            }
                        }
                        expect(cc, TK_RPAREN);
                        dtype = ftype;
                    } else {
                        dtype = ptr_type;
                    }
                    while (gptr > 0) {
                        dtype = type_ptr(cc, dtype);
                        gptr--;
                    }
                    while (arr_num > 0) {
                        arr_num--;
                        dtype = type_array(cc, dtype, arr_lens[arr_num]);
                    }
                    if (is_inner_func && (cc->tk == TK_LBRACE || cc->tk == TK_SEMI)) {
                        restore_token_state(cc, &ts_before_params);
                        if (cc->pending_weak) { is_weak = 1; cc->pending_weak = 0; }
                        Node *func = parse_func_def(cc, dtype, name, is_static, is_weak);
                        if (func->body) {
                            func->next = 0;
                            if (!head) { head = func; tail = func; }
                            else { tail->next = func; tail = func; }
                        }
                        continue;
                    }
                    if (is_inner_func) {
                        dtype = type_func(cc, dtype);
                    }
                    /* fall through to typedef / global var handling */
                    goto after_name;
                } else if (gpk == TK_IDENT) {
                    /* parenthesized name: type (name)(params) or type (name[N]) */
                    int arr_lens[8];
                    int arr_num = 0;
                    next_token(cc); /* consume ( */
                    if (cc->tk == TK_IDENT) {
                        strncpy(name, cc->tk_text, MAX_IDENT - 1);
                        next_token(cc);
                    }
                    while (cc->tk == TK_LBRACKET) {
                        int alen = 0;
                        next_token(cc);
                        if (cc->tk != TK_RBRACKET) alen = (int)parse_const_expr(cc);
                        expect(cc, TK_RBRACKET);
                        if (arr_num < 8) arr_lens[arr_num++] = alen;
                    }
                    expect(cc, TK_RPAREN);
                    dtype = ptr_type;
                    while (arr_num > 0) {
                        arr_num--;
                        dtype = type_array(cc, dtype, arr_lens[arr_num]);
                    }
                    goto after_name;
                }
            }

            if (cc->tk == TK_IDENT) {
                if (g_current_namespace[0]) {
                    char prefixed_name[MAX_IDENT * 2];
                    sprintf(prefixed_name, "%.120s_%.120s", g_current_namespace, cc->tk_text);
                    strncpy(name, prefixed_name, MAX_IDENT - 1);
                    name[MAX_IDENT - 1] = 0;
                } else {
                    strncpy(name, cc->tk_text, MAX_IDENT - 1);
                }
                next_token(cc);
            }
            dtype = ptr_type;

            after_name:
            /* handle bare struct/enum definitions (no name) */
            if (!name[0]) {
                if (cc->tk == TK_SEMI) {
                    next_token(cc);
                    continue;
                }
                /* unnamed — error or typedef was handled above */
                if (cc->tk != TK_LPAREN) {
                    error(cc, "expected name in declaration");
                    next_token(cc);
                    continue;
                }
            }

            /* function definition or forward declaration: name followed by ( */
            if (cc->tk == TK_LPAREN) {
                if (!is_typedef_kw) {
                    Node *func;
                    if (cc->pending_weak) { is_weak = 1; cc->pending_weak = 0; }
                    func = parse_func_def(cc, ptr_type, name, is_static, is_weak);
                    /* only link into list if definition (has body); forward decl has body == 0 */
                    if (func->body) {
                        func->next = 0;
                        if (!head) { head = func; tail = func; }
                        else { tail->next = func; tail = func; }
                    }
                    continue;
                } else {
                    /* it's a typedef to a function type: typedef int func_t(int, int); */
                    int depth;
                    dtype = type_func(cc, ptr_type);
                    next_token(cc); /* consume ( */
                    depth = 1;
                    while (depth > 0 && cc->tk != TK_EOF) {
                        if (cc->tk == TK_LPAREN) depth++;
                        else if (cc->tk == TK_RPAREN) depth--;
                        next_token(cc);
                    }
                    /* falls through to array dimensional parsing or typedef registration */
                }
            }

            /* array dimensions after name */
            if (cc->tk == TK_LBRACKET) {
                int arr_lens[16];
                int arr_num = 0;
                while (cc->tk == TK_LBRACKET) {
                    int alen = 0;
                    next_token(cc);
                    if (cc->tk != TK_RBRACKET) alen = (int)parse_const_expr(cc);
                    expect(cc, TK_RBRACKET);
                    if (arr_num < 16) arr_lens[arr_num++] = alen;
                }
                while (arr_num > 0) {
                    arr_num--;
                    dtype = type_array(cc, dtype, arr_lens[arr_num]);
                }
            }
        }

        /* typedef */
        if (is_typedef_kw) {
            Symbol *sym;
            cc->pending_weak = 0;
            sym = scope_add(cc, name, dtype);
            sym->is_typedef = 1;
            /* handle multiple typedef names */
            while (cc->tk == TK_COMMA) {
                char name2[MAX_IDENT];
                next_token(cc);
                dtype = parse_declarator(cc, base, name2);
                sym = scope_add(cc, name2, dtype);
                sym->is_typedef = 1;
            }
            expect(cc, TK_SEMI);
            continue;
        }

        /* global variable */
        {
            Node *gvar;
            int decl_requested_align = cc->current_requested_align;
            if (cc->pending_weak) { is_weak = 1; cc->pending_weak = 0; }
            gvar = node_new(cc, ND_GLOBAL_VAR, line);
            strncpy(gvar->name, name, MAX_IDENT - 1);
            gvar->type = dtype;
            gvar->is_static = is_static;
            gvar->is_extern = is_extern;
            gvar->is_weak = is_weak;
            gvar->is_tls = cc->current_is_tls;

            /* register in scope */
            {
                Symbol *sym;
                sym = scope_add(cc, name, dtype);
                sym->is_global = 1;
                sym->requested_align = decl_requested_align;
                gvar->sym = sym;
            }

            /* initializer */
            if (cc->tk == TK_ASSIGN) {
                next_token(cc);
                if (cc->tk == TK_LBRACE) {
                    int top_elems = 0;
                    Node *init_list = parse_initializer_list(cc, &top_elems);
                    gvar->initializer = init_list;
                    
                    /* adjust array size if omitted */
                    if (gvar->type->kind == TY_ARRAY && gvar->type->array_len == 0) {
                        gvar->type->array_len = top_elems;
                        gvar->type->size = type_size(gvar->type->base) * (long long)top_elems;
                        if (gvar->sym) {
                            gvar->sym->type->array_len = top_elems;
                            gvar->sym->type->size = gvar->type->size;
                        }
                    }
                } else {
                    Node *init_node = parse_assign(cc);
                    gvar->initializer = init_node;
                    /* Fix: if char[] initialized with string literal, update size */
                    if (init_node && init_node->kind == ND_STR &&
                        gvar->type->kind == TY_ARRAY && gvar->type->array_len == 0) {
                        int slen = cc->strings[init_node->str_id].len + 1; /* +1 for null */
                        gvar->type->array_len = slen;
                        gvar->type->size = type_size(gvar->type->base) * (long long)slen;
                    }
                }
            }

            /* store for codegen */
            if (cc->num_globals < MAX_GLOBALS) {
                cc->globals[cc->num_globals] = gvar;
                cc->num_globals++;
            }

            /* handle multiple declarators: int a, b; */
            while (cc->tk == TK_COMMA) {
                Node *gvar2;
                char name2[MAX_IDENT];
                Type *dtype2;
                Symbol *sym2;

                next_token(cc);
                dtype2 = parse_declarator(cc, base, name2);
                gvar2 = node_new(cc, ND_GLOBAL_VAR, line);
                strncpy(gvar2->name, name2, MAX_IDENT - 1);
                gvar2->type = dtype2;
                gvar2->is_extern = is_extern;
                gvar2->is_static = is_static;
                gvar2->is_weak = is_weak;
                gvar2->is_tls = cc->current_is_tls;

                sym2 = scope_add(cc, name2, dtype2);
                sym2->is_global = 1;
                sym2->requested_align = decl_requested_align;
                gvar2->sym = sym2;

                if (cc->tk == TK_ASSIGN) {
                    next_token(cc);
                    gvar2->initializer = parse_assign(cc);
                }

                if (cc->num_globals < MAX_GLOBALS) {
                    cc->globals[cc->num_globals] = gvar2;
                    cc->num_globals++;
                }
            }

            /* link */
            gvar->next = 0;
            if (!head) { head = gvar; tail = gvar; }
            else { tail->next = gvar; tail = gvar; }

            expect(cc, TK_SEMI);
            continue;
        }
    }

    return head;
}

/* ================================================================ */
/* Rust Frontend FFI: Recursive Initializer Bridge                  */
/* ================================================================ */

ZccInitNode* zcc_init_list_begin(Type* ty) {
    ZccInitNode* node = calloc(1, sizeof(ZccInitNode));
    node->kind = ZCC_INIT_LIST;
    node->ty = ty;
    node->list.capacity = 8;
    node->list.count = 0;
    node->list.children = malloc(sizeof(ZccInitNode*) * node->list.capacity);
    return node;
}

void zcc_init_list_append(ZccInitNode* list, ZccInitNode* child) {
    if (!list || list->kind != ZCC_INIT_LIST) return;
    if (list->list.count >= list->list.capacity) {
        list->list.capacity *= 2;
        list->list.children = realloc(list->list.children, sizeof(ZccInitNode*) * list->list.capacity);
    }
    list->list.children[list->list.count++] = child;
}

void zcc_init_list_end(ZccInitNode* list) {
    (void)list;
    /* No-op, future designated initializer finalizations */
}

ZccInitNode* zcc_init_value(Node* expr_node) {
    ZccInitNode* node = calloc(1, sizeof(ZccInitNode));
    node->kind = ZCC_INIT_VALUE;
    node->value_node = expr_node;
    if (expr_node) node->ty = expr_node->type;
    return node;
}

/* Default weak implementation for C-only builds. 
   Rust frontend overrides this via extern "C" */
__attribute__((weak)) void zcc_rust_free_init_tree(ZccInitNode* root) {
    if (!root) return;
    if (root->kind == ZCC_INIT_LIST) {
        for (int i = 0; i < root->list.count; i++) {
            zcc_rust_free_init_tree(root->list.children[i]);
        }
        if (root->list.children) free(root->list.children);
    }
    free(root);
}

static Node* zcc_build_init_internal(Compiler* cc, ZccInitNode* root, Type* target_type) {
    if (!root) return NULL;
    
    Node* node = NULL;
    if (root->kind == ZCC_INIT_VALUE) {
        node = root->value_node;
    } else if (root->kind == ZCC_INIT_LIST) {
        node = node_new(cc, ND_INIT_LIST, 0);
        node->type = target_type ? target_type : root->ty;
        node->num_args = root->list.count;
        if (node->num_args > 0) {
            node->args = cc_alloc(cc, node->num_args * sizeof(Node*));
            for (int i = 0; i < root->list.count; i++) {
                node->args[i] = zcc_build_init_internal(cc, root->list.children[i], NULL);
            }
        }
    }
    return node;
}

Node* zcc_build_initializer(Compiler* cc, ZccInitNode* root, Type* target_type) {
    Node* final_node = zcc_build_init_internal(cc, root, target_type);
    zcc_rust_free_init_tree(root);
    return final_node;
}
/* ZKAEDI FORCE RENDER CACHE INVALIDATION */

typedef enum {
    LATTICE_TOP,
    LATTICE_CONST,
    LATTICE_BOT
} LatticeKind;

typedef struct {
    LatticeKind kind;
    long long val;
} LatticeVal;

typedef struct {
    Symbol *sym;
    LatticeVal val;
} SymLatticeEntry;

#define LATTICE_HASH_SIZE 131072
static SymLatticeEntry sym_lattice_hash[LATTICE_HASH_SIZE];

static int hash_sym(Symbol *sym) {
    if (!sym) return 0;
    return (int)((unsigned int)sym->sym_id % LATTICE_HASH_SIZE);
}

static LatticeVal get_sym_lattice(Symbol *sym) {
    LatticeVal bot = {LATTICE_BOT, 0};
    if (!sym) return bot;
    int h = hash_sym(sym);
    int i = h;
    while (1) {
        if (sym_lattice_hash[i].sym == sym) {
            return sym_lattice_hash[i].val;
        }
        if (sym_lattice_hash[i].sym == NULL) {
            LatticeVal top = {LATTICE_TOP, 0};
            return top;
        }
        i = (i + 1) % LATTICE_HASH_SIZE;
        if (i == h) return bot;
    }
}

static void set_sym_lattice(Symbol *sym, LatticeVal val) {
    if (!sym) return;
    int h = hash_sym(sym);
    int i = h;
    while (1) {
        if (sym_lattice_hash[i].sym == sym) {
            sym_lattice_hash[i].val = val;
            return;
        }
        if (sym_lattice_hash[i].sym == NULL) {
            sym_lattice_hash[i].sym = sym;
            sym_lattice_hash[i].val = val;
            return;
        }
        i = (i + 1) % LATTICE_HASH_SIZE;
        if (i == h) {
            fprintf(stderr, "[ICP ERROR] sym_lattice_hash overflow (%d entries)!\n", LATTICE_HASH_SIZE);
            return;
        }
    }
}

static LatticeVal meet(LatticeVal a, LatticeVal b) {
    if (a.kind == LATTICE_BOT || b.kind == LATTICE_BOT) {
        LatticeVal r = {LATTICE_BOT, 0};
        return r;
    }
    if (a.kind == LATTICE_TOP) return b;
    if (b.kind == LATTICE_TOP) return a;
    if (a.val == b.val) return a;
    LatticeVal r = {LATTICE_BOT, 0};
    return r;
}

typedef struct {
    Symbol *sym;
    int assign_count;
    int addr_taken;
} SymStats;

#define STATS_HASH_SIZE 131072
static SymStats sym_stats_hash[STATS_HASH_SIZE];

static int hash_stats_sym(Symbol *sym) {
    if (!sym) return 0;
    return (int)((unsigned int)sym->sym_id % STATS_HASH_SIZE);
}

static SymStats *get_sym_stats(Symbol *sym) {
    if (!sym) return NULL;
    int h = hash_stats_sym(sym);
    int i = h;
    while (1) {
        if (sym_stats_hash[i].sym == sym) {
            return &sym_stats_hash[i];
        }
        if (sym_stats_hash[i].sym == NULL) {
            sym_stats_hash[i].sym = sym;
            sym_stats_hash[i].assign_count = 0;
            sym_stats_hash[i].addr_taken = 0;
            return &sym_stats_hash[i];
        }
        i = (i + 1) % STATS_HASH_SIZE;
        if (i == h) {
            fprintf(stderr, "[ICP ERROR] sym_stats_hash overflow (%d entries)!\n", STATS_HASH_SIZE);
            return NULL;
        }
    }
}

typedef struct {
    Node *caller;
    Node *callee;
    Node *call_node;
} CallSite;

#define MAX_CALL_SITES 32768
static CallSite call_sites[MAX_CALL_SITES];
static int num_call_sites = 0;

#define MAX_FUNCTIONS 8192
static Node *functions[MAX_FUNCTIONS];
static int num_functions = 0;

static Symbol *func_param_syms[MAX_FUNCTIONS][MAX_PARAMS];
static int func_param_syms_initialized = 0;

static Node *find_function_def(const char *name) {
    for (int i = 0; i < num_functions; i++) {
        if (strcmp(functions[i]->func_def_name, name) == 0) {
            return functions[i];
        }
    }
    return NULL;
}

static Symbol *find_param_sym_in_node(Node *n, const char *name) {
    if (!n) return NULL;
    if (n->kind == ND_VAR && strcmp(n->name, name) == 0 && n->sym && n->sym->is_param) {
        return n->sym;
    }
    Symbol *s = find_param_sym_in_node(n->lhs, name);
    if (s) return s;
    s = find_param_sym_in_node(n->rhs, name);
    if (s) return s;
    s = find_param_sym_in_node(n->cond, name);
    if (s) return s;
    s = find_param_sym_in_node(n->then_body, name);
    if (s) return s;
    s = find_param_sym_in_node(n->else_body, name);
    if (s) return s;
    s = find_param_sym_in_node(n->init, name);
    if (s) return s;
    s = find_param_sym_in_node(n->inc, name);
    if (s) return s;
    s = find_param_sym_in_node(n->body, name);
    if (s) return s;
    s = find_param_sym_in_node(n->case_body, name);
    if (s) return s;
    
    if (n->kind == ND_CALL && n->num_args > 0) {
        for (int i = 0; i < n->num_args; i++) {
            s = find_param_sym_in_node(n->args[i], name);
            if (s) return s;
        }
    }
    if (n->kind == ND_BLOCK && n->num_stmts > 0) {
        for (int i = 0; i < n->num_stmts; i++) {
            s = find_param_sym_in_node(n->stmts[i], name);
            if (s) return s;
        }
    }
    if (n->kind == ND_SWITCH && n->num_cases > 0) {
        for (int i = 0; i < n->num_cases; i++) {
            s = find_param_sym_in_node(n->cases[i], name);
            if (s) return s;
        }
        s = find_param_sym_in_node(n->default_case, name);
        if (s) return s;
    }
    return NULL;
}

static void initialize_param_syms(void) {
    if (func_param_syms_initialized) return;
    memset(func_param_syms, 0, sizeof(func_param_syms));
    for (int i = 0; i < num_functions; i++) {
        Node *func = functions[i];
        if (func->func_params) {
            for (int k = 0; k < func->num_params && k < MAX_PARAMS; k++) {
                Symbol *ps = func->func_params->syms[k];
                if (!ps) ps = find_param_sym_in_node(func->body, func->func_params->names[k]);
                func_param_syms[i][k] = ps;
            }
        }
    }
    func_param_syms_initialized = 1;
}

static void icp_collect_calls(Node *n, Node *current_func) {
    if (!n) return;
    
    if (n->kind == ND_CALL) {
        Node *callee = find_function_def(n->func_name);
        if (callee) {
            if (num_call_sites < MAX_CALL_SITES) {
                call_sites[num_call_sites].caller = current_func;
                call_sites[num_call_sites].callee = callee;
                call_sites[num_call_sites].call_node = n;
                num_call_sites++;
            } else {
                fprintf(stderr, "[ICP WARNING] MAX_CALL_SITES limit (%d) reached when collecting calls for %s!\n", MAX_CALL_SITES, n->func_name);
            }
        }
    }
    
    icp_collect_calls(n->lhs, current_func);
    icp_collect_calls(n->rhs, current_func);
    icp_collect_calls(n->cond, current_func);
    icp_collect_calls(n->then_body, current_func);
    icp_collect_calls(n->else_body, current_func);
    icp_collect_calls(n->init, current_func);
    icp_collect_calls(n->inc, current_func);
    icp_collect_calls(n->body, current_func);
    icp_collect_calls(n->case_body, current_func);
    
    if (n->kind == ND_CALL && n->num_args > 0) {
        for (int i = 0; i < n->num_args; i++) {
            icp_collect_calls(n->args[i], current_func);
        }
    }
    if (n->kind == ND_BLOCK && n->num_stmts > 0) {
        for (int i = 0; i < n->num_stmts; i++) {
            icp_collect_calls(n->stmts[i], current_func);
        }
    }
    if (n->kind == ND_SWITCH && n->num_cases > 0) {
        for (int i = 0; i < n->num_cases; i++) {
            icp_collect_calls(n->cases[i], current_func);
        }
        icp_collect_calls(n->default_case, current_func);
    }
}

static void scan_sym_stats(Node *n) {
    if (!n) return;
    
    if (n->kind == ND_ASSIGN || n->kind == ND_COMPOUND_ASSIGN) {
        Node *lhs = n->lhs;
        while (lhs && lhs->kind == ND_CAST) lhs = lhs->lhs;
        if (lhs && lhs->kind == ND_VAR && lhs->sym) {
            SymStats *stats = get_sym_stats(lhs->sym);
            if (stats) {
                if (n->kind == ND_COMPOUND_ASSIGN) {
                    stats->assign_count += 2;
                } else {
                    stats->assign_count++;
                }
            }
        }
    }
    else if (n->kind == ND_PRE_INC || n->kind == ND_PRE_DEC ||
             n->kind == ND_POST_INC || n->kind == ND_POST_DEC) {
        Node *lhs = n->lhs;
        while (lhs && lhs->kind == ND_CAST) lhs = lhs->lhs;
        if (lhs && lhs->kind == ND_VAR && lhs->sym) {
            SymStats *stats = get_sym_stats(lhs->sym);
            if (stats) stats->assign_count += 2;
        }
    }
    else if (n->kind == ND_ADDR) {
        Node *lhs = n->lhs;
        while (lhs && lhs->kind == ND_CAST) lhs = lhs->lhs;
        if (lhs && lhs->kind == ND_VAR && lhs->sym) {
            SymStats *stats = get_sym_stats(lhs->sym);
            if (stats) stats->addr_taken = 1;
        }
    }
    if (n->kind == ND_VAR && n->sym && n->sym->type && n->sym->type->kind == TY_ARRAY) {
        SymStats *stats = get_sym_stats(n->sym);
        if (stats) stats->addr_taken = 1;
    }
    
    scan_sym_stats(n->lhs);
    scan_sym_stats(n->rhs);
    scan_sym_stats(n->cond);
    scan_sym_stats(n->then_body);
    scan_sym_stats(n->else_body);
    scan_sym_stats(n->init);
    scan_sym_stats(n->inc);
    scan_sym_stats(n->body);
    scan_sym_stats(n->case_body);
    
    if (n->kind == ND_CALL && n->num_args > 0) {
        for (int i = 0; i < n->num_args; i++) {
            scan_sym_stats(n->args[i]);
        }
    }
    if (n->kind == ND_BLOCK && n->num_stmts > 0) {
        for (int i = 0; i < n->num_stmts; i++) {
            scan_sym_stats(n->stmts[i]);
        }
    }
    if (n->kind == ND_SWITCH && n->num_cases > 0) {
        for (int i = 0; i < n->num_cases; i++) {
            scan_sym_stats(n->cases[i]);
        }
        scan_sym_stats(n->default_case);
    }
    if (n->kind == ND_ASM) {
        for (int i = 0; i < n->num_asm_operands; i++) {
            Node *op = n->asm_operands[i].expr;
            while (op && op->kind == ND_CAST) op = op->lhs;
            if (n->asm_operands[i].is_output && op && op->kind == ND_VAR && op->sym && get_sym_stats(op->sym))
                get_sym_stats(op->sym)->addr_taken = 1;
            scan_sym_stats(n->asm_operands[i].expr);
        }
    }
}

static LatticeVal icp_eval_expr(Node *n) {
    LatticeVal bot = {LATTICE_BOT, 0};
    if (!n) return bot;
    
    if (n->kind == ND_NUM) {
        LatticeVal r = {LATTICE_CONST, n->int_val};
        return r;
    }
    
    if (n->kind == ND_VAR && n->sym) {
        if (n->sym->is_enum_const) {
            LatticeVal r = {LATTICE_CONST, n->sym->enum_val};
            return r;
        }
        /* CG-VOLATILE-001: volatile reads are opaque to ICP — their value may
         * change at any time (signal handler, MMIO, other thread). Return
         * LATTICE_BOT so the solver never propagates a stale constant. */
        if (n->sym->type && n->sym->type->is_volatile) return bot;
        /* If it is a global variable or non-constant local, it is not an established
         * constant in the ICP lattice. Return LATTICE_BOT to prevent unassigned/dynamic
         * variables from decaying to LATTICE_TOP (which causes them to be silently elided in meet()). */
        if (!n->sym->is_local) return bot;
        LatticeVal lv = get_sym_lattice(n->sym);
        if (lv.kind != LATTICE_CONST) return bot;
        return lv;
    }
    
    if (n->kind == ND_CAST) {
        if (n->type && (n->type->kind == TY_FLOAT || n->type->kind == TY_DOUBLE)) return bot;
        LatticeVal val = icp_eval_expr(n->lhs);
        if (val.kind == LATTICE_CONST) {
            val.val = force_truncate(val.val, n->type);
        }
        return val;
    }
    
    if (n->kind == ND_ADD || n->kind == ND_SUB || n->kind == ND_MUL ||
        n->kind == ND_DIV || n->kind == ND_MOD || n->kind == ND_SHL ||
        n->kind == ND_SHR || n->kind == ND_BAND || n->kind == ND_BOR ||
        n->kind == ND_BXOR || n->kind == ND_EQ || n->kind == ND_NE ||
        n->kind == ND_LT || n->kind == ND_LE || n->kind == ND_GT ||
        n->kind == ND_GE || n->kind == ND_LAND || n->kind == ND_LOR) {
        if (n->type && (n->type->kind == TY_FLOAT || n->type->kind == TY_DOUBLE)) return bot;
        if (n->lhs && n->lhs->type && (n->lhs->type->kind == TY_FLOAT || n->lhs->type->kind == TY_DOUBLE)) return bot;
        if (n->rhs && n->rhs->type && (n->rhs->type->kind == TY_FLOAT || n->rhs->type->kind == TY_DOUBLE)) return bot;
        
        LatticeVal lhs_val = icp_eval_expr(n->lhs);
        LatticeVal rhs_val = icp_eval_expr(n->rhs);
        
        if (lhs_val.kind == LATTICE_BOT || rhs_val.kind == LATTICE_BOT) {
            LatticeVal bot = {LATTICE_BOT, 0};
            return bot;
        }
        if (lhs_val.kind == LATTICE_TOP || rhs_val.kind == LATTICE_TOP) {
            LatticeVal top = {LATTICE_TOP, 0};
            return top;
        }
        
        long long v1 = lhs_val.val;
        long long v2 = rhs_val.val;
        if (n->lhs && n->lhs->type) v1 = force_truncate(v1, n->lhs->type);
        if (n->rhs && n->rhs->type) v2 = force_truncate(v2, n->rhs->type);
        long long res = 0;
        int is_uns = (n->lhs && n->lhs->type && is_unsigned_type(n->lhs->type));
        if (!is_uns && n->type) {
            is_uns = is_unsigned_type(n->type);
        }
        switch (n->kind) {
            case ND_ADD: res = v1 + v2; break;
            case ND_SUB: res = v1 - v2; break;
            case ND_MUL: res = v1 * v2; break;
            case ND_DIV:
                if (v2 == 0) {
                    LatticeVal bot = {LATTICE_BOT, 0};
                    return bot;
                }
                res = is_uns ? (long long)((unsigned long long)v1 / (unsigned long long)v2) : (v1 / v2);
                break;
            case ND_MOD:
                if (v2 == 0) {
                    LatticeVal bot = {LATTICE_BOT, 0};
                    return bot;
                }
                res = is_uns ? (long long)((unsigned long long)v1 % (unsigned long long)v2) : (v1 % v2);
                break;
            case ND_SHL: res = v1 << v2; break;
            case ND_SHR:
                res = is_uns ? (long long)((unsigned long long)v1 >> v2) : (v1 >> v2);
                break;
            case ND_BAND: res = v1 & v2; break;
            case ND_BOR: res = v1 | v2; break;
            case ND_BXOR: res = v1 ^ v2; break;
            case ND_EQ: res = v1 == v2; break;
            case ND_NE: res = v1 != v2; break;
            case ND_LT: res = is_unsigned_cmp(n) ? (long long)((unsigned long long)v1 < (unsigned long long)v2) : (v1 < v2); break;
            case ND_LE: res = is_unsigned_cmp(n) ? (long long)((unsigned long long)v1 <= (unsigned long long)v2) : (v1 <= v2); break;
            case ND_GT: res = is_unsigned_cmp(n) ? (long long)((unsigned long long)v1 > (unsigned long long)v2) : (v1 > v2); break;
            case ND_GE: res = is_unsigned_cmp(n) ? (long long)((unsigned long long)v1 >= (unsigned long long)v2) : (v1 >= v2); break;
            case ND_LAND: res = v1 && v2; break;
            case ND_LOR: res = v1 || v2; break;
        }
        LatticeVal r = {LATTICE_CONST, res};
        return r;
    }
    
    return bot;
}

static Node *solver_worklist[MAX_FUNCTIONS];
static int worklist_head = 0;
static int worklist_tail = 0;
static int in_worklist[MAX_FUNCTIONS];

static void add_to_worklist(Node *func) {
    int idx = -1;
    for (int i = 0; i < num_functions; i++) {
        if (functions[i] == func) { idx = i; break; }
    }
    if (idx == -1) return;
    if (in_worklist[idx]) return;
    solver_worklist[worklist_tail] = func;
    worklist_tail = (worklist_tail + 1) % MAX_FUNCTIONS;
    in_worklist[idx] = 1;
}

static Node *pop_worklist(void) {
    if (worklist_head == worklist_tail) return NULL;
    Node *func = solver_worklist[worklist_head];
    worklist_head = (worklist_head + 1) % MAX_FUNCTIONS;
    for (int i = 0; i < num_functions; i++) {
        if (functions[i] == func) { in_worklist[i] = 0; break; }
    }
    return func;
}

static void init_local_lattices(Node *n) {
    if (!n) return;
    if (n->kind == ND_VAR && n->sym && n->sym->is_local) {
        SymStats *stats = get_sym_stats(n->sym);
        if (stats && (stats->addr_taken || (n->sym->is_param && stats->assign_count > 0))) {
            LatticeVal bot = {LATTICE_BOT, 0};
            set_sym_lattice(n->sym, bot);
        }
    }
    init_local_lattices(n->lhs);
    init_local_lattices(n->rhs);
    init_local_lattices(n->cond);
    init_local_lattices(n->then_body);
    init_local_lattices(n->else_body);
    init_local_lattices(n->init);
    init_local_lattices(n->inc);
    init_local_lattices(n->body);
    init_local_lattices(n->case_body);
    
    if (n->kind == ND_CALL && n->num_args > 0) {
        for (int i = 0; i < n->num_args; i++) {
            init_local_lattices(n->args[i]);
        }
    }
    if (n->kind == ND_BLOCK && n->num_stmts > 0) {
        for (int i = 0; i < n->num_stmts; i++) {
            init_local_lattices(n->stmts[i]);
        }
    }
    if (n->kind == ND_SWITCH && n->num_cases > 0) {
        for (int i = 0; i < n->num_cases; i++) {
            init_local_lattices(n->cases[i]);
        }
        init_local_lattices(n->default_case);
    }
}

static void propagate_local_assignments(Node *n, Node *current_func) {
    if (!n) return;
    
    if (n->kind == ND_ASSIGN) {
        Node *lhs = n->lhs;
        while (lhs && lhs->kind == ND_CAST) lhs = lhs->lhs;
        if (lhs && lhs->kind == ND_VAR && lhs->sym && lhs->sym->is_local && !lhs->sym->is_param) {
            /* CG-VOLATILE-001: never enter a volatile symbol into the ICP lattice.
             * Volatile writes must always reach memory — if ICP marks the symbol
             * LATTICE_CONST, a later read could be folded away, silently skipping
             * the required memory access. */
            if (lhs->sym->type && (lhs->sym->type->is_volatile || lhs->sym->type->kind == TY_FLOAT || lhs->sym->type->kind == TY_DOUBLE)) goto icp_assign_done;
            SymStats *stats = get_sym_stats(lhs->sym);
            if (stats && stats->addr_taken == 0) {
                LatticeVal rhs_val = icp_eval_expr(n->rhs);
                if (rhs_val.kind == LATTICE_CONST && lhs->sym->type) {
                    rhs_val.val = force_truncate(rhs_val.val, lhs->sym->type);
                }
                LatticeVal cur_val = get_sym_lattice(lhs->sym);
                
                LatticeVal new_val = meet(cur_val, rhs_val);
                if (new_val.kind != cur_val.kind ||
                    (new_val.kind == LATTICE_CONST && new_val.val != cur_val.val)) {
                    set_sym_lattice(lhs->sym, new_val);
                    add_to_worklist(current_func);
                }
            }
        }
        icp_assign_done:;
    } else if (n->kind == ND_COMPOUND_ASSIGN || n->kind == ND_PRE_INC ||
               n->kind == ND_POST_INC || n->kind == ND_PRE_DEC || n->kind == ND_POST_DEC) {
        Node *lhs = n->lhs;
        while (lhs && lhs->kind == ND_CAST) lhs = lhs->lhs;
        if (lhs && lhs->kind == ND_VAR && lhs->sym && lhs->sym->is_local) {
            LatticeVal cur_val = get_sym_lattice(lhs->sym);
            if (cur_val.kind != LATTICE_BOT) {
                LatticeVal bot = {LATTICE_BOT, 0};
                set_sym_lattice(lhs->sym, bot);
                add_to_worklist(current_func);
            }
        }
    }
    
    propagate_local_assignments(n->lhs, current_func);
    propagate_local_assignments(n->rhs, current_func);
    propagate_local_assignments(n->cond, current_func);
    propagate_local_assignments(n->then_body, current_func);
    propagate_local_assignments(n->else_body, current_func);
    propagate_local_assignments(n->init, current_func);
    propagate_local_assignments(n->inc, current_func);
    propagate_local_assignments(n->body, current_func);
    propagate_local_assignments(n->case_body, current_func);
    
    if (n->kind == ND_CALL && n->num_args > 0) {
        for (int i = 0; i < n->num_args; i++) {
            propagate_local_assignments(n->args[i], current_func);
        }
    }
    if (n->kind == ND_BLOCK && n->num_stmts > 0) {
        for (int i = 0; i < n->num_stmts; i++) {
            propagate_local_assignments(n->stmts[i], current_func);
        }
    }
    if (n->kind == ND_SWITCH && n->num_cases > 0) {
        for (int i = 0; i < n->num_cases; i++) {
            propagate_local_assignments(n->cases[i], current_func);
        }
        propagate_local_assignments(n->default_case, current_func);
    }
}

static void rewrite_constant_vars_rec(Node *n, int is_lvalue) {
    if (!n) return;
    
    if (n->kind == ND_VAR && n->sym && !is_lvalue) {
        if (n->sym->is_enum_const) {
            n->kind = ND_NUM;
            n->int_val = n->sym->enum_val;
            n->lhs = NULL;
            n->rhs = NULL;
            return;
        }
        SymStats *stats = get_sym_stats(n->sym);
        if (!stats || stats->addr_taken || (n->sym->is_param && stats->assign_count > 0)) {
            // Symbol is untracked, address-taken, or a mutated parameter; whole-function constant rewriting is unsound.
            goto skip_rewrite;
        }
        LatticeVal lv = get_sym_lattice(n->sym);
        if (lv.kind == LATTICE_CONST) {
            if (n->type && (n->type->kind == TY_FLOAT || n->type->kind == TY_DOUBLE)) {
                n->kind = ND_FLIT;
                n->f_val = (double)lv.val;
            } else {
                n->kind = ND_NUM;
                n->int_val = lv.val;
            }
            n->lhs = NULL;
            n->rhs = NULL;
            return;
        }
    }
    skip_rewrite:;
    
    if (n->kind == ND_ASSIGN || n->kind == ND_COMPOUND_ASSIGN) {
        rewrite_constant_vars_rec(n->lhs, 1);
        rewrite_constant_vars_rec(n->rhs, 0);
        return;
    }
    
    if (n->kind == ND_PRE_INC || n->kind == ND_PRE_DEC ||
        n->kind == ND_POST_INC || n->kind == ND_POST_DEC ||
        n->kind == ND_ADDR) {
        rewrite_constant_vars_rec(n->lhs, 1);
        return;
    }
    
    if (n->kind == ND_DEREF) {
        rewrite_constant_vars_rec(n->lhs, 0);
        return;
    }
    
    if (n->kind == ND_MEMBER) {
        rewrite_constant_vars_rec(n->lhs, 1);
        return;
    }
    
    rewrite_constant_vars_rec(n->lhs, is_lvalue);
    rewrite_constant_vars_rec(n->rhs, is_lvalue);
    rewrite_constant_vars_rec(n->cond, 0);
    rewrite_constant_vars_rec(n->then_body, 0);
    rewrite_constant_vars_rec(n->else_body, 0);
    rewrite_constant_vars_rec(n->init, 0);
    rewrite_constant_vars_rec(n->inc, 0);
    rewrite_constant_vars_rec(n->body, 0);
    rewrite_constant_vars_rec(n->case_body, 0);
    
    if (n->kind == ND_CALL && n->num_args > 0) {
        for (int i = 0; i < n->num_args; i++) {
            rewrite_constant_vars_rec(n->args[i], 0);
        }
    }
    if (n->kind == ND_BLOCK && n->num_stmts > 0) {
        for (int i = 0; i < n->num_stmts; i++) {
            rewrite_constant_vars_rec(n->stmts[i], 0);
        }
    }
    if (n->kind == ND_SWITCH && n->num_cases > 0) {
        for (int i = 0; i < n->num_cases; i++) {
            rewrite_constant_vars_rec(n->cases[i], 0);
        }
        rewrite_constant_vars_rec(n->default_case, 0);
    }
}

static void rewrite_constant_vars(Node *n) {
    rewrite_constant_vars_rec(n, 0);
}

static int func_addr_taken[MAX_FUNCTIONS];

static void mark_addr_taken_funcs(Node *n) {
    if (!n) return;
    if (n->kind == ND_VAR) {
        for (int i = 0; i < num_functions; i++) {
            if (strcmp(functions[i]->func_def_name, n->name) == 0) {
                func_addr_taken[i] = 1;
                break;
            }
        }
    }
    mark_addr_taken_funcs(n->lhs);
    mark_addr_taken_funcs(n->rhs);
    mark_addr_taken_funcs(n->cond);
    mark_addr_taken_funcs(n->then_body);
    mark_addr_taken_funcs(n->else_body);
    mark_addr_taken_funcs(n->init);
    mark_addr_taken_funcs(n->inc);
    mark_addr_taken_funcs(n->body);
    mark_addr_taken_funcs(n->case_body);
    mark_addr_taken_funcs(n->initializer);
    if ((n->kind == ND_CALL || n->kind == ND_INIT_LIST) && n->num_args > 0) {
        for (int i = 0; i < n->num_args; i++) {
            mark_addr_taken_funcs(n->args[i]);
        }
    }
    if (n->kind == ND_BLOCK && n->num_stmts > 0) {
        for (int i = 0; i < n->num_stmts; i++) {
            mark_addr_taken_funcs(n->stmts[i]);
        }
    }
    if (n->kind == ND_SWITCH && n->num_cases > 0) {
        for (int i = 0; i < n->num_cases; i++) {
            mark_addr_taken_funcs(n->cases[i]);
        }
        mark_addr_taken_funcs(n->default_case);
    }
}

void run_interprocedural_constant_propagation(Compiler *cc, Node *prog) {
    (void)cc;
    if (getenv("ZCC_NO_ICP")) return;
    // 1. Reset state
    num_functions = 0;
    num_call_sites = 0;
    memset(sym_lattice_hash, 0, sizeof(sym_lattice_hash));
    memset(sym_stats_hash, 0, sizeof(sym_stats_hash));
    num_functions = 0;
    num_call_sites = 0;
    func_param_syms_initialized = 0;
    worklist_head = 0;
    worklist_tail = 0;
    memset(in_worklist, 0, sizeof(in_worklist));
    
    // 2. Collect functions
    Node *n = prog;
    while (n) {
        if (n->kind == ND_FUNC_DEF) {
            if (num_functions < MAX_FUNCTIONS) {
                functions[num_functions++] = n;
            }
        }
        n = n->next;
    }
    
    // Mark functions whose addresses are taken
    memset(func_addr_taken, 0, sizeof(func_addr_taken));
    Node *curr = prog;
    while (curr) {
        if (curr->kind == ND_FUNC_DEF) {
            mark_addr_taken_funcs(curr->body);
        } else if (curr->kind == ND_GLOBAL_VAR) {
            mark_addr_taken_funcs(curr->initializer);
        }
        curr = curr->next;
    }
    
    // 3. Initialize parameter symbols cache
    initialize_param_syms();
    
    // 4. Collect calls, count symbol stats, and scan for modified variables/parameters
    for (int i = 0; i < num_functions; i++) {
        icp_collect_calls(functions[i]->body, functions[i]);
        scan_sym_stats(functions[i]->body);
    }
    
    // 5. Initialize lattices for function parameters
    for (int i = 0; i < num_functions; i++) {
        Node *func = functions[i];
        int is_static = func->is_static;
        int is_main = (strcmp(func->func_def_name, "main") == 0);
        int addr_taken = func_addr_taken[i];
        
        for (int k = 0; k < func->num_params && k < MAX_PARAMS; k++) {
            Symbol *s = func_param_syms[i][k];
            if (!s) continue;
            
            SymStats *stats = get_sym_stats(s);
            if (stats && (stats->assign_count > 0 || stats->addr_taken)) {
                LatticeVal bot = {LATTICE_BOT, 0};
                set_sym_lattice(s, bot);
            } else if (is_main || addr_taken || (!is_static && !getenv("ZCC_ICP_CLOSED_WORLD"))) {
                LatticeVal bot = {LATTICE_BOT, 0};
                set_sym_lattice(s, bot);
            } else {
                LatticeVal top = {LATTICE_TOP, 0};
                set_sym_lattice(s, top);
            }
        }
        
        // Initialize lattices of all other local variables in the function body
        init_local_lattices(func->body);
    }
    
    // 6. Push all functions to worklist
    for (int i = 0; i < num_functions; i++) {
        add_to_worklist(functions[i]);
    }
    
    // 7. Solver Loop
    int solver_iters = 0;
    while (1) {
        Node *func = pop_worklist();
        if (!func) break;
        
        solver_iters++;
        if (solver_iters > 30000) {
            fprintf(stderr, "[ICP Warning] Iteration limit reached!\n");
            break;
        }
        
        // Propagate local assignments inside `func`
        propagate_local_assignments(func->body, func);
        
        // Propagate argument constants across call sites
        for (int i = 0; i < num_call_sites; i++) {
            CallSite *cs = &call_sites[i];
            if (cs->caller != func) continue;
            
            Node *call = cs->call_node;
            Node *callee = cs->callee;
            
            int callee_idx = -1;
            for (int f = 0; f < num_functions; f++) {
                if (functions[f] == callee) { callee_idx = f; break; }
            }
            if (callee_idx == -1) continue;
            
            for (int k = 0; k < call->num_args && k < callee->num_params && k < MAX_PARAMS; k++) {
                Symbol *param_sym = func_param_syms[callee_idx][k];
                if (!param_sym) continue;
                
                LatticeVal current_param_val = get_sym_lattice(param_sym);
                if (current_param_val.kind == LATTICE_BOT) continue;
                
                LatticeVal arg_val = icp_eval_expr(call->args[k]);
                if (arg_val.kind != LATTICE_CONST) {
                    arg_val.kind = LATTICE_BOT;
                    arg_val.val = 0;
                }
                LatticeVal new_param_val = meet(current_param_val, arg_val);

                if (new_param_val.kind != current_param_val.kind ||
                    (new_param_val.kind == LATTICE_CONST && new_param_val.val != current_param_val.val)) {
                    set_sym_lattice(param_sym, new_param_val);
                    add_to_worklist(callee);
                }
            }
        }
    }
    

    
    // 8. Rewrite AST nodes using solved lattice values
    for (int i = 0; i < num_functions; i++) {
        rewrite_constant_vars(functions[i]->body);
    }
}
