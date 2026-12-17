/*
 * zcc_beltistos_opt.c — ZKAEDI BELTISTOS OMEGA (G62–G67)
 * Production AST Optimization Passes:
 *   G67: opt_inline_calls  (static leaf scalar call inlining w/ cost model)
 *   G63: opt_sccp_fold     (constant propagation, cast/binary fold, algebraic ids)
 *   G62: opt_dce           (unreachable tail pruning & constant branch DCE)
 *   G64: opt_local_cse     (basic-block pure expression CSE)
 *   G66: opt_licm          (loop-invariant pure integer hoisting)
 *
 * Included by part4.c immediately before codegen_func().
 */

#ifndef ZCC_BELTISTOS_OPT_C
#define ZCC_BELTISTOS_OPT_C

#define BELT_MAX_TU_FUNCS 4096
#define BELT_MAX_SYMS     1024
#define BELT_MAX_CONSTS   64
#define BELT_MAX_WRITTEN  256

static Node *g_belt_tu_funcs[BELT_MAX_TU_FUNCS];
static int   g_belt_num_tu_funcs = 0;
static int   g_belt_tmp_sym_seq  = 0;
extern int   g_opt_sccp_licm;
static void  belt_fold_expr_node(Compiler *cc, Node *n);

static void zcc_beltistos_register_tu(Node *prog) {
  g_belt_num_tu_funcs = 0;
  Node *n = prog;
  while (n && g_belt_num_tu_funcs < BELT_MAX_TU_FUNCS) {
    if (n->kind == ND_FUNC_DEF && n->func_def_name[0]) {
      g_belt_tu_funcs[g_belt_num_tu_funcs++] = n;
    }
    n = n->next;
  }
}

static Node *belt_find_static_callee(const char *name) {
  int i;
  Node *found = NULL;
  if (!name || !name[0]) return NULL;
  for (i = 0; i < g_belt_num_tu_funcs; i++) {
    Node *f = g_belt_tu_funcs[i];
    if (f && strcmp(f->func_def_name, name) == 0) {
      if (found) return NULL; /* ambiguous name */
      found = f;
    }
  }
  if (!found || !found->is_static || !found->body) return NULL;
  return found;
}

static int belt_is_scalar_int_or_ptr(Type *t) {
  if (!t) return 0;
  if (is_float_type(t) || is_complex_type(t) || is_sysv_ld(t)) return 0;
  if (t->kind == TY_STRUCT || t->kind == TY_UNION || t->kind == TY_ARRAY ||
      t->kind == TY_FUNC || t->kind == TY_VOID) return 0;
  return is_integer(t) || t->kind == TY_PTR || t->kind == TY_ENUM;
}

static int belt_node_has_side_effects(Node *n) {
  int i;
  if (!n || is_bad_ptr(n) || n->magic != 0xC0FFEEBAD1234567ULL) return 0;
  if (n->type && n->type->is_volatile) return 1;
  switch (n->kind) {
  case ND_ASSIGN:
  case ND_COMPOUND_ASSIGN:
  case ND_PRE_INC:
  case ND_PRE_DEC:
  case ND_POST_INC:
  case ND_POST_DEC:
  case ND_CALL:
  case ND_ASM:
  case ND_VA_ARG:
  case ND_DIV:
  case ND_MOD:
  case ND_FDIV:
  case ND_DEREF:
  case ND_RETURN:
  case ND_GOTO:
  case ND_GOTO_COMPUTED:
  case ND_BREAK:
  case ND_CONTINUE:
  case ND_LABEL:
  case ND_SWITCH:
  case ND_CASE:
  case ND_DEFAULT:
    return 1;
  default:
    break;
  }
  if (belt_node_has_side_effects(n->lhs)) return 1;
  if (belt_node_has_side_effects(n->rhs)) return 1;
  if (belt_node_has_side_effects(n->cond)) return 1;
  if (belt_node_has_side_effects(n->then_body)) return 1;
  if (belt_node_has_side_effects(n->else_body)) return 1;
  if (belt_node_has_side_effects(n->init)) return 1;
  if (belt_node_has_side_effects(n->inc)) return 1;
  if (belt_node_has_side_effects(n->body)) return 1;
  if (n->stmts && !is_bad_ptr(n->stmts)) {
    for (i = 0; i < n->num_stmts; i++) {
      if (belt_node_has_side_effects(n->stmts[i])) return 1;
    }
  }
  if (n->args && !is_bad_ptr(n->args)) {
    for (i = 0; i < n->num_args; i++) {
      if (belt_node_has_side_effects(n->args[i])) return 1;
    }
  }
  return 0;
}

static void belt_collect_addr_taken(Node *n, Symbol **out, int *cnt) {
  int i;
  if (!n || is_bad_ptr(n) || n->magic != 0xC0FFEEBAD1234567ULL) return;
  if (n->kind == ND_ADDR && n->lhs && n->lhs->kind == ND_VAR && n->lhs->sym) {
    Symbol *s = n->lhs->sym;
    int seen = 0;
    for (i = 0; i < *cnt; i++) { if (out[i] == s) { seen = 1; break; } }
    if (!seen && *cnt < BELT_MAX_SYMS) out[(*cnt)++] = s;
  } else if (n->kind == ND_MEMBER && n->lhs) {
    /* keep recursion */
  }
  if (n->kind == ND_ASM && n->asm_operands) {
    for (i = 0; i < n->num_asm_operands; i++) {
      if (n->asm_operands[i].expr && n->asm_operands[i].expr->kind == ND_VAR &&
          n->asm_operands[i].expr->sym && *cnt < BELT_MAX_SYMS) {
        out[(*cnt)++] = n->asm_operands[i].expr->sym;
      }
    }
  }
  belt_collect_addr_taken(n->lhs, out, cnt);
  belt_collect_addr_taken(n->rhs, out, cnt);
  belt_collect_addr_taken(n->cond, out, cnt);
  belt_collect_addr_taken(n->then_body, out, cnt);
  belt_collect_addr_taken(n->else_body, out, cnt);
  belt_collect_addr_taken(n->init, out, cnt);
  belt_collect_addr_taken(n->inc, out, cnt);
  belt_collect_addr_taken(n->body, out, cnt);
  belt_collect_addr_taken(n->case_body, out, cnt);
  belt_collect_addr_taken(n->default_case, out, cnt);
  if (n->stmts && !is_bad_ptr(n->stmts)) {
    for (i = 0; i < n->num_stmts; i++) belt_collect_addr_taken(n->stmts[i], out, cnt);
  }
  if (n->args && !is_bad_ptr(n->args)) {
    for (i = 0; i < n->num_args; i++) belt_collect_addr_taken(n->args[i], out, cnt);
  }
  if (n->cases && !is_bad_ptr(n->cases)) {
    for (i = 0; i < n->num_cases; i++) belt_collect_addr_taken(n->cases[i], out, cnt);
  }
}

static int belt_sym_in_list(Symbol *s, Symbol **list, int cnt) {
  int i;
  for (i = 0; i < cnt; i++) {
    if (list[i] == s) return 1;
  }
  return 0;
}

static Symbol *belt_new_local_sym(Compiler *cc, Node *func, Type *ty, const char *prefix) {
  Symbol *s = (Symbol *)cc_alloc(cc, sizeof(Symbol));
  s->type = ty;
  s->is_local = 1;
  s->sym_id = 900000 + g_belt_tmp_sym_seq;
  sprintf(s->name, "__belt_%s_%d", prefix ? prefix : "t", g_belt_tmp_sym_seq);
  sprintf(s->asm_name, "__belt_%s_%d", prefix ? prefix : "t", g_belt_tmp_sym_seq);
  g_belt_tmp_sym_seq++;
  func->stack_size += 8;
  s->stack_offset = -func->stack_size;
  return s;
}

static Node *belt_make_var_node(Compiler *cc, Symbol *sym, int line) {
  Node *n = node_new(cc, ND_VAR, line);
  n->sym = sym;
  n->type = sym->type;
  strncpy(n->name, sym->name, MAX_IDENT - 1);
  return n;
}

static Node *belt_make_num_node(Compiler *cc, long long val, Type *ty, int line) {
  Node *n = node_new(cc, ND_NUM, line);
  n->int_val = val;
  n->type = ty ? ty : cc->ty_int;
  return n;
}

static Node *belt_make_cast_node(Compiler *cc, Node *expr, Type *ty, int line) {
  Node *n = node_new(cc, ND_CAST, line);
  n->lhs = expr;
  n->cast_type = ty;
  n->type = ty;
  return n;
}

static long long belt_cast_int_val(long long v, Type *ty) {
  if (!ty) return v;
  int sz = (int)type_size(ty);
  int uns = is_unsigned_type(ty);
  if (ty->kind == TY_PTR) return v;
  if (sz == 1) return uns ? (long long)(unsigned char)v : (long long)(signed char)v;
  if (sz == 2) return uns ? (long long)(unsigned short)v : (long long)(short)v;
  if (sz == 4) return uns ? (long long)(unsigned int)v : (long long)(int)v;
  return v;
}

/* ================================================================ */
/* G67: Static Leaf Function Inlining                               */
/* ================================================================ */

typedef struct {
  Symbol *old_syms[64];
  Symbol *new_syms[64];
  Node   *subst_expr[64]; /* non-NULL -> inline expression directly (e.g. const arg) */
  int     cnt;
} BeltSymMap;

static int belt_check_inlineable_body(Node *n, int *node_count, int *has_nested_ret, int at_tail) {
  int i;
  if (!n || is_bad_ptr(n) || n->magic != 0xC0FFEEBAD1234567ULL) return 1;
  (*node_count)++;
  if (*node_count > 120) return 0;

  if (n->kind == ND_MEMBER && !n->is_bitfield && n->type &&
      !is_float_type(n->type) && !is_complex_type(n->type) && !is_sysv_ld(n->type) &&
      n->type->kind != TY_STRUCT && n->type->kind != TY_UNION &&
      n->lhs && n->lhs->kind == ND_DEREF && n->lhs->lhs) {
    return belt_check_inlineable_body(n->lhs->lhs, node_count, has_nested_ret, 0);
  }
  if (n->type && (is_float_type(n->type) || is_complex_type(n->type) || is_sysv_ld(n->type) ||
                  n->type->kind == TY_STRUCT || n->type->kind == TY_UNION)) {
    return 0;
  }
  switch (n->kind) {
  case ND_CALL:
  case ND_ADDR:
  case ND_ASM:
  case ND_VA_ARG:
  case ND_GOTO:
  case ND_GOTO_COMPUTED:
  case ND_LABEL:
  case ND_SWITCH:
  case ND_CASE:
  case ND_DEFAULT:
  case ND_WHILE:
  case ND_FOR:
  case ND_DO_WHILE:
  case ND_BREAK:
  case ND_CONTINUE:
  case ND_INIT_LIST:
  case ND_COMPLEX_LIT:
  case ND_CREAL:
  case ND_CIMAG:
  case ND_CONJ:
    return 0;
  case ND_RETURN:
    if (!at_tail) {
      *has_nested_ret = 1;
      return 0;
    }
    return belt_check_inlineable_body(n->lhs, node_count, has_nested_ret, 0);
  case ND_VAR:
    if (n->sym && (n->sym->is_tls || (n->sym->type && (n->sym->type->kind == TY_ARRAY || n->sym->type->kind == TY_STRUCT || n->sym->type->kind == TY_UNION)))) {
      return 0;
    }
    return 1;
  case ND_BLOCK:
    if (n->stmts && !is_bad_ptr(n->stmts)) {
      for (i = 0; i < n->num_stmts; i++) {
        int tail = (at_tail && i == n->num_stmts - 1) ? 1 : 0;
        if (!belt_check_inlineable_body(n->stmts[i], node_count, has_nested_ret, tail)) return 0;
      }
    }
    return 1;
  case ND_IF:
    if (at_tail && n->then_body && n->else_body) {
      if (!belt_check_inlineable_body(n->cond, node_count, has_nested_ret, 0)) return 0;
      if (!belt_check_inlineable_body(n->then_body, node_count, has_nested_ret, 1)) return 0;
      if (!belt_check_inlineable_body(n->else_body, node_count, has_nested_ret, 1)) return 0;
      return 1;
    }
    return 0;
  case ND_TERNARY:
    if (!belt_check_inlineable_body(n->cond, node_count, has_nested_ret, 0)) return 0;
    if (!belt_check_inlineable_body(n->then_body, node_count, has_nested_ret, 0)) return 0;
    if (!belt_check_inlineable_body(n->else_body, node_count, has_nested_ret, 0)) return 0;
    return 1;
  default:
    if (!belt_check_inlineable_body(n->lhs, node_count, has_nested_ret, 0)) return 0;
    if (!belt_check_inlineable_body(n->rhs, node_count, has_nested_ret, 0)) return 0;
    return 1;
  }
}

