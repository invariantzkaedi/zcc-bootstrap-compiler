# ZKAEDI ZCC — `M0 HENOSIS Ω` Final Qualification & Release Adjudication Report

- **Governing Rule:** `ZCC-EF-7 v1.0.0` & `ZCC-EF-0`
- **Evidence Tier Assigned At:** `2026-12-17T09:03:02Z` (predating execution; Tier `E3` target for release qualification)
- **Integration Worktree:** `D:\zcc-henosis-wt` (`/mnt/d/zcc-henosis-wt`)
- **Integration Branch:** `zkaedi/henosis-omega`
- **Capsule-Sealed Commit SHA:** `6d62b5e0a` (source & tools baseline `a57615433` + G15 `f893d340a` + G16 `6d62b5e0a`)
- **Canonical `zcc` Binary SHA-256 (`G05`–`G16` invariant):** `5256712ddde2b95f32a7b0fa9674f978e9b15e055cad56ca927c0fa8dba4e5cb` (`2,776,648` B)
- **Release Merge Disposition:** **`HOLD_MAIN_MERGE`**

> [!IMPORTANT]
> `zkaedi/henosis-omega` achieved **0 regressions relative to `zkaedi/dynamis-omega`** across 100,000 UB-free differential functions (`G10`), 5,500 cross-TU ABI checks (`G11`), 10,000 metamorphic pairs (`G12`), 16 DYNAMIS benchmark workloads (`G13`), 7 backends (`G08`), 5-mode Stage 2/3/4 convergence + Wheeler DDC (`G07`), Linux/Windows 11 cleanrooms (`G15`), and offline Ed25519 capsule verification (`G16`).
>
> However, `G09` (`66/75`) surfaced **9 pre-existing `zkaedi/dynamis-omega` historical failures** that fail identically on untouched `79f5af209`. Per HENOSIS Ω restrictions (no optimizer/codegen edits during convergence, no test weakening, no concealed failures, no merging into `main` until all mandatory gates pass), `main` (`775f5dadba9368d3ec293d732738311666b96792`) remains untouched and `G14` (`--require-all-pass`) enforces **`HOLD_MAIN_MERGE`**.

---

## 1. ZCC-EF-7 Gate Adjudication Matrix (`G01`–`G16`)

