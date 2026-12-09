# ZKAEDI ANAMPHISBETETOS OMEGA — Terminal Provenance & Qualification Codex

> Auto-generated deterministically from on-disk sealed receipts by `tools/anamphisbetetos_seal.py`.

- **Campaign:** `ZKAEDI ANAMPHISBETETOS OMEGA`
- **Branch:** `aether/v6.3.0-anexelegktos`
- **Governing Standard:** `ZCC-EF-7 v1.0.0 + ZCC-EF-0`
- **Terminal Verdict:** `ANAMPHISBETETOS_LOCAL_PASS — EXTERNAL_RELEASE_HOLD`
- **G31 Multi-Host Geographia:** `NOT_EXECUTED_SINGLE_HOST`
- **G32 External Trust Anchor:** `EXTERNAL_ANCHOR_HELD`

## Exact Delivery Executable Binding

- **Canonical `zcc2.s` SHA-256:** `9f7cd044fe59dfa7ca5ff328bf56373f45700a961008f1a2e2ddfc1f51cfbdbc`
- **Canonical `zcc2.s` MD5:** `9c2b1425d239d3d9fbdf950510dd599d`
- **Stripped Delivery ELF (`zcc2 == zcc3`) SHA-256:** `dd7da965593472e761572f6a4356c2951b2a0b0155581e135a79e7de4b8445fa`
- **Frozen Option A Control (`bbf3e015f`) ELF SHA-256:** `3e463e4c120533522733ca266cdc115c5ab7c6fc1de3f28811aee292fa0fa6fe`
- **Frozen `include/zmath_cr.h` SHA-256:** `2891d0d305eb64c4e0e6e2170999d9713815ca4ed3ada5fb3632569b7963e20e`
- **Reproduction Script:** `deliverables/anamphisbetetos/reproduce_delivery_binary.sh`

## Gate Summary (G15–G34)

| Gate | Verdict / State | Key Measured Evidence |
| --- | --- | --- |
| G15 HARMONIA | `PASS` | Commits A–F dual-format SHA-256 reconciled |
| G16 ALETHEIA ABSOLUTA | `PASS` | 21474836480 unary (0 mismatches, MPFR 4.2.2 direct=15076418412) |
| G17 ANTITHESIS CORE-MATH | `PASS` | commit `d0b57c74f0e3fcdd86d2057c50530f8a2505b11e`, 17179869184 unary + `COREMATH_ATAN2 special=256 structured=1000000 random=10000000 mismatches=0` (`0` mismatches) |
| G18 DYNAMIS III TV | `PASS` | 8781 rewrites validated identically |
| G19 MNEMOSYNE | `PASS` | 3/3 workloads 0-ULP, 4156 TV rewrites |
| G20 POLYMORPHIA I | `PASS` | 32 configs tested (1 PASS baseline, 31 unsupported detected) |
| G21 DIGENESIS DDC | `PASS` | Historical 4-way convergence (`c2e974d1...`) |
| G25 HARMONIA II | `PASS` | 3 `.s` + 2 ELF historical SHA-256 namespaces causally isolated |
| G26 AUTARKIA | `PASS` | Offline `predecessor_bundle_v1` + 8,277 canonical TV rewrites verified |
| G27 DIGENESIS ABSOLUTA | `PASS` | Exact delivery ELF `dd7da965593472e761572f6a4356c2951b2a0b0155581e135a79e7de4b8445fa` (GCC-15 vs Clang-21) |
| G28 APODESMEUSIS | `PASS` | GNU-BFD vs Clang-21+LLVM-IAS+LLD (4-way `.s` identical; LLVM ELF `eaa5ee9da2e09afbc8be20d313ec2fda34d82c382071fc3e0532df1c13b5b798`) |
| G29 AKRIBEIA | `PASS` | 73275 checks at MPFR 4.2.2 prec=256, 0 mismatches, 0 bracket fails, 0 `-lm` |
| G30 POLYMORPHIA II | `PASS` | `True` preserved, 3-way ZCC/GCC/Clang bit-identical (`c30607793d3b3a6813f1585ca04af4f725d3945be426dce0926f210344dadec3`) |
| G31 GEOGRAPHIA | `NOT_EXECUTED_SINGLE_HOST` | Single-host boundary preserved honestly |
| G32 SPHRAGIS EXTERNA | `EXTERNAL_ANCHOR_HELD` | Local Ed25519 signed; external RFC 3161 TSA / CI anchor held |
| G33 NEMESIS II | `PASS` | 24/24 adversarial controls rejected |
| G34 TELEIOSIS | `ANAMPHISBETETOS_LOCAL_PASS — EXTERNAL_RELEASE_HOLD` | Zero-null seal + independent cleanroom verifier PASS |