static int belt_callee_writes_sym(Node *n, Symbol *sym) {
  int i;
  if (!n || is_bad_ptr(n) || n->magic != 0xC0FFEEBAD1234567ULL) return 0;
  if ((n->kind == ND_ASSIGN || n->kind == ND_COMPOUND_ASSIGN) &&
      n->lhs && n->lhs->kind == ND_VAR && n->lhs->sym == sym) return 1;
  if ((n->kind == ND_PRE_INC || n->kind == ND_PRE_DEC ||
       n->kind == ND_POST_INC || n->kind == ND_POST_DEC) &&
      n->lhs && n->lhs->kind == ND_VAR && n->lhs->sym == sym) return 1;
  if (belt_callee_writes_sym(n->lhs, sym)) return 1;
  if (belt_callee_writes_sym(n->rhs, sym)) return 1;
  if (belt_callee_writes_sym(n->cond, sym)) return 1;
  if (belt_callee_writes_sym(n->then_body, sym)) return 1;
  if (belt_callee_writes_sym(n->else_body, sym)) return 1;
  if (n->stmts && !is_bad_ptr(n->stmts)) {
    for (i = 0; i < n->num_stmts; i++) {
      if (belt_callee_writes_sym(n->stmts[i], sym)) return 1;
    }
  }
  return 0;
}

static int belt_collect_callee_locals(Compiler *cc, Node *caller, Node *n, BeltSymMap *map) {
  int i;
  if (!n || is_bad_ptr(n) || n->magic != 0xC0FFEEBAD1234567ULL) return 1;
  if (n->kind == ND_VAR && n->sym && n->sym->is_local && !n->sym->is_global && !n->sym->is_tls) {
    int found = 0;
    for (i = 0; i < map->cnt; i++) {
      if (map->old_syms[i] == n->sym) { found = 1; break; }
    }
    if (!found) {
      if (map->cnt >= 64) return 0;
      Symbol *ns = belt_new_local_sym(cc, caller, n->sym->type ? n->sym->type : n->type, "inll");
      map->old_syms[map->cnt] = n->sym;
      map->new_syms[map->cnt] = ns;
      map->subst_expr[map->cnt] = NULL;
      map->cnt++;
    }
  }
  if (!belt_collect_callee_locals(cc, caller, n->lhs, map)) return 0;
  if (!belt_collect_callee_locals(cc, caller, n->rhs, map)) return 0;
  if (!belt_collect_callee_locals(cc, caller, n->cond, map)) return 0;
  if (!belt_collect_callee_locals(cc, caller, n->then_body, map)) return 0;
  if (!belt_collect_callee_locals(cc, caller, n->else_body, map)) return 0;
  if (n->stmts && !is_bad_ptr(n->stmts)) {
    for (i = 0; i < n->num_stmts; i++) {
      if (!belt_collect_callee_locals(cc, caller, n->stmts[i], map)) return 0;
    }
  }
  return 1;
}

static Node *belt_clone_node(Compiler *cc, Node *n, BeltSymMap *map, int line_override) {
  int i;
  if (!n || is_bad_ptr(n) || n->magic != 0xC0FFEEBAD1234567ULL) return NULL;
  int line = line_override > 0 ? line_override : n->line;
  if (n->kind == ND_VAR && n->sym) {
    for (i = 0; i < map->cnt; i++) {
      if (map->old_syms[i] == n->sym) {
        if (map->subst_expr[i]) {
          Node *e = map->subst_expr[i];
          Node *dup = node_new(cc, e->kind, line);
          *dup = *e;
          dup->magic = 0xC0FFEEBAD1234567ULL;
          dup->alloc_id = 9000000ULL + (unsigned long long)(g_belt_tmp_sym_seq++);
          dup->line = line;
          return dup;
        }
        if (map->new_syms[i]) {
          Node *v = belt_make_var_node(cc, map->new_syms[i], line);
          v->type = n->type ? n->type : map->new_syms[i]->type;
          return v;
        }
      }
    }
  }
  Node *c = node_new(cc, n->kind, line);
  unsigned long long sv_magic = c->magic;
  unsigned long long sv_aid = c->alloc_id;
  *c = *n;
  c->magic = sv_magic;
  c->alloc_id = sv_aid;
  c->line = line;
  c->next = NULL;
  c->lhs = belt_clone_node(cc, n->lhs, map, line_override);
  c->rhs = belt_clone_node(cc, n->rhs, map, line_override);
  c->cond = belt_clone_node(cc, n->cond, map, line_override);
  c->then_body = belt_clone_node(cc, n->then_body, map, line_override);
  c->else_body = belt_clone_node(cc, n->else_body, map, line_override);
  c->init = belt_clone_node(cc, n->init, map, line_override);
  c->inc = belt_clone_node(cc, n->inc, map, line_override);
  c->body = belt_clone_node(cc, n->body, map, line_override);
  c->case_body = belt_clone_node(cc, n->case_body, map, line_override);
  c->default_case = belt_clone_node(cc, n->default_case, map, line_override);
  if (n->stmts && n->num_stmts > 0 && !is_bad_ptr(n->stmts)) {
    c->stmts = (Node **)cc_alloc(cc, sizeof(Node *) * n->num_stmts);
    for (i = 0; i < n->num_stmts; i++) {
      c->stmts[i] = belt_clone_node(cc, n->stmts[i], map, line_override);
    }
  }
  return c;
}

static Node *belt_chain_comma(Compiler *cc, Node *acc, Node *next_expr, Type *ty, int line) {
  if (!acc) return next_expr;
  Node *cm = node_new(cc, ND_COMMA_EXPR, line);
  cm->lhs = acc;
  cm->rhs = next_expr;
  cm->type = ty ? ty : next_expr->type;
  return cm;
}

static Node *belt_lower_block_to_expr(Compiler *cc, Node *blk, BeltSymMap *map, Type *ret_ty, int line, int *ok_out) {
  int i;
  if (!blk) { *ok_out = 0; return NULL; }
  if (blk->kind == ND_RETURN) {
    if (!blk->lhs) {
      if (ret_ty && ret_ty->kind != TY_VOID) { *ok_out = 0; return NULL; }
      return belt_make_num_node(cc, 0, cc->ty_int, line);
    }
    Node *re = belt_clone_node(cc, blk->lhs, map, line);
    if (ret_ty && ret_ty->kind != TY_VOID) re = belt_make_cast_node(cc, re, ret_ty, line);
    return re;
  }
  if (blk->kind == ND_BLOCK) {
    Node *acc = NULL;
    for (i = 0; i < blk->num_stmts; i++) {
      Node *st = blk->stmts[i];
      if (!st || st->kind == ND_NOP) continue;
      if (i == blk->num_stmts - 1 && (st->kind == ND_RETURN || st->kind == ND_BLOCK ||
          (st->kind == ND_IF && ret_ty && ret_ty->kind != TY_VOID && st->then_body && st->else_body))) {
        Node *tail = belt_lower_block_to_expr(cc, st, map, ret_ty, line, ok_out);
        if (!*ok_out) return NULL;
        acc = belt_chain_comma(cc, acc, tail, tail->type, line);
        return acc;
      }
      if (st->kind == ND_IF || st->kind == ND_RETURN) { *ok_out = 0; return NULL; }
      if (st->kind == ND_BLOCK) {
        Node *sub = belt_lower_block_to_expr(cc, st, map, cc->ty_void, line, ok_out);
        if (!*ok_out) return NULL;
        if (sub) acc = belt_chain_comma(cc, acc, sub, sub->type, line);
      } else {
        Node *ce = belt_clone_node(cc, st, map, line);
        acc = belt_chain_comma(cc, acc, ce, ce->type, line);
      }
    }
    if (blk->kind == ND_IF) {
    if (!ret_ty || ret_ty->kind == TY_VOID || !blk->cond || !blk->then_body || !blk->else_body) {
      *ok_out = 0;
      return NULL;
    }
    Node *ce = belt_clone_node(cc, blk->cond, map, line);
    Node *te = belt_lower_block_to_expr(cc, blk->then_body, map, ret_ty, line, ok_out);
    if (!*ok_out || !te) { *ok_out = 0; return NULL; }
    Node *ee = belt_lower_block_to_expr(cc, blk->else_body, map, ret_ty, line, ok_out);
    if (!*ok_out || !ee) { *ok_out = 0; return NULL; }
    Node *tn = node_new(cc, ND_TERNARY, line);
    tn->cond = ce;
    tn->then_body = te;
    tn->else_body = ee;
    tn->type = ret_ty;
    return tn;
  }
  if (!ret_ty || ret_ty->kind == TY_VOID) {
      Node *z = belt_make_num_node(cc, 0, cc->ty_int, line);
      return acc ? belt_chain_comma(cc, acc, z, z->type, line) : z;
    }
    *ok_out = 0;
    return NULL;
  }
  if (blk->kind == ND_IF) {
    if (!ret_ty || ret_ty->kind == TY_VOID || !blk->cond || !blk->then_body || !blk->else_body) {
      *ok_out = 0;
      return NULL;
    }
    Node *ce = belt_clone_node(cc, blk->cond, map, line);
    Node *te = belt_lower_block_to_expr(cc, blk->then_body, map, ret_ty, line, ok_out);
    if (!*ok_out || !te) { *ok_out = 0; return NULL; }
    Node *ee = belt_lower_block_to_expr(cc, blk->else_body, map, ret_ty, line, ok_out);
    if (!*ok_out || !ee) { *ok_out = 0; return NULL; }
    Node *tn = node_new(cc, ND_TERNARY, line);
    tn->cond = ce;
    tn->then_body = te;
    tn->else_body = ee;
    tn->type = ret_ty;
    return tn;
  }
  if (!ret_ty || ret_ty->kind == TY_VOID) {
    return belt_clone_node(cc, blk, map, line);
  }
  *ok_out = 0;
  return NULL;
}

