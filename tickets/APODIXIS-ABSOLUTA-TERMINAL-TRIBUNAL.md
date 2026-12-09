# ZKAEDI APOTELEIOMA Ω II — APODIXIS ABSOLUTA Terminal Tribunal Report

**Terminal Verdict:** `APODIXIS_ABSOLUTA_LOCAL_PASS — EXTERNAL_RELEASE_HOLD`  
**Governing Rules:** `ZCC-EF-0` (Independent Verification Authority) & `ZCC-EF-7 v1.0.0` (Evidence-Calibrated Verification)  
**Branch:** `aether/v6.3.0-anexelegktos`  
**Date (UTC):** `2026-12-09`

---

## 1. Executive Summary

APODIXIS ABSOLUTA executed Gates `G15`–`G24` and the `10/10` **NEMESIS ABSOLUTA** falsification suite across **8 supplemental atomic local commits (`G` through `N`)** stacked cleanly atop frozen Commits **A–F** (`357e36021`..`0ffe3fd9d`) without modifying Commits A–F, frozen predecessor archives under `experiments/`, or pre-existing unrelated dirty working-tree files.

Every locally feasible technical qualification (`G15`–`G21` + `10/10` negative controls) achieved independent `OBSERVED` **PASS** on a clean git tree. External trust dependencies remain explicitly **HELD** (`G22 = NOT_EXECUTED_SINGLE_HOST`, `G23 = LOCAL_ED25519_SIGNED__EXTERNAL_ANCHOR_HELD`), preventing promotion to an unheld external release (`G24 = APODIXIS_ABSOLUTA_LOCAL_PASS — EXTERNAL_RELEASE_HOLD`).

---

## 2. Gate Adjudication Matrix (`G15`–`G24`)

| Gate | Codename | Verdict | Key Measured Evidence | Receipt |
| :--- | :--- | :--- | :--- | :--- |
| **G15** | HARMONIA | `PASS` | Reconciled both `body_only` and `with_git_hdr` (`commit <len>\0...`) SHA-256 digests across Commits A–F and 4 predecessor archives; `NC01` rejected (`DIGEST_FORMAT_MISMATCH`) | `APODIXIS_G15_DIGEST_RECEIPT.json` |
| **G16** | ALETHEIA ABSOLUTA | `PASS` | `21,474,836,480` unary checks (`15,076,418,412` direct MPFR 4.2.2 + `83,886,082` `certified_special` + `6,314,531,986` `certified_domain`, `0` empirical filter, `0` mismatches) + `11,000,256` `atan2f` direct MPFR checks (`0` mismatches); `6/6` NCs rejected; 4-way G10 exact (`7,871 B` 0-import WASM) | `ALETHEIA_ABSOLUTA_G16_RECEIPT.json` |
| **G17** | ANTITHESIS | `PASS` | `17,179,869,184` (`4 × 2^32`) unary comparisons (`expf, logf, sinf, cosf`; INRIA CORE-MATH omits `sqrtf`) + `11,000,256` `atan2f` comparisons vs pinned CORE-MATH `d0b57c74` (`0` mismatches); 1-ULP NC rejected | `APODIXIS_G17_COREMATH_RECEIPT.json` |
| **G18** | DYNAMIS III | `PASS` | Stage 2 == Stage 3 (`8,781/8,781` applied == validated rewrites, `24,661` lines elided, traced == untraced assembly, exact JSONL replay `pre_dump -> post_dump` SHA-256 `257bb54d...`); `NC06`/`NC07` rejected (`exit 1`) | `APODIXIS_G18_BOOTSTRAP_TV_RECEIPT.json` |
| **G19** | MNEMOSYNE | `PASS` | Vendored 4 C workload files + `zmath_metron.h` into `tests/workloads/apodixis_v1/` with `MANIFEST.json`; `3/3` 0-ULP workloads + `4,156/4,156` TV rewrites passed in clean detached worktree (`/tmp/zcc_g19_wt`) without untracked `experiments/` sources; `NC08` rejected (`exit 1`) | `APODIXIS_G19_WORKLOAD_BUNDLE_RECEIPT.json` |
| **G20** | POLYMORPHIA | `PASS` | Qualified `(FE_TONEAREST, FTZ=0, DAZ=0, FMA=off)` baseline (`0/175` math mismatches, `0` normal EFT failures; Dekker `TwoProd` binary64 underflow boundary `\|a*b\| >= 2^-969` documented); all `31/32` non-baseline configs explicitly classified `UNSUPPORTED_CONTRACT_DETECTED` (`FMA=fast` under RNE caused `2` math mismatches); `NC05` rejected (`exit 1`) | `APODIXIS_G20_FP_ENV_RECEIPT.json` |
| **G21** | DIGENESIS | `PASS` | Formal Wheeler DDC across GCC `15.2.0` and Clang `21.1.8` clean detached worktrees: diverse Stage 1 (`zcc1_gcc` `a4f23ca1...` != `zcc1_clang` `434f48c9...`) converged to 4-way bit-identical Stage 2/3 `.s` (`d94fc848...`, md5 `5b35eb49e04fbfbe4e6220dbc76566f7`) and ELF binaries (`c2e974d1...`); host `gcc` Stage 2/3 linker TCB disclosed; `NC09` rejected (`exit 1`) | `APODIXIS_G21_DDC_RECEIPT.json` |
| **G22** | MULTI-HOST REPRO | `NOT_EXECUTED_SINGLE_HOST` | Execution confined to one local host (`WSL2 x86_64`); no second physical host or remote CI runner executed | — |
| **G23** | ATTESTATION | `LOCAL_ED25519_SIGNED__EXTERNAL_ANCHOR_HELD` | `APODIXIS_ABSOLUTA_EVIDENCE_SEAL.json` (`sha256: 819cb20bf1a5...`) signed by ephemeral Ed25519 key generated strictly outside repo (`/tmp/zcc_apodixis_key/priv.pem`) and immediately destroyed; public key `deliverables/apodixis_absoluta/APODIXIS_LOCAL_PUBKEY.pem`; external RFC 3161 TSA / remote trust anchor withheld (`HELD`) | `deliverables/apodixis_absoluta/APODIXIS_ABSOLUTA_EVIDENCE_SEAL.json.sig` |
| **G24** | ADJUDICATION | `APODIXIS_ABSOLUTA_LOCAL_PASS — EXTERNAL_RELEASE_HOLD` | Local qualification complete; `EXTERNAL_RELEASE_PASS` promotion blocked (`NC10`) while `G22` & external trust anchor remain unexecuted | `APODIXIS_ABSOLUTA_EVIDENCE_SEAL.json` |

