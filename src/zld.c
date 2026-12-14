/*
 * zld.c — ZKAEDI Freestanding ELF-64 Static Linker
 * Vector 7: Banish GNU ld — Zero Binutils dependency
 *
 * Replaces: ld -T linker.ld -o zkernel.elf boot.o kmain.o
 * Usage:    zld -T linker.ld -o zkernel.elf boot.o kmain.o
 *
 * Supports:
 *   - ELF-64 relocatable input (.o files)
 *   - linker.ld script subset: ENTRY(), SECTIONS { . = ADDR; INPUT_SECTION }
 *   - Relocations: R_X86_64_64, R_X86_64_32, R_X86_64_32S, R_X86_64_PC32
 *                  R_X86_64_PLT32 (treated as PC32)
 *   - Output: ELF-64 executable with PT_LOAD segments, Multiboot2-bootable
 *
 * Self-hosting constraint: C89 + POSIX. No libc beyond stdio/stdlib/string.
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#ifndef _WIN32
#include <sys/stat.h>
#endif

static int g_verbose = 0;
static uint8_t *g_attest_data = NULL;
static size_t   g_attest_sz = 0;
static uint8_t *g_build_attest_data = NULL;
static size_t   g_build_attest_sz = 0;

/* ── ELF-64 structures (inline — no elf.h dependency) ─────────────────── */

#define ELFMAG0  0x7f
#define ELFMAG1  'E'
#define ELFMAG2  'L'
#define ELFMAG3  'F'
#define ELFCLASS64   2
#define ELFDATA2LSB  1
#define ET_EXEC      2
#define ET_REL       1
#define EM_X86_64    62
#define EV_CURRENT   1
#define SHT_NULL     0
#define SHT_PROGBITS 1
#define SHT_SYMTAB   2
#define SHT_STRTAB   3
#define SHT_RELA     4
#define SHT_NOTE     7
#define SHT_NOBITS   8  /* BSS */
#define SHF_ALLOC    0x2
#define SHF_EXECINSTR 0x4
#define SHF_WRITE    0x1
#define SHF_TLS      0x400
#define STB_GLOBAL   1
#define STB_WEAK     2
#define STV_DEFAULT  0
#define SHN_UNDEF    0
#define SHN_ABS      0xfff1
#define SHN_COMMON   0xfff2
#define PT_LOAD      1
#define PT_NOTE      4
#define PT_TLS       7
#define PF_X         0x1
#define PF_W         0x2
#define PF_R         0x4

/* Relocation types */
#define R_X86_64_NONE    0
#define R_X86_64_64      1
#define R_X86_64_PC32    2
#define R_X86_64_32      10
#define R_X86_64_32S     11
#define R_X86_64_PLT32   4
#define R_X86_64_GOTPC32 9
#define R_X86_64_TLSGD   19
#define R_X86_64_GOTTPOFF 22
#define R_X86_64_TPOFF32 23
#define R_X86_64_GOTPCRELX 41
#define R_X86_64_REX_GOTPCRELX 42

typedef uint64_t Elf64_Addr;
typedef uint64_t Elf64_Off;
typedef uint16_t Elf64_Half;
typedef uint32_t Elf64_Word;
typedef int32_t  Elf64_Sword;
typedef uint64_t Elf64_Xword;
typedef int64_t  Elf64_Sxword;

typedef struct {
    unsigned char e_ident[16];
    Elf64_Half  e_type;
    Elf64_Half  e_machine;
    Elf64_Word  e_version;
    Elf64_Addr  e_entry;
    Elf64_Off   e_phoff;
    Elf64_Off   e_shoff;
    Elf64_Word  e_flags;
    Elf64_Half  e_ehsize;
    Elf64_Half  e_phentsize;
    Elf64_Half  e_phnum;
    Elf64_Half  e_shentsize;
    Elf64_Half  e_shnum;
    Elf64_Half  e_shstrndx;
} Elf64_Ehdr;

typedef struct {
    Elf64_Word  sh_name;
    Elf64_Word  sh_type;
    Elf64_Xword sh_flags;
    Elf64_Addr  sh_addr;
    Elf64_Off   sh_offset;
    Elf64_Xword sh_size;
    Elf64_Word  sh_link;
    Elf64_Word  sh_info;
    Elf64_Xword sh_addralign;
    Elf64_Xword sh_entsize;
} Elf64_Shdr;

typedef struct {
    Elf64_Word  st_name;
    unsigned char st_info;
    unsigned char st_other;
    Elf64_Half  st_shndx;
    Elf64_Addr  st_value;
    Elf64_Xword st_size;
} Elf64_Sym;

typedef struct {
    Elf64_Addr  r_offset;
    Elf64_Xword r_info;
    Elf64_Sxword r_addend;
} Elf64_Rela;

typedef struct {
    Elf64_Word  p_type;
    Elf64_Word  p_flags;
    Elf64_Off   p_offset;
    Elf64_Addr  p_vaddr;
    Elf64_Addr  p_paddr;
    Elf64_Xword p_filesz;
    Elf64_Xword p_memsz;
    Elf64_Xword p_align;
} Elf64_Phdr;

#define ELF64_R_SYM(i)  ((i) >> 32)
#define ELF64_R_TYPE(i) ((i) & 0xffffffffULL)
#define ELF64_ST_BIND(i) ((i) >> 4)
#define ELF64_ST_TYPE(i) ((i) & 0xf)

/* ── Limits ────────────────────────────────────────────────────────────── */
#define ALIGN_UP(x,a)  (((x) + (a) - 1) & ~((a) - 1))

/* ── Linker script rule ────────────────────────────────────────────────── */
typedef struct {
    char  out_name[64];    /* output section name, e.g. ".text" */
    char  in_pattern[64];  /* input section pattern, e.g. ".text*" or "*" */
    uint64_t addr;         /* base VMA (set by ". = " directive) */
    int   has_addr;
} LdRule;

/* ── Input object ──────────────────────────────────────────────────────── */
typedef struct {
    char     *path;
    uint8_t  *data;
    size_t    size;
    int       owns_data;
    Elf64_Ehdr *ehdr;
    Elf64_Shdr *shdrs;
    char     *shstrtab;
    /* per-section VMA assigned during layout */
    uint64_t *section_vma;  /* [shnum] */
    /* symbol table */
    Elf64_Sym *symtab;
    uint32_t   symcnt;
    char      *strtab;
    uint32_t   symtab_shndx; /* section index of .symtab */
} ObjFile;

/* ── Global symbol table entry ─────────────────────────────────────────── */
typedef struct {
    char      name[128];
    uint64_t  value;
    int       defined;
    int       obj_idx;
    uint32_t  sym_idx;
} GlobalSym;

/* ── Output section accumulator ────────────────────────────────────────── */
typedef struct {
    char      name[64];
    uint64_t  vma;
    uint64_t  lma;          /* same as vma for now */
    uint64_t  size;
    uint64_t  align;
    uint64_t  flags;
    /* raw content */
    uint8_t  *buf;
    uint64_t  buf_size;
    uint64_t  buf_used;
    /* contributions: which (obj,shndx) map to which offset */
    struct { int obj; uint32_t shndx; uint64_t off; } *contrib;
    int contrib_cnt;
    int contrib_cap;
} OutSection;

/* ── Linker state ──────────────────────────────────────────────────────── */
static ObjFile   *g_objs = NULL;
static int       g_objs_cap = 0;
static int       g_nobj = 0;

typedef struct {
    char *path;
    uint8_t *data;
    size_t size;
} ArchiveFile;

static ArchiveFile *g_archives = NULL;
static int       g_archives_cap = 0;
static int       g_narchives = 0;
static int       g_need_crt0 = 0;
static int       g_has_user_script = 0;

static GlobalSym *g_syms = NULL;
static int       g_syms_cap = 0;
static int       g_nsym = 0;

static LdRule    *g_rules = NULL;
static int       g_rules_cap = 0;
static int       g_nrules = 0;

static uint64_t  g_entry = 0;
static char      g_entry_name[64] = "_start";

static OutSection g_out[32];  /* .text .rodata .data .bss */
static int        g_nout = 0;

#define MAX_GOT 8192
typedef struct {
    char name[256];
    int is_global;
    int obj_idx;
    uint32_t sym_idx;
} GotEntry;
static GotEntry g_got[MAX_GOT];
static uint64_t g_got_offsets[MAX_GOT];
static int g_got_cnt = 0;

#define MAX_IFUNC 256
#define R_X86_64_IRELATIVE_NUM 37
typedef struct {
    char     name[128];
    int      got_idx;
    uint64_t resolver_vma;
    uint64_t stub_vma;
} IpltEntry;
static IpltEntry g_ifuncs[MAX_IFUNC];
static int       g_nifunc = 0;

static uint64_t resolve_sym_value(ObjFile *o, uint32_t sym_idx);

static int find_or_add_got_entry(ObjFile *o, int obj_idx, uint32_t sym_idx) {
    Elf64_Sym *sym = &o->symtab[sym_idx];
    int bind = ELF64_ST_BIND(sym->st_info);
    const char *name = o->strtab + sym->st_name;

    int g;
    if (bind == STB_GLOBAL || bind == STB_WEAK) {
        for (g = 0; g < g_got_cnt; g++) {
            if (g_got[g].is_global && strcmp(g_got[g].name, name) == 0) {
                return g;
            }
        }
    } else {
        for (g = 0; g < g_got_cnt; g++) {
            if (!g_got[g].is_global && g_got[g].obj_idx == obj_idx && g_got[g].sym_idx == sym_idx) {
                return g;
            }
        }
    }

    if (g_got_cnt >= MAX_GOT) {
        fprintf(stderr, "zld: too many GOT entries\n");
        exit(1);
    }

    int idx = g_got_cnt++;
    g_got[idx].is_global = (bind == STB_GLOBAL || bind == STB_WEAK);
    strncpy(g_got[idx].name, name, sizeof(g_got[idx].name) - 1);
    g_got[idx].name[sizeof(g_got[idx].name) - 1] = '\0';
    g_got[idx].obj_idx = obj_idx;
    g_got[idx].sym_idx = sym_idx;
    return idx;
}

static uint64_t g_tls_vma = 0;
static uint64_t g_aligned_tls_sz = 0;

static int64_t get_tls_offset(GlobalSym *gs) {
    if (!gs) return 0;
    ObjFile *o = &g_objs[gs->obj_idx];
    Elf64_Sym *sym = &o->symtab[gs->sym_idx];
    unsigned char st_type = ELF64_ST_TYPE(sym->st_info);
    if (st_type == 6) { /* STT_TLS = 6 */
        return (int64_t)gs->value - (int64_t)(g_tls_vma + g_aligned_tls_sz);
    }
    return (int64_t)sym->st_value;
}

typedef struct {
    char name[64];
    char val_str[128];
    uint64_t value;
    int resolved;
} LdSymbol;

static LdSymbol *g_ld_syms = NULL;
static int      g_ld_syms_cap = 0;
static int      g_nld_syms = 0;

static OutSection *get_out_section(const char *name, uint64_t flags);

/* ── Utilities ─────────────────────────────────────────────────────────── */
static void die(const char *msg) {
    fprintf(stderr, "zld: fatal: %s\n", msg);
    exit(1);
}

static void *xmalloc(size_t n) {
    void *p = malloc(n);
    if (!p) die("out of memory");
    return p;
}

static void *xcalloc(size_t n, size_t sz) {
    void *p = calloc(n, sz);
    if (!p) die("out of memory");
    return p;
}

static void *xrealloc(void *ptr, size_t sz) {
    void *p = realloc(ptr, sz);
    if (!p) die("out of memory");
    return p;
}

static void cleanup_linker_state(void) {
    int i;
    g_got_cnt = 0;
    g_nifunc = 0;
    g_tls_vma = 0;
    g_aligned_tls_sz = 0;
    if (g_attest_data) {
        free(g_attest_data);
        g_attest_data = NULL;
    }
    g_attest_sz = 0;
    if (g_build_attest_data) {
        free(g_build_attest_data);
        g_build_attest_data = NULL;
    }
    g_build_attest_sz = 0;

    if (g_objs) {
        for (i = 0; i < g_nobj; i++) {
            if (g_objs[i].data && g_objs[i].owns_data) {
                free(g_objs[i].data);
            }
            if (g_objs[i].section_vma) {
                free(g_objs[i].section_vma);
            }
        }
        free(g_objs);
        g_objs = NULL;
    }
    g_nobj = 0;
    g_objs_cap = 0;

    if (g_archives) {
        for (i = 0; i < g_narchives; i++) {
            if (g_archives[i].data) free(g_archives[i].data);
        }
        free(g_archives);
        g_archives = NULL;
    }
    g_narchives = 0;
    g_archives_cap = 0;
    g_need_crt0 = 0;

    if (g_syms) {
        free(g_syms);
        g_syms = NULL;
    }
    g_nsym = 0;
    g_syms_cap = 0;

    if (g_rules) {
        free(g_rules);
        g_rules = NULL;
    }
    g_nrules = 0;
    g_rules_cap = 0;

    if (g_ld_syms) {
        free(g_ld_syms);
        g_ld_syms = NULL;
    }
    g_nld_syms = 0;
    g_ld_syms_cap = 0;

    for (i = 0; i < g_nout; i++) {
        if (g_out[i].buf) {
            free(g_out[i].buf);
            g_out[i].buf = NULL;
        }
        if (g_out[i].contrib) {
            free(g_out[i].contrib);
            g_out[i].contrib = NULL;
        }
    }
    memset(g_out, 0, sizeof(g_out));
    g_nout = 0;
}

static LdRule *add_rule(void) {
    if (g_nrules >= g_rules_cap) {
        int old_cap = g_rules_cap;
        g_rules_cap = g_rules_cap ? g_rules_cap * 2 : 16;
        g_rules = xrealloc(g_rules, g_rules_cap * sizeof(LdRule));
        memset(g_rules + old_cap, 0, (g_rules_cap - old_cap) * sizeof(LdRule));
    }
    return &g_rules[g_nrules++];
}

static uint8_t *read_file(const char *path, size_t *sz) {
    FILE *f;
    uint8_t *buf;
    f = fopen(path, "rb");
    if (!f) { fprintf(stderr, "zld: cannot open %s\n", path); exit(1); }
    fseek(f, 0, SEEK_END);
    *sz = (size_t)ftell(f);
    fseek(f, 0, 0);
    buf = xmalloc(*sz + 1);
    if (fread(buf, 1, *sz, f) != *sz) die("read error");
    fclose(f);
    buf[*sz] = 0;
    return buf;
}

static const char *sh_name(ObjFile *o, uint32_t idx) {
    return o->shstrtab + o->shdrs[idx].sh_name;
}

/* section name match: pattern may have trailing '*' */
static int sec_match(const char *name, const char *pattern) {
    size_t plen = strlen(pattern);
    if (plen && pattern[plen-1] == '*') {
        return strncmp(name, pattern, plen-1) == 0;
    }
    return strcmp(name, pattern) == 0;
}

/* ── Parse linker script (minimal subset) ──────────────────────────────── */
static void validate_ld_script(const char *src) {
    const char *p = src;
    int brace_level = 0;
    int paren_level = 0;
    int line_num = 1;

    while (*p) {
        if (*p == '\n') {
            line_num++;
        }

        /* skip whitespace and comments */
        if (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r') {
            p++;
            continue;
        }
        if (p[0] == '/' && p[1] == '*') {
            p += 2;
            while (*p && !(p[0] == '*' && p[1] == '/')) {
                if (*p == '\n') line_num++;
                p++;
            }
            if (*p) p += 2;
            continue;
        }

        /* Track braces and parentheses */
        if (*p == '{') {
            brace_level++;
            p++;
            continue;
        }
        if (*p == '}') {
            brace_level--;
            if (brace_level < 0) {
                fprintf(stderr, "zld: error: linker script line %d: mismatched closing brace '}'\n", line_num);
                exit(1);
            }
            p++;
            continue;
        }
        if (*p == '(') {
            paren_level++;
            p++;
            continue;
        }
        if (*p == ')') {
            paren_level--;
            if (paren_level < 0) {
                fprintf(stderr, "zld: error: linker script line %d: mismatched closing parenthesis ')'\n", line_num);
                exit(1);
            }
            p++;
            continue;
        }

        /* Check for words/identifiers */
        if ((*p >= 'a' && *p <= 'z') || (*p >= 'A' && *p <= 'Z') || *p == '_') {
            const char *start = p;
            while ((*p >= 'a' && *p <= 'z') || (*p >= 'A' && *p <= 'Z') || (*p >= '0' && *p <= '9') || *p == '_') {
                p++;
            }
            size_t len = (size_t)(p - start);
            char word[64];
            if (len >= sizeof(word)) len = sizeof(word) - 1;
            strncpy(word, start, len);
            word[len] = '\0';

            /* If it's a known unsupported directive, warn */
            if (strcmp(word, "OUTPUT_FORMAT") == 0 || strcmp(word, "OUTPUT_ARCH") == 0 ||
                strcmp(word, "PHDRS") == 0 || strcmp(word, "SEARCH_DIR") == 0 ||
                strcmp(word, "ASSERT") == 0 || strcmp(word, "PROVIDE") == 0) {
                fprintf(stderr, "zld: warning: ignoring unsupported linker script directive '%s' at line %d\n", word, line_num);
            }
            continue;
        }

        p++;
    }

    if (brace_level != 0) {
        fprintf(stderr, "zld: error: linker script has mismatched opening braces '{' (nesting depth %d)\n", brace_level);
        exit(1);
    }
    if (paren_level != 0) {
        fprintf(stderr, "zld: error: linker script has mismatched opening parentheses '(' (nesting depth %d)\n", paren_level);
        exit(1);
    }
}