static int belt_inline_walk(Compiler *cc, Node *caller, Node *n, int max_nodes, int *budget) {
  int i;
  int inlined = 0;
  if (!n || is_bad_ptr(n) || n->magic != 0xC0FFEEBAD1234567ULL || *budget <= 0) return 0;

  inlined += belt_inline_walk(cc, caller, n->lhs, max_nodes, budget);
  inlined += belt_inline_walk(cc, caller, n->rhs, max_nodes, budget);
  inlined += belt_inline_walk(cc, caller, n->cond, max_nodes, budget);
  inlined += belt_inline_walk(cc, caller, n->then_body, max_nodes, budget);
  inlined += belt_inline_walk(cc, caller, n->else_body, max_nodes, budget);
  inlined += belt_inline_walk(cc, caller, n->init, max_nodes, budget);
  inlined += belt_inline_walk(cc, caller, n->inc, max_nodes, budget);
  inlined += belt_inline_walk(cc, caller, n->body, max_nodes, budget);
  inlined += belt_inline_walk(cc, caller, n->case_body, max_nodes, budget);
  inlined += belt_inline_walk(cc, caller, n->default_case, max_nodes, budget);
  if (n->stmts && !is_bad_ptr(n->stmts)) {
    for (i = 0; i < n->num_stmts; i++) inlined += belt_inline_walk(cc, caller, n->stmts[i], max_nodes, budget);
  }
  if (n->args && !is_bad_ptr(n->args)) {
    for (i = 0; i < n->num_args; i++) inlined += belt_inline_walk(cc, caller, n->args[i], max_nodes, budget);
  }
  if (n->cases && !is_bad_ptr(n->cases)) {
    for (i = 0; i < n->num_cases; i++) inlined += belt_inline_walk(cc, caller, n->cases[i], max_nodes, budget);
  }

  if (n->kind != ND_CALL || !n->func_name[0]) return inlined;
  if (n->lhs && !(n->lhs->kind == ND_VAR && strcmp(n->lhs->name, n->func_name) == 0)) return inlined;
  Node *callee = belt_find_static_callee(n->func_name);
  if (!callee || callee == caller) return inlined;
  if (callee->num_params != n->num_args || callee->num_params > 6) return inlined;
  if (callee->func_type && callee->func_type->is_variadic) return inlined;

  Type *ret_ty = callee->func_type ? callee->func_type->ret : n->type;
  if (ret_ty && ret_ty->kind != TY_VOID && !belt_is_scalar_int_or_ptr(ret_ty)) return inlined;
  for (i = 0; i < callee->num_params; i++) {
    Type *pt = (callee->func_params && callee->func_params->types[i]) ? callee->func_params->types[i] : NULL;
    if (!belt_is_scalar_int_or_ptr(pt)) return inlined;
    if (!callee->func_params || !callee->func_params->syms[i]) return inlined;
    if (!n->args || !n->args[i]) return inlined;
  }

  int node_cnt = 0;
  int has_nested_ret = 0;
  if (!belt_check_inlineable_body(callee->body, &node_cnt, &has_nested_ret, 1)) return inlined;
  if (has_nested_ret || node_cnt > max_nodes || node_cnt > *budget) return inlined;

  BeltSymMap map;
  memset(&map, 0, sizeof(map));
  Node *arg_binds = NULL;
  for (i = 0; i < callee->num_params; i++) {
    Symbol *psym = callee->func_params->syms[i];
    Type *ptype = callee->func_params->types[i];
    Node *arg = n->args[i];
    if (arg->kind == ND_NUM && !belt_callee_writes_sym(callee->body, psym)) {
      long long cv = belt_cast_int_val(arg->int_val, ptype);
      map.old_syms[map.cnt] = psym;
      map.new_syms[map.cnt] = NULL;
      map.subst_expr[map.cnt] = belt_make_num_node(cc, cv, ptype, n->line);
      map.cnt++;
    } else {
      Symbol *ns = belt_new_local_sym(cc, caller, ptype, "inlp");
      map.old_syms[map.cnt] = psym;
      map.new_syms[map.cnt] = ns;
      map.subst_expr[map.cnt] = NULL;
      map.cnt++;

      Node *asn = node_new(cc, ND_ASSIGN, n->line);
      asn->lhs = belt_make_var_node(cc, ns, n->line);
      asn->rhs = belt_make_cast_node(cc, arg, ptype, n->line);
      asn->type = ptype;
      arg_binds = belt_chain_comma(cc, arg_binds, asn, ptype, n->line);
    }
  }
  if (!belt_collect_callee_locals(cc, caller, callee->body, &map)) return inlined;

  int ok = 1;
  Node *body_expr = belt_lower_block_to_expr(cc, callee->body, &map, ret_ty, n->line, &ok);
  if (!ok || !body_expr) return inlined;

  Node *combined = belt_chain_comma(cc, arg_binds, body_expr,
                                    (ret_ty && ret_ty->kind != TY_VOID) ? ret_ty : body_expr->type,
                                    n->line);
  unsigned long long sv_magic = n->magic;
  unsigned long long sv_aid = n->alloc_id;
  *n = *combined;
  n->magic = sv_magic;
  n->alloc_id = sv_aid;
  *budget -= node_cnt;
  return inlined + 1;
}

static void opt_inline_calls(Compiler *cc, Node *func) {
  int max_nodes = g_opt_size ? 16 : (g_opt_level >= 3 ? 110 : 60);
  int budget = g_opt_size ? 240 : 4000;
  int pass;
  for (pass = 0; pass < 3 && budget > 0; pass++) {
    if (belt_inline_walk(cc, func, func->body, max_nodes, &budget) == 0) break;
  }
}

/* ================================================================ */
/* G63: Constant Folding, Algebraic Simplification & Local SCCP     */
/* ================================================================ */

typedef struct {
  Symbol *sym;
  long long val;
} BeltConstEntry;

typedef struct {
  BeltConstEntry items[BELT_MAX_CONSTS];
  int cnt;
} BeltConstEnv;

static void belt_const_set(BeltConstEnv *env, Symbol *sym, long long val) {
  int i;
  for (i = 0; i < env->cnt; i++) {
    if (env->items[i].sym == sym) {
      env->items[i].val = val;
      return;
    }
  }
  if (env->cnt < BELT_MAX_CONSTS) {
    env->items[env->cnt].sym = sym;
    env->items[env->cnt].val = val;
    env->cnt++;
  }
}

static void belt_const_kill(BeltConstEnv *env, Symbol *sym) {
  int i;
  for (i = 0; i < env->cnt; i++) {
    if (env->items[i].sym == sym) {
      env->items[i] = env->items[--env->cnt];
      return;
    }
  }
}

static int belt_const_get(BeltConstEnv *env, Symbol *sym, long long *out) {
  int i;
  for (i = 0; i < env->cnt; i++) {
    if (env->items[i].sym == sym) {
      *out = env->items[i].val;
      return 1;
    }
  }
  return 0;
}

static int belt_pow2_log2(long long v) {
  int k = 0;
  if (v <= 1 || (v & (v - 1)) != 0) return -1;
  while (v > 1 && k < 31) {
    v >>= 1;
    k++;
  }
  return (v == 1) ? k : -1;
}

static void belt_replace_in_place(Node *dst, Node *src) {
  unsigned long long sv_magic = dst->magic;
  unsigned long long sv_aid = dst->alloc_id;
  *dst = *src;
  dst->magic = sv_magic;
  dst->alloc_id = sv_aid;
}