## Commit Lineage (Commits A–R)

| Commit | OID | Subject |
| --- | --- | --- |
| A | `357e36021d3e` | feat(math): add freestanding binary32 zmath_cr with exhaustive reference agreement |
| B | `90973b911f08` | perf(codegen): integrate DYNAMIS x86-64 peephole optimization |
| C | `1e156c27418e` | chore(bootstrap): normalize gate.sh debug prefix map and record clean-tree baseline for 90973b911 |
| D | `bb28fbd63a07` | feat(codegen): enforce DYNAMIS II mechanical liveness guards and translation validation |
| E | `d5449ef229ab` | feat(math): certify binary32 zmath_cr round-to-nearest-even against independent MPFR 4.2.2 |
| F | `0ffe3fd9dc4e` | chore(release): record integrated clean-tree bootstrap baseline and APOTELEIOMA evidence seal |
| G | `b3a0caa53dd6` | docs(provenance): reconcile dual-format SHA-256 commit digests for Commits A-F (G15) |
| H | `033150ac485e` | test(math): execute exhaustive direct MPFR 4.2.2 binary32 RNDN certification with zero filter admissions (G16) |
| I | `96ed028f9c0e` | test(math): verify 17.18B unary and 11M atan2f bit-exact agreement with pinned INRIA CORE-MATH d0b57c74 (G17) |
| J | `c0c48901666b` | feat(codegen): add DYNAMIS III full bootstrap trace replay validation and G18 receipt |
| K | `61a20bf0a9c7` | test(workloads): vendor immutable content-addressed scientific workload bundle (G19) |
| L | `a7efbfd213eb` | test(math): qualify 32-configuration FP environment matrix and double-double EFT invariants (G20) |
| M | `6d98d285a39d` | test(bootstrap): verify formal Wheeler diverse double-compilation with GCC 15 and Clang 21 (G21) |
| N | `bbf3e015f4bb` | chore(release): seal APODIXIS ABSOLUTA local qualification with 10/10 NEMESIS controls and Ed25519 signature (G22-G24) |
| O | `af3dbc3932d7` | feat(provenance): reconcile historical hash namespaces and close offline predecessor bundle (G25-G26) |
| P | `d7e20f88a6eb` | feat(provenance): harden host toolchain selection and qualify 3-lane diversity (G27-G28) |
| Q | `71f7f8059945` | feat(math): enforce FP runtime/build contracts and verify 256-bit MPFR domain bounds (G29-G30) |
| R | `be9eb855d2df` | feat(release): seal ANAMPHISBETETOS OMEGA evidence, 24-control NEMESIS II, and independent verifier (G31-G34) |

## Remediated Defects Caught Mid-Gate

| Defect ID | Origin Gate | Symptom & Remediation |
| --- | --- | --- |
| `G28-DWARF-DUP-FILE1` | `G28 Lane 3 (Clang-21 LLVM integrated assembler)` | zcc2.s duplicate .file 1 rejected by Clang-21 IAS -> Fixed part4.c:8053-8071 in Commit P (d7e20f88a); verified 4-way identical .s across GCC-15 and Clang-21+LLD. |
| `G34-DIRTY-TREE-RECEIPT-HASH` | `Cleanroom Step 3 (tools/anamphisbetetos_independent_verifier.py at Commit R be9eb855d)` | DYNAMIS_SSA_QUALIFICATION_RECEIPT.json and DYNAMIS_TV_RECEIPT.json hashed uncommitted main-workspace timestamps instead of committed HEAD blobs -> Remediated in Commit R2 by hashing authoritative git show HEAD:<path> blobs for already-committed tracked artifacts without altering dirty working-tree files. |

