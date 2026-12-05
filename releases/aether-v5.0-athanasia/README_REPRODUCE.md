# ZKAEDI AETHER v5.0 ("ATHANASIA Ω") — Independent Reconstruction & Verification Guide

This release (`ZKAEDI_AETHER_V5_ATHANASIA_AUTOGENESIS.zip`) bundles the AETHER v5.0 runtime, SDKs, numerical & holdout oracles, live signed production receipt fixtures, pinned lockfile, and the complete **196-file ZCC compiler C99 source closure** required to bootstrap ZCC cleanly from GCC and Clang, prove stage-2/stage-3 self-host & DDC assembly convergence, delete & reconstruct both WASM32 binaries (`--anastasis`), and verify everything offline across Windows and Linux (`ZipInfo.create_system = 0` normalized).

## Quick Verification Commands (Unpack to an Empty Directory First)

### Full Linux Reconstruction + Deleted-WASM Recovery + Oracles + 13 Self-Tests (`AUTOGENESIS` + `ANASTASIS`)
```bash
python3 -B -W error::ResourceWarning releases/aether-v5.0-athanasia/ATHANASIA_INDEPENDENT_VERIFIER.py --strict --rebuild-compiler --anastasis --self-test
```
*(Or from archive root via wrapper: `python3 -B -W error::ResourceWarning verify_bundle.py --strict --rebuild-compiler --anastasis --self-test`)*

**Requirements on Linux:** `python3` (>=3.10), `node` (>=20), `gcc`, and optionally `clang` & `wasm-validate` (`wabt`) for full DDC + binary validation.

### Windows / Portable Offline Verification (Hashes, Outer Manifest, Production Fixtures, WASM 17/17 Parity, ES256 Interop, Oracles & 13 Controls)
```powershell
python -B -W error::ResourceWarning verify_bundle.py --strict --self-test
```

### Direct Zip Pre-Extraction Safety & Integrity Check (Enforces `--strict` Automatically)
```bash
python3 -B -W error::ResourceWarning releases/aether-v5.0-athanasia/ATHANASIA_INDEPENDENT_VERIFIER.py --zip ZKAEDI_AETHER_V5_ATHANASIA_AUTOGENESIS.zip --self-test
```

## What Each Gate Proves (Honest Evidence Boundaries)
- **Root `SHA256SUMS` + Sub-Manifests:** 100% file coverage; rejects missing, modified, duplicate (`SHA256SUMS` or ZIP), symlinked, case-colliding, traversed, bomb-ratio, or extra unlisted files.
- **Production Receipt Fixtures (`--strict`):** Verifies `LIVE_PRODUCTION_SINGLE_RECEIPT.json` and `LIVE_PRODUCTION_DAG_BUNDLE.json` offline against `AETHER_V5_TRUST_ROOT.json`, failing closed if `active_key_id` is absent.
- **`AUTOGENESIS` (`--rebuild-compiler`) & `ANASTASIS` (`--anastasis`):** Rebuilds ZCC from `compiler_src/` using GCC & Clang (**DIVERGENCE DDC**), runs Stage-2/Stage-3 `cmp`, deletes all workspace `.wasm` files and regenerates both byte-identically, and verifies 17/17 canonical parity.
- **`APODEIXIS II` + `ANAGNORISIS`:** Runs `107,534` oracle checks + `10,000` holdout workloads (supports external `--challenge-seed <int>` and non-mutating `--output <path>`).
- **`--self-test`:** Mutates temporary copies across **13 adversarial negative controls** (6 bundle tamper mutations, 4 hostile ZIP attacks, `--strict` missing root `SHA256SUMS`, duplicate `SHA256SUMS` entry, and strict missing `active_key_id`) and confirms fail-closed rejection (`exit != 0`) on all `13/13`.