static void belt_fold_expr_node(Compiler *cc, Node *n) {
  int i;
  if (!n || is_bad_ptr(n) || n->magic != 0xC0FFEEBAD1234567ULL) return;

  belt_fold_expr_node(cc, n->lhs);
  belt_fold_expr_node(cc, n->rhs);
  belt_fold_expr_node(cc, n->cond);
  belt_fold_expr_node(cc, n->then_body);
  belt_fold_expr_node(cc, n->else_body);
  belt_fold_expr_node(cc, n->init);
  belt_fold_expr_node(cc, n->inc);
  belt_fold_expr_node(cc, n->body);
  belt_fold_expr_node(cc, n->case_body);
  belt_fold_expr_node(cc, n->default_case);
  if (n->stmts && !is_bad_ptr(n->stmts)) {
    for (i = 0; i < n->num_stmts; i++) belt_fold_expr_node(cc, n->stmts[i]);
  }
  if (n->args && !is_bad_ptr(n->args)) {
    for (i = 0; i < n->num_args; i++) belt_fold_expr_node(cc, n->args[i]);
  }
  if (n->cases && !is_bad_ptr(n->cases)) {
    for (i = 0; i < n->num_cases; i++) belt_fold_expr_node(cc, n->cases[i]);
  }

  /* Fold integer ND_CAST(ND_NUM) */
  if (n->kind == ND_CAST && n->lhs && n->lhs->kind == ND_NUM &&
      n->type && is_integer(n->type) &&
      n->lhs->type && is_integer(n->lhs->type)) {
    long long v = belt_cast_int_val(n->lhs->int_val, n->type);
    n->kind = ND_NUM;
    n->int_val = v;
    n->lhs = NULL;
    n->rhs = NULL;
    n->cast_type = NULL;
    return;
  }

  /* Fold unary on ND_NUM */
  if ((n->kind == ND_NEG || n->kind == ND_BNOT || n->kind == ND_LNOT) &&
      n->lhs && n->lhs->kind == ND_NUM &&
      n->type && is_integer(n->type) &&
      n->lhs->type && is_integer(n->lhs->type)) {
    long long v = n->lhs->int_val;
    long long r = 0;
    if (n->kind == ND_NEG) r = -(unsigned long long)v;
    else if (n->kind == ND_BNOT) r = ~v;
    else r = (v == 0) ? 1 : 0;
    n->kind = ND_NUM;
    n->int_val = belt_cast_int_val(r, n->type);
    n->lhs = NULL;
    n->rhs = NULL;
    return;
  }

  /* Fold binary integer ops on two ND_NUMs */
  if (n->lhs && n->rhs && n->lhs->kind == ND_NUM && n->rhs->kind == ND_NUM &&
      n->type && is_integer(n->type) &&
      n->lhs->type && is_integer(n->lhs->type) &&
      n->rhs->type && is_integer(n->rhs->type)) {
    long long a = n->lhs->int_val;
    long long b = n->rhs->int_val;
    unsigned long long ua = (unsigned long long)a;
    unsigned long long ub = (unsigned long long)b;
    int is_cmp = (n->kind == ND_EQ || n->kind == ND_NE || n->kind == ND_LT ||
                  n->kind == ND_LE || n->kind == ND_GT || n->kind == ND_GE);
    int width = is_cmp ? ((type_size(n->lhs->type) == 4 && type_size(n->rhs->type) == 4) ? 32 : 64)
                       : ((type_size(n->type) == 4) ? 32 : 64);
    int uns = (n->type && is_unsigned_type(n->type)) ||
              (n->lhs->type && is_unsigned_type(n->lhs->type)) ||
              (n->rhs->type && is_unsigned_type(n->rhs->type));
    long long res = 0;
    int ok = 1;
    if (width == 32 && uns) { ua = (unsigned int)ua; ub = (unsigned int)ub; }
    switch (n->kind) {
    case ND_ADD: res = (long long)(ua + ub); break;
    case ND_SUB: res = (long long)(ua - ub); break;
    case ND_MUL: res = (long long)(ua * ub); break;
    case ND_DIV:
      if (b == 0 || (!uns && a == (-9223372036854775807LL - 1LL) && b == -1)) ok = 0;
      else if (uns) res = (width == 32) ? (long long)((unsigned int)ua / (unsigned int)ub) : (long long)(ua / ub);
      else res = (width == 32) ? (long long)((int)a / (int)b) : (a / b);
      break;
    case ND_MOD:
      if (b == 0 || (!uns && a == (-9223372036854775807LL - 1LL) && b == -1)) ok = 0;
      else if (uns) res = (width == 32) ? (long long)((unsigned int)ua % (unsigned int)ub) : (long long)(ua % ub);
      else res = (width == 32) ? (long long)((int)a % (int)b) : (a % b);
      break;
    case ND_BAND: res = a & b; break;
    case ND_BOR:  res = a | b; break;
    case ND_BXOR: res = a ^ b; break;
    case ND_SHL:
      if (b < 0 || b >= width) ok = 0;
      else res = (width == 32) ? (long long)((unsigned int)a << (int)b) : (long long)(ua << (int)b);
      break;
    case ND_SHR:
      if (b < 0 || b >= width) ok = 0;
      else if (n->lhs->type && is_unsigned_type(n->lhs->type))
        res = (width == 32) ? (long long)((unsigned int)a >> (int)b) : (long long)(ua >> (int)b);
      else
        res = (width == 32) ? (long long)((int)a >> (int)b) : (a >> (int)b);
      break;
    case ND_EQ: res = (width == 32) ? ((unsigned int)ua == (unsigned int)ub) : (ua == ub); break;
    case ND_NE: res = (width == 32) ? ((unsigned int)ua != (unsigned int)ub) : (ua != ub); break;
    case ND_LT:
      if (uns) res = (width == 32) ? ((unsigned int)ua < (unsigned int)ub) : (ua < ub);
      else res = (width == 32) ? ((int)a < (int)b) : (a < b);
      break;
    case ND_LE:
      if (uns) res = (width == 32) ? ((unsigned int)ua <= (unsigned int)ub) : (ua <= ub);
      else res = (width == 32) ? ((int)a <= (int)b) : (a <= b);
      break;
    case ND_GT:
      if (uns) res = (width == 32) ? ((unsigned int)ua > (unsigned int)ub) : (ua > ub);
      else res = (width == 32) ? ((int)a > (int)b) : (a > b);
      break;
    case ND_GE:
      if (uns) res = (width == 32) ? ((unsigned int)ua >= (unsigned int)ub) : (ua >= ub);
      else res = (width == 32) ? ((int)a >= (int)b) : (a >= b);
      break;
    default: ok = 0; break;
    }
    if (ok) {
      n->kind = ND_NUM;
      n->int_val = belt_cast_int_val(res, n->type);
      n->lhs = NULL;
      n->rhs = NULL;
      return;
    }
  }

  /* Algebraic simplifications (strictly preserve side effects and types) */
  if (n->lhs && n->rhs && n->type && is_integer(n->type) && !n->type->is_volatile &&
      n->lhs->type && is_integer(n->lhs->type) && n->rhs->type && is_integer(n->rhs->type)) {
    int same_l = (type_size(n->type) == type_size(n->lhs->type) &&
                  is_unsigned_type(n->type) == is_unsigned_type(n->lhs->type));
    int same_r = (type_size(n->type) == type_size(n->rhs->type) &&
                  is_unsigned_type(n->type) == is_unsigned_type(n->rhs->type));
    if (n->kind == ND_ADD) {
      if (n->rhs->kind == ND_NUM && n->rhs->int_val == 0 && same_l) {
        belt_replace_in_place(n, n->lhs); return;
      }
      if (n->lhs->kind == ND_NUM && n->lhs->int_val == 0 && same_r) {
        belt_replace_in_place(n, n->rhs); return;
      }
    } else if (n->kind == ND_SUB) {
      if (n->rhs->kind == ND_NUM && n->rhs->int_val == 0 && same_l) {
        belt_replace_in_place(n, n->lhs); return;
      }
    } else if (n->kind == ND_MUL) {
      if (n->rhs->kind == ND_NUM && n->rhs->int_val == 1 && same_l) {
        belt_replace_in_place(n, n->lhs); return;
      }
      if (n->lhs->kind == ND_NUM && n->lhs->int_val == 1 && same_r) {
        belt_replace_in_place(n, n->rhs); return;
      }
      if (n->rhs->kind == ND_NUM && n->rhs->int_val == 0 && !belt_node_has_side_effects(n->lhs)) {
        n->kind = ND_NUM; n->int_val = 0; n->lhs = NULL; n->rhs = NULL; return;
      }
      if (n->lhs->kind == ND_NUM && n->lhs->int_val == 0 && !belt_node_has_side_effects(n->rhs)) {
        n->kind = ND_NUM; n->int_val = 0; n->lhs = NULL; n->rhs = NULL; return;
      }
      if (n->rhs->kind == ND_NUM && same_l) {
        int k = belt_pow2_log2(n->rhs->int_val);
        if (k >= 1 && k <= 30) {
          n->kind = ND_SHL;
          n->rhs->int_val = k;
          return;
        }
      }
    } else if (n->kind == ND_BOR || n->kind == ND_BXOR) {
      if (n->rhs->kind == ND_NUM && n->rhs->int_val == 0 && same_l) {
        belt_replace_in_place(n, n->lhs); return;
      }
      if (n->lhs->kind == ND_NUM && n->lhs->int_val == 0 && same_r) {
        belt_replace_in_place(n, n->rhs); return;
      }
    } else if (n->kind == ND_BAND) {
      if (n->rhs->kind == ND_NUM && n->rhs->int_val == 0 && !belt_node_has_side_effects(n->lhs)) {
        n->kind = ND_NUM; n->int_val = 0; n->lhs = NULL; n->rhs = NULL; return;
      }
      if (n->lhs->kind == ND_NUM && n->lhs->int_val == 0 && !belt_node_has_side_effects(n->rhs)) {
        n->kind = ND_NUM; n->int_val = 0; n->lhs = NULL; n->rhs = NULL; return;
      }
    } else if (n->kind == ND_SHL || n->kind == ND_SHR) {
      if (n->rhs->kind == ND_NUM && n->rhs->int_val == 0 && same_l) {
        belt_replace_in_place(n, n->lhs); return;
      }
    } else if (n->kind == ND_DIV && is_unsigned_type(n->type) && is_unsigned_type(n->lhs->type) &&
               n->rhs->kind == ND_NUM) {
      int k = belt_pow2_log2(n->rhs->int_val);
      if (k >= 1 && k <= 30) {
        n->kind = ND_SHR;
        n->rhs->int_val = k;
        return;
      }
    } else if (n->kind == ND_MOD && is_unsigned_type(n->type) && is_unsigned_type(n->lhs->type) &&
               n->rhs->kind == ND_NUM) {
      int k = belt_pow2_log2(n->rhs->int_val);
      if (k >= 1 && k <= 30) {
        n->kind = ND_BAND;
        n->rhs->int_val = n->rhs->int_val - 1;
        return;
      }
    }
  }
}

static void belt_sccp_expr_prop(Compiler *cc, Node *n, BeltConstEnv *env, Symbol **addr_taken, int num_at, int in_lvalue) {
  int i;
  if (!n || is_bad_ptr(n) || n->magic != 0xC0FFEEBAD1234567ULL) return;

  if (n->kind == ND_VAR && !in_lvalue && n->sym &&
      n->sym->is_local && !n->sym->is_global && !n->sym->is_tls &&
      !belt_sym_in_list(n->sym, addr_taken, num_at) &&
      n->type && is_integer(n->type) && !n->type->is_volatile &&
      (!n->sym->type || !n->sym->type->is_volatile)) {
    long long cv = 0;
    if (belt_const_get(env, n->sym, &cv)) {
      n->kind = ND_NUM;
      n->int_val = belt_cast_int_val(cv, n->type);
      n->sym = NULL;
      return;
    }
  }

  if (n->kind == ND_ASSIGN) {
    belt_sccp_expr_prop(cc, n->rhs, env, addr_taken, num_at, 0);
    if (g_opt_sccp_licm && n->rhs) {
      belt_fold_expr_node(cc, n->rhs);
    }
    if (n->lhs && n->lhs->kind == ND_VAR && n->lhs->sym) {
      Symbol *s = n->lhs->sym;
      if (s->is_local && !s->is_global && !s->is_tls &&
          !belt_sym_in_list(s, addr_taken, num_at) &&
          n->lhs->type && is_integer(n->lhs->type) && !n->lhs->type->is_volatile &&
          n->rhs && n->rhs->kind == ND_NUM) {
        belt_const_set(env, s, belt_cast_int_val(n->rhs->int_val, n->lhs->type));
      } else {
        belt_const_kill(env, s);
      }
    } else {
      belt_sccp_expr_prop(cc, n->lhs, env, addr_taken, num_at, 1);
    }
    return;
  }

  if (n->kind == ND_COMPOUND_ASSIGN || n->kind == ND_PRE_INC || n->kind == ND_PRE_DEC ||
      n->kind == ND_POST_INC || n->kind == ND_POST_DEC) {
    belt_sccp_expr_prop(cc, n->rhs, env, addr_taken, num_at, 0);
    if (n->lhs && n->lhs->kind == ND_VAR && n->lhs->sym) {
      belt_const_kill(env, n->lhs->sym);
    } else {
      belt_sccp_expr_prop(cc, n->lhs, env, addr_taken, num_at, 1);
    }
    return;
  }

  if (n->kind == ND_LAND || n->kind == ND_LOR || n->kind == ND_TERNARY) {
    belt_sccp_expr_prop(cc, n->cond ? n->cond : n->lhs, env, addr_taken, num_at, 0);
    env->cnt = 0; /* conservative across conditional short-circuit evaluation */
    return;
  }

  if (n->kind == ND_CALL) {
    int any_se = belt_node_has_side_effects(n->lhs);
    if (!any_se && n->args && !is_bad_ptr(n->args)) {
      for (i = 0; i < n->num_args; i++) {
        if (belt_node_has_side_effects(n->args[i])) { any_se = 1; break; }
      }
    }
    if (any_se) {
      env->cnt = 0;
      return;
    }
    belt_sccp_expr_prop(cc, n->lhs, env, addr_taken, num_at, 0);
    if (n->args && !is_bad_ptr(n->args)) {
      for (i = 0; i < n->num_args; i++) belt_sccp_expr_prop(cc, n->args[i], env, addr_taken, num_at, 0);
    }
    return;
  }

  belt_sccp_expr_prop(cc, n->lhs, env, addr_taken, num_at, in_lvalue);
  belt_sccp_expr_prop(cc, n->rhs, env, addr_taken, num_at, in_lvalue);
  if (n->args && !is_bad_ptr(n->args)) {
    for (i = 0; i < n->num_args; i++) belt_sccp_expr_prop(cc, n->args[i], env, addr_taken, num_at, 0);
  }
}

static void belt_sccp_stmt_prop(Compiler *cc, Node *n, BeltConstEnv *env, Symbol **addr_taken, int num_at) {
  int i;
  if (!n || is_bad_ptr(n) || n->magic != 0xC0FFEEBAD1234567ULL) return;
  if (n->kind == ND_BLOCK) {
    if (node_has_label(n)) {
      env->cnt = 0;
      return;
    }
    if (n->stmts && !is_bad_ptr(n->stmts)) {
      for (i = 0; i < n->num_stmts; i++) {
        belt_sccp_stmt_prop(cc, n->stmts[i], env, addr_taken, num_at);
      }
    }
    return;
  }
  if (n->kind == ND_LABEL || n->kind == ND_CASE || n->kind == ND_DEFAULT ||
      n->kind == ND_WHILE || n->kind == ND_FOR || n->kind == ND_DO_WHILE ||
      n->kind == ND_SWITCH || n->kind == ND_ASM) {
    env->cnt = 0;
    return;
  }
  if (n->kind == ND_IF) {
    belt_sccp_expr_prop(cc, n->cond, env, addr_taken, num_at, 0);
    BeltConstEnv saved = *env;
    belt_sccp_stmt_prop(cc, n->then_body, env, addr_taken, num_at);
    *env = saved;
    belt_sccp_stmt_prop(cc, n->else_body, env, addr_taken, num_at);
    env->cnt = 0;
    return;
  }
  if (n->kind == ND_RETURN) {
    belt_sccp_expr_prop(cc, n->lhs, env, addr_taken, num_at, 0);
    env->cnt = 0;
    return;
  }
  belt_sccp_expr_prop(cc, n, env, addr_taken, num_at, 0);
}

