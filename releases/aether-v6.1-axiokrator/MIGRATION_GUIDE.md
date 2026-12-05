# Migration Guide: v6.0.0 (AUTOKRATOR) -> v6.1.0 (AXIOKRATOR OMEGA)

1. Use `sdk/zcar_sdk.py` and `sdk/zcar_sdk.mjs` (per `docs/ZCAR_SPEC_V1.md`) to enforce pre-instantiation raw WASM section parsing and fuel/memory/timeout traps on every `.zcar` execution.
2. Replace v6.0 trust cache instances with `HardenedMnemosyneCache` (`tools/aether_v6_1_mnemosyne_v.py`) to obtain thread-safe `RLock` mutual exclusion, snapshot isolation, and monotonic CRL eviction.
3. Treat `releases/ZKAEDI_AETHER_V6_0_AUTOKRATOR.zip.post_ci_receipt.json` (+ `.hybrid_sig.json`) as the authoritative post-CI gate reconciliation for frozen `v6.0.0` CI Run `#47503339322`.
4. All `v3.0`, `v4.0`, `v5.0.1`, `v5.1.0`, and `v6.0.0` archives and manifests remain frozen and byte-identical.