| Gate | Claim & Evidence Receipt | Evidence Class | Tier | Observed Result | Limitations / Scope | Verdict |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `G01` | [G01_BRANCH_AUTHENTICATION.json](file:///D:/zcc-henosis-wt/evidence/henosis_omega/G01_BRANCH_AUTHENTICATION.json) | OBSERVED | E2 | `3/3` PASS; pairwise merge-base `775f5dadba9368d3ec293d732738311666b96792` | `main`, `dynamis-omega`, `aether` | **PASS** |
| `G02` | [G02_PREDECESSOR_SNAPSHOTS.json](file:///D:/zcc-henosis-wt/evidence/henosis_omega/G02_PREDECESSOR_SNAPSHOTS.json) | OBSERVED | E3 | `4/4` PASS; 4 `git bundle verify` bundles + 3 deterministic `.tar.gz` trees | Immutable tags + offline snapshots | **PASS** |
| `G03` | [G03_FULL_DIFF_ENUMERATION.json](file:///D:/zcc-henosis-wt/evidence/henosis_omega/G03_FULL_DIFF_ENUMERATION.json) | OBSERVED | E2 | `4/4` PASS; `main..dynamis`=398 files, `main..aether`=371 files, 9 overlaps | Full diff inventory saved | **PASS** |
| `G04` | [G04_INTEGRATION_WORKTREE.json](file:///D:/zcc-henosis-wt/evidence/henosis_omega/G04_INTEGRATION_WORKTREE.json) | OBSERVED | E2 | `3/3` PASS; Stage2==Stage3 `.s` pre-edit baseline verified | Isolated worktree `D:\zcc-henosis-wt` | **PASS** |
| `G05` | [G05_AETHER_TRUST_RECONCILIATION.json](file:///D:/zcc-henosis-wt/evidence/henosis_omega/G05_AETHER_TRUST_RECONCILIATION.json) | OBSERVED | E3 | `10/10` PASS; 8 AETHER hunks + `src/wasm_wasi_rt.c` `strtold` shim | Excludes AETHER peephole `90973b911` | **PASS** |
| `G06` | [G06_STRICT_DIAGNOSTICS_BUILD.json](file:///D:/zcc-henosis-wt/evidence/henosis_omega/G06_STRICT_DIAGNOSTICS_BUILD.json) | OBSERVED | E3 | `2/2` PASS (`GCC 15.2.0` & `Clang 21.1.8`, `STRICT_WARNINGS=1`, 0 warnings) | `zcc`, `zcc-opt`, `zcc-verify`, `codegen-strict` | **PASS** |
| `G07` | [G07_BOOTSTRAP_S234_CONVERGENCE.json](file:///D:/zcc-henosis-wt/evidence/henosis_omega/G07_BOOTSTRAP_S234_CONVERGENCE.json) | OBSERVED | E3 | `9/9` PASS (`-O0/-O1/-O2/-Os/-O2 -fverify-opt-state` S2==S3==S4, Wheeler DDC GCC vs Clang, `gate.sh`, `--self-test` 15 NCs, `selfhost-sovereign`) | 651.76s | **PASS** |
| `G08` | [G08_SEVEN_BACKENDS.json](file:///D:/zcc-henosis-wt/evidence/henosis_omega/G08_SEVEN_BACKENDS.json) | OBSERVED | E3 | `7/7` PASS (`x86_64_sysv`, `win64_pe32plus` native Win11, `wasm32_wasi` Node+Wasmtime+WASI selfhost `1,465,182` B, `aarch64` QEMU, `riscv64` QEMU freestanding ELF64, `ptx_sm120` live RTX 5070 `121/121`, `vulkan_spirv_1_0` llvmpipe `263/263` + Win11 live check) | `riscv64` qualified as freestanding ELF64 | **PASS** |
| `G09` | [G09_HISTORICAL_REGRESSIONS.json](file:///D:/zcc-henosis-wt/evidence/henosis_omega/G09_HISTORICAL_REGRESSIONS.json) | OBSERVED | E3 | `66/75` passed, `9` failed (`henosis_new_regressions=0`, `dynamis_parity_verified=true`), `upstream_projects` `5/5`, `dynamis_z3_smt2_direct` `7/7`, `check-rust-c-ffi` genuine `1/1` | 9 failures identical on untouched `dynamis-omega` | **FAIL** |
| `G10` | [G10_DIFFERENTIAL_100K.json](file:///D:/zcc-henosis-wt/evidence/henosis_omega/G10_DIFFERENTIAL_100K.json) | OBSERVED | E3 | `100,000/100,000` PASS vs `gcc -O2` & `clang -O2`; stratified `-O0/-O1/-Os/-O2_verify` `1,400/1,400` each; 10 UBSan batches clean; NC divergence detected | UB-free modular C99 generator | **PASS** |
| `G11` | [G11_ABI_5000.json](file:///D:/zcc-henosis-wt/evidence/henosis_omega/G11_ABI_5000.json) | OBSERVED | E3 | `5,500/5,500` cross-TU ABI PASS (GCC/Clang/ZCC) + `test_cross_tu_abi_interop.py` + `test_abi.c` + ABI mismatch NC | System V AMD64 | **PASS** |
| `G12` | [G12_METAMORPHIC_10K.json](file:///D:/zcc-henosis-wt/evidence/henosis_omega/G12_METAMORPHIC_10K.json) | OBSERVED | E3 | `10,000/10,000` PASS across 8 relation families + mutation NC | `-O0/-O2/-Os` + GCC oracle | **PASS** |
| `G13` | [G13_DYNAMIS_BENCH_REPRO.json](file:///D:/zcc-henosis-wt/evidence/henosis_omega/G13_DYNAMIS_BENCH_REPRO.json) | OBSERVED | E3 | `16/16` PASS (`henosis_O2` main-11 geomean `1.5092x` vs `dynamis_O2` `1.5093x`, `autopistia_O2` `1.6916x`; 20 interleaved trials; 10k bootstrap + MW-U) | 0 regressions vs `dynamis-omega` | **PASS** |
| `G14` | [G14_INDEPENDENT_RECONCILIATION.json](file:///D:/zcc-henosis-wt/evidence/henosis_omega/G14_INDEPENDENT_RECONCILIATION.json) | OBSERVED | E3 | `8/8` PASS (`rustc -O -D warnings` 0 warnings; Python/Rust parity across G01–G13 + G13 raw samples + 7 adversarial NCs) | Confirms `release_merge_disposition=HOLD_MAIN_MERGE` (`failed_gates=["G09"]`) | **PASS** |
| `G15` | [G15_CLEANROOM_WIN_LINUX.json](file:///D:/zcc-henosis-wt/evidence/henosis_omega/G15_CLEANROOM_WIN_LINUX.json) | OBSERVED | E3 | `2/2` PASS; Linux `HEAD` rebuild byte-identical + Stage2==3 `.s`/`.o` + Rust verifier; Win11 `rustc.exe` + Rust verifier + `-mabi=ms` PE32+ exec + MinGW cross-build | Executing unsigned `zcc_henosis_win64.exe` blocked by Windows App Control (`WinError 4551`) | **PASS** |
| `G16` | [G16_AUTHENTICATED_CAPSULE.json](file:///D:/zcc-henosis-wt/evidence/henosis_omega/G16_AUTHENTICATED_CAPSULE.json) | OBSERVED | E3 | `7/7` PASS; `3,815` payload files, acyclic `SHA256SUMS` + Merkle + Ed25519 dual-verify + deterministic `.tar.gz` + Unicode+spaces cleanroom Rust verify & tamper NC | Sealed over commit `6d62b5e0a` (`187,176,891` B) | **PASS** |

---

## 2. Pre-Existing `dynamis-omega` Defects Observed in `G09` (4 Root Causes, 9 Failing Checks)

All 9 failing `G09` checks failed **identically** when executed against untouched `zkaedi/dynamis-omega` (`/mnt/d/zcc-dynamis-wt/zcc`, SHA-256 `71101372734ac224804102de2b877645730fc234eb2aa56686cf23b4c4e1228b`, `henosis_new_regressions = 0`):

1. **`test_float` (`probe_neg_zero_truth.c`, `CG-FLOAT-012`):** `part4.c:4444` (`ND_LNOT` float/double SSE branch) omits `movzbl %al, %eax`, leaving upper 24 bits of `%eax` unzeroed (`!(-0.0f)` returns `-2147483647`, `!(1.0f)` returns `1065353216`, `9 passed, 2 failed`).
2. **`tests/regressions/ieee754_torture.c`:** Fails compile (`use of undeclared identifier 'nextafter'`) because synthesized `math.h` in `part0_pp.c` omits `nextafter`.
3. **`tests/regressions/test_alignas_negative.c` (`TEST_NON_CONSTANT`):** Returns `rc=0` instead of rejecting runtime variable `_Alignas(runtime_value)`.
4. **`tests/limit002/threads_{create_join,mutex,condvar,tss,once}.c` (5 checks):** Fails compile (`conflicting types for typedef 'pthread_mutexattr_t'`) because `include/threads.h:160` declares `pthread_mutexattr_t` as a `struct`, whereas `part0_pp.c:700` declares it as a `union`.
5. **`tests/test_corpus.sh` (`396/420`, `94.3%`, `STATUS=DEGRADED`):** 24 pre-existing failures (external `sqlite3.h` / `zkaedi_core_fixed.c` / `kraken_v2_2_weights_double.h` / `zcc_cordic.h` missing includes, intentionally broken root `test_bug.c`/`test_main.c`, `uid_t`/`pthread_mutex_t` typedef conflicts, AVX/POSIX declarations).

**Cleanly passing highlights inside `G09`:** `tests_regressions` `35/37` (including `test_g41_pthread_conformance.c`, `test_g48_sqlite_official.c`, `test_g51_concurrency.c`, `test_abi_complex.c`, `test_complex.c`), `compat-smoke`, `test-ir`, `check-rust-c-ffi` (non-vacuous with `rustc` in `PATH`), `test-xmm`, `test_ir_bridge_guard_neg`, `dynamis_z3_smt2_direct` (`7/7`), `limit_001_007` Rust/complex/dual-header/inline-asm probes, and all 5 upstream real-world C codebases (`SQLite 3.45.0`, `Lua 5.4.6`, `QuickJS 2024-01-13`, `zlib 1.3.1`, `cJSON 1.7.18`).

---

## 3. Authenticated Baseline Capsule & Predecessor Digest Ledger

- **Canonical `zcc` Binary (`D:\zcc-henosis-wt\zcc`):** `5256712ddde2b95f32a7b0fa9674f978e9b15e055cad56ca927c0fa8dba4e5cb`
- **Cross-Built Win64 Compiler (`D:\zcc-henosis-capsule\binaries\zcc_henosis_win64.exe`):** `df83a8441f6a65b0b7d3d37c3720fc78867efdae5c1672c0d95ca24d9bec1f09`
- **`G10` Raw Batches (`D:\zcc-henosis-capsule\evidence\G10_RAW_BATCHES.json`):** `a7241ee6d878c649c1a69cdde3aa6cdaf3ee70a0be208c877aafd87a021f92b2`
- **`G13` Raw Samples (`D:\zcc-henosis-capsule\evidence\G13_RAW_SAMPLES.json`):** `5fb31e8df579a5591b5f7439a07cffe1162f0fa985ef332502c346f43bd6b540`
- **Capsule `SHA256SUMS` (`3,815` files):** `805d7b1793d4fdd464f25b8db4fc10b5354f1cc4f9fd3b35a1498f26ef5e5ccb`
- **Capsule Payload Merkle Root:** `b3817d3a221bc6aa451e4f7c873fc44d24e5279480d4d01be175c80547930541`
- **Sealed Capsule Archive (`D:\zcc-henosis-capsule\zkaedi_henosis_omega_capsule.tar.gz`):** `4a2aa78bb4994928a11fc2f50d055d6006b369b3e25d009e75c50efad7754920` (`187,176,891` B, byte-identical across double build)
- **External Ed25519 Signing Key Custody:** `C:\Users\zkaed\.gemini\antigravity\scratch\.henosis_keys\henosis_local_nonprod_ed25519.pem` (strictly outside repository and capsule)
- **Predecessor Bundles (`D:\zcc-henosis-capsule\predecessors\`):**
  - `main_775f5dadb.bundle`: `e39672c403e611f7b53a017e5e9642ab73ac9da1d0637f4d55787256cd208020`
  - `dynamis_omega_79f5af209.bundle`: `c7529a9becdfb9e5821badc528a73c8830d12bf5b93a44e25a570184259c4466`
  - `aether_v6_3_0_3a98693d3.bundle`: `cbbc9783cd5592460cbb924d8efab1d9e500be1ddcb08cf36e8e71d3df5bb911`
  - `henosis_3head_predecessors.bundle`: `78b5bdcdd94e76051a5c525115a1fda64b2648ee6c59c923448f3e8ed50e76f4`

---

## 4. Recommended Next Action Before Merging `zkaedi/henosis-omega` → `main`

Open a scoped post-HENOSIS bugfix ticket on `zkaedi/henosis-omega` to decide whether to fix the 4 pre-existing `dynamis-omega` issues (`movzbl %al, %eax` in `part4.c:4444`, `nextafter` in synthesized `math.h`, `_Alignas(non-constant)` rejection, and `include/threads.h` `pthread_mutexattr_t` alignment with `part0_pp.c`, plus triaging `tests/test_corpus.sh` legacy missing-header files) and re-run `G06`–`G16` with `--require-all-pass` returning `READY_FOR_MAIN_MERGE` prior to merging into `main` or advancing to **`M1 — ARCHĒ Ω`**.