static void opt_sccp_fold(Compiler *cc, Node *func, Symbol **addr_taken, int num_at) {
  BeltConstEnv env;
  env.cnt = 0;
  belt_sccp_stmt_prop(cc, func->body, &env, addr_taken, num_at);
  belt_fold_expr_node(cc, func->body);
  if (g_opt_sccp_licm) {
    env.cnt = 0;
    belt_sccp_stmt_prop(cc, func->body, &env, addr_taken, num_at);
    belt_fold_expr_node(cc, func->body);
  }
}

/* ================================================================ */
/* G62: Dead Code Elimination                                       */
/* ================================================================ */

static void opt_dce(Compiler *cc, Node *n) {
  int i;
  if (!n || is_bad_ptr(n) || n->magic != 0xC0FFEEBAD1234567ULL) return;
  if (n->kind == ND_BLOCK && n->stmts && !is_bad_ptr(n->stmts)) {
    int dead = 0;
    int w = 0;
    for (i = 0; i < n->num_stmts; i++) {
      Node *s = n->stmts[i];
      if (!s) continue;
      if (dead) {
        if (s->kind == ND_LABEL || s->kind == ND_CASE || s->kind == ND_DEFAULT || node_has_label(s)) {
          dead = 0;
        } else {
          continue;
        }
      }
      opt_dce(cc, s);
      if (s->kind == ND_BLOCK && s->num_stmts == 0) continue;
      n->stmts[w++] = s;
      if (s->kind == ND_RETURN || s->kind == ND_BREAK || s->kind == ND_CONTINUE || s->kind == ND_GOTO) {
        dead = 1;
      }
    }
    n->num_stmts = w;
    return;
  }
  opt_dce(cc, n->lhs);
  opt_dce(cc, n->rhs);
  opt_dce(cc, n->cond);
  opt_dce(cc, n->then_body);
  opt_dce(cc, n->else_body);
  opt_dce(cc, n->init);
  opt_dce(cc, n->inc);
  opt_dce(cc, n->body);
  opt_dce(cc, n->case_body);
  opt_dce(cc, n->default_case);
  if (n->cases && !is_bad_ptr(n->cases)) {
    for (i = 0; i < n->num_cases; i++) opt_dce(cc, n->cases[i]);
  }
  if (n->kind == ND_IF && n->cond && n->cond->kind == ND_NUM) {
    if (n->cond->int_val == 0 && (!n->then_body || !node_has_label(n->then_body))) {
      if (n->else_body) belt_replace_in_place(n, n->else_body);
      else { n->kind = ND_BLOCK; n->num_stmts = 0; n->stmts = (Node **)cc_alloc(cc, sizeof(Node *)); }
    } else if (n->cond->int_val != 0 && (!n->else_body || !node_has_label(n->else_body))) {
      if (n->then_body) belt_replace_in_place(n, n->then_body);
      else { n->kind = ND_BLOCK; n->num_stmts = 0; n->stmts = (Node **)cc_alloc(cc, sizeof(Node *)); }
    }
  } else if (n->kind == ND_WHILE && n->cond && n->cond->kind == ND_NUM && n->cond->int_val == 0) {
    if (!n->body || !node_has_label(n->body)) {
      n->kind = ND_BLOCK;
      n->num_stmts = 0;
      n->stmts = (Node **)cc_alloc(cc, sizeof(Node *));
    }
  }
}

/* ================================================================ */
/* Shared Helpers for G64 (CSE) & G66 (LICM)                        */
/* ================================================================ */

static void belt_collect_written_syms(Node *n, Symbol **out, int *cnt) {
  int i;
  if (!n || is_bad_ptr(n) || n->magic != 0xC0FFEEBAD1234567ULL) return;
  if ((n->kind == ND_ASSIGN || n->kind == ND_COMPOUND_ASSIGN ||
       n->kind == ND_PRE_INC || n->kind == ND_PRE_DEC ||
       n->kind == ND_POST_INC || n->kind == ND_POST_DEC) &&
      n->lhs && n->lhs->kind == ND_VAR && n->lhs->sym) {
    if (!belt_sym_in_list(n->lhs->sym, out, *cnt) && *cnt < BELT_MAX_WRITTEN) {
      out[(*cnt)++] = n->lhs->sym;
    }
  }
  if (n->kind == ND_ASM) {
    /* Force conservative invalidation */
    if (*cnt < BELT_MAX_WRITTEN) out[(*cnt)++] = NULL;
  }
  belt_collect_written_syms(n->lhs, out, cnt);
  belt_collect_written_syms(n->rhs, out, cnt);
  belt_collect_written_syms(n->cond, out, cnt);
  belt_collect_written_syms(n->then_body, out, cnt);
  belt_collect_written_syms(n->else_body, out, cnt);
  belt_collect_written_syms(n->init, out, cnt);
  belt_collect_written_syms(n->inc, out, cnt);
  belt_collect_written_syms(n->body, out, cnt);
  belt_collect_written_syms(n->case_body, out, cnt);
  belt_collect_written_syms(n->default_case, out, cnt);
  if (n->stmts && !is_bad_ptr(n->stmts)) {
    for (i = 0; i < n->num_stmts; i++) belt_collect_written_syms(n->stmts[i], out, cnt);
  }
  if (n->args && !is_bad_ptr(n->args)) {
    for (i = 0; i < n->num_args; i++) belt_collect_written_syms(n->args[i], out, cnt);
  }
  if (n->cases && !is_bad_ptr(n->cases)) {
    for (i = 0; i < n->num_cases; i++) belt_collect_written_syms(n->cases[i], out, cnt);
  }
}

static int belt_expr_is_pure_int(Node *n, Symbol **addr_taken, int num_at, Symbol **written, int num_w) {
  if (!n || is_bad_ptr(n) || n->magic != 0xC0FFEEBAD1234567ULL) return 0;
  if (!n->type || !is_integer(n->type) || n->type->is_volatile) return 0;
  if (n->kind == ND_NUM) return 1;
  if (n->kind == ND_VAR) {
    if (!n->sym || !n->sym->is_local || n->sym->is_global || n->sym->is_tls) return 0;
    if (n->sym->type && n->sym->type->is_volatile) return 0;
    if (belt_sym_in_list(n->sym, addr_taken, num_at)) return 0;
    if (written && belt_sym_in_list(n->sym, written, num_w)) return 0;
    return 1;
  }
  if (n->kind == ND_CAST) {
    return belt_expr_is_pure_int(n->lhs, addr_taken, num_at, written, num_w);
  }
  if (n->kind == ND_ADD || n->kind == ND_SUB || n->kind == ND_MUL ||
      n->kind == ND_BAND || n->kind == ND_BOR || n->kind == ND_BXOR ||
      n->kind == ND_SHL || n->kind == ND_SHR) {
    return belt_expr_is_pure_int(n->lhs, addr_taken, num_at, written, num_w) &&
           belt_expr_is_pure_int(n->rhs, addr_taken, num_at, written, num_w);
  }
  return 0;
}

static int belt_expr_has_var(Node *n) {
  if (!n || is_bad_ptr(n) || n->magic != 0xC0FFEEBAD1234567ULL) return 0;
  if (n->kind == ND_VAR) return 1;
  return belt_expr_has_var(n->lhs) || belt_expr_has_var(n->rhs);
}

static int belt_expr_equal(Node *a, Node *b) {
  if (a == b) return 1;
  if (!a || !b || a->kind != b->kind) return 0;
  if (!a->type || !b->type) return 0;
  if (type_size(a->type) != type_size(b->type) ||
      is_unsigned_type(a->type) != is_unsigned_type(b->type)) return 0;
  if (a->kind == ND_NUM) return a->int_val == b->int_val;
  if (a->kind == ND_VAR) return a->sym && b->sym && a->sym == b->sym;
  if (a->kind == ND_CAST) return belt_expr_equal(a->lhs, b->lhs);
  return belt_expr_equal(a->lhs, b->lhs) && belt_expr_equal(a->rhs, b->rhs);
}

static int belt_count_expr_occ(Node *root, Node *target) {
  int i, c = 0;
  if (!root || is_bad_ptr(root) || root->magic != 0xC0FFEEBAD1234567ULL) return 0;
  if (root != target && root->kind == target->kind && belt_expr_equal(root, target)) return 1;
  if (root == target) return 1;
  c += belt_count_expr_occ(root->lhs, target);
  c += belt_count_expr_occ(root->rhs, target);
  c += belt_count_expr_occ(root->cond, target);
  c += belt_count_expr_occ(root->then_body, target);
  c += belt_count_expr_occ(root->else_body, target);
  if (root->args && !is_bad_ptr(root->args)) {
    for (i = 0; i < root->num_args; i++) c += belt_count_expr_occ(root->args[i], target);
  }
  return c;
}

static void belt_replace_expr_occ(Compiler *cc, Node *root, Node *target_clone, Symbol *tmp_sym) {
  int i;
  if (!root || is_bad_ptr(root) || root->magic != 0xC0FFEEBAD1234567ULL) return;
  if (belt_expr_equal(root, target_clone)) {
    Node *v = belt_make_var_node(cc, tmp_sym, root->line);
    v->type = root->type;
    belt_replace_in_place(root, v);
    return;
  }
  belt_replace_expr_occ(cc, root->lhs, target_clone, tmp_sym);
  belt_replace_expr_occ(cc, root->rhs, target_clone, tmp_sym);
  belt_replace_expr_occ(cc, root->cond, target_clone, tmp_sym);
  belt_replace_expr_occ(cc, root->then_body, target_clone, tmp_sym);
  belt_replace_expr_occ(cc, root->else_body, target_clone, tmp_sym);
  if (root->stmts && !is_bad_ptr(root->stmts)) {
    for (i = 0; i < root->num_stmts; i++) belt_replace_expr_occ(cc, root->stmts[i], target_clone, tmp_sym);
  }
  if (root->args && !is_bad_ptr(root->args)) {
    for (i = 0; i < root->num_args; i++) belt_replace_expr_occ(cc, root->args[i], target_clone, tmp_sym);
  }
}

/* ================================================================ */
/* G64: Local Common Subexpression Elimination (Within Statements)  */
/* ================================================================ */

static Node *belt_find_dup_pure_expr(Node *stmt, Node *n, Symbol **addr_taken, int num_at, Symbol **written, int num_w) {
  int i;
  if (!n || is_bad_ptr(n) || n->magic != 0xC0FFEEBAD1234567ULL) return NULL;
  if ((n->kind == ND_ADD || n->kind == ND_SUB || n->kind == ND_MUL ||
       n->kind == ND_SHL || n->kind == ND_SHR) &&
      belt_expr_is_pure_int(n, addr_taken, num_at, written, num_w) &&
      belt_expr_has_var(n)) {
    if (belt_count_expr_occ(stmt, n) >= 2) return n;
  }
  Node *r = belt_find_dup_pure_expr(stmt, n->lhs, addr_taken, num_at, written, num_w);
  if (r) return r;
  r = belt_find_dup_pure_expr(stmt, n->rhs, addr_taken, num_at, written, num_w);
  if (r) return r;
  r = belt_find_dup_pure_expr(stmt, n->cond, addr_taken, num_at, written, num_w);
  if (r) return r;
  if (n->args && !is_bad_ptr(n->args)) {
    for (i = 0; i < n->num_args; i++) {
      r = belt_find_dup_pure_expr(stmt, n->args[i], addr_taken, num_at, written, num_w);
      if (r) return r;
    }
  }
  return NULL;
}

