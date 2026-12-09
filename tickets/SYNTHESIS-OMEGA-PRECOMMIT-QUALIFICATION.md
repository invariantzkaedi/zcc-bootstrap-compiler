# ZKAEDI SYNTHESIS OMEGA — Pre-Commit Qualification Record

**Status:** `PASS` (Two atomic local commits verified; zero remote push, zero release tag)  
**Qualification Branch:** `aether/v6.3.0-anexelegktos`  
**Toolchain:** `gcc (Ubuntu 15.2.0-16ubuntu1) 15.2.0` | `Linux 6.18.58.1-microsoft-standard-WSL2 x86_64`

---

## 1. Commit A — `zmath_cr.h` Exhaustive Verification & Honest Reference Scope

- **Commit Subject:** `feat(math): add freestanding binary32 zmath_cr with exhaustive reference agreement`
- **Core Artifact:** [`include/zmath_cr.h`](../include/zmath_cr.h) (SHA-256 `06497f9324b844997132513491019ac0b2850b1935409a13ca51620e1e081877`)
- **Separate-TU Architecture:**
  - Candidate unit: [`tests/zmath_cr_cand_unit.c`](../tests/zmath_cr_cand_unit.c) (`gcc -O3 -fno-builtin -c`, `1,375` disassembled instructions, `0` `libm` undefined symbols via `nm -u`).
  - Reference unit: [`tests/zmath_cr_ref_oracle.c`](../tests/zmath_cr_ref_oracle.c) (`gcc -O2 -fno-builtin -c`, `137` disassembled instructions, external `atan2`, `cos`, `exp`, `fabsf`, `log`, `sin`, `sqrt` calls retained via `nm -u` and per-thread `tally` counters).
  - Driver & disassembly audit: [`tests/verify_zmath_cr_2p32.c`](../tests/verify_zmath_cr_2p32.c) + [`tests/test_zmath_cr.py`](../tests/test_zmath_cr.py) (verified `zmath_cand_*` and `zmath_ref_*` calls plus comparison branches intact in `sweep_unary._omp_fn.0`).
- **Measured Results ([`ZMATH_CR_2P32_RECEIPT.json`](../ZMATH_CR_2P32_RECEIPT.json)):**
  - **2^32 Exhaustive Unary Sweep:** `21,474,836,480` total executed evaluations and `21,474,836,480` total `ref_calls` across `zm_sqrtf`, `zm_expf`, `zm_logf`, `zm_sinf`, `zm_cosf`; `0` non-0-ULP outputs; `buckets_valid=65536`, `buckets_bad=0`, `xor_u=0`, exact `sum_u=9223372034707292160`, exact `sum_u2_mod64=15372286728807120896`, `cand_hash == ref_hash`.
  - **50M Bivariate Sweep:** `zm_atan2f_50m` (`50,000,000` vectors, `50,000,000` `ref_calls`, `max_ulp=0`).
  - **Negative Controls (`4/4` Detected & Rejected):** `NC1_1ULP_ERROR` (`-DNC_ERR_1ULP`), `NC2_SKIP_RANGE` (`-DNC_SKIP_RANGE`), `NC3_DUP_RANGE` (`-DNC_DUP_RANGE`), `NC4_SUB_CAND_FOR_REF` (`-DNC_SUB_CAND_FOR_REF`).
  - **Direct 100-Digit `mpmath` Checks:** `7,034` checks over `2,000` sampled + TMD binary32 inputs evaluated through compiled `--eval-hex` candidate binary (`0` mismatches).
  - **4-Way Execution Parity:** `true` across `./zcc --target=wasm32` (`5,160 B`, `0` imports, `wasm-validate PASS`), `./zcc -S -O`, `gcc -O2`, and `clang -O2`.
- **Scope Boundary (Honest Distinction):** The $2^{32}$ exhaustive sweep establishes `0`-ULP bit-identical agreement against `(float)glibc_double_libm((double)x)` over all binary32 inputs. It is **not** a universal $2^{32}$ arbitrary-precision MPFR correct-rounding proof (double-rounding between exact binary64 `libm` and `zmath_cr` vs exact real $\to$ binary32 is directly checked on `2,000` samples via 100-digit `mpmath`, while full $2^{32}$ MPFR/CORE-MATH verification and full $2^{64}$ `atan2f` exhaustion remain future compute).