---

## 3. Atomic Commit Lineage (Baseline A–F Preserved; Supplemental G–N)

| Label | OID | Tree OID | Subject |
| :--- | :--- | :--- | :--- |
| **A** | `357e36021d3e66c013330958054dad41ce949ea6` | `9417bfede4c5752b61cf00908127b307302f7a61` | `feat(math): add freestanding binary32 zmath_cr with exhaustive reference agreement` |
| **B** | `90973b911f08e879edae221f7b55b79abca99b7f` | `eccc038eae3a7a7ea0a157bc16499a12b92eed53` | `perf(codegen): integrate DYNAMIS x86-64 peephole optimization` |
| **C** | `1e156c27418e005c937fa68c7f6bbf0795594305` | `da887394b1da33933651b61962e12a78fb20db74` | `chore(bootstrap): normalize gate.sh debug prefix map and record clean-tree baseline for 90973b911` |
| **D** | `bb28fbd63a0771140b68ef32173182f125a88815` | `b25c1ace5943b1f9850c0a5fa18ea03acba63ff7` | `feat(codegen): enforce DYNAMIS II mechanical liveness guards and translation validation` |
| **E** | `d5449ef229ab167a699436b98ffc50ded35e43ae` | `9aa85f6a26c47f2ffa6476d4f06cf7fd395423f9` | `feat(math): certify binary32 zmath_cr round-to-nearest-even against independent MPFR 4.2.2` |
| **F** | `0ffe3fd9dc4e19c76d0a499beb6998fba775f1bd` | `ba9f5a473cbca09091d6529d2cb2812bdc394e0a` | `chore(release): record integrated clean-tree bootstrap baseline and APOTELEIOMA evidence seal` |
| **G** | `b3a0caa53dd6dbcf0aba929615d6400e0ceb937d` | `92005398ae460fec7c7fda622478a86e8a704cdd` | `docs(provenance): reconcile dual-format SHA-256 commit digests for Commits A-F (G15)` |
| **H** | `033150ac485e98061414ac1b8a46838716a51f5f` | `81e1cfe9a0d9380276948029da0290141f0f4899` | `test(math): execute exhaustive direct MPFR 4.2.2 binary32 RNDN certification with zero filter admissions (G16)` |
| **I** | `96ed028f9c0e36c2cbc92e81e4ec694ffa2beb01` | `9bc01031979d8d59a6d76573d3fd26097ee68d8f` | `test(math): verify 17.18B unary and 11M atan2f bit-exact agreement with pinned INRIA CORE-MATH d0b57c74 (G17)` |
| **J** | `c0c48901666b3d73f6511f3ee6351f9153343a37` | `75417ab7daefe7ff5ebdde63bef58c482cf668a1` | `feat(codegen): add DYNAMIS III full bootstrap trace replay validation and G18 receipt` |
| **K** | `61a20bf0a9c7b8957545260d9a8ad80e241789c8` | `603454cb2ac9f29172e5c66223b2b35788068730` | `test(workloads): vendor immutable content-addressed scientific workload bundle (G19)` |
| **L** | `a7efbfd213eb0bdb137d2ae633475a6334d4025f` | `2d7b2b037a64bf7adbdc51dcddeb91e85f3bf975` | `test(math): qualify 32-configuration FP environment matrix and double-double EFT invariants (G20)` |
| **M** | `6d98d285a39dd4584b253a5e4640ea4dd363830c` | `eca44befa6f6d0958cbba72d10d704281497baba` | `test(bootstrap): verify formal Wheeler diverse double-compilation with GCC 15 and Clang 21 (G21)` |
| **N** | *(sealing commit)* | *(HEAD)* | `chore(release): seal APODIXIS ABSOLUTA local qualification with 10/10 NEMESIS controls and Ed25519 signature (G22-G24)` |