## NEMESIS II Matrix (NC01–NC24)

| Control | Rejected | Reason Code |
| --- | --- | --- |
| `NC01` | `True` | `DIGEST_FORMAT_MISMATCH` |
| `NC02` | `True` | `cov_ok=0` |
| `NC03` | `True` | `NC03_ACCOUNTING_MISMATCH` |
| `NC04` | `True` | `FIRST_MISMATCH expf` |
| `NC05` | `True` | `ENV_CONTRACT_REJECT` |
| `NC06` | `True` | `REPLAY_INCOMPLETE_FAIL` |
| `NC07` | `True` | `INSN_EFFECT_MODEL_REJECT` |
| `NC08` | `True` | `WORKLOAD_BUNDLE_MISSING_OR_TAMPERED` |
| `NC09` | `True` | `DDC_BINARY_MISMATCH_REJECT` |
| `NC10` | `True` | `EXTERNAL_ANCHOR_MISSING_PROMOTION_BLOCKED` |
| `NC11` | `True` | `PREDECESSOR_BUNDLE_TAMPER_REJECT` |
| `NC12` | `True` | `ZCC-HOST-CC-REJECT` |
| `NC13` | `True` | `ZCC-HOST-LD-REJECT` |
| `NC14` | `True` | `ZCC-ANANKE] DENY` |
| `NC15` | `True` | `DDC_NO_DIVERSITY` |
| `NC16` | `True` | `OPT_A_CONTROL_DRIFT_REJECT` |
| `NC17` | `True` | `ZM_FP_BAD_ROUNDING` |
| `NC18` | `True` | `ZM_FP_BAD_FTZ` |
| `NC19` | `True` | `ZM_EFT_ERR_UNDERFLOW_DOMAIN` |
| `NC20` | `True` | `ZMATH_CONTRACT_FMA_FAST_FORBIDDEN` |
| `NC21` | `True` | `AKRIBEIA_DOMAIN_BOUNDARY_REJECT` |
| `NC22` | `True` | `SEAL_SCHEMA_NULL_REJECT` |
| `NC23` | `True` | `DELIVERY_BIN_MISMATCH_REJECT` |
| `NC24` | `True` | `SIG_VERIFY_FAIL_REJECT` |

## Residual Trusted Computing Base & Unresolved Limitations

- **host_kernel_and_libc:** Linux x86_64 kernel, glibc libc.so.6, libm.so.6, dynamic linker ld-linux-x86-64.so.2
- **build_bootstrap_tools:** GNU Make, strip (/usr/bin/strip), coreutils, and Stage 1 host C compilers (gcc 15.2.0 / clang 21.1.8)
- **lane_2_delivery_target_tcb:** Stage 2/3 assembly and $PASSES linking invoke default host gcc driver (converging bit-identically with Stage 2/3 across GCC-15 & Clang-21 Stage 1 roots)
- **lane_3_gnu_vs_llvm_tcb:** Lane 3 LLVM eliminates host gcc/as/ld.bfd from Stage 1, Stage 2, and Stage 3 ($PASSES compiled by /usr/bin/clang and linked by /usr/bin/ld.lld), leaving only OS/libc/libm/strip shared between lanes.
- **LIMITATION (LIM-01):** G31 multi-host independent reproduction NOT_EXECUTED_SINGLE_HOST (only one WSL2 Linux host available in this workspace).
- **LIMITATION (LIM-02):** G32 external trust anchor HELD (no RFC 3161 TSA token or external CI KMS hardware signature; local ephemeral Ed25519 key used).
- **LIMITATION (LIM-03):** atan2f domain coverage spans 11,000,256 MPFR + 11,000,256 CORE-MATH + 10,900 AKRIBEIA checks rather than exhaustive 2^64 pairs.
- **LIMITATION (LIM-04):** Cross-backend ELFs between GNU-BFD and Clang/LLVM-LLD are verified independently for ZCC .s parity and per-lane self-host identity, not bit-identical ELF across distinct linkers.
- **LIMITATION (LIM-05):** Production call site zmath_contract_prod_site.c uses zcc -S + gcc assemble when built by ZCC because ZCC single-TU built-in elf_emit rejects inline stmxcsr.
