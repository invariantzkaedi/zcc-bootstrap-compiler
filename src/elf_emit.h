#ifndef ZCC_ELF_EMIT_H
#define ZCC_ELF_EMIT_H

#include <stddef.h>

/* C89-safe integer type aliases — no <stdint.h> dependency */
typedef unsigned char      zcc_u8;
typedef unsigned short     zcc_u16;
typedef unsigned int       zcc_u32;
typedef unsigned long long zcc_u64;
typedef signed long long   zcc_i64;

/* ELF64 structure layout definitions */

#define EI_NIDENT 16

typedef struct {
    zcc_u8  e_ident[EI_NIDENT];
    zcc_u16 e_type;
    zcc_u16 e_machine;
    zcc_u32 e_version;
    zcc_u64 e_entry;
    zcc_u64 e_phoff;
    zcc_u64 e_shoff;
    zcc_u32 e_flags;
    zcc_u16 e_ehsize;
    zcc_u16 e_phentsize;
    zcc_u16 e_phnum;
    zcc_u16 e_shentsize;
    zcc_u16 e_shnum;
    zcc_u16 e_shstrndx;
} zcc_elf_ehdr_t;

typedef struct {
    zcc_u32 sh_name;
    zcc_u32 sh_type;
    zcc_u64 sh_flags;
    zcc_u64 sh_addr;
    zcc_u64 sh_offset;
    zcc_u64 sh_size;
    zcc_u32 sh_link;
    zcc_u32 sh_info;
    zcc_u64 sh_addralign;
    zcc_u64 sh_entsize;
} zcc_elf_shdr_t;

typedef struct {
    zcc_u32 st_name;
    zcc_u8  st_info;
    zcc_u8  st_other;
    zcc_u16 st_shndx;
    zcc_u64 st_value;
    zcc_u64 st_size;
} zcc_elf_sym_entry_t;

typedef struct {
    zcc_u64 r_offset;
    zcc_u64 r_info;
    zcc_i64 r_addend;
} zcc_elf_rela_entry_t;

typedef struct {
    zcc_u32 p_type;
    zcc_u32 p_flags;
    zcc_u64 p_offset;
    zcc_u64 p_vaddr;
    zcc_u64 p_paddr;
    zcc_u64 p_filesz;
    zcc_u64 p_memsz;
    zcc_u64 p_align;
} zcc_elf_phdr_t;

/* Symbol representation collected during codegen */
typedef struct {
    const char *name;
    zcc_u64 value;         /* Offset within .text section */
    zcc_u64 size;          /* Size of symbol (e.g. function size) */
    unsigned char binding; /* STB_LOCAL or STB_GLOBAL */
    unsigned char type;    /* STT_NOTYPE or STT_FUNC */
    zcc_u16 shndx;         /* SHN_UNDEF or section index */
} zcc_elf_sym_t;

/* Relocation representation collected during codegen */
typedef struct {
    zcc_u64 offset;        /* Offset within .text where relocation is applied */
    const char *sym_name;  /* Name of target symbol for linking */
    zcc_u32 type;          /* R_X86_64_64, R_X86_64_PC32, etc. */
    zcc_i64 addend;        /* Relocation addend */
} zcc_elf_rela_t;

/* Magic constants and ELF structure definitions */

#define ELFCLASS64      2
#define ELFDATA2LSB     1
#define EV_CURRENT      1
#define ELFOSABI_NONE   0

#define ET_REL          1
#define ET_EXEC         2
#define EM_X86_64       62
#define EM_AARCH64      183
#define EM_RISCV        243

#define EF_RISCV_FLOAT_ABI_DOUBLE 0x0004

#define PT_LOAD         1
#define PF_X            1
#define PF_W            2
#define PF_R            4

#define SHT_NULL        0
#define SHT_PROGBITS    1
#define SHT_SYMTAB      2
#define SHT_STRTAB      3
#define SHT_RELA        4
#define SHT_NOBITS      8

#define SHF_WRITE       (1 << 0)
#define SHF_ALLOC       (1 << 1)
#define SHF_EXECINSTR   (1 << 2)
#define SHF_INFO_LINK   (1 << 6)

#define STB_LOCAL       0
#define STB_GLOBAL      1
#define STB_WEAK        2
#define STT_NOTYPE      0
#define STT_OBJECT      1
#define STT_FUNC        2
#define STT_SECTION     3
#define STT_TLS         6

#define SHN_UNDEF       0
#define SHN_COMMON      0xfff2

#define ELF64_R_INFO(sym, type) (((zcc_u64)(sym) << 32) + (zcc_u32)(type))

#define R_X86_64_NONE   0
#define R_X86_64_64     1
#define R_X86_64_PC32    2
#define R_X86_64_PLT32   4
#define R_X86_64_32      10
#define R_X86_64_32S     11
#define R_X86_64_TPOFF32 23

#define R_AARCH64_ABS64             257
#define R_AARCH64_ADR_PREL_PG_HI21  275
#define R_AARCH64_ADD_ABS_LO12_NC   277
#define R_AARCH64_JUMP26            282
#define R_AARCH64_CALL26            283