---

## 4. NEMESIS ABSOLUTA Falsification Suite (`10/10` Rejected)

All 10 adversarial negative controls (`tests/test_nemesis_absoluta.py`) rejected with non-zero exit codes and exact intended reason tokens (`NEMESIS_ABSOLUTA_RECEIPT.json`):

1. `NC01_WRONG_GIT_DIGEST_FORMAT`: `DIGEST_FORMAT_MISMATCH`
2. `NC02_MISSING_MPFR_RANGE`: `cov_ok=0` (`count=4294966272`)
3. `NC03_DIRECT_MISLABELED_CERTIFIED`: `NC03_ACCOUNTING_MISMATCH`
4. `NC04_INCORRECT_SUBNORMAL_RESULT`: `FIRST_MISMATCH expf: x=0xc2ce8ec9 cand=0x00000000 mpfr=0x00000001`
5. `NC05_INCOMPATIBLE_ROUNDING_MODE`: `ENV_CONTRACT_REJECT`
6. `NC06_MISSING_OPT_RECEIPT`: `REPLAY_INCOMPLETE_FAIL`
7. `NC07_BAD_INSN_MODEL`: `INSN_EFFECT_MODEL_REJECT`
8. `NC08_MISSING_WORKLOAD_SOURCE`: `WORKLOAD_BUNDLE_MISSING_OR_TAMPERED`
9. `NC09_DIVERGENT_DDC_BINARY`: `DDC_BINARY_MISMATCH_REJECT`
10. `NC10_MISSING_EXTERNAL_TRUST_ANCHOR`: `EXTERNAL_ANCHOR_MISSING_PROMOTION_BLOCKED`

---

## 5. Honest Scope & TCB Disclosures

- **Single-Host Trust Boundary (`G22` / `G23`):** All executions ran on a single local host (`Linux 6.18.58.1-microsoft-standard-WSL2 x86_64`). Remote CI push, git tags, RFC 3161 TSA timestamps, and independent third-party hardware reproduction were NOT executed and remain on explicit `HOLD`.
- **Stage 2/3 Host GCC Driver Boundary (`G21`):** `part5.c:3453` delegates assembly of `.s` output and `$PASSES` linking during Stage 2/3 builds to host `gcc`, so compiler diversity between GCC 15.2.0 and Clang 21.1.8 covers all of Stage 1 (`zcc.c + $PASSES`) and all ZCC-generated Stage 2/3 assembly (`zcc2.s == zcc3.s`), while Stage 2/3 `$PASSES` linking shares the host `gcc` driver.
- **`zmath_cr` Contract Scope (`G16` / `G17` / `G20`):** Exhaustive binary32 correct-rounding certification applies strictly under `(FE_TONEAREST, FTZ=0, DAZ=0, FMA=off)` against MPFR 4.2.2 (`MPFR_RNDN` + `mpfr_subnormalize`); `atan2f` covers `11,000,256` pairs rather than `2^64`; INRIA CORE-MATH `d0b57c74` covers `expf, logf, sinf, cosf, atan2f` (`sqrtf` omitted upstream).