/*
 * Parses:
 *   ENTRY(_start)
 *   SECTIONS {
 *     . = 0x100000;
 *     .text : { *(.text*) *(.multiboot) }
 *     .rodata : { *(.rodata*) }
 *     .data : { *(.data*) }
 *     .bss : { *(.bss*) *(COMMON) }
 *   }
 */
static void parse_ld_script(const char *path) {
    size_t sz;
    char *src = (char *)read_file(path, &sz);
    validate_ld_script(src);
    char *p = src;
    uint64_t cur_addr = 0;
    int in_sections = 0;
    char cur_out[64] = "";
    int has_pending_addr = 0;

    while (*p) {
        /* skip whitespace and comments */
        while (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r') p++;
        if (p[0] == '/' && p[1] == '*') {
            p += 2;
            while (*p && !(p[0] == '*' && p[1] == '/')) p++;
            if (*p) p += 2;
            continue;
        }

        if (strncmp(p, "ENTRY(", 6) == 0) {
            p += 6;
            char *end = strchr(p, ')');
            if (end) {
                size_t len = (size_t)(end - p);
                if (len >= sizeof(g_entry_name)) len = sizeof(g_entry_name)-1;
                strncpy(g_entry_name, p, len);
                g_entry_name[len] = 0;
                p = end + 1;
            }
            continue;
        }

        if (strncmp(p, "KEEP(", 5) == 0) {
            p += 5;
            continue;
        }

        if (strncmp(p, "SECTIONS", 8) == 0) {
            in_sections = 1; p += 8;
            continue;
        }

        if (!in_sections) { p++; continue; }

        /* ". = ADDR;" or ". = ALIGN(ADDR);" */
        if (p[0] == '.' && p[1] == ' ' && p[2] == '=') {
            p += 3;
            while (*p == ' ' || *p == '\t') p++;
            if (strncmp(p, "ALIGN(", 6) == 0) {
                p += 6;
                uint64_t align_val = (uint64_t)strtoull(p, &p, 0);
                if (*p == 'K' || *p == 'k') { align_val *= 1024; p++; }
                else if (*p == 'M' || *p == 'm') { align_val *= 1024 * 1024; p++; }
                cur_addr = ALIGN_UP(cur_addr, align_val);
                while (*p && *p != ')') p++;
                if (*p) p++;
            } else {
                cur_addr = (uint64_t)strtoull(p, &p, 0);
                if (*p == 'M' || *p == 'm') { cur_addr *= 1024 * 1024; p++; }
                else if (*p == 'K' || *p == 'k') { cur_addr *= 1024; p++; }
                else if (*p == 'G' || *p == 'g') { cur_addr *= 1024 * 1024 * 1024; p++; }
            }
            while (*p && *p != ';') p++;
            if (*p) p++;
            has_pending_addr = 1;
            continue;
        }

        /* ".secname : {" or ".secname : ALIGN(...) {" */
        if (p[0] == '.' && (p[1] == 't' || p[1] == 'r' || p[1] == 'd' || p[1] == 'b' || p[1] == 'n')) {
            char *start = p;
            while (*p && *p != ':' && *p != '\n') p++;
            if (*p == ':') {
                /* extract section name */
                char tmp[64]; int len = (int)(p - start);
                if (len >= 64) len = 63;
                strncpy(tmp, start, len); tmp[len] = 0;
                /* trim trailing space */
                int i = len-1;
                while (i >= 0 && (tmp[i] == ' ' || tmp[i] == '\t')) tmp[i--] = 0;
                strncpy(cur_out, tmp, sizeof(cur_out)-1);
                p++; /* skip ':' */

                /* Parse section alignment if present (e.g. ALIGN(4K) before '{') */
                char *brace = strchr(p, '{');
                if (brace) {
                    char *align_ptr = strstr(p, "ALIGN(");
                    if (align_ptr && align_ptr < brace) {
                        align_ptr += 6;
                        uint64_t align_val = (uint64_t)strtoull(align_ptr, &align_ptr, 0);
                        if (*align_ptr == 'K' || *align_ptr == 'k') align_val *= 1024;
                        else if (*align_ptr == 'M' || *align_ptr == 'm') align_val *= 1024 * 1024;
                        
                        /* Save this alignment for cur_out */
                        OutSection *os = get_out_section(cur_out, SHF_ALLOC);
                        os->align = align_val;
                        if (g_verbose) {
                            printf("zld: parsed section '%s' explicit alignment: %llu\n", cur_out, (unsigned long long)align_val);
                        }
                    }
                }
                continue;
            } else {
                p = start + 1;
                continue;
            }
        }

        /* "symbol_name = ...;" inside SECTIONS block */
        if (in_sections && p[0] != '.' && ((p[0] >= 'a' && p[0] <= 'z') || (p[0] >= 'A' && p[0] <= 'Z') || p[0] == '_')) {
            char *start = p;
            while (*p && *p != '=' && *p != ';' && *p != '\n') p++;
            if (*p == '=') {
                char sym_name[64];
                int len = (int)(p - start);
                if (len >= 64) len = 63;
                strncpy(sym_name, start, len); sym_name[len] = 0;
                /* trim spaces */
                int i = len-1;
                while (i >= 0 && (sym_name[i] == ' ' || sym_name[i] == '\t')) sym_name[i--] = 0;
                
                p++; /* skip '=' */
                while (*p == ' ' || *p == '\t') p++;
                char expr_buf[128];
                char *expr_start = p;
                while (*p && *p != ';') p++;
                int expr_len = (int)(p - expr_start);
                if (expr_len >= 128) expr_len = 127;
                strncpy(expr_buf, expr_start, expr_len); expr_buf[expr_len] = 0;
                /* trim spaces */
                i = expr_len-1;
                while (i >= 0 && (expr_buf[i] == ' ' || expr_buf[i] == '\t' || expr_buf[i] == '\r' || expr_buf[i] == '\n')) expr_buf[i--] = 0;
                
                /* Register this custom symbol */
                if (g_nld_syms >= g_ld_syms_cap) {
                    int old_cap = g_ld_syms_cap;
                    g_ld_syms_cap = g_ld_syms_cap ? g_ld_syms_cap * 2 : 16;
                    g_ld_syms = xrealloc(g_ld_syms, g_ld_syms_cap * sizeof(LdSymbol));
                    memset(g_ld_syms + old_cap, 0, (g_ld_syms_cap - old_cap) * sizeof(LdSymbol));
                }
                LdSymbol *ls = &g_ld_syms[g_nld_syms++];
                strncpy(ls->name, sym_name, sizeof(ls->name)-1);
                strncpy(ls->val_str, expr_buf, sizeof(ls->val_str)-1);
                ls->resolved = 0;
                ls->value = 0;
                if (g_verbose) {
                    printf("zld: registered linker script symbol '%s' = '%s'\n", ls->name, ls->val_str);
                }
                if (*p) p++;
                continue;
            } else {
                p = start + 1;
                continue;
            }
        }

        if (*p == '}') {
            has_pending_addr = 0;
            p++;
            continue;
        }

        /* "*(.pattern)" or "*(.pat*)" inside section block */
        if (strncmp(p, "KEEP(", 5) == 0) {
            p += 5;
        }
        if (p[0] == '*' && p[1] == '(') {
            p += 2;
            char *end = strchr(p, ')');
            if (end && cur_out[0]) {
                /* may contain multiple space-separated patterns */
                char pat_buf[256]; size_t plen = (size_t)(end - p);
                if (plen >= sizeof(pat_buf)) plen = sizeof(pat_buf)-1;
                strncpy(pat_buf, p, plen); pat_buf[plen] = 0;
                /* tokenize by space */
                char *tok = strtok(pat_buf, " \t");
                while (tok) {
                    /* strip leading dot from *(./pat) */
                    if (tok[0] == '.') {
                        /* e.g. ".text*" */
                        LdRule *r = add_rule();
                        strncpy(r->out_name, cur_out, sizeof(r->out_name)-1);
                        strncpy(r->in_pattern, tok, sizeof(r->in_pattern)-1);
                        r->addr = has_pending_addr ? cur_addr : 0;
                        r->has_addr = has_pending_addr;
                    } else if (strcmp(tok, "COMMON") == 0) {
                        /* map COMMON to .bss */
                        LdRule *r = add_rule();
                        strncpy(r->out_name, cur_out, sizeof(r->out_name)-1);
                        strncpy(r->in_pattern, "COMMON", sizeof(r->in_pattern)-1);
                        r->addr = has_pending_addr ? cur_addr : 0;
                        r->has_addr = has_pending_addr;
                    }
                    tok = strtok(NULL, " \t");
                }
                p = end + 1;
            } else if (end) {
                p = end + 1;
            } else {
                p++;
            }
            continue;
        }

        p++;
    }
    free(src);
}

/* ── Load and parse .o / .a files ────────────────────────────────────────── */
static int add_obj_slot(void) {
    if (g_nobj >= g_objs_cap) {
        int old_cap = g_objs_cap;
        g_objs_cap = g_objs_cap ? g_objs_cap * 2 : 16;
        g_objs = xrealloc(g_objs, g_objs_cap * sizeof(ObjFile));
        memset(g_objs + old_cap, 0, (g_objs_cap - old_cap) * sizeof(ObjFile));
    }
    return g_nobj++;
}

static void load_obj_mem(const char *path, uint8_t *data, size_t size, int idx, int owns_data) {
    ObjFile *o = &g_objs[idx];
    memset(o, 0, sizeof(*o));
    o->path = (char *)path;
    o->data = data;
    o->size = size;
    o->owns_data = owns_data;

    if (o->size < sizeof(Elf64_Ehdr)) die("input too small for ELF header");
    o->ehdr = (Elf64_Ehdr *)o->data;

    if (o->ehdr->e_ident[0] != ELFMAG0 || o->ehdr->e_ident[1] != ELFMAG1 ||
        o->ehdr->e_ident[2] != ELFMAG2 || o->ehdr->e_ident[3] != ELFMAG3)
        die("not an ELF file");
    if (o->ehdr->e_ident[4] != ELFCLASS64) die("not ELF-64");
    if (o->ehdr->e_type != ET_REL) die("input is not a relocatable object");
    if (o->ehdr->e_machine != EM_X86_64) die("not x86-64");

    o->shdrs = (Elf64_Shdr *)(o->data + o->ehdr->e_shoff);
    o->shstrtab = (char *)(o->data + o->shdrs[o->ehdr->e_shstrndx].sh_offset);

    o->section_vma = xcalloc(o->ehdr->e_shnum, sizeof(uint64_t));

    /* find symtab */
    uint32_t i;
    for (i = 0; i < o->ehdr->e_shnum; i++) {
        if (o->shdrs[i].sh_type == SHT_SYMTAB) {
            o->symtab_shndx = i;
            o->symtab = (Elf64_Sym *)(o->data + o->shdrs[i].sh_offset);
            o->symcnt = (uint32_t)(o->shdrs[i].sh_size / sizeof(Elf64_Sym));
            o->strtab = (char *)(o->data + o->shdrs[o->shdrs[i].sh_link].sh_offset);
            break;
        }
    }
}

static void add_archive(const char *path) {
    if (g_narchives >= g_archives_cap) {
        int old_cap = g_archives_cap;
        g_archives_cap = g_archives_cap ? g_archives_cap * 2 : 8;
        g_archives = xrealloc(g_archives, g_archives_cap * sizeof(ArchiveFile));
        memset(g_archives + old_cap, 0, (g_archives_cap - old_cap) * sizeof(ArchiveFile));
    }
    ArchiveFile *ar = &g_archives[g_narchives++];
    ar->path = (char *)path;
    ar->data = read_file(path, &ar->size);
    if (ar->size < 8 || memcmp(ar->data, "!<arch>\n", 8) != 0) {
        fprintf(stderr, "zld: %s is not a valid archive file\n", path);
        exit(1);
    }
}

static int has_symbol_defined(const char *name) {
    int i;
    for (i = 0; i < g_nobj; i++) {
        ObjFile *o = &g_objs[i];
        if (!o->symtab) continue;
        uint32_t s;
        for (s = 0; s < o->symcnt; s++) {
            Elf64_Sym *sym = &o->symtab[s];
            int bind = ELF64_ST_BIND(sym->st_info);
            if (bind != STB_GLOBAL && bind != STB_WEAK) continue;
            if (sym->st_shndx != SHN_UNDEF) {
                const char *sname = o->strtab + sym->st_name;
                if (strcmp(sname, name) == 0) return 1;
            }
        }
    }
    return 0;
}

static int is_sym_needed(const char *name) {
    if (has_symbol_defined(name)) return 0;
    int i;
    for (i = 0; i < g_nobj; i++) {
        ObjFile *o = &g_objs[i];
        if (!o->symtab) continue;
        uint32_t s;
        for (s = 0; s < o->symcnt; s++) {
            Elf64_Sym *sym = &o->symtab[s];
            int bind = ELF64_ST_BIND(sym->st_info);
            if (bind != STB_GLOBAL && bind != STB_WEAK) continue;
            if (sym->st_shndx == SHN_UNDEF) {
                const char *sname = o->strtab + sym->st_name;
                if (strcmp(sname, name) == 0) return 1;
            }
        }
    }
    return 0;
}

static int obj_defines_needed_sym(const uint8_t *data, size_t size) {
    if (size < sizeof(Elf64_Ehdr)) return 0;
    const Elf64_Ehdr *eh = (const Elf64_Ehdr *)data;
    if (eh->e_ident[0] != ELFMAG0 || eh->e_ident[1] != ELFMAG1 ||
        eh->e_ident[2] != ELFMAG2 || eh->e_ident[3] != ELFMAG3) return 0;
    if (eh->e_ident[4] != ELFCLASS64 || eh->e_type != ET_REL || eh->e_machine != EM_X86_64) return 0;
    if (eh->e_shoff + eh->e_shnum * sizeof(Elf64_Shdr) > size) return 0;

    const Elf64_Shdr *shdrs = (const Elf64_Shdr *)(data + eh->e_shoff);
    uint32_t i;
    for (i = 0; i < eh->e_shnum; i++) {
        if (shdrs[i].sh_type == SHT_SYMTAB) {
            if (shdrs[i].sh_offset + shdrs[i].sh_size > size) continue;
            uint32_t link = shdrs[i].sh_link;
            if (link >= eh->e_shnum) continue;
            if (shdrs[link].sh_offset + shdrs[link].sh_size > size) continue;
            const char *strtab = (const char *)(data + shdrs[link].sh_offset);
            const Elf64_Sym *syms = (const Elf64_Sym *)(data + shdrs[i].sh_offset);
            uint32_t symcnt = (uint32_t)(shdrs[i].sh_size / sizeof(Elf64_Sym));
            uint32_t s;
            for (s = 0; s < symcnt; s++) {
                int bind = ELF64_ST_BIND(syms[s].st_info);
                if ((bind == STB_GLOBAL || bind == STB_WEAK) &&
                    syms[s].st_shndx != SHN_UNDEF &&
                    syms[s].st_shndx != SHN_COMMON) {
                    const char *name = strtab + syms[s].st_name;
                    if (name[0] && is_sym_needed(name)) {
                        return 1;
                    }
                }
            }
        }
    }
    return 0;
}

static int scan_and_load_archive_members(ArchiveFile *ar) {
    int loaded = 0;
    size_t off = 8;
    while (off + 60 <= ar->size) {
        char size_buf[11];
        memcpy(size_buf, ar->data + off + 48, 10);
        size_buf[10] = 0;
        size_t msz = (size_t)strtoul(size_buf, NULL, 10);
        off += 60;
        if (off + msz > ar->size) break;

        uint8_t *mdata = ar->data + off;
        int already = 0;
        int j;
        for (j = 0; j < g_nobj; j++) {
            if (g_objs[j].data == mdata) {
                already = 1;
                break;
            }
        }

        if (!already && obj_defines_needed_sym(mdata, msz)) {
            int slot = add_obj_slot();
            load_obj_mem(ar->path, mdata, msz, slot, 0);
            if (g_verbose) {
                printf("[zld] Extracted member from archive '%s' at offset %llu (%llu bytes)\n",
                       ar->path, (unsigned long long)off, (unsigned long long)msz);
            }
            loaded++;
        }

        off += msz;
        if (off & 1) off++;
    }
    return loaded;
}

/* ── Find or create output section ─────────────────────────────────────── */
static OutSection *get_out_section(const char *name, uint64_t flags) {
    int i;
    for (i = 0; i < g_nout; i++) {
        if (strcmp(g_out[i].name, name) == 0) {
            g_out[i].flags |= flags;
            return &g_out[i];
        }
    }
    if (g_nout >= 32) die("too many output sections");
    OutSection *s = &g_out[g_nout++];
    memset(s, 0, sizeof(*s));
    strncpy(s->name, name, sizeof(s->name)-1);
    s->flags = flags;
    s->align = 16;
    s->buf_size = 1024 * 1024;  /* 1MB initial */
    s->buf = xcalloc(1, s->buf_size);
    return s;
}

static void outsec_append(OutSection *s, const uint8_t *data, uint64_t len, uint64_t align) {
    s->buf_used = ALIGN_UP(s->buf_used, align);
    if (s->buf_used + len > s->buf_size) {
        s->buf_size = (s->buf_used + len) * 2;
        s->buf = realloc(s->buf, s->buf_size);
        if (!s->buf) die("realloc failed");
        memset(s->buf + s->buf_used, 0, s->buf_size - s->buf_used);
    }
    if (data) memcpy(s->buf + s->buf_used, data, len);
    s->buf_used += len;
}

/* ── Match input section to output section name ─────────────────────────── */
static const char *match_section(const char *secname, int is_common) {
    int i;
    for (i = 0; i < g_nrules; i++) {
        if (is_common && strcmp(g_rules[i].in_pattern, "COMMON") == 0)
            return g_rules[i].out_name;
        if (!is_common && sec_match(secname, g_rules[i].in_pattern))
            return g_rules[i].out_name;
    }
    /* fallback: hardcoded defaults */
    if (strcmp(secname, ".note.zcc.tensor") == 0) return ".note.zcc.tensor";
    if (strcmp(secname, ".note.zcc.build") == 0)  return ".note.zcc.build";
    if (strcmp(secname, ".zcc_tensor_attest") == 0) return ".zcc_tensor_attest";
    if (strncmp(secname, ".init_array", 11) == 0) return ".init_array";
    if (strncmp(secname, ".fini_array", 11) == 0) return ".fini_array";
    if (strcmp(secname, ".init") == 0) return ".init";
    if (strcmp(secname, ".fini") == 0) return ".fini";
    if (strncmp(secname, ".text", 5) == 0 || strncmp(secname, ".multiboot", 10) == 0)
        return ".text";
    if (strncmp(secname, ".rodata", 7) == 0) return ".rodata";
    if (strncmp(secname, ".note", 5) == 0)   return ".note";
    if (strncmp(secname, ".tdata", 6) == 0)  return ".tdata";
    if (strncmp(secname, ".tbss", 5) == 0)   return ".tbss";
    if (strncmp(secname, ".data", 5) == 0)   return ".data";
    if (strncmp(secname, ".bss", 4) == 0 || is_common) return ".bss";
    if (strncmp(secname, ".debug_", 7) == 0) return secname;
    if (strncmp(secname, ".rela.debug_", 12) == 0) return secname;
    return NULL; /* discard */
}

/* ── Section VMA assignment (linker script) ─────────────────────────────── */
static uint64_t get_section_base(const char *out_name) {
    int i;
    for (i = 0; i < g_nrules; i++)
        if (strcmp(g_rules[i].out_name, out_name) == 0 && g_rules[i].has_addr)
            return g_rules[i].addr;
    return 0;
}

static GlobalSym *find_sym(const char *name);
static GlobalSym *add_sym(const char *name);


static OutSection *find_out_section(const char *name);
static const char *ifunc_redirect_target(const char *name) {
    static const struct { const char *from; const char *to; } redirects[] = {
        {"memcpy", "__memcpy_sse2_unaligned"},
        {"__memcpy", "__memcpy_sse2_unaligned"},
        {"memmove", "__memmove_sse2_unaligned"},
        {"__memmove", "__memmove_sse2_unaligned"},
        {"memset", "__memset_sse2_unaligned"},
        {"__memset", "__memset_sse2_unaligned"},
        {"mempcpy", "__mempcpy_sse2_unaligned"},
        {"__mempcpy", "__mempcpy_sse2_unaligned"},
        {"strcmp", "__strcmp_sse2_unaligned"},
        {"__strcmp", "__strcmp_sse2_unaligned"},
        {"strlen", "__strlen_sse2"},
        {"__strlen", "__strlen_sse2"},
        {"strcpy", "__strcpy_sse2_unaligned"},
        {"__strcpy", "__strcpy_sse2_unaligned"},
        {"strncmp", "__strncmp_sse2"},
        {"__strncmp", "__strncmp_sse2"},
        {"strchr", "__strchr_sse2"},
        {"__strchr", "__strchr_sse2"},
        {"memchr", "__memchr_sse2"},
        {"__memchr", "__memchr_sse2"},
        {"memcmp", "__memcmp_sse2"},
        {"__memcmp", "__memcmp_sse2"},
        {"strnlen", "__strnlen_sse2"},
        {"__strnlen", "__strnlen_sse2"},
        {"strchrnul", "__strchrnul_sse2"},
        {"__strchrnul", "__strchrnul_sse2"},
        {"strrchr", "__strrchr_sse2"},
        {"__strrchr", "__strrchr_sse2"},
        {"stpcpy", "__stpcpy_sse2_unaligned"},
        {"__stpcpy", "__stpcpy_sse2_unaligned"},
        {"strcasecmp", "__strcasecmp_sse2"},
        {"__strcasecmp", "__strcasecmp_sse2"},
        {"strncasecmp", "__strncasecmp_sse2"},
        {"__strncasecmp", "__strncasecmp_sse2"},
        {"strcat", "__strcat_sse2_unaligned"},
        {"__strcat", "__strcat_sse2_unaligned"},
        {"strncat", "__strncat_sse2_unaligned"},
        {"__strncat", "__strncat_sse2_unaligned"},
        {"strncpy", "__strncpy_sse2_unaligned"},
        {"__strncpy", "__strncpy_sse2_unaligned"},
        {"wcslen", "__wcslen_sse2"},
        {"__wcslen", "__wcslen_sse2"},
        {"wmemchr", "__wmemchr_sse2"},
        {"__wmemchr", "__wmemchr_sse2"},
        {"strspn", "__strspn_generic"},
        {"__strspn", "__strspn_generic"},
        {"strcspn", "__strcspn_generic"},
        {"__strcspn", "__strcspn_generic"},
        {"wcsnlen", "__wcsnlen_generic"},
        {"__wcsnlen", "__wcsnlen_generic"},
        {"strstr", "__strstr_sse2_unaligned"},
        {"__strstr", "__strstr_sse2_unaligned"},
        {"wmemset", "__wmemset_sse2_unaligned"},
        {"__wmemset", "__wmemset_sse2_unaligned"},
        {"sin", "__sin_sse2"},
        {"__sin", "__sin_sse2"},
        {"cos", "__cos_sse2"},
        {"__cos", "__cos_sse2"},
        {"sinf", "__sinf_sse2"},
        {"__sinf", "__sinf_sse2"},
        {"cosf", "__cosf_sse2"},
        {"__cosf", "__cosf_sse2"},
        {"tan", "__tan_sse2"},
        {"__tan", "__tan_sse2"},
        {"atan", "__atan_sse2"},
        {"__atan", "__atan_sse2"},
        {"expf", "__expf_sse2"},
        {"__expf", "__expf_sse2"},
        {"logf", "__logf_sse2"},
        {"__logf", "__logf_sse2"},
        {"powf", "__powf_sse2"},
        {"__powf", "__powf_sse2"},
        {"sincos", "__sincos_sse2"},
        {"__sincos", "__sincos_sse2"},
        {"sincosf", "__sincosf_sse2"},
        {"__sincosf", "__sincosf_sse2"},
        {"fma", "__fma_sse2"},
        {"__fma", "__fma_sse2"},
        {"fmaf", "__fmaf_sse2"},
        {"__fmaf", "__fmaf_sse2"},
        {"log2", "__log2_sse2"},
        {"__log2", "__log2_sse2"},
        {"log2f", "__log2f_sse2"},
        {"__log2f", "__log2f_sse2"},
        {"exp2f", "__exp2f_sse2"},
        {"__exp2f", "__exp2f_sse2"},
        {"expm1", "__expm1_sse2"},
        {"__expm1", "__expm1_sse2"},
        {"tanh", "__tanh_sse2"},
        {"__tanh", "__tanh_sse2"},
        {"__log1p", "__log1p_sse2"},
        {"__exp10m1f", "__exp10m1f_sse2"},
        {"__exp2m1f", "__exp2m1f_sse2"},
        {"__ieee754_acos", "__ieee754_acos_sse2"},
        {"__ieee754_asin", "__ieee754_asin_sse2"},
        {"__ieee754_atan2", "__ieee754_atan2_sse2"},
        {"__ieee754_atanh", "__ieee754_atanh_sse2"},
        {"__ieee754_exp", "__ieee754_exp_sse2"},
        {"__ieee754_log", "__ieee754_log_sse2"},
        {"__ieee754_pow", "__ieee754_pow_sse2"},
        {"__ieee754_sinh", "__ieee754_sinh_sse2"},
        {NULL, NULL}
    };
    int k;
    for (k = 0; redirects[k].from != NULL; k++) {
        if (strcmp(redirects[k].from, name) == 0) return redirects[k].to;
    }
    return NULL;
}

static int has_defined_obj_sym(const char *name) {
    int oi;
    for (oi = 0; oi < g_nobj; oi++) {
        ObjFile *o = &g_objs[oi];
        uint32_t si;
        if (!o->symtab) continue;
        for (si = 0; si < o->symcnt; si++) {
            Elf64_Sym *sym = &o->symtab[si];
            if (sym->st_shndx == SHN_UNDEF || sym->st_shndx == SHN_COMMON) continue;
            if (ELF64_ST_BIND(sym->st_info) != STB_GLOBAL && ELF64_ST_BIND(sym->st_info) != STB_WEAK) continue;
            if (strcmp(o->strtab + sym->st_name, name) == 0) return 1;
        }
    }
    return 0;
}

static int has_strong_definition(const char *name) {
    int oi;
    for (oi = 0; oi < g_nobj; oi++) {
        ObjFile *o = &g_objs[oi];
        uint32_t si;
        if (!o->symtab) continue;
        for (si = 0; si < o->symcnt; si++) {
            Elf64_Sym *sym = &o->symtab[si];
            if (sym->st_shndx == SHN_UNDEF || sym->st_shndx == SHN_COMMON) continue;
            if (ELF64_ST_BIND(sym->st_info) != STB_GLOBAL) continue;
            const char *sname = o->strtab + sym->st_name;
            if (strcmp(sname, name) == 0) {
                return 1;
            }
        }
    }
    return 0;
}

static int is_rw_section_name(const char *oname) {
    return strcmp(oname, ".init_array") == 0 ||
           strcmp(oname, ".fini_array") == 0 ||
           strcmp(oname, ".tdata") == 0 ||
           strcmp(oname, ".tbss") == 0 ||
           strcmp(oname, ".got") == 0 ||
           strcmp(oname, ".data") == 0 ||
           strcmp(oname, ".bss") == 0;
}

/* ── Layout pass: assign VMAs to all input sections ─────────────────────── */
static void layout(void) {
    static const char *out_order[] = {
        ".init", ".text", ".iplt", ".fini", ".rodata", ".rela.iplt",
        ".note", ".note.zcc.tensor", ".note.zcc.build", ".zcc_tensor_attest",
        ".init_array", ".fini_array", ".tdata", ".tbss", ".got", ".data", ".bss",
        NULL
    };
    int oi;
    int max_shnum = 0;
    int i;

    /* Pre-scan relocations for R_X86_64_GOTTPOFF, GOTPC32, and GOTPCRELX to populate GOT */
    g_got_cnt = 0;
    for (i = 0; i < g_nobj; i++) {
        ObjFile *o = &g_objs[i];
        uint32_t si;
        for (si = 0; si < o->ehdr->e_shnum; si++) {
            Elf64_Shdr *sh = &o->shdrs[si];
            if (sh->sh_type != SHT_RELA) continue;
            Elf64_Rela *relas = (Elf64_Rela *)(o->data + sh->sh_offset);
            uint32_t nrela = (uint32_t)(sh->sh_size / sizeof(Elf64_Rela));
            uint32_t ri;
            for (ri = 0; ri < nrela; ri++) {
                Elf64_Rela *r = &relas[ri];
                uint32_t rtype = (uint32_t)ELF64_R_TYPE(r->r_info);
                if (rtype == R_X86_64_GOTTPOFF || rtype == R_X86_64_GOTPC32 || rtype == R_X86_64_GOTPCRELX || rtype == R_X86_64_REX_GOTPCRELX) {
                    uint32_t sym_idx = (uint32_t)ELF64_R_SYM(r->r_info);
                    Elf64_Sym *sym = &o->symtab[sym_idx];
                    const char *name = o->strtab + sym->st_name;
                    if (strcmp(name, "_GLOBAL_OFFSET_TABLE_") == 0) continue;
                    find_or_add_got_entry(o, i, sym_idx);
                }
            }
        }
    }

    /* Collect remaining un-redirected STT_GNU_IFUNC (type=10) global/weak symbols for .iplt + .rela.iplt */
    g_nifunc = 0;
    for (i = 0; i < g_nobj; i++) {
        ObjFile *o = &g_objs[i];
        uint32_t si;
        if (!o->symtab) continue;
        for (si = 0; si < o->symcnt; si++) {
            Elf64_Sym *sym = &o->symtab[si];
            int bind = ELF64_ST_BIND(sym->st_info);
            if (ELF64_ST_TYPE(sym->st_info) != 10) continue;
            if (sym->st_shndx == SHN_UNDEF || sym->st_shndx == SHN_COMMON) continue;
            if (bind != STB_GLOBAL && bind != STB_WEAK) continue;
            const char *name = o->strtab + sym->st_name;
            if (!name[0]) continue;
            const char *redir = ifunc_redirect_target(name);
            if (redir && has_defined_obj_sym(redir)) continue;
            int dup = 0, k;
            for (k = 0; k < g_nifunc; k++) {
                if (strcmp(g_ifuncs[k].name, name) == 0) { dup = 1; break; }
            }
            if (!dup && g_nifunc < MAX_IFUNC && g_got_cnt < MAX_GOT) {
                int gi = g_got_cnt++;
                memset(&g_got[gi], 0, sizeof(GotEntry));
                strncpy(g_got[gi].name, name, sizeof(g_got[gi].name) - 1);
                g_got[gi].is_global = -1;
                memset(&g_ifuncs[g_nifunc], 0, sizeof(IpltEntry));
                strncpy(g_ifuncs[g_nifunc].name, name, sizeof(g_ifuncs[g_nifunc].name) - 1);
                g_ifuncs[g_nifunc].got_idx = gi;
                g_nifunc++;
            }
        }
    }

    for (i = 0; i < g_nobj; i++) {
        if (g_objs[i].ehdr->e_shnum > max_shnum) {
            max_shnum = g_objs[i].ehdr->e_shnum;
        }
    }
    int stride = max_shnum > 0 ? max_shnum : 1;
    char *laid_out = xcalloc(g_nobj * stride, sizeof(char));

    for (oi = 0; out_order[oi]; oi++) {
        const char *oname = out_order[oi];
        uint64_t base = get_section_base(oname);
        /* If no rule set a base, we continue from the end of the previous output section */
        if (base == 0) {
            int prev_idx;
            int has_prev_rw = 0;
            uint64_t prev_end = g_has_user_script ? 0x100000 : 0x101000;
            for (prev_idx = 0; prev_idx < oi; prev_idx++) {
                OutSection *prev_sec = get_out_section(out_order[prev_idx], SHF_ALLOC);
                if (prev_sec->size > 0 && prev_sec->vma + prev_sec->size > prev_end) {
                    prev_end = prev_sec->vma + prev_sec->size;
                }
                if (prev_sec->size > 0 && is_rw_section_name(out_order[prev_idx])) {
                    has_prev_rw = 1;
                }
            }
            OutSection *sec = get_out_section(oname, SHF_ALLOC);
            uint64_t sec_align = sec->align ? sec->align : 16;
            /* If we transition from RX to the first RW section, force page alignment for segment boundary safety.
             * Note: This dynamic adjustment applies only to implicit layout (when base == 0).
             * Explicit linker script directives (e.g. '. = ADDR;') bypass this and are respected exactly as specified. */
            if (is_rw_section_name(oname) && !has_prev_rw) {
                if (sec_align < 0x1000) sec_align = 0x1000;
            }
            base = ALIGN_UP(prev_end, sec_align);
        }
        
        {
            uint64_t original_base = base;
            uint64_t cursor;
            int r_idx;
            int obj_i;
            uint64_t common_cursor = base;
            int obj_i_c;

            if (strcmp(oname, ".bss") == 0) {
                /* Allocate COMMON symbols at the start of .bss */
                for (obj_i_c = 0; obj_i_c < g_nobj; obj_i_c++) {
                    ObjFile *o = &g_objs[obj_i_c];
                    uint32_t si;
                    if (!o->symtab) continue;
                    for (si = 0; si < o->symcnt; si++) {
                        Elf64_Sym *sym = &o->symtab[si];
                        int bind = ELF64_ST_BIND(sym->st_info);
                        if (bind != STB_GLOBAL && bind != STB_WEAK) continue;
                        if (sym->st_shndx != SHN_COMMON) continue;

                        const char *name = o->strtab + sym->st_name;
                        if (!name[0]) continue;

                        GlobalSym *gs = find_sym(name);
                        if (!gs) gs = add_sym(name);
                        if (gs->defined) continue;
                        if (has_strong_definition(name)) continue;

                        {
                            uint64_t align = sym->st_value ? sym->st_value : 1;
                            common_cursor = ALIGN_UP(common_cursor, align);

                            gs->value = common_cursor;
                            gs->defined = 1;
                            gs->obj_idx = obj_i_c;
                            gs->sym_idx = si;

                            if (g_verbose) {
                                printf("zld: allocated COMMON symbol '%s' in .bss at VMA 0x%llx (size %llu, align %llu)\n",
                                       name, (unsigned long long)common_cursor,
                                       (unsigned long long)sym->st_size, (unsigned long long)align);
                            }

                            common_cursor += sym->st_size;
                        }
                    }
                }
                base = common_cursor;
            }
            cursor = base;
            if (g_need_crt0 && strcmp(oname, ".text") == 0) {
                cursor += 32;
            }

            /* 1. Lay out sections matching rules in order of linker script */
            for (r_idx = 0; r_idx < g_nrules; r_idx++) {
                LdRule *rule = &g_rules[r_idx];
                if (strcmp(rule->out_name, oname) != 0) continue;

                for (obj_i = 0; obj_i < g_nobj; obj_i++) {
                    ObjFile *o = &g_objs[obj_i];
                    uint32_t si;
                    for (si = 0; si < o->ehdr->e_shnum; si++) {
                        Elf64_Shdr *sh = &o->shdrs[si];
                        if (sh->sh_type == SHT_NULL) continue;
                        if (laid_out[obj_i * stride + si]) continue;

                        /* Also allow non-alloc sections to be laid out if explicitly requested in linker script */
                        if (!(sh->sh_flags & SHF_ALLOC)) {
                            const char *sname = sh_name(o, si);
                            if (!sec_match(sname, rule->in_pattern)) continue;
                        }

                        {
                            const char *sname = sh_name(o, si);
                            if (sec_match(sname, rule->in_pattern)) {
                                uint64_t align = sh->sh_addralign ? sh->sh_addralign : 1;
                                cursor = ALIGN_UP(cursor, align);
                                o->section_vma[si] = cursor;
                                cursor += sh->sh_size;
                                laid_out[obj_i * stride + si] = 1;

                                /* record contribution */
                                uint64_t f = sh->sh_flags & (SHF_ALLOC | SHF_WRITE | SHF_EXECINSTR | SHF_TLS);
                                OutSection *out = get_out_section(oname, f);
                                if (out->contrib_cnt >= out->contrib_cap) {
                                    int old_cap = out->contrib_cap;
                                    out->contrib_cap = out->contrib_cap ? out->contrib_cap * 2 : 16;
                                    out->contrib = xrealloc(out->contrib, out->contrib_cap * sizeof(*out->contrib));
                                    memset(out->contrib + old_cap, 0, (out->contrib_cap - old_cap) * sizeof(*out->contrib));
                                }
                                out->contrib[out->contrib_cnt].obj   = obj_i;
                                out->contrib[out->contrib_cnt].shndx = si;
                                out->contrib[out->contrib_cnt].off   = o->section_vma[si] - original_base;
                                out->contrib_cnt++;
                                if (align > out->align) out->align = align;
                            }
                        }
                    }
                }
            }

            /* 2. Fallback: Lay out any unallocated sections matching hardcoded defaults */
            for (obj_i = 0; obj_i < g_nobj; obj_i++) {
                ObjFile *o = &g_objs[obj_i];
                uint32_t si;
                for (si = 0; si < o->ehdr->e_shnum; si++) {
                    Elf64_Shdr *sh = &o->shdrs[si];
                    if (!(sh->sh_flags & SHF_ALLOC)) continue;
                    if (sh->sh_type == SHT_NULL) continue;
                    if (laid_out[obj_i * stride + si]) continue;

                    const char *sname = sh_name(o, si);
                    const char *mapped = match_section(sname, 0);
                    if (!mapped || strcmp(mapped, oname) != 0) continue;

                    {
                        uint64_t align = sh->sh_addralign ? sh->sh_addralign : 1;
                        cursor = ALIGN_UP(cursor, align);
                        o->section_vma[si] = cursor;
                        cursor += sh->sh_size;
                        laid_out[obj_i * stride + si] = 1;

                        /* record contribution */
                        uint64_t f = sh->sh_flags & (SHF_ALLOC | SHF_WRITE | SHF_EXECINSTR | SHF_TLS);
                        OutSection *out = get_out_section(oname, f);
                        if (out->contrib_cnt >= out->contrib_cap) {
                            int old_cap = out->contrib_cap;
                            out->contrib_cap = out->contrib_cap ? out->contrib_cap * 2 : 16;
                            out->contrib = xrealloc(out->contrib, out->contrib_cap * sizeof(*out->contrib));
                            memset(out->contrib + old_cap, 0, (out->contrib_cap - old_cap) * sizeof(*out->contrib));
                        }
                        out->contrib[out->contrib_cnt].obj   = obj_i;
                        out->contrib[out->contrib_cnt].shndx = si;
                        out->contrib[out->contrib_cnt].off   = o->section_vma[si] - original_base;
                        out->contrib_cnt++;
                        if (align > out->align) out->align = align;
                    }
                }
            }

            /* finalize output section VMA and size */
            uint64_t final_flags = SHF_ALLOC;
            if (is_rw_section_name(oname)) final_flags |= SHF_WRITE;
            if (strcmp(oname, ".tdata") == 0 || strcmp(oname, ".tbss") == 0) final_flags |= SHF_WRITE | SHF_TLS;
            if (strcmp(oname, ".text") == 0 || strcmp(oname, ".init") == 0 || strcmp(oname, ".fini") == 0) final_flags |= SHF_EXECINSTR;
            OutSection *out = get_out_section(oname, final_flags);
            out->vma = original_base;
            out->lma = original_base;
            out->size = cursor - original_base;

            if (strcmp(oname, ".iplt") == 0 && g_nifunc > 0) {
                cursor = ALIGN_UP(cursor, 16);
                out = get_out_section(".iplt", SHF_ALLOC | SHF_EXECINSTR);
                out->vma = cursor;
                out->lma = cursor;
                out->align = 16;
                cursor += (uint64_t)g_nifunc * 8;
                out->size = (uint64_t)g_nifunc * 8;
            }
            if (strcmp(oname, ".rela.iplt") == 0 && g_nifunc > 0) {
                cursor = ALIGN_UP(cursor, 8);
                out = get_out_section(".rela.iplt", SHF_ALLOC);
                out->vma = cursor;
                out->lma = cursor;
                out->align = 8;
                cursor += (uint64_t)g_nifunc * 24;
                out->size = (uint64_t)g_nifunc * 24;
            }
            if (strcmp(oname, ".got") == 0 && g_got_cnt > 0) {
                cursor = ALIGN_UP(cursor, 8);
                out->vma = cursor;
                out->lma = cursor;
                out->align = 8;
                cursor += (uint64_t)g_got_cnt * 8;
                out->size = (uint64_t)g_got_cnt * 8;
            }

            if (strcmp(oname, ".note.zcc.tensor") == 0 && g_attest_data) {
                cursor = ALIGN_UP(cursor, 4);
                out->vma = cursor;
                out->lma = cursor;
                out->align = 4;
                cursor += 144;
                out->size = 144;
            }
            if (strcmp(oname, ".note.zcc.build") == 0 && g_build_attest_data) {
                cursor = ALIGN_UP(cursor, 4);
                out->vma = cursor;
                out->lma = cursor;
                out->align = 4;
                /* 12 note header + 4 "ZCC\0" + 136 descriptor = 152 bytes */
                cursor += 152;
                out->size = 152;
            }
            if (strcmp(oname, ".zcc_tensor_attest") == 0 && g_attest_data) {
                cursor = ALIGN_UP(cursor, 32);
                out->vma = cursor;
                out->lma = cursor;
                out->align = 32;
                cursor += g_attest_sz;
                out->size = g_attest_sz;
            }
        }
    }

    /* 3. Collect and lay out non-alloc sections (debug sections, etc.) */
    {
        char debug_secs[32][64];
        int debug_sec_cnt = 0;
        int k, dbg_obj_i;

        for (dbg_obj_i = 0; dbg_obj_i < g_nobj; dbg_obj_i++) {
            ObjFile *o = &g_objs[dbg_obj_i];
            uint32_t si;
            for (si = 0; si < o->ehdr->e_shnum; si++) {
                Elf64_Shdr *sh = &o->shdrs[si];
                if (!(sh->sh_flags & SHF_ALLOC) && sh->sh_type != SHT_NULL) {
                    const char *sname = sh_name(o, si);
                    if (strncmp(sname, ".debug_", 7) == 0 || strncmp(sname, ".rela.debug_", 12) == 0) {
                        int found = 0;
                        for (k = 0; k < debug_sec_cnt; k++) {
                            if (strcmp(debug_secs[k], sname) == 0) {
                                found = 1;
                                break;
                            }
                        }
                        if (!found && debug_sec_cnt < 32) {
                            strncpy(debug_secs[debug_sec_cnt], sname, 63);
                            debug_secs[debug_sec_cnt][63] = '\0';
                            if (g_verbose) {
                                printf("DEBUG ZLD LAYOUT: collected non-alloc section '%s'\n", debug_secs[debug_sec_cnt]);
                            }
                            debug_sec_cnt++;
                        }
                    }
                }
            }
        }

        for (k = 0; k < debug_sec_cnt; k++) {
            const char *oname = debug_secs[k];
            uint64_t base = 0;
            int prev_s;
            uint64_t prev_end = 0x100000;
            for (prev_s = 0; prev_s < g_nout; prev_s++) {
                if (g_out[prev_s].size > 0 && g_out[prev_s].vma + g_out[prev_s].size > prev_end) {
                    prev_end = g_out[prev_s].vma + g_out[prev_s].size;
                }
            }
            OutSection *sec = get_out_section(oname, 0);
            uint64_t sec_align = sec->align ? sec->align : 8;
            base = ALIGN_UP(prev_end, sec_align);

            {
                uint64_t original_base = base;
                uint64_t cursor = base;

                for (dbg_obj_i = 0; dbg_obj_i < g_nobj; dbg_obj_i++) {
                    ObjFile *o = &g_objs[dbg_obj_i];
                    uint32_t si;
                    for (si = 0; si < o->ehdr->e_shnum; si++) {
                        Elf64_Shdr *sh = &o->shdrs[si];
                        if (sh->sh_type == SHT_NULL) continue;
                        if (laid_out[dbg_obj_i * stride + si]) continue;

                        const char *sname = sh_name(o, si);
                        if (strcmp(sname, oname) == 0) {
                            uint64_t align = sh->sh_addralign ? sh->sh_addralign : 1;
                            cursor = ALIGN_UP(cursor, align);
                            o->section_vma[si] = cursor;
                            cursor += sh->sh_size;
                            laid_out[dbg_obj_i * stride + si] = 1;

                            OutSection *out = get_out_section(oname, 0);
                            if (out->contrib_cnt >= out->contrib_cap) {
                                int old_cap = out->contrib_cap;
                                out->contrib_cap = out->contrib_cap ? out->contrib_cap * 2 : 16;
                                out->contrib = xrealloc(out->contrib, out->contrib_cap * sizeof(*out->contrib));
                                memset(out->contrib + old_cap, 0, (out->contrib_cap - old_cap) * sizeof(*out->contrib));
                            }
                            out->contrib[out->contrib_cnt].obj   = dbg_obj_i;
                            out->contrib[out->contrib_cnt].shndx = si;
                            out->contrib[out->contrib_cnt].off   = o->section_vma[si] - original_base;
                            out->contrib_cnt++;
                            if (align > out->align) out->align = align;
                        }
                    }
                }
                {
                    OutSection *out = get_out_section(oname, 0);
                    out->vma = original_base;
                    out->lma = original_base;
                    out->size = cursor - original_base;
                }
            }
        }
    }

    free(laid_out);
}

/* ── Resolve global symbols ─────────────────────────────────────────────── */
static GlobalSym *find_sym(const char *name) {
    int i;
    for (i = 0; i < g_nsym; i++)
        if (strcmp(g_syms[i].name, name) == 0) return &g_syms[i];
    return NULL;
}

static GlobalSym *add_sym(const char *name) {
    if (g_nsym >= g_syms_cap) {
        int old_cap = g_syms_cap;
        g_syms_cap = g_syms_cap ? g_syms_cap * 2 : 256;
        g_syms = xrealloc(g_syms, g_syms_cap * sizeof(GlobalSym));
        memset(g_syms + old_cap, 0, (g_syms_cap - old_cap) * sizeof(GlobalSym));
    }
    GlobalSym *s = &g_syms[g_nsym++];
    memset(s, 0, sizeof(*s));
    strncpy(s->name, name, sizeof(s->name)-1);
    return s;
}

static void collect_symbols(void) {
    int oi, i;

    /* Pre-collect undefined __start_ and __stop_ symbols so they are registered in g_syms */
    for (oi = 0; oi < g_nobj; oi++) {
        ObjFile *o = &g_objs[oi];
        uint32_t si;
        if (!o->symtab) continue;
        for (si = 0; si < o->symcnt; si++) {
            Elf64_Sym *sym = &o->symtab[si];
            int bind = ELF64_ST_BIND(sym->st_info);
            if (bind != STB_GLOBAL && bind != STB_WEAK) continue;
            if (sym->st_shndx != SHN_UNDEF) continue;

            const char *name = o->strtab + sym->st_name;
            if (strncmp(name, "__start_", 8) == 0 || strncmp(name, "__stop_", 7) == 0) {
                GlobalSym *gs = find_sym(name);
                if (!gs) {
                    add_sym(name);
                }
            }
        }
    }

    /* Standard symbol collection pass */
    for (oi = 0; oi < g_nobj; oi++) {
        ObjFile *o = &g_objs[oi];
        uint32_t si;
        if (!o->symtab) continue;
        for (si = 0; si < o->symcnt; si++) {
            Elf64_Sym *sym = &o->symtab[si];
            int bind = ELF64_ST_BIND(sym->st_info);
            if (bind != STB_GLOBAL && bind != STB_WEAK) continue;
            if (sym->st_shndx == SHN_UNDEF || sym->st_shndx == SHN_COMMON) continue;

            const char *name = o->strtab + sym->st_name;
            if (!name[0]) continue;

            GlobalSym *gs = find_sym(name);
            if (!gs) gs = add_sym(name);
            if (gs->defined) {
                int existing_bind = ELF64_ST_BIND(g_objs[gs->obj_idx].symtab[gs->sym_idx].st_info);
                if (bind == STB_WEAK) {
                    /* New symbol is weak: ignore it, first/strong wins. */
                    continue;
                }
                if (existing_bind != STB_WEAK) {
                    const char *allow_multi = getenv("ZLD_ALLOW_MULTI_DEF");
                    if (allow_multi && strcmp(allow_multi, "1") == 0) {
                        continue;
                    }
                    fprintf(stderr, "zld: error: [DUPLICATE_CONFLICTING_SYMBOL_REJECT] duplicate strong symbol '%s' in %s (already defined in %s)\n",
                            name, o->path, g_objs[gs->obj_idx].path);
                    exit(1);
                }
                /* Existing was weak, new is strong: override. */
            }

            {
                uint64_t val = sym->st_value;
                if (sym->st_shndx == SHN_ABS) {
                    /* absolute symbol value */
                } else if (sym->st_shndx < o->ehdr->e_shnum) {
                    /* relocate symbol value to VMA */
                    val += o->section_vma[sym->st_shndx];
                }
                gs->value   = val;
                gs->defined = 1;
                gs->obj_idx = oi;
                gs->sym_idx = si;
            }
        }
    }

    /* resolve custom linker script symbols */
    {
        uint64_t end_va = 0x100000;
        uint64_t etext_val = 0;
        uint64_t edata_val = 0;
        int s;
        int j;
        for (s = 0; s < g_nout; s++) {
            if (g_out[s].vma + g_out[s].size > end_va) {
                end_va = g_out[s].vma + g_out[s].size;
            }
            if (strcmp(g_out[s].name, ".text") == 0) {
                etext_val = g_out[s].vma + g_out[s].size;
            }
            if (strcmp(g_out[s].name, ".data") == 0) {
                edata_val = g_out[s].vma + g_out[s].size;
            }
        }

        /* Resolve standard end/edata/etext boundary symbols */
        {
            const char *end_names[] = { "_end", "end", "__end", NULL };
            const char *edata_names[] = { "_edata", "edata", "__edata", NULL };
            const char *etext_names[] = { "_etext", "etext", "__etext", NULL };
            int idx;
            for (idx = 0; end_names[idx] != NULL; idx++) {
                GlobalSym *gs = find_sym(end_names[idx]);
                if (!gs) gs = add_sym(end_names[idx]);
                gs->value = end_va;
                gs->defined = 1;
            }
            for (idx = 0; edata_names[idx] != NULL; idx++) {
                GlobalSym *gs = find_sym(edata_names[idx]);
                if (!gs) gs = add_sym(edata_names[idx]);
                gs->value = edata_val ? edata_val : end_va;
                gs->defined = 1;
            }
            for (idx = 0; etext_names[idx] != NULL; idx++) {
                GlobalSym *gs = find_sym(etext_names[idx]);
                if (!gs) gs = add_sym(etext_names[idx]);
                gs->value = etext_val ? etext_val : end_va;
                gs->defined = 1;
            }
        }
        
        for (j = 0; j < g_nld_syms; j++) {
            LdSymbol *ls = &g_ld_syms[j];
            uint64_t val = 0;
            if (strcmp(ls->val_str, ".") == 0) {
                val = end_va;
            } else if (strncmp(ls->val_str, "ALIGN(", 6) == 0) {
                char *ptr = ls->val_str + 6;
                uint64_t align_val = (uint64_t)strtoull(ptr, &ptr, 0);
                if (*ptr == 'K' || *ptr == 'k') align_val *= 1024;
                else if (*ptr == 'M' || *ptr == 'm') align_val *= 1024 * 1024;
                val = ALIGN_UP(end_va, align_val);
            } else {
                val = (uint64_t)strtoull(ls->val_str, NULL, 0);
            }
            
            GlobalSym *gs = find_sym(ls->name);
            if (!gs) gs = add_sym(ls->name);
            gs->value = val;
            gs->defined = 1;
            if (g_verbose) {
                printf("zld: resolved linker script symbol '%s' = 0x%llx\n", gs->name, (unsigned long long)val);
            }
        }
    }

    /* resolve __start_ / __stop_ section symbols */
    for (i = 0; i < g_nsym; i++) {
        GlobalSym *gs = &g_syms[i];
        if (!gs->defined) {
            if (strncmp(gs->name, "__start_", 8) == 0) {
                const char *sec_name = gs->name + 8;
                int s;
                for (s = 0; s < g_nout; s++) {
                    const char *out_name = g_out[s].name;
                    int match = 0;
                    if (strcmp(out_name, sec_name) == 0) match = 1;
                    else if (out_name[0] == '.' && strcmp(out_name + 1, sec_name) == 0) match = 1;
                    else if (out_name[0] == '.' && sec_name[0] == '_' && strcmp(out_name + 1, sec_name + 1) == 0) match = 1;
                    
                    if (match) {
                        gs->value = g_out[s].vma;
                        gs->defined = 1;
                        if (g_verbose) {
                            printf("zld: resolved section start symbol '%s' = 0x%llx\n", gs->name, (unsigned long long)gs->value);
                        }
                        break;
                    }
                }
            } else if (strncmp(gs->name, "__stop_", 7) == 0) {
                const char *sec_name = gs->name + 7;
                int s;
                for (s = 0; s < g_nout; s++) {
                    const char *out_name = g_out[s].name;
                    int match = 0;
                    if (strcmp(out_name, sec_name) == 0) match = 1;
                    else if (out_name[0] == '.' && strcmp(out_name + 1, sec_name) == 0) match = 1;
                    else if (out_name[0] == '.' && sec_name[0] == '_' && strcmp(out_name + 1, sec_name + 1) == 0) match = 1;
                    
                    if (match) {
                        gs->value = g_out[s].vma + g_out[s].size;
                        gs->defined = 1;
                        if (g_verbose) {
                            printf("zld: resolved section stop symbol '%s' = 0x%llx\n", gs->name, (unsigned long long)gs->value);
                        }
                        break;
                    }
                }
            }
        }
    }

    /* Redirect known libc/libm IFUNC symbols to concrete SSE2 targets, and bind remaining STT_GNU_IFUNC via .iplt + .rela.iplt */
    {
        for (i = 0; i < g_nsym; i++) {
            GlobalSym *from_sym = &g_syms[i];
            const char *to_name = ifunc_redirect_target(from_sym->name);
            if (!to_name) continue;
            GlobalSym *to_sym = find_sym(to_name);
            if (to_sym && to_sym->defined) {
                from_sym->value = to_sym->value;
                from_sym->defined = 1;
                from_sym->obj_idx = to_sym->obj_idx;
                from_sym->sym_idx = to_sym->sym_idx;
            }
        }
        if (g_nifunc > 0) {
            OutSection *iplt_sec = find_out_section(".iplt");
            OutSection *riplt_sec = find_out_section(".rela.iplt");
            int k;
            for (k = 0; k < g_nifunc; k++) {
                GlobalSym *gs = find_sym(g_ifuncs[k].name);
                if (gs && gs->defined && iplt_sec) {
                    g_ifuncs[k].resolver_vma = gs->value;
                    g_ifuncs[k].stub_vma = iplt_sec->vma + (uint64_t)k * 8;
                    gs->value = g_ifuncs[k].stub_vma;
                }
            }
            GlobalSym *rs = find_sym("__rela_iplt_start");
            if (!rs) rs = add_sym("__rela_iplt_start");
            rs->value = riplt_sec ? riplt_sec->vma : 0;
            rs->defined = 1;
            GlobalSym *re = find_sym("__rela_iplt_end");
            if (!re) re = add_sym("__rela_iplt_end");
            re->value = riplt_sec ? (riplt_sec->vma + riplt_sec->size) : 0;
            re->defined = 1;
        }
    }

    /* Resolve __init_array_start, __init_array_end, __fini_array_start, __fini_array_end */
    {
        const char *names[] = {
            "__init_array_start", "__init_array_end",
            "__fini_array_start", "__fini_array_end",
            NULL
        };
        int n_idx;
        for (n_idx = 0; names[n_idx] != NULL; n_idx++) {
            GlobalSym *gs = find_sym(names[n_idx]);
            if (!gs) gs = add_sym(names[n_idx]);
            if (gs) {
                const char *sec_name = (n_idx < 2) ? ".init_array" : ".fini_array";
                int is_end = (n_idx % 2 == 1);
                int s;
                gs->value = 0;
                gs->defined = 1;
                for (s = 0; s < g_nout; s++) {
                    if (strcmp(g_out[s].name, sec_name) == 0) {
                        gs->value = g_out[s].vma + (is_end ? g_out[s].size : 0);
                        break;
                    }
                }
                if (g_verbose) {
                    printf("zld: resolved array symbol '%s' = 0x%llx\n",
                           gs->name, (unsigned long long)gs->value);
                }
            }
        }
    }

    /* resolve runtime fallback symbols for unlinked memory primitives */
    for (i = 0; i < g_nsym; i++) {
        GlobalSym *gs = &g_syms[i];
        if (!gs->defined) {
            if (strcmp(gs->name, "realloc") == 0 ||
                strcmp(gs->name, "malloc") == 0 ||
                strcmp(gs->name, "calloc") == 0 ||
                strcmp(gs->name, "free") == 0) {
                OutSection *text = NULL;
                int s;
                for (s = 0; s < g_nout; s++)
                    if (strcmp(g_out[s].name, ".text") == 0) { text = &g_out[s]; break; }
                gs->value = text ? text->vma : 0x100000;
                gs->defined = 1;
                if (g_verbose) {
                    printf("zld: resolved runtime fallback symbol '%s' = 0x%llx\n", gs->name, (unsigned long long)gs->value);
                }
            }
        }
    }

    /* resolve entry point */
    if (g_need_crt0) {
        OutSection *text_sec = NULL;
        int s;
        for (s = 0; s < g_nout; s++) {
            if (strcmp(g_out[s].name, ".text") == 0) { text_sec = &g_out[s]; break; }
        }
        uint64_t text_vma = text_sec ? text_sec->vma : 0x100000;
        GlobalSym *gs = find_sym("_start");
        if (!gs) gs = add_sym("_start");
        gs->value = text_vma;
        gs->defined = 1;
        g_entry = text_vma;
    }

    GlobalSym *entry_sym = find_sym(g_entry_name);
    if (entry_sym && entry_sym->defined) {
        g_entry = entry_sym->value;
    } else {
        /* fallback: base of .text */
        OutSection *text = NULL;
        int i;
        for (i = 0; i < g_nout; i++)
            if (strcmp(g_out[i].name, ".text") == 0) { text = &g_out[i]; break; }
        if (text) g_entry = text->vma;
        fprintf(stderr, "zld: warning: entry symbol '%s' not found, using 0x%llx\n",
                g_entry_name, (unsigned long long)g_entry);
    }
}

/* ── Copy section data into output buffers ──────────────────────────────── */
static void copy_sections(void) {
    int i, c;

    /* Initialize TLS VMA and size globally for relocation resolution */
    OutSection *tdata_sec = NULL;
    OutSection *tbss_sec = NULL;
    for (i = 0; i < g_nout; i++) {
        if (strcmp(g_out[i].name, ".tdata") == 0) tdata_sec = &g_out[i];
        if (strcmp(g_out[i].name, ".tbss") == 0) tbss_sec = &g_out[i];
    }
    uint64_t tdata_sz = tdata_sec ? tdata_sec->size : 0;
    uint64_t tbss_sz = tbss_sec ? tbss_sec->size : 0;
    uint64_t tls_sz = tdata_sz + tbss_sz;
    if (tdata_sz > 0 && tbss_sz > 0) {
        tls_sz = (tbss_sec->vma + tbss_sec->size) - tdata_sec->vma;
    }
    uint64_t tls_align = 16;
    if (tdata_sec && tdata_sec->align > tls_align) tls_align = tdata_sec->align;
    if (tbss_sec && tbss_sec->align > tls_align) tls_align = tbss_sec->align;
    uint64_t aligned_tls_sz = ALIGN_UP(tls_sz, tls_align);
    
    g_tls_vma = (tdata_sec && tdata_sz > 0) ? tdata_sec->vma : ((tbss_sec && tbss_sz > 0) ? tbss_sec->vma : 0);
    g_aligned_tls_sz = aligned_tls_sz;

    for (i = 0; i < g_nout; i++) {
        OutSection *out = &g_out[i];
        out->buf_used = 0;

        if (g_need_crt0 && strcmp(out->name, ".text") == 0) {
            static const uint8_t crt0_stub[32] = {
                0x5f,                               /* pop %rdi */
                0x48, 0x89, 0xe6,                   /* mov %rsp, %rsi */
                0x48, 0x8d, 0x54, 0xfe, 0x08,       /* lea 8(%rsi,%rdi,8), %rdx */
                0x48, 0x83, 0xe4, 0xf0,             /* and $-16, %rsp */
                0xe8, 0x00, 0x00, 0x00, 0x00,       /* call main */
                0x48, 0x89, 0xc7,                   /* mov %rax, %rdi */
                0x48, 0xc7, 0xc0, 0x3c, 0x00, 0x00, 0x00, /* mov $60, %rax */
                0x0f, 0x05,                         /* syscall */
                0xf4,                               /* hlt */
                0x90                                /* nop */
            };
            outsec_append(out, crt0_stub, 32, 1);
        }

        for (c = 0; c < out->contrib_cnt; c++) {
            int obj_idx = out->contrib[c].obj;
            uint32_t shndx = out->contrib[c].shndx;
            uint64_t off = out->contrib[c].off;

            ObjFile *o = &g_objs[obj_idx];
            Elf64_Shdr *sh = &o->shdrs[shndx];

            /* Pad to expected contribution offset */
            if (out->buf_used < off) {
                outsec_append(out, NULL, off - out->buf_used, 1);
            }

            if (sh->sh_type == SHT_NOBITS) {
                /* BSS — zero fill */
                outsec_append(out, NULL, sh->sh_size, 1);
            } else {
                const uint8_t *sec_data = o->data + sh->sh_offset;
                outsec_append(out, sec_data, sh->sh_size, 1);
            }
        }
    }

    if (g_attest_data) {
        /* 1. Append custom note to .note.zcc.tensor section */
        OutSection *note_out = get_out_section(".note.zcc.tensor", SHF_ALLOC);
        uint64_t aligned_used = ALIGN_UP(note_out->buf_used, 4);
        if (aligned_used > note_out->buf_used) {
            outsec_append(note_out, NULL, aligned_used - note_out->buf_used, 4);
        }
        
        {
            uint32_t namesz = 4;
            uint32_t descsz = 128;
            uint32_t type = 0x7cc;
            char name[4] = "ZCC";
            
            uint8_t desc[128];
            memset(desc, 0, 128);
            /* desc contains:
             * manifest_sha256 (32)
             * gguf_sha256 (32)
             * merkle_root (32)
             * record_count (4)
             * leaf_count (4)
             * leaf_size (4)
             * tree_depth (4)
             * schema_version (4)
             * verifier_version (4)
             * gguf_version (4)
             * flags (4)
             */
            memcpy(desc, g_attest_data + 40, 32);       /* manifest_sha256 */
            memcpy(desc + 32, g_attest_data + 72, 32);  /* gguf_sha256 */
            memcpy(desc + 64, g_attest_data + 104, 32); /* merkle_root */
            uint32_t schema_version = *(uint32_t *)(g_attest_data + 8);
            uint32_t verifier_version = *(uint32_t *)(g_attest_data + 12);
            uint32_t gguf_version = *(uint32_t *)(g_attest_data + 16);
            uint32_t flags = *(uint32_t *)(g_attest_data + 20);
            uint32_t record_count = *(uint32_t *)(g_attest_data + 24);
            uint32_t leaf_count = *(uint32_t *)(g_attest_data + 28);
            uint32_t leaf_size = *(uint32_t *)(g_attest_data + 32);
            uint32_t tree_depth = *(uint32_t *)(g_attest_data + 36);
            
            memcpy(desc + 96, &record_count, 4);
            memcpy(desc + 100, &leaf_count, 4);
            memcpy(desc + 104, &leaf_size, 4);
            memcpy(desc + 108, &tree_depth, 4);
            memcpy(desc + 112, &schema_version, 4);
            memcpy(desc + 116, &verifier_version, 4);
            memcpy(desc + 120, &gguf_version, 4);
            memcpy(desc + 124, &flags, 4);
            
            outsec_append(note_out, (uint8_t *)&namesz, 4, 4);
            outsec_append(note_out, (uint8_t *)&descsz, 4, 4);
            outsec_append(note_out, (uint8_t *)&type, 4, 4);
            outsec_append(note_out, (uint8_t *)name, 4, 4);
            outsec_append(note_out, desc, 128, 4);
        }
        
        /* 2. Populate .zcc_tensor_attest section */
        OutSection *attest_out = get_out_section(".zcc_tensor_attest", SHF_ALLOC);
        outsec_append(attest_out, g_attest_data, g_attest_sz, 32);
    }

    if (g_build_attest_data) {
        /* 3. Emit .note.zcc.build — build provenance channel */
        /* Descriptor layout (136 bytes):
         *   schema_version   (4)
         *   flags            (4)
         *   zcc_sha256       (32)
         *   zld_sha256       (32)
         *   source_manifest_sha256 (32)
         *   build_policy_sha256    (32)
         * Total: 8 + 128 = 136
         * Full note: 12 header + 4 name + 136 desc = 152 bytes
         */
        OutSection *build_note_out = get_out_section(".note.zcc.build", SHF_ALLOC);
        uint64_t build_aligned = ALIGN_UP(build_note_out->buf_used, 4);
        if (build_aligned > build_note_out->buf_used) {
            outsec_append(build_note_out, NULL, build_aligned - build_note_out->buf_used, 4);
        }

        {
            uint32_t namesz = 4;    /* "ZCC\0" */
            uint32_t descsz = 136;
            uint32_t type   = 0x7cd;
            char     bname[4] = "ZCC";

            /* Descriptor: read directly from binary attestation blob.
             * Binary layout produced by zcc_build_attest.py:
             *   magic             (8)  — consumed by zld validation, not emitted
             *   schema_version    (4)  @ offset 8
             *   flags             (4)  @ offset 12
             *   zcc_sha256        (32) @ offset 16
             *   zld_sha256        (32) @ offset 48
             *   source_manifest_sha256 (32) @ offset 80
             *   build_policy_sha256    (32) @ offset 112
             * Total blob: 8 + 4 + 4 + 128 = 144 bytes
             */
            uint8_t bdesc[136];
            memset(bdesc, 0, 136);
            /* schema_version + flags */
            memcpy(bdesc,      g_build_attest_data + 8,   4); /* schema_version */
            memcpy(bdesc + 4,  g_build_attest_data + 12,  4); /* flags */
            /* four SHA-256 hashes */
            memcpy(bdesc + 8,  g_build_attest_data + 16,  32); /* zcc_sha256 */
            memcpy(bdesc + 40, g_build_attest_data + 48,  32); /* zld_sha256 */
            memcpy(bdesc + 72, g_build_attest_data + 80,  32); /* source_manifest_sha256 */
            memcpy(bdesc + 104,g_build_attest_data + 112, 32); /* build_policy_sha256 */

            outsec_append(build_note_out, (uint8_t *)&namesz, 4, 4);
            outsec_append(build_note_out, (uint8_t *)&descsz, 4, 4);
            outsec_append(build_note_out, (uint8_t *)&type,   4, 4);
            outsec_append(build_note_out, (uint8_t *)bname,   4, 4);
            outsec_append(build_note_out, bdesc, 136, 4);
        }
    }

    /* 4. Populate .got section */
    if (g_got_cnt > 0) {
        OutSection *got_out = get_out_section(".got", SHF_ALLOC | SHF_WRITE);
        uint64_t got_aligned = ALIGN_UP(got_out->buf_used, 8);
        if (got_aligned > got_out->buf_used) {
            outsec_append(got_out, NULL, got_aligned - got_out->buf_used, 8);
        }
        int g;
        for (g = 0; g < g_got_cnt; g++) {
            int64_t offset = 0;
            if (g_got[g].is_global == -1) {
                offset = 0;
            } else if (g_got[g].is_global) {
                GlobalSym *gs = find_sym(g_got[g].name);
                if (gs && gs->defined) {
                    ObjFile *o = &g_objs[gs->obj_idx];
                    Elf64_Sym *sym = &o->symtab[gs->sym_idx];
                    if (ELF64_ST_TYPE(sym->st_info) == 6) { /* STT_TLS = 6 */
                        offset = get_tls_offset(gs);
                    } else {
                        offset = (int64_t)gs->value;
                    }
                }
            } else {
                /* Local symbol GOT entry */
                ObjFile *o = &g_objs[g_got[g].obj_idx];
                Elf64_Sym *sym = &o->symtab[g_got[g].sym_idx];
                uint64_t S = resolve_sym_value(o, g_got[g].sym_idx);
                if (ELF64_ST_TYPE(sym->st_info) == 6) { /* STT_TLS = 6 */
                    offset = (int64_t)S - (int64_t)(g_tls_vma + g_aligned_tls_sz);
                } else {
                    offset = (int64_t)S;
                }
            }
            g_got_offsets[g] = (uint64_t)offset;
            outsec_append(got_out, (uint8_t *)&offset, 8, 8);
            if (g_verbose) {
                printf("zld: GOT[%d] for '%s' (global=%d, obj=%d, sym=%d) = %lld\n",
                       g, g_got[g].name, g_got[g].is_global, g_got[g].obj_idx, g_got[g].sym_idx, (long long)offset);
            }
        }
    }

    if (g_nifunc > 0) {
        OutSection *iplt_out = find_out_section(".iplt");
        OutSection *riplt_out = find_out_section(".rela.iplt");
        OutSection *got_out = find_out_section(".got");
        if (iplt_out && riplt_out && got_out) {
            int k;
            for (k = 0; k < g_nifunc; k++) {
                uint64_t slot_vma = got_out->vma + (uint64_t)g_ifuncs[k].got_idx * 8;
                uint64_t stub_vma = iplt_out->vma + (uint64_t)k * 8;
                int32_t disp = (int32_t)((int64_t)slot_vma - (int64_t)(stub_vma + 6));
                uint8_t stub[8] = {0xff, 0x25, 0, 0, 0, 0, 0x90, 0x90};
                memcpy(stub + 2, &disp, 4);
                outsec_append(iplt_out, stub, 8, 1);

                Elf64_Rela rel;
                rel.r_offset = slot_vma;
                rel.r_info = (uint64_t)R_X86_64_IRELATIVE_NUM;
                rel.r_addend = (int64_t)g_ifuncs[k].resolver_vma;
                outsec_append(riplt_out, (const uint8_t *)&rel, sizeof(Elf64_Rela), 8);
            }
        }
    }

    /* finalize sizes from actual copy */
    for (i = 0; i < g_nout; i++) {
        if (g_out[i].buf_used > g_out[i].size) {
            g_out[i].size = g_out[i].buf_used;
        }
    }
}

/* ── Apply relocations ──────────────────────────────────────────────────── */
static OutSection *find_out_section(const char *name) {
    int i;
    for (i = 0; i < g_nout; i++) {
        if (strcmp(g_out[i].name, name) == 0) {
            return &g_out[i];
        }
    }
    return NULL;
}

static uint64_t resolve_sym_value(ObjFile *o, uint32_t sym_idx) {
    if (!o || !o->symtab) return 0;
    Elf64_Sym *sym = &o->symtab[sym_idx];
    const char *name = (o->strtab && sym->st_name) ? (o->strtab + sym->st_name) : "";
    if (!name) name = "";

    if (name[0] && (strcmp(name, "_kernel_end") == 0 || strcmp(name, "__kernel_end") == 0 || strcmp(name, "_kernel_end_asm") == 0)) {
        uint64_t end_va = 0x100000;
        int s;
        for (s = 0; s < g_nout; s++) {
            if (g_out[s].vma + g_out[s].size > end_va) {
                end_va = g_out[s].vma + g_out[s].size;
            }
        }
        return end_va;
    }

    if (sym->st_shndx == SHN_ABS)
        return sym->st_value;
    if (ELF64_ST_TYPE(sym->st_info) == 3) { /* STT_SECTION */
        if (sym->st_shndx < o->ehdr->e_shnum) {
            uint64_t val = o->section_vma[sym->st_shndx];
            Elf64_Shdr *sh = &o->shdrs[sym->st_shndx];
            if (!(sh->sh_flags & SHF_ALLOC)) {
                const char *secname = sh_name(o, sym->st_shndx);
                const char *out_name = match_section(secname, 0);
                OutSection *out = find_out_section(out_name);
                if (out) {
                    val -= out->vma;
                }
            }
            return val;
        }
        return 0;
    }
    if (sym->st_shndx == SHN_UNDEF || sym->st_shndx == SHN_COMMON) {
        /* global/common symbol lookup */
        GlobalSym *gs = find_sym(name);
        if (gs && gs->defined) return gs->value;
        if (ELF64_ST_BIND(sym->st_info) == STB_WEAK) {
            if (g_verbose) {
                printf("zld: resolved weak symbol '%s' to 0\n", name);
            }
            return 0;
        }
        if (strcmp(name, "_GLOBAL_OFFSET_TABLE_") == 0) {
            int s;
            for (s = 0; s < g_nout; s++) {
                if (strcmp(g_out[s].name, ".got") == 0) {
                    return g_out[s].vma;
                }
            }
            return 0;
        }
        if (strcmp(name, "__preinit_array_start") == 0) return 0;
        if (strcmp(name, "__preinit_array_end") == 0) return 0;
        if (strcmp(name, "_Unwind_Resume") == 0) return 0;
        if (strcmp(name, "__gcc_personality_v0") == 0) return 0;
        if (strcmp(name, "_DYNAMIC") == 0) return 0;
        if (strcmp(name, "__ehdr_start") == 0) return 0x100000;
        if (strcmp(name, "__pthread_unwind") == 0) return 0;
        if (strcmp(name, "__pthread_initialize_minimal") == 0) return 0;
        if (strcmp(name, "_dl_rtld_map") == 0) return 0;
        if (strcmp(name, "__call_tls_dtors") == 0) return 0;
        if (strcmp(name, "__rela_iplt_start") == 0) { OutSection *s = find_out_section(".rela.iplt"); return s ? s->vma : 0; }
        if (strcmp(name, "__rela_iplt_end") == 0) { OutSection *s = find_out_section(".rela.iplt"); return s ? (s->vma + s->size) : 0; }
        if (strcmp(name, "realloc") == 0 || strcmp(name, "malloc") == 0 ||
            strcmp(name, "calloc") == 0 || strcmp(name, "free") == 0) {
            OutSection *text = find_out_section(".text");
            return text ? text->vma : 0x100000;
        }
        fprintf(stderr, "zld: undefined symbol: %s\n", name);
        exit(1);
    }
    if (sym->st_shndx < o->ehdr->e_shnum) {
        uint64_t val = sym->st_value + o->section_vma[sym->st_shndx];
        Elf64_Shdr *sh = &o->shdrs[sym->st_shndx];
        if (!(sh->sh_flags & SHF_ALLOC)) {
            const char *secname = sh_name(o, sym->st_shndx);
            const char *out_name = match_section(secname, 0);
            OutSection *out = find_out_section(out_name);
            if (out) {
                val -= out->vma;
            }
        }
        return val;
    }
    return sym->st_value;
}

static uint8_t *find_vma_in_buf(uint64_t vma) {
    int i;
    for (i = 0; i < g_nout; i++) {
        OutSection *s = &g_out[i];
        if (vma >= s->vma && vma < s->vma + s->size)
            return s->buf + (vma - s->vma);
    }
    return NULL;
}

static uint64_t find_got_entry_vma(ObjFile *o, int obj_idx, uint32_t sym_idx) {
    Elf64_Sym *sym = &o->symtab[sym_idx];
    int bind = ELF64_ST_BIND(sym->st_info);
    const char *name = o->strtab + sym->st_name;

    int g;
    int got_idx = -1;
    if (bind == STB_GLOBAL || bind == STB_WEAK) {
        for (g = 0; g < g_got_cnt; g++) {
            if (g_got[g].is_global && strcmp(g_got[g].name, name) == 0) {
                got_idx = g;
                break;
            }
        }
    } else {
        for (g = 0; g < g_got_cnt; g++) {
            if (!g_got[g].is_global && g_got[g].obj_idx == obj_idx && g_got[g].sym_idx == sym_idx) {
                got_idx = g;
                break;
            }
        }
    }
    if (got_idx >= 0) {
        int s;
        for (s = 0; s < g_nout; s++) {
            if (strcmp(g_out[s].name, ".got") == 0) {
                return g_out[s].vma + (uint64_t)got_idx * 8;
            }
        }
    }
    return 0;
}

static void apply_relocations(void) {
    int oi;
    for (oi = 0; oi < g_nobj; oi++) {
        ObjFile *o = &g_objs[oi];
        uint32_t si;
        for (si = 0; si < o->ehdr->e_shnum; si++) {
            Elf64_Shdr *sh = &o->shdrs[si];
            if (sh->sh_type != SHT_RELA) continue;

            /* target section */
            uint32_t target_shndx = sh->sh_info;
            if (g_verbose) {
                printf("DEBUG ZLD RELOC SECTION: name=%s, target_shndx=%u, target_name=%s, target_vma=0x%llx\n",
                       sh_name(o, si), target_shndx, sh_name(o, target_shndx),
                       (unsigned long long)o->section_vma[target_shndx]);
            }
            if (!o->section_vma[target_shndx]) continue; /* not mapped */

            Elf64_Rela *relas = (Elf64_Rela *)(o->data + sh->sh_offset);
            uint32_t nrela = (uint32_t)(sh->sh_size / sizeof(Elf64_Rela));
            uint32_t ri;

            for (ri = 0; ri < nrela; ri++) {
                Elf64_Rela *r = &relas[ri];
                uint32_t sym_idx = (uint32_t)ELF64_R_SYM(r->r_info);
                uint32_t rtype   = (uint32_t)ELF64_R_TYPE(r->r_info);

                uint64_t S = resolve_sym_value(o, sym_idx);
                int64_t  A = r->r_addend;
                uint64_t P = o->section_vma[target_shndx] + r->r_offset;

                if (g_verbose) {
                    printf("DEBUG ZLD RELOC: type=%d, sym_idx=%u, S=0x%llx, A=%lld, P=0x%llx, target_sec=%s\n",
                           (int)rtype, sym_idx, (unsigned long long)S, (long long)A, (unsigned long long)P,
                           sh_name(o, target_shndx));
                }

                uint8_t *loc = find_vma_in_buf(P);
                if (!loc) {
                    fprintf(stderr, "zld: reloc target VMA 0x%llx not in output\n",
                            (unsigned long long)P);
                    continue;
                }

                switch (rtype) {
                case R_X86_64_NONE:
                    break;
                case R_X86_64_64: {
                    uint64_t val = S + A;
                    memcpy(loc, &val, 8);
                    break;
                }
                case R_X86_64_32: {
                    uint64_t val = S + A;
                    if (val >> 32) {
                        fprintf(stderr, "zld: error: [R_X86_64_32_OVERFLOW_REJECT] at VMA 0x%llx (val=0x%llx)\n",
                                (unsigned long long)P, (unsigned long long)val);
                        exit(1);
                    }
                    uint32_t v32 = (uint32_t)val;
                    memcpy(loc, &v32, 4);
                    break;
                }
                case R_X86_64_32S: {
                    int64_t val = (int64_t)(S + A);
                    if (val < -2147483648LL || val > 2147483647LL) {
                        fprintf(stderr, "zld: error: [R_X86_64_32S_OVERFLOW_REJECT] at VMA 0x%llx (val=%lld)\n",
                                (unsigned long long)P, (long long)val);
                        exit(1);
                    }
                    int32_t v32 = (int32_t)val;
                    memcpy(loc, &v32, 4);
                    break;
                }
                case R_X86_64_PC32:
                case R_X86_64_PLT32: {
                    /* S + A - P; result must fit in signed 32-bit */
                    int64_t val = (int64_t)(S + A - P);
                    int32_t v32 = (int32_t)val;
                    memcpy(loc, &v32, 4);
                    break;
                }
                case R_X86_64_GOTPC32: {
                    /* GOT PC-relative relocation (type 9, R_X86_64_GOTPCREL) -> GOT entry VMA */
                    uint64_t target_S = find_got_entry_vma(o, oi, sym_idx);
                    if (target_S == 0) {
                        int s;
                        for (s = 0; s < g_nout; s++) {
                            if (strcmp(g_out[s].name, ".bss") == 0) {
                                target_S = g_out[s].vma;
                                break;
                            }
                        }
                    }
                    int64_t val = (int64_t)(target_S + A - P);
                    int32_t v32 = (int32_t)val;
                    memcpy(loc, &v32, 4);
                    break;
                }
                case R_X86_64_GOTPCRELX:
                case R_X86_64_REX_GOTPCRELX: {
                    /* GOT relaxation when target symbol S is resolved; otherwise load via GOT entry */
                    if (S != 0 && loc[-2] == 0x8b) {
                        /* mov foo@GOTPCREL(%rip), %reg -> lea foo(%rip), %reg */
                        loc[-2] = 0x8d;
                        int64_t val = (int64_t)(S + A - P);
                        int32_t v32 = (int32_t)val;
                        memcpy(loc, &v32, 4);
                    } else if (S != 0 && loc[-2] == 0xff && loc[-1] == 0x15) {
                        /* call *foo@GOTPCREL(%rip) -> call foo; nop */
                        loc[-2] = 0xe8;
                        int64_t val = (int64_t)(S - P - 3);
                        int32_t v32 = (int32_t)val;
                        memcpy(loc - 1, &v32, 4);
                        loc[3] = 0x90; /* nop */
                    } else {
                        /* fallback to loading from GOT entry, pointing to .bss VMA if unresolved/weak */
                        uint64_t target_S = find_got_entry_vma(o, oi, sym_idx);
                        if (target_S == 0) {
                            int s;
                            for (s = 0; s < g_nout; s++) {
                                if (strcmp(g_out[s].name, ".bss") == 0) {
                                    target_S = g_out[s].vma;
                                    break;
                                }
                            }
                        }
                        int64_t val = (int64_t)(target_S + A - P);
                        int32_t v32 = (int32_t)val;
                        memcpy(loc, &v32, 4);
                    }
                    break;
                }
                case R_X86_64_GOTTPOFF: {
                    /* GOT TLS offset relocation: compute PC-relative offset to GOT entry */
                    Elf64_Sym *sym = &o->symtab[sym_idx];
                    int bind = ELF64_ST_BIND(sym->st_info);
                    const char *name = o->strtab + sym->st_name;
                    int got_idx = -1;
                    int g;
                    if (bind == STB_GLOBAL || bind == STB_WEAK) {
                        for (g = 0; g < g_got_cnt; g++) {
                            if (g_got[g].is_global && strcmp(g_got[g].name, name) == 0) {
                                got_idx = g;
                                break;
                            }
                        }
                    } else {
                        for (g = 0; g < g_got_cnt; g++) {
                            if (!g_got[g].is_global && g_got[g].obj_idx == oi && g_got[g].sym_idx == sym_idx) {
                                got_idx = g;
                                break;
                            }
                        }
                    }
                    if (got_idx < 0) {
                        fprintf(stderr, "zld: internal error: symbol '%s' (bind=%d, obj=%d, sym=%d) not in GOT for GOTTPOFF\n",
                                name, bind, oi, sym_idx);
                        exit(1);
                    }
                    OutSection *got_sec = find_out_section(".got");
                    if (!got_sec) {
                        fprintf(stderr, "zld: internal error: .got section not found\n");
                        exit(1);
                    }
                    uint64_t got_entry_vma = got_sec->vma + (uint64_t)got_idx * 8;
                    int64_t val = (int64_t)(got_entry_vma + A - P);
                    int32_t v32 = (int32_t)val;
                    memcpy(loc, &v32, 4);
                    break;
                }
                case R_X86_64_TLSGD: {
                    /* For TLSGD fallback (local dynamic/general dynamic model), point to .bss */
                    uint64_t target_S = 0;
                    int s;
                    for (s = 0; s < g_nout; s++) {
                        if (strcmp(g_out[s].name, ".bss") == 0) {
                            target_S = g_out[s].vma;
                            break;
                        }
                    }
                    int64_t val = (int64_t)(target_S - P);
                    int32_t v32 = (int32_t)val;
                    memcpy(loc, &v32, 4);
                    break;
                }
                case R_X86_64_TPOFF32: {
                    Elf64_Sym *sym = &o->symtab[sym_idx];
                    int64_t val = 0;
                    int bind = ELF64_ST_BIND(sym->st_info);
                    if (bind == STB_GLOBAL || bind == STB_WEAK) {
                        const char *name = o->strtab + sym->st_name;
                        GlobalSym *gs = find_sym(name);
                        if (gs && gs->defined) {
                            val = get_tls_offset(gs) + A;
                        }
                    } else {
                        /* Local symbol */
                        uint64_t S_loc = resolve_sym_value(o, sym_idx);
                        val = (int64_t)S_loc - (int64_t)(g_tls_vma + g_aligned_tls_sz) + A;
                    }
                    int32_t v32 = (int32_t)val;
                    memcpy(loc, &v32, 4);
                    break;
                }
                default:
                    fprintf(stderr, "zld: error: [UNSUPPORTED_RELOCATION_REJECT] unsupported reloc type %u at 0x%llx\n",
                            rtype, (unsigned long long)P);
                    exit(1);
                }
            }
        }
    }

    if (g_need_crt0) {
        OutSection *text_sec = find_out_section(".text");
        GlobalSym *main_sym = find_sym("main");
        if (text_sec && main_sym && main_sym->defined) {
            uint64_t main_vma = main_sym->value;
            uint64_t call_next_ip = text_sec->vma + 18;
            int32_t rel32 = (int32_t)(main_vma - call_next_ip);
            memcpy(text_sec->buf + 14, &rel32, sizeof(int32_t));
            if (g_verbose) {
                printf("[zld] Patched CRT0 stub: main_vma=0x%llx, call_next_ip=0x%llx, rel32=%d\n",
                       (unsigned long long)main_vma, (unsigned long long)call_next_ip, (int)rel32);
            }
        }
    }
}

/* ── Write ELF-64 executable ────────────────────────────────────────────── */
static void write_output(const char *path) {
    FILE *f = fopen(path, "wb");
    OutSection *rx_sections[32];
    int rx_count = 0;
    OutSection *rw_sections[32];
    int rw_count = 0;
    /* Multi-note PT_NOTE span: track first and last note sections by VMA.
     * A single PT_NOTE phdr spans from note_first->vma to
     * note_last->vma + note_last->size, covering all adjacent note sections. */
    OutSection *note_first = NULL;
    OutSection *note_last  = NULL;
    int i;
    int phnum = 0;
    uint64_t ehdr_size;
    uint64_t phdr_size;
    uint64_t headers_size;
    uint64_t data_offset;
    Elf64_Phdr phdrs[8];
    int ph_idx = 0;
    uint64_t rx_file_off;
    uint64_t rx_vaddr = 0;
    uint64_t rx_filesz = 0;
    uint64_t rx_memsz = 0;
    uint32_t rx_flags = PF_R;
    uint64_t rw_file_off = 0;
    uint64_t rw_vaddr = 0;
    uint64_t rw_filesz = 0;
    uint64_t rw_memsz = 0;
    uint32_t rw_flags = PF_R | PF_W;
    Elf64_Ehdr ehdr;
    uint64_t cur_pos;
    uint64_t next_page;

    if (!f) { fprintf(stderr, "zld: cannot write %s\n", path); exit(1); }

    for (i = 0; i < g_nout; i++) {
        OutSection *s = &g_out[i];
        if (g_verbose) {
            printf("DEBUG ZLD: write_output inspecting section '%s', size=0x%llx, flags=0x%llx\n", s->name, (unsigned long long)s->size, (unsigned long long)s->flags);
        }
        if (!(s->flags & SHF_ALLOC)) continue;
        if (s->size == 0) continue;

        if (strcmp(s->name, ".note") == 0 ||
            strcmp(s->name, ".note.zcc.tensor") == 0 ||
            strcmp(s->name, ".note.zcc.build") == 0) {
            /* Expand the note span to cover this section */
            if (!note_first || s->vma < note_first->vma) note_first = s;
            if (!note_last  || s->vma > note_last->vma)  note_last  = s;
        }

        if (s->flags & SHF_WRITE) {
            rw_sections[rw_count++] = s;
        } else {
            rx_sections[rx_count++] = s;
        }
    }

    OutSection *tdata_sec = NULL;
    OutSection *tbss_sec = NULL;
    for (i = 0; i < g_nout; i++) {
        if (strcmp(g_out[i].name, ".tdata") == 0) tdata_sec = &g_out[i];
        if (strcmp(g_out[i].name, ".tbss") == 0) tbss_sec = &g_out[i];
    }
    uint64_t tdata_sz = tdata_sec ? tdata_sec->size : 0;
    uint64_t tbss_sz = tbss_sec ? tbss_sec->size : 0;
    uint64_t tls_sz = tdata_sz + tbss_sz;

    int emit_hdr_seg = (!g_has_user_script && (rx_count == 0 || rx_sections[0]->vma >= 0x101000));
    if (emit_hdr_seg) phnum++;
    if (rx_count > 0) phnum++;
    if (rw_count > 0) phnum++;
    if (note_first) phnum++;  /* one spanning PT_NOTE covers all note sections */
    if (tls_sz > 0) phnum++;  /* PT_TLS */

    ehdr_size = sizeof(Elf64_Ehdr);
    phdr_size = sizeof(Elf64_Phdr);
    headers_size = ehdr_size + phnum * phdr_size;
    data_offset = ALIGN_UP(headers_size, 0x1000);

    if (emit_hdr_seg) {
        memset(&phdrs[ph_idx], 0, sizeof(Elf64_Phdr));
        phdrs[ph_idx].p_type   = PT_LOAD;
        phdrs[ph_idx].p_flags  = PF_R;
        phdrs[ph_idx].p_offset = 0;
        phdrs[ph_idx].p_vaddr  = 0x100000;
        phdrs[ph_idx].p_paddr  = 0x100000;
        phdrs[ph_idx].p_filesz = data_offset;
        phdrs[ph_idx].p_memsz  = data_offset;
        phdrs[ph_idx].p_align  = 0x1000;
        ph_idx++;
    }

    rx_file_off = data_offset;
    if (rx_count > 0) {
        rx_vaddr = rx_sections[0]->vma;
        rx_file_off = ALIGN_UP(headers_size, 0x1000) + (rx_vaddr & 0xFFF);
        for (i = 0; i < rx_count; i++) {
            OutSection *s = rx_sections[i];
            uint64_t sec_end = s->vma + s->size;
            if (sec_end - rx_vaddr > rx_memsz) {
                rx_memsz = sec_end - rx_vaddr;
            }
            if (s->flags & SHF_EXECINSTR) rx_flags |= PF_X;
        }
        rx_filesz = rx_memsz;

        memset(&phdrs[ph_idx], 0, sizeof(Elf64_Phdr));
        phdrs[ph_idx].p_type   = PT_LOAD;
        phdrs[ph_idx].p_flags  = rx_flags;
        phdrs[ph_idx].p_offset = rx_file_off;
        phdrs[ph_idx].p_vaddr  = rx_vaddr;
        phdrs[ph_idx].p_paddr  = rx_vaddr;
        phdrs[ph_idx].p_filesz = rx_filesz;
        phdrs[ph_idx].p_memsz  = rx_memsz;
        phdrs[ph_idx].p_align  = 0x1000;
        if (g_verbose) {
            printf("zld segment: RX_SEG, VMA=0x%llx, memsz=0x%llx, filesz=0x%llx, flags=%d\n",
                   (unsigned long long)rx_vaddr, (unsigned long long)rx_memsz,
                   (unsigned long long)rx_filesz, (int)rx_flags);
        }
        ph_idx++;
    } else {
        rx_file_off = ALIGN_UP(headers_size, 0x1000);
        rx_filesz = 0;
    }

    if (rw_count > 0) {
        rw_vaddr = rw_sections[0]->vma;
        rw_file_off = ALIGN_UP(rx_file_off + rx_filesz, 0x1000) + (rw_vaddr & 0xFFF);
        for (i = 0; i < rw_count; i++) {
            OutSection *s = rw_sections[i];
            uint64_t sec_end = s->vma + s->size;
            if (sec_end - rw_vaddr > rw_memsz) {
                rw_memsz = sec_end - rw_vaddr;
            }
            if (s->flags & SHF_EXECINSTR) {
                rw_flags |= PF_X;
            }
            if (strcmp(s->name, ".bss") != 0 && strcmp(s->name, ".tbss") != 0) {
                if (sec_end - rw_vaddr > rw_filesz) {
                    rw_filesz = sec_end - rw_vaddr;
                }
            }
        }

        memset(&phdrs[ph_idx], 0, sizeof(Elf64_Phdr));
        phdrs[ph_idx].p_type   = PT_LOAD;
        phdrs[ph_idx].p_flags  = rw_flags;
        phdrs[ph_idx].p_offset = rw_file_off;
        phdrs[ph_idx].p_vaddr  = rw_vaddr;
        phdrs[ph_idx].p_paddr  = rw_vaddr;
        phdrs[ph_idx].p_filesz = rw_filesz;
        phdrs[ph_idx].p_memsz  = rw_memsz;
        phdrs[ph_idx].p_align  = 0x1000;
        if (g_verbose) {
            printf("zld segment: RW_SEG, VMA=0x%llx, memsz=0x%llx, filesz=0x%llx, flags=%d\n",
                   (unsigned long long)rw_vaddr, (unsigned long long)rw_memsz,
                   (unsigned long long)rw_filesz, (int)rw_flags);
        }
        ph_idx++;
    }

    if (note_first) {
        /* Spanning PT_NOTE: covers note_first->vma through note_last->vma+size. */
        uint64_t span_vma   = note_first->vma;
        uint64_t span_end   = note_last->vma + note_last->size;
        uint64_t span_size  = span_end - span_vma;
        uint64_t note_file_off;
        if (note_first->flags & SHF_WRITE) {
            note_file_off = rw_file_off + (span_vma - rw_vaddr);
        } else {
            note_file_off = rx_file_off + (span_vma - rx_vaddr);
        }
        memset(&phdrs[ph_idx], 0, sizeof(Elf64_Phdr));
        phdrs[ph_idx].p_type   = PT_NOTE;
        phdrs[ph_idx].p_flags  = PF_R;
        phdrs[ph_idx].p_offset = note_file_off;
        phdrs[ph_idx].p_vaddr  = span_vma;
        phdrs[ph_idx].p_paddr  = span_vma;
        phdrs[ph_idx].p_filesz = span_size;
        phdrs[ph_idx].p_memsz  = span_size;
        phdrs[ph_idx].p_align  = 4;
        if (g_verbose) {
            printf("zld segment: PT_NOTE (spanning), VMA=0x%llx, span=0x%llx"
                   " [%s..%s], flags=%d\n",
                   (unsigned long long)span_vma, (unsigned long long)span_size,
                   note_first->name, note_last->name, (int)PF_R);
        }
        ph_idx++;
    }

    if (tls_sz > 0) {
        uint64_t tls_vma = (tdata_sec && tdata_sz > 0) ? tdata_sec->vma : tbss_sec->vma;
        uint64_t tls_file_off = rw_file_off + (tls_vma - rw_vaddr);
        uint64_t tls_align = 16;
        if (tdata_sec && tdata_sec->align > tls_align) tls_align = tdata_sec->align;
        if (tbss_sec && tbss_sec->align > tls_align) tls_align = tbss_sec->align;

        uint64_t tls_memsz = tls_sz;
        if (tdata_sz > 0 && tbss_sz > 0) {
            tls_memsz = (tbss_sec->vma + tbss_sec->size) - tdata_sec->vma;
        }

        memset(&phdrs[ph_idx], 0, sizeof(Elf64_Phdr));
        phdrs[ph_idx].p_type   = PT_TLS;
        phdrs[ph_idx].p_flags  = PF_R;
        phdrs[ph_idx].p_offset = tls_file_off;
        phdrs[ph_idx].p_vaddr  = tls_vma;
        phdrs[ph_idx].p_paddr  = tls_vma;
        phdrs[ph_idx].p_filesz = tdata_sz;
        phdrs[ph_idx].p_memsz  = tls_memsz;
        phdrs[ph_idx].p_align  = tls_align;
        if (g_verbose) {
            printf("zld segment: PT_TLS, VMA=0x%llx, memsz=0x%llx, filesz=0x%llx, flags=%d\n",
                   (unsigned long long)tls_vma, (unsigned long long)tls_memsz,
                   (unsigned long long)tdata_sz, (int)PF_R);
        }
        ph_idx++;
    }

    memset(&ehdr, 0, sizeof(ehdr));
    ehdr.e_ident[0] = ELFMAG0; ehdr.e_ident[1] = ELFMAG1;
    ehdr.e_ident[2] = ELFMAG2; ehdr.e_ident[3] = ELFMAG3;
    ehdr.e_ident[4] = ELFCLASS64;
    ehdr.e_ident[5] = ELFDATA2LSB;
    ehdr.e_ident[6] = EV_CURRENT;
    ehdr.e_type      = ET_EXEC;
    ehdr.e_machine   = EM_X86_64;
    ehdr.e_version   = EV_CURRENT;
    ehdr.e_entry     = g_entry;
    ehdr.e_phoff     = ehdr_size;
    ehdr.e_shoff     = 0;
    ehdr.e_flags     = 0;
    ehdr.e_ehsize    = (Elf64_Half)ehdr_size;
    ehdr.e_phentsize = (Elf64_Half)phdr_size;
    ehdr.e_phnum     = (Elf64_Half)phnum;
    ehdr.e_shentsize = sizeof(Elf64_Shdr);
    ehdr.e_shnum     = 0;
    ehdr.e_shstrndx  = 0;
    fwrite(&ehdr, 1, sizeof(ehdr), f);

    for (i = 0; i < phnum; i++) {
        fwrite(&phdrs[i], 1, sizeof(Elf64_Phdr), f);
    }

    cur_pos = (uint64_t)ftell(f);
    while (cur_pos < data_offset) { fputc(0, f); cur_pos++; }

    for (i = 0; i < rx_count; i++) {
        OutSection *sec = rx_sections[i];
        uint64_t expected = rx_file_off + (sec->vma - rx_vaddr);
        cur_pos = (uint64_t)ftell(f);
        while (cur_pos < expected) { fputc(0, f); cur_pos++; }
        if (sec->buf_used > 0) {
            fwrite(sec->buf, 1, sec->buf_used, f);
        }
    }

    cur_pos = (uint64_t)ftell(f);
    while (cur_pos < rw_file_off) { fputc(0, f); cur_pos++; }

    for (i = 0; i < rw_count; i++) {
        OutSection *sec = rw_sections[i];
        if (strcmp(sec->name, ".bss") == 0 || strcmp(sec->name, ".tbss") == 0) continue;
        uint64_t expected = rw_file_off + (sec->vma - rw_vaddr);
        cur_pos = (uint64_t)ftell(f);
        while (cur_pos < expected) { fputc(0, f); cur_pos++; }
        if (sec->buf_used > 0) {
            fwrite(sec->buf, 1, sec->buf_used, f);
        }
    }

    cur_pos = (uint64_t)ftell(f);
    next_page = ALIGN_UP(cur_pos, 0x1000);
    while (cur_pos < next_page) { fputc(0, f); cur_pos++; }

    {
        /* Write debug sections and Section Header Table (SHT) */
        uint64_t *debug_file_offsets = xmalloc(g_nout * sizeof(uint64_t));
        char *shstrtab_buf = xmalloc(4096);
        size_t shstrtab_len = 0;
        uint32_t *name_offsets = xmalloc(g_nout * sizeof(uint32_t));
        uint32_t shstrtab_name_offset = 0;
        uint64_t shstrtab_offset = 0;
        uint64_t sht_offset = 0;
        int shnum = g_nout + 2;
        Elf64_Shdr *shdrs = xcalloc(shnum, sizeof(Elf64_Shdr));

        for (i = 0; i < (int)g_nout; i++) {
            debug_file_offsets[i] = 0;
        }

        for (i = 0; i < (int)g_nout; i++) {
            OutSection *sec = &g_out[i];
            if (sec->flags & SHF_ALLOC) continue;

            {
                uint64_t align = sec->align ? sec->align : 8;
                cur_pos = (uint64_t)ftell(f);
                uint64_t expected = ALIGN_UP(cur_pos, align);
                while (cur_pos < expected) { fputc(0, f); cur_pos++; }

                debug_file_offsets[i] = expected;
                if (sec->buf_used > 0) {
                    fwrite(sec->buf, 1, sec->buf_used, f);
                }
            }
        }

        /* Build .shstrtab */
        shstrtab_buf[shstrtab_len++] = '\0';
        for (i = 0; i < (int)g_nout; i++) {
            name_offsets[i] = (uint32_t)shstrtab_len;
            strcpy(shstrtab_buf + shstrtab_len, g_out[i].name);
            shstrtab_len += strlen(g_out[i].name) + 1;
        }
        shstrtab_name_offset = (uint32_t)shstrtab_len;
        strcpy(shstrtab_buf + shstrtab_len, ".shstrtab");
        shstrtab_len += strlen(".shstrtab") + 1;

        /* Write .shstrtab */
        cur_pos = (uint64_t)ftell(f);
        shstrtab_offset = ALIGN_UP(cur_pos, 8);
        while (cur_pos < shstrtab_offset) { fputc(0, f); cur_pos++; }
        fwrite(shstrtab_buf, 1, shstrtab_len, f);

        /* Write section headers */
        cur_pos = (uint64_t)ftell(f);
        sht_offset = ALIGN_UP(cur_pos, 8);
        while (cur_pos < sht_offset) { fputc(0, f); cur_pos++; }

        /* shdrs[0] is NULL */
        for (i = 0; i < (int)g_nout; i++) {
            OutSection *sec = &g_out[i];
            Elf64_Shdr *sh = &shdrs[i + 1];
            sh->sh_name = name_offsets[i];
            if (strcmp(sec->name, ".bss") == 0 || strcmp(sec->name, ".tbss") == 0) {
                sh->sh_type = SHT_NOBITS;
            } else if (strcmp(sec->name, ".init_array") == 0) {
                sh->sh_type = 14; /* SHT_INIT_ARRAY */
            } else if (strcmp(sec->name, ".fini_array") == 0) {
                sh->sh_type = 15; /* SHT_FINI_ARRAY */
            } else if (strncmp(sec->name, ".rela", 5) == 0) {
                sh->sh_type = SHT_RELA;
                sh->sh_entsize = sizeof(Elf64_Rela);
            } else {
                sh->sh_type = SHT_PROGBITS;
            }
            sh->sh_flags = sec->flags;
            sh->sh_addr = sec->vma;
            sh->sh_size = sec->size;
            sh->sh_addralign = sec->align ? sec->align : 8;

            if (sec->flags & SHF_ALLOC) {
                if (sec->flags & SHF_WRITE) {
                    sh->sh_offset = rw_file_off + (sec->vma - rw_vaddr);
                } else {
                    sh->sh_offset = rx_file_off + (sec->vma - rx_vaddr);
                }
                if (strcmp(sec->name, ".note") == 0 ||
                    strcmp(sec->name, ".note.zcc.tensor") == 0 ||
                    strcmp(sec->name, ".note.zcc.build") == 0) {
                    sh->sh_type = SHT_NOTE;
                }
            } else {
                sh->sh_offset = debug_file_offsets[i];
                if (strncmp(sec->name, ".rela.", 6) == 0) {
                    const char *target_name = sec->name + 5; /* skip ".rela" */
                    int t;
                    sh->sh_flags = 0x40; /* SHF_INFO_LINK */
                    for (t = 0; t < g_nout; t++) {
                        if (strcmp(g_out[t].name, target_name) == 0) {
                            sh->sh_info = t + 1;
                            break;
                        }
                    }
                }
            }
        }

        /* .shstrtab header */
        shdrs[g_nout + 1].sh_name = shstrtab_name_offset;
        shdrs[g_nout + 1].sh_type = SHT_STRTAB;
        shdrs[g_nout + 1].sh_flags = 0;
        shdrs[g_nout + 1].sh_addr = 0;
        shdrs[g_nout + 1].sh_offset = shstrtab_offset;
        shdrs[g_nout + 1].sh_size = shstrtab_len;
        shdrs[g_nout + 1].sh_addralign = 8;

        fwrite(shdrs, sizeof(Elf64_Shdr), shnum, f);

        /* Rewrite ELF header with section table offset */
        ehdr.e_shoff = sht_offset;
        ehdr.e_shnum = (Elf64_Half)shnum;
        ehdr.e_shstrndx = (Elf64_Half)(g_nout + 1);

        fseek(f, 0, SEEK_SET);
        fwrite(&ehdr, 1, sizeof(ehdr), f);

        free(debug_file_offsets);
        free(shstrtab_buf);
        free(name_offsets);
        free(shdrs);
    }
    fclose(f);
#ifndef _WIN32
    chmod(path, 0755);
#endif
    if (g_verbose) {
        printf("zld: wrote %s (entry=0x%llx, %d segments)\n",
               path, (unsigned long long)g_entry, phnum);
    }
}

/* ── zld_link ───────────────────────────────────────────────────────────── */
static void load_input_path(const char *fpath, int depth) {
    if (depth > 8) {
        fprintf(stderr, "zld: error: [UNSUPPORTED_LINKER_SCRIPT_REJECT] nested input script depth > 8 (%s)\n", fpath);
        exit(1);
    }
    size_t sz = 0;
    uint8_t *raw = read_file(fpath, &sz);
    if (sz >= 8 && memcmp(raw, "!<arch>\n", 8) == 0) {
        free(raw);
        add_archive(strdup(fpath));
        return;
    }
    if (sz >= 4 && raw[0] == ELFMAG0 && raw[1] == ELFMAG1 && raw[2] == ELFMAG2 && raw[3] == ELFMAG3) {
        int slot = add_obj_slot();
        load_obj_mem(strdup(fpath), raw, sz, slot, 1);
        return;
    }
    int has_nul = 0;
    for (size_t k = 0; k < sz; k++) {
        if (raw[k] == 0) { has_nul = 1; break; }
    }
    if (sz == 0 || sz > 65536 || has_nul) {
        free(raw);
        size_t flen = strlen(fpath);
        if (flen > 2 && strcmp(fpath + flen - 2, ".a") == 0) {
            fprintf(stderr, "zld: error: [BAD_ARCHIVE_MAGIC_REJECT] %s is not a valid archive or ld script\n", fpath);
        } else {
            fprintf(stderr, "zld: error: [UNSUPPORTED_LINKER_SCRIPT_REJECT] invalid input file %s\n", fpath);
        }
        exit(1);
    }
    char *scr = xmalloc(sz + 1);
    memcpy(scr, raw, sz);
    scr[sz] = '\0';
    free(raw);
    const char *p = scr;
    int saw_group_or_input = 0;
    while (*p) {
        while (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r') p++;
        if (!*p) break;
        if (p[0] == '/' && p[1] == '*') {
            p += 2;
            while (*p && !(p[0] == '*' && p[1] == '/')) p++;
            if (!*p) {
                fprintf(stderr, "zld: error: [UNSUPPORTED_LINKER_SCRIPT_REJECT] unterminated comment in %s\n", fpath);
                exit(1);
            }
            p += 2;
            continue;
        }
        if (strncmp(p, "OUTPUT_FORMAT", 13) == 0 || strncmp(p, "OUTPUT_ARCH", 11) == 0) {
            while (*p && *p != '(') p++;
            if (*p != '(') {
                fprintf(stderr, "zld: error: [UNSUPPORTED_LINKER_SCRIPT_REJECT] malformed directive in %s\n", fpath);
                exit(1);
            }
            int par = 0;
            while (*p) {
                if (*p == '(') par++;
                else if (*p == ')') { par--; if (par == 0) { p++; break; } }
                p++;
            }
            continue;
        }
        if (strncmp(p, "GROUP", 5) == 0 || strncmp(p, "INPUT", 5) == 0) {
            saw_group_or_input = 1;
            p += 5;
            while (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r') p++;
            if (*p != '(') {
                fprintf(stderr, "zld: error: [UNSUPPORTED_LINKER_SCRIPT_REJECT] expected '(' after GROUP/INPUT in %s\n", fpath);
                exit(1);
            }
            p++;
            int par = 1;
            while (*p && par > 0) {
                while (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r' || *p == ',') p++;
                if (*p == '(') { par++; p++; continue; }
                if (*p == ')') { par--; p++; continue; }
                if (!*p) break;
                if (strncmp(p, "AS_NEEDED", 9) == 0) { p += 9; continue; }
                const char *ts = p;
                while (*p && *p != ' ' && *p != '\t' && *p != '\n' && *p != '\r' && *p != '(' && *p != ')' && *p != ',') p++;
                size_t tlen = (size_t)(p - ts);
                if (tlen > 0) {
                    char tok[1024];
                    if (tlen >= sizeof(tok)) tlen = sizeof(tok) - 1;
                    memcpy(tok, ts, tlen);
                    tok[tlen] = '\0';
                    load_input_path(tok, depth + 1);
                }
            }
            continue;
        }
        fprintf(stderr, "zld: error: [UNSUPPORTED_LINKER_SCRIPT_REJECT] unsupported linker script token near '%.24s' in %s\n", p, fpath);
        exit(1);
    }
    free(scr);
    if (!saw_group_or_input) {
        fprintf(stderr, "zld: error: [UNSUPPORTED_LINKER_SCRIPT_REJECT] no GROUP/INPUT in %s\n", fpath);
        exit(1);
    }
}

int zld_link(const char **obj_files, int obj_count, const char *out_path, const char *script_path, const char *tensor_attest_bin_path, const char *tensor_note_json_path, const char *build_attest_bin_path) {
    int i;
    char *env_verb = getenv("ZLD_VERBOSE");
    g_verbose = env_verb ? atoi(env_verb) : 0;

    /* Reset and initialize global state */
    cleanup_linker_state();

    if (tensor_attest_bin_path) {
        g_attest_data = read_file(tensor_attest_bin_path, &g_attest_sz);
        if (g_attest_sz < 192) {
            die("tensor attestation file too small");
        }
        uint64_t magic = *(uint64_t *)(g_attest_data);
        uint32_t version = *(uint32_t *)(g_attest_data + 8);
        if (magic != 0x5453415f43435aULL) {
            die("invalid tensor attestation file magic");
        }
        if (version != 1) {
            die("unsupported tensor attestation version");
        }
    }

    if (tensor_note_json_path) {
        if (g_verbose) {
            printf("[zld] Ingested tensor note JSON path (JSON parsing bypassed): %s\n", tensor_note_json_path);
        }
    }

    /* Load build provenance attestation binary — no JSON parsing */
    if (build_attest_bin_path) {
        g_build_attest_data = read_file(build_attest_bin_path, &g_build_attest_sz);
        /* Minimum layout: 8 magic + 4 schema_version + 4 flags + 4*32 hashes = 144 bytes */
        if (g_build_attest_sz < 144) {
            die("build attestation file too small (expected >= 144 bytes)");
        }
        uint64_t bmagic = *(uint64_t *)(g_build_attest_data);
        /* Magic: "ZCC_BLD\0" = 0x444c425f43435a */
        if (bmagic != 0x444c425f43435aULL) {
            die("invalid build attestation file magic");
        }
    }

    if (g_verbose) {
        printf("[zld] Initiating static link campaign: output=%s\n", out_path);
    }
    g_has_user_script = (script_path != NULL);
    if (script_path) {
        parse_ld_script(script_path);
    } else {
        /* Default hardcoded layout rules: keep .init/.fini separate from .init_array and .fini_array */
        LdRule *r;
        strncpy(g_entry_name, "_start", sizeof(g_entry_name)-1);
        r = add_rule();
        strcpy(r->out_name, ".init_array"); strcpy(r->in_pattern, ".init_array*");
        r->addr = 0; r->has_addr = 0;
        r = add_rule();
        strcpy(r->out_name, ".fini_array"); strcpy(r->in_pattern, ".fini_array*");
        r->addr = 0; r->has_addr = 0;
        r = add_rule();
        strcpy(r->out_name, ".init"); strcpy(r->in_pattern, ".init");
        r->addr = 0; r->has_addr = 0;
        r = add_rule();
        strcpy(r->out_name, ".text"); strcpy(r->in_pattern, ".text*");
        r->addr = 0; r->has_addr = 0;
        r = add_rule();
        strcpy(r->out_name, ".text"); strcpy(r->in_pattern, ".multiboot");
        r->addr = 0; r->has_addr = 0;
        r = add_rule();
        strcpy(r->out_name, ".fini"); strcpy(r->in_pattern, ".fini");
        r->addr = 0; r->has_addr = 0;
        r = add_rule();
        strcpy(r->out_name, ".rodata"); strcpy(r->in_pattern, ".rodata*");
        r->addr = 0; r->has_addr = 0;
        r = add_rule();
        strcpy(r->out_name, ".data"); strcpy(r->in_pattern, ".data*");
        r->addr = 0; r->has_addr = 0;
        r = add_rule();
        strcpy(r->out_name, ".bss"); strcpy(r->in_pattern, ".bss*");
        r->addr = 0; r->has_addr = 0;
    }

    /* Ingest input files (.o, .a archive, or validated GNU ld GROUP/INPUT script) */
    for (i = 0; i < obj_count; i++) {
        load_input_path(obj_files[i], 0);
    }

    /* Multi-pass topological resolution against archives */
    {
        int pass = 0;
        int progress = 1;
        while (progress) {
            progress = 0;
            pass++;
            for (i = 0; i < g_narchives; i++) {
                int n = scan_and_load_archive_members(&g_archives[i]);
                if (n > 0) {
                    progress = 1;
                    if (g_verbose) {
                        printf("[zld] Pass %d: loaded %d member(s) from archive '%s'\n",
                               pass, n, g_archives[i].path);
                    }
                }
            }
        }
    }

    if (g_nobj == 0) {
        die("no input objects to link");
    }

    /* Freestanding CRT0 detection */
    if (!has_symbol_defined("_start") && has_symbol_defined("main")) {
        g_need_crt0 = 1;
        strncpy(g_entry_name, "_start", sizeof(g_entry_name) - 1);
        if (g_verbose) {
            printf("[zld] Freestanding CRT0 entry synthesized for main()\n");
        }
    }

    layout();
    collect_symbols();
    copy_sections();
    apply_relocations();
    write_output(out_path);

    /* Free allocated memory to avoid leaks on repeat calls */
    cleanup_linker_state();

    return 0;
}