static void belt_cse_block(Compiler *cc, Node *func, Node *blk, Symbol **addr_taken, int num_at) {
  int i, pass;
  if (!blk || is_bad_ptr(blk) || blk->magic != 0xC0FFEEBAD1234567ULL) return;
  if (blk->kind != ND_BLOCK || !blk->stmts || is_bad_ptr(blk->stmts)) {
    belt_cse_block(cc, func, blk->then_body, addr_taken, num_at);
    belt_cse_block(cc, func, blk->else_body, addr_taken, num_at);
    belt_cse_block(cc, func, blk->body, addr_taken, num_at);
    belt_cse_block(cc, func, blk->case_body, addr_taken, num_at);
    belt_cse_block(cc, func, blk->default_case, addr_taken, num_at);
    if (blk->cases && !is_bad_ptr(blk->cases)) {
      for (i = 0; i < blk->num_cases; i++) belt_cse_block(cc, func, blk->cases[i], addr_taken, num_at);
    }
    return;
  }
  for (i = 0; i < blk->num_stmts; i++) {
    Node *s = blk->stmts[i];
    if (!s || is_bad_ptr(s)) continue;
    if (s->kind == ND_BLOCK || s->kind == ND_IF || s->kind == ND_WHILE ||
        s->kind == ND_FOR || s->kind == ND_DO_WHILE || s->kind == ND_SWITCH) {
      belt_cse_block(cc, func, s, addr_taken, num_at);
      continue;
    }
    if (s->kind == ND_LABEL || s->kind == ND_CASE || s->kind == ND_DEFAULT || s->kind == ND_ASM) continue;

    /* Pure repeated expression within single non-aliasing statement */
    Symbol *written[BELT_MAX_WRITTEN];
    int num_w = 0;
    belt_collect_written_syms(s, written, &num_w);
    int blocked_asm = 0;
    { int w; for (w = 0; w < num_w; w++) if (!written[w]) blocked_asm = 1; }
    if (blocked_asm) continue;

    for (pass = 0; pass < 3; pass++) {
      Node *dup = belt_find_dup_pure_expr(s, s, addr_taken, num_at, written, num_w);
      if (!dup) break;
      BeltSymMap empty_map;
      memset(&empty_map, 0, sizeof(empty_map));
      Node *cloned = belt_clone_node(cc, dup, &empty_map, s->line);
      Symbol *tmp = belt_new_local_sym(cc, func, dup->type, "cse");
      Node *asn = node_new(cc, ND_ASSIGN, s->line);
      asn->lhs = belt_make_var_node(cc, tmp, s->line);
      asn->rhs = cloned;
      asn->type = dup->type;

      belt_replace_expr_occ(cc, s, cloned, tmp);

      Node *wrap = node_new(cc, ND_BLOCK, s->line);
      wrap->stmts = (Node **)cc_alloc(cc, sizeof(Node *) * 2);
      wrap->stmts[0] = asn;
      wrap->stmts[1] = node_new(cc, s->kind, s->line);
      *wrap->stmts[1] = *s;
      wrap->stmts[1]->magic = 0xC0FFEEBAD1234567ULL;
      wrap->num_stmts = 2;
      belt_replace_in_place(s, wrap);
      s = wrap->stmts[1];
    }
  }
}

/* ================================================================ */
/* G66: Loop-Invariant Code Motion (Pure Non-Trapping Integer Ops)  */
/*      + DYNAMIS D1: Pointer Row-Base Reassociation & Hoisting     */
/* ================================================================ */

extern int g_opt_licm_row_hoist;

static int belt_is_pure_ptr_var(Node *p, Symbol **addr_taken, int num_at, Symbol **written, int num_w) {
  if (!p || is_bad_ptr(p) || p->magic != 0xC0FFEEBAD1234567ULL) return 0;
  if (p->kind != ND_VAR || !p->sym) return 0;
  if (!p->sym->is_local || p->sym->is_global || p->sym->is_tls) return 0;
  if (!p->type || p->type->kind != TY_PTR || p->type->is_volatile) return 0;
  if (p->sym->type && (p->sym->type->kind != TY_PTR || p->sym->type->is_volatile)) return 0;
  if (belt_sym_in_list(p->sym, addr_taken, num_at)) return 0;
  if (written && belt_sym_in_list(p->sym, written, num_w)) return 0;
  return 1;
}

static int belt_idx_reassoc_safe(Node *idx) {
  if (!idx || is_bad_ptr(idx) || idx->magic != 0xC0FFEEBAD1234567ULL) return 0;
  if (idx->kind != ND_ADD || !idx->lhs || !idx->rhs) return 0;
  if (!idx->type || !is_integer(idx->type) || idx->type->is_volatile) return 0;
  int sz = (int)type_size(idx->type);
  int uns = is_unsigned_type(idx->type);
  if (sz < 4 || (uns && sz < 8)) return 0; /* Never reassociate 32-bit or narrower unsigned wrap */
  if (!idx->lhs->type || !idx->rhs->type ||
      !is_integer(idx->lhs->type) || !is_integer(idx->rhs->type)) return 0;
  if (type_size(idx->lhs->type) != sz || type_size(idx->rhs->type) != sz) return 0;
  if (is_unsigned_type(idx->lhs->type) != uns || is_unsigned_type(idx->rhs->type) != uns) return 0;
  return 1;
}

static int belt_match_row_add(Node *n, Symbol **addr_taken, int num_at, Symbol **written, int num_w,
                              Node **ptr_out, Node **inv_out, Node **var_out) {
  if (!n || is_bad_ptr(n) || n->magic != 0xC0FFEEBAD1234567ULL) return 0;
  if (n->kind != ND_ADD || !n->lhs || !n->rhs) return 0;
  Node *ptr = NULL, *idx = NULL;
  if (belt_is_pure_ptr_var(n->lhs, addr_taken, num_at, written, num_w)) {
    ptr = n->lhs; idx = n->rhs;
  } else if (belt_is_pure_ptr_var(n->rhs, addr_taken, num_at, written, num_w)) {
    ptr = n->rhs; idx = n->lhs;
  } else {
    return 0;
  }
  /* Case A: ptr + (inv + var) -> (ptr + inv) + var */
  if (belt_idx_reassoc_safe(idx)) {
    int l_inv = belt_expr_is_pure_int(idx->lhs, addr_taken, num_at, written, num_w) && belt_expr_has_var(idx->lhs);
    int r_inv = belt_expr_is_pure_int(idx->rhs, addr_taken, num_at, written, num_w) && belt_expr_has_var(idx->rhs);
    if (l_inv && !belt_expr_is_pure_int(idx->rhs, addr_taken, num_at, written, num_w)) {
      *ptr_out = ptr; *inv_out = idx->lhs; *var_out = idx->rhs; return 1;
    }
    if (r_inv && !belt_expr_is_pure_int(idx->lhs, addr_taken, num_at, written, num_w)) {
      *ptr_out = ptr; *inv_out = idx->rhs; *var_out = idx->lhs; return 1;
    }
  }
  /* Case B: pure ptr + inv -> hoisted row pointer */
  if (belt_expr_is_pure_int(idx, addr_taken, num_at, written, num_w) && belt_expr_has_var(idx)) {
    *ptr_out = ptr; *inv_out = idx; *var_out = NULL; return 2;
  }
  return 0;
}

static int belt_find_row_cand(Node *n, Symbol **addr_taken, int num_at, Symbol **written, int num_w,
                              Node **ptr_out, Node **inv_out, int *kind_out) {
  int i;
  Node *v_dummy = NULL;
  if (!n || is_bad_ptr(n) || n->magic != 0xC0FFEEBAD1234567ULL) return 0;
  int mk = belt_match_row_add(n, addr_taken, num_at, written, num_w, ptr_out, inv_out, &v_dummy);
  if (mk > 0) { *kind_out = mk; return 1; }
  if (belt_find_row_cand(n->lhs, addr_taken, num_at, written, num_w, ptr_out, inv_out, kind_out)) return 1;
  if (belt_find_row_cand(n->rhs, addr_taken, num_at, written, num_w, ptr_out, inv_out, kind_out)) return 1;
  if (belt_find_row_cand(n->cond, addr_taken, num_at, written, num_w, ptr_out, inv_out, kind_out)) return 1;
  if (belt_find_row_cand(n->then_body, addr_taken, num_at, written, num_w, ptr_out, inv_out, kind_out)) return 1;
  if (belt_find_row_cand(n->else_body, addr_taken, num_at, written, num_w, ptr_out, inv_out, kind_out)) return 1;
  if (n->stmts && !is_bad_ptr(n->stmts)) {
    for (i = 0; i < n->num_stmts; i++) {
      if (belt_find_row_cand(n->stmts[i], addr_taken, num_at, written, num_w, ptr_out, inv_out, kind_out)) return 1;
    }
  }
  if (n->args && !is_bad_ptr(n->args)) {
    for (i = 0; i < n->num_args; i++) {
      if (belt_find_row_cand(n->args[i], addr_taken, num_at, written, num_w, ptr_out, inv_out, kind_out)) return 1;
    }
  }
  return 0;
}

static void belt_rewrite_row_occ(Compiler *cc, Node *n, Symbol *ptr_sym, Node *inv_clone,
                                 Symbol *row_sym, Symbol **addr_taken, int num_at,
                                 Symbol **written, int num_w) {
  int i;
  if (!n || is_bad_ptr(n) || n->magic != 0xC0FFEEBAD1234567ULL) return;
  Node *p = NULL, *inv = NULL, *var = NULL;
  int mk = belt_match_row_add(n, addr_taken, num_at, written, num_w, &p, &inv, &var);
  if (mk > 0 && p && p->sym == ptr_sym && belt_expr_equal(inv, inv_clone)) {
    if (mk == 1 && var) {
      n->lhs = belt_make_var_node(cc, row_sym, n->line);
      n->rhs = var;
      n->type = p->type;
      belt_rewrite_row_occ(cc, n->rhs, ptr_sym, inv_clone, row_sym, addr_taken, num_at, written, num_w);
      return;
    } else if (mk == 2) {
      Node *rv = belt_make_var_node(cc, row_sym, n->line);
      rv->type = p->type;
      belt_replace_in_place(n, rv);
      return;
    }
  }
  belt_rewrite_row_occ(cc, n->lhs, ptr_sym, inv_clone, row_sym, addr_taken, num_at, written, num_w);
  belt_rewrite_row_occ(cc, n->rhs, ptr_sym, inv_clone, row_sym, addr_taken, num_at, written, num_w);
  belt_rewrite_row_occ(cc, n->cond, ptr_sym, inv_clone, row_sym, addr_taken, num_at, written, num_w);
  belt_rewrite_row_occ(cc, n->then_body, ptr_sym, inv_clone, row_sym, addr_taken, num_at, written, num_w);
  belt_rewrite_row_occ(cc, n->else_body, ptr_sym, inv_clone, row_sym, addr_taken, num_at, written, num_w);
  if (n->stmts && !is_bad_ptr(n->stmts)) {
    for (i = 0; i < n->num_stmts; i++) {
      belt_rewrite_row_occ(cc, n->stmts[i], ptr_sym, inv_clone, row_sym, addr_taken, num_at, written, num_w);
    }
  }
  if (n->args && !is_bad_ptr(n->args)) {
    for (i = 0; i < n->num_args; i++) {
      belt_rewrite_row_occ(cc, n->args[i], ptr_sym, inv_clone, row_sym, addr_taken, num_at, written, num_w);
    }
  }
}