#define R_RISCV_64                  2
#define R_RISCV_BRANCH              16
#define R_RISCV_JAL                 17
#define R_RISCV_CALL_PLT            19
#define R_RISCV_PCREL_HI20          23
#define R_RISCV_PCREL_LO12_I        24


/* DWARF-4 Constants */
#define DW_TAG_compile_unit      0x11
#define DW_TAG_subprogram        0x2e
#define DW_TAG_variable          0x34

#define DW_CHILDREN_no           0x00
#define DW_CHILDREN_yes          0x01

#define DW_AT_name               0x03
#define DW_AT_stmt_list          0x10
#define DW_AT_low_pc             0x11
#define DW_AT_high_pc            0x12
#define DW_AT_language           0x13
#define DW_AT_decl_file          0x3a
#define DW_AT_decl_line          0x3b
#define DW_AT_producer           0x25

#define DW_FORM_addr             0x01
#define DW_FORM_data2            0x05
#define DW_FORM_data1            0x0b
#define DW_FORM_strp             0x0e
#define DW_FORM_sec_offset       0x17

#define DW_LNS_copy              0x01
#define DW_LNS_advance_pc        0x02
#define DW_LNS_advance_line      0x03
#define DW_LNS_set_file          0x04

typedef struct {
    int file_idx;
    char path[512];
} AssemblerFile;

typedef struct {
    size_t address;
    int file_idx;
    int line;
} AssemblerLoc;

extern AssemblerFile g_asm_files[512];
extern size_t g_asm_file_count;

#define ZCC_ASM_MAX_ENTRIES 262144
extern AssemblerLoc g_asm_locs[ZCC_ASM_MAX_ENTRIES];
extern size_t g_asm_loc_count;


/* Emitter API */
int elf_emit_obj(const char *out_filename,
                 const unsigned char *code_bytes,
                 size_t code_size,
                 const zcc_elf_sym_t *syms,
                 size_t sym_count,
                 const zcc_elf_rela_t *relas,
                 size_t rela_count);

int elf_emit_obj_arch(const char *out_filename,
                      zcc_u16 e_machine,
                      zcc_u32 e_flags,
                      const unsigned char *code_bytes,
                      size_t code_size,
                      const zcc_elf_sym_t *syms,
                      size_t sym_count,
                      const zcc_elf_rela_t *relas,
                      size_t rela_count);

int elf_emit_obj_full(const char *out_filename,
                      zcc_u16 e_machine,
                      zcc_u32 e_flags,
                      const unsigned char *code_bytes,
                      size_t code_size,
                      const unsigned char *data_bytes,
                      size_t data_size,
                      size_t bss_size,
                      const zcc_elf_sym_t *syms,
                      size_t sym_count,
                      const zcc_elf_rela_t *relas,
                      size_t rela_count);

int elf_emit_obj_sections(const char *out_filename,
                          zcc_u16 e_machine,
                          zcc_u32 e_flags,
                          const unsigned char *code_bytes,
                          size_t code_size,
                          const unsigned char *rodata_bytes,
                          size_t rodata_size,
                          const unsigned char *data_bytes,
                          size_t data_size,
                          size_t bss_size,
                          const zcc_elf_sym_t *syms,
                          size_t sym_count,
                          const zcc_elf_rela_t *text_relas,
                          size_t text_rela_count,
                          const zcc_elf_rela_t *rodata_relas,
                          size_t rodata_rela_count,
                          const zcc_elf_rela_t *data_relas,
                          size_t data_rela_count);

int elf_emit_obj_sections_ex(const char *out_filename,
                             zcc_u16 e_machine,
                             zcc_u32 e_flags,
                             const unsigned char *code_bytes,
                             size_t code_size,
                             const unsigned char *rodata_bytes,
                             size_t rodata_size,
                             const unsigned char *data_bytes,
                             size_t data_size,
                             size_t bss_size,
                             const unsigned char *init_array_bytes,
                             size_t init_array_size,
                             const unsigned char *fini_array_bytes,
                             size_t fini_array_size,
                             const zcc_elf_sym_t *syms,
                             size_t sym_count,
                             const zcc_elf_rela_t *text_relas,
                             size_t text_rela_count,
                             const zcc_elf_rela_t *rodata_relas,
                             size_t rodata_rela_count,
                             const zcc_elf_rela_t *data_relas,
                             size_t data_rela_count,
                             const zcc_elf_rela_t *init_array_relas,
                             size_t init_array_rela_count,
                             const zcc_elf_rela_t *fini_array_relas,
                             size_t fini_array_rela_count);

int elf_emit_exec_arch(const char *out_filename,
                       zcc_u16 e_machine,
                       zcc_u32 e_flags,
                       zcc_u64 entry_vaddr,
                       zcc_u64 text_vaddr,
                       const unsigned char *text_bytes,
                       size_t text_size,
                       zcc_u64 data_vaddr,
                       const unsigned char *data_bytes,
                       size_t data_size,
                       size_t bss_size);

#endif /* ZCC_ELF_EMIT_H */
