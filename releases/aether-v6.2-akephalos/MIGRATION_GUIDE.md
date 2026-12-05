# Migration Guide: v6.1.0 (AXIOKRATOR) -> v6.2.0 (AKEPHALOS OMEGA)

1. Verify bundles exclusively using the externally pinned `releases/aether-v6.2-akephalos/AKEPHALOS_INDEPENDENT_VERIFIER.py` and external `QUALIFICATION_ROOT_ANCHOR.json` (`>= Node 24.8.0` or `OpenSSL 3.5+`).
2. Ensure every custom WASM compiled for `.zcar` declares an explicit Section 5 maximum (`--wasm-max-pages=...`); unbounded WASMs are rejected pre-instantiation by `sdk/zcar_sdk.py` and `sdk/zcar_sdk.mjs`.
3. `aether/v6.1.0-axiokrator` and `ZKAEDI_AETHER_V6_1_AXIOKRATOR.zip` remain untouched and preserved alongside v3.0-v6.0.0.