static Node *belt_find_licm_cand(Node *n, Symbol **addr_taken, int num_at, Symbol **written, int num_w) {
  int i;
  if (!n || is_bad_ptr(n) || n->magic != 0xC0FFEEBAD1234567ULL) return NULL;
  if ((n->kind == ND_MUL || n->kind == ND_ADD || n->kind == ND_SUB ||
       n->kind == ND_SHL || n->kind == ND_SHR) &&
      belt_expr_is_pure_int(n, addr_taken, num_at, written, num_w) &&
      belt_expr_has_var(n) &&
      !((n->kind != ND_MUL || !g_opt_licm_row_hoist) &&
        n->rhs && n->rhs->kind == ND_NUM && n->lhs && n->lhs->kind == ND_VAR)) {
    return n;
  }
  Node *r = belt_find_licm_cand(n->lhs, addr_taken, num_at, written, num_w);
  if (r) return r;
  r = belt_find_licm_cand(n->rhs, addr_taken, num_at, written, num_w);
  if (r) return r;
  r = belt_find_licm_cand(n->cond, addr_taken, num_at, written, num_w);
  if (r) return r;
  r = belt_find_licm_cand(n->then_body, addr_taken, num_at, written, num_w);
  if (r) return r;
  r = belt_find_licm_cand(n->else_body, addr_taken, num_at, written, num_w);
  if (r) return r;
  if (n->stmts && !is_bad_ptr(n->stmts)) {
    for (i = 0; i < n->num_stmts; i++) {
      r = belt_find_licm_cand(n->stmts[i], addr_taken, num_at, written, num_w);
      if (r) return r;
    }
  }
  if (n->args && !is_bad_ptr(n->args)) {
    for (i = 0; i < n->num_args; i++) {
      r = belt_find_licm_cand(n->args[i], addr_taken, num_at, written, num_w);
      if (r) return r;
    }
  }
  return NULL;
}

static int belt_has_nested_branch_or_asm(Node *n) {
  int i;
  if (!n || is_bad_ptr(n) || n->magic != 0xC0FFEEBAD1234567ULL) return 0;
  if (n->kind == ND_GOTO || n->kind == ND_GOTO_COMPUTED || n->kind == ND_LABEL || n->kind == ND_ASM) {
    return 1;
  }
  if (belt_has_nested_branch_or_asm(n->lhs) || belt_has_nested_branch_or_asm(n->rhs) ||
      belt_has_nested_branch_or_asm(n->cond) || belt_has_nested_branch_or_asm(n->then_body) ||
      belt_has_nested_branch_or_asm(n->else_body) || belt_has_nested_branch_or_asm(n->init) ||
      belt_has_nested_branch_or_asm(n->inc) || belt_has_nested_branch_or_asm(n->body)) return 1;
  if (n->stmts && !is_bad_ptr(n->stmts)) {
    for (i = 0; i < n->num_stmts; i++) {
      if (belt_has_nested_branch_or_asm(n->stmts[i])) return 1;
    }
  }
  return 0;
}

static void opt_licm_walk(Compiler *cc, Node *func, Node *n, Symbol **addr_taken, int num_at) {
  int i;
  if (!n || is_bad_ptr(n) || n->magic != 0xC0FFEEBAD1234567ULL) return;
  if (n->kind == ND_FOR || n->kind == ND_WHILE) {
    /* Recurse innermost loops first */
    opt_licm_walk(cc, func, n->body, addr_taken, num_at);
    if (!belt_has_nested_branch_or_asm(n)) {
      Symbol *written[BELT_MAX_WRITTEN];
      int num_w = 0;
      belt_collect_written_syms(n->cond, written, &num_w);
      belt_collect_written_syms(n->inc, written, &num_w);
      belt_collect_written_syms(n->body, written, &num_w);
      int has_asm = 0;
      { int w; for (w = 0; w < num_w; w++) if (!written[w]) has_asm = 1; }
      if (!has_asm) {
        Node *hoist[16];
        Symbol *hoist_tmp[16];
        int nh = 0;
        int iter;
        BeltSymMap empty_map;
        memset(&empty_map, 0, sizeof(empty_map));
        if (g_opt_licm_row_hoist) {
          for (iter = 0; iter < 8 && nh < 12; iter++) {
            Node *r_ptr = NULL, *r_inv = NULL;
            int r_kind = 0;
            if (!belt_find_row_cand(n->body, addr_taken, num_at, written, num_w, &r_ptr, &r_inv, &r_kind)) break;
            Node *ptr_cl = belt_make_var_node(cc, r_ptr->sym, n->line);
            ptr_cl->type = r_ptr->type;
            Node *inv_cl = belt_clone_node(cc, r_inv, &empty_map, n->line);
            Node *add_cl = node_new(cc, ND_ADD, n->line);
            add_cl->lhs = ptr_cl;
            add_cl->rhs = inv_cl;
            add_cl->type = r_ptr->type;
            Symbol *tmp = belt_new_local_sym(cc, func, r_ptr->type, "row");
            Node *asn = node_new(cc, ND_ASSIGN, n->line);
            asn->lhs = belt_make_var_node(cc, tmp, n->line);
            asn->rhs = add_cl;
            asn->type = r_ptr->type;
            belt_rewrite_row_occ(cc, n->body, r_ptr->sym, inv_cl, tmp, addr_taken, num_at, written, num_w);
            if (num_w < BELT_MAX_WRITTEN) written[num_w++] = tmp;
            hoist[nh] = asn;
            hoist_tmp[nh] = tmp;
            nh++;
          }
        }
        for (iter = 0; iter < 6 && nh < 16; iter++) {
          Node *cand = belt_find_licm_cand(n->body, addr_taken, num_at, written, num_w);
          if (!cand) break;
          Node *cloned = belt_clone_node(cc, cand, &empty_map, n->line);
          Symbol *tmp = belt_new_local_sym(cc, func, cand->type, "licm");
          Node *asn = node_new(cc, ND_ASSIGN, n->line);
          asn->lhs = belt_make_var_node(cc, tmp, n->line);
          asn->rhs = cloned;
          asn->type = cand->type;
          belt_replace_expr_occ(cc, n->body, cloned, tmp);
          if (num_w < BELT_MAX_WRITTEN) written[num_w++] = tmp;
          hoist[nh] = asn;
          hoist_tmp[nh] = tmp;
          nh++;
          (void)hoist_tmp;
        }
        if (nh > 0) {
          Node *loop_copy = node_new(cc, n->kind, n->line);
          unsigned long long lm = loop_copy->magic, la = loop_copy->alloc_id;
          *loop_copy = *n;
          loop_copy->magic = lm;
          loop_copy->alloc_id = la;
          Node *init_part = loop_copy->init;
          if (n->kind == ND_FOR && init_part) {
            /* Keep loop->init before hoisted invars so loop->init variables (if any) stay clear;
               only expressions not mentioning written vars (including loop->init? written excluded!)
               Notice: if a variable was written in loop->init, it's NOT written in body/inc/cond unless loop variable,
               wait: loop->init happens BEFORE body, so hoisting init before loop or putting init first is safest! */
            loop_copy->init = NULL;
          }
          int extra = (n->kind == ND_FOR && init_part) ? 1 : 0;
          Node *blk = node_new(cc, ND_BLOCK, n->line);
          blk->num_stmts = extra + nh + 1;
          blk->stmts = (Node **)cc_alloc(cc, sizeof(Node *) * blk->num_stmts);
          int p = 0;
          if (extra) blk->stmts[p++] = init_part;
          for (i = 0; i < nh; i++) blk->stmts[p++] = hoist[i];
          blk->stmts[p++] = loop_copy;
          belt_replace_in_place(n, blk);
        }
      }
    }
    return;
  }
  opt_licm_walk(cc, func, n->then_body, addr_taken, num_at);
  opt_licm_walk(cc, func, n->else_body, addr_taken, num_at);
  opt_licm_walk(cc, func, n->body, addr_taken, num_at);
  opt_licm_walk(cc, func, n->case_body, addr_taken, num_at);
  opt_licm_walk(cc, func, n->default_case, addr_taken, num_at);
  if (n->stmts && !is_bad_ptr(n->stmts)) {
    for (i = 0; i < n->num_stmts; i++) opt_licm_walk(cc, func, n->stmts[i], addr_taken, num_at);
  }
  if (n->cases && !is_bad_ptr(n->cases)) {
    for (i = 0; i < n->num_cases; i++) opt_licm_walk(cc, func, n->cases[i], addr_taken, num_at);
  }
}

/* ================================================================ */
/* Master BELTISTOS Function Optimizer Entry                        */
/* ================================================================ */

static int belt_func_has_calls_scan(Node *n) {
  int i;
  if (!n || is_bad_ptr(n) || n->magic != 0xC0FFEEBAD1234567ULL) return 0;
  if (n->kind == ND_CALL) {
    if (!n->func_name[0] ||
        (strcmp(n->func_name, "__builtin_bswap16") != 0 &&
         strcmp(n->func_name, "__builtin_bswap32") != 0 &&
         strcmp(n->func_name, "__builtin_bswap64") != 0 &&
         strcmp(n->func_name, "__builtin_va_end") != 0 &&
         strcmp(n->func_name, "__builtin_clz") != 0 &&
         strcmp(n->func_name, "__builtin_clzl") != 0 &&
         strcmp(n->func_name, "__builtin_clzll") != 0 &&
         strcmp(n->func_name, "__builtin_ctz") != 0 &&
         strcmp(n->func_name, "__builtin_ctzl") != 0 &&
         strcmp(n->func_name, "__builtin_ctzll") != 0 &&
         strcmp(n->func_name, "__builtin_popcount") != 0 &&
         strcmp(n->func_name, "__builtin_popcountl") != 0 &&
         strcmp(n->func_name, "__builtin_popcountll") != 0)) {
      return 1;
    }
  }
  if (belt_func_has_calls_scan(n->lhs) || belt_func_has_calls_scan(n->rhs) ||
      belt_func_has_calls_scan(n->cond) || belt_func_has_calls_scan(n->then_body) ||
      belt_func_has_calls_scan(n->else_body) || belt_func_has_calls_scan(n->init) ||
      belt_func_has_calls_scan(n->inc) || belt_func_has_calls_scan(n->body) ||
      belt_func_has_calls_scan(n->case_body) || belt_func_has_calls_scan(n->default_case)) return 1;
  if (n->stmts && !is_bad_ptr(n->stmts)) {
    for (i = 0; i < n->num_stmts; i++) if (belt_func_has_calls_scan(n->stmts[i])) return 1;
  }
  if (n->args && !is_bad_ptr(n->args)) {
    for (i = 0; i < n->num_args; i++) if (belt_func_has_calls_scan(n->args[i])) return 1;
  }
  if (n->cases && !is_bad_ptr(n->cases)) {
    for (i = 0; i < n->num_cases; i++) if (belt_func_has_calls_scan(n->cases[i])) return 1;
  }
  return 0;
}

