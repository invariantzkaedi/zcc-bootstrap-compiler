# Migration Guide: v5.1.0 (ATHANASIA II) -> v6.0.0 (AUTOKRATOR OMEGA)

- All v3.0, v4.0, v5.0.1, and v5.1.0 artifacts and Cloudflare Workers remain frozen and backwards-preserved.
- Replace ad-hoc edge receipt verification with `sdk/aether_v6_client.py` (`verify_compute_receipt_v6` + `MnemosyneTrustCache`) and persistent `ChronosTrustStateStore`.
- Distribute self-verifying `.zcar` computational cartridges (`cartridges/aether_vec_fma_v1.zcar`, `cartridges/aether_fft1d_v1.zcar`) validated via `tools/aether_v6_ergasterion_cartridge.py`.
- Replace DEFLATE archive verification with `ATHANASIA III` canonical `ZIP_STORED` checks so Python `zlib` and `zlib-ng` produce bit-identical release ZIPs across all OS versions.