---

## 2. Commit B — DYNAMIS `R1`–`R8` Transformation Coverage Map

Evidence source: [`tests/test_dynamis_ssa.py`](../tests/test_dynamis_ssa.py) -> [`DYNAMIS_SSA_QUALIFICATION_RECEIPT.json`](../DYNAMIS_SSA_QUALIFICATION_RECEIPT.json) (distinct from [`tools/zcc_prove_01.py`](../tools/zcc_prove_01.py), which proves `cmpq $imm64` and `ZCC-PROVE-02..30`).

| Rule | Transformation | Liveness / Guard in Code | Z3 SMT Formal Proof | Negative Control | Differential Execution | Explicit Unproven Boundaries |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `R1` | `pushq/movq/cltq/movq/popq -> movslq %reg32,%r11` | Architectural `%rax`/`%rsp` preservation | `UNSAT` | `SAT` (`movl` zext) | Micro suite + 3 workloads | Relies on `zcc_dyn_reg32()` register name table |
| `R2` | Elide `movd/movq %xmm0 <-> %eax/%rax` | `zcc_dyn_rax_dead_after(i+2)` | `UNSAT` (scalar `[31:0]`/`[63:0]`) | `SAT` (`%xmm0[127:64]`, live `%rax`) | Micro suite + 3 workloads | Upper vector bits `[127:32]`/`[127:64]` excluded (scalar float/double only) |
| `R2c` | Elide dead `movd %xmm0,%eax` after store | `zcc_dyn_rax_dead_after(i+1)` | `UNSAT` | `SAT` (live `%rax`) | Micro suite + 3 workloads | Bounded 18-line intra-block lookahead |
| `R3` | Fuse `leaq disp(%rbp/%rip),%rax` + load/store | Overwrite `%rax`; `rax_dead_after` for XMM | `UNSAT` | `SAT` (live `%rax` on `movss`) | Micro suite + 3 workloads | Syntactic `sscanf` pattern without nested `%rax` |
| `R4c` | 4-insn `movq/movq/leaq/movl -> movss %xmm0,mem` | `zcc_dyn_rax_r11_dead_after(i+4)` | `UNSAT` | `SAT` (live `%r11`) | Micro suite + 3 workloads | Restricted to `(%rbp)` without `%rax`/`%r11` dependence |
| `R4` | Direct `movss %xmm0,(%rax)` eliding push/pop | Scan avoids `%rsp`/`%xmm0`/CF; optional `movd` | `UNSAT` (cond. on scratch) | `SAT` (live `%r11`) | Micro suite + 3 workloads | No dynamic `r11_dead_after` scan; relies on ZCC expr `%r11` scratch discipline |
| `R5` | SIB `shlq $2/$3,%r11; addq` -> `(%rax,%r11,4/8)` | `!in_mem_asm` AND `zcc_dyn_rax_r11_dead_after` | `UNSAT` | `SAT` (wrong scale / live `%r11`) | Micro (`-S` + internal-asm) + 3 workloads | Assumes RFLAGS dead at dereference; internal asm bypassed via `!in_mem_asm` |
| `R6` | Spill promotion `subq $8,%rsp` -> `%xmm1..%xmm7` | Body CF scan + `zcc_dyn_find_free_xmm` | `UNSAT` (scalar `[31:0]`/`[63:0]`) | `SAT` (clobbered `%xmm1`) | Micro suite + 3 workloads | Fused `m2` path deletes `movss (%rsp),%xmm1` without post-`m2` `%xmm1` scan |
| `R7` | Commutative `addss/mulss/addsd/mulsd` fusion | Relies on `%xmm1` expression scratch death | `UNSAT` (Z3 `FP32/64` RNE non-NaN) | `SAT` (`subss` mutation) | Micro suite + 3 workloads | Quiet-NaN dual-NaN payload selection order & post-op `%xmm1` not statically scanned |
| `R8` | `cmp + set<cc> + movzbl + testl + je/jne -> j<cc>` | Fall-through AND target `%rax` overwrite | `UNSAT` (20/20 `set<cc> x je/jne`) | `SAT` (`setl+je -> jg`) | Micro suite + 3 workloads | Bounded lookahead (10 lines fall-through, 8 lines target) |