static int belt_has_tco_disqualifier(Node *n, Symbol **addr_taken, int num_at) {
  int i;
  if (!n || is_bad_ptr(n) || n->magic != 0xC0FFEEBAD1234567ULL) return 0;
  if (n->kind == ND_ASM) return 1;
  if (n->kind == ND_LABEL && strcmp(n->label_name, "__zcc_tco_entry") == 0) return 1;
  if (n->kind == ND_CALL && n->func_name[0]) {
    if (strcmp(n->func_name, "setjmp") == 0 || strcmp(n->func_name, "_setjmp") == 0 ||
        strcmp(n->func_name, "sigsetjmp") == 0 || strcmp(n->func_name, "alloca") == 0 ||
        strcmp(n->func_name, "__builtin_alloca") == 0 ||
        strcmp(n->func_name, "__builtin_frame_address") == 0 ||
        strcmp(n->func_name, "__builtin_return_address") == 0) {
      return 1;
    }
  }
  if (n->kind == ND_VAR && n->sym && belt_sym_in_list(n->sym, addr_taken, num_at)) {
    /* parameter address-taken checked in opt_self_tail_call */
  }
  if (belt_has_tco_disqualifier(n->lhs, addr_taken, num_at) ||
      belt_has_tco_disqualifier(n->rhs, addr_taken, num_at) ||
      belt_has_tco_disqualifier(n->cond, addr_taken, num_at) ||
      belt_has_tco_disqualifier(n->then_body, addr_taken, num_at) ||
      belt_has_tco_disqualifier(n->else_body, addr_taken, num_at) ||
      belt_has_tco_disqualifier(n->init, addr_taken, num_at) ||
      belt_has_tco_disqualifier(n->inc, addr_taken, num_at) ||
      belt_has_tco_disqualifier(n->body, addr_taken, num_at) ||
      belt_has_tco_disqualifier(n->case_body, addr_taken, num_at) ||
      belt_has_tco_disqualifier(n->default_case, addr_taken, num_at)) return 1;
  if (n->stmts && !is_bad_ptr(n->stmts)) {
    for (i = 0; i < n->num_stmts; i++) {
      if (belt_has_tco_disqualifier(n->stmts[i], addr_taken, num_at)) return 1;
    }
  }
  if (n->args && !is_bad_ptr(n->args)) {
    for (i = 0; i < n->num_args; i++) {
      if (belt_has_tco_disqualifier(n->args[i], addr_taken, num_at)) return 1;
    }
  }
  if (n->cases && !is_bad_ptr(n->cases)) {
    for (i = 0; i < n->num_cases; i++) {
      if (belt_has_tco_disqualifier(n->cases[i], addr_taken, num_at)) return 1;
    }
  }
  return 0;
}

static int belt_is_self_tail_return(Node *n, Node *func) {
  if (!n || n->kind != ND_RETURN || !n->lhs || n->lhs->kind != ND_CALL) return 0;
  Node *c = n->lhs;
  if (!c->func_name[0] || strcmp(c->func_name, func->func_def_name) != 0) return 0;
  if (c->lhs && !(c->lhs->kind == ND_VAR && strcmp(c->lhs->name, c->func_name) == 0)) return 0;
  if (c->num_args != func->num_params) return 0;
  return 1;
}

static int belt_rewrite_self_tail_walk(Compiler *cc, Node *func, Node *n) {
  int i, changed = 0;
  if (!n || is_bad_ptr(n) || n->magic != 0xC0FFEEBAD1234567ULL) return 0;
  if (belt_is_self_tail_return(n, func)) {
    Node *c = n->lhs;
    int np = func->num_params;
    Node *blk = node_new(cc, ND_BLOCK, n->line);
    int tot = 2 * np + 1;
    Node **sts = (Node **)cc_alloc(cc, sizeof(Node *) * (size_t)tot);
    Symbol *tmps[6];
    for (i = 0; i < np; i++) {
      Type *pt = func->func_params->types[i];
      tmps[i] = belt_new_local_sym(cc, func, pt, "tco");
      Node *asn = node_new(cc, ND_ASSIGN, n->line);
      asn->lhs = belt_make_var_node(cc, tmps[i], n->line);
      asn->rhs = belt_make_cast_node(cc, c->args[i], pt, n->line);
      asn->type = pt;
      sts[i] = asn;
    }
    for (i = 0; i < np; i++) {
      Type *pt = func->func_params->types[i];
      Symbol *ps = func->func_params->syms[i];
      Node *asn = node_new(cc, ND_ASSIGN, n->line);
      asn->lhs = belt_make_var_node(cc, ps, n->line);
      asn->rhs = belt_make_var_node(cc, tmps[i], n->line);
      asn->type = pt;
      sts[np + i] = asn;
    }
    Node *gt = node_new(cc, ND_GOTO, n->line);
    strcpy(gt->label_name, "__zcc_tco_entry");
    sts[2 * np] = gt;
    blk->stmts = sts;
    blk->num_stmts = tot;
    belt_replace_in_place(n, blk);
    return 1;
  }
  changed += belt_rewrite_self_tail_walk(cc, func, n->then_body);
  changed += belt_rewrite_self_tail_walk(cc, func, n->else_body);
  changed += belt_rewrite_self_tail_walk(cc, func, n->body);
  changed += belt_rewrite_self_tail_walk(cc, func, n->case_body);
  changed += belt_rewrite_self_tail_walk(cc, func, n->default_case);
  if (n->stmts && !is_bad_ptr(n->stmts)) {
    for (i = 0; i < n->num_stmts; i++) {
      changed += belt_rewrite_self_tail_walk(cc, func, n->stmts[i]);
    }
  }
  return changed;
}

static int belt_count_self_tail_returns(Node *func, Node *n) {
  int i, cnt = 0;
  if (!n || is_bad_ptr(n) || n->magic != 0xC0FFEEBAD1234567ULL) return 0;
  if (belt_is_self_tail_return(n, func)) return 1;
  cnt += belt_count_self_tail_returns(func, n->then_body);
  cnt += belt_count_self_tail_returns(func, n->else_body);
  cnt += belt_count_self_tail_returns(func, n->body);
  cnt += belt_count_self_tail_returns(func, n->case_body);
  cnt += belt_count_self_tail_returns(func, n->default_case);
  if (n->stmts && !is_bad_ptr(n->stmts)) {
    for (i = 0; i < n->num_stmts; i++) cnt += belt_count_self_tail_returns(func, n->stmts[i]);
  }
  return cnt;
}

static void opt_self_tail_call(Compiler *cc, Node *func, Symbol **addr_taken, int num_at) {
  int i;
  if (g_func_has_vla_or_alloca || g_func_has_va_arg) return;
  if (!func || !func->func_def_name[0] || !func->body || func->body->kind != ND_BLOCK ||
      func->body->num_stmts <= 0) return;
  if (func->num_params < 1 || func->num_params > 6 || !func->func_params) return;
  if (func->func_type && func->func_type->is_variadic) return;
  Type *ret_ty = func->func_type ? func->func_type->ret : NULL;
  if (ret_ty && ret_ty->kind != TY_VOID && !belt_is_scalar_int_or_ptr(ret_ty)) return;
  for (i = 0; i < func->num_params; i++) {
    Type *pt = func->func_params->types[i];
    Symbol *ps = func->func_params->syms[i];
    if (!ps || !belt_is_scalar_int_or_ptr(pt) || pt->is_volatile) return;
    if (belt_sym_in_list(ps, addr_taken, num_at)) return;
  }
  if (belt_has_tco_disqualifier(func->body, addr_taken, num_at)) return;
  if (belt_count_self_tail_returns(func, func->body) == 0) return;

  Node *entry_lbl = node_new(cc, ND_LABEL, func->line);
  strcpy(entry_lbl->label_name, "__zcc_tco_entry");
  entry_lbl->lhs = NULL;
  int old_n = func->body->num_stmts;
  Node **nst = (Node **)cc_alloc(cc, sizeof(Node *) * (size_t)(old_n + 1));
  nst[0] = entry_lbl;
  for (i = 0; i < old_n; i++) nst[i + 1] = func->body->stmts[i];
  func->body->stmts = nst;
  func->body->num_stmts = old_n + 1;

  belt_rewrite_self_tail_walk(cc, func, func->body);
  if (g_func_has_calls) {
    g_func_has_calls = belt_func_has_calls_scan(func->body);
  }
}

static int belt_mark_tu_refs_walk(Node *n, Node **tu_funcs, unsigned char *live, int num_tu) {
  int i, marked = 0;
  if (!n || is_bad_ptr(n) || n->magic != 0xC0FFEEBAD1234567ULL) return 0;
  const char *cand = NULL;
  if (n->kind == ND_CALL && n->func_name[0]) {
    cand = n->func_name;
  } else if (n->kind == ND_VAR) {
    if (n->sym && n->sym->name[0]) cand = n->sym->name;
    else if (n->name[0]) cand = n->name;
  }
  if (cand) {
    for (i = 0; i < num_tu; i++) {
      if (!live[i] && tu_funcs[i] && strcmp(tu_funcs[i]->func_def_name, cand) == 0) {
        live[i] = 1;
        marked = 1;
      }
    }
  }
  if (n->kind == ND_ASM && n->asm_string[0]) {
    for (i = 0; i < num_tu; i++) {
      if (!live[i] && tu_funcs[i] && strstr(n->asm_string, tu_funcs[i]->func_def_name)) {
        live[i] = 1;
        marked = 1;
      }
    }
  }
  marked |= belt_mark_tu_refs_walk(n->lhs, tu_funcs, live, num_tu);
  marked |= belt_mark_tu_refs_walk(n->rhs, tu_funcs, live, num_tu);
  marked |= belt_mark_tu_refs_walk(n->cond, tu_funcs, live, num_tu);
  marked |= belt_mark_tu_refs_walk(n->then_body, tu_funcs, live, num_tu);
  marked |= belt_mark_tu_refs_walk(n->else_body, tu_funcs, live, num_tu);
  marked |= belt_mark_tu_refs_walk(n->init, tu_funcs, live, num_tu);
  marked |= belt_mark_tu_refs_walk(n->inc, tu_funcs, live, num_tu);
  marked |= belt_mark_tu_refs_walk(n->body, tu_funcs, live, num_tu);
  marked |= belt_mark_tu_refs_walk(n->case_body, tu_funcs, live, num_tu);
  marked |= belt_mark_tu_refs_walk(n->default_case, tu_funcs, live, num_tu);
  marked |= belt_mark_tu_refs_walk(n->initializer, tu_funcs, live, num_tu);
  if (n->stmts && !is_bad_ptr(n->stmts)) {
    for (i = 0; i < n->num_stmts; i++) {
      marked |= belt_mark_tu_refs_walk(n->stmts[i], tu_funcs, live, num_tu);
    }
  }
  if (n->args && !is_bad_ptr(n->args)) {
    for (i = 0; i < n->num_args; i++) {
      marked |= belt_mark_tu_refs_walk(n->args[i], tu_funcs, live, num_tu);
    }
  }
  if (n->cases && !is_bad_ptr(n->cases)) {
    for (i = 0; i < n->num_cases; i++) {
      marked |= belt_mark_tu_refs_walk(n->cases[i], tu_funcs, live, num_tu);
    }
  }
  return marked;
}

static void zcc_beltistos_opt_func(Compiler *cc, Node *func) {
  Symbol *addr_taken[BELT_MAX_SYMS];
  int num_at = 0;
  if (!func || !func->body) return;
  if (backend_ops || g_opt_level <= 0 || g_ir_primary || g_emit_ir || g_zsan_mode || is_ir_eligible(func)) return;

  belt_fold_expr_node(cc, func->body);
  if (g_opt_inline && (g_opt_level >= 2 || g_opt_size)) {
    opt_inline_calls(cc, func);
    /* Recompute leaf-function flag if inlining eliminated all calls */
    if (g_func_has_calls) {
      g_func_has_calls = belt_func_has_calls_scan(func->body);
    }
  }

  belt_collect_addr_taken(func->body, addr_taken, &num_at);
  if (g_opt_level >= 2 && !g_opt_size && g_opt_cfg) {
    opt_self_tail_call(cc, func, addr_taken, num_at);
  }
  if (g_opt_sccp) opt_sccp_fold(cc, func, addr_taken, num_at);
  if (g_opt_dce) opt_dce(cc, func->body);

  if (g_opt_level >= 2 && !g_opt_size) {
    if (g_opt_licm) opt_licm_walk(cc, func, func->body, addr_taken, num_at);
    if (g_opt_cse) belt_cse_block(cc, func, func->body, addr_taken, num_at);
    belt_fold_expr_node(cc, func->body);
  }
}

#endif /* ZCC_BELTISTOS_OPT_C */
