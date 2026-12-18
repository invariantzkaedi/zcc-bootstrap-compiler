# ZCC — EPANORTHŌSIS SPHRAGIS Ω (`G36`–`G45`) Final Closure Report

**Verdict:** `PASS` (`9/9` closure gates; `44/44` total enumerated gates reconciled across `G01`–`G44` with historical `G09=FAIL` preserved and superseded by `G24`)  
**Disposition:** `READY_FOR_MAIN_MERGE_REVIEW_SPHRAGIS_VERIFIED`  
**Worktree / Branch:** `D:\zcc-sphragis-wt` (`zkaedi/sphragis-omega`, isolated from `main`, `henosis-omega-v1-frozen`, and `epanorthosis-omega-v1-frozen`)  
**Governing Standard:** `ZCC-EF-7 v1.0.0` + `ZCC-EF-0` (verbatim extract preserved in `evidence/sphragis_omega/ZCC_EF_GOVERNANCE_EXTRACT.md`)  
**Signer Trust Status:** `LOCAL_NONPROD_UNANCHORED` (external local Ed25519 key in `C:\Users\zkaed\.gemini\antigravity\scratch\.henosis_keys\`; explicitly declared unanchored to any external CA/org PKI).

---

## 1. Canonical Provenance & Cryptographic Identities

| Artifact | Identity / Digest (`SHA-256` / Commit) |
|---|---|
| `SPHRAGIS` Source Commit (`zkaedi/sphragis-omega`) | `4bc1b44270d4c0155f9b671363bf30ce21511439` |
| `zcc` Linux Binary (`STRICT_WARNINGS=1` GCC-15 / Cleanroom) | `5173b666e857c977c3c108ce77468e177cbae8007fbc55eabfa1e953f4d5edf5` |
| `zcc` Linux Binary (`STRICT_WARNINGS=1` Clang-21) | `4870486e97699939bf79ceafb0fa5d19bfe5731ab85d63c7ef5843d97860f305` |
| `zcc_sphragis_win64.exe` (MinGW Cross-Build, Native Executed) | `756f4ae957698f05c4022dd8e9b57f9e15718bb0de4b03ce1c0b73fd64981557` |
| Capsule Archive (`D:\zcc-sphragis-capsule\zkaedi_sphragis_omega_capsule.tar.gz`) | `68c9584a6db68ee25de62279754efc94bf020c204ac9b9c8a958314c3eaa79b1` (`17,681,348` B, `3,867` files) |
| Capsule `SHA256SUMS` | `10b6df3d6ca6a125f24e6903786ee181f0c3a44cb1a20904ad906be2a978a0dd` |
| Capsule Payload Merkle Root | `7058a7eac98f6b9077d19b788d4fb9801c77e99700e4b3cd0427becd06678cc0` |
| Capsule Manifest (`CAPSULE_MANIFEST.json`) | `ee731aad8e548aac16029cb777ff1bed559bb249457fc1cc687df306212acc19` |
| Ed25519 Public Key (`SPHRAGIS_PUBLIC_KEY.pem`) | `af0b8f6359d56398da64a2ad0e80b57c45b205f45ea0caf1ba5509002ac6a391` |
| Linux Independent Rust Verifier | `0b0684b6e3efabe6f62755bdcf513a8e3af569aeb7233b23eadeb019bf2e2d23` |
| Win11 Native Rust Verifier (`sphragis_rust_verifier.exe`) | `907cab1deb0da7751c75a9beb9c95b98d61d0b66ca8cd33564547ea0c2e8de57` |
| Frozen `HENOSIS Ω` (`henosis-omega-v1-frozen`) | `502048b118c695b08cf1753eca5fac429293c553` (Capsule `4a2aa78b...`) |
| Frozen `EPANORTHŌSIS Ω` (`epanorthosis-omega-v1-frozen`) | `c2968d6eb6a47ec476f8b22ac1d1617e5dadfb13` (Capsule `6b2b686a...`) |

---

## 2. Audit Finding Closure Matrix (`F-01` – `F-08` & `AF-007`)

| Finding | Gate | Disposition | Summary of Verified Evidence |
|---|---|---|---|
| **F-01** | `G36`, `G45` | `PASS` | Explicitly enumerated `G01`–`G16` (**16** gates, `G09=FAIL` preserved untouched), `G17`–`G34` (**18** gates), `G17`–`G35` (**19** gates, `G24` superseding `G09`), `G01`–`G34` (**34** gates), `G01`–`G35` (**35** gates), and `G01`–`G44` (**44** gates). Off-by-one cardinality (`17` instead of `18`, or missing `G35`) fails closed (`NC9`, `NC10`). |
| **F-02** | `G38` | `PASS` (`6/6`) | Added `is_aarch64_backend()` + `emit_aarch64_fp_nz_flags()` (`tst w0, #0x7fffffff` / `tst x0, #0x7fffffffffffffff`) and fixed AArch64 `ND_FLIT`, `ND_NEG`, `ND_LNOT`, `emit_cond_jump`, `ND_LAND`, `ND_LOR`, `ND_TERNARY`, `ND_IF`, `ND_WHILE`, `ND_FOR`, `ND_DO_WHILE` in `part4.c`. Bitwise oracle parity across 18 `float`/`double` IEEE-754 inputs (`+0.0`, `-0.0`, subnormals, `±Inf`, `±qNaN`, `LIT=375`) via `qemu-aarch64` vs x86-64 GCC and AArch64 GCC; Stage 2==3 & Wheeler DDC `-O2`, `make test-float`, and `ieee754_torture.c` all green. |
| **F-03** | `G37` | `PASS` (`5/5`) | Full 420-file legacy corpus swept (`401/420` pass, all `5` former compiler defects pass, `corpus_compiler_defects_remaining == 0`). All `19` non-compiler failures independently validated with SHA-256, ZCC cmd/rc, GCC reference cmd/rc, `sqlite3.h` / `zcc-level2/` resolution (`rc=0` on both ZCC & GCC when `-I` added), absent headers/symbols, AVX intrinsics, 2-line macro scratch, and UTF-16LE BOM `0xff 0xfe`. |
| **F-04** | `G39` | `PASS` (`4/4`) | Reconstructed 500-batch (`100,000`-function) pre-fix signed generator (`Random(20261217)`) yielded `15/500` mismatching batches (`15` functions); all `15/15` trigger `-O0` UBSan `signed integer overflow` (`non_ub_mismatched_functions == 0`), including `fn_idx 17653` and `98535` which `gcc -O1` had masked via constant folding. Disclosed explicitly that pre-commit transient scripts from before `a57615433` generating `173/500` were overwritten prior to commit. |
| **F-05** | `G40` | `PASS` (`5/5`) | Cleanroom Linux rebuild matches `zcc` SHA-256 (`0` warnings); native Windows 11 `sphragis_rust_verifier.exe`, native Windows 11 `zcc_sphragis_win64.exe`, `g40_cross_fp_align.exe` (`49b2ad8e...`), `g40_cross_hello.exe` (`bc8c12cf...`), and `g40_win64_native_emit.exe` (`d3a424fd...`) all executed natively (`EXECUTED_NATIVE`) with PE32+ headers (`0x8664`/`0x020B`) and zero policy bypass. |
| **F-06** | `G44` | `PASS` (`7/7`) | Deterministic PAX capsule (`68c9584a...`) dual-build byte-identical + Ed25519 signature + acyclic `G44_OUTER_BINDING_ATTESTATION.json` binding `source_commit`, `evidence_commit`, `compiler_sha256`, and `capsule_sha256` with explicit `LOCAL_NONPROD_UNANCHORED` status. |
| **F-07** | `G41` | `PASS` (`4/4`) | Source diff vs `henosis-omega-v1-frozen` confirms pure C declarations, octal constants (`0400`/`0200`/`0100`/`0700`), and glibc-parity `typedef`s (`0` dummy bodies); `nm -u` confirms real unresolved `socketpair`/`chmod`/`stat`/`nextafter`/`nextafterf`/`pthread_mutexattr_settype` symbols linked & executed live against glibc/libm/libpthread (`G41_RUNTIME_OK mode=0700 sizeof_attr=4`). |
| **F-08** | `G42` | `PASS` (`16/16`) | Single-shot pre-registered 40-trial replication (`seed=2026121842`, `retries=0`): `16/16` ELF `.text` SHA-256 parity with `EPANORTHŌSIS` and `HENOSIS`, and all 6 aggregate TOST `±5%` 90% CIs inside `[0.95, 1.05]` (`main11_vs_epan=0.99376 [0.98361, 1.00982]`, `all16_vs_epan=0.99404 [0.98664, 1.00501]`). Preserved prior `G31` 20-trial contention SHA `597c46e1...` and 40-trial SHA `1f91dddf...`. |
| **AF-007** | `G43` | `PASS` (`4/4`) | Verbatim lines `3..335` of `AGENTS.md` (`b2ca1a91...`) extracted into `evidence/sphragis_omega/ZCC_EF_GOVERNANCE_EXTRACT.md` (`5948a05b...`) matching both frozen `HENOSIS` and `EPANORTHŌSIS`. |

---

## 3. Independent Reconciliation Summary (`G45`)

- **Python Independent Verifier (`tools/sphragis_independent_verifier.py`):** Reconciled `44/44` gates (`16` HENOSIS + `19` EPANORTHŌSIS + `9` SPHRAGIS), recomputed raw medians across `G13`, `G31`, `G42`, and rejected `10/10` adversarial negative controls.
- **Linux Rust Verifier (`tools/sphragis_rust_verifier`):** `SPHRAGIS_RUST_VERIFY PASS henosis_gates=16 henosis_fails=[G09] epan_gates=19 sphragis_gates=9 total_gates=44 disposition=[READY_FOR_MAIN_MERGE_REVIEW_SPHRAGIS_VERIFIED] failed=[]`.
- **Native Windows 11 Rust Verifier (`sphragis_rust_verifier.exe`):** Independently executed natively on Windows 11 confirming identical `44`-gate PASS result.
- **Frozen Baselines Untouched:** `main`, `zkaedi/dynamis-omega`, `aether/v6.3.0-anexelegktos`, `henosis-omega-v1-frozen`, `epanorthosis-omega-v1-frozen`, `D:\zcc-henosis-capsule`, and `D:\zcc-epanorthosis-capsule` verified unmodified.
