# ZCC — SPHRAGIS Ω BEBAIŌSIS (G46–G52) Final Report

**Verdict:** `PASS` (`6/6` BEBAIŌSIS gates prior to `G52`; `51` cumulative reconciled historical gates across `HENOSIS` `16` + `EPANORTHŌSIS` `19` + `SPHRAGIS` `10` + `BEBAIŌSIS` `6`, with historical `HENOSIS G09=FAIL` preserved non-destructively; `12/12` adversarial negative controls).
**Release Disposition:** `READY_FOR_MAIN_MERGE_REVIEW_BEBAIOSIS_VERIFIED` (`main` untouched; compiler `.c`/`.h` untouched since `sphragis-omega-v1-frozen`).

---

## 1. Compiler & Predecessor Immutability Invariants

- **Compiler Binary SHA-256 (`zcc`):** `5173b666e857c977c3c108ce77468e177cbae8007fbc55eabfa1e953f4d5edf5` (`2,776,648` B)
- **Win64 Cross-Built Compiler SHA-256 (`zcc_sphragis_win64.exe`):** `756f4ae957698f05c4022dd8e9b57f9e15718bb0de4b03ce1c0b73fd64981557` (`3,353,704` B)
- **Source Equivalence vs `sphragis-omega-v1-frozen`:** `git diff sphragis-omega-v1-frozen^{commit} -- '*.c' '*.h'` is **empty** (`compiler_c_h_diff_empty: true`).
- **Frozen Refs & Tag Objects Preserved:**
  - `main`: `775f5dadba9368d3ec293d732738311666b96792`
  - `zkaedi/dynamis-omega`: `79f5af2092471b69186bea418209dae84dfa5c80`
  - `aether/v6.3.0-anexelegktos`: `3a98693d306f6e83eb480f58ce8f6894ac470c67`
  - `henosis-omega-v1-frozen`: tag `def7d61d9a4a6dcdb3941e634d1acd3be486e68c` → commit `502048b118c695b08cf1753eca5fac429293c553` (capsule `4a2aa78bb4994928a11fc2f50d055d6006b369b3e25d009e75c50efad7754920`)
  - `epanorthosis-omega-v1-frozen`: tag `a48e50009d7ffae79d64fa6d9962520f2c38274c` → commit `c2968d6eb6a47ec476f8b22ac1d1617e5dadfb13` (capsule `6b2b686ad4dd1bd825b94da660abaec8a66ba2823e2d69bf17627befaff840d4`)
  - `sphragis-omega-v1-frozen`: tag `913bd110147c3dd263eb5fb3cf9c42eef6afd005` → commit `f40f653c0bc92b4a0709284cfc250cfa2da7ef3b` (capsule `68c9584a6db68ee25de62279754efc94bf020c204ac9b9c8a958314c3eaa79b1`)

---

## 2. Gate Matrix & Audit Finding Closures (`G46`–`G52`)

| Gate | Tier | Checks | Verdict | Closed Finding / Scope |
| :--- | :--- | :--- | :--- | :--- |
| `G46` | `E3` | `5/5` | `PASS` | `SPH-F01`: Byte-for-byte reproduction & `rc=0` execution of BOTH historical SPHRAGIS Linux Rust verifiers (`0b0684b6e3efabe6f62755bdcf513a8e3af569aeb7233b23eadeb019bf2e2d23` from `/tmp/sphragis_g40_linux/...`, `2ed2ca4d08b83789a1455c983a70ca601aa0f1a5f514a9bc562d3a9643c9bd0b` from `/mnt/d/zcc-sphragis-wt/...`); deterministic canonical BEBAIŌSIS Linux verifier (`a0a5fafaae966de6dcba79bdfb3ca868d2269b8cc7f2bc5bcef5e7153c939ff5`) across `/tmp/beb_repro_a` & `/tmp/beb_repro_b`; `task-1251` `rc=1` syntax-quote reconciliation. |
| `G47` | `E2` | `5/5` | `PASS` | `SPH-F02`: Full native Windows 11 `rc=0` transcript of `sphragis_rust_verifier.exe` (`907cab1deb0da7751c75a9beb9c95b98d61d0b66ca8cd33564547ea0c2e8de57`), canonical `bebaiosis_rust_verifier.exe` (`0b30cb2f561a117f4a2adbd1c4d887c2ab3617be1c20f5a03cbc9f0944cd18d5`), `zcc_sphragis_win64.exe`, all 3 PE32+ probes, plus `rc=3` NC. |
| `G48` | `E3` | `5/5` | `PASS` | `SPH-F04`: Standalone Git bundle `zcc_bebaiosis_complete.bundle` (`34,169,671` B, SHA-256 `5964ee6f0607c7a82895e7e0276c38a23aff4c03d2bc6f10beee504541fbcf05`), verified in clean bare/mirror clones, full tag-object vs peeled-commit table across all 10 refs, empty `.c`/`.h` diff, and 1-byte packfile tamper NC. |
| `G49` | `E3` | `7/7` | `PASS` | Deterministic double-build PAX capsule (`54,561,707` B, `3,889` files, SHA-256 `d092540d96327b56b68e4891d34842be87415f080cb477fe80d5076ac0613ab1`, Merkle `8d28d3fe203605419f2b491c0d351fcfdb8b87130123b16400b5165564c12d6a`), zero `.git` pointer inside `source/`, cleanroom Unicode-space verify + 1-byte tamper NC, and acyclic outer attestation over 13 bound artifacts. |
| `G50` | `E3` | `4/4` | `PASS` | GitHub Actions hosted CI run `50219147114` (`ubuntu-latest` + `windows-latest`, `conclusion=success`) from `zkaedi/bebaiosis-omega` (`27cf1649045ea4a3ae71479807686ebd1a9eadd6`), matching Stage 2 == Stage 3 `.s` SHA-256 `ac244564dd7e242442a815b899756707712e6076a27eb009e5d4e865884f360a`. |
| `G51` | `E3` | `3/3` | `PASS` | Explicit `LOCAL_NONPROD_UNANCHORED` signer classification for local Ed25519 custody (pubkey SHA-256 `99dbcc5c73a9edffdd4ed089fbf043bb47d806ac349b545a97168c9b0ebbc6de`), explicitly separated from `G50` hosted CI witness. |
| `G52` | `E3` | — | `PASS` | Final cross-phase reconciliation (`16 + 19 + 10 + 6 = 51` prior gates, `12/12` NCs) executed identically by Python, Linux Rust, and Windows 11 Rust verifiers. |

### Explicitly Preserved Limitations (Zero Spin / Honest Scope)
- **`SPH-F03` (`G39` Attribution Boundary):** The transient pre-commit 173/500 differential batch scripts written prior to `a57615433` were overwritten on disk during `G25` and cannot be retroactively attributed. The reconstructed 100,000-function signed sweep confirms `15/15` UBSan-triggered mismatches (`non_ub=0`).
- **`G51` Signer Trust Boundary:** Local capsule & outer attestation signatures authenticate artifact integrity against local external Ed25519 keys in `C:\Users\zkaed\.gemini\antigravity\scratch\.henosis_keys\`, classified explicitly as `LOCAL_NONPROD_UNANCHORED`. Independent cleanroom execution provenance is provided separately by `G50` (`ubuntu-latest` + `windows-latest` CI artifacts).
