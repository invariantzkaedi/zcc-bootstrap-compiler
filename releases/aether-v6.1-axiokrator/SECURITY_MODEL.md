# ZKAEDI AETHER v6.1.0 (AXIOKRATOR OMEGA) Security Model

1. **Hybrid Quorum Rule (`KLEIDOKRATOR II`):** Requires both `ES256` and FIPS 204 `ML-DSA-65` from at least 2 of 3 active roots across 7 typed domain contexts (`release`, `delegation`, `revocation`, `succession`, `receipt`, `cartridge`, `build_manifest`).
2. **Thread-Safe Trust Cache (`MNEMOSYNE V`):** Reentrant `RLock`, monotonic epoch fencing, `copy.deepcopy` snapshot isolation, TTL expiry eviction, and monotonic CRL revocation ensure revoked subjects remain blocked even across subsequent epoch bumps.
3. **Cartridge Containment (`ERGASTERION II` + `METRON V`):** `.zcar` bundles (`docs/ZCAR_SPEC_V1.md`) pass pre-instantiation raw WASM section parsing (0 imports, bounded memory pages, duplicate/malformed section rejection) plus hard Wasmtime fuel/epoch/memory limits and Node isolated subprocess timeouts.
4. **Ledger Integrity (`ORTHOTES IV`):** Self-host bootstrap hashes are preserved append-only in `BOOTSTRAP_BASELINES.tsv` with `scripts/log_bootstrap_hash.sh` unmodified.
5. **Strict Qualification Separation (`APORIA`):** Qualification signatures use `QUALIFICATION_ROOT_ANCHOR.json` (`C:\Users\zkaed\.zkaedi_kleidokrator_v6_qual`), leaving `v5.1.0` custody, `main`, and production Cloudflare Workers completely untouched.