---

## 3. Historical Archives, Patch Lineage & Bootstrap Ledgers

- **Historical archives & receipts verified bit-identical:**
  - `experiments/pantomath_omega_iv/g02_dynamis_ssa_part5.patch`: `fda8b52d861ed4a99c4702f1b5cfc22fd0ec51d53d89541d849d7ae869da28c1`
  - `experiments/pantomath_omega_iv/release/PANTOMATH_OMEGA_IV_RELEASE.tar.gz`: `25a5bf64103164fbeb1154f66ecc100b821a5d200c6a0004dc8f24ee6551f8be`
  - `experiments/physikos_omega_iii/release/PHYSIKOS_OMEGA_III_RELEASE.tar.gz`: `69dacf18daee15e5fb25a179688f7d4550ccde3b7fa26e1b2f154962ecc5089c`
  - `experiments/hyperphysis_infinity/release/hyperphysis_infinity_v2.tar.gz`: `8c89c4d971a6f408d7aadefc8cd6b311c86249ff1b464aeff2deb0e812467b59`
  - Temporary worktree `experiments/pantomath_omega_iv/g02_worktree_v4` (`pantomath/dynamis-ssa`, `6db991618`) pruned after extracting patch and verifying `main` parity.
- **Dual Bootstrap Ledgers:**
  - Legacy MD5 ledger preserved: [`BOOTSTRAP_BASELINES.tsv`](../BOOTSTRAP_BASELINES.tsv) (`zcc2.s` MD5 `240c34157a14faee5ab9f8c56d69fefd`, `bash scripts/log_bootstrap_hash.sh --check` exit `0`).
  - SHA-256 ledger added: [`BOOTSTRAP_BASELINES_SHA256.tsv`](../BOOTSTRAP_BASELINES_SHA256.tsv) (`zcc2.s == zcc3.s` SHA-256 `e5064d7016769355352d68076727863a74141de1e7a93ca06660f3e31c918b15`; `zcc2 == zcc3` SHA-256 `26b959fbba91c61af9f843192477b9182641523b39b839837b7f45b856717fca`).

---

## 4. Development & Operational Incident Log

1. **Sine Horner polynomial sign correction (`include/zmath_cr.h`):** Fixed missing alternating sign in polynomial terms (`zm_sin_kernel_d`), eliminating quadrant parity failures before $2^{32}$ zero-ULP closure.
2. **Cody-Waite `ZM_HALF_PI_CW3` constant correction (`include/zmath_cr.h`):** Replaced truncated `CW3` term with `-2.0222662487959506315417e-21` so 3-piece range reduction on $|x| \le 128$ achieves $< 10^{-22}$ residual without boundary ULP slips.
3. **WSL `/mnt/h` DrvFS mount recovery:** Following extended idle window, WSL DrvFS returned `Errno 19` (`No such device`); resolved via `umount -l /mnt/h` and fresh `mount -t drvfs 'H:\' /mnt/h -o 'metadata,uid=1000,gid=1000'`, followed by full clean re-execution of all verification scripts.
4. **Concurrent compiler rebuild collision remediation:** During `make selfhost` / worktree transitions, overlapping `zcc` rebuilds collided on shared build artifacts; resolved by enforcing strictly serialized compiler builds (`make -j4 zcc && make selfhost`) and removing the temporary worktree cleanly.
5. **Pre-existing dirty workspace exclusion:** Both atomic commits exclude pre-existing modified workspace files (including `part2.c` `strncpy->memcpy` diff, `Makefile`, `BUGS.md`, `src/codegen.c`, and scratch `build/*` artifacts).
